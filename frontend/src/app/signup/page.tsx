"use client";

import React, { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Sparkles, Mail, Lock, User, Building2, Loader2,
  CheckCircle2, Eye, EyeOff,
} from "lucide-react";
import { authSignup } from "@/lib/api/auth";
import { useAuth } from "@/context/AuthContext";
import { ToastContainer, useToast } from "@/components/ui";

function PasswordStrength({ pw }: { pw: string }) {
  const strength =
    pw.length === 0 ? 0 :
    pw.length < 6   ? 1 :
    pw.length < 8   ? 2 :
    /[A-Z]/.test(pw) && /[0-9]/.test(pw) ? 4 : 3;

  const labels = ["", "Weak", "Fair", "Good", "Strong"];
  const colors = ["", "#ef4444", "#f97316", "#3b82f6", "#22c55e"];

  return pw.length > 0 ? (
    <div className="pw-strength">
      <div className="pw-bars">
        {[1,2,3,4].map(n => (
          <div
            key={n}
            className="pw-bar"
            style={{ background: n <= strength ? colors[strength] : "rgba(255,255,255,0.08)" }}
          />
        ))}
      </div>
      <span style={{ fontSize: "0.72rem", color: colors[strength], fontWeight: 600 }}>
        {labels[strength]}
      </span>
    </div>
  ) : null;
}

export default function SignupPage() {
  const router  = useRouter();
  const { user, loading: authLoading, refresh } = useAuth();

  const [name,     setName]    = useState("");
  const [email,    setEmail]   = useState("");
  const [orgName,  setOrgName] = useState("");
  const [password, setPass]    = useState("");
  const [showPw,   setShowPw]  = useState(false);
  const [loading,  setLoading] = useState(false);
  const { toasts, showToast, dismiss } = useToast();

  useEffect(() => {
    if (!authLoading && user) router.replace("/");
  }, [user, authLoading, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (password.length < 8) {
      showToast("warning", "Password must be at least 8 characters.");
      return;
    }
    setLoading(true);
    try {
      const res = await authSignup({ name, email, password, org_name: orgName });
      if (res.success) {
        await refresh();
        router.replace("/");
      } else {
        showToast("error", res.message || "Signup failed.");
      }
    } catch (err: unknown) {
      showToast("error", err instanceof Error ? err.message : "Signup failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleEmailBlur = () => {
    if (!orgName && email.includes("@")) {
      const domain = email.split("@")[1].split(".")[0];
      setOrgName(domain.charAt(0).toUpperCase() + domain.slice(1));
    }
  };

  return (
    <div className="auth-page">
      <ToastContainer toasts={toasts} onClose={dismiss} />
      <div className="auth-orb auth-orb-1" />
      <div className="auth-orb auth-orb-2" />
      <div className="auth-orb auth-orb-3" />

      <div className="auth-card auth-card-wide">
        {/* Logo */}
        <div className="auth-logo">
          <div className="auth-logo-icon">
            <Sparkles size={22} color="white" />
          </div>
          <div>
            <h1 className="auth-brand">DataQuery AI</h1>
            <p className="auth-brand-sub">SQL Intelligence Platform</p>
          </div>
        </div>

        <div className="auth-header">
          <h2 className="auth-title">Create your workspace</h2>
          <p className="auth-subtitle">Free forever · No credit card required</p>
        </div>

        <form onSubmit={handleSubmit} className="auth-form">
          <div className="auth-grid-2">
            <div className="auth-field">
              <label>Full name</label>
              <div className="auth-input-wrap">
                <User size={16} className="auth-input-icon" />
                <input
                  id="signup-name"
                  type="text"
                  placeholder="Jane Smith"
                  value={name}
                  onChange={e => setName(e.target.value)}
                  autoComplete="name"
                  required
                  autoFocus
                />
              </div>
            </div>

            <div className="auth-field">
              <label>Work email</label>
              <div className="auth-input-wrap">
                <Mail size={16} className="auth-input-icon" />
                <input
                  id="signup-email"
                  type="email"
                  placeholder="you@company.com"
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  onBlur={handleEmailBlur}
                  autoComplete="email"
                  required
                />
              </div>
            </div>
          </div>

          <div className="auth-field">
            <label>
              Organization name
              <span className="auth-field-hint">— used to group your databases</span>
            </label>
            <div className="auth-input-wrap">
              <Building2 size={16} className="auth-input-icon" />
              <input
                id="signup-org"
                type="text"
                placeholder="Acme Corp"
                value={orgName}
                onChange={e => setOrgName(e.target.value)}
                autoComplete="organization"
                required
              />
            </div>
            {orgName && (
              <div className="auth-org-preview">
                <CheckCircle2 size={12} color="#22c55e" />
                <span>
                  Your workspace ID will be:{" "}
                  <code>{orgName.toLowerCase().replace(/[^\w\s-]/g,"").replace(/[\s_]+/g,"-").replace(/-+/g,"-").trim()}-xxxxxx</code>
                </span>
              </div>
            )}
          </div>

          <div className="auth-field">
            <label>Password</label>
            <div className="auth-input-wrap">
              <Lock size={16} className="auth-input-icon" />
              <input
                id="signup-password"
                type={showPw ? "text" : "password"}
                placeholder="Min 8 characters"
                value={password}
                onChange={e => setPass(e.target.value)}
                autoComplete="new-password"
                required
              />
              <button
                type="button"
                className="auth-pw-toggle"
                onClick={() => setShowPw(v => !v)}
                tabIndex={-1}
              >
                {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
              </button>
            </div>
            <PasswordStrength pw={password} />
          </div>

          <button
            id="signup-submit"
            type="submit"
            className="auth-btn"
            disabled={loading}
          >
            {loading ? (
              <><Loader2 size={17} className="spin" /> Creating workspace…</>
            ) : (
              "Create Workspace"
            )}
          </button>
        </form>

        <p className="auth-switch">
          Already have an account?{" "}
          <Link href="/login" className="auth-link">Sign in</Link>
        </p>
      </div>
    </div>
  );
}
