# CHaRM — Complete installation and reference guide

New to CHaRM? [Start with the project overview](README.md). This guide covers installation, optional components, configuration, hardware notes and troubleshooting in detail.

<img src="charm-logo.png" alt="CHaRM logo" width="116" align="right">

**CHaRM (Channels Home Automation Remote Manager)** is an open-source, whole-home TV remote for Home Assistant. Control Apple TV, Android TV and Google TV from one dashboard, with live channel tuning, shared favorites, room-aware Alexa voice commands, power, volume and playback controls. **Channels DVR is optional.** Configure each room once, then control it from your phone, Home Assistant automations or a [TiVo VOX Bluetooth remote](#use-a-tivo-remote-with-apple-tv-with-or-without-channels-dvr).

Use CHaRM as a universal TV remote, a dedicated remote control for each room, or a TiVo replacement alongside Channels DVR. The optional Raspberry Pi remote bridge supports the full-size TiVo VOX (S6V) and backlit TiVo LUX (S6V-BL) peanut remotes, including numeric channel entry and on-screen channel numbers in Channels on Apple TV. No TiVo DVR is required.

[![GitHub release](https://img.shields.io/github/v/release/srhunt-cyber/ha-charm)](https://github.com/srhunt-cyber/ha-charm/releases) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://www.hacs.xyz/)

[Complete installation guide](#complete-installation-guide--start-here) · [Install with HACS](#install-with-hacs) · [See the remote](#screenshots) · [Set up Alexa](docs/ALEXA_MIGRATION.md) · [TiVo remote setup](#use-a-tivo-remote-with-apple-tv-with-or-without-channels-dvr)

## Common questions

### Looking for a TiVo replacement?

Channels DVR, a supported streaming device and CHaRM can form a modern alternative to a TiVo DVR and TiVo Mini setup. Channels DVR supplies live TV, recordings and its own guide; CHaRM provides a unified remote, familiar channel numbers, shared favorites, TV/receiver controls and optional TiVo VOX and LUX remote support. CHaRM itself is not a DVR and does not provide TV channels or subscriptions. [Start with the installation guide](#complete-installation-guide--start-here).

### Is there a Channels DVR Home Assistant (HA) integration?

Yes. CHaRM is an unofficial custom Home Assistant integration available through HACS. It adds a whole-home Channels DVR remote dashboard, guide and live channel tuning, channel favorites, room-aware Alexa commands and support for other installed streaming apps. It is separate from the built-in [Home Assistant Channels integration](https://www.home-assistant.io/integrations/channels/). CHaRM also works without Channels DVR. [Install with HACS](#install-with-hacs).

### Can I use a TiVo peanut remote with Apple TV 4K?

Yes, the supported full-size TiVo VOX (S6V) and backlit LUX (S6V-BL) peanut remotes can control Apple TV through CHaRM and the optional Bluetooth remote bridge on a Raspberry Pi or compatible Linux host. It does not need to pair directly to Apple TV, and a TiVo DVR is not required. With Channels DVR, its Guide, Live TV and number buttons can control Channels, including on-screen numeric channel entry and configurable timing. Other TiVo remote models are not yet verified. [See the TiVo peanut remote setup](#use-a-tivo-remote-with-apple-tv-with-or-without-channels-dvr).

## Complete installation guide — start here

New to CHaRM? Start with one TV. You can add the dashboard, voice control, physical remotes and Android monitoring in stages. **Do not buy a Raspberry Pi just to use the CHaRM dashboard.** The Pi is for the optional Linux helpers, not for the normal Home Assistant integration.

### 1. Decide which components you need

| What you want | Install these components | Raspberry Pi or MQTT needed? |
| --- | --- | --- |
| Phone/tablet dashboard, room-specific TV controls, channel favorites and sleep timers | CHaRM in Home Assistant and the relevant TV integrations | No |
| Room-aware Alexa or Home Assistant automations | CHaRM; optional Alexa integration and routines for voice control | No |
| Live channels, guide and numeric tuning | CHaRM + your existing Channels DVR server and its client app | No for the dashboard |
| Full-size TiVo VOX S6V or LUX S6V-BL Bluetooth remote | CHaRM + CHaRM Remote Bridge on Bluetooth-capable Linux + MQTT | A Linux host with Bluetooth and MQTT |
| Extra Android Channels playback, storage, accessibility or recovery monitoring | Separate Channels Android MQTT companion on Linux + MQTT | One Linux host and MQTT, no Bluetooth required |

**One household, one broker.** The first helper Pi can host both independent Linux services. It can also host a standalone MQTT broker if you do not have one elsewhere. A Pi 4 or Pi 5 is a sensible starting choice for combined services; a Pi Zero 2 W is a tested low-cost Bluetooth bridge option. Running both helpers together on a Zero 2 W has not been specifically verified. A Linux PC, VM (with Bluetooth passed through for the remote bridge), or an existing suitable host can also work. Android monitoring does not need a separate Pi for each streamer.

```text
Home Assistant server
  CHaRM + TV integrations + MQTT integration (if using helpers)
  Mosquitto broker (optional: when installed here)
            | local network / MQTT |
First helper Pi (Raspberry Pi OS Lite / Debian Linux)
  CHaRM Remote Bridge  -- Bluetooth --> TiVo VOX or LUX remote(s)
  Channels Android MQTT -- LAN -------> all monitored Android clients
  Mosquitto broker (alternative: only if no existing broker)
            |
Additional Pi Zero 2 W bridges, only where Bluetooth coverage needs extending
```

**Channels DVR** is an optional separate TV server (with its own subscription and sources). CHaRM controls the client apps; it does not install the DVR or supply TV channels. If you need it, start with [Channels' DVR setup guide](https://getchannels.com/dvr/). The Home Assistant server and the Channels DVR server may be separate machines. They do not need to move to the helper Pi. If you already run Home Assistant OS on a Pi, do not run the Debian helper installers inside that appliance or its terminal app: use a separate Linux host for the helpers. Advanced users may run Home Assistant Container and the Linux services on the same general-purpose Linux host, subject to resources, Bluetooth access and network configuration.

### 2. Install CHaRM and test one television

1. Have a working [Home Assistant installation](https://www.home-assistant.io/installation/) and [HACS](https://www.hacs.xyz/docs/use/download/download/). Back up Home Assistant first.
2. In Home Assistant add and test the streamer integration: [Apple TV](https://www.home-assistant.io/integrations/apple_tv/) or [Android TV Remote](https://www.home-assistant.io/integrations/androidtv_remote/). For Android/Google TV also configure the separate [Android Debug Bridge launcher](docs/ANDROID_TV_SETUP.md). Add your TV and receiver entities if you need separate power/volume control.
3. [Install CHaRM through HACS](#install-with-hacs): add this repository as a custom Integration repository, download the latest stable release, restart Home Assistant Core and add the CHaRM integration. Create Household settings first, then add your first television. See the [first-room walkthrough](docs/ALPHA_INSTALL.md) and [prerequisites](docs/PREREQUISITES.md).
4. From the CHaRM sidebar, test navigation, power and volume. If you use Channels, configure the DVR address, install/sign in to its client app and enter the streaming device's local Channels client address when applicable. Test tuning a favorite and opening Guide. You can stop here if you do not need physical remotes or additional Android monitoring.

### 3. Set up MQTT once (only for the optional helpers)

MQTT is a lightweight messaging protocol. The broker receives messages from the Linux helpers; the MQTT integration in Home Assistant subscribes to the same broker. **The integration is not itself a broker.** Do not create a second broker if one already works in your home.

**Option A — Home Assistant OS (recommended for a new HA OS installation):**

1. In Home Assistant, open **Settings → Apps → Install app** (older versions call this Add-ons / Add-on Store), locate **Mosquitto broker**, install and start it. Enable automatic start at boot; inspect its log for successful startup. See the [official Mosquitto app instructions](https://github.com/home-assistant/app-mosquitto/blob/main/mosquitto/DOCS.md).
2. Under **Settings → People → Users**, create dedicated, non-admin MQTT login credentials for the helpers. Enable Advanced Mode in your profile if the Users view is hidden. Do not use the reserved names `homeassistant` or `addons`, and do not use your administrator login. Use separate credentials for each helper where practical.
3. Under **Settings → Devices & services**, configure the discovered MQTT integration, or add MQTT if it is not discovered. Accept the broker app's internal default connection settings when offered; consult the [official MQTT setup guide](https://www.home-assistant.io/integrations/mqtt/).
4. From the Pi, use the **Home Assistant server's LAN hostname or IP address**, not `localhost`, the web URL/port 8123, or the internal `core-mosquitto` hostname. The broker normally listens on TCP 1883 for authenticated plaintext MQTT; use your configured TLS listener/port and trusted CA if available. Keep plaintext traffic only on a trusted LAN. Do not expose MQTT to the Internet.

**Option B — use an existing external broker:** Reuse its LAN hostname, port, TLS settings and dedicated MQTT credentials. Configure Home Assistant's MQTT integration to connect to that same broker. Do not reconfigure a working MQTT integration or overwrite an existing broker's credentials, ACLs or discovery settings just to add CHaRM.

**Option C — Home Assistant Container or a standalone broker on the first Pi:** The HA OS app is not available in a plain Home Assistant Container installation. Use an existing authenticated broker or install Mosquitto on an always-on Debian/Raspberry Pi OS Linux host (the first helper Pi can do this).

<details>
<summary>Fresh standalone Mosquitto broker on Debian / Raspberry Pi OS</summary>

These steps are for a new broker on a trusted LAN, not for replacing an existing configuration. If you already have a broker, use Option B. Prepare the Pi using step 4 first. Reserve a stable LAN address on your router. SSH to the Pi and run:

```bash
sudo apt-get update
sudo apt-get install -y mosquitto mosquitto-clients
```

Create a fresh password file only if it does not already exist. The command will prompt privately; use unique strong passwords. **The -c flag overwrites an existing file.** On an existing broker, follow its account management instructions instead.

```bash
sudo mosquitto_passwd -c /etc/mosquitto/charm-passwd charm-ha
sudo mosquitto_passwd /etc/mosquitto/charm-passwd charm-remote
sudo mosquitto_passwd /etc/mosquitto/charm-passwd charm-android
sudo chown root:mosquitto /etc/mosquitto/charm-passwd
sudo chmod 640 /etc/mosquitto/charm-passwd
sudoedit /etc/mosquitto/conf.d/charm-local.conf
```

In the new config file, insert the following, replacing `192.0.2.10` with the actual Pi LAN address. The example is a documentation-only address, not a working hostname. This is a password-authenticated LAN listener for the Debian Mosquitto 2.0 configuration format; check [Mosquitto configuration documentation](https://mosquitto.org/man/mosquitto-conf-5.html) for your installed version. Limit access to trusted devices with network/firewall rules and topic ACLs appropriate to your setup; authentication alone does not limit which topics an authenticated account can publish.

```conf
listener 1883 192.0.2.10
allow_anonymous false
password_file /etc/mosquitto/charm-passwd
```

```bash
sudo systemctl enable mosquitto
sudo systemctl restart mosquitto
sudo systemctl status mosquitto --no-pager
sudo journalctl -u mosquitto -n 25 --no-pager
```

Configure Home Assistant's MQTT integration with the Pi's LAN IP, port 1883 and `charm-ha` credentials. Use the respective helper accounts for the two services below. If both helpers run locally on this same Pi, use the broker's LAN IP too, since this example listens only on that LAN address. For untrusted networks use verified TLS instead, following [Mosquitto's TLS documentation](https://mosquitto.org/man/mosquitto-tls-7.html). Never forward broker or Android ADB ports to the Internet. This is a suggested fresh-broker setup; it has not been tested end-to-end on all Pi models.

</details>

**Checkpoint:** In Home Assistant, open the MQTT integration's configuration / topic listener. Listen to `charm/setup/test`, publish a test message to that same topic using the MQTT integration's publish tool, and confirm it is received. This confirms the HA-to-broker path, not the Pi's remote connection. The helpers' connection checks below confirm that path. Keep discovery enabled for the Android companion; its discovery prefix must match Home Assistant (usually `homeassistant`).

### 4. Prepare your first helper Raspberry Pi

For a new Pi, you need a Pi with suitable Bluetooth if using physical remotes, a compatible power supply, microSD card (32 GB is a reasonable starting size) and network access. A Pi 4/5 may use Ethernet; the Zero 2 W can use 2.4 GHz Wi-Fi. Use [Raspberry Pi Imager](https://www.raspberrypi.com/software/) to write **Raspberry Pi OS Lite (64-bit)**, choose a unique hostname such as `charm-bridge1`, configure username/password or SSH key, network and SSH. Writing the card erases it, so verify the target. Boot and allow the first boot to finish. From a computer on the same LAN, open Terminal and connect (replace the username/hostname):

```bash
ssh youruser@charm-bridge1.local
```

Reserve the Pi's LAN IP in your router, keep it powered, and record its hostname. If `.local` does not resolve, use that IP instead. All shell commands for the helpers are run over SSH **on this Pi's Linux OS**, not in Home Assistant. Follow only the helper steps you need. If using standalone Mosquitto on this Pi, complete MQTT Option C before installing the helpers.

### 5. Install the Bluetooth remote bridge (optional)

Use the [Remote Bridge install guide](bridge/README.md#install-the-bridge), which includes the exact installer commands, Bluetooth pairing and input power protection. The supported models are the full-size TiVo VOX (S6V) and backlit LUX (S6V-BL), not every TiVo remote. On a fresh Pi, install before pairing. Temporarily unplug nearby TiVo DVRs when safe so they cannot compete for the remote during Bluetooth pairing. Existing users should use the [upgrade path](bridge/README.md#upgrade).

For a fresh helper host, the documented installer is:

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

Review [install.sh](bridge/install.sh) before running it. If you already have that checkout or a running bridge, do not run this fresh install block again; use the upgrade instructions.

1. Confirm installation with `charm-remote --version` and `sudo charm-remote status`. Keep off the remote's Power button until both input guards pass; Linux can shut down the host without them.
2. Follow [Pair a remote](bridge/README.md#pair-a-remote) using `sudo charm-remote pair`. For an unpaired S6V, the pairing guide uses TiVo + Back. Verify the address belongs to your own remote. Test a digit in `sudo charm-remote monitor`, then exit with Ctrl+C.
3. Run `sudo charm-remote mqtt` and enter the broker host, appropriate port/TLS and dedicated username/password from step 3. Verify `sudo journalctl -u charm-remote -n 15 --no-pager` reports an MQTT connection.
4. In HA's MQTT topic listener, subscribe to `charm/bridge/+/remote/+/event`; tap **2** on the remote and confirm a fresh, non-retained message appears. In CHaRM as an administrator, open **Physical remotes → Add remote**, tap 2 during the 20-second window, select the television, name and save.
5. Test the arrows and Volume Down before Power. If using Channels, try Guide and digits. In the remote mapping editor, map an unused button (for example D for decimal) to **Channel decimal point**. Set **Seconds between digits** (default 2; use a longer delay for seniors). A local Channels client IP and foreground app are needed for the Apple TV numeric overlay. The notification expires on its own.

See [physical remote mappings](#physical-remotes-v030) and the [full bridge guide](bridge/README.md) for pairing issues, power guards and additional remotes. Once tested, reboot the Pi at a convenient time and repeat the non-power checks to make sure the service starts automatically.

### 6. Install Android Channels monitoring (optional, on the same first Pi)

**This is a separate companion, not required for normal CHaRM Android control or the physical remote bridge.** It is most useful if you have a Channels Android client and want extra now-playing, storage, button-detector or recovery information. It has been tested on TiVo Stream 4K; other Android/Google TV hardware and firmware are not verified. Apple TV does not use this helper.

1. Open [Channels Android MQTT — installation on Debian/Ubuntu](https://github.com/srhunt-cyber/tivo-channels-mqtt#install-on-debianubuntu). Follow the commands on the same Pi used in step 5, or another suitable Linux host. Its own service user, virtual environment and systemd unit are independent of the Bluetooth bridge. Do not install a second MQTT broker.
2. Configure `/etc/tivo-channels-mqtt/config.json` with the same MQTT broker's LAN address/port, correct TLS options and each Android Channels client's IP, with a unique device ID for each room. Match the HA discovery prefix. Set the state directory as directed by the companion guide. Put the credentials in `/etc/tivo-channels-mqtt/mqtt.env` (root-only); never commit or share the real file.
3. Start with playback monitoring only: set `adb_enabled` and `accessibility_watchdog` to false, `recovery.enabled` and `manual_control.enabled` to false, and each device's `recovery_enabled` and `button_detector_enabled` to false. Enable authorized ADB only later if you need its features. The Channels app must have been launched at least once; check its API on TCP 57000. ADB features require a compatible authorized network ADB setup on port 5555; do not expose it to the Internet.
4. Use the companion's config check and systemd install instructions, then inspect `sudo journalctl -u tivo-channels-mqtt -n 30 --no-pager`. Confirm the newly discovered playback entities in Home Assistant's MQTT integration. Test one Android client before adding the others. To add storage, accessibility or recovery later, follow the companion's [README](https://github.com/srhunt-cyber/tivo-channels-mqtt) and enable only the features you want; do not re-pair or reinstall a working bridge.

One companion instance can monitor multiple Android clients reachable over the LAN. If it runs on the first Pi, leave it there when you add Bluetooth-only Pi Zero 2 Ws elsewhere. Use distinct MQTT client IDs if running multiple independent companion instances; do not duplicate device IDs/topics. See [CHaRM's companion integration notes](docs/ANDROID_COMPANION.md) for what CHaRM displays.

### 7. Expand room by room

Add more TVs to your existing CHaRM household. Pair more remotes with the nearest bridge where Bluetooth range is sufficient. When another floor or room needs coverage, install the Bluetooth bridge on an additional Pi with a unique hostname and automatically generated bridge ID; reuse the existing MQTT broker and Home Assistant. The Android companion, if needed, can continue on the first Pi. No need to install another Home Assistant or Channels DVR server per room. For voice commands, follow the [room-aware Alexa setup](docs/ALEXA_MIGRATION.md) after regular CHaRM controls work.

### Troubleshooting and getting help

| Symptom | Check first |
| --- | --- |
| CHaRM dashboard cannot control a room | Test the original HA streamer entities; fix that before debugging CHaRM or MQTT |
| MQTT unavailable | Broker service/app status, actual LAN hostname, port, TLS and credentials; verify HA's broker connection |
| Pi not reachable | Pi boot completed, correct Wi-Fi/Ethernet, SSH enabled, hostname/IP reachable |
| Remote button doesn't reach HA | Run `sudo charm-remote status` and monitor; verify Bluetooth input, MQTT connection and the live topic separately |
| HA sees digit messages but TV doesn't respond | Check CHaRM's physical remote assignment and target TV; test the dashboard first |
| Android monitoring missing | Check the companion service log, correct device IP and Channels client API, MQTT discovery prefix; check ADB only if it is enabled |

AI assistants can help troubleshoot these open-source projects. Give the assistant the repository links, your installed versions, your topology (which devices run HA, MQTT and the helpers), which checkpoint failed, and sanitized error output. Ask it to read the **current files** instead of guessing commands or assuming that you use the developer's setup. For example:

```text
I am setting up CHaRM for Home Assistant: https://github.com/srhunt-cyber/ha-charm
If Android monitoring is relevant: https://github.com/srhunt-cyber/tivo-channels-mqtt
Please read the current README and relevant installation guide before advising me.
Home Assistant type/version: ...
CHaRM version: ...
Pi model, OS, helper version(s): ...
Broker location and TLS enabled/disabled (no passwords): ...
Streamer model and room: ...
Last successful checkpoint: ...
Sanitized error message: ...
Guide me through one safe diagnostic at a time. Say which machine to run
each command on and what successful output looks like. Start with read-only
checks; ask before changing settings. Preserve existing configs and pairings.
```

An AI with repository browsing can help interpret instructions and logs; it cannot see your LAN or verify your setup automatically. If it cannot open the repo, paste the relevant public documentation text. Never paste passwords, tokens, MQTT credential files, private SSH/ADB keys, full public IP addresses or unredacted logs. Do not blindly run suggested scripts, delete files, reset a remote, or disable input protections. For a reproducible issue, [open a GitHub issue](https://github.com/srhunt-cyber/ha-charm/issues) with those same sanitized details.

## Why I built CHaRM

I wanted to say “Alexa, watch ESPN” in the kitchen and have it work just as it does in the basement. The kitchen uses an Android TV streamer. The basement has an Apple TV and a separate receiver. My family shouldn't have to remember which app carries the channel or which remote changes the volume.

I could wire that together in Home Assistant with scripts, scenes, automations and dashboard cards. The work was keeping all those pieces in sync across several TVs. With CHaRM I can set up a household favorite once, choose a different source in one room and keep the same controls everywhere.

## One setup for each room

| How you watch | What CHaRM does |
| --- | --- |
| Home Assistant dashboard | See which TVs are on and what's playing where the devices report it. Pick a room to change channels, adjust the receiver or set a sleep timer. |
| Room-aware Alexa | Map each Echo to a TV. A routine like “watch ESPN” uses the room where you asked. |
| Home Assistant automations | Use CHaRM actions to tune a channel, start playback or turn off a room from an existing automation. |
| TiVo peanut remote | Assign a remote to one TV. Its buttons stay with that room even when someone uses the dashboard to control another TV. |

A favorite can tune Channels DVR or open a station in DIRECTV or Xfinity Stream. On Apple TV and Android TV with a configured ADB launcher, you can also save a YouTube video as a favorite. Each provider needs its own signed-in app and subscription where required.

[![CHaRM dashboard with room selection, Apple TV controls and Channels DVR favorites](charm-desktop-remote.png)](#screenshots)

## Use a TiVo remote with Apple TV, with or without Channels DVR

I missed the feel of the full-size TiVo peanut remote when I switched to Apple TV. Now I tap the TiVo button from the couch and both the TV and Apple TV wake up. I can browse apps with the arrows, pause with a dedicated button and adjust the receiver volume without switching remotes. I don't even have to point it at the equipment closet.

**You can use the TiVo VOX S6V or LUX S6V-BL with Apple TV without a TiVo box, Channels app or DVR server.** Pair it over Bluetooth with a Linux host, then assign it to an Apple TV room in CHaRM. The bridge sends button presses to Home Assistant over MQTT.

| What you want to do | What you need |
| --- | --- |
| Go Home, navigate apps, select, go back, play and pause | Apple TV paired with Home Assistant. Playback controls depend on the app. |
| Control power, volume and mute | Configure the room's TV and audio controls. Wake behavior depends on your equipment and HDMI-CEC settings. |
| Open Guide, watch live TV or enter a channel number | Add Channels DVR, its Apple TV app and your lineup. Number entry tunes Channels. |

**Using Apple TV without Channels?** Create Household settings, leave the DVR address blank and add a television. When setup asks where Channels runs, choose Apple TV. Select your Apple TV, set the room's volume control and skip the Channels client and lineup fields. [See the setup guide](docs/ALPHA_INSTALL.md).

**Using Channels on Apple TV 4K?** Highlight a channel in Guide or On Now, hold OK for half a second and release. Look for **Watch → Multiview** if the app offers it.

**Field test:** The remote has been stable in my media room with a Raspberry Pi 5, Apple TV and a separate Denon receiver.

**TiVo-style numeric tuning on Apple TV:** With CHaRM v0.3.3 or later, accumulated channel digits appear on screen when Channels is active and the local Channels client IP is available. The wait between digits defaults to two seconds and is configurable per physical remote, which is especially useful for older family members. Press OK or Enter to tune immediately. The optional Bluetooth bridge is not needed for dashboard, Alexa or automation control.

**Which version do I need?**

- **[Stable release](https://github.com/srhunt-cyber/ha-charm/releases/latest)** for dashboard, favorites, Alexa and automation control. No Bluetooth bridge or MQTT required for these features.
- **[CHaRM v0.3.3 or later](https://github.com/srhunt-cyber/ha-charm/releases/latest)** plus **[Remote Bridge 0.1.5](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge)** for the VOX and LUX. The remote pairs with a Bluetooth Linux host that sends button events over MQTT. Home Assistant routes them to the assigned room. No TiVo DVR is required.

Start with [one working room](#install-with-hacs), then follow the [bridge installation and pairing guide](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge). **Verify the Linux power guard before pressing Power.** The full-size S6V has also controlled a family room Apple TV through a [Raspberry Pi Zero 2 W on Wi-Fi](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge#raspberry-pi-zero-2-w-quick-start). The backlit LUX was verified on a Pi Zero 2 W controlling an Android TV streamer after a clean bridge reinstall, with a successful first-attempt pairing and Ethernet/MQTT control. The smaller TiVo Stream 4K remote remains unverified.

## Optional receiver volume batching

In Home Assistant, configure the CHaRM room and open **4. Audio equipment / volume**. Choose a receiver with current volume feedback and support for `media_player.volume_set`. Enable **Bundle rapid volume taps**, set the step in percentage points (default 1), and choose a limit (default 50). Leave the switch off for native volume commands. Settings apply per room to the panel, bridge and other CHaRM volume actions.

Quick taps within 80 ms combine. Further taps continue from the last requested target while receiver feedback catches up. For example, at step 1, ten Down taps from 42 target 32 if feedback keeps up. CHaRM keeps only one pending batch, drops it after 350 ms without new taps and limits the target to five points ahead of the reported level. If a target still lacks confirmation after 800 ms, increases pause and Down can use a native decrease. Use whole steps for receivers that round volume commands.

Changing the reported source or mute state invalidates pending taps. CHaRM also cancels pending taps when muting, unloading the room or turning it off. Only reported changes can be detected. The configured ceiling limits increases in this mode only. It cannot limit other controllers. Start at a comfortable level, test Down first and disable batching if feedback is unreliable.

For physical volume holds use [Remote Bridge 0.1.4](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge). The bridge checks key state locally, starts repeating after 400 ms, speeds up after two seconds and stops after 3.5 seconds even if held. Release and press again to continue. Repeats are skipped when the remote is busy. A command already sent can still complete after release.

## TV shortcuts

In CHaRM settings, expand **Remote links**. Use **Copy Remote Link** to open a TV with room switching available, or **Copy Kiosk Link** for a dedicated remote. On local HTTP, copy the URL from the prompt if automatic copying is unavailable. Open the link on the device, sign in to Home Assistant, verify the TV name, and add the page to the Home Screen.

For example, `/charm?room=guest_bedroom&kiosk=1` hides the Home Assistant sidebar, CHaRM navigation and settings. Open `/charm` to restore the standard view. Kiosk mode affects the display only. Account permissions and browser controls remain unchanged. Missing or ambiguous rooms show an unavailable message. The plain `/charm` address keeps the household opening preference.

## Physical remotes (v0.3.0)

The optional [CHaRM Remote Bridge](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge) handles Bluetooth and Linux input. CHaRM handles TV assignment and actions. Existing rooms and Alexa scenes need no changes. You can run several bridges with distinct bridge IDs and assign multiple remotes to one TV.

1. Pair the TiVo S6V on the Linux host using the bridge instructions. On a fresh install, the bridge configures Bluetooth. Check that `ExchangeMTU = 64` is set under `[GATT]` and run `sudo charm-remote status`. **Keep off Power until protection is verified for both key devices.** Without the input guard, Linux can shut down the host. Confirm the guard is present and logind has no open handle.
2. Connect Home Assistant and the bridge to the same trusted MQTT broker. Check for live button events on `charm/bridge/+/remote/+/event`. The HA discovery prefix can stay unchanged. Restrict publishing to trusted bridges. Anyone who can publish matching messages can operate an assigned TV.
3. Install the stable release, restart Home Assistant and reload the CHaRM panel. As an administrator, open the remote icon beside settings, select **Add remote** and tap **2** once on an unassigned remote within 20 seconds. Choose a television and give the remote a name.
4. Select **Save remote**. Existing assignments also inherit the S6V defaults. The four vendor keys (TiVo, Live TV and both thumbs) require [bridge 0.1.2 or later (VOX), or 0.1.5 or later (LUX)](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge). No pairing or learning is needed again for an assigned remote.
5. Select a named button to override its default, or use **Learn button** for an unknown key. **Default** restores the built-in mapping. **Copy shortcuts from** appears after selecting a TV if another remote has overrides. It adds only missing overrides and skips favorites unavailable on the destination TV. Review and save. Each copy remains independent. **Unassign remote** preserves Bluetooth pairing.

| Buttons | Default behavior |
| --- | --- |
| Arrows, Select, Back | Navigate the assigned streamer independently of the room selected on the phone |
| Play and Pause | Separate playback commands |
| Rewind and Fast Forward | Seek in active Channels with a known client IP. Otherwise use the streamer skip commands |
| Replay and Advance | Chapter skip in active Channels with a known client IP. Otherwise use the streamer skip commands |
| Guide | Open the room's Channels guide |
| Channel up and down | Send the streamer channel keys where supported |
| Volume and Mute | Use the room audio target |
| Digits | Tune after 2 seconds by default (configurable per remote from 0.5 to 10 seconds, including fractions) or press Select immediately. Apple TV shows accumulated digits when Channels is active and a local Channels client IP is configured; Android behavior is unchanged. Back cancels pending digits. On Apple TV and Android TV, 7 tunes 7.1 unless 7 exists in the cached Channels lineup or room favorites. This works for 2–69. For 7.2 assign a spare button to **Channel decimal point** or use **Dot** on the dashboard keypad. The dashboard waits 3 seconds for short numbers. Use Tune LIVE for longer or explicit decimal entries |
| TiVo / Live TV | TV / Home on the streamer / Watch live TV using the last or default channel |
| Exit / Clear / Enter (Last) | Back / cancel pending digits / confirm pending digits. Enter is idle without digits |
| Skip | Advance, using the same action as the dedicated Next button |
| Thumbs Up, Thumbs Down, Netflix, Info, colors and unidentified keys | Unassigned until customized |
| Power | Toggle assigned room. Unknown state sends Off. Choose Room off, Room on or Ignore for a fixed behavior. Repeats and duplicate presses within 1.5 seconds are ignored |
| OK (hold) | Hold Select for at least 500 ms and release for a native held Select. Customize OK (hold) separately with Select left at default. Pending digits confirm immediately |
| Record | Reserved and ignored |

The web direction pad also supports holding Select with a mouse or touch. In Channels on Apple TV 4K, highlight a channel in Guide or On Now, hold OK and release, then choose Watch → Multiview. App menus vary. Apple TV and Android TV Remote receive a single held command. ADB navigation uses a long DPAD_CENTER press. Sony Bravia direct navigation requires an ADB launcher for holds. A missing release never fires a delayed OK. Physical holds longer than ten seconds are discarded.

Before using Power, run `sudo charm-remote status` on the bridge with the remote connected. If any guard is unverified or logind has an open handle, use the on-screen Off button until the input rules are fixed. Keep the Linux guard installed.

Only assigned remotes control a room. Learning consumes the matching press. Retained events are ignored. Releases end repeat tracking. Only arrows and volume repeat. Each remote has its own number buffer. If setup times out, check live MQTT events before pairing again. If you close a listening dialog, allow the 20-second listening window to expire before retrying.

## Earlier changes in v0.2.1

The phone remote now shares each TV's sleep timer with Alexa. After updating
in HACS, restart Home Assistant and reopen the CHaRM panel.


The now-playing label identifies **Xfinity Stream** and **DIRECTV** explicitly. A provider favorite glows when explicit channel metadata identifies it. If CHaRM has only sent a tune request, a dashed **Last selected (unconfirmed)** indicator distinguishes that request from confirmed playback. A program title alone is not used to guess the channel, and this status handling adds no tuning delay.

Compatibility with additional hardware and Home Assistant versions is still being tested. Back up Home Assistant before installing. After updating, restart Home Assistant Core and refresh the CHaRM page.

## Before you install — prerequisites

CHaRM combines existing devices and integrations; it does not pair televisions or install Channels for you.

- **All rooms:** Pair and test the actual streamer in Home Assistant first (Apple TV or Android TV Remote, or compatible Sony Bravia native control). Confirm its media player and navigation remote work.
- **Separate television and audio equipment:** Add the TV and AVR to Home Assistant first if CHaRM will control their power, status or volume. A Google TV television used only as an Apple TV display does not need ADB.
- **Channels features only:** Set up Channels DVR and install its app on each player you want to use for Channels.
- **Network:** Reserve stable LAN IP addresses on your router (DHCP reservations) for the DVR server, streaming devices and separately network-controlled TVs/AVRs. If using Channels, record the DVR hostname/IP and each Channels client's IP. The DVR server uses TCP 8089; the client API uses TCP 57000. Home Assistant must be able to reach the relevant devices.
- **Android / Google TV playback:** Enable Developer options and network debugging on the device, authorize Home Assistant, and configure the separate [Android Debug Bridge integration](https://www.home-assistant.io/integrations/androidtv/) alongside [Android TV Remote](https://www.home-assistant.io/integrations/androidtv_remote/) (or the supported Sony native remote). New Android rooms require an ADB launcher. Apple TV does not use ADB.
- **Optional room-aware Alexa:** Configure both [Home Assistant Cloud / Nabu Casa Alexa](https://www.home-assistant.io/cloud/alexa/) for scene exposure and [Alexa Devices](https://www.home-assistant.io/integrations/alexa_devices/) for each Echo's voice-event entity. Neither is required for the dashboard.
- **Optional:** MQTT companion for additional Android monitoring.

Read the [complete prerequisite checklist](docs/PREREQUISITES.md) and [Android setup guide](docs/ANDROID_TV_SETUP.md). Keep ADB and the Channels client API on trusted networks; never forward their ports to the public Internet.

## Native DIRECTV and Xfinity Stream favorites

Enable either or both providers in **CHaRM Settings → Household settings**. Channels DVR remains the default; provider favorites open the provider's own app on the room's playback device. Each app must already be installed and signed in with an eligible subscription. CHaRM does not store provider login credentials or require PrismCast for these native favorites.

1. Enable **DIRECTV** or **Xfinity** in Household settings.
2. Open **Channel & video favorites**, then choose **Household** or **Individual TV**. For a room that needs shared favorites plus its own additions, choose **Household + additional channels**.
3. Select the provider in the channel browser, add favorites, then choose **Save remote favorites**. The same station can have a separate favorite for each provider.
   - For a numeric Channels DVR favorite, use **Alternate channel numbers** to accept other familiar numbers (comma-separated). For example, a Fox News favorite at 1110 with alternate number 360 tunes the same DVR channel when either number is entered, without duplicating the guide or favorite. Aliases apply to the effective household/room list and take precedence over non-favorite DVR lineup numbers when tuning through CHaRM. Conflicts with another favorite's primary or alternate number are rejected. Existing text configuration also supports `Fox News|1110|aliases=360`.
4. For DIRECTV, use the national starter catalog, add local affiliates by name and call sign, or import a live-enabled lineup from the signed-in web guide. For Xfinity local and regional stations, use the lineup import described in the [Xfinity setup notes](docs/xfinity.md). Catalog entries do not guarantee subscription entitlement.
5. For Alexa, use the voice picker or automatic favorite publishing, expose the resulting scenes through Home Assistant Cloud and configure the desired routines. Provider-specific names distinguish choices such as ESPN DIRECTV and ESPN Xfinity.

Apple TV launches native links through its Home Assistant integration. Android / Google TV requires the room's configured ADB entity. Provider app availability varies by device. The native launch interfaces are not publicly supported APIs and may change with provider updates.

A successful launch request does not prove that the intended channel is playing. CHaRM uses explicit channel metadata for favorite highlighting when available; otherwise it distinguishes the last request from confirmed playback. **Watch LIVE and the numeric keypad remain Channels DVR controls.**

<a name="apple-tv-video-favorites"></a>

## Video favorites on Apple TV and Android TV

In CHaRM settings, open **Channel & video favorites**, choose **Household** or an individual supported TV, and find **Add a video favorite** below the channel browser. Enter a name such as **Dog TV**, paste the aquarium video's YouTube share link, choose **Add video favorite**, then **Save remote favorites**. With Alexa scenes enabled, saving with automatic publishing checked also creates a Watch scene for new video favorites on supported rooms. Tap the favorite on the room remote to wake the room and open the video.

Other HTTP and HTTPS video links are passed to Apple TV as entered. Opening a title and starting playback depend on the installed app. Household YouTube favorites appear in Apple TV and ADB-configured Android/Google TV rooms that inherit or extend the household list. Other web video links remain Apple TV only. Android launches the installed YouTube app via ADB; launch acceptance is not proof of playback. Existing Alexa scene mappings are preserved.

## Install with HACS

[![Open your Home Assistant instance and open this repository in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=srhunt-cyber&repository=ha-charm&category=integration)

CHaRM is available as a **custom HACS repository**; it is not yet listed in the default HACS catalog. If you do not have HACS, follow the [HACS installation instructions](https://www.hacs.xyz/docs/use/download/download/) first.

1. Open HACS in Home Assistant. Use the button above or select the three-dot menu → **Custom repositories**.
2. Add `https://github.com/srhunt-cyber/ha-charm` with category **Integration**.
3. Find CHaRM and download the [latest stable release](https://github.com/srhunt-cyber/ha-charm/releases/latest).
4. Restart Home Assistant Core.
5. Go to **Settings → Devices & services → Add integration → CHaRM**. Choose **Household settings** first, then add each television as a separate room.
6. Open CHaRM in the sidebar. Use the **settings gear** to choose display preferences and favorites. Configure the DVR address and client mapping only if using Channels. Alexa is optional.

See the [prerequisites](docs/PREREQUISITES.md) before configuring rooms. Home Assistant 2026.9.1 is a compatibility test target, not a verified minimum. Manual installation without HACS is also possible by copying `custom_components/charm/` into `/config/custom_components/` and restarting Core.

## Screenshots

These screenshots show an earlier version (v0.2.0a35) in a multi-TV Home Assistant installation. The current release also includes native provider and video favorites, updated settings and provider-aware status.

### Whole-house television overview

See power and available live viewing information for every configured room at a glance.

<img src="charm-household-overview.png" alt="CHaRM whole-house television overview with eight rooms and live TV status" width="900">

### Desktop remote and channel favorites

Select a room, launch streaming apps, control playback, navigate Channels and tune favorites with station logos.

<img src="charm-desktop-remote.png" alt="CHaRM desktop remote for Apple TV with room selector, playback controls and Channels DVR favorites" width="900">

### Mobile remote and household settings

The responsive phone remote provides large touch controls. Household settings let administrators configure favorites placement, DVR lineup and client mapping without editing YAML.

| Mobile remote | Household settings |
| --- | --- |
| <img src="charm-mobile-remote.png" alt="CHaRM mobile remote with app shortcuts and playback controls" width="320"> | <img src="charm-household-settings.png" alt="CHaRM household settings with DVR server and client mapping" width="320"> |

## Features

CHaRM adds one configurable room per television and one sidebar dashboard for the household. It builds on your **existing Home Assistant device integrations** rather than replacing them.

- Turn TVs and streamers on/off; navigate, change volume, control playback and open installed apps.
- Tune a **live** Channels DVR channel, with room-specific favorites, keypad and Watch LIVE; add native DIRECTV and Xfinity Stream favorites alongside it.
- Open the Channels Guide and, on external Android/Google TV streamers, open **Channels Home** separately from the system **Android Home**.
- Show each room's ON/OFF/UNKNOWN state and available app, channel and program information. Long labels scroll inside the room list.
- Configure validated household favorites once and let TVs inherit them, or keep an independent custom `Name|number` list. Channels station names and numbers come from your DVR lineup; native provider favorites use their own catalogs.
- Optionally route Alexa voice events to a room using the configured Alexa Devices entities; disabled until explicitly enabled.

- Browse the DVR channel lineup and station logos, map discovered DVR clients to rooms, and show available live channel and program information, including multiple active streams.
- Launch installed streaming apps including Channels, Netflix, Prime Video, Apple TV and Disney+, with DIRECTV and Xfinity shortcuts when enabled on supported devices.
- Choose favorites placement and household navigation style. Extended Channels seek, marker skip and recording controls require a reachable compatible client API; hardware verification is ongoing.

No copied remote-dashboard YAML is required.

### TV sleep timers

Tap the moon next to **ON** and **OFF** in a room. Choose 15, 30, 45, 60,
90 or 120 minutes, or enter 1–1440 whole minutes and tap **Set**. The moon
turns amber and the countdown turns red for the last five minutes. Tap the
moon again to replace or cancel the timer. **Close** leaves it unchanged.

The phone controls work without Alexa. If Alexa starts a timer, it appears
on the same remote at the next room refresh (normally within three seconds).
Closing the panel or switching rooms leaves the timer running. Automations
can call `charm.start_sleep_timer` with `room` and `minutes`, or
`charm.cancel_sleep_timer` with `room`.

#### Alexa TV sleep timers

With Alexa scene publishing enabled, CHaRM automatically adds four household
scenes named **CHaRM TV Sleep Timer 15 Minutes**, **30 Minutes**, **60 Minutes**
and **120 Minutes**. Existing scenes keep their IDs. Expose the new scenes to
Alexa and assign each one a voice routine, for example “TV off in 30 minutes.”
Run the scene immediately so CHaRM can identify the Echo that heard the request.

Each room has its own countdown. A second request replaces that room’s timer.
When time runs out CHaRM runs the same action as TV Off in the original room,
including Apple TV suspend where configured. Direct mode uses its usual target.
Turning off the room through CHaRM, unloading that room or restarting Home
Assistant clears its timer. A physical remote power cycle can leave a timer active.

## Supported playback devices

| Playback device | CHaRM room type | Main Home Assistant entities |
| --- | --- | --- |
| Apple TV | Apple TV + television | Apple TV `media_player` + `remote` |
| NVIDIA Shield, Google TV Streamer, Chromecast **with Google TV**, TiVo Stream 4K or another Android/Google TV box | External Android / Google TV streaming device | **Android TV Remote** `media_player` + `remote` |
| Sony, TCL, Philips or another smart TV running Android TV / Google TV | Built-in Android / Google TV | Android TV Remote or compatible Sony Bravia TV entities |

**Chromecast naming:** A Google Cast / Chromecast entity is for casting, and is not interchangeable with an **Android TV Remote** entity. A cast-only Chromecast (without Android TV/Google TV and app installation) cannot be configured as a Channels Android playback device. A *Chromecast with Google TV* is supported as an Android/Google TV streaming device, subject to device testing.

CHaRM does not run Channels directly on LG webOS, Samsung Tizen or Roku. Those screens **can still be used with a separate supported Apple TV or Android/Google TV streamer** over HDMI.

## Prerequisites

CHaRM operates on Home Assistant entities you have **already paired and
tested**. The [complete prerequisite checklist](docs/PREREQUISITES.md)
explains the required and optional integrations.

| Use case | Home Assistant integrations / requirements |
| --- | --- |
| **Basic TV controls** | Apple TV, Android TV Remote, or compatible Sony Bravia TV integration (streamer media player and remote); optional physical TV/AVR integration for power and volume |
| **Android app launch (required)** | Home Assistant **Android Debug Bridge** (ADB) integration, authorized on the TV/box, required for Android / Google TV; not used for Apple TV |
| **Alexa scene exposure** | **Home Assistant Cloud / Nabu Casa Alexa** (or separately configured manual Alexa Smart Home alternative) to expose the scene to Alexa |
| **Which Echo issued a voice request** | The separate **Alexa Devices** integration, providing `event.*_voice_event` entities for each Echo; required for the tested source-aware voice router |
| **Extra Android now-playing metadata** | Optional separate Channels Android MQTT companion and its MQTT broker; not required for controls |

For the **tested Alexa workflow, use both Nabu Casa's Alexa connection
and Home Assistant's Alexa Devices integration**. They serve different
purposes; Alexa Media Player is **not** a substitute for Alexa Devices'
`voice_event` entities. Neither Alexa integration is needed if you only
want the CHaRM dashboard.

### Setting up a room correctly

1. Choose your **playback device** from Apple TV, an external Android/Google TV device, or the smart TV itself.
2. Select the **Streaming device** once. CHaRM resolves its playback media player and navigation remote when you save. Use **Playback and remote entity overrides** for manual configuration or ambiguous matches. Android uses Android TV Remote entities, not Google Cast. Existing room bindings remain available for review.
3. Optionally choose a separate **physical TV power/status entity** and **volume-control device** (TV or AV receiver).
4. For Channels on Android/Google TV, supply the **IP address of the device running Channels**, *not* the Channels DVR server IP. The local Channels client API uses TCP port `57000`.
5. For Android / Google TV, configure the separate **Android Debug Bridge (ADB)** integration. CHaRM selects a unique ADB entity when it belongs to the same Home Assistant device; otherwise choose it explicitly. ADB app launching is required regardless of the **Prefer ADB for navigation** switch. Leave that switch off for normal remote navigation, or enable it if navigation requires ADB. Apple TV does not use ADB.
6. Configure the **CEC cold-wake workaround only for TVs that cannot be awakened through their HA TV entity** and where a streamer HDMI-CEC pulse is verified to work. This is not tied to LG, Sony or any particular TV brand.
7. Use the CHaRM sidebar settings gear to select inherited, extended or custom favorites for each room. Legacy rooms retain custom favorites until you switch them.

Channel numbers depend on *your own* Channels DVR lineup. CHaRM can retrieve your own DVR lineup when a reachable DVR server is configured; it does not assume a standard set of channel numbers.

## What can be verified

| Platform | Live tune | Success criterion |
| --- | --- | --- |
| Android / Google TV | Client-local Channels HTTP API | The actual requested channel reports `playing` on two consecutive reads |
| Apple TV | Channels app deep link | Channels playback is observed; **exact channel identity is not verified** by the native Apple TV integration |
| Apple TV / Android TV | Native DIRECTV or Xfinity app | Tune dispatch is reported separately from playback; explicit channel metadata can identify a favorite when available |
| Apple TV | Video favorite | The link is dispatched to the device; opening the app and starting playback depend on the app |

Every room has independent configuration and tune tasks. CHaRM cannot guarantee every model's power, HDMI-CEC, app-launch or navigation behavior; test your actual hardware.

### Power and current program

CHaRM uses the room's observed/inferred/hybrid TV power policy. TV ON/OFF does not mean a streaming box itself is stopped; an Android box can remain buffering after the physical screen is off. Apple TV and Android/Google TV apps contribute whatever metadata Home Assistant exposes. The optional [Channels Android MQTT companion](docs/ANDROID_COMPANION.md) can add live channel/program information; **it is not required** for TV controls.

### Useful HA actions

```yaml
action: charm.tune
data:
  room: living_room
  channel: "11.1"
```

Also available: `charm.watch`, `charm.guide`, `charm.channels_home`, `charm.power_on`, `charm.power_off`, `charm.send_key`, `charm.launch_app`, volume actions and the optional voice bridge.

## Documentation

- [Installation / first-room setup / troubleshooting](docs/ALPHA_INSTALL.md)
- [Prerequisites: device integrations, ADB, Nabu Casa + Alexa Devices](docs/PREREQUISITES.md)
- [Android TV, Google TV, Chromecast and ADB](docs/ANDROID_TV_SETUP.md)
- [System architecture and supported device roles](docs/ARCHITECTURE.md)
- [Optional Android monitoring and recovery bridge](docs/ANDROID_COMPANION.md)
- [Alexa voice routing and migration](docs/ALEXA_MIGRATION.md)
- [Native Xfinity setup and lineup import](docs/xfinity.md)
- [Historical alpha release notes](docs/ALPHA_HISTORY.md)
- [Development roadmap](docs/ROADMAP.md)
- [Historical hardware diagnostics (not setup instructions)](docs/ALPHA_FIELD_NOTES.md)

## Compatibility and support

This release has been exercised in a multi-TV home, with Apple TV, Android streaming boxes and at least one integrated Android TV. Automated checks cover integration modules, configuration, safe tuning and the dashboard. It is **not** a certification for all HDMI-CEC/ADB hardware or a substitute for a separate household test.

Updates to Python code require a Home Assistant Core restart. Reloading one CHaRM room is sufficient for most configuration changes. Browser cache may require a hard refresh for front-end changes.

Please report an issue with the CHaRM version, HA version, streamer type, whether Channels runs natively or via HDMI, integration names (Apple TV / Android TV Remote / Sony Bravia TV / ADB), and relevant error log. **Do not post passwords, MQTT credentials, access tokens or public IP addresses.**

MIT licensed. Unofficial community software; not affiliated with Channels DVR/Fancy Bits, Apple, Google, Sony, TiVo, DIRECTV, Comcast/Xfinity or Home Assistant.

For earlier changes, see the [release history](https://github.com/srhunt-cyber/ha-charm/releases) and [historical alpha notes](docs/ALPHA_HISTORY.md).
