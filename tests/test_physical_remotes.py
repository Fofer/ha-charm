"""Exercise the MQTT boundary and real CHaRM room translation with HA installed."""

import asyncio
import json
import tempfile
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

try:
    from homeassistant.core import HomeAssistant
except ModuleNotFoundError as exc:
    if exc.name != "homeassistant":
        raise
    raise unittest.SkipTest("Requires Home Assistant") from exc

from custom_components.charm.physical import Remotes, TOPIC, route
from custom_components.charm.room import CharmRoom

# Offline scene tests install temporary HA stubs in sys.modules.
HA_MODULES = {
    k: v
    for k, v in sys.modules.items()
    if k == "homeassistant" or k.startswith("homeassistant.")
}
UID = "test-bridge/112233445566"


def event(button, action="press", uid=UID, retain=False):
    bridge, remote = uid.split("/")
    return SimpleNamespace(
        topic=f"charm/bridge/{bridge}/remote/{remote}/event",
        retain=retain,
        payload=json.dumps(
            dict(button=button, action=action, bridge_id=bridge, remote_id=remote)
        ),
    )


class TestRemotes(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.dict(sys.modules, HA_MODULES))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hass = HomeAssistant(tmp.name)
        self.hass.config.components.add("mqtt")
        self.room = CharmRoom(
            self.hass,
            "basement",
            "a",
            dict(
                name="Basement",
                streamer_type="apple_tv",
                streamer_media="media_player.tv",
                streamer_remote="remote.tv",
                channels_ip="192.168.1.45",
            ),
        )
        self.room.call_required = AsyncMock()
        self.room.async_tune = AsyncMock()
        self.hass.data["charm"] = {"rooms": {"basement": self.room}}
        self.router = Remotes(self.hass)
        self.unsub = Mock()
        self.subscribe = self.enterContext(
            patch(
                "homeassistant.components.mqtt.async_subscribe",
                new=AsyncMock(return_value=self.unsub),
            )
        )
        self.binding = dict(
            op="save", room="a", uid=UID, name="S6V", numbers=True, overrides={}
        )

    async def asyncTearDown(self):
        self.router.stop(None)
        await self.hass.async_block_till_done()

    async def test_registration(self):
        self.subscribe.assert_not_called()
        scan = asyncio.create_task(self.router.listen(""))
        await asyncio.sleep(0)
        self.subscribe.assert_awaited_once_with(
            self.hass, TOPIC, self.router.receive, qos=0
        )
        self.router.receive(event("2", retain=True))
        self.router.receive(event("2", "release"))
        self.assertFalse(scan.done())
        self.router.receive(event("2"))
        self.assertEqual(await scan, dict(uid=UID, button="2"))
        self.assertFalse(self.router.inputs)
        await self.router.edit(self.binding)
        restored = Remotes(self.hass)
        self.assertEqual((await restored.store.async_load())[UID]["room"], "a")
        await self.router.edit(dict(op="remove", uid=UID))
        self.assertIsNone(self.router.unsub)

    async def test_translation(self):
        for platform, commands in [
            ("apple_tv", ["left", "menu", "home", "play", "pause", "skip_forward"]),
            (
                "android_tv",
                [
                    "DPAD_LEFT",
                    "BACK",
                    "HOME",
                    "MEDIA_PLAY",
                    "MEDIA_PAUSE",
                    "MEDIA_FAST_FORWARD",
                ],
            ),
        ]:
            self.room.config["streamer_type"] = platform
            for button, cmd in zip(
                ["left", "back", "home", "play", "pause", "fast_forward"],
                commands,
                strict=True,
            ):
                await route(self.room, button)
                self.room.call_required.assert_called_with(
                    "remote", "send_command", "remote.tv", command=cmd
                )

    async def test_channels(self):
        self.room.inferred_on = True
        self.hass.states.async_set(
            "media_player.tv", "playing", {"app_name": "Channels"}
        )
        self.room.async_channels_transport = AsyncMock()
        self.room.async_guide = AsyncMock()
        self.room.async_volume = AsyncMock()
        for key, cmd in [
            ("fast_forward", "seek_forward"),
            ("next", "chapter_forward"),
            ("previous", "chapter_backward"),
            ("rewind", "seek_backward"),
        ]:
            await route(self.room, key)
            self.room.async_channels_transport.assert_called_with(cmd)
        await route(self.room, "guide")
        await route(self.room, "volume_up")
        self.room.async_guide.assert_awaited_once()
        self.room.async_volume.assert_awaited_once_with("volume_up")

    async def test_filters_and_learning(self):
        await self.router.edit(dict(self.binding, overrides={"scan_12340001": "home"}))
        bad = event("up")
        bad.payload = "{}"
        for msg in (
            bad,
            event("up", retain=True),
            event("up", "release"),
            event("up", "repeat"),
            event("up", uid="other/112233445566"),
            event("power", retain=True),
            event("record"),
        ):
            self.router.receive(msg)
        scan = asyncio.create_task(self.router.listen(UID))
        await asyncio.sleep(0)
        self.router.receive(event("scan_12340001"))
        self.assertEqual((await scan)["button"], "scan_12340001")
        self.room.call_required.assert_not_called()
        self.router.receive(event("scan_12340001"))
        await asyncio.sleep(0)
        self.room.call_required.assert_awaited_once_with(
            "remote", "send_command", "remote.tv", command="home"
        )
        with self.assertRaises(ValueError):
            await self.router.edit(dict(self.binding, overrides={"power": "up"}))

    async def test_power_toggle(self):
        await self.router.edit(self.binding)
        self.room.async_power_on = AsyncMock()
        self.room.async_power_off = AsyncMock()
        for state in (False, True, None):
            self.room.inferred_on = state
            self.router.power_time.clear()
            for action in ("press", "repeat", "release", "press"):
                self.router.receive(event("power", action))
            await asyncio.sleep(0)
        self.room.async_power_on.assert_awaited_once()
        self.assertEqual(self.room.async_power_off.await_count, 2)

    async def test_power_disabled_and_off_only(self):
        self.room.inferred_on = False
        self.room.async_power_off = AsyncMock()
        for mode in ("ignore", "power_off"):
            await self.router.edit(dict(self.binding, overrides={"power": mode}))
            self.router.receive(event("power"))
            await asyncio.sleep(0)
        self.room.async_power_off.assert_awaited_once()
        self.room.call_required.assert_not_called()

    async def test_select_timing(self):
        await self.router.edit(self.binding)
        for platform, command in (("apple_tv", "select"), ("android_tv", "DPAD_CENTER")):
            self.room.config["streamer_type"] = platform
            for duration in (0.1, 0.5, 1.2):
                self.room.call_required.reset_mock()
                self.router.receive(event("select"))
                self.router.receive(event("select", "repeat"))
                await asyncio.sleep(0)
                self.room.call_required.assert_not_called()
                self.router.held[UID] = ("select", self.hass.loop.time()-duration, self.room)
                self.router.receive(event("select", "release"))
                self.router.receive(event("select", "release"))
                await asyncio.sleep(0)
                self.room.call_required.assert_awaited_once_with(
                    "remote", "send_command", "remote.tv", command=command,
                    **({"hold_secs": 1} if duration >= 0.5 else {}))

    async def test_select_override_and_unload(self):
        await self.router.edit(dict(self.binding, overrides={"select_hold": "home"}))
        self.router.receive(event("select"))
        self.router.held[UID] = ("select", self.hass.loop.time()-1, self.room)
        self.router.receive(event("select", "release"))
        self.router.receive(event("select"))
        self.router.unload(self.room)
        self.router.receive(event("select", "release"))
        await asyncio.sleep(0)
        self.room.call_required.assert_awaited_once_with(
            "remote", "send_command", "remote.tv", command="home")

    async def test_adb_hold(self):
        self.room.config.update(streamer_type="android_tv", adb_navigation=True,
                                android_adb_media="media_player.adb")
        self.room.validate_adb_launcher = Mock()
        await self.room.async_send_key("select_hold")
        self.room.call_required.assert_awaited_once_with(
            "androidtv", "adb_command", "media_player.adb", command="input keyevent --longpress 23")

    async def test_apple_major_channel(self):
        await self.router.edit(self.binding)
        self.router.receive(event("7"))
        await asyncio.sleep(2.1)
        self.room.async_tune.assert_awaited_once_with("7.1")
        self.hass.data["charm"]["dvr_catalog"] = SimpleNamespace(
            for_host=lambda host: {"channels": [{"number": "7"}, {"number": "7.1"}]}
        )
        self.assertIn("7", self.room.as_dict()["exact_keypad_numbers"])
        self.router.receive(event("7"))
        self.router.receive(event("select"))
        await asyncio.sleep(0)
        self.room.async_tune.assert_called_with("7")

    async def test_numeric_feedback_and_fractional_timeout(self):
        await self.router.edit(dict(self.binding, digit_timeout=2.5))
        self.assertEqual(self.router.bindings[UID]["digit_timeout"], 2.5)
        self.room.active_channels_ip = Mock(return_value="192.168.1.45")
        with patch("custom_components.charm.physical.ChannelsClient.notify_digits",
                   new_callable=AsyncMock) as notify:
            for digit, expected in (("2", "2"), ("0", "20"), ("5", "205")):
                before = self.hass.loop.time()
                self.router.receive(event(digit))
                timer = self.router.inputs[UID][1]
                self.assertAlmostEqual(timer.when() - before, 2.5, delta=0.05)
                await asyncio.sleep(0)
                notify.assert_awaited_with("192.168.1.45", expected, 3)
            self.room.async_tune.assert_not_awaited()
            self.router.receive(event("select"))
            await asyncio.sleep(0)
            self.room.async_tune.assert_awaited_once_with("205")
            self.room.config["streamer_type"] = "android_tv"
            notify.reset_mock()
            self.router.receive(event("7"))
            await asyncio.sleep(0)
            notify.assert_not_awaited()
            self.router.clear(UID)

    async def test_default_and_legacy_digit_timeout(self):
        await self.router.edit(self.binding)
        self.assertEqual(self.router.bindings[UID]["digit_timeout"], 2.0)
        self.router.bindings[UID].pop("digit_timeout")
        before = self.hass.loop.time()
        self.router.receive(event("2"))
        self.assertAlmostEqual(self.router.inputs[UID][1].when() - before, 2.0, delta=0.05)
        self.router.clear(UID)
        for invalid in (0, 11, float("nan"), float("inf"), True):
            with self.assertRaises(ValueError):
                await self.router.edit(dict(self.binding, digit_timeout=invalid))

    async def test_subchannel_override(self):
        await self.router.edit(dict(self.binding, overrides={"yellow": "decimal"}))
        for button in ("7", "yellow", "2", "last"):
            self.router.receive(event(button))
        await asyncio.sleep(0)
        self.room.async_tune.assert_awaited_once_with("7.2")

    async def test_digits(self):
        await self.router.edit(self.binding)
        other = "another/112233445566"
        await self.router.edit(dict(self.binding, uid=other))
        self.router.receive(event("9", uid=other))
        for k in ("2", "back", "6", "1", "0", "4", "select"):
            self.router.receive(event(k))
        await asyncio.sleep(0)
        self.room.async_tune.assert_awaited_once_with("6104")
        self.assertEqual(self.router.inputs[other][0], "9")
        self.router.unload(self.room)
        self.assertFalse(self.router.inputs)
        self.room.config["streamer_type"] = "android_tv"
        self.router.receive(event("2"))
        await asyncio.sleep(2.1)
        self.room.async_tune.assert_called_with("2.1")

    async def test_s6v_defaults_and_overrides(self):
        await self.router.edit(self.binding)
        self.room.async_watch = AsyncMock()
        self.room.async_send_key = AsyncMock()
        for key in ("tivo", "live_tv", "scan_000c00ce", "key_375"):
            self.router.receive(event(key))
            self.router.receive(event(key, "release"))
            await asyncio.sleep(0)
        self.room.async_watch.assert_awaited_once()
        self.assertEqual(
            [c.args[0] for c in self.room.async_send_key.await_args_list],
            ["home", "skip_forward", "back"],
        )
        buttons = self.router.snapshot()["s6v"]
        self.assertEqual(buttons["scan_000c01c8"]["label"], "Netflix")
        self.assertEqual(buttons["thumbs_down"]["action"], "ignore")
        self.assertEqual(buttons["thumbs_up"]["action"], "ignore")
        await self.router.edit(dict(self.binding, overrides={"tivo": "ignore", "live_tv": "home"}))
        self.router.receive(event("tivo"))
        self.router.receive(event("live_tv"))
        await asyncio.sleep(0)
        self.room.async_watch.assert_awaited_once()
        self.assertEqual(self.room.async_send_key.await_count, 4)
        self.room.async_send_key.assert_called_with("home")

    async def test_clear_and_enter(self):
        await self.router.edit(self.binding)
        for key in ("2", "key_111", "6", "1", "0", "4", "last", "last"):
            self.router.receive(event(key))
        await asyncio.sleep(0)
        self.room.async_tune.assert_awaited_once_with("6104")
        self.room.call_required.assert_not_called()
        self.assertFalse(self.router.inputs)

    def receiver(self, level=0.42, source="Apple TV", enabled=True):
        entity = "media_player.test_avr"
        self.room.config.update(audio_entity=entity, volume_batch=enabled)
        self.hass.states.async_set(entity, "on", {
            "source": source, "volume_level": level, "supported_features": 69004
        })
        return entity

    async def test_web_and_physical_taps_share_target(self):
        entity = self.receiver()
        await self.router.edit(self.binding)
        self.router.receive(event("volume_up"))
        await asyncio.gather(self.room.async_volume("volume_up"), route(self.room,"volume_up"))
        self.room.call_required.assert_awaited_once_with(
            "media_player", "volume_set", entity, volume_level=0.45
        )

    async def test_limit_and_reverse(self):
        entity = self.receiver(0.49)
        await asyncio.gather(*(self.room.async_volume("volume_up") for _ in range(3)))
        self.room.call_required.assert_awaited_once_with(
            "media_player", "volume_set", entity, volume_level=0.5
        )
        self.receiver(0.50)
        await asyncio.gather(self.room.async_volume("volume_up"),self.room.async_volume("volume_down"))
        self.room.call_required.assert_awaited_once()
        await self.room.async_volume("volume_down")
        self.room.call_required.assert_called_with(
            "media_player", "volume_set", entity, volume_level=0.49
        )

    async def test_source_change_and_unload_discard_taps(self):
        self.receiver()
        for cancel in [lambda: self.receiver(0.2, "Sonos"), self.room.cancel_volume_batch]:
            task = asyncio.create_task(self.room.async_volume("volume_up"))
            await asyncio.sleep(0.03)
            cancel()
            await task
        self.room.call_required.assert_not_called()

    async def test_unconfirmed_volume_is_bounded(self):
        self.receiver(0.30)
        for _ in range(7):
            await self.room.async_volume("volume_up")
        self.assertEqual([c.kwargs["volume_level"] for c in self.room.call_required.await_args_list],
                         [0.31, 0.32, 0.33, 0.34, 0.35])
        self.receiver(0.33)
        await self.room.async_volume("volume_up")
        self.assertEqual(self.room.call_required.await_args.kwargs["volume_level"], 0.36)

    async def test_late_feedback(self):
        self.receiver()
        await self.room.async_volume("volume_down")
        await asyncio.sleep(0.82)
        await self.room.async_volume("volume_up")
        self.room.call_required.assert_awaited_once()
        await self.room.async_volume("volume_down")
        self.room.call_required.assert_called_with("media_player", "volume_down", "media_player.test_avr")

    async def test_replay_taps_with_lag(self):
        self.receiver()
        await self.router.edit(self.binding)
        times = [0, .059, .299, .539, .779, .999, 1.249, 1.489, 1.799, 2.089]
        def delayed_echo(*args, volume_level):
            self.hass.loop.call_later(0.45, self.receiver, volume_level)
        self.room.call_required.side_effect = delayed_echo
        start = self.hass.loop.time()
        for t in times:
            await asyncio.sleep(max(0, start + t - self.hass.loop.time()))
            self.router.receive(event("volume_down"))
            self.router.receive(event("volume_down", "release"))
        await asyncio.sleep(0.65)
        targets = [c.kwargs["volume_level"] for c in self.room.call_required.await_args_list]
        self.assertEqual(targets, sorted(set(targets), reverse=True))
        self.assertEqual(targets[-1], 0.32)

    async def test_repeat_release_and_source_change(self):
        self.receiver()
        await self.router.edit(self.binding)
        self.router.receive(event("volume_down"))
        await asyncio.sleep(0.21)
        self.router.receive(event("volume_down", "repeat"))
        await asyncio.sleep(0.16)
        self.assertEqual(self.room.call_required.await_count, 2)
        self.receiver(0.2, "Sonos")
        self.router.receive(event("volume_down", "repeat"))
        self.router.receive(event("volume_down", "release"))
        self.router.receive(event("volume_down", "repeat"))
        await asyncio.sleep(0)
        self.assertEqual(self.room.call_required.await_count, 2)

    async def test_blocked_service_coalesces_and_expires(self):
        self.receiver()
        gate = asyncio.Event()
        async def slow(*args, **kwargs):
            await gate.wait()
        self.room.call_required.side_effect = slow
        first = asyncio.create_task(self.room.async_volume("volume_down"))
        await asyncio.sleep(.13)
        others = [asyncio.create_task(self.room.async_volume("volume_down")) for _ in range(4)]
        await asyncio.sleep(.4)
        gate.set()
        await asyncio.gather(first, *others)
        self.room.call_required.assert_awaited_once()

    async def test_native_volume_unchanged(self):
        entity = self.receiver(enabled=False)
        await self.room.async_volume("volume_up")
        self.room.call_required.assert_awaited_once_with("media_player", "volume_up", entity)
