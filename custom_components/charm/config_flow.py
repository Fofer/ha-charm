"""Create as many CHaRM rooms as desired through Home Assistant's UI."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import entity_registry as er, selector
from homeassistant.util import slugify

from .const import (
    CONF_AUDIO_ENTITY,
    CONF_VOLUME_BATCH,
    CONF_VOLUME_STEP,
    CONF_VOLUME_LIMIT,
    CONF_ANDROID_ADB_MEDIA,
    CONF_ADB_NAVIGATION,
    CONF_ALEXA_SCENES,
    CONF_ALEXA_ECHO_EVENTS,
    CONF_ALEXA_LIVE_ENABLED,
    CONF_APPLE_POST_TUNE_GUARD_SECONDS,
    CONF_CHANNELS_APP,
    CONF_CHANNELS_IP,
    CONF_CHANNELS_SCHEME,
    CHANNELS_SCHEMES,
    CONF_DEFAULT_CHANNEL,
    CONF_FAVORITES,
    CONF_FAVORITES_MODE, CONF_ENTRY_TYPE, ENTRY_HOUSEHOLD,
    CONF_HOUSEHOLD_FAVORITES, CONF_INTERFACE_MODE, CONF_ROOM_ORDER,
    FAVORITES_CUSTOM, FAVORITES_INHERIT, INTERFACE_AUTO, INTERFACE_MODES,
    CONF_HDMI_SETTLE_SECONDS,
    CONF_NAME,
    CONF_ROOM_ICON,
    CONF_POWER_MODE,
    CONF_REMOTE_PROFILE,
    REMOTE_PROFILES,
    STREAMER_INTEGRATED,
    STREAMER_ANDROID,
    REMOTE_BRAVIA,
    REMOTE_ANDROID,
    CONF_STREAMER_MEDIA,
    CONF_STREAMER_REMOTE,
    CONF_STREAMER_TYPE,
    CONF_TV_ENTITY,
    CONF_TV_SOURCE,
    CONF_UNAVAILABLE_IS_OFF,
    CONF_TV_WAKE_VIA_STREAMER_CEC,
    DOMAIN,
    POWER_HYBRID,
    POWER_MODES,
    POWER_OBSERVED,
    STREAMER_APPLE,
    STREAMER_TYPES,
)
from .favorites import (
    add_quick_favorite, household_favorite_superset, normalize_channel,
    normalize_client_ip, parse_favorites,
)
from .android_package import normalize_android_package
from .alexa_echo_mapping import validate_echo_assignments
from .household import household_defaults, is_household_entry, room_order_ids


# Form-only helpers. They are deliberately NOT persisted as room settings.
# A single optional quick-add pair appends to the existing editable bulk list.
QUICK_FAVORITE_NAME = "quick_favorite_name"
QUICK_FAVORITE_NUMBER = "quick_favorite_number"
COMMON_CHANNEL_NAMES = (
    "ABC", "CBS", "NBC", "FOX", "PBS", "ESPN", "ESPN2", "Fox News",
    "CNN", "MSNBC", "Food Network", "HGTV", "Discovery", "History",
    "TNT", "TBS", "USA Network", "NFL Network", "National Geographic",
)


def _favorite_choices(entries: list[Any]) -> list[str]:
    """Combine configured household station labels with generic suggestions."""
    labels: dict[str, str] = {}
    for entry in entries:
        cfg = {**entry.data, **entry.options}
        try:
            favorites = parse_favorites(str(cfg.get(CONF_FAVORITES) or ""))
        except (ValueError, TypeError):
            continue
        for item in favorites:
            key = " ".join(item["name"].casefold().split())
            labels.setdefault(key, item["name"])
    for name in COMMON_CHANNEL_NAMES:
        labels.setdefault(" ".join(name.casefold().split()), name)
    return sorted(labels.values(), key=str.casefold)


def _apply_quick_favorite(user_input: dict[str, Any]) -> dict[str, Any]:
    """Convert temporary picker fields to the persisted favorites text."""
    data = dict(user_input)
    name = data.pop(QUICK_FAVORITE_NAME, "")
    number = data.pop(QUICK_FAVORITE_NUMBER, "")
    if name or number:
        data[CONF_FAVORITES] = add_quick_favorite(
            str(data.get(CONF_FAVORITES) or ""), name, number
        )
    return data


ROOM_FORM_SECTIONS = {"room_identity":["name","room_icon"],"physical_tv":["tv_entity","power_mode","unavailable_is_off","tv_source","tv_wake_via_streamer_cec"],"streaming_device":["streamer_type","streamer_device","remote_profile"],"streaming_overrides":["streamer_media","streamer_remote"],"android_control":["android_adb_media","adb_navigation"],"audio_equipment":["audio_entity", CONF_VOLUME_BATCH, CONF_VOLUME_STEP, CONF_VOLUME_LIMIT],"channels_client":["channels_ip","channels_app","channels_scheme","hdmi_settle_seconds","apple_post_tune_guard_seconds","default_channel"],"room_voice":["alexa_scenes","alexa_live_enabled","alexa_echo_events"],"room_favorites":["favorites_mode","favorites"]}


def _flatten_room_form(values):
    result = dict(values)
    for group, keys in ROOM_FORM_SECTIONS.items():
        if group in result:
            nested = result.pop(group)
            if not isinstance(nested, dict) or set(nested) - set(keys):
                raise ValueError("Invalid room section")
            result.update(nested)
    return result


def _resolve_streamer(hass, values, existing=None):
    """Resolve only unique enabled entities on the selected HA device."""
    data = dict(values)
    device = data.pop("streamer_device", None)
    existing = existing or {}
    if device:
        registry = er.async_get(hass)
        platform = "apple_tv" if data.get(CONF_STREAMER_TYPE) == STREAMER_APPLE else (
            "braviatv" if data.get(CONF_REMOTE_PROFILE) == REMOTE_BRAVIA else "androidtv_remote"
        )
        entries = [entry for entry in registry.entities.values()
                   if entry.device_id == device and not entry.disabled_by]
        for key, domain, integration in (
            (CONF_STREAMER_MEDIA, "media_player", platform),
            (CONF_STREAMER_REMOTE, "remote", platform),
            (CONF_ANDROID_ADB_MEDIA, "media_player", "androidtv"),
        ):
            # Existing values are shown in the override section. Changing the
            # device must not silently retain those old bindings.
            if data.get(key) and data.get(key) != existing.get(key):
                continue
            if key == CONF_ANDROID_ADB_MEDIA and platform == "apple_tv":
                data[key] = ""
                continue
            matches = [entry.entity_id for entry in entries
                       if entry.platform == integration and entry.entity_id.startswith(domain + ".")]
            if key == CONF_ANDROID_ADB_MEDIA and not matches:
                matches = [entry.entity_id for entry in entries
                           if entry.platform == integration and entry.entity_id.startswith("remote.")]
            data[key] = matches[0] if len(matches) == 1 else ""
    return data


def _schema(
    defaults: dict[str, Any] | None = None, *, show_name: bool = True,
    favorite_choices: list[str] | None = None,
    household_configured: bool = False, new_room: bool = False,
    hass: Any = None,
) -> vol.Schema:
    values = _flatten_room_form(defaults or {})
    fields: dict[Any, Any] = {}

    def required(key: str, validator: Any, default: Any = None) -> None:
        desc = (
            {"suggested_value": values[key]}
            if key in values
            else ({"suggested_value": default} if default is not None else {})
        )
        fields[vol.Required(key, description=desc)] = validator

    def optional(key: str, validator: Any) -> None:
        desc = {"suggested_value": values[key]} if key in values and values[key] not in ("", None) else {}
        fields[vol.Optional(key, description=desc)] = validator

    if show_name:
        required(CONF_NAME, selector.TextSelector(), "Living Room")
    # Display-only: native Home Assistant icon picker, optional on existing
    # and new rooms; panel uses a contextual icon when not specified.
    optional(CONF_ROOM_ICON, selector.IconSelector())
    required(
        CONF_STREAMER_TYPE,
        selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": STREAMER_APPLE, "label": "Apple TV + television"},
                {"value": STREAMER_ANDROID, "label": "Android / Google TV streaming device"},
                {"value": STREAMER_INTEGRATED, "label": "Smart TV with built-in Android / Google TV"},
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )),
        STREAMER_APPLE,
    )
    required(
        CONF_REMOTE_PROFILE,
        selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": REMOTE_ANDROID, "label": "Standard keys (Apple TV or Android TV Remote)"},
                {"value": REMOTE_BRAVIA, "label": "Sony Bravia direct keys (built-in TV only)"},
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )),
        REMOTE_ANDROID,
    )
    optional("streamer_device", selector.DeviceSelector())
    optional(CONF_STREAMER_MEDIA, selector.EntitySelector(
        selector.EntitySelectorConfig(domain="media_player")
    ))
    optional(CONF_STREAMER_REMOTE, selector.EntitySelector(
        selector.EntitySelectorConfig(domain="remote")
    ))
    optional(CONF_TV_ENTITY, selector.EntitySelector(
        selector.EntitySelectorConfig(domain=["media_player", "remote"])
    ))
    optional(CONF_AUDIO_ENTITY, selector.EntitySelector(
        selector.EntitySelectorConfig(domain="media_player")
    ))
    required(CONF_VOLUME_BATCH, bool, False)
    required(CONF_VOLUME_STEP, selector.NumberSelector(selector.NumberSelectorConfig(
        min=0.5, max=3, step=0.5, mode=selector.NumberSelectorMode.BOX,
    )), 1)
    required(CONF_VOLUME_LIMIT, selector.NumberSelector(selector.NumberSelectorConfig(
        min=1, max=100, step=1, mode=selector.NumberSelectorMode.BOX,
    )), 50)
    optional(CONF_ANDROID_ADB_MEDIA, selector.EntitySelector(
        selector.EntitySelectorConfig(domain=["remote", "media_player"], integration="androidtv")
    ))
    required(CONF_ADB_NAVIGATION, bool, False)
    # Legacy per-room publisher remains visible only until household settings
    # are created. After migration, household owns the global scene catalog.
    if not household_configured:
        required(CONF_ALEXA_SCENES, bool, False)
    required(CONF_ALEXA_LIVE_ENABLED, bool, False)
    # Select actual Alexa Devices VOICE EVENT entities, not the Echo media
    # player; multiple source Echos may intentionally target one TV.
    optional(CONF_ALEXA_ECHO_EVENTS, selector.EntitySelector(
        selector.EntitySelectorConfig(
            domain="event", integration="alexa_devices", multiple=True,
        )
    ))
    required(
        CONF_POWER_MODE,
        selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": POWER_HYBRID, "label": "Hybrid (recommended: TV state + recent commands)"},
                {"value": POWER_OBSERVED, "label": "Observed (trust the TV entity state only)"},
                {"value": "inferred", "label": "Inferred (track commands, no TV status)"},
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )),
        POWER_HYBRID,
    )
    required(CONF_UNAVAILABLE_IS_OFF, bool, False)
    required(CONF_TV_WAKE_VIA_STREAMER_CEC, bool, False)
    required(
        CONF_HDMI_SETTLE_SECONDS,
        selector.NumberSelector(selector.NumberSelectorConfig(
            min=0, max=20, step=1, mode=selector.NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )),
        0,
    )
    required(
        CONF_APPLE_POST_TUNE_GUARD_SECONDS,
        selector.NumberSelector(selector.NumberSelectorConfig(
            min=0, max=30, step=1, mode=selector.NumberSelectorMode.BOX,
            unit_of_measurement="s",
        )),
        0,
    )
    tv_state = hass.states.get(values.get(CONF_TV_ENTITY, "")) if hass is not None and values.get(CONF_TV_ENTITY) else None
    sources = tv_state.attributes.get("source_list", []) if tv_state is not None else []
    sources = [item for item in sources if isinstance(item, str) and item] if isinstance(sources, (list, tuple)) else []
    if sources:
        optional(CONF_TV_SOURCE, selector.SelectSelector(selector.SelectSelectorConfig(
            options=list(dict.fromkeys(sources)), mode=selector.SelectSelectorMode.DROPDOWN,
            custom_value=True,
        )))
    else:
        optional(CONF_TV_SOURCE, selector.TextSelector())
    optional(CONF_CHANNELS_IP, selector.TextSelector())
    # Standard and beta are the common choices. Keep free-text enabled
    # for an explicitly installed/custom Channels package. Existing saved
    # package IDs are preserved without migration.
    optional(CONF_CHANNELS_APP, selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[
                {"value": "com.getchannels.dvr.app", "label": "Channels (stable)"},
                {"value": "com.getchannels.dvr.app.beta", "label": "Channels Beta"},
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
            custom_value=True,
        )
    ))
    required(
        CONF_CHANNELS_SCHEME,
        selector.SelectSelector(selector.SelectSelectorConfig(
            options=[
                {"value": "channels", "label": "Channels (Apple TV App Store)"},
                {"value": "channels-beta", "label": "Channels Beta (Apple TV TestFlight)"},
            ],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )),
        "channels",
    )
    optional(CONF_DEFAULT_CHANNEL, selector.TextSelector())
    grouped = {}
    for group, keys in ROOM_FORM_SECTIONS.items():
        members = {key: value for key, value in fields.items() if key.schema in keys}
        if members:
            grouped[vol.Required(group)] = section(vol.Schema(members), {"collapsed": group in ("streaming_overrides", "room_voice", "channels_client", "room_favorites")})
    return vol.Schema(grouped)



def _household_entry(entries: list[Any]) -> Any | None:
    return next((entry for entry in entries if is_household_entry(entry)), None)


# UI-only sections allow readable, prominent titles above the fields.
# They do not change the flat household values already persisted by CHaRM.
HOUSEHOLD_FORM_SECTIONS = {
    "display_preferences": (CONF_INTERFACE_MODE, CONF_ROOM_ORDER),
    "dvr_connection": ("dvr_host",),
    "shared_favorites": (CONF_HOUSEHOLD_FAVORITES, "inherit_rooms"),
    "voice_control": (CONF_ALEXA_SCENES, "alexa_routing_mode", "alexa_direct_room"),
}


def _flatten_household_form(
    user_input: dict[str, Any],
) -> dict[str, Any]:
    """Accept HA section submission while keeping stored settings flat.

    HA returns nested dictionaries for native form sections. Legacy
    flat-form callers and existing household config entries must continue
    to work unchanged. Reject unexpected nested fields instead of silently
    losing settings on Save.
    """
    values = dict(user_input)
    if not any(key in values for key in HOUSEHOLD_FORM_SECTIONS):
        return values
    result = {
        key: value for key, value in values.items()
        if key not in HOUSEHOLD_FORM_SECTIONS
    }
    for group, accepted in HOUSEHOLD_FORM_SECTIONS.items():
        selected = values.get(group, {})
        if not isinstance(selected, dict):
            raise ValueError(f"Invalid household section: {group}")
        if set(selected).difference(accepted):
            raise ValueError(f"Unsupported household setting in {group}")
        result.update(selected)
    return result


def _schema_household(
    values: dict[str, Any] | None = None,
    rooms: list[Any] | None = None,
) -> vol.Schema:
    # Normalize nested submissions before suggesting values so fields
    # remain populated if Home Assistant redisplays an invalid form.
    current = {
        **household_defaults(),
        **_flatten_household_form(values or {}),
    }
    room_entries = [entry for entry in (rooms or []) if not is_household_entry(entry)]
    room_choices = [{"value": entry.entry_id, "label": entry.title} for entry in room_entries]
    inherited = [entry.entry_id for entry in room_entries if {**entry.data, **entry.options}.get(CONF_FAVORITES_MODE) == FAVORITES_INHERIT]
    return vol.Schema({
        vol.Optional("dvr_connection"): section(vol.Schema({
            vol.Optional("dvr_host", description={"suggested_value": current.get("dvr_host", "")}): selector.TextSelector(),
        }), {"collapsed": False}),
        vol.Required("display_preferences"): section(
            vol.Schema({
                vol.Required(
                    CONF_INTERFACE_MODE,
                    description={"suggested_value": current[CONF_INTERFACE_MODE]},
                ): selector.SelectSelector(selector.SelectSelectorConfig(
                    options=[
                        {"value": "auto",
                         "label": "Auto — one TV opens its remote; multiple TVs show overview"},
                        {"value": "single",
                         "label": "Single — open a TV remote first"},
                        {"value": "nested",
                         "label": "Nested — always open the whole-house overview"},
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )),
                vol.Optional(
                    CONF_ROOM_ORDER,
                    description={"suggested_value": current.get(CONF_ROOM_ORDER, "")},
                ): selector.TextSelector(selector.TextSelectorConfig(multiline=True)),
            }),
            {"collapsed": False},
        ),
        vol.Required("voice_control"): section(
            vol.Schema({
                vol.Required(
                    CONF_ALEXA_SCENES,
                    description={
                        "suggested_value": current.get(CONF_ALEXA_SCENES, False)
                    },
                ): bool,
                vol.Optional("alexa_routing_mode", description={"suggested_value": current.get("alexa_routing_mode", "room_aware")}): selector.SelectSelector(selector.SelectSelectorConfig(options=[{"value":"room_aware","label":"Room-aware (Alexa Devices required)"},{"value":"direct","label":"Direct TV control (no voice-event entity required)"}], mode=selector.SelectSelectorMode.DROPDOWN)),
                vol.Optional("alexa_direct_room", description={"suggested_value": current.get("alexa_direct_room", "auto")}): selector.SelectSelector(selector.SelectSelectorConfig(options=[{"value":"auto","label":"Automatically use the only configured TV"}]+room_choices, mode=selector.SelectSelectorMode.DROPDOWN)),
            }),
            {"collapsed": False},
        ),
    })


def _validate_household(data: dict[str, Any]) -> dict[str, str]:
    try:
        if data.get(CONF_INTERFACE_MODE, INTERFACE_AUTO) not in INTERFACE_MODES:
            return {"base": "invalid_interface_mode"}
        if data.get("alexa_routing_mode", "room_aware") not in ("room_aware", "direct"):
            return {"base": "invalid_household"}
        parse_favorites(data.get(CONF_HOUSEHOLD_FAVORITES, ""))
        # The room-order field is a list of room slug IDs. Unknown rooms
        # are harmless, because they may be added later.
        room_order_ids(data.get(CONF_ROOM_ORDER, ""))
    except (ValueError, TypeError):
        return {"base": "invalid_household"}
    return {}


def _inherited_favorites(entries: list[Any]) -> str:
    """Snapshot configured room favorites, with latest entry options winning."""
    return household_favorite_superset(
        str(({**entry.data, **entry.options}.get(CONF_FAVORITES) or ""))
        for entry in entries
    )

def _validate(data: dict[str, Any]) -> dict[str, str]:
    """Validation is per room and does not require other rooms online."""
    if data.get(CONF_VOLUME_BATCH) and not data.get(CONF_AUDIO_ENTITY):
        return {"base": "volume_receiver_required"}
    if not data.get(CONF_STREAMER_MEDIA) or not data.get(CONF_STREAMER_REMOTE):
        return {"base": "streamer_entities_required"}
    if data.get(CONF_ALEXA_LIVE_ENABLED) and not data.get(CONF_ALEXA_ECHO_EVENTS):
        return {"base": "alexa_live_needs_echo"}
    try:
        mode = data.get(CONF_STREAMER_TYPE)
        remote_type = data.get(CONF_REMOTE_PROFILE, REMOTE_ANDROID)
        if mode == STREAMER_APPLE and remote_type != REMOTE_ANDROID:
            return {"base": "invalid_remote"}
        if mode == STREAMER_ANDROID and remote_type != REMOTE_ANDROID:
            return {"base": "invalid_remote"}
        if data.get(CONF_TV_WAKE_VIA_STREAMER_CEC) and (
            mode != STREAMER_ANDROID or not data.get(CONF_TV_ENTITY)
        ):
            return {"base": "cec_wake_needs_external_tv"}
        if (
            data.get(CONF_POWER_MODE) == POWER_OBSERVED
            and not (data.get(CONF_TV_ENTITY) or mode == STREAMER_INTEGRATED)
        ):
            return {"base": "tv_required"}
        # An integrated TV is the video source: never switch the TV to HDMI.
        if mode == STREAMER_INTEGRATED and data.get(CONF_TV_SOURCE):
            return {"base": "integrated_hdmi"}
        if mode == STREAMER_APPLE and data.get(CONF_ANDROID_ADB_MEDIA):
            return {"base": "adb_android_only"}
        if data.get(CONF_ADB_NAVIGATION) and (
            mode == STREAMER_APPLE or not data.get(CONF_ANDROID_ADB_MEDIA)
        ):
            return {"base": "adb_navigation_needs_launcher"}
        if data.get(CONF_CHANNELS_APP) and not (
            mode == STREAMER_INTEGRATED
            and remote_type == REMOTE_BRAVIA
            and not data.get(CONF_ANDROID_ADB_MEDIA)
        ):
            # Sony Bravia native integration can use an installed app's
            # friendly title rather than an Android package. If ADB is
            # selected, enforce package syntax to prevent shell injection.
            normalize_android_package(data[CONF_CHANNELS_APP])
        if data.get(CONF_CHANNELS_IP):
            normalize_client_ip(data[CONF_CHANNELS_IP])
        if data.get(CONF_DEFAULT_CHANNEL):
            normalize_channel(data[CONF_DEFAULT_CHANNEL])
        parse_favorites(data.get(CONF_FAVORITES, ""))
    except (ValueError, TypeError):
        return {"base": "invalid_channels"}
    return {}


def _validate_adb_room(hass: Any, data: dict[str, Any]) -> dict[str, str]:
    if data.get(CONF_STREAMER_TYPE) not in (STREAMER_ANDROID, STREAMER_INTEGRATED):
        return {}
    entity = data.get(CONF_ANDROID_ADB_MEDIA)
    if not entity:
        return {"base": "adb_required"}
    registered = er.async_get(hass).async_get(entity)
    if registered is None or registered.platform != "androidtv" or not entity.startswith(("remote.", "media_player.")):
        return {"base": "adb_invalid"}
    return {}


def _validate_alexa_room_assignments(
    hass: Any,
    candidate: dict[str, Any],
    other_entries: list[Any],
) -> dict[str, str]:
    """Reject unregistered/wrong-integration voice events and shared Echos.

    The integration's multiple-entity selector keeps normal user input
    constrained to Alexa Devices, and the HA registry provides an independent
    server-side check. No Alexa action is dispatched by this configuration.
    """
    selected = candidate.get(CONF_ALEXA_ECHO_EVENTS, [])
    registry = er.async_get(hass)
    platforms = {
        entity_id: (
            entry.platform if (entry := registry.async_get(entity_id)) else None
        )
        for entity_id in selected
        if isinstance(entity_id, str)
    } if isinstance(selected, (list, tuple)) else {}
    other_assignments = [
        {**entry.data, **entry.options}.get(CONF_ALEXA_ECHO_EVENTS, [])
        for entry in other_entries
    ]
    error = validate_echo_assignments(
        selected, other_assignments, platforms
    )
    return {"base": error} if error is not None else {}


class CharmConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Add an arbitrary number of rooms; unique room and streamer per entry."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        # Keep legacy callers submitting room data to "user" compatible.
        if user_input is not None:
            return await self.async_step_room(user_input)
        if not self._async_current_entries():
            return await self.async_step_household()
        if _household_entry(self._async_current_entries()) is not None:
            return await self.async_step_room()
        return self.async_show_menu(
            step_id="user", menu_options=["household", "room"]
        )

    async def async_step_household(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        entries = self._async_current_entries()
        if _household_entry(entries) is not None:
            return self.async_abort(reason="household_already_configured")
        defaults = household_defaults()
        if entries:
            defaults["favorites_position"] = "bottom"
        defaults[CONF_HOUSEHOLD_FAVORITES] = _inherited_favorites(entries)
        defaults[CONF_ALEXA_SCENES] = any(
            {**entry.data, **entry.options}.get(CONF_ALEXA_SCENES, False)
            for entry in entries if not is_household_entry(entry)
        )
        defaults[CONF_ROOM_ORDER] = "\n".join(
            slugify(str(entry.data.get(CONF_NAME, ""))) for entry in entries
            if not is_household_entry(entry)
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                persisted = _flatten_household_form(user_input)
                errors = _validate_household(persisted)
            except (ValueError, TypeError):
                persisted = None
                errors = {"base": "invalid_household"}
            if not errors:
                await self.async_set_unique_id("charm_household")
                self._abort_if_unique_id_configured()
                selected = set(persisted.pop("inherit_rooms", []))
                valid = {entry.entry_id for entry in entries if not is_household_entry(entry)}
                if not selected.issubset(valid):
                    return self.async_show_form(step_id="household", data_schema=_schema_household(user_input, entries), errors={"base": "invalid_household"})
                for entry in entries:
                    if entry.entry_id in selected:
                        self.hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_FAVORITES_MODE: FAVORITES_INHERIT})
                        for room in self.hass.data.get(DOMAIN, {}).get("rooms", {}).values():
                            if room.entry_id == entry.entry_id:
                                room.config[CONF_FAVORITES_MODE] = FAVORITES_INHERIT
                                room.notify()
                return self.async_create_entry(
                    title="CHaRM Household",
                    data={**defaults, **persisted, CONF_ENTRY_TYPE: ENTRY_HOUSEHOLD},
                )
        return self.async_show_form(
            step_id="household",
            data_schema=_schema_household(user_input or defaults, entries), errors=errors,
        )

    async def async_step_room(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input = _resolve_streamer(self.hass, _flatten_room_form(user_input))
            name = user_input[CONF_NAME].strip()
            room_id = slugify(name)
            try:
                persisted = _apply_quick_favorite(user_input)
            except ValueError:
                persisted = None
                errors = {"base": "invalid_quick_favorite"}
            if not errors and not room_id:
                errors = {"base": "invalid_room"}
            elif not errors:
                errors = _validate(persisted) or _validate_adb_room(self.hass, persisted)
            if not errors and any(
                slugify(entry.data.get(CONF_NAME, "")) == room_id
                or entry.data.get(CONF_STREAMER_MEDIA) == user_input[CONF_STREAMER_MEDIA]
                for entry in self._async_current_entries()
            ):
                errors = {"base": "already_configured"}
            if (not errors and _household_entry(self._async_current_entries()) is None
                    and user_input.get(CONF_ALEXA_SCENES, False) and any(
                {**entry.data, **entry.options}.get(CONF_ALEXA_SCENES, False)
                for entry in self._async_current_entries()
            )):
                errors = {"base": "alexa_publisher_exists"}
            if not errors:
                errors = _validate_alexa_room_assignments(
                    self.hass, user_input, self._async_current_entries()
                )
            if not errors:
                user_input[CONF_NAME] = name
                await self.async_set_unique_id(room_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=name, data=persisted)
        # The first time a new room opens, show the safe household union
        # as EDITABLE defaults. Never override a user's submitted list when
        # this form is re-rendered after a validation error.
        defaults = user_input
        household_active = _household_entry(self._async_current_entries()) is not None
        if defaults is None:
            if household_active:
                defaults = {CONF_FAVORITES_MODE: FAVORITES_INHERIT}
            else:
                inherited = _inherited_favorites(self._async_current_entries())
                defaults = {CONF_FAVORITES: inherited} if inherited else None
        return self.async_show_form(
            step_id="room",
            data_schema=_schema(
                defaults,
                favorite_choices=_favorite_choices(self._async_current_entries()),
                household_configured=household_active,
                hass=self.hass,
                new_room=True,
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        return CharmHouseholdOptionsFlow() if is_household_entry(
            config_entry
        ) else CharmOptionsFlow()


class CharmOptionsFlow(config_entries.OptionsFlowWithReload):
    """Edit an existing room without modifying any other room."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        existing = {**self.config_entry.data, **self.config_entry.options}
        household_active = _household_entry(
            self.hass.config_entries.async_entries(DOMAIN)
        ) is not None
        if household_active:
            existing.setdefault(CONF_FAVORITES_MODE, FAVORITES_CUSTOM)
        if user_input is not None:
            user_input = _resolve_streamer(self.hass, _flatten_room_form(user_input), existing)
            try:
                persisted = _apply_quick_favorite(user_input)
                errors: dict[str, str] = {}
            except ValueError:
                persisted = None
                errors = {"base": "invalid_quick_favorite"}
            merged = {**existing, **(persisted if persisted is not None else user_input)}
            for key in (
                CONF_TV_ENTITY, CONF_AUDIO_ENTITY, CONF_ANDROID_ADB_MEDIA, CONF_TV_SOURCE,
                CONF_CHANNELS_IP, CONF_CHANNELS_APP, CONF_DEFAULT_CHANNEL,
            ):
                merged[key] = (
                    persisted.get(key, "") if persisted is not None
                    else user_input.get(key, "")
                )
            # Multiple-entity selectors can omit the key when cleared.
            # Don't keep a stale Office -> Bar assignment after removing it.
            merged[CONF_ALEXA_ECHO_EVENTS] = user_input.get(
                CONF_ALEXA_ECHO_EVENTS, []
            )
            if not errors:
                errors = _validate(merged) or _validate_adb_room(self.hass, merged)
            # An edit must not let two independently configured rooms point
            # at the same streaming media player.
            if not errors:
                for other in self.hass.config_entries.async_entries(DOMAIN):
                    if other.entry_id == self.config_entry.entry_id:
                        continue
                    bound = other.options.get(
                        CONF_STREAMER_MEDIA, other.data.get(CONF_STREAMER_MEDIA)
                    )
                    if bound == merged[CONF_STREAMER_MEDIA]:
                        errors = {"base": "already_configured"}
                        break
                    if (not household_active and merged.get(CONF_ALEXA_SCENES, False)) and {
                        **other.data, **other.options
                    }.get(CONF_ALEXA_SCENES, False):
                        errors = {"base": "alexa_publisher_exists"}
                        break
            if not errors:
                others = [
                    entry for entry in self.hass.config_entries.async_entries(DOMAIN)
                    if entry.entry_id != self.config_entry.entry_id
                ]
                errors = _validate_alexa_room_assignments(
                    self.hass, merged, others
                )
            if errors:
                return self.async_show_form(
                    step_id="init",
                    data_schema=_schema(
                        {**merged, **{
                            k: user_input[k] for k in
                            (QUICK_FAVORITE_NAME, QUICK_FAVORITE_NUMBER)
                            if k in user_input
                        }},
                        show_name=False,
                        favorite_choices=_favorite_choices(
                            self.hass.config_entries.async_entries(DOMAIN)
                        ),
                        household_configured=household_active,
                hass=self.hass,
                    ),
                    errors=errors,
                )
            merged.pop(CONF_NAME, None)
            # OptionsFlowWithReload reloads this entry only after saving.
            return self.async_create_entry(data=merged)
        # A room configured before this feature may have no favorites.
        # Seed its first Configure form from OTHER rooms, but respect an
        # explicitly saved empty list (user chose to clear presets).
        defaults = dict(existing)
        if (not household_active and not defaults.get(CONF_FAVORITES)
                and CONF_FAVORITES not in self.config_entry.options):
            inherited = _inherited_favorites([
                entry for entry in self.hass.config_entries.async_entries(DOMAIN)
                if entry.entry_id != self.config_entry.entry_id
            ])
            if inherited:
                defaults[CONF_FAVORITES] = inherited
        return self.async_show_form(
            step_id="init",
            data_schema=_schema(
                defaults,
                show_name=False,
                favorite_choices=_favorite_choices(
                    self.hass.config_entries.async_entries(DOMAIN)
                ),
                household_configured=household_active,
                hass=self.hass,
            ),
        )


class CharmHouseholdOptionsFlow(config_entries.OptionsFlowWithReload):
    """Household configuration reloads independently of all TV entries."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        existing = {**self.config_entry.data, **self.config_entry.options}
        rooms = [entry for entry in self.hass.config_entries.async_entries(DOMAIN) if not is_household_entry(entry)]
        if user_input is not None:
            try:
                persisted = _flatten_household_form(user_input)
                errors = _validate_household(persisted)
            except (ValueError, TypeError):
                persisted = None
                errors = {"base": "invalid_household"}
            if not errors:
                # The room selection is form-only. Preserve each custom list.
                selected = set(persisted.get("inherit_rooms", []))
                valid_ids = {entry.entry_id for entry in rooms}
                if not selected.issubset(valid_ids):
                    return self.async_show_form(step_id="init", data_schema=_schema_household(user_input, rooms), errors={"base": "invalid_household"})
                if "inherit_rooms" in persisted or "shared_favorites" in user_input:
                    for entry in rooms:
                        prior = {**entry.data, **entry.options}.get(CONF_FAVORITES_MODE, FAVORITES_CUSTOM)
                        mode = FAVORITES_INHERIT if entry.entry_id in selected else ("extend" if prior == "extend" else FAVORITES_CUSTOM)
                        if {**entry.data, **entry.options}.get(CONF_FAVORITES_MODE, FAVORITES_CUSTOM) != mode:
                            self.hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_FAVORITES_MODE: mode})
                            # Loaded room reads favorites dynamically; avoid restarting playback.
                            for room in self.hass.data.get(DOMAIN, {}).get("rooms", {}).values():
                                if room.entry_id == entry.entry_id:
                                    room.config[CONF_FAVORITES_MODE] = mode
                                    room.notify()
                return self.async_create_entry(data={
                    **existing,
                    CONF_INTERFACE_MODE: persisted[CONF_INTERFACE_MODE],
                    CONF_HOUSEHOLD_FAVORITES: existing.get(CONF_HOUSEHOLD_FAVORITES, ""),
                    CONF_ROOM_ORDER: persisted.get(CONF_ROOM_ORDER, ""),
                    CONF_ALEXA_SCENES: persisted.get(CONF_ALEXA_SCENES, False),
                    "dvr_host": persisted.get("dvr_host", ""),
                    "alexa_routing_mode": persisted.get("alexa_routing_mode", existing.get("alexa_routing_mode", "room_aware")),
                    "alexa_direct_room": persisted.get("alexa_direct_room", existing.get("alexa_direct_room", "auto")),
                })
            return self.async_show_form(
                step_id="init", data_schema=_schema_household(user_input, rooms), errors=errors,
            )
        return self.async_show_form(
            step_id="init", data_schema=_schema_household(existing, rooms),
        )
