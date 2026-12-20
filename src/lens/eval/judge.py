from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Protocol

from ..schema import ATTR_IS_JUDGE
from ..trace import span

_SYSTEM = (
    "You are a strict evaluation judge. Given a user input, a system output, and a "
    "rubric, decide whether the output satisfies the rubric. Respond with ONLY a JSON "
    'object: {"score": <float 0..1>, "passed": <bool>, "reasoning": <short string>}.'
)


@dataclass
class JudgeResult:
    score: float
    passed: bool
    reasoning: str
    error: str | None = None


class Judge(Protocol):
    def score(self, *, input: str, output: str, rubric: str) -> JudgeResult: ...


class StubJudge:
    def __init__(self, result: JudgeResult):
        self._result = result

    def score(self, *, input: str, output: str, rubric: str) -> JudgeResult:
        return self._result


class GroqJudge:
    def __init__(self, model: str = "openai/gpt-oss-120b",
                 base_url: str = "https://api.groq.com/openai/v1"):
        self.model = model
        self.base_url = base_url

    def _client(self):
        import openai
        key = os.environ.get("GROQ_API_KEY")
        if not key:
            raise RuntimeError(
                "GROQ_API_KEY is not set. Set it, or run with LENS_JUDGE=stub to "
                "use the offline stub judge."
            )
        return openai.OpenAI(base_url=self.base_url, api_key=key)

    def score(self, *, input: str, output: str, rubric: str) -> JudgeResult:
        user = f"RUBRIC:\n{rubric}\n\nINPUT:\n{input}\n\nOUTPUT:\n{output}"
        with span("judge", kind="llm") as sp:
            sp.set_attribute(ATTR_IS_JUDGE, True)
            sp.set_model(self.model)
            try:
                client = self._client()
            except Exception as e:  # missing key, bad config
                sp.status = "error"
                sp.set_output(repr(e))
                return JudgeResult(0.0, False, f"judge unavailable: {e}", "unavailable")
            for attempt in (1, 2):
                try:
                    resp = client.chat.completions.create(
                        model=self.model,
                        messages=[{"role": "system", "content": _SYSTEM},
                                  {"role": "user", "content": user}],
                        temperature=0,
                    )
                    text = resp.choices[0].message.content or ""
                except Exception as e:  # 429 / timeout / connection — never abort the run
                    if attempt == 2:
                        sp.status = "error"
                        sp.set_output(repr(e))
                        return JudgeResult(0.0, False, f"judge API error: {e!r}", "provider")
                    continue
                usage = getattr(resp, "usage", None)
                if usage:
                    sp.set_usage(getattr(usage, "prompt_tokens", None),
                                 getattr(usage, "completion_tokens", None))
                try:
                    data = json.loads(_strip_fences(text))
                    score = data["score"]
                    if type(score) not in (int, float) or not 0 <= score <= 1:
                        raise ValueError("invalid score")
                    if type(data["passed"]) is not bool:
                        raise ValueError("invalid verdict")
                    result = JudgeResult(
                        score=float(score),
                        passed=data["passed"],
                        reasoning=str(data.get("reasoning", "")),
                    )
                    sp.set_output(result.__dict__)
                    return result
                except (json.JSONDecodeError, KeyError, ValueError, TypeError):
                    if attempt == 2:
                        sp.status = "error"
                        sp.set_output(text)
                        return JudgeResult(0.0, False, f"unparseable judge response: {text[:500]}", "invalid_response")
        # unreachable
        return JudgeResult(0.0, False, "judge failed")


def _strip_fences(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("```", 2)[1]
        if t.startswith("json"):
            t = t[4:]
    return t.strip()


_judge: Judge | None = None


def set_judge(j: Judge | None) -> None:
    global _judge
    _judge = j


def get_judge() -> Judge:
    global _judge
    if _judge is None:
        if os.environ.get("LENS_JUDGE") == "stub":
            _judge = StubJudge(JudgeResult(1.0, True, "stub judge (LENS_JUDGE=stub)"))
        else:
            _judge = GroqJudge()
    return _judge
