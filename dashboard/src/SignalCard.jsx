import { ShieldAlert, RotateCcw } from 'lucide-react';

const LIGHT_COLORS = {
  G: 'bg-emerald-400 shadow-[0_0_12px_rgba(52,211,153,0.9)]',
  Y: 'bg-amber-400 shadow-[0_0_12px_rgba(251,191,36,0.9)]',
  R: 'bg-rose-500 shadow-[0_0_8px_rgba(244,63,94,0.65)]',
};

function LaneLamp({ label, color }) {
  return (
    <div className="flex flex-col items-center gap-1">
      <span className="text-[10px] font-semibold tracking-wider text-slate-400">{label}</span>
      <span className={`h-4 w-4 rounded-full border border-slate-950 ${LIGHT_COLORS[color] || 'bg-slate-700'}`} />
    </div>
  );
}

export default function SignalCard({ junction, onForceNormal, onResumeNormal }) {
  const isPreempt = junction.phase_state.startsWith('PREEMPT');
  const manualOverride = Boolean(junction.manual_override);

  return (
    <div
      className={`rounded-xl border p-4 transition-colors ${
        isPreempt ? 'border-emerald-500/60 bg-emerald-950/20' : 'border-slate-800 bg-slate-900/70'
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-bold text-white">{junction.junction_id}</h3>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold tracking-wide ${
                isPreempt
                  ? 'bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/40'
                  : 'bg-slate-800 text-slate-300'
              }`}
            >
              {junction.phase_state}
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-400">{junction.name}</p>
        </div>

        <button
          onClick={() =>
            manualOverride
              ? onResumeNormal(junction.junction_id)
              : onForceNormal(junction.junction_id)
          }
          className={`inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-[11px] font-medium ${
            manualOverride
              ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200 hover:bg-emerald-500/25'
              : 'border-slate-700 bg-slate-800 text-slate-200 hover:border-amber-400/60 hover:text-amber-300'
          }`}
          title={
            manualOverride
              ? 'Release the manual hold and resume the normal signal cycle'
              : 'Override and revert signal safely to normal cycle'
          }
        >
          <RotateCcw className="h-3 w-3" />
          {manualOverride ? 'Resume Normal' : 'Force Normal'}
        </button>
      </div>

      <div className="mt-4 grid grid-cols-2 items-center gap-3">
        <div className="relative mx-auto flex h-28 w-28 items-center justify-center rounded-lg border border-slate-800 bg-slate-950">
          <div className="absolute inset-x-0 top-1/2 h-6 -translate-y-1/2 bg-slate-900" />
          <div className="absolute inset-y-0 left-1/2 w-6 -translate-x-1/2 bg-slate-900" />
          <div className="relative z-10 flex h-full w-full flex-col items-center justify-between py-1">
            <LaneLamp label="N" color={junction.lights.N} />
            <div className="flex w-full items-center justify-between px-1">
              <LaneLamp label="W" color={junction.lights.W} />
              <span className="h-2 w-2 rounded-full bg-slate-600" />
              <LaneLamp label="E" color={junction.lights.E} />
            </div>
            <LaneLamp label="S" color={junction.lights.S} />
          </div>
        </div>

        <div className="space-y-2 text-xs">
          <div className="flex justify-between">
            <span className="text-slate-400">Active Lane</span>
            <span className="font-semibold text-white">{junction.active_lane}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-400">Preempted By</span>
            <span className="font-semibold text-emerald-300">{junction.preempted_by || '—'}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-400">Preemptions</span>
            <span className="font-semibold text-white">{junction.preemption_count}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-slate-400">Delay Saved</span>
            <span className="font-semibold text-sky-300">~{junction.estimated_delay_saved_s}s</span>
          </div>
          {junction.queue.length > 0 && (
            <div className="flex items-center gap-1 rounded bg-amber-500/15 px-2 py-1 text-[11px] text-amber-300">
              <ShieldAlert className="h-3 w-3 shrink-0" />
              Queued: {junction.queue.map((q) => (typeof q === 'string' ? q : q.amb_id)).join(', ')}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
