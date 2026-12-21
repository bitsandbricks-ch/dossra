/**
 * Who is signed in. The session itself is an HttpOnly cookie the server sets; the browser never
 * sees the token. On start we ask /api/auth/me; any 401 later sends the person back to sign-in.
 *
 * The last answer of /me is kept in sessionStorage, so a page refresh draws the app at once instead of
 * a loading screen that is then swapped for the app (that swap looked like flicker). It is only for
 * drawing: the server checks every request, and a 401 clears it.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import * as api from './api';

interface AuthState {
  /** undefined while we ask the server, null when nobody is signed in. */
  user: api.Me | null | undefined;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  /** Ask /me again, e.g. after System › Funktionen changed what the rail shows. */
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

const CACHE_KEY = 'dossra.me';

function cachedUser(): api.Me | undefined {
  try {
    const raw = sessionStorage.getItem(CACHE_KEY);
    return raw ? (JSON.parse(raw) as api.Me) : undefined;
  } catch {
    return undefined;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUserState] = useState<api.Me | null | undefined>(cachedUser);

  const setUser = useCallback((u: api.Me | null) => {
    try {
      if (u) sessionStorage.setItem(CACHE_KEY, JSON.stringify(u));
      else sessionStorage.removeItem(CACHE_KEY);
    } catch {
      // private mode without storage: just no instant redraw
    }
    setUserState(u);
  }, []);

  useEffect(() => {
    api.setUnauthorizedHandler(() => setUser(null));
    api.me().then(setUser, () => setUser(null));
    return () => api.setUnauthorizedHandler(null);
  }, [setUser]);

  const signIn = useCallback(async (email: string, password: string) => {
    setUser(await api.login(email, password));
  }, [setUser]);

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
    }
  }, [setUser]);

  const refresh = useCallback(async () => {
    setUser(await api.me());
  }, [setUser]);

  const value = useMemo(() => ({ user, signIn, signOut, refresh }), [user, signIn, signOut, refresh]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth needs <AuthProvider>');
  return ctx;
}

/** The signed-in person. Only for pages inside the shell, where someone is always signed in. */
export function useMe(): api.Me {
  const { user } = useAuth();
  if (!user) throw new Error('useMe outside the signed-in shell');
  return user;
}

/** The signed-in person, or null outside <AuthProvider> (page tests) or when nobody is signed in. */
export function useOptionalUser(): api.Me | null {
  return useContext(AuthContext)?.user ?? null;
}

export const isAdmin = (u: api.Me | null | undefined) => u?.role === 'admin';

/** Ask /me again (after System › Funktionen changed). Does nothing outside <AuthProvider> (page tests). */
export function useRefreshMe(): () => Promise<void> {
  return useContext(AuthContext)?.refresh ?? noop;
}

const noop = async () => {};
