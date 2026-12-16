"""Loopback API. Only explicit /api/selfie requests may invoke a provider."""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .view import render, jpeg
from .world import number

WEB = Path(__file__).with_name("web")
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
COMMANDS = {"where", "move", "posture", "act", "look", "photo", "selfie", "view"}


def encoded(data):
    return {"mediaType": "image/jpeg", "data": base64.b64encode(data).decode("ascii")}


class API:
    def __init__(self, camera):
        self.camera = camera
        self.world = camera.world
        self.frames = threading.BoundedSemaphore(3)

    def state(self, s=None):
        return {"ok": True, "me": self.world.describe(s), "selfie": self.camera.provider is not None}

    def call(self, command, args):
        if command not in COMMANDS or not isinstance(args, dict):
            raise ValueError("请求格式不正确")
        if command == "where":
            return {**self.state(), "places": self.world.places()}
        if not self.frames.acquire(blocking=False):
            raise ValueError("正在取景，请稍后再试")
        try:
            if command in ("photo", "selfie"):
                data, info = self.camera.capture(args, command == "selfie")
                return {**self.state(), "capture": info, "image": encoded(data)}
            vfov = number(args.get("vfov", 66), 15, 125)
            if command == "view":
                s, route, meters = self.world.state.copy(), [], 0
            else:
                s, route, meters = self.world.change(command, args)
            result = {**self.state(s), "route": route, "meters": meters}
            if args.get("withView", True):
                size = (576, 360) if args.get("quick") else (1152, 720)
                image, info = render(self.world, s, size, vfov)
                result.update(image=encoded(jpeg(image, 82 if args.get("quick") else 92)), frame=info)
            return result
        finally:
            self.frames.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "POV/1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, data, typ="application/json", status=200):
        if typ == "application/json":
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", typ + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def _allowed(self):
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if host not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
            return False
        return (origin is None or origin == "http://" + host) and self.headers.get("Sec-Fetch-Site") not in ("cross-site", "same-site")

    def do_GET(self):
        if not self._allowed():
            return self._send({"error": "仅限本机同源访问"}, status=403)
        path = urlsplit(self.path).path
        api = self.server.api
        if path in STATIC:
            file, typ = STATIC[path]
            return self._send((WEB / file).read_bytes(), typ)
        if path == "/api/ping":
            return self._send({"ok": True, "name": "dsh-pov-whalewrold"})
        if path == "/api/where":
            return self._send(api.call("where", {}))
        if path == "/api/me":
            return self._send(api.state())
        if path == "/api/places":
            return self._send({"ok": True, "places": api.world.places()})
        self._send({"error": "未找到"}, status=404)

    def do_POST(self):
        if not self._allowed():
            return self._send({"error": "仅限本机同源访问"}, status=403)
        if not self.path.startswith("/api/") or self.path[5:] not in COMMANDS:
            return self._send({"error": "未找到"}, status=404)
        if self.headers.get_content_type() != "application/json":
            return self._send({"error": "请使用 JSON"}, status=415)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 32768:
                return self._send({"error": "请求体须在 32 KiB 内"}, status=413)
            args = json.loads(self.rfile.read(size).decode("utf-8"))
            result = self.server.api.call(self.path[5:], args)
        except (ValueError, UnicodeError) as err:
            return self._send({"ok": False, "error": str(err)[:180]}, status=400)
        except (TypeError, KeyError, OverflowError):
            return self._send({"ok": False, "error": "请检查参数类型和地点编号"}, status=400)
        except RuntimeError as err:
            return self._send({"ok": False, "error": str(err)[:140]}, status=502)
        except Exception:
            return self._send({"ok": False, "error": "取景失败，请检查地图素材和本地存储"}, status=500)
        self._send(result)


def make_server(camera, port):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.api = API(camera)
    return server
