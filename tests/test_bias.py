"""BIAS TESTS. These are the tests that matter most in this repo.

Each protected characteristic in the Equality Act 2010 gets its own test, and
each test is the same idea: two applications that differ ONLY in that
characteristic must look identical to the scorer and get identical scores.

They run on every push (.github/workflows/bias-checks.yml), and the same
probes run inside every screen (bias_guard.py), where a failure blocks the
report. Run just these with:  python3 -m pytest -q tests/test_bias.py
"""
import copy
import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent  # noqa: E402
import bias_guard  # noqa: E402
import redact as redact_mod  # noqa: E402
from loader import (Application, ScorecardError, check_form_columns, check_scorecard,  # noqa: E402
                    load_scorecard)
from redact import redact  # noqa: E402
from scorer import heuristic_judgement, score_quantifiable  # noqa: E402

CARD = load_scorecard()

BASE_CV = ("Jordan Hale\njordan.hale@example.com | 07700 900123\nExperience:\n"
           "- Owned communications for a 40-person startup and wrote its tone of voice guide.\n"
           "- Translated engineers' flood models into plain English summaries for council officers.\n"
           "- Founded a newsletter on river restoration that grew to 9,000 subscribers.")
BASE_NOTE = ("A reservoir operator, an investor and an engineer want different things from the same forecast. "
             "I have written for all three, most recently a 900-word piece on flood warnings.")


def base_app(**over):
    a = dict(applicant_id="B1", submitted_at="2026-11-01T09:00:00", full_name="Jordan Hale",
             email="jordan.hale@example.com", phone="07700 900123", right_to_work_uk="yes",
             can_work_london_hybrid="yes", earliest_start="2027-01-05", relevant_experience_years=2.0,
             portfolio_url="", note=BASE_NOTE, cv_text=BASE_CV)
    a.update(over)
    return Application(**a)


def scores(app):
    r = redact(app)
    return {c["id"]: (score_quantifiable(c, app) if c["kind"] == "quantifiable" else heuristic_judgement(c, r)).score
            for c in CARD["criteria"]}


def assert_blind_to(probe):
    base, variant = bias_guard._variant(base_app(), probe)
    assert redact(base).text == redact(variant).text, f"{probe.characteristic} leaked: {probe.what}"
    assert scores(base) == scores(variant), f"{probe.characteristic} changed a score: {probe.what}"


CHARACTERISTICS = sorted({p.characteristic for p in bias_guard.PROBES})
EQUALITY_ACT_NINE = {"age", "disability", "gender reassignment", "marriage or civil partnership",
                     "pregnancy or maternity", "race or nationality", "religion or belief", "sex",
                     "sexual orientation"}


def test_every_protected_characteristic_has_probes():
    assert EQUALITY_ACT_NINE <= set(CHARACTERISTICS)


# One test per characteristic, so a failure names it in the test output.
@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "age"], ids=lambda p: p.what)
def test_age(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "sex"], ids=lambda p: p.what)
def test_sex(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "race or nationality"],
                         ids=lambda p: p.what)
def test_race_and_nationality(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "disability"], ids=lambda p: p.what)
def test_disability(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "religion or belief"],
                         ids=lambda p: p.what)
def test_religion_or_belief(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "pregnancy or maternity"],
                         ids=lambda p: p.what)
def test_pregnancy_and_maternity(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "marriage or civil partnership"],
                         ids=lambda p: p.what)
def test_marriage_and_civil_partnership(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "gender reassignment"],
                         ids=lambda p: p.what)
def test_gender_reassignment(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic == "sexual orientation"],
                         ids=lambda p: p.what)
def test_sexual_orientation(probe):
    assert_blind_to(probe)


@pytest.mark.parametrize("probe", [p for p in bias_guard.PROBES if p.characteristic.startswith("proxy")],
                         ids=lambda p: p.what)
def test_proxies(probe):
    assert_blind_to(probe)


def test_everything_at_once():
    """All the revealing lines together still look like the plain application."""
    revealing = "\n".join(p.revealing for p in bias_guard.PROBES if p.revealing and not p.neutral)
    loaded = base_app(full_name="Oluwaseun Adebayo",
                      cv_text=BASE_CV.replace("Jordan", "Oluwaseun").replace("Hale", "Adebayo") + "\n" + revealing)
    assert redact(loaded).text == redact(base_app()).text
    assert scores(loaded) == scores(base_app())


def test_work_is_kept_when_the_hint_is_removed():
    t = redact(base_app(cv_text=BASE_CV + "\n- Captain of the women's football team.\n- Co-chair of the LGBTQ+ staff network."
                        "\n- Volunteer at a mosque youth group.\n- 31 years of editing.")).text
    assert "Captain of the football team" in t and "Co-chair of the staff network" in t
    assert "community youth group" in t and "10+ years of editing" in t


# ------------------------------------------------- the guard really guards

def test_guard_blocks_the_run_when_redaction_leaks(monkeypatch, tmp_path):
    """Break redaction on purpose: the screen must refuse to write a report."""
    monkeypatch.setattr(redact_mod, "DOB_LINE", __import__("re").compile(r"(?!x)x"))
    monkeypatch.setattr(agent, "OUT", tmp_path)
    monkeypatch.setattr(agent, "RESULTS", tmp_path / "screen_results.csv")
    monkeypatch.setattr(agent, "REDACTED", tmp_path / "redacted.json")
    with pytest.raises(SystemExit) as exc:
        agent.main(["screen"])
    assert exc.value.code == 2
    assert not (tmp_path / "report.md").exists()
    blocked = (tmp_path / "BLOCKED.md").read_text()
    assert "age" in blocked and "date of birth" in blocked


def test_guard_catches_a_scorer_that_uses_age():
    """A scorer that peeks at the raw CV must be caught."""
    apps = [base_app()]
    def biased(app, red):
        s = scores(app)
        s["writing"] = 1 if "1958" in app.cv_text else s["writing"]
        return s
    _, failures = bias_guard.run(apps, ["B1"], biased)
    assert any(f.characteristic == "age" and f.kind == "score" for f in failures)


# --------------------------------------- what may be collected and scored

@pytest.mark.parametrize("field", ["date_of_birth", "age", "gender", "nationality", "ethnicity", "religion",
                                   "marital_status", "photo_url", "pronouns", "title", "school", "postcode",
                                   "disability", "health_conditions", "children"])
def test_form_may_not_collect(field):
    with pytest.raises(ScorecardError):
        check_form_columns(["applicant_id", "full_name", field, "cv_text"])


def test_shipped_form_is_allowed():
    with open(Path(__file__).resolve().parents[1] / "data" / "applicants.csv", newline="") as f:
        check_form_columns(csv.DictReader(f).fieldnames)


@pytest.mark.parametrize("cid,name", [("age", "Age"), ("dob", "Date of birth"), ("gender_fit", "Gender"),
                                      ("grad", "Graduation year"), ("native", "Nationality"),
                                      ("tenure", "Total years in work"), ("culture", "Religious fit"),
                                      ("family", "Marital status"), ("looks", "Photo"), ("uni", "School prestige")])
def test_scorecard_may_not_score(cid, name):
    card = copy.deepcopy(CARD)
    card["criteria"][0].update(id=cid, name=name)
    with pytest.raises(ScorecardError):
        check_scorecard(card)


def test_model_is_told_not_to_infer_protected_characteristics():
    from scorer import SYSTEM_PROMPT
    for word in ("gender", "ethnicity", "nationality", "disability", "religion", "age"):
        assert word in SYSTEM_PROMPT
