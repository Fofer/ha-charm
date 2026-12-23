"""Household favorites and room order are pure and migration-safe."""
from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1] / "custom_components/charm"
PACKAGE = "charm_offline_household"
pkg = types.ModuleType(PACKAGE)
pkg.__path__ = [str(ROOT)]
sys.modules[PACKAGE] = pkg
model = importlib.import_module(PACKAGE + ".household")


def _room(room_id, name):
    return SimpleNamespace(room_id=room_id, name=name)


def test_legacy_favorites_remain_custom_even_if_household_created():
    old = {"favorites": "CBS|2.1"}
    shared = {"household_favorites": "ABC|7.1\nESPN|9068"}
    assert model.room_favorites_mode(old) == "custom"
    assert model.effective_favorites(old, shared) == [
        {"name": "CBS", "number": "2.1"},
    ]


def test_explicit_inheritance_tracks_current_shared_favorites():
    room = {
        "favorites_mode": "inherit",
        "favorites": "Old Local|99",
    }
    house = {"household_favorites": "CBS|2.1"}
    assert model.effective_favorites(room, house) == [
        {"name": "CBS", "number": "2.1"},
    ]
    house["household_favorites"] = "NBC|5.1\nFood Network|6102"
    assert model.effective_favorites(room, house) == [
        {"name": "NBC", "number": "5.1"},
        {"name": "Food Network", "number": "6102"},
    ]


def test_empty_custom_favorites_hides_tv_presets():
    assert model.effective_favorites(
        {"favorites_mode": "custom", "favorites": ""},
        {"household_favorites": "CBS|2.1"},
    ) == []


def test_household_removed_does_not_destroy_custom_or_saved_override():
    room = {"favorites_mode": "custom", "favorites": "CBS|2.1"}
    assert model.effective_favorites(room, None) == [
        {"name": "CBS", "number": "2.1"},
    ]
    inherited = {"favorites_mode": "inherit", "favorites": "CBS|2.1"}
    assert model.effective_favorites(inherited, None) == []
    # Inheritance is empty without global settings; the user's saved
    # custom draft remains intact and can be restored by choosing Custom.


def test_room_order_is_stable_optional_and_ignores_unknown_ids():
    rooms = {
        "bar": _room("bar", "Bar"),
        "family_room": _room("family_room", "Family Room"),
        "kitchen": _room("kitchen", "Kitchen"),
        "media_room": _room("media_room", "Media Room"),
    }
    ordered = model.ordered_rooms(
        rooms, "Kitchen, family_room\nunknown_room\nKITCHEN"
    )
    assert [room.room_id for room in ordered] == [
        "kitchen", "family_room", "bar", "media_room",
    ]


def test_household_entry_identity_and_public_ui_settings_only():
    entry = SimpleNamespace(data={"entry_type": "household"})
    assert model.is_household_entry(entry)
    assert not model.is_household_entry(SimpleNamespace(data={"name": "Kitchen"}))
    assert model.public_household_settings({
        "interface_mode": "nested",
        "household_favorites": "CBS|2.1",
        "alexa_scenes": True,
    }) == {"interface_mode": "nested", "configured": True, "favorites_position": "bottom"}
    assert model.public_household_settings(None) == {
        "interface_mode": "auto", "configured": False, "favorites_position": "bottom",
    }


def test_aliases_follow_effective_room_favorites():
    house = {"household_favorites": "Fox|1110|aliases=360"}
    assert model.effective_favorites({"favorites_mode": "inherit"}, house)[0]["aliases"] == "360"
    assert model.effective_favorites({"favorites_mode": "extend", "favorites": "CBS|2.1"}, house)[0]["aliases"] == "360"
    assert model.effective_favorites({"favorites_mode": "custom", "favorites": "Other|360"}, house) == [{"name": "Other", "number": "360"}]
