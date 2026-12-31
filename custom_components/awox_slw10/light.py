"""Light entity for an Awox SL-W10."""

from __future__ import annotations

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import AwoxCoordinator
from .const import DOMAIN, MAX_KELVIN, MIN_KELVIN, MIRED_COOL, MIRED_WARM
from .upnp import CannotConnect


def _level(brightness: int) -> int:
    return max(0, min(100, round(brightness * 100 / 255)))


def _brightness(level: int) -> int:
    return max(0, min(255, round(level * 255 / 100)))


def _temperature(kelvin: int) -> int:
    mired = min(MIRED_WARM, max(MIRED_COOL, 1_000_000 / kelvin))
    return max(0, min(100, round((mired - MIRED_COOL) * 100 / (MIRED_WARM - MIRED_COOL))))


def _kelvin(temperature: int) -> int:
    mired = MIRED_COOL + max(0, min(100, temperature)) * (MIRED_WARM - MIRED_COOL) / 100
    return max(MIN_KELVIN, min(MAX_KELVIN, round(1_000_000 / mired)))


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Add the light for this config entry."""
    async_add_entities([AwoxLight(hass.data[DOMAIN][entry.entry_id])])


class AwoxLight(LightEntity):
    """On/off, brightness, white temperature, and RGB."""

    _attr_has_entity_name = True
    _attr_name = "Light"
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP, ColorMode.RGB}
    _attr_min_color_temp_kelvin = MIN_KELVIN
    _attr_max_color_temp_kelvin = MAX_KELVIN

    def __init__(self, coordinator: AwoxCoordinator) -> None:
        self.coordinator = coordinator
        root = coordinator.root
        udn = root.udn if root else coordinator.entry.entry_id
        name = root.name if root else coordinator.host
        self._attr_unique_id = udn
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, udn)},
            name=name,
            manufacturer="AwoX",
            model="SLW10",
        )

    async def async_added_to_hass(self) -> None:
        """Refresh the card when a poll completes."""
        self.async_on_remove(self.coordinator.async_add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return self.coordinator.last_update_success

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data and self.coordinator.data.on)

    @property
    def color_mode(self) -> ColorMode:
        if self.coordinator.data and self.coordinator.data.color:
            return ColorMode.RGB
        return ColorMode.COLOR_TEMP

    @property
    def brightness(self) -> int | None:
        if not self.coordinator.data:
            return None
        return _brightness(self.coordinator.data.level)

    @property
    def color_temp_kelvin(self) -> int | None:
        if not self.coordinator.data:
            return None
        return _kelvin(self.coordinator.data.temperature)

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        data = self.coordinator.data
        if data is None:
            return None
        return (data.red, data.green, data.blue)

    async def async_turn_on(self, **kwargs) -> None:
        """Apply power and whichever color the card sent."""
        data = self.coordinator.data
        level = _level(kwargs.get(ATTR_BRIGHTNESS, self.brightness or 255))
        temperature = data.temperature if data else 0
        red, green, blue = data.red if data else 255, data.green if data else 255, data.blue if data else 255
        color = bool(data and data.color)
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            color = False
            temperature = _temperature(kwargs[ATTR_COLOR_TEMP_KELVIN])
        elif ATTR_RGB_COLOR in kwargs:
            color = True
            red, green, blue = kwargs[ATTR_RGB_COLOR]
        await self._apply(True, level, temperature, color, red, green, blue)

    async def async_turn_off(self, **kwargs) -> None:
        """Switch the lamp off."""
        data = self.coordinator.data
        await self._apply(
            False,
            data.level if data else 100,
            data.temperature if data else 0,
            bool(data and data.color),
            data.red if data else 0,
            data.green if data else 0,
            data.blue if data else 0,
        )

    async def _apply(self, on: bool, level: int, temperature: int, color: bool, red: int, green: int, blue: int) -> None:
        try:
            generation, data = await self.hass.async_add_executor_job(
                self.coordinator.apply, on, level, temperature, color, red, green, blue
            )
        except CannotConnect as err:
            raise HomeAssistantError("The speaker did not accept the light change") from err
        self.coordinator.publish(generation, data)
