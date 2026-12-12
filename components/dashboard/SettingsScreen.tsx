import React, { useState, useEffect } from 'react';
import { Mail, Twitter, Linkedin, ToggleLeft, ToggleRight, Loader2, Save, HelpCircle, AlertCircle, Plus, Trash2 } from 'lucide-react';

interface SettingsScreenProps {
  userId: string;
  theme: string;
}

const SettingsScreen: React.FC<SettingsScreenProps> = ({ userId }) => {
  const [activeTab, setActiveTab] = useState<'integrations' | 'brain' | 'preferences'>('integrations');
  const [loading, setLoading] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState('');
  const [statusType, setStatusType] = useState<'success' | 'error' | ''>('');

  // ---------------------------------------------------------------------------
  // INTEGRATIONS STATE
  // ---------------------------------------------------------------------------
  const [emailNotif, setEmailNotif] = useState(true);
  const [showCookieForm, setShowCookieForm] = useState(false);
  const [liAt, setLiAt] = useState('');
  const [jsessionId, setJsessionId] = useState('');
  const [integrations, setIntegrations] = useState([
    { id: 'gmail',    name: 'Gmail',     icon: Mail,       connected: false, detail: '' },
    { id: 'x',        name: 'X (Twitter)', icon: Twitter,  connected: false, detail: '' },
    { id: 'linkedin', name: 'LinkedIn',  icon: Linkedin,   connected: false, detail: '' },
  ]);

  // ---------------------------------------------------------------------------
  // COMPANY BRAIN STATE
  // ---------------------------------------------------------------------------
  const [profileName, setProfileName] = useState('');
  const [profileMission, setProfileMission] = useState('');
  const [profileVision, setProfileVision] = useState('');
  const [profileIndustry, setProfileIndustry] = useState('');
  
  interface ProductItem {
    name: string;
    description: string;
    pricing: string;
    value_prop: string;
  }
  const [products, setProducts] = useState<ProductItem[]>([]);
  
  const [brandVoiceTone, setBrandVoiceTone] = useState('professional');
  const [brandVoiceGuidelines, setBrandVoiceGuidelines] = useState('');
  const [brandVoiceForbidden, setBrandVoiceForbidden] = useState('');
  
  const [icpAudience, setIcpAudience] = useState('');
  const [icpSize, setIcpSize] = useState('');
  const [icpPainPoints, setIcpPainPoints] = useState('');

  // ---------------------------------------------------------------------------
  // EXECUTION PREFERENCES STATE
  // ---------------------------------------------------------------------------
  const [prefModel, setPrefModel] = useState('gemini-2-flash');
  const [prefReview, setPrefReview] = useState(true);
  const [prefTone, setPrefTone] = useState('professional');
  const [prefVerbosity, setPrefVerbosity] = useState('concise');
  const [prefTemp, setPrefTemp] = useState(0.2);

  // Load settings on mount
  useEffect(() => {
    const loadSettings = async () => {
      // 1. Integrations Status Check
      try {
        const response = await fetch(`http://${window.location.hostname}:8000/api/v1/accounts/platforms?user_id=${userId}`);
        const data = await response.json();
        const linkedinAcc = data.platforms?.find((p: any) => p.id === 'linkedin');
        if (linkedinAcc && linkedinAcc.connected) {
          setIntegrations(prev => prev.map(intg => 
            intg.id === 'linkedin' ? { ...intg, connected: true, detail: linkedinAcc.account_name || 'Connected (OAuth)' } : intg
          ));
        } else {
          // Check cookies fallback
          const cookieRes = await fetch(`http://${window.location.hostname}:8000/api/v1/linkedin/check-cookies`);
          const cookieData = await cookieRes.json();
          if (cookieData.connected) {
            setIntegrations(prev => prev.map(intg => 
              intg.id === 'linkedin' ? { ...intg, connected: true, detail: cookieData.name || 'Connected (Cookies)' } : intg
            ));
          }
        }
      } catch (err) {}
      
      try {
        const res = await fetch(`http://${window.location.hostname}:8000/api/v1/outreach/connection/status?user_id=${userId}&t=${Date.now()}`);
        const data = await res.json();
        if (data.connected) {
          setIntegrations(prev => prev.map(intg =>
            intg.id === 'gmail' ? { ...intg, connected: true, detail: data.gmail_address || '' } : intg
          ));
        }
      } catch (err) {}

      // 2. Load Company Brain
      try {
        const response = await fetch(`http://${window.location.hostname}:8000/api/v1/company-brain/?user_id=${userId}`);
        const result = await response.json();
        if (result.status === 'ok' && result.data) {
          const brain = result.data;
          
          if (brain.profile) {
            setProfileName(brain.profile.name || '');
            setProfileMission(brain.profile.mission || '');
            setProfileVision(brain.profile.vision || '');
            setProfileIndustry(brain.profile.industry || '');
          }
          
          if (brain.products && Array.isArray(brain.products)) {
            setProducts(brain.products);
          }
          
          if (brain.brand_voice) {
            setBrandVoiceTone(brain.brand_voice.tone || 'professional');
            setBrandVoiceGuidelines(Array.isArray(brain.brand_voice.style_guidelines) ? brain.brand_voice.style_guidelines.join('\n') : '');
            setBrandVoiceForbidden(Array.isArray(brain.brand_voice.forbidden_words) ? brain.brand_voice.forbidden_words.join(', ') : '');
          }
          
          if (brain.icps && Array.isArray(brain.icps) && brain.icps.length > 0) {
            const primaryIcp = brain.icps[0];
            setIcpAudience(primaryIcp.target_audience || '');
            setIcpSize(primaryIcp.company_size || '');
            setIcpPainPoints(Array.isArray(primaryIcp.pain_points) ? primaryIcp.pain_points.join('\n') : '');
          }
        }
      } catch (err) {}

      // 3. Load Preferences
      try {
        const response = await fetch(`http://${window.location.hostname}:8000/api/v1/preferences/?user_id=${userId}`);
        const result = await response.json();
        if (result.status === 'ok' && result.data && result.data.execution) {
          const exec = result.data.execution;
          setPrefModel(exec.preferred_model || 'gemini-2-flash');
          setPrefReview(exec.review_before_send !== false);
          setPrefTone(exec.tone || 'professional');
          setPrefVerbosity(exec.verbosity || 'concise');
          setPrefTemp(exec.temperature ?? 0.2);
        }
      } catch (err) {}
    };

    loadSettings();

    const handler = (event: MessageEvent) => {
      if (event.data?.type === 'connection-connected') {
        setIntegrations(prev => prev.map(intg =>
          intg.id === 'gmail' ? { ...intg, connected: true, detail: event.data.email || '' } : intg
        ));
      }
      if (event.data?.type === 'linkedin_oauth_success') {
        const name = event.data.profile?.name || 'LinkedIn User';
        const sub = event.data.profile?.sub || '';
        if (event.data.access_token && sub) {
          fetch(`http://${window.location.hostname}:8000/api/v1/accounts/linkedin`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              user_id: userId,
              linkedin_id: sub,
              name,
              profile_picture: event.data.profile?.picture || '',
              access_token: event.data.access_token,
              refresh_token: event.data.refresh_token || null,
              expires_at: event.data.expires_at || null,
              author_urn: `urn:li:person:${sub}`,
            }),
          }).catch(() => {});
        }
        setIntegrations(prev => prev.map(intg =>
          intg.id === 'linkedin' ? { ...intg, connected: true, detail: name } : intg
        ));
        showStatus(`LinkedIn connected as ${name}!`, 'success');
      }
      if (event.data?.type === 'linkedin_oauth_error') {
        showStatus(event.data.error || 'LinkedIn connection failed', 'error');
      }
    };
    window.addEventListener('message', handler);
    return () => window.removeEventListener('message', handler);
  }, [userId]);

  // Handle connects
  const handleConnect = async (id: string) => {
    if (id === 'linkedin') {
      setLoading('linkedin');
      setStatusMsg('');
      try {
        const res = await fetch(`http://${window.location.hostname}:8000/api/v1/accounts/linkedin/auth?user_id=${userId}`);
        const data = await res.json();
        if (data.success && data.auth_url) {
          const width = 600;
          const height = 700;
          const left = window.screenX + (window.outerWidth - width) / 2;
          const top = window.screenY + (window.outerHeight - height) / 2;
          window.open(data.auth_url, 'linkedin-oauth', `width=${width},height=${height},left=${left},top=${top},popup=yes`);
        } else {
          setShowCookieForm(true);
        }
      } catch (err) {
        setShowCookieForm(true);
      } finally {
        setLoading(null);
      }
    } else if (id === 'gmail') {
      setLoading('gmail');
      const authWindow = window.open('', 'gmail-auth', 'width=500,height=600,scrollbars=yes');
      try {
        const res = await fetch(`http://${window.location.hostname}:8000/api/v1/outreach/connection/auth-url?user_id=${userId}`);
        const data = await res.json();
        if (data.auth_url && authWindow) {
          authWindow.location.href = data.auth_url;
        } else if (authWindow) {
          authWindow.close();
        }
      } catch (err) {
        if (authWindow) authWindow.close();
        showStatus('Could not reach backend API', 'error');
      }
      setLoading(null);
    }
  };

  const handleSaveCookies = async () => {
    if (!liAt.trim() || !jsessionId.trim()) {
      showStatus('Both cookies are required', 'error');
      return;
    }
    
    setLoading('linkedin');
    showStatus('Validating cookies...', 'success');
    
    try {
      const response = await fetch(`http://${window.location.hostname}:8000/api/v1/linkedin/save-cookies`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ li_at: liAt, jsessionid: jsessionId })
      });
      const data = await response.json();
      
      if (data.success) {
        setIntegrations(prev => prev.map(intg => 
          intg.id === 'linkedin' ? { ...intg, connected: true } : intg
        ));
        showStatus(data.message, 'success');
        setShowCookieForm(false);
        setLiAt('');
        setJsessionId('');
      } else {
        showStatus(data.message, 'error');
      }
    } catch (err) {
      showStatus('Could not connect to backend', 'error');
    } finally {
      setLoading(null);
    }
  };

  const showStatus = (msg: string, type: 'success' | 'error') => {
    setStatusMsg(msg);
    setStatusType(type);
    setTimeout(() => {
      setStatusMsg('');
      setStatusType('');
    }, 4000);
  };

  // ---------------------------------------------------------------------------
  // SAVE COMPANY BRAIN
  // ---------------------------------------------------------------------------
  const handleSaveCompanyBrain = async () => {
    setLoading('brain');
    try {
      // 1. Profile
      await fetch(`http://${window.location.hostname}:8000/api/v1/company-brain/?user_id=${userId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          category: 'profile',
          data: {
            name: profileName,
            mission: profileMission,
            vision: profileVision,
            industry: profileIndustry
          }
        })
      });

      // 2. Products
      await fetch(`http://${window.location.hostname}:8000/api/v1/company-brain/?user_id=${userId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          category: 'products',
          data: products
        })
      });

      // 3. Brand Voice
      await fetch(`http://${window.location.hostname}:8000/api/v1/company-brain/?user_id=${userId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          category: 'brand_voice',
          data: {
            tone: brandVoiceTone,
            style_guidelines: brandVoiceGuidelines.split('\n').filter(g => g.trim() !== ''),
            forbidden_words: brandVoiceForbidden.split(',').map(w => w.trim()).filter(w => w !== '')
          }
        })
      });

      // 4. ICP
      await fetch(`http://${window.location.hostname}:8000/api/v1/company-brain/?user_id=${userId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          category: 'icps',
          data: [
            {
              target_audience: icpAudience,
              company_size: icpSize,
              pain_points: icpPainPoints.split('\n').filter(p => p.trim() !== ''),
              decision_makers: []
            }
          ]
        })
      });

      showStatus('Company Brain updated successfully!', 'success');
    } catch (err) {
      showStatus('Failed to update Company Brain', 'error');
    } finally {
      setLoading(null);
    }
  };

  // ---------------------------------------------------------------------------
  // SAVE EXECUTION PREFERENCES
  // ---------------------------------------------------------------------------
  const handleSavePreferences = async () => {
    setLoading('preferences');
    try {
      const response = await fetch(`http://${window.location.hostname}:8000/api/v1/preferences/?user_id=${userId}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          execution: {
            preferred_model: prefModel,
            review_before_send: prefReview,
            tone: prefTone,
            verbosity: prefVerbosity,
            temperature: parseFloat(prefTemp.toString())
          }
        })
      });
      const data = await response.json();
      if (data.status === 'saved') {
        showStatus('Preferences saved successfully!', 'success');
      } else {
        showStatus('Error saving preferences', 'error');
      }
    } catch (err) {
      showStatus('Failed to connect to backend', 'error');
    } finally {
      setLoading(null);
    }
  };

  // Product CRUD helper
  const addProduct = () => {
    setProducts([...products, { name: '', description: '', pricing: '', value_prop: '' }]);
  };

  const updateProduct = (index: number, field: keyof ProductItem, val: string) => {
    const updated = [...products];
    updated[index][field] = val;
    setProducts(updated);
  };

  const removeProduct = (index: number) => {
    setProducts(products.filter((_, i) => i !== index));
  };

  return (
    <div style={{ maxWidth: 850, margin: '0 auto', color: 'hsl(var(--foreground))', paddingBottom: 60 }}>
      {/* Page Title */}
      <div style={{ marginBottom: 28 }}>
        <h2 style={{ fontSize: 24, fontWeight: 700, marginBottom: 8, letterSpacing: '-0.02em' }}>Settings</h2>
        <p style={{ color: 'hsl(var(--muted-foreground))', fontSize: 14 }}>Manage your co-founder memory matrix, execution settings, and connected apps.</p>
      </div>

      {/* Dynamic Notifications Banner */}
      {statusMsg && (
        <div style={{
          display: 'flex', alignItems: 'center', gap: 10,
          padding: '12px 16px', borderRadius: 8, marginBottom: 24,
          backgroundColor: statusType === 'success' ? 'rgba(16, 185, 129, 0.1)' : 'rgba(239, 68, 68, 0.1)',
          border: `1px solid ${statusType === 'success' ? 'rgba(16, 185, 129, 0.2)' : 'rgba(239, 68, 68, 0.2)'}`,
          color: statusType === 'success' ? '#10B981' : '#EF4444',
          fontSize: 14, fontWeight: 500
        }}>
          {statusType === 'success' ? <Save size={16} /> : <AlertCircle size={16} />}
          <span>{statusMsg}</span>
        </div>
      )}

      {/* Tabs Row */}
      <div style={{
        display: 'flex', gap: 6,
        padding: 4, borderRadius: 10,
        backgroundColor: 'rgba(255,255,255,0.03)',
        border: '1px solid rgba(255,255,255,0.05)',
        marginBottom: 32
      }}>
        {(['integrations', 'brain', 'preferences'] as const).map((tab) => (
          <button
            key={tab}
            onClick={() => setActiveTab(tab)}
            style={{
              flex: 1, padding: '10px 16px', border: 'none', borderRadius: 8,
              fontSize: 13, fontWeight: 600, cursor: 'pointer',
              backgroundColor: activeTab === tab ? 'rgba(255,255,255,0.08)' : 'transparent',
              color: activeTab === tab ? '#10B981' : 'hsl(var(--muted-foreground))',
              transition: 'all 0.2s ease',
              boxShadow: activeTab === tab ? '0 1px 3px rgba(0,0,0,0.1)' : 'none'
            }}
          >
            {tab === 'integrations' && 'Connected Apps'}
            {tab === 'brain' && 'Company Brain'}
            {tab === 'preferences' && 'Execution Preferences'}
          </button>
        ))}
      </div>

      {/* =======================================================================
          TAB 1: INTEGRATIONS
          ======================================================================= */}
      {activeTab === 'integrations' && (
        <div>
          <h3 style={{ fontSize: 18, fontWeight: 600, marginBottom: 16 }}>Integrations</h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginBottom: 32 }}>
            {integrations.map((intg) => (
              <div key={intg.id} className="shadcn-card" style={{ padding: 16, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                  <div style={{ 
                    width: 32, height: 32, 
                    backgroundColor: intg.connected ? 'rgba(16,185,129,0.1)' : 'hsl(var(--muted))', 
                    color: intg.connected ? '#10B981' : 'inherit',
                    borderRadius: 6, display: 'flex', alignItems: 'center', justifyContent: 'center' 
                  }}>
                    <intg.icon size={16} />
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column' }}>
                      <span style={{ fontWeight: 500, fontSize: 14 }}>{intg.name}</span>
                      {intg.connected && <span style={{ fontSize: 11, color: '#10B981' }}>{intg.detail || 'Connected'}</span>}
                  </div>
                </div>
                
                <div style={{ display: 'flex', gap: 8 }}>
                  {intg.id === 'gmail' && !intg.connected && (
                    <button
                      onClick={async () => {
                        try {
                          const res = await fetch(`http://${window.location.hostname}:8000/api/v1/outreach/connection/status?user_id=${userId}&t=${Date.now()}`);
                          const data = await res.json();
                          if (data.connected) {
                            setIntegrations(prev => prev.map(i => i.id === 'gmail' ? { ...i, connected: true, detail: data.gmail_address } : i));
                            showStatus("Gmail Connected!", "success");
                          } else {
                            showStatus("Gmail Disconnected", "error");
                          }
                        } catch (e) {
                          showStatus("Failed to check connection", "error");
                        }
                      }}
                      className="shadcn-btn-secondary"
                      style={{ height: 32, fontSize: 11, padding: '0 10px' }}
                    >
                      Verify
                    </button>
                  )}
                  {intg.id === 'linkedin' && !intg.connected && (
                    <button
                      onClick={() => setShowCookieForm(!showCookieForm)}
                      className="shadcn-btn-secondary"
                      style={{ height: 32, fontSize: 11, padding: '0 10px' }}
                    >
                      {showCookieForm ? 'Hide Cookies' : 'Use Cookies'}
                    </button>
                  )}
                  <button 
                    onClick={() => handleConnect(intg.id)}
                    disabled={intg.connected || loading === intg.id}
                    className={intg.connected ? "shadcn-btn-secondary" : "shadcn-btn-primary"} 
                    style={{ height: 32, fontSize: 12, minWidth: 90 }}
                  >
                    {loading === intg.id ? (
                        <Loader2 className="animate-spin" size={14} />
                    ) : intg.connected ? (
                        'Connected'
                    ) : (
                        'Connect'
                    )}
                  </button>
                </div>
              </div>
            ))}
          </div>

          {/* LinkedIn Cookie Input Form */}
          {showCookieForm && (
            <div className="shadcn-card" style={{ padding: 20, marginBottom: 32, backgroundColor: 'rgba(255,255,255,0.01)' }}>
              <h4 style={{ fontSize: 15, fontWeight: 600, marginBottom: 12 }}>Connect LinkedIn</h4>
              <p style={{ fontSize: 13, color: 'hsl(var(--muted-foreground))', marginBottom: 16, lineHeight: 1.5 }}>
                To connect, paste your LinkedIn session cookies from Chrome:
              </p>
              
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12, marginBottom: 16 }}>
                <div>
                  <label style={{ fontSize: 12, fontWeight: 500, marginBottom: 4, display: 'block', color: 'hsl(var(--muted-foreground))' }}>li_at cookie</label>
                  <input
                    type="text"
                    value={liAt}
                    onChange={(e) => setLiAt(e.target.value)}
                    placeholder="Paste li_at value here..."
                    style={{
                      width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                      border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.2)',
                      color: 'hsl(var(--foreground))', fontFamily: 'monospace'
                    }}
                  />
                </div>
                <div>
                  <label style={{ fontSize: 12, fontWeight: 500, marginBottom: 4, display: 'block', color: 'hsl(var(--muted-foreground))' }}>JSESSIONID cookie</label>
                  <input
                    type="text"
                    value={jsessionId}
                    onChange={(e) => setJsessionId(e.target.value)}
                    placeholder="Paste JSESSIONID value here..."
                    style={{
                      width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                      border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.2)',
                      color: 'hsl(var(--foreground))', fontFamily: 'monospace'
                    }}
                  />
                </div>
              </div>
              
              <div style={{ display: 'flex', gap: 8 }}>
                <button
                  onClick={handleSaveCookies}
                  disabled={loading === 'linkedin'}
                  className="shadcn-btn-primary"
                  style={{ height: 36, fontSize: 13, minWidth: 120 }}
                >
                  {loading === 'linkedin' ? <Loader2 className="animate-spin" size={14} /> : 'Save & Connect'}
                </button>
                <button
                  onClick={() => { setShowCookieForm(false); }}
                  className="shadcn-btn-secondary"
                  style={{ height: 36, fontSize: 13 }}
                >
                  Cancel
                </button>
              </div>
            </div>
          )}

          <div className="shadcn-separator" style={{ margin: '24px 0' }} />

          <div>
            <h3 style={{ fontSize: 18, fontWeight: 600, marginBottom: 16 }}>Notifications</h3>
            <div style={{ display: 'flex', alignItems: 'center', justifycontent: 'space-between' }}>
              <div>
                <div style={{ fontWeight: 500, fontSize: 14 }}>Email Notifications</div>
                <div style={{ fontSize: 13, color: 'hsl(var(--muted-foreground))' }}>Receive daily summaries of co-founder activities</div>
              </div>
              <button onClick={() => setEmailNotif(!emailNotif)} style={{ background: 'none', border: 'none', cursor: 'pointer' }}>
                 {emailNotif ? <ToggleRight size={32} color="#10B981" /> : <ToggleLeft size={32} color="hsl(var(--muted-foreground))" />}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* =======================================================================
          TAB 2: COMPANY BRAIN
          ======================================================================= */}
      {activeTab === 'brain' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
          {/* Section: Profile */}
          <div className="shadcn-card" style={{ padding: 20 }}>
            <h4 style={{ fontSize: 16, fontWeight: 600, marginBottom: 16, color: '#10B981' }}>Company Profile</h4>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 16 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Company Name</label>
                <input
                  type="text"
                  value={profileName}
                  onChange={(e) => setProfileName(e.target.value)}
                  placeholder="e.g. FounderOS-AI"
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Industry</label>
                <input
                  type="text"
                  value={profileIndustry}
                  onChange={(e) => setProfileIndustry(e.target.value)}
                  placeholder="e.g. Artificial Intelligence, B2B SaaS"
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Mission</label>
                <textarea
                  rows={2}
                  value={profileMission}
                  onChange={(e) => setProfileMission(e.target.value)}
                  placeholder="What is your startup's core mission?"
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6, resize: 'vertical',
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Vision</label>
                <textarea
                  rows={2}
                  value={profileVision}
                  onChange={(e) => setProfileVision(e.target.value)}
                  placeholder="What is the long-term vision?"
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6, resize: 'vertical',
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>
            </div>
          </div>

          {/* Section: Products */}
          <div className="shadcn-card" style={{ padding: 20 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 16 }}>
              <h4 style={{ fontSize: 16, fontWeight: 600, color: '#10B981' }}>Products & Catalog</h4>
              <button 
                onClick={addProduct}
                className="shadcn-btn-secondary"
                style={{ height: 28, fontSize: 11, padding: '0 8px', display: 'flex', alignItems: 'center', gap: 4 }}
              >
                <Plus size={12} /> Add Product
              </button>
            </div>
            {products.length === 0 ? (
              <p style={{ fontSize: 13, color: 'hsl(var(--muted-foreground))', textAlign: 'center', padding: '16px 0' }}>
                No products declared. Click "Add Product" to declare your catalog.
              </p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {products.map((prod, idx) => (
                  <div key={idx} style={{ 
                    padding: 16, borderRadius: 8, 
                    backgroundColor: 'rgba(255,255,255,0.015)',
                    border: '1px solid rgba(255,255,255,0.04)',
                    position: 'relative'
                  }}>
                    <button 
                      onClick={() => removeProduct(idx)}
                      style={{
                        position: 'absolute', top: 12, right: 12,
                        background: 'none', border: 'none', cursor: 'pointer', color: '#EF4444'
                      }}
                    >
                      <Trash2 size={14} />
                    </button>
                    
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 12 }}>
                      <div>
                        <label style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 4 }}>Product Name</label>
                        <input
                          type="text"
                          value={prod.name}
                          onChange={(e) => updateProduct(idx, 'name', e.target.value)}
                          placeholder="e.g. Jarvis OS"
                          style={{
                            width: '100%', padding: '6px 10px', fontSize: 12, borderRadius: 6,
                            border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.1)'
                          }}
                        />
                      </div>
                      <div>
                        <label style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 4 }}>Pricing Model</label>
                        <input
                          type="text"
                          value={prod.pricing}
                          onChange={(e) => updateProduct(idx, 'pricing', e.target.value)}
                          placeholder="e.g. $99/mo subscription"
                          style={{
                            width: '100%', padding: '6px 10px', fontSize: 12, borderRadius: 6,
                            border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.1)'
                          }}
                        />
                      </div>
                    </div>
                    
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                      <div>
                        <label style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 4 }}>Description</label>
                        <input
                          type="text"
                          value={prod.description}
                          onChange={(e) => updateProduct(idx, 'description', e.target.value)}
                          placeholder="What does it do?"
                          style={{
                            width: '100%', padding: '6px 10px', fontSize: 12, borderRadius: 6,
                            border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.1)'
                          }}
                        />
                      </div>
                      <div>
                        <label style={{ fontSize: 11, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 4 }}>Value Proposition</label>
                        <input
                          type="text"
                          value={prod.value_prop}
                          onChange={(e) => updateProduct(idx, 'value_prop', e.target.value)}
                          placeholder="Why is it valuable?"
                          style={{
                            width: '100%', padding: '6px 10px', fontSize: 12, borderRadius: 6,
                            border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.1)'
                          }}
                        />
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Section: Brand Voice */}
          <div className="shadcn-card" style={{ padding: 20 }}>
            <h4 style={{ fontSize: 16, fontWeight: 600, marginBottom: 16, color: '#10B981' }}>Brand Voice & Guidelines</h4>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Tone of Voice</label>
                <input
                  type="text"
                  value={brandVoiceTone}
                  onChange={(e) => setBrandVoiceTone(e.target.value)}
                  placeholder="e.g. professional, confident, technical"
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>
              
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Style Guidelines (One rule per line)</label>
                <textarea
                  rows={3}
                  value={brandVoiceGuidelines}
                  onChange={(e) => setBrandVoiceGuidelines(e.target.value)}
                  placeholder="e.g. Mention Jarvis in the first paragraph of every email."
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6, resize: 'vertical',
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>

              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Forbidden Words (Comma-separated)</label>
                <input
                  type="text"
                  value={brandVoiceForbidden}
                  onChange={(e) => setBrandVoiceForbidden(e.target.value)}
                  placeholder="e.g. synergy, disrupt, leverage"
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>
            </div>
          </div>

          {/* Section: Target ICP */}
          <div className="shadcn-card" style={{ padding: 20 }}>
            <h4 style={{ fontSize: 16, fontWeight: 600, marginBottom: 16, color: '#10B981' }}>Target Ideal Customer Profile (ICP)</h4>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 16 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Target Audience</label>
                <input
                  type="text"
                  value={icpAudience}
                  onChange={(e) => setIcpAudience(e.target.value)}
                  placeholder="e.g. Healthcare SaaS startups"
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Company Size Range</label>
                <input
                  type="text"
                  value={icpSize}
                  onChange={(e) => setIcpSize(e.target.value)}
                  placeholder="e.g. 10 to 50 employees"
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                  }}
                />
              </div>
            </div>
            
            <div>
              <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Prospect Pain Points (One per line)</label>
              <textarea
                rows={3}
                value={icpPainPoints}
                onChange={(e) => setIcpPainPoints(e.target.value)}
                placeholder="e.g. Finding high-quality sales leads is manual and slow."
                style={{
                  width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6, resize: 'vertical',
                  border: '1px solid hsl(var(--border))', backgroundColor: 'rgba(0,0,0,0.15)', color: 'hsl(var(--foreground))'
                }}
              />
            </div>
          </div>

          {/* Save Button */}
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
            <button
              onClick={handleSaveCompanyBrain}
              disabled={loading === 'brain'}
              className="shadcn-btn-primary"
              style={{ display: 'flex', alignItems: 'center', gap: 8, height: 42, padding: '0 24px', fontSize: 14 }}
            >
              {loading === 'brain' ? (
                <Loader2 className="animate-spin" size={16} />
              ) : (
                <>
                  <Save size={16} /> Save Company Brain
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {/* =======================================================================
          TAB 3: EXECUTION PREFERENCES
          ======================================================================= */}
      {activeTab === 'preferences' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
          <div className="shadcn-card" style={{ padding: 20 }}>
            <h4 style={{ fontSize: 16, fontWeight: 600, marginBottom: 16, color: '#10B981' }}>Model & Run Routing</h4>
            
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 20 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Preferred AI Model</label>
                <select
                  value={prefModel}
                  onChange={(e) => setPrefModel(e.target.value)}
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'hsl(var(--background))', color: 'hsl(var(--foreground))',
                    cursor: 'pointer'
                  }}
                >
                  <option value="gemini-2-flash">Gemini 2.0 Flash (Fast & Cost-Optimized)</option>
                  <option value="claude-3-5-sonnet">Claude 3.5 Sonnet (Nuanced Outreach)</option>
                  <option value="groq-llama-70b">Groq Llama 3 70B (High Speed Logic)</option>
                  <option value="huggingface-llama">HuggingFace Llama 3.1 8B (Free Tier Fallback)</option>
                </select>
              </div>

              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Writing Style Tone</label>
                <select
                  value={prefTone}
                  onChange={(e) => setPrefTone(e.target.value)}
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'hsl(var(--background))', color: 'hsl(var(--foreground))',
                    cursor: 'pointer'
                  }}
                >
                  <option value="professional">Professional</option>
                  <option value="casual">Casual</option>
                  <option value="bold">Bold & Direct</option>
                  <option value="friendly">Warm & Friendly</option>
                  <option value="technical">Technical & Detail-oriented</option>
                </select>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 20 }}>
              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Writing Verbosity</label>
                <select
                  value={prefVerbosity}
                  onChange={(e) => setPrefVerbosity(e.target.value)}
                  style={{
                    width: '100%', padding: '8px 12px', fontSize: 13, borderRadius: 6,
                    border: '1px solid hsl(var(--border))', backgroundColor: 'hsl(var(--background))', color: 'hsl(var(--foreground))',
                    cursor: 'pointer'
                  }}
                >
                  <option value="concise">Concise (&lt; 100 words)</option>
                  <option value="detailed">Detailed (100 - 150 words)</option>
                  <option value="verbose">Verbose (Full Context)</option>
                </select>
              </div>

              <div>
                <label style={{ fontSize: 12, fontWeight: 500, color: 'hsl(var(--muted-foreground))', display: 'block', marginBottom: 6 }}>Temperature: {prefTemp}</label>
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  value={prefTemp}
                  onChange={(e) => setPrefTemp(parseFloat(e.target.value))}
                  style={{
                    width: '100%', marginTop: 8, cursor: 'pointer', accentColor: '#10B981'
                  }}
                />
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '16px 0', borderTop: '1px solid hsl(var(--border))' }}>
              <div>
                <div style={{ fontWeight: 500, fontSize: 14 }}>Review Before Sending</div>
                <div style={{ fontSize: 12, color: 'hsl(var(--muted-foreground))', marginTop: 2 }}>
                  Always queue emails in the review catalog before executing outreach.
                </div>
              </div>
              <button 
                onClick={() => setPrefReview(!prefReview)} 
                style={{ background: 'none', border: 'none', cursor: 'pointer' }}
              >
                {prefReview ? (
                  <ToggleRight size={32} color="#10B981" />
                ) : (
                  <ToggleLeft size={32} color="hsl(var(--muted-foreground))" />
                )}
              </button>
            </div>
          </div>

          {/* Save Button */}
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 8 }}>
            <button
              onClick={handleSavePreferences}
              disabled={loading === 'preferences'}
              className="shadcn-btn-primary"
              style={{ display: 'flex', alignItems: 'center', gap: 8, height: 42, padding: '0 24px', fontSize: 14 }}
            >
              {loading === 'preferences' ? (
                <Loader2 className="animate-spin" size={16} />
              ) : (
                <>
                  <Save size={16} /> Save Preferences
                </>
              )}
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

export default SettingsScreen;
