"""One-shot: apply the round-2 review fixes (independent-review-round2.md) to master.template.md.

Run once from the repository root:
    python docs/plan-reconciliation/slim-2026-12-05/apply_review_fixes_round2.py
"""
from __future__ import annotations

import io
from pathlib import Path

P = Path(__file__).resolve().parent / "master.template.md"
s = io.open(P, encoding="utf-8", newline="").read().replace("\r\n", "\n")


def rep(old: str, new: str) -> None:
    global s
    if old not in s:
        raise SystemExit("NOT FOUND: " + old[:80])
    s = s.replace(old, new, 1)


# NB1: digest reads files on disk, never tracked status
rep("a hash over the tree's tracked `*.py` files and tracked `data/*.json` files, excluding `VERSION`, `manifest.json` and runtime data, with `bots.<name>` tokens normalized.",
    "a hash over the files on disk under the tree that match `*.py` or `data/*.json`, excluding `VERSION`, `manifest.json` and runtime data (`training.db`, checkpoints, logs; the config files `bot_settings.json`, `hyperparams.json` and `reward_rules.json` count), with `bots.<name>` tokens normalized. Git's tracked status is never consulted, so an uncommitted tree has a real digest.")
rep("that the candidate tree is gone and its tests import the new version, and that the pointer is unchanged when any check fails.",
    "that the candidate tree is gone and its tests import the new version, and that the pointer is unchanged when any check fails. The digest check works before the promote commit exists, and a test asserts two different uncommitted trees get different digests.")

# NN2: a known-weak fixture, so no operator hand-edits code
rep("`candidate.py drop <slug>` removes a rejected candidate's tree after its record is filed.",
    "`candidate.py new weak --from <version> --fixture resign-at=60` makes a deliberately broken candidate that resigns at 60 game-seconds, for calibrating the gate (ES.12). `candidate.py drop <slug>` removes a rejected candidate's tree after its record is filed.")
rep("(5a) Thresholds are computed in integer or `Fraction` arithmetic",
    "(5b) A test asserts the `resign-at` fixture tree differs from its source only in the resign rule. (5a) Thresholds are computed in integer or `Fraction` arithmetic")

# S9: one scenario job at a time is enforced, not just stated
rep("A scenario is a two-bot game, so each run starts two SC2 processes; `--concurrency 4` means eight.",
    "A scenario is a two-bot game, so each run starts two SC2 processes; `--concurrency 4` means eight. `scenario.py run` takes a machine-wide lock file and refuses, with a stable error code, to start while another scenario job holds it.")
rep("(3a) A test asserts the version's `data/training.db` is untouched by a stubbed run.",
    "(3a) A test asserts the version's `data/training.db` is untouched by a stubbed run. (3b) A test asserts a second `run` is refused while the lock is held and that a stale lock from a dead process is reclaimed.")

# S10: runtime expectation
rep("  | Runtime | Median seconds per run recorded. Expected 10–30 s |",
    "  | Runtime | Median seconds per run recorded, including the two client launches. The 10–30 s figure is an estimate of play time only; the measured value replaces it in this plan |")

# NS3: bash must expand $HOME, so single quotes
rep("-- bash -lc \"UV_PROJECT_ENVIRONMENT=$HOME/venv-a4g-core uv run python scripts/scenario.py run --version c_core --spec <spec> --concurrency 4 --out data/scenarios/<step>\"`.",
    "-- bash -lc 'UV_PROJECT_ENVIRONMENT=$HOME/venv-a4g-core uv run python scripts/scenario.py run --version c_core --spec <spec> --concurrency 4 --out data/scenarios/<step>'` (single quotes, so bash and not PowerShell expands `$HOME`; a venv on `/mnt/c` crashes `uv sync`).")
rep("run one scenario job at a time on the machine, and never point the command",
    "rely on the scenario lock for one job at a time on the machine, and never point the command")

# NS1: c_core lives until CC.5 ends; only the full tree is confirmed
rep("- **Produces:** gate verdicts for `bots/c_core` after CC.1 and again after each later CC step lands, one weekly confirmation, and either a promoted version or a recorded failure.",
    "- **Produces:** gate verdicts for `bots/c_core` after CC.1 and again after each later CC step lands, one confirmation, and either a promoted version or a recorded failure. Verdicts on intermediate trees are recorded only: only the tree containing CC.1–CC.4 goes to `confirm` and `promote`, and `c_core` is not dropped before this step ends. If the step ends in a recorded failure, `scripts/candidate.py new tune --from c_core` is run before `c_core` is dropped, so Phase F keeps a tree with the settings loader.")
rep("- **Produces:** `scoreboard.py screen --candidate <tree> --games 600 --difficulty 7` plays the candidate",
    "- **Produces:** the screened tree must contain CC.0's settings loader: the promoted champion if CC.5 promoted, otherwise the `c_tune` tree CC.5 left behind (v13 ignores the settings variable). `scoreboard.py screen --candidate <tree> --games 600 --difficulty 7` plays the candidate")
rep("Otherwise a candidate is made with `scripts/candidate.py new tune --from <champion>`, the fitted file replaces",
    "Otherwise a candidate is made with `scripts/candidate.py new tune --from <the screened tree>` (or `c_tune` itself is used), the fitted file replaces")

# NS2: evolve's combined candidate is a tracked c_evo tree, not a cand_* scratch tree
rep("Stack-apply writes those exact bytes, in rank order, into one untracked candidate tree `bots/cand_<id>/` instead of calling the dev sub-agent.",
    "Stack-apply writes those exact bytes, in rank order, into one candidate tree made with `scripts/candidate.py new evo-<run-id> --from <parent>` (tracked `bots/c_evo-<run-id>/`, `VERSION` removed) instead of calling the dev sub-agent. It is never a `cand_*` scratch tree: evolve deletes every `bots/cand_*` at start-up when `--concurrency` is above 1, so a passer waiting for the weekly confirmation would be wiped.")
rep("| SD4 | D | Hand-made candidates are tracked trees `bots/c_<slug>/` whose `VERSION` file is deleted on creation; they are removed on promotion or rejection. Evolve's candidates stay untracked under `bots/cand_*` | stands |",
    "| SD4 | D | Every candidate that reaches the gate is a tracked tree `bots/c_<slug>/` whose `VERSION` file is deleted on creation, removed on promotion or rejection. Evolve's per-proposal scratch trees stay under `bots/cand_*`; its combined candidate is `bots/c_evo-<run-id>/` | stands |")

# NS4: the second launch names its flags
rep("  | Generations | A second, short launch with `-Generations 1` ends at its generation boundary with the generations stop reason (EH.6) |",
    "  | Generations | A second, short launch with `-Generations 1 -EvolveArgs \"<the same flags>\"` ends at its generation boundary with the generations stop reason (EH.6). Never launch without the flags: the default mirror gate promotes |")
rep("A deliberately broken candidate (`uv run python scripts/candidate.py new weak --from <champion>`, then a one-line edit that makes it resign at 60 game-seconds) judged with",
    "A deliberately broken candidate (`uv run python scripts/candidate.py new weak --from <champion> --fixture resign-at=60`) judged with")

# NS5: TN.3's macro pass rule reads the unit log
rep("new `scenarios/macro/opening.json` (own side only; pass rule: the build sequencer reaches its last step by a stated game time with no step blocked for more than 30 game-seconds), tests",
    "new `scenarios/macro/opening.json` (the opponent is the idle controller with one unit; pass rule, read from the unit log: every structure and unit the opening's last step requires exists by a stated game time), tests")

# NS6 and NN1: DX.1's replays and parser
rep("The step first checks whether the existing `bots/v13/replay_parser.py` approach and `mpyq` (already locked through burnysc2) are enough. Only if not is a parser added (`sc2reader` or `s2protocol`, both permissively licensed; either may not know SC2 build 98310), with the reason recorded in the step's checkpoint; `pyproject.toml` and `uv.lock` belong to the main lane.",
    "`mpyq` (locked through burnysc2) unpacks a replay but does not decode its events, and `bots/v13/replay_parser.py` reads game logs only, so an event decoder is added: `s2protocol` or `sc2reader` (both permissively licensed; either may not know SC2 build 98310), with the choice and reason recorded in the step's checkpoint. `pyproject.toml` and `uv.lock` belong to the main lane.")
rep("five from ES.4 (Windows) and five from a 5-game WSL scoreboard run made for this check (self-play saves no replays, and ES.1 leaves only one).",
    "five from ES.4 (Windows) and five from the incumbent reference run on WSL that CC.5 makes (the scoreboard worker saves every game's replay; self-play saves none, and ES.1 leaves only one). This step plays no games itself.")
rep("never skipped silently.\n- **Depends on:** ES.4, ES.1\n", "never skipped silently.\n- **Depends on:** ES.4, CC.5\n")

# NN3: PPO.0 shows both runs
rep("on Windows: `scripts/scoreboard.py run --versions v13 --decision-mode hybrid --model-path <checkpoint>`, with the checkpoint named in the record)",
    "on Windows, as two runs: `uv run python scripts/scoreboard.py run --versions v13 --decision-mode rules --difficulty 7 --races zerg,terran,protoss --games-per-race 15 --out data/scoreboard/ppo-p1-rules` and the same with `--decision-mode hybrid --model-path <checkpoint> --out data/scoreboard/ppo-p1-hybrid`, with the checkpoint named in the record)")

# M1: DOC.1's check also covers the old section-8 references
rep("`grep -n -i \"Next is ES.0\\|EH.3-EH.10 remain\\|§17\" CLAUDE.md` prints nothing;",
    "`grep -n -i \"Next is ES.0\\|EH.3-EH.10 remain\\|§17\\|master plan §8\\|master plan §16\" CLAUDE.md` prints nothing;")

io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("round-2 fixes applied; lines:", s.count("\n"))
