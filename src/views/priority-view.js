import { discoverEntities, selectLoadpoints, partitionDisabledLoadpoints } from "../core/entity-discovery.js";
import { stateVal, attr } from "../utils/state.js";
import { escHtml, escAttr } from "../utils/html.js";

// Priority mode with drag & drop ordering. Methods are mixed into EvccCard.prototype.
export const priorityView = {
  _renderPriorityMode(visible) {
    const lpKeys = Object.keys(visible);
    if (lpKeys.length === 0) return this._renderEmpty(visible);

    const items = lpKeys.map(lp => {
      const ents = visible[lp];
      const pid  = ents.priority;
      const raw  = pid ? parseFloat(stateVal(this._hass, pid)) : NaN;
      const cur  = isNaN(raw) ? 0 : raw;
      const max  = pid ? (attr(this._hass, pid, "max") ?? Infinity) : Infinity;
      const min  = pid ? (attr(this._hass, pid, "min") ?? 0) : 0;
      const title = this._loadpointTitle(lp, ents);
      return { lp, title, priorityEnt: pid, currentValue: cur, missing: !!pid && isNaN(raw), max, min };
    });

    // The entity ids belong to it: another ha-evcc instance may name its
    // loadpoints the same.
    const signature = items.map(i => `${i.lp}=${i.priorityEnt ?? ""}`).sort().join("|");
    const N = items.length;
    const byLp = Object.fromEntries(items.map(i => [i.lp, i]));
    // Without every value there is no order to compare with: nothing can be
    // dragged or applied until HA has them all.
    const locked = items.some(i => i.missing);

    const targetFor = (idx, it) => {
      if (!it.priorityEnt) return null;
      const raw = N - 1 - idx;
      return Math.min(it.max, Math.max(it.min, raw));
    };

    // The draft is the order the user dragged, nothing else makes one: without
    // it the list follows HA. It goes when the loadpoints change and once HA
    // reports every value it asks for. A value just applied reads as current
    // before that, the write is noted (_expect in actions.js); the draft stays
    // until the note is gone, so a value evcc did not take shows as changed
    // again and can be applied once more.
    // (A note stands while HA reports `from`: where that is the value asked
    // for, HA has it already.)
    const waits = (pid, target) => {
      const note = this._expected[pid];
      return !!note && parseFloat(note.from) !== target;
    };
    let draft = this._priorityDraft;
    if (draft && (draft.signature !== signature || (!locked && draft.order.every((lp, idx) => {
      const it = byLp[lp];
      const target = targetFor(idx, it);
      return !it.priorityEnt || (target === it.currentValue && !waits(it.priorityEnt, target));
    })))) draft = this._priorityDraft = null;

    // While values are missing the rows stay where they were.
    const shown = this._priorityShown;
    const order = draft ? draft.order
      : locked && shown?.signature === signature ? shown.order
      : items.slice().sort((a, b) =>
          b.currentValue - a.currentValue || a.title.localeCompare(b.title)).map(i => i.lp);
    this._priorityShown = { signature, order };

    let dirty = false;
    const rowsHtml = order.map((lp, idx) => {
      const it = byLp[lp];
      const target = draft ? targetFor(idx, it) : it.currentValue;
      const noEnt = !it.priorityEnt;
      const changed = !noEnt && !it.missing && target !== it.currentValue;
      if (changed) dirty = true;
      const targetDisplay = noEnt
        ? `<span class="priority-no-ent">${this._t("priorityNoEntity")}</span>`
        : it.missing ? "–"
        : `${target}${changed ? `<span class="priority-was">(${it.currentValue})</span>` : ""}`;
      return `
        <div class="priority-row${noEnt ? " no-entity" : ""}" data-lp="${escAttr(lp)}">
          <span class="priority-handle"${noEnt ? ` aria-hidden="true"` : ` role="button" tabindex="0"${locked ? ` aria-disabled="true"` : ""} aria-label="${escAttr(this._t("priorityMove", { name: it.title, n: idx + 1, total: N }))}"`}>⋮⋮</span>
          <span class="priority-name">${escHtml(it.title)}</span>
          <span class="priority-target${changed ? " changed" : ""}">${targetDisplay}</span>
        </div>`;
    }).join("");

    const singleNote = N === 1
      ? `<div class="priority-empty-note">${this._t("prioritySingleNote")}</div>`
      : "";

    return `
      <div class="priority-mode" data-priority-root>
        <div class="lp-header">
          <span class="lp-name">${escHtml(this._config.title || this._t("priority"))}</span>
        </div>
        <div class="priority-hint">${this._t("priorityHint")}</div>
        <div class="priority-list${locked ? " locked" : ""}">${rowsHtml}</div>
        ${singleNote}
        <div class="priority-actions">
          <button class="priority-btn reset" ${dirty || (draft && locked) ? "" : "disabled"}
                  data-priority-reset>${this._t("priorityReset")}</button>
          <button class="priority-btn apply" ${dirty && !locked ? "" : "disabled"}
                  data-priority-apply>${this._t("priorityApply")}</button>
        </div>
      </div>`;
  },

  async _priorityApply(visible) {
    if (!this._priorityDraft) return;
    const order = this._priorityDraft.order;
    const N = order.length;
    const changes = [];
    let missing = false;
    order.forEach((lp, idx) => {
      const pid = visible[lp]?.priority;
      if (!pid) return;
      const raw = parseFloat(stateVal(this._hass, pid));
      if (isNaN(raw)) missing = true;
      const max = attr(this._hass, pid, "max") ?? Infinity;
      const min = attr(this._hass, pid, "min") ?? 0;
      const target = Math.min(max, Math.max(min, N - 1 - idx));
      if (raw !== target) changes.push({ pid, target });
    });
    if (missing || !changes.length) return;
    // The writes note their values first, so this render already shows them.
    const calls = changes.map(c => this._setNumberValue(c.pid, c.target));
    this._lastRenderKey = null;
    this._render();
    await Promise.all(calls);
  },

  _attachPriorityListeners() {
    const root = this.shadowRoot.querySelector("[data-priority-root]");
    if (!root) return;

    const list = root.querySelector(".priority-list");

    this._fresh(".priority-row", root).forEach(row => {
      const handle = row.querySelector(".priority-handle");
      if (!handle || row.classList.contains("no-entity")) return;

      handle.addEventListener("pointerdown",        (e) => this._priorityDragStart(e, list, row, handle));
      handle.addEventListener("pointermove",        (e) => this._priorityDragMove(e));
      handle.addEventListener("pointerup",          (e) => this._priorityDragEnd(e));
      handle.addEventListener("pointercancel",      (e) => this._priorityDragEnd(e, true));
      // Fallback: if the handle loses capture for any other reason (e.g. the
      // element is detached), still leave the drag state cleanly. Nobody
      // dropped the row then, so it goes back like after a pointercancel.
      handle.addEventListener("lostpointercapture", (e) => this._priorityDragEnd(e, true));
      handle.addEventListener("keydown", (e) => this._priorityKey(e, row));
    });

    const applyBtn = this._fresh("[data-priority-apply]", root)[0];
    if (applyBtn) {
      applyBtn.addEventListener("click", () => {
        const visible = this._currentVisible();
        if (visible) this._priorityApply(visible);
      });
    }

    const resetBtn = this._fresh("[data-priority-reset]", root)[0];
    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        this._priorityDraft = null;
        this._lastRenderKey = null;
        this._render();
      });
    }
  },

  // ---- Priority drag & drop ------------------------------------------------
  // Model: on pointerdown the slot geometry of the list is frozen once. The
  // dragged row is taken out of the flow (position: absolute via CSS) and a
  // placeholder of the same height is put in its slot, so the list keeps
  // exactly N slots with unchanged boundaries for the whole drag. The target
  // index is derived from the centre of the dragged row against those frozen
  // slots; nothing is measured live, so there is no feedback loop.
  _priorityDragStart(e, list, row, handle) {
    if (this._priorityDragging || list.classList.contains("locked")) return;
    if (!e.isPrimary || (e.pointerType === "mouse" && e.button !== 0)) return;
    e.preventDefault();

    // Geometry snapshot before any DOM mutation. offsetTop/offsetHeight are
    // relative to .priority-list (position: relative), the same frame the
    // absolutely positioned row uses below.
    const rows  = [...list.querySelectorAll(".priority-row")];
    const slots = rows.map(r => ({ top: r.offsetTop, h: r.offsetHeight }));
    const idx   = rows.indexOf(row);
    const baseTop = row.offsetTop;
    const rowH    = row.offsetHeight;
    // Keep the row inside the list (overflow: hidden would clip it otherwise).
    const minDy = -baseTop;
    const maxDy = Math.max(minDy, list.clientHeight - rowH - baseTop);

    const placeholder = document.createElement("div");
    placeholder.className = "priority-placeholder";
    placeholder.style.height = rowH + "px";
    list.insertBefore(placeholder, row);

    row.classList.add("priority-dragging");
    row.style.top = baseTop + "px";

    this._isDragging    = true;
    this._pendingRender = false;
    this._priorityDragging = {
      list, row, placeholder, handle, next: row.nextSibling, pointerId: e.pointerId,
      startY: e.clientY, slots, idx, baseTop, rowH, minDy, maxDy,
    };
    try { handle.setPointerCapture(e.pointerId); } catch (_) {}
  },

  // The same by keyboard: the arrow keys move the focused row by one place,
  // Home and End to either end. The focus goes with the row.
  _priorityKey(e, row) {
    const shown = this._priorityShown;
    const at    = shown?.order.indexOf(row.dataset.lp) ?? -1;
    if (at < 0) return;
    const last = shown.order.length - 1;
    const to   = { ArrowUp: at - 1, ArrowDown: at + 1, Home: 0, End: last }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    if (this._priorityDragging || row.closest(".locked") || to < 0 || to > last || to === at) return;
    const order = [...shown.order];
    order.splice(to, 0, ...order.splice(at, 1));
    this._priorityDraft = { signature: shown.signature, order };
    this._lastRenderKey = null;
    this._render();
    [...this.shadowRoot.querySelectorAll(".priority-row")][to]?.querySelector(".priority-handle")?.focus();
  },

  _priorityDragMove(e) {
    const d = this._priorityDragging;
    if (!d || e.pointerId !== d.pointerId) return;

    const dy = Math.min(d.maxDy, Math.max(d.minDy, e.clientY - d.startY));
    d.row.style.transform = `translateY(${dy}px)`;

    // Target slot: first frozen slot whose midpoint lies below the centre of
    // the dragged row. No early exit, so the placeholder tracks the pointer
    // directly instead of advancing one position per event.
    const center = d.baseTop + dy + d.rowH / 2;
    let idx = d.slots.findIndex(s => center < s.top + s.h / 2);
    if (idx === -1) idx = d.slots.length - 1;
    if (idx === d.idx) return;
    d.idx = idx;

    const others = [...d.list.querySelectorAll(".priority-row")].filter(r => r !== d.row);
    d.list.insertBefore(d.placeholder, others[idx] || null);
  },

  _priorityDragEnd(e, cancelled = false) {
    const d = this._priorityDragging;
    if (!d || (e && e.pointerId !== d.pointerId)) return;
    this._priorityDragging = null;
    try { d.handle.releasePointerCapture(d.pointerId); } catch (_) {}

    if (cancelled) d.list.insertBefore(d.row, d.next);
    else if (d.placeholder.parentNode) d.placeholder.parentNode.insertBefore(d.row, d.placeholder);
    d.placeholder.remove();
    d.row.classList.remove("priority-dragging");
    d.row.style.transform = "";
    d.row.style.top       = "";

    // A row dropped where it was picked up is no change and makes no draft.
    const order = [...d.list.querySelectorAll(".priority-row")].map(r => r.dataset.lp);
    const shown = this._priorityShown;
    if (!cancelled && shown && order.join("|") !== shown.order.join("|")) {
      this._priorityDraft = { signature: shown.signature, order };
    }

    this._isDragging    = false;
    this._pendingRender = false;
    this._lastRenderKey = null;
    this._render();
  },

  _currentVisible() {
    if (!this._hass) return null;
    const prefix = this._getPrefix();
    const { loadpoints } = discoverEntities(this._hass, prefix);
    const visible = selectLoadpoints(loadpoints, this._config);
    // Config-disabled loadpoints have no interactive entities - callers of
    // _currentVisible (plan/priority interactions) can never act on them.
    return partitionDisabledLoadpoints(this._hass, visible).enabled;
  },
};

// Priority mode.
// Part of the card stylesheet, see src/styles.js.
export const priorityCss = `
      .priority-mode { display: flex; flex-direction: column; gap: 12px; }
      .priority-hint { font-size: .8rem; color: var(--secondary-text-color); }
      .priority-list {
        position: relative;
        display: flex; flex-direction: column;
        border: 1px solid var(--divider-color);
        border-radius: 6px;
        overflow: hidden;
        background: var(--card-background-color);
      }
      .priority-row {
        display: flex; align-items: center; gap: 10px;
        padding: 10px 12px;
        background: var(--card-background-color);
        user-select: none;
        border-bottom: 1px solid var(--divider-color);
        transition: background .15s ease;
      }
      .priority-row:last-child { border-bottom: none; }
      .priority-row.no-entity { opacity: .55; }
      .priority-handle {
        cursor: grab;
        font-size: 1.2rem; line-height: 1;
        color: var(--secondary-text-color);
        touch-action: none;
        padding: 4px 6px;
        user-select: none;
      }
      .priority-handle:active { cursor: grabbing; }
      .priority-handle:focus-visible { outline: 2px solid var(--primary-color); outline-offset: -2px; border-radius: 4px; }
      .priority-row.no-entity .priority-handle,
      .priority-list.locked .priority-handle { cursor: not-allowed; }
      .priority-row.priority-dragging {
        /* Out of the flow; left/right stretch it to the list width regardless
           of box-sizing, so no inline width is needed. */
        position: absolute; left: 0; right: 0; z-index: 5;
        opacity: .92;
        box-shadow: 0 4px 14px rgba(0, 0, 0, .22);
        background: var(--card-background-color);
        border-bottom: none;
        will-change: transform;
      }
      .priority-placeholder {
        background: var(--divider-color);
        opacity: .25;
      }
      .priority-name { flex: 1; font-weight: 500; }
      .priority-target {
        font-variant-numeric: tabular-nums;
        font-weight: 600;
        min-width: 2.5em;
        text-align: right;
      }
      .priority-target.changed { color: var(--evcc-amber); }
      .priority-was {
        font-weight: 400;
        color: var(--secondary-text-color);
        margin-left: 4px;
        font-size: .8em;
      }
      .priority-no-ent {
        font-weight: 400;
        font-size: .8em;
        color: var(--secondary-text-color);
      }
      .priority-empty-note {
        font-size: .8rem;
        color: var(--secondary-text-color);
        font-style: italic;
      }
      .priority-actions {
        display: flex; gap: 8px; justify-content: flex-end;
      }
      .priority-btn {
        padding: 6px 14px;
        border-radius: 4px;
        border: 1px solid var(--divider-color);
        background: var(--card-background-color);
        color: var(--primary-text-color);
        cursor: pointer;
        font: inherit;
      }
      .priority-btn:hover:not(:disabled) {
        background: var(--secondary-background-color);
      }
      .priority-btn:disabled { opacity: .5; cursor: not-allowed; }
      .priority-btn.apply:not(:disabled) {
        background: var(--evcc-green);
        color: white;
        border-color: transparent;
      }
`;
