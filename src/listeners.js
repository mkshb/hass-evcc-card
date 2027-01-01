// Non-native click targets: everything the card wires a click handler to that
// is not a <button>, <input>, <select> or <a> and so gets no keyboard support
// from the browser. They are made focusable and get the button role here,
// once per render, instead of every view remembering to do it.
const NON_NATIVE_CLICKABLES = "[data-more-info], [data-action], [data-lp-current-toggle], [data-lp-smart-cost-open], [data-lp-plan-open]";
const NATIVE = "button, input, select, textarea, a[href]";

// The listeners every view shares: keyboard activation, more-info, the site
// table toggle and the jump into the debug view. Everything a single view owns
// is attached by that view's _attach<Name>Listeners(), called at the end. Methods
// are mixed into EvccCard.prototype.
export const listeners = {
  // The elements matching `sel` that have not been wired for `sel` yet. A
  // render morphs the DOM instead of replacing it (src/utils/morph.js), so an
  // element and its listeners outlive the render; every attach site asks here
  // and binds only what is new. Keyed by selector: one element may be wired by
  // two sites (a select by the focus guard and by its own change handler).
  _fresh(sel, root = this.shadowRoot) {
    return [...root.querySelectorAll(sel)].filter(el => {
      const bound = el.__evccBound || (el.__evccBound = new Set());
      if (bound.has(sel)) return false;
      bound.add(sel);
      return true;
    });
  },

  _attachListeners() {
    // Keyboard activation for the button-role elements: Enter and Space click
    // them, as a native button would. Bound to the shadow root once; the root
    // survives every innerHTML replacement, the elements inside do not.
    if (!this._keyboardBound) {
      this._keyboardBound = true;
      this.shadowRoot.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" && e.key !== " ") return;
        const el = e.target?.closest?.('[role="button"]');
        if (!el || el.matches(NATIVE)) return;
        e.preventDefault();
        // dispatched rather than el.click(): SVG elements (the flow nodes) have no click()
        el.dispatchEvent(new MouseEvent("click", { bubbles: true, composed: true, cancelable: true }));
      });
    }
    // An element can stop being one while it stays (a value without an entity
    // behind it any more), and become one again.
    this.shadowRoot.querySelectorAll('[role="button"]').forEach(el => {
      if (!el.__evccButton || el.matches(NON_NATIVE_CLICKABLES)) return;
      for (const name of el.__evccButton) el.removeAttribute(name);
      delete el.__evccButton;
    });
    this.shadowRoot.querySelectorAll(NON_NATIVE_CLICKABLES).forEach(el => {
      if (el.__evccButton || el.matches(NATIVE)) return;
      el.__evccButton = ["role", "tabindex"].filter(name => !el.hasAttribute(name));
      if (!el.hasAttribute("role"))     el.setAttribute("role", "button");
      if (!el.hasAttribute("tabindex")) el.setAttribute("tabindex", "0");
    });

    this._fresh("[data-more-info]").forEach(el => {
      el.addEventListener("click", (e) => {
        if (!el.dataset.moreInfo) return;
        e.stopPropagation();
        this.dispatchEvent(new CustomEvent("hass-more-info", {
          detail: { entityId: el.dataset.moreInfo }, bubbles: true, composed: true,
        }));
      });
    });

    // The site and flow views fold their detail table on a click on the flow
    // graphic. A click on a node inside it opens more-info instead: that handler
    // above stops propagation, and the check here keeps the two apart even when
    // the click lands on a node that has no more-info listener attached.
    this._fresh('[data-action="toggle-site"]').forEach(el => {
      el.addEventListener("click", (e) => {
        if (e.target.closest("[data-more-info]")) return;
        this._toggleSite();
      });
    });

    // From the empty state into the debug view, as the warning triangle does
    // (_attachDisabledListeners): the card it left is the way back, and its
    // configuration is what the view reports. Both end with the way back and
    // with a new configuration (setConfig).
    this._fresh('[data-action="open-debug"]').forEach(btn => {
      btn.addEventListener("click", () => {
        this._debugReturn    = this._config;
        this._debugFromEmpty = true;
        this._debugCopy      = null;
        this._config = { ...this._config, mode: "debug" };
        this._lastRenderKey = null;
        this._render();
      });
    });

    // A focused select or date input holds every render back, see _inputBusy():
    // replacing the DOM would close an open dropdown or picker and wipe a
    // half-typed time. Registered before the views' own handlers, so a change
    // handler that renders finds the guard already lifted.
    this._fresh("select, input[type=datetime-local]").forEach(el => {
      el.addEventListener("focus",  () => this._holdInput(el));
      if (el.localName === "select") {
        el.addEventListener("pointerdown", () => this._holdInput(el));
        el.addEventListener("keydown", (e) => { if (e.key !== "Tab" && e.key !== "Escape") this._holdInput(el); });
      }
      el.addEventListener("change", () => this._releaseInput(el));
      el.addEventListener("blur",   () => this._releaseInput(el));
    });

    this._attachLoadpointListeners();
    this._attachSliderListeners();
    this._attachDisabledListeners();
    this._attachPlanListeners();
    this._attachStatsListeners();
    this._attachBatteryListeners();
    this._attachOptimizerListeners();
    this._attachForecastListeners();
    this._attachDebugListeners();
    this._attachPriorityListeners();
    this._attachVehicleListeners();
  },
};
