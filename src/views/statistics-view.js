import { unitStr } from "../utils/state.js";
import { evccDate, fmtPrice, priceCurrency, fmtHours } from "../utils/format.js";
import { normalizeStatsPeriod, HA_EVCC_MIN_VERSION } from "../core/constants.js";
import { escHtml } from "../utils/html.js";

// Statistics from evcc_intg/sessions (EVCC-style header, stacked chart), the stats mode and the footer under site/grid/flow. Methods are mixed into EvccCard.prototype.

// The bars of the heating devices, one color each, in the order ha-evcc lists them.
const HEAT_COLORS = ["var(--primary-color)", "var(--warning-color, #ff9800)", "var(--info-color, #039be5)", "var(--error-color, #db4437)"];

// How often the stats mode looks whether its data is due (_statsScheduleRefresh).
const REFRESH = 60 * 1000;

export const statisticsView = {
  // ---- Sessions-based statistics (ha-evcc evcc_intg/sessions) -------------
  // The raw session list lets the card compute every period + KPI itself, so
  // the stats mode needs neither stat_* template sensors nor the HA recorder.
  // Gated on _hasCmd("sessions"); an ha-evcc older than HA_EVCC_MIN_VERSION
  // gets a note with the version it needs instead.

  _sessionDate(s) {
    const raw = s?.created || s?.finished;
    if (!raw) return null;
    return evccDate(raw);
  },

  // The locale of the chart labels: the configured language, else the one from
  // HA, else English, the reference locale, like every other text of the card.
  _statsLang() { return this._lang().split("-")[0]; },

  // Earliest/latest session date — bounds the month/year stepper.
  _sessionRange(sessions) {
    let min = null, max = null;
    for (const s of sessions) {
      const d = this._sessionDate(s);
      if (!d) continue;
      if (!min || d < min) min = d;
      if (!max || d > max) max = d;
    }
    return { min, max };
  },

  // Scope = the active stats window: month / year / total.
  _sessionInScope(d, scope) {
    if (scope.kind === "month") return d.getFullYear() === scope.year && d.getMonth() === scope.month;
    if (scope.kind === "year")  return d.getFullYear() === scope.year;
    return true; // total
  },

  _scopeKey(scope) {
    return scope.kind === "month" ? `m${scope.year}-${scope.month}`
         : scope.kind === "year"  ? `y${scope.year}` : "total";
  },

  // Active scope for the stats block, from the scope tab + stepper selection.
  // Until the user pages it is the most recent month/year present in the data
  // and moves on with it; `_statsRef` is that period, for the stepper.
  // `range` is the { min, max } of the data on screen, sessions or heating.
  _statsScopeObj(range) {
    const tab = this._statsScope ?? "month";
    if (tab === "total") return { kind: "total" };
    const ref = range?.max ?? new Date();
    this._statsRef = { year: ref.getFullYear(), month: ref.getMonth() };   // 0-based month index
    const year = this._statsYearSel ?? this._statsRef.year;
    if (tab === "year") return { kind: "year", year };
    return { kind: "month", year, month: this._statsMonthSel ?? this._statsRef.month };
  },

  // Footer scope (compact, no stepper): current month / current year / all.
  _footerScope() {
    const p = normalizeStatsPeriod(this._config.stats_period, "total");
    const now = new Date();
    if (p === "month") return { kind: "month", year: now.getFullYear(), month: now.getMonth() };
    if (p === "year")  return { kind: "year",  year: now.getFullYear() };
    return { kind: "total" };
  },

  // Currency symbol for session price values (the sessions response carries
  // none): from a tariff forecast another view of the card fetched anyway,
  // else from the unit of the grid tariff sensor ("€/kWh"), else none. Only
  // read from the cache: ha-evcc keeps every tariff kind it was asked for in
  // its refresh, so asking here would fetch the grid tariff from evcc for good.
  _statsCurrency() {
    const c = this._wsCache["forecast:grid"]?.result?.data?.currency
           ?? this._wsCache["forecast:planner"]?.result?.data?.currency;
    if (c) return c;
    return priceCurrency(unitStr(this._hass, `sensor.${this._getPrefix()}tariff_grid`)) ?? "";
  },

  // The note the statistics show without data: the ha-evcc that is too old
  // for the sessions API, or a sessions request that failed.
  _statsNoteText() {
    return this._haEvccTooOld()
      ? this._t("statsTooOld", { ver: HA_EVCC_MIN_VERSION })
      : this._t("statsUnavailable");
  },

  // --- chart metric and breakdown ------------------------------------------
  // A session field as a number; NaN where evcc reports none. Number(null) is
  // 0, which would count a session without a price as one that cost nothing.
  _sessionNum(v) { return v == null || v === "" ? NaN : Number(v); },

  // Share of a session's energy that came from the sun, 0 to 1.
  _solarFrac(s) {
    const sp = this._sessionNum(s.solarPercentage);
    return isFinite(sp) ? Math.max(0, Math.min(100, sp)) / 100 : 0;
  },

  // Per-session value for the selected metric: energy (kWh) | cost (currency) | co2 (kg).
  _metricVal(s, metric) {
    const e = this._sessionNum(s.chargedEnergy);
    if (metric === "cost") { const p = this._sessionNum(s.price); return isFinite(p) ? p : null; }
    if (metric === "co2")  { const c = this._sessionNum(s.co2PerKWh); return (isFinite(e) && isFinite(c)) ? e * c / 1000 : null; }
    return isFinite(e) ? e : null;
  },

  _metricFmt(metric, currency) {
    if (metric === "cost") return { unit: escHtml(currency || ""), axis: escHtml(currency || ""), fmt: v => v.toFixed(2) };
    if (metric === "co2")  return { unit: "kg", axis: "kg", fmt: v => v >= 10 ? String(Math.round(v)) : v.toFixed(2) };
    return { unit: "kWh", axis: "kWh", fmt: v => v >= 100 ? String(Math.round(v)) : v.toFixed(1) };
  },

  // The years with sessions, oldest first: the bars of the total scope.
  _sessionYears(sessions) {
    return [...new Set(sessions.map(s => { const d = this._sessionDate(s); return d ? d.getFullYear() : null; }).filter(v => v != null))].sort((a, b) => a - b);
  },

  // X-axis skeleton for the scope: bucket key per date + ordered bucket
  // descriptors. `years` are the years with data, oldest first, for the total.
  _scopeAxis(scope, years) {
    const lang = this._statsLang(), now = new Date();
    if (scope.kind === "month") {
      const days = new Date(scope.year, scope.month + 1, 0).getDate();
      const buckets = [];
      for (let day = 1; day <= days; day++) {
        const date = new Date(scope.year, scope.month, day);
        buckets.push({ key: day, tick: (day - 1) % 7 === 0,
          labelStr:  date.toLocaleDateString(lang, { day: "numeric" }),
          labelFull: date.toLocaleDateString(lang, { day: "numeric", month: "short" }),
          isCurrent: scope.year === now.getFullYear() && scope.month === now.getMonth() && day === now.getDate() });
      }
      return { keyOf: d => (d.getFullYear() === scope.year && d.getMonth() === scope.month) ? d.getDate() : null, buckets };
    }
    if (scope.kind === "year") {
      const last = scope.year === now.getFullYear() ? now.getMonth() : 11;
      const buckets = [];
      for (let m = 0; m <= last; m++) {
        const date = new Date(scope.year, m, 1);
        buckets.push({ key: m, tick: true,
          labelStr:  date.toLocaleDateString(lang, { month: "short" }),
          labelFull: date.toLocaleDateString(lang, { month: "long", year: "numeric" }),
          isCurrent: scope.year === now.getFullYear() && m === now.getMonth() });
      }
      return { keyOf: d => d.getFullYear() === scope.year ? d.getMonth() : null, buckets };
    }
    // total: yearly; if ≤1 year of data, fall back to that year's months
    if (years.length <= 1) return this._scopeAxis({ kind: "year", year: years.length ? years[0] : now.getFullYear() }, years);
    const buckets = years.map(y => ({ key: y, tick: true, labelStr: String(y), labelFull: String(y), isCurrent: y === now.getFullYear() }));
    return { keyOf: d => d.getFullYear(), buckets };
  },

  // The bars of the chart for the metric: energy splits into solar and grid,
  // cost and CO₂ are one total each (the solar part carries next to none).
  // Each bucket gets seg{seriesKey: value} and total.
  _sessionBuckets(sessions, scope, metric) {
    const axis = this._scopeAxis(scope, this._sessionYears(sessions));
    const pos = {};
    axis.buckets.forEach((b, i) => { pos[b.key] = i; b.solar = 0; b.total = 0; });
    for (const s of sessions) {
      const d = this._sessionDate(s); if (!d) continue;
      const bk = axis.keyOf(d); if (bk == null || !(bk in pos)) continue;
      const v = this._metricVal(s, metric); if (v == null) continue;
      const b = axis.buckets[pos[bk]];
      if (metric === "energy") b.solar += v * this._solarFrac(s);
      b.total += v;
    }
    for (const b of axis.buckets) b.seg = metric === "energy" ? { solar: b.solar, grid: b.total - b.solar } : { total: b.total };
    return axis.buckets;
  },

  // The scope split by vehicle or charge point, the largest first.
  _sessionBreakdown(sessions, scope, field) {
    const rows = {};
    for (const s of sessions) {
      const d = this._sessionDate(s);
      if (!d || !this._sessionInScope(d, scope)) continue;
      const name = s[field] || "—";
      const r = rows[name] ??= { name, kwh: 0, solar: 0, cost: 0, hasPrice: false, count: 0 };
      const e = this._sessionNum(s.chargedEnergy) || 0;
      r.kwh += e; r.solar += e * this._solarFrac(s); r.count++;
      const p = this._sessionNum(s.price);
      if (isFinite(p)) { r.cost += p; r.hasPrice = true; }
    }
    return Object.values(rows).sort((a, b) => b.kwh - a.kwh);
  },

  _computeSessionStats(sessions, scope) {
    let kwh = 0, solarKwh = 0, cost = 0, priceKwh = 0, co2wSum = 0, co2w = 0, saved = 0, seconds = 0;
    let hasSolar = false, hasPrice = false, hasCo2 = false, hasSaving = false, hasDuration = false, count = 0;
    const vehicles = new Set(), loadpoints = new Set();
    for (const s of sessions) {
      const d = this._sessionDate(s);
      if (!d || !this._sessionInScope(d, scope)) continue;
      const e = this._sessionNum(s.chargedEnergy) || 0;
      kwh += e; count++;
      vehicles.add(s.vehicle || "—"); loadpoints.add(s.loadpoint || "—");
      if (isFinite(this._sessionNum(s.solarPercentage))) { solarKwh += e * this._solarFrac(s); hasSolar = true; }
      const p = this._sessionNum(s.price);
      // Like evcc (Sessions.vue), the average price counts only the energy
      // of sessions that have a price.
      if (isFinite(p)) { cost += p; priceKwh += e; hasPrice = true; }
      // Saved: what the energy would have cost at the grid price evcc
      // compares against, minus what it cost. Sessions without that price
      // count with nothing.
      const ref = this._sessionNum(s.referencePricePerKWh);
      if (isFinite(p) && isFinite(ref) && ref > 0) { saved += e * ref - p; hasSaving = true; }
      const c = this._sessionNum(s.co2PerKWh);
      if (isFinite(c)) { co2wSum += e * c; co2w += e; hasCo2 = true; }
      // evcc reports the duration in nanoseconds.
      const ns = this._sessionNum(s.chargeDuration);
      if (isFinite(ns) && ns > 0) { seconds += ns / 1e9; hasDuration = true; }
    }

    return {
      kwh, solarKwh,
      solarPct:  (hasSolar && kwh > 0) ? solarKwh / kwh * 100 : null,
      avgPrice:  (hasPrice && priceKwh > 0) ? cost / priceKwh : null,
      totalCost: hasPrice ? cost : null,
      saved:     hasSaving ? saved : null,
      avgCo2:    (hasCo2 && co2w > 0) ? co2wSum / co2w : null,
      seconds:   hasDuration ? seconds : null,
      count, hasSolar, hasPrice, hasCo2, hasSaving,
      vehicles: vehicles.size, loadpoints: loadpoints.size,
    };
  },

  // The names of the loadpoints the config leaves out of the statistics
  // (stats_exclude_loadpoints): each configured loadpoint by its evcc title,
  // as the sessions name it, and by what was configured, both compared
  // without case. Null for none.
  _statsExcludedConfig() {
    const list = this._config?.stats_exclude_loadpoints;
    if (!Array.isArray(list) || !list.length) return null;
    const lps = this._cachedEntities?.loadpoints ?? {};
    const names = new Set();
    for (const lp of list) {
      names.add(String(lp).toLowerCase());
      if (lps[lp]) names.add(String(this._loadpointTitle(lp, lps[lp])).toLowerCase());
      if (this._lpTitleMap?.[lp]) names.add(String(this._lpTitleMap[lp]).toLowerCase());
    }
    return names;
  },

  // Whether the config leaves the loadpoint (slug) out of the statistics.
  _statsExcludesLp(id, ex = this._statsExcludedConfig()) {
    if (!ex) return false;
    return ex.has(String(id).toLowerCase()) || ex.has(String(this._lpTitleMap?.[id] ?? "").toLowerCase());
  },

  // The session names the charging statistics leave out: the configured
  // loadpoints and, while the heating view counts them, the heating ones.
  // Null for none.
  _statsExcluded() {
    const names = new Set(this._statsExcludedConfig() ?? []);
    if (this._statsHeatingOn()) for (const t of this._statsHeatingTitles()) names.add(t.toLowerCase());
    return names.size ? names : null;
  },

  _statsExcludedKey() { return [...(this._statsExcluded() ?? [])].sort().join("|"); },

  // The sessions the statistics count: all but those of excluded loadpoints.
  // Memoised per session list and exclusion, so the KPI memo below and the
  // chart see the same array on every render.
  _statsSessions(sessions) {
    const ex = this._statsExcluded();
    if (!ex) return sessions;
    const key = this._statsExcludedKey();
    const m = this._statsSessionsMemo;
    if (m && m.src === sessions && m.key === key) return m.out;
    const out = sessions.filter(s => !ex.has(String(s.loadpoint ?? "").toLowerCase()));
    this._statsSessionsMemo = { src: sessions, key, out };
    return out;
  },

  // KPI memo per (sessions cache timestamp, exclusion, scope); the footer reuses this.
  _sessionStats(sessions, scope) {
    const ts = this._wsCache["sessions::"]?.ts ?? 0;
    const ex = this._statsExcludedKey();
    const key = this._scopeKey(scope);
    if (!this._sessionStatsMemo || this._sessionStatsMemo.ts !== ts || this._sessionStatsMemo.ex !== ex) this._sessionStatsMemo = { ts, ex, byKey: {} };
    if (!this._sessionStatsMemo.byKey[key]) this._sessionStatsMemo.byKey[key] = this._computeSessionStats(sessions, scope);
    return this._sessionStatsMemo.byKey[key];
  },

  // Small pill tabs in a section head. `attr` names the data attribute the
  // listener reads; a single option needs no switch and renders nothing.
  _renderStatsTabs(attr, cur, defs) {
    if (defs.length < 2) return "";
    const btns = defs.map(d => `<button class="stats-period-tab${d.key === cur ? " active" : ""}" aria-pressed="${d.key === cur}" data-${attr}="${d.key}">${this._t(d.tKey)}</button>`).join("");
    return `<div class="stats-period-tabs stats-period-tabs--small">${btns}</div>`;
  },

  // Scope tabs (Month / Year / Total) as one segmented control. Reuses the
  // .stats-period-tab class and carries data-scope.
  _renderStatsScopeTabs() {
    const cur = this._statsScope ?? "month";
    const defs = [
      { key: "month", tKey: "statsPeriodMonth" },
      { key: "year",  tKey: "statsPeriodYear"  },
      { key: "total", tKey: "statsPeriodTotal" },
    ];
    const btns = defs.map(d =>
      `<button class="stats-period-tab${d.key === cur ? " active" : ""}" aria-pressed="${d.key === cur}" data-scope="${d.key}">${this._t(d.tKey)}</button>`
    ).join("");
    return `<div class="stats-scope">${btns}</div>`;
  },

  // One stepper for the selected period: "September 2026" in the month
  // scope, "2026" in the year scope, none for the total. It runs from the
  // first data (`range.min`) to the later of the last data and today.
  _renderStatsStepper(range, scope) {
    if (scope.kind === "total") return "";
    const lang = this._statsLang();
    const now = new Date();
    const { min, max } = range;
    const hi = max && max > now ? max : now;
    const lo = min ?? hi;
    const idx = (y, m) => y * 12 + m;
    let label, atStart, atEnd;
    if (scope.kind === "month") {
      label   = new Date(scope.year, scope.month, 1).toLocaleDateString(lang, { month: "long", year: "numeric" });
      atStart = idx(scope.year, scope.month) <= idx(lo.getFullYear(), lo.getMonth());
      atEnd   = idx(scope.year, scope.month) >= idx(hi.getFullYear(), hi.getMonth());
    } else {
      label   = String(scope.year);
      atStart = scope.year <= lo.getFullYear();
      atEnd   = scope.year >= hi.getFullYear();
    }
    return `
      <div class="stats-stepper">
        <button class="stats-step-btn" data-stats-step="prev" ${atStart ? "disabled" : ""} aria-label="${this._t("statsPrev")}">‹</button>
        <span class="stats-step-label">${escHtml(label)}</span>
        <button class="stats-step-btn" data-stats-step="next" ${atEnd ? "disabled" : ""} aria-label="${this._t("statsNext")}">›</button>
      </div>`;
  },

  // Bar chart of the sessions in the axis style of the battery chart: energy
  // stacked into solar and grid, cost and CO₂ as one bar. Stashes the data on
  // the instance so the tooltip handler can look a bar up by index.
  // `ownSeries` replaces the series of the metric (the heating devices).
  _renderSessionChart(buckets, metric, currency, ownSeries = null) {
    const series = ownSeries ?? (metric === "energy"
      ? [{ key: "solar", label: this._t("statsGroupSolar"), color: "var(--evcc-green)" },
         { key: "grid",  label: this._t("grid"),            color: "var(--primary-color)" }]
      : [{ key: "total", label: this._t(metric === "cost" ? "statsMetricCost" : "statsMetricCo2"), color: "var(--primary-color)" }]);
    this._statsChartData = { buckets, series, metric, currency };
    const mf = this._metricFmt(metric, currency);
    const W = 400, H = 120, ML = 26, MR = 4, MT = 12, MB = 18, CW = W - ML - MR, CH = H - MT - MB;
    const n = buckets.length || 1;
    const slot = CW / n, gap = Math.min(4, slot * 0.25), bw = slot - gap;
    // Below zero only where a bar is: costs at negative prices.
    const minVal = Math.min(...buckets.map(b => b.total || 0), 0);
    const maxVal = Math.max(...buckets.map(b => b.total || 0), minVal < 0 ? 0 : 0.1);
    const rawStep = (maxVal - minVal) / 3, stepBase = Math.pow(10, Math.floor(Math.log10(Math.max(rawStep, 0.001)))), stepF = rawStep / stepBase;
    const tickStep = (stepF <= 1 ? 1 : stepF <= 2 ? 2 : stepF <= 5 ? 5 : 10) * stepBase;
    const numTicks = Math.ceil(maxVal / tickStep), niceMax = tickStep * numTicks;
    const numBelow = Math.ceil(-minVal / tickStep) || 0, niceMin = -tickStep * numBelow;
    const y = v => MT + CH - (v - niceMin) / (niceMax - niceMin) * CH;
    const txt = (x, yy, anchor, s) => `<text x="${x}" y="${yy}" text-anchor="${anchor}" font-size="7" fill="var(--secondary-text-color,#888)">${s}</text>`;
    // A step below 1 (0.5, 0.2, 0.05 ...) needs as many decimals as it has,
    // or its lines would read the same; in the decimal mark of the language.
    const decimals = tickStep >= 1 ? 0 : Math.max(0, -Math.floor(Math.log10(tickStep) + 1e-9));
    const tickLabel = val => decimals === 0 ? Math.round(val)
      : val.toLocaleString(this._statsLang(), { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
    let grid = "";
    for (let i = -numBelow || 0; i <= numTicks; i++) {
      const val = i * tickStep;
      grid += `<line x1="${ML}" x2="${W - MR}" y1="${y(val)}" y2="${y(val)}" stroke="var(--divider-color,#444)" stroke-width="0.5"/>`
            + txt(ML - 4, y(val) + 3, "end", tickLabel(val));
    }
    grid += txt(ML - 4, MT - 5, "end", mf.axis);
    const bars = buckets.map((b, i) => {
      const x0 = ML + i * slot + gap / 2, cx = x0 + bw / 2;
      let acc = 0, bottom = y(0), segs = "";
      for (const s of series) {
        const val = b.seg[s.key] || 0;
        if (val < 0) segs += `<rect x="${x0.toFixed(1)}" y="${y(0).toFixed(1)}" width="${bw.toFixed(1)}" height="${(y(val) - y(0)).toFixed(1)}" fill="${s.color}"/>`;
        if (val <= 0) continue;
        acc += val;
        const top = y(acc);
        segs += `<rect x="${x0.toFixed(1)}" y="${top.toFixed(1)}" width="${bw.toFixed(1)}" height="${(bottom - top).toFixed(1)}" fill="${s.color}"/>`;
        bottom = top;
      }
      const label = b.tick ? txt(cx.toFixed(1), H - 6, "middle", b.labelStr) : "";
      const hit = `<rect class="evcc-bar" data-idx="${i}" x="${(ML + i * slot).toFixed(1)}" y="${MT}" width="${slot.toFixed(1)}" height="${CH}" fill="transparent"/>`;
      return segs + hit + label;
    }).join("");
    const legend = series.length > 1
      ? `<div class="stats-legend">${series.map(s => `<span class="sl-item"><span class="sl-dot" style="background:${s.color}"></span>${escHtml(s.label)}</span>`).join("")}</div>`
      : "";
    return `<div class="evcc-chart-wrap"><svg viewBox="0 0 ${W} ${H}" class="stats-chart-svg" role="img">${grid}${bars}</svg><div class="evcc-chart-tooltip" data-morph-keep hidden></div></div>${legend}`;
  },

  // The scope by vehicle or charge point: one row each with a bar split into
  // solar and grid, scaled to the largest row. Only where there is more than
  // one of them; the switch only where both have more than one.
  _renderStatsBreakdown(sessions, scope, k, cur) {
    const opts = [
      { key: "vehicle",   tKey: "statsGroupVehicle",   title: "statsByVehicle",   n: k.vehicles },
      { key: "loadpoint", tKey: "statsGroupLoadpoint", title: "statsByLoadpoint", n: k.loadpoints },
    ].filter(o => o.n > 1);
    if (!opts.length) return "";
    const sel = opts.find(o => o.key === this._statsGroup) ?? opts[0];
    const rows = this._sessionBreakdown(sessions, scope, sel.key);
    const max = Math.max(...rows.map(r => r.kwh), 0.1);
    const pct = v => `${(v / max * 100).toFixed(1)}%`;
    const kwh = v => `${v >= 100 ? Math.round(v) : v.toFixed(1)} kWh`;
    const body = rows.map(r => {
      const meta = [this._t("statsSessionCount", { n: r.count }), r.hasPrice ? `${r.cost.toFixed(2)} ${escHtml(cur)}`.trim() : ""].filter(Boolean).join(" · ");
      return `
        <div class="stats-group-row">
          <div class="stats-group-top">
            <span class="stats-group-name">${escHtml(r.name)}</span>
            <span class="stats-group-val">${kwh(r.kwh)} <span class="stats-group-meta">· ${meta}</span></span>
          </div>
          <div class="stats-group-bar"><span style="width:${pct(r.solar)};background:var(--evcc-green)"></span><span style="width:${pct(r.kwh - r.solar)};background:var(--primary-color)"></span></div>
        </div>`;
    }).join("");
    return `
      <div class="stats-section">
        <div class="stats-section-head">
          <span class="stats-section-title">${this._t(sel.title)}</span>
          ${this._renderStatsTabs("group", sel.key, opts)}
        </div>
        <div class="stats-groups">${body}</div>
      </div>`;
  },

  _renderStatsBlockSessions(sessions) {
    const range = this._sessionRange(sessions);
    const scope = this._statsScopeObj(range);
    const cur   = this._statsCurrency();
    const k     = this._sessionStats(sessions, scope);
    const money = v => `${v.toFixed(2)} ${escHtml(cur)}`.trim();
    const kwh   = v => v >= 100 ? String(Math.round(v)) : v.toFixed(1);

    const head = `
      <div class="lp-header">
        <span class="lp-name">${escHtml(this._config.title || this._t("statistics"))}</span>
        ${this._renderStatsStepper(range, scope)}
      </div>
      ${this._renderStatsTabsRow()}`;

    // Total, cost and what the solar energy and cheap hours saved; below it
    // the split into solar and grid.
    const side = [
      k.hasPrice  ? `<div class="stats-hero-stat"><span class="stats-lbl">${this._t("cost")}</span><span class="stats-hero-stat-val">${money(k.totalCost)}</span></div>` : "",
      k.hasSaving ? `<div class="stats-hero-stat"><span class="stats-lbl">${this._t("statsSaved")}</span><span class="stats-hero-stat-val stats-good">${money(k.saved)}</span></div>` : "",
    ].join("");
    const solarPct = k.solarPct != null ? Math.round(k.solarPct) : null;
    const split = k.hasSolar && k.kwh > 0 ? `
      <div class="stats-split" role="img" aria-label="${solarPct} % ${this._t("statsGroupSolar")}">
        <span style="width:${(k.solarKwh / k.kwh * 100).toFixed(1)}%;background:var(--evcc-green)"></span><span style="width:${((k.kwh - k.solarKwh) / k.kwh * 100).toFixed(1)}%;background:var(--primary-color)"></span>
      </div>
      <div class="stats-split-lbl">
        <span><b class="stats-good">${solarPct} % ${this._t("statsGroupSolar")}</b> · ${kwh(k.solarKwh)} kWh</span>
        <span><b class="stats-grid">${this._t("grid")}</b> · ${kwh(k.kwh - k.solarKwh)} kWh</span>
      </div>` : "";
    const hero = `
      <div class="stats-overview">
      <div class="stats-hero">
        <div class="stats-hero-main">
          <span class="stats-lbl">${this._t("statsTotalCharged")}</span>
          <span class="stats-hero-val">${kwh(k.kwh)}<small>kWh</small></span>
        </div>
        ${side ? `<div class="stats-hero-side">${side}</div>` : ""}
      </div>
      ${split}
      </div>`;

    if (!k.count) {
      return `<div class="stats">${head}${hero}<div class="stats-chart-loading">${this._t("statsNoSessions")}</div></div>`;
    }

    // The chart offers cost and CO₂ only where the sessions carry them.
    const metrics = [
      { key: "energy", tKey: "statsMetricEnergy" },
      k.hasPrice ? { key: "cost", tKey: "statsMetricCost" } : null,
      k.hasCo2   ? { key: "co2",  tKey: "statsMetricCo2"  } : null,
    ].filter(Boolean);
    const metric = metrics.some(m => m.key === this._statsMetric) ? this._statsMetric : "energy";
    const buckets = this._sessionBuckets(sessions, scope, metric);
    const chart = `
      <div class="stats-section">
        <div class="stats-section-head">
          <span class="stats-section-title">${this._t("statsHistory")}</span>
          ${this._renderStatsTabs("metric", metric, metrics)}
        </div>
        ${this._renderSessionChart(buckets, metric, cur)}
      </div>`;

    const item = (label, text) => `<div class="session-item"><span class="si-label">${label}</span><span class="si-value">${text}</span></div>`;
    const totals = [
      item(this._t("statsSessions"), k.count),
      k.seconds != null ? item(this._t("vehicleChargeDuration"), fmtHours(k.seconds)) : "",
      k.avgPrice != null ? item(this._t("statsAvgPrice"), escHtml(fmtPrice(k.avgPrice, cur, this._lang(), { unit: "short" }))) : "",
      k.avgCo2 != null ? item(this._t("statsAvgCo2"), `${k.avgCo2 >= 10 ? Math.round(k.avgCo2) : k.avgCo2.toFixed(1)} g/kWh`) : "",
    ].filter(Boolean);
    // Four do not fit in one row; two rows of two rather than one left alone.
    const footer = `
      <div class="session-block stats-totals">
        <div class="session-grid" style="grid-template-columns:repeat(${totals.length === 4 ? 2 : totals.length}, 1fr)">${totals.join("")}</div>
      </div>`;

    return `<div class="stats">${head}${hero}${chart}${this._renderStatsBreakdown(sessions, scope, k, cur)}${footer}</div>`;
  },

  // ---- Heating statistics (ha-evcc evcc_intg/energy_history) --------------
  // evcc creates a session for a heating device (an SG Ready heat pump, say)
  // only when it boosts it itself, the energy of its normal operation is only
  // in evcc's energy history (#224). The heating loadpoints therefore get a
  // view of their own, read from that history, and leave the charging view
  // (sessions) while it is there.

  // The evcc titles of the heating loadpoints the heating view shows: those
  // ha-evcc's loadpoint list marks as heating, but none the config leaves out.
  _statsHeatingTitles() {
    const ex = this._statsExcludedConfig();
    const out = [];
    for (const [id, heating] of Object.entries(this._lpHeatingMap ?? {})) {
      const title = this._lpTitleMap?.[id];
      if (heating && title && !this._statsExcludesLp(id, ex)) out.push(title);
    }
    return out;
  },

  // The heating view exists with an ha-evcc that serves the energy history
  // and at least one heating loadpoint to show.
  _statsHeatingOn() {
    return this._hasCmd("energy_history") && this._statsHeatingTitles().length > 0;
  },

  // Whether a loadpoint is left for the charging view. Without ha-evcc's
  // loadpoint list the card cannot tell, and keeps the charging view.
  _statsChargingOn() {
    const ids = Object.keys(this._lpHeatingMap ?? {});
    if (!ids.length) return true;
    const ex = this._statsExcludedConfig();
    return ids.some(id => !this._lpHeatingMap[id] && !this._statsExcludesLp(id, ex));
  },

  // The view on screen: charging or heating. Only one of them where only one
  // has loadpoints, else the one the switch picked, charging at first.
  _statsKindCur() {
    if (!this._statsHeatingOn()) return "charging";
    if (!this._statsChargingOn()) return "heating";
    return this._statsKind === "heating" ? "heating" : "charging";
  },

  // The switch between charging and heating, where both exist.
  _renderStatsKindTabs() {
    if (!this._statsHeatingOn() || !this._statsChargingOn()) return "";
    const cur = this._statsKindCur();
    const btns = [{ key: "charging", tKey: "statsKindCharging" }, { key: "heating", tKey: "statsKindHeating" }]
      .map(d => `<button class="stats-period-tab${d.key === cur ? " active" : ""}" aria-pressed="${d.key === cur}" data-stats-kind="${d.key}">${this._t(d.tKey)}</button>`).join("");
    return `<div class="stats-scope stats-kind">${btns}</div>`;
  },

  // The scope tabs, with the charging/heating switch next to them where it exists.
  _renderStatsTabsRow() {
    const kind = this._renderStatsKindTabs();
    return kind ? `<div class="stats-tabs-row">${this._renderStatsScopeTabs()}${kind}</div>` : this._renderStatsScopeTabs();
  },

  // RFC3339 of midnight UTC on the calendar day y-m-d (month 0-based, days
  // past the end of a month roll over as in Date).
  _statsIsoDay(y, m, d) {
    return new Date(Date.UTC(y, m, d)).toISOString().slice(0, 19) + "Z";
  },

  // The energy history the heating view reads: every month since evcc keeps
  // one (year and total scope, stepper range) or the days of one month. evcc
  // sums per day of its own time zone; a day of margin on each side keeps
  // every day of the month whole whatever the time zone of the browser, the
  // days outside the month are dropped when the series are read.
  _statsHeatHistory(scope) {
    return this._wsEnergyHistory(...this._statsHeatArgs(scope));
  },

  // from, to and aggregate of that request; the debug view reads the months by them.
  _statsHeatArgs(scope) {
    if (scope?.kind === "month") return [this._statsIsoDay(scope.year, scope.month, 0), this._statsIsoDay(scope.year, scope.month + 1, 2), "day"];
    return ["2000-01-01T00:00:00Z", this._statsIsoDay(new Date().getFullYear() + 1, 0, 2), "month"];
  },

  // The heating devices of an energy history answer, in the order of
  // _statsHeatingTitles: each with its slots as the calendar date evcc gives
  // them (read from the timestamp, not converted into the time zone of the
  // browser) and their energy in kWh. An evcc before 0.311 ignores the group
  // filter, so the group is checked here as well. Null while there is no answer.
  _heatSeries(res) {
    const list = res?.data?.series;
    if (!Array.isArray(list)) return null;
    const titles = this._statsHeatingTitles();
    const key = titles.join("\u001f");
    this._heatSeriesMemo ??= new WeakMap();
    const memo = this._heatSeriesMemo.get(list);
    if (memo && memo.key === key) return memo.out;
    const out = titles.map(title => {
      const s = list.find(x => x && x.group === "loadpoint" && x.title === title);
      const slots = [];
      for (const d of (Array.isArray(s?.data) ? s.data : [])) {
        const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(d?.start ?? ""));
        const kwh = Number(d?.energy);
        if (m && isFinite(kwh)) slots.push({ y: +m[1], m: +m[2] - 1, d: +m[3], kwh });
      }
      return { title, slots };
    });
    this._heatSeriesMemo.set(list, { key, out });
    return out;
  },

  // First and last month with heating energy, the bounds of the stepper.
  _heatRange(series) {
    let min = null, max = null;
    for (const s of series ?? []) for (const x of s.slots) {
      if (!(x.kwh > 0)) continue;
      const d = new Date(x.y, x.m, x.d);
      if (!min || d < min) min = d;
      if (!max || d > max) max = d;
    }
    return { min, max };
  },

  _renderStatsBlockHeating() {
    const months = this._heatSeries(this._statsHeatHistory(null));
    const range  = this._heatRange(months);
    const scope  = this._statsScopeObj(range);
    const res    = scope.kind === "month" ? this._statsHeatHistory(scope) : this._statsHeatHistory(null);
    const series = this._heatSeries(res);
    const kwh    = v => v >= 100 ? String(Math.round(v)) : v.toFixed(1);

    const head = `
      <div class="lp-header">
        <span class="lp-name">${escHtml(this._config.title || this._t("statistics"))}</span>
        ${this._renderStatsStepper(range, scope)}
      </div>
      ${this._renderStatsTabsRow()}`;
    // ha-evcc answers a request that failed in evcc with an empty list. So no
    // series at all is no answer, unless another one has them and shows none
    // for this period.
    const empty  = r => Array.isArray(r?.data?.series) && !r.data.series.length;
    const all    = this._statsHeatHistory(null);
    const inMonths = (months ?? []).some(s => s.slots.some(x => x.kwh > 0 && this._sessionInScope(new Date(x.y, x.m, x.d), scope)));
    const failed = empty(res) && (empty(all) || inMonths);
    if (!series || failed) {
      const note = res?.error || failed
        ? `<div class="stats-note">${escHtml(this._t("statsUnavailable"))}</div>`
        : `<div class="stats-chart-loading">…</div>`;
      return `<div class="stats">${head}${note}</div>`;
    }

    // The bars per day, month or year, stacked by device; the total per device.
    const years = [...new Set((months ?? []).flatMap(s => s.slots.filter(x => x.kwh > 0).map(x => x.y)))].sort((a, b) => a - b);
    const axis  = this._scopeAxis(scope, years);
    const pos   = {};
    axis.buckets.forEach((b, i) => { pos[b.key] = i; b.seg = {}; b.total = 0; });
    const own   = series.map((s, i) => ({ key: `h${i}`, label: s.title, color: HEAT_COLORS[i % HEAT_COLORS.length], kwh: 0 }));
    series.forEach((s, i) => {
      for (const x of s.slots) {
        const date = new Date(x.y, x.m, x.d);
        if (!this._sessionInScope(date, scope)) continue;
        own[i].kwh += x.kwh;
        const bk = axis.keyOf(date);
        if (bk == null || !(bk in pos)) continue;
        const b = axis.buckets[pos[bk]];
        b.seg[own[i].key] = (b.seg[own[i].key] || 0) + x.kwh;
        b.total += x.kwh;
      }
    });
    const total = own.reduce((a, s) => a + s.kwh, 0);

    const hero = `
      <div class="stats-overview">
        <div class="stats-hero">
          <div class="stats-hero-main">
            <span class="stats-lbl">${this._t("statsTotalHeated")}</span>
            <span class="stats-hero-val">${kwh(total)}<small>kWh</small></span>
          </div>
        </div>
      </div>`;
    if (!(total > 0)) {
      return `<div class="stats">${head}${hero}<div class="stats-chart-loading">${this._t("statsNoHeating")}</div></div>`;
    }

    const chart = `
      <div class="stats-section">
        <div class="stats-section-head">
          <span class="stats-section-title">${this._t("statsHistory")}</span>
        </div>
        ${this._renderSessionChart(axis.buckets, "energy", "", own)}
      </div>`;

    // More than one device: each with its share, the largest first.
    let devices = "";
    if (own.length > 1) {
      const max = Math.max(...own.map(s => s.kwh), 0.1);
      const rows = [...own].sort((a, b) => b.kwh - a.kwh).map(s => `
        <div class="stats-group-row">
          <div class="stats-group-top">
            <span class="stats-group-name">${escHtml(s.label)}</span>
            <span class="stats-group-val">${kwh(s.kwh)} kWh</span>
          </div>
          <div class="stats-group-bar"><span style="width:${(s.kwh / max * 100).toFixed(1)}%;background:${s.color}"></span></div>
        </div>`).join("");
      devices = `
      <div class="stats-section">
        <div class="stats-section-head">
          <span class="stats-section-title">${this._t("statsByDevice")}</span>
        </div>
        <div class="stats-groups">${rows}</div>
      </div>`;
    }

    return `<div class="stats">${head}${hero}${chart}${devices}</div>`;
  },

  _renderStatsFooterSessions(sessions) {
    const scope = this._footerScope();
    const k = this._sessionStats(sessions, scope);
    const cur = this._statsCurrency();
    const labelKey = scope.kind === "month" ? "statsPeriodMonth" : scope.kind === "year" ? "statsPeriodYear" : "statsPeriodTotal";
    const periodLabel = this._t(labelKey);
    const items = [
      `<span class="sf-item"><span class="sf-val">${Math.round(k.kwh)} kWh</span><span class="sf-lbl">${this._t("statsCharged")}</span></span>`,
      k.hasSolar ? `<span class="sf-item"><span class="sf-val" style="color:var(--evcc-green)">${Math.round(k.solarPct)} %</span><span class="sf-lbl">${this._t("statsSolarShare")}</span></span>` : "",
      k.avgPrice != null ? `<span class="sf-item"><span class="sf-val">${escHtml(fmtPrice(k.avgPrice, cur, this._lang(), { unit: "short" }))}</span><span class="sf-lbl">${this._t("statsAvgPrice")}</span></span>` : "",
    ].filter(Boolean);
    if (k.kwh <= 0) return "";
    return `<div class="stats-footer"><div class="sf-period">${periodLabel}</div><div class="sf-items">${items.join('<span class="sf-sep"></span>')}</div></div>`;
  },

  // The compact footer under site/grid/flow. Nothing while the data is on
  // its way; a note in its place on an ha-evcc without the sessions API.
  _renderStatsFooter() {
    if (normalizeStatsPeriod(this._config.stats_period, "total") === "none") return "";
    if (!this._hasCmd("sessions")) {
      return this._haEvccTooOld()
        ? `<div class="stats-footer"><div class="stats-note">${escHtml(this._statsNoteText())}</div></div>`
        : "";
    }
    const res = this._wsSessions();
    if (!res?.data || !Array.isArray(res.data.sessions)) return "";
    return this._renderStatsFooterSessions(this._statsSessions(res.data.sessions));
  },

  // The stats mode reads next to nothing from HA's states, so no update
  // renders it, and only a render fetches what is past its TTL. While the card
  // is on screen it renders every minute instead; connectedCallback picks that
  // up again after a detach. Nothing is asked for on a hidden page or without
  // a connection: a failed answer would replace the data on screen.
  _statsScheduleRefresh() {
    if (this._statsRefreshTimer || !this.isConnected || this._config.mode !== "stats") return;
    this._statsRefreshTimer = setTimeout(() => {
      this._statsRefreshTimer = null;
      this._statsScheduleRefresh();
      if (this._statsRefreshTimer && !document.hidden && this._hass?.connected !== false) this._render();
    }, this._statsRefreshMs ?? REFRESH);
  },

  // The stats mode, computed from the raw session list. While the capabilities
  // or the first sessions request are on their way it shows the header and a
  // placeholder, without the API or on an error the header and a note.
  _renderStatsBlock() {
    this._statsScheduleRefresh();
    if (this._statsKindCur() === "heating") return this._renderStatsBlockHeating();
    const res = this._hasCmd("sessions") ? this._wsSessions() : null;
    if (res?.data && Array.isArray(res.data.sessions)) {
      return this._renderStatsBlockSessions(this._statsSessions(res.data.sessions));
    }
    const head = `<div class="lp-header"><span class="lp-name">${escHtml(this._config.title || this._t("statistics"))}</span></div>`;
    const pending = this._hasCmd("sessions") ? !res : !this._capsLoaded;
    if (pending) {
      return `
          <div>
            ${head}
            ${this._renderStatsTabsRow()}
            <div class="stats-chart-loading">…</div>
          </div>`;
    }
    return `<div class="stats">${head}<div class="stats-note">${escHtml(this._statsNoteText())}</div></div>`;
  },

  // Listeners of the statistics: the scope, metric and group tabs, the period
  // stepper and the chart tooltip. Called by
  // _attachListeners() after every render.
  _attachStatsListeners() {
    this._fresh("button.stats-period-tab").forEach(btn => {
      btn.addEventListener("click", () => {
        if      (btn.dataset.scope)  this._statsScope  = btn.dataset.scope;
        else if (btn.dataset.statsKind) this._statsKind = btn.dataset.statsKind;
        else if (btn.dataset.metric) this._statsMetric = btn.dataset.metric;
        else if (btn.dataset.group)  this._statsGroup  = btn.dataset.group;
        this._render();
      });
    });

    // The period stepper (sessions stats path): a year in the year scope, a
    // month in the month scope, across the turn of the year.
    this._fresh("button[data-stats-step]").forEach(btn => {
      btn.addEventListener("click", () => {
        const dir = btn.dataset.statsStep === "next" ? 1 : -1;
        const ref  = this._statsRef;
        const year = this._statsYearSel ?? ref.year;
        const byYear = this._statsScope === "year";
        if (byYear) {
          this._statsYearSel = year + dir;
        } else {
          const m = (this._statsMonthSel ?? ref.month) + dir;
          this._statsYearSel  = year + Math.floor(m / 12);
          this._statsMonthSel = (m + 12) % 12;
        }
        // Back on the most recent period, the view follows the data again.
        if (this._statsYearSel === ref.year && (byYear || this._statsMonthSel === ref.month)) {
          this._statsYearSel = this._statsMonthSel = null;
        }
        this._render();
      });
    });

    const chartWrap = this._fresh(".evcc-chart-wrap")[0];
    if (chartWrap) {
      const tooltip = chartWrap.querySelector(".evcc-chart-tooltip");
      const dot = (color) => `<span class="ectt-dot" style="background:${color}"></span>`;
      const barKey = (bar) => "i" + bar.dataset.idx;
      const positionTooltip = (bar) => {
        const barRect  = bar.getBoundingClientRect();
        const wrapRect = chartWrap.getBoundingClientRect();
        const rawLeft  = barRect.left - wrapRect.left + barRect.width / 2;
        tooltip.hidden = false;
        const ttW  = tooltip.getBoundingClientRect().width;
        const left = Math.min(wrapRect.width - ttW / 2 - 4, Math.max(ttW / 2 + 4, rawLeft));
        tooltip.style.left = `${left}px`;
      };
      const showTooltip = (bar) => {
        // The stacked chart: look the bucket up by index.
        if (bar.dataset.idx == null || !this._statsChartData) { tooltip.hidden = true; return; }
        const { buckets, series, metric, currency } = this._statsChartData;
        const b = buckets[+bar.dataset.idx];
        if (!b || !b.total) { tooltip.hidden = true; return; }
        const mf = this._metricFmt(metric, currency);
        const row = (s, v) => `<div class="ectt-row">${dot(s.color)}<span class="ectt-name">${escHtml(s.label)}</span><span class="ectt-val">${mf.fmt(v)} ${mf.unit}</span></div>`;
        // A single series is the total already: one row, no summary line.
        const body = series.length > 1
          ? series.filter(s => (b.seg[s.key] || 0) > 0).map(s => row(s, b.seg[s.key])).join("") + `<div class="ectt-summary">${mf.fmt(b.total)} ${mf.unit} ${this._t("total")}</div>`
          : row(series[0], b.total);
        tooltip.innerHTML = `<div class="ectt-header">${escHtml(b.labelFull || b.labelStr)}</div>${body}`;
        positionTooltip(bar);
        tooltip.dataset.activeBar = barKey(bar);
      };
      // Only a mouse hovers. A tap reports a mouseover as well, right before its
      // click, which would then find the tooltip open and close it.
      chartWrap.addEventListener("pointerover", (e) => {
        const bar = e.pointerType !== "touch" && e.target.closest(".evcc-bar");
        if (bar) showTooltip(bar);
      });
      chartWrap.addEventListener("pointerout", (e) => {
        if (e.pointerType !== "touch" && e.target.closest(".evcc-bar")) tooltip.hidden = true;
      });
      chartWrap.addEventListener("click", (e) => {
        const bar = e.target.closest(".evcc-bar");
        if (bar) {
          const key = barKey(bar);
          if (!tooltip.hidden && tooltip.dataset.activeBar === key) {
            tooltip.hidden = true;
          } else {
            showTooltip(bar);
          }
        } else {
          tooltip.hidden = true;
        }
      });
    }
  },
};

// Statistics: tabs, footer, chart, tooltip and the note without data.
// Part of the card stylesheet, see src/styles.js.
export const statsCss = `
      .stats-period-tabs { display: flex; gap: 4px; flex-wrap: wrap; margin-bottom: 10px; }
      .stats-period-tab {
        padding: 2px 10px; border-radius: 999px;
        border: 1px solid var(--divider-color, #e5e7eb);
        background: transparent; color: var(--secondary-text-color);
        cursor: pointer; font-size: .72rem; font-weight: 600; transition: all .15s;
      }
      .stats-period-tab.active { background: var(--primary-color); color: #fff; border-color: var(--primary-color); }
      .stats-period-tabs--small .stats-period-tab { font-size: .65rem; padding: 1px 8px; }

      .stats-footer-wrap {
        border-top: 1px solid var(--divider-color, #333);
        margin-top: 12px; padding-top: 8px;
      }
      .stats-footer-wrap .stats-footer { border-top: none; margin-top: 6px; padding-top: 0; }

      .stats-footer {
        border-top: 1px solid var(--divider-color, #333);
        margin-top: 12px; padding-top: 10px;
      }
      .sf-period {
        font-size: .6rem; text-transform: uppercase; letter-spacing: .08em; font-weight: 700;
        color: var(--secondary-text-color); text-align: center; margin-bottom: 6px; opacity: 0.7;
      }
      .sf-items { display: flex; align-items: center; }
      .sf-item { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 2px; }
      .sf-val  { font-size: .82rem; font-weight: 700; }
      .sf-lbl  { font-size: .58rem; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: .06em; font-weight: 600; }
      .sf-sep  { width: 1px; height: 28px; background: var(--divider-color, #333); flex-shrink: 0; }

      .stats-stepper { display: flex; align-items: center; justify-content: center; }
      .stats-step-btn {
        border: 1px solid var(--divider-color, rgba(127,127,127,0.3)); background: transparent;
        color: var(--primary-text-color); border-radius: 8px; width: 26px; height: 24px; line-height: 1;
        font-size: 1rem; cursor: pointer; padding: 0;
      }
      .stats-step-btn:hover:not([disabled]) { background: var(--secondary-background-color, rgba(127,127,127,0.12)); }
      .stats-step-btn[disabled] { opacity: 0.35; cursor: default; }
      .stats-stepper { gap: 4px; }
      .stats-step-label { text-align: center; font-weight: 600; font-size: 0.85rem; white-space: nowrap; overflow: hidden; }
      .stats-step-label { min-width: 8.5em; }
      .stats-legend { display: flex; flex-wrap: wrap; justify-content: center; gap: 4px 12px; margin-top: 8px; font-size: 0.74rem; color: var(--secondary-text-color); }
      .sl-item { display: inline-flex; align-items: center; gap: 5px; }
      .sl-dot { width: 9px; height: 9px; border-radius: 2px; display: inline-block; }
      .evcc-chart-wrap { position: relative; }
      .evcc-chart-tooltip {
        position: absolute; top: 0; transform: translateX(-50%);
        background: var(--ha-card-background, var(--card-background-color, #1f2937));
        border-radius: 8px; padding: 8px 12px;
        font-size: 12px; line-height: 1.6; white-space: nowrap;
        pointer-events: none; z-index: 10;
        box-shadow: 0 4px 16px rgba(0,0,0,.35);
      }
      .ectt-header { font-weight: 700; margin-bottom: 4px; }
      .ectt-row { display: flex; align-items: center; gap: 6px; }
      .ectt-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }
      .ectt-name { flex: 1; color: var(--primary-text-color); }
      .ectt-val { font-weight: 600; margin-left: 12px; }
      .ectt-summary { margin-top: 6px; padding-top: 5px; border-top: 1px solid var(--divider-color, #374151); font-weight: 700; }
      .stats-note {
        padding: 8px 10px; border-radius: 6px; font-size: .78rem; line-height: 1.4;
        background: var(--secondary-background-color, rgba(0,0,0,.08)); color: var(--secondary-text-color);
      }
      .stats-chart-loading {
        height: 75px; display: flex; align-items: center; justify-content: center;
        color: var(--secondary-text-color); font-size: .75rem; opacity: .5;
      }
      .stats { display: flex; flex-direction: column; gap: 12px; }
      .stats .lp-header { margin-bottom: 0; }
      .stats-scope {
        display: inline-flex; align-self: flex-start; gap: 2px; padding: 2px;
        border: 1px solid var(--divider-color, #e5e7eb); border-radius: 999px;
      }
      .stats-scope .stats-period-tab { border: 0; padding: 2px 12px; }
      .stats-tabs-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
      .stats-tabs-row .stats-scope { align-self: auto; }
      .stats-overview { display: flex; flex-direction: column; gap: 6px; }
      .stats-hero { display: flex; align-items: flex-end; justify-content: space-between; gap: 6px 16px; flex-wrap: wrap; }
      .stats-hero-main, .stats-hero-stat { display: flex; flex-direction: column; gap: 2px; }
      .stats-hero-side { display: flex; gap: 18px; }
      .stats-lbl { font-size: .7rem; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: .05em; }
      .stats-hero-val { font-size: 1.9rem; font-weight: 700; line-height: 1; }
      .stats-hero-val small { font-size: .95rem; font-weight: 600; margin-left: 4px; }
      .stats-hero-stat-val { font-size: .95rem; font-weight: 600; white-space: nowrap; }
      .stats-good { color: var(--evcc-green); }
      .stats-grid { color: var(--primary-color); }
      .stats-split, .stats-group-bar { display: flex; overflow: hidden; background: var(--divider-color, #333); }
      .stats-split { height: 8px; border-radius: 4px; margin-top: 6px; }
      .stats-split span, .stats-group-bar span { display: block; height: 100%; }
      .stats-split-lbl { display: flex; justify-content: space-between; gap: 8px; font-size: .76rem; color: var(--secondary-text-color); }
      .stats-split-lbl b { font-weight: 600; }
      .stats-section { display: flex; flex-direction: column; gap: 8px; padding-top: 10px; border-top: 1px solid var(--divider-color, #333); }
      .stats-section-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 22px; }
      .stats-section-title { font-size: .82rem; font-weight: 600; }
      .stats-section .stats-period-tabs { margin-bottom: 0; }
      .stats-chart-svg { width: 100%; display: block; }
      .stats .stats-legend { justify-content: flex-start; margin-top: 0; font-size: .72rem; }
      .stats-groups { display: flex; flex-direction: column; gap: 10px; }
      .stats-group-top { display: flex; justify-content: space-between; gap: 8px; font-size: .82rem; }
      .stats-group-name { font-weight: 600; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .stats-group-val { font-weight: 600; white-space: nowrap; }
      .stats-group-meta { font-weight: 400; font-size: .74rem; color: var(--secondary-text-color); }
      .stats-group-bar { height: 6px; border-radius: 3px; margin-top: 4px; }
      .stats .session-block { margin-top: 0; }
      .stats-totals .session-grid { gap: 10px 16px; }
      .stats-totals .si-label { white-space: nowrap; }
`;
