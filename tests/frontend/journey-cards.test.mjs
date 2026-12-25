/* Figures and small graphs of the Journey cards — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { dailyTotals, minutesThisWeek, miniBars, miniLine, weightChange } = format;

test("daily totals add up a day, keep empty days at 0 and drop old days", () => {
  const entries = [
    { date: "2026-03-01", n: 5 },
    { date: "2026-02-28", n: 2 },
    { date: "2026-03-01", n: 1 },
    { date: "2026-02-01", n: 9 },
  ];
  assert.deepEqual(dailyTotals(entries, "n", "2026-03-02", 4), [0, 2, 6, 0]);
});

test("the week starts on Monday", () => {
  const entries = [
    { date: "2026-12-20", duration_min: 50 }, // Sunday of the week before
    { date: "2026-12-21", duration_min: 20 },
    { date: "2026-12-25", duration_min: 10 },
  ];
  assert.equal(minutesThisWeek(entries, "2026-12-25"), 30);
  assert.equal(minutesThisWeek(entries, "2026-12-28"), 0);
});

test("bars scale to the largest value and never disappear", () => {
  const heights = [...miniBars([0, 5, 10]).matchAll(/ height="(\d+)"/g)].map((m) => Number(m[1]));
  assert.deepEqual(heights, [2, 22, 44]);
  assert.ok(!miniBars([0, 0]).includes("NaN"));
});

test("the line copes with no, one and equal values", () => {
  assert.equal(miniLine([]), "");
  assert.equal(miniLine([80]), '<polyline points="3.0,22.0 137.0,22.0"/>');
  assert.equal(miniLine([80, 79]), '<polyline points="3.0,4.0 137.0,40.0"/>');
});

test("the weight change names the direction", () => {
  assert.equal(weightChange(2.34), "2.3 kg lost");
  assert.equal(weightChange(-1), "1.0 kg above the start");
  assert.equal(weightChange(0.01), "same as at the start");
  assert.equal(weightChange(null), "");
});
