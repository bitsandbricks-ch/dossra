/**
 * Who is signed in. The session itself is an HttpOnly cookie the server sets; the browser never
 * sees the token. On start we ask /api/auth/me; any 401 later sends the person back to sign-in.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import * as api from './api';

interface AuthState {
  /** undefined while we ask the server, null when nobody is signed in. */
  user: api.Me | null | undefined;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<api.Me | null | undefined>(undefined);

  useEffect(() => {
    api.setUnauthorizedHandler(() => setUser(null));
    api.me().then(setUser, () => setUser(null));
    return () => api.setUnauthorizedHandler(null);
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    setUser(await api.login(email, password));
  }, []);

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      setUser(null);
    }
  }, []);

  const value = useMemo(() => ({ user, signIn, signOut }), [user, signIn, signOut]);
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

export const isAdmin = (u: api.Me | null | undefined) => u?.role === 'admin';
