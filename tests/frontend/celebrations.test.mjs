/* Frontend celebration-queue tests — node:test (stdlib), imports the REAL
 * static/format.js. Pins S6 pure layer (R14-R18): suppression on first
 * render/unchanged/failed reads, current order, R18 priority + purity. */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { questStatusChanged, questReward, rewardScreen, islandPlants, weeklyMetDiff, collectibleKeysetDiff, enqueueCelebrations } = format;
const qs = (prev, cur) => questStatusChanged(prev, cur);

test("questStatusChanged suppresses first render, unknown ids, non-done, failed reads", () => {
  assert.deepEqual(qs(null, [{ id: 1, status: "done" }]), []);
  assert.deepEqual(qs([{ id: 1, status: "open" }], null), []);
  assert.deepEqual(qs([{ id: 1, status: "open" }], undefined), []);
  assert.deepEqual(qs([{ id: 1, status: "open" }], [{ id: 1, status: "open" }, { id: 99, status: "done" }]), []);
  assert.deepEqual(qs([{ id: 1, status: "done" }], [{ id: 1, status: "done" }]), []);
  assert.deepEqual(qs([{ id: 1, status: "open" }], [{ id: 1, status: "skipped" }]), []);
});

test("questStatusChanged emits open/skipped->done once, in current order", () => {
  assert.deepEqual(qs([{ id: 1, status: "open" }, { id: 2, status: "open" }, { id: 3, status: "open" }], [{ id: 1, status: "done" }, { id: 2, status: "done" }, { id: 3, status: "open" }]), [{ questId: 1 }, { questId: 2 }]);
  assert.deepEqual(qs([{ id: 7, status: "skipped" }], [{ id: 7, status: "done" }]), [{ questId: 7 }]);
});

test("weeklyMetDiff emits newly met goals only, in current order", () => {
  assert.deepEqual(weeklyMetDiff(null, ["quests"]), []);
  assert.deepEqual(weeklyMetDiff(["quests"], ["quests", "good_days"]), [{ goal: "good_days" }]);
  assert.deepEqual(weeklyMetDiff(["quests"], ["quests"]), []);
  assert.deepEqual(weeklyMetDiff(["quests", "good_days"], ["quests"]), []);
  assert.deepEqual(weeklyMetDiff(["good_days"], ["good_days", "quests"]), [{ goal: "quests" }]);
});

test("collectibleKeysetDiff emits newly earned keys only, in current order", () => {
  assert.deepEqual(collectibleKeysetDiff(null, ["getting_started"]), []);
  assert.deepEqual(collectibleKeysetDiff(["getting_started"], ["getting_started", "consistency"]), ["consistency"]);
  assert.deepEqual(collectibleKeysetDiff(["consistency"], ["consistency"]), []);
  assert.deepEqual(collectibleKeysetDiff(["getting_started", "consistency"], ["getting_started"]), []);
  assert.deepEqual(collectibleKeysetDiff(["consistency"], ["consistency", "getting_started", "explorer"]), ["getting_started", "explorer"]);
});

test("enqueueCelebrations orders quest > level > collectible > achievement > weekly", () => {
  assert.deepEqual(enqueueCelebrations([
    { type: "quest_done", questId: 1 }, { type: "weekly_met", goal: "quests" }, { type: "achievement", key: "moving_forward", title: "Moving Forward" }, { type: "level_up", from: 1, to: 2, title: "Sprout" }, { type: "collectible_first_earn", keys: ["consistency"] },
  ]).map((ev) => ev.type), ["quest_done", "level_up", "collectible_first_earn", "achievement", "weekly_met"]);
});

test("a collectible that is also an achievement gets one celebration", () => {
  const events = [{ type: "achievement", key: "explorer" }, { type: "achievement", key: "comeback" }, { type: "collectible_first_earn", keys: ["explorer", "meal_7"] }];
  assert.deepEqual(enqueueCelebrations(events).map((ev) => ev.key ?? ev.keys), [["explorer", "meal_7"], "comeback"]);
});

test("the island shows the plants of its stage and every earned plant", () => {
  const stages = [["a"], ["a", "b"], ["a", "b", "c", "d"]];
  assert.deepEqual(islandPlants(stages, 1, new Set()), ["a"]);
  assert.deepEqual(islandPlants(stages, 1, new Set(["d"])), ["a", "d"]);
  assert.deepEqual(islandPlants(stages, 2, new Set(["a", "c"])), ["a", "b", "c"]);
});

test("enqueueCelebrations stays stable within a tier, suppresses unknown/null, pure", () => {
  const input = [{ type: "collectible_first_earn", keys: ["a"] }, { type: "weekly_met", goal: "quests" }, { type: "quest_done", questId: 2 }, { type: "mystery", payload: 1 }, { type: "quest_done", questId: 1 }, { type: null }];
  const ordered = enqueueCelebrations(input);
  assert.deepEqual(ordered.map((ev) => ev.type), ["quest_done", "quest_done", "collectible_first_earn", "weekly_met"]);
  assert.deepEqual(ordered.slice(0, 2).map((ev) => ev.questId), [2, 1]);
  assert.deepEqual(input.map((ev) => ev.type), ["collectible_first_earn", "weekly_met", "quest_done", "mystery", "quest_done", null]);
});

test("celebration events are plain serializable data (R17 static outcomes)", () => {
  for (const ev of enqueueCelebrations([
    { type: "level_up", from: 1, to: 2, title: "Sprout" }, { type: "achievement", key: "moving_forward", title: "Moving Forward" }, { type: "weekly_met", goal: "quests" }, { type: "collectible_first_earn", keys: ["consistency"], titles: ["Consistency"] }, { type: "quest_done", questId: 1 },
  ])) {
    assert.deepEqual(ev, JSON.parse(JSON.stringify(ev)));
    assert.equal(Object.prototype.hasOwnProperty.call(ev, "animation"), false);
  }
});

const quest = (id, status, title = `Quest ${id}`) => ({ id, status, title, xp_value: id * 10 });

test("questReward joins the quests of one refresh into one reward", () => {
  const before = [quest(1, "open"), quest(2, "open"), quest(3, "open")];
  assert.equal(questReward(null, before), null);
  assert.equal(questReward(before, before), null);
  assert.deepEqual(questReward(before, [quest(1, "done"), quest(2, "done"), quest(3, "open")]),
    { type: "quest_done", titles: ["Quest 1", "Quest 2"], xp: 30, done: 2, total: 3, greatDay: false });
});

test("the last quest of the day gives a Great Day, but not after a skip", () => {
  const before = [quest(1, "done"), quest(2, "done"), quest(3, "open")];
  assert.equal(questReward(before, [quest(1, "done"), quest(2, "done"), quest(3, "done")]).greatDay, true);
  assert.equal(questReward(before, [quest(1, "done"), quest(2, "done"), quest(3, "done")]).xp, 60);
  assert.equal(questReward(before, [quest(1, "done"), quest(2, "skipped"), quest(3, "done")]).greatDay, false);
});

test("rewardScreen shows a new collectible with its plant", () => {
  const ev = { type: "collectible_first_earn", keys: ["meal_7"], titles: ["7-Day Meal Streak"] };
  assert.deepEqual(rewardScreen(ev, 4),
    { tone: "gold", pose: "cheer", title: "New collectible!", text: "7-Day Meal Streak. It grows on your island now.", stats: [], plants: ["meal_7"] });
  assert.equal(rewardScreen({ ...ev, keys: ["a", "b"], titles: ["A", "B"] }, 4).title, "2 new collectibles!");
});

test("rewardScreen names the quest, the Great Day and the new level", () => {
  const one = { type: "quest_done", titles: ["Check in"], xp: 10, done: 1, total: 3, greatDay: false };
  assert.deepEqual(rewardScreen(one, 4),
    { tone: "accent", pose: "thumb", title: "Quest complete!", text: "Check in", stats: [["XP earned", "+10"], ["Day streak", "4"]] });
  assert.deepEqual(rewardScreen(one, undefined).stats, [["XP earned", "+10"]]);
  assert.equal(rewardScreen({ ...one, titles: ["A", "B"] }, 1).title, "2 quests complete!");
  const great = rewardScreen({ ...one, done: 3, greatDay: true }, 4);
  assert.equal(great.title, "Great Day!");
  assert.deepEqual(great.stats[1], ["Quests", "3 of 3"]);
  assert.deepEqual(rewardScreen({ type: "level_up", from: 2, to: 3, title: "Trailblazer", totalXp: 1300, nextLevelAt: 1450 }, 4),
    { tone: "gold", pose: "cheer", title: "Level 3!", text: "Your title is Trailblazer.", stats: [["Total XP", "1,300"], ["XP to next level", "150"]] });
});
