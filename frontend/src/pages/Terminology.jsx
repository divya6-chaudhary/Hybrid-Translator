import { useEffect, useState } from "react";
import {
  getTerminology,
  addTerminology,
  updateTerminology,
  deleteTerminology,
} from "../api";
import { Loading, ErrorMessage, SuccessMessage, EmptyState } from "../components/UI";
import "../styles/Terminology.css";

const EMPTY_FORM = {
  source_term: "",
  target_term: "",
  source_language: "English",
  target_language: "Hindi",
  domain: "general",
  mode: "strict",
  status: "approved",
  definition: "",
  alternative_translation: "",
  forbidden_translation: "",
  grammatical_info: "",
  example_sentence: "",
};

const DOMAINS = [
  "general",
  "Agriculture",
  "Government & Policy",
  "Medical",
  "Tourism",
  "Technical",
];
const MODES = ["strict", "preferred", "advisory"];
const STATUSES = ["draft", "pending", "approved", "rejected", "deprecated"];

function Field({ label, hint, children, className = "" }) {
  return (
    <div className={`tm-field ${className}`}>
      <label>{label}</label>
      {children}
      {hint && <small>{hint}</small>}
    </div>
  );
}

function Terminology() {
  const [terms, setTerms] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [search, setSearch] = useState("");
  const [sourceLanguage, setSourceLanguage] = useState("English");
  const [targetLanguage, setTargetLanguage] = useState("Hindi");
  const [domainFilter, setDomainFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [editingId, setEditingId] = useState(null);
  const [formOpen, setFormOpen] = useState(true);
  const [form, setForm] = useState(EMPTY_FORM);

  const sameLanguage =
    form.source_language.trim().toLowerCase() ===
    form.target_language.trim().toLowerCase();

  // Keep the current value selectable even if it is not in DOMAINS
  // (for example a domain that came from imported data).
  const domainOptions = DOMAINS.some(
    (d) => d.toLowerCase() === (form.domain || "").toLowerCase()
  )
    ? DOMAINS
    : [...DOMAINS, form.domain];

  const setField = (name, value) =>
    setForm((current) => ({ ...current, [name]: value }));

  async function loadTerms() {
    try {
      setLoading(true);
      const data = await getTerminology({
        source_language: sourceLanguage,
        target_language: targetLanguage,
        domain: domainFilter,
        status: statusFilter,
        q: search.trim(),
      });
      setTerms(Array.isArray(data) ? data : data.items || data.terms || []);
      setError("");
    } catch (err) {
      setError(err.message || "Could not load terminology.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTerms();
    // Filters intentionally trigger a fresh server query.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceLanguage, targetLanguage, domainFilter, statusFilter]);

  useEffect(() => {
    const timer = setTimeout(() => loadTerms(), 250);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  // The language-pair filter must never show the same language on both sides.
  useEffect(() => {
    if (sourceLanguage === targetLanguage) {
      setTargetLanguage(sourceLanguage === "English" ? "Hindi" : "English");
    }
  }, [sourceLanguage, targetLanguage]);

  function resetForm() {
    setForm({
      ...EMPTY_FORM,
      source_language: sourceLanguage,
      target_language: targetLanguage,
      domain: domainFilter === "all" ? "general" : domainFilter,
    });
    setEditingId(null);
  }

  async function saveTerm(event) {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (!form.source_term.trim() || !form.target_term.trim()) {
      setError("Source term and approved target term are required.");
      return;
    }

    if (sameLanguage) {
      setError("Source language and target language cannot be the same.");
      return;
    }

    try {
      setSaving(true);
      const payload = {
        ...form,
        source_term: form.source_term.trim(),
        target_term: form.target_term.trim(),
        source_language: form.source_language.trim(),
        target_language: form.target_language.trim(),
        domain: form.domain.trim() || "general",
      };

      let message;

      if (editingId) {
        await updateTerminology(editingId, payload);

        const hiddenByFilter =
          payload.source_language !== sourceLanguage ||
          payload.target_language !== targetLanguage ||
          (domainFilter !== "all" &&
            payload.domain.toLowerCase() !== domainFilter.toLowerCase()) ||
          (statusFilter !== "all" && payload.status !== statusFilter);

        message = hiddenByFilter
          ? `Updated. It is saved under ${payload.source_language} → ${payload.target_language}, ${payload.domain}, but your current filters hide it.`
          : "Terminology entry updated successfully.";
      } else {
        await addTerminology(payload);
        message = "Terminology entry added successfully.";
      }

      resetForm();
      await loadTerms();
      setSuccess(message);
    } catch (err) {
      setError(err.message || "Could not save terminology.");
    } finally {
      setSaving(false);
    }
  }

  function editTerm(term) {
    setEditingId(term.id);
    setForm({
      ...EMPTY_FORM,
      ...term,
      domain:
        DOMAINS.find(
          (d) => d.toLowerCase() === (term.domain || "").toLowerCase()
        ) ||
        term.domain ||
        "general",
      definition: term.definition || "",
      alternative_translation: term.alternative_translation || "",
      forbidden_translation: term.forbidden_translation || "",
      grammatical_info: term.grammatical_info || "",
      example_sentence: term.example_sentence || "",
      mode: MODES.includes(term.mode) ? term.mode : "strict",
      status: STATUSES.includes(term.status) ? term.status : "approved",
    });
    setFormOpen(true);
    setError("");
    setSuccess("");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function changeStatus(term, status) {
    try {
      setError("");
      setSuccess("");
      await updateTerminology(term.id, { ...EMPTY_FORM, ...term, status });
      setSuccess(`“${term.source_term}” status changed to ${status}.`);
      await loadTerms();
    } catch (err) {
      setError(err.message || "Could not update status.");
    }
  }

  async function deleteTerm(id) {
    if (!window.confirm("Delete this terminology entry permanently?")) return;
    try {
      await deleteTerminology(id);
      setSuccess("Terminology entry deleted.");
      await loadTerms();
    } catch (err) {
      setError(err.message || "Could not delete terminology.");
    }
  }

  const filtered = terms.filter((term) => {
    const text = [
      term.source_term, term.target_term, term.definition,
      term.alternative_translation, term.forbidden_translation,
      term.grammatical_info, term.example_sentence, term.domain,
    ].join(" ").toLowerCase();
    return text.includes(search.toLowerCase());
  });

  const approvedCount = terms.filter((term) => (term.status || "approved") === "approved").length;
  const pendingCount = terms.filter((term) => ["pending", "draft"].includes(term.status)).length;
  const strictCount = terms.filter((term) => (term.mode || "strict") === "strict").length;

  return (
    <main className="tm-page">
      <header className="tm-page-header">
        <div className="tm-title-wrap">
          <div className="tm-eyebrow"><span className="tm-eyebrow-dot" /> LANGUAGE ASSET WORKSPACE</div>
          <h1>Terminology Management</h1>
          <p>Build a consistent language with approved terms, domain rules, and clear review workflows.</p>
        </div>
        <button
          className="tm-primary-btn tm-header-btn"
          type="button"
          onClick={() => {
            resetForm();
            setFormOpen(true);
            window.scrollTo({ top: 0, behavior: "smooth" });
          }}
        >
          <span className="tm-btn-plus">＋</span> Add new term
        </button>
      </header>

      <div className="tm-stat-grid">
        <div className="tm-stat-card">
          <div className="tm-stat-icon tm-icon-purple">文</div>
          <div><span className="tm-stat-label">Total terms loaded</span><strong>{terms.length}</strong><small>In current view</small></div>
        </div>
        <div className="tm-stat-card">
          <div className="tm-stat-icon tm-icon-green">✓</div>
          <div><span className="tm-stat-label">Approved</span><strong>{approvedCount}</strong><small>Available for retrieval</small></div>
        </div>
        <div className="tm-stat-card">
          <div className="tm-stat-icon tm-icon-amber">◷</div>
          <div><span className="tm-stat-label">Needs review</span><strong>{pendingCount}</strong><small>Draft or pending</small></div>
        </div>
        <div className="tm-stat-card">
          <div className="tm-stat-icon tm-icon-blue">✦</div>
          <div><span className="tm-stat-label">Strict mode</span><strong>{strictCount}</strong><small>Exact term preference</small></div>
        </div>
      </div>

      {error && <div className="tm-alert tm-alert-error"><span>!</span><div>{error}</div><button type="button" onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}
      {success && <div className="tm-alert tm-alert-success"><span>✓</span><div>{success}</div><button type="button" onClick={() => setSuccess("")} aria-label="Dismiss success">×</button></div>}
      {/* Keep shared UI alerts available for projects with custom alert styling. */}
      {!error && !success && <div className="tm-hidden-alerts"><ErrorMessage message="" /><SuccessMessage message="" /></div>}

      {formOpen && (
        <section className="tm-panel tm-form-panel">
          <div className="tm-panel-heading">
            <div className="tm-heading-icon">✎</div>
            <div>
              <h2>{editingId ? "Edit terminology" : "Create a terminology entry"}</h2>
              <p>Define the approved translation and the rules that help your LLM use it correctly.</p>
            </div>
            <button className="tm-icon-button" type="button" onClick={() => { setFormOpen(false); if (editingId) resetForm(); }} aria-label="Collapse form">⌃</button>
          </div>

          <form onSubmit={saveTerm}>
            <div className="tm-form-section-label">CORE INFORMATION</div>
            <div className="tm-form-grid">
              <Field label="Source term *" hint="Term as it appears in the source text">
                <input value={form.source_term} onChange={(e) => setField("source_term", e.target.value)} placeholder="e.g. translation memory" required />
              </Field>
              <Field label="Approved target term *" hint="Preferred target-language equivalent">
                <input value={form.target_term} onChange={(e) => setField("target_term", e.target.value)} placeholder="e.g. अनुवाद स्मृति" required />
              </Field>
              <Field label="Source language">
                <select value={form.source_language} onChange={(e) => setField("source_language", e.target.value)}>
                  <option>English</option><option>Hindi</option>
                </select>
              </Field>
              <Field
                label="Target language"
                className={sameLanguage ? "tm-field-invalid" : ""}
                hint={sameLanguage ? "⚠ Source and target language cannot be the same." : undefined}
              >
                <select value={form.target_language} onChange={(e) => setField("target_language", e.target.value)}>
                  <option>Hindi</option><option>English</option>
                </select>
              </Field>
              <Field label="Domain">
                <select value={form.domain} onChange={(e) => setField("domain", e.target.value)}>
                  {domainOptions.map((domain) => <option key={domain} value={domain}>{domain}</option>)}
                </select>
              </Field>
              <Field label="Approval status">
                <select value={form.status} onChange={(e) => setField("status", e.target.value)}>
                  {STATUSES.map((status) => <option key={status} value={status}>{status[0].toUpperCase() + status.slice(1)}</option>)}
                </select>
              </Field>
            </div>

            <div className="tm-form-divider" />
            <div className="tm-form-section-label">TRANSLATION RULES</div>
            <div className="tm-form-grid tm-form-grid-rules">
              <Field label="Terminology mode" hint="Controls how strongly the term guides translation">
                <select value={form.mode} onChange={(e) => setField("mode", e.target.value)}>
                  {MODES.map((mode) => <option key={mode} value={mode}>{mode[0].toUpperCase() + mode.slice(1)}</option>)}
                </select>
              </Field>
              <Field label="Alternative translation" hint="Optional accepted alternative">
                <input value={form.alternative_translation} onChange={(e) => setField("alternative_translation", e.target.value)} placeholder="Add an alternative" />
              </Field>
              <Field label="Forbidden translation" hint="Translation(s) that should not be used">
                <input value={form.forbidden_translation} onChange={(e) => setField("forbidden_translation", e.target.value)} placeholder="Separate multiple values with commas" />
              </Field>
              <Field label="Grammatical information" hint="Part of speech, gender, inflection, or usage">
                <input value={form.grammatical_info} onChange={(e) => setField("grammatical_info", e.target.value)} placeholder="e.g. noun; inflect where required" />
              </Field>
              <Field label="Definition" className="tm-field-wide">
                <textarea rows="3" value={form.definition} onChange={(e) => setField("definition", e.target.value)} placeholder="Explain the meaning in this domain..." />
              </Field>
              <Field label="Example sentence" className="tm-field-wide">
                <textarea rows="3" value={form.example_sentence} onChange={(e) => setField("example_sentence", e.target.value)} placeholder="Add a source-language example sentence..." />
              </Field>
            </div>

            <div className="tm-form-footer">
              <p><span className="tm-required-star">*</span> Required fields. Only approved terms should be used as approved constraints.</p>
              <div className="tm-form-actions">
                {editingId && <button type="button" className="tm-secondary-btn" onClick={resetForm}>Cancel</button>}
                <button type="button" className="tm-secondary-btn" onClick={() => { resetForm(); setSuccess(""); setError(""); }}>Clear form</button>
                <button className="tm-primary-btn" type="submit" disabled={saving || sameLanguage}>
                  {saving ? <><span className="tm-spinner" /> Saving…</> : editingId ? "Save changes" : <><span>＋</span> Add terminology</>}
                </button>
              </div>
            </div>
          </form>
        </section>
      )}

      <section className="tm-panel tm-database-panel">
        <div className="tm-database-heading">
          <div>
            <div className="tm-form-section-label">YOUR LANGUAGE ASSETS</div>
            <h2>Terminology database</h2>
            <p>Search, review, and manage the terms available to your translation workflow.</p>
          </div>
          <span className="tm-count-pill">{filtered.length} {filtered.length === 1 ? "term" : "terms"}</span>
        </div>

        <div className="tm-toolbar">
          <div className="tm-search">
            <span aria-hidden="true">⌕</span>
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search terms, definitions, or examples…" aria-label="Search terminology" />
            {search && <button type="button" onClick={() => setSearch("")} aria-label="Clear search">×</button>}
          </div>
          <label className="tm-filter">
            <span>Domain</span>
            <select value={domainFilter} onChange={(e) => setDomainFilter(e.target.value)}>
              <option value="all">All domains</option>
              {DOMAINS.map((domain) => <option key={domain} value={domain}>{domain}</option>)}
            </select>
          </label>
          <label className="tm-filter">
            <span>Status</span>
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="all">All statuses</option>
              {STATUSES.map((status) => <option key={status} value={status}>{status[0].toUpperCase() + status.slice(1)}</option>)}
            </select>
          </label>
          <label className="tm-filter">
            <span>Language pair</span>
            <div className="tm-language-pair">
              <select value={sourceLanguage} onChange={(e) => setSourceLanguage(e.target.value)} aria-label="Source language">
                <option>English</option><option>Hindi</option>
              </select>
              <span>→</span>
              <select value={targetLanguage} onChange={(e) => setTargetLanguage(e.target.value)} aria-label="Target language">
                <option>Hindi</option><option>English</option>
              </select>
            </div>
          </label>
        </div>

        {loading ? <Loading text="Loading terminology…" /> : filtered.length === 0 ? (
          <div className="tm-empty-state">
            <div className="tm-empty-icon">文</div>
            <EmptyState title="No terms found" message="Try changing your filters, or create a new terminology entry." />
            <button className="tm-secondary-btn" type="button" onClick={() => { setSearch(""); setDomainFilter("all"); setStatusFilter("all"); }}>Clear filters</button>
          </div>
        ) : (
          <div className="tm-table-wrap">
            <table className="tm-table">
              <thead>
                <tr>
                  <th>TERM PAIR</th>
                  <th>DOMAIN</th>
                  <th>MODE</th>
                  <th>STATUS</th>
                  <th>ADDITIONAL DETAILS</th>
                  <th className="tm-actions-col">ACTIONS</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((term) => (
                  <tr key={term.id}>
                    <td>
                      <div className="tm-term-source">{term.source_term}</div>
                      <div className="tm-term-target">{term.target_term}</div>
                      <div className="tm-term-language">{term.source_language || sourceLanguage} → {term.target_language || targetLanguage}</div>
                    </td>
                    <td><span className="tm-domain-chip">{term.domain || "general"}</span></td>
                    <td><span className={`tm-mode-chip tm-mode-${term.mode || "strict"}`}>{term.mode || "strict"}</span></td>
                    <td><span className={`tm-status-chip tm-status-${term.status || "approved"}`}><span />{term.status || "approved"}</span></td>
                    <td>
                      <div className="tm-details">
                        {term.definition && <div><strong>Definition</strong><span>{term.definition}</span></div>}
                        {term.alternative_translation && <div><strong>Alternative</strong><span>{term.alternative_translation}</span></div>}
                        {term.forbidden_translation && <div><strong>Forbidden</strong><span>{term.forbidden_translation}</span></div>}
                        {term.grammatical_info && <div><strong>Grammar</strong><span>{term.grammatical_info}</span></div>}
                        {term.example_sentence && <div><strong>Example</strong><span>{term.example_sentence}</span></div>}
                        {!term.definition && !term.alternative_translation && !term.forbidden_translation && !term.grammatical_info && !term.example_sentence && <span className="tm-muted">No extra details</span>}
                      </div>
                    </td>
                    <td>
                      <div className="tm-row-actions">
                        <button type="button" className="tm-table-btn" onClick={() => editTerm(term)}>Edit</button>
                        {term.status !== "approved" && <button type="button" className="tm-table-btn tm-approve-btn" onClick={() => changeStatus(term, "approved")}>Approve</button>}
                        {term.status === "approved" && <button type="button" className="tm-table-btn" onClick={() => changeStatus(term, "pending")}>Mark pending</button>}
                        <button type="button" className="tm-table-btn tm-delete-btn" onClick={() => deleteTerm(term.id)}>Delete</button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="tm-database-footer">
          <span>Showing <strong>{filtered.length}</strong> of <strong>{terms.length}</strong> loaded terms</span>
          <span><span className="tm-live-dot" /> Changes sync with your terminology database</span>
        </div>
      </section>
      <div className="tm-page-footnote">Terminology rules help maintain consistent translations across domains and projects.</div>
    </main>
  );
}

export default Terminology;