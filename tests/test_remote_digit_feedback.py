"""Run the actual numeric routing methods without Home Assistant in CI."""
import ast
import asyncio
import json
import math
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

SOURCE = Path(__file__).resolve().parents[1] / "custom_components/charm/physical.py"


def router_class(client):
    tree = ast.parse(SOURCE.read_text())
    selected = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in {
                "DEFAULT_DIGIT_TIMEOUT", "MIN_DIGIT_TIMEOUT", "MAX_DIGIT_TIMEOUT",
                "SCAN_DIRECTIONS", "MAX_SCAN_SECONDS", "DEFAULT_SCAN_HOLD_MS",
                "IDENTITY", "BUTTON", "NAV", "AUDIO", "REPEATABLE", "TRANSPORT",
                "POWER", "ACTIONS", "S6V_BUTTONS",
            } for t in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name == "parse_event":
            selected.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "Remotes":
            selected.append(node)
    env = dict(companion_key=Mock(return_value=None), asyncio=asyncio, json=json, math=math, re=re, callback=lambda f: f,
               Store=Mock(), ChannelsClient=lambda room: client, STREAMER_APPLE="apple_tv",
               DOMAIN="charm", CONF_STREAMER_REMOTE="streamer_remote", _LOGGER=Mock())
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(SOURCE), "exec"), env)
    return env["Remotes"]


class DigitFeedback(unittest.IsolatedAsyncioTestCase):
    async def test_timing_feedback_and_platform(self):
        loop = asyncio.get_running_loop()
        client = SimpleNamespace(notify_digits=AsyncMock())
        tasks = []
        def create_task(coro, name):
            tasks.append(asyncio.create_task(coro, name=name))

        room = SimpleNamespace(entry_id="room", streamer_type="apple_tv",
                               active_channels_ip=lambda: "192.168.1.55")
        hass = SimpleNamespace(loop=loop, async_create_task=create_task,
                               data={"charm": {"rooms": {"room": room}}})
        router = router_class(client)(hass)
        router.enqueue = Mock()
        uid = "bridge/112233445566"
        binding = dict(room="room", numbers=True, overrides={})
        router.bindings[uid] = binding

        def press(key):
            router.receive(SimpleNamespace(retain=False,
                topic=f"charm/bridge/bridge/remote/112233445566/event",
                payload=json.dumps(dict(bridge_id="bridge", remote_id="112233445566",
                                        action="press", button=key))))

        try:
            before = loop.time()
            press("2")
            self.assertAlmostEqual(router.inputs[uid][1].when() - before, 2, delta=.05)
            await asyncio.gather(*tasks)
            client.notify_digits.assert_awaited_with("192.168.1.55", "2", 2)
            binding["digit_timeout"] = 2.5
            before = loop.time()
            press("0")
            self.assertAlmostEqual(router.inputs[uid][1].when() - before, 2.5, delta=.05)
            await asyncio.gather(*tasks)
            client.notify_digits.assert_awaited_with("192.168.1.55", "20", 3)
            press("5")
            await asyncio.gather(*tasks)
            client.notify_digits.assert_awaited_with("192.168.1.55", "205", 3)
            router.enqueue.assert_not_called()
            press("select")
            router.enqueue.assert_called_once_with(uid, room, binding, "tune", "205")
            room.streamer_type = "android_tv"
            client.notify_digits.reset_mock()
            press("7")
            await asyncio.gather(*tasks)
            client.notify_digits.assert_not_awaited()
            press("back")
            self.assertNotIn(uid, router.inputs)
        finally:
            router.clear(uid)


class ScanTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 0
        self.loop = SimpleNamespace(time=lambda: self.now, call_later=Mock())
        self.room = SimpleNamespace(
            entry_id="room", name="Room", streamer_type="apple_tv",
            config={"streamer_remote": "remote.apple_tv_family_room"},
            active_channels_ip=Mock(return_value="192.168.1.55"), call_required=AsyncMock(),
        )
        self.tasks = []
        hass = SimpleNamespace(loop=self.loop,
                               async_create_task=lambda coro, name: self.tasks.append(coro),
                               data={"charm": {"rooms": {"room": self.room}}})
        self.router = router_class(None)(hass)
        self.router.enqueue = Mock()
        self.uid = "bridge/112233445566"
        self.binding = dict(room="room", numbers=True, overrides={})
        self.router.bindings[self.uid] = self.binding
        self.router.arm_scan.__globals__["asyncio"] = SimpleNamespace(sleep=self.advance, wait_for=asyncio.wait_for)

    async def advance(self, delay):
        self.now += delay

    def send(self, key, action="press"):
        self.router.receive(SimpleNamespace(
            retain=False, topic="charm/bridge/bridge/remote/112233445566/event",
            payload=json.dumps(dict(bridge_id="bridge", remote_id="112233445566",
                                    action=action, button=key))))

    async def fire(self):
        delay, callback = self.loop.call_later.call_args.args
        self.now += delay
        callback()
        for task in self.tasks:
            await task
        self.tasks.clear()

    async def test_tap(self):
        self.send("fast_forward")
        self.router.enqueue.assert_not_called()
        self.assertEqual(self.loop.call_later.call_args.args[0], .75)
        self.now += .7
        self.send("fast_forward", "release")
        await self.fire()
        self.router.enqueue.assert_called_once_with(self.uid, self.room, self.binding, "fast_forward")
        self.room.call_required.assert_not_called()

    async def test_hold_then_release_during_second_step(self):
        self.binding["scan_hold_ms"] = 1200
        async def native(*args, **kwargs):
            self.send("rewind", "repeat")
            if self.room.call_required.await_count == 2:
                self.send("rewind", "release")
        self.room.call_required.side_effect = native
        self.send("rewind")
        self.send("rewind", "repeat")
        self.assertEqual(self.loop.call_later.call_args.args[0], 1.2)
        await self.fire()
        self.assertEqual(self.room.call_required.await_count, 2)
        self.room.call_required.assert_awaited_with(
            "remote", "send_command", "remote.apple_tv_family_room", command="left", hold_secs=1)
        self.router.enqueue.assert_not_called()

    async def test_lost_release(self):
        self.send("fast_forward")
        await self.fire()
        self.assertEqual(self.room.call_required.await_count, 10)
        self.room.call_required.assert_awaited_with(
            "remote", "send_command", "remote.apple_tv_family_room", command="right", hold_secs=1)
        self.send("fast_forward", "release")
        self.router.enqueue.assert_not_called()
        self.assertFalse(self.router.held)

    async def test_app_change_and_unload(self):
        self.send("rewind")
        self.room.active_channels_ip.return_value = ""
        await self.fire()
        self.room.active_channels_ip.return_value = "ip"
        self.send("rewind")
        self.router.unload(self.room)
        await self.fire()
        self.room.call_required.assert_not_called()

    async def test_unchanged_controls(self):
        self.send("left")
        self.binding["overrides"]["rewind"] = "right"
        self.send("rewind")
        self.room.streamer_type = "android_tv"
        self.send("fast_forward")
        self.room.streamer_type = "apple_tv"
        self.room.active_channels_ip.return_value = ""
        self.send("fast_forward")
        self.loop.call_later.assert_not_called()
        self.assertEqual([c.args[-1] for c in self.router.enqueue.call_args_list],
                         ["left", "right", "fast_forward", "fast_forward"])

    def native(self):
        send = AsyncMock()
        self.router.arm_scan.__globals__["companion_key"].return_value = (send, "right")
        self.send("fast_forward")
        return send

    async def test_continuous_until_physical_release(self):
        send = self.native()
        async def hold(delay):
            await self.advance(delay)
            self.send("fast_forward", "repeat")
            if self.now >= 5:
                self.send("fast_forward", "release")
        self.router.arm_scan.__globals__["asyncio"].sleep = hold
        await self.fire()
        self.assertTrue(5 <= self.now < 5.1)
        self.assertEqual(send.await_args_list, [call(True, "right"), call(False, "right")])
        self.room.call_required.assert_not_called()
        self.router.enqueue.assert_not_called()

    async def test_continuous_timeout(self):
        send = self.native()
        await self.fire()
        self.assertTrue(10.75 <= self.now < 10.81)
        self.assertEqual(send.await_args_list, [call(True, "right"), call(False, "right")])
        self.assertFalse(self.router.scanning)

    async def test_continuous_app_switch_and_release_retry(self):
        send = self.native()
        send.side_effect = [None, TimeoutError(), None]
        self.room.active_channels_ip.return_value = ""
        await self.fire()
        send.assert_not_called()
        self.room.active_channels_ip.return_value = "ip"
        self.send("fast_forward")
        async def switch(delay):
            self.room.active_channels_ip.return_value = ""
        self.router.arm_scan.__globals__["asyncio"].sleep = switch
        await self.fire()
        self.assertEqual(send.await_args_list, [
            call(True, "right"), call(False, "right"), call(False, "right")])

    async def test_continuous_cancel(self):
        send = self.native()
        async def cancel(delay):
            raise asyncio.CancelledError
        self.router.arm_scan.__globals__["asyncio"].sleep = cancel
        with self.assertRaises(asyncio.CancelledError):
            await self.fire()
        self.assertEqual(send.await_args_list, [call(True, "right"), call(False, "right")])
        self.assertFalse(self.router.scanning)
