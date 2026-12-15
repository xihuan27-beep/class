"""소재 체크리스트(XLSX). AI가 판단할 수 있는 칸만 미리 채우고, 사람 확인 칸은 비워 둔다."""
import re

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from PIL import Image

from .guideline import is_flagged

NAVY = PatternFill("solid", fgColor="2B3A4A")
BEIGE = PatternFill("solid", fgColor="F7F0DE")
GREY = PatternFill("solid", fgColor="F2F2F2")
YELLOW = PatternFill("solid", fgColor="FFF4C2")
STATUS = "이상없음,확인필요,이상있음,미확인"
SIGN = "확인완료,미확인"


def _ai_rows(r, engine_labels):
    """AI 결과에서 자동 판정 가능한 행: (항목, 상태, 비고)."""
    flagged, failed = [], []
    copyright_notes = []
    for lab in engine_labels:
        s = r["safety"].get(lab)
        if not s or "error" in s:
            failed.append(lab)
            continue
        for it in s["items"]:
            if is_flagged(it["risk"]):
                flagged.append(f"{lab}:{it['category']}({it['risk']})")
            if it["category"] == "저작권·초상권" and is_flagged(it["risk"]):
                copyright_notes.append(f"{lab}: {it['comment']}")
    if failed:
        safety = ("확인필요", "AI 검수 실패: " + ", ".join(failed))
    elif flagged:
        safety = ("확인필요", "리스크 항목: " + "; ".join(flagged))
    else:
        safety = ("이상없음", "전 카테고리 '낮음' 이하")

    c = r.get("compare")
    if not c:
        compare = ("미확인", "원고 교정본 미첨부")
        typo = ("미확인", "원고 비교 미실시 — 직접 확인")
    elif "error" in c:
        compare = ("확인필요", "비교 실패: " + c["error"][:80])
        typo = ("미확인", "원고 비교 실패 — 직접 확인")
    else:
        diffs = c["differences"]
        compare = ({"일치": "이상없음", "차이있음": "이상있음"}.get(c["verdict"], "확인필요"),
                   "비교대조 이상없음" if not diffs else f"차이 {len(diffs)}건 (리포트 참조)")
        typo = ("이상없음", "AI 대조 결과 오탈자 없음") if not diffs else (
            "이상있음", "; ".join(f"{d['location']}: {d['draft']}→{d['proof']}" for d in diffs)[:200])
    return safety, compare, typo, " / ".join(copyright_notes)[:250]


def build(results, meta, reviewers, path):
    wb = Workbook()
    wb.remove(wb.active)
    used = set()
    for r in results:
        name = re.sub(r"[\[\]:*?/\\]", "", r["name"])[:28] or "소재"
        while name in used:
            name += "_"
        used.add(name)
        ws = wb.create_sheet(name)
        ws.column_dimensions["A"].width = 20
        ws.column_dimensions["B"].width = 11
        ws.column_dimensions["C"].width = 38
        ws.column_dimensions["D"].width = 3

        ws["A1"] = "소재 체크리스트"
        ws["A1"].font = Font(bold=True, color="FFFFFF", size=12)
        for col in "ABC":
            ws[f"{col}1"].fill = NAVY
        ws["A2"] = f"{meta['brand']} {meta['campaign']} — {r['name']}"
        ws["A3"] = meta["date"]
        ws["A3"].font = Font(bold=True, color="7A5C00")
        for i, h in enumerate(["체크리스트", "이상유무", "비고"]):
            cell = ws.cell(row=4, column=1 + i, value=h)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = NAVY

        safety, compare, typo, cr_note = _ai_rows(r, meta["engine_labels"])
        model = r.get("model_name")
        overrides = r.get("checks", {})  # job 파일에서 사람이 직접 채운 값
        rows = [
            ("그룹 폴리시", "미확인", ""),
            *([(f"모델 ({model})", "미확인", "")] if model else []),
            ("모델 (초상권)", "미확인", cr_note),
            ("모델 (저작권)", "미확인", r.get("facts_short", "")),
            ("고유명사", "미확인", "AI 리포트 '오인·오해 소지' 의견 참고"),
            ("오탈자", *typo),
            ("AI 세이프티 리포트", *safety),
            ("최종시안, 원고", *compare),
        ]
        dv = DataValidation(type="list", formula1=f'"{STATUS}"', allow_blank=True)
        sv = DataValidation(type="list", formula1=f'"{SIGN}"', allow_blank=True)
        ws.add_data_validation(dv)
        ws.add_data_validation(sv)

        row = 5
        for item, status, note in rows:
            if item in overrides:
                ov = overrides[item]
                status, note = (ov.get("status", status), ov.get("note", note)) if isinstance(ov, dict) else (ov, note)
            ws.cell(row=row, column=1, value=item).fill = GREY
            st = ws.cell(row=row, column=2, value=status)
            ws.cell(row=row, column=3, value=note or "-")
            if status != "이상없음":
                st.fill = YELLOW
            dv.add(st)
            row += 1
        for role in ("실무", "검수자", "팀장"):
            who = reviewers.get(role, "")
            ws.cell(row=row, column=1, value=f"{role} 확인").fill = BEIGE
            st = ws.cell(row=row, column=2, value="미확인")  # 사람이 직접 바꿔야 함
            st.font = Font(color="C0392B")
            st.fill = BEIGE
            ws.cell(row=row, column=3, value=f"{who} 확인" if who else "").fill = BEIGE
            sv.add(st)
            row += 1
        for rr in ws.iter_rows(min_row=5, max_row=row - 1, max_col=3):
            for cell in rr:
                cell.alignment = Alignment(wrap_text=True, vertical="center")

        # 소재 이미지 첨부
        img = Image.open(r["image"]).convert("RGB")
        img.thumbnail((420, 620))
        tmp = r["_thumb"]
        img.save(tmp, "PNG")
        ws.add_image(XLImage(tmp), "E1")
    wb.save(path)
