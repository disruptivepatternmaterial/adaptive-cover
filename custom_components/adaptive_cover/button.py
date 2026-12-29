"""Button platform for the Adaptive Cover integration."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_ENTITIES, CONF_SENSOR_TYPE, DOMAIN
from .coordinator import (
    AdaptiveDataUpdateCoordinator,
    CoverCommandError,
    drive_together,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the button platform."""
    coordinator: AdaptiveDataUpdateCoordinator = hass.data[DOMAIN][
        config_entry.entry_id
    ]

    reset_manual = AdaptiveCoverButton(
        config_entry, config_entry.entry_id, "Reset Manual Override", coordinator
    )

    buttons = []

    entities = config_entry.options.get(CONF_ENTITIES, [])
    if len(entities) >= 1:
        buttons = [reset_manual]

    async_add_entities(buttons)


class AdaptiveCoverButton(
    CoordinatorEntity[AdaptiveDataUpdateCoordinator], ButtonEntity
):
    """Representation of a adaptive cover button."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:cog-refresh-outline"

    def __init__(
        self,
        config_entry,
        unique_id: str,
        button_name: str,
        coordinator: AdaptiveDataUpdateCoordinator,
    ) -> None:
        """Initialize the button."""
        super().__init__(coordinator=coordinator)
        self.type = {
            "cover_blind": "Vertical",
            "cover_awning": "Horizontal",
            "cover_tilt": "Tilt",
        }
        self._name = config_entry.data["name"]
        self._device_name = self.type[config_entry.data[CONF_SENSOR_TYPE]]
        self._attr_unique_id = f"{unique_id}_{button_name}"
        self._device_id = unique_id
        self._button_name = button_name
        self._config_entry = config_entry
        self._entities = config_entry.options.get(CONF_ENTITIES, [])
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=self._device_name,
        )

    @property
    def name(self):
        """Name of the entity."""
        return f"{self._button_name}"

    _RESET_TIMEOUT_S = 30

    async def async_press(self) -> None:
        """Handle the button press."""
        window_open = self.coordinator.is_window_open
        target = self.coordinator.get_effective_state(
            self.coordinator.state,
            self._config_entry.options,
            window_open=window_open,
        )

        async def _reset(entity: str) -> None:
            if self.coordinator.manager.is_cover_manual(entity):
                _LOGGER.debug("Resetting manual override for: %s", entity)
                try:
                    await self.coordinator.async_set_position(entity, target)
                except CoverCommandError:
                    # A cover still marked manual would not be retried.
                    self.coordinator.manager.reset(entity)
                    raise
                # Wait for the cover to confirm the commanded position, but
                # cap the wait at _RESET_TIMEOUT_S seconds so a disconnected
                # or slow cover doesn't hang the button handler indefinitely.
                waited = 0
                while (
                    self.coordinator.wait_for_target.get(entity)
                    and waited < self._RESET_TIMEOUT_S
                ):
                    await asyncio.sleep(1)
                    waited += 1
                if waited >= self._RESET_TIMEOUT_S:
                    _LOGGER.warning(
                        "Timed out waiting for %s to reach target position "
                        "after %s s; resetting manual flag anyway",
                        entity,
                        self._RESET_TIMEOUT_S,
                    )
                    # Clear stale wait state so handle_state_change does not
                    # permanently suppress manual-override detection for this
                    # cover. Route through the coordinator's own helper: there
                    # is a third structure (_wait_for_target_started_at) that
                    # popping these two by hand leaves orphaned.
                    self.coordinator._clear_wait_for_target(entity, clear_target=True)
                self.coordinator.manager.reset(entity)
            else:
                _LOGGER.debug(
                    "Resetting manual override for %s is not needed since it is already auto-controlled",
                    entity,
                )

        await drive_together(_reset, self._entities)
        await self.coordinator.async_refresh()
