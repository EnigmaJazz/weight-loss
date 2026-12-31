import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { keptNutrients, dayNutrients, tellRequest } = createRequire(import.meta.url)("../../static/format.js");

const none = { protein: null, carbs: null, sugar: null, fat: null, saturates: null, fibre: null, salt: null };
const beans = { name: "Beans", calories: 162, nutrients: { ...none, protein: 9.6, fibre: 7.8, salt: 0 } };

test("the nutrients stay, follow the amount, or go with the food", () => {
  assert.equal(keptNutrients(beans, "Beans", 162), beans.nutrients);
  assert.equal(keptNutrients(beans, "Baked beans", 162), beans.nutrients);
  assert.deepEqual(keptNutrients(beans, " beans ", 81), { ...none, protein: 4.8, fibre: 3.9, salt: 0 });
  assert.equal(keptNutrients(beans, "Beans on toast", 300), null);
  assert.equal(keptNutrients(beans, "Beans", 0), null);
  assert.equal(keptNutrients(null, "Beans", 162), null);
  assert.equal(keptNutrients({ ...beans, nutrients: null }, "Beans", 162), null);
});

test("a card of a saved meal sends its nutrients", () => {
  const values = { date: "2026-12-30", calories: "81", description: "Beans" };
  assert.equal(tellRequest("meal", values, beans).body.nutrients.protein, 4.8);
  assert.equal(tellRequest("meal", values).body.nutrients, null);
});

const meal = (date, nutrients) => ({ date, nutrients: nutrients && { ...none, ...nutrients } });

test("each line says how many meals it counts", () => {
  const entries = [meal("2026-12-30", { protein: 20.4, fibre: 5 }), meal("2026-12-30", { protein: 10.2 }), meal("2026-12-30", null), meal("2026-12-29", { protein: 99 })];
  assert.deepEqual(dayNutrients(entries, "2026-12-30"), {
    date: "2026-12-30",
    lines: [{ word: "Protein", grams: "31 g", from: "from 2 of 3 meals" }, { word: "Fibre", grams: "5 g", from: "from 1 of 3 meals" }],
  });
});

test("the newest day with a value is shown, and never a later day", () => {
  const entries = [meal("2026-12-31", { protein: 1 }), meal("2026-12-30", null), meal("2026-12-29", { fibre: 0 }), meal("2026-12-28", { fibre: 3 })];
  assert.deepEqual(dayNutrients(entries, "2026-12-30"), { date: "2026-12-29", lines: [{ word: "Fibre", grams: "0 g", from: "from 1 of 1 meal" }] });
  assert.equal(dayNutrients([meal("2026-12-30", { salt: 1 }), meal("2026-12-30", null)], "2026-12-30"), null);
});
