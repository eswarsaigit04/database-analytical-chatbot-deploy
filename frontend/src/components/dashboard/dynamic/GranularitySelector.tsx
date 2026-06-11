"use client";
import type { Granularity } from "@/lib/types";

const OPTIONS: { value: Granularity; label: string; short: string }[] = [
  { value: "day",     label: "Daily",     short: "D" },
  { value: "week",    label: "Weekly",    short: "W" },
  { value: "month",   label: "Monthly",   short: "M" },
  { value: "quarter", label: "Quarterly", short: "Q" },
  { value: "year",    label: "Yearly",    short: "Y" },
];

interface GranularitySelectorProps {
  value: Granularity;
  onChange: (g: Granularity) => void;
  disabled?: boolean;
  /** "full" = labelled pill group (header), "compact" = short pills (chart header) */
  variant?: "full" | "compact";
}

export function GranularitySelector({
  value,
  onChange,
  disabled = false,
  variant = "full",
}: GranularitySelectorProps) {
  if (variant === "compact") {
    return (
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 1,
          background: "rgba(0,0,0,0.04)",
          borderRadius: 5,
          padding: "1px 2px",
        }}
      >
        {OPTIONS.map(opt => (
          <button
            key={opt.value}
            title={opt.label}
            onClick={() => !disabled && onChange(opt.value)}
            disabled={disabled}
            style={{
              fontSize: "0.6rem",
              fontWeight: value === opt.value ? 700 : 500,
              color: value === opt.value ? "var(--primary)" : "var(--muted)",
              background: value === opt.value ? "var(--card, #fff)" : "transparent",
              border: "none",
              borderRadius: 4,
              padding: "2px 5px",
              cursor: disabled ? "not-allowed" : "pointer",
              opacity: disabled ? 0.5 : 1,
              boxShadow: value === opt.value ? "0 1px 2px rgba(0,0,0,0.08)" : "none",
              transition: "all 0.12s",
              lineHeight: 1.4,
            }}
          >
            {opt.short}
          </button>
        ))}
      </div>
    );
  }

  // Full variant — for the dashboard header
  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 2,
        background: "rgba(0,0,0,0.04)",
        borderRadius: 7,
        padding: "2px 3px",
      }}
    >
      {OPTIONS.map(opt => (
        <button
          key={opt.value}
          onClick={() => !disabled && onChange(opt.value)}
          disabled={disabled}
          style={{
            fontSize: "0.69rem",
            fontWeight: value === opt.value ? 700 : 500,
            color: value === opt.value ? "var(--primary)" : "var(--muted)",
            background: value === opt.value ? "var(--card, #fff)" : "transparent",
            border: "none",
            borderRadius: 5,
            padding: "4px 9px",
            cursor: disabled ? "not-allowed" : "pointer",
            opacity: disabled && value !== opt.value ? 0.5 : 1,
            boxShadow: value === opt.value ? "0 1px 3px rgba(0,0,0,0.08)" : "none",
            transition: "all 0.15s",
            whiteSpace: "nowrap",
          }}
        >
          {opt.label}
        </button>
      ))}
    </div>
  );
}
