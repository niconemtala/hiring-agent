"""Adverse impact: does the screen propose some groups less often than others?

Runs automatically in every screen when the voluntary equal-opportunities
answers exist, and the result is the first thing in the report. The answers
are held in a separate file, never shown to the scorer, and only totals per
group are printed, never a person.

Method: the four-fifths rule of thumb (a group's rate of being proposed for
human review under 0.8 of the highest group's rate), confirmed with a Fisher
exact test. Below four fifths is a FLAG only when p < 0.05; otherwise it is
"watch", because with small groups the ratio swings on one person. Groups
under five people are "too few to say".

The per-application check (would this person score the same with a
different age, sex, name...) is in bias_guard.py.
"""
from __future__ import annotations

import csv
from math import comb
from collections import defaultdict
from pathlib import Path
from typing import Dict, List

MIN_GROUP = 5
FOUR_FIFTHS = 0.8
SIGNIFICANT = 0.05


def fisher_lower(sel: int, n: int, sel_all: int, n_all: int) -> float:
    """One-sided Fisher exact p: the chance a group of n drawn from n_all
    applicants, sel_all of whom were proposed, has sel or fewer proposed."""
    total = comb(n_all, n)
    return sum(comb(sel_all, k) * comb(n_all - sel_all, n - k) for k in range(0, sel + 1)) / total


def adverse_impact(eo_path: Path, proposed: Dict[str, bool]) -> List[dict]:
    """proposed: applicant_id -> True if proposed for human review."""
    with open(eo_path, newline="") as f:
        eo = list(csv.DictReader(f))
    rows = []
    for dim in ("gender", "age_band", "ethnicity"):
        counts = defaultdict(lambda: [0, 0])
        for r in eo:
            if r["applicant_id"] not in proposed:
                continue
            g = r[dim] or "not answered"
            counts[g][0] += 1
            counts[g][1] += int(proposed[r["applicant_id"]])
        rates = {g: (sel / n if n else 0.0) for g, (n, sel) in counts.items()}
        big = [g for g, (n, _) in counts.items() if n >= MIN_GROUP and g != "prefer not to say"]
        top = max((rates[g] for g in big), default=0.0)
        for g in sorted(counts):
            n, sel = counts[g]
            if g == "prefer not to say":
                status = "not compared"
            elif n < MIN_GROUP:
                status = "too few to say"
            elif top and rates[g] / top < FOUR_FIFTHS:
                p = fisher_lower(sel, n, sum(v[1] for v in counts.values()), sum(v[0] for v in counts.values()))
                status = (f"FLAG: {rates[g] / top:.2f} of the highest rate, p={p:.3f}" if p < SIGNIFICANT else
                          f"watch: {rates[g] / top:.2f} of the highest rate, but p={p:.2f} (could be chance at this size)")
            else:
                status = "ok"
            rows.append({"dimension": dim, "group": g, "applicants": n, "proposed": sel,
                         "rate": round(rates[g], 2), "status": status})
    return rows
