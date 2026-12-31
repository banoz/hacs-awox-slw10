"""Awox SL-W10 light."""

from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_HOST, DOMAIN, MAX_KELVIN, MIN_KELVIN
from .upnp import CannotConnect, LightRoot, discover, soap, value

_LOGGER = logging.getLogger(__name__)
PLATFORMS = ["light"]
SCAN_INTERVAL = timedelta(seconds=20)
QUIET_AFTER_COMMAND = 5.0
READ_FAILURES_BEFORE_UNAVAILABLE = 3

SWITCH = "/aw/DimmableLight_SwitchPower/control"
DIMMING = "/aw/DimmableLight_Dimming/control"
WHITE = "/aw/DimmableLight_X_WhiteLight/control"
COLOR = "/aw/DimmableLight_X_ColorLight/control"
SWITCH_SERVICE = "urn:schemas-upnp-org:service:SwitchPower:1"
DIMMING_SERVICE = "urn:schemas-upnp-org:service:Dimming:1"
WHITE_SERVICE = "urn:schemas-awox-com:service:X_WhiteLight:1"
COLOR_SERVICE = "urn:schemas-awox-com:service:X_ColorLight:1"


class AwoxData:
    """Last reading of the light."""

    def __init__(self, on: bool, level: int, temperature: int, color: bool, red: int, green: int, blue: int) -> None:
        self.on = on
        self.level = level
        self.temperature = temperature
        self.color = color
        self.red = red
        self.green = green
        self.blue = blue


class AwoxCoordinator(DataUpdateCoordinator[AwoxData]):
    """Poll one SL-W10 and send its UPnP light actions."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, logger=_LOGGER, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.entry = entry
        self.root: LightRoot | None = None
        self._io = threading.Lock()
        self._generation = 0
        self._published = 0
        self._latest: AwoxData | None = None
        self._quiet_until = 0.0
        self._read_failures = 0

    @property
    def host(self) -> str:
        return self.entry.data[CONF_HOST]

    def _root(self) -> LightRoot:
        cached = self.root.port if self.root else self.entry.data.get("port")
        self.root = discover(self.host, cached)
        return self.root

    def _call(self, control: str, service: str, action: str, arguments: dict[str, str] | None = None) -> str:
        root = self.root or self._root()
        try:
            return soap(root.origin, control, service, action, arguments)
        except CannotConnect:
            self.root = None
            root = self._root()
            return soap(root.origin, control, service, action, arguments)

    def _remember(self, data: AwoxData) -> tuple[int, AwoxData]:
        self._generation += 1
        self._latest = data
        self._read_failures = 0
        return self._generation, data

    def read(self) -> tuple[int, AwoxData]:
        """Read the light unless a command just finished."""
        with self._io:
            if self._latest is not None and time.monotonic() < self._quiet_until:
                return self._generation, self._latest
            try:
                data = self._read_device()
            except (CannotConnect, ValueError):
                self._read_failures += 1
                if self._latest is not None and self._read_failures < READ_FAILURES_BEFORE_UNAVAILABLE:
                    _LOGGER.debug("Keeping the last light state after a failed read")
                    return self._generation, self._latest
                raise
            return self._remember(data)

    def _read_device(self) -> AwoxData:
        """Read power, dimming, white temperature, and RGB."""
        status = value(self._call(SWITCH, SWITCH_SERVICE, "GetStatus"), "ResultStatus")
        level = value(self._call(DIMMING, DIMMING_SERVICE, "GetLoadLevelStatus"), "retLoadlevelStatus")
        temperature = value(self._call(WHITE, WHITE_SERVICE, "GetTemperature"), "Temperature")
        reported = int(temperature or MIN_KELVIN)
        if reported < MIN_KELVIN:
            # A value below the Kelvin range is the old 0–100 slider, warm at 100.
            reported = MAX_KELVIN - round(max(0, min(100, reported)) * (MAX_KELVIN - MIN_KELVIN) / 100)
        mode = value(self._call(COLOR, COLOR_SERVICE, "GetCurrentMode"), "CurrentMode")
        rgb = value(self._call(COLOR, COLOR_SERVICE, "GetRGBColor"), "RGBColor") or "0,0,0"
        parts = [piece.strip() for piece in rgb.split(",")]
        if len(parts) != 3 or not all(piece.isdigit() for piece in parts):
            red = green = blue = 0
        else:
            red, green, blue = (max(0, min(255, int(piece))) for piece in parts)
        return AwoxData(
            on=status in {"1", "true", "True"},
            level=max(0, min(100, int(level or 0))),
            temperature=max(MIN_KELVIN, min(MAX_KELVIN, reported)),
            color=mode in {"1", "true", "True"},
            red=red,
            green=green,
            blue=blue,
        )

    def apply(self, on: bool, level: int, temperature: int, color: bool, red: int, green: int, blue: int) -> tuple[int, AwoxData]:
        """Send one complete light state and remember it."""
        with self._io:
            self._call(SWITCH, SWITCH_SERVICE, "SetTarget", {"newTargetValue": "1" if on else "0"})
            if on:
                self._call(DIMMING, DIMMING_SERVICE, "SetLoadLevelTarget", {"newLoadlevelTarget": str(level)})
                if color:
                    self._call(COLOR, COLOR_SERVICE, "SetCurrentMode", {"CurrentMode": "1"})
                    self._call(COLOR, COLOR_SERVICE, "SetRGBColor", {"RGBColor": f"{red},{green},{blue}"})
                else:
                    self._call(COLOR, COLOR_SERVICE, "SetCurrentMode", {"CurrentMode": "0"})
                    self._call(WHITE, WHITE_SERVICE, "SetTemperature", {"Temperature": str(temperature)})
            self._quiet_until = time.monotonic() + QUIET_AFTER_COMMAND
            return self._remember(AwoxData(on, level, temperature, color, red, green, blue))

    def publish(self, generation: int, data: AwoxData) -> None:
        """Apply a result unless a newer command or poll already won."""
        if generation < self._published:
            return
        self._published = generation
        self.async_set_updated_data(data)

    async def _async_update_data(self) -> AwoxData:
        try:
            generation, data = await self.hass.async_add_executor_job(self.read)
        except (CannotConnect, ValueError) as err:
            raise UpdateFailed(str(err)) from err
        if generation < self._published:
            return self.data
        self._published = generation
        return data


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start polling this speaker."""
    coordinator = AwoxCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop polling this speaker."""
    unload = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload
