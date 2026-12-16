# CHaRM Remote Bridge 0.1.3 for TiVo VOX S6V

Use a full-size TiVo Bluetooth remote with Apple TV or Android TV through [CHaRM for Home Assistant](https://github.com/srhunt-cyber/ha-charm). This standalone Linux service reads paired S6V buttons and sends them to MQTT. CHaRM chooses the TV and actions. The bridge is a separate install from HACS.

**Use your TiVo peanut remote with Apple TV, with or without Channels DVR.** The TiVo button sends TV / Home. Navigation and playback have separate buttons. Assign volume to your receiver or TV in CHaRM. Guide, Watch LIVE and numeric tuning use Channels. If you don't use Channels, you can assign other actions to Guide and Live TV in the mapping editor.

**Hardware preview.** Tested with a Raspberry Pi 5, 64-bit Debian Trixie, BlueZ 5.82 and a TiVo S6V. Look for `TiVo_S6V_Remote` during pairing. Other TiVo remotes and Pi models are unverified. You need a working CHaRM room, the Home Assistant MQTT integration, a shared broker and a Linux host with Bluetooth, systemd and udev. The installer uses Debian packages.

> **Do not press the remote's Power button before checking protection.** Linux can treat it as a request to shut down the host. Keep both supplied udev rules installed.

## Raspberry Pi Zero 2 W quick start

**Testing in progress.** On a Zero 2 W, the bridge service started and Bluetooth powered on after clearing the software block and restarting Bluetooth with `ExchangeMTU = 64`. After the initial 0.1.3 pairing attempt timed out, the [pairing preview](#zero-2-w-pairing-retry) paired a reset S6V on the Zero 2 W. The remote connected, bonded and was trusted. Both input guards passed and the vendor rule was present. The installed 0.1.3 service captured both input devices and the vendor interface. Local monitoring confirmed Play, digits 1–3, Guide, TiVo, both thumbs and OK. The bridge connected to the MQTT broker using a local hostname. Event delivery to Home Assistant, TV control and reboot recovery on this model still need verification.

Use this path for a fresh Pi. If you already have a working Linux host, skip to [Install the bridge](#install-the-bridge). For another room, reuse your Home Assistant instance, MQTT broker and CHaRM installation. Each Pi needs its own hostname and bridge ID. Leave the existing bridge and remotes alone. The optional Android monitoring helper can stay on one host for the household.

### Prepare the card

1. Verify that your TV works in CHaRM and that the panel has **Physical remotes**. See [Install the bridge](#install-the-bridge) for the preview version.
2. In [Raspberry Pi Imager](https://www.raspberrypi.com/software/), select **Raspberry Pi Zero 2 W** and **Raspberry Pi OS Lite (64-bit)** based on Debian Trixie. Verify the target card before writing. Writing erases it.
3. Choose a unique hostname such as `charm-family`, set your username and login credentials, configure your region and 2.4 GHz Wi-Fi, and enable SSH. Raspberry Pi Connect is optional.
4. Write and verify the card. Insert it with the Pi unplugged, then connect power to **PWR IN**. Allow several minutes for first boot. From your computer, replace the example username and hostname in `ssh youruser@charm-family.local`. If SSH initially refuses the connection, let first boot finish and check SSH is enabled.

### Install on the new Pi

Keep the new remote unpaired for now. This block uses the public [0.1.3 installer](https://github.com/srhunt-cyber/ha-charm/blob/b1d1b9b15271ab785f5b079041267443ec44a2c5/bridge/install.sh). It backs up the Bluetooth configuration, sets the adapter-wide MTU and briefly interrupts Bluetooth. Wait until the controller check below before following the installer's pairing prompt.

```bash
(
set -e
hostname
test "$(getconf LONG_BIT)" = 64
free -h
vcgencmd get_throttled
sudo apt-get update
sudo apt-get install -y git
cd "$HOME"
git init charm-bridge-source
cd charm-bridge-source
git fetch --depth 1 https://github.com/srhunt-cyber/ha-charm.git b1d1b9b15271ab785f5b079041267443ec44a2c5
git checkout --detach FETCH_HEAD
cd bridge
sudo bash install.sh
CFG=/etc/bluetooth/main.conf
sudo grep -qx '\[GATT\]' "$CFG" || { echo "Missing GATT section"; exit 1; }
sudo cp -an "$CFG" "$CFG.pre-charm"
sudo sed -i -e '/^[[:space:]]*ExchangeMTU[[:space:]]*=/d' -e '/^\[GATT\]/a ExchangeMTU = 64' "$CFG"
sudo systemctl enable bluetooth
sudo systemctl restart bluetooth
)
```

### Check Bluetooth power

On our fresh Zero 2 W, `bluetooth.service` was active while `rfkill list bluetooth` showed `Soft blocked: yes` and `Hard blocked: no`. The block below clears that software block with `sudo rfkill unblock bluetooth`. Let it finish. Check the **second** `rfkill` reading for `Soft blocked: no` and confirm `Powered: yes` before pairing.

If the installer succeeded and you saw `Failed to set power on: org.bluez.Error.Failed`, start here. There is no need to reinstall. A running bridge does not establish that the Bluetooth radio is ready.

```bash
(
sudo -v || exit 1
charm-remote --version
systemctl is-enabled charm-remote
systemctl is-active charm-remote bluetooth
sudo grep -E '^\[GATT\]|^[[:space:]]*ExchangeMTU' /etc/bluetooth/main.conf
rfkill list bluetooth
sudo rfkill unblock bluetooth
for attempt in 1 2 3 4 5; do
    if timeout 5 bluetoothctl show | grep -q 'Powered: yes'; then break; fi
    echo "Bluetooth power attempt $attempt"
    sudo timeout 5 bluetoothctl power on
    sleep 3
done
rfkill list bluetooth
timeout 5 bluetoothctl show | grep -E 'Controller|Powered|PowerState'
sudo charm-remote status
if ! timeout 5 bluetoothctl show | grep -q 'Powered: yes'; then
    echo "Stop before pairing"
    sudo journalctl -b -u bluetooth -u hciuart -n 25 --no-pager
    sudo dmesg | grep -Ei 'bluetooth|hci0|under.voltage' | tail -20
fi
)
```

Check for `Powered: yes`, `ExchangeMTU = 64` under `[GATT]`, and an enabled, active bridge. MQTT starts disabled. If the controller stays off, keep the logs for troubleshooting. If all checks pass, go directly to [Pair a remote](#pair-a-remote), verify protection on both inputs and then [connect MQTT and assign a TV](#connect-mqtt-and-assign-a-tv). After a reboot, recheck capture and power protection with the remote awake.

## Install the bridge

1. Install [CHaRM v0.3.0a5](https://github.com/srhunt-cyber/ha-charm/releases/tag/v0.3.0a5) from the HACS version picker with prereleases enabled. Restart Home Assistant, refresh the panel and test the room from your phone.
2. Remove one battery from each S6V paired to this host and wait for the remotes to disconnect. The installer checks for active devices.
3. On the Linux host, run the following in a new checkout. Review [install.sh](install.sh) before running it as root. It installs dependencies, creates a dedicated service account, installs input protection and starts the service with MQTT disabled on a fresh install.

```sh
git clone --depth 1 --branch main --sparse https://github.com/srhunt-cyber/ha-charm.git charm-bridge-source
cd charm-bridge-source
git sparse-checkout set bridge
cd bridge
sudo bash install.sh
charm-remote --version
```

## BlueZ setup

Check `/etc/bluetooth/main.conf`. Skip this change on an already configured host. On a fresh host back up the file and edit the **existing** `[GATT]` section. Keep only one active `ExchangeMTU` entry. A line beginning with `#` is a comment.

```sh
sudo cp -an /etc/bluetooth/main.conf /etc/bluetooth/main.conf.pre-tivo
sudoedit /etc/bluetooth/main.conf
```

```ini
[GATT]
ExchangeMTU = 64
```

This applies to the entire Bluetooth adapter. Schedule the interruption before restarting Bluetooth. Check that the controller powers up before pairing.

```sh
sudo systemctl restart bluetooth
sudo bluetoothctl power on
bluetoothctl show | grep Powered
```

Reinsert the battery, pair the first remote below and test the local monitor before enabling MQTT. To roll back an incompatible Bluetooth change, first verify the backup is the intended original, restore it and restart Bluetooth.

## Pair a remote

### 1. Identify the new remote

On the Pi that will receive the buttons, run these commands as your usual SSH user. Note the addresses already registered. Leave working remotes paired. Wake only the new remote near the Pi.

```sh
charm-remote --version
sudo charm-remote status
bluetoothctl show | grep Powered
sudo grep -E '^\[GATT\]|^[[:space:]]*ExchangeMTU' /etc/bluetooth/main.conf
sudo charm-remote pair
```

Before following the pairing prompt, check the output above it. The expected starting state is `Powered: yes` and `ExchangeMTU = 64` under `[GATT]`. If either is missing, exit with Ctrl+C and see [BlueZ setup](#bluez-setup). Adding a remote does not require reinstalling the bridge, changing MQTT credentials or removing batteries from other remotes.

1. While the scan runs, tap **2**. If the LED stays red or the remote was previously paired elsewhere, hold **TiVo + Back** together until the LED flashes amber slowly, then release both buttons. On our S6V this restored Bluetooth advertising. Powering down the old TiVo alone did not fix it.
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
- Otherwise, keep the remote close to the Pi. Leave nearby DVRs out of their pairing screens. Hold **TiVo + Back** until the light turns red, then release. Run the same address-specific command as soon as amber starts flashing. This avoids waiting at the picker during the roughly 30-second pairing window. The bridge must still discover the remote.
- If the attempt times out again, check `sudo journalctl -u bluetooth --since "3 minutes ago" --no-pager` before resetting anything. A visible address alone does not prove a live connection.

#### Optional global reset for a reused TiVo VOX remote

Only reset a remote you intend to clear. This erases pairing, TV and receiver codes and programmed buttons. Because the sequence uses Power, first make sure this remote is disconnected from every Linux host. If you need to forget an old Pi bond, verify the target address, take a battery out, and run `bluetoothctl remove AA:BB:CC:DD:EE:FF` on that Pi only. Confirm the old host can no longer receive key presses before reinstalling the battery. Leave other remotes alone.

1. Cover the infrared emitter and point away from equipment.
2. Hold **TiVo + TV Power** until the indicator lights red, then release.
3. Press **Thumbs Down** three times, then **Enter** (bottom right). Watch for three red flashes.
4. Follow the pairing steps again. Reprogram TV and receiver codes if needed.

See [TiVo's pairing and global reset instructions](https://tivoidp.tivo.com/tivoCommunitySupport/articles/Knowledge/TiVo-Remotes-RF-Pairing-Instructions). These steps apply to the full-size VOX remote discussed here.

#### Zero 2 W pairing retry

If 0.1.3 timed out, the following optional [0.1.4rc1 pairing helper](https://github.com/srhunt-cyber/ha-charm/blob/ce3b399831082a0e7db1f1faee8ee20ecb6d0839/bridge/bridge.py) worked in one Zero 2 W test. Try it before erasing the remote. It uses the existing bridge configuration and restarts the service after registration. It leaves the installed 0.1.3 executable in place. Skip this if pairing already succeeded.

Run on the Pi with the existing public checkout. Replace the sample address with the one shown during discovery. Start the command first, then follow its prompt.

```bash
(
set -e
cd "$HOME/charm-bridge-source"
git fetch --depth 1 https://github.com/srhunt-cyber/ha-charm.git ce3b399831082a0e7db1f1faee8ee20ecb6d0839
git show FETCH_HEAD:bridge/bridge.py > "$HOME/charm-pair-test.py"
python3 "$HOME/charm-pair-test.py" --version
sudo python3 "$HOME/charm-pair-test.py" pair AA:BB:CC:DD:EE:FF
)
```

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
| MQTT host | Your broker's hostname or IP address. A name like `broker.local` works if the Pi can resolve it. Leaving this blank disables publishing. |
| TLS with system CA | TLS encrypts traffic between the bridge and broker. Choose **Y** if the broker uses encryption and the Pi trusts its certificate. Choose **n** only for an unencrypted listener on a trusted network. |
| Port | Use the broker's configured port. The defaults are 8883 with encryption and 1883 without it. |
| Username | Use your broker account. Leave blank only if your broker permits anonymous connections. |

Use a trusted broker and restrict each bridge account to its own topics. Anyone able to publish matching events can control the assigned room. Keep the credentials in `/etc/charm-remote/config.json` private.

Run `sudo journalctl -u charm-remote -n 15 --no-pager`. Look for `MQTT connection Success` after the latest service start. `MQTT enabled True` means the setting was saved. Confirm delivery with a fresh button press.

1. Check for live messages on `charm/bridge/+/remote/+/event` in Home Assistant. The discovery prefix is independent. Keep button events non-retained.
2. In the CHaRM panel as an administrator, open **Physical remotes → Add remote**. Tap **2** on the new remote during the 20-second listening window. Choose its TV, name it and select **Save remote**.
3. Test arrows, OK, TiVo and Volume Down. If you use Channels, also test Guide and digits. Hold OK for at least half a second and release to send a held Select. In the mapping editor, choose **OK (hold)** to customize it while leaving Select at its default.
4. Once both inputs pass the power check, Power toggles the room. Unknown state sends Off. Choose **Room off** or **Ignore** if preferred.

Repeat pairing and assignment for additional remotes. Configure MQTT once per host. Install each bridge independently so it generates its own bridge ID. Removing a CHaRM assignment preserves Bluetooth pairing.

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
- **No response in CHaRM** — Check the broker connection, assigned room and prerelease version. End any active learning session.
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
