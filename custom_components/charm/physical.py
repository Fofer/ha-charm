"""Opt-in physical remotes. Only admins bind a bridge/remote pair to a room entry."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .channels import ChannelsClient
from .const import CONF_STREAMER_REMOTE, DOMAIN, STREAMER_APPLE

_LOGGER = logging.getLogger(__name__)
DEFAULT_SCAN_HOLD_MS = 750
SCAN_DIRECTIONS = {"fast_forward": "right", "rewind": "left"}
MAX_SCAN_SECONDS = 10
DEFAULT_DIGIT_TIMEOUT = 2.0
MIN_DIGIT_TIMEOUT = 0.5
MAX_DIGIT_TIMEOUT = 10.0
TOPIC = "charm/bridge/+/remote/+/event"
IDENTITY = re.compile(r"[a-zA-Z0-9_-]{1,48}/[a-f0-9]{12}")
BUTTON = re.compile(r"[a-z0-9_]{1,48}")
NAV = {
    "up",
    "down",
    "left",
    "right",
    "select",
    "select_hold",
    "back",
    "home",
    "play",
    "pause",
    "play_pause",
    "channel_up",
    "channel_down",
}
AUDIO = {"volume_up", "volume_down", "mute"}
REPEATABLE = {"up", "down", "left", "right", "volume_up", "volume_down"}
TRANSPORT = {
    "rewind": ("seek_backward", "skip_backward"),
    "fast_forward": ("seek_forward", "skip_forward"),
    "previous": ("chapter_backward", "skip_backward"),
    "next": ("chapter_forward", "skip_forward"),
}
POWER = {"power_toggle", "power_off", "power_on"}
ACTIONS = (
    POWER
    | NAV
    | AUDIO
    | set(TRANSPORT)
    | {"guide", "channels_home", "watch", "decimal", "clear", "ignore"}
)


# The current Linux bridge registers S6V remotes only. Keep MQTT identifiers
# stable so old bindings can inherit new defaults without a storage migration.
S6V_BUTTONS = {
    "select_hold": ("OK (hold)", "select_hold"),
    "power": ("Power", "power_toggle"),
    "tivo": ("TiVo", "home"),
    "live_tv": ("Live TV", "watch"),
    "guide": ("Guide", "guide"),
    "key_375": ("Exit", "back"),
    "key_111": ("Clear", "clear"),
    "last": ("Enter / Last", "enter_digits"),
    "scan_000c00ce": ("Skip", "next"),
    "scan_000c01c8": ("Netflix", "ignore"),
    "thumbs_up": ("Thumbs Up", "ignore"),
    "thumbs_down": ("Thumbs Down", "ignore"),
    "properties": ("Info", "ignore"),
    "video_next": ("Video Next", "ignore"),
    "slow": ("Slow", "ignore"),
    **{k: (k.title(), "ignore") for k in ("yellow", "blue", "red", "green")},
    **{k: (k.replace("_", " ").title(), k) for k in sorted((NAV | AUDIO | set(TRANSPORT)) - {"select_hold"})},
    **{str(i): (str(i), str(i)) for i in range(10)},
}


def parse_event(msg):
    """Accept only fresh bridge button events with matching topic and payload."""
    if (
        msg.retain
        or not isinstance(msg.payload, (str, bytes))
        or len(msg.payload) > 1024
    ):
        return None
    parts = msg.topic.split("/")
    if (
        len(parts) != 6
        or parts[:2] != ["charm", "bridge"]
        or parts[3::2] != ["remote", "event"]
    ):
        return None
    uid = parts[2] + "/" + parts[4]
    if not IDENTITY.fullmatch(uid):
        return None
    try:
        data = json.loads(msg.payload)
    except (ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or (data.get("bridge_id"), data.get("remote_id")) != (
        parts[2],
        parts[4],
    ):
        return None
    key = data.get("button")
    if not isinstance(key, str) or not BUTTON.fullmatch(key):
        return None
    if data.get("action") not in ("press", "repeat", "release"):
        return None
    return uid, key, data["action"]


async def route(room, key):
    if key in POWER:
        # An ambiguous room state must never wake the TV unexpectedly.
        if key == "power_on" or (key == "power_toggle" and room.is_on is False):
            await room.async_power_on()
        else:
            await room.async_power_off()
    elif key in NAV:
        await room.async_send_key(key)
    elif key in TRANSPORT:
        channels, native = TRANSPORT[key]
        await room.async_send_key(channels if room.active_channels_ip() else native)
    elif key in AUDIO:
        await room.async_volume(key)
    elif key == "guide":
        await room.async_guide()
    elif key == "channels_home":
        await room.async_channels_home()
    elif key == "watch":
        await room.async_watch()
    elif key.startswith("favorite:"):
        dest = key.removeprefix("favorite:")
        if any(f["number"] == dest for f in room.favorites):
            await room.async_tune(dest)


def resolve_number(room, digits):
    major = digits.removesuffix(".")
    if major.isdecimal() and len(major) <= 2 and 2 <= int(major) <= 69:
        if digits.endswith(".") or major not in room.exact_keypad_numbers():
            return major + ".1"
    return major


def companion_key(hass, entity_id, direction):
    """Borrow the loaded Apple TV integration's Companion connection, if compatible."""
    from homeassistant.helpers import entity_registry as er

    entity = er.async_get(hass).async_get(entity_id)
    if not entity or entity.platform != "apple_tv" or not entity.config_entry_id:
        return None
    entry = hass.config_entries.async_get_entry(entity.config_entry_id)
    if not entry or entry.domain != "apple_tv":
        return None
    try:
        # pyatv belongs to the loaded integration. Its public hold action releases
        # after one second. Isolate the optional implementation-specific API here.
        atv = entry.runtime_data.atv
        if atv is None:
            return None
        from pyatv.const import Protocol
        from pyatv.protocols.companion.api import HidCommand

        companion = atv.remote_control.get(Protocol.Companion)
        send = companion.api.hid_command
        if callable(send):
            return send, HidCommand.Right if direction == "right" else HidCommand.Left
    except Exception as err:
        _LOGGER.debug("No continuous Apple TV control for %s: %s", entity_id, err)
    return None


class Remotes:
    def __init__(self, hass):
        self.hass = hass
        self.store = Store(hass, 1, "charm_physical_remotes")
        self.bindings = {}
        self.inputs = {}
        self.held = {}
        self.feedback_locks = {}
        self.scanning = set()
        self.pending = {}
        self.power_busy = set()
        self.power_time = {}
        self.learn = None
        self.unsub = None
        self.lock = asyncio.Lock()
        self.sub_lock = asyncio.Lock()
        self.closed = False
        self.retry = None

    def rooms(self):
        return {r.entry_id: r for r in self.hass.data[DOMAIN]["rooms"].values()}

    async def subscribe(self):
        async with self.sub_lock:
            if self.unsub or self.closed:
                return
            if "mqtt" not in self.hass.config.components:
                raise HomeAssistantError("Set up MQTT in Home Assistant first.")
            from homeassistant.components import mqtt

            self.unsub = await mqtt.async_subscribe(
                self.hass, TOPIC, self.receive, qos=0
            )
            if self.closed:
                self.unsubscribe_idle()

    def unsubscribe_idle(self):
        if self.unsub and (self.closed or (not self.bindings and not self.learn)):
            self.unsub()
            self.unsub = None

    async def start(self, _event=None):
        self.retry = None
        if self.bindings and not self.closed:
            try:
                await self.subscribe()
            except Exception as err:
                _LOGGER.warning(
                    "Physical remotes waiting for MQTT (%s). Retrying in 60 seconds",
                    err,
                )
                self.retry = self.hass.loop.call_later(
                    60, lambda: self.hass.async_create_task(self.start())
                )

    def clear(self, uid):
        if item := self.inputs.pop(uid, None):
            item[1].cancel()
        self.held.pop(uid, None)

    def unload(self, room):
        for uid, binding in self.bindings.items():
            if binding["room"] == room.entry_id:
                self.clear(uid)

    @callback
    def stop(self, _event):
        self.closed = True
        if self.retry:
            self.retry.cancel()
        if self.learn:
            self.learn[1].cancel()
        for uid in set(self.inputs) | set(self.held):
            self.clear(uid)
        self.unsubscribe_idle()

    async def listen(self, uid):
        if self.learn:
            raise ValueError("Another remote scan is active. Try again in 20 seconds.")
        waiter = self.hass.loop.create_future()
        self.learn = (uid, waiter)
        if uid:
            self.clear(uid)
        try:
            await self.subscribe()
            try:
                return await asyncio.wait_for(waiter, 20)
            except TimeoutError as err:
                raise ValueError(
                    "No matching press. Check the bridge topic and try again."
                ) from err
        finally:
            self.learn = None
            self.unsubscribe_idle()

    def enqueue(self, uid, room, binding, key, number=None, repeat_token=None):
        if self.pending.get(uid, 0) >= 8:
            return
        if key in POWER:
            now = self.hass.loop.time()
            if room.entry_id in self.power_busy or now - self.power_time.get(room.entry_id, -10) < 1.5:
                return
            self.power_time[room.entry_id] = now
            self.power_busy.add(room.entry_id)
        self.pending[uid] = self.pending.get(uid, 0) + 1

        async def send():
            try:
                if (
                    self.closed
                    or self.bindings.get(uid) is not binding
                    or self.rooms().get(room.entry_id) is not room
                ):
                    return
                if repeat_token is not None:
                    if self.held.get(uid) is repeat_token:
                        await room.async_volume(key, repeat=True)
                    return
                if number:
                    await room.async_tune(resolve_number(room, number))
                else:
                    await route(room, key)
            except Exception as err:
                _LOGGER.warning(
                    "Physical remote command failed in %s: %s", room.name, err
                )
            finally:
                if key in POWER:
                    self.power_busy.discard(room.entry_id)
                self.pending[uid] -= 1
                if not self.pending[uid]:
                    del self.pending[uid]

        self.hass.async_create_task(send(), "CHaRM physical remote")

    def arm_scan(self, uid, room, binding, button, now):
        """A release before the timer fires is a tap. Repeats never start tasks."""
        delay = binding.get("scan_hold_ms", DEFAULT_SCAN_HOLD_MS) / 1000
        token = (button, now, room)
        self.held[uid] = token

        def start():
            if self.held.get(uid) is token:
                self.hass.async_create_task(scan(), "CHaRM Apple TV scan")

        async def scan():
            # Keep a single native hold in flight. A lost release must be bounded.
            if self.held.get(uid) is not token:
                return
            # Only a pending press (room in slot 3) can still produce a tap.
            active = (button, now, None)
            self.held[uid] = active
            deadline = now + delay + MAX_SCAN_SECONDS
            remote = room.config[CONF_STREAMER_REMOTE]

            def watching():
                return (self.held.get(uid) is active and not self.closed
                        and self.bindings.get(uid) is binding
                        and self.rooms().get(room.entry_id) is room
                        and room.streamer_type == STREAMER_APPLE
                        and self.hass.loop.time() < deadline
                        and room.active_channels_ip())

            if remote in self.scanning:
                self.held.pop(uid)
                return
            self.scanning.add(remote)
            try:
                if not watching():
                    return
                direction = SCAN_DIRECTIONS[button]
                key = companion_key(self.hass, remote, direction)
                if key:
                    send, code = key
                    _LOGGER.debug("Continuous %s scan on %s", direction, remote)
                    try:
                        await asyncio.wait_for(send(True, code), timeout=2)
                        while watching():
                            await asyncio.sleep(0.05)
                    finally:
                        # A failed acknowledgement can still mean the key is down.
                        # Use the original connection even after a room change.
                        try:
                            await asyncio.wait_for(send(False, code), timeout=1)
                        except Exception:
                            await asyncio.wait_for(send(False, code), timeout=1)
                    return

                _LOGGER.debug("Using one-second holds on %s", remote)
                while watching():
                    started = self.hass.loop.time()
                    await room.call_required(
                        "remote", "send_command", remote, command=direction, hold_secs=1,
                    )
                    await asyncio.sleep(max(0, started + 1 - self.hass.loop.time()))
            except Exception as err:
                _LOGGER.warning("Apple TV scan failed in %s: %s", room.name, err)
            finally:
                self.scanning.discard(remote)
                if self.held.get(uid) is active:
                    self.held.pop(uid)

        self.hass.loop.call_later(delay, start)

    def show_digits(self, uid, room, binding, digits, timer, delay):
        # tvOS does not display CHaRM's MQTT digits natively. Do not open
        # Channels, delay tuning, or send notifications to other platforms.
        if room.streamer_type != STREAMER_APPLE or not room.active_channels_ip():
            return
        lock = self.feedback_locks.setdefault(room.entry_id, asyncio.Lock())

        async def notify():
            async with lock:
                if (
                    self.closed
                    or self.bindings.get(uid) is not binding
                    or self.rooms().get(room.entry_id) is not room
                    or self.inputs.get(uid) != (digits, timer)
                    or room.streamer_type != STREAMER_APPLE
                ):
                    return
                ip = room.active_channels_ip()
                if ip:
                    await ChannelsClient(room).notify_digits(ip, digits, math.ceil(delay))

        self.hass.async_create_task(notify(), "CHaRM numeric feedback")

    def finish(self, uid, room, binding):
        if item := self.inputs.pop(uid, None):
            item[1].cancel()
            self.enqueue(uid, room, binding, "tune", item[0])

    @callback
    def receive(self, msg):
        event = parse_event(msg)
        if not event or self.closed:
            return
        uid, button, action = event
        if action == "release":
            if self.held.get(uid, (None,))[0] == button:
                _, start, original = self.held.pop(uid)
                if button in SCAN_DIRECTIONS and original is not None:
                    binding = self.bindings.get(uid)
                    if (binding and self.rooms().get(binding["room"]) is original
                            and original.active_channels_ip()):
                        self.enqueue(uid, original, binding, button)
                elif button == "select" and original is not None:
                    binding = self.bindings.get(uid)
                    elapsed = self.hass.loop.time() - start
                    if (binding and self.rooms().get(binding["room"]) is original
                            and 0 <= elapsed <= 10):
                        key = ("select" if elapsed < 0.5 else
                               binding["overrides"].get("select_hold", "select_hold"))
                        if key != "ignore":
                            self.enqueue(uid, original, binding, key)
            return
        binding = self.bindings.get(uid)
        if self.learn and (self.learn[0] == uid or (not self.learn[0] and not binding)):
            if action == "press" and not self.learn[1].done():
                self.learn[1].set_result({"uid": uid, "button": button})
            return
        if (
            button in ("select_hold", "record")
            or not binding
            or not (room := self.rooms().get(binding["room"]))
        ):
            return
        default = S6V_BUTTONS.get(button, (button, button))[1]
        key = binding["overrides"].get(button, default)
        now = self.hass.loop.time()
        volume_key = key in ("volume_up", "volume_down")
        context = room.volume_context() if volume_key else None
        if action == "repeat":
            prior, last, initial = self.held.get(uid, ("", 0, None))
            if prior != button or button in ("select", "power"):
                return
            if button in SCAN_DIRECTIONS and initial is room:
                return
            if initial != context:
                self.held.pop(uid, None)
                return
            if key not in REPEATABLE or prior != button or not 0.13 <= now - last <= 2:
                return
        if button == "select" and key == "select" and uid not in self.inputs:
            # Commit exactly one action on release. No timer can fire on a lost release.
            self.held[uid] = (button, now, room)
            return
        self.held[uid] = (button, now, context)
        if action == "repeat" and key in ("volume_up", "volume_down"):
            if not self.pending.get(uid):
                self.enqueue(uid, room, binding, key, repeat_token=self.held[uid])
            return
        if binding["numbers"] and (key.isdigit() or key == "decimal"):
            digits = self.inputs.get(uid, ("",))[0] + ("." if key == "decimal" else key)
            if not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{0,3})?", digits):
                self.clear(uid)
                return
            self.clear(uid)
            delay = binding.get("digit_timeout", DEFAULT_DIGIT_TIMEOUT)
            timer = self.hass.loop.call_later(delay, self.finish, uid, room, binding)
            self.inputs[uid] = digits, timer
            self.show_digits(uid, room, binding, digits, timer, delay)
            return
        if uid in self.inputs:
            if key in ("select", "enter_digits"):
                self.finish(uid, room, binding)
                return
            self.clear(uid)
            if key == "back":
                return
        if (action == "press" and key == button and button in SCAN_DIRECTIONS
                and room.streamer_type == STREAMER_APPLE and room.active_channels_ip()):
            self.arm_scan(uid, room, binding, button, now)
            return
        if key in ACTIONS - {"ignore", "decimal", "clear"} or key.startswith(
            "favorite:"
        ):
            self.enqueue(uid, room, binding, key)

    async def edit(self, msg):
        uid = msg["uid"]
        async with self.lock:
            updated = self.bindings.copy()
            if msg["op"] == "remove":
                updated.pop(uid, None)
            else:
                room = self.rooms().get(msg["room"])
                name = msg["name"].strip()
                if not room or not name or not IDENTITY.fullmatch(uid):
                    raise ValueError("Choose a loaded room, a remote and a name.")
                overrides = msg["overrides"]
                allowed = ACTIONS | {"favorite:" + f["number"] for f in room.favorites}
                if len(overrides) > 80 or any(
                    not isinstance(k, str)
                    or not BUTTON.fullmatch(k)
                    or k == "record"
                    or (k == "power" and v not in (*POWER, "ignore"))
                    or not isinstance(v, str)
                    or v not in allowed
                    for k, v in overrides.items()
                ):
                    raise ValueError(
                        "Choose valid button actions or remove unavailable favorites."
                    )
                delay = msg.get("digit_timeout", DEFAULT_DIGIT_TIMEOUT)
                if (isinstance(delay, bool) or not isinstance(delay, (int, float))
                        or not math.isfinite(delay)
                        or not MIN_DIGIT_TIMEOUT <= delay <= MAX_DIGIT_TIMEOUT):
                    raise ValueError("Digit timeout must be between 0.5 and 10 seconds.")
                threshold = msg.get("scan_hold_ms", updated.get(uid, {}).get(
                    "scan_hold_ms", DEFAULT_SCAN_HOLD_MS))
                if type(threshold) is not int or not 300 <= threshold <= 2000:
                    raise ValueError("Hold time must be 300 to 2000 milliseconds.")
                await self.subscribe()
                updated[uid] = dict(
                    room=room.entry_id,
                    name=name,
                    overrides=overrides,
                    numbers=msg["numbers"],
                    digit_timeout=float(delay),
                    scan_hold_ms=threshold,
                )
            await self.store.async_save(updated)
            self.bindings = updated
            self.clear(uid)
            self.unsubscribe_idle()

    def snapshot(self):
        return {
            "bindings": self.bindings,
            "s6v": {
                k: {"label": label, "action": action}
                for k, (label, action) in S6V_BUTTONS.items()
            },
            "mqtt": bool(self.unsub),
            "rooms": [
                {
                    "id": r.entry_id,
                    "name": r.name,
                    "type": r.streamer_type,
                    "favorites": [
                        {"name": f["name"], "number": f["number"]} for f in r.favorites
                    ],
                }
                for r in self.rooms().values()
            ],
        }


@websocket_api.websocket_command(
    {
        "type": "charm/physical_remotes",
        vol.Required("op"): vol.In(("list", "listen", "save", "remove")),
        vol.Optional("uid", default=""): vol.All(str, vol.Length(max=61)),
        vol.Optional("room", default=""): str,
        vol.Optional("name", default=""): vol.All(str, vol.Length(max=64)),
        vol.Optional("overrides", default={}): dict,
        vol.Optional("numbers", default=True): bool,
        vol.Optional("scan_hold_ms"): int,
        vol.Optional("digit_timeout", default=DEFAULT_DIGIT_TIMEOUT): vol.Any(int, float),
    }
)
@websocket_api.async_response
async def ws_remotes(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(
            msg["id"], "unauthorized", "Administrator access required."
        )
        return
    router = hass.data[DOMAIN]["physical"]
    try:
        if msg["op"] == "listen":
            result = await router.listen(msg["uid"])
        else:
            if msg["op"] != "list":
                await router.edit(msg)
            result = router.snapshot()
        connection.send_result(msg["id"], result)
    except (ValueError, HomeAssistantError, OSError, ImportError) as err:
        connection.send_error(msg["id"], "remote_error", str(err))


async def setup_remotes(hass):
    router = Remotes(hass)
    hass.data[DOMAIN]["physical"] = router
    websocket_api.async_register_command(hass, ws_remotes)
    try:
        router.bindings = await router.store.async_load() or {}
    except HomeAssistantError:
        _LOGGER.exception(
            "Cannot load physical remotes. Continuing without remote control"
        )
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, router.stop)
    if router.bindings:
        await router.start()
