"""Music Assistant through Home Assistant (music.py), against a pretend HA."""
import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

import ovos_phal_plugin_ha_link as plugin_module
from ovos_phal_plugin_ha_link.music import HAMusic, answer

ENTITIES = [
    {"entity_id": "media_player.stue", "platform": "music_assistant", "config_entry_id": "ma1",
     "device_id": "dev-stue", "area_id": None, "name": None, "original_name": "Stue"},
    {"entity_id": "media_player.kokken", "platform": "music_assistant", "config_entry_id": "ma1",
     "device_id": "dev-kokken", "area_id": "kokken", "name": "Køkkenet", "original_name": "Kitchen"},
    {"entity_id": "media_player.gone", "platform": "music_assistant", "config_entry_id": "ma1",
     "device_id": None, "area_id": None, "disabled_by": "user"},
    {"entity_id": "media_player.tv", "platform": "cast", "config_entry_id": "c1",
     "device_id": "dev-tv", "area_id": "stue"},
    {"entity_id": "light.stue", "platform": "hue", "device_id": "dev-stue"},
]
DEVICES = [
    {"id": "dev-stue", "area_id": "stue"},
    {"id": "dev-kokken", "area_id": None},
    {"id": "emkay-ha-id", "area_id": "kokken"},
]
AREAS = [
    {"area_id": "stue", "name": "Stue", "aliases": ["dagligstuen"]},
    {"area_id": "kokken", "name": "Køkken", "aliases": []},
]
STATES = [
    {"entity_id": "media_player.stue", "state": "playing",
     "attributes": {"friendly_name": "Stue", "media_title": "Susan Himmelblå",
                    "media_artist": "Gasolin'", "volume_level": 0.4}},
    {"entity_id": "media_player.kokken", "state": "idle", "attributes": {"friendly_name": "Køkken"}},
]


class PretendHA:
    def __init__(self):
        self.sent = []

    def __call__(self, msg, timeout=10):
        self.sent.append(msg)
        kind = msg["type"]
        if kind == "config/entity_registry/list":
            return ENTITIES
        if kind == "config/device_registry/list":
            return DEVICES
        if kind == "config/area_registry/list":
            return AREAS
        if kind == "get_states":
            return STATES
        if kind == "call_service":
            if msg.get("return_response"):
                return {"context": {}, "response": {"artists": [{"name": "Kim Larsen",
                                                                 "uri": "library://artist/7"}]}}
            return {"context": {}}
        raise AssertionError(kind)


@pytest.fixture
def ha():
    return PretendHA()


def test_players_are_music_assistants_with_their_area(ha):
    got = HAMusic(ha).players("emkay-ha-id")
    assert got["available"] and got["error"] is None
    assert [(p["entity_id"], p["name"], p["area_id"], p["area"], p["state"]) for p in got["players"]] == [
        ("media_player.kokken", "Køkkenet", "kokken", "Køkken", "idle"),
        ("media_player.stue", "Stue", "stue", "Stue", "playing"),   # area from its device
    ]
    assert got["here"] == "kokken"
    assert {"area_id": "stue", "name": "Stue", "aliases": ["dagligstuen"]} in got["areas"]


def test_no_music_assistant():
    music = HAMusic(lambda msg, timeout=10: [] if msg["type"] != "get_states" else [])
    got = music.players()
    assert got == {"available": False, "error": "no_music_assistant", "players": [],
                   "areas": [], "here": None}
    assert answer(music, "search", {"query": "jazz"}) == {"error": "no_music_assistant"}


def test_search_asks_music_assistant(ha):
    got = answer(HAMusic(ha), "search", {"query": "Kim Larsen", "media_types": ["artist", "bogus"],
                                         "limit": 99})
    assert got["results"]["artists"][0]["uri"] == "library://artist/7"
    call = ha.sent[-1]
    assert call["domain"] == "music_assistant" and call["service"] == "search"
    assert call["return_response"] is True
    assert call["service_data"] == {"config_entry_id": "ma1", "name": "Kim Larsen", "limit": 25,
                                    "library_only": False, "media_type": ["artist"]}


def test_play_and_control_only_music_assistant_speakers(ha):
    music = HAMusic(ha)
    assert answer(music, "play", {"entity_id": "media_player.stue", "uri": "library://artist/7",
                                  "media_type": "artist", "enqueue": "replace",
                                  "radio_mode": False}) == {"ok": True}
    assert ha.sent[-1] == {"type": "call_service", "domain": "music_assistant",
                           "service": "play_media", "target": {"entity_id": "media_player.stue"},
                           "service_data": {"media_id": "library://artist/7", "media_type": "artist",
                                            "enqueue": "replace", "radio_mode": False}}
    assert answer(music, "control", {"entity_id": "media_player.stue", "action": "next"}) == {"ok": True}
    assert ha.sent[-1]["service"] == "media_next_track"
    assert answer(music, "control", {"entity_id": "media_player.stue", "action": "volume",
                                     "volume": 1.7}) == {"ok": True}
    assert ha.sent[-1]["service_data"] == {"volume_level": 1.0}
    # not a way to reach anything else in HA
    assert answer(music, "play", {"entity_id": "media_player.tv", "uri": "x"}) == {"error": "not_music_assistant"}
    assert answer(music, "control", {"entity_id": "light.stue", "action": "pause"}) == {"error": "no_speaker"}
    assert answer(music, "control", {"entity_id": "media_player.stue", "action": "unlock"}) == {"error": "no_action"}


def test_state_of_a_speaker(ha):
    got = answer(HAMusic(ha), "state", {"entity_id": "media_player.stue"})
    assert got["state"] == "playing" and got["title"] == "Susan Himmelblå"
    assert got["artist"] == "Gasolin'" and got["volume"] == 0.4


def test_ha_errors_are_answers(ha):
    def broken(msg, timeout=10):
        raise ConnectionError("not connected to Home Assistant")
    assert answer(HAMusic(broken), "players", {})["error"].startswith("home_assistant")


class FakeLink:
    def __init__(self, url, token, device, **kw):
        self.ready, self.satellites, self.ha_device_id = False, {}, "emkay-ha-id"
        self.call = PretendHA()

    def start(self):
        self.ready = True

    def stop(self):
        self.ready = False

    def send(self, message):
        pass


def test_the_plugin_answers_on_the_bus(monkeypatch):
    monkeypatch.setattr(plugin_module, "HALink", FakeLink)
    monkeypatch.setattr(plugin_module, "device_id", lambda: "ovos-test")
    bus = FakeBus()
    got = []
    bus.on("ovos.ha.music.players.response", lambda m: got.append(m))
    plugin_module.HALinkPlugin(bus=bus, config={"url": "http://ha:8123", "token": "t"})
    bus.emit(Message("ovos.ha.music.players"))
    data = got[-1].data if hasattr(got[-1], "data") else Message.deserialize(got[-1]).data
    assert data["available"] and data["here"] == "kokken"


def test_without_home_assistant(monkeypatch):
    monkeypatch.setattr(plugin_module, "device_id", lambda: "ovos-test")
    bus = FakeBus()
    got = []
    bus.on("ovos.ha.music.search.response", lambda m: got.append(m))
    plugin_module.HALinkPlugin(bus=bus, config={})
    bus.emit(Message("ovos.ha.music.search", {"query": "jazz"}))
    data = got[-1].data if hasattr(got[-1], "data") else Message.deserialize(got[-1]).data
    assert data == {"error": "no_home_assistant"}
