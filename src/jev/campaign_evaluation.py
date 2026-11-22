"""Trusted artifact verification and deterministic Jev campaign evaluation.

The public gates accept only :class:`AssessmentSnapshot` objects issued by
``verify_assessment``.  The verifier reads content-addressed artifacts beneath a
local, non-reparse evidence root, scores run archives through the production
benchmark adapter, and persists its normalized outcomes append-only per window.
"""

from __future__ import annotations

import hashlib
import os
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Final, Literal, cast

from jev.benchmark import CASE_RESULTS, RunExpectation, score_run
from jev.campaign import (
    WEIGHT_SCALE,
    CampaignCase,
    CampaignInfrastructureError,
    CampaignManifest,
    CampaignSchemaError,
    _canonical,
    _digest,
    _integer,
    _keys,
    _mapping,
    _parse_json,
    _read_limited,
    _reject_path_spelling,
    _root_lock,
    _text,
    _trusted_path,
    _utc,
    _uuid4_hex,
    _validate_local_tree,
    _walk_existing_components,
    manifest_digest,
)
from jev.contracts import JsonValue, is_valid_run_id, safe_exception_text
from jev.runner import EXIT_FAILURE, EXIT_OK, EXIT_TIMEOUT, MatchOptions

__all__ = [
    "AssessmentSnapshot",
    "CampaignResultArtifact",
    "CriticalTestArtifact",
    "EvaluationWindowArtifact",
    "PromotionEvaluation",
    "ScreenEvaluation",
    "StratumEvaluation",
    "campaign_run_expectation",
    "evaluate_promotion",
    "evaluate_screen",
    "verify_assessment",
    "write_evidence_artifact",
]

Verdict = Literal["no_change", "incomplete", "regressed", "inconclusive", "promoted"]
ScreenVerdict = Literal["no_change", "incomplete", "rejected", "advanced"]
Stratum = tuple[str, int]
MINIMUM_WEIGHTED_IMPROVEMENT: Final = Fraction(1, 10)
MAX_ARTIFACT_BYTES: Final = 1_000_000
MAX_ARTIFACTS: Final = 10_000
_SNAPSHOT_SEAL: Final = object()


def _ratio(value: Fraction | None) -> JsonValue:
    if value is None:
        return None
    return {
        "numerator": value.numerator,
        "denominator": value.denominator,
        "decimal": f"{float(value):.6f}",
    }


def _instant(value: str, what: str) -> datetime:
    canonical = _utc(value, what)
    return datetime.strptime(canonical, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _boolean(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise CampaignSchemaError(f"{what} must be a bool")
    return value


@dataclass(frozen=True)
class EvaluationWindowArtifact:
    window_id: str
    campaign_id: str
    assessment_id: str
    evaluation_epoch_id: str
    evaluation_epoch_fingerprint: str
    manifest_digest: str
    opened_at: str
    closed_at: str

    @classmethod
    def create(
        cls,
        manifest: CampaignManifest,
        *,
        window_id: str,
        opened_at: str,
        closed_at: str,
    ) -> EvaluationWindowArtifact:
        opened = _utc(opened_at, "evaluation window opened_at")
        closed = _utc(closed_at, "evaluation window closed_at")
        if _instant(closed, "evaluation window closed_at") < _instant(
            opened, "evaluation window opened_at"
        ):
            raise CampaignSchemaError("evaluation window closes before it opens")
        return cls(
            window_id=_uuid4_hex(window_id, "evaluation window ID"),
            campaign_id=manifest.campaign_id,
            assessment_id=manifest.assessment_id,
            evaluation_epoch_id=manifest.evaluation_epoch_id,
            evaluation_epoch_fingerprint=manifest.champion_registry.evaluation_epoch.fingerprint,
            manifest_digest=manifest_digest(manifest),
            opened_at=opened,
            closed_at=closed,
        )

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "schema_version": 1,
            "kind": "evaluation_window",
            "window_id": self.window_id,
            "campaign_id": self.campaign_id,
            "assessment_id": self.assessment_id,
            "evaluation_epoch_id": self.evaluation_epoch_id,
            "evaluation_epoch_fingerprint": self.evaluation_epoch_fingerprint,
            "manifest_digest": self.manifest_digest,
            "opened_at": self.opened_at,
            "closed_at": self.closed_at,
        }

    @classmethod
    def from_dict(cls, value: object) -> EvaluationWindowArtifact:
        what = "evaluation window artifact"
        doc = _mapping(value, what)
        _keys(
            doc,
            (
                "schema_version",
                "kind",
                "window_id",
                "campaign_id",
                "assessment_id",
                "evaluation_epoch_id",
                "evaluation_epoch_fingerprint",
                "manifest_digest",
                "opened_at",
                "closed_at",
            ),
            what,
        )
        if _integer(doc["schema_version"], f"{what}.schema_version", minimum=1) != 1:
            raise CampaignSchemaError("evaluation window artifact schema is unsupported")
        if _text(doc["kind"], f"{what}.kind") != "evaluation_window":
            raise CampaignSchemaError("evaluation window artifact kind is invalid")
        result = cls(
            window_id=_uuid4_hex(doc["window_id"], f"{what}.window_id"),
            campaign_id=_uuid4_hex(doc["campaign_id"], f"{what}.campaign_id"),
            assessment_id=_uuid4_hex(doc["assessment_id"], f"{what}.assessment_id"),
            evaluation_epoch_id=_uuid4_hex(
                doc["evaluation_epoch_id"], f"{what}.evaluation_epoch_id"
            ),
            evaluation_epoch_fingerprint=_digest(
                doc["evaluation_epoch_fingerprint"],
                f"{what}.evaluation_epoch_fingerprint",
            ),
            manifest_digest=_digest(doc["manifest_digest"], f"{what}.manifest_digest"),
            opened_at=_utc(doc["opened_at"], f"{what}.opened_at"),
            closed_at=_utc(doc["closed_at"], f"{what}.closed_at"),
        )
        if _instant(result.closed_at, f"{what}.closed_at") < _instant(
            result.opened_at, f"{what}.opened_at"
        ):
            raise CampaignSchemaError("evaluation window closes before it opens")
        return result


@dataclass(frozen=True)
class CampaignResultArtifact:
    attempt_id: str
    window_id: str
    campaign_id: str
    assessment_id: str
    evaluation_epoch_id: str
    evaluation_epoch_fingerprint: str
    manifest_digest: str
    case_id: str
    case_configuration_hash: str
    case_order: int
    case_role: str
    source_fingerprint: str
    run_id: str
    attached_run_id: str
    runtime_source_root: str
    source_verified: bool
    host_exit_code: int
    child_exit_code: int
    completed_at: str

    @classmethod
    def create(
        cls,
        manifest: CampaignManifest,
        case: CampaignCase,
        *,
        attempt_id: str,
        window_id: str,
        run_id: str,
        attached_run_id: str,
        host_exit_code: int,
        child_exit_code: int,
        completed_at: str,
    ) -> CampaignResultArtifact:
        source = manifest.source(case.source_fingerprint)
        return cls(
            attempt_id=_uuid4_hex(attempt_id, "campaign attempt ID"),
            window_id=_uuid4_hex(window_id, "campaign result window ID"),
            campaign_id=manifest.campaign_id,
            assessment_id=manifest.assessment_id,
            evaluation_epoch_id=manifest.evaluation_epoch_id,
            evaluation_epoch_fingerprint=manifest.champion_registry.evaluation_epoch.fingerprint,
            manifest_digest=manifest_digest(manifest),
            case_id=case.case_id,
            case_configuration_hash=case.configuration_hash,
            case_order=case.order,
            case_role=case.role,
            source_fingerprint=case.source_fingerprint,
            run_id=run_id,
            attached_run_id=attached_run_id,
            runtime_source_root=source.directory,
            source_verified=True,
            host_exit_code=host_exit_code,
            child_exit_code=child_exit_code,
            completed_at=_utc(completed_at, "campaign result completed_at"),
        )

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "schema_version": 1,
            "kind": "campaign_result",
            "attempt_id": self.attempt_id,
            "window_id": self.window_id,
            "campaign_id": self.campaign_id,
            "assessment_id": self.assessment_id,
            "evaluation_epoch_id": self.evaluation_epoch_id,
            "evaluation_epoch_fingerprint": self.evaluation_epoch_fingerprint,
            "manifest_digest": self.manifest_digest,
            "case_id": self.case_id,
            "case_configuration_hash": self.case_configuration_hash,
            "case_order": self.case_order,
            "case_role": self.case_role,
            "source_fingerprint": self.source_fingerprint,
            "run_id": self.run_id,
            "attached_run_id": self.attached_run_id,
            "runtime_source_root": self.runtime_source_root,
            "source_verified": self.source_verified,
            "host_exit_code": self.host_exit_code,
            "child_exit_code": self.child_exit_code,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, value: object) -> CampaignResultArtifact:
        what = "campaign-result artifact"
        doc = _mapping(value, what)
        fields = (
            "schema_version",
            "kind",
            "attempt_id",
            "window_id",
            "campaign_id",
            "assessment_id",
            "evaluation_epoch_id",
            "evaluation_epoch_fingerprint",
            "manifest_digest",
            "case_id",
            "case_configuration_hash",
            "case_order",
            "case_role",
            "source_fingerprint",
            "run_id",
            "attached_run_id",
            "runtime_source_root",
            "source_verified",
            "host_exit_code",
            "child_exit_code",
            "completed_at",
        )
        _keys(doc, fields, what)
        if _integer(doc["schema_version"], f"{what}.schema_version", minimum=1) != 1:
            raise CampaignSchemaError("campaign-result artifact schema is unsupported")
        if _text(doc["kind"], f"{what}.kind") != "campaign_result":
            raise CampaignSchemaError("campaign-result artifact kind is invalid")
        run_id = _text(doc["run_id"], f"{what}.run_id")
        attached = _text(doc["attached_run_id"], f"{what}.attached_run_id")
        if not is_valid_run_id(run_id) or not is_valid_run_id(attached):
            raise CampaignSchemaError("campaign-result run IDs must be lowercase UUID4 hex")
        return cls(
            attempt_id=_uuid4_hex(doc["attempt_id"], f"{what}.attempt_id"),
            window_id=_uuid4_hex(doc["window_id"], f"{what}.window_id"),
            campaign_id=_uuid4_hex(doc["campaign_id"], f"{what}.campaign_id"),
            assessment_id=_uuid4_hex(doc["assessment_id"], f"{what}.assessment_id"),
            evaluation_epoch_id=_uuid4_hex(
                doc["evaluation_epoch_id"], f"{what}.evaluation_epoch_id"
            ),
            evaluation_epoch_fingerprint=_digest(
                doc["evaluation_epoch_fingerprint"],
                f"{what}.evaluation_epoch_fingerprint",
            ),
            manifest_digest=_digest(doc["manifest_digest"], f"{what}.manifest_digest"),
            case_id=_uuid4_hex(doc["case_id"], f"{what}.case_id"),
            case_configuration_hash=_digest(
                doc["case_configuration_hash"], f"{what}.case_configuration_hash"
            ),
            case_order=_integer(doc["case_order"], f"{what}.case_order"),
            case_role=_text(doc["case_role"], f"{what}.case_role"),
            source_fingerprint=_digest(doc["source_fingerprint"], f"{what}.source_fingerprint"),
            run_id=run_id,
            attached_run_id=attached,
            runtime_source_root=_text(doc["runtime_source_root"], f"{what}.runtime_source_root"),
            source_verified=_boolean(doc["source_verified"], f"{what}.source_verified"),
            host_exit_code=_integer(doc["host_exit_code"], f"{what}.host_exit_code"),
            child_exit_code=_integer(doc["child_exit_code"], f"{what}.child_exit_code"),
            completed_at=_utc(doc["completed_at"], f"{what}.completed_at"),
        )


@dataclass(frozen=True)
class CriticalTestArtifact:
    test_run_id: str
    window_id: str
    campaign_id: str
    assessment_id: str
    evaluation_epoch_id: str
    evaluation_epoch_fingerprint: str
    manifest_digest: str
    source_fingerprint: str
    suite_hash: str
    test_id: str
    exit_code: int
    output_sha256: str
    completed_at: str

    @classmethod
    def create(
        cls,
        manifest: CampaignManifest,
        *,
        test_run_id: str,
        window_id: str,
        source_fingerprint: str,
        test_id: str,
        exit_code: int,
        output_sha256: str,
        completed_at: str,
    ) -> CriticalTestArtifact:
        return cls(
            test_run_id=_uuid4_hex(test_run_id, "critical test run ID"),
            window_id=_uuid4_hex(window_id, "critical test window ID"),
            campaign_id=manifest.campaign_id,
            assessment_id=manifest.assessment_id,
            evaluation_epoch_id=manifest.evaluation_epoch_id,
            evaluation_epoch_fingerprint=manifest.champion_registry.evaluation_epoch.fingerprint,
            manifest_digest=manifest_digest(manifest),
            source_fingerprint=_digest(source_fingerprint, "critical test source fingerprint"),
            suite_hash=manifest.critical_suite_hash,
            test_id=_text(test_id, "critical test ID"),
            exit_code=_integer(exit_code, "critical test exit code"),
            output_sha256=_digest(output_sha256, "critical test output hash"),
            completed_at=_utc(completed_at, "critical test completed_at"),
        )

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "schema_version": 1,
            "kind": "critical_test",
            "test_run_id": self.test_run_id,
            "window_id": self.window_id,
            "campaign_id": self.campaign_id,
            "assessment_id": self.assessment_id,
            "evaluation_epoch_id": self.evaluation_epoch_id,
            "evaluation_epoch_fingerprint": self.evaluation_epoch_fingerprint,
            "manifest_digest": self.manifest_digest,
            "source_fingerprint": self.source_fingerprint,
            "suite_hash": self.suite_hash,
            "test_id": self.test_id,
            "exit_code": self.exit_code,
            "output_sha256": self.output_sha256,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, value: object) -> CriticalTestArtifact:
        what = "critical-test artifact"
        doc = _mapping(value, what)
        fields = (
            "schema_version",
            "kind",
            "test_run_id",
            "window_id",
            "campaign_id",
            "assessment_id",
            "evaluation_epoch_id",
            "evaluation_epoch_fingerprint",
            "manifest_digest",
            "source_fingerprint",
            "suite_hash",
            "test_id",
            "exit_code",
            "output_sha256",
            "completed_at",
        )
        _keys(doc, fields, what)
        if _integer(doc["schema_version"], f"{what}.schema_version", minimum=1) != 1:
            raise CampaignSchemaError("critical-test artifact schema is unsupported")
        if _text(doc["kind"], f"{what}.kind") != "critical_test":
            raise CampaignSchemaError("critical-test artifact kind is invalid")
        return cls(
            test_run_id=_uuid4_hex(doc["test_run_id"], f"{what}.test_run_id"),
            window_id=_uuid4_hex(doc["window_id"], f"{what}.window_id"),
            campaign_id=_uuid4_hex(doc["campaign_id"], f"{what}.campaign_id"),
            assessment_id=_uuid4_hex(doc["assessment_id"], f"{what}.assessment_id"),
            evaluation_epoch_id=_uuid4_hex(
                doc["evaluation_epoch_id"], f"{what}.evaluation_epoch_id"
            ),
            evaluation_epoch_fingerprint=_digest(
                doc["evaluation_epoch_fingerprint"],
                f"{what}.evaluation_epoch_fingerprint",
            ),
            manifest_digest=_digest(doc["manifest_digest"], f"{what}.manifest_digest"),
            source_fingerprint=_digest(doc["source_fingerprint"], f"{what}.source_fingerprint"),
            suite_hash=_digest(doc["suite_hash"], f"{what}.suite_hash"),
            test_id=_text(doc["test_id"], f"{what}.test_id"),
            exit_code=_integer(doc["exit_code"], f"{what}.exit_code"),
            output_sha256=_digest(doc["output_sha256"], f"{what}.output_sha256"),
            completed_at=_utc(doc["completed_at"], f"{what}.completed_at"),
        )


def write_evidence_artifact(
    evidence_root: Path,
    artifact: EvaluationWindowArtifact | CampaignResultArtifact | CriticalTestArtifact,
) -> Path:
    """Publish one immutable artifact under its canonical SHA-256 filename."""

    _reject_path_spelling(evidence_root, "campaign evidence root")
    _walk_existing_components(evidence_root, "campaign evidence root")
    try:
        evidence_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot create campaign evidence root: {safe_exception_text(exc)}"
        ) from exc
    root = _trusted_path(
        evidence_root,
        trusted_root=evidence_root,
        what="campaign evidence root",
        must_exist=True,
    )
    artifacts = root / "artifacts"
    try:
        artifacts.mkdir(exist_ok=True)
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot create campaign artifact directory: {safe_exception_text(exc)}"
        ) from exc
    artifacts = _trusted_path(
        artifacts,
        trusted_root=root,
        what="campaign artifact directory",
        must_exist=True,
    )
    payload = _canonical(artifact.to_dict())
    digest = hashlib.sha256(payload).hexdigest()
    path = artifacts / f"{digest}.json"
    try:
        with path.open("xb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError:
        if _read_limited(path, limit=MAX_ARTIFACT_BYTES, what="evidence artifact") != payload:
            raise CampaignSchemaError("content-addressed evidence artifact was replaced") from None
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot publish evidence artifact: {safe_exception_text(exc)}"
        ) from exc
    return path


@dataclass(frozen=True)
class _VerifiedOutcome:
    artifact_digest: str
    attempt_id: str
    window_id: str
    case_id: str
    role: str
    source_fingerprint: str
    run_id: str
    result: str
    verified_calls: int

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "schema_version": 1,
            "kind": "verified_case",
            "artifact_digest": self.artifact_digest,
            "attempt_id": self.attempt_id,
            "window_id": self.window_id,
            "case_id": self.case_id,
            "role": self.role,
            "source_fingerprint": self.source_fingerprint,
            "run_id": self.run_id,
            "result": self.result,
            "verified_calls": self.verified_calls,
        }


@dataclass(frozen=True)
class _VerifiedCritical:
    artifact_digest: str
    test_run_id: str
    window_id: str
    source_fingerprint: str
    test_id: str
    passed: bool

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "schema_version": 1,
            "kind": "verified_critical",
            "artifact_digest": self.artifact_digest,
            "test_run_id": self.test_run_id,
            "window_id": self.window_id,
            "source_fingerprint": self.source_fingerprint,
            "test_id": self.test_id,
            "passed": self.passed,
        }


@dataclass(frozen=True)
class AssessmentSnapshot:
    """Opaque verifier-issued view of all append-only outcomes for an assessment."""

    campaign_id: str
    assessment_id: str
    manifest_digest: str
    windows: tuple[EvaluationWindowArtifact, ...]
    outcomes: tuple[_VerifiedOutcome, ...]
    critical: tuple[_VerifiedCritical, ...]
    invalid_window_ids: tuple[str, ...]
    _seal: object = field(repr=False, compare=False)


def campaign_run_expectation(manifest: CampaignManifest, case_id: str) -> RunExpectation:
    case = manifest.case(case_id)
    source = manifest.source(case.source_fingerprint)
    native = case.requested_speed == "native"
    try:
        speed = None if native else float(case.requested_speed)
        options = MatchOptions(
            map_name=case.map_name,
            opponent_race=case.race,
            difficulty=case.difficulty,
            seed=case.seed,
            max_game_seconds=case.game_seconds,
            max_wall_seconds=case.wall_seconds,
            realtime=native,
            decision_provider="typesafe",
            decision_model=manifest.model,
            decision_max_requests=case.request_limit,
            game_speed=speed,
        )
    except ValueError as exc:
        raise CampaignSchemaError("campaign case cannot form a benchmark expectation") from exc
    return RunExpectation(
        version=source.version,
        entrypoint=f"bots.jev.v{source.version}",
        policy_hash=source.policy_hash,
        options=options,
        expected_returned_model=manifest.pricing_snapshot.expected_returned_model,
        snapshot_dir=Path(source.directory),
        require_diagnostics=True,
    )


def _artifact_digest(path: Path, data: bytes) -> str:
    digest = hashlib.sha256(data).hexdigest()
    if path.name != f"{digest}.json":
        raise CampaignSchemaError("evidence artifact filename is not its content digest")
    return digest


def _load_artifacts(
    root: Path,
) -> tuple[
    dict[str, tuple[str, EvaluationWindowArtifact]],
    list[tuple[str, CampaignResultArtifact]],
    list[tuple[str, CriticalTestArtifact]],
]:
    directory = _trusted_path(
        root / "artifacts",
        trusted_root=root,
        what="campaign artifact directory",
        must_exist=True,
    )
    _validate_local_tree(directory, "campaign artifact directory")
    paths = sorted(directory.glob("*.json"))
    if len(paths) > MAX_ARTIFACTS:
        raise CampaignSchemaError("campaign evidence contains too many artifacts")
    windows: dict[str, tuple[str, EvaluationWindowArtifact]] = {}
    results: list[tuple[str, CampaignResultArtifact]] = []
    critical: list[tuple[str, CriticalTestArtifact]] = []
    for path in paths:
        trusted = _trusted_path(
            path,
            trusted_root=directory,
            what="campaign evidence artifact",
            must_exist=True,
        )
        data = _read_limited(trusted, limit=MAX_ARTIFACT_BYTES, what="evidence artifact")
        digest = _artifact_digest(trusted, data)
        doc = _parse_json(data, what="evidence artifact", limit=MAX_ARTIFACT_BYTES)
        kind = _text(doc.get("kind"), "evidence artifact kind")
        if kind == "evaluation_window":
            window = EvaluationWindowArtifact.from_dict(doc)
            if window.window_id in windows:
                raise CampaignSchemaError("evaluation window ID is duplicated")
            windows[window.window_id] = (digest, window)
        elif kind == "campaign_result":
            results.append((digest, CampaignResultArtifact.from_dict(doc)))
        elif kind == "critical_test":
            critical.append((digest, CriticalTestArtifact.from_dict(doc)))
        else:
            raise CampaignSchemaError(f"unknown evidence artifact kind {kind!r}")
    return windows, results, critical


def _bind_window(
    manifest: CampaignManifest,
    window: EvaluationWindowArtifact,
) -> None:
    epoch = manifest.champion_registry.evaluation_epoch
    if (
        window.campaign_id != manifest.campaign_id
        or window.assessment_id != manifest.assessment_id
        or window.evaluation_epoch_id != epoch.epoch_id
        or window.evaluation_epoch_fingerprint != epoch.fingerprint
        or window.manifest_digest != manifest_digest(manifest)
    ):
        raise CampaignSchemaError("evaluation window is not bound to this manifest and epoch")


def _bind_common(
    manifest: CampaignManifest,
    *,
    campaign_id: str,
    assessment_id: str,
    evaluation_epoch_id: str,
    evaluation_epoch_fingerprint: str,
    digest: str,
) -> None:
    epoch = manifest.champion_registry.evaluation_epoch
    if (
        campaign_id != manifest.campaign_id
        or assessment_id != manifest.assessment_id
        or evaluation_epoch_id != epoch.epoch_id
        or evaluation_epoch_fingerprint != epoch.fingerprint
        or digest != manifest_digest(manifest)
    ):
        raise CampaignSchemaError("evidence artifact is not bound to this manifest and epoch")


def _within(window: EvaluationWindowArtifact, completed_at: str) -> bool:
    value = _instant(completed_at, "artifact completed_at")
    return (
        _instant(window.opened_at, "window opened_at")
        <= value
        <= _instant(window.closed_at, "window closed_at")
    )


def _verify_result(
    manifest: CampaignManifest,
    digest: str,
    artifact: CampaignResultArtifact,
    window: EvaluationWindowArtifact,
    run_root: Path,
    verified_sources: set[str],
) -> _VerifiedOutcome:
    _bind_common(
        manifest,
        campaign_id=artifact.campaign_id,
        assessment_id=artifact.assessment_id,
        evaluation_epoch_id=artifact.evaluation_epoch_id,
        evaluation_epoch_fingerprint=artifact.evaluation_epoch_fingerprint,
        digest=artifact.manifest_digest,
    )
    if artifact.window_id != window.window_id or not _within(window, artifact.completed_at):
        raise CampaignSchemaError("campaign result is outside its declared evaluation window")
    case = manifest.case(artifact.case_id)
    source = manifest.source(case.source_fingerprint)
    if (
        artifact.case_configuration_hash != case.configuration_hash
        or artifact.case_order != case.order
        or artifact.case_role != case.role
        or artifact.source_fingerprint != case.source_fingerprint
        or artifact.run_id != artifact.attached_run_id
        or artifact.runtime_source_root != source.directory
        or artifact.source_verified is not True
        or artifact.host_exit_code != EXIT_OK
    ):
        raise CampaignSchemaError("campaign result identity does not match its exact case/source")
    if source.fingerprint not in verified_sources:
        source_root = Path(source.directory)
        _trusted_path(
            source_root,
            trusted_root=source_root,
            what="runtime source root",
            must_exist=True,
        )
        _validate_local_tree(source_root, "runtime source root")
        source.verify(trusted_root=source_root.parent)
        verified_sources.add(source.fingerprint)
    run_dir = _trusted_path(
        run_root / artifact.run_id,
        trusted_root=run_root,
        what="campaign run archive",
        must_exist=True,
    )
    _validate_local_tree(run_dir, "campaign run archive")
    scored = score_run(run_root, artifact.run_id, campaign_run_expectation(manifest, case.case_id))
    if (
        scored.run_id != artifact.run_id
        or scored.status != "complete"
        or scored.result not in CASE_RESULTS
        or not isinstance(scored.verified_calls, int)
        or isinstance(scored.verified_calls, bool)
        or scored.verified_calls <= 0
    ):
        raise CampaignSchemaError("production benchmark scorer rejected the campaign run")
    expected_exit = (
        EXIT_TIMEOUT
        if scored.result == "timeout"
        else EXIT_FAILURE
        if scored.result == "error"
        else EXIT_OK
    )
    if artifact.child_exit_code != expected_exit:
        raise CampaignSchemaError("campaign result child exit contradicts the scored outcome")
    return _VerifiedOutcome(
        artifact_digest=digest,
        attempt_id=artifact.attempt_id,
        window_id=artifact.window_id,
        case_id=case.case_id,
        role=case.role,
        source_fingerprint=case.source_fingerprint,
        run_id=artifact.run_id,
        result=cast(str, scored.result),
        verified_calls=scored.verified_calls,
    )


def _verify_critical(
    manifest: CampaignManifest,
    digest: str,
    artifact: CriticalTestArtifact,
    window: EvaluationWindowArtifact,
) -> _VerifiedCritical:
    _bind_common(
        manifest,
        campaign_id=artifact.campaign_id,
        assessment_id=artifact.assessment_id,
        evaluation_epoch_id=artifact.evaluation_epoch_id,
        evaluation_epoch_fingerprint=artifact.evaluation_epoch_fingerprint,
        digest=artifact.manifest_digest,
    )
    if artifact.window_id != window.window_id or not _within(window, artifact.completed_at):
        raise CampaignSchemaError("critical test is outside its declared evaluation window")
    if (
        artifact.source_fingerprint
        not in {manifest.parent_fingerprint, manifest.candidate_fingerprint}
        or artifact.test_id not in manifest.critical_suite
        or artifact.suite_hash != manifest.critical_suite_hash
    ):
        raise CampaignSchemaError("critical test does not match the frozen source/test pair")
    return _VerifiedCritical(
        artifact_digest=digest,
        test_run_id=artifact.test_run_id,
        window_id=artifact.window_id,
        source_fingerprint=artifact.source_fingerprint,
        test_id=artifact.test_id,
        passed=artifact.exit_code == 0,
    )


def _ensure_unique_consumption(outcomes: Sequence[_VerifiedOutcome]) -> None:
    attempts: set[str] = set()
    runs: set[str] = set()
    ordinary_cases: set[str] = set()
    controls: set[tuple[str, str]] = set()
    for item in outcomes:
        if item.attempt_id in attempts or item.run_id in runs:
            raise CampaignSchemaError("attempt or run archive was replayed")
        attempts.add(item.attempt_id)
        runs.add(item.run_id)
        if item.role == "control":
            key = (item.window_id, item.case_id)
            if key in controls:
                raise CampaignSchemaError("nightly control was duplicated in one window")
            controls.add(key)
        elif item.case_id in ordinary_cases:
            raise CampaignSchemaError("campaign case was consumed more than once")
        else:
            ordinary_cases.add(item.case_id)


def _window_comparability(
    manifest: CampaignManifest,
    windows: Mapping[str, EvaluationWindowArtifact],
    outcomes: Sequence[_VerifiedOutcome],
    critical: Sequence[_VerifiedCritical],
) -> tuple[str, ...]:
    controls = tuple(case for case in manifest.cases if case.role == "control")
    expected = {item.case_id: item.expected_result for item in manifest.control_expectations}
    represented = {item.window_id for item in outcomes} | {item.window_id for item in critical}
    invalid: list[str] = []
    for window_id in represented:
        if window_id not in windows:
            invalid.append(window_id)
            continue
        found = {
            item.case_id: item.result
            for item in outcomes
            if item.window_id == window_id and item.role == "control"
        }
        if set(found) != {case.case_id for case in controls} or any(
            found.get(case.case_id) != expected.get(case.case_id) for case in controls
        ):
            invalid.append(window_id)
    return tuple(sorted(invalid))


def _persist_verified(root: Path, records: Sequence[Mapping[str, JsonValue]]) -> None:
    directory = root / ".verified"
    try:
        directory.mkdir(exist_ok=True)
    except OSError as exc:
        raise CampaignInfrastructureError(
            f"cannot create verified evidence ledger: {safe_exception_text(exc)}"
        ) from exc
    directory = _trusted_path(
        directory,
        trusted_root=root,
        what="verified evidence ledger",
        must_exist=True,
    )
    expected: dict[str, bytes] = {}
    for record in records:
        payload = _canonical(record)
        digest = hashlib.sha256(payload).hexdigest()
        expected[digest] = payload
    existing = sorted(directory.glob("*.json"))
    for path in existing:
        trusted = _trusted_path(
            path,
            trusted_root=directory,
            what="verified evidence record",
            must_exist=True,
        )
        payload = _read_limited(trusted, limit=MAX_ARTIFACT_BYTES, what="verified evidence record")
        digest = _artifact_digest(trusted, payload)
        if expected.get(digest) != payload:
            raise CampaignSchemaError(
                "verified evidence ledger contains an orphan or altered record"
            )
    for digest, payload in expected.items():
        path = directory / f"{digest}.json"
        if path.exists():
            continue
        try:
            with path.open("xb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
        except FileExistsError:
            existing_payload = _read_limited(
                path,
                limit=MAX_ARTIFACT_BYTES,
                what="verified evidence record",
            )
            if existing_payload != payload:
                raise CampaignSchemaError("verified evidence record was replaced") from None
        except OSError as exc:
            raise CampaignInfrastructureError(
                f"cannot append verified evidence: {safe_exception_text(exc)}"
            ) from exc


def verify_assessment(
    manifest: CampaignManifest,
    *,
    evidence_root: Path,
    run_root: Path,
) -> AssessmentSnapshot:
    """Verify immutable artifacts and issue the sole evaluation input type."""

    _reject_path_spelling(evidence_root, "campaign evidence root")
    _walk_existing_components(evidence_root, "campaign evidence root")
    root = _trusted_path(
        evidence_root,
        trusted_root=evidence_root,
        what="campaign evidence root",
        must_exist=True,
    )
    if root.name != manifest.campaign_id:
        raise CampaignSchemaError("campaign evidence root name must equal campaign_id")
    _validate_local_tree(root, "campaign evidence root")
    safe_run_root = _trusted_path(
        run_root,
        trusted_root=run_root,
        what="trusted campaign run root",
        must_exist=True,
    )
    _validate_local_tree(safe_run_root, "trusted campaign run root")
    with _root_lock(root):
        window_records, result_records, critical_records = _load_artifacts(root)
        windows = {key: value for key, (_digest_value, value) in window_records.items()}
        for declared_window in windows.values():
            _bind_window(manifest, declared_window)
        outcomes: list[_VerifiedOutcome] = []
        verified_sources: set[str] = set()
        for digest, result_artifact in result_records:
            result_window = windows.get(result_artifact.window_id)
            if result_window is None:
                raise CampaignSchemaError("campaign result names an absent evaluation window")
            outcomes.append(
                _verify_result(
                    manifest,
                    digest,
                    result_artifact,
                    result_window,
                    safe_run_root,
                    verified_sources,
                )
            )
        _ensure_unique_consumption(outcomes)
        critical: list[_VerifiedCritical] = []
        pairs: set[tuple[str, str]] = set()
        test_runs: set[str] = set()
        for digest, critical_artifact in critical_records:
            critical_window = windows.get(critical_artifact.window_id)
            if critical_window is None:
                raise CampaignSchemaError("critical test names an absent evaluation window")
            verified = _verify_critical(
                manifest,
                digest,
                critical_artifact,
                critical_window,
            )
            pair = (verified.source_fingerprint, verified.test_id)
            if pair in pairs or verified.test_run_id in test_runs:
                raise CampaignSchemaError("critical source/test result was duplicated or replayed")
            pairs.add(pair)
            test_runs.add(verified.test_run_id)
            critical.append(verified)
        invalid_windows = _window_comparability(manifest, windows, outcomes, critical)
        records: list[Mapping[str, JsonValue]] = [item.to_dict() for item in outcomes]
        records.extend(item.to_dict() for item in critical)
        _persist_verified(root, records)
    return AssessmentSnapshot(
        campaign_id=manifest.campaign_id,
        assessment_id=manifest.assessment_id,
        manifest_digest=manifest_digest(manifest),
        windows=tuple(sorted(windows.values(), key=lambda item: item.window_id)),
        outcomes=tuple(outcomes),
        critical=tuple(critical),
        invalid_window_ids=invalid_windows,
        _seal=_SNAPSHOT_SEAL,
    )


@dataclass(frozen=True)
class StratumEvaluation:
    race: str
    difficulty: int
    candidate_wins: int
    candidate_games: int
    parent_wins: int
    parent_games: int
    candidate_rate: Fraction
    parent_rate: Fraction
    historical_reference_rate: Fraction
    candidate_minus_parent: Fraction
    candidate_minus_reference: Fraction

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "race": self.race,
            "difficulty": self.difficulty,
            "candidate_wins": self.candidate_wins,
            "candidate_games": self.candidate_games,
            "parent_wins": self.parent_wins,
            "parent_games": self.parent_games,
            "candidate_rate": _ratio(self.candidate_rate),
            "parent_rate": _ratio(self.parent_rate),
            "historical_reference_rate": _ratio(self.historical_reference_rate),
            "candidate_minus_parent": _ratio(self.candidate_minus_parent),
            "candidate_minus_reference": _ratio(self.candidate_minus_reference),
        }


@dataclass(frozen=True)
class PromotionEvaluation:
    verdict: Verdict
    reasons: tuple[str, ...]
    missing_case_ids: tuple[str, ...]
    invalid_case_ids: tuple[str, ...]
    candidate_wins: int
    parent_wins: int
    candidate_games: int
    parent_games: int
    candidate_score: Fraction | None
    parent_score: Fraction | None
    historical_reference_score: Fraction | None
    candidate_minus_parent: Fraction | None
    candidate_minus_reference: Fraction | None
    regressed_races: tuple[str, ...]
    regressed_difficulties: tuple[int, ...]
    strata: tuple[StratumEvaluation, ...]

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "verdict": self.verdict,
            "reasons": list(self.reasons),
            "missing_case_ids": list(self.missing_case_ids),
            "invalid_case_ids": list(self.invalid_case_ids),
            "candidate_wins": self.candidate_wins,
            "parent_wins": self.parent_wins,
            "candidate_games": self.candidate_games,
            "parent_games": self.parent_games,
            "candidate_score": _ratio(self.candidate_score),
            "parent_score": _ratio(self.parent_score),
            "historical_reference_score": _ratio(self.historical_reference_score),
            "candidate_minus_parent": _ratio(self.candidate_minus_parent),
            "candidate_minus_reference": _ratio(self.candidate_minus_reference),
            "regressed_races": list(self.regressed_races),
            "regressed_difficulties": list(self.regressed_difficulties),
            "strata": [stratum.to_dict() for stratum in self.strata],
        }


@dataclass(frozen=True)
class ScreenEvaluation:
    verdict: ScreenVerdict
    reasons: tuple[str, ...]
    candidate_wins: int
    parent_wins: int
    missing_case_ids: tuple[str, ...]
    invalid_case_ids: tuple[str, ...]

    def to_dict(self) -> dict[str, JsonValue]:
        return {
            "verdict": self.verdict,
            "reasons": list(self.reasons),
            "candidate_wins": self.candidate_wins,
            "parent_wins": self.parent_wins,
            "missing_case_ids": list(self.missing_case_ids),
            "invalid_case_ids": list(self.invalid_case_ids),
        }


@dataclass(frozen=True)
class _Collected:
    outcomes: Mapping[str, str]
    missing: tuple[str, ...]
    invalid: tuple[str, ...]
    reliability_errors: tuple[str, ...]


def _require_snapshot(manifest: CampaignManifest, snapshot: AssessmentSnapshot) -> None:
    if (
        snapshot._seal is not _SNAPSHOT_SEAL
        or snapshot.campaign_id != manifest.campaign_id
        or snapshot.assessment_id != manifest.assessment_id
        or snapshot.manifest_digest != manifest_digest(manifest)
    ):
        raise CampaignSchemaError(
            "evaluation requires a verifier-issued snapshot for this manifest"
        )


def _collect(
    cases: Sequence[CampaignCase],
    snapshot: AssessmentSnapshot,
) -> _Collected:
    by_case = {item.case_id: item for item in snapshot.outcomes if item.role != "control"}
    outcomes: dict[str, str] = {}
    missing: list[str] = []
    invalid: list[str] = []
    reliability: list[str] = []
    bad_windows = set(snapshot.invalid_window_ids)
    for case in cases:
        current = by_case.get(case.case_id)
        if current is None:
            missing.append(case.case_id)
            continue
        if current.window_id in bad_windows:
            invalid.append(case.case_id)
            continue
        outcomes[case.case_id] = current.result
        if current.result == "error":
            reliability.append(case.case_id)
    return _Collected(
        outcomes=outcomes,
        missing=tuple(sorted(missing)),
        invalid=tuple(sorted(invalid)),
        reliability_errors=tuple(sorted(reliability)),
    )


@dataclass(frozen=True)
class _CriticalGate:
    incomplete: bool
    failed: bool


def _critical_gate(manifest: CampaignManifest, snapshot: AssessmentSnapshot) -> _CriticalGate:
    required = {
        (source, test_id)
        for source in (manifest.parent_fingerprint, manifest.candidate_fingerprint)
        for test_id in manifest.critical_suite
    }
    records = {
        (item.source_fingerprint, item.test_id): item
        for item in snapshot.critical
        if item.window_id not in set(snapshot.invalid_window_ids)
    }
    return _CriticalGate(
        incomplete=set(records) != required,
        failed=any(not item.passed for item in records.values()),
    )


def _wins(cases: Sequence[CampaignCase], outcomes: Mapping[str, str], source: str) -> int:
    return sum(
        case.source_fingerprint == source and outcomes.get(case.case_id) == "win" for case in cases
    )


def _games(cases: Sequence[CampaignCase], source: str) -> int:
    return sum(case.source_fingerprint == source for case in cases)


def evaluate_screen(
    manifest: CampaignManifest,
    snapshot: AssessmentSnapshot,
) -> ScreenEvaluation:
    """Apply D3's screen only to verifier-issued, nightly-controlled outcomes."""

    _require_snapshot(manifest, snapshot)
    if manifest.no_change:
        return ScreenEvaluation(
            verdict="no_change",
            reasons=("candidate fingerprint equals current parent",),
            candidate_wins=0,
            parent_wins=0,
            missing_case_ids=(),
            invalid_case_ids=(),
        )
    cases = tuple(case for case in manifest.cases if case.role == "screen")
    collected = _collect(cases, snapshot)
    critical = _critical_gate(manifest, snapshot)
    candidate_wins = _wins(cases, collected.outcomes, manifest.candidate_fingerprint)
    parent_wins = _wins(cases, collected.outcomes, manifest.parent_fingerprint)
    reasons: list[str] = []
    if collected.missing:
        reasons.append("screen evidence is missing")
    if collected.invalid:
        reasons.append("screen evidence belongs to a non-comparable window")
    if critical.incomplete:
        reasons.append("critical suite evidence is missing or not comparable")
    if collected.missing or collected.invalid or critical.incomplete:
        verdict: ScreenVerdict = "incomplete"
    elif critical.failed:
        reasons.append("critical scenario suite failed")
        verdict = "rejected"
    elif collected.reliability_errors:
        reasons.append("candidate or parent produced a bot error")
        verdict = "rejected"
    elif candidate_wins < parent_wins:
        reasons.append("candidate won fewer paired screen cases than current parent")
        verdict = "rejected"
    else:
        reasons.append("candidate tied or exceeded current parent on the paired screen")
        verdict = "advanced"
    return ScreenEvaluation(
        verdict=verdict,
        reasons=tuple(reasons),
        candidate_wins=candidate_wins,
        parent_wins=parent_wins,
        missing_case_ids=collected.missing,
        invalid_case_ids=collected.invalid,
    )


def _empty(verdict: Verdict, reason: str) -> PromotionEvaluation:
    return PromotionEvaluation(
        verdict=verdict,
        reasons=(reason,),
        missing_case_ids=(),
        invalid_case_ids=(),
        candidate_wins=0,
        parent_wins=0,
        candidate_games=0,
        parent_games=0,
        candidate_score=None,
        parent_score=None,
        historical_reference_score=None,
        candidate_minus_parent=None,
        candidate_minus_reference=None,
        regressed_races=(),
        regressed_difficulties=(),
        strata=(),
    )


def _strata(
    manifest: CampaignManifest,
    cases: Sequence[CampaignCase],
    outcomes: Mapping[str, str],
) -> tuple[StratumEvaluation, ...]:
    grouped: dict[Stratum, list[CampaignCase]] = defaultdict(list)
    for case in cases:
        grouped[case.stratum].append(case)
    weights = {
        item.fingerprint: Fraction(item.weight_millionths, WEIGHT_SCALE)
        for item in manifest.champion_weights
    }
    result: list[StratumEvaluation] = []
    for (race, difficulty), stratum_cases in sorted(
        grouped.items(), key=lambda item: (item[0][1], item[0][0])
    ):
        rates: dict[str, Fraction] = {}
        sources = {case.source_fingerprint for case in stratum_cases}
        for source in sources:
            source_cases = [case for case in stratum_cases if case.source_fingerprint == source]
            wins = sum(outcomes[case.case_id] == "win" for case in source_cases)
            rates[source] = Fraction(wins, len(source_cases))
        candidate_rate = rates[manifest.candidate_fingerprint]
        parent_rate = rates[manifest.parent_fingerprint]
        historical = sum((weight * rates[source] for source, weight in weights.items()), Fraction())
        candidate_cases = [
            case
            for case in stratum_cases
            if case.source_fingerprint == manifest.candidate_fingerprint
        ]
        parent_cases = [
            case for case in stratum_cases if case.source_fingerprint == manifest.parent_fingerprint
        ]
        result.append(
            StratumEvaluation(
                race=race,
                difficulty=difficulty,
                candidate_wins=sum(outcomes[case.case_id] == "win" for case in candidate_cases),
                candidate_games=len(candidate_cases),
                parent_wins=sum(outcomes[case.case_id] == "win" for case in parent_cases),
                parent_games=len(parent_cases),
                candidate_rate=candidate_rate,
                parent_rate=parent_rate,
                historical_reference_rate=historical,
                candidate_minus_parent=candidate_rate - parent_rate,
                candidate_minus_reference=candidate_rate - historical,
            )
        )
    return tuple(result)


def _floor_regressions(
    cases: Sequence[CampaignCase],
    outcomes: Mapping[str, str],
    candidate: str,
    parent: str,
) -> tuple[tuple[str, ...], tuple[int, ...]]:
    races = sorted({case.race for case in cases})
    difficulties = sorted({case.difficulty for case in cases})
    regressed_races = tuple(
        race
        for race in races
        if _wins([case for case in cases if case.race == race], outcomes, candidate)
        < _wins([case for case in cases if case.race == race], outcomes, parent)
    )
    regressed_difficulties = tuple(
        difficulty
        for difficulty in difficulties
        if _wins([case for case in cases if case.difficulty == difficulty], outcomes, candidate)
        < _wins([case for case in cases if case.difficulty == difficulty], outcomes, parent)
    )
    return regressed_races, regressed_difficulties


def evaluate_promotion(
    manifest: CampaignManifest,
    snapshot: AssessmentSnapshot,
) -> PromotionEvaluation:
    """Apply promotion only after the same verified assessment advanced its screen."""

    _require_snapshot(manifest, snapshot)
    if manifest.no_change:
        return _empty("no_change", "candidate fingerprint equals current parent")
    screen = evaluate_screen(manifest, snapshot)
    if screen.verdict != "advanced":
        if screen.verdict == "incomplete":
            return replace(
                _empty("incomplete", "promotion requires a complete advanced screen"),
                missing_case_ids=screen.missing_case_ids,
                invalid_case_ids=screen.invalid_case_ids,
            )
        return _empty("regressed", "candidate did not advance the required screen")
    promotion = tuple(case for case in manifest.cases if case.role == "promotion")
    if not promotion:
        return _empty("incomplete", "manifest contains no promotion cases")
    collected = _collect(promotion, snapshot)
    candidate_games = _games(promotion, manifest.candidate_fingerprint)
    parent_games = _games(promotion, manifest.parent_fingerprint)
    candidate_wins = _wins(promotion, collected.outcomes, manifest.candidate_fingerprint)
    parent_wins = _wins(promotion, collected.outcomes, manifest.parent_fingerprint)
    if collected.missing or collected.invalid:
        reasons: list[str] = []
        if collected.missing:
            reasons.append("promotion evidence is missing")
        if collected.invalid:
            reasons.append("promotion evidence belongs to a non-comparable window")
        return PromotionEvaluation(
            verdict="incomplete",
            reasons=tuple(reasons),
            missing_case_ids=collected.missing,
            invalid_case_ids=collected.invalid,
            candidate_wins=candidate_wins,
            parent_wins=parent_wins,
            candidate_games=candidate_games,
            parent_games=parent_games,
            candidate_score=None,
            parent_score=None,
            historical_reference_score=None,
            candidate_minus_parent=None,
            candidate_minus_reference=None,
            regressed_races=(),
            regressed_difficulties=(),
            strata=(),
        )
    promotion_outcomes = {case.case_id: collected.outcomes[case.case_id] for case in promotion}
    strata = _strata(manifest, promotion, promotion_outcomes)
    if not strata:
        return _empty("incomplete", "promotion panel has no strata")
    count = len(strata)
    candidate_score = sum((item.candidate_rate for item in strata), Fraction()) / count
    parent_score = sum((item.parent_rate for item in strata), Fraction()) / count
    historical = sum((item.historical_reference_rate for item in strata), Fraction()) / count
    versus_parent = candidate_score - parent_score
    versus_reference = candidate_score - historical
    regressed_races, regressed_difficulties = _floor_regressions(
        promotion,
        promotion_outcomes,
        manifest.candidate_fingerprint,
        manifest.parent_fingerprint,
    )
    critical = _critical_gate(manifest, snapshot)
    reasons = []
    if critical.failed:
        reasons.append("critical scenario suite failed")
    if collected.reliability_errors:
        reasons.append("campaign evidence contains a bot error")
    if candidate_wins < parent_wins:
        reasons.append("candidate won fewer promotion cases than current parent")
    if regressed_races:
        reasons.append("candidate lost a per-race floor")
    if regressed_difficulties:
        reasons.append("candidate lost a per-difficulty floor")
    regressed = (
        critical.failed
        or bool(collected.reliability_errors)
        or candidate_wins < parent_wins
        or bool(regressed_races)
        or bool(regressed_difficulties)
    )
    if regressed:
        verdict: Verdict = "regressed"
    elif candidate_wins <= parent_wins:
        verdict = "inconclusive"
        reasons.append("candidate did not win more cases than current parent")
    elif versus_reference < MINIMUM_WEIGHTED_IMPROVEMENT:
        verdict = "inconclusive"
        reasons.append("weighted historical improvement is below 0.10")
    else:
        verdict = "promoted"
        reasons.append("all experimental promotion gates passed")
    return PromotionEvaluation(
        verdict=verdict,
        reasons=tuple(reasons),
        missing_case_ids=(),
        invalid_case_ids=(),
        candidate_wins=candidate_wins,
        parent_wins=parent_wins,
        candidate_games=candidate_games,
        parent_games=parent_games,
        candidate_score=candidate_score,
        parent_score=parent_score,
        historical_reference_score=historical,
        candidate_minus_parent=versus_parent,
        candidate_minus_reference=versus_reference,
        regressed_races=regressed_races,
        regressed_difficulties=regressed_difficulties,
        strata=strata,
    )
