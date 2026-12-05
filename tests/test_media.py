"""HA's media players to play an address on (media.py), against a pretend HA."""
from test_music import PretendHA

from ovos_phal_plugin_ha_link.media import HAMedia, answer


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
