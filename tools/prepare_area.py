#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""为标注工具准备一个区域：下载卫星瓦片、拼接底图、下载 OSM 参考数据、生成 area.js / refdata.js / project_data.js。

用法示例：
    python3 tools/prepare_area.py --bbox 114.5260,30.4938,114.5330,30.5000 --zoom 18 --name campus2
    python3 tools/prepare_area.py --center 30.4969,114.5295 --width-m 1200 --height-m 1200 --zoom 19 --provider google

范围建议：
    园区边界明确（landuse / 围墙 / 红线）时，优先按边界多边形做 80–150 m 缓冲取景
    （边界可能不规则或多块，多块取并集）；底图只能输出矩形，取缓冲范围的外接矩形。
    只保留园区与紧贴边界的道路，不要外扩到周边街区。

参数：
    --bbox lon0,lat0,lon1,lat1   区域经纬度范围（WGS84）
    --center lat,lon             或用中心点 + --width-m/--height-m
    --zoom                       瓦片级别（默认 19；谷歌/Esri 通常最高 19-20）
    --provider auto|google|esri  底图来源，auto 先谷歌失败则 Esri
    --name                       区域名称，用于输出文件名
    --out                        输出目录（默认 annotator/）
    --layout-ox/--layout-oy      标注坐标原点（像素，默认图片中心）
    --layout-scale               米/像素（默认按纬度与 zoom 计算）
    --theta                      场景旋转角（度，默认 0）
    --no-osm                     跳过 OSM 下载
    --keep-project               保留输出目录已有的 project.json / project_data.js
"""
import argparse
import concurrent.futures as cf
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TILE = 256
UA = "campus-annotation-tool/1.0 (personal research)"


def deg2num(lat, lon, z):
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    r = math.radians(lat)
    y = (1.0 - math.log(math.tan(r) + 1.0 / math.cos(r)) / math.pi) / 2.0 * n
    return x, y


def num2deg(x, y, z):
    n = 2 ** z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    return lat, lon


def tile_urls(provider, z, x, y):
    google = f"https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}"
    esri = f"https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
    if provider == "google":
        return [google]
    if provider == "esri":
        return [esri]
    return [google, esri]


def fetch_tile(provider, z, x, y, cache):
    p = cache / f"{z}_{x}_{y}.jpg"
    if p.exists() and p.stat().st_size > 2000:
        return p
    for url in tile_urls(provider, z, x, y):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            data = urllib.request.urlopen(req, timeout=30).read()
            if len(data) > 2000:
                p.write_bytes(data)
                return p
        except Exception:
            continue
    return None


def osm_data(bbox):
    lon0, lat0, lon1, lat1 = bbox
    q = (
        "[out:json][timeout:90];("
        f'way["highway"]({lat0},{lon0},{lat1},{lon1});'
        f'way["railway"="tram"]({lat0},{lon0},{lat1},{lon1});'
        f'way["building"]({lat0},{lon0},{lat1},{lon1});'
        f'way["natural"="water"]({lat0},{lon0},{lat1},{lon1});'
        f'way["waterway"]({lat0},{lon0},{lat1},{lon1});'
        f'way["landuse"~"industrial|construction|recreation_ground"]({lat0},{lon0},{lat1},{lon1});'
        f'way["barrier"~"fence|wall"]({lat0},{lon0},{lat1},{lon1});'
        ");out tags geom;"
    )
    data = urllib.parse.urlencode({"data": q}).encode()
    endpoints = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
        "https://overpass.private.coffee/api/interpreter",
    ]
    last = None
    for attempt in range(3):
        for ep in endpoints:
            try:
                req = urllib.request.Request(ep, data=data, headers={"User-Agent": UA})
                return json.loads(urllib.request.urlopen(req, timeout=120).read().decode("utf-8"))
            except Exception as e:
                last = e
        time.sleep(2 + attempt * 2)
    raise last


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", help="lon0,lat0,lon1,lat1")
    ap.add_argument("--center", help="lat,lon")
    ap.add_argument("--width-m", type=float, default=1000)
    ap.add_argument("--height-m", type=float, default=1000)
    ap.add_argument("--zoom", type=int, default=19)
    ap.add_argument("--provider", choices=["auto", "google", "esri"], default="auto")
    ap.add_argument("--name", default="area")
    ap.add_argument("--out", default=str(ROOT / "annotator"))
    ap.add_argument("--layout-ox", type=float)
    ap.add_argument("--layout-oy", type=float)
    ap.add_argument("--layout-scale", type=float)
    ap.add_argument("--theta", type=float, default=0.0)
    ap.add_argument("--no-osm", action="store_true")
    ap.add_argument("--keep-project", action="store_true")
    ap.add_argument("--max-tiles", type=int, default=2000)
    args = ap.parse_args()

    if args.bbox:
        lon0, lat0, lon1, lat1 = [float(v) for v in args.bbox.split(",")]
    elif args.center:
        lat, lon = [float(v) for v in args.center.split(",")]
        dlat = args.height_m / 2 / 110950.0
        dlon = args.width_m / 2 / (111320.0 * math.cos(math.radians(lat)))
        lon0, lat0, lon1, lat1 = lon - dlon, lat - dlat, lon + dlon, lat + dlat
    else:
        sys.exit("需要 --bbox 或 --center")

    z = args.zoom
    xf0, yf0 = deg2num(lat1, lon0, z)  # top-left
    xf1, yf1 = deg2num(lat0, lon1, z)  # bottom-right
    x0, y0, x1, y1 = int(xf0), int(yf0), int(xf1), int(yf1)
    ntiles = (x1 - x0 + 1) * (y1 - y0 + 1)
    if ntiles > args.max_tiles:
        sys.exit(f"瓦片数 {ntiles} 超过 --max-tiles={args.max_tiles}，请降低 zoom 或缩小范围")
    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    cache = out / f"tiles_{args.name}"
    cache.mkdir(exist_ok=True)

    print(f"瓦片范围 x {x0}..{x1}, y {y0}..{y1}（{ntiles} 张，zoom {z}）")
    tasks = [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]
    fails = []
    with cf.ThreadPoolExecutor(10) as ex:
        for (x, y), p in zip(tasks, ex.map(lambda t: fetch_tile(args.provider, z, t[0], t[1], cache), tasks)):
            if p is None:
                fails.append((x, y))
    if fails:
        print(f"警告：{len(fails)} 张瓦片下载失败，将用空白占位：{fails[:5]}")
    print("拼接底图…")

    try:
        from PIL import Image
    except ImportError:
        sys.exit("需要 Pillow：pip install pillow")

    W = (x1 - x0 + 1) * TILE
    H = (y1 - y0 + 1) * TILE
    img = Image.new("RGB", (W, H), (0, 0, 0))
    for j, y in enumerate(range(y0, y1 + 1)):
        for i, x in enumerate(range(x0, x1 + 1)):
            p = cache / f"{z}_{x}_{y}.jpg"
            if p.exists() and p.stat().st_size > 2000:
                try:
                    im = Image.open(p).convert("RGB")
                    img.paste(im, (i * TILE, j * TILE))
                except Exception:
                    pass
    image_name = f"{args.name}_z{z}.jpg"
    img.save(out / image_name, quality=88, optimize=True)

    lat_mid, lon_mid = num2deg((xf0 + xf1) / 2, (yf0 + yf1) / 2, z)
    mpp = 156543.03392 * math.cos(math.radians(lat_mid)) / (2 ** z)
    ox = args.layout_ox if args.layout_ox is not None else W / 2
    oy = args.layout_oy if args.layout_oy is not None else H / 2
    scale = args.layout_scale or mpp

    area = {
        "name": args.name,
        "image": image_name,
        "zoom": z,
        "mpp": mpp,
        "crop": {"x": 0, "y": 0},
        "layout": {"OX": ox, "OY": oy, "S": scale, "thetaDeg": args.theta},
        "bbox": [lon0, lat0, lon1, lat1],
        "tile": {"x0": x0, "y0": y0, "z": z},
        "source": args.provider,
    }
    (out / "area.js").write_text("window.AREA = " + json.dumps(area, ensure_ascii=False) + ";\n", encoding="utf-8")

    ref = {"crop": area["crop"], "mpp": mpp, "roads": [], "buildings": [], "boundaries": [], "water": []}
    if not args.no_osm:
        print("下载 OSM（道路/建筑/水体/边界）…")
        try:
            data = osm_data([lon0, lat0, lon1, lat1])

            def to_px(lat, lon):
                px, py = deg2num(lat, lon, z)
                return [round((px - x0) * TILE, 1), round((py - y0) * TILE, 1)]

            for el in data.get("elements", []):
                tags = el.get("tags", {})
                geom = el.get("geometry", [])
                if len(geom) < 2:
                    continue
                pts = [to_px(p["lat"], p["lon"]) for p in geom]
                if tags.get("building"):
                    ref["buildings"].append({"id": str(el.get("id")), "name": tags.get("name", ""), "pts": pts})
                elif tags.get("natural") == "water" or tags.get("waterway"):
                    ref["water"].append({"name": tags.get("name", ""), "pts": pts})
                elif tags.get("landuse") or tags.get("barrier"):
                    ref["boundaries"].append({"name": tags.get("name", ""), "pts": pts})
                else:
                    kind = "tram" if tags.get("railway") == "tram" else tags.get("highway", "road")
                    ref["roads"].append({"kind": kind, "name": tags.get("name", ""), "pts": pts})
            print(f"OSM：道路 {len(ref['roads'])}，建筑 {len(ref['buildings'])}，"
                  f"水体 {len(ref['water'])}，边界 {len(ref['boundaries'])}")
        except Exception as e:
            print("OSM 下载失败（不影响标注）：", e)
    (out / "refdata.js").write_text("window.REF = " + json.dumps(ref, ensure_ascii=False) + ";\n", encoding="utf-8")

    project_path = out / "project_data.js"
    if not (args.keep_project and project_path.exists()):
        kinds = ["water", "road", "building", "boundary", "plaza", "parking", "gate", "lamp", "camera", "note",
                 "terrainPoint", "terrainLine", "terrainArea"]
        proj = {
            "meta": {"tool": "campus-annotator", "area": args.name, "image": image_name,
                     "crop": area["crop"], "mpp": mpp, "layout": area["layout"]},
            "features": {k: [] for k in kinds},
            "buildingOffsets": {}, "buildingNames": {},
        }
        project_path.write_text("window.PROJECT_DATA = " + json.dumps(proj, ensure_ascii=False) + ";\n", encoding="utf-8")
        (out / "project.json").write_text(json.dumps(proj, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"完成：{out / image_name}（{W}×{H}，{mpp:.3f} m/px）")
    print(f"配置：{out / 'area.js'} / refdata.js / project_data.js")
    print("打开 annotator/index.html 开始标注。")


if __name__ == "__main__":
    main()
