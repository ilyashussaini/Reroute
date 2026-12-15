export type Summary = { id: string; description: string; provenance: string };
export type Flight = {
  id: string; airline: string; origin: string; destination: string;
  departure: string; arrival: string; seats: number; canceled: boolean; diverted: boolean;
};
export type Passenger = {
  id: string; origin: string; destination: string; earliest_departure: string;
  original_arrival: string; original_flight_ids: string[];
};
export type Scenario = Summary & {
  flights: Flight[]; passengers: Passenger[];
  min_connection_minutes: number; max_duration_minutes: number;
};
export type Strategy = 'greedy' | 'optimized';
export type Metrics = {
  affected: number; recovered: number; unassigned: number; recovery_percent: number | null;
  mean_delay_minutes: number | null; p95_delay_minutes: number | null;
  total_delay_minutes: number; capacity_violations: number;
};
export type Allocation = {
  assignments: Record<string, string[]>; unassigned: string[]; remaining_capacity: Record<string, number>;
  metrics: Metrics;
  solver: { status: string; optimal: boolean; assignment_source: 'greedy' | 'cp_sat';
    runtime_s: number; recovery_upper_bound: number | null;
    delay_lower_bound_minutes: number | null; phases: { objective: string; status: string }[] };
};
export type Recovery = {
  scenario_id: string; candidate_counts: Record<string, number>; route_generation_s: number;
  results: Partial<Record<Strategy, Allocation>>;
};

export async function request<T>(path: string, options: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error('Backend unavailable. Check that FastAPI is running and try again.');
  }
  if (!response.ok) {
    if ([408, 413, 422, 429, 503].includes(response.status) &&
        response.headers.get('content-type')?.includes('application/json')) {
      const body = await response.json();
      if (typeof body.detail === 'string') throw new Error(body.detail);
      if (response.status === 422 && Array.isArray(body.detail)) {
        const messages: string[] = body.detail.map((error: { loc: string[]; msg: string }) =>
          error.loc.at(-1)?.replaceAll('_', ' ') + ' — ' + error.msg);
        throw new Error(messages.join('. '));
      }
    }
    throw new Error(response.status >= 500
      ? 'Backend unavailable. Try again in a moment.'
      : 'The requested scenario is unavailable. Reload the scenario list.');
  }
  return response.json();
}

export const names: Record<string, string> = {
  abundant: 'Abundant alternatives', competition: 'Seat competition', hub: 'Denver hub disruption',
  unreachable: 'No feasible route', 'greedy-trap': 'Connection bottleneck', 'bts-replay': 'BTS historical replay',
};
export const strategies = { greedy: 'Greedy', optimized: 'CP-SAT' };
export const formatTime = (value: string) => new Intl.DateTimeFormat('en-GB', {
  day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'UTC',
}).format(new Date(value)).replace(',', '');
export const minutesBetween = (start: string, end: string) =>
  (Date.parse(end) - Date.parse(start)) / 60_000;
export const disruptedFlight = (flight: Flight) => flight.canceled || flight.diverted;
export const available = (flight: Flight, remaining = flight.seats) => !disruptedFlight(flight) && remaining > 0;
export const flightStatus = (flight: Flight, remaining = flight.seats) => flight.canceled ? 'Canceled'
  : flight.diverted ? 'Diverted' : flight.seats === 0 ? 'No recovery seats'
  : remaining === 0 ? 'Fully allocated' : 'Available for recovery';

export const greedyFallback = (allocation: Allocation, strategy: Strategy) =>
  strategy === 'optimized' && !allocation.solver.optimal && allocation.solver.assignment_source === 'greedy';
