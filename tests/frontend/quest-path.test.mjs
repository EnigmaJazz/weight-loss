/* Quest path state for the Today screen — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { pathState } = format;
const day = (...statuses) => pathState(statuses.map((status) => ({ status })));

test("a new day starts at the first stop with a locked chest", () => {
  assert.deepEqual(day("open", "open", "open"), { next: 0, chestOpen: false, say: "3 quests today. Where do we start?", pose: "wave" });
});

test("the fox goes to the first open quest, past done and skipped ones", () => {
  assert.equal(day("done", "open", "open").next, 1);
  assert.equal(day("skipped", "done", "open").next, 2);
  assert.equal(day("done", "open", "open").say, "2 to go. You are doing well!");
});

test("the chest opens only when every quest is done", () => {
  assert.deepEqual(day("done", "done", "done"), { next: null, chestOpen: true, say: "Great Day! Every quest is done.", pose: "cheer" });
  const skipped = day("done", "skipped", "done");
  assert.equal(skipped.chestOpen, false);
  assert.equal(skipped.next, null);
  assert.equal(skipped.say, "That is all for today. See you tomorrow!");
});

test("a day without quests has no next stop and a locked chest", () => {
  assert.equal(day().chestOpen, false);
  assert.equal(day().next, null);
});

test("the fox points at the next quest between the first and the last one", () => {
  assert.equal(day("done", "open", "open").pose, "point");
  assert.equal(day("skipped", "done", "open").pose, "point");
  assert.equal(day("done", "skipped", "done").pose, "wave");
});
