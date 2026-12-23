#!/bin/bash
# Add Slide Pro support to an already installed CHaRM bridge.
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID == 0 ]] || { echo "Use sudo bash install-slidepro.sh"; exit 1; }
[[ -x /usr/local/bin/charm-remote ]] || { echo "Install the CHaRM bridge first."; exit 1; }
if grep -qsix 150a /sys/class/input/event*/device/id/vendor; then
    echo "Unplug the TiVo receiver, then run this again."; exit 1
fi
modprobe hid-tivo || echo "WARNING: no hid-tivo driver. TiVo, Live TV and thumbs may not work."
udevadm verify 68-charm-slidepro.rules 98-charm-slidepro.rules
/usr/bin/python3 bridge.py --version
install -m 0644 68-charm-slidepro.rules 98-charm-slidepro.rules /etc/udev/rules.d/
udevadm control --reload-rules
install -m 0755 bridge.py /usr/local/bin/charm-remote
systemctl restart charm-remote
echo "Plug in the receiver, then run: sudo journalctl -u charm-remote -n 15 --no-pager"
