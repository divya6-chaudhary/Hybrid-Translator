import {
  useEffect,
  useState,
} from "react";

import {
  getMeta,
} from "../api";


export default function Settings() {

  const [meta, setMeta] =
    useState(null);

  const [error, setError] =
    useState("");


  useEffect(() => {

    getMeta()
      .then(setMeta)
      .catch((e) =>
        setError(e.message)
      );

  }, []);


  return (
    <div className="stack-lg">

      {error && (
        <div className="alert error">
          {error}
        </div>
      )}


      <section className="card">

        <div className="section-heading">

          <h3>
            System Settings
          </h3>

        </div>


        <div className="settings-grid">

          <Setting
            label="LLM model"
            value={
              meta?.llm_model ||
              "—"
            }
          />


          <Setting
            label="Embedding model"
            value={
              meta?.embedding_model ||
              "—"
            }
          />


          <Setting
            label="Default TM top-k"
            value={
              meta?.top_k ?? "—"
            }
          />


          <Setting
            label="Internal TM minimum relevance"
            value={
              meta?.tm_min_relevance ??
              "—"
            }
          />

        </div>


        <div className="small-note">

          These values are read from your
          existing FastAPI/configuration layer.
          The frontend does not overwrite your
          Python configuration.

        </div>

      </section>

    </div>
  );
}


function Setting({
  label,
  value,
}) {

  return (
    <div className="setting">

      <span>
        {label}
      </span>

      <strong>
        {value}
      </strong>

    </div>
  );
}