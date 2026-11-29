// Runs inside the isolated container. Return observed values to the worker for comparison.
import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

let data = '';
for await (const chunk of process.stdin) data += chunk;
const { action, input, module: moduleName, function: fn, args = [] } = JSON.parse(data);

async function load(file) {
  return import(pathToFileURL(path.resolve(file)).href);
}

async function preview() {
  const { build } = await import('vite');
  const { default: vue } = await import('@vitejs/plugin-vue');
  const output = await build({
    root: process.cwd(), configFile: false, envFile: false, publicDir: false,
    base: './', plugins: [vue()], logLevel: 'silent',
    build: { write: false, assetsInlineLimit: 1024 * 1024, rollupOptions: { output: { inlineDynamicImports: true } } },
  });
  const dir = process.argv[2];
  let size = 0;
  for (const entry of output.output) {
    const target = path.resolve(dir, entry.fileName);
    if (!target.startsWith(dir + path.sep)) throw new Error('预览资源路径无效');
    const content = entry.type === 'chunk' ? entry.code : entry.source;
    size += Buffer.byteLength(content);
    if (size > 4 * 1024 * 1024) throw new Error('预览产物超过 4 MiB');
    await fs.mkdir(path.dirname(target), { recursive: true });
    await fs.writeFile(target, content);
  }
}

async function observe() {
  if (action === 'preview') return preview();
  if (action === 'published_checks') {
    // Run the immutable author's permission-contract tests in the disposable grading copy.
    const { spawnSync } = await import('node:child_process');
    const testFile = 'tests/codelab-contract.test.ts';
    await fs.mkdir('tests', {recursive: true});
    await fs.writeFile(testFile, input.source);
    // Vite creates its bundled config cache beside the config's node_modules.
    // Keep that cache in the disposable working copy, not in the read-only image.
    const config = '.codelab-vitest.config.mjs';
    await fs.copyFile('/opt/codelab/js/vitest.config.mjs', config);
    const run = spawnSync('/opt/codelab/js/node_modules/.bin/vitest',
      ['run', '--config', config, '--maxWorkers=1', '--minWorkers=1', testFile],
      {stdio: 'ignore'});
    return run.status === 0;
  }
  if (action === 'call') {
    const base = moduleName.split('.').join('/');
    // A private JSON case calls an exported function with positional arguments.
    const file = await fs.access(base + '.ts').then(() => base + '.ts', () => base + '.js');
    return (await load(file))[fn](...args);
  }
  if (action === 'ticket') {
    const { updateTicket } = await load('src/tickets.ts');
    const original = structuredClone(input.ticket);
    let ticket = original;
    try {
      for (const change of input.steps) ticket = updateTicket(ticket, change);
      return ['ok', ticket.status, ticket.assignee, JSON.stringify(original) === JSON.stringify(input.ticket)];
    } catch {
      return ['rejected', JSON.stringify(original) === JSON.stringify(input.ticket)];
    }
  }
  if (action === 'document') {
    const {readDocument} = await load('src/documents.ts');
    try { return (await readDocument(input.id, input.actor)).id; }
    catch (e) { return String(e.message); }
  }
  if (action === 'notify') {
    const {notify} = await load('src/notify.ts');
    let calls = 0;
    try {
      const result = await notify(input.channel, input.message, async () => {
        const fault = input.outcomes[calls++];
        if (fault !== 'ok') throw Object.assign(new Error('delivery'), { permanent: fault === 'permanent' });
      });
      return [result.delivered, calls];
    } catch { return [false, calls]; }
  }
  if (action === 'search') {
    const {createSearch} = await load('src/search.ts');
    let resolveSlow;
    const slow = new Promise(resolve => { resolveSlow = resolve; });
    const app = createSearch(q => {
      if (q === 'slow') return slow;
      if (q === 'broken') return Promise.reject(new Error('offline'));
      return Promise.resolve(q ? [q] : []);
    });
    const search = q => Promise.resolve().then(() => app.search(q)).catch(() => {});
    if (input[0] === 'slow') {
      const first = search('slow');
      await Promise.resolve();
      await search(input[1]);
      resolveSlow(['outdated']);
      await first;
    } else {
      for (const q of input) await search(q);
    }
    return [app.state.items, app.state.loading, Boolean(app.state.error)];
  }
  if (action === 'booking') {
    const {register, cancel} = await load('src/booking.ts');
    let rows = [];
    for (const [op, user] of input.steps) {
      try { rows = op === 'join' ? register(rows, user, input.capacity) : cancel(rows, user); }
      catch { /* A rejected duplicate leaves the previous booking list in force. */ }
    }
    return rows.filter(r => r.status !== 'cancelled').map(r => [r.user, r.status]);
  }
  if (action === 'request') {
    const {request} = await load('src/client.ts');
    const controller = new AbortController();
    let calls = 0;
    const fake = async () => {
      const response = input.responses[calls++];
      if (response === 'abort') { controller.abort(); throw new DOMException('aborted', 'AbortError'); }
      if (response === 'network') throw new TypeError('offline');
      return new Response(null, {status: response || 503});
    };
    try {
      const response = await request('/fixture', {method: input.method, signal: controller.signal}, fake);
      return [response.status, calls];
    } catch { return [null, calls]; }
  }
  if (action === 'release') {
    const {rollbackTarget} = await load('src/releases.ts');
    try { return (await rollbackTarget(input.current, input.history))?.id ?? null; }
    catch { return null; }
  }
  if (action === 'metrics') {
    const {summarize} = await load('src/metrics.ts');
    const rows = structuredClone(input.orders);
    const values = input.months.map(month => summarize(rows, month));
    return [values, JSON.stringify(rows) === JSON.stringify(input.orders)];
  }
  throw new Error('未知的项目评测操作');
}

const result = await observe();
if (action !== 'preview') console.log(JSON.stringify(result ?? null));
