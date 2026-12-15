# CHaRM — first-household installation guide

Start with one room. Back up Home Assistant and pair your streamer, TV and receiver as applicable. Check the [prerequisites](PREREQUISITES.md) before installation. Android TV and Google TV rooms require a separate Android Debug Bridge launcher. Alexa is optional.

**Apple TV without Channels DVR** works with the Apple TV integration alone for navigation and playback. Leave the household DVR address, Channels client IP and default channel blank. Skip lineup refresh and client mapping. If the form asks where Channels runs, choose the device you want to control.

## 1. Identify your playback device

| Device | CHaRM setup selection | HA entities to use |
| --- | --- | --- |
| Apple TV | Apple TV + television | Apple TV media player + Apple TV remote |
| Android/Google TV streaming **box** (NVIDIA Shield, Google TV Streamer, Chromecast with Google TV, TiVo Stream 4K, etc.) | Android / Google TV streaming box | Android TV Remote media player + Android TV Remote remote |
| Smart TV with built-in Android TV or Google TV (Sony, TCL, etc.) | Built-in Android / Google TV | Android TV Remote or compatible Sony Bravia TV media player + remote |
| LG webOS, Samsung Tizen, Roku or other TV using a separate Apple TV/Android streamer | Select the **external streamer** type | The streamer's media player/remote; optionally the physical TV power/volume entities |

**Do not confuse Google Cast with Android TV Remote.** A Chromecast *with Google TV* runs Android/Google TV apps. A Google Cast `media_player` is a casting endpoint and should not be the CHaRM playback player when the same device has an Android TV Remote entity. A cast-only Chromecast that cannot install Channels is not a supported playback streamer.

## 2. Install the integration

1. Reserve stable device IPs and verify existing HA device integrations using the [prerequisite checklist](PREREQUISITES.md).
2. Install through HACS: add `https://github.com/srhunt-cyber/ha-charm` as a custom **Integration** repository, download the latest stable release for dashboard control or [v0.3.0a5](https://github.com/srhunt-cyber/ha-charm/releases/tag/v0.3.0a5) for the [TiVo Remote Bridge](https://github.com/srhunt-cyber/ha-charm/tree/main/bridge), and restart Home Assistant Core. See the [README](../README.md#install-with-hacs) for the one-click link.
3. Alternatively, download the published release and copy the entire `custom_components/charm/` folder to `/config/custom_components/charm/`, then restart Core.
4. Open **Settings → Devices & services → Add integration → CHaRM**. Choose **Household settings** first; create it once.
5. Add each television using **Add television**. Start with one room and verify its controls.
6. **Only for Channels DVR**, open CHaRM in the sidebar. Use the settings gear to configure the DVR hostname/IP, refresh the lineup, select favorites, and map discovered clients. Start live TV on each client to discover it.

The repository is public, but CHaRM is not yet in the default HACS catalog.

## 3. Fill in the room configuration

The configuration is organized by what each device **does**, not its brand:

| Field | Meaning |
| --- | --- |
| Room name | Your own label such as Living Room |
| Playback device | Apple TV, Android/Google TV streaming box, or integrated Android/Google TV |
| Playback media player | The media player for your Apple TV or Android TV device |
| Normal navigation remote | The matching Apple TV / Android TV Remote / Sony Bravia remote; not ADB |
| Physical TV power/status (optional) | For external streaming boxes, a separate television remote or media_player |
| Volume control (optional) | TV speakers or AV receiver media_player |
| Remote command type | Standard for Apple TV and Android TV Remote; Sony direct only for the Sony Bravia TV HA integration |
| Power-state policy | Hybrid recommended initially; Observed and Inferred also available |
| Android Channels device IP (Channels only) | Private LAN IP of the *client box or TV running Channels*, not DVR server |
| Android Channels app package | Usually leave blank if defaults work; beta package is `com.getchannels.dvr.app.beta` |
| ADB app launcher (required for Android) | A **separate** Android Debug Bridge integration entity for full one-touch app launching |
| HDMI-CEC cold TV wake (optional) | Only for **external Android boxes** when the TV's own HA power command cannot wake it and CEC wake has been tested |
| Favorites | Use the CHaRM sidebar settings gear to configure household and room favorites. |

The streamer can be a different device from the physical TV. A built-in Android/Google TV usually needs **no separate TV entity** and **no HDMI source**.

### Android/Google TV app launch

Test app launching from the CHaRM panel. Some Google Play versions block Android TV Remote's app-launch mechanism. Configure the **Android Debug Bridge** integration separately, then choose its remote/media player in CHaRM's ADB field. Keep the regular navigation remote unchanged. See [Android/Google TV setup](ANDROID_TV_SETUP.md) for pairing, launch checks and security.

### Why the cold TV wake option is separate

Some TVs stop answering IP-control requests while powered off or appear `unavailable` to HA. **This is a device/power-settings behavior, not an LG-only limitation.** With an external Android/Google TV box, CHaRM can pulse that box's CEC power (OFF → 2 seconds → ON), then wait for the physical TV to report on. Use this only when verified to work and when normal power commands cannot wake your screen. Avoid enabling `unavailable = off` unless you have confirmed what the TV reports when off and when the network is down.

### Optional Channels DVR favorites — household defaults or independent TV lists

Open the CHaRM sidebar settings gear and configure the DVR server, refresh the lineup, then select household favorites from the available channels. Choose inherited, extended or custom favorites for each room. Existing rooms retain custom favorites until you change their mode. Keep each room's default Watch LIVE channel independent. Channel numbers depend on your own DVR lineup.

## 4. Verify the first room

1. Power the TV on and off using CHaRM. Confirm the physical screen (not just the streaming box) responds, especially when `unavailable`.
2. Navigate with arrows, OK and Back. Open an app and test Play and Pause.
3. If using Channels, open it from the player’s home screen.
4. For Channels only, tune a known **live** favorite and inspect the video on screen. On Android/Google TV, CHaRM requires the exact requested channel and `playing` reported twice by the Channels app API. On Apple TV, the deep link and playback are verified but the precise channel ID cannot be confirmed from HA.
5. Check volume through the actual TV or AVR. Test physical remote HDMI-CEC switching if an AVR is involved.
6. Check sidebar ON/OFF/app/program status. TiVo or other Android streamers may keep playing while their physical TV is off; this must not display as TV ON.
7. Restart Home Assistant Core and confirm the room's configuration persists, including the last live channel if applicable.
8. Add your next room. With Household configured, it defaults to inherited
   favorites. Without Household, it offers the previous nonconflicting
   one-time union from existing rooms. Test the Auto/Single/Nested appearance
   setting in the household Configure form.

## 5. Reloading, upgrading and troubleshooting

| Situation | Recommended action |
| --- | --- |
| Edit household favorites, start-screen mode, Alexa scenes or room order | Use the CHaRM sidebar settings gear for favorites and display preferences; use the native Household Configure form for room order and scene publishing. Existing TVs do not need re-creation. |
| Favorite override, ADB launcher or remote entity | Save the TV's CHaRM Configure form; that TV entry reloads |
| One room disconnected | Settings → Devices & services → CHaRM → room menu → Reload |
| Installed a new CHaRM Python version | Update via HACS (or replace the folder for manual installs) and restart Home Assistant Core |
| Dashboard shows older buttons/text after upgrade | Hard refresh the browser (cached JavaScript) |
| Android app launch reports launcher instead of Channels | Test ADB app launcher; confirm the configured ADB entity belongs to Android Debug Bridge |
| Android API fails at port 57000 | Confirm the client box IP, Channels app running, and `http://DEVICE_IP:57000/api/status` from your LAN |
| No exact channel confirmation | Confirm a real live channel number, the Channels app's access to its DVR, and correct client IP |
| TV can only wake from the physical remote | Check device IP control/standby settings and HDMI-CEC before enabling the cold-wake workaround |

CHaRM is deliberately not a DVR setup wizard, device-pairing replacement or native application for non-Android TVs.

## Testing and issue reports

Please report: CHaRM version, HA Core version, streaming platform, actual HA integration names (Apple TV, Android TV Remote, Sony Bravia TV, Android Debug Bridge), whether Channels is built-in or runs on an HDMI streamer, and the observed error. Never share authentication tokens, device credentials or full public IP information.

### Alexa voice prerequisites

CHaRM's **tested source-aware Alexa feature needs two distinct integrations**:
[Home Assistant Cloud / Nabu Casa's Alexa connection](https://www.home-assistant.io/cloud/alexa/)
for exposing CHaRM scenes to Alexa, and
[Alexa Devices](https://www.home-assistant.io/integrations/alexa_devices/)
to provide the source Echo's `event.*_voice_event`. These do not replace
each other. After enabling **Publish CHaRM Alexa scenes** in the Household
entry, assign Alexa Devices voice-event entities per television, then
explicitly enable live voice routing for each room. Expose the CHaRM
scenes in Nabu Casa's Alexa settings and discover them in Alexa.
CHaRM does **not** automatically create or guarantee all Alexa Routines.
Neither Alexa integration is needed for normal dashboard operation.

The independent [Channels Android MQTT companion](ANDROID_COMPANION.md)
is optional; it contributes playback metadata and maintenance telemetry
but is not needed for basic TV control.

Unofficial community software, not affiliated with Channels DVR/Fancy Bits, Apple, Google, Sony, TiVo or Home Assistant.
