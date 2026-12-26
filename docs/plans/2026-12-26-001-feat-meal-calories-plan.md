---
date: 2026-12-26
topic: meal-calories
status: approved 2026-12-26; slices 1, 2 and 3 built
---

# Better meal calories: plan

## Outcome

A regular meal has exact calories and takes a few words, for example "had breakfast". A photo of a recipe or a plate gives a useful estimate. The user checks every number before it is saved.

Threat model: in scope are a meal or photo of one user that reaches another, a photo that leaves the owner's computer or stays on it, text in a photo that gives the model orders, very large or broken files, and too many requests. Out of scope are a user who logs false data about themselves, and an attacker who controls the server.

## Tests on the local model (2026-12-26)

"Table" means that the model lists foods and weights, and code takes the calories per 100 g from the official UK food table (CoFID 2021, 2,849 foods with a calorie value).

| Method | 16 typed meals: average error | Within 25% | 13 photos of weighed plates: average error | Within 25% |
|---|---|---|---|---|
| Model estimates the whole meal (as now) | 12% | 15 of 16 | 21% | 7 of 13 |
| Model lists foods, weights and calories per 100 g | 20% | 10 of 16 | 50% | 4 of 13 |
| Table | 26% | 9 of 16 | 55% | 3 of 13 |

Why the table did not help: the largest error is the weight of the portion, and the table has no portions. It also adds wrong matches, for example a bun with sesame matched "Sesame seeds".

Limits: the typed meals have approximate reference values, partly from memory. The matching was a quick prototype. The plates (Nutrition5k) all have similar calories, so to guess the average every time gives 22%. The photo result is therefore weak evidence.

### More information for a plate photo (2026-12-26)

60 Nutrition5k photos of weighed plates. "Name" is the two heaviest ingredients, for example "scrambled eggs with brussels sprouts".

| Information | Median error | Average error | Within 25% |
|---|---|---|---|
| Photo | 23% | 27% | 32 of 60 |
| Photo + table as reference | 27% | 31% | 28 of 60 |
| Photo + name | 29% | 31% | 26 of 60 |
| Photo + food weight | 19% | 30% | 38 of 60 |
| Photo + food weight, code does the arithmetic | 16% | 26% | 35 of 60 |
| **Photo + name + food weight, code does the arithmetic** | **12%** | **22%** | **41 of 60** |
| The same + table | 30% | 30% | 26 of 60 |

"Code does the arithmetic": the model lists foods, weights and calories per 100 g, then code scales the weights to the weight from the scales. Small differences can be chance. Names of dishes such as "chicken curry" were not tested. On the 16 typed meals, the table as reference gave 16%, and no table gave 12%.

The version in the app (`plate.py`), on the same 60 plates:

| Information | Median error | Average error | Within 25% |
|---|---|---|---|
| Photo + name + food weight | 17% | 25% | 37 of 60 |
| Photo | 20% | 27% | 37 of 60 |

It meets the target (60%) by one plate. The first test gave 41 of 60 with a name and a weight, and 32 of 60 without, so results move by several plates between runs. The advantage of the scales is thus small and not certain on these plates.

### Recipe photos (2026-12-26)

Recipe pages from one website, made into slightly tilted, noisy photos with the printed calories hidden. Real photos of a book can be harder to read.

| Method | Set | Median error | Within 20% |
|---|---|---|---|
| First prompt | A: 13 recipes | 14% | 8 of 13 |
| First prompt + food table | A | 8% (average 29%, first prompt 19%) | 9 of 13 |
| **Final prompt** | A | 11% | 11 of 13 |
| **Final prompt** | **B: 13 new recipes** | **12%** | **11 of 13** |

The first prompt missed the target. The model invented a weight for "rice to serve", and it read "1¼ kg" as 750 g. The final prompt copies each amount first and gives 0 g to a food without an amount. The screen names those foods. The prompt was changed after set A, so set B is the fair test. The table was not used: it had some very large errors. A second run of the final version gave 11 of 13 again for both sets, but one or two recipes in a run can be far too high (up to +167%), so the user must check the number.

## Design

1. **Saved meals.** A name and calories, for each user. The user makes one by hand, or from a meal already logged. The meal screen shows them as buttons, so they also work without the model.
2. **"Had breakfast".** Code, not the model, compares the food words with the saved names. A match gives the saved calories and is not an estimate. "Porridge for breakfast" is not a match for "breakfast".
3. **Recipe photo.** The model reads the title, servings, ingredients and any printed calories. Printed calories per serving win. Otherwise the ingredients are added and divided by the servings. A food without an amount, such as "rice to serve", is not counted, and the screen says so. The user can change the servings and the portions eaten, and save the result as a meal.
4. **Plate photo.** The screen has optional boxes for the meal name and the food weight, and asks for both together. With a weight, the model lists the foods and code scales them to it. Without a weight, the screen says "rough estimate". The food table is not used. The weight does not include the plate, so the screen says to set the scales to zero with the empty plate.
5. **Photos.** The browser makes the photo smaller, which also removes its location data. The server sends it only to the local model and does not store it.

## Slices

| Slice | Content | Done when |
|---|---|---|
| 1 | Design items 1 and 2 | Tests cover matches, near matches and two users; browser test saves a meal and logs it by sentence |
| 2 | Items 3 and 5. Compare the table again here, because a recipe states its weights | At least 8 of 10 recipes are within 20% of their printed calories, with that number hidden from the model |
| 3 | Item 4 | With a name and a weight, at least 60% of 60 weighed plates are within 25%, and the average error is clearly better than a fixed guess (39%). A photo alone does not meet this (53%), so it stays a "rough estimate" |

If a photo slice misses its target, stop and tell the owner before it is released. Slices 2 and 3 accept files, so each gets one security review.
