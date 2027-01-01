/* The large pictures of the valley — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import places from "../../static/places.js";
import gardener from "../../static/gardener.js";

const { drawPlace, foxScale, PLACE_SPOTS } = places;
const read = (name) => readFileSync(new URL(`../../static/${name}`, import.meta.url), "utf8");
const KEYS = ["lookout", "garden", "cabin", "pond", "harbour"];
const LEVELS = [0, 1, 2, 3, 4];

test("each level of each place has its own picture", () => {
  assert.deepEqual(Object.keys(PLACE_SPOTS), KEYS);
  for (const key of KEYS) {
    assert.equal(new Set(LEVELS.map((level) => drawPlace(key, level))).size, LEVELS.length, key);
    assert.ok(drawPlace(key, 0).includes("#valley-sign") && !drawPlace(key, 1).includes("#valley-sign"), key);
  }
});

test("the pictures use only styles and symbols that exist", () => {
  const [css, html] = [read("style.css"), read("index.html")];
  const art = KEYS.map((key) => LEVELS.map((level) => drawPlace(key, level, Object.keys(PLACE_SPOTS[key].things))).join("")).join("");
  for (const cls of new Set([...art.matchAll(/class="([^"]+)"/g)].flatMap(([, list]) => list.split(" ")))) assert.match(css, new RegExp(`\\.${cls}[ ,{:]`), cls);
  for (const [, id] of art.matchAll(/href="#([^"]+)"/g)) assert.ok(html.includes(`<symbol id="${id}"`), id);
  assert.doesNotMatch(art, /undefined|NaN/);
});

test("the fox has a spot for each of its things, and each shop thing has a place", () => {
  for (const key of KEYS) {
    const plays = Object.entries(gardener.PLAY).filter(([, { place }]) => place === key).map(([name]) => name);
    assert.deepEqual(Object.keys(PLACE_SPOTS[key].play).sort(), plays.sort());
  }
  const symbols = [...read("index.html").matchAll(/<symbol id="thing-([^"]+)"/g)].map(([, name]) => name);
  assert.deepEqual(KEYS.flatMap((key) => Object.keys(PLACE_SPOTS[key].things)).sort(), symbols.sort());
  assert.ok(drawPlace("pond", 1, ["bench"]).includes("#thing-bench") && !drawPlace("pond", 1, ["kite"]).includes("#thing-"));
});

test("the fox is smaller at the back", () => {
  assert.ok(foxScale(150) < foxScale(300) && foxScale(300) < foxScale(420));
});
