import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { useNavigate } from 'react-router-dom';
import {
  User, Mail, LogOut, ArrowLeft, Shield, Bell,
  Palette, Globe, ChevronRight, Zap, Crown,
  Camera, Edit3, Check, X, Sun, Moon, Settings
} from 'lucide-react';
import { useAuth } from './AuthContext';

const UserProfile: React.FC<{ theme: 'dark' | 'light'; toggleTheme: () => void }> = ({ theme, toggleTheme }) => {
  const { user, logout, isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const [showLogoutConfirm, setShowLogoutConfirm] = useState(false);

  const isDark = theme === 'dark';

  if (!isAuthenticated || !user) {
    navigate('/auth');
    return null;
  }

  const handleLogout = () => {
    logout();
    navigate('/');
  };

  const userAvatar = user.picture || user.avatar_url;

  const colors = {
    bg: isDark ? 'bg-[#030305]' : 'bg-[#F2F4F7]',
    surface: isDark ? 'bg-[#0E0E12]/90' : 'bg-white/90',
    surfaceHover: isDark ? 'hover:bg-[#1A1A22]' : 'hover:bg-gray-50',
    border: isDark ? 'border-white/[0.08]' : 'border-black/[0.06]',
    text: isDark ? 'text-white' : 'text-slate-900',
    textMuted: isDark ? 'text-white/40' : 'text-slate-400',
    textSecondary: isDark ? 'text-white/60' : 'text-slate-500',
  };

  const settingSections = [
    {
      title: 'Account',
      items: [
        { icon: User, label: 'Edit Profile', desc: 'Update your name and bio', action: () => {} },
        { icon: Mail, label: 'Email Preferences', desc: 'Manage email notifications', action: () => {} },
        { icon: Shield, label: 'Security', desc: 'Password and 2FA settings', action: () => {} },
      ]
    },
    {
      title: 'Preferences',
      items: [
        { icon: Palette, label: 'Appearance', desc: isDark ? 'Dark Mode enabled' : 'Light Mode enabled', action: toggleTheme },
        { icon: Bell, label: 'Notifications', desc: 'Push and in-app alerts', action: () => {} },
        { icon: Globe, label: 'Language', desc: 'English (US)', action: () => {} },
      ]
    },
    {
      title: 'Subscription',
      items: [
        { icon: Crown, label: 'Current Plan', desc: 'Free Plan', action: () => navigate('/dashboard') },
        { icon: Zap, label: 'Upgrade', desc: 'Unlock all AI agents', action: () => navigate('/dashboard') },
      ]
    },
  ];

  return (
    <div className={`min-h-screen ${colors.bg} ${colors.text} font-sans`}>
      {/* Ambient Background */}
      <div className="fixed inset-0 pointer-events-none overflow-hidden">
        <div className={`absolute -top-[20%] -right-[10%] w-[800px] h-[800px] rounded-full blur-[120px] opacity-[0.06] ${isDark ? 'bg-emerald-500' : 'bg-emerald-300'}`} />
        <div className={`absolute bottom-[10%] -left-[10%] w-[600px] h-[600px] rounded-full blur-[100px] opacity-[0.04] ${isDark ? 'bg-blue-600' : 'bg-blue-300'}`} />
      </div>

      {/* Header */}
      <header className={`sticky top-0 z-30 backdrop-blur-xl border-b ${colors.border} ${isDark ? 'bg-[#030305]/80' : 'bg-[#F2F4F7]/80'}`}>
        <div className="max-w-4xl mx-auto px-6 py-4 flex items-center justify-between">
          <div className="flex items-center gap-4">
            <button
              onClick={() => navigate('/dashboard')}
              className={`p-2 rounded-xl transition-all ${colors.surfaceHover} ${colors.textSecondary} hover:text-emerald-500`}
            >
              <ArrowLeft className="w-5 h-5" />
            </button>
            <h1 className="text-xl font-bold tracking-tight">Profile</h1>
          </div>
          <button
            onClick={() => navigate('/dashboard')}
            className="px-4 py-2 rounded-xl text-sm font-semibold bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20 transition-all"
          >
            Dashboard
          </button>
        </div>
      </header>

      <main className="relative z-10 max-w-4xl mx-auto px-6 py-10 space-y-10">

        {/* Profile Card */}
        <motion.section
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          className={`rounded-[28px] border ${colors.border} ${colors.surface} backdrop-blur-2xl overflow-hidden`}
        >
          {/* Cover gradient */}
          <div className="h-36 bg-gradient-to-br from-emerald-500 via-emerald-600 to-cyan-500 relative">
            <div className="absolute inset-0 bg-[url('data:image/svg+xml,%3Csvg%20width%3D%2240%22%20height%3D%2240%22%20viewBox%3D%220%200%2040%2040%22%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%3E%3Cg%20fill%3D%22%23fff%22%20fill-opacity%3D%220.05%22%3E%3Cpath%20d%3D%22M0%200h20v20H0zM20%2020h20v20H20z%22%2F%3E%3C%2Fg%3E%3C%2Fsvg%3E')] opacity-50" />
          </div>

          <div className="px-8 pb-8 -mt-16 relative">
            {/* Avatar */}
            <div className="relative inline-block">
              <div className="w-28 h-28 rounded-[24px] p-[3px] bg-gradient-to-br from-emerald-400 to-cyan-400 shadow-2xl shadow-emerald-500/20">
                {userAvatar ? (
                  <img
                    src={userAvatar}
                    alt={user.name}
                    className={`w-full h-full rounded-[22px] object-cover border-4 ${isDark ? 'border-[#0E0E12]' : 'border-white'}`}
                    referrerPolicy="no-referrer"
                  />
                ) : (
                  <div className={`w-full h-full rounded-[22px] flex items-center justify-center text-3xl font-bold border-4 ${isDark ? 'border-[#0E0E12] bg-[#0E0E12]' : 'border-white bg-gray-100'}`}>
                    {user.name?.charAt(0)?.toUpperCase() || 'U'}
                  </div>
                )}
              </div>
              <button className="absolute -bottom-1 -right-1 w-9 h-9 rounded-full bg-emerald-500 text-white flex items-center justify-center shadow-lg hover:scale-110 transition-transform">
                <Camera className="w-4 h-4" />
              </button>
            </div>

            {/* Info */}
            <div className="mt-5 flex flex-col md:flex-row md:items-end justify-between gap-4">
              <div>
                <h2 className="text-2xl font-bold tracking-tight">{user.name || 'User'}</h2>
                <p className={`text-sm ${colors.textSecondary} mt-1 flex items-center gap-2`}>
                  <Mail className="w-4 h-4" />
                  {user.email}
                </p>
                <div className="flex items-center gap-2 mt-3">
                  <span className="px-3 py-1 rounded-full text-xs font-bold bg-emerald-500/10 text-emerald-500">
                    Free Plan
                  </span>
                  <span className={`px-3 py-1 rounded-full text-xs font-bold ${isDark ? 'bg-white/5 text-white/40' : 'bg-gray-100 text-gray-500'}`}>
                    Member since 2024
                  </span>
                </div>
              </div>
              <button className={`inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold border ${colors.border} ${colors.surface} ${colors.surfaceHover} transition-all`}>
                <Edit3 className="w-4 h-4" />
                Edit Profile
              </button>
            </div>
          </div>
        </motion.section>

        {/* Settings Sections */}
        {settingSections.map((section, si) => (
          <motion.section
            key={section.title}
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.1 * (si + 1) }}
          >
            <h3 className={`text-xs font-bold uppercase tracking-widest mb-4 px-1 ${colors.textMuted}`}>
              {section.title}
            </h3>
            <div className={`rounded-[20px] border ${colors.border} ${colors.surface} backdrop-blur-2xl overflow-hidden divide-y ${isDark ? 'divide-white/[0.06]' : 'divide-black/[0.04]'}`}>
              {section.items.map((item, idx) => (
                <button
                  key={item.label}
                  onClick={item.action}
                  className={`flex items-center justify-between w-full px-6 py-4 transition-all ${colors.surfaceHover} group`}
                >
                  <div className="flex items-center gap-4">
                    <div className={`w-10 h-10 rounded-xl flex items-center justify-center ${isDark ? 'bg-white/[0.05]' : 'bg-gray-50'} group-hover:bg-emerald-500/10 transition-colors`}>
                      <item.icon className={`w-5 h-5 ${colors.textSecondary} group-hover:text-emerald-500 transition-colors`} />
                    </div>
                    <div className="text-left">
                      <div className="text-sm font-semibold">{item.label}</div>
                      <div className={`text-xs ${colors.textMuted}`}>{item.desc}</div>
                    </div>
                  </div>
                  <ChevronRight className={`w-4 h-4 ${colors.textMuted} group-hover:text-emerald-500 transition-transform group-hover:translate-x-0.5`} />
                </button>
              ))}
            </div>
          </motion.section>
        ))}

        {/* Danger Zone */}
        <motion.section
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.4 }}
        >
          <h3 className={`text-xs font-bold uppercase tracking-widest mb-4 px-1 text-rose-500/60`}>
            Danger Zone
          </h3>
          <div className={`rounded-[20px] border border-rose-500/10 ${colors.surface} backdrop-blur-2xl overflow-hidden`}>
            {!showLogoutConfirm ? (
              <button
                onClick={() => setShowLogoutConfirm(true)}
                className="flex items-center gap-4 w-full px-6 py-4 group hover:bg-rose-500/5 transition-all"
              >
                <div className="w-10 h-10 rounded-xl flex items-center justify-center bg-rose-500/5 group-hover:bg-rose-500/10 transition-colors">
                  <LogOut className="w-5 h-5 text-rose-500" />
                </div>
                <div className="text-left">
                  <div className="text-sm font-semibold text-rose-500">Log Out</div>
                  <div className={`text-xs ${colors.textMuted}`}>Sign out of your account</div>
                </div>
              </button>
            ) : (
              <div className="px-6 py-5 space-y-4">
                <p className="text-sm font-medium">Are you sure you want to log out?</p>
                <div className="flex gap-3">
                  <button
                    onClick={() => setShowLogoutConfirm(false)}
                    className={`flex-1 px-4 py-2.5 rounded-xl text-sm font-semibold border ${colors.border} ${colors.surfaceHover} transition-all`}
                  >
                    Cancel
                  </button>
                  <button
                    onClick={handleLogout}
                    className="flex-1 px-4 py-2.5 rounded-xl text-sm font-bold bg-rose-500 text-white hover:bg-rose-600 transition-all flex items-center justify-center gap-2"
                  >
                    <LogOut className="w-4 h-4" />
                    Log Out
                  </button>
                </div>
              </div>
            )}
          </div>
        </motion.section>

      </main>
    </div>
  );
};

export default UserProfile;
