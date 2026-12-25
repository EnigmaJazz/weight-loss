/* Fox arms — node:test (stdlib). Every pose must show arms of one length. */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../../static/index.html", import.meta.url), "utf8");

/* Length of "M x y C x1 y1 x2 y2 x y", measured in 200 short lines. */
function curveLength(d) {
  const [x0, y0, x1, y1, x2, y2, x3, y3] = d.match(/-?[\d.]+/g).map(Number);
  const at = (a, b, c, e, t) => (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * e;
  let length = 0;
  for (let i = 1; i <= 200; i += 1) {
    const [s, t] = [(i - 1) / 200, i / 200];
    length += Math.hypot(at(x0, x1, x2, x3, t) - at(x0, x1, x2, x3, s), at(y0, y1, y2, y3, t) - at(y0, y1, y2, y3, s));
  }
  return length;
}

test("every fox arm has the same length in every pose", () => {
  const arms = [...html.matchAll(/class="fox-arm" d="([^"]+)"/g)].map((m) => curveLength(m[1]));
  assert.equal(arms.length, 14);
  for (const length of arms) assert.ok(Math.abs(length - 21) < 0.3, `arm of ${length.toFixed(1)}`);
});
