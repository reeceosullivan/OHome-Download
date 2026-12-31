"""A pretend Pi that a TV can join, with made-up people. It keeps to the same steps as the real one (Joining.kt says what they are), and has a photo, an animation and a few dates to keep.

8092 is the Pi. 8093 takes orders: /code says which numbers it worked out, /yes lets that TV in, /off and /on, /remove, and /said gives what the TV has said."""
import base64
import hashlib
import io
import json
import os
import sys
import time

from aiohttp import WSMsgType, web
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pretend import PAGE  # noqa: E402

KEY = ec.generate_private_key(ec.SECP256R1())
HALF = KEY.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
SHA = ec.ECDSA(hashes.SHA256())
tv, puzzles, said, lines = {"code": "", "pub": b"", "in": ""}, {}, [], set()
off, passes = False, set()
GREEN = (30, 150, 70)
told64 = lambda data: base64.b64encode(data).decode()  # noqa: E731
PEOPLE = [{"id": "a", "name": "Alex"}]


def day(more):
    return time.strftime("%Y-%m-%d", time.localtime(time.time() + more * 86400))


def stick():
    """What the Pi tells the app."""
    now = int(time.time() * 1000)
    return {"t": "stick", "tv": True, "corner": True, "people": PEOPLE, "who": "a", "favs": None, "places": None, "stars": None, "newest": "1.2", "show": "photos", "crowd": [], "others": [],
            "music": {"on": False, "playing": False, "name": "", "now": None, "ahead": [], "where": "", "here": False, "online": True, "playlists": []},
            "asks": {"usual": "a", "owner": "a", "party": False, "pins": {}}, "faces": {}, "screens": {"albums": [], "groups": [], "scenes": []},
            "look": {"size": 1, "logo": 0, "opens": "home", "shows": {"dates": True, "dinner": True}, "back": {"clock": True, "home": True, "count": True, "next": True, "logo": True, "at": 0, "live": 0, "place": {}}, "behind": ""},
            "home": {"weather": {"now": 8, "high": 10, "low": 4, "condition": "rainy"}, "people": [], "bins": None, "news": ["Pretend news"], "dates": [{"name": "Pretend fair", "days": 3}], "next": [], "codes": {}, "note": None, "notice": None},
            "keep": {"home": "here", "away": False, "town": None, "who": "a", "days": [{"name": "Pretend dentist", "from": now + 86400_000, "to": now + 90000_000, "all": False}], "dates": [{"name": "Pretend fair", "date": day(3)}], "bins": {}, "dinners": [], "football": {"team": "", "leagues": []}}}


async def ask(request):
    body = await request.json()
    tv.update(pub=base64.b64decode(body["pub"]), commit=base64.b64decode(body["commit"]), n=os.urandom(16), code="", **{"in": ""})
    return web.json_response({"id": "a" * 32, "pub": told64(HALF), "n": told64(tv["n"])})


async def reveal(request):
    n = base64.b64decode((await request.json())["n"])
    assert hashlib.sha256(n).digest() == tv["commit"]
    tv["code"] = f"{int.from_bytes(hashlib.sha256(b'ohome-join|' + HALF + b'|' + tv['pub'] + b'|' + tv['n'] + b'|' + n).digest()[:8], 'big') % 1_000_000:06d}"
    return web.json_response({"ok": True})


async def answer(request):
    return web.json_response({"tv": tv["in"]} if tv["in"] else {"waiting": True})


def signed(*parts):
    return told64(KEY.sign(b"|".join(parts), SHA))


async def hello(request):
    theirs, ours = base64.b64decode((await request.json())["n"]), os.urandom(16)
    puzzles[ours] = theirs
    return web.json_response({"n": told64(ours), "sig": signed(b"ohome-tv-1", b"pi", b"home", theirs, ours), "pub": told64(HALF)})


async def prove(request):
    body = await request.json()
    ours = base64.b64decode(body["n"])
    theirs = puzzles.pop(ours, b"")
    try:
        assert tv["in"] and body["id"] == tv["in"]
        serialization.load_der_public_key(tv["pub"]).verify(base64.b64decode(body["sig"]), b"|".join((b"ohome-tv-1", b"tv", b"home", theirs, ours)), SHA)
    except (AssertionError, InvalidSignature):
        raise web.HTTPNotFound() from None
    key = os.urandom(24).hex()
    passes.add(key)
    text = json.dumps({"home": "http://10.0.2.2:8092", "web": "", "pass": key, "away": False, "homeid": "here", "outside": False})
    return web.json_response({"told": text, "sig": signed(b"ohome-tv-1", b"told", b"home", theirs, ours, text.encode())})


def known(request):
    if (request.headers.get("X-TV") or request.cookies.get("tvpass")) not in passes:
        raise web.HTTPNotFound()


async def line(request):
    known(request)
    ws = web.WebSocketResponse(heartbeat=5)
    await ws.prepare(request)
    lines.add(ws)
    await ws.send_json({"t": "state", "mode": "day", "photos": [{"id": "0" * 15 + str(k)} for k in range(3)], "seconds": 20, "change": "drift", "shuffled": True, "main": {"kind": "photos"}})
    await ws.send_json(stick())
    async for m in ws:
        if m.type is WSMsgType.TEXT:
            body = json.loads(m.data)
            if body.get("t") == "time":
                await ws.send_json({"t": "time", "sent": body["sent"], "now": int(time.time() * 1000)})
            else:
                said.append(body)
    lines.discard(ws)
    return ws


async def photo(request):
    known(request)
    out = io.BytesIO()
    Image.new("RGB", (1600, 900), GREEN).save(out, "JPEG")
    return web.Response(body=out.getvalue(), content_type="image/jpeg")


@web.middleware
async def maybe_off(request, handler):
    if off:
        request.transport.close()
    return await handler(request)


async def shut():
    for ws in list(lines):
        await ws.close()


async def order(request):
    global off
    what = request.match_info["what"]
    if what == "yes":
        tv["in"] = "b" * 32
    if what in ("off", "on"):
        off = what == "off"
        await shut()
    if what == "remove":
        tv["in"] = ""
        passes.clear()
        await shut()
    return web.json_response({"code": tv["code"], "said": said, "lines": len(lines)})


async def main():
    pi, orders = web.Application(middlewares=[maybe_off]), web.Application()
    text = lambda what, kind="application/json": (lambda r: _said(what, kind))  # noqa: E731

    async def _said(what, kind):
        return web.Response(text=what, content_type=kind)
    pi.add_routes([web.post("/tv/ask", ask), web.post("/tv/reveal", reveal), web.get("/tv/ask/{id}", answer), web.post("/tv/hello", hello), web.post("/tv/prove", prove), web.get("/tv/ws", line),
                   web.get("/tv/img/{kind}/{id}", photo), web.get("/tv", text(PAGE, "text/html")), web.get("/orders", text('{"todo":[],"told":null,"gold":false,"phase":""}')),
                   web.get("/door", text("no", "text/plain")), web.get("/said", text("ok", "text/plain")), web.get("/heard", text("ok", "text/plain"))])
    orders.add_routes([web.get("/{what}", order)])
    for app, port in ((pi, 8092), (orders, 8093)):
        runner = web.AppRunner(app, shutdown_timeout=1)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", port).start()

if __name__ == "__main__":
    import asyncio

    async def forever():
        await main()
        await asyncio.Event().wait()
    asyncio.run(forever())
