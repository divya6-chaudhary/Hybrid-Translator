
from pathlib import Path

import pandas as pd

from database import TMDatabase


# ---------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "translation_memory.db"

BATCH_SIZE = 1000

DATASETS = [
    {
        "file": "Agriculture_TM.xlsx",
        "dataset": "Agriculture_TM",
        "default_domain": "Agriculture",
        "english_col": "English",
        "hindi_col": "Target Translation (English-Hindi)",
        "domain_col": None,
        "sub_domain_col": "Sub-domain",
        "id_col": "Sentence ID",
        "url_col": "Links",
    },
    {
        "file": "Government_Policy_TM.xlsx",
        "dataset": "Government_Policy_TM",
        "default_domain": "Government & Policy",
        "english_col": "English",
        "hindi_col": "Target Translation",
        "domain_col": None,
        "sub_domain_col": "Sub-domain",
        "id_col": "Sentence ID",
        "url_col": "Content Links",
    },
    {
        "file": "Multi_Domain_TM.xlsx",
        "dataset": "Multi_Domain_TM",
        "default_domain": "General",
        "english_col": "English",
        "hindi_col": "Hindi",
        "domain_col": "Domain",
        "sub_domain_col": None,
        "id_col": "S.No.",
        "url_col": None,
    },
]


def clean_value(value):
    """Convert an Excel cell into a clean string or None."""
    if value is None or pd.isna(value):
        return None

    value = str(value).strip()

    if not value or value.lower() in {"nan", "none"}:
        return None

    return value


def load_dataset(config):
    """Read and validate one dataset."""
    file_path = DATA_DIR / config["file"]

    if not file_path.exists():
        raise FileNotFoundError(
            f"Dataset not found: {file_path}"
        )

    df = pd.read_excel(file_path)

    required = {
        config["english_col"],
        config["hindi_col"],
    }

    if config["domain_col"]:
        required.add(config["domain_col"])

    if config["sub_domain_col"]:
        required.add(config["sub_domain_col"])

    missing = required - set(df.columns)

    if missing:
        raise ValueError(
            f"{config['file']} is missing columns: "
            f"{sorted(missing)}"
        )

    rows = []
    skipped = 0

    for _, record in df.iterrows():
        english = clean_value(record[config["english_col"]])
        hindi = clean_value(record[config["hindi_col"]])

        # A valid translation requires both texts.
        if not english or not hindi:
            skipped += 1
            continue

        if config["domain_col"]:
            domain = clean_value(record[config["domain_col"]])
            domain = domain or config["default_domain"]
        else:
            domain = config["default_domain"]

        sub_domain = None

        if config["sub_domain_col"]:
            sub_domain = clean_value(
                record[config["sub_domain_col"]]
            )

        source_id = None

        if config["id_col"] and config["id_col"] in df.columns:
            source_id = clean_value(
                record[config["id_col"]]
            )

        source_url = None

        if config["url_col"] and config["url_col"] in df.columns:
            source_url = clean_value(
                record[config["url_col"]]
            )

        # Matches add_translations_bulk()'s 11-field format:
        # source, target, source language, target language,
        # domain, quality, status, sub-domain, dataset,
        # source ID, source URL.
        rows.append(
            (
                english,
                hindi,
                "English",
                "Hindi",
                domain,
                1.0,
                "approved",
                sub_domain,
                config["dataset"],
                source_id,
                source_url,
            )
        )

    return rows, skipped


def main():
    print("=" * 65)
    print("TRANSLATION MEMORY DATASET IMPORT")
    print("=" * 65)
    print(f"Database: {DB_PATH}")

    db = TMDatabase(str(DB_PATH))

    total_attempted = 0
    total_inserted = 0
    total_skipped = 0

    for config in DATASETS:
        print(f"\nReading: {config['file']}")

        rows, skipped = load_dataset(config)

        attempted = len(rows)
        inserted_for_dataset = 0

        # Import in batches to keep memory usage manageable.
        for start in range(0, attempted, BATCH_SIZE):
            batch = rows[start:start + BATCH_SIZE]

            inserted_for_dataset += db.add_translations_bulk(
                batch
            )

        ignored = attempted - inserted_for_dataset

        total_attempted += attempted
        total_inserted += inserted_for_dataset
        total_skipped += skipped

        print(f"Valid translation pairs: {attempted:,}")
        print(f"Inserted:                {inserted_for_dataset:,}")
        print(f"Ignored (likely dupes):  {ignored:,}")
        print(f"Skipped incomplete:      {skipped:,}")

    print("\n" + "=" * 65)
    print("IMPORT SUMMARY")
    print("=" * 65)
    print(f"Rows attempted:          {total_attempted:,}")
    print(f"Rows inserted:           {total_inserted:,}")
    print(f"Rows skipped:            {total_skipped:,}")
    print(
        "Rows ignored:            "
        f"{total_attempted - total_inserted:,}"
    )

    # Verify the database without changing terminology.
    with db.connect() as con:
        tm_count = con.execute(
            "SELECT COUNT(*) FROM translation_units"
        ).fetchone()[0]

        approved_count = con.execute(
            """
            SELECT COUNT(*)
            FROM translation_units
            WHERE status = 'approved'
            """
        ).fetchone()[0]

        print(f"\nTotal TM records in DB:  {tm_count:,}")
        print(f"Approved TM records:     {approved_count:,}")

        print("\nRecords by domain:")
        domain_rows = con.execute(
            """
            SELECT domain, COUNT(*) AS count
            FROM translation_units
            GROUP BY domain
            ORDER BY count DESC
            """
        ).fetchall()

        for row in domain_rows:
            print(f"  {row['domain']}: {row['count']:,}")

    print("\nImport completed.")


if __name__ == "__main__":
    main()
