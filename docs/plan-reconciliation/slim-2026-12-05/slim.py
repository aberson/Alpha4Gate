"""Assemble the slim master plan (2026-12-05) from the template and the old master.

Run from the repository root:  python docs/plan-reconciliation/slim-2026-12-05/slim.py
Reads docs/plans/master_plan.md as it was before the restructure (taken from
`git show master:docs/plans/master_plan.md`, so the script is re-runnable), and writes:
  docs/archived-plans/master_plan-pre-slim-2026-12-05.md   (byte copy)
  docs/archived-plans/master_plan-parked-2026-12.md        (verbatim step blocks, grouped)
  docs/plans/master_plan.md                                (template with verbatim blocks filled in)
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MASTER = ROOT / "docs" / "plans" / "master_plan.md"
PRE = ROOT / "docs" / "archived-plans" / "master_plan-pre-slim-2026-12-05.md"
PARKED = ROOT / "docs" / "archived-plans" / "master_plan-parked-2026-12.md"
TEMPLATE = HERE / "master.template.md"

GROUPS: list[tuple[str, str, str, list[str]]] = [
    ("Regrouped into Phase C (CC.1-CC.4)", "REGROUPED",
     "These bug reports are the evidence and requirements for the core fixes. CC.1 covers T.4, T.7, T.10 and part of T.11; CC.2 covers T.3 and T.8; CC.3 covers T.2.1 and T.9; CC.4 covers T.1.",
     ["T.1", "T.3", "T.4", "T.7", "T.8", "T.9", "T.10", "T.11", "T.2.1"]),
    ("Replaced by GT.1 and GT.2", "REPLACED",
     "ES.9: operator decision P3 (2026-12-05). EH.10: its checks are absorbed by ES.12. No re-entry.", ["ES.9", "EH.10"]),
    ("Rewritten in the master on 2026-12-05 (original text)", "REWRITTEN",
     "The master carries the current text of these steps. This is what they said before.",
     ["ES.7", "ES.8", "ES.11", "ES.12", "ES.13", "PPO.0"]),
    ("Evidence layer", "HELD",
     "Re-entry: ES.12 shows the proposer lacks per-game provenance.",
     ["EI.0", "EI.1", "EI.2", "EI.3", "EI.4", "EI.6", "EI.13"]),
    ("PPO track", "HELD",
     "Re-entry: PPO.0 records `re-enter`.",
     ["M1", "6.1", "6.2", "6.3", "E.0", "E.1", "E.2", "E.3", "E.4", "E.5", "ER.8", "T.12"]),
    ("Evolution lines", "PARKED", "Re-entry: Stage 1 passes (T5).",
     ["EL.7", "ER.5", "ER.6", "ER.7"]),
    ("Diversification", "PARKED", "Re-entry: Stage 2.",
     ["K.1", "K.2", "K.3", "K.4", "K.5", "G.1", "G.2", "G.3", "G.4",
      "H.0", "H.1", "H.2", "H.3", "H.4", "H.5", "I.1", "J.1"]),
    ("Experts and pretraining", "PARKED", "Re-entry: Stage 1 passes (D12).",
     ["O.0", "O.1", "O.2", "O.3", "P.1"]),
    ("Process research", "PARKED", "Re-entry: operator request.",
     ["Q.0", "Q.1", "Q.2", "Q.3", "Q.4", "Q.5", "S.1", "S.2", "S.4"]),
    ("Dropped as duplicate or superseded", "DROPPED",
     "Scored-code capture, the snapshot tool or the viewer already cover these, or no consumer exists. Text kept on file.",
     ["EI.5", "EI.7", "EI.8", "EI.9", "EI.10", "EI.11", "EI.12", "EI.14",
      "M2", "E.6", "7.6", "L.0", "L.1", "L.2", "M.1", "ER.9"]),
    ("Done", "DONE", "Finished November 2026.",
     ["ES.14", "VW.0", "EH.3", "EH.6", "EH.7", "EH.8", "EH.9", "BL.1"]),
]

STEP_RE = re.compile(r"^### Step (\S+?):", re.M)
PLACEHOLDER_RE = re.compile(r"^\{\{STEP:([^}|]+)(\|unhold)?\}\}$")


def main() -> int:
    raw = subprocess.run(
        ["git", "show", "master:docs/plans/master_plan.md"],
        cwd=ROOT, check=True, capture_output=True,
    ).stdout
    eol = "\r\n" if b"\r\n" in raw else "\n"
    old = raw.decode("utf-8").replace("\r\n", "\n")

    start = STEP_RE.search(old).start()
    end = old.index("\n## 8. ")
    body = old[start:end]
    marks = list(STEP_RE.finditer(body))
    blocks: dict[str, str] = {}
    for i, m in enumerate(marks):
        stop = marks[i + 1].start() if i + 1 < len(marks) else len(body)
        sid = m.group(1)
        if sid in blocks:
            raise SystemExit(f"duplicate step id {sid}")
        blocks[sid] = body[m.start():stop].rstrip("\n") + "\n"

    used: dict[str, int] = {k: 0 for k in blocks}

    # parked file
    out = [
        "# Alpha4Gate: steps moved out of the master plan (2026-12-05)\n",
        "These step blocks were moved verbatim from `docs/plans/master_plan.md` when it was slimmed on 2026-12-05 (operator decision P4). Nothing here is dispatch-ready. Each group states why it moved and what would bring it back. The complete earlier master is in [master_plan-pre-slim-2026-12-05.md](master_plan-pre-slim-2026-12-05.md); the current plan is [master_plan.md](../plans/master_plan.md).\n",
    ]
    for title, tag, why, ids in GROUPS:
        out.append(f"## {title}\n")
        out.append(f"Group status: {tag}. {why}\n")
        for sid in ids:
            out.append(blocks[sid])
            used[sid] += 1
    parked_text = "\n".join(out)

    # master from template
    tpl = TEMPLATE.read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    res: list[str] = []
    i = 0
    while i < len(tpl):
        m = PLACEHOLDER_RE.match(tpl[i])
        if not m:
            res.append(tpl[i])
            i += 1
            continue
        sid, unhold = m.group(1), bool(m.group(2))
        amend: list[str] = []
        swaps: list[tuple[str, str]] = []
        i += 1
        while i < len(tpl) and (tpl[i].startswith("+ ") or tpl[i].startswith("~ ")):
            if tpl[i].startswith("+ "):
                amend.append(tpl[i][2:])
            else:
                old_txt, new_txt = tpl[i][2:].split(" => ", 1)
                swaps.append((old_txt, new_txt))
            i += 1
        block_text = blocks[sid].rstrip("\n")
        for old_txt, new_txt in swaps:
            if old_txt not in block_text:
                raise SystemExit(f"{sid}: swap text not found: {old_txt[:60]}")
            block_text = block_text.replace(old_txt, new_txt, 1)
        lines = block_text.split("\n")
        used[sid] += 1
        new: list[str] = []
        status_done = False
        for ln in lines:
            if unhold and ln.startswith("- **Decision (2026-11-16):** Paused until PPO.0"):
                continue
            if ln.startswith("- **Status:**") and not status_done:
                status_done = True
                new.append("- **Status:** PENDING" if unhold else ln)
                new.extend(amend)
                continue
            new.append(ln)
        if not status_done:
            raise SystemExit(f"{sid}: no Status line")
        res.extend(new)
    master_text = "\n".join(res)
    if "{{" in master_text:
        raise SystemExit("unfilled placeholder")

    missing = [k for k, n in used.items() if n == 0]
    twice = [k for k, n in used.items() if n > 1]
    if missing or twice:
        raise SystemExit(f"routing error: missing={missing} twice={twice}")

    PRE.write_bytes(raw)
    PARKED.write_bytes(parked_text.replace("\n", eol).encode("utf-8"))
    MASTER.write_bytes(master_text.replace("\n", eol).encode("utf-8"))
    new_ids = STEP_RE.findall(master_text)
    print(f"old steps: {len(blocks)}; routed once each: OK")
    print(f"old master lines: {old.count(chr(10))}; new master lines: {master_text.count(chr(10))}; parked lines: {parked_text.count(chr(10))}")
    print(f"steps in new master: {len(new_ids)} -> {' '.join(new_ids)}")
    dup = {s for s in new_ids if new_ids.count(s) > 1}
    if dup:
        raise SystemExit(f"duplicate ids in new master: {dup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
