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

const API_ORIGIN = (import.meta.env.VITE_API_URL || `${window.location.protocol}//${window.location.hostname}:8000`).replace(/\/$/, '');

const AuthPage: React.FC<AuthPageProps> = ({ isDark }) => {
  const [mode, setMode] = useState<'demo' | 'login' | 'signup'>('demo');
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
        ? `${API_ORIGIN}/api/v1/auth/login`
        : `${API_ORIGIN}/api/v1/auth/signup`;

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

  const handleDemo = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_ORIGIN}/api/v1/auth/demo`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Demo access is unavailable');
      login(data.user, data.access_token, false);
      navigate('/dashboard', { replace: true });
    } catch (err: any) {
      setError(err.message || 'Could not open demo');
    } finally {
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
            {mode === 'demo' ? 'Enter your email to explore the demo' : mode === 'login' ? 'Sign in to your account' : 'Create your account'}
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
            {(['demo', 'login', 'signup'] as const).map((tab) => (
              <button
                key={tab}
                onClick={() => { setMode(tab); setError(null); }}
                className={`flex-1 py-2.5 px-4 rounded-lg font-medium transition-all ${mode === tab
                  ? 'bg-gradient-to-r from-emerald-500 to-cyan-500 text-white shadow-lg'
                  : `${colors.textSec} hover:text-white`
                  }`}
              >
                {tab === 'demo' ? 'Demo' : tab === 'login' ? 'Sign In' : 'Sign Up'}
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
          <form onSubmit={mode === 'demo' ? handleDemo : handleSubmit} className="space-y-4">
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
            {mode !== 'demo' && <div>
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
            </div>}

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
                  {mode === 'demo' ? 'Open demo' : mode === 'login' ? 'Sign In' : 'Create Account'}
                  <ArrowRight className="w-5 h-5" />
                </>
              )}
            </button>
          </form>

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
