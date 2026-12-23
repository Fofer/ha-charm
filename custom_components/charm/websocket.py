"""Read-only multiroom metadata endpoint for CHaRM frontend."""

from __future__ import annotations

from typing import Any
import logging
import voluptuous as vol
from .favorites import parse_favorites, normalize_tuning_id, voice_label, serialize_favorites, validate_numeric_aliases
from .alexa_catalog import serialize_intents
from .dvr_catalog import server_url
from .directv import catalog_for_settings, import_catalog, normalize_callsign
from .xfinity import catalog_for_settings as xfinity_catalog, import_catalog as import_xfinity, tuning_id as xfinity_id
import json
from .household import is_household_entry, effective_favorites

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .const import DOMAIN, CONF_ROOM_ORDER
from .household import ordered_rooms, public_household_settings

_LOGGER = logging.getLogger(__name__)


@websocket_api.websocket_command({"type": "charm/rooms"})
@callback
def ws_rooms(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """List configured rooms dynamically; each config entry contributes one."""
    data = hass.data.get(DOMAIN, {})
    rooms = data.get("rooms", {})
    household = data.get("household") or {}
    connection.send_result(
        msg["id"],
        {
            "rooms": [
                {**room.as_dict(), "dvr_streams": data["dvr_activity"].streams(room, household) if data.get("dvr_activity") else []}
                for room in ordered_rooms(rooms, household.get(CONF_ROOM_ORDER, ""))
            ],
            "household": public_household_settings(household),
        },
    )


def _settings(hass):
    data = hass.data[DOMAIN]
    entry = next((e for e in hass.config_entries.async_entries(DOMAIN) if is_household_entry(e)), None)
    if entry is None:
        raise ValueError("Create CHaRM Household in Home Assistant first.")
    return data, entry, {**entry.data, **entry.options}


def _require_voice_snapshot(data, settings):
    manager = data.get("alexa_scene_manager")
    if settings.get("alexa_scenes") and (not manager or manager._intents is None):
        raise ValueError("Alexa scene catalog is not ready. Favorites were not changed.")


def _editor_payload(data, settings):
    manager = data.get("alexa_scene_manager")
    activity = data.get("dvr_activity")
    catalog = data["dvr_catalog"].for_host(settings.get("dvr_host", ""))
    directv = catalog_for_settings(settings, catalog.get("channels", []))
    xfinity = xfinity_catalog(settings, catalog.get("channels", []))
    return {
        "clients": activity.choices(settings) if activity else [],
        "activity_status": activity.status if activity else "Not configured",
        "client_mapping": settings.get("dvr_client_mapping", {}),
        "automatic_mapping": {r.room_id: activity.mapping(r, {**settings, "dvr_client_mapping": {}}) for r in data["rooms"].values()} if activity else {},
        "favorites_position": settings.get("favorites_position", "bottom"),
        "interface_mode": settings.get("interface_mode", "auto"),
        "room_order": settings.get("room_order", ""),
        "alexa_scenes": bool(settings.get("alexa_scenes", False)),
        "alexa_routing_mode": settings.get("alexa_routing_mode", "room_aware"),
        "alexa_direct_room": settings.get("alexa_direct_room", "auto"),
        "host": settings.get("dvr_host", ""),
        "catalog": {**catalog, "channels": [*catalog.get("channels", []), *directv, *xfinity]},
        "directv_enabled": bool(settings.get("directv_enabled")),
        "directv_count": len(directv),
        "xfinity_enabled": bool(settings.get("xfinity_enabled")),
        "xfinity_count": len(xfinity),
        "household_favorites": parse_favorites(settings.get("household_favorites", "")),
        "rooms": [{"id": r.room_id, "name": r.name, "entry_id": r.entry_id, "type": r.streamer_type,
                   "android_adb_launcher": bool(r.config.get("android_adb_media")),
                   "mode": r.config.get("favorites_mode", "custom"),
                   "favorites": parse_favorites(r.config.get("favorites", ""))}
                  for r in data["rooms"].values()],
        "voice": serialize_intents(manager.intents) if manager else [],
        "voice_enabled": manager is not None,
        "migration_missing": manager.migration_missing if manager else [],
        "dvr_status": data["dvr_catalog"].status,
        "dvr_last_refresh": data["dvr_catalog"].last_refresh,
    }


@websocket_api.websocket_command({
    "type": "charm/editor", vol.Optional("refresh", default=False): bool,
    vol.Optional("host"): str,
    vol.Optional("directv_enabled"): bool,
    vol.Optional("directv_json"): str,
    vol.Optional("directv_local"): dict,
    vol.Optional("xfinity_enabled"): bool,
    vol.Optional("xfinity_json"): str,
})
@websocket_api.async_response
async def ws_editor(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
        return
    try:
        data, entry, settings = _settings(hass)
        updates = {}
        if "xfinity_enabled" in msg:
            updates["xfinity_enabled"] = msg["xfinity_enabled"]
        if "xfinity_json" in msg:
            if len(msg["xfinity_json"]) > 10000000:
                raise ValueError("Xfinity catalog too large")
            imported = import_xfinity(json.loads(msg["xfinity_json"]))
            if not imported:
                raise ValueError("No entitled Xfinity channels found")
            rows = {xfinity_id(item): item for item in settings.get("xfinity_catalog", [])}
            rows.update({xfinity_id(item): item for item in imported})
            updates["xfinity_catalog"] = list(rows.values())
        if "directv_enabled" in msg:
            updates["directv_enabled"] = msg["directv_enabled"]
        if "directv_json" in msg:
            if len(msg["directv_json"]) > 5000000:
                raise ValueError("DIRECTV catalog too large")
            imported = import_catalog(json.loads(msg["directv_json"]))
            if not imported:
                raise ValueError("No live-enabled DIRECTV channels found")
            rows = {item["callsign"]: item for item in settings.get("directv_catalog", [])}
            rows.update({item["callsign"]: item for item in imported})
            updates["directv_catalog"] = list(rows.values())
        if "directv_local" in msg:
            local = msg["directv_local"]
            call = normalize_callsign(local.get("callsign", ""))
            name = str(local.get("name", "")).strip()
            if not name or len(name) > 64 or any(c in name for c in "|\r\n"):
                raise ValueError("Invalid local channel name")
            rows = {item["callsign"]: item for item in settings.get("directv_catalog", [])}
            rows[call] = {"callsign": call, "name": name, "number": str(local.get("number", ""))}
            updates["directv_catalog"] = list(rows.values())
        if updates:
            hass.config_entries.async_update_entry(entry, options={**entry.options, **updates})
            settings.update(updates)
            data["household"] = settings
            for room in data["rooms"].values():
                room.notify()
        host = msg.get("host", settings.get("dvr_host", ""))
        if msg.get("refresh") or "host" in msg:
            host = host.strip()
            server_url(host)
            await data["dvr_catalog"].async_refresh(host)
            if host != settings.get("dvr_host", ""):
                hass.config_entries.async_update_entry(entry, options={**entry.options, "dvr_host": host})
                settings["dvr_host"] = host
                data["household"] = settings
        connection.send_result(msg["id"], _editor_payload(data, settings))
    except Exception as error:
        _LOGGER.exception("CHaRM editor request failed: %s", msg.get("type"))
        connection.send_error(msg["id"], "charm_editor_error", str(error))


@websocket_api.websocket_command({
    "type": "charm/save_favorites", vol.Required("target"): str,
    vol.Required("favorites"): list, vol.Optional("mode"): vol.In(["inherit", "extend", "custom"]), vol.Optional("auto_voice", default=True): bool,
})
@websocket_api.async_response
async def ws_save_favorites(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
        return
    try:
        data, entry, settings = _settings(hass)
        _require_voice_snapshot(data, settings)
        rows = msg["favorites"]
        if not all(isinstance(item, dict) and isinstance(item.get("name"), str)
                   and isinstance(item.get("number"), str) for item in rows):
            raise ValueError("Invalid favorite entries.")
        text = serialize_favorites(rows)
        target = msg["target"]
        if target == "household":
            proposed = {**settings, "household_favorites": text}
            for room in data["rooms"].values():
                validate_numeric_aliases(effective_favorites(room.config, proposed))
            manager = data.get("alexa_scene_manager")
            if manager and msg.get("auto_voice", True):
                old_names = {" ".join(voice_label(item).split()).casefold() for item in parse_favorites(settings.get("household_favorites", ""))}
                additions = [item for item in parse_favorites(text) if item["number"].startswith("video:") or " ".join(voice_label(item).split()).casefold() not in old_names]
                await manager.async_add_household_favorites(additions)
            hass.config_entries.async_update_entry(entry, options={**entry.options, "household_favorites": text})
            settings["household_favorites"] = text
            data["household"] = settings
        else:
            room = data["rooms"].get(target)
            if room is None:
                raise ValueError("Unknown television.")
            room_entry = hass.config_entries.async_get_entry(room.entry_id)
            mode = msg.get("mode", "custom")
            validate_numeric_aliases(effective_favorites(
                {**room.config, "favorites": text, "favorites_mode": mode}, settings))
            options = {**room_entry.options, "favorites": text, "favorites_mode": mode}
            hass.config_entries.async_update_entry(room_entry, options=options)
            room.config.update({"favorites": text, "favorites_mode": mode})
            manager = data.get("alexa_scene_manager")
            if manager and msg.get("auto_voice", True):
                await manager.async_add_household_favorites([item for item in parse_favorites(text) if item["number"].startswith(("directv:", "xfinity:", "video:"))])
        for room in data["rooms"].values():
            room.notify()
        connection.send_result(msg["id"], _editor_payload(data, settings))
    except Exception as error:
        _LOGGER.exception("CHaRM editor request failed: %s", msg.get("type"))
        connection.send_error(msg["id"], "charm_editor_error", str(error))


@websocket_api.websocket_command({
    "type": "charm/voice_channel", vol.Required("operation"): vol.In(["add", "remove"]),
    vol.Optional("name"): str, vol.Optional("number"): str, vol.Optional("key"): str,
})
@websocket_api.async_response
async def ws_voice_channel(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
        return
    try:
        data, entry, settings = _settings(hass)
        manager = data.get("alexa_scene_manager")
        if manager is None:
            raise ValueError("Enable Alexa scene publishing in Household settings first.")
        if msg["operation"] == "add":
            await manager.async_add_channel(msg["name"], normalize_tuning_id(msg["number"]))
        else:
            await manager.async_delete_channel(msg["key"])
        connection.send_result(msg["id"], _editor_payload(data, settings))
    except Exception as error:
        _LOGGER.exception("CHaRM editor request failed: %s", msg.get("type"))
        connection.send_error(msg["id"], "charm_editor_error", str(error))

@websocket_api.websocket_command({"type": "charm/client_mapping", vol.Required("mapping"): dict})
@websocket_api.async_response
async def ws_client_mapping(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
        return
    try:
        data, entry, settings = _settings(hass)
        activity = data.get("dvr_activity")
        valid = {"auto", "none"} | {c["id"] for c in activity.choices(settings)} if activity else {"auto", "none"}
        mapping = msg["mapping"]
        if any(k not in data["rooms"] or not isinstance(v, str) or v not in valid for k, v in mapping.items()):
            raise ValueError("Unknown room or DVR client. Refresh the setup.")
        assigned = [v for v in mapping.values() if v not in ("auto", "none")]
        if len(assigned) != len(set(assigned)):
            raise ValueError("A DVR client may only be assigned to one room.")
        hass.config_entries.async_update_entry(entry, options={**entry.options, "dvr_client_mapping": mapping})
        settings["dvr_client_mapping"] = mapping
        data["household"] = settings
        connection.send_result(msg["id"], _editor_payload(data, settings))
    except Exception as error:
        connection.send_error(msg["id"], "charm_editor_error", str(error))


@websocket_api.websocket_command({"type": "charm/display_preferences", vol.Required("favorites_position"): vol.In(["top", "bottom"])})
@websocket_api.async_response
async def ws_display_preferences(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
        return
    try:
        data, entry, settings = _settings(hass)
        position = msg["favorites_position"]
        hass.config_entries.async_update_entry(entry, options={**entry.options, "favorites_position": position})
        data["household"] = {**settings, "favorites_position": position}
        connection.send_result(msg["id"], _editor_payload(data, data["household"]))
    except Exception as error:
        connection.send_error(msg["id"], "charm_editor_error", str(error))


@websocket_api.websocket_command({
    "type": "charm/household_preferences",
    vol.Optional("interface_mode"): vol.In(["auto", "single", "nested"]),
    vol.Optional("room_order"): str,
    vol.Optional("alexa_scenes"): bool,
    vol.Optional("alexa_routing_mode"): vol.In(["room_aware", "direct"]),
    vol.Optional("alexa_direct_room"): str,
})
@websocket_api.async_response
async def ws_household_preferences(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
        return
    try:
        data, entry, settings = _settings(hass)
        changes = {key: msg[key] for key in ("interface_mode", "room_order", "alexa_scenes",
                   "alexa_routing_mode", "alexa_direct_room") if key in msg}
        if "alexa_direct_room" in changes and changes["alexa_direct_room"] not in (
            {"auto"} | {r.entry_id for r in data["rooms"].values()}
        ):
            raise ValueError("Select a configured television or automatic single-TV routing.")
        reload_needed = "alexa_scenes" in changes and changes["alexa_scenes"] != settings.get("alexa_scenes", False)
        hass.config_entries.async_update_entry(entry, options={**entry.options, **changes})
        data["household"] = {**settings, **changes}
        if reload_needed:
            if not await hass.config_entries.async_reload(entry.entry_id):
                raise ValueError("Household reload failed; check Home Assistant logs.")
            data, entry, settings = _settings(hass)
        else:
            settings = data["household"]
        for room in data["rooms"].values():
            room.notify()
        connection.send_result(msg["id"], _editor_payload(data, settings))
    except Exception as error:
        _LOGGER.exception("CHaRM household preferences failed")
        connection.send_error(msg["id"], "charm_editor_error", str(error))
