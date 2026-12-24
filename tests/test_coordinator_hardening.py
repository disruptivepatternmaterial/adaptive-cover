"""Coordinator hardening regression tests."""

from __future__ import annotations

import asyncio
import datetime as dt
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.adaptive_cover.const import DOMAIN
from custom_components.adaptive_cover.coordinator import (
    _FORECAST_CACHE_KEY,
    SHARED_DATA_KEY,
    AdaptiveCoverManager,
    AdaptiveDataUpdateCoordinator,
    StateChangedData,
    settle_tolerance,
)

UTC = getattr(dt, "UTC", dt.timezone.utc)  # noqa: UP017


def _coordinator_shell() -> AdaptiveDataUpdateCoordinator:
    """Create a coordinator instance without running __init__."""
    return AdaptiveDataUpdateCoordinator.__new__(AdaptiveDataUpdateCoordinator)


def _run(coro):
    """Run async test helpers without pytest-asyncio."""
    return asyncio.get_event_loop().run_until_complete(coro)


def _discard_coro(coro):
    """Consume coroutine objects passed into mocked async_create_task."""
    if asyncio.iscoroutine(coro):
        coro.close()


def test_update_manager_preserves_manual_state_before_restore() -> None:
    """Persisted manual state should survive startup until switches restore."""
    coordinator = _coordinator_shell()
    coordinator.manager = MagicMock()
    coordinator.manager.manual_controlled = ["cover.kitchen"]
    coordinator.entities = ["cover.kitchen"]
    coordinator._switches_restored = False
    coordinator._manual_toggle = None

    coordinator._update_manager_and_covers()

    coordinator.manager.add_covers.assert_called_once_with(["cover.kitchen"])
    coordinator.manager.reset.assert_not_called()


def test_update_manager_resets_only_when_manual_toggle_off_after_restore() -> None:
    """Manual-reset sweep should only happen after restore and toggle=off."""
    coordinator = _coordinator_shell()
    coordinator.manager = MagicMock()
    coordinator.manager.manual_controlled = ["cover.office"]
    coordinator.entities = ["cover.office"]
    coordinator._switches_restored = True
    coordinator._manual_toggle = False

    coordinator._update_manager_and_covers()

    coordinator.manager.reset.assert_called_once_with("cover.office")


def test_set_expected_switch_ids_empty_marks_restored() -> None:
    """Entries with no switches should not deadlock first refresh."""
    coordinator = _coordinator_shell()
    coordinator.expected_restore_ids = set()
    coordinator._switches_restored = False
    coordinator.logger = MagicMock()
    coordinator.hass = MagicMock()
    coordinator.hass.async_create_task = MagicMock(side_effect=_discard_coro)
    coordinator.async_refresh = AsyncMock()

    coordinator.set_expected_switch_ids(set())

    assert coordinator._switches_restored is True
    coordinator.hass.async_create_task.assert_called_once()


def test_end_time_guard_handles_unparseable_string() -> None:
    """_end_time should return None when end_time cannot be parsed."""
    coordinator = _coordinator_shell()
    coordinator.end_time_entity = None
    coordinator.end_time = "not-a-time"

    with patch(
        "custom_components.adaptive_cover.coordinator.get_datetime_from_str",
        return_value=None,
    ):
        assert coordinator._end_time is None


def test_before_end_time_handles_aware_datetime() -> None:
    """before_end_time should not raise on tz-aware end-time values."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator.end_time_entity = None
    coordinator.end_time = "22:00:00"

    with patch(
        "custom_components.adaptive_cover.coordinator.get_datetime_from_str",
        return_value=dt.datetime.now(UTC) + dt.timedelta(minutes=5),
    ):
        assert coordinator.before_end_time is True


def test_after_start_time_handles_aware_datetime() -> None:
    """after_start_time should compare safely against tz-aware start times."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator.start_time_entity = None
    coordinator.start_time = "06:00:00"

    with patch(
        "custom_components.adaptive_cover.coordinator.get_datetime_from_str",
        return_value=dt.datetime.now(UTC) - dt.timedelta(minutes=5),
    ):
        assert coordinator.after_start_time is True


def test_process_entity_state_change_clears_target_with_tolerance() -> None:
    """Wait state should clear while preserving target for manager guard."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator._cover_type = "cover_blind"
    coordinator.ignore_intermediate_states = False
    coordinator.manual_threshold = 5
    coordinator.wait_for_target = {"cover.kitchen": True}
    coordinator.target_call = {"cover.kitchen": 100}
    coordinator._wait_for_target_started_at = {"cover.kitchen": time.monotonic()}
    coordinator._WAIT_FOR_TARGET_TIMEOUT_S = 90
    coordinator.state_change_data = StateChangedData(
        "cover.kitchen",
        old_state=SimpleNamespace(state="open", attributes={"current_position": 90}),
        new_state=SimpleNamespace(state="open", attributes={"current_position": 99}),
    )

    coordinator.process_entity_state_change()

    assert coordinator.wait_for_target["cover.kitchen"] is False
    assert coordinator.target_call["cover.kitchen"] == 100
    assert "cover.kitchen" not in coordinator._wait_for_target_started_at


def test_process_entity_state_change_clears_wait_when_target_missing() -> None:
    """A stuck wait with target None must not suppress later manual detection."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator._cover_type = "cover_blind"
    coordinator.ignore_intermediate_states = False
    coordinator.manual_threshold = 5
    coordinator.wait_for_target = {"cover.kitchen": True}
    coordinator.target_call = {}
    coordinator._wait_for_target_started_at = {"cover.kitchen": time.monotonic()}
    coordinator._WAIT_FOR_TARGET_TIMEOUT_S = 90
    coordinator.state_change_data = StateChangedData(
        "cover.kitchen",
        old_state=SimpleNamespace(state="open", attributes={"current_position": 100}),
        new_state=SimpleNamespace(state="closed", attributes={"current_position": 0}),
    )

    coordinator.process_entity_state_change()

    assert coordinator.wait_for_target["cover.kitchen"] is False
    assert "cover.kitchen" not in coordinator._wait_for_target_started_at


def test_toggles_off_clears_wait_and_target() -> None:
    """Disabled detection must drop wait_for_target together with target_call."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator._manual_toggle = False
    coordinator._control_toggle = True
    coordinator._switches_restored = True
    coordinator.cover_state_change = True
    coordinator.wait_for_target = {"cover.kitchen": True}
    coordinator.target_call = {"cover.kitchen": 100}
    coordinator._wait_for_target_started_at = {"cover.kitchen": time.monotonic()}
    coordinator.manager = MagicMock()
    coordinator.state_change_data = StateChangedData(
        "cover.kitchen",
        old_state=SimpleNamespace(state="open", attributes={"current_position": 100}),
        new_state=SimpleNamespace(state="closed", attributes={"current_position": 0}),
    )

    _run(coordinator.async_handle_cover_state_change(100, {}))

    assert coordinator.wait_for_target["cover.kitchen"] is False
    assert "cover.kitchen" not in coordinator.target_call
    coordinator.manager.handle_state_change.assert_not_called()


def test_pre_restore_cover_change_preserves_wait_and_target() -> None:
    """Cover events before switch restore must not consume command-tracking."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator._manual_toggle = None
    coordinator._control_toggle = None
    coordinator._switches_restored = False
    coordinator.cover_state_change = True
    coordinator.wait_for_target = {"cover.kitchen": True}
    coordinator.target_call = {"cover.kitchen": 100}
    coordinator._wait_for_target_started_at = {"cover.kitchen": time.monotonic()}
    coordinator.manager = MagicMock()
    coordinator.state_change_data = StateChangedData(
        "cover.kitchen",
        old_state=SimpleNamespace(state="open", attributes={"current_position": 100}),
        new_state=SimpleNamespace(state="closed", attributes={"current_position": 0}),
    )

    _run(coordinator.async_handle_cover_state_change(100, {}))

    assert coordinator.wait_for_target["cover.kitchen"] is True
    assert coordinator.target_call["cover.kitchen"] == 100
    coordinator.manager.handle_state_change.assert_not_called()


def test_settle_tolerance_enforces_floor() -> None:
    """manual_threshold below 5 must not shrink the settle tolerance."""
    assert settle_tolerance(None) == 5
    assert settle_tolerance(0) == 5
    assert settle_tolerance(3) == 5
    assert settle_tolerance(10) == 10


def test_process_entity_state_change_settles_with_low_threshold() -> None:
    """A cover settling 2% off target must clear wait even with threshold=1."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator._cover_type = "cover_blind"
    coordinator.ignore_intermediate_states = False
    coordinator.manual_threshold = 1
    coordinator.wait_for_target = {"cover.kitchen": True}
    coordinator.target_call = {"cover.kitchen": 100}
    coordinator._wait_for_target_started_at = {"cover.kitchen": time.monotonic()}
    coordinator._WAIT_FOR_TARGET_TIMEOUT_S = 90
    coordinator.state_change_data = StateChangedData(
        "cover.kitchen",
        old_state=SimpleNamespace(state="open", attributes={"current_position": 90}),
        new_state=SimpleNamespace(state="open", attributes={"current_position": 98}),
    )

    coordinator.process_entity_state_change()

    assert coordinator.wait_for_target["cover.kitchen"] is False
    assert "cover.kitchen" not in coordinator._wait_for_target_started_at


def test_interpolate_states_zero_endpoint_not_discarded() -> None:
    """start_value=0 is a real configured endpoint (falsy-zero fix)."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator.start_value = 0
    coordinator.end_value = 80
    coordinator.normal_list = None
    coordinator.new_list = None

    assert coordinator.interpolate_states(50) == 40


def test_interpolate_states_endpoint_snapping() -> None:
    """Range edges snap to full close/open exactly once (elif fix)."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator.start_value = 20
    coordinator.end_value = 80
    coordinator.normal_list = None
    coordinator.new_list = None

    assert coordinator.interpolate_states(0) == 0
    assert coordinator.interpolate_states(100) == 100
    assert coordinator.interpolate_states(50) == 50


def test_interpolate_states_no_config_passthrough() -> None:
    """Without configured ranges, the state passes through unchanged."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator.start_value = None
    coordinator.end_value = None
    coordinator.normal_list = None
    coordinator.new_list = None

    assert coordinator.interpolate_states(42) == 42


def test_process_entity_state_change_timeout_clears_wait_keeps_target() -> None:
    """Timeout clears wait state but must keep the commanded-target exemption.

    Slow covers (group entities aggregating several shades) legitimately
    exceed the timeout mid-travel; dropping the target here caused their
    eventual settle report to be misclassified as a manual move.
    """
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator._cover_type = "cover_blind"
    coordinator.ignore_intermediate_states = False
    coordinator.manual_threshold = 1
    coordinator.wait_for_target = {"cover.office": True}
    coordinator.target_call = {"cover.office": 100}
    coordinator._wait_for_target_started_at = {"cover.office": time.monotonic() - 120}
    coordinator._WAIT_FOR_TARGET_TIMEOUT_S = 90
    coordinator.state_change_data = StateChangedData(
        "cover.office",
        old_state=SimpleNamespace(state="open", attributes={"current_position": 95}),
        new_state=SimpleNamespace(state="open", attributes={"current_position": 20}),
    )

    coordinator.process_entity_state_change()

    assert coordinator.wait_for_target["cover.office"] is False
    assert coordinator.target_call["cover.office"] == 100
    assert "cover.office" not in coordinator._wait_for_target_started_at
    coordinator.logger.warning.assert_called_once()


def test_pos_sun_fallback_when_sun_entity_missing() -> None:
    """pos_sun should use safe fallback values when sun.sun is unavailable."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda _entity_id: None),
    )

    assert coordinator.pos_sun == [0.0, -90.0]


def test_manager_retains_last_target_to_ignore_duplicate_settle_reports() -> None:
    """Repeated reports at our last target must not become manual movement."""
    manager = AdaptiveCoverManager.__new__(AdaptiveCoverManager)
    manager.covers = {"cover.kitchen"}
    manager.manual_control = {}
    manager.manual_control_time = {}
    manager.reset_duration = dt.timedelta(minutes=15)
    manager.logger = MagicMock()
    manager.mark_manual_control = MagicMock()
    manager.set_last_updated = MagicMock()

    event = StateChangedData(
        "cover.kitchen",
        old_state=SimpleNamespace(state="open", attributes={"current_position": 20}),
        new_state=SimpleNamespace(
            state="open",
            attributes={"current_position": 99},
            last_updated=SimpleNamespace(),
        ),
    )
    target_call = {"cover.kitchen": 100}

    manager.handle_state_change(
        states_data=event,
        our_state=40,
        blind_type="cover_blind",
        allow_reset=False,
        wait_target_call={"cover.kitchen": False},
        manual_threshold=5,
        target_call=target_call,
    )

    assert target_call["cover.kitchen"] == 100
    manager.mark_manual_control.assert_not_called()

    manager.handle_state_change(
        states_data=event,
        our_state=40,
        blind_type="cover_blind",
        allow_reset=False,
        wait_target_call={"cover.kitchen": False},
        manual_threshold=5,
        target_call=target_call,
    )

    assert target_call["cover.kitchen"] == 100
    manager.mark_manual_control.assert_not_called()


def test_window_latch_listener_replaced_on_reschedule() -> None:
    """Scheduling a new latch release should cancel stale listener handles."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator.window_open_hold = 300
    coordinator.window_entities = ["binary_sensor.kitchen_window"]
    stale_cancel = MagicMock()
    coordinator._window_latch_listeners = [stale_cancel]
    coordinator.hass = MagicMock()
    coordinator.async_refresh = AsyncMock()
    coordinator.state_change = False

    new_cancel = MagicMock()
    event = SimpleNamespace(
        data={
            "entity_id": "binary_sensor.kitchen_window",
            "old_state": SimpleNamespace(state="on"),
            "new_state": SimpleNamespace(state="off"),
        }
    )

    with patch(
        "custom_components.adaptive_cover.coordinator.async_track_point_in_time",
        return_value=new_cancel,
    ):
        _run(coordinator.async_check_entity_state_change(event))

    stale_cancel.assert_called_once()
    assert coordinator._window_latch_listeners == [new_cancel]
    coordinator.async_refresh.assert_awaited_once()


def test_unavailable_recovery_from_known_closed_does_not_start_hold() -> None:
    """A sensor blip must not create an unnecessary five-minute motor cycle."""
    coordinator = _coordinator_shell()
    coordinator.logger = MagicMock()
    coordinator.window_open_hold = 300
    coordinator.window_entities = ["binary_sensor.kitchen_window"]
    coordinator._window_known_states = {"binary_sensor.kitchen_window": "off"}
    coordinator._last_window_open_ts = None
    coordinator._window_latch_listeners = []
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=MagicMock(return_value=SimpleNamespace(state="off")))
    )
    coordinator.async_refresh = AsyncMock()
    coordinator.state_change = False
    unavailable_event = SimpleNamespace(
        data={
            "entity_id": "binary_sensor.kitchen_window",
            "old_state": SimpleNamespace(state="off"),
            "new_state": SimpleNamespace(state="unavailable"),
        }
    )
    recovered_event = SimpleNamespace(
        data={
            "entity_id": "binary_sensor.kitchen_window",
            "old_state": SimpleNamespace(state="unavailable"),
            "new_state": SimpleNamespace(state="off"),
        }
    )

    with patch(
        "custom_components.adaptive_cover.coordinator.async_track_point_in_time"
    ) as track:
        _run(coordinator.async_check_entity_state_change(unavailable_event))
        _run(coordinator.async_check_entity_state_change(recovered_event))

    track.assert_not_called()
    assert coordinator._last_window_open_ts is None
    assert coordinator.is_window_open is False


def _window_state_coordinator(raw_state: str | None) -> AdaptiveDataUpdateCoordinator:
    """Build the minimum coordinator state needed by the door interlock."""
    coordinator = _coordinator_shell()
    state = None if raw_state is None else SimpleNamespace(state=raw_state)
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=MagicMock(return_value=state))
    )
    coordinator.window_entities = ["binary_sensor.pano_door"]
    coordinator.window_open_hold = 300
    coordinator._last_window_open_ts = None
    coordinator._inverse_state = False
    return coordinator


def test_unreadable_contact_keeps_its_last_known_state() -> None:
    """Missing, unknown, and unavailable contacts must not invent a state."""
    for raw_state in (None, "unknown", "unavailable"):
        for last_known, expected_open in (("off", False), ("on", True)):
            coordinator = _window_state_coordinator(raw_state)
            coordinator._window_known_states = {"binary_sensor.pano_door": last_known}
            assert coordinator.is_window_open is expected_open
            assert coordinator.is_window_state_unknown is False

        never_reported = _window_state_coordinator(raw_state)
        assert never_reported.is_window_open is False
        assert never_reported.is_window_state_unknown is True

    assert _window_state_coordinator("on").is_window_open is True
    assert _window_state_coordinator("off").is_window_open is False


def test_window_interlock_is_the_effective_published_target() -> None:
    """The public target must not advertise a closing command during interlock."""
    coordinator = _window_state_coordinator("on")

    assert coordinator.get_effective_state(4, options={}, window_open=True) == 100
    assert coordinator.get_effective_state(4, options={}, window_open=False) == 4


def test_door_open_enforces_safe_target_with_control_disabled() -> None:
    """Safety outranks adaptive control and an incomplete switch restore."""
    coordinator = _coordinator_shell()
    coordinator._switches_restored = False
    coordinator._control_toggle = False
    coordinator.state_change = True
    coordinator.logger = MagicMock()
    coordinator._async_enforce_window_interlock = AsyncMock()

    _run(coordinator.async_handle_state_change(100, options={}, window_open=True))

    coordinator._async_enforce_window_interlock.assert_awaited_once_with({})
    assert coordinator.state_change is False


def test_cover_drop_during_open_door_reasserts_without_manual_latch() -> None:
    """A shade closing into an open doorway is contested safety, not manual hold."""
    coordinator = _coordinator_shell()
    coordinator._switches_restored = True
    coordinator._manual_toggle = True
    coordinator._control_toggle = True
    coordinator.cover_state_change = True
    coordinator.logger = MagicMock()
    coordinator.manager = MagicMock()
    coordinator.hass = SimpleNamespace(
        states=SimpleNamespace(get=MagicMock(return_value=SimpleNamespace(state="on")))
    )
    coordinator.window_entities = ["binary_sensor.pano_door"]
    coordinator.window_open_hold = 300
    coordinator._last_window_open_ts = None
    coordinator._async_enforce_window_interlock = AsyncMock()
    coordinator.state_change_data = StateChangedData(
        "cover.panoramic_door_center",
        old_state=SimpleNamespace(
            state="closing", attributes={"current_position": 100}
        ),
        new_state=SimpleNamespace(state="open", attributes={"current_position": 4}),
    )

    _run(
        coordinator.async_handle_cover_state_change(100, options={}, window_open=False)
    )

    coordinator.manager.handle_state_change.assert_not_called()
    coordinator._async_enforce_window_interlock.assert_awaited_once_with({})
    assert coordinator.cover_state_change is False


def test_refresh_publishes_window_interlock_target_not_solar_target() -> None:
    """An echo automation must see 100 even when the door opens mid-refresh."""
    coordinator = _window_state_coordinator("on")
    coordinator.hass.states.get.side_effect = [
        SimpleNamespace(state="off"),
        SimpleNamespace(state="on"),
    ]
    coordinator.logger = MagicMock()
    coordinator.first_refresh = False
    coordinator.config_entry = SimpleNamespace(options={})
    coordinator._update_options = MagicMock()
    coordinator.get_blind_data = MagicMock(return_value=object())
    coordinator._update_manager_and_covers = MagicMock()
    coordinator._climate_mode = False
    coordinator._switch_mode = False
    coordinator._use_interpolation = False
    coordinator.climate_state = None
    coordinator.control_method = "intermediate"
    coordinator.manager = SimpleNamespace(
        reset_if_needed=AsyncMock(),
        binary_cover_manual=False,
        manual_controlled=[],
    )
    coordinator.end_time_entity = None
    coordinator.end_time = None
    coordinator._track_end_time = False
    coordinator._scheduled_time = dt.datetime.now()
    coordinator.state_change = False
    coordinator.cover_state_change = False
    coordinator.timed_refresh = False
    coordinator._async_solar_times = AsyncMock(return_value=(None, None))
    normal = SimpleNamespace(
        get_state=MagicMock(return_value=4),
        cover=SimpleNamespace(valid=True),
    )

    with patch(
        "custom_components.adaptive_cover.coordinator.NormalCoverState",
        return_value=normal,
    ):
        data = _run(coordinator._async_refresh_data())

    assert data.states["state"] == 100
    assert data.states["explanation"] == "window_open"


def test_unknown_weather_entity_clears_the_forecast_without_calling_out() -> None:
    """An entity with no state must not leave a stale value behind."""
    coordinator = _coordinator_shell()
    coordinator.hass = SimpleNamespace(
        data={},
        states=SimpleNamespace(get=MagicMock(return_value=None)),
    )
    coordinator.logger = MagicMock()
    coordinator._max_forecast_temp = 25.0

    _run(coordinator._async_update_forecast_max("weather.home"))

    coordinator.hass.states.get.assert_called_once_with("weather.home")
    assert coordinator._max_forecast_temp is None


def test_forecast_failure_uses_short_retry_ttl() -> None:
    """Failures retry after 60 s; successes stay cached for the full 15 minutes.

    The cache lives in hass.data keyed by weather entity, so this drives it
    through several coordinators sharing one store, which is how it is used.
    """
    shared: dict = {}
    calls: list[str] = []

    def _entry(fail: bool) -> AdaptiveDataUpdateCoordinator:
        coordinator = _coordinator_shell()

        async def _async_call(_domain, _service, data, target=None, **_kwargs):
            calls.append(data["type"])
            if fail:
                raise RuntimeError("weather integration unavailable")
            return {
                target["entity_id"]: {
                    "forecast": [
                        {"datetime": "2026-08-27T00:00:00", "temperature": 21.0}
                    ]
                }
            }

        coordinator.hass = SimpleNamespace(
            data=shared,
            services=SimpleNamespace(async_call=_async_call),
            states=SimpleNamespace(
                get=MagicMock(return_value=SimpleNamespace(state="sunny"))
            ),
        )
        coordinator.logger = MagicMock()
        coordinator._max_forecast_temp = None
        return coordinator

    # A total failure tries daily, falls back to twice_daily, and caches nothing.
    failing = _entry(fail=True)
    _run(failing._async_update_forecast_max("weather.home"))
    assert calls == ["daily", "twice_daily"]
    assert failing._max_forecast_temp is None

    cache = shared[DOMAIN][SHARED_DATA_KEY][_FORECAST_CACHE_KEY]["weather.home"]
    assert cache.success is False

    # Inside the 60 s failure window, no new attempt is made.
    cache.fetched_at = dt.datetime.now(UTC) - dt.timedelta(seconds=30)
    calls.clear()
    _run(_entry(fail=True)._async_update_forecast_max("weather.home"))
    assert calls == []

    # Past it, the fetch is retried. 60 s is far shorter than the success TTL,
    # which is the point of having two windows.
    cache.fetched_at = dt.datetime.now(UTC) - dt.timedelta(seconds=90)
    calls.clear()
    recovered = _entry(fail=False)
    _run(recovered._async_update_forecast_max("weather.home"))
    assert calls == ["daily"]
    assert recovered._max_forecast_temp == 21.0
    assert cache.success is True

    # A five-minute-old success is still served from cache, unlike a failure.
    cache.fetched_at = dt.datetime.now(UTC) - dt.timedelta(minutes=5)
    calls.clear()
    cached = _entry(fail=False)
    _run(cached._async_update_forecast_max("weather.home"))
    assert calls == []
    assert cached._max_forecast_temp == 21.0
