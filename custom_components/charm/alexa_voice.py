"""Room-aware Alexa scene dispatcher (opt-in migration of proven YAML router).

Scenes are global; Alexa scenes do not include source Echo IDs. Correlate with
Alexa Devices' event.*_voice_event state timestamps just as the existing
whole_house_tv router does. Never call the legacy router from this module.

Legacy 2026-11-21 rules retained: 5s early-event lookback, 8s deadline,
1s candidate/confirmation settling, queued requests, replay rejection,
competing-Echo rejection and single dispatch per scene.
"""
from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime
import logging
import time
from typing import Any

from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .alexa_catalog import SLEEP_MINUTES
from .const import CONF_ALEXA_ECHO_EVENTS, CONF_ALEXA_LIVE_ENABLED, DOMAIN

_LOGGER = logging.getLogger(__name__)
DEADLINE = 8.0
LOOKBACK = 5.0
SETTLE = 1.0
MAX_QUEUED = 10
EVENT = "charm_alexa_route_result"
STORE_KEY = "charm_alexa_consumed_events"


def parse_event_epoch(value: str) -> float | None:
    """Alexa Devices voice event state is a timestamp, not a routine ID."""
    if not isinstance(value, str):
        return None
    try:
        parsed: datetime | None = dt_util.parse_datetime(value)
        if parsed is None or parsed.tzinfo is None:
            return None
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


class AlexaVoiceRouter:
    """One household-wide serial router, with a per-room live-control gate."""

    def __init__(self, hass: Any) -> None:
        self.hass = hass
        self._lock = asyncio.Lock()
        self._pending = 0
        self._consumed: deque[str] = deque(maxlen=128)
        self._store = Store(hass, 1, STORE_KEY)

    async def async_load(self) -> None:
        saved = await self._store.async_load() or {}
        self._consumed.extend(
            item for item in saved.get("consumed", [])[-128:]
            if isinstance(item, str)
        )

    def _candidates(self, requested: float, current: float) -> dict[str, str]:
        """Observe ALL Alexa Devices Echoes, not only mapped/live rooms.

        An unrelated fresh Echo must cause an ambiguity, never be ignored
        while a different Echo happens to be assigned to this TV.
        """
        registry = er.async_get(self.hass)
        consumed = set(self._consumed)
        found: dict[str, str] = {}
        for entity in registry.entities.values():
            name = entity.entity_id
            if (entity.platform != "alexa_devices"
                    or not name.startswith("event.")
                    or not name.endswith("_voice_event")):
                continue
            state = self.hass.states.get(name)
            if state is None:
                continue
            stamp = parse_event_epoch(state.state)
            if stamp is None or not (requested - LOOKBACK <= stamp <=
                                      min(current + 1, requested + DEADLINE)):
                continue
            signature = f"{name}|{state.state}"
            if signature not in consumed:
                found[name] = signature
        return found

    def _diagnose_no_echo(self, requested: float) -> dict[str, Any]:
        """Describe *why* Alexa attribution missed without logging speech.

        The older YAML logged source-Echo timestamps on timeouts. Preserve
        that useful signal here. A voice event may exist but fall outside
        the five-second lookback, be unavailable/unknown, or have arrived
        too late. Also detect integration registry mismatches explicitly.
        """
        registry = er.async_get(self.hass)
        registered = {
            entry.entity_id: entry.platform
            for entry in registry.entities.values()
            if entry.entity_id.startswith("event.")
            and entry.entity_id.endswith("_voice_event")
        }
        mapped = set()
        for room in self.hass.data[DOMAIN]["rooms"].values():
            mapped.update(room.config.get(CONF_ALEXA_ECHO_EVENTS, []) or [])
        names = set(name for name, platform in registered.items()
                    if platform == "alexa_devices") | mapped
        observations = []
        for name in sorted(names):
            state = self.hass.states.get(name)
            value = state.state if state is not None else None
            epoch = parse_event_epoch(value) if value else None
            delta = round(epoch - requested, 1) if epoch is not None else None
            platform = registered.get(name)
            sig = f"{name}|{value}"
            if platform is None:
                reason = "missing_registry_entry"
            elif platform != "alexa_devices":
                reason = "wrong_registry_platform"
            elif epoch is None:
                reason = "missing_or_invalid_timestamp"
            elif sig in self._consumed:
                reason = "already_consumed"
            elif delta < -LOOKBACK:
                reason = "before_lookback_window"
            elif delta > DEADLINE:
                reason = "after_deadline"
            else:
                reason = "in_window_at_timeout"
            observations.append({
                "entity": name,
                "platform": platform,
                "state": value,
                "relative_to_scene_seconds": delta,
                "reason": reason,
            })
        # Always show assigned source Echoes, then a few other recent Echoes.
        # Never expose voice_command/voice_reply/person or Alexa credentials.
        observations.sort(key=lambda item: (
            item["entity"] not in mapped,
            -(item["relative_to_scene_seconds"] or -1e10),
        ))
        return {
            "lookback_seconds": LOOKBACK,
            "deadline_seconds": DEADLINE,
            "registered_voice_entities": sum(
                platform == "alexa_devices"
                for platform in registered.values()
            ),
            "mapped_echoes": sorted(mapped),
            "observed_echo_states": observations[:8],
        }

    def _room_for_echo(self, entity_id: str) -> tuple[str, Any] | None:
        rooms = self.hass.data[DOMAIN]["rooms"]
        matches = [
            (room_id, room) for room_id, room in rooms.items()
            if entity_id in room.config.get(CONF_ALEXA_ECHO_EVENTS, [])
        ]
        return matches[0] if len(matches) == 1 else None

    def _result(self, status: str, intent: Any, **details: Any) -> None:
        data = {
            "status": status, "intent": intent.name, "key": intent.key,
            **details,
        }
        self.hass.bus.async_fire(EVENT, data)
        if status == "routed":
            _LOGGER.info("CHaRM voice %s: %s", status, data)
        else:
            _LOGGER.warning("CHaRM voice %s: %s", status, data)

    async def async_route(self, intent: Any, requested: float) -> None:
        """Run asynchronously after a scene returns to Alexa.

        A late or concurrent voice request fails closed. The legacy router
        and legacy Alexa scenes/scripts are never invoked.
        """
        household = self.hass.data[DOMAIN].get("household") or {}
        if household.get("alexa_routing_mode") == "direct":
            if not household.get("alexa_scenes"):
                self._result("observe_only", intent)
                return
            rooms = self.hass.data[DOMAIN]["rooms"]
            target = household.get("alexa_direct_room", "auto")
            matches = [(rid, room) for rid, room in rooms.items()
                       if target == "auto" or getattr(room, "entry_id", None) == target]
            if len(matches) != 1:
                self._result("direct_target_missing_or_ambiguous", intent)
                return
            room_id, room = matches[0]
            if time.time() - requested >= DEADLINE:
                self._result("stale_queue", intent)
                return
            if (intent.kind == "favorite" and room_id not in dict(intent.room_channels)
                    and not getattr(intent, "household_channel", None)):
                self._result("favorite_not_in_room", intent, room=room_id)
                return
            try:
                await self._dispatch(room, room_id, intent)
            except Exception as exc:
                self._result("command_failed", intent, room=room_id, error=str(exc))
            else:
                self._result("routed", intent, room=room_id, routing="direct")
            return
        if self._pending >= MAX_QUEUED:
            self._result("queue_full", intent)
            return
        self._pending += 1
        try:
            async with self._lock:
                if time.time() - requested >= DEADLINE:
                    self._result("stale_queue", intent)
                    return
                matched: dict[str, str] = {}
                while time.time() - requested < DEADLINE - SETTLE:
                    await asyncio.sleep(SETTLE)
                    matched = self._candidates(requested, time.time())
                    if not matched:
                        continue
                    # One settling observation, as in the existing package.
                    await asyncio.sleep(SETTLE)
                    matched = self._candidates(requested, time.time())
                    if len(matched) != 1:
                        self._result("ambiguous_echo", intent,
                                     candidates=sorted(matched))
                        return
                    break

                if len(matched) != 1:
                    self._result(
                        "no_echo", intent,
                        diagnostics=self._diagnose_no_echo(requested),
                    )
                    return
                echo, signature = next(iter(matched.items()))
                selected = self._room_for_echo(echo)
                if selected is None:
                    self._result("unmapped_echo", intent, echo=echo)
                    return
                room_id, room = selected
                if not room.config.get(CONF_ALEXA_LIVE_ENABLED, False):
                    self._result("room_observe_only", intent, echo=echo,
                                 room=room_id)
                    return

                # A favorite can have different live channel numbers in each
                # room. Never guess a default for a missing room favorite.
                if (intent.kind == "favorite" and room_id not in dict(intent.room_channels)
                        and not getattr(intent, "household_channel", None)):
                    self._result("favorite_not_in_room", intent, room=room_id)
                    return

                # Consume before sending the command, so a second invocation
                # cannot route the same Echo event even if the TV is slow.
                self._consumed.append(signature)
                await self._store.async_save({"consumed": list(self._consumed)})
                self._result("dispatching", intent, room=room_id, echo=echo)
                # Match the proven YAML script.turn_on handoff: release the
                # *voice* serialization lock immediately. A Channels tune or
                # cold AVR/HDMI sequence may take many seconds. Waiting for
                # device completion here would make the next Alexa command
                # expire before its Echo could be attributed.
                self.hass.async_create_task(
                    self._execute(room, room_id, intent, echo),
                    f"CHaRM voice device action: {intent.key} → {room_id}",
                )
        finally:
            self._pending -= 1

    async def _execute(
        self, room: Any, room_id: str, intent: Any, echo: str
    ) -> None:
        """Run the single room command outside the Echo-correlation queue."""
        # Recheck opt-in: an in-flight command must not wake a room that the
        # user disabled after attribution but before this background task ran.
        if not room.config.get(CONF_ALEXA_LIVE_ENABLED, False):
            self._result("room_observe_only", intent, room=room_id, echo=echo)
            return
        try:
            await self._dispatch(room, room_id, intent)
        except Exception as exc:
            self._result("command_failed", intent, room=room_id, echo=echo,
                         error=str(exc))
        else:
            self._result("routed", intent, room=room_id, echo=echo)

    @staticmethod
    async def _dispatch(room: Any, room_id: str, intent: Any) -> None:
        """One CHaRM action; room.py owns platform-specific HDMI/Channels timing."""
        action = intent.action
        if intent.kind == "favorite":
            await room.async_tune(dict(intent.room_channels).get(room_id) or getattr(intent, "household_channel", None))
        elif action in SLEEP_MINUTES:
            room.start_sleep_timer(SLEEP_MINUTES[action])
        elif action == "tv_on":
            await room.async_watch()  # Historical TV On resumes last live channel.
        elif action == "tv_off":
            await room.async_power_off()
        elif action in ("volume_up", "volume_down", "mute"):
            await room.async_volume(action)
        elif action == "guide":
            await room.async_guide()
        elif action in ("app_netflix", "app_prime_video", "app_apple_tv", "app_disney", "app_channels"):
            await room.async_launch_app({"app_netflix": "Netflix", "app_prime_video": "Prime Video",
                "app_apple_tv": "Apple TV", "app_disney": "Disney+", "app_channels": "Channels"}[action])
        elif action in (
            "play", "pause", "channel_up", "channel_down", "skip_forward",
            "skip_backward", "home", "back", "up", "down", "left", "right",
            "select",
        ):
            # Never use play_pause for the explicit Play/Pause voice intents.
            await room.async_send_key(action)
        else:
            raise ValueError(f"Unrecognized CHaRM voice action: {action}")
