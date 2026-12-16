"""Small deterministic local sky model. No network, location or clock service."""
import math
from datetime import datetime
from random import Random

import numpy as np
from PIL import Image, ImageDraw


def conditions(mode, latitude, now=None):
    dt = now or datetime.now().astimezone()
    hour = dt.hour + dt.minute / 60 + dt.second / 3600
    day = dt.timetuple().tm_yday
    lat = math.radians(latitude)
    decl = math.radians(23.44 * math.sin(2 * math.pi * (day - 81) / 365.25))

    def body(t, d):
        h = (t - 12) * math.pi / 12
        east = -math.cos(d) * math.sin(h)
        north = math.sin(d)*math.cos(lat) - math.cos(d)*math.sin(lat)*math.cos(h)
        up = math.sin(d)*math.sin(lat) + math.cos(d)*math.cos(lat)*math.cos(h)
        return [round(math.degrees(math.atan2(east, north)) % 360, 2),
                round(math.degrees(math.asin(min(1, max(-1, up)))), 2)]

    sun = body(hour, decl)
    phase = ((dt.timestamp() / 86400 - 10962.76) / 29.53059) % 1
    moon = body(hour - 24 * phase, -decl)
    quarter = ((dt.month % 12) // 3 + (2 if latitude < 0 else 0)) % 4
    season = "冬春夏秋"[quarter]
    rng = Random(f"{dt.date()}-{dt.hour//4}")
    weather = mode
    if mode == "自动":
        weather = rng.choices(["晴", "阴天", "雨", "雾", "雪景" if season == "冬" else "雷雨"],
                              [47, 25, 16, 6, 6])[0]
        t = min(1, max(0, (sun[1] + 6) / 12))
        light = t*t*(3-2*t)
    else:
        light = 0 if mode == "夜晚" else 1
    return {"time": dt.isoformat(timespec="seconds"), "season": season, "weather": weather,
            "daylight": round(light, 4), "sun": sun, "moon": moon,
            "wind": round(rng.uniform(0.4, 7), 1), "moonPhase": round(phase, 3)}


def directions(az, alt):
    a, h = math.radians(az), math.radians(alt)
    return np.array([math.sin(a)*math.cos(h), math.sin(h), -math.cos(a)*math.cos(h)], np.float32)


def celestial(rgb, rays, sky, env):
    """Only draw in the sky channel of a registered mask, in simulated time mode."""
    if env["weather"] != "晴":
        return
    for name, color, strength in (("sun", (255, 234, 173), 1.0), ("moon", (218, 227, 253), .8)):
        az, alt = env[name]
        if alt < -1:
            continue
        dot = (rays * directions(az, alt)).sum(axis=-1)
        bloom = np.exp(np.minimum(0, (dot - 1) * 150))
        disc = np.clip((dot - .9995) * 6000, 0, 1)
        amount = ((disc*.88 + .28*bloom).clip(0, 1) * sky * strength)[..., None]
        rgb += (np.array(color, np.float32) - rgb)*amount


def precipitation(pic, env):
    kind = env["weather"]
    if kind not in ("雨", "雷雨", "雪景"):
        return pic
    draw = ImageDraw.Draw(pic, "RGBA")
    w, h = pic.size
    rng = Random(env["time"])
    size = max(1, w//900)
    for _ in range(w*h//(2100 if kind == "雷雨" else 4100)):
        x, y = rng.randrange(w), rng.randrange(h)
        if kind == "雪景":
            r = rng.randint(1, size + 1)
            draw.ellipse((x-r, y-r, x+r, y+r), fill=(245, 249, 255, rng.randint(90, 200)))
        else:
            draw.line((x, y, x-3*size, y+rng.randint(7, 17)*size),
                      fill=(225, 234, 249, rng.randint(45, 110)), width=size)
    return pic
