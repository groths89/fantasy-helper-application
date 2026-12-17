import React from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, CheckCircle, ExternalLink, Loader } from 'lucide-react';
import { errorMessage, getPlan, getWaivers } from '../services/api';

// 'YYYY-MM-DD' parsed as a local date, so it never shows as the day before
const formatDay = (iso) => {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' });
};
const signed = (n) => `${n > 0 ? '+' : ''}${n.toFixed(1)}`;

const Card = ({ title, subtitle, children }) => (
  <section className="bg-white rounded-lg shadow-sm border border-gray-200 mb-6">
    <div className="px-5 py-4 border-b border-gray-200">
      <h2 className="font-bold text-gray-800">{title}</h2>
      {subtitle && <p className="text-sm text-gray-500">{subtitle}</p>}
    </div>
    {children}
  </section>
);

const Problem = ({ error, fallback }) => (
  <p className="p-5 text-sm text-red-700" role="alert">{errorMessage(error, fallback)}</p>
);

const Lineup = ({ plan }) => {
  const gain = plan.best_points - plan.current_points;
  if (!plan.has_games) return <p className="p-5 text-sm text-gray-600">No MLB games today.</p>;
  if (!plan.moves.length) {
    return (
      <p className="p-5 flex items-center gap-2 text-sm text-green-700">
        <CheckCircle size={16} /> Your lineup is already the best you can play: {plan.best_points.toFixed(1)} projected points.
      </p>
    );
  }
  return (
    <div className="p-5">
      <p className="text-3xl font-black text-gray-900">
        {signed(gain)} <span className="text-base font-semibold text-gray-500">points available today</span>
      </p>
      <p className="text-sm text-gray-500 mb-4">
        {plan.current_points.toFixed(1)} as set, {plan.best_points.toFixed(1)} after these moves
      </p>
      <ul className="divide-y divide-gray-100 mb-5">
        {plan.moves.map((m) => (
          <li key={m.name} className="py-2 flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="flex items-center gap-1.5 font-mono text-sm font-bold w-24 shrink-0">
              <span className="text-gray-500">{m.from}</span>
              <ArrowRight size={14} aria-label="to" />
              <span className={m.to === 'BN' ? 'text-gray-500' : 'text-green-700'}>{m.to}</span>
            </span>
            <span className="font-semibold text-gray-800">{m.name}</span>
            <span className="text-sm text-gray-500">{m.reason}, {m.points.toFixed(1)} pts</span>
          </li>
        ))}
      </ul>
      <a
        href={plan.yahoo_url} target="_blank" rel="noreferrer"
        className="inline-flex items-center gap-2 bg-primary-600 hover:bg-primary-700 text-white text-sm font-bold px-4 py-2 rounded-md"
      >
        Make these moves in Yahoo <ExternalLink size={14} />
      </a>
    </div>
  );
};

const Waivers = () => {
  const { data, error, isPending } = useQuery({ queryKey: ['waivers'], queryFn: getWaivers, retry: false, staleTime: 300000 });
  if (isPending) return <p className="p-5 text-sm text-gray-500">Comparing available players…</p>;
  if (error) return <Problem error={error} fallback="Could not load available players." />;
  if (!data.suggestions.length) {
    return <p className="p-5 text-sm text-gray-600">None of the {data.considered} most-owned available players beats your roster this week.</p>;
  }
  return (
    <ul className="divide-y divide-gray-100">
      {data.suggestions.map((s) => (
        <li key={s.add.name + s.add.team} className="px-5 py-3 flex items-center gap-4">
          <span className="w-14 shrink-0 text-lg font-black text-green-700 tabular-nums">{signed(s.gain)}</span>
          <div className="min-w-0">
            <p className="text-sm text-gray-800">
              Add <strong>{s.add.name}</strong> ({s.add.team}, {s.add.position}), drop <strong>{s.drop.name}</strong>
            </p>
            <p className="text-xs text-gray-500">
              {s.kind === 'upgrade' ? 'Better all season' : 'This week only'}
              {' · '}{s.add.starts ? `${s.add.starts} start${s.add.starts > 1 ? 's' : ''}` : `${s.add.games} games`}
              {' · '}{s.add.week_points.toFixed(1)} vs {s.drop.week_points.toFixed(1)} pts
            </p>
          </div>
        </li>
      ))}
    </ul>
  );
};

const Week = ({ roster }) => (
  <div className="overflow-x-auto">
    <table className="w-full text-sm">
      <thead className="text-left text-xs text-gray-500">
        <tr>
          {['Player', 'Slot', 'Today', 'Status'].map((h) => <th key={h} className="px-5 py-2 font-semibold">{h}</th>)}
          {['Today pts', 'Games', 'Starts', 'Week pts'].map((h) => <th key={h} className="px-3 py-2 font-semibold text-right whitespace-nowrap">{h}</th>)}
        </tr>
      </thead>
      <tbody className="divide-y divide-gray-100 text-gray-800">
        {roster.map((p) => (
          <tr key={p.player_key}>
            <td className="px-5 py-2 whitespace-nowrap"><strong>{p.name}</strong> <span className="text-gray-500">{p.team}</span></td>
            <td className="px-5 py-2">{p.slot}</td>
            <td className="px-5 py-2 whitespace-nowrap">{p.opponent || 'Off'}</td>
            <td className="px-5 py-2 text-gray-600 whitespace-nowrap">{p.locked ? 'Game started' : p.reason}</td>
            <td className="px-3 py-2 text-right tabular-nums">{p.points.toFixed(1)}</td>
            <td className="px-3 py-2 text-right tabular-nums">{p.games}</td>
            <td className="px-3 py-2 text-right tabular-nums">{p.type === 'P' ? p.starts : ''}</td>
            <td className="px-3 py-2 pr-5 text-right tabular-nums font-bold">{p.week_points.toFixed(1)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  </div>
);

const Planner = () => {
  const { data: plan, error, isPending } = useQuery({ queryKey: ['plan'], queryFn: getPlan, retry: false, staleTime: 60000 });

  if (isPending) {
    return <div className="flex justify-center py-24"><Loader className="animate-spin text-primary-600" size={40} aria-label="Loading" /></div>;
  }
  return (
    <main className="container mx-auto px-4 py-8 max-w-5xl">
      <h1 className="text-2xl font-black text-gray-900 mb-6">Weekly Planner</h1>
      {error ? <Card title="Today's lineup"><Problem error={error} fallback="Could not build your plan. Try again shortly." /></Card> : (
        <>
          {plan.demo && <p className="mb-4 text-sm text-gray-600">Demo league with a made-up schedule.</p>}
          <Card title="Today's lineup" subtitle={formatDay(plan.date)}><Lineup plan={plan} /></Card>
          <Card title="Pickups" subtitle={`Extra points through ${formatDay(plan.week_end)}. Check waiver status in Yahoo before adding.`}><Waivers /></Card>
          <Card title="Your roster this week" subtitle="Games not yet started, through the end of the matchup"><Week roster={plan.roster} /></Card>
        </>
      )}
    </main>
  );
};

export default Planner;
