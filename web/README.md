# 지면 검수 — 웹 버전 (버셀)

팀원이 링크와 팀 비밀번호만으로 쓰는 버전입니다. Claude 호출은 서버(버셀 함수)가 관리자 API 키로 대신합니다.

## 데이터 원칙

- 이미지와 검수 결과는 **어디에도 저장하지 않습니다.** 브라우저 → 버셀 함수(메모리) → Claude API → 결과만 브라우저로.
- 버셀 로그에는 오류 상태 코드만 남기고, 이미지·프롬프트·결과는 쓰지 않습니다.
- PDF·엑셀은 각자의 브라우저에서 만들어 바로 내려받습니다.
- Claude API(상업용 약관): 학습에 쓰지 않음, 최대 30일 보관(남용 감시용). 보관 0(ZDR)은 Anthropic 영업 계약이 필요합니다.

## 배포 (처음 한 번)

1. Anthropic Console(platform.claude.com)에서 API 키를 만들고, **월 사용 한도**를 걸어 둡니다.
2. 버셀에서 New Project → 이 GitHub 저장소를 가져옵니다.
3. **Root Directory를 `web`** 으로 지정합니다. Framework Preset은 `Other`.
4. Environment Variables에 두 개를 넣습니다 (값은 채팅·코드·저장소에 절대 쓰지 마세요).
   - `ANTHROPIC_API_KEY` — 1번에서 만든 키
   - `TEAM_PASSWORD` — 팀 비밀번호
5. Deploy. 나온 주소와 팀 비밀번호를 팀원에게 따로 전달합니다.

버셀 Hobby(무료) 요금제는 약관상 비상업용만 허용되므로, 업무용으로는 Pro 이상을 쓰세요.

## 바꾸기

- 비밀번호 변경: 버셀 환경변수 `TEAM_PASSWORD`를 바꾸고 Redeploy. 팀원 브라우저에 기억된 옛 비밀번호는 다음 검수 때 "비밀번호가 맞지 않습니다"가 뜨며 지워집니다.
- 민감일·가이드라인·프롬프트: `web/index.html` 안의 `CAL`, `CATS`, `safetyPrompt`, `comparePrompt`.
- 모델: `web/api/review.js`의 `MODEL`.

## 구성

- `index.html` — 화면, 프롬프트, PDF·엑셀 생성 (claude.ai 아티팩트 버전과 같은 화면)
- `api/review.js` — 비밀번호 확인 후 Claude API 호출 (구조화 출력, 거절 시 자동 대체 모델)
- `vercel.json` — 함수 최대 실행 300초, 검색 노출 차단
