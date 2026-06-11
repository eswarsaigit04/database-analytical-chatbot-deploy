// ─── Chat History API ─────────────────────────────────────────────────────────

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";

async function authFetch<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(options?.headers ?? {}) },
    ...options,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body?.error || body?.message || `HTTP ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export interface ChatConversation {
  conversation_id: string;
  org_id: string;
  user_id: string;
  db_id: string | null;
  title: string;
  created_at: string | null;
  updated_at: string | null;
  message_count?: number;
}

export interface ChatMessageRecord {
  message_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  sql?: string | null;
  query_type?: string | null;
  understanding?: string | Record<string, any> | null;
  data?: Record<string, unknown>[] | null;
  charts?: string[] | null;
  is_error: boolean;
  created_at: string | null;
}

export interface ListChatsResponse {
  success: boolean;
  conversations: ChatConversation[];
}

export interface GetChatResponse {
  success: boolean;
  conversation: ChatConversation;
  messages: ChatMessageRecord[];
}

export const listChats = (): Promise<ListChatsResponse> =>
  authFetch(`${API_BASE}/api/chats`);

export const createChat = (body: { db_id?: string; title?: string }):
  Promise<{ success: boolean; conversation: ChatConversation }> =>
  authFetch(`${API_BASE}/api/chats`, { method: "POST", body: JSON.stringify(body) });

export const getChat = (conversation_id: string): Promise<GetChatResponse> =>
  authFetch(`${API_BASE}/api/chats/${encodeURIComponent(conversation_id)}`);

export const renameChat = (conversation_id: string, title: string):
  Promise<{ success: boolean }> =>
  authFetch(`${API_BASE}/api/chats/${encodeURIComponent(conversation_id)}`, {
    method: "PATCH", body: JSON.stringify({ title }),
  });

export const deleteChat = (conversation_id: string):
  Promise<{ success: boolean }> =>
  authFetch(`${API_BASE}/api/chats/${encodeURIComponent(conversation_id)}`, {
    method: "DELETE",
  });
