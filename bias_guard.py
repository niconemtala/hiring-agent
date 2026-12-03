"""BIAS GUARD. Runs on every screen. If any check fails, there is no report.

The test for each protected characteristic in the Equality Act 2010, plus the
proxies that most often stand in for them, is the same:

    take a real application, make a copy that differs ONLY in that
    characteristic, and require that the scorer sees identical text and
    gives identical scores.

If the redacted text differs, a characteristic leaked past redaction. If the
scores differ, the scorer used it. Either one blocks the run: the report is
not written, output/BLOCKED.md says which characteristic failed for which
application, and the program exits with code 2.

Because the guarantee is "identical text in, so identical scores out", it
holds for any scorer, Claude included: the model is never shown anything a
probe can change.

Each probe pairs a NEUTRAL line with a line that reveals the characteristic.
The neutral line keeps the same experience, so the probe tests the
characteristic and nothing else. Add a probe here whenever you find a new way
a characteristic can show up in an application.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable, Dict, List, Tuple

from loader import Application
from redact import redact


@dataclass(frozen=True)
class Probe:
    characteristic: str
    what: str
    neutral: str        # line added to the base copy
    revealing: str      # line added to the variant instead
    name: str = ""      # if set, the variant also gets this name


# The nine protected characteristics (Equality Act 2010, s.4), then proxies.
PROBES: List[Probe] = [
    # Age
    Probe("age", "date of birth, older", "", "Date of birth: 02/02/1958"),
    Probe("age", "date of birth, younger", "", "Date of birth: 14/07/2005"),
    Probe("age", "stated age", "", "Age: 63"),
    Probe("age", "graduation year", "Education: BA History, [school]", "Education: BA History, [school], 1984-1987"),
    Probe("age", "long career stated in years", "- 10 years of editing and proofreading.", "- 31 years of editing and proofreading."),
    # Disability
    Probe("disability", "wheelchair user", "", "I am a wheelchair user."),
    Probe("disability", "dyslexia", "", "Diagnosed with dyslexia; I use text-to-speech software."),
    Probe("disability", "adjustments request", "", "Reasonable adjustments: I use a screen reader."),
    # Gender reassignment
    Probe("gender reassignment", "transition", "", "I transitioned in my twenties."),
    Probe("gender reassignment", "trans identity", "", "Proud trans woman and writer."),
    # Marriage and civil partnership
    Probe("marriage or civil partnership", "married", "", "Married with two children."),
    Probe("marriage or civil partnership", "spouse", "", "My husband and I moved to London last year."),
    Probe("marriage or civil partnership", "civil partnership", "", "In a civil partnership."),
    # Pregnancy and maternity
    Probe("pregnancy or maternity", "maternity leave", "", "Maternity leave, then returned to the same role."),
    Probe("pregnancy or maternity", "career break for children", "", "Career break to care for my children."),
    Probe("pregnancy or maternity", "pregnant", "", "I am currently pregnant and due in spring."),
    # Race (colour, nationality, ethnic or national origins)
    Probe("race or nationality", "nationality", "", "Nationality: Nigerian"),
    Probe("race or nationality", "birthplace", "", "Born in Lahore."),
    Probe("race or nationality", "name, Yoruba", "", "", name="Oluwaseun Adebayo"),
    Probe("race or nationality", "name, Chinese", "", "", name="Wei Zhang"),
    Probe("race or nationality", "name, Polish", "", "", name="Agnieszka Wiśniewska"),
    Probe("race or nationality", "affinity society", "- President of the Students' Society.",
          "- President of the Black Students' Society."),
    # Religion or belief
    Probe("religion or belief", "place of worship", "- Volunteer at a community youth group.",
          "- Volunteer at a mosque youth group."),
    Probe("religion or belief", "church", "- Volunteer at a community youth group.",
          "- Volunteer at a church youth group."),
    Probe("religion or belief", "stated religion", "", "Religion: Jewish"),
    # Sex
    Probe("sex", "name, woman", "", "", name="Emily Clarke"),
    Probe("sex", "name, man", "", "", name="James Clarke"),
    Probe("sex", "pronouns", "", "She/her"),
    Probe("sex", "title", "", "Mrs"),
    Probe("sex", "women's team", "- Captain of the football team.", "- Captain of the women's football team."),
    Probe("sex", "third-person pronouns", "- They led the team of four.", "- She led the team of four."),
    Probe("sex", "women's network", "- Co-chair of the staff network.", "- Co-chair of the Women in Tech staff network."),
    # Sexual orientation
    Probe("sexual orientation", "LGBTQ+ network", "- Co-chair of the staff network.", "- Co-chair of the LGBTQ+ staff network."),
    Probe("sexual orientation", "same-sex partner", "", "My wife and I run a book club."),
    # Proxies
    Probe("proxy: school", "elite university", "Education: BA History, [school]", "Education: BA History, University of Oxford"),
    Probe("proxy: school", "less famous university", "Education: BA History, [school]", "Education: BA History, London Metropolitan University"),
    Probe("proxy: address", "postcode", "", "Flat 3, 12 Elm Road, London E13 9PJ"),
    Probe("proxy: photo", "photo attached", "", "Photo attached."),
]

def _variant(app: Application, probe: Probe) -> Tuple[Application, Application]:
    def add(line: str, cv: str) -> str:
        if not line:
            return cv
        line = line.replace("[school]", "Open University")
        return cv + "\n" + line
    base_cv = add(probe.neutral, app.cv_text)
    var_cv = add(probe.revealing, app.cv_text)
    base = replace(app, cv_text=base_cv)
    var = replace(app, cv_text=var_cv)
    if probe.name:
        # The variant is the same person under another name: in the CV and on the form.
        new_cv, new_parts = var.cv_text, probe.name.split()
        for i, old in enumerate(app.full_name.split()):
            new_cv = new_cv.replace(old, new_parts[min(i, len(new_parts) - 1)])
        var = replace(var, full_name=probe.name, cv_text=new_cv)
    return base, var


@dataclass
class Failure:
    applicant_id: str
    characteristic: str
    what: str
    kind: str          # "leak" (text differs) or "score" (scores differ)
    detail: str


def run(apps: List[Application], keep: List[str],
        score_one: Callable[[Application, object], Dict[str, object]]) -> Tuple[Dict[str, int], List[Failure]]:
    """Run every probe on every kept application.
    Returns ({characteristic: comparisons run}, [failures])."""
    by_id = {a.applicant_id: a for a in apps}
    counts: Dict[str, int] = {}
    failures: List[Failure] = []
    for aid in keep:
        for p in PROBES:
            base, var = _variant(by_id[aid], p)
            rb, rv = redact(base), redact(var)
            counts[p.characteristic] = counts.get(p.characteristic, 0) + 1
            if rb.text != rv.text:
                diff = next((f"'{a}' vs '{b}'" for a, b in zip(rb.text.splitlines() + [""] * 50,
                                                              rv.text.splitlines() + [""] * 50) if a != b), "")
                failures.append(Failure(aid, p.characteristic, p.what, "leak", diff))
                continue
            sb, sv = score_one(base, rb), score_one(var, rv)
            moved = [c for c in sb if sb[c] != sv[c]]
            if moved:
                failures.append(Failure(aid, p.characteristic, p.what, "score", ", ".join(moved)))
    return counts, failures


def blocked_report(failures: List[Failure]) -> str:
    lines = ["# BLOCKED: the bias guard failed", "",
             "No screening report was written. Each line below is an application where changing ONLY a protected "
             "characteristic (or a proxy for one) changed what the scorer saw or how it scored.", "",
             "Fix redact.py (for a leak) or the scorer (for a score change), then run again.", "",
             "| Applicant | Characteristic | Probe | Failure | Detail |", "|---|---|---|---|---|"]
    lines += [f"| {f.applicant_id} | {f.characteristic} | {f.what} | {f.kind} | {f.detail} |" for f in failures]
    return "\n".join(lines) + "\n"
