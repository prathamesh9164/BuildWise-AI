import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import {
  apiClient,
  setAuthTokens,
  setSessionExpiredHandler,
} from "../services/apiClient";
import type { AuthUser, LoginRequest } from "../types/api";

interface AuthContextValue {
  user: AuthUser | null;
  isLoading: boolean;
  isAuthenticated: boolean;
  login: (payload: LoginRequest) => Promise<void>;
  logout: () => Promise<void>;
  hasPermission: (permission: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({
  children,
  initialUser = null,
  skipInitialRefresh = false,
}: {
  children: ReactNode;
  initialUser?: AuthUser | null;
  skipInitialRefresh?: boolean;
}) {
  const [user, setUser] = useState<AuthUser | null>(initialUser);
  const [isLoading, setIsLoading] = useState(!skipInitialRefresh && initialUser === null);

  useEffect(() => {
    setSessionExpiredHandler(() => {
      setUser(null);
      setAuthTokens(null, null);
    });
    return () => setSessionExpiredHandler(null);
  }, []);

  useEffect(() => {
    if (skipInitialRefresh || initialUser !== null) return;
    let active = true;
    apiClient
      .refreshSession()
      .then((res) => {
        if (!active) return;
        setAuthTokens(res.access_token, res.csrf_token);
        setUser(res.user);
      })
      .catch(() => {
        if (!active) return;
        setAuthTokens(null, null);
        setUser(null);
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [initialUser, skipInitialRefresh]);

  const login = useCallback(async (payload: LoginRequest) => {
    const res = await apiClient.login(payload);
    setAuthTokens(res.access_token, res.csrf_token);
    setUser(res.user);
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiClient.logout();
    } finally {
      setAuthTokens(null, null);
      setUser(null);
    }
  }, []);

  const hasPermission = useCallback(
    (permission: string) => Boolean(user?.permissions.includes(permission)),
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoading,
        isAuthenticated: user !== null,
        login,
        logout,
        hasPermission,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
