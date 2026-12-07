#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""标注数据自检：坐标、道路宽度、多边形自交、道路穿楼、无桥跨水、空备注。

用法：
    python3 tools/validate_annotations.py
    python3 tools/validate_annotations.py --annotations annotator/project.json \
        --area annotator/area.js --ref annotator/refdata.js
    python3 tools/validate_annotations.py --strict   # 有警告时退出码 1

输出只读，不修改任何文件。
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLOSED = ['water', 'building', 'boundary', 'plaza', 'parking', 'gate', 'terrainArea']


def load_js_object(path: Path, var: str):
    text = path.read_text(encoding='utf-8')
    m = re.search(r'\b' + re.escape(var) + r'\s*=\s*(\{.*\})\s*;?\s*$', text, re.S)
    if not m:
        raise SystemExit(f'{path} 中找不到 {var} = {{...}}')
    return json.loads(m.group(1))


def seg_cross(a, b, c, d):
    """两条线段是否在内部真正相交（共享端点/共线不算）。"""
    def cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    d1, d2 = cross(c, d, a), cross(c, d, b)
    d3, d4 = cross(a, b, c), cross(a, b, d)
    return ((d1 > 1e-9 and d2 < -1e-9) or (d1 < -1e-9 and d2 > 1e-9)) and \
           ((d3 > 1e-9 and d4 < -1e-9) or (d3 < -1e-9 and d4 > 1e-9))


def poly_edges(pts):
    return [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]


def self_intersects(pts):
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or (i + 1) % n == j:
                continue
            c, d = pts[j], pts[(j + 1) % n]
            if seg_cross(a, b, c, d):
                return True
    return False


def point_in_poly(x, z, pts):
    inside = False
    for i, j in zip(range(len(pts)), range(-1, len(pts) - 1)):
        xi, zi = pts[i]
        xj, zj = pts[j]
        if ((zi > z) != (zj > z)) and (x < (xj - xi) * (z - zi) / (zj - zi + 1e-12) + xi):
            inside = not inside
    return inside


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--annotations', default=str(ROOT / 'annotator/project.json'))
    ap.add_argument('--area', default=str(ROOT / 'annotator/area.js'))
    ap.add_argument('--ref', default=str(ROOT / 'annotator/refdata.js'))
    ap.add_argument('--strict', action='store_true', help='有警告时返回非零退出码')
    ap.add_argument('--max-report', type=int, default=6, help='每类最多报告几条（默认 6）')
    args = ap.parse_args()

    proj_p = Path(args.annotations).expanduser()
    if not proj_p.exists():
        raise SystemExit(f'找不到标注项目：{proj_p}')
    proj = json.loads(proj_p.read_text(encoding='utf-8'))
    area = load_js_object(Path(args.area).expanduser(), 'AREA')
    ref = {}
    ref_p = Path(args.ref).expanduser()
    if ref_p.exists():
        try:
            ref = load_js_object(ref_p, 'REF')
        except SystemExit:
            ref = {}

    layout = area.get('layout') or {}
    S = layout.get('S') or area.get('mpp') or 0.26
    OX, OY = layout.get('OX', 0), layout.get('OY', 0)
    th = math.radians(layout.get('thetaDeg', 0) or 0)
    crop = area.get('crop') or {'x': 0, 'y': 0}
    cx, cy = crop.get('x', 0), crop.get('y', 0)
    cos_t, sin_t = math.cos(th), math.sin(th)

    def w(p):
        mx, my = p[0] + cx, p[1] + cy
        dx, dz = (mx - OX) * S, (my - OY) * S
        return (dx * cos_t - dz * sin_t, dx * sin_t + dz * cos_t)

    feats = proj.get('features') or {}
    warns = []

    def warn(msg):
        warns.append(msg)

    # 1. 数量
    counts = {k: len(v) for k, v in feats.items() if isinstance(v, list)}
    print('== 标注校验 ==')
    print(f'S={S:.4f} m/px  OX={OX}  OY={OY}  theta={layout.get("thetaDeg", 0)}°  '
          f'crop=({cx},{cy})')
    print('要素：' + ('  '.join(f'{k} {v}' for k, v in counts.items()) or '（空）'))
    if not any(counts.values()):
        warn('所有要素为空，请确认导出的 JSON 是否正确。')

    # 2. 道路宽度
    for i, r in enumerate(feats.get('road', [])):
        if not r.get('width') or float(r.get('width') or 0) <= 0:
            warn(f'道路 {i}（{r.get("name", "")}）缺少宽度，导入时会默认 4 m 或 1.5 m。')

    # 3. 多边形点数与自交
    for kind in CLOSED:
        for i, f in enumerate(feats.get(kind, [])):
            pts = f.get('pts') or []
            if len(pts) < 3:
                warn(f'{kind} {i}（{f.get("name", "")}）点数 < 3。')
                continue
            if self_intersects([w(p) for p in pts]):
                warn(f'{kind} {i}（{f.get("name", "")}）轮廓自交。')

    # 4. 道路穿楼（标注建筑 + OSM 参考建筑）
    buildings = [('annot:' + str(f.get('name', i)), [w(p) for p in (f.get('pts') or [])])
                 for i, f in enumerate(feats.get('building', []))]
    buildings += [('osm:' + str(b.get('name') or b.get('id', i)), [w(p) for p in (b.get('pts') or [])])
                  for i, b in enumerate(ref.get('buildings', []))]
    buildings = [(n, p) for n, p in buildings if len(p) >= 3]
    hits = 0
    for ri, r in enumerate(feats.get('road', [])):
        rp = [w(p) for p in (r.get('pts') or [])]
        for name, bp in buildings:
            crossed = False
            for a, b in zip(rp, rp[1:]):
                for c, d in poly_edges(bp):
                    if seg_cross(a, b, c, d):
                        crossed = True
                        break
                if crossed:
                    break
            if not crossed and rp and point_in_poly(rp[len(rp) // 2][0], rp[len(rp) // 2][1], bp):
                crossed = True
            if crossed:
                hits += 1
                if hits <= args.max_report:
                    warn(f'道路 {ri}（{r.get("name", "")}）穿过 {name}；确认是有意穿楼还是标注偏移。')
    if hits > args.max_report:
        warn(f'另有 {hits - args.max_report} 条道路穿楼未展开。')

    # 5. 道路跨水但没标桥
    waters = [[w(p) for p in (f.get('pts') or [])] for f in feats.get('water', [])]
    waters = [p for p in waters if len(p) >= 3]
    hits = 0
    for ri, r in enumerate(feats.get('road', [])):
        if r.get('bridge'):
            continue
        rp = [w(p) for p in (r.get('pts') or [])]
        for wp in waters:
            if any(seg_cross(a, b, c, d) for a, b in zip(rp, rp[1:]) for c, d in poly_edges(wp)):
                hits += 1
                if hits <= args.max_report:
                    warn(f'道路 {ri}（{r.get("name", "")}）跨过水体但未标 bridge，桥面可能被水面裁掉。')
                break
    if hits > args.max_report:
        warn(f'另有 {hits - args.max_report} 条跨水道路未展开。')

    # 6. 空备注 / 空名称
    for i, n in enumerate(feats.get('note', [])):
        if not (n.get('text') or n.get('name') or '').strip():
            warn(f'备注 {i} 内容为空。')
    if not (proj.get('buildingNames') or {}):
        warn('buildingNames 为空：若场景按名称白名单过滤，建筑会全部不显示。')

    # 输出
    if warns:
        print(f'\n发现 {len(warns)} 条警告：')
        for i, m in enumerate(warns, 1):
            print(f'  [{i}] {m}')
    else:
        print('\n未发现问题。')
    if args.strict and warns:
        sys.exit(1)


if __name__ == '__main__':
    main()
