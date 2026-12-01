import { create } from "zustand";
import {
  getMe,
  login as loginApi,
  logout as logoutApi,
  setAccessToken,
} from "../lib/api";
import type { User } from "../types";

interface AuthState {
  /** Null until a session is confirmed (or confirmed absent). */
  user: User | null;
  /**
   * Access token, in memory ONLY. The session itself lives in the
   * HttpOnly `tc_access` / `tc_refresh` cookies; this copy is only
   * used for the Authorization header and is lost on reload.
   * Never write it to localStorage.
   */
  accessToken: string | null;
  /** True once hydrate() has run (successfully or not). */
  hydrated: boolean;
  setSession: (user: User, accessToken: string | null) => void;
  clearSession: () => void;
  /** Confirm the session from the cookie: GET /auth/me. Idempotent. */
  hydrate: () => Promise<void>;
  login: (email: string, password: string) => Promise<User>;
  logout: () => Promise<void>;
}

export const useAuthStore = create<AuthState>()((set, get) => ({
  user: null,
  accessToken: null,
  hydrated: false,

  setSession: (user, accessToken) => {
    setAccessToken(accessToken);
    set({ user, accessToken });
  },

  clearSession: () => {
    setAccessToken(null);
    set({ user: null, accessToken: null });
  },

  hydrate: async () => {
    if (get().hydrated) return;
    try {
      // The api layer already retried once via /auth/refresh on 401,
      // so a failure here simply means "not logged in".
      const user = await getMe();
      set({ user, hydrated: true });
    } catch {
      set({ user: null, hydrated: true });
    }
  },

  login: async (email, password) => {
    const { user, access_token } = await loginApi({ email, password });
    get().setSession(user, access_token);
    set({ hydrated: true });
    return user;
  },

  logout: async () => {
    try {
      await logoutApi();
    } catch {
      // Session already gone server-side; still clear locally.
    }
    get().clearSession();
  },
}));
