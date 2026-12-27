# Plan: two readers for recipe photos

Status: approved by the owner on 2026-12-27.

**Outcome.** Thrivefox reads each recipe photo two times. If the two readings of an ingredient differ, you choose the correct one before you save.

**Status of the reason.** The "1¼ kg as 750 g" error was in the first prompt. The released prompt corrected that case, and 11 of 13 test recipes were within 20% of their printed calories. One reading can still make an error without a warning. This plan corrects that, but it does not promise better calorie estimates.

**Threat model.** In scope: a photo that breaks or blocks the reader, text in a photo that gives the model orders, a photo that stays on the computer, and too many requests. Out of scope: an attacker who controls the server.

## How it works
1. The phone sends a larger copy of the photo for recipes only (now 1600 pixels; the start value for the test is 3000).
2. RapidOCR finds the text lines in a separate process, one photo at a time, with a time limit. The temporary folder is always deleted.
3. The local model gives each line a role. It then reads enlarged crops of the title, servings, calories and ingredients.
4. The method is not read again, because Thrivefox does not use it. This saves time.
5. Code compares the readings. The model then gives a weight and calories for each ingredient, and for both versions of a doubtful one.
6. The screen asks "Which is correct?" only if the choice changes the calories. The total changes immediately. Other differences show in the ingredient list.
7. If the servings or printed calories differ, the screen shows both values and asks you to check.

8. If an amount looks like a joined fraction, for example "11/4", the screen asks "Is this 1¼ or 11/4?". It asks also when both readers agree. "1¼" is the first choice.

## You can continue while it reads
1. After you send the photo, the steps close and the fox says "I am reading your recipe. I will tell you when it is ready." You can use the whole app.
2. The server does the work in the background. It continues if the phone locks or the app closes.
3. If the app is open, a small "Your recipe is ready" message opens the result. A row on Today stays until you open or dismiss it.
4. If the app is closed, the phone gets a notification with only those words, not the name of the dish. This needs notifications to be on.
5. If the reading fails, you get a message in the same way, with a "Try again" choice.
6. The meal keeps the date and time at which you sent the photo. Nothing is saved until you check it.
7. Each person can have one recipe in progress. Another person's photo waits in a queue.
8. The server keeps the result in memory for 24 hours, only for that person, and never writes the photo or the result to the database. A server restart loses it, and the app then asks for the photo again.

## Decisions I recommend
- **Copy the code.** Copy the necessary parts into this repository, with tests. Second-brain changes then cannot break the app.
- **Use the installed OCR environment.** A new setting in `.env` points to it. It is 376 MB, so a second copy has no benefit now.
- **Keep the old reader as the fallback.** If the OCR is off or fails, the old reader runs and the screen says "I read this only once. Check the amounts."
- **Do not change plate photos.** The pathway is for printed text only.

## Slices
1. **Reader and measurement, no change in the app.** New `recipe_lines.py` (roles, comparison; no I/O), `recipe_ocr.py` (separate process) and a test program for real photos. Tests first.
2. **Background reading and screen.** Release only if slice 1 passes. Includes the queue, the message and notification, the choices, the fallback, the time limits, the browser test and one Codex security review, because the app opens files that users send.

## Pass mark for slice 1
- On your 15 real page photos: no wrong ingredient amount without a question, and no missing ingredient.
- The calorie error is not worse than the current reader on the same recipes.
- Each joined fraction such as "11/4" gives a question.
- The usual time is 60 seconds or less, and the longest is 90 seconds or less. If a photo takes longer, I stop and tell you.

## Risks
- Your 15 photos were probably larger than the app sends. The photo size is the first thing that I test.
- The reading takes longer: from about 25 seconds to possibly 60. You do not have to wait for it.
- The second brain and the coach share the one model. I release the model between calls, so short requests can go first.

## Your answers (27/12/2026)
- The longer time is accepted, if you can continue in the app and get a message at the end.
- The 15 test photos are in the second-brain inbox (13 there and 2 in `recipe-test`). I read them there, and I do not move, change or copy them into this repository.
- "11/4" is always a question.
