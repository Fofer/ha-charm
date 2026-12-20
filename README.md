# CHaRM — Whole-home TV remote for Home Assistant, Apple TV, Android TV and Channels DVR

<img src="charm-logo.png" alt="CHaRM logo" width="116" align="right">

**CHaRM (Channels Home Automation Remote Manager)** is an open-source, whole-home TV remote for Home Assistant. Control Apple TV, Android TV and Google TV from one dashboard, with live channel tuning, shared favorites, room-aware Alexa voice commands, power, volume and playback controls. **Channels DVR is optional.** Configure each room once, then control it from your phone, Home Assistant automations or a [TiVo VOX Bluetooth remote](#use-a-tivo-remote-with-apple-tv-with-or-without-channels-dvr).

Use CHaRM as a universal TV remote, a dedicated remote control for each room, or a TiVo replacement alongside Channels DVR. The optional Raspberry Pi remote bridge supports the full-size TiVo VOX S6V peanut remote, including numeric channel entry and on-screen channel numbers in Channels on Apple TV. No TiVo DVR is required.

[![GitHub release](https://img.shields.io/github/v/release/srhunt-cyber/ha-charm)](https://github.com/srhunt-cyber/ha-charm/releases) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://www.hacs.xyz/)

[Install with HACS](#install-with-hacs) · [See the remote](#screenshots) · [Set up Alexa](docs/ALEXA_MIGRATION.md) · [TiVo remote setup](#use-a-tivo-remote-with-apple-tv-with-or-without-channels-dvr)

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

A favorite can tune Channels DVR or open a station in DIRECTV or Xfinity Stream. On Apple TV, you can also save a YouTube video as a favorite. Each provider needs its own signed-in app and subscription where required.

[![CHaRM dashboard with room selection, Apple TV controls and Channels DVR favorites](charm-desktop-remote.png)](#screenshots)

## Use a TiVo remote with Apple TV, with or without Channels DVR

I missed the feel of the full-size TiVo peanut remote when I switched to Apple TV. Now I tap the TiVo button from the couch and both the TV and Apple TV wake up. I can browse apps with the arrows, pause with a dedicated button and adjust the receiver volume without switching remotes. I don't even have to point it at the equipment closet.

**You can use the TiVo VOX S6V with Apple TV without a TiVo box, Channels app or DVR server.** Pair it over Bluetooth with a Linux host, then assign it to an Apple TV room in CHaRM. The bridge sends button presses to Home Assistant over MQTT.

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
- **[CHaRM v0.3.3 or later](https://github.com/srhunt-cyber/ha-charm/releases/latest)** plus **[Remote Bridge 0.1.4](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge)** for the S6V. The remote pairs with a Bluetooth Linux host that sends button events over MQTT. Home Assistant routes them to the assigned room. No TiVo DVR is required.

Start with [one working room](#install-with-hacs), then follow the [bridge installation and pairing guide](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge). **Verify the Linux power guard before pressing Power.** The full-size S6V has also controlled a family room Apple TV through a [Raspberry Pi Zero 2 W on Wi-Fi](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge#raspberry-pi-zero-2-w-quick-start). The smaller TiVo Stream 4K remote remains unverified.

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
4. Select **Save remote**. Existing assignments also inherit the S6V defaults. The four vendor keys (TiVo, Live TV and both thumbs) require [bridge 0.1.2 or later](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge). No pairing or learning is needed again for an assigned remote.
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
4. For DIRECTV, use the national starter catalog, add local affiliates by name and call sign, or import a live-enabled lineup from the signed-in web guide. For Xfinity local and regional stations, use the lineup import described in the [Xfinity setup notes](docs/xfinity.md). Catalog entries do not guarantee subscription entitlement.
5. For Alexa, use the voice picker or automatic favorite publishing, expose the resulting scenes through Home Assistant Cloud and configure the desired routines. Provider-specific names distinguish choices such as ESPN DIRECTV and ESPN Xfinity.

Apple TV launches native links through its Home Assistant integration. Android / Google TV requires the room's configured ADB entity. Provider app availability varies by device. The native launch interfaces are not publicly supported APIs and may change with provider updates.

A successful launch request does not prove that the intended channel is playing. CHaRM uses explicit channel metadata for favorite highlighting when available; otherwise it distinguishes the last request from confirmed playback. **Watch LIVE and the numeric keypad remain Channels DVR controls.**

## Apple TV video favorites

In CHaRM settings, open **Channel & video favorites**, choose **Household** or an individual Apple TV, and find **Add an Apple TV video favorite** below the channel browser. Enter a name such as **Dog TV**, paste the aquarium video's YouTube share link, choose **Add video favorite**, then **Save remote favorites**. With Alexa scenes enabled, saving with automatic publishing checked also creates a Watch scene for the video on Apple TV rooms. Tap the favorite on the room remote to wake the room and open the video.

Other HTTP and HTTPS video links are passed to Apple TV as entered. Opening a title and starting playback depend on the installed app. Household video favorites appear in Apple TV rooms that inherit or extend the household list.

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
