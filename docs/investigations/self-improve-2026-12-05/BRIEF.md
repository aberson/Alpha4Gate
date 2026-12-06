# Shared brief: better ideas for a self-improving SC2 bot (2026-12-05)

Read this first. It is the common context for six parallel investigations. Each
investigation has its own question (given in your prompt) and its own output file.

## The project

Alpha4Gate (this repository) is a Protoss StarCraft II bot built on
burnysc2 (python-sc2). It is mostly a rule-based stack (strategy state machine, macro,
tactics, micro) with a small PPO policy (SB3, 55-dim observation, 6 discrete strategic
actions) that is unused in default games, plus a Claude "advisor".

Each bot version is a frozen full copy of the code: `bots/v0` .. `bots/v13`;
`bots/current` points at v13. The last promotion was 2026-05-07.

The "evolve" loop (`scripts/evolve.py`, `src/orchestrator/evolve.py`) works like this:
Claude proposes a pool of about 10 improvement texts; a sub-agent applies each one to
a copy of the parent; the candidate plays the parent in a Protoss mirror on Simple64;
a simple majority of 5-9 games passes; winners are re-authored from their text and
stacked; a regression gate may roll back; the result is snapshotted as vN+1.

## What is known to be wrong (evidence in `docs/seeds/evolve-for-strength.md`)

- No proof v13 beats v0. Both win about 40% against the VeryHard built-in AI.
- The promotion gate is noise: a no-better candidate passes about 50% of the time.
- The code that was scored is deleted; the promoted code is re-written from text.
- Fitness is mirror self-play only: no built-in AI, no Zerg or Terran, one map.
- The Elo ladder is chained from parents and does not rank versions.
- PPO-only play was a dead end so far; reward patches do not reach rules-mode games.
- Known tactical bugs sit unfixed (master plan steps T.1 - T.12): low-ground bleeding,
  units moving instead of attack-walking, army idling in the enemy base, bad building
  placement, undefended natural.

## The current plan (`docs/plans/master_plan.md`, sections 16 and 17)

Goal since 2026-11-11: measurable playing strength on a fixed external scoreboard
(built-in AI, all three races, staged VeryHard -> CheatVision -> CheatMoney ->
CheatInsane). Phase ES builds the scoreboard, promotes the exact scored code, and adds
a built-in-AI panel gate with rollback. PPO is "under exploration" (PPO.0). Many
research tracks are parked. The operator now says the plan is "mostly the right
direction" but is not tied to any of it and wants better ideas.

## Hard constraints

- One Windows 11 desktop, 16 GB RAM, CPU-only training in practice. No cloud budget.
- A game costs about 2.2 minutes at normal headless speed. WSL Linux SC2 4.10 runs
  headless, about 4 games in parallel. Windows runs the current build (98310).
  So the budget is roughly 100 games per hour at best, a few thousand per week.
- The SC2 API allows 2 clients per game. No seed control for the built-in AI.
- Claude (subscription, via Claude Code) is available as a code-writing proposer.
  A hosted cheap model and local Ollama models also exist.
- One operator, hobby time. He likes watching games and flagging problems.

## Existing internal work (read what is relevant before searching the web)

- `docs/investigations/evolve-algorithm-redesign-investigation.md`
- `docs/investigations/evolve-judging-alternatives.md`
- `docs/investigations/evolve-restructure-round1.md`, `evolve-restructure-round2.md`
- `docs/investigations/ppo-design-space-2026-11-16.md`
- `docs/investigations/hydra-hierarchical-ppo-investigation.md`
- `docs/investigations/knowledge-distillation-pretraining-investigation.md`
- `docs/investigations/mini-game-role-investigation.md`
- `docs/investigations/soak-volume-statistical-robustness-investigation.md`
- `docs/seeds/` (evolve-for-strength, ppo-direction, jev-harvest, strength-viewer)
- `.claude/rules/evolve.md`

Do not repeat what these already conclude. Say where you agree, where you disagree,
and what is new.

## Rules for every investigation

- Read-only apart from your ONE output file. No git commands that write. Do not edit
  the master plan, code, or any other file. Do not start SC2, games, servers or
  training. Do not spawn sub-agents.
- Use web search for the external state of the art, including 2025 and 2026 work.
  Cite primary sources with URLs (papers, repos, official docs). Mark every claim you
  could not verify from a primary source as UNVERIFIED. A confidently wrong claim is
  worse than a blank.
- Judge every idea against the hard constraints. An idea that needs thousands of GPU
  hours is a "no" here; say so in one line and move on.
- Write for a reader who has not seen your working. Plain words, short sentences.

## Output file format (markdown, about 150-300 lines)

1. `## Verdict`: 5 lines at most. The single most valuable change, and why.
2. `## Ranked ideas`: a table. Columns: idea, what it changes in this project,
   expected gain, cost to build (days), games needed to prove it, risk, evidence.
3. `## Detail`: one short section per idea worth doing. How it works, the primary
   sources, what a first cheap experiment looks like, and what would falsify it.
4. `## Rejected`: ideas considered and dropped, one line each with the reason.
5. `## Effect on the current plan`: which existing plan steps this keeps, changes,
   replaces or removes.
6. `## Sources`: URLs.

## What to return in your final message

At most 12 lines: the verdict, the top three ideas in one line each, the biggest
surprise, and the absolute path of your output file. Nothing else.
