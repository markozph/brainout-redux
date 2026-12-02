"""Loopback-only, restricted endpoints exposed to Steam guests.

The LAN mock backend grants arbitrary scopes and is not suitable for publishing
unchanged. Steam guests get a peer-bound account and only the visit operations;
administrative endpoints and map uploads are never forwarded.
"""
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import secrets
import threading

from .common import Ctx, HttpError
from . import login, game, profile
from .lan_visit import FIELDS


class GatewayHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(100)

    def do_GET(self):
        self.handle_request()

    def do_POST(self):
        self.handle_request()

    def handle_request(self):
        conn = None
        try:
            if self.server.content_port is not None:
                if self.command != "GET" or self.path not in ("/map", "/map-dimensions"):
                    raise HttpError(403)
                conn = HTTPConnection("127.0.0.1", self.server.content_port, timeout=90)
                headers = {k: v for k, v in self.headers.items()
                           if k.lower() in ("x-verify", "x-owner-key", "x-dimensions", "x-default-dimension")}
                conn.request("GET", self.path, headers=headers)
                reply = conn.getresponse()
                self.send_response(reply.status)
                for key, value in reply.getheaders():
                    if key.lower() in ("content-type", "content-length", "content-encoding") or key.lower().startswith("x-"):
                        self.send_header(key, value)
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                while True:
                    chunk = reply.read(32768)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                return
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 8 * 1024 * 1024 or self.headers.get("Transfer-Encoding"):
                raise HttpError(413)
            args = json.loads(self.rfile.read(size)) if size else {}
            if not isinstance(args, dict):
                raise HttpError(400)
            result = control(self.server.app, self.server.peer, self.command, self.path,
                             args, self.headers.get("X-Token", ""))
            status = 200
        except HttpError as exc:
            status, result = exc.status, {"error": "Steam: запрос недоступен (%s)." % exc.status}
        except (ValueError, OSError):
            status, result = 502, {"error": "Steam: ошибка обмена с хабом."}
        except Exception:
            self.server.app.log.exception("Steam gateway error")
            status, result = 500, {"error": "Steam: ошибка хаба."}
        finally:
            if conn:
                conn.close()
        raw = json.dumps(result, ensure_ascii=False).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(raw)
        except OSError:
            pass


def control(app, peer, method, path, args, token):
    # No query strings: they could override a token or a sanitized body field.
    if "?" in path or "#" in path:
        raise HttpError(403)
    app.interface.host = "127.0.0.1"
    username = "steam:" + str(peer)
    from .server_lobby import get
    lobby = get(app.hub)
    record = app.storage.get("credentials", "anonymous:" + username) or {}
    if record.get("account") and lobby.blocked(str(record["account"])):
        raise HttpError(403)
    if path == "/hub/info" and method == "GET":
        info = app.hub.info()
        if not info:
            raise HttpError(404)
        return info
    if path == "/login/auth" and method == "POST":
        with app.lock:
            credentials = app.storage.get("steam-guests", str(peer))
            if not credentials:
                credentials = {"key": secrets.token_hex(32)}
                app.storage.put("steam-guests", str(peer), credentials)
        clean = {"credential": "anonymous", "username": username,
                 "key": credentials["key"], "scopes": "game,profile,profile_write"}
        ctx = Ctx(app, method, ["login", "auth"], clean, {}, b"")
        return login.handle(ctx, ["auth"])
    info = login.resolve_token(app, token)
    if info.get("credential") != "anonymous:" + username:
        raise HttpError(403)
    parts = path.strip("/").split("/")
    # Never allow access_token supplied by a guest to override X-Token.
    args = {k: v for k, v in args.items() if k not in ("access_token", "token", "extend")}
    ctx = Ctx(app, method, parts, args, {"X-Token": token}, b"")
    if path == "/profile/profile/me" and method in ("GET", "POST"):
        if method == "POST":
            data = args.get("data")
            if not isinstance(data, dict):
                raise HttpError(400)
            ctx.args["data"] = {k: v for k, v in data.items() if k in FIELDS}
        return profile.handle(ctx, parts[1:])
    if method == "POST" and (path == "/game/join/brainout/lobby" or re.fullmatch(r"/game/room/brainout/[0-9]+/join", path)):
        ctx.args.clear()
        return game.handle(ctx, parts[1:])
    hub_methods = {"state": "GET", "maps": "GET", "zone": "POST", "radio": method, "leave": "POST", "server": method}
    if len(parts) == 2 and parts[0] == "hub" and hub_methods.get(parts[1]) == method:
        return app.hub.dispatch(ctx, parts[1])
    raise HttpError(403)


class Gateways:
    def __init__(self, app):
        self.app = app
        self.servers = {}

    def port(self, peer, content_port=None):
        key = peer, content_port
        if key not in self.servers:
            server = ThreadingHTTPServer(("127.0.0.1", 0), GatewayHandler)
            server.daemon_threads = True
            server.app, server.peer, server.content_port = self.app, peer, content_port
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .05}, daemon=True).start()
            self.servers[key] = server
        return self.servers[key].server_port

    def close(self):
        for server in self.servers.values():
            server.shutdown()
            server.server_close()
        self.servers.clear()
