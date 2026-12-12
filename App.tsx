import React, { useState, useEffect } from 'react';
import { Routes, Route, Navigate, useNavigate, useLocation } from 'react-router-dom';
import { Analytics } from "@vercel/analytics/react";
import { useAuth } from './components/AuthContext';
import Navbar from './components/Navbar';
import Hero from './components/Hero';
import Comparison from './components/Comparison';
import Agents from './components/Agents';
import Features from './components/Features';
import Stats from './components/Stats';
import Testimonials from './components/Testimonials';
import Pricing from './components/Pricing';
import Footer from './components/Footer';
import AuthPage from './components/AuthPage';
import AppShell from './components/dashboard/AppShell';
import Onboarding from './components/Onboarding';

// Protected route wrapper
const ProtectedRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { isAuthenticated, isLoading } = useAuth();
  
  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#09090b] text-white">
        Starting FounderOS...
      </div>
    );
  }
  
  if (!isAuthenticated) {
    return <Navigate to="/auth" replace />;
  }
  
  return <>{children}</>;
};

// Landing page component
const LandingPage: React.FC<{ theme: 'dark' | 'light' }> = ({ theme }) => {
  const navigate = useNavigate();
  const handleNavigate = (view: string) => {
    if (view.startsWith('#')) {
      const el = document.querySelector(view);
      el?.scrollIntoView({ behavior: 'smooth' });
    } else {
      navigate(`/${view === 'home' ? '' : view}`);
    }
  };

  return (
    <>
      <Navbar theme={theme} toggleTheme={() => {}} />
      <main>
        <Hero theme={theme} onNavigate={handleNavigate} />
        <Comparison onNavigate={handleNavigate} />
        <Agents />
        <Features />
        <Stats />
        <Testimonials />
        <Pricing onNavigate={handleNavigate} />
      </main>
      <Footer onNavigate={handleNavigate} />
    </>
  );
};

const App: React.FC = () => {
  const [theme, setTheme] = useState<'dark' | 'light'>('light');
  const { user, isAuthenticated, needsOnboarding } = useAuth();
  
  const toggleTheme = () => setTheme(prev => prev === 'dark' ? 'light' : 'dark');

  return (
    <div className={`min-h-screen relative selection:bg-indigo-500/20 selection:text-indigo-950 dark:selection:text-white transition-colors duration-300 ${theme === 'dark' ? 'dark' : ''}`}>
      <Routes>
        <Route path="/" element={<LandingPage theme={theme} />} />
        
        <Route path="/auth" element={
          isAuthenticated
            ? (needsOnboarding ? <Navigate to="/onboarding" replace /> : <Navigate to="/dashboard" replace />)
            : <AuthPage isDark={theme === 'dark'} />
        } />

        <Route path="/dashboard/*" element={
          <ProtectedRoute>
            <AppShell theme={theme} toggleTheme={toggleTheme} />
          </ProtectedRoute>
        } />
        
        <Route path="/onboarding" element={
          <ProtectedRoute>
            <Onboarding isDark={theme === 'dark'} userId={user?.id || ''} onComplete={() => {}} />
          </ProtectedRoute>
        } />

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      
      <Analytics />
    </div>
  );
};

export default App;
