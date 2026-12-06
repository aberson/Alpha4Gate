# Independent review: slim master plan (2026-12-05)

Reviewed: `docs/plans/master_plan.md` (762 lines, HEAD a152b2d, branch plan/slim-master-20261205). Read-only review: no games, no edits to the plan, no sub-agents. burnysc2 7.1.3 read from the main checkout `.venv`.

**Verdict (five lines)**
1. NOT dispatch-ready. 6 blockers, 14 significant gaps, 7 missing items, 14 nice-to-haves.
2. The new candidate-tree mechanism (GT.1/CC.0) rests on a false claim: `snapshot_current` always writes a `VERSION` file. Separately, CC.0's settings file would be gitignored.
3. Operator decisions P2/P3 are not enforced by the Depends lines. EH.10 can run an armed, auto-promoting mirror-gate evolve before Phase C exists.
4. Six carried-over Depends bullets contradict their own 2026-12-05 amendments. A build pipeline reads the bullet, and one stale bullet creates a phase-level cycle (ES.11 → ES.10 → Phase C).
5. Two artifacts that the new Done-when lines rely on do not exist and are produced by no step: the known-weak injection path (ES.12) and the "SH.1 macro scenario" (TN.3).

---

## Claim-by-claim check (task item 1)

| Claim (plan line) | Verdict | Evidence |
|---|---|---|
| `snapshot_current(..., update_pointer=False)` exists (233) | CONFIRMED | `src/orchestrator/snapshot.py:183-188` keyword-only `update_pointer: bool = True`; pointer write gated at `:268-270` |
| Candidate `bots/c_<slug>/` imports under its own package name (233, 238 DW5) | CONFIRMED | `_rewrite_imports(target_dir, source_version, new_name)` at `snapshot.py:240`; regex `\bbots\.{old}\b` → `bots.{new}` over every `.py` (`:168-180`). `bots.v13` → `bots.c_core` is a valid package path |
| "The tree has no `VERSION` file, so version discovery ignores it" (233, SD4 751) | **WRONG** | `snapshot.py:243-244` `(target_dir / "VERSION").write_text(new_name ...)` runs unconditionally. Discovery is `registry.py:70` `if (child / "VERSION").is_file()`. See B1 |
| Version discovery ignores a tree without `VERSION` | CONFIRMED | `src/orchestrator/registry.py:55-73` |
| `.gitignore` does not reject a tracked `bots/c_core/` | CONFIRMED for code, **WRONG for CC.0's settings file** | Only `/bots/cand_*/` is ignored as a tree. But `/bots/*/data/**` is ignored, with negations only for `hyperparams.json`, `reward_rules.json`, `build_orders/*.json` and `reward_rules.pre-phase-d-*.json`. So `bots/c_core/data/bot_settings.json` (CC.0, 267) is ignored. See B2 |
| `scripts/check_sandbox.py` / pre-commit reject `bots/c_core/` | CONFIRMED: no rejection | `.pre-commit-config.yaml` runs `check_sandbox.py` always. Without `EVO_AUTO`/`ADVISED_AUTO` set it does not restrict paths. Under `EVO_AUTO` any `bots/` path is allowed (`check_sandbox.py:70-73`) |
| `tests/test_repo_hygiene.py` | CONFIRMED: no effect | It scans `git ls-files` for home-path identity only (`:88`, regexes `:30-39`). A clean v13 copy stays clean |
| Other tests that would reject the tree | **Found** | `tests/test_jev_policy.py:1633-1636` asserts `all(re.fullmatch(r"v\d+", v) for v in registry.list_versions())` against the real repo. It fails if `c_core` carries `VERSION` |
| `mypy src bots --strict` | CONFIRMED: it covers the tree | CLI paths override `[tool.mypy] packages` (`pyproject.toml:97`). CI runs it (`.github/workflows/linux-tests.yml:52`). A v13 copy should pass. ruff also covers it, because only `bots/cand_*` is excluded (`pyproject.toml:88`) |
| `bots/v13/bot.py:251` builds `ArmyCoherenceManager()` with no seed (16) | CONFIRMED | `bot.py:251`; `army_coherence.py:47-48` `random.Random(seed)` with `seed=None` |
| "ten ... numbers" (16, 263) | CONFIRMED | 8 floats + `max_defenses` int + `retreat_to_staging` bool (`army_coherence.py:51-66`) |
| v13's game log records the rolled values (106) | CONFIRMED, with a location caveat | `bot.py:542-545` puts `entry["coherence_params"] = get_params_dict()` on the first observation and sends it to `GameLogger`. The log dir is `LOG_DIR` (default cwd `logs/`, `config.py:57`), not `DATA_DIR`. See S2 |
| `Alpha4GateBot._maybe_resign` (179) | CONFIRMED | `bots/v13/bot.py:657`, called from `on_step` at `:397`. v0 has it too |
| "existing command-override path" can pin the strategic state (179) | CONFIRMED, with caveats | `DecisionEngine.set_command_override(state, source, duration=120.0)` (`decision_engine.py:195-206`) takes priority in `evaluate` (`:218-225`). The override expires after `duration` game-seconds. In hybrid mode the neural override (`bot.py:386-388`) replaces it. Executor reaches it only for DEFEND/ATTACK (`commands/executor.py:356-367`). Present in v0 |
| `bots/v13/connection.py:93` builds `Computer(opponent_race, difficulty)` (106) | CONFIRMED | `connection.py:93`. Identical in v0, v3, v7, v11, v12 and v13 (grep count 1 each) |
| A process-level shim can supply `ai_build`/`random_seed` without editing a frozen tree (106) | CONFIRMED feasible, with conditions | `sc2/player.py:80-83` `Computer(race, difficulty, ai_build=AIBuild.RandomBuild)`. `sc2/main.py:473-481` `run_game(..., random_seed=None, ...)` is passed through to `_host_game` (`:345`, `:359`) and `create_game` (`:326`). `AIBuild` = RandomBuild, Rush, Timing, Power, Macro, Air (`data.pyi:45-51`), so the five named builds exist. Condition: `connection.py:10-12` binds `run_game`/`Computer` by `from ... import` at import time. The shim must therefore patch `sc2.main.run_game` and `sc2.player.Computer` **before** `bots.<v>.connection` is imported, or patch the `bots.<v>.connection` module attributes afterwards. Patching `sc2.main` after import has no effect. No tree passes `random_seed` today (grep count 0), so no duplicate-kwarg risk |
| ES.2 anchors `runner.py:307`, `:482-490`, `connection.py:46` | CONFIRMED | `_run_single_game` at `runner.py:307`. The `--batch` path builds `Alpha4GateBot` without `decision_mode` (`:482-490`). `run_bot` at `connection.py:46` defaults `opponent_race=Race.Random` |
| Evolve flags `--screen-null-diff`, `--refresh-dedup`, `--budget-fit` exist (483) | CONFIRMED | Present in the `scripts/evolve.py` argument strings |
| `--promote-scored`, `--gate`, `--cascade` are new | CONFIRMED absent today | Same grep |
| `scripts/evolve_inject_one.py` can inject a known-weak candidate that is "rejected at look 1" (496) | **WRONG** | Docstring `:1-14`: it picks a title from `data/evolve_favorites.json`, **bypasses fitness**, runs `_stack_apply_and_promote` with an `[evo-auto]` commit, then a mirror regression eval. No gate, no look 1. It promotes and moves the pointer. See B3 |
| `launch-evolve.ps1` has `-Hours`, `-Generations` (378) | CONFIRMED | `[double]$Hours = 4`, `[int]$Generations = 0` (`launch-evolve.ps1:48-54`), so `-Hours 0.75` is valid. `-EvolveArgs` is absent (added by ES.6) |
| Commit `c5bd90d` (305) | **WRONG / unresolvable** | `git cat-file -t c5bd90d` → `fatal: Not a valid object name`. The reactive T.2 fix in this history is `fc6f458` ("fix: T.2 low-ground bleeding"; touches `bots/v0/bot.py`, `tests/test_bot_bleeding.py`) |
| `52f1afd` (111) | CONFIRMED | `git cat-file -t 52f1afd` → commit |
| "no `build_orders.json` exists" (538) | CONFIRMED literally, misleading in substance | No `build_orders.json` exists. `runner.py:546-555` falls back to `default_4gate`. But tracked `bots/v13/data/build_orders/{4-gate-aggression,robo-colossus,_schema}.json` exist and feed the PPO feature one-hot (`learning/features.py:143-160`) and `build_order_reward.py`. See S14 |
| SH.1 debug calls exist in burnysc2 7.1.3 (179) | CONFIRMED (on `self.client`) | `client.py:379` `debug_create_unit`, `:409` `debug_kill_unit`, `:678` `debug_set_unit_value`, `:736` `debug_all_resources`, `:764` `debug_fast_build` |
| Maps Simple64/96/128 exist | CONFIRMED on Windows; UNVERIFIABLE on WSL | `C:\Program Files (x86)\StarCraft II\Maps\Simple{64,96,128}.SC2Map` present. The WSL `~/StarCraftII/Maps` contents, and any scenario-specific or ramp maps for 4.10, cannot be checked from here |
| `_restore_pointer` (158) | CONFIRMED | `src/orchestrator/evolve.py:374` |
| ES.7 anchor `evolve.py:675-681` (386) | CONFIRMED | Scratch `_safe_rmtree(cand_dir)` in `finally` |
| ES.4 amendment "±64 Elo at 30 games" (135) | CONFIRMED (arithmetic) | SE(p=0.4, n=30)=0.089. 173.7·0.089/0.24 ≈ 64 |
| GT.1 DW1 thresholds at r=0.40 (238) | CONFIRMED | `ceil(20·0.4)=8`, `ceil(60·0.45)=27` (Python prints 8.0/27.0) |
| Self-play saves no replays (18) | CONFIRMED | No `save_replay` in `src/orchestrator/selfplay.py`. This matters for DX.1 (S8) |

---

## Blockers

**B1. Candidate trees do carry a `VERSION` file, which breaks discovery claims and one existing test (lines 233, 238, 751).**
- Evidence: `snapshot.py:243-244` writes `VERSION` unconditionally, and `registry.py:70` lists any dir with `VERSION`. So `candidate.py new` as specified puts `c_core` into `list_versions()`. Then:
  - `tests/test_jev_policy.py:1636` (`all(re.fullmatch(r"v\d+", v) ...)`) fails;
  - `/api/versions` and the Models tab show it;
  - `snapshot._next_version_name` still works, because it ignores non-`vN` names.
- If `candidate.py` deletes `VERSION` instead, `selfplay._validate_versions` (`src/orchestrator/selfplay.py:241-249`) rejects the tree, and so do `baselines.py:253` and `lineages.py:333`. So the tree can never be used in a head-to-head or as a baseline.
- Fix (GT.1 Produces, replace the first bullet's last two sentences): "`candidate.py new` calls `snapshot_current(name=\"c_<slug>\", source=<version>, update_pointer=False)` and then deletes the `VERSION` file that `snapshot_current` writes (`snapshot.py:244`), so `registry.list_versions()` never lists a candidate. The scoreboard worker launches a candidate by package path (`bots.c_<slug>`), never through `selfplay._validate_versions`."
- Add to GT.1 Done-when (5): "...and `registry.list_versions()` does not contain `c_<slug>`; `tests/test_jev_policy.py::test_legacy_registry_ignores_jev_family` stays green with a candidate tree present."

**B2. CC.0's settings file would be gitignored and resolved against the wrong tree (lines 267-268).**
- Evidence (gitignore): `.gitignore` has `/bots/*/data/**` with negations only for `hyperparams.json`, `reward_rules.json`, `build_orders/*.json` and `reward_rules.pre-phase-d-*.json`. So `bots/c_core/data/bot_settings.json` is ignored and the tracked candidate would ship without its settings.
- Evidence (resolution): "defaulting to the tree's own `data/bot_settings.json`" cannot go through `get_data_dir()`. That function reads the pointer (`registry.py:130-151`, `config.py:67-70`) and resolves to `bots/v13/data`. The scoreboard worker also overrides `DATA_DIR` with an isolated run dir (ES.2, 112).
- Fix:
  - Add `.gitignore` (main-lane owned) to CC.0 Files with `!/bots/*/data/bot_settings.json`.
  - Reword Produces: "...defaulting to `Path(__file__).parent / \"data\" / \"bot_settings.json\"` (never `get_data_dir()`/`DATA_DIR`, which resolve to the pointer's tree or the run dir)."
  - Add to Done-when: "`git ls-files bots/c_core/data/bot_settings.json` prints the path."

**B3. ES.12's known-weak check cannot pass and would move the pointer (line 496, also 493).**
- Evidence: `scripts/evolve_inject_one.py:1-14` runs stack-apply, the `[evo-auto]` commit and the mirror regression, bypassing fitness. Its candidate source is a favorite title in `data/evolve_favorites.json`. No step lists `evolve_inject_one.py` in Files, and none adds a gate path to it. Running it promotes, which contradicts the "Pointer unchanged" row (493) and P3.
- Fix: replace the Known-weak row with "A deliberately broken candidate (`scripts/candidate.py new weak --from <champion>` with a one-line edit that makes it resign at 60 s) is judged with `scripts/scoreboard.py gate --candidate bots/c_weak --incumbent <champion> --stage 1` and returns `REJECT-EARLY`, with look-1 counts logged (RD3)."
- Alternatively, add `scripts/evolve_inject_one.py` (`--gate panel` support, no commit) to ES.8 Files with a Done-when test.

**B4. P2 and P3 are not enforced: an armed mirror-gate evolve run can happen before Phase C (lines 57, 62, 380, 429, 445).**
- Evidence:
  - §3 says Phase E depends on Phase C. But no Phase E step depends on any CC step: DX.1 → ES.4; ES.6 → EH.9 (done); ES.10 → ES.3 (+DX.1); ES.7 → ES.6.
  - EH.10 depends only on EH.3/6/7/9 (done) and ES.6. Its runbook launches `.\scripts\launch-evolve.ps1 -Hours 1 -Generations 0` (445) with evolve's default mirror gate. That path promotes with `[evo-auto]` commits (`scripts/evolve.py:1777-1783`).
  - So EH.10 can run, and can promote unconfirmed, right after ES.6. That violates P2 ("hand-fixed core come before any further evolve run") and P3 ("Nothing is promoted unconfirmed").
- Fix:
  - EH.10 Depends: "EH.3, EH.6, EH.7, EH.9, ES.6, ES.8, CC.5".
  - Replace its launch line with `.\scripts\launch-evolve.ps1 -Hours 1 -Generations 2 -EvolveArgs "--gate panel"`.
  - Add "Depends on CC.5" (or "Phase C complete") to ES.6, ES.7, DX.1 and ES.10. Otherwise reword §3 line 57 to "Phase E code steps may build in parallel; no evolve run (EH.10, ES.12, ES.13) before CC.5."

**B5. Stale Depends bullets contradict their own amendments, and one creates a phase-level cycle (lines 341, 368, 393, 595).**
- Evidence:
  - ES.11 amendment (334): "Depends on ES.4 only". Bullet (341): "ES.4, ES.10". ES.11 sits in Phase C (56), while ES.10 is in Phase E, which depends on Phase C (57). That is a cycle at phase level.
  - ES.10 amendment (360): "ES.3 and DX.1 (the former dependency on ES.9 is removed)". Bullet (368): "ES.3, ES.9". ES.9 is replaced and parked (685).
  - ES.7 amendment (385): "Depends on ES.6 and GT.2". Bullet (393): "ES.6".
  - VW.3 amendment (591): "VW.1, ES.10 and SH.1; VW.2 is no longer required". Bullet (595): "VW.1, VW.2, ES.10".
- `/build-phase` and `/repo-sync` read the Depends bullet, not prose.
- Fix: rewrite the four bullets to:
  - ES.11 "ES.4";
  - ES.10 "ES.3, DX.1, ES.7" (ES.7 because the amendment consumes archived candidates);
  - ES.7 "ES.6, GT.2";
  - VW.3 "VW.1, ES.10, SH.1".
- Delete the superseded clauses. Also rewrite ES.11's Produces and Done-when (339-340), which still promise "a disposition for every T step" and "Reproducing T steps stay PENDING ... the others are retired in this plan". The T steps are no longer in this plan (684).

**B6. TN.3's Done-when needs an artifact that no step produces (line 544).**
- Evidence: "each opening runs to its last step in the SH.1 harness macro scenario". SH.1 builds the harness (178). SH.2 writes tactical specs only (190-191). No step writes a macro or opening spec.
- Fix: add to TN.3 Files "new `scenarios/macro/opening.json` (spec: own side only, `debug_all_resources` off, pass rule = build sequencer reaches its last step by a stated game time with no step blocked for > 30 s)". Replace "without a stall" with that predicate.

## Significant gaps

**S1. CC.3 names an unresolvable commit and a check that never touches `bots/c_core` (line 305).**
- Evidence: `git cat-file -t c5bd90d` gives fatal. The fix is `fc6f458`, whose test `tests/test_bot_bleeding.py:16` imports `bots.v0.bot`.
- Fix: "the reactive bleeding fix (`fc6f458`, originally tagged c5bd90d/#138) still behaves: a copy of `tests/test_bot_bleeding.py` retargeted to `bots.c_core` passes."

**S2. ES.2 isolates only `DATA_DIR`; logs and replays collide under `--concurrency` (lines 106, 112).**
- Evidence:
  - `config.py:57-58` takes `LOG_DIR`/`REPLAY_DIR` from env, defaulting to cwd `logs`/`replays`.
  - Replay name `game_<map>_<YYYYMMDDTHHMMSS>` has one-second resolution (`connection.py:41-43`).
  - Game log `game_<ts>.jsonl` also has one-second resolution (`logger.py:46-47`).
  - Two parallel games on the same map in the same second overwrite each other's replay. The amendment's "copy the coherence values from the game log" needs the per-game log.
- Fix: Produces should read "sets isolated `DATA_DIR`, `LOG_DIR` and `REPLAY_DIR` under `<run>/games/<schedule-index>/`, and reads `coherence_params` from that game's `GameLogger.log_path`". Add a Done-when test with two concurrent stubbed games on one map.

**S3. The scoreboard row and the bot-settings interface have no single named owner (lines 106, 112, 236, 268, 520).**
- Evidence: row fields are added by ES.2, the ES.2 amendment (build, seed, seat, settings), GT.1 (fingerprint), CC.0 (settings values and hash "picked up" from the game log) and TN.1 (per-game settings file). They are read by ES.3, DX.1, ES.10 and TN.1. CC.0 does not name its environment variable, yet TN.1's worker must set it per game. ES.2 has no per-game environment hook.
- Fix:
  - ES.2 owns `ScoreboardRow` (dataclass plus `ROW_SCHEMA_VERSION`) in `src/orchestrator/scoreboard.py`. Every later step extends that one definition, with a regression test using `is` per `code-quality.md`.
  - CC.0 names the variable (e.g. `A4G_BOT_SETTINGS`) and the game-log key (`bot_settings` + `bot_settings_sha256`).
  - Because RD1 forbids `src/orchestrator` importing `bots.*`, put the constant in `orchestrator`, and add a test asserting the tree's literal equals it.
  - ES.2's worker gains a per-game `env` field in the schedule.

**S4. "Candidate fingerprint" has three meanings and no owner (lines 236, 251, 253, 385).**
- Evidence:
  - GT.1 uses a whole-tree file hash.
  - ES.7 stores "changed files" (a patch) at the **same** path `data/scoreboard/candidates/<fingerprint>/` that GT.1 uses for pooled game rows.
  - GT.2 compares the promoted tree to the confirmed one, but `snapshot_current` rewrites `manifest.json` (fresh `git_sha`, `timestamp`) and `VERSION` (`snapshot.py:243-260`).
  - The name collides with `src/orchestrator/fingerprint.py` (EL.3 behavioural win-rate vector, kept by P5) and `Manifest.fingerprint`.
  - A re-proposed identical patch on a different parent yields a different whole-tree hash, so ES.7's "adds games to the same record" claim fails.
- Fix: GT.1 adds `candidate_digest(tree) -> str` in `src/orchestrator/scoreboard.py` (name chosen to avoid "fingerprint"). Its file set is the tracked `*.py` plus `data/*.json`, excluding `VERSION`, `manifest.json` and the runtime `data/**`, with `bots.<name>` tokens normalized. ES.7 and GT.2 import it. Under `candidates/<digest>/`, rows go in `games.jsonl` and ES.7 files in `files/`. Drop the "same record across parents" claim, or key by parent digest + patch digest.

**S5. Candidate-tree lifecycle is undefined (lines 233, 251, 385).**
- Questions left open:
  - After `promote`, or after `REJECT`/failed confirmation, is `bots/c_core` deleted, kept or archived?
  - CC.0–CC.4 tests import `bots.c_core.*`. They break if the tree is deleted at promotion; they keep inflating mypy/ruff/CI (`linux-tests.yml:52`) and the wheel (`pyproject.toml:66` packages `bots`) if it is kept.
  - ES.7's amendment has evolve writing candidate trees. Are those tracked too?
- Fix: GT.2 Produces should read "`promote` ... then `git rm -r bots/c_<slug>` and retargets the candidate's tests to the new `bots/vN` in the same commit; rejected candidates are removed by `scripts/candidate.py drop <slug>` after their record is filed; evolve candidates stay untracked under `bots/cand_*`."

**S6. GT.2 "at most four are combined into one tree" (line 250) has no mechanism, tool or owner.** Merging four candidate trees can conflict. Fix: specify `scripts/candidate.py combine <slug> --from c_a,c_b,...`, which applies each candidate's diff against the common parent in gate-rank order and benches a conflicting one (same rule as ES.7). Add a Done-when test.

**S7. The §3 phase table disagrees with the Depends bullets (lines 56, 58, 62).**
- Evidence:
  - "Phase C must not start before SH.3 and GT.2". But CC.0 depends only on GT.1 (270), CC.1/CC.2 on CC.0 and SH.3 (no GT.2), and CC.4 on CC.1.
  - Phase F row says GT.2 and CC.0, but TN.1 depends on GT.1 and CC.0 (522).
- Fix: reword line 62 to "CC.0–CC.4 need GT.1 (for `candidate.py`) and SH.3; CC.5 needs GT.2". Change the Phase F row to "GT.1, CC.0 (TN.2: CC.5)".

**S8. Steps use outputs of steps they do not depend on.**
- DX.1 (354) needs "five real replays (from ES.1 on Linux 4.10 ...)". DX.1 does not depend on ES.1, and ES.1 produces at most **one** Linux replay, because self-play saves none.
- ES.12 (481) needs "an incumbent reference of at least 300 games", which is first produced in CC.5 (328). ES.12 does not depend on CC.5.
- ES.8 Produces (406) uses "the cheap checks (DX.2)", but DX.2 depends on ES.8 (420): a forward reference.
- Fix:
  - DX.1: "Depends on ES.4, ES.1; Linux replays come from the first GT.1 `reference` run (CC.5) or a 5-game WSL scoreboard run".
  - ES.12: add CC.5.
  - ES.8: "survives the existing static and null-diff screens (DX.2 adds tiers later)".

**S9. CC.1–CC.4 and TN.3 are `Type: code` with live WSL-SC2 Done-when. As written, that is not reliably workable for an unattended build agent here.**
- Evidence:
  - The substrate is unproven until ES.1 (73), and CC.1/CC.2 reach ES.1 only via SH.3.
  - Every WSL command in the plan uses `--cd "$env:USERPROFILE\dev\Alpha4Gate"` (205-208), the main checkout. A `--isolation worktree` agent's `bots/c_core` edits are not there.
  - The ext4 venv is shared (`UV_PROJECT_ENVIRONMENT=$HOME/venv-alpha4gate-linux`, `wsl-evolve.md` §2). `uv run` from another project root re-syncs that one venv. Likely, verify: this repoints its editable install of `orchestrator`/`bots` for every other WSL run.
  - `wsl` must go through the PowerShell tool, not Git Bash (`wsl-evolve.md` "WSL → script execution"; workspace rule).
  - The background-shell reaper kills runs over 10 minutes (workspace memory).
  - §7 line 709 allows one scenario run per substrate, so parallel CC lanes serialize.
  - CC.1's debug game "against Terran VeryHard" names no substrate.
  - "Claim it through Heads Up" (258): Heads Up availability for this project is UNVERIFIABLE from here.
- Fix (either):
  - (a) Split each into CC.n (code; predicates and fixtures, stubbed worker) plus CC.n-verify (`Type: wait`, a scenario run on WSL with the exact command `--cd <worktree path>` and a per-worktree `UV_PROJECT_ENVIRONMENT=$HOME/venv-a4g-<slug>`).
  - (b) Keep them as code, but make the Done-when state that exact command, a < 10-minute chunking rule, and "ES.1 recorded green" as a Depends.

**S10. SH.1 does not require state isolation, and its runtime estimate ignores two-process games (lines 178-180, 214).**
- Evidence:
  - Nothing requires isolated `DATA_DIR`/`LOG_DIR`/`REPLAY_DIR` or a `training.db`-untouched assertion. ES.2 has these (113 DW2). Done-when (5) `git diff --stat -- bots/` cannot see untracked `training.db` writes.
  - A "second scripted burnysc2 bot" opponent means a Bot-vs-Bot game, which is two SC2 processes per scenario, so `--concurrency 4` means 8 clients. The "10–30 s" estimate excludes two client launches.
  - `list --validate` checks map existence on whichever substrate it runs on. Windows cannot see WSL maps.
- Fix: add Done-when items "the worker sets isolated DATA_DIR/LOG_DIR/REPLAY_DIR; a test asserts `bots/<v>/data/training.db` is untouched", "spec maps are validated against the substrate named in the spec", and "the bot runs in `--decision-mode rules` and the worker re-arms `set_command_override` before expiry (`decision_engine.py:195-206`)".

**S11. ES.7's body still contradicts its amendment (lines 390-392).**
- Evidence: Files still say "new run-scoped store `data/evolve_scored/<run-id>/<imp-id>/`". Produces says "Stack-apply writes those exact bytes into the new version". Done-when asserts "the promoted version's files equal ...". The amendment (385) says the persistent candidate store, a candidate tree, and promotion only through GT.2.
- Fix: rewrite the Files, Produces and Done-when to the amendment. For example, Done-when: "the candidate tree's files equal parent plus the scored edits byte for byte; no `bots/current/current.txt` change; flag-off still re-authors."

**S12. EH.10's body is stale against both its own Decision and the new plan (lines 425-467).**
- Evidence:
  - Branch `master-plan/phase-ev` (438, 467), while `master` is mainline (13).
  - `-Hours 1 -Generations 0` (445), against the Decision's `-Generations 2` (425).
  - Produces needs "`Stop reason: dashboard-stop`" (466) and Done-when "all four checks" (467), though the Decision voids Stop Run and dashboard-stop.
  - References to EL.7 #279, EJ.7 #288, EJ.8 #289, EV.5 #295, Phase 7 Step 6 #280, EI.14, "(§3)", "P-2 as overridden". None exist in this file, and EI.14 is dropped (692).
  - "EH.10 is the phase's terminal verification ... nothing downstream", while ES.12 depends on EH.10 (497).
- Fix: replace the body with three checks (run survives past generation 1; `Stop reason: generations-reached`; second launch refused) and the branch `master`. Delete the old-phase cross-references, or move them to the parked file.

**S13. Step IDs and issues are reused with different text (lines 398, 473, 499, 638).**
- Evidence: the parked file still holds ES.8 (`parked:423`, 12-game panel), ES.12 (`:436`), ES.13 (`:463`) and PPO.0 (`:475`) with their old text. The new master reuses the IDs and issues #374, #378 and #379. §6 does not list these four. GitHub issue bodies will still describe the old steps.
- Fix: add a §6 row "Superseded text of reused IDs: ES.8, ES.12, ES.13, PPO.0 (old text in parked file; IDs and issues retargeted 2026-12-05)", and require `/repo-sync` to rewrite the bodies of #374, #378 and #379. Or give the new steps new IDs.

**S14. TN.3 misstates the build-order machinery (lines 538, 542).**
- Evidence:
  - `bots/v13/data/build_orders/` tracks `4-gate-aggression.json`, `robo-colossus.json` and `_schema.json`.
  - `learning/features.py:143-160` builds the 8-slot build-order one-hot of v13's 55-dim features from that directory, and `build_order_reward.py` reads it.
  - The runtime opening comes from `build_orders.json` via `runner.py:546-555` (absent, so `default_4gate`).
  - Adding openings to the wrong place silently changes hybrid/PPO inputs.
- Fix: Problem should read "No `data/build_orders.json` exists, so `_load_build_order` always plays `default_4gate`; the `data/build_orders/` labels feed PPO features only." Add to Done-when "the feature one-hot registry is unchanged or its dimension change is recorded".

## Missing items

- **M1. CLAUDE.md contradicts the plan.** "Next is ES.0", "T2: ES.6–ES.13 are held", and "design in master plan §17" (CLAUDE.md, Current state). These conflict with P1 and the new section numbers. Add a closing doc step, owned by the main lane, to update CLAUDE.md "Current state/Direction" and `docs/wiki/index.md`.
- **M2. `docs/lanes/README.md` ownership.** The scoreboard lane owns `src/orchestrator/scoreboard.py` and hands it to evolve after ES.3 (README:8). But GT.1, GT.2, ES.10, TN.1 and TN.3 all edit it. `gate_stats.py` and `snapshot.py` belong to the evolve lane (README:9), while GT.1/GT.2 edit `gate_stats.py`. No lane covers `scenario*`, `bots/c_*` or `scripts/candidate.py`. `.gitignore` and `pyproject.toml` are main-lane (README:7), and B2 and DX.1 need them. §9 (730) notes this only in prose. Make it a step, or a Depends on a lane-table update.
- **M3. Dashboard surfacing.** Evolve state is served by the frozen `bots/v13/api.py:1374-1377` (via `bots.current`) and `frontend/src/components/EvolutionTab.tsx`. Gate verdicts, passers awaiting confirmation, scoreboard reports and scenario results have no surface, and RD7 forbids editing v13's API. ES.12's "Dashboard" row (489) checks only that the tab updates. Either state that these are read from files and CLI only, or add a step that puts the reader in `src/` (not in a frozen tree).
- **M4. CI.** `linux-tests.yml` runs `mypy src bots --strict` and `pytest -m "not sc2"`. Tracked candidate trees and `scenarios/*.json` will be in CI scope. Name a CI-safe test that validates every spec without SC2 (SH.2), and state that candidate trees must stay mypy-clean.
- **M5. DX.1 dependency and existing code.** `bots/v13/replay_parser.py` and `mpyq` (already in `uv.lock:1127` via burnysc2) are not mentioned. A new parser dependency touches `pyproject.toml`/`uv.lock` (main lane). Also note that sc2reader may not know build 98310.
- **M6. VW.3 acceptance.** VW.4 (609) says the Flag row moves "to VW.3's own acceptance when VW.3 is released". VW.3 is released (SD9), but there is no VW.3 operator acceptance step. Add one (VW.5), or fold the Flag row back into VW.4 with Depends VW.3.
- **M7. Candidate creation for TN.2/TN.4/PPO.0.** Each says the result is "judged by GT.1 and GT.2 like any candidate", but none says how the candidate tree is made (`candidate.py new tune --from <champion>` plus a settings file). PPO.0 does not name the checkpoint or the substrate for its 90 games.

## Nice-to-haves

- **N1. Drifted anchors in carried text:**
  - ES.5 `scripts/evolve.py:770-784` (156): the pointer/HEAD check is now around `:812-840`.
  - ES.6 `launch-evolve.ps1:72` (373): `--viewer` is at `:81`.
  - `tests/test_evolve_cli.py:5167-5172` (377): the launcher ASCII/BOM test is at `:5519-5530`.
  - ES.7 `scripts/evolve.py:2219-2221` (386): that range is now revert code; `_stack_apply_and_promote` is at `:2563`.
  - Line 62 covers this generally, but the specific bullets should say "re-derive".
- **N2. Dead section references:**
  - 128 "Phase ES design (§17)" → "§5".
  - 147 "§16 answer 4" → "pre-slim master §16 answer 4".
  - 378 "(VW.0)" → "the strength viewer (VW.1)".
- **N3.** CC.0 "midpoints of today's ranges" (268): `retreat_to_staging` is a bool and `max_defenses` an int (`army_coherence.py:35-37`, `:63-66`). Name their defaults (e.g. `false`, `4`) and add a Done-when test asserting defaults equal the stated values.
- **N4.** CC.0 Done-when (269) `git diff --stat -- bots/v0 … bots/v13` is not runnable. Spell out the paths as ES.2 DW4 does.
- **N5.** GT.1: compute the thresholds in integer arithmetic (`(60*r_num + ...)`) or with a `Fraction`, so a reference rate like 0.35 cannot produce a float ceil off by one. State the simulation count and seed for DW2's ±0.03.
- **N6.** TN.4 power: 50 games per opening × race gives SE ≈ 10 points on a pairwise difference, so "leads by 10 points" is about a 1-SE screen. Say it is a screen and the gate decides, or raise n.
- **N7.** PPO.0 (645-646): "records yes or no on Jev's legal-moves graph as a control surface" has no criterion. Make it "operator decision recorded with one-line reason", or drop it.
- **N8.** P3 "Nothing is promoted unconfirmed" (32) versus ES.5 repointing on 6/10 head-to-heads (156). Add "ES.5 repoints an existing version and is the only exception" to P3 or SD11.
- **N9.** Risk row (724) says WSL drift blocks ES.4, but ES.4 runs on Windows (141). It should say "SH.3, GT.1 reference runs, CC.5".
- **N10.** SH.2 Done-when "the suite file" (192): name it (e.g. `scenarios/tactical/suite.json`) and its fields.
- **N11.** CC.4 Done-when (317): "the T.1 scenario passes" has no variant count. Use "at least two of three variants" as in CC.1–CC.3.
- **N12.** CC.5 (327-328) has no terminal condition while CC.2–CC.4 are pending. Add "done when the gate has run on the tree containing CC.1–CC.4, or the operator closes Phase C".
- **N13.** ES.13 "states the next stage or the next gap" (507) and DX.2 "each proposal edits one named function or settings block" (418) are not checkable. Either add a Done-when assertion (DX.2: "a proposal touching two functions is dropped with a logged reason") or drop them.
- **N14.** VW.3's amendment (591) adds saving a scenario-ready game state, but VW.3's Done-when (601) does not test it. Add "the saved state round-trips through `scripts/scenario.py list --validate`".

## Task item 4 summary (step types)

- **Operator/wait steps that require authoring code:** ES.12 (known-weak injection needs new code, B3); TN.2, TN.4, PPO.0 (candidate creation unspecified, M7); SH.3 (returns invalid specs to SH.2, acceptable as a loop-back). EH.10, ES.1, ES.4, ES.5, ES.11, CC.5, ES.13 and VW.4 author no code.
- **Code steps whose Done-when needs a live SC2 game or observation:**
  - CC.1 (debug game plus WSL scenarios; "the record states whether the root cause is confirmed" is an observation);
  - CC.2, CC.3, CC.4 (WSL scenarios);
  - TN.3 (macro scenario, B6);
  - DX.1 (needs real replays from operator/wait steps, not a live game);
  - VW.1/VW.2 use Playwright stubs only (fine).
  - SH.1, SH.2, GT.1, GT.2, CC.0, ES.2, ES.3, ES.6, ES.7, ES.8, DX.2, ES.10 and TN.1 are stub-only (fine). Feasibility: S9.
