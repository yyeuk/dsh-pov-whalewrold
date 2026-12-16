"""The image provider is an explicit, server-side choice, never an HTTP argument."""
from __future__ import annotations

import importlib.util
import io
import math
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable
from uuid import uuid4

from PIL import Image, ImageOps

from .view import jpeg, render
from .world import angle, atomic_json, bearing, number, pose_key

MAX_FILE = 24 * 1024 * 1024


@dataclass(frozen=True)
class Shot:
    prompt: str
    background: bytes           # JPEG, from the selected camera
    references: tuple[bytes, ...]  # PNG, supplied at startup
    width: int
    height: int


def load_provider(path):
    if not path:
        return None
    spec = importlib.util.spec_from_file_location("pov_provider", Path(path).resolve())
    if spec is None or spec.loader is None:
        raise ValueError("请选择一个 Python 相机适配器")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "generate", None)):
        raise ValueError("适配器需要提供 generate(shot) 函数")
    return module.generate


def decode_image(data):
    if not isinstance(data, bytes) or len(data) > MAX_FILE:
        raise ValueError("需要不超过 24 MiB 的图片字节")
    with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as source:
        if source.width*source.height > 24_000_000:
            raise ValueError("图片像素过多")
        return ImageOps.exif_transpose(source).convert("RGBA")


def reference(path):
    with Path(path).open("rb") as f:
        im = decode_image(f.read(MAX_FILE+1))
    im.thumbnail((2048, 2048))
    im.info.clear()
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


class Camera:
    def __init__(self, world, album, provider: Callable[[Shot], bytes] | None = None, refs=()):
        self.world = world
        self.album = Path(album)
        self.provider = provider
        if len(refs) > 4:
            raise ValueError("最多四张角色参考图")
        self.refs = tuple(reference(path) for path in refs)
        self._busy = threading.Lock()

    def frame(self, actor, args, selfie=False):
        camera = actor.copy()
        w = self.world
        if selfie:
            dest = w.find(args.get("cameraNode") or actor["node"])
            same = dest == actor["node"]
            if not w.ready(dest):
                raise ValueError("相机位置缺少全景")
            node = w.nodes[dest]
            camera["node"] = dest
            if not same:
                camera["posture"] = node["postures"][0]
            if "cameraLevel" in args:
                p = {"高": "站", "中": "坐", "低": "躺"}.get(args["cameraLevel"], args["cameraLevel"])
                camera["posture"] = pose_key(p)
                if camera["posture"] not in node["postures"]:
                    raise ValueError("这个位置不支持指定的相机高度")
            if same:
                camera["yaw"] = (actor["yaw"] + 180) % 360
                camera["pitch"] = -80 if actor["posture"] == "lie" else -10
            else:
                subject = w.nodes[actor["node"]]["poses"][actor["posture"]]
                lens = node["poses"][camera["posture"]]
                camera["yaw"] = bearing(node, w.nodes[actor["node"]])
                d = math.hypot(node["x"]-w.nodes[actor["node"]]["x"], node["z"]-w.nodes[actor["node"]]["z"])
                camera["pitch"] = math.degrees(math.atan2(subject["eye_y"]-lens["eye_y"], d))
        if "yaw" in args:
            camera["yaw"] = angle(args["yaw"], camera["yaw"])
        if "pitch" in args:
            camera["pitch"] = number(args["pitch"], -90, 90)
        orientation = args.get("orientation", "竖" if selfie else "横")
        sizes = {"横": (1536, 1024), "竖": (1024, 1536), "方": (1024, 1024)}
        if orientation not in sizes:
            raise ValueError("画幅可选横、竖或方")
        return render(w, camera, sizes[orientation], args.get("vfov", 76 if selfie else 60))

    def capture(self, args, selfie=False):
        if self.world.grid:
            raise ValueError("演示网格没有实景，请先添加全景图")
        actor = self.world.state.copy()
        if selfie and self.provider is None:
            raise ValueError("自拍尚未接入，请在启动时选择 --provider")
        prompt = args.get("prompt", "")
        if selfie and (not isinstance(prompt, str) or len(prompt) > 5000):
            raise ValueError("自拍提示词最多 5000 字")
        if selfie and not self._busy.acquire(blocking=False):
            raise ValueError("一张自拍正在生成，请稍后再试")
        try:
            pic, meta = self.frame(actor, args, selfie)
            data = jpeg(pic, 95)
            if selfie:
                shot = Shot(prompt, data, self.refs, *pic.size)
                try:
                    result = self.provider(shot)
                    output = decode_image(result)
                except Exception:
                    # Do not echo provider URLs, responses, access keys or the original prompt.
                    raise RuntimeError("自拍生成失败，请在本机检查适配器和返回图片") from None
                data = jpeg(output, 95)
                meta["resultSize"] = list(output.size)
        finally:
            if selfie:
                self._busy.release()
        name = "selfie" if selfie else "photo"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        stem = f"{stamp}-{name}-{uuid4().hex[:12]}"
        self.album.mkdir(parents=True, exist_ok=True)
        target = self.album / (stem + ".jpg")
        record = dict(kind=name, actor=actor["node"], posture=actor["posture"], camera=meta)
        target.write_bytes(data)
        atomic_json(target.with_suffix(".json"), record)
        return data, {**record, "filename": target.name}
