/* The fox as a gardener — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import gardener from "../../static/gardener.js";

const { TENDING, PLAY, drawTask, drawPlay, standFor } = gardener;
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

test("the fox has one thing to do for each level of each place of the valley", () => {
  const rows = Object.values(PLAY).map(({ place, level }) => `${place} ${level}`);
  const places = ["lookout", "garden", "cabin", "pond", "harbour"];
  assert.deepEqual(rows.sort(), places.flatMap((place) => [1, 2, 3, 4].map((level) => `${place} ${level}`)).sort());
  for (const [name, { art }] of Object.entries(PLAY)) assert.ok(art.includes('class="tool-') && !(name in TENDING), name);
});

test("the fox does only what the levels of the valley permit", () => {
  const places = [{ key: "pond", level: 2 }, { key: "cabin", level: 1 }, { key: "garden", level: 0 }];
  const seen = new Set();
  for (const a of [0, 0.3, 0.6, 0.99]) for (const b of [0, 0.3, 0.6, 0.99]) {
    const values = [a, b];
    seen.add(drawPlay(places, { last: "pond" }, () => values.shift()));
  }
  assert.deepEqual([...seen].sort(), ["flute", "nap", "skim"]);
  assert.equal(drawPlay(places, { last: "cabin", before: "nap" }, () => 0), "skim"); // no repeat
  assert.equal(drawPlay([{ key: "pond", level: 0 }]), null);
  assert.equal(drawPlay([]), null);
});
