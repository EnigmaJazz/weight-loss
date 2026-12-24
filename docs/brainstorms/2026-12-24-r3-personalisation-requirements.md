---
date: 2026-12-24
topic: r3-personalisation
status: D1–D7 approved
---

# R3 Personalisation — Requirements

## Summary

R3 makes the daily quests react to the user with fixed rules and no AI (`docs/strategy.md`, RELEASE 3). Slice 1, quest scoring, needed no product decision and is built. The other parts change quest values, streaks or navigation, so they wait for the owner decisions below.

## Slice 1 — quest scoring (built)

Each rotating quest gets a weight: relevance × preference × difficulty fit × novelty. The app then draws the day's rotating quests by weight. The values are in `constants.py` (`RECOMMEND_*`, `GOAL_QUESTS`, `DOMAIN_QUESTS`).

| Factor | Rule | Effect |
|---|---|---|
| Relevance | A goal matches the quest; a health domain matches the quest | +0.5 for each |
| Preference | 3 skips or replacements in one quest category in 28 days | × 0.5 |
| Difficulty fit | The exercise quest missed 3 times in a row at its easiest level, or done less than 40% over the last 7 attempts at the level due next | × 0.5 |
| Novelty | The quest was assigned yesterday | × 0.7 |

- A weight never reaches zero, so every quest stays possible.
- With no goals and no history, the rotation is the same as before.
- The `general_health` goal matches no quest, so it is neutral.
- Day of week has an effect only through the weigh-in day.

The rotation has four quests and only one is above "small". Scoring alone therefore gives a modest difference between users. The quest levels in slice 2 add the larger difference.

## Slice 2 — quest levels (built)

The owner approved D1, D2 and D3 on 2026-12-24. The exercise quest has three levels: easy (5 minutes, 20 XP), normal (10 minutes, 40 XP) and challenge (20 minutes, 60 XP).

- Three misses in a row at one level move the quest one level easier. Five completions in a row move it one level harder.
- The user can change the level while the quest is open. The next exercise quest starts from that level.
- The difficulty factor lowers the weight only at the level the user would get next. A step to an easier level therefore does not also make the quest rare.

## Slice 3 — planned rest days (built)

The owner approved D5 on 2026-12-24. A user can mark today or a day in the next 90 days as a rest day, at most 2 in any 7 days.

- **Momentum:** the window skips a rest day and reaches one day further back. A rest day with a Good Day or Great Day result still counts as successful.
- **Meal streak:** a rest day without a meal does not end the streak and does not add to it. The meal-streak collectibles follow the same rule.
- **Weight and exercise streaks:** no change, because they count weeks.
- **Quests:** they stay available. A quest left open on a rest day is not a miss for the quest levels.
- **XP:** a rest day gives none.
- Past rest days cannot be added or removed.

## Slice 4 — recovery quest (built)

The owner approved D4, D6 and D7 on 2026-12-24. D4 keeps one replacement a day. D7 moves the Coach screen to R6. After 3 missed days in a row the day's quests include "Welcome back: log anything": any log completes it, for 20 XP.

- **Missed day:** a day with no log and no completed quest. A planned rest day is not a missed day.
- **New users:** a user who was never active does not get it.
- **Slot:** it takes one of the three daily quests. "Keep the streak alive" stays out on that day, because the same log completes it.
- **Domain:** `recovery`, which also counts as a domain for the Explorer achievement.

## Decisions

| # | Question | Recommendation | Why |
|---|---|---|---|
| D1 | Which easy and challenge versions exist, and what XP do they give? | Start with exercise only: 5 minutes for 20 XP, 10 minutes for 40 XP, 20 minutes for 60 XP | It is the only quest with a natural amount. XP values change progression |
| D2 | Does the app choose the level, or does the user? | The app chooses; the user can change it on the quest row | It follows the adaptation rules and keeps user control |
| D3 | When does the app offer the harder version? | After 5 completions in a row | The strategy says "repeated effortless success" but gives no number |
| D4 | How many rerolls each day? | Keep the current one replacement | More rerolls make it easy to avoid a category, and the score already reacts to rejection |
| D5 | How does planned rest work? | The user marks today or a future day as rest, at most 2 days in 7. A rest day keeps the streak and momentum, and gives no XP | Strategy 2.4 says rest is an expected state |
| D6 | When does a recovery quest appear, and what is it? | After 3 days with no log: one small quest that any log completes, for 20 XP | It gives an easy way back without a penalty message |
| D7 | Does R3 include a Coach screen? | No. Move it to R6 with the AI coach | R3 rules can show their result on the existing quest rows |

## Exit condition

Two users with different goals and history receive meaningfully different quest programmes. `tests/test_recommend.py` checks this for the score. The same file checks the quest levels.
