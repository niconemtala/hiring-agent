"""Hiring screening agent: first-pass filter, scorecard scoring, blind check.

BIAS GUARD FIRST. Every screen runs bias_guard.py on every application: for
each protected characteristic, a copy that differs only in that
characteristic must produce identical redacted text and identical scores.
One failure and there is no report, only output/BLOCKED.md (exit code 2).

Steps, in order:
  1. loader    refuse a scorecard, or an application form, that holds a
               protected characteristic
  2. redact    strip name, contact, age, dates, schools, pronouns; catch
               text aimed at an AI screener
  3. triage    propose dropping only empty, duplicate or knockout applications
  4. scorer    score the rest with evidence: code for form answers, Claude (or
               a keyword stand-in) for judgement criteria
  5. bias      the bias guard (blocks the run on any failure), then the
               adverse-impact table if equal-opportunities answers exist
  6. report    bias results first, then proposals for a person to confirm;
               nobody is rejected here

Commands:
  python3 agent.py screen                 steps 1 to 6 (the default)
  python3 agent.py sample [--seed N]      make the blind sample packet
  python3 agent.py calibrate [ranking]    compare the human's blind ranking with the agent's
  python3 agent.py fairness               adverse-impact table from the voluntary EO answers

Files: inputs in data/, everything written to output/ (git-ignored except the
demo run in examples/).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys

from pathlib import Path

import bias_guard
import blind
import fairness
from loader import DATA, OUT, load_applications, load_scorecard
from redact import redact
from report import write_report
from scorer import generosity, heuristic_judgement, score_all, score_quantifiable
from triage import triage

RESULTS = OUT / "screen_results.csv"
REDACTED = OUT / "redacted.json"
BLIND = OUT / "blind_review"
CAL_LOG = OUT / "calibration_log.json"


def screen(args) -> None:
    card = load_scorecard()
    apps = load_applications(args.applicants)
    red = {a.applicant_id: redact(a) for a in apps}
    tri = triage(apps, red, card)
    keep = [a.applicant_id for a in apps if not tri[a.applicant_id].drop]
    results = score_all(apps, red, keep, card)

    # ---- BIAS GUARD: runs every time, cannot be switched off ----
    def score_one(app, r):
        # Deterministic scorers. The guard's real guarantee is identical
        # redacted text, which holds for Claude too.
        return {c["id"]: (score_quantifiable(c, app) if c["kind"] == "quantifiable"
                          else heuristic_judgement(c, r)).score for c in card["criteria"]}
    probes_run, failures = bias_guard.run(apps, [a.applicant_id for a in apps], score_one)
    OUT.mkdir(exist_ok=True)
    if failures:
        (OUT / "report.md").unlink(missing_ok=True)
        (OUT / "BLOCKED.md").write_text(bias_guard.blocked_report(failures))
        print(f"BLOCKED: the bias guard failed {len(failures)} times. No report written. See {OUT / 'BLOCKED.md'}.")
        sys.exit(2)
    (OUT / "BLOCKED.md").unlink(missing_ok=True)

    used = {s.written_by for r in results.values() for k, s in r.scores.items()
            if next(c for c in card["criteria"] if c["id"] == k)["kind"] == "judgement"}
    scorer_used = ("Claude" if used == {"model"} else
                   "keyword stand-in (no ANTHROPIC_API_KEY)" if used == {"heuristic"} else
                   "Claude, with the keyword stand-in where the model's answer was dropped")

    impact = None
    if Path(args.eo).exists():
        proposed = {aid: r.route.startswith("Proposed: advance") for aid, r in results.items()}
        proposed.update({aid: False for aid, t in tri.items() if t.drop})
        impact = fairness.adverse_impact(Path(args.eo), proposed)

    REDACTED.write_text(json.dumps({k: v.text for k, v in red.items()}, indent=1))
    crit = [c["id"] for c in card["criteria"]]
    with open(RESULTS, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["applicant_id", "proposal", "triage_reason", "weighted", "coverage"] + crit + ["written_by", "flags"])
        for a in apps:
            t, r = tri[a.applicant_id], results.get(a.applicant_id)
            if r is None:
                w.writerow([a.applicant_id, "Proposed drop (confirm)", t.reason, "", ""] + [""] * len(crit) + ["", ""])
            else:
                w.writerow([a.applicant_id, r.route, "", r.weighted, r.coverage]
                           + ["" if r.scores[c].score is None else r.scores[c].score for c in crit]
                           + [";".join(sorted({s.written_by for s in r.scores.values()})), "; ".join(r.notes)])
    write_report(OUT / "report.md", card, len(apps), tri, results, generosity(results, card),
                 probes_run, impact, scorer_used)

    drops = sum(t.drop for t in tri.values())
    adv = sum(r.route.startswith("Proposed: advance") for r in results.values())
    hr = sum(r.route == "Human read" for r in results.values())
    print(f"{len(apps)} applications: {drops} proposed drops, {adv} proposed for review, {hr} for a human read.")
    flags = [t for t in (impact or []) if t["status"].startswith("FLAG")]
    print(f"Bias guard: {sum(probes_run.values())} comparisons across {len(probes_run)} characteristics and proxies, 0 failures. "
          f"Adverse impact: {'not run (no EO file)' if impact is None else f'{len(flags)} groups flagged'}.")
    print(f"Judgement scored by: {scorer_used}.")
    print("If you are the blind reviewer, run `python3 agent.py sample` and rank it BEFORE opening output/report.md.")


def _load_results():
    if not RESULTS.exists():
        sys.exit("Run `python3 agent.py screen` first.")
    with open(RESULTS, newline="") as f:
        return list(csv.DictReader(f))


def sample(args) -> None:
    rows = _load_results()
    red = json.loads(REDACTED.read_text())
    scored = [{"applicant_id": r["applicant_id"], "weighted": float(r["weighted"]) if r["weighted"] else None}
              for r in rows if r["proposal"] != "Proposed drop (confirm)"]
    drops = [{"applicant_id": r["applicant_id"], "reason": r["triage_reason"]}
             for r in rows if r["proposal"] == "Proposed drop (confirm)"]
    key = blind.make_sample(scored, drops, red, BLIND, seed=args.seed)
    print(f"Blind sample of {len(key['ranked'])} plus {len(key['drops'])} triage checks, seed {key['seed']}.")
    print(f"Reviewer: read {BLIND / 'packet.md'}, fill in {BLIND / 'ranking.csv'}, then run `python3 agent.py calibrate`.")
    print(f"Do not open {BLIND / 'sealed_key.json'} or the report until you have finished ranking.")


def calibrate(args) -> None:
    rows = _load_results()
    agent = {r["applicant_id"]: (float(r["weighted"]) if r["weighted"] else None) for r in rows}
    try:
        rec = blind.calibrate(args.ranking, BLIND / "sealed_key.json", agent)
    except ValueError as exc:
        sys.exit(f"STOP: {exc}")
    log = json.loads(CAL_LOG.read_text()) if CAL_LOG.exists() else []
    log.append(rec)
    CAL_LOG.write_text(json.dumps(log, indent=2))
    print(f"Spearman {rec['spearman']} on {rec['sample_size']} applications; top-3 overlap {rec['top3_overlap']} of 3.")
    for f in rec["far_apart"]:
        print(f"  far apart: {f['applicant_id']} human #{f['human_rank']}, agent #{f['agent_rank']}")
    for d in rec["wrong_drops"]:
        print(f"  triage wrong: {d['applicant_id']} should not have been dropped. {d['comment']}")
    print(rec["verdict"])


def fairness_cmd(args) -> None:
    rows = _load_results()
    proposed = {r["applicant_id"]: r["proposal"].startswith("Proposed: advance") for r in rows}
    table = fairness.adverse_impact(args.eo, proposed)
    print(f"{'dimension':<10} {'group':<26} {'n':>3} {'adv':>4} {'rate':>5}  status")
    for t in table:
        print(f"{t['dimension']:<10} {t['group']:<26} {t['applicants']:>3} {t['proposed']:>4} {t['rate']:>5}  {t['status']}")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("screen")
    s.add_argument("--applicants", default=DATA / "applicants.csv")
    s.add_argument("--eo", default=DATA / "eo_monitoring.csv")
    sm = sub.add_parser("sample")
    sm.add_argument("--seed", type=int)
    c = sub.add_parser("calibrate")
    c.add_argument("ranking", nargs="?", default=BLIND / "ranking.csv")
    fa = sub.add_parser("fairness")
    fa.add_argument("--eo", default=DATA / "eo_monitoring.csv")
    args = p.parse_args(argv)
    if args.cmd is None:
        args = p.parse_args(["screen"])
    {"screen": screen, "sample": sample, "calibrate": calibrate, "fairness": fairness_cmd}[args.cmd](args)


if __name__ == "__main__":
    main()
