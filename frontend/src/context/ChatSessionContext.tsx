"use client";

import React, {
  createContext, useCallback, useContext, useRef, useState, ReactNode,
} from "react";

interface ChatSessionCtx {
  conversationId: string | null;
  setConversationId: (id: string | null) => void;
  // True once the user has opened or created any conversation in this session.
  // Stays true even if the user later clears conversationId (e.g. clicks New Chat).
  // Reset only on full page reload / login (context starts fresh in memory).
  hadActiveConvRef: React.MutableRefObject<boolean>;
}

const Ctx = createContext<ChatSessionCtx | null>(null);

export const ChatSessionProvider = ({ children }: { children: ReactNode }) => {
  const [conversationId, setConvState] = useState<string | null>(null);
  const hadActiveConvRef = useRef(false);

  const setConversationId = useCallback((id: string | null) => {
    if (id) {
      hadActiveConvRef.current = true;
      // Persist so Sidebar can recover the active conv when returning from
      // other routes (e.g. /databases) even if the context update is racing
      // with navigation. Used to reconstruct /chat/c/{id}. Cleared on new-chat.
      try { sessionStorage.setItem("_activeConvId", id); } catch {}
    } else {
      try { sessionStorage.removeItem("_activeConvId"); } catch {}
    }
    setConvState(id);
  }, []);

  return (
    <Ctx.Provider value={{ conversationId, setConversationId, hadActiveConvRef }}>
      {children}
    </Ctx.Provider>
  );
};

export const useChatSession = () => {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useChatSession must be used within ChatSessionProvider");
  return ctx;
};
