import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const { barcodeDigits, packetTitle, packetAmounts, packetCalories, packetNutrients, nutrientsText } = createRequire(import.meta.url)("../../static/format.js");

const beans = { name: "Baked Beans", brand: "Heinz", unit: "g", pack: 415, serving: 207.5, kcal: 81, protein: 4.8, carbs: null, sugar: 4.3, fat: 0.4, saturates: 0.1, fibre: 3.9, salt: 0.6 };

test("a barcode needs a correct check digit", () => {
  assert.equal(barcodeDigits("5000157 024671"), "5000157024671");
  assert.equal(barcodeDigits("01089677"), "01089677");
  for (const wrong of ["5000157024672", "500015702467", "", "abc", "5".repeat(15)]) assert.equal(barcodeDigits(wrong), null);
});

test("the brand is in the title one time", () => {
  assert.equal(packetTitle(beans), "Heinz Baked Beans");
  assert.equal(packetTitle({ name: "Heinz Beans", brand: "heinz" }), "Heinz Beans");
  assert.equal(packetTitle({ name: "Beans", brand: "" }), "Beans");
});

test("the amounts are the serving, the packet and half of it", () => {
  assert.deepEqual(packetAmounts(beans).map(({ text }) => text), ["One serving (207.5 g)", "Whole packet (415 g)", "Half (208 g)"]);
  assert.deepEqual(packetAmounts({ unit: "ml", pack: 330, serving: 330 }).map(({ text }) => text), ["Whole packet (330 ml)", "Half (165 ml)"]);
  assert.deepEqual(packetAmounts({ unit: "g", pack: 415, serving: 100 }).map(({ text }) => text), ["Whole packet (415 g)", "Half (208 g)"]);
  assert.deepEqual(packetAmounts({ unit: "g", pack: null, serving: null }), [{ amount: 100, text: "100 g" }]);
});

test("the calories follow the amount", () => {
  assert.equal(packetCalories(beans, 415), 336);
  assert.equal(packetCalories({ kcal: 0 }, 100), 1); // the form needs 1 or more
  for (const none of [0, NaN, -1]) assert.equal(packetCalories(beans, none), null);
});

test("an unknown nutrient is left out", () => {
  assert.equal(nutrientsText(packetNutrients(beans, 200)), "Protein 9.6 g, fibre 7.8 g, sugar 8.6 g, fat 0.8 g, saturated fat 0.2 g, salt 1.2 g.");
  assert.equal(packetNutrients(beans, 200).carbs, null);
  const none = { protein: null, carbs: null, sugar: null, fat: null, saturates: null, fibre: null, salt: null };
  assert.equal(packetNutrients(none, 100), null);
  assert.equal(packetNutrients(beans, 0), null);
  assert.equal(nutrientsText(null), "");
});
