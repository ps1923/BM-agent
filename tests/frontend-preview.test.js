const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const createPreview = require('../frontend-preview.js');

test('preview uses independent example users and protects its fixture data', async () => {
  const student = createPreview();
  const teacher = createPreview('teacher');
  assert.equal((await student.request('/me')).role, 'student');
  assert.equal((await teacher.request('/me')).role, 'teacher');
  const experiments = await student.request('/experiments/mine');
  experiments[0].nodes.length = 0;
  assert.ok((await student.request('/experiments/91001')).nodes.length > 1);
});

test('preview blocks persistence, actual login, repositories and credentials', async () => {
  const preview = createPreview();
  for (const [route, method] of [
    ['/auth/login', 'POST'], ['/me/profile', 'PUT'], ['/courses', 'POST'],
    ['/student/experiments/91001/runs', 'POST'],
    ['/student/runs/97001/repository-credentials', 'POST'],
    ['/experiment-creation/sessions/preview-session/confirm', 'POST'],
  ]) {
    await assert.rejects(preview.request(route, { method }), { code: 'FRONTEND_PREVIEW_READ_ONLY' });
  }
  await assert.rejects(preview.request('/unknown'), { code: 'FRONTEND_PREVIEW_UNAVAILABLE' });
});

test('preview supports planning screens without materializing an experiment', async () => {
  const preview = createPreview();
  const session = await preview.request('/experiment-creation/sessions', { method: 'POST' });
  const root = `/experiment-creation/sessions/${session.sessionId}`;
  assert.equal((await preview.request(`${root}/messages`, { method: 'POST' })).status, 'ready_for_confirmation');
  assert.equal((await preview.request(`${root}/direction/confirm`, { method: 'POST' })).status, 'confirmed');
  await preview.request(`${root}/configuration`, { method: 'PATCH' });
  const plan = await preview.request(`${root}/plan`, { method: 'POST' });
  assert.ok(plan.nodes.length > 1);
  assert.match(plan.purpose[0], /示例/);
  await assert.rejects(preview.request(`${root}/confirm`, { method: 'POST' }));
});

test('preview respects cancelled requests', async () => {
  const controller = new AbortController();
  controller.abort();
  await assert.rejects(createPreview().request('/me', { signal: controller.signal }), { name: 'AbortError' });
});

test('deployed URLs and desktop sessions cannot activate frontend preview', () => {
  const source = fs.readFileSync(path.join(__dirname, '../frontend-preview.js'), 'utf8');
  for (const window of [
    { location: { href: 'https://school.example/?preview=1' } },
    { location: { href: 'http://192.0.2.1/?preview=1' } },
    { location: { href: 'file:///app/index.html?preview=1' }, BMDesktop: { isDesktop: true } },
  ]) {
    vm.runInNewContext(source, { window, URL });
    assert.equal(window.BMFrontendPreview, undefined);
  }
});

test('the app routes preview requests locally before any server configuration or network use', async () => {
  const source = fs.readFileSync(path.join(__dirname, '../app.js'), 'utf8');
  const start = source.indexOf('async function apiRequest(');
  const end = source.indexOf('\nasync function listDesktopWorkspaceFiles', start);
  assert.ok(start >= 0 && end > start);
  let networkCalls = 0;
  const context = vm.createContext({
    window: { BMFrontendPreview: createPreview() },
    API_BASE_URL_ERROR: 'must not reach server configuration',
    fetch: () => { networkCalls += 1; throw new Error('Network access is forbidden'); },
  });
  vm.runInContext(source.slice(start, end), context);
  assert.equal((await context.apiRequest('/me')).role, 'student');
  await assert.rejects(context.apiRequest('/unknown'), { code: 'FRONTEND_PREVIEW_UNAVAILABLE' });
  assert.equal(networkCalls, 0);
});

test('preview browser storage is separate from normal sessions', () => {
  const source = fs.readFileSync(path.join(__dirname, '../app.js'), 'utf8');
  const snippet = source.slice(source.indexOf('const STORAGE_KEYS ='), source.indexOf('let currentUser ='));
  const normal = vm.runInNewContext(`${snippet}\nSTORAGE_KEYS;`, { window: {} });
  const preview = vm.runInNewContext(`${snippet}\nSTORAGE_KEYS;`, { window: { BMFrontendPreview: { enabled: true } } });
  for (const key of Object.keys(normal)) {
    assert.notEqual(preview[key], normal[key]);
    assert.ok(preview[key].startsWith('bmhs.preview.'));
  }
});

test('plan duration formatting returns readable text without changing the selected period', () => {
  const source = fs.readFileSync(path.join(__dirname, '../app.js'), 'utf8');
  const start = source.indexOf('function formatDurationMinutes(');
  const end = source.indexOf('\nfunction applyDurationMinutes(', start);
  const context = vm.createContext({ durationHoursInput: { value: '24' } });
  vm.runInContext(source.slice(start, end), context);
  assert.equal(context.formatDurationMinutes(300), '5 小时');
  assert.equal(context.formatDurationMinutes(90), '1 小时 30 分钟');
  assert.equal(context.formatDurationMinutes(0), '0 分钟');
  assert.equal(context.durationHoursInput.value, '24');
});
