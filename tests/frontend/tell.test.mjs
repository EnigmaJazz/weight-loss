/* "Tell the fox": a checked card becomes one API request — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { tellRequest } = format;
const date = "2026-12-25";

test("each kind goes to its own endpoint with numbers, not strings", () => {
  assert.deepEqual(tellRequest("exercise", { date, exercise_type: "walk", duration_min: "20" }),
    { url: "/api/exercise", body: { date, exercise_type: "walk", duration_min: 20 } });
  assert.deepEqual(tellRequest("meal", { date, calories: "350", description: " cheese sandwich " }),
    { url: "/api/meals", body: { date, calories: 350, description: "cheese sandwich", nutrients: null } });
  assert.deepEqual(tellRequest("mood", { date, mood: "4" }), { url: "/api/mood", body: { date, mood: 4 } });
  assert.deepEqual(tellRequest("habit", { date, habit_type: "water" }),
    { url: "/api/habits", body: { date, habit_type: "water" } });
});

test("an empty meal description is null", () => {
  assert.equal(tellRequest("meal", { date, calories: "1", description: " " }).body.description, null);
});

test("a weight is sent in kg from either unit", () => {
  assert.deepEqual(tellRequest("weight", { date, weight_kg: "78.0" }), { url: "/api/weight", body: { date, weight_kg: 78 } });
  const { body } = tellRequest("weight", { date, stone: "12", lb: "4" });
  assert.equal(body.weight_kg.toFixed(1), "78.0");
});

test("an unknown kind fails loudly", () => {
  assert.throws(() => tellRequest("steps", { date }), /Unknown entry kind/);
});
