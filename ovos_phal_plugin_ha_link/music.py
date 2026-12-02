"""Music Assistant through Home Assistant: ovos.ha.music.*

A media provider (emkay-voice/ovos-media-provider-ha-music) only sends bus
messages; the link, which already has the connection to Home Assistant, does
the talking. Music Assistant is reached through HA's own actions, so nothing
about Music Assistant (its address, a token) has to be set up on the device.
Emkay answers the same messages in the browser (web/ha-device.js).

    ovos.ha.music.players {}            -> {available, error, players, areas, here}
    ovos.ha.music.search  {query, media_types, limit, library_only}
                                        -> {results} (music_assistant.search)
    ovos.ha.music.play    {entity_id, uri, media_type, enqueue, radio_mode}
                                        -> {ok}      (music_assistant.play_media)
    ovos.ha.music.control {entity_id, action, volume}
                                        -> {ok}      (media_player.*)
    ovos.ha.music.state   {entity_id}   -> {state, title, artist, album, image,
                                            position, duration, volume}

Every answer may carry {"error": "..."} instead. Only music: these are not a
way to call any HA action, so a skill cannot open a lock through them.
"""
from __future__ import annotations

from collections.abc import Callable
import time
from typing import Any

#: how long Music Assistant's speakers and HA's areas are kept before asking again
REGISTRY_SECONDS = 60
#: what HA's Music Assistant integration is called in its entity registry
PLATFORM = "music_assistant"
ACTIONS = {
    "pause": "media_pause",
    "resume": "media_play",
    "stop": "media_stop",
    "next": "media_next_track",
    "previous": "media_previous_track",
}
MEDIA_TYPES = {"artist", "album", "track", "playlist", "radio", "podcast", "audiobook"}
ENQUEUE = {"play", "replace", "next", "replace_next", "add"}


class MusicError(Exception):
    """An answer to give as {"error": ...}."""


class HAMusic:
    """Music Assistant's speakers, search and playback, through HA.

    `call` sends one command over HA's WebSocket API and returns its result
    (raises when HA isn't there or says no)."""

    def __init__(self, call: Callable[..., Any]) -> None:
        self.call = call
        self._registry: dict[str, Any] | None = None
        self._registry_at = 0.0

    # --- what there is ----------------------------------------------------

    def _registries(self) -> dict[str, Any]:
        if self._registry is not None and time.monotonic() - self._registry_at < REGISTRY_SECONDS:
            return self._registry
        entities = self.call({"type": "config/entity_registry/list"}) or []
        devices = self.call({"type": "config/device_registry/list"}) or []
        areas = self.call({"type": "config/area_registry/list"}) or []
        self._registry = {"entities": entities, "devices": devices, "areas": areas}
        self._registry_at = time.monotonic()
        return self._registry

    def forget(self) -> None:
        """Ask HA again next time (a new connection, other speakers)."""
        self._registry = None

    def players(self, here_device: str | None = None) -> dict[str, Any]:
        """Music Assistant's speakers, HA's areas, and the area of the device
        that asked (`here_device`: HA's own id for it)."""
        reg = self._registries()
        device_area = {d.get("id"): d.get("area_id") for d in reg["devices"]}
        areas = [{"area_id": a.get("area_id"), "name": a.get("name") or "",
                  "aliases": sorted(a.get("aliases") or [])} for a in reg["areas"]]
        area_name = {a["area_id"]: a["name"] for a in areas}
        mine = self._speakers()
        states = {}
        if mine:
            wanted = {e["entity_id"] for e in mine}
            states = {s.get("entity_id"): s for s in (self.call({"type": "get_states"}) or [])
                      if s.get("entity_id") in wanted}
        players = []
        for e in mine:
            state = states.get(e["entity_id"]) or {}
            area_id = e.get("area_id") or device_area.get(e.get("device_id"))
            players.append({
                "entity_id": e["entity_id"],
                "name": e.get("name") or (state.get("attributes") or {}).get("friendly_name")
                        or e.get("original_name") or e["entity_id"],
                "area_id": area_id,
                "area": area_name.get(area_id, ""),
                "state": state.get("state", "unavailable"),
                "config_entry_id": e.get("config_entry_id"),
            })
        players.sort(key=lambda p: (p["area"] or "￿", p["name"]))
        return {"available": bool(players),
                "error": None if players else "no_music_assistant",
                "players": players, "areas": areas,
                "here": device_area.get(here_device) if here_device else None}

    def _speakers(self) -> list[dict[str, Any]]:
        """Music Assistant's media players in HA's entity registry."""
        return [e for e in self._registries()["entities"]
                if e.get("platform") == PLATFORM
                and str(e.get("entity_id", "")).startswith("media_player.")
                and not e.get("disabled_by") and not e.get("hidden_by")]

    def _entry(self) -> str:
        """Music Assistant's config entry (the first, if there are more)."""
        for e in self._speakers():
            if e.get("config_entry_id"):
                return e["config_entry_id"]
        raise MusicError("no_music_assistant")

    def _player(self, entity_id: Any) -> str:
        if not isinstance(entity_id, str) or not entity_id.startswith("media_player."):
            raise MusicError("no_speaker")
        if entity_id not in {e["entity_id"] for e in self._speakers()}:
            raise MusicError("not_music_assistant")   # only Music Assistant's speakers
        return entity_id

    def _service(self, domain: str, service: str, data: dict[str, Any],
                 target: dict[str, Any] | None = None, response: bool = False) -> Any:
        msg: dict[str, Any] = {"type": "call_service", "domain": domain, "service": service,
                               "service_data": data}
        if target:
            msg["target"] = target
        if response:
            msg["return_response"] = True
        result = self.call(msg)
        return (result or {}).get("response") if response else result

    # --- the messages -------------------------------------------------------

    def search(self, data: dict[str, Any]) -> dict[str, Any]:
        query = str(data.get("query") or "").strip()
        if not query:
            raise MusicError("no_query")
        service_data: dict[str, Any] = {
            "config_entry_id": data.get("config_entry_id") or self._entry(),
            "name": query[:200],
            "limit": max(1, min(int(data.get("limit") or 5), 25)),
            "library_only": bool(data.get("library_only", False)),
        }
        types = [t for t in (data.get("media_types") or []) if t in MEDIA_TYPES]
        if types:
            service_data["media_type"] = types
        return {"results": self._service("music_assistant", "search", service_data,
                                         response=True) or {}}

    def play(self, data: dict[str, Any]) -> dict[str, Any]:
        entity_id = self._player(data.get("entity_id"))
        uri = str(data.get("uri") or "")
        if not uri:
            raise MusicError("no_uri")
        service_data: dict[str, Any] = {"media_id": uri}
        if data.get("media_type") in MEDIA_TYPES:
            service_data["media_type"] = data["media_type"]
        if data.get("enqueue") in ENQUEUE:
            service_data["enqueue"] = data["enqueue"]
        if data.get("radio_mode") is not None:
            service_data["radio_mode"] = bool(data["radio_mode"])
        self._service("music_assistant", "play_media", service_data, {"entity_id": entity_id})
        return {"ok": True}

    def control(self, data: dict[str, Any]) -> dict[str, Any]:
        entity_id = self._player(data.get("entity_id"))
        action = data.get("action")
        if action == "volume":
            level = max(0.0, min(float(data.get("volume") or 0), 1.0))
            self._service("media_player", "volume_set", {"volume_level": level},
                          {"entity_id": entity_id})
        elif action in ACTIONS:
            self._service("media_player", ACTIONS[action], {}, {"entity_id": entity_id})
        else:
            raise MusicError("no_action")
        return {"ok": True}

    def state(self, data: dict[str, Any]) -> dict[str, Any]:
        entity_id = self._player(data.get("entity_id"))
        state = next((s for s in (self.call({"type": "get_states"}) or [])
                      if s.get("entity_id") == entity_id), None)
        if state is None:
            raise MusicError("no_speaker")
        a = state.get("attributes") or {}
        return {"state": state.get("state"), "title": a.get("media_title") or "",
                "artist": a.get("media_artist") or "", "album": a.get("media_album_name") or "",
                "image": a.get("entity_picture") or "",
                "position": a.get("media_position"), "duration": a.get("media_duration"),
                "volume": a.get("volume_level")}


def answer(music: HAMusic, kind: str, data: dict[str, Any],
           here_device: str | None = None) -> dict[str, Any]:
    """The answer to ovos.ha.music.<kind>, never raising."""
    try:
        if kind == "players":
            return music.players(here_device)
        if kind in ("search", "play", "control", "state"):
            return getattr(music, kind)(data or {})
        return {"error": "unknown"}
    except MusicError as e:
        return {"error": str(e)}
    except Exception as e:  # noqa: BLE001 - HA not there, refused, timed out
        return {"error": f"home_assistant: {e}"}
