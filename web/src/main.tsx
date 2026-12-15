import { useEffect, useRef, useState, type FormEvent } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowRight, GitCompareArrows, MapPin, Plane, RotateCcw, SlidersHorizontal } from 'lucide-react';
import { available, disruptedFlight, flightStatus, formatTime, greedyFallback, names, request, strategies,
  type Recovery, type Scenario, type Strategy, type Summary } from './api';
import { city, Network } from './Network';
import { Comparison, Workspace } from './Results';
import '@fontsource/dm-sans/latin-400.css';
import '@fontsource/dm-sans/latin-500.css';
import '@fontsource/dm-sans/latin-700.css';
import '@fontsource/ibm-plex-mono/latin-500.css';
import './style.css';

function Dashboard() {
  const [catalog, setCatalog] = useState<Summary[]>([]);
  const [scenarioId, setScenarioId] = useState('hub');
  const [scenario, setScenario] = useState<Scenario | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [loadError, setLoadError] = useState('');
  const [candidate, setCandidate] = useState('25');
  const [seconds, setSeconds] = useState('5');
  const [report, setReport] = useState<Recovery | null>(null);
  const [strategy, setStrategy] = useState<Strategy>('optimized');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const [flightId, setFlightId] = useState('');
  const [airport, setAirport] = useState('');
  const [routeSelected, setRouteSelected] = useState(false);
  const [passengerId, setPassengerId] = useState('');
  const activeRun = useRef<AbortController | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    request<Summary[]>('/scenarios', { signal: controller.signal })
      .then((items) => { if (!controller.signal.aborted) setCatalog(items); })
      .catch((e: Error) => { if (!controller.signal.aborted) setLoadError(e.message); });
    return () => controller.abort();
  }, [refresh]);

  useEffect(() => {
    const controller = new AbortController();
    request<Scenario>(`/scenarios/${scenarioId}`, { signal: controller.signal })
      .then((item) => {
        if (controller.signal.aborted) return;
        setScenario(item);
        setPassengerId(item.passengers[0]?.id ?? '');
        setFlightId(item.flights.find((f) => f.canceled)?.id ?? item.flights[0]?.id ?? '');
      })
      .catch((e: Error) => { if (!controller.signal.aborted) setLoadError(e.message); });
    return () => controller.abort();
  }, [scenarioId, refresh]);

  useEffect(() => () => activeRun.current?.abort(), []);
  function reset() {
    activeRun.current?.abort();
    activeRun.current = null;
    setReport(null);
    setPending(false);
    setError('');
  }

  function changeScenario(id: string) {
    reset();
    setScenario(null);
    setAirport('');
    setRouteSelected(false);
    setLoadError('');
    setScenarioId(id);
  }

  async function recover(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!scenario) return;
    const requested = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') ?? 'both';
    const limit = Number(candidate);
    const time = Number(seconds);
    reset();
    if (!Number.isInteger(limit) || limit < 1 || limit > 250 || !Number.isFinite(time) || time <= 0 || time > 60) {
      setError('Enter 1–250 whole candidates and a solver budget greater than 0 and at most 60 seconds.');
      return;
    }
    const controller = new AbortController();
    activeRun.current = controller;
    setPending(true);
    try {
      const result = await request<Recovery>(`/scenarios/${scenario.id}/recover`, {
        method: 'POST', signal: controller.signal,
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ strategy: requested, candidate_limit: limit, time_limit_s: time }),
      });
      if (activeRun.current === controller && result.scenario_id === scenario.id) {
        setReport(result);
        setStrategy(result.results.optimized ? 'optimized' : 'greedy');
      }
    } catch (e) {
      if (activeRun.current === controller) setError((e as Error).message);
    } finally {
      if (activeRun.current === controller) setPending(false);
    }
  }

  const allocation = report?.results[strategy];
  const allocationLabel = allocation && greedyFallback(allocation, strategy)
    ? 'Greedy fallback' : strategies[strategy];
  const chosenPath = allocation?.assignments[passengerId] ?? [];
  const flight = scenario?.flights.find((f) => f.id === flightId);
  const remaining = flight ? allocation?.remaining_capacity[flight.id] ?? flight.seats : 0;
  const used = (flight?.seats ?? 0) - remaining;
  const shared = Object.entries(allocation?.assignments ?? {}).filter(([, legs]) => legs.includes(flightId));
  const affected = scenario?.passengers.length ?? 0;
  const disrupted = scenario?.flights.filter(disruptedFlight).length ?? 0;
  const alternatives = scenario?.flights.filter((f) => available(f)).length ?? 0;
  const flightOptions = scenario?.flights.filter((f) => {
    if (routeSelected && flight) return f.origin === flight.origin && f.destination === flight.destination;
    return !airport || f.origin === airport || f.destination === airport;
  }) ?? [];

  function selectFlight(id: string, fromMap = false) {
    setAirport('');
    setRouteSelected(fromMap);
    setFlightId(id);
  }
  function selectAirport(code: string) {
    const next = code === airport ? '' : code;
    setRouteSelected(false);
    setAirport(next);
    if (next && flight?.origin !== next && flight?.destination !== next) {
      setFlightId(scenario?.flights.find((f) => f.origin === next || f.destination === next)?.id ?? '');
    }
  }

  return <>
    <a className="skip" href="#dashboard">Skip to dashboard</a>
    <header className="topbar">
      <div className="brand"><span className="brand-icon"><Plane size={19} strokeWidth={2.25} /></span>
        <strong>Reroute</strong><span className="brand-divider" /><span className="brand-context">Network operations</span></div>
      <div className="top-status"><span /> Scenario replay</div>
    </header>
    <main id="dashboard">
      <div className="overview">
        <div><h1>Disruption recovery</h1><p>Inspect the network and compare how each strategy uses available seats.</p></div>
        {scenario && <div className="overview-stats" aria-label="Scenario counts">
          <div><b>{affected.toString().padStart(2, '0')}</b><span>Affected passengers</span></div>
          <div><b className="amber">{disrupted.toString().padStart(2, '0')}</b><span>Disrupted flights</span></div>
          <div><b>{alternatives.toString().padStart(2, '0')}</b><span>Recovery flights</span></div>
        </div>}
      </div>
      <form className="controls panel" onSubmit={recover}>
        <label className="field scenario-control">Scenario
          <select value={scenarioId} disabled={!catalog.length} onChange={(e) => changeScenario(e.target.value)}>
            {!catalog.length && <option value={scenarioId}>{names[scenarioId]}</option>}
            {catalog.map((item) => <option key={item.id} value={item.id}>{names[item.id] ?? item.id}</option>)}
          </select>
        </label>
        <div className="limits">
          <label className="field">Candidate limit<input type="number" required min="1" max="250" step="1"
            value={candidate} onChange={(e) => { reset(); setCandidate(e.target.value); }} /></label>
          <label className="field">Solver limit (s)<input type="number" required max="60" step="any" min={Number.MIN_VALUE}
            value={seconds} onChange={(e) => { reset(); setSeconds(e.target.value); }} /></label>
        </div>
        <div className="actions">
          <button className="button secondary" value="greedy" disabled={!scenario || pending}>Run greedy</button>
          <button className="button secondary" value="optimized" disabled={!scenario || pending}>Run CP-SAT</button>
          <button className="button primary" value="both" disabled={!scenario || pending}><GitCompareArrows size={17} /> Compare both</button>
          <button className="button reset" type="button" disabled={!report && !pending && !error}
            aria-label="Reset results" title="Reset results" onClick={reset}><RotateCcw size={17} /></button>
        </div>
      </form>
      <div className="feedback">
        <span role="status">{pending ? 'Running recovery…' : report
          ? `Recovery complete · showing ${allocationLabel}` : ''}</span>
        {report && <a href="#comparison-title">View recovery results <ArrowRight size={13} aria-hidden /></a>}
      </div>
      {error && <p className="alert" role="alert">{error}</p>}
      {loadError && <div className="alert" role="alert">{loadError} <button className="button secondary"
        onClick={() => { setLoadError(''); setRefresh(refresh + 1); }}>Retry</button></div>}
      {!scenario && !loadError && <p role="status">Loading scenario…</p>}
      {scenario && <>
        <div className="network-layout">
          <section className="panel chart" aria-labelledby="map-title">
            <div className="panel-title"><h2 id="map-title">Flight network</h2>
              <span className="map-region"><MapPin size={14} /> Contiguous U.S.</span></div>
            <div className="chart-body">
              <Network flights={scenario.flights} allocation={allocation} itinerary={chosenPath}
                flightId={flightId} airport={airport} onFlight={(id) => selectFlight(id, true)} onAirport={selectAirport} />
            </div>
            <div className="legend">
              <span><i className="swatch available" />Available</span>
              <span><i className="swatch disrupted" />Canceled or diverted</span>
              <span><i className="swatch no-seats" />Operating · no recovery seats</span>
              <span><i className="swatch assigned" />Used in recovery</span>
              <span><i className="swatch itinerary" />Selected itinerary</span>
            </div>
          </section>
          <section className="panel inspector" aria-labelledby="flight-title">
            <div className="panel-title"><h2 id="flight-title">Flight inspector</h2>
              {allocation && <span className="caption">{allocationLabel}</span>}</div>
            <div className="inspector-body">
              <label className="field">{airport ? `Flights at ${airport} · ${city(airport)}`
                : routeSelected && flight ? `Flights from ${flight.origin} to ${flight.destination}` : 'Flight leg'}
                <select value={flightId} onChange={(e) => setFlightId(e.target.value)} disabled={!flightOptions.length}>
                  {!flightOptions.length && <option value="">No flights</option>}
                  {flightOptions.map((f) => <option key={f.id} value={f.id}>{f.id} · {f.origin} → {f.destination}</option>)}
                </select>
              </label>
              {(airport || routeSelected) && <button className="link-button" onClick={() => {
                setAirport('');
                setRouteSelected(false);
              }}>Show all flights</button>}
              {flight && <>
                <div className="flight-heading"><div className="flight-id mono" title={flight.id}>{flight.id}</div>
                  <span className={`flight-status ${available(flight, remaining) ? 'success'
                    : disruptedFlight(flight) ? 'amber' : 'caption'}`}>{flightStatus(flight, remaining)}</span></div>
                <div className="flight-route">
                  <div><strong>{flight.origin}</strong><small>{city(flight.origin)}</small></div>
                  <ArrowRight size={20} aria-hidden />
                  <div><strong>{flight.destination}</strong><small>{city(flight.destination)}</small></div>
                </div>
                <dl className="flight-data"><div><dt>Departs (UTC)</dt><dd>{formatTime(flight.departure)}</dd></div>
                  <div><dt>Arrives (UTC)</dt><dd>{formatTime(flight.arrival)}</dd></div>
                  <div><dt>Carrier</dt><dd>{flight.airline}</dd></div></dl>
                <div className="capacity"><h3>Synthetic recovery seats</h3>
                  <div className="capacity-label"><span><b>{used}</b> used</span><span><b>{remaining}</b> remaining</span></div>
                  {flight.seats > 0 && <meter min={0} max={flight.seats} value={used} aria-label="Recovery seats used" />}
                  {shared.length > 0 ? <div className="shared" aria-label="Assigned passengers">
                    {shared.map(([id]) => <button key={id} aria-pressed={id === passengerId}
                      onClick={() => setPassengerId(id)}>{id}</button>)}</div>
                    : <p className="caption">{allocation ? 'No passengers assigned to this leg.' : 'Run recovery to see seat assignments.'}</p>}
                </div>
              </>}
            </div>
          </section>
        </div>
        <aside className="assumptions">
          <SlidersHorizontal size={18} /><div><strong>{names[scenario.id] ?? scenario.id}</strong>
            <p>{scenario.description}</p><p>{scenario.provenance} {scenario.id === 'bts-replay'
              ? 'This retrospective replay uses final flags and scheduled times.' : 'Cross-carrier rebooking is allowed.'}</p></div>
        </aside>
        <div className="work-layout">
          <Comparison report={report} strategy={strategy} onStrategy={setStrategy} />
          <Workspace scenario={scenario} report={report} allocation={allocation} passengerId={passengerId}
            onPassenger={setPassengerId} onFlight={selectFlight} />
        </div>
      </>}
      <footer><span>Map boundaries · U.S. Census Bureau / us-atlas</span><span>All operational times shown in UTC</span></footer>
    </main>
  </>;
}

createRoot(document.getElementById('root')!).render(<Dashboard />);
