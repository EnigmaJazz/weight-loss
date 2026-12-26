/* The fox as a gardener — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import gardener from "../../static/gardener.js";

const { TENDING, drawTask, standFor } = gardener;
const tasks = Object.keys(TENDING);

test("every task comes once before a repeat, and never twice in a row", () => {
  for (const random of [() => 0, () => 0.999, Math.random]) {
    let round = {};
    const drawn = [];
    for (let i = 0; i < tasks.length * 5; i += 1) {
      round = drawTask(round, random);
      drawn.push(round.last);
    }
    assert.deepEqual(drawn.slice(0, tasks.length).sort(), [...tasks].sort());
    drawn.forEach((task, i) => assert.notEqual(task, drawn[i - 1]));
  }
});

test("the three quests of a day get three different tasks", () => {
  const first = drawTask();
  const second = drawTask(first);
  assert.equal(new Set([first.last, second.last, drawTask(second).last]).size, 3);
});

test("the fox stands between the plant and the middle of the scene", () => {
  assert.deepEqual(standFor({ x: 50, y: 300 }, 200, 0.5), { x: 79, y: 300, scale: 0.5, side: -1 });
  assert.deepEqual(standFor({ x: 350, y: 300 }, 200, 0.5), { x: 321, y: 300, scale: 0.5, side: 1 });
});

test("every task has a line for the fox and something to see", () => {
  for (const [task, { say, art }] of Object.entries(TENDING)) assert.ok(say && art.includes("class=\"tool-"), task);
});
