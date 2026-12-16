"""Point graph and actor state. A world is shared by one character and its viewer."""
from __future__ import annotations

import heapq
import json
import math
import os
import re
import tempfile
import threading
from pathlib import Path

POSES = {"stand": "站", "sit": "坐", "lie": "躺"}
COMPASS = {d: 45 * i for i, d in enumerate(("北", "东北", "东", "东南", "南", "西南", "西", "西北"))}
RELATIVE = {"前": 0, "右前": 45, "右": 90, "右后": 135, "身后": 180, "后": 180,
            "左后": -135, "左": -90, "左前": -45}
WEATHER = ("白天", "自动", "阴天", "夜晚", "雪景", "雨", "雷雨", "雾")


def number(x, lo=None, hi=None):
    try:
        n = float(x)
    except (ValueError, TypeError, OverflowError):
        raise ValueError("需要有效数字") from None
    if not math.isfinite(n) or (lo is not None and n < lo) or (hi is not None and n > hi):
        raise ValueError("数字超出范围")
    return n


def angle(value, previous):
    s = str(value).strip().removesuffix("边").removesuffix("面")
    if s in COMPASS:
        return COMPASS[s]
    if s in RELATIVE:
        return (previous + RELATIVE[s]) % 360
    return number(s) % 360


def bearing(a, b):
    return math.degrees(math.atan2(b["x"] - a["x"], a["z"] - b["z"])) % 360


def pose_key(value):
    for k, v in POSES.items():
        if value in (k, v):
            return k
    raise ValueError("姿势可选站、坐或躺")


def safe_path(root, *parts):
    path = root.joinpath(*parts).resolve()
    if not path.is_relative_to(root):
        raise ValueError("文件不在世界目录内")
    return path


def atomic_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False)
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


class World:
    def __init__(self, root, state_file=None):
        self.root = Path(root).resolve()
        self.file = Path(state_file) if state_file else None
        self.lock = threading.RLock()
        raw = json.loads(safe_path(self.root, "点位规划", "点位总表.json").read_text("utf-8-sig"))
        self.center = number(raw.get("center_yaw", 270)) % 360
        self.latitude = number(raw.get("latitude", 30), -89, 89)
        self.nodes = {}
        self.assets = {}
        for n in raw["nodes"]:
            i = n["id"]
            if not re.fullmatch(r"[\w-]{1,80}", i) or i in self.nodes:
                raise ValueError("地点编号重复或格式不正确")
            if not n["postures"] or not set(n["postures"]) <= POSES.keys():
                raise ValueError("无效姿势 " + i)
            n["x"], n["z"] = number(n["x"]), number(n["z"])
            self.nodes[i] = n
            self.assets[i] = {}
            for p in n["postures"]:
                number(n["poses"][p]["eye_y"])
                keys = ("白天", "阴天", "夜晚", "雪景", "mask")
                files = {k: safe_path(self.root, "成品", i, POSES[p], k + (".png" if k == "mask" else ".jpg"))
                         for k in keys}
                if files["白天"].is_file():
                    self.assets[i][p] = {k: path for k, path in files.items() if path.is_file()}
        if not self.nodes or any(i not in self.nodes for n in self.nodes.values() for i in n["links"]):
            raise ValueError("地点表为空或存在无效连接")
        self.grid = not any(self.assets.values())
        start = raw.get("start", next(iter(self.nodes)))
        if start not in self.nodes or not self.ready(start):
            raise ValueError("请给起点准备白天全景，或修改地图的 start")
        self.state = dict(node=start, posture=self.nodes[start]["postures"][0],
                          yaw=self.center, pitch=0, variant="白天", action="", holding="", rev=0)
        if self.file and self.file.is_file():
            obj = json.loads(self.file.read_text("utf-8"))
            if obj.get("node") not in self.nodes or not self.ready(obj["node"]):
                raise ValueError("存档地点在这张地图中不可用，请换一个数据目录")
            if obj["posture"] not in self.nodes[obj["node"]]["postures"] or obj["variant"] not in WEATHER:
                raise ValueError("存档与地图不匹配")
            self.state.update({k: obj[k] for k in self.state})

    def ready(self, node):
        return self.grid or bool(self.assets[node])

    def find(self, name):
        if name in self.nodes:
            return name
        ids = [i for i, n in self.nodes.items() if n["name"] == name]
        if len(ids) != 1:
            raise ValueError("地点不存在或重名，请使用地点编号")
        return ids[0]

    def path(self, start, end):
        if not self.ready(end):
            raise ValueError("此处还没有全景图")
        best, previous, heap = {start: 0}, {}, [(0, start)]
        while heap:
            cost, i = heapq.heappop(heap)
            if i == end:
                route = [end]
                while route[-1] != start:
                    route.append(previous[route[-1]])
                return list(reversed(route)), round(cost, 2)
            if cost != best[i]:
                continue
            a = self.nodes[i]
            for j in a["links"]:
                if not self.ready(j):
                    continue
                b = self.nodes[j]
                distance = cost + math.hypot(a["x"]-b["x"], a["z"]-b["z"])
                if distance < best.get(j, math.inf):
                    best[j], previous[j] = distance, i
                    heapq.heappush(heap, (distance, j))
        raise ValueError("两地之间没有已开放的通路")

    def places(self):
        return [dict(id=i, name=n["name"], x=n["x"], z=n["z"], indoor=n.get("indoor", False),
                     links=n["links"], ready=self.ready(i), postures=[POSES[p] for p in n["postures"]],
                     views={POSES[p]: [v for v in files if v != "mask"] for p, files in self.assets[i].items()})
                for i, n in self.nodes.items()]

    def asset(self, i, p):
        available = self.assets[i]
        if self.grid:
            return {}, p
        if not available:
            raise ValueError("没有可用全景")
        used = p if p in available else next(iter(available))
        return available[used], used

    def describe(self, state=None):
        s = dict(self.state if state is None else state)
        i, p = s["node"], s["posture"]
        n = self.nodes[i]
        files, used = self.asset(i, p)
        near = [dict(id=j, name=self.nodes[j]["name"], ready=self.ready(j),
                     yaw=round(bearing(n, self.nodes[j]), 1)) for j in n["links"]]
        return dict(s, name=n["name"], posture=POSES[p], eye=n["poses"][p]["eye_y"],
                    nearby=near, can=[POSES[a] for a in n["postures"]], grid=self.grid,
                    approx=p != used, imagePosture=POSES[used],
                    variants=[k for k in files if k != "mask"], indoor=n.get("indoor", False))

    def change(self, operation, args):
        """Validate a complete action on a copy before persisting anything."""
        with self.lock:
            s = self.state.copy()
            route, meters = [], 0
            if operation == "move" and not args.get("to"):
                raise ValueError("请选择目的地")
            if operation == "posture" and not args.get("posture"):
                raise ValueError("请选择姿势")
            target = args.get("to") if operation == "move" else args.get("place")
            if target and operation in ("act", "move", "posture"):
                dest = self.find(target)
                route, meters = self.path(s["node"], dest)
                if len(route) > 1:
                    n = self.nodes[dest]
                    p = "stand" if "stand" in n["postures"] else n["postures"][0]
                    s.update(node=dest, posture=p, pitch=0, action="",
                             yaw=bearing(self.nodes[route[-2]], n))
                    self._face(s)
            if "posture" in args and operation in ("act", "posture"):
                p = pose_key(args["posture"])
                n = self.nodes[s["node"]]
                if p not in n["postures"] and p == "stand" and n.get("kind") == "furniture":
                    floor = next((j for j in n["links"] if self.ready(j) and "stand" in self.nodes[j]["postures"]), None)
                    if floor:
                        s["node"] = floor
                        n = self.nodes[floor]
                if p not in n["postures"]:
                    raise ValueError("这里可用的姿势为 " + "、".join(POSES[k] for k in n["postures"]))
                s.update(posture=p, pitch=0, action="")
                self._face(s)
            if operation == "act":
                if not isinstance(args.get("action"), str) or not args["action"].strip():
                    raise ValueError("请描述动作")
                s["action"] = args["action"][:500]
                if "holding" in args:
                    s["holding"] = str(args["holding"])[:120]
            if "variant" in args:
                if args["variant"] not in WEATHER:
                    raise ValueError("画面版本不可用")
                s["variant"] = args["variant"]
            if "yaw" in args:
                s["yaw"] = angle(args["yaw"], s["yaw"])
            if "pitch" in args:
                s["pitch"] = number(args["pitch"], -90, 90)
            if s != self.state:
                s["rev"] += 1
                if self.file:
                    atomic_json(self.file, s)
                self.state = s
            return s.copy(), route, meters

    def _face(self, s):
        pose = self.nodes[s["node"]]["poses"][s["posture"]]
        view = pose.get("default_view", {})
        if view.get("yaw") is not None:
            s["yaw"] = number(view["yaw"]) % 360
        s["pitch"] = number(view.get("pitch", 90 if s["posture"] == "lie" else 0), -90, 90)
