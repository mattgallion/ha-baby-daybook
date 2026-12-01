/**
 * Baby Daybook timer card
 *
 * Shows a running Baby Daybook timer (sleep, breastfeeding, tummy time, ...)
 * as a live HH:MM:SS clock. The count happens in the browser from the start
 * time the integration provides, so Home Assistant isn't asked to store a new
 * value every second.
 *
 *   type: custom:baby-daybook-timer-card
 *   entity: sensor.ada_current_sleep      # a "Current <activity>" sensor
 *   name: Sleep                           # optional
 *   idle_text: Awake                      # optional, shown when not running
 *   hide_when_idle: false                 # optional, hide the card when idle
 */

const CARD_VERSION = "0.2.1";

class BabyDaybookTimerCard extends HTMLElement {
  static getStubConfig(hass) {
    const ids = Object.keys(hass.states);
    const entity =
      ids.find((id) => /^sensor\..+_current_sleep$/.test(id)) ||
      ids.find((id) => /^sensor\..+_current_/.test(id)) ||
      "";
    return { entity };
  }

  setConfig(config) {
    if (!config || !config.entity) {
      throw new Error("Set 'entity' to a Baby Daybook 'Current …' sensor, e.g. sensor.ada_current_sleep");
    }
    this._config = { idle_text: "Not running", hide_when_idle: false, ...config };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 2;
  }

  getGridOptions() {
    return { columns: 6, rows: 2, min_rows: 2 };
  }

  connectedCallback() {
    this._timer = window.setInterval(() => this._tick(), 1000);
    this._render();
  }

  disconnectedCallback() {
    window.clearInterval(this._timer);
    this._timer = undefined;
  }

  // ---------------------------------------------------------------------

  _stateObj() {
    return this._hass && this._config ? this._hass.states[this._config.entity] : undefined;
  }

  /** Elapsed seconds, or null when no timer is running or paused. */
  _elapsedSeconds(stateObj) {
    const a = stateObj.attributes || {};
    if (!a.started || (!a.running && !a.paused)) return null;
    const start = Date.parse(a.started);
    if (Number.isNaN(start)) return null;
    const end = a.paused && a.paused_at ? Date.parse(a.paused_at) : Date.now();
    return Math.max(0, Math.floor((end - start) / 1000));
  }

  static _format(total) {
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return `${pad(h)}:${pad(m)}:${pad(s)}`;
  }

  _render() {
    if (!this._config) return;
    if (!this._root) {
      this._root = this.attachShadow({ mode: "open" });
      this._root.innerHTML = `
        <style>
          ha-card { padding: 16px; cursor: pointer; height: 100%; box-sizing: border-box;
                    display: flex; align-items: center; gap: 16px; }
          .icon { --mdc-icon-size: 40px; color: var(--state-icon-color, var(--primary-color)); flex: none; }
          .icon.active { color: var(--state-active-color, var(--accent-color, var(--primary-color))); }
          .body { display: flex; flex-direction: column; min-width: 0; }
          .name { color: var(--secondary-text-color); font-size: 14px; line-height: 20px;
                  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
          .clock { font-size: 32px; line-height: 40px; font-weight: 500;
                   font-variant-numeric: tabular-nums; color: var(--primary-text-color); }
          .clock.idle { font-size: 20px; line-height: 40px; color: var(--secondary-text-color); font-weight: 400; }
          .badge { font-size: 12px; margin-left: 8px; padding: 2px 8px; border-radius: 999px;
                   background: var(--warning-color, #ffa600); color: var(--text-primary-color, #fff);
                   vertical-align: middle; }
          .warning { color: var(--error-color); }
        </style>
        <ha-card>
          <ha-icon class="icon"></ha-icon>
          <div class="body">
            <span class="name"></span>
            <span class="clock"></span>
          </div>
        </ha-card>`;
      this._root.querySelector("ha-card").addEventListener("click", () => this._moreInfo());
    }

    const stateObj = this._stateObj();
    const card = this._root.querySelector("ha-card");
    const nameEl = this._root.querySelector(".name");
    const iconEl = this._root.querySelector(".icon");

    if (!stateObj) {
      card.style.display = "";
      nameEl.textContent = this._config.entity;
      iconEl.setAttribute("icon", "mdi:alert-circle-outline");
      this._clock("Entity not found", "warning");
      return;
    }

    const elapsed = this._elapsedSeconds(stateObj);
    card.style.display = elapsed === null && this._config.hide_when_idle ? "none" : "";
    nameEl.textContent =
      this._config.name || stateObj.attributes.friendly_name || this._config.entity;
    iconEl.setAttribute("icon", this._config.icon || stateObj.attributes.icon || "mdi:timer-sand");
    iconEl.classList.toggle("active", elapsed !== null);
    this._tick();
  }

  _tick() {
    const stateObj = this._stateObj();
    if (!this._root || !stateObj) return;
    const elapsed = this._elapsedSeconds(stateObj);
    if (elapsed === null) {
      this._clock(this._config.idle_text, "idle");
      return;
    }
    const clock = BabyDaybookTimerCard._format(elapsed);
    this._clock(clock, "", stateObj.attributes.paused ? "Paused" : "");
  }

  _clock(text, cls, badge = "") {
    const el = this._root.querySelector(".clock");
    el.className = `clock ${cls}`.trim();
    el.textContent = text;
    if (badge) {
      const b = document.createElement("span");
      b.className = "badge";
      b.textContent = badge;
      el.appendChild(b);
    }
  }

  _moreInfo() {
    this.dispatchEvent(
      new CustomEvent("hass-more-info", {
        bubbles: true,
        composed: true,
        detail: { entityId: this._config.entity },
      }),
    );
  }
}

if (!customElements.get("baby-daybook-timer-card")) {
  customElements.define("baby-daybook-timer-card", BabyDaybookTimerCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "baby-daybook-timer-card",
    name: "Baby Daybook timer",
    description: "A live HH:MM:SS clock for a running Baby Daybook timer, such as sleep.",
    preview: true,
    documentationURL: "https://github.com/mattgallion/ha-baby-daybook#live-timer-card",
  });
  console.info(`%c BABY-DAYBOOK-TIMER-CARD %c ${CARD_VERSION} `, "color:#fff;background:#EC8F36;font-weight:700", "color:#1E1B45;background:#FCE3BF");
}
