import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Mail, Lock, User, Eye, EyeOff, ArrowRight,
  Sparkles, Shield, Zap, Check
} from 'lucide-react';
import { useAuth } from './AuthContext';

interface AuthPageProps {
  isDark: boolean;
}

const AuthPage: React.FC<AuthPageProps> = ({ isDark }) => {
  const [mode, setMode] = useState<'login' | 'signup'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { login } = useAuth();
  const navigate = useNavigate();

  const colors = isDark
    ? {
      bg: 'bg-gray-950',
      surface: 'bg-white/5 backdrop-blur-xl',
      border: 'border-white/10',
      text: 'text-white',
      textSec: 'text-gray-400',
      input: 'bg-white/5 border-white/10 text-white placeholder:text-gray-500',
      inputFocus: 'focus:border-emerald-500 focus:ring-emerald-500/20',
    }
    : {
      bg: 'bg-gray-50',
      surface: 'bg-white/80 backdrop-blur-xl',
      border: 'border-gray-200',
      text: 'text-gray-900',
      textSec: 'text-gray-600',
      input: 'bg-white border-gray-200 text-gray-900 placeholder:text-gray-400',
      inputFocus: 'focus:border-emerald-500 focus:ring-emerald-500/20',
    };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError(null);

    try {
      const endpoint = mode === 'login'
        ? 'http://localhost:8000/api/v1/auth/login'
        : 'http://localhost:8000/api/v1/auth/signup';

      const body = mode === 'login'
        ? { email, password }
        : { email, password, name };

      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });

      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || 'Authentication failed');
      }

      // Login via context — pass onboarding flag
      login(data.user, data.access_token, data.needs_onboarding);

      // Navigate based on onboarding status
      if (data.needs_onboarding) {
        navigate('/onboarding', { replace: true });
      } else {
        navigate('/dashboard', { replace: true });
      }

    } catch (err: any) {
      setError(err.message || 'Something went wrong');
    } finally {
      setIsLoading(false);
    }
  };

  // Google Sign-In via OAuth2 Authorization Code flow (popup)
  const handleGoogleLogin = async () => {
    setIsLoading(true);
    setError(null);

    try {
      const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID;
      const redirectUri = window.location.origin + '/auth';
      const scope = 'openid email profile';
      const state = Math.random().toString(36).substring(2);

      const authUrl = 'https://accounts.google.com/o/oauth2/v2/auth?' +
        'client_id=' + encodeURIComponent(clientId) +
        '&redirect_uri=' + encodeURIComponent(redirectUri) +
        '&response_type=code' +
        '&scope=' + encodeURIComponent(scope) +
        '&state=' + state +
        '&access_type=offline' +
        '&prompt=consent';

      // Open popup
      const width = 500;
      const height = 600;
      const left = window.screenX + (window.outerWidth - width) / 2;
      const top = window.screenY + (window.outerHeight - height) / 2;
      const popup = window.open(
        authUrl,
        'google-auth',
        'width=' + width + ',height=' + height + ',left=' + left + ',top=' + top + ',scrollbars=yes'
      );

      if (!popup) {
        throw new Error('Popup blocked. Please allow popups for this site.');
      }

      // Poll for the redirect with auth code
      const pollTimer = setInterval(async () => {
        try {
          if (popup.closed) {
            clearInterval(pollTimer);
            setIsLoading(false);
            return;
          }
          const popupUrl = popup.location.href;
          if (popupUrl.startsWith(redirectUri)) {
            clearInterval(pollTimer);
            popup.close();

            const url = new URL(popupUrl);
            const code = url.searchParams.get('code');
            const returnedState = url.searchParams.get('state');
            const errorParam = url.searchParams.get('error');

            if (errorParam) {
              throw new Error('Google auth error: ' + errorParam);
            }
            if (!code || returnedState !== state) {
              throw new Error('Invalid auth response');
            }

            // Exchange auth code with backend
            const res = await fetch('http://localhost:8000/api/v1/auth/google', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ code: code, redirect_uri: redirectUri }),
            });

            const data = await res.json();
            if (!res.ok) {
              throw new Error(data.detail || 'Google authentication failed');
            }

            login(data.user, data.access_token, data.needs_onboarding);

            if (data.needs_onboarding) {
              navigate('/onboarding', { replace: true });
            } else {
              navigate('/dashboard', { replace: true });
            }
          }
        } catch (e: any) {
          // Cross-origin errors are expected until redirect completes
          if (e.name !== 'SecurityError' && e.name !== 'DOMException') {
            clearInterval(pollTimer);
            if (!popup.closed) popup.close();
            setError(e.message || 'Google sign-in failed');
            setIsLoading(false);
          }
        }
      }, 500);

    } catch (err: any) {
      setError(err.message || 'Failed to start Google Sign-In');
      setIsLoading(false);
    }
  };


  return (
    <div className={`min-h-screen ${colors.bg} flex items-center justify-center p-4`}>
      {/* Background Effects */}
      <div className="absolute inset-0 overflow-hidden pointer-events-none">
        <div className="absolute top-1/4 -left-20 w-96 h-96 bg-emerald-500/20 rounded-full blur-3xl" />
        <div className="absolute bottom-1/4 -right-20 w-96 h-96 bg-cyan-500/20 rounded-full blur-3xl" />
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[600px] h-[600px] bg-purple-500/10 rounded-full blur-3xl" />
      </div>

      {/* Main Container */}
      <div className="relative w-full max-w-md">
        {/* Logo & Branding */}
        <motion.div
          initial={{ opacity: 0, y: -20 }}
          animate={{ opacity: 1, y: 0 }}
          className="text-center mb-8"
        >
          <div className="inline-flex items-center justify-center w-16 h-16 rounded-2xl bg-gradient-to-br from-emerald-500 to-cyan-500 mb-4 shadow-lg shadow-emerald-500/25">
            <Sparkles className="w-8 h-8 text-white" />
          </div>
          <h1 className={`text-3xl font-bold ${colors.text} mb-2`}>
            Welcome to FounderOS
          </h1>
          <p className={colors.textSec}>
            {mode === 'login' ? 'Sign in to your account' : 'Create your free account'}
          </p>
        </motion.div>

        {/* Auth Card */}
        <motion.div
          initial={{ opacity: 0, scale: 0.95 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ delay: 0.1 }}
          className={`${colors.surface} ${colors.border} border rounded-3xl p-8 shadow-2xl`}
        >
          {/* Tab Switcher */}
          <div className={`flex rounded-xl ${isDark ? 'bg-white/5' : 'bg-gray-100'} p-1 mb-6`}>
            {(['login', 'signup'] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => { setMode(tab); setError(null); }}
                className={`flex-1 py-2.5 px-4 rounded-lg font-medium transition-all ${mode === tab
                  ? 'bg-gradient-to-r from-emerald-500 to-cyan-500 text-white shadow-lg'
                  : `${colors.textSec} hover:text-white`
                  }`}
              >
                {tab === 'login' ? 'Sign In' : 'Sign Up'}
              </button>
            ))}
          </div>

          {/* Error Message */}
          <AnimatePresence>
            {error && (
              <motion.div
                initial={{ opacity: 0, y: -10 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -10 }}
                className="mb-4 p-3 rounded-xl bg-red-500/10 border border-red-500/20 text-red-400 text-sm"
              >
                {error}
              </motion.div>
            )}
          </AnimatePresence>

          {/* Form */}
          <form onSubmit={handleSubmit} className="space-y-4">
            {/* Name Field (Signup only) */}
            <AnimatePresence>
              {mode === 'signup' && (
                <motion.div
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: 'auto' }}
                  exit={{ opacity: 0, height: 0 }}
                >
                  <label className={`block text-sm font-medium ${colors.textSec} mb-2`}>
                    Full Name
                  </label>
                  <div className="relative">
                    <User className={`absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 ${colors.textSec}`} />
                    <input
                      type="text"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      placeholder="John Doe"
                      className={`w-full pl-11 pr-4 py-3 rounded-xl border ${colors.input} ${colors.inputFocus} focus:ring-2 outline-none transition-all`}
                    />
                  </div>
                </motion.div>
              )}
            </AnimatePresence>

            {/* Email Field */}
            <div>
              <label className={`block text-sm font-medium ${colors.textSec} mb-2`}>
                Email Address
              </label>
              <div className="relative">
                <Mail className={`absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 ${colors.textSec}`} />
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  required
                  className={`w-full pl-11 pr-4 py-3 rounded-xl border ${colors.input} ${colors.inputFocus} focus:ring-2 outline-none transition-all`}
                />
              </div>
            </div>

            {/* Password Field */}
            <div>
              <label className={`block text-sm font-medium ${colors.textSec} mb-2`}>
                Password
              </label>
              <div className="relative">
                <Lock className={`absolute left-3 top-1/2 -translate-y-1/2 w-5 h-5 ${colors.textSec}`} />
                <input
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  required
                  minLength={6}
                  className={`w-full pl-11 pr-12 py-3 rounded-xl border ${colors.input} ${colors.inputFocus} focus:ring-2 outline-none transition-all`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className={`absolute right-3 top-1/2 -translate-y-1/2 ${colors.textSec} hover:text-white transition-colors`}
                >
                  {showPassword ? <EyeOff className="w-5 h-5" /> : <Eye className="w-5 h-5" />}
                </button>
              </div>
            </div>

            {/* Submit Button */}
            <button
              type="submit"
              disabled={isLoading}
              className="w-full py-3.5 rounded-xl font-semibold bg-gradient-to-r from-emerald-500 to-cyan-500 text-white shadow-lg shadow-emerald-500/25 hover:shadow-xl hover:shadow-emerald-500/30 hover:scale-[1.02] transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
            >
              {isLoading ? (
                <div className="w-5 h-5 border-2 border-white/30 border-t-white rounded-full animate-spin" />
              ) : (
                <>
                  {mode === 'login' ? 'Sign In' : 'Create Account'}
                  <ArrowRight className="w-5 h-5" />
                </>
              )}
            </button>
          </form>

          {/* Divider */}
          <div className="flex items-center gap-4 my-6">
            <div className={`flex-1 h-px ${isDark ? 'bg-white/10' : 'bg-gray-200'}`} />
            <span className={colors.textSec}>or</span>
            <div className={`flex-1 h-px ${isDark ? 'bg-white/10' : 'bg-gray-200'}`} />
          </div>

          {/* Google Sign In */}
          <div id="google-signin-btn" className="w-full">
            <button
              onClick={handleGoogleLogin}
              disabled={isLoading}
              className={`w-full py-3.5 rounded-xl font-medium border ${colors.border} ${colors.surface} hover:border-white/20 transition-all flex items-center justify-center gap-3 disabled:opacity-50`}
            >
              <svg className="w-5 h-5" viewBox="0 0 24 24">
                <path fill="currentColor" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
                <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
                <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" />
                <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
              </svg>
              <span className={colors.text}>Continue with Google</span>
            </button>
          </div>
        </motion.div>

        {/* Features (Signup only) */}
        <AnimatePresence>
          {mode === 'signup' && (
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: 20 }}
              transition={{ delay: 0.2 }}
              className="mt-8 grid grid-cols-3 gap-4"
            >
              {[
                { icon: Zap, label: 'AI-Powered' },
                { icon: Shield, label: 'Secure' },
                { icon: Sparkles, label: 'Automated' },
              ].map(({ icon: Icon, label }) => (
                <div
                  key={label}
                  className={`${colors.surface} ${colors.border} border rounded-xl p-3 text-center`}
                >
                  <Icon className="w-5 h-5 mx-auto mb-1 text-emerald-400" />
                  <span className={`text-xs ${colors.textSec}`}>{label}</span>
                </div>
              ))}
            </motion.div>
          )}
        </AnimatePresence>

        {/* Footer */}
        <p className={`text-center mt-6 text-sm ${colors.textSec}`}>
          By continuing, you agree to our{' '}
          <a href="#" className="text-emerald-400 hover:underline">Terms</a>
          {' '}and{' '}
          <a href="#" className="text-emerald-400 hover:underline">Privacy Policy</a>
        </p>
      </div>
    </div>
  );
};

export default AuthPage;
