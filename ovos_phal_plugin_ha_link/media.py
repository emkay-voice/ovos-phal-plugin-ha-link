"""Home Assistant's media players, to play an address on: ovos.ha.media.*

ovos-media-output-plugin-ha (the house's speakers, ovos-PHAL-plugin-media-output)
only sends bus messages; the link, which already has the connection to Home
Assistant, does the talking. Like ovos.ha.music.* (music.py), but every media
player HA has, not only Music Assistant's, and an address to play rather
than something Music Assistant finds.

    ovos.ha.media.players {}            -> {available, error, players, areas, here}
    ovos.ha.media.play    {entity_id, uri, mime, title, image}
                                        -> {ok}      (media_player.play_media)
    ovos.ha.media.control {entity_id, action, volume, source}
                                        -> {ok}      (media_player.*)
    ovos.ha.media.state   {entity_id}   -> {state, title, artist, album, image,
                                            position, duration, volume}

A player also says what it is and can: `tv` (it is a television), `video` (it can
show a picture from an address), `can` (["power", "source"]) and `sources`.
Actions: pause, resume, stop, volume, turn_on, turn_off, source.

Every answer may carry {"error": "..."} instead. Only media players.
"""
from __future__ import annotations

from typing import Any

from .music import HAMusic, MusicError


#: HA's MediaPlayerEntityFeature
PLAY_MEDIA, TURN_ON, TURN_OFF, SELECT_SOURCE = 512, 128, 256, 2048
#: integrations whose play_media shows the picture at an address (others only take apps, channels or their own ids)
SHOWS = {"cast", "kodi", "dlna_dmr", "apple_tv", "vlc_telnet", "group", "universal"}
#: integrations that are televisions, where the entity doesn't say so itself
TELEVISIONS = {"webostv", "samsungtv", "braviatv", "philips_js", "panasonic_viera", "vizio", "androidtv", "androidtv_remote", "roku"}


def what_it_is(platform: str, attributes: dict[str, Any]) -> dict[str, Any]:
    """{tv, video, can, sources} of a media player."""
    features = int(attributes.get("supported_features") or 0)
    kind = attributes.get("device_class")
    tv = kind == "tv" or kind is None and platform in TELEVISIONS
    sources = [str(s) for s in attributes.get("source_list") or []][:60]
    can = ["power"] if features & TURN_ON and features & TURN_OFF else []
    if features & SELECT_SOURCE:
        can.append("source")
    # a DLNA renderer doesn't say what it is: most that say nothing are televisions and consoles, so it is let in
    return {"tv": tv, "video": bool(features & PLAY_MEDIA) and platform in SHOWS and (tv or platform in ("kodi", "dlna_dmr") and kind != "speaker"),
            "can": can, "sources": sources}


class HAMedia(HAMusic):
    """Every media player in HA, played on with an address."""

    def _speakers(self) -> list[dict[str, Any]]:
        return [e for e in self._registries()["entities"]
                if str(e.get("entity_id", "")).startswith("media_player.")
                and not e.get("disabled_by") and not e.get("hidden_by")]

    def _player(self, entity_id: Any) -> str:
        if not isinstance(entity_id, str) or not entity_id.startswith("media_player."):
            raise MusicError("no_speaker")
        if entity_id not in {e["entity_id"] for e in self._speakers()}:
            raise MusicError("no_speaker")
        return entity_id

    def players(self, here_device: str | None = None) -> dict[str, Any]:
        answer = super().players(here_device)
        if not answer["players"]:
            answer["error"] = "no_media_players"
        wanted = {p["entity_id"] for p in answer["players"]}
        if wanted:
            states = {s.get("entity_id"): s.get("attributes") or {}
                      for s in (self.call({"type": "get_states"}) or []) if s.get("entity_id") in wanted}
            platforms = {e["entity_id"]: e.get("platform") or "" for e in self._speakers()}
            for p in answer["players"]:
                attributes = states.get(p["entity_id"]) or {}
                p["volume"] = attributes.get("volume_level")
                p.update(what_it_is(platforms.get(p["entity_id"], ""), attributes))
        return answer

    def play(self, data: dict[str, Any]) -> dict[str, Any]:
        entity_id = self._player(data.get("entity_id"))
        uri = str(data.get("uri") or "")
        if not uri.startswith(("http://", "https://")):
            raise MusicError("no_uri")
        service_data: dict[str, Any] = {"media_content_id": uri,
                                        "media_content_type": str(data.get("mime") or "music")}
        extra = {k: str(data[v]) for k, v in (("title", "title"), ("thumb", "image")) if data.get(v)}
        if isinstance(data.get("start"), (int, float)) and data["start"] > 0:
            extra["current_time"] = float(data["start"])       # a Chromecast's; others don't know it
        if extra:
            service_data["extra"] = extra
        self._service("media_player", "play_media", service_data, {"entity_id": entity_id})
        return {"ok": True}


    def control(self, data: dict[str, Any]) -> dict[str, Any]:
        action = data.get("action")
        if action in ("turn_on", "turn_off"):
            self._service("media_player", action, {}, {"entity_id": self._player(data.get("entity_id"))})
        elif action == "source":
            self._service("media_player", "select_source", {"source": str(data.get("source") or "")},
                          {"entity_id": self._player(data.get("entity_id"))})
        else:
            return super().control(data)
        return {"ok": True}


def answer(media: HAMedia, kind: str, data: dict[str, Any],
           here_device: str | None = None) -> dict[str, Any]:
    """The answer to ovos.ha.media.<kind>, never raising."""
    try:
        if kind == "players":
            return media.players(here_device)
        if kind in ("play", "control", "state"):
            return getattr(media, kind)(data or {})
        return {"error": "unknown"}
    except MusicError as e:
        return {"error": str(e)}
    except Exception as e:  # noqa: BLE001 - HA not there, refused, timed out
        return {"error": f"home_assistant: {e}"}
