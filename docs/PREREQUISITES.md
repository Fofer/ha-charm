# CHaRM prerequisites — installation checklist

Pair and test your playback device in Home Assistant first. Apple TV navigation and playback work without Channels DVR, Alexa, ADB or MQTT. New Android TV and Google TV rooms require an ADB launcher.

For a physical TiVo remote, add the [Remote Bridge](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge), the CHaRM physical remote preview, a Bluetooth Linux host, an MQTT broker and Home Assistant's MQTT integration.

## Base TV control — required

1. **Home Assistant** with a functioning custom-integrations installation
   (tested against the HA Core 2026.11 family). Make a backup before installing.
2. The **appropriate Home Assistant playback-device integration**, already
   paired and exposing a working media player **and remote**:
   - [Apple TV](https://www.home-assistant.io/integrations/apple_tv/) for
     tvOS clients, with its `media_player.*` and `remote.*`.
   - [Android TV Remote](https://www.home-assistant.io/integrations/androidtv_remote/)
     for Android TV/Google TV boxes and supported TVs, with its
     `media_player.*` and `remote.*`.
   - [Sony Bravia TV](https://www.home-assistant.io/integrations/braviatv/)
     is an optional alternative for supported built-in Sony TV control;
     use CHaRM's Sony direct remote profile only when its remote entity
     actually comes from that integration.
   - A separate **physical TV** integration (LG webOS, Sony, etc.) may be
     configured for power feedback, plus a **receiver/audio** integration
     for volume where applicable. These are required only if you want
     CHaRM to control those separate devices. The TV's network and
     standby/HDMI-CEC behavior vary by model.
3. A stable network path between Home Assistant and each device.

## Optional Channels DVR features

For Guide, Watch LIVE and numeric tuning, set up a Channels DVR server and install the Channels app on the players you use for live TV. CHaRM can retrieve your lineup from the server. For Channels on Android TV or Google TV, enter the player's LAN IP for the client API on TCP port 57000. Keep the DVR server address separate.

**Important:** A Google Cast/Chromecast `media_player` does **not** replace
the Android TV Remote `media_player`. A Chromecast **with Google TV** can
run Channels; a cast-only Chromecast with no installed Channels app cannot
act as this integration's Android TV client.

## Network preparation — strongly recommended

Reserve each device's LAN IP in your router's DHCP settings (sometimes called fixed IP or DHCP reservation). This keeps addresses stable without manually assigning static addresses on the devices. If you use manually assigned addresses instead, avoid DHCP pool conflicts.

| Device | What to record |
| --- | --- |
| Channels DVR server | Reachable hostname or IP; TCP 8089 |
| Android / Google TV Channels client | Private LAN IP; TCP 57000 for Channels and the authorized ADB connection |
| Apple TV Channels client | Stable LAN IP for DVR client mapping and compatible extended transport controls |
| Physical TV and AVR | Stable IP if their HA integrations use IP control |

Home Assistant must be able to reach these devices across any VLAN or trusted VPN used. DVR connectivity from the streaming app alone does not establish HA-to-client connectivity. If an address changes, update the corresponding HA integration and CHaRM client configuration or mapping as needed.

## Android app launching — required for CHaRM Android rooms

Install Home Assistant's separate
[**Android Debug Bridge** integration](https://www.home-assistant.io/integrations/androidtv/)
(**ADB**; HA integration domain `androidtv`) for every Android / Google TV room. Normal navigation and power may work even when app launching requires ADB. CHaRM supports an ADB
`remote.*` or compatible `media_player.*` as a launcher, while continuing
to use the **normal Android TV Remote** integration for D-pad keys.

- Enable Developer options (often Settings → About → repeatedly select Build), then enable network debugging on the **Android TV/Google TV device** according to its OS version. Accept Home Assistant's debugging authorization prompt. See the [Android setup guide](ANDROID_TV_SETUP.md).
- ADB authorization from another computer or a separate monitoring service
  does **not** automatically authorize Home Assistant.
- Do **not** expose ADB port 5555, or the Channels app's client API port
  57000, to the public Internet. Use trusted local connectivity.

**ADB is required for full CHaRM Android / Google TV functionality, not for Apple TV.** Without ADB, some devices require manually opening Channels before tuning works. Existing rooms remain usable until their settings are edited. Do not configure an ADB
remote as CHaRM's normal navigation remote.

## Alexa voice control — two separate Home Assistant integrations

The following are needed for CHaRM's **tested household Alexa scenes and
per-Echo voice routing**. Neither is needed for basic TV remote control.

1. [**Home Assistant Cloud (Nabu Casa) with Amazon Alexa**](https://www.home-assistant.io/cloud/alexa/)
   — connects Alexa to Home Assistant and lets you **expose CHaRM's scene
   entities** to Alexa. Enable Alexa in Home Assistant's voice-assistant
   configuration, link the appropriate Alexa account, choose which CHaRM
   scenes to expose, and allow Alexa to discover them. The separate manual
   [Alexa Smart Home skill](https://www.home-assistant.io/integrations/alexa.smart_home/)
   is a possible non-Cloud route, but this alpha's guided/tested setup uses
   Nabu Casa.
2. [**Alexa Devices**](https://www.home-assistant.io/integrations/alexa_devices/)
   — separately connects the physical Echo devices to Home Assistant
   and provides **`event.*_voice_event` entities**. CHaRM uses those
   events to determine **which Echo heard the voice request**, so it can
   route a household scene to the right TV. Select the *event entities*,
   not Echo media players, in each CHaRM room. This is the HA **Alexa
   Devices** integration, not the third-party Alexa Media Player add-on.

**Both parts play different roles:** Nabu Casa/Alexa makes the scene
callable **from Alexa**, while Alexa Devices provides **source-Echo
attribution**. Installing one does not provide the other's function.

Once the integrations are working:
- Open the single **CHaRM Household** configuration and enable
  **Publish CHaRM Alexa scenes**. A household favorite automatically
  contributes one stable-name scene; a TV-specific favorite can supply
  an alternate channel number for that room.
- Assign each room's Alexa Devices `event.*_voice_event` entities and
  explicitly enable **Live Alexa voice control** for that room. Unassigned
  Echos cannot be guessed safely.
- Expose the CHaRM scenes via Home Assistant Cloud/Alexa, run Alexa device
  discovery if necessary, and configure any desired Alexa Routines.
  CHaRM creates Home Assistant scenes, but cannot guarantee automatic
  Amazon-side discovery or create all Alexa Routines for you.

**Alexa privacy:** CHaRM uses voice-event timing for attribution and
should never need your spoken command transcripts or Alexa passwords.

## Optional monitoring extras

The independent [Channels Android MQTT companion](ANDROID_COMPANION.md)
can enhance sidebar now-playing information and provide device monitoring.
It is **not required** for tuning, power, Apple TV, Android TV, or Alexa scenes.
The companion and Remote Bridge can share an MQTT broker.

## Quick verification before CHaRM setup

In Home Assistant's **Developer Tools → States**, confirm the streamer
`media_player.*`, normal `remote.*`, optional TV/receiver entities, and
(if you use Alexa voice) each Echo's `event.*_voice_event` all exist.
For ADB, confirm the separate Android Debug Bridge entity is authorized,
then verify it can open an installed app. Test each room's
power and remote keys directly before asking CHaRM to combine them.

Continue with [CHaRM installation](ALPHA_INSTALL.md).
