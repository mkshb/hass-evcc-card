// The summary of the plan preview: the average price or CO2 of the plan's
// slots, weighted by their length and without the slots that have no value,
// as evcc does (ChargingPlans/Preview.vue avgValue).
import { test } from "node:test";
import assert from "node:assert/strict";
import { planningView } from "../../src/views/planning-view.js";

const ctx = { _t: k => k, _hass: { language: "en" } };
const summary = (plan, smartCostType = "price") =>
  planningView._renderPlanPreviewSummary.call(ctx, { plan, duration: 3600, power: 11000, smartCostType, currency: "EUR" });
const slot = (start, end, value) => ({ start: `2026-09-19T${start}:00+02:00`, end: `2026-09-19T${end}:00+02:00`, value });

test("the average weighs each slot by its length and leaves out slots without a value", () => {
  // 45 min at 0.20 and 15 min at 0.40 → 0.25; the slot without a value counts nothing
  const co2 = summary([slot("07:00", "07:45", 200), slot("07:45", "08:00", 400), slot("08:00", "08:15", null)], "co2");
  assert.match(co2, />250 g\/kWh</, co2);
});

test("the CO2 label comes from the translations", () => {
  assert.match(summary([slot("07:00", "07:15", 100)], "co2"), /planPreviewCo2/);
});

test("no slot with a value: a dash, not 0", () => {
  assert.match(summary([slot("07:00", "07:15", null)], "co2"), />–</);
});
