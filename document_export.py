import io
import csv
import json
from pathlib import Path
from html import escape

from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from fastapi.responses import StreamingResponse

router = APIRouter()


def translate_content(text, segments):
    if not text:
        return text

    if text in segments:
        return segments[text]

    # Replace longer sentences first
    for source in sorted(segments, key=len, reverse=True):
        if source and source in text:
            text = text.replace(source, segments[source])

    return text


@router.post("/api/documents/export")
async def export_document(
    file: UploadFile = File(...),
    translations_json: str = Form(...)
):

    try:
        data = await file.read()
        payload = json.loads(translations_json)

        filename = file.filename or "document"
        extension = Path(filename).suffix.lower()

        segments = payload.get("segments", {})
        cells = payload.get("cells", {})

        output = io.BytesIO()

        # ==========================
        # TXT
        # ==========================

        if extension == ".txt":

            text = data.decode("utf-8-sig", errors="replace")
            translated = translate_content(text, segments)

            output.write(translated.encode("utf-8"))
            media_type = "text/plain"

        # ==========================
        # DOCX
        # ==========================

        elif extension == ".docx":

            from docx import Document

            document = Document(io.BytesIO(data))

            def translate_paragraph(paragraph):

                original = paragraph.text
                translated = translate_content(original, segments)

                if original != translated:
                    if paragraph.runs:
                        paragraph.runs[0].text = translated

                        for run in paragraph.runs[1:]:
                            run.text = ""

            for paragraph in document.paragraphs:
                translate_paragraph(paragraph)

            for table in document.tables:
                for row in table.rows:
                    for cell in row.cells:
                        for paragraph in cell.paragraphs:
                            translate_paragraph(paragraph)

            document.save(output)

            media_type = (
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            )

        # ==========================
        # CSV
        # ==========================

        elif extension == ".csv":

            text = data.decode("utf-8-sig", errors="replace")
            rows = list(csv.reader(io.StringIO(text)))

            result = io.StringIO()
            writer = csv.writer(result)

            for row_index, row in enumerate(rows):
                translated_row = []

                for col_index, value in enumerate(row):
                    key = f"{row_index}:{col_index}"

                    translated_row.append(
                        cells.get(key, value)
                    )

                writer.writerow(translated_row)

            output.write(result.getvalue().encode("utf-8-sig"))
            media_type = "text/csv"

        # ==========================
        # XLSX AND XLS
        # ==========================

        elif extension in (".xlsx", ".xls"):

            import openpyxl

            if extension == ".xlsx":
                workbook = openpyxl.load_workbook(
                    io.BytesIO(data)
                )

            else:
                import pandas as pd

                df = pd.read_excel(
                    io.BytesIO(data),
                    header=None,
                    dtype=object
                ).fillna("")

                workbook = openpyxl.Workbook()
                sheet = workbook.active

                for row in df.values.tolist():
                    sheet.append(row)

            sheet = workbook.worksheets[0]

            for key, value in cells.items():

                row_index, col_index = map(
                    int, key.split(":")
                )

                sheet.cell(
                    row=row_index + 1,
                    column=col_index + 1,
                    value=value
                )

            workbook.save(output)

            extension = ".xlsx"

            media_type = (
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            )

        # ==========================
        # PDF
        # ==========================

        elif extension == ".pdf":

            import fitz

            original = fitz.open(
                stream=data,
                filetype="pdf"
            )

            translated_pdf = fitz.open()

            for original_page in original:

                text = original_page.get_text()
                translated = translate_content(text, segments)

                page = translated_pdf.new_page(
                    width=original_page.rect.width,
                    height=original_page.rect.height
                )

                html_text = escape(translated).replace(
                    "\n", "<br>"
                )

                rectangle = fitz.Rect(
                    36,
                    36,
                    page.rect.width - 36,
                    page.rect.height - 36
                )

                page.insert_htmlbox(
                    rectangle,
                    html_text
                )

            output.write(translated_pdf.tobytes())

            original.close()
            translated_pdf.close()

            media_type = "application/pdf"

        else:
            raise HTTPException(
                status_code=400,
                detail="Unsupported document format"
            )

        output.seek(0)

        return StreamingResponse(
            output,
            media_type=media_type
        )

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )