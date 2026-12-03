"""DEMO ONLY: stand in for the human reviewer of the blind sample.

A real run has a person read output/blind_review/packet.md and fill in
ranking.csv. To show the loop end to end on synthetic data, this script fills
it in the way a careful but imperfect reviewer might: by each applicant's true
quality from the answer key, plus some noise, and it answers the triage check
from the key. It never runs in a real screen.

  python3 simulate_human.py [--noise 0.6] [--seed 7]
"""
from __future__ import annotations

import argparse
import csv
import json
import random

from loader import DATA, OUT

BLIND = OUT / "blind_review"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--noise", type=float, default=0.6)
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args()
    rng = random.Random(a.seed)
    with open(DATA / "answer_key.csv", newline="") as f:
        key = {r["applicant_id"]: r for r in csv.DictReader(f)}
    sealed = json.loads((BLIND / "sealed_key.json").read_text())
    noisy = {rid: float(key[aid]["true_quality"]) + rng.gauss(0, a.noise) for rid, aid in sealed["ranked"].items()}
    order = sorted(noisy, key=lambda r: -noisy[r])
    with open(BLIND / "ranking.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["review_id", "rank", "should_have_been_dropped", "comment"])
        for n, rid in enumerate(order, 1):
            w.writerow([rid, n, "", "simulated reviewer"])
        for did, aid in sealed["drops"].items():
            w.writerow([did, "", "yes" if key[aid]["expected_triage"] == "drop" else "no", "simulated reviewer"])
    print(f"Simulated reviewer ranked {len(order)} and answered {len(sealed['drops'])} triage checks (noise {a.noise}).")


if __name__ == "__main__":
    main()
