"""Verifier-bound campaign evaluation and cross-window promotion tests."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Literal, cast

import pytest

from jev import benchmark, campaign_evaluation, runner
from jev.benchmark import ScoredRun
from jev.campaign import CampaignCase, CampaignManifest, CampaignSchemaError, SourceReference
from jev.campaign_evaluation import (
    AssessmentSnapshot,
    CampaignResultArtifact,
    CriticalTestArtifact,
    EvaluationWindowArtifact,
    campaign_run_expectation,
    evaluate_promotion,
    evaluate_screen,
    verify_assessment,
    write_evidence_artifact,
)
from jev.policy import load_policy_bundle
from jev.runner import EXIT_FAILURE, EXIT_OK, EXIT_TIMEOUT, run_match
from test_jev_benchmark import _GameLauncher, _hosted_service
from test_jev_campaign import REPO, _copy_runtime_source, _digest, _ids, _manifest, _uid

CaseResult = Literal["win", "loss", "draw", "timeout", "error"]


@pytest.fixture(scope="session")
def frozen_sources(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Mapping[str, SourceReference]]:
    work = tmp_path_factory.mktemp("campaign-evaluation-sources")
    snapshots = work / "snapshots"
    roots = [REPO]
    roots.extend(_copy_runtime_source(work / f"source-{index}", index) for index in range(1, 4))
    references: dict[str, SourceReference] = {}
    for name, root in zip(("original", "distinct", "parent", "candidate"), roots, strict=True):
        captured = benchmark.capture_source(root, "v2", snapshots)
        assert captured.directory is not None
        references[name] = SourceReference.from_directory(
            captured.directory,
            trusted_root=snapshots,
        )
    return snapshots, references


def _window(
    manifest: CampaignManifest,
    root: Path,
    *,
    number: int,
    opened_at: str = "2026-10-13T00:00:00Z",
    closed_at: str = "2026-10-13T06:00:00Z",
) -> str:
    window_id = _uid(number)
    write_evidence_artifact(
        root,
        EvaluationWindowArtifact.create(
            manifest,
            window_id=window_id,
            opened_at=opened_at,
            closed_at=closed_at,
        ),
    )
    return window_id


def _roots(tmp_path: Path, manifest: CampaignManifest) -> tuple[Path, Path]:
    evidence_root = tmp_path / manifest.campaign_id
    run_root = tmp_path / "runs"
    run_root.mkdir()
    return evidence_root, run_root


def _mock_scorer(
    monkeypatch: pytest.MonkeyPatch,
    results: Mapping[str, CaseResult],
) -> None:
    def score(
        run_root: Path,
        run_id: str | None,
        expectation: object,
        child: object = None,
    ) -> ScoredRun:
        assert run_root.is_absolute()
        assert expectation is not None and child is None and run_id is not None
        result = results[run_id]
        return ScoredRun(
            status="complete",
            result=result,
            reported_result=result,
            reason=None,
            findings=(),
            run_id=run_id,
            evidence="diagnostics",
            metrics={},
            verified_calls=1,
        )

    monkeypatch.setattr(campaign_evaluation, "score_run", score)


def _result_exit(result: CaseResult) -> int:
    if result == "timeout":
        return EXIT_TIMEOUT
    if result == "error":
        return EXIT_FAILURE
    return EXIT_OK


def _publish_result(
    manifest: CampaignManifest,
    evidence_root: Path,
    run_root: Path,
    results: dict[str, CaseResult],
    case: CampaignCase,
    result: CaseResult,
    *,
    window_id: str,
    ids: Callable[[], str],
    run_id: str | None = None,
) -> CampaignResultArtifact:
    actual_run_id = run_id or ids()
    (run_root / actual_run_id).mkdir(exist_ok=True)
    results[actual_run_id] = result
    artifact = CampaignResultArtifact.create(
        manifest,
        case,
        attempt_id=ids(),
        window_id=window_id,
        run_id=actual_run_id,
        attached_run_id=actual_run_id,
        host_exit_code=EXIT_OK,
        child_exit_code=_result_exit(result),
        completed_at="2026-10-13T01:00:00Z",
    )
    write_evidence_artifact(evidence_root, artifact)
    return artifact


def _publish_controls(
    manifest: CampaignManifest,
    evidence_root: Path,
    run_root: Path,
    results: dict[str, CaseResult],
    *,
    window_id: str,
    ids: Callable[[], str],
) -> None:
    expected = {item.case_id: item.expected_result for item in manifest.control_expectations}
    for case in (item for item in manifest.cases if item.role == "control"):
        _publish_result(
            manifest,
            evidence_root,
            run_root,
            results,
            case,
            cast(CaseResult, expected[case.case_id]),
            window_id=window_id,
            ids=ids,
        )


def _publish_critical(
    manifest: CampaignManifest,
    evidence_root: Path,
    *,
    window_id: str,
    ids: Callable[[], str],
    failed_test: str | None = None,
) -> None:
    for source in (manifest.parent_fingerprint, manifest.candidate_fingerprint):
        for test_id in manifest.critical_suite:
            write_evidence_artifact(
                evidence_root,
                CriticalTestArtifact.create(
                    manifest,
                    test_run_id=ids(),
                    window_id=window_id,
                    source_fingerprint=source,
                    test_id=test_id,
                    exit_code=1 if test_id == failed_test else 0,
                    output_sha256=_digest(801),
                    completed_at="2026-10-13T01:00:00Z",
                ),
            )


def _complete_snapshot(
    manifest: CampaignManifest,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outcome: Callable[[CampaignCase, int], CaseResult],
    *,
    split_windows: bool = False,
    failed_test: str | None = None,
) -> AssessmentSnapshot:
    evidence_root, run_root = _roots(tmp_path, manifest)
    first = _window(manifest, evidence_root, number=90_001)
    second = _window(manifest, evidence_root, number=90_002) if split_windows else first
    ids = _ids(100_000)
    results: dict[str, CaseResult] = {}
    _publish_controls(manifest, evidence_root, run_root, results, window_id=first, ids=ids)
    if split_windows:
        _publish_controls(manifest, evidence_root, run_root, results, window_id=second, ids=ids)
    _publish_critical(
        manifest,
        evidence_root,
        window_id=first,
        ids=ids,
        failed_test=failed_test,
    )
    ordinary = [case for case in manifest.cases if case.role != "control"]
    midpoint = len([case for case in ordinary if case.role == "promotion"]) // 2
    promotion_index = 0
    source_index: dict[tuple[str, str, str, int], int] = {}
    for case in ordinary:
        key = (case.role, case.source_fingerprint, case.race, case.difficulty)
        index = source_index.get(key, 0)
        source_index[key] = index + 1
        window_id = first
        if split_windows and case.role == "promotion":
            window_id = first if promotion_index < midpoint else second
            promotion_index += 1
        _publish_result(
            manifest,
            evidence_root,
            run_root,
            results,
            case,
            outcome(case, index),
            window_id=window_id,
            ids=ids,
        )
    _mock_scorer(monkeypatch, results)
    return verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)


def test_evaluation_rejects_a_caller_forged_snapshot(
    tmp_path: Path,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    evidence_root, run_root = _roots(tmp_path, manifest)
    _window(manifest, evidence_root, number=90_003)
    issued = verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)
    forged = replace(issued, _seal=object())

    with pytest.raises(CampaignSchemaError, match="verifier-issued"):
        evaluate_screen(manifest, forged)
    with pytest.raises(CampaignSchemaError, match="verifier-issued"):
        evaluate_promotion(manifest, forged)


def test_promotion_requires_the_same_assessment_to_advance_screen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)

    def losing_screen(case: CampaignCase, index: int) -> CaseResult:
        del index
        if case.role == "screen":
            return "loss" if case.source_fingerprint == manifest.candidate_fingerprint else "win"
        return "win"

    snapshot = _complete_snapshot(manifest, tmp_path, monkeypatch, losing_screen)

    assert evaluate_screen(manifest, snapshot).verdict == "rejected"
    promotion = evaluate_promotion(manifest, snapshot)
    assert promotion.verdict == "regressed"
    assert promotion.reasons == ("candidate did not advance the required screen",)


def test_promotion_combines_two_controlled_nightly_windows_and_weights_anchors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    weights = {item.fingerprint: item.weight_millionths for item in manifest.champion_weights}
    distinct = next(
        fingerprint
        for fingerprint, weight in weights.items()
        if weight == 250_000 and fingerprint != manifest.original_anchor_fingerprint
    )

    def differentiated(case: CampaignCase, index: int) -> CaseResult:
        if case.role == "screen":
            return "win"
        if case.source_fingerprint == manifest.candidate_fingerprint:
            return "win"
        if case.source_fingerprint == manifest.parent_fingerprint:
            return "win" if index == 0 else "loss"
        if case.source_fingerprint == manifest.original_anchor_fingerprint:
            return "loss"
        assert case.source_fingerprint == distinct
        return "win" if index < 2 else "loss"

    snapshot = _complete_snapshot(
        manifest,
        tmp_path,
        monkeypatch,
        differentiated,
        split_windows=True,
    )

    assert len(snapshot.windows) == 2
    assert snapshot.invalid_window_ids == ()
    assert evaluate_screen(manifest, snapshot).verdict == "advanced"
    promotion = evaluate_promotion(manifest, snapshot)
    assert promotion.verdict == "promoted"
    assert promotion.candidate_score == Fraction(1, 1)
    assert promotion.parent_score == Fraction(1, 3)
    assert promotion.historical_reference_score == Fraction(1, 3)
    assert {item.historical_reference_rate for item in promotion.strata} == {Fraction(1, 3)}


def test_a_window_without_its_three_controls_is_non_comparable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    evidence_root, run_root = _roots(tmp_path, manifest)
    first = _window(manifest, evidence_root, number=90_004)
    second = _window(manifest, evidence_root, number=90_005)
    ids = _ids(200_000)
    results: dict[str, CaseResult] = {}
    _publish_controls(manifest, evidence_root, run_root, results, window_id=first, ids=ids)
    _publish_critical(manifest, evidence_root, window_id=first, ids=ids)
    screen = [case for case in manifest.cases if case.role == "screen"]
    promotion = [case for case in manifest.cases if case.role == "promotion"]
    for case in (*screen, *promotion[:1]):
        _publish_result(
            manifest,
            evidence_root,
            run_root,
            results,
            case,
            "win",
            window_id=first,
            ids=ids,
        )
    _publish_result(
        manifest,
        evidence_root,
        run_root,
        results,
        promotion[1],
        "win",
        window_id=second,
        ids=ids,
    )
    _mock_scorer(monkeypatch, results)

    snapshot = verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)

    assert snapshot.invalid_window_ids == (second,)
    evaluated = evaluate_promotion(manifest, snapshot)
    assert evaluated.verdict == "incomplete"
    assert promotion[1].case_id in evaluated.invalid_case_ids


def test_verifier_rejects_replayed_run_archive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    evidence_root, run_root = _roots(tmp_path, manifest)
    window_id = _window(manifest, evidence_root, number=90_006)
    ids = _ids(300_000)
    results: dict[str, CaseResult] = {}
    cases = [case for case in manifest.cases if case.role == "screen"]
    replayed = ids()
    for case in cases[:2]:
        _publish_result(
            manifest,
            evidence_root,
            run_root,
            results,
            case,
            "win",
            window_id=window_id,
            ids=ids,
            run_id=replayed,
        )
    _mock_scorer(monkeypatch, results)

    with pytest.raises(CampaignSchemaError, match="replayed"):
        verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)


def test_verifier_rejects_wrong_exact_case_binding(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    evidence_root, run_root = _roots(tmp_path, manifest)
    window_id = _window(manifest, evidence_root, number=90_007)
    ids = _ids(400_000)
    results: dict[str, CaseResult] = {}
    cases = [case for case in manifest.cases if case.role == "screen"]
    valid = _publish_result(
        manifest,
        evidence_root,
        run_root,
        results,
        cases[0],
        "win",
        window_id=window_id,
        ids=ids,
    )
    artifacts = evidence_root / "artifacts"
    for path in artifacts.glob("*.json"):
        if '"kind":"campaign_result"' in path.read_text(encoding="utf-8"):
            path.unlink()
    write_evidence_artifact(
        evidence_root,
        replace(valid, case_configuration_hash=cases[1].configuration_hash),
    )
    _mock_scorer(monkeypatch, results)

    with pytest.raises(CampaignSchemaError, match="exact case/source"):
        verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)


def test_critical_results_from_an_uncontrolled_window_do_not_satisfy_the_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    evidence_root, run_root = _roots(tmp_path, manifest)
    controlled = _window(manifest, evidence_root, number=90_010)
    uncontrolled = _window(manifest, evidence_root, number=90_011)
    ids = _ids(450_000)
    results: dict[str, CaseResult] = {}
    _publish_controls(manifest, evidence_root, run_root, results, window_id=controlled, ids=ids)
    for case in (item for item in manifest.cases if item.role == "screen"):
        _publish_result(
            manifest,
            evidence_root,
            run_root,
            results,
            case,
            "win",
            window_id=controlled,
            ids=ids,
        )
    _publish_critical(manifest, evidence_root, window_id=uncontrolled, ids=ids)
    _mock_scorer(monkeypatch, results)

    snapshot = verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)

    assert snapshot.invalid_window_ids == (uncontrolled,)
    assert evaluate_screen(manifest, snapshot).verdict == "incomplete"


def test_critical_suite_is_bound_to_each_exact_source_and_test(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    failed_test = manifest.critical_suite[0]

    def winning(case: CampaignCase, index: int) -> CaseResult:
        del case, index
        return "win"

    snapshot = _complete_snapshot(
        manifest,
        tmp_path,
        monkeypatch,
        winning,
        failed_test=failed_test,
    )

    assert evaluate_screen(manifest, snapshot).verdict == "rejected"
    assert evaluate_promotion(manifest, snapshot).verdict == "regressed"


def test_race_floor_cannot_be_masked_by_weighted_gain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)

    def race_regression(case: CampaignCase, index: int) -> CaseResult:
        del index
        if case.role == "screen":
            return "win"
        if case.race == "Terran":
            return "loss" if case.source_fingerprint == manifest.candidate_fingerprint else "win"
        return "win" if case.source_fingerprint == manifest.candidate_fingerprint else "loss"

    snapshot = _complete_snapshot(manifest, tmp_path, monkeypatch, race_regression)
    promotion = evaluate_promotion(manifest, snapshot)

    assert promotion.candidate_minus_reference is not None
    assert promotion.candidate_minus_reference > 0
    assert promotion.verdict == "regressed"
    assert promotion.regressed_races == ("Terran",)


def test_verified_ledger_is_append_only_and_rejects_orphaned_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    evidence_root, run_root = _roots(tmp_path, manifest)
    window_id = _window(manifest, evidence_root, number=90_008)
    ids = _ids(500_000)
    results: dict[str, CaseResult] = {}
    case = next(item for item in manifest.cases if item.role == "screen")
    artifact = _publish_result(
        manifest,
        evidence_root,
        run_root,
        results,
        case,
        "win",
        window_id=window_id,
        ids=ids,
    )
    _mock_scorer(monkeypatch, results)
    verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)
    result_paths = [
        path
        for path in (evidence_root / "artifacts").glob("*.json")
        if '"kind":"campaign_result"' in path.read_text(encoding="utf-8")
    ]
    assert len(result_paths) == 1 and artifact.run_id in results
    result_paths[0].unlink()

    with pytest.raises(CampaignSchemaError, match="orphan"):
        verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)


def test_real_production_archive_is_scored_without_mocking_score_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen_sources: tuple[Path, Mapping[str, SourceReference]],
) -> None:
    manifest = _manifest(frozen_sources)
    evidence_root, run_root = _roots(tmp_path, manifest)
    window_id = _window(manifest, evidence_root, number=90_009)
    case = next(item for item in manifest.cases if item.role == "screen")
    source = manifest.source(case.source_fingerprint)
    source_root = Path(source.directory)
    expectation = campaign_run_expectation(manifest, case.case_id)
    bundle = load_policy_bundle(
        source_root / "bots" / "jev" / "v2",
        expected_entrypoint="bots.jev.v2",
    )
    monkeypatch.setattr(runner, "repository_root", lambda: source_root)
    with _hosted_service():
        outcome = run_match(
            expectation.options,
            bundle,
            run_root=run_root,
            launcher=_GameLauncher(hosted=True),
        )
    artifact = CampaignResultArtifact.create(
        manifest,
        case,
        attempt_id=_uid(600_001),
        window_id=window_id,
        run_id=outcome.run_id,
        attached_run_id=outcome.run_id,
        host_exit_code=EXIT_OK,
        child_exit_code=outcome.exit_code,
        completed_at="2026-10-13T01:00:00Z",
    )
    write_evidence_artifact(evidence_root, artifact)

    scored = campaign_evaluation.score_run(run_root, outcome.run_id, expectation)
    assert scored.status == "complete", scored.to_dict()
    assert scored.verified_calls is not None and scored.verified_calls > 0, scored.to_dict()

    snapshot = verify_assessment(manifest, evidence_root=evidence_root, run_root=run_root)
    screened = evaluate_screen(manifest, snapshot)

    assert any(item.run_id == outcome.run_id for item in snapshot.outcomes)
    assert screened.verdict == "incomplete"
