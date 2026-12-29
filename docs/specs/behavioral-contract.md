# Behavioral Contract — Adaptive Cover

This document defines runtime behavior that should remain stable across feature work.

## Core invariants

| Area | Contract |
|---|---|
| Manual override persistence | Manual-control state survives Home Assistant restart and is restored before first coordinator drive. |
| Startup gating | First automatic drive is deferred until expected switch restore is complete; empty switch set marks restored immediately. |
| Wait-for-target safety | Integration-commanded moves set wait state and a real per-cover timeout. `opening`/`closing` while a command is in flight (including after wait timeout) are not manual. `open`→`open` / `closed`→`closed` position ticks during wait are not manual. A travel→settled report off the commanded target latches manual and drops the stale target. Settling on-target (within settle tolerance) is not manual; the last target remains available so duplicate settle reports are also exempt. Stale waits clear by timeout without discarding the commanded-target exemption, even when no new event arrives. Toggles-off and a missing target clear wait and target together. Cover events before switch restore do not consume command-tracking. |
| Moving together | Every drive path commands all covers in the entry at once. A failed command is retried after 5 s, at most three times. A newer command, unload, manual override, Toggle Control off, or the window/door opening or closing ends the retries. While a window/door stays open, retries ignore manual override and Toggle Control. |
| Window/door safety | A missing, `unknown`, or `unavailable` contact keeps its last known state, so a sensor outage never opens a cover by itself. While such a contact has no last known state (nothing seen since start), no cover command is sent in either direction. A contact last seen open stays enforced. The safe-open target outranks Toggle Control, manual override detection, timed moves, and calculated sun/climate targets. Cover movement away from that target reasserts safety without latching manual override, and the published position sensor reports the same effective target. After a transition to explicit `off`, a timed refresh releases the close hold; stale timers are canceled on reschedule, reopen, and unload. |
| Climate brightness gate | Outside winter, lux-dim / irradiance-dim / not-sunny (cloud coverage or weather allow-list) uses default position, including in summer; summer force-close and transparent-blind close require sunny. |
| Seasonal threshold hysteresis | Summer and winter are entered at their documented thresholds and left only after the reading clears them by `SEASON_TEMP_HYSTERESIS`. Inside the band the previously selected season holds, so sensor dither across a threshold cannot cycle covers between winter's fully-open target and summer's anti-glare geometry. The held season comes from the coordinator's last `control_method`; no remembered season evaluates every threshold at its nominal edge. |
| Predictive heat scope | Today's forecast high argues for summer only while that heat is still ahead: it is ignored once solar elevation is below `PREDICTIVE_HEAT_MIN_ELEVATION`, and when no elevation is supplied it is honored rather than inferred away. Measured heat is never gated on elevation — a room above `temp_high` reports summer at any sun position. |
| Tracked inputs | Every entity that steers a position — inside and **outside** temperature, presence, weather, cloud coverage, start/end time, window contacts, and `sun.sun` — is registered for state-change updates, deduplicated so one entity serving two roles refreshes once. An input read during an update but not tracked reacts only when some other tracked entity happens to change. |
| Cloud coverage thresholds | A numeric cloud reading is read in bands: at or above 90% it is not sunny regardless of the weather condition string; above 65% it is not sunny only if the condition string is also overcast-like, otherwise the weather allow-list decides; below 35% it is sunny. Between 35% and 65% the allow-list decides. With no allow-list configured, a numeric reading decides (sunny at or below 65%). A non-numeric reading is ignored and logged, never silently swallowed. |
| Solar date resolution | "Today" for the solar grid, sunrise, and sunset is resolved in Home Assistant's configured timezone, never the OS process timezone. The daily solar grid is computed at most once per local day, keyed on the local date it was built for rather than on its own result. |
| Polar day and night | On a day with no horizon crossing, sunrise/sunset resolve to None rather than raising, and the sunset gate falls back to the sun's actual elevation: night exactly when the sun is below the horizon. |
| Time window checks | Start/end checks must handle aware/naive datetimes safely and treat unparseable values as non-driving conditions rather than crashes. |
| Forecast fallback | Forecast caching uses longer TTL for successful fetches and shorter retry TTL after failures/unavailable entities. |
| Diagnostics safety | Diagnostics redact configured entity references and expose runtime summaries without raw entity identifiers. |

## Change policy

If a change intentionally alters one of these behaviors:

1. Update this file.
2. Add/adjust regression tests.
3. Record the change in `CHANGELOG.md` and relevant `README.md` sections.
