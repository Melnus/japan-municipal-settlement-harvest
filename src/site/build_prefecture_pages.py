#!/usr/bin/env python3
"""要約ページの日本地図と都道府県別ページ（docs/pref/<code>.html）を生成する。

入力（リポジトリ内）:
  docs/pref/prefecture_data.json      県別集計（第1層FY2024＋第2層確定分）
  docs/pref/layer2_status_ledger.json 第2層対象301団体の最終判定台帳
  docs/pref/japanLow.svg              amCharts Japan SVG (CC BY 4.0, JP-01..JP-47)
出力:
  docs/pref/<code>.html ×47
  docs/index.html の <!-- pref-map:start --> 〜 <!-- pref-map:end --> 区間

数字を更新するときは入力JSONを差し替えて再実行する。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PREF = ROOT / "docs" / "pref"
AS_OF = "2026-12-16"

STATUS_JA = {
    "confirmed": "確定",
    "needs_ocr": "OCR待ち（明細書は公表済み・画像のみ等）",
    "no_detail": "明細書オンライン非公表",
    "unavailable": "取得不可",
}
STATUS_ORDER = ["confirmed", "needs_ocr", "no_detail", "unavailable"]

# 県内歳出に対する確定分シェア（%）の色分け
BINS = [(60, "#08306b"), (40, "#2171b5"), (25, "#4292c6"),
        (10, "#9ecae1"), (0.0001, "#c6dbef"), (0, "#e8e8e8")]


def color(pct):
    for lo, c in BINS:
        if pct >= lo:
            return c
    return "#e8e8e8"


def state(p):
    """完成=対象全団体確定（単色）／途中=一部確定（斜線）／まだ=確定ゼロ（グレー）。"""
    if p["layer2_confirmed"] == 0:
        return "none"
    if p["layer2_confirmed"] >= p["layer2_targets"]:
        return "complete"
    return "partial"


def oku(thousand_yen):
    return f"{thousand_yen / 100000:,.0f}億円"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;")


def build_map(prefs):
    svg = (PREF / "japanLow.svg").read_text()
    paths = re.findall(r'<path id="JP-(\d\d)"[^>]*?d="([^"]+)"', svg, re.S)
    assert len(paths) == 47, len(paths)
    by_code = {p["code"]: p for p in prefs}
    # 途中（斜線）用パターン：濃さは県内歳出に対する確定分シェアの段階
    patterns = []
    for i, (lo, c) in enumerate(BINS[:-1]):
        patterns.append(
            f'<pattern id="hatch{i}" width="7" height="7" patternUnits="userSpaceOnUse" '
            f'patternTransform="rotate(45)"><rect width="7" height="7" fill="#eef4fa"/>'
            f'<rect width="3.2" height="7" fill="{c}"/></pattern>')

    def fill(p):
        st = state(p)
        if st == "none":
            return "#d9d9d9"
        pct = p["confirmed_share_of_prefecture_pct"]
        if st == "complete":
            return color(pct)
        for i, (lo, _c) in enumerate(BINS[:-1]):
            if pct >= lo:
                return f"url(#hatch{i})"
        return "url(#hatch4)"

    out = ['<svg viewBox="72.52 -2 814.97 964" role="img" '
           'aria-label="都道府県別 第2層確定シェア地図" '
           'style="width:100%;max-width:520px;height:auto;display:block;margin:0 auto">',
           "<defs>" + "".join(patterns) + "</defs>"]
    for code, d in paths:
        p = by_code[code]
        pct = p["confirmed_share_of_prefecture_pct"]
        out.append(
            f'<a href="pref/{code}.html">'
            f'<title>{esc(p["prefecture"])}：確定{p["layer2_confirmed"]}/対象{p["layer2_targets"]}団体、'
            f'県内歳出の{pct:.2f}%</title>'
            f'<path d="{d}" fill="{fill(p)}" stroke="#fff" stroke-width="0.7"/></a>')
    out.append("</svg>")
    sw = ('display:inline-block;width:14px;height:14px;border:1px solid #bbb;'
          'vertical-align:-2px')
    legend = (
        f'<span style="{sw};background:#2171b5"></span> 完成（対象全団体が確定）　'
        f'<span style="{sw};background:repeating-linear-gradient(45deg,#2171b5 0 3px,#eef4fa 3px 7px)"></span> '
        '途中（一部確定。斜線の濃さは県内歳出に対する確定分シェア：'
        '濃い順に60%以上／40–60%／25–40%／10–25%／10%未満）　'
        f'<span style="{sw};background:#d9d9d9"></span> まだ（確定ゼロ）')
    return "\n".join(out) + f'\n<p style="text-align:center;font-size:0.85rem">{legend}</p>'


def pref_page(p, rows):
    name = p["prefecture"]
    by_status = {s: [r for r in rows if r["status"] == s] for s in STATUS_ORDER}
    rate_bodies = (100 * p["layer2_confirmed"] / p["layer2_targets"]
                   if p["layer2_targets"] else 0)
    sections = []
    for s in STATUS_ORDER:
        items = by_status[s]
        if not items:
            continue
        lis = "".join(
            f'<li>{esc(r["municipality"])}（歳出 {oku(r["expenditure_thousand_yen"])}）</li>'
            for r in sorted(items, key=lambda r: -r["expenditure_thousand_yen"]))
        sections.append(f"<h3>{STATUS_JA[s]}：{len(items)}団体</h3><ul>{lis}</ul>")
    help_note = ""
    if by_status["needs_ocr"] or by_status["no_detail"] or by_status["unavailable"]:
        help_note = ("<p>手伝う入口：OCR待ちは明細書PDFが公表済みなので、文字起こしと"
                     "節→目→項→款の検算が作業になります。明細書オンライン非公表は、"
                     "公表ページの見落としがないかの再確認が入口です。</p>")
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(name)}の市町村決算と第2層の進捗｜ japan-municipal-settlement-harvest</title>
<meta name="description" content="{esc(name)}の市町村決算（第1層FY2024）と、決算書の節レベル（第2層）の収録進捗。対象{p['layer2_targets']}団体中{p['layer2_confirmed']}団体確定、県内歳出の{p['confirmed_share_of_prefecture_pct']:.2f}%（{AS_OF}時点）。">
<style>
  body {{ margin:0; font-family:"Hiragino Kaku Gothic ProN","Hiragino Sans","Noto Sans JP","Yu Gothic",Meiryo,sans-serif; line-height:1.85; color:#1c2733; background:#f6f7f9; }}
  main {{ max-width:760px; margin:0 auto; padding:40px 20px 64px; background:#fff; }}
  h1 {{ font-size:1.4rem; }} h2 {{ font-size:1.1rem; margin:2em 0 .6em; border-bottom:2px solid #d8dee6; padding-bottom:4px; }}
  h3 {{ font-size:1rem; margin:1.4em 0 .4em; }}
  table {{ border-collapse:collapse; width:100%; margin:12px 0; font-size:.95rem; }}
  th,td {{ border:1px solid #d8dee6; padding:6px 10px; text-align:left; }}
  th {{ background:#eef1f5; white-space:nowrap; width:40%; }}
  a {{ color:#0b57a4; }} .num {{ font-variant-numeric:tabular-nums; }}
  footer {{ margin-top:48px; color:#55606c; font-size:.9rem; }}
</style>
</head>
<body>
<main>
<p><a href="../index.html">← 日本地図・要約ページへ戻る</a></p>
<h1>{esc(name)}の市町村決算と第2層の進捗</h1>

<h2>第2層（決算書の節レベル）の達成率（{AS_OF}時点）</h2>
<table>
<tr><th>対象団体</th><td class="num">{p['layer2_targets']}団体（人口10万以上＋財政指標の異常値団体）</td></tr>
<tr><th>確定団体</th><td class="num">{p['layer2_confirmed']}団体（対象の{rate_bodies:.1f}%）</td></tr>
<tr><th>確定分の歳出シェア</th><td class="num">県内全市町村歳出の{p['confirmed_share_of_prefecture_pct']:.2f}%／対象団体歳出の{p['confirmed_share_of_targets_pct']:.2f}%</td></tr>
<tr><th>県内市町村</th><td class="num">{p['municipalities']}団体、歳出合計 {oku(p['expenditure_thousand_yen'])}（第1層・普通会計・FY2024）</td></tr>
</table>
<p>確定は、節→目→項→款の積み上げが決算書の印刷合計と円単位で全一致した団体のみです。達成率は団体数ではなく金額（歳出）シェアを主としています。</p>

<h2>県内市町村の決算の傾向（第1層FY2024）</h2>
<table>
<tr><th>財政力指数（県内中央値）</th><td class="num">{p['median_financial_capability_index']}</td></tr>
<tr><th>経常収支比率（県内中央値）</th><td class="num">{p['median_current_account_ratio']}%</td></tr>
<tr><th>実質公債費比率（県内中央値）</th><td class="num">{p['median_real_debt_service_ratio']}%</td></tr>
</table>
<p>いずれも県内{p['municipalities']}市町村の中央値です（第1層、財政状況資料集／決算カード由来、FY2024）。団体ごとの値はリポジトリの第1層Parquetに収録しています。</p>

<h2>対象団体の状態</h2>
{help_note}
{''.join(sections)}

<footer><p>作成：Melnus（数字は{AS_OF}時点）。現在の数字の正本は<a href="https://github.com/Melnus/japan-municipal-settlement-harvest/blob/main/STATUS.md">STATUS.md</a>、出典は<a href="https://github.com/Melnus/japan-municipal-settlement-harvest/blob/main/SOURCES.md">SOURCES.md</a>。</p></footer>
</main>
</body>
</html>
"""


def main():
    data = json.loads((PREF / "prefecture_data.json").read_text())
    ledger = json.loads((PREF / "layer2_status_ledger.json").read_text())
    prefs = data["prefectures"]
    assert len(prefs) == 47
    assert sum(p["layer2_targets"] for p in prefs) == 301
    assert sum(p["layer2_confirmed"] for p in prefs) == 173
    assert len(ledger) == 301
    for p in prefs:
        rows = [r for r in ledger if r["prefecture"] == p["prefecture"]]
        assert len(rows) == p["layer2_targets"], p["prefecture"]
        (PREF / f"{p['code']}.html").write_text(pref_page(p, rows))

    section = f"""<!-- pref-map:start -->
  <h2>都道府県別の進捗（第2層、{AS_OF}時点）</h2>
  <p>地図は、対象全団体が確定した県を単色、一部確定の県を斜線（濃さは各県の市町村歳出合計に対する第2層確定分の歳出シェア）、確定ゼロの県をグレーで示します。県を押すと、達成率・県内市町村の決算の傾向・対象団体の状態（確定／OCR待ち／明細書オンライン非公表／取得不可）が見られます。全国では対象301団体中173団体が確定し、全国FY2024歳出の約36.15%をカバーしています。</p>
{build_map(prefs)}
  <p style="font-size:0.85rem;color:#55606c">地図：<a href="https://www.amcharts.com/svg-maps/japan/">amCharts Japan SVG Map</a>（CC BY 4.0）を基に色分け・リンク付けしました。</p>
<!-- pref-map:end -->"""
    index = ROOT / "docs" / "index.html"
    html = index.read_text()
    if "<!-- pref-map:start -->" in html:
        html = re.sub(r"<!-- pref-map:start -->.*?<!-- pref-map:end -->",
                      section, html, flags=re.S)
    else:
        html = html.replace("  <h2>検証方法</h2>", section + "\n\n  <h2>検証方法</h2>", 1)
    index.write_text(html)
    print("generated 47 prefecture pages + map section")


if __name__ == "__main__":
    main()
