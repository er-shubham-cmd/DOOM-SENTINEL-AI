import React, { createContext, useContext, useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError, api, getStoredToken, setStoredToken } from "@/services/api";
import type { AnalysisDetail, User } from "@/types";

interface WorkspaceState {
  code: string;
  language: string;
  filename: string;
  activeAnalysis: AnalysisDetail | null;
  suggestedCode: string;
  selectedLine: number | null;
}

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  sessionError: string | null;
  login: (identifier: string, password: string) => Promise<void>;
  register: (payload: {
    username: string;
    email: string;
    password: string;
    full_name?: string;
    store_source_code?: boolean;
  }) => Promise<void>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
  workspace: WorkspaceState;
  setWorkspace: React.Dispatch<React.SetStateAction<WorkspaceState>>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

const INITIAL_WORKSPACE: WorkspaceState = {
  code: `import sqlite3\n\ndef get_user(username):\n    conn = sqlite3.connect("app.db")\n    cur = conn.cursor()\n    query = f"SELECT * FROM users WHERE username = '{username}'"\n    cur.execute(query)\n    return cur.fetchone()\n`,
  language: "python",
  filename: "auth_service.py",
  activeAnalysis: null,
  suggestedCode: "",
  selectedLine: null,
};

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [sessionError, setSessionError] = useState<string | null>(null);
  const [workspace, setWorkspace] = useState<WorkspaceState>(INITIAL_WORKSPACE);

  const refreshUser = async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setSessionError(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setSessionError(null);
    try {
      const me = await api.me();
      setUser(me);
    } catch (err: any) {
      const status = err instanceof ApiError ? err.status : undefined;
      if (status === 401 || status === 403) {
        setStoredToken(null);
        setUser(null);
      } else {
        setSessionError(err?.message || "Unable to restore session right now.");
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void api.warmup();
    void refreshUser();
  }, []);

  const login = async (identifier: string, password: string) => {
    const res = await api.login({ identifier, password });
    setStoredToken(res.access_token);
    setSessionError(null);
    setWorkspace(INITIAL_WORKSPACE);
    queryClient.clear();
    setUser(res.user);
  };

  const register = async (payload: {
    username: string;
    email: string;
    password: string;
    full_name?: string;
    store_source_code?: boolean;
  }) => {
    const res = await api.register(payload);
    setStoredToken(res.access_token);
    setSessionError(null);
    setWorkspace(INITIAL_WORKSPACE);
    queryClient.clear();
    setUser(res.user);
  };

  const logout = async () => {
    try {
      await api.logout();
    } catch {
      // Clear local session regardless
    }
    setStoredToken(null);
    setSessionError(null);
    setUser(null);
    setWorkspace(INITIAL_WORKSPACE);
    queryClient.clear();
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        sessionError,
        login,
        register,
        logout,
        refreshUser,
        workspace,
        setWorkspace,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
