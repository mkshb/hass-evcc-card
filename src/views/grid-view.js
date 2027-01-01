import { attr, unitStr, numVal, kwVal } from "../utils/state.js";
import { escHtml } from "../utils/html.js";

// Grid mode. Methods are mixed into EvccCard.prototype.
export const gridView = {
  _renderSiteBlock2(site, loadpoints = {}) {
    const kw = id => kwVal(this._hass, id) ?? 0;

    const pvSources = this._liveSources(site, "pv", "power");

    const battSources = this._liveSources(site, "battery", "power", "soc").map(s => ({
      ...s,
      label: (site[s.key] ? (attr(this._hass, site[s.key], "title") ?? null) : null) ?? `${this._t("battery")} ${s.idx + 1}`,
    }));

    const pvPow         = pvSources.length > 0
      ? pvSources.reduce((sum, s) => sum + kw(site[s.key]), 0)
      : kw(site.pv_power);
    const gridPow       = kw(site.grid_power);
    const battPow       = kw(site.battery_power);
    const homePow       = kw(site.home_power);
    const feedinPow     = gridPow < 0 ? Math.abs(gridPow) : 0;
    const bezugPow      = gridPow > 0 ? gridPow : 0;
    const battDischPow  = battPow > 0 ? battPow : 0;
    const battChargePow = battPow < 0 ? Math.abs(battPow) : 0;

    const totalIn = pvPow + battDischPow + bezugPow;
    const pvShare = totalIn > 0.05 ? Math.round(pvPow / totalIn * 100) : 0;

    const fmt   = v => v < 10 ? v.toFixed(1) : Math.round(v).toString();
    const fmtKw = v => `${fmt(v)} kW`;

    // A power whose sensor has no number (evcc not reached) reads as a dash:
    // without the grid's nobody knows whether the house runs without it.
    const missing = id => !!id && numVal(this._hass, id) === null;
    const shown   = (pow, id) => !pow && missing(id) ? "–" : fmtKw(pow);
    const gridGone  = missing(site.grid_power);
    const shareGone = gridGone || missing(site.battery_power) || (!pvPow && missing(site.pv_power));

    const importing = bezugPow > 0.05;
    const exporting = feedinPow > 0.05;
    const netColor  = importing ? "var(--evcc-red)" : exporting ? "var(--evcc-green)" : "var(--secondary-text-color)";
    const netAbs    = importing ? bezugPow : feedinPow;
    const netValStr = (importing || exporting)
      ? `${importing ? "+" : "−"}${fmtKw(netAbs)}`
      : "–";
    const netLabel  = importing
      ? this._t("gridImport")
      : exporting
        ? this._t("gridExport")
        : this._t(gridGone ? "debugReq_unavailable" : "gridNeutral");

    // The chips stay put while the power moves: a dashboard reflows every time
    // a card changes its height. What the installation has is always there,
    // without power dimmed, and every section keeps its number of chips. Grid
    // and battery, whose power changes direction, have a section of their own
    // and say the direction in the label; on a very narrow card that longer
    // label can wrap the section. The solar share stays as well, dimmed at 0 %.
    const ON = 0.05;
    const pvBadge = `<div class="s2-pv-badge${pvShare > 0 ? "" : " s2-idle"}">
           <svg viewBox="0 0 24 24" width="11" height="11" fill="currentColor"><path d="M12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7M12,9A3,3 0 0,0 9,12A3,3 0 0,0 12,15A3,3 0 0,0 15,12A3,3 0 0,0 12,9M12,2L14.39,5.42C13.65,5.15 12.84,5 12,5C11.16,5 10.35,5.15 9.61,5.42L12,2M3.34,7L7.5,6.65C6.9,7.16 6.36,7.78 5.94,8.5C5.5,9.24 5.25,10 5.11,10.79L3.34,7M3.36,17L5.12,13.23C5.26,14 5.53,14.78 5.95,15.5C6.37,16.24 6.91,16.86 7.5,17.37L3.36,17M20.65,7L18.88,10.79C18.74,10 18.47,9.23 18.05,8.5C17.63,7.78 17.1,7.15 16.5,6.64L20.65,7M20.64,17L16.5,17.36C17.09,16.85 17.62,16.22 18.04,15.5C18.46,14.77 18.73,14 18.87,13.21L20.64,17M12,22L9.59,18.56C10.33,18.83 11.14,19 12,19C12.82,19 13.63,18.83 14.37,18.56L12,22Z"/></svg>
           ${shareGone ? "–" : pvShare} % ${this._t("solar")}
         </div>`;

    const chip = (dot, label, sub, entityId = null, pow = 1) =>
      `<div class="s2-chip${pow > ON ? "" : " s2-idle"}${entityId ? " s2-chip-clickable" : ""}"${entityId ? ` data-more-info="${entityId}"` : ""}>
        <span class="s2-chip-dot" style="background:${dot}"></span>
        <span class="s2-chip-name">${escHtml(label)}</span>
        ${sub ? `<span class="s2-chip-sub${sub.includes("%") || sub.includes("°") ? " s2-chip-sub-soc" : ""}">${escHtml(sub)}</span>` : ""}
      </div>`;

    const lpChips = Object.entries(loadpoints).map(([lpName, ents]) => {
      const lpPow = kw(ents.charge_power);
      const unit  = ents.vehicle_soc ? unitStr(this._hass, ents.vehicle_soc) : "";
      const socV  = numVal(this._hass, ents.vehicle_soc);
      const soc   = socV !== null ? `${Math.round(socV)} ${unit}` : "";
      const lpTitle = this._loadpointTitle(lpName, ents);
      return chip("var(--evcc-blue)", lpTitle, soc ? `${shown(lpPow, ents.charge_power)} · ${soc}` : shown(lpPow, ents.charge_power), ents.charge_power, lpPow);
    }).join("");

    const aggRaw     = numVal(this._hass, site.battery_soc);
    const aggBattSoc = aggRaw !== null ? Math.round(aggRaw) : null;
    const battOut = battChargePow > ON;
    const battPowAbs = battOut ? battChargePow : battDischPow;
    const battChips = !site.battery_power ? [] : battSources.length > 1
      ? battSources.map(s => {
          const raw  = kw(site[s.key]);
          const p    = Math.abs(raw);
          const dir  = missing(site[s.key]) ? "–" : p <= ON ? this._t("battIdle") : this._t(raw > 0 ? "battDischarging" : "battCharging", { power: fmtKw(p) });
          const bRaw = numVal(this._hass, site[s.socKey]);
          const bSoc = bRaw !== null ? Math.round(bRaw) : null;
          return chip("var(--evcc-orange)", s.label, bSoc !== null ? `${dir} · ${bSoc} %` : dir, site[s.key], p);
        })
      : [chip("var(--evcc-orange)", this._t(battOut ? "battCharge" : battDischPow > ON ? "battDischarge" : "battery"),
          aggBattSoc !== null ? `${shown(battPowAbs, site.battery_power)} · ${aggBattSoc} %` : shown(battPowAbs, site.battery_power), site.battery_power, battPowAbs)];

    const gridOut  = feedinPow > ON;
    const gridChip = !site.grid_power ? "" : gridOut
      ? chip("var(--evcc-yellow)", this._t("gridExport"), fmtKw(feedinPow), site.grid_power, feedinPow)
      : chip("var(--evcc-red)", this._t(bezugPow > ON ? "gridImport" : "grid"), shown(bezugPow, site.grid_power), site.grid_power, bezugPow);

    const hasPv = !!site.pv_power || pvSources.length > 0;
    const srcChips = hasPv ? chip("var(--evcc-green)", this._t("generation"), shown(pvPow, site.pv_power), site.pv_power, pvPow) : "";
    const exchangeChips = [gridChip, ...battChips].filter(Boolean).join("");
    const dstChips = chip("var(--secondary-text-color)", this._t("consumption"), shown(homePow, site.home_power), site.home_power, homePow) + lpChips;

    const section = (labelKey, chips) => chips
      ? `<div class="s2-section">
           <div class="s2-section-label">${this._t(labelKey)}</div>
           <div class="s2-chips">${chips}</div>
         </div>`
      : "";

    return `
      <div class="s2-block">
        <div class="lp-header">
          <span class="lp-name">${escHtml(this._config.title || this._t("grid"))}</span>
        </div>
        <div class="s2-net">
          <div class="s2-net-label">${this._t("gridStatus")}</div>
          <div class="s2-net-value" style="color:${netColor}">${netValStr}</div>
          <div class="s2-net-status" style="color:${netColor}">${netLabel}</div>
          ${pvBadge}
        </div>
        ${section("generation", srcChips)}
        ${section(site.battery_power ? "gridAndBattery" : "grid", exchangeChips)}
        ${section("consumption", dstChips)}
        ${this._renderStatsFooter()}
      </div>`;
  },
};

// Grid mode.
// Part of the card stylesheet, see src/styles.js.
export const gridCss = `
      .s2-net {
        text-align: center; padding: 14px 0 16px;
        border-bottom: 1px solid var(--divider-color, #333); margin-bottom: 14px;
      }
      .s2-net-label {
        font-size: .6rem; font-weight: 700; letter-spacing: .1em;
        text-transform: uppercase; color: var(--secondary-text-color); margin-bottom: 4px;
      }
      .s2-net-value { font-size: 2.2rem; font-weight: 800; line-height: 1; letter-spacing: -.02em; }
      .s2-net-status { font-size: .75rem; font-weight: 600; margin-top: 4px; }
      .s2-pv-badge {
        display: inline-flex; align-items: center; gap: 4px;
        margin-top: 8px; background: rgba(34,197,94,0.12); color: #22c55e;
        border-radius: 20px; padding: 3px 10px; font-size: .68rem; font-weight: 700;
      }
      .s2-section { margin-bottom: 12px; }
      .s2-section-label {
        font-size: .58rem; font-weight: 700; letter-spacing: .12em;
        text-transform: uppercase; color: var(--secondary-text-color); opacity: .55; margin-bottom: 6px;
      }
      .s2-chips { display: flex; gap: 6px; flex-wrap: wrap; }
      .s2-chip {
        display: inline-flex; align-items: center; gap: 5px;
        background: var(--secondary-background-color, rgba(255,255,255,0.05));
        border-radius: 20px; padding: 5px 11px; font-size: .72rem; font-weight: 600;
        border: 1px solid var(--divider-color, #333);
      }
      .s2-chip-clickable { cursor: pointer; }
      .s2-chip-clickable:hover { opacity: 0.75; }
      .s2-chip-dot { width: 6px; height: 6px; border-radius: 50%; flex-shrink: 0; }
      .s2-chip-sub { font-size: .62rem; color: var(--secondary-text-color); font-weight: 400; font-variant-numeric: tabular-nums; }
      /* Room for the widest value, so a value growing a digit does not wrap the chips. */
      .s2-chip-sub { min-width: 6.5ch; }
      .s2-chip-sub-soc { min-width: 14ch; }
      .s2-idle { opacity: .45; }
`;
