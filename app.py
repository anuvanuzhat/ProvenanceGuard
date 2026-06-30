"""
Provenance Guard — Flask app.

Milestone 4 scope: POST /submit now runs both detection signals (LLM +
stylometric) and combines them into a real, calibrated confidence score
and verdict via confidence_scoring.py. GET /log exposes the audit log,
which now includes both signals' individual scores alongside the
combined confidence. The polished user-facing transparency label text
and the appeals endpoint are still later milestones — `label` below is
still a placeholder string, not final copy.
"""

import uuid

from flask import Flask, request, jsonify
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from signal_llm import get_llm_signal
from signal_stylometric import get_stylometric_signal
from confidence_scoring import compute_confidence
from log import log_entry, get_log

app = Flask(__name__)

limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],  # we set limits per-route instead of globally
)


@app.route("/submit", methods=["POST"])
@limiter.limit("10 per minute")
def submit():
    data = request.get_json(silent=True) or {}
    text = data.get("text")
    creator_id = data.get("creator_id")

    if not text or not creator_id:
        return jsonify({"error": "Both 'text' and 'creator_id' are required."}), 400

    content_id = str(uuid.uuid4())

    # Signal 1: LLM-based classification
    llm_result = get_llm_signal(text)
    llm_score = llm_result["score"]

    # Signal 2: stylometric heuristics
    stylometric_result = get_stylometric_signal(text)
    stylometric_score = stylometric_result["score"]

    # Combine both signals into a single calibrated confidence score
    scoring = compute_confidence(llm_score, stylometric_score)
    confidence = scoring["confidence"]
    attribution = scoring["verdict"]

    # NOTE: real transparency label text gets finalized in a later milestone;
    # this still reflects the actual verdict/confidence, just not yet the
    # polished user-facing copy.
    label = f"[PLACEHOLDER LABEL] attribution={attribution}, confidence={confidence}"

    entry = log_entry({
        "content_id": content_id,
        "creator_id": creator_id,
        "attribution": attribution,
        "confidence": confidence,
        "llm_score": llm_score,
        "llm_rationale": llm_result["rationale"],
        "stylometric_score": stylometric_score,
        "stylometric_metrics": stylometric_result["metrics"],
        "status": "classified",
    })

    return jsonify({
        "content_id": content_id,
        "attribution": attribution,
        "confidence": confidence,
        "label": label,
        "signals": {
            "llm_score": llm_score,
            "stylometric_score": stylometric_score,
        },
    })


@app.route("/log", methods=["GET"])
def log():
    return jsonify({"entries": get_log()})


@app.route("/", methods=["GET"])
def index():
    return jsonify({"status": "Provenance Guard is running"})


if __name__ == "__main__":
    app.run(debug=True, port=5001)