// Open an isolated local browser session using this workspace's operator access.
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname, '..');
const {chromium} = require(path.join(root, '.local', 'ui', 'node_modules', 'playwright'));

async function main() {
  const edge = path.join(process.env['ProgramFiles(x86)'], 'Microsoft', 'Edge', 'Application', 'msedge.exe');
  const browser = await chromium.launch({executablePath: edge, headless: false});
  try {
    const context = await browser.newContext({viewport: null});
    const secret = JSON.parse(execFileSync('kubectl', [
      '--kubeconfig', '.local/witness.kubeconfig', '--context', 'kind-witness',
      '-n', 'monitoring', 'get', 'secret', 'monitoring-grafana', '-o', 'json',
    ], {cwd: root, encoding: 'utf8'}));
    const password = Buffer.from(secret.data['admin-password'], 'base64').toString();
    const login = await context.request.post('http://localhost:3000/login', {
      data: {user: 'admin', password},
    });
    if (!login.ok()) throw new Error('Grafana sign-in failed. Check the local monitoring secret.');
    const credentials = JSON.parse(fs.readFileSync(path.join(root, '.local', 'access.json'), 'utf8').replace(/^\uFEFF/, ''));
    const studio = await context.newPage();
    await studio.goto('http://localhost:8010/lab');
    await studio.locator('#credential').fill(credentials.FINOPS_REVIEWER_TOKEN);
    await studio.waitForFunction(() => document.body.dataset.ready && Boolean(document.querySelector('#before').href));
    const project = await context.newPage();
    await project.goto('http://localhost:8000');
    for (const id of ['before', 'after']) {
      const url = new URL(await studio.locator('#'+id).getAttribute('href'));
      if (url.origin !== 'http://localhost:3000') throw new Error('Unexpected dashboard origin.');
      const tab = await context.newPage();
      await tab.goto(url.href);
      await tab.getByText('CPU requested · millicores', {exact: true}).first().waitFor({timeout: 45000});
      const displayed = new URL(tab.url());
      const timestamp = value => /^\d+$/.test(value) ? Number(value) : Date.parse(value);
      if (['from','to'].some(key => timestamp(displayed.searchParams.get(key)) !== timestamp(url.searchParams.get(key)))) {
        throw new Error('Grafana changed the recorded time range.');
      }
      await tab.evaluate(stage => {document.title = 'Grafana ' + stage + ' | Reserve';}, id);
    }
    await studio.bringToFront();
    console.log('Studio, project and both authenticated Grafana tabs are open. Close the browser to end the presentation session.');
    await new Promise(resolve => browser.once('disconnected', resolve));
  } finally {
    await browser.close();
  }
}

main().catch(error => {console.error(error.message);process.exitCode=1});
