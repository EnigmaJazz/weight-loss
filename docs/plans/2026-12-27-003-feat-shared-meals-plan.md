---
date: 2026-12-27
topic: shared-meals
status: approved by the owner on 2026-12-27
---

# Shared meals: plan

## Outcome

Two friends who ate together enter the meal one time. One of them sends a copy, and the other one adds it to their own diary or refuses it.

Threat model: in scope are a user who gets a meal that was not sent to them, a sender who learns what the friend did, a notification that shows food on a locked phone, and too many messages. Out of scope are an attacker who controls the server, and a friend who takes a screenshot.

## Specs

- S1 The user sends each meal by hand, to one friend. The box "We ate this together" is off each time. No other meal, date or total is visible to a friend.
- S2 The user can send a meal of today or yesterday, from the meal step or from its entry in Journey, and only their own meal.
- S3 The friend gets the name (60 characters at most), the calories of one portion, the date and the time. It is a copy, so a later change of the entry does not reach the friend. If the sender deletes the entry, a copy that waits goes too.
- S4 Nothing enters the diary of the friend before they save it. They can change the portions and all other fields first.
- S5 The sender never learns if the friend added or refused the meal, or that the friend paused.
- S6 The notification says "<name> shared a meal. Open the app to see it.", and never names the meal or its calories. The notification choice for cheers turns it off too.
- S7 A copy without an answer stays on the day of the send and the 2 days after it. A pause or the end of the friendship takes away the copies between the two immediately.
- S8 The same meal goes to a friend one time, and at most 6 meals a day go to one friend.

## Decisions

- The meal name is the only text that one user writes and another user reads. The app shows it as text, never as HTML.
- If the friend paused, the send looks normal to the sender, and the friend does not get the meal.
