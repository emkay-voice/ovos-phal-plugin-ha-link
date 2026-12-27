"""HA's media players to play an address on (media.py), against a pretend HA."""
from test_music import PretendHA

from ovos_phal_plugin_ha_link.media import HAMedia, answer, what_it_is


def test_every_media_player_with_its_area_and_volume():
    ha = PretendHA()
    players = answer(HAMedia(ha), "players", {}, "emkay-ha-id")
    ids = [p["entity_id"] for p in players["players"]]
    assert set(ids) == {"media_player.stue", "media_player.kokken", "media_player.tv"}
    tv = next(p for p in players["players"] if p["entity_id"] == "media_player.tv")
    assert tv["area_id"] == "stue"
    assert next(p for p in players["players"] if p["entity_id"] == "media_player.stue")["volume"] == 0.4
    assert players["here"] == "kokken"


def test_play_an_address_on_any_player():
    ha = PretendHA()
    assert answer(HAMedia(ha), "play", {"entity_id": "media_player.tv", "uri": "http://10.0.0.5:8395/a.mp3",
                                        "mime": "audio/mpeg", "title": "Kvinde min",
                                        "image": "http://10.0.0.5:8395/p.jpg"}) == {"ok": True}
    sent = ha.sent[-1]
    assert sent["domain"] == "media_player" and sent["service"] == "play_media"
    assert sent["target"] == {"entity_id": "media_player.tv"}
    assert sent["service_data"] == {"media_content_id": "http://10.0.0.5:8395/a.mp3",
                                    "media_content_type": "audio/mpeg",
                                    "extra": {"title": "Kvinde min", "thumb": "http://10.0.0.5:8395/p.jpg"}}


def test_only_media_players_and_addresses():
    ha = PretendHA()
    media = HAMedia(ha)
    assert answer(media, "play", {"entity_id": "light.stue", "uri": "http://x/a.mp3"}) == {"error": "no_speaker"}
    assert answer(media, "play", {"entity_id": "media_player.tv", "uri": "file:///etc/passwd"}) == {"error": "no_uri"}
    assert answer(media, "control", {"entity_id": "media_player.tv", "action": "pause"}) == {"ok": True}
    assert ha.sent[-1]["service"] == "media_pause"


def test_what_a_player_is_and_can():
    tv = what_it_is("webostv", {"device_class": "tv", "supported_features": 128 | 256 | 512 | 2048, "source_list": ["HDMI 1", "Netflix"]})
    assert tv == {"tv": True, "video": False, "can": ["power", "source"], "sources": ["HDMI 1", "Netflix"]}    # it takes no address
    assert what_it_is("cast", {"device_class": "tv", "supported_features": 512})["video"] is True
    assert what_it_is("cast", {"device_class": "speaker", "supported_features": 512})["video"] is False
    assert what_it_is("kodi", {"supported_features": 512}) == {"tv": False, "video": True, "can": [], "sources": []}
    assert what_it_is("dlna_dmr", {"supported_features": 512})["video"] is True and not what_it_is("dlna_dmr", {})["video"]     # off
    assert what_it_is("sonos", {}) == {"tv": False, "video": False, "can": [], "sources": []}


def test_a_television_on_off_and_its_input():
    ha = PretendHA()
    for data, service, sent in (({"action": "turn_on"}, "turn_on", {}), ({"action": "turn_off"}, "turn_off", {}),
                                ({"action": "source", "source": "HDMI 1"}, "select_source", {"source": "HDMI 1"})):
        assert answer(HAMedia(ha), "control", {"entity_id": "media_player.tv", **data}) == {"ok": True}
        assert ha.sent[-1]["service"] == service and ha.sent[-1]["service_data"] == sent
    assert answer(HAMedia(ha), "control", {"entity_id": "light.stue", "action": "turn_on"}) == {"error": "no_speaker"}


def test_a_film_from_the_middle():
    ha = PretendHA()
    answer(HAMedia(ha), "play", {"entity_id": "media_player.tv", "uri": "https://x/a.mp4", "mime": "video", "start": 90})
    assert ha.sent[-1]["service_data"]["extra"] == {"current_time": 90.0}
