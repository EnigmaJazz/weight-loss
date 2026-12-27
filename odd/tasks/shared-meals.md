# Shared meals

Objective: a user sends a copy of one meal to a friend who ate it too. Branch `feat/shared-meals`.
Tests: `pytest`, `node --test tests/frontend/*.test.mjs`, `tests/smoke-ui.sh`. Specs: `docs/plans/2026-12-27-003-feat-shared-meals-plan.md`.

## Tasks

- [ ] T1 Server, screens and tests: S1-S8. Inline. One independent security review.

## Log

- L1 (27/12/2026, owner) "it would be useful to be able to sent the meal to a friend account if we ate the meal together". The design, the calories of one portion and the send from Journey: "Yes to all".
- L2 (27/12/2026) Codex review of `343525d`: CHANGES. Fixed: deleted entries did not count for the daily limit, a second send showed that the friend had paused, an open shared meal stayed on the screen after a sign-out, the card stayed after a pause, and Journey sent the full amount and not one portion. The plan now states the words of the notification and the days exactly.
- L3 (27/12/2026) Not changed: if the answer to the server is lost after a save, the card can come back after a reload. This is rare, and the user can answer "No thanks".
