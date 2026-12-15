"""사용법: python -m jimyeon_check job.yaml [--engines claude,openai] [--no-pdf]"""
import argparse
import sys
from pathlib import Path

import yaml

from .pipeline import EngineSetupError, run


def main(argv=None):
    ap = argparse.ArgumentParser(prog="jimyeon_check", description="지면 소재 브랜드 세이프티 검수 자동화")
    ap.add_argument("job", help="작업 설정 YAML")
    ap.add_argument("--engines", help="쉼표 구분: claude,openai (모의 실행: mock-claude,mock-openai)")
    ap.add_argument("--no-pdf", action="store_true", help="PDF 대신 HTML만 생성")
    args = ap.parse_args(argv)

    job_path = Path(args.job).resolve()
    job = yaml.safe_load(job_path.read_text(encoding="utf-8"))
    try:
        res = run(job, job_path.parent, args.engines.split(",") if args.engines else None,
                  pdf=not args.no_pdf, log=lambda m: print("  · " + m, flush=True))
    except EngineSetupError as ex:
        sys.exit(f"{ex}\n(API 없이 흐름만 보려면 --engines mock-claude,mock-openai)")

    print("\n완료:")
    for p in res["files"]:
        print(f"  {p}")
    if res["errors"]:
        print(f"\n⚠ AI 호출 {res['errors']}건 실패 — 리포트에 '실패'로 표시됨. 재실행하거나 수동 검수하세요.")
    print("※ 체크리스트의 실무·검수자·팀장 확인과 '미확인' 항목은 사람이 직접 채워야 합니다.")
    return 1 if res["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
