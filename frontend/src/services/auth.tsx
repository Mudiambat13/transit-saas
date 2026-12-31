import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { get, post, setUnauthorizedHandler, tokens } from "./api";
import type { Me } from "../types";

interface AuthState {
  me: Me | null;
  loading: boolean;
  /** Renvoie la session ouverte, ou le jeton de la seconde étape si la double authentification est activée. */
  login: (email: string, password: string) => Promise<{ me: Me } | { mfaToken: string }>;
  loginMfa: (mfaToken: string, code: string) => Promise<Me>;
  applyTokens: (d: { access: string; refresh: string }) => Promise<void>;
  logout: () => Promise<void>;
  can: (perm: string) => boolean;
  reloadMe: () => Promise<void>;
}

const Ctx = createContext<AuthState>(null as unknown as AuthState);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(!!tokens.access);

  useEffect(() => {
    setUnauthorizedHandler(() => setMe(null));
    if (!tokens.access) return;
    get<Me>("/auth/me/").then(setMe).catch(() => tokens.clear()).finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const d = await post<{ access?: string; refresh?: string; user?: Me; mfa_required?: boolean; mfa_token?: string }>("/auth/login/", { email, password });
    if (d.mfa_required && d.mfa_token) return { mfaToken: d.mfa_token };
    tokens.set(d.access!, d.refresh!);
    setMe(d.user!);
    return { me: d.user! };
  }, []);

  const loginMfa = useCallback(async (mfaToken: string, code: string) => {
    const d = await post<{ access: string; refresh: string; user: Me }>("/auth/login/mfa/", { mfa_token: mfaToken, code });
    tokens.set(d.access, d.refresh);
    setMe(d.user);
    return d.user;
  }, []);

  /** Après activation/désactivation de la 2FA, le serveur ferme les anciennes sessions et renvoie de nouveaux jetons. */
  const applyTokens = useCallback(async (d: { access: string; refresh: string }) => {
    tokens.set(d.access, d.refresh);
    setMe(await get<Me>("/auth/me/"));
  }, []);

  const logout = useCallback(async () => {
    try { await post("/auth/logout/", { refresh: tokens.refresh }); } catch { /* déconnexion locale quoi qu'il arrive */ }
    tokens.clear();
    setMe(null);
  }, []);

  const reloadMe = useCallback(async () => { setMe(await get<Me>("/auth/me/")); }, []);

  const value = useMemo<AuthState>(() => ({
    me, loading, login, loginMfa, applyTokens, logout, reloadMe,
    can: (perm) => !!me?.permissions.includes(perm),
  }), [me, loading, login, loginMfa, applyTokens, logout, reloadMe]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
