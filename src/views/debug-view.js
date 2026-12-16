import { EVCC_CARD_VERSION, FEATURES, HA_EVCC_MIN_VERSION, MODE_REQUIRED } from "../core/constants.js";
import { discoverEntities, discoverVehicles, disabledCardEntities, installedPrefixes, isLoadpointDisabled } from "../core/entity-discovery.js";
import { escHtml } from "../utils/html.js";

// Config keys that hold loadpoint or vehicle names, masked in the debug report.
const LP_NAME_KEYS      = ["loadpoint", "loadpoints", "no_plan", "no_pv", "stats_exclude_loadpoints"];
const VEHICLE_NAME_KEYS = ["vehicle", "vehicles", "repeating_plan_vehicles"];

// Debug mode: expected entities, config dump, debug report. Methods are mixed into EvccCard.prototype.
export const debugView = {
  // The entities under the card's prefix, without those of a second
  // installation under a longer one ("evcc_demo_" next to "evcc_").
  _evccEntityCount(prefix) {
    const foreign = installedPrefixes(this._hass).filter(p => p.length > prefix.length && p.startsWith(prefix));
    return Object.keys(this._hass?.states || {}).filter(id => {
      const slug = id.split(".")[1];
      return slug?.startsWith(prefix) && !foreign.some(p => slug.startsWith(p));
    }).length;
  },

  _expectedLpSuffixes() {
    if (!this._cachedLpSuffixes) {
      this._cachedLpSuffixes = Array.from(new Set(FEATURES.filter(f => f.lp).map(f => f.suffix)));
    }
    return this._cachedLpSuffixes;
  },

  _expectedSiteSuffixes() {
    if (!this._cachedSiteSuffixes) {
      this._cachedSiteSuffixes = Array.from(new Set(FEATURES.filter(f => !f.lp).map(f => f.suffix)));
    }
    return this._cachedSiteSuffixes;
  },

  _coreLpSuffixes() {
    if (!this._cachedCoreLp) {
      this._cachedCoreLp = new Set(FEATURES.filter(f => f.lp && f.core).map(f => f.suffix));
    }
    return this._cachedCoreLp;
  },

  _coreSiteSuffixes() {
    if (!this._cachedCoreSite) {
      this._cachedCoreSite = new Set(FEATURES.filter(f => !f.lp && f.core).map(f => f.suffix));
    }
    return this._cachedCoreSite;
  },

  // Drops indexed features (pv_N_*, battery_N_*, charge_currents_N) from `suffixes`
  // when the previous index is also missing in `found`. So `pv_2_power` only
  // counts as "expected" if `pv_1_power` is present.
  _filterIndexedExpected(suffixes, found) {
    return suffixes.filter(s => {
      const mIdx = s.match(/^(pv|battery)_(\d+)_(.+)$/);
      if (mIdx) {
        const [, base, idxStr, stem] = mIdx;
        const idx = parseInt(idxStr, 10);
        if (idx === 0) return true;
        return found[`${base}_${idx-1}_${stem}`] != null;
      }
      const mCc = s.match(/^charge_currents_(\d+)$/);
      if (mCc) {
        const idx = parseInt(mCc[1], 10);
        if (idx === 0) return true;
        return found[`charge_currents_${idx-1}`] != null;
      }
      return true;
    });
  },

  // Splits a set of expected suffixes into { core, optional, missingCore, missingOpt }
  // relative to `found` (an object whose keys are the entity suffixes that exist).
  // Indexed features with N >= 1 (pv_2_*, battery_3_*, charge_currents_1, …) are
  // excluded from the missing-optional list because the actual count depends on
  // hardware (number of PV strings / batteries / phases) and is naturally variable.
  _splitCoreOptional(expected, found, coreSet) {
    const foundKeys   = new Set(Object.keys(found));
    const isIndexedHigh = s =>
      /^(pv|battery)_[1-9]\d*_/.test(s) || /^charge_currents_[1-9]\d*$/.test(s);
    const core        = expected.filter(s => coreSet.has(s));
    const opt         = expected.filter(s => !coreSet.has(s));
    const missingCore = core.filter(s => !foundKeys.has(s));
    const missingOpt  = opt.filter(s => !foundKeys.has(s) && !isIndexedHigh(s));
    const foundCore   = core.filter(s => foundKeys.has(s));
    const foundOpt    = opt.filter(s => foundKeys.has(s));
    return {
      core: core.length, foundCore: foundCore.length, missingCore,
      opt:  opt.length,  foundOpt:  foundOpt.length,  missingOpt,
    };
  },

  // The status of the entity each mode cannot do without (MODE_REQUIRED):
  // ok (with its state), unavailable, disabled, renamed (to `now`, found by
  // ha-evcc's unique_id) or missing. Disabled and renamed come from the
  // registry, which only an administrator can read: without it a missing one
  // may be either (`unsure`). The mode of the card the debug view was opened
  // from comes first.
  _requiredStatus() {
    const prefix = this._getPrefix();
    const from   = (this._debugReturn || this._config)?.mode;
    const modes  = Object.keys(MODE_REQUIRED).sort((a, b) => (b === from) - (a === from));
    return modes.flatMap(mode => MODE_REQUIRED[mode].map(req => {
      const [domain, suffix] = req.split(".");
      const id  = `${domain}.${prefix}${suffix}`;
      const st  = this._hass?.states?.[id];
      const now = this._renamedEntities?.[id];
      const status = st ? (st.state === "unavailable" ? "unavailable" : "ok")
        : this._disabledEntities.has(id) ? "disabled"
        : now ? "renamed" : "missing";
      return { mode, id, status, state: st?.state ?? null, now: now ?? null,
               unsure: status === "missing" && !this._registryRead };
    }));
  },

  // The masks of the debug report, one per name for the config and the
  // tables alike: loadpoints as lp_N in the order discovery finds them,
  // vehicles as vehicle_N (compared without case, as the card does). A name
  // the installation does not have gets the next number.
  // The energy history probe in one line: how many loadpoint series evcc
  // keeps and which heating devices the statistics find among them (names
  // left out of a masked report).
  _debugEnergyHistory(d, mask = false) {
    const list = Array.isArray(d?.series) ? d.series.filter(s => s?.group === "loadpoint") : [];
    const found = (this._heatSeries({ data: d }) ?? []).filter(s => s.slots.length).map(s => s.title);
    const heat = mask ? String(found.length) : (found.join(", ") || "none");
    return `${list.length} loadpoint series, heating: ${heat}`;
  },

  _debugMasks() {
    const prefix = this._getPrefix();
    const lps      = this._hass ? Object.keys(discoverEntities(this._hass, prefix).loadpoints) : [];
    const vehicles = this._hass ? Object.keys(discoverVehicles(this._hass, prefix)) : [];
    const masker = (names, tag, fold) => {
      const map = new Map(names.map((n, i) => [fold(n), `${tag}_${i + 1}`]));
      return n => {
        const k = fold(String(n));
        if (!map.has(k)) map.set(k, `${tag}_${map.size + 1}`);
        return map.get(k);
      };
    };
    return { lp: masker(lps, "lp", n => n), vehicle: masker(vehicles, "vehicle", n => n.toLowerCase()) };
  },

  _formatConfigYaml(cfg, maskNames = false) {
    if (!cfg || typeof cfg !== "object") return String(cfg ?? "—");
    const out = ["type: custom:evcc-card"];
    const masks = maskNames ? this._debugMasks() : null;
    // Names, and what can carry one: the entity ids of the vehicle's own
    // integration and the picture addresses (a domain, a file name).
    const names  = (val, mask) => Array.isArray(val) ? val.map(mask) : typeof val === "string" ? mask(val) : val;
    const entity = v => typeof v === "string" && v.includes(".") ? `${v.slice(0, v.indexOf("."))}.***` : v;
    const maskValue = (key, val) => {
      if (!maskNames) return val;
      if (key === "title") return "***";
      if (LP_NAME_KEYS.includes(key))      return names(val, masks.lp);
      if (VEHICLE_NAME_KEYS.includes(key)) return names(val, masks.vehicle);
      if (key.startsWith("vehicle_image") && typeof val === "string") return "***";
      if (key === "vehicle_entities" && val && typeof val === "object") {
        return Object.fromEntries(Object.entries(val).map(([role, v]) => [role, Array.isArray(v) ? v.map(entity) : entity(v)]));
      }
      return val;
    };
    for (const [k, raw] of Object.entries(cfg)) {
      if (k === "type") continue;
      const v = maskValue(k, raw);
      if (Array.isArray(v)) {
        if (v.length === 0) out.push(`${k}: []`);
        else out.push(`${k}:\n${v.map(item => `  - ${item}`).join("\n")}`);
      } else if (v != null && typeof v === "object") {
        out.push(`${k}: ${JSON.stringify(v)}`);
      } else {
        out.push(`${k}: ${v}`);
      }
    }
    return out.join("\n");
  },

  // The names discoverEntities() files under meters, without the vehicles:
  // their repeating plan switches end like loadpoint features, but a vehicle
  // is no orphan, the vehicle mode finds it (discoverVehicles).
  _orphanGroups(meters, prefix) {
    const vehicles = this._hass ? discoverVehicles(this._hass, prefix) : {};
    return Object.keys(meters || {}).filter(name => !vehicles[name]);
  },

  _renderDebugBlock(loadpoints, site, meters) {
    this._prefetchDebugProbes();
    const prefix    = this._getPrefix();
    const haVer     = this._hass?.config?.version || "?";
    const lang      = (this._config.language
      || (this._hass?.language ?? "en")).split("-")[0].toLowerCase();
    const cfgLang   = this._config.language || null;
    const ua        = (typeof navigator !== "undefined" ? navigator.userAgent : "—");
    const evccCount = this._evccEntityCount(prefix);

    const allLp   = this._expectedLpSuffixes();
    const allSite = this._expectedSiteSuffixes();
    const coreLp  = this._coreLpSuffixes();
    const coreSite = this._coreSiteSuffixes();

    const lpNames    = Object.keys(loadpoints || {});
    const meterNames = this._orphanGroups(meters, prefix);
    const loadedLocales = Object.keys(this._translations || {});

    const expectedSite = this._filterIndexedExpected(allSite, site || {});
    const siteSplit    = this._splitCoreOptional(expectedSite, site || {}, coreSite);

    const pill = (tone, text) => `<span class="debug-pill ${tone}">${text}</span>`;
    const escUa = escHtml(ua);

    const lpRows = lpNames.length === 0
      ? `<div class="debug-empty">—</div>`
      : `<ul class="debug-list">${lpNames.map(name => {
          const ents     = loadpoints[name];
          // Disabled in evcc's configuration, ha-evcc keeps only its marker:
          // nothing is missing, there is nothing to count.
          if (isLoadpointDisabled(this._hass, ents)) {
            return `
            <li>
              <div class="debug-list-head">
                <code>${escHtml(name)}</code>
                ${pill("info", this._t("debugLpDisabled"))}
              </div>
            </li>`;
          }
          const expected = this._filterIndexedExpected(allLp, ents);
          const split    = this._splitCoreOptional(expected, ents, coreLp);
          const coreTone = split.missingCore.length === 0 ? "ok" : "err";
          return `
            <li>
              <div class="debug-list-head">
                <code>${escHtml(name)}</code>
                ${pill(coreTone, `${this._t("debugCore")} ${split.foundCore}/${split.core}`)}
                ${pill("info", `${this._t("debugOptional")} ${split.foundOpt}/${split.opt}`)}
              </div>
              ${split.missingCore.length
                ? `<div class="debug-missing"><strong>${this._t("debugMissingCore")}:</strong> <code>${split.missingCore.join(", ")}</code></div>`
                : ""}
              ${split.missingOpt.length
                ? `<details class="debug-missing-opt" data-key="lp:${escHtml(name)}"${this._debugOpen?.has(`lp:${name}`) ? " open" : ""}><summary>${this._t("debugMissingOptional")} (${split.missingOpt.length})</summary><code>${split.missingOpt.slice(0, 20).join(", ")}${split.missingOpt.length > 20 ? `, +${split.missingOpt.length - 20}` : ""}</code></details>`
                : ""}
            </li>`;
        }).join("")}</ul>`;

    const meterRows = meterNames.length === 0
      ? `<div class="debug-empty">—</div>`
      : `<ul class="debug-list">${meterNames.map(name => {
          const count = Object.keys(meters[name]).length;
          return `<li>
            <div class="debug-list-head">
              <code>${escHtml(name)}</code>
              <span class="debug-count">${count} ${this._t("debugEntities")}</span>
              ${pill("warn", this._t("debugOrphan"))}
            </div>
            <div class="debug-missing">${this._t("debugOrphanHint")}</div>
          </li>`;
        }).join("")}</ul>`;

    const cfgSource = this._debugReturn || this._config;
    const cfgYaml = this._formatConfigYaml(cfgSource, this._debugMask === true);
    const cfgNote = this._debugFromEmpty && this._debugReturn
      ? `<div class="debug-cfg-note">${this._t("debugCfgFromEmptyState")}</div>`
      : "";

    return `
      <div class="debug">
        <div class="debug-header">
          <div class="debug-title">🐞 ${this._t("debugTitle")}</div>
          <div class="debug-actions">
            ${this._debugReturn ? `<button class="debug-back">← ${this._t("debugBack")}</button>` : ""}
            <button class="debug-copy-btn">${this._t("debugCopyReport")}</button>
            <label class="debug-mask">
              <input type="checkbox" class="debug-mask-toggle" ${this._debugMask ? "checked" : ""}/>
              ${this._t("debugMaskNames")}
            </label>
          </div>
          <div class="debug-toast${this._debugCopy?.msg ? ` ${this._debugCopy.tone}` : ""}"${this._debugCopy?.msg ? "" : " hidden"}>${escHtml(this._debugCopy?.msg ?? "")}</div>
        </div>
        ${this._debugCopy?.md ? `<textarea class="debug-fallback-ta" readonly>${escHtml(this._debugCopy.md)}</textarea>` : ""}
${this._renderDisabledSection()}

        <div class="debug-section">
          <div class="debug-section-title">${this._t("debugVersions")}</div>
          <ul class="debug-kv">
            <li><strong>Card:</strong> <code>${EVCC_CARD_VERSION}</code></li>
            <li><strong>Home Assistant:</strong> <code>${escHtml(haVer)}</code></li>
            <li><strong>Browser:</strong> <code>${escUa}</code></li>
            <li><strong>Language:</strong> <code>${escHtml(lang)}</code>${cfgLang ? ` (configured: <code>${escHtml(cfgLang)}</code>)` : ""}</li>
          </ul>
        </div>

        <div class="debug-section">
          <div class="debug-section-title">${this._t("debugIntegration")}</div>
          <ul class="debug-kv">
            <li><strong>${this._t("debugEvccEntities")}:</strong> ${evccCount} ${evccCount > 0 ? pill("ok", "OK") : pill("err", "0")}</li>
            <li><strong>${this._t("debugPrefixAuto")}:</strong> <code>${escHtml(this._detectedPrefix || "—")}</code></li>
            <li><strong>${this._t("debugPrefixCfg")}:</strong> <code>${escHtml(this._config.prefix || "—")}</code></li>
          </ul>
          ${evccCount === 0 ? `<div class="debug-warn-box">${this._t("debugNoIntg")}</div>` : ""}
        </div>

        <div class="debug-section" id="debug-required">
          <div class="debug-section-title">${this._t("debugRequired")}</div>
          <ul class="debug-kv">
            ${this._requiredStatus().map(r => {
              const tone = r.status === "ok" ? "ok" : r.status === "unavailable" ? "warn" : "err";
              const hint = r.status === "renamed" ? this._t("debugReqRenamedHint", { now: `<code>${escHtml(r.now)}</code>`, id: `<code>${escHtml(r.id)}</code>` })
                : r.status === "disabled" ? this._t("debugReqDisabledHint")
                : r.status === "missing" ? this._t(r.unsure ? "debugReqMissingNoAdmin" : "debugReqMissingHint") : "";
              return `<li data-mode="${escHtml(r.mode)}" data-status="${r.status}"><strong>${escHtml(r.mode)}:</strong> <code>${escHtml(r.id)}</code>
                ${pill(tone, this._t(`debugReq_${r.status}`))}${r.status === "ok" ? ` <code>${escHtml(r.state)}</code>` : ""}
                ${hint ? `<div class="debug-missing">${hint}</div>` : ""}</li>`;
            }).join("")}
          </ul>
        </div>

        <div class="debug-section">
          <div class="debug-section-title">WebSocket API</div>
          <ul class="debug-kv">
            <li><strong>Config entry id:</strong> <code>${escHtml(this._entryId || "—")}</code></li>
            ${!this._capsLoaded
              ? `<li><em>Probing capabilities…</em></li>`
              : !this._caps || this._caps.commands.length === 0
                ? `<li>${pill("err", "not supported")} <em>(ha-evcc older than ${HA_EVCC_MIN_VERSION}, the card needs ${HA_EVCC_MIN_VERSION} or newer)</em></li>`
                : (() => {
                    const items = [];
                    items.push(`<li><strong>Integration version:</strong> <code>${escHtml(this._caps.version ?? "—")}</code>${this._haEvccTooOld() ? ` ${pill("err", "too old")} <em>(the card needs ${HA_EVCC_MIN_VERSION} or newer)</em>` : ""}</li>`);
                    items.push(`<li><strong>Commands:</strong> ${this._caps.commands.map(c => `<code>${escHtml(c)}</code>`).join(", ")}</li>`);
                    const lpMap = Object.entries(this._lpIndexMap || {});
                    items.push(`<li><strong>Loadpoint index map:</strong> ${lpMap.length ? lpMap.map(([id, i]) => `<code>${escHtml(id)}=${i}</code>`).join(", ") : `${pill("err", "missing")} <em>(no plan preview and no plan in kWh without it)</em>`}</li>`);
                    // Show cached probe results (prefetched by _prefetchDebugProbes).
                    const fmtProbe = (label, cacheKey, fmt) => {
                      const c = this._wsCache[cacheKey];
                      if (!c) return `<li><strong>${label}:</strong> <em>loading…</em></li>`;
                      if (c.result.error) return `<li><strong>${label}:</strong> ${pill("err", "error")} <code>${escHtml(c.result.error)}</code></li>`;
                      return `<li><strong>${label}:</strong> ${fmt(c.result.data)}</li>`;
                    };
                    if (this._hasCmd("forecast"))
                      items.push(fmtProbe("forecast (grid)", "forecast:grid",
                        d => `${Array.isArray(d?.rates) ? d.rates.length : 0} rates${d?.unit ? ` (${escHtml(d.unit)})` : ""}`));
                    if (this._hasCmd("sessions"))
                      items.push(fmtProbe("sessions", "sessions::",
                        d => `${Array.isArray(d?.sessions) ? d.sessions.length : 0} sessions`));
                    if (this._hasCmd("energy_history"))
                      items.push(fmtProbe("energy history", this._energyHistoryKey(...this._statsHeatArgs(null)),
                        d => escHtml(this._debugEnergyHistory(d))));
                    return items.join("\n");
                  })()
            }
          </ul>
        </div>

        <div class="debug-section">
          <div class="debug-section-title">${this._t("debugLoadpoints")} (${lpNames.length})</div>
          ${lpRows}
        </div>

        <div class="debug-section">
          <div class="debug-section-title">${this._t("debugSiteFeatures")}</div>
          <div class="debug-list-head" style="margin-bottom:6px">
            ${pill(siteSplit.missingCore.length === 0 ? "ok" : "err", `${this._t("debugCore")} ${siteSplit.foundCore}/${siteSplit.core}`)}
            ${pill("info", `${this._t("debugOptional")} ${siteSplit.foundOpt}/${siteSplit.opt}`)}
          </div>
          ${siteSplit.missingCore.length ? `<div class="debug-suffix-list debug-missing"><strong>${this._t("debugMissingCore")}:</strong> <code>${siteSplit.missingCore.join(", ")}</code></div>` : ""}
          ${siteSplit.missingOpt.length ? `<details class="debug-missing-opt" data-key="site"${this._debugOpen?.has("site") ? " open" : ""}><summary>${this._t("debugMissingOptional")} (${siteSplit.missingOpt.length})</summary><code>${siteSplit.missingOpt.slice(0, 24).join(", ")}${siteSplit.missingOpt.length > 24 ? `, +${siteSplit.missingOpt.length - 24}` : ""}</code></details>` : ""}
        </div>

        <div class="debug-section">
          <div class="debug-section-title">${this._t("debugMeters")} (${meterNames.length})</div>
          ${meterRows}
        </div>

        <div class="debug-section">
          <div class="debug-section-title">${this._t("debugCardConfig")}</div>
          ${cfgNote}
          <pre class="debug-yaml">${escHtml(cfgYaml)}</pre>
        </div>

        <div class="debug-section">
          <div class="debug-section-title">${this._t("debugTranslations")}</div>
          <ul class="debug-kv">
            <li><strong>${this._t("debugLoaded")}:</strong> <code>${escHtml(loadedLocales.join(", ")) || "—"}</code></li>
          </ul>
        </div>
      </div>
    `;
  },

  _buildDebugReport(maskNames = false) {
    const prefix    = this._getPrefix();
    const haVer     = this._hass?.config?.version || "?";
    const lang      = (this._config.language
      || (this._hass?.language ?? "en")).split("-")[0].toLowerCase();
    const cfgLang   = this._config.language || null;
    const ua        = (typeof navigator !== "undefined" ? navigator.userAgent : "—").slice(0, 300);
    const evccCount = this._evccEntityCount(prefix);

    const { loadpoints, site, meters } = discoverEntities(this._hass, prefix);

    const allLp    = this._expectedLpSuffixes();
    const allSite  = this._expectedSiteSuffixes();
    const coreLp   = this._coreLpSuffixes();
    const coreSite = this._coreSiteSuffixes();

    const lpNames    = Object.keys(loadpoints);
    const meterNames = this._orphanGroups(meters, prefix);
    const meterMask = Object.fromEntries(meterNames.map((n, i) => [n, `meter_${i+1}`]));
    const masks     = this._debugMasks();
    const dispLp    = n => maskNames ? masks.lp(n) : n;
    const dispMeter = n => maskNames ? meterMask[n] : n;

    const expectedSite = this._filterIndexedExpected(allSite, site);
    const siteSplit    = this._splitCoreOptional(expectedSite, site, coreSite);
    const loadedLocales = Object.keys(this._translations || {});

    const fmtList = (arr, max = 12) =>
      arr.length === 0 ? "—"
        : arr.slice(0, max).join(", ") + (arr.length > max ? `, +${arr.length - max}` : "");

    const out = [];
    out.push(`<details><summary>EVCC Card Debug Report (auto-generated)</summary>`);
    out.push(``);
    out.push(`**Versions**`);
    out.push(`- Card: ${EVCC_CARD_VERSION}`);
    out.push(`- Home Assistant: ${haVer}`);
    out.push(`- Browser: ${ua}`);
    out.push(`- Language: ${lang}${cfgLang ? ` (configured: ${cfgLang})` : ""}`);
    out.push(``);
    out.push(`**Integration**`);
    out.push(`- evcc entity IDs (\`${prefix}*\`): ${evccCount}`);
    out.push(`- Prefix detected: ${this._detectedPrefix ? `\`${this._detectedPrefix}\`` : "*(none)*"}`);
    out.push(`- Prefix configured: ${this._config.prefix ? `\`${this._config.prefix}\`` : "*(none)*"}`);
    out.push(``);
    out.push(`**Required entities per mode**`);
    for (const r of this._requiredStatus()) {
      const what = r.status === "ok" ? `found (\`${r.state}\`)`
        : r.status === "unavailable" ? "**unavailable**"
        : r.status === "disabled" ? "**disabled** in the entity registry"
        : r.status === "renamed" ? `**renamed** to \`${maskNames ? `${r.now.slice(0, r.now.indexOf("."))}.…` : r.now}\` (the card looks for the id ha-evcc created)`
        : `**missing**${r.unsure ? " *(registry not readable without an administrator: may also be disabled or renamed)*" : " (not in the entity registry)"}`;
      out.push(`- \`${r.mode}\`: \`${r.id}\` ${what}`);
    }
    out.push(``);

    // ── WebSocket data API (evcc_intg/forecast|sessions|plan_preview) ──
    out.push(`**WebSocket API**`);
    out.push(`- Config entry id: ${this._entryId ? `\`${this._entryId}\`` : "*(not found)*"}`);
    if (!this._capsLoaded) {
      out.push(`- Capabilities: *(probing…)*`);
    } else if (!this._caps || this._caps.commands.length === 0) {
      out.push(`- Capabilities: *not supported (ha-evcc older than ${HA_EVCC_MIN_VERSION}, the card needs ${HA_EVCC_MIN_VERSION} or newer)*`);
    } else {
      out.push(`- Integration version: \`${this._caps.version ?? "—"}\`${this._haEvccTooOld() ? ` **too old** (the card needs ${HA_EVCC_MIN_VERSION} or newer)` : ""}`);
      out.push(`- Commands: ${this._caps.commands.map(c => `\`${c}\``).join(", ")}`);
      const lpMap = Object.entries(this._lpIndexMap || {});
      out.push(`- Loadpoint index map: ${lpMap.length ? lpMap.map(([id, i]) => `\`${dispLp(id) ?? (maskNames ? "lp_?" : id)}=${i}\``).join(", ") : "**missing**"}`);

      // Live probes — read from cache (populated by visual debug block render).
      // Show prefetched probe results (cached by _prefetchDebugProbes).
      const probe = (label, cacheKey, fmt) => {
        const c = this._wsCache[cacheKey];
        if (!c) { out.push(`- ${label}: *(not fetched)*`); return; }
        if (c.result.error) { out.push(`- ${label}: **error** \`${c.result.error}\``); return; }
        out.push(`- ${label}: ${fmt(c.result.data)}`);
      };
      if (this._hasCmd("forecast"))
        probe("forecast (grid)", "forecast:grid",
          d => `${Array.isArray(d?.rates) ? d.rates.length : 0} rates${d?.unit ? ` (${d.unit})` : ""}`);
      if (this._hasCmd("sessions"))
        probe("sessions", "sessions::",
          d => `${Array.isArray(d?.sessions) ? d.sessions.length : 0} sessions`);
      if (this._hasCmd("energy_history"))
        probe("energy history", this._energyHistoryKey(...this._statsHeatArgs(null)),
          d => this._debugEnergyHistory(d, maskNames));
    }
    out.push(``);

    out.push(`**Loadpoints** (${lpNames.length})`);
    if (lpNames.length === 0) {
      out.push(`*(none detected)*`);
    } else {
      out.push(`| Name | Core | Optional | Missing core | Missing optional |`);
      out.push(`|---|---|---|---|---|`);
      for (const name of lpNames) {
        const ents     = loadpoints[name];
        if (isLoadpointDisabled(this._hass, ents)) {
          out.push(`| \`${dispLp(name)}\` | disabled in evcc | | | |`);
          continue;
        }
        const expected = this._filterIndexedExpected(allLp, ents);
        const sp       = this._splitCoreOptional(expected, ents, coreLp);
        const coreMark = sp.missingCore.length === 0 ? "✓" : "✗";
        out.push(`| \`${dispLp(name)}\` | ${sp.foundCore}/${sp.core} ${coreMark} | ${sp.foundOpt}/${sp.opt} | ${fmtList(sp.missingCore, 10)} | ${fmtList(sp.missingOpt, 10)} |`);
      }
    }
    out.push(``);
    out.push(`**Site features** — Core ${siteSplit.foundCore}/${siteSplit.core} ${siteSplit.missingCore.length === 0 ? "✓" : "✗"} · Optional ${siteSplit.foundOpt}/${siteSplit.opt}`);
    if (siteSplit.missingCore.length) out.push(`- Missing core: \`${siteSplit.missingCore.join(", ")}\``);
    if (siteSplit.missingOpt.length)  out.push(`- Missing optional: \`${fmtList(siteSplit.missingOpt, 24)}\``);
    out.push(``);
    out.push(`**Meters / orphan groups** (${meterNames.length})`);
    if (meterNames.length === 0) {
      out.push(`*(none)*`);
    } else {
      for (const name of meterNames) {
        const count = Object.keys(meters[name]).length;
        out.push(`- \`${dispMeter(name)}\` — ${count} entities (no \`charge_power\`)`);
      }
    }
    out.push(``);
    // By feature, not by id: the ids carry loadpoint and vehicle names.
    const disabled = disabledCardEntities(this._hass, [...this._disabledEntities], prefix, { vehicle: this._vehicleSensorsOwner() });
    out.push(`**Disabled entities the card uses** (${disabled.length})`);
    if (disabled.length === 0) out.push(`*(none)*`);
    const byFeature = {};
    for (const e of disabled) {
      const key = `${e.id.slice(0, e.id.indexOf("."))}.${e.suffix}${e.need ? " (needed)" : ""}`;
      byFeature[key] = (byFeature[key] || 0) + 1;
    }
    for (const [key, n] of Object.entries(byFeature)) out.push(`- \`${key}\`${n > 1 ? ` ×${n}` : ""}`);
    out.push(``);
    out.push(`**Card configuration**${this._debugFromEmpty && this._debugReturn ? " *(restored from empty state)*" : ""}`);
    out.push("```yaml");
    out.push(this._formatConfigYaml(this._debugReturn || this._config, maskNames));
    out.push("```");
    out.push(``);
    out.push(`**Translations**`);
    out.push(`- Loaded: ${loadedLocales.join(", ") || "—"}`);
    out.push(``);
    out.push(`</details>`);
    return out.join("\n");
  },

  // Listeners of the debug view: the report copy button and the mask toggle.
  // Called by _attachListeners() after every render.
  _attachDebugListeners() {
    // Which lists of missing optional entities are open: card state the
    // template renders (morph.js drops an `open` the markup does not carry),
    // kept by their key so an open one stays with its loadpoint.
    this._fresh("details.debug-missing-opt[data-key]").forEach(el => {
      el.addEventListener("toggle", () => {
        this._debugOpen ??= new Set();
        if (el.open) this._debugOpen.add(el.dataset.key); else this._debugOpen.delete(el.dataset.key);
      });
    });
    const copyBtn = this._fresh(".debug-copy-btn")[0];
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        // Note and fallback field are card state the template renders
        // (morph.js leaves nothing the card wrote itself), so a render in
        // between keeps them. Without a clipboard (HA over http) the report
        // stays in a field to copy by hand until a copy works or the debug
        // view is left; the mask toggle builds it anew.
        const showToast = (msg, tone = "ok", md = this._debugCopy?.md ?? null) => {
          this._debugCopy = { msg, tone, md };
          clearTimeout(this._debugToastTimer);
          this._debugToastTimer = setTimeout(() => {
            if (this._debugCopy) this._debugCopy.msg = null;
            // A card Lovelace has taken off the page renders on its return.
            if (this.isConnected) this._render(); else this._lastRenderKey = null;
          }, 3000);
          this._lastRenderKey = null; this._render();
        };
        let md;
        try {
          md = this._buildDebugReport(this._debugMask === true);
        } catch (e) {
          console.error("[evcc-card] _buildDebugReport crashed:", e);
          showToast("Report build failed: " + (e?.message || e), "err");
          return;
        }
        try {
          await navigator.clipboard.writeText(md);
          showToast(this._t("debugCopied"), "ok", null);
        } catch (e) {
          showToast(this._t("debugCopyFailed"), "err", md);
          const ta = this.shadowRoot.querySelector(".debug-fallback-ta");
          ta?.focus();
          ta?.select();
        }
      });
    }

    const maskTog = this._fresh(".debug-mask-toggle")[0];
    if (maskTog) {
      maskTog.addEventListener("change", () => {
        this._debugMask = maskTog.checked;
        if (this._debugCopy?.md) {
          try { this._debugCopy.md = this._buildDebugReport(this._debugMask === true); }
          catch (e) { this._debugCopy.md = null; }
        }
        this._lastRenderKey = null;
        this._render();
      });
    }
  },
};

// Debug mode.
// Part of the card stylesheet, see src/styles.js.
export const debugCss = `
      .debug { font-size: .85rem; color: var(--primary-text-color); }
      .debug code { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); padding: 1px 5px; border-radius: 4px; font-size: .78rem; word-break: break-word; }
      .debug-header {
        display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
        padding-bottom: 10px; margin-bottom: 10px;
        border-bottom: 1px solid var(--divider-color, #4b5563);
      }
      .debug-title { font-size: 1rem; font-weight: 600; flex: 1; }
      .debug-actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
      .debug-copy-btn {
        background: var(--primary-color); color: var(--text-primary-color, white);
        border: none; border-radius: 6px; padding: 6px 14px; cursor: pointer;
        font: inherit; font-weight: 600;
      }
      .debug-copy-btn:hover { filter: brightness(1.1); }
      .debug-mask { display: inline-flex; align-items: center; gap: 6px; font-size: .8rem; color: var(--secondary-text-color); cursor: pointer; }
      .debug-mask input { margin: 0; }
      .debug-toast {
        flex-basis: 100%; padding: 6px 10px; border-radius: 6px;
        font-size: .78rem; font-weight: 600;
      }
      .debug-toast.ok  { background: color-mix(in srgb, var(--evcc-green, #0a0)  18%, transparent); color: var(--evcc-green, #0a0); }
      .debug-toast.err { background: color-mix(in srgb, #ef4444 18%, transparent); color: #ef4444; }

      .debug-section { margin: 12px 0; }
      .debug-section-title { font-size: .78rem; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; color: var(--secondary-text-color); margin-bottom: 6px; }
      .debug-kv { list-style: none; padding: 0; margin: 0; }
      .debug-kv li { padding: 3px 0; line-height: 1.5; }
      .debug-kv strong { color: var(--secondary-text-color); font-weight: 500; margin-right: 6px; }
      .debug-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 6px; }
      .debug-list > li {
        padding: 8px 10px; border-radius: 6px;
        background: color-mix(in srgb, var(--primary-text-color) 4%, transparent);
        border: 1px solid var(--divider-color, #4b5563);
      }
      .debug-list-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
      .debug-count { color: var(--secondary-text-color); font-size: .78rem; }
      .debug-missing { margin-top: 4px; font-size: .76rem; color: var(--secondary-text-color); line-height: 1.5; }
      .debug-suffix-list { margin: 4px 0; font-size: .78rem; line-height: 1.6; }
      .debug-empty { color: var(--secondary-text-color); font-style: italic; padding: 4px 0; }
      .debug-pill {
        display: inline-flex; align-items: center; padding: 1px 8px;
        border-radius: 999px; font-size: .7rem; font-weight: 700;
      }
      .debug-pill.ok   { background: color-mix(in srgb, var(--evcc-green, #0a0)  20%, transparent); color: var(--evcc-green, #0a0); }
      .debug-pill.warn { background: color-mix(in srgb, var(--evcc-amber, #f59e0b) 20%, transparent); color: var(--evcc-amber, #f59e0b); }
      .debug-pill.err  { background: color-mix(in srgb, #ef4444 20%, transparent); color: #ef4444; }
      .debug-pill.info { background: color-mix(in srgb, var(--primary-text-color) 12%, transparent); color: var(--secondary-text-color); }
      .debug-missing-opt { margin-top: 6px; font-size: .76rem; color: var(--secondary-text-color); }
      .debug-missing-opt summary { cursor: pointer; user-select: none; padding: 2px 0; }
      .debug-missing-opt code { margin-top: 4px; display: inline-block; word-break: break-word; }
      .debug-warn-box { margin-top: 8px; padding: 8px 10px; border-radius: 6px; background: color-mix(in srgb, #ef4444 14%, transparent); color: #ef4444; font-size: .82rem; }
      .debug-cfg-note { margin-bottom: 6px; padding: 6px 10px; border-radius: 6px; background: color-mix(in srgb, var(--primary-color) 12%, transparent); color: var(--primary-color); font-size: .76rem; }
      .debug-yaml {
        background: var(--code-editor-background-color, #1e1e1e);
        color: var(--primary-text-color); padding: 10px; border-radius: 6px;
        font-size: .78rem; line-height: 1.5; white-space: pre-wrap; word-break: break-word;
        margin: 0; max-height: 220px; overflow: auto;
      }
      .debug-fallback-ta {
        width: 100%; min-height: 180px; margin-top: 8px;
        font-family: monospace; font-size: .75rem; padding: 8px;
        border-radius: 6px; border: 1px solid var(--divider-color, #4b5563);
        background: var(--card-background-color); color: var(--primary-text-color);
      }
      .compact-tabs {
        display: flex; gap: 4px; margin-bottom: 12px;
        border-bottom: 1px solid var(--divider-color, #e5e7eb); padding-bottom: 0;
      }
      .compact-tab {
        flex: 1; display: flex; flex-direction: column; align-items: center;
        gap: 2px; padding: 6px 4px 8px; background: transparent; border: none;
        border-bottom: 2px solid transparent; color: var(--secondary-text-color);
        cursor: pointer; font-size: .68rem; margin-bottom: -1px;
        transition: color .15s, border-color .15s;
      }
      .compact-tab:hover { color: var(--primary-text-color); }
      .compact-tab.active { color: var(--primary-color); border-bottom-color: var(--primary-color); font-weight: 600; }
      .compact-tab-icon  { font-size: 1rem; line-height: 1; }
      .compact-tab-label { font-size: .68rem; }
      .compact-panel[hidden] { display: none; }
      .compact-panel .plan-block,
      .compact-panel .session-block { border-top: none; margin-top: 0; padding-top: 0; }
`;
