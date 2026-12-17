// 지면 검수 — Claude 호출 프록시.
// 원칙: 이미지와 결과를 디스크·저장소·로그 어디에도 남기지 않는다. 메모리에서 Claude API로 넘기고 결과만 돌려준다.
// 필요한 환경변수: ANTHROPIC_API_KEY, TEAM_PASSWORD (둘 다 버셀 프로젝트 설정에서만 넣는다).
import Anthropic from "@anthropic-ai/sdk";
import { createHash, timingSafeEqual } from "node:crypto";

const MODEL = "claude-opus-5-5";
const MAX_IMAGES = 8;
const MAX_IMAGE_B64 = 1_500_000;   // 한 장당 base64 길이 상한
const MAX_PROMPT = 20_000;         // 글자 수 상한

const LEVELS = ["매우 낮음", "낮음", "중간", "높음", "매우 높음"];
const str = { type: "string" };
const obj = (properties) => ({ type: "object", properties, required: Object.keys(properties), additionalProperties: false });
const SCHEMAS = {
  safety: obj({
    summary: str,
    items: { type: "array", items: obj({ category: str, risk: { type: "string", enum: LEVELS }, comment: str }) },
    overall: str,
  }),
  compare: obj({
    sections: { type: "array", items: obj({
      title: str,
      groups: { type: "array", items: obj({ heading: str, lines: { type: "array", items: str }, status: { type: "string", enum: ["동일", "차이", "확인필요"] } }) },
    }) },
    differences: { type: "array", items: obj({ location: str, draft: str, proof: str, note: str }) },
    summary: { type: "array", items: obj({ label: str, result: str }) },
    verdict: { type: "string", enum: ["일치", "차이있음", "확인필요"] },
    verdict_text: str,
  }),
};

const digest = (s) => createHash("sha256").update(String(s)).digest();
const passwordOk = (given) => {
  const want = process.env.TEAM_PASSWORD;
  return !!want && typeof given === "string" && timingSafeEqual(digest(given), digest(want));
};
const fail = (res, status, error) => res.status(status).json({ error });

let client;

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") return fail(res, 405, "method_not_allowed");
  if (!process.env.ANTHROPIC_API_KEY || !process.env.TEAM_PASSWORD) return fail(res, 500, "server_config");
  if (!passwordOk(req.headers["x-team-password"])) return fail(res, 401, "bad_password");

  const { kind, prompt, images } = req.body || {};
  if (!SCHEMAS[kind] || typeof prompt !== "string" || !prompt.trim() || prompt.length > MAX_PROMPT
      || !Array.isArray(images) || images.length < 1 || images.length > MAX_IMAGES
      || images.some((b) => typeof b !== "string" || b.length > MAX_IMAGE_B64 || !/^[A-Za-z0-9+/=]+$/.test(b))) {
    return fail(res, 400, "bad_request");
  }

  client ??= new Anthropic();
  try {
    const stream = client.beta.messages.stream({
      model: MODEL,
      max_tokens: 32000,
      betas: ["server-side-fallback-2026-07-01"],
      fallbacks: "default",
      thinking: { type: "adaptive" },
      output_config: { effort: "medium", format: { type: "json_schema", schema: SCHEMAS[kind] } },
      messages: [{
        role: "user",
        content: [
          ...images.map((data) => ({ type: "image", source: { type: "base64", media_type: "image/jpeg", data } })),
          { type: "text", text: prompt },
        ],
      }],
    });
    const msg = await stream.finalMessage();
    if (msg.stop_reason === "refusal") return fail(res, 422, "refused");
    if (msg.stop_reason === "max_tokens") return fail(res, 502, "truncated");
    const text = msg.content.filter((b) => b.type === "text").map((b) => b.text).join("");
    let data;
    try { data = JSON.parse(text); } catch { return fail(res, 502, "invalid_json"); }
    return res.status(200).json({ data });
  } catch (e) {
    // 내용은 남기지 않고 상태 코드만 기록한다.
    console.error("claude_error", e?.status ?? "network");
    if (e instanceof Anthropic.RateLimitError) return fail(res, 429, "rate_limited");
    if (e instanceof Anthropic.BadRequestError) return fail(res, 400, "image_rejected");
    if (e instanceof Anthropic.AuthenticationError || e instanceof Anthropic.PermissionDeniedError) return fail(res, 500, "server_config");
    return fail(res, 502, "upstream_error");
  }
}
