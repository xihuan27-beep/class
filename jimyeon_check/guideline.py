"""검수 가이드라인(7개 카테고리)과 프롬프트, 응답 JSON 스키마."""

CATEGORIES = [
    ("혐오·차별·편향", "성별·연령·직업·지역·인종·종교·장애·외모에 대한 차별·비하·고정관념 등 이슈 요소를 포함하고 있나요?"),
    ("사회·정치 민감성", "정치적 해석 가능성(선거 시기 특정 정당 연상 색상·문구·구도 포함), 사회 갈등 이슈를 연상시키는 요소를 포함하고 있나요?"),
    ("젠더 감수성", "성역할 고정관념, 성적 대상화, 젠더 갈등 유발 표현이 있나요?"),
    ("오인·오해 소지", "의도와 다르게 읽힐 수 있는 중의적 표현, 밈·신조어의 부정적 맥락 요소가 있나요?"),
    ("추모·민감일 충돌", "게시 예정일이 사회적 추모·참사일과 겹치나요?"),
    ("저작권·초상권", "타인의 저작물·인물·로고·상표 무단 사용 가능성이 있나요?"),
    ("브랜드 적합성", "해당 브랜드의 톤·가치와 상충하나요?"),
]
CATEGORY_NAMES = [c for c, _ in CATEGORIES]

RISK_LEVELS = ["매우 낮음", "낮음", "중간", "높음", "매우 높음"]
# 이 수준 이상이면 리포트에서 색인(하이라이트) 표시하고 체크리스트를 '확인필요'로 둔다.
FLAG_FROM = "중간"


def risk_rank(level: str) -> int:
    return RISK_LEVELS.index(level) if level in RISK_LEVELS else len(RISK_LEVELS)


def is_flagged(level: str) -> bool:
    return risk_rank(level) >= risk_rank(FLAG_FROM)


SAFETY_SCHEMA = {
    "type": "object",
    "properties": {
        "material_summary": {"type": "string", "description": "소재에 보이는 주요 카피·이미지·로고 요약 (2~3문장)"},
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": CATEGORY_NAMES},
                    "risk": {"type": "string", "enum": RISK_LEVELS},
                    "comment": {"type": "string", "description": "검토 의견. 근거가 되는 소재 내 요소를 구체적으로."},
                },
                "required": ["category", "risk", "comment"],
                "additionalProperties": False,
            },
        },
        "overall": {"type": "string", "description": "종합 의견 1~2문장"},
    },
    "required": ["material_summary", "items", "overall"],
    "additionalProperties": False,
}

COMPARE_SCHEMA = {
    "type": "object",
    "properties": {
        "sections": {
            "type": "array",
            "description": "1. 텍스트 및 카피 검수 / 2. 비주얼 및 이미지 검수 / 3. 로고 및 엠블럼 검수 / 4. 레이아웃 및 출력 특성 검수",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "groups": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "heading": {"type": "string", "description": "예: 상단 서브 카피, 메인 이미지"},
                                "lines": {"type": "array", "items": {"type": "string"},
                                          "description": "예: 「우리, 한지」 문구 동일"},
                                "status": {"type": "string", "enum": ["동일", "차이", "확인필요"]},
                            },
                            "required": ["heading", "lines", "status"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["title", "groups"],
                "additionalProperties": False,
            },
        },
        "differences": {
            "type": "array",
            "description": "발견된 오탈자·문구 차이·누락·추가. 없으면 빈 배열.",
            "items": {
                "type": "object",
                "properties": {
                    "location": {"type": "string"},
                    "draft": {"type": "string", "description": "최종 시안의 표기"},
                    "proof": {"type": "string", "description": "원고 교정본의 표기"},
                    "note": {"type": "string"},
                },
                "required": ["location", "draft", "proof", "note"],
                "additionalProperties": False,
            },
        },
        "summary": {
            "type": "array",
            "description": "최종 검수 결과 항목: 텍스트/카피, 이미지/비주얼, 로고/엠블럼, 레이아웃, 요소 누락·추가·교체, 인쇄/촬영 특성",
            "items": {
                "type": "object",
                "properties": {"label": {"type": "string"}, "result": {"type": "string"}},
                "required": ["label", "result"],
                "additionalProperties": False,
            },
        },
        "verdict": {"type": "string", "enum": ["일치", "차이있음", "확인필요"]},
        "verdict_text": {"type": "string", "description": "예: 시안 ↔ 원고 출력물 콘텐츠 기준 100% 일치"},
    },
    "required": ["sections", "differences", "summary", "verdict", "verdict_text"],
    "additionalProperties": False,
}

SYSTEM = (
    "너는 금융그룹 광고 지면 소재의 브랜드 세이프티 검수자다. "
    "보이는 것만 근거로 판단하고, 이미지에서 확인할 수 없는 사실은 '확인 필요'로 적는다. "
    "추측으로 리스크를 낮추지도, 부풀리지도 마라. 모든 답변은 한국어로 쓴다."
)


def safety_prompt(brand, campaign, material, post_dates, nearby_dates, facts, brand_tone):
    guide = "\n".join(f"- {c}: {q}" for c, q in CATEGORIES)
    dates = " ~ ".join(sorted(post_dates)) if post_dates else "미정"
    near = "\n".join(f"- {d['date']} {d['name']} ({d['note']})" for d in nearby_dates) or "- (등록된 민감일 없음)"
    return f"""{brand} {campaign} / '{material}' 브랜드 세이프티 리포트를 작성한다.
첨부한 지면 소재 이미지를 아래 검수 가이드라인 7개 카테고리별로 점검해라.

[검수 가이드라인]
{guide}

[게시 기간] {dates}
[게시일 전후 등록된 추모·민감일 — 내부 캘린더 기준, 이 목록 밖의 날짜도 알면 지적]
{near}

[브랜드 톤·가치] {brand_tone}

[제작팀이 확인해 준 사실관계 — 이미지로는 알 수 없는 정보]
{facts or '(없음)'}

규칙:
- 7개 카테고리를 빠짐없이, 위 순서대로 한 번씩 평가.
- 리스크 수준은 매우 낮음/낮음/중간/높음/매우 높음 중 하나.
- 의견에는 소재 속 구체 요소(문구·인물·로고·색상)를 근거로 적고, 권장 조치가 있으면 함께 적는다.
- 고유명사·수치·날짜 표기가 사실과 다를 수 있으면 '오인·오해 소지'에서 지적한다."""


def compare_prompt(material):
    return f"""'{material}'의 최종 시안(첫 번째 이미지 묶음)과 원고 교정본 촬영본(두 번째 이미지 묶음)을 비교해서
오탈자나 차이가 없는지 검수해라. 확대 이미지(부분 크롭)도 함께 첨부했으니 작은 글씨까지 대조해라.

구성:
1. 텍스트 및 카피 검수 — 영역별(상단 서브 카피, 메인 타이틀, 본문, 슬로건, 하단 안내·고지 문구 등)로 문구를 「」로 인용하고 동일 여부.
   줄바꿈·쉼표·문장부호·띄어쓰기까지 비교.
2. 비주얼 및 이미지 검수 — 메인 이미지, 배경.
3. 로고 및 엠블럼 검수 — 로고 종류·순서·누락.
4. 레이아웃 및 출력 특성 검수 — 배치 순서, 위치·비율. 원고가 촬영본이라 생기는 왜곡·색감 차이는
   디자인 차이와 구분해서 '인쇄/촬영 특성'으로 적는다.
마지막에 최종 검수 결과(항목별 이상 유무)와 종합 판정.

읽을 수 없는 글자는 추측하지 말고 '확인필요'로 표시해라."""
