#!/usr/bin/env python3
"""他市との比較データ（data/compare.json / data/compare.csv）を作る。

仙台市 vs 政令指定都市20市。すべて同一年度・同一基準:
令和6年度決算（普通会計）、総務省「市町村別決算状況調」の公開xlsx 5表
（概況・歳入・目的別歳出・性質別歳出・地方債現在高等）から抽出する。
令和7年度分は市町村別決算状況調が未公表（令和9年3月公表予定）のため、
20市そろう最新は令和6年度。年度を混ぜない。

出典:
  総務省 地方財政状況調査関係資料
    https://www.soumu.go.jp/iken/jokyo_chousa_shiryo.html
  市町村別決算状況調（令和6年度）都市分 5表
    https://www.soumu.go.jp/main_content/001061669.xlsx （概況）
    https://www.soumu.go.jp/main_content/001061670.xlsx （歳入）
    https://www.soumu.go.jp/main_content/001061671.xlsx （目的別歳出）
    https://www.soumu.go.jp/main_content/001061672.xlsx （性質別歳出）
    https://www.soumu.go.jp/main_content/001061673.xlsx （地方債現在高等）
  仙台市 決算カード（照合用）
    https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/card.html
    令和6年度決算カードPDF
    https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/documents/r6kessanncard_kakutei.pdf

金額の単位: 総額（ssk・sainyu・saishutsu・chihozei・kikin_*・chihosai・
tannendo等）は千円、1人あたり（*_pc）は円（住民基本台帳登載人口
令和7年1月1日現在で割ったもの）。人口は人、比率は％、財政力指数は指数。

使い方: python3 tools/build_compare.py
  （初回はxlsxを tools/src/compare/ にダウンロード。tools/src/ はgitignore済み。
    index.html への埋め込みはしない。統合は別途行う。）
"""
import csv
import io
import json
import pathlib
import re
import statistics
import urllib.request

import openpyxl

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / 'tools' / 'src' / 'compare'
BASE = 'https://www.soumu.go.jp/main_content/'

YEAR = 'R6'
YEAR_LABEL = '令和6年度決算'
RETRIEVED = '2026-12-19'  # xlsx取得日。再取得したら更新する
# 市町村別決算状況調 令和6年度 都市分 [概況, 歳入, 目的別, 性質別, 地方債現在高等]
FILES = ['001061669', '001061670', '001061671', '001061672', '001061673']

SENDAI = '041009'
# 政令指定都市20市（団体コード: 団体名）。人口順ではなく都道府県コード順。
CITIES = {
    '011002': '札幌市', '041009': '仙台市', '111007': 'さいたま市', '121002': '千葉市',
    '141003': '横浜市', '141305': '川崎市', '141500': '相模原市', '151009': '新潟市',
    '221007': '静岡市', '221309': '浜松市', '231002': '名古屋市', '261009': '京都市',
    '271004': '大阪市', '271403': '堺市', '281000': '神戸市', '331007': '岡山市',
    '341002': '広島市', '401005': '北九州市', '401307': '福岡市', '431001': '熊本市',
}
# 人口が仙台に近い市（小諸版の ruiji に相当）
NEAR = ['011002', '281000', '401307', '141305']  # 札幌市・神戸市・福岡市・川崎市

# 仙台市 令和6年度決算カード（上記PDF）との照合値。金額は千円。
SENDAI_CARD = {
    'sainyu': 624902682, 'saishutsu': 616736747, 'chihozei': 233179032,
    'minsei': 222454159, 'kyoiku': 118440175, 'doboku': 60580015,
    'kensetsu': 76429549, 'kikin_total': 117619814, 'chihosai': 757422978,
    'keijo': 98.8, 'jisshitsu_kosai': 4.9, 'shorai_futan': 44.6,
    # 財政力指数は決算カードでは0.873、決算状況調xlsxでは小数第2位の0.87
}


def fetch(fid):
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / f'{fid}.xlsx'
    if not p.exists():
        req = urllib.request.Request(BASE + f'{fid}.xlsx', headers={'User-Agent': 'Mozilla/5.0'})
        p.write_bytes(urllib.request.urlopen(req, timeout=60).read())
    return p


def load_table(fid):
    """決算状況調の1表を {団体コード: {見出し: 値}} にする（小諸版 build_compare.py と同じ方式）。
    見出しは複数行を '/' でつなぐ。"""
    out = {}
    for ws in openpyxl.load_workbook(fetch(fid), read_only=True, data_only=True):
        rows = list(ws.iter_rows(values_only=True))
        h = next(i for i, r in enumerate(rows)
                 if r and '団体名' in [str(c).strip() if c else '' for c in r])
        ncol = max(len(r) for r in rows)
        hdr = []
        for j in range(ncol):
            parts = [str(rows[i][j]).replace('\n', '').replace('　', '')
                     for i in range(h, h + 6)
                     if j < len(rows[i]) and rows[i][j] not in (None, '')]
            hdr.append('/'.join(parts))
        for r in rows[h + 6:]:
            if r and len(r) > 14 and r[14] and re.fullmatch(r'\d{6}', str(r[14])):
                out.setdefault(str(r[14]), {}).update(
                    {hdr[j]: r[j] for j in range(15, len(r)) if r[j] is not None})
    return out


def pick(d, pat):
    for k, v in d.items():
        if re.search(pat, k):
            return v
    return None


def num(x):
    """数値化。'-'（該当なし）は0ではなくNoneにする（将来負担比率など）。"""
    if isinstance(x, (int, float)):
        return x
    return None


def num0(x):
    v = num(x)
    return 0 if v is None else v


def indicators(t):
    """1団体の5表から指標を計算する。金額は千円、1人あたりは円。"""
    g, rv, mk, se, sa = t
    pop = pick(g, r'^住民基本台帳登載人口')
    ssk = pick(g, r'^標準財政規模')

    def pc(x):
        x = num(x)
        return None if x is None else round(x * 1000 / pop)

    minsei = num(pick(mk, r'^三/民生費'))
    kyoiku = num(pick(mk, r'^十/教育費'))
    doboku = num(pick(mk, r'^八/土木費'))
    kensetsu = num(pick(se, r'^六/普通建設事業費'))
    return {
        'pop': pop,
        'zaiseiryoku': pick(g, r'^財政力指数'),
        'keijo': pick(g, r'^経常収支比率'),
        'jisshitsu_kosai': pick(g, r'実質公債費比率'),
        'shorai_futan': num(pick(g, r'将来負担比率')),
        'zaicho_ratio': round(num(pick(sa, r'財政調整基金')) / ssk * 100, 1),
        'saishutsu_pc': pc(pick(g, r'^歳出総額')),
        'chihozei_pc': pc(pick(rv, r'^一/地方税$')),
        'furusato_pc': pc(pick(rv, r'ふるさと納税')),
        'chihosai_pc': pc(pick(sa, r'^地方債現在高')),
        'kikin_pc': pc(pick(sa, r'^積立金現在高$')),
        'minsei_pc': pc(minsei),
        'kyoiku_pc': pc(kyoiku),
        'doboku_pc': pc(doboku),
        'kensetsu_pc': pc(kensetsu),
        'shokuin_pk': round(num(pick(se, r'職員総数')) / pop * 1000, 2),
        # 以下は千円のまま
        'ssk': ssk,
        'sainyu': num(pick(g, r'^歳入総額')),
        'saishutsu': num(pick(g, r'^歳出総額')),
        'chihozei': num(pick(rv, r'^一/地方税$')),
        'minsei': minsei,
        'kyoiku': kyoiku,
        'doboku': doboku,
        'kensetsu': kensetsu,
        'kikin_total': num(pick(sa, r'^積立金現在高$')),
        'kikin_zaicho': num0(pick(sa, r'財政調整基金')),
        'kikin_gensai': num0(pick(sa, r'^減債基金')),
        'kikin_tokutei': num0(pick(sa, r'その他特定目的基金')),
        'chihosai': num(pick(sa, r'^地方債現在高')),
        'tannendo': num0(pick(g, r'^単年度収支')),
        'tsumitate': num0(pick(g, r'^積立金/\(G\)')),
        'kuriage': num0(pick(g, r'^繰上償還金')),
        'torikuzushi': num0(pick(g, r'^積立金取崩し額')),
        'jisshitsu_tannendo': num(pick(g, r'^実質単年度収支')),
    }


def purpose_total(mk):
    """目的別歳出の大分類合計。労働費・諸支出金は内訳の合計で取る。"""
    parts = [r'^一/議会費', r'^二/総務費', r'^三/民生費', r'^四/衛生費',
             r'^六/農林水産業費', r'^七/商工費', r'^八/土木費', r'^九/消防費',
             r'^十/教育費', r'^十一/災害復旧費', r'^十二/公債費', r'^十四/前年度繰上充用金']
    total = sum(num0(pick(mk, p)) for p in parts)
    total += num0(pick(mk, r'失業対策費')) + num0(pick(mk, r'労働諸費'))
    total += (num0(pick(mk, r'普通財産取得費')) + num0(pick(mk, r'公営企業費'))
              + num0(pick(mk, r'市町村たばこ税都道府県交付金')))
    return total


RAW = ['ssk', 'sainyu', 'saishutsu', 'chihozei', 'minsei', 'kyoiku', 'doboku', 'kensetsu',
       'kikin_total', 'kikin_zaicho', 'kikin_gensai', 'kikin_tokutei', 'chihosai',
       'tannendo', 'tsumitate', 'kuriage', 'torikuzushi', 'jisshitsu_tannendo']


def main():
    tables = [load_table(f) for f in FILES]
    series = {}
    for code, name in CITIES.items():
        for i, tb in enumerate(tables):
            if code not in tb:
                raise SystemExit(f'{name}({code}) が表{i}にない')
            if str(tb[code].get('団体名', '')).strip() != name:
                raise SystemExit(f'団体名不一致: {code} {tb[code].get("団体名")} != {name}')
        series[code] = {YEAR: indicators([tb[code] for tb in tables])}

    # 検算1: 積立金現在高 = 財政調整基金 + 減債基金 + その他特定目的基金（全20市）
    bad = [CITIES[c] for c in CITIES
           if series[c][YEAR]['kikin_total'] != (series[c][YEAR]['kikin_zaicho']
                                                 + series[c][YEAR]['kikin_gensai']
                                                 + series[c][YEAR]['kikin_tokutei'])]
    if bad:
        raise SystemExit(f'積立金現在高と内訳の合計が合わない: {bad}')

    # 検算2: 目的別歳出の大分類合計 = 歳出総額（全20市）
    bad = [(CITIES[c], purpose_total(tables[2][c]), series[c][YEAR]['saishutsu'])
           for c in CITIES if purpose_total(tables[2][c]) != series[c][YEAR]['saishutsu']]
    if bad:
        raise SystemExit(f'目的別合計と歳出総額が合わない: {bad}')

    # 検算3: 1人あたり = 総額(千円)*1000/人口 の丸めと一致
    for c in CITIES:
        d = series[c][YEAR]
        for total_key, pc_key in [('saishutsu', 'saishutsu_pc'), ('chihozei', 'chihozei_pc'),
                                  ('chihosai', 'chihosai_pc'), ('kikin_total', 'kikin_pc'),
                                  ('minsei', 'minsei_pc'), ('kyoiku', 'kyoiku_pc'),
                                  ('doboku', 'doboku_pc'), ('kensetsu', 'kensetsu_pc')]:
            if d[pc_key] != round(d[total_key] * 1000 / d['pop']):
                raise SystemExit(f'1人あたり検算不一致: {CITIES[c]} {pc_key}')

    # 検算4: 仙台市の主要値が仙台市公式 令和6年度決算カードと一致
    sd = series[SENDAI][YEAR]
    bad = [(k, sd[k], v) for k, v in SENDAI_CARD.items() if sd[k] != v]
    if bad:
        raise SystemExit(f'仙台市決算カードと不一致: {bad}')

    # 中央値（20市）と仙台の順位（大きい順で何位か）
    keys = list(sd)
    median = {YEAR: {k: round(statistics.median(
        [series[c][YEAR][k] for c in CITIES if series[c][YEAR][k] is not None]), 2)
        for k in keys if k != 'pop' and k not in RAW}}
    rank = {YEAR: {}}
    for k in keys:
        vals = [series[c][YEAR][k] for c in CITIES if series[c][YEAR][k] is not None]
        me = sd[k]
        if me is None:
            continue
        rank[YEAR][k] = {'rank_desc': 1 + sum(1 for v in vals if v > me),
                         'n': len(vals), 'ties': sum(1 for v in vals if v == me)}

    out = {
        'meta': {
            'title': '政令指定都市との比較（仙台市 vs 政令指定都市20市）',
            'year': YEAR,
            'year_label': YEAR_LABEL,
            'basis': '普通会計決算（地方財政状況調査）。全20市同一年度・同一基準。'
                     '令和7年度分は市町村別決算状況調が未公表のため令和6年度で統一。',
            'source': '総務省 市町村別決算状況調（令和6年度）都市分 5表',
            'source_page': 'https://www.soumu.go.jp/iken/jokyo_chousa_shiryo.html',
            'source_files': [BASE + f + '.xlsx' for f in FILES],
            'source_files_label': ['概況', '歳入', '目的別歳出', '性質別歳出', '地方債現在高等'],
            'sendai_check_source':
                'https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/'
                'sendaishi/documents/r6kessanncard_kakutei.pdf',
            'retrieved': RETRIEVED,
            'sendai': SENDAI,
            'near': NEAR,
            'near_label': '人口が仙台に近い市（札幌市・神戸市・福岡市・川崎市）',
            'population_basis': '住民基本台帳登載人口（令和7年1月1日現在）',
            'units': {
                'pop': '人', 'zaiseiryoku': '指数（小数第2位）',
                'keijo': '%', 'jisshitsu_kosai': '%', 'shorai_futan': '%（該当なしはnull）',
                'zaicho_ratio': '財政調整基金残高/標準財政規模 %',
                '*_pc': '円/人', 'shokuin_pk': '職員総数 人/千人',
                'totals': 'ssk・sainyu・saishutsu・chihozei・minsei・kyoiku・doboku・'
                          'kensetsu・kikin_*・chihosai・tannendo・tsumitate・kuriage・'
                          'torikuzushi・jisshitsu_tannendo は千円',
            },
            'notes': [
                '目的別歳出（民生費・教育費・土木費）は決算統計の統一分類。'
                '各市の予算書の款名（仙台市の健康福祉費など）とは一致しない。',
                'kensetsu_pc は性質別歳出の普通建設事業費（目的別の土木費とは別概念）。',
                '財政力指数は決算状況調xlsxの小数第2位。決算カードでは小数第3位まで出る場合がある'
                '（仙台市 0.87 / カード 0.873）。',
            ],
        },
        'years': [YEAR],
        'names': CITIES,
        'sendai': SENDAI,
        'near': NEAR,
        'group': '政令指定都市',
        'group_total': len(CITIES),
        'series': series,
        'median': median,
        'rank': rank,
    }
    (ROOT / 'data' / 'compare.json').write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')

    # Excel で開ける CSV（1行＝1市）
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['団体コード', '団体名', '仙台', '人口近傍', '年度'] + keys)
    for c, name in CITIES.items():
        w.writerow([c, name, 1 if c == SENDAI else '', 1 if c in NEAR else '', YEAR]
                   + ['' if series[c][YEAR][k] is None else series[c][YEAR][k] for k in keys])
    (ROOT / 'data' / 'compare.csv').write_text('\ufeff' + buf.getvalue(), encoding='utf-8')

    print(f'data/compare.json と data/compare.csv を更新した（{YEAR_LABEL}・{len(CITIES)}市）')
    print('仙台市:', json.dumps({k: sd[k] for k in
          ['pop', 'zaiseiryoku', 'keijo', 'jisshitsu_kosai', 'shorai_futan',
           'saishutsu_pc', 'chihozei_pc', 'chihosai_pc', 'kikin_pc',
           'minsei_pc', 'kyoiku_pc', 'doboku_pc']}, ensure_ascii=False))
    print('仙台順位(大きい順):', {k: f"{rank[YEAR][k]['rank_desc']}/{rank[YEAR][k]['n']}"
          for k in ['pop', 'zaiseiryoku', 'keijo', 'jisshitsu_kosai', 'shorai_futan',
                    'saishutsu_pc', 'chihozei_pc', 'chihosai_pc', 'kikin_pc',
                    'minsei_pc', 'kyoiku_pc', 'doboku_pc', 'kensetsu_pc', 'shokuin_pk']})


if __name__ == '__main__':
    main()
