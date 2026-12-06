# 06 - Evolution pipeline and master plan audit (2026-12-05)

Internal, read-only audit. Sources: code at `master` (last commit 64e44ae, 2026-11-17),
`git log`, `data/selfplay_results.jsonl` (1,807 games, 2026-04-20 to 2026-11-24),
`data/bot_ladder.json`, `data/evolve_favorites.json`, `docs/soak-test-runs/evolve-*.md`,
and `docs/plans/master_plan.md` (2,832 lines). Numbers marked "approx." are reconstructed
from game timestamps because the per-run results file is truncated on every fresh run.

## Verdict

1. The loop never showed a measured gain: across 238 scored proposals the candidates won 660 of 1,369 decided games against their parents (48.2%), and 96 of 212 complete evaluations passed (45%), which is what proposals with no effect would produce.
2. Most "progress" is the same ~10 curated ideas from `data/evolve_favorites.json` (auto-loaded as priors) re-proposed until they passed a coin-flip gate; v1 and v2 were silently discarded by the manual v3 fold, v12 undid part of v11, and v13 re-promoted v8's battery idea.
3. The code that scored is deleted and re-written from text; there is no v13-vs-v0 game on record; the only external numbers (v0 2/5, v13 4/10 vs VeryHard) cannot separate them.
4. About a quarter of `scripts/evolve.py` (approx. 1,300-1,500 of 6,318 lines) plus four orchestrator modules (1,426 lines) serve flags that never ran outside a 1-game smoke.
5. Of 98 outstanding plan steps: 18 KEEP, 29 DECIDE, 35 ARCHIVE, 16 DROP; the master can shrink to about 550-650 lines.

## A. Pipeline as built

File sizes (lines): `scripts/evolve.py` 6,318; `src/orchestrator/evolve.py` 1,934;
`src/orchestrator/evolve_dev_apply.py` 861; `src/orchestrator/selfplay.py` 789;
`scripts/evolve_worker.py` 544; `src/orchestrator/ladder.py` 454; `src/orchestrator/snapshot.py` 272;
`src/orchestrator/gate_stats.py` 114; `.claude/rules/evolve.md` 69.

Control flow (default flags; `scripts/evolve.py` unless a file is named):

1. `main` 6129 -> `run_loop` 4290 (or `_run_loop_with_viewer` 6160 under `--viewer`).
2. Pre-flight 4362: clean git (740), no phantom promote (802), SC2 present (778), single-run lock 4392 / `_enforce_single_run_lock` 1684 (EH.7).
3. Priors 4603-4610: if `data/evolve_favorites.json` exists it is used **by default** (it does; 10 curated titles, 2026-04-28).
4. Pool generation 4612-4731 -> `generate_pool` (`src/orchestrator/evolve.py:1726`): 3 parent-vs-parent mirror games (1786-1825), then one `claude -p --model opus` call (1680). The prompt (1421-1492) holds the mirror summary, log tails, the **list of file names only** (no source text), `docs/sc2/protoss/guiding-principles.md` and the priors. Training-type items are dropped (1222); one retry for count or file overlap (1874-1926).
5. Generation loop 4841: stops on `--generations` (default 1), `--hours`, or an empty active pool.
6. Fitness 4981 -> `run_fitness_eval` (`evolve.py:529`): copy parent to `bots/cand_*` (592), apply the text by a Claude Code sub-agent (`evolve_dev_apply.py:233`: opus, 900 s, 3 attempts, ruff + mypy, scope check), play `--games-per-eval` (default 5) games vs the parent on Simple64 with seat swap each game (`selfplay.py:599`), stop early once either side has a majority (622-632), bucket pass / close (one short) / fail (506-521), then **always delete the candidate** (675-681). `--concurrency N>1` uses `_run_fitness_phase_parallel` 3035 and `scripts/evolve_worker.py`.
7. Retry bookkeeping (2357, cap `_RETRY_CAP=3` at 129): "close" and benched passes are re-tested next generation. Under the null (p=0.5, n=5), a no-better idea passes on the first try 50% of the time and within three tries about 70%.
8. Stack-apply 5182 -> `_stack_apply_and_promote` 2563: fresh snapshot `vN+1` (2671), then **a new sub-agent call re-authors every passing idea from its text** (2672-2673), import check (2683), manifest stamp (2713), path-scoped `[evo-auto]` commit (2725; `git_commit_evo_auto` 1872, EH.8).
9. Regression 5473 -> `run_regression_eval` (`evolve.py:739`): new vs immediate parent only, same game count, strict majority by default (866-867). Rollback = `git_revert_evo_auto` 2112 plus pointer restore.
10. Pool refresh 5669: retries, evictions, top-up from `generate_pool(skip_mirror=True)`.
11. Optional blocks, all default off: baseline gauntlet + population feed + panel floor 5318-5472; lineage scheduling 4741-4897; extinction and lineage persistence 5775-5930; budget fit 4897-4981; refresh dedup 5743.
12. Not part of the loop: `ladder.py` (evolve never writes it; it serves `/api/ladder` and the advised loop's `check_promotion`); `pfsp_sample` in `selfplay.py` (unused by evolve).

Flags (all 32 in `build_parser` 182-560):

| Flag | Default | Exercised in a real run? |
|---|---|---|
| `--pool-size`, `--games-per-eval`, `--generations`, `--hours`, `--map`, time limits | 10, 5, 1, 0, Simple64 | yes (5, 9 and 3 games all used; map never changed: 1,807 of 1,807 games on Simple64) |
| `--priors-path` | auto-loads favorites file | yes, implicitly, every run since 2026-04-28 |
| `--concurrency` | 1 | yes (May runs) |
| `--resume`, `--no-commit` | off | yes |
| `--viewer` | off | once (2026-09-14, died in generation 1; run state still says `running`) |
| `--post-training-cycles` | 0 | no evidence of use |
| `--screen-null-diff`, `--regression-rule one-sided`, `--panel-floor`, `--require-baselines`, `--refresh-dedup`, `--budget-fit`, `--priors-exclude-promoted` | off | **never** (EJ.7 smoke was never run) |
| `--fitness-mode baseline/both`, `--lineages`, `--population-cap`, `--diversity-threshold` | off | only the 31-minute EL.6 smoke (2026-06-20: 1 game per eval, `--no-commit`) |
| `--force` | off | operational override only |

Code that exists only for features that never ran (approx. by block ranges):

- `scripts/evolve.py`: viewer session + threaded runner + Ctrl+C warnings (~300), lineages + population + extinction persistence (~400), baseline gauntlet + panel floor + `--require-baselines` (~250), budget fit (~130), refresh dedup (~150), null-diff screen wiring (~100). About 1,300-1,500 lines, roughly a quarter of the file. The parallel dispatcher (~1,100 lines) and git-safety code (~450) did run.
- `src/orchestrator/lineages.py` 447, `population.py` 345, `fingerprint.py` 365, `baselines.py` 269; `scripts/lineage.py` 218, `scripts/baseline.py` 118. No `data/lineages.json` or `data/baselines.json` exists today.
- `src/orchestrator/gate_stats.py` 114 and the one-sided branch of `_regression_stop_locked` (`evolve.py:689-736`): only reachable through `--regression-rule one-sided`.
- `src/selfplay_viewer/` (2,746 lines) is shared with `scripts/selfplay.py`; only its evolve wiring is dead weight.
- `.claude/rules/evolve.md` "Pre-launch hygiene" is stale: EH.8 (2026-11-16) path-scoped the commit, so it no longer sweeps the whole index.

## B. What it achieved

Surviving promotions (pointer history of `bots/current/current.txt`). Fitness = winning
candidate scores in that generation (the scored code was deleted, so a score cannot be tied
to the promoted bytes). Diff = normalized diff of `bots/vN` vs `bots/vN+1` **at the promotion
commit**, version-name rewrites removed, `data/` and manifest excluded.

| To | Date | Commit | Promoted text | Fitness (gen winners) | Regression vs parent | Diff (real change) | Class |
|---|---|---|---|---|---|---|---|
| v1 | 04-23 | 0321fa2 | OPENING state timeout escape hatch | 9-0 | 7-2 (9 games) | decision_engine +19 | rule logic; **lost at v3** |
| v2 | 04-24 | 19c13e9 | Re-scout faster, Observers for vision | 5-3 (resurrected close) | 5-4 | scouting +43/-1 | rule logic; **lost at v3** |
| v3 | 04-27 | 44a4959 | Manual fold of v0 + Phase N (resign/winprob); not evolve | none | none | +167/-65, incl. scouting -43, decision_engine -19 | operational; drops v1 and v2 |
| v4 | 04-29 | f2eb564 | DEFEND/FORTIFY stuck-state timeout | none: `evolve_inject_one.py` bypassed fitness | 3-2 (5) | decision_engine +37/-2 | rule logic |
| v5 | 04-30 | 68df901 | Splash-readiness gate (listed twice) + gas-dump HT warp | 7-2, 7-2, 6-3, 5-4 | 6-3 (9) | army_coherence +13, bot +24 | rule logic |
| v6 | 04-30 | 5a4fa7e | Reactive battery + cannon in DEFEND; Observer escort | 6-3, 5-4 | 5-4 (9) | 3 files +83/-1 | rule logic |
| v7 | 04-30 | a42082f | Chrono Boost priority; kite only on weapon cooldown | 6-3, 5-4 | 7-2 (9) | macro +39, micro +5/-1 | rule logic |
| v8 | 05-01 | 1cbfe44 | Auto Shield Battery per new Nexus | 5-0 | 5-4 (9) | fortification +35, bot +3 | rule logic |
| v9 | 05-01 | 648b036 | DEFEND/FORTIFY timeout (again, listed twice); skip Stalker on gas flood | 5-3, 5-2, 5-3 | 5-1 (6) | +27/-10; rewrites v4's timeout; one block pasted twice | rule logic |
| v10 | 05-01 | d829789 | Cap attack ratio 1.6; Stalker blink-retreat; panic DEFEND on 25% supply drop | 5-0, 5-2, 5-2, 5-3 | 5-3 (8), after two rollbacks of earlier v10 stacks | +65 | rule logic + 1 numeric |
| v11 | 05-02 | 591e9c3 | Gas 600->400; defend interrupt 8->15; 3 gateways/base, float 500->300; rescout 120->60 s | 3-2, 3-1, 3-2, 3-2 | 3-0 (early stop) | +13/-13 | numeric thresholds only |
| v12 | 05-02 | 1f32050 | Gas-dump at >600 (reverts v11's 400); Sentry warp on gas flood | 2-1 (3-game evals) | 2-1 (3) | bot +14/-6 | numeric revert + rule |
| v13 | 05-07 | 0b6dbd8 | Battery per expansion (already in v8: only 4->2 tiles changed); predictive supply; DEFEND->ATTACK recovery; halve command cooldowns in DEFEND; Pylon backlog priority | 3-2, 3-1 x4 | 3-2 (5) | 6 files +105/-16 | rule logic, one near no-op |

Classification of the 12 evolve-made promotions (v3 is manual): 10 mainly rule logic, 1
numeric only (v11), 1 mostly a numeric revert (v12). None is training/reward only (the pool
is filtered to `dev`), but v13 and v10 were later edited in place by hand (v13: Phase D 55-dim
features, `build_order_reward.py`, `rewards.py` +196, all training-only and invisible in
rules mode; v10: `api.py` +1,618). So `bots/vN` trees are not frozen snapshots of what was judged.
Net effect of the chain: v1 and v2 are gone; 10 promotions (v4-v13) survive, one of which
(v4) never passed fitness.

Proposal volume and pass rate (reconstructed from `selfplay_results.jsonl`):

- 238 candidates reached at least one game (plus 4 early A/B rounds and about 10 dev-apply crashes in run logs): **about 250 proposals in total**.
- 212 reached a verdict; **96 passed (45%)**, 58 close, 58 fail; 26 incomplete.
- Pooled, candidates won **660, lost 709, drew 11 (48.2%)** against their parents. A 95% interval is roughly 45.5%-50.8%. The average proposal was not better than its parent.
- Regressions after promotion: 10 kept (v4-v13), 4 rolled back (one known score 2-7), plus 2 post-hoc reverts and 3 bad `cand_*` commits in April. Kept regressions pooled 44-22, but this is selected after the fact and only against the immediate parent.
- About 15 of the 25 promoted titles in v4-v13 are one of the 10 favorites titles. Re-testing the same ideas until one passes is multiple testing; with a ~70% eventual fitness pass rate and a ~50% regression pass rate for a no-better idea, roughly a third of null ideas would be promoted.

Evidence that any promotion made the bot stronger: **none that survives scrutiny**.

- No v13-vs-v0 (or any non-adjacent) head-to-head exists in the self-play log; the only v0-v7 games (Oct-Nov) are 15 draws/errors and 1 v0 win, consistent with the 98310 crash.
- Built-in AI: v0 2/5, v13 4/10 at VeryHard (seed, already known). Indistinguishable.
- `data/bot_ladder.json` (replayed 2026-08-07) ranks v13 lowest of all versions at -24 and v3 highest at 1000.2; candidates fill the top. It is chained and contaminated by candidate games, so it says nothing either way.
- What is new against the seed: the v3 fold discarded v1/v2; v4 skipped fitness; the priors file explains the re-proposals; v12 partly undid v11; the population-level 48.2% shows the proposer is not net-positive.

## C. Plan inventory

Section 7 holds 106 steps: 8 DONE (ES.14, VW.0, EH.3, EH.6-EH.9, BL.1) and **98 outstanding**
(26 PENDING, 23 HELD, 49 PARKED). 59 steps still carry `Done when: <TBD - operator fills in>`.

| Bucket | Count | Steps | Reason |
|---|---|---|---|
| KEEP | 18 | ES.1-ES.5 | The built-in-AI scoreboard and champion check are the only path to a measured number, whatever the method. |
| | | ES.8, ES.9 | Panel record and probable-worse rollback; reword for any candidate (rules edit, PPO checkpoint, hand fix), not only evolve. |
| | | ES.11 | Loss review against the scoreboard; turns losses into work. |
| | | T.1, T.2.1, T.3, T.4, T.7-T.11 | Known tactical bugs in the rules bot that plays every game; fix and score each on the scoreboard. |
| | | VW.1 | One-version-vs-AI viewer; the operator's cheapest signal is watching and flagging. |
| DECIDE | 29 | ES.6, ES.7, ES.10, ES.12, ES.13, EH.10 | Only matter if LLM-proposed code evolution continues. ES.7 (promote scored bytes) is mandatory if it does. |
| | | EI.0-EI.4, EI.6, EI.13 | Proposer evidence layer; useful only for a proposer loop. EI.1 (per-game log identity) could move to KEEP if the scoreboard needs it. |
| | | PPO.0, M1, 6.1-6.3, E.0-E.5, ER.8, T.12 | The PPO track; PPO.0 is the decision vehicle; T.12 is hybrid-mode only. |
| | | VW.2, VW.3, VW.4 | Dual viewer, flag-to-proposer, acceptance: depend on the chosen loop. |
| ARCHIVE | 35 | EL.7, ER.5, ER.6, ER.7 | Evolution lines: parked until Stage 1 passes, which is far off. |
| | | K.1-K.5, G.1-G.4, H.0-H.5, I.1, J.1 | Pool metadata, Zerg/Terran bots, mini-games: diversification with no near-term path. |
| | | O.0-O.3, P.1 | Hydra experts, replay pretraining: parked by D12. |
| | | Q.0-Q.5, S.1, S.2, S.4 | Harvest-skill process and metric research, not bot work. |
| DROP | 16 | EI.5, EI.7-EI.12, EI.14 | Parked by D8; superseded by ES.7/ES.8 (scored-code capture removes the re-authoring problem these flags patch). |
| | | M2, E.6 | Duplicate "Snapshot to vN+1 on promotion"; `snapshot_bot.py` already does it. |
| | | 7.6 | Validates the `/improve-bot-advised` staleness soak, a loop the reset did not keep. |
| | | L.0-L.2, M.1 | Replay-exhibition pipeline and NL matchup selector: superseded by the VW viewer; M.1 depends on K.5 and L.2. |
| | | ER.9 | Step text says "do not invent usage": no consumer exists. |

Standing documentation problems:

- **Provenance, not plan:** §5 (operational corrections for EL/EI/Phase D/Phase 7), §6 (historical approvals, JDI caps), §10 (frozen-tree migration note and an open-decisions list), §12, §14, §15 (RC1-RC6 migration inventory), §18 (redline decision inventory RP/RD). About 120 lines; move to `docs/plan-reconciliation/`.
- **Stale claims in the master:** §2 says landing the branch "is still BL.1" (DONE 2026-11-17); §10 lists BL.1 and the ES-A frozen-tree exception as open (both closed; RD7 says no exception is needed); §13 lists ES.14 and EH.3 as ready (both DONE); §16 D6 says PENDING (only EH.10 remains); §11 estimates predate the reset (self-admitted); §16's numbered answers run 1,2,3,4,6,5; §17.2 anchors (`scripts/evolve.py:2219-2221`, `4769-4789`, `4946-5002`) drifted after EH (stack-apply is now 2563+, regression 5473+).
- **CLAUDE.md "Current state" vs the master:** "Next is ES.0" (complete); "Phase EH is IN PROGRESS - EH.1 and EH.2 of 10 ... EH.3-EH.10 remain" (only EH.10; EH.4/5 dropped); BL.1 described in the future tense; "EL.7 soak (#279) pending - now runnable" (PARKED); "EJ.7 + EJ.8 pending" (retired into ES.12/ES.13); "EV.4 + EV.5 pending" (removed, D10); "Phase 7 Step 6 soak (#280) pending" (7.6 HELD); "Phase 8 Step 11 (24h soak) pending" (no such step in the master); "Wins reliably at difficulty 1-3, struggles at 4-5" (undated; the seed says ~40% at VeryHard, level 7); the Commands block still advertises `lineage.py`, `baseline.py` and `evolve --viewer` (deprecated by D16).
- **Rules:** `.claude/rules/evolve.md` still says `EVO_AUTO=1` sweeps the whole index (fixed by EH.8) and that features "earn promotion via evolve's 2-gate pipeline" (contradicts the §16 goal).

## Proposed slim plan shape

Target: about **550-650 lines** (from 2,832). Move ARCHIVE and DROP step text verbatim to
`docs/archived-plans/master_plan-parked-2026-12.md` (DROP rows marked as such), and the
provenance sections to `docs/plan-reconciliation/`.

| # | Section | Content | Est. lines |
|---|---|---|---|
| 1 | Goal and state | Goal (measured strength on the built-in-AI scoreboard), what is true today (v13 champion, no scoreboard yet, last promotion 2026-05-07, the B-section evidence in five bullets) | 30 |
| 2 | Decisions in force | Only live rows of D1-D18 and T1-T6, one line each, with links | 40 |
| 3 | Next: scoreboard | ES.1-ES.5 with full Done-when | 120 |
| 4 | Next: fix and score | T.1, T.2.1, T.3, T.4, T.7-T.11, ES.11; one evidence link per bug instead of inline logs | 220 |
| 5 | Promotion gate for any candidate | ES.8, ES.9 reworded method-neutral | 50 |
| 6 | Watching | VW.1 | 20 |
| 7 | Decision point | The DECIDE set as a table: which direction keeps which steps (evolve: ES.6/7/10/12/13, EH.10, EI subset; PPO: PPO.0 set; viewer: VW.2-4). Full text moves to a held-steps appendix file until chosen | 60 |
| 8 | Phase ES design | §17 trimmed to stages, panel gate, substrate split, risks | 80 |
| 9 | Validation and safety | Test commands, one-run-at-a-time, SC2 process rules | 20 |
| 10 | Pointers | Seeds, investigations, archive files, lanes doc | 15 |

Also: delete every `<TBD - operator fills in>` stub from the active master (they all fall in
ARCHIVE/DROP or the held appendix), refresh CLAUDE.md "Current state" to about 15 lines that
point at section 1, and fix `.claude/rules/evolve.md` pre-launch hygiene.
