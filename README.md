# 지면 검수 자동화 (jimyeon_check)

지면 소재 검수 때마다 손으로 하던 작업을 자동화합니다. 팀원은 **웹 화면**에서 소재를 올리고 결과를 내려받고, 혼자 쓸 때는 **명령어**로도 돌릴 수 있습니다.

| 수동 프로세스 | 자동화 |
|---|---|
| 클로드·챗GPT에 가이드라인 이미지 + 소재 + 이전 리포트를 각각 올리고 요청 | 두 엔진 API를 병렬로 호출, 7개 카테고리 JSON으로 받음 |
| 추모·민감일 날짜를 소재마다 직접 바꿔 넣기 | `post_dates` + `sensitive_dates.yaml` 캘린더로 ±7일 자동 대조 |
| 리스크 답변에 색인 표시 | '중간' 이상 행 자동 하이라이트 |
| 시안·원고 비교를 AI에 요청 → 캡처 → 리포트에 붙이기 | 원고 촬영본 대조(부분 확대 크롭 포함) 결과를 리포트 마지막 장에 자동 배치 |
| PDF 리포트 편집 | HTML → PDF 자동 생성 |
| 엑셀 체크리스트에 소재 이미지 붙이고 항목 채우기 | 이미지 첨부 + AI가 판단 가능한 칸(오탈자, AI 세이프티 리포트, 최종시안·원고) 자동 기입 |

**자동화하지 않는 것(의도적으로):** 실무·검수자·팀장 확인, 그룹 폴리시, 모델 초상권·저작권, 고유명사.
이 칸은 `미확인`으로 남고, 사람이 확인 후 바꿔야 합니다. AI 결과는 참고 의견이지 승인 근거가 아닙니다.

## 팀 서버로 운영

팀원은 브라우저로 접속해 소재·원고 촬영본·게시 기간·사실관계 메모를 입력하고 **검수 시작**을 누르면,
1~3분 뒤 같은 화면에서 PDF 리포트와 체크리스트를 내려받습니다. API 키는 서버에만 있고 팀원에게 노출되지 않습니다.

```bash
cp .env.example .env        # 팀원 계정, API 키 입력
docker build -t jimyeon .
docker run -d --name jimyeon -p 8000:8000 --env-file .env -v jimyeon-data:/data jimyeon
```

- 로그인: `.env`의 `TEAM_USERS`(아이디:비밀번호). 요청자 이름이 작업 기록에 남습니다.
- 업로드와 결과물은 `RETENTION_DAYS`(기본 30일) 후 자동 삭제됩니다.
- **반드시 HTTPS 뒤에 두세요.** 기본 인증은 암호화 없이 비밀번호를 보내므로, 사내망 또는 HTTPS 리버스 프록시(클라우드 로드밸런서 등) 뒤에서만 운영합니다.
- 시연용: `ENGINES=mock-claude,mock-openai`로 띄우면 API 없이 화면 흐름을 볼 수 있습니다.

## 명령어로 실행 — 설치 (최초 1회)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

API 키:

```bash
export ANTHROPIC_API_KEY=...   # 클로드
export OPENAI_API_KEY=...      # 챗GPT
export OPENAI_MODEL=gpt-5      # 선택: 사용할 OpenAI 모델
```

## 사용

1. `examples/job.yaml`을 복사해 캠페인명, 소재 이미지, 원고 촬영본, **실제 게시 예정일**, 사실관계 메모(생성형 AI 사용 여부, 로고 사용 권한 등)를 적습니다.
2. 실행:

```bash
python -m jimyeon_check my_job.yaml
```

3. `output_dir`에 생성:
   - `…_브랜드세이프티리포트_YYMMDD.pdf` — 표지, 요약, 엔진별 7개 카테고리 표, 시안·원고 비교
   - `…_체크리스트_YYMMDD.xlsx` — 소재별 시트, 드롭다운, 소재 이미지
   - `…_AI응답_YYMMDD.json` — AI 원본 응답 (근거 보관용)
4. PDF·엑셀을 열어 내용을 확인하고, 체크리스트의 `미확인` 칸과 3단계 확인을 채운 뒤 광고주에게 송부합니다.

API 없이 흐름만 확인: `python -m jimyeon_check examples/job.yaml --engines mock-claude,mock-openai`

## 운영 메모

- **민감일 캘린더(`sensitive_dates.yaml`)는 팀이 관리해야 합니다.** AI는 학습 이후의 참사·선거 일정을 모를 수 있어서, 날짜 판단은 캘린더를 기준으로 프롬프트에 넣습니다. 새 사건이 생기면 한 줄 추가하세요.
- AI 호출이 실패한 항목은 리포트·체크리스트에 `실패`/`확인필요`로 표시되고 종료 코드 1을 반환합니다. 실패한 채로 송부하지 마세요.
- 같은 소재를 다시 돌리면 답이 조금씩 달라질 수 있습니다(LLM 특성). 두 엔진 결과가 엇갈리는 카테고리를 우선 확인하세요.
