<p align="center">
  <img src="docs/hero.png" alt="Baby Daybook for Home Assistant: recent activities, running timers and today's totals on your dashboard" width="960">
</p>

# Baby Daybook for Home Assistant

> [!WARNING]
> **This integration depends on an undocumented backend and could stop working at any time.** Baby Daybook has no public API, so it reads your data from the same Firebase backend the app uses; a change on their side could break it, and support has said they'd let users know if a public API ever becomes available.
>
> The one disruption so far was self-inflicted: a bug re-downloaded the entire history every 30 seconds whenever a sync hiccupped, which likely tripped the backend's rate limiting and locked us out for a while. That's fixed — each poll now fetches only what changed and backs off after a failure, so a transient rate limit clears on its own within a few minutes.

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Release](https://img.shields.io/github/v/release/mattgallion/ha-baby-daybook)](https://github.com/mattgallion/ha-baby-daybook/releases/latest)
[![Tests](https://github.com/mattgallion/ha-baby-daybook/actions/workflows/tests.yml/badge.svg)](https://github.com/mattgallion/ha-baby-daybook/actions/workflows/tests.yml)
[![Validate](https://github.com/mattgallion/ha-baby-daybook/actions/workflows/validate.yml/badge.svg)](https://github.com/mattgallion/ha-baby-daybook/actions/workflows/validate.yml)

> [!WARNING]
> **Experimental. Use at your own risk.** This integration was written almost entirely by AI (Anthropic's Claude), with a human directing the work and testing it on a real Home Assistant setup. It talks to an undocumented backend, so expect rough edges, and don't rely on it for anything where a missed feed, medication or sleep reading could matter. The Baby Daybook app is the source of truth.

An unofficial Home Assistant integration that shows your [Baby Daybook](https://babydaybook.app/) data on your dashboard: recent activities, running timers, and daily totals. Data is read only. It works for babies you created and for babies other caregivers have shared with you.

> **Unofficial.** Baby Daybook has no public API. This integration reads your data from the same Google Firebase backend the Android app uses, signed in as you, and only sees what your account can see in the app. It isn't affiliated with or endorsed by the Baby Daybook developers. It could stop working if they change their backend, and using it may go against the app's terms of service.

## What you get

You get one device per baby. Each entity answers a question a parent actually asks.

**When did something last happen?**

| Entity | Shows | Notes |
|---|---|---|
| `sensor.<baby>_recent_activity` | `Bottle · Whole Milk · 4.5 oz` | The latest activity. The `activities` attribute lists the last 15 (configurable) for a feed card. |
| `sensor.<baby>_last_feeding` | "2 hours ago" | The latest bottle, breastfeed or meal, counted from when it started (the usual way to measure feeding intervals). `feeding_type` says which. |
| `sensor.<baby>_last_<type>` | "2 hours ago" | One-off activities: bottle, diaper change, medicine, food, bath and so on. Attributes hold the details: volume, wet/dirty, amount, notes, `count_today`. |
| `sensor.<baby>_last_<type>_ended` | "ended 40 minutes ago" | Timed activities (sleep, tummy time, walks, …): when the last *finished* session ended, with `started` and `duration_minutes`. A session that is still running is covered by the timer entities below. |
| `sensor.<baby>_temperature` | 99.3 °F | The latest reading, so it can be graphed; `measured_at` says when. |

**Is a timer running?**

| Entity | Shows | Notes |
|---|---|---|
| `binary_sensor.<baby>_<type>_timer` | on / off | On while a timer is running *or paused*. Attributes: `started`, `elapsed_minutes`, `paused`, `side`. Good for automations and conditional cards. |
| `sensor.<baby>_<type>_started` | "Sleep started 23 minutes ago" | Start of the running timer; empty when none is running. |
| `sensor.<baby>_current_<type>` | 1 h 28 min | How long the running (or paused) session has lasted, e.g. `sensor.<baby>_current_sleep`. Updates every 30 seconds; 0 when nothing is running. |

**How is today going?**

| Entity | Shows | Notes |
|---|---|---|
| `sensor.<baby>_bottles_today` | 4 | Since local midnight. |
| `sensor.<baby>_bottle_volume_today` | 18 oz | Volume device class, so it follows your unit system. |
| `sensor.<baby>_meals_today` | 3 | Food entries. |
| `sensor.<baby>_diapers_today` | 5 | Attributes `wet` and `dirty`. |
| `sensor.<baby>_day_sleep_today` | 2.1 h | Sleep during the baby's daytime hours (set in the app; 7:00–20:00 by default), with a `naps` count. |
| `sensor.<baby>_night_sleep` | 10.8 h | The current or most recent night (from the end of daytime to the start of the next), with `wake_ups` and `in_progress`. During the day it shows last night; once evening starts it counts tonight. |
| `sensor.<baby>_breastfeeding_today`, `sensor.<baby>_pumped_volume_today` | | Only enabled if you use them. |

Entities for activity types you have logged in the last 30 days are enabled; the rest are created disabled so the list stays short. Enable any of them in the entity settings.

Updates arrive within about 30 seconds. After a one-time download of the history, each poll fetches only the records that changed since the last poll.

## Installation

### HACS / Marketplace (recommended)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=mattgallion&repository=ha-baby-daybook&category=integration)

1. Select the button above. It opens this repository in HACS, or in the **Marketplace** on Home Assistant 2026.11 and later. When asked, add it as a custom repository with type **Integration**.
2. Select **Download**.
3. Restart Home Assistant.

<details>
<summary>Adding the repository by hand</summary>

In HACS (or **Settings → Marketplace**), open **⋮ → Custom repositories**, enter `https://github.com/mattgallion/ha-baby-daybook`, choose type **Integration**, then download **Baby Daybook** and restart.
</details>

Updates show up in Home Assistant like any other update once a new release is published.

### Manual

Download `baby_daybook.zip` from the [latest release](https://github.com/mattgallion/ha-baby-daybook/releases/latest), unzip it into `<config>/custom_components/baby_daybook/`, and restart Home Assistant.

### Add the integration

[![Open your Home Assistant instance and start setting up Baby Daybook.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=baby_daybook)

Or go to **Settings → Devices & services → Add integration → Baby Daybook**, then follow [Signing in](#signing-in).

## Signing in

The Baby Daybook app signs you in with a code sent by email; there is no password anywhere in the app. Home Assistant can't use those codes, so it signs in with a password instead. You add one to the account once, using a standard "set your password" email from Firebase, the Google sign-in service Baby Daybook is built on. The code login in the app keeps working as before, and asking for a new code doesn't change the password, so Home Assistant isn't signed out when someone logs in to the app.

### Recommended: a dedicated caregiver account

Create a separate Baby Daybook account just for Home Assistant and share your baby with it as a caregiver. This keeps your personal login out of Home Assistant, and you can cut off access at any time by removing that caregiver in the app.

1. **Create the account.** In the app, sign in with a new email address, for example `you+homeassistant@gmail.com`. Gmail delivers `+` addresses to your normal inbox.
2. **Share your baby with it.** On your own account in the app, invite that exact address, including the `+...` part, as a caregiver.
3. **Accept the invite.** Sign in to the app as the new account and accept the invitation. A spare phone or tablet works, or sign out and back in on yours.
4. **Add the integration.** In Home Assistant, go to **Settings → Devices & services → Add integration → Baby Daybook → I sign in with an emailed code**. Enter the account's email and submit.
5. **Set the password.** A password-reset email arrives from Baby Daybook's sign-in service; check spam if you don't see it. Open the link and choose a password. A password manager is a good place to keep it, although you shouldn't need it again unless Home Assistant asks you to sign in again.
6. **Sign in.** Go back to Home Assistant, press **Submit**, and sign in with the email and the new password. Every baby shared with the account appears as a device.

Home Assistant stores only a Firebase session (refresh) token, not the password. If that session ever expires, Home Assistant shows a re-authentication prompt, and you sign in with the same email and password.

**Already have a password?** If you set one before, choose **I already set a password for this account** and sign in directly.

Only email sign-in is supported. Accounts that sign in to the app with Google, Apple or Facebook aren't supported; create a dedicated email account for Home Assistant as described above.

## Live timer card

The integration includes a card that shows a running timer as a live **HH:MM:SS** clock, counted in your browser every second. It's loaded automatically, so there's nothing extra to install. Look for **Baby Daybook timer** in the card picker, or add it in YAML:

```yaml
type: custom:baby-daybook-timer-card
entity: sensor.ada_current_sleep
name: Sleep            # optional
idle_text: Awake       # optional, shown when the timer isn't running
hide_when_idle: false  # optional, hide the card when the timer isn't running
```

Point it at any `sensor.<baby>_current_<activity>` entity. While the timer is paused, the clock stops and shows a **Paused** badge. Tapping the card opens the sensor's details. If the card doesn't appear right after installing or updating, refresh the browser.

## Summary card

A single at-a-glance tile for one baby, in Baby Daybook's palette: current sleep state (a live clock while asleep, or how long ago they woke), time since the last feeding and diaper, and today's totals. It ticks every second in your browser, so "time ago" and a running sleep timer stay live without writing to the database. It's loaded automatically too — look for **Baby Daybook summary** in the card picker, or add it in YAML:

```yaml
type: custom:baby-daybook-summary-card
prefix: ada        # entity slug: uses sensor.ada_*, binary_sensor.ada_*
name: Ada          # optional; defaults to the baby's name
```

The only required option is `prefix` — the baby's entity slug (the part between the domain and the metric, e.g. `ada` in `sensor.ada_recent_activity`). The today totals adapt to how you feed: bottle, breastfeeding and meal chips appear only for the methods you actually use, so the tile stays relevant whether you're bottle-feeding, nursing, on solids, or a mix. If the card doesn't appear right after installing or updating, refresh the browser.

## Dashboard examples

**Timer and last-activity tiles**

```yaml
type: grid
columns: 2
square: false
cards:
  - type: tile
    entity: binary_sensor.ada_sleep_timer
  - type: tile
    entity: sensor.ada_sleep_started
  - type: tile
    entity: sensor.ada_last_bottle
  - type: tile
    entity: sensor.ada_last_diaper_change
  - type: tile
    entity: sensor.ada_last_feeding
  - type: tile
    entity: sensor.ada_night_sleep
```

Timestamp sensors render as relative times ("2 hours ago") on tile and entity cards.

**Recent activity feed (Markdown card)**

```yaml
type: markdown
title: Ada – recent
content: >
  {% for a in state_attr('sensor.ada_recent_activity', 'activities') or [] %}
  **{{ as_timestamp(a.start) | timestamp_custom('%H:%M') }}** {{ a.name }}
  {%- if a.details %} — {{ a.details }}{% endif %}

  {% endfor %}
```

**Show a banner only while a timer runs**

```yaml
type: conditional
conditions:
  - condition: state
    entity: binary_sensor.ada_breastfeeding_timer
    state: "on"
card:
  type: entities
  entities:
    - entity: sensor.ada_breastfeeding_started
      name: Feeding started
    - type: attribute
      entity: binary_sensor.ada_breastfeeding_timer
      attribute: side
      name: Side
```

**Automation idea:** send a notification when Ada last ate more than 3 hours ago.

```yaml
triggers:
  - trigger: template
    value_template: >
      {{ now() - as_datetime(states('sensor.ada_last_feeding')) > timedelta(hours=3) }}
actions:
  - action: notify.mobile_app_phone
    data:
      message: "It's been 3 hours since Ada last ate."
```

## To do

Ideas for later; none of these exist yet. The integration is read-only today.

- [ ] **Log from Home Assistant.** Write entries back to Baby Daybook from buttons, scripts and automations:
  - [ ] Start and stop the sleep timer
  - [ ] Log a diaper change (wet, dirty, or both)
  - [ ] Log a bottle with a configurable default amount
  - [ ] Start and stop other timers (breastfeeding with side switching, tummy time, …)
- [ ] **Example dashboard** that uses the entities above and the timer card.

## Units

Baby Daybook stores volumes in millilitres and temperatures in °C. Volume sensors use HA's volume device class, so you can switch the display unit in the entity settings. Values inside the attributes stay in mL and °C (`volume_ml`, `temperature_c`).

## How it works

- Auth: Firebase Auth (`identitytoolkit` / `securetoken`), using the app's public API key and Android app identity headers.
- Data: Cloud Firestore REST. `babyData/babyUid_<id>/dailyActions` holds activities, `daTypes` holds activity types, and `groups` holds subtypes such as "Formula".
- Sync: one full download at startup and every 6 hours. In between, each poll queries for documents whose server timestamp `svt` is newer than the last one seen, so each poll transfers almost nothing. If a poll fails, the integration keeps the last good data, backs off, and after a couple of failures tries one full resync to recover — it never re-downloads the whole history on every poll.


## Icon

The integration ships its own icon in `custom_components/baby_daybook/brand/`, which Home Assistant 2026.3 and later picks up automatically. It is an original design inspired by the app's warm palette (a baby at home), not Baby Daybook's logo. The sources are `assets/icon.svg` and `assets/hero.html`; regenerate the PNGs with `node scripts/render-brand.js` (requires Playwright).

## Credits

The protocol details this integration depends on (the Firebase app identity, the Firestore layout and the activity data model) come from [kamilio/baby-daybook-sdk](https://github.com/kamilio/baby-daybook-sdk) by Kamil Jopek, an unofficial, MIT-licensed SDK, CLI and MCP server for Baby Daybook. Thank you! See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for what was used and the license text.

## Development

```bash
pip install -r requirements_test.txt
```

```bash
pytest
```

```bash
ruff check custom_components tests
```

The tests run against a fake Firebase backend. GitHub Actions runs them, plus Home Assistant's `hassfest` and HACS validation, on every push and pull request.

### Releasing

1. Bump `version` in `custom_components/baby_daybook/manifest.json` and commit it to `main`.
2. Tag the commit with the same version and push the tag:

   ```bash
   git tag v0.2.1
   ```

   ```bash
   git push origin v0.2.1
   ```

The Release workflow checks that the tag matches the manifest, runs the tests, and publishes a GitHub release with `baby_daybook.zip` attached. HACS installs from that zip and offers it as an update.
