import { useEffect, useState } from "react";

import { getDashboard } from "../api";


export default function Dashboard() {

  const [data, setData] = useState(null);

  const [error, setError] =
    useState("");


  useEffect(() => {

    getDashboard()
      .then(setData)
      .catch((e) =>
        setError(e.message)
      );

  }, []);


  const average =
    data?.average_quality;


  const averageText =
    average === null ||
    average === undefined
      ? "—"
      : `${(
          average * 100
        ).toFixed(1)}%`;


  return (
    <div className="stack-lg">

      {error && (
        <div className="alert error">
          {error}
        </div>
      )}


      <div className="hero-card">

        <div>

          <div className="eyebrow">
            TRANSLATION WORKSPACE
          </div>

          <h2>
            Translation Memory + LLM
          </h2>

          <p>
            Retrieve trusted examples,
            generate grounded translations,
            validate quality, review outputs,
            and update your Translation Memory.
          </p>

        </div>


        <div className="hero-flow">

          <span>Input</span>

          <b>→</b>

          <span>TM</span>

          <b>→</b>

          <span>LLM</span>

          <b>→</b>

          <span>Quality</span>

          <b>→</b>

          <span>Review</span>

        </div>

      </div>


      <div className="metric-grid">

        <Metric
          label="Translation Units"
          value={
            data?.tm_count ?? "…"
          }
        />

        <Metric
          label="Terminology"
          value={
            data?.terminology_count ??
            "…"
          }
        />

        <Metric
          label="Pending Review"
          value={
            data?.pending_review ??
            "…"
          }
        />

        <Metric
          label="Average Quality"
          value={averageText}
        />

      </div>


      <section className="card">

        <div className="section-heading">

          <div>

            <h3>
              Recent Translation Memory
            </h3>

            <p>
              Latest stored translation units.
            </p>

          </div>

        </div>


        {!data?.recent_tm?.length ? (

          <div className="empty">
            No recent translation units.
          </div>

        ) : (

          <div className="table-wrap">

            <table>

              <thead>

                <tr>
                  <th>Source</th>
                  <th>Target</th>
                  <th>Domain</th>
                  <th>Quality</th>
                  <th>Status</th>
                </tr>

              </thead>


              <tbody>

                {data.recent_tm.map(
                  (row) => (

                    <tr key={row.id}>

                      <td>
                        {row.source_text}
                      </td>

                      <td>
                        {row.target_text}
                      </td>

                      <td>
                        {row.domain}
                      </td>

                      <td>

                        {row.quality_score ==
                        null
                          ? "—"
                          : `${(
                              row.quality_score *
                              100
                            ).toFixed(0)}%`}

                      </td>

                      <td>

                        <span
                          className={`badge ${row.status}`}
                        >
                          {row.status}
                        </span>

                      </td>

                    </tr>

                  )
                )}

              </tbody>

            </table>

          </div>

        )}

      </section>

    </div>
  );
}


function Metric({
  label,
  value,
}) {

  return (
    <div className="metric-card">

      <div className="metric-label">
        {label}
      </div>

      <div className="metric-value">
        {value}
      </div>

    </div>
  );
}