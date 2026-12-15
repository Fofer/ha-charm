import os
import io
import json
import queue
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock
from pathlib import Path

import bridge as b

MAC = "AA:BB:CC:DD:EE:FF"


def config():
    return {"bridge_id": "test1", "remotes": [MAC],
            "mqtt": {"enabled": False, "host": "127.0.0.1", "port": 34883,
                     "tls": False, "username": "", "password": ""}}


class Tests(unittest.TestCase):
    def test_mac(self):
        c = config()
        c["remotes"] += [MAC.lower()]
        self.assertEqual(b.validate(c)["remotes"], [MAC])
        with self.assertRaises(ValueError):
            b.mac("not-an-address")

    def test_topic_validation(self):
        c = config()
        c["bridge_id"] = "../#"
        with self.assertRaises(ValueError):
            b.validate(c)

    def test_keymap(self):
        self.assertEqual("".join(b.KEYS[i] for i in range(2, 12)), "1234567890")
        for code, name in [(362,"guide"), (353,"select"), (116,"power"), (113,"mute")]:
            self.assertEqual(b.decode(MAC,"test1",code,1)["button"], name)
        self.assertEqual(b.decode(MAC,"test1",114,2)["action"],"repeat")
        self.assertEqual(b.decode(MAC,"test1",114,0)["action"],"release")
        self.assertIsNone(b.decode(MAC,"test1",114,3))
        self.assertNotEqual(b.decode(MAC,"test1",240,1,4)["button"],
                            b.decode(MAC,"test1",240,1,5)["button"])

    def test_guard(self):
        self.assertFalse(b.protected({}))
        for k in ("TAGS", "CURRENT_TAGS"):
            self.assertFalse(b.protected({"CHARM_REMOTE":"1", k:":seat:power-switch:"}))
        self.assertTrue(b.protected({"CHARM_REMOTE":"1", "TAGS":":seat:"}))

    def test_selection(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(b, "SYS", Path(tmp)):
            for i, (name, addr, caps) in enumerate([
                    ("TiVo_S6V_Remote Keypad", MAC.lower(), "120013"),
                    ("TiVo_S6V_Remote", MAC, "9"), ("pwr_button", MAC, "3"),
                    ("TiVo_S6V_Remote", "11:22:33:44:55:66", "3")]):
                dev = Path(tmp)/f"event{i}"/"device"
                (dev/"capabilities").mkdir(parents=True)
                (dev/"id").mkdir()
                (dev/"name").write_text(name)
                (dev/"uniq").write_text(addr)
                (dev/"id/bustype").write_text("0005")
                (dev/"capabilities/ev").write_text(caps)
            self.assertEqual(list(b.nodes([MAC])), [(Path("/dev/input/event0"), MAC)])

    def test_input_loop(self):
        readfd, writefd = os.pipe()
        os.write(writefd,b.EVENT.pack(0,0,4,4,17)+b.EVENT.pack(0,0,1,240,1))
        os.close(writefd)
        pub = Mock()
        with patch.object(b, "nodes", return_value=[("example", MAC)]), \
             patch.object(b.os,"open",return_value=readfd), \
             patch.object(b.fcntl,"ioctl") as grab, \
             patch.object(b, "properties",return_value={"CHARM_REMOTE":"1"}), \
             patch.object(b, "Publisher",return_value=pub), \
             patch.object(b.signal,"signal"), \
             patch.object(b.select,"select",side_effect=[([readfd],[],[]),SystemExit()]):
            with self.assertRaises(SystemExit):
                b.run(config())
        grab.assert_called_once_with(readfd,b.GRAB,1)
        pub.send.assert_called_once_with(b.decode(MAC,"test1",240,1,17))
        pub.close.assert_called_once()

    def test_capture_replay(self):
        held = {}
        for frame in ("01 00 00 1e 00 00 00 00 00", "10 c8 01", "10 ce 00",
                      "10 8d 00", "01 00 00 1f 00 00 00 00 00", "10 00 00",
                      "11 00", "11 43", "11", "11 3d 00"):
            self.assertEqual(list(b.vendor_events(MAC,"test1",bytes.fromhex(frame),held)), [])
        for code, name in [(0x3d,"tivo"), (0x3e,"live_tv"), (0x42,"thumbs_up"), (0x41,"thumbs_down")]:
            for usage, expected in [(code,["press"]), (code,[]), (0,["release"]), (0,[])]:
                events = list(b.vendor_events(MAC,"test1",bytes([17,usage]),held))
                self.assertEqual([e["action"] for e in events],expected)
                for e in events:
                    self.assertEqual(e["button"],name)
                    self.assertIsNone(e["code"])
                    self.assertEqual(e["scan"],0x1100 | code)
        self.assertFalse(held)

    def test_vendor_identity(self):
        with tempfile.TemporaryDirectory() as root, patch.object(b,"RAW_SYS",Path(root)):
            dev = Path(root)/"hidraw3/device"
            dev.mkdir(parents=True)
            props = "HID_ID=0005:00000471:00001204\nHID_NAME=TiVo_S6V_Remote\nHID_UNIQ="+MAC.lower()
            (dev/"uevent").write_text(props)
            self.assertEqual(list(b.raw_nodes([MAC])), [(Path("/dev/hidraw3"),MAC)])
            self.assertFalse(list(b.raw_nodes([])))
            (dev/"uevent").write_text(props.replace("1204","1205"))
            self.assertFalse(list(b.raw_nodes([MAC])))

    def test_vendor_loop(self):
        pub = Mock()
        from contextlib import ExitStack
        with ExitStack() as stack:
            for obj, name, kwargs in [
                (b,"nodes",dict(return_value=[("example",MAC)])),
                (b,"raw_nodes",dict(return_value=[("raw",MAC)])),
                (b.os,"open",dict(side_effect=[100,101])),
                (b.os,"read",dict(side_effect=[b"\x11=",b"\x11\x00",b"\x10\x8d\x00"])),
                (b.os,"close",{}),(b.fcntl,"ioctl",{}),(b.signal,"signal",{}),
                (b,"properties",dict(return_value={"CHARM_REMOTE":"1","CHARM_S6V_RAW":"1"})),
                (b,"Publisher",dict(return_value=pub)),
                (b.select,"select",dict(side_effect=[([101],[],[])]*3+[SystemExit()]))]:
                stack.enter_context(patch.object(obj,name,**kwargs))
            with self.assertRaises(SystemExit):
                b.run(config())
            b.fcntl.ioctl.assert_called_once_with(100,b.GRAB,1)
            self.assertEqual([(a.args[0]["button"],a.args[0]["action"]) for a in pub.send.call_args_list],
                             [("tivo","press"),("tivo","release")])

    def test_pair_existing_and_new(self):
        import pexpect
        for existing in [True, False]:
            c = config()
            agent = Mock()
            agent.expect.return_value = 0
            state = dict(Name="TiVo_S6V_Remote", Paired="yes", Trusted="yes", Connected="yes")
            with patch.object(pexpect,"spawn", return_value=agent), \
                 patch.object(Path, "exists", return_value=True), \
                 patch.object(b,"bt",return_value=f"Device {MAC} TiVo_S6V_Remote\n[CHG] unrelated RSSI"), \
                 patch.object(b,"info",side_effect=[dict(state,Paired="yes" if existing else "no"),state,state]), \
                 patch.object(b,"save") as save, patch.object(b,"report"), \
                 patch.object(b,"restart"), patch.object(time,"sleep"), \
                 patch("builtins.input",return_value="") as prompt, \
                 patch("sys.stdout",new_callable=io.StringIO) as output:
                b.pair(c,None if existing else MAC)
                self.assertEqual(prompt.call_count,int(existing))
                self.assertNotIn("RSSI",output.getvalue())
                self.assertIn(MAC,c["remotes"])
                save.assert_called_once()
                calls = [x.args[0] for x in agent.sendline.call_args_list]
                self.assertEqual("pair "+MAC in calls, not existing)
                self.assertNotIn("remove "+MAC,calls)

    def test_early_and_late_rules(self):
        root = Path(b.__file__).parent
        install = (root/"install.sh").read_text()
        for num in (69,99):
            name = f"{num}-charm-remote.rules"
            self.assertIn(name,install)
            rule = (root/name).read_text()
            self.assertIn('ATTRS{name}=="TiVo_S6V_Remote*"', rule)
            self.assertIn('ATTRS{id/bustype}=="0005"', rule)
            if num == 69:
                self.assertIn('ENV{ID_INPUT_KEY}="0"',rule)
                self.assertIn('ENV{ID_INPUT_SWITCH}="0"',rule)
            else:
                self.assertIn('GROUP:="charm-remote"',rule)
                self.assertIn('MODE:="0640"',rule)

    def test_offline(self):
        pub = b.Publisher(config())
        pub.send(b.decode(MAC,"test1",116,1))
        self.assertIsNone(pub.client)
        pub.close()

    @unittest.skipUnless(os.getenv("BRIDGE_TEST_BROKER"), "needs local MQTT on port 34883")
    def test_broker(self):
        import paho.mqtt.client as mqtt
        messages = queue.Queue()
        def listener():
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
            ready = threading.Event()
            client.on_subscribe = lambda *_: ready.set()
            client.on_message = lambda c,u,m: messages.put(m)
            client.connect("127.0.0.1",34883)
            client.subscribe("charm/bridge/test1/#")
            client.loop_start()
            self.addCleanup(client.loop_stop)
            self.addCleanup(client.disconnect)
            self.assertTrue(ready.wait(3))
            return client
        c = config()
        c["mqtt"]["enabled"] = True
        pub = b.Publisher(c)
        deadline = time.monotonic()+4
        while not pub.client.is_connected() and time.monotonic()<deadline:
            time.sleep(0.05)
        sub = listener()
        self.assertEqual(messages.get(timeout=4).payload,b"online")
        event = b.decode(MAC,"test1",362,1)
        pub.send(event)
        m = messages.get(timeout=3)
        while m.topic.endswith("/availability") and m.payload == b"online":
            m = messages.get(timeout=3)
        self.assertEqual(m.topic,"charm/bridge/test1/remote/aabbccddeeff/event")
        self.assertEqual(json.loads(m.payload),event)
        held = {}
        for frame in ("11 3d", "11 00", "11 3e", "11 00", "11 42", "11 00", "11 41", "11 00"):
            for raw in b.vendor_events(MAC, "test1", bytes.fromhex(frame), held):
                pub.send(raw)
                msg = messages.get(timeout=3)
                self.assertEqual(msg.topic, m.topic)
                self.assertEqual(json.loads(msg.payload), raw)
        sub.disconnect()
        sub.loop_stop()
        listener()
        self.assertEqual(messages.get(timeout=3).payload,b"online")
        pub.close()
        for _ in range(4):
            final = messages.get(timeout=3)
            self.assertEqual(final.topic, "charm/bridge/test1/availability")
            if final.payload == b"offline":
                break
        self.assertEqual(final.payload, b"offline")
        with self.assertRaises(queue.Empty):
            messages.get(timeout=0.3)


class TestVolumeHolds(unittest.TestCase):
    def setUp(self):
        self.holds = b.VolumeHolds()
        self.event = b.decode(MAC, "test1", 114, 1)
        self.holds.observe(7, self.event, 0)

    def down(self, fd, request, keys, mutate):
        self.assertEqual((fd, request), (7, 0x80104518))
        keys[14] = 1 << 2

    def test_hold_and_acceleration(self):
        with patch.object(b.fcntl, "ioctl", side_effect=self.down):
            self.assertFalse(list(self.holds.due(.399)))
            results = []
            for i in range(400, 4600):
                for event in self.holds.due(i/1000):
                    self.assertEqual(event, dict(self.event, action="repeat"))
                    results.append(i)
            self.assertEqual(results[0], 400)
            self.assertIn(results[1]-results[0], (225,226))
            self.assertIn(results[-1]-results[-2], (170,171))
            self.assertLess(results[-1],3500)
            self.assertFalse(self.holds.keys)

    def test_release_native_and_detach(self):
        for action in ("release","repeat"):
            self.holds.observe(7, self.event, 0)
            self.holds.observe(7, dict(self.event, action=action), .39)
            self.assertFalse(self.holds.keys)
        self.holds.observe(7, self.event, 0)
        self.holds.detach(7)
        self.assertFalse(self.holds.keys)

    def test_kernel_released_error_and_stall(self):
        for effect,when in [(None,.4),(OSError(),.4),(self.down,1.8)]:
            self.holds.observe(7,self.event,0)
            with patch.object(b.fcntl,"ioctl",side_effect=effect):
                self.assertFalse(list(self.holds.due(when)))
            self.assertFalse(self.holds.keys)

    def test_independent_and_other_keys(self):
        other = b.decode("11:22:33:44:55:66","test1",115,1)
        self.holds.observe(8,other,.12)
        self.holds.observe(10,b.decode(MAC,"test1",113,1),.2)
        self.assertEqual(list(self.holds.keys),[other["remote_id"]])
        self.assertAlmostEqual(self.holds.timeout(.3),.22)
        self.holds.observe(8,dict(other,action="release"),.4)
        self.assertFalse(self.holds.keys)
