# -*- coding: utf-8 -*-
"""Layer-2 generalized adapter (batch 1).

Generalizes the Kashiwa pilot adapter (src/layer2_kashiwa.py) to other
municipalities' FY2024 settlement books. Word coordinates come from
pdftotext -bbox (fast, low memory); amount columns are detected by
clustering the right edges of numeric tokens and mapping clusters to the
printed header terms; hierarchy depth (kan/kou/moku) is detected by
clustering the x positions of the leading row numbers; the setsu block is
detected from the number tokens that precede a setsu-amount token.
Two page modes are supported:
  single : hierarchy rows and setsu rows share one page (statutory wide
           table, incl. A3/spread-sized single pages).
  spread : left page = hierarchy + budget columns, right page = setsu +
           settled columns (two-page spread split into single pages);
           settled values are assigned to hierarchy rows in print order.
Amounts are transcribed as printed (yen); nothing is inferred. Rows that
cannot be parsed are logged in parse_problems, never fabricated.
Calibration (detected columns / bands / page ranges) is returned per
document so it can be recorded. By Melnus.
"""
import html
import json
import os
import re
import subprocess
import sys

BASE = os.path.join(os.path.dirname(__file__), "..")
WORK = os.path.join(BASE, "layer2_batch1_work", "bbox")
os.makedirs(WORK, exist_ok=True)

NUM = re.compile(r"^-?[0-9]{1,3}(?:,[0-9]{3})*$|^-?[0-9]+$")
SMALLNUM = re.compile(r"^[0-9]{1,3}[.．]?$")


def num_no(tok):
    return int(tok.rstrip(".．"))


_PAREN_NO = re.compile(r"^\((\d{1,3})\)$")
_BORDER = re.compile(r"^[─-╿┌┐└┘├┤┬┴┼│\s]+$")


def tok_no(w):
    """Row-number value of a token ('3', '3.', '(3)'), or None."""
    t = w["text"]
    if SMALLNUM.match(t):
        return num_no(t)
    m = _PAREN_NO.match(t)
    if m:
        return int(m.group(1))
    return None
WORD_RE = re.compile(r'<word xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">([^<]*)</word>')
PAGE_RE = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">')
DASH = {"－", "−", "-", "―", "ー"}


def numval(tok):
    if tok is None:
        return None
    if tok in DASH:
        return 0
    t = tok.replace(",", "").replace("△", "-")
    try:
        return int(t)
    except ValueError:
        return None


def is_num(tok):
    return bool(NUM.match(tok)) or tok in DASH


def extract_pages(pdf_path, tag):
    """Return list of pages; each page = list of word dicts."""
    xml_path = os.path.join(WORK, tag + ".bbox.xml")
    if not os.path.exists(xml_path):
        subprocess.run(["pdftotext", "-bbox", pdf_path, xml_path],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pages = []
    cur = None
    with open(xml_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = PAGE_RE.search(line)
            if m:
                cur = []
                pages.append(cur)
                continue
            if cur is None:
                continue
            for wm in WORD_RE.finditer(line):
                cur.append({"x0": float(wm.group(1)), "y0": float(wm.group(2)),
                            "x1": float(wm.group(3)), "y1": float(wm.group(4)),
                            "text": html.unescape(wm.group(5))})
    return pages


def extract_pages_plumber(pdf_path, tag, x_tol=7):
    """Word extraction via pdfplumber for documents whose amount glyphs are
    fragmented in pdftotext -bbox (a larger x_tolerance re-merges them).
    Cached as JSON under the work dir."""
    cache = os.path.join(WORK, tag + ".plumber.json")
    if os.path.exists(cache):
        return json.load(open(cache, encoding="utf-8"))
    sys.path.insert(0, os.path.join(BASE, "vendor"))
    import pdfplumber
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            ws = page.extract_words(x_tolerance=x_tol, y_tolerance=3)
            pages.append([{"x0": w["x0"], "y0": w["top"], "x1": w["x1"],
                           "y1": w["bottom"], "text": w["text"]} for w in ws])
            page.close()
    json.dump(pages, open(cache, "w", encoding="utf-8"))
    return pages


_SPLIT_RE = re.compile(r"^([0-9]+)([^\d,\.].*)$")


def normalize_split_numbers(pages):
    """Split tokens like '3利子割交付金' into a number word + a name word
    (some fonts merge the row number into the name token). When the digit
    run has 2+ digits (e.g. '21総務管理費' or '1411現年課税分' on
    continuation pages), the leading digits are the repeated
    kan/kou/moku context code: only the last digit is the row number."""
    out = []
    for words in pages:
        nw = []
        for w in words:
            m = _SPLIT_RE.match(w["text"])
            if m and not NUM.match(w["text"]) and len(w["text"]) >= 2:
                digits, rest = m.group(1), m.group(2)
                if len(digits) >= 3:
                    # context code + row number: keep only the last digit
                    nx = w["x0"] + (len(digits) - 1) * 6.5
                    nw.append({**w, "x0": nx, "x1": nx + 6.5, "text": digits[-1]})
                    nw.append({**w, "x0": nx + 6.5, "text": rest})
                else:
                    nw.append({**w, "x1": w["x0"] + 7, "text": digits})
                    nw.append({**w, "x0": w["x0"] + 7, "text": rest})
            else:
                nw.append(w)
        out.append(nw)
    return out


def clean_words(pages):
    """Strip table-border glyphs merged into tokens (e.g. '1,000│') and
    drop tokens that are pure border art."""
    out = []
    for words in pages:
        nw = []
        for w in words:
            t = w["text"].strip("│")
            if t and not _BORDER.match(t):
                nw.append({**w, "text": t})
        out.append(nw)
    return out


def lines_of(words, tol=3.0):
    words = sorted(words, key=lambda w: (w["y0"], w["x0"]))
    out, cur, base = [], [], None
    for w in words:
        if base is None or abs(w["y0"] - base) <= tol:
            if base is None:
                base = w["y0"]
            cur.append(w)
        else:
            out.append(sorted(cur, key=lambda w: w["x0"]))
            cur, base = [w], w["y0"]
    if cur:
        out.append(sorted(cur, key=lambda w: w["x0"]))
    return out


def line_text(ws):
    return "".join(w["text"] for w in ws)


def find_term_center(ws, term):
    """x-center of `term` in the joined line text, or None."""
    joined = ""
    spans = []
    for w in ws:
        spans.append((len(joined), len(joined) + len(w["text"]), w))
        joined += w["text"]
    i = joined.find(term)
    if i < 0:
        return None
    j = i + len(term)
    xs = [w for a, b, w in spans if b > i and a < j]
    if not xs:
        return None
    return (xs[0]["x0"] + xs[-1]["x1"]) / 2.0


def cluster(values, gap):
    vals = sorted(values)
    clusters = []
    for v in vals:
        if clusters and v - clusters[-1][-1] <= gap:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return clusters


class Calib:
    def __init__(self):
        self.amount_clusters = []   # sorted right edges
        self.roles = {}             # role -> cluster index
        self.setsu_no_band = None   # (min_x0, max_x0) of setsu number tokens
        self.depth_bands = []       # sorted x0 centers for kan/kou/moku numbers
        self.name_right = None      # x limit of hierarchy name zone
        self.remarks_left = None

    def col_of(self, x1):
        best, bd = None, 1e9
        for i, e in enumerate(self.amount_clusters):
            d = abs(x1 - e)
            if d < bd:
                best, bd = i, d
        return best if bd <= 16 else None

    def role_of(self, x1):
        ci = self.col_of(x1)
        if ci is None:
            return None
        for r, i in self.roles.items():
            if i == ci:
                return r
        return None


EXP_TERMS = [("budget_initial", "当初予算額"), ("budget_suppl", "補正予算額"),
             ("budget_total", "計"), ("setsu_amount", "金額"),
             ("settled", "支出済額"), ("carryover", "翌年度繰越額"),
             ("unused", "不用額")]
REV_TERMS = [("budget_initial", "当初予算額"), ("budget_suppl", "補正予算額"),
             ("budget_total", "計"), ("setsu_amount", "金額"),
             ("settled", "調定額"), ("collected", "収入済額"),
             ("writeoff", "不納欠損額"), ("outstanding", "収入未済額")]


def calibrate(pages, page_idxs, kind):
    """Detect amount columns / bands from the given detail pages."""
    cal = Calib()
    terms = EXP_TERMS if kind == "exp" else REV_TERMS
    # header term centers: scan first pages that contain the settled term
    settled_term = "支出済額" if kind == "exp" else "調定額"
    # collect header centers from up to 5 detail pages and take the median
    # per role (a stray summary/one-off page must not corrupt calibration)
    per_role = {}
    pages_used = 0
    for pi in page_idxs:
        plines = lines_of(pages[pi])
        if not any(find_term_center(ws, settled_term) is not None for ws in plines):
            continue
        found = {}
        for ws in plines:
            for role, term in terms:
                if role == "budget_total":
                    continue
                c = find_term_center(ws, term)
                if c is not None and role not in found:
                    found[role] = c
            for w in ws:
                if w["text"] == "計" and "budget_total" not in found:
                    found["budget_total"] = (w["x0"] + w["x1"]) / 2.0
        if "settled" not in found or "setsu_amount" not in found:
            continue
        for role, c in found.items():
            per_role.setdefault(role, []).append(c)
        pages_used += 1
        if pages_used >= 5:
            break
    centers = {}
    for role, vals in per_role.items():
        vals = sorted(vals)
        centers[role] = vals[len(vals) // 2]
    # amount clusters from numeric right edges
    edges = []
    for pi in page_idxs:
        for w in pages[pi]:
            if NUM.match(w["text"]) and ("," in w["text"] or len(w["text"]) >= 5):
                edges.append(w["x1"])
    clusters = [c for c in cluster(edges, 12) if len(c) >= 25]
    cal.amount_clusters = [sum(c) / len(c) for c in clusters]
    # map roles to clusters by nearest cluster center (x1 - 30)
    for role, c in centers.items():
        best, bd = None, 1e9
        for i, e in enumerate(cal.amount_clusters):
            d = abs((e - 30) - c)
            if d < bd:
                best, bd = i, d
        if best is not None:
            cal.roles[role] = best
    return cal, centers


def analyze_rows(pages, page_idxs, kind, cal):
    """First pass: find setsu number band + hierarchy depth bands."""
    if "setsu_amount" not in cal.roles or "settled" not in cal.roles:
        return
    sa_edge = cal.amount_clusters[cal.roles["setsu_amount"]]
    setsu_nos, lead_nos = [], []
    for pi in page_idxs:
        for ws in lines_of(pages[pi]):
            amts = [(w, cal.role_of(w["x1"])) for w in ws if is_num(w["text"])]
            roles = {r for _, r in amts if r}
            sa = [w for w, r in amts if r == "setsu_amount"]
            if sa:
                # setsu number: small numeric token just left of the setsu
                # name, i.e. the rightmost small number left of sa token
                cand = [w for w in ws if tok_no(w) is not None
                        and w["x1"] < sa[0]["x0"] - 2]
                if cand:
                    setsu_nos.append(cand[-1]["x0"])
            elif roles & {"settled", "budget_total", "budget_initial"}:
                # the row number must sit in the name zone, left of the
                # first amount column (small amount tokens like '0' in the
                # budget columns must not be mistaken for row numbers)
                first_edge = cal.amount_clusters[0] if cal.amount_clusters else sa_edge
                lead = [w for w in ws if tok_no(w) is not None
                        and w["x1"] < first_edge - 60]
                if lead:
                    lead_nos.append(lead[0]["x0"])
    if not setsu_nos and "setsu_amount" in cal.roles:
        # number-first variant: the setsu number sits on its own line
        # (no amounts), in the column just left of the setsu amount column
        sa_edge = cal.amount_clusters[cal.roles["setsu_amount"]]
        cand_all = []
        for pi in page_idxs:
            for ws in lines_of(pages[pi]):
                for w in ws:
                    if SMALLNUM.match(w["text"]) and sa_edge - 170 < w["x0"] < sa_edge - 15:
                        cand_all.append(w["x0"])
        setsu_nos = cand_all
    if setsu_nos:
        # the true setsu-number column is the dominant cluster; stray
        # candidates come from combined hierarchy+setsu lines
        sc = cluster(setsu_nos, 9)
        sc.sort(key=lambda c: -len(c))
        main = sc[0]
        cal.setsu_no_band = (min(main) - 6, max(main) + 20)
    bands = cluster(lead_nos, 6)
    bands = [b for b in bands if len(b) >= 3]
    cal.depth_bands = [sum(b) / len(b) for b in bands][:3]
    if cal.setsu_no_band:
        cal.name_right = cal.setsu_no_band[0] - 4
    if cal.amount_clusters:
        cal.remarks_left = cal.amount_clusters[-1] + 8


SKIP_NAME_PAT = re.compile(r"^(当初予算額|補正予算額|継続費|流用|増減|予備費|予算現額内訳|繰越明許|事故繰越)")
HEADER_HINTS = ("科目名", "予算現額", "単位：円", "単位:円", "区分金額", "節区分")

# Running-head lines printed at the top of every page (spread), e.g.
# "一般会計1一般会計2" (Shimonoseki). They consist solely of account-name
# tokens and page numbers, carry no fiscal data, and must not be counted
# as parse problems (added 2026-12-07, Fix 4). The same predicate is used
# by src/layer2_filter_problems.py to annotate existing outputs.
RUNNING_HEAD_PAT = re.compile(
    r"^\s*(?:一般会計|特別会計)(?:\s*\d+)?"
    r"(?:\s*(?:一般会計|特別会計)(?:\s*\d+)?)*\s*$")


def is_running_head(text):
    return bool(RUNNING_HEAD_PAT.match(text or ""))


def depth_of(cal, x0):
    if not cal.depth_bands:
        return None
    best, bd = None, 1e9
    for i, c in enumerate(cal.depth_bands):
        d = abs(x0 - c)
        if d < bd:
            best, bd = i, d
    return best if bd <= 8 else None


def parse_single(pages, page_idxs, kind, cal, problems):
    kans = []
    cur = [None, None, None]  # kan, kou, moku
    cur_setsu = None
    grand_total = None
    pending = None  # name-first row: number+name on one line, amounts on the next
    pending_setsu = None  # same pattern for setsu rows

    def amounts_by_role(ws):
        out = {}
        for w in ws:
            if is_num(w["text"]):
                r = cal.role_of(w["x1"])
                if r:
                    out[r] = numval(w["text"])
        return out

    for pi in page_idxs:
        pno = pi + 1
        for ws in lines_of(pages[pi]):
            txt = line_text(ws)
            if any(h in txt for h in HEADER_HINTS) and not any(is_num(w["text"]) for w in ws):
                continue
            if ("（款）" in txt or "（項）" in txt or "（目）" in txt
                    or re.fullmatch(r"-\d+-", txt.strip())):
                continue  # page-context header / printed page number
            am = amounts_by_role(ws)
            # --- bare-number line (Hirakata moku style): only a row
            # number in the name zone; name+amounts on the next line ---
            if pending is None and not am and cur[0] is not None:
                nums = [w for w in ws if tok_no(w) is not None
                        and (not cal.amount_clusters
                             or w["x1"] < cal.amount_clusters[0] - 60)]
                others = [w for w in ws if tok_no(w) is None
                          and not is_num(w["text"]) and not _BORDER.match(w["text"])]
                if len(nums) == 1 and not others:
                    depth = 2 if cur[1] is not None else 1
                    pending = {"depth": depth, "no": tok_no(nums[0]),
                               "name": "", "page": pno}
                    continue
            # --- marker-first rows (Hirakata style): a line with only
            # (款)/(項)/(目) and the row number; name+amounts follow ---
            marker = None
            for w in ws:
                if w["text"] in ("(款)", "(項)", "(目)", "（款）", "（項）", "（目）"):
                    marker = {"(款)": 0, "(項)": 1, "(目)": 2,
                              "（款）": 0, "（項）": 1, "（目）": 2}[w["text"]]
                    break
            if marker is not None and not am:
                no_m = None
                for w in ws:
                    mm = re.fullmatch(r"\((\d{1,3})\)", w["text"])
                    if mm:
                        no_m = int(mm.group(1))
                    elif SMALLNUM.match(w["text"]):
                        no_m = num_no(w["text"])
                if no_m is not None:
                    pending = {"depth": marker, "no": no_m, "name": "", "page": pno}
                    continue
            # --- combined line: a hierarchy row whose first setsu row is
            # printed on the same line (continuation pages / compact rows).
            # Detect: leading number in a depth band + a budget_total token
            # + a setsu number in the setsu band. Create the node first. ---
            if "setsu_amount" in am and "budget_total" in am and cal.setsu_no_band:
                lead0 = [w for w in ws if tok_no(w) is not None
                         and (cal.name_right is None or w["x0"] < cal.name_right)]
                sc0 = [w for w in ws if tok_no(w) is not None
                       and cal.setsu_no_band[0] <= w["x0"] <= cal.setsu_no_band[1]]
                if lead0 and sc0 and depth_of(cal, lead0[0]["x0"]) is not None:
                    tok = lead0[0]
                    d = depth_of(cal, tok["x0"])
                    name = "".join(w["text"] for w in ws
                                   if tok["x1"] <= w["x0"] and w["x0"] < cal.setsu_no_band[0]
                                   and not is_num(w["text"]))
                    node = {"no": (tok_no(tok) if tok_no(tok) is not None else num_no(tok["text"])), "name": name, "page": pno,
                            "budget_yen": am.get("budget_total"), "settled_yen": am.get("settled"),
                            "carryover_yen": am.get("carryover"), "unused_yen": am.get("unused"),
                            "collected_yen": am.get("collected"), "writeoff_yen": am.get("writeoff"),
                            "outstanding_yen": am.get("outstanding")}
                    if d == 0:
                        node["kous"] = []
                        kans.append(node)
                        cur = [node, None, None]
                    elif d == 1 and cur[0] is not None:
                        node["mokus"] = []
                        cur[0]["kous"].append(node)
                        cur[1], cur[2] = node, None
                    elif d == 2 and cur[1] is not None:
                        node["setsus"] = []
                        cur[1]["mokus"].append(node)
                        cur[2] = node
                    cur_setsu = None
                    # fall through to the setsu branch below for this line
            # --- setsu row: token in setsu_amount column ---
            if "setsu_amount" not in am and cal.setsu_no_band:
                cand0 = [w for w in ws if tok_no(w) is not None
                         and cal.setsu_no_band[0] <= w["x0"] <= cal.setsu_no_band[1]]
                if cand0:
                    nm_s = "".join(w["text"] for w in ws
                                   if cand0[-1]["x1"] <= w["x0"] and not is_num(w["text"])
                                   and (cal.amount_clusters and "setsu_amount" in cal.roles
                                        and w["x1"] < cal.amount_clusters[cal.roles["setsu_amount"]] - 40))
                    pending_setsu = {"no": (tok_no(cand0[-1]) if tok_no(cand0[-1]) is not None else num_no(cand0[-1]["text"])), "name": nm_s, "page": pno}
                    continue
            if "setsu_amount" in am and pending_setsu is not None:
                candp = [w for w in ws if tok_no(w) is not None
                         and cal.setsu_no_band and cal.setsu_no_band[0] <= w["x0"] <= cal.setsu_no_band[1]]
                if not candp and cur[2] is not None:
                    pname_s = pending_setsu["name"] or "".join(
                        w["text"] for w in ws
                        if w["x0"] < cal.amount_clusters[cal.roles["setsu_amount"]] - 40
                        and not is_num(w["text"]))
                    s = {"no": pending_setsu["no"], "name": pname_s,
                         "page": pending_setsu["page"],
                         "budget_yen": am.get("setsu_amount"), "settled_yen": am.get("settled"),
                         "carryover_yen": am.get("carryover"), "unused_yen": am.get("unused"),
                         "collected_yen": am.get("collected"), "writeoff_yen": am.get("writeoff"),
                         "outstanding_yen": am.get("outstanding")}
                    cur[2]["setsus"].append(s)
                    cur_setsu = s
                    pending_setsu = None
                    continue
            if "setsu_amount" in am:
                pending_setsu = None
                cand = [w for w in ws if tok_no(w) is not None
                        and cal.setsu_no_band and cal.setsu_no_band[0] <= w["x0"] <= cal.setsu_no_band[1]]
                if cand:
                    no_tok = cand[-1]
                    name = "".join(w["text"] for w in ws
                                   if no_tok["x1"] <= w["x0"] and w["x1"] < cal.amount_clusters[cal.roles["setsu_amount"]] - 40
                                   and not is_num(w["text"]))
                    if cur[2] is None:
                        problems.append({"page": pno, "issue": "setsu without moku", "text": txt[:50]})
                        continue
                    # a wrapped fragment of the moku name may share this line
                    frag_m = "".join(w["text"] for w in ws
                                     if w["x0"] < cal.setsu_no_band[0] and not is_num(w["text"]))
                    if frag_m and not cur[2]["name"].endswith(frag_m):
                        cur[2]["name"] += frag_m
                    s = {"no": (tok_no(no_tok) if tok_no(no_tok) is not None else num_no(no_tok["text"])), "name": name, "page": pno,
                         "budget_yen": am.get("setsu_amount"), "settled_yen": am.get("settled"),
                         "carryover_yen": am.get("carryover"), "unused_yen": am.get("unused"),
                         "collected_yen": am.get("collected"), "writeoff_yen": am.get("writeoff"),
                         "outstanding_yen": am.get("outstanding")}
                    cur[2]["setsus"].append(s)
                    cur_setsu = s
                    continue
            # --- grand / printed total rows in name zone ---
            name_zone = [w for w in ws if cal.name_right is None or w["x0"] < cal.name_right]
            nz_text = "".join(w["text"] for w in name_zone if not is_num(w["text"]))
            if nz_text.replace(" ", "") in ("歳入合計", "歳出合計", "合計") and "settled" in am:
                grand_total = am.get("settled")
                continue
            if nz_text.replace(" ", "") in ("項計", "款計", "項合計", "款合計"):
                continue  # printed subtotal label lines (no row number)
            if "settled" not in am and "setsu_amount" not in am and (
                    "予算現額内訳" in txt or SKIP_NAME_PAT.match(nz_text)):
                continue  # budget-breakdown lines printed under each row
            if ("項合計" in nz_text or "款合計" in nz_text) and "settled" in am:
                continue  # hierarchy rows themselves carry the same totals
            # --- hierarchy row ---
            lead = [w for w in ws if tok_no(w) is not None
                    and (cal.name_right is None or w["x0"] < cal.name_right)
                    and (not cal.amount_clusters or w["x1"] < cal.amount_clusters[0] - 60)]
            if lead and not am:
                # name-first row (amounts follow on the next line)
                tok0 = lead[0]
                d0 = depth_of(cal, tok0["x0"])
                nm0 = "".join(w["text"] for w in ws
                              if tok0["x1"] <= w["x0"] and (cal.name_right is None or w["x0"] < cal.name_right)
                              and not is_num(w["text"]))
                if d0 is not None and nm0 and not SKIP_NAME_PAT.match(nm0):
                    pending = {"depth": d0, "no": (tok_no(tok0) if tok_no(tok0) is not None else num_no(tok0["text"])), "name": nm0, "page": pno}
                    continue
            if pending is not None and am and not lead and "setsu_amount" not in am:
                pname = pending["name"] or "".join(
                    w["text"] for w in ws
                    if (cal.name_right is None or w["x0"] < cal.name_right)
                    and not is_num(w["text"]))
                node = {"no": pending["no"], "name": pname, "page": pending["page"],
                        "budget_yen": am.get("budget_total"), "settled_yen": am.get("settled"),
                        "carryover_yen": am.get("carryover"), "unused_yen": am.get("unused"),
                        "collected_yen": am.get("collected"), "writeoff_yen": am.get("writeoff"),
                        "outstanding_yen": am.get("outstanding")}
                d = pending["depth"]
                pending = None
                if d == 0:
                    node["kous"] = []
                    kans.append(node)
                    cur = [node, None, None]
                elif d == 1 and cur[0] is not None:
                    node["mokus"] = []
                    cur[0]["kous"].append(node)
                    cur[1], cur[2] = node, None
                elif d == 2 and cur[1] is not None:
                    node["setsus"] = []
                    cur[1]["mokus"].append(node)
                    cur[2] = node
                cur_setsu = None
                continue
            if lead and ("settled" in am or "budget_total" in am or "budget_initial" in am):
                tok = lead[0]
                d = depth_of(cal, tok["x0"])
                if d is None:
                    problems.append({"page": pno, "issue": "row with unknown depth", "text": txt[:50]})
                    continue
                # continuation-page kou rows may carry the kan number as a
                # prefix: token '21' = kan 2, kou 1 (at the kan x position)
                if d == 0 and len(tok["text"]) == 2 and cur[0] is not None \
                        and int(tok["text"][0]) == cur[0]["no"] and cur[1] is None:
                    d = 1
                    tok = {**tok, "text": tok["text"][1]}
                name = "".join(w["text"] for w in ws
                               if tok["x1"] <= w["x0"] and (cal.name_right is None or w["x0"] < cal.name_right)
                               and not is_num(w["text"]))
                if SKIP_NAME_PAT.match(name):
                    continue
                node = {"no": (tok_no(tok) if tok_no(tok) is not None else num_no(tok["text"])), "name": name, "page": pno,
                        "budget_yen": am.get("budget_total"), "settled_yen": am.get("settled"),
                        "carryover_yen": am.get("carryover"), "unused_yen": am.get("unused"),
                        "collected_yen": am.get("collected"), "writeoff_yen": am.get("writeoff"),
                        "outstanding_yen": am.get("outstanding")}
                if d == 0:
                    node["kous"] = []
                    kans.append(node)
                    cur = [node, None, None]
                elif d == 1:
                    if cur[0] is None:
                        problems.append({"page": pno, "issue": "kou without kan", "text": txt[:50]})
                        continue
                    node["mokus"] = []
                    cur[0]["kous"].append(node)
                    cur[1], cur[2] = node, None
                else:
                    if cur[1] is None:
                        problems.append({"page": pno, "issue": "moku without kou", "text": txt[:50]})
                        continue
                    node["setsus"] = []
                    cur[1]["mokus"].append(node)
                    cur[2] = node
                cur_setsu = None
                continue
            # --- name continuation ---
            if am and set(am) - {"carryover", "unused"}:
                if any(is_num(w["text"]) and cal.role_of(w["x1"]) for w in ws):
                    if not is_running_head(txt):
                        problems.append({"page": pno, "issue": "unclassified numeric line", "text": txt[:60]})
                continue
            frag_setsu = "".join(w["text"] for w in ws
                                 if cal.setsu_no_band and cal.setsu_no_band[1] < w["x0"]
                                 and (cal.amount_clusters and w["x1"] < cal.amount_clusters[cal.roles["setsu_amount"]] - 40)
                                 and not is_num(w["text"]))
            if frag_setsu and cur_setsu is not None:
                if not cur_setsu["name"].endswith(frag_setsu):
                    cur_setsu["name"] += frag_setsu
                continue
            frag = "".join(w["text"] for w in name_zone if not is_num(w["text"]))
            frag = re.sub(r"^-\d+-", "", frag).strip()
            if frag and not SKIP_NAME_PAT.match(frag):
                if pending is not None:
                    if not pending["name"].endswith(frag):
                        pending["name"] += frag
                    continue
                tgt = cur[2] or cur[1] or cur[0]
                if tgt is not None and not tgt["name"].endswith(frag):
                    tgt["name"] += frag
    return kans, grand_total


def shape(kans, kind):
    out = []
    for kan in kans:
        k = {"no": kan["no"], "name": kan["name"], "kous": []}
        for kou in kan.get("kous", []):
            kk = {"no": kou["no"], "name": kou["name"], "mokus": []}
            for m in kou.get("mokus", []):
                mm = {"no": m["no"], "name": m["name"], "page": m["page"],
                      "budget_yen": m.get("budget_yen")}
                if kind == "exp":
                    mm.update({"spent_yen": m.get("settled_yen"),
                               "carryover_yen": m.get("carryover_yen"),
                               "unused_yen": m.get("unused_yen")})
                else:
                    mm.update({"assessed_yen": m.get("settled_yen"),
                               "collected_yen": m.get("collected_yen"),
                               "written_off_yen": m.get("writeoff_yen"),
                               "outstanding_yen": m.get("outstanding_yen")})
                ss = []
                for s in m.get("setsus", []):
                    sr = {"no": s["no"], "name": s["name"], "page": s["page"],
                          "budget_yen": s.get("budget_yen")}
                    if kind == "exp":
                        sr.update({"spent_yen": s.get("settled_yen"),
                                   "carryover_yen": s.get("carryover_yen"),
                                   "unused_yen": s.get("unused_yen")})
                    else:
                        sr.update({"assessed_yen": s.get("settled_yen"),
                                   "collected_yen": s.get("collected_yen"),
                                   "written_off_yen": s.get("writeoff_yen"),
                                   "outstanding_yen": s.get("outstanding_yen")})
                    ss.append(sr)
                mm["setsus"] = ss
                kk["mokus"].append(mm)
            k["kous"].append(kk)
        out.append(k)
    return out


def validate(kans, kind, grand_printed):
    key = "settled_yen"
    mism, stats = [], {"moku": 0, "kou": 0, "kan": 0, "setsu": 0, "moku_with_setsu": 0}
    kan_sum = 0
    setsu_total = 0
    for kan in kans:
        stats["kan"] += 1
        kou_sum = 0
        for kou in kan.get("kous", []):
            stats["kou"] += 1
            moku_sum = 0
            for m in kou.get("mokus", []):
                stats["moku"] += 1
                ss = sum((s.get(key) or 0) for s in m.get("setsus", []))
                stats["setsu"] += len(m.get("setsus", []))
                setsu_total += ss
                if m.get("setsus"):
                    stats["moku_with_setsu"] += 1
                mv = m.get(key)
                if ss != (mv or 0):
                    mism.append({"level": "moku", "kan": kan["name"], "kou": kou["name"],
                                 "moku": m["name"], "printed": mv, "sum": ss,
                                 "diff": (mv or 0) - ss})
                moku_sum += mv or 0
            kv = kou.get(key)
            if moku_sum != (kv or 0):
                mism.append({"level": "kou", "kan": kan["name"], "kou": kou["name"],
                             "printed": kv, "sum": moku_sum, "diff": (kv or 0) - moku_sum})
            kou_sum += kv or 0
        nv = kan.get(key)
        if kou_sum != (nv or 0):
            mism.append({"level": "kan", "kan": kan["name"], "printed": nv,
                         "sum": kou_sum, "diff": (nv or 0) - kou_sum})
        kan_sum += nv or 0
    grand = {"parsed_kan_sum": kan_sum, "printed_grand_total": grand_printed,
             "diff": None if grand_printed is None else kan_sum - grand_printed}
    coverage = None
    if grand_printed:
        coverage = 100.0 * setsu_total / grand_printed
    ok = (not mism) and grand_printed is not None and grand["diff"] == 0
    return {"ok": ok, "mismatches": mism, "stats": stats,
            "setsu_total_yen": setsu_total, "grand": grand,
            "setsu_coverage_pct": coverage}


# ---------------------------------------------------------------------------
# Spread mode: left page = hierarchy + budget columns, right page = setsu +
# settled columns (two-page spread split into single PDF pages).
# ---------------------------------------------------------------------------

def calibrate_side(pages, idxs, term_roles):
    """term_roles: list of (role, header term). Returns Calib with amount
    clusters and role mapping based on header centers (median of <=5 pages)."""
    cal = Calib()
    per_role = {}
    used = 0
    for pi in idxs:
        plines = lines_of(pages[pi])
        found = {}
        for ws in plines:
            for role, term in term_roles:
                if role not in found:
                    c = find_term_center(ws, term)
                    if c is not None:
                        found[role] = c
            for w in ws:
                if w["text"] == "計" and "budget_total" not in found:
                    found["budget_total"] = (w["x0"] + w["x1"]) / 2.0
        if not found:
            continue
        for role, c in found.items():
            per_role.setdefault(role, []).append(c)
        used += 1
        if used >= 5:
            break
    centers = {r: sorted(v)[len(v) // 2] for r, v in per_role.items()}
    edges = []
    for pi in idxs:
        for w in pages[pi]:
            if NUM.match(w["text"]) and ("," in w["text"] or len(w["text"]) >= 5):
                edges.append(w["x1"])
    clusters = [c for c in cluster(edges, 12) if len(c) >= 25]
    cal.amount_clusters = [sum(c) / len(c) for c in clusters]
    for role, c in centers.items():
        best, bd = None, 1e9
        for i, e in enumerate(cal.amount_clusters):
            d = abs((e - 30) - c)
            if d < bd:
                best, bd = i, d
        if best is not None:
            cal.roles[role] = best
    return cal, centers


def analyze_left(pages, idxs, cal):
    lead_nos = []
    for pi in idxs:
        for ws in lines_of(pages[pi]):
            am = {cal.role_of(w["x1"]) for w in ws if is_num(w["text"])}
            if am & {"budget_total", "budget_initial"}:
                lead = [w for w in ws if tok_no(w) is not None]
                if lead:
                    lead_nos.append(lead[0]["x0"])
    bands = [b for b in cluster(lead_nos, 6) if len(b) >= 3]
    cal.depth_bands = [sum(b) / len(b) for b in bands][:3]


def analyze_right(pages, idxs, cal):
    if "setsu_amount" not in cal.roles:
        return
    sa_edge = cal.amount_clusters[cal.roles["setsu_amount"]]
    nos = []
    for pi in idxs:
        for ws in lines_of(pages[pi]):
            sa = [w for w in ws if is_num(w["text"]) and cal.role_of(w["x1"]) == "setsu_amount"]
            if sa:
                cand = [w for w in ws if tok_no(w) is not None and w["x1"] < sa[0]["x0"] - 2]
                if cand:
                    nos.append(cand[-1]["x0"])
    if nos:
        sc = cluster(nos, 9)
        sc.sort(key=lambda c: -len(c))
        main = sc[0]
        cal.setsu_no_band = (min(main) - 6, max(main) + 20)
        cal.name_right = cal.setsu_no_band[0] - 4


def parse_spread(pages, page_seq, kind, calL, calR, problems):
    """page_seq: [(page_idx, 'L'|'R'), ...] in document order for one kind."""
    kans = []
    cur = [None, None, None]
    queue = []          # hierarchy nodes in creation order, awaiting settled
    last_moku = None    # most recently consumed moku (setsu attach target)
    cur_setsu = None
    grand = None

    def am_by(cal, ws):
        out = {}
        for w in ws:
            if is_num(w["text"]):
                r = cal.role_of(w["x1"])
                if r:
                    out[r] = numval(w["text"])
        return out

    for pi, side in page_seq:
        pno = pi + 1
        for ws in lines_of(pages[pi]):
            txt = line_text(ws)
            if ("（款）" in txt or "（項）" in txt or "（目）" in txt
                    or re.fullmatch(r"-\d+-", txt.strip())):
                continue
            if side == "L":
                am = am_by(calL, ws)
                lead = [w for w in ws if tok_no(w) is not None]
                if lead and ("budget_total" in am or "budget_initial" in am):
                    tok = lead[0]
                    d = depth_of(calL, tok["x0"])
                    if d is None:
                        problems.append({"page": pno, "issue": "spread L row unknown depth", "text": txt[:50]})
                        continue
                    name = "".join(w["text"] for w in ws
                                   if tok["x1"] <= w["x0"] and not is_num(w["text"])
                                   and (calR.setsu_no_band is None or w["x0"] < 10 + (calL.depth_bands[-1] if calL.depth_bands else 0) + 260))
                    node = {"no": (tok_no(tok) if tok_no(tok) is not None else num_no(tok["text"])), "name": name, "page": pno,
                            "budget_yen": am.get("budget_total"), "settled_yen": None,
                            "carryover_yen": None, "unused_yen": None,
                            "collected_yen": None, "writeoff_yen": None,
                            "outstanding_yen": None}
                    if d == 0:
                        node["kous"] = []
                        kans.append(node)
                        cur = [node, None, None]
                    elif d == 1 and cur[0] is not None:
                        node["mokus"] = []
                        cur[0]["kous"].append(node)
                        cur[1], cur[2] = node, None
                    elif d == 2 and cur[1] is not None:
                        node["setsus"] = []
                        cur[1]["mokus"].append(node)
                        cur[2] = node
                    else:
                        problems.append({"page": pno, "issue": "spread L row without parent", "text": txt[:50]})
                        continue
                    queue.append(node)
                    continue
                frag = "".join(w["text"] for w in ws if not is_num(w["text"]))
                frag = re.sub(r"^-\d+-", "", frag).strip()
                if frag and not SKIP_NAME_PAT.match(frag):
                    tgt = cur[2] or cur[1] or cur[0]
                    if tgt is not None and not tgt["name"].endswith(frag):
                        tgt["name"] += frag
                continue
            # side == "R"
            am = am_by(calR, ws)
            nz = "".join(w["text"] for w in ws
                         if (calR.name_right is None or w["x0"] < calR.name_right)
                         and not is_num(w["text"]))
            if nz.replace(" ", "") in ("歳入合計", "歳出合計", "合計") and "settled" in am:
                grand = am.get("settled")
                continue
            if "setsu_amount" in am:
                cand = [w for w in ws if tok_no(w) is not None
                        and calR.setsu_no_band and calR.setsu_no_band[0] <= w["x0"] <= calR.setsu_no_band[1]]
                if cand:
                    no_tok = cand[-1]
                    name = "".join(w["text"] for w in ws
                                   if no_tok["x1"] <= w["x0"] and not is_num(w["text"])
                                   and w["x1"] < calR.amount_clusters[calR.roles["setsu_amount"]] - 40)
                    if last_moku is None:
                        problems.append({"page": pno, "issue": "spread setsu without consumed moku", "text": txt[:50]})
                        continue
                    s = {"no": (tok_no(no_tok) if tok_no(no_tok) is not None else num_no(no_tok["text"])), "name": name, "page": pno,
                         "budget_yen": am.get("setsu_amount"), "settled_yen": am.get("settled"),
                         "carryover_yen": am.get("carryover"), "unused_yen": am.get("unused"),
                         "collected_yen": am.get("collected"), "writeoff_yen": am.get("writeoff"),
                         "outstanding_yen": am.get("outstanding")}
                    last_moku["setsus"].append(s)
                    cur_setsu = s
                    continue
            if "settled" in am:
                if not queue:
                    # queue exhausted: this is the account grand-total line
                    # (its label sits on the facing L page)
                    if grand is None:
                        grand = am.get("settled")
                    continue
                node = queue.pop(0)
                node["settled_yen"] = am.get("settled")
                node["carryover_yen"] = am.get("carryover")
                node["unused_yen"] = am.get("unused")
                node["collected_yen"] = am.get("collected")
                node["writeoff_yen"] = am.get("writeoff")
                node["outstanding_yen"] = am.get("outstanding")
                if "setsus" in node:
                    last_moku = node
                cur_setsu = None
                continue
            frag_s = "".join(w["text"] for w in ws
                             if calR.setsu_no_band and calR.setsu_no_band[1] < w["x0"]
                             and (calR.amount_clusters and w["x1"] < calR.amount_clusters[calR.roles["setsu_amount"]] - 40)
                             and not is_num(w["text"]))
            if frag_s and cur_setsu is not None and not cur_setsu["name"].endswith(frag_s):
                cur_setsu["name"] += frag_s
    leftover = [n for n in queue]
    if leftover:
        problems.append({"page": None, "issue": f"spread: {len(leftover)} hierarchy rows never matched a settled line",
                         "text": ", ".join(n["name"] for n in leftover[:5])})
    return kans, grand
