# Two readers for recipe photos

Objective: each recipe photo is read two times, and each doubtful amount is a question. Branch `feat/recipe-two-readers`.
Tests: `pytest`, `node --test tests/frontend/*.test.mjs`, `tests/smoke-ui.sh`, `tests/recipe_eval.py` (real model). Plan: `docs/plans/2026-12-27-002-feat-recipe-two-readers-plan.md`.

## Specs

- S1 RapidOCR finds the lines, the model gives each line a role, and the model reads enlarged crops of the same lines. Code compares the two readings.
- S2 Each different amount or unit is a question. "Both readers can agree on 11/4 for 1¼. Treat that as a question."
- S3 Pass mark on 15 real photos: no wrong amount without a question, no missing ingredient, usual time 60 s or less, longest 90 s or less, and a calorie error that is not worse than the single reading.
- S4 "we should allow the user to carry on while this happens and then it should let them know when its finished": the server reads in the background, and the app or a notification says when it is ready.
- S5 The photo and the result are never in the database or the log. The result stays in memory for 24 hours, for that user only.
- S6 Without the OCR environment, or if it fails, the single reading runs and the screen says so. Plate photos do not change.

## Tasks

- [x] T1 Reader and measurement, no change in the app: S1-S3. Inline.
- [x] T2 Background reading, the message and the screen: S2, S4-S6. Inline. One Codex security review.

## Log

- L1 (27/12/2026, owner) "Yes the delay is allowed but we should allow the user to carry on while this happens and then it should let them know when its finished. I think the photos are in the second-brain inbox. Note from the other repo Both readers can agree on 11/4 for 1¼. Treat that as a question"
- L2 (27/12/2026) The key for the measurement comes from the second-brain session, which made it by eye. It is not in the repository, because the pages are from books.
- L3 (27/12/2026) T1 measured on 15 photos of 13 recipes, at 3000 pixels, two times: 222 of 222 ingredients, no silent fault, servings and printed calories all correct. Time: median 21 and 30 s, longest 39 s. Calories against the printed number: median error 6% and 9%, within 20% for 9 and 8 of 13. The single reading on the same photos: 24%, 6 of 13. At 2000 pixels one ingredient was divided in two without a question, so the app sends 3000 pixels.
- L4 (27/12/2026) Limits of L3: the requests were made with these same photos, so other books can give worse results. The calories change between runs.
- L5 (27/12/2026) Differences from the plan: printed calories that both readings agree on need no ingredients, so they are not read. A list with one property for each line stopped a fault where the model skipped a line. A crop that the model reads only in part is divided and read again.
- L6 (27/12/2026) T2: `POST /api/recipe/read` answers 202 and the page asks each 4 s while it is on the screen. If nobody collects the result in 10 s, the phone gets a notification that does not name the dish.
- L7 (27/12/2026) A question has no answer chosen, and the browser stops the save until there is one. Where the second reading saw nothing, there is no choice, so a note names the ingredient.
- L9 (27/12/2026) Codex review of `eee993d`: CHANGES. Fixed: a late answer after a sign-out, the limits before the upload, the end of the 24 hours without a request, a weight that does not agree with the text, a joined fraction in only one reading, and a notification that a closed app could lose. Not changed: the title and the unused servings are read one time, because they do not change the calories (L5); equal calories are no question, as the plan says; 90 s is the pass mark of the test and not a limit, because the user does not wait.
- L10 (27/12/2026) Codex recheck of `3f68973`: CHANGES. Fixed with tests: a fraction with zero, "2 x 250g", a joined fraction in a line with another difference, and a second device that stopped the notification. The review budget is used, so nobody reviewed these last fixes.
- L11 (27/12/2026) Final measurement on the 15 photos at `3f68973`: 222 of 222 ingredients, no wrong amount without a question, median 25 s, longest 45 s, median calorie error 9%, within 20% for 9 of 13. The number of questions was 0 to 5 for each recipe.
- L8 (27/12/2026) Three real photos through a scratch server: 14, 6 and 9 s. No temporary folder stayed after the server stopped.
