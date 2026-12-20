#!/usr/bin/env python3
"""要約ページの日本地図と都道府県別ページ（docs/pref/<code>.html）を生成する。

入力（リポジトリ内）:
  docs/pref/prefecture_data.json      県別集計（第1層FY2024＋第2層確定分）
  docs/pref/layer2_status_ledger.json 第2層対象301団体の最終判定台帳
  docs/pref/japanLow.svg              amCharts Japan SVG (CC BY 4.0, JP-01..JP-47)
出力:
  docs/pref/<code>.html ×47（日本語）＋ docs/pref/<code>_en.html ×47（英語）
  docs/index.html / docs/index_en.html の <!-- pref-map:start --> 〜 <!-- pref-map:end --> 区間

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
STATUS_EN = {
    "confirmed": "Confirmed",
    "needs_ocr": "Awaiting OCR (detail book published, image-only etc.)",
    "no_detail": "Detail book not published online",
    "unavailable": "Unavailable",
}
PREF_EN = {
    "01": "Hokkaido", "02": "Aomori", "03": "Iwate", "04": "Miyagi",
    "05": "Akita", "06": "Yamagata", "07": "Fukushima", "08": "Ibaraki",
    "09": "Tochigi", "10": "Gunma", "11": "Saitama", "12": "Chiba",
    "13": "Tokyo", "14": "Kanagawa", "15": "Niigata", "16": "Toyama",
    "17": "Ishikawa", "18": "Fukui", "19": "Yamanashi", "20": "Nagano",
    "21": "Gifu", "22": "Shizuoka", "23": "Aichi", "24": "Mie",
    "25": "Shiga", "26": "Kyoto", "27": "Osaka", "28": "Hyogo",
    "29": "Nara", "30": "Wakayama", "31": "Tottori", "32": "Shimane",
    "33": "Okayama", "34": "Hiroshima", "35": "Yamaguchi", "36": "Tokushima",
    "37": "Kagawa", "38": "Ehime", "39": "Kochi", "40": "Fukuoka",
    "41": "Saga", "42": "Nagasaki", "43": "Kumamoto", "44": "Oita",
    "45": "Miyazaki", "46": "Kagoshima", "47": "Okinawa",
}
TOGGLE_CSS = ".lang-toggle { text-align:right; font-size:.9rem; margin:0 0 8px; }"


def billion_yen(thousand_yen):
    return f"\u00a5{thousand_yen / 1_000_000:,.1f} billion"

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


def build_map(prefs, lang="ja"):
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

    aria = ("都道府県別 第2層確定シェア地図" if lang == "ja"
            else "Map of Layer 2 confirmed share by prefecture")
    out = ['<svg viewBox="72.52 -2 814.97 964" role="img" '
           f'aria-label="{aria}" '
           'style="width:100%;max-width:520px;height:auto;display:block;margin:0 auto">',
           "<defs>" + "".join(patterns) + "</defs>"]
    for code, d in paths:
        p = by_code[code]
        pct = p["confirmed_share_of_prefecture_pct"]
        if lang == "ja":
            href, title = f"pref/{code}.html", (
                f'{esc(p["prefecture"])}：確定{p["layer2_confirmed"]}/対象{p["layer2_targets"]}団体、'
                f'県内歳出の{pct:.2f}%')
        else:
            href, title = f"pref/{code}_en.html", (
                f'{PREF_EN[code]}: {p["layer2_confirmed"]}/{p["layer2_targets"]} bodies confirmed, '
                f'{pct:.2f}% of prefectural municipal expenditure')
        out.append(
            f'<a href="{href}"><title>{title}</title>'
            f'<path d="{d}" fill="{fill(p)}" stroke="#fff" stroke-width="0.7"/></a>')
    out.append("</svg>")
    sw = ('display:inline-block;width:14px;height:14px;border:1px solid #bbb;'
          'vertical-align:-2px')
    if lang == "ja":
        legend = (
            f'<span style="{sw};background:#2171b5"></span> 完成（対象全団体が確定）　'
            f'<span style="{sw};background:repeating-linear-gradient(45deg,#2171b5 0 3px,#eef4fa 3px 7px)"></span> '
            '途中（一部確定。斜線の濃さは県内歳出に対する確定分シェア：'
            '濃い順に60%以上／40–60%／25–40%／10–25%／10%未満）　'
            f'<span style="{sw};background:#d9d9d9"></span> まだ（確定ゼロ）')
    else:
        legend = (
            f'<span style="{sw};background:#2171b5"></span> Complete (all target bodies confirmed)　'
            f'<span style="{sw};background:repeating-linear-gradient(45deg,#2171b5 0 3px,#eef4fa 3px 7px)"></span> '
            'In progress (some confirmed; hatch darkness = confirmed share of '
            'prefectural municipal expenditure: 60%+ / 40–60% / 25–40% / 10–25% / under 10%)　'
            f'<span style="{sw};background:#d9d9d9"></span> Not started (none confirmed)')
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
                     "公表ページの見落としがないかの再確認が入口です。""<a href=\"https://github.com/Melnus/japan-municipal-settlement-harvest/issues/new?template=info-provision.yml\">地元の決算書（紙・PDF）の写真／情報提供はこちら</a>。</p>")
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
  {TOGGLE_CSS}
</style>
</head>
<body>
<main>
<p class="lang-toggle"><a href="{p['code']}_en.html">English</a></p>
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


def pref_page_en(p, rows):
    name = PREF_EN[p["code"]]
    by_status = {s: [r for r in rows if r["status"] == s] for s in STATUS_ORDER}
    rate_bodies = (100 * p["layer2_confirmed"] / p["layer2_targets"]
                   if p["layer2_targets"] else 0)
    sections = []
    for s in STATUS_ORDER:
        items = by_status[s]
        if not items:
            continue
        lis = "".join(
            f'<li>{esc(r["municipality"])} (expenditure {billion_yen(r["expenditure_thousand_yen"])})</li>'
            for r in sorted(items, key=lambda r: -r["expenditure_thousand_yen"]))
        sections.append(f"<h3>{STATUS_EN[s]}: {len(items)} bodies</h3><ul>{lis}</ul>")
    help_note = ""
    if by_status["needs_ocr"] or by_status["no_detail"] or by_status["unavailable"]:
        help_note = ("<p>Where to help: for bodies awaiting OCR, the detail-book PDF is "
                     "already published, so the work is transcription plus checking that "
                     "sections roll up to the printed totals. For bodies whose detail book "
                     "is not published online, re-checking whether a publication page was "
                     "missed is the entry point. ""<a href=\"https://github.com/Melnus/japan-municipal-settlement-harvest/issues/new?template=info-provision.yml\">Provide photos / information about your local settlement books</a>.</p>")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name}: municipal settlements and Layer 2 progress | japan-municipal-settlement-harvest</title>
<meta name="description" content="Municipal settlements in {name} (Layer 1, FY2024) and progress on Layer 2 (settlement-book section level): {p['layer2_confirmed']} of {p['layer2_targets']} target bodies confirmed, {p['confirmed_share_of_prefecture_pct']:.2f}% of prefectural municipal expenditure (as of {AS_OF}).">
<style>
  body {{ margin:0; font-family:-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif; line-height:1.7; color:#1c2733; background:#f6f7f9; }}
  main {{ max-width:760px; margin:0 auto; padding:40px 20px 64px; background:#fff; }}
  h1 {{ font-size:1.4rem; }} h2 {{ font-size:1.1rem; margin:2em 0 .6em; border-bottom:2px solid #d8dee6; padding-bottom:4px; }}
  h3 {{ font-size:1rem; margin:1.4em 0 .4em; }}
  table {{ border-collapse:collapse; width:100%; margin:12px 0; font-size:.95rem; }}
  th,td {{ border:1px solid #d8dee6; padding:6px 10px; text-align:left; }}
  th {{ background:#eef1f5; width:40%; }}
  a {{ color:#0b57a4; }} .num {{ font-variant-numeric:tabular-nums; }}
  footer {{ margin-top:48px; color:#55606c; font-size:.9rem; }}
  {TOGGLE_CSS}
</style>
</head>
<body>
<main>
<p class="lang-toggle"><a href="{p['code']}.html">日本語</a></p>
<p><a href="../index_en.html">&larr; Back to the map and summary</a></p>
<h1>{name}: municipal settlements and Layer 2 progress</h1>

<h2>Layer 2 (settlement-book section level) coverage (as of {AS_OF})</h2>
<table>
<tr><th>Target bodies</th><td class="num">{p['layer2_targets']} (population 100,000+ plus fiscal-indicator outliers)</td></tr>
<tr><th>Confirmed bodies</th><td class="num">{p['layer2_confirmed']} ({rate_bodies:.1f}% of targets)</td></tr>
<tr><th>Confirmed expenditure share</th><td class="num">{p['confirmed_share_of_prefecture_pct']:.2f}% of all municipal expenditure in the prefecture / {p['confirmed_share_of_targets_pct']:.2f}% of target-body expenditure</td></tr>
<tr><th>Municipalities in prefecture</th><td class="num">{p['municipalities']}, total expenditure {billion_yen(p['expenditure_thousand_yen'])} (Layer 1, ordinary account, FY2024)</td></tr>
</table>
<p>A body is confirmed only when its sections roll up through items and sub-items to the account totals printed in the settlement book, matching to the yen. Coverage is measured primarily by expenditure share, not body count.</p>

<h2>Settlement tendencies (Layer 1, FY2024)</h2>
<table>
<tr><th>Financial capability index (prefectural median)</th><td class="num">{p['median_financial_capability_index']}</td></tr>
<tr><th>Current account ratio (prefectural median)</th><td class="num">{p['median_current_account_ratio']}%</td></tr>
<tr><th>Real debt service ratio (prefectural median)</th><td class="num">{p['median_real_debt_service_ratio']}%</td></tr>
</table>
<p>Medians across the {p['municipalities']} municipalities in the prefecture (Layer 1, from fiscal-status compendia / settlement cards, FY2024). Per-body values are in the Layer 1 Parquet in the repository.</p>

<h2>Status of target bodies</h2>
<p>Municipality names are shown in Japanese as printed in the source documents.</p>
{help_note}
{''.join(sections)}

<footer><p>Created by Melnus (figures as of {AS_OF}). Current figures: <a href="https://github.com/Melnus/japan-municipal-settlement-harvest/blob/main/STATUS.md">STATUS.md</a>; sources: <a href="https://github.com/Melnus/japan-municipal-settlement-harvest/blob/main/SOURCES.md">SOURCES.md</a>.</p></footer>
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
        (PREF / f"{p['code']}_en.html").write_text(pref_page_en(p, rows))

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
                      lambda m: section, html, flags=re.S)
    else:
        html = html.replace("  <h2>検証方法</h2>", section + "\n\n  <h2>検証方法</h2>", 1)
    index.write_text(html)

    section_en = f"""<!-- pref-map:start -->
  <h2>Progress by prefecture (Layer 2, as of {AS_OF})</h2>
  <p>Prefectures where all target bodies are confirmed are shown in solid color, those with some confirmed are hatched (darkness = confirmed share of the prefecture's total municipal expenditure), and those with none confirmed are gray. Click a prefecture for its coverage rate, settlement tendencies, and the status of each target body (confirmed / awaiting OCR / detail book not published online / unavailable). Nationwide, 173 of 301 target bodies are confirmed, covering about 36.15% of national FY2024 expenditure.</p>
{build_map(prefs, "en")}
  <p style="font-size:0.85rem;color:#55606c">Map: colored and linked based on the <a href="https://www.amcharts.com/svg-maps/japan/">amCharts Japan SVG Map</a> (CC BY 4.0).</p>
<!-- pref-map:end -->"""
    index_en = ROOT / "docs" / "index_en.html"
    if index_en.exists():
        html_en = index_en.read_text()
        if "<!-- pref-map:start -->" in html_en:
            html_en = re.sub(r"<!-- pref-map:start -->.*?<!-- pref-map:end -->",
                             lambda m: section_en, html_en, flags=re.S)
            index_en.write_text(html_en)
    print("generated 47 prefecture pages (JA+EN) + map sections")


if __name__ == "__main__":
    main()
