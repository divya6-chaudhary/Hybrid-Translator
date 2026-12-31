import sqlite3
from pathlib import Path
from typing import Optional


SCHEMA = """
CREATE TABLE IF NOT EXISTS translation_units (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_text TEXT NOT NULL,
    target_text TEXT NOT NULL,
    source_language TEXT NOT NULL,
    target_language TEXT NOT NULL,
    domain TEXT DEFAULT 'general',
    quality_score REAL DEFAULT 1.0,
    status TEXT DEFAULT 'approved',
    translator_id TEXT,
    reviewer_id TEXT,
    source_document TEXT,
    version INTEGER DEFAULT 1,
    usage_count INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_text, target_text, source_language, target_language, domain)
);

CREATE TABLE IF NOT EXISTS terminology (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_term TEXT NOT NULL,
    target_term TEXT NOT NULL,
    source_language TEXT NOT NULL,
    target_language TEXT NOT NULL,
    domain TEXT DEFAULT 'general',
    mode TEXT DEFAULT 'strict',
    definition TEXT DEFAULT '',
    alternative_translation TEXT DEFAULT '',
    forbidden_translation TEXT DEFAULT '',
    grammatical_info TEXT DEFAULT '',
    example_sentence TEXT DEFAULT '',
    status TEXT DEFAULT 'approved',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source_term, source_language, target_language, domain)
);

CREATE INDEX IF NOT EXISTS idx_tu_src_lower ON translation_units(LOWER(TRIM(source_text)));

CREATE TRIGGER IF NOT EXISTS terminology_distinct_lang_insert
BEFORE INSERT ON terminology
WHEN LOWER(TRIM(NEW.source_language)) = LOWER(TRIM(NEW.target_language))
BEGIN
    SELECT RAISE(ABORT, 'Source and target language must be different.');
END;

CREATE TRIGGER IF NOT EXISTS terminology_distinct_lang_update
BEFORE UPDATE ON terminology
WHEN LOWER(TRIM(NEW.source_language)) = LOWER(TRIM(NEW.target_language))
BEGIN
    SELECT RAISE(ABORT, 'Source and target language must be different.');
END;
"""

TERMINOLOGY_MODES = (
    "strict",
    "preferred",
    "advisory",
)


# Migration for older terminology databases
_TERM_MIGRATIONS = [
    ("mode", "TEXT DEFAULT 'strict'"),
    ("definition", "TEXT DEFAULT ''"),
    ("alternative_translation", "TEXT DEFAULT ''"),
    ("forbidden_translation", "TEXT DEFAULT ''"),
    ("grammatical_info", "TEXT DEFAULT ''"),
    ("example_sentence", "TEXT DEFAULT ''"),
    ("status", "TEXT DEFAULT 'approved'"),
    ("created_at", "TIMESTAMP"),
    ("updated_at", "TIMESTAMP"),
]

# Migrations for translation_units
_MIGRATIONS = [
    ("translator_id", "TEXT"),
    ("reviewer_id", "TEXT"),
    ("source_document", "TEXT"),
    ("version", "INTEGER DEFAULT 1"),
    ("usage_count", "INTEGER DEFAULT 0"),
    ("updated_at", "TIMESTAMP"),
    ("sub_domain", "TEXT"),
    ("dataset", "TEXT"),
    ("source_id", "TEXT"),
    ("source_url", "TEXT"),
    # Metadata-based filtering (spec section 9)
    ("client", "TEXT"),
    ("project", "TEXT"),
    ("document_type", "TEXT"),
]


class TMDatabase:

    # Columns that may be used as exact-match metadata filters (whitelist).
    _EQ_FILTERS = (
        "translator_id",
        "reviewer_id",
        "source_document",
        "dataset",
        "client",
        "project",
        "document_type",
    )

    # Columns that set_tm_metadata() may update (whitelist).
    _METADATA_COLUMNS = (
        "client",
        "project",
        "document_type",
        "translator_id",
        "source_document",
        "dataset",
    )

    def __init__(self, db_path: str):
        self.db_path = db_path

        Path(db_path).parent.mkdir(
            parents=True,
            exist_ok=True
        )

        self._init_db()

    # ---------------------------------------------------------
    # CONNECTION
    # ---------------------------------------------------------

    def connect(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        return con

    # ---------------------------------------------------------
    # DATABASE INITIALIZATION / MIGRATION
    # ---------------------------------------------------------

    def _init_db(self):

        with self.connect() as con:

            con.executescript(SCHEMA)

            # -----------------------------
            # translation_units migration
            # -----------------------------

            cols = [
                r["name"]
                for r in con.execute(
                    "PRAGMA table_info(translation_units)"
                ).fetchall()
            ]

            for col_name, col_def in _MIGRATIONS:

                if col_name not in cols:

                    con.execute(
                        f"""
                        ALTER TABLE translation_units
                        ADD COLUMN {col_name} {col_def}
                        """
                    )

            # Backfill updated_at
            if "updated_at" in [
                r["name"]
                for r in con.execute(
                    "PRAGMA table_info(translation_units)"
                ).fetchall()
            ]:

                con.execute(
                    """
                    UPDATE translation_units
                    SET updated_at = created_at
                    WHERE updated_at IS NULL
                    """
                )

            # -----------------------------
            # terminology migration
            # -----------------------------

            self._migrate_terminology_table(con)

            # -----------------------------
            # Remove legacy embedding column
            # -----------------------------

            cols = [
                r["name"]
                for r in con.execute(
                    "PRAGMA table_info(translation_units)"
                ).fetchall()
            ]

            if "embedding" in cols:

                try:
                    con.execute(
                        """
                        ALTER TABLE translation_units
                        DROP COLUMN embedding
                        """
                    )

                except sqlite3.OperationalError:
                    # Older SQLite versions
                    pass

    def _migrate_terminology_table(self, con):

        term_cols = [
            r["name"]
            for r in con.execute(
                "PRAGMA table_info(terminology)"
            ).fetchall()
        ]

        had_old_strict_column = "strict" in term_cols

        for col_name, col_def in _TERM_MIGRATIONS:

            if col_name not in term_cols:

                con.execute(
                    f"""
                    ALTER TABLE terminology
                    ADD COLUMN {col_name} {col_def}
                    """
                )

        # Convert old boolean strict column
        if had_old_strict_column:

            con.execute(
                """
                UPDATE terminology
                SET mode = 'advisory'
                WHERE strict = 0
                AND mode = 'strict'
                """
            )

            try:
                con.execute(
                    """
                    ALTER TABLE terminology
                    DROP COLUMN strict
                    """
                )

            except sqlite3.OperationalError:
                pass

    # =========================================================
    # TRANSLATION MEMORY - WRITE OPERATIONS
    # =========================================================

    def add_translation(
        self,
        source_text: str,
        target_text: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
        quality_score: float = 1.0,
        status: str = "approved",
        translator_id: Optional[str] = None,
        reviewer_id: Optional[str] = None,
        source_document: Optional[str] = None,
    ) -> int:

        source_text = source_text.strip()
        target_text = target_text.strip()

        with self.connect() as con:

            cur = con.execute(
                """
                INSERT OR IGNORE INTO translation_units
                (
                    source_text,
                    target_text,
                    source_language,
                    target_language,
                    domain,
                    quality_score,
                    status,
                    translator_id,
                    reviewer_id,
                    source_document,
                    updated_at
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    CURRENT_TIMESTAMP
                )
                """,
                (
                    source_text,
                    target_text,
                    source_language,
                    target_language,
                    domain,
                    float(quality_score),
                    status,
                    translator_id,
                    reviewer_id,
                    source_document,
                ),
            )

            if cur.lastrowid:
                return cur.lastrowid

            row = con.execute(
                """
                SELECT id
                FROM translation_units
                WHERE source_text = ?
                AND target_text = ?
                AND source_language = ?
                AND target_language = ?
                AND domain = ?
                """,
                (
                    source_text,
                    target_text,
                    source_language,
                    target_language,
                    domain,
                ),
            ).fetchone()

            return row["id"] if row else None

    def replace_translation(
        self,
        source_text: str,
        target_text: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
        quality_score: float = 1.0,
        status: str = "approved",
        translator_id: Optional[str] = None,
        reviewer_id: Optional[str] = None,
    ) -> int:

        source_text = source_text.strip()
        target_text = target_text.strip()

        with self.connect() as con:

            existing = con.execute(
                """
                SELECT id, version
                FROM translation_units
                WHERE source_text = ?
                AND source_language = ?
                AND target_language = ?
                AND domain = ?
                """,
                (
                    source_text,
                    source_language,
                    target_language,
                    domain,
                ),
            ).fetchone()

            if existing:

                con.execute(
                    """
                    UPDATE translation_units
                    SET
                        target_text = ?,
                        quality_score = ?,
                        status = ?,
                        version = ?,
                        translator_id = COALESCE(
                            ?, translator_id
                        ),
                        reviewer_id = COALESCE(
                            ?, reviewer_id
                        ),
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (
                        target_text,
                        float(quality_score),
                        status,
                        existing["version"] + 1,
                        translator_id,
                        reviewer_id,
                        existing["id"],
                    ),
                )

                return existing["id"]

            cur = con.execute(
                """
                INSERT INTO translation_units
                (
                    source_text,
                    target_text,
                    source_language,
                    target_language,
                    domain,
                    quality_score,
                    status,
                    translator_id,
                    reviewer_id,
                    updated_at
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    CURRENT_TIMESTAMP
                )
                """,
                (
                    source_text,
                    target_text,
                    source_language,
                    target_language,
                    domain,
                    float(quality_score),
                    status,
                    translator_id,
                    reviewer_id,
                ),
            )

            return cur.lastrowid

    def update_translation_by_id(
        self,
        tm_id: int,
        source_text: str,
        target_text: str,
        source_language: str,
        target_language: str,
        domain: str,
        quality_score: float = 1.0,
        status: str = "approved",
    ) -> bool:
        source_text = source_text.strip()
        target_text = target_text.strip()
        domain = domain.strip()

        if not source_text or not target_text or not domain:
            raise ValueError(
                "Source text, target text, and domain are required."
            )

        with self.connect() as con:
            existing = con.execute(
                """
                SELECT id, version
                FROM translation_units
                WHERE id = ?
                """,
                (tm_id,),
            ).fetchone()

            if not existing:
                return False

            # Prevent a duplicate that would violate the table's
            # unique constraint when the source/domain is changed.
            duplicate = con.execute(
                """
                SELECT id
                FROM translation_units
                WHERE source_text = ?
                AND source_language = ?
                AND target_language = ?
                AND domain = ?
                AND id != ?
                """,
                (
                    source_text,
                    source_language,
                    target_language,
                    domain,
                    tm_id,
                ),
            ).fetchone()

            if duplicate:
                raise ValueError(
                    "Another TM entry already exists for this "
                    "source text, language pair, and domain."
                )

            con.execute(
                """
                UPDATE translation_units
                SET source_text = ?,
                    target_text = ?,
                    source_language = ?,
                    target_language = ?,
                    domain = ?,
                    quality_score = ?,
                    status = ?,
                    version = COALESCE(version, 1) + 1,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    source_text,
                    target_text,
                    source_language,
                    target_language,
                    domain,
                    float(quality_score),
                    status,
                    tm_id,
                ),
            )

            return True

    def set_tm_metadata(self, tm_id: int, **fields) -> bool:
        """Set client/project/document_type/translator_id/... on a TM entry."""
        cols = {
            k: v
            for k, v in fields.items()
            if k in self._METADATA_COLUMNS
        }

        if not cols:
            return False

        assignments = ", ".join(f"{c} = ?" for c in cols)

        with self.connect() as con:
            cur = con.execute(
                f"""
                UPDATE translation_units
                SET {assignments}, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (*cols.values(), tm_id),
            )
            return cur.rowcount > 0

    def add_translations_bulk(self, rows: list) -> int:
        prepared = []

        for r in rows:
            if len(r) not in (7, 11):
                raise ValueError(
                    "Each row must contain either 7 or 11 values."
                )

            prepared.append(
                (
                    (r[0] or "").strip(),
                    (r[1] or "").strip(),
                    r[2],
                    r[3],
                    (r[4] or "general").strip() or "general",
                    float(r[5]),
                    r[6],
                    r[7] if len(r) == 11 else None,   # sub_domain
                    r[8] if len(r) == 11 else None,   # dataset
                    r[9] if len(r) == 11 else None,   # source_id
                    r[10] if len(r) == 11 else None,  # source_url
                )
            )

        if not prepared:
            return 0

        with self.connect() as con:
            before = con.total_changes
            con.executemany(
                """
                INSERT OR IGNORE INTO translation_units (
                    source_text,
                    target_text,
                    source_language,
                    target_language,
                    domain,
                    quality_score,
                    status,
                    sub_domain,
                    dataset,
                    source_id,
                    source_url
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                prepared,
            )

            inserted_count = con.total_changes - before

        return inserted_count

    def increment_usage(self, tm_id: int) -> None:

        with self.connect() as con:

            con.execute(
                """
                UPDATE translation_units
                SET usage_count = usage_count + 1
                WHERE id = ?
                """,
                (tm_id,),
            )

    # =========================================================
    # TERMINOLOGY - WRITE OPERATIONS
    # =========================================================

    def add_term(
        self,
        source_term: str,
        target_term: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
        mode: str = "strict",
        definition: str = "",
        alternative_translation: str = "",
        forbidden_translation: str = "",
        grammatical_info: str = "",
        example_sentence: str = "",
        status: str = "approved",
    ):
        """Create or replace a terminology record while preserving legacy calls."""
        if mode not in TERMINOLOGY_MODES:
            raise ValueError(
                f"mode must be one of {TERMINOLOGY_MODES}, got {mode!r}"
            )
        allowed_statuses = {"draft", "pending", "approved", "rejected", "deprecated"}
        if status not in allowed_statuses:
            raise ValueError(
                "status must be one of: draft, pending, approved, rejected, deprecated"
            )

        source_term = " ".join((source_term or "").strip().split())
        target_term = (target_term or "").strip()
        if not source_term or not target_term:
            raise ValueError("source_term and target_term must both be non-empty")

        source_language = (source_language or "English").strip()
        target_language = (target_language or "Hindi").strip()
        domain = (domain or "general").strip() or "general"
        if source_language.casefold() == target_language.casefold():
            raise ValueError("Source and target language must be different.")

        with self.connect() as con:
            existing = con.execute(
                """
                SELECT id FROM terminology
                WHERE source_term = ? AND source_language = ?
                  AND target_language = ? AND domain = ?
                """,
                (source_term, source_language, target_language, domain),
            ).fetchone()

            values = (
                target_term, mode, definition or "", alternative_translation or "",
                forbidden_translation or "", grammatical_info or "",
                example_sentence or "", status,
            )
            if existing:
                con.execute(
                    """
                    UPDATE terminology
                    SET target_term = ?, mode = ?, definition = ?,
                        alternative_translation = ?, forbidden_translation = ?,
                        grammatical_info = ?, example_sentence = ?, status = ?,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (*values, existing["id"]),
                )
                return existing["id"]

            cur = con.execute(
                """
                INSERT INTO terminology (
                    source_term, target_term, source_language, target_language,
                    domain, mode, definition, alternative_translation,
                    forbidden_translation, grammatical_info, example_sentence,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                """,
                (
                    source_term, target_term, source_language, target_language,
                    domain, mode, definition or "", alternative_translation or "",
                    forbidden_translation or "", grammatical_info or "",
                    example_sentence or "", status,
                ),
            )
            return cur.lastrowid

    def delete_term(
        self,
        source_term: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
    ) -> int:

        # Normalize whitespace before deletion
        source_term = " ".join(
            source_term.strip().split()
        )

        with self.connect() as con:

            cur = con.execute(
                """
                DELETE FROM terminology
                WHERE source_term = ?
                AND source_language = ?
                AND target_language = ?
                AND domain = ?
                """,
                (
                    source_term,
                    source_language.strip(),
                    target_language.strip(),
                    domain.strip(),
                ),
            )

            return cur.rowcount

    # =========================================================
    # TRANSLATION MEMORY - READ OPERATIONS
    # =========================================================

    def list_translations(
        self,
        source_language: str,
        target_language: str,
        domain: Optional[str] = None,
        sub_domain: Optional[str] = None,
        filters: Optional[dict] = None,
        include_general: bool = False,
    ):
        """
        Approved TM records filtered by language pair, domain and metadata.

        filters (all optional): min_quality, translator_id, reviewer_id,
        source_document, dataset, client, project, document_type,
        updated_after, updated_before (YYYY-MM-DD).

        include_general: when a specific domain is selected, also return
        'general' entries as a fallback (the ranking still prefers the
        selected domain).
        """
        query = """
            SELECT *
            FROM translation_units
            WHERE LOWER(TRIM(source_language)) = LOWER(TRIM(?))
            AND LOWER(TRIM(target_language)) = LOWER(TRIM(?))
            AND LOWER(TRIM(status)) = 'approved'
        """

        params = [source_language, target_language]

        selected_domain = (domain or "").strip()
        selected_sub_domain = (sub_domain or "").strip()

        # "all" means no domain restriction.
        if selected_domain and selected_domain.casefold() != "all":
            if include_general and selected_domain.casefold() != "general":
                query += """
                    AND LOWER(TRIM(domain)) IN (LOWER(TRIM(?)), 'general')
                """
            else:
                query += """
                    AND LOWER(TRIM(domain)) = LOWER(TRIM(?))
                """
            params.append(selected_domain)

        if selected_sub_domain and selected_sub_domain.casefold() != "all":
            query += """
                AND LOWER(TRIM(COALESCE(sub_domain, '')))
                    = LOWER(TRIM(?))
            """
            params.append(selected_sub_domain)

        filters = filters or {}

        if filters.get("min_quality") is not None:
            query += " AND quality_score >= ?"
            params.append(float(filters["min_quality"]))

        for col in self._EQ_FILTERS:  # whitelisted column names only
            value = filters.get(col)
            if value not in (None, ""):
                query += (
                    f" AND LOWER(TRIM(COALESCE({col}, ''))) = LOWER(TRIM(?))"
                )
                params.append(str(value))

        if filters.get("updated_after"):
            query += " AND date(updated_at) >= date(?)"
            params.append(str(filters["updated_after"]))

        if filters.get("updated_before"):
            query += " AND date(updated_at) <= date(?)"
            params.append(str(filters["updated_before"]))

        with self.connect() as con:
            rows = con.execute(query, params).fetchall()

        return [dict(row) for row in rows]

    def get_by_ids(self, ids: list) -> list:

        if not ids:
            return []

        placeholders = ",".join(
            "?" for _ in ids
        )

        with self.connect() as con:

            rows = con.execute(
                f"""
                SELECT *
                FROM translation_units
                WHERE id IN ({placeholders})
                """,
                ids,
            ).fetchall()

        by_id = {
            row["id"]: dict(row)
            for row in rows
        }

        return [
            by_id[i]
            for i in ids
            if i in by_id
        ]

    def list_all_approved(self) -> list:

        with self.connect() as con:

            rows = con.execute(
                """
                SELECT *
                FROM translation_units
                WHERE status = 'approved'
                """
            ).fetchall()

        return [
            dict(row)
            for row in rows
        ]

    # =========================================================
    # TERMINOLOGY - READ OPERATIONS
    # =========================================================

    def get_terms(
        self,
        text: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
    ):
        """
        Return all terminology entries applicable to this
        language pair/domain.

        IMPORTANT:
        We deliberately do NOT perform simple substring matching
        here.

        Terminology matching is handled by HybridTranslator,
        which performs:

        - case-insensitive matching
        - flexible whitespace matching
        - word-boundary matching
        - longest-phrase-first matching
        - overlap resolution
        - strict/preferred/advisory handling

        This allows:

            ENGLISH -> अंग्रेज़ी

        to match:

            "The ENGLISH language is used here."

        and:

            ENGLISH SENTENCES -> अंग्रेज़ी वाक्य

        to match:

            "These ENGLISH    SENTENCES are important."
        """

        with self.connect() as con:

            rows = con.execute(
                """
                SELECT *
                FROM terminology
                WHERE LOWER(TRIM(source_language)) = LOWER(?)
                AND LOWER(TRIM(target_language)) = LOWER(?)
                AND LOWER(TRIM(status)) = 'approved'
                AND (
                    LOWER(TRIM(domain)) = LOWER(?)
                    OR LOWER(TRIM(domain)) = 'general'
                )
                """,
                (
                    source_language.strip(),
                    target_language.strip(),
                    domain.strip(),
                ),
            ).fetchall()

        result = []

        for row in rows:

            item = dict(row)

            # Ignore corrupt/invalid old rows.
            if not item.get("source_term"):
                continue

            if not item.get("target_term"):
                continue

            # Normalize whitespace in the returned source term.
            item["source_term"] = " ".join(
                item["source_term"].strip().split()
            )

            result.append(item)

        return result

    def lookup_entity_translation(
        self,
        text: str,
        source_language: str,
        target_language: str,
        domain: str = "general",
    ):
        """Look an entity up in the terminology table, then in the TM.
        Returns (translation, origin) or None."""
        text = " ".join((text or "").strip().split())
        if not text:
            return None

        src = (source_language or "").strip()
        tgt = (target_language or "").strip()
        dom = (domain or "general").strip()

        with self.connect() as con:
            row = con.execute(
                """
                SELECT target_term FROM terminology
                WHERE LOWER(TRIM(source_term)) = LOWER(?)
                  AND LOWER(TRIM(source_language)) = LOWER(?)
                  AND LOWER(TRIM(target_language)) = LOWER(?)
                  AND LOWER(TRIM(status)) = 'approved'
                  AND (LOWER(TRIM(domain)) = LOWER(?)
                       OR LOWER(TRIM(domain)) = 'general')
                ORDER BY (LOWER(TRIM(domain)) = LOWER(?)) DESC,
                         (mode = 'strict') DESC, id DESC
                LIMIT 1
                """,
                (text, src, tgt, dom, dom),
            ).fetchone()

            if row and (row["target_term"] or "").strip():
                return row["target_term"].strip(), "terminology"

            row = con.execute(
                """
                SELECT target_text FROM translation_units
                WHERE LOWER(TRIM(source_text)) = LOWER(?)
                  AND LOWER(TRIM(source_language)) = LOWER(?)
                  AND LOWER(TRIM(target_language)) = LOWER(?)
                  AND LOWER(TRIM(status)) = 'approved'
                ORDER BY (LOWER(TRIM(domain)) = LOWER(?)) DESC,
                         quality_score DESC, usage_count DESC
                LIMIT 1
                """,
                (text, src, tgt, dom),
            ).fetchone()

            if row and (row["target_text"] or "").strip():
                value = row["target_text"].strip()
                # TM entries are often sentences ending in "." or "।";
                # drop that only when the entity itself has no such ending.
                if not text.endswith((".", "।")):
                    value = value.rstrip(" .।")
                return value, "tm"

        return None