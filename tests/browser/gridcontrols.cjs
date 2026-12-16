const assert = require('node:assert/strict');

module.exports = async ({ p, open, click, wait, idle, state, finish, capture }) => {
  if (!(await p.evaluate(() => current && !current.end))) await open('stack_blocks');
  await idle();
  const initial = await state();
  const check = (e) => assert.equal(e, true);
  const grid = '.screens .tableGrid';
  assert.equal(await p.locator(grid).isVisible(), false);
  await click('#gridToggle');
  check(await p.locator(grid).isVisible());
  assert.equal(await p.locator('.screens canvas').count(), 3);
  await capture('grid-en');
  await click('.screens canvas');
  check(await p.locator('#zoom .tableGrid').isVisible());
  await p.keyboard.press('Escape');
  await click('.screens figure:nth-child(2) canvas');
  assert.equal(await p.locator('#zoom .tableGrid').isVisible(), false);
  await p.keyboard.press('Escape');
  await p.reload();
  await idle();
  check(await p.locator(grid).isVisible());
  await click('header [data-lang=zh]');
  assert.equal(await p.locator('[data-shortcut]').count(), 30);
  assert.equal(await p.locator('#motion,#feedback,#target,aside .heading .mono').count(), 0);
  assert(!/link6|已暂停|勾选后随位姿执行/i.test(await p.locator('aside').innerText()));
  const limits = async () =>
    p.locator('#both input').evaluateAll((els) => els.map((e) => [+e.min, +e.max]));
  assert.deepEqual(await limits(), [
    [0, 100],
    [0, 100],
  ]);
  assert.equal(await p.locator('#mode,#pivot,#unit,#jointLines,#sendleft,#sendright').count(), 0);
  for (const [width, height] of [
    [1280, 720],
    [1500, 1000],
    [1920, 1080],
  ]) {
    await p.setViewportSize({ width, height });
    const view = await p.locator('.view').boundingBox(),
      log = await p.locator('.journal').boundingBox();
    assert(Math.abs(view.y + view.height - log.y - log.height) < 1 && log.x > view.x);
    assert(Math.abs(height - log.y - log.height - 10) < 1);
    const area = await p.locator('#workspace').boundingBox();
    assert(Math.abs(log.width - area.width * 0.3649) < 1);
    assert(Math.abs(log.height - Math.min(area.height * 0.3686, area.height - 448)) < 1);
  }
  await p.setViewportSize({ width: 1500, height: 1000 });
  for (const id of ['distanceRange', 'angleRange']) {
    for (const v of [2, 5, 10, 20, 50]) {
      await click('[data-range=' + id + '] [data-preset="' + v + '"]');
      assert.equal(await p.inputValue('#' + id), String(v));
      assert.equal(await p.locator('output[for=' + id + ']').innerText(), String(v));
    }
    const box = await p.locator('#' + id).boundingBox();
    await p.mouse.move(box.x + box.width * 0.8, box.y + box.height / 2);
    await p.mouse.down();
    await p.mouse.move(box.x + box.width * 0.25, box.y + box.height / 2, { steps: 10 });
    await p.mouse.up();
    assert(
      Math.abs(Number(await p.inputValue('#' + id)) - 3.5) < 0.11,
      await p.inputValue('#' + id),
    );
    await p.locator('#' + id).focus();
    await p.keyboard.press('ArrowRight');
    assert(Math.abs(Number(await p.inputValue('#' + id)) - 3.6) < 0.11);
    await click('[data-range=' + id + '] [data-preset="2"]');
  }
  console.log('grid, zoom, limits, drag and presets passed');
  await p.evaluate(() => {
    window.keyHits = [];
    window.intercept = (e) => {
      const btn = e.target.closest('[data-flip],[data-jog]');
      if (!btn) return;
      e.stopImmediatePropagation();
      e.preventDefault();
      window.keyHits.push(
        (btn.closest('.right') ? 'right' : 'left') +
          ':' +
          (btn.dataset.jog || 'flip' + btn.dataset.flip),
      );
    };
    document.addEventListener('click', intercept, true);
  });
  for (const code of [
    '1',
    '2',
    '3',
    '4',
    '5',
    '6',
    'z',
    'x',
    'c',
    '7',
    '8',
    '9',
    '0',
    '-',
    '=',
    'b',
    'n',
    'm',
  ])
    await p.keyboard.press(code);
  assert.deepEqual(
    await p.evaluate(() => keyHits),
    ['left', 'right'].flatMap((s) => ['R-', 'R+', 'P-', 'P+', 'W-', 'W+'].map((a) => s + ':' + a)),
  );
  await p.evaluate(() => document.removeEventListener('click', intercept, true));
  assert.equal((await state()).step, initial.step);
  console.log('12 rotation shortcuts passed, no flips');
  const snapshot = () =>
    p
      .locator('aside')
      .evaluate((el) => [
        el.innerText,
        el.offsetHeight,
        ...[...el.querySelectorAll('input')].map((x) => x.value),
      ]);
  const before = await snapshot();
  await click('[data-side=left][data-jog="Z+"]');
  const a = await finish();
  assert.equal(a.cmd, initial.cmd + 1);
  assert.deepEqual(await snapshot(), before);
  await p.keyboard.press('6');
  const b = await finish();
  assert.equal(b.cmd, initial.cmd + 2);
  assert.deepEqual(await snapshot(), before);
  assert.equal((await p.locator('#events details').count()) >= 2, true);
  await click('#events summary');
  assert((await p.locator('#events').innerText()).includes('L XYZRPW ['));
  await capture('grid-zh');
  await click('#events summary');
  await click('#gridToggle');
  assert.equal(await p.locator(grid).isVisible(), false);
  await capture('grid-off');
  await click('#keyConfig');
  assert.equal(await p.locator('[data-bind*="flip"], [data-flip]').count(), 0);
  await click('[data-bind="left:R-"]');
  await p.keyboard.press('Backspace');
  await click('#keys .close');
  await p.reload();
  await idle();
  assert.equal(await p.locator('.panel.left [data-jog="R-"]').getAttribute('data-shortcut'), null);
  await p.evaluate(() =>
    localStorage.setItem(
      'ruaweb-keymap-v1',
      JSON.stringify({
        enabled: true,
        map: { 'left:Y+': 'KeyZ', 'left:flip3': 'KeyX', 'right:R+': 'KeyT' },
      }),
    ),
  );
  await p.reload();
  await idle();
  assert.equal(await p.evaluate(() => bindings['left:flip3']), undefined);
  assert.equal(await p.evaluate(() => bindings['left:grip0']), 'KeyX');
  assert.equal(await p.evaluate(() => bindings['left:grip100']), undefined);
  assert.equal(await p.locator('.panel.right [data-jog="R+"]').getAttribute('data-shortcut'), 'T');
  assert.equal(await p.locator('.panel.left [data-jog="Y+"]').getAttribute('data-shortcut'), 'Z');
  await click('#keyConfig');
  await click('#defaults');
  await click('#keys .close');
  console.log('real motion, stable controls, logs, persist and rebind passed');
};
