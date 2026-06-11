"use client";
import React from "react";

interface CardProps {
  children: React.ReactNode;
  title?: string;
  description?: string;
  padding?: number | string;
  gap?: number | string;
  style?: React.CSSProperties;
  className?: string;
}

export function Card({ children, title, description, padding = 28, gap = 20, style, className }: CardProps) {
  return (
    <div
      className={`card fade-up ${className ?? ""}`}
      style={{ padding, display: "flex", flexDirection: "column", gap, ...style }}
    >
      {(title || description) && (
        <div>
          {title && (
            <h2 style={{ fontSize: "1.05rem", fontWeight: 800, color: "var(--foreground)", marginBottom: 5 }}>
              {title}
            </h2>
          )}
          {description && (
            <p style={{ fontSize: "0.8rem", color: "var(--muted)", lineHeight: 1.55 }}>
              {description}
            </p>
          )}
        </div>
      )}
      <div style={{ position: "relative" }}>{children}</div>
    </div>
  );
}
