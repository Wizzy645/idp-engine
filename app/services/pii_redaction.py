from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine
from presidio_anonymizer.entities import OperatorConfig
from typing import Tuple, Dict, Any, List


class PIIRedactionService:
    def __init__(self):
        self.analyzer = AnalyzerEngine()
        self.anonymizer = AnonymizerEngine()
        self.operators = {
            "DEFAULT": OperatorConfig("replace", {"new_value": "<PII>"}),
            "PHONE_NUMBER": OperatorConfig("replace", {"new_value": "<PHONE_NUMBER>"}),
            "CREDIT_CARD": OperatorConfig("replace", {"new_value": "<CREDIT_CARD>"}),
            "EMAIL_ADDRESS": OperatorConfig("replace", {"new_value": "<EMAIL_ADDRESS>"}),
            "PERSON": OperatorConfig("replace", {"new_value": "<PERSON>"}),
            "LOCATION": OperatorConfig("replace", {"new_value": "<LOCATION>"}),
            "DATE_TIME": OperatorConfig("replace", {"new_value": "<DATE_TIME>"}),
            "NRP": OperatorConfig("replace", {"new_value": "<NRP>"}),
            "IP_ADDRESS": OperatorConfig("replace", {"new_value": "<IP_ADDRESS>"}),
            "US_SSN": OperatorConfig("replace", {"new_value": "<SSN>"}),
            "US_PASSPORT": OperatorConfig("replace", {"new_value": "<PASSPORT>"}),
            "US_BANK_NUMBER": OperatorConfig("replace", {"new_value": "<BANK_NUMBER>"}),
            "IBAN_CODE": OperatorConfig("replace", {"new_value": "<IBAN>"}),
            "CRYPTO": OperatorConfig("replace", {"new_value": "<CRYPTO>"}),
            "MEDICAL_LICENSE": OperatorConfig("replace", {"new_value": "<MEDICAL_LICENSE>"}),
            "URL": OperatorConfig("replace", {"new_value": "<URL>"}),
        }

    def redact(self, text: str, language: str = "en") -> Tuple[str, Dict[str, Any]]:
        if not text or not text.strip():
            return text, {"entities": []}

        results = self.analyzer.analyze(text=text, language=language, entities=None)

        entities: List[Dict[str, Any]] = []
        for r in results:
            entities.append({
                "type": r.entity_type,
                "start": r.start,
                "end": r.end,
                "score": r.score,
                "text": text[r.start:r.end],
            })

        anonymized = self.anonymizer.anonymize(
            text=text,
            analyzer_results=results,
            operators=self.operators,
        )

        metadata = {
            "entities": entities,
            "original_length": len(text),
            "redacted_length": len(anonymized.text),
        }
        return anonymized.text, metadata
