// The session statistics are computed from evcc's raw session list. The
// average price follows evcc's Sessions.vue: the cost of the sessions with a
// price over the energy of those same sessions.
import { test } from "node:test";
import assert from "node:assert/strict";
import { statisticsView } from "../../src/views/statistics-view.js";

const stats = (sessions) => statisticsView._computeSessionStats.call(statisticsView, sessions, { kind: "total" });
const session = (kwh, price) => ({ created: "2026-11-01T10:00:00Z", chargedEnergy: kwh, price });

test("sessions without a price leave the average price alone", () => {
  const k = stats([session(10, 3), session(10, null)]);
  assert.equal(k.totalCost, 3);
  assert.equal(k.kwh, 20);
  assert.ok(Math.abs(k.avgPrice - 0.3) < 1e-9, `avgPrice ${k.avgPrice}`);
});

test("without any price there is no average price", () => {
  assert.equal(stats([session(10, null)]).avgPrice, null);
});

test("a price on sessions without energy gives no average price", () => {
  const k = stats([session(0, 1)]);
  assert.equal(k.totalCost, 1);
  assert.equal(k.avgPrice, null);
});
