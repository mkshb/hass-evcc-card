import { FEATURES, DISABLED_NEEDED, VEHICLE_FEATURES, VEHICLE_SESSION_INFIX, VEHICLE_SESSION_FEATURES, loadpointFilter, loadpointOption, vehicleSlug } from "./constants.js";
import { isOn } from "../utils/state.js";

// Longest suffix first: `limit_soc` has to win over `soc` for the same entity.
const SORTED_FEATURES = [...FEATURES].sort((a, b) => b.suffix.length - a.suffix.length);

const SITE_FEATURES = FEATURES.filter(f => !f.lp);

// The prefix an entity id reveals when it is a site entity: everything in front
// of a known site suffix. A loadpoint entity yields null, its prefix cannot be
// told apart from the loadpoint name without more context.
function sitePrefixOf(entityId) {
  const dotIdx = entityId.indexOf(".");
  const domain = entityId.slice(0, dotIdx);
  const slug   = entityId.slice(dotIdx + 1);
  for (const feat of SITE_FEATURES) {
    if (feat.domain === domain && slug.endsWith(feat.suffix)) {
      const detected = slug.slice(0, slug.length - feat.suffix.length);
      if (detected.length > 0) return detected;
    }
  }
  return null;
}

// The prefix of one installation: of those its site entities reveal, the one
// most of its entities start with. A single site entity does not tell: renamed
// in HA to sensor.haus_pv_power it would make "haus_" the prefix, and a named
// meter like sensor.evcc_garage_battery_soc "evcc_garage_". An installation
// renamed as a whole keeps the prefix its entities carry now. On a tie the
// first one in the registry wins.
function prefixOfEntry(entityIds) {
  let best = null, most = 0;
  for (const prefix of new Set(entityIds.map(sitePrefixOf))) {
    if (!prefix) continue;
    const count = entityIds.filter(id => id.startsWith(prefix, id.indexOf(".") + 1)).length;
    if (count > most) { best = prefix; most = count; }
  }
  return best;
}

// Detect the entity prefix AND the integration's config_entry_id from a single
// `config/entity_registry/list` call. The entry_id is required by the ha-evcc
// WebSocket data API commands (evcc_intg/forecast|sessions|plan_preview); every
// evcc_intg registry entry carries it in `config_entry_id`.
//
// Both values are taken from the SAME config entry. ha-evcc builds the entity
// prefix from the entry title (system_id = slugify(config_entry.title)), so a
// second evcc instance means a second prefix and a second entry id. Reading the
// prefix from one entry and the entry id from another would show the entities of
// one installation while asking the other one for forecast, sessions and plan
// previews. `preferredPrefix` is the card's configured prefix, which decides
// which instance is meant; without it the first entry in the registry wins.
// `disabled` lists the ha-evcc entities switched off in the registry: they have
// no state, and hass.entities leaves them out, so only this call tells a
// disabled entity from one the integration never created.
export async function detectIntegration(hass, preferredPrefix = null) {
  try {
    const entities = await hass.callWS({ type: "config/entity_registry/list" });
    const evccEnts = entities.filter(e => e.platform === "evcc_intg");
    if (evccEnts.length === 0) return { prefix: "evcc_", entryId: null, instances: [], disabled: [], renamed: {}, registry: true };
    const disabled = evccEnts.filter(e => e.disabled_by).map(e => e.entity_id);
    // ha-evcc's unique_id is `evcc_intg.<object id it created>` and stays when
    // the entity id is changed in HA: original id -> the id it carries now.
    const renamed = {};
    for (const e of evccEnts) {
      const created = typeof e.unique_id === "string" && e.unique_id.startsWith("evcc_intg.")
        ? `${e.entity_id.slice(0, e.entity_id.indexOf("."))}.${e.unique_id.slice("evcc_intg.".length)}` : null;
      if (created && created !== e.entity_id) renamed[created] = e.entity_id;
    }

    // One group per config entry, in registry order, each with its own prefix.
    const byEntry = new Map();
    for (const ent of evccEnts) {
      const key = ent.config_entry_id ?? null;
      if (!byEntry.has(key)) byEntry.set(key, []);
      byEntry.get(key).push(ent.entity_id);
    }

    const instances = [...byEntry].map(([entryId, ids]) => ({ prefix: prefixOfEntry(ids) ?? "evcc_", entryId }));
    const chosen = (preferredPrefix && instances.find(i => i.prefix === preferredPrefix)) || instances[0];
    return { prefix: chosen.prefix, entryId: chosen.entryId, instances, disabled, renamed, registry: true };
  } catch (e) {
    console.warn("[evcc-card] Could not detect integration from entity registry:", e);
    return { prefix: "evcc_", entryId: null, instances: [], disabled: [], renamed: {}, registry: false };
  }
}

// The disabled ha-evcc entities of one installation that the card would use,
// out of detectIntegration()'s `disabled`: their id matches a DISABLED_NEEDED
// or a FEATURES entry. `owner` is what sits between prefix and feature (a
// loadpoint or vehicle name, empty for the site), `need` the DISABLED_NEEDED
// entry when a control depends on the entity. The sensors of a vehicle are
// needed only by the card of that vehicle (`vehicle`, its slug, or null), and
// only while it has no device of its own; everywhere else they are optional.
// One that has a state by now was enabled since the registry was read and is
// left out. Needed ones first.
export function disabledCardEntities(hass, disabled, prefix = "evcc_", { vehicle = null } = {}) {
  const foreign = installedPrefixes(hass).filter(p => p.length > prefix.length && p.startsWith(prefix));
  const candidates = [...DISABLED_NEEDED, ...SORTED_FEATURES];
  const out = [];
  for (const id of disabled || []) {
    if (hass?.states?.[id]) continue;
    const dotIdx = id.indexOf(".");
    const domain = id.slice(0, dotIdx);
    const slug   = id.slice(dotIdx + 1);
    if (!slug.startsWith(prefix) || foreign.some(p => slug.startsWith(p))) continue;
    const rest = slug.slice(prefix.length);
    const hit  = candidates.find(f => f.domain === domain && (rest === f.suffix || rest.endsWith("_" + f.suffix)));
    if (!hit) continue;
    const owner = rest === hit.suffix ? "" : rest.slice(0, rest.length - hit.suffix.length - 1);
    // A site entity has no owner: `sensor.evcc_garage_battery_soc`, a named
    // meter, only ends in the suffix of the site's battery SoC.
    const needed = (hit.site ? !owner : owner) && DISABLED_NEEDED.includes(hit) && (!hit.vehicle || owner === vehicle);
    out.push({ id, owner, suffix: hit.suffix, need: needed ? hit : null });
  }
  return out.sort((a, b) => (!!b.need - !!a.need) || a.id.localeCompare(b.id));
}

// The disabled entities the warning triangles of one card point at, for the
// editor: the needed ones of what this card shows. The loadpoint modes take
// the loadpoints the card draws and leave out the controls hidden through
// `hide_settings` and the plan with `no_plan`, the plan mode takes only what
// its plan block needs, the battery mode takes the site, the vehicle mode the
// card's vehicle (`vehicle`, see disabledCardEntities). A clear button counts
// only where its limit is there. What depends on the moment stays in (a vehicle
// charging by energy, the optimizer's forecast), so the triangle points at
// these or fewer. Every other mode draws no triangle and gets none.
export function cardDisabledEntities(hass, disabled, prefix = "evcc_", config = {}, { vehicle = null } = {}) {
  const mode    = config?.mode || "loadpoint";
  const off     = new Set(disabled || []);
  const hidden  = key => Array.isArray(config?.hide_settings) && config.hide_settings.includes(key);
  const entries = disabledCardEntities(hass, disabled, prefix, { vehicle }).filter(e => e.need);
  if (mode === "loadpoint" || mode === "compact") {
    const shown = new Set(Object.keys(selectLoadpoints(discoverEntities(hass, prefix).loadpoints, config)));
    const there = (needs, owner) => {
      const id = needs.replace(".", `.${prefix}${owner}_`);
      return !!hass?.states?.[id] || off.has(id);
    };
    return entries.filter(({ need: n, owner }) => !n.site && !n.vehicle && shown.has(owner)
      && !(n.hide && hidden(n.hide)) && !(n.plan && loadpointOption(config, "no_plan", owner))
      && (!n.needs || there(n.needs, owner)));
  }
  if (mode === "plan") {
    const shown = new Set(Object.keys(selectLoadpoints(discoverEntities(hass, prefix).loadpoints, config)));
    return entries.filter(({ need: n, owner }) => n.plan && shown.has(owner));
  }
  if (mode === "battery") {
    return entries.filter(({ need: n }) => n.site && (!n.needs || !!hass?.states?.[n.needs.replace(".", `.${prefix}`)]));
  }
  if (mode === "optimizer") return entries.filter(({ need: n }) => n.site && n.optimizer);
  if (mode === "vehicle") return entries.filter(e => e.need.vehicle);
  return [];
}

// Backwards-compatible thin wrapper: the editor only needs the prefix.
export async function detectPrefix(hass) {
  return (await detectIntegration(hass)).prefix;
}

// Resolve an entity id back to the ha-evcc feature key it was discovered under,
// i.e. its FEATURES suffix. Config that is keyed by feature (`slider_steps`)
// has to match against this instead of against the tail of the entity id: a
// short key like `soc` is the tail of `min_soc` and of `limit_soc` alike, and
// would silently steer both. Returns null for anything outside FEATURES.
export function featureKeyOf(entityId, prefix = "evcc_") {
  const dotIdx = entityId.indexOf(".");
  if (dotIdx < 0) return null;
  const domain = entityId.slice(0, dotIdx);
  const slug   = entityId.slice(dotIdx + 1);
  if (!slug.startsWith(prefix)) return null;
  const rest = slug.slice(prefix.length);

  for (const feat of SORTED_FEATURES) {
    if (feat.domain !== domain) continue;
    if (rest === feat.suffix || rest.endsWith("_" + feat.suffix)) return feat.suffix;
  }
  return null;
}

export function discoverEntities(hass, prefix = "evcc_") {
  const sortedFeatures = SORTED_FEATURES;
  const prefixLen = prefix.length;

  const loadpoints = {};
  const site = {};
  const meters = {};

  // A second installation whose prefix extends this one ("evcc_" next to
  // "evcc_demo_") shares the start of every entity id. Read under the shorter
  // prefix, its loadpoints would turn up here as "demo_carport" and its
  // vehicles as meters, so anything under a longer installed prefix is skipped.
  const foreign = installedPrefixes(hass).filter(p => p.length > prefixLen && p.startsWith(prefix));
  const own     = ownEntityCheck(hass);

  for (const entityId of Object.keys(hass.states)) {
    const dotIdx = entityId.indexOf(".");
    if (dotIdx < 0) continue;
    const domain = entityId.slice(0, dotIdx);
    const slug   = entityId.slice(dotIdx + 1);

    if (!slug.startsWith(prefix)) continue;
    if (foreign.some(p => slug.startsWith(p))) continue;
    if (!own(entityId)) continue;

    const rest = slug.slice(prefixLen);

    let matched = null;
    for (const feat of sortedFeatures) {
      if (feat.domain !== domain) continue;
      if (rest === feat.suffix) {
        matched = { feat, lpName: "" };
        break;
      }
      if (rest.endsWith("_" + feat.suffix)) {
        const lpName = rest.slice(0, rest.length - feat.suffix.length - 1);
        matched = { feat, lpName };
        break;
      }
    }

    if (!matched) continue;

    const { feat, lpName } = matched;

    if (!lpName) {
      site[feat.suffix] = entityId;
    } else {
      if (!loadpoints[lpName]) loadpoints[lpName] = {};
      if (!loadpoints[lpName][feat.suffix]) {
        loadpoints[lpName][feat.suffix] = entityId;
      }
    }
  }

  // charge_power is mandatory for every real EVCC loadpoint. Anything else
  // (custom-named meters, batteries, PV/grid devices in ha-evcc 2026.5+) goes
  // to the meters bucket so it doesn't pollute the loadpoint list.
  // Exception: a loadpoint disabled in the evcc config (ha-evcc 2026.8.8+)
  // only exposes its `disabled_in_config` binary sensor - keep it as a
  // loadpoint so the card can hide/dim it instead of misfiling it as a meter.
  for (const name of Object.keys(loadpoints)) {
    if (!loadpoints[name].charge_power && !loadpoints[name].disabled_in_config) {
      meters[name] = loadpoints[name];
      delete loadpoints[name];
    }
  }

  return { loadpoints, site, meters };
}

// A check whether an entity id is ha-evcc's own. The prefix alone does not
// tell: a template sensor or another integration may name an entity
// "sensor.evcc_..._charge_power", and the discovery would take it for a
// loadpoint. ha-evcc gives every entity a unique id, so each of them sits in
// the registry that `hass.entities` mirrors; an id missing there or registered
// by another platform is someone else's. Without the registry (an empty
// `hass.entities`) every id counts, as before.
function ownEntityCheck(hass) {
  const registry = hass?.entities;
  if (!registry || Object.keys(registry).length === 0) return () => true;
  return entityId => registry[entityId]?.platform === "evcc_intg";
}

// The vehicles ha-evcc knows, keyed by the slug it puts into their entity ids
// (slugify of the vehicle title in evcc). A vehicle shows up here as soon as one
// of its own entities exists: the configvehicle_* sensors, evcc's settings of
// the vehicle (limit, minimum charge, capacity), a repeating plan switch or the
// session totals. None of them depends on a loadpoint, so an
// unplugged vehicle stays in the list. Per vehicle: the VEHICLE_FEATURES and
// VEHICLE_SESSION_FEATURES keys with their entity ids, plus `repeating_plans`,
// the plan switches in plan order.
const REPEATING_PLAN_RE = /^(.+)_repeating_plan_(\d+)$/;
// A vehicle's `limit_soc` sensor ends like the loadpoint's effective_limit_soc
// and vehicle_limit_soc: sensor.evcc_openwb_effective_limit_soc is no vehicle
// "openwb_effective". Per vehicle feature, the loadpoint suffixes that end in it.
// Only where the name in front of such a suffix is a loadpoint (it has one of
// LOADPOINT_MARKS, entities no vehicle has): a vehicle titled "Electric Vehicle"
// keeps sensor.evcc_electric_vehicle_limit_soc.
// Entities every loadpoint has and no vehicle: several, since a user may have
// disabled one of them in HA (it is then missing from hass.states).
const LOADPOINT_MARKS = ["sensor.%_charge_power", "sensor.%_charge_current", "select.%_mode",
  "binary_sensor.%_charging", "binary_sensor.%_connected"];
const VEHICLE_SHADOWS = new Map(VEHICLE_FEATURES.map(v => [v, FEATURES
  .filter(f => f.lp && f.domain === v.domain && f.suffix.endsWith("_" + v.suffix))
  .map(f => "_" + f.suffix)]));
export function discoverVehicles(hass, prefix = "evcc_") {
  const vehicles = {};
  const foreign  = installedPrefixes(hass).filter(p => p.length > prefix.length && p.startsWith(prefix));
  const entry    = slug => (vehicles[slug] ??= { repeating_plans: [] });
  const own      = ownEntityCheck(hass);
  const isLoadpoint = name => LOADPOINT_MARKS.some(m => hass.states[m.replace("%", prefix + name)]);

  for (const entityId of Object.keys(hass.states)) {
    const dotIdx = entityId.indexOf(".");
    if (dotIdx < 0) continue;
    const domain = entityId.slice(0, dotIdx);
    const slug   = entityId.slice(dotIdx + 1);
    if (!slug.startsWith(prefix)) continue;
    if (foreign.some(p => slug.startsWith(p))) continue;
    if (!own(entityId)) continue;
    const rest = slug.slice(prefix.length);

    if (domain === "switch") {
      const m = rest.match(REPEATING_PLAN_RE);
      if (m) entry(m[1]).repeating_plans.push({ n: parseInt(m[2], 10), entityId });
      continue;
    }

    const session = rest.startsWith(VEHICLE_SESSION_INFIX);
    const feats   = session ? VEHICLE_SESSION_FEATURES : VEHICLE_FEATURES;
    const name    = session ? rest.slice(VEHICLE_SESSION_INFIX.length) : rest;
    for (const feat of feats) {
      if (feat.domain !== domain || !name.endsWith("_" + feat.suffix)) continue;
      if (!session && VEHICLE_SHADOWS.get(feat).some(sh => name.endsWith(sh) && isLoadpoint(name.slice(0, -sh.length)))) break;
      entry(name.slice(0, name.length - feat.suffix.length - 1))[feat.key] = entityId;
      break;
    }
  }

  for (const v of Object.values(vehicles)) {
    v.repeating_plans = v.repeating_plans.sort((a, b) => a.n - b.n).map(p => p.entityId);
  }
  return vehicles;
}

// The vehicle a `vehicle` card shows, out of the discovered ones: the configured
// one, compared without case like `repeating_plan_vehicles`, or the only one
// there is when nothing is configured. Returns [slug, vehicle] or null - null
// meaning the card has to ask, not that something is broken.
export function selectVehicle(vehicles, config) {
  const slugs = Object.keys(vehicles).sort();
  const want  = vehicleSlug(config);
  if (!want) return slugs.length === 1 ? [slugs[0], vehicles[slugs[0]]] : null;
  const hit = slugs.find(slug => slug.toLowerCase() === want.toLowerCase());
  return hit ? [hit, vehicles[hit]] : null;
}

// The prefixes of every ha-evcc installation, without a round trip: HA mirrors
// the entity registry into `hass.entities` (platform per entity, disabled ones
// left out), and each installation's site entities reveal its prefix the same
// way detectIntegration() reads it from the registry itself. A candidate only
// counts when one of the core site sensors sits under it: a named meter like
// `sensor.evcc_garage_battery_soc` ends in a site suffix too and would
// otherwise pass off "evcc_garage_" as an installation of its own.
const CORE_SITE_FEATURES = SITE_FEATURES.filter(f => f.core);
export function installedPrefixes(hass) {
  const entities = hass?.entities || {};
  const found = new Set();
  for (const ent of Object.values(entities)) {
    if (ent?.platform !== "evcc_intg") continue;
    const prefix = sitePrefixOf(ent.entity_id);
    if (!prefix || found.has(prefix)) continue;
    if (CORE_SITE_FEATURES.some(f => entities[`${f.domain}.${prefix}${f.suffix}`]?.platform === "evcc_intg")) {
      found.add(prefix);
    }
  }
  return [...found];
}

// Which installation and loadpoint an entity belongs to. The card picker asks
// synchronously, so the registry-backed detection with its WebSocket call is
// out; `hass.entities` answers instead: it says whether the entity is ha-evcc's
// at all, and the installed prefixes narrow the cut between prefix and loadpoint
// name down to the ones that exist. Guessing the cut from the id alone would go
// wrong on every prefix with an underscore of its own ("my_evcc_" reads as
// prefix "my_" plus loadpoint "evcc_..."). The longest installed prefix the id
// starts with is tried first: with both "evcc_" and "evcc_home_" installed, an
// id under the longer one is far more likely to be its own than a loadpoint of
// the shorter one that happens to be called "home_...".
// Returns { prefix, loadpoint } with an empty loadpoint for a site entity, or
// null when the entity is not ha-evcc's or matches no known feature. What
// discoverEntities() files under meters (named PV, battery and grid meters,
// vehicle entities) is site data as well: no loadpoint, the site views fit.
export function locateEntity(hass, entityId) {
  if (hass?.entities?.[entityId]?.platform !== "evcc_intg") return null;
  if (!hass.states?.[entityId]) return null;
  const slug = entityId.slice(entityId.indexOf(".") + 1);

  const candidates = installedPrefixes(hass)
    .filter(prefix => slug.startsWith(prefix))
    .sort((a, b) => b.length - a.length);

  for (const prefix of candidates) {
    const { loadpoints, site, meters } = discoverEntities(hass, prefix);
    for (const [lp, ents] of Object.entries(loadpoints)) {
      if (Object.values(ents).includes(entityId)) return { prefix, loadpoint: lp };
    }
    if (Object.values(site).includes(entityId)) return { prefix, loadpoint: "" };
    for (const ents of Object.values(meters)) {
      if (Object.values(ents).includes(entityId)) return { prefix, loadpoint: "" };
    }
  }
  return null;
}

// ha-evcc 2026.8.8+: true when the loadpoint is disabled in the evcc config.
// Older integration versions never create the sensor, so this stays false.
export function isLoadpointDisabled(hass, ents) {
  return !!ents.disabled_in_config && isOn(hass, ents.disabled_in_config);
}

// The discovered loadpoints narrowed by the card's `loadpoints` option; without
// the option every discovered loadpoint is in.
export function selectLoadpoints(loadpoints, config) {
  const filter = loadpointFilter(config);
  if (!filter) return loadpoints;
  return Object.fromEntries(Object.entries(loadpoints).filter(([lp]) => filter.includes(lp)));
}

// Split a loadpoints map into enabled/disabled buckets (config-disabled ones).
export function partitionDisabledLoadpoints(hass, loadpoints) {
  const enabled = {};
  const disabled = {};
  for (const [name, ents] of Object.entries(loadpoints)) {
    if (isLoadpointDisabled(hass, ents)) disabled[name] = ents;
    else enabled[name] = ents;
  }
  return { enabled, disabled };
}

export function _discoverDeviceSources(site, prefix, primarySuffix, secondarySuffix) {
  const sources = [];
  for (let i = 0; i < 32; i++) {
    const key = `${prefix}_${i}_${primarySuffix}`;
    if (!site[key]) break;
    const entry = { key, idx: i };
    if (secondarySuffix) {
      const secKey = `${prefix}_${i}_${secondarySuffix}`;
      if (secondarySuffix === "soc") entry.socKey = secKey;
      else if (secondarySuffix === "energy") entry.energyKey = secKey;
    }
    sources.push(entry);
  }
  return sources;
}
