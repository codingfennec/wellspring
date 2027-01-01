import { useCallback, useEffect, useState } from "react";
import { getMe, login as apiLogin, logout as apiLogout, type AuthUser } from "../api";

export type SessionState =
  | { phase: "loading" }
  | { phase: "anon" }
  | { phase: "authed"; user: AuthUser };

/**
 * Session state machine: probes `/api/auth/me` on mount, exposes sign-in /
 * sign-out, and re-probes when the server forgets the session (expired TTL,
 * rotated secret) so the SPA falls back to the login screen.
 */
export function useSession(): {
  state: SessionState;
  refresh: () => void;
  signIn: (username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
} {
  const [state, setState] = useState<SessionState>({ phase: "loading" });

  const refresh = useCallback(() => {
    getMe()
      .then((user) => setState(user ? { phase: "authed", user } : { phase: "anon" }))
      .catch(() => setState({ phase: "anon" }));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const signIn = useCallback(async (username: string, password: string) => {
    const user = await apiLogin(username, password);
    setState({ phase: "authed", user });
  }, []);

  const signOut = useCallback(async () => {
    await apiLogout();
    setState({ phase: "anon" });
  }, []);

  return { state, refresh, signIn, signOut };
}