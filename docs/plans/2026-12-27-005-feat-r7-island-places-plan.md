---
date: 2026-12-27
topic: r7-island-places
status: approved 2026-12-27 (D1-D5)
---

# Island places (R7): plan

## Outcome

Each area of a healthy life builds its own place on the island, so the user sees which habits they feed. Today the island grows only from total XP and awards, and every quest looks the same there.

Threat model: in scope are a design that rewards too much exercise or little food, a place that makes the user feel guilty, and a place that shows private data to a friend. Out of scope is a user who changes their own numbers.

## The places

The picture of the island is full: 16 award plants, seven daily plants, the fox and the trees. The places therefore get their own scene, "The valley", below the island on the same tab.

| Place | Quests that build it | Levels 1 to 4 |
|---|---|---|
| Lookout | movement, exercise, strength | path, steps, bridge, tower |
| Kitchen garden | nutrition | bed, rows, greenhouse, orchard |
| Cabin | sleep, recovery | hammock, hut, cabin, cabin with lit windows |
| Pond | wellbeing | pool, reeds, lilies, jetty |
| Harbour | routine | post, pier, boat, lighthouse |

## Specs

- S1 A place grows from the number of finished quests in its areas: 3, 10, 25 and 50. Earlier quests count, so the valley is not empty on the first day.
- S2 Only finished quests count. Minutes, steps, calories and weight never count, so more exercise in one day does not build faster. The weigh-in quest builds nothing.
- S3 A place never shrinks, and nothing says that a place is behind another one.
- S4 A tap on a place shows its name, the areas that build it, and the number of quests until the next level.
- S5 A new level gets one celebration in the queue that exists now.
- S6 The fox walks to the place of the last finished quest and does something there. With reduced motion it stands there.
- S7 Now and then an animal visits a place with level 2 or more, and stays in a small album. Each animal comes by chance on a day with a finished quest, and it cannot be missed for ever.
- S8 The number of quests comes from the quests table, so no new table is necessary for S1 to S6.

## Slices

1. The rule, the endpoint and the scene with five places: S1-S4, S8.
2. The celebration and the fox: S5, S6.
3. The visitors and the album: S7. This needs one new table.

### How slice 3 works (built 2026-12-31)

- Ten animals, two for each place. A place gets visitors from level 2.
- An animal comes on about one of four days with a finished quest. The user and the day decide, so a new load of the page does not change the answer. More quests on one day do not make a visit more likely, and the weigh-in brings no visitor.
- An animal that is not in the album comes first. If the album has all animals of the open places, they come again.
- The table `valley_visits` holds the day of the first visit of each animal, with at most one new animal on a day.
- The day is checked when the app reads the valley, so no work runs in the background.

## Decisions for the owner

- D1 Five places in a new scene below the island. Recommended: yes.
- D2 Levels at 3, 10, 25 and 50 quests. Recommended: yes. At two quests a week in one area, level 4 takes about six months.
- D3 No coins and no shop for now. The owner wants a currency and a shop with cosmetic items as a later step. Recommended: yes. They add rules and choices, and no health benefit.
- D4 Animal visitors, as the last slice. Recommended: yes, after slices 1 and 2 are in use.
- D5 Friends do not see the valley. Recommended: yes, because it shows which areas a person does not work on.

## Not in this plan

A persistent avatar, themed challenges and longer stories. Decide after two weeks of use of the valley.

## Check

Pure tests of the levels, the user isolation test, frontend tests of the scene, and the browser smoke test. Look at the scene in light and dark, on a narrow phone and on an open foldable phone.
