# 01 - LLM-driven program evolution: what the best systems do, and what fits Alpha4Gate

Investigation 1 of 6 (shared brief: `BRIEF.md` in this folder). Date: 2026-12-05.
Read-only research. No code, plan or game was touched.

## Verdict

Every strong system in this field either has a cheap, near-deterministic evaluator or spends many evaluations on each candidate. None picks winners from 5 noisy samples, and that is what this loop does today.
The most valuable change is to **spend games only on exact diffs that have already passed a cheap targeted check, and to pool every game played by the same exact diff in one archive entry**. In practice that means a cascade (static, then scripted scenario, then smoke game, then panel) that feeds a scored-diff archive.
This keeps the parts of FunSearch, AlphaEvolve and DGM that survive a budget of about 100 games an hour: staged evaluation, a program database, and narrow, targeted edits. It drops the parts that need thousands of evaluations: islands, MAP-Elites, and high-volume sampling from cheap models.

## Ranked ideas

| # | Idea | What it changes in this project | Expected gain | Build (days) | Games to prove it | Risk | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | Exact-diff archive with pooled evidence | Each candidate is stored as an exact patch with a fingerprint of its target code, plus every game it ever played. Re-tests add games to the same entry. Promotion reads the pooled posterior, not one 5-game verdict. A stack becomes its own entry. | High. Closes "tested is not shipped". Lets near-misses earn certainty instead of being re-rolled from text. | 3-5 on top of ES.7 | 0 to build; about 200 for an A/A calibration (null diff re-tested) | Low | FunSearch, AlphaEvolve and DGM program databases; ShinkaEvolve repeated evaluation; round-2 natural experiment |
| 2 | Evaluation cascade with a scripted-scenario tier | Gates before any full game: static checks (whole-package ruff, mypy, import, AST null-diff), then 30-90 s burnysc2 scenarios built by spawning debug units (for example: stalkers on low ground, army idle in enemy base), then one short smoke game against Easy AI, then the panel. | High on waste: broken, null and non-firing candidates die without a full game. Medium on signal: tactical fixes get a low-noise check. | 5-8 (most of it is the scenario harness) | About 1 night: measure scenario run time and repeatability, plus a known-good and a known-broken anchor | Medium: scenario Goodhart, debug-spawn fidelity | AlphaEvolve cascade; OpenEvolve thresholds; DGM 10 then 60 then 200 tasks; EvoCurr; SMAC-R1 |
| 3 | Narrow mutation scope ("evolve blocks") | The proposer targets one named function or parameter block per candidate, tied to a failure class or T-bug. Output is a search/replace diff against that block, not free text for a sub-agent. | Medium-high. Small exact diffs compose, match a scenario, and fingerprint cleanly. | 2-3 | Mechanical proof: apply rate, conflict rate, diff size. No games needed. | Medium: big strategic ideas do not fit one block | FunSearch evolves one priority function; AlphaEvolve EVOLVE-BLOCK markers; ShinkaEvolve and OpenEvolve diff modes |
| 4 | Budget-honest selection | Fewer candidates with more games each: a two-stage race (about 8 games, then 30-40 for survivors) on the pooled archive. Size the pool from a power calculation (3-4 full-game candidates a night), not a fixed 10. | Medium-high. Turns the gate from a coin flip into a measurement. | 1-2 | Shown by arithmetic (below). Validate on one soak. | Low-medium: slower idea throughput | Power arithmetic; HexMachina scores each step over 30 games; DGM requires top-2 plus 200 tasks |
| 5 | Evidence-driven agentic author | Replace "Opus writes 10 texts, a sub-agent applies each" with one coding session per candidate. The session reads a real loss (trace, replay summary, operator flag), writes a scenario that reproduces it, fixes the code, runs the scenario, then submits the exact diff and the scenario. | High potential, unproven here | 3-5 once 2 exists | 300-600 games (HexMachina scale) for a fair comparison with the blind pool | Medium-high: agents over-claim, token cost, subscription limits | Compiled Agency (SC2 controllers that beat built-in AI); HexMachina Analyst ablation; Voyager; Eureka reward reflection |
| 6 | Scored-archive context in the proposer prompt | The prompt carries the best and the worst archive entries with intervals and the target block, plus a short running "lessons" note. | Medium, but only after 1 and 4 exist | 1-2 | Needs an A/B soak (about 2 nights) | Medium: launders noise if added before 1 and 4 | FunSearch best-shot prompting; AlphaEvolve context ablation; ShinkaEvolve meta-scratchpad; ADAS archive |
| 7 | Scenario-tested behavior library | Reusable verified behaviors (attack-move to point, kite, defend natural, retreat off low ground) become functions with their own scenarios. Evolution edits or composes these instead of raw macro code. | Medium, long term | 5+ (grows with use) | Through 2 and the panel | Medium: refactor cost in a 19k-line tree | Voyager skill library; SMAC-R1 and EvoCurr code-as-policy for SC2 micro |
| 8 | Cheap novelty pre-filter | Before apply, a local model or an embedding check rejects a candidate that repeats an archive entry. | Low. Dedup and null-diff already cover most of it. | 1 | 0 | Low | ShinkaEvolve novelty rejection sampling |

## Detail

### What the best systems actually do (mechanism and budget)

| System | What is evolved | Database and selection | Mutation | Prompt context | Evaluator and noise | Budget |
|---|---|---|---|---|---|---|
| FunSearch (Nature 2023) | One `priority` function inside a fixed skeleton | Islands. The worst half is reset every 4 h. Within an island, programs are clustered by score signature, and shorter programs are favoured. | Fast code model (Codey) writes a new function version | k=2 past programs, sorted by score, named v0, v1 | Deterministic scoring on inputs. Failing or timed-out programs are discarded. | About 10^6 samples. 4 of 140 runs found the size-512 cap set. |
| AlphaEvolve (2025) | Marked blocks (`# EVOLVE-BLOCK-START/END`), up to whole files | MAP-Elites plus islands | Diff blocks by default, full rewrite optional. Gemini Flash for volume, Pro for occasional quality. | Past programs and their scores, meta-prompts written by the LLM, optional LLM-graded feedback | Cascade: a candidate goes to the next stage only if it passes all earlier ones. Async pipeline. A single evaluation can cost "about 100 compute-hours". | "Thousands of LLM samples", against FunSearch's millions |
| OpenEvolve (open source) | Same as AlphaEvolve | 5 islands, 10% migration every 50 generations, MAP-Elites over complexity and diversity | `diff_based_evolution: true`. Ensemble of flash-lite (0.8) and flash (0.2). | 3 top programs, 2 diverse programs, artifacts (errors and evaluator output) | `cascade_thresholds` 0.5, 0.75, 0.9 | Examples run 50-460 iterations |
| ShinkaEvolve (Sakana 2025) | Programs | 2-4 islands. Parent sampling weighs fitness against number of children. | Diff, full rewrite and crossover (about 45/45/10). Bandit (UCB1) choice among several LLMs. | Archive programs plus a periodic meta-scratchpad of strategies that worked | Novelty rejection by embedding similarity (0.95) plus an LLM judge. Noisy AIME fitness averaged over 3 runs. | State-of-the-art circle packing in about 150 samples |
| ELM (2022) | Whole Python programs (Sodarace walkers) | MAP-Elites | LLM trained on code diffs as the mutation operator | Parent program | Simulator, cheap | "Hundreds of thousands" of programs |
| Eureka (2023) | Reward function code | Keep the best so far | 16 samples per iteration, environment source as context | "Reward reflection": training statistics of each reward component | Each evaluation is a GPU RL run in IsaacGym. Final results averaged over 5 PPO runs. | 5 iterations x 16 samples per run, 5 runs per task |
| Darwin Goedel Machine (2025) | The coding agent's own code | Archive of every agent. Parent chosen roughly by score and inversely by number of children. All keep a non-zero chance. | Agent edits itself | Its own evaluation logs | Staged: 10 tasks, then 50 or 60 above a 40% bar, then 200 for top-2 only. The bar was chosen from observed noise. | 80 iterations, about 2 weeks, about USD 22,000 per SWE-bench run |
| ADAS / Meta Agent Search (2024) | Agent designs in code | Growing archive | Meta-agent writes a new agent | Archive of past designs and scores | Benchmark score | Not checked |
| Voyager (2023) | Skill library of executable code | Library plus automatic curriculum | GPT-4 writes and revises code | Environment feedback, execution errors, self-verification | Minecraft runs | Not checked |
| AI Scientist v2 (2025) | Research experiments | Agentic tree search run by an experiment-manager agent | Code edits | Experiment results, VLM review of figures | Experiments | Not checked |
| HexMachina (Catan, 2025) | A Catan player in code | Best-so-far, with past players archived | Orchestrator, Analyst and Coder agents | Analyst reads game results | 30 games per evolution step. Seeded games are deterministic. | 10-20 steps, so about 300-600 games. 54.1% against 51.0% for the AlphaBeta bot, with overlapping intervals. Without the Analyst: 0%. |
| Compiled Agency / Gauntlet (2026 preprint) | A whole SC2 controller written from an empty file | One autonomous coding session; the program is frozen and then examined | Coding agent (Claude Code, Codex) | The agent runs its own games and instrumented scenarios | Sealed exam of 16 held-out games | Sessions of 0.2 h to several hours. Abstract: controllers beat "every fair built-in AI", and the newest model generation beat the strongest cheating tier. |

Body-level details for Compiled Agency were read through a summarising fetch: one session showed 16/16 at 0.2 h but shipped 12/16; Elite-tier sessions reached 12-16 of 16; the controller used the raw API with no bot framework. These are UNVERIFIED until someone re-reads the paper.

**Three patterns hold across all of them.**
1. The evaluator is cheap, deterministic or heavily averaged. Where it is noisy (DGM, ShinkaEvolve on AIME, HexMachina), the systems pay for it with repeats, staged bars tuned to the noise, or 30 games per step.
2. Edits are narrow and exact. The scored bytes are the kept bytes.
3. The proposer sees scored past attempts, and the strongest game-playing results come from agents that can run the game themselves (HexMachina's Analyst, Compiled Agency, Voyager, Eureka's reflection).

### What the loop does today (read from code)

- **Proposer.** `generate_pool` (`src/orchestrator/evolve.py:1726`) calls Opus with `_PROMPT_HEADER` (`:1421`). The prompt holds the parent name, the map, a mirror summary, 4,000-byte tails of `selfplay_<parent>_*.log` (`_read_log_tails`, `:1374`), a list of `.py` paths (not their contents), the guiding principles and an optional priors block. Claude returns about 10 free-text improvements, ranked by its own expected impact. They must touch disjoint files.
- **Apply.** `spawn_dev_subagent` (`src/orchestrator/evolve_dev_apply.py:233`; Opus, 900 s) edits a scratch copy of the whole tree from that text. It runs ruff and mypy on the changed files only.
- **Selection.** The candidate plays the parent for `--games-per-eval` games. The bucket is a strict majority (`_fitness_bucket`, `:506`), with an early stop. The scratch tree is deleted (`_safe_rmtree(cand_dir)`, `:681`). Close losses retry up to `_RETRY_CAP = 3` (`scripts/evolve.py:129`).
- **Stacking.** `_stack_apply_and_promote` (`scripts/evolve.py:2563`) snapshots vN+1 and re-applies each winner from its text with the sub-agent. Its only check is an import. It then commits, runs a regression against the parent, and may roll back.

In the terms used above, today's loop has:
- No program database: past diffs and scores are not kept.
- No cascade: the first real test is a full game.
- No narrow target: the whole 19k-line tree is in play, and a regex finds only 39 module-level numeric constants, so most tunables are inline.
- Re-authoring from text where the best systems use exact diffs.
- A 10-wide pool judged by about 5 games each.

### The budget gap, honestly

Each verdict below is a one-sided test of the candidate against its parent at 50%, with alpha 0.05 and power 0.8. These are standard normal-approximation figures.

| True candidate win rate against parent | Games needed | Hours at 100 games/h |
|---|---|---|
| 70% (a big fix) | about 36 | about 0.4 |
| 65% | about 67 | about 0.7 |
| 60% | about 152 | about 1.5 |
| 55% | about 616 | about 6 |

Today's bar passes a no-better candidate 50% of the time. It passes a true 60% candidate only 68% of the time. At 4/5 those figures become 19% and 34%.

An 8-hour night is about 800 games. That buys **3-5 honest full-game verdicts** on medium-sized gains, not 10 per generation. FunSearch's 10^6 and AlphaEvolve's thousands of samples are three to five orders of magnitude out of reach at the full-game tier.

**What survives the gap:**
- Staged evaluation, because it moves most rejections to tiers that cost seconds.
- The archive, because pooled games across generations are how a noisy evaluator becomes a usable one. ShinkaEvolve and Eureka average repeats, and DGM widens the task set for top agents.
- Narrow targeted edits, because they make the cheap tiers meaningful.
- An author that can run the game, because the scarce resource is good candidates, not many candidates.

**What does not survive:** quality-diversity grids, islands, open-ended parent choice, and bandit ensembles of cheap models. All of them assume evaluation is the cheap side.

### Idea 1 - Exact-diff archive with pooled evidence

**How:** extend ES.7's store `data/evolve_scored/<run-id>/<imp-id>/` into one persistent archive.
- Key each entry by a fingerprint of the normalized patch, following the Jev harvest H7 rule of "one assessment per candidate fingerprint".
- Store the exact patch, the parent, the target block, every game record (opponent, race, map, seat, result, trace path) and a Beta posterior.
- A retry adds games to the same entry instead of re-authoring.
- A stack is a new entry whose parts are listed, and it is scored on its own games.
- Promote from the archive's posterior, under ES.9's panel rule.

**Sources:** FunSearch and AlphaEvolve program databases, DGM's archive, ShinkaEvolve's 3-run averaging.

**First cheap experiment:** an A/A run. Re-submit an empty diff and the parent itself as two archive entries, and check that their pooled posteriors stay near 50% over about 200 games.

**Falsified if:** pooled posteriors of re-tested candidates do not move away from 50% faster than fresh 5-game verdicts. That would mean the effect sizes are below what the budget can see, and evolution at this tier should stop.

**Where I stand on earlier work:**
- Agree with round 2 that exact-diff replay (D1) is the successor.
- Disagree with `evolve-judging-alternatives.md` (A3, score 4) on one point. The archive's main value is evidence pooling, not prompt steering, and that use was never assessed. Its rejection of archive-as-prompt-inspiration still holds until ideas 1 and 4 exist.

### Idea 2 - Evaluation cascade with a scripted-scenario tier

**How:** four tiers, and each must pass before the next.
- **T0 static.** Whole-package `mypy --strict`, ruff, the import check, and the AST null-diff screen. Arm the existing `--screen-null-diff`. Cost is seconds.
- **T1 scenario.** A burnysc2 game against a built-in AI in which `debug_create_unit` builds a fixed situation, and the candidate's code must reach a checkable end state. Examples:
  - stalkers attack-walk to a point rather than move;
  - an army with no target returns home rather than idling in the enemy base;
  - the natural gets a defender when a zergling wave spawns.

  Only candidates that claim to touch that behaviour run that scenario. Each scenario also asserts that the changed lines executed, which is a coverage check.
- **T2 smoke.** One full game against Easy AI. It catches crashes, freezes and an idle bot.
- **T3 panel.** Full games, judged under idea 4.

**Sources:**
- AlphaEvolve: "evaluated on the next stage only if they achieve sufficiently promising results in all earlier stages".
- OpenEvolve: `cascade_thresholds`.
- DGM: 10, then 60, then 200 tasks.
- EvoCurr: an LLM designs verifiable intermediate SC2 tasks from recent failures.
- SMAC-R1: LLM-written decision-tree code for SC2 micro, with little environment interaction.

**First cheap experiment:** build 3 scenarios from the T.* bugs (attack-walk, idle-in-base, undefended natural). Measure:
- seconds per run;
- outcome agreement over 10 repeats;
- that v13 fails the scenario it is known to fail (a known-garbage anchor);
- that a hand-written fix passes (a known-good anchor).

Throughput, at a guess of several hundred scenario runs per hour, is UNVERIFIED; this experiment measures it.

**Falsified if:**
- repeats disagree more than about 20% of the time;
- or candidates that pass scenarios do no better on the panel than candidates that never ran one.

**Where I stand on earlier work:**
- The mini-game investigation's worries (Goodhart, false negatives, gate rot) are real. That is why scenarios here are a filter only for candidates that claim the behaviour, never promotion evidence.
- Round 2's finding that semantic whole-game features are null does not carry over, because a scenario is a controlled experiment, not a feature mined from a noisy game.

### Idea 3 - Narrow mutation scope

**How:**
- Mark a small set of evolvable blocks in the live tree: attack trigger and target choice in `decision_engine.py`, army return and retreat, natural defence in `fortification.py`, build placement, and a parameter block of thresholds pulled out of inline literals.
- The proposer must name one block and return a search/replace diff against it, plus the scenario or failure class it targets.
- The dev sub-agent is used only when the diff fails to apply. Even then its output is captured as the new exact diff.

**Sources:**
- FunSearch evolves only "the part governing the critical program logic".
- AlphaEvolve uses EVOLVE-BLOCK markers and diff output.
- OpenEvolve and ShinkaEvolve default to diffs. AlphaEvolve's ablation shows full-file context helps, so give the full file as context but constrain the edit.

**First cheap experiment:** replay the last pool's texts as block-targeted diffs, and measure apply rate, conflicts and lines changed. No games needed.

**Falsified if:** most good ideas from past pools cannot be expressed as one-block diffs, judged on the 41 promoted imps in git history.

### Idea 4 - Budget-honest selection

**How:**
- Use at most 3-4 full-game candidates per night.
- Stage A: about 8 games against the reduced panel. Drop anything at or under 3/8.
- Stage B: survivors go to 30-40 pooled games.
- Promote at ES.9's posterior rule. Size the pool from the table above and the remaining hours. The existing budget-fit code is the place for this.
- Unlike the successive-halving race the July investigation deferred, this one draws on pooled archive games. Its stage-A bar is a cheap screen, not a verdict.

**Sources:** the power arithmetic above; HexMachina's 30 games per step; DGM's top-2 plus 200 tasks.

**First experiment:** one soak with pool 4 and this race, compared on the ES scoreboard with the last pool-10 soak.

**Falsified if:** with matched games, the race promotes nothing the scoreboard confirms while pool-10 does.

### Idea 5 - Evidence-driven agentic author

**How:** for each failure class in the ES.11 loss review, give Claude Code one bounded session. It gets the loss evidence (trace, replay summary, operator flag), the scenario runner and the target block. It must:
1. reproduce the failure as a scenario;
2. fix the code;
3. show the scenario passing;
4. hand over the exact diff and the scenario as the candidate.

The sealed scoreboard stays out of its reach.

**Sources:**
- Compiled Agency: coding agents with environment access built SC2 controllers that beat fair built-in AIs, and environment access added "10 to 78 percentage points" over construction-only controls. (Abstract: verified. Body details: UNVERIFIED.)
- HexMachina: without the Analyst, the system fell to 0%.
- Voyager's feedback loop and Eureka's reward reflection.

**Warning from the same paper:** agents' own validation was thin and optimistic. That is why tiers T2 and T3 stay independent.

**First experiment:** 3 sessions on 3 reproduced T-bugs. Each output goes through the cascade and a 30-game panel.

**Falsified if:** agent-authored candidates do no better on the panel than blind-pool candidates at matched game cost.

### Idea 6 - Scored-archive context in the proposer prompt (later)

**How:**
- Show the 2-3 best and the 2-3 worst archive entries for the target block: diff, pooled record and 90% interval.
- Add a 10-line lessons note that a cheap model rewrites every few generations.

**Sources:** FunSearch's best-shot prompt; AlphaEvolve's "no context" ablation; ShinkaEvolve's meta-scratchpad; ADAS.

**Do this only after ideas 1 and 4.** Before then, the scores in the prompt are 5-game noise.

**Falsified if:** an A/B over 2 nights shows no difference in the T1 pass rate or the T3 posterior of proposals.

## Rejected

- **Islands and MAP-Elites as parent selection** (FunSearch, AlphaEvolve, OpenEvolve, ELM): they need thousands of evaluations to fill cells. At this budget it is about one archive member a night, which agrees with the July investigation's score of 3.
- **High-volume cheap-model sampling and LLM ensembles** (AlphaEvolve Flash/Pro, OpenEvolve 0.8/0.2, ShinkaEvolve UCB1): proposals are not the bottleneck; games are.
- **Open-ended parent choice from a full archive** (DGM): 80 iterations at about USD 22,000 and 2 weeks, with staged evaluation on cheap tasks. Branching from old parents multiplies games.
- **Eureka-style reward-code evolution for PPO**: each fitness evaluation is a full RL training run (GPU IsaacGym in the paper, hours of CPU here). Reward also does not reach rules-mode games.
- **ADAS meta-search over the evolve loop's own design**: there is no budget to score loop designs.
- **The full AI Scientist pipeline**: built to write papers. Only its "experiment manager" idea carries over, inside idea 5.
- **ELM-style or SMAC-R1-style training of a model on generated programs**: needs hundreds of thousands of programs or GPU fine-tuning.
- **PSRO / CSRO / PolicyEvolve populations of code policies**: they need many cross-matchups. The fixed built-in AI panel plus frozen anchors already plays that role here.
- **LLM-graded feedback scores as a gate input** (an AlphaEvolve option): round 2 found whole-game semantic and mechanical features null. Keep them log-only.
- **Crossover between diffs**: here this equals stacking. Allow it only as a new archive entry with its own games.

## Effect on the current plan

- **Keeps:**
  - ES.1-ES.5: the sealed scoreboard is the held-out exam that Compiled Agency shows must stay separate from development validation.
  - ES.8 and ES.9: panel and posterior rollback.
  - ES.11: the loss review, which becomes the source of scenarios.
  - EJ's posterior bar and `--screen-null-diff` (arm it as tier T0).
- **Changes:**
  - **ES.7:** the run-scoped store becomes a persistent archive keyed by patch fingerprint, with pooled games (idea 1).
  - **ES.10:** the evidence block gains archive entries, but only after idea 4 (idea 6).
  - **ES.12 and ES.13:** pool size and games per candidate come from the power table, not a pool of 10 at 5 games.
- **Adds:**
  - A scenario harness step after ES.6 and beside ES.11 (idea 2). The T.* bugs are its first suite.
  - An "evolve block" targeting step (idea 3).
  - An optional agentic-author mode once the harness exists (idea 5).
- **Replaces:** the mini-game investigation's open "gate or scorecard" question for tactical behaviour. Scenarios are a claim-scoped filter, never promotion evidence.
- **Removes:** nothing in the active plan. It confirms that proposal-space MAP-Elites, the operator portfolio and the QD archive stay rejected.
- **PPO.0:** unaffected.

## Sources

- FunSearch, Romera-Paredes et al., Nature 2023: https://www.nature.com/articles/s41586-023-06924-6 (read via PMC: https://pmc.ncbi.nlm.nih.gov/articles/PMC10794145/)
- AlphaEvolve, Novikov et al., 2025: https://arxiv.org/abs/2506.13131 (HTML: https://arxiv.org/html/2506.13131v1); blog: https://deepmind.google/discover/blog/alphaevolve-a-gemini-powered-coding-agent-for-designing-advanced-algorithms/
- OpenEvolve: https://github.com/algorithmicsuperintelligence/openevolve; default config: https://raw.githubusercontent.com/algorithmicsuperintelligence/openevolve/main/configs/default_config.yaml
- ShinkaEvolve, Sakana AI, 2025: https://arxiv.org/abs/2509.19349 (HTML: https://arxiv.org/html/2509.19349v1); code: https://github.com/SakanaAI/ShinkaEvolve
- Evolution through Large Models, Lehman et al., 2022: https://arxiv.org/abs/2206.08896
- Eureka, Ma et al., 2023: https://arxiv.org/abs/2310.12931 (HTML: https://arxiv.org/html/2310.12931v2)
- Darwin Goedel Machine, Zhang et al., 2025: https://arxiv.org/abs/2505.22954 (HTML: https://arxiv.org/html/2505.22954)
- ADAS / Meta Agent Search, Hu et al., 2024: https://arxiv.org/abs/2408.08435
- Voyager, Wang et al., 2023: https://arxiv.org/abs/2305.16291
- The AI Scientist-v2, Yamada et al., 2025: https://arxiv.org/abs/2504.08066
- GEPA reflective prompt evolution, 2025 (Pareto selection over instances, few rollouts): https://arxiv.org/abs/2507.19457
- Agents of Change / HexMachina (Catan), Belle et al., 2025: https://arxiv.org/abs/2506.04651 (HTML: https://arxiv.org/html/2506.04651v2)
- Compiled Agency: Coding Agents as Game AI Researchers, Huang and Xiao, 2026 preprint: https://arxiv.org/abs/2609.18996 (HTML: https://arxiv.org/html/2609.18996v2)
- EvoCurr, 2025: https://arxiv.org/abs/2508.09586
- SMAC-R1, 2024: https://arxiv.org/abs/2410.16024
- PolicyEvolve, 2025: https://arxiv.org/abs/2509.06053
- Code-Space Response Oracles, 2026: https://arxiv.org/abs/2603.10098
- Discovering Multiagent Learning Algorithms with LLMs (AlphaEvolve on game solvers), 2026: https://arxiv.org/abs/2602.16928
- Internal: `docs/investigations/evolve-judging-alternatives.md`, `docs/investigations/evolve-restructure-round2.md`, `docs/investigations/evolve-algorithm-redesign-investigation.md`, `docs/investigations/mini-game-role-investigation.md`, `docs/seeds/evolve-for-strength.md`, `docs/plans/master_plan.md` (ES.7-ES.13)
