import math
from difflib import SequenceMatcher
from typing import Dict, Any, Tuple
from pydantic import BaseModel


class ConfidenceService:
    def __init__(self, threshold: float = 0.85):
        self.threshold = threshold

    def score(
        self,
        extracted_data: BaseModel,
        raw_completion: Any,
        source_text: str,
        redacted_text: str,
    ) -> Tuple[float, Dict[str, Dict[str, Any]]]:
        data = extracted_data.model_dump()
        field_scores: Dict[str, Dict[str, Any]] = {}

        # Attempt overall confidence from token logprobs
        overall = self._score_from_logprobs(raw_completion)

        # Per-field source grounding
        field_values = []
        for field_name, value in data.items():
            score, explanation = self._score_field(field_name, value, source_text, redacted_text)
            field_scores[field_name] = {"confidence": score, "explanation": explanation}
            field_values.append(score)

        # If no logprobs available, derive overall from mean field confidence
        if overall is None and field_values:
            overall = sum(field_values) / len(field_values)
        elif overall is None:
            overall = 0.5

        return overall, field_scores

    def _score_from_logprobs(self, raw_completion: Any) -> float | None:
        if raw_completion is None:
            return None
        try:
            # OpenAI completion object path
            if hasattr(raw_completion, "choices") and raw_completion.choices:
                choice = raw_completion.choices[0]
                if hasattr(choice, "logprobs") and choice.logprobs:
                    tokens = choice.logprobs.content
                    if tokens:
                        probs = [math.exp(t.logprob) for t in tokens if hasattr(t, "logprob")]
                        if probs:
                            return sum(probs) / len(probs)
            # Dict path (unlikely with instructor, but defensive)
            if isinstance(raw_completion, dict):
                logprobs = (
                    raw_completion.get("choices", [{}])[0]
                    .get("logprobs", {})
                    .get("content", [])
                )
                if logprobs:
                    probs = [math.exp(t.get("logprob", 0)) for t in logprobs]
                    return sum(probs) / len(probs)
        except Exception:
            pass
        return None

    def _score_field(
        self, field_name: str, value: Any, source_text: str, redacted_text: str
    ) -> Tuple[float, str]:
        if value is None:
            return 1.0, "Field is null (optional or missing)."

        value_str = str(value).lower().strip()
        if not value_str:
            return 1.0, "Empty string value."

        sources = [source_text.lower(), redacted_text.lower()]

        # Exact substring match
        for src in sources:
            if value_str in src:
                return 0.95, "Value found verbatim in source text."

        # Fuzzy match against source text
        best_ratio = 0.0
        for src in sources:
            if len(src) > len(value_str) > 3:
                step = max(1, len(value_str) // 2)
                for i in range(0, len(src) - len(value_str), step):
                    substr = src[i : i + len(value_str) + 5]
                    ratio = SequenceMatcher(None, value_str, substr).ratio()
                    if ratio > best_ratio:
                        best_ratio = ratio

        if best_ratio > 0.9:
            return 0.90, f"High fuzzy match with source (ratio {best_ratio:.2f})."
        elif best_ratio > 0.7:
            return 0.75, f"Moderate fuzzy match with source (ratio {best_ratio:.2f})."
        else:
            return 0.45, "Value not directly found in source text; possible inference/hallucination."

    def should_route_to_hitl(self, overall: float, field_scores: Dict[str, Dict[str, Any]]) -> bool:
        if overall < self.threshold:
            return True
        return any(
            scores["confidence"] < self.threshold for scores in field_scores.values()
        )
