"""LLM service wrapper: bounded retries, timeouts, one repair attempt, then safe fallback.
No real model is called here. A production adapter (e.g. Azure OpenAI with structured output)
only has to implement StructuredLLM.complete(); everything around it is already tested."""
import json
import time
from typing import Literal, Protocol
from pydantic import BaseModel, ValidationError
from app.models import TenderContext
from app.extraction import validate_llm_output

PROMPT_VERSION = "tender-extract-v1"


class LLMUnavailable(Exception):
    """Transient failure (timeout, 429, 5xx). Safe to retry with back-off."""


class StructuredLLM(Protocol):
    name: str
    def complete(self, prompt: str, schema: dict, timeout_s: float) -> str: ...


class ExtractionOutcome(BaseModel):
    status: Literal["ok", "needs_review", "manual_review", "service_unavailable"]
    context: TenderContext | None = None
    attempts: int
    errors: list[str]
    prompt_version: str = PROMPT_VERSION
    model: str
    manual_entry_required: bool


def build_prompt(document_text: str, repair_note: str | None = None) -> str:
    p = ("Extract the tender context from the document below. Return ONLY JSON matching the schema. "
         "Use null for anything not stated; never guess or calculate. For every populated field add the "
         "exact source snippet to `evidence` and a 0-1 value to `field_confidence`.\n\nDOCUMENT:\n" + document_text)
    if repair_note:
        p += f"\n\nYour previous answer was rejected: {repair_note}\nReturn corrected JSON only."
    return p


def _short(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "; ".join(f"{'.'.join(map(str, x['loc'])) or 'root'}: {x['msg']}" for x in e.errors())[:400]
    return str(e)[:400]


def extract_with_llm(document_text, client, *, max_attempts=3, base_delay_s=.5, timeout_s=30.0,
                     minimum_confidence=.85, sleep=time.sleep) -> ExtractionOutcome:
    schema = TenderContext.model_json_schema()
    prompt, attempts, errors, repaired = build_prompt(document_text), 0, [], False

    def out(status, ctx=None):
        return ExtractionOutcome(status=status, context=ctx, attempts=attempts, errors=errors,
                                 model=getattr(client, "name", "unknown"),
                                 manual_entry_required=ctx is None)
    while attempts < max_attempts:
        attempts += 1
        try:
            raw = client.complete(prompt, schema, timeout_s)
        except LLMUnavailable as e:
            errors.append(f"attempt {attempts}: service unavailable ({e})")
            if attempts < max_attempts:
                sleep(base_delay_s * 2 ** (attempts - 1))   # exponential back-off
                continue
            return out("service_unavailable")                # nothing is fabricated
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValueError("top-level JSON must be an object")
            ctx = validate_llm_output(payload, minimum_confidence)
        except (ValueError, ValidationError) as e:
            errors.append(f"attempt {attempts}: invalid output ({_short(e)})")
            if not repaired and attempts < max_attempts:     # one bounded repair attempt only
                repaired = True
                prompt = build_prompt(document_text, _short(e))
                continue
            return out("manual_review")
        return out("ok" if ctx.review_status.value == "auto_accepted" else "needs_review", ctx)
    return out("manual_review")


class ScriptedLLM:
    """Test/demo double: returns queued strings or raises queued exceptions."""
    name = "scripted-llm"

    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def complete(self, prompt, schema, timeout_s):
        self.calls.append(prompt)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
