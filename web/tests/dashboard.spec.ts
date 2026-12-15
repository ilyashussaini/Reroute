import { expect, test, type Locator, type Page } from '@playwright/test';
import type { Recovery, Scenario } from '../src/api';

const scenarioSelect = (page: Page) => page.getByRole('combobox', { name: 'Scenario', exact: true });
const compare = (page: Page) => page.getByRole('button', { name: 'Compare both' });
const metric = (page: Page, name: string) => page.getByRole('row', {
  name: new RegExp('^' + name + ' '),
}).getByRole('cell');

async function run(page: Page, label = 'Compare both'): Promise<Recovery> {
  const response = page.waitForResponse((r) => r.url().endsWith('/recover') && r.ok());
  await page.getByRole('button', { name: label, exact: true }).click();
  return (await response).json();
}

test.beforeEach(async ({ page }) => {
  await page.goto('/');
  await expect(scenarioSelect(page).locator('option')).toHaveCount(6);
});

test('real comparison, keyboard map selection, timeline and shared seat capacity', async ({ page }) => {
  await page.getByRole('button', { name: 'OMA · Omaha' }).locator('.airport-code').click();
  await expect(page.getByRole('combobox', { name: 'Flights at OMA · Omaha' })).toHaveValue('I1');
  await page.getByRole('button', { name: 'DEN to ORD, 2 legs, available' }).press('Enter');
  const routeFlights = page.getByRole('combobox', { name: 'Flights from DEN to ORD' });
  await expect(routeFlights.locator('option')).toHaveText([
    'C1 · DEN → ORD', 'F1 · DEN → ORD', 'F2 · DEN → ORD',
  ]);
  await expect(routeFlights).toHaveValue('F1');

  const result = await run(page);
  await expect(metric(page, 'Rebooked')).toHaveText(['3', '4']);
  await expect(page.getByText(/Mean delay rose/)).toBeVisible();
  await expect(page.getByText('Optimal for retained routes')).toBeVisible();
  const optimized = result.results.optimized!;
  const passenger = Object.entries(optimized.assignments).find(([, legs]) => legs.length === 2)![0];
  await page.getByRole('combobox', { name: 'Passenger', exact: true }).selectOption(passenger);
  await expect(page.locator('[data-highlighted="true"]')).toHaveCount(2);
  await expect(page.getByText('40 min layover at ORD')).toBeVisible();

  await page.getByRole('button', { name: 'ORD · Chicago' }).press('Enter');
  const flight = page.getByRole('combobox', { name: /Flights at ORD/ });
  const data: Scenario = await (await page.request.get('/scenarios/hub')).json();
  for (const f of data.flights.filter((f) => f.origin === 'ORD' || f.destination === 'ORD')) {
    await flight.selectOption(f.id);
    const remaining = optimized.remaining_capacity[f.id];
    const inspector = page.getByRole('region', { name: 'Flight inspector' });
    await expect(inspector.getByText(`${f.seats - remaining} used`)).toBeVisible();
    await expect(inspector.getByText(`${remaining} remaining`)).toBeVisible();
    const assigned = Object.entries(optimized.assignments).filter(([, legs]) => legs.includes(f.id));
    await expect(inspector.locator('.shared button')).toHaveText(assigned.map(([id]) => id));
  }
  await page.getByRole('button', { name: 'Greedy', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('showing Greedy');
  await page.getByRole('button', { name: 'Reset results' }).click();
  await expect(page.locator('[data-highlighted="true"]')).toHaveCount(0);
  await expect(page.getByRole('link', { name: 'View recovery results' })).toHaveCount(0);
});

test('every scenario runs, including the historical replay and unreachable flights', async ({ page }) => {
  for (const id of ['abundant', 'competition', 'greedy-trap', 'bts-replay', 'unreachable']) {
    await scenarioSelect(page).selectOption(id);
    await expect(page.getByText('No recovery run yet')).toBeVisible();
    const result = await run(page);
    expect(result.scenario_id).toBe(id);
    if (id === 'bts-replay') {
      await expect(page.getByText(/retrospective replay uses final flags/)).toBeVisible();
      await expect(metric(page, 'Rebooked')).toHaveText(['5', '5']);
    }
  }
  await expect(metric(page, 'Mean arrival delay')).toHaveText(['—', '—']);
  await expect(page.getByText(/no eligible itinerary/)).toBeVisible();
  await expect(page.getByText('Optimal · no eligible candidates')).toBeVisible();
  await expect(page.getByText(/budget expired|greedy fallback/i)).toHaveCount(0);
});

test('validates controls and reports backend errors without keeping old results', async ({ page }) => {
  await expect(compare(page)).toBeEnabled();
  const limit = page.getByRole('spinbutton', { name: 'Candidate limit' });
  await limit.fill('251');
  await compare(page).click();
  expect(await limit.evaluate((element: HTMLInputElement) => element.validity.rangeOverflow)).toBe(true);
  await expect(page.getByText('No recovery run yet')).toBeVisible();
  await limit.fill('25');
  await page.route('**/scenarios/hub/recover', (route) => route.fulfill({
    status: 422, json: { detail: [{ loc: ['body', 'candidate_limit'], msg: 'Enter a permitted limit' }] },
  }));
  await compare(page).click();
  await expect(page.getByRole('alert')).toContainText('candidate limit');
  await page.unroute('**/scenarios/hub/recover');
  for (const [status, detail] of [
    [422, 'Public demo limits are 25 candidates and 5 solver seconds.'],
    [503, 'The demo is running another recovery. Try again shortly.'],
    [429, 'Demo recovery limit reached. Try again in a minute.'],
  ] as const) {
    await page.route('**/scenarios/hub/recover', (route) => route.fulfill({ status, json: { detail } }));
    await compare(page).click();
    await expect(page.getByRole('alert')).toHaveText(detail);
    await page.unroute('**/scenarios/hub/recover');
  }
  await page.route('**/scenarios/hub/recover', (route) => route.abort());
  await compare(page).click();
  await expect(page.getByRole('alert')).toContainText('Backend unavailable');
});

for (const change of ['scenario', 'configuration'] as const) {
  test(`discarded delayed run after changing ${change}`, async ({ page }) => {
    let release!: () => void;
    let ready!: () => void;
    const gate = new Promise<void>((resolve) => { release = resolve; });
    const started = new Promise<void>((resolve) => { ready = resolve; });
    await page.route('**/scenarios/hub/recover', async (route) => {
      const response = await route.fetch();
      ready();
      await gate;
      await route.fulfill({ response }).catch(() => {}); // Browser may already have aborted.
    });
    await compare(page).click();
    await started;
    await expect(page.getByRole('status')).toContainText('Running');
    if (change === 'scenario') await scenarioSelect(page).selectOption('bts-replay');
    else await page.getByRole('spinbutton', { name: 'Candidate limit' }).fill('3');
    release();
    await page.unrouteAll({ behavior: 'wait' });
    await expect(page.getByText('No recovery run yet')).toBeVisible();
    const result = await run(page);
    expect(result.scenario_id).toBe(change === 'scenario' ? 'bts-replay' : 'hub');
  });
}

test('real time-limit fallback and individual strategies', async ({ page }) => {
  await page.getByRole('spinbutton', { name: 'Solver limit (s)' }).fill('0.000000000001');
  const result = await run(page, 'Run CP-SAT');
  expect(result.results.optimized?.solver.optimal).toBe(false);
  expect(result.results.optimized?.solver.assignment_source).toBe('greedy');
  expect(result.results.optimized?.solver.phases).toEqual([]);
  await expect(page.getByText('UNKNOWN', { exact: true })).toBeVisible();
  await expect(page.getByText('Solver budget expired before search started')).toBeVisible();
  await expect(page.getByText('Assignments from greedy fallback')).toBeVisible();
  await expect(page.getByRole('status')).toContainText('showing Greedy fallback');
  await run(page, 'Run greedy');
  await expect(page.getByText('Deterministic baseline')).toBeVisible();
});

test('attributes an unfinished search and preserves a proven recovery objective', async ({ page }) => {
  const url = '**/scenarios/hub/recover';
  await page.route(url, async (route) => {
    const response = await route.fetch();
    const report: Recovery = await response.json();
    const result = report.results.optimized!;
    report.results.optimized = {
      ...report.results.greedy!,
      solver: { ...result.solver, status: 'UNKNOWN', optimal: false, assignment_source: 'greedy',
        phases: [{ objective: 'recover_passengers', status: 'UNKNOWN' }] },
    };
    await route.fulfill({ response, json: report });
  });
  await run(page);
  await expect(page.getByText('Search ended · optimality unproven')).toBeVisible();
  await expect(page.getByText('Assignments from greedy fallback')).toBeVisible();
  await page.unroute(url);
  await page.route(url, async (route) => {
    const response = await route.fetch();
    const report: Recovery = await response.json();
    const solver = report.results.optimized!.solver;
    solver.status = 'UNKNOWN';
    solver.optimal = false;
    solver.phases[1].status = 'UNKNOWN';
    await route.fulfill({ response, json: report });
  });
  await run(page);
  await expect(page.getByText('Recovery proven · delay unproven')).toBeVisible();
  await expect(page.getByText(/greedy fallback/i)).toHaveCount(0);
});

test('inspector availability follows the active strategy capacity', async ({ page }) => {
  const flight = page.getByRole('combobox', { name: 'Flight leg' });
  const inspector = page.getByRole('region', { name: 'Flight inspector' });
  await expect(inspector.getByText('Canceled', { exact: true })).toBeVisible();
  await flight.selectOption('F3');
  await expect(inspector.getByText('Available for recovery')).toBeVisible();
  await expect(inspector.getByText('1 remaining')).toBeVisible();
  await run(page);
  await expect(inspector.getByText('Fully allocated')).toBeVisible();
  await expect(inspector.getByText('0 remaining')).toBeVisible();
  await page.getByRole('button', { name: 'Greedy', exact: true }).click();
  await expect(inspector.getByText('Available for recovery')).toBeVisible();
  await expect(inspector.getByText('1 remaining')).toBeVisible();
  await flight.selectOption('I1');
  await expect(inspector.getByText('No recovery seats', { exact: true })).toBeVisible();
});

test.describe('touch map', () => {
  test.use({ hasTouch: true, isMobile: true });

  async function tapCenter(page: Page, target: Locator) {
    await target.scrollIntoViewIfNeeded();
    const box = (await target.boundingBox())!;
    await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
  }

  async function tapRoute(page: Page, route: Locator, allowOffCenter = false) {
    await route.scrollIntoViewIfNeeded();
    const point = await route.locator('.route-hit').evaluate((path: SVGPathElement, offCenter) => {
      const length = path.getTotalLength();
      const screen = path.getScreenCTM()!;
      // Where routes cross, tap the exposed portion with the most clearance.
      const fractions = offCenter ? Array.from({ length: 17 }, (_, i) => 0.1 + i * 0.05) : [0.5];
      const target = path.parentElement;
      let best: { x: number; y: number; clearance: number } | undefined;
      for (const fraction of fractions) {
        const { x, y } = path.getPointAtLength(length * fraction).matrixTransform(screen);
        if (!offCenter) return { x, y };
        if (document.elementFromPoint(x, y)?.closest('.map-route') !== target) continue;
        const clearance = [2, 4, 6, 8].filter((radius) =>
          [[radius, 0], [-radius, 0], [0, radius], [0, -radius]].every(([dx, dy]) => {
            const neighbor = document.elementFromPoint(x + dx, y + dy)?.closest('[role="button"]');
            return !neighbor || neighbor === target;
          }),
        ).length;
        if (!best || clearance > best.clearance) best = { x, y, clearance };
      }
      return best ?? null;
    }, allowOffCenter);
    expect(point, await route.getAttribute('aria-label') ?? 'Plotted route').not.toBeNull();
    if (!point) return;
    await page.touchscreen.tap(point.x, point.y);
  }

  test('OMA label, marker and plotted leg work before and after recovery', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const airport = page.getByRole('button', { name: 'OMA · Omaha' });
    const route = page.getByRole('button', { name: 'OMA to DEN, 1 leg, operating with no recovery seats' });
    const omaFlights = page.getByRole('combobox', { name: 'Flights at OMA · Omaha' });
    const plottedFlight = page.getByRole('combobox', { name: 'Flights from OMA to DEN' });

    for (const recovered of [false, true]) {
      if (recovered) await run(page);
      await tapCenter(page, airport.locator('.airport-code'));
      await expect(omaFlights).toHaveValue('I1');
      await tapRoute(page, route);
      await expect(plottedFlight).toHaveValue('I1');
      await tapCenter(page, airport.locator('.airport-dot'));
      await expect(omaFlights).toHaveValue('I1');
      await tapRoute(page, route);
      await expect(plottedFlight).toHaveValue('I1');
    }
  });

  for (const width of [320, 390, 430]) {
    test(`airport labels and routes are touch-selectable at ${width}px in every scenario`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      const map = page.getByRole('group', { name: 'Geographic flight network' });
      for (const id of ['hub', 'abundant', 'competition', 'unreachable', 'greedy-trap', 'bts-replay']) {
        if (id !== 'hub') await scenarioSelect(page).selectOption(id);
        await expect(map).toBeVisible();
        for (const recovered of [false, true]) {
          if (recovered) {
            await run(page);
            await expect(page.getByRole('link', { name: 'View recovery results' })).toBeVisible();
          }
          for (const airport of await map.locator('.map-airport').all()) {
            const name = await airport.getAttribute('aria-label');
            const flights = page.getByRole('combobox', { name: `Flights at ${name}`, exact: true });
            if (await flights.isVisible()) await page.getByRole('button', { name: 'Show all flights' }).click();
            await tapCenter(page, airport.locator('.airport-code'));
            await expect(flights, `${id} airport ${name}`).toBeVisible();
          }
          for (const route of await map.locator('.map-route').all()) {
            const label = (await route.getAttribute('aria-label'))!;
            await tapRoute(page, route, true);
            await expect(page.getByRole('combobox', { name: `Flights from ${label.split(',')[0]}`, exact: true })).toBeVisible();
            await expect(route, `${id} route ${label}`).toHaveAttribute('aria-pressed', 'true');
          }
        }
      }
    });
  }
});

test('shows empty passenger and delay fields for a zero-demand response', async ({ page }) => {
  await page.route('**/scenarios/hub', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), passengers: [] } });
  });
  await page.route('**/scenarios/hub/recover', async (route) => {
    const response = await route.fetch();
    const report: Recovery = await response.json();
    for (const result of Object.values(report.results)) {
      result.assignments = {};
      result.unassigned = [];
      result.metrics = { affected: 0, recovered: 0, unassigned: 0, recovery_percent: null,
        mean_delay_minutes: null, p95_delay_minutes: null, total_delay_minutes: 0, capacity_violations: 0 };
    }
    const scenario: Scenario = await (await page.request.get('/scenarios/hub')).json();
    for (const result of Object.values(report.results)) {
      result.remaining_capacity = Object.fromEntries(scenario.flights.map((f) => [f.id, f.seats]));
    }
    await route.fulfill({ response, json: report });
  });
  await page.reload();
  await expect(page.getByText('No affected passengers in this scenario.')).toBeVisible();
  await run(page);
  await expect(metric(page, 'Recovery rate')).toHaveText(['—', '—']);
});

test('reports infeasible solver evidence without an optimality claim', async ({ page }) => {
  await page.route('**/scenarios/unreachable/recover', async (route) => {
    const response = await route.fetch();
    const report: Recovery = await response.json();
    report.results.optimized!.solver = { ...report.results.optimized!.solver, optimal: false, status: 'INFEASIBLE' };
    await route.fulfill({ response, json: report });
  });
  await scenarioSelect(page).selectOption('unreachable');
  await run(page, 'Run CP-SAT');
  await expect(page.getByText('Solver reported infeasible')).toBeVisible();
  await expect(page.getByText('Optimal for retained routes')).toHaveCount(0);
});

for (const width of [1440, 390]) {
  test(`usable layout at ${width}px with a real result`, async ({ page }) => {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 1050 });
    const result = await run(page);
    const id = Object.entries(result.results.optimized!.assignments).find(([, legs]) => legs.length === 2)![0];
    await page.getByRole('combobox', { name: 'Passenger', exact: true }).selectOption(id);
    await page.getByRole('combobox', { name: 'Flight leg' }).selectOption('F1');
    await expect(page.locator('[data-highlighted="true"]')).toHaveCount(2);
    await expect(page.getByRole('region', { name: 'Flight inspector' }).getByText('1 used')).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    if (process.env.REROUTE_SCREENSHOTS) {
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: `../docs/dashboard-${width === 390 ? 'mobile' : 'desktop'}.png`, fullPage: true });
    }
    await page.getByRole('link', { name: 'View recovery results' }).press('Enter');
    await expect(page.getByRole('heading', { name: 'Recovery comparison' })).toBeFocused();
    await expect(page.getByRole('heading', { name: 'Recovery comparison' })).toBeInViewport();
  });
}
