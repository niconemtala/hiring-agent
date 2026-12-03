"""Read the scorecard and the applications, and refuse an unlawful scorecard
or an application form that collects a protected characteristic.

The scorecard guard runs on every load. A criterion, knockout or form field
that names a protected characteristic (Equality Act 2010), or an obvious proxy
for one, stops the program before anything is scored. Age is the one the
original brief asked about: scoring on it is direct discrimination, and
"years since graduating" or "total years in work" stand in for it.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

HERE = Path(__file__).parent
DATA = HERE / "data"
OUT = HERE / "output"

# The nine protected characteristics, plus proxies that have caught out real screeners.
PROTECTED = [
    r"\bage\b", r"\bages?d\b", r"date.of.birth", r"\bdob\b", r"birth", r"year.of.graduation", r"graduation.year",
    r"years.since", r"total.years", r"\bgender\b", r"\bsex\b", r"\bpregnan", r"maternity", r"\bmarri", r"marital", r"civil.partner",
    r"\brace\b", r"ethnic", r"nationality", r"national.origin", r"colou?r", r"religio", r"\bbelief", r"\bfaith\b",
    r"disab", r"sexual.orientation", r"gender.reassign", r"\btrans\b", r"photo", r"\bname\b", r"accent",
    r"\btitle\b", r"pronoun", r"health", r"children", r"\bdependants?\b", r"spouse", r"postcode", r"\bschool\b",
    r"universit", r"\bbirthplace", r"place.of.birth", r"visa.status", r"passport",
]


class ScorecardError(ValueError):
    pass


def check_scorecard(card: dict) -> None:
    """Raise if anything in the scorecard would score on a protected characteristic."""
    problems = []
    for c in card["criteria"]:
        text = " ".join([c["id"], c["name"], c.get("source", "")]).lower().replace("_", " ")
        for pat in PROTECTED:
            if re.search(pat, text):
                problems.append(f"criterion '{c['id']}' matches protected term /{pat}/")
    for k in card.get("knockouts", []):
        if any(re.search(p, k["field"].lower().replace("_", " ")) for p in PROTECTED):
            problems.append(f"knockout on '{k['field']}' matches a protected term")
    total = round(sum(c["weight"] for c in card["criteria"]), 6)
    if total != 1.0:
        problems.append(f"weights add up to {total}, not 1.0")
    if problems:
        raise ScorecardError("Scorecard refused:\n  " + "\n  ".join(problems))


def load_scorecard(path: Path = DATA / "scorecard.json") -> dict:
    card = json.loads(Path(path).read_text())
    check_scorecard(card)
    return card


@dataclass
class Application:
    applicant_id: str
    submitted_at: str
    full_name: str
    email: str
    phone: str
    right_to_work_uk: str
    can_work_london_hybrid: str
    earliest_start: str
    relevant_experience_years: float
    portfolio_url: str
    note: str
    cv_text: str

    def form(self) -> Dict[str, str]:
        return {"right_to_work_uk": self.right_to_work_uk.strip().lower(),
                "can_work_london_hybrid": self.can_work_london_hybrid.strip().lower()}


# The form may collect a name (to contact people); it may not collect anything
# else on the protected list. Equal-opportunities answers live in their own file.
FORM_ALLOWED = {"full_name"}


def check_form_columns(columns: List[str]) -> None:
    bad = [c for c in columns if c not in FORM_ALLOWED
           and any(re.search(p, c.lower().replace("_", " ")) for p in PROTECTED)]
    if bad:
        raise ScorecardError("Application form refused: it collects " + ", ".join(bad) + ". Remove these columns; "
                             "equal-opportunities questions belong in the separate, voluntary monitoring file.")


def load_applications(path: Path = DATA / "applicants.csv") -> List[Application]:
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        check_form_columns(reader.fieldnames or [])
        rows = list(reader)
    apps = []
    for r in rows:
        try:
            years = float(r["relevant_experience_years"] or 0)
        except ValueError:
            years = 0.0
        apps.append(Application(**{**r, "relevant_experience_years": years}))
    return apps
