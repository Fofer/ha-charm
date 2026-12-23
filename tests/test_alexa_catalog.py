"""Offline tests for safe, global Alexa scene inventory."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace

PATH = Path(__file__).resolve().parents[1] / "custom_components" / "charm" / "alexa_catalog.py"
SPEC = spec_from_file_location("charm_alexa_catalog", PATH)
module = module_from_spec(SPEC)
assert SPEC and SPEC.loader
import sys
sys.modules[SPEC.name] = module
SPEC.loader.exec_module(module)


def room(favorites):
    return SimpleNamespace(favorites=favorites)


def test_legacy_parity_control_scenes_with_no_rooms():
    entries, conflicts = module.build_voice_catalog({})
    assert conflicts == ()
    assert len(entries) == 28
    assert [entry.name for entry in entries[:6]] == [
        "CHaRM TV On", "CHaRM TV Off",
        "CHaRM Volume Up", "CHaRM Volume Down",
        "CHaRM Pause TV", "CHaRM Play TV",
    ]
    assert "CHaRM Channels Guide" in [entry.name for entry in entries]
    assert "CHaRM Channel Up" in [entry.name for entry in entries]


def test_one_global_favorite_per_name_across_rooms_with_distinct_numbers():
    rooms = {
        "bar": room([{"name": "NBC 5", "number": "5.1"}]),
        "kitchen": room([{"name": "nbc   5", "number": "505"}]),
        "master": room([{"name": "Fox News", "number": "6073"}]),
    }
    entries, conflicts = module.build_voice_catalog(rooms)
    assert conflicts == ()
    assert len(entries) == 30
    nbc = next(entry for entry in entries if entry.name == "CHaRM Watch NBC 5")
    assert nbc.room_channels == (("bar", "5.1"), ("kitchen", "505"))
    assert nbc.action == "tune"
    assert all(entry.kind == "control" for entry in entries[-28:])


def test_stable_identity_when_rooms_reordered_or_favorite_label_case_changes():
    a, _ = module.build_voice_catalog({
        "bar": room([{"name": "NBC 5", "number": "5.1"}]),
        "kitchen": room([{"name": "nbc 5", "number": "5.1"}]),
    })
    b, _ = module.build_voice_catalog({
        "kitchen": room([{"name": "nbc 5", "number": "5.1"}]),
        "bar": room([{"name": "NBC 5", "number": "5.1"}]),
    })
    assert a == b
    assert a[0].key.startswith("favorite_")


def test_same_room_ambiguous_favorite_is_not_exposed():
    intents, conflicts = module.build_voice_catalog({
        "bar": room([
            {"name": "NBC", "number": "5.1"},
            {"name": "nbc", "number": "505"},
            {"name": "CBS", "number": "2.1"},
        ])
    })
    assert conflicts == ("nbc",)
    assert "CHaRM Watch NBC" not in [intent.name for intent in intents]
    assert "CHaRM Watch CBS" in [intent.name for intent in intents]



def test_unique_favorite_added_in_one_room_works_via_every_mapped_echo():
    rooms = {
        "bar": room([{"name": "CBS", "number": "2.1"}]),
        "media": room([{"name": "Food Network", "number": "6102"}]),
        "guest": room([]),
    }
    entries, conflicts = module.build_voice_catalog(rooms)
    assert conflicts == ()
    food = next(x for x in entries if x.name == "CHaRM Watch Food Network")
    assert dict(food.room_channels) == {
        "bar": "6102", "media": "6102", "guest": "6102",
    }
    # Alexa should not alter the room-specific dashboard favorites.
    assert rooms["bar"].favorites == [{"name": "CBS", "number": "2.1"}]
    assert rooms["guest"].favorites == []


def test_different_numbers_use_local_room_overrides_without_guessing():
    rooms = {
        "bar": room([{"name": "ESPN", "number": "9068"}]),
        "guest": room([]),
        "vacation": room([{"name": "ESPN", "number": "206"}]),
    }
    entries, conflicts = module.build_voice_catalog(rooms)
    assert conflicts == ()
    espn = next(x for x in entries if x.name == "CHaRM Watch ESPN")
    assert dict(espn.room_channels) == {
        "bar": "9068", "vacation": "206",
    }
    # Never choose a global "master" channel when numbers conflict.
    assert "guest" not in dict(espn.room_channels)



def test_shared_household_favorite_scene_available_when_no_tv_inherits_it():
    rooms = {
        "family": room([{"name": "ABC", "number": "7.1"}]),
        "kitchen": room([]),
    }
    shared = [{"name": "Fox News", "number": "6073"}]
    intents, conflicts = module.build_voice_catalog(rooms, shared)
    assert conflicts == ()
    fox = next(x for x in intents if x.name == "CHaRM Watch Fox News")
    assert dict(fox.room_channels) == {
        "family": "6073", "kitchen": "6073",
    }


def test_explicit_room_favorite_overrides_global_alexa_channel_without_rename():
    rooms = {
        "family": room([{"name": "CBS", "number": "2.1"}]),
        "kitchen": room([{"name": "CBS", "number": "502"}]),
        "other": room([]),
    }
    shared = [{"name": "CBS", "number": "2.1"}]
    intents, conflicts = module.build_voice_catalog(rooms, shared)
    assert conflicts == ()
    cbs = next(x for x in intents if x.name == "CHaRM Watch CBS")
    assert dict(cbs.room_channels) == {
        "family": "2.1",
        "kitchen": "502",
        "other": "2.1",
    }
    original, _ = module.build_voice_catalog({
        "family": room([{"name": "CBS", "number": "2.1"}])
    })
    assert cbs.key == next(
        x.key for x in original if x.name == "CHaRM Watch CBS"
    )


def test_household_favorite_without_any_rooms_creates_stable_scene_for_later():
    scenes, conflicts = module.build_voice_catalog(
        {}, [{"name": "PBS", "number": "11.1"}]
    )
    assert conflicts == ()
    pbs = next(x for x in scenes if x.name == "CHaRM Watch PBS")
    assert pbs.room_channels == ()


def test_upgrade_adds_streaming_controls_without_replacing_old_intents():
    entries, _ = module.build_voice_catalog({})
    old = entries[:19]
    updated = module.append_missing_controls(old)
    assert updated[:len(old)] == old
    assert updated == entries
    assert module.append_missing_controls(updated) == updated


def test_saved_video_scene_only_targets_apple_rooms():
    video = {"name": "Bears", "number": "video:https://youtu.be/BnwmxJ6RDHw"}
    rooms = {kind: SimpleNamespace(streamer_type=kind, favorites=[]) for kind in ("apple_tv", "android_tv")}
    intents, _ = module.build_voice_catalog(rooms, [video])
    scene = next(i for i in intents if i.name == "CHaRM Watch Bears")
    assert scene.room_channels == (("apple_tv", video["number"]),)


def test_sleep_upgrade_keeps_existing_controls_and_favorites():
    entries, _ = module.build_voice_catalog({"den": room([{"name": "CBS", "number": "2.1"}])})
    old = [item for item in entries if not item.action.startswith("sleep_")]
    updated = module.append_missing_controls(old)
    assert updated[:len(old)] == old
    assert [(item.key, item.name) for item in updated[len(old):]] == [
        (f"control_sleep_{n}", f"CHaRM TV Sleep Timer {n} Minutes")
        for n in (15, 30, 60, 120)
    ]
    assert module.append_missing_controls(updated) == updated
    assert updated == entries


def test_new_youtube_scene_targets_capable_android_and_apple_rooms():
    video = {"name": "Yule Log", "number": "video:https://youtu.be/dQw4w9WgXcQ"}
    rooms = {
        "apple": SimpleNamespace(streamer_type="apple_tv", favorites=[]),
        "kitchen": SimpleNamespace(streamer_type="android_tv", favorites=[],
                                  supports_video_favorite=lambda number: number == video["number"]),
        "no_adb": SimpleNamespace(streamer_type="android_tv", favorites=[]),
    }
    intents, _ = module.build_voice_catalog(rooms, [video])
    scene = next(i for i in intents if i.name == "CHaRM Watch Yule Log")
    assert scene.room_channels == (("apple", video["number"]), ("kitchen", video["number"]))
