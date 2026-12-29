// Run with node --test tests/trusted.test.mjs using Node 22 or newer.
import assert from "node:assert/strict";
import test from "node:test";
import { mobile, contactName, whatsapp } from "../app/trusted.js";

test("normalizes local numbers to a single contact, including Indian scripts", () => {
  for (const raw of ["90000 00000", "+91 (90000) 00000", "919000000000", "९०००००००००", "೯೦೦೦೦೦೦೦೦೦"]) {
    assert.equal(mobile(raw), "919000000000");
  }
  assert.equal(mobile("+1 202 555 0146"), "12025550146");
});

test("rejects short numbers, extensions, controls and URL fragments", () => {
  for (const raw of ["1930", "9999", "1234567890", "+91 1234567890", "9000000000#4",
                     "9000000000;1", "+0090088823", "tel:9000000000", "+1?msg=hey", "++919000000000"]) {
    assert.equal(mobile(raw), null);
  }
  for (const raw of ["", "   ", "<img>", "a\u202eb", "+1", "x".repeat(41)]) {
    assert.equal(contactName(raw), null);
  }
  assert.equal(contactName("  ಅಮ್ಮ  "), "ಅಮ್ಮ");
  assert.equal(contactName(" Aunt   Tara  "), "Aunt Tara");
});

test("an encoded draft targets just the selected contact", () => {
  const text = "Can we check together? & +\nसहायता";
  const url = new URL(whatsapp("12025550146", text));
  assert.equal(url.origin, "https://wa.me");
  assert.equal(url.pathname, "/12025550146");
  assert.deepEqual([...url.searchParams.entries()], [["text", text]]);
  assert.throws(() => whatsapp("12025550146?text=oops", text));
});
