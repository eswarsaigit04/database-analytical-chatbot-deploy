"use client";
import React from "react";
import { Loader2 } from "lucide-react";

type Variant = "primary" | "outline" | "danger" | "ghost";
type Size    = "sm" | "md" | "lg";

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  loading?: boolean;
  icon?: React.ReactNode;
  fullWidth?: boolean;
}

const variantClass: Record<Variant, string> = {
  primary: "btn btn-primary",
  outline: "btn btn-outline",
  danger:  "btn btn-danger",
  ghost:   "btn",
};

const sizeStyle: Record<Size, React.CSSProperties> = {
  sm: { padding: "5px 12px", fontSize: "0.78rem", borderRadius: 7 },
  md: { padding: "9px 18px", fontSize: "0.85rem", borderRadius: 9 },
  lg: { padding: "12px 28px", fontSize: "0.93rem", borderRadius: 11 },
};

export function Button({
  variant = "primary", size = "md", loading = false,
  icon, fullWidth, children, disabled, style, ...rest
}: ButtonProps) {
  return (
    <button
      className={variantClass[variant]}
      disabled={disabled || loading}
      style={{ ...sizeStyle[size], width: fullWidth ? "100%" : undefined, ...style }}
      {...rest}
    >
      {loading ? <Loader2 size={15} className="spin" /> : icon}
      {children}
    </button>
  );
}
