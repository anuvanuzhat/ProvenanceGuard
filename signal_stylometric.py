"""
Signal 2: Stylometric heuristics (pure Python, no external libraries).

Measures structural/statistical properties of text that tend to differ
between human and AI writing:
  - sentence length variance (AI text tends toward uniform sentence lengths)
  - type-token ratio / vocabulary diversity (AI text tends to reuse a smaller,
    more "average" vocabulary relative to text length)
  - punctuation density (a rough proxy for natural, varied phrasing vs.
    flat, evenly-paced AI prose)

Each sub-metric is normalized to 0-1 ("how AI-like is this on this metric"),
then averaged into a single stylometric score.

This module is meant to be testable on its own — run this file directly
to sanity-check the signal in isolation before wiring it into the Flask app.
"""

import re
import statistics


def _split_sentences(text: str):
    # Simple sentence splitter on . ! ? — good enough for heuristics,
    # not meant to be a full NLP sentence tokenizer.
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s for s in sentences if s.strip()]


def _split_words(text: str):
    return re.findall(r"[A-Za-z']+", text.lower())


def _sentence_length_variance_score(sentences) -> float:
    """
    Low variance in sentence length (in words) is AI-like; high variance is
    human-like. Returns a 0-1 score where higher = more AI-like.
    """
    if len(sentences) < 2:
        # Can't measure variance with 0-1 sentences; treat as neutral.
        return 0.5

    lengths = [len(_split_words(s)) for s in sentences]
    if len(lengths) < 2 or statistics.mean(lengths) == 0:
        return 0.5

    stdev = statistics.stdev(lengths)
    mean_len = statistics.mean(lengths)
    coefficient_of_variation = stdev / mean_len

    # Empirically, human writing often has a coefficient of variation above
    # ~0.5; tightly uniform AI prose often sits below ~0.3. We map that range
    # onto a 0-1 "AI-likeness" score, inverted (lower variation = higher score).
    score = 1.0 - min(coefficient_of_variation / 0.6, 1.0)
    return max(0.0, min(1.0, score))


def _vocabulary_diversity_score(words) -> float:
    """
    Type-token ratio (unique words / total words). Lower diversity is
    AI-like (more "average," repeated word choice); higher diversity is
    human-like. Returns a 0-1 score where higher = more AI-like.
    """
    if not words:
        return 0.5

    ttr = len(set(words)) / len(words)

    # NOTE on calibration: for short passages (under ~100 words), TTR sits
    # high and flat (~0.85-0.95) almost regardless of authorship, since
    # there's little opportunity for word repetition in a short span. Initial
    # testing against the four sample inputs confirmed this — TTR ranged only
    # 0.86-0.90 across clearly-AI, clearly-human, and borderline samples,
    # making the metric nearly non-discriminating at this length. We treat
    # TTR below ~0.80 as AI-like (noticeably repetitive) and above ~0.92 as
    # human-like (unusually varied), with a fairly flat midrange in between.
    # This metric is documented as the weakest of the three sub-signals and
    # is weighted lowest as a result; it's more useful on longer submissions.
    score = 1.0 - min(max((ttr - 0.80) / 0.12, 0.0), 1.0)
    return max(0.0, min(1.0, score))


def _punctuation_density_score(text: str, words) -> float:
    """
    Punctuation marks per word, excluding sentence-ending punctuation.
    Very low punctuation density (few commas, dashes, semicolons, etc.)
    relative to word count is treated as a mild AI-like signal, since
    heavily uniform AI prose often under-uses varied punctuation compared
    to casual or stylistically expressive human writing. This is the
    weakest of the three sub-metrics and is weighted accordingly.
    """
    if not words:
        return 0.5

    punctuation_marks = re.findall(r"[,;:\-\u2014()]", text)
    density = len(punctuation_marks) / len(words)

    # Map density 0.0-0.15 onto AI-likeness 1.0-0.0 (low density = more AI-like)
    score = 1.0 - min(density / 0.15, 1.0)
    return max(0.0, min(1.0, score))


def get_stylometric_signal(text: str) -> dict:
    """
    Run the stylometric detection signal on a piece of text.

    Returns a dict:
      {
        "score": float (0-1, probability AI-generated based on structure),
        "metrics": {
            "sentence_length_variance_score": float,
            "vocabulary_diversity_score": float,
            "punctuation_density_score": float,
            "raw": { ... }   # raw underlying numbers, for debugging
        }
      }
    """
    sentences = _split_sentences(text)
    words = _split_words(text)

    sl_score = _sentence_length_variance_score(sentences)
    vd_score = _vocabulary_diversity_score(words)
    pd_score = _punctuation_density_score(text, words)

    # Weighted average. Sentence-length variance and punctuation density
    # showed the most spread across our test samples; vocabulary diversity
    # is weakest on short text (see note in _vocabulary_diversity_score), so
    # it gets the smallest weight.
    combined = (0.45 * sl_score) + (0.20 * vd_score) + (0.35 * pd_score)
    combined = max(0.0, min(1.0, combined))

    raw_lengths = [len(_split_words(s)) for s in sentences]
    raw_ttr = (len(set(words)) / len(words)) if words else 0.0

    return {
        "score": combined,
        "metrics": {
            "sentence_length_variance_score": round(sl_score, 3),
            "vocabulary_diversity_score": round(vd_score, 3),
            "punctuation_density_score": round(pd_score, 3),
            "raw": {
                "sentence_count": len(sentences),
                "sentence_lengths": raw_lengths,
                "type_token_ratio": round(raw_ttr, 3),
                "word_count": len(words),
            },
        },
    }


if __name__ == "__main__":
    test_samples = {
        "clearly_ai": (
            "Artificial intelligence represents a transformative paradigm shift in "
            "modern society. It is important to note that while the benefits of AI "
            "are numerous, it is equally essential to consider the ethical "
            "implications. Furthermore, stakeholders across various sectors must "
            "collaborate to ensure responsible deployment."
        ),
        "clearly_human": (
            "ok so i finally tried that new ramen place downtown and honestly? "
            "underwhelming. the broth was fine but they put WAY too much sodium in "
            "it and i was thirsty for like three hours after. my friend got the "
            "spicy version and said it was better. probably won't go back unless "
            "someone drags me there"
        ),
        "borderline_formal_human": (
            "The relationship between monetary policy and asset price inflation "
            "has been extensively studied in the literature. Central banks face a "
            "fundamental tension between their mandate for price stability and the "
            "unintended consequences of prolonged low interest rates on equity and "
            "real estate valuations."
        ),
        "borderline_edited_ai": (
            "I've been thinking a lot about remote work lately. There are genuine "
            "tradeoffs — flexibility and no commute on one side, isolation and "
            "blurred work-life boundaries on the other. Studies show productivity "
            "varies widely by individual and role type."
        ),
    }

    for name, sample in test_samples.items():
        result = get_stylometric_signal(sample)
        print(f"\n--- {name} ---")
        print(f"Score: {result['score']:.3f}")
        print(f"Metrics: {result['metrics']}")