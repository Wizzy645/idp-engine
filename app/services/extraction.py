import instructor
import openai
from pydantic import BaseModel, ValidationError
from typing import Type, Tuple, Any, Dict

from app.config import get_settings


class ExtractionService:
    def __init__(self):
        self.settings = get_settings()
        if self.settings.openai_api_key:
            base_client = openai.OpenAI(api_key=self.settings.openai_api_key)
            self.client = instructor.from_openai(base_client)
        elif self.settings.anthropic_api_key:
            import anthropic
            base_client = anthropic.Anthropic(api_key=self.settings.anthropic_api_key)
            self.client = instructor.from_anthropic(base_client)
        else:
            raise ValueError("No LLM API key configured. Set OPENAI_API_KEY or ANTHROPIC_API_KEY.")

    def extract(
        self,
        redacted_text: str,
        layout_info: Any,
        schema: Type[BaseModel],
        max_retries: int = 3,
    ) -> Tuple[BaseModel, int, Any]:
        layout_context = self._format_layout(layout_info)

        system_prompt = (
            "You are a deterministic document extraction engine. "
            "Extract structured data from the provided document text exactly as it appears. "
            "Do not infer, correct, or hallucinate values. "
            "If a value is missing and the field is optional, use null. "
            "If required, you must extract it exactly. "
            "Preserve numeric precision and date formats from the source."
        )

        user_prompt = f"""Document text (PII redacted):
{redacted_text}

Spatial layout context (bounding boxes and labels):
{layout_context}

Extract the data according to the requested schema. All monetary values must be numeric. Dates must be ISO-8601 (YYYY-MM-DD).""""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        last_exception = None
        for attempt in range(max_retries + 1):
            try:
                # Instructor with response_model enforces JSON schema via constrained decoding
                response = self.client.chat.completions.create(
                    model=self.settings.llm_model,
                    response_model=schema,
                    messages=messages,
                    max_retries=0,  # We handle manually for full observability
                    temperature=0.0,
                    max_tokens=4000,
                )
                return response, attempt, None
            except (ValidationError, Exception) as exc:
                last_exception = exc
                if attempt >= max_retries:
                    break
                # Feed validation error back to LLM for repair
                feedback = (
                    f"VALIDATION ERROR: Your previous response failed schema validation. "
                    f"Details: {str(exc)}. "
                    f"Return strictly valid JSON conforming to the schema. Do not add extra fields."
                )
                messages.append({"role": "assistant", "content": "Understood. Let me correct that."})
                messages.append({"role": "user", "content": feedback})

        raise ExtractionRetryError(
            f"Extraction failed after {max_retries} retries: {last_exception}"
        )

    def _format_layout(self, layout_info: Any) -> str:
        if not layout_info:
            return "No spatial layout available."
        if isinstance(layout_info, list):
            lines = []
            for page in layout_info:
                if isinstance(page, dict) and "elements" in page:
                    for elem in page["elements"]:
                        bbox = elem.get("bbox", [])
                        text = elem.get("text", "")
                        label = elem.get("label", "TEXT")
                        lines.append(f"[{label}] {text} (bbox: {bbox})")
            return "\n".join(lines)[:8000]
        return str(layout_info)[:8000]


class ExtractionRetryError(Exception):
    pass
