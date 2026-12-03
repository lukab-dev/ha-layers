"""Layers: priority layers for Home Assistant lights.

Each managed lamp has a base and a stack of named layers holding live commands.
Removing a layer makes the lamp fall through to whatever is below it now. When
something else changes a lamp, a per-lamp policy decides what that means; by
default the change becomes the lamp's base and the layers above it are dropped.
See docs/SPEC.md.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.typing import ConfigType

from .const import CONF_ENTITIES, DOMAIN
from .engine import Engine
from .services import async_register_services
from .store import LayersStore
from .websocket import async_register_commands

PANEL_URL_PATH = DOMAIN
PANEL_COMPONENT = "layers-panel"
PANEL_TITLE = "Layers"
PANEL_ICON = "mdi:layers-triple"
STATIC_URL = f"/{DOMAIN}_static"
FRONTEND_DIR = Path(__file__).parent / "frontend"
PANEL_FILE = "layers-panel.js"
_STATIC_REGISTERED = f"{DOMAIN}_static_registered"
_PANEL_REGISTERED = f"{DOMAIN}_panel_registered"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR, Platform.SWITCH]


@dataclass
class LayersData:
    engine: Engine


type LayersConfigEntry = ConfigEntry[LayersData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and the panel's commands once; they route to the loaded entry."""
    async_register_services(hass)
    async_register_commands(hass)
    return True


async def _async_register_panel(hass: HomeAssistant) -> None:
    """The sidebar panel, for admins. Without the frontend (as in tests) there is none.

    It stays through a reload (saving the Lamps page reloads the entry), so an open
    panel isn't sent away; it says Layers isn't loaded until the entry is back. It goes
    when Layers is removed, and a disabled Layers has none after the next restart.
    """
    if "frontend" not in hass.config.components or hass.data.get(_PANEL_REGISTERED):
        return
    from homeassistant.components import panel_custom  # only with a frontend
    from homeassistant.components.http import StaticPathConfig

    if not hass.data.get(_STATIC_REGISTERED):
        # A static path can't be removed again, so it is registered once per run.
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(FRONTEND_DIR), cache_headers=False)]
        )
        hass.data[_STATIC_REGISTERED] = True
    digest = await hass.async_add_executor_job(
        lambda: hashlib.sha256((FRONTEND_DIR / PANEL_FILE).read_bytes()).hexdigest()[:12]
    )
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_COMPONENT,
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        module_url=f"{STATIC_URL}/{PANEL_FILE}?v={digest}",
        require_admin=True,
        config={},
    )
    hass.data[_PANEL_REGISTERED] = True


def _remove_panel(hass: HomeAssistant) -> None:
    if hass.data.pop(_PANEL_REGISTERED, False):
        from homeassistant.components import frontend  # only with a frontend

        frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False)


async def async_setup_entry(hass: HomeAssistant, entry: LayersConfigEntry) -> bool:
    engine = Engine(hass, entry)
    await engine.async_start()
    entry.runtime_data = LayersData(engine)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _async_register_panel(hass)
    engine.notify()     # an open panel reloads what it shows
    return True


def _delete_issues(hass: HomeAssistant, entry: LayersConfigEntry) -> None:
    """A failed render's repair issue belongs to the engine that raised it."""
    for entity_id in entry.options.get(CONF_ENTITIES, []):
        ir.async_delete_issue(hass, DOMAIN, f"render_failed_{entity_id}")


async def async_unload_entry(hass: HomeAssistant, entry: LayersConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.engine.async_stop()
        _delete_issues(hass, entry)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: LayersConfigEntry) -> None:
    """Removing Layers removes what it stored: a reinstall starts clean."""
    _delete_issues(hass, entry)
    _remove_panel(hass)
    hass.data.get(DOMAIN, {}).clear()
    await LayersStore(hass).async_remove()
