"""First pass: propose dropping only what is clearly not a serious application.

Triage never judges quality. It looks for four things a person would agree on
in seconds, and nothing else:
  - too little to screen (an empty form, "see LinkedIn", keyboard noise)
  - a later copy of an application already received
  - a knockout answer on the form (right to work, office days)
Wrong role, weak CV and odd formatting are NOT triage reasons: those go to
scoring, where a person sees them with evidence.

Every result here is a proposal. A person confirms each drop in the report,
and a random two of the proposed drops go into the blind sample so a human
checks the triage too.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Dict, List, Optional

from loader import Application
from redact import Redacted

MIN_WORDS = 15
WORD = re.compile(r"[A-Za-z]{2,}")


@dataclass
class Triage:
    applicant_id: str
    drop: bool
    reason: str = ""
    duplicate_of: Optional[str] = None


def _meaningful_words(text: str) -> int:
    words = [w for w in WORD.findall(text) if w.lower() not in {"cv", "note", "empty"}]
    # Keyboard noise: no vowel, or one letter repeated.
    return sum(1 for w in words if re.search(r"[aeiouy]", w, re.I) and len(set(w.lower())) > 1
               and w.lower() not in {"asdf", "qwerty", "sdfg", "hjkl"})


def _fingerprint(app: Application) -> str:
    norm = re.sub(r"\s+", " ", (app.cv_text + "|" + app.note).lower()).strip()
    return hashlib.sha256(norm.encode()).hexdigest()


def triage(apps: List[Application], redacted: Dict[str, Redacted], card: dict) -> Dict[str, Triage]:
    out: Dict[str, Triage] = {}
    seen_print: Dict[str, str] = {}
    seen_email: Dict[str, str] = {}
    for app in sorted(apps, key=lambda a: a.submitted_at):
        aid = app.applicant_id
        fp, email = _fingerprint(app), app.email.strip().lower()
        first = seen_print.get(fp) or (seen_email.get(email) if email else None)
        if first:
            out[aid] = Triage(aid, True, f"A copy of {first}, which arrived earlier. The earlier one is kept.", first)
            continue
        seen_print[fp] = aid
        if email:
            seen_email[email] = aid

        if _meaningful_words(redacted[aid].text) < MIN_WORDS:
            out[aid] = Triage(aid, True, f"Too little to screen: fewer than {MIN_WORDS} real words across the CV and note.")
            continue

        failed = [k for k in card["knockouts"] if app.form().get(k["field"]) != k["must_equal"]]
        if failed:
            out[aid] = Triage(aid, True, "Knockout: " + " ".join(
                f"answered '{app.form().get(k['field']) or 'blank'}' to {k['field']}. {k['reason']}" for k in failed))
            continue
        out[aid] = Triage(aid, False)
    return out
