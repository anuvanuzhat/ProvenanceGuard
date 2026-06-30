"""
Confidence scoring: combines Signal 1 (LLM) and Signal 2 (stylometric) into
a single calibrated confidence score and verdict.

Per planning.md:
  final_score = (0.6 * llm_score) + (0.4 * stylometric_score)

Thresholds (also from planning.md):
  0.00 - 0.35  -> likely_human
  0.36 - 0.64  -> uncertain
  0.65 - 1.00  -> likely_ai

The asymmetric threshold (0.65 rather than 0.5 for "likely_ai") is
intentional: a false positive (flagging a human's work as AI) is worse
than a false negative on a creative-writing platform, so the system
should lean toward "uncertain" unless the evidence is fairly strong.
"""

LLM_WEIGHT = 0.6
STYLOMETRIC_WEIGHT = 0.4

LIKELY_HUMAN_MAX = 0.35
LIKELY_AI_MIN = 0.65


def compute_confidence(llm_score: float, stylometric_score: float) -> dict:
    """
    Combine the two signal scores into a single confidence score and verdict.

    Returns:
      {
        "confidence": float (0-1),
        "verdict": "likely_ai" | "likely_human" | "uncertain"
      }
    """
    confidence = (LLM_WEIGHT * llm_score) + (STYLOMETRIC_WEIGHT * stylometric_score)
    confidence = max(0.0, min(1.0, confidence))

    if confidence >= LIKELY_AI_MIN:
        verdict = "likely_ai"
    elif confidence <= LIKELY_HUMAN_MAX:
        verdict = "likely_human"
    else:
        verdict = "uncertain"

    return {"confidence": round(confidence, 3), "verdict": verdict}


if __name__ == "__main__":
    # Sanity-check the scoring logic against a handful of hand-picked
    # (llm_score, stylometric_score) pairs, independent of any real
    # network calls, to confirm the thresholds behave as specified.
    test_pairs = [
        ("strong agreement on AI", 0.90, 0.80),
        ("strong agreement on human", 0.10, 0.15),
        ("signals disagree", 0.80, 0.20),
        ("both mid-range / genuinely uncertain", 0.50, 0.50),
        ("just above the likely_ai threshold", 0.70, 0.55),
        ("just below the likely_human threshold", 0.30, 0.40),
    ]

    for label, llm_score, style_score in test_pairs:
        result = compute_confidence(llm_score, style_score)
        print(
            f"{label}: llm={llm_score}, style={style_score} "
            f"-> confidence={result['confidence']}, verdict={result['verdict']}"
        )