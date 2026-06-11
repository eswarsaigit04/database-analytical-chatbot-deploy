// ─── Auth API (SuperTokens-backed) ─────────────────────────────────────────

import EmailPassword from "supertokens-web-js/recipe/emailpassword";
import Session from "supertokens-web-js/recipe/session";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";

export interface AuthUser {
  user_id:  string;
  name:     string;
  email:    string;
  org_id:   string;
  org_name: string;
}

// Calls our backend /api/auth/user-profile (session cookie sent automatically)
export async function fetchUserProfile(): Promise<AuthUser | null> {
  try {
    const res = await fetch(`${API_BASE}/api/auth/user-profile`, {
      credentials: "include",
    });
    if (!res.ok) return null;
    const data = await res.json();
    return data.success ? (data.user as AuthUser) : null;
  } catch {
    return null;
  }
}

export async function authSignup(fields: {
  email: string;
  password: string;
  name: string;
  org_name: string;
}): Promise<{ success: boolean; message?: string }> {
  const response = await EmailPassword.signUp({
    formFields: [
      { id: "email",    value: fields.email },
      { id: "password", value: fields.password },
      { id: "name",     value: fields.name },
      { id: "org_name", value: fields.org_name },
    ],
  });

  if (response.status === "OK") {
    return { success: true };
  }
  if (response.status === "FIELD_ERROR") {
    const msg = response.formFields.map(f => f.error).join(", ");
    return { success: false, message: msg };
  }
  return { success: false, message: "Signup failed. Please try again." };
}

export async function authLogin(fields: {
  email: string;
  password: string;
}): Promise<{ success: boolean; message?: string }> {
  const response = await EmailPassword.signIn({
    formFields: [
      { id: "email",    value: fields.email },
      { id: "password", value: fields.password },
    ],
  });

  if (response.status === "OK") {
    return { success: true };
  }
  if (response.status === "WRONG_CREDENTIALS_ERROR") {
    return { success: false, message: "Invalid email or password." };
  }
  return { success: false, message: "Login failed. Please try again." };
}

export async function authSignOut(): Promise<void> {
  await Session.signOut();
}

export async function authSessionExists(): Promise<boolean> {
  return Session.doesSessionExist();
}
