"""All Groq API calls live here. The LLM is only ever reached through this module."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import core

PROMPT_DIR = Path(__file__).parent / "prompts"
DEFAULT_MODEL = "openai/gpt-oss-20b"
MAX_ATTEMPTS = 3

LETTER_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "thank_you_letter",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string"},
                "body": {"type": "string"},
            },
            "required": ["subject", "body"],
            "additionalProperties": False,
        },
    },
}


class LLMError(Exception):
    """Any problem getting a usable answer from the AI (message is safe to show in the UI)."""


class LetterGenerationError(LLMError):
    def __init__(self, message: str, history: list[list[str]] | None = None):
        super().__init__(message)
        self.history = history or []


class SummaryGenerationError(LLMError):
    def __init__(self, message: str, last_text: str = "", problems: list[str] | None = None):
        super().__init__(message)
        self.last_text = last_text
        self.problems = problems or []


# --------------------------------------------------------------------------
# Configuration: key and model come from st.secrets or .env, never from code
# --------------------------------------------------------------------------
def _secret(name: str) -> str | None:
    try:
        import streamlit as st

        value = st.secrets.get(name)
        if value:
            return str(value)
    except Exception:
        pass  # no secrets.toml, or not running inside Streamlit
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except Exception:
        pass
    return os.getenv(name) or None


def get_api_key() -> str | None:
    return _secret("GROQ_API_KEY")


def get_model() -> str:
    return _secret("GROQ_MODEL") or DEFAULT_MODEL


def read_prompt(name: str) -> str:
    return (PROMPT_DIR / name).read_text(encoding="utf-8").strip()


# --------------------------------------------------------------------------
# Groq call
# --------------------------------------------------------------------------
def call_groq(
    system: str,
    user: str,
    *,
    model: str,
    json_mode: bool = False,
    temperature: float = 0.4,
    max_tokens: int = 700,
) -> str:
    key = get_api_key()
    if not key:
        raise LLMError(
            "GROQ_API_KEY was not found. Add it to .env (local) or to the app's Secrets "
            "(Streamlit Cloud), then reload."
        )
    try:
        from groq import (
            APIConnectionError,
            APIStatusError,
            APITimeoutError,
            AuthenticationError,
            Groq,
            RateLimitError,
        )
    except ImportError:
        raise LLMError("The 'groq' package is not installed. Run: pip install -r requirements.txt") from None

    kwargs = {}
    if model.startswith("openai/gpt-oss-"):
        kwargs["reasoning_effort"] = "low"
        max_tokens = max(max_tokens, 2048)
    if json_mode:
        kwargs["response_format"] = LETTER_RESPONSE_FORMAT
    try:
        client = Groq(api_key=key, timeout=30.0, max_retries=1)
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )
    except AuthenticationError:
        raise LLMError("Groq rejected the API key. Check GROQ_API_KEY.") from None
    except RateLimitError:
        raise LLMError("Groq rate limit reached. Wait a minute and try again.") from None
    except (APITimeoutError, APIConnectionError):
        raise LLMError("Could not reach the Groq API (network problem or timeout). Try again.") from None
    except APIStatusError as exc:
        raise LLMError(f"Groq API error {exc.status_code}: {getattr(exc, 'message', exc)}") from None
    except Exception as exc:
        raise LLMError(f"Unexpected error while calling Groq: {exc}") from None

    text = (resp.choices[0].message.content or "").strip() if resp.choices else ""
    if not text:
        raise LLMError("The AI returned an empty response. Try again.")
    return text


# --------------------------------------------------------------------------
# Thank-you letter templates
# --------------------------------------------------------------------------
def _parse_letter_json(raw: str) -> tuple[str, str, list[str]]:
    text = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return "", "", ["the output was not valid JSON"]
    if not isinstance(data, dict):
        return "", "", ["the JSON was not an object with 'subject' and 'body'"]
    subject, body = data.get("subject"), data.get("body")
    if isinstance(body, list):
        body = "\n\n".join(str(p) for p in body)
    if not isinstance(subject, str) or not isinstance(body, str):
        return "", "", ["the JSON must have string fields 'subject' and 'body'"]
    return subject, body, []


def generate_letter_template(
    seg: core.Segment,
    version: str = "v1",
    model: str | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    caller=None,
) -> dict:
    """Ask the AI for a letter body with placeholders; validate; retry with feedback.

    Only the campaign name, donor type, tone and flags are sent. No amounts, no dates,
    no donor IDs, and never the CSV.
    """
    caller = caller or call_groq
    model = model or get_model()
    system = read_prompt(f"letter_system_{version}.txt")
    tone = read_prompt("tone_first_time.txt" if seg.first_time else "tone_repeat.txt")
    notes = []
    if seg.donor_type == "Corporate":
        notes.append(
            "The donor is an organisation: address 'your organisation' or 'your team', not a person."
        )
    if seg.large:
        notes.append(
            "This is an unusually large gift. Use a respectful, formal tone and thank the donor "
            "for their generosity and trust. Do not exaggerate what it will achieve."
        )
    if not seg.campaign_known:
        notes.append(
            "No campaign was recorded for this gift. Thank the donor for supporting the NGO's "
            "general work and refer to the cause only through {{CAMPAIGN}}."
        )
    user = (
        read_prompt("letter_user.txt")
        .replace("[[DONOR_TYPE]]", seg.donor_type)
        .replace("[[CAMPAIGN_NAME]]", seg.campaign if seg.campaign_known else "not specified")
        .replace("[[TONE_GUIDE]]", tone)
        .replace("[[SPECIAL_NOTES]]", " ".join(notes) if notes else "None")
    )

    history: list[list[str]] = []
    prompt = user
    for attempt in range(1, max_attempts + 1):
        raw = caller(system, prompt, model=model, json_mode=True, temperature=0.4 if attempt == 1 else 0.2)
        subject, body, problems = _parse_letter_json(raw)
        if not problems:
            problems = core.validate_letter_parts(subject, body)
        if not problems:
            return {
                "subject": subject.strip(),
                "body": body.strip(),
                "template": core.assemble_template(subject, body, seg.donor_type),
                "attempts": attempt,
                "history": history,
            }
        history.append(problems)
        prompt = (
            user
            + "\n\nYour previous answer was rejected because: "
            + "; ".join(problems)
            + ". Return corrected JSON only."
        )
    raise LetterGenerationError(
        f"The AI's letter failed the safety checks {max_attempts} times "
        f"(last problems: {'; '.join(history[-1])}).",
        history,
    )


# --------------------------------------------------------------------------
# Board summary
# --------------------------------------------------------------------------
def generate_board_summary(
    facts_text: str,
    model: str | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    caller=None,
) -> dict:
    caller = caller or call_groq
    model = model or get_model()
    system = read_prompt("summary_system.txt")
    user = read_prompt("summary_user.txt").replace("[[FACTS]]", facts_text)

    prompt, problems, text = user, [], ""
    for attempt in range(1, max_attempts + 1):
        text = caller(system, prompt, model=model, json_mode=False, temperature=0.3 if attempt == 1 else 0.1, max_tokens=600)
        problems = core.validate_summary(text, facts_text)
        if not problems:
            return {"text": text.strip(), "attempts": attempt}
        prompt = (
            user
            + "\n\nYour previous summary was rejected because: "
            + "; ".join(problems)
            + ". Rewrite it using only the figures in the FACTS, copied exactly."
        )
    raise SummaryGenerationError(
        f"The AI's summary failed the number check {max_attempts} times "
        f"(last problems: {'; '.join(problems)}).",
        last_text=text,
        problems=problems,
    )
