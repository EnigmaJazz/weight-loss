---
date: 2026-12-27
topic: r10-friends
status: approved by the owner on 2026-12-27 (D1-D6 as recommended; the shared plant is built now)
---

# R10 Friends: plan

## Outcome

Two people who both agree can see a small, positive part of each other's progress and can cheer each other on. Each person chooses what each friend sees, and can stop at any time. A person with no friends in the app sees no change.

Threat model: in scope are a user who sees data that was not shared, a guessed or reused friend code, weight or illness that shows indirectly, pressure or unkind contact, and too many messages. Out of scope are an attacker who controls the server, and a friend who takes a screenshot.

## Indirect leaks to avoid

- Some Island collectibles are earned at weight goal checkpoints. A copy of a friend's full Island would show weight progress. The friend view therefore shows only the plants of Great Days.
- A quiet day means that a person is unwell or has a hard day. The friend view never shows it, and never shows a missed day.
- Quest titles can name weight, food or mood. The friend view shows the number of finished quests, not their names.

## Decisions for the owner

**D1. How do two people connect?** Recommended: a friend code. One person makes a code in the app and gives it to the other person. The code works once and stops after 24 hours. The other person enters it, sees the name and confirms. There is no user search, so nobody can find out who has an account.

**D2. What can a friend see?**

| Group | Content | Recommended |
|---|---|---|
| Growth | Level, today's plant, number of quests finished today, plants of the last seven Great Days | On when you connect |
| Activity | Active days this week, exercise minutes this week | Off until you turn it on for that friend |
| Weight | Weight, BMI, goal, percentage of goal | Never |
| Private | Mood, meals, calories, sleep, habits, notes, quiet days, rest days | Never. One exception from 27/12/2026: a meal that the user sends by hand (`2026-12-27-003-feat-shared-meals-plan.md`) |

**D3. What contact is possible?** Recommended: a cheer from a fixed list, for example "Great work today!". One cheer to each friend each day, with a notification that the receiver can turn off. No free text, because it needs moderation, blocking and storage of private messages.

**D4. Is there competition?** Recommended: no table and no ranking. In place of it, a shared plant grows during the week from the finished quests of both friends. It does not wither, and the app does not show who did more.

**D5. How does it end?** Recommended: "Pause sharing" and "Remove friend" act immediately. The app does not tell the other person. Cheers between the two are deleted with the friendship.

**D6. Who can join?** Recommended: only people to whom the owner gives the invite code. The app has no "Delete my account" button at present. Add one before anybody outside the household joins, because their health data is on the owner's computer.

## Slices

| Slice | Content | Review |
|---|---|---|
| 1 | Friend codes, the friend list, the choices for each friend, the friend view, pause and remove | Codex or Gemini, because it opens data of one user to another |
| 2 | Cheers and their notification | Same review, smaller |
| 3 | Delete my account | Same review; it deletes data |
| 4 | Shared weekly plant (owner decision: build it now, not after two weeks) | Same review, smaller |

## Design notes

- One server function builds the friend view from an explicit list of allowed fields. It checks the friendship and the sharing choice on each request.
- Codes are stored as a hash, and wrong attempts count against the present attempt limit.
- `tests/test_user_isolation.py` gets a test for each new endpoint: a stranger, a paused friend and a removed friend all get the same "not found" answer.
- Friends show on the Island tab. The choices are in Me.

## The garden of two friends (owner, 2026-12-28)

"Open the garden" on the Island page shows the shared plant and the friend's own plants at full size. It draws from the numbers that the friend list already sends, plus `quests_left`, the number of quests until the next stage of the shared plant. The friend's flowers all have one colour and no badge, because the domain of a quest can show weight, food or mood. There are always three buds, so that a light day or a skipped quest does not show.
