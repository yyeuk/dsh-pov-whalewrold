# dsh-pov-whalewrold

给 AI 角色一个可以走动、环顾、拍照和自拍的第一视角世界。可以接入 DSH，也可以直接在浏览器里逛。

随附 [79 个地点的地图](examples/seaside/点位规划/点位总表.json) 和 11 张全景参考图，能从屋里一路走到海边。拍照在本地完成，自拍可以用透明角色图，也可以接自己的生图 API。

![从西院望向海边，右侧是可以走到的地点](examples/preview.jpg)

在项目根目录用 Python 3.10+ 运行，打开 [本地预览](http://127.0.0.1:8731/)。

```sh
python -m pip install -r requirements.txt
python -m dsh_pov
```

[接入 DSH 和生图服务](接入.md) · [制作自己的地图与全景图](接入.md#制作自己的世界) · [提示词助手](tools/prompts.html)（下载后打开）

代码和文档采用 [MIT](LICENSE)。示例图片供演示和参考，单独授权范围见[素材说明](接入.md#素材说明)。
