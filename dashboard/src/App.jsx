import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Ban,
  CheckCircle2,
  Download,
  Lock,
  Navigation,
  Play,
  Radio,
  ShieldCheck,
  ShieldOff,
  Siren,
  TriangleAlert,
} from 'lucide-react';
import MapView from './MapView.jsx';
import SignalCard from './SignalCard.jsx';

const SEVERITY_STYLE = {
  CRITICAL: 'bg-rose-500/20 text-rose-300 ring-1 ring-rose-500/40',
  HIGH: 'bg-orange-500/20 text-orange-300 ring-1 ring-orange-500/40',
  MEDIUM: 'bg-amber-500/20 text-amber-300 ring-1 ring-amber-500/40',
  INFO: 'bg-sky-500/15 text-sky-300 ring-1 ring-sky-500/30',
};

const SCENARIOS = [
  { id: 'normal', label: 'Normal Emergency', icon: Siren, tone: 'emerald' },
  { id: 'spoof', label: 'Spoof (Bad HMAC)', icon: ShieldOff, tone: 'rose' },
  { id: 'replay', label: 'Replay Attack', icon: TriangleAlert, tone: 'orange' },
  { id: 'stationary', label: 'Stationary Misuse', icon: Ban, tone: 'amber' },
  { id: 'no_dispatch', label: 'No Active Dispatch', icon: ShieldOff, tone: 'amber' },
  { id: 'multi_ambulance', label: 'Multi-Ambulance', icon: Activity, tone: 'sky' },
  { id: 'heading_away', label: 'Heading Away', icon: Navigation, tone: 'amber' },
];

export default function App() {
  const [state, setState] = useState({ junctions: [], ambulances: [] });
  const [events, setEvents] = useState([]);
  const [connected, setConnected] = useState(false);
  const [busyScenario, setBusyScenario] = useState(null);
  // Admin token lives only in memory — never persisted or hardcoded.
  const [adminToken, setAdminToken] = useState('');
  const [tokenInput, setTokenInput] = useState('');
  const [showTokenPrompt, setShowTokenPrompt] = useState(false);
  const [tokenError, setTokenError] = useState('');
  const pendingAction = useRef(null);

  const loadAudit = async () => {
    try {
      const res = await fetch('/api/audit?limit=50');
      const data = await res.json();
      setEvents(data.events || []);
    } catch {
      /* backend offline */
    }
  };

  useEffect(() => {
    fetch('/api/state')
      .then((r) => r.json())
      .then(setState)
      .catch(() => {});
    loadAudit();

    // Auto-reconnect: a backend restart must not strand the control room
    // until a manual page reload.
    let ws = null;
    let reconnectTimer = null;
    let disposed = false;
    const connect = () => {
      if (disposed) return;
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
      ws = new WebSocket(`${proto}://${window.location.host}/ws`);
      ws.onopen = () => {
        setConnected(true);
        fetch('/api/state')
          .then((r) => r.json())
          .then(setState)
          .catch(() => {});
        loadAudit();
      };
      ws.onclose = () => {
        setConnected(false);
        if (!disposed) reconnectTimer = setTimeout(connect, 2000);
      };
      ws.onerror = () => ws.close();
      ws.onmessage = (msg) => {
        const payload = JSON.parse(msg.data);
        if (payload.type === 'state') {
          setState(payload.data);
          if (payload.events && payload.events.length > 0) {
            setEvents((prev) => {
              const ids = new Set(prev.map((e) => e.id));
              const fresh = payload.events.filter((e) => e.id && !ids.has(e.id));
              return [...fresh, ...prev].slice(0, 60);
            });
          }
        }
      };
    };
    connect();
    return () => {
      disposed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws) ws.close();
    };
  }, []);

  const metrics = useMemo(() => {
    const preempts = state.junctions.reduce((s, j) => s + j.preemption_count, 0);
    const delaySaved = state.junctions.reduce((s, j) => s + j.estimated_delay_saved_s, 0);
    const blocked = events.filter((e) => ['CRITICAL', 'HIGH', 'MEDIUM'].includes(e.severity) && !e.event_type.startsWith('OPERATOR')).length;
    const activeAmb = state.ambulances.filter((a) => a.active_dispatch && !a.revoked).length;
    return { preempts, delaySaved: delaySaved.toFixed(0), blocked, activeAmb };
  }, [state, events]);

  // All operator mutations require the admin token; read endpoints stay open.
  const authorizedFetch = async (url, options, token) => {
    let res;
    try {
      res = await fetch(url, {
        ...options,
        headers: { ...(options.headers || {}), 'X-Admin-Token': token },
      });
    } catch {
      setTokenError('Network error — could not reach the backend.');
      return null;
    }
    if (res.status === 401 || res.status === 403) {
      setShowTokenPrompt(true);
      setTokenError('Admin token rejected (401/403). Re-enter the token and retry.');
      return null;
    }
    setTokenError('');
    return res;
  };

  // First mutating click with no token reveals the inline prompt and remembers the action.
  const runWithToken = (action) => {
    if (!adminToken) {
      pendingAction.current = action;
      setShowTokenPrompt(true);
      setTokenError('Enter the admin token to unlock operator controls.');
      return;
    }
    return action(adminToken);
  };

  const unlockToken = (event) => {
    event.preventDefault();
    const entered = tokenInput.trim();
    if (!entered) {
      setTokenError('Enter the admin token to continue.');
      return;
    }
    setAdminToken(entered);
    setTokenInput('');
    setShowTokenPrompt(false);
    setTokenError('');
    const action = pendingAction.current;
    pendingAction.current = null;
    if (action) action(entered);
  };

  const triggerScenario = async (id) => {
    setBusyScenario(id);
    try {
      await runWithToken((token) =>
        authorizedFetch(
          '/api/simulate',
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ scenario: id }),
          },
          token,
        ),
      );
    } finally {
      setTimeout(() => setBusyScenario(null), 600);
    }
  };

  const toggleAmbulance = (ambId, patch) =>
    runWithToken((token) =>
      authorizedFetch(
        `/api/ambulances/${ambId}`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(patch),
        },
        token,
      ),
    );

  const forceNormal = (junctionId) =>
    runWithToken((token) =>
      authorizedFetch(`/api/junctions/${junctionId}/force-normal`, { method: 'POST' }, token),
    );

  const resumeNormal = (junctionId) =>
    runWithToken((token) =>
      authorizedFetch(`/api/junctions/${junctionId}/resume`, { method: 'POST' }, token),
    );

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-emerald-500/20 text-emerald-400 ring-1 ring-emerald-500/40">
              <Radio className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">LifeLane Control Room</h1>
              <p className="text-xs text-slate-400">Audited 100 m Ambulance Signal Preemption &amp; Anti-Misuse Console</p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ${
                connected
                  ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30'
                  : 'bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/30'
              }`}
            >
              <span className={`h-2 w-2 rounded-full ${connected ? 'bg-emerald-400 animate-pulse' : 'bg-rose-400'}`} />
              {connected ? 'Live Telemetry' : 'Backend Offline'}
            </span>
            <a
              href="/api/audit/export.csv"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-500"
            >
              <Download className="h-3.5 w-3.5" />
              Export Audit CSV
            </a>
            <form onSubmit={unlockToken} className="flex items-center gap-1.5">
              <Lock className={`h-3.5 w-3.5 ${adminToken ? 'text-emerald-400' : 'text-amber-400'}`} />
              {showTokenPrompt ? (
                <>
                  <input
                    type="password"
                    autoFocus
                    aria-label="Admin token"
                    placeholder="Admin token"
                    value={tokenInput}
                    onChange={(e) => setTokenInput(e.target.value)}
                    className="w-36 rounded-lg border border-amber-500/50 bg-slate-900 px-2 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:outline-none focus:ring-1 focus:ring-amber-400"
                  />
                  <button
                    type="submit"
                    className="rounded-lg border border-amber-500/50 bg-amber-500/15 px-2.5 py-1.5 text-xs font-medium text-amber-200 hover:bg-amber-500/25"
                  >
                    Unlock
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  onClick={() => setShowTokenPrompt(true)}
                  className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 hover:border-slate-500"
                  title={adminToken ? 'Replace the in-memory admin token' : 'Set the admin token for operator controls'}
                >
                  {adminToken ? 'Admin token set' : 'Set admin token'}
                </button>
              )}
            </form>
          </div>

          {tokenError && (
            <p role="alert" className="w-full text-right text-xs font-medium text-rose-300">
              {tokenError}
            </p>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-5 px-4 py-5">
        {/* KPI strip */}
        <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <p className="text-xs text-slate-400">Authorized Preemptions</p>
            <p className="mt-1 text-2xl font-bold text-emerald-400">{metrics.preempts}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <p className="text-xs text-slate-400">Est. Signal Wait Saved</p>
            <p className="mt-1 text-2xl font-bold text-sky-400">{metrics.delaySaved}s</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <p className="text-xs text-slate-400">Anomalies / Misuse Blocked</p>
            <p className="mt-1 text-2xl font-bold text-rose-400">{metrics.blocked}</p>
          </div>
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
            <p className="text-xs text-slate-400">Active Dispatched Units</p>
            <p className="mt-1 text-2xl font-bold text-white">{metrics.activeAmb} / {state.ambulances.length}</p>
          </div>
        </section>

        {/* Demo Scenario Runner */}
        <section className="rounded-xl border border-slate-800 bg-slate-900/50 p-3.5">
          <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
            <Play className="h-3.5 w-3.5 text-emerald-400" />
            Interactive Test Scenarios (Simulated GPS + LoRa Beacons)
          </div>
          <div className="flex flex-wrap gap-2">
            {SCENARIOS.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => triggerScenario(id)}
                disabled={busyScenario === id}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 transition hover:border-emerald-400/60 hover:bg-slate-700 disabled:opacity-60"
              >
                <Icon className="h-3.5 w-3.5 text-emerald-400" />
                {label}
              </button>
            ))}
          </div>
        </section>

        {/* Map + Signal Cards */}
        <section className="grid gap-5 lg:grid-cols-12">
          <div className="lg:col-span-7 space-y-2">
            <h2 className="text-sm font-semibold text-slate-200">Live Corridor Map (100 m Geofences)</h2>
            <MapView junctions={state.junctions} ambulances={state.ambulances} />
          </div>
          <div className="lg:col-span-5 space-y-3">
            <h2 className="text-sm font-semibold text-slate-200">Intersection Controllers</h2>
            {state.junctions.map((j) => (
              <SignalCard
                key={j.junction_id}
                junction={j}
                onForceNormal={forceNormal}
                onResumeNormal={resumeNormal}
              />
            ))}
          </div>
        </section>

        {/* Fleet Control + Audit Feed */}
        <section className="grid gap-5 lg:grid-cols-12">
          <div className="lg:col-span-5 space-y-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-200">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              Authorized Fleet &amp; Kill-Switch
            </h2>
            <div className="space-y-2.5">
              {state.ambulances.map((a) => (
                <div key={a.amb_id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-white">{a.amb_id}</span>
                        <span className="text-xs text-slate-400">{a.callsign}</span>
                      </div>
                      <p className="text-xs text-slate-500">{a.hospital}</p>
                    </div>
                    {a.revoked ? (
                      <span className="rounded-full bg-rose-500/20 px-2 py-0.5 text-[10px] font-semibold text-rose-300">REVOKED</span>
                    ) : a.active_dispatch ? (
                      <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">ACTIVE DISPATCH</span>
                    ) : (
                      <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[10px] font-semibold text-slate-400">STANDBY</span>
                    )}
                  </div>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <button
                      onClick={() => toggleAmbulance(a.amb_id, { active_dispatch: !a.active_dispatch })}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:border-sky-400"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      {a.active_dispatch ? 'Close Dispatch' : 'Activate Dispatch'}
                    </button>
                    <button
                      onClick={() => toggleAmbulance(a.amb_id, { revoked: !a.revoked })}
                      className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium ${
                        a.revoked
                          ? 'border border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                          : 'border border-rose-500/40 bg-rose-500/15 text-rose-300'
                      }`}
                    >
                      <Ban className="h-3.5 w-3.5" />
                      {a.revoked ? 'Restore Token' : 'Revoke Token'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="lg:col-span-7 space-y-3">
            <h2 className="text-sm font-semibold text-slate-200">Tamper-Evident Audit &amp; Anomaly Feed</h2>
            <div className="max-h-[340px] overflow-auto rounded-xl border border-slate-800 bg-slate-900/70">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 border-b border-slate-800 bg-slate-900 text-slate-400">
                  <tr>
                    <th className="px-3 py-2">Time</th>
                    <th className="px-3 py-2">Severity</th>
                    <th className="px-3 py-2">Event</th>
                    <th className="px-3 py-2">Detail</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {events.length === 0 && (
                    <tr>
                      <td colSpan="4" className="px-3 py-6 text-center text-slate-500">
                        No events yet. Run a test scenario above.
                      </td>
                    </tr>
                  )}
                  {events.map((ev, i) => (
                    <tr key={ev.id || `${ev.ts}-${i}`} className="hover:bg-slate-800/40">
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px] text-slate-400">
                        {new Date(ev.ts * 1000).toLocaleTimeString()}
                      </td>
                      <td className="px-3 py-2">
                        <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${SEVERITY_STYLE[ev.severity] || SEVERITY_STYLE.INFO}`}>
                          {ev.severity}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-[11px] text-slate-200">{ev.event_type}</td>
                      <td className="px-3 py-2 text-slate-300">{ev.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
