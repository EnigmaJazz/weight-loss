---
date: 2026-12-30
topic: packets-and-nutrients
status: slices 1 and 2 released; slice 3 built, waits for release
---

# Packet scan and nutrients: tests and plan

## Outcome

The camera reads the barcode of a packet, and the app fills in the calories for the amount that the user ate. Later, meals also keep protein, fibre and the other nutrients, from packets and from recipe photos.

Threat model: in scope are wrong or hostile values in a list that anyone can edit, a barcode (food data) that leaves the computer or reaches a log, a camera that stays on, and code from another website. Out of scope are a user who logs false data about themselves, and an attacker who controls the server.

## Tests (2026-12-30)

### Packets: Open Food Facts

The free download of 28/12/2026 has 203,890 products of the UK. 159,150 of them (78%) have calories.

| Check | Result |
|---|---|
| Own-brand products of one large supermarket | 7,842, of which 6,763 have calories |
| 472 foods from real shopping, compared by name | 298 have a close name (62% if each purchase counts) |
| Calories do not fit protein, carbohydrate and fat (more than 15%) | 4% |
| Fibre is known | 53% of the UK products |
| Weight of the packet is known | 27% |

Limits: a name is weak evidence. Some close names are a different product, and some products without a close name are in the list. Nobody scanned a real packet yet. The owner must do that with 20 packets.

### Recipes: nutrients

29 recipes from one website, with the printed nutrients hidden. The model read the text of the ingredients, not a photo. The plan was 48 recipes. The test stopped at 29, because other programs used the model. "Good" is within 25%, or within a small fixed amount (for example 2 g of protein, 1 g of fibre).

| Nutrient | Model alone: good | Model + UK food table (CoFID): good | Same guess for each recipe: good |
|---|---|---|---|
| Calories | 26 | 27 | 15 |
| Protein | 29 | 26 | 5 |
| Carbohydrate | 24 | 25 | 7 |
| Sugar | 25 | 23 | 6 |
| Fat | 22 | 22 | 12 |
| Saturated fat | 21 | 23 | 7 |
| Fibre | 19 | 18 | 14 |
| Salt | 22 | 22 | 3 |

The table does not help. It also makes a few very large errors, for example "brandy" matched "Brandy snaps". So the app does not need it. Fibre is the weakest nutrient, and the app must call it a rough estimate. One printed recipe has values that cannot be correct (37 g of fibre in a mug cake), so the real results can be a little better.

### Recipes: nutrients from a photo (2026-12-31)

48 web recipes, drawn as photographed book pages without their nutrients, went through the released photo reader. "One" asks for the foods and the nutrients in one request. "Two" keeps the request of today and adds a second one for the nutrients. "Good" has the same meaning as above. The portions are the printed ones (the middle of a range).

| Nutrient | One: good | Two: good | Same guess for each recipe: good |
|---|---|---|---|
| Calories | 37 | 38 | 24 |
| Protein | 42 | 44 | 10 |
| Carbohydrate | 37 | 36 | 11 |
| Sugar | 33 | 33 | 9 |
| Fat | 32 | 34 | 17 |
| Saturated fat | 30 | 34 | 11 |
| Fibre | 36 | 33 | 24 |
| Salt | 29 | 29 | 10 |

"Two" takes about 7 seconds more for a page, and "one" about 8 seconds more. "Two" does not change the calories of today, so it is the better choice.

The 15 real cookbook photos show 13 different pages. Carbohydrate is printed on 13 photos, and "two" is good on 11 of them. Only two pages print protein and fibre, and all four values are good. That is too few to prove the result for real pages.

**A fault in the released reader.** The model must give one food for each line, in the same order. Sometimes one line holds two foods ("salt and freshly ground black pepper", "50g ghee plus 1kg ghee, for frying"). Then each later food moves down one line, and the last foods of the recipe are lost without a message. This happened on 2 of the 13 real pages and on 2 of the 48 drawn pages. On one more drawn page the lines of 11 ingredients became 5 before this step. The calories were 525 and not 957. The repair (slice 3a) must give each line a number, let a line have more than one food, and refuse an answer that misses a line.

The scripts and the answers are in `~/.local/share/weight-loss/recipe-eval/nutrient-test/`.

**After the repair (2026-12-31).** Each food of all 48 drawn pages and 15 real photos is on its own line. The calories are good on 41 of 48 drawn pages (38 before). 47 pages show nutrients: protein is good on 44 of them, and fibre on 31.

## Design

1. **The list is on this computer.** `scripts/update_packet_list.py` makes a small file from the download. No barcode goes to another service. A new list each few months is sufficient.
2. **The scan.** Android uses the barcode reader of the browser. An iPhone has none, so the app has its own copy of a free reader. It comes from our server, not from another website. The user can also type the number.
3. **Untrusted values.** The server drops values that cannot be true. If the calories do not fit the nutrients, the app asks the user to compare them with the packet.
4. **The amount.** The buttons give one serving, the whole packet or half, if the list knows them. The user can type any amount.
5. **An unknown packet.** The user types the calories and can keep them as a saved meal.
6. **A changed meal (slice 2).** The same food with other calories is a different amount, so the nutrients change with the calories. If the name and the calories change, it is a different meal, and its nutrients are not known. The server does this for an edit, so an edit cannot send its own nutrients.
7. **The day (slice 2).** The card shows the newest day that has protein or fibre. Each line counts its own meals, because many packets have no value for fibre. The card is hidden until a meal has values.
8. **A meal for a friend (slice 2).** The copy has no nutrients.
9. **Nutrients of a recipe photo (slice 3b).** A second request asks for the nutrients of each food that has a weight. The app shows them as a rough estimate for the portions that the user ate, and they go with the meal. If one important food has no usable values, the app shows none, because the total would be too low.
10. **Printed calories (slice 3b).** They still win. The server now also reads the ingredients of these recipes, only for the nutrients, so they take about as long as the others. If that fails, or if the two readings of the number of portions differ, the app shows only the calories.
11. **The nutrients check the calories (slice 3b).** If a food has more than three times the calories of its nutrients, the calories of the nutrients count. This corrected potatoes with 770 kcal in 100 g.

## Slices

| Slice | Content | State |
|---|---|---|
| 1 | Scan a packet: calories, and the nutrients of that amount on the screen. Nothing new is stored | Released 2026-12-30 (PR #130) |
| 2 | Meals and saved meals keep nutrients. Packets fill them. The Meals page shows protein and fibre for the day | Released 2026-12-31 (PR #131) |
| 3a | Repair: the foods of a recipe photo stay with their own lines | Built 2026-12-31 |
| 3b | A recipe photo also estimates nutrients | Built 2026-12-31 |

## Decisions for the owner

The owner approved D1 and D2 on 2026-12-30.

- **D1. What the app shows.** Recommendation: protein and fibre on the Meals page, and the rest only when the user opens a meal. These two are things to eat more of, so they agree with the kind tone of the app.
- **D2. Targets.** Recommendation: no targets, no colours and no warnings. The day says how many meals have nutrients ("from 2 of 3 meals"), because a total with missing meals is too low.

Friends never see nutrients.
