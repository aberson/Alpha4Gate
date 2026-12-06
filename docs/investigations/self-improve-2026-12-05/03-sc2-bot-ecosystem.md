# 03 - The scripted SC2 bot ecosystem and external opponents

Investigation date: 2026-12-05. Read-only. Question: what makes strong community SC2 bots
strong, what Alpha4Gate can reuse instead of inventing, and what it should measure itself
against beyond Blizzard's built-in AI.

## Verdict

Before any more self-improvement, fix v13's combat and placement core by hand, using
community-standard primitives. Reading the code turned up concrete defects that are likely
root causes of several T steps. All units share one map-wide focus target, picked without
checking whether a unit can hit it. The attack target is only "enemy natural or enemy main",
with no sweep of other structures. Placement is a spiral around the pylon nearest the main.
Engagement thresholds are re-randomized every game. These are days of ordinary engineering,
with known-good references in MIT-licensed code (ares-sc2). A noisy evolve loop cannot reliably
find them. Then add a fixed panel of downloadable scripted bots, run through the existing
`BotProcess` runner on WSL SC2 4.10, beside the built-in AI. The loop should then tune bounded
parameters and build choices against that panel, not rewrite free-form code.

## Ranked ideas

| # | Idea | What it changes in this project | Expected gain | Cost (days) | Games to prove | Risk | Evidence |
|---|------|---------------------------------|---------------|-------------|----------------|------|----------|
| 1 | Per-unit, capability-aware targeting plus a structure sweep (port the ideas from ares `ShootTargetInRange`, `AMove` and `cy_pick_enemy_target`) | `micro.py` `generate_commands` and `select_target`; `bot.py` `_attack_target` and `_run_micro` | Large (UNVERIFIED in numbers). Targets the bug class behind T.4, T.7, T.10 and part of T.11 | 2-4 | About 100 per arm vs VeryHard to detect a 20-point shift; about 40 per arm for 30 points | Low | Code reading below; ares behaviour list |
| 2 | Stop re-rolling engagement thresholds every game: fix them to tuned constants, or seed them | `army_coherence.py`; `bot.py:251` `ArmyCoherenceManager()` has no seed | Small to moderate strength; lower variance in every measurement | 0.5 | Rides on the scoreboard | Very low | `army_coherence.py:47-66` |
| 3 | Placement solver: precomputed per-base build slots, a mineral-line keep-out, tech kept in the main region, slot reservation | `bot.py` `_build_structure`; new `placement.py` | Moderate. Removes T.3, T.8 and the "Can't find placement" retry storms | 3-5 | Visual check on 3 maps plus about 40 games for no regression | Low to medium | ares `placement_manager.py`; cython-extensions `placement_solver` |
| 4 | External bot panel: python-sc2 example bots, sharpy-sc2 dummies, ares example bot, optionally AI Arena downloads | Generalize `src/orchestrator/selfplay.py` `_build_bot_process` to take any launch command and race | Measurement, not strength. Seeded, race-diverse and style-diverse opponents | 1 for python-sc2 examples; +1-2 for sharpy; +1-2 for ares; +2-4 for arena downloads | 10-20 per opponent per checkpoint | Low (setup friction) | Repos and licences below |
| 5 | Ladder (AIE) maps on the WSL scoreboard | Scoreboard map list (plan decision RP9 is Simple64/96/128) | Measurement. Exposes ramp, natural and placement bugs that open maps hide | 0.5-1 | n/a | Low | local-play-bootstrap runs `AcropolisAIE` on its 4.10 image |
| 6 | Economy to community norms: worker cap, expansion timing, optional speed mining | `macro_manager.py` (`MAX_WORKERS = 44`, saturation-gated expansion) | Moderate against VeryHard and the Cheat levels (UNVERIFIED magnitude) | 2-3 | About 100 per arm | Medium (timing attacks punish greed) | ares `speed_mining.py`, `expansion_controller.py` |
| 7 | Engage/retreat from a combat estimate and remembered enemy units, not visible supply | `army_coherence.should_attack`/`should_retreat`; new enemy-memory module | Moderate. Addresses T.1 properly | 3-5 | About 100 per arm | Medium. The ares author warns the simulator is buggy | ares `combat_sim_manager.py` docstring |
| 8 | Terrain-aware staging and defence points: regions, chokes, high ground | `_get_staging_point`, `_defense_rally`, `fortification.py` | Moderate. Removes T.2.1 and helps T.9 | 3-5 | About 40 per arm, mostly on AIE maps | Medium (GPL library or own port) | MapAnalyzer API (`find_lowest_cost_points`, regions, chokes) |
| 9 | Rebuild the bot as a new tree on ares-sc2 | New `bots/vN` with its own Python 3.12 venv and the ares fork of python-sc2 | Possibly the largest; unknown | 15-30 | Full scoreboard | High: fork drift, GPL dependencies, Windows 98310 compatibility unknown | ares `pyproject.toml` |

## Detail

### What strong community bots are, and how they are built

- **The arena.** AI Arena (aiarena.net, also sc2ai.net) runs a 24/7 Elo ladder and yearly
  tournaments. Its SC2 container installs Linux **SC2 4.10**
  (`aiarena-docker-base/docker/Dockerfile.sc2` downloads `SC2.4.10.zip`; the match controller
  builds on `arenaclient-sc2-base:4.10-bookworm`). Its Python bot image is **Python 3.12** with
  `burnysc2>=7.0.1`, torch and stable-baselines3 preinstalled. The 2025 tournament map pool was
  ThunderbirdAIE, AcropolisAIE, InterloperAIE, EphemeronAIE, AutomatonAIE and AbyssalReefAIE.
  "AIE" maps are ladder maps re-saved to load on 4.10. This is the same SC2 build as the
  project's WSL substrate (base build 75689), so arena maps and arena bots match the WSL setup.
- **Who wins.** The 2025 tournament final was NegativeZero 3-0 Xena. Zozo was third, and the
  top 8 also included Eris, MicroMachine, SharkBot, BenBotBC and ThomTest. The races and
  languages of most of these bots could not be verified (UNVERIFIED): the arena site renders
  client-side, and its API needs a login. Verified: two top-16 entrants are built on Python
  frameworks. 12PoolBot is listed as built with ares-sc2, and SharpenedEdge is the bot that
  sharpy-sc2 was written for. MicroMachine, a Terran C++ bot built on CommandCenter, calls
  itself "the strongest bot amongst community made bots" (its README, a self-claim).
- **Rule-based or learned.** None of the bots verified above is learned end to end. The
  frameworks they use (ares, sharpy, Sharky, CommandCenter) are rule and behaviour libraries.
  Learning, where it exists, usually picks a build or strategy between games, for example from
  saved results in the bot's data folder (UNVERIFIED as a general claim). The academic picture
  matches: TStarBot2, built on hard-coded rules over hierarchical actions, beat built-in levels
  1-10 (arXiv 1809.07193). Hybrid agents keep scripted micro and learn only the high-level
  choice.

### The usual sources of strength for a Protoss bot at this level

Community practice, as shown by what the frameworks ship. The ares module list is the evidence
that these are standard, not exotic:

1. **Build-order execution** with exact timings and recovery when a step fails (ares build
   runner, sharpy build plans).
2. **Worker saturation and expansion timing.** Saturate to roughly 2 per patch plus 3 per gas,
   expand on a timing rather than only at saturation, transfer workers, and speed mining (ares
   `mining.py`, `speed_mining.py`, `expansion_controller.py`).
3. **Placement solver.** Precomputed per-base formations, walls, and reserved slots (ares
   `placement_manager.py`; cython-extensions `cy_find_building_locations`).
4. **Influence maps and safe pathing.** Ground and air grids with enemy weapon ranges added, so
   units path around danger and retreat to safe cells (ares `grid_manager`, `path_manager`;
   MapAnalyzer `add_cost`, `pathfind`, `find_lowest_cost_points`).
5. **Combat estimate** for engage and retreat (ares `can_win_fight` through the sc2-helper Rust
   simulator).
6. **Unit roles and squads:** attacking, defending, harass, scouting, reinforcements
   (ares `unit_role_manager`, `squad_manager`).
7. **Micro:** stutter-step when the weapon is ready (`cy_attack_ready`), shoot only what is in
   range, target fire on priority targets, keep damaged units safe (ares `StutterUnitBack`,
   `ShootTargetInRange`, `KeepUnitSafe`).
8. **Enemy memory and scouting-driven adaptation:** remember units that left vision, and react
   to scouted builds (ares `unit_memory_manager`, `intel_manager`).

### What v13 has, compared with that

The v13 modules (18.8k lines in all) are `bot.py`, `decision_engine.py`, `macro_manager.py`,
`micro.py`, `army_coherence.py`, `fortification.py`, `scouting.py`, `build_orders.py`,
`build_backlog.py`, `commands/` and `learning/`. Gameplay is about 3k of those lines; the rest is
API, dashboard and training plumbing.

- **Targeting (`micro.py:185-223`).** One `focus_target` is chosen from *all* visible enemy
  units: highest priority, then lowest HP. Every army unit on the map is ordered to attack it.
  Nothing filters on range, on whether the unit can attack that target (ground vs air), or on
  distance. Example: against Terran with a Medivac in vision, every Zealot is told to attack the
  Medivac (priority 10). Hypothesis (UNVERIFIED; one debug game would settle it): SC2 rejects
  the order, or the unit chases with no effect. Either way, melee units stand idle or walk
  instead of fighting. This fits T.7 ("move, attack move, don't really attack"), T.10 (idle
  army) and T.11 better than the command-churn theory the plan records. `_army` in `_run_micro`
  also includes Observers and High Templar, which get attack orders.
- **Kiting (`micro.py:198-214`).** Kiting runs only when the weapon is on cooldown and an enemy
  is within 5 tiles. The unit moves straight away from the enemy, with no pathing or
  influence, so it can kite into cliffs. Immortals and Colossi are in the kite set; Void Rays
  are kited although they channel.
- **Attack target (`bot.py:1324-1334`).** The target is the enemy natural, or the main above
  `PUSH_MAIN_SUPPLY`. Nothing sweeps other known structures or expansions. Once the natural is
  dead, the army attack-moves to an empty spot and idles there: a second plausible T.10 cause.
- **Engage and retreat (`army_coherence.py`).** The only inputs are the ratio of own supply to
  *currently visible* enemy supply, with no unit-type matchup and no memory. The thresholds are
  drawn from `random.Random(None)` in every game (`attack_supply_ratio` 1.0-1.5,
  `retreat_supply_ratio` 0.4-0.7, `retreat_to_staging` a coin flip). This was deliberate, to
  vary PPO training data, but it means each scoreboard game plays a slightly different bot. That
  adds variance the ES statistics do not model.
- **Staging (`compute_staging_point`).** A point on the straight line from own base to the
  nearest enemy structure, with no terrain check. This is the mechanism behind low-ground
  bleeding (T.2.1).
- **Placement (`bot.py:746-755`).** Everything except Nexus and Assimilator uses
  `self.build(unit_id, near=pylons.closest_to(start_location))`. That is python-sc2's spiral
  search with no zone, no mineral-line keep-out and no reservation, so builds cluster and spill
  into mineral lines and onto low ground (T.3, T.8).
- **Economy (`macro_manager.py`).** `MAX_WORKERS = 44`, 16 per base. Expansion waits until
  workers reach saturation minus 2 and 400 minerals are banked. The game-wide worker
  distribution is python-sc2's generic `distribute_workers()`, with no speed mining.
  Chronoboost goes to the Cybernetics Core and upgrade buildings first, never Warp Gates.
- **Scouting.** One probe to `enemy_start_locations[0]`. An `assess_enemy` threat score
  exists, but no build reaction is wired to a scouted opening.

### Gap 1: targeting and the structure sweep (port the idea; do not adopt the library)

- **How it works.** For each unit, choose a target from enemies it *can* attack
  (`can_attack_ground`/`can_attack_air`) that are in weapon range plus a small margin, ranked by
  a producer-first priority table (T.4). If none are in range, attack-move toward the squad
  target. When the squad target holds no enemy units, attack-move to the nearest known enemy
  structure, then to unscouted expansions. Use stutter-step only for units whose weapon is not
  ready: port `cy_attack_ready`'s logic, which accounts for weapon cooldown and the time to
  close the range gap.
- **Source.** ares `behaviors/combat/individual/shoot_target_in_range.py`, `a_move.py`,
  `stutter_unit_back.py` (MIT); cython-extensions `combat_utils.pyi` (GPL-3.0; port the idea,
  do not copy the code).
- **First cheap experiment.** One debug game against Terran VeryHard, logging per-step order
  results for Zealots while a Medivac is the focus target. That confirms or kills the root-cause
  hypothesis in about 3 minutes. Then build the fix and run 40 games per arm on VeryHard
  against Terran and Zerg.
- **Falsified if** the debug game shows Zealots fighting ground targets normally while a Medivac
  is the focus, *and* the 40-game arms show no win-rate change.

### Gap 2: placement (port the idea; adopt cython-extensions only if the GPL is accepted)

- Precompute, per owned base, a grid of 3x3 and 2x2 slots that excludes the mineral and gas
  hull and the ramp. Tech structures go only in main-region slots; production goes in the main
  or the natural. Reserve a slot when a probe is sent. ares `placement_manager.py` (MIT) does
  exactly this, including `static_defence` slots per base, which is the missing natural defence
  of T.9. Its solver comes from cython-extensions (GPL-3.0). A pure-Python version over
  `game_info.placement_grid` is about 300 lines and fast enough when computed once at game
  start.
- **Falsified if** screenshots on 3 AIE maps still show tech below the ramp or buildings in the
  mineral line.

### Gap 3: the external opponent panel (adopt)

The existing runner already speaks the ladder protocol. `docs/wiki/subprocess-selfplay.md`
documents `--GamePort/--LadderServer/--StartPort`, and burnysc2 `BotProcess` runs any executable
that accepts those flags. So no Docker is needed for Python opponents. The only code change is
letting `_build_bot_process` take an arbitrary launch command, working directory and race.

| Tier | Opponents | Licence / state | Setup on this machine |
|------|-----------|-----------------|-----------------------|
| A (hours) | python-sc2 `examples/`: protoss `warpgate_push`, `threebase_voidray`, `cannon_rush`; zerg `zerg_rush`, `hydralisk_push`, `onebase_broodlord`, `expand_everywhere`; terran `proxy_rax`, `mass_reaper`, `cyclone_push`, `onebase_battlecruiser`; `worker_rush` | MIT; upstream pushed 2026-11 | The project's own burnysc2 venv; wrap each with the ladder `run.py` pattern from `examples/competitive/` |
| B (1-2 days) | sharpy-sc2 `dummies/` (about 35 scripted bots): e.g. protoss `gate4`, `adept_allin`, `dark_templar_rush`, `proxy_zealot_rush`, `robo`, `macro_stalkers`; zerg `twelve_pool`, `roach_rush`, `macro_roach`, `lurkers`, `mutalisk`; terran `marine_rush`, `bio`, `banshees`, `two_base_tanks`, `battle_cruisers` | MIT; last commit 2025-08; README says Python 3.8/3.9/3.11; pins numpy<2 and protobuf<4; bundles its own python-sc2 submodule and a Rust `sc2pathlib` | A separate Python 3.11 venv in WSL (uv can install 3.11); `dummy_ladder_zip.py` builds ladder zips |
| C (1-2 days) | `AresSC2/ares-random-example` | MIT, but pulls GPL dependencies; needs Python 3.11-3.12 and the `august-k/python-sc2` fork | Separate Python 3.12 venv in WSL |
| D (2-4 days, optional) | AI Arena bots whose authors enabled public download | Per bot; `bot_zip_publicly_downloadable` is a real flag in aiarena-web | Run through `aiarena/local-play-bootstrap` (Docker Compose, images v0.8.0, SC2 4.10) under Docker in WSL, or run their binaries as `BotProcess`. C# bots need .NET and Java bots a JVM. Which top bots are downloadable is UNVERIFIED |

- **Panel suggestion.** For each race, one rush, one timing and one macro bot from tiers A and B
  (9 bots), plus the built-in AI. Play 10 games per opponent per checkpoint, about 3.5 hours at
  the brief's rate. Bot-vs-bot games accept a game `random_seed` (the spike used 42), which the
  built-in AI cannot use. The opponent bots' own randomness may remain (UNVERIFIED per bot).
- **Falsified (as a useful yardstick) if** v0 and v13 score within noise of each other on every
  panel bot. Then the panel does not separate versions and needs stronger members (tier D).

### Gap 4: maps

The plan's scoreboard uses Simple64/96/128, which have no real natural, mineral-line geometry
or arena-style ramps. Most T bugs are terrain and placement bugs, so open maps will under-report
them. AIE maps load on 4.10 (local-play-bootstrap's default match is `AcropolisAIE` on its 4.10
image). Whether they load on Windows build 98310 is UNVERIFIED.

### Libraries: adopt or port

| Library | Licence | Maintenance | Python | Verdict |
|---------|---------|-------------|--------|---------|
| ares-sc2 | MIT | Active (v3.16.2, 2026-11-28) | `>=3.11,<3.13` | Port ideas now; consider a full rebuild only after gaps 1-3 are measured |
| cython-extensions-sc2 | **GPL-3.0** | Active (0.20.1) | `<3.14`, wheels cp311-cp313 for Windows and Linux | Do not import into the MIT public repo without a licence decision |
| SC2MapAnalysis (MapAnalyzer) | **GPL-3.0** | Active (2026-10) | `>=3.10,<3.13`; git install only | Same licence issue; port region and choke ideas, or relicense |
| sc2-helper (combat simulator) | MIT | Pushed 2026-05; PyPI wheels only up to cp311 | 3.11 or older from PyPI | Usable only with a Rust build on 3.12 or later; ares itself calls it buggy |
| sharpy-sc2 | MIT | Slow (2025-08) | 3.8-3.11 | Use as opponents, not as a dependency |
| python-sc2 (burnysc2) | MIT | Active (7.3.0; project pins 7.1.3) | `<3.15` | Already used; the examples are free opponents |
| Sharky (C#) | **No licence** | Active | n/a | Do not reuse code |

Three blockers for adopting any of the libraries directly:

1. **Python version.** The Windows dev venv is 3.14, and every library above stops at 3.12 or
   3.13.
2. **python-sc2 fork.** ares pins the `august-k/python-sc2` fork, which has diverged from
   burnysc2 (65 commits ahead, 105 behind, checked 2026-12-05). The project's 98310 compatibility
   shim (`orchestrator.sc2_compat`) is written against burnysc2 7.1.3.
3. **Licence.** Alpha4Gate is a public MIT repo. Importing GPL-3.0 modules makes the
   distributed bot GPL-encumbered under the FSF reading (not legal advice).

Because each bot is its own subprocess, one bot tree *could* have its own 3.12 venv. But tests
and mypy run on 3.14, so a library-based tree is a real fork in tooling.

### T.1 - T.12: what a library or a ported idea removes

| Step | Removed by adopting ares (with MapAnalyzer) | Notes |
|------|---------------------------------------------|-------|
| T.1 max-supply override | Partly: `can_win_fight` supplies the "outgunned" check | Policy remains ours |
| T.3 tech on low ground | Yes: per-base formations, main-region slots | Or a 300-line port |
| T.4 producer targeting | No: `cy_pick_enemy_target` is not producer-aware | Small priority table; fix with Gap 1 |
| T.7 melee "don't really attack" | Largely: in-range, capability-aware targeting and `cy_attack_ready` | Likely root cause is the global focus target (Gap 1) |
| T.8 mineral-line structures | Yes: formations exclude the resource hull | |
| T.9 natural undefended | Partly: `static_defence` slots plus `ProtossStaticDefence` behaviour | When to build is still ours |
| T.10 army idles in enemy base | Largely: per-unit in-range targeting and an AMove fallback | Also needs a structure sweep (ours) |
| T.11 split army | Partly: unit roles and squads give the plumbing | "Reinforce the fight" policy is ours |
| T.12 Archon morph (hybrid) | No | Operator check |
| T.2.1 elevation-aware rally | Yes: MapAnalyzer regions and chokes, influence-grid safe points | |

### The blunt question

Yes. A few weeks of ordinary engineering on Gaps 1-3 and 6-8 should raise strength more than
any self-improvement loop could in the same time. Three reasons:

1. **The defects are identifiable by reading.** They have known-good reference implementations.
   The loop would have to rediscover them by luck, from text proposals.
2. **The loop cannot measure them.** At 5-9 games the gate passes a no-better candidate about
   50% of the time (brief). A 20-point improvement needs about 100 games per arm to confirm. The
   loop spends its budget on noise while the panel would show the fix directly.
3. **The structure fights the search.** Every proposal must fit a single global focus target
   and a straight-line staging point, so most "improvements" are patches on symptoms. The
   project's own T backlog shows this pattern.

Afterwards, the loop should be **aimed at a bounded, typed search space**, not at free-form
code:

- the engage and retreat constants (once they stop being random per game);
- the build-order table and opener choice per opposing race;
- the expansion timings and the unit-mix weights.

Score it against the fixed external panel plus the built-in AI. This agrees with the existing
investigations' diagnosis that the gate is noise. It disagrees with any plan that points the
loop at code before the mechanics are fixed. Mechanics are a one-time engineering debt; strategy
selection is where search pays.

## Rejected

- **Rebuild on ares now (idea 9).** Fork drift, GPL, Python 3.12 tooling and unknown Windows
  98310 behaviour. Revisit after Gaps 1-3 are measured.
- **sc2-helper combat simulator as the engage oracle.** No wheels past Python 3.11, and its own
  integrator documents wrong results; a heuristic will do first.
- **LadderManager / Sc2LadderServer** (MIT, last push 2023-09) and **aiarena-client** (archived
  2023). Superseded by local-play-bootstrap and sc2-ai-match-controller, and by the project's
  own `BotProcess` runner.
- **Submitting to the AI Arena ladder as the main yardstick.** Useful later as a public Elo, but
  the cadence is slow and outside the operator's control. A local panel answers faster.
- **Copying Sharky or other unlicensed code.** No licence means no reuse.
- **Learning micro end to end (pysc2-style).** GPU-scale; no here.

## Effect on the current plan

- **Keeps** ES.1-ES.4 (substrate, sealed scoreboard, Stage 0), ES.7 (promote scored code), ES.8
  and ES.9 (panel gate and rollback).
- **Changes** ES-B and RP9: add AIE maps on WSL; bring the "Stage 5 external opponents" forward
  as a parallel panel from Stage 1 (tiers A and B), not last.
- **Changes** ES.11: do not revalidate T.4/T.7/T.10/T.11 one by one. Replace them with one
  "combat core" step (Gap 1, including the structure sweep and the producer table). Replace T.3
  and T.8 with one "placement solver" step (Gap 2). Fold T.2.1 and T.9 into a terrain step
  (Gap 8). Fold T.1 into an engage-estimate step (Gap 7). Keep T.12.
- **Adds** a half-day step before any new version is scored: stop per-game threshold
  randomization in `ArmyCoherenceManager`. Stage 0 anchors are measured as they are.
- **Holds** ES.6, ES.10, ES.12 and ES.13 (evolve) until the mechanics steps land and show on the
  panel. Then point evolve at typed parameter and build-choice mutations rather than free-text
  code patches.
- **Removes or parks** G.1-G.4 (other races for our bot) for the strength goal. Race diversity
  is supplied by opponents.
- **PPO.0** is not decided here. It is consistent with PPO choosing build or engage options, not
  micro.

## Sources

- AI Arena 2025 tournament: https://aiarena.net/wiki/sc2ai-arena-2025-tournament/
- AI Arena maps: https://aiarena.net/wiki/maps/
- AI Arena getting started: https://aiarena.net/wiki/bot-development/getting-started/
- aiarena-web bot zip download rule: https://github.com/aiarena/aiarena-web/blob/HEAD/aiarena/frontend/views/bot_zip_download.py
- AI Arena docker base (SC2 4.10, Python 3.12, packages): https://github.com/aiarena/aiarena-docker-base
- local-play-bootstrap: https://github.com/aiarena/local-play-bootstrap
- sc2-ai-match-controller: https://github.com/aiarena/sc2-ai-match-controller
- awesome-sc2-ai: https://github.com/aiarena/awesome-sc2-ai
- Sc2LadderServer: https://github.com/Cryptyc/Sc2LadderServer ; aiarena-client (archived): https://github.com/aiarena/aiarena-client
- ares-sc2: https://github.com/AresSC2/ares-sc2 ; docs: https://aressc2.github.io/ares-sc2/
- ares combat sim warning: https://github.com/AresSC2/ares-sc2/blob/HEAD/src/ares/managers/combat_sim_manager.py
- ares python-sc2 fork: https://github.com/august-k/python-sc2
- ares-random-example: https://github.com/AresSC2/ares-random-example
- cython-extensions-sc2: https://github.com/AresSC2/cython-extensions-sc2 ; https://pypi.org/project/cython-extensions-sc2/
- SC2MapAnalysis: https://github.com/spudde123/SC2MapAnalysis
- sc2-helper: https://github.com/danielvschoor/sc2-helper ; https://pypi.org/project/sc2-helper/
- sharpy-sc2: https://github.com/DrInfy/sharpy-sc2
- python-sc2 (burnysc2) and examples: https://github.com/BurnySc2/python-sc2 ; https://pypi.org/project/burnysc2/
- MicroMachine: https://github.com/RaphaelRoyerRivard/MicroMachine
- Sharky: https://github.com/sharknice/Sharky
- TStarBots (rule-based TStarBot2 beats built-in levels 1-10): https://arxiv.org/abs/1809.07193
- Internal: `bots/v13/micro.py`, `bots/v13/army_coherence.py`, `bots/v13/macro_manager.py`,
  `bots/v13/bot.py`, `src/orchestrator/selfplay.py`, `docs/wiki/subprocess-selfplay.md`,
  `docs/plans/master_plan.md` (T.1-T.12, ES, RP9), `docs/seeds/evolve-for-strength.md`
