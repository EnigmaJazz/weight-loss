/* Recipe photos: the size of the copy and the calories of the portions — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { fitWithin, recipeCalories } = format;

test("a photo keeps its shape and is never made larger", () => {
  assert.deepEqual(fitWithin(4000, 3000, 1600), { width: 1600, height: 1200 });
  assert.deepEqual(fitWithin(3000, 4000, 1600), { width: 1200, height: 1600 });
  assert.deepEqual(fitWithin(800, 600, 1600), { width: 800, height: 600 });
  assert.deepEqual(fitWithin(9000, 1, 1600), { width: 1600, height: 1 });
});

test("the ingredients are shared by the portions", () => {
  const recipe = { printed_kcal: null, ingredients: [{ kcal: 870 }, { kcal: 130 }] };
  assert.equal(recipeCalories(recipe, 4, 1), 250);
  assert.equal(recipeCalories(recipe, 4, 1.5), 375);
  assert.equal(recipeCalories(recipe, 0, 1), null);
  assert.equal(recipeCalories(recipe, 4, 0), null);
});

test("printed calories are for one portion, whatever the recipe makes", () => {
  const recipe = { printed_kcal: 380, ingredients: [{ kcal: 9999 }] };
  assert.equal(recipeCalories(recipe, 0, 1), 380);
  assert.equal(recipeCalories(recipe, 4, 2), 760);
});
