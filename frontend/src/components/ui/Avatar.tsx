"use client";
import React from "react";

interface AvatarProps {
  name: string;
  size?: number;
  style?: React.CSSProperties;
}

export function Avatar({ name, size = 32, style }: AvatarProps) {
  const initials = name
    .split(" ")
    .slice(0, 2)
    .map(w => w.charAt(0).toUpperCase())
    .join("");

  return (
    <div
      aria-label={name}
      style={{
        width: size, height: size, borderRadius: "50%",
        background: "linear-gradient(135deg, var(--primary), var(--accent))",
        color: "#fff", display: "flex", alignItems: "center", justifyContent: "center",
        fontSize: size * 0.34, fontWeight: 700, flexShrink: 0, userSelect: "none",
        ...style,
      }}
    >
      {initials}
    </div>
  );
}
