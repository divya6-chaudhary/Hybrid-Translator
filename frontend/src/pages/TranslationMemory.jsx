import { useEffect, useMemo, useState } from "react";
import { addTM, deleteTM, getTM } from "../api";
import "../styles/TranslationMemory.css";

const LANGUAGES = ["English", "Hindi"];
const DOMAINS = [
  { value: "general", label: "general" },
  { value: "Agriculture", label: "Agriculture" },
  { value: "Government & Policy", label: "Government & Policy" },
  { value: "Medical", label: "Medical" },
  { value: "Tourism", label: "Tourism" },
];

const EMPTY_FORM = {
  source_text: "",
  target_text: "",
  source_language: "English",
  target_language: "Hindi",
  domain: "",
  quality_score: 1,
  status: "approved",
};

function getErrorMessage(err, fallback) {
  return (
    err?.response?.data?.detail ||
    err?.message ||
    fallback
  );
}

export default function TranslationMemory() {
  const [entries, setEntries] = useState([]);
  const [form, setForm] = useState(EMPTY_FORM);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [search, setSearch] = useState("");
  const [domainFilter, setDomainFilter] = useState("general");
  const [languageFilter, setLanguageFilter] = useState("English");
  const [statusFilter, setStatusFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [pageSize] = useState(100);
  const [total, setTotal] = useState(0);
  const [refreshKey, setRefreshKey] = useState(0);

  
  
  const loadTM = async (requestedPage = page) => {
    try {
      setLoading(true);
      setError("");

      const params = {
        page: requestedPage,
        page_size: pageSize,
      };

      if (search.trim()) params.q = search.trim();
      if (domainFilter !== "all" && domainFilter !== "general") {
        params.domain = domainFilter;
      }
      if (statusFilter !== "all") params.status = statusFilter;
      if (languageFilter !== "all") params.language = languageFilter;

      const data = await getTM(params);
      const items = Array.isArray(data)
        ? data
        : data?.items ||
          data?.entries ||
          data?.translation_units ||
          [];

      setEntries(items);
      setTotal(
        Array.isArray(data)
          ? items.length
          : Number(data?.total ?? items.length)
      );
    } catch (err) {
      console.error("TM loading error:", err);
      setError(getErrorMessage(err, "Failed to load Translation Memory."));
    } finally {
      setLoading(false);
    }
  };

  // Fetch only the selected page. Debounce text search.
  useEffect(() => {
    const timer = setTimeout(() => {
      loadTM(page);
    }, search.trim() ? 300 : 0);

    return () => clearTimeout(timer);
  }, [page, search, domainFilter, statusFilter, languageFilter, refreshKey]);

  // Reset to page 1 whenever a filter changes.
  useEffect(() => {
    setPage(1);
  }, [search, domainFilter, statusFilter, languageFilter]);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  const handleChange = (event) => {
    const { name, value } = event.target;
    setForm((current) => ({
      ...current,
      [name]: name === "quality_score" ? Number(value) : value,
    }));
  };

  const handleAdd = async (event) => {
    event.preventDefault();
    setError("");
    setSuccess("");

    if (!form.source_text.trim() || !form.target_text.trim()) {
      setError("Source text and target text are required.");
      return;
    }
    if (!form.domain.trim()) {
      setError("Please select a domain before saving.");
      return;
    }

    try {
      setSaving(true);
      await addTM({
        ...form,
        source_text: form.source_text.trim(),
        target_text: form.target_text.trim(),
        domain: form.domain.trim(),
      });
      setForm(EMPTY_FORM);
      setSuccess("Translation Memory entry added successfully.");
      await loadTM();
    } catch (err) {
      console.error(err);
      setError(getErrorMessage(err, "Failed to add Translation Memory entry."));
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id) => {
    if (!window.confirm("Delete this Translation Memory entry?")) return;
    setError("");
    setSuccess("");
    try {
      setDeletingId(id);
      await deleteTM(id);
      setSuccess("Translation Memory entry deleted.");
      await loadTM();
    } catch (err) {
      console.error(err);
      setError(getErrorMessage(err, "Failed to delete entry."));
    } finally {
      setDeletingId(null);
    }
  };

  const filteredEntries = useMemo(() => entries, [entries]);

  const approvedCount = entries.filter(
    (entry) => String(entry.status || "approved").toLowerCase() === "approved"
  ).length;
  const reviewCount = entries.filter((entry) =>
    ["pending", "needs review", "draft"].includes(
      String(entry.status || "").toLowerCase()
    )
  ).length;
  const strictCount = total;

  return (
    <main className="tm-page">
      <header className="tm-page-header">
        <div>
          <span className="tm-eyebrow">LANGUAGE ASSETS</span>
          <h1>Translation Memory</h1>
          <p>Manage reusable, approved translations for consistent, context-aware results.</p>
        </div>
        <button type="button" className="tm-button tm-button-ghost" onClick={() => setRefreshKey((value) => value + 1)} disabled={loading}>
          <span aria-hidden="true">↻</span> Refresh
        </button>
      </header>

      <section className="tm-stats" aria-label="Translation Memory summary">
        <article className="tm-stat-card">
          <span className="tm-stat-icon tm-icon-violet" aria-hidden="true">文</span>
          <div><span className="tm-stat-label">Total entries</span><strong>{total.toLocaleString()}</strong><small>In your memory</small></div>
        </article>
        <article className="tm-stat-card">
          <span className="tm-stat-icon tm-icon-green" aria-hidden="true">✓</span>
          <div><span className="tm-stat-label">Approved</span><strong>{approvedCount}</strong><small>On this page</small></div>
        </article>
        <article className="tm-stat-card">
          <span className="tm-stat-icon tm-icon-amber" aria-hidden="true">◷</span>
          <div><span className="tm-stat-label">Needs review</span><strong>{reviewCount}</strong><small>On this page</small></div>
        </article>
        <article className="tm-stat-card">
          <span className="tm-stat-icon tm-icon-blue" aria-hidden="true">✦</span>
          <div><span className="tm-stat-label">Translation units</span><strong>{strictCount.toLocaleString()}</strong><small>Stored in your database</small></div>
        </article>
      </section>

      {error && <div className="tm-alert tm-alert-error" role="alert"><span>!</span>{error}<button type="button" onClick={() => setError("")} aria-label="Dismiss error">×</button></div>}
      {success && <div className="tm-alert tm-alert-success" role="status"><span>✓</span>{success}<button type="button" onClick={() => setSuccess("")} aria-label="Dismiss message">×</button></div>}

      <section className="tm-panel">
        <div className="tm-panel-heading">
          <div className="tm-heading-icon" aria-hidden="true">✎</div>
          <div><h2>Create a translation memory entry</h2><p>Save a source sentence and its approved translation for future reuse.</p></div>
          <span className="tm-key-hint">TM</span>
        </div>

        <form onSubmit={handleAdd} className="tm-form">
          <div className="tm-section-label">CORE INFORMATION</div>
          <div className="tm-form-grid tm-form-grid-three">
            <div className="tm-field">
              <label htmlFor="tm-source">Source text <span>*</span></label>
              <textarea id="tm-source" name="source_text" value={form.source_text} onChange={handleChange} placeholder="e.g. Enter the source sentence..." rows={3} required />
              <small>Text as it appears in the source</small>
            </div>
            <div className="tm-field">
              <label htmlFor="tm-target">Approved target text <span>*</span></label>
              <textarea id="tm-target" name="target_text" value={form.target_text} onChange={handleChange} placeholder="e.g. Enter the approved translation..." rows={3} required />
              <small>Preferred translation equivalent</small>
            </div>
            <div className="tm-field">
              <label htmlFor="tm-source-language">Source language <span>*</span></label>
              <select id="tm-source-language" name="source_language" value={form.source_language} onChange={handleChange} required>
                {LANGUAGES.map((language) => <option key={language} value={language}>{language}</option>)}
              </select>
              <label className="tm-sub-label" htmlFor="tm-target-language">Target language <span>*</span></label>
              <select id="tm-target-language" name="target_language" value={form.target_language} onChange={handleChange} required>
                {LANGUAGES.map((language) => <option key={language} value={language}>{language}</option>)}
              </select>
            </div>
          </div>

          <div className="tm-form-grid tm-form-grid-three tm-form-grid-bottom">
            <div className="tm-field">
              <label htmlFor="tm-domain">Domain <span>*</span></label>
              <select id="tm-domain" name="domain" value={form.domain} onChange={handleChange} required>
                <option value="">Select a domain</option>
                {DOMAINS.map((domain) => <option key={domain.value} value={domain.value}>{domain.label}</option>)}
              </select>
              <small>Required for every TM entry</small>
            </div>
            <div className="tm-field">
              <label htmlFor="tm-quality">Quality score</label>
              <input id="tm-quality" type="number" name="quality_score" min="0" max="1" step="0.01" value={form.quality_score} onChange={handleChange} />
              <small>Value between 0.00 and 1.00</small>
            </div>
            <div className="tm-field">
              <label htmlFor="tm-status">Approval status</label>
              <select id="tm-status" name="status" value={form.status} onChange={handleChange}>
                <option value="approved">Approved</option>
                <option value="pending">Pending</option>
                <option value="draft">Draft</option>
              </select>
              <small>Approved entries can be used for retrieval</small>
            </div>
          </div>

          <div className="tm-form-footer">
            <p><span>*</span> Required fields. Confirm that the target text is accurate before approving.</p>
            <div className="tm-form-actions">
              <button type="button" className="tm-button tm-button-ghost" onClick={() => { setForm(EMPTY_FORM); setError(""); setSuccess(""); }}>Clear form</button>
              <button type="submit" className="tm-button tm-button-primary" disabled={saving}>
                {saving ? "Saving..." : <><span aria-hidden="true">＋</span> Add to memory</>}
              </button>
            </div>
          </div>
        </form>
      </section>

      <section className="tm-panel tm-database-panel">
        <div className="tm-panel-heading tm-database-heading">
          <div>
            <span className="tm-eyebrow">YOUR LANGUAGE ASSETS</span>
            <h2>Translation memory database</h2>
            <p>Search, review, and manage the translation units available to your translation workflow.</p>
          </div>
          <span className="tm-count-pill">{total.toLocaleString()} {total === 1 ? "entry" : "entries"}</span>
        </div>

        <div className="tm-filters">
          <label className="tm-search-box">
            <span aria-hidden="true">⌕</span>
            <input type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search source, target, domain, or ID..." aria-label="Search translation memory" />
          </label>
         <select
            value={domainFilter}
            onChange={(event) => setDomainFilter(event.target.value)}
            aria-label="Filter by domain"
          >
            {DOMAINS.map((domain) => (
              <option key={domain.value} value={domain.value}>
                {domain.label}
              </option>
            ))}
          </select>
          <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Filter by status">
            <option value="all">All statuses</option>
            <option value="approved">Approved</option>
            <option value="pending">Pending</option>
            <option value="draft">Draft</option>
            <option value="rejected">Rejected</option>
          </select>
          <select
            value={languageFilter}
            onChange={(event) => setLanguageFilter(event.target.value)}
            aria-label="Filter by language"
          >
            {LANGUAGES.map((language) => (
              <option key={language} value={language}>
                {language}
              </option>
            ))}
          </select>
        </div>

        {loading ? (
          <div className="tm-state"><span className="tm-spinner" />Loading Translation Memory...</div>
        ) : filteredEntries.length === 0 ? (
          <div className="tm-state">
            <div className="tm-empty-icon" aria-hidden="true">⌕</div>
            <strong>{total > 0 ? "No matching entries on this page" : "No Translation Memory entries found"}</strong>
            <p>{total > 0 ? "Try changing your search or filters." : "Try changing your search or filters, or add a new entry above."}</p>
          </div>
        ) : (
          <div className="tm-table-wrap">
            <table className="tm-table">
              <thead><tr>
                <th>TRANSLATION PAIR</th>
                <th>DOMAIN</th>
                <th>LANGUAGE PAIR</th>
                <th>QUALITY</th>
                <th>STATUS</th>
                <th>ACTIONS</th>
              </tr></thead>
              <tbody>
                {filteredEntries.map((entry) => (
                  <tr key={entry.id}>
                    <td className="tm-pair-cell">
                      <strong>{entry.source_text}</strong>
                      <span>{entry.target_text}</span>
                      <small>ID: {entry.id}</small>
                    </td>
                    <td><span className="tm-domain-pill">{entry.domain || "general"}</span></td>
                    <td><span className="tm-language-pair">{entry.source_language} <span>→</span> {entry.target_language}</span></td>
                    <td><span className="tm-quality">{entry.quality_score == null ? "—" : Number(entry.quality_score).toFixed(2)}</span></td>
                    <td><span className={`tm-status tm-status-${String(entry.status || "approved").toLowerCase().replace(/\s+/g, "-")}`}><i />{entry.status || "approved"}</span></td>
                    <td><button type="button" className="tm-button tm-button-danger-outline" onClick={() => handleDelete(entry.id)} disabled={deletingId === entry.id}>{deletingId === entry.id ? "Deleting..." : "Delete"}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="tm-pagination">
          <span>
            Page {page} of {totalPages} · Showing {entries.length} of {total.toLocaleString()} entries
          </span>
          <div className="tm-pagination-actions">
            <button
              type="button"
              className="tm-button tm-button-ghost"
              onClick={() => setPage((current) => Math.max(1, current - 1))}
              disabled={loading || page <= 1}
            >
              Previous
            </button>
            <button
              type="button"
              className="tm-button tm-button-ghost"
              onClick={() => setPage((current) => Math.min(totalPages, current + 1))}
              disabled={loading || page >= totalPages}
            >
              Next
            </button>
          </div>
        </div>
      </section>
      <p className="tm-page-note">Tip: use a consistent domain label so the correct terminology and translation memory entries can be retrieved together.</p>
    </main>
  );
}
