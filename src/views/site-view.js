import { _discoverDeviceSources } from "../core/entity-discovery.js";
import { stateVal, attr, unitStr, numVal, kwVal, kwhVal } from "../utils/state.js";
import { escHtml } from "../utils/html.js";

// Site mode. Methods are mixed into EvccCard.prototype.
export const siteView = {
  _renderSiteBlock(site, loadpoints = {}) {
    const kw = id => kwVal(this._hass, id) ?? 0;
    // A counter reading: null without the entity (its row stays hidden), NaN
    // while it has no number (unavailable), which reads as a dash, not 0 kWh.
    const kwh = id => id ? kwhVal(this._hass, id) ?? NaN : null;

    const nameFromEntity = (entityId) => entityId ? (attr(this._hass, entityId, "title") ?? null) : null;
    const pvSources = this._liveSources(site, "pv", "power", "energy").map(s => ({
      ...s,
      label: nameFromEntity(site[s.key]) ?? `PV ${s.idx + 1}`,
    }));
    const pvPow = pvSources.length > 0
      ? pvSources.reduce((sum, s) => sum + kw(site[s.key]), 0)
      : kw(site.pv_power);
    const pvEnergyIds = pvSources.map(s => site[s.energyKey]).filter(Boolean);
    // evcc's own total first: not every plant has a counter, and the sum of
    // the others would be too low.
    const pvTotal = kwh(site.pv_energy);
    const pvKwh = Number.isFinite(pvTotal) || !pvEnergyIds.length ? pvTotal
      : pvEnergyIds.reduce((sum, id) => sum + kwh(id), 0);
    const gridPow = kw(site.grid_power);
    const battPow = kw(site.battery_power);
    const homePow = kw(site.home_power);

    const chargePow = Object.values(loadpoints)
      .reduce((sum, ents) => sum + kw(ents.charge_power), 0);

    const feedinPow     = gridPow < 0 ? Math.abs(gridPow) : 0;
    const bezugPow      = gridPow > 0 ? gridPow : 0;
    const battChargePow = battPow < 0 ? Math.abs(battPow) : 0;
    const battDischPow  = battPow > 0 ? battPow : 0;

    const totalIn  = Math.max(pvPow + battDischPow + bezugPow, 0.001);

    const pvPct      = Math.round(pvPow      / totalIn * 100);
    const battDPct   = Math.round(battDischPow / totalIn * 100);
    const gridInPct  = Math.round(bezugPow   / totalIn * 100);

    const houseOnlyPow = homePow;
    const totalOut = Math.max(houseOnlyPow + chargePow + battChargePow + feedinPow, 0.001);
    const homePct   = Math.round(houseOnlyPow  / totalOut * 100);
    const chargePct = Math.round(chargePow     / totalOut * 100);
    const battCPct  = Math.round(battChargePow / totalOut * 100);
    const feedinPct = Math.round(feedinPow     / totalOut * 100);

    const pvSurplusPow = Math.min(feedinPow, pvPow);
    const pvSelfPow    = Math.max(pvPow - pvSurplusPow, 0);
    const pvSelfPct    = Math.round(pvSelfPow    / totalIn * 100);
    const pvSurplusPct = Math.round(pvSurplusPow / totalIn * 100);

    const fmt     = v => v < 10 ? v.toFixed(1) : Math.round(v).toString();
    const useWatt = Math.max(totalIn, totalOut) < 1;
    const fmtPow  = v => useWatt ? `${Math.round(v * 1000)} W` : `${fmt(v)} kW`;
    const fmtKw   = v => `${fmt(v)} kW`;
    const fmtKwh  = v => v === null || !Number.isFinite(v) ? "–" : `${fmt(v)} kWh`;

    // Lifetime meter readings; kwh() yields null for a missing entity and the
    // matching row below stays hidden.
    const gridKwh    = kwh(site.grid_energy);
    const exportKwh  = kwh(site.grid_return_energy);
    // evcc counts a battery from the house's side: what it gives is its energy,
    // what it takes in its return energy (core/site.go).
    const battCKwh   = kwh(site.battery_return_energy);
    const battDKwh   = kwh(site.battery_energy);

    const hasBatt   = site.battery_power && (battDischPow > 0.05 || battChargePow > 0.05);
    const hasGrid   = bezugPow > 0.05 || feedinPow > 0.05;
    const hasPV     = pvPow > 0.05;
    const hasCharge = chargePow > 0.05;

    const segments = [
      { cls: "seg-pv",         pct: pvSelfPct,    label: fmtPow(pvSelfPow),    color: "var(--evcc-green)",  show: pvSelfPow > 0.05 },
      { cls: "seg-battd",      pct: battDPct,     label: fmtPow(battDischPow), color: "var(--evcc-orange)", show: battDischPow > 0.05 },
      { cls: "seg-pv-surplus", pct: pvSurplusPct, label: fmtPow(pvSurplusPow), color: "var(--evcc-yellow)", show: pvSurplusPow > 0.05 },
      { cls: "seg-gridin",     pct: gridInPct,    label: fmtPow(bezugPow),     color: "var(--evcc-red)",    show: bezugPow > 0.05 },
    ].filter(s => s.pct > 0);

    const segTotal = segments.reduce((s, x) => s + x.pct, 0);
    if (segTotal > 0 && segTotal !== 100) {
      const scale = 100 / segTotal;
      segments.forEach(s => s.pct = Math.round(s.pct * scale));
      const diff = 100 - segments.reduce((s, x) => s + x.pct, 0);
      if (segments.length) segments[segments.length - 1].pct += diff;
    }

    const topLabels = [
      hasPV         ? { icon: "☀️",  val: fmtKw(pvPow),        pct: pvPct / 2 } : null,
      battDischPow > 0.05 ? { icon: "🔋↑", val: fmtKw(battDischPow), pct: pvPct + battDPct / 2 } : null,
      bezugPow > 0.05     ? { icon: "⚡↓", val: fmtKw(bezugPow),     pct: pvPct + battDPct + gridInPct / 2 } : null,
    ].filter(Boolean);

    const bottomSegs = [
      { icon: "🏠",  val: fmtPow(houseOnlyPow), pct: homePct,   show: houseOnlyPow > 0.05 },
      { icon: "🔌",  val: fmtPow(chargePow),     pct: chargePct, show: hasCharge },
      { icon: "🔋",  val: fmtPow(battChargePow), pct: battCPct,  show: battChargePow > 0.05 },
      { icon: "🗼",  val: fmtPow(feedinPow),     pct: feedinPct, show: feedinPow > 0.05 },
    ].filter(s => s.show);

    let cumPct = 0;
    bottomSegs.forEach(s => {
      s.midPct = cumPct + s.pct / 2;
      cumPct += s.pct;
    });

    const SVG_W        = 1000;
    const LABEL_W      = 60;
    const BRACE_TOP_H  = 40;
    const BAR_H        = 48;
    const BRACE_BOT_H  = 40;
    const BAR_Y        = BRACE_TOP_H;
    const BAR_X0       = 0;
    const BAR_X1       = SVG_W - LABEL_W;
    const BAR_W        = BAR_X1 - BAR_X0;
    const SVG_H        = BRACE_TOP_H + BAR_H + BRACE_BOT_H;
    const R            = 5;

    const TOP_TIP_Y    = BAR_Y - BRACE_TOP_H + 10;
    const BOT_TIP_Y    = BAR_Y + BAR_H + BRACE_BOT_H - 10;

    const COL_BRACE    = "currentColor";
    const COL_TEXT     = "currentColor";
    const COL_LABEL    = "currentColor";

    const BRACE_R = 14;
    const BRACE_GAP = 8;
    const bracePath = (x0, x1, barEdgeY, tipY) => {
      const r = Math.min(BRACE_R, Math.abs(tipY - barEdgeY) / 2, (x1 - x0) / 4);
      const startY = tipY < barEdgeY ? barEdgeY - BRACE_GAP : barEdgeY + BRACE_GAP;
      if (tipY < barEdgeY) {
        return [
          `M ${x0} ${startY}`,
          `L ${x0} ${tipY + r}`,
          `A ${r} ${r} 0 0 1 ${x0 + r} ${tipY}`,
          `L ${x1 - r} ${tipY}`,
          `A ${r} ${r} 0 0 1 ${x1} ${tipY + r}`,
          `L ${x1} ${startY}`,
        ].join(" ");
      } else {
        return [
          `M ${x0} ${startY}`,
          `L ${x0} ${tipY - r}`,
          `A ${r} ${r} 0 0 0 ${x0 + r} ${tipY}`,
          `L ${x1 - r} ${tipY}`,
          `A ${r} ${r} 0 0 0 ${x1} ${tipY - r}`,
          `L ${x1} ${startY}`,
        ].join(" ");
      }
    };

    let cumX = BAR_X0;
    const segsWithX = segments.map(s => {
      const w  = Math.round(s.pct / 100 * BAR_W);
      const x0 = cumX;
      const x1 = cumX + w;
      cumX = x1;
      return { ...s, x0, x1, xMid: (x0 + x1) / 2, w };
    });
    if (segsWithX.length) segsWithX[segsWithX.length - 1].x1 = BAR_X1;

    let cumXB = BAR_X0;
    const botSegsWithX = bottomSegs.map(s => {
      const w  = Math.round(s.pct / 100 * BAR_W);
      const x0 = cumXB;
      const x1 = cumXB + w;
      cumXB = x1;
      return { ...s, x0, x1, xMid: (x0 + x1) / 2 };
    });
    if (botSegsWithX.length) botSegsWithX[botSegsWithX.length - 1].x1 = BAR_X1;
    botSegsWithX.forEach(s => { s.xMid = (s.x0 + s.x1) / 2; });

    const barRects = segsWithX.map(s =>
      `<rect x="${s.x0}" y="${BAR_Y}" width="${s.x1 - s.x0}" height="${BAR_H}" fill="${s.color}" />`
    ).join("");

    const barClip = `
      <defs>
        <clipPath id="bar-clip">
          <rect x="${BAR_X0}" y="${BAR_Y}" width="${BAR_W}" height="${BAR_H}" rx="${R}" ry="${R}" />
        </clipPath>
      </defs>
      <g clip-path="url(#bar-clip)">${barRects}</g>`;

    const barDividers = segsWithX.slice(0, -1).map(s =>
      `<line x1="${s.x1}" y1="${BAR_Y}" x2="${s.x1}" y2="${BAR_Y + BAR_H}"
             stroke="rgba(0,0,0,0.20)" stroke-width="2" />`
    ).join("");

    const barLabels = segsWithX.map(s => {
      if (s.w < 40) return "";
      const fs = s.w < 80 ? 18 : 24;
      return `<text x="${s.xMid}" y="${BAR_Y + BAR_H / 2 + (fs === 18 ? 6 : 8)}"
                    text-anchor="middle" font-size="${fs}" font-weight="700"
                    fill="#fff" style="text-shadow:0 1px 3px rgba(0,0,0,0.5)">${escHtml(s.label)}</text>`;
    }).join("");

    const MDI = {
      solar:   "M12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7M12,9A3,3 0 0,0 9,12A3,3 0 0,0 12,15A3,3 0 0,0 15,12A3,3 0 0,0 12,9M12,2L14.39,5.42C13.65,5.15 12.84,5 12,5C11.16,5 10.35,5.15 9.61,5.42L12,2M3.34,7L7.5,6.65C6.9,7.16 6.36,7.78 5.94,8.5C5.5,9.24 5.25,10 5.11,10.79L3.34,7M3.36,17L5.12,13.23C5.26,14 5.53,14.78 5.95,15.5C6.37,16.24 6.91,16.86 7.5,17.37L3.36,17M20.65,7L18.88,10.79C18.74,10 18.47,9.23 18.05,8.5C17.63,7.78 17.1,7.15 16.5,6.64L20.65,7M20.64,17L16.5,17.36C17.09,16.85 17.62,16.22 18.04,15.5C18.46,14.77 18.73,14 18.87,13.21L20.64,17M12,22L9.59,18.56C10.33,18.83 11.14,19 12,19C12.82,19 13.63,18.83 14.37,18.56L12,22Z",
      battery: "M15.67,4H14V2H10V4H8.33C7.6,4 7,4.6 7,5.33V20.67C7,21.4 7.6,22 8.33,22H15.67C16.4,22 17,21.4 17,20.67V5.33C17,4.6 16.4,4 15.67,4M13,18H11V16H9L12,11V14H14L13,18Z",
      tower:   "M11,7.5L9.5,3H14.5L13,7.5H15L18,3H21L15,12H17L21,21H15L12,15L9,21H3L7,12H9L3,3H6L9,7.5H11M12,13.5L13.9,19H10.1L12,13.5Z",
      home:    "M10,20V14H14V20H19V12H22L12,3L2,12H5V20H10Z",
      ev:      "M19.77,7.23L19.78,7.22L16.06,3.5L15,4.56L17.11,6.67C16.17,7.03 15.5,7.93 15.5,9A2.5,2.5 0 0,0 18,11.5C18.36,11.5 18.69,11.42 19,11.29V18.5A1,1 0 0,1 18,19.5A1,1 0 0,1 17,18.5V14A2,2 0 0,0 15,12H14V5A2,2 0 0,0 12,3H6A2,2 0 0,0 4,5V21H14V13.5H15.5V18.5A2.5,2.5 0 0,0 18,21A2.5,2.5 0 0,0 20.5,18.5V9C20.5,8.31 20.22,7.68 19.77,7.23M18,10A1,1 0 0,1 17,9A1,1 0 0,1 18,8A1,1 0 0,1 19,9A1,1 0 0,1 18,10M12,10H6V5H12V10Z",
      solpan:  "M4,6H20A2,2 0 0,1 22,8V16A2,2 0 0,1 20,18H4A2,2 0 0,1 2,16V8A2,2 0 0,1 4,6M4,8V16H20V8H4M5,9H11V13H5V9M12,9H19V13H12V9M5,14H11V16H5V14M12,14H19V16H12V14Z",
      heat:    "M15,13V5A3,3 0 0,0 12,2A3,3 0 0,0 9,5V13A5,5 0 0,0 12,22A5,5 0 0,0 15,13M12,4A1,1 0 0,1 13,5V14.08C14.16,14.54 15,15.67 15,17A3,3 0 0,1 12,20A3,3 0 0,1 9,17C9,15.67 9.84,14.54 11,14.08V5A1,1 0 0,1 12,4Z",
    };
    const srcPathMap = { "seg-pv": MDI.solar, "seg-pv-surplus": MDI.solar, "seg-battd": MDI.battery, "seg-gridin": MDI.tower };
    segsWithX.forEach(s => { s.srcPath = srcPathMap[s.cls] || ""; });
    const botPathMap = { "🏠": MDI.home, "🔌": MDI.ev, "🔋": MDI.battery, "🗼": MDI.tower };
    botSegsWithX.forEach(s => { s.mdiPath = botPathMap[s.icon] || ""; });

    const SVG_ICON_HALF = 12;

    const pvSeg      = segsWithX.find(s => s.cls === "seg-pv");
    const battSeg    = segsWithX.find(s => s.cls === "seg-battd");
    const surplusSeg = segsWithX.find(s => s.cls === "seg-pv-surplus");
    const gridSeg    = segsWithX.find(s => s.cls === "seg-gridin");
    const topBraceGroups = [];
    if (battSeg) {
      // Mit Batterie: PV eigene Klammer, Batterie+Einspeisung gemeinsame Klammer
      if (pvSeg) {
        topBraceGroups.push({ x0: pvSeg.x0, x1: pvSeg.x1, xMid: pvSeg.xMid, srcPath: MDI.solar });
      }
      const battGroup = [battSeg, surplusSeg].filter(Boolean);
      if (battGroup.length) {
        topBraceGroups.push({
          x0: battGroup[0].x0, x1: battGroup[battGroup.length - 1].x1,
          xMid: (battGroup[0].x0 + battGroup[battGroup.length - 1].x1) / 2,
          srcPath: MDI.battery,
        });
      }
    } else {
      // Ohne Batterie: PV+Einspeisung gemeinsame Klammer
      const pvGroup = [pvSeg, surplusSeg].filter(Boolean);
      if (pvGroup.length) {
        topBraceGroups.push({
          x0: pvGroup[0].x0, x1: pvGroup[pvGroup.length - 1].x1,
          xMid: (pvGroup[0].x0 + pvGroup[pvGroup.length - 1].x1) / 2,
          srcPath: MDI.solar,
        });
      }
    }
    if (gridSeg) {
      topBraceGroups.push({ x0: gridSeg.x0, x1: gridSeg.x1, xMid: gridSeg.xMid, srcPath: MDI.tower });
    }

    const topBraces = topBraceGroups.map(s => {
      const path  = bracePath(s.x0 + 2, s.x1 - 2, BAR_Y, TOP_TIP_Y);
      const ix = s.xMid - SVG_ICON_HALF, iy = TOP_TIP_Y - SVG_ICON_HALF;
      return `
        <path d="${path}" fill="none"
              style="stroke:var(--primary-text-color,#212121);opacity:0.45"
              stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
        <g transform="translate(${ix},${iy}) scale(1.25)" style="opacity:0.85">
          <path d="${s.srcPath}" style="fill:var(--primary-text-color,#212121)" />
        </g>`;
    }).join("");

    const botBraces = botSegsWithX.map(s => {
      const path  = bracePath(s.x0 + 2, s.x1 - 2, BAR_Y + BAR_H, BOT_TIP_Y);
      const ix = s.xMid - SVG_ICON_HALF, iy = BOT_TIP_Y - SVG_ICON_HALF;
      return `
        <path d="${path}" fill="none"
              style="stroke:var(--primary-text-color,#212121);opacity:0.45"
              stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
        <g transform="translate(${ix},${iy}) scale(1.25)" style="opacity:0.85">
          <path d="${s.mdiPath}" style="fill:var(--primary-text-color,#212121)" />
        </g>`;
    }).join("");

    const LX = BAR_X1 + 18;
    const sideLabels = `
      <text x="${LX}" y="${TOP_TIP_Y}" text-anchor="start" dominant-baseline="central"
            font-size="19" font-weight="700"
            style="fill:var(--secondary-text-color,#757575)">IN</text>
      <text x="${LX}" y="${BOT_TIP_Y}" text-anchor="start" dominant-baseline="central"
            font-size="19" font-weight="700"
            style="fill:var(--secondary-text-color,#757575)">OUT</text>`;

    const flowBar = `
      <div class="flow-wrap">
        <svg viewBox="0 0 ${SVG_W} ${SVG_H}" width="100%"
             style="display:block;overflow:visible;font-family:inherit">
          ${barClip}
          ${barDividers}
          ${barLabels}
          ${topBraces}
          ${botBraces}
          ${sideLabels}
        </svg>
      </div>
    `;

    const energyRow = (mdiPath, label, v, entityId) => v === null ? "" : `
      <div class="site-row${entityId ? " site-row-clickable" : ""}"${entityId ? ` data-more-info="${entityId}"` : ""}>
        <span class="site-row-icon"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="14" height="14" fill="currentColor" style="vertical-align:middle"><path d="${mdiPath}"/></svg></span>
        <span class="site-row-label"><span class="site-row-name">${escHtml(label)}</span></span>
        <span class="site-row-pw">${fmtKwh(v)}</span>
      </div>`;
    const energyRows = [
      energyRow(MDI.solar,   this._t("generation"),    pvKwh,     site.pv_energy ?? pvEnergyIds[0]),
      energyRow(MDI.tower,   this._t("gridImport"),    gridKwh,   site.grid_energy),
      energyRow(MDI.tower,   this._t("gridExport"),    exportKwh, site.grid_return_energy),
      energyRow(MDI.battery, this._t("battCharge"),    battCKwh,  site.battery_return_energy),
      energyRow(MDI.battery, this._t("battDischarge"), battDKwh,  site.battery_energy),
    ].join("");
    const energySection = energyRows ? `
          <div class="site-section-gap"></div>
          <div class="site-section">
            <div class="site-section-head">
              <span class="site-section-title">${this._t("energyTotals")}</span>
            </div>
            ${energyRows}
          </div>` : "";

    const siteExpanded = this._siteTableExpanded !== undefined
      ? this._siteTableExpanded
      : (this._config.site_details !== "collapsed");

    return `
      <div class="site-block">
        <div class="lp-header">
          <span class="lp-name">${escHtml(this._config.title || this._t("overview"))}</span>
        </div>
        <div class="flow-wrap-clickable" role="button" tabindex="0" aria-expanded="${!!siteExpanded}" data-action="toggle-site"
             title="${siteExpanded ? this._t("siteCollapse") : this._t("siteExpand")}">
          ${flowBar}
        </div>
        <div class="site-table" style="${siteExpanded ? '' : 'display:none'}">
          ${this._renderSiteInOut(site, loadpoints)}
          ${energySection}
        </div>
        ${this._renderStatsFooter()}
      </div>`;
  },

  // The PV strings or batteries (`prefix`) evcc reports. ha-evcc creates the
  // entities of battery_0 to battery_3 up front; an index whose power and
  // second value (SoC, energy) are both without a number is not there.
  _liveSources(site, prefix, primary, secondary) {
    const num = id => !!id && !isNaN(parseFloat(stateVal(this._hass, id)));
    return _discoverDeviceSources(site, prefix, primary, secondary)
      .filter(s => num(site[s.key]) || num(site[s.socKey ?? s.energyKey]));
  },

  // The IN/OUT table of the site and flow modes. Its rows stay put while the
  // power moves: a dashboard reflows every time a card changes its height, so
  // everything the installation has is listed, without power dimmed, instead
  // of rows coming and going. Grid and battery are one row each that sits on
  // the side the power flows (import and discharge in, export and charge out,
  // idle in), so their move between the sections leaves the height as it is.
  _renderSiteInOut(site, loadpoints = {}) {
    const kw = id => kwVal(this._hass, id) ?? 0;
    const ON = 0.05;
    const nameFromEntity = (entityId) => entityId ? (attr(this._hass, entityId, "title") ?? null) : null;
    const pvSources = this._liveSources(site, "pv", "power").map(s => ({
      ...s, label: nameFromEntity(site[s.key]) ?? `PV ${s.idx + 1}`,
    }));
    const battSources = this._liveSources(site, "battery", "power", "soc").map(s => ({
      ...s, label: nameFromEntity(site[s.key]) ?? `${this._t("battery")} ${s.idx + 1}`,
    }));
    const pvPow   = pvSources.length > 0 ? pvSources.reduce((sum, s) => sum + kw(site[s.key]), 0) : kw(site.pv_power);
    const gridPow = kw(site.grid_power);
    const battPow = kw(site.battery_power);
    const homePow = kw(site.home_power);
    const chargePow = Object.values(loadpoints).reduce((sum, ents) => sum + kw(ents.charge_power), 0);
    const feedinPow     = gridPow < 0 ? -gridPow : 0;
    const bezugPow      = gridPow > 0 ? gridPow : 0;
    const battChargePow = battPow < 0 ? -battPow : 0;
    const battDischPow  = battPow > 0 ? battPow : 0;
    const batterySoc = site.battery_soc ? parseFloat(stateVal(this._hass, site.battery_soc)) : NaN;

    const fmt     = v => v < 10 ? v.toFixed(1) : Math.round(v).toString();
    const useWatt = Math.max(pvPow + battDischPow + bezugPow, homePow + chargePow + battChargePow + feedinPow) < 1;
    const fmtPow  = v => useWatt ? `${Math.round(v * 1000)} W` : `${fmt(v)} kW`;
    const svg = (path, fill = "currentColor") =>
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="14" height="14" fill="${fill}" style="vertical-align:middle"><path d="${path}"/></svg>`;

    // 0 only where a sensor says so: with none of its entities (`ids`) having a
    // number the power is not known, which reads as a dash.
    const shown = (pw, ids) => {
      const has = ids.filter(Boolean);
      return !pw && has.length && has.every(id => numVal(this._hass, id) === null) ? "–" : fmtPow(pw);
    };
    const row = (icon, label, pw, pwClass = "", indent = false, entityId = null, ids = [entityId]) => `
      <div class="site-row${indent ? " site-row-indent" : ""}${pw > ON ? "" : " site-row-idle"}${entityId ? " site-row-clickable" : ""}"${entityId ? ` data-more-info="${entityId}"` : ""}>
        <span class="site-row-icon">${icon}</span>
        <span class="site-row-label"><span class="site-row-name">${escHtml(label)}</span></span>
        <span class="site-row-pw ${pw > ON ? pwClass : ""}">${shown(pw, ids)}</span>
      </div>`;
    const section = (title, total, ids, rows) => `
      <div class="site-section">
        <div class="site-section-head">
          <span class="site-section-title">${escHtml(title)}</span>
          <span class="site-section-total">${shown(total, ids)}</span>
        </div>
        ${rows}
      </div>`;
    const withSoc = (label, soc) => isNaN(soc) ? label : `${label} – ${Math.round(soc)} %`;

    const pvRows = pvSources.length > 1
      ? pvSources.map(s => row(svg(SITE_MDI.panel), s.label, Math.max(kw(site[s.key]), 0), "site-pw-green", true, site[s.key])).join("")
      : "";

    // Battery: one row on the side its power flows, the batteries one by one
    // below it with their own power.
    const battOut = battChargePow > ON;
    const battRows = !site.battery_power ? "" : row(svg(SITE_MDI.battery),
      withSoc(this._t(battOut ? "battCharge" : battDischPow > ON ? "battDischarge" : "battery"), batterySoc),
      battOut ? battChargePow : battDischPow, "", false, site.battery_power)
      + (battSources.length > 1 ? battSources.map(s => {
          const soc = site[s.socKey] ? parseFloat(stateVal(this._hass, site[s.socKey])) : NaN;
          return row(svg(SITE_MDI.battery), withSoc(s.label, soc), Math.abs(kw(site[s.key])), "", true, site[s.key]);
        }).join("") : "");

    const gridOut  = feedinPow > ON;
    const gridRow  = !site.grid_power ? "" : gridOut
      ? row(svg(SITE_MDI.tower), this._t("gridExport"), feedinPow, "site-pw-yellow", false, site.grid_power)
      : row(svg(SITE_MDI.tower), this._t(bezugPow > ON ? "gridImport" : "grid"), bezugPow, "", false, site.grid_power);

    const pvIds = [site.pv_power, ...pvSources.map(s => site[s.key])];
    const lpIds = Object.values(loadpoints).map(ents => ents.charge_power);
    const lpRows = Object.entries(loadpoints).map(([lpName, ents]) => {
      const unit  = ents.vehicle_soc ? unitStr(this._hass, ents.vehicle_soc) : "";
      const socV  = numVal(this._hass, ents.vehicle_soc);
      const val   = socV !== null ? `${Math.round(socV)} ${unit}` : "";
      const title = this._loadpointTitle(lpName, ents);
      const icon  = svg(unit.includes("°") ? SITE_MDI.heat : SITE_MDI.ev, "var(--secondary-text-color)");
      return row(icon, val ? `${title} – ${val}` : title, kw(ents.charge_power), "site-pw-blue", true, ents.charge_power);
    }).join("");

    const inSection = section(this._t("in"), pvPow + battDischPow + bezugPow, [...pvIds, site.battery_power, site.grid_power], [
      row(svg(SITE_MDI.solar), this._t("generation"), pvPow, "site-pw-green", false, site.pv_power, pvIds),
      pvRows,
      battOut ? "" : battRows,
      gridOut ? "" : gridRow,
    ].join(""));
    const outSection = section(this._t("out"), homePow + chargePow + battChargePow + feedinPow, [site.home_power, ...lpIds], [
      row(svg(SITE_MDI.home), this._t("consumption"), homePow, "", false, site.home_power),
      lpRows ? row(svg(SITE_MDI.ev), this._t("chargePoint"), chargePow, "site-pw-blue", false, null, lpIds) + lpRows : "",
      battOut ? battRows : "",
      gridOut ? gridRow : "",
    ].join(""));
    return `${inSection}<div class="site-section-gap"></div>${outSection}`;
  },
};

// Icons of the IN/OUT table (MDI).
const SITE_MDI = {
  solar:   "M12,7A5,5 0 0,1 17,12A5,5 0 0,1 12,17A5,5 0 0,1 7,12A5,5 0 0,1 12,7M12,9A3,3 0 0,0 9,12A3,3 0 0,0 12,15A3,3 0 0,0 15,12A3,3 0 0,0 12,9M12,2L14.39,5.42C13.65,5.15 12.84,5 12,5C11.16,5 10.35,5.15 9.61,5.42L12,2M3.34,7L7.5,6.65C6.9,7.16 6.36,7.78 5.94,8.5C5.5,9.24 5.25,10 5.11,10.79L3.34,7M3.36,17L5.12,13.23C5.26,14 5.53,14.78 5.95,15.5C6.37,16.24 6.91,16.86 7.5,17.37L3.36,17M20.65,7L18.88,10.79C18.74,10 18.47,9.23 18.05,8.5C17.63,7.78 17.1,7.15 16.5,6.64L20.65,7M20.64,17L16.5,17.36C17.09,16.85 17.62,16.22 18.04,15.5C18.46,14.77 18.73,14 18.87,13.21L20.64,17M12,22L9.59,18.56C10.33,18.83 11.14,19 12,19C12.82,19 13.63,18.83 14.37,18.56L12,22Z",
  panel:   "M4,6H20A2,2 0 0,1 22,8V16A2,2 0 0,1 20,18H4A2,2 0 0,1 2,16V8A2,2 0 0,1 4,6M4,8V16H20V8H4M5,9H11V13H5V9M12,9H19V13H12V9M5,14H11V16H5V14M12,14H19V16H12V14Z",
  battery: "M15.67,4H14V2H10V4H8.33C7.6,4 7,4.6 7,5.33V20.67C7,21.4 7.6,22 8.33,22H15.67C16.4,22 17,21.4 17,20.67V5.33C17,4.6 16.4,4 15.67,4M13,18H11V16H9L12,11V14H14L13,18Z",
  tower:   "M11,7.5L9.5,3H14.5L13,7.5H15L18,3H21L15,12H17L21,21H15L12,15L9,21H3L7,12H9L3,3H6L9,7.5H11M12,13.5L13.9,19H10.1L12,13.5Z",
  home:    "M10,20V14H14V20H19V12H22L12,3L2,12H5V20H10Z",
  ev:      "M19.77,7.23L19.78,7.22L16.06,3.5L15,4.56L17.11,6.67C16.17,7.03 15.5,7.93 15.5,9A2.5,2.5 0 0,0 18,11.5C18.36,11.5 18.69,11.42 19,11.29V18.5A1,1 0 0,1 18,19.5A1,1 0 0,1 17,18.5V14A2,2 0 0,0 15,12H14V5A2,2 0 0,0 12,3H6A2,2 0 0,0 4,5V21H14V13.5H15.5V18.5A2.5,2.5 0 0,0 18,21A2.5,2.5 0 0,0 20.5,18.5V9C20.5,8.31 20.22,7.68 19.77,7.23M18,10A1,1 0 0,1 17,9A1,1 0 0,1 18,8A1,1 0 0,1 19,9A1,1 0 0,1 18,10M12,10H6V5H12V10Z",
  heat:    "M15,13V5A3,3 0 0,0 12,2A3,3 0 0,0 9,5V13A5,5 0 0,0 12,22A5,5 0 0,0 15,13M12,4A1,1 0 0,1 13,5V14.08C14.16,14.54 15,15.67 15,17A3,3 0 0,1 12,20A3,3 0 0,1 9,17C9,15.67 9.84,14.54 11,14.08V5A1,1 0 0,1 12,4Z",
};

// Site mode: the flow bar and the IN/OUT detail table, which the flow mode shares.
// Part of the card stylesheet, see src/styles.js.
export const siteCss = `
      .site-block { padding: 0; }
      .site-table-hidden { display: none; }
      .flow-wrap-clickable {
        cursor: pointer;
        border-radius: 6px;
        transition: opacity .15s;
      }
      .flow-wrap-clickable:hover { opacity: 0.85; }

      .flow-wrap {
        margin-bottom: 18px;
        padding: 0;
      }
      .flow-wrap svg {
        overflow: visible;
      }
      .flow-overlay {
        color: var(--primary-text-color, #212121);
      }
      .site-table { display: flex; flex-direction: column; }
      .site-section-gap { border-top: 1px solid var(--divider-color, #333); margin: 10px 0 12px; }
      .site-section-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 8px; padding-bottom: 6px; border-bottom: 1px solid var(--divider-color, #333); }
      .site-section-title { font-size: .8rem; font-weight: 700; text-transform: uppercase; letter-spacing: .07em; color: var(--secondary-text-color); }
      .site-section-total { font-size: 1rem; font-weight: 700; }
      .site-row { display: grid; grid-template-columns: 1.4rem 1fr auto; gap: 0 6px; align-items: center; padding: 5px 0; font-size: .78rem; }
      .site-row-clickable { cursor: pointer; border-radius: 4px; }
      .site-row-clickable:hover { background: var(--secondary-background-color, rgba(255,255,255,0.05)); }
      .site-row-icon  { display: flex; align-items: center; justify-content: center; }
      .site-row-label { display: flex; flex-direction: column; gap: 1px; }
      .site-row-name  { font-size: .8rem; }
      .site-row-sub   { font-size: .68rem; color: var(--secondary-text-color); }
      .site-row-pw    { font-weight: 700; font-size: .82rem; min-width: 48px; text-align: right; }
      .site-row-indent { padding-left: 1.2rem; position: relative; }
      .site-row-indent::before {
        content: "└";
        position: absolute;
        left: 0.15rem;
        top: 50%;
        transform: translateY(-50%);
        font-size: .75rem;
        color: var(--secondary-text-color);
        opacity: 0.6;
      }
      .site-row-indent .site-row-icon { opacity: 0.7; }
      .site-row-indent .site-row-name { font-size: .75rem; color: var(--secondary-text-color); }
      .site-row-indent .site-row-pw   { font-size: .78rem; }
      .site-row-idle  { opacity: .45; }
      .site-pw-green  { color: #22c55e; }
      .site-pw-blue   { color: #3b82f6; }
      .site-pw-yellow { color: #facc15; }
`;
