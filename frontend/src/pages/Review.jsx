import { useEffect, useState } from "react";
import {
  getReviewItems,
  approveReview,
  rejectReview,
} from "../api";

import {
  Card,
  Button,
  Loading,
  ErrorMessage,
  EmptyState,
  SectionHeader,
} from "../components/UI";

function Review() {
  const [items, setItems] =
    useState([]);

  const [loading, setLoading] =
    useState(true);

  const [error, setError] =
    useState("");

  async function loadReview() {
    try {
      setLoading(true);

      const data =
        await getReviewItems()

      setItems(
        Array.isArray(data)
          ? data
          : data.items ||
              data.reviews ||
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
    loadReview();
  }, []);

  async function approve(item) {
  try {
    await approveReview({
      source_text: item.source_text,
      target_text: item.target_text,
      source_language: item.source_language || "English",
      target_language: item.target_language || "Hindi",
      domain: item.domain || "general",
      quality_score: item.quality_score ?? 1.0,
      status: "approved",
    });

    loadReview();
  } catch (err) {
    setError(err.message);
  }
}

  async function reject(item) {
  try {
    await rejectReview({
      source_text: item.source_text,
      target_text: item.target_text,
      source_language: item.source_language || "English",
      target_language: item.target_language || "Hindi",
      domain: item.domain || "general",
      quality_score: item.quality_score ?? 0,
      status: "rejected",
    });

    loadReview();
  } catch (err) {
    setError(err.message);
  }
}
  return (
    <div className="page">

      <SectionHeader
        title="Human Review"
        subtitle="Review and approve translation candidates."
      />

      <ErrorMessage message={error} />

      {loading ? (
        <Loading text="Loading review queue..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="Review queue is empty"
          message="Translations requiring human review will appear here."
        />
      ) : (
        <div className="review-list">

          {items.map(
            (item, index) => (
              <Card
                key={
                  item.id ||
                  index
                }
              >

                <div className="review-header">

                  <div>
                    <span className="eyebrow">
                      REVIEW ITEM
                    </span>

                    <h3>
                      Translation #{item.id || index + 1}
                    </h3>
                  </div>

                  <span className="review-status">
                    Pending
                  </span>

                </div>

                <div className="review-grid">

                  <div>
                    <label>
                      Source
                    </label>

                    <p>
                      {item.source_text ||
                        item.source ||
                        "—"}
                    </p>
                  </div>

                  <div>
                    <label>
                      Translation
                    </label>

                    <p>
                      {item.translation ||
                        item.target_text ||
                        item.target ||
                        "—"}
                    </p>
                  </div>

                </div>

                <div className="button-row">

                  <Button
                    onClick={() =>
                      approve(item)
                    }
                  >
                    Approve
                  </Button>

                  <Button
                    variant="danger"
                    onClick={() =>
                      reject(item)
                    }
                  >
                    Reject
                  </Button>

                </div>

              </Card>
            )
          )}

        </div>
      )}

    </div>
  );
}

export default Review;