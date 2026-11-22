"""Immutable, offline contracts for a Jev overnight campaign.

Preparation verifies local frozen source snapshots, a hash-chained champion
registry, the exact critical-suite bytes, and a lineage-wide exposed-seed log.
It never starts SC2, creates a child process, or performs a network request.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.metadata
import json
import os
import platform
import random
import re
import secrets
import shutil
import sys
import sysconfig
import time
import tomllib
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Final, Literal, cast

from jev.benchmark import (
    CASE_RESULTS,
    EXPECTED_RETURNED_MODEL,
    MAP,
    PINNED_MODEL,
    RACES,
    CaseResult,
    CorruptRecord,
    ProvenanceMismatch,
    SourceSnapshot,
    verify_snapshot,
)
from jev.contracts import JsonValue, PolicyError, safe_exception_text
from jev.policy import load_policy_bundle, parse_json_document
from jev.runner import MAX_SEED

__all__ = [
    "BUDGET_NANODOLLARS",
    "CRITICAL_TEST_IDS",
    "CampaignCase",
    "CampaignInfrastructureError",
    "CampaignManifest",
    "CampaignSchemaError",
    "ChampionEntry",
    "ChampionRegistry",
    "ChampionWeight",
    "ControlBaseline",
    "ControlExpectation",
    "DEFAULT_REQUESTED_SPEED",
    "DependencyVersion",
    "EnvironmentReference",
    "EvaluationEpoch",
    "ExposedSeedInventory",
    "FileHash",
    "MANIFEST_DIGEST_FILE",
    "MANIFEST_FILE",
    "PROMOTION_DIFFICULTIES",
    "PROMOTION_SEED_COUNT",
    "PricingSnapshot",
    "SCHEMA_VERSION",
    "SCORING_RULE_VERSION",
    "SeedReservation",
    "SourceReference",
    "ViewerReference",
    "build_manifest",
    "coalesce_champion_weights",
    "collect_environment",
    "collect_viewer_reference",
    "default_pricing_snapshot",
    "freeze_critical_suite",
    "manifest_digest",
    "manifest_summary",
    "prepare_campaign",
    "read_campaign_manifest",
    "read_champion_registry",
    "read_manifest",
    "read_seed_inventory",
    "validate_critical_suite",
    "write_manifest",
]

SCHEMA_VERSION: Final = 1
SCORING_RULE_VERSION: Final = "jev-campaign-weighted-v1"
MANIFEST_FILE: Final = "manifest.json"
MANIFEST_DIGEST_FILE: Final = "manifest.sha256"
BUDGET_NANODOLLARS: Final = 5_000_000_000
DEFAULT_WINDOW_SECONDS: Final = 6 * 60 * 60
DEFAULT_REQUESTED_SPEED: Final = "2"
DEFAULT_GAME_SECONDS: Final = 900
DEFAULT_WALL_SECONDS: Final = 1200
DEFAULT_REQUEST_LIMIT: Final = 450
PROMOTION_DIFFICULTIES: Final = (3, 4)
PROMOTION_SEED_COUNT: Final = 3
WEIGHT_SCALE: Final = 1_000_000
J2_EXPOSED_SEEDS: Final = frozenset({11, 101, 202})
MAX_MANIFEST_BYTES: Final = 2_000_000
MAX_REGISTRY_BYTES: Final = 1_000_000
MAX_INVENTORY_BYTES: Final = 1_000_000

Mode = Literal["prepared", "advised"]
CaseRole = Literal["screen", "promotion", "control"]
WeightRole = Literal["current_parent", "original_anchor", "distinct_champion"]

_SHA256_RE: Final = re.compile(r"\A[0-9a-f]{64}\Z")
_UUID4_RE: Final = re.compile(r"\A[0-9a-f]{32}\Z")
_UTC_RE: Final = re.compile(r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z")
_TEST_ID_RE: Final = re.compile(r"\A(?:tests/[a-zA-Z0-9_./-]+\.py)::(test_[a-zA-Z0-9_]+)\Z")

# D8's five behavior classes. Some classes deliberately have both a focused
# coordinator proof and a production-controller proof. Complete selected files
# and shared policy resources are frozen, so helpers cannot drift either.
CRITICAL_TEST_IDS: Final = (
    "tests/test_jev_decision.py::test_repeated_recover_answers_release_a_rebuilt_army_and_expose_completion",
    "tests/test_jev_plans.py::test_v2_defends_the_second_base_once_its_nexus_stands",
    "tests/test_jev_decision.py::test_coordinator_is_nonblocking_keeps_one_request_and_honors_cadence_and_cap",
    "tests/test_jev_v2.py::test_emergency_defense_runs_while_a_request_is_pending",
    "tests/test_jev_v2.py::test_production_continues_while_a_hosted_request_is_pending",
    "tests/test_jev_v2.py::test_each_production_mix_changes_which_units_are_trained",
    "tests/test_jev_decision.py::test_a_late_expansion_reply_is_refused_when_its_plan_state_changed",
    "tests/test_jev_plans.py::test_v2_aborts_after_three_worker_recoveries_and_releases_every_hold",
)
_CRITICAL_SUPPORT_FILES: Final = (
    "bots/jev/v2/manifest.json",
    "bots/jev/v2/policy.json",
    "tests/test_jev_economy.py",
    "tests/test_jev_macro.py",
    "tests/test_jev_runtime.py",
    "tests/test_jev_sc2.py",
)
_VIEWER_FILES: Final = (
    "scripts/probes/jev_battle_view.py",
    "scripts/launch-jev-battle.ps1",
    "frontend/src/components/JevBattleView.tsx",
    "frontend/src/components/JevGraph.tsx",
)


class CampaignSchemaError(ValueError):
    """An operator input or persisted record is invalid."""


class CampaignInfrastructureError(RuntimeError):
    """Local storage or environment access failed independently of the schema."""


def _canonical(document: Mapping[str, JsonValue]) -> bytes:
    try:
        rendered = json.dumps(document, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise CampaignSchemaError("campaign record is not bounded canonical JSON") from exc
    return (rendered + "\n").encode()


def _hash_document(document: Mapping[str, JsonValue]) -> str:
    return hashlib.sha256(_canonical(document)).hexdigest()


def _mapping(value: object, what: str) -> Mapping[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise CampaignSchemaError(f"{what} must be an object")
    return cast(Mapping[str, object], value)


def _keys(value: Mapping[str, object], expected: Sequence[str], what: str) -> None:
    if set(value) != set(expected):
        extra = sorted(set(value) - set(expected))
        missing = sorted(set(expected) - set(value))
        raise CampaignSchemaError(f"{what} fields differ (extra={extra}, missing={missing})")


def _text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value:
        raise CampaignSchemaError(f"{what} must be a non-empty string")
    return value


def _integer(value: object, what: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise CampaignSchemaError(f"{what} must be an integer >= {minimum}")
    return value


def _digest(value: object, what: str) -> str:
    text = _text(value, what)
    if _SHA256_RE.fullmatch(text) is None:
        raise CampaignSchemaError(f"{what} must be a lowercase SHA-256 digest")
    return text


def _uuid4_hex(value: object, what: str) -> str:
    text = _text(value, what)
    if _UUID4_RE.fullmatch(text) is None:
        raise CampaignSchemaError(f"{what} must be a lowercase UUID4 hex string")
    try:
        parsed = uuid.UUID(hex=text)
    except ValueError as exc:
        raise CampaignSchemaError(f"{what} must be a UUID4") from exc
    if parsed.version != 4 or parsed.hex != text:
        raise CampaignSchemaError(f"{what} must be a lowercase UUID4 hex string")
    return text


def _utc_timestamp(seconds: float | None = None) -> str:
    instant = time.time() if seconds is None else seconds
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(instant))


def _utc(value: object, what: str) -> str:
    text = _text(value, what)
    if _UTC_RE.fullmatch(text) is None:
        raise CampaignSchemaError(f"{what} must be canonical UTC YYYY-MM-DDTHH:MM:SSZ")
    try:
        parsed = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as exc:
        raise CampaignSchemaError(f"{what} is not a real UTC instant") from exc
    if parsed.strftime("%Y-%m-%dT%H:%M:%SZ") != text:
        raise CampaignSchemaError(f"{what} must round-trip canonically")
    return text


def _new_id() -> str:
    return uuid.uuid4().hex


def _is_reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot inspect local path component: {safe_exception_text(exc)}"
        ) from exc
    return path.is_symlink() or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _reject_path_spelling(path: Path, what: str) -> None:
    raw = str(path).replace("/", "\\")
    if (
        not path.is_absolute()
        or raw.startswith("\\\\")
        or raw.startswith("\\\\?\\")
        or raw.startswith("\\\\.\\")
    ):
        raise CampaignSchemaError(f"{what} must be an absolute local path (not UNC/device)")


def _walk_existing_components(path: Path, what: str) -> None:
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if _is_reparse(current):
            raise CampaignSchemaError(
                f"{what} must not cross a symlink, junction, or reparse point"
            )


def _trusted_path(
    path: Path,
    *,
    trusted_root: Path,
    what: str,
    must_exist: bool,
) -> Path:
    _reject_path_spelling(path, what)
    _reject_path_spelling(trusted_root, f"trusted root for {what}")
    _walk_existing_components(trusted_root, f"trusted root for {what}")
    _walk_existing_components(path, what)
    try:
        root = trusted_root.resolve(strict=True)
        resolved = path.resolve(strict=must_exist)
    except OSError as exc:
        raise CampaignSchemaError(f"{what} cannot be resolved inside its trusted root") from exc
    if resolved != root and root not in resolved.parents:
        raise CampaignSchemaError(f"{what} escapes its trusted root")
    return resolved


def _validate_local_tree(root: Path, what: str) -> None:
    """Reject every reparse descendant before a supposedly frozen tree is read."""

    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            entries = tuple(os.scandir(directory))
        except OSError as exc:
            raise CampaignInfrastructureError(
                f"cannot enumerate {what}: {safe_exception_text(exc)}"
            ) from exc
        for entry in entries:
            path = Path(entry.path)
            if _is_reparse(path):
                raise CampaignSchemaError(
                    f"{what} must not contain a symlink, junction, or reparse point"
                )
            try:
                if entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                elif not entry.is_file(follow_symlinks=False):
                    raise CampaignSchemaError(f"{what} contains a non-regular filesystem entry")
            except OSError as exc:
                raise CampaignInfrastructureError(
                    f"cannot inspect {what}: {safe_exception_text(exc)}"
                ) from exc


def _safe_relative(value: object, what: str) -> str:
    text = _text(value, what)
    parts = PurePosixPath(text).parts
    if (
        "\\" in text
        or text.startswith("/")
        or ":" in text
        or any(part in ("", ".", "..") for part in parts)
    ):
        raise CampaignSchemaError(f"{what} must be a safe project-relative POSIX path")
    return text


def _read_limited(path: Path, *, limit: int, what: str) -> bytes:
    try:
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot read {what}: {safe_exception_text(exc)}"
        ) from exc
    if len(data) > limit:
        raise CampaignSchemaError(f"{what} exceeds its {limit}-byte limit")
    return data


def _parse_json(data: bytes, *, what: str, limit: int) -> Mapping[str, object]:
    try:
        parsed = parse_json_document(data, what=what, max_bytes=limit)
    except PolicyError as exc:
        raise CampaignSchemaError(f"{what} is invalid: {safe_exception_text(exc)}") from exc
    return cast(Mapping[str, object], parsed)


def _hash_file(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot hash local file: {safe_exception_text(exc)}"
        ) from exc


def _version_number(snapshot: SourceSnapshot) -> int:
    try:
        number = int(snapshot.version.removeprefix("v"))
    except ValueError as exc:
        raise CampaignSchemaError(f"snapshot version {snapshot.version!r} is invalid") from exc
    if number != 2:
        raise CampaignSchemaError("campaign sources must be frozen Jev v2 snapshots")
    return number


@dataclass(frozen=True)
class SourceReference:
    version: int
    directory: str
    fingerprint: str
    policy_hash: str

    @classmethod
    def from_directory(cls, directory: Path, *, trusted_root: Path) -> SourceReference:
        resolved = _trusted_path(
            directory,
            trusted_root=trusted_root,
            what="source snapshot directory",
            must_exist=True,
        )
        _validate_local_tree(resolved, "source snapshot directory")
        try:
            snapshot = verify_snapshot(resolved)
            version = _version_number(snapshot)
            bundle = load_policy_bundle(
                resolved / "bots" / "jev" / snapshot.version,
                expected_entrypoint=f"bots.jev.{snapshot.version}",
            )
        except (CorruptRecord, ProvenanceMismatch, PolicyError, OSError, ValueError) as exc:
            raise CampaignSchemaError(
                f"source snapshot does not verify: {safe_exception_text(exc)}"
            ) from exc
        return cls(
            version=version,
            directory=str(resolved),
            fingerprint=snapshot.fingerprint,
            policy_hash=bundle.policy_hash,
        )

    def verify(self, *, trusted_root: Path) -> None:
        if SourceReference.from_directory(Path(self.directory), trusted_root=trusted_root) != self:
            raise CampaignSchemaError("source reference no longer matches its verified snapshot")

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "version": self.version,
            "directory": self.directory,
            "fingerprint": self.fingerprint,
            "policy_hash": self.policy_hash,
        }

    @classmethod
    def from_dict(cls, value: object, what: str, *, trusted_root: Path) -> SourceReference:
        doc = _mapping(value, what)
        _keys(doc, ("version", "directory", "fingerprint", "policy_hash"), what)
        result = cls(
            version=_integer(doc["version"], f"{what}.version", minimum=1),
            directory=_text(doc["directory"], f"{what}.directory"),
            fingerprint=_digest(doc["fingerprint"], f"{what}.fingerprint"),
            policy_hash=_digest(doc["policy_hash"], f"{what}.policy_hash"),
        )
        if result.version != 2:
            raise CampaignSchemaError(f"{what}.version must be 2")
        result.verify(trusted_root=trusted_root)
        return result


@dataclass(frozen=True)
class FileHash:
    path: str
    sha256: str

    def to_dict(self) -> dict[str, JsonValue]:
        return {"path": self.path, "sha256": self.sha256}

    @classmethod
    def from_dict(cls, value: object, what: str) -> FileHash:
        doc = _mapping(value, what)
        _keys(doc, ("path", "sha256"), what)
        return cls(
            path=_safe_relative(doc["path"], f"{what}.path"),
            sha256=_digest(doc["sha256"], f"{what}.sha256"),
        )


@dataclass(frozen=True)
class DependencyVersion:
    name: str
    version: str

    def to_dict(self) -> dict[str, JsonValue]:
        return {"name": self.name, "version": self.version}

    @classmethod
    def from_dict(cls, value: object, what: str) -> DependencyVersion:
        doc = _mapping(value, what)
        _keys(doc, ("name", "version"), what)
        return cls(_text(doc["name"], f"{what}.name"), _text(doc["version"], f"{what}.version"))


@dataclass(frozen=True)
class PricingSnapshot:
    model: str
    expected_returned_model: str
    verified_at: str
    source_url: str
    input_nanodollars_per_token: int
    output_nanodollars_per_token: int
    max_input_tokens: int
    pricing_hash: str

    @classmethod
    def create(
        cls,
        *,
        model: str,
        expected_returned_model: str,
        verified_at: str,
        source_url: str,
        input_nanodollars_per_token: int,
        output_nanodollars_per_token: int,
        max_input_tokens: int,
    ) -> PricingSnapshot:
        model = _text(model, "pricing model")
        expected_returned_model = _text(expected_returned_model, "pricing expected_returned_model")
        verified_at = _utc(verified_at, "pricing verified_at")
        source_url = _text(source_url, "pricing source_url")
        input_nanodollars_per_token = _integer(input_nanodollars_per_token, "pricing input rate")
        output_nanodollars_per_token = _integer(output_nanodollars_per_token, "pricing output rate")
        max_input_tokens = _integer(max_input_tokens, "pricing max input", minimum=1)
        core: dict[str, JsonValue] = {
            "model": model,
            "expected_returned_model": expected_returned_model,
            "verified_at": verified_at,
            "source_url": source_url,
            "input_nanodollars_per_token": input_nanodollars_per_token,
            "output_nanodollars_per_token": output_nanodollars_per_token,
            "max_input_tokens": max_input_tokens,
        }
        return cls(
            model=model,
            expected_returned_model=expected_returned_model,
            verified_at=verified_at,
            source_url=source_url,
            input_nanodollars_per_token=input_nanodollars_per_token,
            output_nanodollars_per_token=output_nanodollars_per_token,
            max_input_tokens=max_input_tokens,
            pricing_hash=_hash_document(core),
        )

    def _core(self) -> dict[str, JsonValue]:
        return {
            "model": self.model,
            "expected_returned_model": self.expected_returned_model,
            "verified_at": self.verified_at,
            "source_url": self.source_url,
            "input_nanodollars_per_token": self.input_nanodollars_per_token,
            "output_nanodollars_per_token": self.output_nanodollars_per_token,
            "max_input_tokens": self.max_input_tokens,
        }

    def to_dict(self) -> dict[str, JsonValue]:
        return self._core() | {"pricing_hash": self.pricing_hash}

    @classmethod
    def from_dict(cls, value: object) -> PricingSnapshot:
        what = "manifest pricing_snapshot"
        doc = _mapping(value, what)
        _keys(
            doc,
            (
                "model",
                "expected_returned_model",
                "verified_at",
                "source_url",
                "input_nanodollars_per_token",
                "output_nanodollars_per_token",
                "max_input_tokens",
                "pricing_hash",
            ),
            what,
        )
        result = cls.create(
            model=_text(doc["model"], f"{what}.model"),
            expected_returned_model=_text(
                doc["expected_returned_model"], f"{what}.expected_returned_model"
            ),
            verified_at=_utc(doc["verified_at"], f"{what}.verified_at"),
            source_url=_text(doc["source_url"], f"{what}.source_url"),
            input_nanodollars_per_token=_integer(
                doc["input_nanodollars_per_token"], f"{what}.input rate"
            ),
            output_nanodollars_per_token=_integer(
                doc["output_nanodollars_per_token"], f"{what}.output rate"
            ),
            max_input_tokens=_integer(doc["max_input_tokens"], f"{what}.max input", minimum=1),
        )
        if result.pricing_hash != _digest(doc["pricing_hash"], f"{what}.pricing_hash"):
            raise CampaignSchemaError("manifest pricing snapshot hash does not verify")
        return result


def default_pricing_snapshot() -> PricingSnapshot:
    return PricingSnapshot.create(
        model=PINNED_MODEL,
        expected_returned_model=EXPECTED_RETURNED_MODEL,
        verified_at="2026-10-12T00:00:00Z",
        source_url="https://docs.typesafe.ai/models",
        input_nanodollars_per_token=42,
        output_nanodollars_per_token=0,
        max_input_tokens=65_536,
    )


@dataclass(frozen=True)
class EnvironmentReference:
    platform: str
    python: str
    sc2_build: str
    map_name: str
    map_sha256: str
    uv_lock_sha256: str
    dependencies: tuple[DependencyVersion, ...]
    fingerprint: str

    def _core(self) -> dict[str, JsonValue]:
        return {
            "platform": self.platform,
            "python": self.python,
            "sc2_build": self.sc2_build,
            "map": self.map_name,
            "map_sha256": self.map_sha256,
            "uv_lock_sha256": self.uv_lock_sha256,
            "dependencies": [item.to_dict() for item in self.dependencies],
        }

    @classmethod
    def create(
        cls,
        *,
        platform_name: str,
        python: str,
        sc2_build: str,
        map_name: str,
        map_sha256: str,
        uv_lock_sha256: str,
        dependencies: Sequence[DependencyVersion],
    ) -> EnvironmentReference:
        ordered = tuple(sorted(dependencies, key=lambda item: item.name.casefold()))
        provisional = cls(
            platform=_text(platform_name, "environment platform"),
            python=_text(python, "environment python"),
            sc2_build=_text(sc2_build, "environment SC2 build"),
            map_name=_text(map_name, "environment map"),
            map_sha256=_digest(map_sha256, "environment map hash"),
            uv_lock_sha256=_digest(uv_lock_sha256, "environment lock hash"),
            dependencies=ordered,
            fingerprint="",
        )
        if len({item.name.casefold() for item in ordered}) != len(ordered):
            raise CampaignSchemaError("environment dependencies contain duplicate names")
        return replace(provisional, fingerprint=_hash_document(provisional._core()))

    def to_dict(self) -> dict[str, JsonValue]:
        return self._core() | {"fingerprint": self.fingerprint}

    @classmethod
    def from_dict(cls, value: object) -> EnvironmentReference:
        what = "manifest environment"
        doc = _mapping(value, what)
        _keys(
            doc,
            (
                "platform",
                "python",
                "sc2_build",
                "map",
                "map_sha256",
                "uv_lock_sha256",
                "dependencies",
                "fingerprint",
            ),
            what,
        )
        raw = doc["dependencies"]
        if not isinstance(raw, list):
            raise CampaignSchemaError(f"{what}.dependencies must be an array")
        result = cls.create(
            platform_name=_text(doc["platform"], f"{what}.platform"),
            python=_text(doc["python"], f"{what}.python"),
            sc2_build=_text(doc["sc2_build"], f"{what}.sc2_build"),
            map_name=_text(doc["map"], f"{what}.map"),
            map_sha256=_digest(doc["map_sha256"], f"{what}.map_sha256"),
            uv_lock_sha256=_digest(doc["uv_lock_sha256"], f"{what}.uv_lock_sha256"),
            dependencies=tuple(
                DependencyVersion.from_dict(item, f"{what}.dependencies[{index}]")
                for index, item in enumerate(raw)
            ),
        )
        if result.fingerprint != _digest(doc["fingerprint"], f"{what}.fingerprint"):
            raise CampaignSchemaError("manifest environment fingerprint does not verify")
        return result


@dataclass(frozen=True)
class ViewerReference:
    name: str
    requested_speed: str
    files: tuple[FileHash, ...]
    fingerprint: str

    def _core(self) -> dict[str, JsonValue]:
        return {
            "name": self.name,
            "requested_speed": self.requested_speed,
            "files": [item.to_dict() for item in self.files],
        }

    @classmethod
    def create(
        cls, *, name: str, requested_speed: str, files: Sequence[FileHash]
    ) -> ViewerReference:
        ordered = tuple(sorted(files, key=lambda item: item.path))
        provisional = cls(
            name=_text(name, "viewer name"),
            requested_speed=_text(requested_speed, "viewer speed"),
            files=ordered,
            fingerprint="",
        )
        if provisional.name != "Observer Rush" or provisional.requested_speed not in {
            "native",
            "1",
            "2",
            "4",
        }:
            raise CampaignSchemaError("viewer has unsupported identity or settings")
        if len({item.path for item in ordered}) != len(ordered):
            raise CampaignSchemaError("viewer contains duplicate file paths")
        for index, item in enumerate(ordered):
            FileHash.from_dict(item.to_dict(), f"viewer.files[{index}]")
        return replace(provisional, fingerprint=_hash_document(provisional._core()))

    def to_dict(self) -> dict[str, JsonValue]:
        return self._core() | {"fingerprint": self.fingerprint}

    @classmethod
    def from_dict(cls, value: object) -> ViewerReference:
        what = "manifest viewer"
        doc = _mapping(value, what)
        _keys(doc, ("name", "requested_speed", "files", "fingerprint"), what)
        raw = doc["files"]
        if not isinstance(raw, list):
            raise CampaignSchemaError(f"{what}.files must be an array")
        result = cls.create(
            name=_text(doc["name"], f"{what}.name"),
            requested_speed=_text(doc["requested_speed"], f"{what}.requested_speed"),
            files=tuple(
                FileHash.from_dict(item, f"{what}.files[{index}]") for index, item in enumerate(raw)
            ),
        )
        if result.fingerprint != _digest(doc["fingerprint"], f"{what}.fingerprint"):
            raise CampaignSchemaError("manifest viewer fingerprint does not verify")
        return result


@dataclass(frozen=True)
class ControlBaseline:
    race: str
    seed: int
    expected_result: CaseResult

    def to_dict(self) -> dict[str, JsonValue]:
        return {"race": self.race, "seed": self.seed, "expected_result": self.expected_result}

    @classmethod
    def from_dict(cls, value: object, what: str) -> ControlBaseline:
        doc = _mapping(value, what)
        _keys(doc, ("race", "seed", "expected_result"), what)
        race = _text(doc["race"], f"{what}.race")
        result = _text(doc["expected_result"], f"{what}.expected_result")
        seed = _integer(doc["seed"], f"{what}.seed")
        if race not in RACES or result not in CASE_RESULTS or seed > MAX_SEED:
            raise CampaignSchemaError(f"{what} has an unsupported race, result, or seed")
        return cls(race=race, seed=seed, expected_result=cast(CaseResult, result))


def _validate_control_baselines(controls: Sequence[ControlBaseline]) -> None:
    if tuple(item.race for item in controls) != tuple(RACES):
        raise CampaignSchemaError("champion controls must contain one ordered baseline per race")
    if len({item.seed for item in controls}) != len(controls):
        raise CampaignSchemaError("champion control seeds must be unique")
    for index, item in enumerate(controls):
        ControlBaseline.from_dict(item.to_dict(), f"champion controls[{index}]")


@dataclass(frozen=True)
class EvaluationEpoch:
    """Content-addressed comparability boundary for every archived outcome."""

    epoch_id: str
    provider: str
    model: str
    expected_returned_model: str
    provider_version: str
    provider_batch: str
    pricing_hash: str
    environment_fingerprint: str
    viewer_fingerprint: str
    map_name: str
    requested_speed: str
    game_seconds: int
    wall_seconds: int
    request_limit: int
    controls: tuple[ControlBaseline, ...]
    fingerprint: str

    def _core(self) -> dict[str, JsonValue]:
        return {
            "epoch_id": self.epoch_id,
            "provider": self.provider,
            "model": self.model,
            "expected_returned_model": self.expected_returned_model,
            "provider_version": self.provider_version,
            "provider_batch": self.provider_batch,
            "pricing_hash": self.pricing_hash,
            "environment_fingerprint": self.environment_fingerprint,
            "viewer_fingerprint": self.viewer_fingerprint,
            "map": self.map_name,
            "requested_speed": self.requested_speed,
            "game_seconds": self.game_seconds,
            "wall_seconds": self.wall_seconds,
            "request_limit": self.request_limit,
            "controls": [item.to_dict() for item in self.controls],
        }

    @classmethod
    def create(
        cls,
        *,
        epoch_id: str,
        pricing: PricingSnapshot,
        environment_fingerprint: str,
        viewer_fingerprint: str,
        controls: Sequence[ControlBaseline],
        provider_version: str | None = None,
        provider_batch: str | None = None,
        map_name: str = MAP,
        requested_speed: str = DEFAULT_REQUESTED_SPEED,
        game_seconds: int = DEFAULT_GAME_SECONDS,
        wall_seconds: int = DEFAULT_WALL_SECONDS,
        request_limit: int = DEFAULT_REQUEST_LIMIT,
    ) -> EvaluationEpoch:
        frozen_controls = tuple(controls)
        _validate_control_baselines(frozen_controls)
        provisional = cls(
            epoch_id=_uuid4_hex(epoch_id, "evaluation epoch ID"),
            provider="typesafe",
            model=_text(pricing.model, "evaluation epoch model"),
            expected_returned_model=_text(
                pricing.expected_returned_model,
                "evaluation epoch expected returned model",
            ),
            provider_version=_text(
                provider_version or pricing.expected_returned_model,
                "evaluation epoch provider version",
            ),
            provider_batch=_text(
                provider_batch or pricing.verified_at,
                "evaluation epoch provider batch",
            ),
            pricing_hash=_digest(pricing.pricing_hash, "evaluation epoch pricing hash"),
            environment_fingerprint=_digest(
                environment_fingerprint,
                "evaluation epoch environment fingerprint",
            ),
            viewer_fingerprint=_digest(
                viewer_fingerprint,
                "evaluation epoch viewer fingerprint",
            ),
            map_name=_text(map_name, "evaluation epoch map"),
            requested_speed=_text(requested_speed, "evaluation epoch speed"),
            game_seconds=_integer(game_seconds, "evaluation epoch game seconds", minimum=1),
            wall_seconds=_integer(wall_seconds, "evaluation epoch wall seconds", minimum=1),
            request_limit=_integer(request_limit, "evaluation epoch request limit", minimum=1),
            controls=frozen_controls,
            fingerprint="",
        )
        if provisional.provider != "typesafe" or provisional.requested_speed not in {
            "native",
            "1",
            "2",
            "4",
        }:
            raise CampaignSchemaError("evaluation epoch has unsupported provider or speed")
        return replace(provisional, fingerprint=_hash_document(provisional._core()))

    def to_dict(self) -> dict[str, JsonValue]:
        return self._core() | {"fingerprint": self.fingerprint}

    @classmethod
    def from_dict(cls, value: object) -> EvaluationEpoch:
        what = "evaluation epoch"
        doc = _mapping(value, what)
        _keys(
            doc,
            (
                "epoch_id",
                "provider",
                "model",
                "expected_returned_model",
                "provider_version",
                "provider_batch",
                "pricing_hash",
                "environment_fingerprint",
                "viewer_fingerprint",
                "map",
                "requested_speed",
                "game_seconds",
                "wall_seconds",
                "request_limit",
                "controls",
                "fingerprint",
            ),
            what,
        )
        raw_controls = doc["controls"]
        if not isinstance(raw_controls, list):
            raise CampaignSchemaError("evaluation epoch controls must be an array")
        pricing = PricingSnapshot(
            model=_text(doc["model"], f"{what}.model"),
            expected_returned_model=_text(
                doc["expected_returned_model"], f"{what}.expected_returned_model"
            ),
            verified_at="2000-01-01T00:00:00Z",
            source_url="epoch://bound-pricing",
            input_nanodollars_per_token=0,
            output_nanodollars_per_token=0,
            max_input_tokens=1,
            pricing_hash=_digest(doc["pricing_hash"], f"{what}.pricing_hash"),
        )
        result = cls.create(
            epoch_id=_uuid4_hex(doc["epoch_id"], f"{what}.epoch_id"),
            pricing=pricing,
            environment_fingerprint=_digest(
                doc["environment_fingerprint"], f"{what}.environment_fingerprint"
            ),
            viewer_fingerprint=_digest(doc["viewer_fingerprint"], f"{what}.viewer_fingerprint"),
            controls=tuple(
                ControlBaseline.from_dict(item, f"{what}.controls[{index}]")
                for index, item in enumerate(raw_controls)
            ),
            provider_version=_text(doc["provider_version"], f"{what}.provider_version"),
            provider_batch=_text(doc["provider_batch"], f"{what}.provider_batch"),
            map_name=_text(doc["map"], f"{what}.map"),
            requested_speed=_text(doc["requested_speed"], f"{what}.requested_speed"),
            game_seconds=_integer(doc["game_seconds"], f"{what}.game_seconds", minimum=1),
            wall_seconds=_integer(doc["wall_seconds"], f"{what}.wall_seconds", minimum=1),
            request_limit=_integer(doc["request_limit"], f"{what}.request_limit", minimum=1),
        )
        if _text(doc["provider"], f"{what}.provider") != "typesafe":
            raise CampaignSchemaError("evaluation epoch provider must be typesafe")
        if result.fingerprint != _digest(doc["fingerprint"], f"{what}.fingerprint"):
            raise CampaignSchemaError("evaluation epoch fingerprint does not verify")
        return result


@dataclass(frozen=True)
class ChampionEntry:
    ordinal: int
    source: SourceReference
    parent_fingerprint: str
    assessment_id: str
    original: bool
    promoted_at: str
    behavior_fingerprint: str
    environment_fingerprint: str
    viewer_fingerprint: str
    evaluation_epoch_fingerprint: str
    controls: tuple[ControlBaseline, ...]
    previous_entry_hash: str
    entry_hash: str

    def _core(self) -> dict[str, JsonValue]:
        return {
            "ordinal": self.ordinal,
            "source": self.source.to_dict(),
            "parent_fingerprint": self.parent_fingerprint,
            "assessment_id": self.assessment_id,
            "original": self.original,
            "promoted_at": self.promoted_at,
            "behavior_fingerprint": self.behavior_fingerprint,
            "environment_fingerprint": self.environment_fingerprint,
            "viewer_fingerprint": self.viewer_fingerprint,
            "evaluation_epoch_fingerprint": self.evaluation_epoch_fingerprint,
            "controls": [item.to_dict() for item in self.controls],
            "previous_entry_hash": self.previous_entry_hash,
        }

    @classmethod
    def create(
        cls,
        *,
        ordinal: int,
        source: SourceReference,
        parent_fingerprint: str,
        assessment_id: str,
        original: bool,
        promoted_at: str,
        behavior_fingerprint: str,
        environment_fingerprint: str,
        viewer_fingerprint: str,
        evaluation_epoch_fingerprint: str,
        controls: Sequence[ControlBaseline],
        previous_entry_hash: str,
    ) -> ChampionEntry:
        if not isinstance(original, bool):
            raise CampaignSchemaError("champion original must be a bool")
        provisional = cls(
            ordinal=_integer(ordinal, "champion ordinal"),
            source=source,
            parent_fingerprint=_digest(parent_fingerprint, "champion parent fingerprint"),
            assessment_id=_uuid4_hex(assessment_id, "champion assessment_id"),
            original=original,
            promoted_at=_utc(promoted_at, "champion promoted_at"),
            behavior_fingerprint=_digest(behavior_fingerprint, "champion behavior fingerprint"),
            environment_fingerprint=_digest(
                environment_fingerprint, "champion environment fingerprint"
            ),
            viewer_fingerprint=_digest(viewer_fingerprint, "champion viewer fingerprint"),
            evaluation_epoch_fingerprint=_digest(
                evaluation_epoch_fingerprint,
                "champion evaluation epoch fingerprint",
            ),
            controls=tuple(controls),
            previous_entry_hash=_digest(previous_entry_hash, "champion previous entry hash"),
            entry_hash="",
        )
        _validate_control_baselines(provisional.controls)
        return replace(provisional, entry_hash=_hash_document(provisional._core()))

    def to_dict(self) -> dict[str, JsonValue]:
        return self._core() | {"entry_hash": self.entry_hash}

    @classmethod
    def from_dict(cls, value: object, what: str, *, trusted_snapshot_root: Path) -> ChampionEntry:
        doc = _mapping(value, what)
        _keys(
            doc,
            (
                "ordinal",
                "source",
                "parent_fingerprint",
                "assessment_id",
                "original",
                "promoted_at",
                "behavior_fingerprint",
                "environment_fingerprint",
                "viewer_fingerprint",
                "evaluation_epoch_fingerprint",
                "controls",
                "previous_entry_hash",
                "entry_hash",
            ),
            what,
        )
        raw_controls = doc["controls"]
        original = doc["original"]
        if not isinstance(raw_controls, list) or not isinstance(original, bool):
            raise CampaignSchemaError(f"{what} controls/original fields are invalid")
        result = cls.create(
            ordinal=_integer(doc["ordinal"], f"{what}.ordinal"),
            source=SourceReference.from_dict(
                doc["source"], f"{what}.source", trusted_root=trusted_snapshot_root
            ),
            parent_fingerprint=_digest(doc["parent_fingerprint"], f"{what}.parent_fingerprint"),
            assessment_id=_uuid4_hex(doc["assessment_id"], f"{what}.assessment_id"),
            original=original,
            promoted_at=_utc(doc["promoted_at"], f"{what}.promoted_at"),
            behavior_fingerprint=_digest(
                doc["behavior_fingerprint"], f"{what}.behavior_fingerprint"
            ),
            environment_fingerprint=_digest(
                doc["environment_fingerprint"], f"{what}.environment_fingerprint"
            ),
            viewer_fingerprint=_digest(doc["viewer_fingerprint"], f"{what}.viewer_fingerprint"),
            evaluation_epoch_fingerprint=_digest(
                doc["evaluation_epoch_fingerprint"],
                f"{what}.evaluation_epoch_fingerprint",
            ),
            controls=tuple(
                ControlBaseline.from_dict(item, f"{what}.controls[{index}]")
                for index, item in enumerate(raw_controls)
            ),
            previous_entry_hash=_digest(doc["previous_entry_hash"], f"{what}.previous_entry_hash"),
        )
        if result.entry_hash != _digest(doc["entry_hash"], f"{what}.entry_hash"):
            raise CampaignSchemaError(f"{what}.entry_hash does not verify")
        return result


@dataclass(frozen=True)
class ChampionRegistry:
    lineage_id: str
    evaluation_epoch: EvaluationEpoch
    entries: tuple[ChampionEntry, ...]
    registry_digest: str

    @property
    def evaluation_epoch_id(self) -> str:
        return self.evaluation_epoch.epoch_id

    @classmethod
    def create(
        cls, *, evaluation_epoch: EvaluationEpoch, entries: Sequence[ChampionEntry]
    ) -> ChampionRegistry:
        ordered = tuple(entries)
        if not ordered:
            raise CampaignSchemaError("champion registry must contain its original anchor")
        lineage = ordered[0].source.fingerprint
        previous = "0" * 64
        seen: set[str] = set()
        assessments: set[str] = set()
        promoted_at: str | None = None
        for index, entry in enumerate(ordered):
            if entry.ordinal != index or entry.previous_entry_hash != previous:
                raise CampaignSchemaError("champion registry hash chain is not append-only")
            if entry.entry_hash != _hash_document(entry._core()):
                raise CampaignSchemaError("champion registry entry hash does not verify")
            if index == 0:
                if not entry.original or entry.parent_fingerprint != entry.source.fingerprint:
                    raise CampaignSchemaError(
                        "first champion must be the permanent original anchor"
                    )
            elif (
                entry.original or entry.parent_fingerprint != ordered[index - 1].source.fingerprint
            ):
                raise CampaignSchemaError("promoted champion has an invalid lineage parent")
            if (
                entry.evaluation_epoch_fingerprint != evaluation_epoch.fingerprint
                or entry.environment_fingerprint != evaluation_epoch.environment_fingerprint
                or entry.viewer_fingerprint != evaluation_epoch.viewer_fingerprint
                or entry.controls != evaluation_epoch.controls
            ):
                raise CampaignSchemaError(
                    "champion entry is not bound to the registry evaluation epoch"
                )
            if entry.source.fingerprint in seen:
                raise CampaignSchemaError("champion registry repeats a source fingerprint")
            if entry.assessment_id in assessments:
                raise CampaignSchemaError("champion registry repeats an assessment_id")
            if promoted_at is not None and entry.promoted_at <= promoted_at:
                raise CampaignSchemaError(
                    "champion registry promotion timestamps must strictly increase"
                )
            seen.add(entry.source.fingerprint)
            assessments.add(entry.assessment_id)
            promoted_at = entry.promoted_at
            previous = entry.entry_hash
        epoch = EvaluationEpoch.from_dict(evaluation_epoch.to_dict())
        core: dict[str, JsonValue] = {
            "lineage_id": lineage,
            "evaluation_epoch": epoch.to_dict(),
            "entries": [entry.to_dict() for entry in ordered],
        }
        return cls(lineage, epoch, ordered, _hash_document(core))

    @classmethod
    def bootstrap(
        cls,
        *,
        original: SourceReference,
        assessment_id: str,
        promoted_at: str,
        behavior_fingerprint: str,
        environment_fingerprint: str,
        viewer_fingerprint: str,
        controls: Sequence[ControlBaseline],
        evaluation_epoch_id: str,
        pricing_snapshot: PricingSnapshot | None = None,
        provider_version: str | None = None,
        provider_batch: str | None = None,
        requested_speed: str = DEFAULT_REQUESTED_SPEED,
    ) -> ChampionRegistry:
        epoch = EvaluationEpoch.create(
            epoch_id=evaluation_epoch_id,
            pricing=pricing_snapshot or default_pricing_snapshot(),
            environment_fingerprint=environment_fingerprint,
            viewer_fingerprint=viewer_fingerprint,
            controls=controls,
            provider_version=provider_version,
            provider_batch=provider_batch,
            requested_speed=requested_speed,
        )
        entry = ChampionEntry.create(
            ordinal=0,
            source=original,
            parent_fingerprint=original.fingerprint,
            assessment_id=assessment_id,
            original=True,
            promoted_at=promoted_at,
            behavior_fingerprint=behavior_fingerprint,
            environment_fingerprint=environment_fingerprint,
            viewer_fingerprint=viewer_fingerprint,
            evaluation_epoch_fingerprint=epoch.fingerprint,
            controls=controls,
            previous_entry_hash="0" * 64,
        )
        return cls.create(evaluation_epoch=epoch, entries=(entry,))

    def append(
        self,
        *,
        source: SourceReference,
        parent_fingerprint: str,
        assessment_id: str,
        promoted_at: str,
        behavior_fingerprint: str,
        environment_fingerprint: str,
        viewer_fingerprint: str,
        controls: Sequence[ControlBaseline],
    ) -> ChampionRegistry:
        if parent_fingerprint != self.entries[-1].source.fingerprint:
            raise CampaignSchemaError("promoted champion parent is stale")
        entry = ChampionEntry.create(
            ordinal=len(self.entries),
            source=source,
            parent_fingerprint=parent_fingerprint,
            assessment_id=assessment_id,
            original=False,
            promoted_at=promoted_at,
            behavior_fingerprint=behavior_fingerprint,
            environment_fingerprint=environment_fingerprint,
            viewer_fingerprint=viewer_fingerprint,
            evaluation_epoch_fingerprint=self.evaluation_epoch.fingerprint,
            controls=controls,
            previous_entry_hash=self.entries[-1].entry_hash,
        )
        return ChampionRegistry.create(
            evaluation_epoch=self.evaluation_epoch, entries=(*self.entries, entry)
        )

    def entry(self, fingerprint: str) -> ChampionEntry:
        for entry in self.entries:
            if entry.source.fingerprint == fingerprint:
                return entry
        raise CampaignSchemaError("current parent is not an accepted registry champion")

    def original(self) -> ChampionEntry:
        return self.entries[0]

    def distinct_for(self, parent: ChampionEntry) -> ChampionEntry | None:
        for entry in reversed(self.entries):
            if (
                not entry.original
                and entry.source.fingerprint != parent.source.fingerprint
                and entry.source.fingerprint != self.lineage_id
                and entry.behavior_fingerprint != parent.behavior_fingerprint
            ):
                return entry
        return None

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "schema_version": SCHEMA_VERSION,
            "lineage_id": self.lineage_id,
            "evaluation_epoch": self.evaluation_epoch.to_dict(),
            "entries": [entry.to_dict() for entry in self.entries],
            "registry_digest": self.registry_digest,
        }

    @classmethod
    def from_dict(cls, value: object, *, trusted_snapshot_root: Path) -> ChampionRegistry:
        what = "champion registry"
        doc = _mapping(value, what)
        _keys(
            doc,
            (
                "schema_version",
                "lineage_id",
                "evaluation_epoch",
                "entries",
                "registry_digest",
            ),
            what,
        )
        if _integer(doc["schema_version"], f"{what}.schema_version", minimum=1) != SCHEMA_VERSION:
            raise CampaignSchemaError("champion registry has an unsupported schema_version")
        raw = doc["entries"]
        if not isinstance(raw, list):
            raise CampaignSchemaError("champion registry entries must be an array")
        result = cls.create(
            evaluation_epoch=EvaluationEpoch.from_dict(doc["evaluation_epoch"]),
            entries=tuple(
                ChampionEntry.from_dict(
                    item,
                    f"{what}.entries[{index}]",
                    trusted_snapshot_root=trusted_snapshot_root,
                )
                for index, item in enumerate(raw)
            ),
        )
        if result.lineage_id != _digest(doc["lineage_id"], f"{what}.lineage_id"):
            raise CampaignSchemaError(
                "champion registry lineage does not equal its original anchor"
            )
        if result.registry_digest != _digest(doc["registry_digest"], f"{what}.registry_digest"):
            raise CampaignSchemaError("champion registry digest does not verify")
        return result


def read_champion_registry(
    path: Path,
    *,
    registry_root: Path,
    trusted_snapshot_root: Path,
) -> ChampionRegistry:
    source = _trusted_path(
        path,
        trusted_root=registry_root,
        what="champion registry path",
        must_exist=True,
    )
    data = _read_limited(source, limit=MAX_REGISTRY_BYTES, what="champion registry")
    return ChampionRegistry.from_dict(
        _parse_json(data, what="champion registry", limit=MAX_REGISTRY_BYTES),
        trusted_snapshot_root=trusted_snapshot_root,
    )


@dataclass(frozen=True)
class SeedReservation:
    version: int
    campaign_id: str
    screen_seeds: tuple[int, ...]
    control_seeds: tuple[int, ...]
    promotion_seeds: tuple[int, ...]
    previous_digest: str
    reservation_digest: str

    @property
    def seeds(self) -> tuple[int, ...]:
        """The sealed promotion panel retained for the original public contract."""

        return self.promotion_seeds

    @property
    def exposed_seeds(self) -> frozenset[int]:
        return frozenset((*self.screen_seeds, *self.control_seeds, *self.promotion_seeds))

    def _core(self) -> dict[str, JsonValue]:
        return {
            "version": self.version,
            "campaign_id": self.campaign_id,
            "screen_seeds": list(self.screen_seeds),
            "control_seeds": list(self.control_seeds),
            "promotion_seeds": list(self.promotion_seeds),
            "previous_digest": self.previous_digest,
        }

    @classmethod
    def create(
        cls,
        *,
        version: int,
        campaign_id: str,
        screen_seeds: Sequence[int],
        control_seeds: Sequence[int],
        promotion_seeds: Sequence[int],
        previous_digest: str,
    ) -> SeedReservation:
        screens = tuple(_integer(seed, "reserved screen seed") for seed in screen_seeds)
        controls = tuple(_integer(seed, "reserved control seed") for seed in control_seeds)
        selected = tuple(_integer(seed, "reserved promotion seed") for seed in promotion_seeds)
        if (
            len(screens) != len(RACES)
            or len(controls) != len(RACES)
            or len(selected) != PROMOTION_SEED_COUNT
            or len(set(selected)) != len(selected)
        ):
            raise CampaignSchemaError("seed reservation must contain three unique seeds")
        if any(seed > MAX_SEED for seed in (*screens, *controls, *selected)):
            raise CampaignSchemaError("seed reservation exceeds MAX_SEED")
        provisional = cls(
            version=_integer(version, "seed reservation version", minimum=1),
            campaign_id=_uuid4_hex(campaign_id, "seed reservation campaign_id"),
            screen_seeds=screens,
            control_seeds=controls,
            promotion_seeds=selected,
            previous_digest=_digest(previous_digest, "seed reservation previous_digest"),
            reservation_digest="",
        )
        return replace(provisional, reservation_digest=_hash_document(provisional._core()))

    def to_dict(self) -> dict[str, JsonValue]:
        return self._core() | {"reservation_digest": self.reservation_digest}

    @classmethod
    def from_dict(cls, value: object, what: str) -> SeedReservation:
        doc = _mapping(value, what)
        _keys(
            doc,
            (
                "version",
                "campaign_id",
                "screen_seeds",
                "control_seeds",
                "promotion_seeds",
                "previous_digest",
                "reservation_digest",
            ),
            what,
        )
        names = ("screen_seeds", "control_seeds", "promotion_seeds")
        if not all(isinstance(doc[name], list) for name in names):
            raise CampaignSchemaError(f"{what} seed fields must be arrays")
        result = cls.create(
            version=_integer(doc["version"], f"{what}.version", minimum=1),
            campaign_id=_uuid4_hex(doc["campaign_id"], f"{what}.campaign_id"),
            screen_seeds=tuple(
                _integer(item, f"{what}.screen_seeds[{index}]")
                for index, item in enumerate(cast(list[object], doc["screen_seeds"]))
            ),
            control_seeds=tuple(
                _integer(item, f"{what}.control_seeds[{index}]")
                for index, item in enumerate(cast(list[object], doc["control_seeds"]))
            ),
            promotion_seeds=tuple(
                _integer(item, f"{what}.promotion_seeds[{index}]")
                for index, item in enumerate(cast(list[object], doc["promotion_seeds"]))
            ),
            previous_digest=_digest(doc["previous_digest"], f"{what}.previous_digest"),
        )
        if result.reservation_digest != _digest(
            doc["reservation_digest"], f"{what}.reservation_digest"
        ):
            raise CampaignSchemaError(f"{what}.reservation_digest does not verify")
        return result


@dataclass(frozen=True)
class ExposedSeedInventory:
    lineage_id: str
    reservations: tuple[SeedReservation, ...]
    inventory_digest: str

    @classmethod
    def create(
        cls, *, lineage_id: str, reservations: Sequence[SeedReservation]
    ) -> ExposedSeedInventory:
        lineage = _digest(lineage_id, "seed inventory lineage_id")
        ordered = tuple(reservations)
        previous = "0" * 64
        exposed: set[int] = set()
        for index, reservation in enumerate(ordered, start=1):
            if reservation.version != index or reservation.previous_digest != previous:
                raise CampaignSchemaError("seed inventory is not an append-only hash chain")
            if reservation.reservation_digest != _hash_document(reservation._core()):
                raise CampaignSchemaError("seed reservation digest does not verify")
            if exposed & set(reservation.promotion_seeds):
                raise CampaignSchemaError(
                    "seed inventory replays a previously exposed promotion seed"
                )
            exposed.update(reservation.exposed_seeds)
            previous = reservation.reservation_digest
        core: dict[str, JsonValue] = {
            "lineage_id": lineage,
            "reservations": [item.to_dict() for item in ordered],
        }
        return cls(lineage, ordered, _hash_document(core))

    @classmethod
    def empty(cls, lineage_id: str) -> ExposedSeedInventory:
        return cls.create(lineage_id=lineage_id, reservations=())

    @property
    def exposed_seeds(self) -> frozenset[int]:
        return frozenset(seed for item in self.reservations for seed in item.exposed_seeds)

    def reserve(
        self,
        campaign_id: str,
        *,
        screen_seeds: Sequence[int],
        control_seeds: Sequence[int],
        promotion_seeds: Sequence[int],
    ) -> ExposedSeedInventory:
        if self.exposed_seeds & set(promotion_seeds):
            raise CampaignSchemaError("promotion seeds were exposed earlier in this lineage")
        previous = self.reservations[-1].reservation_digest if self.reservations else "0" * 64
        reservation = SeedReservation.create(
            version=len(self.reservations) + 1,
            campaign_id=campaign_id,
            screen_seeds=screen_seeds,
            control_seeds=control_seeds,
            promotion_seeds=promotion_seeds,
            previous_digest=previous,
        )
        return ExposedSeedInventory.create(
            lineage_id=self.lineage_id, reservations=(*self.reservations, reservation)
        )

    def without_last(self) -> ExposedSeedInventory:
        if not self.reservations:
            return self
        return ExposedSeedInventory.create(
            lineage_id=self.lineage_id, reservations=self.reservations[:-1]
        )

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "schema_version": SCHEMA_VERSION,
            "lineage_id": self.lineage_id,
            "reservations": [item.to_dict() for item in self.reservations],
            "inventory_digest": self.inventory_digest,
        }

    @classmethod
    def from_dict(cls, value: object) -> ExposedSeedInventory:
        what = "exposed seed inventory"
        doc = _mapping(value, what)
        _keys(
            doc,
            ("schema_version", "lineage_id", "reservations", "inventory_digest"),
            what,
        )
        if _integer(doc["schema_version"], f"{what}.schema_version", minimum=1) != SCHEMA_VERSION:
            raise CampaignSchemaError("seed inventory has an unsupported schema_version")
        raw = doc["reservations"]
        if not isinstance(raw, list):
            raise CampaignSchemaError("seed inventory reservations must be an array")
        result = cls.create(
            lineage_id=_digest(doc["lineage_id"], f"{what}.lineage_id"),
            reservations=tuple(
                SeedReservation.from_dict(item, f"{what}.reservations[{index}]")
                for index, item in enumerate(raw)
            ),
        )
        if result.inventory_digest != _digest(doc["inventory_digest"], f"{what}.inventory_digest"):
            raise CampaignSchemaError("seed inventory digest does not verify")
        return result


@dataclass(frozen=True)
class ChampionWeight:
    fingerprint: str
    weight_millionths: int
    roles: tuple[WeightRole, ...]

    @property
    def weight(self) -> float:
        return self.weight_millionths / WEIGHT_SCALE

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "fingerprint": self.fingerprint,
            "weight_millionths": self.weight_millionths,
            "roles": list(self.roles),
        }

    @classmethod
    def from_dict(cls, value: object, what: str) -> ChampionWeight:
        doc = _mapping(value, what)
        _keys(doc, ("fingerprint", "weight_millionths", "roles"), what)
        raw = doc["roles"]
        if not isinstance(raw, list) or not raw:
            raise CampaignSchemaError(f"{what}.roles must be a non-empty array")
        roles: list[WeightRole] = []
        allowed = {"current_parent", "original_anchor", "distinct_champion"}
        for index, item in enumerate(raw):
            role = _text(item, f"{what}.roles[{index}]")
            if role not in allowed or role in roles:
                raise CampaignSchemaError(f"{what}.roles contains an invalid or repeated role")
            roles.append(cast(WeightRole, role))
        return cls(
            fingerprint=_digest(doc["fingerprint"], f"{what}.fingerprint"),
            weight_millionths=_integer(
                doc["weight_millionths"], f"{what}.weight_millionths", minimum=1
            ),
            roles=tuple(roles),
        )


def coalesce_champion_weights(
    current_parent: SourceReference,
    original_anchor: SourceReference,
    distinct_champion: SourceReference | None,
) -> tuple[ChampionWeight, ...]:
    role_sources: tuple[tuple[WeightRole, SourceReference, int], ...] = (
        ("current_parent", current_parent, 500_000),
        ("original_anchor", original_anchor, 250_000),
        (
            "distinct_champion",
            original_anchor if distinct_champion is None else distinct_champion,
            250_000,
        ),
    )
    order: list[str] = []
    weights: dict[str, int] = {}
    roles: dict[str, list[WeightRole]] = {}
    for role, source, weight in role_sources:
        if source.fingerprint not in weights:
            order.append(source.fingerprint)
            weights[source.fingerprint] = 0
            roles[source.fingerprint] = []
        weights[source.fingerprint] += weight
        roles[source.fingerprint].append(role)
    return tuple(
        ChampionWeight(
            fingerprint=fingerprint,
            weight_millionths=weights[fingerprint],
            roles=tuple(roles[fingerprint]),
        )
        for fingerprint in order
    )


def _project_dependencies(repo_root: Path) -> tuple[DependencyVersion, ...]:
    try:
        pyproject = _trusted_path(
            repo_root / "pyproject.toml",
            trusted_root=repo_root,
            what="project metadata",
            must_exist=True,
        )
        project = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        metadata = project["project"]
        declared = metadata["dependencies"]
        optional = metadata.get("optional-dependencies", {})
        viewer = optional.get("viewer", []) if isinstance(optional, dict) else []
    except (OSError, KeyError, TypeError, tomllib.TOMLDecodeError) as exc:
        raise CampaignInfrastructureError(
            f"cannot read project dependencies: {safe_exception_text(exc)}"
        ) from exc
    if not isinstance(declared, list) or not isinstance(viewer, list):
        raise CampaignSchemaError("project and viewer dependencies must be arrays")
    names: set[str] = set()
    for raw in (*declared, *viewer):
        if not isinstance(raw, str):
            raise CampaignSchemaError("project dependency names must be strings")
        match = re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", raw)
        if match is None:
            raise CampaignSchemaError(f"cannot parse project dependency {raw!r}")
        names.add(match.group().lower().replace("_", "-"))
    versions: list[DependencyVersion] = []
    for name in sorted(names):
        try:
            installed = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError as exc:
            raise CampaignInfrastructureError(
                f"required dependency {name!r} is not installed"
            ) from exc
        versions.append(DependencyVersion(name, installed))
    return tuple(versions)


def _sc2_facts(map_name: str) -> tuple[str, Path]:
    from orchestrator.paths import resolve_sc2_path

    try:
        configured = resolve_sc2_path()
        _reject_path_spelling(configured, "SC2 installation root")
        _walk_existing_components(configured, "SC2 installation root")
        root = configured.resolve(strict=True)
        versions = root / "Versions"
        builds = sorted(
            (
                entry.name
                for entry in versions.iterdir()
                if entry.is_dir() and not _is_reparse(entry) and entry.name.startswith("Base")
            ),
            key=lambda name: int(name.removeprefix("Base")),
        )
        maps = root / ("maps" if (root / "maps").is_dir() else "Maps")
        matches = sorted(path for path in maps.rglob(f"{map_name}.SC2Map") if path.is_file())
    except (OSError, RuntimeError, ValueError) as exc:
        raise CampaignInfrastructureError(
            f"cannot fingerprint the SC2 environment: {safe_exception_text(exc)}"
        ) from exc
    if not builds or len(matches) != 1:
        raise CampaignInfrastructureError("SC2 build or the unique campaign map is unavailable")
    map_path = _trusted_path(
        matches[0],
        trusted_root=root,
        what="SC2 campaign map",
        must_exist=True,
    )
    return builds[-1], map_path


def collect_environment(repo_root: Path, *, map_name: str = MAP) -> EnvironmentReference:
    root = _trusted_path(repo_root, trusted_root=repo_root, what="repository root", must_exist=True)
    build, map_path = _sc2_facts(map_name)
    return EnvironmentReference.create(
        platform_name=f"{sys.platform};{platform.machine()};{platform.version()}",
        python=(
            f"{platform.python_implementation()} {platform.python_version()} "
            f"{sysconfig.get_platform()}"
        ),
        sc2_build=build,
        map_name=map_name,
        map_sha256=_hash_file(map_path),
        uv_lock_sha256=_hash_file(
            _trusted_path(
                root / "uv.lock",
                trusted_root=root,
                what="dependency lock",
                must_exist=True,
            )
        ),
        dependencies=_project_dependencies(root),
    )


def collect_viewer_reference(
    repo_root: Path, *, requested_speed: str = DEFAULT_REQUESTED_SPEED
) -> ViewerReference:
    root = _trusted_path(repo_root, trusted_root=repo_root, what="repository root", must_exist=True)
    return ViewerReference.create(
        name="Observer Rush",
        requested_speed=requested_speed,
        files=tuple(
            FileHash(
                relative,
                _hash_file(
                    _trusted_path(
                        root / relative,
                        trusted_root=root,
                        what="viewer source file",
                        must_exist=True,
                    )
                ),
            )
            for relative in _VIEWER_FILES
        ),
    )


def freeze_critical_suite(repo_root: Path, test_ids: Sequence[str]) -> tuple[FileHash, ...]:
    root = _trusted_path(repo_root, trusted_root=repo_root, what="repository root", must_exist=True)
    files: set[str] = set(_CRITICAL_SUPPORT_FILES)
    for test_id in test_ids:
        match = _TEST_ID_RE.fullmatch(test_id)
        if match is None:
            raise CampaignSchemaError(f"invalid critical-suite test ID {test_id!r}")
        relative, function = test_id.split("::", 1)
        path = _trusted_path(
            root / relative,
            trusted_root=root,
            what="critical-suite test file",
            must_exist=True,
        )
        try:
            source = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise CampaignInfrastructureError(
                f"critical-suite file is missing: {relative}"
            ) from exc
        if (
            re.search(
                rf"^(?:async\s+)?def {re.escape(function)}\s*\(",
                source,
                re.MULTILINE,
            )
            is None
        ):
            raise CampaignSchemaError(f"critical-suite test is missing: {test_id}")
        files.add(relative)
    result: list[FileHash] = []
    for relative in sorted(files):
        path = _trusted_path(
            root / relative,
            trusted_root=root,
            what="critical-suite support file",
            must_exist=True,
        )
        if not path.is_file():
            raise CampaignSchemaError(f"critical-suite support file is missing: {relative}")
        result.append(FileHash(relative, _hash_file(path)))
    return tuple(result)


def validate_critical_suite(
    repo_root: Path,
    test_ids: Sequence[str],
    frozen_files: Sequence[FileHash] | None = None,
) -> tuple[FileHash, ...]:
    actual = freeze_critical_suite(repo_root, test_ids)
    if frozen_files is not None and tuple(frozen_files) != actual:
        raise CampaignSchemaError(
            "critical-suite test or fixture content changed after preparation"
        )
    return actual


@dataclass(frozen=True)
class CampaignCase:
    case_id: str
    role: CaseRole
    source_fingerprint: str
    map_name: str
    race: str
    difficulty: int
    seed: int
    requested_speed: str
    game_seconds: int
    wall_seconds: int
    request_limit: int
    assessment_id: str
    evaluation_epoch_id: str
    evaluation_epoch_fingerprint: str
    order: int

    @property
    def stratum(self) -> tuple[str, int]:
        return (self.race, self.difficulty)

    @property
    def configuration_hash(self) -> str:
        core: dict[str, JsonValue] = {
            "role": self.role,
            "source_fingerprint": self.source_fingerprint,
            "map": self.map_name,
            "race": self.race,
            "difficulty": self.difficulty,
            "seed": self.seed,
            "requested_speed": self.requested_speed,
            "game_seconds": self.game_seconds,
            "wall_seconds": self.wall_seconds,
            "request_limit": self.request_limit,
            "assessment_id": self.assessment_id,
            "evaluation_epoch_id": self.evaluation_epoch_id,
            "evaluation_epoch_fingerprint": self.evaluation_epoch_fingerprint,
        }
        return _hash_document(core)

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "case_id": self.case_id,
            "role": self.role,
            "source_fingerprint": self.source_fingerprint,
            "map": self.map_name,
            "race": self.race,
            "difficulty": self.difficulty,
            "seed": self.seed,
            "requested_speed": self.requested_speed,
            "game_seconds": self.game_seconds,
            "wall_seconds": self.wall_seconds,
            "request_limit": self.request_limit,
            "assessment_id": self.assessment_id,
            "evaluation_epoch_id": self.evaluation_epoch_id,
            "evaluation_epoch_fingerprint": self.evaluation_epoch_fingerprint,
            "order": self.order,
            "configuration_hash": self.configuration_hash,
        }

    @classmethod
    def from_dict(cls, value: object, what: str) -> CampaignCase:
        doc = _mapping(value, what)
        _keys(
            doc,
            (
                "case_id",
                "role",
                "source_fingerprint",
                "map",
                "race",
                "difficulty",
                "seed",
                "requested_speed",
                "game_seconds",
                "wall_seconds",
                "request_limit",
                "assessment_id",
                "evaluation_epoch_id",
                "evaluation_epoch_fingerprint",
                "order",
                "configuration_hash",
            ),
            what,
        )
        role = _text(doc["role"], f"{what}.role")
        race = _text(doc["race"], f"{what}.race")
        if role not in {"screen", "promotion", "control"} or race not in RACES:
            raise CampaignSchemaError(f"{what} has an invalid role or race")
        result = cls(
            case_id=_uuid4_hex(doc["case_id"], f"{what}.case_id"),
            role=cast(CaseRole, role),
            source_fingerprint=_digest(doc["source_fingerprint"], f"{what}.source_fingerprint"),
            map_name=_text(doc["map"], f"{what}.map"),
            race=race,
            difficulty=_integer(doc["difficulty"], f"{what}.difficulty", minimum=1),
            seed=_integer(doc["seed"], f"{what}.seed"),
            requested_speed=_text(doc["requested_speed"], f"{what}.requested_speed"),
            game_seconds=_integer(doc["game_seconds"], f"{what}.game_seconds", minimum=1),
            wall_seconds=_integer(doc["wall_seconds"], f"{what}.wall_seconds", minimum=1),
            request_limit=_integer(doc["request_limit"], f"{what}.request_limit", minimum=1),
            assessment_id=_uuid4_hex(doc["assessment_id"], f"{what}.assessment_id"),
            evaluation_epoch_id=_uuid4_hex(
                doc["evaluation_epoch_id"], f"{what}.evaluation_epoch_id"
            ),
            evaluation_epoch_fingerprint=_digest(
                doc["evaluation_epoch_fingerprint"],
                f"{what}.evaluation_epoch_fingerprint",
            ),
            order=_integer(doc["order"], f"{what}.order"),
        )
        if result.difficulty > 10 or result.seed > MAX_SEED:
            raise CampaignSchemaError(f"{what} has an out-of-range difficulty or seed")
        if result.configuration_hash != _digest(
            doc["configuration_hash"], f"{what}.configuration_hash"
        ):
            raise CampaignSchemaError(f"{what}.configuration_hash does not verify")
        return result


@dataclass(frozen=True)
class ControlExpectation:
    case_id: str
    configuration_hash: str
    source_fingerprint: str
    expected_result: CaseResult

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "case_id": self.case_id,
            "configuration_hash": self.configuration_hash,
            "source_fingerprint": self.source_fingerprint,
            "expected_result": self.expected_result,
        }

    @classmethod
    def from_dict(cls, value: object, what: str) -> ControlExpectation:
        doc = _mapping(value, what)
        _keys(doc, ("case_id", "configuration_hash", "source_fingerprint", "expected_result"), what)
        result = _text(doc["expected_result"], f"{what}.expected_result")
        if result not in CASE_RESULTS:
            raise CampaignSchemaError(f"{what}.expected_result is invalid")
        return cls(
            case_id=_uuid4_hex(doc["case_id"], f"{what}.case_id"),
            configuration_hash=_digest(doc["configuration_hash"], f"{what}.configuration_hash"),
            source_fingerprint=_digest(doc["source_fingerprint"], f"{what}.source_fingerprint"),
            expected_result=cast(CaseResult, result),
        )


@dataclass(frozen=True)
class CampaignManifest:
    campaign_id: str
    created_at: str
    mode: Mode
    model: str
    pricing_snapshot: PricingSnapshot
    budget_nanodollars: int
    window_seconds: int
    sources: tuple[SourceReference, ...]
    parent_fingerprint: str
    candidate_fingerprint: str
    original_anchor_fingerprint: str
    environment: EnvironmentReference
    viewer: ViewerReference
    development_seed: int
    promotion_seeds: tuple[int, ...]
    cases: tuple[CampaignCase, ...]
    control_expectations: tuple[ControlExpectation, ...]
    champion_weights: tuple[ChampionWeight, ...]
    champion_registry: ChampionRegistry
    seed_inventory: ExposedSeedInventory
    scoring_rule_version: str
    critical_suite: tuple[str, ...]
    critical_suite_files: tuple[FileHash, ...]
    critical_suite_hash: str
    assessment_id: str
    evaluation_epoch_id: str

    @property
    def no_change(self) -> bool:
        return self.parent_fingerprint == self.candidate_fingerprint

    def source(self, fingerprint: str) -> SourceReference:
        for source in self.sources:
            if source.fingerprint == fingerprint:
                return source
        raise CampaignSchemaError(f"manifest does not contain source {fingerprint}")

    def case(self, case_id: str) -> CampaignCase:
        for case in self.cases:
            if case.case_id == case_id:
                return case
        raise CampaignSchemaError("campaign evidence names an absent case")

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "schema_version": SCHEMA_VERSION,
            "campaign_id": self.campaign_id,
            "created_at": self.created_at,
            "mode": self.mode,
            "model": self.model,
            "pricing_snapshot": self.pricing_snapshot.to_dict(),
            "pricing_hash": self.pricing_snapshot.pricing_hash,
            "budget_nanodollars": self.budget_nanodollars,
            "window_seconds": self.window_seconds,
            "sources": [source.to_dict() for source in self.sources],
            "parent_fingerprint": self.parent_fingerprint,
            "candidate_fingerprint": self.candidate_fingerprint,
            "original_anchor_fingerprint": self.original_anchor_fingerprint,
            "environment": self.environment.to_dict(),
            "environment_fingerprint": self.environment.fingerprint,
            "viewer": self.viewer.to_dict(),
            "development_seed": self.development_seed,
            "promotion_seeds": list(self.promotion_seeds),
            "cases": [case.to_dict() for case in self.cases],
            "control_expectations": [item.to_dict() for item in self.control_expectations],
            "champion_weights": [weight.to_dict() for weight in self.champion_weights],
            "champion_registry": self.champion_registry.to_dict(),
            "seed_inventory": self.seed_inventory.to_dict(),
            "scoring_rule_version": self.scoring_rule_version,
            "critical_suite": list(self.critical_suite),
            "critical_suite_files": [item.to_dict() for item in self.critical_suite_files],
            "critical_suite_hash": self.critical_suite_hash,
            "assessment_id": self.assessment_id,
            "evaluation_epoch_id": self.evaluation_epoch_id,
        }

    @classmethod
    def from_dict(
        cls,
        value: object,
        *,
        trusted_snapshot_root: Path,
        repo_root: Path | None = None,
    ) -> CampaignManifest:
        what = MANIFEST_FILE
        doc = _mapping(value, what)
        expected = (
            "schema_version",
            "campaign_id",
            "created_at",
            "mode",
            "model",
            "pricing_snapshot",
            "pricing_hash",
            "budget_nanodollars",
            "window_seconds",
            "sources",
            "parent_fingerprint",
            "candidate_fingerprint",
            "original_anchor_fingerprint",
            "environment",
            "environment_fingerprint",
            "viewer",
            "development_seed",
            "promotion_seeds",
            "cases",
            "control_expectations",
            "champion_weights",
            "champion_registry",
            "seed_inventory",
            "scoring_rule_version",
            "critical_suite",
            "critical_suite_files",
            "critical_suite_hash",
            "assessment_id",
            "evaluation_epoch_id",
        )
        _keys(doc, expected, what)
        if _integer(doc["schema_version"], "manifest schema_version", minimum=1) != SCHEMA_VERSION:
            raise CampaignSchemaError("manifest has an unsupported schema_version")
        mode = _text(doc["mode"], "manifest mode")
        if mode not in {"prepared", "advised"}:
            raise CampaignSchemaError("manifest mode is invalid")
        names = (
            "sources",
            "promotion_seeds",
            "cases",
            "control_expectations",
            "champion_weights",
            "critical_suite",
            "critical_suite_files",
        )
        if not all(isinstance(doc[name], list) for name in names):
            raise CampaignSchemaError("manifest collection fields must be arrays")
        sources_raw = cast(list[object], doc["sources"])
        seeds_raw = cast(list[object], doc["promotion_seeds"])
        cases_raw = cast(list[object], doc["cases"])
        controls_raw = cast(list[object], doc["control_expectations"])
        weights_raw = cast(list[object], doc["champion_weights"])
        suite_raw = cast(list[object], doc["critical_suite"])
        files_raw = cast(list[object], doc["critical_suite_files"])
        pricing = PricingSnapshot.from_dict(doc["pricing_snapshot"])
        environment = EnvironmentReference.from_dict(doc["environment"])
        viewer = ViewerReference.from_dict(doc["viewer"])
        suite = tuple(_text(item, "critical_suite item") for item in suite_raw)
        suite_files = tuple(
            FileHash.from_dict(item, f"critical_suite_files[{index}]")
            for index, item in enumerate(files_raw)
        )
        suite_hash = _hash_document(
            {"test_ids": list(suite), "files": [item.to_dict() for item in suite_files]}
        )
        result = cls(
            campaign_id=_uuid4_hex(doc["campaign_id"], "manifest campaign_id"),
            created_at=_utc(doc["created_at"], "manifest created_at"),
            mode=cast(Mode, mode),
            model=_text(doc["model"], "manifest model"),
            pricing_snapshot=pricing,
            budget_nanodollars=_integer(
                doc["budget_nanodollars"], "manifest budget_nanodollars", minimum=1
            ),
            window_seconds=_integer(doc["window_seconds"], "manifest window_seconds", minimum=1),
            sources=tuple(
                SourceReference.from_dict(
                    item,
                    f"manifest sources[{index}]",
                    trusted_root=trusted_snapshot_root,
                )
                for index, item in enumerate(sources_raw)
            ),
            parent_fingerprint=_digest(doc["parent_fingerprint"], "manifest parent_fingerprint"),
            candidate_fingerprint=_digest(
                doc["candidate_fingerprint"], "manifest candidate_fingerprint"
            ),
            original_anchor_fingerprint=_digest(
                doc["original_anchor_fingerprint"], "manifest original_anchor_fingerprint"
            ),
            environment=environment,
            viewer=viewer,
            development_seed=_integer(doc["development_seed"], "manifest development_seed"),
            promotion_seeds=tuple(
                _integer(item, f"manifest promotion_seeds[{index}]")
                for index, item in enumerate(seeds_raw)
            ),
            cases=tuple(
                CampaignCase.from_dict(item, f"manifest cases[{index}]")
                for index, item in enumerate(cases_raw)
            ),
            control_expectations=tuple(
                ControlExpectation.from_dict(item, f"manifest control_expectations[{index}]")
                for index, item in enumerate(controls_raw)
            ),
            champion_weights=tuple(
                ChampionWeight.from_dict(item, f"manifest champion_weights[{index}]")
                for index, item in enumerate(weights_raw)
            ),
            champion_registry=ChampionRegistry.from_dict(
                doc["champion_registry"], trusted_snapshot_root=trusted_snapshot_root
            ),
            seed_inventory=ExposedSeedInventory.from_dict(doc["seed_inventory"]),
            scoring_rule_version=_text(
                doc["scoring_rule_version"], "manifest scoring_rule_version"
            ),
            critical_suite=suite,
            critical_suite_files=suite_files,
            critical_suite_hash=suite_hash,
            assessment_id=_uuid4_hex(doc["assessment_id"], "manifest assessment_id"),
            evaluation_epoch_id=_uuid4_hex(
                doc["evaluation_epoch_id"], "manifest evaluation_epoch_id"
            ),
        )
        if pricing.pricing_hash != _digest(doc["pricing_hash"], "manifest pricing_hash"):
            raise CampaignSchemaError("manifest pricing_hash disagrees with pricing_snapshot")
        if environment.fingerprint != _digest(
            doc["environment_fingerprint"], "manifest environment_fingerprint"
        ):
            raise CampaignSchemaError("manifest environment fingerprint disagrees")
        if suite_hash != _digest(doc["critical_suite_hash"], "manifest critical_suite_hash"):
            raise CampaignSchemaError("manifest critical-suite hash does not verify")
        _validate_manifest(
            result,
            trusted_snapshot_root=trusted_snapshot_root,
            repo_root=repo_root,
            verify_sources=False,
        )
        return result


def _source_order(*sources: SourceReference) -> tuple[SourceReference, ...]:
    seen: set[str] = set()
    result: list[SourceReference] = []
    for source in sources:
        if source.fingerprint not in seen:
            seen.add(source.fingerprint)
            result.append(source)
    return tuple(result)


def _development_seeds(seed: int) -> tuple[int, ...]:
    generator = random.Random(seed)
    selected: list[int] = []
    while len(selected) < len(RACES):
        candidate = generator.randrange(MAX_SEED + 1)
        if candidate not in selected:
            selected.append(candidate)
    return tuple(selected)


def _draw_promotion_seeds(
    randbelow: Callable[[int], int], excluded: frozenset[int]
) -> tuple[int, ...]:
    selected: list[int] = []
    for _attempt in range(10_000):
        candidate = randbelow(MAX_SEED + 1)
        if isinstance(candidate, bool) or not isinstance(candidate, int):
            raise CampaignSchemaError("promotion seed generator returned a non-integer")
        if candidate < 0 or candidate > MAX_SEED:
            raise CampaignSchemaError("promotion seed generator returned an out-of-range value")
        if candidate not in excluded and candidate not in selected:
            selected.append(candidate)
            if len(selected) == PROMOTION_SEED_COUNT:
                return tuple(selected)
    raise CampaignSchemaError("promotion seed generator could not produce three fresh seeds")


def _case(
    *,
    role: CaseRole,
    source: str,
    race: str,
    difficulty: int,
    seed: int,
    speed: str,
    assessment_id: str,
    evaluation_epoch_id: str,
    evaluation_epoch_fingerprint: str,
    order: int,
    id_factory: Callable[[], str],
) -> CampaignCase:
    return CampaignCase(
        case_id=_uuid4_hex(id_factory(), "generated case_id"),
        role=role,
        source_fingerprint=source,
        map_name=MAP,
        race=race,
        difficulty=difficulty,
        seed=seed,
        requested_speed=speed,
        game_seconds=DEFAULT_GAME_SECONDS,
        wall_seconds=DEFAULT_WALL_SECONDS,
        request_limit=DEFAULT_REQUEST_LIMIT,
        assessment_id=assessment_id,
        evaluation_epoch_id=evaluation_epoch_id,
        evaluation_epoch_fingerprint=evaluation_epoch_fingerprint,
        order=order,
    )


def _materialize_cases(
    *,
    parent: str,
    candidate: str,
    reference_fingerprints: Sequence[str],
    screen_seeds: Sequence[int],
    controls: Sequence[ControlBaseline],
    promotion_seeds: Sequence[int],
    speed: str,
    assessment_id: str,
    evaluation_epoch_id: str,
    evaluation_epoch_fingerprint: str,
    id_factory: Callable[[], str],
) -> tuple[CampaignCase, ...]:
    if parent == candidate:
        return ()
    cases: list[CampaignCase] = []

    def add(role: CaseRole, source: str, race: str, difficulty: int, seed: int) -> None:
        cases.append(
            _case(
                role=role,
                source=source,
                race=race,
                difficulty=difficulty,
                seed=seed,
                speed=speed,
                assessment_id=assessment_id,
                evaluation_epoch_id=evaluation_epoch_id,
                evaluation_epoch_fingerprint=evaluation_epoch_fingerprint,
                order=len(cases),
                id_factory=id_factory,
            )
        )

    for index, race in enumerate(RACES):
        pair = (candidate, parent) if index % 2 == 0 else (parent, candidate)
        for source in pair:
            add("screen", source, race, 3, screen_seeds[index])
    for control in controls:
        add("control", parent, control.race, 3, control.seed)
    promotion_sources = tuple(dict.fromkeys((candidate, *reference_fingerprints)))
    configuration = 0
    for difficulty in PROMOTION_DIFFICULTIES:
        for race in RACES:
            for seed in promotion_seeds:
                ordered = (
                    promotion_sources
                    if configuration % 2 == 0
                    else tuple(reversed(promotion_sources))
                )
                for source in ordered:
                    add("promotion", source, race, difficulty, seed)
                configuration += 1
    return tuple(cases)


def _case_signature(case: CampaignCase) -> tuple[object, ...]:
    return (
        case.role,
        case.source_fingerprint,
        case.map_name,
        case.race,
        case.difficulty,
        case.seed,
        case.requested_speed,
        case.game_seconds,
        case.wall_seconds,
        case.request_limit,
        case.assessment_id,
        case.evaluation_epoch_id,
        case.evaluation_epoch_fingerprint,
        case.order,
        case.configuration_hash,
    )


def _validate_manifest(
    manifest: CampaignManifest,
    *,
    trusted_snapshot_root: Path,
    repo_root: Path | None,
    verify_sources: bool,
) -> None:
    encoded = _canonical(manifest.to_dict())
    if len(encoded) > MAX_MANIFEST_BYTES:
        raise CampaignSchemaError(f"campaign manifest exceeds its {MAX_MANIFEST_BYTES}-byte limit")
    if len(_canonical(manifest.champion_registry.to_dict())) > MAX_REGISTRY_BYTES:
        raise CampaignSchemaError("champion registry exceeds its byte limit")
    if len(_canonical(manifest.seed_inventory.to_dict())) > MAX_INVENTORY_BYTES:
        raise CampaignSchemaError("exposed seed inventory exceeds its byte limit")
    _uuid4_hex(manifest.campaign_id, "manifest campaign_id")
    _uuid4_hex(manifest.assessment_id, "manifest assessment_id")
    _uuid4_hex(manifest.evaluation_epoch_id, "manifest evaluation_epoch_id")
    _utc(manifest.created_at, "manifest created_at")
    _integer(manifest.window_seconds, "manifest window_seconds", minimum=1)
    _integer(manifest.development_seed, "manifest development_seed")
    PricingSnapshot.from_dict(manifest.pricing_snapshot.to_dict())
    EnvironmentReference.from_dict(manifest.environment.to_dict())
    ViewerReference.from_dict(manifest.viewer.to_dict())
    if (
        ChampionRegistry.from_dict(
            manifest.champion_registry.to_dict(),
            trusted_snapshot_root=trusted_snapshot_root,
        )
        != manifest.champion_registry
    ):
        raise CampaignSchemaError("manifest champion registry does not round-trip")
    if ExposedSeedInventory.from_dict(manifest.seed_inventory.to_dict()) != (
        manifest.seed_inventory
    ):
        raise CampaignSchemaError("manifest seed inventory does not round-trip")
    if verify_sources:
        for source in manifest.sources:
            source.verify(trusted_root=trusted_snapshot_root)
    if manifest.model != manifest.pricing_snapshot.model:
        raise CampaignSchemaError("manifest model disagrees with its pricing snapshot")
    if manifest.budget_nanodollars != BUDGET_NANODOLLARS:
        raise CampaignSchemaError(f"manifest budget must be {BUDGET_NANODOLLARS}")
    if manifest.scoring_rule_version != SCORING_RULE_VERSION:
        raise CampaignSchemaError("manifest scoring rule version is unsupported")
    if manifest.development_seed > 2**64 - 1:
        raise CampaignSchemaError("manifest development_seed exceeds 64 bits")
    if manifest.evaluation_epoch_id != manifest.champion_registry.evaluation_epoch_id:
        raise CampaignSchemaError("manifest evaluation epoch disagrees with champion registry")
    epoch = manifest.champion_registry.evaluation_epoch
    if (
        epoch.provider != "typesafe"
        or epoch.model != manifest.model
        or epoch.expected_returned_model != manifest.pricing_snapshot.expected_returned_model
        or epoch.pricing_hash != manifest.pricing_snapshot.pricing_hash
        or epoch.environment_fingerprint != manifest.environment.fingerprint
        or epoch.viewer_fingerprint != manifest.viewer.fingerprint
        or epoch.map_name != MAP
        or epoch.requested_speed != manifest.viewer.requested_speed
        or epoch.game_seconds != DEFAULT_GAME_SECONDS
        or epoch.wall_seconds != DEFAULT_WALL_SECONDS
        or epoch.request_limit != DEFAULT_REQUEST_LIMIT
    ):
        raise CampaignSchemaError(
            "manifest provider/model/pricing/environment/viewer/map/speed/limits "
            "do not match its evaluation epoch"
        )
    if manifest.assessment_id in {
        entry.assessment_id for entry in manifest.champion_registry.entries
    }:
        raise CampaignSchemaError("manifest assessment_id was already accepted in this lineage")
    if manifest.seed_inventory.lineage_id != manifest.champion_registry.lineage_id:
        raise CampaignSchemaError("seed inventory lineage disagrees with champion registry")
    if manifest.champion_registry.entries[-1].source.fingerprint != (manifest.parent_fingerprint):
        raise CampaignSchemaError("manifest parent is not the registry's current champion")
    screen_seeds = _development_seeds(manifest.development_seed)
    parent_entry = manifest.champion_registry.entry(manifest.parent_fingerprint)
    if parent_entry.controls != epoch.controls:
        raise CampaignSchemaError("parent controls do not match the evaluation epoch")
    if manifest.no_change:
        if manifest.promotion_seeds:
            raise CampaignSchemaError("no-change campaign must not expose promotion seeds")
    else:
        if not manifest.seed_inventory.reservations:
            raise CampaignSchemaError("manifest must carry its promotion-seed reservation")
        latest = manifest.seed_inventory.reservations[-1]
        if (
            latest.campaign_id != manifest.campaign_id
            or latest.screen_seeds != screen_seeds
            or latest.control_seeds != tuple(item.seed for item in parent_entry.controls)
            or latest.promotion_seeds != manifest.promotion_seeds
        ):
            raise CampaignSchemaError(
                "manifest promotion seeds are not its latest lineage reservation"
            )
        if len(manifest.promotion_seeds) != PROMOTION_SEED_COUNT:
            raise CampaignSchemaError("manifest must freeze exactly three promotion seeds")
    if manifest.source(manifest.parent_fingerprint) != parent_entry.source:
        raise CampaignSchemaError("manifest parent source differs from its registry entry")
    excluded = (
        set(J2_EXPOSED_SEEDS) | set(screen_seeds) | {item.seed for item in parent_entry.controls}
    )
    if set(manifest.promotion_seeds) & excluded:
        raise CampaignSchemaError("promotion seeds overlap J2, screen, or control history")
    historical_inventory = (
        manifest.seed_inventory if manifest.no_change else manifest.seed_inventory.without_last()
    )
    if set(manifest.promotion_seeds) & set(historical_inventory.exposed_seeds):
        raise CampaignSchemaError("promotion seeds replay lineage-exposed history")
    source_fingerprints = [source.fingerprint for source in manifest.sources]
    if not source_fingerprints or len(set(source_fingerprints)) != len(source_fingerprints):
        raise CampaignSchemaError("manifest sources must be non-empty and unique")
    for fingerprint in (
        manifest.parent_fingerprint,
        manifest.candidate_fingerprint,
        manifest.original_anchor_fingerprint,
    ):
        if fingerprint not in source_fingerprints:
            raise CampaignSchemaError("manifest source roles name an absent source")
    registered = {entry.source.fingerprint for entry in manifest.champion_registry.entries}
    if not manifest.no_change and manifest.candidate_fingerprint in registered:
        raise CampaignSchemaError("candidate is already an accepted lineage champion")
    original = manifest.champion_registry.original()
    if (
        original.source.fingerprint != manifest.original_anchor_fingerprint
        or original.source.fingerprint != manifest.champion_registry.lineage_id
    ):
        raise CampaignSchemaError("manifest moved the permanent original anchor")
    if manifest.source(manifest.original_anchor_fingerprint) != original.source:
        raise CampaignSchemaError("manifest original source differs from its registry entry")
    if parent_entry.environment_fingerprint != manifest.environment.fingerprint:
        raise CampaignSchemaError("parent champion belongs to another environment epoch")
    if parent_entry.viewer_fingerprint != manifest.viewer.fingerprint:
        raise CampaignSchemaError("parent champion belongs to another viewer epoch")
    distinct = manifest.champion_registry.distinct_for(parent_entry)
    if distinct is not None and manifest.source(distinct.source.fingerprint) != distinct.source:
        raise CampaignSchemaError("manifest distinct source differs from its registry entry")
    expected_weights = coalesce_champion_weights(
        manifest.source(manifest.parent_fingerprint),
        manifest.source(manifest.original_anchor_fingerprint),
        None if distinct is None else manifest.source(distinct.source.fingerprint),
    )
    if manifest.champion_weights != expected_weights:
        raise CampaignSchemaError("manifest champion weights were not resolved from the registry")
    if sum(item.weight_millionths for item in manifest.champion_weights) != WEIGHT_SCALE:
        raise CampaignSchemaError("manifest champion weights must sum exactly to one")
    if (
        not manifest.critical_suite
        or len(set(manifest.critical_suite)) != len(manifest.critical_suite)
        or tuple(manifest.critical_suite) != tuple(CRITICAL_TEST_IDS)
    ):
        raise CampaignSchemaError("manifest critical suite does not cover the frozen D8 scenarios")
    expected_suite_hash = _hash_document(
        {
            "test_ids": list(manifest.critical_suite),
            "files": [item.to_dict() for item in manifest.critical_suite_files],
        }
    )
    if expected_suite_hash != manifest.critical_suite_hash:
        raise CampaignSchemaError("manifest critical-suite hash does not verify")
    if repo_root is not None:
        validate_critical_suite(repo_root, manifest.critical_suite, manifest.critical_suite_files)
    case_ids = [case.case_id for case in manifest.cases]
    if len(case_ids) != len(set(case_ids)):
        raise CampaignSchemaError("manifest case IDs must be unique")
    all_ids = [
        manifest.campaign_id,
        manifest.assessment_id,
        manifest.evaluation_epoch_id,
        *case_ids,
    ]
    if len(all_ids) != len(set(all_ids)):
        raise CampaignSchemaError("campaign, assessment, epoch, and case IDs must be distinct")
    if any(case.source_fingerprint not in source_fingerprints for case in manifest.cases):
        raise CampaignSchemaError("manifest case references an absent source")
    if any(
        case.assessment_id != manifest.assessment_id
        or case.evaluation_epoch_id != manifest.evaluation_epoch_id
        or case.evaluation_epoch_fingerprint
        != manifest.champion_registry.evaluation_epoch.fingerprint
        for case in manifest.cases
    ):
        raise CampaignSchemaError("manifest case assessment/epoch IDs disagree")
    if [case.order for case in manifest.cases] != list(range(len(manifest.cases))):
        raise CampaignSchemaError("manifest case order must be contiguous")
    for index, case in enumerate(manifest.cases):
        CampaignCase.from_dict(case.to_dict(), f"manifest cases[{index}]")
    expected = _materialize_cases(
        parent=manifest.parent_fingerprint,
        candidate=manifest.candidate_fingerprint,
        reference_fingerprints=tuple(item.fingerprint for item in manifest.champion_weights),
        screen_seeds=screen_seeds,
        controls=parent_entry.controls,
        promotion_seeds=manifest.promotion_seeds,
        speed=manifest.viewer.requested_speed,
        assessment_id=manifest.assessment_id,
        evaluation_epoch_id=manifest.evaluation_epoch_id,
        evaluation_epoch_fingerprint=manifest.champion_registry.evaluation_epoch.fingerprint,
        id_factory=_new_id,
    )
    if [_case_signature(case) for case in manifest.cases] != [
        _case_signature(case) for case in expected
    ]:
        raise CampaignSchemaError("manifest cases are not the exact pre-materialized matrix")
    controls = tuple(case for case in manifest.cases if case.role == "control")
    expected_controls = tuple(
        ControlExpectation(
            case_id=case.case_id,
            configuration_hash=case.configuration_hash,
            source_fingerprint=case.source_fingerprint,
            expected_result=parent_entry.controls[index].expected_result,
        )
        for index, case in enumerate(controls)
    )
    if manifest.control_expectations != expected_controls:
        raise CampaignSchemaError("manifest control expectations do not match archived controls")


def build_manifest(
    *,
    parent: SourceReference,
    candidate: SourceReference,
    champion_registry: ChampionRegistry,
    environment: EnvironmentReference,
    viewer: ViewerReference,
    trusted_snapshot_root: Path,
    repo_root: Path,
    seed_inventory: ExposedSeedInventory | None = None,
    pricing_snapshot: PricingSnapshot | None = None,
    campaign_id: str | None = None,
    assessment_id: str | None = None,
    created_at: str | None = None,
    mode: Mode = "prepared",
    development_seed: int | None = None,
    promotion_seeds: Sequence[int] | None = None,
    randbelow: Callable[[int], int] = secrets.randbelow,
    id_factory: Callable[[], str] = _new_id,
    critical_suite: Sequence[str] = CRITICAL_TEST_IDS,
    window_seconds: int = DEFAULT_WINDOW_SECONDS,
) -> CampaignManifest:
    """Build and deeply validate a manifest without writing any files."""

    if mode not in {"prepared", "advised"}:
        raise CampaignSchemaError("campaign mode must be prepared or advised")
    if isinstance(development_seed, bool):
        raise CampaignSchemaError("development_seed must be a non-boolean integer")
    if development_seed is None:
        development_seed = secrets.randbits(64)
    _integer(development_seed, "development_seed")
    if development_seed > 2**64 - 1:
        raise CampaignSchemaError("development_seed must be in 0..2**64-1")
    _integer(window_seconds, "window_seconds", minimum=1)
    campaign = _uuid4_hex(campaign_id or id_factory(), "campaign_id")
    assessment = _uuid4_hex(assessment_id or id_factory(), "assessment_id")
    timestamp = _utc(created_at or _utc_timestamp(), "created_at")
    parent_entry = champion_registry.entry(parent.fingerprint)
    original = champion_registry.original().source
    distinct_entry = champion_registry.distinct_for(parent_entry)
    distinct = None if distinct_entry is None else distinct_entry.source
    inventory = seed_inventory or ExposedSeedInventory.empty(champion_registry.lineage_id)
    if inventory.lineage_id != champion_registry.lineage_id:
        raise CampaignSchemaError("seed inventory names another lineage")
    screen_seeds = _development_seeds(development_seed)
    excluded = frozenset(
        set(J2_EXPOSED_SEEDS)
        | set(screen_seeds)
        | {item.seed for item in parent_entry.controls}
        | set(inventory.exposed_seeds)
    )
    if parent.fingerprint == candidate.fingerprint:
        selected = () if promotion_seeds is None else tuple(promotion_seeds)
        if selected:
            raise CampaignSchemaError("no-change campaign must not expose promotion seeds")
        post_inventory = inventory
    else:
        selected = (
            _draw_promotion_seeds(randbelow, excluded)
            if promotion_seeds is None
            else tuple(promotion_seeds)
        )
        if len(selected) != PROMOTION_SEED_COUNT or len(set(selected)) != len(selected):
            raise CampaignSchemaError("exactly three unique promotion seeds are required")
        if any(
            isinstance(seed, bool)
            or not isinstance(seed, int)
            or seed < 0
            or seed > MAX_SEED
            or seed in excluded
            for seed in selected
        ):
            raise CampaignSchemaError(
                "promotion seeds must be bounded and disjoint from J2, screen, control, "
                "and lineage history"
            )
        post_inventory = inventory.reserve(
            campaign,
            screen_seeds=screen_seeds,
            control_seeds=tuple(item.seed for item in parent_entry.controls),
            promotion_seeds=selected,
        )
    weights = coalesce_champion_weights(parent, original, distinct)
    optional_distinct = () if distinct is None else (distinct,)
    sources = _source_order(parent, candidate, original, *optional_distinct)
    suite = tuple(critical_suite)
    suite_files = freeze_critical_suite(repo_root, suite)
    suite_hash = _hash_document(
        {"test_ids": list(suite), "files": [item.to_dict() for item in suite_files]}
    )
    cases = _materialize_cases(
        parent=parent.fingerprint,
        candidate=candidate.fingerprint,
        reference_fingerprints=tuple(item.fingerprint for item in weights),
        screen_seeds=screen_seeds,
        controls=parent_entry.controls,
        promotion_seeds=selected,
        speed=viewer.requested_speed,
        assessment_id=assessment,
        evaluation_epoch_id=champion_registry.evaluation_epoch_id,
        evaluation_epoch_fingerprint=champion_registry.evaluation_epoch.fingerprint,
        id_factory=id_factory,
    )
    control_cases = tuple(case for case in cases if case.role == "control")
    expectations = tuple(
        ControlExpectation(
            case_id=case.case_id,
            configuration_hash=case.configuration_hash,
            source_fingerprint=case.source_fingerprint,
            expected_result=parent_entry.controls[index].expected_result,
        )
        for index, case in enumerate(control_cases)
    )
    pricing = pricing_snapshot or default_pricing_snapshot()
    manifest = CampaignManifest(
        campaign_id=campaign,
        created_at=timestamp,
        mode=mode,
        model=pricing.model,
        pricing_snapshot=pricing,
        budget_nanodollars=BUDGET_NANODOLLARS,
        window_seconds=window_seconds,
        sources=sources,
        parent_fingerprint=parent.fingerprint,
        candidate_fingerprint=candidate.fingerprint,
        original_anchor_fingerprint=original.fingerprint,
        environment=environment,
        viewer=viewer,
        development_seed=development_seed,
        promotion_seeds=selected,
        cases=cases,
        control_expectations=expectations,
        champion_weights=weights,
        champion_registry=champion_registry,
        seed_inventory=post_inventory,
        scoring_rule_version=SCORING_RULE_VERSION,
        critical_suite=suite,
        critical_suite_files=suite_files,
        critical_suite_hash=suite_hash,
        assessment_id=assessment,
        evaluation_epoch_id=champion_registry.evaluation_epoch_id,
    )
    _validate_manifest(
        manifest,
        trusted_snapshot_root=trusted_snapshot_root,
        repo_root=repo_root,
        verify_sources=True,
    )
    return manifest


def manifest_digest(manifest: CampaignManifest) -> str:
    return hashlib.sha256(_canonical(manifest.to_dict())).hexdigest()


def _write_files(directory: Path, manifest: CampaignManifest) -> None:
    payload = _canonical(manifest.to_dict())
    digest = hashlib.sha256(payload).hexdigest()
    with (directory / MANIFEST_FILE).open("xb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    with (directory / MANIFEST_DIGEST_FILE).open("x", encoding="ascii", newline="\n") as handle:
        handle.write(f"{digest}\n")
        handle.flush()
        os.fsync(handle.fileno())


def write_manifest(
    campaign_dir: Path,
    manifest: CampaignManifest,
    *,
    campaign_root: Path,
    trusted_snapshot_root: Path,
    repo_root: Path,
) -> Path:
    """Publish both immutable files with one same-root directory rename."""

    _validate_manifest(
        manifest,
        trusted_snapshot_root=trusted_snapshot_root,
        repo_root=repo_root,
        verify_sources=True,
    )
    final = _trusted_path(
        campaign_dir,
        trusted_root=campaign_root,
        what="campaign directory",
        must_exist=False,
    )
    if final.name != manifest.campaign_id:
        raise CampaignSchemaError("campaign directory name must equal campaign_id")
    if final.exists():
        raise CampaignSchemaError(f"campaign manifest already exists under {final}")
    staging = final.parent / f".{manifest.campaign_id}.{uuid.uuid4().hex}.staging"
    try:
        staging.mkdir(exist_ok=False)
        _write_files(staging, manifest)
        verified = read_campaign_manifest(
            staging,
            campaign_root=final.parent,
            trusted_snapshot_root=trusted_snapshot_root,
            repo_root=repo_root,
            check_directory_name=False,
        )
        if verified != manifest:
            raise CampaignSchemaError("staged campaign manifest did not round-trip")
        staging.replace(final)
    except CampaignSchemaError:
        raise
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot publish immutable campaign manifest: {safe_exception_text(exc)}"
        ) from exc
    finally:
        if staging.exists():
            with contextlib.suppress(OSError):
                shutil.rmtree(staging)
    return final / MANIFEST_FILE


def read_manifest(
    path: Path,
    *,
    manifest_root: Path,
    trusted_snapshot_root: Path,
    repo_root: Path | None = None,
) -> CampaignManifest:
    source = _trusted_path(
        path,
        trusted_root=manifest_root,
        what="campaign manifest",
        must_exist=True,
    )
    data = _read_limited(source, limit=MAX_MANIFEST_BYTES, what=MANIFEST_FILE)
    return CampaignManifest.from_dict(
        _parse_json(data, what=MANIFEST_FILE, limit=MAX_MANIFEST_BYTES),
        trusted_snapshot_root=trusted_snapshot_root,
        repo_root=repo_root,
    )


def read_campaign_manifest(
    campaign_dir: Path,
    *,
    campaign_root: Path,
    trusted_snapshot_root: Path,
    repo_root: Path | None = None,
    check_directory_name: bool = True,
) -> CampaignManifest:
    directory = _trusted_path(
        campaign_dir,
        trusted_root=campaign_root,
        what="campaign directory",
        must_exist=True,
    )
    manifest_path = _trusted_path(
        directory / MANIFEST_FILE,
        trusted_root=directory,
        what=MANIFEST_FILE,
        must_exist=True,
    )
    digest_path = _trusted_path(
        directory / MANIFEST_DIGEST_FILE,
        trusted_root=directory,
        what=MANIFEST_DIGEST_FILE,
        must_exist=True,
    )
    payload = _read_limited(manifest_path, limit=MAX_MANIFEST_BYTES, what=MANIFEST_FILE)
    digest_bytes = _read_limited(
        digest_path,
        limit=128,
        what=MANIFEST_DIGEST_FILE,
    )
    try:
        recorded = digest_bytes.decode("ascii").strip()
    except UnicodeError as exc:
        raise CampaignSchemaError("campaign manifest digest is not ASCII") from exc
    actual = hashlib.sha256(payload).hexdigest()
    if _SHA256_RE.fullmatch(recorded) is None or actual != recorded:
        raise CampaignSchemaError("campaign manifest changed after preparation")
    manifest = CampaignManifest.from_dict(
        _parse_json(payload, what=MANIFEST_FILE, limit=MAX_MANIFEST_BYTES),
        trusted_snapshot_root=trusted_snapshot_root,
        repo_root=repo_root,
    )
    if check_directory_name and directory.name != manifest.campaign_id:
        raise CampaignSchemaError("campaign directory name must equal campaign_id")
    return manifest


def _inventory_path(root: Path, lineage_id: str) -> Path:
    return root / f"lineage-{lineage_id}.exposed-seeds.json"


def _read_inventory(path: Path, lineage_id: str) -> ExposedSeedInventory:
    if _is_reparse(path):
        raise CampaignSchemaError("exposed seed inventory must not be a reparse point")
    if not path.exists():
        return ExposedSeedInventory.empty(lineage_id)
    data = _read_limited(path, limit=MAX_INVENTORY_BYTES, what="exposed seed inventory")
    return ExposedSeedInventory.from_dict(
        _parse_json(data, what="exposed seed inventory", limit=MAX_INVENTORY_BYTES)
    )


def read_seed_inventory(root: Path, lineage_id: str) -> ExposedSeedInventory:
    """Read the lineage-wide seed history from an absolute trusted campaign root."""

    lineage = _digest(lineage_id, "lineage_id")
    _reject_path_spelling(root, "campaign root")
    _walk_existing_components(root, "campaign root")
    if not root.exists():
        return ExposedSeedInventory.empty(lineage)
    trusted = _trusted_path(
        root,
        trusted_root=root,
        what="campaign root",
        must_exist=True,
    )
    return _read_inventory(_inventory_path(trusted, lineage), lineage)


def _write_inventory(path: Path, inventory: ExposedSeedInventory) -> None:
    temporary = path.parent / f".{path.name}.{uuid.uuid4().hex}.tmp"
    try:
        with temporary.open("xb") as handle:
            handle.write(_canonical(inventory.to_dict()))
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot reserve lineage promotion seeds: {safe_exception_text(exc)}"
        ) from exc
    finally:
        with contextlib.suppress(OSError):
            temporary.unlink()


@contextmanager
def _root_lock(root: Path) -> Iterator[None]:
    path = _trusted_path(
        root / ".campaign-prepare.lock",
        trusted_root=root,
        what="campaign preparation lock",
        must_exist=False,
    )
    if _is_reparse(path):
        raise CampaignSchemaError("campaign preparation lock must not be a reparse point")
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0), 0o600)
        handle = os.fdopen(descriptor, "r+b", closefd=True)
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot open campaign preparation lock: {safe_exception_text(exc)}"
        ) from exc
    with handle:
        if _is_reparse(path):
            raise CampaignSchemaError("campaign preparation lock changed into a reparse point")
        handle.seek(0)
        if handle.read(1) == b"":
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:  # pragma: no cover - Windows is the production host
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)  # type: ignore[attr-defined]
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)  # type: ignore[attr-defined]


def prepare_campaign(
    root: Path,
    manifest: CampaignManifest,
    *,
    trusted_snapshot_root: Path,
    repo_root: Path,
) -> Path:
    """Reserve seeds, then atomically publish a fully verified campaign directory."""

    _reject_path_spelling(root, "campaign root")
    _walk_existing_components(root, "campaign root")
    _validate_manifest(
        manifest,
        trusted_snapshot_root=trusted_snapshot_root,
        repo_root=repo_root,
        verify_sources=True,
    )
    try:
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot create campaign root: {safe_exception_text(exc)}"
        ) from exc
    campaign_root = _trusted_path(root, trusted_root=root, what="campaign root", must_exist=True)
    with _root_lock(campaign_root):
        campaign_dir = campaign_root / manifest.campaign_id
        if campaign_dir.exists():
            raise CampaignSchemaError(f"campaign manifest already exists under {campaign_dir}")
        inventory_path = _inventory_path(campaign_root, manifest.champion_registry.lineage_id)
        recorded = _read_inventory(inventory_path, manifest.champion_registry.lineage_id)
        expected_previous = (
            manifest.seed_inventory
            if manifest.no_change
            else manifest.seed_inventory.without_last()
        )
        if recorded != expected_previous:
            raise CampaignSchemaError(
                "lineage seed inventory advanced after this manifest was built; rebuild it"
            )
        if not manifest.no_change:
            _write_inventory(inventory_path, manifest.seed_inventory)
        try:
            write_manifest(
                campaign_dir,
                manifest,
                campaign_root=campaign_root,
                trusted_snapshot_root=trusted_snapshot_root,
                repo_root=repo_root,
            )
        except BaseException:
            if not manifest.no_change:
                _write_inventory(inventory_path, recorded)
            raise
    return campaign_dir


def manifest_summary(manifest: CampaignManifest) -> dict[str, JsonValue]:
    counts: dict[str, JsonValue] = {
        role: sum(case.role == role for case in manifest.cases)
        for role in ("screen", "promotion", "control")
    }
    worst_request = (
        manifest.pricing_snapshot.max_input_tokens
        * manifest.pricing_snapshot.input_nanodollars_per_token
        + manifest.pricing_snapshot.max_input_tokens
        * manifest.pricing_snapshot.output_nanodollars_per_token
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "campaign_id": manifest.campaign_id,
        "manifest_digest": manifest_digest(manifest),
        "status": "no_change" if manifest.no_change else "prepared",
        "no_change": manifest.no_change,
        "case_counts": counts,
        "total_cases": len(manifest.cases),
        "budget_nanodollars": manifest.budget_nanodollars,
        "window_seconds": manifest.window_seconds,
        "evaluation_epoch_id": manifest.evaluation_epoch_id,
        "registry_digest": manifest.champion_registry.registry_digest,
        "seed_inventory_digest": manifest.seed_inventory.inventory_digest,
        "max_cost_per_hosted_request_nanodollars": worst_request,
        "network_actions": 0,
        "dispatch_implemented": False,
    }
