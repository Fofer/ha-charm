"""Pure Alexa scene catalog: one global intent per favorite label.

No Home Assistant import; deterministic across room start order.
The public catalog is the union of each room's favorites, independent of
which favorites are displayed on any particular room's dashboard.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from collections.abc import Mapping

def voice_label(item: dict[str, str]) -> str:
    name = item["name"]
    for prefix, label in (("directv:", "DIRECTV"), ("xfinity:", "Xfinity")):
        if item["number"].startswith(prefix) and not name.casefold().endswith(" " + label.casefold()):
            return name + " " + label
    return name


@dataclass(frozen=True)
class VoiceIntent:
    key: str
    name: str
    kind: str
    action: str
    room_channels: tuple[tuple[str, str], ...] = ()
    household_channel: str | None = None


SLEEP_MINUTES = {f"sleep_{minutes}": minutes for minutes in (15, 30, 60, 120)}

CONTROL_ACTIONS: tuple[tuple[str, str], ...] = (
    # Keep these six existing scene keys/names stable for Alexa discovery.
    ("tv_on", "TV On"),
    ("tv_off", "TV Off"),
    ("volume_up", "Volume Up"),
    ("volume_down", "Volume Down"),
    ("pause", "Pause TV"),
    ("play", "Play TV"),
    # Parity with the existing 32 exposed TV command scripts.
    ("mute", "Toggle Mute"),
    ("guide", "Channels Guide"),
    ("channel_up", "Channel Up"),
    ("channel_down", "Channel Down"),
    ("skip_backward", "Skip Back"),
    ("skip_forward", "Skip Forward"),
    ("home", "Home"),
    ("back", "Back"),
    ("up", "Up Arrow"),
    ("down", "Down Arrow"),
    ("left", "Left Arrow"),
    ("right", "Right Arrow"),
    ("select", "Select"),
    ("app_netflix", "Netflix"),
    ("app_prime_video", "Prime Video"),
    ("app_apple_tv", "Apple TV"),
    ("app_disney", "Disney Plus"),
    ("app_channels", "Channels"),
    *((action, f"TV Sleep Timer {minutes} Minutes")
      for action, minutes in SLEEP_MINUTES.items()),
)

def _name_key(name: str) -> str:
    """Collapse case and whitespace so one favorite creates one scene."""
    return " ".join(name.split()).casefold()


def supports_favorite(room, number):
    if not number.startswith("video:"):
        return True
    capability = getattr(room, "supports_video_favorite", None)
    if callable(capability):
        return capability(number)
    return getattr(room, "streamer_type", None) == "apple_tv"


def build_voice_catalog(
    rooms: Mapping[str, object],
    household_favorites: list[dict[str, str]] | None = None,
) -> tuple[list[VoiceIntent], tuple[str, ...]]:
    """Build one household Alexa scene per name, plus control scenes.

    Each room's displayed favorites remain independent. Alexa gets the
    union across rooms. If all occurrences of a favorite use one channel,
    make it routable from ANY mapped Echo, even if that room does not show
    the favorite on its panel. Explicit room overrides always win.

    When the same name has multiple channel numbers, only rooms with an
    explicit mapping can tune it; an unmapped room has no safe fallback.
    Ambiguous duplicate names within one room are never published.
    """
    names: dict[str, str] = {}
    by_name: dict[str, dict[str, str]] = {}
    conflicting: set[str] = set()
    explicit_room_numbers: dict[str, dict[str, str]] = {}
    # Shared favorites are available to Alexa on every mapped room,
    # including rooms using custom dashboard favorites. An explicitly
    # matching room favorite wins if its channel number differs.
    for favorite in household_favorites or []:
        label = " ".join(voice_label(favorite).split())
        folded = _name_key(label)
        if not folded:
            continue
        names.setdefault(folded, label)
        destinations = by_name.setdefault(folded, {})
        for room_id in sorted(rooms):
            if supports_favorite(rooms[room_id], favorite["number"]):
                destinations.setdefault(room_id, favorite["number"])
    for room_id, room in sorted(rooms.items()):
        for favorite in room.favorites:
            if not supports_favorite(room, favorite["number"]):
                continue
            label = " ".join(voice_label(favorite).split())
            number = favorite["number"]
            folded = _name_key(label)
            if not folded:
                continue
            names.setdefault(folded, label)
            destinations = by_name.setdefault(folded, {})
            if room_id in explicit_room_numbers.get(folded, {}) and (
                explicit_room_numbers[folded][room_id] != number
            ):
                conflicting.add(folded)
            else:
                # Shared defaults are overridden by explicit per-room tuning.
                destinations[room_id] = number
                explicit_room_numbers.setdefault(folded, {})[room_id] = number

    intents: list[VoiceIntent] = []
    for folded in sorted(by_name):
        if folded in conflicting:
            continue
        destinations = by_name[folded]
        # A single known number is a household-wide Alexa fallback, NOT a
        # change to any other room's displayed favorites.
        numbers = set(destinations.values())
        if len(numbers) == 1:
            default_number = next(iter(numbers))
            for room_id in sorted(rooms):
                if supports_favorite(rooms[room_id], default_number):
                    destinations.setdefault(room_id, default_number)
        # Different numbers for one name are resolved solely by explicit
        # per-room mappings. Never pick one based on publisher/order.
        digest = sha256(folded.encode("utf-8")).hexdigest()[:16]
        intents.append(VoiceIntent(
            key=f"favorite_{digest}",
            name=f"CHaRM Watch {names[folded]}",
            kind="favorite",
            action="tune",
            room_channels=tuple(sorted(by_name[folded].items())),
        ))
    for action, title in CONTROL_ACTIONS:
        intents.append(VoiceIntent(
            key=f"control_{action}",
            name=f"CHaRM {title}",
            kind="control",
            action=action,
        ))
    return intents, tuple(sorted(conflicting))


def snapshot_intents(rooms, household, entries, slugify, effective_favorites):
    """Build the legacy catalog from configured rooms, not startup order."""
    from types import SimpleNamespace
    from functools import partial
    from .favorites import supports_video_favorite
    all_rooms = dict(rooms)
    for entry in entries:
        cfg = {**entry.data, **entry.options}
        if cfg.get("entry_type") == "household":
            household = cfg
    for entry in entries:
        cfg = {**entry.data, **entry.options}
        if cfg.get("entry_type") == "household" or getattr(entry, "disabled_by", None):
            continue
        if cfg.get("name"):
            all_rooms[slugify(cfg["name"])] = SimpleNamespace(
                streamer_type=cfg.get("streamer_type"), favorites=effective_favorites(cfg, household),
                supports_video_favorite=partial(supports_video_favorite, cfg)
            )
    from .favorites import parse_favorites
    return build_voice_catalog(all_rooms, parse_favorites(
        (household or {}).get("household_favorites", "")
    ))


def serialize_intents(intents):
    from dataclasses import asdict
    return [asdict(intent) for intent in intents]


def deserialize_intents(records):
    return [VoiceIntent(
        key=item["key"], name=item["name"], kind=item["kind"],
        action=item["action"],
        room_channels=tuple(tuple(pair) for pair in item.get("room_channels", [])),
        household_channel=item.get("household_channel"),
    ) for item in records]


def add_voice_channel(intents, label, number, room_ids):
    """Explicit addition only; never rename or remap a published intent."""
    from .favorites import parse_favorites
    favorite = parse_favorites(f"{label}|{number}")[0]
    normalized = _name_key(voice_label(favorite))
    key = "favorite_" + sha256(normalized.encode("utf-8")).hexdigest()[:16]
    if any(intent.key == key for intent in intents):
        raise ValueError("That voice name already exists. Choose a different alias.")
    if favorite["number"].startswith("video:") and isinstance(room_ids, Mapping):
        room_ids = [rid for rid, room in room_ids.items() if supports_favorite(room, number)]
    return [*intents, VoiceIntent(key, "CHaRM Watch " + voice_label(favorite),
        "favorite", "tune", tuple((room, favorite["number"]) for room in sorted(room_ids)))]


def add_household_voice_channels(intents, favorites, room_ids, reserved=()):
    """Add only new unambiguous names; never modify existing mappings."""
    updated = list(intents)
    groups = {}
    for item in favorites:
        groups.setdefault(_name_key(voice_label(item)), []).append(item)
    for label, items in groups.items():
        key = "favorite_" + sha256(label.encode("utf-8")).hexdigest()[:16]
        if len({item["number"] for item in items}) != 1:
            continue
        if any(intent.key == key for intent in updated) or "charm_voice_" + key in reserved:
            continue
        from dataclasses import replace
        updated = add_voice_channel(updated, items[0]["name"], items[0]["number"], room_ids)
        if not items[0]["number"].startswith("video:"):
            updated[-1] = replace(updated[-1], household_channel=items[0]["number"])
    return updated


def append_missing_controls(intents, reserved=()):
    """Upgrade persistent catalogs without changing existing scene identities."""
    keys = {i.key for i in intents} | {k.removeprefix("charm_voice_") for k in reserved}
    return list(intents) + [VoiceIntent(key=f"control_{action}", name=f"CHaRM {title}", kind="control", action=action)
        for action, title in CONTROL_ACTIONS if f"control_{action}" not in keys]
