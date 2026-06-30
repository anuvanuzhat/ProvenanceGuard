"""
Signal 1: LLM-based classification using Groq.

Asks the model to judge whether a piece of text reads as human-written or
AI-generated, and to give a 0-100 confidence that it's AI-generated. We
normalize that to a 0-1 float so it can be combined with other signals later.

This module is meant to be testable on its own — run this file directly
to sanity-check the signal before wiring it into the Flask app.
"""

import os
import json
import re
from dotenv import load_dotenv
from groq import Groq

load_dotenv()

_client = None


def _get_client():
    global _client
    if _client is None:
        api_key = os.environ.get("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError(
                "GROQ_API_KEY is not set. Add it to your .env file."
            )
        _client = Groq(api_key=api_key)
    return _client


SYSTEM_PROMPT = (
    "You are a text-attribution analyst. Given a piece of writing, assess "
    "whether it reads as human-written or AI-generated. Consider semantic "
    "coherence, naturalness of idea development, and stylistic consistency. "
    "Respond with ONLY a JSON object, no other text, no markdown fences, in "
    "exactly this shape:\n"
    '{"ai_probability": <integer 0-100>, "rationale": "<one or two sentence '
    'explanation>"}\n'
    "ai_probability is your estimate of the likelihood the text is "
    "AI-generated, where 0 means certainly human and 100 means certainly AI."
)


def _extract_json(raw: str) -> dict:
    """Groq sometimes wraps JSON in markdown fences despite instructions; strip them."""
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    return json.loads(cleaned)


def get_llm_signal(text: str) -> dict:
    """
    Run the LLM detection signal on a piece of text.

    Returns a dict:
      {
        "score": float (0-1, probability AI-generated),
        "rationale": str
      }
    """
    client = _get_client()

    response = client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        temperature=0.2,
        max_tokens=200,
    )

    raw = response.choices[0].message.content

    try:
        parsed = _extract_json(raw)
        ai_probability = float(parsed.get("ai_probability", 50))
        rationale = parsed.get("rationale", "")
    except (json.JSONDecodeError, ValueError, TypeError):
        # If the model didn't follow the format, fail safe to "uncertain"
        # rather than crashing the request.
        ai_probability = 50.0
        rationale = f"Could not parse model response: {raw[:200]}"

    score = max(0.0, min(1.0, ai_probability / 100.0))

    return {"score": score, "rationale": rationale}


if __name__ == "__main__":
    # Quick manual test — run `python signal_llm.py` to sanity-check this
    # signal in isolation before wiring it into the Flask app.
    test_samples = [
        "The sun dipped below the horizon, painting the sky in hues of amber "
        "and rose. I sat on the porch, coffee in hand, watching the "
        "neighborhood slowly go quiet.",
        "In today's rapidly evolving digital landscape, it is important to "
        "consider the multifaceted implications of artificial intelligence "
        "on modern society. This technology offers numerous benefits while "
        "also presenting certain challenges that must be carefully navigated.",
    ]

    for i, sample in enumerate(test_samples, start=1):
        result = get_llm_signal(sample)
        print(f"\n--- Sample {i} ---")
        print(f"Text: {sample[:80]}...")
        print(f"Score: {result['score']}")
        print(f"Rationale: {result['rationale']}")