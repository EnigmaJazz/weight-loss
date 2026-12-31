import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { shopAction } = createRequire(import.meta.url)("../../static/format.js");
const item = (more) => ({ price: 10, slot: "neck", owned: false, in_use: false, ...more });

test("a price asks one time before the purchase", () => {
  assert.equal(shopAction(item(), 10, false), "Buy for 10");
  assert.equal(shopAction(item(), 10, true), "Yes, buy for 10");
});

test("a thing that costs too much tells how many acorns are missing", () => {
  assert.equal(shopAction(item(), 7, false), "3 more acorns");
  assert.equal(shopAction(item(), 9, false), "1 more acorn");
});

test("a thing that the user has goes on and off", () => {
  assert.equal(shopAction(item({ owned: true }), 0, false), "Put on");
  assert.equal(shopAction(item({ owned: true, in_use: true }), 0, false), "Take off");
  assert.equal(shopAction(item({ owned: true, slot: "valley" }), 0, false), "Put in the valley");
  assert.equal(shopAction(item({ owned: true, in_use: true, slot: "valley" }), 0, false), "Put away");
});
