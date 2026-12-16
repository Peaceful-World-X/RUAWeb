const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

// Use a dedicated test port. The test opens new live episodes.
async function verify(browser, port, suites) {
  assert(Number.isInteger(port) && port > 0 && port <= 65535, 'Pass an isolated test port');
  const page = await browser.newPage({ viewport: { width: 1500, height: 980 } });
  const dir = path.resolve(__dirname, '../../runtime/playwright', String(port));
  fs.mkdirSync(dir, { recursive: true });
  const capture = (name) => page.screenshot({ path: path.join(dir, name + '.png') });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const wait = (fn, v, timeout = 160000) => page.waitForFunction(fn, v, { timeout });
  const click = (selector) => page.locator(selector).first().click({ timeout: 12000 });
  const url = 'http://127.0.0.1:' + port + '/';
  try {
    await page.goto(url + '?catalog=lab');
    await wait(() => document.querySelectorAll('#catalog [data-task]').length === 120, null, 20000);
    assert.equal(await page.locator('.suites .available, #catalog .runnable').count(), 0);
    assert.equal(await page.innerText('#previewHeading'), 'Preview only');
    assert(await page.isDisabled('#open'));
    await page.goto(url);
    await wait(() => connected && !busy && (!config || current || fatal));
    const health = await (await page.request.get(url + 'health')).json();
    const expected = [
      ...(health.configs ? ['dojo'] : []),
      ...(health.twin.warm ? ['twin'] : []),
      ...Object.keys(health.benchmarks).filter((k) => health.benchmarks[k].configs),
    ];
    for (const key of suites) {
      if (!(await page.locator('#picker').isVisible())) await click('#pick');
      const flags = await page
        .locator('.suites .available')
        .evaluateAll((btns) => btns.map((b) => [b.dataset.platform, getComputedStyle(b).color]));
      assert.deepEqual(flags.map((row) => row[0]).sort(), expected.slice().sort());
      for (const [, color] of flags) {
        const [r, g, b] = color.match(/\d+/g).map(Number);
        assert(g > r && g > b, color);
      }
      await click('[data-platform="' + key + '"]');
      const caps = health.benchmarks[key];
      await wait(
        (n) => document.querySelectorAll('#catalog [data-task]').length === n,
        caps.catalog,
        20000,
      );
      assert.equal(await page.locator('#catalog .runnable').count(), caps.configs);
      if (caps.configs < caps.catalog) {
        await click('#catalog [data-task]:not(.runnable)');
        assert(await page.isDisabled('#open'));
        assert(await page.isHidden('#picker .footer'));
        assert.equal(
          await page.innerText('#previewHeading'),
          await page.evaluate(() => translated('仅预览')),
        );
        assert(await page.locator('[data-platform="' + key + '"] .availableCount').isVisible());
      }
      const single = ['libero', 'liberopro', 'lab'].includes(key);
      const id = {
        lab: 'BananaInBowlTask',
        robocoliseum: 'pick_block_color',
        liberopro: 'libero_spatial-1',
        libero:
          'pick_up_the_black_bowl_between_the_plate_and_the_ramekin_and_place_it_on_the_plate',
      }[key];
      await click('#catalog [data-task="' + id + '"].runnable');
      assert(await page.isEnabled('#open'));
      assert(await page.isVisible('#picker .footer'));
      assert.equal(
        await page.isDisabled('#standard'),
        !(await page.evaluate((k) => benchmarks[k].standard === true, key)),
      );
      await capture(key + '-picker');
      const old = await page.evaluate(() => episode);
      await click('#open');
      await wait(
        (prev) => episode !== prev && !busy && (fatal || (current && waiting === null)),
        old,
      );
      const state = () =>
        page.evaluate(() => ({
          platform: current?.platform,
          task: current?.task,
          step: current?.step,
          cmd: current?.commands,
          arms: current?.arms,
          views: current?.views,
          imgs: all('.screens canvas').map((c) => c.toDataURL('image/jpeg').length),
          score: $('score').textContent,
          fatal,
          episode,
          last,
        }));
      const start = await state();
      assert(!start.fatal && start.platform === key && start.task === id && start.step === 0);
      assert.deepEqual(Object.keys(start.arms), single ? ['left'] : ['left', 'right']);
      assert(start.imgs.length === 3 && start.imgs.every((n) => n > 5000));
      assert.equal(await page.locator('#both .panel.right').isVisible(), !single);
      assert.equal(await page.locator('#poseLine [data-side=right]').isVisible(), !single);
      assert(
        (await page.locator('#poseLine [data-side=left]').getAttribute('title')).includes('J7'),
      );
      await click('#detail');
      assert(await page.locator('#info pre').isVisible());
      await page.keyboard.press('Escape');
      await capture(key + '-live');

      // The theme switch lives in the header, outside the modal task picker.
      await click('header [data-scheme=dark]');
      const colors = await page
        .locator('.suites .available')
        .evaluateAll((btns) => btns.map((b) => getComputedStyle(b).color));
      assert.equal(colors.length, expected.length);
      for (const color of colors) {
        const [r, g, b] = color.match(/\d+/g).map(Number);
        assert(g > r && g > b, color);
      }
      await click('header [data-scheme=light]');
      await click('[data-side=left][data-jog="Z+"]');
      await wait(() => fatal || (!busy && waiting === null && current.commands > 0), null, 30000);
      const moved = await state();
      assert(!moved.fatal && !moved.last.missed && moved.step > 0, JSON.stringify(moved.last));
      await click('#advance');
      await wait((n) => !busy && current.step > n, moved.step, 12000);
      await click('[data-input=pad]');
      assert.equal(await page.locator('#padArms [data-side=right]').first().isVisible(), !single);
      await click('[data-input=vector]');
      assert(await page.isVisible('#vectors'));
      await click('[data-input=keys]');
      await page.reload();
      await wait((id) => connected && current && current.episode === id, moved.episode, 20000);
      await click('header [data-lang=zh]');
      await click('#pick');
      await capture(key + '-zh');
      console.log('PASS', key, id, (await state()).step);
    }
    assert.deepEqual(errors, []);
  } catch (e) {
    console.error(
      errors,
      await page
        .locator('body')
        .innerText()
        .then((t) => t.slice(0, 900)),
    );
    await capture('bench-error');
    throw e;
  } finally {
    await page.close();
  }
}

if (require.main === module) {
  (async () => {
    const browser = await (process.env.RUA_BROWSER
      ? require(process.env.RUA_BROWSER).launch()
      : require('playwright').chromium.launch());
    try {
      await verify(browser, Number(process.argv[2]), process.argv.slice(3));
    } finally {
      await browser.close();
    }
  })().catch((e) => {
    console.error(e);
    process.exit(1);
  });
}
