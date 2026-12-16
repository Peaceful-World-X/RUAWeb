// Run on an idle test service. Exercises native Pro selection, reset and reconnection.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

async function test(browser, port) {
  assert(Number.isInteger(port) && port > 0 && port <= 65535, 'Pass an isolated test port');
  const page = await browser.newPage({ viewport: { width: 1440, height: 940 } });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const base = 'http://127.0.0.1:' + port + '/';
  const out = path.resolve(__dirname, '../../runtime/playwright', String(port));
  fs.mkdirSync(out, { recursive: true });
  const capture = (name) => page.screenshot({ path: path.join(out, name + '.png') });
  const wait = (fn, arg) => page.waitForFunction(fn, arg, { timeout: 45000 });
  const click = (sel) => page.locator(sel).first().click({ timeout: 10000 });
  try {
    await page.goto(base + '?sim=liberopro');
    await wait(() => connected && !busy && (!config || fatal || current));
    if (!(await page.isVisible('#picker'))) await click('#pick');
    await click('[data-platform="liberopro"]');
    await wait(() => document.querySelectorAll('#catalog .runnable').length === 40);
    await page.selectOption('#proSplit', 'Held-out evaluation');
    await wait(() => document.querySelectorAll('#catalog .runnable').length === 8);
    await page.selectOption('#proSplit', 'Training');
    await wait(() => document.querySelectorAll('#catalog .runnable').length === 32);
    await click('[data-task="libero_spatial-1"]');
    assert.equal(await page.locator('#seed').getAttribute('max'), '49');
    assert.equal(await page.locator('#proCase option[value=D19]').count(), 0);
    assert.equal(
      await page.locator('#proCase option').count(),
      await page.evaluate(() => benchmarks.liberopro.cases[selected].length),
    );
    await page.selectOption('#proCase', 'S16');
    await page.selectOption('#standard', 'yes');
    assert.equal(await page.inputValue('#proCase'), 'S16');
    await capture('liberopro-cases');
    const open = async (sel) => {
      const old = await page.evaluate(() => episode);
      await click(sel);
      await wait(
        (prev) => episode !== prev && !busy && (fatal || (current && waiting === null)),
        old,
      );
      const result = await page.evaluate(() => ({
        config,
        fatal,
        detail: current?.detail,
        step: current?.step,
        views: current?.views,
        camera: !!current?.camera,
        last: last?.message,
      }));
      assert(!result.fatal && result.step === 0 && result.views.length === 3);
      return result;
    };
    let scene = await open('#open');
    assert(
      scene.config.proCase === 'S16' &&
        scene.config.standard &&
        !scene.camera &&
        scene.detail.includes('S16'),
    );
    await click('[data-side=left][data-jog="Z+"]');
    await wait(() => !busy && current.step > 0 && waiting === null);
    await capture('liberopro-perturbed');
    await click('header [data-lang=zh]');
    scene = await open('#reset');
    assert.equal(scene.config.proCase, 'S16');
    await page.reload();
    await wait(() => connected && current?.step === 0 && config?.proCase === 'S16');
    await click('#pick');
    await wait(() => $('proCase').value === 'S16');
    await page.selectOption('#proCase', 'D01');
    scene = await open('#open');
    assert(scene.config.proCase === 'D01' && scene.camera && scene.detail.includes('D01'));
    await click('#pick');
    await click('[data-platform="libero"]');
    await wait(() => document.querySelectorAll('#catalog .runnable').length === 130);
    assert(await page.isHidden('#proCase'));
    scene = await open('#open');
    assert(!scene.config.proCase && scene.config.platform === 'libero' && scene.camera);
    assert.deepEqual(errors, []);
    console.log(
      'PASS Pro case selector, training/evaluation, reconnect, reset, dynamic case, classic',
    );
  } catch (e) {
    console.error(
      errors,
      await page
        .locator('body')
        .innerText()
        .then((t) => t.slice(-600)),
    );
    await capture('libero-error');
    throw e;
  } finally {
    await page.close();
  }
}
(async () => {
  const browser = await (process.env.RUA_BROWSER
    ? require(process.env.RUA_BROWSER).launch()
    : require('playwright').chromium.launch());
  try {
    await test(browser, Number(process.argv[2]));
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
