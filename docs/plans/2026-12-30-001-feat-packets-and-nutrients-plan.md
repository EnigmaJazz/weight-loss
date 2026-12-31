---
date: 2026-12-30
topic: packets-and-nutrients
status: slice 1 released; slice 2 built, waits for release; slice 3 needs a test first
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

## Design

1. **The list is on this computer.** `scripts/update_packet_list.py` makes a small file from the download. No barcode goes to another service. A new list each few months is sufficient.
2. **The scan.** Android uses the barcode reader of the browser. An iPhone has none, so the app has its own copy of a free reader. It comes from our server, not from another website. The user can also type the number.
3. **Untrusted values.** The server drops values that cannot be true. If the calories do not fit the nutrients, the app asks the user to compare them with the packet.
4. **The amount.** The buttons give one serving, the whole packet or half, if the list knows them. The user can type any amount.
5. **An unknown packet.** The user types the calories and can keep them as a saved meal.
6. **A changed meal (slice 2).** The same food with other calories is a different amount, so the nutrients change with the calories. If the name and the calories change, it is a different meal, and its nutrients are not known. The server does this for an edit, so an edit cannot send its own nutrients.
7. **The day (slice 2).** The card shows the newest day that has protein or fibre. Each line counts its own meals, because many packets have no value for fibre. The card is hidden until a meal has values.
8. **A meal for a friend (slice 2).** The copy has no nutrients.

## Slices

| Slice | Content | State |
|---|---|---|
| 1 | Scan a packet: calories, and the nutrients of that amount on the screen. Nothing new is stored | Released 2026-12-30 (PR #130) |
| 2 | Meals and saved meals keep nutrients. Packets fill them. The Meals page shows protein and fibre for the day | Built |
| 3 | A recipe photo also estimates nutrients | Waits for slice 2. Test the photo reader again first |

## Decisions for the owner

The owner approved D1 and D2 on 2026-12-30.

- **D1. What the app shows.** Recommendation: protein and fibre on the Meals page, and the rest only when the user opens a meal. These two are things to eat more of, so they agree with the kind tone of the app.
- **D2. Targets.** Recommendation: no targets, no colours and no warnings. The day says how many meals have nutrients ("from 2 of 3 meals"), because a total with missing meals is too low.

Friends never see nutrients.
