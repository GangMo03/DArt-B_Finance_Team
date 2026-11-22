# -*- coding: utf-8 -*-
"""해설 문장용 LLM 공급자 세 곳 — 한 함수로 부른다.

이 모듈이 답하는 질문
  - 공급자(Anthropic·OpenAI·Google)마다 다른 호출 모양을 **어디서 한 번만** 적나?
  - 어느 모델을 쓸지를 코드가 아니라 **환경변수**로 어떻게 정하나?
  - 키가 없거나 SDK가 없을 때 무엇을 해야 하는지 어떻게 알려 주나?

이 모듈은 **문장만** 만든다. 숫자·통계·근거 판정은 하지 않는다(철칙 2).
해설에 쓸 근거는 `explain.py`가 묶어 넘기고, 결과는 `verify.check_explanation`과
`report.check_banned`를 통과한 것만 채택한다.

모델 ID는 2026-11-21에 각 공급자 공식 문서에서 확인했다(아래 `MODELS`의 `confirmed`).
**ID를 기억으로 고치지 않는다** — 공식 문서를 다시 보고 `source`의 URL과 함께 갱신한다.

쓰는 법
    # 어느 공급자가 지금 쓸 수 있나 (API 호출 없음)
    python src/agent/llm.py --probe

    # 기본 공급자 정하기 (셋 중 하나). 공급자:모델 로 모델까지 지정 가능
    export MODEL_EXPLAIN=anthropic
    export MODEL_EXPLAIN=openai:gpt-6.2-astra

    from llm import generate
    r = generate("한 문장으로 설명해 주세요.", system="...", provider="google")
    print(r.text, r.provider, r.model)

키는 **환경변수에서만** 읽는다. 리포에 적지 않고, 로그·결과 파일에 남기지 않는다.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field

# 추론 강도. 세 공급자가 쓰는 이름이 달라서 여기서 각자 말로 옮긴다.
DEFAULT_EFFORT = "high"
DEFAULT_MAX_TOKENS = 4000

ENV_CHOICE = "MODEL_EXPLAIN"
ENV_OFF = "DARTB_NO_LLM"


@dataclass(frozen=True)
class ModelSpec:
    """공급자 하나의 호출 규격."""

    provider: str
    company: str           # 블라인드 평가에서 '다른 회사 모델'을 가릴 때 쓴다
    model: str             # 공식 문서에서 확인한 모델 ID
    env_keys: tuple        # 이 중 하나라도 있으면 키가 있는 것으로 본다
    package: str           # pip 설치 이름
    confirmed: str         # 모델 ID를 확인한 날짜
    source: str            # 확인한 공식 문서 URL
    note: str = ""


# ── 공급자별 최상위 모델 (2026-11-21 공식 문서 확인) ────────────────────────
MODELS = {
    "anthropic": ModelSpec(
        provider="anthropic",
        company="Anthropic",
        model="claude-fable-5-2",
        env_keys=("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"),
        package="anthropic",
        confirmed="2026-11-21",
        source="https://platform.claude.com/docs/en/about-claude/models",
        note="추론이 항상 켜져 있어 thinking 인자를 넣지 않는다. 깊이는 "
             "output_config.effort로 정한다. temperature는 받지 않는다. "
             "안전 분류기 거절(stop_reason='refusal')에 대비해 서버측 fallbacks를 켠다.",
    ),
    "openai": ModelSpec(
        provider="openai",
        company="OpenAI",
        model="gpt-6.2-astra",
        env_keys=("OPENAI_API_KEY",),
        package="openai",
        confirmed="2026-11-21",
        source="https://developers.openai.com/api/docs/models",
        note="Responses API(client.responses.create)로 부르고 추론 깊이는 "
             "reasoning.effort로 정한다. 이 모델은 effort='none'을 거부한다(400).",
    ),
    "google": ModelSpec(
        provider="google",
        company="Google",
        model="gemini-4-carbon",
        env_keys=("GOOGLE_API_KEY", "GEMINI_API_KEY"),
        package="google-genai",
        confirmed="2026-11-21",
        source="https://aistudio.google.com/docs/models",
        note="Interactions API(client.interactions.create)로 부르고 추론 깊이는 "
             "generation_config.thinking_level로 정한다.",
    ),
}

PROVIDERS = tuple(MODELS)


def _load_dotenv_keys() -> None:
    """리포 맨 위 `.env`(git에 안 올라감)에서 해설 모델 설정만 환경변수로 올린다.

    이미 환경변수에 있으면 덮어쓰지 않는다(환경변수가 우선). 값은 어디에도 출력하지 않는다.
    파서는 `src/analysis/paths.load_env` — 데이터 경로(`DARTB_DATA`)와 같은 파일·같은 규칙이다.
    """
    wanted = {ENV_CHOICE, ENV_OFF, *(k for s in MODELS.values() for k in s.env_keys)}
    try:
        from pathlib import Path
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))
        from paths import load_env
        for k, v in load_env().items():
            if k in wanted and v and not os.environ.get(k):
                os.environ[k] = v
    except Exception:                                    # noqa: BLE001 — .env가 없어도 그냥 넘어간다
        pass


_load_dotenv_keys()


class LLMUnavailable(RuntimeError):
    """키가 없거나 SDK가 없어 부를 수 없다. 무엇을 하면 되는지 메시지에 적는다."""


@dataclass
class LLMResult:
    """한 번의 호출 결과. 숫자 대조·채점이 읽는다."""

    text: str
    provider: str
    model: str
    effort: str
    stop_reason: str = ""
    usage: dict = field(default_factory=dict)
    served_by: str = ""        # 공급자가 다른 모델로 넘겼으면 그 모델

    def to_dict(self) -> dict:
        return {"text": self.text, "provider": self.provider, "model": self.model,
                "effort": self.effort, "stop_reason": self.stop_reason,
                "usage": self.usage, "served_by": self.served_by}


# ── 쓸 수 있는지 확인 (API를 부르지 않는다) ─────────────────────────────────
def has_key(provider: str) -> bool:
    """키가 환경변수에 있나. **값은 읽어서 돌려주지 않는다.**"""
    spec = _spec(provider)
    return any(os.environ.get(k) for k in spec.env_keys)


def has_sdk(provider: str) -> bool:
    """SDK가 설치돼 있나."""
    mod = {"anthropic": "anthropic", "openai": "openai", "google": "google.genai"}[provider]
    try:
        __import__(mod)
    except Exception:
        return False
    return True


def probe(provider: str) -> dict:
    """공급자 하나의 준비 상태. `--probe`와 비교평가 스크립트가 읽는다."""
    spec = _spec(provider)
    key, sdk = has_key(provider), has_sdk(provider)
    todo = []
    if not key:
        todo.append(f"환경변수 {spec.env_keys[0]} 설정")
    if not sdk:
        todo.append(f"pip install {spec.package}")
    return {"provider": provider, "company": spec.company, "model": spec.model,
            "key": key, "sdk": sdk, "ready": key and sdk, "todo": todo,
            "confirmed": spec.confirmed, "source": spec.source}


def available() -> list:
    """지금 바로 부를 수 있는 공급자 목록."""
    return [p for p in PROVIDERS if probe(p)["ready"]]


def _spec(provider: str) -> ModelSpec:
    if provider not in MODELS:
        raise LLMUnavailable(
            f"모르는 공급자 {provider!r}. 쓸 수 있는 것: {', '.join(PROVIDERS)}")
    return MODELS[provider]


def resolve(provider: str | None = None, model: str | None = None) -> tuple:
    """공급자·모델을 정한다.

    순서: 함수 인자 → 환경변수 MODEL_EXPLAIN → 쓸 수 있는 공급자 중 첫 번째.
    MODEL_EXPLAIN은 `anthropic` 또는 `openai:gpt-6.2-astra` 두 형태를 받는다.
    """
    if provider is None:
        raw = (os.environ.get(ENV_CHOICE) or "").strip()
        if raw:
            if ":" in raw:
                provider, _, m = raw.partition(":")
                model = model or m.strip() or None
            else:
                provider = raw
            provider = provider.strip()
        else:
            ready = available()
            if not ready:
                raise LLMUnavailable(_setup_help())
            provider = ready[0]
    spec = _spec(provider)
    return provider, (model or spec.model)


def _setup_help() -> str:
    lines = ["해설 모델을 부를 수 없다. 공급자 셋 중 하나를 준비한다:"]
    for p in PROVIDERS:
        st = probe(p)
        lines.append(f"  - {p} ({st['model']}): " + ("준비됨" if st["ready"]
                     else " / ".join(st["todo"])))
    lines.append(f"기본 공급자는 환경변수 {ENV_CHOICE}로 정한다 (예: {ENV_CHOICE}=anthropic).")
    lines.append("키는 환경변수로만 준다 — 리포에 적지 않는다.")
    return "\n".join(lines)


# ── 호출 ────────────────────────────────────────────────────────────────────
def generate(prompt: str, *, system: str = "", provider: str | None = None,
             model: str | None = None, effort: str = DEFAULT_EFFORT,
             max_tokens: int = DEFAULT_MAX_TOKENS, timeout: float | None = None) -> LLMResult:
    """프롬프트 하나를 보내고 글자만 받는다. 추론 모드는 켠 상태로 부른다."""
    provider, model = resolve(provider, model)
    st = probe(provider)
    if not st["ready"]:
        raise LLMUnavailable(f"{provider}: " + " / ".join(st["todo"]) + "\n\n" + _setup_help())
    fn = {"anthropic": _call_anthropic, "openai": _call_openai,
          "google": _call_google}[provider]
    return fn(prompt, system, model, effort, max_tokens, timeout)


def _call_anthropic(prompt, system, model, effort, max_tokens, timeout=None) -> LLMResult:
    """Messages API. 추론은 상시 켜져 있어 thinking 인자를 넣지 않는다."""
    import anthropic

    client = anthropic.Anthropic(**({"timeout": timeout, "max_retries": 0} if timeout else {}))
    kw = dict(model=model, max_tokens=max_tokens,
              output_config={"effort": effort},
              messages=[{"role": "user", "content": prompt}])
    if system:
        kw["system"] = system
    # 안전 분류기 거절에 대비해 서버측 대체 모델을 켠다.
    resp = client.beta.messages.create(
        betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
    if resp.stop_reason == "refusal":
        return LLMResult(text="", provider="anthropic", model=model, effort=effort,
                         stop_reason="refusal")
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
    usage = {"input": getattr(resp.usage, "input_tokens", None),
             "output": getattr(resp.usage, "output_tokens", None)}
    return LLMResult(text=text.strip(), provider="anthropic", model=model, effort=effort,
                     stop_reason=resp.stop_reason or "", usage=usage,
                     served_by=getattr(resp, "model", "") or "")


def _call_openai(prompt, system, model, effort, max_tokens, timeout=None) -> LLMResult:
    """Responses API. 추론 깊이는 reasoning.effort."""
    from openai import OpenAI

    client = OpenAI(**({"timeout": timeout, "max_retries": 0} if timeout else {}))
    kw = dict(model=model, reasoning={"effort": effort}, input=prompt,
              max_output_tokens=max_tokens, store=False)
    if system:
        kw["instructions"] = system
    resp = client.responses.create(**kw)
    usage = {}
    u = getattr(resp, "usage", None)
    if u is not None:
        usage = {"input": getattr(u, "input_tokens", None),
                 "output": getattr(u, "output_tokens", None)}
    return LLMResult(text=(resp.output_text or "").strip(), provider="openai",
                     model=model, effort=effort,
                     stop_reason=getattr(resp, "status", "") or "", usage=usage)


def _call_google(prompt, system, model, effort, max_tokens, timeout=None) -> LLMResult:
    """Interactions API. 추론 깊이는 generation_config.thinking_level."""
    from google import genai
    from google.genai import types

    options = types.HttpOptions(timeout=int(timeout * 1000), retry_options=types.HttpRetryOptions(attempts=1)) if timeout else None
    client = genai.Client(http_options=options)
    cfg = {"thinking_level": effort, "max_output_tokens": max_tokens}
    kw = dict(model=model, input=prompt, generation_config=cfg)
    if system:
        kw["system_instruction"] = system
    resp = client.interactions.create(**kw)
    return LLMResult(text=(getattr(resp, "output_text", "") or "").strip(),
                     provider="google", model=model, effort=effort,
                     stop_reason=getattr(resp, "status", "") or "")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--probe" in argv or not argv:
        print(f"해설 모델 준비 상태 (환경변수 {ENV_CHOICE}: "
              f"{os.environ.get(ENV_CHOICE) or '미설정'})\n")
        for p in PROVIDERS:
            st = probe(p)
            mark = "O" if st["ready"] else "X"
            print(f"  [{mark}] {p:10s} {st['model']:18s} 키={st['key']} SDK={st['sdk']}")
            if st["todo"]:
                print(f"       할 일: {' / '.join(st['todo'])}")
            print(f"       확인 {st['confirmed']} · {st['source']}")
        ready = available()
        print("\n쓸 수 있는 공급자:", ", ".join(ready) if ready else "없음")
        if not ready:
            print("\n" + _setup_help())
        return 0
    prompt = " ".join(a for a in argv if not a.startswith("--"))
    r = generate(prompt)
    print(f"[{r.provider} / {r.model} / effort={r.effort}]\n{r.text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
