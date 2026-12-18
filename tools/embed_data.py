"""data/*.json（checks.json を除く）を index.html の dash._load(...) に埋め込む。

    python3 tools/embed_data.py

各 build_*.py でデータを再生成したあとに実行する。
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
ORDER = ['rev_kan', 'exp_kan', 'rev_kou', 'exp_kou', 'rev_kikin', 'population',
         'projects', 'hojo', 'compare', 'funds', 'fiscal']


def main():
    data = {}
    for name in ORDER:
        p = DATA / f'{name}.json'
        if p.exists():
            data[name] = json.loads(p.read_text(encoding='utf-8'))
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    block = '<script>dash._load(' + json.dumps(data, ensure_ascii=False) + ');</script>'
    html2, n = re.subn(r'<script>dash\._load\(\{.*\}\);</script>',
                       lambda m: block, html, flags=re.S)
    if n != 1:
        print(f'dash._load block not found (n={n})', file=sys.stderr)
        return 1
    (ROOT / 'index.html').write_text(html2, encoding='utf-8')
    print('embedded:', ', '.join(data.keys()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
