#!/usr/bin/env python3
"""まるっと予算ナビ@仙台「基金と財政」データ生成（ローカルのみ・統合は別途）。

公式資料（仙台市）のみ。金額の単位は各フィールド名に明記する
（_oku=億円、_thousand_yen=千円、per_capita_yen=市民1人あたり円）。
人口は data/population.json の 1,059,546 人（住民基本台帳）で全て割り直す。

出典と取得先（tools/src/ に置く。src/ は gitignore）:
  mikata.pdf  みんなの財政のミカタ 令和8年度予算版（令和8年6月、仙台市）
    https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/kohyosho/documents/r0806minnnanozaiseinomikata.pdf
    p.5 市債残高（普通会計）の推移グラフ、p.6 令和8年度末基金残高見込み、
    p.12 公債管理特別会計の支出内訳、p.19-20 令和7年度末現在（令和8年3月31日現在）の
    会計別市債現在高・基金（財産）額
  gaiyo.pdf   令和8年度仙台市当初予算（案）の概要（令和8年1月27日）p.24 財源確保
    https://www.city.sendai.jp/sesakukoho/gaiyo/shichoshitsu/kaiken/2026/01/documents/r8_1teireishiryo3-1.pdf
  kikin.html  仙台市の基金（令和7年度決算の状況：19基金の積立額・取崩額・年度末残高、億円）
    https://www.city.sendai.jp/shikin/shise/zaise/zaimu/zaise/sendaishi/kikin.html
  r{3..7}*.pdf 決算カード（令和3〜7年度決算状況、普通会計）
    https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/card.html
  r7hutuukessan.pdf 令和7年度普通会計決算の状況（令和8年10月、仙台市）
    https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/kessan/documents/r7hutuukaikeikessan_kakutei.pdf
    p.3-4 表1決算概要の推移、p.7 図5、p.8 図7（基金現在高の内訳：億円）
  sainyuu.pdf / saisyutu1.pdf / saisyutu2.pdf 令和8年度予算説明書（既存 src/）
    繰入金は data/rev_kikin.json と照合、積立金（節24）は歳出明細から抽出

重要な範囲（スコープ）の注意 — 3つの「基金残高」は範囲が違い、そのまま比べられない:
  (A) 令和8年度末見込み 一般会計1,830億円＋特別会計128億円（ミカタ p.6。
      令和7年度最終予算・令和8年度当初予算における残高。市債管理基金1,172億円を含む）
  (B) 令和7年度末決算 19基金の合計 約2,452億円（仙台市の基金ページ。各基金億円単位の
      丸め値の合計。市債管理基金1,233億円・土地開発基金187億円・特別会計2基金を含む）
  (C) 普通会計 基金現在高（積立金現在高）令和7年度末 1,037億円（決算カード／普通会計決算。
      土地開発基金を含まず、市債管理基金の全額は含まない。内訳は財政調整193・減債77・
      その他特定目的767億円で、小諸版 compare.json の kikin_zaicho/gensai/tokutei に対応）
  同様に市債も、普通会計決算 7,553億円（令和7年度末）と、ミカタ資料編の令和8年3月31日現在
  一般会計 8,467億円・全会計 12,458億円は範囲・時点（出納整理期間の扱い）が異なる。

使い方: python3 tools/build_funds.py   （data/funds.json, data/funds.csv, data/fiscal.json を再生成）
"""
import csv
import html
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = HERE / "src"
DATA = ROOT / "data"

POP = json.loads((DATA / "population.json").read_text())[0]["population"]
assert POP == 1_059_546, POP


def pc_oku(oku):
    """億円 -> 市民1人あたり円（四捨五入）。"""
    return round(oku * 100_000_000 / POP)


def pc_thousand(thousand_yen):
    return round(thousand_yen * 1000 / POP)


def pdf_text(name):
    txt = SRC / (Path(name).stem + ".txt")
    if not txt.exists():
        subprocess.run(["pdftotext", "-layout", str(SRC / name), str(txt)],
                       check=True, capture_output=True)
    return txt.read_text(errors="ignore")


# ---------------------------------------------------------------- 転記値（出典ページ付き）
# ミカタ p.6「令和8年度末での基金残高見込み（令和7年度最終予算、令和8年度当初予算における残高）」
R8_FORECAST = {
    "basis": "令和8年度末見込み（令和7年度最終予算・令和8年度当初予算における残高）",
    "source": "みんなの財政のミカタ 令和8年度予算版 p.6",
    "general_account_oku": 1830,
    "special_account_oku": 128,
    "named_funds_oku": {  # 一般会計の内訳として名前が挙がっている6基金（「など」付き）
        "財政調整基金": 14,
        "市債管理基金": 1172,
        "高速鉄道建設基金": 401,
        "魅力活力創出基金": 89,
        "市庁舎整備基金": 48,
        "公共施設保全整備基金": 41,
    },
    "special_account_note": "国民健康保険や介護保険の財源調整を行う基金など。企業会計には基金がない（同 p.6）",
    "fund_purposes": {  # 同 p.6「それぞれの基金ってどんなもの？」
        "市債管理基金": "市債の返済に必要な資金を計画的に積み立てている基金",
        "高速鉄道建設基金": "地下鉄建設などのために発行した市債の返済などに備えて積み立てている基金",
        "魅力活力創出基金": "仙台市の魅力や活力を創出する大規模事業などを円滑に進めるために積み立てている基金",
        "市庁舎整備基金": "本庁舎建替など市庁舎の整備を図るために積み立てている基金",
        "公共施設保全整備基金": "公共施設の長寿命化の推進や計画的な更新を図るために積み立てている基金",
    },
}

# ミカタ p.5 グラフ「市債残高（普通会計）」棒ラベル（億円）。決算額はR6まで、
# R7・R8は予算ベース見込み、R11・R15・R18は機械的な試算に基づく見込み（同グラフ注記）。
MIKATA_DEBT_CHART = [  # (年度, 合計, 通常債, 特別債=臨時財政対策債等, 区分)
    ("平成13年度", 6774, 6218, 556, "決算"),
    ("平成16年度", 7132, 5967, 1165, "決算"),
    ("平成19年度", 7024, 5569, 1455, "決算"),
    ("平成22年度", 7172, 5396, 1776, "決算"),
    ("平成25年度", 7619, 5317, 2302, "決算"),
    ("平成28年度", 7731, 5196, 2535, "決算"),
    ("令和元年度", 7652, 4857, 2795, "決算"),
    ("令和4年度", 7626, 4771, 2855, "決算"),
    ("令和6年度", 7574, 4973, 2601, "決算"),
    ("令和7年度", 7771, 5377, 2394, "見込み（予算ベース）"),
    ("令和8年度", 8021, 5833, 2188, "見込み（予算ベース）"),
    ("令和11年度", 8566, 6982, 1584, "見込み（機械的な試算）"),
    ("令和15年度", 8601, 7701, 900, "見込み（機械的な試算）"),
    ("令和18年度", 8291, 7720, 571, "見込み（機械的な試算）"),
]

# ミカタ資料編 p.19-20「令和7年度末現在（令和8年3月31日現在）」（千円）
MIKATA_R7_END = {
    "basis": "令和7年度末現在（令和8年3月31日現在）",
    "source": "みんなの財政のミカタ 令和8年度予算版 資料編 p.19-20",
    "debt_by_account_thousand_yen": {
        "一般会計": 846_735_814,
        "特別会計": 26_370_958,
        "企業会計": 372_736_554,
        "合計": 1_245_843_326,
    },
    "general_account_debt_purpose_thousand_yen": {  # p.19 右表（主なもの＋合計）
        "総務債": 16_532_006, "市民債": 51_745_458, "健康福祉債": 34_494_595,
        "環境債": 18_519_562, "経済債": 5_727_442, "土木債": 239_013_598,
        "消防債": 12_727_210, "教育債": 96_001_264, "高速鉄道事業債": 78_725_918,
        "水道事業債": 5_702_973, "災害復旧債": 7_805_823, "減税補てん債": 13_720_100,
        "臨時税収補てん債": 263_000, "臨時財政対策債": 259_635_461,
        "減収補てん債": 6_121_404,
    },
    "fund_property_thousand_yen": 267_011_267,  # p.20 一般会計と特別会計の財産「基金」
    "fund_property_note": "財産としての基金額（19基金）。残高見込み・決算の基金現在高とは範囲が異なるため headline には使わない",
}

# 令和7年度普通会計決算の状況 p.8 図7（億円、グラフ読み取り）＋ p.4 表1（百万円）
# 財政調整/減債/その他特定目的の内訳。合計は決算カードの積立金現在高（千円）と照合する。
ORDINARY_FUND_BREAKDOWN_OKU = {  # 年度: (財政調整, 減債, その他特定目的)
    "令和3年度": (302, 92, 954),
    "令和4年度": (273, 91, 951),
    "令和5年度": (256, 99, 913),
    "令和6年度": (241, 106, 829),
    "令和7年度": (193, 77, 767),
}
# 同 p.4 表1 通常債現在高（百万円）
ORDINARY_DEBT_TSUJO_MILLION_YEN = {
    "令和3年度": 476_533, "令和4年度": 477_097, "令和5年度": 484_043,
    "令和6年度": 497_306, "令和7年度": 515_937,
}

# 当初予算概要 p.24「財源不足額への対応／財源対策の内訳」（億円）
GAIYO_FINANCING_OKU = {
    "財政調整基金取崩（保有株式売却益を除く）": 149,
    "その他基金取崩": 86,
    "行政改革推進債発行": 20,
    "保有株式売却益": 20,
    "市債管理基金借入金（特例的な対策）": 130,
    "合計": 405,
}

CARD_FILES = {  # 年度: (ファイル, 決算カードURL末尾)
    "令和3年度": "r3kessancard.pdf",
    "令和4年度": "r4kessancard_kakuteiban.pdf",
    "令和5年度": "r5kessancard.pdf",
    "令和6年度": "r6kessanncard_kakutei.pdf",
    "令和7年度": "r7kessancard_kakutei.pdf",
}


def parse_kikin_html():
    """仙台市の基金ページ: 19基金の積立額・取崩額・年度末残高（億円、令和7年度決算）。"""
    t = (SRC / "kikin.html").read_text(errors="ignore")
    rows = []
    for tr in re.findall(r"<tr.*?</tr>", t, flags=re.S):
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)]
        if len(cells) == 6 and cells[0].endswith("基金"):
            def num(s):
                return int(s.replace(",", "")) if re.fullmatch(r"[\d,]+", s or "") else None
            rows.append({
                "fund": cells[0], "purpose": cells[1],
                "tsumitate_oku": num(cells[2]), "torikuzushi_oku": num(cells[3]),
                "balance_oku": num(cells[4]), "torikuzushi_use": cells[5] or None,
            })
    assert len(rows) == 19, len(rows)
    return rows


def parse_card(year, fname):
    """決算カード（普通会計）から指標等を抽出。空白を除いてから正規表現で拾う。"""
    t = re.sub(r"\s+", "", pdf_text(fname)).replace("％", "%")

    def g(pat, cast=float):
        m = re.search(pat, t)
        return cast(m.group(1).replace(",", "")) if m else None

    d = {
        "year": year,
        "zaiseiryoku_shisu": g(r"財政力指数(0\.\d{3})"),
        "keijo_shushi_hiritsu_pct": g(r"経常収支比率([\d.]+)%"),
        "jisshitsu_kosaihi_hiritsu_pct": g(r"実質公債費比率([\d.]+)%"),
        "shorai_futan_hiritsu_pct": g(r"将来負担比率([\d.]+)%"),
        # 「-％」表示 = 赤字でないため数値なし（黒字）。null + note で表す
        "jisshitsu_akaji_hiritsu_pct": g(r"(?<!連結)実質赤字比率([\d.]+)%"),
        "renketsu_jisshitsu_akaji_hiritsu_pct": g(r"連結実質赤字比率([\d.]+)%"),
        "jisshitsu_shushi_hiritsu_pct": g(r"実質収支比率([\d.]+)%"),
        "kosaihi_futan_hiritsu_pct": g(r"公債費負担比率([\d.]+)%"),
        "hyojun_zaisei_kibo_thousand_yen": g(r"標準財政規模([\d,]+)千円", int),
        "tsumitatekin_genzaiko_thousand_yen": g(r"積立金現在高([\d,]+)千円", int),
        "chiho_sai_genzaiko_thousand_yen": g(r"地方債現在高([\d,]+)千円", int),
        "saimu_futan_koui_thousand_yen": g(r"債務負担行為額([\d,]+)千円", int),
    }
    assert all(v is not None for k, v in d.items()
               if k not in ("year", "jisshitsu_akaji_hiritsu_pct",
                            "renketsu_jisshitsu_akaji_hiritsu_pct")), (year, d)
    return d


def parse_tsumitatekin_r8():
    """令和8年度一般会計歳出明細の節24「積立金」を基金別に抽出（千円）。"""
    out = {}
    for fn in ("saisyutu1.pdf", "saisyutu2.pdf"):
        for line in pdf_text(fn).splitlines():
            m = re.search(r"24\s+積\s*立\s*金\s+([\d,]+)\s+(\S+?)(?:運用収入積立金|造成のための積立金)", line)
            if m:
                fund = m.group(2)
                assert fund not in out, fund
                out[fund] = int(m.group(1).replace(",", ""))
    assert len(out) == 17, out
    return out


def main():
    cards = [parse_card(y, f) for y, f in CARD_FILES.items()]
    kikin19 = parse_kikin_html()
    rev_kikin = json.loads((DATA / "rev_kikin.json").read_text())
    tsumitate = parse_tsumitatekin_r8()

    # ---- 検算
    named = R8_FORECAST["named_funds_oku"]
    other_general = R8_FORECAST["general_account_oku"] - sum(named.values())
    assert other_general == 65, other_general  # 1830 - 1765（「など」の残り、計算値）
    for y, tot, tsujo, tokubetsu, _ in MIKATA_DEBT_CHART:
        assert tsujo + tokubetsu == tot, y
    d = MIKATA_R7_END["debt_by_account_thousand_yen"]
    assert d["一般会計"] + d["特別会計"] + d["企業会計"] == d["合計"]
    assert sum(MIKATA_R7_END["general_account_debt_purpose_thousand_yen"].values()) == d["一般会計"]
    kurinyu_total = sum(x["amount"] for x in rev_kikin)
    kurinyu_fund = sum(x["amount"] for x in rev_kikin if not x["fund"].endswith("特別会計繰入金"))
    assert kurinyu_total == 70_738_166  # rev_kan.json 繰入金と一致
    for c in cards:  # 普通会計基金内訳（億円）の合計 ≒ 積立金現在高
        s = sum(ORDINARY_FUND_BREAKDOWN_OKU[c["year"]])
        assert abs(s * 100_000 - c["tsumitatekin_genzaiko_thousand_yen"]) < 100_000, c["year"]
    bal19 = sum(x["balance_oku"] or 0 for x in kikin19)
    special19 = sum(x["balance_oku"] or 0 for x in kikin19
                    if x["fund"] in ("国民健康保険事業財政調整基金", "介護保険事業財政調整基金"))

    funds = {
        "meta": {
            "title": "基金と財政（まるっと予算ナビ@仙台）",
            "population": POP,
            "population_basis": "住民基本台帳 1,059,546人（data/population.json）。1人あたりは全てこの人口で計算",
            "units": "_oku=億円（公式資料の丸め値）, _thousand_yen=千円, per_capita_yen=市民1人あたり円",
            "scope_warning": "基金残高は (A)令和8年度末見込み (B)令和7年度末決算19基金 (C)普通会計基金現在高 の3範囲があり、"
                             "市債管理基金・土地開発基金・特別会計基金の含み方が違う。範囲を明記せずに比べないこと",
            "sources": [
                {"name": "みんなの財政のミカタ 令和8年度予算版（令和8年6月）",
                 "url": "https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/kohyosho/documents/r0806minnnanozaiseinomikata.pdf"},
                {"name": "令和8年度仙台市当初予算（案）の概要（令和8年1月27日）",
                 "url": "https://www.city.sendai.jp/sesakukoho/gaiyo/shichoshitsu/kaiken/2026/01/documents/r8_1teireishiryo3-1.pdf"},
                {"name": "仙台市の基金（令和7年度決算の状況）",
                 "url": "https://www.city.sendai.jp/shikin/shise/zaise/zaimu/zaise/sendaishi/kikin.html"},
                {"name": "決算カード（令和3〜7年度決算状況）",
                 "url": "https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/card.html"},
                {"name": "令和7年度普通会計決算の状況（令和8年10月）",
                 "url": "https://www.city.sendai.jp/zaiseikikaku-somu/shise/zaise/zaimu/zaise/sendaishi/kessan/documents/r7hutuukaikeikessan_kakutei.pdf"},
                {"name": "令和8年度予算説明書（歳入・歳出明細）",
                 "url": "https://www.city.sendai.jp/yosandaichi/shise/zaise/zaimu/zaise/sendaishi/yosan/r8terekai/r8-1/index/index/yosansetumei.html"},
            ],
        },
        # (A) headline: 令和8年度末見込み
        "forecast_r8_end": {
            **R8_FORECAST,
            "total_oku": R8_FORECAST["general_account_oku"] + R8_FORECAST["special_account_oku"],
            "named_funds": [{"fund": k, "balance_oku": v, "per_capita_yen": pc_oku(v)}
                            for k, v in named.items()],
            "other_general_funds_oku_derived": other_general,
            "other_general_note": "一般会計1,830億円から名前の挙がった6基金の合計1,765億円を引いた計算値（資料は「など」）",
            "per_capita_yen": {
                "general_account": pc_oku(R8_FORECAST["general_account_oku"]),
                "special_account": pc_oku(R8_FORECAST["special_account_oku"]),
                "total": pc_oku(R8_FORECAST["general_account_oku"] + R8_FORECAST["special_account_oku"]),
            },
        },
        # (B) 令和7年度末決算・19基金
        "settlement_r7_end_by_fund": {
            "basis": "令和7年度末残高（令和7年度決算の状況）。積立額・取崩額も令和7年度決算。億円単位の丸め値",
            "source": "仙台市の基金ページ（19基金）",
            "funds": [{**x, "per_capita_yen_approx": pc_oku(x["balance_oku"]) if x["balance_oku"] else None}
                      for x in kikin19],
            "total_oku_sum_of_rounded": bal19,
            "special_account_funds_oku": special19,
            "note": "宿泊税基金の年度末残高は空欄（積立1・取崩1億円）。合計は丸め値の単純合計で公式の合計値ではない",
        },
        # (C) 普通会計・基金現在高の推移（小諸版 kikin_* に対応）
        "ordinary_account_fund_series": {
            "basis": "普通会計・年度末基金現在高（積立金現在高）。土地開発基金を含まず、市債管理基金の全額は含まない",
            "source": "決算カード（合計・千円）／令和7年度普通会計決算の状況 p.8 図7（内訳・億円）",
            "series": [{
                "year": c["year"],
                "kikin_total_thousand_yen": c["tsumitatekin_genzaiko_thousand_yen"],
                "kikin_zaicho_oku": ORDINARY_FUND_BREAKDOWN_OKU[c["year"]][0],
                "kikin_gensai_oku": ORDINARY_FUND_BREAKDOWN_OKU[c["year"]][1],
                "kikin_tokutei_oku": ORDINARY_FUND_BREAKDOWN_OKU[c["year"]][2],
                "per_capita_yen": pc_thousand(c["tsumitatekin_genzaiko_thousand_yen"]),
            } for c in cards],
            "note": "減債基金（令和7年度末77億円）は市債管理基金残高（同1,233億円）とは別集計で同額ではない",
        },
        # 令和8年度当初予算の基金の出入り（一般会計）
        "flows_r8_initial_budget": {
            "basis": "令和8年度一般会計当初予算（千円）",
            "kurinyuukin": {
                "source": "令和8年度予算説明書・歳入明細（data/rev_kikin.json と同一）",
                "total_thousand_yen": kurinyu_total,
                "from_funds_thousand_yen": kurinyu_fund,
                "from_special_accounts_thousand_yen": kurinyu_total - kurinyu_fund,
                "by_item": rev_kikin,
            },
            "tsumitatekin": {
                "source": "令和8年度予算説明書・歳出明細 節24「積立金」",
                "total_thousand_yen": sum(tsumitate.values()),
                "by_fund_thousand_yen": tsumitate,
                "note": "魅力活力創出基金への積立100億円は土地開発基金繰入金100億円を充当（歳入明細の説明）。"
                        "このほか公債管理特別会計で将来の元金支払のための積立金272億円（ミカタ p.12、億円）",
                "kosai_kanri_special_account_tsumitate_oku": 272,
            },
            "shisai_kanri_kikin_borrowing_thousand_yen": 13_000_000,
            "shisai_kanri_kikin_borrowing_note": "市債管理基金借入金130億円（諸収入。当初予算概要 p.24「特例的な対策」）。"
                                                 "繰入金の市債管理基金149億円とは別",
            "financing_measures_oku": GAIYO_FINANCING_OKU,
            "financing_measures_source": "令和8年度当初予算（案）の概要 p.24（財源不足額405億円への対応）",
        },
        # 市債
        "debt": {
            "forecast_r8_end_ordinary": {
                "basis": "令和8年度末見込み・普通会計（予算ベース）",
                "source": "みんなの財政のミカタ p.5",
                "total_oku": 8021, "tsujo_oku": 5833, "tokubetsu_oku": 2188,
                "per_capita_yen": pc_oku(8021),
                "prev_year_forecast_oku": 7771,
                "note": "通常債=臨時財政対策債等を除く市債。特別債=臨時財政対策債等",
            },
            "ordinary_account_series": {
                "basis": "普通会計・年度末市債現在高（決算）",
                "source": "決算カード（合計・千円）／令和7年度普通会計決算の状況 p.4 表1（通常債・百万円）",
                "series": [{
                    "year": c["year"],
                    "total_thousand_yen": c["chiho_sai_genzaiko_thousand_yen"],
                    "tsujo_million_yen": ORDINARY_DEBT_TSUJO_MILLION_YEN[c["year"]],
                    "per_capita_yen": pc_thousand(c["chiho_sai_genzaiko_thousand_yen"]),
                } for c in cards],
            },
            "mikata_chart_series_oku": {
                "basis": "普通会計・年度末市債残高（億円）。令和7・8年度は予算ベース見込み、令和11年度以降は機械的な試算",
                "source": "みんなの財政のミカタ p.5 グラフ",
                "series": [{"year": y, "total_oku": t, "tsujo_oku": a, "tokubetsu_oku": b, "kind": k}
                           for y, t, a, b, k in MIKATA_DEBT_CHART],
            },
            "by_account_r7_end": {
                **MIKATA_R7_END,
                "per_capita_yen_general_account": pc_thousand(d["一般会計"]),
                "per_capita_yen_total": pc_thousand(d["合計"]),
                "note": "普通会計決算の市債現在高7,553億円（令和7年度末）とは範囲・時点が異なる",
            },
        },
    }

    fiscal = {
        "meta": {
            "title": "財政指標（まるっと予算ナビ@仙台）",
            "basis": "普通会計決算。令和8年度（予算）の指標は公式資料にないため令和7年度決算が最新",
            "source": "決算カード（令和3〜7年度決算状況）／令和7年度普通会計決算の状況",
            "akaji_note": "実質赤字比率・連結実質赤字比率は全年度「-％」表示（赤字でないため数値なし）→ null",
            "population": POP,
        },
        "indicators_series": cards,
        "latest_r7": {
            **cards[-1],
            "primary_balance_oku": 4,
            "primary_balance_note": "基礎的財政収支は令和7年度決算で4億円の黒字（令和7年度普通会計決算の状況 p.3）",
        },
    }

    (DATA / "funds.json").write_text(json.dumps(funds, ensure_ascii=False, indent=1) + "\n")
    (DATA / "fiscal.json").write_text(json.dumps(fiscal, ensure_ascii=False, indent=1) + "\n")

    rows = []
    def row(cat, item, basis, oku, thousand, pc, source):
        rows.append([cat, item, basis, oku if oku is not None else "",
                     thousand if thousand is not None else "",
                     pc if pc is not None else "", source])
    f = funds["forecast_r8_end"]
    row("基金残高見込み", "一般会計 合計", f["basis"], f["general_account_oku"], None,
        f["per_capita_yen"]["general_account"], f["source"])
    for x in f["named_funds"]:
        row("基金残高見込み", x["fund"], f["basis"], x["balance_oku"], None, x["per_capita_yen"], f["source"])
    row("基金残高見込み", "その他一般会計基金（計算値）", f["basis"], other_general, None,
        pc_oku(other_general), f["source"])
    row("基金残高見込み", "特別会計 合計", f["basis"], f["special_account_oku"], None,
        f["per_capita_yen"]["special_account"], f["source"])
    row("基金残高見込み", "合計", f["basis"], f["total_oku"], None, f["per_capita_yen"]["total"], f["source"])
    for x in kikin19:
        row("基金残高（決算）", x["fund"], "令和7年度末（令和7年度決算）", x["balance_oku"], None,
            pc_oku(x["balance_oku"]) if x["balance_oku"] else None, "仙台市の基金ページ")
    for s in funds["ordinary_account_fund_series"]["series"]:
        row("基金現在高（普通会計）", "合計", s["year"] + "末・決算",
            round(s["kikin_total_thousand_yen"] / 100_000), s["kikin_total_thousand_yen"],
            s["per_capita_yen"], "決算カード")
    for s in funds["debt"]["ordinary_account_series"]["series"]:
        row("市債現在高（普通会計）", "合計", s["year"] + "末・決算",
            round(s["total_thousand_yen"] / 100_000), s["total_thousand_yen"],
            s["per_capita_yen"], "決算カード")
    row("市債残高見込み（普通会計）", "合計", "令和8年度末見込み（予算ベース）", 8021, None,
        pc_oku(8021), "みんなの財政のミカタ p.5")
    with open(DATA / "funds.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["category", "item", "basis", "amount_oku", "amount_thousand_yen",
                    "per_capita_yen", "source"])
        w.writerows(rows)

    print(f"OK funds.json/funds.csv/fiscal.json  POP={POP}")
    print(f"R8末見込み 一般{f['general_account_oku']}億 特別{f['special_account_oku']}億 "
          f"財調{named['財政調整基金']}億 市債管理{named['市債管理基金']}億 その他一般{other_general}億(計算)")
    print(f"R7末決算19基金合計(丸め合計){bal19}億 / 普通会計基金現在高 "
          f"{cards[-1]['tsumitatekin_genzaiko_thousand_yen']}千円 / 市債(普通会計) "
          f"{cards[-1]['chiho_sai_genzaiko_thousand_yen']}千円")
    print(f"R8当初 繰入金{kurinyu_total}千円(基金{kurinyu_fund}) 積立金{sum(tsumitate.values())}千円")
    print("R7指標 財政力", cards[-1]["zaiseiryoku_shisu"], "経常", cards[-1]["keijo_shushi_hiritsu_pct"],
          "実質公債費", cards[-1]["jisshitsu_kosaihi_hiritsu_pct"],
          "将来負担", cards[-1]["shorai_futan_hiritsu_pct"])


if __name__ == "__main__":
    main()
