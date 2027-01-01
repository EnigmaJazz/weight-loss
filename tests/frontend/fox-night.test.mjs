/* Night — node:test (stdlib). When the fox sleeps. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { foxAsleep } = createRequire(import.meta.url)("../../static/format.js");
const at = (day, hours, minutes = 0) => new Date(2027, 0, day, hours, minutes).getTime();

test("the fox sleeps from its bedtime, for at most 12 hours", () => {
  const asleep = (now) => foxAsleep({ bedtime: "22:00", sleptAt: 0, wokeAt: 0, now });
  assert.equal(asleep(at(1, 21, 59)), false);
  assert.equal(asleep(at(1, 22)), true);
  assert.equal(asleep(at(2, 9, 59)), true);
  assert.equal(asleep(at(2, 10)), false);
});

test("a fox that the user wakes stays awake until the next bedtime", () => {
  const asleep = (now) => foxAsleep({ bedtime: "22:00", sleptAt: 0, wokeAt: at(1, 23), now });
  assert.equal(asleep(at(1, 23, 30)), false);
  assert.equal(asleep(at(2, 7)), false);
  assert.equal(asleep(at(2, 22)), true);
});

test("the user can put the fox to bed at any time, also with no bedtime", () => {
  const asleep = (wokeAt, now) => foxAsleep({ bedtime: "", sleptAt: at(1, 14), wokeAt, now });
  assert.equal(asleep(at(1, 8), at(1, 14)), true);
  assert.equal(asleep(at(1, 15), at(1, 15)), false);
  assert.equal(asleep(0, at(2, 2)), false);
});

test("no bedtime and no tap: the fox never sleeps", () => {
  for (const bedtime of ["", null, "late"]) assert.equal(foxAsleep({ bedtime, sleptAt: 0, wokeAt: 0, now: at(1, 23) }), false);
});
