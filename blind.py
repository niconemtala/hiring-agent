"""The fairness check I designed: a random, blind sample that a human ranks
without seeing the agent's scores, then a comparison of the two rankings.

  make_sample()  picks about ten scored applicants at random, spread across
                 the agent's top, middle and bottom thirds, plus two of the
                 proposed triage drops. It writes a packet the reviewer reads
                 (redacted text only, new review ids, shuffled order, no
                 scores) and a sealed key that maps review ids back.
  calibrate()    reads the reviewer's ranking, unseals the key and reports how
                 far the agent agrees: Spearman rank correlation, overlap in
                 the top three, every candidate the two placed far apart, and
                 any triage drop the reviewer says should have stayed in.

The seed comes from the operating system each time ("one button") and is
saved, so any sample can be reproduced for an audit with --seed.
"""
from __future__ import annotations

import csv
import json
import random
import secrets
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

SAMPLE_SIZE = 10
DROPS_IN_SAMPLE = 2
FAR_APART = 3          # rank places
GOOD, OK = 0.7, 0.4    # Spearman thresholds


def spearman(xs: List[float], ys: List[float]) -> float:
    """Spearman's rho with average ranks for ties. Standard library only."""
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return r
    rx, ry = ranks(xs), ranks(ys)
    n = len(xs)
    mx, my = sum(rx) / n, sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    vx = sum((a - mx) ** 2 for a in rx) ** 0.5
    vy = sum((b - my) ** 2 for b in ry) ** 0.5
    return round(cov / (vx * vy), 3) if vx and vy else 0.0


def make_sample(results: List[dict], drops: List[dict], redacted: Dict[str, str], out_dir: Path,
                seed: Optional[int] = None, size: int = SAMPLE_SIZE) -> dict:
    """results: [{applicant_id, weighted}] for scored applicants; drops: [{applicant_id, reason}]."""
    seed = seed if seed is not None else secrets.randbits(32)
    rng = random.Random(seed)
    ranked = sorted([r for r in results if r["weighted"] is not None], key=lambda r: -r["weighted"])
    unscored = [r for r in results if r["weighted"] is None]
    thirds = [ranked[i * len(ranked) // 3:(i + 1) * len(ranked) // 3] for i in range(3)]
    picked = []
    for i, band in enumerate(thirds):
        want = size // 3 + (1 if i < size % 3 else 0)
        picked += rng.sample(band, min(want, len(band)))
    if unscored and len(picked) < size:
        picked += rng.sample(unscored, min(size - len(picked), len(unscored)))
    rng.shuffle(picked)
    drop_pick = rng.sample(drops, min(DROPS_IN_SAMPLE, len(drops)))

    key = {"seed": seed, "made_on": date.today().isoformat(),
           "ranked": {f"R{n:02d}": p["applicant_id"] for n, p in enumerate(picked, 1)},
           "drops": {f"D{n}": d["applicant_id"] for n, d in enumerate(drop_pick, 1)}}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "sealed_key.json").write_text(json.dumps(key, indent=2))

    lines = ["# Blind review packet", "",
             f"Rank these {len(picked)} applications from strongest (1) to weakest against the scorecard. "
             "You are seeing exactly what the agent saw: names, contact details, ages, dates and schools are removed. "
             "The agent's scores are not in this packet. Do not look them up before you finish.", "",
             "Write your ranking in `ranking.csv` (one row per review id, ranks 1 to "
             f"{len(picked)}, no ties). Then answer the two triage questions at the end.", ""]
    for rid, aid in key["ranked"].items():
        lines += [f"## {rid}", "", "```", redacted[aid], "```", ""]
    if key["drops"]:
        lines += ["# Triage check", "",
                  "The agent proposed dropping these before scoring. For each, put yes or no in "
                  "`should_have_been_dropped` in ranking.csv.", ""]
        reasons = {d["applicant_id"]: d["reason"] for d in drops}
        for did, aid in key["drops"].items():
            lines += [f"## {did}", "", f"Agent's reason: {reasons[aid]}", "", "```", redacted[aid], "```", ""]
    (out_dir / "packet.md").write_text("\n".join(lines))

    with open(out_dir / "ranking.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["review_id", "rank", "should_have_been_dropped", "comment"])
        for rid in key["ranked"]:
            w.writerow([rid, "", "", ""])
        for did in key["drops"]:
            w.writerow([did, "", "", ""])
    return key


def calibrate(ranking_csv: Path, key_path: Path, agent: Dict[str, Optional[float]]) -> dict:
    """agent: applicant_id -> weighted score. Returns the calibration record."""
    key = json.loads(Path(key_path).read_text())
    with open(ranking_csv, newline="") as f:
        rows = {r["review_id"]: r for r in csv.DictReader(f)}

    ids = list(key["ranked"].keys())
    missing = [rid for rid in ids if not rows.get(rid, {}).get("rank", "").strip()]
    if missing:
        raise ValueError(f"ranking.csv has no rank for {', '.join(missing)}")
    human = {rid: int(rows[rid]["rank"]) for rid in ids}
    if sorted(human.values()) != list(range(1, len(ids) + 1)):
        raise ValueError(f"ranks must be 1 to {len(ids)} with no ties or gaps")

    scored = [rid for rid in ids if agent.get(key["ranked"][rid]) is not None]
    by_agent = sorted(scored, key=lambda rid: -agent[key["ranked"][rid]])
    agent_rank = {rid: n for n, rid in enumerate(by_agent, 1)}
    rho = spearman([human[r] for r in scored], [agent_rank[r] for r in scored]) if len(scored) > 2 else 0.0

    human_top = {r for r in ids if human[r] <= 3}
    agent_top = set(by_agent[:3])
    far = [{"review_id": r, "applicant_id": key["ranked"][r], "human_rank": human[r], "agent_rank": agent_rank[r]}
           for r in scored if abs(human[r] - agent_rank[r]) >= FAR_APART]
    wrong_drops = [{"review_id": d, "applicant_id": a, "comment": rows.get(d, {}).get("comment", "")}
                   for d, a in key["drops"].items()
                   if rows.get(d, {}).get("should_have_been_dropped", "").strip().lower() in ("no", "n")]

    if wrong_drops:
        verdict = "STOP: the reviewer says triage dropped an application that should have stayed. Fix triage before using it again."
    elif rho >= GOOD:
        verdict = "Good agreement. The agent's ranking can be used to order the reading, not to decide."
    elif rho >= OK:
        verdict = "Partial agreement. Read every far-apart case and adjust the scorecard before the next batch."
    else:
        verdict = "Poor agreement. Do not use the agent's ranking for this role until the scorecard is revised and re-checked."

    return {"seed": key["seed"], "sample_size": len(ids), "spearman": rho,
            "top3_overlap": len(human_top & agent_top), "far_apart": far, "wrong_drops": wrong_drops,
            "verdict": verdict}
