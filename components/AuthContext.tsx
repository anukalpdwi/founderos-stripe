import React, { createContext, useContext, useState, useEffect, ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';

export interface UserData {
  id: string;
  name: string;
  email: string;
  picture?: string;
  avatar_url?: string;
}

interface AuthContextType {
  user: UserData | null;
  token: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  needsOnboarding: boolean;
  login: (user: UserData, token: string, needsOnboarding?: boolean) => void;
  logout: () => void;
  updateUser: (user: Partial<UserData>) => void;
  completeOnboarding: () => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);
const API_ORIGIN = (import.meta.env.VITE_API_URL || `${window.location.protocol}//${window.location.hostname}:8000`).replace(/\/$/, '');

export const useAuth = (): AuthContextType => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within AuthProvider');
  return ctx;
};

export const AuthProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserData | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [needsOnboarding, setNeedsOnboarding] = useState(false);

  const logout = () => {
    setUser(null);
    setToken(null);
    setNeedsOnboarding(false);
    localStorage.removeItem('auth_token');
    localStorage.removeItem('founderos_token');
    localStorage.removeItem('founderos_user');
    localStorage.removeItem('founderos_needs_onboarding');
  };

  useEffect(() => {
    const restoreSession = async () => {
      const savedToken = localStorage.getItem('auth_token');
      const savedUser = localStorage.getItem('founderos_user');

      if (savedToken && savedUser) {
        try {
          if (savedToken === 'browser-demo-session') {
            setUser(JSON.parse(savedUser));
            setToken(savedToken);
            setNeedsOnboarding(false);
            setIsLoading(false);
            return;
          }
          // Verify token validity with backend
          const res = await fetch(`${API_ORIGIN}/api/v1/auth/check`, {
            headers: { 'Authorization': `Bearer ${savedToken}` }
          });
          if (res.ok) {
            const data = await res.json();
            if (data.authenticated) {
              const parsed = JSON.parse(savedUser);
              setUser(parsed);
              setToken(savedToken);
              setNeedsOnboarding(data.needs_onboarding);
            } else {
              // Token invalid or expired
              logout();
            }
          } else {
            logout();
          }
        } catch (err) {
          // If server is temporarily unreachable, fallback to offline local storage
          try {
            const parsed = JSON.parse(savedUser);
            setUser(parsed);
            setToken(savedToken);
            const savedOnboarding = localStorage.getItem('founderos_needs_onboarding');
            setNeedsOnboarding(savedOnboarding === 'true');
          } catch {
            logout();
          }
        }
      }
      setIsLoading(false);
    };
    restoreSession();
  }, []);

  const login = (userData: UserData, authToken: string, onboardingNeeded?: boolean) => {
    setUser(userData);
    setToken(authToken);
    setNeedsOnboarding(onboardingNeeded ?? false);
    localStorage.setItem('auth_token', authToken);
    localStorage.setItem('founderos_token', authToken);
    localStorage.setItem('founderos_user', JSON.stringify(userData));
    localStorage.setItem('founderos_needs_onboarding', String(onboardingNeeded ?? false));
  };


  const updateUser = (partial: Partial<UserData>) => {
    setUser(prev => {
      if (!prev) return null;
      const updated = { ...prev, ...partial };
      localStorage.setItem('founderos_user', JSON.stringify(updated));
      return updated;
    });
  };

  const completeOnboarding = () => {
    setNeedsOnboarding(false);
    localStorage.setItem('founderos_needs_onboarding', 'false');
  };

  return (
    <AuthContext.Provider value={{
      user,
      token,
      isAuthenticated: !!token && !!user,
      isLoading,
      needsOnboarding,
      login,
      logout,
      updateUser,
      completeOnboarding,
    }}>
      {children}
    </AuthContext.Provider>
  );
};

export default AuthContext;
