import argparse
import hashlib
import os
from pathlib import Path

from .camera import Camera, load_provider
from .server import make_server
from .world import World


def main():
    cli = argparse.ArgumentParser(description="第一视角世界 · 本地预览与 DSH 工具接口")
    cli.add_argument("--world", type=Path, default=Path("examples/seaside"), help="含点位规划和成品的目录")
    cli.add_argument("--data", type=Path, help="独立存档及相册目录")
    cli.add_argument("--port", type=int, default=8731)
    cli.add_argument("--provider", type=Path, help="受信任的 Python 自拍适配器文件")
    cli.add_argument("--reference", type=Path, action="append", default=[], help="角色参考图，可重复指定")
    args = cli.parse_args()
    if not (args.world / "点位规划" / "点位总表.json").is_file():
        cli.error("缺少点位总表，请在项目根目录运行或传入 --world")
    key = hashlib.sha256(str(args.world.resolve()).encode()).hexdigest()[:10]
    data = args.data or Path(".local") / key
    if args.provider and args.provider.resolve() == Path("providers/cutout.py").resolve() and not args.reference:
        cli.error("本地合成模式需要 --reference 透明角色图.png")
    if args.provider and args.provider.resolve() == Path("providers/http_json.py").resolve() and not os.environ.get("POV_IMAGE_URL"):
        cli.error("请设置 POV_IMAGE_URL 为生图接口地址，详见接入.md")
    world = World(args.world, data / "state.json")
    camera = Camera(world, data / "album", load_provider(args.provider), args.reference)
    with make_server(camera, args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}/   ·   Ctrl+C 退出", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
