"use client";
import React from "react";
import { ArrowUpRight } from "lucide-react";

interface Query {
  q: string;
  db: string;
  ago: string;
  type: string;
}

interface RecentQueriesProps {
  queries: Query[];
  onOpen: () => void;
}

export function RecentQueries({ queries, onOpen }: RecentQueriesProps) {
  return (
    <div className="chart-card">
      <div className="chart-card-header">
        <div className="chart-title">Recent queries</div>
        <button
          onClick={onOpen}
          style={{
            display: "flex", alignItems: "center", gap: 5,
            fontSize: "0.76rem", fontWeight: 600, color: "var(--primary)",
            background: "none", border: "none", cursor: "pointer", fontFamily: "inherit",
          }}
        >
          Open chat <ArrowUpRight size={12} />
        </button>
      </div>

      <div style={{ paddingBottom: 12 }}>
        {queries.map((q, i) => (
          <div
            key={i}
            onClick={onOpen}
            style={{
              padding: "10px 18px",
              borderTop: i > 0 ? "1px solid var(--card-border)" : undefined,
              cursor: "pointer", transition: "background 0.15s",
            }}
            onMouseEnter={e => (e.currentTarget.style.background = "var(--bg)")}
            onMouseLeave={e => (e.currentTarget.style.background = "transparent")}
          >
            <div style={{
              fontSize: "0.82rem", fontWeight: 500, color: "var(--foreground)",
              marginBottom: 3, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
            }}>
              {q.q}
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 7, fontSize: "0.7rem", color: "var(--muted)" }}>
              <span style={{
                background: "var(--primary-bg)", color: "var(--primary)",
                padding: "1px 7px", borderRadius: 99, fontWeight: 600,
              }}>{q.type}</span>
              <span>{q.db}</span>
              <span style={{ marginLeft: "auto" }}>{q.ago}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
