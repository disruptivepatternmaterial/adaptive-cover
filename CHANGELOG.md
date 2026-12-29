# Changelog — Adaptive Cover (NET Fork)

All notable changes to this fork are documented here. This fork uses `0.3.x` versioning. Upstream (`basbruss/adaptive-cover`) uses `1.x.x` versioning — do not confuse the two.

---

## [0.3.22] — 2026-12-29

### Fixed

- **One shade in a group moved minutes after the others.** Covers were commanded
  one at a time, so one that did not answer held up the rest for 10 seconds, and
  its failed command was only sent again when a later refresh happened to run.
  All covers in an entry are now commanded at once. A failed command is sent
  again after 5 seconds, up to three times, unless a newer command, a manual
  override, Toggle Control or the door opening or closing overrides it. The reset
  button now clears the override of a cover that does not answer. A shade that still does not answer
  will be late. (#72)

---

## [0.3.21] — 2026-12-24

### Changed

- **A sensor outage no longer opens the covers.** An `unavailable`, `unknown`,
  or missing door/window contact used to count as open, so a UniFi Protect
  dropout on 2026-12-23 drove three closed pano shades to 100%. The contact now
  keeps its last known state: last seen closed stays closed, last seen open stays
  enforced. If it has not reported since start, no cover command is sent until it
  does. This replaces the fail-safe-as-open behaviour; a door opened while its
  sensor is offline is not detected.

---

## [0.3.20] — 2026-09-13

### Fixed

- **A fraction of a degree of sensor noise cycled every cover in the house.**
  Summer and winter choose opposite ends of the travel — winter with the sun in
  the window returns fully open, summer runs anti-glare geometry that bottoms
  out near fully closed on a low sun — and both were selected by a bare `>`
  against a live temperature sensor. On a ten-entry install
  `sensor.outside_average_temperature` moved 64.94 → 65.62 → 65.12 across a
  65° threshold and drove every motorised shade open and shut twice inside
  seven minutes; the recorder shows 6–21 such season flips a day, every day,
  for the preceding week. Each season is now entered at its documented
  threshold and left only once the reading clears it by `SEASON_TEMP_HYSTERESIS`
  (1°), with the previous season holding inside the band. Entry behaviour is
  unchanged, so no existing install engages a season later than it used to.

- **A forecast recorded in the morning held covers shut at sunset.** Predictive
  summer detection is documented as engaging summer "before the room heats up",
  but nothing scoped it to the part of the day when that heat was still ahead.
  With today's high of 72° against a 65° outdoor threshold, summer stayed armed
  at 18:37 with the sun at 9° of elevation and the outdoor temperature falling
  back through the threshold — so west-facing shades ran anti-glare geometry
  down to 1–5% on a 65°, overcast evening. The forecast is now ignored below
  `PREDICTIVE_HEAT_MIN_ELEVATION` (15°). Measured heat is untouched: a room
  above `temp_high` still reports summer at any sun position, and an absent
  elevation reading is not treated as a low sun.

- **The outdoor temperature sensor triggered no update.** It decides
  `is_summer`, and with the Outside Temperature switch on it supplies the
  current temperature outright, yet it was missing from the state-change
  listener. Values were never stale — they are re-read each cycle — but nothing
  scheduled the cycle, so covers responded to outdoor temperature only when
  some other tracked entity happened to publish. An entry configured with an
  outdoor sensor and no indoor one would not respond to it at all. The tracked
  set is now built by `tracked_entities()` and deduplicated, so one entity
  serving two roles no longer refreshes the coordinator twice per change.

## [0.3.19] — 2026-08-29

### Fixed

- **A failed cover command raised a bare `RuntimeError`.** Home Assistant treats
  an unhandled non-`HomeAssistantError` exception as an internal defect: it is
  logged as an unexpected traceback rather than reported to the user as an
  operational failure. `CoverCommandError` now derives from
  `homeassistant.exceptions.HomeAssistantError`, which is the documented
  contract for an integration surfacing a failure it understands, so a dead
  motor during a safety drive reads as a cover problem instead of an
  integration crash. The unguarded import is verified against real installed
  Core by `tests/test_ha_api_contract.py`.

## [0.3.18] — 2026-08-29

### Fixed

- **A configured open door could coexist with closed managed shades.** The
  window/door interlock now has one effective target across coordinator events,
  cover events, the reset button, the control switch, and the published Cover
  Position sensor. It outranks adaptive-control and manual-override toggles,
  reasserts the safe target instead of latching a contested move as manual, and
  treats missing, `unknown`, or `unavailable` contacts as unsafe until Home
  Assistant explicitly reports `off`. Cover service calls are awaited so
  dispatch failures roll back command tracking, and one failed motor no longer
  prevents the remaining covers from receiving the safety command. A bounded
  service timeout prevents a stalled platform from blocking later covers, and a
  real command-tracking timer no longer depends on a later event to release.
  Configured maximum positions remain hard limits for the safety target.
  Position comparison now uses the same settle tolerance as manual detection, so
  a shade that stops at 99% is no longer re-commanded to 100% forever.
  Regression coverage reproduces the production pano-door incident in which the
  center shade reported 4% while the door was open.
  ([#25](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/25),
  [#26](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/26),
  [#27](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/27),
  [#28](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/28),
  [#29](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/29),
  [#33](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/33),
  [#35](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/35),
  [#36](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/36),
  [#68](https://github.com/disruptivepatternmaterial/adaptive-cover/issues/68))

## [0.3.17] — 2026-08-28

### Fixed

- **Summer heat rejection engaged year-round.** The climate options schema declared
  `outside_threshold` with `default=0`, and voluptuous materialises a default while
  *validating* rather than only offering it in the form — so every config entry ever
  created stored a minimum outside temperature of 0 whether or not the field was touched.
  A threshold of 0 gates nothing: the outdoor check degrades to `outside > 0` and the
  predictive check to `forecast > 2`, so a 5 °C March morning forecast to reach 8 °C
  registered as summer. This is the actual cause of the `is_summer`/`is_winter` overlap
  that v0.3.15 addressed at the symptom level.

  Existing entries are migrated: a stored threshold of exactly 0 is removed, logged per
  entry at INFO. Zero was unreachable as a deliberate choice, since the field was optional
  and the slider floor is 0, so leaving it alone produced the same value. **If you did
  intend a threshold of 0, re-enter 1** in the climate options.

- **A failed cover command froze manual detection for 90 seconds.** `async_set_manual_position`
  marked the cover as integration-driven before awaiting the cover service — necessary,
  because Home Assistant can deliver the resulting state-change event during that await —
  but nothing rolled the mark back if the call raised. After an unavailable cover or a
  failing cover integration, a genuine manual move was attributed to the integration and
  did not latch manual override.

- **Cover events during startup could consume command tracking.**
  `docs/specs/behavioral-contract.md` has stated since v0.3.13 that cover events before
  switch restore must not consume command-tracking. The drive paths were gated on it; the
  event entry point was not.

- **One failed forecast fetch disabled predictive heat for the whole house.** The shared
  forecast cache blanked its value before each attempt while only writing it on success, so
  a single transient weather failure served `None` to every config entry sharing that
  weather entity for the full 60-second retry window. The last known good value is now
  kept. A wedged weather integration also held the shared lock indefinitely; fetches are
  now bounded at 30 seconds, absorbed locally so a slow *optional* forecast cannot take
  every entity on the entry unavailable.

- **The shared forecast cache leaked across reloads.** It lived in `hass.data[DOMAIN]`
  beside the `entry_id → coordinator` mapping and was never released, so every cache record
  and its `asyncio.Lock` outlived the last config entry. It now sits under a reserved key
  and is released when no remaining entry needs it. Unloading an entry that never finished
  setup no longer raises a `KeyError` that masks the real error.

- **An inverted comfort band was accepted silently.** `temp_low ≥ temp_high` disables a
  season outright; both flows now reject it with an error on the field. This is the
  misconfiguration the WARNING removed in v0.3.15 claimed to detect and never could.

- **CHANGELOG documented a change that is not in this repository.** The v0.3.15 notes
  described removing a blocking file write on a hardcoded path from `is_sunny()`. No such
  code exists in the history — it was made and removed only on the live install, so a
  bisect against the CHANGELOG could not find it. Removed, and
  `scripts/validate_runtime_deps.py` now fails on blocking file I/O so the drift cannot
  recur silently.

### Changed

- The declared Home Assistant floor now agrees across `hacs.json`, `requirements.txt`, and
  `pyproject.toml`. It disagreed three ways (`2024.5.0b1` / `~=2024.5` / `>=2024.4.0`);
  all three now say 2024.5, and `scripts/check` fails if they drift apart.
- `custom_components` is now covered by `ruff format --check`, not only `ruff check`.

### Testing

- **The suite was silently testing a stub instead of pandas.** `tests/conftest.py` stubbed
  `pytz`, which no longer appears anywhere in the integration. That poisoned `sys.modules`
  before the pandas import two blocks below, so pandas raised "Can't determine version for
  pytz" and was replaced by a stub whose `date_range` returns `[]` — turning every
  solar-grid assertion into a tautology. `pytest.importorskip` cannot detect this, because
  the stub *is* the module. Stubs are now marked, `tests/harness.py:requires_real` replaces
  `importorskip`, and `tests/test_harness_integrity.py` fails when an installed package has
  been stubbed.
- `tests/test_sun_observer.py` asserted the *presence* of an astral 2.2 defect, so
  upgrading astral would have turned CI red on a correctness improvement. It now asserts a
  version-independent property.
- A second CI lane runs on pandas 3 and current astral — the only installable configuration
  where `pytz` is genuinely absent, since astral 2.2 raises `ImportError` without it and
  pandas 2.x requires it unconditionally.
- `scripts/validate_runtime_deps.py` now has tests of its own.
- 182 tests, up from 137.

### Note on the elevation claim

The v0.3.16 entry stating that sunrise/sunset now honour the configured elevation
("sunset +139 s and sunrise -140 s" at 48.78 N / 137 m) was reviewed as possibly false, on
the grounds that astral gates the adjustment on `isinstance(observer.elevation, float)`
while Home Assistant declares elevation as `int`. Both facts are correct and both are
irrelevant: `Observer.__setattr__` coerces the value to `float` on the way in. Measured
directly, the deltas are +139.6 s and −139.8 s. **The claim is true and stands.**

---

## [0.3.16] — 2026-08-28

### Fixed

- **Integration did not load at all on Home Assistant older than 2026.7.** `sun.py`
  imported `get_astral_observer` from `homeassistant.helpers.sun` at module scope, but
  that helper only exists from Core 2026.7, while `hacs.json` declares a `2024.5.0b1`
  floor. Everyone below 2026.7 got an `ImportError` during setup. The import is now
  guarded by a fallback that builds the `Observer` from `hass.config` exactly as Core
  2026.7 does, so both sides of the version boundary behave identically.

  No test could have caught this: `tests/conftest.py` replaces every `homeassistant`
  module with a stub, so the suite never imports real Core. `tests/test_ha_api_contract.py`
  now checks, in a subprocess without those stubs, that every unguarded Core import
  resolves against the installed Home Assistant.

- **Undeclared runtime dependencies.** `numpy` and `dateutil` were imported at runtime
  but missing from `manifest.json`, arriving only transitively through `pandas`. Core
  declares neither, so a pandas change could have removed them. Both are now declared,
  `astral` is pinned to the `2.2` Core itself pins, and the unused `pytz` import is gone
  in favour of `datetime.UTC`.

- **Solar calculations used the OS timezone instead of the configured one.** `date.today()`
  reads the OS process timezone, which is routinely UTC in a container while Home
  Assistant is set to somewhere else. For anyone west of UTC that returned tomorrow's
  date all evening, so the solar grid was built for the wrong day and the sunset gate
  compared against another day's sunrise and sunset. Dates now resolve through
  `homeassistant.util.dt.now()`.

- **The daily solar grid was rebuilt on every update for some windows.** The cache was
  keyed on its own result, and `solar_times()` returns `(None, None)` for a window the
  sun never enters — an ordinary north-facing one in winter. All 289 samples were
  therefore recomputed every cycle instead of once a day. The date half of the same
  guard compared a UTC date against a local-timezone timestamp, rolling the cache over
  at the wrong hour outside UTC. Both are fixed by keying on the local date the grid
  was built for.

- **Polar day and polar night failed every coordinator update.** astral solves for a
  horizon crossing with `math.acos` and lets the domain error surface as a bare
  `ValueError` when there is no crossing at all. `sunset_valid` called it unguarded, so
  above the Arctic Circle every entity on the entry went unavailable for weeks at a
  time. Sunrise and sunset now return `None` on such a day and the gate falls back to
  the sun's actual elevation.

### Changed

- **A high cloud reading now overrides the weather condition string.** Above 65% cloud
  the reading previously only counted when the weather condition was also overcast-like,
  so anyone whose allow-list contained `partlycloudy` read as sunny under a 100%
  overcast sky and the shades stayed open. Readings at or above 90% now decide on their
  own. The 65–90% band still defers to the allow-list, which is the broken-deck case
  that deference exists for.

- **A cloud reading is no longer discarded when no weather allow-list is configured.**
  The property returned `True` unconditionally in that case, so a dedicated cloud sensor
  read as permanently sunny. The reading now decides when it is the only evidence
  available. A non-numeric reading is logged rather than silently swallowed.

---

## [0.3.15] — 2026-08-27

### Fixed

- **`get_astral_location` deprecation warning on every recalculation.** HA deprecated
  `homeassistant.helpers.sun.get_astral_location` (removal in HA Core 2027.7) and points
  callers at `get_astral_observer`. On a ten-entry install this was the single largest
  source of log warnings, and because the warning names this repo's issue tracker it read
  as a fork bug. `SunData` now holds an astral `Observer`.

  The `Observer` carries `hass.config.elevation`, so the separate per-call elevation
  argument is gone. Two details mattered:

  - `astral.sun.zenith_and_azimuth()` takes the Julian day from the datetime's own date
    but the time of day from its UTC hour, so a Pacific evening timestamp pairs today's
    date with tomorrow's hour. astral's `Location` class hid this by converting to UTC
    internally. `sun.py` now converts explicitly; without it solar elevation drifts by up
    to 0.39 degrees. Verified bit-identical (0.0 delta across 289 five-minute samples).
  - `Location.sunset`/`sunrise` defaulted `observer_elevation` to 0 even though the
    azimuth/elevation calls passed the configured elevation. Sunrise and sunset now
    honour it, which also makes them agree with Core's own `sun.sun` entity. At
    48.78N / 137 m that is sunset +139 s and sunrise -140 s.

  `calculation.py` reached through `SunData.location` directly rather than using the
  properties, so it now goes through new `solar_azimuth_for()` / `solar_elevation_for()`
  helpers that accept a caller-supplied `DatetimeIndex`.

- **`is_summer` and `is_winter` could both be true.** The coordinator reported this at
  WARNING level as a `temp_high`/`temp_low` misconfiguration. It was not: `is_summer` is
  driven by `predictive_heat`, a statement about later today, while `is_winter` is a
  statement about right now. Any current temperature between `temp_summer_outside` and
  `temp_low` therefore satisfies both on a day forecast to be hot. On a ten-entry
  production install the overlap band was 65-66 F for eight entries and 65-68 F for two,
  and outside temperature sat inside it for 2.1 and 4.9 hours per day respectively across
  eleven days. `is_winter` now yields to `is_summer`, because rejecting heat is the point
  of the predictive check, and the message becomes a debug-level trip-wire on the
  invariant rather than a warning that sent users after the wrong setting.

- **`weather.get_forecasts` called once per config entry for the same weather entity.**
  Each coordinator kept a private 15-minute cache, but entries generally all name the same
  weather entity and every coordinator refreshed in the same event-loop tick. Recorder on
  the reporting install showed roughly 920-950 calls/day against one weather entity in
  same-second bursts of up to ten. The cache moves to `hass.data` keyed by entity id with
  an `asyncio.Lock` so simultaneous refreshes coalesce: 960/day to 96/day at ten entries,
  with no change to the TTL, the daily/twice_daily fallback, or the fail-to-`None`
  behaviour.

- **`is_sunny` overcast refinement.** High cloud percentage only forces overcast when the
  weather condition is itself overcast-like. Previously applied in place on a live install
  and committed here.

### Added

- `tests/test_sun_observer.py` — pins the `get_astral_observer` migration, including the
  UTC-conversion trap that silently shifts solar elevation.
- `tests/test_season_exclusivity.py` — asserts `is_summer` and `is_winter` are mutually
  exclusive across the temperature/forecast domain, and that genuine cold and genuine heat
  still select winter and summer.
- `tests/test_forecast_cache_sharing.py` — asserts ten coordinators sharing one weather
  entity produce exactly one service call, that the cache is served on repeat, and that a
  fetch happens again once the TTL expires.

### Notes

- Supersedes v0.3.14, which carried the same three integration fixes but failed CI on
  ruff `UP017` and did not include the test-stub, version, or changelog updates. Use
  v0.3.15.
- `astral` is now declared in `manifest.json` requirements, matching upstream, because
  `sun.py` imports it directly rather than via `homeassistant.helpers.sun`.

---

## [0.3.13] — 2026-08-12

### Fixed

- **Manual override latches when you stop a shade during an adaptive drive.** `wait_for_target` previously swallowed every settled report until the 90 s timeout, and disabling detection popped `target_call` while leaving that wait flag set, so later moves never latched. A travel→settled report off the commanded target now marks manual and drops the stale target. Mid-travel `opening`/`closing`, and `open`→`open` position ticks during a commanded drive, are still ignored. Cover events before switch restore no longer consume command-tracking.

---

## [0.3.12] — 2026-07-28

### Fixed

- **Summer climate mode no longer ignores overcast / dim conditions.** The lux / irradiance / `is_sunny` brightness gate previously ran only when `not is_summer`, so cloud cover above 65% (or a non-matching weather state) still drove anti-glare geometry or force-close to 0%. The gate now applies in summer for both presence and no-presence paths (normal and tilt). Winter solar-gain open is unchanged.
- **Default weather allow-list no longer includes `cloudy`.** New setups default to `sunny` / `partlycloudy` / `clear`. Existing entries keep their stored list — remove `cloudy` from Configure → Weather if weather-state fallback was treating overcast as sunny.

### Added

- Regression tests in `tests/test_climate_cloud_gate.py` for summer + 90% cloud on normal and tilt paths.

---

## [0.3.11] — 2026-07-07

### Fixed

- **Covers returning from `unavailable` are no longer marked "manually controlled".** `async_check_cover_state_change` filtered only `unknown`; a cover reconnecting (ESPHome/ZHA blip, HA restart) re-reported its position and, when it differed from the calculated state by more than `manual_threshold`, was latched as manual for the full reset duration (3–12 h on real configs). Verified in production: a latch timestamp matched an `unavailable → open` transition to the second. This froze sun tracking so covers appeared to "just open and close". Both directions of availability transitions are now skipped.
- **Wait-for-target timeout no longer discards the commanded-target exemption.** Covers slower than the 90 s timeout (e.g. group entities aggregating several shades) had `target_call` popped mid-travel, so their eventual settle report was misclassified as a manual move. Timeout now clears only the wait flag; the target is consumed on settle or replaced by the next drive.
- **Manual-override duration select is honest about hours-based durations.** Durations stored by the options-flow DurationSelector (e.g. `{"hours": 3}`) displayed as "none" because only the `minutes` key was read; the select now computes total minutes and shows no selection when the stored duration has no matching option. It never rewrites the stored duration unless the user actively picks an option (previously constructing a selection silently replaced a 12 h duration with minutes-only values).

### Added

- **INFO-level operational logging:** marking a cover manual (with reported/calculated positions and the effective pause duration), clearing a latch, and — once per latch — skipping an adaptive drive because of manual override. Frozen covers are now diagnosable from the HA log instead of requiring storage inspection.
- **Lifecycle regression tests** (`tests/test_manual_detection_lifecycle.py`) replaying the production event sequences from the 2026-07-07 investigation: availability blip, slow group traverse past the timeout, genuine external drive (must still latch), settle-then-drift classification, and duration-select honesty.
- **Runbooks:** `docs/runbooks/production-verification.md` (post-deploy checks with the exact recorder queries and pass criteria) and a mandatory remote-sync pre-flight in `docs/runbooks/release.md` / `AGENTS.md`.

---

## [0.3.10] — 2026-07-02

### Fixed

- **Manual override duration "none" now means never auto-reset.** `reset_if_needed` previously treated a zero duration as "reset on the next refresh", so the "Disabled" select option effectively disabled manual-override latching instead of the auto-reset. Manual reset via the reset button is unaffected.
- **Settle tolerance floor.** Both `process_entity_state_change` and the manager's commanded-target guard now apply `MIN_SETTLE_TOLERANCE` (5%) as a floor over `manual_threshold`. A threshold of 0–4 could previously leave `wait_for_target` stuck on covers (ZHA/Tuya) that settle a few percent off the commanded position, suppressing later manual-override detection.
- **Interpolation falsy-zero and double-snap.** `interpolate_states` discarded a configured start/end value of `0` as "unset" (`if self.start_value and self.end_value`), and the two independent endpoint-snap `if` blocks could double-snap when `new_range[-1] == 0`. Endpoints are now checked with `is not None` and snapping uses `elif`.

### Added

- Regression tests for all three fixes: zero/elapsed/unelapsed reset semantics, `settle_tolerance` floor, low-threshold settle, and interpolation zero-endpoint/snapping/passthrough (48 tests total).

---

## [0.3.9] — 2026-06-30

### Added

- Added repo-native process artifacts to speed future delivery:
  - `AGENTS.md`
  - `.cursor/rules/*`
  - `.cursor/skills/*`
  - `docs/specs/*`
  - `docs/runbooks/*`
- Added `scripts/check`, `scripts/test`, and `scripts/validate_release_metadata.py`.
- Added CI workflow (`.github/workflows/ci.yml`) to run lint + tests on PRs/pushes.
- Updated contribution and issue templates for this fork's actual workflow.
- Aligned toolchain/dependency surfaces (`requirements-dev.txt`, `.pre-commit-config.yaml`) for `pre-commit` and `ruff`, and added explicit `pytest` to `requirements-dev.txt` for clean-environment CI/test execution.
- Hardened CI workflow with least-privilege permissions and SHA-pinned GitHub Actions.
- Added unit tests for `scripts/validate_release_metadata.py`.

---

## [0.3.8] — 2026-06-29

### Fixed

- **Startup manual persistence:** prevented persisted manual holds from being reset during early startup before switch entities finish restoring.
- **Timer lifecycle:** cancel point-in-time listeners (end-time and window-latch release) on unload/reload to prevent stale coordinator callbacks.
- **Config flow persistence:** initial create-entry now preserves all collected options including `end_time`, `end_entity`, `return_sunset`, `window_entity`, `window_open_hold`, `cloud_coverage_entity`, and min/max-limit toggle flags.
- **Manual-detection reliability:** wait-for-target now clears with tolerance and stale wait states are timed out/cleared so manual detection cannot become permanently suppressed.
- **Manual-detection ordering:** when a cover reaches an integration-commanded target within tolerance, target metadata now remains available long enough for manager-side guards to suppress false manual detections, then gets consumed.
- **Forecast retry behavior:** weather-forecast cache now retries quickly after transient failures/unavailable weather entities (short failure TTL) while keeping a longer success cache TTL.
- **Coordinator resilience:** wrapped coordinator update failures in `UpdateFailed`, added safe fallback when `sun.sun` attributes are unavailable, and guarded entities against `coordinator.data is None`.
- **Climate control warning branch:** reordered `is_summer` / `is_winter` branching so the inverted-threshold warning path executes when both evaluate true.
- **`_end_time` parsing guard:** avoid `.time()` on `None` when end-time parsing fails.
- **Switch restore wiring:** `switch.async_added_to_hass` now calls `super()` so coordinator subscriptions are correctly attached.
- **No-switch startup gate:** entries with zero switch entities now mark startup restore as complete instead of deadlocking first-refresh handling.

### Changed

- **Manual override duration select:** removed unsupported `sunset` option; legacy `9999` minute values now normalize to `240_min`.
- **Manual override duration runtime normalization:** legacy `9999` sentinel values now normalize to 240 minutes for manager reset timing as well as UI display.
- **Diagnostics output:** config/options entity identifiers are redacted, and runtime diagnostics now report counts/flags (not raw entity IDs) for safer support exports.
- **Manifest hygiene:** reduced hard dependencies to `sun`, moved optional integrations to `after_dependencies`, and kept required runtime package `pandas` declared.
- **Config flow unique IDs:** user-entered names are normalized (whitespace collapsed to underscores) before unique-id generation.
- **Python compatibility:** added `from __future__ import annotations` in `calculation.py` for Python 3.9 compatibility in typed annotations.
- **Test baseline:** expanded from 13 to 33 tests with new coverage for coordinator hardening, aware-datetime time-window safety, forecast retry fallback behavior, config-flow persistence/unique-id normalization, diagnostics runtime redaction/summaries, window-latch scheduler cleanup, and climate-state clipping.

---

## [0.3.7] — 2026-06-25

Lower-priority bug fixes from a 4-model adversarial code review of v0.3.6.

### Fixed

**`coordinator.py` — `async_timed_refresh`**
- Midnight end-times (00:00) now fire correctly. Previously the raw string was compared without applying the `+1 day` rollover that `_end_time` uses, causing midnight end-times to always be treated as past and never trigger.
- Trigger window changed from strict `<= 1s` to `abs(delta) <= 60s` so event-loop pressure no longer causes the callback to silently skip.
- Added `None` guard on `get_datetime_from_str` result — unparseable end-time entity states now return early instead of crashing.

**`coordinator.py` — `climate_mode_data`**
- Changed two independent `if` blocks to `if/elif` so `"winter"` cannot silently override `"summer"` when both are simultaneously `True` (possible when `temp_high < temp_low` is misconfigured).
- Logs a `warning` when both `is_summer` and `is_winter` are `True` so the user knows their thresholds are inverted.

**`calculation.py` — `solar_times()`**
- Snapshots `sun_data.times` once and drives both azimuth, elevation, and `set_index` from the same `DatetimeIndex`. Previously three separate `times` calls could yield misaligned arrays if a midnight boundary was crossed mid-call.

**`sun.py` — `solar_azimuth` / `solar_elevation`**
- Simplified now that `solar_times()` owns the shared snapshot.
- Removed an inaccurate comment claiming a local variable assignment was an optimization (it was a no-op — Python evaluates a `for ... in <expr>` iterable exactly once).

**`helpers.py` — `get_datetime_from_str`**
- Now returns `None` instead of raising `ValueError`/`OverflowError` when a non-datetime sensor state is configured for start/end time entities. All callers already guard against `None` before arithmetic.

---

## [0.3.6] — 2026-06-25

Full code review pass. 22 fixes across all source files — no new features.

### Fixed — Crashes

| File | Bug | Fix |
|------|-----|-----|
| `coordinator.py` | `get_blind_data` used three independent `if` blocks — unknown cover type raised `UnboundLocalError` | Changed to `if/elif/else` with explicit `ValueError` |
| `coordinator.py` | `async_timed_refresh` left `time` unbound when both `end_time` and `end_time_entity` were `None` | Initialize to `None`; added early return |
| `coordinator.py` | `async_check_cover_state_change` had no guard for `new_state=None` (fires when cover entity removed from HA) | Added early return |
| `coordinator.py` | `handle_state_change` called `abs(target - new_position)` / `abs(our_state - new_position)` without checking `new_position` for `None` (mid-travel or unavailable cover) | Guarded both arithmetic sites; added early return |
| `coordinator.py` | `after_start_time` entity path crashed with `TypeError` (`now >= None`) when start-time entity was unavailable | Added `None` guard before datetime comparison; returns `False` on unavailable entity |
| `coordinator.py` | `async_timed_refresh`: entity unavailability overwrote the valid config fallback with `None`, skipping the timed refresh | Entity value only applied when non-`None`; static config retained as fallback |
| `calculation.py` | `lux` / `irradiance` called `float(None)` when sensor unavailable | Added `None` guard + `try/except (TypeError, ValueError)` |
| `calculation.py` | `get_current_temperature` called `float()` unguarded on inside and outside temperature values | Wrapped both paths in `try/except` |
| `switch.py` | `len(config_entry.options.get(CONF_ENTITIES))` raised `TypeError` when key absent | Added `[]` default |

### Fixed — Logic / Behavioral

| File | Bug | Fix |
|------|-----|-----|
| `coordinator.py` | `after_start_time` — `self._start_time` was a dead no-op expression instead of the intended assignment | Assignment restored |
| `coordinator.py` | `control_method` never reset between update cycles — a summer→neutral transition left the sensor permanently showing `"summer"` | Reset to `"intermediate"` at the start of each `climate_mode_data()` call |
| `coordinator.py` | `climate_mode_data` constructed `ClimateCoverState` twice per update cycle, running the full decision tree twice | Reuse single instance |
| `coordinator.py` | `button.py` — on 30s timeout, `wait_for_target` and `target_call` left dirty, permanently suppressing manual-override detection | Clear both dicts for the entity on timeout |
| `calculation.py` | `outside_high` returned `True` when sensor unavailable (biasing `is_summer` during outages) AND returned `False` when no outdoor threshold configured (breaking summer mode for users without outdoor sensor) | Split into two cases: `temp_summer_outside is None` → `True` (no gate configured); `outside_temperature is None` → `False` (gate configured, sensor offline) |
| `__init__.py` | `CONF_START_ENTITY` missing from state-change listener list — dynamic start-time entity changes never triggered a refresh | Added alongside `CONF_END_ENTITY` |

### Fixed — Quality

| File | Fix |
|------|-----|
| `__init__.py` | Removed dead `async_initialize_integration` function (never called anywhere) |
| `button.py` | Unbounded busy-wait loop capped at 30s with `warning` log |
| `calculation.py` | `datetime.utcnow()` deprecated in Python 3.12 — replaced with `datetime.now(_dt.UTC)` |
| `helpers.py` | `ignoretz=True` silently discarded timezone info from HA `input_datetime` strings — now converts aware strings to local naive datetime |
| `coordinator.py` | `check_position` log message incorrectly said "Cover is already at position" when the entity was actually unavailable — corrected |

---

## [0.3.0b2] — 2026-06-24

- **README:** full NET Fork install/deploy docs, changelog, tests, corrected HACS/repo URLs and badges

---

## [0.3.0b1] — 2026-06-24

- **Manual override persistence:** `manual_control` and `manual_control_time` stored in HA `Store` (`adaptive_cover.{entry_id}.manual_state`); restored before first coordinator refresh after HA restart. Fixes shades reopening to calculated positions after reboot when they were manually held.
- **Startup guard:** cover position drives deferred until all switch entities report restored state (`expected_restore_ids` / `mark_switch_restored` on coordinator).
- **HACS/manifest:** renamed to **Adaptive Cover (NET Fork)**; docs and issue tracker point at this repo.
- **Tests:** `tests/test_coordinator_manual_persist.py` (13 tests covering Store load/save, malformed timestamps, switch-restore gate).

---

## Prior NET Fork commits

- **Window-open latch:** `_last_window_open_ts` holds covers at max open for `window_open_hold` seconds after a contact sensor closes, guarding against flaky sensors.
- **Winter overrides anti-glare** in `normal_with_presence` climate path — cold weather always opens covers for solar gain regardless of brightness sensors.
- **Multi-window sensors:** `window_entity` accepts a list; separate `cloud_coverage_entity` source for WeatherFlow and similar.
- **Config flow:** legacy single-string `window_entity` coerced to list for multi-select UI.
- **Forecast-based summer detection:** uses `weather.get_forecasts` service (HA 2024.4+ API) to predict peak heat before it arrives.
- **Cloud coverage deadband:** 35–65% deadband prevents thrashing; dedicated `cloud_coverage_entity` takes priority over weather entity attribute.
