// The forecast ranks the known values of a series in thirds: "low" (green),
// "mid" and "high". A value that fills more than a third of the slots can be
// both bounds at once; #213 and the dominant lowest price are such cases.
import { test } from "node:test";
import assert from "node:assert/strict";
import { ranked } from "../../src/views/forecast-view.js";

const levels = (vals) => { const r = ranked(vals); return vals.map((_, k) => r.level(k)); };
const fill = (...parts) => parts.flatMap(([n, v]) => Array(n).fill(v));

test("spread prices rank low, mid and high in order, the bounds on the lower side", () => {
  assert.deepEqual(levels([10, 20, 30, 40, 50, 60]), ["low", "low", "low", "mid", "high", "high"]);
});

test("a dominant day tariff is the middle, the cheaper nights are low (#213)", () => {
  const got = levels(fill([20, 20], [76, 28.1]));
  assert.equal(got[0], "low");
  assert.equal(got[30], "mid");
  assert.ok(!got.includes("high"));
});

test("a dominant lowest price stays the cheap one, all above it is dear", () => {
  const got = levels(fill([70, 20], [26, 35]));
  assert.equal(got[0], "low");
  assert.equal(got[80], "high");
  assert.ok(!got.includes("mid"));
});

test("a series that does not change ranks nothing, unknown slots neither", () => {
  assert.deepEqual(levels([28, 28, 28]), [null, null, null]);
  assert.equal(ranked([10, 20, null, 30]).n, 2);
});
