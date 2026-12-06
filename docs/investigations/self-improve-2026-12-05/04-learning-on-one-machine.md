# 04 - Learning on one CPU-only machine: where should ML sit?

Date: 2026-12-05. Read-only investigation. No games, training or code changes.
Question: where, if anywhere, should machine learning sit in Alpha4Gate so that it
measurably adds strength within a few thousand full games per week?

## Verdict

ML should sit around the rule stack as a tuner and a selector that learns from
scoreboard outcomes. It should not sit inside it as a policy, not yet. The most valuable change: make every
scoreboard game a logged experiment (the bot's numeric knobs, its opening and the
opponent race next to the result), then fit a small win-rate model over those knobs
and a per-race opening bandit. These learn a handful of numbers per game outcome,
so they fit a budget of 3,000 games a week. PPO learns a policy from the same outcomes and
has already failed once (421 games, 36% at difficulty 3). I disagree with "PPO first after the scoreboard".

## Ranked ideas

Statistical yardstick used throughout (no seed control, so comparisons are unpaired):
at a 40% baseline, detecting +15 points needs about 170 games per arm, +10 points
about 385 per arm, +5 points about 1,530 per arm (two-sided 5%, power 80%). A
few thousand games a week buys three or four 10-point confirmations, or one 5-point one.

| # | Idea | What it changes in this project | Expected gain | Build (days) | Games to prove it | Risk | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | Log-and-tune the rule knobs (response-surface / Bayesian optimisation) | Scoreboard rows record the knob values. A new candidate tree reads knobs from a file. A logistic or GP model picks a fixed setting | 0 to +8 pts (UNVERIFIED; the screen tells) | 2-3 | 600 screening + ~800 confirm | Low cost; a null result is likely enough to plan for | v13 already rolls 10 knobs at random each game; AlphaGo BO 50% to 66.5% self-play; GA-tuned StarCraft micro |
| 2 | Per-race opening bandit (Thompson sampling) | 3-4 authored openings per race, picked by past win rate, as ares-sc2 `WinrateBased` does | 0 to +15 pts in a weak race | 3-5 | 600 screening + ~800 confirm | Openings may be weak; may overfit the built-in AI | ares-sc2 build runner; RL strategy selection in Brood War bots |
| 3 | Supervised combat-outcome predictor for engage/retreat | Replace `own_supply >= enemy_visible_supply * ratio` in `army_coherence.py` with a learned P(win fight) | 0 to +10 pts | 5-8 | 3-5k lab fights (not full games) + ~800 A/B | Medium: lab fights lack terrain and fog | Lanchester predictor raised a Brood War bot's win rate; SC2CombatPredictor; ares `can_win_fight` |
| 4 | Learned win-probability from the bot's own logs | Fit on `bots/v13/data/training.db` (773 labelled games, 156k transitions) against the hand heuristic | ~0 direct; enables 3, 5 and a resign check | 1-2 | 0 | Low | Prior in-repo investigation (8 games was too few; 773 now exist) |
| 5 | PPO over army intent (the P3 spike) | Only after 1-3, warm-started from idea 3's predictor as teacher | Unknown | 10-15 | ~1,800 training + 120-800 eval | High | PPO-only dead end; Pang 2019 needed far more compute |
| 6 | Mine pro replays for opening candidates | Parse SC2EGSet with sc2reader (no SC2 engine) to write idea 2's arms | Feeds 2 only | 2 | 0 | Pro openings need execution the bot lacks | SC2EGSet, CC BY 4.0, ~17.9k replays |

## Detail

### The compute gap, one line each

| System | What it needed | Source |
|---|---|---|
| AlphaStar (2019) | 32 TPUv3 per agent for 44 days, several league agents (384 TPUv3 total per press, UNVERIFIED); supervised start from human replays (971k is often quoted, UNVERIFIED); up to 16,000 concurrent matches per agent | DeepMind blog; SCC paper's comparison |
| AlphaStar Unplugged (2023, offline RL) | ~1.4M games / 2.8M episodes (MMR > 3500, SC2 4.8.2-4.9.2), ~10^10 observations, minibatch 32,768; hardware not stated in the text read (UNVERIFIED). Best offline agents won 90% vs AlphaStar Supervised and 97-98% vs very_hard | arXiv 2308.03526 |
| TStarBot-X (2020) | 144 V100 + 13,440 CPU cores for 57 days; 309,571 ZvZ replays; Zerg only, one map | arXiv 2011.13729 |
| DI-star (2021) | Full run: SL on 56 A100 + 1,792 cores (~2 days, 160k replays), RL on 128 A100 + ~10,000 cores (~2 months). "One PC" guide: 32 GB RAM + 8 GB RTX 3070, 9,000 ZvZ replays, evaluated only vs level 3 | DI-star README and small-scale guide |
| SCC (2021) | Longest main agent ~58 days, ~1,000 concurrent matches per agent, 105,034 replays; "order of magnitude" less than AlphaStar; GPU count not found in text read (UNVERIFIED) | arXiv 2012.13169 |
| ROA-Star (2023) | 64 V100 + 4,600 CPU cores per agent (Table 1; extraction garbled, check PDF) | NeurIPS 2023 paper |
| mini-AlphaStar | "Commercial server with a GPU", "can hardly train on a laptop"; 2026 README: RL "has no usable model yet"; best supervised hybrid 45.6% strict vs level 3 | repo README |
| Pang et al. 2019 / Liu et al. 2022 (closest to us) | Hierarchical macro-actions + curriculum: 48 CPU cores + 8 K40 GPUs, 2 days (Pang); 4 GPUs + 48 threads (Liu). 93% vs level 7, but Protoss vs Terran, 64x64 map, restricted units | arXiv 1809.09095, 2209.11553 |

The gap is three to five orders of magnitude for every end-to-end neural agent. The
only small-scale successes hold a scripted executor fixed and learn a small
decision over macro-actions, with a GPU and ~10x our parallel games. Even the "one
PC" DI-star baseline needs an 8 GB GPU and only reports against level 3.

### What the PPO policy controls today, and how many knobs the rule stack has

- `bots/v13/decision_engine.py`: PPO picks one of six `StrategicState`s
  (`ACTION_TO_STATE`). In default `rules` mode it is never constructed
  (`bot.py:266`, only when mode is not rules and a model path is given). Everything
  that wins or loses fights (macro, coherence, micro, fortification) is rules.
- Knob count (rough, from a grep over v13 gameplay modules): about **40 named numeric
  constants** (e.g. `ATTACK_ARMY_SUPPLY=12`, `DEFEND_INTERRUPT_THRESHOLD=15`,
  `MAX_SUPPLY_ATTACK_THRESHOLD=180`, `PUSH_MAIN_SUPPLY=60`, `FINISHER_SUPPLY=100`,
  `BLEEDING_COMMIT_SECONDS=3.0`, `MAX_WORKERS=44`, `GATEWAY_PER_BASE=3`,
  `MAX_GATEWAYS=12`, `KITE_DISTANCE=5.0`, `GIVE_UP_PROB_THRESHOLD=0.05`), **10
  per-game randomised parameters** in `army_coherence.py`, and **~100+ inline
  literal thresholds** (e.g. the 0.75 supply-drop panic, the 45 s defend exit, gas
  `> 200` / `> 600` switches, `COLOSSUS_TARGET = 6`, carrier `< 3`). That is roughly 150
  numbers, of which perhaps 20-30 plausibly move win rate.
- **Surprise:** `Alpha4GateBot.__init__` builds `ArmyCoherenceManager()` with no seed,
  so every game since April has played with randomly drawn `attack_supply_ratio`
  (1.0-1.5), `attack_supply_floor` (15-25), `retreat_supply_ratio` (0.4-0.7),
  `coherence_pct`, `coherence_distance`, `staging_distance`, `fortify_trigger_ratio`,
  `defense_scaling_divisor`, `max_defenses` and `retreat_to_staging`. These feed both
  the decision engine's engage rule and fortification. The bot has been running an
  unanalysed random search. Its 449 JSONL logs record the draws, but I found no result or opponent in the
  log lines I inspected. So the old data probably cannot be joined to outcomes
  (UNVERIFIED; a timestamp join to `training.db` might work).
- **Second surprise:** the 8-slot build-order one-hot exists in the observation, but
  no `build_orders.json` exists under `bots/`, so default games always play
  `default_4gate()`. A "build-order selector" has nothing to select from yet.

### On the PPO-first ordering (T2, 2026-11-16)

I disagree with holding ES.6-ES.13 until a PPO build phase is planned. I agree with P1:
90 games is cheap and the right first question. Reasons:

1. PPO learns a policy from terminal outcomes of 15-20 minute games, through a
   six-state surface over a rule stack that already decides most of what matters.
   The 2026-04 soak (421 games, 36% at difficulty 3) and the unevaluated `v15.zip`
   (23,040 timesteps) are what that buys at this budget.
2. The P3 preregistration in the design-space survey caps training at 3 seeds x 6 h,
   about 1,800 games, then 120 evaluation games. 120 games cannot detect less than
   ~+18 points. A tuner or bandit spending the same 1,800 games learns 1-12 numbers
   and can be confirmed at 10 points.
3. The known losses are execution bugs (T.1-T.12: move instead of attack-move, low
   ground, idling in the enemy base). A policy on top learns to avoid states the
   bugs make bad; it cannot fix the bugs.
4. The survey's preferred surface, "army intent: attack/hold/retreat", is an
   engage/retreat classifier. Supervised learning on fight outcomes (idea 3) learns
   it with no credit-assignment problem. Do that first, then use it as PPO's teacher
   if it shows a gain.

The Hydra and distillation investigations are still skeletons with no findings.
Nothing there argues for PPO first.

### 1. Log-and-tune the rule knobs

How: (a) ES.2's row gains a `bot_params` field: the rolled coherence dict plus any
knob overrides and the opening id. (b) A candidate tree (never a frozen one) reads
knob values from a JSON file named by an environment variable, defaulting to
today's behaviour. (c) Screening: 600 games of that tree vs VeryHard, 200 per race,
knobs drawn by Latin hypercube over today's ranges widened ~30%, plus ~10 named
thresholds. Fit logistic regression (main effects + race), then a GP classifier or
batch Bayesian optimisation for a second round of 300 if a slope is clear.
At n = 600 and p = 0.4, a full-range effect of about 0.6 log-odds (~14 points) on one knob
shows at ~2 standard errors. Small effects will not show. That is fine: only large effects are worth shipping.
(d) Confirm: the fitted point vs the randomised baseline, 400 + 400, using Fishtest-style SPRT
to stop early. Tune on WSL 4.10, confirm on Windows 98310 (T1), because the patch
balance differs.
Sources: AlphaGo Bayesian optimisation (50% to 66.5% self-play); Liu/Louis GA on 14
micro parameters; NTBEA on microRTS; CLOP for noisy win-rate tuning.
Falsified if: no knob has a slope above 2 SE in the screen, or the confirm run
shows less than 5 points.
CMA-ES, PBT and SPSA are the same idea with worse sample use here (see Rejected).

### 2. Per-race opening bandit

How: Claude authors 3-4 openings per matchup (e.g. 2-gate expand, 3-gate blink,
robo expand, the current 4-gate), checked by idea 6 against pro timings. A selector
picks per game by Thompson sampling on Beta posteriors per race. Context is only the
opponent race: the built-in AI's build is random and unobservable at game start.
First experiment: a fixed allocation, 4 openings x 3 races x 50 = 600 games at
VeryHard, which flags any opening ahead by about 20 points or more within a race. Then the bandit runs in every scoreboard and
evolve game, and the per-race best is confirmed against `default_4gate`, 400 + 400.
Sources: ares-sc2 `BuildSelection: WinrateBased` with `MinGamesWinrateBased`; Tavares et al.
(Brood War, 25 builds) treat strategy selection as RL. Falsified if no opening beats
4-gate by 10 points in any race after the confirm. A later step makes the context
mid-game scouting features (a contextual bandit at the ~4-minute decision).

### 3. Supervised combat-outcome predictor (engage/retreat)

How: a dev-only "fight lab" game spawns two armies with `debug_create_unit` on an
open map, attack-moves them together, records compositions, upgrades and the
outcome (winner, remaining supply). Debug spawning is perception-affecting, which
the bot-runtime rule allows for isolated dev runs that do not feed training of a played policy.
Fights take seconds of game time, so a few thousand per hour across 4 WSL
instances is plausible (UNVERIFIED; measure first). Train a logistic or gradient-boosted
model on CPU in seconds. Baselines: today's supply ratio and a Lanchester square-law
formula. Offline gate: held-out Brier/accuracy beats both. Then wire it into
`should_attack` / `should_retreat` in a candidate tree and A/B 400 + 400 at VeryHard.
Alternative: ares-sc2's `can_win_fight` (sc2-helper CombatSim, Rust, marked WIP).
Compatibility with burnysc2 7.1.3 is UNVERIFIED.
Sources: Stanescu et al. 2015 (a Lanchester-based predictor used to decide attack or retreat
raised a bot's tournament win rate over a simulation-based one); SC2CombatPredictor
(~96% on marine-vs-marine only). Falsified if offline it cannot beat the supply ratio,
or the A/B is under 5 points. Fix T.1 (low ground) first, or the lab-to-game gap will
hide the gain.

### 4. Learned win-probability from logs

Fit a game-level-split logistic/GBM on the 773 labelled games in v13's
`training.db`. Most are PPO-era games at difficulty 3-5, so expect distribution shift.
Compare with `winprob_heuristic.score` on AUC and Brier. No strength by itself.
Uses: a calibrated resign trigger (`give_up.py` resigns on the uncalibrated
heuristic: check the scoreboard's resign rate in losses), the viewer, idea 3's
features, and a later PPO potential term. Zero games.

### 5. PPO army intent (kept, moved later)

Keep the survey's P3 design, but enter it only if idea 3 shows a gain. Use the
predictor as the imitation/KL teacher. Budget as the survey states (~1,800 training
games), and evaluate with at least 385 games per arm, not 60 pairs, if the claim is +10.

### 6. Replay mining for openings

SC2EGSet (~17.9k pro tournament replays, CC BY 4.0) parses with sc2reader without the
engine, so the SC2 version does not matter. Extract PvP/PvT/PvZ build timings to
write idea 2's arms. This is data for Claude to author code, not behaviour cloning.

## Rejected

- AlphaStar / TStarBot-X / SCC / ROA-Star / DI-star-scale league training: hundreds of GPUs for weeks.
- AlphaStar Unplugged-style offline RL on human replays: ~10^10 observations; decoding needs SC2 4.8-4.9 binaries; the actions do not map onto a 6-state rules surface.
- Behaviour cloning of a neural policy from public replays (the distillation investigation's idea): same mismatch; Blizzard packs need the AI/ML licence and their builds differ from ours.
- DI-star "one PC" and mini-AlphaStar: need a GPU and report results only around level 3.
- CMA-ES or PBT over full games: a population of 8-12 at ~50 games each is ~600 games per generation and needs tens of generations.
- SPSA over many knobs: chess tuning used 30k-100k games. Fine later for 2-3 knobs after idea 1 narrows them.
- Training in SMAX / JaxMARL: units are discs, no shields, 4 unit types, per-unit control foreign to this stack; its speed-ups were measured on an A100.
- Hydra / learned mixture-of-experts: needs several trained experts first; brittle at CPU scale.
- LLM-in-the-loop play: TextStarCraft II (GPT-4 Turbo 60% vs level 5 over 20 games); HIMA (48% PvP at level 7, but 4 H100 for fine-tuning, an A6000 for inference, 22.5 s per call); SwarmBrain (no numbers on its abstract page); LLM-PySC2 (hallucinated decisions). Seconds-per-call latency would halve games per hour and spend subscription limits. Keep Claude offline as proposer and author.
- Claude-advisor distillation: the advisor's batch/hybrid path is known-broken, and it is off in scored games.
- Mini-games as gate or reward: replaced by idea 3's narrow fight lab.

## Effect on the current plan

- **Keep:** ES.1-ES.5 as written. ES.2 gains one change: record `bot_params` (rolled
  coherence dict, knob file hash, opening id) in each row. ES.4's 180 games then also
  serve as a first small screen.
- **Change T2:** PPO.0 ends after P1 (90 games) with a recorded result, not a PPO
  build phase. Release ES.6-ES.13. Insert new steps before any PPO build: TUNE.1
  (knob file + screen, idea 1), TUNE.2 (openings + bandit, ideas 6 and 2), TUNE.3
  (fight lab + predictor, idea 3), and win-probability (idea 4) as a Direct task.
- **Order:** T.1-T.12 bug fixes go before or beside idea 3. The ES.11 loss review
  decides which ones remain.
- **Keep held:** E.0-E.6, M1/M2, 6.1-6.3, ER.8, 7.6. Re-enter only through idea 5's trigger.
- **Close as not-now:** the Hydra and distillation investigations (both still skeletons).
- **Evolve:** tuned knobs and the bandit's posteriors are part of the tested artifact,
  so ES.7's "promote what was scored" must include the knob file.

## Sources

- AlphaStar: https://deepmind.google/discover/blog/alphastar-grandmaster-level-in-starcraft-ii-using-multi-agent-reinforcement-learning/ ; https://www.nature.com/articles/s41586-019-1724-z
- AlphaStar Unplugged: https://arxiv.org/abs/2308.03526 ; https://github.com/google-deepmind/alphastar/blob/main/alphastar/unplugged/README.md
- TStarBot-X: https://arxiv.org/abs/2011.13729
- DI-star: https://github.com/opendilab/DI-star ; https://github.com/opendilab/DI-star/blob/main/docs/guidance_to_small_scale_training.md
- SCC: https://arxiv.org/abs/2012.13169
- ROA-Star: https://papers.neurips.cc/paper_files/paper/2023/file/94796017d01c5a171bdac520c199d9ed-Paper-Conference.pdf
- mini-AlphaStar: https://github.com/liuruoze/mini-AlphaStar
- Pang et al. 2019: https://arxiv.org/abs/1809.09095 ; Liu et al. 2022: https://arxiv.org/abs/2209.11553
- AlphaGo Bayesian optimisation: https://arxiv.org/abs/1812.06855
- CLOP: https://hal.archives-ouvertes.fr/hal-00750326 ; NTBEA: https://arxiv.org/abs/1802.05991 ; Planet Wars tuning: https://arxiv.org/abs/1901.00723
- Stockfish SPSA / SPRT: https://official-stockfish.github.io/docs/fishtest-wiki/Fishtest-Mathematics.html ; https://chessprogramming.org/Stockfish%27s_Tuning_Method ; https://github.com/zamar/spsa
- GA-tuned StarCraft micro: https://www.cse.unr.edu/~simingl/papers/publish/CIG2014IMPFMicro.pdf
- Strategy selection (Brood War): https://arxiv.org/abs/1811.08568
- ares-sc2: https://github.com/AresSC2/ares-sc2 ; https://aressc2.github.io/ares-sc2/tutorials/build_runner.html ; sc2-helper: https://github.com/danielvschoor/sc2-helper
- Lanchester combat prediction: https://ojs.aaai.org/index.php/AIIDE/article/view/12780 ; SC2CombatPredictor: https://github.com/lschmelzeisen/SC2CombatPredictor
- SMAX / JaxMARL: https://arxiv.org/abs/2311.10090
- TextStarCraft II: https://arxiv.org/abs/2312.11865 ; LLM-PySC2: https://arxiv.org/abs/2411.05348 ; SwarmBrain: https://arxiv.org/abs/2401.17749 ; HIMA: https://arxiv.org/abs/2508.06042
- SC2EGSet: https://arxiv.org/abs/2207.03428 ; https://zenodo.org/records/17829625
- Blizzard s2client-proto (replay packs, licence): https://github.com/Blizzard/s2client-proto
- SB3-Contrib MaskablePPO (via the prior survey): https://sb3-contrib.readthedocs.io/en/master/modules/ppo_mask.html
