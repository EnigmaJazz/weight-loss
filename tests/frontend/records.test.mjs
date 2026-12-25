/* Personal records tests — node:test (stdlib), against the real format.js. */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { newRecords, recordValue, enqueueCelebrations } = format;
const steps = (value, date) => ({ key: "most_steps", value, date });

test("a record is new only when it beats an earlier one on another date", () => {
  const old = [steps(8000, "2026-12-20")];
  assert.deepEqual(newRecords(old, [steps(9000, "2026-12-25")]), [steps(9000, "2026-12-25")]);
  assert.deepEqual(newRecords(old, [steps(9000, "2026-12-20")]), [], "the same day grows");
  assert.deepEqual(newRecords(old, [steps(7000, "2026-12-19")]), [], "the best was deleted");
  assert.deepEqual(newRecords([], [steps(9000, "2026-12-25")]), [], "first record");
  assert.deepEqual(newRecords(null, undefined), []);
});

test("recordValue gives each record its unit", () => {
  assert.equal(recordValue(steps(12345, "2026-12-25")), "12,345 steps");
  assert.equal(recordValue({ key: "longest_workout", value: 37 }), "37 min");
  assert.equal(recordValue({ key: "best_exercise_week", value: 150 }), "150 min");
  assert.equal(recordValue({ key: "longest_streak", value: 4 }), "4 days");
});

test("the celebration queue accepts a new record", () => {
  assert.equal(enqueueCelebrations([{ type: "new_record" }]).length, 1);
});
