# Alpha4Gate master plan

Status: restructured 2026-12-05 after the self-improvement review (§2, decisions P1–P5). This is the single project execution inventory. The goal is unchanged from the 2026-11-11 reset: measurable playing strength. The engine changes: targeted fixes proven on fast scenarios, one built-in-AI gate for every kind of candidate, and a loop that works from loss evidence. Completed code is not operator acceptance. This restructure ran no games, issue changes or implementation.

Proposal: docs/plan-redline/alpha4gate-proposal.html

## 1. Goal and current state

**Goal.** A Protoss SC2 bot that measurably gets stronger. A promoted version must beat the current champion on a fixed external scoreboard: Blizzard's built-in AI, all three races, in stages (§5).

**State on 2026-12-05.**

- The champion is v13 (`bots/current/current.txt`). The last promotion was 2026-05-07. `master` is the mainline.
- No scoreboard exists yet. v0 and v13 both win about 40% against VeryHard; the samples cannot separate them.
- The evolve loop has not shown a gain. Across 238 scored proposals, candidates won 660 and lost 709 against their parents (48.2%), and 45% passed the fitness gate, which is what no-effect proposals would score. About 15 of 25 promoted titles came from the ten ideas in `data/evolve_favorites.json`, retried until one passed. Source: [pipeline and plan audit](../investigations/self-improve-2026-12-05/06-pipeline-and-plan-audit.md).
- v13 draws ten attack, retreat and defence numbers at random every game (`bots/v13/bot.py:251` builds `ArmyCoherenceManager()` with no seed), so every scored game has been a slightly different bot.
- No runner sets the built-in AI's build or the game seed. burnysc2 accepts both (`Computer(race, difficulty, ai_build)`, `random_seed`).
- The bot's game logs hold no enemy data, positions, losses or result, and self-play saves no replays.
- Known tactical bugs (T.1–T.12) are unfixed. v13 sends every unit at one map-wide target without checking that the unit can hit it.
- Evolve hardening (EH.3, EH.6–EH.9) and the self-play compatibility launcher (ES.14) shipped in November 2026. SC2 build 98310 runs every version through `orchestrator.sc2_compat`.

Read [CLAUDE.md](../../CLAUDE.md) and the project rules before implementation. The review behind this restructure: [self-improvement review](../investigations/self-improve-2026-12-05/self-improvement-review.html).

## 2. Decisions in force

Operator decisions of 2026-12-05 (source: the review's decision table):

| ID | Decision |
|---|---|
| P1 | The "PPO first" hold (T2, D17) is released. ES.6–ES.13 are no longer held. PPO.0 closes after its first measurement with a recorded result. |
| P2 | A scenario harness and hand-fixed combat and placement core come before any further evolve run. |
| P3 | The 12-game panel rollback (former ES.9) is replaced by a two-look panel gate plus a weekly confirmation. Nothing is promoted unconfirmed. The one exception is the champion challenge (ES.5), which repoints to an existing version. |
| P4 | The plan is slimmed: parked, superseded and finished steps move verbatim to the [parked file](../archived-plans/master_plan-parked-2026-12.md). |
| P5 | The unused lineage, population and fingerprint code stays in place for now. Revisit after Phase G shows which paths the new gate uses. |

Earlier decisions that still apply (full register: [pre-slim master](../archived-plans/master_plan-pre-slim-2026-12-05.md) §16 and §18):

- **D1 Fixed scoreboard.** Strength is judged on the built-in AI, staged VeryHard → CheatVision → CheatMoney → CheatInsane (RP7).
- **D3 Promote what was tested.** The promoted bytes are the scored bytes.
- **D16 and T1 Substrate split by job.** Evolution's inner loop, the scenario suite and the gate panel run headless on WSL Linux SC2 4.10. Stage scoreboards and champion decisions run on the current Windows build. Live Windows games are for spot checks and demos. `evolve --viewer` is deprecated.
- **RP8 and T6 Champion challenge.** An older version replaces v13 only by beating v11, v12 and v13 head-to-head, with a Stage 0 score no worse than v13's.
- **RP9, RP10 Scoreboard shape.** Maps Simple64/96/128, rotated. Stage 0 is VeryHard, 10 games per race per anchor.
- **RD1 Import boundary.** `src/orchestrator/` never imports `bots.*`. Workers that load a bot tree live in `scripts/` and run one game per subprocess.
- **RD7 Frozen trees.** `bots/v0`–`bots/v13` are not edited. New behaviour goes into candidate trees.
- **D14 Jev is closed** as a completed proof of concept. Its code and tests stay. Do not resume Jev steps or run paid Jev games without a new operator request. The frozen v1 snapshot `v1-b53039a693cadf75` must never be recaptured.
- **D7 Stop gesture.** Stop a run by closing the evolve console, or Ctrl+C on a headless run. Never Ctrl+C a `--viewer` run or kill SC2 by hand.
- **Parked, not dropped.** A parked step keeps its full text in the parked file with a re-entry trigger.

## 3. Order of work

| Phase | What it delivers | Steps | Depends on |
|---|---|---|---|
| A. Measure | A scoreboard against the built-in AI and the Stage 0 baseline | ES.1, ES.2, ES.3, ES.4, ES.5 | none |
| B. Scenarios | Behaviour tests that run in seconds | SH.1, SH.2, SH.3 | none (parallel with A) |
| G. Gate | One gate and one promotion path for any candidate | GT.1, GT.2 | ES.3 |
| C. Fix the core | Combat, placement, terrain and engage fixes, proven on scenarios, confirmed on the gate | CC.0–CC.5, ES.11 | GT.1 and SH.3 (CC.5: GT.2, ES.4) |
| E. Evidence-driven loop | Loss diagnosis, and an evolve loop that uses the scenarios and the gate | DX.1, ES.6, ES.7, ES.10, ES.8, DX.2, ES.12, ES.13 | Code steps: GT.2, SH.3. Runs (ES.12, ES.13): CC.5 |
| F. Tuner | Fitted numbers and per-race opening choice | TN.1–TN.4 | GT.1, CC.0 (TN.2: CC.5; TN.4: GT.2) |
| Watching | The strength viewer | VW.1–VW.4 | VW.3 needs SH.1 |
| PPO | One measurement and a recorded disposition | PPO.0 | ES.4 |
| Docs | Project instructions and lane table match this plan | DOC.1 | none (do first) |

Phases A and B can run side by side. CC.0–CC.4 need GT.1 (for `scripts/candidate.py`) and SH.3 (a fix needs a failing scenario to prove it); CC.5 needs GT.2. Phase E's code steps may be built while Phase C runs, but no evolve run happens before CC.5 (P2): ES.12 and ES.13 are the only steps that launch evolve, and both depend on CC.5. All live gates serialize machine-wide around the one pointer and the SC2 resources. Re-derive every code anchor at build time: EH moved `scripts/evolve.py` substantially, and the anchors in older step text have drifted.

## 4. Build and acceptance steps

Status PENDING can still have dependencies. An amendment dated 2026-12-05 takes precedence over the older text of the same step. Steps moved out of this file are listed in §6.

**Phase A. Measure**

### Step ES.1: Prove the headless WSL substrate still plays games

- **Status:** PENDING
- **Problem:** Evolve and the scoreboard move to headless Linux SC2 in WSL (D16), but that substrate has not run a game since 2026-04-30, and its venv and lockfile have drifted since.
- **Type:** operator
- **Issue:** #366
- **Files:** none authored; evidence in `docs/soak-test-runs/headless-substrate-check-<date>.md`
- **Produces:** a recorded check: Linux venv synced, one solo game and one two-game self-play completed headless, SC2 build reported, wall-clock per game measured.
- **Done when:** run from PowerShell, in order, observing each:
  ```powershell
  wsl -d Ubuntu-22.04 --cd "$env:USERPROFILE\dev\Alpha4Gate" -- bash -lc "printenv SC2PATH SC2_WSL_DETECT UV_PROJECT_ENVIRONMENT; uv sync --extra dev"
  ```
  ```powershell
  wsl -d Ubuntu-22.04 --cd "$env:USERPROFILE\dev\Alpha4Gate" -- bash -lc "DATA_DIR=/tmp/a4g-substrate uv run python -m bots.v13 --role solo --map Simple64 --difficulty 1"
  ```
  ```powershell
  wsl -d Ubuntu-22.04 --cd "$env:USERPROFILE\dev\Alpha4Gate" -- bash -lc "uv run python scripts/selfplay.py --p1 v0 --p2 v13 --games 2 --map Simple64 --results-path /tmp/a4g-substrate/selfplay.jsonl"
  ```

  | Check | What to look for |
  |---|---|
  | Environment | `SC2PATH` set, `SC2_WSL_DETECT=0`, venv under `~/venv-alpha4gate-linux`; `uv sync` exits 0 |
  | Solo game | Ends in Victory/Defeat with no `KeyError` or Windows `SC2_x64.exe` launch (WSL auto-detect off) |
  | Self-play | Two results appended to `/tmp/a4g-substrate/selfplay.jsonl`, seats swapped on game 2, no orphan `SC2_x64` processes afterwards (`pgrep -a SC2` empty) |
  | Timing | Wall-clock seconds per game recorded, for scoreboard budgeting |
  | Replay | One saved `.SC2Replay` copied to Windows; record whether the Windows client opens it (Linux build 75689 vs Windows 98310) |

  Any failure is recorded with its error and returned to a code fix before ES.4; the replay result decides ES.11's review path.
- **Depends on:** none


<!-- autofix-applied: 2026-11-11 -->

### Step ES.2: Play a version against the built-in AI on a sealed schedule

- **Status:** PENDING
- **Amendment (2026-12-05):** Every row also records the built-in AI's build, the game's random seed, the seat, and the bot's settings where the tree exposes them (v13's rolled coherence values are written to its game log; copy them into the row, otherwise `null`). The schedule sets `ai_build` explicitly, rotating Rush, Timing, Power, Macro and Air in a fixed order, and sets `random_seed` from the schedule index. The frozen trees' `run_bot` builds `Computer(opponent_race, difficulty)` itself (`bots/v13/connection.py:93`), so the worker supplies both values through a process-level shim in its own subprocess, the same pattern as `orchestrator.sc2_compat`. No frozen tree is edited. `bots.<v>.connection` binds `Computer` and `run_game` at import, so the shim patches `sc2.player.Computer` and `sc2.main.run_game` before that module is imported. The worker sets isolated `DATA_DIR`, `LOG_DIR` and `REPLAY_DIR` under `<run>/games/<schedule-index>/` (log and replay names have one-second resolution, so parallel games would otherwise overwrite each other) and reads the settings from that game's own log. Each schedule entry may carry per-game environment variables (used by TN.1). The worker saves the replay of every game, wins included, because loss diagnosis (DX.1) compares losses with wins. This step owns the row's shape: one `ScoreboardRow` dataclass and `ROW_SCHEMA_VERSION` in `src/orchestrator/scoreboard.py`; GT.1, DX.1, ES.10 and TN.1 extend that one definition and never redefine a field. Added Done-when: a test asserts the build, seed, seat and settings fields in the row and that two schedule indexes differ in build; a test with two concurrent stubbed games on one map asserts separate log and replay paths; a shim test asserts `ai_build` and `random_seed` reach the game for v0 and v13; `--dry-run` prints build and seed per game.
- **Problem:** Nothing measures a bot version against a fixed external opponent: evolve plays only bot-vs-bot, and every runner forces a Random-race opponent and writes into the current tree's database.
- **Type:** code
- **Issue:** #367
- **Flags:** --reviewers deep --isolation worktree
- **Files:** new `src/orchestrator/scoreboard.py` (schedule, result rows, resume), new `scripts/scoreboard_worker.py` (one game per subprocess, launched by path, RD1), new `scripts/scoreboard.py` (`run` subcommand), `src/orchestrator/sc2_compat.py` + `tests/test_sc2_compat.py` (already in the tree since 52f1afd, #364; the worker imports it, no edit expected), new `tests/test_scoreboard.py`
- **Produces:** `uv run python scripts/scoreboard.py run --versions <list> --difficulty <1-10> --races zerg,terran,protoss --games-per-race N --maps Simple64,Simple96,Simple128 [--decision-mode rules|neural|hybrid] [--model-path P] [--concurrency K] [--out DIR] [--resume DIR] [--dry-run]`. It expands a sealed schedule (maps and races rotated in a fixed order) and writes one JSONL row per game: version, race, difficulty, map, schedule index, result (`win|loss|tie|crash`), in-game and wall seconds, replay path, decision mode, model path, error. Each game runs in its own subprocess that installs the SC2 compatibility shim, sets an isolated `DATA_DIR` under the run directory, and builds the bot exactly as `bots.<v>.runner._run_single_game` does (`bots/v13/runner.py:307`), adding only `opponent_race` to `bots.<v>.connection.run_bot` (`bots/v13/connection.py:46`). No frozen tree is edited. It runs on Windows (SC2 build 98310) for stage scoreboards and headless in WSL (SC2 4.10) for the promotion panel (T1); every row records the substrate and SC2 base build.
- **Done when:** (1) `--dry-run` prints the full schedule and plays nothing. (2) A test drives `scripts/scoreboard.py run` with only `run_bot` replaced at the `bots.<v>.connection` boundary and asserts: the row fields, a recorded replay path, that `bots/v13/data/training.db` is untouched, that `--resume` skips completed rows without duplicating any, and that a raising worker produces a `crash` row while the run continues. (3) An equivalence test asserts the worker passes the same bot-construction arguments as `_run_single_game` for v0 and v13, and honors `--decision-mode`/`--model-path` (the runner's `--batch` path ignores both, `bots/v13/runner.py:482-490`). (4) `git diff --stat -- bots/v0 bots/v1 bots/v2 bots/v3 bots/v4 bots/v5 bots/v6 bots/v7 bots/v8 bots/v9 bots/v10 bots/v11 bots/v12` is empty. (5) `uv run mypy scripts/scoreboard.py scripts/scoreboard_worker.py --strict` is clean. (6) A test asserts no module under `src/orchestrator/` imports `bots.*`, per the CLAUDE.md rule (RD1).
- **Depends on:** none


<!-- autofix-applied: 2026-11-11 -->

### Step ES.3: Report scoreboard results against pre-registered stage rules

- **Status:** PENDING
- **Amendment (2026-12-05):** The report also fits one static Bradley-Terry rating over every scoreboard game on file, with each built-in-AI difficulty and race as a fixed anchor, and prints one rating per opponent race and overall with its standard error. This replaces the chained Elo ladder (`data/bot_ladder.json`) as the strength measure. A stage verdict of `PASS` is provisional until a second run of the same size also passes. Added Done-when: a fixture with known strengths recovers their order; the report prints the operating curve of the stage rule (pass probability at true rates 10 points either side of the threshold).
- **Problem:** Raw game rows do not say whether a version improved, which stage it passes, or whether an older version should challenge the champion.
- **Type:** code
- **Issue:** #368
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `src/orchestrator/scoreboard.py` (`STAGES` constant and report), `scripts/scoreboard.py` (`report` subcommand), `tests/test_scoreboard.py`
- **Produces:** `uv run python scripts/scoreboard.py report --run DIR [--stage N]` writes `report.json` and `report.md`. They give win rates per version × difficulty × race and overall, with Wilson 95% intervals, in an intention-to-test view (ties, timeouts and crashes count as losses) and a completed-only view. They give a stage verdict (`PASS | TARGET-UNMET | INCOMPLETE`) per the `STAGES` table in §5 and a challenger list: anchors whose overall rate exceeds the current champion's (`bots/current/current.txt`).
- **Done when:** fixture rows produce exact expected rates and Wilson bounds; all-win and all-loss fixtures give 100% and 0% (calibration anchor); ties and crashes lower the intention-to-test rate but not the completed-only rate; each stage verdict is tested at its threshold boundaries, including a race below its floor; a missing scheduled game yields `INCOMPLETE`, never `PASS`.
- **Depends on:** ES.2

### Step ES.4: Run the Stage 0 baseline on Windows

- **Status:** PENDING
- **Amendment (2026-12-05):** The anchors are measured as they are, random thresholds included. With 30 games per anchor the rating error is about ±64 Elo, so Stage 0 lists challengers; it does not order close anchors.
- **Problem:** Nobody knows whether thirteen promotions made the bot stronger, or which version is strongest against a fixed opponent.
- **Type:** wait
- **Issue:** #369
- **Files:** generated `data/scoreboard/<run-id>/` (rows, replays, `report.json`, `report.md`); summary in `docs/soak-test-runs/scoreboard-stage0-<date>.md`
- **Produces:** calibration results plus the Stage 0 report for v0, v3, v7, v11, v12 and v13: VeryHard (7), Zerg/Terran/Protoss, 10 games per race per version, maps rotated over Simple64/96/128 (180 games, about 8 hours at concurrency 1).
- **Done when:** calibration runs first and passes before the baseline starts: v13 at Easy (2) wins at least 8 of 9 (3 per race), and v13 at CheatInsane (10) wins at most 1 of 9. A failed calibration stops the step with the evidence recorded. The baseline runs on Windows, the build real matches are played on (T1), from PowerShell in the repo root: `uv run python scripts/scoreboard.py run --versions v0,v3,v7,v11,v12,v13 --difficulty 7 --races zerg,terran,protoss --games-per-race 10 --maps Simple64,Simple96,Simple128 --out data/scoreboard/stage0`. The report accounts for all 180 scheduled games or names each missing one; the summary records per-version rates with intervals, the challenger list and wall-clock cost. No result-driven reruns.
- **Depends on:** ES.3

### Step ES.5: Run the champion challenge if an older version leads

- **Status:** PENDING
- **Amendment (2026-12-05):** This is the one path that moves the pointer outside GT.2: it repoints to an existing, already-frozen version. The `scripts/evolve.py` line anchor below has drifted; re-derive it.
- **Problem:** If an older version outscores v13 at Stage 0, evolution may be building on a weaker parent (operator rule RP8, §2).
- **Type:** operator
- **Issue:** #371
- **Files:** none authored; record in `docs/soak-test-runs/champion-challenge-<date>.md`
- **Produces:** either "no challenger" (copied from the Stage 0 report) or head-to-head results and a pointer decision.
- **Done when:** if the Stage 0 challenger list is empty, record that and finish. Otherwise, for the top challenger `vX`, run on Windows, the build real matches are played on (T1; seats alternate automatically):
  ```powershell
  uv run python scripts/selfplay.py --p1 vX --p2 v11 --games 10 --map Simple64
  ```
  Repeat with `--p2 v12` and `--p2 v13`. The challenger passes only with at least 6 of 10 wins against each of the three, and a Stage 0 rate no worse than v13's. On a pass, repoint and commit (evolve refuses an uncommitted pointer change, `scripts/evolve.py:770-784`):
  ```powershell
  uv run python -c "from orchestrator.evolve import _restore_pointer; _restore_pointer('vX')"
  ```
  ```powershell
  git add bots/current/current.txt; git commit -m "chore: repoint champion to vX after Phase ES challenge"
  ```
  Never use `scripts/ladder.py compare`: it snapshots a new version and moves the pointer (`src/orchestrator/ladder.py:439-442`).
- **Depends on:** ES.4, ES.14, BL.1


<!-- autofix-applied: 2026-11-11 -->

**Phase B. Scenarios**

### Step SH.1: Run one spawned situation against a bot version and check its units' orders

- **Status:** PENDING
- **Problem:** Every behaviour change is judged by full games that take 2.2 minutes each and are mostly noise. Nothing can set up one situation and check what the units do.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** new `src/orchestrator/scenario.py` (spec schema, order-log rows, pass predicates, result rows), new `scripts/scenario_worker.py` (one scenario per subprocess, launched by path), new `scripts/scenario_controllers.py` (scripted opponents and the three anchor controllers), new `scripts/scenario.py` (`run`, `list` subcommands), new `tests/test_scenario.py`
- **Produces:** `uv run python scripts/scenario.py run --version <v|candidate> --spec <file|suite> [--variants N] [--anchors] [--concurrency K] [--out DIR]`. The worker imports the version's `Alpha4GateBot` in its own subprocess and subclasses it, so no tree is edited. For the first steps the subclass issues debug commands (`debug_create_unit`, `debug_kill_unit`, `debug_set_unit_value`, `debug_all_resources`, `debug_fast_build`) and then hands control to the real `on_step`. It overrides `_maybe_resign`, runs the bot in rules mode, and can pin the strategic state through `DecisionEngine.set_command_override`, which expires after its duration, so the worker re-arms it before expiry. It sets isolated `DATA_DIR`, `LOG_DIR` and `REPLAY_DIR` per run. The opponent is a second scripted burnysc2 bot (hold position, attack-move to a point, focus a target, or idle). Each step the worker logs, per unit: order type, order target, health, position and weapon cooldown. Predicates read that log, never the bot's own claims. A spec names the map, both sides' units, the pinned state, the time limit and the pass rule. `--anchors` runs three reference controllers on the same spec: scripted ideal play, stand still, and plain attack-move. The game seed and `PYTHONHASHSEED=0` are set for every run. A scenario is a two-bot game, so each run starts two SC2 processes; `--concurrency 4` means eight. `scenario.py run` takes a machine-wide lock file and refuses, with a stable error code, to start while another scenario job holds it.
- **Done when:** (1) predicate tests over hand-built order logs: each predicate passes on a good log and fails on a bad one. (2) A test drives `scripts/scenario.py run` with the SC2 game replaced at the worker's process boundary and asserts the result row, the order log on disk, and that a raising worker yields an `error` row while the run continues. (3) A spec with an unknown unit or predicate is rejected by `list --validate`; map names are checked against the substrate the command runs on. (3a) A test asserts the version's `data/training.db` is untouched by a stubbed run. (3b) A test asserts a second `run` is refused while the lock is held and that a stale lock from a dead process is reclaimed. (4) A test asserts no module under `src/orchestrator/` imports `bots.*`. (5) `git diff --stat -- bots/` is empty. (6) `uv run mypy scripts/scenario.py scripts/scenario_worker.py scripts/scenario_controllers.py --strict` is clean.
- **Depends on:** none

### Step SH.2: Write the tactical scenario suite from the known bugs

- **Status:** PENDING
- **Problem:** The tactical bugs T.1–T.11 are described in prose and April observations. None has a repeatable test, so nobody knows which still happen or when one is fixed.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers code
- **Files:** new `scenarios/tactical/*.json` (one spec per bug, three or more variants each), new `scenarios/tactical/suite.json` (per spec: file, the T step it covers, its variants), `tests/test_scenario.py`
- **Produces:** specs for the nine scenario-testable bugs, each with a pass rule on actual unit orders and at least three variants (positions moved by up to 3 tiles, counts by up to 20%, two maps where terrain is not the subject): T.10 army idles in the enemy base (S1), T.2.1 walk up or bleed at a ramp (S2), T.4 engage producers before their spawns (S3), T.7 melee units reissue orders instead of attacking, T.11 reinforcements join a fight in progress, T.3 tech structures on low ground, T.8 structures in the mineral line, T.9 natural has static defence by a set time, and T.1's behaviour at maximum supply with an enemy in the main. The sketches for S1–S3 and the table for the rest are in the [diagnosis and scenarios findings](../investigations/self-improve-2026-12-05/05-diagnosis-and-scenarios.md). Predicates describe behaviour with clear margins (walked up, disengaged, focused the producer), not narrow wins, because WSL runs 2019 balance and Windows runs the current patch. T.12 (Archon morph in hybrid mode) has no scenario and stays in the parked file with the PPO steps.
- **Done when:** a test in the default suite (no SC2, so it runs in CI) loads every spec under `scenarios/` and validates it against the schema; each spec's pass rule has a fixture test with one passing and one failing order log; `scenarios/tactical/suite.json` lists every spec with the T step it covers and its variants. Real runs are SH.3.
- **Depends on:** SH.1

### Step SH.3: Calibrate the suite on real games and record which bugs reproduce

- **Status:** PENDING
- **Problem:** A scenario that a do-nothing controller passes, or that scripted ideal play fails, proves nothing. The runtime and repeatability are estimates until measured.
- **Type:** operator
- **Issue:** not yet assigned
- **Files:** none authored; generated `data/scenarios/sh3/`; record in `docs/soak-test-runs/scenario-calibration-<date>.md`
- **Produces:** a calibration record: per spec, the three anchor results, the v13 and v0 results, the runtime, and the spread over ten repeats of three specs. It also gives a disposition for every T step: `reproduces`, `not observed` or `no valid scenario`.
- **Done when:** run from PowerShell and observe:
  ```powershell
  wsl -d Ubuntu-22.04 --cd "$env:USERPROFILE\dev\Alpha4Gate" -- bash -lc "uv run python scripts/scenario.py run --version v13 --spec tactical --anchors --concurrency 4 --out data/scenarios/sh3/v13"
  ```
  ```powershell
  wsl -d Ubuntu-22.04 --cd "$env:USERPROFILE\dev\Alpha4Gate" -- bash -lc "uv run python scripts/scenario.py run --version v0 --spec tactical --concurrency 4 --out data/scenarios/sh3/v0"
  ```

  | Check | What to look for |
  |---|---|
  | Anchors | Ideal play passes and stand-still fails on each spec. A spec where they do not separate is marked invalid and returned to SH.2 |
  | Runtime | Median seconds per run recorded, including the two client launches. The 10–30 s figure is an estimate of play time only; the measured value replaces it in this plan |
  | Repeats | Ten repeats of S1, S2 and S3 on v13: the pass count per spec is recorded |
  | Dispositions | Each T step marked from the v13 result |
  | Worktree | The same v13 command run from a git worktree path, with `UV_PROJECT_ENVIRONMENT` pointing at a venv of its own, completes and leaves the shared venv's editable install pointing at the main checkout. Code steps in Phase C rely on this |
  | Processes | `pgrep -a SC2` in WSL is empty afterwards |

  The approach is reassessed before Phase C if anchors fail to separate on more than a quarter of the specs, or if the median run takes more than 60 seconds. Either outcome is recorded, not rerun until it passes.
- **Depends on:** SH.2, ES.1

**Phase G. Gate**

### Step GT.1: Judge any candidate on the built-in-AI panel with a two-look gate

- **Status:** PENDING
- **Problem:** The only gate today is a mirror match decided by a majority of 5–9 games, which a no-better candidate passes half the time. The planned 12-game panel rollback would catch about 29% of 10-point regressions. Hand fixes, evolve output and tuned settings have no common gate at all.
- **Type:** code
- **Issue:** not yet assigned (replaces ES.9, #375)
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `src/orchestrator/gate_stats.py` (two-look thresholds), `src/orchestrator/scoreboard.py` (reference pool, `candidate_digest`, pooled candidate rows), `scripts/scoreboard.py` (`reference` and `gate` subcommands), new `scripts/candidate.py` (`new` subcommand), `tests/test_gate_stats.py`, `tests/test_scoreboard.py`
- **Produces:**
  - `uv run python scripts/candidate.py new <slug> --from <version>` copies a version into a tracked candidate tree `bots/c_<slug>/` through `orchestrator.snapshot.snapshot_current(name="c_<slug>", source=<version>, update_pointer=False)`, then deletes the `VERSION` file that `snapshot_current` always writes, so `registry.list_versions()` never lists a candidate. It never moves `bots/current/current.txt`. The scoreboard worker launches a candidate by package path (`bots.c_<slug>`), not through `selfplay._validate_versions`, which requires a `VERSION` file. `candidate.py new weak --from <version> --fixture resign-at=60` makes a deliberately broken candidate that resigns at 60 game-seconds, for calibrating the gate (ES.12). `candidate.py drop <slug>` removes a rejected candidate's tree after its record is filed. Candidate trees are in scope for `ruff` and `mypy src bots --strict` and must stay clean.
  - `uv run python scripts/scoreboard.py reference --version <incumbent> --stage N --games 300` plays the incumbent on the stage's panel schedule (headless WSL, T1) and stores the pooled reference rate `r`.
  - `uv run python scripts/scoreboard.py gate --candidate <tree> --incumbent <version> --stage N` plays the candidate on the same schedule. Look 1 is 20 games: reject unless wins ≥ ceil(20·r). Look 2 is 40 more: pass if total wins ≥ ceil(60·(r + 0.05)). The verdict is `REJECT-EARLY`, `REJECT` or `PASS`. While the reference is below 300 games, one incumbent game is interleaved per four candidate games; afterwards one per ten.
  - Every candidate row carries the candidate's digest. `candidate_digest(tree)` in `src/orchestrator/scoreboard.py` is its one owner: a hash over the files on disk under the tree that match `*.py` or `data/*.json`, excluding `VERSION`, `manifest.json` and runtime data (`training.db`, checkpoints, logs; the config files `bot_settings.json`, `hyperparams.json` and `reward_rules.json` count), with `bots.<name>` tokens normalized. Git's tracked status is never consulted, so an uncommitted tree has a real digest. GT.2 and ES.7 import it. (It is not the behavioural fingerprint of `src/orchestrator/fingerprint.py`.) Games by the same digest pool into `data/scoreboard/candidates/<digest>/games.jsonl`, so a retest of the same bytes adds games to the same record.
  - A candidate is anything the scoreboard worker can launch: a hand-fixed tree, an evolve output, a tree with a tuned settings file, or a tree plus a decision mode and model path.
- **Done when:** (1) exact threshold tests: at r = 0.40, look 1 rejects below 8 wins and look 2 passes at 27 of 60. (2) A simulation test (fixed seed, 20,000 trials per point) reproduces the operating curve: a no-better candidate passes 0.22 ± 0.03, a 10-point-worse one at most 0.02, a 10-point-better one at least 0.72. (3) `gate` refuses to start, with a stable error code, when the reference has fewer than 300 games and `--allow-thin-reference` is absent. (4) A CLI test with the worker replaced at its process boundary asserts both looks, the interleaved incumbent games, the verdict record, and that two byte-identical trees share one digest while a one-byte change does not. (5) `candidate new` leaves the pointer file unchanged, the new tree imports under its own package name, `registry.list_versions()` does not contain it, and `tests/test_jev_policy.py` stays green with a candidate tree present. (5b) A test asserts the `resign-at` fixture tree differs from its source only in the resign rule. (5a) Thresholds are computed in exact integer arithmetic from the reference's win and game counts, with a test at a reference of 105 wins in 300. (6) `uv run mypy scripts/scoreboard.py scripts/candidate.py --strict` is clean.
- **Depends on:** ES.3

### Step GT.2: Confirm passers once a week and promote the exact scored code

- **Status:** PENDING
- **Problem:** The two-look gate is a screen: a no-better candidate still passes about one time in five. Promotion needs a second, stricter test, and it must ship the bytes that were scored.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `src/orchestrator/gate_stats.py` (sequential test), `src/orchestrator/scoreboard.py`, `scripts/scoreboard.py` (`confirm` and `promote` subcommands), `tests/test_gate_stats.py`, `tests/test_scoreboard.py`
- **Produces:**
  - `uv run python scripts/scoreboard.py confirm --candidate <tree> --incumbent <version> --stage N` runs a sequential probability ratio test of win rate `r` against `r + 0.10` (alpha 0.05, beta 0.10) on the panel schedule, capped at 300 games; reaching the cap is a fail. `confirm` takes one tree. When several candidates passed the gate in one week, building the one combined tree is the producer's job: hand fixes accumulate in one candidate tree, and evolve's stack-apply (ES.7) writes its passers' scored bytes into one tree. The combined tree is the candidate that is confirmed.
  - `uv run python scripts/scoreboard.py promote --candidate <tree>` requires a `PASS` confirmation record for that tree's digest. It snapshots the tree to the next version name, checks that the new version's digest equals the confirmed one, moves the pointer, removes the candidate tree (`git rm -r bots/c_<slug>`), retargets that candidate's tests to the new version, and prints the one commit command that covers all of it. The confirmation games start the new incumbent's reference.
  - A failed confirmation promotes nothing. The candidates may be retested the next week against the same reference. Per-promotion rollback is not needed, because nothing is promoted unconfirmed.
- **Done when:** (1) exact tests of the test's two boundaries and the cap. (2) A simulation (fixed seed, 20,000 trials per point): a no-better tree passes at most 0.06, a 10-point-better tree at least 0.88, and the mean game count is between 90 and 135. (3) `promote` refuses, with a stable error code, when no `PASS` record matches the digest or when the working tree has uncommitted changes under `bots/`. (4) A test asserts the promoted version's digest equals the confirmed candidate's, that the candidate tree is gone and its tests import the new version, and that the pointer is unchanged when any check fails. The digest check works before the promote commit exists, and a test asserts two different uncommitted trees get different digests.
- **Depends on:** GT.1

**Phase C. Fix the core**

Each CC step is built in the candidate tree `bots/c_core/` (created in CC.0), against the scenarios that SH.3 marked `reproduces`. A fix is done when its scenarios turn from fail to pass and the rest of the suite stays green. CC.1–CC.4 are code steps that run live scenarios, which SH.3's worktree check must have shown to work. The command, from the PowerShell tool (not Git Bash), is `wsl -d Ubuntu-22.04 --cd "<the step's worktree path>" -- bash -lc 'UV_PROJECT_ENVIRONMENT=$HOME/venv-a4g-core uv run python scripts/scenario.py run --version c_core --spec <spec> --concurrency 4 --out data/scenarios/<step>'` (single quotes, so bash and not PowerShell expands `$HOME`; a venv on `/mnt/c` crashes `uv sync`). Keep each invocation under ten minutes (run specs in chunks), rely on the scenario lock for one job at a time on the machine, and never point the command at the main checkout while working in a worktree. The useful community libraries (cython-extensions-sc2, MapAnalyzer) are GPL-3.0 and support Python 3.13 at most; this repo is MIT. Port the ideas; do not import the libraries. The original bug reports (T.1–T.11) are in the [parked file](../archived-plans/master_plan-parked-2026-12.md); their requirements still apply to the CC step that covers them.

### Step CC.0: Open the core candidate and give it fixed settings

- **Status:** PENDING
- **Problem:** v13 draws ten attack, retreat and defence numbers at random every game, so no two scored games test the same bot, and a fix cannot be told apart from a lucky draw.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers code --isolation worktree
- **Files:** new tree `bots/c_core/` (from v13 by `scripts/candidate.py new core --from v13`), `bots/c_core/army_coherence.py`, `bots/c_core/bot.py`, new `bots/c_core/data/bot_settings.json`, `.gitignore` (add `!/bots/*/data/bot_settings.json`; today `/bots/*/data/**` would ignore the file), `src/orchestrator/scoreboard.py` (the setting-name constants), new `tests/test_bot_settings.py`
- **Produces:** the candidate reads its numbers from one settings file, named by the environment variable `A4G_BOT_SETTINGS` and defaulting to `Path(__file__).parent / "data" / "bot_settings.json"` (never `get_data_dir()` or `DATA_DIR`, which resolve to the pointer's tree or the run directory). The defaults are: each float at the midpoint of today's range, `max_defenses` at the middle integer of its range, `retreat_to_staging` false. No value is drawn at random. The loaded values and their hash are written to the game log under `bot_settings` and `bot_settings_sha256`, where the scoreboard row picks them up (ES.2). The variable name and the two log keys are constants in `src/orchestrator/scoreboard.py`; a bot tree does not import `orchestrator.scoreboard`, so a test asserts the tree's literals equal them.
- **Done when:** a test builds the bot's coherence manager twice and asserts identical values; a test with a custom settings file asserts the override is honoured and a missing or malformed file fails at startup with a stable error; a test asserts each default equals its stated value; `git ls-files bots/c_core/data/bot_settings.json` prints the path; the frozen trees are unchanged (`git diff --stat -- bots/v0 bots/v1 bots/v2 bots/v3 bots/v4 bots/v5 bots/v6 bots/v7 bots/v8 bots/v9 bots/v10 bots/v11 bots/v12 bots/v13` is empty). This step is not gated alone: it ships inside the first CC candidate.
- **Depends on:** GT.1

### Step CC.1: Make each unit attack a target it can hit, and sweep remaining structures

- **Status:** PENDING
- **Problem:** v13 orders every unit onto one map-wide focus target without checking that the unit can attack it or reach it. Zealots get sent at air units, armies ignore the units producing the enemy's swarm, and an army that has won stands idle beside the last buildings. Covers T.4, T.7, T.10 and part of T.11.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `bots/c_core/` micro and army modules (re-derive at build time), their tests, new `scenarios/tactical/focus-air.json` (Zealots and Stalkers with a Medivac as the focus target), other scenario specs only where SH.3 returned one for repair
- **Produces:** each unit picks its own target from enemies it can attack (ground or air capability) that are within weapon range plus a small margin, ranked by a producer-first priority table. With none in range it attack-moves toward the squad target. When the squad target holds no enemy units, the army attack-moves to the nearest known enemy structure, then to unscouted expansions. Stutter-step applies only while a unit's weapon is on cooldown. Reinforcements at the rally join a fight in progress.
- **Done when:** first, the `focus-air` scenario is run on v13 and its order log shows whether Zealots are ordered onto the Medivac; the step's checkpoint records the answer. Then: unit tests for target choice (a ground-only unit never targets air; a producer outranks its spawn); the scenarios for T.4, T.7, T.10 and T.11 pass in at least two of three variants on `bots/c_core` and the whole suite has no new failure against the SH.3 record. If `focus-air` shows Zealots fighting ground targets normally on v13, the step records that and narrows to the bugs SH.3 reproduced.
- **Depends on:** CC.0, SH.3

### Step CC.2: Place buildings on precomputed slots

- **Status:** PENDING
- **Problem:** Tech structures end up on low ground and production structures inside the mineral line. Covers T.3 and T.8, and gives T.9 its defence positions.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** new `bots/c_core/placement.py`, the macro and build call sites (re-derive at build time), tests
- **Produces:** at game start the bot computes, per owned base, a grid of 3×3 and 2×2 slots that excludes the mineral and gas area and the ramp. Tech structures use main-base slots only; production uses the main or the natural; each base has static-defence slots. A slot is reserved when a probe is sent to build. The solver is plain Python over `game_info.placement_grid`.
- **Done when:** unit tests over a saved placement grid: no slot within 6 tiles of a mineral field, none on the ramp, tech slots only at main-base height; the T.3 and T.8 scenarios pass in at least two of three variants; no new suite failure.
- **Depends on:** CC.0, SH.3

### Step CC.3: Respect the ramp and defend the natural

- **Status:** PENDING
- **Problem:** The army takes damage at the bottom of a ramp without dealing any, rallies on low ground, and leaves the natural without defence. Covers T.2.1 and T.9.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `bots/c_core/` rally, engage and fortification modules (re-derive at build time), tests
- **Produces:** at a defended ramp the army either commits up the ramp or disengages out of range; it does not stand and bleed. The rally point is on high ground when one is available. Each new expansion gets static defence on its CC.2 slots by a set time.
- **Done when:** the S2 ramp scenario passes in at least two of three variants on each of its three sizes, including the size where disengaging is correct; the T.9 scenario passes; the shipped reactive bleeding fix (`fc6f458`) still behaves: a copy of `tests/test_bot_bleeding.py` retargeted to `bots.c_core` passes; no new suite failure.
- **Depends on:** CC.1, CC.2

### Step CC.4: Replace the maximum-supply attack override with an outgunned check

- **Status:** PENDING
- **Problem:** At maximum supply the bot attacks regardless of what is in its own base or what it faces. Covers T.1.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `bots/c_core/` decision engine and coherence modules (re-derive at build time), `bots/c_core/data/bot_settings.json`, tests
- **Produces:** the override yields to defence when enemy units are in the main, and an engage estimate (own army value against the visible enemy's, by capability) replaces the bare supply test. Its threshold is a named setting in the settings file.
- **Done when:** the T.1 scenario passes in at least two of three variants; unit tests cover the override at the threshold boundary; no new suite failure. Which threshold value plays best is a games question and is left to the gate (CC.5) and the tuner (TN.2).
- **Depends on:** CC.1

### Step CC.5: Gate, confirm and promote the core candidate

- **Status:** PENDING
- **Problem:** Scenario passes show the misbehaviour is gone. They do not show the bot wins more games.
- **Type:** wait
- **Issue:** not yet assigned
- **Files:** generated `data/scoreboard/`; record in `docs/soak-test-runs/core-candidate-<date>.md`
- **Produces:** gate verdicts for `bots/c_core` after CC.1 and again after each later CC step lands, one confirmation, and either a promoted version or a recorded failure. Verdicts on intermediate trees are recorded only: only the tree containing CC.1–CC.4 goes to `confirm` and `promote`, and `c_core` is not dropped before this step ends. If the step ends in a recorded failure, `scripts/candidate.py new tune --from c_core` is run before `c_core` is dropped, so Phase F keeps a tree with the settings loader.
- **Done when:** the incumbent reference exists (`scripts/scoreboard.py reference --version v13 --stage 1 --games 300`, about 3 hours at four parallel games); each gate run is recorded with its look-1 and look-2 counts; a `PASS` goes to `confirm`; a confirmed candidate is promoted with `promote` and committed. `REJECT` and a failed confirmation are valid recorded outcomes and are not rerun on new games; the record then names which fix is suspected and what the next scenario should cover. The step ends when the tree containing CC.1–CC.4 has been gated and either promoted or recorded as failed, or when the operator closes Phase C early.
- **Depends on:** GT.2, CC.1, ES.4

### Step ES.11: Review champion losses for causes the scenarios do not cover

- **Status:** PENDING
- **Problem:** The scenario suite covers the tactical bugs already known. Nobody has looked at how the champion actually loses on the scoreboard, so unknown causes stay unknown.
- **Type:** operator
- **Issue:** #377 (retargeted 2026-12-05: the T-step dispositions now come from SH.3)
- **Files:** none authored; summary in `docs/soak-test-runs/stage0-loss-review-<date>.md`
- **Produces:** at least 12 reviewed Stage 0 losses of the current champion (4 per race), each with its replay, game time, a failure class (execution, information, composition, strategy or infrastructure) and a one-line cause.
- **Done when:** the summary table lists every reviewed loss. Replays are watched in the Windows client. Each cause not already covered by a spec in `scenarios/tactical/suite.json` is listed as a scenario request for SH.2. Once ES.10 exists, the same findings are entered with `scripts/scoreboard.py flag`; until then the summary file is the record.
- **Depends on:** ES.4

**Phase E. Evidence-driven loop**

### Step DX.1: Rank the causes of losses from replays

- **Status:** PENDING
- **Problem:** The improvement proposer invents ideas with almost no evidence. The bot's logs record no enemy data, positions or result, and an earlier attempt to predict outcomes from log features scored at chance.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** new `src/orchestrator/diagnose.py`, new `scripts/diagnose.py` (`report` subcommand), new `tests/test_diagnose.py`, `pyproject.toml` only if a replay parser is added
- **Produces:** `uv run python scripts/diagnose.py report --run DIR` reads the replays of a scoreboard run and computes, per game, a set of rule detectors: seconds supply-blocked, time of the second Nexus, minerals floated, army value lost against killed per fight, workers lost to harassment, and failure to end a won game. It ranks each detector by how much more often it fires in losses than in wins, with an interval, per opponent race. The output is `diagnosis.json` and `diagnosis.md` beside the scoreboard report. `mpyq` (locked through burnysc2) unpacks a replay but does not decode its events, and `bots/v13/replay_parser.py` reads game logs only, so an event decoder is added: `s2protocol`, Blizzard's own MIT-licensed replay decoder. It may not carry a protocol for SC2 build 98310; if so, the step records that and reports Windows detectors as unsupported instead of guessing. `pyproject.toml` and `uv.lock` belong to the main lane.
- **Done when:** first, real replays are parsed and the record states which detectors each substrate supports: five from ES.4 (Windows) and five from the incumbent reference run on WSL that CC.5 makes (the scoreboard worker saves every game's replay; self-play saves none, and ES.1 leaves only one). This step plays no games itself. Then: fixture tests give exact detector values on small hand-built event streams; a run with no wins or no losses reports "no contrast" instead of a ranking; a missing or unreadable replay is counted and named, never skipped silently.
- **Depends on:** ES.4, CC.5

### Step ES.10: Feed scoreboard losses and operator flags to the proposer

- **Status:** PENDING
- **Amendment (2026-12-05):** The evidence block also carries the top ranked causes from DX.1's latest diagnosis and, per candidate record (GT.1's store), its pooled games and verdict, so the proposer sees what was tried and how it scored. The `flag` record gains an optional scenario spec name.
- **Problem:** The improvement proposer never sees how the bot loses to real opponents or what the operator spotted while watching.
- **Type:** code
- **Issue:** #376
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `scripts/scoreboard.py` (`flag` subcommand), `src/orchestrator/scoreboard.py` (findings store `data/findings.jsonl`), `src/orchestrator/evolve.py` (`generate_pool` prompt), `tests/test_scoreboard.py`, `tests/test_evolve_cli.py`
- **Produces:** `uv run python scripts/scoreboard.py flag --version vN --replay PATH --game-time MM:SS --class execution|information|composition|strategy|infrastructure [--tactical T.n] --note TEXT` appends one finding. Pool generation includes a bounded evidence block: the latest scoreboard summary (per-race rates at the current stage) and the most recent findings, each labeled with its source.
- **Done when:** a test calls `generate_pool` through its production caller with the model call stubbed, asserting the prompt contains the evidence block, its size stays within a fixed cap with many findings, and an absent scoreboard or findings file leaves today's prompt unchanged; `flag` rejects an unknown class.
- **Depends on:** ES.3, DX.1, ES.7

### Step ES.6: Launch evolve headless in WSL and deprecate live evolution

- **Status:** PENDING
- **Amendment (2026-12-05):** The line and test anchors in this step have drifted since EH landed; re-derive them. The live spot-check path named in the deprecation warning is the strength viewer (VW.1).
- **Problem:** The production launcher and dashboard button run evolve on Windows with the live `--viewer` (`scripts/launch-evolve.ps1:72`), which the operator wants retired: evolution should run headless (D16).
- **Type:** code
- **Issue:** #372
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `scripts/launch-evolve.ps1` (ASCII-only, no BOM; pinned by `tests/test_evolve_cli.py:5167-5172`), `scripts/evolve.py` (`--viewer` deprecation warning), `.claude/skills/improve-bot-evolve/SKILL.md`, `docs/wiki/operator-commands.md`, `tests/test_evolve_cli.py`
- **Produces:** the launcher opens one console window that runs `wsl -d Ubuntu-22.04 --cd <repo> -- bash -lc "uv run python scripts/evolve.py ..."` in the foreground (no `--viewer`), so closing that console remains the stop gesture. `-Hours` and `-Generations` (EH.6) are forwarded, and a new `-EvolveArgs "<flags>"` string is appended verbatim. The `--viewer` flag still works but logs a deprecation warning naming the live spot-check path (VW.1).
- **Done when:** the launcher spawn-contract test asserts the parsed spawn line invokes `wsl -d Ubuntu-22.04`, forwards `--hours`, `--generations` and the `-EvolveArgs` string, and contains no `--viewer`; a `caplog` test asserts `--viewer` emits the deprecation warning while the run otherwise behaves as before; the ASCII/no-BOM launcher test passes; the skill and wiki stop instructions match. Live behavior is observed in ES.12.
- **Depends on:** EH.9 (RD2 order, 2026-11-16)

### Step ES.7: Keep the exact code evolve scored, and build candidates from it

- **Status:** PENDING
- **Problem:** Fitness scores a candidate tree that is deleted afterwards (`src/orchestrator/evolve.py:675-681`), and promotion re-authors each winner from its text (`_stack_apply_and_promote` in `scripts/evolve.py`), so what ships was never tested.
- **Type:** code
- **Issue:** #373 (retargeted 2026-12-05: persistent store, promotion only through GT.2)
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `src/orchestrator/evolve.py` (`run_fitness_eval` capture before cleanup), `scripts/evolve.py` (`_stack_apply_and_promote`, new `--promote-scored` flag, default off), `scripts/evolve_worker.py` (parallel path), `src/orchestrator/scoreboard.py` (the candidate store), `tests/test_evolve_cli.py`
- **Produces:** with `--promote-scored`, each scored candidate's changed files are saved, with version-name tokens normalized, under `data/scoreboard/candidates/<digest>/files/` before the scratch tree is deleted (`candidate_digest` from GT.1). Stack-apply writes those exact bytes, in rank order, into one candidate tree made with `scripts/candidate.py new evo-<run-id> --from <parent>` (tracked `bots/c_evo-<run-id>/`, `VERSION` removed) instead of calling the dev sub-agent. It is never a `cand_*` scratch tree: evolve deletes every `bots/cand_*` at start-up when `--concurrency` is above 1, so a passer waiting for the weekly confirmation would be wiped. A later winner whose files conflict with an earlier one is benched for the next generation, never re-authored. The candidate tree is then a candidate like any other: it is promoted only through GT.2. Without the flag, behaviour is unchanged.
- **Done when:** a test drives the real `run_loop` with the game runner and dev-apply replaced at their boundaries, and asserts: the candidate tree's files equal parent plus the scored edits byte for byte (after name normalization); the dev sub-agent is not invoked at stack time; a conflicting second winner is benched; `bots/current/current.txt` is unchanged; serial and `--concurrency 2` paths behave the same; the flag-off path still re-authors (pins the default). The pool-state JSON shape is unchanged.
- **Depends on:** ES.6, GT.2

### Step ES.8: Have evolve judge its candidates with the panel gate

- **Status:** PENDING
- **Problem:** Evolve promotes on a mirror match against the parent, which measures neither the real opponents nor a real difference. The gate and confirmation of GT.1 and GT.2 exist but evolve does not use them.
- **Type:** code
- **Issue:** #374 (retargeted 2026-12-05; the former post-promotion 12-game panel is replaced)
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `scripts/evolve.py` (new `--gate panel` flag, default off), `src/orchestrator/evolve.py`, `scripts/evolve_worker.py`, `tests/test_evolve_cli.py`
- **Produces:** with `--gate panel`, a generation proposes three or four candidates, not ten. Each candidate that survives the existing static and null-diff screens (DX.2 adds more tiers later) is judged by the GT.1 two-look gate in place of the mirror fitness match. Passers are held for the weekly confirmation (GT.2); evolve itself never moves the pointer in this mode. Without the flag, behaviour is unchanged.
- **Done when:** a `run_loop` test with games replaced at the worker boundary asserts: the pool size, the gate verdict per candidate, no pointer change, and a passer recorded for confirmation; the flag-off path still runs the mirror match (pins the default); serial and `--concurrency 2` behave the same.
- **Depends on:** ES.7, GT.2

### Step DX.2: Require a failing scenario for tactical proposals and run cheap checks first

- **Status:** PENDING
- **Problem:** Every proposal goes straight to full games, including ones that change nothing or break the bot.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `src/orchestrator/evolve.py` (`generate_pool`, the apply step), `scripts/evolve.py` (`--cascade` flag, default off), `tests/test_evolve_cli.py`
- **Produces:** with `--cascade`, a tactical proposal must name a scenario spec that fails on the parent, and each proposal edits one named function or settings block. A candidate then passes, in order: the existing static and null-diff screens; its named scenario turning green with no new suite failure; one smoke game against the Easy built-in AI. Only then does it reach the gate. A strategic or macro proposal with no possible scenario may skip the scenario tier, and the record says so.
- **Done when:** a test through the production `run_loop` caller, with the model, scenario runner and games replaced at their boundaries, asserts: a tactical proposal without a failing spec is dropped with a logged reason; a proposal whose diff touches more than one function or settings block is dropped with a logged reason; a candidate that fails a tier never reaches the next; the tier results are written to the candidate's record; flag off leaves today's flow unchanged.
- **Depends on:** ES.8, SH.3

### Step ES.12: Smoke-test an armed headless evolve run

- **Status:** PENDING
- **Problem:** The headless launcher, scored-code capture, cascade, panel gate and evidence block have only been tested with stubs. The evolve hardening of November 2026 (run lock, run-state reconciliation, generations cap) has never had its operator check either; this step absorbs it (former EH.10, #315).
- **Type:** operator
- **Issue:** #378 (also closes #315)
- **Files:** none authored; record in `docs/soak-test-runs/es-armed-smoke-<date>.md`
- **Produces:** a 45-minute armed run on the production launcher with its observations.
- **Done when:** the staged index is empty (`git diff --staged --stat`), an incumbent reference of at least 300 games exists, and this runs:
  ```powershell
  .\scripts\launch-evolve.ps1 -Hours 0.75 -Generations 0 -EvolveArgs "--promote-scored --gate panel --cascade --screen-null-diff --refresh-dedup --budget-fit"
  ```

  | Check | What to look for |
  |---|---|
  | Headless | Evolve runs inside WSL; no SC2 window opens on Windows |
  | Dashboard | Evolution tab updates from the WSL-written state files |
  | Proposer | The pool prompt log shows the evidence block with ranked causes |
  | Cascade | At least one candidate's record shows each tier's result |
  | Gate | A candidate that reaches the gate has look-1 and, if it continues, look-2 counts logged |
  | Pointer | `bots/current/current.txt` is unchanged at the end |
  | Stop | Closing the console stops the run; `pgrep -a SC2` in WSL is empty afterwards |
  | Lock | A second launch while running is refused (EH.7) |
  | Run state | A stale `data/evolve_run_state.json` with no live process is reaped by the launch; it is not deleted by hand beforehand (EH.7) |
  | Generations | A second, short launch with `-Generations 1 -EvolveArgs "<the same flags>"` ends at its generation boundary with the generations stop reason (EH.6). Never launch without the flags: the default mirror gate promotes |
  | Commits | `git log --oneline -20` shows no `[evo-auto]` commit that moves the pointer |
  | Known-weak | A deliberately broken candidate (`uv run python scripts/candidate.py new weak --from <champion> --fixture resign-at=60`) judged with `uv run python scripts/scoreboard.py gate --candidate bots/c_weak --incumbent <champion> --stage 1` returns `REJECT-EARLY`, with its look-1 count logged; the tree is then removed with `candidate.py drop weak` (RD3). Never use `scripts/evolve_inject_one.py` for this: it bypasses fitness and promotes |
- **Depends on:** ES.6, ES.7, ES.8, ES.10, DX.2, CC.5

### Step ES.13: Run the first gate-judged evolve soak and the Stage 1 scoreboard

- **Status:** PENDING
- **Problem:** Only a multi-hour unattended run shows whether the evidence-driven loop produces a measurably stronger champion.
- **Type:** wait
- **Issue:** #379
- **Files:** generated run artifacts and `data/scoreboard/stage1/`; record in `docs/soak-test-runs/es-soak-<date>.md`
- **Produces:** a six-hour armed headless soak (`.\scripts\launch-evolve.ps1 -Hours 6 -Generations 0 -EvolveArgs "<the ES.12 flags>"`), one weekly confirmation of its passers, then a Stage 1 scoreboard of the resulting champion on Windows (T1): VeryHard, 20 games per race, maps rotated.
- **Done when:** the soak completes or stops with a recorded reason. The record lists every candidate with its tier results and gate counts, the look-1 pass rate (which shows whether proposals are better than no change on average), and the confirmation result. The Stage 1 report gives a verdict; `TARGET-UNMET` is a valid, recorded outcome and is not rerun on new seeds. The record ends with one line naming either the next stage to attempt or the top-ranked cause from DX.1 to work on.
- **Depends on:** ES.12, ES.4

**Phase F. Tuner**

### Step TN.1: Screen the bot's numbers against the built-in AI

- **Status:** PENDING
- **Problem:** The rule stack holds dozens of hand-picked thresholds. v13 has varied ten of them at random since April without recording the result beside the draw, so nothing was learned.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** `scripts/scoreboard.py` (`screen` subcommand), `src/orchestrator/scoreboard.py`, new `scripts/tune.py` (`fit` subcommand), tests
- **Produces:** the screened tree must contain CC.0's settings loader: the promoted champion if CC.5 promoted, otherwise the `c_tune` tree CC.5 left behind (v13 ignores the settings variable). `scoreboard.py screen --candidate <tree> --games 600 --difficulty 7` plays the candidate with a different settings file per game (passed through `A4G_BOT_SETTINGS` in the schedule entry's environment, ES.2), drawn by Latin hypercube over each setting's range widened by 30%, and records the settings in each row. `tune.py fit --run DIR` fits a logistic model (settings plus opponent race) and writes the fitted best settings file and each setting's slope with its standard error.
- **Done when:** a test with the worker replaced asserts each game received its own settings file and the row records it; a fit test on synthetic rows with one planted effect recovers its sign and ranks it first; a run with fewer than 200 rows refuses to fit.
- **Depends on:** GT.1, CC.0

### Step TN.2: Run the screen and confirm the fitted settings

- **Status:** PENDING
- **Problem:** Only games can show which numbers matter.
- **Type:** wait
- **Issue:** not yet assigned
- **Files:** generated `data/scoreboard/screen-<date>/`; record in `docs/soak-test-runs/settings-screen-<date>.md`
- **Produces:** a 600-game screen of the current champion's candidate tree (200 per race, about 6 hours at four parallel games), the fit, and a gate and confirmation of the fitted settings as a candidate.
- **Done when:** the record lists each setting's slope and standard error. If no slope exceeds two standard errors, the result is "no detectable effect" and the step ends there. Otherwise a candidate is made with `scripts/candidate.py new tune --from <the screened tree>` (or `c_tune` itself is used), the fitted file replaces its `data/bot_settings.json`, and it is judged by GT.1 and GT.2 like any candidate.
- **Depends on:** TN.1, CC.5

### Step TN.3: Add openings and a per-race chooser

- **Status:** PENDING
- **Problem:** Every game plays the same four-Gateway opening: no `data/build_orders.json` exists, so `_load_build_order` in the runner always falls back to `default_4gate`. The files under `data/build_orders/` are labels for the PPO feature vector only and do not drive play.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers deep --isolation worktree
- **Files:** the champion's candidate tree: its runtime build-order file and the selection call site (re-derive at build time), new `scenarios/macro/opening.json` (the opponent is the idle controller with one unit; pass rule, read from the unit log: every structure and unit the opening's last step requires exists by a stated game time), tests
- **Produces:** three or four openings (the current four-Gateway, a two-Gateway expand, a three-Gateway Blink, a Robotics expand), and a chooser that picks per game by the opponent's race from recorded win counts (Thompson sampling), stored in the settings file. With one opening configured the bot plays exactly as before.
- **Done when:** each opening passes `scenarios/macro/opening.json` on WSL (run as in Phase C's intro); chooser tests cover the single-opening default, a seeded draw, and an update from a result row; the PPO feature one-hot built from `data/build_orders/` is unchanged, asserted by a test.
- **Depends on:** CC.0, SH.1

### Step TN.4: Screen the openings and confirm the best per race

- **Status:** PENDING
- **Problem:** Only games can show whether an opening beats the four-Gateway against each race.
- **Type:** wait
- **Issue:** not yet assigned
- **Files:** generated `data/scoreboard/openings-<date>/`; record in `docs/soak-test-runs/openings-screen-<date>.md`
- **Produces:** a fixed-allocation screen (4 openings × 3 races × 50 games at VeryHard) and a gate and confirmation of the per-race best as a candidate.
- **Done when:** the record gives each opening's rate per race with intervals. With 50 games per cell the error on a difference is about 10 points, so this is a screen: if no opening leads the four-Gateway by 10 points in any race, the result is recorded and the step ends. Otherwise a candidate (`scripts/candidate.py new openings --from <champion>`) with the per-race choice in its settings file is judged by GT.1 and GT.2, which decide.
- **Depends on:** TN.3, GT.2

**Watching**

### Step VW.1: Watch one bot version against the built-in AI with its decisions

- **Status:** PENDING
- **Type:** code
- **Issue:** #381
- **Files:** new `src/selfplay_viewer/strength/{__init__,__main__,player,telemetry,host}.py`, new `scripts/launch-strength-viewer.ps1`, `frontend/src/main.tsx`, new `frontend/src/components/StrengthViewer.tsx` + `StrengthViewer.test.tsx`, new `tests/test_strength_viewer.py`
- **Depends on:** none outstanding (the SC2 compatibility shim is in the tree; ES.2 is not required)
- **Source:** [viewer-vw-steps-2026-11-16.md](../investigations/viewer-vw-steps-2026-11-16.md) §7 VW.1; design decisions there §6. Owned by lane evolve-demo.

- **Problem:** The operator cannot watch a chosen bot version play the built-in AI beside a live panel of its own recorded decisions.
- **Flags:** --reviewers code --isolation worktree --ui
- **Produces:** `powershell -File scripts/launch-strength-viewer.ps1 -Version v13 -Difficulty 3 -Race Terran -Map Simple64 [-Realtime] [-CheckOnly]` opens one 2160×1200 window: native SC2 plus a panel with version, game time, strategic-state timeline, army target and win probability, updating while the game runs. Stop leaves the match normally; the run folder `data/strength_viewer/runs/<run_id>/` holds the manifest, telemetry, replay and that seat's isolated data dir. Telemetry is passive: the player wrapper records `queue_broadcast`, `_resolve_attack_rally` and `winprob_heuristic.score` inputs and returns unchanged, with no frozen-tree edit. The native host is copied and trimmed from `scripts/probes/jev_battle_view.py` (owned by lane repair, not imported or changed).
- **Done when:** a test runs the production player entry (`python -m selfplay_viewer.strength.player ... --seat solo`) with only the SC2 boundary replaced and shows: the shim is installed before the tree import; the three wrapped seams return exactly the original values; `latest.json` gets strategic state, army target and win probability for v13 and `not recorded` win probability for v1; nothing is written under `bots/<vN>/data`; the loaded build order matches a normal launch. A test drives the host's bridge and ready barrier: the game child does not start until the page reports the exact run id, a wrong or stale run id is refused, Stop before ready starts no game. A vitest renders the page from a status fixture, shows `not recorded` fields and an update age, and hides Stop after the match ends. `-CheckOnly` exits 0 without starting SC2 and fails with a message when SC2 is already running. UI evidence: a Playwright screenshot of the Vite page `http://localhost:3000/?strength=1` with `window.strengthAction` stubbed (init script) to return the single-layout status fixture. Gates: `uv run pytest tests/test_strength_viewer.py tests/test_reparent_portable.py`, `uv run ruff check .`, `uv run mypy src bots --strict`, and from `frontend/` `npm run test:run -- src/components/StrengthViewer`, `npm run lint`, `npm run build`.

### Step VW.2: Watch both bots of one bot-vs-bot match side by side

- **Status:** PENDING
- **Type:** code
- **Issue:** #382
- **Files:** `src/selfplay_viewer/strength/{host,telemetry,__main__}.py`, new `src/selfplay_viewer/strength/dual.py`, `scripts/launch-strength-viewer.ps1`, `frontend/src/components/StrengthViewer.tsx` + test, `src/orchestrator/selfplay.py` (opt-in `launch_prefix`), `tests/test_strength_viewer.py`, `tests/test_selfplay.py`
- **Depends on:** VW.1; lane evolve lands or agrees to the `selfplay.py` `launch_prefix` change (lanes table: evolve owns `selfplay.py` and adds this keyword)
- **Source:** [viewer-vw-steps-2026-11-16.md](../investigations/viewer-vw-steps-2026-11-16.md) §7 VW.2. Owned by lane evolve-demo.

- **Problem:** The operator cannot watch two bot versions play each other with each side's decisions shown next to that side's own SC2 client.
- **Flags:** --reviewers code --isolation worktree --ui
- **Produces:** `powershell -File scripts/launch-strength-viewer.ps1 -P1 v13 -P2 v0 -Map Simple64` opens one 3440×1360 window: both SC2 clients side by side, each with its own decision panel beneath it, for one match run by `run_batch(games=1, launch_prefix=[...player wrapper...])` in a child process. Closing the window detaches both clients and lets the match finish; no further match starts. `run_batch`'s new keyword-only `launch_prefix: list[str] | None = None` is threaded through `_build_match` to `_build_bot_process`; existing callers (`scripts/selfplay.py`, `scripts/evolve.py`, `src/orchestrator/evolve.py`) omit it.
- **Done when:** a test calls `run_batch` with `launch_prefix` and asserts each `BotProcess.launch_list` starts with the prefix and still ends with the original bot arguments, and a test asserts `launch_prefix=None` leaves `launch_list` byte-identical to today. A host test feeds two fake seats whose telemetry interleaves and asserts each pane updates only from its own seat, with same-version opponents (v13 vs v13) kept apart by seat. Pane pairing comes from a recorded per-player SC2 identity, and a test fails if it falls back to PID order (if no mechanism is provable, panes are labelled "pairing unverified"). A missing or late SC2 window shows a placeholder without blocking the event pump. Closing the host restores both windows and the child exits after the match. UI evidence: a Playwright screenshot of `?strength=1` with `window.strengthAction` stubbed to the dual-layout status fixture, showing two panels. Gates: `uv run pytest tests/test_strength_viewer.py tests/test_selfplay.py tests/test_selfplay_callbacks.py tests/test_reparent_portable.py` (existing `tests/test_selfplay*.py` stay green), `uv run ruff check .`, `uv run mypy src bots --strict`, and the VW.1 frontend gates.

### Step VW.3: Flag a moment from the viewer into ES.10's findings

- **Status:** PENDING
- **Amendment (2026-12-05):** A flag from the viewer also records the game state needed to rebuild the moment as a scenario (map, game time, both sides' units and positions from the bot's own observation), saved beside the finding, so the flagged moment can become an SH.2 spec. Added Done-when: the saved state validates as a scenario spec (`scripts/scenario.py list --validate`). The operator's check of the Flag button is one extra row in VW.4's record when VW.4 runs after this step, or a dated addition to that record otherwise.
- **Type:** code
- **Issue:** #383
- **Files:** `src/selfplay_viewer/strength/host.py`, new `src/selfplay_viewer/strength/flags.py`, `frontend/src/components/StrengthViewer.tsx` + test, `tests/test_strength_viewer.py`
- **Depends on:** VW.1, ES.10, SH.1
- **Source:** [viewer-vw-steps-2026-11-16.md](../investigations/viewer-vw-steps-2026-11-16.md) §7 VW.3. Owned by lane evolve-demo.

- **Problem:** A behavior the operator sees in the viewer cannot be recorded as a finding the proposer will read.
- **Flags:** --reviewers code --isolation worktree --ui
- **Produces:** a Flag button (and `F` key while the page has focus) on each panel that freezes that seat's version and game time at the press, then takes class and note. Flags wait in the run's `flags-pending.jsonl` until the replay is final, then each is sent once as `uv run python scripts/scoreboard.py flag --version vN --replay PATH --game-time MM:SS --class C --note TEXT`. The panel shows "saved, waiting for replay", then "sent" or the command's error.
- **Done when:** a test drives the host's flag handler end to end with a temporary run and replay into the real ES.10 `flag` command and then the real `generate_pool` evidence builder (model call stubbed), and finds exactly one finding with the pressed seat's version, game time and replay in the evidence block. A flag pressed mid-match is not sent before the replay exists; a resend after restart sends nothing new for an already-sent flag; a failed command keeps the flag pending with the error shown. No `training.db` or scoreboard result row is written.

### Step VW.4: Operator acceptance of the strength viewer (single and dual)

- **Status:** PENDING
- **Type:** operator
- **Issue:** #384
- **Depends on:** VW.1, VW.2
- **Source:** [viewer-vw-steps-2026-11-16.md](../investigations/viewer-vw-steps-2026-11-16.md) §7 "Operator acceptance"; the Flag row moves to VW.3's own acceptance when VW.3 is released.

- **Problem:** The native window, display fit, DPI and audio behavior are only observable on the real Windows display.
- **Produces:** an operator pass or a list of issues found while watching, recorded in this step.
- **Done when:** on Windows SC2 with no other SC2 client open (no paid calls), each check below passes.

```powershell
powershell -File scripts/launch-strength-viewer.ps1 -CheckOnly
```

```powershell
powershell -File scripts/launch-strength-viewer.ps1 -Version v13 -Difficulty 3 -Race Terran -Map Simple64
```

```powershell
powershell -File scripts/launch-strength-viewer.ps1 -P1 v13 -P2 v0 -Map Simple64
```

| Check | What to look for |
|---|---|
| CheckOnly | Lists version, shim, prerequisites; starts no SC2 |
| Single match | Panel's state, army target and win probability change with what you see; Stop leaves the game normally and nothing else closes |
| Dual match | Both clients readable on the 3440×1440 display; each panel follows its own side; v0 plays past ~45 s (the old 98310 crash point); closing the window restores both clients and leaves no orphan SC2 |


<!-- autofix-applied: 2026-11-11 -->

**PPO**

### Step PPO.0: Measure rules against hybrid once and record PPO's disposition

- **Status:** PENDING
- **Problem:** Default games never consult the PPO policy, PPO-only play was a dead end, and no checkpoint has been measured against a fixed panel. The planned PPO spike needed about 1,800 training games, and its 120 evaluation games could only detect a gain of about 18 points.
- **Type:** operator
- **Issue:** not yet assigned
- **Files:** none authored; record in `docs/soak-test-runs/ppo-p1-<date>.md`
- **Produces:** the P1 measurement: v13 in rules mode against v13 in hybrid mode on the scoreboard (90 games, 15 per race per mode, VeryHard, on Windows, as two runs: `uv run python scripts/scoreboard.py run --versions v13 --decision-mode rules --difficulty 7 --races zerg,terran,protoss --games-per-race 15 --out data/scoreboard/ppo-p1-rules` and the same with `--decision-mode hybrid --model-path <checkpoint> --out data/scoreboard/ppo-p1-hybrid`, with the checkpoint named in the record), and a recorded disposition. It also records the operator's yes or no, with a one-line reason, on Jev's legal-moves graph as a control surface (T4).
- **Done when:** the record gives both rates with intervals and one of two dispositions: `hold` (the held PPO steps stay in the parked file) or `re-enter` (a PPO checkpoint becomes a candidate judged by GT.1 and GT.2 like any other). No PPO build phase is planned from this step (P1, 2026-12-05).
- **Depends on:** ES.4
- **Source:** [ppo-direction.md](../seeds/ppo-direction.md), [PPO design-space survey](../investigations/ppo-design-space-2026-11-16.md), [learning on one machine](../investigations/self-improve-2026-12-05/04-learning-on-one-machine.md)

**Docs**

### Step DOC.1: Bring the project instructions and lane table in line with this plan

- **Status:** PENDING
- **Problem:** `CLAUDE.md` still says "Next is ES.0", that ES.6–ES.13 are held, that evolve hardening is in progress and that the design is in "§17"; `.claude/rules/evolve.md` still says `EVO_AUTO` sweeps the whole index (fixed by EH.8); the lane table has no owner for the scenario, gate, candidate or tuner files, and it hands `src/orchestrator/scoreboard.py` to the evolve lane after ES.3 although five later steps edit it.
- **Type:** code
- **Issue:** not yet assigned
- **Flags:** --reviewers code
- **Files:** `CLAUDE.md` ("Current state", "Commands"), `.claude/rules/evolve.md`, `docs/lanes/README.md`, `docs/wiki/index.md`
- **Produces:** a "Current state" section of about 15 lines that points at §1 of this plan; a commands block without the deprecated `evolve --viewer` line; a corrected pre-launch rule; lane rows that give every new path in this plan exactly one owner (`scenarios/`, `scripts/scenario*.py`, `src/orchestrator/scenario.py`, `scripts/candidate.py`, `bots/c_*/`, `src/orchestrator/diagnose.py`, `scripts/diagnose.py`, `scripts/tune.py`) and say which lane holds `scoreboard.py` and `gate_stats.py` through GT.1, GT.2, ES.10 and TN.1.
- **Done when:** `grep -n -i "Next is ES.0\|EH.3-EH.10 remain\|§17\|master plan §8\|master plan §16" CLAUDE.md` prints nothing; every path named in a `Files:` bullet of this plan matches exactly one lane row or is listed as main-lane; `uv run pytest tests/test_repo_hygiene.py` passes.
- **Depends on:** none

## 5. Design: scoreboard, stages and gate

**Stages** (pre-registered; changed only by a recorded operator decision):

| Stage | Difficulty | Games per race | Pass rule (ties, timeouts and crashes count as losses) |
|---|---|---|---|
| 0 | VeryHard (7) | 10, for each anchor v0, v3, v7, v11, v12, v13 | none; measures and lists challengers |
| 1 | VeryHard (7) | 20 | overall ≥ 60% and every race ≥ 50% |
| 2 | CheatVision (8) | 20 | overall ≥ 50%, every race ≥ 40%, and VeryHard still ≥ 60% |
| 3 | CheatMoney (9) | 20 | overall ≥ 50% |
| 4 | CheatInsane (10) | 20 | overall ≥ 50% |
| 5 | beyond the built-in AI | — | a fixed panel of downloadable scripted bots (§6); not built yet |

**Gate protocol** (P3; numbers from the [noisy evaluation findings](../investigations/self-improve-2026-12-05/02-noisy-evaluation.md) §D3, computed there, not re-derived here):

| True change in win rate | −10 | −5 | 0 | +5 | +10 | +20 |
|---|---|---|---|---|---|---|
| Chance the two-look gate passes | 0.008 | 0.059 | 0.219 | 0.489 | 0.753 | 0.974 |
| Mean games used | 29 | 36 | 43 | 50 | 55 | 59 |

The weekly confirmation passes a no-better tree about 5% of the time and a 10-point-better one about 91%, in about 100–120 games. At about 50 games per candidate decision including reference upkeep, 3,000 games a week allows about 55 decisions. A 5-point gain cannot be detected one candidate at a time (400–870 games); small gains are found by the tuner's fitted model or by stacking.

**Where things run** (T1): the scenario suite, the gate, the confirmation and evolve's loop run headless on WSL Linux SC2 4.10. Stage scoreboards and the champion challenge run on the Windows build. Every row records substrate and build.

**Stores** (all gitignored under `data/`): `data/scoreboard/` (runs, reference, candidates by digest), `data/scenarios/`, `data/findings.jsonl`.

**Surfaces.** Scoreboard reports, gate verdicts, passers awaiting confirmation and scenario results are read from these files and the CLIs in this plan. The dashboard's evolve view is served from the frozen champion tree and is not extended here.

**Identifiers.** A scoreboard run's id is the name of its `--out` directory (`stage0`, `ppo-p1-rules`). A candidate's id is its digest (GT.1). An evolve run's id is the one evolve already writes to `data/evolve_run_state.json`.

**Terms.** *Bradley-Terry*: a rating model fitted once over all games, giving each version one strength number. *Sequential probability ratio test*: a test that checks after every game whether the results already favour one of two stated win rates, and stops as soon as they do. *Latin hypercube*: a way to draw settings so each setting's range is covered evenly. *Thompson sampling*: picking each option with the probability that it is the best, given the results so far. Decision IDs not defined in §2 (RD2, RD3, T4, T5, D12) are in the pre-slim master's register.

**Evolve flags** added by this plan (`--promote-scored`, `--gate panel`, `--cascade`) default off; a bare invocation stays byte-identical. They are armed in ES.12 and ES.13.

## 6. Not in this plan

Moved verbatim to the [parked file](../archived-plans/master_plan-parked-2026-12.md), each group with its re-entry trigger:

| Group | Steps | Why | Re-entry |
|---|---|---|---|
| Regrouped into Phase C | T.1, T.2.1, T.3, T.4, T.7–T.11 | Their text is evidence for CC.1–CC.4 | Already covered |
| Replaced | ES.9, EH.10 | The two-look gate and confirmation replace ES.9 (P3); ES.12 absorbs EH.10's checks | None |
| Rewritten here, old text on file | ES.7, ES.8, ES.11, ES.12, ES.13, PPO.0 | The master carries their current text under the same IDs and issues; `/repo-sync` must rewrite the bodies of #373, #374, #377, #378 and #379 and close #315 and #375 | — |
| Evidence layer | EI.0–EI.4, EI.6, EI.13 | Replay-based diagnosis (DX.1) is the diagnosis input; these served the mirror-match proposer | If ES.12 shows the proposer lacks per-game provenance |
| PPO track | M1, 6.1–6.3, E.0–E.5, ER.8, T.12 | Held under PPO.0's disposition | PPO.0 records `re-enter` |
| Evolution lines | EL.7, ER.5, ER.6, ER.7 | Parked until Stage 1 passes (T5) | Stage 1 passes |
| Diversification | K.1–K.5, G.1–G.4, H.0–H.5, I.1, J.1 | No near-term path; opponent variety comes from the built-in AI's builds and a later bot panel; the mini-game question is answered by Phase B | Stage 2 |
| Experts and pretraining | O.0–O.3, P.1 | Parked by D12 | Stage 1 passes |
| Process research | Q.0–Q.5, S.1, S.2, S.4 | Not bot work | Operator request |
| Dropped as duplicate or superseded | EI.5, EI.7–EI.12, EI.14, M2, E.6, 7.6, L.0–L.2, M.1, ER.9 | Scored-code capture, the snapshot tool or the viewer already cover them, or no consumer exists | None; text kept on file |
| Done | ES.14, VW.0, EH.3, EH.6–EH.9, BL.1 | Finished November 2026 | — |

Later options with no steps yet:

- **External opponent panel (Stage 5).** python-sc2 example bots, sharpy-sc2 dummies and the ares example bot run through the existing runner on WSL SC2 4.10, with AI Arena ladder maps. Source: [SC2 bot ecosystem findings](../investigations/self-improve-2026-12-05/03-sc2-bot-ecosystem.md).
- **Engage-or-retreat predictor.** Trained from a scenario "fight lab", replacing the supply-ratio rule; later the teacher for a narrow PPO role.
- **Deleting unused evolve code** (P5): revisit after Phase G.
- **A dashboard surface** for scoreboard, gate and scenario results, with its reader in `src/`, not in a frozen tree.

The complete pre-slim plan, including every section of decision history and migration provenance, is preserved byte for byte in [master_plan-pre-slim-2026-12-05.md](../archived-plans/master_plan-pre-slim-2026-12-05.md).

## 7. Tests, validation and safety

- Code steps keep their review flags, an integration test through the production caller, and tests that pin default behaviour. Re-measure the baseline on the actual worktree.
- Commands: `uv run pytest`, `uv run ruff check .`, `uv run mypy src bots --strict`, and `uv run mypy <script> --strict` for each new script (`scripts/evolve.py` has a pre-existing 3-error baseline). Frontend, where touched: `npm run test:run`, lint, typecheck, build.
- Offline proof never closes a live gate. A recorded negative result (`REJECT`, `TARGET-UNMET`, "no detectable effect") is a valid outcome and is not rerun on new games.
- Every new metric is calibrated before it is trusted: scenarios against ideal and stand-still controllers (SH.3), the report against all-win and all-loss fixtures (ES.3), the gate against a known-weak candidate (ES.12).
- One evolve, scoreboard or scenario run at a time per substrate; they share one pointer and the SC2 clients. Use `--generations 0` for soaks. Do not kill SC2 by hand.
- No autonomous merges and no recurring jobs are added by this plan.

## 8. Risks and open questions

| Item | Consequence | Mitigation or owner | Blocking |
|---|---|---|---|
| Scenario runtime and repeatability are estimates | The suite may be slower or flakier than planned | SH.3 measures both; its reassessment rule applies | Yes, for Phase C |
| A fixed seed may not make the built-in AI repeat its choices | "Sealed" means a fixed schedule, not identical games | Recorded per row; reports say so | No |
| Linux 4.10 replays may not parse or open on Windows | DX.1 and ES.11 lose their input on one substrate | DX.1's first check; ES.1's replay check | Yes, for DX.1 |
| The process-level shim for AI build and seed may not reach every frozen tree | Scoreboard rows lack build control for some versions | ES.2 build-time check on v0 and v13 | No |
| Scenario margins differ between 4.10 and the Windows build | A fix passes on WSL and misbehaves on Windows | Behaviour predicates with clear margins; Stage scoreboards on Windows | No |
| The built-in AI is a narrow target | The bot may overfit its builds | Explicit build rotation now; the external bot panel later | No |
| Hand fixes may not move the win rate | Phase C ends with a recorded failure | CC.5 records it; DX.1 then drives the next choice | No |
| 300 reference games cost about 3 hours per new champion | Fewer candidate decisions that week | Confirmation games seed the next reference | No |
| WSL environment drift since April | Runs fail | ES.1 | Yes, for SH.3, the reference runs and CC.5 |
| A worktree's WSL run may repoint the shared venv's editable install | Other WSL runs silently use the wrong checkout | SH.3's worktree check; a venv per worktree | Yes, for CC.1–CC.4 |
| Scenario maps may be missing on the WSL install | Specs fail to load there | SH.3; `list --validate` on the substrate | Yes, for SH.3 |

## 9. Quickstart and pointers

**Fresh session.** Read [CLAUDE.md](../../CLAUDE.md), the project rules it lists, and this file. Run `uv sync --extra dev`, then check `git status`, the branch and `bots/current/current.txt`. Pick a PENDING step whose `Depends on` steps are done; §3 gives the order. Re-derive every code anchor before editing. Windows SC2 lives at `C:\Program Files (x86)\StarCraft II\`; the WSL setup is in `.claude/rules/wsl-evolve.md` and ES.1 proves it. Operator and wait steps stop for the operator; code steps go through the normal build and review flow. No secrets are needed by any step in this plan.


- Seeds: [evolve-for-strength](../seeds/evolve-for-strength.md), [ppo-direction](../seeds/ppo-direction.md), [strength-viewer](../seeds/strength-viewer.md), [jev-harvest](../seeds/jev-harvest.md).
- Review and findings: [docs/investigations/self-improve-2026-12-05/](../investigations/self-improve-2026-12-05/).
- Lanes: [docs/lanes/README.md](../lanes/README.md). The lane table predates this restructure and needs new rows for the scenario and gate work.
- Estimates: [build-estimates.md](build-estimates.md) predates the 2026-11-11 reset and this restructure. Rebind after plan-wrap.
- Operator guides: `docs/operator/`, `docs/operator-gate-runbook.md`, `.claude/rules/wsl-evolve.md`, `.claude/rules/evolve.md`.
- Earlier source maps: [docs/plan-reconciliation/](../plan-reconciliation/).

## 10. Appendix

### Decision Inventory

Publication 2, 2026-12-05. P = operator pick, D = agent default (open to redline).

| ID | P/D | Choice | Status |
|---|---|---|---|
| P1 | P | Release the PPO-first hold; PPO.0 closes after its first measurement | stands |
| P2 | P | Scenario harness and hand-fixed core before further evolve runs | stands |
| P3 | P | Two-look panel gate plus weekly confirmation replace the 12-game panel rollback | stands |
| P4 | P | Slim master; parked, superseded and finished steps moved verbatim to the parked file | stands |
| P5 | P | Keep the unused lineage, population and fingerprint code for now | stands |
| SD1 | D | New step prefixes: SH (scenarios), GT (gate), CC (core fixes), DX (diagnosis), TN (tuner), DOC (docs) | stands |
| SD2 | D | Phase order A and B in parallel, then G, C, E, F | stands |
| SD3 | D | The scoreboard rotates the built-in AI's five named builds in a fixed order and sets the seed from the schedule index | stands |
| SD4 | D | Every candidate that reaches the gate is a tracked tree `bots/c_<slug>/` whose `VERSION` file is deleted on creation, removed on promotion or rejection. Evolve's per-proposal scratch trees stay under `bots/cand_*`; its combined candidate is `bots/c_evo-<run-id>/` | stands |
| SD5 | D | The fixed-settings change (CC.0) is not gated alone; it ships inside the first core candidate | stands |
| SD6 | D | The tactical bug steps are regrouped into four fixes (CC.1–CC.4); their original text moves to the parked file | stands |
| SD7 | D | GPL community libraries are not imported; their ideas are ported | stands |
| SD8 | D | The evidence-layer steps EI.0–EI.4, EI.6 and EI.13 move to the parked file with a re-entry trigger | stands |
| SD9 | D | The viewer steps VW.1, VW.2 and VW.4 stay as written; VW.3 is released and also saves the moment for a scenario | stands |
| SD10 | D | A stage `PASS` is provisional until a second run of the same size passes | stands |
| SD11 | D | The champion challenge rule (ES.5) is unchanged; it is the one promotion path outside GT.2 | stands |
| SD12 | D | Evolve in gate mode proposes three or four candidates per generation and never moves the pointer itself | stands |
| SD13 | D | The tuner (Phase F) takes the place of a PPO build phase for now | stands |
| SD14 | D | Sixteen steps are marked dropped as duplicate or superseded; their text stays in the parked file | stands |
| SD15 | D | The gate panel runs at Stage 1 difficulty (VeryHard) on headless WSL until Stage 1 passes | stands |
| SD16 | D | The evolve-hardening operator check (EH.10) is absorbed into the armed smoke (ES.12) | stands |
| SD17 | D | CC.1–CC.4 are code steps that run live scenarios on WSL from their worktree, in chunks under ten minutes | stands |
| SD18 | D | Gate, scoreboard and scenario results are read from files and CLIs; no dashboard work in this plan | stands |
| SD19 | D | A first step (DOC.1) updates CLAUDE.md, the evolve rule and the lane table | stands |
