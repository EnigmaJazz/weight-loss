/* Number helpers of the logging steps — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { stepValue, stoneAndLb } = format;

test("a press adds or removes one step without float noise", () => {
  assert.equal(stepValue("84.6", 0.1), 84.7);
  assert.equal(stepValue("84.6", -0.1), 84.5);
  assert.equal(stepValue("500", 50), 550);
});

test("a press never goes below one step, and an empty field starts at 0", () => {
  assert.equal(stepValue("5", -5), 5);
  assert.equal(stepValue("", 50), 50);
  assert.equal(stepValue("", -0.1), 0.1);
});

test("pounds split into whole stone and the rest", () => {
  assert.deepEqual(stoneAndLb(186.5), { stone: 13, lb: 4.5 });
  assert.deepEqual(stoneAndLb(12), { stone: 0, lb: 12 });
});

test("the rest rounds up to a whole stone, never to 14 pounds", () => {
  assert.deepEqual(stoneAndLb(181.97), { stone: 13, lb: 0 });
});
