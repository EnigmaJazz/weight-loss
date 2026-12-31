# Roadmap & Consolidated TODO

Snapshot: 2026-12-27. Governing product plan: `docs/strategy.md` (releases R0–R11, §838–1397).
This file consolidates `docs/backlog.md`, `docs/plans/*`, `docs/brainstorms/*` and repo state into one ordered list. Update it when an item ships.

## Where we are

| Release | Scope | Status |
|---|---|---|
| R0 | Skeleton, accounts, core logging | Shipped |
| R1 | Quests, XP, momentum, mood/habits, onboarding, Journey | Shipped (PRs #43–#51, quick check-in #68) |
| R2 | Achievements, World island, weekly objectives, collectibles, celebration queue | Shipped (r2-completion S1–S6, #64) |
| R2B | Per-user accent colour | Shipped (#67) |
| R2A | Island theme polish (Duolingo-style fox, 16 progressive plants, scenery, quest badges) | Shipped (PRs #69–#76) |
| R3 | Rules-based personalisation (scoring, rerolls, easy/challenge, planned rest, recovery quests) | Shipped (PRs #79–#82) |
| R4 | Health integrations: phone import of steps, sleep and workouts, auto-completed walk quest, personal records | Android connected; iPhone sends steps, but no sleep data yet |
| R5 | Natural-language logging with the local model | Shipped. Off until `WEIGHT_LOSS_AI_URL` is set. Dictation is off until `WEIGHT_LOSS_DICTATION_PROGRAM` is set |
| R6 | Adaptive coach | Shipped (PRs #112, #113, #115, #116). Plan: `docs/plans/2026-12-26-002-feat-r6-coach-plan.md` |
| R10 | Friends | Shipped (PRs #119, #122): codes, sharing choices, cheers, shared plant, delete my account, a shared meal. Plans: `docs/plans/2026-12-27-001-feat-r10-friends-plan.md`, `docs/plans/2026-12-27-003-feat-shared-meals-plan.md` |
| R7 | World expansion | The valley is shipped (PR #126); the visitors are shipped (PR #133), the shop is built and closed, and challenges are scheduled below. Plan: `docs/plans/2026-12-27-005-feat-r7-island-places-plan.md` |
| R8, R9, R11 | Analytics, nutrition expansion, maintenance | Not started; scheduled below |

## Now — close R2A

Done. The art pass shipped in PRs #69–#76. The plant mapping gate, the island smoke pins and this documentation update close the release.

## Next — housekeeping

- [x] `artifacts/` (smoke screenshots) is ignored; `odd/` (task documents) is tracked

## Small follow-ups (deferred from shipped plans)

- [x] Quest-row "Check in" button that moves to the quick check-in card
- [x] Check-in history card on Journey (newest 10 moods and habits)
- [x] Browser theme-color follows the accent
- Per-accent favicon and manifest: dropped (owner decision, 2026-12-26)

## R3 rules-based personalisation (shipped)

Scope per `docs/strategy.md` §1018. Requirements and decisions D1–D7: `docs/brainstorms/2026-12-24-r3-personalisation-requirements.md`.

- [x] Draft R3 requirements
- [x] Decisions D1–D3: quest levels
- [x] Decision D5: planned rest
- [x] Decisions D4, D6 and D7: rerolls, recovery quest, Coach screen
- [x] Quest scoring: relevance × preference × difficulty × novelty (`recommend.py`)
- [x] Quest rerolls: one replacement a day (D4 keeps it)
- [x] Easy / challenge levels for the exercise quest (5, 10 or 20 minutes)
- [x] Planned rest days: at most 2 in any 7 days
- [x] Recovery quest after 3 missed days
- [x] Adaptation rules: 3 misses in a row give an easier level, 5 completions a harder one; rejected quests become less likely
- Coach screen: moved to R6 (D7), and shipped there

## Continuous / unscheduled

- [ ] Asset polish (R2A+): PWA icons, plant artwork, favicon/metadata — does not gate any release
- [x] Mascot personality pass: the fox has arms and a pose for each context (PR #93)

## R4 health integrations (iPhone sleep open)

Requirements and phone setup: `docs/brainstorms/2026-12-25-r4-health-import-requirements.md`.

- [x] Import endpoint with a private key per user
- [x] Steps, sleep and workouts stored once; workouts count for the exercise quest and streak
- [x] Steps and sleep charts on Journey
- [x] "Walk 5,000 steps" quest that completes from phone data
- [x] Android phone and Pixel Watch connected and checked with real data (2026-12-25)
- [x] The server reads the format of the Life Dashboard iPhone app (owner decision: this app, with Sleep Cycle for sleep)
- [x] iPhone connected; steps arrive (2026-12-26)
- [ ] iPhone sleep data arrives and is checked
- [x] Personal records and active days per week on Journey; no sleep or weight record, no XP

## Interface redesign (done)

Approved mock-up: a quest path on the island, one large task per screen, bright look with a dark theme. Each step is one release.

- [x] Step 1, frame: bottom bar, progress bar at the top, "+" sheet, raised cards and buttons
- [x] Step 2, Today: the quest path with the fox replaces the long page; the progress cards moved to Journey
- [x] Step 3, logging: full-screen steps for each kind of entry, with large buttons and amounts
- [x] Step 4, Journey and Me: small cards that open the full view
- [x] Step 5, rewards: full-screen quest and level celebrations
- [x] New name: Thrivefox, with the line "Small steps. Steady growth." The repository, the service and the setting names keep `weight-loss`
- [x] Daily plant: Today shows one plant with a bud for each quest, in no order, in place of the path and the chest. The plants of the last seven Great Days grow on the Island
- [x] Screen shapes: Today fits wide and short screens, such as an open foldable phone. A tap on an Island plant lists the quests of that Great Day
- [x] The fox gardens: one of eight garden tasks for each finished quest, before its bud opens. Between quests it goes from plant to plant on Today and on the Island

Public access without Tailscale is live (`docs/public-access.md`).

## R5 natural-language logging (done)

Plan and decisions: `docs/plans/2026-12-25-001-feat-r5-natural-language-logging-plan.md`.

- [x] Decisions D1–D4: all recommendations approved (2026-12-25)
- [x] Slice 1, server: text to proposed entries with the local model
- [x] Slice 2, screen: "Tell the fox", check the entries, save
- [x] Check on the real model: 27 of 30 sentences right, which meets the target (2026-12-26)
- [x] Calories: saved meals, recipe photos and plate photos (`docs/plans/2026-12-26-001-feat-meal-calories-plan.md`)
- [x] Recipe photos are read two times in the background, and a doubtful amount is a question (`docs/plans/2026-12-27-002-feat-recipe-two-readers-plan.md`)
- [x] Dictation: a Speak button in "Tell the fox"
- [x] Notifications: a large set of messages, and no repeat before all are shown. They fit the day: nothing asks for a thing that is done, and some name an open quest
- [x] The fox reads a book while a photo is read (PR #121)
- [x] Weekly summaries: a card on Journey and one message on Sunday evening (`docs/plans/2026-12-27-004-feat-weekly-summary-plan.md`). The owner brought them forward on 2026-12-27

## Schedule (owner, 2026-12-28)

Rough start dates, not deadlines. Todoist holds one task for each row; change both together.

| Start | Item | Release |
|---|---|---|
| 2027-01-02 | Packet scan and nutrients: the scan and slice 2 (nutrients in meals) are released (`docs/plans/2026-12-30-001-feat-packets-and-nutrients-plan.md`). Slice 3 (a repair of the recipe photo reader, and nutrients from a recipe photo) is built on 2026-12-31 and waits for release | R9 |
| 2027-01-18 | Better pictures: plants, fox poses, app icons | R2A+ |
| 2027-01-25 | Open the shop with `WEIGHT_LOSS_SHOP=1`, when the owner decides. Built on 2026-12-31: `docs/plans/2026-12-31-001-feat-r7-shop-plan.md` | R7 |
| When the owner decides | Release more animals and shop things with `WEIGHT_LOSS_CONTENT_BATCH=2`, and later `3`. Built on 2026-12-31, in the same plan | R7 |
| 2027-02-15 | Patterns in the user's data, if there is enough data | R8 |
| 2027-03-01 | Themed challenges | R7 |
| 2027-03-29 | Two-week experiments, after the patterns | R8 |
| 2027-04-19 | A quest that two friends do together | R10 |
| 2027-05-17 | Maintenance mode, or earlier if a user is near the goal | R11 |

## Future releases (not yet planned)

R7 world expansion · R8 analytics & experiments · R9 nutrition expansion · R11 maintenance & graduation. See `docs/strategy.md` §1068–1397 and the development order at §1399.
