"""An independent CHaRM room orchestrates existing HA entities."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from typing import Any

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .android_package import normalize_android_package
from .channels import CHANNELS_APP_IDS, ChannelsClient
from .const import (
    CONF_AUDIO_ENTITY,
    CONF_VOLUME_BATCH,
    CONF_VOLUME_STEP,
    CONF_VOLUME_LIMIT,
    CONF_ANDROID_ADB_MEDIA,
    CONF_ADB_NAVIGATION,
    CONF_ALEXA_ECHO_EVENTS,
    CONF_CEC_ONLY,
    CONF_DEFAULT_CHANNEL,
    CONF_FAVORITES,
    CONF_FAVORITES_MODE,
    CONF_HDMI_SETTLE_SECONDS,
    CONF_NAME,
    CONF_ROOM_ICON,
    CONF_POWER_MODE,
    CONF_REMOTE_PROFILE,
    STREAMER_INTEGRATED,
    REMOTE_ANDROID,
    REMOTE_BRAVIA,
    CONF_STREAMER_MEDIA,
    CONF_STREAMER_REMOTE,
    CONF_STREAMER_TYPE,
    CONF_TV_ENTITY,
    CONF_TV_SOURCE,
    CONF_UNAVAILABLE_IS_OFF,
    CONF_TV_WAKE_VIA_STREAMER_CEC,
    POWER_HYBRID,
    STREAMER_APPLE,
    STREAMER_ANDROID,
)
from .favorites import (apple_video_url, android_youtube_command, normalize_channel,
                        parse_favorites, numeric_aliases, resolve_numeric_alias,
                        supports_video_favorite)
from .directv import catalog_for_settings, directv_adb_command, directv_url, normalize_callsign
from .xfinity import catalog_for_settings as xfinity_catalog, normalize_tuning_id as normalize_xfinity, xfinity_adb_command, xfinity_url
from .household import effective_favorites, room_favorites_mode
from .keymaps import translate
from .power import observed_power, power_quality, resolved_power

_LOGGER = logging.getLogger(__name__)


class CharmRoom:
    """One of any number of configured TV rooms."""

    def __init__(
        self, hass: HomeAssistant, room_id: str, entry_id: str,
        config: Mapping[str, Any],
    ) -> None:
        self.hass = hass
        self.room_id = room_id
        self.entry_id = entry_id
        self.config = dict(config)
        self.inferred_on: bool | None = None
        self._listeners: list[Callable[[], None]] = []
        self._sleep_timer: asyncio.TimerHandle | None = None
        self._volume_lock = asyncio.Lock()
        self._volume_generation = 0
        self._volume_batch = None
        self._volume_sent = None
        self._tune_lock = asyncio.Lock()
        # Last-request-wins: cancel the previous in-flight playback monitor
        # before issuing another channel link to the same room.
        self._active_tune_task: asyncio.Task | None = None
        self.tune_status = "idle"
        self.tune_detail = ""
        self.last_channel: str | None = None
        self.native_requested: str | None = None
        # A Channels app left idle overnight can reinitialize its guide on
        # the next tune even when Android reports the TV is powered on.
        self._last_android_verified_time: float | None = None

    @property
    def name(self) -> str:
        return str(self.config[CONF_NAME])

    @property
    def streamer_type(self) -> str:
        return str(self.config[CONF_STREAMER_TYPE])

    @property
    def tv_entity(self) -> str | None:
        # Integrated Android TVs have no separate streaming box. Their
        # media_player represents the physical TV as well.
        return (
            self.config.get(CONF_TV_ENTITY)
            or (
                self.config.get(CONF_STREAMER_MEDIA)
                if self.streamer_type == STREAMER_INTEGRATED
                else None
            )
        )

    @property
    def remote_profile(self) -> str:
        return str(self.config.get(CONF_REMOTE_PROFILE, REMOTE_ANDROID))

    @property
    def is_integrated(self) -> bool:
        return self.streamer_type == STREAMER_INTEGRATED

    def supports_video_favorite(self, number: str) -> bool:
        return supports_video_favorite(self.config, number)

    @property
    def favorites(self) -> list[dict[str, str]]:
        # Resolve the shared favorites dynamically rather than copying them.
        # Existing rooms default to custom so their old lists remain unchanged.
        household = self.hass.data.get("charm", {}).get("household")
        favorites = effective_favorites(self.config, household)
        native = self.streamer_type == STREAMER_APPLE or bool(self.config.get(CONF_ANDROID_ADB_MEDIA))
        for provider in ("directv", "xfinity"):
            if not native or not (household or {}).get(provider + "_enabled"):
                favorites = [fav for fav in favorites if not fav["number"].startswith(provider + ":")]
        return [fav for fav in favorites if self.supports_video_favorite(fav["number"])]

    @property
    def observed(self) -> bool | None:
        state = self.hass.states.get(self.tv_entity) if self.tv_entity else None
        return observed_power(
            state.state if state is not None else None,
            unavailable_is_off=bool(self.config.get(CONF_UNAVAILABLE_IS_OFF, False)),
        )

    @property
    def is_on(self) -> bool | None:
        return resolved_power(
            self.config.get(CONF_POWER_MODE, POWER_HYBRID),
            self.observed, self.inferred_on,
        )

    @property
    def quality(self) -> str:
        return power_quality(
            self.config.get(CONF_POWER_MODE, POWER_HYBRID),
            self.observed, self.inferred_on,
        )

    def dvr_channels(self):
        data = self.hass.data.get("charm", {})
        catalog = data.get("dvr_catalog")
        host = (data.get("household") or {}).get("dvr_host", "")
        return catalog.for_host(host).get("channels", []) if catalog else []

    def exact_keypad_numbers(self, channels=None, favorites=None):
        """Short whole channels that take precedence over the .1 shortcut."""
        if channels is None:
            channels = self.dvr_channels()
        if favorites is None:
            favorites = self.favorites
        numbers = {str(row["number"]) for rows in (channels, favorites) for row in rows}
        numbers.update(alias for row in favorites for alias in numeric_aliases(row))
        return sorted(number for number in numbers if len(number) <= 2 and number.isdigit())

    def as_dict(self) -> dict[str, Any]:
        data = self.hass.data.get("charm", {})
        channels = self.dvr_channels()
        directv = catalog_for_settings(data.get("household") or {}, channels)
        xfinity = xfinity_catalog(data.get("household") or {}, channels)
        logos = {item["number"]: item["logo"] for item in [*channels, *directv, *xfinity] if item.get("logo")}
        native = {item["number"]: item for item in [*directv, *xfinity]}
        favorites = [{**fav, "channel_aliases": [native.get(fav["number"], {}).get(k, "") for k in ("name", "callsign", "channel_number")], **({"logo": logos[fav["number"]]} if fav["number"] in logos else {})}
                     for fav in self.favorites]
        return {
            "id": self.room_id,
            "exact_keypad_numbers": self.exact_keypad_numbers(channels, favorites),
            "sleep_remaining": (
                max(0, self._sleep_timer.when() - self.hass.loop.time())
                if self._sleep_timer is not None else 0
            ),
            "name": self.name,
            "room_icon": self.config.get(CONF_ROOM_ICON, ""),
            "type": self.streamer_type,
            "remote_profile": self.remote_profile,
            "tv_entity": self.tv_entity,
            "streamer_media": self.config[CONF_STREAMER_MEDIA],
            "streamer_remote": self.config[CONF_STREAMER_REMOTE],
            "audio_entity": self.config.get(CONF_AUDIO_ENTITY, ""),
            "android_adb_launcher": bool(self.config.get(CONF_ANDROID_ADB_MEDIA)),
            "channels_app_package": str(self.config.get("channels_app", "") or ""),
            "favorites_mode": room_favorites_mode(self.config),
            "directv_enabled": bool((data.get("household") or {}).get("directv_enabled")),
            "xfinity_enabled": bool((data.get("household") or {}).get("xfinity_enabled")),
            # The panel may read a configured ADB *media_player* as a second
            # metadata source. An ADB remote has no media metadata and is
            # intentionally ignored by the UI. No additional polling or
            # network commands are needed.
            "android_adb_media_entity": self.config.get(CONF_ANDROID_ADB_MEDIA, ""),
            "adb_navigation": bool(self.config.get(CONF_ADB_NAVIGATION, False)),
            "alexa_echo_events": list(
                self.config.get(CONF_ALEXA_ECHO_EVENTS) or []
            ),
            "alexa_voice_routing": (
                "pilot_live" if self.config.get("alexa_live_enabled", False)
                else "observe_only"
            ),
            "is_on": self.is_on,
            "power_quality": self.quality,
            "tune_status": self.tune_status,
            "tune_detail": self.tune_detail,
            "last_channel": self.last_channel,
            "native_requested": self.native_requested,
            "favorites": favorites,
            "default_channel": self.config.get(CONF_DEFAULT_CHANNEL, ""),
            "android_api_configured": bool(self.config.get("channels_ip")),
            "channels_transport_configured": bool(self.channels_control_ip()),
        }

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def notify(self) -> None:
        for listener in tuple(self._listeners):
            listener()

    def validate_adb_launcher(self, entity: str) -> None:
        """Reject Android TV Remote entities passed as ADB launchers.

        Both integrations create remote.* entities, but only Android Debug
        Bridge can execute arbitrary shell input/event commands.
        """
        entry = er.async_get(self.hass).async_get(entity)
        if entry is not None and entry.platform != "androidtv":
            raise HomeAssistantError(
                f"CHaRM ADB launcher {entity!r} belongs to integration "
                f"{entry.platform!r}, not Android Debug Bridge (androidtv). "
                "In CHaRM room options, select the Android Debug Bridge "
                "remote in 'ADB app-launch remote' and keep the Android TV "
                "Remote entity in 'Navigation remote'."
            )

    async def call_required(
        self, domain: str, action: str, entity: str, **data: Any
    ) -> None:
        if not self.hass.services.has_service(domain, action):
            raise HomeAssistantError(f"HA action {domain}.{action} is unavailable")
        try:
            await self.hass.services.async_call(
                domain, action, {"entity_id": entity, **data}, blocking=True,
            )
        except Exception as err:
            raise HomeAssistantError(f"{domain}.{action} failed: {err}") from err

    async def call_optional(
        self, domain: str, action: str, entity: str, **data: Any
    ) -> None:
        try:
            await self.call_required(domain, action, entity, **data)
        except HomeAssistantError as err:
            _LOGGER.debug("Optional command for %s failed: %s", self.name, err)

    async def _tv_action(self, operation: str) -> None:
        tv = self.tv_entity
        if not tv:
            return
        if tv.startswith("remote."):
            await self.call_optional("remote", operation, tv)
        elif tv.startswith("media_player."):
            await self.call_optional("media_player", operation, tv)

    async def async_power_on(self) -> None:
        if self.is_integrated:
            # Do not issue multiple redundant power commands to the SAME TV:
            # some remotes or CEC chains interpret repeated power as a toggle.
            await self.call_required(
                "media_player", "turn_on", self.config[CONF_STREAMER_MEDIA]
            )
            self.inferred_on = True
            self.notify()
            return

        # Some LG webOS televisions cannot be woken through the direct HA
        # media_player when powered fully off (it reports unavailable).
        # The household's proven Kitchen workaround powers the TiVo off,
        # waits two seconds, then powers the TiVo back on: HDMI-CEC wakes
        # the LG. Keep this explicitly opt-in so other TV rooms never pulse
        # their streamers during an ordinary power-on.
        via_cec = (
            self.streamer_type == STREAMER_ANDROID
            and bool(self.config.get(CONF_TV_WAKE_VIA_STREAMER_CEC, False))
            and self.observed is not True
        )
        if via_cec:
            remote = self.config[CONF_STREAMER_REMOTE]
            if not self.tv_entity:
                raise HomeAssistantError(
                    f"{self.name}: CEC wake requires a separate TV status entity"
                )
            _LOGGER.info(
                "CHaRM %s: waking cold TV using streaming-box HDMI-CEC "
                "off/wait/on sequence", self.room_id,
            )
            await self.call_required("remote", "turn_off", remote)
            await asyncio.sleep(2)
            await self.call_required("remote", "turn_on", remote)
            # The old Kitchen flow allowed up to 15s for the LG to wake.
            # Observe actual TV state: the TiVo action being accepted alone
            # is not proof that the screen came on.
            for attempt in range(15):
                if self.observed is True:
                    break
                await asyncio.sleep(1)
            if self.observed is not True:
                # Check once more after the final second. We do not
                # claim successful power-on when the physical TV still
                # reports off/unavailable after the complete CEC pulse.
                self.inferred_on = None
                self.notify()
                raise HomeAssistantError(
                    f"{self.name}: streaming-box HDMI-CEC wake was sent, "
                    "but the television did not report on within 15s. "
                    "Check CEC and whether the TV actually woke."
                )
        else:
            await self._tv_action("turn_on")
            await self.call_optional("remote", "turn_on", self.config[CONF_STREAMER_REMOTE])
            await self.call_optional("media_player", "turn_on", self.config[CONF_STREAMER_MEDIA])
        source = str(self.config.get(CONF_TV_SOURCE, "")).strip()
        if source and self.tv_entity and self.tv_entity.startswith("media_player."):
            await self.call_optional("media_player", "select_source", self.tv_entity, source=source)
        self.inferred_on = True
        self.notify()

    def cancel_sleep_timer(self) -> None:
        """Forget any pending shutoff, including one queued for dispatch."""
        if self._sleep_timer is not None:
            self._sleep_timer.cancel()
            self._sleep_timer = None

    def start_sleep_timer(self, minutes: int) -> None:
        """Schedule only this room. Never hold the Alexa queue during a timer."""
        self.cancel_sleep_timer()

        async def expire() -> None:
            # A replacement, manual off or unload can win after the callback.
            if self._sleep_timer is not handle:
                return
            self._sleep_timer = None
            try:
                await self.async_power_off()
            except Exception:
                _LOGGER.exception("Sleep timer failed to turn off %s", self.room_id)

        def fire() -> None:
            self.hass.async_create_task(expire(), f"CHaRM sleep timer: {self.room_id}")

        handle = self.hass.loop.call_later(minutes * 60, fire)
        self._sleep_timer = handle

    async def async_power_off(self) -> None:
        self.cancel_volume_batch()
        self.cancel_sleep_timer()
        await self._interrupt_apple_tune()
        if self.is_integrated:
            await self.call_required(
                "media_player", "turn_off", self.config[CONF_STREAMER_MEDIA]
            )
            self.inferred_on = False
            self.notify()
            return
        remote = self.config[CONF_STREAMER_REMOTE]
        if self.streamer_type == STREAMER_APPLE:
            await self.call_required("remote", "send_command", remote, command="suspend")
        else:
            await self.call_required("remote", "turn_off", remote)
        await self._tv_action("turn_off")
        self.inferred_on = False
        self.notify()

    @staticmethod
    def _adb_navigation_keycode(key: str) -> int | None:
        """The Android keycodes accepted by ADB shell `input keyevent`."""
        return {
            "up": 19,       # KEYCODE_DPAD_UP
            "down": 20,     # KEYCODE_DPAD_DOWN
            "left": 21,     # KEYCODE_DPAD_LEFT
            "right": 22,    # KEYCODE_DPAD_RIGHT
            "select_hold": 23,
            "select": 23,   # KEYCODE_DPAD_CENTER
            "back": 4,      # KEYCODE_BACK
            "home": 3,      # KEYCODE_HOME
        }.get(key)

    async def _async_send_adb_navigation(self, key: str, adb: str) -> None:
        """Send a fixed navigation key on an explicitly configured ADB entity."""
        keycode = self._adb_navigation_keycode(key)
        if keycode is None:
            raise HomeAssistantError(f"No ADB navigation key for {key!r}")
        self.validate_adb_launcher(adb)
        command = "input keyevent --longpress 23" if key == "select_hold" else f"input keyevent {keycode}"
        if adb.startswith("remote."):
            await self.call_required("remote", "send_command", adb, command=command)
        elif adb.startswith("media_player."):
            await self.call_required("androidtv", "adb_command", adb, command=command)
        else:
            raise HomeAssistantError(
                "ADB navigation needs an Android Debug Bridge remote "
                "or media_player entity"
            )

    @staticmethod
    def _is_remote_keycode_error(error: HomeAssistantError) -> bool:
        """Only fail over on known invalid/unsupported remote key errors.

        An Android TV Remote command can be accepted yet have no effect on
        screen; HA offers no movement acknowledgement. We cannot infer
        a silent failure or make an unsolicited second navigation movement.
        """
        message = str(error).casefold()
        return (
            "remotekeycode" in message
            or "invalid keycode" in message
            or "invalid key code" in message
            or "unknown keycode" in message
            or "unsupported key" in message
        )

    def _remember_adb_navigation(self) -> None:
        """Keep the successful ADB fallback active and save the room checkbox."""
        if self.config.get(CONF_ADB_NAVIGATION, False):
            return
        self.config[CONF_ADB_NAVIGATION] = True
        self.notify()
        # Save the setting to HA's persistent per-room options, so the same
        # choice is visible in Configure and survives restarting Home Assistant.
        # This room already uses OptionsFlowWithReload for UI option edits.
        entry = self.hass.config_entries.async_get_entry(self.entry_id)
        if entry is not None and entry.options.get(CONF_ADB_NAVIGATION) is not True:
            self.hass.config_entries.async_update_entry(
                entry, options={**entry.options, CONF_ADB_NAVIGATION: True}
            )
        _LOGGER.info(
            "CHaRM room %s: automatically enabled ADB navigation after "
            "Android TV Remote rejected a keycode",
            self.room_id,
        )

    async def _interrupt_apple_tune(self) -> None:
        self.native_requested = None
        task = self._active_tune_task
        if task is None or task is asyncio.current_task() or task.done():
            return
        task.cancel()
        # Wait only for cancellation cleanup, not the playback guard.
        await asyncio.gather(task, return_exceptions=True)
        if self._active_tune_task is None and self.tune_status == "tuning":
            self.tune_status = "idle"
            self.tune_detail = "Playback verification interrupted by remote command"
            self.notify()

    def channels_control_ip(self):
        """Use the configured local client, or a uniquely mapped DVR client."""
        from .favorites import normalize_client_ip
        data = self.hass.data.get("charm", {})
        settings = data.get("household") or {}
        activity = data.get("dvr_activity")
        ip = self.config.get("channels_ip", "")
        if not ip and activity:
            identity = activity.mapping(self, settings)
            if identity not in ("auto", "none") and sum(activity.mapping(r, settings) == identity for r in data.get("rooms", {}).values()) == 1:
                ip = next((c["ip"] for c in activity.choices(settings) if c["id"] == identity), "")
        try:
            return normalize_client_ip(ip) if ip else ""
        except ValueError:
            return ""

    def active_channels_ip(self) -> str:
        """Share the foreground check between transport and physical remotes."""
        from .channels import apple_channels_active
        ip = self.channels_control_ip()
        media = self.hass.states.get(self.config[CONF_STREAMER_MEDIA])
        remote = self.hass.states.get(self.config[CONF_STREAMER_REMOTE])
        attrs = media.attributes if media else {}
        foreground = remote.attributes.get("current_activity", "") if remote else ""
        active = apple_channels_active(attrs)
        if self.streamer_type != STREAMER_APPLE and foreground:
            active = foreground in CHANNELS_APP_IDS or foreground == self.config.get("channels_app") or foreground.casefold() in ("channels", "channels beta")
        return ip if ip and self.is_on is True and active else ""

    async def async_channels_transport(self, key):
        from .favorites import channels_url
        from homeassistant.helpers.aiohttp_client import async_get_clientsession
        from aiohttp import ClientTimeout
        ip = self.active_channels_ip()
        if not ip:
            raise HomeAssistantError("Open Channels on this television and configure its local client IP or DVR mapping.")
        endpoint = {"seek_backward": "seek_backward", "seek_forward": "seek_forward",
                    "chapter_backward": "skip_backward", "chapter_forward": "skip_forward",
                    "record_toggle": "toggle_record"}[key]
        session = async_get_clientsession(self.hass)
        url = channels_url(ip)
        try:
            if key == "record_toggle":
                # Never toggle a stale channel or a library recording.
                async with session.get(url + "/status", timeout=ClientTimeout(total=3), allow_redirects=False) as response:
                    response.raise_for_status()
                    status = await response.json(content_type=None)
                if status.get("status") not in ("playing", "paused") or not (status.get("channel") or {}).get("number"):
                    raise HomeAssistantError("Recording requires current live television in Channels.")
            async with session.post(url + "/" + endpoint, timeout=ClientTimeout(total=3), allow_redirects=False) as response:
                response.raise_for_status()
        except HomeAssistantError:
            raise
        except Exception as error:
            raise HomeAssistantError(f"Channels {endpoint} failed: {error}") from error

    async def async_send_key(self, key: str) -> None:
        await self._interrupt_apple_tune()
        if key in ("seek_backward", "seek_forward", "chapter_backward", "chapter_forward", "record_toggle"):
            await self.async_channels_transport(key)
            return
        # The media-player toggle is portable across TV types.
        if key == "play_pause":
            await self.call_required(
                "media_player", "media_play_pause",
                self.config[CONF_STREAMER_MEDIA],
            )
            return

        adb = str(self.config.get(CONF_ANDROID_ADB_MEDIA) or "")
        is_android = (
            self.streamer_type != STREAMER_APPLE
            and self.remote_profile == REMOTE_ANDROID
        )
        is_adb_key = self._adb_navigation_keycode(key) is not None

        # A remembered or manually enabled ADB navigation setting bypasses
        # the rejected key protocol from the very next command onward.
        if is_android and is_adb_key and adb and self.config.get(
            CONF_ADB_NAVIGATION, False
        ):
            await self._async_send_adb_navigation(key, adb)
            return

        hold = key == "select_hold"
        if hold and self.is_integrated and self.remote_profile == REMOTE_BRAVIA:
            if adb:
                await self._async_send_adb_navigation(key, adb)
                return
            raise HomeAssistantError("Holding OK on Bravia requires an ADB launcher.")
        command = translate(
            REMOTE_BRAVIA
            if self.is_integrated and self.remote_profile == REMOTE_BRAVIA
            else self.streamer_type,
            "select" if hold else key,
        )
        try:
            await self.call_required(
                "remote", "send_command", self.config[CONF_STREAMER_REMOTE],
                command=command, **({"hold_secs": 1} if hold else {}),
            )
        except HomeAssistantError as original_error:
            if not (
                is_android and is_adb_key and adb
                and self._is_remote_keycode_error(original_error)
            ):
                raise

            # A rejected DPAD command did not reach the TV. Retry this
            # ONE key on the already-selected ADB launcher. Persist only
            # after HA accepts the ADB command. Do not change other rooms.
            try:
                await self._async_send_adb_navigation(key, adb)
            except HomeAssistantError as adb_error:
                raise HomeAssistantError(
                    f"{self.name}: normal navigation failed "
                    f"({original_error}); ADB fallback also failed "
                    f"({adb_error}). Check both CHaRM remote fields."
                ) from adb_error
            self._remember_adb_navigation()

    def cancel_volume_batch(self) -> None:
        """Invalidate unsent taps, including a batch waiting for the service lock."""
        self._volume_generation += 1
        self._volume_batch = None
        self._volume_sent = None

    def _volume_reading(self, entity):
        state = self.hass.states.get(entity)
        if state is None or state.state in ("off", "standby", "unknown", "unavailable"):
            raise HomeAssistantError("Receiver is off or unavailable")
        attrs = state.attributes
        level = attrs.get("volume_level")
        if (not isinstance(level, (int, float)) or isinstance(level, bool)
                or not 0 <= level <= 1
                or not (attrs.get("supported_features", 0) & MediaPlayerEntityFeature.VOLUME_SET)):
            raise HomeAssistantError("Absolute volume needs volume feedback and volume_set support")
        return (entity, attrs.get("source"), attrs.get("is_volume_muted")), level

    def volume_context(self):
        """Keep a held key on the input where it started."""
        entity = self.config.get(CONF_AUDIO_ENTITY)
        if not entity:
            return None
        state = self.hass.states.get(entity)
        if state is None:
            return None
        return (entity, state.attributes.get("source"), state.attributes.get("is_volume_muted"),
                state.state in ("off", "standby", "unknown", "unavailable"), self._volume_generation)

    async def _volume_tap(self, entity, direction):
        context, level = self._volume_reading(entity)
        batch = self._volume_batch
        if batch and batch["context"] != context:
            self.cancel_volume_batch()
            batch = None
        if not batch:
            batch = {"context": context, "base": level, "delta": 0,
                     "generation": self._volume_generation}
            self._volume_batch = batch
            batch["task"] = self.hass.async_create_task(
                self._flush_volume(batch), "CHaRM volume taps"
            )
        batch["delta"] += direction
        batch["last"] = self.hass.loop.time()
        await asyncio.shield(batch["task"])

    async def _flush_volume(self, batch):
        # Merge very close taps. While HA is busy keep just one pending batch.
        await asyncio.sleep(0.08)
        async with self._volume_lock:
            if self._volume_batch is not batch:
                return
            self._volume_batch = None
            if batch["delta"] and self.hass.loop.time() - batch["last"] < 0.35:
                await self._send_volume(batch)

    async def _send_volume(self, batch):
        """Follow an active burst without waiting for each state echo."""
        entity = batch["context"][0]
        context, level = self._volume_reading(entity)
        if context != batch["context"]:
            self._volume_sent = None
            return
        now = self.hass.loop.time()
        level = round(level, 5)
        sent = self._volume_sent
        path = [level]
        if sent and sent[0] == context and level in sent[1]:
            # Trim confirmed points. Never keep extrapolating from stale data.
            path = sent[1][sent[1].index(level):]
            if len(path) > 1 and now - sent[2] > 0.8:
                # Never turn a stale Down tap into a louder absolute target.
                if batch["delta"] < 0:
                    await self.call_required("media_player", "volume_down", entity)
                return
        elif level != round(batch["base"], 5):
            # An external change during this batch takes priority.
            self._volume_sent = None
            return
        step = float(self.config.get(CONF_VOLUME_STEP, 1)) / 100
        limit = float(self.config.get(CONF_VOLUME_LIMIT, 50)) / 100
        if not 0.005 <= step <= 0.03 or not 0.01 <= limit <= 1:
            raise HomeAssistantError("Check the room volume step and limit")
        delta = batch["delta"]
        base = path[-1]
        # A Down command must never raise the reported level, or vice versa.
        if (base - level) * delta < 0:
            base = level
            path = [level]
        low = max(0, level - 0.05)
        high = min(max(level, limit), level + 0.05)
        target = round(max(low, min(high, base + delta * step)), 5)
        if target == base:
            return
        try:
            await self.call_required("media_player", "volume_set", entity, volume_level=target)
        except Exception:
            self.cancel_volume_batch()
            raise
        if batch["generation"] == self._volume_generation:
            self._volume_sent = (context, path + [target], now)

    async def async_volume(self, operation: str, *, repeat: bool = False) -> None:
        entity = (
            self.config.get(CONF_AUDIO_ENTITY)
            or (
                self.tv_entity
                if self.tv_entity and self.tv_entity.startswith("media_player.")
                else None
            )
            or self.config[CONF_STREAMER_MEDIA]
        )
        if not entity.startswith("media_player."):
            raise HomeAssistantError("Select a media_player entity for room audio")
        if operation == "mute":
            self.cancel_volume_batch()
            state = self.hass.states.get(entity)
            muted = bool(state.attributes.get("is_volume_muted", False)) if state else False
            await self.call_required(
                "media_player", "volume_mute", entity, is_volume_muted=not muted,
            )
        elif operation in ("volume_up", "volume_down"):
            if self.config.get(CONF_VOLUME_BATCH) and self.config.get(CONF_AUDIO_ENTITY):
                direction = 1 if operation == "volume_up" else -1
                if not repeat:
                    await self._volume_tap(entity, direction)
                elif not self._volume_lock.locked() and self._volume_batch is None:
                    # Repeats are disposable. Never queue a repeat behind a tap.
                    async with self._volume_lock:
                        context, level = self._volume_reading(entity)
                        await self._send_volume({"context": context, "base": level,
                                                 "delta": direction,
                                                 "generation": self._volume_generation})
            else:
                await self.call_required("media_player", operation, entity)
        else:
            raise HomeAssistantError("Invalid volume action")

    async def async_tune(self, channel: str) -> None:
        """Latest channel request wins; keep device actions serialized.

        Verification may take 30+ seconds on Apple TV or 95 seconds on a
        cold Android box. Holding off the *next* channel selection until the
        previous monitor finishes makes channel surfing unusable. Cancel the
        superseded monitor, then take the same lock before sending new device
        commands. Unrelated rooms remain independent.
        """
        if str(channel).startswith("video:"):
            if not self.supports_video_favorite(channel):
                raise HomeAssistantError(
                    "Video favorites require an Apple TV or a YouTube link and Android ADB launcher"
                )
            url = apple_video_url(channel[6:])
            await self._async_native_link(
                "Video link", url,
                android_command=lambda: android_youtube_command(channel[6:]),
            )
            return
        if str(channel).startswith("directv:"):
            await self.async_tune_directv(str(channel)[8:])
            return
        if str(channel).startswith("xfinity:"):
            await self.async_tune_xfinity(str(channel))
            return
        number = resolve_numeric_alias(normalize_channel(channel), self.favorites)
        current = asyncio.current_task()
        previous = self._active_tune_task
        if previous is not None and previous is not current and not previous.done():
            previous.cancel()
        self._active_tune_task = current
        try:
            async with self._tune_lock:
                # A later request can supersede us while we wait for the
                # older tune to release the lock. Never dispatch stale work.
                if self._active_tune_task is not current:
                    return
                self.native_requested = None
                self.tune_status = "tuning"
                self.tune_detail = f"Requesting live channel {number}"
                self.notify()
                try:
                    # Delay only on cold/unknown starts. Channel changes in an
                    # already-on room remain fast. The setting is per room, so
                    # an AVR/projector/fiber HDMI chain doesn't slow other TVs.
                    already_on = self.is_on is True
                    # Do not re-wake an already-on TV/AVR, especially when
                    # Alexa is changing channels on an Apple TV/CEC room.
                    if not already_on:
                        await self.async_power_on()
                    delay = float(self.config.get(CONF_HDMI_SETTLE_SECONDS, 0))
                    if not already_on and delay > 0:
                        self.tune_detail = (
                            f"Waiting {delay:g}s for room HDMI/AVR startup"
                        )
                        self.notify()
                        await asyncio.sleep(delay)
                    client = ChannelsClient(self)
                    if self.streamer_type != STREAMER_APPLE:
                        loop = asyncio.get_running_loop()
                        last = self._last_android_verified_time
                        # Cold = TV was off, first tune since HA started, or idle
                        # >=3 hours. This changes retries only, not initial latency
                        # when the client is already responsive.
                        client.cold_start = (
                            not already_on or last is None
                            or loop.time() - last >= 3 * 60 * 60
                        )
                    result = await client.tune(number)
                    if self.streamer_type != STREAMER_APPLE:
                        self._last_android_verified_time = (
                            asyncio.get_running_loop().time()
                        )
                except Exception as err:
                    self.tune_status = "error"
                    self.tune_detail = str(err)
                    self.notify()
                    raise HomeAssistantError(f"{self.name}: {err}") from err
                self.last_channel = number
                # Failed disk persistence must not turn a successful live tune
                # into a false command failure. The in-memory channel still works.
                store = getattr(self, "_last_channel_store", None)
                if store is not None:
                    try:
                        await store.async_save({"last_channel": number})
                    except Exception:
                        _LOGGER.exception(
                            "CHaRM %s: could not persist last live channel",
                            self.room_id,
                        )
                self.tune_status = result
                self.tune_detail = (
                    f"Channel {number} verified live" if result == "verified_channel"
                    else f"Channels playing after request {number}; exact channel unverified on Apple TV"
                )
                self.notify()

        except asyncio.CancelledError:
            # Another tune superseded this request, or HA is shutting down.
            # Do not write an error that would mask the newer request's status.
            raise
        finally:
            if self._active_tune_task is current:
                self._active_tune_task = None

    async def async_tune_directv(self, callsign: str) -> None:
        """Dispatch a native DIRECTV tune using the shared room tune lock."""
        if not (self.hass.data.get("charm", {}).get("household") or {}).get("directv_enabled"):
            raise HomeAssistantError("Enable DIRECTV in CHaRM Household settings first")
        call = normalize_callsign(callsign)
        current = asyncio.current_task()
        previous = self._active_tune_task
        if previous is not None and previous is not current and not previous.done():
            previous.cancel()
        self._active_tune_task = current
        try:
            async with self._tune_lock:
                if self._active_tune_task is not current:
                    return
                self.native_requested = None
                self.tune_status = "tuning"
                self.tune_detail = f"Requesting DIRECTV {call}"
                self.notify()
                try:
                    if self.is_on is not True:
                        await self.async_power_on()
                        delay = float(self.config.get(CONF_HDMI_SETTLE_SECONDS, 0))
                        if delay > 0:
                            await asyncio.sleep(delay)
                    if self.streamer_type == STREAMER_APPLE:
                        await self.call_required(
                            "media_player", "play_media", self.config[CONF_STREAMER_MEDIA],
                            media_content_type="url", media_content_id=directv_url(call, apple=True),
                        )
                    else:
                        adb = self.config.get(CONF_ANDROID_ADB_MEDIA)
                        if not adb:
                            raise HomeAssistantError("DIRECTV requires an Android ADB entity")
                        self.validate_adb_launcher(adb)
                        command = directv_adb_command(call)
                        if adb.startswith("remote."):
                            await self.call_required("remote", "send_command", adb, command=command)
                        elif adb.startswith("media_player."):
                            await self.call_required("androidtv", "adb_command", adb, command=command)
                        else:
                            raise HomeAssistantError("Invalid ADB entity")
                except Exception as err:
                    self.tune_status = "error"
                    self.tune_detail = str(err)
                    self.notify()
                    raise
                self.tune_status = "requested"
                self.tune_detail = f"DIRECTV {call} requested; playback not verified"
                self.native_requested = "directv:" + call
                self.notify()
        finally:
            if self._active_tune_task is current:
                self._active_tune_task = None

    async def async_tune_xfinity(self, channel: str) -> None:
        """Dispatch a native Xfinity tune using the shared room tune lock."""
        if not (self.hass.data.get("charm", {}).get("household") or {}).get("xfinity_enabled"):
            raise HomeAssistantError("Enable Xfinity in CHaRM Household settings first")
        key = normalize_xfinity(channel)
        settings = self.hass.data.get("charm", {}).get("household") or {}
        row = next((item for item in xfinity_catalog(settings) if item["number"] == key), None)
        if row is None:
            raise HomeAssistantError("Xfinity channel not in catalog; import your lineup")
        call = row["callsign"]
        await self._async_native_link(
            f"Xfinity {call}", xfinity_url(row, apple=True),
            android_command=lambda: xfinity_adb_command(row), favorite_key=key,
        )

    def _apple_activity(self) -> str:
        remote = self.hass.states.get(self.config.get(CONF_STREAMER_REMOTE, ""))
        media = self.hass.states.get(self.config[CONF_STREAMER_MEDIA])
        activity = remote.attributes.get("current_activity") if remote else None
        if not activity and media:
            activity = media.attributes.get("app_id") or media.attributes.get("app_name")
        return str(activity or "").strip().casefold()

    async def _prepare_xfinity_apple(self) -> None:
        names = {"stream", "xfinity", "xfinity stream", "com.comcast.cim.x2"}
        if self._apple_activity() in names:
            return
        entity = self.config[CONF_STREAMER_MEDIA]
        state = self.hass.states.get(entity)
        choices = (state.attributes.get("source_list") or []) if state else []
        source = next((s for s in choices if isinstance(s, str) and s.casefold() in names), None)
        if source:
            await self.call_required("media_player", "select_source", entity, source=source)
            for _ in range(8):
                if self._apple_activity() in names:
                    break
                await asyncio.sleep(0.25)

    async def _async_native_link(
        self, label: str, apple_url: str, android_command: Callable[[], str] | None = None,
        favorite_key: str | None = None,
    ) -> None:
        current = asyncio.current_task()
        previous = self._active_tune_task
        if previous is not None and previous is not current and not previous.done():
            previous.cancel()
        self._active_tune_task = current
        try:
            async with self._tune_lock:
                if self._active_tune_task is not current:
                    return
                self.native_requested = None
                self.tune_status = "tuning"
                self.tune_detail = f"Requesting {label}"
                self.notify()
                try:
                    if self.is_on is not True:
                        await self.async_power_on()
                        delay = float(self.config.get(CONF_HDMI_SETTLE_SECONDS, 0))
                        if delay > 0:
                            await asyncio.sleep(delay)
                    if self.streamer_type == STREAMER_APPLE:
                        if apple_url.startswith("xtv://"):
                            await self._prepare_xfinity_apple()
                        await self.call_required(
                            "media_player", "play_media", self.config[CONF_STREAMER_MEDIA],
                            media_content_type="url", media_content_id=apple_url,
                        )
                    else:
                        adb = self.config.get(CONF_ANDROID_ADB_MEDIA)
                        if not adb or android_command is None:
                            raise HomeAssistantError(f"{label} requires an Android ADB entity")
                        self.validate_adb_launcher(adb)
                        command = android_command()
                        if adb.startswith("remote."):
                            await self.call_required("remote", "send_command", adb, command=command)
                        elif adb.startswith("media_player."):
                            await self.call_required("androidtv", "adb_command", adb, command=command)
                        else:
                            raise HomeAssistantError("Invalid ADB entity")
                except Exception as err:
                    self.tune_status = "error"
                    self.tune_detail = str(err)
                    self.notify()
                    raise
                self.tune_status = "requested"
                self.tune_detail = f"{label} requested; playback not verified"
                self.native_requested = favorite_key
                self.notify()
        finally:
            if self._active_tune_task is current:
                self._active_tune_task = None

    async def async_watch(self) -> None:
        """One-button live TV: prefer current room's last live tune, then default."""
        channel = self.last_channel or str(
            self.config.get(CONF_DEFAULT_CHANNEL, "")
        ).strip()
        if not channel:
            raise HomeAssistantError(
                f"{self.name}: set a default channel or tune a favorite first"
            )
        await self.async_tune(channel)

    async def async_guide(self) -> None:
        await self._interrupt_apple_tune()
        if self.streamer_type != STREAMER_APPLE or self.is_on is not True:
            await self.async_power_on()
        try:
            await ChannelsClient(self).guide()
        except Exception as err:
            raise HomeAssistantError(f"{self.name}: cannot open Channels guide: {err}") from err

    async def async_channels_home(self) -> None:
        """Return to Channels' Library, preserving native Android Home.

        Physical TiVo Button Detector remapping is distinct from the HOME
        key sent by Home Assistant's Android TV Remote integration. Using
        the Channels client navigation API avoids exiting to the OS launcher
        while the user is recovering from a guide navigation problem.
        """
        await self._interrupt_apple_tune()
        try:
            await ChannelsClient(self).channels_home()
        except Exception as err:
            raise HomeAssistantError(
                f"{self.name}: cannot open Channels Home/Library: {err}"
            ) from err

    def app_identifier(self, name: str) -> str:
        """Map streaming app display labels to Android package IDs.

        Bravia-native media players match app labels/URIs. Android TV Remote
        media players normally need an installed package ID, not a title.
        """
        if name.casefold() != "channels":
            if self.streamer_type != STREAMER_APPLE:
                return {
                    "netflix": "com.netflix.ninja",
                    "disney+": "com.disney.disneyplus",
                    "disney plus": "com.disney.disneyplus",
                    "prime video": "com.amazon.amazonvideo.livingroom",
                    "apple tv": "com.apple.atve.androidtv.appletv",
                    "directv": "com.att.tv",
                    "xfinity": "com.xfinity.cloudtvr.tenfoot",
                    "xfinity stream": "com.xfinity.cloudtvr.tenfoot",
                }.get(name.casefold(), name)
            return name
        configured = str(self.config.get("channels_app", "") or "").strip()
        if self.config.get(CONF_ANDROID_ADB_MEDIA) and configured.casefold() in ("", "channels", "channels beta"):
            return "com.getchannels.dvr.app.beta" if configured.casefold() == "channels beta" else "com.getchannels.dvr.app"
        if configured:
            return configured
        return (
            "Channels"
            if self.is_integrated and self.remote_profile == REMOTE_BRAVIA
            else "com.getchannels.dvr.app"
        )

    async def async_launch_app(self, name: str) -> None:
        """Open an application on the room's playback device.

        Never switch a physical TV to HDMI for its native Android apps.
        """
        await self._interrupt_apple_tune()
        # An external Android room may already have been powered on by
        # async_tune before the Channels foreground launcher runs. Avoid
        # resending TV/CEC power and HDMI source changes unnecessarily.
        if self.streamer_type != STREAMER_ANDROID or self.is_on is not True:
            await self.async_power_on()
        media = self.config[CONF_STREAMER_MEDIA]
        app = self.app_identifier(name)

        if self.streamer_type == STREAMER_APPLE:
            state = self.hass.states.get(media)
            choices = state.attributes.get("source_list", []) if state else []
            aliases = {"apple tv": {"apple tv", "apple tv+", "tv"}, "disney+": {"disney+", "disney plus"}, "prime video": {"prime video", "amazon prime video"}, "netflix": {"netflix"}, "channels": {"channels", "channels beta"}, "directv": {"directv", "directv stream"}, "xfinity": {"stream", "xfinity", "xfinity stream"}, "xfinity stream": {"stream", "xfinity", "xfinity stream"}}
            if isinstance(choices, list) and name not in choices:
                name = next((choice for choice in choices if isinstance(choice, str) and choice.strip().casefold() in aliases.get(name.casefold(), {name.casefold()})), name)
            if not isinstance(choices, list) or name not in choices:
                raise HomeAssistantError(
                    f"{self.name}: {name!r} is not in the Apple TV source list"
                )
            await self.call_required(
                "media_player", "select_source", media, source=name
            )
            return

        adb_media = self.config.get(CONF_ANDROID_ADB_MEDIA)
        if name.casefold() in {"xfinity", "xfinity stream"} and adb_media:
            self.validate_adb_launcher(adb_media)
            command = "am start -W -n com.xfinity.cloudtvr.tenfoot/com.xfinity.common.view.LaunchActivity"
            if adb_media.startswith("remote."):
                await self.call_required("remote", "send_command", adb_media, command=command)
            elif adb_media.startswith("media_player."):
                await self.call_required("androidtv", "adb_command", adb_media, command=command)
            else:
                raise HomeAssistantError("Invalid ADB entity")
            return
        if name.casefold() in {"channels", "netflix", "prime video", "apple tv", "disney+", "disney plus", "directv"} and adb_media:
            self.validate_adb_launcher(adb_media)
            # Optional and explicitly selected per room. This calls HA's
            # Android Debug Bridge integration, NOT the Android TV Remote
            # market://launch path broken by recent Google Play versions.
            # Verified on Sony XBR-49X800H: package launcher via Android's
            # leanback intent (no assumption about an internal activity name).
            # Validate any custom package before placing it into ADB shell
            # text. The selector supports custom package IDs, but never
            # arbitrary commands or unescaped shell characters.
            package = normalize_android_package(app) or "com.getchannels.dvr.app"
            command = (
                f"monkey -p {package} "
                "-c android.intent.category.LEANBACK_LAUNCHER 1"
            )
            if adb_media.startswith("remote."):
                # Home Assistant 2026 Android Debug Bridge can expose a
                # remote entity only; its remote.send_command accepts
                # raw ADB shell commands. Do not confuse it with the
                # separate Android TV Remote integration's key commands.
                await self.call_required(
                    "remote", "send_command", adb_media, command=command,
                )
            elif adb_media.startswith("media_player."):
                # Preserve previous HA ADB media-player setups.
                await self.call_required(
                    "androidtv", "adb_command", adb_media, command=command,
                )
            else:
                raise HomeAssistantError(
                    "ADB launcher must be a remote or media_player entity"
                )
            return

        if (name.casefold() == "channels"
                and self.streamer_type == STREAMER_ANDROID
                and bool(normalize_android_package(app))):
            # TiVo Stream 4K's Android TV Remote supports activity-based
            # remote.turn_on, as used by the household's proven TiVo scripts.
            # This bypasses the Android TV Remote market://launch method,
            # which can fail after Google Play Store updates. The caller
            # verifies the foreground app BEFORE sending live tune/Guide.
            await self.call_required(
                "remote", "turn_on",
                self.config[CONF_STREAMER_REMOTE], activity=app,
            )
            return

        # Other Android devices may use the standard package app launcher.
        # Some Play Store versions silently reject it; tune will verify
        # actual foreground identity and fail closed if launch did not work.
        await self.call_required(
            "media_player", "play_media", media,
            media_content_type="app", media_content_id=app,
        )
