"""Campaign provenance, matrix, persistence, seed, and offline CLI contracts."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import uuid
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from jev import benchmark, campaign
from jev.campaign import (
    CRITICAL_TEST_IDS,
    CampaignInfrastructureError,
    CampaignManifest,
    CampaignSchemaError,
    ChampionEntry,
    ChampionRegistry,
    ControlBaseline,
    DependencyVersion,
    EnvironmentReference,
    ExposedSeedInventory,
    FileHash,
    SourceReference,
    ViewerReference,
    build_manifest,
    freeze_critical_suite,
    prepare_campaign,
    read_campaign_manifest,
    read_manifest,
    read_seed_inventory,
    validate_critical_suite,
)

REPO = Path(__file__).parents[1].resolve()
SCRIPT = REPO / "scripts" / "run_jev_campaign.py"


def _uid(number: int) -> str:
    return uuid.UUID(int=number, version=4).hex


def _digest(number: int) -> str:
    return f"{number:064x}"


def _ids(start: int = 10_000) -> Callable[[], str]:
    current = start

    def next_id() -> str:
        nonlocal current
        current += 1
        return _uid(current)

    return next_id


def _environment() -> EnvironmentReference:
    return EnvironmentReference.create(
        platform_name="test-platform",
        python="CPython test",
        sc2_build="Base1",
        map_name="Simple64",
        map_sha256=_digest(900),
        uv_lock_sha256=_digest(901),
        dependencies=(DependencyVersion(name="burnysc2", version="test"),),
    )


def _viewer() -> ViewerReference:
    return ViewerReference.create(
        name="Observer Rush",
        requested_speed="2",
        files=(FileHash(path="viewer.py", sha256=_digest(902)),),
    )


def _controls() -> tuple[ControlBaseline, ...]:
    return tuple(
        ControlBaseline(race=race, seed=700 + index, expected_result="loss")
        for index, race in enumerate(benchmark.RACES)
    )


def _copy_runtime_source(destination: Path, marker: int) -> Path:
    for relative in benchmark.runtime_source_paths(REPO, "v2"):
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / relative, target)
    changed = destination / "src" / "jev" / "campaign.py"
    with changed.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"\n# frozen campaign test variant {marker}\n")
    return destination


@pytest.fixture(scope="session")
def frozen_sources(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Mapping[str, SourceReference]]:
    work = tmp_path_factory.mktemp("campaign-sources")
    snapshots = work / "snapshots"
    roots = [REPO]
    roots.extend(_copy_runtime_source(work / f"source-{index}", index) for index in range(1, 4))
    names = ("original", "distinct", "parent", "candidate")
    references: dict[str, SourceReference] = {}
    for name, root in zip(names, roots, strict=True):
        captured = benchmark.capture_source(root, "v2", snapshots)
        assert captured.directory is not None
        references[name] = SourceReference.from_directory(
            captured.directory,
            trusted_root=snapshots,
        )
    assert len({item.fingerprint for item in references.values()}) == 4
    return snapshots, references


def _registry(sources: Mapping[str, SourceReference]) -> ChampionRegistry:
    environment = _environment()
    viewer = _viewer()
    registry = ChampionRegistry.bootstrap(
        original=sources["original"],
        assessment_id=_uid(101),
        promoted_at="2026-10-10T00:00:00Z",
        behavior_fingerprint=_digest(101),
        environment_fingerprint=environment.fingerprint,
        viewer_fingerprint=viewer.fingerprint,
        controls=_controls(),
        evaluation_epoch_id=_uid(100),
    )
    registry = registry.append(
        source=sources["distinct"],
        parent_fingerprint=sources["original"].fingerprint,
        assessment_id=_uid(102),
        promoted_at="2026-10-11T00:00:00Z",
        behavior_fingerprint=_digest(102),
        environment_fingerprint=environment.fingerprint,
        viewer_fingerprint=viewer.fingerprint,
        controls=_controls(),
    )
    return registry.append(
        source=sources["parent"],
        parent_fingerprint=sources["distinct"].fingerprint,
        assessment_id=_uid(103),
        promoted_at="2026-10-12T00:00:00Z",
        behavior_fingerprint=_digest(103),
        environment_fingerprint=environment.fingerprint,
        viewer_fingerprint=viewer.fingerprint,
        controls=_controls(),
    )


def _manifest(
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
    *,
    candidate_name: str = "candidate",
    campaign_id: int = 200,
    promotion_seeds: tuple[int, ...] = (303, 404, 505),
    seed_inventory: ExposedSeedInventory | None = None,
    development_seed: int = 12345,
) -> CampaignManifest:
    root, sources = frozen_sources
    return build_manifest(
        parent=sources["parent"],
        candidate=sources[candidate_name],
        champion_registry=_registry(sources),
        environment=_environment(),
        viewer=_viewer(),
        trusted_snapshot_root=root,
        repo_root=REPO,
        seed_inventory=seed_inventory,
        campaign_id=_uid(campaign_id),
        assessment_id=_uid(campaign_id + 1),
        created_at="2026-10-13T00:00:00Z",
        development_seed=development_seed,
        promotion_seeds=promotion_seeds,
        id_factory=_ids(campaign_id * 100),
    )


def test_no_change_campaign_exposes_no_panel_or_seed(
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(
        frozen_sources,
        candidate_name="parent",
        promotion_seeds=(),
    )
    assert manifest.no_change
    assert manifest.cases == () and manifest.promotion_seeds == ()
    assert manifest.seed_inventory.reservations == ()


def test_registry_resolves_permanent_original_and_true_half_quarter_weights(
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    _, sources = frozen_sources
    registry = _registry(sources)
    manifest = _manifest(frozen_sources)

    assert registry.original().source == sources["original"]
    assert [(item.weight_millionths, item.roles) for item in manifest.champion_weights] == [
        (500_000, ("current_parent",)),
        (250_000, ("original_anchor",)),
        (250_000, ("distinct_champion",)),
    ]
    assert [item.fingerprint for item in manifest.champion_weights] == [
        sources["parent"].fingerprint,
        sources["original"].fingerprint,
        sources["distinct"].fingerprint,
    ]
    anchor = registry.entries[0]
    forged_anchor = ChampionEntry.create(
        ordinal=anchor.ordinal,
        source=anchor.source,
        parent_fingerprint=anchor.parent_fingerprint,
        assessment_id=anchor.assessment_id,
        original=False,
        promoted_at=anchor.promoted_at,
        behavior_fingerprint=anchor.behavior_fingerprint,
        environment_fingerprint=anchor.environment_fingerprint,
        viewer_fingerprint=anchor.viewer_fingerprint,
        evaluation_epoch_fingerprint=anchor.evaluation_epoch_fingerprint,
        controls=anchor.controls,
        previous_entry_hash=anchor.previous_entry_hash,
    )
    with pytest.raises(CampaignSchemaError, match="permanent original"):
        ChampionRegistry.create(
            evaluation_epoch=registry.evaluation_epoch,
            entries=(forged_anchor,),
        )
    with pytest.raises(CampaignSchemaError, match="stale"):
        registry.append(
            source=sources["candidate"],
            parent_fingerprint=sources["original"].fingerprint,
            assessment_id=_uid(104),
            promoted_at="2026-10-13T00:00:00Z",
            behavior_fingerprint=_digest(104),
            environment_fingerprint=_environment().fingerprint,
            viewer_fingerprint=_viewer().fingerprint,
            controls=_controls(),
        )
    with pytest.raises(CampaignSchemaError, match="evaluation epoch"):
        registry.append(
            source=sources["candidate"],
            parent_fingerprint=sources["parent"].fingerprint,
            assessment_id=_uid(105),
            promoted_at="2026-10-13T00:00:00Z",
            behavior_fingerprint=_digest(105),
            environment_fingerprint=_digest(999),
            viewer_fingerprint=_viewer().fingerprint,
            controls=_controls(),
        )


def test_exact_case_order_and_settings_match_an_independent_oracle(
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    _, sources = frozen_sources
    before = {panel: benchmark.panel_cases(panel) for panel in benchmark.PANELS}
    manifest = _manifest(frozen_sources)
    expected: list[tuple[str, str, str, int, int]] = []
    generator = random.Random(12345)
    screen_seeds: list[int] = []
    while len(screen_seeds) < 3:
        seed = generator.randrange(campaign.MAX_SEED + 1)
        if seed not in screen_seeds:
            screen_seeds.append(seed)
    for index, race in enumerate(benchmark.RACES):
        pair = (
            (sources["candidate"], sources["parent"])
            if index % 2 == 0
            else (sources["parent"], sources["candidate"])
        )
        expected.extend(
            ("screen", source.fingerprint, race, 3, screen_seeds[index]) for source in pair
        )
    expected.extend(
        ("control", sources["parent"].fingerprint, item.race, 3, item.seed) for item in _controls()
    )
    promotion_sources = (
        sources["candidate"].fingerprint,
        sources["parent"].fingerprint,
        sources["original"].fingerprint,
        sources["distinct"].fingerprint,
    )
    configuration = 0
    for difficulty in (3, 4):
        for race in benchmark.RACES:
            for seed in (303, 404, 505):
                order = (
                    promotion_sources
                    if configuration % 2 == 0
                    else tuple(reversed(promotion_sources))
                )
                expected.extend(("promotion", source, race, difficulty, seed) for source in order)
                configuration += 1

    actual = [
        (case.role, case.source_fingerprint, case.race, case.difficulty, case.seed)
        for case in manifest.cases
    ]
    assert actual == expected
    assert all(
        (
            case.map_name,
            case.requested_speed,
            case.game_seconds,
            case.wall_seconds,
            case.request_limit,
            case.assessment_id,
            case.evaluation_epoch_id,
            case.evaluation_epoch_fingerprint,
        )
        == (
            "Simple64",
            "2",
            900,
            1200,
            450,
            manifest.assessment_id,
            manifest.evaluation_epoch_id,
            manifest.champion_registry.evaluation_epoch.fingerprint,
        )
        for case in manifest.cases
    )
    for case in manifest.cases:
        independent = {
            "role": case.role,
            "source_fingerprint": case.source_fingerprint,
            "map": case.map_name,
            "race": case.race,
            "difficulty": case.difficulty,
            "seed": case.seed,
            "requested_speed": case.requested_speed,
            "game_seconds": case.game_seconds,
            "wall_seconds": case.wall_seconds,
            "request_limit": 450,
            "assessment_id": manifest.assessment_id,
            "evaluation_epoch_id": manifest.evaluation_epoch_id,
            "evaluation_epoch_fingerprint": (
                manifest.champion_registry.evaluation_epoch.fingerprint
            ),
        }
        encoded = (json.dumps(independent, sort_keys=True, separators=(",", ":")) + "\n").encode()
        assert case.configuration_hash == hashlib.sha256(encoded).hexdigest()
    assert [case.order for case in manifest.cases] == list(range(81))
    assert len({case.case_id for case in manifest.cases}) == 81
    assert before == {panel: benchmark.panel_cases(panel) for panel in benchmark.PANELS}


def test_seeds_reject_j2_screen_control_and_lineage_history(
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    root, sources = frozen_sources
    registry = _registry(sources)
    old = ExposedSeedInventory.empty(registry.lineage_id).reserve(
        _uid(190),
        screen_seeds=(601, 602, 603),
        control_seeds=(701, 702, 703),
        promotion_seeds=(303, 404, 505),
    )
    with pytest.raises(CampaignSchemaError, match="lineage history"):
        _manifest(frozen_sources, seed_inventory=old)
    with pytest.raises(CampaignSchemaError, match="J2, screen, control"):
        _manifest(frozen_sources, promotion_seeds=(11, 404, 505))
    screen_seed = random.Random(12345).randrange(campaign.MAX_SEED + 1)
    with pytest.raises(CampaignSchemaError, match="J2, screen, control"):
        _manifest(frozen_sources, promotion_seeds=(screen_seed, 404, 505))
    with pytest.raises(CampaignSchemaError, match="J2, screen, control"):
        _manifest(frozen_sources, promotion_seeds=(700, 404, 505))
    with pytest.raises(CampaignSchemaError, match="could not produce"):
        build_manifest(
            parent=sources["parent"],
            candidate=sources["candidate"],
            champion_registry=registry,
            environment=_environment(),
            viewer=_viewer(),
            trusted_snapshot_root=root,
            repo_root=REPO,
            campaign_id=_uid(500),
            assessment_id=_uid(501),
            created_at="2026-10-13T00:00:00Z",
            development_seed=12345,
            randbelow=lambda _limit: 11,
            id_factory=_ids(50_000),
        )
    first = _manifest(frozen_sources, campaign_id=210, promotion_seeds=(606, 607, 608))
    historical_screen = first.seed_inventory.reservations[-1].screen_seeds[0]
    with pytest.raises(CampaignSchemaError, match="lineage history"):
        _manifest(
            frozen_sources,
            campaign_id=220,
            seed_inventory=first.seed_inventory,
            development_seed=54321,
            promotion_seeds=(historical_screen, 609, 610),
        )


def test_manifest_validation_rejects_bool_window_and_impossible_timestamp(
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    root, _ = frozen_sources
    document = _manifest(frozen_sources).to_dict()
    document["window_seconds"] = True
    with pytest.raises(CampaignSchemaError, match="window_seconds"):
        CampaignManifest.from_dict(
            document,
            trusted_snapshot_root=root,
            repo_root=REPO,
        )
    document = _manifest(frozen_sources, campaign_id=202).to_dict()
    document["created_at"] = "2026-02-30T00:00:00Z"
    with pytest.raises(CampaignSchemaError, match="real UTC instant"):
        CampaignManifest.from_dict(
            document,
            trusted_snapshot_root=root,
            repo_root=REPO,
        )


def test_strict_bounded_reader_rejects_duplicate_keys(
    tmp_path: Path,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    root, _ = frozen_sources
    path = tmp_path / "manifest.json"
    path.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
    with pytest.raises(CampaignSchemaError, match="duplicate"):
        read_manifest(
            path,
            manifest_root=tmp_path,
            trusted_snapshot_root=root,
            repo_root=REPO,
        )


@pytest.mark.parametrize(
    "payload",
    (
        b"{" + b" " * campaign.MAX_MANIFEST_BYTES + b"}",
        ("[" * 200 + "0" + "]" * 200).encode(),
    ),
    ids=("oversized", "deep"),
)
def test_strict_reader_rejects_oversized_or_deep_json(
    tmp_path: Path,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
    payload: bytes,
) -> None:
    root, _ = frozen_sources
    path = tmp_path / "manifest.json"
    path.write_bytes(payload)
    with pytest.raises(CampaignSchemaError):
        read_manifest(
            path,
            manifest_root=tmp_path,
            trusted_snapshot_root=root,
            repo_root=REPO,
        )


def test_paths_require_absolute_local_roots_and_reject_link_escape(
    tmp_path: Path,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    snapshot_root, sources = frozen_sources
    with pytest.raises(CampaignSchemaError, match="absolute local"):
        SourceReference.from_directory(Path("relative"), trusted_root=snapshot_root)
    with pytest.raises(CampaignSchemaError, match="absolute local"):
        SourceReference.from_directory(Path(r"\\server\share\snapshot"), trusted_root=snapshot_root)
    link = tmp_path / "linked-snapshot"
    try:
        os.symlink(
            sources["parent"].directory,
            link,
            target_is_directory=True,
        )
    except OSError:
        pytest.skip("directory symlinks are unavailable on this host")
    with pytest.raises(CampaignSchemaError, match="symlink, junction, or reparse"):
        SourceReference.from_directory(link, trusted_root=tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="Windows junction semantics")
def test_nested_snapshot_junction_is_rejected_before_hashing(tmp_path: Path) -> None:
    source = _copy_runtime_source(tmp_path / "source", 44)
    outside = tmp_path / "outside"
    outside.mkdir()
    nested = source / "src" / "jev" / "junction"
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(nested), str(outside)],
        check=True,
        capture_output=True,
        text=True,
    )
    with pytest.raises(CampaignSchemaError, match="symlink, junction, or reparse"):
        SourceReference.from_directory(source, trusted_root=tmp_path)


def test_atomic_publication_rolls_back_manifest_and_seed_reservation_on_failure(
    tmp_path: Path,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot_root, _ = frozen_sources
    manifest = _manifest(frozen_sources)
    campaigns = (tmp_path / "campaigns").resolve()

    def fail_after_first_file(directory: Path, current: CampaignManifest) -> None:
        (directory / campaign.MANIFEST_FILE).write_text("partial", encoding="utf-8")
        raise OSError("disk failure")

    monkeypatch.setattr(campaign, "_write_files", fail_after_first_file)
    with pytest.raises(campaign.CampaignInfrastructureError, match="cannot publish"):
        prepare_campaign(
            campaigns,
            manifest,
            trusted_snapshot_root=snapshot_root,
            repo_root=REPO,
        )
    assert not (campaigns / manifest.campaign_id).exists()
    assert not list(campaigns.glob(".*.staging"))
    assert read_seed_inventory(campaigns, manifest.champion_registry.lineage_id) == (
        ExposedSeedInventory.empty(manifest.champion_registry.lineage_id)
    )


def test_write_once_round_trip_and_digest_tamper_detection(
    tmp_path: Path,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    snapshot_root, _ = frozen_sources
    manifest = _manifest(frozen_sources, campaign_id=210)
    campaigns = (tmp_path / "campaigns").resolve()
    directory = prepare_campaign(
        campaigns,
        manifest,
        trusted_snapshot_root=snapshot_root,
        repo_root=REPO,
    )
    assert (
        read_campaign_manifest(
            directory,
            campaign_root=campaigns,
            trusted_snapshot_root=snapshot_root,
            repo_root=REPO,
        )
        == manifest
    )
    with pytest.raises(CampaignSchemaError, match="already exists"):
        prepare_campaign(
            campaigns,
            manifest,
            trusted_snapshot_root=snapshot_root,
            repo_root=REPO,
        )
    path = directory / campaign.MANIFEST_FILE
    document = json.loads(path.read_text(encoding="utf-8"))
    document["window_seconds"] -= 1
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(CampaignSchemaError, match="changed after preparation"):
        read_campaign_manifest(
            directory,
            campaign_root=campaigns,
            trusted_snapshot_root=snapshot_root,
            repo_root=REPO,
        )


def test_critical_suite_freezes_exact_d8_files_and_detects_fixture_drift(
    tmp_path: Path,
) -> None:
    frozen = freeze_critical_suite(REPO, CRITICAL_TEST_IDS)
    assert CRITICAL_TEST_IDS == (
        "tests/test_jev_decision.py::test_repeated_recover_answers_release_a_rebuilt_army_and_expose_completion",
        "tests/test_jev_plans.py::test_v2_defends_the_second_base_once_its_nexus_stands",
        "tests/test_jev_decision.py::test_coordinator_is_nonblocking_keeps_one_request_and_honors_cadence_and_cap",
        "tests/test_jev_v2.py::test_emergency_defense_runs_while_a_request_is_pending",
        "tests/test_jev_v2.py::test_production_continues_while_a_hosted_request_is_pending",
        "tests/test_jev_v2.py::test_each_production_mix_changes_which_units_are_trained",
        "tests/test_jev_decision.py::test_a_late_expansion_reply_is_refused_when_its_plan_state_changed",
        "tests/test_jev_plans.py::test_v2_aborts_after_three_worker_recoveries_and_releases_every_hold",
    )
    miniature = tmp_path / "repo"
    for item in frozen:
        target = miniature / item.path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / item.path, target)
    local = freeze_critical_suite(miniature, CRITICAL_TEST_IDS)
    changed = miniature / local[0].path
    with changed.open("a", encoding="utf-8") as handle:
        handle.write("\n ")
    with pytest.raises(CampaignSchemaError, match="content changed"):
        validate_critical_suite(miniature, CRITICAL_TEST_IDS, local)


def _load_cli() -> ModuleType:
    name = f"jev_campaign_cli_test_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def cli_module() -> Iterator[ModuleType]:
    module = _load_cli()
    yield module
    sys.modules.pop(module.__name__, None)


def test_cli_prepare_is_guarded_offline_uses_distinct_snapshots_and_nonempty_matrix(
    tmp_path: Path,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    snapshot_root, sources = frozen_sources

    def forbidden(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("network/process action attempted")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(subprocess, "run", forbidden)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", forbidden)
    monkeypatch.setattr(asyncio, "create_subprocess_shell", forbidden)
    monkeypatch.setattr(os, "system", forbidden)
    map_path = tmp_path / "Simple64.SC2Map"
    map_path.write_bytes(b"frozen-test-map")
    monkeypatch.setattr(campaign, "_sc2_facts", lambda _map: ("Base1", map_path))
    environment = campaign.collect_environment(REPO)
    viewer = campaign.collect_viewer_reference(REPO, requested_speed="2")
    cli_module = _load_cli()
    registry = ChampionRegistry.bootstrap(
        original=sources["parent"],
        assessment_id=_uid(800),
        promoted_at="2026-10-12T00:00:00Z",
        behavior_fingerprint=_digest(800),
        environment_fingerprint=environment.fingerprint,
        viewer_fingerprint=viewer.fingerprint,
        controls=_controls(),
        evaluation_epoch_id=_uid(801),
    )
    registry_root = (tmp_path / "registry").resolve()
    registry_root.mkdir()
    registry_path = registry_root / "champions.json"
    registry_path.write_text(json.dumps(registry.to_dict()), encoding="utf-8")
    campaigns = (tmp_path / "campaigns").resolve()
    code = cli_module.main(
        [
            "prepare",
            "--candidate",
            sources["candidate"].directory,
            "--snapshot-root",
            str(snapshot_root),
            "--registry",
            str(registry_path),
            "--registry-root",
            str(registry_root),
            "--root",
            str(campaigns),
            "--development-seed",
            "7",
            "--dry-run",
        ]
    )
    output = json.loads(capsys.readouterr().out)
    directory = Path(output["campaign_dir"])
    assert code == 0
    assert output["status"] == "prepared" and output["total_cases"] > 0
    stored = read_campaign_manifest(
        directory,
        campaign_root=campaigns,
        trusted_snapshot_root=snapshot_root,
        repo_root=REPO,
    )
    assert stored.parent_fingerprint != stored.candidate_fingerprint
    before = {path.name: path.stat().st_mtime_ns for path in directory.iterdir()}
    assert (
        cli_module.main(
            [
                "report",
                "--campaign",
                str(directory),
                "--campaign-root",
                str(campaigns),
                "--snapshot-root",
                str(snapshot_root),
            ]
        )
        == 0
    )
    report_output = json.loads(capsys.readouterr().out)
    assert report_output["campaign_id"] == stored.campaign_id
    assert before == {path.name: path.stat().st_mtime_ns for path in directory.iterdir()}
    sys.modules.pop(cli_module.__name__, None)


def test_cli_rejects_seed_cherry_picking_and_separates_exit_classes(
    cli_module: ModuleType,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parser = cli_module.build_parser()
    with pytest.raises(SystemExit) as stopped:
        parser.parse_args(["prepare", "--promotion-seed", "7"])
    assert stopped.value.code == 2
    capsys.readouterr()
    monkeypatch.setattr(
        cli_module,
        "_prepare",
        lambda _args: (_ for _ in ()).throw(CampaignSchemaError("bad\ninput")),
    )
    arguments = [
        "prepare",
        "--candidate",
        str(REPO),
        "--snapshot-root",
        str(REPO),
        "--registry",
        str(SCRIPT),
        "--registry-root",
        str(REPO),
        "--root",
        str(REPO),
    ]
    assert cli_module.main(arguments) == 2
    assert "bad\\x0ainput" in capsys.readouterr().err
    monkeypatch.setattr(
        cli_module,
        "_prepare",
        lambda _args: (_ for _ in ()).throw(CampaignInfrastructureError("disk\nerror")),
    )
    assert cli_module.main(arguments) == 1
    assert "disk\\x0aerror" in capsys.readouterr().err


def test_bare_cli_is_usage_only(
    cli_module: ModuleType,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli_module.main([]) == 0
    assert "usage:" in capsys.readouterr().out
