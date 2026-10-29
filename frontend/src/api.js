
const API_BASE =
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

/* ============================================================
   SHARED REQUEST HELPER
============================================================ */

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, options);

  let data;
  const contentType = response.headers.get("content-type") || "";

  if (contentType.includes("application/json")) {
    data = await response.json();
  } else {
    data = await response.text();
  }

  if (!response.ok) {
    const detail =
      typeof data === "object" && data !== null
        ? data.detail
        : null;

    let message;

    if (Array.isArray(detail)) {
      message = detail
        .map((item) => {
          const location = Array.isArray(item?.loc)
            ? item.loc
                .filter((part) => part !== "body")
                .join(".")
            : "request";

          return `${location || "request"}: ${
            item?.msg || "Invalid value"
          }`;
        })
        .join("; ");
    } else if (typeof detail === "string") {
      message = detail;
    } else if (typeof data === "string" && data.trim()) {
      message = data;
    } else {
      message = `Request failed with status ${response.status}`;
    }

    throw new Error(`${path}: ${message}`);
  }

  return data;
}

/* ============================================================
   JSON REQUEST HELPERS
============================================================ */

function postJson(path, payload) {
  return request(path, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
}

function putJson(path, payload) {
  return request(path, {
    method: "PUT",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(payload),
  });
}

/* ============================================================
   META
============================================================ */

export async function getMeta() {
  return request("/api/meta");
}

/* ============================================================
   DASHBOARD
============================================================ */

export async function getDashboard() {
  return request("/api/dashboard");
}

/* ============================================================
   TRANSLATION
============================================================ */

export async function translateText(payload) {
  return postJson("/api/translate", payload);
}

/* ============================================================
   BASIC QUALITY VALIDATION
============================================================ */

export async function validateTranslation({
  source,
  target,
  terms = [],
} = {}) {
  const payload = {
    source: String(source ?? ""),
    target: String(target ?? ""),
    terms: Array.isArray(terms) ? terms : [],
  };

  if (!payload.source.trim()) {
    throw new Error("Validation source cannot be empty.");
  }

  if (!payload.target.trim()) {
    throw new Error("Validation target cannot be empty.");
  }

  return postJson("/api/quality/validate", payload);
}

/* ============================================================
   ADVANCED QUALITY EVALUATION
============================================================ */

export async function evaluateAdvancedQuality(input = {}) {
  const payload = {
    source: String(
      input.source ?? input.source_text ?? ""
    ),

    target: String(
      input.target ?? input.target_text ?? ""
    ),

    reference: String(input.reference ?? ""),

    source_language: String(
      input.source_language ?? "English"
    ),

    target_language: String(
      input.target_language ?? "Hindi"
    ),

    run_comet: Boolean(input.run_comet ?? true),

    run_cometkiwi: Boolean(
      input.run_cometkiwi ?? true
    ),

    run_bertscore: Boolean(
      input.run_bertscore ?? true
    ),

    run_bleu: Boolean(input.run_bleu ?? true),

    run_chrf: Boolean(input.run_chrf ?? true),

    run_ter: Boolean(input.run_ter ?? true),

    run_llm_mqm: Boolean(
      input.run_llm_mqm ?? true
    ),
  };

  if (!payload.source.trim()) {
    throw new Error("Evaluation source cannot be empty.");
  }

  if (!payload.target.trim()) {
    throw new Error("Evaluation target cannot be empty.");
  }

  return postJson("/api/quality/evaluate", payload);
}

/* ============================================================
   DOCUMENTS
============================================================ */

export async function uploadDocument(file) {
  const formData = new FormData();

  formData.append("file", file);

  return request("/api/documents/upload", {
    method: "POST",
    body: formData,
  });
}

/* ============================================================
   TRANSLATION MEMORY
============================================================ */

export async function getTM(params = {}) {
  const query = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (
      value !== undefined &&
      value !== null &&
      value !== ""
    ) {
      query.set(key, value);
    }
  });

  const suffix = query.toString()
    ? `?${query.toString()}`
    : "";

  return request(`/api/tm${suffix}`);
}

export async function addTM(payload) {
  return postJson("/api/tm", payload);
}

export async function deleteTM(id) {
  return request(`/api/tm/${id}`, {
    method: "DELETE",
  });
}

/* ============================================================
   TERMINOLOGY MANAGEMENT
============================================================ */

/**
 * Retrieve terminology records.
 *
 * Supported filters:
 * source_language, target_language, domain, status, q
 */
export async function getTerminology(params = {}) {
  const query = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (
      value !== undefined &&
      value !== null &&
      value !== ""
    ) {
      query.set(key, value);
    }
  });

  const suffix = query.toString()
    ? `?${query.toString()}`
    : "";

  return request(`/api/terminology${suffix}`);
}

/**
 * Add a terminology record.
 *
 * Payload can include:
 * source_term, target_term, source_language, target_language,
 * domain, mode, definition, alternative_translation,
 * forbidden_translation, grammatical_info, example_sentence,
 * status.
 */
export async function addTerminology(payload) {
  return postJson("/api/terminology", payload);
}

/**
 * Update an existing terminology record.
 */
export async function updateTerminology(id, payload) {
  return putJson(`/api/terminology/${id}`, payload);
}

/**
 * Delete a terminology record.
 */
export async function deleteTerminology(id) {
  return request(`/api/terminology/${id}`, {
    method: "DELETE",
  });
}

/* ============================================================
   REVIEW
============================================================ */

export async function getReviewItems() {
  return request("/api/review");
}

export async function approveReview(payload) {
  return postJson("/api/review/approve", payload);
}

export async function rejectReview(payload) {
  return postJson("/api/review/reject", payload);
}

/* ============================================================
   EXPORT API BASE
============================================================ */

export { API_BASE };
