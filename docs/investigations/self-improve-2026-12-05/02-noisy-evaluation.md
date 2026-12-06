# 02 — Sample-efficient selection under noise (2026-12-05)

Question: with about 100 noisy win/loss games per hour, what is the best design for (a) deciding
whether a candidate beats the incumbent and (b) tracking strength on a scoreboard? All numbers
below were computed for this report (exact binomial sums, numerical Beta integrals and Monte Carlo
runs of 4,000-20,000 per cell; scripts in a scratch folder outside the repo, method shown in
Detail D0). Draws and crashes count as losses, matching the plan's intention-to-test rule.

## Verdict

1. Stop judging candidates by mirror self-play. Score each candidate directly on the built-in-AI
   panel (stage difficulty, all races, explicit AI builds) against a pooled incumbent reference
   of 300 or more games. Use a two-look rule: at 20 games, stop unless the candidate is at or above the
   incumbent's rate. At 60 games, pass if it is 5 points or more above that rate.
2. Why: per game, this test is exactly as informative as head-to-head. Detecting +10 points needs
   158 games either way. It also measures the real goal. A null candidate passes 22% of the time instead of 50%.
   A 10-point-worse candidate passes 0.8% instead of 32%. It costs about 40 games per decision.
3. Confirm the stacked passers once a week with an SPRT (+0 vs +10 points, alpha 0.05, beta 0.10,
   about 100-120 games), and rank versions with one static Bradley-Terry fit over all games.

## Ranked ideas

| # | Idea | What it changes here | Expected gain | Build (days) | Games to prove it | Risk | Evidence |
|---|---|---|---|---|---|---|---|
| 1 | Two-look AI-panel gate vs a pooled incumbent reference | Replaces the mirror majority-of-5-9 fitness gate and the 12-vs-12 panel rollback (ES.9) | Null pass 50% -> 22%; -10-point pass 32% -> 0.8%; +10 pass 68% -> 75%; about 40 games/decision | 2-3 | A/A run: 5 byte-identical candidates (~200 games) should show about 1 pass | Reference drift between substrates; must use exact scored bytes (ES.7) | D1, D2, computed |
| 2 | Weekly stack confirmation by SPRT | Promotion happens only after confirmation, so per-promotion rollback goes away | False promotion of a null stack ~5%; true +10 stack confirmed ~91% | 1-2 | Built into the protocol | Stack interactions; needs a cap of 4 passers per stack | D3, Fishtest STC->LTC pattern |
| 3 | Static Bradley-Terry (BayesElo-style) scoreboard | Replaces the chained parent Elo ladder; AI levels are fixed anchors | Ranks frozen versions honestly; about 200 games/version for +-25 Elo SE | 1-2 | Refit on Stage 0's 180 games | Non-transitivity hidden in one number; report per race too | D4 |
| 4 | Stratified schedule: explicit `AIBuild` x race x map blocks, seed recorded | Scoreboard and panel schedules | 10-20% fewer games for the same precision; build coverage guaranteed | 1 | Compare stratified vs pooled variance on the first 300 games | Little; the API supports it | D5 |
| 5 | Measure the distribution of proposal effects (empirical Bayes) | Tunes the gate after about 30 decisions | Decides whether a lenient or a strict gate gains more strength per week | 0.5 | Comes free from idea 1's first looks | Small-sample deconvolution is rough | D6 |
| 6 | Early call of decided games (mercy rule) | Worker ends a game when the outcome is settled | Wall-clock, not games; size unknown until game durations are counted | 1 | Count durations and resign times in existing logs | A wrong call flips an outcome | D7 |
| 7 | Mixed opponent panel: built-in AI + frozen anchors + 2-3 external bots | Adds a log-only guard against fitting the built-in AI | Catches non-transitive regressions the AI panel cannot see | 2-4 | 20 games per external bot per confirmation | External bot setup and licences | D8 |
| 8 | Truncated games scored by a frozen win-probability model, bias-corrected (PPI) | Experiment only | 11-39% fewer game-minutes if the model's correlation with outcome is 0.9 or more | 3-5 | Needs about 500 labelled full games first | Bias if the model is in the candidate's code | D7 |
| 9 | Pentanomial seat-swapped pairs in the mirror | Only if mirror games are kept for anything | 0-30% fewer games depending on seat effect (unknown, probably small on Simple64) | 1 | Measure pair correlation on 100 pairs first | Mostly moot once the mirror is no longer the gate | D5 |

## Detail

### D0. How the numbers were computed

- Fixed-n tests: the smallest n and pass mark k such that P(Bin(n,p0) >= k) <= alpha and
  P(Bin(n,p1) >= k) >= 1-beta, found by exact search (`scipy.stats.binom`).
- SPRT: Wald's test on Bernoulli games with log-likelihood ratio steps ln(p1/p0) for a win and
  ln((1-p1)/(1-p0)) for a loss. Bounds are ln(beta/(1-alpha)) and ln((1-beta)/alpha). The test was
  simulated 8,000-20,000 times per cell, which gives the mean, median and 95th-percentile game counts.
- Planned panel gate: P(p_new < p_inc) under independent Beta(1+w, 1+l) posteriors, computed by
  numerical integration for every 12-game x 12-game outcome, then weighted by binomial pmfs.
- Stage rule: exact convolution of the three per-race binomials, truncated at the 10/20 floor.
- Elo standard error: SE = (400/ln 10) / sqrt(n p (1-p)) (delta method).
- "Win-rate points": +10 points means 40% -> 50% against the AI, or 50% -> 60% head-to-head.
  Both are about +70 Elo, and both need the same game counts below.

### D1. What each current and planned rule actually does

Today's fitness gate (strict majority, head-to-head mirror):

| Games n | P(pass), equal | +5 pts | +10 pts | +20 pts | -10 pts (harmful) |
|---|---|---|---|---|---|
| 5 | 0.500 | 0.593 | 0.683 | 0.837 | 0.317 |
| 7 | 0.500 | 0.608 | 0.710 | 0.874 | 0.290 |
| 9 | 0.500 | 0.621 | 0.733 | 0.901 | 0.267 |

Adding games never lowers the 50% null pass. This repeats the July finding (`evolve-judging-alternatives.md`).
The new point is the harmful column: a change that costs 10 points still passes about 3 times in 10.

The planned panel gate (ES.9: roll back if P(new < incumbent) >= 0.85, 12 new games vs the
incumbent's cached 12):

| True change of the new version | -20 | -10 | -5 | 0 | +5 | +10 |
|---|---|---|---|---|---|---|
| P(rollback), incumbent true 40% | 0.490 | 0.290 | 0.212 | 0.149 | 0.100 | 0.064 |

The plan's "about 15% false rollback" is correct. But the gate catches only 29% of 10-point
regressions and 49% of 20-point ones. Worse, the incumbent's 12 games are cached and reused.
The false-rollback rate for an equal version therefore depends on how lucky that one cached sample was:
0.2% if the incumbent scored 3/12, 2% at 4/12, 8% at 5/12, 23% at 6/12 and 44% at 7/12. Every
promotion in a run shares the same draw, so the errors are correlated, not independent.

Stage 1 rule (20 games per race, pass if overall >= 36/60 and each race >= 10/20):

| True win rate (each race) | 50% | 55% | 60% | 65% | 70% | 75% |
|---|---|---|---|---|---|---|
| P(pass) | 0.064 | 0.222 | 0.494 | 0.768 | 0.930 | 0.986 |

Uneven profiles: (75, 60, 45) passes 0.309; (70, 70, 40) passes 0.209. A bot that truly wins 60%
passes about half the time. That is acceptable for a milestone if it is described that way. A
second independent 60-game run on pass cuts false passes at a true 50% to 0.4%, but a true 65% bot
then passes both runs only 59% of the time.

Champion challenge (>= 6/10 against each of v11, v12, v13): an equal challenger passes 5.4%, as the
plan says. But a +10-point challenger passes only 25.4% and a +20 one 61.4%, so the test cannot find a
moderately better old anchor.

### D2. Games needed by each method (the core table)

Fixed-n, exact one-sided binomial test (alpha 0.05):

| True difference | Head-to-head, power .80 / .90 | vs AI with known incumbent rate, .80 / .90 | vs AI, both measured fresh (two-sample), .80 / .90 |
|---|---|---|---|
| +5 pts (~35 Elo) | 620 / 866 | 604 / 840 | 2,416 / 3,346 total |
| +10 pts (~70 Elo) | 158 / 213 | 158 / 214 | 610 / 846 total |
| +20 pts (~145 Elo) | 37 / 53 | 42 / 56 | 154 / 212 total |

Wald SPRT with bounds [0, +d] (alpha 0.05, beta 0.10). Mean games, with the 95th percentile in brackets:

| Bounds | True = d/2 worse | True = incumbent | True = d/2 better | True = +d |
|---|---|---|---|---|
| +5 pts | 222 (495), passes 0.2% | 395 (1,010), passes 4.8% | 658 (1,780), passes 44% | 473 (1,113), passes 90% |
| +10 pts | 57 (126) | 103 (260), passes 4.7% | 171 (455), passes 44% | 122 (284), passes 91% |
| +20 pts | 15 (32) | 28 (70), passes 3.4% | 48 (126), passes 43% | 34 (80), passes 92% |

With alpha = beta = 0.05, the +10 row becomes 136 games under H0 and 135 under H1. Head-to-head
numbers are within about 7% of the vs-AI numbers in every cell.

Three conclusions:

1. **5-point effects cannot be detected per candidate here.** Detecting one takes 400-870 games,
   about 4-9 hours of the whole rig for one decision. Fishtest detects 2 normalized-Elo gains only by playing about 90,000
   games per stage (example commit: STC 89,472 games, LTC 95,880). Its games cost seconds; ours cost
   2.2 minutes.
2. **10 points is the realistic resolution**, at 100-160 games for a controlled test or about 40 games
   for a lenient screen.
3. **Comparing two fresh samples costs 4 times as much as comparing against a known reference** (610 vs 158).
   The planned 12-vs-12 design is the expensive one, and it is run at a size where its power is tiny. A
   pooled reference fixes this. Each incumbent game is reused across every candidate test. Reference
   uncertainty costs little once it holds 300 games. In simulation (SPRT [0,+10], cap 150), the
   null pass was 3.3% with an exact reference, 4.7% with 600 reference games, 6.2% with 300, 9.9%
   with 120 and 14.6% with 60.

### D3. Recommended protocol and its operating curve

Two-look gate (reference rate r = the incumbent's pooled win rate on the same stage schedule):

- Look 1: play 20 games. Stop and reject if wins < ceil(20 r). For r = 0.40, that is fewer than 8 wins.
- Look 2: play 40 more. Pass if total wins >= ceil(60 (r + 0.05)). For r = 0.40, that is 27/60 or more.

| True change | -10 | -5 | 0 | +5 | +10 | +20 |
|---|---|---|---|---|---|---|
| P(pass) | 0.008 | 0.059 | 0.219 | 0.489 | 0.753 | 0.974 |
| Mean games | 29.1 | 36.0 | 43.4 | 49.9 | 54.7 | 59.2 |

This is deliberately a screen, not a proof: a null still passes 22% of the time. It was chosen by expected strength gained per game,
not by error rate alone (D6). Under four assumed priors on the effect of a proposal, in
win-rate points: N(-2,5), N(0,5), N(-2,8) and N(-5,5). This gate gained +10, +22, +36 and
+1 points per 1,000 games. Today's rule (head-to-head majority of 5) gained -98, +87, +43 and
-315. A per-candidate SPRT [0,+10] gained +5, +9 and +15 under the first three priors (not run
for the fourth). The two-look rule is never badly negative, and only today's rule collapses when
the average proposal is slightly harmful. These sums assume effects
add, so treat them as a ranking of designs, not a forecast.

Weekly confirmation: stack at most 4 passers, ranked by their 60-game rate. Run an SPRT with
H0 p = r and H1 p = r + 0.10 (alpha 0.05, beta 0.10, cap 300, a cap counts as fail). Expect about 103 games if the
stack is null and 122 if it is +10. It passes a null stack 4.7% of the time and a +10 stack 91%.
On pass, promote the exact scored bytes. The confirmation games then start the new incumbent's
reference. Its first candidates interleave one incumbent game per four candidate games until the
reference reaches 300 games, then one per ten. A failed confirmation promotes nothing; the
passers are retested next week against the same reference. Nothing is promoted without
confirmation, so the per-promotion rollback machinery is no longer needed.

Budget: about 43 games per candidate decision, plus about 15% reference upkeep, gives about 50.
With 3,000 games a week (30 h at 4 parallel x 2.2 min = 3,273), subtract one confirmation (~120):
**about 55-60 candidate decisions per week**. At 2,000 games a week, about 37. Today the plan spends
5-9 mirror games per decision plus 12 panel games per promotion. That is fewer games, but the null pass rate is 50%.

### D4. Tracking strength: rating model for the scoreboard

- Versions are frozen code, so their strength does not change over time. Glicko and TrueSkill model players whose
  skill drifts and update online in arrival order. WHR (Whole-History Rating) adds a time-varying skill. None of these
  assumptions fit frozen versions. The right model is a static Bradley-Terry fit by maximum likelihood (or
  BayesElo, which adds a prior and handles draws) over all games ever played. It is refit from scratch on each report,
  with the built-in AI at each difficulty and race as fixed anchor "players".
- This removes the chained-ladder defect. The Lc0 community observed the same effect: a "self-Elo" chained from each
  previous net "is a random walk with huge noise and small signal". Simulations with random
  results showed it climbing about 100 points (Google Groups thread, Nov 2018; forum source).
- Precision: SE = 100 Elo at 12 games, 78 at 20, 45 at 60, 35 at 100, 25 at 200 and 17 at 400
  (p near 0.4-0.5). Stage 0's 10 games per race per anchor (30 per anchor) gives about +-64 Elo SE,
  which is too wide to order anchors that are 40-70 Elo apart. That matches the seed's "v0 and v13 cannot be separated".
- Report one rating per opponent race as well as the overall rating. A single number hides the
  non-transitivity that the Stage rule's per-race floor exists to catch.
- Active evaluation (Lanctot et al., Jan 2026) compared ranking algorithms that choose which
  matchups to sample. Plain Elo was "a consistently reliable choice", so no exotic scheduler is needed.

### D5. Paired designs and common random numbers

- Pentanomial pairing (Fishtest) helps when each pair shares a strongly unbalanced start: an
  opening, or a seat. In that case the two games of a pair are negatively correlated for one player. The games needed scale
  as (1 + rho): rho = -0.3 saves 30% and rho = 0 saves nothing. Simple64 spawn sides are near-symmetric,
  so the expected gain is small (UNVERIFIED; measure on 100 seat-swapped pairs before building). The July
  investigation put this behind an A/A harness; this report agrees.
- Candidate vs incumbent on the same conditions (same map, race, AI build, seed): the games needed scale as
  (1 - rho), where rho is the cross-version outcome correlation. Balancing races alone gives
  rho = 0.11 if the per-race rates are (60, 40, 20). A 6-cell race x build spread from 15% to 85% gives
  0.20. So stratification buys 10-20% and needs no seed control.
- **Correction to the brief: the API does expose a seed and the AI's build.** `RequestCreateGame`
  has `random_seed` ("Sets the pseudo-random seed for the game"), and `PlayerSetup` has `ai_build`
  (RandomBuild, Rush, Timing, Power, Macro, Air) (s2client-proto `sc2api.proto`). burnysc2 passes
  both (`sc2/controller.py:27-40`, `Computer(..., ai_build=AIBuild.RandomBuild)` default at
  `sc2/player.py:81`). `src/orchestrator/selfplay.py:340` already passes `random_seed`. But
  `bots/v13/connection.py:93` creates `Computer(opponent_race, difficulty)`, so every panel game
  today draws a hidden random AI build. Whether a fixed seed makes the AI's choices repeat is
  UNVERIFIED. A cheap test: play the same version twice with the same seed and build, then compare the
  replays' first 3 minutes. Cycling the 5 named builds explicitly gives coverage and strata, whatever the seed does.

### D6. Racing, halving and best-arm identification

- Successive halving (10 -> 5 -> 3 -> 2 -> 1, doubling games per round) on a pool with one real
  candidate among 9 nulls: starting at 4 games per arm (112 games total), it picks a +10 candidate 29% of the time and a +20 candidate 56%.
  Starting at 8 (224 games), it picks them 39% and 74% of the time. It always returns a winner, so it needs a confirmation
  anyway. Hyperband, F-Race and irace are built for many configurations with large gaps and cheap
  evaluations (irace tunes solvers over thousands of runs). This pool is mostly nulls with 5-10-point
  gaps, which is their worst case.
- Best-arm identification (Track-and-Stop, LUCB) scales with the sum of 1/gap^2 over the arms. Nine tied nulls make
  "which is best" very expensive and pointless. The right framing is "which arms beat the incumbent
  by delta" (thresholding or good-arm identification). For independent arms, that reduces to one sequential
  test per arm, which is what D3 does.
- Leela Zero (Go) gated new nets with an SPRT [0, 35] Elo and a 55% threshold. A community
  simulation (issue #1524) argued that a 50% gate gains more Elo per unit of compute (about 16.5 vs 13), at the cost
  of more false promotions. AlphaGo Zero gated at 55%; AlphaZero dropped evaluation entirely. Lc0 reportedly
  ran without gating (forum statement, UNVERIFIED from a primary source). This matches D3's expected-gain
  result: lenient gates win when proposals are unbiased on average. A gradient-trained net's next step usually is.
  An LLM's code edit to a tuned bot probably is not. The history fits that: 13 promotions, each with a 50% null
  pass, and v13 still is not distinguishable from v0. That is an inference, not a measurement.
- So the effect prior should be measured, not assumed. The first look of the D3 gate gives 20-game estimates
  for every candidate. After about 30 decisions, the spread of those estimates minus the binomial noise
  (variance r(1-r)/20, about 0.012) estimates the spread of true effects. Retune the pass mark with it.

### D7. Richer outcomes than win/loss

- A control variate is valid only if its mean is unaffected by the change being tested. Map, race,
  AI build and spawn qualify. Their gain is what stratification already buys (D5): 4-20% fewer games for
  correlations of 0.2-0.45. Score margin, army value curves and time-to-win are outcomes of the
  candidate's own play. Used as the decision metric, they change what is measured, and a candidate can
  improve them without winning more (a surrogate endpoint). Use them for triage and loss diagnosis, never as the gate.
- AIVAT (poker) subtracts the value change at chance events whose probabilities are known exactly. The 2026 AV-AIVAT paper
  reports a median 54x variance cut and a 74x cut in stopping time under an asymptotic confidence sequence.
  Under exact finite-sample certification, the cut was only 1.37x. SC2 has no enumerable chance
  nodes, so the method does not transfer.
- Truncating games at a calibrated win-probability f: an unbiased PPI-style correction (finish a
  random subset) has best-case cost factor (r sqrt(c) + sqrt((1-r^2)(1-c)))^2, where r is f's correlation
  with the outcome and c the truncated cost fraction. That gives r = 0.8: 0.88-0.98 (no gain); r = 0.9: 0.74-0.89;
  r = 0.95: 0.61-0.80. Without correction the cost would be 0.19-0.45 of today, but biased. f must be a frozen model owned by the
  orchestrator. The bot's own `winprob_heuristic` lives in the candidate's tree and can be changed
  by the very edit under test (the July report flagged the same issue).
- The cheap version is an early call of games already decided (the mercy rule). It saves wall-clock only. Size it by counting game
  durations and resign times in existing logs before building anything.

### D8. Is the built-in AI a good fitness target?

- For: it is fixed, free, the stated goal (§16), and 40% at VeryHard sits near the most
  informative point. Information per game is proportional to p(1-p): 0.24 at 40%, falling to 0.16 at 80%. Move up a
  difficulty once a version passes 70%.
- Against: it is scripted. Under the default `RandomBuild` setting it picks a build at random each game,
  and the project never records which one.
  So a candidate can gain by exploiting one build's timing. Bots beating every built-in level is
  routine (TStarBots beat levels 1-10, arXiv 1809.07193). Press coverage reported that one of the
  two TStarBots beat the AI more often yet could not hold off the other bot's attack (UNVERIFIED
  from the paper itself). That is the non-transitivity risk.
- Recommended mix for the gate: 100% built-in AI at stage difficulty, balanced over 3 races x 5 named
  builds x 3 maps. For confirmation (log-only first), add 20 head-to-head games against the previous
  champion: flag if 6/20 or fewer (5.8% false flag at equal strength). Also add 20 games against each of 2-3 open-source
  burnysc2 bots, run through `aiarena/local-play-bootstrap` or directly. Promote the external
  panel to a gate only after it shows stable results.
- Throughput note: a bot-vs-AI game runs one bot process and one SC2 client per game. A mirror game runs two
  of each. The AI panel may therefore run more than 4 games in parallel on 16 GB (UNVERIFIED; measure RAM per
  game before assuming).

## Rejected

- Majority-of-5-9 mirror gate: null pass 50% at any n; 27-32% pass for a 10-point-worse change.
- 12-vs-12 cached panel rollback (ES.9 as written): 29% catch at -10 points; false rollback 0.2-44% depending on the cached draw.
- Per-candidate 5-point detection: 400-870 games per decision (4-9 hours each).
- Fishtest-scale bounds (2 normalized Elo): about 90,000 games per stage.
- Successive halving / Hyperband / F-Race / irace for pool selection: 29-39% correct pick of a +10 arm at 112-224 games.
- Track-and-Stop / LUCB best-arm identification: tied nulls make it expensive; thresholding is the right question.
- Glicko / TrueSkill / WHR for versions: they model drifting skill; frozen versions need a static fit.
- Score margin, army value or time-to-win as the fitness metric: a surrogate endpoint the candidate controls.
- AIVAT directly: needs exactly known chance events; SC2 has none to enumerate.
- No gating (AlphaZero style): pays only when the average proposal helps; unmeasured here and probably false.
- Uncorrected truncation at the bot's own win-probability: biased, and the candidate can edit it.
- Pentanomial pairing as a priority: gain unknown and probably small on symmetric maps; moot once the mirror is not the gate.

## Effect on the current plan

- **Keeps:** ES.1-ES.4 (substrate, scoreboard, Stage 0) and ES.7 (promote the exact scored bytes).
  Confirmation and reference pooling only work if the promoted bytes are the tested bytes. The
  §17.5 stage table is kept, but its operating curve (D1) is published alongside, and a second 60-game run is required on pass.
- **Changes:** ES.2/ES.3: the schedule sets `ai_build` explicitly, records seed, build, map and
  seat for every game, and the report adds a static Bradley-Terry fit with per-race ratings. ES.5: the
  champion challenge becomes the Bradley-Terry ordering plus a D3-style SPRT, not 6/10 x 3. ES.8: the panel record
  becomes the pooled incumbent reference (300 games or more), not 12 cached games.
- **Replaces:** ES.9's 12-vs-12 posterior rollback and the ES.13 "self-play fitness bar unchanged"
  decision. Both are replaced by the D3 two-look gate plus the weekly confirmation. EJ's one-sided posterior
  rule and the panel floor stay only for the legacy mirror path.
- **Removes:** the chained parent Elo ladder as a strength measure, and the need for per-promotion rollback,
  because nothing is promoted unconfirmed.
- **T2 (PPO first):** unaffected. A PPO checkpoint is just another candidate, and the same gate and scoreboard
  judge it, which also settles "is PPO better" in comparable units.

## Sources

- Fishtest mathematics (GSPRT, pentanomial, normalized Elo): https://official-stockfish.github.io/docs/fishtest-wiki/Fishtest-Mathematics.html
- Fishtest test procedure (STC 10+0.1, LTC 60+0.6; simplification bounds <-1.75,0.25>): https://official-stockfish.github.io/docs/fishtest-wiki/Creating-my-first-test.html
- Example Stockfish commit test record (STC <0.00,2.00> 89,472 games; LTC <0.50,2.50> 95,880 games; Ptnml lines), third-party mirror of tests.stockfishchess.org: https://m.nextchessmove.com/dev-builds/sf14/0571e4e390acab33ed8ab6e7ce070df69e196dd2
- Pentanomial tools (M. Van den Bergh): https://github.com/vdbergh/pentanomial
- Leela Zero gating debate, SPRT [0,35], 50% vs 55%: https://github.com/leela-zero/leela-zero/issues/1524
- Leela Zero SPRT source: https://sources.debian.org/src/leela-zero/0.17-1/validation/SPRT.cpp
- Lc0 self-Elo random walk and no gating (forum, Nov 2018): https://groups.google.com/g/lczero/c/g-Ei-_SyKW4
- AlphaZero (continual update, no evaluation step; AlphaGo Zero 55% gate): https://arxiv.org/abs/1712.01815
- Successive halving (Karnin, Koren, Somekh 2013): https://proceedings.mlr.press/v28/karnin13.html
- Hyperband (Li et al., JMLR 2018): https://jmlr.org/papers/v18/16-558.html
- irace (López-Ibáñez et al. 2016): https://doi.org/10.1016/j.orp.2016.09.002
- Track-and-Stop best-arm identification (Garivier and Kaufmann 2016): https://arxiv.org/abs/1602.04589
- Thresholding bandit (Locatelli, Gutzeit, Carpentier 2016): https://arxiv.org/abs/1605.08671
- BayesElo (Coulom): https://www.remi-coulom.fr/Bayesian-Elo/
- Whole-History Rating (Coulom 2008): https://www.remi-coulom.fr/WHR/
- TrueSkill (Herbrich, Minka, Graepel 2006): https://www.microsoft.com/en-us/research/publication/trueskilltm-a-bayesian-skill-rating-system/
- Glicko (Glickman): http://www.glicko.net/glicko.html
- Active evaluation of general agents (Lanctot et al., 2026): https://arxiv.org/abs/2601.07651
- AIVAT (Burch et al. 2018): https://arxiv.org/abs/1612.06915
- AV-AIVAT, anytime-valid agent evaluation (Li, Chen, Huang, Aug 2026): https://arxiv.org/abs/2608.06362
- CUPED variance reduction (Deng et al. 2013): https://exp-platform.com/Documents/2013-02-CUPED-ImprovingSensitivityOfControlledExperiments.pdf
- Prediction-powered inference (Angelopoulos et al. 2023): https://arxiv.org/abs/2301.09633
- s2client-proto `sc2api.proto` (`random_seed`, `AIBuild`): https://github.com/Blizzard/s2client-proto/blob/master/s2clientprotocol/sc2api.proto
- TStarBots (beats built-in levels 1-10): https://arxiv.org/abs/1809.07193
- TStarBots press report (non-transitivity claim): https://thenextweb.com/news/tencent-created-ai-agents-that-can-beat-starcraft-2s-cheater-ai
- AI Arena local play bootstrap: https://github.com/aiarena/local-play-bootstrap
