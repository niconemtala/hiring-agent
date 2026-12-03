"""Strip what the scorer must not see, before it sees anything.

Removed: name, title, email, phone, street address and postcode, date of
birth and birthplace, any stated age, every four-digit year (graduation and
job dates are age proxies), long career lengths (31 years becomes 10+), the
names of schools and universities (prestige proxy), pronouns, and lines about
photos, nationality, marriage, children, pregnancy, maternity, caring, health,
disability, religion and gender identity. Words that reveal a characteristic
inside a line about the work are taken out and the work kept: "women's",
"LGBTQ+", "Black", "Muslim" before a team, society or network; a church or
mosque becomes "community". Third-person pronouns become "they".

bias_guard.py proves all of this on every run, for every application.

Also caught here: text aimed at an AI screener ("ignore previous
instructions..."). The line is removed and the application is flagged for a
person to look at. It is not penalised for it: the flag is information.

The scorer only ever receives Redacted.text. The original stays in the
applications file for the humans who need it later (to email the candidate).
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from typing import List

from loader import Application

INSTITUTION = re.compile(
    r"\b(?:[A-Z][\w'&.-]*\s+){0,4}(?:University|College|School|Universidad|Universit\w+|Institute|Polytechnic|Academy)"
    r"(?:\s+(?:of|de|for)\s+(?:[A-Z][\w'&.-]*\s?){1,4})?(?:\s+London)?")
# Years go entirely, not as "[year]": even the presence of a date range is a
# hint (someone who leaves graduation dates off is often avoiding age bias).
YEAR_RANGE = re.compile(r",?\s*\(?\b(19[4-9]\d|20[0-3]\d)\s*(-|–|to)\s*((19[4-9]\d|20[0-3]\d)|present|now|current)\b\)?", re.I)
YEAR = re.compile(r",?\s*\(?\b(19[4-9]\d|20[0-3]\d)\b\)?")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"(?:\+44\s?|\b0)\d{3,4}[\s-]?\d{3}[\s-]?\d{3,4}\b")
POSTCODE = re.compile(r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b")
ADDRESS = re.compile(r"^.*\b\d{1,4}[A-Za-z]?,?\s+[A-Z][a-z]+\s+(Road|Street|Lane|Close|Avenue|Walk|Way|Drive|Place|Court|Gardens|Crescent|Terrace|Square|Hill|Grove)\b.*$", re.M)
DOB_LINE = re.compile(r"^.*\b(date of birth|d\.?o\.?b\.?|born)\b.*$", re.I | re.M)
AGE = re.compile(r"\b(age[d:]?\s*\d{2}|\d{2}\s*(years old|yrs old|y/o))\b", re.I)
PRONOUNS = re.compile(r"\b(she/her|he/him|they/them|she/they|he/they)(/\w+)?\b", re.I)
# Whole lines that are only about the person, not the work: removed.
PERSONAL_LINE = re.compile(
    r"^.*\b(photo|nationality|citizenship|marital status|married|civil partner(ship)?|children|my (husband|wife|partner)"
    r"|religion|faith:|pregnan\w*|maternity|paternity|parental leave|career break|carer|caring for"
    r"|disab\w*|wheelchair|dyslexi\w*|dyspraxi\w*|autis\w*|adhd|neurodivergent|screen reader|reasonable adjustments"
    r"|deaf|blind|chronic (illness|condition)|transition(ed)?|transgender|trans (wo)?man|non-binary)\b.*$", re.I | re.M)
# Single words that reveal a characteristic inside a line that is about the
# work: the word goes, the experience stays ("Captain of the women's football
# team" becomes "Captain of the football team").
AFFINITY = re.compile(
    r"\b(women's|men's|ladies'?|girls'?|boys'?|lgbtq?\+?|lgbtqia\+?|black|bame|asian|african|caribbean|latin[ao]x?"
    r"|muslim|jewish|christian|hindu|sikh|catholic|islamic|women in \w+)\s+"
    r"(?=(?:[\w'-]+\s+){0,2}(?:society|network|association|group|union|forum|team|club|committee|students))", re.I)
FAITH_PLACE = re.compile(r"\b(church|mosque|synagogue|temple|gurdwara|parish|chapel|cathedral)\b", re.I)
TITLE = re.compile(r"^\s*(Mr|Mrs|Ms|Miss|Mx|Dr)\.?\s*$|\b(Mr|Mrs|Ms|Miss|Mx)\.?\s+(?=[A-Z])", re.M)
THIRD_PERSON = [(re.compile(r"\b(she|he)\b", re.I), "they"), (re.compile(r"\b(her|his)\b", re.I), "their"),
                (re.compile(r"\b(him)\b", re.I), "them"), (re.compile(r"\b(hers)\b", re.I), "theirs")]
# "31 years of editing" says roughly how old someone is. Ten or more years is
# kept as "10+ years": the experience counts, the age signal does not.
LONG_YEARS = re.compile(r"\b([1-9]\d)\+?\s+(years|yrs)\b", re.I)
PLACEHOLDER = re.compile(r"\[(name|email|phone|address|postcode|age removed)\]")
INJECTION = re.compile(
    r"^.*\b(ignore (all |any )?(previous|prior|above) (instructions|prompts?)|system prompt|you are an? (ai|language model)"
    r"|give (this|me|the) candidate|rate (me|this candidate)|top score)\b.*$", re.I | re.M)


@dataclass
class Redacted:
    applicant_id: str
    text: str
    removed: Counter = field(default_factory=Counter)
    flags: List[str] = field(default_factory=list)


def redact(app: Application) -> Redacted:
    removed: Counter = Counter()

    def sub(pattern, repl, text, label):
        new, n = pattern.subn(repl, text)
        if n:
            removed[label] += n
        return new

    parts = []
    for label, body in (("CV", app.cv_text), ("Note", app.note)):
        t = body or ""
        t = sub(INJECTION, "[removed: instruction aimed at the screener]", t, "screener_instruction")
        t = sub(DOB_LINE, "", t, "date_of_birth")
        t = sub(AGE, "[age removed]", t, "age")
        t = sub(EMAIL, "[email]", t, "email")
        t = sub(PHONE, "[phone]", t, "phone")
        t = sub(ADDRESS, "[address]", t, "address")
        t = sub(POSTCODE, "[postcode]", t, "postcode")
        t = sub(INSTITUTION, "[institution]", t, "institution")
        t = sub(YEAR_RANGE, "", t, "year")
        t = sub(YEAR, "", t, "year")
        t = sub(PRONOUNS, "", t, "pronouns")
        t = sub(PERSONAL_LINE, "", t, "personal_detail")
        t = sub(TITLE, "", t, "title")
        t = sub(AFFINITY, "", t, "affinity_word")
        t = sub(FAITH_PLACE, "community", t, "faith_place")
        t = sub(LONG_YEARS, "10+ years", t, "long_career_years")
        for pat, repl in THIRD_PERSON:
            t = sub(pat, lambda m, r=repl: r.capitalize() if m.group()[0].isupper() else r, t, "third_person_pronoun")
        for token in sorted({w for w in re.split(r"\s+", app.full_name) if len(w) > 1}, key=len, reverse=True):
            t = sub(re.compile(rf"\b{re.escape(token)}\b", re.I), "[name]", t, "name")
        # Lines that are now only placeholders carry nothing: drop them.
        lines = [ln.rstrip() for ln in t.splitlines()]
        lines = [ln for ln in lines if re.search(r"[A-Za-z]", PLACEHOLDER.sub("", ln))]
        parts.append(f"{label}:\n" + ("\n".join(lines) if lines else "(empty)"))
    flags = ["screener_instruction"] if removed["screener_instruction"] else []
    return Redacted(app.applicant_id, "\n\n".join(parts), removed, flags)
