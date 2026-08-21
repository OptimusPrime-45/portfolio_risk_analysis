"use client";

/**
 * Client-side auth state.
 *
 * The whole app is client components (no BFF, no server-side session), so the
 * shell reads the session from localStorage on mount and redirects if there
 * isn't one. `loading` exists so a protected page renders a spinner rather than
 * flashing its contents before the redirect lands.
 */

import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { api, clearSession, getStoredUser, getToken } from "./api-client";
import type { User } from "./types";

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<User>;
  logout: () => void;
  isAdmin: boolean;
  isAdvisor: boolean;
  isInvestor: boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();

  useEffect(() => {
    // Trust the stored user for the first paint, then confirm against /auth/me.
    // A token that expired while the tab was closed should log the user out
    // rather than leaving a shell that 401s on every request.
    const stored = getStoredUser();
    if (stored) setUser(stored);

    if (!getToken()) {
      setLoading(false);
      return;
    }

    let cancelled = false;
    api
      .me()
      .then((fresh) => {
        if (!cancelled) setUser(fresh);
      })
      .catch(() => {
        if (!cancelled) {
          clearSession();
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const result = await api.login(email, password);
    setUser(result.user);
    return result.user;
  }, []);

  const logout = useCallback(() => {
    api.logout();
    setUser(null);
    router.push("/login");
  }, [router]);

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      login,
      logout,
      isAdmin: user?.role === "admin",
      isAdvisor: user?.role === "advisor",
      isInvestor: user?.role === "investor",
    }),
    [user, loading, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside <AuthProvider>");
  }
  return context;
}
