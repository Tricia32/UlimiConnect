import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setSessionExpiredHandler, tokens } from "../api/client";
import type { OpsMe } from "../api/types";

interface TokenResponse {
  access: string;
  refresh: string;
  must_change_password?: boolean;
}

type AuthState =
  | { status: "loading" }
  | { status: "signed-out"; notice?: string }
  | { status: "password-change" }
  | { status: "signed-in"; me: OpsMe };

interface AuthValue {
  state: AuthState;
  requestCode: (identifier: string, password: string) => Promise<void>;
  verifyCode: (identifier: string, otp: string) => Promise<void>;
  changePassword: (current: string, next: string, confirm: string) => Promise<void>;
  signOut: () => Promise<void>;
  reload: () => Promise<void>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(() => (tokens.access ? { status: "loading" } : { status: "signed-out" }));

  const loadMe = useCallback(async () => {
    if (!tokens.access) {
      setState({ status: "signed-out" });
      return;
    }
    try {
      const me = await api.get<OpsMe>("/operations/me/");
      setState({ status: "signed-in", me });
    } catch (error) {
      const err = error as { code?: string; status?: number; details?: { error?: string } };
      if (err.status === 403 && (err.code === "password_change_required" || err.details?.error === "password_change_required")) {
        setState({ status: "password-change" });
        return;
      }
      tokens.clear();
      setState({ status: "signed-out", notice: (error as Error).message });
    }
  }, []);

  useEffect(() => {
    setSessionExpiredHandler(() => setState({ status: "signed-out", notice: "Your session has ended. Please sign in again." }));
    void loadMe();
    return () => setSessionExpiredHandler(null);
  }, [loadMe]);

  const value = useMemo<AuthValue>(
    () => ({
      state,
      requestCode: async (identifier, password) => {
        await api.post("/auth/otp/request/", { identifier, password });
      },
      verifyCode: async (identifier, otp) => {
        const result = await api.post<TokenResponse>("/auth/otp/verify/", { identifier, otp });
        tokens.set(result.access, result.refresh);
        if (result.must_change_password) {
          setState({ status: "password-change" });
          return;
        }
        await loadMe();
      },
      changePassword: async (current_password, new_password, confirm_password) => {
        const result = await api.post<TokenResponse>("/auth/change-password/", { current_password, new_password, confirm_password });
        tokens.set(result.access, result.refresh);
        await loadMe();
      },
      signOut: async () => {
        const refresh = tokens.refresh;
        try {
          if (refresh) await api.post("/auth/logout/", { refresh });
        } catch {
          /* the token may already be invalid; sign out locally regardless */
        }
        tokens.clear();
        setState({ status: "signed-out" });
      },
      reload: loadMe,
    }),
    [state, loadMe],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}

export function useMe(): OpsMe {
  const { state } = useAuth();
  if (state.status !== "signed-in") throw new Error("Not signed in");
  return state.me;
}
