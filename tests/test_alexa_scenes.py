"""Offline scene publisher tests: no TV services may be invoked."""

from __future__ import annotations

import asyncio
import importlib
import sys
import types
from pathlib import Path


class DummyScene:
    hass = None

    def async_write_ha_state(self):
        self.write_count = getattr(self, "write_count", 0) + 1

    async def async_remove(self):
        self.removed = True


class DummyBus:
    def __init__(self):
        self.events = []

    def async_fire(self, event_type, data):
        self.events.append((event_type, data))


class DummyHass:
    def __init__(self, rooms=None):
        self.data = {"charm": {"rooms": rooms or {}}}
        self.bus = DummyBus()
        self.service_calls = []
        self.tasks = []
        self.config_entries = types.SimpleNamespace(async_entries=lambda domain: [])
        self.storage = {}

    def async_create_task(self, coro, name=None):
        task = asyncio.create_task(coro, name=name)
        self.tasks.append(task)
        return task


def _load_scene():
    root = Path(__file__).resolve().parents[1] / "custom_components" / "charm"
    package_name = "charm_offline_voice_scenes"
    pkg = types.ModuleType(package_name)
    pkg.__path__ = [str(root)]
    sys.modules[package_name] = pkg

    home = types.ModuleType("homeassistant")
    home.__path__ = []
    components = types.ModuleType("homeassistant.components")
    components.__path__ = []
    scene_mod = types.ModuleType("homeassistant.components.scene")
    scene_mod.Scene = DummyScene
    config_entries = types.ModuleType("homeassistant.config_entries")
    config_entries.ConfigEntry = object
    core = types.ModuleType("homeassistant.core")
    core.HomeAssistant = DummyHass
    helpers = types.ModuleType("homeassistant.helpers")
    helpers.__path__ = []
    platform = types.ModuleType("homeassistant.helpers.entity_platform")
    platform.AddEntitiesCallback = object
    registry = types.ModuleType("homeassistant.helpers.entity_registry")
    registry.async_get = lambda hass: types.SimpleNamespace(entities={})
    storage = types.ModuleType("homeassistant.helpers.storage")
    class Store:
        def __init__(self, hass, version, key): self.hass, self.key = hass, key
        async def async_load(self): return self.hass.storage.get(self.key)
        async def async_save(self, data): self.hass.storage[self.key] = data
    storage.Store = Store
    util = types.ModuleType("homeassistant.util")
    util.__path__ = []
    util.slugify = lambda s: s.lower().replace(" ", "_")
    dt = types.ModuleType("homeassistant.util.dt")
    from datetime import datetime
    dt.parse_datetime = datetime.fromisoformat

    media_player = types.ModuleType("homeassistant.components.media_player")
    media_player.MediaPlayerEntityFeature = types.SimpleNamespace(VOLUME_SET=4)
    for m in (home, components, media_player, scene_mod, config_entries, core, helpers,
              platform, registry, storage, util, dt):
        sys.modules[m.__name__] = m

    module = importlib.import_module(package_name + ".scene")
    module.er = registry
    return module


def _room(*favorite_specs):
    return types.SimpleNamespace(
        favorites=[{"name": name, "number": number} for name, number in favorite_specs],
        config={},
    )


def test_default_scene_platform_does_not_create_any_entities():
    scene = _load_scene()
    hass = DummyHass({"bar": _room(("NBC 5", "5.1"))})
    added = []
    entry = types.SimpleNamespace(entry_id="bar", data={}, options={})
    asyncio.run(scene.async_setup_entry(hass, entry, added.extend))
    assert added == []
    assert "alexa_scene_manager" not in hass.data["charm"]


def test_one_opted_in_publisher_creates_controls_plus_global_favorites():
    scene = _load_scene()
    hass = DummyHass({
        "bar": _room(("NBC 5", "5.1"), ("CBS 2", "2.1")),
        "kitchen": _room(("NBC 5", "505")),
    })
    added = []
    entry = types.SimpleNamespace(entry_id="bar", data={"alexa_scenes": True}, options={})
    asyncio.run(scene.async_setup_entry(
        hass, entry, lambda entities: [
            setattr(entity, "hass", hass) or added.append(entity)
            for entity in entities
        ]
    ))
    assert len(added) == 30
    assert len({a._attr_unique_id for a in added}) == 30
    nbc = next(a for a in added if a._attr_name == "CHaRM Watch NBC 5")
    assert nbc.extra_state_attributes["charm_room_channels"] == {
        "bar": "5.1",
        "kitchen": "505",
    }
    assert nbc.extra_state_attributes["charm_voice_phase"] == "observe_only"


def test_scene_activation_emits_observation_only_and_never_calls_tv():
    scene = _load_scene()
    hass = DummyHass({"bar": _room(("CBS 2", "2.1"))})
    added = []
    entry = types.SimpleNamespace(entry_id="bar", data={}, options={"alexa_scenes": True})
    async def run():
        await scene.async_setup_entry(
            hass, entry,
            lambda entities: [
                setattr(entity, "hass", hass) or added.append(entity)
                for entity in entities
            ],
        )
        favor = next(a for a in added if a.intent.kind == "favorite")
        control = next(a for a in added if a.intent.action == "tv_off")
        await favor.async_activate()
        await control.async_activate()
    asyncio.run(run())
    assert [typ for typ, _ in hass.bus.events] == [
        "charm_alexa_intent_observed",
        "charm_alexa_intent_observed",
    ]
    assert hass.bus.events[0][1]["room_channels"] == {"bar": "2.1"}
    assert hass.bus.events[1][1]["room_channels"] == {}
    assert hass.service_calls == []


def test_second_publisher_is_ignored_and_refresh_tracks_room_changes():
    scene = _load_scene()
    hass = DummyHass({"bar": _room(("NBC 5", "5.1"))})
    added = []
    def add(entities):
        for entity in entities:
            entity.hass = hass
            added.append(entity)
    first = types.SimpleNamespace(entry_id="first", data={"alexa_scenes": True}, options={})
    second = types.SimpleNamespace(entry_id="second", data={"alexa_scenes": True}, options={})
    async def run():
        await scene.async_setup_entry(hass, first, add)
        await scene.async_setup_entry(hass, second, add)
        initial = len(added)
        assert initial == 29
        manager = hass.data["charm"]["alexa_scene_manager"]
        original = tuple(manager.intents)
        hass.data["charm"]["rooms"]["kitchen"] = _room(("NBC 5", "505"), ("CBS 2", "2.1"))
        await manager.async_refresh()
        assert len(added) == initial
        assert manager.intents == original
        await manager.async_add_channel("CBS 2", "2.1")
        assert len(added) == 30
        cbs = next(entity for entity in added if entity._attr_name == "CHaRM Watch CBS 2")
        hass.data["charm"]["rooms"]["kitchen"] = _room()
        await manager.async_refresh()
        assert not getattr(cbs, "removed", False)
        # Simulate reloading after favorite edits, using the same persistent store.
        new_manager = scene.AlexaSceneManager(hass, "first", lambda entities: None)
        await new_manager.async_refresh()
        assert new_manager.intents == manager.intents
        await manager.async_delete_channel(cbs.intent.key)
        assert cbs.removed
    asyncio.run(run())



def test_all_existing_voice_actions_have_stable_global_scene_names():
    scene = _load_scene()
    from importlib import import_module
    catalog = import_module("charm_offline_voice_scenes.alexa_catalog")
    intents, _ = catalog.build_voice_catalog({"bar": _room(("CBS 2", "2.1"))})
    named = {intent.name: intent.action for intent in intents}
    assert named["CHaRM Watch CBS 2"] == "tune"
    assert named["CHaRM TV On"] == "tv_on"
    assert named["CHaRM Pause TV"] == "pause"
    assert named["CHaRM Play TV"] == "play"
    assert named["CHaRM Channels Guide"] == "guide"
    assert named["CHaRM Netflix"] == "app_netflix"
    assert named["CHaRM Channel Up"] == "channel_up"
    assert named["CHaRM Toggle Mute"] == "mute"
    assert len({intent.key for intent in intents}) == len(intents)


def test_bar_voice_pilot_routes_only_bar_with_replay_guard():
    scene = _load_scene()
    voice = importlib.import_module("charm_offline_voice_scenes.alexa_voice")
    from datetime import datetime, timezone
    import time

    class BarRoom:
        def __init__(self, live, event):
            self.config = {
                "alexa_live_enabled": live,
                "alexa_echo_events": [event],
            }
            self.calls = []
        async def async_tune(self, number):
            self.calls.append(("tune", number))
        async def async_send_key(self, key):
            self.calls.append(("key", key))
        async def async_watch(self):
            self.calls.append(("watch",))
        async def async_volume(self, action):
            self.calls.append(("volume", action))

    bar = BarRoom(True, "event.office_echo_voice_event")
    family = BarRoom(False, "event.alexa_family_room_voice_event")
    hass = DummyHass({"bar": bar, "family": family})
    stamp = datetime.now(timezone.utc).isoformat()
    event_state = types.SimpleNamespace(state=stamp)
    hass.states = types.SimpleNamespace(get=lambda e: event_state if e == "event.office_echo_voice_event" else None)
    hass.registry = {"a": types.SimpleNamespace(
        entity_id="event.office_echo_voice_event", platform="alexa_devices"
    )}
    # _load_scene re-registers HA stubs between tests; use the actual
    # registry module referenced by the cached voice module.
    voice.er.async_get = lambda h: types.SimpleNamespace(entities=h.registry)
    intent = scene.VoiceIntent(
        "favorite_abc", "CHaRM Watch CBS 2", "favorite", "tune",
        (("bar", "2.1"), ("family", "2.1")),
    )

    async def run():
        router = voice.AlexaVoiceRouter(hass)
        await router.async_load()
        await router.async_route(intent, time.time())
        # Voice attribution must be released before slow TV/HDMI work.
        assert not router._lock.locked()
        await asyncio.gather(*hass.tasks)
        assert bar.calls == [("tune", "2.1")]
        assert family.calls == []
        assert hass.bus.events[-1][1]["status"] == "routed"
        # Same voice event may not trigger an additional action.
        assert router._candidates(time.time(), time.time()) == {}
        assert list(router._consumed) == [f"event.office_echo_voice_event|{stamp}"]
    asyncio.run(run())


def test_voice_intents_use_non_toggle_commands_and_room_backend():
    scene = _load_scene()
    voice = importlib.import_module("charm_offline_voice_scenes.alexa_voice")
    room = types.SimpleNamespace(calls=[])
    async def key(value): room.calls.append(("key", value))
    async def app(value): room.calls.append(("app", value))
    async def vol(value): room.calls.append(("volume", value))
    async def watch(): room.calls.append(("watch",))
    room.async_send_key, room.async_launch_app = key, app
    room.async_volume, room.async_watch = vol, watch

    async def run():
        for action in ("play", "pause", "channel_down", "select"):
            await voice.AlexaVoiceRouter._dispatch(
                room, "bar", scene.VoiceIntent(action, action, "control", action)
            )
        await voice.AlexaVoiceRouter._dispatch(
            room, "bar", scene.VoiceIntent("tv_on", "TV On", "control", "tv_on")
        )
        await voice.AlexaVoiceRouter._dispatch(
            room, "bar", scene.VoiceIntent("app_netflix", "Netflix", "control", "app_netflix")
        )
    asyncio.run(run())
    assert room.calls == [
        ("key", "play"), ("key", "pause"), ("key", "channel_down"),
        ("key", "select"), ("watch",), ("app", "Netflix"),
    ]
    assert ("key", "play_pause") not in room.calls



def test_no_echo_diagnostics_distinguish_old_event_from_missing_event():
    """An Alexa scene can activate even when the Echo history has not updated.

    Diagnose the timestamp gap without logging private voice transcripts.
    """
    _load_scene()
    voice = importlib.import_module("charm_offline_voice_scenes.alexa_voice")
    from datetime import datetime, timezone
    import time

    room = types.SimpleNamespace(config={
        "alexa_echo_events": ["event.office_echo_voice_event"],
    })
    hass = DummyHass({"bar": room})
    old = datetime.fromtimestamp(time.time() - 18, tz=timezone.utc).isoformat()
    hass.states = types.SimpleNamespace(
        get=lambda name: (
            types.SimpleNamespace(state=old)
            if name == "event.office_echo_voice_event" else None
        )
    )
    hass.registry = {
        "office": types.SimpleNamespace(
            entity_id="event.office_echo_voice_event", platform="alexa_devices"
        )
    }
    voice.er.async_get = lambda h: types.SimpleNamespace(entities=h.registry)

    router = voice.AlexaVoiceRouter(hass)
    diag = router._diagnose_no_echo(time.time())
    office = diag["observed_echo_states"][0]
    assert office["entity"] == "event.office_echo_voice_event"
    assert office["platform"] == "alexa_devices"
    assert office["reason"] == "before_lookback_window"
    assert office["relative_to_scene_seconds"] < -5
    assert diag["registered_voice_entities"] == 1

    hass.registry = {}
    diag = router._diagnose_no_echo(time.time())
    assert diag["observed_echo_states"][0]["reason"] == "missing_registry_entry"



def test_household_owns_scene_publisher_and_shared_favorites_refresh():
    scene = _load_scene()
    hass = DummyHass({
        "bar": _room(("ABC", "7.1")),
        "kitchen": _room(),
    })
    hass.data["charm"]["household"] = {
        "entry_type": "household",
        "household_favorites": "CBS|2.1",
        "alexa_scenes": True,
    }
    added = []
    def add(entities):
        for entity in entities:
            entity.hass = hass
            added.append(entity)
    old_room_publisher = types.SimpleNamespace(
        entry_id="bar", data={"alexa_scenes": True}, options={},
    )
    household_publisher = types.SimpleNamespace(
        entry_id="global", data={"entry_type": "household",
                                 "alexa_scenes": True}, options={},
    )

    async def run():
        # A stale per-TV publisher flag is ignored after household exists.
        await scene.async_setup_entry(hass, old_room_publisher, add)
        assert added == []
        await scene.async_setup_entry(hass, household_publisher, add)
        manager = hass.data["charm"]["alexa_scene_manager"]
        assert manager.entry_id == "global"
        cbs = next(x for x in added if x._attr_name == "CHaRM Watch CBS")
        assert cbs.extra_state_attributes["charm_room_channels"] == {
            "bar": "2.1", "kitchen": "2.1",
        }
        assert len({x._attr_unique_id for x in added}) == len(added)

        # Global favorite updates reconcile immediately; no TV entry reload.
        hass.data["charm"]["household"]["household_favorites"] = "ESPN|9068"
        await manager.async_refresh()
        assert not getattr(cbs, "removed", False)
        await manager.async_add_channel("ESPN", "9068")
        espn = next(x for x in added if x._attr_name == "CHaRM Watch ESPN")
        assert dict(espn.intent.room_channels) == {
            "bar": "9068", "kitchen": "9068",
        }
        # Switching off household publishing can retire old manager scenes.
        await manager.async_remove_all()
        assert espn.removed
    asyncio.run(run())


def test_legacy_publisher_still_works_without_global_household():
    scene = _load_scene()
    hass = DummyHass({"bar": _room(("WGN", "9.1"))})
    added = []
    legacy = types.SimpleNamespace(
        entry_id="bar", data={"alexa_scenes": True}, options={},
    )
    asyncio.run(scene.async_setup_entry(
        hass, legacy,
        lambda entities: [
            setattr(entity, "hass", hass) or added.append(entity)
            for entity in entities
        ],
    ))
    assert any(x._attr_name == "CHaRM Watch WGN" for x in added)


def test_auto_household_voice_additions_preserve_existing_and_reserved():
    scene = _load_scene()
    from hashlib import sha256
    existing = scene.add_voice_channel([], "CBS", "2.1", ["bar"])
    reserved = "charm_voice_favorite_" + sha256(b"old").hexdigest()[:16]
    result = scene.add_household_voice_channels(existing, [
        {"name": "CBS", "number": "2.7"},
        {"name": "ESPN", "number": "9068"},
        {"name": "Old", "number": "5.1"},
    ], ["bar", "kitchen"], [reserved])
    assert result[0] == existing[0]
    assert len(result) == 2
    assert dict(result[1].room_channels) == {"bar": "9068", "kitchen": "9068"}


def test_household_voice_before_first_room():
    scene = _load_scene()
    intents = scene.add_household_voice_channels([], [{"name": "ESPN", "number": "9068"}], [])
    assert len(intents) == 1
    assert intents[0].household_channel == "9068"
    assert scene.deserialize_intents(scene.serialize_intents(intents)) == intents


def test_direct_scene_routes_without_echo_and_fails_closed_when_ambiguous():
    scene = _load_scene()
    import time
    room = _room()
    room.entry_id = "entry1"
    calls = []
    async def tune(number):
        calls.append(number)
    room.async_tune = tune
    hass = DummyHass({"family": room})
    household = {"entry_type": "household", "alexa_scenes": True,
                 "alexa_routing_mode": "direct", "alexa_direct_room": "auto"}
    hass.data["charm"]["household"] = household
    intent = scene.VoiceIntent("test", "CBS", "favorite", "tune", (("family", "2.1"),))
    entity = scene.CharmAlexaScene(intent)
    entity.hass = hass
    router = scene.AlexaVoiceRouter(hass)
    hass.data["charm"]["alexa_voice_router"] = router
    async def run():
        await entity.async_activate()
        await asyncio.gather(*hass.tasks)
        assert calls == ["2.1"]
        hass.data["charm"]["rooms"]["second"] = _room()
        await router.async_route(intent, time.time())
        assert calls == ["2.1"]
        household["alexa_direct_room"] = "entry1"
        await router.async_route(intent, time.time())
        assert calls == ["2.1", "2.1"]
        household["alexa_scenes"] = False
        await router.async_route(intent, time.time())
        assert calls == ["2.1", "2.1"]
    asyncio.run(run())


def test_room_sleep_timers_replace_cancel_and_suspend_only_target():
    from unittest.mock import AsyncMock, Mock, patch

    scene = _load_scene()
    package = scene.__package__
    channels = types.SimpleNamespace(CHANNELS_APP_IDS=(), ChannelsClient=object)
    with patch.dict(sys.modules, {
        package + ".channels": channels,
        "homeassistant.exceptions": types.SimpleNamespace(HomeAssistantError=Exception),
    }):
        room_module = importlib.import_module(package + ".room")
    hass = DummyHass()
    hass.loop = Mock()
    hass.loop.call_later.side_effect = lambda delay, fire: Mock(delay=delay, fire=fire)
    rooms = hass.data["charm"]["rooms"]
    for name in ("den", "bedroom"):
        room = room_module.CharmRoom(hass, name, name, {
            "streamer_type": "apple_tv", "streamer_remote": "remote." + name,
        })
        room.call_required = AsyncMock()
        room._tv_action = AsyncMock()
        rooms[name] = room

    async def schedule(name, minutes):
        intent = scene.VoiceIntent(f"control_sleep_{minutes}", "Sleep", "control", f"sleep_{minutes}")
        await scene.AlexaVoiceRouter._dispatch(rooms[name], name, intent)
        timer = rooms[name]._sleep_timer
        assert timer.delay == minutes * 60
        return timer

    async def run():
        den, bedroom = rooms["den"], rooms["bedroom"]
        first = await schedule("den", 15)
        other = await schedule("bedroom", 120)
        first.fire()  # Replacement before the queued task can run.
        replacement = await schedule("den", 30)
        await asyncio.gather(*hass.tasks)
        first.cancel.assert_called_once()
        den.call_required.assert_not_awaited()
        replacement.fire()
        await asyncio.gather(*hass.tasks)
        den.call_required.assert_awaited_once_with(
            "remote", "send_command", "remote.den", command="suspend"
        )
        den._tv_action.assert_awaited_once_with("turn_off")
        assert den._sleep_timer is None
        bedroom.call_required.assert_not_awaited()
        assert bedroom._sleep_timer is other
        await bedroom.async_power_off()
        other.cancel.assert_called_once()
        assert bedroom._sleep_timer is None
        pending = await schedule("den", 60)
        den.cancel_sleep_timer()
        pending.cancel.assert_called_once()
        assert den._sleep_timer is None

    asyncio.run(run())
