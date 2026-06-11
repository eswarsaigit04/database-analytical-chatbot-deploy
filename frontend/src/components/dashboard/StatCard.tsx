"use client";
import React from "react";
import { TrendingUp, TrendingDown } from "lucide-react";
import { Sparkline } from "./Sparkline";

export interface StatCardData {
  icon: React.ReactNode;
  iconClass: string;
  label: string;
  value: string;
  sub: string;
  trend: string;
  up: boolean;
  spark: number[];
  color: string;
}

export function StatCard({ icon, iconClass, label, value, sub, trend, up, spark, color }: StatCardData) {
  return (
    <div className="stat-card">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 8 }}>
        <div className={`stat-card-icon ${iconClass}`}>{icon}</div>
        <span className={`stat-trend ${up ? "up" : "down"}`}>
          {up ? <TrendingUp size={11} /> : <TrendingDown size={11} />}
          {trend}
        </span>
      </div>
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      <div className="stat-sub">{sub}</div>
      <div style={{ marginTop: 8 }}>
        <Sparkline data={spark} color={color} />
      </div>
    </div>
  );
}
