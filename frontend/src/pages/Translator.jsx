import {
  useEffect,
  useState,
} from "react";

import {
  addTM,
  evaluateAdvancedQuality,
  getMeta,
  translateText,
} from "../api";

import "../styles/grammar-validation-ui.css";

import "../styles/Translator.css";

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
   LANGUAGES
============================================================ */

const languages = [
  "English",
  "Hindi",
];


/* ============================================================
   DOMAINS
============================================================ */

const domains = [
  "general",
  "Agriculture",
  "Government & Policy",
  "Medical",
  "Tourism",
  "Technical",
];


/* ============================================================
   TRANSLATOR
============================================================ */

export default function Translator() {

  /* ==========================================================
     TRANSLATION STATE
  ========================================================== */

  const [source, setSource] =
    useState("");

  const [translation, setTranslation] =
    useState("");

  const [reference, setReference] =
    useState("");


  /* ==========================================================
     CONFIGURATION
  ========================================================== */

  const [sourceLanguage, setSourceLanguage] =
    useState("English");

  const [targetLanguage, setTargetLanguage] =
    useState("Hindi");

  const [domain, setDomain] =
    useState("general");

  const [topK, setTopK] =
    useState(5);

  const [forceLLM, setForceLLM] =
    useState(false);

  const [targetAudience, setTargetAudience] =
  useState("");

  const [preferredStyle, setPreferredStyle] =
  useState("");
  // Optional grammar assessment/correction. Disabled by default because
  // it can add extra LLM calls and increase translation time.
  const [grammarValidation, setGrammarValidation] =
    useState(false);

  // Remember the checkbox value used for the current result.
  // Changing the checkbox after translation must not change the old report.
  const [grammarValidationForResult, setGrammarValidationForResult] =
    useState(false);


  /* ==========================================================
     API / RESULT STATE
  ========================================================== */

  const [meta, setMeta] =
    useState(null);

  const [result, setResult] =
    useState(null);

  const [basicQuality, setBasicQuality] =
    useState(null);

  const [advanced, setAdvanced] =
    useState(null);


  /* ==========================================================
     LOADING STATE
  ========================================================== */

  const [busy, setBusy] =
    useState(false);

  const [qualityBusy, setQualityBusy] =
    useState(false);


  /* ==========================================================
     MESSAGE
  ========================================================== */

  const [message, setMessage] =
    useState("");


  /* ==========================================================
     ADVANCED QUALITY METRIC SELECTION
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
     LOAD META
  ========================================================== */

  useEffect(() => {

    getMeta()

      .then(setMeta)

      .catch(() => {});

  }, []);


  /* ==========================================================
     TRANSLATE
  ========================================================== */

  async function handleTranslate() {

    if (!source.trim()) {

      setMessage(
        "Please enter source text first."
      );

      return;
    }


    if (
      sourceLanguage ===
      targetLanguage
    ) {

      setMessage(
        "Source and target languages must be different."
      );

      return;
    }


    setBusy(true);

    // Capture the setting for this request, not the live checkbox afterward.
    setGrammarValidationForResult(grammarValidation);
    setResult(null);
    setTranslation("");

    setMessage("");

    setAdvanced(null);

    setBasicQuality(null);


    try {

      const data =
        await translateText({

          source_text:
            source,

          source_language:
            sourceLanguage,

          target_language:
            targetLanguage,

          domain,

          top_k:
            Number(topK),

          force_llm:
            forceLLM,

          use_tm:
            !forceLLM,

          grammar_validation:
            grammarValidation,

          target_audience: targetAudience,
          
          preferred_style: preferredStyle,

        });
      console.log("[Translator] API response:", data);

      setResult(data);


      setTranslation(
        data.translation || ""
      );


      /*
       * The translation endpoint already
       * returns the basic validation result.
       */

      setBasicQuality(
        data.quality || null
      );


    } catch (e) {

      setMessage(
        e?.message ||
        "Translation failed."
      );

    } finally {

      setBusy(false);

    }

  }


  /* ==========================================================
     CLEAR CURRENT TRANSLATION WORKSPACE
  ========================================================== */

  function handleClear() {

    /*
     * Clear source text.
     */

    setSource("");


    /*
     * Clear generated/editable translation.
     */

    setTranslation("");


    /*
     * Clear reference translation.
     */

    setReference("");


    /*
     * Clear translation result.

     * This removes:
     * - TM matches
     * - terminology matches
     * - detected language
     * - strategy
     * - translation metadata
     */

    setResult(null);
    setGrammarValidationForResult(false);


    /*
     * Clear basic validation.
     */

    setBasicQuality(null);


    /*
     * Clear advanced evaluation.
     */

    setAdvanced(null);


    /*
     * Clear messages.
     */

    setMessage("");


    /*
     * Reset loading state.
     */

    setBusy(false);

    setQualityBusy(false);

  }


  /* ==========================================================
     ADVANCED QUALITY EVALUATION
  ========================================================== */

  async function handleAdvanced() {

    if (!source.trim()) {

      setMessage(
        "Please enter source text first."
      );

      return;
    }


    if (!translation.trim()) {

      setMessage(
        "Please translate the source text first."
      );

      return;
    }


    /*
     * Check whether at least one metric
     * has been selected.
     */

    const anyMetricSelected =
      Object.values(
        selectedMetrics
      ).some(Boolean);


    if (!anyMetricSelected) {

      setMessage(
        "Please select at least one evaluation metric."
      );

      return;
    }


    setQualityBusy(true);

    setMessage("");


    try {

      const data =
        await evaluateAdvancedQuality({

          source,

          target:
            translation,

          reference,

          source_language:
            sourceLanguage,

          target_language:
            targetLanguage,


          /* COMET */

          run_comet:
            selectedMetrics.comet,


          /* COMETKiwi */

          run_cometkiwi:
            selectedMetrics.cometkiwi,


          /* BERTScore */

          run_bertscore:
            selectedMetrics.bertscore,

          // BLEU
            run_bleu:
              selectedMetrics.bleu,

            // chrF++
            run_chrf:
              selectedMetrics.chrf,

            // TER
            run_ter:
              selectedMetrics.ter,

          /* LLM-MQM */

          run_llm_mqm:
            selectedMetrics.llm_mqm,

        });


      setAdvanced(data);


    } catch (e) {

      setMessage(
        e?.message ||
        "Advanced quality evaluation failed."
      );

    } finally {

      setQualityBusy(false);

    }

  }


  /* ==========================================================
     APPROVE & SAVE TO TRANSLATION MEMORY
  ========================================================== */

  async function approveToTM() {

    if (!source.trim()) {

      setMessage(
        "Source text is required."
      );

      return;
    }


    if (!translation.trim()) {

      setMessage(
        "Translation is required."
      );

      return;
    }


    try {

      await addTM({

        source_text:
          source,

        target_text:
          translation,

        source_language:
          sourceLanguage,

        target_language:
          targetLanguage,

        domain,

        quality_score:
          basicQuality?.score ?? 1,

        status:
          "approved",

      });


      setMessage(
        "Translation saved to Translation Memory."
      );


    } catch (e) {

      setMessage(
        e?.message ||
        "Failed to save translation to Translation Memory."
      );

    }

  }


  /* ==========================================================
     SELECT ALL METRICS
  ========================================================== */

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


  /* ==========================================================
     CLEAR ALL METRICS
  ========================================================== */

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
     RENDER
  ========================================================== */

  return (

    <div className="stack-lg">


      {/* ======================================================
          MESSAGE
      ====================================================== */}

      {message && (

        <div className="alert">

          {message}

        </div>

      )}


      {/* ======================================================
          TRANSLATION CONFIGURATION
      ====================================================== */}

      <section className="card translation-config">

        <div className="section-heading">

          <div>

            <h3>
              Translation Configuration
            </h3>

            <p>
              Configure the translation process.
            </p>

          </div>

        </div>


        <div className="form-grid">


          {/* SOURCE LANGUAGE */}

          <Select
            label="Source language"
            value={sourceLanguage}
            onChange={setSourceLanguage}
            options={languages}
          />


          {/* TARGET LANGUAGE */}

          <Select
            label="Target language"
            value={targetLanguage}
            onChange={setTargetLanguage}
            options={languages}
          />


          {/* DOMAIN */}

          <Select
            label="Domain"
            value={domain}
            onChange={setDomain}
            options={domains}
          />

                    {/* TARGET AUDIENCE */}
          <Select
            label="Target audience (optional)"
            value={targetAudience}
            onChange={setTargetAudience}
            placeholder="Enter target audience"
            options={[
              "General public",
              "Students",
              "Children",
              "Professionals",
              "Government officials",
              "Technical experts",
            ]}
          />

          {/* PREFERRED STYLE */}
          <Select
            label="Preferred style (optional)"
            value={preferredStyle}
            onChange={setPreferredStyle}
            placeholder="Enter preferred style"
            options={[
              "Formal",
              "Informal",
              "Simple",
              "Technical",
              "Conversational",
            ]}
          />

          {/* TM TOP-K */}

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


        {/* OPTIONAL TRANSLATION SETTINGS */}
        <div className="translation-options">
          <div className="translation-option">
            <label className="translation-option__header">
              <input
                type="checkbox"
                checked={forceLLM}
                onChange={(e) => setForceLLM(e.target.checked)}
              />
              <span>Force LLM</span>
              <span className="translation-option__badge">Optional</span>
            </label>
            <p className="translation-option__description">
              Generate the translation directly with the language model, bypassing normal Translation Memory-first selection.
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
              Check grammatical-number consistency and review flagged translation concerns before saving.
            </p>
          </div>
        </div>

      </section>


      {/* ======================================================
          INPUT + OUTPUT
      ====================================================== */}

      <div className="workspace-grid">


        {/* ====================================================
            INPUT
        ==================================================== */}

        <section className="card translation-input-card">


          <div className="section-heading">

            <div>

              <span className="card-eyebrow">
                INPUT
              </span>

              <h3>
                Translation Input
              </h3>

              <p>
                Enter a sentence or paragraph to translate.
              </p>

            </div>


            <span className="input-badge">
              Source
            </span>

          </div>


          {/* SOURCE TEXT */}

          <label className="field">

            <span>
              Source text
            </span>

            <textarea
              rows="10"
              value={source}
              onChange={(e) => {

                setSource(
                  e.target.value
                );

                /*
                 * Previous results are no longer
                 * valid after source text changes.
                 */

                setResult(null);

                setBasicQuality(null);

                setAdvanced(null);

                setTranslation("");

                setMessage("");

              }}
              placeholder="Enter a sentence or paragraph..."
            />

          </label>


          {/* ==================================================
              TRANSLATE + CLEAR
          ================================================== */}

          <div className="translation-actions">


            {/* TRANSLATE */}

            <button
              className="primary translate-button"
              onClick={
                handleTranslate
              }
              disabled={
                busy ||
                !source.trim()
              }
            >

              {busy
                ? "Translating..."
                : "Translate"}

            </button>


            {/* CLEAR */}

            <button
              type="button"
              className="clear-button"
              onClick={
                handleClear
              }
              disabled={
                busy ||
                (
                  !source.trim() &&
                  !translation.trim() &&
                  !result &&
                  !basicQuality &&
                  !advanced &&
                  !reference.trim()
                )
              }
            >

              Clear

            </button>

          </div>


          {/* ==================================================
              MODEL / TM INFORMATION
          ================================================== */}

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


          {/* ==================================================
              LANGUAGE DETECTION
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
                    result
                      .detected_language
                      .matches_selected_language

                      ? "status-badge success"

                      : "status-badge warning"
                  }
                >

                  {result
                    .detected_language
                    .matches_selected_language

                    ? "Language OK"

                    : "Mismatch"}

                </span>

              </div>


              <div className="language-details">


                {/* SELECTED LANGUAGE */}

                <div className="language-item">

                  <span>
                    Selected source
                  </span>

                  <strong>
                    {
                      result
                        .detected_language
                        .selected_language
                    }
                  </strong>

                </div>


                <div className="language-arrow">
                  →
                </div>


                {/* DETECTED LANGUAGE */}

                <div className="language-item">

                  <span>
                    Detected input
                  </span>

                  <strong>
                    {
                      result
                        .detected_language
                        .detected_language
                    }
                  </strong>

                </div>

              </div>


              {result
                .detected_language
                .matches_selected_language ? (

                <div className="analysis-success">

                  ✓ Input language matches the selected
                  source language.

                </div>

              ) : (

                <div className="analysis-warning">

                  ⚠ The input appears to be{" "}

                  <strong>
                    {
                      result
                        .detected_language
                        .detected_language
                    }
                  </strong>

                  , but the selected source language
                  is{" "}

                  <strong>
                    {
                      result
                        .detected_language
                        .selected_language
                    }
                  </strong>.

                </div>

              )}

            </div>

          )}

        </section>


        {/* ====================================================
            OUTPUT
        ==================================================== */}

        <section className="card">


          <div className="section-heading">

            <div>

              <h3>
                Translation Output
              </h3>

              <p>
                Edit the post-processed translation before review.
              </p>

            </div>


            {result?.strategy && (

              <span className="badge">
                {result.strategy}
              </span>

            )}

          </div>


          {/* FINAL TRANSLATION: show the editable result first */}
          <label className="field final-translation-field">
            <span>Final translation</span>
            <textarea
              rows="9"
              value={translation}
              onChange={(e) => setTranslation(e.target.value)}
              placeholder="Translation appears here..."
            />
          </label>

          {/* GRAMMAR VALIDATION REPORT: details follow the final text */}
          <GrammarValidationReport
            result={result}
            enabled={grammarValidationForResult}
          />


          {/* ==================================================
              APPROVE BUTTON
          ================================================== */}

          <div className="button-row">

            <button
              className="success"
              onClick={
                approveToTM
              }
              disabled={
                !translation.trim()
              }
            >

              Approve & save TM

            </button>

          </div>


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


                {/* SCORE */}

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


                {/* NUMBERS */}

                <div className="validation-card">

                  <span>
                    Numbers
                  </span>

                  <strong
                    className={
                      basicQuality
                        .number_preservation

                        ? "validation-ok"

                        : "validation-warning"
                    }
                  >

                    {basicQuality
                      .number_preservation

                      ? "✓ OK"

                      : "⚠ Warning"}

                  </strong>

                </div>


                {/* TERMINOLOGY */}

                <div className="validation-card">

                  <span>
                    Terminology
                  </span>

                  <strong
                    className={
                      basicQuality
                        .terminology_ok

                        ? "validation-ok"

                        : "validation-warning"
                    }
                  >

                    {basicQuality
                      .terminology_ok

                      ? "✓ OK"

                      : "⚠ Warning"}

                  </strong>

                </div>


                {/* SOURCE LANGUAGE */}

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


              {/* WARNINGS */}

              {basicQuality
                .warnings
                ?.length > 0 ? (

                <div className="validation-warning-box">

                  <div className="warning-title">
                    ⚠ Warnings
                  </div>


                  {basicQuality
                    .warnings
                    .map(
                      (
                        warning,
                        index
                      ) => (

                        <div
                          key={index}
                          className="warning-item"
                        >

                          {warning}

                        </div>

                      )
                    )}

                </div>

              ) : (

                <div className="validation-success-box">

                  ✓ All basic validation checks passed.

                </div>

              )}


              {/* NOTES */}

              {basicQuality
                .notes
                ?.length > 0 && (

                <div className="validation-notes-box">

                  <div className="notes-title">

                    ℹ Notes

                  </div>


                  {basicQuality
                    .notes
                    .map(
                      (
                        note,
                        index
                      ) => (

                        <div
                          key={index}
                          className="note-item"
                        >

                          {note}

                        </div>

                      )
                    )}

                </div>

              )}

            </div>

          )}

        </section>

      </div>


      {/* ======================================================
          RETRIEVED TRANSLATION MEMORY
      ====================================================== */}

      <section className="card">


        <div className="section-heading">

          <div>

            <h3>
              Retrieved Translation Memory
            </h3>

            <p>
              Matches returned by the hybrid retrieval pipeline.
            </p>

          </div>

          <span className="badge">

            {result?.matches?.length || 0}
            {" "}
            matches

          </span>

        </div>


        {!result?.matches?.length ? (

          <div className="empty">

            No reliable TM matches were returned.

          </div>

        ) : (

          <div className="match-list">

            

{result.matches.map((m) => (
  <article className="tm-match-card" key={m.id}>
    {/* Card header */}
    <div className="tm-card-header">
      <div className="tm-id-badge">
        <span className="tm-document-icon">▤</span>
        <span>TM ID</span>
        <strong>#{m.id}</strong>
      </div>

      <div className="tm-relevance-badge">
        <span className="tm-relevance-dot" />
        <span>Relevance</span>
        <strong>
          {Number(m.final_score ?? m.relevance_score ?? 0).toFixed(3)}
        </strong>
      </div>
    </div>

    {/* Metadata */}
    <div className="tm-metadata-grid">
      <div className="tm-meta-item">
        <span className="tm-meta-icon">▱</span>
        <span className="tm-meta-label">Domain</span>
        <strong className="tm-meta-value">
          {m.domain || "Not available"}
        </strong>
      </div>

      <div className="tm-meta-item">
        <span className="tm-meta-icon">☆</span>
        <span className="tm-meta-label">Quality score</span>
        <strong className="tm-meta-value">
          {m.quality_score ?? "Not available"}
        </strong>
      </div>

      <div className="tm-meta-item">
        <span className="tm-meta-icon">◇</span>
        <span className="tm-meta-label">Sub-domain</span>
        <strong className="tm-meta-value">
          {m.sub_domain || m.subDomain || "Not available"}
        </strong>
      </div>

      <div className="tm-meta-item">
        <span className="tm-meta-icon">✓</span>
        <span className="tm-meta-label">Status</span>
        <strong className="tm-meta-value">
          {m.status || "Not available"}
        </strong>
      </div>
    </div>

    {/* Source sentence */}
    <div className="tm-text-panel tm-source-panel">
      <div className="tm-panel-heading">
        <span className="tm-panel-icon">▤</span>
        <span>Source sentence</span>
      </div>
      <p>{m.source_text || "No source sentence available."}</p>
    </div>

    {/* Stored translation */}
    <div className="tm-text-panel tm-translation-panel">
      <div className="tm-panel-heading">
        <span className="tm-panel-icon">文</span>
        <span>Stored translation</span>
      </div>
      <p lang="hi">
        {m.target_text || "No stored translation available."}
      </p>
    </div>

    {/* Retrieval scores */}
    <div className="tm-score-list">
      <div className="tm-score-badge tm-exact-score">
        <span className="tm-score-symbol">◎</span>
        <span>Exact</span>
        <strong>
          {Number(m.exact_score ?? 0).toFixed(3)}
        </strong>
      </div>

      <div className="tm-score-badge tm-fuzzy-score">
        <span className="tm-score-symbol">≈</span>
        <span>Fuzzy</span>
        <strong>
          {Number(m.fuzzy_score ?? 0).toFixed(3)}
        </strong>
      </div>

      <div className="tm-score-badge tm-semantic-score">
        <span className="tm-score-symbol">✣</span>
        <span>Semantic</span>
        <strong>
          {Number(m.semantic_score ?? 0).toFixed(3)}
        </strong>
      </div>
    </div>
  </article>
))}



          </div>

        )}

      </section>


      {/* ======================================================
          RETRIEVED TERMINOLOGY
      ====================================================== */}

      <section className="card terminology-section">


        <div className="section-heading">

          <div>

            <h3>
              Retrieved Terminology
            </h3>

            <p>
              Terminology retrieved from the terminology
              database for this language pair and domain.
            </p>

          </div>


          <span className="badge">

            {result
              ?.terminology_matches
              ?.length || 0}

            {" "}
            matches

          </span>

        </div>


        {!result
          ?.terminology_matches
          ?.length ? (

          <div className="empty">

            No terminology matches were found
            in the source text.

          </div>

        ) : (

          <div className="table-wrapper terminology-table-wrapper">

            <table className="terminology-table">

              <thead>

                <tr>

                  <th>
                    #
                  </th>

                  <th>
                    Source Term
                  </th>

                  <th>
                    Target Term
                  </th>

                  <th>
                    Mode
                  </th>

                  <th>
                    Position
                  </th>

                </tr>

              </thead>


              <tbody>

                {result
                  .terminology_matches
                  .map(
                    (
                      term,
                      index
                    ) => {

                      const sourceTerm =
                        term.source_term ||
                        term.source ||
                        term.source_text ||
                        "";


                      const targetTerm =
                        term.target_term ||
                        term.target ||
                        "";


                      const mode =
                        term.mode ||
                        "strict";


                      return (

                        <tr
                          key={`${sourceTerm}-${targetTerm}-${index}`}
                        >

                          <td>
                            {index + 1}
                          </td>


                          <td>

                            <strong className="source-term">

                              {sourceTerm}

                            </strong>

                          </td>


                          <td>

                            <strong className="target-term">

                              {targetTerm}

                            </strong>

                          </td>


                          <td>

                            <span
                              className={
                                `term-mode term-mode-${mode}`
                              }
                            >

                              {mode}

                            </span>

                          </td>


                          <td>

                            {term.start !==
                              undefined &&
                            term.end !==
                              undefined

                              ? `${term.start} – ${term.end}`

                              : "—"}

                          </td>

                        </tr>

                      );

                    }
                  )}

              </tbody>

            </table>

          </div>

        )}

      </section>


      {/* ======================================================
          ADVANCED QUALITY EVALUATION
      ====================================================== */}

      <section className="card advanced-quality-section">


        {/* ====================================================
            HEADER
        ==================================================== */}

        <div className="section-heading">


          <div>

            <span className="card-eyebrow">
              QUALITY EVALUATION
            </span>

            <h3>
              Advanced Quality Evaluation
            </h3>

            <p>
              Select the metrics you want to use
              for evaluating the current translation.
            </p>

          </div>


          {advanced && (

            <span className="status-badge success">

              Evaluation completed

            </span>

          )}

        </div>


        {/* ====================================================
            REFERENCE TRANSLATION
        ==================================================== */}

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
            value={reference}
            onChange={(e) =>
              setReference(
                e.target.value
              )
            }
            placeholder="Paste a human/reference translation..."
          />

        </label>


        {/* ====================================================
            METRIC SELECTION PANEL
        ==================================================== */}

        <div className="metric-selection-panel">


          <div className="metric-selection-header">


            <div>

              <h4>
                Select Evaluation Metrics
              </h4>

              <p>
                Choose one or more metrics to evaluate
                the translation.
              </p>

            </div>


            {/* SELECT ALL / CLEAR ALL */}

            <div className="metric-selection-actions">


              <button
                type="button"
                className="metric-select-button"
                onClick={
                  selectAllMetrics
                }
              >

                Select All

              </button>


              <button
                type="button"
                className="metric-select-button"
                onClick={
                  clearAllMetrics
                }
              >

                Clear All

              </button>

            </div>

          </div>


          {/* ==================================================
              METRIC CHECKBOXES
          ================================================== */}

          <div className="metric-checkbox-grid">


            {/* COMET */}

            <MetricCheckbox
              checked={
                selectedMetrics.comet
              }
              onChange={(checked) =>
                setSelectedMetrics(
                  (prev) => ({
                    ...prev,
                    comet:
                      checked,
                  })
                )
              }
              title="COMET"
              description="Reference-based neural evaluation"
            />


            {/* COMETKIWI */}

            <MetricCheckbox
              checked={
                selectedMetrics.cometkiwi
              }
              onChange={(checked) =>
                setSelectedMetrics(
                  (prev) => ({
                    ...prev,
                    cometkiwi:
                      checked,
                  })
                )
              }
              title="COMETKiwi"
              description="Reference-free quality estimation"
            />


            {/* BERTSCORE */}

            <MetricCheckbox
              checked={
                selectedMetrics.bertscore
              }
              onChange={(checked) =>
                setSelectedMetrics(
                  (prev) => ({
                    ...prev,
                    bertscore:
                      checked,
                  })
                )
              }
              title="BERTScore"
              description="Semantic similarity evaluation"
            />


            {/* BLEU */}

            <MetricCheckbox
              checked={
                selectedMetrics.bleu
              }
              onChange={(checked) =>
                setSelectedMetrics(
                  (prev) => ({
                    ...prev,
                    bleu:
                      checked,
                  })
                )
              }
              title="BLEU"
              description="N-gram based translation metric"
            />


            {/* CHRF++ */}

            <MetricCheckbox
              checked={
                selectedMetrics.chrf
              }
              onChange={(checked) =>
                setSelectedMetrics(
                  (prev) => ({
                    ...prev,
                    chrf:
                      checked,
                  })
                )
              }
              title="chrF++"
              description="Character n-gram evaluation"
            />


            {/* TER */}

            <MetricCheckbox
              checked={
                selectedMetrics.ter
              }
              onChange={(checked) =>
                setSelectedMetrics(
                  (prev) => ({
                    ...prev,
                    ter:
                      checked,
                  })
                )
              }
              title="TER"
              description="Translation edit rate"
            />


            {/* LLM-MQM */}

            <MetricCheckbox
              checked={
                selectedMetrics.llm_mqm
              }
              onChange={(checked) =>
                setSelectedMetrics(
                  (prev) => ({
                    ...prev,
                    llm_mqm:
                      checked,
                  })
                )
              }
              title="LLM-based Evaluation"
              description="LLM-based evaluation"
            />

          </div>

        </div>


        {/* ====================================================
            RUN ADVANCED EVALUATION
        ==================================================== */}

        <div className="advanced-evaluation-actions">


          <button
            type="button"
            className="primary advanced-evaluate-button"
            onClick={
              handleAdvanced
            }
            disabled={
              qualityBusy ||
              !translation.trim() ||
              !Object.values(
                selectedMetrics
              ).some(Boolean)
            }
          >

            {qualityBusy

              ? "Evaluating..."

              : "Run Advanced Quality Evaluation"}

          </button>


          {!Object.values(
            selectedMetrics
          ).some(Boolean) && (

            <span className="metric-selection-warning">

              Select at least one metric.

            </span>

          )}

        </div>


        {/* ====================================================
            ADVANCED RESULTS
        ==================================================== */}

        {advanced ? (

          <AdvancedQuality
            result={advanced}
          />

        ) : (

          <div className="empty">

            Select the metrics you want and click

            <strong>
              {" "}
              Run Advanced Quality Evaluation
            </strong>

            .

          </div>

        )}

      </section>

    </div>

  );

}


/* ============================================================
   SELECT COMPONENT
============================================================ */

function Select({
  label,
  value,
  onChange,
  options,
  placeholder,
}) {
  return (
    <label className="field">
      <span>{label}</span>

      <select
        value={value}
        className={value === "" ? "is-placeholder" : ""}
        onChange={(e) => onChange(e.target.value)}
      >
        {placeholder && (
          <option value="">{placeholder}</option>
        )}

        {options
          .filter((option) => option !== "")
          .map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
      </select>
    </label>
  );
}

/* ============================================================
   METRIC CHECKBOX COMPONENT
============================================================ */

function MetricCheckbox({
  checked,
  onChange,
  title,
  description,
}) {

  return (

    <label className="metric-checkbox-card">


      <input
        type="checkbox"
        checked={checked}
        onChange={(e) =>
          onChange(
            e.target.checked
          )
        }
      />


      <div>

        <strong>
          {title}
        </strong>

        <span>
          {description}
        </span>

      </div>

    </label>

  );

}


/* ============================================================
   ADVANCED QUALITY RESULTS
============================================================ */

export function AdvancedQuality({
  result,
}) {

  const entries =
    Object.entries(
      result?.metrics || {}
    );


  return (

    <div className="advanced-box">


      {/* ======================================================
          SUMMARY
      ====================================================== */}

      <div className="quality-summary">


        <div>

          <span>
            Available metrics
          </span>

          <strong>

            {result
              .available_metric_count ??

              entries.filter(
                ([, metric]) =>
                  metric.available
              ).length}

          </strong>

        </div>


        <div>

          <span>
            Reference
          </span>

          <strong>

            {result.reference_provided

              ? "Provided"

              : "Not provided"}

          </strong>

        </div>

      </div>


      {/* ======================================================
          METRIC RESULTS
      ====================================================== */}

      <div className="metric-result-grid">


        {entries.map(
          ([name, metric]) => (

            <div
              className="metric-result"
              key={name}
            >


              <div className="metric-result-title">


                <strong>
                  {prettyMetric(name)}
                </strong>


                <span
                  className={
                    `badge ${
                      metric.available
                        ? "approved"
                        : "rejected"
                    }`
                  }
                >

                  {metric.available

                    ? "Available"

                    : "Unavailable"}

                </span>

              </div>


              {/* SCORE */}

              <div className="metric-number">

                {metric.available &&
                metric.score != null

                  ? formatMetricScore(
                      name,
                      metric.score
                    )

                  : "—"}

              </div>


              {/* UNAVAILABLE REASON */}

              {!metric.available && (

                <div className="muted">

                  {metric.reason ||
                    "Metric was not available."}

                </div>

              )}


              {/* SUMMARY */}

              {metric.available &&
                metric.details
                  ?.summary && (

                <div className="muted">

                  {
                    metric.details
                      .summary
                  }

                </div>

              )}


              {/* ERRORS */}

              {metric.available &&
                metric.details
                  ?.errors
                  ?.length > 0 && (

                <ul className="error-list">


                  {metric.details
                    .errors
                    .slice(0, 4)
                    .map(
                      (
                        error,
                        index
                      ) => (

                        <li
                          key={index}
                        >

                          {error.category}

                          {" · "}

                          {error.severity}

                          :

                          {" "}

                          {error.description}

                        </li>

                      )
                    )}

                </ul>

              )}

            </div>

          )
        )}

      </div>

    </div>

  );

}


/* ============================================================
   METRIC DISPLAY NAMES
============================================================ */

function prettyMetric(name) {

  const names = {

    comet:
      "COMET",

    cometkiwi:
      "COMETKiwi",

    bertscore:
      "BERTScore",

    bleu:
      "BLEU",

    chrf:
      "chrF++",

    ter:
      "TER",

    llm_mqm:
      "LLM-based Evaluation",

  };


  return (
    names[name] ||
    name
  );

}


/* ============================================================
   METRIC SCORE FORMAT
============================================================ */

function formatMetricScore(
  name,
  score
) {

  if (

    name === "bertscore" ||

    name === "comet" ||

    name === "cometkiwi" ||

    name === "llm_mqm"

  ) {

    return Number(
      score
    ).toFixed(3);

  }


  return Number(
    score
  ).toFixed(2);

}