"""Create and validate quizzes using a text-generation function."""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Callable
from typing import Any

from .quiz_patterns import (
    QUESTION_PATTERNS,
    build_generation_prompt,
    choose_pattern_sequence,
    validate_question_mix,
)


class QuizGenerationError(RuntimeError):
    """Raised when the generator cannot produce a valid quiz."""


def _normalize(text: str) -> str:
    """Make simple text comparisons ignore case, punctuation, and extra spaces."""

    without_punctuation = re.sub(r"[^\w\s]", " ", text.casefold())
    return " ".join(without_punctuation.split())


def _text_list(
    question: dict[str, Any], field: str, number: int, *, allow_empty: bool
) -> list[str]:
    value = question.get(field)
    if not isinstance(value, list):
        raise ValueError(f"Question {number}: '{field}' must be a list of text")
    if any(not isinstance(item, str) or not item.strip() for item in value):
        raise ValueError(f"Question {number}: '{field}' contains empty or non-text data")
    if not allow_empty and not value:
        raise ValueError(f"Question {number}: '{field}' cannot be empty")
    return value


def _validate_question_data(question: dict[str, Any], number: int) -> None:
    """Check the fields required by one specific question format."""

    question_type = question.get("type")
    if question_type not in QUESTION_PATTERNS:
        raise ValueError(f"Question {number}: unsupported type '{question_type}'")

    for field in ("question", "explanation"):
        value = question.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Question {number}: '{field}' must be non-empty text")

    options = _text_list(question, "options", number, allow_empty=True)
    accepted_answers = _text_list(
        question, "accepted_answers", number, allow_empty=True
    )
    key_points = _text_list(question, "key_points", number, allow_empty=True)

    correct_answer = question.get("correct_answer")
    if isinstance(correct_answer, str):
        correct_text = correct_answer.strip()
        correct_values: list[str] | None = None
    elif isinstance(correct_answer, list):
        correct_values = _text_list(
            question, "correct_answer", number, allow_empty=False
        )
        correct_text = ""
    else:
        raise ValueError(
            f"Question {number}: 'correct_answer' must be text or a list of text"
        )

    normalized_options = [_normalize(option) for option in options]
    if len(set(normalized_options)) != len(normalized_options):
        raise ValueError(f"Question {number}: options must not repeat")

    if question_type in {"multiple_choice", "scenario", "error_spotting"}:
        if len(options) != 4:
            raise ValueError(f"Question {number}: {question_type} needs 4 options")
        if not correct_text or _normalize(correct_text) not in normalized_options:
            raise ValueError(
                f"Question {number}: correct_answer must match one of its options"
            )
    elif question_type == "true_false":
        if set(normalized_options) != {"true", "false"} or len(options) != 2:
            raise ValueError(
                f"Question {number}: true_false options must be True and False"
            )
        if _normalize(correct_text) not in {"true", "false"}:
            raise ValueError(
                f"Question {number}: true_false correct_answer must be True or False"
            )
    elif question_type == "fill_blank":
        if options:
            raise ValueError(f"Question {number}: fill_blank must not have options")
        if not correct_text or not accepted_answers:
            raise ValueError(
                f"Question {number}: fill_blank needs a correct answer and accepted_answers"
            )
        if _normalize(correct_text) not in {
            _normalize(answer) for answer in accepted_answers
        }:
            raise ValueError(
                f"Question {number}: correct_answer must appear in accepted_answers"
            )
    elif question_type == "short_answer":
        if options:
            raise ValueError(f"Question {number}: short_answer must not have options")
        if not 2 <= len(key_points) <= 4:
            raise ValueError(
                f"Question {number}: short_answer needs 2 to 4 key_points"
            )
    elif question_type == "choose_all":
        if len(options) < 4:
            raise ValueError(f"Question {number}: choose_all needs at least 4 options")
        if correct_values is None or len(correct_values) < 2:
            raise ValueError(
                f"Question {number}: choose_all needs at least 2 correct answers"
            )
        normalized_correct = [_normalize(answer) for answer in correct_values]
        if len(set(normalized_correct)) != len(normalized_correct):
            raise ValueError(f"Question {number}: correct answers must not repeat")
        if not set(normalized_correct).issubset(normalized_options):
            raise ValueError(
                f"Question {number}: every correct answer must be one of its options"
            )
    elif question_type == "order_steps":
        if len(options) < 3:
            raise ValueError(f"Question {number}: order_steps needs at least 3 steps")
        if correct_values is None or len(correct_values) != len(options):
            raise ValueError(
                f"Question {number}: correct_answer must order every displayed step"
            )
        normalized_correct = [_normalize(answer) for answer in correct_values]
        if set(normalized_correct) != set(normalized_options):
            raise ValueError(
                f"Question {number}: correct_answer must contain the displayed steps"
            )
        if normalized_correct == normalized_options:
            raise ValueError(
                f"Question {number}: displayed steps should be shuffled"
            )

    if question_type != "fill_blank" and accepted_answers:
        raise ValueError(
            f"Question {number}: accepted_answers is only used for fill_blank"
        )
    if question_type != "short_answer" and key_points:
        raise ValueError(
            f"Question {number}: key_points is only used for short_answer"
        )


def _parse_and_validate(
    response_text: str, expected_patterns: list[str]
) -> list[dict[str, Any]]:
    """Parse a generator response and check its sequence and question shapes."""

    try:
        response = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"response was not valid JSON: {exc.msg}") from exc

    if not isinstance(response, dict):
        raise ValueError("response must be a JSON object")
    questions = response.get("questions")
    if not isinstance(questions, list):
        raise ValueError("response must contain a 'questions' list")
    if any(not isinstance(question, dict) for question in questions):
        raise ValueError("every item in 'questions' must be a JSON object")

    for number, question in enumerate(questions, start=1):
        _validate_question_data(question, number)
    validate_question_mix(questions, expected_patterns)
    return questions


def generate_quiz(
    topic: str,
    study_text: str,
    generate_text: Callable[[str], str],
    *,
    question_count: int = 6,
    seed: int | None = None,
    max_attempts: int = 2,
) -> dict[str, Any]:
    """Generate a quiz, retrying once by default if the response is invalid.

    ``generate_text`` receives the prompt and returns the AI provider's text.
    Passing that function in keeps this quiz logic independent of any provider
    or API key; the actual AI connection can be added in a later step.
    """

    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    if seed is None:
        seed = secrets.randbits(64)

    expected_patterns = choose_pattern_sequence(question_count, seed=seed)
    prompt = build_generation_prompt(
        topic, study_text, question_count=question_count, seed=seed
    )
    last_issue = "No response was received."

    for attempt in range(1, max_attempts + 1):
        attempt_prompt = prompt
        if attempt > 1:
            attempt_prompt += (
                "\n\nYour previous response failed validation: "
                f"{last_issue}\nReturn a corrected JSON object that follows "
                "the same required format sequence exactly."
            )

        try:
            response_text = generate_text(attempt_prompt)
            if not isinstance(response_text, str):
                raise ValueError("text generator must return a string")
            questions = _parse_and_validate(response_text, expected_patterns)
            return {
                "topic": topic.strip(),
                "format_plan": expected_patterns,
                "questions": questions,
            }
        except Exception as exc:
            last_issue = (str(exc).strip() or type(exc).__name__)[:300]

    raise QuizGenerationError(
        f"Could not generate a valid quiz after {max_attempts} attempts. "
        f"Last issue: {last_issue}"
    )