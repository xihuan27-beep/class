"""AI 검수 엔진: Claude, ChatGPT(OpenAI), 그리고 API 없이 흐름을 시험하는 mock."""
import base64
import io
import json
import os

from PIL import Image

from .guideline import CATEGORY_NAMES, COMPARE_SCHEMA, SAFETY_SCHEMA, SYSTEM

MAX_SIDE = 2000  # 업로드 전 긴 변 기준 리사이즈(px)


def _encode(img: Image.Image) -> str:
    img = img.convert("RGB")
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return base64.standard_b64encode(buf.getvalue()).decode()


def load_images(path: str, tiles: bool = False) -> list[str]:
    """이미지를 base64 JPEG 목록으로. tiles=True면 전체 + 세로 3분할 크롭(작은 글씨 판독용)."""
    img = Image.open(path)
    out = [_encode(img)]
    if tiles:
        w, h = img.size
        step = h // 3
        for i in range(3):
            top = max(0, i * step - step // 10)
            bottom = min(h, (i + 1) * step + step // 10)
            out.append(_encode(img.crop((0, top, w, bottom))))
    return out


class ClaudeEngine:
    label = "클로드"

    def __init__(self, model="claude-opus-5-5", effort="high"):
        import anthropic

        self.client = anthropic.Anthropic()
        self.model = model
        self.effort = effort

    def ask(self, prompt: str, image_groups: list[list[str]], schema: dict) -> dict:
        content = []
        for group in image_groups:
            for b64 in group:
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}})
        content.append({"type": "text", "text": prompt})
        resp = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            system=SYSTEM,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}},
            # 안전 분류기가 거절하면 서버가 다른 모델로 재시도
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": content}],
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"Claude가 요청을 거절했습니다: {resp.stop_details}")
        if resp.stop_reason == "max_tokens":
            raise RuntimeError("Claude 응답이 max_tokens에서 잘렸습니다.")
        text = next(b.text for b in resp.content if b.type == "text")
        return json.loads(text)


class OpenAIEngine:
    label = "챗GPT"

    def __init__(self, model=None):
        from openai import OpenAI

        self.client = OpenAI()
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-5")

    def ask(self, prompt: str, image_groups: list[list[str]], schema: dict) -> dict:
        content = [{"type": "input_text", "text": SYSTEM + "\n\n" + prompt}]
        for group in image_groups:
            for b64 in group:
                content.append({"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64}", "detail": "high"})
        resp = self.client.responses.create(
            model=self.model,
            input=[{"role": "user", "content": content}],
            text={"format": {"type": "json_schema", "name": "review", "schema": schema, "strict": True}},
        )
        return json.loads(resp.output_text)


class MockEngine:
    """API 호출 없이 리포트/체크리스트 생성 흐름을 확인하기 위한 가짜 엔진."""

    def __init__(self, label="모의엔진"):
        self.label = label

    def ask(self, prompt, image_groups, schema):
        if schema is SAFETY_SCHEMA:
            items = [{"category": c, "risk": "매우 낮음", "comment": "(모의 응답) 해당 요소 확인되지 않음."} for c in CATEGORY_NAMES]
            items[5] = {"category": CATEGORY_NAMES[5], "risk": "중간",
                        "comment": "(모의 응답) 인물 이미지 출처와 로고 사용 권한 확인 필요."}
            return {"material_summary": "(모의 응답) 소재 요약.", "items": items, "overall": "(모의 응답) 저작권 항목 확인 후 집행 가능."}
        if schema is COMPARE_SCHEMA:
            return {
                "sections": [
                    {"title": "1. 텍스트 및 카피 검수", "groups": [
                        {"heading": "메인 타이틀", "lines": ["(모의) 「메인 타이틀」 문구 동일"], "status": "동일"}]},
                    {"title": "2. 비주얼 및 이미지 검수", "groups": [
                        {"heading": "메인 이미지", "lines": ["(모의) 이미지 요소 삭제·추가·교체 없음"], "status": "동일"}]},
                    {"title": "3. 로고 및 엠블럼 검수", "groups": [
                        {"heading": "로고", "lines": ["(모의) 로고 순서·누락 없음"], "status": "동일"}]},
                    {"title": "4. 레이아웃 및 출력 특성 검수", "groups": [
                        {"heading": "배치", "lines": ["(모의) 촬영본 특성상 색감 차이, 디자인 변경 아님"], "status": "확인필요"}]},
                ],
                "differences": [],
                "summary": [{"label": "텍스트/카피", "result": "이상 없음"}, {"label": "인쇄/촬영 특성", "result": "색감 차이 확인"}],
                "verdict": "일치",
                "verdict_text": "(모의) 시안 ↔ 원고 콘텐츠 기준 일치",
            }
        raise ValueError("unknown schema")


def make_engine(name: str, cfg: dict):
    name = name.lower()
    if name == "claude":
        return ClaudeEngine(model=cfg.get("claude_model", "claude-opus-5-5"), effort=cfg.get("claude_effort", "high"))
    if name in ("openai", "chatgpt", "gpt"):
        return OpenAIEngine(model=cfg.get("openai_model"))
    if name.startswith("mock"):
        return MockEngine(label={"mock-claude": "클로드(모의)", "mock-openai": "챗GPT(모의)"}.get(name, "모의엔진"))
    raise ValueError(f"알 수 없는 엔진: {name}")
