"""Canonical remote key translation. Pure Python: safe for offline tests."""

from __future__ import annotations

APPLE = {
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "select": "select",
    "back": "menu",
    "menu": "menu",
    "home": "home",
    "play": "play",
    "pause": "pause",
    "play_pause": "play_pause",
    "skip_forward": "skip_forward",
    "skip_backward": "skip_backward",
    "channel_up": "channel_up",
    "channel_down": "channel_down",
}

ANDROID = {
    "up": "DPAD_UP",
    "down": "DPAD_DOWN",
    "left": "DPAD_LEFT",
    "right": "DPAD_RIGHT",
    "select": "DPAD_CENTER",
    "back": "BACK",
    "menu": "BACK",
    "home": "HOME",
    "play": "MEDIA_PLAY",
    "pause": "MEDIA_PAUSE",
    "play_pause": "MEDIA_PLAY_PAUSE",
    "skip_forward": "MEDIA_FAST_FORWARD",
    "skip_backward": "MEDIA_REWIND",
    "channel_up": "CHANNEL_UP",
    "channel_down": "CHANNEL_DOWN",
}

# Sony Bravia TV uses its own HA integration remote command vocabulary.
# Listed names are documented examples; availability varies by model.
BRAVIA = {
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "select": "Confirm",
    "back": "Return",
    "menu": "ActionMenu",
    "home": "Home",
    "play": "Play",
    "pause": "Pause",
    "play_pause": "Play",
    "skip_forward": "Forward",
    "skip_backward": "Rewind",
    "channel_up": "ChannelUp",
    "channel_down": "ChannelDown",
}

KEYMAPS = {
    "apple_tv": APPLE,
    "android_tv": ANDROID,
    "integrated_android_tv": ANDROID,
    "sony_bravia": BRAVIA,
}
KEYS = tuple(APPLE) + ("select_hold", "seek_backward", "seek_forward", "chapter_backward", "chapter_forward", "record_toggle")


def translate(streamer_type: str, key: str) -> str:
    """Translate canonical keys using the HA remote integration profile.

    Integrated Android TVs can use either Android TV Remote or Sony Bravia
    remote entities. No assumption that every model supports every command.
    """
    try:
        return KEYMAPS[streamer_type][key]
    except KeyError as err:
        raise ValueError(
            f"Unsupported key {key!r} for streamer {streamer_type!r}"
        ) from err
