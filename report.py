"""The screening report a hiring manager can act on in ten minutes.

Applicant ids only: no names, contact details or equal-opportunities data
appear in the report. Proposed drops come first because each needs a yes.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

SHORT = {"experience_years": "Exp", "work_sample": "Sample", "brand_comms": "Brand", "writing": "Writing",
         "clarity": "Clarity", "builder": "Builder", "mission": "Mission"}


def _fmt(s):
    return "–" if s is None else str(s)


def bias_section(probes_run: Dict[str, int], impact: Optional[List[dict]]) -> List[str]:
    """Always the first section. The run only gets this far if the guard passed."""
    L = ["## Bias checks (read first)", "",
         "**Bias guard: PASSED.** For every application, a copy differing only in one protected characteristic "
         "(or a proxy) gave the scorer identical text and got identical scores. Any failure would have blocked this "
         "report.", "",
         "| Characteristic | Comparisons | Result |", "|---|---|---|"]
    L += [f"| {c} | {n} | identical |" for c, n in probes_run.items()]
    L += [""]
    if impact is None:
        L += ["**Adverse impact: not run.** No equal-opportunities file was found.", ""]
    else:
        flags = [t for t in impact if t["status"].startswith("FLAG")]
        watch = [t for t in impact if t["status"].startswith("watch")]
        L += [f"**Adverse impact: {'⚠️ ' + str(len(flags)) + ' FLAGGED' if flags else 'no group flagged'}.** "
              "Rate of being proposed for human review, by group, from the voluntary equal-opportunities answers "
              "(held apart from the scorer; totals only). FLAG means under four fifths of the highest group and "
              "unlikely to be chance (p < 0.05). Watch means under four fifths but could be chance at this size."
              + (" A FLAG does not block the run: it means a person must look at why before anyone is shortlisted."
                 if flags else ""), "",
              "| Dimension | Group | Applicants | Proposed | Rate | Status |", "|---|---|---|---|---|---|"]
        L += [f"| {t['dimension']} | {t['group']} | {t['applicants']} | {t['proposed']} | {t['rate']} | {t['status']} |"
              for t in impact]
        L += [""]
    return L


def write_report(path: Path, card: dict, apps_n: int, triage: Dict, results: Dict, warnings: List[str],
                 probes_run: Dict[str, int], impact: Optional[List[dict]], scorer_used: str) -> None:
    drops = [t for t in triage.values() if t.drop]
    human_read = [r for r in results.values() if r.route == "Human read"]
    ranked = sorted([r for r in results.values() if r.route != "Human read"], key=lambda r: -(r.weighted or 0))
    advance = [r for r in ranked if r.route.startswith("Proposed: advance")]
    flagged = [r for r in results.values() if r.notes]

    L = [f"# Screening report: {card['role']}", "",
         "This is a proposal. Nobody is rejected or advanced by this program: a person confirms every drop and "
         "makes every decision. Applicants are shown by id; the scorer saw only redacted text.", ""]
    L += bias_section(probes_run, impact)
    L += ["## Summary", "",
         f"- {apps_n} applications. {len(drops)} proposed drops to confirm, {len(results)} scored.",
         f"- {len(advance)} proposed for human review (weighted score {card['advance_threshold']} or more), "
         f"{len(ranked) - len(advance)} on hold, {len(human_read)} need a human read because the evidence is thin.",
         f"- Judgement criteria scored by: {scorer_used}.",
         ""]
    if warnings:
        L += ["⚠️ Scores look generous:", ""] + [f"- {w}" for w in warnings] + [""]

    L += ["## 1. Proposed drops: confirm each", "",
          "| Applicant | Reason | Confirm? |", "|---|---|---|"]
    L += [f"| {t.applicant_id} | {t.reason} | yes / no |" for t in sorted(drops, key=lambda t: t.applicant_id)]
    L += ["", "## 2. Read these yourself", "",
          "Two reasons send an application here. The evidence is too thin for a fair score (a short application "
          "is not a weak candidate: the old rubric scored missing evidence as 1). Or the candidate is exceptional "
          "on one criterion, which a weighted average would bury.", ""]
    L += [f"- **{r.applicant_id}**: " + (next((n for n in r.notes if n.startswith("standout")), "")
                                         or f"evidence on {r.coverage:.0%} of the judgement criteria")
          + (f", provisional {r.weighted}" if r.weighted is not None else "") for r in human_read] or ["- None."]
    if flagged:
        L += ["", "## 3. Flags", ""] + [f"- **{r.applicant_id}**: {'; '.join(r.notes)}" for r in flagged]

    crit = [c["id"] for c in card["criteria"]]
    L += ["", "## 4. Ranked list", "",
          "Scores are 1 to 5; – means no evidence (left out of the weighted score, not counted as 1).", "",
          "| # | Applicant | Weighted | " + " | ".join(SHORT.get(c, c) for c in crit) + " | Proposal |",
          "|---|---|---|" + "---|" * len(crit) + "---|"]
    for n, r in enumerate(ranked, 1):
        L.append(f"| {n} | {r.applicant_id} | {r.weighted} | "
                 + " | ".join(_fmt(r.scores[c].score) for c in crit) + f" | {r.route.replace('Proposed: ', '')} |")

    L += ["", "## 5. Evidence for the proposed shortlist", ""]
    for r in advance:
        L.append(f"**{r.applicant_id}** ({r.weighted})")
        for c in card["criteria"]:
            s = r.scores[c["id"]]
            L.append(f"- {c['name']}: {_fmt(s.score)}. {s.evidence} *({s.written_by})*")
        L.append("")
    L += ["## Next", "",
          "1. Confirm or overturn each proposed drop.",
          "2. Run the blind sample (`python3 agent.py sample`), rank it without looking at this report, then "
          "`python3 agent.py calibrate`.",
          "3. Only then use this ranking to order your reading."]
    path.write_text("\n".join(L) + "\n")
