"""Home Assistant's media players, to play an address on: ovos.ha.media.*

ovos-media-output-plugin-ha (the house's speakers, ovos-PHAL-plugin-media-output)
only sends bus messages; the link, which already has the connection to Home
Assistant, does the talking. Like ovos.ha.music.* (music.py), but every media
player HA has, not only Music Assistant's, and an address to play rather
than something Music Assistant finds.

    ovos.ha.media.players {}            -> {available, error, players, areas, here}
    ovos.ha.media.play    {entity_id, uri, mime, title, image}
                                        -> {ok}      (media_player.play_media)
    ovos.ha.media.control {entity_id, action, volume}
                                        -> {ok}      (media_player.*)
    ovos.ha.media.state   {entity_id}   -> {state, title, artist, album, image,
                                            position, duration, volume}

Every answer may carry {"error": "..."} instead. Only media players.
"""
from __future__ import annotations

from typing import Any

from .music import HAMusic, MusicError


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
            volumes = {s.get("entity_id"): (s.get("attributes") or {}).get("volume_level")
                       for s in (self.call({"type": "get_states"}) or []) if s.get("entity_id") in wanted}
            for p in answer["players"]:
                p["volume"] = volumes.get(p["entity_id"])
        return answer

    def play(self, data: dict[str, Any]) -> dict[str, Any]:
        entity_id = self._player(data.get("entity_id"))
        uri = str(data.get("uri") or "")
        if not uri.startswith(("http://", "https://")):
            raise MusicError("no_uri")
        service_data: dict[str, Any] = {"media_content_id": uri,
                                        "media_content_type": str(data.get("mime") or "music")}
        extra = {k: str(data[v]) for k, v in (("title", "title"), ("thumb", "image")) if data.get(v)}
        if extra:
            service_data["extra"] = extra
        self._service("media_player", "play_media", service_data, {"entity_id": entity_id})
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
