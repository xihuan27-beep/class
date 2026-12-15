"""검수 파이프라인 본체. CLI와 웹 서버가 함께 쓴다."""
import datetime as dt
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import checklist, dates, report
from .engines import load_images, make_engine
from .guideline import COMPARE_SCHEMA, SAFETY_SCHEMA, compare_prompt, safety_prompt

DEFAULT_TONE = "신뢰·안정·책임감, 고객 중심, 사회적 가치. 과장·불안 조장·경쟁사 비방과 상충."
DEFAULT_CALENDAR = Path(__file__).resolve().parent.parent / "sensitive_dates.yaml"


class EngineSetupError(RuntimeError):
    pass


def run(job: dict, base: Path, engine_names=None, pdf=True, log=print) -> dict:
    """job 설정대로 검수하고 산출물 경로를 돌려준다. {'files': [Path], 'errors': int}"""
    rel = lambda p: str((base / p).resolve())

    engine_names = engine_names or job.get("engines", ["claude", "openai"])
    try:
        engines = [make_engine(n.strip(), job) for n in engine_names]
    except Exception as ex:
        raise EngineSetupError(
            f"엔진 준비 실패: {ex} → ANTHROPIC_API_KEY / OPENAI_API_KEY 설정을 확인하세요.") from ex
    compare_engine = engines[0]  # 시안·원고 비교는 첫 번째 엔진으로

    cal = job.get("sensitive_dates")
    calendar = dates.load_calendar(rel(cal) if cal else DEFAULT_CALENDAR)
    window = job.get("sensitive_window_days", 7)

    meta = {
        "brand": job.get("brand", ""),
        "campaign": job["campaign"],
        "date": str(job.get("date") or dt.date.today().isoformat()),
        "engine_labels": [en.label for en in engines],
        "compare_label": compare_engine.label,
    }
    out = Path(rel(job.get("output_dir", "out")))
    out.mkdir(parents=True, exist_ok=True)
    tone = job.get("brand_tone") or DEFAULT_TONE

    tasks, results = [], []
    for i, m in enumerate(job["materials"]):
        post_dates = [str(d) for d in m.get("post_dates", []) if d]
        facts = (m.get("facts") or "").strip()
        r = {
            "name": m["name"], "image": rel(m["image"]), "post_dates": post_dates,
            "model_name": m.get("model_name"), "checks": m.get("checks", {}),
            "facts_short": facts.splitlines()[0][:120] if facts else "",
            "safety": {}, "compare": None, "_thumb": str(out / f".thumb_{i}.png"),
        }
        near = dates.nearby(post_dates, calendar, window)
        r["nearby_dates"] = near
        imgs = load_images(r["image"])
        prompt = safety_prompt(meta["brand"], meta["campaign"], m["name"], post_dates, near, facts, tone)
        for en in engines:
            tasks.append((r, "safety", en, prompt, [imgs], SAFETY_SCHEMA))
        if m.get("proof"):
            groups = [load_images(r["image"], tiles=True), load_images(rel(m["proof"]), tiles=True)]
            tasks.append((r, "compare", compare_engine, compare_prompt(m["name"]), groups, COMPARE_SCHEMA))
        results.append(r)

    def work(t):
        r, kind, en, prompt, groups, schema = t
        log(f"{r['name']} / {'세이프티' if kind == 'safety' else '시안·원고 비교'} / {en.label} 요청")
        try:
            res = en.ask(prompt, groups, schema)
            log(f"{r['name']} / {en.label} 완료")
        except Exception as ex:  # 한 건이 실패해도 나머지는 계속, 리포트에 실패로 표시
            res = {"error": f"{type(ex).__name__}: {ex}"}
            log(f"! {r['name']} / {en.label} 실패: {res['error']}")
        return r, kind, en, res

    log(f"검수 시작: 소재 {len(results)}건, 엔진 {', '.join(meta['engine_labels'])}")
    with ThreadPoolExecutor(max_workers=job.get("parallel", 4)) as pool:
        for r, kind, en, res in pool.map(work, tasks):
            if kind == "safety":
                r["safety"][en.label] = res
            else:
                r["compare"] = res

    stamp = meta["date"].replace("-", "")[2:]
    stem = job.get("file_prefix") or f"{meta['brand']}_{meta['campaign']}"
    stem = "".join(ch if ch not in '/\\:*?"<>| ' else "_" for ch in stem)
    raw = out / f"{stem}_AI응답_{stamp}.json"
    raw.write_text(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in results],
                              ensure_ascii=False, indent=2), encoding="utf-8")
    html_path = out / f"{stem}_브랜드세이프티리포트_{stamp}.html"
    html_path.write_text(report.build_html(meta, results), encoding="utf-8")
    files = [raw, html_path]
    if pdf:
        log("PDF 생성 중")
        pdf_path = html_path.with_suffix(".pdf")
        report.write_pdf(html_path, pdf_path)
        files.append(pdf_path)
    xlsx = out / f"{stem}_체크리스트_{stamp}.xlsx"
    checklist.build(results, meta, job.get("reviewers", {}), xlsx)
    files.append(xlsx)
    for r in results:
        Path(r["_thumb"]).unlink(missing_ok=True)

    errors = sum(1 for r in results for s in [*r["safety"].values(), r["compare"] or {}] if "error" in s)
    return {"files": files, "errors": errors}
