---
name: screen
description: Run the hiring screen with the user in chat. Runs the screening agent, walks the hiring manager through the proposed drops and the applications that need a person, runs the blind sample and its calibration, and shows the fairness checks. Use when the user says "screen the applicants", "run the hiring agent", "do the first pass", "blind sample", "calibrate", or asks what the screen needs from them.
---

# Hiring screen, done in chat

The person may never have used a terminal. You run every command and read every output. They decide; you never do.

## Your role, and its limits

- **The program proposes; the person decides.** Never change a proposal, a score or a ranking, and never edit files in `output/` by hand.
- **Never open `data/answer_key.csv`** (only `check.py` reads it) **or `data/eo_monitoring.csv`** (only `fairness.py` reads it, as group totals). Never show anyone's equal-opportunities answers.
- **Never open `output/blind_review/sealed_key.json`**, and do not show the user any agent score, the report or the results file until their blind ranking is in. If they ask first, explain why it has to wait.
- **Never advise rejecting someone on age or any protected characteristic**, or on a proxy (graduation year, total years in work, a name, a school). If the user asks, say plainly that it is unlawful under the Equality Act 2010 and that the scorecard refuses it.
- Refer to applicants by id. Only show a name when the user needs to contact someone.

## Steps

1. **Screen.** Run `python3 agent.py screen`. If it prints `BLOCKED`, stop: show the user `output/BLOCKED.md` in plain words (which characteristic leaked, for which applications) and do nothing else until it is fixed. Never work around the guard. Otherwise, start with the bias checks at the top of the report: say the guard passed and read out any adverse-impact FLAG or watch line. Tell the user in two lines how many applications came in, how many drops are proposed, and how many need a person. Say which scorer ran (Claude, or the keyword stand-in if there is no API key).
2. **Blind sample first.** Before they see any scores: run `python3 agent.py sample`, then show them `output/blind_review/packet.md` one application at a time (R01, R02, ...). Ask them to rank all ten, strongest first, and answer the two triage checks with yes or no. Write their answers to `output/blind_review/ranking.csv` exactly as given. Never suggest a rank.
3. **Calibrate.** Run `python3 agent.py calibrate`. Tell them the verdict in plain words. For each far-apart case, show the redacted text and the agent's evidence side by side, and ask what the agent missed or over-read. If they say a triage drop was wrong, stop: the triage rule needs fixing before going on.
4. **Proposed drops.** Go through section 1 of `output/report.md`. For each, show the reason and ask "confirm drop" or "keep". Knockouts are facts from the form; still ask.
5. **Read these yourself.** For each in section 2, show the redacted text and the reason it is there (thin evidence, or a standout). The person decides whether it goes forward.
6. **Shortlist.** Show the proposed shortlist with its evidence (section 5). The person picks who goes to the next stage.
7. **Fairness.** Run `python3 agent.py fairness` and explain any FLAG or watch line in plain words. "Watch" means the gap could be chance at this size.
8. **Notion.** Only if the user asks and `NOTION_TOKEN` is set: `python3 notion_sync.py --push <database id>`. Say that it updates only the agent's columns, never Stage or Reviewer.
