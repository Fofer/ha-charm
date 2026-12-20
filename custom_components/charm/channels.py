"""Channels app transport using platform-specific, bounded live tuning.

Android local Channels client API is documented at port 57000.
Apple TV uses Channels tvOS deep links through the HA Apple TV media player.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import quote

from aiohttp import ClientConnectorError, ClientError, ClientTimeout
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import (
    CONF_APPLE_POST_TUNE_GUARD_SECONDS,
    CONF_ANDROID_ADB_MEDIA,
    CONF_CHANNELS_APP,
    CONF_CHANNELS_IP,
    CONF_CHANNELS_SCHEME,
    CONF_STREAMER_MEDIA,
    CONF_STREAMER_REMOTE,
    STREAMER_ANDROID,
    STREAMER_INTEGRATED,
    REMOTE_BRAVIA,
    STREAMER_APPLE,
)
from .android_package import expected_channels_packages, normalize_android_package
from .favorites import channels_url, normalize_channel
from .playback_guard import ApplePlaybackGuard

_LOGGER = logging.getLogger(__name__)
CHANNELS_APP_IDS = frozenset({"com.getchannels.dvr", "com.getchannels.dvr.app", "com.getchannels.dvr.app.beta"})
MAX_ATTEMPTS = 2
VERIFY_READS = 7
# On Android/Fire TV, Channels may be visible and serve its HTTP API while
# still building the initial guide. A cold launch can take 60-90 seconds.
# These additional attempts apply ONLY to a cold or long-idle client.
COLD_START_TIMEOUT_SECONDS = 95.0
COLD_MAX_ATTEMPTS = 6
COLD_VERIFY_READS = 9
APPLE_VERIFY_BASE_SECONDS = 18.0
POLL_SECONDS = 1.5
# Old TiVo room script allowed 10s for Android TV Remote current_activity.
# Cold launches/HA event delivery can take longer than the previous 4.25s.
ANDROID_LAUNCH_READS = 17
ANDROID_LAUNCH_POLL_SECONDS = 0.75


def android_is_live(status: dict[str, Any], channel: str) -> bool:
    """Verify *actual* channel number plus live playback state."""
    obj = status.get("channel")
    actual = str(obj.get("number", "")) if isinstance(obj, dict) else ""
    return status.get("status") == "playing" and actual == channel


def apple_channels_active(attributes: dict[str, Any]) -> bool:
    """Check app ID/name, never trust generic playing from another app."""
    return (
        attributes.get("app_id") in CHANNELS_APP_IDS
        or str(attributes.get("app_name", "")).lower() in ("channels", "channels beta")
        or str(attributes.get("source", "")).lower() == "channels"
    )


class ChannelsClient:
    """Per-room playback adapter. No global state, so rooms are independent."""

    def __init__(self, room: Any) -> None:
        self.room = room

    async def notify_digits(self, ip: str, digits: str, timeout: int) -> None:
        """Best-effort tvOS overlay; never interfere with channel tuning."""
        try:
            session = async_get_clientsession(self.room.hass)
            async with session.post(
                f"{channels_url(ip)}/notify",
                json={"title": digits, "message": "", "timeout": timeout},
                timeout=ClientTimeout(total=1),
                allow_redirects=False,
            ) as response:
                response.raise_for_status()
        except (ClientError, asyncio.TimeoutError, ValueError) as err:
            _LOGGER.debug("Channels digit notification unavailable: %s", err)

    async def _api(self, method: str, endpoint: str) -> dict[str, Any]:
        ip = self.room.config.get(CONF_CHANNELS_IP, "")
        if not ip:
            raise ValueError(
                "Android Channels requires the streaming device's private LAN IP in CHaRM room options"
            )
        session = async_get_clientsession(self.room.hass)
        url = f"{channels_url(ip)}/{endpoint}"
        try:
            async with session.request(
                method, url, timeout=ClientTimeout(total=5)
            ) as response:
                response.raise_for_status()
                if method == "GET":
                    result = await response.json(content_type=None)
                    if not isinstance(result, dict):
                        raise ValueError("Unexpected Channels status response")
                    return result
                return {}
        except ClientConnectorError as err:
            raise RuntimeError(
                f"No Channels app API is listening at {ip}:57000. "
                "Open the Channels app on this TV first, verify the TV IP, "
                f"then check {channels_url(ip)}/status from your LAN."
            ) from err
        except (ClientError, asyncio.TimeoutError, ValueError) as err:
            raise RuntimeError(
                f"Channels Android API request failed ({method} {endpoint}): {err}"
            ) from err

    async def ensure_android_foreground(self) -> bool:
        """Foreground Channels on Android, verifying app identity when available.

        A successful Channels API response does not prove Channels is visible.
        This routine is shared by live tune and Guide navigation.
        """
        # The Android TV Remote integration normally launches package IDs
        # through Google's market://launch mechanism. Recent Play Store
        # versions can reject it and disconnect the remote temporarily.
        # If Channels is ALREADY the foreground app, do not launch again:
        # just use its independently reachable local API.
        media = self.room.config[CONF_STREAMER_MEDIA]
        remote = self.room.config[CONF_STREAMER_REMOTE]
        state_media = self.room.hass.states.get(media)
        state_remote = self.room.hass.states.get(remote)
        remote_activity = str(
            state_remote.attributes.get("current_activity", "")
            if state_remote else ""
        )
        media_app_ids = tuple(
            str(value) for value in (
                state_media.attributes.get("app_id") if state_media else None,
                state_media.attributes.get("app_name") if state_media else None,
                state_media.attributes.get("source") if state_media else None,
            ) if value is not None
        )
        # Accept a validated custom Channels package as the foreground
        # identity too. A generic Android app label alone is not enough.
        configured_app = str(self.room.config.get(CONF_CHANNELS_APP, "") or "").strip()
        native_app_title = ""
        if self.room.config.get(CONF_ANDROID_ADB_MEDIA) and configured_app.casefold() in ("", "channels", "channels beta"):
            configured_app = "com.getchannels.dvr.app.beta" if configured_app.casefold() == "channels beta" else "com.getchannels.dvr.app"
        try:
            configured_package = normalize_android_package(configured_app)
        except ValueError:
            if (
                self.room.streamer_type == STREAMER_INTEGRATED
                and getattr(self.room, "remote_profile", "") == REMOTE_BRAVIA
                and not self.room.config.get(CONF_ANDROID_ADB_MEDIA)
            ):
                # Sony Bravia's native app source may be a friendly title
                # rather than an APK package. This never enters an ADB shell
                # command, and the selected media app must match it exactly.
                configured_package = ""
                native_app_title = configured_app.casefold()
            else:
                raise
        valid_foreground_ids = expected_channels_packages(configured_package)
        valid_app_names = {"channels", "channels beta"}
        if native_app_title:
            valid_app_names.add(native_app_title)
        # Trust explicit Android TV Remote foreground over potentially stale
        # media_player metadata. Otherwise an old media app_id=Channels
        # could bypass checking while the box actually shows its launcher.
        current_ids = (remote_activity,) if remote_activity else media_app_ids
        channels_foreground = (
            any(value in valid_foreground_ids for value in current_ids)
            or any(value.casefold() in valid_app_names for value in current_ids)
        )

        if remote_activity == "com.google.android.backdrop":
            latest = self.room.hass.states.get(remote)
            if latest and latest.attributes.get("current_activity") == remote_activity:
                self._stage("Waking Android TV from screensaver")
                await self.room.async_send_key("select")
            for _ in range(12):
                await asyncio.sleep(0.25)
                latest = self.room.hass.states.get(remote)
                observed = str(latest.attributes.get("current_activity", "") if latest else "")
                if observed and observed != remote_activity:
                    channels_foreground = observed in valid_foreground_ids or observed.casefold() in valid_app_names
                    break
            else:
                raise RuntimeError("Android screensaver did not exit after Select; no background live tune attempted.")

        if not channels_foreground:
            adb_entity = self.room.config.get(CONF_ANDROID_ADB_MEDIA)
            tivo_activity_launch = (
                self.room.streamer_type == STREAMER_ANDROID
                and bool(configured_package)
            )
            if not adb_entity and not tivo_activity_launch:
                # A successful Channels HTTP response does not prove that
                # Channels is on screen. External Android boxes such as
                # TiVo can launch an explicitly configured Channels package
                # using the normal remote's activity argument. For other
                # devices, require the independently configured ADB launcher.
                raise RuntimeError(
                    "Channels is not the foreground app. Configure a "
                    "verified Channels package ID for external Android "
                    "streamers such as TiVo, or configure an Android Debug "
                    "Bridge launcher; otherwise open Channels manually."
                )
            await self.room.async_launch_app("Channels")
            self._stage("Waiting for Channels to become foreground on Android TV")
            # The old working TiVo script waited up to ten seconds for
            # current_activity. The earlier ~4.25-second CHaRM check was
            # too short for a freshly CEC-woken box or HA state delivery.
            # Allow ~13 seconds, with bounded polling and no blind tune.
            await asyncio.sleep(1)
            last_remote_activity = ""
            last_media_app = []
            for attempt in range(ANDROID_LAUNCH_READS):
                updated_remote = self.room.hass.states.get(remote)
                last_remote_activity = str(
                    updated_remote.attributes.get("current_activity", "")
                    if updated_remote else ""
                )
                updated_media = self.room.hass.states.get(media)
                last_media_app = [
                    str(v) for v in (
                        updated_media.attributes.get("app_id"),
                        updated_media.attributes.get("app_name"),
                        updated_media.attributes.get("source"),
                    ) if updated_media and v is not None
                ] if updated_media else []
                # A nonempty remote current_activity is the authoritative
                # foreground identity. Don't treat a possibly stale media
                # app_id as success when remote still says TV launcher.
                if last_remote_activity:
                    observed = [last_remote_activity]
                else:
                    observed = last_media_app
                if any(
                    value in valid_foreground_ids
                    or value.casefold() in valid_app_names
                    for value in observed
                ):
                    break
                if attempt < ANDROID_LAUNCH_READS - 1:
                    await asyncio.sleep(ANDROID_LAUNCH_POLL_SECONDS)
            else:
                raise RuntimeError(
                    "Channels launch requested but foreground app could "
                    "not be verified after ~13 seconds; "
                    f"remote={remote!r} current_activity={last_remote_activity!r}, "
                    f"media={media!r} app_values={last_media_app!r}. "
                    "No background live tune attempted. If the TV visibly "
                    "shows Channels, the Android TV Remote activity "
                    "state may be stale; otherwise the launcher did not "
                    "open the app."
                )
        # Inform the caller that Channels had to be launched. A newly
        # foregrounded Android app is still initializing even if its API
        # is already reachable.
        return not channels_foreground

    async def android_tune(self, channel: str) -> str:
        """Bounded live tune; cold Android starts get patient, staged retries.

        Android Channels may show only the guide's left edge before it has
        loaded listings and is ready to honor play requests. An HTTP /status
        response does NOT confirm that its guide/client initialization has
        finished. A first tune may therefore be ignored, then succeed when
        repeated after initialization. Never infer success from the guide or
        API availability: verify the requested live channel in TWO status reads.

        Warm channel changes retain the original two short tune attempts.
        Cold/long-idle starts get up to 95s and six spaced attempts, without
        introducing a mandatory delay if the first one succeeds.
        """
        launched = await self.ensure_android_foreground()
        cold = bool(getattr(self, "cold_start", False) or launched)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + COLD_START_TIMEOUT_SECONDS if cold else None
        max_attempts = COLD_MAX_ATTEMPTS if cold else MAX_ATTEMPTS
        verify_reads = COLD_VERIFY_READS if cold else VERIFY_READS

        if cold:
            self._stage("Channels cold start: waiting for Android client API")

        # The API listener can be absent until Channels has started at least
        # once. The original warm path gives up after five probes; a genuinely
        # cold launch may legitimately need much longer.
        last_problem = "Channels client API unavailable"
        api_ready = False
        probes = 0
        while (loop.time() < deadline if cold else probes < 5):
            probes += 1
            try:
                status = await self._api("GET", "status")
                api_ready = True
                break
            except RuntimeError as err:
                last_problem = str(err)
                await asyncio.sleep(1)
        if not api_ready:
            raise RuntimeError(
                f"{last_problem}; Channels Android "
                f"{'cold-start' if cold else 'API'} readiness timed out"
            )

        last_problem = "Channels did not report the requested live channel"
        for attempt in range(max_attempts):
            if deadline is not None and loop.time() >= deadline:
                break
            try:
                if cold:
                    self._stage(
                        "Channels initializing; live tune "
                        f"{channel} (cold-start attempt "
                        f"{attempt + 1}/{max_attempts})"
                    )
                # If the first tune eventually succeeded while the app was
                # preparing its guide, do not interrupt it with another Stop.
                if android_is_live(status, channel):
                    confirm = await self._api("GET", "status")
                    if android_is_live(confirm, channel):
                        return "verified_channel"

                if attempt > 0:
                    await self._api("POST", "stop")
                    await asyncio.sleep(0.7)
                await self._api("POST", f"play/channel/{quote(channel, safe='')}")
                stable = 0
                resumed = False
                for _ in range(verify_reads):
                    if deadline is not None and loop.time() >= deadline:
                        break
                    await asyncio.sleep(POLL_SECONDS)
                    state = await self._api("GET", "status")
                    status = state
                    item = state.get("channel")
                    actual = str(item.get("number", "")) if isinstance(item, dict) else ""
                    if actual == channel and state.get("status") == "paused" and not resumed:
                        await self._api("POST", "resume")
                        resumed = True
                    stable = stable + 1 if android_is_live(state, channel) else 0
                    if stable >= 2:
                        return "verified_channel"
                    last_problem = (
                        f"status={state.get('status', 'unknown')}; "
                        f"channel={actual or '?'}"
                    )
            except (RuntimeError, ValueError) as err:
                last_problem = str(err)
                _LOGGER.debug(
                    "Android Channels tune attempt %d failed for room %s: %s",
                    attempt + 1, self.room.room_id, err,
                )
            # Do not rapidly hammer Stop/Play while Channels is still
            # preparing; its first command may only take effect after EPG load.
            if cold and attempt + 1 < max_attempts and loop.time() < deadline:
                await asyncio.sleep(1)

        raise RuntimeError(
            f"Cannot verify live channel {channel} on Android TV "
            f"({'cold-start window' if cold else 'warm-tune attempts'} "
            f"exhausted); {last_problem}"
        )

    def _stage(self, detail: str) -> None:
        """Report progress in the CHaRM dashboard without assuming a GUI."""
        if hasattr(self.room, "tune_detail") and hasattr(self.room, "notify"):
            self.room.tune_detail = detail
            self.room.notify()

    async def apple_tune(self, channel: str) -> str:
        """Deep-link once; if paused, issue bounded non-toggle Play commands.

        Apple TV/HA can report delayed or stale play state while an HDMI/AVR
        chain powers up. A successful status here verifies only Channels app
        playback, never exact channel identity or the screen output.
        """
        media = self.room.config[CONF_STREAMER_MEDIA]
        remote = self.room.config[CONF_STREAMER_REMOTE]
        state = self.room.hass.states.get(media)
        scheme = self.room.config.get(CONF_CHANNELS_SCHEME, "channels")
        warm_channels = bool(
            state and state.state == "playing"
            and apple_channels_active(state.attributes)
        )
        if warm_channels:
            # Changing channels while already watching LIVE must not first
            # stop playback, reselect the app or reissue TV/AVR CEC wake
            # commands. A new Channels deep link can change the live stream
            # directly. In particular, the old stop-before-play sequence
            # could leave Apple TV paused with no HDMI handshake involved.
            ready_for_link = True
        else:
            await self.room.call_optional("remote", "turn_on", remote)
            await self.room.call_optional("media_player", "turn_on", media)
            source_list = state.attributes.get("source_list", []) if state else []
            wanted_source = (
                "Channels Beta" if scheme == "channels-beta" else "Channels"
            )
            if isinstance(source_list, list) and wanted_source in source_list:
                await self.room.call_optional(
                    "media_player", "select_source", media, source=wanted_source
                )
            # Cold start or switching back from a different app: preserve
            # the existing bounded stop/deep-link recovery behavior.
            await self.room.call_optional("media_player", "media_stop", media)
            ready_for_link = False
            for _ in range(4):
                await asyncio.sleep(1)
                previous = self.room.hass.states.get(media)
                if previous and previous.state in (
                    "idle", "paused", "standby", "on", "off"
                ):
                    ready_for_link = True
                    break

        await self.room.call_required(
            "media_player", "play_media", media,
            media_content_type="url",
            media_content_id=f"{scheme}://play/channel/{channel}",
        )

        # Keep watching AFTER Channels initially plays. Some HDMI/CEC AVR
        # handshakes interrupt playback several seconds later. Never let a
        # transient playing state declare success before the per-room guard
        # window expires.
        monitor = float(
            self.room.config.get(CONF_APPLE_POST_TUNE_GUARD_SECONDS, 0)
        )
        monitor = max(0.0, min(30.0, monitor))
        guard = ApplePlaybackGuard(monitor_seconds=monitor)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + APPLE_VERIFY_BASE_SECONDS + monitor + 16

        while loop.time() < deadline:
            await asyncio.sleep(POLL_SECONDS)
            state = self.room.hass.states.get(media)
            is_channels = bool(
                state is not None and apple_channels_active(state.attributes)
            )
            observed = state.state if state else "unknown"
            decision = guard.observe(
                observed, now=loop.time(), channels_active=is_channels
            )
            if decision == "success" and ready_for_link:
                return "playback_confirmed_channel_unverified"
            if decision != "resume":
                continue

            # One explicit Play at a time, ONLY after two separate paused
            # observations. The HA integration maps media_play to play(), but
            # some Apple TV setups behave as if a hardware Play is a toggle.
            # Therefore we never call it while HA reports playing.
            await self.room.call_optional("media_player", "media_play", media)
            _LOGGER.debug(
                "CHaRM Apple TV room %s: paused during tune; guarded Play %s",
                self.room.room_id, guard.resume_count,
            )

        raise RuntimeError(
            f"Apple TV did not remain in Channels playback for channel "
            f"{channel}. Recovery Play attempts: {guard.resume_count}. "
            "The HDMI/CEC transition may have interrupted playback, or "
            "Apple TV playback state may be stale. Exact channel and on-screen "
            "video cannot be proven through standard Home Assistant state."
        )

    async def tune(self, number: str) -> str:
        channel = normalize_channel(number)
        if self.room.streamer_type == STREAMER_APPLE:
            return await self.apple_tune(channel)
        if self.room.streamer_type in (STREAMER_ANDROID, STREAMER_INTEGRATED):
            return await self.android_tune(channel)
        raise ValueError(f"Unsupported streamer {self.room.streamer_type}")

    async def navigate(self, section: str) -> None:
        """Open a Channels *app* section, not the streamer's system Home.

        Named sections come from Channels' documented client navigation API.
        Only fixed, explicitly supported destinations are accepted, so this
        cannot become a generic arbitrary HTTP endpoint.
        """
        if section not in ("Library", "Guide", "Live TV"):
            raise ValueError(f"Unsupported Channels section {section!r}")
        if self.room.streamer_type == STREAMER_APPLE:
            await self.room.call_required(
                "media_player", "play_media",
                self.room.config[CONF_STREAMER_MEDIA],
                media_content_type="url",
                media_content_id=(
                    f"{self.room.config.get(CONF_CHANNELS_SCHEME, 'channels')}"
                    f"://navigate/{quote(section, safe='')}"
                ),
            )
        else:
            # Ensure Channels is really in the foreground before navigating.
            # On TiVo this uses the configured ADB launcher when necessary.
            await self.ensure_android_foreground()
            await self._api("POST", f"navigate/{quote(section, safe='')}")

    async def guide(self) -> None:
        await self.navigate("Guide")

    async def channels_home(self) -> None:
        """TiVo Channels Button Detector's main/library destination."""
        await self.navigate("Library")
