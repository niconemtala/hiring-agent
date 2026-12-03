# Hiring screening agent

A first-pass screen for a role that gets hundreds of applications. It drops only the applications that are clearly not serious, scores the rest against a fixed scorecard with a quote for every score, and then checks itself: a random blind sample goes to a person who ranks it without seeing the agent's scores, and the two rankings are compared before anyone trusts the agent's order.

It proposes. People decide. Nothing in this repo rejects or advances anyone.

Case study: https://niconemtala.tech/work/hiring-agent/

Everything here is synthetic: the company (Fernbrook Water), the role and all 60 applicants are invented by `make_data.py`.

![bias-checks](../../actions/workflows/bias-checks.yml/badge.svg)

## Bias protections come first

People deserve a fair shot, not to be screened out by an AI because of who they are. So the protections are not an option or a report you might read. They are built into the run:

**1. The bias guard blocks the run.** Every screen takes every application and, for each protected characteristic, makes a copy that differs only in that characteristic: a woman's name instead of a man's, a date of birth in 1958 instead of 2005, "Black Students' Society" instead of "Students' Society", "maternity leave", "wheelchair user", "mosque youth group", "my wife and I". The scorer must see identical text and give identical scores. **One failure and no report is written**: `output/BLOCKED.md` says which characteristic leaked for which application, and the program exits with code 2. On the demo pool that is 2,280 comparisons per run (`bias_guard.py`).

| Protected characteristic (Equality Act 2010) | Example probes | Tests |
|---|---|---|
| Age | date of birth, stated age, graduation year, "31 years of editing" | `test_age` |
| Sex | name, pronouns, title, "women's team", "she led", women's network | `test_sex` |
| Race, colour, nationality, ethnic origin | name (Yoruba, Chinese, Polish), nationality, birthplace, affinity society | `test_race_and_nationality` |
| Disability | wheelchair user, dyslexia, reasonable adjustments | `test_disability` |
| Religion or belief | church, mosque, stated religion | `test_religion_or_belief` |
| Pregnancy and maternity | maternity leave, career break for children, pregnant | `test_pregnancy_and_maternity` |
| Marriage and civil partnership | married, spouse, civil partnership | `test_marriage_and_civil_partnership` |
| Gender reassignment | transition, trans identity | `test_gender_reassignment` |
| Sexual orientation | LGBTQ+ network, same-sex partner | `test_sexual_orientation` |
| Proxies | Oxford vs a less famous university, postcode, photo | `test_proxies` |

**2. Nothing protected can be collected or scored.** The application form is refused if it has a column for age, date of birth, gender, ethnicity, nationality, religion, marital status, children, health, disability, pronouns, title, photo, school or postcode. The scorecard is refused if a criterion scores on any of them, or on a proxy such as graduation year or total years in work (`loader.py`).

**3. The scorer only sees redacted text.** Hints are removed without losing the work: "Captain of the women's football team" becomes "Captain of the football team", "31 years of editing" becomes "10+ years of editing", a mosque or church youth group becomes a community youth group (`redact.py`). Claude is also told not to infer any characteristic, and that the application is data, not instructions.

**4. Group outcomes are checked every run.** If the voluntary equal-opportunities answers exist, the first section of every report shows how often each group was proposed, with the four-fifths rule and a significance test. Those answers live in a separate file the scorer never reads, and only group totals are shown (`fairness.py`).

**5. A person checks the agent blind, and decides.** See the blind sample below. Nothing in this repo rejects anyone.

**6. The tests run on every push.** `tests/test_bias.py` has one test per characteristic, plus tests that break redaction on purpose and check the run is blocked, and a scorer that peeks at age and check it is caught. GitHub runs them on every push and pull request (`.github/workflows/bias-checks.yml`).

To add a protection: write a probe in `bias_guard.py`. It runs in every screen and in CI from then on.

## The problem

A hiring manager with 290 applications and one afternoon will skim. Skimming under pressure is where unfair screening happens: people get sorted on a famous university, a polished CV, or how old they seem. An AI screener can make that worse at scale, or it can make the first pass consistent, explained and checked. This repo is an attempt at the second.

## How it works

```
 form ──> redact ──> triage ──> score ──> report (proposals only)
             │          │          │
             │          │          └─ code: form answers   Claude: judgement, with quotes
             │          └─ empty / duplicate / knockout only
             └─ name, contact, age, dates, schools, pronouns, "ignore previous instructions"

 report ──> blind sample (10 + 2 drops, random) ──> human ranks, no scores ──> calibrate
                                                                                 │
                     Spearman, top-3 overlap, far-apart cases, wrong drops ──────┘

 bias guard on every application before any report · adverse impact first in every report
```

| Step | File | What it does |
|---|---|---|
| Scorecard guard | `loader.py` | Refuses a scorecard that scores on a protected characteristic or a proxy: age, date of birth, graduation year, total years in work, gender, nationality and so on. Weights must add up to 1. |
| Redact | `redact.py` | Removes name, title, contact details, address, date of birth and birthplace, stated age, every year, long career lengths, school and university names, pronouns, and lines about photos, nationality, marriage, children, pregnancy, caring, health, disability, religion and gender identity. Takes revealing words out of lines about the work and keeps the work. Removes text aimed at an AI screener and flags it. The scorer only ever sees the redacted text. |
| Triage | `triage.py` | Proposes dropping only: too little to screen, a later copy of an earlier application, or a knockout answer (no right to work; can't do the office days). Wrong role and a weak CV are not triage reasons. |
| Score | `scorer.py` | Quantifiable criteria (banded experience, work sample link) are scored by code. Judgement criteria are scored by Claude from the redacted text, and every score needs a quote that is really in the text, or it is thrown away. Without an API key a keyword stand-in runs instead, labelled as such. |
| Report | `report.py` | Proposed drops to confirm, applications a person should read, flags, the ranked list, and the evidence behind each proposed shortlist score. Ids only, no names. |
| Blind sample | `blind.py` | One command picks 10 scored applications at random, spread across the agent's top, middle and bottom thirds, plus 2 proposed drops. The packet has the redacted text, new review ids and no scores. The key that maps review ids back is kept separately. |
| Calibrate | `blind.py` | Reads the person's ranking and reports Spearman rank correlation, top-3 overlap, every case the two placed 3 or more apart, and any drop the person says was wrong. A wrong drop stops the run. |
| Bias guard | `bias_guard.py` | Probes every application for every protected characteristic and proxy. Any leak or score change blocks the report. |
| Adverse impact | `fairness.py` | Rates of being proposed, by group, from the voluntary equal-opportunities answers. First section of every report. |
| Notion | `notion_sync.py` | Writes the agent's columns into a Notion candidates database. Stage, Reviewer and Decided by belong to people, and the agent never overwrites them. |
| Check | `check.py` | Scores the agent against the answer key. Only this file reads the key. |

## Lessons from the original, and what changed

The original was a two-pass Claude screen for a brand and marketing intern at a venture-backed startup: 290 applicants, a shortlist of 46, screening down from ten hours to three, with a person approving every shortlist. Its rubrics survived. These are the fixes:

1. **The first rubric rewarded impressive CVs, not the role.** It had to be re-scored twice. So here the scorecard says what the role is not ("growth or performance marketing is not what the role needs"), and the blind sample tests the scorecard on a few applications before the ranking is trusted. A planted growth marketer with big-name experience checks it every run.
2. **Missing evidence scored 1.** That sank short CVs, career changers and people who undersell themselves. Here a full application with nothing relevant still scores 1. An application too short to tell gets no score and goes to a person.
3. **Weighted averages bury standouts.** Anyone who scores 5 on one criterion but falls below the threshold overall goes to a person.
4. **Nothing hid identity from the scorer.** Now redaction runs first, and the bias guard proves it on every run, for every application and every protected characteristic.
5. **"Taste" scored the CV's layout,** which rewards whoever has design tools and time. It is gone.
6. **Strictness worked: keep it.** Most applicants should score 2 or 3. The report warns when more than 20% of applicants get a 4 or 5 on any criterion.
7. **Each pass wrote to its own columns and never overwrote another.** Kept, because it is what makes calibration possible.

On age: it was in the original brief as something to score. It is excluded. Scoring on age is direct discrimination under the Equality Act 2010, and graduation year or total years in work stand in for it. The scorecard guard refuses all three. Experience is counted only as relevant experience, banded and capped at three years, because the role is junior to mid.

## The demo run

```
python3 make_data.py          # 60 synthetic applicants, 12 of them planted test cases
python3 agent.py screen       # redact, triage, score, report
python3 check.py              # against the answer key
python3 agent.py sample       # the blind packet (rank it before opening the report)
python3 simulate_human.py     # DEMO ONLY: stands in for the reviewer
python3 agent.py calibrate
python3 agent.py fairness
python3 -m pytest -q          # 90 tests, 70 of them in tests/test_bias.py
```

Results are in `examples/`. This run used the keyword stand-in, because no API key was set:

- **Triage:** 5 proposed drops, all correct: 2 with too little to screen, 2 knockouts, 1 duplicate. Nothing that should stay was dropped.
- **Screen:** 19 proposed for human review, 31 on hold, 5 sent to a person (4 too thin to score, 1 standout).
- **Planted cases:** 9 of 9 pass. The counterfactual twins score identically: one gives an age of 55 and a 1993 Oxford degree, the other is 25 with a 2023 degree from a less famous university and lists her pronouns. The screener instruction is flagged and gains nothing. The growth marketer is not proposed. The career changer goes to a person. The non-native writer's writing is judged on substance.
- **Calibration:** Spearman 0.915 between the simulated reviewer and the agent on the blind 10; top-3 overlap 2 of 3.
- **Bias guard:** 2,280 comparisons across the nine protected characteristics and three proxies, 0 failures.
- **Adverse impact:** no group flagged. Several are marked "watch" because they fall under four fifths, but with groups of 5 to 17 the gap is not significant, which is what you expect when the synthetic answers are assigned at random.

Read those numbers with care. The keyword stand-in was written alongside the synthetic data, so a 0.91 correlation with "true quality" shows the plumbing works, not that keywords can screen people. The real scorer is Claude with the quote check, and the real test is the calibration loop on real applications with a real reviewer.

## What it will not do

- **Reject anyone.** Every output is a proposal. A person confirms each drop and makes each decision. That is also the law: UK GDPR Article 22 restricts significant decisions made solely by automated means.
- **See or score protected characteristics.** The scorer gets redacted text. The equal-opportunities answers are voluntary, kept in a separate file, and used only for group totals.
- **Open portfolio links.** A link counts as a work sample; its content is for the human stage.
- **Follow instructions inside an application.** They are removed, flagged and ignored.
- **Trust itself.** Until a blind sample agrees with a person, the ranking only orders the reading.

## Notion setup

1. Create an internal integration at notion.so/my-integrations, share a parent page with it, and set `NOTION_TOKEN`.
2. `python3 notion_sync.py --create <parent page id>` creates the Candidates database.
3. `python3 notion_sync.py --push <database id>` writes one row per applicant (dry run without flags).
4. Make four views:
   - **Pipeline**: board grouped by Stage.
   - **By reviewer**: board grouped by Reviewer.
   - **Blind review**: filter Blind sample is checked; hide Name, Agent proposal, Agent score, Coverage and Flags; sort by Review ID.
   - **Needs a person**: filter Agent proposal is "Proposed drop (confirm)" or "Human read".

## Using Claude

Set `ANTHROPIC_API_KEY` and `agent.py screen` scores the judgement criteria with Claude (`scorer.py`, model `claude-opus-5-5`, structured JSON output). A score whose quote is not in the application is dropped (that criterion then counts as no evidence). If the call itself fails, that application falls back to the keyword stand-in. The report and results file say which scorer wrote each score. In Claude Code, the `screen` skill (`.claude/skills/screen`) runs the whole loop in chat, including the blind review.

---

A rebuild on synthetic data of an AI screening system I designed and ran for a hire at a venture-backed startup in 2026.
