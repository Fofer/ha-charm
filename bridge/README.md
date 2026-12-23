# CHaRM Remote Bridge 0.1.5 for TiVo VOX and LUX

Use a full-size TiVo Bluetooth remote with Apple TV or Android TV through [CHaRM for Home Assistant](https://github.com/srhunt-cyber/ha-charm). This standalone Linux service reads paired VOX (S6V) and backlit LUX (S6V-BL) buttons and sends them to MQTT. CHaRM chooses the TV and actions. The bridge is a separate install from HACS.

**Use your TiVo peanut remote with Apple TV, with or without Channels DVR.** The TiVo button sends TV / Home. Navigation and playback have separate buttons. Assign volume to your receiver or TV in CHaRM. Guide, Watch LIVE and numeric tuning use Channels. If you don't use Channels, you can assign other actions to Guide and Live TV in the mapping editor.

**Hardware preview.** Tested with a Raspberry Pi 5, 64-bit Debian Trixie, BlueZ 5.82 and a TiVo S6V. Look for `TiVo_S6V_Remote` during pairing. A Zero 2 W also controlled an Apple TV over Wi-Fi. A Pi Zero 2 W with the backlit LUX (S6V-BL) passed a clean bridge reinstall, first-attempt Bluetooth pairing, input guard and vendor-button capture checks, MQTT connection and Android TV control. Both models advertise `TiVo_S6V_Remote`; their Bluetooth HID product IDs are `1204` (VOX) and `1206` (LUX). Other remote models remain unverified. You need a working CHaRM room, the Home Assistant MQTT integration, a shared broker and a Linux host with Bluetooth, systemd and udev. The installer uses Debian packages.

> **Do not press the remote's Power button before checking protection.** Linux can treat it as a request to shut down the host. Keep both supplied udev rules installed.

## Raspberry Pi Zero 2 W quick start

**Verified in a family room.** A Zero 2 W running Raspberry Pi OS Lite (64-bit) used Wi-Fi, a local broker hostname and an S6V to control an Apple TV through CHaRM. That test used the 0.1.3 service with the 0.1.4 pairing preview and manual Bluetooth setup. Version 0.1.4 includes those pairing changes and automates the Bluetooth steps. Bridge 0.1.5 retains the same pairing logic, adds LUX raw HID support and warns about nearby TiVo DVRs. The LUX clean reinstall reused the existing OS and dependency packages; it was not a fresh OS image.

Use this path for a fresh Pi. If you already have a working Linux host, skip to [Install the bridge](#install-the-bridge). For another room, reuse your Home Assistant instance, MQTT broker and CHaRM installation. Each Pi needs its own hostname and bridge ID. Leave the existing bridge and remotes alone. The optional Android monitoring helper can stay on one host for the household.

### Prepare the card

1. Verify that your TV works in CHaRM and that the panel has **Physical remotes**. See [Install the bridge](#install-the-bridge) for the preview version.
2. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), select **Raspberry Pi Zero 2 W** and **Raspberry Pi OS Lite (64-bit)** based on Debian Trixie. Verify the target card before writing. Writing erases it.
3. Choose a unique hostname such as `charm-family`, set your username and login credentials, configure your region and 2.4 GHz Wi-Fi, and enable SSH. Raspberry Pi Connect is optional.
4. Write and verify the card. Insert it with the Pi unplugged, then connect power to **PWR IN**. Allow several minutes for first boot. From your computer, replace the example username and hostname in `ssh youruser@charm-family.local`. If SSH initially refuses the connection, let first boot finish and check SSH is enabled.

## Install the bridge

Start with a working CHaRM room. [CHaRM 0.3.0](https://github.com/srhunt-cyber/ha-charm/releases/tag/v0.3.0) adds **Physical remotes** to the CHaRM panel. Test the room from your phone first.

On a fresh Pi, leave the remote unpaired until setup completes. On a shared host, let other users know that Bluetooth may briefly disconnect. Remove one battery from any S6V already connected to this host and wait for disconnect before a full install. For a working bridge, use [Upgrade](#upgrade) instead.

Review [install.sh](install.sh) and [bridge.py](bridge.py), then paste the block in your SSH session on the Pi.

```bash
(
set -e
cd "$HOME"
sudo apt-get update
sudo apt-get install -y git
git clone --depth 1 --branch main --sparse https://github.com/srhunt-cyber/ha-charm.git charm-bridge-source
cd charm-bridge-source
git sparse-checkout set bridge
cd bridge
sudo bash install.sh
charm-remote --version
)
```

The installer creates a dedicated service account, installs both input protection rules and enables the bridge at startup. MQTT starts disabled. Look for **Bluetooth powered on** and version **0.1.5**. Continue to [Pair a remote](#pair-a-remote).

## Upgrade

For a working 0.1.3 or 0.1.4 bridge, use the following from the Pi. This also works with the earlier detached Git checkout. It briefly restarts the bridge, keeps existing remote assignments and MQTT settings, and leaves Bluetooth running. No factory reset or pairing helper download is needed.

```bash
(
set -e
cd "$HOME/charm-bridge-source"
git fetch --depth 1 https://github.com/srhunt-cyber/ha-charm.git main
git checkout --detach FETCH_HEAD
cd bridge
sudo bash install.sh --upgrade
charm-remote --version
sudo journalctl -u charm-remote -n 15 --no-pager
)
```

If you used a different checkout location, adjust the first path. Verify both input guards and the current capture messages again after upgrading.

## BlueZ setup

A fresh installation automatically backs up the original `/etc/bluetooth/main.conf` to `main.conf.pre-charm` before changing it. It sets `ExchangeMTU = 64` under `[GATT]` and `AutoEnable = true` under `[Policy]`, enables Bluetooth at startup, clears the Bluetooth software block and checks controller power. These settings affect the host's Bluetooth adapter. The upgrade path leaves them unchanged.

### Check Bluetooth power

If setup stops at Bluetooth power, run the following on the Pi. The recovery command can restart Bluetooth when settings change. A running Bluetooth service can still have a blocked radio, as we saw on a fresh Zero 2 W.

```sh
rfkill list bluetooth
sudo charm-remote bluetooth
rfkill list bluetooth
bluetoothctl show | grep Powered
```

Confirm both blocks say **no** and power says **yes**. A hardware block needs separate attention. If power still fails, inspect `sudo journalctl -b -u bluetooth -n 25 --no-pager`. To undo configuration changes, verify the backup before restoring it and restarting Bluetooth.

## Pair a remote

### 1. Identify the new remote

> **Before pairing:** Temporarily unplug nearby TiVo DVRs (including EDGE, BOLT and Mini VOX) once it is safe to interrupt them. A powered TiVo may compete for the remote's Bluetooth connection. Standby may not be enough. Reconnect the DVRs after the remote is paired to CHaRM. This is a precaution: a LUX paired on the first attempt with the nearby EDGE unplugged and both ends cleared of their previous pairing.

On the Pi that will receive the buttons, run these commands as your usual SSH user. Note the addresses already registered. Leave working remotes paired. Wake only the new remote near the Pi.

```sh
charm-remote --version
sudo charm-remote status
bluetoothctl show | grep Powered
sudo grep -E '^\[GATT\]|^[[:space:]]*ExchangeMTU' /etc/bluetooth/main.conf
sudo charm-remote pair
```

Before following the pairing prompt, check the output above it. The expected starting state is `Powered: yes` and `ExchangeMTU = 64` under `[GATT]`. If either is missing, exit with Ctrl+C and see [BlueZ setup](#bluez-setup). Adding a remote does not require reinstalling the bridge, changing MQTT credentials or removing batteries from other remotes.

1. For a new remote, hold **TiVo + Back** until the indicator turns red, then release. Select it promptly while amber flashes. For a remote already paired to this Pi, tap **2** instead.
2. **Check the address.** The picker includes cached devices. If only the old address appears, type `r` and press Enter to refresh. If the only entry is the intended remote, press Enter to select it. With multiple entries, paste the new address including colons. A blank line refreshes a multi-device list.
3. Approve only a matching request for your own remote. The bridge reuses an existing bond when possible, requests trust and connection, saves the address, then restarts the bridge service. Expect a short interruption for the other remotes on this Pi.
4. Record the physical remote label, bridge ID, Bluetooth address, intended room and target player. Label identical remotes before moving them to their rooms. Use the topic identity below to confirm which one you are holding.

For a known address, substitute its actual value for the example and skip the picker.

```sh
sudo charm-remote pair AA:BB:CC:DD:EE:FF
```

### If the pairing agent times out

A timeout after the address appears can leave a Bluetooth bond even if the bridge has yet to register the remote. Check before erasing anything. Replace the example address with the new remote's address.

```bash
bluetoothctl info AA:BB:CC:DD:EE:FF
sudo charm-remote status
```

- If already paired, tap **2** and use `sudo charm-remote pair AA:BB:CC:DD:EE:FF` to reuse the bond if the bridge has not registered it.
- Otherwise, keep the remote close to the Pi. Temporarily unplug nearby TiVo DVRs when safe, rather than relying on standby or leaving their pairing screens. Run the same address-specific command, then immediately hold **TiVo + Back** until red and release. This avoids waiting at the picker during the roughly 30-second pairing window. The bridge must still discover the remote.
- If the attempt times out again, check `sudo journalctl -u bluetooth --since "3 minutes ago" --no-pager` before resetting anything. A visible address alone does not prove a live connection.

#### Optional global reset for a reused TiVo VOX remote

Only reset a remote you intend to clear. This erases pairing, TV and receiver codes and programmed buttons. Because the sequence uses Power, first make sure this remote is disconnected from every Linux host. If you need to forget an old Pi bond, verify the target address, take a battery out, and run `bluetoothctl remove AA:BB:CC:DD:EE:FF` on that Pi only. Confirm the old host can no longer receive key presses before reinstalling the battery. Leave other remotes alone.

1. Cover the infrared emitter and point away from equipment.
2. Hold **TiVo + TV Power** until the indicator lights red, then release.
3. Press **Thumbs Down** three times, then **Enter** (bottom right). Watch for three red flashes.
4. Follow the pairing steps again. Reprogram TV and receiver codes if needed.

See [TiVo's pairing and global reset instructions](https://tivoidp.tivo.com/tivoCommunitySupport/articles/Knowledge/TiVo-Remotes-RF-Pairing-Instructions). These steps apply to the full-size VOX remote discussed here.

#### Zero 2 W pairing retry

Version 0.1.5 retains the pairing helper tested on the Zero. The command with an address skips the picker. Run it first, then hold **TiVo + Back** at the prompt if the remote is unpaired. A successful setup needs no further pairing.

### 2. Verify protection and capture

```sh
sudo charm-remote status
sudo journalctl -u charm-remote -n 25 --no-pager
```

For the **new address**, check all three conditions.

- `Paired`, `Trusted` and `Connected` say `yes`. Check for `Bonded: yes` where available.
- Two key inputs report `guard present, logind has no open handle`. The S6V exposed four input nodes in testing. Only the keypad and consumer control nodes delivered key events. Linux can renumber them on every connection.
- The current service instance logged `Captured` for both key inputs with the correct address. A saved Bluetooth bond or `registered 2` alone does not prove button delivery.

For the TiVo logo, Live TV and thumbs buttons, also look for `Captured vendor buttons` with the same address. The vendor rule alone only indicates that udev marked the device.

Stop button testing if an input is missing, refused or unprotected. See [Power protection](#power-protection). Do not add the service account to the general `input` group.

## Connect MQTT and assign a TV

Run `sudo charm-remote monitor` and tap **2**. Check for a button event, then use Ctrl+C to leave the log. To configure the broker, run `sudo charm-remote mqtt`. Use the same MQTT broker as Home Assistant.

| Prompt | What to enter |
| --- | --- |
| Broker | Your broker's hostname or IP address. A name like `broker.local` works if the Pi can resolve it. Leaving it blank asks you to confirm before disabling publishing. |
| Use encryption (TLS)? | TLS encrypts traffic between the bridge and broker. Choose **Y** if the broker uses encryption and the Pi trusts its certificate. Choose **n** only for an unencrypted listener on a trusted network. |
| Port | Use the broker's configured port. The defaults are 8883 with encryption and 1883 without it. |
| Username | Use your broker account. Leave blank only if your broker permits anonymous connections. |

Use a trusted broker and restrict each bridge account to its own topics. Anyone able to publish matching events can control the assigned room. Keep the credentials in `/etc/charm-remote/config.json` private.

Run `sudo journalctl -u charm-remote -n 15 --no-pager`. Look for `MQTT connection Success` after the latest service start. `MQTT enabled True` means the setting was saved. Confirm delivery with a fresh button press.

1. Check for live messages on `charm/bridge/+/remote/+/event` in Home Assistant. The discovery prefix is independent. Keep button events non-retained.
2. In the CHaRM panel as an administrator, open **Physical remotes → Add remote**. Tap **2** on the new remote during the 20-second listening window. Choose its TV, name it and select **Save remote**.
3. In Channels on Apple TV, tap Rewind or Fast Forward to skip. Hold either for 750 ms to scan. Release to stop. CHaRM uses the existing Apple TV Companion connection when available and falls back to one-second steps otherwise. Scanning stops automatically after 10 seconds if the release is lost. Release and hold again for another run. Adjust **Rewind and fast-forward hold (ms)** in each remote’s editor from 300 to 2000 ms. This uses the default button actions and requires a configured Channels client IP. No bridge update is needed.
4. Test arrows, OK, TiVo and Volume Down. If you use Channels, also test Guide and digits. Hold OK for at least half a second and release to send a held Select. In the mapping editor, choose **OK (hold)** to customize it while leaving Select at its default.
5. Once both inputs pass the power check, Power toggles the room. Unknown state sends Off. Choose **Room off** or **Ignore** if preferred.

Repeat pairing and assignment for additional remotes. Configure MQTT once per host. Install each bridge independently so it generates its own bridge ID. Removing a CHaRM assignment preserves Bluetooth pairing.

### Check automatic startup

After a planned reboot, let Wi-Fi reconnect, tap **2** and run `sudo charm-remote status` and `sudo journalctl -b -u charm-remote -n 20 --no-pager`. Check for both guards, capture messages, a new MQTT connection and a response from the assigned TV before trying Power. If Bluetooth is blocked, see [Check Bluetooth power](#check-bluetooth-power).

## Button map

The bridge sends the button names below. CHaRM supplies the defaults. Arrows and playback buttons work independently. The four vendor buttons use the raw HID interface.

| Control | Linux event | MQTT button | Action or suggested shortcut |
|---|---|---|---|
| Up | 103 KEY_UP | `up` | Navigate up |
| Down | 108 KEY_DOWN | `down` | Navigate down |
| Left | 105 KEY_LEFT | `left` | Navigate left |
| Right | 106 KEY_RIGHT | `right` | Navigate right |
| OK / Select | 353 KEY_SELECT | `select` | Confirm |
| Back / Escape | 1 KEY_ESC | `back` | Back or Menu |
| Play | 207 KEY_PLAY | `play` | Start or resume |
| Pause | 119 KEY_PAUSE | `pause` | Pause |
| Rewind | 168 KEY_REWIND | `rewind` | Rewind |
| Fast Forward | 208 KEY_FASTFORWARD | `fast_forward` | Fast forward |
| Replay | 165 KEY_PREVIOUSSONG | `previous` | Skip back |
| Advance | 163 KEY_NEXTSONG | `next` | Skip ahead |
| Slow | 409 KEY_SLOW | `slow` | Slow playback if supported |
| Record | 167 KEY_RECORD | `record` | Reserved |

### Tuning, audio and shortcuts

| Control | Linux event | MQTT button | Action or suggested shortcut |
|---|---|---|---|
| Digits 1 through 9 | 2 through 10, KEY_1 through KEY_9 | `1` through `9` | Append one digit |
| Zero | 11 KEY_0 | `0` | Append zero |
| Guide | 362 KEY_PROGRAM | `guide` | Open Channels guide |
| Enter / Last | 405 KEY_LAST | `last` | Confirm pending digits |
| Channel up | 402 KEY_CHANNELUP | `channel_up` | Next channel |
| Channel down | 403 KEY_CHANNELDOWN | `channel_down` | Previous channel in lineup |
| Volume up | 115 KEY_VOLUMEUP | `volume_up` | Room audio volume up |
| Volume down | 114 KEY_VOLUMEDOWN | `volume_down` | Room audio volume down |
| Mute | 113 KEY_MUTE | `mute` | Room audio mute |
| Yellow | 400 KEY_YELLOW | `yellow` | Assign favorite |
| Blue | 401 KEY_BLUE | `blue` | Assign favorite |
| Red | 398 KEY_RED | `red` | Assign favorite |
| Green | 399 KEY_GREEN | `green` | Assign favorite |
| Video next | 241 KEY_VIDEO_NEXT | `video_next` | Confirm physical label first |
| Info | 130 KEY_PROPS | `properties` | Custom action |
| Power | 116 KEY_POWER | `power` | Toggle after guard check |
| Exit | 375 | `key_375` | Back |
| Clear | 111 | `key_111` | Clear digits |
| Netflix | 240 | `scan_000c01c8` | Custom action |
| Skip | 240 | `scan_000c00ce` | Advance |
| TiVo | HID 11 3d | `tivo` | TV / Home |
| Live TV | HID 11 3e | `live_tv` | Watch live TV |
| Thumbs Up | HID 11 42 | `thumbs_up` | Favorite |
| Thumbs Down | HID 11 41 | `thumbs_down` | Assign favorite |

## Troubleshooting

- **Connected but no keys** — Verify the active GATT MTU is 64, reconnect and check the two captured input nodes. A Bluetooth bond alone does not establish button delivery.
- **TiVo, Live TV or thumbs missing** — Check for a captured vendor device in the log and verify both supplied rules are installed.
- **No response in CHaRM** — Check the broker connection, assigned room and installed version. End any active learning session.
- **Power warning** — Stop testing Power. Disconnect the remote, verify both udev rules and reconnect. Avoid granting access to unrelated input devices.

### Power protection

[69-charm-remote.rules](69-charm-remote.rules) clears `ID_INPUT_KEY` and `ID_INPUT_SWITCH` before Debian's `70-power-switch.rules` runs. [99-charm-remote.rules](99-charm-remote.rules) sets the bridge marker, ignores the device in libinput, removes the power tag and pins ownership to `root:charm-remote` with mode `0640`. The rules apply to Bluetooth inputs whose names start with `TiVo_S6V_Remote`, even before registration. The service opens only registered key nodes and requests an exclusive grab. The Pi's physical button stays outside the match.

The first installation also has `69-charm-s6v.rules` and `99-zz-charm-s6v.rules` matching one specific address. Those files cover only that remote. Do not copy its address onto a second receiver or assume the first remote proves coverage for a second one.

For a warning, keep hands off Power. With the remote connected, inspect only S6V nodes and the latest service messages. No event numbers are hardcoded.

```bash
(
  sudo charm-remote status
  for d in /sys/class/input/event*/device; do
    grep -qs '^TiVo_S6V_Remote' "$d/name" || continue
    node="/dev/input/$(basename "$(dirname "$d")")"
    cat "$d/name" "$d/uniq"
    ls -l "$node"
    sudo udevadm info -q property -n "$node" |
      grep -E '^(CHARM_REMOTE|LIBINPUT_IGNORE_DEVICE|ID_INPUT_KEY|ID_INPUT_SWITCH|TAGS|CURRENT_TAGS)='
  done
  sudo journalctl -u charm-remote -n 25 --no-pager
)
```

Expect `CHARM_REMOTE=1`, no `power-switch` in either tag list, and no logind handle on either key node. If protection is missing, remove the battery, wait for disconnection and verify that both numbered rules were installed. Reinstall from a reviewed checkout if necessary. Reconnect after reloading rules, since a reload alone may leave old input handles open. Do not disable system-wide power handling or test Power to diagnose this. Other input handlers may also react on desktop systems.

## Service and tests

The installer enables automatic startup. Check `systemctl is-enabled charm-remote` and `systemctl is-active charm-remote`. Use `sudo charm-remote monitor` for live events. Logs may contain device addresses and button presses. Redact those details before sharing.

Run `python3 -m unittest discover -s tests` from this folder with pexpect and paho-mqtt 2.x. To include the MQTT test, start an isolated local broker listening on 127.0.0.1 port 34883 and set `BRIDGE_TEST_BROKER=1`. Tests use simulated inputs.
