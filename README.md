# CHaRM — Bring the TiVo experience to Channels DVR, Apple TV and Android TV

<img src="charm-logo.png" alt="CHaRM logo" width="110" align="right">

**Keep the remote you know and love. Watch television the way you want.**

CHaRM (Channels Home Automation Remote Manager) is an open-source Home Assistant integration that brings familiar TV controls to Apple TV, Android TV and Google TV. Use your TiVo peanut remote, phone or optional Alexa voice control to watch live TV, recordings and streaming apps.

[![GitHub release](https://img.shields.io/github/v/release/srhunt-cyber/ha-charm)](https://github.com/srhunt-cyber/ha-charm/releases) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://www.hacs.xyz/)

[See what it does](#screenshots) · [What you need](#what-you-need) · [Start installing](#complete-installation-guide--start-here) · [Get help from AI](#use-ai-as-your-installation-companion)

## Why I built CHaRM

I've been a TiVo user for years. With Xfinity dropping CableCARD support, I knew I was on borrowed time. I wanted a single streaming device that could handle live TV, sports, recordings and our streaming services without making my family relearn how to watch television.

My goal was to give them the experience of the TiVo they knew and loved, with everything I imagined it could have become if it had continued to evolve.

Others have found clever ways to use TiVo remotes with modern streaming devices. I wanted to avoid as many compromises in everyday use as possible. **If anyone was going to deal with the added complexity, it should be me, not my family.**

My 96-year-old mother-in-law is back to watching The Price Is Right, Jeopardy! and Wheel of Fortune on her own, using her familiar remote. She can even ask Alexa to change the channel. For me, that's the best measure of success.

CHaRM is not plug-and-play. The complete physical-remote setup takes some Home Assistant and Linux knowledge, but I'd rather spend the time setting it up once than have my family deal with compromises every day. I've made it open source in the hope that it helps others on a similar journey.

[Read the original Channels Community discussion](https://community.getchannels.com/t/my-quest-to-replace-tivo-without-anyone-noticing/48112).

## What you can do

- **Keep your TiVo remote.** Use supported full-size Bluetooth TiVo VOX (S6V) and LUX (S6V-BL) remotes for navigation, playback, numbers, power and volume. No TiVo DVR is required.
- **Watch live TV and recordings.** With Channels DVR, open the guide, tune by channel number, skip commercials where markers are available and use supported playback controls.
- **Keep familiar channel numbers.** A single Channels favorite can accept alternate numbers: for example, Fox News at 1110 or 360, without adding a second guide entry.
- **Use modern streaming apps.** Navigate installed apps with the same remote. On supported devices, favorites can open native DIRECTV or Xfinity Stream stations. Save direct YouTube video links as favorites on Apple TV or Android TV with ADB. Each service requires its own account when applicable.
- **Access more than the basic remote controls.** Hold OK for supported app menus, including Multiview in Channels on Apple TV. Hold rewind or fast-forward to scan in Channels on supported Apple TV configurations.
- **Use your phone, too.** Open a room's CHaRM remote, save a home-screen shortcut and set a sleep timer.
- **Control the whole home.** Assign physical remotes to rooms, share favorites, adjust the right audio device and optionally use room-aware Alexa routines.

CHaRM builds on existing Home Assistant integrations. Exact controls, metadata, waking devices and app behavior depend on your equipment and the app. Siri voice input from the TiVo remote is not provided.

## Screenshots

### Favorites from different sources, all in one place

In my media room, the same favorites screen includes over-the-air (OTA) channels, TV Everywhere (TVE) and PrismCast channels through Channels DVR, and direct links to YouTube videos (even our holiday Yule log). Tap a favorite and CHaRM takes care of getting you there, without having to remember which source or app carries it.

<img src="charm-mobile-favorites.jpg" alt="CHaRM mobile favorites with local OTA channels, TVE and PrismCast channels, direct YouTube video shortcuts and streaming apps" width="390">

The remaining screenshots are from an earlier release (v0.2.0a35).

### Desktop remote and channel favorites

<img src="charm-desktop-remote.png" alt="CHaRM desktop remote with room selector, playback controls and channel favorites" width="850">

### Whole-home TV overview

<img src="charm-household-overview.png" alt="CHaRM television overview showing room power and viewing information" width="850">

### Mobile remote and household settings

| Phone remote | Household settings |
| --- | --- |
| <img src="charm-mobile-remote.png" alt="CHaRM phone remote with application shortcuts and playback controls" width="300"> | <img src="charm-household-settings.png" alt="CHaRM household settings" width="300"> |

## Choose your setup

| Your goal | Start with |
| --- | --- |
| A phone-based universal TV remote | Home Assistant + CHaRM + a supported streamer. No Pi bridge, MQTT or DVR needed. |
| A modern TiVo replacement | Home Assistant + CHaRM + Channels DVR + a supported streamer + TiVo remote bridge and MQTT. |
| Whole-home TV control | Start with one TV using either setup above, then add rooms and optional Alexa routines. |

## What you need

If you're replacing a TiVo from scratch, here's the basic shopping and software checklist. Reuse what you already own.

| Component | Purpose |
| --- | --- |
| Home Assistant server | Runs the automation system and CHaRM. An existing HA installation is fine. |
| Apple TV 4K or Android/Google TV device | Runs your TV and streaming apps. A supported Android/Google TV television can also be the player. |
| Channels DVR server and storage | Provides the live TV guide, recordings and DVR functions. Use a supported existing computer or server. A Channels DVR subscription and client app are needed for this setup. |
| TV sources | For over-the-air TV, an antenna and supported network tuner such as HDHomeRun. Other sources depend on your own TV subscriptions. |
| Full-size TiVo VOX S6V or LUX S6V-BL remote | The supported physical remote. Check the model under the battery cover before buying. |
| Bluetooth-capable Linux host | A Raspberry Pi Zero 2 W with power supply and microSD is a tested bridge option. A suitable existing Linux host works too. Needed only for physical Bluetooth remotes. |
| MQTT broker | Software that carries remote button presses to Home Assistant. Reuse one if you already have it. |

The Home Assistant and Channels DVR servers do not need to be separate physical machines if your chosen installation supports running both reliably. Start with existing hardware and one room. Extra bridge Pis are only needed where Bluetooth coverage requires them.

**Important:** CHaRM itself is not a DVR and doesn't provide TV channels, subscriptions or a streaming service. Channels DVR is a separate product and is optional if you just want a remote for your streaming device.

## Complete installation guide — start here

**Already using Home Assistant and Channels DVR?** Getting started with CHaRM is relatively straightforward: install the integration and configure one television. If Home Assistant is new to you, expect a steeper learning curve, particularly when adding a physical remote. The good news is that you'll be building a foundation you can use for much more than controlling your television. The step-by-step guide and AI companion prompt below can help you get started.

Don't try to install everything at once. The [complete installation and reference guide](SETUP.md#complete-installation-guide--start-here) walks through the steps below, with checkpoints and troubleshooting.

1. **Get your television working.** Connect your Apple TV or Android/Google TV device. If you want DVR features, install [Channels DVR](https://getchannels.com/dvr/) and test its client app.
2. **Set up Home Assistant.** Follow the [official installation guide](https://www.home-assistant.io/installation/) if you're new, then add and test the [Apple TV](https://www.home-assistant.io/integrations/apple_tv/) or [Android TV Remote](https://www.home-assistant.io/integrations/androidtv_remote/) integration. Android also needs [ADB for app launching](docs/ANDROID_TV_SETUP.md).
3. **Install CHaRM.** Use HACS to install the integration, create the household and configure one TV. Test the phone remote first. See [first-room setup](docs/ALPHA_INSTALL.md).
4. **Add a physical TiVo remote, if desired.** Set up MQTT, prepare the Pi or Linux host and follow the [remote bridge installation and pairing instructions](bridge/README.md). Verify the Linux power-button protections before pressing Power.
5. **Expand only after the first room works.** Add favorites, more TVs and remotes, or [Alexa voice control](docs/ALEXA_MIGRATION.md). Optional Android monitoring is a separate helper, not required for basic control.

### Install with HACS

[![Open this repository in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=srhunt-cyber&repository=ha-charm&category=integration)

CHaRM is a **custom HACS repository**, not in the default catalog. If needed, [install HACS first](https://www.hacs.xyz/docs/use/download/download/).

1. In HACS, open **Custom repositories** and add `https://github.com/srhunt-cyber/ha-charm` as an **Integration**.
2. Download the [latest stable release](https://github.com/srhunt-cyber/ha-charm/releases/latest).
3. Restart Home Assistant.
4. Open **Settings → Devices & services → Add integration → CHaRM**. Create **Household settings**, then add your television.
5. Open CHaRM in the sidebar and configure favorites and optional Channels DVR information.

For device-specific prerequisites, manual installation, or further configuration, see [the detailed guide](SETUP.md#install-with-hacs).

## Use AI as your installation companion

You don't have to learn all the terminology before getting started. If you're comfortable spending some time on the setup but don't know where to begin, try opening a new conversation in ChatGPT or another AI assistant that can read public GitHub repositories. Use it alongside the documentation, not instead of it.

Copy and paste this prompt into a fresh chat:

```text
I'd like to replace my TiVo with Channels DVR and CHaRM while
keeping my familiar TiVo remote. I'm starting from scratch
unless I tell you otherwise.

Project: https://github.com/srhunt-cyber/ha-charm
Setup guide: https://github.com/srhunt-cyber/ha-charm/blob/main/SETUP.md
Remote bridge: https://github.com/srhunt-cyber/ha-charm/tree/main/bridge

Please read the current README, setup guide and relevant
linked documentation before recommending anything. If you
cannot access the files, ask me to paste the relevant text.

First, ask what equipment I already own, what operating
systems I use, whether I have Home Assistant, Channels DVR
and MQTT, and which TiVo remote model I have. Help me decide
what I actually need to buy or install. Don't assume I have
the developer's equipment or network.

Then guide me through one TV, one small step at a time.
Explain unfamiliar terms in plain English and tell me
exactly which device to use, what to click or type, and
what successful output should look like. Wait for me to
confirm each checkpoint before moving on.

Use the documented commands for my actual OS and versions.
Verify that each source and command matches the current
official project instructions. Do not invent commands or
ask me to reset working equipment, erase files, disable
network security or bypass the remote's power protections.
Start with read-only checks when troubleshooting. Ask before
making changes to existing services or configuration.

If something fails, ask me for the sanitized output and
troubleshoot it before continuing. Keep my existing TV setup
working until the new one has been tested.
```

An AI assistant can explain a screen, help interpret a terminal message or tailor the next documented step to your equipment. It cannot automatically verify your home network or guarantee the instructions are correct. Review commands before running them; never share passwords, tokens, private keys or unredacted logs. Read the actual bridge safety instructions before testing Power.

## Use a TiVo remote with Apple TV, with or without Channels DVR

The supported VOX and LUX remotes pair with a Linux Bluetooth host, not directly with Apple TV. CHaRM then routes the button events to your assigned room. The remote can control navigation, playback and configured power/volume equipment even without Channels DVR. Guide and numeric tuning require a configured Channels lineup.

Other TiVo remote models, including the smaller TiVo Stream 4K remote, have not been verified. For compatibility, pairing and button mapping, read the [remote guide](SETUP.md#use-a-tivo-remote-with-apple-tv-with-or-without-channels-dvr) and [bridge documentation](bridge/README.md).

## Supported playback devices

- Apple TV
- Android TV and Google TV streamers (including TiVo Stream 4K and NVIDIA Shield)
- Compatible Android TV / Google TV televisions

LG webOS, Samsung Tizen and Roku are not direct CHaRM Channels playback devices; you can still use those TV screens with an external supported streaming box. A cast-only Chromecast is not the same as Chromecast with Google TV. [Device details and prerequisites](SETUP.md#supported-playback-devices).

## Documentation

<a name="physical-remotes-v030"></a>

| Guide | Contents |
| --- | --- |
| [Complete installation and reference guide](SETUP.md) | The full step-by-step setup, configuration, detailed features, compatibility and troubleshooting. |
| [First room walkthrough](docs/ALPHA_INSTALL.md) | Install CHaRM and test your first TV. |
| [Prerequisites](docs/PREREQUISITES.md) | Home Assistant device integrations and requirements. |
| [Physical remotes](bridge/README.md) | Pi setup, Bluetooth pairing, MQTT and safety checks. |
| [Android TV setup](docs/ANDROID_TV_SETUP.md) | Android TV / Google TV and ADB. |
| [Alexa](docs/ALEXA_MIGRATION.md) | Optional room-aware voice control. |
| [Android monitoring](docs/ANDROID_COMPANION.md) | Optional playback monitoring and recovery companion. |
| [Architecture](docs/ARCHITECTURE.md) | How the components work together. |
| [Other settings and features](SETUP.md#features) | Favorites, sleep timers, volume, TV shortcuts and available Home Assistant actions. |

## Compatibility and support

CHaRM has been used in my home on Apple TV and Android TV with several televisions. Each household's equipment and integrations are different; this is not a guarantee of compatibility with every model. See the [release notes](https://github.com/srhunt-cyber/ha-charm/releases) for version-specific testing and limitations.

If you run into an issue, [open a GitHub issue](https://github.com/srhunt-cyber/ha-charm/issues) with your CHaRM and Home Assistant versions, equipment, last successful step and sanitized error output. Please do not post credentials or personal network information.

MIT licensed. Unofficial community software, not affiliated with Channels DVR/Fancy Bits, TiVo, Apple, Google, DIRECTV, Xfinity or Home Assistant.
