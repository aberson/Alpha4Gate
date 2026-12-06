# Independent review, round 2 (delta only): a152b2d → 609866c

Scope: `git diff a152b2d 609866c -- docs/plans/master_plan.md` (292 changed lines). Line numbers refer to `docs/plans/master_plan.md` at 609866c (737 lines). Every new claim about the code was re-checked against the worktree, which is at 609866c. Read-only apart from this file.

**Tally.**
- Round-1 findings: 38 RESOLVED, 3 PARTLY, 0 OPEN.
- New defects introduced by the revision: 1 blocker, 6 significant gaps, 3 nice-to-haves.

## Round-1 status

| ID | Status | Check against the new text and the code |
|---|---|---|
| B1 | RESOLVED | 236: `candidate.py new` deletes the `VERSION` file that `snapshot_current` writes (`snapshot.py:244`), and launches candidates by package path. 241 DW5 adds `list_versions()` and `test_jev_policy.py`. Re-checked: no file in `bots/v13` reads `VERSION` (grep `"VERSION"` in `bots/v13/*.py` finds nothing), so deleting it does not break the tree |
| B2 | RESOLVED | 270-272: `.gitignore` negation, `Path(__file__).parent / "data" / "bot_settings.json"`, `git ls-files` check |
| B3 | RESOLVED | 447: known-weak check now runs `scoreboard.py gate` on a broken candidate and forbids `evolve_inject_one.py`. A tree that resigns at 60 s scores 0 wins, below `ceil(20·r)` for any r > 0, so `REJECT-EARLY` is reachable |
| B4 | RESOLVED | EH.10 removed and absorbed into ES.12. ES.12 now depends on CC.5 (448). Line 63 states that no evolve run happens before CC.5. New issue: ES.12's second launch, see NS4 |
| B5 | RESOLVED | ES.11 → ES.4; ES.10 → ES.3, DX.1, ES.7; ES.7 → ES.6, GT.2; VW.3 → VW.1, ES.10, SH.1. ES.11's body was rewritten. No dependency cycle (walked ES.12 → ES.10 → ES.7 → GT.2 → GT.1 → ES.3 → ES.2 and DX.1 → ES.4, ES.1) |
| B6 | RESOLVED | 493: `scenarios/macro/opening.json` is now produced by TN.3. Its pass rule introduces a new defect, see NS5 |
| S1 | RESOLVED | CC.3 names `fc6f458` and a retargeted `test_bot_bleeding.py`. Re-checked: `bots/v13/bot.py` still has the bleeding logic (`_bleeding_since`, 9 hits), so a retargeted copy can run against `c_core` |
| S2 | RESOLVED | 108: per-game `DATA_DIR`/`LOG_DIR`/`REPLAY_DIR` under `<run>/games/<index>/`, plus a two-game collision test. Shim timing is correctly stated: patch `sc2.player.Computer`/`sc2.main.run_game` before `bots.<v>.connection` is imported (`connection.py:10-12` binds them at import) |
| S3 | RESOLVED | 108: `ScoreboardRow` + `ROW_SCHEMA_VERSION` owned by ES.2. 271: `A4G_BOT_SETTINGS`, `bot_settings`, `bot_settings_sha256` as constants, with a literal-equality test |
| S4 | RESOLVED (ownership) | 239: `candidate_digest` is the one owner, excludes `VERSION`/`manifest.json`, and is disambiguated from `fingerprint.py`. Its file-set definition introduces a new blocker, see NB1 |
| S5 | RESOLVED (lifecycle stated) | 236, 254, SD4 722. The stated lifecycle creates two new contradictions, see NS1 and NS2 |
| S6 | RESOLVED | 253: `confirm` takes one tree; the producer combines |
| S7 | RESOLVED | 56-58 and 63 now match the per-step Depends lines |
| S8 | RESOLVED | DX.1 adds ES.1 and its own WSL replays (see NS6). ES.12 adds CC.5. ES.8 now reads "existing static and null-diff screens" |
| S9 | PARTLY | 261 gives the exact command, chunking and a worktree venv. SH.3 adds a Worktree row (219). Left: "run one scenario job at a time on the machine" (261) has no mechanism now that the Heads Up claim is gone. Two CC lanes cannot see each other's run. Name the claim, e.g. "claim `sc2-wsl` with `passing-notes card set ... --item scenario-run` and check cards first". The command itself has a new defect, see NS3 |
| S10 | PARTLY | SH.1 (181) now states isolation, rules mode, re-arming the override, and "two SC2 processes per run". Left: SH.3 still says "Expected 10–30 s" (216), which ignores two client launches per run. The 60 s reassessment trigger (222) may then fire on start-up cost alone. Suggest "Expected 20–45 s including two client launches; record launch time separately from play time" |
| S11 | RESOLVED | 393-395 match the new title and promotion through GT.2 |
| S12 | RESOLVED | EH.10 moved verbatim to the parked file (`parked:419`). §6 row "Replaced: ES.9, EH.10" |
| S13 | RESOLVED | §6 row "Rewritten here, old text on file". Old texts of ES.7, ES.8, ES.11, ES.12, ES.13 and PPO.0 are at `parked:470-554` |
| S14 | RESOLVED | 489 Problem matches `runner.py:544-555`. 495 asserts the one-hot is unchanged |
| M1 | PARTLY | DOC.1 (603-614) covers it. Left: the Done-when grep (612) checks `§17` but not `master plan §8`. CLAUDE.md lines 7 and 157 cite §8 for the Jev closure, and §8 of this plan is now "Risks". Add `\|master plan §8\|master plan §16` to the grep, or require "every `master plan §N` in CLAUDE.md resolves to the section it names" |
| M2 | RESOLVED | DOC.1 lane rows |
| M3 | RESOLVED | §5 "Surfaces", SD18, §6 later option |
| M4 | RESOLVED | SH.2 CI-safe validation test; GT.1 states candidate trees stay ruff/mypy clean |
| M5 | RESOLVED as worded, but my round-1 text was partly wrong | See NN1: `bots/v13/replay_parser.py` reads game logs, not replays |
| M6 | RESOLVED | VW.3 amendment folds the Flag check into VW.4's record |
| M7 | RESOLVED | TN.2 (483), TN.4 and PPO.0 (596) now say how the candidate or checkpoint is chosen |
| N1–N14 | RESOLVED (all 14) | Checked each: re-derive notes on ES.5/ES.6; §5 and RP8 (§2, line 41) references; VW.1; CC.0 defaults and the spelled-out diff; `Fraction` arithmetic and 20,000 trials; TN.4 power wording; PPO.0 reason line; P3 exception; risk row; `suite.json`; CC.4 variants; CC.5 end condition; DX.2/ES.13 checks; VW.3 validate |

## New findings

### Blockers

**NB1. `candidate_digest` hashes only *tracked* files, so it cannot verify promotion and gives every evolve candidate the same digest (lines 239, 254, 256 DW4, 393).**
- What the text says: 239: "a hash over the tree's tracked `*.py` files and tracked `data/*.json` files".
- Evidence (evolve candidates): ES.7 (393) and SD4 (722) put evolve candidates in untracked `bots/cand_<id>/`, and `.gitignore` has `/bots/cand_*/`. Their tracked file set is empty, so every evolve candidate hashes to the digest of the empty set. ES.7 then stores every candidate's files under one `candidates/<digest>/files/`, and pools all their games into one `games.jsonl`.
- Evidence (hand candidates): GT.2 `promote` (254) "snapshots the tree to the next version name, checks that the new version's digest equals the confirmed one". At that moment the new `bots/vN/` is uncommitted, and `promote` only prints the commit command. Its tracked set is empty, so the check either always fails (hand candidates) or passes vacuously (evolve candidates, empty = empty). That defeats D3 ("the promoted bytes are the scored bytes").
- Replacement for 239: "a hash over the files on disk under the tree that match `*.py` or `data/*.json`, excluding `VERSION`, `manifest.json` and every path the repo's `.gitignore` rules ignore under `bots/*/data/` except the negated config files (so `bot_settings.json`, `hyperparams.json` and `reward_rules.json` count; `training.db`, checkpoints and logs do not). Tracked status is never consulted."
- Add to GT.2 DW4: "...including for an untracked tree under `bots/cand_*` and before the promote commit exists; a test asserts two different untracked trees get different digests."

### Significant gaps

**NS1. Removing `c_core` on promotion or rejection contradicts CC.5's repeated gating and strands Phase F (lines 236, 254, 330-331, 471, 483).**
- Evidence:
  - CC.5 (330) gates `bots/c_core` "after CC.1 and again after each later CC step lands". If the CC.1-only tree passes `confirm`, `promote` (254) does `git rm -r bots/c_core` while CC.2–CC.4 still build in `bots/c_core/` (261).
  - If it is rejected, `candidate.py drop` (236) removes it after the record is filed, with the same effect.
  - If CC.5 ends "recorded as failed", the champion stays v13, which has no settings loader. TN.1's `screen` (471), which passes `A4G_BOT_SETTINGS`, and TN.2's `candidate.py new tune --from <champion>` (483) would then change nothing: v13 ignores the variable and rolls at random (`bot.py:251`).
- Replacement for CC.5 Produces: "Gate verdicts on intermediate `c_core` trees are recorded only; only the tree containing CC.1–CC.4 goes to `confirm` and `promote`. `c_core` is not dropped before CC.5 ends."
- Add to TN.1 Depends and Produces: "The screened tree contains CC.0's settings loader: the promoted champion if CC.5 promoted, otherwise `candidate.py new tune --from c_core` made before `c_core` is dropped."

**NS2. ES.7's untracked `bots/cand_<id>/` candidate cannot survive until the weekly confirmation, and cannot be promoted as `promote` is written (lines 393, 254, 722).**
- Evidence:
  - Evolve deletes every `bots/cand_*` at start-up whenever `--concurrency > 1`: `_cleanup_stale_round_files` in `scripts/evolve.py:2970-2981`, called at `:4423`. So a passer waiting days for GT.2 is wiped by the next evolve run.
  - `promote` (254) removes the candidate with `git rm -r bots/c_<slug>`, which fails on an untracked `cand_` path.
  - `snapshot_current` writes `VERSION` into `cand_` trees too (`snapshot.py:244`), so while one persists `registry.list_versions()` lists it and `tests/test_jev_policy.py:1636` fails. B1's fix covers only `c_*`.
- Replacement for 393: "...into one candidate tree created with `scripts/candidate.py new evo-<run-id> --from <parent>` (tracked `bots/c_evo-<run-id>/`, `VERSION` removed), never a `cand_*` scratch tree."
- Update SD4 to match, and make `promote` remove the tree by whichever path created it.

**NS3. The Phase C command breaks in PowerShell: `$HOME` is expanded by PowerShell, not bash (line 261; TN.3 at 495 reuses it).**
- What the text says: `wsl -d Ubuntu-22.04 --cd "<worktree>" -- bash -lc "UV_PROJECT_ENVIRONMENT=$HOME/venv-a4g-core uv run ..."` is "from the PowerShell tool".
- Evidence: in a PowerShell double-quoted string `$HOME` expands to `C:\Users\<user>`. bash then receives `UV_PROJECT_ENVIRONMENT=C:\Users\<user>/venv-a4g-core`, strips the backslashes to a relative `C:Users<user>/venv-a4g-core`, and puts the venv under the worktree on `/mnt/c`. That is exactly the DrvFS venv that `wsl-evolve.md` rule 3 says crashes `uv sync`. ES.1's commands avoid `$`, so this is new.
- Replacement: `... -- bash -lc 'UV_PROJECT_ENVIRONMENT=$HOME/venv-a4g-core uv run python scripts/scenario.py run --version c_core --spec <spec> --concurrency 4 --out data/scenarios/<step>'`, with single quotes so bash expands `$HOME`. Or escape it as `` `$HOME `` inside the double quotes.

**NS4. ES.12's second launch does not name its flags, so it runs the default mirror gate and can promote (line 445).**
- What the text says: "A second, short launch with `-Generations 1` ends at its generation boundary".
- Evidence: without `-EvolveArgs`, evolve uses today's mirror gate and stack-apply, whose `[evo-auto]` promote commit (`scripts/evolve.py:1947`) moves the pointer. That breaks ES.12's own Pointer and Commits rows and P3.
- Replacement: "A second, short launch with `-Generations 1 -EvolveArgs \"<the same flags>\"` ends at its generation boundary with the generations stop reason (EH.6)."

**NS5. TN.3's macro pass rule reads the bot's own state, which SH.1's harness forbids and does not log (lines 181, 493).**
- What the text says: the rule is "the build sequencer reaches its last step ... with no step blocked for more than 30 game-seconds", and the spec is "own side only".
- Evidence: SH.1 (181) says "Predicates read that log, never the bot's own claims". The log holds per-unit order type, target, health, position and cooldown, with no sequencer index. A SH.1 spec "names ... both sides' units" and runs a second scripted bot.
- Replacement: "pass rule: every structure and unit the opening's last step requires exists, per the unit log, by a stated game time, and no 30-game-second window passes with idle production while resources exceed the next step's cost. The opponent is the idle controller with one unit; SH.1's schema allows that."

**NS6. DX.1, a code step, now plays live WSL games in its Done-when, outside the Phase C run rules (line 356).**
- What the text says: "five from a 5-game WSL scoreboard run made for this check".
- Evidence: DX.1 is `Type: code`, `--isolation worktree`. The worktree venv, chunking and one-job-at-a-time rules (261) are stated only for CC.1–CC.4. Its Depends (ES.4, ES.1) do not include any step that produces WSL scoreboard replays.
- Replacement: "five WSL replays from the first GT.1 `reference` run (CC.5), which saves every game's replay (ES.2)", with Depends "ES.4, CC.5". Or move the 5-game run into ES.1's operator checklist as a sixth row.

### Nice-to-haves

**NN1. The `replay_parser.py` claim is misleading (line 355).**
- What the text says: "The step first checks whether the existing `bots/v13/replay_parser.py` approach and `mpyq` ... are enough".
- Evidence: `replay_parser.py:72-80` defines `parse_replay_from_log(log_path)` over `game_*.jsonl` logs. Its docstring says binary SC2Replay parsing "requires the SC2 client or specialized" tools. It does not read replays, and the logs lack enemy data (§1, line 18). `mpyq` only unpacks the MPQ archive; event decoding needs `s2protocol` or `sc2reader`. This corrects my own round-1 M5.
- Replacement: "`mpyq` (locked through burnysc2) unpacks replays but does not decode events; `bots/v13/replay_parser.py` reads game logs only. Add `s2protocol` (or `sc2reader`) with the reason recorded."

**NN2. ES.12's known-weak check has the operator hand-edit code (line 447).** It says "then a one-line edit that makes it resign at 60 game-seconds". This conflicts with the rule that `Type: operator` steps produce no code (`plan-and-issue-flow.md`), even though the tree is dropped afterwards. Add a fixture option to GT.1, e.g. `candidate.py new weak --from <champion> --fixture resign-at=60` with a unit test, and have ES.12 call it.

**NN3. PPO.0's command shows only the hybrid half (line 596).** "90 games, 15 per race per mode" needs two runs, but only `--decision-mode hybrid` is shown, and `--difficulty`, `--races` and `--games-per-race` are omitted. Add the rules-mode run, or one `--versions v13` invocation per mode, with `--difficulty 7 --races zerg,terran,protoss --games-per-race 15`.
