import { geoAlbers, geoGraticule10, geoPath } from 'd3-geo';
import type { CSSProperties } from 'react';
import { feature, mesh } from 'topojson-client';
import states from 'us-atlas/states-10m.json';
import type { Topology, GeometryCollection } from 'topojson-specification';
import { disruptedFlight, type Allocation, type Flight } from './api';

const topology = states as unknown as Topology<{ states: GeometryCollection }>;
const stateShapes = feature(topology, topology.objects.states);
stateShapes.features = stateShapes.features.filter((item) =>
  !['02', '15', '60', '66', '69', '72', '78'].includes(String(item.id)));
const projection = geoAlbers().fitExtent([[30, 17], [910, 443]], stateShapes);
const path = geoPath(projection).digits(1);
const land = path(stateShapes) ?? '';
const borders = path(mesh(topology, topology.objects.states,
  (a, b) => a !== b && stateShapes.features.some((item) => item.id === a.id))) ?? '';
const grid = path(geoGraticule10()) ?? '';
const airports: Record<string, { city: string; coordinates: [number, number] }> = {
  DEN: { city: 'Denver', coordinates: [-104.6730, 39.8617] },
  LAS: { city: 'Las Vegas', coordinates: [-115.1520, 36.0801] },
  ORD: { city: 'Chicago', coordinates: [-87.9048, 41.9786] },
  JFK: { city: 'New York', coordinates: [-73.7789, 40.6398] },
  OMA: { city: 'Omaha', coordinates: [-95.8941, 41.3032] },
};
export const city = (code: string) => airports[code]?.city ?? code;

type Props = {
  flights: Flight[];
  allocation?: Allocation;
  itinerary: string[];
  flightId: string;
  airport: string;
  onFlight: (id: string) => void;
  onAirport: (id: string) => void;
};
// Keep the short operating leg clear of the longer recovery and disruption curves.
const lanes = { disrupted: -1.1, available: 0.5, assigned: 1.75, itinerary: 3, 'no-seats': 4.8 };
type RouteState = keyof typeof lanes;
const routeLabels: Record<RouteState, string> = {
  'no-seats': 'operating with no recovery seats', disrupted: 'canceled or diverted',
  available: 'available', assigned: 'used in recovery', itinerary: 'in selected itinerary',
};

export function Network({ flights, allocation, itinerary, flightId, airport, onFlight, onAirport }: Props) {
  const groups = new Map<string, { status: RouteState; flights: Flight[] }>();
  const codes = new Set<string>();
  for (const f of flights) {
    codes.add(f.origin);
    codes.add(f.destination);
    if (!airports[f.origin] || !airports[f.destination]) continue;
    const used = allocation ? f.seats - allocation.remaining_capacity[f.id] : 0;
    const status = itinerary.includes(f.id) ? 'itinerary'
      : used > 0 ? 'assigned' : disruptedFlight(f) ? 'disrupted' : f.seats === 0 ? 'no-seats' : 'available';
    const key = [f.origin, f.destination, status].join('-');
    if (!groups.has(key)) groups.set(key, { flights: [], status });
    groups.get(key)!.flights.push(f);
  }
  const stations = [...codes].filter((code) => airports[code]);
  const xs = stations.map((code) => projection(airports[code].coordinates)![0]);
  const center = xs.length ? (Math.max(...xs) + Math.min(...xs)) / 2 : 470;
  return <svg className="network-svg" viewBox="0 0 940 470" role="group" aria-label="Geographic flight network"
    style={{ '--network-center': `${center / 9.4}%` } as CSSProperties}>
    <defs>
      <clipPath id="chart-area"><rect width="940" height="470" /></clipPath>
      <filter id="map-glow"><feGaussianBlur stdDeviation="3" /></filter>
    </defs>
    <g clipPath="url(#chart-area)" aria-hidden="true">
      <path d={grid} className="map-grid" />
      <path d={land} className="map-land" />
      <path d={borders} className="map-borders" />
    </g>
    {[...groups].sort(([, a], [, b]) => lanes[a.status] - lanes[b.status])
      .map(([key, group]) => {
        const { status, flights: legs } = group;
        const first = legs.find((f) => f.id === flightId) ?? legs[0];
        const [x, y] = projection(airports[first.origin].coordinates)!;
        const [endX, endY] = projection(airports[first.destination].coordinates)!;
        const mx = (x + endX) / 2;
        const bend = Math.max(status === 'no-seats' ? 14 : 46, Math.abs(endX - x) * 0.10);
        const my = (y + endY) / 2 - bend * lanes[status];
        const selected = legs.some((f) => f.id === flightId);
        const curve = `M${x},${y} Q${mx},${my} ${endX},${endY}`;
        const midpoint = [(mx * 2 + x + endX) / 4, (my * 2 + y + endY) / 4];
        const capacity = legs.reduce((sum, leg) => sum + leg.seats, 0);
        const used = legs.reduce((sum, leg) => sum + (allocation
          ? leg.seats - allocation.remaining_capacity[leg.id] : 0), 0);
        const utilization = allocation && capacity > 0 ? `${used}/${capacity} seats used` : '';
        const legCount = `${legs.length} ${legs.length === 1 ? 'leg' : 'legs'}`;
        const label = `${first.origin} to ${first.destination}, ${legCount}, ${routeLabels[status]}${utilization ? ', ' + utilization : ''}`;
        return <g key={key} role="button" tabIndex={0} aria-label={label} aria-pressed={selected}
          data-highlighted={status === 'itinerary'} onClick={() => onFlight(first.id)}
          onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onFlight(first.id); } }}
          className={`map-route ${status} ${selected ? 'route-selected' : ''}`}>
          <title>{label}</title>
          {status === 'itinerary' && <path d={curve} className="route-halo" />}
          <path d={curve} className="route-stroke" />
          <path d={curve} className="route-hit" />
          {first.origin === 'DEN' && first.destination === 'LAS' && legs.length > 1 &&
            <text x={midpoint[0]} y={midpoint[1] - 7} textAnchor="middle" className="route-count">
              {utilization || `${legs.length} legs`}
            </text>}
        </g>;
      })}
    {stations.map((code) => {
      const [x, y] = projection(airports[code].coordinates)!;
      return <g key={code} className={`map-airport ${airport === code ? 'airport-selected' : ''}`}
        transform={`translate(${x},${y})`} role="button" tabIndex={0}
        aria-label={`${code} · ${city(code)}`} aria-pressed={airport === code} onClick={() => onAirport(code)}
        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onAirport(code); } }}>
        <circle className="airport-hit" r="22" fill="transparent" />
        <circle className="airport-ring" r="9" />
        <circle className="airport-dot" r="3" />
        <text className="airport-code" x="0" y="27" textAnchor="middle">{code}</text>
        <text className="airport-city" x="0" y="43" textAnchor="middle">{city(code)}</text>
      </g>;
    })}
  </svg>;
}
