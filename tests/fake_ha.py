"""A small Home Assistant for the link's tests: its WebSocket API with the
OpenVoiceOS integration's ovos/connect, and a registry as big as you like."""
import asyncio
import threading

from aiohttp import WSMsgType, web

TOKEN = "secret-token"


def big_registry(n=6905):
    """Entities enough to pass aiohttp's 4 MB a message, as in a big Home Assistant."""
    return [{"entity_id": f"sensor.big_{i}", "platform": "big", "original_name": f"Big sensor {i}",
             "options": {"big": {"note": "x" * 600}}} for i in range(n)]


class FakeHA:
    def __init__(self, entities=(), close_on=None, garble_on=None):
        self.entities = list(entities)
        self.close_on = close_on    # a message type: Home Assistant closes the connection when asked for it
        self.garble_on = garble_on  # a message type: the answer is text that isn't UTF-8, which aiohttp refuses
        self.loop = asyncio.new_event_loop()
        self.started = threading.Event()
        threading.Thread(target=self._run, daemon=True).start()
        self.started.wait(5)

    def _run(self):
        asyncio.set_event_loop(self.loop)
        app = web.Application()
        app.router.add_get("/api/websocket", self.ws)
        runner = web.AppRunner(app)
        self.loop.run_until_complete(runner.setup())
        site = web.TCPSite(runner, "127.0.0.1", 0)
        self.loop.run_until_complete(site.start())
        self.port = site._server.sockets[0].getsockname()[1]
        self.started.set()
        self.loop.run_forever()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    async def ws(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"type": "auth_required"})
        auth = await ws.receive_json()
        if auth.get("access_token") != TOKEN:
            await ws.send_json({"type": "auth_invalid", "message": "Invalid access token"})
            return ws
        await ws.send_json({"type": "auth_ok", "ha_version": "2026.12.3"})
        async for raw in ws:
            msg = raw.json()
            t, i = msg["type"], msg["id"]
            if t == self.close_on:
                await ws.close(code=1011, message=b"going away")
                break
            if t == self.garble_on:
                await ws._writer.send_frame(b"\xff\xfe", WSMsgType.TEXT)
                continue
            if t == "ovos/connect":
                await ws.send_json({"id": i, "type": "result", "success": True, "result": None})
                await ws.send_json({"id": i, "type": "event",
                                    "event": {"type": "ready", "forward": ["speak"], "device_id": "ha-dev"}})
                continue
            result = {"config/entity_registry/list": self.entities}.get(t)
            await ws.send_json({"id": i, "type": "result", "success": True, "result": result})
        return ws
