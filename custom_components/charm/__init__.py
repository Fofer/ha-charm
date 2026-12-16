"""CHaRM: a multi-room Channels remote for Home Assistant."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.util import slugify

from .const import (
    ATTR_APP,
    ATTR_CHANNEL,
    ATTR_KEY,
    ATTR_ROOM,
    CONF_NAME,
    DOMAIN,
    PLATFORMS,
    SERVICE_GUIDE,
    SERVICE_CHANNELS_HOME,
    SERVICE_LAUNCH_APP,
    SERVICE_MUTE,
    SERVICE_POWER_OFF,
    SERVICE_POWER_ON,
    SERVICE_SEND_KEY,
    SERVICE_TUNE,
    SERVICE_WATCH,
    SERVICE_VOLUME_DOWN,
    SERVICE_VOLUME_UP,
)
from .alexa_compat import ALLOWED_ACTIONS, legacy_voice_intent
from .favorites import normalize_channel
from .household import is_household_entry
from .keymaps import KEYS
from .room import CharmRoom
from .physical import setup_remotes

PANEL_VERSION = json.loads((Path(__file__).parent / "manifest.json").read_text())["version"]
from .websocket import ws_rooms, ws_editor, ws_save_favorites, ws_voice_channel, ws_client_mapping, ws_display_preferences, ws_household_preferences
from .dvr_catalog import DvrCatalog
from .dvr_activity import DvrActivity

_LOGGER = logging.getLogger(__name__)
SCHEMA_ROOM = vol.Schema({vol.Required(ATTR_ROOM): cv.string})
SCHEMA_SLEEP = SCHEMA_ROOM.extend({
    vol.Required("minutes"): vol.All(vol.Coerce(int), vol.Range(min=1, max=1440)),
})
SCHEMA_KEY = vol.Schema({
    vol.Required(ATTR_ROOM): cv.string,
    vol.Required(ATTR_KEY): vol.In(KEYS),
})
SCHEMA_TUNE = vol.Schema({
    vol.Required(ATTR_ROOM): cv.string,
    vol.Required(ATTR_CHANNEL): cv.string,
})
SCHEMA_APP = vol.Schema({
    vol.Required(ATTR_ROOM): cv.string,
    vol.Required(ATTR_APP): cv.string,
})
SCHEMA_LEGACY_VOICE = vol.Schema({
    vol.Required("command"): vol.In(sorted(ALLOWED_ACTIONS)),
    vol.Optional("channel", default=""): cv.string,
    vol.Optional("favorite", default=""): cv.string,
})


def get_room(hass: HomeAssistant, name: str) -> CharmRoom:
    room_id = slugify(name)
    room = hass.data[DOMAIN]["rooms"].get(room_id)
    if room is None:
        raise HomeAssistantError(f"Unknown CHaRM room {name!r}")
    return room


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Register actions and the room-list API exactly once, even with zero rooms."""
    data = hass.data.setdefault(DOMAIN, {"rooms": {}, "panel_ready": False})
    data.setdefault("household", None)
    data.setdefault("household_entry_id", None)
    # Global UI resources are independent of individual TV config entries.
    # Initialize once here, before HA sets up room entries concurrently.
    data.setdefault("panel_registration_lock", asyncio.Lock())
    data.setdefault("panel_static_ready", False)
    websocket_api.async_register_command(hass, ws_rooms)
    websocket_api.async_register_command(hass, ws_editor)
    websocket_api.async_register_command(hass, ws_save_favorites)
    websocket_api.async_register_command(hass, ws_voice_channel)
    websocket_api.async_register_command(hass, ws_client_mapping)
    websocket_api.async_register_command(hass, ws_display_preferences)
    websocket_api.async_register_command(hass, ws_household_preferences)
    data["dvr_catalog"] = DvrCatalog(hass)
    await data["dvr_catalog"].async_load()

    async def _dispatch(call: ServiceCall, action: str) -> None:
        room = get_room(hass, call.data[ATTR_ROOM])
        if action == SERVICE_POWER_ON:
            await room.async_power_on()
        elif action == SERVICE_POWER_OFF:
            await room.async_power_off()
        elif action == "start_sleep_timer":
            room.start_sleep_timer(call.data["minutes"])
        elif action == "cancel_sleep_timer":
            room.cancel_sleep_timer()
        elif action == SERVICE_SEND_KEY:
            await room.async_send_key(call.data[ATTR_KEY])
        elif action == SERVICE_TUNE:
            await room.async_tune(call.data[ATTR_CHANNEL])
        elif action == SERVICE_WATCH:
            await room.async_watch()
        elif action == SERVICE_GUIDE:
            await room.async_guide()
        elif action == SERVICE_CHANNELS_HOME:
            await room.async_channels_home()
        elif action == SERVICE_LAUNCH_APP:
            await room.async_launch_app(call.data[ATTR_APP])
        elif action in (SERVICE_MUTE, SERVICE_VOLUME_UP, SERVICE_VOLUME_DOWN):
            await room.async_volume(action)

    for action in (
        "start_sleep_timer", "cancel_sleep_timer",
        SERVICE_POWER_ON, SERVICE_POWER_OFF, SERVICE_SEND_KEY,
        SERVICE_TUNE, SERVICE_WATCH, SERVICE_GUIDE,
        SERVICE_CHANNELS_HOME, SERVICE_LAUNCH_APP,
        SERVICE_MUTE, SERVICE_VOLUME_UP, SERVICE_VOLUME_DOWN,
    ):
        if action == "start_sleep_timer":
            schema = SCHEMA_SLEEP
        elif action == SERVICE_SEND_KEY:
            schema = SCHEMA_KEY
        elif action == SERVICE_TUNE:
            schema = SCHEMA_TUNE
        elif action == SERVICE_LAUNCH_APP:
            schema = SCHEMA_APP
        else:
            schema = SCHEMA_ROOM

        async def handler(call: ServiceCall, service: str = action) -> None:
            await _dispatch(call, service)

        hass.services.async_register(DOMAIN, action, handler, schema=schema)

    async def legacy_voice_handler(call: ServiceCall) -> None:
        """Forward old Alexa Routine scripts to the current CHaRM voice router.

        Scripts can retain their existing entity IDs and Nabu Casa exposure.
        The router still requires an Echo assignment and live room opt-in.
        """
        from .alexa_voice import AlexaVoiceRouter

        try:
            intent = legacy_voice_intent(
                call.data["command"],
                call.data.get("channel", ""),
                call.data.get("favorite", ""),
                hass.data[DOMAIN]["rooms"],
            )
        except (ValueError, KeyError, TypeError) as err:
            raise HomeAssistantError(f"CHaRM legacy Alexa intent invalid: {err}") from err
        router = hass.data[DOMAIN].get("alexa_voice_router")
        if router is None:
            router = AlexaVoiceRouter(hass)
            await router.async_load()
            hass.data[DOMAIN]["alexa_voice_router"] = router
        # Retain the proven asynchronous legacy script handoff. Source Echo
        # attribution and room opt-in use the exact same path as a CHaRM scene.
        hass.async_create_task(
            router.async_route(intent, time.time()),
            f"CHaRM migrated Alexa script: {intent.key}",
        )

    hass.services.async_register(
        DOMAIN, "legacy_voice", legacy_voice_handler,
        schema=SCHEMA_LEGACY_VOICE,
    )
    await setup_remotes(hass)
    await _register_panel(hass)
    return True


async def _register_panel(hass: HomeAssistant) -> None:
    """Register the global CHaRM web panel once per Home Assistant process.

    Home Assistant may initialize several CHaRM room config entries at the
    same time. Static GET routes and the sidebar panel are process-global,
    never room-owned. A second registration crashes with aiohttp's
    "method GET is already registered" error and makes that room fail setup.

    The lock also protects against future callers or re-entrant setup. Track
    the static route separately: if sidebar registration fails after its
    route was installed, a retry must not register the GET route again.
    """
    data = hass.data[DOMAIN]
    lock = data.setdefault("panel_registration_lock", asyncio.Lock())
    async with lock:
        if data.get("panel_ready", False):
            return
        if not data.get("panel_static_ready", False):
            panel_file = Path(__file__).parent / "frontend" / "charm-panel.js"
            await hass.http.async_register_static_paths([
                StaticPathConfig(
                    "/charm_static/charm-panel.js",
                    str(panel_file),
                    cache_headers=False,
                ),
                StaticPathConfig(
                    "/charm_static/charm-dashboard-icon.png",
                    str(panel_file.parent / "charm-dashboard-icon.png"),
                    cache_headers=False,
                )
            ])
            data["panel_static_ready"] = True
        await panel_custom.async_register_panel(
            hass,
            webcomponent_name="charm-house-panel",
            frontend_url_path="charm",
            sidebar_title="CHaRM",
            sidebar_icon="mdi:remote-tv",
            module_url=f"/charm_static/charm-panel.js?v={PANEL_VERSION}",
            embed_iframe=False,
            require_admin=False,
        )
        data["panel_ready"] = True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Create an independent household settings entry or one TV room."""
    if is_household_entry(entry):
        data = hass.data[DOMAIN]
        if (data.get("household_entry_id") not in (None, entry.entry_id)):
            raise HomeAssistantError("Only one CHaRM Household entry is supported")
        data["household_entry_id"] = entry.entry_id
        data["household"] = {**entry.data, **entry.options}
        # On migration the single existing room-publisher scene catalog is
        # retired before household publishing. Retain the same unique IDs,
        # so Alexa routines referring to exposed scenes are not renamed.
        manager = data.get("alexa_scene_manager")
        if manager is not None and manager.entry_id != entry.entry_id:
            await manager.async_remove_all()
            data.pop("alexa_scene_manager", None)
        try:
            await hass.config_entries.async_forward_entry_setups(
                entry, ("scene",)
            )
            manager = data.get("alexa_scene_manager")
            if manager is not None:
                await manager.async_refresh()
        except Exception:
            data["household"] = None
            data["household_entry_id"] = None
            raise
        activity = DvrActivity(hass)
        await activity.start()
        data["dvr_activity"] = activity
        return True

    room_id = slugify(str(entry.data[CONF_NAME]))
    rooms = hass.data[DOMAIN]["rooms"]
    if room_id in rooms:
        raise HomeAssistantError(f"Duplicate CHaRM room ID: {room_id}")
    room = CharmRoom(
        hass, room_id, entry.entry_id, {**entry.data, **entry.options}
    )
    # Restore a room's last successful LIVE channel across HA restarts.
    # This replaces legacy input_text.tv_*_last_live_channel helpers without
    # depending on the user's existing YAML or a fixed room name.
    store = Store(hass, 1, f"charm_room_{entry.entry_id}_playback")
    saved = await store.async_load() or {}
    try:
        previous = saved.get("last_channel", "")
        room.last_channel = normalize_channel(previous) if previous else None
    except (ValueError, TypeError, AttributeError):
        _LOGGER.warning("CHaRM %s: ignoring invalid restored channel", room_id)
    room._last_channel_store = store
    rooms[room_id] = room
    if room.config.get("streamer_type") in ("android_tv", "integrated_android_tv") and not room.config.get("android_adb_media"):
        _LOGGER.warning("CHaRM %s: configure Android Debug Bridge for full app-launch functionality; existing room remains enabled", room_id)
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
        # The global panel was registered once by async_setup, never per TV.
        # A single opted-in scene publisher exposes global favorites.
        # Each newly added room can contribute favorites to that catalog.
        manager = hass.data[DOMAIN].get("alexa_scene_manager")
        if manager is not None:
            await manager.async_refresh()
    except Exception:
        rooms.pop(room_id, None)
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a household entry or one TV without disturbing other TVs."""
    if is_household_entry(entry):
        unloaded = await hass.config_entries.async_unload_platforms(
            entry, ("scene",)
        )
        if unloaded:
            data = hass.data[DOMAIN]
            manager = data.get("alexa_scene_manager")
            if manager is not None and manager.entry_id == entry.entry_id:
                data.pop("alexa_scene_manager", None)
            activity = data.pop("dvr_activity", None)
            if activity:
                activity.close()
            data["household"] = None
            data["household_entry_id"] = None
        return unloaded
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        data = hass.data[DOMAIN]
        room = data["rooms"].pop(slugify(str(entry.data[CONF_NAME])), None)
        if room is not None:
            room.cancel_sleep_timer()
            room.cancel_volume_batch()
            data["physical"].unload(room)
        manager = data.get("alexa_scene_manager")
        if manager is not None and manager.entry_id == entry.entry_id:
            # The scene platform was unloaded with its publishing entry.
            # A future opted-in publisher can now claim the household scenes.
            data.pop("alexa_scene_manager", None)
        elif manager is not None:
            await manager.async_refresh()
    return unloaded
