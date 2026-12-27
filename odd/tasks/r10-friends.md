# R10 Friends

Objective: friends see a small part of each other's progress with consent. Branch `feat/friends`, one pull request with one commit for each part.
Tests: `pytest`, `node --test tests/frontend/*.test.mjs`, `tests/smoke-ui.sh`. Design and decisions D1-D6: `docs/plans/2026-12-27-001-feat-r10-friends-plan.md`.

## Specs

- S1 A friend code works once, stops after 24 hours, and is stored as a hash. The other person sees the name before they confirm. No user search. Wrong attempts are limited.
- S2 A friend sees level, the number of finished quests today and the number of plants of the last seven Great Days. Active days and exercise minutes of this week only when the owner of the data turned them on for that friend.
- S3 A friend never sees weight, BMI, goal progress, mood, meals, calories, sleep, habits, notes, quiet days, rest days, quest titles, quest domains or dates.
- S4 One cheer from a fixed list to each friend each day. The receiver can turn off the notification. No free text.
- S5 No ranking. A shared plant grows each week from the finished quests of both. It shows a stage, not who did more, and it never withers. Quests from days before the friendship do not count.
- S6 Pause and remove act immediately and tell the other person nothing. Remove deletes the cheers.
- S7 "Delete my account" needs the password and deletes every row of that user.
- S8 A person with no friends sees no change except a Friends row in Me.
- S9 A stranger and a removed friend get the same 404 from every friend endpoint.

## Tasks

- [x] T1 Server for friends, cheers and the shared plant: S1-S6, S9. Inline.
- [x] T2 Delete my account: S7. Inline.
- [x] T3 Screens: S1-S8. Inline.
- [x] T4 Independent review and one recheck.

## Log

- L1 (27/12/2026, owner) "Yes to all however we should build shared plant now"
- Risk: items 1 (delete stored data) and 2 (permissions).
- L2 (27/12/2026) "Active days" of a friend are the days with exercise, not the days with any log. A count of all log days could show mood or food use.
- L3 (27/12/2026) The friend card does not show a zero, and a paused friend shows as a name only.
- L4 (27/12/2026) Account deletion reads the tables from the schema, so a new table with a `user_id` is included. Backup copies stay for up to 14 days, and the page says so.
- L5 (27/12/2026) Codex review of `2e77aa8`: CHANGES. Fixed: the plant counted quests from before the friendship; two code checks at the same time could show the wrong name; the pause text said too much; the test of a removed friend was not complete.
- L6 (27/12/2026) Not changed, with reasons. Races of milliseconds between a pause, mute, removal or deletion and a request in progress: not realistic for this app; the worst result is one more view, one more notification, or one orphan row that no account can read. A second cheer after remove and reconnect: the receiver must first give or enter a new code (see L7). Today's plant (D2) shows as the number of quests finished today.
- L7 (27/12/2026) Codex recheck of `7211066`: CHANGES. Fixed with a test: a removed friend could connect again with an old unused code of the person who removed them; remove now stops that code. Not changed: quests of the connection day count, because the friend sees the number of quests of that day in any case. The review budget is used, so this last fix has tests but no second look.
