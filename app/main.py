import os
import uuid
import shutil
from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List

from app.config import get_settings
from app.database import engine, Base, async_session_factory, Document, Extraction, FieldMetric
from app.celery_app import celery_app
from app.tasks import process_document

settings = get_settings()
os.makedirs(settings.upload_dir, exist_ok=True)

app = FastAPI(
    title="Enterprise IDP Engine",
    description="Deterministic, secure, human-in-the-loop document processing",
    version="1.0.0",
)


@app.on_event("startup")
async def startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


@app.post("/v1/documents/upload", status_code=202)
async def upload_document(file: UploadFile = File(...)):
    allowed = {".pdf", ".png", ".jpg", ".jpeg", ".tiff"}
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in allowed:
        raise HTTPException(400, f"Unsupported file type: {ext}")

    document_id = uuid.uuid4()
    file_path = os.path.join(settings.upload_dir, f"{document_id}{ext}")

    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    async with async_session_factory() as session:
        doc = Document(
            document_id=document_id,
            filename=file.filename,
            file_path=file_path,
            processing_status="PENDING",
        )
        session.add(doc)
        await session.commit()

    task = process_document.delay(str(document_id))

    async with async_session_factory() as session:
        result = await session.execute(
            select(Document).where(Document.document_id == document_id)
        )
        doc = result.scalar_one()
        doc.task_id = task.id
        await session.commit()

    return JSONResponse(
        status_code=202,
        content={
            "message": "Document accepted for processing",
            "document_id": str(document_id),
            "task_id": task.id,
            "status": "PENDING",
        },
    )


@app.get("/v1/documents/status/{document_id}")
async def get_status(document_id: str):
    async with async_session_factory() as session:
        result = await session.execute(
            select(Document).where(Document.document_id == document_id)
        )
        doc = result.scalar_one_or_none()
        if not doc:
            raise HTTPException(404, "Document not found")

        ex_result = await session.execute(
            select(Extraction).where(Extraction.document_id == document_id)
        )
        extraction = ex_result.scalar_one_or_none()

        response = {
            "document_id": str(doc.document_id),
            "filename": doc.filename,
            "processing_status": doc.processing_status,
            "upload_timestamp": doc.upload_timestamp.isoformat() if doc.upload_timestamp else None,
            "task_id": doc.task_id,
        }
        if extraction:
            response["extraction"] = {
                "extraction_id": str(extraction.extraction_id),
                "status": extraction.status,
                "overall_confidence": extraction.overall_confidence,
                "hitl_flag": extraction.hitl_flag,
                "extracted_data": extraction.extracted_data,
            }
        return response


@app.get("/v1/human-review/queue")
async def get_hitl_queue(limit: int = 50, offset: int = 0):
    async with async_session_factory() as session:
        result = await session.execute(
            select(Extraction)
            .where(Extraction.status == "REQUIRES_REVIEW")
            .order_by(Extraction.extraction_id)
            .limit(limit)
            .offset(offset)
        )
        extractions = result.scalars().all()

        queue = []
        for ex in extractions:
            metrics_result = await session.execute(
                select(FieldMetric).where(FieldMetric.extraction_id == ex.extraction_id)
            )
            metrics = metrics_result.scalars().all()

            queue.append({
                "extraction_id": str(ex.extraction_id),
                "document_id": str(ex.document_id),
                "overall_confidence": ex.overall_confidence,
                "extracted_data": ex.extracted_data,
                "low_confidence_fields": [
                    {
                        "field_name": m.field_name,
                        "confidence": m.field_confidence,
                        "explanation": m.explanation,
                    }
                    for m in metrics if m.field_confidence < settings.confidence_threshold
                ],
            })

        return {"total": len(queue), "items": queue}


@app.post("/v1/human-review/{extraction_id}/resolve")
async def resolve_hitl(extraction_id: str, corrected_data: dict):
    async with async_session_factory() as session:
        result = await session.execute(
            select(Extraction).where(Extraction.extraction_id == extraction_id)
        )
        extraction = result.scalar_one_or_none()
        if not extraction:
            raise HTTPException(404, "Extraction not found")

        extraction.extracted_data = corrected_data
        extraction.status = "APPROVED"
        extraction.hitl_flag = False
        await session.commit()

        doc_result = await session.execute(
            select(Document).where(Document.document_id == extraction.document_id)
        )
        doc = doc_result.scalar_one()
        doc.processing_status = "COMPLETED"
        await session.commit()

        return {
            "message": "Human review resolved successfully",
            "extraction_id": extraction_id,
            "status": "APPROVED",
        }


@app.get("/health")
async def health():
    return {"status": "healthy", "version": "1.0.0"}
