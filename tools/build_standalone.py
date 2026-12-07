#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 index.html 及其本地脚本内联成单文件离线版。

用法：
    python3 tools/build_standalone.py
    python3 tools/build_standalone.py path/to/index.html
    python3 tools/build_standalone.py path/to/index.html --out dist/site.html

规则：
- 只内联 <script src="..."></script> 形式的本地脚本；
- http(s):// 与 // 开头的外链保持不动；
- 按 HTML 中的原始顺序内联，依赖顺序不会乱；
- 默认输出到 index.html 同级的 dist/<title>.html。
"""
import argparse
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_RE = re.compile(r'<script\s+src=(["\'])(.*?)\1\s*>\s*</script>', re.I)
TITLE_RE = re.compile(r'<title>(.*?)</title>', re.I | re.S)


def slugify(title: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\s]+', '-', html.unescape(title)).strip('-')
    return s or 'standalone'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('index', nargs='?', default=str(ROOT / 'index.html'),
                    help='入口 HTML（默认 ./index.html）')
    ap.add_argument('--out', help='输出文件（默认 dist/<title>.html）')
    args = ap.parse_args()

    index = Path(args.index).expanduser().resolve()
    if not index.exists():
        raise SystemExit(f'找不到入口文件：{index}')
    root = index.parent
    text = index.read_text(encoding='utf-8')

    inlined, skipped, missing = 0, [], []

    def repl(m):
        nonlocal inlined
        src = m.group(2)
        if src.startswith(('http://', 'https://', '//', 'data:')):
            skipped.append(src)
            return m.group(0)
        p = (root / src).resolve()
        if not p.exists():
            missing.append(str(p))
            return m.group(0)
        code = p.read_text(encoding='utf-8')
        inlined += 1
        return '<script>\n' + code + '\n</script>'

    out_html = SCRIPT_RE.sub(repl, text)

    if missing:
        raise SystemExit('以下脚本不存在：\n  ' + '\n  '.join(missing))
    if not inlined:
        print('警告：没有找到可内联的本地 <script src>。', file=sys.stderr)

    m = TITLE_RE.search(text)
    title = (m.group(1).strip() if m else 'standalone')
    out = Path(args.out).expanduser().resolve() if args.out else root / 'dist' / f'{slugify(title)}.html'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(out_html, encoding='utf-8')
    print(f'已内联 {inlined} 个脚本，跳过外链 {len(skipped)} 个')
    print(f'输出：{out}（{out.stat().st_size / 1024:.0f} KB）')


if __name__ == '__main__':
    main()
