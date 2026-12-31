---
date: 2026-12-31
topic: r7-shop
status: approved 2026-12-31 (D1-D5; D6 changed)
---

# Acorns and the fox's shop (R7): plan

## Outcome

Finished quests give acorns, and the user chooses what to buy with them: clothes for the fox and things for the valley. Today every reward comes by itself; here the user makes a choice, which keeps the app interesting after the album and the levels slow down.

Threat model: in scope are a currency that rewards too much exercise or little food, pressure to open the app (loss, countdowns, luck), and a balance that goes wrong when two requests come at the same time. Out of scope is a user who changes their own numbers.

## Specs

- S1 One finished quest gives one acorn. An easy quest and a hard quest give the same, and minutes, steps, calories and weight never count. The weigh-in gives none. A day has at most a few quests, so there is a natural limit.
- S2 Earlier quests count, so a user can buy something on the first day.
- S3 Acorns never expire, and nothing takes them away. There is no real money, no box with an unknown content, no offer that ends, and no message that asks the user to buy.
- S4 The shop shows all things with their prices from the start. A thing that is bought is there for ever.
- S5 The user puts a thing on or takes it off. The fox wears it in all its poses, on Today and on the Island.
- S6 The server checks the balance and stores the purchase in one transaction, so a double tap buys one time.
- S7 The balance is the number of finished quests minus the prices paid. Only the purchases and the things in use need a new table.
- S8 The price paid is stored with the purchase, so a later change of a price does not change a balance.

## The first things

| Group | Things | Price |
|---|---|---|
| Small clothes | scarf, bow tie, flower | 10 |
| Head | sun hat, woolly hat, glasses | 20 |
| Valley | lantern, bench, kite | 30 |
| Large | hot-air balloon above the valley | 60 |

All ten cost 240 acorns. At three quests a day that is about eleven weeks, and at two a day about seventeen. A first thing takes four or five days.

## Slices

1. The acorns, the shop and the purchase, with the three small clothes: S1-S8.
2. The head things. The fox has several poses, so each thing needs a check in each pose.
3. The valley things.

## Decisions for the owner

- D1 One acorn for each finished quest, and not the XP. Recommended: yes. XP pays more for hard quests, and would reward more exercise.
- D2 Earlier quests count. Recommended: yes.
- D3 No luck, no offers that end, and no loss. Recommended: yes. They bring users back through pressure.
- D4 Prices of 10 to 60. Recommended: yes. They are easy to change before the first purchase.
- D5 Friends do not see the fox's clothes for now. Recommended: yes, and ask again after a month of use.
- D6 When to build. The owner decided on 2026-12-31: build all slices now, and open the shop later. The shop is closed until `WEIGHT_LOSS_SHOP=1` is in `.env` and the service starts again. Acorns count from the first quest, so nobody loses any by the wait.

## Later batches

Built on 2026-12-31 at the owner's request, to release later. Each animal and each thing has a batch number. The app shows batch 1 only, until `WEIGHT_LOSS_CONTENT_BATCH` in `.env` is `2` or `3` and the service starts again. The shop also needs `WEIGHT_LOSS_SHOP=1`; the animals do not.

| Batch | Things for the fox | Things for the valley | Animals | Cost |
|---|---|---|---|---|
| 2 | bandana 10, party hat 10, sunglasses 20, wellies 20 | campfire 30, picnic 30, windmill 60 | deer, butterfly, badger, otter, crab | 180 |
| 3 | beret 20, flower crown 30, headphones 30, cape 40 | beehive 30, snowman 30, rainbow 60 | sheep, snail, bat, swan, octopus | 240 |

- Each batch has one animal for each of the five places. New animals come before those already in the album.
- Do not lower the number after a release: things that a user bought and animals that a user saw would go out of sight until it goes up again. Nothing is deleted.

## Not in this plan

The role-play idea, a zoom into parts of the island, sounds, and themed challenges.

## Check

Pure tests of the balance, a test with two purchases at the same time, the user isolation test, frontend tests, and the browser smoke test. Look at each thing on each pose of the fox, in light and dark.
