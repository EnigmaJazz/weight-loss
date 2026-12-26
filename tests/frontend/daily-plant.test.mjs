/* State of today's plant on the Today screen — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { plantState } = format;
const day = (...statuses) => plantState(statuses.map((status) => ({ status })));

test("a new day has closed buds", () => {
  assert.deepEqual(day("open", "open", "open"), { inBloom: false, say: "3 buds today. Which one first?", pose: "wave" });
});

test("a light or quiet day has its own first line only", () => {
  const quests = (...statuses) => statuses.map((status) => ({ status }));
  assert.equal(plantState(quests("open", "open", "open"), "Today is light.").say, "Today is light.");
  assert.equal(plantState(quests("done", "open", "open"), "Today is light.").say, "1 of 3 in bloom. Pick any bud!");
});

test("the state depends on how many quests are done, not on which", () => {
  const first = day("done", "open", "open");
  assert.deepEqual(first, { inBloom: false, say: "1 of 3 in bloom. Pick any bud!", pose: "thumb" });
  assert.deepEqual(day("open", "done", "open"), first);
  assert.deepEqual(day("open", "open", "done"), first);
});

test("the last open bud has its own line", () => {
  assert.equal(day("done", "open", "done").say, "One more bud to go!");
  assert.equal(day("skipped", "open", "open").say, "2 buds left. Pick any one!");
});

test("the plant is in bloom only when every quest is done", () => {
  assert.deepEqual(day("done", "done", "done"), { inBloom: true, say: "Full bloom! It grows on your island now.", pose: "cheer" });
  assert.deepEqual(day("done", "skipped", "done"), { inBloom: false, say: "That is all for today. See you tomorrow!", pose: "wave" });
  assert.equal(day().inBloom, false);
});
