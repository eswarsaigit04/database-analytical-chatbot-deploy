"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { Loader2, Leaf } from "lucide-react";

export default function AuthGuard({ children }: { children: React.ReactNode }) {
  const router            = useRouter();
  const { user, loading } = useAuth();

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [user, loading, router]);

  if (loading) {
    return (
      <div style={{
        position: "fixed", inset: 0, zIndex: 9999,
        display: "flex", flexDirection: "column",
        alignItems: "center", justifyContent: "center",
        gap: 16, background: "var(--bg)",
      }}>
        <div style={{
          background: "var(--primary)", padding: 14, borderRadius: 14,
          boxShadow: "0 0 24px var(--primary-glow)",
        }}>
          <Leaf size={28} color="white" />
        </div>
        <Loader2 size={24} className="spin" style={{ color: "var(--primary)" }} />
        <p style={{ color: "var(--muted)", fontSize: "0.85rem" }}>Loading workspace…</p>
      </div>
    );
  }

  if (!user) return null;

  return <>{children}</>;
}
