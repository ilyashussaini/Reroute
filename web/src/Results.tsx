import { ArrowRight, Check, Clock3, Route } from 'lucide-react';
import { flightStatus, formatTime, greedyFallback, minutesBetween, strategies, type Allocation, type Flight,
  type Metrics, type Recovery, type Scenario, type Strategy } from './api';

const metricRows: [keyof Metrics, string, string?][] = [
  ['affected', 'Affected passengers'], ['recovered', 'Rebooked'], ['unassigned', 'Unassigned'],
  ['recovery_percent', 'Recovery rate', '%'], ['mean_delay_minutes', 'Mean arrival delay', ' min'],
  ['p95_delay_minutes', 'P95 arrival delay', ' min'], ['total_delay_minutes', 'Total arrival delay', ' min'],
  ['capacity_violations', 'Capacity violations'],
];
const value = (n: number | null, unit = '') => n === null ? '—' :
  n.toLocaleString('en-US', { maximumFractionDigits: 2 }) + unit;

function proof(allocation: Allocation, strategy: Strategy) {
  const { status, optimal, phases } = allocation.solver;
  if (strategy === 'greedy') return 'Deterministic baseline';
  if (optimal) return phases.length ? 'Optimal for retained routes' : 'Optimal · no eligible candidates';
  if (status === 'INFEASIBLE') return 'Solver reported infeasible';
  if (status === 'UNKNOWN' || status === 'FEASIBLE') {
    if (!phases.length) return 'Solver budget expired before search started';
    return phases.some((phase) => phase.objective === 'recover_passengers' && phase.status === 'OPTIMAL')
      ? 'Recovery proven · delay unproven'
      : 'Search ended · optimality unproven';
  }
  return 'Optimality unproven';
}

export function Comparison({ report, strategy, onStrategy }: {
  report: Recovery | null; strategy: Strategy; onStrategy: (strategy: Strategy) => void;
}) {
  const entries = (Object.keys(strategies) as Strategy[]).flatMap((key) => {
    const allocation = report?.results[key];
    return allocation ? [[key, allocation] as const] : [];
  });
  const greedy = report?.results.greedy?.metrics;
  const optimized = report?.results.optimized?.metrics;
  const gain = greedy && optimized ? optimized.recovered - greedy.recovered : 0;
  return <section className="panel results-panel" aria-labelledby="comparison-title">
    <div className="panel-title"><h2 id="comparison-title" tabIndex={-1}>Recovery comparison</h2></div>
    <div className="results-body">
      {report ? <>
        <div className="comparison-note">
          {gain > 0
            ? <>CP-SAT recovered <strong>{gain} more {gain === 1 ? 'passenger' : 'passengers'}</strong>.
              {optimized?.mean_delay_minutes != null && greedy?.mean_delay_minutes != null &&
                optimized.mean_delay_minutes > greedy.mean_delay_minutes &&
                ' Mean delay rose across the larger group of recovered passengers.'}</>
            : 'Both strategies use the same retained routes when compared.'}
          {' '}Recovery count takes priority over total delay.
        </div>
        <table className="metrics">
          <thead><tr><th scope="col">Metric</th>{entries.map(([key]) => <th key={key} scope="col">
            <button className="metric-strategy" aria-pressed={strategy === key} onClick={() => onStrategy(key)}>
              {strategies[key]}</button></th>)}</tr></thead>
          <tbody>
            {metricRows.map(([key, title, unit]) => <tr key={key} className={key === 'recovered' ? 'metric-emphasis' : ''}>
              <th scope="row">{title}</th>{entries.map(([id, item]) => <td key={id}>{value(item.metrics[key], unit)}</td>)}
            </tr>)}
            <tr><th scope="row">Route generation</th>{entries.map(([key]) => <td key={key}>{value(report.route_generation_s * 1000, ' ms')}</td>)}</tr>
            <tr><th scope="row">Allocation runtime</th>{entries.map(([key, item]) => <td key={key}>{value(item.solver.runtime_s * 1000, ' ms')}</td>)}</tr>
            <tr><th scope="row">Solver status</th>{entries.map(([key, item]) => <td key={key} className="status-cell">
              <strong>{item.solver.status}</strong><small>{proof(item, key)}</small>
              {greedyFallback(item, key) && <small>Assignments from greedy fallback</small>}
            </td>)}</tr>
          </tbody>
        </table>
        <p className="caption">Route generation is shared. Delay statistics use rebooked passengers only.</p>
      </> : <div className="empty-state"><Route size={24} /><strong>No recovery run yet</strong>
        <p>Compare both strategies to see who can be rebooked and how much later they arrive.</p></div>}
    </div>
  </section>;
}

export function Workspace({ scenario, report, allocation, passengerId, onPassenger, onFlight }: {
  scenario: Scenario; report: Recovery | null; allocation?: Allocation; passengerId: string;
  onPassenger: (id: string) => void; onFlight: (id: string) => void;
}) {
  const passenger = scenario.passengers.find((p) => p.id === passengerId);
  const flights = new Map(scenario.flights.map((f) => [f.id, f]));
  const itinerary = allocation?.assignments[passengerId];
  const legs = itinerary?.map((id) => flights.get(id)!) ?? [];
  const delay = passenger && legs.length ? Math.max(0, minutesBetween(passenger.original_arrival, legs.at(-1)!.arrival)) : null;
  function timeline(items: Flight[]) {
    return <ol className="timeline">{items.map((f, index) => <li key={f.id}>
      {index > 0 && <div className="layover"><Clock3 size={13} /> {value(minutesBetween(items[index - 1].arrival, f.departure), ' min')} layover at {f.origin}</div>}
      <button onClick={() => onFlight(f.id)} className="timeline-leg">
        <span className="mono">{f.origin} <ArrowRight size={12} /> {f.destination}</span>
        <span className="timeline-time">{formatTime(f.departure)} → {formatTime(f.arrival)} UTC</span>
        <small>{f.id} · {flightStatus(f)}</small>
      </button>
    </li>)}</ol>;
  }
  return <section className="panel" aria-labelledby="workspace-title">
    <div className="panel-title"><h2 id="workspace-title">Passenger recovery</h2>
      {passenger && <span className="caption">Synthetic demand</span>}</div>
    <div className="workspace">
      {!passenger ? <p className="caption">No affected passengers in this scenario.</p> : <>
        <label className="field">Passenger
          <select value={passengerId} onChange={(e) => onPassenger(e.target.value)}>
            {scenario.passengers.map((p) => <option key={p.id} value={p.id}>
              {p.id} · {p.origin} → {p.destination}{allocation
                ? allocation.assignments[p.id] ? ' · Rebooked' : ' · Unassigned' : ''}
            </option>)}
          </select>
        </label>
        <div className="journey-grid">
          <div><h3>Original itinerary</h3><p className="caption">Scheduled arrival · {formatTime(passenger.original_arrival)} UTC</p>
            {timeline(passenger.original_flight_ids.map((id) => flights.get(id)!))}</div>
          <div><h3>Recovery itinerary</h3>
            {itinerary ? <><p className="caption success"><Check size={14} /> Rebooked · {value(delay, ' min arrival delay')}</p>{timeline(legs)}</>
              : <p className="caption">{allocation
                ? report?.candidate_counts[passengerId] === 0
                  ? 'Unassigned · no eligible itinerary was found.'
                  : `Unassigned · ${report?.candidate_counts[passengerId]} retained options. The result provides no passenger-specific cause.`
                : 'Run recovery to see the allocation.'}</p>}
          </div>
        </div>
        <p className="caption eligibility">Eligible from {passenger.origin} at {formatTime(passenger.earliest_departure)} UTC.
          {' '}{scenario.min_connection_minutes} min minimum connection · {scenario.max_duration_minutes / 60} h maximum trip · up to 2 stops.</p>
      </>}
    </div>
  </section>;
}
