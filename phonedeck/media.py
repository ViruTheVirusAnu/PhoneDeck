"""Media control through MPRIS, using the `playerctl` command.

Works with Spotify, Firefox, VLC, mpv and anything else that speaks MPRIS.
"""
from .system import ActionError, run

FIELDS = "{{status}}\t{{artist}}\t{{title}}\t{{mpris:artUrl}}\t{{playerName}}"
STOPPED = {"status": "Stopped", "artist": "", "title": "", "art": "", "player": ""}


def players_arg(cfg):
    pref = (cfg.get("media", {}).get("preferred_player") or "").strip()
    return f"{pref},%any" if pref else "%any"


def parse_now_playing(text):
    parts = (text.rstrip("\n").split("\t") + [""] * 5)[:5]
    status, artist, title, art, player = parts
    return {
        "status": status or "Stopped", "artist": artist, "title": title,
        "art": art if art.startswith(("http://", "https://", "file://")) else "", "player": player,
    }


async def now_playing(cfg):
    rc, out, _ = await run(["playerctl", "-p", players_arg(cfg), "metadata", "--format", FIELDS])
    return parse_now_playing(out) if rc == 0 and out.strip() else dict(STOPPED)


async def control(cfg, value):
    rc, _, _ = await run(["playerctl", "-p", players_arg(cfg), value])
    if rc != 0:
        raise ActionError("No media player is running on the laptop")
