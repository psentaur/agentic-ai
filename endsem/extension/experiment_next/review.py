"""Export development-only worksheets; human judgments are deliberately blank."""
from __future__ import annotations

from .core import complete_questions, load_experiment, write_csv, write_json
from .jev import QUESTIONS


def export_review(source, output):
    for name in ("structural-features.csv", "answer-and-explanation-cases.csv"):
        if (output / "manual-review" / name).exists():
            raise FileExistsError("Review worksheet already exists; preserve annotations and choose a new --output directory")
    config, manifest, records, rows, _ = load_experiment(source)
    questions = complete_questions(config, manifest, records, rows, "pilot")
    # First ten preregistered smoke IDs, not selected by correctness or Jev outputs.
    selected = set(manifest["splits"]["smoke"])
    structural = []
    for row in questions:
        if row["problem_id"] in selected:
            structural.append({"problem_id": row["problem_id"], "language": row["language"],
                               "question": row["question"],
                               **{name: "" for name in QUESTIONS},
                               "reviewer": "", "notes": ""})
    # Separate answer/explanation worksheet, never sent to Jev or used as feature state.
    gold = {(r["problem_id"], r["language"]): r["gold"] for r in records}
    text = {(r["problem_id"], r["language"]): r["question"] for r in records}
    cases = []
    for model in config["models"]:
        for language in config["languages"]:
            candidates = sorted([r for r in rows if r["model"] == model and r["language"] == language],
                                key=lambda r: r["experiment_id"])
            buckets = [("strict_parse_failure", lambda r: bool(r.get("parse_error"))),
                       ("correct_final_check_explanation", lambda r: bool(r["correct"]) and r["budget"] > 0),
                       ("incorrect_final_diagnose", lambda r: not r["correct"] and not r.get("parse_error"))]
            used = set()
            for reason, predicate in buckets:
                for r in [r for r in candidates if predicate(r) and r["experiment_id"] not in used][:2]:
                    used.add(r["experiment_id"])
                    cases.append({"selection_reason": reason, "experiment_id": r["experiment_id"],
                                  "problem_id": r["problem_id"], "model": model, "language": language,
                                  "reasoning_language": r["reasoning_language"], "requested_steps": r["budget"],
                                  "question": text[r["problem_id"], language], "reference_number": gold[r["problem_id"], language],
                                  "response": r["response"], "strict_correct": r["correct"],
                                  "parse_error": r.get("parse_error"), "truncated": r["truncated"],
                                  "translation_equivalent": "", "arithmetic_valid": "", "reasoning_valid": "",
                                  "explanation_language_followed": "", "format_issue_only": "",
                                  "reviewer": "", "notes": ""})
    write_csv(output / "manual-review/structural-features.csv", structural)
    write_csv(output / "manual-review/answer-and-explanation-cases.csv", cases)
    write_json(output / "manual-review/feature-definitions.json", QUESTIONS)
    return {"structural_question_rows": len(structural), "answer_case_rows": len(cases),
            "note": "Purposive development diagnostics, not a representative estimate of explanation correctness. No review labels have been filled."}
