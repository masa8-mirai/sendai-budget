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

    def add(label, ok, n, detail='', group='令和8年度 当初予算（一般会計）'):
        checks.append({'group': group,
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

    # --- 完全版データ（事業一覧・補助金等・他市比較・基金と財政）---
    proj, hojo, cmp_, funds, fiscal = (load(n) for n in
        ['projects', 'hojo', 'compare', 'funds', 'fiscal'])
    G2 = '事業一覧・補助金等（令和8年度 当初予算）'
    s = sum(r['amount'] for r in proj)
    add('事業一覧の合計＝予算書の総額（カバー率100%）', s == TOTAL, len(proj),
        f'{len(proj):,}件 {s:,}千円', G2)
    pk = defaultdict(int)
    for r in proj:
        pk[r['kan']] += r['amount']
    ok = [r for r in ek if pk[r['kan']] == r['amount']]
    add('事業一覧は款ごとに款の額と一致', len(ok) == len(ek), len(ek),
        f"{len(ok)}/{len(ek)}", G2)
    add('事業一覧に負の金額・空の事業名がない',
        all(r['amount'] >= 0 and r['name'] for r in proj), len(proj), '', G2)
    s = sum(r['amount'] for r in hojo)
    kinds = defaultdict(int)
    for r in hojo:
        kinds[r['kind']] += 1
    add('補助金等一覧は名称ベース抽出（節18の全内訳ではない）',
        0 < s < TOTAL and all(r['amount'] > 0 for r in hojo), len(hojo),
        f"{len(hojo)}件 {s:,}千円（" + '・'.join(f'{k}{v}件' for k, v in kinds.items()) + '）', G2)

    G3 = '他市との比較（令和6年度決算・普通会計）'
    codes = list(cmp_['names'].keys())
    add('政令指定都市20市すべて収録（同一年度・同一基準）',
        len(codes) == 20 and cmp_['meta']['year'] == 'R6', 20,
        cmp_['meta']['year_label'] + '・' + cmp_['meta']['basis'][:20] + '…', G3)
    pc_ok = 0
    for code in codes:
        r = cmp_['series'][code]['R6']
        if abs(r['saishutsu_pc'] - r['saishutsu'] * 1000 / r['pop']) <= 1:
            pc_ok += 1
    add('1人あたり歳出＝歳出総額÷人口（全20市）', pc_ok == 20, 20, f'{pc_ok}/20', G3)
    sd = cmp_['series'][cmp_['sendai']]['R6']
    add('仙台市の歳入・歳出が令和6年度決算カードと一致',
        sd['sainyu'] == 624_902_682 and sd['saishutsu'] == 616_736_747, 1,
        f"歳入{sd['sainyu']:,}千円・歳出{sd['saishutsu']:,}千円", G3)
    add('基金残高＝財政調整＋減債＋その他特定目的（全20市）',
        all(cmp_['series'][c]['R6']['kikin_total'] ==
            cmp_['series'][c]['R6']['kikin_zaicho'] + cmp_['series'][c]['R6']['kikin_gensai']
            + cmp_['series'][c]['R6']['kikin_tokutei'] for c in codes), 20, '20/20', G3)

    G4 = '基金と財政'
    fc = funds['forecast_r8_end']
    named = sum(f['balance_oku'] for f in fc['named_funds'])
    add('令和8年度末見込みの基金残高（一般会計1,830億円＝名前の挙がった6基金＋その他）',
        named + fc['other_general_funds_oku_derived'] == fc['general_account_oku'] == 1830,
        6, f"6基金{named:,}億円＋その他{fc['other_general_funds_oku_derived']}億円（計算値）", G4)
    add('財政調整基金の令和8年度末見込みは14億円、市債管理基金は1,172億円',
        fc['named_funds_oku']['財政調整基金'] == 14
        and fc['named_funds_oku']['市債管理基金'] == 1172, 2,
        'みんなの財政のミカタ 令和8年度予算版 p.6', G4)
    fl = funds['flows_r8_initial_budget']['kurinyuukin']
    add('令和8年度当初予算の繰入金が歳入明細と一致',
        fl['total_thousand_yen'] == kuri
        and fl['from_funds_thousand_yen'] + fl['from_special_accounts_thousand_yen'] == kuri,
        1, f"{fl['total_thousand_yen']:,}千円", G4)
    ser = funds['ordinary_account_fund_series']['series']
    add('普通会計の基金現在高（令和7年度末1,037億円、令和3〜7年度の推移）',
        len(ser) == 5 and ser[-1]['kikin_total_thousand_yen'] == 103_664_392,
        5, '土地開発基金を含まず、市債管理基金の全額は含まない', G4)
    debt = funds['debt']['forecast_r8_end_ordinary']
    add('市債残高の令和8年度末見込み8,021億円＝通常債＋特別債',
        debt['tsujo_oku'] + debt['tokubetsu_oku'] == debt['total_oku'] == 8021,
        1, f"通常債{debt['tsujo_oku']:,}億円＋特別債{debt['tokubetsu_oku']:,}億円", G4)
    lat = fiscal['latest_r7']
    add('財政指標の最新は令和7年度決算（財政力指数0.860・経常収支比率97.9%）',
        lat['zaiseiryoku_shisu'] == 0.86 and lat['keijo_shushi_hiritsu_pct'] == 97.9
        and len(fiscal['indicators_series']) == 5, 5,
        '実質公債費比率4.6%・将来負担比率38.6%', G4)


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
