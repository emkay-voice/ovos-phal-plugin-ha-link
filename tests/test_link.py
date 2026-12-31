"""The link against a small fake Home Assistant: big answers, and a connection that goes."""
import json
import time

import pytest

import ovos_phal_plugin_ha_link.link as link_module
from fake_ha import TOKEN, FakeHA, big_registry
from ovos_phal_plugin_ha_link.link import HALink


def wait(cond, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def linked(monkeypatch):
    """A link to a fake Home Assistant, ready; it doesn't connect again by itself."""
    monkeypatch.setattr(link_module, "RETRY_SECONDS", 60)
    links = []

    def make(ha):
        link = HALink(ha.url, TOKEN, {"device_id": "ovos-test", "name": "Test"}, on_bus=lambda m: None)
        links.append(link)
        link.start()
        assert wait(lambda: link.state == "ready"), link.status()
        return link

    yield make
    for link in links:
        link.stop()


def test_an_answer_over_4_mb_comes_through_and_the_link_stays_up(linked):
    entities = big_registry()
    assert len(json.dumps(entities)) > 4 * 1024 * 1024, "aiohttp's default limit is 4 MB a message"
    link = linked(FakeHA(entities=entities))
    got = link.call({"type": "config/entity_registry/list"}, timeout=10)
    assert len(got) == len(entities)
    time.sleep(0.2)
    assert link.state == "ready" and link.ready, link.status()


def test_home_assistant_closing_the_connection_says_so_and_the_call_fails_at_once(linked):
    link = linked(FakeHA(close_on="config/entity_registry/list"))
    start = time.monotonic()
    with pytest.raises(ConnectionError) as e:
        link.call({"type": "config/entity_registry/list"}, timeout=10)
    assert time.monotonic() - start < 3, "the call fails when the connection goes, not when it times out"
    assert "Home Assistant closed the connection (1011)" in str(e.value)
    assert wait(lambda: link.state == "unreachable")
    assert link.status()["error"].startswith("Home Assistant closed the connection (1011)")


def test_the_link_closing_the_connection_says_so_and_why(linked, monkeypatch):
    logged = []
    monkeypatch.setattr(link_module.LOG, "warning", lambda m, *a: logged.append(m))
    link = linked(FakeHA(garble_on="config/entity_registry/list"))
    with pytest.raises(ConnectionError) as e:
        link.call({"type": "config/entity_registry/list"}, timeout=10)
    assert "the link closed the connection (1007)" in str(e.value), str(e.value)
    assert wait(lambda: link.state == "unreachable")
    assert link.status()["error"].startswith("the link closed the connection (1007)")
    assert any("the link closed the connection (1007)" in m for m in logged), logged
