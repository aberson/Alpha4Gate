"""Prepare or inspect an immutable, offline Jev overnight campaign.

Preparation verifies a local append-only champion registry and frozen v2
candidate snapshot, fingerprints the host and Observer Rush viewer, seals the
matrix and seed history, and atomically publishes a manifest.  It never starts
SC2, launches a child process, or performs a network request.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))

from jev.campaign import (  # noqa: E402
    CampaignInfrastructureError,
    CampaignSchemaError,
    ExposedSeedInventory,
    SourceReference,
    build_manifest,
    collect_environment,
    collect_viewer_reference,
    manifest_summary,
    prepare_campaign,
    read_campaign_manifest,
    read_champion_registry,
    read_seed_inventory,
)
from jev.contracts import render_lines, render_text, safe_exception_text  # noqa: E402
from jev.runner import TerminalSafeArgumentParser, make_streams_encoding_safe  # noqa: E402


def build_parser() -> TerminalSafeArgumentParser:
    parser = TerminalSafeArgumentParser(description=__doc__)
    commands = parser.add_subparsers(
        dest="command",
        parser_class=TerminalSafeArgumentParser,
    )
    prepare = commands.add_parser("prepare", help="write a no-network immutable campaign manifest")
    prepare.add_argument(
        "--candidate",
        type=Path,
        required=True,
        help="frozen prepared-candidate v2 snapshot",
    )
    prepare.add_argument(
        "--snapshot-root",
        type=Path,
        required=True,
        help="absolute trusted root containing every registered snapshot",
    )
    prepare.add_argument(
        "--registry", type=Path, required=True, help="append-only champion registry"
    )
    prepare.add_argument(
        "--registry-root",
        type=Path,
        required=True,
        help="absolute trusted root containing the registry",
    )
    prepare.add_argument("--root", type=Path, required=True, help="absolute campaign storage root")
    prepare.add_argument("--repo-root", type=Path, default=_REPO_ROOT, help=argparse.SUPPRESS)
    prepare.add_argument("--speed", choices=("native", "1", "2", "4"), default="2")
    prepare.add_argument("--development-seed", type=int)
    prepare.add_argument(
        "--dry-run",
        action="store_true",
        help="explicit alias for prepare (preparation never dispatches)",
    )

    report = commands.add_parser("report", help="read and validate a prepared campaign")
    report.add_argument("--campaign", type=Path, required=True)
    report.add_argument("--campaign-root", type=Path, required=True)
    report.add_argument("--snapshot-root", type=Path, required=True)
    report.add_argument("--repo-root", type=Path, default=_REPO_ROOT, help=argparse.SUPPRESS)
    return parser


def _inventory(root: Path, lineage_id: str) -> ExposedSeedInventory:
    return read_seed_inventory(root, lineage_id)


def _emit(document: dict[str, object]) -> None:
    rendered = json.dumps(document, indent=2, sort_keys=True)
    sys.stdout.write(render_lines(rendered) + "\n")


def _prepare(args: argparse.Namespace) -> int:
    registry = read_champion_registry(
        args.registry,
        registry_root=args.registry_root,
        trusted_snapshot_root=args.snapshot_root,
    )
    parent = registry.entries[-1].source
    candidate = SourceReference.from_directory(
        args.candidate,
        trusted_root=args.snapshot_root,
    )
    manifest = build_manifest(
        parent=parent,
        candidate=candidate,
        champion_registry=registry,
        environment=collect_environment(args.repo_root),
        viewer=collect_viewer_reference(args.repo_root, requested_speed=args.speed),
        trusted_snapshot_root=args.snapshot_root,
        repo_root=args.repo_root,
        seed_inventory=_inventory(args.root, registry.lineage_id),
        development_seed=args.development_seed,
    )
    campaign_dir = prepare_campaign(
        args.root,
        manifest,
        trusted_snapshot_root=args.snapshot_root,
        repo_root=args.repo_root,
    )
    output: dict[str, object] = dict(manifest_summary(manifest))
    output.update(
        {
            "campaign_dir": str(campaign_dir),
            "manifest": str(campaign_dir / "manifest.json"),
        }
    )
    _emit(output)
    return 0


def _report(args: argparse.Namespace) -> int:
    manifest = read_campaign_manifest(
        args.campaign,
        campaign_root=args.campaign_root,
        trusted_snapshot_root=args.snapshot_root,
        repo_root=args.repo_root,
    )
    _emit(dict(manifest_summary(manifest)))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    make_streams_encoding_safe()
    parser = build_parser()
    arguments = list(argv) if argv is not None else None
    if arguments == [] or (arguments is None and len(sys.argv) == 1):
        parser.print_usage()
        return 0
    args = parser.parse_args(arguments)
    try:
        if args.command == "prepare":
            return _prepare(args)
        if args.command == "report":
            return _report(args)
    except CampaignSchemaError as exc:
        detail = render_text(safe_exception_text(exc))
        sys.stderr.write(f"jev campaign: invalid input: {detail}\n")
        return 2
    except (CampaignInfrastructureError, OSError) as exc:
        detail = render_text(safe_exception_text(exc))
        sys.stderr.write(f"jev campaign: infrastructure failure: {detail}\n")
        return 1
    parser.print_usage()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
