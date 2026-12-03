"""Push screening results into a Notion candidates database.

Ownership rule: the agent writes only its own columns (Agent proposal, Agent
score, Coverage, Flags, Blind sample, Review ID). Stage, Reviewer and Decided
by belong to people: the agent sets Stage to "Applied" when it first creates a
row and never touches it again, so a person moving a card is never undone.

Never sent to Notion: equal-opportunities answers, the redacted text, the
answer key. Names go in their own column so the Blind review view can hide
them along with the agent's scores.

  python3 notion_sync.py                          dry run: print what would be sent
  python3 notion_sync.py --create PARENT_PAGE_ID  create the database (needs NOTION_TOKEN)
  python3 notion_sync.py --push DATABASE_ID       create or update one row per applicant

Views are not created by the API version used here. Make these four in Notion
(README, "Notion setup", has the filters):
  Pipeline (board by Stage), By reviewer (board by Reviewer),
  Blind review (Blind sample is checked; hide Name and every Agent column),
  Needs a person (Agent proposal is Proposed drop or Human read).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import urllib.request

from loader import DATA, OUT

API = "https://api.notion.com/v1"
VERSION = "2022-06-28"

PROPOSALS = ["Proposed drop (confirm)", "Human read", "Proposed: advance to human review", "Proposed: hold"]
STAGES = ["Applied", "Screened", "Call", "Task", "Final", "Offer", "Not progressed", "Withdrawn"]

SCHEMA = {
    "Applicant": {"title": {}},
    "Name": {"rich_text": {}},
    "Stage": {"select": {"options": [{"name": s} for s in STAGES]}},
    "Reviewer": {"people": {}},
    "Decided by": {"people": {}},
    "Agent proposal": {"select": {"options": [{"name": p} for p in PROPOSALS]}},
    "Agent score": {"number": {"format": "number"}},
    "Coverage": {"number": {"format": "percent"}},
    "Flags": {"rich_text": {}},
    "Blind sample": {"checkbox": {}},
    "Review ID": {"rich_text": {}},
    "Human rank": {"number": {"format": "number"}},
}


def _text(s: str) -> dict:
    return {"rich_text": [{"text": {"content": s[:2000]}}]} if s else {"rich_text": []}


def agent_properties(row: dict, review_id: str) -> dict:
    """Only the columns the agent owns."""
    return {
        "Agent proposal": {"select": {"name": row["proposal"]}},
        "Agent score": {"number": float(row["weighted"]) if row["weighted"] else None},
        "Coverage": {"number": float(row["coverage"]) if row["coverage"] else None},
        "Flags": _text(row["triage_reason"] or row["flags"]),
        "Blind sample": {"checkbox": bool(review_id)},
        "Review ID": _text(review_id),
    }


def _request(method: str, path: str, token: str, body: dict = None) -> dict:
    req = urllib.request.Request(f"{API}{path}", method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Notion-Version": VERSION,
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def create_database(token: str, parent_page: str) -> str:
    db = _request("POST", "/databases", token, {
        "parent": {"type": "page_id", "page_id": parent_page},
        "title": [{"text": {"content": "Candidates (synthetic demo)"}}],
        "properties": SCHEMA})
    return db["id"]


def _existing(token: str, db: str) -> dict:
    out, cursor = {}, None
    while True:
        body = {"page_size": 100, **({"start_cursor": cursor} if cursor else {})}
        page = _request("POST", f"/databases/{db}/query", token, body)
        for r in page["results"]:
            title = r["properties"]["Applicant"]["title"]
            if title:
                out[title[0]["plain_text"]] = r["id"]
        if not page.get("has_more"):
            return out
        cursor = page["next_cursor"]


def load_rows():
    with open(OUT / "screen_results.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    with open(DATA / "applicants.csv", newline="") as f:
        names = {r["applicant_id"]: r["full_name"] for r in csv.DictReader(f)}
    key_path = OUT / "blind_review" / "sealed_key.json"
    review = {}
    if key_path.exists():  # the review id is shown, not the mapping file itself
        k = json.loads(key_path.read_text())
        review = {aid: rid for rid, aid in {**k["ranked"], **k["drops"]}.items()}
    return rows, names, review


def main() -> None:
    p = argparse.ArgumentParser()
    g = p.add_mutually_exclusive_group()
    g.add_argument("--create", metavar="PARENT_PAGE_ID")
    g.add_argument("--push", metavar="DATABASE_ID")
    a = p.parse_args()
    if not (OUT / "screen_results.csv").exists():
        sys.exit("Run `python3 agent.py screen` first.")
    rows, names, review = load_rows()

    if not a.create and not a.push:
        sample = rows[0]
        print(f"Dry run: {len(rows)} rows would be created or updated. First row's agent columns:")
        print(json.dumps(agent_properties(sample, review.get(sample["applicant_id"], "")), indent=2))
        return
    token = os.environ.get("NOTION_TOKEN", "").strip()
    if not token:
        sys.exit("Set NOTION_TOKEN (an internal integration token shared with the parent page).")
    if a.create:
        print(f"Created database {create_database(token, a.create)}. Now run --push with that id.")
        return
    existing = _existing(token, a.push)
    created = updated = 0
    for r in rows:
        aid = r["applicant_id"]
        props = agent_properties(r, review.get(aid, ""))
        if aid in existing:
            _request("PATCH", f"/pages/{existing[aid]}", token, {"properties": props})
            updated += 1
        else:
            props.update({"Applicant": {"title": [{"text": {"content": aid}}]},
                          "Name": _text(names.get(aid, "")), "Stage": {"select": {"name": "Applied"}}})
            _request("POST", "/pages", token, {"parent": {"database_id": a.push}, "properties": props})
            created += 1
    print(f"Notion: {created} created, {updated} updated. Stage, Reviewer and Decided by were not touched.")


if __name__ == "__main__":
    main()
