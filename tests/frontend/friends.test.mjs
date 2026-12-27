/* Friends: the words and the drawing — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { friendLines, sharedPlantText, sharedPlantArt } = format;
const progress = { level: 3, title: "Sprout", quests_done: 1, plants: 4, activity: null };

test("a friend shows good news only, in the singular and the plural", () => {
  assert.deepEqual(friendLines(progress), ["Level 3, Sprout", "1 quest finished today", "4 plants from Great Days"]);
  assert.deepEqual(friendLines({ ...progress, quests_done: 0, plants: 0, activity: { active_days: 0, minutes: 0 } }), ["Level 3, Sprout"]);
  assert.equal(friendLines({ ...progress, activity: { active_days: 2, minutes: 45 } }).at(-1), "Exercise this week: 2 days, 45 minutes");
});

test("a paused friend shows no reason", () => {
  assert.deepEqual(friendLines(null), ["Nothing to show at the moment."]);
});

test("each stage of the shared plant has its own words and drawing", () => {
  const stages = [0, 1, 2, 3, 4];
  assert.equal(new Set(stages.map((stage) => sharedPlantText({ stage, grown: 0 }))).size, 5);
  assert.equal(new Set(stages.map(sharedPlantArt)).size, 5);
  assert.match(sharedPlantText({ stage: 1, grown: 1 }), /sprout\. You grew 1 plant together\.$/);
  assert.doesNotMatch(sharedPlantText({ stage: 1, grown: 0 }), /grew/);
});
