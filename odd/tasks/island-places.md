# Island places (R7, the valley)

Objective: five places below the island that grow from finished quests. Branch `feat/island-places`. Delivery: one pull request, one commit for each slice.
Tests: `pytest`, `node --test tests/frontend/*.test.mjs`, `tests/smoke-ui.sh`. Specs S1-S8: `docs/plans/2026-12-27-005-feat-r7-island-places-plan.md`.

## Tasks

- [x] T1 The rule, the endpoint and the scene: S1-S4, S8. Inline.
- [x] T2 The celebration and the fox: S5, S6. Inline.
- [ ] T3 The visitors and the album: S7. Not started. D4: after T1 and T2 are in use.

## Log

- L1 (27/12/2026, owner) "Yes, to or a currency system and shop with cosmetic items is a plan for a future to make it more engaging and to maintain usage, but not needed at present." This approves D1-D5. The currency and the shop go to the backlog as a later idea.
- L2 (27/12/2026) The Lookout, the Kitchen garden, the Cabin, the Pond and the Harbour were looked at in every level, in light and dark.
- L3 (27/12/2026) The fox uses the walk of `gardener.js`. If the island and the valley are both on the screen, it works in one of them by turns. With reduced motion it stands at the last place.
- L4 (27/12/2026) 1,325 server tests passed. The page was looked at on 360 px and 880 px, and in dark.
- L5 (27/12/2026) The first full browser test failed one new check, because the check read an earlier message. After the correction of the check, the full browser test passed (201 checks).
