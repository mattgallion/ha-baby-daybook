/**
 * Baby Daybook summary card
 *
 * One at-a-glance tile for a baby: current sleep state (live), time since the
 * last feeding and diaper, and today's totals — in Baby Daybook's warm palette.
 * It reads the entities the integration already creates, deriving their ids
 * from a prefix (the baby's entity slug), and ticks every second so "time ago"
 * and a running sleep timer stay live without writing to the database.
 *
 *   type: custom:baby-daybook-summary-card
 *   prefix: gianna      # entity slug: uses sensor.gianna_*, binary_sensor.gianna_*
 *   name: Gianna        # optional; defaults to the device/friendly name
 */

const SUMMARY_VERSION = "0.4.0";
const OZ_UNITS = new Set(["fl. oz.", "floz", "oz"]);

function parseMs(value) {
  const t = Date.parse(value);
  return Number.isNaN(t) ? null : t;
}

function agoText(iso) {
  const t = parseMs(iso);
  if (t === null) return null;
  let s = Math.max(0, Math.floor((Date.now() - t) / 1000));
  const d = Math.floor(s / 86400);
  s -= d * 86400;
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  if (d > 0) return `${d}d ${h}h ago`;
  if (h > 0) return `${h}h ${m}m ago`;
  if (m > 0) return `${m}m ago`;
  return "just now";
}

function hms(iso) {
  const t = parseMs(iso);
  if (t === null) return "0:00:00";
  let s = Math.max(0, Math.floor((Date.now() - t) / 1000));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  s %= 60;
  return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

class BabyDaybookSummaryCard extends HTMLElement {
  static getStubConfig(hass) {
    const ids = Object.keys(hass.states);
    const match = ids.find((id) => /^sensor\.(.+)_recent_activity$/.test(id));
    const prefix = match ? match.match(/^sensor\.(.+)_recent_activity$/)[1] : "";
    return { prefix };
  }

  setConfig(config) {
    if (!config || !config.prefix) {
      throw new Error(
        "Set 'prefix' to the baby's entity slug, e.g. prefix: gianna (uses sensor.gianna_*)",
      );
    }
    this._config = config;
    const p = config.prefix;
    this._ids = {
      recent: `sensor.${p}_recent_activity`,
      feeding: `sensor.${p}_last_feeding`,
      diaper: `sensor.${p}_last_diaper_change`,
      sleepEnded: `sensor.${p}_last_sleep_ended`,
      sleepTimer: `binary_sensor.${p}_sleep_timer`,
      currentSleep: `sensor.${p}_current_sleep`,
      bottles: `sensor.${p}_bottles_today`,
      bottleVol: `sensor.${p}_bottle_volume_today`,
      breastfeeding: `sensor.${p}_breastfeeding_today`,
      diapers: `sensor.${p}_diapers_today`,
      daySleep: `sensor.${p}_day_sleep_today`,
      nightSleep: `sensor.${p}_night_sleep`,
      meals: `sensor.${p}_meals_today`,
    };
    this._build();
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 4;
  }

  connectedCallback() {
    this._timer = window.setInterval(() => this._render(), 1000);
  }

  disconnectedCallback() {
    window.clearInterval(this._timer);
  }

  _st(key) {
    const s = this._hass && this._ids ? this._hass.states[this._ids[key]] : undefined;
    if (!s || s.state === "unavailable" || s.state === "unknown") return undefined;
    return s;
  }

  _num(key) {
    const s = this._st(key);
    const n = s ? Number(s.state) : NaN;
    return Number.isNaN(n) ? null : n;
  }

  // A duration entity as "10h 40m" / "55m", converting from its unit (h/min/s).
  _dur(key) {
    const s = this._st(key);
    if (!s) return null;
    const n = Number(s.state);
    if (Number.isNaN(n)) return null;
    const unit = (s.attributes.unit_of_measurement || "").toLowerCase();
    let mins = n;
    if (unit.startsWith("h")) mins = n * 60;
    else if (unit.startsWith("s")) mins = n / 60;
    mins = Math.round(mins);
    const h = Math.floor(mins / 60);
    const m = mins % 60;
    if (h && m) return `${h}h ${m}m`;
    if (h) return `${h}h`;
    return `${m}m`;
  }

  _build() {
    if (this._root) return;
    this._root = this.attachShadow({ mode: "open" });
    this._root.innerHTML = `
      <style>
        :host {
          --bd-orange: #EC8F36;
          --bd-peach: #F7CB7A;
          --bd-navy: #1E1B45;
          --bd-chip: rgba(236,143,54,0.12);
          --bd-chip-border: rgba(236,143,54,0.32);
        }
        ha-card { overflow: hidden; padding: 0; }
        .header {
          background: linear-gradient(135deg, var(--bd-orange), var(--bd-peach));
          color: var(--bd-navy);
          padding: 14px 18px; display: flex; align-items: center; gap: 12px;
        }
        .header ha-icon { --mdc-icon-size: 30px; }
        .header .title { font-size: 20px; font-weight: 800; letter-spacing: -0.01em; flex: 1; }
        .header .recent {
          font-size: 13px; font-weight: 600; opacity: 0.85; text-align: right;
          max-width: 55%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
        }
        .hero {
          display: flex; align-items: center; gap: 14px;
          padding: 16px 18px 12px;
        }
        .hero ha-icon { --mdc-icon-size: 40px; flex: none; }
        .hero.asleep ha-icon { color: #5b6bd6; }
        .hero.awake ha-icon { color: var(--bd-orange); }
        .hero .big { font-size: 30px; font-weight: 700; font-variant-numeric: tabular-nums; line-height: 1.1; color: var(--primary-text-color); }
        .hero .sub { font-size: 13px; color: var(--secondary-text-color); margin-top: 2px; }
        .rows { padding: 0 18px 6px; display: flex; flex-direction: column; }
        .row { display: flex; align-items: center; gap: 12px; padding: 8px 0; border-top: 1px solid var(--divider-color, rgba(0,0,0,0.08)); }
        .row ha-icon { --mdc-icon-size: 22px; color: var(--bd-orange); flex: none; }
        .row .label { font-size: 14px; color: var(--primary-text-color); flex: 1; }
        .row .label small { display: block; color: var(--secondary-text-color); font-size: 12px; }
        .row .when { font-size: 14px; font-weight: 600; color: var(--primary-text-color); white-space: nowrap; }
        .grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; padding: 10px 18px 16px; }
        .chip {
          background: var(--bd-chip); border: 1px solid var(--bd-chip-border);
          border-radius: 12px; padding: 8px 12px;
        }
        .chip .k { font-size: 12px; font-weight: 600; color: var(--secondary-text-color); }
        .chip .v { font-size: 20px; font-weight: 700; color: var(--primary-text-color); margin-top: 2px; }
        .chip .d { font-size: 12px; color: var(--secondary-text-color); margin-top: 1px; }
        .muted { color: var(--secondary-text-color); }
      </style>
      <ha-card>
        <div class="header">
          <ha-icon icon="mdi:baby-face-outline"></ha-icon>
          <span class="title"></span>
          <span class="recent"></span>
        </div>
        <div class="hero">
          <ha-icon></ha-icon>
          <div><div class="big"></div><div class="sub"></div></div>
        </div>
        <div class="rows"></div>
        <div class="grid"></div>
      </ha-card>`;
  }

  _render() {
    if (!this._root || !this._hass || !this._config) return;
    const root = this._root;

    root.querySelector(".title").textContent =
      this._config.name || this._deviceName() || this._config.prefix;

    const recent = this._st("recent");
    root.querySelector(".recent").textContent = recent ? recent.state : "";

    // Sleep hero
    const hero = root.querySelector(".hero");
    const asleep = this._st("sleepTimer")?.state === "on";
    const heroIcon = hero.querySelector("ha-icon");
    const big = hero.querySelector(".big");
    const sub = hero.querySelector(".sub");
    if (asleep) {
      hero.className = "hero asleep";
      heroIcon.setAttribute("icon", "mdi:sleep");
      const started = this._st("currentSleep")?.attributes?.started;
      big.textContent = started ? hms(started) : "Asleep";
      sub.textContent = "Asleep";
    } else {
      hero.className = "hero awake";
      heroIcon.setAttribute("icon", "mdi:white-balance-sunny");
      const since = agoText(this._st("sleepEnded")?.state);
      big.textContent = "Awake";
      sub.textContent = since ? `Woke ${since}` : "";
    }

    // Since-rows: feeding, diaper
    const rows = [];
    const feeding = this._st("feeding");
    if (feeding) {
      rows.push({
        icon: "mdi:silverware-fork-knife",
        label: "Last feeding",
        detail: feeding.attributes.details || feeding.attributes.feeding_type || "",
        when: agoText(feeding.state) || "",
      });
    }
    const diaper = this._st("diaper");
    if (diaper) {
      rows.push({
        icon: "mdi:human-baby-changing-table",
        label: "Last diaper",
        detail: diaper.attributes.details || "",
        when: agoText(diaper.state) || "",
      });
    }
    root.querySelector(".rows").innerHTML = rows
      .map(
        (r) => `<div class="row"><ha-icon icon="${r.icon}"></ha-icon>` +
          `<span class="label">${r.label}<small>${r.detail}</small></span>` +
          `<span class="when">${r.when}</span></div>`,
      )
      .join("");

    // Today grid. Each chip: label on top, big value, optional detail line —
    // so it reads "what, then number" at a glance. Feeding chips show only for
    // the methods actually in use (unused types are disabled entities).
    const chips = [];
    const bottles = this._num("bottles");
    if (bottles) {
      const vol = this._num("bottleVol");
      const unit = this._st("bottleVol")?.attributes?.unit_of_measurement || "";
      const d =
        vol && vol > 0
          ? OZ_UNITS.has(unit) ? `${vol.toFixed(1)} oz total` : `${Math.round(vol)} mL total`
          : "";
      chips.push({ k: "Bottles today", v: `${bottles}`, d });
    }
    const bf = this._dur("breastfeeding");
    if (bf && bf !== "0m") chips.push({ k: "Breastfeeding today", v: bf });
    const meals = this._num("meals");
    if (meals) chips.push({ k: "Meals today", v: `${meals}` });
    const diapers = this._st("diapers");
    if (diapers) {
      const w = diapers.attributes.wet ?? 0;
      const d = diapers.attributes.dirty ?? 0;
      chips.push({ k: "Diapers today", v: `${diapers.state}`, d: `${w} wet · ${d} dirty` });
    }
    const day = this._dur("daySleep");
    if (day !== null) chips.push({ k: "Day sleep", v: day });
    const night = this._dur("nightSleep");
    if (night !== null) chips.push({ k: "Night sleep", v: night });
    root.querySelector(".grid").innerHTML = chips
      .map(
        (c) => `<div class="chip"><div class="k">${c.k}</div><div class="v">${c.v}</div>` +
          (c.d ? `<div class="d">${c.d}</div>` : "") + `</div>`,
      )
      .join("");
  }

  _deviceName() {
    const s = this._hass.states[this._ids.recent];
    const fn = s?.attributes?.friendly_name || "";
    return fn.replace(/\s*Recent activity$/i, "").trim();
  }
}

if (!customElements.get("baby-daybook-summary-card")) {
  customElements.define("baby-daybook-summary-card", BabyDaybookSummaryCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "baby-daybook-summary-card",
    name: "Baby Daybook summary",
    description: "At-a-glance tile: sleep state, last feeding and diaper, and today's totals.",
    preview: true,
    documentationURL: "https://github.com/mattgallion/ha-baby-daybook#summary-card",
  });
  console.info(
    `%c BABY-DAYBOOK-SUMMARY-CARD %c ${SUMMARY_VERSION} `,
    "color:#fff;background:#EC8F36;font-weight:700",
    "color:#1E1B45;background:#FCE3BF",
  );
}
