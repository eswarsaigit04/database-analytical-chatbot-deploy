"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { MarkdownType } from "./types";

interface MarkdownRendererProps {
  content: string;
  markdownType?: MarkdownType;
  isError?: boolean;
  hasData?: boolean;
}

export default function MarkdownRenderer({
  content,
  markdownType,
  isError,
  hasData,
}: MarkdownRendererProps) {
  const baseColor = isError ? "var(--danger)" : "var(--foreground)";

  // type1_plain — no markdown at all, raw prose only
  if (markdownType === "type1_plain") {
    return (
      <p style={{ margin: 0, whiteSpace: "pre-wrap", lineHeight: 1.7, color: baseColor }}>
        {content}
      </p>
    );
  }

  // type6_minimal_narrative — 1-sentence chart caption, rendered above the chart
  if (markdownType === "type6_minimal_narrative") {
    return (
      <div style={{ marginBottom: 10 }}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            p: ({ children }) => (
              <p style={{
                margin: 0,
                fontSize: "0.88rem",
                fontStyle: "italic",
                color: "var(--muted)",
                lineHeight: 1.6,
              }}>
                {children}
              </p>
            ),
            strong: ({ children }) => (
              <strong style={{ fontWeight: 700, color: "var(--foreground)", fontStyle: "normal" }}>
                {children}
              </strong>
            ),
          }}
        >
          {content}
        </ReactMarkdown>
      </div>
    );
  }

  // type2_bold_metric — 1–2 sentences, single bold value, tight spacing
  const isTight = markdownType === "type2_bold_metric";

  // type7_sectioned — ## headers with prose/bullets/table sections
  const isSectioned = markdownType === "type7_sectioned";

  return (
    <div style={{ fontSize: "0.92rem", lineHeight: 1.7, color: baseColor }}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={buildComponents({ isTight, isSectioned, baseColor, suppressTable: markdownType === "type5_table" && !!hasData })}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}

function buildComponents({
  isTight,
  isSectioned,
  baseColor,
  suppressTable = false,
}: {
  isTight: boolean;
  isSectioned: boolean;
  baseColor: string;
  suppressTable?: boolean;
}) {
  return {
    // ── Paragraph — tight for single-value types ────────────────────────
    p: ({ children }: any) => (
      <p style={{
        margin: isTight ? "0 0 2px" : "0 0 8px",
        lineHeight: 1.7,
        color: baseColor,
      }}>
        {children}
      </p>
    ),

    // ── h2 — sectioned layout only (type7) ─────────────────────────────
    h2: ({ children }: any) => (
      <h2 style={{
        fontSize: "0.88rem",
        fontWeight: 700,
        color: "var(--foreground)",
        margin: isSectioned ? "16px 0 5px" : "14px 0 5px",
        paddingBottom: 4,
        borderBottom: "1px solid var(--card-border)",
        letterSpacing: "-0.01em",
        textTransform: "uppercase",
      }}>
        {children}
      </h2>
    ),

    // ── Strong ──────────────────────────────────────────────────────────
    strong: ({ children }: any) => (
      <strong style={{ fontWeight: 700, color: "var(--foreground)" }}>{children}</strong>
    ),

    // ── Ordered list (type4 numbered ranking) ───────────────────────────
    ol: ({ children }: any) => (
      <ol style={{
        margin: "6px 0 8px",
        paddingLeft: 18,
        display: "flex",
        flexDirection: "column" as const,
        gap: 4,
      }}>
        {children}
      </ol>
    ),

    // ── Unordered list (type3 bullets) ─────────────────────────────────
    ul: ({ children }: any) => (
      <ul style={{
        margin: "6px 0 8px",
        paddingLeft: 0,
        listStyle: "none",
        display: "flex",
        flexDirection: "column" as const,
        gap: 4,
      }}>
        {children}
      </ul>
    ),

    // ── List item ───────────────────────────────────────────────────────
    li: ({ children }: any) => (
      <li style={{
        fontSize: "0.9rem",
        lineHeight: 1.65,
        color: baseColor,
        paddingLeft: 4,
      }}>
        {children}
      </li>
    ),

    // ── Blockquote — Key Finding / Bottom Line / Insight callout ────────
    blockquote: ({ children }: any) => (
      <blockquote style={{
        margin: "10px 0",
        padding: "10px 14px",
        borderLeft: "3px solid var(--primary)",
        background: "rgba(46,125,50,0.04)",
        borderRadius: "0 6px 6px 0",
        color: "var(--foreground)",
        fontStyle: "normal",
      }}>
        {children}
      </blockquote>
    ),

    // ── Inline code — column names, filter values, technical refs ────────
    code: ({ children }: any) => (
      <code style={{
        padding: "1px 5px",
        borderRadius: 4,
        background: "rgba(0,0,0,0.06)",
        border: "1px solid var(--card-border)",
        fontFamily: "monospace",
        fontSize: "0.82em",
        color: "var(--foreground)",
      }}>
        {children}
      </code>
    ),

    // ── Horizontal rule — section divider in type7 ───────────────────────
    hr: () => (
      <hr style={{
        border: "none",
        borderTop: "1px solid var(--card-border)",
        margin: "14px 0",
      }} />
    ),

    // ── Tables (type5 standalone, type7 middle section) ─────────────────
    // suppressTable: DataTable already renders the raw data — skip the duplicate GFM table
    table: ({ children }: any) =>
      suppressTable ? null : (
        <div style={{
          overflowX: "auto",
          margin: "10px 0",
          borderRadius: 10,
          border: "1px solid var(--card-border)",
        }}>
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: "0.85rem" }}>
            {children}
          </table>
        </div>
      ),
    thead: ({ children }: any) => (
      <thead style={{
        background: "rgba(0,0,0,0.03)",
        borderBottom: "2px solid var(--card-border)",
      }}>
        {children}
      </thead>
    ),
    th: ({ children }: any) => (
      <th style={{
        padding: "9px 14px",
        textAlign: "left",
        fontWeight: 700,
        color: "var(--primary)",
        whiteSpace: "nowrap",
      }}>
        {children}
      </th>
    ),
    td: ({ children }: any) => (
      <td style={{
        padding: "9px 14px",
        borderBottom: "1px solid var(--card-border)",
        whiteSpace: "nowrap",
      }}>
        {children}
      </td>
    ),
    tr: ({ children }: any) => (
      <tr
        style={{ transition: "background 0.15s" }}
        onMouseEnter={e => (e.currentTarget.style.background = "rgba(0,0,0,0.02)")}
        onMouseLeave={e => (e.currentTarget.style.background = "none")}
      >
        {children}
      </tr>
    ),
  };
}
