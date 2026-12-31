import threading
import traceback
import sqlite3
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Optional, List, Dict, Any

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, field_validator
from document_export import router as export_router
from config import SETTINGS
from database import TMDatabase
from quality import (
    validate_translation,
    advanced_quality_evaluation,
)
from input_processing import parse_file, segment_sentences


# ============================================================
# FastAPI Application
# ============================================================

app = FastAPI(
    title="TM + LLM Hybrid Translator API",
    description="Translation Memory + LLM Hybrid Translation System",
    version="1.0.0",
)

app.include_router(export_router)
# ============================================================
# CORS
# ============================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# Global Translator Engine
# ============================================================

_engine: Optional[Any] = None
_database: Optional[TMDatabase] = None

# Separate locks protect lazy initialization of the translator and database.
_translation_lock = threading.Lock()
_engine_init_lock = threading.Lock()
_database_init_lock = threading.Lock()


def engine() -> Any:
    """
    Initialize the full translator only when a translation/LLM operation
    actually needs it. Importing translator here keeps database-only API
    routes independent of PyTorch and Sentence Transformers.
    """
    global _engine, _database

    if _engine is None:
        with _engine_init_lock:
            if _engine is None:
                # Import lazily: translator imports embedding/model modules.
                from translator import HybridTranslator

                _engine = HybridTranslator()
                # Reuse the database instance owned by HybridTranslator.
                _database = _engine.db

    return _engine


def db() -> TMDatabase:
    """
    Return a database instance without initializing HybridTranslator,
    PyTorch, Sentence Transformers, or the embedding model.
    """
    global _database

    if _database is None:
        with _database_init_lock:
            if _database is None:
                _database = TMDatabase(SETTINGS.db_path)

    return _database


# ============================================================
# Request Models
# ============================================================

class TranslateRequest(BaseModel):
    source_text: str

    source_language: str = "English"

    target_language: str = "Hindi"

    domain: str = "general"

    sub_domain: Optional[str] = None

    target_audience: Optional[str] = None

    preferred_style: Optional[str] = None

    top_k: int = Field(
        default=5,
        ge=1,
        le=50,
    )

    force_llm: bool = False

    # Kept for frontend compatibility.
    # HybridTranslator currently decides TM usage internally.
    use_tm: bool = True

    # Optional grammatical-number assessment and correction.
    grammar_validation: bool = False

    # ---- Optional controls for spec sections 7.1, 9, 13 and 15 ----

    # Do not bypass the LLM on an exact TM match; adapt the stored
    # translation to the requested audience/style instead.
    contextual_adaptation: bool = False

    # Multiple Candidate Generation (1 = single translation).
    num_candidates: int = Field(
        default=1,
        ge=1,
        le=5,
    )

    # Draft and Post-Edit generation strategy.
    post_edit: bool = False

    # Back-translation, semantic similarity and LLM self-verification.
    deep_verification: bool = False

    # Also retrieve 'general' domain TM entries as a fallback.
    include_general_domain: bool = False

    # Metadata filters: min_quality, translator_id, reviewer_id,
    # source_document, dataset, client, project, document_type,
    # updated_after, updated_before.
    tm_filters: Optional[Dict[str, Any]] = None


class ValidateRequest(BaseModel):
    source: str

    target: str

    terms: List[Dict[str, Any]] = Field(
        default_factory=list
    )


class EvaluateRequest(BaseModel):
    source: str

    target: str

    reference: str = ""

    source_language: str = "English"

    target_language: str = "Hindi"

    run_comet: bool = True

    run_cometkiwi: bool = True

    run_bertscore: bool = True

    # BLEU, chrF++, and TER can be selected independently.
    run_bleu: bool = True

    run_chrf: bool = True

    run_ter: bool = True

    run_llm_mqm: bool = True


class TMRequest(BaseModel):
    source_text: str

    target_text: str

    source_language: str = "English"

    target_language: str = "Hindi"

    domain: str = Field(
        ...,
        min_length=1,
    )

    quality_score: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
    )

    status: str = "approved"

    @field_validator("domain")
    @classmethod
    def validate_domain(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Domain is required.")

        return value


class TMMetadataRequest(BaseModel):
    client: Optional[str] = None

    project: Optional[str] = None

    document_type: Optional[str] = None

    translator_id: Optional[str] = None

    source_document: Optional[str] = None

    dataset: Optional[str] = None


class TermRequest(BaseModel):
    source_term: str

    target_term: str

    source_language: str = "English"

    target_language: str = "Hindi"

    domain: str = "general"

    mode: str = "strict"

    # Optional terminology record fields (spec section 11). They default
    # to None so an update from a client that does not send them leaves
    # the stored values unchanged. Separate several alternative or
    # forbidden translations with ";".
    definition: Optional[str] = None

    alternative_translation: Optional[str] = None

    forbidden_translation: Optional[str] = None

    grammatical_info: Optional[str] = None

    example_sentence: Optional[str] = None

    status: Optional[str] = None


# ============================================================
# Root
# ============================================================

@app.get("/")
def root():
    return {
        "name": "TM + LLM Hybrid Translator API",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
    }


# ============================================================
# Health Check
# ============================================================

@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "TM + LLM Hybrid Translator API",
    }


# ============================================================
# Meta Information
# ============================================================

@app.get("/api/meta")
def meta():

    settings = SETTINGS

    return {
        "llm_model": getattr(
            settings,
            "llm_model",
            "",
        ),

        "embedding_model": getattr(
            settings,
            "embedding_model",
            "",
        ),

        "top_k": getattr(
            settings,
            "top_k",
            5,
        ),

        # Keep this endpoint independent of importing translator.py,
        # which may load PyTorch/Sentence Transformers.
        "tm_min_relevance": getattr(
            settings,
            "tm_min_relevance",
            0.70,
        ),
    }


# ============================================================
# Dashboard
# ============================================================

@app.get("/api/dashboard")
def dashboard():

    connection = db().connect()

    try:

        tm_count = connection.execute(
            """
            SELECT COUNT(*) AS c
            FROM translation_units
            """
        ).fetchone()["c"]

        terminology_count = connection.execute(
            """
            SELECT COUNT(*) AS c
            FROM terminology
            """
        ).fetchone()["c"]

        pending_review = connection.execute(
            """
            SELECT COUNT(*) AS c
            FROM translation_units
            WHERE status IN ('provisional', 'reviewed')
            """
        ).fetchone()["c"]

        average_quality = connection.execute(
            """
            SELECT AVG(quality_score) AS a
            FROM translation_units
            WHERE quality_score IS NOT NULL
            """
        ).fetchone()["a"]

        recent_tm = [
            dict(row)
            for row in connection.execute(
                """
                SELECT *
                FROM translation_units
                ORDER BY updated_at DESC, id DESC
                LIMIT 6
                """
            ).fetchall()
        ]

        return {
            "tm_count": tm_count,
            "terminology_count": terminology_count,
            "pending_review": pending_review,
            "average_quality": average_quality,
            "recent_tm": recent_tm,
        }

    finally:
        connection.close()


# ============================================================
# Translation
# ============================================================

@app.post("/api/translate")
def translate(req: TranslateRequest):

    if not req.source_text.strip():

        raise HTTPException(
            status_code=400,
            detail="source_text cannot be empty",
        )

    try:

        # The translator instance is shared by requests. Protect the setting
        # and translation call together so concurrent requests cannot switch
        # grammar validation midway through another translation.
        with _translation_lock:

            translator = engine()
            translator.grammar_validation = req.grammar_validation

            result = translator.translate(
                source_text=req.source_text,
                source_language=req.source_language,
                target_language=req.target_language,
                domain=req.domain,
                top_k=req.top_k,
                force_llm=req.force_llm,
                target_audience=req.target_audience,
                preferred_style=req.preferred_style,
                contextual_adaptation=req.contextual_adaptation,
                num_candidates=req.num_candidates,
                post_edit=req.post_edit,
                deep_verification=req.deep_verification,
                include_general_domain=req.include_general_domain,
                tm_filters=req.tm_filters,
            )

        return result

    except Exception as exc:
        traceback.print_exc()

        raise HTTPException(
            status_code=500,
            detail=str(exc),
        )


# ============================================================
# Basic Quality Validation
# ============================================================

@app.post("/api/quality/validate")
def validate(req: ValidateRequest):

    if not req.source.strip():

        raise HTTPException(
            status_code=400,
            detail="source cannot be empty",
        )

    if not req.target.strip():

        raise HTTPException(
            status_code=400,
            detail="target cannot be empty",
        )

    try:

        result = validate_translation(
            req.source,
            req.target,
            req.terms,
        )

        return {
            "success": True,
            "quality": result,
        }

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail=str(exc),
        )


# ============================================================
# Advanced Quality Evaluation
# ============================================================

@app.post("/api/quality/evaluate")
def evaluate(req: EvaluateRequest):

    try:

        def llm_generate(prompt: str):
            system = (
                "You are an expert translation quality evaluator. "
                "Evaluate the translation using MQM-style error analysis. "
                "Return only valid JSON."
            )

            return engine().llm.generate(
                system,
                prompt,
                max_new_tokens=min(
                    getattr(
                        SETTINGS,
                        "max_new_tokens",
                        512
                    ),
                    512,
                ),
                temperature=0.0,
            )

        return advanced_quality_evaluation(
            source=req.source,
            target=req.target,
            reference=req.reference,
            source_language=req.source_language,
            target_language=req.target_language,
            run_comet=req.run_comet,
            run_cometkiwi=req.run_cometkiwi,
            run_bertscore=req.run_bertscore,
            run_bleu=req.run_bleu,
            run_chrf=req.run_chrf,
            run_ter=req.run_ter,
            run_llm_mqm=req.run_llm_mqm,
            llm_callable=llm_generate,
            llm_model=getattr(
                SETTINGS,
                "llm_model",
                ""
            ),
        )

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=str(e)
        )

# ============================================================
# Translation Memory - GET
# ============================================================

@app.get("/api/tm")
def get_tm(
    q: str = "",
    source_language: str = "",
    target_language: str = "",
    domain: str = "",
    status: str = "",
    language: str = "",
    page: int = 1,
    page_size: int = 25,
):
    if page < 1:
        raise HTTPException(
            status_code=400,
            detail="page must be at least 1",
        )

    if not 1 <= page_size <= 100:
        raise HTTPException(
            status_code=400,
            detail="page_size must be between 1 and 100",
        )

    connection = db().connect()

    try:
        clauses = []
        params = []

        if source_language:
            clauses.append("source_language = ?")
            params.append(source_language)

        if target_language:
            clauses.append("target_language = ?")
            params.append(target_language)

        if domain and domain.lower() not in ("all", "general"):
            clauses.append("LOWER(TRIM(domain)) = LOWER(TRIM(?))")
            params.append(domain.strip())

        if status and status.lower() != "all":
            clauses.append("LOWER(TRIM(status)) = LOWER(TRIM(?))")
            params.append(status.strip())

        if language and language.lower() != "all":
            clauses.append(
                "(source_language = ? OR target_language = ?)"
            )
            params.extend([language, language])

        if q.strip():
            search = q.strip()
            search_clauses = [
                "LOWER(source_text) LIKE LOWER(?)",
                "LOWER(target_text) LIKE LOWER(?)",
            ]
            search_params = [
                f"%{search}%",
                f"%{search}%",
            ]

            if search.isdigit():
                search_clauses.append("id = ?")
                search_params.append(int(search))

            clauses.append(
                "(" + " OR ".join(search_clauses) + ")"
            )
            params.extend(search_params)

        where_sql = (
            " WHERE " + " AND ".join(clauses)
            if clauses
            else ""
        )

        total = connection.execute(
            "SELECT COUNT(*) FROM translation_units"
            + where_sql,
            params,
        ).fetchone()[0]

        offset = (page - 1) * page_size

        rows = connection.execute(
            """
            SELECT *
            FROM translation_units
            """
            + where_sql
            + """
            ORDER BY updated_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            params + [page_size, offset],
        ).fetchall()

        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size,
        }

    finally:
        connection.close()


# ============================================================
# Translation Memory - GET Single Entry
# ============================================================

@app.get("/api/tm/{tm_id}")
def get_tm_entry(tm_id: int):

    connection = db().connect()

    try:

        row = connection.execute(
            """
            SELECT *
            FROM translation_units
            WHERE id = ?
            """,
            (tm_id,),
        ).fetchone()

        if not row:

            raise HTTPException(
                status_code=404,
                detail="TM entry not found",
            )

        return {
            "item": dict(row)
        }

    finally:

        connection.close()


# ============================================================
# Translation Memory - POST
# ============================================================

@app.post("/api/tm")
def add_tm(req: TMRequest):

    if not req.source_text.strip():

        raise HTTPException(
            status_code=400,
            detail="source_text cannot be empty",
        )

    if not req.target_text.strip():

        raise HTTPException(
            status_code=400,
            detail="target_text cannot be empty",
        )

    try:

        # Prefer HybridTranslator method because it can
        # synchronize the SQLite database and FAISS store.

        if hasattr(
            engine(),
            "add_tm_entry",
        ):

            tm_id = engine().add_tm_entry(
                req.source_text,
                req.target_text,
                req.source_language,
                req.target_language,
                req.domain,
                req.quality_score,
                req.status,
            )

        else:

            tm_id = db().replace_translation(
                req.source_text,
                req.target_text,
                req.source_language,
                req.target_language,
                req.domain,
                req.quality_score,
                req.status,
            )

        return {
            "success": True,
            "id": tm_id,
            "message": "Translation Memory entry saved",
        }

    except Exception as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ============================================================
# Translation Memory - PUT
# ============================================================


@app.put("/api/tm/{tm_id}")
def update_tm(tm_id: int, req: TMRequest):
    try:
        updated = db().update_translation_by_id(
            tm_id=tm_id,
            source_text=req.source_text,
            target_text=req.target_text,
            source_language=req.source_language,
            target_language=req.target_language,
            domain=req.domain,
            quality_score=req.quality_score,
            status=req.status,
        )

        try:
            engine()._index_translation(tm_id, req.source_text)
        except Exception as exc:
            print(f"[TM index] re-index failed: {exc}")

        if not updated:
            raise HTTPException(
                status_code=404,
                detail="Translation Memory entry not found.",
            )

        return {
            "message": "Translation Memory entry updated successfully.",
            "id": tm_id,
        }

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc


# ============================================================
# Translation Memory - PATCH metadata (spec section 9)
# ============================================================

@app.patch("/api/tm/{tm_id}/metadata")
def update_tm_metadata(tm_id: int, req: TMMetadataRequest):

    fields = {
        key: value
        for key, value in req.model_dump().items()
        if value is not None
    }

    if not fields:
        raise HTTPException(
            status_code=400,
            detail="No metadata supplied",
        )

    if not db().set_tm_metadata(tm_id, **fields):
        raise HTTPException(
            status_code=404,
            detail="TM entry not found",
        )

    return {
        "success": True,
        "id": tm_id,
        "updated": list(fields.keys()),
    }


# ============================================================
# Translation Memory - DELETE
# ============================================================

@app.delete("/api/tm/{tm_id}")
def delete_tm(tm_id: int):

    connection = db().connect()

    try:

        cursor = connection.execute(
            """
            DELETE FROM translation_units
            WHERE id = ?
            """,
            (tm_id,),
        )

        if cursor.rowcount == 0:

            raise HTTPException(
                status_code=404,
                detail="TM entry not found",
            )

        connection.commit()

        try:
            engine().vector_store.remove([tm_id])
            engine().vector_store.save()
        except Exception as exc:
            print(f"[TM index] remove failed: {exc}")

        return {
            "success": True,
            "deleted": tm_id,
        }

    finally:

        connection.close()


# ============================================================
# Terminology - GET
# ============================================================

@app.get("/api/terminology")
def get_terminology(
    q: str = "",
    source_language: str = "",
    target_language: str = "",
    domain: str = "",
    status: str = "",
):

    connection = db().connect()

    try:

        clauses = []

        params = []

        # ----------------------------------------------------
        # Language filters
        # ----------------------------------------------------

        if source_language:

            clauses.append(
                "source_language = ?"
            )

            params.append(
                source_language
            )

        if target_language:

            clauses.append(
                "target_language = ?"
            )

            params.append(
                target_language
            )

        # ----------------------------------------------------
        # Domain filter
        # ----------------------------------------------------

        if domain and domain.lower() != "all":
            clauses.append("LOWER(TRIM(domain)) = LOWER(TRIM(?))")
            params.append(domain)

        if status and status.lower() != "all":
            clauses.append("LOWER(TRIM(status)) = LOWER(TRIM(?))")
            params.append(status)

        # ----------------------------------------------------
        # Search
        # ----------------------------------------------------

        if q:
            clauses.append(
                """
                (
                    LOWER(source_term) LIKE ?
                    OR LOWER(target_term) LIKE ?
                    OR LOWER(COALESCE(definition, '')) LIKE ?
                    OR LOWER(COALESCE(example_sentence, '')) LIKE ?
                    OR LOWER(COALESCE(alternative_translation, '')) LIKE ?
                )
                """
            )
            params.extend([f"%{q.lower()}%"] * 5)
            
        # ----------------------------------------------------
        # SQL
        # ----------------------------------------------------

        sql = (
            "SELECT * FROM terminology"
            +
            (
                " WHERE "
                + " AND ".join(clauses)
                if clauses
                else ""
            )
            +
            " ORDER BY id DESC"
        )

        rows = connection.execute(
            sql,
            params,
        ).fetchall()

        return {
            "items": [
                dict(row)
                for row in rows
            ]
        }

    finally:

        connection.close()


# ============================================================
# Terminology - GET Single
# ============================================================

@app.get("/api/terminology/{term_id}")
def get_term(term_id: int):

    connection = db().connect()

    try:

        row = connection.execute(
            """
            SELECT *
            FROM terminology
            WHERE id = ?
            """,
            (term_id,),
        ).fetchone()

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Term not found",
            )

        return {
            "item": dict(row)
        }

    finally:

        connection.close()


# ============================================================
# Terminology - POST
# ============================================================

@app.post("/api/terminology")
def add_term(req: TermRequest):

    if not req.source_term.strip():

        raise HTTPException(
            status_code=400,
            detail="source_term cannot be empty",
        )

    if not req.target_term.strip():

        raise HTTPException(
            status_code=400,
            detail="target_term cannot be empty",
        )

    allowed_modes = {
        "strict",
        "preferred",
        "advisory",
    }

    if req.mode not in allowed_modes:

        raise HTTPException(
            status_code=400,
            detail=(
                "mode must be one of: "
                "strict, preferred, advisory"
            ),
        )

    try:

        term_id = db().add_term(
            req.source_term,
            req.target_term,
            req.source_language,
            req.target_language,
            req.domain,
            req.mode,
            req.definition or "",
            req.alternative_translation or "",
            req.forbidden_translation or "",
            req.grammatical_info or "",
            req.example_sentence or "",
            req.status or "approved",
        )

        return {
            "success": True,
            "id": term_id,
            "message": "Terminology saved",
        }

    except Exception as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ============================================================
# Terminology - PUT
# ============================================================

@app.put("/api/terminology/{term_id}")
def update_term(term_id: int, req: TermRequest):

    source_term = " ".join((req.source_term or "").strip().split())
    target_term = (req.target_term or "").strip()
    source_language = (req.source_language or "").strip()
    target_language = (req.target_language or "").strip()
    domain = (req.domain or "general").strip() or "general"

    if not source_term or not target_term:
        raise HTTPException(status_code=400,
            detail="Source term and target term are required.")

    if source_language.casefold() == target_language.casefold():
        raise HTTPException(status_code=400,
            detail="Source and target language must be different.")

    if req.mode not in {"strict", "preferred", "advisory"}:
        raise HTTPException(status_code=400,
            detail="mode must be one of: strict, preferred, advisory")

    if req.status is not None and req.status not in {
        "draft", "pending", "approved", "rejected", "deprecated"
    }:
        raise HTTPException(status_code=400, detail="Invalid status.")

    connection = db().connect()

    try:
        if not connection.execute(
            "SELECT 1 FROM terminology WHERE id = ?", (term_id,)
        ).fetchone():
            raise HTTPException(status_code=404, detail="Term not found")

        duplicate = connection.execute(
            """
            SELECT id FROM terminology
            WHERE LOWER(TRIM(source_term)) = LOWER(?)
              AND LOWER(TRIM(source_language)) = LOWER(?)
              AND LOWER(TRIM(target_language)) = LOWER(?)
              AND LOWER(TRIM(domain)) = LOWER(?)
              AND id != ?
            """,
            (source_term, source_language, target_language, domain, term_id),
        ).fetchone()

        if duplicate:
            raise HTTPException(status_code=409,
                detail="Another term with the same source term, language pair "
                       "and domain already exists.")

        connection.execute(
            """
            UPDATE terminology
            SET source_term = ?, target_term = ?, source_language = ?,
                target_language = ?, domain = ?, mode = ?,
                definition = COALESCE(?, definition),
                alternative_translation = COALESCE(?, alternative_translation),
                forbidden_translation = COALESCE(?, forbidden_translation),
                grammatical_info = COALESCE(?, grammatical_info),
                example_sentence = COALESCE(?, example_sentence),
                status = COALESCE(?, status),
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (source_term, target_term, source_language, target_language,
             domain, req.mode, req.definition, req.alternative_translation,
             req.forbidden_translation, req.grammatical_info,
             req.example_sentence, req.status, term_id),
        )
        connection.commit()

        return {"success": True, "id": term_id, "message": "Terminology updated"}

    except HTTPException:
        raise
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    finally:
        connection.close()


# ============================================================
# Terminology - DELETE
# ============================================================

@app.delete("/api/terminology/{term_id}")
def delete_term(term_id: int):

    connection = db().connect()

    try:

        row = connection.execute(
            """
            SELECT id
            FROM terminology
            WHERE id = ?
            """,
            (term_id,),
        ).fetchone()

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Term not found",
            )

        connection.execute(
            """
            DELETE FROM terminology
            WHERE id = ?
            """,
            (term_id,),
        )

        connection.commit()

        return {
            "success": True,
            "deleted": term_id,
        }

    finally:

        connection.close()


# ============================================================
# Review - GET
# ============================================================

@app.get("/api/review")
def review():

    connection = db().connect()

    try:

        rows = connection.execute(
            """
            SELECT *
            FROM translation_units
            WHERE status IN ('provisional', 'reviewed')
            ORDER BY updated_at DESC, id DESC
            """
        ).fetchall()

        return {
            "items": [
                dict(row)
                for row in rows
            ]
        }

    finally:

        connection.close()


# ============================================================
# Review - APPROVE
# ============================================================

@app.post("/api/review/approve")
def approve(req: TMRequest):

    try:

        if hasattr(
            engine(),
            "approve_translation",
        ):

            tm_id = engine().approve_translation(
                req.source_text,
                req.target_text,
                req.source_language,
                req.target_language,
                req.domain,
                req.quality_score,
                "approved",
                None,
                "reviewer",
            )

        else:

            tm_id = db().replace_translation(
                req.source_text,
                req.target_text,
                req.source_language,
                req.target_language,
                req.domain,
                req.quality_score,
                "approved",
                None,
                "reviewer",
            )

        return {
            "success": True,
            "id": tm_id,
            "status": "approved",
        }

    except Exception as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ============================================================
# Review - APPROVE BY ID
# ============================================================

@app.post("/api/review/{tm_id}/approve")
def approve_by_id(tm_id: int):

    connection = db().connect()

    try:

        row = connection.execute(
            """
            SELECT *
            FROM translation_units
            WHERE id = ?
            """,
            (tm_id,),
        ).fetchone()

        if not row:

            raise HTTPException(
                status_code=404,
                detail="Translation not found",
            )

        source_text = row["source_text"]
        target_text = row["target_text"]
        source_language = row["source_language"]
        target_language = row["target_language"]
        domain = row["domain"]
        quality_score = row["quality_score"]

    finally:

        connection.close()

    try:

        if hasattr(
            engine(),
            "approve_translation",
        ):

            approved_id = engine().approve_translation(
                source_text,
                target_text,
                source_language,
                target_language,
                domain,
                quality_score,
                "approved",
                None,
                "reviewer",
            )

        else:

            approved_id = db().replace_translation(
                source_text,
                target_text,
                source_language,
                target_language,
                domain,
                quality_score,
                "approved",
                None,
                "reviewer",
            )

        return {
            "success": True,
            "id": approved_id,
            "status": "approved",
        }

    except Exception as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )


# ============================================================
# Review - REJECT
# ============================================================

@app.post("/api/review/reject")
def reject(req: TMRequest):

    connection = db().connect()

    try:

        cursor = connection.execute(
            """
            UPDATE translation_units
            SET
                status = 'rejected',
                updated_at = CURRENT_TIMESTAMP
            WHERE source_text = ?
              AND source_language = ?
              AND target_language = ?
              AND domain = ?
            """,
            (
                req.source_text,
                req.source_language,
                req.target_language,
                req.domain,
            ),
        )

        if cursor.rowcount == 0:

            raise HTTPException(
                status_code=404,
                detail="Translation not found",
            )

        connection.commit()

        return {
            "success": True,
            "status": "rejected",
        }

    finally:

        connection.close()


# ============================================================
# Review - REJECT BY ID
# ============================================================

@app.post("/api/review/{tm_id}/reject")
def reject_by_id(tm_id: int):

    connection = db().connect()

    try:

        cursor = connection.execute(
            """
            UPDATE translation_units
            SET
                status = 'rejected',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (tm_id,),
        )

        if cursor.rowcount == 0:

            raise HTTPException(
                status_code=404,
                detail="Translation not found",
            )

        connection.commit()

        return {
            "success": True,
            "id": tm_id,
            "status": "rejected",
        }

    finally:

        connection.close()


# ============================================================
# Document Upload
# ============================================================

@app.post("/api/documents/upload")
async def upload_document(
    file: UploadFile = File(...)
):

    filename = file.filename or ""

    suffix = Path(filename).suffix.lower()

    if not suffix:

        raise HTTPException(
            status_code=400,
            detail="File extension required",
        )

    supported_extensions = {
        ".txt",
        ".docx",
        ".pdf",
        ".csv",
        ".xlsx",
        ".xls",
    }

    if suffix not in supported_extensions:

        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported file type. "
                "Supported types: "
                "TXT, DOCX, PDF, CSV, XLSX, XLS"
            ),
        )

    data = await file.read()

    if not data:

        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty",
        )

    path = None

    try:

        with NamedTemporaryFile(
            suffix=suffix,
            delete=False,
        ) as tmp:

            tmp.write(data)

            path = tmp.name

        # ----------------------------------------------------
        # Parse document
        # ----------------------------------------------------

        text = parse_file(path)

        if text is None:

            text = ""

        text = str(text)

        # ----------------------------------------------------
        # Segment document
        # ----------------------------------------------------

        try:

            segments = segment_sentences(
                text
            )

        except TypeError:

            segments = segment_sentences(
                text,
                "English",
            )

        return {
            "success": True,
            "filename": filename,
            "text": text,
            "characters": len(text),
            "segments": segments,
            "segment_count": len(segments),
        }

    except HTTPException:
        raise

    except Exception as exc:

        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    finally:

        if path:

            try:

                Path(path).unlink(
                    missing_ok=True
                )

            except Exception:

                pass


# ============================================================
# Run with:
#
# uvicorn backend:app --reload
#
# ============================================================

if __name__ == "__main__":

    import uvicorn

    uvicorn.run(
        "backend:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
    )