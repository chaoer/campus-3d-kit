#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把标注网页导出的 JSON 导入三维场景配置。

默认目录结构（工具放在场景工程根目录下）：

    <project>/
      annotator/           标注页与项目数据
      src/                 场景配置（annotations.js / names.js）
      tools/               本脚本

用法：
    python3 tools/import_annotations.py annotations.json
    python3 tools/import_annotations.py annotations.json \
        --scene-dir ../my-scene/src --annotator-dir ../my-scene/annotator
    python3 tools/import_annotations.py annotations.json --bridges 71,72,73

输出：
    <annotator-dir>/project.json
    <annotator-dir>/project_data.js
    <scene-dir>/annotations.js
    <scene-dir>/names.js
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KINDS = [
    'water', 'road', 'building', 'boundary', 'plaza', 'parking', 'gate',
    'lamp', 'camera', 'note', 'terrainPoint', 'terrainLine', 'terrainArea',
]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('annotations', help='标注页「保存标注 JSON」导出的文件')
    ap.add_argument('--annotator-dir', default=str(ROOT / 'annotator'),
                    help='标注项目目录（默认 ./annotator）')
    ap.add_argument('--scene-dir', default=str(ROOT / 'src'),
                    help='场景配置目录（默认 ./src）')
    ap.add_argument('--bridges', default='',
                    help='兼容旧项目：把指定道路序号标为桥，逗号分隔，例如 71,72,73')
    ap.add_argument('--width-match-px', type=float, default=60.0,
                    help='旧项目道路宽度回填的最大中点距离（像素，默认 60）')
    args = ap.parse_args()

    src = Path(args.annotations).expanduser()
    if not src.exists():
        raise SystemExit(f'找不到标注文件：{src}')
    ann_dir = Path(args.annotator_dir).expanduser().resolve()
    scene_dir = Path(args.scene_dir).expanduser().resolve()
    ann_dir.mkdir(parents=True, exist_ok=True)
    scene_dir.mkdir(parents=True, exist_ok=True)

    d = json.loads(src.read_text(encoding='utf-8'))
    proj_p = ann_dir / 'project.json'
    proj = json.loads(proj_p.read_text(encoding='utf-8')) if proj_p.exists() else {'features': {}}

    feats = {}
    for k in KINDS:
        if k in d.get('features', {}):
            feats[k] = d['features'][k]
        else:  # 旧版导出没有该类型时沿用项目里的
            feats[k] = proj.get('features', {}).get(k, [])

    # 道路宽度：新导出缺失时按旧项目/几何补回，避免默认成 4m
    roads = feats['road']
    old_roads = proj.get('features', {}).get('road', [])

    def mid(f):
        pts = f['pts']
        return ((pts[0][0] + pts[-1][0]) / 2, (pts[0][1] + pts[-1][1]) / 2)

    used = set()
    for f in roads:
        if f.get('width'):
            continue
        mx, mz = mid(f)
        best = None
        for i, o in enumerate(old_roads):
            if i in used or not o.get('width'):
                continue
            ox, oz = mid(o)
            dist = ((mx - ox) ** 2 + (mz - oz) ** 2) ** 0.5
            if best is None or dist < best[0]:
                best = (dist, i, o['width'])
        if best and best[0] < args.width_match_px:
            f['width'] = best[2]
            used.add(best[1])
        else:
            f['width'] = 8 if len(f['pts']) > 10 else 1.5

    # 兼容旧项目：显式指定哪些道路序号是桥（新项目请直接在标注页标记 bridge）
    if args.bridges:
        for i in [int(x) for x in args.bridges.split(',') if x.strip()]:
            if 0 <= i < len(roads):
                roads[i]['bridge'] = True

    meta = d.get('meta') or proj.get('meta') or {}
    merged = {
        'meta': meta,
        'features': feats,
        'buildingOffsets': d.get('buildingOffsets', proj.get('buildingOffsets', {})),
        'buildingNames': d.get('buildingNames', proj.get('buildingNames', {})),
    }
    proj_p.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding='utf-8')
    (ann_dir / 'project_data.js').write_text(
        'window.PROJECT_DATA = ' + json.dumps(merged, ensure_ascii=False) + ';\n', encoding='utf-8')

    crop = meta.get('crop') or {'x': 0, 'y': 0}
    ox, oy = crop.get('x', 0), crop.get('y', 0)
    conv = lambda pts: [[round(x + ox, 1), round(y + oy, 1)] for x, y in pts]
    simple = lambda k: [{'name': f.get('name', ''), 'pts': conv(f['pts'])} for f in feats[k]]

    ann = {
        'water': [{'pts': conv(f['pts'])} for f in feats['water']],
        'roads': [dict({'w': f.get('width') or 4, 'pts': conv(f['pts'])},
                       **({'bridge': True} if f.get('bridge') else {}))
                  for f in roads],
        'plaza': simple('plaza'),
        'parking': simple('parking'),
        'gate': simple('gate'),
        'lamp': simple('lamp'),
        'camera': simple('camera'),
        'notes': [{'text': f.get('text', f.get('name', '')), 'pts': conv(f['pts'])}
                  for f in feats['note']],
        'terrainPoints': [{'pts': conv(f['pts']), 'dh': f.get('dh', 0), 'radius': f.get('radius', 25)}
                          for f in feats['terrainPoint']],
        'terrainLines': [{'pts': conv(f['pts']), 'dh': f.get('dh', 0), 'width': f.get('width', 15)}
                         for f in feats['terrainLine']],
        'terrainAreas': [{'pts': conv(f['pts']), 'dh': f.get('dh', 0)} for f in feats['terrainArea']],
        'buildingOffsets': merged['buildingOffsets'],
    }
    (scene_dir / 'annotations.js').write_text(
        'window.HW = window.HW || {};\nHW.ANN = ' + json.dumps(ann, ensure_ascii=False) + ';\n', encoding='utf-8')

    names = merged['buildingNames']
    lines = ''.join(f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)},\n" for k, v in names.items())
    (scene_dir / 'names.js').write_text(
        '/* 建筑名称表（由 tools/import_annotations.py 生成）：按 OSM 建筑 id 覆盖名称。\n'
        '   只有列在这里的建筑会显示。 */\n'
        'window.HW_NAMES_FILE = {\n' + lines + '};\n', encoding='utf-8')

    print('已导入：', {k: len(v) for k, v in feats.items()},
          '偏移', len(merged['buildingOffsets']), '名称', len(names),
          '小桥', sum(1 for r in roads if r.get('bridge')))
    if not names:
        print('提示：buildingNames 为空。若场景按名称白名单过滤，建筑将全部不显示。')
    for i, n in enumerate(ann['notes'], 1):
        print(f"备注 {i}: {n['text']}  @ 像素 {n['pts'][0]}")


if __name__ == '__main__':
    main()
