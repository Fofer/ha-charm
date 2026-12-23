"""Pure validators and per-room channel favorite parser."""

from __future__ import annotations

import ipaddress
import re
import shlex
from urllib.parse import parse_qs, urlsplit
from collections.abc import Iterable

CHANNEL_RE = re.compile(r"^[0-9]{1,6}(?:\.[0-9]{1,3})?$")
NAME_RE = re.compile(r"^[^|\r\n]{1,64}$")


def normalize_channel(channel: str | int) -> str:
    """Accept only numeric Channels client channel numbers (and subchannels)."""
    value = str(channel).strip()
    if not CHANNEL_RE.fullmatch(value):
        raise ValueError("Channel must be a numeric channel, e.g. 2.1 or 6073")
    return value


def apple_video_url(url: str) -> str:
    """Resolve a pasted video link for the Apple TV media player."""
    if len(url) > 4096 or re.search(r"[\s\x00-\x1f\x7f|\\]", url):
        raise ValueError("Enter a valid web video URL")
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
        raise ValueError("Enter an http or https web video URL")
    # Validate explicit ports before passing this URL to the device.
    _ = parts.port
    host = parts.hostname
    path = parts.path.strip("/").split("/")
    if host in {"youtu.be", "www.youtu.be"}:
        video_id = path[0] if len(path) == 1 else ""
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if path == ["watch"]:
            video_id = parse_qs(parts.query).get("v", [""])[0]
        elif len(path) == 2 and path[0] in {"shorts", "live", "embed"}:
            video_id = path[1]
        else:
            video_id = ""
    else:
        return url
    if not re.fullmatch(r"[a-zA-Z0-9_-]{11}", video_id):
        raise ValueError("Paste a link to a specific YouTube video")
    return f"youtube://watch/{video_id}"


def android_youtube_url(url: str) -> str:
    """Convert a validated YouTube video link to an Android app-link URL."""
    resolved = apple_video_url(url)
    if not resolved.startswith("youtube://watch/"):
        raise ValueError("Android video favorites currently require a YouTube video link")
    return "https://www.youtube.com/watch?v=" + resolved.removeprefix("youtube://watch/")


def android_youtube_command(url: str) -> str:
    """Launch only the known YouTube app with a canonical, validated video ID."""
    # Canonical URL contains only a fixed prefix and an 11-character safe ID.
    return ("am start -W -a android.intent.action.VIEW "
            f"-d {shlex.quote(android_youtube_url(url))} -p com.google.android.youtube.tv")


def supports_video_favorite(config: dict, number: str) -> bool:
    if not number.startswith("video:"):
        return True
    if config.get("streamer_type") == "apple_tv":
        return True
    if (config.get("streamer_type") not in {"android_tv", "integrated_android_tv"}
            or not config.get("android_adb_media")):
        return False
    try:
        android_youtube_url(number[6:])
    except ValueError:
        return False
    return True


def normalize_tuning_id(value: str | int) -> str:
    """Preserve numeric Channels IDs; namespace native DIRECTV call signs."""
    value = str(value).strip()
    if value.startswith("video:"):
        apple_video_url(value[6:])
        return value
    if value.startswith("directv:"):
        from .directv import normalize_callsign
        return "directv:" + normalize_callsign(value[8:])
    if value.startswith("xfinity:"):
        from .xfinity import normalize_tuning_id as normalize_xfinity
        return normalize_xfinity(value)
    return normalize_channel(value)


def voice_label(item: dict[str, str]) -> str:
    name = item["name"]
    for prefix, label in (("directv:", "DIRECTV"), ("xfinity:", "Xfinity")):
        if item["number"].startswith(prefix) and not name.casefold().endswith(" " + label.casefold()):
            return name + " " + label
    return name


def numeric_aliases(item: dict[str, str]) -> list[str]:
    return item.get("aliases", "").split(",") if item.get("aliases") else []


def validate_numeric_aliases(rows: Iterable[dict[str, str]]) -> None:
    """An alias may not shadow any favorite's canonical number or another alias."""
    rows = list(rows)
    primary = {row["number"] for row in rows}
    seen: set[str] = set()
    for row in rows:
        for alias in numeric_aliases(row):
            if alias in primary or alias in seen:
                raise ValueError(f"Channel alias {alias} conflicts with a favorite channel or alias")
            seen.add(alias)


def resolve_numeric_alias(number: str, rows: Iterable[dict[str, str]]) -> str:
    """Resolve safely even if legacy room/household lists were merged outside the editor."""
    rows = list(rows)
    if any(row["number"] == number for row in rows):
        return number
    targets = {row["number"] for row in rows if number in numeric_aliases(row)}
    if len(targets) > 1:
        raise ValueError(f"Channel alias {number} is ambiguous; edit your favorites")
    return next(iter(targets), number)


def serialize_favorites(rows: Iterable[dict[str, str]]) -> str:
    """Keep old Name|number syntax; append an optional aliases= field."""
    lines = []
    for row in rows:
        name, number, aliases = row["name"], row["number"], row.get("aliases", "")
        if not all(isinstance(value, str) and not re.search(r"[|\r\n]", value)
                   for value in (name, number, aliases)):
            raise ValueError("Invalid favorite entries")
        lines.append(f"{name}|{number}" + (f"|aliases={aliases}" if aliases.strip() else ""))
    text = "\n".join(lines)
    if len(parse_favorites(text)) != len(lines):
        raise ValueError("Invalid favorite entries")
    return text


def parse_favorites(content: str) -> list[dict[str, str]]:
    """Parse Name|number[|aliases=360,1110] lines; keep order and reject duplicates."""
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    for line_no, raw in enumerate(content.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|")
        if len(parts) not in (2, 3) or (len(parts) == 3 and not parts[2].strip().startswith("aliases=")):
            raise ValueError(f"Favorites line {line_no}: use Name|number or Name|number|aliases=360,1110")
        name, number = (part.strip() for part in parts[:2])
        if not NAME_RE.fullmatch(name):
            raise ValueError(f"Favorites line {line_no}: invalid channel name")
        number = normalize_tuning_id(number)
        if number in seen:
            raise ValueError(f"Favorites line {line_no}: duplicate channel {number}")
        seen.add(number)
        if len(result) >= 100:
            raise ValueError("Maximum 100 favorites per room")
        item = {"name": name, "number": number}
        if len(parts) == 3:
            if not CHANNEL_RE.fullmatch(number):
                raise ValueError("Channel aliases require a numeric Channels DVR favorite")
            aliases = [normalize_channel(value) for value in parts[2].strip()[len("aliases="):].split(",")]
            if len(aliases) > 20:
                raise ValueError("Maximum 20 channel aliases per favorite")
            item["aliases"] = ",".join(aliases)
        result.append(item)
    validate_numeric_aliases(result)
    return result



def household_favorite_superset(contents: Iterable[str]) -> str:
    """Build editable favorites for a *new* room from configured room lists.

    Existing room order and spelling are retained, first appearance wins.
    Same normalized name with different numbers is ambiguous and omitted:
    do not silently pick a wrong local channel for a newly added room.
    Different labels for the same channel are deduplicated by channel, as
    required by parse_favorites. Leave existing rooms untouched. An explicit
    empty favorites field is allowed for rooms that want no presets.
    """
    order: list[str] = []
    names: dict[str, str] = {}
    numbers: dict[str, set[str]] = {}
    alias_targets: dict[str, set[str]] = {}
    for content in contents:
        if not content:
            continue
        for favorite in parse_favorites(content):
            key = " ".join(voice_label(favorite).casefold().split())
            if key not in names:
                names[key] = favorite["name"]
                numbers[key] = set()
                order.append(key)
            numbers[key].add(favorite["number"])
            for alias in numeric_aliases(favorite):
                alias_targets.setdefault(alias, set()).add(favorite["number"])

    result: list[str] = []
    used_channels: set[str] = set()
    for key in order:
        if len(numbers[key]) != 1:
            continue
        number = next(iter(numbers[key]))
        if number in used_channels:
            continue
        result.append(f"{names[key]}|{number}")
        used_channels.add(number)
        if len(result) == 100:
            break
    # Carry over only unambiguous aliases; never shadow a selected primary.
    rows = parse_favorites("\n".join(result))
    for row in rows:
        aliases = [alias for alias, targets in alias_targets.items()
                   if targets == {row["number"]} and alias not in used_channels][:20]
        if aliases:
            row["aliases"] = ",".join(aliases)
    return serialize_favorites(rows)

def add_quick_favorite(content: str, name: str = "", number: str = "") -> str:
    """Add one selector/custom-label favorite to editable text.

    Empty helper fields mean no change. A partially filled pair or duplicate
    number is an error rather than a silent change to existing favorites.
    No guessed lineup IDs: the user must provide the actual channel number.
    """
    name, number = str(name or "").strip(), str(number or "").strip()
    if not name and not number:
        return content
    if not name or not number:
        raise ValueError("Choose or type a favorite name AND its channel number")
    new_item = parse_favorites(f"{name}|{number}")[0]
    existing = parse_favorites(content)
    if any(item["number"] == new_item["number"] for item in existing):
        raise ValueError("This channel number is already in the favorites list")
    if len(existing) >= 100:
        raise ValueError("Maximum 100 favorites per room")
    updated = (
        content.rstrip() + "\n" if content.strip() else ""
    ) + f"{new_item['name']}|{new_item['number']}"
    parse_favorites(updated)
    return updated


def normalize_client_ip(value: str) -> str:
    """Use a private non-loopback IP to constrain the Android client API."""
    address = ipaddress.ip_address(value.strip())
    if (
        not address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
    ):
        raise ValueError("Use a private LAN address of the Android streaming device")
    return str(address)


def channels_url(ip: str) -> str:
    """Make the Channels app API base URL; no user-supplied paths/ports."""
    normalized = normalize_client_ip(ip)
    return f"http://[{normalized}]:57000/api" if ":" in normalized else f"http://{normalized}:57000/api"
