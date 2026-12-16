"""Equirectangular projection, with horizontal wrap and bounded working memory."""
from __future__ import annotations

import io
import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw

from .environment import celestial, conditions, directions, precipitation
from .world import number

MAX_PIXELS = 36_000_000


@lru_cache(maxsize=5)
def _read(path, mask):
    with Image.open(path) as im:
        if im.width * im.height > MAX_PIXELS or im.width != im.height * 2:
            raise ValueError("全景和遮罩须为 2:1，最多 3600 万像素")
        if mask:
            return np.asarray(im.convert("RGB").getchannel("R"))
        return np.asarray(im.convert("RGB"))


def panorama(path):
    return _read(path, path.name == "mask.png")


def _sample(img, u, v):
    h, w = img.shape[:2]
    x = u * w - .5
    y = np.clip(v * h - .5, 0, h - 1)
    i, j = np.floor(x).astype(np.int32), y.astype(np.int32)
    dx, dy = x - i.astype(np.float32), y - j.astype(np.float32)
    i %= w
    e, k = (i + 1) % w, np.minimum(j + 1, h - 1)
    if img.ndim == 3:
        dx, dy = dx[..., None], dy[..., None]
    top = img[j, i]*(1-dx) + img[j, e]*dx
    bot = img[k, i]*(1-dx) + img[k, e]*dx
    return top*(1-dy) + bot*dy


def _grid(width, height, state, node):
    im = Image.new("RGB", (width, height), "#22425a")
    draw = ImageDraw.Draw(im)
    step = max(20, width//10)
    for x in range(0, width, step):
        draw.line((x, 0, x, height), fill="#47647a")
    for y in range(0, height, step):
        draw.line((0, y, width, y), fill="#47647a")
    label = f"DEMO   {node}   {state['yaw']:.0f} deg / {state['pitch']:.0f} deg"
    draw.text((width//2, height//2), label, fill="#faffff", anchor="mm", font_size=max(12, width//38))
    return im


def render(world, state, size=(864, 540), vfov=66, now=None):
    w, h = size
    if w < 1 or h < 1 or max(w, h) > 4096 or w*h > 9_000_000:
        raise ValueError("输出尺寸超出范围")
    vfov = number(vfov, 15, 125)
    ty = math.tan(math.radians(vfov) / 2)
    i, p = state["node"], state["posture"]
    files, used = world.asset(i, p)
    env = conditions(state["variant"], world.latitude, now)
    meta = dict(environment=env, grid=world.grid, approx=used != p, width=w, height=h,
                yaw=state["yaw"], pitch=state["pitch"], vfov=vfov, node=i, pose=used)
    if world.grid:
        return _grid(w, h, state, i), meta
    inside = world.nodes[i].get("indoor", False)
    kind = env["weather"]
    variant = {"阴天": "阴天", "雨": "阴天", "雷雨": "阴天", "雪景": "雪景"}.get(kind, "白天")
    sky = files.get("mask")
    daylight = env["daylight"]
    base = files.get(variant, files["白天"])
    night = files.get("夜晚")
    meta["source"] = "夜晚" if night and daylight == 0 else base.stem
    meta["simulated"] = (variant not in files and daylight > 0) or (not night and daylight < 1)
    a = state["yaw"]
    front = directions(a, state["pitch"])
    right = directions(a + 90, 0)
    up = np.cross(right, front)
    xs = (np.arange(w, dtype=np.float32) + .5 - w/2) * (2*ty/h)
    row = front + xs[:, None]*right
    canvas = np.empty((h, w, 3), np.uint8)
    for start in range(0, h, 128):
        ys = (h/2 - .5 - np.arange(start, min(start+128, h), dtype=np.float32))*(2*ty/h)
        rays = row[None, ...] + ys[:, None, None]*up
        rays /= np.linalg.norm(rays, axis=2, keepdims=True)
        u = (np.arctan2(rays[..., 0], -rays[..., 2])/(2*math.pi) + .5 - world.center/360) % 1
        v = .5 - np.arcsin(np.clip(rays[..., 1], -1, 1)) / math.pi
        rgb = _sample(panorama(base), u, v)
        if not inside and variant not in files:
            rgb *= .81
        if daylight < 1:
            dark = _sample(panorama(night), u, v) if night else rgb * np.array([.23,.32,.52], np.float32)
            rgb = rgb * daylight + dark * (1 - daylight)
        if not inside:
            if sky and state["variant"] == "自动":
                celestial(rgb, rays, _sample(panorama(sky), u, v) / 255, env)
            if kind == "雾":
                rgb += ((78 + 135*daylight) - rgb)*.47
            if kind == "雷雨":
                rgb *= .63
        canvas[start:start+len(ys)] = np.clip(rgb + .5, 0, 255).astype(np.uint8)
    image = Image.fromarray(canvas)
    if not inside and (kind != "雪景" or state["variant"] == "自动" or variant not in files):
        precipitation(image, env)
    return image, meta


def jpeg(image, quality=92):
    out = io.BytesIO()
    image.convert("RGB").save(out, "JPEG", quality=quality)
    return out.getvalue()
