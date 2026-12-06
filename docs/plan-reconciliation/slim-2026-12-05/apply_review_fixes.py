"""One-shot: apply the independent review's fixes (independent-review.md) to master.template.md.

Run once from the repository root:
    python docs/plan-reconciliation/slim-2026-12-05/apply_review_fixes.py
Every replacement must match exactly once-or-more or the script stops, so a second run fails loudly.
Kept as the record of what changed between draft 1 (a152b2d) and draft 2.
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


# --- sections 2 and 3 ---
rep("| P3 | The 12-game panel rollback (former ES.9) is replaced by a two-look panel gate plus a weekly confirmation. Nothing is promoted unconfirmed. |",
    "| P3 | The 12-game panel rollback (former ES.9) is replaced by a two-look panel gate plus a weekly confirmation. Nothing is promoted unconfirmed. The one exception is the champion challenge (ES.5), which repoints to an existing version. |")
rep("| C. Fix the core | Combat, placement, terrain and engage fixes, proven on scenarios, confirmed on the gate | CC.0–CC.5, ES.11 | SH.3, GT.2, ES.4 |",
    "| C. Fix the core | Combat, placement, terrain and engage fixes, proven on scenarios, confirmed on the gate | CC.0–CC.5, ES.11 | GT.1 and SH.3 (CC.5: GT.2, ES.4) |")
rep("| E. Evidence-driven loop | Loss diagnosis, and an evolve loop that uses the scenarios and the gate | DX.1, ES.10, ES.6, ES.7, ES.8, DX.2, EH.10, ES.12, ES.13 | Phase C |",
    "| E. Evidence-driven loop | Loss diagnosis, and an evolve loop that uses the scenarios and the gate | DX.1, ES.6, ES.7, ES.10, ES.8, DX.2, ES.12, ES.13 | Code steps: GT.2, SH.3. Runs (ES.12, ES.13): CC.5 |")
rep("| F. Tuner | Fitted numbers and per-race opening choice | TN.1–TN.4 | GT.2, CC.0 |",
    "| F. Tuner | Fitted numbers and per-race opening choice | TN.1–TN.4 | GT.1, CC.0 (TN.2: CC.5; TN.4: GT.2) |")
rep("| PPO | One measurement and a recorded disposition | PPO.0 | ES.4 |",
    "| PPO | One measurement and a recorded disposition | PPO.0 | ES.4 |\n| Docs | Project instructions and lane table match this plan | DOC.1 | none (do first) |")
rep("Phases A and B can run side by side. Phase C must not start before SH.3 and GT.2, because a fix needs a failing scenario to prove it and a gate to confirm it.",
    "Phases A and B can run side by side. CC.0–CC.4 need GT.1 (for `scripts/candidate.py`) and SH.3 (a fix needs a failing scenario to prove it); CC.5 needs GT.2. Phase E's code steps may be built while Phase C runs, but no evolve run happens before CC.5 (P2): ES.12 and ES.13 are the only steps that launch evolve, and both depend on CC.5.")

# --- ES.2 amendment ---
rep("The worker saves the replay of every game, wins included, because loss diagnosis (DX.1) compares losses with wins. Added Done-when: a test asserts the build, seed and settings fields in the row and that two schedule indexes differ in build; `--dry-run` prints build and seed per game.",
    "`bots.<v>.connection` binds `Computer` and `run_game` at import, so the shim patches `sc2.player.Computer` and `sc2.main.run_game` before that module is imported. The worker sets isolated `DATA_DIR`, `LOG_DIR` and `REPLAY_DIR` under `<run>/games/<schedule-index>/` (log and replay names have one-second resolution, so parallel games would otherwise overwrite each other) and reads the settings from that game's own log. Each schedule entry may carry per-game environment variables (used by TN.1). The worker saves the replay of every game, wins included, because loss diagnosis (DX.1) compares losses with wins. This step owns the row's shape: one `ScoreboardRow` dataclass and `ROW_SCHEMA_VERSION` in `src/orchestrator/scoreboard.py`; GT.1, DX.1, ES.10 and TN.1 extend that one definition and never redefine a field. Added Done-when: a test asserts the build, seed, seat and settings fields in the row and that two schedule indexes differ in build; a test with two concurrent stubbed games on one map asserts separate log and replay paths; a shim test asserts `ai_build` and `random_seed` reach the game for v0 and v13; `--dry-run` prints build and seed per game.")

# --- SH.1 ---
rep("It overrides `_maybe_resign` and can pin the strategic state through the existing command-override path.",
    "It overrides `_maybe_resign`, runs the bot in rules mode, and can pin the strategic state through `DecisionEngine.set_command_override`, which expires after its duration, so the worker re-arms it before expiry. It sets isolated `DATA_DIR`, `LOG_DIR` and `REPLAY_DIR` per run.")
rep("The game seed and `PYTHONHASHSEED=0` are set for every run.",
    "The game seed and `PYTHONHASHSEED=0` are set for every run. A scenario is a two-bot game, so each run starts two SC2 processes; `--concurrency 4` means eight.")
rep("(3) A spec with an unknown unit, map or predicate is rejected by `list --validate`.",
    "(3) A spec with an unknown unit or predicate is rejected by `list --validate`; map names are checked against the substrate the command runs on. (3a) A test asserts the version's `data/training.db` is untouched by a stubbed run.")

# --- SH.2 ---
rep("- **Files:** new `scenarios/tactical/*.json` (one spec per bug, three or more variants each), `tests/test_scenario.py`",
    "- **Files:** new `scenarios/tactical/*.json` (one spec per bug, three or more variants each), new `scenarios/tactical/suite.json` (per spec: file, the T step it covers, its variants), `tests/test_scenario.py`")
rep("- **Done when:** every spec passes `scripts/scenario.py list --validate`; each spec's pass rule has a fixture test with one passing and one failing order log; the suite file lists, per spec, the T step it covers and its variants. Real runs are SH.3.",
    "- **Done when:** a test in the default suite (no SC2, so it runs in CI) loads every spec under `scenarios/` and validates it against the schema; each spec's pass rule has a fixture test with one passing and one failing order log; `scenarios/tactical/suite.json` lists every spec with the T step it covers and its variants. Real runs are SH.3.")

# --- SH.3 ---
rep("  | Processes | `pgrep -a SC2` in WSL is empty afterwards |",
    "  | Worktree | The same v13 command run from a git worktree path, with `UV_PROJECT_ENVIRONMENT` pointing at a venv of its own, completes and leaves the shared venv's editable install pointing at the main checkout. Code steps in Phase C rely on this |\n  | Processes | `pgrep -a SC2` in WSL is empty afterwards |")

# --- GT.1 ---
rep("copies a version into a tracked candidate tree `bots/c_<slug>/` through `orchestrator.snapshot.snapshot_current(..., update_pointer=False)`. It never moves `bots/current/current.txt`. The tree has no `VERSION` file, so version discovery ignores it.",
    "copies a version into a tracked candidate tree `bots/c_<slug>/` through `orchestrator.snapshot.snapshot_current(name=\"c_<slug>\", source=<version>, update_pointer=False)`, then deletes the `VERSION` file that `snapshot_current` always writes, so `registry.list_versions()` never lists a candidate. It never moves `bots/current/current.txt`. The scoreboard worker launches a candidate by package path (`bots.c_<slug>`), not through `selfplay._validate_versions`, which requires a `VERSION` file. `candidate.py drop <slug>` removes a rejected candidate's tree after its record is filed. Candidate trees are in scope for `ruff` and `mypy src bots --strict` and must stay clean.")
rep("  - Every candidate row carries a fingerprint of the candidate tree's files (version-name tokens normalized). Games by the same fingerprint pool into `data/scoreboard/candidates/<fingerprint>/`, so a retest adds games to the same record instead of starting a new one.",
    "  - Every candidate row carries the candidate's digest. `candidate_digest(tree)` in `src/orchestrator/scoreboard.py` is its one owner: a hash over the tree's tracked `*.py` files and tracked `data/*.json` files, excluding `VERSION`, `manifest.json` and runtime data, with `bots.<name>` tokens normalized. GT.2 and ES.7 import it. (It is not the behavioural fingerprint of `src/orchestrator/fingerprint.py`.) Games by the same digest pool into `data/scoreboard/candidates/<digest>/games.jsonl`, so a retest of the same bytes adds games to the same record.")
rep("(2) A seeded simulation test reproduces the operating curve: a no-better candidate passes 0.22 ± 0.03, a 10-point-worse one at most 0.02, a 10-point-better one at least 0.72.",
    "(2) A simulation test (fixed seed, 20,000 trials per point) reproduces the operating curve: a no-better candidate passes 0.22 ± 0.03, a 10-point-worse one at most 0.02, a 10-point-better one at least 0.72.")
rep("(4) A CLI test with the worker replaced at its process boundary asserts both looks, the interleaved incumbent games, the verdict record, and that two byte-identical trees share one fingerprint while a one-byte change does not. (5) `candidate new` leaves the pointer file unchanged and the new tree imports under its own package name.",
    "(4) A CLI test with the worker replaced at its process boundary asserts both looks, the interleaved incumbent games, the verdict record, and that two byte-identical trees share one digest while a one-byte change does not. (5) `candidate new` leaves the pointer file unchanged, the new tree imports under its own package name, `registry.list_versions()` does not contain it, and `tests/test_jev_policy.py` stays green with a candidate tree present. (5a) Thresholds are computed in integer or `Fraction` arithmetic from the reference's win and game counts, with a test at a reference of 105 wins in 300.")

# --- GT.2 ---
rep("capped at 300 games; reaching the cap is a fail. When several candidates passed the gate in one week, at most four are combined into one tree, and that combined tree is the candidate that is confirmed.",
    "capped at 300 games; reaching the cap is a fail. `confirm` takes one tree. When several candidates passed the gate in one week, building the one combined tree is the producer's job: hand fixes accumulate in one candidate tree, and evolve's stack-apply (ES.7) writes its passers' scored bytes into one tree. The combined tree is the candidate that is confirmed.")
rep("It snapshots the tree to the next version name, checks that the new version's fingerprint equals the confirmed one, moves the pointer, and prints the commit command. The confirmation games start the new incumbent's reference.",
    "It snapshots the tree to the next version name, checks that the new version's digest equals the confirmed one, moves the pointer, removes the candidate tree (`git rm -r bots/c_<slug>`), retargets that candidate's tests to the new version, and prints the one commit command that covers all of it. The confirmation games start the new incumbent's reference.")
rep("(2) A seeded simulation: a no-better tree passes at most 0.06,",
    "(2) A simulation (fixed seed, 20,000 trials per point): a no-better tree passes at most 0.06,")
rep("(3) `promote` refuses, with a stable error code, when no `PASS` record matches the fingerprint or when the working tree has uncommitted changes under `bots/`. (4) A test asserts the promoted version's files equal the confirmed candidate's byte for byte after name normalization, and that the pointer is unchanged when any check fails.",
    "(3) `promote` refuses, with a stable error code, when no `PASS` record matches the digest or when the working tree has uncommitted changes under `bots/`. (4) A test asserts the promoted version's digest equals the confirmed candidate's, that the candidate tree is gone and its tests import the new version, and that the pointer is unchanged when any check fails.")

# --- Phase C intro ---
rep("Scenario runs use WSL SC2, a shared resource: claim it through Heads Up.",
    "CC.1–CC.4 are code steps that run live scenarios, which SH.3's worktree check must have shown to work. The command, from the PowerShell tool (not Git Bash), is `wsl -d Ubuntu-22.04 --cd \"<the step's worktree path>\" -- bash -lc \"UV_PROJECT_ENVIRONMENT=$HOME/venv-a4g-core uv run python scripts/scenario.py run --version c_core --spec <spec> --concurrency 4 --out data/scenarios/<step>\"`. Keep each invocation under ten minutes (run specs in chunks), run one scenario job at a time on the machine, and never point the command at the main checkout while working in a worktree.")

# --- CC.0 ---
rep("- **Files:** new tree `bots/c_core/` (from v13 by `scripts/candidate.py new core --from v13`), `bots/c_core/army_coherence.py`, `bots/c_core/bot.py`, new `bots/c_core/data/bot_settings.json`, a new test file for the settings loader",
    "- **Files:** new tree `bots/c_core/` (from v13 by `scripts/candidate.py new core --from v13`), `bots/c_core/army_coherence.py`, `bots/c_core/bot.py`, new `bots/c_core/data/bot_settings.json`, `.gitignore` (add `!/bots/*/data/bot_settings.json`; today `/bots/*/data/**` would ignore the file), `src/orchestrator/scoreboard.py` (the setting-name constants), new `tests/test_bot_settings.py`")
rep("the candidate reads its numbers from one settings file, named by an environment variable and defaulting to the tree's own `data/bot_settings.json`. The defaults are the midpoints of today's ranges. No value is drawn at random. The loaded values and their hash are written to the game log, where the scoreboard row picks them up (ES.2).",
    "the candidate reads its numbers from one settings file, named by the environment variable `A4G_BOT_SETTINGS` and defaulting to `Path(__file__).parent / \"data\" / \"bot_settings.json\"` (never `get_data_dir()` or `DATA_DIR`, which resolve to the pointer's tree or the run directory). The defaults are: each float at the midpoint of today's range, `max_defenses` at the middle integer of its range, `retreat_to_staging` false. No value is drawn at random. The loaded values and their hash are written to the game log under `bot_settings` and `bot_settings_sha256`, where the scoreboard row picks them up (ES.2). The variable name and the two log keys are constants in `src/orchestrator/scoreboard.py`; a bot tree does not import `orchestrator.scoreboard`, so a test asserts the tree's literals equal them.")
rep("a missing or malformed file fails at startup with a stable error; the frozen trees are unchanged (`git diff --stat -- bots/v0 … bots/v13` is empty).",
    "a missing or malformed file fails at startup with a stable error; a test asserts each default equals its stated value; `git ls-files bots/c_core/data/bot_settings.json` prints the path; the frozen trees are unchanged (`git diff --stat -- bots/v0 bots/v1 bots/v2 bots/v3 bots/v4 bots/v5 bots/v6 bots/v7 bots/v8 bots/v9 bots/v10 bots/v11 bots/v12 bots/v13` is empty).")

# --- CC.1 ---
rep("- **Files:** `bots/c_core/` micro and army modules (re-derive at build time), their tests, scenario specs only where SH.3 returned one for repair",
    "- **Files:** `bots/c_core/` micro and army modules (re-derive at build time), their tests, new `scenarios/tactical/focus-air.json` (Zealots and Stalkers with a Medivac as the focus target), other scenario specs only where SH.3 returned one for repair")
rep("- **Done when:** first, one debug game against Terran VeryHard logs Zealot orders while a Medivac is the focus target, and the record states whether the root cause is confirmed. Then: unit tests",
    "- **Done when:** first, the `focus-air` scenario is run on v13 and its order log shows whether Zealots are ordered onto the Medivac; the step's checkpoint records the answer. Then: unit tests")
rep("If the debug game shows Zealots fighting normally, the step records that and narrows to the bugs SH.3 reproduced.",
    "If `focus-air` shows Zealots fighting ground targets normally on v13, the step records that and narrows to the bugs SH.3 reproduced.")

# --- CC.3, CC.4, CC.5 ---
rep("the shipped reactive fix (`c5bd90d`) still passes its check; no new suite failure.",
    "the shipped reactive bleeding fix (`fc6f458`) still behaves: a copy of `tests/test_bot_bleeding.py` retargeted to `bots.c_core` passes; no new suite failure.")
rep("- **Done when:** the T.1 scenario passes; unit tests cover the override at the threshold boundary.",
    "- **Done when:** the T.1 scenario passes in at least two of three variants; unit tests cover the override at the threshold boundary; no new suite failure.")
rep("the record then names which fix is suspected and what the next scenario should cover.",
    "the record then names which fix is suspected and what the next scenario should cover. The step ends when the tree containing CC.1–CC.4 has been gated and either promoted or recorded as failed, or when the operator closes Phase C early.")

# --- ES.11 rewritten ---
i = s.index("{{STEP:ES.11|unhold}}")
j = s.index("**Phase E. Evidence-driven loop**")
s = s[:i] + """### Step ES.11: Review champion losses for causes the scenarios do not cover

- **Status:** PENDING
- **Problem:** The scenario suite covers the tactical bugs already known. Nobody has looked at how the champion actually loses on the scoreboard, so unknown causes stay unknown.
- **Type:** operator
- **Issue:** #377 (retargeted 2026-12-05: the T-step dispositions now come from SH.3)
- **Files:** none authored; summary in `docs/soak-test-runs/stage0-loss-review-<date>.md`
- **Produces:** at least 12 reviewed Stage 0 losses of the current champion (4 per race), each with its replay, game time, a failure class (execution, information, composition, strategy or infrastructure) and a one-line cause.
- **Done when:** the summary table lists every reviewed loss. Replays are watched in the Windows client. Each cause not already covered by a spec in `scenarios/tactical/suite.json` is listed as a scenario request for SH.2. Once ES.10 exists, the same findings are entered with `scripts/scoreboard.py flag`; until then the summary file is the record.
- **Depends on:** ES.4

""" + s[j:]

# --- DX.1 ---
rep("The replay parser is chosen at build time (`sc2reader` or `s2protocol`, both permissively licensed); a new dependency needs the reason recorded in the step's checkpoint.",
    "The step first checks whether the existing `bots/v13/replay_parser.py` approach and `mpyq` (already locked through burnysc2) are enough. Only if not is a parser added (`sc2reader` or `s2protocol`, both permissively licensed; either may not know SC2 build 98310), with the reason recorded in the step's checkpoint; `pyproject.toml` and `uv.lock` belong to the main lane.")
rep("- **Done when:** first, five real replays (from ES.1 on Linux 4.10 and ES.4 on Windows) are parsed and the record states which detectors each substrate supports.",
    "- **Done when:** first, real replays are parsed and the record states which detectors each substrate supports: five from ES.4 (Windows) and five from a 5-game WSL scoreboard run made for this check (self-play saves no replays, and ES.1 leaves only one).")
rep("never skipped silently.\n- **Depends on:** ES.4\n", "never skipped silently.\n- **Depends on:** ES.4, ES.1\n")

# --- ES.10 ---
rep("{{STEP:ES.10|unhold}}\n+ - **Amendment (2026-12-05):** The evidence block also carries the top ranked causes from DX.1's latest diagnosis and, per archived candidate (ES.7), its pooled games and verdict, so the proposer sees what was tried and how it scored. The `flag` record gains an optional scenario spec name. Depends on ES.3 and DX.1 (the former dependency on ES.9 is removed).",
    "{{STEP:ES.10|unhold}}\n+ - **Amendment (2026-12-05):** The evidence block also carries the top ranked causes from DX.1's latest diagnosis and, per candidate record (GT.1's store), its pooled games and verdict, so the proposer sees what was tried and how it scored. The `flag` record gains an optional scenario spec name.\n~ - **Depends on:** ES.3, ES.9 (RD2 order, 2026-11-16) => - **Depends on:** ES.3, DX.1, ES.7")

# --- ES.3 / ES.5 dead references ---
rep("{{STEP:ES.3}}", "{{STEP:ES.3}}\n~ in the Phase ES design (§17) => in §5")
rep("{{STEP:ES.5}}", "{{STEP:ES.5}}\n+ - **Amendment (2026-12-05):** This is the one path that moves the pointer outside GT.2: it repoints to an existing, already-frozen version. The `scripts/evolve.py` line anchor below has drifted; re-derive it.\n~ (operator rule, §16 answer 4) => (operator rule RP8, §2)")

# --- ES.6 ---
rep("{{STEP:ES.6|unhold}}",
    "{{STEP:ES.6|unhold}}\n+ - **Amendment (2026-12-05):** The line and test anchors in this step have drifted since EH landed; re-derive them. The live spot-check path named in the deprecation warning is the strength viewer (VW.1).\n~ naming the live spot-check path (VW.0) => naming the live spot-check path (VW.1)")

# --- ES.7 rewritten ---
i = s.index("{{STEP:ES.7|unhold}}")
j = s.index("### Step ES.8:")
s = s[:i] + """### Step ES.7: Keep the exact code evolve scored, and build candidates from it

- **Status:** PENDING
- **Problem:** Fitness scores a candidate tree that is deleted afterwards (`src/orchestrator/evolve.py:675-681`), and promotion re-authors each winner from its text (`_stack_apply_and_promote` in `scripts/evolve.py`), so what ships was never tested.
- **Type:** code
- **Issue:** #373 (retargeted 2026-12-05: persistent store, promotion only through GT.2)
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `src/orchestrator/evolve.py` (`run_fitness_eval` capture before cleanup), `scripts/evolve.py` (`_stack_apply_and_promote`, new `--promote-scored` flag, default off), `scripts/evolve_worker.py` (parallel path), `src/orchestrator/scoreboard.py` (the candidate store), `tests/test_evolve_cli.py`
- **Produces:** with `--promote-scored`, each scored candidate's changed files are saved, with version-name tokens normalized, under `data/scoreboard/candidates/<digest>/files/` before the scratch tree is deleted (`candidate_digest` from GT.1). Stack-apply writes those exact bytes, in rank order, into one untracked candidate tree `bots/cand_<id>/` instead of calling the dev sub-agent. A later winner whose files conflict with an earlier one is benched for the next generation, never re-authored. The candidate tree is then a candidate like any other: it is promoted only through GT.2. Without the flag, behaviour is unchanged.
- **Done when:** a test drives the real `run_loop` with the game runner and dev-apply replaced at their boundaries, and asserts: the candidate tree's files equal parent plus the scored edits byte for byte (after name normalization); the dev sub-agent is not invoked at stack time; a conflicting second winner is benched; `bots/current/current.txt` is unchanged; serial and `--concurrency 2` paths behave the same; the flag-off path still re-authors (pins the default). The pool-state JSON shape is unchanged.
- **Depends on:** ES.6, GT.2

""" + s[j:]

# --- ES.8, DX.2 ---
rep("Each candidate that survives the cheap checks (DX.2) is judged by the GT.1 two-look gate",
    "Each candidate that survives the existing static and null-diff screens (DX.2 adds more tiers later) is judged by the GT.1 two-look gate")
rep("a candidate that fails a tier never reaches the next; the tier results are written",
    "a proposal whose diff touches more than one function or settings block is dropped with a logged reason; a candidate that fails a tier never reaches the next; the tier results are written")

# --- EH.10 absorbed by ES.12 ---
rep("{{STEP:EH.10}}\n\n", "")
rep("- **Problem:** The headless launcher, scored-code capture, cascade, panel gate and evidence block have only been tested with stubs.",
    "- **Problem:** The headless launcher, scored-code capture, cascade, panel gate and evidence block have only been tested with stubs. The evolve hardening of November 2026 (run lock, run-state reconciliation, generations cap) has never had its operator check either; this step absorbs it (former EH.10, #315).")
rep("- **Issue:** #378\n- **Files:** none authored; record in `docs/soak-test-runs/es-armed-smoke-<date>.md`",
    "- **Issue:** #378 (also closes #315)\n- **Files:** none authored; record in `docs/soak-test-runs/es-armed-smoke-<date>.md`")
rep("  | Lock | A second launch while running is refused (EH.7) |\n  | Known-weak | A known-weak candidate injected with `scripts/evolve_inject_one.py` is rejected at look 1, with the counts logged (RD3) |\n- **Depends on:** ES.6, ES.7, ES.8, ES.10, DX.2, EH.10",
    "  | Lock | A second launch while running is refused (EH.7) |\n  | Run state | A stale `data/evolve_run_state.json` with no live process is reaped by the launch; it is not deleted by hand beforehand (EH.7) |\n  | Generations | A second, short launch with `-Generations 1` ends at its generation boundary with the generations stop reason (EH.6) |\n  | Commits | `git log --oneline -20` shows no `[evo-auto]` commit that moves the pointer |\n  | Known-weak | A deliberately broken candidate (`uv run python scripts/candidate.py new weak --from <champion>`, then a one-line edit that makes it resign at 60 game-seconds) judged with `uv run python scripts/scoreboard.py gate --candidate bots/c_weak --incumbent <champion> --stage 1` returns `REJECT-EARLY`, with its look-1 count logged; the tree is then removed with `candidate.py drop weak` (RD3). Never use `scripts/evolve_inject_one.py` for this: it bypasses fitness and promotes |\n- **Depends on:** ES.6, ES.7, ES.8, ES.10, DX.2, CC.5")

# --- ES.13 ---
rep("The record states the next stage or the next gap.\n- **Depends on:** ES.12, ES.4",
    "The record ends with one line naming either the next stage to attempt or the top-ranked cause from DX.1 to work on.\n- **Depends on:** ES.12, ES.4")

# --- TN.1 - TN.4 ---
rep("- **Flags:** --reviewers code --isolation worktree\n- **Files:** `scripts/scoreboard.py` (`screen` subcommand)",
    "- **Flags:** --reviewers deep --isolation worktree\n- **Files:** `scripts/scoreboard.py` (`screen` subcommand)")
rep("plays the candidate with a different settings file per game, drawn by Latin hypercube",
    "plays the candidate with a different settings file per game (passed through `A4G_BOT_SETTINGS` in the schedule entry's environment, ES.2), drawn by Latin hypercube")
rep("Otherwise the fitted settings file is judged by GT.1 and GT.2 like any candidate.",
    "Otherwise a candidate is made with `scripts/candidate.py new tune --from <champion>`, the fitted file replaces its `data/bot_settings.json`, and it is judged by GT.1 and GT.2 like any candidate.")
rep("If no opening leads the four-Gateway by 10 points in any race, the result is recorded and the step ends. Otherwise the per-race choice is judged by GT.1 and GT.2.",
    "With 50 games per cell the error on a difference is about 10 points, so this is a screen: if no opening leads the four-Gateway by 10 points in any race, the result is recorded and the step ends. Otherwise a candidate (`scripts/candidate.py new openings --from <champion>`) with the per-race choice in its settings file is judged by GT.1 and GT.2, which decide.")
rep("- **Problem:** Every game plays the same four-Gateway opening. The build-order machinery exists but no `build_orders.json` does, so there is nothing to choose between.",
    "- **Problem:** Every game plays the same four-Gateway opening: no `data/build_orders.json` exists, so `_load_build_order` in the runner always falls back to `default_4gate`. The files under `data/build_orders/` are labels for the PPO feature vector only and do not drive play.")
rep("- **Files:** the champion's candidate tree: its build-order data file and the selection call site (re-derive at build time), tests",
    "- **Files:** the champion's candidate tree: its runtime build-order file and the selection call site (re-derive at build time), new `scenarios/macro/opening.json` (own side only; pass rule: the build sequencer reaches its last step by a stated game time with no step blocked for more than 30 game-seconds), tests")
rep("- **Done when:** each opening runs to its last step in the SH.1 harness macro scenario without a stall; chooser tests cover the single-opening default, a seeded draw, and an update from a result row.",
    "- **Done when:** each opening passes `scenarios/macro/opening.json` on WSL (run as in Phase C's intro); chooser tests cover the single-opening default, a seeded draw, and an update from a result row; the PPO feature one-hot built from `data/build_orders/` is unchanged, asserted by a test.")

# --- VW.3 ---
rep("so the flagged moment can become an SH.2 spec. Depends on VW.1, ES.10 and SH.1; VW.2 is no longer required.",
    "so the flagged moment can become an SH.2 spec. Added Done-when: the saved state validates as a scenario spec (`scripts/scenario.py list --validate`). The operator's check of the Flag button is one extra row in VW.4's record when VW.4 runs after this step, or a dated addition to that record otherwise.\n~ - **Depends on:** VW.1, VW.2, ES.10 => - **Depends on:** VW.1, ES.10, SH.1")

# --- PPO.0 ---
rep("(90 games, 15 per race per mode, VeryHard), and a recorded disposition. It also records yes or no on Jev's legal-moves graph as a control surface (T4).",
    "(90 games, 15 per race per mode, VeryHard, on Windows: `scripts/scoreboard.py run --versions v13 --decision-mode hybrid --model-path <checkpoint>`, with the checkpoint named in the record), and a recorded disposition. It also records the operator's yes or no, with a one-line reason, on Jev's legal-moves graph as a control surface (T4).")

# --- DOC.1 ---
rep("## 5. Design: scoreboard, stages and gate",
    """**Docs**

### Step DOC.1: Bring the project instructions and lane table in line with this plan

- **Status:** PENDING
- **Problem:** `CLAUDE.md` still says "Next is ES.0", that ES.6–ES.13 are held, that evolve hardening is in progress and that the design is in "§17"; `.claude/rules/evolve.md` still says `EVO_AUTO` sweeps the whole index (fixed by EH.8); the lane table has no owner for the scenario, gate, candidate or tuner files, and it hands `src/orchestrator/scoreboard.py` to the evolve lane after ES.3 although five later steps edit it.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers code
- **Files:** `CLAUDE.md` ("Current state", "Commands"), `.claude/rules/evolve.md`, `docs/lanes/README.md`, `docs/wiki/index.md`
- **Produces:** a "Current state" section of about 15 lines that points at §1 of this plan; a commands block without the deprecated `evolve --viewer` line; a corrected pre-launch rule; lane rows that give every new path in this plan exactly one owner (`scenarios/`, `scripts/scenario*.py`, `src/orchestrator/scenario.py`, `scripts/candidate.py`, `bots/c_*/`, `src/orchestrator/diagnose.py`, `scripts/diagnose.py`, `scripts/tune.py`) and say which lane holds `scoreboard.py` and `gate_stats.py` through GT.1, GT.2, ES.10 and TN.1.
- **Done when:** `grep -n -i "Next is ES.0\\|EH.3-EH.10 remain\\|§17" CLAUDE.md` prints nothing; every path named in a `Files:` bullet of this plan matches exactly one lane row or is listed as main-lane; `uv run pytest tests/test_repo_hygiene.py` passes.
- **Depends on:** none

## 5. Design: scoreboard, stages and gate""")

# --- sections 5, 6, 8 ---
rep("**Stores** (all gitignored under `data/`): `data/scoreboard/` (runs, reference, candidates by fingerprint), `data/scenarios/`, `data/findings.jsonl`.",
    "**Stores** (all gitignored under `data/`): `data/scoreboard/` (runs, reference, candidates by digest), `data/scenarios/`, `data/findings.jsonl`.\n\n**Surfaces.** Scoreboard reports, gate verdicts, passers awaiting confirmation and scenario results are read from these files and the CLIs in this plan. The dashboard's evolve view is served from the frozen champion tree and is not extended here.")
rep("| Replaced | ES.9 | The two-look gate and confirmation replace it (P3) | None |",
    "| Replaced | ES.9, EH.10 | The two-look gate and confirmation replace ES.9 (P3); ES.12 absorbs EH.10's checks | None |\n| Rewritten here, old text on file | ES.7, ES.8, ES.11, ES.12, ES.13, PPO.0 | The master carries their current text under the same IDs and issues; `/repo-sync` must rewrite the bodies of #373, #374, #377, #378 and #379 and close #315 and #375 | — |")
rep("- **Deleting unused evolve code** (P5): revisit after Phase G.",
    "- **Deleting unused evolve code** (P5): revisit after Phase G.\n- **A dashboard surface** for scoreboard, gate and scenario results, with its reader in `src/`, not in a frozen tree.")
rep("| WSL environment drift since April | Runs fail | ES.1 | Yes, for ES.4 and SH.3 |",
    "| WSL environment drift since April | Runs fail | ES.1 | Yes, for SH.3, the reference runs and CC.5 |\n| A worktree's WSL run may repoint the shared venv's editable install | Other WSL runs silently use the wrong checkout | SH.3's worktree check; a venv per worktree | Yes, for CC.1–CC.4 |\n| Scenario maps may be missing on the WSL install | Specs fail to load there | SH.3; `list --validate` on the substrate | Yes, for SH.3 |")

# --- decision inventory ---
rep("| SD4 | D | Candidates are tracked trees `bots/c_<slug>/` with no `VERSION` file, created without moving the pointer | stands |",
    "| SD4 | D | Hand-made candidates are tracked trees `bots/c_<slug>/` whose `VERSION` file is deleted on creation; they are removed on promotion or rejection. Evolve's candidates stay untracked under `bots/cand_*` | stands |")
rep("| SD11 | D | The champion challenge rule (ES.5) is unchanged | stands |",
    "| SD11 | D | The champion challenge rule (ES.5) is unchanged; it is the one promotion path outside GT.2 | stands |")
rep("| SD15 | D | The gate panel runs at Stage 1 difficulty (VeryHard) on headless WSL until Stage 1 passes | stands |",
    "| SD15 | D | The gate panel runs at Stage 1 difficulty (VeryHard) on headless WSL until Stage 1 passes | stands |\n| SD16 | D | The evolve-hardening operator check (EH.10) is absorbed into the armed smoke (ES.12) | stands |\n| SD17 | D | CC.1–CC.4 are code steps that run live scenarios on WSL from their worktree, in chunks under ten minutes | stands |\n| SD18 | D | Gate, scoreboard and scenario results are read from files and CLIs; no dashboard work in this plan | stands |\n| SD19 | D | A first step (DOC.1) updates CLAUDE.md, the evolve rule and the lane table | stands |")

io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("template fixed; lines:", s.count("\n"))
