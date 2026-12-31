/* Recipe photos: the size of the copy and the calories of the portions — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { fitWithin, recipeCalories, recipeNutrients, recipeNotes, recipeJobRow } = format;

const food = (kcal, name = "food", grams = 100) => ({ name, grams, kcal });
const checked = (fields) => ({ title: "", servings: 4, other_servings: null, printed_kcal: null, other_printed_kcal: null, ingredients: [], left_out: [], unused: 0, read_twice: true, ...fields });

test("a photo keeps its shape and is never made larger", () => {
  assert.deepEqual(fitWithin(4000, 3000, 1600), { width: 1600, height: 1200 });
  assert.deepEqual(fitWithin(3000, 4000, 1600), { width: 1200, height: 1600 });
  assert.deepEqual(fitWithin(800, 600, 1600), { width: 800, height: 600 });
  assert.deepEqual(fitWithin(9000, 1, 1600), { width: 1600, height: 1 });
});

test("the ingredients are shared by the portions", () => {
  const recipe = { printed_kcal: null, ingredients: [{ food: food(870) }, { food: food(130) }, { food: null }] };
  assert.equal(recipeCalories(recipe, 4, 1), 250);
  assert.equal(recipeCalories(recipe, 4, 1.5), 375);
  assert.equal(recipeCalories(recipe, 0, 1), null);
  assert.equal(recipeCalories(recipe, 4, 0), null);
});

test("printed calories are for one portion, whatever the recipe makes", () => {
  const recipe = { printed_kcal: 380, ingredients: [{ food: food(9999) }] };
  assert.equal(recipeCalories(recipe, 0, 1), 380);
  assert.equal(recipeCalories(recipe, 4, 2), 760);
});

const label = (protein) => ({ protein, carbs: 20, sugar: 4, fat: 8, saturates: 2, fibre: 6, salt: 1 });
const rich = (protein, grams = 100) => ({ ...food(100, "food", grams), nutrients: label(protein) });

test("the nutrients are for the portions that the user ate", () => {
  const item = { ask: true, food: rich(40), other_food: rich(80) };
  const recipe = checked({ ingredients: [item, { food: rich(8) }, { food: food(0, "salt", 0) }] });
  assert.deepEqual(recipeNutrients(recipe, 4, 1), { protein: 12, carbs: 10, sugar: 2, fat: 4, saturates: 1, fibre: 3, salt: 0.5 });
  assert.equal(recipeNutrients(recipe, 4, 2).protein, 24);
  assert.equal(recipeNutrients({ ...recipe, printed_kcal: 300 }, 4, 1).protein, 12);
  assert.equal(recipeNutrients({ ...recipe, ingredients: [{ ...item, useOther: true }] }, 4, 1).protein, 20);
  for (const [makes, eaten] of [[0, 1], [4, 0]]) assert.equal(recipeNutrients(recipe, makes, eaten), null);
});

test("a total that would be too low or for the wrong portion is not shown", () => {
  const known = { food: rich(40) };
  for (const ingredients of [[], [known, { food: null }], [known, { food: food(100) }], [known, { food: { ...food(100), nutrients: null } }], [{ food: food(0, "salt", 0) }]]) {
    assert.equal(recipeNutrients(checked({ ingredients }), 4, 1), null);
  }
  assert.equal(recipeNutrients(checked({ printed_kcal: 300, other_servings: 6, ingredients: [known] }), 4, 1), null);
  assert.equal(recipeNutrients(checked({ other_servings: 6, ingredients: [known] }), 4, 1).protein, 10);
});

test("a choice between two readings changes the calories", () => {
  const item = { text: "1 1/4 kg beef", other: "11/4 kg beef", ask: true, food: food(2000), other_food: food(4400) };
  assert.equal(recipeCalories({ ingredients: [item] }, 4, 1), 500);
  assert.equal(recipeCalories({ ingredients: [{ ...item, useOther: true }] }, 4, 1), 1100);
  assert.equal(recipeCalories({ ingredients: [{ ...item, useOther: true, other_food: null }, item] }, 4, 1), 500);
});

test("the notes name everything that the two readings could not settle", () => {
  assert.deepEqual(recipeNotes(checked({})), ["This is an estimate from the ingredients. Check them below."]);
  const notes = recipeNotes(checked({
    other_servings: 6, read_twice: false, unused: 1, left_out: ["[?] to serve"],
    ingredients: [{ text: "2 onions", other: "", food: food(80) }, { text: "1kg beef", other: null, food: food(80), check_weight: true }, { text: "salt", other: null, food: food(0, "salt", 0) }, { text: "x", other: null, food: null }],
  })).join(" ");
  for (const words of ["only once", "4 portions, and then 6", "one of two readings: 2 onions.", "no amount: salt.", "used for: 1kg beef.", "could not use 1 ", "ingredients? … to serve."]) assert.ok(notes.includes(words), words);
  assert.match(recipeNotes(checked({ servings: null })).join(" "), /How many portions/);
  assert.match(recipeNotes(checked({ servings: null, other_servings: 4 })).join(" "), /only one of two readings/);
  assert.match(recipeNotes(checked({ other_servings: 0 })).join(" "), /only one of two readings/);
});

test("printed calories that differ are named", () => {
  assert.deepEqual(recipeNotes(checked({ printed_kcal: 300 })), ["The recipe says 300 kcal for one portion."]);
  assert.match(recipeNotes(checked({ printed_kcal: 300, other_printed_kcal: 800 })).join(" "), /second reading says 800 kcal/);
  assert.match(recipeNotes(checked({ printed_kcal: 300, other_printed_kcal: 0 })).join(" "), /only one of two readings/);
});

test("each state of a recipe photo has its words", () => {
  assert.equal(recipeJobRow("reading").open, null);
  assert.equal(recipeJobRow("ready").open, "Check it");
  for (const state of ["nothing", "failed", "lost"]) assert.equal(recipeJobRow(state).open, "Try again");
});
