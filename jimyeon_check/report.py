"""브랜드 세이프티 AI 리포트: HTML 생성 → Chromium으로 PDF 출력."""
import html
import os
from pathlib import Path

from .guideline import is_flagged, risk_rank

CSS = """
@page { size: 297mm 167mm; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; font-family: 'Pretendard', 'Apple SD Gothic Neo', 'Noto Sans KR', 'Malgun Gothic', 'WenQuanYi Zen Hei', sans-serif; color: #1d1d1f; }
.page { width: 297mm; height: 167mm; padding: 11mm 13mm 9mm; page-break-after: always; position: relative; overflow: hidden; }
.page:last-child { page-break-after: auto; }
.foot { position: absolute; left: 13mm; right: 13mm; bottom: 4mm; font-size: 6.5pt; color: #8a8a8e; display: flex; justify-content: space-between; }
h1 { font-size: 26pt; margin: 0 0 4mm; }
h2 { font-size: 13pt; margin: 0 0 1mm; }
.sub { font-size: 10pt; color: #0067ac; font-weight: 700; margin-bottom: 4mm; }
.cover { display: flex; flex-direction: column; justify-content: center; background: #f4f6f9; }
.cover .meta { font-size: 11pt; color: #555; line-height: 1.8; }
.row { display: flex; gap: 7mm; height: 125mm; }
.thumb { flex: 0 0 62mm; display: flex; align-items: flex-start; justify-content: center; }
.thumb img { max-width: 62mm; max-height: 125mm; object-fit: contain; border: 1px solid #ddd; }
table { border-collapse: collapse; width: 100%; font-size: 7.6pt; }
th { background: #2b3a4a; color: #fff; padding: 1.8mm; font-weight: 600; white-space: nowrap; }
td { border-bottom: 1px solid #e3e3e6; padding: 1.6mm 2mm; vertical-align: middle; line-height: 1.45; }
td.cat { width: 25mm; font-weight: 600; text-align: center; }
td.risk { width: 20mm; white-space: nowrap; text-align: center; font-weight: 700; }
tr.flag td { background: #fff4c2; }
tr.flag td.risk { color: #c0392b; }
.summary td, .summary th { font-size: 8.5pt; text-align: center; }
.cols { column-count: 3; column-gap: 7mm; font-size: 7.2pt; line-height: 1.5; height: 128mm; column-fill: auto; }
.cols h3 { font-size: 8.4pt; margin: 0 0 1mm; break-after: avoid; }
.cols h4 { font-size: 7.6pt; margin: 1.5mm 0 0.5mm; break-after: avoid; }
.cols ul { margin: 0 0 1mm; padding-left: 4mm; }
.st { font-size: 6.5pt; padding: 0 1.2mm; border-radius: 2mm; margin-left: 1mm; }
.st-동일 { background: #e3f2e6; color: #1e7b34; } .st-차이 { background: #fde2e1; color: #c0392b; } .st-확인필요 { background: #fff4c2; color: #9a6b00; }
.diff { background: #fde2e1; }
.verdict { font-weight: 700; }
.err { color: #c0392b; font-size: 10pt; }
"""

e = lambda s: html.escape(str(s))


def _uri(p):
    return Path(p).resolve().as_uri()


def _foot(meta, n):
    return f'<div class="foot"><span>{e(meta["brand"])} · {e(meta["campaign"])} · AI 검수 결과는 담당자 확인을 거친 참고 자료입니다</span><span>{n}</span></div>'


def build_html(meta, results):
    pages = []
    n = 0

    def page(body, cls=""):
        nonlocal n
        n += 1
        pages.append(f'<section class="page {cls}">{body}{_foot(meta, n)}</section>')

    # 표지
    mats = "<br>".join(f"{i}. {e(r['name'])}" for i, r in enumerate(results, 1))
    page(f"""<div style="font-size:12pt;color:#0067ac;font-weight:700">{e(meta['brand'])}</div>
<h1>{e(meta['campaign'])}<br>브랜드 세이프티 리포트</h1>
<div class="meta">작성일 {e(meta['date'])}<br>검수 엔진: {e(', '.join(meta['engine_labels']))}<br><br>{mats}</div>""", "cover")

    # 요약
    head = "".join(f"<th>{e(l)}</th>" for l in meta["engine_labels"])
    rows = ""
    for r in results:
        cells = ""
        for lab in meta["engine_labels"]:
            s = r["safety"].get(lab)
            if not s or "error" in s:
                cells += '<td class="err">실패</td>'
                continue
            top = max(s["items"], key=lambda it: risk_rank(it["risk"]))
            flags = [it["category"] for it in s["items"] if is_flagged(it["risk"])]
            cells += f'<td>{"⚠ " + e(", ".join(flags)) if flags else "이슈 없음"}<br><small>최고 {e(top["risk"])}</small></td>'
        cmp_ = r.get("compare")
        cmp_cell = "-" if not cmp_ else ('<span class="err">실패</span>' if "error" in cmp_ else e(cmp_["verdict"]))
        rows += f"<tr><td>{e(r['name'])}</td><td>{e(', '.join(r['post_dates']) or '미정')}</td>{cells}<td>{cmp_cell}</td></tr>"
    page(f"""<h2>검수 요약</h2><div class="sub">7개 카테고리 리스크 '중간' 이상 항목과 시안·원고 비교 판정</div>
<table class="summary"><tr><th>소재</th><th>게시 예정일</th>{head}<th>시안·원고 비교</th></tr>{rows}</table>""")

    circled = "①②③④⑤⑥⑦⑧⑨⑩"
    for i, r in enumerate(results):
        mark = circled[i] if i < len(circled) else f"({i+1})"
        for lab in meta["engine_labels"]:
            s = r["safety"].get(lab)
            title = f"<h2>{e(lab)} 세이프티 검수 이슈 요소 필터링</h2><div class='sub'>{mark} {e(r['name'])}</div>"
            if not s or "error" in s:
                page(title + f'<p class="err">검수 실패: {e((s or {}).get("error", "결과 없음"))}</p>')
                continue
            trs = "".join(
                f'<tr class="{"flag" if is_flagged(it["risk"]) else ""}"><td class="cat">{e(it["category"])}</td>'
                f'<td class="risk">{e(it["risk"])}</td><td>{e(it["comment"])}</td></tr>'
                for it in s["items"])
            page(title + f"""<div class="row"><div class="thumb"><img src="{_uri(r['image'])}"></div>
<div style="flex:1"><table><tr><th>카테고리</th><th>리스크 수준</th><th>검토 / 의견</th></tr>{trs}</table>
<p style="font-size:7.6pt;margin-top:2mm"><b>종합</b> {e(s['overall'])}</p></div></div>""")

        c = r.get("compare")
        if c:
            title = f"<h2>{e(r['name'])} 시안과 원고 비교 AI 리포트</h2><div class='sub'>{e(meta['compare_label'])} 검수</div>"
            if "error" in c:
                page(title + f'<p class="err">비교 실패: {e(c["error"])}</p>')
                continue
            body = ""
            for sec in c["sections"]:
                body += f"<h3>{e(sec['title'])}</h3>"
                for g in sec["groups"]:
                    body += f'<h4>○ {e(g["heading"])}<span class="st st-{e(g["status"])}">{e(g["status"])}</span></h4><ul>'
                    body += "".join(f"<li>{e(l)}</li>" for l in g["lines"]) + "</ul>"
            if c["differences"]:
                body += "<h3>발견된 차이</h3><ul>" + "".join(
                    f'<li class="diff">[{e(d["location"])}] 시안 「{e(d["draft"])}」 ↔ 원고 「{e(d["proof"])}」 — {e(d["note"])}</li>'
                    for d in c["differences"]) + "</ul>"
            body += f'<h3>최종 검수 결과</h3><p class="verdict">{e(c["verdict_text"])}</p><ul>' + "".join(
                f"<li>{e(s['label'])}: <b>{e(s['result'])}</b></li>" for s in c["summary"]) + "</ul>"
            page(title + f'<div class="cols">{body}</div>')

    return f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style></head><body>{"".join(pages)}</body></html>'


def write_pdf(html_path: Path, pdf_path: Path):
    from playwright.sync_api import sync_playwright

    exe = os.environ.get("PW_CHROMIUM_PATH")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        pg = browser.new_page()
        pg.goto(html_path.resolve().as_uri())
        pg.wait_for_load_state("networkidle")
        pg.pdf(path=str(pdf_path), prefer_css_page_size=True, print_background=True)
        browser.close()
