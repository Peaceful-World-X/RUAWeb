// Read-only picker regression. Does not launch an episode or open a controller.
const assert = require('node:assert/strict');
const port = Number(process.argv[2]);
assert(
  Number.isInteger(port) && port > 0 && port <= 65535,
  'Usage: node tests/browser/twin-preview.cjs PORT [--all]',
);
const root = 'http://127.0.0.1:' + port + '/?catalog=twin';

async function check(browser) {
  const page = await browser.newPage({ viewport: { width: 1512, height: 945 } });
  const errors = [],
    sockets = [],
    videos = new Set();
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('websocket', (ws) => sockets.push(ws.url()));
  page.on('request', (r) => {
    if (r.url().endsWith('.webm')) videos.add(r.url());
  });
  page.setDefaultTimeout(10000);
  const loc = (s) => page.locator(s);
  const play = () =>
    page.waitForFunction(() => {
      const v = document.getElementById('previewVideo');
      return (
        v.currentSrc === v.src && !v.hidden && !v.paused && v.videoWidth > 0 && v.currentTime > 0
      );
    });
  try {
    await page.goto(root);
    await play();
    assert.equal(await loc('#picker video').count(), 1);
    assert.equal(await loc('#picker .language,#picker .appearance').count(), 0);
    assert.equal(await loc('header .language,header .appearance').count(), 2);
    assert.equal(videos.size, 1);
    assert.equal(await loc('#previewRobot').innerText(), 'ALOHA AgileX');
    assert.equal(await loc('#previewCamera').innerText(), 'world');
    assert.deepEqual(await loc('#twinMedia button').allInnerTexts(), [
      'World view',
      'Successful demo',
      'Dataset frame',
    ]);
    assert.equal(await loc('#catalog [data-task]').count(), 50);
    assert.equal(await loc('.suites .available, #catalog .runnable').count(), 0);
    assert.equal(await loc('#previewHeading').innerText(), 'Preview only');
    assert(await loc('#open').isDisabled());
    assert(await loc('#picker .footer').isHidden());
    const src = () => loc('#previewVideo').getAttribute('src');
    const world = await src();
    await loc('#worldModel').selectOption({ label: 'ARX X5' });
    await play();
    assert.notEqual(await src(), world);
    assert.equal(await loc('#previewRobot').innerText(), 'ARX X5');
    await loc('[data-media=success]').click();
    await play();
    assert.equal(await loc('#previewRobot').innerText(), 'ALOHA AgileX');
    assert(await loc('#worldModel').isHidden());
    assert(await loc('#previewCamera').isHidden());
    await loc('[data-media=frame]').click();
    assert.equal(await src(), null);
    await loc('#previewFrame').evaluate((e) => e.decode());
    assert(await loc('#previewFrame').isVisible());
    await loc('#catalog [data-task]').nth(1).click();
    await play();
    assert.equal(await loc('#previewRobot').innerText(), 'ARX X5');
    assert.equal(await loc('[data-media=world]').getAttribute('aria-pressed'), 'true');
    await loc('#search').fill('no_matching_task__');
    assert.equal(await src(), null);
    await loc('#search').fill('');
    await play();
    await loc('[data-platform=dojo]').click();
    await play();
    assert(await loc('#twinMedia').isHidden());
    assert.equal(await loc('#previewRobot').innerText(), 'ARX X5 × 2');
    await loc('[data-platform=twin]').click();
    await play();
    await loc('#picker .close').click();
    await page.waitForFunction(() => !document.getElementById('previewVideo').hasAttribute('src'));
    await loc('header [data-lang=zh]').click();
    await loc('header [data-scheme=dark]').click();
    await page.reload();
    await play();
    assert.equal(await loc('html').getAttribute('data-theme'), 'dark');
    assert.deepEqual(await loc('#twinMedia button').allInnerTexts(), [
      '全局视角',
      '成功演示',
      '数据集画面',
    ]);
    assert.equal(await loc('#previewHeading').innerText(), '仅预览');
    if (process.argv.includes('--all')) {
      const counts = await page.evaluate(async () => {
        const v = document.getElementById('previewVideo'),
          menu = document.getElementById('worldModel');
        const counts = { tasks: 0, world: 0, demos: 0, frames: 0 };
        const playback = async () => {
          const end = performance.now() + 7500;
          while (
            v.currentSrc !== v.src ||
            v.paused ||
            !v.videoWidth ||
            v.hidden ||
            v.currentTime === 0
          ) {
            if (performance.now() > end) throw Error('No playback ' + v.src);
            await new Promise((r) => setTimeout(r, 20));
          }
          if (document.querySelectorAll('#picker video[src]').length !== 1)
            throw Error('Expected one player');
        };
        for (const b of document.querySelectorAll('#catalog [data-task]')) {
          b.click();
          counts.tasks++;
          for (const opt of [...menu.options]) {
            menu.value = opt.value;
            menu.dispatchEvent(new Event('change'));
            await playback();
            if (document.getElementById('previewRobot').textContent !== opt.text)
              throw Error(opt.text);
            counts.world++;
          }
          document.querySelector('[data-media=success]').click();
          await playback();
          counts.demos++;
          document.querySelector('[data-media=frame]').click();
          await document.getElementById('previewFrame').decode();
          counts.frames++;
          if (v.hasAttribute('src')) throw Error('Video was not cleared');
        }
        return counts;
      });
      console.log('All task media', counts);
      assert.deepEqual(counts, { tasks: 50, world: 230, demos: 50, frames: 50 });
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(sockets, []);
    console.log('PASS single video, robot selection, cleanup, theme and language');
  } catch (e) {
    console.error(
      'errors',
      errors,
      await loc('#previewInfo')
        .innerText()
        .catch(() => ''),
    );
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
    await check(browser);
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
