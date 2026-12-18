#!/usr/bin/env python3
"""仙台市 令和8年度一般会計当初予算 コアデータ生成.

公式資料（仙台市「令和8年度予算説明書」）のPDFを tools/src/ に置き、
pdftotext -bbox の座標情報から款・項・目を判別して抽出する。
金額はすべて千円。

出典:
  予算説明書 index
    https://www.city.sendai.jp/yosandaichi/shise/zaise/zaimu/zaise/sendaishi/yosan/r8terekai/r8-1/index/index/yosansetumei.html
  1_目次／各会計歳出予算総括表／歳入歳出予算事項別明細書（総括）
    .../documents/1_r8tousho_mokuji.pdf        -> src/soukatsu.pdf
  2_一般会計歳入
    .../documents/2_r8tousho_sainyuu.pdf       -> src/sainyuu.pdf
  3-1_一般会計歳出1（1〜6款）
    .../documents/3-1_r8tousho_saisyutu1-6.pdf -> src/saisyutu1.pdf
  3-2_一般会計歳出2（7〜13款）
    .../documents/3-2_r8tousho_saisyutu7-13.pdf-> src/saisyutu2.pdf
  人口: 宮城野区統計情報（住民基本台帳人口 令和8年4月1日現在）
    https://www.city.sendai.jp/miyagino-kuse/miyaginoku/shokai/profile/toke.html
    -> src/population.html

使い方: python3 tools/build_data.py   （tools/src/ のPDFから data/ のJSON/CSVを再生成し、index.htmlに埋め込む。続けて python3 tools/check.py）
"""
import csv
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = HERE / "src"
DATA = ROOT / "data"

TOTAL = 730_647_000       # 一般会計総額（千円）
TOTAL_PREV = 675_675_000  # 前年度（令和7年度当初）総額（千円）

# 歳入款 -> Sankeyグループ（小諸版コードのグループ名に合わせる）
REV_GROUP = {
    "市税": "市税",
    "地方譲与税": "譲与税・各種交付金",
    "利子割交付金": "譲与税・各種交付金",
    "配当割交付金": "譲与税・各種交付金",
    "株式等譲渡所得割交付金": "譲与税・各種交付金",
    "分離課税所得割交付金": "譲与税・各種交付金",   # 政令市特例（県税の所得割分）
    "法人事業税交付金": "譲与税・各種交付金",
    "地方消費税交付金": "地方消費税交付金",
    "ゴルフ場利用税交付金": "譲与税・各種交付金",
    "自動車取得税交付金": "譲与税・各種交付金",     # 1千円の存置科目
    "環境性能割交付金": "譲与税・各種交付金",       # 1千円の存置科目
    "軽油引取税交付金": "譲与税・各種交付金",       # 政令市特例
    "国有提供施設等所在市助成交付金": "譲与税・各種交付金",
    "地方特例交付金": "譲与税・各種交付金",
    "地方交付税": "地方交付税",
    "交通安全対策特別交付金": "譲与税・各種交付金",
    "分担金及び負担金": "その他の収入",
    "使用料及び手数料": "その他の収入",
    "国庫支出金": "国庫支出金",
    "県支出金": "県支出金",
    "財産収入": "その他の収入",
    "寄附金": "その他の収入",
    "繰入金": "基金の取り崩しなど",
    "繰越金": "その他の収入",
    "諸収入": "その他の収入",
    "市債": "市債",
}

# 歳出款 -> Sankeyグループ。災害復旧費(10億円)+予備費(3億円)=13億円(0.18%)のみ
# 「その他の款」にまとめ、他は各款そのまま（議会費16億円・諸支出金114億円も単独）。
EXP_GROUP = {k: k for k in [
    "議会費", "総務費", "市民費", "健康福祉費", "環境費", "経済費", "土木費",
    "消防費", "教育費", "公債費", "諸支出金",
]}
EXP_GROUP.update({"災害復旧費": "その他の款", "予備費": "その他の款"})

# 総括表（soukatsu.pdf p.5）財源内訳の合計行（転記。明細ラベル集計と照合する）
FUNDING_TOTAL = {"国庫支出金": 125_416_462, "県支出金": 38_770_910,
                 "市債": 81_312_600, "その他": 103_034_088, "一般財源": 382_112_940}


def bbox_xml(pdf: Path) -> str:
    out = subprocess.run(["pdftotext", "-bbox", str(pdf), "-"],
                         capture_output=True, text=True)
    if not out.stdout:
        raise RuntimeError(f"pdftotext failed for {pdf}: {out.stderr[:500]}")
    return out.stdout


def pages(xml: str):
    """ページごとに [(y, [(xMin, xMax, text), ...]), ...] を返す。"""
    for pm in re.finditer(r"<page[^>]*>(.*?)</page>", xml, re.S):
        rows = defaultdict(list)
        for m in re.finditer(
                r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" '
                r'yMax="([\d.]+)">(.*?)</word>', pm.group(1)):
            rows[round(float(m.group(2)))].append(
                (float(m.group(1)), float(m.group(3)), m.group(5)))
        yield [(y, sorted(rows[y])) for y in sorted(rows)]


def num(t: str) -> int:
    return int(t.replace(",", "").replace("△", "-"))


def parse_meisai(pdf: Path, kind: str):
    """事項別明細書の左ページ（款・項・目）から款・項・目と財源ラベルを抽出。

    番号の x 座標で階層を判別: 款 x≈62 / 項 x≈82 / 目 x≈102。名称 x≈115。
    金額列は xMax で判別（歳入: 本年度<370<前年度<460<比較 /
    歳出: 本年度<265<前年度<335<比較<405<特定財源<475<一般財源）。
    名称が2行に折れる場合は、直下の名称だけの行を前の行に連結する。
    歳出の目ごとに付く財源内訳ラベル（国庫支出金/県支出金/市債/その他）と
    その金額（同じ行または直下の行、特定財源列）を款ごとに集計する。
    """
    kans, kous, mokus = [], [], []
    funding = defaultdict(lambda: defaultdict(int))  # kan -> label -> amount
    cur_kan = cur_kou = None
    last = last_pos = None
    labels = {"国庫支出金", "県支出金", "市債", "その他"}
    for pi, rows in enumerate(pages(bbox_xml(pdf))):
        flat = [t for _, r in rows for _, _, t in r]
        if "款" not in flat or "目" not in flat:
            continue  # 右ページ（節・説明）は対象外
        pending_label = None
        for y, r in rows:
            if any("（款）" in t or "（項）" in t for _, _, t in r):
                continue
            # 財源内訳ラベル（歳出のみ、特定財源列 x 390-475）
            if kind == "exp":
                lab = [t for x, _, t in r if 390 <= x < 475 and t in labels]
                famt = [t for x, xm, t in r
                        if 390 <= x and xm < 475 and re.fullmatch(r"[\d,]+", t)]
                if lab:
                    pending_label = lab[0]
                    if famt:
                        funding[cur_kan["kan"]][pending_label] += num(famt[0])
                        pending_label = None
                elif pending_label and famt:
                    funding[cur_kan["kan"]][pending_label] += num(famt[0])
                    pending_label = None
            nums = [(x, t) for x, _, t in r
                    if re.fullmatch(r"\d{1,2}", t) and x < 110]
            name = "".join(t for x, _, t in r
                           if 110 <= x < 190
                           and not re.fullmatch(r"△?[\d,]+", t))
            cols = {}
            for x, xm, t in r:
                if x >= 185 and re.fullmatch(r"△?[\d,]+", t):
                    if kind == "rev":
                        c = "amount" if xm < 370 else "prev" if xm < 460 else "diff"
                    else:
                        c = ("amount" if xm < 265 else "prev" if xm < 335
                             else "diff" if xm < 405 else "tokutei"
                             if xm < 475 else "ippan")
                    cols[c] = num(t)
            if nums and name and "amount" in cols:
                x, no = nums[0]
                if x < 72:
                    cur_kan = {"no": int(no), "kan": name,
                               "amount": cols["amount"],
                               "prev": cols.get("prev", 0),
                               "tokutei": cols.get("tokutei"),
                               "ippan": cols.get("ippan")}
                    kans.append(cur_kan)
                    last = ("kan", cur_kan)
                elif x < 92:
                    cur_kou = {"kan": cur_kan["kan"], "kou_no": int(no),
                               "kou": name, "amount": cols["amount"],
                               "prev": cols.get("prev", 0)}
                    kous.append(cur_kou)
                    last = ("kou", cur_kou)
                else:
                    m = {"kan": cur_kan["kan"], "kou": cur_kou["kou"],
                         "moku_no": int(no), "moku": name,
                         "amount": cols["amount"], "prev": cols.get("prev", 0)}
                    mokus.append(m)
                    last = ("moku", m)
                last_pos = (pi, y)
            elif (name and not nums and "amount" not in cols and y > 140
                  and last and last_pos and last_pos[0] == pi
                  and y - last_pos[1] <= 16):
                typ, obj = last
                if typ == "kan":
                    old = obj["kan"]
                    obj["kan"] += name
                    for k in kous + mokus:
                        if k["kan"] == old:
                            k["kan"] = obj["kan"]
                    if obj["kan"] in funding and old in funding:
                        pass
                    elif old in funding:
                        funding[obj["kan"]] = funding.pop(old)
                elif typ == "kou":
                    old = obj["kou"]
                    obj["kou"] += name
                    for m in mokus:
                        if m["kou"] == old and m["kan"] == obj["kan"]:
                            m["kou"] = obj["kou"]
                else:
                    obj["moku"] += name
                last_pos = (pi, y)
    return kans, kous, mokus, funding


def write_json_csv(name, rows, fields):
    (DATA / f"{name}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    with open(DATA / f"{name}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k) for k in fields} for r in rows)


def main():
    checks = []

    def check(label, ok, detail=""):
        checks.append((label, ok, detail))
        print(f"{'OK ' if ok else 'NG '} {label} {detail}")

    rev_kans, rev_kous, rev_mokus, _ = parse_meisai(SRC / "sainyuu.pdf", "rev")
    e1 = parse_meisai(SRC / "saisyutu1.pdf", "exp")
    e2 = parse_meisai(SRC / "saisyutu2.pdf", "exp")
    exp_kans = e1[0] + e2[0]
    exp_kous = e1[1] + e2[1]
    funding = defaultdict(lambda: defaultdict(int))
    for src in (e1[3], e2[3]):
        for kan, d in src.items():
            for lab, v in d.items():
                funding[kan][lab] += v

    # --- rev_kan ---
    rev_kan = [{"no": k["no"], "kan": k["kan"], "amount": k["amount"],
                "prev": k["prev"], "group": REV_GROUP[k["kan"]]}
               for k in rev_kans]
    check("歳入 26款", len(rev_kan) == 26, f"{len(rev_kan)}款")
    check("歳入合計=総額", sum(r["amount"] for r in rev_kan) == TOTAL,
          f"{sum(r['amount'] for r in rev_kan):,}千円")
    check("歳入前年度合計", sum(r["prev"] for r in rev_kan) == TOTAL_PREV,
          f"{sum(r['prev'] for r in rev_kan):,}千円")

    # --- exp_kan（財源内訳は明細ラベル集計。一般財源は款行の一般財源列）---
    exp_kan = []
    for k in exp_kans:
        f = funding[k["kan"]]
        kenkoku = f["国庫支出金"] + f["県支出金"]
        row = {"no": k["no"], "kan": k["kan"], "amount": k["amount"],
               "prev": k["prev"], "kenkoku": kenkoku,
               "kokko": f["国庫支出金"], "ken": f["県支出金"],
               "chihousai": f["市債"], "sonota": f["その他"],
               "ippan": k["ippan"] or 0, "group": EXP_GROUP[k["kan"]]}
        exp_kan.append(row)
        check(f"歳出 {k['kan']} 財源4区分合計=款額",
              kenkoku + row["chihousai"] + row["sonota"] + row["ippan"]
              == k["amount"],
              f"国庫{f['国庫支出金']:,}+県{f['県支出金']:,}")
        if k["tokutei"] is not None:
            check(f"歳出 {k['kan']} 特定財源列と一致",
                  kenkoku + row["chihousai"] + row["sonota"] == k["tokutei"])
    check("歳出 13款", len(exp_kan) == 13, f"{len(exp_kan)}款")
    check("歳出合計=総額", sum(r["amount"] for r in exp_kan) == TOTAL,
          f"{sum(r['amount'] for r in exp_kan):,}千円")
    check("歳出前年度合計", sum(r["prev"] for r in exp_kan) == TOTAL_PREV,
          f"{sum(r['prev'] for r in exp_kan):,}千円")
    for lab, key in [("国庫支出金", None), ("県支出金", None),
                     ("市債", "chihousai"), ("その他", "sonota"),
                     ("一般財源", "ippan")]:
        if key:
            s = sum(r[key] for r in exp_kan)
        else:
            s = sum(funding[k["kan"]][lab] for k in exp_kans)
        check(f"財源内訳 {lab} 合計=総括表p.5", s == FUNDING_TOTAL[lab],
              f"{s:,}千円")
    check("kenkoku合計", sum(r["kenkoku"] for r in exp_kan)
          == FUNDING_TOTAL["国庫支出金"] + FUNDING_TOTAL["県支出金"],
          f"{sum(r['kenkoku'] for r in exp_kan):,}千円")

    # --- 項別 ---
    rev_kou = [{"kan": k["kan"], "kou": k["kou"], "amount": k["amount"]}
               for k in rev_kous]
    exp_kou = [{"kan": k["kan"], "kou": k["kou"], "amount": k["amount"]}
               for k in exp_kous]
    for label, kans, kous in [("歳入", rev_kan, rev_kou),
                              ("歳出", exp_kan, exp_kou)]:
        s = defaultdict(int)
        for k in kous:
            s[k["kan"]] += k["amount"]
        bad = [k["kan"] for k in kans if s[k["kan"]] != k["amount"]]
        check(f"{label} 項合計=款額（全款）", not bad,
              f"{len(kous)}項" + (f" 不一致:{bad}" if bad else ""))

    # --- 繰入金内訳（基金ごと＋特別会計繰入金の目ごと）---
    kuri = [m for m in rev_mokus if m["kan"] == "繰入金"]
    kikin = []
    for m in kuri:
        if m["kou"] == "基金繰入金":
            fund = m["moku"][:-len("繰入金")]  # 財政調整基金繰入金 -> 財政調整基金
        else:
            fund = m["moku"]  # ○○特別会計繰入金（そのまま）
        kikin.append({"fund": fund, "amount": m["amount"], "prev": m["prev"],
                      "_kou": m["kou"]})
    # 基金を先（目順、財政調整基金が先頭）、特別会計を後ろに
    kikin.sort(key=lambda r: 0 if r["_kou"] == "基金繰入金" else 1)
    for r in kikin:
        del r["_kou"]
    kuri_kan = next(r for r in rev_kan if r["kan"] == "繰入金")
    check("繰入金内訳合計=繰入金款",
          sum(r["amount"] for r in kikin) == kuri_kan["amount"],
          f"{len(kikin)}件 {sum(r['amount'] for r in kikin):,}千円")
    check("繰入金内訳 前年度合計=繰入金款前年度",
          sum(r["prev"] for r in kikin) == kuri_kan["prev"],
          f"{sum(r['prev'] for r in kikin):,}千円")
    check("財政調整基金あり",
          any(r["fund"] == "財政調整基金" for r in kikin))

    # --- 人口（住民基本台帳、令和8年4月1日現在）---
    html = (SRC / "population.html").read_text(encoding="utf-8", errors="ignore")
    text = re.sub(r"<[^>]+>", " ", html)
    m = re.search(r"住民基本台帳人口\s*令和8年4月1日現在.*?仙台市\s*合計\s*"
                  r"[\d,]+世帯\s*([\d,]+)人", text, re.S)
    pop = int(m.group(1).replace(",", "")) if m else None
    check("人口抽出（住民基本台帳 2026-04-01）", pop == 1_059_546, f"{pop:,}人")
    population = [{"date": "2026-04-01", "population": pop,
                   "basis": "住民基本台帳（仙台市宮城野区統計情報、令和8年4月1日現在）"}]

    write_json_csv("rev_kan", rev_kan, ["no", "kan", "amount", "prev", "group"])
    write_json_csv("exp_kan", exp_kan,
                   ["no", "kan", "amount", "prev", "kenkoku", "kokko", "ken",
                    "chihousai", "sonota", "ippan", "group"])
    write_json_csv("rev_kou", rev_kou, ["kan", "kou", "amount"])
    write_json_csv("exp_kou", exp_kou, ["kan", "kou", "amount"])
    write_json_csv("rev_kikin", kikin, ["fund", "amount", "prev"])
    write_json_csv("population", population, ["date", "population", "basis"])

    # index.html へ埋め込み
    import re as _re
    # 完全版データ（projects/hojo/compare/funds/fiscal）があれば一緒に埋め込む
    names = ["rev_kan", "exp_kan", "rev_kou", "exp_kou", "rev_kikin", "population",
             "projects", "hojo", "compare", "funds", "fiscal"]
    data = {n: json.loads((DATA / f"{n}.json").read_text(encoding="utf-8"))
            for n in names if (DATA / f"{n}.json").exists()}
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    block = "<script>dash._load(" + json.dumps(data, ensure_ascii=False) + ");</script>"
    html = _re.sub(r"<script>dash\._load\(\{.*\}\);</script>", lambda m: block, html, flags=_re.S)
    (ROOT / "index.html").write_text(html, encoding="utf-8")
    ng = [c for c in checks if not c[1]]
    print(f"\n{len(checks) - len(ng)}/{len(checks)} checks OK")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
