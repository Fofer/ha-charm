#!/usr/bin/python3
"""CHaRM Remote Bridge. Input and MQTT run without root."""
import argparse
import contextlib
import threading
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import uuid

VERSION = "0.1.5"
CONFIG = Path("/etc/charm-remote/config.json")
SYS = Path("/sys/class/input")
EVENT = struct.Struct("@llHHi")
GRAB = 0x40044590  # Linux EVIOCGRAB on arm64 and x86_64
KEYS = dict(zip(range(2, 12), "1234567890"))
KEYS.update({
    1: "back", 103: "up", 105: "left", 106: "right", 108: "down",
    113: "mute", 114: "volume_down", 115: "volume_up", 116: "power",
    119: "pause", 130: "properties", 163: "next", 165: "previous",
    167: "record", 168: "rewind", 207: "play", 208: "fast_forward",
    241: "video_next", 353: "select", 362: "guide", 398: "red",
    399: "green", 400: "yellow", 401: "blue", 402: "channel_up",
    403: "channel_down", 405: "last", 409: "slow"
})


def mac(value):
    if not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", value):
        raise ValueError("Expected a Bluetooth address like AA:BB:CC:DD:EE:FF")
    return value.upper()


def validate(c):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", c["bridge_id"]):
        raise ValueError("Use letters, digits, underscores or hyphens for bridge_id")
    c["remotes"] = sorted({mac(m) for m in c["remotes"]})
    m = c["mqtt"]
    if not isinstance(m["enabled"], bool) or not isinstance(m["tls"], bool):
        raise ValueError("enabled and tls must be booleans")
    if m["enabled"] and (not m["host"] or not 1 <= int(m["port"]) <= 65535):
        raise ValueError("Invalid MQTT host or port")
    return c


def load():
    return validate(json.loads(CONFIG.read_text()))


def save(c):
    import grp
    validate(c)
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent, mode="w", delete=False) as f:
        json.dump(c, f, indent=2)
        f.write("\n")
        os.fchown(f.fileno(), 0, grp.getgrnam("charm-remote").gr_gid)
        os.fchmod(f.fileno(), 0o640)
    os.replace(f.name, CONFIG)


def initialize():
    if CONFIG.exists():
        return
    name = re.sub("[^A-Za-z0-9_-]", "-", socket.gethostname())[:36]
    save({"bridge_id": name+"-"+uuid.uuid4().hex[:8], "remotes": [],
          "mqtt": {"enabled": False, "host": "localhost", "port": 1883,
                   "username": "", "password": "", "tls": False}})


def properties(node):
    result = subprocess.run(["udevadm", "info", "-q", "property", "-n", str(node)],
                            capture_output=True, text=True, timeout=3)
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


def protected(props):
    return (props.get("CHARM_REMOTE") == "1" and
            all("power-switch" not in props.get(key, "").split(":")
                for key in ("TAGS", "CURRENT_TAGS")))


def nodes(remotes):
    for path in sorted(SYS.glob("event*")):
        dev = path / "device"
        try:
            if not (dev/"name").read_text().strip().startswith("TiVo_S6V_Remote"):
                continue
            address = (dev/"uniq").read_text().strip().upper()
            if address not in remotes or (dev/"id/bustype").read_text().strip() != "0005":
                continue
            caps = int((dev/"capabilities/ev").read_text().strip().replace(" ", ""), 16)
            if caps & 2:  # EV_KEY only
                yield Path("/dev/input") / path.name, address
        except OSError:
            continue


# TiVo Slide Pro USB receiver (150a:1203). A fixed stand-in address keeps the
# MQTT identity stable. One receiver per bridge host.
SLIDE_ADDRESS = "15:0A:12:03:00:01"
# Buttons are matched on the raw HID usage (MSC_SCAN), not the Linux key code.
SLIDE_BUTTONS = {
    # front of the remote (TiVo, Live TV and thumbs arrive on hidraw instead)
    0x000c0030: "power",  # TV Pwr
    0x000c0082: "video_next", 0x000c0209: "properties", 0x000c0046: "back",
    0x000c006d: "zoom", 0x000c0042: "up", 0x000c0043: "down",
    0x000c0044: "left", 0x000c0045: "right", 0x000c0041: "select",
    0x000c00e9: "volume_up", 0x000c00ea: "volume_down", 0x000c00e2: "mute",
    0x000c008d: "guide", 0x000c009c: "channel_up", 0x000c009d: "channel_down",
    0x000c00b2: "record", 0x000c00b0: "play", 0x000c00b1: "pause",
    0x000c00b3: "fast_forward", 0x000c00b4: "rewind", 0x000c00f5: "slow",
    0x000c00b6: "previous", 0x000c00b5: "next",
    0x000c006c: "yellow", 0x000c006b: "blue", 0x000c0069: "red",
    0x000c006a: "green", 0x000700d8: "key_111", 0x000c0083: "last",
    # number row (front digits)
    **{0x0007001e + i: d for i, d in enumerate("1234567890")},
    # slide-out keyboard: navigation (typed characters are in SLIDE_TEXT)
    0x00070052: "up", 0x00070051: "down", 0x00070050: "left",
    0x0007004f: "right", 0x00070077: "select", 0x00070028: "select",
    0x0007009c: "key_111",
}
SHIFT = (0x000700e1, 0x000700e5)
BACKSPACE = 0x0007002a
# Keyboard usage: (plain, shifted). The front number row stays as buttons.
SLIDE_TEXT = {
    **{0x00070004 + i: (c, c.upper()) for i, c in enumerate("abcdefghijklmnopqrstuvwxyz")},
    **{0x00070059 + i: (c, c) for i, c in enumerate("1234567890")},
    0x0007002c: (" ", " "), 0x0007002d: ("-", "_"), 0x0007002e: ("=", "+"),
    0x00070033: (";", ":"), 0x00070034: ("'", '"'), 0x00070035: ("`", "~"),
    0x00070036: (",", "<"), 0x00070037: (".", ">"), 0x00070038: ("/", "?"),
}
SHIFTED_DIGITS = dict(zip(range(0x0007001e, 0x00070028), "!@#$%^&*()"))


def slide_text(state, typed, value, scan):
    """Turn a keyboard press into a text message, or None. Never logged."""
    if value != 1:
        return None
    if scan == BACKSPACE:
        typed["text"] = typed.get("text", "")[:-1]
        return {"op": "set" if typed["text"] else "clear", "text": typed["text"]}
    pair = SLIDE_TEXT.get(scan)
    if state.get("shift"):
        char = SHIFTED_DIGITS.get(scan) or (pair and pair[1])
    else:
        char = pair and pair[0]
    if not char:
        return None
    typed["text"] = (typed.get("text", "") + char)[-200:]
    return {"op": "append", "text": char}


def slide_nodes():
    """Key inputs belonging to the Slide Pro receiver."""
    for path in sorted(SYS.glob("event*")):
        dev = path / "device"
        try:
            if ((dev/"id/vendor").read_text().strip().lower() != "150a" or
                    (dev/"id/product").read_text().strip().lower() != "1203"):
                continue
            caps = int((dev/"capabilities/ev").read_text().strip().replace(" ", ""), 16)
            if caps & 2:  # EV_KEY only
                yield Path("/dev/input") / path.name, SLIDE_ADDRESS
        except OSError:
            continue


def key_nodes(remotes):
    yield from nodes(remotes)
    yield from slide_nodes()


def slide_decode(bridge, state, code, value, scan):
    """Name a Slide Pro key. Typed text is deliberately not published."""
    down, shift = state.setdefault("down", {}), state.setdefault("shift", set())
    if value == 1:
        down[code] = scan
    scan = down.pop(code, scan) if value == 0 else down.get(code, scan)
    if scan in SHIFT:
        shift.add(scan) if value else shift.discard(scan)
        return None
    name = SLIDE_BUTTONS.get(scan)
    # Shift + number row is punctuation from the keyboard, not a digit.
    if name is None or (shift and 0x0007001e <= scan <= 0x00070027):
        return None
    if value not in (0, 1, 2):
        return None
    return {"bridge_id": bridge, "remote_id": SLIDE_ADDRESS.replace(":", "").lower(),
            "button": name, "action": ("release", "press", "repeat")[value],
            "code": code, "scan": scan}


RAW_SYS = Path("/sys/class/hidraw")
VENDOR_KEYS = {0x3D: "tivo", 0x3E: "live_tv", 0x42: "thumbs_up", 0x41: "thumbs_down"}


def raw_nodes(remotes):
    """Match S6V products by registered address, and the Slide Pro receiver."""
    for path in sorted(RAW_SYS.glob("hidraw*")):
        try:
            lines = (path/"device/uevent").read_text().splitlines()
            props = dict(line.split("=", 1) for line in lines if "=" in line)
            if (SLIDE_ADDRESS in remotes and
                    props.get("HID_ID", "").upper() == "0003:0000150A:00001203"):
                yield Path("/dev") / path.name, SLIDE_ADDRESS
                continue
            address = props.get("HID_UNIQ", "").upper()
            if (address in remotes and
                    props.get("HID_ID", "").upper() in ("0005:00000471:00001204", "0005:00000471:00001206") and
                    props.get("HID_NAME", "").startswith("TiVo_S6V_Remote")):
                yield Path("/dev") / path.name, address
        except OSError:
            continue


def vendor_events(address, bridge, data, held):
    """Report 0x11 has a shared zero release. Other reports belong to evdev."""
    size = 3 if address == SLIDE_ADDRESS else 2
    if len(data) != size or data[0] != 0x11 or any(data[2:]):
        return
    previous = held.get(address)
    current = data[1] if data[1] in VENDOR_KEYS else None
    if previous == current:
        return
    held.pop(address, None)
    if current:
        held[address] = current
    for usage, action in ((previous, "release"), (current, "press")):
        if usage:
            yield {"bridge_id": bridge, "remote_id": address.replace(":", "").lower(),
                   "button": VENDOR_KEYS[usage], "action": action, "code": None,
                   "scan": 0x1100 | usage, "report": 0x11}


def decode(address, bridge, code, value, scan=None):
    if value not in (0, 1, 2):
        return None
    key = KEYS.get(code, "key_"+str(code))
    if code == 240 and scan is not None:
        key = f"scan_{scan:08x}"
    return {"bridge_id": bridge, "remote_id": address.replace(":", "").lower(),
            "button": key, "action": ("release", "press", "repeat")[value],
            "code": code, "scan": scan}


class Publisher:
    def __init__(self, c):
        self.base = "charm/bridge/"+c["bridge_id"]
        self.client = None
        m = c["mqtt"]
        if not m["enabled"]:
            print("Local monitor only. MQTT disabled.")
            return
        import paho.mqtt.client as mqtt
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                             client_id="charm-"+c["bridge_id"])
        self.client = client
        if m["username"]:
            client.username_pw_set(m["username"], m["password"])
        if m["tls"]:
            client.tls_set()
        client.will_set(self.base+"/availability", "offline", qos=1, retain=True)
        client.on_connect = self.connected
        client.reconnect_delay_set(1, 30)
        client.connect_async(m["host"], int(m["port"]), keepalive=30)
        client.loop_start()

    def connected(self, client, userdata, flags, reason, properties):
        print("MQTT connection", reason)
        if reason == 0:
            client.publish(self.base+"/availability", "online", qos=1, retain=True)

    def send(self, event):
        if self.client and self.client.is_connected():
            topic = self.base+"/remote/"+event["remote_id"]+"/event"
            self.client.publish(topic, json.dumps(event), qos=0, retain=False)

    def send_text(self, message):
        if self.client and self.client.is_connected():
            self.client.publish(self.base+"/text", json.dumps(message), qos=0, retain=False)

    def close(self):
        if self.client:
            if self.client.is_connected():
                self.client.publish(self.base+"/availability", "offline",
                                    qos=1, retain=True).wait_for_publish(timeout=2)
            self.client.disconnect()
            self.client.loop_stop()


# EVIOCGKEY(16) covers both volume keys on the supported arm64/x86_64 hosts.
GET_KEYS = 0x80104518


class VolumeHolds:
    """Generate bounded volume repeats locally while the kernel sees the key down."""

    def __init__(self):
        self.keys = {}

    def detach(self, fd):
        for address, state in list(self.keys.items()):
            if state[0] == fd:
                del self.keys[address]

    def observe(self, fd, event, now):
        address, code = event["remote_id"], event["code"]
        active = self.keys.get(address)
        if event["action"] == "press":
            self.keys.pop(address, None)
            if code in (114, 115):
                self.keys[address] = (fd, event, now, now + 0.4)
        elif active and active[1]["code"] == code:
            # Native auto-repeat takes over if supplied by the input driver.
            self.keys.pop(address, None)

    def timeout(self, now):
        return max(0, min((v[3] - now for v in self.keys.values()), default=1))

    def due(self, now):
        for address, (fd, event, start, deadline) in list(self.keys.items()):
            if now < deadline:
                continue
            code = event["code"]
            bitmap = bytearray(16)
            try:
                fcntl.ioctl(fd, GET_KEYS, bitmap, True)
            except OSError:
                del self.keys[address]
                continue
            if (now - start >= 3.5 or now - deadline > 0.3
                    or not bitmap[code // 8] & (1 << (code % 8))):
                del self.keys[address]
                continue
            interval = 0.17 if now - start >= 2 else 0.225
            self.keys[address] = (fd, event, start, now + interval)
            yield dict(event, action="repeat")


def run(c):
    if EVENT.size != 24:
        raise SystemExit("Use 64-bit Debian")
    pub = Publisher(c)
    active, scans, warnings = {}, {}, {}
    raw, held = {}, {}
    holds = VolumeHolds()
    slide, typed = {}, {}
    print("CHaRM Remote Bridge", VERSION, pub.base, "registered", len(c["remotes"]))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        while True:
            wanted = dict(key_nodes(c["remotes"]))
            for fd, (path, address) in list(active.items()):
                if wanted.get(path) != address:
                    os.close(fd)
                    holds.detach(fd)
                    del active[fd]
                    scans.pop(fd, None)
                    slide.pop(fd, None)
            for path, address in wanted.items():
                if (path, address) in active.values():
                    continue
                fd = None
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    if not protected(properties(path)) or dict(key_nodes([address])).get(path) != address:
                        raise OSError("guard missing or power-switch present. Reconnect before use")
                    fcntl.ioctl(fd, GRAB, 1)
                    active[fd] = path, address
                    warnings.pop(path, None)
                    print("Captured", path, address)
                except (OSError, subprocess.TimeoutExpired) as e:
                    if fd is not None:
                        os.close(fd)
                    if warnings.get(path) != str(e):
                        print("Refusing", path, e)
                        warnings[path] = str(e)
            # Only supplement a remote with a guarded, captured input device.
            registered = {address for _, address in active.values()}
            wanted_raw = dict(raw_nodes(registered)) if registered else {}
            for fd, (path, address) in list(raw.items()):
                if wanted_raw.get(path) != address:
                    os.close(fd)
                    del raw[fd]
                    held.pop(address, None)
            for path, address in wanted_raw.items():
                if (path, address) in raw.values():
                    continue
                fd = None
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    if (properties(path).get("CHARM_S6V_RAW") != "1" or
                            dict(raw_nodes([address])).get(path) != address):
                        raise OSError("S6V raw rule or identity missing")
                    raw[fd] = path, address
                    warnings.pop(path, None)
                    print("Captured vendor buttons", path, address)
                except (OSError, subprocess.TimeoutExpired) as e:
                    if fd is not None:
                        os.close(fd)
                    if warnings.get(path) != str(e):
                        print("Refusing", path, e)
                        warnings[path] = str(e)
            ready = select.select(list(active) + list(raw), [], [], holds.timeout(time.monotonic()))[0]
            for fd in ready:
                is_raw = fd in raw
                source = raw if is_raw else active
                path, address = source[fd]
                try:
                    data = os.read(fd, 4096 if is_raw else EVENT.size*64)
                    if not data:
                        raise OSError("end of input")
                except BlockingIOError:
                    continue
                except OSError:
                    os.close(fd)
                    holds.detach(fd)
                    del source[fd]
                    scans.pop(fd, None)
                    slide.pop(fd, None)
                    if is_raw:
                        held.pop(address, None)
                    print("Detached", path)
                    continue
                if is_raw:
                    for event in vendor_events(address, c["bridge_id"], data, held):
                        if address == SLIDE_ADDRESS:
                            typed.clear()
                        holds.observe(fd, event, time.monotonic())
                        pub.send(event)
                        if not pub.client and event["action"] == "press":
                            print(address, event["button"], data.hex(" "))
                    continue
                for _, _, kind, code, value in EVENT.iter_unpack(data):
                    if kind == 4 and code == 4:
                        scans[fd] = value & 0xffffffff
                    elif kind == 0:
                        scans.pop(fd, None)
                        if code == 3:  # SYN_DROPPED
                            holds.detach(fd)
                    elif kind == 1:
                        scan = scans.pop(fd, None)
                        if address == SLIDE_ADDRESS:
                            state = slide.setdefault(fd, {})
                            event = slide_decode(c["bridge_id"], state, code, value, scan)
                            message = slide_text(state, typed, value, scan)
                            if message:
                                pub.send_text(message)
                            elif event and value == 1:
                                # Moving elsewhere ends the current entry.
                                typed.clear()
                                if event["button"] == "key_111":
                                    pub.send_text({"op": "clear", "text": ""})
                        else:
                            event = decode(address, c["bridge_id"], code, value, scan)
                        if event:
                            holds.observe(fd, event, time.monotonic())
                            pub.send(event)
                            if not pub.client and value == 1:
                                print(address, event["button"], code, event["scan"])
            # Process ready releases before any scheduled repeat.
            for event in holds.due(time.monotonic()):
                pub.send(event)
    finally:
        for fd in list(active) + list(raw):
            os.close(fd)
        pub.close()


def bt(*args):
    return subprocess.run(["bluetoothctl", "--timeout", "5", *args],
                          capture_output=True, text=True, timeout=9).stdout


def info(address):
    return dict(re.findall(r"^\s*(Name|Connected|Trusted|Bonded|Paired): (.+)$",
                           bt("info", address), re.M))


def logind_open(path):
    try:
        pid = int(subprocess.check_output(
            ["systemctl", "show", "-p", "MainPID", "--value", "systemd-logind"],
            text=True, timeout=4))
        if pid <= 0:
            return None
        for fd in Path(f"/proc/{pid}/fd").iterdir():
            try:
                if os.readlink(fd) == str(path):
                    return True
            except FileNotFoundError:
                continue
        return False
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def report(c):
    print("Bridge", c["bridge_id"], "MQTT enabled", c["mqtt"]["enabled"])
    for address in c["remotes"]:
        print(address, info(address))
        vendor = list(raw_nodes([address]))
        if not vendor:
            print("No matching S6V raw HID device")
        for path, _ in vendor:
            print(path, "vendor rule", properties(path).get("CHARM_S6V_RAW", "missing"))
        paths = list(nodes([address]))
        if not paths:
            print("No key devices. Check connection and ExchangeMTU.")
        for path, _ in paths:
            props = properties(path)
            ok = protected(props)
            held = logind_open(path)
            if ok and held is False:
                print(path, "guard present, logind has no open handle")
            else:
                print(path, "WARNING - power protection unverified. Do not press Power.",
                      "marker", props.get("CHARM_REMOTE", "missing"),
                      "tags", props.get("TAGS", "-"), props.get("CURRENT_TAGS", "-"),
                      "logind open", held)


@contextlib.contextmanager
def drain_scan(agent):
    """Drain discovery noise even during blocking user input. Stop before pairing."""
    import pexpect
    done = threading.Event()
    def read_scan():
        while not done.is_set():
            try:
                agent.read_nonblocking(4096, timeout=0.1)
            except pexpect.TIMEOUT:
                continue
            except (pexpect.EOF, OSError):
                break
    reader = threading.Thread(target=read_scan, daemon=True)
    reader.start()
    try:
        yield
    finally:
        done.set()
        reader.join()


def pair(c, target):
    import pexpect
    if not all(Path(f"/etc/udev/rules.d/{n}-charm-remote.rules").exists()
               for n in (69, 99)):
        raise SystemExit("Install the power guard first.")
    target = mac(target) if target else None
    agent = pexpect.spawn("bluetoothctl", ["--agent", "KeyboardDisplay"],
                          encoding="utf-8", codec_errors="replace", timeout=10)
    stage = "starting the Bluetooth agent"
    try:
        agent.expect("Agent registered")
        agent.sendline("default-agent")
        agent.expect("Default agent request successful")
        agent.sendline("scan le")
        stage = "scanning for the remote"
        with drain_scan(agent):
            print("IMPORTANT: Temporarily unplug nearby TiVo DVRs before pairing.")
            print("A powered TiVo may compete for the remote\'s Bluetooth connection.")
            print("Hold TiVo + Back until red, then release. Look for flashing amber.")
            print("For an already paired remote, tap 2 instead.")
            for _ in range(45):
                choices = re.findall(r"^Device ([\dA-Fa-f:]{17}) TiVo_S6V_Remote\s*$",
                                     bt("devices"), re.M)
                if target and target in choices:
                    break
                if not target and choices:
                    for addr in choices:
                        print("TiVo S6V", addr)
                    print("List can include previously paired devices.")
                    if len(choices) == 1:
                        answer = input(f"Enter selects {choices[0]}, r refreshes: ").strip()
                        if answer.lower() == "r":
                            time.sleep(1)
                            continue
                        answer = answer or choices[0]
                    else:
                        answer = input("Enter remote address, or Enter to refresh: ").strip()
                    if answer:
                        target = mac(answer)
                        if target in choices:
                            break
                        raise SystemExit("Address absent from the list")
                time.sleep(1)
            else:
                raise SystemExit("No matching remote detected. Retry closer to the bridge.")
            state = info(target)
        if state.get("Name") != "TiVo_S6V_Remote":
            raise SystemExit("Cannot verify S6V name")
        if state.get("Paired") != "yes":
            stage = "pairing " + target
            print("Pairing", target, flush=True)
            agent.sendline("pair "+target)
            deadline = time.monotonic() + 35
            while True:
                try:
                    i = agent.expect(["Pairing successful", "Failed to pair[^\r\n]*",
                                      r"Confirm passkey [0-9]+", "Request confirmation",
                                      "Authorize service", "not available",
                                      "AlreadyExists"], timeout=3)
                except pexpect.TIMEOUT:
                    if info(target).get("Paired") == "yes":
                        print("Confirmed pairing from Bluetooth status.")
                        break
                    if time.monotonic() >= deadline:
                        raise
                    continue
                if i == 6:
                    if info(target).get("Paired") == "yes":
                        break
                    raise SystemExit("Pairing incomplete. Check bluetoothctl info " + target)
                if i == 0:
                    break
                if i in (1, 5):
                    raise SystemExit(agent.after)
                reply = input(f"{agent.after} during pairing of {target}. Accept [y/N]? ")
                if reply.strip().lower() != "y":
                    agent.sendline("no")
                    raise SystemExit("Cancelled")
                agent.sendline("yes")
                deadline = time.monotonic() + 35
        else:
            print("Using existing bond")
        bt("trust", target)  # Output includes unrelated Bluetooth discovery events.
        if info(target).get("Connected") != "yes":
            agent.sendline("connect "+target)
            for _ in range(20):
                time.sleep(1)
                if info(target).get("Connected") == "yes":
                    break
        state = info(target)
        if any(state.get(key) != "yes" for key in ("Paired", "Trusted")):
            raise SystemExit("Pairing or trust incomplete. No remote added.")
        if state.get("Connected") != "yes":
            raise SystemExit(f"Bond saved by Bluetooth but disconnected. Tap 2 and retry sudo charm-remote pair {target}")
        if target not in c["remotes"]:
            c["remotes"].append(target)
        save(c)
    except (pexpect.TIMEOUT, pexpect.EOF) as exc:
        reason = "timed out" if isinstance(exc, pexpect.TIMEOUT) else "stopped"
        advice = "Check bluetoothctl show and rfkill list bluetooth."
        if target and stage.startswith("pairing"):
            advice = (f"Retry sudo charm-remote pair {target} then immediately hold TiVo + Back "
                      "until red and release. No reset needed. If repeated, check "
                      "sudo journalctl -u bluetooth -n 20 --no-pager")
        raise SystemExit(f"Bluetooth agent {reason} while {stage}. {advice}") from exc
    finally:
        with contextlib.suppress(OSError, pexpect.EOF):
            agent.close(force=True)
    restart()
    for _ in range(10):
        time.sleep(1)
        if len(list(nodes([target]))) >= 2:
            break
    report(c)


def restart():
    subprocess.run(["systemctl", "restart", "charm-remote.service"], check=True)


def bluez_config(text):
    """Preserve comments and unrelated options, including identically named keys."""
    for section, key, value in (("GATT", "ExchangeMTU", "64"), ("Policy", "AutoEnable", "true")):
        lines = text.splitlines(keepends=True)
        start = None
        active = []
        inside = False
        for n, line in enumerate(lines):
            header = re.fullmatch(r"\s*\[([^]]+)\]\s*", line)
            if header:
                inside = header[1] == section
                if inside:
                    if start is not None:
                        raise ValueError("Duplicate [" + section + "] in Bluetooth config. Check main.conf.")
                    start = n + 1
            elif inside and re.match(r"\s*" + key + r"\s*=", line):
                active.append(n)
        if len(active) == 1 and lines[active[0]].split("=", 1)[1].strip().lower() == value:
            continue
        for index in reversed(active):
            del lines[index]
        if start is None:
            lines.append("\n[" + section + "]\n")
            start = len(lines)
        if not lines[start-1].endswith("\n"):
            lines[start-1] += "\n"
        lines.insert(start, f"{key} = {value}\n")
        text = "".join(lines)
    return text


def powered():
    try:
        return bool(re.search(r"^\s*Powered:\s+yes\s*$", bt("show"), re.M))
    except subprocess.TimeoutExpired:
        return False


def setup_bluetooth(path=Path("/etc/bluetooth/main.conf")):
    original = path.read_text()
    updated = bluez_config(original)
    changed = original != updated
    if changed:
        backup = str(path) + ".pre-charm"
        subprocess.run(["cp", "-an", str(path), backup], check=True)
        print("Original Bluetooth backup:", backup)
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as f:
            f.write(updated)
            os.fchown(f.fileno(), path.stat().st_uid, path.stat().st_gid)
            os.fchmod(f.fileno(), path.stat().st_mode & 0o777)
        os.replace(f.name, path)
    subprocess.run(["systemctl", "enable", "bluetooth"], check=True)
    subprocess.run(["rfkill", "unblock", "bluetooth"], check=True)
    subprocess.run(["systemctl", "restart" if changed else "start", "bluetooth"], check=True)
    print("Waiting for Bluetooth power (up to five attempts)...", flush=True)
    for attempt in range(5):
        if powered():
            break
        try:
            bt("power", "on")
        except subprocess.TimeoutExpired:
            pass
        time.sleep(2)
    if not powered():
        subprocess.run(["rfkill", "list", "bluetooth"])
        raise SystemExit("Bluetooth is still off. Do not pair yet. Check sudo journalctl -b -u bluetooth -n 20 --no-pager and retry sudo charm-remote bluetooth.")
    print("Bluetooth powered on. ExchangeMTU = 64. AutoEnable = true.")


def configure_mqtt(m):
    print("Use the MQTT broker Home Assistant uses. Enter a hostname or IP without a port.")
    host = input("Broker (example broker.local, blank disables publishing): ").strip()
    if not host:
        if input("Disable MQTT publishing? [y/N] ").strip().lower() not in ("y", "yes"):
            return False
        m["enabled"] = False
        return True
    if "://" in host or "/" in host or any(ch.isspace() for ch in host):
        raise ValueError("Enter just the broker hostname or IP address.")
    print("TLS encrypts the connection using trusted certificates. Match your broker's settings.")
    while True:
        choice = input("Use encryption (TLS)? [Y/n] ").strip().lower()
        if choice in ("", "y", "yes", "n", "no"):
            break
        print("Enter y for encrypted or n for unencrypted.")
    tls = choice not in ("n", "no")
    if not tls:
        print("Unencrypted. Use only on a trusted network. Passwords travel in plain text.")
    default = 8883 if tls else 1883
    port = input(f"Broker port [{default}]: ").strip() or str(default)
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("Enter a port from 1 to 65535. Settings unchanged.")
    username = input("Broker username (blank if anonymous access is allowed): ").strip()
    password = getpass.getpass("Broker password: ") if username else ""
    m.update(enabled=True, host=host, port=int(port), tls=tls, username=username, password=password)
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("init", "status", "run", "mqtt", "monitor", "bluetooth"):
        sub.add_parser(name)
    sub.add_parser("pair").add_argument("address", nargs="?")
    sub.add_parser("remove").add_argument("address")
    args = p.parse_args()
    if args.cmd != "run" and os.geteuid() != 0:
        p.error("Run administrative commands with sudo")
    if args.cmd == "init":
        initialize()
        return
    if args.cmd == "bluetooth":
        setup_bluetooth()
        return
    c = load()
    if args.cmd == "run":
        run(c)
    elif args.cmd == "pair":
        if not powered():
            raise SystemExit("Bluetooth is off. Run sudo charm-remote bluetooth before pairing.")
        pair(c, args.address)
        print("Check both input guards and the capture log before pressing Power. Run sudo charm-remote monitor, tap 2 and exit with Ctrl+C.")
    elif args.cmd == "status":
        report(c)
    elif args.cmd == "remove":
        c["remotes"].remove(mac(args.address))
        save(c)
        restart()
        print("Removed from bridge. Bluetooth bond preserved.")
    elif args.cmd == "monitor":
        os.execlp("journalctl", "journalctl", "-u", "charm-remote", "-n", "15", "-f")
    elif args.cmd == "mqtt":
        if not configure_mqtt(c["mqtt"]):
            print("Settings unchanged.")
            return
        save(c)
        restart()
        report(c)
        if c["mqtt"]["enabled"]:
            print("Saved. Check for MQTT connection Success after the latest start with sudo charm-remote monitor. Press Ctrl+C to exit.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
