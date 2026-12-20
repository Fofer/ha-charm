"""Run the actual numeric routing methods without Home Assistant in CI."""
import ast
import asyncio
import json
import math
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

SOURCE = Path(__file__).resolve().parents[1] / "custom_components/charm/physical.py"


def router_class(client):
    tree = ast.parse(SOURCE.read_text())
    selected = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in {
                "DEFAULT_DIGIT_TIMEOUT", "MIN_DIGIT_TIMEOUT", "MAX_DIGIT_TIMEOUT",
                "IDENTITY", "BUTTON", "NAV", "AUDIO", "REPEATABLE", "TRANSPORT",
                "POWER", "ACTIONS", "S6V_BUTTONS",
            } for t in node.targets
        ):
            selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name == "parse_event":
            selected.append(node)
        elif isinstance(node, ast.ClassDef) and node.name == "Remotes":
            selected.append(node)
    env = dict(asyncio=asyncio, json=json, math=math, re=re, callback=lambda f: f,
               Store=Mock(), ChannelsClient=lambda room: client, STREAMER_APPLE="apple_tv",
               DOMAIN="charm")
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
