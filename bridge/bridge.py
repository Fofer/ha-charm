#!/usr/bin/python3
"""CHaRM Remote Bridge. Input and MQTT run without root."""
import argparse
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

VERSION = "0.1.3"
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


RAW_SYS = Path("/sys/class/hidraw")
VENDOR_KEYS = {0x3D: "tivo", 0x3E: "live_tv", 0x42: "thumbs_up", 0x41: "thumbs_down"}


def raw_nodes(remotes):
    """Match the S6V Bluetooth product and registered address after renumbering."""
    for path in sorted(RAW_SYS.glob("hidraw*")):
        try:
            lines = (path/"device/uevent").read_text().splitlines()
            props = dict(line.split("=", 1) for line in lines if "=" in line)
            address = props.get("HID_UNIQ", "").upper()
            if (address in remotes and
                    props.get("HID_ID", "").upper() == "0005:00000471:00001204" and
                    props.get("HID_NAME", "").startswith("TiVo_S6V_Remote")):
                yield Path("/dev") / path.name, address
        except OSError:
            continue


def vendor_events(address, bridge, data, held):
    """Report 0x11 has a shared zero release. Other reports belong to evdev."""
    if len(data) != 2 or data[0] != 0x11:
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
    print("CHaRM Remote Bridge", VERSION, pub.base, "registered", len(c["remotes"]))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        while True:
            wanted = dict(nodes(c["remotes"]))
            for fd, (path, address) in list(active.items()):
                if wanted.get(path) != address:
                    os.close(fd)
                    holds.detach(fd)
                    del active[fd]
                    scans.pop(fd, None)
            for path, address in wanted.items():
                if (path, address) in active.values():
                    continue
                fd = None
                try:
                    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                    if not protected(properties(path)) or dict(nodes([address])).get(path) != address:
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
                    if is_raw:
                        held.pop(address, None)
                    print("Detached", path)
                    continue
                if is_raw:
                    for event in vendor_events(address, c["bridge_id"], data, held):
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
                        event = decode(address, c["bridge_id"], code, value, scans.pop(fd, None))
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


def pair(c, target):
    import pexpect
    if not all(Path(f"/etc/udev/rules.d/{n}-charm-remote.rules").exists()
               for n in (69, 99)):
        raise SystemExit("Install the power guard first.")
    target = mac(target) if target else None
    agent = pexpect.spawn("bluetoothctl", ["--agent", "KeyboardDisplay"],
                          encoding="utf-8", codec_errors="replace", timeout=10)
    try:
        agent.expect("Agent registered")
        agent.sendline("default-agent")
        agent.expect("Default agent request successful")
        agent.sendline("scan le")
        print("Tap 2. If the remote stays red, hold TiVo + Back until amber flashes.")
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
            print("Pairing", target)
            agent.sendline("pair "+target)
            while True:
                i = agent.expect(["Pairing successful", "Failed to pair[^\r\n]*",
                                  r"Confirm passkey [0-9]+", "Request confirmation",
                                  "Authorize service", "not available"], timeout=35)
                if i == 0:
                    break
                if i in (1, 5):
                    raise SystemExit(agent.after)
                reply = input(f"{agent.after} during pairing of {target}. Accept [y/N]? ")
                if reply.strip().lower() != "y":
                    agent.sendline("no")
                    raise SystemExit("Cancelled")
                agent.sendline("yes")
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
        c["remotes"].append(target)
        save(c)
    except (pexpect.TIMEOUT, pexpect.EOF) as exc:
        raise SystemExit("Bluetooth agent stopped or timed out. Check bluetoothctl show.") from exc
    finally:
        if agent.isalive():
            agent.sendline("scan off")
            agent.sendline("quit")
            agent.close(force=True)
    restart()
    for _ in range(10):
        time.sleep(1)
        if len(list(nodes([target]))) >= 2:
            break
    report(c)


def restart():
    subprocess.run(["systemctl", "restart", "charm-remote.service"], check=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("init", "status", "run", "mqtt", "monitor"):
        sub.add_parser(name)
    sub.add_parser("pair").add_argument("address", nargs="?")
    sub.add_parser("remove").add_argument("address")
    args = p.parse_args()
    if args.cmd != "run" and os.geteuid() != 0:
        p.error("Run administrative commands with sudo")
    if args.cmd == "init":
        initialize()
        return
    c = load()
    if args.cmd == "run":
        run(c)
    elif args.cmd == "pair":
        pair(c, args.address)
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
        m = c["mqtt"]
        host = input("MQTT host (blank disables publishing): ").strip()
        m["enabled"] = bool(host)
        if host:
            m["host"] = host
            m["tls"] = input("TLS with system CA [Y/n]? ").lower() != "n"
            default = 8883 if m["tls"] else 1883
            m["port"] = int(input(f"Port [{default}]: ") or default)
            m["username"] = input("Username (blank for anonymous): ").strip()
            m["password"] = getpass.getpass("Password: ") if m["username"] else ""
        save(c)
        restart()
        report(c)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
