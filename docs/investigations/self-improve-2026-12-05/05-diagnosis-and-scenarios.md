# 05 - Diagnosis-driven improvement and cheap scenario tests

Investigation 5 of 6 (2026-12-05). Question: how should the loop find out **why** the bot
loses, and prove a fix cheaply before it spends full games? Read with `BRIEF.md`.

## Verdict

Build a **scenario harness** first. It runs the real bot version against a scripted opponent on
an installed melee map, sets up one situation with `debug_create_unit`, and checks a pass rule
against the units' actual orders. A run should cost about 10-30 s, against 2.2 min for a game.
Eight of the ten open T-bugs become fail-then-pass tests, so closing them needs no win-rate
statistics. Claude gets an external pass/fail signal to fix against, and full games shrink to a
confirmation step. A contrastive replay diagnosis (losses against wins) picks the next scenario.

## Ranked ideas

| # | Idea | What it changes here | Expected gain | Build (days) | Games to prove it | Risk | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | Scenario harness + T-bug behaviour suite | New `scripts/scenario.py` + worker wrapper around `bots.<v>`; specs in `tests/scenarios/` | High: 8/10 T-bugs closable without win-rate stats; reproduces bugs on v13 in minutes | 4-5 | 0 full games; ~100 scenario runs (~1 h serial) | Scenario fidelity; Goodhart on narrow specs | burnysc2 `test/damagetest_bot.py`; Unreal functional tests; SWE-bench fail-to-pass |
| 2 | Contrastive loss diagnosis from replays | New `scripts/diagnose.py` (sc2reader tracker events → detector flags → lift of loss vs win) | High: ranked, evidence-backed causes for the proposer | 2-3 | Reuses scoreboard games: need ≥40 losses and ≥40 wins | Detectors can be null like round 2's log features | sc2reader `PlayerStatsEvent`; zephyrus supply block; round-2 AUC 0.47 warning |
| 3 | Fix-against-scenario proposer mode | Claude gets the failing scenario, traces and suite; must flip it to pass with the suite green | High: replaces blind pool ideas for the tactical class | 2 (after 1) | 0 to accept the code; 8-12 to confirm | Overfit to the spec | Reflexion and AlphaEvolve need an external evaluator; Huang et al. |
| 4 | Cause-specific detector rate as the full-game confirmation | Confirm a fix by counting its cause per game (for example idle-in-enemy-base seconds), not by win rate | Medium: far more statistical power per game | 0.5 (reuses 2) | 8-12 games per fix | Detector misses the real effect | Basic power arithmetic (below) |
| 5 | Operator flag → snapshot → scenario | Bot writes a unit snapshot every 10 game-seconds; `flag` record gets the nearest snapshot; extractor drafts a spec | Medium-high: turns watching into regression tests | 2-3 (after 1) | 0 | Snapshot sees only visible enemies | sc2 debug API; strength-viewer seed |
| 6 | Built-in AI build variety (`AIBuild`) | Scoreboard and diagnosis rotate Rush/Timing/Power/Macro/Air per race | Medium: free opponent diversity that exposes weaknesses | 0.5 | Part of the scoreboard | Cell counts get thin | `sc2api.proto` `AIBuild` enum |
| 7 | Scripted exploiter gauntlet | Run cheese bots (sharpy-sc2 dummies or Claude-written exploiters) against the champion | Medium: finds one-trick losses | 2-4 | 4 games per exploiter | Library compatibility with burnysc2 7.1.3 UNVERIFIED | AlphaStar exploiters; sharpy `dummies/` |
| 8 | Adversarial scenario search | Mutate failing scenario parameters to find the failure boundary | Medium, later | 2 | 0 (scenario runs only) | Finds unrealistic corners | ACCEL |
| 9 | LLM analyst over structured traces | Claude reads detector output and timeline, names the moment, drafts the spec | Low-medium; drafting help only | 1-2 | 0 | Hallucinated causes | LLM-PySC2; Huang et al.; RCACopilot |
| 10 | Lessons ledger (ExpeL-style) | Append cause → scenario → fix → outcome; include in proposer prompt | Low-medium | 0.5-1 | 0 | Stale lessons | ExpeL |

## Detail

### What the bot records today (local evidence)

- `logs/game_*.jsonl` (`bots/v13/logger.py`, `observer.py`): one row about every 2 game-seconds
  with minerals, gas, supply, own unit and structure counts, score and strategic state. It has
  **no enemy information, no positions, no losses and no result**. That is enough to see a
  supply block or floating money, and nothing more.
- Replays: `connection.run_bot` saves one per solo game (`bots/v13/connection.py:85-96`); there
  are 840 in `replays/`, the newest from 2026-10-14. Self-play saves none
  (`src/orchestrator/selfplay.py:336-340` builds `GameMatch` with no replay path). ES-B already
  plans "save a replay of every loss".
- `bots/v13/replay_parser.py` does not parse replays. It re-reads the JSONL.
- The decision engine keeps an in-memory `DecisionEntry` log of state changes and their reasons
  (`decision_engine.py:232-240`). It is useful for traces but is not persisted per game.
- Measured speed: `logs/game_2026-10-14T18-31-04.jsonl` covers 422 game-seconds in 36
  wall-seconds, about 0.09 wall-s per game-second with roughly 40 own units. A 60 game-second
  scenario therefore costs about 5-6 s of play plus SC2 start-up. Start-up was not measured
  here (UNVERIFIED; estimate 5-15 s).

### 1. Scenario harness ("unit tests for behaviour")

**How it works.** A worker script imports `bots.<v>.bot.Alpha4GateBot` in a subprocess (as
self-play does, so `src/orchestrator` never imports `bots.*`) and subclasses it, which leaves
frozen trees untouched. For the first few steps the subclass skips `on_step` and issues debug
commands. It then hands control to the real `on_step`. It must override `_maybe_resign`,
because a scenario with no economy will look lost to the Phase N heuristic. It can pin the
strategic state through the existing command-override path (`decision_engine.py:225-247`),
so production code still makes every decision. The opponent is a second, scripted python-sc2
bot (hold position, a-move to X, focus a target, or nothing). Two clients is within the cap.
`RequestRestartGame` is single-player only, so each run is a fresh game.

**API available** (burnysc2 `sc2/client.py`): `debug_create_unit([(type, n, pos, owner)])`,
`debug_kill_unit`, `debug_set_unit_value` (life, shields, energy), `debug_upgrade`,
`debug_all_resources`, `debug_fast_build`, `debug_free`, `debug_tech_tree`, `debug_cooldown`,
`debug_god`, `debug_show_map`, `debug_control_enemy`. burnysc2's own `test/damagetest_bot.py`
is the pattern. It spawns about 540 unit pairs at the centre of `Empty128` and waits a step
for each spawn to appear. It cleans up with `debug_kill_unit` and asserts the observed damage.
Its CI image is Linux SC2 4.10 (`test/Dockerfile`, `ARG SC2_VERSION=4.10`), so debug-driven
tests run headless on the same substrate as this project's WSL evolve. `Empty128`, `Flat32-128`
and `Simple64/96/128` are installed locally (`C:\Program Files (x86)\StarCraft II\Maps\Melee`).
`Simple64` has real ramps, and the Flat maps have none.

**Pass rules come from actual orders and outcomes** (Jev harvest H2). Each step, the harness
logs per unit: order type, order target, HP, position and weapon cooldown. Predicates read
those logs, not the bot's own claims.

**Calibrate every scenario before trusting it** (workspace `measurement-validity` rule). Run
three controllers on the same spec: a known-good one (scripted ideal play), a known-garbage one
(stand still) and a plain a-move reference. A scenario is valid only if good passes and garbage
fails. The a-move result shows whether the bot's extra logic helps or hurts.

**Determinism.** `RequestCreateGame.random_seed` sets the game's pseudo-random seed
(`sc2api.proto`), and `realtime=False` makes the game wait for the bot. Two things are
UNVERIFIED: whether the engine is bit-exact for an identical seed and command stream (replays
imply it is), and whether the bot repeats itself. Python hash randomisation and any wall-clock
logic would break the bot's repeatability. Set `PYTHONHASHSEED=0` and measure it: run each
scenario ten times and record the spread. Do not rely on repeats in any case. Use 3-5 variants
per spec (positions jittered ±3 tiles, counts ±20%, two maps) and require a pass rate. Variants
fight overfitting better than repeats do.

**Build caveat.** WSL runs 4.10 with 2019 balance and Windows runs 98310. Margins can flip
between builds. Write predicates about behaviour (walked up, disengaged, focused the producer)
with clear margins, not about narrow wins.

**Cost.** About 10-30 s per run. Four parallel WSL slots give roughly 10-20 runs a minute
(estimate; measure in the first experiment). A 20-spec × 3-variant suite is about 5 minutes
in parallel, against 26 minutes for one 12-game panel.

**First cheap experiment (1 day after the harness).** Run S1-S3 below on v13 and on v0, three
variants each, with the a-move and stand-still anchors. This also revalidates T.10, T.2.1 and
T.4 (ES.11's job) for about 15 minutes of machine time.

**Falsified if** fewer than half the flagged or diagnosed moments can be turned into a spec
that reproduces the failure on the champion in at least 2 of 3 variants. It is also falsified
if anchors do not separate (garbage passes or good fails) on more than a quarter of specs.

#### Three T-bug scenarios, sketched

**S1 - T.10 "army idles in the enemy base".** Map `Simple64`. P1 is the bot under test
(Protoss). P2 is a scripted Zerg that does nothing. Setup: kill P2's drones and overlords and
keep its Hatchery. In P2's main, spawn a SpawningPool, two EvolutionChambers and a
RoachWarren. Variant B adds one EvolutionChamber in a far map corner, out of vision. Spawn
12 Stalkers, 6 Zealots and 2 Archons for P1 at P2's main centre. Keep P1's Nexus and probes
so macro runs as normal. Variant C starts P1 at 85/86 supply, the observed context. Pin
ATTACK. **Pass:** the game ends in Victory within 120 game-seconds (A, C) or 180 (B), and no
army unit has an empty order list for more than 3 consecutive game-seconds while a visible
enemy structure is within 12 tiles. **Runtime:** about 25-35 s.

**S2 - T.2.1 / T.2 "walk up or bleed at a ramp".** Map `Simple64`. P2 is a scripted Terran:
15 Marines on hold-position at its `main_base_ramp.top_center`, with SCVs killed. Spawn 20
Stalkers for P1, five tiles out from P2's `bottom_center`. Pin ATTACK on P2's main.
**Pass (either branch):** (a) every Marine is dead by 45 s with at least 14 Stalkers alive, or
(b) by 15 s no Stalker is within Marine range and at most 2 are lost. **Fail ("bleed"):** 5
consecutive game-seconds of Stalker damage taken with no damage dealt, or 6 or more Stalkers
lost for 3 or fewer Marines. Variants: 10, 15 and 25 Marines. With 25, the correct answer may
be to disengage, and the a-move anchor decides which branch is expected. **Runtime:** about
15-20 s. This also guards the shipped reactive fix (`c5bd90d`) against regression.

**S3 - T.4 "engage producers, not their spawns".** Map `Flat64` (no terrain noise). P2 is a
scripted Zerg: 2 BroodLords a-move toward P1, and Broodlings spawn naturally. P1 has 10
Stalkers and 4 Zealots, in DEFEND. **Pass:** both BroodLords are dead within 35 s. While a
BroodLord is within 9 tiles, at least 70% of Stalker attack orders target a BroodLord, read
from actual `order_target`. Variant: 1 Carrier with Interceptors (P2 Protoss) against 8
Stalkers. Pin the capability correction from the plan (only anti-air units can be asked to
hit air). **Runtime:** about 15-20 s.

#### Share of the open tactical bugs closable by scenarios

| Step | Scenario | Closable without full-game stats? |
|---|---|---|
| T.1 max-supply attack override | 180 supply on the map plus an enemy drop in the main; does the army defend? | **Partly.** The bug behaviour is testable. Picking the softer rule is a strength trade-off that needs games. |
| T.3 tech on low ground | Macro scenario: `debug_all_resources` + `debug_fast_build`, 4 game-minutes; check each tech building's height and distance to a Nexus | Yes |
| T.4 producer priority | S3 | Yes |
| T.7 melee churn | 16 Zealots vs 32 Zerglings on Flat64; orders reissued per unit-second; damage efficiency against the a-move anchor | Yes |
| T.8 mineral-line placement | Same macro scenario; no non-defensive building within 6 tiles of a mineral field | Yes |
| T.9 undefended natural | Macro scenario to the second Nexus; a ShieldBattery within 10 tiles by 45 s | Yes for the stated rule. Its value needs games. |
| T.10 idle in enemy base | S1 | Yes |
| T.11 split army | Fight in progress; warp in 6 Zealots at the rally; do they join within 10 s? | Yes |
| T.12 Archon morph in hybrid | Depends on the PPO policy's production over a full game | No |
| T.2.1 elevation-aware rally | S2 plus a "rally placed on high ground" check | Yes |

**8 of 10 (80%) can be closed on scenarios alone. 9 of 10 have scenario-testable bug
behaviour.** "Closed" means the misbehaviour is gone and the suite is green. Each fix still
gets the do-no-harm confirmation (idea 4), because it is a strength claim.

### 2. Contrastive loss diagnosis

**Data.** sc2reader tracker events give everything needed without the SC2 client.
`PlayerStatsEvent` fires every 10 s with `minerals_current`, `vespene_current`, collection
rates, `workers_active_count`, `food_used` and `food_made`. It also carries army, economy and
technology resources used, lost and killed (for example `minerals_lost_army` and
`minerals_killed_army`). `UnitBorn`, `UnitInit`, `UnitDone` and `UnitDied` carry times and
locations; `UnitDied` also carries the killing player. `UnitPositionsEvent` only records
recently damaged units, every 15 s. zephyrus-sc2-parser adds 5-second game-state timelines
with supply block and resources lost, but its engagement detection is empty ("Currently
engagements is empty"). s2protocol is Blizzard's low-level decoder. Two things are UNVERIFIED:
whether sc2reader parses python-sc2 bot-vs-AI replays and Linux 4.10 replays. The first
experiment checks this on the 840 local replays.

**Detectors** (first version, rule-based, each yields seconds or events per game):
supply-blocked seconds before 8:00 (`food_used ≥ food_made - 1`, `food_made < 200`); second
Nexus start time; floating seconds (`minerals_current > 800`); bad trades (time-and-space
clusters of `UnitDied` where army resources lost exceed killed by 1.5× and involve ≥30% of
army value); undefended harassment (workers lost near own bases with no own army death nearby);
failure to close (≥1.5× army value for 2+ minutes with no enemy structure deaths); and
composition (share of own army value killed by air units). Map each to the Jev H16 classes.

**Contrast, not description.** Every loss contains a bad trade, so a list of what happened in
losses ranks nothing. Rank each detector by **lift**: its rate in losses divided by its rate
in wins, against the same opponent race. Report a confidence interval and drop anything whose
interval covers 1. This matters because the project's round 2 measured outcome prediction from
mechanical log features at chance (AUC 0.467-0.471, `evolve-restructure-round2.md:239`). A
diagnosis that is not checked against wins will produce confident noise. Clustering adds
little at 40-80 losses. Use it only after a few hundred games, and only on detector vectors.

**First experiment (0 new games).** Parse the 840 local replays and report the parse rate.
Then, on the first Stage 0 scoreboard (about 60 games at VeryHard), compute lift per detector.
**Falsified** if no detector has lift with an interval above 1. In that case, losses are not
explained by these macro signals, and the effort should shift to scenario-first operator flags.

### 3. LLM as analyst: what the evidence supports

- Reflexion (Shinn et al. 2023) and ExpeL (Zhao et al., AAAI 2024) improve agents by turning
  feedback into text memory. Both rely on a reliable outside signal, such as task success or
  unit tests.
- Huang et al. (ICLR 2024): without external feedback, LLM self-correction does not help and
  sometimes hurts.
- In StarCraft II, LLM players reach Harder (TextStarCraft II, Chain of Summarization) and
  VeryHard (Reflection of Episodes, 2025) through text summaries and post-game reflection.
  LLM-PySC2 (NeurIPS 2025) reports hallucinations and weak domain knowledge, and finds that
  stronger reasoning did not translate into better in-game decisions.
- Production root-cause analysis: RCACopilot reports micro-F1 0.766 but macro-F1 0.533 for
  root-cause category on Microsoft incidents. LLMs do well on common causes and poorly on rare
  ones.
- AlphaEvolve (2025) works because an automated evaluator scores every edit.

**Conclusion.** Use Claude to translate (detector output → spec draft) and to write the fix.
Do not use it to decide whether a fix worked, or what the cause was, without a detector or a
scenario behind it. Before trusting any LLM-labelled cause, measure agreement with the
operator's labels on ES.11's 12 reviewed losses. Below 70% agreement, keep it as a drafting
aid only (threshold is a proposal).

### 4. Fix-against-scenario proposer mode

Shape the evolve proposal like a SWE-bench task. Input: the failing spec, its per-step order
trace, the relevant source files, and the whole suite. Output: one patch. Acceptance is
mechanical: the target spec flips from fail to pass on at least 3 of 4 variants, and every
other spec stays green. Only then does the patch go to full games. A bad idea costs about 2
minutes of scenario time instead of a 5-9 game fitness round. This applies Jev H12 (one
hypothesis per candidate, correctness tests before games). It also keeps the "promote the
tested bytes" rule (ES-E), because the scenario and the panel see the same patch.

### 5. Confirming on a few full games: count the cause, not the wins

Win rate cannot confirm one fix in 8-12 games. Even 60 games give a ±12-point interval at 50%.
A per-game cause count is much more sensitive. If S1's fix works, the "idle army near a visible
enemy structure" seconds per game should fall from some value to near zero. Supply-blocked
seconds behave the same way. Confirm a fix when (a) its detector rate drops on 8-12 panel
games and (b) the panel posterior does not show "probably worse". Rule (b) reuses ES.9's
P(worse) ≥ 0.85 bar. Win-rate gains are then measured on stacks of fixes at the stage gate,
where the sample is large.

### 6. Operator in the loop: flag → scenario

The ES.10 `flag` record already holds version, replay path, game time, class and note. Add
two things:

1. **A snapshot ring in the bot.** Every 10 game-seconds, write the raw own units and visible
   enemy units (type, position, HP, shields, energy, orders) and the strategic state to a
   per-game JSONL. That is a few KB per game. A flag then resolves to the nearest snapshot,
   with no replay playback needed.
2. **An extractor** (`scripts/scenario.py from-flag`). It cuts a 25-tile window around the
   flagged fight and writes a spec with those units at those positions. It sets HP with
   `debug_set_unit_value` and the bot's state through the override, and picks the opponent
   script from a small menu. Claude or the operator writes the pass rule in one line, such as
   "army walks up" or "producer dies first".

Replays alone are a weaker source. Tracker events lack most unit positions. Replay playback
needs the recording build, so Windows 98310 replays cannot be replayed on WSL 4.10. The
snapshot is limited to what the bot could see, which is fine: the bot's mistake was made on
that information. Upgrades are coarse (`debug_upgrade` raises all available upgrades by a
tier).

**First experiment.** Rebuild three April screenshots by hand as specs (T.10 at 12:42, T.11
at 7:52, T.3 at 6:23), each in under 30 minutes.

### 7. Opponents that find weaknesses (small-scale exploiters)

AlphaStar's league added main exploiters, which train only against the current main agent to
expose its flaws (Vinyals et al. 2019). RL exploiters are a "no" here (GPU budget). Three
cheap substitutes, in order:

1. **`AIBuild` variety.** The built-in AI exposes RandomBuild, Rush, Timing, Power, Macro and
   Air (`sc2api.proto`), and nothing in the project uses it (zero `AIBuild` hits). Rotate
   builds in the scoreboard and report per-build win rates. This costs no new code beyond a
   parameter.
2. **Scripted cheese bots.** sharpy-sc2's `dummies/` includes cannon rush, proxy zealot rush,
   DT rush, adept all-in, void ray, 12 pool, worker rush, roach burrow, lurkers and mutalisk.
   Whether sharpy runs beside burnysc2 7.1.3 is UNVERIFIED. If it does not, Claude can write
   3-4 single-file burnysc2 exploiters, one per diagnosed weakness. Any opponent that beats the
   champion in 3 of 4 games is an exploit, and the losses go to diagnosis. These also feed D13
   diversification.
3. **Adversarial scenario search.** Once a spec family exists, mutate its parameters (counts,
   positions, opponent script) and keep variants where the bot does worse than the a-move
   anchor. This is ACCEL's "edit high-regret levels" at toy scale, and each candidate costs
   about 20 s.

### 8. How game developers and bot authors do this

Unreal Engine's functional tests are set-up-a-situation tests. A test actor placed in a map
runs scripted checks, the test must call `FinishTest`, and automation runs every test on a
map. burnysc2 tests mechanics the same way with debug-spawned units on `Empty128`. Neither
judges behaviour by full matches. Engines and libraries use scripted situations with explicit
pass rules and keep full matches for balance and soak testing. This project should do the same.

## Rejected

- **An LLM judge of play quality or game outcome.** Round 2 measured outcome prediction from
  log features at chance. Without external feedback, self-correction does not help (Huang et
  al.).
- **Offline combat simulators as the oracle.** ares-sc2's CombatSim (sc2-helper, Rust, marked
  "WIP") and sc2combatsim approximate fights without full terrain or abilities. The real engine
  with debug spawning costs only seconds, so use the real engine.
- **PySC2 canonical mini-games.** They lean Terran, pysc2 is not a dependency, and none maps to
  a T-bug. Debug spawning on installed melee maps covers the need.
- **Authoring custom `.SC2Map` scenario maps.** Editor time, plus 4.10 compatibility risk.
  Melee maps plus debug commands cover the T-bugs. Revisit only for terrain the melee maps lack.
- **Single-client scenarios using `debug_control_enemy` against the built-in AI.** The built-in
  AI and the harness would both command the same units, and the effect on perception is
  unknown (the project already found `debug_show_map` changes perception).
- **RL exploiters or a league.** GPU hours.
- **Learned replay embeddings (TRACE, CRVAE 2026).** These need large replay corpora; rule
  detectors with lift come first.
- **Proving tactical fixes by win rate alone.** It lacks the power at this game budget (see
  idea 4).

## Effect on the current plan

- **ES.11 (operator reviews 12 losses): change.** The scenario suite gives T.4, T.10, T.11 and
  T.2.1 a mechanical disposition, and the macro scenario does the same for T.3, T.8 and T.9.
  The 12-loss review stays, retargeted to unknown causes and to labelling losses that calibrate
  the detectors and any LLM analyst.
- **T.1-T.12, T.2.1: change** "Depends on ES.11" to "Depends on the scenario harness". Fill each
  "Done when" with the spec, its variants and anchors, plus the do-no-harm panel. T.12 keeps
  its hybrid full-game check. T.1's threshold choice stays a games decision.
- **ES-G: change** "verified on the scoreboard" to "verified on its scenario, then confirmed by
  detector rate".
- **ES.10: keep and extend.** The `flag` record gains a snapshot reference. The evidence block
  gains the ranked detector lifts, not only raw findings.
- **ES-B scoreboard: keep.** Saving every loss's replay becomes a hard prerequisite of
  diagnosis. Add `AIBuild` rotation and save win replays too (lift needs wins).
- **EI.1-EI.4: keep for provenance.** EI.2's mechanical trace features should not be the
  diagnosis input; use replay tracker data and the snapshot ring.
- **Mini-game investigation (Phases H/I/J): replaced.** The answer is "regression suite for
  targeted fixes, plus a per-version scorecard". It is not a gate on random evolve candidates,
  which keeps the 2-gate lesson.
- **Evolve pool generation: narrowed.** Tactical proposals must arrive with a failing spec.
  Untested ideas without a spec stay in the pool only for strategic or macro changes.
- **T2 (PPO first):** the harness is independent of PPO and of ES.6-ES.13, so it can run in
  parallel. PPO can also use the specs as behaviour checks.

**What must be built first (in order):** (1) replay saving for every scoreboard game and a
results manifest; (2) the scenario worker, scripted opponent, spec format and order-trace
predicates, with S1-S3 and anchors; (3) `diagnose.py` with lift; (4) the fix-against-spec
proposer mode; (5) the snapshot ring and `from-flag` extractor.

**What would falsify the whole approach:** after 5 scenario-verified fixes, fewer than 4 move
their own detector on full games (scenarios do not transfer). Or a 60-game panel after those
fixes is no better at Stage 1 than before. That would mean the tactical layer is not what
limits strength, and the effort should move to strategy and macro (or PPO).

## Sources

- burnysc2 client debug API: https://github.com/BurnySc2/python-sc2/blob/develop/sc2/client.py
- burnysc2 damage test bot: https://github.com/BurnySc2/python-sc2/blob/develop/test/damagetest_bot.py
- burnysc2 test Dockerfile (SC2 4.10): https://github.com/BurnySc2/python-sc2/blob/develop/test/Dockerfile
- s2client-proto (`random_seed`, `AIBuild`, `RequestRestartGame` single-player only): https://github.com/Blizzard/s2client-proto/blob/master/s2clientprotocol/sc2api.proto
- s2client-proto map packs and Linux builds: https://github.com/Blizzard/s2client-proto
- sc2reader tracker events: https://sc2reader.readthedocs.io/en/latest/events/tracker.html
- sc2reader source (PlayerStatsEvent fields): https://github.com/ggtracker/sc2reader/blob/upstream/sc2reader/events/tracker.py
- zephyrus-sc2-parser: https://github.com/ZephyrBlu/zephyrus-sc2-parser
- Reflexion: https://arxiv.org/abs/2303.11366
- ExpeL: https://arxiv.org/abs/2308.10144
- Huang et al., LLMs cannot self-correct reasoning yet: https://arxiv.org/abs/2310.01798
- TextStarCraft II / Chain of Summarization: https://arxiv.org/abs/2312.11865
- Reflection of Episodes (2025): https://arxiv.org/abs/2502.13388
- LLM-PySC2 (NeurIPS 2025): https://arxiv.org/abs/2411.05348
- SwarmBrain: https://arxiv.org/abs/2401.17749
- RCACopilot: https://arxiv.org/abs/2305.15778
- LLM agents for root cause analysis: https://arxiv.org/abs/2403.04123
- AlphaEvolve: https://arxiv.org/abs/2506.13131
- SWE-bench (fail-to-pass task shape): https://arxiv.org/abs/2310.06770
- AlphaStar league and exploiters: https://deepmind.google/discover/blog/alphastar-grandmaster-level-in-starcraft-ii-using-multi-agent-reinforcement-learning/
- ACCEL: https://arxiv.org/abs/2203.01302
- sharpy-sc2 dummy opponents: https://github.com/DrInfy/sharpy-sc2/tree/develop/dummies
- ares-sc2 (CombatSim via sc2-helper): https://aressc2.github.io/ares-sc2 and https://github.com/danielvschoor/sc2-helper
- sc2combatsim: https://github.com/jgs03177/sc2combatsim
- TRACE replay analysis (2026): https://www.frontiersin.org/journals/artificial-intelligence/articles/10.3389/frai.2025.1724493/full
- Unreal Engine functional testing: https://dev.epicgames.com/documentation/en-us/unreal-engine/functional-testing-in-unreal-engine
- Local: `bots/v13/logger.py`, `bots/v13/observer.py`, `bots/v13/connection.py:85-96`, `bots/v13/decision_engine.py:225-247`, `src/orchestrator/selfplay.py:336-340`, `logs/game_2026-10-14T18-31-04.jsonl`, `docs/investigations/evolve-restructure-round2.md:239`
