"""사용법: python -m jimyeon_check job.yaml [--engines claude,openai] [--no-pdf]"""
import argparse
import datetime as dt
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from . import checklist, dates, report
from .engines import load_images, make_engine
from .guideline import COMPARE_SCHEMA, SAFETY_SCHEMA, compare_prompt, safety_prompt

DEFAULT_TONE = "신뢰·안정·책임감, 고객 중심, 사회적 가치. 과장·불안 조장·경쟁사 비방과 상충."


def main(argv=None):
    ap = argparse.ArgumentParser(prog="jimyeon_check", description="지면 소재 브랜드 세이프티 검수 자동화")
    ap.add_argument("job", help="작업 설정 YAML")
    ap.add_argument("--engines", help="쉼표 구분: claude,openai (모의 실행: mock-claude,mock-openai)")
    ap.add_argument("--no-pdf", action="store_true", help="PDF 대신 HTML만 생성")
    args = ap.parse_args(argv)

    job_path = Path(args.job).resolve()
    base = job_path.parent
    job = yaml.safe_load(job_path.read_text(encoding="utf-8"))
    rel = lambda p: str((base / p).resolve())

    engine_names = args.engines.split(",") if args.engines else job.get("engines", ["claude", "openai"])
    try:
        engines = [make_engine(n.strip(), job) for n in engine_names]
    except Exception as ex:
        sys.exit(f"엔진 준비 실패: {ex}\n→ ANTHROPIC_API_KEY / OPENAI_API_KEY 설정을 확인하세요. (API 없이 흐름만 보려면 --engines mock-claude,mock-openai)")
    compare_engine = engines[0]  # 시안·원고 비교는 첫 번째 엔진으로

    cal_path = rel(job.get("sensitive_dates", Path(__file__).parent.parent / "sensitive_dates.yaml"))
    calendar = dates.load_calendar(cal_path)
    window = job.get("sensitive_window_days", 7)

    meta = {
        "brand": job.get("brand", ""),
        "campaign": job["campaign"],
        "date": str(job.get("date", dt.date.today().isoformat())),
        "engine_labels": [en.label for en in engines],
        "compare_label": compare_engine.label,
    }
    out = Path(rel(job.get("output_dir", "out")))
    out.mkdir(parents=True, exist_ok=True)
    tone = job.get("brand_tone", DEFAULT_TONE)

    # 소재 × 엔진 작업을 병렬로 실행
    tasks, results = [], []
    for i, m in enumerate(job["materials"]):
        post_dates = [str(d) for d in m.get("post_dates", [])]
        r = {
            "name": m["name"], "image": rel(m["image"]), "post_dates": post_dates,
            "model_name": m.get("model_name"), "checks": m.get("checks", {}),
            "facts_short": (m.get("facts") or "").strip().splitlines()[0][:120] if m.get("facts") else "",
            "safety": {}, "compare": None, "_thumb": str(out / f".thumb_{i}.png"),
        }
        near = dates.nearby(post_dates, calendar, window)
        r["nearby_dates"] = near
        imgs = load_images(r["image"])
        prompt = safety_prompt(meta["brand"], meta["campaign"], m["name"], post_dates, near, m.get("facts"), tone)
        for en in engines:
            tasks.append((r, "safety", en, prompt, [imgs], SAFETY_SCHEMA))
        if m.get("proof"):
            groups = [load_images(r["image"], tiles=True), load_images(rel(m["proof"]), tiles=True)]
            tasks.append((r, "compare", compare_engine, compare_prompt(m["name"]), groups, COMPARE_SCHEMA))
        results.append(r)

    def run(t):
        r, kind, en, prompt, groups, schema = t
        print(f"  · {r['name']} / {'세이프티' if kind == 'safety' else '시안·원고 비교'} / {en.label} ...", flush=True)
        try:
            res = en.ask(prompt, groups, schema)
        except Exception as ex:  # 한 건이 실패해도 나머지는 계속, 리포트에 실패로 표시
            res = {"error": f"{type(ex).__name__}: {ex}"}
            print(f"    ! 실패: {res['error']}", file=sys.stderr)
        return r, kind, en, res

    print(f"검수 시작: 소재 {len(results)}건, 엔진 {', '.join(meta['engine_labels'])}")
    with ThreadPoolExecutor(max_workers=job.get("parallel", 4)) as pool:
        for r, kind, en, res in pool.map(run, tasks):
            if kind == "safety":
                r["safety"][en.label] = res
            else:
                r["compare"] = res

    stamp = meta["date"].replace("-", "")[2:]
    stem = job.get("file_prefix", f"{meta['brand']}_{meta['campaign']}").replace("/", "_").replace(" ", "_")
    raw = out / f"{stem}_AI응답_{stamp}.json"
    raw.write_text(json.dumps([{k: v for k, v in r.items() if not k.startswith("_")} for r in results],
                              ensure_ascii=False, indent=2), encoding="utf-8")

    html_path = out / f"{stem}_브랜드세이프티리포트_{stamp}.html"
    html_path.write_text(report.build_html(meta, results), encoding="utf-8")
    made = [raw, html_path]
    if not args.no_pdf:
        pdf = html_path.with_suffix(".pdf")
        report.write_pdf(html_path, pdf)
        made.append(pdf)

    xlsx = out / f"{stem}_체크리스트_{stamp}.xlsx"
    checklist.build(results, meta, job.get("reviewers", {}), xlsx)
    made.append(xlsx)
    for r in results:
        Path(r["_thumb"]).unlink(missing_ok=True)

    print("\n완료:")
    for p in made:
        print(f"  {p}")
    errors = sum(1 for r in results for s in [*r["safety"].values(), r["compare"] or {}] if "error" in s)
    if errors:
        print(f"\n⚠ AI 호출 {errors}건 실패 — 리포트에 '실패'로 표시됨. 재실행하거나 수동 검수하세요.")
    print("※ 체크리스트의 실무·검수자·팀장 확인과 '미확인' 항목은 사람이 직접 채워야 합니다.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
