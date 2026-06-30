# Provenance Guard

A backend system for classifying creative text submissions as likely AI-generated, likely human-written, or uncertain — with a transparency label, confidence scoring, an appeals path, rate limiting, and a structured audit log.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Mac/Linux
# .venv\Scripts\activate           # Windows

pip install -r requirements.txt
echo "GROQ_API_KEY=your_key_here" > .env

python app.py
```

Test the submission endpoint:

```bash
curl -s -X POST http://localhost:5000/submit \
  -H "Content-Type: application/json" \
  -d '{"text": "your text here", "creator_id": "test-user-1"}' | python -m json.tool
```

View the audit log:

```bash
curl -s http://localhost:5000/log | python -m json.tool
```

## Architecture

See `planning.md` for the full architecture diagram and design rationale. In short: a submission hits `POST /submit`, runs through both detection signals in parallel, gets combined into a single confidence score, is logged, and is returned to the caller.

## Detection Signals

Provenance Guard uses two independent signals, chosen specifically because they measure genuinely different properties of the text rather than two versions of the same approach.

**Signal 1 — LLM-based classification (Groq, `llama-3.3-70b-versatile`)**
Asks the model to assess whether the text reads as human-written or AI-generated, returning a 0–100 probability that's normalized to 0–1. Captures whether ideas develop naturally, whether the voice stays consistent, whether phrasing has the characteristic "too smooth" quality of LLM output.
Blind spot: can be fooled by a human writer with an unusually flat, generic style, or by AI output that's been heavily rewritten by a human afterward.

**Signal 2 — Stylometric heuristics (pure Python, no external libraries)**
Computes three structural metrics and combines them into a single score:
- Sentence length variance (coefficient of variation) — weight 0.45
- Vocabulary diversity (type-token ratio) — weight 0.20
- Punctuation density — weight 0.35

AI text tends toward more uniform sentence lengths and less varied punctuation; human writing tends to be more irregular. Captures *structural* properties the LLM signal doesn't explicitly look at.
Blind spot, found during testing: vocabulary diversity (TTR) is nearly non-discriminating on short text (under ~100 words), since there's little chance for word repetition in a short span regardless of who wrote it — across our four test samples, TTR sat in a narrow 0.86–0.90 band no matter the source. It's weighted lowest as a result. Punctuation density also has a known failure mode: casual, run-on human writing with few commas can score as "AI-like" on this sub-metric alone, since the heuristic assumes low punctuation density signals flat AI prose — an assumption that doesn't hold for that particular human writing style.

### Combining the signals

```
final_confidence = (0.6 × llm_score) + (0.4 × stylometric_score)
```

The LLM signal is weighted higher because it captures semantic content the heuristics structurally cannot see. The stylometric signal stays in the mix specifically to catch cases where the LLM is overconfident or wrong.

## Confidence Scoring & Calibration

A confidence score represents how strongly the *combined* signals point toward AI vs. human — not a claim about how likely the verdict itself is to be correct. 0.5 means the signals are split or inconclusive; values near 1.0 mean both signals agree strongly the text is AI-generated; values near 0.0 mean both agree it's human.

| Confidence range | Verdict |
|---|---|
| 0.00 – 0.35 | Likely Human |
| 0.36 – 0.64 | Uncertain |
| 0.65 – 1.00 | Likely AI |

The "Likely AI" threshold is set at 0.65 rather than 0.5 intentionally. On a creative-writing platform, a false positive (flagging a human's real work as AI) is a worse outcome than a false negative (missing an AI submission) — wrongly accusing a creator damages trust in a way that's hard to walk back. The system is designed to lean toward "Uncertain" unless the evidence is fairly strong in either direction.

**How this was tested:** Both signals were run independently against four hand-picked samples — a clearly AI-generated passage, a clearly human-written passage, a borderline formal-but-human passage, and a borderline lightly-edited-AI passage — before being wired together, specifically to check that each signal's output matched intuition in isolation and that disagreements between the two signals were understood rather than averaged away blindly. The scoring thresholds were also unit-tested against hand-constructed `(llm_score, stylometric_score)` pairs (see `confidence_scoring.py`'s `__main__` block) to confirm boundary behavior — e.g., a case where the two signals strongly disagree (LLM: 0.8, stylometric: 0.2) correctly resolves to "Uncertain" rather than confidently picking a side, which is the asymmetric design working as intended.

## Transparency Label

The three label variants shown to a reader on the platform:

**High-confidence AI:**
> "This content has been flagged as likely AI-generated (confidence: {score}%). Our system identified strong patterns commonly associated with AI-generated text."

**High-confidence Human:**
> "This content appears to be human-written (confidence: {score}%). Our system found no significant indicators of AI generation."

**Uncertain:**
> "We were unable to confidently determine whether this content is AI-generated or human-written (confidence: {score}%). This result should be treated as inconclusive."

`{score}` is the final confidence value, displayed as a percentage in the direction of the verdict, so the number a reader sees always matches the words next to it.

> `[TODO]` The label generator function that produces this exact text from the verdict/confidence is not yet wired into `/submit` — the current API response returns a placeholder string while this is finalized.

## Rate Limiting

`[TODO]` — `/submit` currently has a provisional limit of 10 requests/minute per IP (via Flask-Limiter) as a placeholder. The final limit and the reasoning behind it (expected single-creator submission frequency vs. plausible abuse patterns) will be documented here once that milestone is complete.

## Appeals Workflow

`[TODO]` — not yet implemented. Per the spec, this will allow a creator to submit `content_id` + reasoning via `POST /appeal`, set the content's status to `"under_review"`, and log the appeal linked to the original decision.

## Audit Log

Every call to `/submit` writes a structured entry containing both signals' individual scores, the combined confidence, the verdict, and a timestamp. View via `GET /log`.

Example entries (from local testing):

```json
{
  "timestamp": "2026-06-30T15:42:10.123Z",
  "content_id": "3f7a2b1e-4c5d-4a6e-8f9a-1b2c3d4e5f6a",
  "creator_id": "test-user-1",
  "attribution": "likely_human",
  "confidence": 0.18,
  "llm_score": 0.15,
  "llm_rationale": "The text shows natural variation in sentence structure and a personal, conversational tone consistent with human writing.",
  "stylometric_score": 0.23,
  "stylometric_metrics": {
    "sentence_length_variance_score": 0.226,
    "vocabulary_diversity_score": 0.302,
    "punctuation_density_score": 0.69
  },
  "status": "classified"
}
```

> `[TODO]` Replace the example above with 3+ real entries pulled from `GET /log` once `/submit` has been exercised against live test data with a real Groq key — the sample above shows the entry *shape*, not actual model output.

## Anticipated Edge Cases

1. **Short, simple-vocabulary text with deliberate repetition** (e.g., a children's poem or minimalist piece repeating phrases for effect) — the stylometric signal may read low vocabulary diversity and uniform sentence length as AI-like uniformity, when it's a human stylistic choice.
2. **Heavily edited AI output** — a human substantially rewrites AI-generated text by hand. The stylometric signal may read as "human" (high variance, diverse vocabulary) even though the content originated from AI, because heuristics measure surface structure, not provenance.
3. **Non-native English writing** — a human writer whose English is a second language may produce more uniform sentence structures or simpler vocabulary than a native speaker, which could push the stylometric score toward "AI-like" despite being entirely human-written. This is a known limitation rather than something fully solved in this project.