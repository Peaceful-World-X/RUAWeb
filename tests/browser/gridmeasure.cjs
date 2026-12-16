const assert = require('node:assert/strict');
// Run via tests/browser/qa.cjs on an isolated simulation. This moves both wrists.

module.exports = async ({ p, open, idle, state, finish, click, capture, wait }) => {
  const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  if (!(await p.evaluate(() => current && current.task === 'stack_blocks' && !current.step)))
    await open('stack_blocks');
  await idle();
  const before = await state();
  const check = (a, b, tol, label = 'Measurement') =>
    assert(Math.abs(a - b) < tol, label + ' ' + a + ' vs ' + b + ' tolerance ' + tol);
  const rect = (sel) => p.locator(sel).first().boundingBox();
  const main = '.screens canvas',
    area = '#gridArea',
    big = '#zoomLayer canvas';
  const plane = (v) => p.selectOption('#gridPlane', v);
  const screen = async (sel, [u, v]) => {
    const r = await rect(sel);
    return [r.x + ((u + 0.5) * r.width) / 640, r.y + ((v + 0.5) * r.height) / 480];
  };
  const marker = async () => {
    const r = await rect(area),
      m = await rect('.screens .wristMark circle');
    return [
      ((m.x + m.width / 2 - r.x) * 640) / r.width - 0.5,
      ((m.y + m.height / 2 - r.y) * 480) / r.height - 0.5,
    ];
  };
  const align = async (sel, svg) => {
    const a = await rect(sel),
      b = await rect(svg);
    for (const k in a) check(a[k], b[k], 0.05);
  };
  const checkFit = async () => {
    const r = await rect(main),
      overlay = await rect('.screens .tableGrid');
    const scale = Math.min(r.width / 640, r.height / 480);
    check(overlay.width, 640 * scale, 0.06);
    check(overlay.height, 480 * scale, 0.06);
    check(overlay.x + overlay.width / 2, r.x + r.width / 2, 0.06);
    check(overlay.y + overlay.height / 2, r.y + r.height / 2, 0.06);
    await align(area, '.screens .tableGrid');
  };
  assert(!(await p.isVisible('.screens .tableGrid')));
  await click('#gridToggle');
  assert.equal(await p.inputValue('#gridPlane'), 'auto');
  assert.match(await p.innerText('#gridInfo'), /L .*100 mm\/cell/);
  const checkAxes = async (id) => {
    const axes = await p.locator(id).evaluate((g) => {
      const z = referencePlane().z;
      return Array.from(g.querySelectorAll(':scope > path'), (path) =>
        [0, path.getTotalLength()].map((d) => {
          const pt = path.getPointAtLength(d);
          return headCamera.onPlane(pt.x - 0.5, pt.y - 0.5, z);
        }),
      );
    });
    assert.equal(axes.length, 2);
    const [[o, x], [a, y]] = axes;
    for (let i = 0; i < 2; i++) {
      check(o[i], Math.round(o[i] / 100) * 100, 0.01);
      check(a[i], o[i], 0.01);
      check(x[i] - o[i], i === 0 ? 100 : 0, 0.01);
      check(y[i] - o[i], i === 1 ? 100 : 0, 0.01);
    }
  };
  assert(await p.isVisible('#gridAxes'));
  await checkAxes('#gridAxes');
  await checkFit();
  for (const [width, height] of [
    [1920, 770],
    [1152, 1080],
    [1280, 720],
    [1500, 1000],
  ]) {
    await p.setViewportSize({ width, height });
    await checkFit();
    const r = await rect(main),
      a = await rect(area);
    if (Math.abs(a.x - r.x) > 4 || Math.abs(a.y - r.y) > 4) {
      await p.mouse.move(r.x + 2, r.y + 2);
      assert(!(await p.isVisible('#gridXY')));
    }
    await p.mouse.move(...(await screen(area, await marker())));
    assert.match(await p.innerText('#gridXY'), /X -299.5 +Y -352.3 mm/);
  }
  await capture('grid-auto-en');
  const start = await marker(),
    a = before.arms.left.pose;
  check(start[0], 82.15, 1);
  check(start[1], 353, 1);
  await click('header [data-lang=zh]');
  await click('[data-range=distanceRange] [data-preset="10"]');
  let after;
  for (let i = 0; i < 6; i++) {
    await click('[data-side=left][data-jog="X+"]');
    after = await finish();
    assert.equal(after.cmd, before.cmd + i + 1);
  }
  const end = await marker(),
    b = after.arms.left.pose;
  const moved = b[0] - a[0];
  check(moved, 60, 2);
  check(b[2], a[2], 0.2);
  const f = 288.1325,
    depth = 0.5 * (410 + b[1]) + Math.cos(Math.PI / 6) * (1308 - b[2]);
  check(((end[0] - start[0]) * depth) / f, moved, 0.25);
  await p.mouse.move(...(await screen(area, end)));
  await capture('grid-auto-zh');
  await click(main);
  const measure = async (label, a, b, expected, eps) => {
    await align(big, '#zoom .tableGrid');
    await align(big, '#zoom .ruler');
    const [x, y] = await screen(big, a),
      [xx, yy] = await screen(big, b);
    await p.mouse.click(x, y);
    await p.mouse.click(xx, yy);
    const value = await p.innerText('#measureValue');
    check(parseFloat(value.split('|')[1]), expected, eps, label);
  };
  await checkAxes('#zoomAxes');
  await measure('1x', start, end, moved, 1);
  await p.mouse.move(...(await screen(big, end)));
  await p.mouse.wheel(0, -100);
  await wait(() => $('zoomFit').textContent === '2×', null, 5000);
  await measure('2x', start, end, moved, 0.6);
  const [x, y] = await screen(big, start);
  await p.mouse.move(x, y);
  await p.mouse.down();
  await p.mouse.move(x + 185, y - 50, { steps: 8 });
  await p.mouse.up();
  await measure('2x panned', start, end, moved, 0.6);
  await p.mouse.move(...(await screen(big, end)));
  await p.mouse.wheel(0, -80);
  await wait(() => $('zoomFit').textContent === '4×', null, 5000);
  await checkAxes('#zoomAxes');
  await measure('4x', start, end, moved, 0.35);
  await capture('grid-measure-zh');
  await p.mouse.move(...(await screen(big, start)));
  await p.mouse.wheel(0, -80);
  await wait(() => $('zoomFit').textContent === '8×', null, 5000);
  await measure('8x', start, end, moved, 0.35);
  await p.mouse.wheel(0, 80);
  await wait(() => $('zoomFit').textContent === '4×', null, 5000);

  await p.setViewportSize({ width: 1160, height: 777 });
  await measure('4x resized', start, end, moved, 0.5);
  await click('#zoomFit');
  await plane('table');
  await checkAxes('#zoomAxes');
  await measure('Table at 765', start, end, (moved * (1308 - 765)) / (1308 - a[2]), 1.5);
  // Table coordinates (0,0) to (0,100), computed independently using the
  // optical centre and the 60-degree downward camera direction.
  const tablePixel = (y) => [
    319.5,
    239.5 - 288.1325 * Math.tan(Math.PI / 3 - Math.atan2(543, y + 410)),
  ];
  await measure('100 mm along Y', tablePixel(0), tablePixel(100), 100, 1);
  assert.deepEqual(
    await p.locator('#gridPlane option').evaluateAll((opts) => opts.map((o) => o.value)),
    ['auto', 'left', 'right', 'table'],
  );
  assert.match(await p.innerText('#measureValue'), /mm/);
  await click('#clearMeasure');
  await click('#zoom .close');
  await wait(() => $('gridSlot').contains($('gridTools')), null, 3000);
  await plane('auto');
  await click('[data-side=right][data-jog="Z+"]');
  const right = await finish();
  assert.match(await p.innerText('#gridInfo'), /^R ·/);
  await checkAxes('#gridAxes');
  check(
    parseFloat((await p.innerText('#gridInfo')).split('Z ')[1]),
    right.arms.right.pose[2],
    0.06,
  );
  assert(right.arms.right.pose[2] - a[2] > 8);
  await plane('left');
  check(parseFloat((await p.innerText('#gridInfo')).split('Z ')[1]), right.arms.left.pose[2], 0.06);
  await click('.screens figure:nth-child(2) canvas');
  assert(!(await p.isVisible('#zoom .tableGrid')));
  await p.mouse.click(...(await screen(big, [240, 200])));
  await p.mouse.click(...(await screen(big, [340, 200])));
  assert.match(await p.innerText('#measureValue'), /px/);
  await p.keyboard.press('Escape');
  await p.reload();
  await idle();
  assert.equal(await p.inputValue('#gridPlane'), 'left');
  await checkFit();
  await p.setViewportSize({ width: 390, height: 844 });
  await checkFit();
  await click(main);
  await align(big, '#zoom .tableGrid');
  await capture('grid-mobile');
  await p.keyboard.press('Escape');
  await click('#gridToggle');
  assert(!(await p.isVisible('.screens .tableGrid')));
  assert.equal((await state()).cmd, right.cmd);
  assert.deepEqual(errors, []);
  console.log('Grid measurements passed.');
};
