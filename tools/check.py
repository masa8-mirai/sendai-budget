"""data/*.json の検算をして、結果を data/checks.json に書き、index.html に埋め込む。

    python3 tools/check.py

どれか1つでも合わなければ、終了コード1で止まる（埋め込みはする）。
出典の総額・財源内訳合計は、仙台市「令和8年度予算説明書」総括表の値。
"""
import json
import pathlib
import re
import sys
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT / 'data'

# 令和8年度一般会計当初予算の総額と前年度（令和7年度当初）の総額（千円）
TOTAL, TOTAL_PREV = 730_647_000, 675_675_000
# 総括表の財源内訳合計（千円）
FUNDING = {'国庫支出金': 125_416_462, '県支出金': 38_770_910,
           '市債': 81_312_600, 'その他': 103_034_088, '一般財源': 382_112_940}
POPULATION = 1_059_546  # 住民基本台帳、令和8年4月1日現在


def load(name):
    return json.loads((D / f'{name}.json').read_text(encoding='utf-8'))


def main():
    rk, rko, ek, eko, kk, pop = (load(n) for n in
        ['rev_kan', 'rev_kou', 'exp_kan', 'exp_kou', 'rev_kikin', 'population'])
    checks = []

    def add(label, ok, n, detail=''):
        checks.append({'group': '令和8年度 当初予算（一般会計）',
                       'label': label, 'ok': bool(ok), 'n': n, 'detail': detail})

    s = sum(r['amount'] for r in rk)
    add('歳入の款の合計＝予算書の総額（7,306億円）', s == TOTAL, 1, f'{s:,}千円')
    s = sum(r['prev'] for r in rk)
    add('歳入の款の前年度の合計＝令和7年度当初の総額（6,757億円）', s == TOTAL_PREV, 1, f'{s:,}千円')
    s = sum(r['amount'] for r in ek)
    add('歳出の款の合計＝予算書の総額', s == TOTAL, 1, f'{s:,}千円')
    s = sum(r['prev'] for r in ek)
    add('歳出の款の前年度の合計＝令和7年度当初の総額', s == TOTAL_PREV, 1, f'{s:,}千円')
    pct = round((TOTAL - TOTAL_PREV) / TOTAL_PREV * 100, 1)
    add('前年度比は+8.1%', pct == 8.1, 1, f'+{TOTAL - TOTAL_PREV:,}千円（+{pct}%）')
    ok = [r for r in ek if r['kenkoku'] + r['chihousai'] + r['sonota'] + r['ippan'] == r['amount']]
    add('歳出の款ごとに、財源内訳4つ（国県支出金・市債・その他・一般財源）の合計＝款の額',
        len(ok) == len(ek), len(ek), f'{len(ok)}/{len(ek)}')
    ok = [r for r in ek if r['kokko'] + r['ken'] == r['kenkoku']]
    add('歳出の款ごとに、国庫支出金＋県支出金＝国県支出金', len(ok) == len(ek), len(ek), f'{len(ok)}/{len(ek)}')
    for lab, field in [('国庫支出金', 'kokko'), ('県支出金', 'ken'), ('市債', 'chihousai'),
                       ('その他', 'sonota'), ('一般財源', 'ippan')]:
        s = sum(r[field] for r in ek)
        add(f'財源内訳の{lab}の合計＝総括表の合計', s == FUNDING[lab], 1, f'{s:,}千円')
    for side, kan, kou in [('歳入', rk, rko), ('歳出', ek, eko)]:
        sk = defaultdict(int)
        for r in kou:
            sk[r['kan']] += r['amount']
        ok = [r for r in kan if sk[r['kan']] == r['amount']]
        add(f'{side}の款ごとに、項の合計＝款の額', len(ok) == len(kan), len(kan),
            f'{len(ok)}/{len(kan)}（{len(kou)}項）')
    kuri = next(r['amount'] for r in rk if r['kan'] == '繰入金')
    s = sum(k['amount'] for k in kk)
    add('繰入金の内訳（基金17件＋特別会計3件）の合計＝繰入金の款の額', s == kuri, 1, f'{s:,}千円')
    tax = next(r['amount'] for r in rk if r['kan'] == '市税')
    add('市税＝2,548億円', tax == 254_846_000, 1, f'{tax:,}千円')
    ippan = sum(r['ippan'] for r in ek)
    add('一般財源は予算全体の52.3%', round(ippan / TOTAL * 100, 1) == 52.3, 1,
        f'{ippan:,}千円（{ippan / TOTAL * 100:.1f}%）')
    p = pop[0]['population']
    add('人口＝1,059,546人（住民基本台帳、令和8年4月1日）', p == POPULATION, 1, f'{p:,}人')
    pc = round(TOTAL * 1000 / p / 1e4, 1)
    tpc = round(tax * 1000 / p / 1e4, 1)
    add('市民1人あたりの予算は約69.0万円、市税は約24.1万円',
        pc == 69.0 and tpc == 24.1, 1, f'予算{pc}万円／市税{tpc}万円')
    # サンキー図の左→まん中が財源区分の合計と合うか（推計分を含む）
    g = defaultdict(int)
    for r in rk:
        g[r['group']] += r['amount']
    zaicho = next(k['amount'] for k in kk if k['fund'] == '財政調整基金')
    kokko, ken = sum(r['kokko'] for r in ek), sum(r['ken'] for r in ek)
    to_g = (g['市税'] + g['地方交付税'] + g['地方消費税交付金'] + g['譲与税・各種交付金']
            + (g['国庫支出金'] - kokko) + (g['県支出金'] - ken) + zaicho)
    other_g = ippan - to_g
    flows_ok = (0 <= other_g <= g['その他の収入']
                and to_g + other_g == ippan
                and (g['基金の取り崩しなど'] - zaicho) + (g['その他の収入'] - other_g)
                    == sum(r['sonota'] for r in ek))
    add('お金の流れ（左→まん中）の推計分を含め、財源区分の合計と一致', flows_ok, 1,
        f'その他の収入のうち一般財源は{other_g:,}千円（推計）')

    out = {'checks': checks}
    (D / 'checks.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    block = '<script id="check-data">window.KM_CHECKS = ' + json.dumps(out, ensure_ascii=False) + ';</script>'
    html = re.sub(r'<script id="check-data">.*?</script>', lambda m: block, html, flags=re.S)
    (ROOT / 'index.html').write_text(html, encoding='utf-8')

    ng = [c for c in checks if not c['ok']]
    for c in checks:
        print(('OK ' if c['ok'] else 'NG ') + c['label'] + ' ' + c['detail'])
    print(f"\n{len(checks) - len(ng)}/{len(checks)} checks OK")
    return 1 if ng else 0


if __name__ == '__main__':
    sys.exit(main())
