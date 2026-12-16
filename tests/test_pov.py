import base64
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
from PIL import Image

from dsh_pov import Camera, World
from dsh_pov.camera import load_provider
from dsh_pov.server import make_server
from dsh_pov.view import render, _sample


@contextmanager
def running(server):
    worker = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        worker.join(3)
        server.server_close()


class WorldTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)
        self.map = "examples/seaside"
        self.w = World(self.map, self.dir / "state.json")

    def test_movement(self):
        w = self.w
        self.assertEqual(len(w.places()), 79)
        self.assertEqual(sum(p["ready"] for p in w.places()), 6)
        _, route, _ = w.change("move", {"to":"s1"})
        self.assertEqual(route, ["w1", "gw_in", "gw_out", "s1"])
        w.change("posture", {"posture":"躺"})
        self.assertEqual(w.describe()["pitch"], 90)
        w.change("act", {"action":"观察", "holding":"地图"})
        saved = World(self.map, self.dir / "state.json")
        self.assertEqual(saved.describe(), w.describe())
        s, _, _ = saved.change("move", {"to":"进门处"})
        self.assertEqual(s["posture"], "stand")
        self.assertEqual(s["action"], "")
        self.assertEqual(s["holding"], "地图")
        self.assertFalse(saved.describe()["approx"])
        saved.change("posture", {"posture":"坐"})
        self.assertTrue(saved.describe()["approx"])

    def test_blocked(self):
        before = self.w.state.copy()
        with self.assertRaises(ValueError):
            self.w.change("move", {"to":"i2"})
        with self.assertRaises(ValueError):
            self.w.change("move", {"to":"i1", "pitch":-110})
        with self.assertRaises(ValueError):
            self.w.change("move", {"to":"田埂"})
        self.assertEqual(self.w.state, before)

    def test_no_images(self):
        world = World("examples/starter")
        self.assertTrue(world.grid)
        s, path, _ = world.change("move", {"to":"C"})
        self.assertEqual(path, ["w1", "w2", "w3"])
        self.assertTrue(render(world, s, (300, 200))[1]["grid"])
        with self.assertRaises(ValueError):
            Camera(world, self.dir).capture({})

    def test_sphere(self):
        # The left and right edges are the same direction.
        strip = np.array([[12, 8, 4, 2]], dtype=np.uint8)
        uv = np.array([0., 1.], dtype=np.float32)
        np.testing.assert_array_equal(_sample(strip, uv, uv), [7, 7])
        w = self.w
        first, _, _ = w.change("look", {"yaw":"东", "pitch":90})
        second, _, _ = w.change("look", {"yaw":"身后"})
        self.assertEqual((first["yaw"], second["yaw"]), (90, 270))
        self.assertEqual(render(w, first, (90, 60))[0].size, (90, 60))
        day = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)
        s, _, _ = w.change("move", {"to":"s1", "variant":"自动"})
        im, meta = render(w, s, (180, 120), now=day)
        self.assertEqual(meta["environment"]["daylight"], 1)
        self.assertEqual(im.size, (180, 120))
        for k in ("阴天", "夜晚", "雪景"):
            _, m = render(w, {**s, "variant":k}, (120, 80))
            self.assertEqual(m["source"], k)

    def test_camera(self):
        w = self.w
        old = w.state.copy()
        shots = []
        def adapter(shot):
            shots.append(shot)
            return shot.background
        cam = Camera(w, self.dir / "album", adapter)
        _, photo = cam.capture({})
        self.assertFalse(shots)
        self.assertEqual(photo["camera"]["yaw"], 270)
        prompt = "  自己写的提示词\n保留换行  "
        result, selfie = cam.capture({"prompt":prompt}, True)
        self.assertEqual(shots[0].prompt, prompt)
        self.assertEqual(selfie["camera"]["yaw"], 90)
        self.assertEqual(selfie["camera"]["resultSize"], [1024, 1536])
        self.assertEqual(result[:2], b"\xff\xd8")
        _, remote = cam.capture({"cameraNode":"w2", "orientation":"方"}, True)
        self.assertEqual(remote["camera"]["node"], "w2")
        self.assertEqual(remote["actor"], "w1")
        self.assertEqual(old, w.state)
        self.assertEqual(len(list(cam.album.glob("*.jpg"))), 3)
        self.assertEqual(len(list(cam.album.glob("*.json"))), 3)
        self.assertFalse(any(prompt.strip() in p.read_text("utf-8") for p in cam.album.glob("*.json")))

    def test_nonstandard_provider(self):
        got = []
        class Local(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass
            def do_POST(self):
                msg = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                got.append(msg)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"image":msg["background"]}).encode())

        ref = self.dir / "actor.png"
        tile = Image.new("RGBA", (30, 40))
        tile.paste((255,10,10,255), (4,4,23,25))
        tile.save(ref)
        cam = Camera(self.w, self.dir, load_provider("providers/http_json.py"), [ref])
        with running(HTTPServer(("127.0.0.1", 0), Local)) as url:
            with patch.dict(os.environ, {"POV_IMAGE_URL":url, "POV_IMAGE_KEY":"", "POV_IMAGE_MODEL":""}):
                cam.capture({"prompt":"test"}, True)
        self.assertEqual(len(got), 1)
        self.assertEqual(set(got[0]), {"prompt","background","references","width","height"})
        self.assertEqual(base64.b64decode(got[0]["references"][0])[:4], b"\x89PNG")
        cam = Camera(self.w, self.dir, load_provider("providers/cutout.py"), [ref])
        result, _ = cam.capture({}, True)
        with Image.open(io.BytesIO(result)) as pic:
            self.assertGreater(pic.getpixel((512, 700))[0], 220)

    def test_api(self):
        with running(make_server(Camera(self.w, self.dir), 0)) as url:
            with urlopen(url+"/api/where", timeout=5) as resp:
                self.assertFalse(json.load(resp)["selfie"])
            for route, origin, code in [("look","https://example.com",403),("selfie",url,400)]:
                req = Request(url+"/api/"+route, b"{}", {"Content-Type":"application/json","Origin":origin})
                with self.assertRaises(HTTPError) as exc:
                    urlopen(req, timeout=5)
                self.assertEqual(exc.exception.code, code)
            req = Request(url+"/api/move", b'{"to":"s1","vfov":160}', {"Content-Type":"application/json"})
            with self.assertRaises(HTTPError) as exc:
                urlopen(req, timeout=5)
            self.assertEqual(exc.exception.code, 400)
            self.assertEqual(self.w.state["node"], "w1")
            if shutil.which("node"):
                subprocess.run(["node","tests/dsh.mjs",url.split(":")[-1]], check=True, timeout=20)


if __name__ == "__main__":
    unittest.main()
