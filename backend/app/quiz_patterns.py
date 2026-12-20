"""Question formats and prompt helpers for LearnLoop quizzes.

This file is kept separate from the web app so the quiz rules can be changed
without mixing them into API or page code.
"""

from __future__ import annotations

import json
import random
import re
from collections.abc import Sequence
from typing import Any


QUESTION_PATTERNS = {
    "multiple_choice": "Choose one correct answer from several options.",
    "true_false": "Decide whether a statement is true or false.",
    "fill_blank": "Complete a sentence by supplying a missing key term.",
    "short_answer": "Explain an idea briefly in the learner's own words.",
    "scenario": "Apply a concept to a practical situation.",
    "error_spotting": "Find and explain a mistake in a claim or code snippet.",
    "choose_all": "Choose every option that is correct; more than one may be right.",
    "order_steps": "Put a set of steps into the correct order.",
}


def choose_pattern_sequence(question_count: int, seed: int | None = None) -> list[str]:
    """Return a shuffled mix of question styles with no adjacent repeats.

    If a quiz has eight or fewer questions, every question gets a different
    style. Longer quizzes start a newly shuffled cycle after using all styles.
    Passing a seed makes the sequence repeatable, which is useful while learning
    and debugging the quiz generator.
    """

    if question_count < 1:
        raise ValueError("question_count must be at least 1")

    rng = random.Random(seed)
    available = list(QUESTION_PATTERNS)
    sequence: list[str] = []

    while len(sequence) < question_count:
        cycle = available.copy()
        rng.shuffle(cycle)

        # A new cycle must not repeat the final style from the previous cycle.
        if sequence and cycle[0] == sequence[-1]:
            cycle.append(cycle.pop(0))

        sequence.extend(cycle)

    return sequence[:question_count]


def build_generation_prompt(
    topic: str,
    study_text: str,
    question_count: int = 6,
    seed: int | None = None,
) -> str:
    """Build instructions for an LLM to create a varied, source-based quiz."""

    if not topic.strip():
        raise ValueError("topic cannot be empty")
    if not study_text.strip():
        raise ValueError("study_text cannot be empty")

    pattern_sequence = choose_pattern_sequence(question_count, seed=seed)
    pattern_plan = [
        {"question_number": index + 1, "type": pattern}
        for index, pattern in enumerate(pattern_sequence)
    ]

    instructions = {
        "task": "Create a quiz using only the supplied study material.",
        "topic": topic.strip(),
        "study_material": study_text.strip(),
        "question_count": question_count,
        "required_pattern_sequence": pattern_plan,
        "pattern_definitions": QUESTION_PATTERNS,
        "quality_rules": [
            "Follow the required pattern sequence exactly.",
            "Test a different fact or skill in each question.",
            "Vary the wording and the kind of thinking: recall, explanation, application, and error analysis.",
            "Do not reuse the same sentence stem or simply rephrase another question.",
            "For multiple choice, scenario, and error spotting questions, include 4 plausible options and one correct answer.",
            "For true/false questions, use only the options True and False.",
            "For choose-all questions, include at least 4 options and at least 2 correct answers.",
            "For fill-blank questions, provide one unambiguous missing term and accepted_answers.",
            "For short-answer questions, provide 2 to 4 key_points that a good answer should include.",
            "For order-steps questions, provide steps in a shuffled display order and the correct ordered answer.",
            "Keep explanations short and make them understandable to a beginner.",
            "Do not add facts that are absent from the study material.",
        ],
        "output_format": {
            "questions": [
                {
                    "type": "one of the required pattern names",
                    "question": "question text",
                    "options": "array of strings when the pattern needs options; otherwise an empty array",
                    "correct_answer": "string or array of strings, as appropriate",
                    "accepted_answers": "array of strings for fill_blank; otherwise an empty array",
                    "key_points": "array of strings for short_answer; otherwise an empty array",
                    "explanation": "brief explanation of the answer",
                }
            ]
        },
        "response_rule": "Return only a valid JSON object. Do not include markdown fences or extra text.",
    }

    return json.dumps(instructions, ensure_ascii=False, indent=2)


def validate_question_mix(
    questions: Sequence[dict[str, Any]], expected_patterns: Sequence[str]
) -> None:
    """Reject a generated quiz when its formats or question text repeat."""

    if len(questions) != len(expected_patterns):
        raise ValueError(
            f"Expected {len(expected_patterns)} questions, got {len(questions)}"
        )

    seen_text: set[str] = set()
    for index, (question, expected_pattern) in enumerate(
        zip(questions, expected_patterns, strict=True), start=1
    ):
        actual_pattern = question.get("type")
        if actual_pattern != expected_pattern:
            raise ValueError(
                f"Question {index} should use {expected_pattern}, got {actual_pattern}"
            )

        text = " ".join(str(question.get("question", "")).lower().split())
        if not text:
            raise ValueError(f"Question {index} has no question text")
        if text in seen_text:
            raise ValueError(f"Question {index} repeats an earlier question")
        seen_text.add(text)

        if not str(question.get("explanation", "")).strip():
            raise ValueError(f"Question {index} needs an explanation")


_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "is", "it", "of", "on", "or", "the", "to", "with",
}


def _normalize_answer(text: str) -> str:
    """Lowercase text and ignore punctuation and extra spaces when comparing."""

    without_punctuation = re.sub(r"[^\w\s]", " ", text.casefold())
    return " ".join(without_punctuation.split())


def _normalize_answer_list(value: Any, field_name: str) -> list[str]:
    """Check that an answer field is a non-empty list of text values."""

    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{field_name} must be a list of answers")

    answers = []
    for answer in value:
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(f"{field_name} must contain only non-empty text")
        answers.append(_normalize_answer(answer))

    if not answers:
        raise ValueError(f"{field_name} cannot be empty")
    return answers


def grade_answer(question: dict[str, Any], learner_answer: Any) -> dict[str, Any]:
    """Grade one response using the answer fields for its question format.

    Short answers get a simple keyword-coverage score. The other formats use
    direct answer matching, with answer order ignored only for choose-all.
    """

    question_type = question.get("type")

    if question_type == "short_answer":
        if not isinstance(learner_answer, str):
            raise ValueError("A short answer must be text")
        key_points = _normalize_answer_list(question.get("key_points"), "key_points")
        answer_words = set(_normalize_answer(learner_answer).split()) - _STOP_WORDS
        covered = 0

        for point in key_points:
            point_words = set(point.split()) - _STOP_WORDS
            if not point_words:
                point_words = set(point.split())
            overlap = len(answer_words & point_words)
            if overlap / len(point_words) >= 0.5:
                covered += 1

        score = covered / len(key_points)
        return {
            "correct": covered == len(key_points),
            "score": score,
            "feedback": f"You covered {covered} of {len(key_points)} key ideas.",
        }

    if question_type in {"choose_all", "order_steps"}:
        learner_values = _normalize_answer_list(learner_answer, "Your answer")
        correct_values = _normalize_answer_list(
            question.get("correct_answer"), "correct_answer"
        )

        if question_type == "choose_all":
            is_correct = set(learner_values) == set(correct_values)
        else:
            is_correct = learner_values == correct_values
    elif question_type == "fill_blank":
        if not isinstance(learner_answer, str):
            raise ValueError("A fill-in-the-blank answer must be text")
        accepted_answers = question.get("accepted_answers")
        if not accepted_answers:
            accepted_answers = [question.get("correct_answer", "")]
        accepted_values = _normalize_answer_list(
            accepted_answers, "accepted_answers"
        )
        is_correct = _normalize_answer(learner_answer) in accepted_values
    elif question_type in {
        "multiple_choice", "true_false", "scenario", "error_spotting"
    }:
        if not isinstance(learner_answer, str):
            raise ValueError("This answer must be text")
        correct_answer = question.get("correct_answer")
        if not isinstance(correct_answer, str) or not correct_answer.strip():
            raise ValueError("correct_answer must be non-empty text")
        is_correct = _normalize_answer(learner_answer) == _normalize_answer(
            correct_answer
        )
    else:
        raise ValueError(f"Unsupported question type: {question_type}")

    return {
        "correct": is_correct,
        "score": 1.0 if is_correct else 0.0,
        "feedback": "Correct!" if is_correct else "Not quite. Review the explanation.",
    }