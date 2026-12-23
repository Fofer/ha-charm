"""Unit tests independent of Home Assistant runtime."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import pytest

PATH = Path(__file__).resolve().parents[1] / "custom_components" / "charm" / "favorites.py"
SPEC = spec_from_file_location("charm_favorites", PATH)
module = module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(module)


def test_favorites_order_and_decimal():
    assert module.parse_favorites("CBS|2.1\nESPN|9068\n") == [
        {"name": "CBS", "number": "2.1"},
        {"name": "ESPN", "number": "9068"},
    ]


def test_per_room_favorites_can_differ():
    assert module.parse_favorites("News|6073") != module.parse_favorites("Kids|7.1")


@pytest.mark.parametrize("bad", ["", "News", "News|1|2", "News|../../etc/passwd", "A|2.1\nB|2.1"])
def test_bad_favorites_rejected(bad):
    if not bad:
        assert module.parse_favorites(bad) == []
    else:
        with pytest.raises(ValueError):
            module.parse_favorites(bad)


@pytest.mark.parametrize("number", ["2.1", "6073", "0", "100000.123"])
def test_channel_numbers(number):
    assert module.normalize_channel(number) == number


@pytest.mark.parametrize("bad", ["2/../admin", "abc", "12.3456", "1/2", "-7"])
def test_channel_injection_rejected(bad):
    with pytest.raises(ValueError):
        module.normalize_channel(bad)


def test_private_ip_only():
    assert module.normalize_client_ip("192.168.1.207") == "192.168.1.207"
    assert module.channels_url("192.168.1.207") == "http://192.168.1.207:57000/api"


@pytest.mark.parametrize("bad", ["8.8.8.8", "127.0.0.1", "http://192.168.1.1", "not-an-ip"])
def test_non_lan_ips_rejected(bad):
    with pytest.raises(ValueError):
        module.normalize_client_ip(bad)



def test_household_prefill_union_order_and_duplicate_channels():
    rooms = [
        "CBS|2.1\nABC|7.1\nESPN|9068",
        "cbs|2.1\nFood Network|6102\nHGTV|6104",
        "ABC|7.1\nESPN 2|9068\nWGN|9.1",
    ]
    text = module.household_favorite_superset(rooms)
    assert text == (
        "CBS|2.1\nABC|7.1\nESPN|9068\n"
        "Food Network|6102\nHGTV|6104\nWGN|9.1"
    )
    # The generated GUI suggestion is valid in the same parser as a normal
    # manually-entered favorites field.
    assert len(module.parse_favorites(text)) == 6


def test_household_prefill_omits_conflicting_name_not_random_channel():
    text = module.household_favorite_superset([
        "NBC 5|5.1\nCBS|2.1",
        "nbc    5|505\nWGN|9.1",
    ])
    assert text == "CBS|2.1\nWGN|9.1"


def test_household_prefill_does_not_override_editable_empty():
    assert module.household_favorite_superset([]) == ""
    assert module.household_favorite_superset(["", "# no favorites"]) == ""


def test_household_prefill_limited_to_hundred():
    a = "\n".join(f"Room A {i}|{i}" for i in range(1, 101))
    b = "\n".join(f"Room B {i}|{i+100}" for i in range(1, 101))
    result = module.household_favorite_superset([a, b])
    assert len(module.parse_favorites(result)) == 100
    assert result.splitlines()[0] == "Room A 1|1"



def test_quick_add_favorite_name_and_number():
    assert module.add_quick_favorite("CBS|2.1", "  HGTV  ", "6104") == "CBS|2.1\nHGTV|6104"
    assert module.add_quick_favorite("CBS|2.1", "", "") == "CBS|2.1"


@pytest.mark.parametrize("name,number", [
    ("CBS", ""), ("", "2.1"), ("Network|Bad", "6.1"),
    ("Fictional", "incorrect"), ("CBS", "2.1"),
])
def test_invalid_quick_add_never_overwrites_existing(name, number):
    with pytest.raises(ValueError):
        module.add_quick_favorite("CBS|2.1", name, number)


def test_custom_web_video_links():
    video_id = "dQw4w9WgXcQ"
    for path in ("watch?v=", "shorts/", "live/"):
        assert module.apple_video_url("https://www.youtube.com/" + path + video_id) == "youtube://watch/" + video_id
    url = "https://example.com/video?id=1&lang=en"
    assert module.apple_video_url(url) == url
    assert module.parse_favorites("Dog TV|video:" + url)[0]["number"] == "video:" + url
    for invalid in ("file:///tmp/movie", "https://", "https://youtu.be/", "https://youtube.com/watch?v=bad"):
        with pytest.raises(ValueError):
            module.parse_favorites("Dog TV|video:" + invalid)


def test_alias_roundtrip_and_resolution():
    rows = module.parse_favorites("Fox News|1110|aliases=360, 5.2\nCBS|2.1")
    assert rows[0]["aliases"] == "360,5.2"
    assert module.resolve_numeric_alias("360", rows) == "1110"
    assert module.resolve_numeric_alias("1110", rows) == "1110"
    assert module.resolve_numeric_alias("5.2", rows) == "1110"
    assert module.resolve_numeric_alias("999", rows) == "999"
    assert module.serialize_favorites(rows) == "Fox News|1110|aliases=360,5.2\nCBS|2.1"

@pytest.mark.parametrize("bad", [
    "Fox|1110|aliases=1110", "Fox|1110|aliases=360,360",
    "Fox|1110|aliases=360\nOther|360",
    "Other|360\nFox|1110|aliases=360",
    "Fox|1110|aliases=360\nOther|222|aliases=360",
    "Fox|1110|aliases=abc", "Fox|1110|aliases=360,",
    "Movie|video:https://example.com/a|aliases=360",
])
def test_alias_collisions_and_bad_numbers_rejected(bad):
    with pytest.raises(ValueError):
        module.parse_favorites(bad)


def test_combined_list_alias_collision_is_not_silently_routed():
    rows = module.parse_favorites("Fox|1110|aliases=360") + module.parse_favorites("Other|900|aliases=360")
    with pytest.raises(ValueError):
        module.validate_numeric_aliases(rows)
    with pytest.raises(ValueError):
        module.resolve_numeric_alias("360", rows)
    primary = module.parse_favorites("Other|360")
    assert module.resolve_numeric_alias("360", rows[:1] + primary) == "360"


def test_aliases_preserved_in_superset_unless_conflicting():
    assert module.household_favorite_superset(["Fox|1110|aliases=360", "Fox|1110"]) == "Fox|1110|aliases=360"
    assert module.household_favorite_superset(["Fox|1110|aliases=360", "Other|360"]) == "Fox|1110\nOther|360"
    with pytest.raises(ValueError):
        module.add_quick_favorite("Fox|1110|aliases=360", "Other", "360")


def test_android_youtube_link_validation_and_shell_safety():
    for url in (
        "https://youtu.be/dQw4w9WgXcQ?si=share",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&feature=share",
        "https://www.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube.com/live/dQw4w9WgXcQ",
    ):
        assert module.android_youtube_url(url) == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        assert module.android_youtube_command(url).endswith(
            "-d 'https://www.youtube.com/watch?v=dQw4w9WgXcQ' -p com.google.android.youtube.tv"
        )
    for bad in (
        "https://example.com/video",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ%3Btouch",
        "https://www.youtube.com.evil/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ;id",
    ):
        with pytest.raises(ValueError):
            module.android_youtube_command(bad)
