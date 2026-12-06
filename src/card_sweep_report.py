# -*- coding: utf-8 -*-
"""Render deviation_candidates.md from deviation_candidates.json
(output of src/card_sweep.py compare). Also appends the known
gazette discrepancy for Tatsuno-machi, Nagano, FY2022
(future_burden_ratio: existing record 4.1 vs official gazette '-')
if the card sweep did not already surface that exact field, and
annotates it when it did. By Melnus."""
import json, os, sys
from collections import Counter

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def main():
    data = json.load(open(os.path.join(BASE, 'deviation_candidates.json')))
    s = data['summary']
    devs = data['deviations']

    # --- known gazette discrepancy: Tatsuno FY2022 future_burden_ratio ---
    gazette_note = None
    hit = None
    for d in devs:
        if d['prefecture'] == '長野県' and d['fiscal_year'] == 2022 \
                and d['area'] == '辰野町':
            for diff in d['diffs']:
                if diff['field'] == 'future_burden_ratio':
                    hit = diff
    if hit is not None:
        gazette_note = ('カード照合でも同項目が検出された（カード値 '
                        f"{hit['card_value']}）。官報告示でも「−」であり、"
                        '既存レコード値 4.1 との食い違いは二重に裏付けられる。')
    else:
        gazette_note = ('カード照合ではこの項目の差異は検出されなかったが、'
                        '官報告示（健全化判断比率等）では「−」であり、既存レコードの '
                        '4.1 と食い違う既知の逸脱候補として記録する。')

    kind_counter = Counter()
    field_counter = Counter()
    for d in devs:
        for diff in d['diffs']:
            kind_counter[diff['kind']] += 1
            field_counter[diff['field']] += 1

    lines = []
    lines.append('# 決算カード全数照合 — 逸脱候補台帳（フェーズB）')
    lines.append('')
    lines.append(f"作成日: {s['date']} / 作成: Melnus（src/card_sweep.py + src/card_sweep_report.py）")
    lines.append('')
    lines.append('## 照合方法')
    lines.append('')
    lines.append('- 照合層: 総務省「市町村決算カード」県別ブック（年度ページ card-21〜card-25 = FY2020〜FY2024、全47都道府県）。取得は full_run.fetch 経由（同一ホスト開始間隔1.1秒以上・同時接続1本・リトライ最大2回）。')
    lines.append('- 抽出: round2.parse_kessan_card_sheet（実証済みパーサ）を全市町村シートに適用。キーは prefecture + fiscal_year + area（既存レコードの municipality_code を台帳に併記）。')
    lines.append('- 既存レコード（data/、第1層）は読み取りのみ。**一切上書き・修正していない。** 本台帳は逸脱「候補」の記録であり、訂正ではない。')
    lines.append(f"- 区別基準: {s['classification_rule']}")
    lines.append('')
    lines.append('## サマリ')
    lines.append('')
    lines.append(f"- 取得ブック: {s['books_total']} 件（失敗: {len(s['books_failed'])} 件 {s['books_failed'] if s['books_failed'] else ''}）")
    lines.append(f"- 照合したブック: {s['books_compared']} 件 / パースしたシート: {s['sheets_parsed']} 件")
    lines.append(f"- 既存レコード総数: {s['existing_records_total']} 件")
    lines.append(f"- 照合できたレコード: {s['matched_records']} 件（カバー率 {s['coverage_pct']}%）")
    lines.append(f"- 全項目完全一致: {s['exact_match_records']} 件（照合分の {s['exact_match_pct_of_matched']}%）")
    lines.append(f"- 丸め差のみのレコード: {s['rounding_only_records']} 件")
    lines.append(f"- **逸脱候補レコード: {s['deviation_records']} 件**（差異項目のべ {sum(kind_counter.values())} 件）")
    lines.append(f"- 差異種別: {dict(kind_counter)}")
    lines.append(f"- カードにあって既存に無いシート: {len(s['unmatched_card_sheets'])} 件")
    lines.append(f"- カードで照合できなかった既存レコード: {len(s['unmatched_existing_records'])} 件")
    lines.append(f"- ブック年度とシート内宣言年度の不一致: {len(s['declared_year_mismatches'])} 件")
    lines.append('')
    lines.append('### 項目別 差異件数（レコード単位・実差異＋丸め差）')
    lines.append('')
    lines.append('| 項目 | 件数 |')
    lines.append('|---|---|')
    for f, c in field_counter.most_common():
        lines.append(f'| {f} | {c} |')
    lines.append('')
    lines.append('## 既知の食い違い（官報）')
    lines.append('')
    lines.append(f"- 長野県 辰野町 FY2022 将来負担比率: 既存レコード **4.1** vs 官報告示 **「−」**。{gazette_note}")
    lines.append('')
    lines.append('## 逸脱候補（レコード別）')
    lines.append('')
    if not devs:
        lines.append('（実差異のあるレコードは無かった）')
    for d in devs:
        lines.append(f"### {d['prefecture']} {d['area']} FY{d['fiscal_year']}（団体コード {d['municipality_code']}）")
        lines.append('')
        lines.append(f"出典ブック: sources_mic_card/{d['book']} / シート: {d['sheet']} / URL: {d['book_url']}")
        lines.append('')
        lines.append('| 項目 | 既存値 | カード値 | 種別 |')
        lines.append('|---|---|---|---|')
        for diff in d['diffs']:
            lines.append(f"| {diff['field']} | {diff['record_value']} | {diff['card_value']} | {diff['kind']} |")
        for diff in d.get('rounding_diffs', []):
            lines.append(f"| {diff['field']} | {diff['record_value']} | {diff['card_value']} | rounding_only |")
        lines.append('')
    if s['unmatched_existing_records']:
        lines.append('## 照合できなかった既存レコード')
        lines.append('')
        for r in s['unmatched_existing_records']:
            lines.append(f"- {r['prefecture']} {r['area']} FY{r['fiscal_year']}（{r['municipality_code']}）")
        lines.append('')
    if s['unmatched_card_sheets']:
        lines.append('## 既存レコードに対応しないカードシート')
        lines.append('')
        for r in s['unmatched_card_sheets']:
            lines.append(f"- {r['prefecture']} {r['area']} FY{r['fiscal_year']}（{r['book']} / {r['sheet']}）")
        lines.append('')
    open(os.path.join(BASE, 'deviation_candidates.md'), 'w').write('\n'.join(lines))
    print(f"deviation_candidates.md written ({len(devs)} deviation records)")

if __name__ == '__main__':
    main()
