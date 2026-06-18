const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:5000";

export interface Notification {
  id: number;
  org_id: string;
  user_id: string;
  type: "chat_completed" | "sync_completed" | string;
  message: string;
  metadata: Record<string, string>;
  is_read: boolean;
  created_at: string | null;
}

export async function fetchNotifications(): Promise<Notification[]> {
  const res = await fetch(`${API_BASE}/api/notifications`, {
    credentials: "include",
  });
  if (!res.ok) throw new Error(`fetchNotifications: HTTP ${res.status}`);
  const json = await res.json();
  return json.notifications ?? [];
}

export async function markNotificationRead(id: number): Promise<void> {
  const res = await fetch(`${API_BASE}/api/notifications/${id}/read`, {
    method: "PATCH",
    credentials: "include",
  });
  if (!res.ok) throw new Error(`markNotificationRead: HTTP ${res.status}`);
}

export async function clearAllNotifications(): Promise<void> {
  const res = await fetch(`${API_BASE}/api/notifications`, {
    method: "DELETE",
    credentials: "include",
  });
  if (!res.ok) throw new Error(`clearAllNotifications: HTTP ${res.status}`);
}
