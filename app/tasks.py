from celery import shared_task
from asgiref.sync import async_to_sync
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.celery_app import celery_app
from app.database import async_session_factory, Document, Extraction, FieldMetric
from app.services.document_parser import DocumentParser
from app.services.pii_redaction import PIIRedactionService
from app.services.extraction import ExtractionService, ExtractionRetryError
from app.services.confidence import ConfidenceService
from app.schemas.invoice import InvoiceSchema


async def _update_document_status(document_id: str, status: str) -> None:
    async with async_session_factory() as session:
        result = await session.execute(
            select(Document).where(Document.document_id == document_id)
        )
        doc = result.scalar_one_or_none()
        if doc:
            doc.processing_status = status
            await session.commit()


async def _get_document(document_id: str) -> Document:
    async with async_session_factory() as session:
        result = await session.execute(
            select(Document).where(Document.document_id == document_id)
        )
        return result.scalar_one()


async def _save_extraction(
    document_id: str,
    extracted_data: dict,
    overall_confidence: float,
    hitl_flag: bool,
    status: str,
    field_scores: dict,
) -> str:
    async with async_session_factory() as session:
        extraction = Extraction(
            document_id=document_id,
            extracted_data=extracted_data,
            overall_confidence=overall_confidence,
            hitl_flag=hitl_flag,
            status=status,
        )
        session.add(extraction)
        await session.flush()

        for field_name, score_data in field_scores.items():
            metric = FieldMetric(
                extraction_id=extraction.extraction_id,
                field_name=field_name,
                field_confidence=score_data["confidence"],
                explanation=score_data.get("explanation", ""),
            )
            session.add(metric)

        await session.commit()
        return str(extraction.extraction_id)


@celery_app.task(bind=True, max_retries=3)
def process_document(self, document_id: str):
    try:
        # 1. Mark processing
        async_to_sync(_update_document_status)(document_id, "PROCESSING")

        # 2. Retrieve document record
        doc = async_to_sync(_get_document)(document_id)
        file_path = doc.file_path

        # 3. Parse (OCR + optional LayoutLMv3)
        parser = DocumentParser()
        parsed = parser.parse(file_path)
        raw_text = parsed["text"]
        layout_info = parsed.get("layout", [])

        # 4. PII Redaction
        pii_service = PIIRedactionService()
        redacted_text, pii_meta = pii_service.redact(raw_text)

        # 5. LLM Extraction with explicit validate-repair-retry
        extraction_service = ExtractionService()
        schema = InvoiceSchema  # Future: route by document classification

        extracted_data, retry_count, raw_completion = extraction_service.extract(
            redacted_text=redacted_text,
            layout_info=layout_info,
            schema=schema,
            max_retries=3,
        )

        # 6. Confidence scoring
        confidence_service = ConfidenceService()
        overall_confidence, field_scores = confidence_service.score(
            extracted_data=extracted_data,
            raw_completion=raw_completion,
            source_text=raw_text,
            redacted_text=redacted_text,
        )

        # 7. HITL routing decision
        hitl_flag = confidence_service.should_route_to_hitl(overall_confidence, field_scores)
        status = "REQUIRES_REVIEW" if hitl_flag else "COMPLETED"

        # 8. Persist extraction + metrics
        extraction_id = async_to_sync(_save_extraction)(
            document_id=document_id,
            extracted_data=extracted_data.model_dump(),
            overall_confidence=overall_confidence,
            hitl_flag=hitl_flag,
            status=status,
            field_scores=field_scores,
        )

        # 9. Finalize document status
        async_to_sync(_update_document_status)(document_id, status)

        return {
            "document_id": document_id,
            "extraction_id": extraction_id,
            "status": status,
            "confidence": overall_confidence,
            "hitl": hitl_flag,
            "retries": retry_count,
        }

    except ExtractionRetryError as exc:
        async_to_sync(_update_document_status)(document_id, "FAILED")
        raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))
    except Exception as exc:
        async_to_sync(_update_document_status)(document_id, "FAILED")
        raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))
