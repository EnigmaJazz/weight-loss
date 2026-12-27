import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { valleyText } = createRequire(import.meta.url)("../../static/format.js");
const place = (more) => ({ key: "lookout", name: "Lookout", domains: ["movement", "exercise", "strength"], done: 0, level: 0, next_at: 3, ...more });

test("a place tells what builds it and how far the next level is", () => {
  assert.equal(valleyText(place()), "Lookout. It grows from movement, exercise and strength quests. 3 more quests until you can see it.");
  assert.equal(valleyText(place({ done: 9, level: 1, next_at: 10, domains: ["sleep", "recovery"] })), "Lookout, level 1. It grows from sleep and recovery quests. 1 more quest until level 2.");
  assert.equal(valleyText(place({ done: 63, level: 4, next_at: null, domains: ["nutrition"] })), "Lookout, level 4. It grows from nutrition quests. It is complete, and you built it with 63 quests.");
});

test("no selected place gives the general text", () => {
  assert.match(valleyText(undefined), /^Each quest you finish/);
});
