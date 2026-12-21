import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import * as api from "../api/client";

type User = { email: string; role: string; tenant_id: string };

type AuthState = {
  user: User | null;
  loading: boolean;
  sessionMessage: string | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => void;
};

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [sessionMessage, setSessionMessage] = useState<string | null>(() => api.peekSessionMessage());

  useEffect(() => {
    api.setSessionExpiredHandler((message) => {
      setUser(null);
      setSessionMessage(message);
      setLoading(false);
    });
    return () => api.setSessionExpiredHandler(null);
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!api.getToken() && !api.getRefreshToken()) {
        if (!cancelled) {
          const msg = api.peekSessionMessage();
          if (msg) setSessionMessage(msg);
          setLoading(false);
        }
        return;
      }
      try {
        if (!api.getToken()) {
          const ok = await api.refreshSession();
          if (!ok) throw new Error(api.SESSION_EXPIRED_MESSAGE);
        }
        const u = await api.me();
        if (!cancelled) {
          setUser(u);
          setSessionMessage(null);
        }
      } catch (err) {
        api.setToken(null);
        if (!cancelled) {
          setUser(null);
          if (err instanceof Error && err.message === api.SESSION_EXPIRED_MESSAGE) {
            setSessionMessage(api.peekSessionMessage() || api.SESSION_EXPIRED_MESSAGE);
          }
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    setSessionMessage(null);
    api.clearSessionMessage();
    await api.login(email, password);
    const u = await api.me();
    setUser(u);
  }, []);

  const logout = useCallback(() => {
    api.setToken(null);
    api.clearSessionMessage();
    setSessionMessage(null);
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, loading, sessionMessage, login, logout }),
    [user, loading, sessionMessage, login, logout],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("AuthProvider missing");
  return ctx;
}
