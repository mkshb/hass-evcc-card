import { stateVal, unitStr } from "./state.js";

// Decimal places implied by a slider step (0.005 → 3, 1 → 0).
export function stepDecimals(step) {
  const s = String(step);
  if (s.includes("e-")) return parseInt(s.split("e-")[1], 10) || 0;
  return (s.split(".")[1] || "").length;
}

// Round to `decimals` places and drop trailing zeros ("0.250" → "0.25").
export function fmtNum(v, decimals) {
  const n = Number(v);
  if (isNaN(n)) return "";
  return String(Number(n.toFixed(decimals)));
}

// evcc shows a price per kWh in the subunit of the currency where it has one,
// with one decimal: 21,3 ct/kWh, not 0,213 €/kWh (assets/js/mixins/formatter.ts,
// ENERGY_PRICE_IN_SUBUNIT). The card does the same everywhere it shows one.
const PRICE_SUBUNITS = {
  AUD: "c", BGN: "st", BRL: "¢", CAD: "¢", EUR: "ct", GBP: "p", ILS: "ag", NZD: "c",
  NOK: "øre", PLN: "gr", USD: "¢", DKK: "øre", SEK: "öre", ZAR: "c", TRY: "krş", BYN: "к.",
};
// ha-evcc reports evcc's currency code, only EUR as its symbol.
const CURRENCY_CODES = { "€": "EUR", "£": "GBP", "$": "USD" };

// How a price per kWh in `currency` reads: { factor, unit, decimals }. Without
// a subunit the value stays in the currency, with up to three decimals.
export function priceScale(currency, lang = "en") {
  const cur  = String(currency ?? "").trim();
  // Nothing to scale without a currency: the value stays as it is and carries
  // no unit at all, rather than a subunit it is not in (no tariff in the cache
  // and a sensor without a unit, see _statsCurrency).
  if (!cur) return { factor: 1, unit: "", decimals: 2 };
  const code = CURRENCY_CODES[cur] ?? cur.toUpperCase();
  // As in evcc: the Swiss Rappen is "Rp." in German, "ct." otherwise.
  const sub  = code === "CHF" ? (String(lang).startsWith("de") ? "Rp." : "ct.") : PRICE_SUBUNITS[code];
  return sub ? { factor: 100, unit: `${sub}/kWh`, decimals: 1 } : { factor: 1, unit: `${cur}/kWh`, decimals: 3 };
}

// The currency of a unit per kWh ("€/kWh" → "€"); null for any other unit, a
// CO₂ intensity (g/kWh) and a bare "/kWh" without a currency included.
export function priceCurrency(unit) {
  const m = /^\s*(.*?)\s*\/\s*kWh\s*$/i.exec(String(unit ?? ""));
  return m && m[1] && m[1] !== "g" ? m[1] : null;
}

// A price per kWh as the card shows it: "21,3 ct/kWh". `decimals` asks for
// more than the scale's (a slider step finer than a tenth of a cent), `unit:
// false` leaves the unit out, `unit: "short"` the "/kWh" where the label says
// it already ("Price/kWh 21,3 ct"). Empty for anything that is not a number.
// Not escaped: the unit carries the currency as ha-evcc reports it.
export function fmtPrice(v, currency, lang = "en", { decimals, unit = true } = {}) {
  const n = v === null || v === "" ? NaN : Number(v);
  if (!Number.isFinite(n)) return "";
  const s = priceScale(currency, lang);
  const d = Math.max(decimals ?? 0, s.decimals);
  const num = (n * s.factor).toLocaleString(lang, { minimumFractionDigits: s.factor > 1 ? d : 1, maximumFractionDigits: d });
  if (!unit) return num;
  const u = unit === "short" ? s.unit.replace(/\/kWh$/, "") : s.unit;
  return u ? `${num} ${u}` : num;
}

// Parse an evcc-sourced timestamp that may be an RFC3339 string OR a unix
// timestamp (seconds or ms). Mirrors ha-evcc 2026.7.0 dual-format handling
// (marq24/ha-evcc, commit b2f0957). Returns a Date, or null if unparseable.
// Used only for RAW evcc values (WS forecast/plan rates, session created/
// finished); HA-recorder buckets and device_class:timestamp sensor states are
// always ISO and keep using new Date() directly.
export function evccDate(v) {
  if (v == null) return null;
  if (typeof v === "number") {
    const ms = v < 1e12 ? v * 1000 : v; // unix seconds vs milliseconds
    const d = new Date(ms);
    return isNaN(d.getTime()) ? null : d;
  }
  if (typeof v === "string") {
    const t = v.trim();
    if (/^\d+$/.test(t)) return evccDate(Number(t)); // numeric string
    const d = new Date(t);
    return isNaN(d.getTime()) ? null : d;
  }
  return null;
}

// A duration in seconds as the card shows it everywhere: "41 min", "21 h 1 min",
// "2 d 3 h". Seconds only below a minute, a zero part is left out ("1 h").
// Empty for a value that is not a non-negative number.
export function fmtDuration(seconds) {
  const sec = seconds == null || seconds === "" ? NaN : Number(seconds);
  if (!Number.isFinite(sec) || sec < 0) return "";
  if (sec < 60) return `${Math.round(sec)} s`;
  const totalMin = Math.round(sec / 60);
  const d = Math.floor(totalMin / 1440);
  const h = Math.floor((totalMin % 1440) / 60);
  const m = totalMin % 60;
  if (d > 0) return h > 0 ? `${d} d ${h} h` : `${d} d`;
  if (h > 0) return m > 0 ? `${h} h ${m} min` : `${h} h`;
  return `${m} min`;
}

// A point in time as a short clock reading: "02:00" today, "Sa., 07:00" within
// the next days, "26.09., 07:00" from six days on, where a weekday would read
// like this week's. Empty for anything that is not a date.
export function fmtClock(iso, lang = "en") {
  if (!iso || iso === "unknown" || iso === "unavailable") return "";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return "";
  const midnight = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((midnight(d) - midnight(new Date())) / 86400000);
  const time = { hour: "2-digit", minute: "2-digit" };
  try {
    return d.toLocaleString(lang, days === 0 ? time
      : days > 0 && days < 6 ? { weekday: "short", ...time }
      : { day: "2-digit", month: "2-digit", ...time });
  } catch (e) {
    return "";
  }
}

// A point in time as "YYYY-MM-DD HH:MM:SS" on the clock of `timeZone`, the
// form ha-evcc's plan services take and read in HA's time zone. Without a
// usable zone, the clock of the browser.
export function wallTimeIn(date, timeZone) {
  const pad = n => String(n).padStart(2, "0");
  let p = null;
  if (timeZone) {
    try {
      p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
        timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", second: "2-digit",
      }).formatToParts(date).map(x => [x.type, x.value]));
    } catch (e) { p = null; }
  }
  if (!p) p = { year: date.getFullYear(), month: pad(date.getMonth() + 1), day: pad(date.getDate()),
                hour: pad(date.getHours()), minute: pad(date.getMinutes()), second: pad(date.getSeconds()) };
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second}`;
}

// A duration in seconds, whatever unit HA shows it in: a sensor with a native
// unit of seconds can still report days (suggested unit) or what the user chose.
// No unit counts as seconds.
export function durationSeconds(value, unit) {
  const u = String(unit ?? "").trim().toLowerCase();
  const factor = u.startsWith("d")   ? 86400
               : u.startsWith("h")   ? 3600
               : u.startsWith("min") ? 60
               : u.startsWith("ms")  ? 0.001
                                     : 1;
  return value * factor;
}

// A total of charging time: whole hours, below one hour the minutes.
export function fmtHours(seconds) {
  return seconds < 3600 ? fmtDuration(seconds) : `${Math.round(seconds / 3600)} h`;
}

export function fmtRemainingDuration(hass, entityId) {
  if (!entityId || !hass) return "";
  const raw = parseFloat(stateVal(hass, entityId));
  if (isNaN(raw) || raw <= 0) return "";
  const seconds = durationSeconds(raw, unitStr(hass, entityId));
  if (Math.round(seconds / 60) <= 0) return "";
  return fmtDuration(seconds);
}

export function fmtCountdownFromISO(iso) {
  if (!iso || iso === "unknown" || iso === "unavailable") return "";
  const target = Date.parse(iso);
  if (isNaN(target)) return "";
  const sec = Math.max(0, Math.round((target - Date.now()) / 1000));
  if (sec <= 0) return "";
  if (sec < 60) return `${sec}s`;
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")}`;
}

export function fmtCountdownFromTimestamp(hass, entityId) {
  if (!entityId || !hass) return "";
  return fmtCountdownFromISO(stateVal(hass, entityId));
}

export function socFillGradient(soc, minSoc, limitSoc) {
  const s   = Math.max(0.01, soc);
  const min = Math.max(0, minSoc  || 0);
  const lim = Math.min(100, limitSoc || 100);
  const amber = "var(--evcc-amber)", blue = "var(--evcc-blue)", green = "var(--evcc-green)";
  if (min <= 0 && lim >= 100) return blue;
  const stops = [];
  if (min > 0) {
    const minRel = Math.min((min / s) * 100, 100).toFixed(1);
    stops.push(`${amber} 0%`, `${amber} ${minRel}%`);
    if (s > min) stops.push(`${blue} ${minRel}%`);
  } else {
    stops.push(`${blue} 0%`);
  }
  if (lim < 100 && s > lim) {
    const limRel = Math.min((lim / s) * 100, 100).toFixed(1);
    stops.push(`${blue} ${limRel}%`, `${green} ${limRel}%`, `${green} 100%`);
  } else {
    stops.push(`${blue} 100%`);
  }
  return `linear-gradient(to right, ${stops.join(", ")})`;
}

export function socTrackBg(minSoc, limitSoc) {
  const min = Math.max(0, minSoc  || 0);
  const lim = Math.min(100, limitSoc || 100);
  const base = "var(--divider-color, #e5e7eb)";
  if (min <= 0 && lim >= 100) return base;
  const stops = [];
  if (min > 0) stops.push(`rgba(245,158,11,.13) 0%`, `rgba(245,158,11,.13) ${min}%`, `${base} ${min}%`);
  else         stops.push(`${base} 0%`);
  if (lim < 100) stops.push(`${base} ${lim}%`, `rgba(34,197,94,.13) ${lim}%`, `rgba(34,197,94,.13) 100%`);
  else           stops.push(`${base} 100%`);
  return `linear-gradient(to right, ${stops.join(", ")})`;
}
