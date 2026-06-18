"use client";

import React, {
  createContext, useCallback, useContext,
  useEffect, useRef, useState, ReactNode,
} from "react";
import {
  fetchNotifications, markNotificationRead,
  clearAllNotifications, type Notification,
} from "@/lib/api/notifications";
import { useAuth } from "@/context/AuthContext";

interface NotificationCtx {
  notifications: Notification[];
  unreadCount:   number;
  loading:       boolean;
  refresh:       () => void;
  markRead:      (id: number) => Promise<void>;
  clearAll:      () => Promise<void>;
}

const Ctx = createContext<NotificationCtx>({
  notifications: [], unreadCount: 0, loading: false,
  refresh: () => {}, markRead: async () => {}, clearAll: async () => {},
});

export function NotificationProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [notifications, setNotifications] = useState<Notification[]>([]);
  const [loading, setLoading]             = useState(false);
  const loadedRef = useRef(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const data = await fetchNotifications();
      setNotifications(data);
    } catch { /* ignore */ }
    setLoading(false);
  }, []);

  useEffect(() => {
    if (user) {
      if (!loadedRef.current) {
        loadedRef.current = true;
        refresh();
      }
    } else {
      setNotifications([]);
      loadedRef.current = false;
    }
  }, [user, refresh]);

  // Poll every 30s to pick up new notifications from background ops
  useEffect(() => {
    if (!user) return;
    const id = setInterval(refresh, 30_000);
    return () => clearInterval(id);
  }, [user, refresh]);

  const markRead = useCallback(async (id: number) => {
    await markNotificationRead(id);
    setNotifications(prev =>
      prev.map(n => n.id === id ? { ...n, is_read: true } : n)
    );
  }, []);

  const clearAll = useCallback(async () => {
    await clearAllNotifications();
    setNotifications([]);
  }, []);

  const unreadCount = notifications.filter(n => !n.is_read).length;

  return (
    <Ctx.Provider value={{ notifications, unreadCount, loading, refresh, markRead, clearAll }}>
      {children}
    </Ctx.Provider>
  );
}

export const useNotifications = () => useContext(Ctx);
