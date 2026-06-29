"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { MarkdownType } from "./types";
import iconMap from "../../lib/iconMap.json";

interface ChatKpiCardProps {
  title: string;
  value: string | number;
  period?: string;
  change?: string;
  insight?: string;
  icon?: string;
}

export function ChatKpiCard({ title, value, period, change, insight, icon }: ChatKpiCardProps) {
  const renderIcon = () => {
    if (!icon) return null;

    const mappedFile = (iconMap as Record<string, string>)[icon];
    if (mappedFile) {
      return (
        <span style={{
          display: "inline-block",
          width: 20, height: 20,
          backgroundColor: "currentColor",
          marginRight: 8,
          mask: `url(/kpi/${mappedFile}) no-repeat center / contain`,
          WebkitMask: `url(/kpi/${mappedFile}) no-repeat center / contain`,
          verticalAlign: "middle"
        }} />
      );
    }

    // Emoji fallback if the LLM output is a raw emoji
    const isEmoji = !/^[a-z0-9-_]+$/i.test(icon);
    if (isEmoji) {
      return <span style={{ fontSize: "1.35rem", marginRight: 8, display: "inline-flex", alignItems: "center" }}>{icon}</span>;
    }

    return <span style={{ fontSize: "1.35rem", marginRight: 8, display: "inline-flex", alignItems: "center" }}>📊</span>;
  };

  return (
    <div style={{
      fontFamily: "inherit",
      color: "var(--foreground, #111)",
      padding: "16px 0",
      maxWidth: "100%",
      display: "flex",
      flexDirection: "column",
      gap: 12
    }}>
      {/* Title and Icon */}
      <div style={{
        display: "flex",
        alignItems: "center",
        fontSize: "1.15rem",
        fontWeight: 600,
        color: "var(--foreground, #111)",
      }}>
        {renderIcon()}
        <span>{title}</span>
      </div>

      {/* Large Value */}
      <div style={{
        fontSize: "2.3rem",
        fontWeight: 700,
        color: "var(--foreground, #111)",
        lineHeight: 1.1,
        letterSpacing: "-0.01em"
      }}>
        {value}
      </div>

      {/* Metadata (Period & Change) */}
      {((period && period.trim() !== "" && period.toLowerCase() !== "all time") || 
        (change && change.trim() !== "" && period && period.toLowerCase() !== "all time")) && (
        <div style={{
          display: "flex",
          flexDirection: "column",
          gap: 4,
          marginTop: 2
        }}>
          {period && period.trim() !== "" && period.toLowerCase() !== "all time" && (
            <div style={{ fontSize: "0.92rem", color: "#333" }}>
              <span style={{ fontWeight: 600 }}>Period:</span> {period}
            </div>
          )}
          {change && change.trim() !== "" && period && period.toLowerCase() !== "all time" && (
            <div style={{ fontSize: "0.92rem", color: "#333" }}>
              <span style={{ fontWeight: 600 }}>Change vs Previous Period:</span>{" "}
              <span style={{ 
                fontWeight: 600, 
                color: change.includes("▲") ? "#2e7d32" : change.includes("▼") ? "#c62828" : "inherit" 
              }}>
                {change}
              </span>
            </div>
          )}
        </div>
      )}

      {/* Insight Section */}
      {insight && (
        <div style={{
          marginTop: 6,
          display: "flex",
          flexDirection: "column",
          gap: 4
        }}>
          <div style={{ fontSize: "0.92rem", fontWeight: 600, color: "#333" }}>
            Insight:
          </div>
          <div style={{ 
            fontSize: "0.92rem", 
            color: "#333", 
            lineHeight: 1.5,
            whiteSpace: "pre-wrap"
          }}>
            {insight}
          </div>
        </div>
      )}
    </div>
  );
}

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

  // type6_minimal_narrative — analytical narrative rendered above charts/tables
  if (markdownType === "type6_minimal_narrative") {
    return (
      <div style={{ marginBottom: 12 }}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          components={{
            p: ({ children }) => (
              <p style={{
                margin: "0 0 6px",
                fontSize: "0.92rem",
                fontStyle: "normal",
                color: "var(--foreground)",
                lineHeight: 1.7,
              }}>
                {children}
              </p>
            ),
            strong: ({ children }) => (
              <strong style={{ fontWeight: 700, color: "var(--foreground)" }}>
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
        components={buildComponents({ isTight, isSectioned, baseColor, suppressTable: false })}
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
        paddingLeft: 18,
        listStyle: "disc",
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
    code: ({ node, inline, className, children, ...props }: any) => {
      const match = /language-(\w+)/.exec(className || "");
      const language = match ? match[1] : "";

      if (!inline && language === "kpi_card") {
        let codeText = String(children).trim();
        
        // Strip the streaming block cursor if present at the end
        if (codeText.endsWith("▍")) {
          codeText = codeText.slice(0, -1).trim();
        }

        // Only attempt to parse if it looks like a completed JSON object
        if (codeText.startsWith("{") && codeText.endsWith("}")) {
          try {
            const kpiData = JSON.parse(codeText);
            return (
              <ChatKpiCard
                title={kpiData.title}
                value={kpiData.value}
                period={kpiData.period}
                change={kpiData.change}
                insight={kpiData.insight}
                icon={kpiData.icon}
              />
            );
          } catch (e) {
            console.warn("Incomplete or invalid KPI JSON:", e);
          }
        }

        // Fallback: render as a clean preview block while generating or if invalid
        return (
          <div style={{
            padding: 12,
            background: "rgba(0,0,0,0.02)",
            border: "1px dashed var(--card-border)",
            borderRadius: 8,
            fontSize: "0.82em",
            color: "var(--muted)",
            fontFamily: "monospace",
            whiteSpace: "pre-wrap"
          }}>
            {String(children)}
          </div>
        );
      }

      const isBlock = !inline && className;
      if (isBlock) {
        return (
          <pre style={{
            margin: "10px 0",
            padding: "12px",
            background: "rgba(0,0,0,0.04)",
            border: "1px solid var(--card-border)",
            borderRadius: 8,
            overflowX: "auto"
          }}>
            <code style={{ fontFamily: "monospace", fontSize: "0.82em" }} {...props}>
              {children}
            </code>
          </pre>
        );
      }

      return (
        <code style={{
          padding: "1px 5px",
          borderRadius: 4,
          background: "rgba(0,0,0,0.06)",
          border: "1px solid var(--card-border)",
          fontFamily: "monospace",
          fontSize: "0.82em",
          color: "var(--foreground)",
        }} {...props}>
          {children}
        </code>
      );
    },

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
    td: ({ children }: any) => {
      let parsedChildren = children;
      
      const parseCellContent = (text: string) => {
        const match = /^:([a-zA-Z0-9-_]+):\s*(.*)$/.exec(text);
        if (match) {
          const icon = match[1];
          const restText = match[2];
          const mappedFile = (iconMap as Record<string, string>)[icon];
          if (mappedFile) {
            return (
              <span style={{ display: "inline-flex", alignItems: "center", gap: 6, verticalAlign: "middle" }}>
                <span style={{
                  display: "inline-block",
                  width: 14, height: 14,
                  backgroundColor: "currentColor",
                  mask: `url(/kpi/${mappedFile}) no-repeat center / contain`,
                  WebkitMask: `url(/kpi/${mappedFile}) no-repeat center / contain`
                }} />
                <span>{restText}</span>
              </span>
            );
          }
          return restText;
        }
        return null;
      };

      if (Array.isArray(children) && typeof children[0] === "string") {
        const parsed = parseCellContent(children[0]);
        if (parsed) {
          parsedChildren = [parsed, ...children.slice(1)];
        }
      } else if (typeof children === "string") {
        const parsed = parseCellContent(children);
        if (parsed) {
          parsedChildren = parsed;
        }
      }

      return (
        <td style={{
          padding: "9px 14px",
          borderBottom: "1px solid var(--card-border)",
          whiteSpace: "nowrap",
        }}>
          {parsedChildren}
        </td>
      );
    },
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
