"use client";
import React from "react";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/Button";

interface Insight { icon: string; text: string; }

interface AiInsightsProps {
  insights: Insight[];
  onAskAI: () => void;
}

export function AiInsights({ insights, onAskAI }: AiInsightsProps) {
  return (
    <div className="chart-card">
      <div className="chart-card-header">
        <div className="chart-title" style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <Sparkles size={14} color="var(--primary)" /> AI Insights
        </div>
      </div>

      <div style={{ padding: "0 16px 16px", display: "flex", flexDirection: "column", gap: 8 }}>
        {insights.map((ins, i) => (
          <div
            key={i}
            style={{
              display: "flex", gap: 10, padding: "10px 12px",
              background: "var(--bg)", borderRadius: 9,
              border: "1px solid var(--card-border)",
              fontSize: "0.8rem", lineHeight: 1.5, color: "var(--foreground)",
            }}
          >
            <span style={{ fontSize: "0.95rem", flexShrink: 0 }}>{ins.icon}</span>
            <span>{ins.text}</span>
          </div>
        ))}

        <Button
          variant="outline"
          onClick={onAskAI}
          icon={<Sparkles size={13} />}
          fullWidth
          style={{ marginTop: 4, justifyContent: "center" }}
        >
          Ask AI for more insights
        </Button>
      </div>
    </div>
  );
}
