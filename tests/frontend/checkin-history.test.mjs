/* Check-in history tests — node:test (stdlib), against the real format.js. */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { recentCheckins, moodLabel } = format;

const mood = (id, date, created_at, value = 4, note = null) =>
  ({ id, date, time: null, mood: value, note, created_at });
const habit = (id, date, created_at, habit_type = "water") =>
  ({ id, date, time: null, habit_type, created_at });

test("recentCheckins merges moods and habits, newest day then newest entry first", () => {
  const rows = recentCheckins(
    [mood(1, "2026-08-10", "2026-08-10T09:00:00"), mood(2, "2026-08-12", "2026-08-12T08:00:00")],
    [habit(1, "2026-08-12", "2026-08-12T19:00:00"), habit(2, "2026-08-11", "2026-08-12T20:00:00")],
    10
  );
  assert.deepEqual(rows.map((r) => [r.kind, r.date]), [
    ["habit", "2026-08-12"],
    ["mood", "2026-08-12"],
    ["habit", "2026-08-11"],
    ["mood", "2026-08-10"],
  ]);
});

test("recentCheckins carries the label and note, and caps the list", () => {
  const rows = recentCheckins(
    [mood(1, "2026-08-12", "2026-08-12T08:00:00", 2, "slept badly")],
    [habit(1, "2026-08-11", "2026-08-11T08:00:00", "fruit_veg")],
    10
  );
  assert.deepEqual(rows, [
    { kind: "mood", date: "2026-08-12", label: "Mood 2: a bit low", note: "slept badly" },
    { kind: "habit", date: "2026-08-11", label: "Fruit & veg", note: "" },
  ]);
  const many = Array.from({ length: 12 }, (_, i) =>
    mood(i, "2026-08-12", `2026-08-12T08:00:${String(i).padStart(2, "0")}`));
  assert.equal(recentCheckins(many, [], 10).length, 10);
  assert.deepEqual(recentCheckins([], [], 10), []);
});

test("moodLabel covers 1 to 5 and rejects anything else", () => {
  assert.equal(moodLabel(1), "Mood 1: not great");
  assert.equal(moodLabel(5), "Mood 5: great");
  assert.throws(() => moodLabel(6), /Unknown mood/);
});
