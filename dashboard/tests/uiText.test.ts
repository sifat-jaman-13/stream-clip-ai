import assert from "node:assert/strict";
import { test } from "node:test";
import { creatorInitial, quantity } from "../src/uiText.ts";

const fox = "\u{1F98A}";
const technologist = "\u{1F469}\u{1F3FD}\u{200D}\u{1F4BB}";

test("creatorInitial preserves emoji code points and normalizes ordinary names", () => {
  assert.equal(creatorInitial(`${fox} Fox`), fox);
  assert.equal(creatorInitial("  dana  "), "D");
  assert.equal(creatorInitial(`${technologist} Priya`), "\u{1F469}");
  assert.equal(creatorInitial("   "), "C");
  assert.equal(creatorInitial(null), "C");
});

test("quantity uses singular wording for exactly one", () => {
  assert.equal(quantity(1, "clip"), "1 clip");
  assert.equal(quantity(0, "message"), "0 messages");
  assert.equal(quantity(2, "message"), "2 messages");
  assert.equal(quantity(1, "ready clip"), "1 ready clip");
  assert.equal(quantity(2, "ready clip"), "2 ready clips");
  assert.equal(quantity(2, "valid entry", "valid entries"), "2 valid entries");
  assert.equal(quantity(Number.NaN, "file"), "0 files");
});
