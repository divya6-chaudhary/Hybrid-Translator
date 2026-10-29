import { useEffect, useState } from "react";
import { api } from "../api";

import {
  Card,
  Button,
  Input,
  Select,
  Loading,
  ErrorMessage,
  SuccessMessage,
  EmptyState,
  SectionHeader,
} from "../components/UI";

function TM() {
  const [records, setRecords] =
    useState([]);

  const [loading, setLoading] =
    useState(true);

  const [error, setError] =
    useState("");

  const [success, setSuccess] =
    useState("");

  const [search, setSearch] =
    useState("");

  const [sourceLanguage, setSourceLanguage] =
    useState("English");

  const [targetLanguage, setTargetLanguage] =
    useState("Hindi");

  const [domain, setDomain] =
    useState("general");

  const [sourceText, setSourceText] =
    useState("");

  const [targetText, setTargetText] =
    useState("");

  async function loadTM() {
    try {
      setLoading(true);

      const data = await api.tm({
        source_language: sourceLanguage,
        target_language: targetLanguage,
        domain,
      });

      setRecords(
        Array.isArray(data)
          ? data
          : data.records ||
              data.items ||
              data.translations ||
              []
      );

      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadTM();
  }, [
    sourceLanguage,
    targetLanguage,
    domain,
  ]);

  async function addRecord() {
    if (
      !sourceText.trim() ||
      !targetText.trim()
    ) {
      setError(
        "Both source and target text are required."
      );
      return;
    }

    try {
      await api.addTM({
        source_text: sourceText,
        target_text: targetText,
        source_language:
          sourceLanguage,
        target_language:
          targetLanguage,
        domain,
      });

      setSourceText("");
      setTargetText("");

      setSuccess(
        "Translation memory entry added."
      );

      loadTM();
    } catch (err) {
      setError(err.message);
    }
  }

  async function deleteRecord(id) {
    if (!window.confirm(
      "Delete this translation memory entry?"
    )) {
      return;
    }

    try {
      await api.deleteTM(id);

      setSuccess(
        "Translation memory entry deleted."
      );

      loadTM();
    } catch (err) {
      setError(err.message);
    }
  }

  const filtered = records.filter(
    (item) => {
      const text = `
        ${item.source_text || ""}
        ${item.target_text || ""}
      `.toLowerCase();

      return text.includes(
        search.toLowerCase()
      );
    }
  );

  return (
    <div className="page">

      <SectionHeader
        title="Translation Memory"
        subtitle="Manage reusable translation units."
      />

      <ErrorMessage message={error} />
      <SuccessMessage message={success} />

      <Card>

        <SectionHeader
          title="Add Translation Unit"
          subtitle="Add a source and its approved translation."
        />

        <div className="form-grid">

          <Input
            label="Source Text"
            value={sourceText}
            onChange={(e) =>
              setSourceText(
                e.target.value
              )
            }
            placeholder="English source sentence"
          />

          <Input
            label="Target Text"
            value={targetText}
            onChange={(e) =>
              setTargetText(
                e.target.value
              )
            }
            placeholder="Hindi translation"
          />

          <Select
            label="Domain"
            value={domain}
            onChange={(e) =>
              setDomain(e.target.value)
            }
            options={[
              "general",
              "administration",
              "education",
              "technical",
              "medical",
              "legal",
            ]}
          />

          <div className="form-button">
            <Button
              onClick={addRecord}
            >
              Add to TM
            </Button>
          </div>

        </div>

      </Card>

      <Card>

        <div className="toolbar">

          <Input
            value={search}
            onChange={(e) =>
              setSearch(e.target.value)
            }
            placeholder="Search translation memory..."
          />

          <Select
            value={sourceLanguage}
            onChange={(e) =>
              setSourceLanguage(
                e.target.value
              )
            }
            options={[
              "English",
              "Hindi",
            ]}
          />

          <Select
            value={targetLanguage}
            onChange={(e) =>
              setTargetLanguage(
                e.target.value
              )
            }
            options={[
              "Hindi",
              "English",
            ]}
          />

        </div>

      </Card>

      <Card>

        <SectionHeader
          title="Translation Units"
          subtitle={`${filtered.length} entries`}
        />

        {loading ? (
          <Loading text="Loading TM..." />
        ) : filtered.length === 0 ? (
          <EmptyState
            title="No translation units"
            message="Add translation pairs to your Translation Memory."
          />
        ) : (
          <div className="table-wrapper">

            <table>

              <thead>
                <tr>
                  <th>Source</th>
                  <th>Target</th>
                  <th>Language</th>
                  <th>Domain</th>
                  <th>Usage</th>
                  <th>Action</th>
                </tr>
              </thead>

              <tbody>

                {filtered.map(
                  (item, index) => (
                    <tr
                      key={
                        item.id ||
                        index
                      }
                    >

                      <td>
                        {item.source_text ||
                          item.source ||
                          "—"}
                      </td>

                      <td>
                        {item.target_text ||
                          item.target ||
                          "—"}
                      </td>

                      <td>
                        {item.source_language ||
                          sourceLanguage}
                        {" → "}
                        {item.target_language ||
                          targetLanguage}
                      </td>

                      <td>
                        {item.domain ||
                          "general"}
                      </td>

                      <td>
                        {item.usage_count ??
                          item.usage ??
                          0}
                      </td>

                      <td>

                        {item.id && (
                          <Button
                            variant="danger"
                            onClick={() =>
                              deleteRecord(
                                item.id
                              )
                            }
                          >
                            Delete
                          </Button>
                        )}

                      </td>

                    </tr>
                  )
                )}

              </tbody>

            </table>

          </div>
        )}

      </Card>

    </div>
  );
}

export default TM;