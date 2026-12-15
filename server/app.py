"""팀 공용 지면 검수 웹 서버.

팀원은 브라우저에서 소재·원고를 올리고 PDF 리포트와 체크리스트를 내려받는다.
API 키는 서버 환경 변수에만 있다.

환경 변수
  TEAM_USERS        "아이디:비밀번호,아이디:비밀번호" (필수, 아이디는 영문)
  ANTHROPIC_API_KEY / OPENAI_API_KEY / OPENAI_MODEL
  ENGINES           화면에 보일 엔진 (기본 "claude,openai", 시연용 "mock-claude,mock-openai")
  DATA_DIR          작업 저장 위치 (기본 ./data)
  RETENTION_DAYS    작업 보관 일수 (기본 30, 지나면 업로드·결과 삭제)
  JOB_WORKERS       동시에 돌릴 작업 수 (기본 2)
"""
import datetime as dt
import html
import json
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from PIL import Image

from jimyeon_check.pipeline import run

DATA = Path(os.environ.get("DATA_DIR", "data")).resolve()
JOBS = DATA / "jobs"
JOBS.mkdir(parents=True, exist_ok=True)
RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "30"))
ENGINES = [e.strip() for e in os.environ.get("ENGINES", "claude,openai").split(",") if e.strip()]
ENGINE_LABEL = {"claude": "클로드", "openai": "챗GPT", "mock-claude": "클로드(모의)", "mock-openai": "챗GPT(모의)"}
MAX_UPLOAD = 30 * 1024 * 1024
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}

USERS = {}
for pair in os.environ.get("TEAM_USERS", "").split(","):
    if ":" in pair:
        u, p = pair.split(":", 1)
        USERS[u.strip()] = p.strip()

app = FastAPI(title="지면 검수", docs_url=None, redoc_url=None)
security = HTTPBasic(realm="jimyeon")
pool = ThreadPoolExecutor(max_workers=int(os.environ.get("JOB_WORKERS", "2")))
lock = threading.RLock()  # 상태 파일 읽기-수정-쓰기 전체를 보호
e = lambda s: html.escape(str(s))


def user(cred: HTTPBasicCredentials = Depends(security)) -> str:
    expected = USERS.get(cred.username)
    if not expected or not secrets.compare_digest(cred.password.encode(), expected.encode()):
        raise HTTPException(401, "로그인이 필요합니다", headers={"WWW-Authenticate": 'Basic realm="jimyeon"'})
    return cred.username


# ---------- 작업 상태 (디스크에 저장해 재시작에도 남게) ----------

def _status_path(jid):
    return JOBS / jid / "status.json"


def load_status(jid):
    if not re.fullmatch(r"\d{6}-\d{6}-[0-9a-f]{6}", jid):
        raise HTTPException(404, "작업을 찾을 수 없습니다")
    p = _status_path(jid)
    if not p.exists():
        raise HTTPException(404, "작업을 찾을 수 없습니다")
    return json.loads(p.read_text(encoding="utf-8"))


def save_status(jid, st):
    with lock:
        tmp = _status_path(jid).with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_status_path(jid))


def update(jid, **kw):
    with lock:
        st = load_status(jid)
        st.update(kw)
        save_status(jid, st)


def append_log(jid, msg):
    with lock:
        st = load_status(jid)
        st["log"].append(f"{dt.datetime.now():%H:%M:%S} {msg}")
        save_status(jid, st)


def cleanup():
    cutoff = time.time() - RETENTION_DAYS * 86400
    for d in JOBS.iterdir():
        if d.is_dir() and d.stat().st_mtime < cutoff:
            shutil.rmtree(d, ignore_errors=True)


@app.on_event("startup")
def on_start():
    cleanup()
    for d in JOBS.iterdir():  # 서버 재시작으로 끊긴 작업 표시
        p = d / "status.json"
        if p.exists():
            st = json.loads(p.read_text(encoding="utf-8"))
            if st["status"] in ("대기", "진행 중"):
                st["status"] = "중단됨"
                st["log"].append("서버 재시작으로 중단됨 — 다시 제출하세요.")
                save_status(d.name, st)


def execute(jid):
    base = JOBS / jid
    update(jid, status="진행 중")
    try:
        job = yaml.safe_load((base / "job.yaml").read_text(encoding="utf-8"))
        res = run(job, base, log=lambda m: append_log(jid, m))
        update(jid, status="완료" if not res["errors"] else "완료(일부 실패)",
               files=[p.name for p in res["files"]], errors=res["errors"],
               finished=dt.datetime.now().isoformat(timespec="seconds"))
    except Exception as ex:
        append_log(jid, f"! 오류: {type(ex).__name__}: {ex}")
        update(jid, status="실패")


# ---------- 화면 ----------

CSS = """
body{font-family:-apple-system,'Apple SD Gothic Neo','Noto Sans KR','Malgun Gothic',sans-serif;max-width:920px;margin:24px auto;padding:0 16px;color:#1d1d1f}
h1{font-size:22px} h2{font-size:17px;margin-top:28px} label{display:block;font-size:13px;font-weight:600;margin:10px 0 4px}
input[type=text],input[type=date],textarea{width:100%;padding:7px;border:1px solid #ccc;border-radius:6px;box-sizing:border-box;font:inherit}
textarea{height:60px} .grid{display:grid;grid-template-columns:1fr 1fr;gap:0 14px} .grid3{display:grid;grid-template-columns:1fr 1fr 1fr;gap:0 14px}
fieldset{border:1px solid #dde;border-radius:8px;margin:14px 0;padding:6px 14px 14px} legend{font-weight:700}
button{background:#0067ac;color:#fff;border:0;border-radius:6px;padding:9px 16px;font-size:14px;cursor:pointer} button.sec{background:#e8eef5;color:#0067ac}
table{border-collapse:collapse;width:100%;font-size:13px} td,th{border-bottom:1px solid #eee;padding:6px;text-align:left}
.hint{font-size:12px;color:#777} .log{background:#f6f7f9;padding:10px;font-size:12px;white-space:pre-wrap;border-radius:6px}
.ok{color:#1e7b34} .bad{color:#c0392b} a{color:#0067ac}
"""


def page(title, body, refresh=False):
    meta = '<meta http-equiv="refresh" content="3">' if refresh else ""
    return HTMLResponse(f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">{meta}<title>{e(title)}</title>'
                        f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style></head><body>{body}</body></html>')


MATERIAL_BLOCK = """<fieldset class="mat"><legend>소재 {n}</legend>
<label>소재명 *</label><input type="text" name="name_{i}" required placeholder="예: 그룹 브랜드 지면">
<div class="grid"><div><label>최종 소재 이미지 *</label><input type="file" name="image_{i}" accept="image/*" required></div>
<div><label>원고 교정본 촬영본 <span class="hint">(없으면 비교 생략)</span></label><input type="file" name="proof_{i}" accept="image/*"></div></div>
<div class="grid3"><div><label>게시 시작일 *</label><input type="date" name="start_{i}" required></div>
<div><label>게시 종료일</label><input type="date" name="end_{i}"></div>
<div><label>모델명 <span class="hint">(기용 시)</span></label><input type="text" name="model_{i}"></div></div>
<label>사실관계 메모 <span class="hint">— 이미지로는 알 수 없는 정보: 생성형 AI 사용 여부, 로고·이미지 사용 권한 등</span></label>
<textarea name="facts_{i}"></textarea></fieldset>"""


@app.get("/", response_class=HTMLResponse)
def home(who: str = Depends(user)):
    engines = "".join(f'<label style="display:inline;font-weight:400;margin-right:14px"><input type="checkbox" name="engines" value="{en}" checked> {ENGINE_LABEL.get(en, en)}</label>'
                      for en in ENGINES)
    rows = ""
    jobs = sorted((d for d in JOBS.iterdir() if (d / "status.json").exists()), key=lambda d: d.stat().st_mtime, reverse=True)
    for d in jobs[:30]:
        st = json.loads((d / "status.json").read_text(encoding="utf-8"))
        cls = "ok" if st["status"] == "완료" else ("bad" if "실패" in st["status"] or st["status"] == "중단됨" else "")
        rows += f'<tr><td><a href="/jobs/{d.name}">{e(st["campaign"])}</a></td><td>{e(st["user"])}</td><td>{e(st["created"][:16].replace("T", " "))}</td><td class="{cls}">{e(st["status"])}</td></tr>'
    block = MATERIAL_BLOCK.format(n=1, i=0)
    return page("지면 검수", f"""<h1>지면 검수 자동화</h1><p class="hint">{e(who)} 님 · 결과물은 {RETENTION_DAYS}일 후 자동 삭제됩니다.</p>
<form method="post" action="/jobs" enctype="multipart/form-data">
<div class="grid"><div><label>브랜드 *</label><input type="text" name="brand" value="우리금융그룹" required></div>
<div><label>캠페인명 *</label><input type="text" name="campaign" required placeholder="예: 12월 OOO 편"></div></div>
<label>검수 엔진</label>{engines}
<div class="grid3"><div><label>실무</label><input type="text" name="r_실무" placeholder="홍길동 사원"></div>
<div><label>검수자</label><input type="text" name="r_검수자"></div><div><label>팀장</label><input type="text" name="r_팀장"></div></div>
<div id="mats">{block}</div>
<button type="button" class="sec" onclick="addMat()">+ 소재 추가</button> <button type="submit">검수 시작</button>
</form>
<h2>최근 작업</h2><table><tr><th>캠페인</th><th>요청자</th><th>시각</th><th>상태</th></tr>{rows or '<tr><td colspan=4 class=hint>아직 없음</td></tr>'}</table>
<script>
const tpl = {json.dumps(MATERIAL_BLOCK)};
function addMat(){{const n=document.querySelectorAll('.mat').length;document.getElementById('mats').insertAdjacentHTML('beforeend',tpl.replaceAll('{{n}}',n+1).replaceAll('{{i}}',n));}}
</script>""")


async def _save_upload(f, dest: Path):
    ext = Path(f.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, f"이미지 파일만 올릴 수 있습니다: {f.filename}")
    data = await f.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, f"파일이 너무 큽니다(30MB 초과): {f.filename}")
    path = dest.with_suffix(ext)
    path.write_bytes(data)
    try:
        with Image.open(path) as im:
            im.verify()
    except Exception:
        path.unlink(missing_ok=True)
        raise HTTPException(400, f"이미지를 열 수 없습니다: {f.filename}")
    return path


@app.post("/jobs")
async def create_job(request: Request, who: str = Depends(user)):
    form = await request.form()
    engines = [en for en in form.getlist("engines") if en in ENGINES]
    if not engines:
        raise HTTPException(400, "검수 엔진을 하나 이상 선택하세요")
    jid = dt.datetime.now().strftime("%y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    base = JOBS / jid
    up = base / "uploads"
    up.mkdir(parents=True)
    try:
        materials = []
        i = 0
        while f"name_{i}" in form:
            img = form.get(f"image_{i}")
            if not getattr(img, "filename", ""):
                raise HTTPException(400, f"소재 {i + 1}: 최종 소재 이미지가 필요합니다")
            m = {"name": str(form[f"name_{i}"]).strip(),
                 "image": str((await _save_upload(img, up / f"m{i}_material")).relative_to(base))}
            proof = form.get(f"proof_{i}")
            if getattr(proof, "filename", ""):
                m["proof"] = str((await _save_upload(proof, up / f"m{i}_proof")).relative_to(base))
            m["post_dates"] = [d for d in (form.get(f"start_{i}"), form.get(f"end_{i}")) if d]
            if form.get(f"model_{i}"):
                m["model_name"] = str(form[f"model_{i}"]).strip()
            if form.get(f"facts_{i}"):
                m["facts"] = str(form[f"facts_{i}"])
            materials.append(m)
            i += 1
        if not materials:
            raise HTTPException(400, "소재가 없습니다")
    except Exception:
        shutil.rmtree(base, ignore_errors=True)
        raise

    job = {
        "brand": str(form.get("brand", "")).strip(),
        "campaign": str(form.get("campaign", "")).strip(),
        "date": dt.date.today().isoformat(),
        "engines": engines,
        "output_dir": "out",
        "reviewers": {k: str(form.get(f"r_{k}", "")).strip() for k in ("실무", "검수자", "팀장") if form.get(f"r_{k}")},
        "materials": materials,
    }
    (base / "job.yaml").write_text(yaml.safe_dump(job, allow_unicode=True, sort_keys=False), encoding="utf-8")
    save_status(jid, {"status": "대기", "user": who, "campaign": f"{job['brand']} {job['campaign']}",
                      "created": dt.datetime.now().isoformat(timespec="seconds"), "log": [], "files": [], "errors": 0})
    pool.submit(execute, jid)
    return RedirectResponse(f"/jobs/{jid}", status_code=303)


@app.get("/jobs/{jid}", response_class=HTMLResponse)
def job_page(jid: str, who: str = Depends(user)):
    st = load_status(jid)
    running = st["status"] in ("대기", "진행 중")
    links = "".join(f'<li><a href="/jobs/{jid}/files/{e(f)}">{e(f)}</a></li>'
                    for f in st["files"] if not f.endswith(".html"))
    warn = ""
    if st.get("errors"):
        warn = f'<p class="bad">⚠ AI 호출 {st["errors"]}건 실패 — 리포트에 \'실패\'로 표시되어 있습니다. 그대로 송부하지 말고 다시 돌리거나 수동 검수하세요.</p>'
    done = "" if running else '<p class="hint">※ 체크리스트의 실무·검수자·팀장 확인과 \'미확인\' 항목은 직접 확인 후 채워야 합니다.</p>'
    return page(st["campaign"], f"""<p><a href="/">← 처음으로</a></p><h1>{e(st['campaign'])}</h1>
<p>상태: <b>{e(st['status'])}</b> · 요청자 {e(st['user'])} · {e(st['created'].replace('T', ' '))}</p>
{warn}{f'<h2>결과물</h2><ul>{links}</ul>' if links else ''}{done}
<h2>진행 기록</h2><div class="log">{e(chr(10).join(st['log'])) or '대기 중…'}</div>""", refresh=running)


@app.get("/jobs/{jid}/files/{name}")
def download(jid: str, name: str, who: str = Depends(user)):
    st = load_status(jid)
    if name not in st["files"]:
        raise HTTPException(404)
    path = (JOBS / jid / "out" / name).resolve()
    if not path.is_relative_to(JOBS.resolve()) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, filename=name)


@app.get("/healthz")
def health():
    return {"ok": True}
