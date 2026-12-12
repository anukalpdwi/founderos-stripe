import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowRight, Check, CircleDollarSign, CreditCard, ExternalLink, Plus, RefreshCw, ShieldCheck, Sparkles } from 'lucide-react';
import { useAuth } from '../AuthContext';

const API_ORIGIN = ((import.meta as any).env?.VITE_API_URL || `${window.location.protocol}//${window.location.hostname}:8000`).replace(/\/$/, '');
const API = `${API_ORIGIN}/api/v1/customer-revenue`;
type Stage = 'prospect' | 'contacted' | 'interested' | 'proposal' | 'payment_pending' | 'won' | 'lost';
type Deal = {
  id: string; company: string; contact_name: string; contact_email: string; service: string;
  stage: Stage; notes: string; amount_cents: number; currency: string; offer_text: string;
  offer_version: number; approved_version: number | null; payment_method: string;
  payment_url: string; paid_at: string | null; created_at: string; updated_at: string;
};
type Task = { id: string; deal_id: string; title: string; completed_at: string | null };
type Prospect = { id: string; name: string; company: string; notes: string };
type Board = { deals: Deal[]; connected_account: string | null; pipeline_cents: number; collected_cents: number; onboarding_tasks: Task[] };
type ConnectStatus = { connected: boolean; account_id: string; business_name: string; country: string; charges_enabled: boolean; payouts_enabled: boolean; details_submitted: boolean; currently_due: string[]; past_due: string[]; disabled_reason: string; checkout_ready: boolean; dashboard_url: string };

const STAGES: { id: Stage; label: string }[] = [
  { id: 'prospect', label: 'Prospect' }, { id: 'contacted', label: 'Contacted' },
  { id: 'interested', label: 'Interested' }, { id: 'proposal', label: 'Proposal' },
  { id: 'payment_pending', label: 'Payment pending' }, { id: 'won', label: 'Won' }, { id: 'lost', label: 'Lost' },
];
const money = (cents: number, currency = 'usd') => new Intl.NumberFormat('en-US', { style: 'currency', currency: currency.toUpperCase(), maximumFractionDigits: 0 }).format(cents / 100);
const card: React.CSSProperties = { background: 'hsl(var(--card))', border: '1px solid hsl(var(--border))', borderRadius: 16 };
const muted: React.CSSProperties = { color: 'hsl(var(--muted-foreground))' };
const input: React.CSSProperties = { width: '100%', padding: '11px 12px', borderRadius: 9, border: '1px solid hsl(var(--border))', background: 'hsl(var(--background))', color: 'hsl(var(--foreground))', outline: 'none' };
const primary: React.CSSProperties = { border: 0, borderRadius: 9, padding: '10px 14px', background: '#8b5cf6', color: 'white', cursor: 'pointer', fontWeight: 700 };
const secondary: React.CSSProperties = { border: '1px solid hsl(var(--border))', borderRadius: 9, padding: '9px 13px', background: 'hsl(var(--card))', color: 'hsl(var(--foreground))', cursor: 'pointer', fontWeight: 600 };

const CustomerRevenueScreen: React.FC = () => {
  const { token } = useAuth();
  const [board, setBoard] = useState<Board | null>(null);
  const [connectStatus, setConnectStatus] = useState<ConnectStatus | null>(null);
  const [businessProfile, setBusinessProfile] = useState({ name: '', product_description: '', website_url: '' });
  const [showProfileEditor, setShowProfileEditor] = useState(false);
  const [prospects, setProspects] = useState<Prospect[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [filter, setFilter] = useState<Stage | 'all'>('all');
  const [newDeal, setNewDeal] = useState({ company: '', contact_name: '', contact_email: '', service: '', notes: '', prospect_id: '' });
  const [offer, setOffer] = useState({ description: '', amount: '', currency: 'usd' });

  const request = useCallback(async (path: string, method = 'GET', body?: unknown) => {
    const res = await fetch(`${API}${path}`, {
      method,
      headers: { Authorization: `Bearer ${token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || 'Request failed');
    return data;
  }, [token]);

  const refresh = useCallback(async () => {
    if (!token) return;
    try {
      const nextBoard: Board = await request('/deals');
      setBoard(nextBoard);
      if (nextBoard.connected_account) {
        const status: ConnectStatus = await request('/connect/status');
        setConnectStatus(status);
        setBusinessProfile(current => ({ ...current, name: status.business_name || current.name }));
      } else setConnectStatus(null);
    } catch (cause) { setError((cause as Error).message); }
  }, [request, token]);
  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => { if (showAdd && token) request('/prospects').then(data => setProspects(data.prospects || [])).catch(() => setProspects([])); }, [showAdd, token, request]);

  const deal = useMemo(() => board?.deals.find(d => d.id === selected) || null, [board, selected]);
  const filtered = useMemo(() => (board?.deals || []).filter(d => filter === 'all' || d.stage === filter), [board, filter]);
  const run = async (action: () => Promise<void>, success: string) => {
    setBusy(true); setError(''); setNotice('');
    try { await action(); await refresh(); setNotice(success); }
    catch (cause) { setError((cause as Error).message); window.scrollTo({ top: 0, behavior: 'smooth' }); }
    finally { setBusy(false); }
  };
  const connect = () => run(async () => { const result = await request('/connect/start'); window.location.href = result.url; }, 'Opening Stripe Connect');
  const continueSetup = () => run(async () => { const result = await request('/connect/onboarding-link', 'POST', {}); window.location.href = result.url; }, 'Opening Stripe setup');
  const saveBusiness = (event: React.FormEvent) => {
    event.preventDefault();
    run(async () => { await request('/connect/business-profile', 'PUT', businessProfile); }, 'Business profile saved to Stripe');
  };
  const submitDeal = (event: React.FormEvent) => {
    event.preventDefault();
    run(async () => {
      const created = await request('/deals', 'POST', { ...newDeal, prospect_id: newDeal.prospect_id || null });
      setSelected(created.id); setOffer({ description: `${created.service || 'Professional services'} for ${created.company}`, amount: '', currency: 'usd' });
      setShowAdd(false); setNewDeal({ company: '', contact_name: '', contact_email: '', service: '', notes: '', prospect_id: '' });
    }, 'Prospect added to pipeline');
  };
  const submitOffer = (event: React.FormEvent) => {
    event.preventDefault();
    if (!deal) return;
    run(async () => { await request(`/deals/${deal.id}/offer`, 'POST', { description: offer.description, amount_cents: Math.round(Number(offer.amount) * 100), currency: offer.currency }); }, 'Offer prepared for approval');
  };
  const requestPayment = (method: 'checkout' | 'invoice') => {
    if (!deal) return;
    run(async () => { await request(`/deals/${deal.id}/payment`, 'POST', { method }); }, `${method === 'checkout' ? 'Checkout link' : 'Invoice'} created on the connected business account`);
  };
  const stage = (id: Stage) => { if (deal) run(async () => { await request(`/deals/${deal.id}/stage`, 'POST', { stage: id }); }, 'Deal stage updated'); };

  return <div style={{ maxWidth: 1500, margin: '0 auto', color: 'hsl(var(--foreground))', paddingBottom: 48 }}>
    <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 20, flexWrap: 'wrap', marginBottom: 28 }}>
      <div><div style={{ color: '#a78bfa', fontSize: 12, fontWeight: 800, letterSpacing: 2, textTransform: 'uppercase', marginBottom: 9 }}>Sales workspace</div>
        <h1 style={{ fontSize: 32, fontWeight: 800, letterSpacing: '-0.04em', margin: 0 }}>From prospect to payment</h1>
        <p style={{ ...muted, marginTop: 8 }}>Move deals forward, approve commercial terms, and start onboarding after Stripe confirms payment.</p></div>
      <div style={{ display: 'flex', gap: 10 }}><button style={secondary} onClick={refresh} title="Refresh"><RefreshCw size={16} /></button>
        <button style={{ ...primary, display: 'flex', alignItems: 'center', gap: 8 }} onClick={() => setShowAdd(true)}><Plus size={17} /> Add deal</button></div>
    </div>

    {error && <div role="alert" style={{ border: '1px solid #ef444455', background: '#ef444414', color: '#fca5a5', borderRadius: 10, padding: 12, marginBottom: 16 }}>{error}</div>}
    {notice && <div role="status" style={{ border: '1px solid #10b98155', background: '#10b98114', color: '#6ee7b7', borderRadius: 10, padding: 12, marginBottom: 16 }}>{notice}</div>}

    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(210px,1fr))', gap: 14, marginBottom: 24 }}>
      <div style={{ ...card, padding: 20 }}><div style={{ ...muted, fontSize: 13 }}>Open pipeline</div><div style={{ fontSize: 30, fontWeight: 800, marginTop: 8 }}>{money(board?.pipeline_cents || 0)}</div><div style={{ ...muted, fontSize: 12, marginTop: 4 }}>Approved and proposed deal values</div></div>
      <div style={{ ...card, padding: 20 }}><div style={{ ...muted, fontSize: 13 }}>Collected revenue</div><div style={{ fontSize: 30, fontWeight: 800, marginTop: 8, color: '#34d399' }}>{money(board?.collected_cents || 0)}</div><div style={{ ...muted, fontSize: 12, marginTop: 4 }}>Only Stripe-confirmed payments</div></div>
      <div style={{ ...card, padding: 20 }}><div style={{ ...muted, fontSize: 13 }}>Active deals</div><div style={{ fontSize: 30, fontWeight: 800, marginTop: 8 }}>{board?.deals.filter(d => !['won', 'lost'].includes(d.stage)).length || 0}</div><div style={{ ...muted, fontSize: 12, marginTop: 4 }}>Across every pipeline stage</div></div>
      <div style={{ ...card, padding: 20 }}><div style={{ ...muted, fontSize: 13 }}>Client onboarding</div><div style={{ fontSize: 30, fontWeight: 800, marginTop: 8 }}>{board?.onboarding_tasks.filter(t => !t.completed_at).length || 0}</div><div style={{ ...muted, fontSize: 12, marginTop: 4 }}>Tasks awaiting action</div></div>
    </div>

    <section style={{ ...card, padding: 22, marginBottom: 24, background: 'linear-gradient(120deg,rgba(139,92,246,.16),hsl(var(--card)) 65%)' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 18, flexWrap: 'wrap' }}>
        <div style={{ display: 'flex', gap: 13, alignItems: 'center' }}><div style={{ width: 44, height: 44, borderRadius: 12, background: '#8b5cf633', display: 'grid', placeItems: 'center', color: '#c4b5fd' }}><CreditCard size={21} /></div>
          <div><div style={{ fontWeight: 800, fontSize: 16 }}>Stripe for client payments</div><div style={{ ...muted, fontSize: 13, marginTop: 4 }}>{board?.connected_account ? `${board.connected_account} · ${connectStatus?.country || 'Business'} account` : 'Connect your business to collect directly from clients.'}</div></div></div>
        {!board?.connected_account ? <button disabled={busy} onClick={connect} style={{ ...primary, display: 'flex', alignItems: 'center', gap: 8 }}>Connect Stripe <ArrowRight size={16} /></button> :
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}><button onClick={() => setShowProfileEditor(value => !value)} style={secondary}>{showProfileEditor ? 'Close editor' : 'Edit business details'}</button><span style={{ color: connectStatus?.checkout_ready ? '#6ee7b7' : '#fbbf24', display: 'flex', alignItems: 'center', gap: 7, fontSize: 13, fontWeight: 800 }}><ShieldCheck size={17} /> {connectStatus?.checkout_ready ? 'Ready to collect' : 'Setup required'}</span></div>}
      </div>
      {board?.connected_account && <div style={{ marginTop: 22, display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(180px,1fr))', gap: 10 }}>
        {[['01', 'Connect account', true], ['02', 'Business identity', !!connectStatus?.business_name], ['03', 'Payments enabled', !!connectStatus?.charges_enabled]].map(([num, label, done]) =>
          <div key={String(num)} style={{ padding: '12px 14px', borderRadius: 10, background: done ? '#10b98112' : '#f59e0b12', border: `1px solid ${done ? '#10b98136' : '#f59e0b36'}` }}><div style={{ fontSize: 11, color: done ? '#6ee7b7' : '#fbbf24', fontWeight: 800, letterSpacing: 1 }}>STEP {num} · {done ? 'COMPLETE' : 'ACTION NEEDED'}</div><div style={{ fontSize: 13, fontWeight: 700, marginTop: 5 }}>{label}</div></div>)}</div>}
      {board?.connected_account && (!connectStatus?.checkout_ready || showProfileEditor) && <div style={{ marginTop: 20, display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(100%,320px),1fr))', gap: 18 }}>
        <form onSubmit={saveBusiness} style={{ display: 'grid', gap: 10, padding: 18, background: '#0002', borderRadius: 12, border: '1px solid hsl(var(--border))' }}>
          <div><strong style={{ fontSize: 14 }}>Business profile</strong><p style={{ ...muted, fontSize: 12, lineHeight: 1.5, margin: '5px 0 0' }}>Enter the name your clients should see. This saves to your connected Stripe account when Stripe permits API updates.</p></div>
          <label style={{ fontSize: 12, fontWeight: 700 }}>Business name *<input required minLength={2} maxLength={100} style={{ ...input, marginTop: 6 }} placeholder="Your registered or trading name" value={businessProfile.name} onChange={e => setBusinessProfile({ ...businessProfile, name: e.target.value })} /></label>
          <label style={{ fontSize: 12, fontWeight: 700 }}>What you sell<input style={{ ...input, marginTop: 6 }} maxLength={500} placeholder="Services or products" value={businessProfile.product_description} onChange={e => setBusinessProfile({ ...businessProfile, product_description: e.target.value })} /></label>
          <label style={{ fontSize: 12, fontWeight: 700 }}>Website<input style={{ ...input, marginTop: 6 }} type="url" placeholder="https://yourbusiness.com" value={businessProfile.website_url} onChange={e => setBusinessProfile({ ...businessProfile, website_url: e.target.value })} /></label>
          <button disabled={busy} type="submit" style={primary}>{busy ? 'Saving…' : 'Save to Stripe'}</button>
        </form>
        {!connectStatus?.checkout_ready && <div style={{ padding: 18, borderRadius: 12, background: '#f59e0b0c', border: '1px solid #f59e0b30' }}><div style={{ fontWeight: 800, fontSize: 14, color: '#fbbf24' }}>Complete Stripe account setup</div>
          <p style={{ ...muted, fontSize: 13, lineHeight: 1.6 }}>Stripe controls identity checks and payment activation. Your account currently shows {connectStatus?.disabled_reason || 'an incomplete setup'}{connectStatus?.business_name ? '.' : ' and has no business name.'}</p>
          {!!connectStatus?.past_due.length && <p style={{ fontSize: 12, color: '#fbbf24' }}>Past due: {connectStatus.past_due.join(', ')}</p>}
          <p style={{ ...muted, fontSize: 12, lineHeight: 1.5 }}>In Stripe, select account <strong>{board.connected_account}</strong>, add the business details, and complete any required verification. Test accounts may still need these steps.</p>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}><button disabled={busy} onClick={continueSetup} style={{ ...primary, display: 'inline-flex', alignItems: 'center', gap: 8 }}>Complete setup in Stripe <ArrowRight size={15} /></button>
          <a href={connectStatus?.dashboard_url || 'https://dashboard.stripe.com/settings/account'} target="_blank" rel="noreferrer" style={{ ...secondary, display: 'inline-flex', alignItems: 'center', gap: 8, textDecoration: 'none' }}>Dashboard <ExternalLink size={15} /></a>
          <button onClick={refresh} style={secondary}>Check status</button></div>
        </div>}
      </div>}
    </section>

    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(100%,380px),1fr))', gap: 18, alignItems: 'start' }}>
      <section style={{ ...card, overflow: 'hidden' }}><div style={{ padding: '20px 20px 15px', borderBottom: '1px solid hsl(var(--border))' }}><h2 style={{ fontSize: 17, margin: 0 }}>Deal pipeline</h2>
        <div style={{ display: 'flex', gap: 7, overflowX: 'auto', paddingTop: 15 }}>{[{ id: 'all', label: 'All' }, ...STAGES].map(s => <button key={s.id} onClick={() => setFilter(s.id as Stage | 'all')} style={{ border: filter === s.id ? '1px solid #8b5cf6' : '1px solid hsl(var(--border))', background: filter === s.id ? '#8b5cf622' : 'transparent', color: filter === s.id ? '#c4b5fd' : 'hsl(var(--muted-foreground))', borderRadius: 999, padding: '6px 10px', whiteSpace: 'nowrap', cursor: 'pointer', fontSize: 12 }}>{s.label}</button>)}</div></div>
        <div style={{ maxHeight: 560, overflowY: 'auto' }}>{filtered.length ? filtered.map(d => <button key={d.id} onClick={() => { setSelected(d.id); setOffer({ description: d.offer_text || `${d.service || 'Professional services'} for ${d.company}`, amount: d.amount_cents ? String(d.amount_cents / 100) : '', currency: d.currency }); }} style={{ width: '100%', textAlign: 'left', padding: '17px 20px', border: 0, borderBottom: '1px solid hsl(var(--border))', background: selected === d.id ? '#8b5cf61a' : 'transparent', color: 'hsl(var(--foreground))', cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
          <div><div style={{ fontWeight: 700, fontSize: 14 }}>{d.company}</div><div style={{ ...muted, fontSize: 12, marginTop: 4 }}>{d.contact_name || d.contact_email || 'No contact'} · {d.service || 'Service to define'}</div></div>
          <div style={{ textAlign: 'right', flexShrink: 0 }}><div style={{ fontWeight: 700, fontSize: 13 }}>{d.amount_cents ? money(d.amount_cents, d.currency) : '—'}</div><div style={{ color: d.stage === 'won' ? '#34d399' : '#c4b5fd', fontSize: 11, marginTop: 4 }}>{STAGES.find(s => s.id === d.stage)?.label}</div></div>
        </button>) : <div style={{ padding: 42, textAlign: 'center', ...muted }}>No deals in this stage yet.</div>}</div></section>

      <section style={{ ...card, padding: 22, minHeight: 360 }}>{!deal ? <div style={{ textAlign: 'center', padding: '80px 25px' }}><Sparkles size={27} color="#a78bfa" /><h2 style={{ fontSize: 18 }}>Choose a deal</h2><p style={{ ...muted, fontSize: 14 }}>Review a prospect, prepare an offer, and collect payment from one place.</p></div> : <>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}><div><div style={{ ...muted, fontSize: 12, textTransform: 'uppercase', letterSpacing: 1 }}>Deal workspace</div><h2 style={{ fontSize: 21, margin: '5px 0 5px' }}>{deal.company}</h2><div style={{ ...muted, fontSize: 13 }}>{deal.contact_name} {deal.contact_email && `· ${deal.contact_email}`}</div></div><CircleDollarSign size={22} color="#a78bfa" /></div>
        <div style={{ marginTop: 22 }}><label style={{ ...muted, display: 'block', fontSize: 12, marginBottom: 7 }}>Stage</label><select value={deal.stage} disabled={busy || !!deal.payment_url} onChange={e => stage(e.target.value as Stage)} style={input}>{STAGES.filter(s => !['payment_pending', 'won'].includes(s.id) || s.id === deal.stage).map(s => <option value={s.id} key={s.id}>{s.label}</option>)}</select></div>
        {deal.notes && <p style={{ ...muted, fontSize: 13, lineHeight: 1.6, marginTop: 15 }}>{deal.notes}</p>}
        <div style={{ borderTop: '1px solid hsl(var(--border))', margin: '22px 0' }} />
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 13 }}><Sparkles size={16} color="#a78bfa" /><strong style={{ fontSize: 14 }}>Commercial offer</strong></div>
        {!deal.payment_url && <form onSubmit={submitOffer} style={{ display: 'grid', gap: 10 }}><textarea value={offer.description} onChange={e => setOffer({ ...offer, description: e.target.value })} placeholder="Describe the agreed service and deliverables" required rows={3} style={{ ...input, resize: 'vertical' }} />
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 105px', gap: 9 }}><input type="number" min="0.50" step="0.01" required value={offer.amount} onChange={e => setOffer({ ...offer, amount: e.target.value })} placeholder="Amount" style={input} /><select value={offer.currency} onChange={e => setOffer({ ...offer, currency: e.target.value })} style={input}><option value="usd">USD</option><option value="gbp">GBP</option></select></div>
          <button disabled={busy} type="submit" style={secondary}>{deal.offer_version ? 'Update offer' : 'Prepare offer'}</button></form>}
        {!!deal.offer_version && <div style={{ marginTop: 16, padding: 13, background: '#8b5cf611', border: '1px solid #8b5cf633', borderRadius: 10 }}><div style={{ fontSize: 13, fontWeight: 700 }}>{money(deal.amount_cents, deal.currency)} · {deal.approved_version === deal.offer_version ? 'Approved' : 'Approval needed'}</div><div style={{ ...muted, fontSize: 12, marginTop: 5 }}>{deal.offer_text}</div></div>}
        {!!deal.offer_version && !deal.payment_url && <div style={{ display: 'grid', gap: 9, marginTop: 14 }}>
          {deal.approved_version !== deal.offer_version ? <button disabled={busy} style={{ ...primary, display: 'flex', gap: 8, justifyContent: 'center', alignItems: 'center' }} onClick={() => run(async () => { await request(`/deals/${deal.id}/approve`, 'POST', {}); }, 'Offer approved')}><Check size={16} /> Approve exact offer</button> : <><div style={{ ...muted, fontSize: 12 }}>{connectStatus?.checkout_ready ? 'Create a payment request on your connected Stripe account.' : 'Complete Stripe setup above to enable payment requests.'}</div><div style={{ display: 'flex', gap: 9 }}><button disabled={busy || !connectStatus?.checkout_ready} style={{ ...primary, flex: 1, opacity: connectStatus?.checkout_ready ? 1 : .5 }} onClick={() => requestPayment('checkout')}>Checkout link</button><button disabled={busy || !connectStatus?.checkout_ready} style={{ ...secondary, flex: 1, opacity: connectStatus?.checkout_ready ? 1 : .5 }} onClick={() => requestPayment('invoice')}>Invoice</button></div></>}
        </div>}
        {deal.payment_url && <div style={{ marginTop: 16 }}><a href={deal.payment_url} target="_blank" rel="noreferrer" style={{ ...primary, display: 'inline-flex', gap: 8, alignItems: 'center', textDecoration: 'none' }}>Open {deal.payment_method === 'invoice' ? 'invoice' : 'Checkout'} <ExternalLink size={15} /></a><p style={{ ...muted, fontSize: 12 }}>Share this Stripe-hosted URL with your client. Revenue appears here after Stripe confirms payment.</p></div>}
        {deal.paid_at && <div style={{ color: '#6ee7b7', marginTop: 16, fontSize: 13, fontWeight: 700 }}>✓ Payment confirmed · onboarding started</div>}
      </>}</section>
    </div>

    {!!board?.onboarding_tasks.length && <section style={{ ...card, marginTop: 18, padding: 20 }}><h2 style={{ fontSize: 17, margin: '0 0 16px' }}>Customer onboarding</h2><div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(240px,1fr))', gap: 10 }}>{board.onboarding_tasks.map(task => <label key={task.id} style={{ border: '1px solid hsl(var(--border))', borderRadius: 10, padding: 12, display: 'flex', gap: 10, alignItems: 'center', fontSize: 13, cursor: 'pointer' }}><input type="checkbox" checked={!!task.completed_at} onChange={e => run(async () => { await request(`/tasks/${task.id}`, 'POST', { completed: e.target.checked }); }, 'Onboarding task updated')} /><span><strong>{board.deals.find(d => d.id === task.deal_id)?.company}</strong><br /><span style={muted}>{task.title}</span></span></label>)}</div></section>}

    {showAdd && <div role="dialog" aria-modal="true" aria-label="Add deal" style={{ position: 'fixed', inset: 0, zIndex: 100, background: '#000a', display: 'grid', placeItems: 'center', padding: 20 }} onClick={() => setShowAdd(false)}><form onClick={e => e.stopPropagation()} onSubmit={submitDeal} style={{ ...card, width: 'min(100%,500px)', padding: 24, display: 'grid', gap: 13, boxShadow: '0 30px 100px #0008' }}><h2 style={{ margin: 0, fontSize: 20 }}>Add a prospect deal</h2><p style={{ ...muted, fontSize: 13, margin: 0 }}>Capture the contact and service opportunity. Pricing can be prepared later.</p>
      {prospects.length > 0 && <select style={input} value={newDeal.prospect_id} onChange={e => { const p = prospects.find(item => item.id === e.target.value); setNewDeal({ ...newDeal, prospect_id: e.target.value, company: p?.company || '', contact_name: p?.name || '', notes: p?.notes || '' }); }}><option value="">New contact or select an existing prospect</option>{prospects.map(p => <option value={p.id} key={p.id}>{p.name} · {p.company}</option>)}</select>}
      <input style={input} placeholder="Company *" required value={newDeal.company} onChange={e => setNewDeal({ ...newDeal, company: e.target.value })} />
      <input style={input} placeholder="Contact name" value={newDeal.contact_name} onChange={e => setNewDeal({ ...newDeal, contact_name: e.target.value })} />
      <input style={input} type="email" placeholder="Contact email" value={newDeal.contact_email} onChange={e => setNewDeal({ ...newDeal, contact_email: e.target.value })} />
      <input style={input} placeholder="Service" value={newDeal.service} onChange={e => setNewDeal({ ...newDeal, service: e.target.value })} />
      <textarea style={input} placeholder="Notes" rows={3} value={newDeal.notes} onChange={e => setNewDeal({ ...newDeal, notes: e.target.value })} />
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 9 }}><button type="button" style={secondary} onClick={() => setShowAdd(false)}>Cancel</button><button disabled={busy} type="submit" style={primary}>Create deal</button></div>
    </form></div>}
  </div>;
};

export default CustomerRevenueScreen;
