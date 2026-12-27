---
date: 2026-12-27
topic: weekly-summary
status: approved by the owner on 2026-12-27
---

# Weekly summary (R5): plan

## Outcome

Once a week the user reads two or three kind sentences about their own week. This closes R5.

Threat model: in scope are a wrong number, a text that blames the user, a summary that another user can see, and a notification that shows health data on a locked phone. Out of scope is an attacker who controls the server.

## Specs

- S1 Journey shows one card with the summary of one week, Monday to Sunday. From Sunday 18:30 it is the week that ends that day. Before that it is the week before.
- S2 Code calculates every number: good days, finished quests, minutes of exercise, rest days, average steps and average sleep. A comparison with the week before appears only when the user did more. An average needs three days, and the steps of an unfinished day do not count. A night under 3 hours does not count, because a watch often records only a part of a night.
- S3 The local model writes sentences with names such as `{quests}` in place of the numbers. Code fills the names in each time the card opens, so a late entry corrects the numbers.
- S4 Code refuses a text with a digit, a number word, an unknown name, a subject that code did not give, or a word that blames or compares. After two refusals, or without a model, the card shows a fixed text.
- S5 The summary never mentions weight, food, calories or mood. After short nights (under 6.5 hours on average) code adds one fixed, kind sentence, and the model is not told.
- S6 A week with one or two days of entries gets a short fixed text and no notification. A week with no entries gets no card.
- S7 One notification on Sunday from 18:30, with no health details. A box in Me, Reminders turns it off.
- S8 On Monday the server writes the text again if it is missing or no longer fits the week.
- S9 Friends never see the summary, and it goes away with the account.

## Check

`tests/test_weekly_summary.py`, and `tests/summary_eval.py` against the real model with invented weeks.
