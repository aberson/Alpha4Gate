"""One-shot: plan-wrap self-sufficiency fixes to master.template.md (2026-12-05).

Run once from the repository root:
    python docs/plan-reconciliation/slim-2026-12-05/apply_wrap_fixes.py
"""
from __future__ import annotations

import io
from pathlib import Path

P = Path(__file__).resolve().parent / "master.template.md"
s = io.open(P, encoding="utf-8", newline="").read().replace("\r\n", "\n")


def rep(old: str, new: str) -> None:
    global s
    if old not in s:
        raise SystemExit("NOT FOUND: " + old[:80])
    s = s.replace(old, new, 1)


# section 5 "Unresolved decisions": no X-or-Y left
rep("so an event decoder is added: `s2protocol` or `sc2reader` (both permissively licensed; either may not know SC2 build 98310), with the choice and reason recorded in the step's checkpoint.",
    "so an event decoder is added: `s2protocol`, Blizzard's own MIT-licensed replay decoder. It may not carry a protocol for SC2 build 98310; if so, the step records that and reports Windows detectors as unsupported instead of guessing.")
rep("(5a) Thresholds are computed in integer or `Fraction` arithmetic from the reference's win and game counts,",
    "(5a) Thresholds are computed in exact integer arithmetic from the reference's win and game counts,")

# identifiers and terms a fresh reader needs
rep("**Evolve flags** added by this plan",
    "**Identifiers.** A scoreboard run's id is the name of its `--out` directory (`stage0`, `ppo-p1-rules`). A candidate's id is its digest (GT.1). An evolve run's id is the one evolve already writes to `data/evolve_run_state.json`.\n\n**Terms.** *Bradley-Terry*: a rating model fitted once over all games, giving each version one strength number. *Sequential probability ratio test*: a test that checks after every game whether the results already favour one of two stated win rates, and stops as soon as they do. *Latin hypercube*: a way to draw settings so each setting's range is covered evenly. *Thompson sampling*: picking each option with the probability that it is the best, given the results so far. Decision IDs not defined in §2 (RD2, RD3, T4, T5, D12) are in the pre-slim master's register.\n\n**Evolve flags** added by this plan")

# quickstart for a fresh session
rep("## 9. Pointers\n",
    "## 9. Quickstart and pointers\n\n**Fresh session.** Read [CLAUDE.md](../../CLAUDE.md), the project rules it lists, and this file. Run `uv sync --extra dev`, then check `git status`, the branch and `bots/current/current.txt`. Pick a PENDING step whose `Depends on` steps are done; §3 gives the order. Re-derive every code anchor before editing. Windows SC2 lives at `C:\\Program Files (x86)\\StarCraft II\\`; the WSL setup is in `.claude/rules/wsl-evolve.md` and ES.1 proves it. Operator and wait steps stop for the operator; code steps go through the normal build and review flow. No secrets are needed by any step in this plan.\n\n")

io.open(P, "w", encoding="utf-8", newline="\n").write(s)
print("wrap fixes applied; lines:", s.count("\n"))
