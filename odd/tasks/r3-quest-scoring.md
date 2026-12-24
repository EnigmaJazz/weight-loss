# R3 slice 1: rules-based quest scoring
Objective: choose the daily rotating quests from the user's goals and history, with no AI and no new quest values.
Branch: feat/r3-quest-scoring (base main) · Delivery: local commits; push, PR and merge are the owner's · Runners: `.venv/bin/python -m pytest -q`, `node --test tests/frontend/*.test.mjs`, `tests/smoke-ui.sh`
Threat model: in scope: wrong or cross-user history in the score, starvation of a quest, a day's quests changing between reads. Out of scope: a user who games their own score.

## Specs
- S1 (strategy §R3): "Implement a simple quest score: **relevance × preference × appropriate difficulty × novelty**". Inputs: "user goals; past completion; day of week; recent activity; preferred quest types; difficulty history."
- S2 (strategy §R3): "Three consecutive failures → lower difficulty." / "Repeated rejection → reduce recommendation probability."
- S3 (strategy §23): "IF movement quests completed < 40% over last 7 attempts THEN reduce movement quest difficulty" / "IF user rejects a quest category 3 times THEN reduce its recommendation weighting".
- S4 (strategy §R3 exit): "Two users with different goals/history would receive meaningfully different quest programmes."
- S5 (assumption): a user with no goals and no history gets exactly the rotation of today; no schema change, no API change, no XP change; every rotating quest stays possible.
- Deferred to the owner (needs product values): easy/challenge quest variants, planned rest, recovery quests, reroll count, Coach screen. See `docs/brainstorms/2026-12-24-r3-personalisation-requirements.md`.

## Tasks
- [x] T1 [S1-S5] inline — pure scoring in `quests.py`, history read in `database.py`, route wiring, tests
- [x] T2 [S1-S4] inline — R3 requirements document with open decisions

## Log
- L1 (2026-12-24): "I need you to continue to work through the outstanding items on the to-do list here. There's a strategy document as well, which shows our overall strategy plan. Follow the current established rules with Claude implementation. I am going to have limited access to communicate, so if there are steps that require user decisions, defer those."
- L2: Design: weighted sampling without replacement. Each key keeps its SHA-256 rank as a uniform number u; the order is by -ln(1-u)/weight. Equal weights give today's order exactly, and a low weight lowers the probability but never removes a quest.
- L3: Requirements draft committed on the branch with decisions D1-D7. Merged with chore/r2a-close and feat/checkin-followups in worktree `integration`: 676 backend and 156 frontend tests passed.
