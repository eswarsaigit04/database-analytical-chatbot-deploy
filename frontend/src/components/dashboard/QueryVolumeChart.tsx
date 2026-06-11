"use client";
import React, { useEffect, useRef } from "react";

type Period = "7d" | "14d" | "30d";

const DATASETS: Record<Period, number[]> = {
  "7d":  [820, 950, 880, 1020, 1150, 1080, 1240],
  "14d": [820, 880, 950, 1020, 980, 1100, 1050, 1180, 1250, 1300, 1350, 1420, 1480, 1620],
  "30d": Array.from({ length: 30 }, (_, i) => 700 + Math.round(Math.sin(i * 0.5) * 200 + i * 30 + Math.random() * 100)),
};

export function QueryVolumeChart({ period }: { period: Period }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const raw = DATASETS[period];
  const labels = raw.map((_, i) => `D${i + 1}`);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const W = canvas.width, H = canvas.height;
    ctx.clearRect(0, 0, W, H);

    const padL = 42, padR = 16, padT = 16, padB = 28;
    const cW = W - padL - padR, cH = H - padT - padB;
    const mn = Math.min(...raw), mx = Math.max(...raw);
    const range = mx - mn || 1;
    const n = raw.length;

    const px = (i: number) => padL + (i / (n - 1)) * cW;
    const py = (v: number) => padT + cH - ((v - mn) / range) * cH;

    // Grid lines
    ctx.strokeStyle = "rgba(15,23,42,0.06)";
    ctx.lineWidth = 1;
    for (let g = 0; g <= 4; g++) {
      const y = padT + (g / 4) * cH;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(padL + cW, y); ctx.stroke();
      const val = Math.round(mx - (g / 4) * range);
      ctx.fillStyle = "rgba(100,116,139,0.8)";
      ctx.font = "10px Inter,sans-serif";
      ctx.textAlign = "right";
      ctx.fillText(val >= 1000 ? `${(val / 1000).toFixed(1)}k` : String(val), padL - 6, y + 4);
    }

    // Area fill
    const grad = ctx.createLinearGradient(0, padT, 0, padT + cH);
    grad.addColorStop(0, "rgba(22,151,160,0.18)");
    grad.addColorStop(1, "rgba(22,151,160,0)");
    ctx.beginPath();
    ctx.moveTo(px(0), py(raw[0]));
    for (let i = 1; i < n; i++) {
      ctx.bezierCurveTo(px(i - 0.5), py(raw[i - 1]), px(i - 0.5), py(raw[i]), px(i), py(raw[i]));
    }
    ctx.lineTo(px(n - 1), padT + cH);
    ctx.lineTo(px(0), padT + cH);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    // Line
    ctx.beginPath();
    ctx.strokeStyle = "#1697A0";
    ctx.lineWidth = 2.2;
    ctx.lineJoin = "round";
    ctx.moveTo(px(0), py(raw[0]));
    for (let i = 1; i < n; i++) {
      ctx.bezierCurveTo(px(i - 0.5), py(raw[i - 1]), px(i - 0.5), py(raw[i]), px(i), py(raw[i]));
    }
    ctx.stroke();

    // X-axis labels
    ctx.fillStyle = "rgba(100,116,139,0.7)";
    ctx.font = "9px Inter,sans-serif";
    ctx.textAlign = "center";
    labels.forEach((l, i) => {
      if (i % Math.ceil(n / 7) === 0 || i === n - 1) {
        ctx.fillText(l, px(i), H - 4);
      }
    });
  }, [period, raw]);

  return (
    <div>
      <canvas ref={canvasRef} width={560} height={190} style={{ width: "100%", height: 190 }} />
      <div style={{ display: "flex", gap: 14, justifyContent: "center", marginTop: 8 }}>
        {[
          { color: "var(--primary)", label: "Queries" },
          { color: "var(--amber)",   label: "Tokens"  },
        ].map(l => (
          <div key={l.label} style={{ display: "flex", alignItems: "center", gap: 5, fontSize: "0.7rem", color: "var(--muted)" }}>
            <span style={{ width: 7, height: 7, borderRadius: "50%", background: l.color, display: "inline-block" }} />
            {l.label}
          </div>
        ))}
      </div>
    </div>
  );
}
