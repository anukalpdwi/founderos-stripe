import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { motion, AnimatePresence } from 'framer-motion';
import {
  Home, Zap, Bot, BarChart3, Settings,
  Search, Bell, LogOut, ChevronLeft, ChevronRight,
  User as UserIcon, Command, Sparkles, LayoutDashboard,
  Menu, Cpu, Mail, Users, CreditCard, CircleDollarSign, Sun, Moon
} from 'lucide-react';
import { useAuth } from '../AuthContext';
import HomeScreen from './HomeScreen';
import WorkScreen from './WorkScreen';
import AgentsScreen from './AgentsScreen';
import InsightsScreen from './InsightsScreen';
import HeadlessScreen from './HeadlessScreen';
import OutreachScreen from './OutreachScreen';
import SettingsScreen from './SettingsScreen';
import CRMScreen from './CRMScreen';
import BillingScreen from './BillingScreen';
import CustomerRevenueScreen from './CustomerRevenueScreen';

const NAV_ITEMS = [
  { id: 'home',     label: 'Home',     icon: Home },
  { id: 'work',     label: 'Activity', icon: Zap },
  { id: 'agents',   label: 'Agents',   icon: Bot },
  { id: 'outreach', label: 'Outreach', icon: Mail },
  { id: 'crm',      label: 'People',   icon: Users },
  { id: 'revenue',  label: 'Sales & revenue', icon: CircleDollarSign },
  { id: 'insights', label: 'Insights', icon: BarChart3 },
  { id: 'billing',  label: 'Billing',  icon: CreditCard },
  { id: 'headless', label: 'Headless', icon: Cpu },
  { id: 'settings', label: 'Settings', icon: Settings },
] as const;

type ScreenId = typeof NAV_ITEMS[number]['id'];

interface AppShellProps {
  theme: 'dark' | 'light';
  toggleTheme: () => void;
}

const AppShell: React.FC<AppShellProps> = ({ theme, toggleTheme }) => {
  const [activeScreen, setActiveScreen] = useState<ScreenId>(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get('checkout_session_id')) return 'billing';
    if (params.get('stripe_connect') || params.get('customer_payment') || params.get('connect_onboarding')) return 'revenue';
    return 'home';
  });
  const [collapsed, setCollapsed] = useState(false);
  const navigate = useNavigate();
  const { user, token, logout } = useAuth();

  const handleLogout = () => { logout(); navigate('/'); };
  const userName = user?.name?.split(' ')[0] || 'Founder';

  // Global listener for Jarvis internal actions pushing views
  React.useEffect(() => {
    const handleNavigate = () => setActiveScreen('outreach');
    window.addEventListener('navigate-outreach', handleNavigate);
    return () => window.removeEventListener('navigate-outreach', handleNavigate);
  }, []);

  const renderScreen = () => {
    switch (activeScreen) {
      case 'home':     return <HomeScreen userName={userName} userId={user?.id || ''} onNavigate={(s: string) => setActiveScreen(s as ScreenId)} />;
      case 'work':     return <WorkScreen />;
      case 'agents':   return <AgentsScreen onNavigate={(s: string) => setActiveScreen(s as ScreenId)} />;
      case 'outreach': return <OutreachScreen />;
      case 'crm':      return <CRMScreen isDark={theme === 'dark'} userId={user?.id || ''} />;
      case 'revenue':  return <CustomerRevenueScreen />;
      case 'insights': return <InsightsScreen />;
      case 'billing':  return <BillingScreen />;
      case 'headless': return <HeadlessScreen />;
      case 'settings': return <SettingsScreen userId={user?.id || ''} theme={theme} />;
      default:         return <HomeScreen userName={userName} userId={user?.id || ''} onNavigate={(s: string) => setActiveScreen(s as ScreenId)} />;
    }
  };

  const sideW = collapsed ? 80 : 260;

  return (
    <div style={{ display: 'flex', height: '100vh', overflow: 'hidden', backgroundColor: 'hsl(var(--background))', color: 'hsl(var(--foreground))' }}>
      
      {/* ─── Ambient Background Glows (Premium Mesh) ─── */}
      <div className="bg-dot-pattern" style={{ position: 'fixed', inset: 0, zIndex: 0, opacity: 0.5 }} />
      <div style={{
          position: 'fixed', top: '-15%', left: '-5%', width: '50vw', height: '50vw',
          background: 'radial-gradient(circle, rgba(16,185,129,0.08) 0%, transparent 60%)',
          filter: 'blur(100px)', zIndex: 0, pointerEvents: 'none'
      }} />
      <div style={{
          position: 'fixed', bottom: '-15%', right: '-5%', width: '50vw', height: '50vw',
          background: 'radial-gradient(circle, rgba(6,182,212,0.06) 0%, transparent 60%)',
          filter: 'blur(100px)', zIndex: 0, pointerEvents: 'none'
      }} />

      {/* ═══════════════════════════════════════════════════
          SIDEBAR (Glass)
          ═══════════════════════════════════════════════════ */}
      <motion.aside
        animate={{ width: sideW }}
        transition={{ duration: 0.4, ease: [0.22, 1, 0.36, 1] }}
        className="glass-nav"
        style={{
          display: 'flex', flexDirection: 'column',
          zIndex: 50, position: 'relative',
        }}
      >
        {/* Header */}
        <div 
          onClick={() => {
            setActiveScreen('home');
            window.dispatchEvent(new CustomEvent('reset-home-dashboard'));
          }}
          title="Go to Home Dashboard"
          style={{
            height: 68, display: 'flex', alignItems: 'center', gap: 12,
            padding: '0 20px',
            borderBottom: '1px solid hsl(var(--border))',
            cursor: 'pointer',
          }}
        >
          <div style={{
            width: 36, height: 36, borderRadius: 10,
            background: 'hsl(var(--secondary))',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            flexShrink: 0,
            overflow: 'hidden',
            border: '1px solid hsl(var(--border))'
          }}>
            <img 
              src="/Founderos-logo-f.png" 
              alt="Logo" 
              style={{ width: '85%', height: '85%', objectFit: 'contain' }} 
            />
          </div>
          <AnimatePresence>
            {!collapsed && (
              <motion.div
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -10 }}
                style={{ fontWeight: 800, fontSize: 18, fontFamily: "'Plus Jakarta Sans', sans-serif", letterSpacing: '-0.03em' }}
              >
                <span style={{ color: 'hsl(var(--foreground))' }}>FounderOS</span>
                <span style={{ color: '#10B981', marginLeft: 2 }}>-AI</span>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* Nav */}
        <nav style={{ flex: 1, padding: '16px 12px', display: 'flex', flexDirection: 'column', gap: 4, overflowY: 'auto' }}>
          {NAV_ITEMS.map((item) => {
            const isActive = activeScreen === item.id;
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setActiveScreen(item.id);
                  if (item.id === 'home') {
                    window.dispatchEvent(new CustomEvent('reset-home-dashboard'));
                  }
                }}
                title={collapsed ? item.label : undefined}
                style={{
                  display: 'flex', alignItems: 'center', gap: 12,
                  width: '100%', padding: '10px 12px', borderRadius: 10,
                  fontSize: 13.5, fontWeight: isActive ? 600 : 500, cursor: 'pointer', border: 'none',
                  background: isActive ? 'hsl(var(--accent))' : 'transparent',
                  color: isActive ? 'hsl(var(--accent-foreground))' : 'hsl(var(--muted-foreground))',
                  transition: 'all 160ms cubic-bezier(0.25, 0.4, 0.25, 1)',
                  position: 'relative',
                  justifyContent: collapsed ? 'center' : 'flex-start',
                  minHeight: collapsed ? 44 : 'auto'
                }}
                onMouseEnter={(e) => {
                  if (!isActive) {
                    (e.currentTarget as HTMLElement).style.background = 'hsl(var(--secondary))';
                    (e.currentTarget as HTMLElement).style.color = 'hsl(var(--foreground))';
                  }
                }}
                onMouseLeave={(e) => {
                  if (!isActive) {
                    (e.currentTarget as HTMLElement).style.background = 'transparent';
                    (e.currentTarget as HTMLElement).style.color = 'hsl(var(--muted-foreground))';
                  }
                }}
              >
                {isActive && (
                  <motion.div
                    layoutId="active-pill"
                    style={{
                      position: 'absolute', left: 0, top: 8, bottom: 8, width: 3,
                      borderRadius: 4, background: 'hsl(var(--primary))',
                    }}
                  />
                )}
                <Icon size={collapsed ? 20 : 18} strokeWidth={isActive ? 2.3 : 1.9} />
                {!collapsed && <span style={{ fontFamily: "'Plus Jakarta Sans', sans-serif" }}>{item.label}</span>}
              </button>
            );
          })}
        </nav>

        {/* User */}
        <div style={{ padding: 14, borderTop: '1px solid hsl(var(--border))' }}>
           <div style={{ padding: 10, borderRadius: 12, background: 'hsl(var(--secondary))', border: '1px solid hsl(var(--border))', display: 'flex', alignItems: 'center', gap: 10, overflow: 'hidden', justifyContent: collapsed ? 'center' : 'flex-start' }}>
            <div style={{
              width: 32, height: 32, borderRadius: '50%',
              background: 'hsl(var(--muted))',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              flexShrink: 0,
            }}>
              {user?.picture ? (
                <img src={user.picture} alt="" style={{ width: '100%', height: '100%', borderRadius: '50%' }} />
              ) : (
                <UserIcon size={16} color="hsl(var(--muted-foreground))" />
              )}
            </div>
            {!collapsed && (
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13, fontWeight: 600, fontFamily: "'Plus Jakarta Sans', sans-serif", whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {user?.name || 'User'}
                </div>
                <div style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                  {user?.email}
                </div>
              </div>
            )}
            {!collapsed && (
              <button
                onClick={handleLogout}
                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'hsl(var(--muted-foreground))', padding: 4, opacity: 0.7 }}
                onMouseEnter={(e) => (e.currentTarget as HTMLElement).style.opacity = '1'}
                onMouseLeave={(e) => (e.currentTarget as HTMLElement).style.opacity = '0.7'}
              >
                <LogOut size={16} />
              </button>
            )}
          </div>
        </div>
      </motion.aside>

      {/* ═══════════════════════════════════════════════════
          MAIN
          ═══════════════════════════════════════════════════ */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0, position: 'relative', zIndex: 10 }}>
        
        {/* Header (Glass) */}
        <header className="glass-header" style={{
          height: 72, display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '0 32px', position: 'sticky', top: 0, zIndex: 40
        }}>
          {/* Breadcrumb / Layout Toggle */}
          <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
            <button onClick={() => setCollapsed(!collapsed)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'hsl(var(--muted-foreground))', transition: 'color 150ms' }}>
              <Menu size={20} />
            </button>
            <div style={{ width: 1, height: 24, backgroundColor: 'hsl(var(--border))' }} />
            
            {/* Breadcrumbs */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, fontFamily: "'JetBrains Mono', monospace", color: 'hsl(var(--muted-foreground))' }}>
              <span style={{ color: 'hsl(var(--foreground))' }}>founderos://</span>
              <span style={{ opacity: 0.5 }}>/</span>
              <span style={{ textTransform: 'lowercase', color: '#10B981' }}>{activeScreen}</span>
            </div>
            
            <div style={{ width: 1, height: 24, backgroundColor: 'hsl(var(--border))', marginLeft: 8 }} />

            {/* Search */}
            <div style={{ position: 'relative', width: 280 }}>
              <Search size={15} style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'hsl(var(--muted-foreground))' }} />
              <input 
                placeholder="Search resources..." 
                className="shadcn-input"
                style={{ paddingLeft: 36, height: 38, background: 'hsl(var(--secondary))', fontSize: 13, borderColor: 'hsl(var(--border))' }}
              />
              <div style={{ 
                position: 'absolute', right: 8, top: '50%', transform: 'translateY(-50%)', 
                fontSize: 10, fontWeight: 700, color: 'hsl(var(--muted-foreground))',
                background: 'hsl(var(--card))', padding: '2px 6px', borderRadius: 5, border: '1px solid hsl(var(--border))'
              }}>
                ⌘K
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
            <button
              onClick={toggleTheme}
              title={theme === 'light' ? 'Switch to Dark Mode' : 'Switch to Light Mode'}
              style={{
                background: 'hsl(var(--secondary))', border: '1px solid hsl(var(--border))', borderRadius: 9,
                width: 34, height: 34, display: 'flex', alignItems: 'center', justifyContent: 'center',
                cursor: 'pointer', color: 'hsl(var(--foreground))', transition: 'all 150ms'
              }}
            >
              {theme === 'light' ? <Moon size={16} /> : <Sun size={16} />}
            </button>
            <button style={{ 
              background: 'hsl(var(--secondary))', border: '1px solid hsl(var(--border))', borderRadius: 9,
              width: 34, height: 34, display: 'flex', alignItems: 'center', justifyContent: 'center',
              cursor: 'pointer', color: 'hsl(var(--muted-foreground))', 
              position: 'relative', transition: 'color 150ms' 
              }}
              onMouseEnter={(e) => (e.currentTarget as HTMLElement).style.color = 'hsl(var(--foreground))'}
              onMouseLeave={(e) => (e.currentTarget as HTMLElement).style.color = 'hsl(var(--muted-foreground))'}
            >
              <Bell size={16} />
              <div style={{ position: 'absolute', top: 6, right: 6, width: 7, height: 7, borderRadius: '50%', background: '#F43F5E' }} />
            </button>
          </div>
        </header>

        {/* Content */}
        <main style={{ flex: 1, overflowY: 'auto', padding: activeScreen === 'home' ? 0 : '32px 40px', display: 'flex', flexDirection: 'column' }} className="custom-scrollbar">
          {token === 'browser-demo-session' && <div role="status" style={{ padding: '10px 20px', background: '#2b2140', color: '#e9d5ff', fontSize: 13, borderBottom: '1px solid #6d4aa4' }}>Browser demo · Connect the backend to save work or use payment features.</div>}
          <div style={{ flex: 1, width: '100%', maxWidth: activeScreen === 'home' ? 'none' : 1280, margin: '0 auto', display: 'flex', flexDirection: 'column', height: '100%' }}>
            <div style={{ flex: 1, display: activeScreen === 'home' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <HomeScreen userName={userName} userId={user?.id || ''} onNavigate={(s: string) => setActiveScreen(s as ScreenId)} />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'work' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <WorkScreen />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'agents' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <AgentsScreen onNavigate={(s: string) => setActiveScreen(s as ScreenId)} />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'outreach' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <OutreachScreen />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'crm' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <CRMScreen isDark={theme === 'dark'} userId={user?.id || ''} />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'revenue' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <CustomerRevenueScreen />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'insights' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <InsightsScreen />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'billing' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <BillingScreen />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'headless' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <HeadlessScreen />
            </div>
            <div style={{ flex: 1, display: activeScreen === 'settings' ? 'flex' : 'none', flexDirection: 'column', height: '100%' }}>
              <SettingsScreen userId={user?.id || ''} theme={theme} />
            </div>
          </div>
        </main>
      </div>
    </div>
  );
};

export default AppShell;
