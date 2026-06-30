# Architecture Narrative
text comes into POST /submit → gets passed to the Groq signal (LLM judges human/AI) → gets passed to the stylometric signal (Python computes sentence variance, etc.) → both scores get combined into one confidence score → confidence maps to a label → the decision gets written to the audit log → the response goes back to the user.

# Detection Signals
LLM: ask the model to assess whether text reads as human or AI-generated. Captures semantic and stylistic coherence holistically.

The LLM signal might be fooled by a human writer who happens to write in flat, generic prose.

Stylometric: measurable statistical properties that differ between human and AI writing — sentence length variance, type-token ratio (vocabulary diversity), punctuation density, or average sentence complexity. AI text tends to be more uniform; human writing is more variable. Computable in pure Python.

The stylometric signal might be fooled by an AI output that's been heavily edited by a human afterward.

## Architecture

## Submission Flow

  Client
    │
    │ POST /submit { text }
    ▼
┌─────────────────────┐
│  Flask: /submit      │
│  (rate limited)      │
└──────────┬───────────┘
           │ raw text
           ▼
┌─────────────────────┐       ┌─────────────────────┐
│  Signal 1:            │       │  Signal 2:            │
│  Groq LLM classifier  │       │  Stylometric heuristics│
│  → score_llm (0–1)    │       │  → score_style (0–1)  │
└──────────┬───────────┘       └──────────┬───────────┘
           │ score_llm                     │ score_style
           └───────────────┬───────────────┘
                            ▼
                ┌─────────────────────────┐
                │  Confidence Scorer       │
                │  combines signals →      │
                │  final_confidence (0–1)  │
                │  + verdict (AI/Human/    │
                │    Uncertain)            │
                └────────────┬─────────────┘
                              │ verdict + confidence
                              ▼
                ┌─────────────────────────┐
                │  Label Generator          │
                │  maps verdict+confidence  │
                │  → transparency label text│
                └────────────┬─────────────┘
                              │ label text + all scores
                              ▼
                ┌─────────────────────────┐
                │  Audit Logger              │
                │  writes: content_id,       │
                │  signals, confidence,      │
                │  verdict, label, timestamp │
                │  → SQLite/JSON log          │
                └────────────┬─────────────┘
                              │
                              ▼
                ┌─────────────────────────┐
                │  Response to Client        │
                │  { verdict, confidence,    │
                │    label, content_id }     │
                └─────────────────────────┘


### Appeal Flow

  Client
    │
    │ POST /appeal { content_id, reasoning }
    ▼
┌─────────────────────┐
│  Flask: /appeal       │
└──────────┬───────────┘
           │ content_id, reasoning
           ▼
┌─────────────────────────┐
│  Status Updater            │
│  sets content status        │
│  → "under_review"           │
└────────────┬─────────────┘
             │ content_id, reasoning, new_status
             ▼
┌─────────────────────────┐
│  Audit Logger              │
│  writes: appeal entry,      │
│  linked to original         │
│  decision, timestamp        │
└────────────┬─────────────┘
             │
             ▼
┌─────────────────────────┐
│  Response to Client        │
│  { content_id, status:      │
│    "under_review" }         │
└─────────────────────────┘
## Detection Signals

**Signal 1: LLM-based classification (Groq, llama-3.3-70b-versatile)**
Prompted to assess whether a piece of text reads as human-written or AI-generated, with a short rationale. Captures holistic semantic and stylistic coherence — things like whether ideas develop naturally, whether the voice feels consistent, whether phrasing has the slightly-too-smooth quality common in LLM output. Output: a score from 0–1 representing "probability AI-generated," parsed from the model's structured response (I'll ask Groq to return a score 0–100 alongside its judgment, then normalize to 0–1).

**Signal 2: Stylometric heuristics (pure Python)**
Measures structural/statistical properties: sentence length variance, type-token ratio (vocabulary diversity), punctuation density, average sentence length. AI-generated text tends toward more uniform sentence lengths and more "average" vocabulary choices; human writing tends to be more variable and idiosyncratic. Output: each sub-metric is normalized to 0–1 and averaged into a single score representing "probability AI-generated" based on structural uniformity.

**Combining the signals**
Weighted average: `final_score = (0.6 * llm_score) + (0.4 * stylometric_score)`. The LLM signal gets more weight because it captures semantic content the heuristics can't see, but the stylometric signal stays in the mix specifically to catch cases where the LLM is overconfident or wrong — e.g., a human writer with an unusually flat style getting flagged by the LLM alone. (I'll tune these weights after testing on a handful of known-human and known-AI samples — see Uncertainty Representation below.)

## Uncertainty Representation

A confidence score isn't "how confident the system is that its verdict is correct" — it's "how strongly the combined signals point toward AI vs. human." 0.5 means the signals are split or inconclusive; 0.95 means both signals agree strongly that the text is AI-generated; 0.05 means both signals agree strongly it's human.

**Calibration approach:** Run both signals against a small labeled test set (a handful of known-human pieces I write myself, and a handful of known-AI pieces I generate with Groq/ChatGPT) before finalizing thresholds. Check whether scores cluster sensibly — known-human samples should land low, known-AI samples should land high — and adjust the signal weighting if not.

**Thresholds:**
| Range | Verdict |
|---|---|
| 0.00 – 0.35 | Likely Human |
| 0.36 – 0.64 | Uncertain |
| 0.65 – 1.00 | Likely AI |

Given the false-positive asymmetry (wrongly flagging a human is worse than missing an AI submission), the "Likely AI" threshold is intentionally set above 0.5 rather than at it — the system needs to lean toward "uncertain" unless the evidence is fairly strong.

## Transparency Label Design

**High-confidence AI:**
> "This content has been flagged as likely AI-generated (confidence: {score}%). Our system identified strong patterns commonly associated with AI-generated text."

**High-confidence Human:**
> "This content appears to be human-written (confidence: {score}%). Our system found no significant indicators of AI generation."

**Uncertain:**
> "We were unable to confidently determine whether this content is AI-generated or human-written (confidence: {score}%). This result should be treated as inconclusive."

(The `{score}` is the final_confidence value, shown as a percentage either toward AI or toward human depending on the verdict, so a non-technical reader sees a number that actually matches the words next to it.)

## Appeals Workflow

**Who can appeal:** The original creator of the submitted content (identified by whatever creator_id/email is attached to the submission).

**What they provide:** The content_id being contested, and a free-text explanation of why they believe the classification is wrong (e.g., "this is my own work, written over three drafts, here's my drafting history").

**What happens on submission:**
1. System looks up the original decision by content_id.
2. Content status changes from its current state (e.g., "classified") to "under_review."
3. An audit log entry is written, linked to the original decision's entry, containing: appeal timestamp, creator's reasoning, content_id, and the original verdict/confidence/signals being contested.
4. Response confirms to the creator that the appeal was received and the new status.

**What a human reviewer sees in the appeal queue:** Content_id, the original text, the original verdict + confidence + both signal scores, the creator's appeal reasoning, and timestamps for both the original decision and the appeal. No automated re-classification — this is a manual review queue, and the reviewer's decision (if I build that far) would be a separate logged action.

## Anticipated Edge Cases

1. **Short, simple-vocabulary text with deliberate repetition** — e.g., a children's poem or a minimalist piece that repeats phrases for effect. The stylometric signal may read low vocabulary diversity and uniform sentence length as AI-like uniformity, when it's actually a human stylistic choice.

2. **Heavily edited AI output** — a human takes AI-generated text and substantially rewrites word choice and sentence structure by hand. The stylometric signal may now read as "human" (high variance, diverse vocabulary) even though the underlying content originated from AI, because heuristics measure surface structure, not provenance.

3. **Non-native English writing** — a human writer whose English is a second language may produce text with more uniform sentence structures or simpler vocabulary than a native speaker, which could push the stylometric score toward "AI-like" despite being entirely human-written. Worth a note in the README as a known limitation rather than something I can fully solve in this project.

# AI Tool Plan
# M3

# M4

# M5