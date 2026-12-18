#!/usr/bin/env python3
"""仙台市 令和8年度一般会計当初予算 事業一覧・補助金等一覧の抽出.

公式資料（仙台市「令和8年度予算説明書」歳出明細書）のPDF
tools/src/saisyutu1.pdf（1〜6款）/ saisyutu2.pdf（7〜13款）から、
pdftotext -bbox の座標情報で抽出する。金額はすべて千円。
出典URLは tools/build_data.py の docstring 参照。

抽出定義
--------
事業一覧 data/projects.json|csv
  明細書右ページ「説明」欄の最上位項目（インデント x≈205）。
  「○○に要する経費」だけでなく人件費・○○事務費・○○事業費・
  その他○○費など説明欄の最上位項目すべてを含む（小諸版 projects.json
  が公債費・予備費まで含め一般会計総額を100%カバーする前例に合わせた）。
  インデントされた内訳項目（x≈215/225）は親項目に含まれるため除外。
  - 目に説明項目が1件だけで金額が省略されている場合は、目額をその
    項目の金額とする（inferred=true）。
  - 説明欄が空の目（特別会計繰出金・公債費・予備費など）は、目名を
    項目名として目額で1件計上する（inferred=true）。
  - 都市計画街路事業費（印刷p.203）は補助事業／単独事業の2列金額
    レイアウトのため、行内の金額を合算し「計」行は除外する。
  検証: 目ごとに最上位項目の合計＝目額、款ごとに合計＝exp_kan.json の
  款額、全体合計＝一般会計総額 730,647,000千円。

補助金等一覧 data/hojo.json|csv
  説明欄に個別金額が明示された項目（内訳項目を含む）のうち、名称に
  補助金・負担金・交付金・分担金・奨励金を含み、それで終わるか
  「等」で終わるもの。kind は名称から補助金／負担金／交付金／その他
  （分担金・奨励金）に分類。
  注意: 明細書は節18「負担金，補助及び交付金」の内訳を項目立てして
  いない。節18の多くは○○事業費等の項目の中に含まれ個別金額が
  示されないため、本一覧は節18総額の一部（説明欄に個別表示された
  もの）であり、節18の全内訳ではない。逆に奨励金（報償費とみられる）
  や公営企業会計への負担金の一部（投資及び出資金に計上される分を
  含むとみられる）など、節18以外に属する可能性のある項目も名称
  ベースで含む。政務活動費のように交付金でも名称に現れないものは
  含まれない。

page は予算説明書の印刷ページ番号（歳出1: p.100〜183、歳出2: p.184〜267）。
pdf_page は各PDF内のページ番号、src は元PDFファイル名。

使い方: python3 tools/build_projects.py
  data/projects.json|csv, data/hojo.json|csv を再生成し、検証サマリを
  表示する。sanity check 失敗時は終了コード1。
"""
import csv
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = HERE / "src"
DATA = ROOT / "data"
sys.path.insert(0, str(HERE))
from build_data import bbox_xml, num, pages  # noqa: E402

TOTAL = 730_647_000  # 一般会計総額（千円）
PDFS = ["saisyutu1.pdf", "saisyutu2.pdf"]
HOJO_WORDS = ["補助金", "負担金", "交付金", "分担金", "奨励金"]


def parse_pdf(pdf_name):
    """左ページの目と右ページの説明項目・節を、見開き順のイベント列にする。

    左ページ: 番号の x 座標で款(≈62)/項(≈82)/目(≈102)を判別（build_data.py
    と同じ）。右ページ: 説明項目は名称 x≈205(最上位)/215(内訳)/225(内々訳)、
    金額は「○○千円」。節は番号 x<70、金額 x 140-200。
    """
    events = []  # 目 / 説明項目 / 節
    cur_kan = cur_kou = None
    last = last_pos = None
    printed = {}  # pdf_page -> 印刷ページ番号
    for pi, rows in enumerate(pages(bbox_xml(SRC / pdf_name))):
        spread = pi // 2
        for y, r in rows:  # フッター「─ 101 ─」
            if y > 780:
                for _, _, t in r:
                    if re.fullmatch(r"\d{3}", t):
                        printed[pi + 1] = int(t)
        if pi % 2 == 0:  # 左ページ（款・項・目）
            for y, r in rows:
                if any("（款）" in t or "（項）" in t for _, _, t in r):
                    continue
                nums = [(x, t) for x, _, t in r
                        if re.fullmatch(r"\d{1,2}", t) and x < 110]
                name = "".join(t for x, _, t in r
                               if 110 <= x < 190
                               and not re.fullmatch(r"△?[\d,]+", t))
                cols = {}
                for x, xm, t in r:
                    if x >= 185 and re.fullmatch(r"△?[\d,]+", t):
                        c = ("amount" if xm < 265 else "prev" if xm < 335
                             else "diff" if xm < 405 else "tokutei"
                             if xm < 475 else "ippan")
                        cols[c] = num(t)
                if nums and name and "amount" in cols:
                    x, _no = nums[0]
                    if x < 72:
                        cur_kan, last = name, ("kan", None)
                    elif x < 92:
                        cur_kou, last = name, ("kou", None)
                    else:
                        m = {"kind": "moku", "kan": cur_kan, "kou": cur_kou,
                             "moku": name, "amount": cols["amount"],
                             "spread": spread, "y": y, "pdf_page": pi + 1,
                             "src": pdf_name, "items": [], "setsu": []}
                        events.append(m)
                        last = ("moku", m)
                    last_pos = (pi, y)
                elif (name and not nums and "amount" not in cols and y > 140
                      and last and last_pos and last_pos[0] == pi
                      and y - last_pos[1] <= 16):
                    # 名称が2行に折れた場合の続き
                    if last[0] == "moku":
                        last[1]["moku"] += name
                    elif last[0] == "kou":
                        cur_kou += name
                    else:
                        cur_kan += name
                    last_pos = (pi, y)
        else:  # 右ページ（節・説明）
            for y, r in rows:
                if y <= 150 or y > 780:
                    continue  # ヘッダ・フッター
                snums = [t for x, _, t in r
                         if x < 70 and re.fullmatch(r"\d{1,2}", t)]
                samts = [t for x, _, t in r
                         if 140 <= x < 200 and re.fullmatch(r"[\d,]+", t)]
                if snums and samts:
                    events.append({"kind": "setsu", "setsu": int(snums[0]),
                                   "amount": num(samts[0]),
                                   "spread": spread, "y": y,
                                   "pdf_page": pi + 1, "src": pdf_name})
                nm = [(x, t) for x, _, t in r
                      if x >= 200 and not t.endswith("千円")]
                amts = [t for _, _, t in r if t.endswith("千円")]
                if nm:
                    name = "".join(t for _, t in nm)
                    if name == "計":  # 2列レイアウトの合計行
                        continue
                    events.append({
                        "kind": "item", "name": name, "x": nm[0][0],
                        # 2列レイアウト（補助/単独）は行内金額を合算
                        "amount": sum(num(a[:-2]) for a in amts) if amts else None,
                        "spread": spread, "y": y, "pdf_page": pi + 1,
                        "src": pdf_name})
                elif amts:
                    # 名称が長く金額が次行に回ったケース（内訳項目のみで発生）
                    events.append({"kind": "item", "name": None, "x": None,
                                   "amount": sum(num(a[:-2]) for a in amts),
                                   "spread": spread, "y": y,
                                   "pdf_page": pi + 1, "src": pdf_name})
    for e in events:
        e["page"] = printed.get(e["pdf_page"])
    return events


def assign(events):
    """説明項目・節を目に割り当てる。

    見開き内では目の行 y に対して説明項目・節ブロックが約11pt下から
    始まるため、項目側の y を11引いて時系列に並べ、直前の目に付ける。
    目が次の見開きにまたがる場合もこの順序で正しく付く（節合計＝目額で検証）。
    """
    stream = sorted(events, key=lambda e: (
        e["spread"], e["y"] if e["kind"] == "moku" else e["y"] - 11,
        0 if e["kind"] == "moku" else 1))
    cur = None
    for e in stream:
        if e["kind"] == "moku":
            cur = e
        elif cur is not None:
            cur["items" if e["kind"] == "item" else "setsu"].append(e)
    return [e for e in events if e["kind"] == "moku"]


def level(item):
    return 0 if item["x"] < 210 else 1 if item["x"] < 220 else 2


def hojo_kind(name):
    for w in ("補助金", "負担金", "交付金"):
        if w in name:
            return w
    return "その他"


def is_hojo(name):
    return any(w in name and (name.endswith(w) or name.endswith(w + "等"))
               for w in HOJO_WORDS)


def write_json_csv(name, rows, fields):
    (DATA / f"{name}.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    with open(DATA / f"{name}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows({k: r.get(k) for k in fields} for r in rows)


def main():
    errors, warnings = [], []

    def check(label, ok, detail=""):
        print(f"{'OK ' if ok else 'NG '} {label} {detail}")
        if not ok:
            errors.append(label)

    mokus = []
    for pdf in PDFS:
        mokus += assign(parse_pdf(pdf))
    check("目数", len(mokus) == 180, f"{len(mokus)}目")
    check("目額合計=一般会計総額",
          sum(m["amount"] for m in mokus) == TOTAL,
          f"{sum(m['amount'] for m in mokus):,}千円")

    # 節合計＝目額（予備費は節なし）で割当の正しさを検証
    bad = [m for m in mokus
           if sum(s["amount"] for s in m["setsu"]) != m["amount"]
           and m["kan"] != "予備費"]
    check("節合計=目額（予備費除く全目）", not bad,
          f"不一致{len(bad)}目" + (f" {[m['moku'] for m in bad]}" if bad else ""))
    setsu18_total = sum(s["amount"] for m in mokus for s in m["setsu"]
                        if s["setsu"] == 18)
    setsu18_moku = sum(1 for m in mokus
                       if any(s["setsu"] == 18 for s in m["setsu"]))

    projects, hojo = [], []
    seq = 0
    n_inferred_single = n_fallback = 0
    for m in mokus:
        tops = [i for i in m["items"] if i["name"] and level(i) == 0]
        if not tops:
            # 説明欄が空の目: 目名で1件計上
            seq += 1
            n_fallback += 1
            projects.append({"kan": m["kan"], "kou": m["kou"],
                             "moku": m["moku"], "name": m["moku"],
                             "amount": m["amount"], "page": m["page"],
                             "pdf_page": m["pdf_page"], "src": m["src"],
                             "inferred": True, "_seq": seq})
        else:
            for i in tops:
                seq += 1
                row = {"kan": m["kan"], "kou": m["kou"], "moku": m["moku"],
                       "name": i["name"], "amount": i["amount"],
                       "page": i["page"], "pdf_page": i["pdf_page"],
                       "src": i["src"], "_seq": seq}
                if i["amount"] is None:
                    if len(tops) == 1:
                        row["amount"] = m["amount"]  # 金額省略=目額
                        row["inferred"] = True
                        n_inferred_single += 1
                    else:
                        errors.append(f"金額なし最上位項目: {m['moku']}/{i['name']}")
                projects.append(row)
        # 補助金等: 内訳項目も含め、親項目（最上位）を記録
        parent = None
        for i in m["items"]:
            if not i["name"]:
                continue
            if level(i) == 0:
                parent = i["name"]
            if is_hojo(i["name"]):
                amount, inferred = i["amount"], False
                if amount is None and len(tops) == 1 and level(i) == 0:
                    amount, inferred = m["amount"], True
                if amount is None:
                    errors.append(f"補助金等 金額なし: {m['moku']}/{i['name']}")
                    continue
                row = {"name": i["name"],
                       "proj": parent if level(i) > 0 else m["moku"],
                       "kan": m["kan"], "kou": m["kou"], "moku": m["moku"],
                       "kind": hojo_kind(i["name"]), "amount": amount,
                       "page": i["page"], "pdf_page": i["pdf_page"],
                       "src": i["src"]}
                if inferred:
                    row["inferred"] = True
                hojo.append(row)

    # 目ごとの事業合計＝目額
    per_moku = defaultdict(int)
    for p in projects:
        per_moku[(p["kan"], p["kou"], p["moku"])] += p["amount"] or 0
    bad_moku = [m for m in mokus
                if per_moku[(m["kan"], m["kou"], m["moku"])] != m["amount"]]
    check("目ごとに事業合計=目額（全目）", not bad_moku,
          f"不一致{len(bad_moku)}目"
          + (f" {[(m['moku'], m['amount'], per_moku[(m['kan'], m['kou'], m['moku'])]) for m in bad_moku]}"
             if bad_moku else ""))

    # 款ごとの照合（exp_kan.json）
    per_kan = defaultdict(int)
    for p in projects:
        per_kan[p["kan"]] += p["amount"] or 0
    exp_kan = json.loads((DATA / "exp_kan.json").read_text(encoding="utf-8"))
    print("\n款別照合（事業合計 / exp_kan 款額）:")
    for k in exp_kan:
        s = per_kan[k["kan"]]
        mark = "OK " if s == k["amount"] else "NG "
        if s != k["amount"]:
            errors.append(f"款別不一致 {k['kan']}")
        print(f"  {mark}{k['kan']}: {s:,} / {k['amount']:,}千円 "
              f"({s / k['amount'] * 100:.2f}%) "
              f"{sum(1 for p in projects if p['kan'] == k['kan'])}件")
    check("款は13款すべて", set(per_kan) == {k["kan"] for k in exp_kan})

    p_total = sum(p["amount"] or 0 for p in projects)
    check("事業合計<=一般会計総額", p_total <= TOTAL, f"{p_total:,}千円")
    check("事業合計=一般会計総額", p_total == TOTAL,
          f"カバー率 {p_total / TOTAL * 100:.2f}%")
    check("事業 金額が正・名称あり",
          all(p["amount"] and p["amount"] > 0 and p["name"] for p in projects))
    h_total = sum(h["amount"] for h in hojo)
    check("補助金等 金額が正・名称あり",
          all(h["amount"] > 0 and h["name"] for h in hojo))
    if h_total > setsu18_total:
        warnings.append("補助金等合計が節18総額を上回る（名称ベース抽出のため要確認）")

    # 小諸版に合わせ事業は金額降順で id 付与、補助金等は文書順
    projects.sort(key=lambda p: (-p["amount"], p["_seq"]))
    for idx, p in enumerate(projects, 1):
        p_out = {"id": f"P{idx:03d}"}
        p_out.update({k: v for k, v in p.items() if k != "_seq"})
        projects[idx - 1] = p_out

    write_json_csv("projects", projects,
                   ["id", "kan", "kou", "moku", "name", "amount", "page",
                    "pdf_page", "src", "inferred"])
    write_json_csv("hojo", hojo,
                   ["name", "proj", "kan", "kou", "moku", "kind", "amount",
                    "page", "pdf_page", "src", "inferred"])

    keihi = [p for p in projects if p["name"].endswith("に要する経費")]
    print(f"\n事業一覧: {len(projects)}件 合計{p_total:,}千円 "
          f"カバー率{p_total / TOTAL * 100:.2f}%")
    print(f"  うち「○○に要する経費」形式: {len(keihi)}件 "
          f"{sum(p['amount'] for p in keihi):,}千円 "
          f"({sum(p['amount'] for p in keihi) / TOTAL * 100:.1f}%)")
    print(f"  金額省略（単独項目=目額）: {n_inferred_single}件 / "
          f"説明欄なし目（目名で計上）: {n_fallback}件")
    by_kind = defaultdict(lambda: [0, 0])
    for h in hojo:
        by_kind[h["kind"]][0] += 1
        by_kind[h["kind"]][1] += h["amount"]
    print(f"補助金等一覧: {len(hojo)}件 合計{h_total:,}千円")
    for kind in ("補助金", "負担金", "交付金", "その他"):
        c, s = by_kind[kind]
        print(f"  {kind}: {c}件 {s:,}千円")
    print(f"  参考: 節18総額 {setsu18_total:,}千円（{setsu18_moku}目）/ "
          f"本一覧はその {h_total / setsu18_total * 100:.1f}%"
          "（説明欄に個別表示された分のみ）")
    for w in warnings:
        print(f"WARN {w}")
    if errors:
        print(f"\nNG {len(errors)}件: {errors}")
        return 1
    print("\n全チェックOK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
