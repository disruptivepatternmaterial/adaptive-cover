"""Covers in one entry move together, and a missed command is sent again (#72)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.adaptive_cover.button import AdaptiveCoverButton
from custom_components.adaptive_cover.coordinator import (
    AdaptiveDataUpdateCoordinator,
    CoverCommandError,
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
    c._shutdown_requested = False
    c._wait_for_target_started_at = {}
    c._command_timeout_listeners = {}
    c._command_retry_listeners = {}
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


def _fail_once(c: AdaptiveDataUpdateCoordinator):
    """Fail one command and return the scheduled retry."""
    c.hass.services.async_call = AsyncMock(side_effect=RuntimeError("no answer"))
    with patch(CALL_LATER) as later, pytest.raises(CoverCommandError):
        _run(c.async_set_manual_position("cover.right", 100))
    later.assert_called_once()
    return later.call_args.args[2]


def test_a_failed_command_is_sent_again() -> None:
    """One missed command must not leave a cover behind until the next refresh."""
    c = _coordinator()
    retry = _fail_once(c)
    c.hass.services.async_call = AsyncMock()

    _run(retry(None))

    c.hass.services.async_call.assert_awaited_once()
    assert c.target_call["cover.right"] == 100


def test_retries_are_limited() -> None:
    """A cover that never answers must not be commanded forever."""
    c = _coordinator()
    retry = _fail_once(c)
    sent = 0
    while retry is not None:
        with patch(CALL_LATER) as later:
            _run(retry(None))
        sent += 1
        retry = later.call_args.args[2] if later.called else None
    assert sent == c._COMMAND_RETRIES


@pytest.mark.parametrize("reason", ["manual", "control off"])
def test_a_retry_gives_up_when_the_user_takes_over(reason: str) -> None:
    """A hand-set cover or a switched-off entry must be left alone."""
    c = _coordinator()
    retry = _fail_once(c)
    c.hass.services.async_call = AsyncMock()
    if reason == "manual":
        c.manager.is_cover_manual.return_value = True
    else:
        c._control_toggle = False

    _run(retry(None))

    c.hass.services.async_call.assert_not_awaited()


def test_a_retry_gives_up_once_the_door_has_closed() -> None:
    """A missed safe-open command must not open a shade after the door shuts."""
    c = _coordinator()
    c.config_entry = SimpleNamespace(options={})
    with patch.object(AdaptiveDataUpdateCoordinator, "is_window_open", True):
        retry = _fail_once(c)
    c.hass.services.async_call = AsyncMock()

    _run(retry(None))

    c.hass.services.async_call.assert_not_awaited()


def test_reset_button_clears_the_override_of_a_cover_that_does_not_answer() -> None:
    """Otherwise the retry sees a hand-set cover and leaves it behind."""
    button = _entity(AdaptiveCoverButton)
    button._entities = ["cover.right"]
    button.coordinator.async_set_position = AsyncMock(side_effect=CoverCommandError)

    with pytest.raises(CoverCommandError):
        _run(button.async_press())

    button.coordinator.manager.reset.assert_called_once_with("cover.right")


def test_a_late_success_leaves_a_newer_commands_timer_alone() -> None:
    """Replacing that timer could leave the newer command in flight forever."""
    c = _coordinator()

    async def _replaced(*_args, **_kwargs):
        c.target_call["cover.right"] = 50

    c.hass.services.async_call = _replaced
    with patch(CALL_LATER) as later:
        _run(c.async_set_manual_position("cover.right", 100))

    later.assert_not_called()


def test_a_newer_command_cancels_the_retry() -> None:
    """The old target must not be sent after a new one."""
    c = _coordinator()
    _fail_once(c)
    cancel = c._command_retry_listeners["cover.right"]
    c.hass.services.async_call = AsyncMock()

    _run(c.async_set_manual_position("cover.right", 50))

    cancel.assert_called_once()
    assert c._command_retry_listeners == {}


def test_an_old_failure_leaves_a_newer_command_alone() -> None:
    """A command that fails late must not undo the one that replaced it."""
    c = _coordinator()

    async def _replaced(*_args, **_kwargs):
        c.target_call["cover.right"] = 50
        raise RuntimeError("no answer")

    c.hass.services.async_call = _replaced
    with patch(CALL_LATER) as later, pytest.raises(CoverCommandError):
        _run(c.async_set_manual_position("cover.right", 100))

    later.assert_not_called()
    assert c.target_call["cover.right"] == 50
    assert c.wait_for_target["cover.right"] is True


def test_unload_cancels_and_blocks_retries() -> None:
    """An unloaded entry must not move covers."""
    c = _coordinator()
    c._update_listener = None
    c._window_latch_listeners = []
    _fail_once(c)
    cancel = c._command_retry_listeners["cover.right"]
    c.async_cancel_scheduled_callbacks()
    cancel.assert_called_once()

    c._shutdown_requested = True
    with patch(CALL_LATER) as later, pytest.raises(CoverCommandError):
        c.hass.services.async_call = AsyncMock(side_effect=RuntimeError)
        _run(c.async_set_manual_position("cover.right", 100))
    later.assert_not_called()
