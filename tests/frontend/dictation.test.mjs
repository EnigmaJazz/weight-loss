/* Dictation: the samples that the server gets and the text in the box — node:test (stdlib). */
import { test } from "node:test";
import assert from "node:assert/strict";
import format from "../../static/format.js";

const { samplesToPcm, joinSpeech } = format;

test("samples become 16-bit little-endian numbers, and loud ones do not wrap", () => {
  const view = new DataView(samplesToPcm(new Float32Array([0, 0.5, 1, -1, 3, -3]), 100));
  const values = [0, 1, 2, 3, 4, 5].map((i) => view.getInt16(i * 2, true));
  assert.deepEqual(values, [0, 16384, 32767, -32767, 32767, -32767]);
});

test("a recording that is too long is cut", () => {
  assert.equal(samplesToPcm(new Float32Array(50), 20).byteLength, 40);
});

test("spoken words go after the words in the box", () => {
  assert.equal(joinSpeech("", "Two eggs.", 300), "Two eggs.");
  assert.equal(joinSpeech(" A walk. ", "Two eggs.", 300), "A walk. Two eggs.");
  assert.equal(joinSpeech("abc", "defg", 6), "abc de");
});
