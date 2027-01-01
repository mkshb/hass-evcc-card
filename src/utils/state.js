export function stateVal(hass, entityId) {
  return hass.states[entityId]?.state ?? null;
}

// The state as a number, or null while the entity has none (unavailable,
// unknown, missing): a value that is not there reads as nothing, not as 0.
export function numVal(hass, entityId) {
  const v = entityId ? parseFloat(stateVal(hass, entityId)) : NaN;
  return Number.isFinite(v) ? v : null;
}

export function attr(hass, entityId, key) {
  return hass.states[entityId]?.attributes?.[key] ?? null;
}

export function unitStr(hass, entityId) {
  return attr(hass, entityId, "unit_of_measurement") ?? "";
}

// A power in kW and an energy in kWh, whatever unit HA shows them in: a user can
// pick another one per entity. null without a number, like numVal. A unit not
// listed reads as what ha-evcc reports: W for a power, kWh for an energy.
const KW  = { mW: 1e-6, W: 1e-3, kW: 1, MW: 1e3, GW: 1e6 };
const KWH = { Wh: 1e-3, kWh: 1, MWh: 1e3, GWh: 1e6 };

export function kwVal(hass, entityId) {
  const v = numVal(hass, entityId);
  return v === null ? null : v * (KW[unitStr(hass, entityId)] ?? KW.W);
}

export function kwhVal(hass, entityId) {
  const v = numVal(hass, entityId);
  return v === null ? null : v * (KWH[unitStr(hass, entityId)] ?? KWH.kWh);
}

export function displayUnit(hass, entityId) {
  const rawUnit = unitStr(hass, entityId);
  return rawUnit || (entityId.includes("soc") ? "%" : "");
}

// An entity the integration actually provides right now. HA keeps registry
// entries the integration no longer creates (an older or newer ha-evcc) as an
// unavailable state marked `restored`; a control for one of them would do
// nothing. Checked when rendering, not in the discovery: during HA's start
// every entity is restored for a moment, and the discovery is cached.
export function isLive(hass, entityId) {
  const s = entityId ? hass.states[entityId] : null;
  return !!s && !s.attributes?.restored;
}

export function isOn(hass, entityId) {
  const s = stateVal(hass, entityId);
  return s === "on" || s === "true";
}
