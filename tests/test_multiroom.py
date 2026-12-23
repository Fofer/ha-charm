"""Multi-room isolation test with minimal fake Home Assistant dependencies.

This tests room behavior offline; real HA config entry/runtime testing is separate.
"""

from __future__ import annotations

import asyncio
import pytest
import importlib
import sys
import types
from pathlib import Path


class DummyServices:
    def __init__(self):
        self.calls = []
        self.failures = {}

    def has_service(self, domain, action):
        return True

    async def async_call(self, domain, action, data, blocking=True):
        self.calls.append((domain, action, data))
        await asyncio.sleep(0)
        failure = self.failures.get(
            (domain, action, data.get("entity_id"))
        )
        if failure is not None:
            raise ValueError(failure)


class DummyConfigEntries:
    def __init__(self):
        self.entries = {}
        self.updates = []

    def async_get_entry(self, entry_id):
        return self.entries.get(entry_id)

    def async_update_entry(self, entry, *, options):
        entry.options = dict(options)
        self.updates.append((entry.entry_id, dict(options)))


class DummyStates:
    def get(self, entity):
        return None


class DummyHass:
    def __init__(self):
        self.data = {"charm": {"rooms": {}, "household": None}}
        self.services = DummyServices()
        self.states = DummyStates()
        self.config_entries = DummyConfigEntries()


def _room_type():
    """Isolate CHaRM pure room behavior without installing HA in CI."""
    root = Path(__file__).resolve().parents[1] / "custom_components" / "charm"
    package_name = "charm_offline_multiroom"
    pkg = types.ModuleType(package_name)
    pkg.__path__ = [str(root)]
    sys.modules[package_name] = pkg

    home = types.ModuleType("homeassistant")
    home.__path__ = []
    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = DummyHass
    errors = types.ModuleType("homeassistant.exceptions")
    errors.HomeAssistantError = type("HomeAssistantError", (Exception,), {})
    sys.modules["homeassistant"] = home
    sys.modules["homeassistant.core"] = core
    sys.modules["homeassistant.exceptions"] = errors

    components = types.ModuleType("homeassistant.components")
    components.__path__ = []
    media_player = types.ModuleType("homeassistant.components.media_player")
    media_player.MediaPlayerEntityFeature = types.SimpleNamespace(VOLUME_SET=4)
    sys.modules[components.__name__] = components
    sys.modules[media_player.__name__] = media_player

    helpers = types.ModuleType("homeassistant.helpers")
    helpers.__path__ = []
    reg = types.ModuleType("homeassistant.helpers.entity_registry")

    class DummyEntityRegistry:
        def __init__(self, hass):
            self.hass = hass

        def async_get(self, entity_id):
            platforms = getattr(self.hass, "entity_platforms", {})
            return (
                types.SimpleNamespace(platform=platforms[entity_id])
                if entity_id in platforms else None
            )

    reg.async_get = DummyEntityRegistry
    sys.modules["homeassistant.helpers"] = helpers
    sys.modules["homeassistant.helpers.entity_registry"] = reg
    helpers.entity_registry = reg

    fake_channels = types.ModuleType(package_name + ".channels")

    class FakeChannelsClient:
        def __init__(self, room):
            self.room = room

        async def tune(self, number):
            await asyncio.sleep(0.02)
            return (
                "verified_channel"
                if self.room.streamer_type in ("android_tv", "integrated_android_tv")
                else "playback_confirmed_channel_unverified"
            )

    fake_channels.ChannelsClient = FakeChannelsClient
    fake_channels.CHANNELS_APP_IDS = frozenset({
        "com.getchannels.dvr", "com.getchannels.dvr.app",
        "com.getchannels.dvr.app.beta",
    })
    sys.modules[package_name + ".channels"] = fake_channels
    return importlib.import_module(package_name + ".room").CharmRoom


def test_two_rooms_are_completely_independent():
    CharmRoom = _room_type()
    hass = DummyHass()
    apple = CharmRoom(hass, "family_room", "entry_a", {
        "name": "Family Room",
        "streamer_type": "apple_tv",
        "streamer_media": "media_player.family_atv",
        "streamer_remote": "remote.family_atv",
        "favorites": "CBS|2.1",
    })
    android = CharmRoom(hass, "kitchen", "entry_b", {
        "name": "Kitchen",
        "streamer_type": "android_tv",
        "streamer_media": "media_player.kitchen_android",
        "streamer_remote": "remote.kitchen_android",
        "favorites": "ESPN|9068",
    })

    asyncio.run(_run_both(apple, android))

    assert apple.last_channel == "2.1"
    assert android.last_channel == "6073"
    assert apple.tune_status == "playback_confirmed_channel_unverified"
    assert android.tune_status == "verified_channel"
    assert apple.favorites == [{"name": "CBS", "number": "2.1"}]
    assert android.favorites == [{"name": "ESPN", "number": "9068"}]
    assert apple._tune_lock is not android._tune_lock

    ids = [
        call[2].get("entity_id")
        for call in hass.services.calls
        if call[0] == "remote"
    ]
    assert "remote.family_atv" in ids
    assert "remote.kitchen_android" in ids


async def _run_both(a, b):
    await asyncio.gather(a.async_tune("2.1"), b.async_tune("6073"))


def test_watch_uses_default_channel_without_previous_tune():
    CharmRoom = _room_type()
    hass = DummyHass()
    room = CharmRoom(hass, "other_bedroom", "entry_c", {
        "name": "Other Bedroom",
        "streamer_type": "apple_tv",
        "streamer_media": "media_player.other_atv",
        "streamer_remote": "remote.other_atv",
        "default_channel": "5.1",
    })
    asyncio.run(room.async_watch())
    assert room.last_channel == "5.1"



def test_integrated_sony_has_one_power_device_and_native_keys():
    CharmRoom = _room_type()
    hass = DummyHass()
    sony = CharmRoom(hass, "sony_native", "entry_s", {
        "name": "Sony Native",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "sony_bravia",
        "streamer_media": "media_player.sony_bravia",
        "streamer_remote": "remote.sony_bravia",
        "favorites": "ABC|7.1",
    })

    async def run():
        await sony.async_power_on()
        await sony.async_send_key("select")
        await sony.async_launch_app("Channels")
        await sony.async_tune("7.1")
        await sony.async_power_off()

    asyncio.run(run())
    assert sony.tv_entity == "media_player.sony_bravia"
    assert sony.last_channel == "7.1"
    assert sony.tune_status == "verified_channel"
    media_calls = [
        (action, data) for domain, action, data in hass.services.calls
        if domain == "media_player"
    ]
    assert [action for action, data in media_calls if action == "turn_on"] == [
        "turn_on", "turn_on"
    ]  # explicit on and launch_app; tuning skips redundant wake on already-on TV
    assert sum(action == "turn_off" for action, _ in media_calls) == 1
    assert any(
        action == "play_media" and data.get("media_content_id") == "Channels"
        for action, data in media_calls
    )
    assert any(
        domain == "remote" and action == "send_command"
        and data.get("command") == "Confirm"
        for domain, action, data in hass.services.calls
    )
    assert not any(
        action == "select_source" for action, data in media_calls
    )


def test_external_android_room_remains_separate_from_integrated():
    CharmRoom = _room_type()
    hass = DummyHass()
    integrated = CharmRoom(hass, "native", "native_id", {
        "name": "Native", "streamer_type": "integrated_android_tv",
        "streamer_media": "media_player.tv",
        "streamer_remote": "remote.tv",
        "remote_profile": "android_tv",
    })
    box = CharmRoom(hass, "box", "box_id", {
        "name": "Box", "streamer_type": "android_tv",
        "streamer_media": "media_player.box",
        "streamer_remote": "remote.box",
    })
    assert integrated.tv_entity == "media_player.tv"
    assert box.tv_entity is None
    assert integrated._tune_lock is not box._tune_lock


def test_android_tv_remote_launches_channels_by_package_id():
    CharmRoom = _room_type()
    hass = DummyHass()
    sony = CharmRoom(hass, "bar_android_remote", "bar_e", {
        "name": "Bar Android TV Remote",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.bar",
        "streamer_remote": "remote.bar",
    })
    asyncio.run(sony.async_launch_app("Channels"))
    assert any(
        dom == "media_player"
        and action == "play_media"
        and data["media_content_id"] == "com.getchannels.dvr.app"
        and data["media_content_type"] == "app"
        for dom, action, data in hass.services.calls
    )


def test_external_tivo_launches_channels_beta_by_activity():
    CharmRoom = _room_type()
    hass = DummyHass()
    tivo = CharmRoom(hass, "master", "master_tivo", {
        "name": "Master",
        "streamer_type": "android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.mbr4k_tivo",
        "streamer_remote": "remote.mbr4k_tivo",
        "channels_app": "com.getchannels.dvr.app.beta",
    })
    asyncio.run(tivo.async_launch_app("Channels"))
    assert any(
        d == "remote" and a == "turn_on"
        and data["entity_id"] == "remote.mbr4k_tivo"
        and data.get("activity") == "com.getchannels.dvr.app.beta"
        for d, a, data in hass.services.calls
    )
    assert not any(
        d == "media_player" and a == "play_media"
        for d, a, _ in hass.services.calls
    )


def test_tivo_launch_after_power_on_does_not_repeat_tv_power():
    CharmRoom = _room_type()
    hass = DummyHass()
    tivo = CharmRoom(hass, "kitchen", "kitchen_id", {
        "name": "Kitchen",
        "streamer_type": "android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.kitchen4k_tivo",
        "streamer_remote": "remote.kitchen4k_tivo",
        "tv_entity": "media_player.lg_webos_tv_43un7300aud",
        "channels_app": "com.getchannels.dvr.app.beta",
    })

    async def run():
        await tivo.async_power_on()
        await tivo.async_launch_app("Channels")
    asyncio.run(run())

    assert sum(
        d == "media_player" and a == "turn_on"
        and call["entity_id"] == "media_player.lg_webos_tv_43un7300aud"
        for d, a, call in hass.services.calls
    ) == 1
    assert sum(
        d == "remote" and a == "turn_on"
        and call.get("activity") == "com.getchannels.dvr.app.beta"
        for d, a, call in hass.services.calls
    ) == 1


def test_tivo_adb_uses_beta_package_not_stable_package():
    CharmRoom = _room_type()
    hass = DummyHass()
    tivo = CharmRoom(hass, "master", "master_tivo_adb", {
        "name": "Master",
        "streamer_type": "android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.mbr4k_tivo",
        "streamer_remote": "remote.mbr4k_tivo",
        "channels_app": "com.getchannels.dvr.app.beta",
        "android_adb_media": "remote.master_adb",
    })
    asyncio.run(tivo.async_launch_app("Channels"))
    assert any(
        d == "remote" and a == "send_command"
        and data["entity_id"] == "remote.master_adb"
        and data.get("command") ==
        "monkey -p com.getchannels.dvr.app.beta "
        "-c android.intent.category.LEANBACK_LAUNCHER 1"
        for d, a, data in hass.services.calls
    )


def test_bravia_native_uses_app_title_and_override():
    CharmRoom = _room_type()
    hass = DummyHass()
    sony = CharmRoom(hass, "bar_native", "bar_native_e", {
        "name": "Bar Native",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "sony_bravia",
        "streamer_media": "media_player.bar",
        "streamer_remote": "remote.bar",
    })
    assert sony.app_identifier("Channels") == "Channels"
    sony.config["channels_app"] = "Custom Channels App"
    asyncio.run(sony.async_launch_app("Channels"))
    assert any(
        dom == "media_player"
        and action == "play_media"
        and data["media_content_id"] == "Custom Channels App"
        for dom, action, data in hass.services.calls
    )


def test_optional_adb_launcher_uses_explicit_channels_activity():
    CharmRoom = _room_type()
    hass = DummyHass()
    sony = CharmRoom(hass, "bar_adb", "bar_adb_e", {
        "name": "Bar ADB",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.bar_remote",
        "streamer_remote": "remote.bar_remote",
        "android_adb_media": "media_player.bar_adb",
    })
    asyncio.run(sony.async_launch_app("Channels"))
    assert any(
        dom == "androidtv"
        and action == "adb_command"
        and data["entity_id"] == "media_player.bar_adb"
        and data["command"] ==
            "monkey -p com.getchannels.dvr.app "
            "-c android.intent.category.LEANBACK_LAUNCHER 1"
        for dom, action, data in hass.services.calls
    )
    assert not any(
        dom == "media_player" and action == "play_media"
        for dom, action, _ in hass.services.calls
    )


def test_optional_adb_remote_launcher_supports_remote_only_entities():
    CharmRoom = _room_type()
    hass = DummyHass()
    sony = CharmRoom(hass, "bar_adb_remote", "bar_adb_remote_e", {
        "name": "Bar ADB remote only",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.basement_bar_sony",
        "streamer_remote": "remote.basement_bar_sony",
        "android_adb_media": "remote.bar_bar_sony_tv",
    })
    asyncio.run(sony.async_launch_app("Channels"))
    command = (
        "monkey -p com.getchannels.dvr.app "
        "-c android.intent.category.LEANBACK_LAUNCHER 1"
    )
    assert any(
        dom == "remote"
        and action == "send_command"
        and data.get("entity_id") == "remote.bar_bar_sony_tv"
        and data.get("command") == command
        for dom, action, data in hass.services.calls
    )
    assert not any(
        dom == "androidtv" and action == "adb_command"
        for dom, action, _ in hass.services.calls
    )


def test_default_android_tv_navigation_still_uses_android_tv_remote():
    CharmRoom = _room_type()
    hass = DummyHass()
    room = CharmRoom(hass, "bar", "bar_test", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.basement_bar",
        "streamer_remote": "remote.basement_bar_sony_xbr_49x800h",
        "android_adb_media": "remote.bar_bar_sony_tv",
        "adb_navigation": False,
    })
    asyncio.run(room.async_send_key("up"))
    asyncio.run(room.async_send_key("select"))
    commands = [(d, a, v) for d, a, v in hass.services.calls if a == "send_command"]
    assert ("remote", "send_command", {
        "entity_id": "remote.basement_bar_sony_xbr_49x800h",
        "command": "DPAD_UP",
    }) in commands
    assert ("remote", "send_command", {
        "entity_id": "remote.basement_bar_sony_xbr_49x800h",
        "command": "DPAD_CENTER",
    }) in commands


def test_adb_navigation_option_routes_arrows_and_ok_to_adb_remote():
    CharmRoom = _room_type()
    hass = DummyHass()
    room = CharmRoom(hass, "bar", "bar_test", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.basement_bar",
        "streamer_remote": "remote.basement_bar_sony_xbr_49x800h",
        "android_adb_media": "remote.bar_bar_sony_tv",
        "adb_navigation": True,
    })
    async def keys():
        await room.async_send_key("down")
        await room.async_send_key("select")
        await room.async_send_key("back")
        await room.async_send_key("channel_up")
    asyncio.run(keys())
    commands = [
        data for domain, action, data in hass.services.calls
        if domain == "remote" and action == "send_command"
    ]
    assert [data["entity_id"] for data in commands] == [
        "remote.bar_bar_sony_tv",
        "remote.bar_bar_sony_tv",
        "remote.bar_bar_sony_tv",
        "remote.basement_bar_sony_xbr_49x800h",
    ]
    assert [data["command"] for data in commands] == [
        "input keyevent 20", "input keyevent 23",
        "input keyevent 4", "CHANNEL_UP"
    ]


def test_adb_navigation_option_supports_legacy_adb_media_player():
    CharmRoom = _room_type()
    hass = DummyHass()
    room = CharmRoom(hass, "box", "box_test", {
        "name": "Box",
        "streamer_type": "android_tv",
        "streamer_media": "media_player.box",
        "streamer_remote": "remote.box",
        "android_adb_media": "media_player.box_adb",
        "adb_navigation": True,
    })
    asyncio.run(room.async_send_key("left"))
    assert ("androidtv", "adb_command", {
        "entity_id": "media_player.box_adb",
        "command": "input keyevent 21",
    }) in hass.services.calls


def test_adb_navigation_rejects_android_tv_remote_entity_with_actionable_error():
    CharmRoom = _room_type()
    hass = DummyHass()
    hass.entity_platforms = {
        "remote.basement_bar_sony_xbr_49x800h": "androidtv_remote",
        "remote.bar_bar_sony_tv": "androidtv",
    }
    sony = CharmRoom(hass, "bar", "bar_e", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.basement_bar",
        "streamer_remote": "remote.basement_bar_sony_xbr_49x800h",
        # Incorrectly choosing normal remote as an ADB launcher is
        # easy because both integrations create remote.* entities.
        "android_adb_media": "remote.basement_bar_sony_xbr_49x800h",
        "adb_navigation": True,
    })
    with pytest.raises(Exception, match="not Android Debug Bridge"):
        asyncio.run(sony.async_send_key("down"))
    assert not hass.services.calls


def test_adb_navigation_accepts_correct_registered_adb_remote():
    CharmRoom = _room_type()
    hass = DummyHass()
    hass.entity_platforms = {"remote.bar_bar_sony_tv": "androidtv"}
    sony = CharmRoom(hass, "bar", "bar_e", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.basement_bar",
        "streamer_remote": "remote.basement_bar_sony_xbr_49x800h",
        "android_adb_media": "remote.bar_bar_sony_tv",
        "adb_navigation": True,
    })
    asyncio.run(sony.async_send_key("down"))
    assert ("remote", "send_command", {
        "entity_id": "remote.bar_bar_sony_tv",
        "command": "input keyevent 20",
    }) in hass.services.calls


def test_app_launcher_rejects_wrong_integration_remote():
    CharmRoom = _room_type()
    hass = DummyHass()
    hass.entity_platforms = {
        "remote.basement_bar_sony_xbr_49x800h": "androidtv_remote",
    }
    sony = CharmRoom(hass, "bar", "bar_e", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.basement_bar",
        "streamer_remote": "remote.basement_bar_sony_xbr_49x800h",
        "android_adb_media": "remote.basement_bar_sony_xbr_49x800h",
    })
    with pytest.raises(Exception, match="ADB launcher.*not Android Debug Bridge"):
        asyncio.run(sony.async_launch_app("Channels"))
    assert not any(
        action == "send_command" for _, action, _ in hass.services.calls
    )


def test_android_remote_keycode_error_auto_uses_adb_and_updates_checkbox():
    CharmRoom = _room_type()
    hass = DummyHass()
    hass.entity_platforms = {
        "remote.bar_bar_sony_tv": "androidtv",
        "remote.basement_bar_sony_xbr_49x800h": "androidtv_remote",
    }
    hass.services.failures[
        ("remote", "send_command", "remote.basement_bar_sony_xbr_49x800h")
    ] = "Enum RemoteKeyCode has no value defined for name 'KEYCODE_DOWN'"
    entry = types.SimpleNamespace(entry_id="bar_e", options={"default_channel": "2.1"})
    hass.config_entries.entries["bar_e"] = entry

    room = CharmRoom(hass, "bar", "bar_e", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.basement_bar",
        "streamer_remote": "remote.basement_bar_sony_xbr_49x800h",
        "android_adb_media": "remote.bar_bar_sony_tv",
        "adb_navigation": False,
    })

    async def run():
        await room.async_send_key("down")
        await room.async_send_key("select")

    asyncio.run(run())
    commands = [
        (data["entity_id"], data["command"])
        for domain, action, data in hass.services.calls
        if domain == "remote" and action == "send_command"
    ]
    assert commands == [
        ("remote.basement_bar_sony_xbr_49x800h", "DPAD_DOWN"),
        ("remote.bar_bar_sony_tv", "input keyevent 20"),
        ("remote.bar_bar_sony_tv", "input keyevent 23"),
    ]
    assert room.config["adb_navigation"] is True
    assert entry.options == {
        "default_channel": "2.1",
        "adb_navigation": True,
    }
    assert hass.config_entries.updates == [
        ("bar_e", {"default_channel": "2.1", "adb_navigation": True})
    ]


def test_android_remote_success_does_not_auto_switch_to_adb():
    CharmRoom = _room_type()
    hass = DummyHass()
    room = CharmRoom(hass, "bar", "bar_e", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.bar",
        "streamer_remote": "remote.normal",
        "android_adb_media": "remote.adb",
        "adb_navigation": False,
    })
    asyncio.run(room.async_send_key("down"))
    assert room.config["adb_navigation"] is False
    assert hass.config_entries.updates == []
    assert hass.services.calls == [(
        "remote", "send_command",
        {"entity_id": "remote.normal", "command": "DPAD_DOWN"},
    )]


def test_adb_fallback_failure_does_not_save_checkbox():
    CharmRoom = _room_type()
    hass = DummyHass()
    hass.entity_platforms = {"remote.adb": "androidtv"}
    hass.services.failures[("remote", "send_command", "remote.normal")] = (
        "Enum RemoteKeyCode has no value defined for name 'KEYCODE_DOWN'"
    )
    hass.services.failures[("remote", "send_command", "remote.adb")] = (
        "ADB connection refused"
    )
    entry = types.SimpleNamespace(entry_id="bar_e", options={})
    hass.config_entries.entries["bar_e"] = entry
    room = CharmRoom(hass, "bar", "bar_e", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.bar",
        "streamer_remote": "remote.normal",
        "android_adb_media": "remote.adb",
        "adb_navigation": False,
    })
    with pytest.raises(Exception, match="ADB fallback also failed"):
        asyncio.run(room.async_send_key("down"))
    assert room.config["adb_navigation"] is False
    assert hass.config_entries.updates == []


def test_unrelated_remote_error_does_not_autoswitch():
    CharmRoom = _room_type()
    hass = DummyHass()
    hass.services.failures[("remote", "send_command", "remote.normal")] = (
        "connection timed out"
    )
    room = CharmRoom(hass, "bar", "bar_e", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "remote_profile": "android_tv",
        "streamer_media": "media_player.bar",
        "streamer_remote": "remote.normal",
        "android_adb_media": "remote.adb",
        "adb_navigation": False,
    })
    with pytest.raises(Exception, match="connection timed out"):
        asyncio.run(room.async_send_key("down"))
    assert room.config["adb_navigation"] is False
    assert hass.config_entries.updates == []


def test_apple_room_never_autoswitches_even_with_keycode_error():
    CharmRoom = _room_type()
    hass = DummyHass()
    hass.services.failures[("remote", "send_command", "remote.apple")] = (
        "Enum RemoteKeyCode has no value defined"
    )
    room = CharmRoom(hass, "apple", "apple_e", {
        "name": "Apple",
        "streamer_type": "apple_tv",
        "streamer_media": "media_player.apple",
        "streamer_remote": "remote.apple",
        "android_adb_media": "remote.adb",
        "adb_navigation": False,
    })
    with pytest.raises(Exception, match="RemoteKeyCode"):
        asyncio.run(room.async_send_key("down"))
    assert hass.config_entries.updates == []


def test_alexa_echo_mapping_is_room_local_and_observe_only():
    CharmRoom = _room_type()
    hass = DummyHass()
    bar = CharmRoom(hass, "bar", "bar_e", {
        "name": "Bar",
        "streamer_type": "integrated_android_tv",
        "streamer_media": "media_player.basement_bar",
        "streamer_remote": "remote.basement_bar_sony_xbr_49x800h",
        "alexa_echo_events": ["event.office_echo_voice_event"],
    })
    other = CharmRoom(hass, "other", "other_e", {
        "name": "Other",
        "streamer_type": "android_tv",
        "streamer_media": "media_player.other",
        "streamer_remote": "remote.other",
    })
    assert bar.as_dict()["alexa_echo_events"] == ["event.office_echo_voice_event"]
    assert bar.as_dict()["alexa_voice_routing"] == "observe_only"
    assert other.as_dict()["alexa_echo_events"] == []
    assert other.as_dict()["alexa_voice_routing"] == "observe_only"
    assert hass.services.calls == []


def test_channel_surfing_supersedes_inflight_tune_without_overlapping_commands(monkeypatch):
    """A slow Apple TV playback monitor cannot block a newer channel."""
    CharmRoom = _room_type()
    module = sys.modules[CharmRoom.__module__]
    starts = []
    cancelled = []

    class SlowChannels:
        def __init__(self, room):
            self.room = room

        async def tune(self, number):
            starts.append(number)
            try:
                if number == "2.1":
                    await asyncio.sleep(30)
                await asyncio.sleep(0)
            except asyncio.CancelledError:
                cancelled.append(number)
                raise
            return "playback_confirmed_channel_unverified"

    monkeypatch.setattr(module, "ChannelsClient", SlowChannels)
    hass = DummyHass()
    room = CharmRoom(hass, "media_room", "media_entry", {
        "name": "Media Room",
        "streamer_type": "apple_tv",
        "streamer_media": "media_player.basement_atv_2",
        "streamer_remote": "remote.basement_atv_2",
    })

    async def run():
        old = asyncio.create_task(room.async_tune("2.1"))
        await asyncio.sleep(0.01)
        new = asyncio.create_task(room.async_tune("5.1"))
        with pytest.raises(asyncio.CancelledError):
            await old
        await asyncio.wait_for(new, 1)

    asyncio.run(run())
    assert starts == ["2.1", "5.1"]
    assert cancelled == ["2.1"]
    assert room.last_channel == "5.1"
    assert room.tune_status == "playback_confirmed_channel_unverified"
    assert room._active_tune_task is None



def test_kitchen_lg_cold_wake_pulses_tivo_cec_not_direct_tv_power(monkeypatch):
    """Mirror the old Kitchen YAML: remote OFF, 2s, remote ON, await LG."""
    CharmRoom = _room_type()
    module = sys.modules[CharmRoom.__module__]
    real_sleep = asyncio.sleep
    delays = []

    async def fast_sleep(seconds):
        delays.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr(module.asyncio, "sleep", fast_sleep)
    hass = DummyHass()

    class States:
        state = "unavailable"
        def get(self, entity):
            if entity == "media_player.lg_webos_tv_43un7300aud":
                return types.SimpleNamespace(state=self.state, attributes={})
            return types.SimpleNamespace(state="on", attributes={})

    states = States()
    hass.states = states
    original_call = hass.services.async_call

    async def async_call(domain, action, data, blocking=True):
        await original_call(domain, action, data, blocking=blocking)
        if (domain, action, data["entity_id"]) == (
            "remote", "turn_on", "remote.kitchen4k_tivo"
        ):
            states.state = "on"
    hass.services.async_call = async_call

    kitchen = CharmRoom(hass, "kitchen", "kitchen_entry", {
        "name": "Kitchen", "streamer_type": "android_tv",
        "streamer_media": "media_player.kitchen4k_tivo",
        "streamer_remote": "remote.kitchen4k_tivo",
        "tv_entity": "media_player.lg_webos_tv_43un7300aud",
        "unavailable_is_off": True,
        "tv_wake_via_streamer_cec": True,
    })
    asyncio.run(kitchen.async_power_on())
    calls = [(d, a, c["entity_id"]) for d, a, c in hass.services.calls]
    assert calls == [
        ("remote", "turn_off", "remote.kitchen4k_tivo"),
        ("remote", "turn_on", "remote.kitchen4k_tivo"),
    ]
    assert 2 in delays
    assert kitchen.is_on is True


def test_kitchen_uses_normal_power_if_lg_is_already_on(monkeypatch):
    CharmRoom = _room_type()
    hass = DummyHass()
    hass.states = types.SimpleNamespace(
        get=lambda entity: types.SimpleNamespace(state="on", attributes={})
    )
    kitchen = CharmRoom(hass, "kitchen", "kitchen_entry", {
        "name": "Kitchen", "streamer_type": "android_tv",
        "streamer_media": "media_player.kitchen4k_tivo",
        "streamer_remote": "remote.kitchen4k_tivo",
        "tv_entity": "media_player.lg_webos_tv_43un7300aud",
        "unavailable_is_off": True, "tv_wake_via_streamer_cec": True,
    })
    asyncio.run(kitchen.async_power_on())
    assert not any(
        d == "remote" and a == "turn_off"
        for d, a, data in hass.services.calls
    )
    assert any(
        d == "media_player" and a == "turn_on"
        and data["entity_id"] == "media_player.lg_webos_tv_43un7300aud"
        for d, a, data in hass.services.calls
    )


def test_kitchen_failed_cec_wake_reports_problem_without_claiming_on(monkeypatch):
    CharmRoom = _room_type()
    module = sys.modules[CharmRoom.__module__]
    real_sleep = asyncio.sleep

    async def fast_sleep(_seconds):
        await real_sleep(0)
    monkeypatch.setattr(module.asyncio, "sleep", fast_sleep)
    hass = DummyHass()
    hass.states = types.SimpleNamespace(
        get=lambda entity: types.SimpleNamespace(
            state="unavailable", attributes={}
        )
    )
    kitchen = CharmRoom(hass, "kitchen", "kitchen_entry", {
        "name": "Kitchen", "streamer_type": "android_tv",
        "streamer_media": "media_player.kitchen4k_tivo",
        "streamer_remote": "remote.kitchen4k_tivo",
        "tv_entity": "media_player.lg_webos_tv_43un7300aud",
        "unavailable_is_off": True, "tv_wake_via_streamer_cec": True,
    })
    with pytest.raises(Exception, match="did not report on within 15s"):
        asyncio.run(kitchen.async_power_on())
    assert kitchen.inferred_on is None
    assert kitchen.is_on is False
    assert len([
        1 for d, a, _ in hass.services.calls
        if d == "remote" and a == "turn_off"
    ]) == 1


def test_cec_wake_disabled_does_not_pulse_tivo_remote():
    CharmRoom = _room_type()
    hass = DummyHass()
    kitchen = CharmRoom(hass, "kitchen", "kitchen_entry", {
        "name": "Kitchen", "streamer_type": "android_tv",
        "streamer_media": "media_player.kitchen4k_tivo",
        "streamer_remote": "remote.kitchen4k_tivo",
        "tv_entity": "media_player.lg_webos_tv_43un7300aud",
        "unavailable_is_off": True, "tv_wake_via_streamer_cec": False,
    })
    asyncio.run(kitchen.async_power_on())
    assert not any(
        d == "remote" and a == "turn_off"
        for d, a, _ in hass.services.calls
    )


def test_apple_guide_interrupts_pending_tune(monkeypatch):
    CharmRoom = _room_type()
    module = sys.modules[CharmRoom.__module__]
    events = []
    class SlowChannels:
        def __init__(self, room):
            self.room = room
        async def tune(self, number):
            events.append("tune")
            try:
                await asyncio.sleep(30)
            finally:
                events.append("cancelled")
        async def guide(self):
            events.append("guide")
    monkeypatch.setattr(module, "ChannelsClient", SlowChannels)
    room = CharmRoom(DummyHass(), "test", "entry", {
        "name": "Test", "streamer_type": "apple_tv",
        "streamer_media": "media_player.test", "streamer_remote": "remote.test",
    })
    async def run():
        old = asyncio.create_task(room.async_tune("2.1"))
        await asyncio.sleep(0.01)
        await asyncio.wait_for(room.async_guide(), 1)
        assert old.cancelled()
    asyncio.run(run())
    assert events == ["tune", "cancelled", "guide"]
    assert room.tune_status == "idle"


def test_video_favorite_dispatch_and_visibility():
    room_type = _room_type()
    hass = DummyHass()
    url = "https://youtu.be/dQw4w9WgXcQ?si=share"
    key = "video:" + url
    hass.data["charm"]["household"] = {"household_favorites": "Dog TV|" + key}
    config = {"name": "Living room", "favorites_mode": "inherit",
              "streamer_media": "media_player.living_room", "streamer_remote": "remote.atv"}
    apple = room_type(hass, "apple", "a", {**config, "streamer_type": "apple_tv"})
    android = room_type(hass, "android", "b", {**config, "streamer_type": "android_tv"})
    assert apple.favorites == [{"name": "Dog TV", "number": key}]
    assert android.favorites == []
    with pytest.raises(Exception, match="require an Apple TV"):
        asyncio.run(android.async_tune(key))
    assert not hass.services.calls
    asyncio.run(apple.async_tune(key))
    assert hass.services.calls[-1] == ("media_player", "play_media", {
        "entity_id": "media_player.living_room", "media_content_type": "url",
        "media_content_id": "youtube://watch/dQw4w9WgXcQ",
    })
    assert apple.tune_status == "requested"


@pytest.mark.parametrize("adb,expected", [
    ("remote.kitchen_adb", ("remote", "send_command")),
    ("media_player.kitchen_adb", ("androidtv", "adb_command")),
])
def test_android_youtube_favorite_dispatch_and_visibility(adb, expected):
    room_type = _room_type()
    hass = DummyHass()
    url = "https://youtu.be/dQw4w9WgXcQ?si=share"
    key = "video:" + url
    other = "video:https://example.com/video"
    hass.data["charm"]["household"] = {
        "household_favorites": f"Yule Log|{key}\nOther|{other}"
    }
    room = room_type(hass, "kitchen", "entry", {
        "name": "Kitchen", "favorites_mode": "inherit",
        "streamer_type": "android_tv", "streamer_media": "media_player.kitchen",
        "streamer_remote": "remote.kitchen", "android_adb_media": adb,
    })
    assert room.favorites == [{"name": "Yule Log", "number": key}]
    with pytest.raises(Exception, match="YouTube link"):
        asyncio.run(room.async_tune(other))
    assert not hass.services.calls
    asyncio.run(room.async_tune(key))
    assert hass.services.calls[-1] == (*expected, {
        "entity_id": adb,
        "command": "am start -W -a android.intent.action.VIEW "
                   "-d 'https://www.youtube.com/watch?v=dQw4w9WgXcQ' -p com.google.android.youtube.tv",
    })
    assert room.tune_status == "requested"
    assert room.last_channel is None



def test_xfinity_cold_launch_superseded_by_a_new_tune():
    room_type = _room_type()
    hass = DummyHass()
    room = room_type(hass, "media", "entry", {"name": "Media", "streamer_type": "apple_tv",
                     "streamer_media": "media_player.atv", "streamer_remote": "remote.atv"})
    room.inferred_on = True
    activity = {"current_activity": "YouTube", "source_list": ["Stream"]}
    hass.states.get = lambda _: types.SimpleNamespace(state="on", attributes=activity)
    launched = asyncio.Event()
    calls = []

    async def record(domain, service, entity, **kwargs):
        calls.append((service, kwargs))
        if service == "select_source":
            launched.set()

    room.call_required = record

    async def exercise():
        first = asyncio.create_task(room._async_native_link("ESPN", "xtv://first"))
        await asyncio.wait_for(launched.wait(), 1)
        activity["current_activity"] = "Stream"
        await room._async_native_link("CNN", "xtv://second")
        with pytest.raises(asyncio.CancelledError):
            await first

    asyncio.run(exercise())
    assert calls == [
        ("select_source", {"source": "Stream"}),
        ("play_media", {"media_content_type": "url", "media_content_id": "xtv://second"}),
    ]
