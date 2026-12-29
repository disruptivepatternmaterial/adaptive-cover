"""Covers in one entry move together, and a missed command is sent again (#72)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.adaptive_cover.button import AdaptiveCoverButton
from custom_components.adaptive_cover.coordinator import (
    AdaptiveDataUpdateCoordinator,
)
from custom_components.adaptive_cover.switch import AdaptiveCoverSwitch

COVERS = ["cover.left", "cover.center", "cover.right"]
CALL_LATER = "custom_components.adaptive_cover.coordinator.async_call_later"


def _run(coro):
    """Run async test helpers without pytest-asyncio."""
    return asyncio.get_event_loop().run_until_complete(coro)


def _coordinator() -> AdaptiveDataUpdateCoordinator:
    """Return a coordinator for three closed covers with no door contact."""
    c = AdaptiveDataUpdateCoordinator.__new__(AdaptiveDataUpdateCoordinator)
    closed = SimpleNamespace(state="closed", attributes={"current_position": 0})
    c.hass = SimpleNamespace(
        states=SimpleNamespace(get=lambda _entity: closed),
        services=SimpleNamespace(async_call=AsyncMock()),
    )
    c.logger = MagicMock()
    c.manager = MagicMock()
    c.manager.is_cover_manual.return_value = False
    c.entities = list(COVERS)
    c.window_entities = []
    c.manual_threshold = 5
    c.wait_for_target = {}
    c.target_call = {}
    c._cover_type = "cover_blind"
    c._inverse_state = False
    c._control_toggle = True
    c._switches_restored = True
    c._wait_for_target_started_at = {}
    c._command_timeout_listeners = {}
    c._drive_retry_listener = None
    c._drive_retries = 0
    c.async_refresh = AsyncMock()
    return c


def _all_at_once():
    """Return a cover command that only finishes once all three have started."""
    everyone = asyncio.Barrier(len(COVERS))

    async def _command(*_args, **_kwargs):
        await asyncio.wait_for(everyone.wait(), 0.2)

    return AsyncMock(side_effect=_command)


def test_adaptive_drive_starts_every_cover_at_once() -> None:
    """Waiting on one cover must not hold back the others."""
    c = _coordinator()
    c.async_handle_call_service = _all_at_once()
    _run(c.async_handle_state_change(100, options={}))
    c.logger.error.assert_not_called()


def test_startup_drive_starts_every_cover_at_once() -> None:
    """The first drive after a restart moves them together too."""
    c = _coordinator()
    c.async_set_position = _all_at_once()
    c.check_position_delta = lambda *_args: True
    with patch.object(AdaptiveDataUpdateCoordinator, "check_adaptive_time", True):
        _run(c.async_handle_first_refresh(100, options={}))
    c.logger.error.assert_not_called()


def test_timed_drive_starts_every_cover_at_once() -> None:
    """The end-of-day drive moves them together too."""
    c = _coordinator()
    c.async_set_manual_position = _all_at_once()
    _run(c.async_handle_timed_refresh({"sunset_position": 20}))
    c.logger.error.assert_not_called()


def test_interlock_starts_every_cover_at_once() -> None:
    """An open door must not wait for one slow shade to open the rest."""
    c = _coordinator()
    c.async_set_manual_position = _all_at_once()
    _run(c._async_drive_to_max_open({}))


def _entity(cls):
    """Return a button or switch over a mocked coordinator."""
    entity = cls.__new__(cls)
    entity.coordinator = MagicMock()
    entity.coordinator.entities = COVERS
    entity.coordinator.is_window_open = True
    entity.coordinator.wait_for_target = {}
    entity.coordinator.async_refresh = AsyncMock()
    entity.coordinator.async_set_position = _all_at_once()
    entity._config_entry = SimpleNamespace(options={})
    return entity


def test_reset_button_starts_every_cover_at_once() -> None:
    """Resetting a manual hold moves the covers together."""
    button = _entity(AdaptiveCoverButton)
    button._entities = COVERS
    _run(button.async_press())
    assert button.coordinator.manager.reset.call_count == len(COVERS)


def test_control_switch_starts_every_cover_at_once() -> None:
    """Turning control back on moves the covers together."""
    switch = _entity(AdaptiveCoverSwitch)
    switch._key = "control_toggle"
    switch.schedule_update_ha_state = MagicMock()
    _run(switch.async_turn_on())
    switch.coordinator.async_refresh.assert_awaited_once()


def _fail(c: AdaptiveDataUpdateCoordinator, drive) -> MagicMock:
    """Run a drive whose commands get no answer; return the retry scheduler."""
    c.hass.services.async_call = AsyncMock(side_effect=RuntimeError("no answer"))
    c.async_handle_call_service = lambda cover, state, _options: (
        c.async_set_manual_position(cover, state)
    )
    with patch(CALL_LATER) as later:
        _run(drive)
    return later


def test_a_failed_drive_is_recalculated_shortly_after() -> None:
    """A retry must use the door, override and schedule as they are by then."""
    c = _coordinator()
    later = _fail(c, c.async_handle_state_change(100, options={}))
    later.assert_called_once()
    assert c.state_change is False

    _run(later.call_args.args[2](None))

    assert c.state_change is True
    c.async_refresh.assert_awaited_once()


def test_a_failed_end_of_day_drive_is_retried_as_one() -> None:
    """An ordinary refresh does not move covers after the end time."""
    c = _coordinator()
    later = _fail(c, c.async_handle_timed_refresh({"sunset_position": 20}))
    _run(later.call_args.args[2](None))
    assert c.timed_refresh is True


def test_a_failed_door_open_command_is_retried() -> None:
    """The interlock matters more than any other drive."""
    c = _coordinator()
    c.config_entry = SimpleNamespace(options={})
    with patch.object(AdaptiveDataUpdateCoordinator, "is_window_open", True):
        later = _fail(c, c.async_handle_state_change(100, options={}))
    later.assert_called_once()


def test_retries_stop_until_a_cover_answers() -> None:
    """A dead cover must not be commanded every few seconds forever."""
    c = _coordinator()

    def _scheduled() -> bool:
        later = _fail(c, c.async_handle_state_change(100, options={}))
        c._drive_retry_listener = None
        return later.called

    assert [_scheduled() for _ in range(4)] == [True, True, True, False]

    c.hass.services.async_call = AsyncMock()
    _run(c.async_set_manual_position("cover.left", 100))
    assert _scheduled()


def test_unload_cancels_the_retry() -> None:
    """An unloaded entry must not move covers."""
    c = _coordinator()
    c._update_listener = None
    c._window_latch_listeners = []
    later = _fail(c, c.async_handle_state_change(100, options={}))
    c.async_cancel_scheduled_callbacks()
    later.return_value.assert_called_once()
