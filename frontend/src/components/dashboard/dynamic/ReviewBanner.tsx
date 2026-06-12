"use client";
import { CheckCircle, Clock } from "lucide-react";
import type { DashboardReviewState } from "@/lib/types";

interface ReviewBannerProps {
  reviewState:    DashboardReviewState;
  totalComponents: number;
  onConfirm:      () => void;
  confirming:     boolean;
}

export function ReviewBanner({
  reviewState,
  totalComponents,
  onConfirm,
  confirming,
}: ReviewBannerProps) {
  if (reviewState.dashboard_status === "confirmed") return null;

  const reviews      = Object.values(reviewState.kpi_reviews);
  const reviewedCount = reviews.length;
  const rejectedCount = reviews.filter(r => r.status === "rejected").length;
  const unreviewed    = totalComponents - reviewedCount + rejectedCount;
  const hasUnreviewed = unreviewed > 0;

  return (
    <div
      style={{
        display:      "flex",
        alignItems:   "center",
        justifyContent: "space-between",
        gap:          12,
        padding:      "9px 16px",
        marginBottom: 14,
        borderRadius: 10,
        background:   "rgba(245,158,11,0.07)",
        border:       "1px solid rgba(245,158,11,0.28)",
      }}
    >
      {/* Left: status */}
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <Clock size={14} color="#d97706" style={{ flexShrink: 0 }} />
        <span style={{ fontSize: "0.76rem", fontWeight: 600, color: "#92400e" }}>
          Dashboard in Review
        </span>
        {hasUnreviewed ? (
          <span
            style={{
              fontSize:   "0.65rem",
              fontWeight: 700,
              color:      "#d97706",
              background: "rgba(245,158,11,0.15)",
              border:     "1px solid rgba(245,158,11,0.3)",
              borderRadius: 99,
              padding:    "1px 7px",
            }}
          >
            {unreviewed} unreviewed
          </span>
        ) : (
          <span
            style={{
              fontSize:   "0.65rem",
              fontWeight: 700,
              color:      "#059669",
              background: "rgba(5,150,105,0.1)",
              border:     "1px solid rgba(5,150,105,0.25)",
              borderRadius: 99,
              padding:    "1px 7px",
            }}
          >
            All reviewed
          </span>
        )}
        {rejectedCount > 0 && (
          <span
            style={{
              fontSize:   "0.65rem",
              fontWeight: 700,
              color:      "#dc2626",
              background: "rgba(220,38,38,0.08)",
              border:     "1px solid rgba(220,38,38,0.2)",
              borderRadius: 99,
              padding:    "1px 7px",
            }}
          >
            {rejectedCount} rejected
          </span>
        )}
      </div>

      {/* Right: confirm button */}
      <button
        onClick={onConfirm}
        disabled={confirming}
        style={{
          display:     "flex",
          alignItems:  "center",
          gap:         5,
          fontSize:    "0.72rem",
          fontWeight:  700,
          color:       confirming ? "var(--muted)" : "#fff",
          background:  confirming ? "rgba(0,0,0,0.07)" : "#d97706",
          border:      "none",
          borderRadius: 7,
          padding:     "5px 12px",
          cursor:      confirming ? "not-allowed" : "pointer",
          transition:  "background 0.15s",
          flexShrink:  0,
        }}
        onMouseEnter={e => {
          if (!confirming) (e.currentTarget as HTMLButtonElement).style.background = "#b45309";
        }}
        onMouseLeave={e => {
          if (!confirming) (e.currentTarget as HTMLButtonElement).style.background = "#d97706";
        }}
      >
        <CheckCircle size={12} />
        {confirming ? "Confirming…" : "Confirm Dashboard"}
      </button>
    </div>
  );
}
