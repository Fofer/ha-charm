#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID == 0 ]] || { echo "Use sudo bash install.sh"; exit 1; }
[[ $(getconf LONG_BIT) == 64 ]] || { echo "64-bit Linux required"; exit 1; }
# A running 0.1.1 installation already has both power guards. Only the
# hidraw rule is new, so never re-trigger its input devices or touch BlueZ.
if [[ ${1:-} == --upgrade-vendor || ${1:-} == --upgrade ]]; then
    rules=/etc/udev/rules.d
    bin=/usr/local/bin/charm-remote
    [[ -f /etc/charm-remote/config.json && -x $bin ]] || exit 1
    systemctl is-active --quiet charm-remote
    cmp 69-charm-remote.rules "$rules/69-charm-remote.rules"
    cmp 99-charm-remote.rules "$rules/99-charm-remote.rules" 2>/dev/null >/dev/null ||
        cmp <(head -n 4 99-charm-remote.rules) "$rules/99-charm-remote.rules" ||
        cmp <(head -n 2 99-charm-remote.rules) "$rules/99-charm-remote.rules" ||
        { echo "Unexpected power rules. Use the normal disconnected install."; exit 1; }
    udevadm verify 69-charm-remote.rules 99-charm-remote.rules
    /usr/bin/python3 bridge.py --version
    install -m 0644 99-charm-remote.rules "$rules/"
    udevadm control --reload-rules
    for dev in /sys/class/hidraw/hidraw*; do
        if grep -Eqix 'HID_ID=0005:00000471:0000120[46]' "$dev/device/uevent" 2>/dev/null; then
            udevadm trigger --action=change --settle "$dev"
        fi
    done
    install -m 0755 bridge.py "$bin"
    systemctl restart charm-remote
    sleep 2
    systemctl is-active charm-remote
    "$bin" status
    exit 0
fi
[[ $# == 0 ]] || { echo "Use sudo bash install.sh or sudo bash install.sh --upgrade"; exit 1; }
if grep -qs '^TiVo_S6V_Remote' /sys/class/input/event*/device/name; then
    echo "Remove a battery from each S6V and wait for disconnect before installing."
    exit 1
fi
apt-get update
apt-get install -y bluez rfkill python3 python3-paho-mqtt python3-pexpect
/usr/bin/python3 -c 'from paho.mqtt.client import CallbackAPIVersion; import pexpect'
getent group charm-remote >/dev/null || groupadd --system charm-remote
id charm-remote >/dev/null 2>&1 || useradd -r -g charm-remote -M -s /usr/sbin/nologin charm-remote
udevadm verify 69-charm-remote.rules 99-charm-remote.rules
install -m 0644 69-charm-remote.rules 99-charm-remote.rules /etc/udev/rules.d/
udevadm control --reload-rules
install -d -m 0750 -g charm-remote /etc/charm-remote
install -m 0755 bridge.py /usr/local/bin/charm-remote
/usr/local/bin/charm-remote init
install -m 0644 charm-remote.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable charm-remote.service
systemctl restart charm-remote.service
sleep 2
systemctl is-active charm-remote.service
echo "Setting up Bluetooth for S6V. This may briefly disconnect other Bluetooth devices."
/usr/local/bin/charm-remote bluetooth
echo "Insert the remote battery. Run sudo charm-remote pair and follow the prompts."
echo "Keep Power untouched until both input guards and capture are verified."
