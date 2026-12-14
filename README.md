# CHaRM — One Home Assistant remote for Channels DVR, DIRECTV and Xfinity

<img src="charm-logo.png" alt="CHaRM logo: television, home and remote control" width="160">

**Channels Home Automation Remote Manager** brings television controls, channel favorites and optional room-aware Alexa voice control together in Home Assistant. Start with [Channels DVR](https://getchannels.com/), then mix in favorites that open the native DIRECTV and Xfinity Stream apps on Apple TV or Android TV / Google TV. Apple TV video favorites can open a saved YouTube video, too.

**One button. One voice command. Any room.**

[![GitHub release](https://img.shields.io/github/v/release/srhunt-cyber/ha-charm)](https://github.com/srhunt-cyber/ha-charm/releases) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://www.hacs.xyz/)

## Why I built CHaRM

They say necessity is the mother of invention. In my case, the women in my family had had enough of how complicated watching television had become. We had more choices than ever, but simply turning on a show meant knowing which remote, which app, which provider and sometimes which input to use. They wanted to watch TV. I wanted to make that simple again.

I started with Channels DVR to bring live television into one place. But some stations were unavailable or worked better through a provider's own app. Asking everyone to remember those exceptions would bring the complexity right back. So I added DIRECTV and Xfinity Stream to the same favorite list: choose a channel, and CHaRM handles the room controls and sends the request to the appropriate app.

Then came the next request: “Can't we just use Alexa?” Voice control was supposed to make things easier, but remembering different commands for different televisions wasn't the answer. CHaRM's optional room-aware Alexa setup connects an Echo to a room, so a routine such as “watch ESPN” can target the television where the request came from.

The goal is simple: configure the choices once, so the rest of the family can watch what they want without having to understand the system behind it.

## What it brings together

- **One remote for the room:** TV power, volume, navigation, playback and app shortcuts in a dashboard that works on a phone or desktop.
- **One favorite list across providers:** Channels DVR, DIRECTV and Xfinity favorites side by side, with station logos and provider labels. Choose the provider for each favorite during setup.
- **Household defaults with room-specific choices:** Share favorites across televisions, add a few for one room, or give a room its own list.
- **Alexa that knows the room:** With the required integrations, scenes and routines configured, use familiar requests without naming a different television every time.
- **Saved videos on Apple TV:** Give a YouTube link a name such as “Dog TV,” then launch it from a favorite or an Alexa scene.
- **A view of the whole house:** See television power and the app, channel and program information available from each room's integrations.

CHaRM coordinates your existing Home Assistant devices and signed-in apps. It does not supply television subscriptions, install provider apps or replace their authentication and playback systems.

## CHaRM v0.2.1

The phone remote now shares each TV's sleep timer with Alexa. After updating
in HACS, restart Home Assistant and reopen the CHaRM panel.


The now-playing label identifies **Xfinity Stream** and **DIRECTV** explicitly. A provider favorite glows when explicit channel metadata identifies it. If CHaRM has only sent a tune request, a dashed **Last selected (unconfirmed)** indicator distinguishes that request from confirmed playback. A program title alone is not used to guess the channel, and this status handling adds no tuning delay.

Compatibility with additional hardware and Home Assistant versions is still being tested. Back up Home Assistant before installing. After updating, restart Home Assistant Core and refresh the CHaRM page.

## Before you install — prerequisites

CHaRM combines existing devices and integrations; it does not pair televisions or install Channels for you.

- **All rooms:** A working Channels DVR and Channels app on each playback device. Pair and test the actual streamer in Home Assistant first (Apple TV or Android TV Remote, or compatible Sony Bravia native control). Confirm its media player and navigation remote work.
- **Separate television and audio equipment:** Add the TV and AVR to Home Assistant first if CHaRM will control their power, status or volume. A Google TV television used only as an Apple TV display does not need ADB.
- **Network:** Reserve stable LAN IP addresses on your router (DHCP reservations) for the DVR server, streaming devices and separately network-controlled TVs/AVRs. Record the DVR hostname/IP and each Channels client's IP. The DVR server uses TCP 8089; the client API uses TCP 57000. Home Assistant must be able to reach the relevant devices.
- **Android / Google TV playback:** Enable Developer options and network debugging on the device, authorize Home Assistant, and configure the separate [Android Debug Bridge integration](https://www.home-assistant.io/integrations/androidtv/) alongside [Android TV Remote](https://www.home-assistant.io/integrations/androidtv_remote/) (or the supported Sony native remote). ADB is required for full Android app-launch functionality, not Apple TV.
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
6. Open CHaRM in the sidebar. Use the **settings gear** to configure the DVR server address, favorites, client mapping and display preferences. Alexa is optional.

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

| Where the Channels app runs | CHaRM room type | Main Home Assistant entities |
| --- | --- | --- |
| Apple TV | Apple TV + television | Apple TV `media_player` + `remote` |
| NVIDIA Shield, Google TV Streamer, Chromecast **with Google TV**, TiVo Stream 4K or another Android/Google TV box | External Android / Google TV streaming device | **Android TV Remote** `media_player` + `remote` |
| Sony, TCL, Philips or another smart TV running Android TV / Google TV with Channels installed | Built-in Android / Google TV | Android TV Remote or compatible Sony Bravia TV entities |

**Chromecast naming:** A Google Cast / Chromecast entity is for casting, and is not interchangeable with an **Android TV Remote** entity. A cast-only Chromecast (without Android TV/Google TV and app installation) cannot be configured as a Channels Android playback device. A *Chromecast with Google TV* is supported as an Android/Google TV streaming device, subject to device testing.

CHaRM does not run Channels directly on LG webOS, Samsung Tizen or Roku. Those screens **can still be used with a separate supported Apple TV or Android/Google TV streamer** over HDMI.

## Prerequisites

CHaRM operates on Home Assistant entities you have **already paired and
tested**. The [complete prerequisite checklist](docs/PREREQUISITES.md)
explains the required and optional integrations.

| Use case | Home Assistant integrations / requirements |
| --- | --- |
| **Basic TV controls** | Channels DVR and a working Channels client app; Apple TV, Android TV Remote, or compatible Sony Bravia TV integration (streamer media player and remote); optional physical TV/AVR integration for power and volume |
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

1. Choose **where Channels runs**: Apple TV, an external Android/Google TV device, or the smart TV itself.
2. Select the **Streaming device** once. CHaRM resolves its playback media player and navigation remote when you save. Use **Playback and remote entity overrides** for manual configuration or ambiguous matches. Android uses Android TV Remote entities, not Google Cast. Existing room bindings remain available for review.
3. Optionally choose a separate **physical TV power/status entity** and **volume-control device** (TV or AV receiver).
4. On Android/Google TV, supply the **IP address of the device running Channels**, *not* the Channels DVR server IP. The local Channels client API uses TCP port `57000`.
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
