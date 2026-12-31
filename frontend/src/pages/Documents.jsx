import { useEffect, useMemo, useState } from "react";

import "../styles/documents.css";

import {
  API_BASE,
  evaluateAdvancedQuality,
  getMeta,
  translateText,
} from "../api";

import "../styles/grammar-validation-ui.css";

function GrammarValidationReport({ result, enabled }) {
  if (!enabled || !result) return null;
  const report = result.grammatical_number || {};
  const status = report.status || "not_reported";
  const issues = Array.isArray(report.issues) ? report.issues : [];
  const original = result.original_translation || "";
  const finalText = result.translation || "";
  const corrected = Boolean(result.grammar_correction_applied);
  const attempted = Boolean(result.grammar_correction_attempted);
  const statusLabel = {
    ok: "No mismatch detected", passed: "No mismatch detected",
    possible_mismatch: "Possible mismatch", uncertain: "Needs manual review",
    not_assessed: "Not assessed", not_reported: "No status returned",
  }[status] || status.replaceAll("_", " ");
  const statusClass = status === "possible_mismatch" ? "grammar-status grammar-status-warning"
    : ["ok", "passed"].includes(status) ? "grammar-status grammar-status-success"
    : "grammar-status grammar-status-neutral";
  return (
    <section className="grammar-report card" aria-live="polite">
      <div className="grammar-report-header">
        <div className="grammar-report-icon" aria-hidden="true">✓</div>
        <div className="grammar-report-heading">
          <span className="grammar-eyebrow">QUALITY CHECK</span>
          <h4>Grammar validation report</h4>
          <p>Grammatical-number and meaning-preservation assessment</p>
        </div>
        <span className={statusClass}>{statusLabel}</span>
      </div>
      <div className="grammar-report-body">
        <div className="grammar-detail">
          <span className="grammar-detail-label">Assessment</span>
          <p>{report.explanation || "The backend did not provide an explanation."}</p>
        </div>
        {issues.length > 0 && <div className="grammar-detail grammar-issues">
          <span className="grammar-detail-label">Detected concerns</span>
          <ul>{issues.map((issue, index) => <li key={`${index}-${String(issue)}`}>{String(issue)}</li>)}</ul>
        </div>}
        <div className="grammar-correction-state">
          <span className="grammar-detail-label">Correction</span>
          <strong>{corrected ? "A correction was applied" : attempted ? "Correction was attempted; final text was not changed" : status === "possible_mismatch" ? "A correction was not applied" : "No correction was needed"}</strong>
        </div>
        {(original || corrected) && <div className="grammar-comparison">
          <div className="grammar-text-card"><span className="grammar-detail-label">Original translation</span><p>{original || "Not separately recorded by the backend."}</p></div>
          <div className="grammar-text-card grammar-final-text"><span className="grammar-detail-label">{corrected ? "Corrected translation" : "Final translation"}</span><p>{finalText || "No translation returned."}</p></div>
        </div>}
        {status === "possible_mismatch" && <p className="grammar-review-note">Please review this result before approving it to Translation Memory.</p>}
      </div>
    </section>
  );
}

/* ============================================================
   CONSTANTS
============================================================ */

const languages = [
  "English",
  "Hindi",
];

const domains = [
  "general",
  "Agriculture",
  "Government & Policy",
  "Medical",
  "Tourism",
  "Technical",
];

const metricLabels = {
  comet: "COMET",
  cometkiwi: "COMETKiwi",
  bertscore: "BERTScore",
  bleu: "BLEU",
  chrf: "chrF++",
  ter: "TER",
  llm_mqm: "LLM-MQM",
};


/* ============================================================
   HELPERS
============================================================ */

function prettyMetric(name) {
  return metricLabels[name] || name;
}

function formatMetricScore(name, score) {
  if (score === null || score === undefined || Number.isNaN(Number(score))) {
    return "—";
  }

  const value = Number(score);

  if (
    name === "comet" ||
    name === "cometkiwi" ||
    name === "bertscore" ||
    name === "llm_mqm"
  ) {
    return value.toFixed(3);
  }

  return value.toFixed(2);
}

function metricIsAvailable(metric) {
  return metric?.available === true;
}


/* ============================================================
   TRANSLITERATION FALLBACK
============================================================ */

function isTransliterationCandidate(value) {
  const text = String(value ?? "").trim();

  if (!text) {
    return false;
  }

  // Never transliterate numeric values or structured codes.
  if (/^[+-]?\d+(?:[.,]\d+)?$/.test(text)) {
    return false;
  }

  if (/^[A-Za-z]+\d+[A-Za-z0-9_-]*$/.test(text)) {
    return false;
  }

  if (/^\d+[A-Za-z]+[A-Za-z0-9_-]*$/.test(text)) {
    return false;
  }

  // Only use this fallback for short Latin-script text.
  return (
    /^[A-Za-z][A-Za-z .'-]*$/.test(text) &&
    text.split(/\s+/).length <= 3
  );
}


async function translateWithTransliterationFallback({
  sourceText,
  sourceLanguage,
  targetLanguage,
  domain,
  targetAudience,
  preferredStyle,
  topK,
  forceLLM,
  grammarValidation,
}) {
  const data = await translateText({
    source_text: sourceText,
    source_language: sourceLanguage,
    target_language: targetLanguage,
    domain,
    target_audience: targetAudience,
    preferred_style: preferredStyle,
    top_k: Number(topK),
    force_llm: forceLLM,
    use_tm: !forceLLM,
    grammar_validation: grammarValidation,
  });

  let translated =
    String(data?.translation || "").trim();

  const source =
    String(sourceText || "").trim();

  const unchanged =
    translated.toLowerCase() ===
    source.toLowerCase();

  const differentLanguages =
    sourceLanguage.trim().toLowerCase() !==
    targetLanguage.trim().toLowerCase();

  if (
    source &&
    isTransliterationCandidate(source) &&
    unchanged &&
    differentLanguages
  ) {
    try {
      const response = await fetch(
        `${API_BASE}/api/transliterate`,
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            source_text: source,
            source_language: sourceLanguage,
            target_language: targetLanguage,
          }),
        }
      );

      if (response.ok) {
        const transliteration =
          await response.json();

        const value =
          String(
            transliteration?.transliteration || ""
          ).trim();

        if (value && value.toLowerCase() !== source.toLowerCase()) {
          translated = value;

          return {
            ...data,
            translation: translated,
            strategy: `${data?.strategy || "translation"}_transliteration`,
          };
        }
      }
    } catch {
      // Keep the normal translation if the transliteration service
      // is unavailable.
    }
  }

  return {
    ...data,
    translation: translated || source,
  };
}




/* ============================================================
   DOCUMENT PAGE
============================================================ */

export default function Documents() {
  /* ==========================================================
     CONFIGURATION
  ========================================================== */

  const [sourceLanguage, setSourceLanguage] =
    useState("English");

  const [targetLanguage, setTargetLanguage] =
    useState("Hindi");

  const [domain, setDomain] =
    useState("general");

  const [targetAudience, setTargetAudience] = useState("");

  const [preferredStyle, setPreferredStyle] = useState("");

  const [topK, setTopK] =
    useState(5);

  const [forceLLM, setForceLLM] =
    useState(false);

  // Optional grammar assessment/correction. Disabled by default because
  // it can add extra LLM calls and increase translation time.
  const [grammarValidation, setGrammarValidation] =
    useState(false);

  // Store the grammar setting used for each completed translation separately
  // from the live checkbox state, so toggling it later doesn't rewrite history.
  const [grammarValidationForResult, setGrammarValidationForResult] =
    useState(false);
  const [grammarValidationForFullDocument, setGrammarValidationForFullDocument] =
    useState(false);


  /* ==========================================================
     META
  ========================================================== */

  const [meta, setMeta] =
    useState(null);


  /* ==========================================================
     DOCUMENT STATE
  ========================================================== */

  const [file, setFile] =
    useState(null);

  const [documentText, setDocumentText] =
    useState("");

  const [segments, setSegments] =
    useState([]);

  const [documentType, setDocumentType] =
    useState("text");

  const [tableRows, setTableRows] =
    useState([]);

  const [selectedText, setSelectedText] =
    useState("");

  const [selectedRange, setSelectedRange] =
    useState({
      start: 0,
      end: 0,
    });


  /* ==========================================================
     SELECTED TEXT TRANSLATION
  ========================================================== */

  const [translation, setTranslation] =
    useState("");

  const [result, setResult] =
    useState(null);

  const [basicQuality, setBasicQuality] =
    useState(null);

  const [reference, setReference] =
    useState("");

  const [advanced, setAdvanced] =
    useState(null);


  /* ==========================================================
     FULL DOCUMENT
  ========================================================== */

  const [fullResult, setFullResult] =
    useState([]);

  const [fullDocumentText, setFullDocumentText] =
    useState("");

  const [documentReference, setDocumentReference] =
    useState("");

  const [documentAdvanced, setDocumentAdvanced] =
    useState(null);


  /* ==========================================================
     METRIC SELECTION
  ========================================================== */

  const [selectedMetrics, setSelectedMetrics] =
    useState({
      comet: true,
      cometkiwi: true,
      bertscore: true,
      bleu: true,
      chrf: true,
      ter: true,
      llm_mqm: true,
    });


  /* ==========================================================
     LOADING / MESSAGE
  ========================================================== */

  const [uploadBusy, setUploadBusy] =
    useState(false);

  const [translateBusy, setTranslateBusy] =
    useState(false);

  const [documentBusy, setDocumentBusy] =
    useState(false);

  const [qualityBusy, setQualityBusy] =
    useState(false);

  const [documentQualityBusy, setDocumentQualityBusy] =
    useState(false);

  const [message, setMessage] =
    useState("");

  const [error, setError] =
    useState("");


  /* ==========================================================
     LOAD META
  ========================================================== */

  useEffect(() => {
    getMeta()
      .then(setMeta)
      .catch(() => {});
  }, []);


  /* ==========================================================
     FILE UPLOAD
  ========================================================== */

  async function handleUpload(event) {
    const selectedFile =
      event.target.files?.[0];

    if (!selectedFile) {
      return;
    }

    setUploadBusy(true);
    setError("");
    setMessage("");

    setFile(selectedFile);
    setSelectedText("");
    setTranslation("");
    setResult(null);
    setGrammarValidationForResult(false);
    setGrammarValidationForFullDocument(false);
    setBasicQuality(null);
    setAdvanced(null);
    setFullResult([]);
    setFullDocumentText("");
    setDocumentReference("");
    setDocumentAdvanced(null);
    setReference("");
    setDocumentType("text");
    setTableRows([]);

    try {
      const formData =
        new FormData();

      formData.append(
        "file",
        selectedFile
      );

      const response =
        await fetch(
          `${API_BASE}/api/documents/upload`,
          {
            method: "POST",
            body: formData,
          }
        );

      let data = null;

      try {
        data = await response.json();
      } catch {
        data = null;
      }

      if (!response.ok) {
        throw new Error(
          data?.detail ||
            "Document upload failed."
        );
      }

      const extractedText =
        data?.text || "";

      const extractedSegments =
        Array.isArray(data?.segments)
          ? data.segments
          : [];

      const filenameExtension =
        selectedFile.name
          .split(".")
          .pop()
          ?.toLowerCase() || "";

      const detectedDocumentType =
        data?.document_type ||
        filenameExtension ||
        "text";

      const extractedTableRows =
        Array.isArray(data?.table_rows)
          ? data.table_rows
          : ["csv", "xlsx", "xls"].includes(
              detectedDocumentType
            )
          ? extractedSegments.map((rowText) =>
              String(rowText ?? "")
                .split(" | ")
                .map((cell) => cell.trim())
            )
          : [];

      setDocumentText(
        extractedText
      );

      setSegments(
        extractedSegments
      );

      setDocumentType(
        detectedDocumentType
      );

      setTableRows(
        extractedTableRows
      );

      setMessage(
        extractedText.trim()
          ? `Extracted content from "${selectedFile.name}".`
          : "No text could be extracted from this document."
      );
    } catch (e) {
      setError(
        e?.message ||
          "Could not process the document."
      );
    } finally {
      setUploadBusy(false);
    }
  }


  /* ==========================================================
     SELECT TEXT
  ========================================================== */

  function handleTextSelection(event) {
    const textarea =
      event.target;

    const start =
      textarea.selectionStart;

    const end =
      textarea.selectionEnd;

    const value =
      textarea.value;

    const selected =
      value.slice(
        start,
        end
      );

    setSelectedRange({
      start,
      end,
    });

    if (selected.trim()) {
      setSelectedText(
        selected
      );

      setTranslation("");
      setResult(null);
      setGrammarValidationForResult(false);
      setBasicQuality(null);
      setAdvanced(null);
      setReference("");
      setMessage(
        "Text selected successfully."
      );
      setError("");
    }
  }


  /* ==========================================================
     CLEAR SELECTION
  ========================================================== */

  function clearSelection() {
    setSelectedText("");
    setSelectedRange({
      start: 0,
      end: 0,
    });
    setTranslation("");
    setResult(null);
    setGrammarValidationForResult(false);
    setBasicQuality(null);
    setAdvanced(null);
    setReference("");
    setMessage("");
    setError("");
  }


  /* ==========================================================
     TRANSLATE SELECTED TEXT
  ========================================================== */

  async function handleTranslateSelected() {
    if (!selectedText.trim()) {
      setError(
        "Select some text from the document first."
      );
      return;
    }

    if (
      sourceLanguage ===
      targetLanguage
    ) {
      setError(
        "Source and target languages must be different."
      );
      return;
    }

    setTranslateBusy(true);
    setGrammarValidationForResult(grammarValidation);
    setResult(null);
    setError("");
    setMessage("");
    setAdvanced(null);
    setBasicQuality(null);

    try {
      /*
       * Translate selected multi-line text line-by-line.
       *
       * A selected document range can contain several independent
       * headings/sentences. Sending the whole range as one request can
       * cause the LLM to omit a short heading (especially when that
       * heading is a strict terminology entry). Translating each
       * non-empty line independently preserves every selected part and
       * keeps the existing TM/terminology pipeline intact.
       */
      const selectedParts = selectedText
        .split(/\r?\n/)
        .map((item) => item.trim())
        .filter(Boolean);

      const translatedParts = [];
      const partResults = [];

      for (const part of selectedParts) {
        const partResult =
          await translateWithTransliterationFallback({
            sourceText: part,
            sourceLanguage,
            targetLanguage,
            domain,
            targetAudience,
            preferredStyle,
            topK,
            forceLLM,
            grammarValidation,
          });

        partResults.push(partResult);
        translatedParts.push(
          String(partResult?.translation || part).trim()
        );
      }

      const combinedTranslation =
        translatedParts.join("\n");

      const qualityResults = partResults
        .map((item) => item?.quality)
        .filter(Boolean);

      let combinedQuality =
        partResults[0]?.quality || null;

      if (qualityResults.length > 1) {
        const scores = qualityResults
          .map((item) => Number(item?.score))
          .filter((value) => Number.isFinite(value));

        const warnings = [
          ...new Set(
            qualityResults.flatMap((item) =>
              Array.isArray(item?.warnings)
                ? item.warnings
                : []
            )
          ),
        ];

        const notes = [
          ...new Set(
            qualityResults.flatMap((item) =>
              Array.isArray(item?.notes)
                ? item.notes
                : []
            )
          ),
        ];

        combinedQuality = {
          ...qualityResults[0],
          score: scores.length
            ? scores.reduce((a, b) => a + b, 0) / scores.length
            : qualityResults[0]?.score ?? null,
          number_preservation: qualityResults.every(
            (item) => item?.number_preservation !== false
          ),
          terminology_ok: qualityResults.every(
            (item) => item?.terminology_ok !== false
          ),
          source_language_ok: qualityResults.every(
            (item) => item?.source_language_ok !== false
          ),
          warnings,
          notes,
        };
      }

      const strategies = [
        ...new Set(
          partResults
            .map((item) => item?.strategy)
            .filter(Boolean)
        ),
      ];

      const detectedLanguages = partResults
        .map((item) => item?.detected_language)
        .filter(Boolean);

      const firstDetection =
        detectedLanguages[0] || null;

      const allDetectionsMatch =
        detectedLanguages.length > 0 &&
        detectedLanguages.every(
          (item) =>
            item?.matches_selected_language === true
        );

      const combinedDetection = firstDetection
        ? {
            ...firstDetection,
            matches_selected_language: allDetectionsMatch,
            detected_language: allDetectionsMatch
              ? sourceLanguage
              : firstDetection.detected_language,
          }
        : null;

      const combinedResult = {
        ...(partResults[0] || {}),
        source: selectedText,
        translation: combinedTranslation,
        strategy: strategies.join(", "),
        quality: combinedQuality,
        detected_language: combinedDetection,
        line_results: partResults,
      };

      setResult(combinedResult);
      setTranslation(combinedTranslation);
      setBasicQuality(combinedQuality);

      setMessage(
        partResults.length > 1
          ? "Selected text translated successfully, preserving all selected lines."
          : "Selected text translated successfully."
      );
    } catch (e) {
      setError(
        e?.message ||
          "Selected text translation failed."
      );
    } finally {
      setTranslateBusy(false);
    }
  }


  /* ==========================================================
     ADVANCED QUALITY EVALUATION
  ========================================================== */

  async function handleAdvancedEvaluation() {
    if (!selectedText.trim()) {
      setError(
        "Select text before running advanced evaluation."
      );
      return;
    }

    if (!translation.trim()) {
      setError(
        "Translate the selected text before running advanced evaluation."
      );
      return;
    }

    const anyMetricSelected =
      Object.values(
        selectedMetrics
      ).some(Boolean);

    if (!anyMetricSelected) {
      setError(
        "Please select at least one evaluation metric."
      );
      return;
    }

    setQualityBusy(true);
    setError("");
    setMessage("");

    try {
      const data =
        await evaluateAdvancedQuality({
          source:
            selectedText,

          target:
            translation,

          reference,

          source_language:
            sourceLanguage,

          target_language:
            targetLanguage,

          run_comet:
            selectedMetrics.comet,

          run_cometkiwi:
            selectedMetrics.cometkiwi,

          run_bertscore:
            selectedMetrics.bertscore,

          run_bleu:
            selectedMetrics.bleu,

          run_chrf:
            selectedMetrics.chrf,

          run_ter:
            selectedMetrics.ter,

          run_llm_mqm:
            selectedMetrics.llm_mqm,
        });

      setAdvanced(data);

      setMessage(
        "Advanced quality evaluation completed."
      );
    } catch (e) {
      setError(
        e?.message ||
          "Advanced quality evaluation failed."
      );
    } finally {
      setQualityBusy(false);
    }
  }


  /* ==========================================================
     FULL DOCUMENT TRANSLATION
  ========================================================== */

  function isProtectedTableCell(value) {
    const text = String(value ?? "").trim();

    if (!text) {
      return true;
    }

    if (/^[+-]?\d+(?:[.,]\d+)?$/.test(text)) {
      return true;
    }

    if (/^[A-Za-z]+\d+[A-Za-z0-9_-]*$/.test(text)) {
      return true;
    }

    if (/^\d+[A-Za-z]+[A-Za-z0-9_-]*$/.test(text)) {
      return true;
    }

    return false;
  }


  function normalizeDetectedLanguage(item, sourceText) {
    const detected = item?.detected_language;
    const selected = String(sourceLanguage || "").trim();
    const source = String(sourceText || "").trim();

    if (!detected) {
      return detected;
    }

    const selectedLower = selected.toLowerCase();
    const hasNonLatinScript = /[^\x00-\x7F]/.test(source);
    const isShortLatin =
      source.length > 0 &&
      source.length <= 40 &&
      /^[A-Za-z0-9 .,'&()\-_/]+$/.test(source);

    // langdetect can classify short English headings/labels such as
    // "ENGLISH SENTENCES" as German or another language. For short
    // Latin-script document labels, trust the explicitly selected
    // source language instead of showing a false mismatch.
    if (
      selectedLower === "english" &&
      isShortLatin &&
      !hasNonLatinScript
    ) {
      return {
        ...detected,
        selected_language: selected,
        detected_language: selected,
        matches_selected_language: true,
      };
    }

    return detected;
  }


  async function handleTranslateEntireDocument() {
    if (!segments.length && !tableRows.length) {
      setError(
        "No translatable document content was found."
      );
      return;
    }

    if (
      sourceLanguage.trim().toLowerCase() ===
      targetLanguage.trim().toLowerCase()
    ) {
      setError(
        "Source and target languages must be different."
      );
      return;
    }

    setDocumentBusy(true);
    setGrammarValidationForFullDocument(grammarValidation);
    setError("");
    setMessage("");
    setFullResult([]);
    setFullDocumentText("");

    try {
      const translated = [];
      const translatedCells = {};

      /* ======================================================
         TABLE DOCUMENTS: CSV / XLSX / XLS
         Preserve rows and columns. Structured values such as
         numbers and codes are not sent to the LLM.
      ====================================================== */

      if (
        documentType === "csv" ||
        documentType === "xlsx" ||
        documentType === "xls"
      ) {
        for (
          let rowIndex = 0;
          rowIndex < tableRows.length;
          rowIndex += 1
        ) {
          const row = Array.isArray(tableRows[rowIndex])
            ? tableRows[rowIndex]
            : [];

          const translatedRow = [...row];
          const rowResults = [];

          setMessage(
            `Translating document row ${rowIndex + 1} of ${tableRows.length}...`
          );

          for (
            let colIndex = 0;
            colIndex < row.length;
            colIndex += 1
          ) {
            const cell = String(row[colIndex] ?? "");

            if (
              isProtectedTableCell(cell) ||
              !/[A-Za-zÀ-ÖØ-öø-ÿ]/.test(cell)
            ) {
              translatedCells[`${rowIndex}:${colIndex}`] = cell;
              continue;
            }

            const data =
              await translateWithTransliterationFallback({
                sourceText: cell,
                sourceLanguage,
                targetLanguage,
                domain,
                targetAudience,
                preferredStyle,
                topK,
                forceLLM,
                grammarValidation,
              });

            const translatedCell =
              data?.translation || cell;

            translatedRow[colIndex] = translatedCell;
            translatedCells[`${rowIndex}:${colIndex}`] =
              translatedCell;

            rowResults.push(data);
          }

          const qualityValues = rowResults
            .map((item) => Number(item?.quality?.score))
            .filter(Number.isFinite);

          const rowQuality = qualityValues.length
            ? qualityValues.reduce(
                (sum, value) => sum + value,
                0
              ) / qualityValues.length
            : 1;

          const mismatch = rowResults.some(
            (item) =>
              item?.detected_language
                ?.matches_selected_language === false
          );

          const warnings = rowResults.flatMap((item) =>
            Array.isArray(item?.quality?.warnings)
              ? item.quality.warnings
              : []
          );

          translated.push({
            index: rowIndex + 1,
            source: row.join(" | "),
            translation: translatedRow.join(" | "),
            tm_matches: rowResults.flatMap((item) => {
              const matches =
                item?.matches ??
                item?.tm_matches ??
                item?.retrieved_matches ??
                [];

              return Array.isArray(matches) ? matches : [];
            }),
            cells: translatedRow,
            quality: rowQuality,
            strategy: rowResults.length
              ? rowResults
                  .map((item) => item?.strategy)
                  .filter(Boolean)
                  .join(", ")
              : "protected values",
            detected_language: mismatch
              ? normalizeDetectedLanguage(
                  rowResults.find(
                    (item) =>
                      item?.detected_language
                        ?.matches_selected_language === false
                  ),
                  row.join(" | ")
                ) || {
                  selected_language: sourceLanguage,
                  detected_language: "mismatch",
                  matches_selected_language: false,
                }
              : {
                  selected_language: sourceLanguage,
                  detected_language: sourceLanguage,
                  matches_selected_language: true,
                },
            quality_details: {
              warnings,
            },
          });

          setFullResult([...translated]);
        }

        setFullDocumentText(
          translated
            .map((item) => item.translation)
            .join("\n")
        );

        setMessage(
          `Document translated successfully: ${translated.length} rows processed.`
        );

        return;
      }

      /* ======================================================
         NORMAL DOCUMENTS: TXT / DOCX / PDF
      ====================================================== */

      for (
        let index = 0;
        index < segments.length;
        index += 1
      ) {
        const sentence = String(
          segments[index] || ""
        ).trim();

        if (!sentence) {
          continue;
        }

        setMessage(
          `Translating document segment ${index + 1} of ${segments.length}...`
        );

        const data =
          await translateWithTransliterationFallback({
            sourceText: sentence,
            sourceLanguage,
            targetLanguage,
            domain,
            targetAudience,
            preferredStyle,
            topK,
            forceLLM,
            grammarValidation,
          });

        translated.push({
          index: index + 1,
          source: sentence,
          translation: data?.translation || "",
          quality: data?.quality?.score ?? null,
          strategy: data?.strategy || "",
          detected_language:
            normalizeDetectedLanguage(
              data,
              sentence
            ) || null,
          quality_details: data?.quality || null,
        });

        setFullResult([...translated]);
        setFullDocumentText(
          translated
            .map((item) => item.translation)
            .join("\n")
        );
      }

      setMessage(
        `Document translated successfully: ${translated.length} segments processed.`
      );
    } catch (e) {
      setError(
        e?.message ||
          "Could not translate the complete document."
      );
    } finally {
      setDocumentBusy(false);
    }
  }


  /* ==========================================================
     DOCUMENT-LEVEL ADVANCED QUALITY EVALUATION
  ========================================================== */

  async function handleDocumentAdvancedEvaluation() {
    if (!fullResult.length) {
      setError(
        "Translate the complete document before running document-level evaluation."
      );
      return;
    }

    const sourceDocument = fullResult
      .map((item) => String(item.source || "").trim())
      .filter(Boolean)
      .join("\n");

    const translatedDocument = fullResult
      .map((item) => String(item.translation || "").trim())
      .filter(Boolean)
      .join("\n");

    if (!sourceDocument.trim()) {
      setError(
        "The document does not contain usable source text for evaluation."
      );
      return;
    }

    if (!translatedDocument.trim()) {
      setError(
        "The document does not contain usable translations for evaluation."
      );
      return;
    }

    if (!Object.values(selectedMetrics).some(Boolean)) {
      setError(
        "Please select at least one evaluation metric."
      );
      return;
    }

    setDocumentQualityBusy(true);
    setError("");
    setMessage("");
    setDocumentAdvanced(null);

    try {
      const data = await evaluateAdvancedQuality({
        source: sourceDocument,
        target: translatedDocument,
        reference: documentReference,
        source_language: sourceLanguage,
        target_language: targetLanguage,
        run_comet: selectedMetrics.comet,
        run_cometkiwi: selectedMetrics.cometkiwi,
        run_bertscore: selectedMetrics.bertscore,
        run_bleu: selectedMetrics.bleu,
        run_chrf: selectedMetrics.chrf,
        run_ter: selectedMetrics.ter,
        run_llm_mqm: selectedMetrics.llm_mqm,
      });

      setDocumentAdvanced(data);
      setMessage(
        "Document-level advanced quality evaluation completed."
      );
    } catch (e) {
      setError(
        e?.message ||
          "Document-level advanced quality evaluation failed."
      );
    } finally {
      setDocumentQualityBusy(false);
    }
  }


  /* ==========================================================
     DOWNLOAD FULL TRANSLATION
  ========================================================== */

  async function downloadTranslation() {
    if (!fullResult.length) {
      setError(
        "There is no translated document to download."
      );
      return;
    }

    setError("");
    setMessage("Preparing translated document...");

    try {
      const formData = new FormData();

      if (!file) {
        throw new Error("Original document is not available.");
      }

      formData.append("file", file);

      if (
        documentType === "csv" ||
        documentType === "xlsx" ||
        documentType === "xls"
      ) {
        const cells = {};

        fullResult.forEach((row, rowIndex) => {
          if (Array.isArray(row.cells)) {
            row.cells.forEach((value, colIndex) => {
              cells[`${rowIndex}:${colIndex}`] = value;
            });
          }
        });

        formData.append(
          "translations_json",
          JSON.stringify({
            type: "table",
            cells,
          })
        );
      } else {
        const segmentsMap = {};

        fullResult.forEach((item) => {
          segmentsMap[item.source] =
            item.translation;
        });

        formData.append(
          "translations_json",
          JSON.stringify({
            type: "segments",
            segments: segmentsMap,
          })
        );
      }

      const response = await fetch(
        `${API_BASE}/api/documents/export`,
        {
          method: "POST",
          body: formData,
        }
      );

      if (!response.ok) {
        let detail = "Document export failed.";

        try {
          const data = await response.json();
          detail = data?.detail || detail;
        } catch {
          // Keep the default error.
        }

        throw new Error(detail);
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");

      const originalName =
        file.name || "document";

      const baseName = originalName.replace(
        /\.[^/.]+$/,
        ""
      );

      const extension =
        documentType === "docx"
          ? ".docx"
          : documentType === "pdf"
          ? ".pdf"
          : documentType === "xlsx" ||
            documentType === "xls"
          ? ".xlsx"
          : documentType === "csv"
          ? ".csv"
          : ".txt";

      link.href = url;
      link.download = `${baseName}_translated${extension}`;

      document.body.appendChild(link);
      link.click();
      link.remove();

      URL.revokeObjectURL(url);

      setMessage(
        `Translated ${documentType.toUpperCase()} document downloaded successfully.`
      );
    } catch (e) {
      setError(
        e?.message ||
          "Could not export the translated document."
      );
    }
  }


  /* ==========================================================
     METRIC CONTROLS
  ========================================================== */

  function setMetric(
    metric,
    checked
  ) {
    setSelectedMetrics(
      (current) => ({
        ...current,
        [metric]: checked,
      })
    );
  }

  function selectAllMetrics() {
    setSelectedMetrics({
      comet: true,
      cometkiwi: true,
      bertscore: true,
      bleu: true,
      chrf: true,
      ter: true,
      llm_mqm: true,
    });
  }

  function clearAllMetrics() {
    setSelectedMetrics({
      comet: false,
      cometkiwi: false,
      bertscore: false,
      bleu: false,
      chrf: false,
      ter: false,
      llm_mqm: false,
    });
  }


  /* ==========================================================
     FULL DOCUMENT STATISTICS
  ========================================================== */

  const documentStats =
    useMemo(() => {
      if (!fullResult.length) {
        return {
          averageQuality: null,
          languageMismatchCount: 0,
          validationWarnings: 0,
        };
      }

      const qualityValues =
        fullResult
          .map(
            (item) =>
              Number(
                item.quality
              )
          )
          .filter(
            (value) =>
              Number.isFinite(
                value
              )
          );

      const averageQuality =
        qualityValues.length
          ? qualityValues.reduce(
              (sum, value) =>
                sum + value,
              0
            ) /
            qualityValues.length
          : null;

      const languageMismatchCount =
        fullResult.filter(
          (item) =>
            item
              ?.detected_language
              ?.matches_selected_language ===
            false
        ).length;

      const validationWarnings =
        fullResult.filter(
          (item) =>
            Array.isArray(
              item
                ?.quality_details
                ?.warnings
            ) &&
            item.quality_details.warnings.length
        ).length;

      return {
        averageQuality,
        languageMismatchCount,
        validationWarnings,
      };
    }, [fullResult]);


  /* ============================================================
     RENDER
  ============================================================ */

  return (
    <div className="stack-lg documents-page">



      {/* ======================================================
          CONFIGURATION
      ====================================================== */}

      <section className="card">

        <div className="section-heading">
          <div>
            <h3>
              Translation Configuration
            </h3>

            <p>
              These settings are used for selected-text and full-document translation.
            </p>
          </div>
        </div>

        <div className="form-grid">

          <label className="field">
            <span>
              Source Language
            </span>

            <select
              value={
                sourceLanguage
              }
              onChange={(e) =>
                setSourceLanguage(
                  e.target.value
                )
              }
            >
              {languages.map(
                (language) => (
                  <option
                    key={language}
                    value={language}
                  >
                    {language}
                  </option>
                )
              )}
            </select>
          </label>


          <label className="field">
            <span>
              Target Language
            </span>

            <select
              value={
                targetLanguage
              }
              onChange={(e) =>
                setTargetLanguage(
                  e.target.value
                )
              }
            >
              {languages.map(
                (language) => (
                  <option
                    key={language}
                    value={language}
                  >
                    {language}
                  </option>
                )
              )}
            </select>
          </label>


          <label className="field">
            <span>
              Domain
            </span>

            <select
              value={domain}
              onChange={(e) =>
                setDomain(
                  e.target.value
                )
              }
            >
              {domains.map(
                (item) => (
                  <option
                    key={item}
                    value={item}
                  >
                    {item}
                  </option>
                )
              )}
            </select>
          </label>


          
          <label className="field">
            <span>Target Audience (Optional)</span>
            <select
              value={targetAudience}
              className={targetAudience === "" ? "is-placeholder" : ""}
              onChange={(e) => setTargetAudience(e.target.value)}
            >
              <option value="">Enter target audience</option>
              <option value="General public">General public</option>
              <option value="Students">Students</option>
              <option value="Children">Children</option>
              <option value="Professionals">Professionals</option>
              <option value="Government officials">Government officials</option>
              <option value="Technical experts">Technical experts</option>
            </select>
          </label>

          <label className="field">
            <span>Preferred Style (Optional)</span>
            <select
              value={preferredStyle}
              className={preferredStyle === "" ? "is-placeholder" : ""}
              onChange={(e) => setPreferredStyle(e.target.value)}
            >
              <option value="">Enter preferred style</option>
              <option value="Formal">Formal</option>
              <option value="Informal">Informal</option>
              <option value="Simple">Simple</option>
              <option value="Technical">Technical</option>
              <option value="Conversational">Conversational</option>
            </select>
          </label>


          <label className="field">
            <span>
              TM Top-K
            </span>

            <input
              type="number"
              min="1"
              max="50"
              value={topK}
              onChange={(e) =>
                setTopK(
                  e.target.value
                )
              }
            />
          </label>

        </div>


        <div className="translation-options">

          <div className="translation-option">
            <label className="translation-option__header">
              <input
                type="checkbox"
                checked={forceLLM}
                onChange={(e) => setForceLLM(e.target.checked)}
              />
              <span>Force LLM generation</span>
              <span className="translation-option__badge">Optional</span>
            </label>
            <p className="translation-option__description">
              Generate the translation directly with the language model rather than prioritizing a Translation Memory match.
            </p>
          </div>

          <div className="translation-option">
            <label className="translation-option__header">
              <input
                type="checkbox"
                checked={grammarValidation}
                onChange={(e) => setGrammarValidation(e.target.checked)}
              />
              <span>Enable grammar validation</span>
              <span className="translation-option__badge">Optional</span>
            </label>
            <p className="translation-option__description">
              Check grammatical-number consistency and flag possible issues for review.
            </p>
          </div>

        </div>


        {meta && (
          <div className="small-note input-config-note">

            <span>
              Model
            </span>

            <strong>
              {meta.llm_model ||
                "Not reported"}
            </strong>

            <span className="note-divider">
              ·
            </span>

            <span>
              TM relevance
            </span>

            <strong>
              {meta.tm_min_relevance ??
                0.70}
            </strong>

          </div>
        )}

      </section>


{/* LANGUAGE CONFIGURATION WARNING */}

{sourceLanguage === targetLanguage && (
  <div className="documents-language-warning">
    <span className="warning-icon">⚠</span>

    <div>
      <strong>
        Source and target languages must be different.
      </strong>

      <p>
        Please select different source and target languages
        before translating the document.
      </p>
    </div>
  </div>
)}


      {/* ======================================================
          UPLOAD
      ====================================================== */}

      <section className="card">

        <div className="section-heading">

          <div>
            <span className="card-eyebrow">
              DOCUMENT
            </span>

            <h3>
              Upload Document
            </h3>

            <p>
              Upload TXT, DOCX, PDF, CSV, XLSX, or XLS.
            </p>
          </div>

          {file && (
            <span className="badge">
              {file.name}
            </span>
          )}

        </div>


        <label className="field">

          <span>
            Select document
          </span>

          <input
            type="file"
            accept=".txt,.docx,.pdf,.csv,.xlsx,.xls"
            onChange={
              handleUpload
            }
            disabled={
              uploadBusy
            }
          />

        </label>

      </section>


      {/* ======================================================
          EXTRACTED DOCUMENT
      ====================================================== */}

      {documentText && (
        <section className="card">

          <div className="section-heading">

            <div>
              <span className="card-eyebrow">
                EXTRACTED DOCUMENT
              </span>

              <h3>
                Select Text to Translate
              </h3>

              <p>
                Highlight a sentence, paragraph, or any portion of the extracted document.
              </p>
            </div>

            <span className="badge">
              {segments.length} segments
            </span>

          </div>


          <label className="field">

            <span>
              Document text
            </span>

            <textarea
              rows="16"
              value={
                documentText
              }
              onSelect={
                handleTextSelection
              }
              onChange={(e) => {
                setDocumentText(
                  e.target.value
                );
                setSegments(
                  e.target.value
                    .split(
                      /(?<=[.!?।！？])\s+|\n+/
                    )
                    .map(
                      (item) =>
                        item.trim()
                    )
                    .filter(Boolean)
                );
              }}
            />

          </label>


          {selectedText && (
  <div className="selected-text-action">

    <div className="selected-text-content">

      <span className="selected-text-label">
        SELECTED TEXT
      </span>

      <p>
        {selectedText}
      </p>

    </div>


    <div className="selected-text-buttons">

      <button
        className="primary"
        onClick={handleTranslateSelected}
        disabled={translateBusy}
      >
        {translateBusy
          ? "Translating..."
          : "Translate Selected Text"}
      </button>


      <button
        type="button"
        className="clear-button"
        onClick={clearSelection}
      >
        Clear Selection
      </button>

    </div>

  </div>
)}

        </section>
      )}


      {/* ======================================================
          SELECTED TEXT TRANSLATION
      ====================================================== */}

      {selectedText && (
        <section className="card">

          <div className="section-heading">

            <div>
              <span className="card-eyebrow">
                SELECTED TEXT TRANSLATION
              </span>

              <h3>
                Translation Result
              </h3>

              <p>
                Review the translation, language detection, and validation results.
              </p>
            </div>

            {result?.strategy && (
              <span className="badge">
                {result.strategy}
              </span>
            )}

          </div>


          <GrammarValidationReport result={result} enabled={grammarValidationForResult} />

          <div className="workspace-grid">

            <label className="field">

              <span>
                Source
              </span>

              <textarea
                rows="7"
                value={
                  selectedText
                }
                readOnly
              />

            </label>


            <label className="field">

              <span>
                Translation
              </span>

              <textarea
                rows="7"
                value={
                  translation
                }
                onChange={(e) =>
                  setTranslation(
                    e.target.value
                  )
                }
                placeholder="Translation appears here..."
              />

            </label>

          </div>


          {/* ==================================================
              INPUT LANGUAGE DETECTION
          ================================================== */}

          {result?.detected_language && (
            <div className="input-analysis">

              <div className="analysis-header">

                <div>
                  <span className="analysis-eyebrow">
                    INPUT ANALYSIS
                  </span>

                  <h4>
                    Language Detection
                  </h4>
                </div>

                <span
                  className={
                    result.detected_language
                      .matches_selected_language
                      ? "status-badge success"
                      : "status-badge warning"
                  }
                >
                  {result.detected_language
                    .matches_selected_language
                    ? "Language OK"
                    : "Mismatch"}
                </span>

              </div>


              <div className="language-details">

                <div className="language-item">
                  <span>
                    Selected source
                  </span>

                  <strong>
                    {result.detected_language
                      .selected_language}
                  </strong>
                </div>

                <div className="language-arrow">
                  →
                </div>

                <div className="language-item">
                  <span>
                    Detected input
                  </span>

                  <strong>
                    {result.detected_language
                      .detected_language}
                  </strong>
                </div>

              </div>


              {result.detected_language
                .matches_selected_language ? (
                <div className="analysis-success">
                  ✓ Input language matches the selected source language.
                </div>
              ) : (
                <div className="analysis-warning">
                  ⚠ The input appears to be{" "}
                  <strong>
                    {result.detected_language
                      .detected_language}
                  </strong>
                  , but the selected source language is{" "}
                  <strong>
                    {result.detected_language
                      .selected_language}
                  </strong>.
                </div>
              )}

            </div>
          )}


          {/* ==================================================
              BASIC VALIDATION
          ================================================== */}

          {basicQuality && (
            <div className="basic-validation-panel">

              <div className="validation-heading">

                <div>
                  <span className="validation-eyebrow">
                    QUALITY CHECK
                  </span>

                  <h4>
                    Basic Validation
                  </h4>
                </div>

                <span className="status-badge success">
                  Completed
                </span>

              </div>


              <div className="validation-grid">

                <div className="validation-card">
                  <span>
                    Quality Score
                  </span>

                  <strong className="score-value">
                    {basicQuality.score !==
                      undefined &&
                    basicQuality.score !==
                      null
                      ? `${Math.round(
                          Number(
                            basicQuality.score
                          ) * 100
                        )}%`
                      : "—"}
                  </strong>
                </div>


                <div className="validation-card">
                  <span>
                    Numbers
                  </span>

                  <strong
                    className={
                      basicQuality.number_preservation
                        ? "validation-ok"
                        : "validation-warning"
                    }
                  >
                    {basicQuality.number_preservation
                      ? "✓ OK"
                      : "⚠ Mismatch"}
                  </strong>
                </div>


                <div className="validation-card">
                  <span>
                    Terminology
                  </span>

                  <strong
                    className={
                      basicQuality.terminology_ok
                        ? "validation-ok"
                        : "validation-warning"
                    }
                  >
                    {basicQuality.terminology_ok
                      ? "✓ OK"
                      : "⚠ Check"}
                  </strong>
                </div>


                <div className="validation-card">
                  <span>
                    Source Language
                  </span>

                  <strong
                    className={
                      result?.detected_language
                        ?.matches_selected_language
                        ? "validation-ok"
                        : "validation-warning"
                    }
                  >
                    {result?.detected_language
                      ?.matches_selected_language
                      ? "✓ OK"
                      : "⚠ Mismatch"}
                  </strong>
                </div>

              </div>


              {Array.isArray(
                basicQuality.warnings
              ) &&
              basicQuality.warnings.length > 0 && (
                <div className="analysis-warning">
                  <strong>
                    Validation warnings:
                  </strong>

                  <ul>
                    {basicQuality.warnings.map(
                      (warning, index) => (
                        <li
                          key={
                            `${warning}-${index}`
                          }
                        >
                          {warning}
                        </li>
                      )
                    )}
                  </ul>
                </div>
              )}


              {Array.isArray(
                basicQuality.notes
              ) &&
              basicQuality.notes.length > 0 && (
                <div className="analysis-success">
                  <strong>
                    Notes:
                  </strong>

                  <ul>
                    {basicQuality.notes.map(
                      (note, index) => (
                        <li
                          key={
                            `${note}-${index}`
                          }
                        >
                          {note}
                        </li>
                      )
                    )}
                  </ul>
                </div>
              )}

            </div>
          )}

        </section>
      )}

      {/* ======================================================
          REFERENCE + ADVANCED QUALITY
      ====================================================== */}

      {selectedText && translation && (
        <section className="card">

          <div className="section-heading">

            <div>
              <span className="card-eyebrow">
                ADVANCED QUALITY EVALUATION
              </span>

              <h3>
                Advanced Quality Evaluation
              </h3>

              <p>
                Evaluate the selected translation using COMET, COMETKiwi, BERTScore, BLEU, chrF++, TER, and LLM-MQM.
              </p>
            </div>

          </div>


          <label className="field">

            <span>
              Reference translation
              <small>
                {" "}
                (required for reference-based metrics)
              </small>
            </span>

            <textarea
              rows="4"
              value={
                reference
              }
              onChange={(e) =>
                setReference(
                  e.target.value
                )
              }
              placeholder="Enter a trusted reference translation for reference-based metrics..."
            />

          </label>


          {/* ==================================================
              METRIC SELECTION
          ================================================== */}

          <div className="metric-selection">

            <div className="section-heading">

              <div>
                <h4>
                  Select Evaluation Metrics
                </h4>

                <p>
                  Choose which metrics should be executed.
                </p>
              </div>

              <div className="button-row">

                <button
                  type="button"
                  className="clear-button"
                  onClick={
                    selectAllMetrics
                  }
                >
                  Select All
                </button>

                <button
                  type="button"
                  className="clear-button"
                  onClick={
                    clearAllMetrics
                  }
                >
                  Clear All
                </button>

              </div>

            </div>


            <div className="metric-grid">

              {Object.keys(
                selectedMetrics
              ).map(
                (metric) => (
                  <label
                    className="metric-option"
                    key={metric}
                  >
                    <input
                      type="checkbox"
                      checked={
                        selectedMetrics[
                          metric
                        ]
                      }
                      onChange={(e) =>
                        setMetric(
                          metric,
                          e.target.checked
                        )
                      }
                    />

                    <span>
                      <strong>
                        {prettyMetric(
                          metric
                        )}
                      </strong>

                      <small>
                        {metric === "comet" &&
                          "Reference-based semantic quality"}

                        {metric === "cometkiwi" &&
                          "Reference-free quality estimation"}

                        {metric === "bertscore" &&
                          "Semantic similarity"}

                        {metric === "bleu" &&
                          "N-gram reference-based evaluation"}

                        {metric === "chrf" &&
                          "Character n-gram evaluation"}

                        {metric === "ter" &&
                          "Translation edit rate"}

                        {metric === "llm_mqm" &&
                          "LLM-based MQM evaluation"}
                      </small>
                    </span>
                  </label>
                )
              )}

            </div>

          </div>


          <div className="button-row">

            <button
              className="primary"
              onClick={
                handleAdvancedEvaluation
              }
              disabled={
                qualityBusy ||
                !translation.trim()
              }
            >
              {qualityBusy
                ? "Evaluating..."
                : "Run Advanced Quality Evaluation"}
            </button>

          </div>


          {/* ==================================================
              ADVANCED RESULTS
          ================================================== */}

          {advanced && (
            <div className="advanced-results">

              <div className="validation-grid">

                <div className="validation-card">
                  <span>
                    Available metrics
                  </span>

                  <strong>
                    {advanced.available_metrics ??
                      Object.values(
                        advanced.metrics ||
                          {}
                      ).filter(
                        metricIsAvailable
                      ).length}
                  </strong>
                </div>

                <div className="validation-card">
                  <span>
                    Reference
                  </span>

                  <strong>
                    {reference.trim()
                      ? "Provided"
                      : "Not provided"}
                  </strong>
                </div>

              </div>


              <div className="metric-results-grid">

                {Object.entries(
                  advanced.metrics || {}
                ).map(
                  ([name, metric]) => {

                    const available =
                      metricIsAvailable(
                        metric
                      );

                    return (
                      <div
                        className="metric-result-card"
                        key={name}
                      >

                        <div className="metric-result-header">

                          <strong>
                            {prettyMetric(
                              name
                            )}
                          </strong>

                          <span
                            className={
                              available
                                ? "status-badge success"
                                : "status-badge warning"
                            }
                          >
                            {available
                              ? "Available"
                              : "Unavailable"}
                          </span>

                        </div>


                        <div className="metric-result-score">
                          {available
                            ? formatMetricScore(
                                name,
                                metric.score
                              )
                            : "—"}
                        </div>


                        {metric.reason && (
                          <p className="metric-error">
                            {metric.reason}
                          </p>
                        )}


                        {metric.summary && (
                          <p className="metric-summary">
                            {metric.summary}
                          </p>
                        )}


                        {metric.details?.summary && (
                          <p className="metric-summary">
                            {metric.details.summary}
                          </p>
                        )}


                        {metric.details?.error_counts && (
                          <div className="small-note">
                            Errors:{" "}
                            {metric.details.error_counts.total}
                            {" · "}
                            Minor:{" "}
                            {metric.details.error_counts.minor}
                            {" · "}
                            Major:{" "}
                            {metric.details.error_counts.major}
                            {" · "}
                            Critical:{" "}
                            {metric.details.error_counts.critical}
                          </div>
                        )}

                      </div>
                    );
                  }
                )}

              </div>

            </div>
          )}

        </section>
      )}


      {/* ======================================================
          FULL DOCUMENT TRANSLATION
      ====================================================== */}

      {documentText && (
        <section className="card">

          <div className="section-heading">

            <div>
              <span className="card-eyebrow">
                FULL DOCUMENT TRANSLATION
              </span>

              <h3>
                Translate Entire Document
              </h3>

              <p>
                Translate the complete extracted document while preserving sentence, row, and column structure using the same TM + terminology + LLM pipeline.
              </p>
            </div>

          </div>


          <button
            className="primary"
            onClick={
              handleTranslateEntireDocument
            }
            disabled={
              documentBusy ||
              (!segments.length && !tableRows.length)
            }
          >
            {documentBusy
              ? "Translating Document..."
              : "Translate Entire Document"}
          </button>


          {fullResult.length > 0 && (
            <div className="stack-md">

              <div className="validation-grid">

                <div className="validation-card">
                  <span>
                    Segments
                  </span>

                  <strong>
                    {fullResult.length}
                  </strong>
                </div>


                <div className="validation-card">
                  <span>
                    Average Quality
                  </span>

                  <strong>
                    {documentStats.averageQuality !==
                      null
                      ? `${Math.round(
                          documentStats.averageQuality *
                            100
                        )}%`
                      : "—"}
                  </strong>
                </div>


                <div className="validation-card">
                  <span>
                    Language Mismatches
                  </span>

                  <strong
                    className={
                      documentStats.languageMismatchCount
                        ? "validation-warning"
                        : "validation-ok"
                    }
                  >
                    {documentStats.languageMismatchCount
                      ? `⚠ ${documentStats.languageMismatchCount}`
                      : "✓ 0"}
                  </strong>
                </div>


                <div className="validation-card">
                  <span>
                    Validation Warnings
                  </span>

                  <strong
                    className={
                      documentStats.validationWarnings
                        ? "validation-warning"
                        : "validation-ok"
                    }
                  >
                    {documentStats.validationWarnings
                      ? `⚠ ${documentStats.validationWarnings}`
                      : "✓ 0"}
                  </strong>
                </div>

              </div>


              <div className="table-wrap">

                <table>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Source</th>
                      <th>Translation</th>
                      <th>Detected Language</th>
                      <th>Quality</th>
                      <th>Grammar</th>
                      <th>Strategy</th>
                    </tr>
                  </thead>

                  <tbody>
                    {fullResult.map(
                      (item) => (
                        <tr
                          key={
                            item.index
                          }
                        >
                          <td>
                            {item.index}
                          </td>

                          <td>
                            {item.source}
                          </td>

                          <td>
                            {item.translation}
                          </td>

                          <td>
                            {item
                              .detected_language
                              ?.detected_language ||
                              "—"}
                          </td>

                          <td>
                            {item.quality !==
                              null &&
                            item.quality !==
                              undefined
                              ? `${Math.round(
                                  Number(
                                    item.quality
                                  ) * 100
                                )}%`
                              : "—"}
                          </td>

                          <td>
                            {grammarValidationForFullDocument
                              ? (item.grammatical_number?.status || "—").replaceAll("_", " ")
                              : "Not run"}
                          </td>

                          <td>
                            {item.strategy ||
                              "—"}
                          </td>
                        </tr>
                      )
                    )}
                  </tbody>
                </table>

              </div>


              <label className="field">

                <span>
                  Translated document
                </span>

                <textarea
                  rows="14"
                  value={
                    fullDocumentText
                  }
                  readOnly
                />

              </label>


              {/* ==================================================
                  DOCUMENT-LEVEL ADVANCED QUALITY
              ================================================== */}

              <section className="document-quality-section">

                <div className="section-heading">

                  <div>
                    <span className="card-eyebrow">
                      DOCUMENT QUALITY EVALUATION
                    </span>

                    <h3>
                      Document-Level Advanced Evaluation
                    </h3>

                    <p>
                      Evaluate the complete translated document once, using
                      the same selected metrics as the sentence-level evaluation.
                    </p>
                  </div>

                  <span className="badge">
                    {fullResult.length} translated segments
                  </span>

                </div>


                <label className="field">

                  <span>
                    Reference document
                    <small>
                      {" "}
                      (required for reference-based metrics)
                    </small>
                  </span>

                  <textarea
                    rows="10"
                    value={documentReference}
                    onChange={(e) =>
                      setDocumentReference(
                        e.target.value
                      )
                    }
                    placeholder="Paste the trusted reference translation for the complete document. Keep the same sentence order as the source document."
                  />

                </label>


                <div className="document-evaluation-note">

                  <strong>
                    How this works
                  </strong>

                  <p>
                    The complete source document and complete translated document
                    are evaluated together. Translation itself remains
                    sentence-by-sentence and is not repeated by this step.
                  </p>

                  {!documentReference.trim() && (
                    <p>
                      Without a reference, reference-based metrics such as
                      BLEU, chrF++, and TER may be unavailable. Other metrics
                      may also require a reference depending on the evaluator.
                    </p>
                  )}

                </div>


                <div className="metric-selection">

                  <div className="section-heading">

                    <div>
                      <h4>
                        Select Document Evaluation Metrics
                      </h4>

                      <p>
                        These selections are applied when document-level
                        evaluation is run.
                      </p>
                    </div>

                    <div className="button-row">

                      <button
                        type="button"
                        className="clear-button"
                        onClick={
                          selectAllMetrics
                        }
                      >
                        Select All
                      </button>

                      <button
                        type="button"
                        className="clear-button"
                        onClick={
                          clearAllMetrics
                        }
                      >
                        Clear All
                      </button>

                    </div>

                  </div>


                  <div className="metric-grid">

                    {Object.keys(
                      selectedMetrics
                    ).map(
                      (metric) => (
                        <label
                          className="metric-option"
                          key={`document-${metric}`}
                        >

                          <input
                            type="checkbox"
                            checked={
                              selectedMetrics[
                                metric
                              ]
                            }
                            onChange={(e) =>
                              setMetric(
                                metric,
                                e.target.checked
                              )
                            }
                          />

                          <span>

                            <strong>
                              {prettyMetric(
                                metric
                              )}
                            </strong>

                            <small>
                              {metric === "comet" &&
                                "Reference-based semantic quality"}

                              {metric === "cometkiwi" &&
                                "Reference-free quality estimation"}

                              {metric === "bertscore" &&
                                "Semantic similarity"}

                              {metric === "bleu" &&
                                "N-gram reference-based evaluation"}

                              {metric === "chrf" &&
                                "Character n-gram evaluation"}

                              {metric === "ter" &&
                                "Translation edit rate"}

                              {metric === "llm_mqm" &&
                                "LLM-based MQM evaluation"}
                            </small>

                          </span>

                        </label>
                      )
                    )}

                  </div>

                </div>


                <div className="button-row">

                  <button
                    className="primary"
                    onClick={
                      handleDocumentAdvancedEvaluation
                    }
                    disabled={
                      documentQualityBusy ||
                      !fullResult.length
                    }
                  >
                    {documentQualityBusy
                      ? "Evaluating Document..."
                      : "Run Document-Level Evaluation"}
                  </button>

                </div>


                {documentAdvanced && (
                  <div className="advanced-results">

                    <div className="validation-grid">

                      <div className="validation-card">

                        <span>
                          Available metrics
                        </span>

                        <strong>
                          {documentAdvanced.available_metrics ??
                            Object.values(
                              documentAdvanced.metrics ||
                                {}
                            ).filter(
                              metricIsAvailable
                            ).length}
                        </strong>

                      </div>


                      <div className="validation-card">

                        <span>
                          Reference
                        </span>

                        <strong>
                          {documentReference.trim()
                            ? "Provided"
                            : "Not provided"}
                        </strong>

                      </div>


                      <div className="validation-card">

                        <span>
                          Segments evaluated
                        </span>

                        <strong>
                          {fullResult.length}
                        </strong>

                      </div>


                      <div className="validation-card">

                        <span>
                          Evaluation type
                        </span>

                        <strong>
                          Document
                        </strong>

                      </div>

                    </div>


                    <div className="metric-results-grid">

                      {Object.entries(
                        documentAdvanced.metrics || {}
                      ).map(
                        ([name, metric]) => {

                          const available =
                            metricIsAvailable(
                              metric
                            );

                          return (
                            <div
                              className="metric-result-card"
                              key={`document-result-${name}`}
                            >

                              <div className="metric-result-header">

                                <strong>
                                  {prettyMetric(
                                    name
                                  )}
                                </strong>

                                <span
                                  className={
                                    available
                                      ? "status-badge success"
                                      : "status-badge warning"
                                  }
                                >
                                  {available
                                    ? "Available"
                                    : "Unavailable"}
                                </span>

                              </div>


                              <div className="metric-result-score">
                                {available
                                  ? formatMetricScore(
                                      name,
                                      metric.score
                                    )
                                  : "—"}
                              </div>


                              {metric.reason && (
                                <p className="metric-error">
                                  {metric.reason}
                                </p>
                              )}


                              {metric.summary && (
                                <p className="metric-summary">
                                  {metric.summary}
                                </p>
                              )}


                              {metric.details?.summary && (
                                <p className="metric-summary">
                                  {metric.details.summary}
                                </p>
                              )}


                              {metric.details?.error_counts && (
                                <div className="small-note">
                                  Errors:{" "}
                                  {metric.details.error_counts.total}
                                  {" · "}
                                  Minor:{" "}
                                  {metric.details.error_counts.minor}
                                  {" · "}
                                  Major:{" "}
                                  {metric.details.error_counts.major}
                                  {" · "}
                                  Critical:{" "}
                                  {metric.details.error_counts.critical}
                                </div>
                              )}

                            </div>
                          );
                        }
                      )}

                    </div>

                  </div>
                )}

              </section>


              <div className="button-row">

                <button
                  className="success"
                  onClick={
                    downloadTranslation
                  }
                >
                  Download Translated Document
                </button>

              </div>

            </div>
          )}

        </section>
      )}

    </div>
  );
}
