"use client";
import { useEffect, useRef, useState } from "react";
import { X, MessageSquare } from "lucide-react";
import type { KpiReview } from "@/lib/types";

interface KpiReviewPopoverProps {
  componentId:    string;
  componentTitle: string;
  currentReview:  KpiReview | undefined;
  onReject:       (comment: string) => void;
  onClose:        () => void;
  anchorRect:     DOMRect;
}

export function KpiReviewPopover({
  componentTitle,
  currentReview,
  onReject,
  onClose,
  anchorRect,
}: KpiReviewPopoverProps) {
  const [comment, setComment] = useState(currentReview?.comment ?? "");
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [onClose]);

  const style: React.CSSProperties = {
    position:  "fixed",
    top:       anchorRect.bottom + 6,
    right:     window.innerWidth - anchorRect.right,
    zIndex:    200,
    width:     240,
    background: "var(--card, #fff)",
    border:    "1px solid rgba(0,0,0,0.1)",
    borderRadius: 10,
    boxShadow: "0 8px 28px rgba(0,0,0,0.14)",
    overflow:  "hidden",
    animation: "popoverIn 0.18s cubic-bezier(0.16,1,0.3,1)",
  };

  const handleReject = () => {
    onReject(comment.trim());
    onClose();
  };

  return (
    <>
      <style>{`@keyframes popoverIn { from { opacity:0; transform:translateY(4px) scale(0.97); } to { opacity:1; transform:translateY(0) scale(1); } }`}</style>
      <div ref={ref} style={style}>
        {/* Header */}
        <div style={{
          padding: "8px 11px 7px",
          borderBottom: "1px solid rgba(0,0,0,0.06)",
          display: "flex", justifyContent: "space-between", alignItems: "flex-start",
        }}>
          <div>
            <div style={{ fontSize: "0.7rem", fontWeight: 700, color: "#dc2626" }}>Reject KPI</div>
            <div style={{
              fontSize: "0.63rem", color: "var(--muted)", marginTop: 1,
              maxWidth: 170, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap",
            }}>
              {componentTitle}
            </div>
          </div>
          <button
            onClick={onClose}
            style={{ background: "none", border: "none", cursor: "pointer", color: "var(--muted)", padding: 2 }}
          >
            <X size={12} />
          </button>
        </div>

        {/* Comment */}
        <div style={{ padding: "9px 11px 0" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 4, marginBottom: 4 }}>
            <MessageSquare size={10} color="var(--muted)" />
            <span style={{ fontSize: "0.63rem", fontWeight: 600, color: "var(--muted)", textTransform: "uppercase", letterSpacing: "0.04em" }}>
              Comment
            </span>
          </div>
          <textarea
            value={comment}
            onChange={e => setComment(e.target.value)}
            placeholder="optional"
            rows={2}
            autoFocus
            style={{
              width: "100%", fontSize: "0.73rem",
              padding: "5px 7px", borderRadius: 6,
              border: "1px solid rgba(0,0,0,0.11)",
              background: "var(--bg, #f8f9fb)",
              color: "var(--foreground)", resize: "none", outline: "none",
              boxSizing: "border-box", fontFamily: "inherit", lineHeight: 1.5,
            }}
          />
        </div>

        {/* Footer — only Reject button */}
        <div style={{ padding: "8px 11px 10px", display: "flex", justifyContent: "flex-end", gap: 6 }}>
          <button
            onClick={onClose}
            style={{
              fontSize: "0.69rem", fontWeight: 600,
              padding: "4px 9px", borderRadius: 5,
              border: "1px solid rgba(0,0,0,0.1)",
              background: "transparent", color: "var(--muted)", cursor: "pointer",
            }}
          >
            Cancel
          </button>
          <button
            onClick={handleReject}
            style={{
              fontSize: "0.69rem", fontWeight: 700,
              padding: "4px 11px", borderRadius: 5,
              border: "none", background: "#dc2626", color: "#fff",
              cursor: "pointer",
            }}
          >
            Reject
          </button>
        </div>
      </div>
    </>
  );
}
