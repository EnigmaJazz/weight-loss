/* The coach: what an offer says, and the request that accepts it — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { coachOfferText, coachRequest } = format;

test("each offer becomes the request of its own endpoint", () => {
  assert.deepEqual(coachRequest({ kind: "swap", quest_id: 7, key: "real_break" }), { url: "/api/quests/7/replace", body: { key: "real_break" } });
  assert.deepEqual(coachRequest({ kind: "level", quest_id: 7, level: "easy" }), { url: "/api/quests/7/level", body: { level: "easy" } });
  assert.deepEqual(coachRequest({ kind: "quiet" }), { url: "/api/quiet-day", body: null });
  assert.throws(() => coachRequest({ kind: "delete" }), /Unknown offer/);
});

test("the offer names both quests", () => {
  assert.equal(coachOfferText({ kind: "swap", old_title: "Take a 10-minute walk", title: "Take a real break" }), "Take a 10-minute walk → Take a real break");
  assert.match(coachOfferText({ kind: "quiet" }), /^A quiet day/);
});
