const fs = require('node:fs'),
  assert = require('node:assert/strict');

module.exports = async ({ p, open, click, idle, finish, state, capture, dir, wait }) => {
  const slide = async (sel, n) =>
    p.locator(sel).evaluate((el, v) => {
      el.value = String(v);
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    }, n);
  if (!(await p.evaluate(() => current))) await open('stack_blocks');
  await idle();
  await capture('console');
  await click('#pick');
  await capture('picker');
  await click('#picker .close');
  const tests = [];
  const jog = async (s, a) => {
    await click('[data-side="' + s + '"][data-jog="' + a + '"]');
    return finish();
  };
  const set = async (id, v) => {
    await p.locator('#' + id).evaluate((el, v) => {
      el.value = String(v);
      el.dispatchEvent(new Event('input'));
    }, v);
  };
  const check = async (name, f) => {
    let r = await state();
    assert(f(r), name + ' ' + JSON.stringify(r.last));
    console.log(name, r.step);
    tests.push([name, r]);
    fs.writeFileSync(dir + '/checks.json', JSON.stringify(tests));
  };
  const start = await state();
  await set('distanceRange', 8);
  await set('angleRange', 3);
  await check('slider-idle', (r) => r.step === start.step);
  await jog('left', 'Z+');
  await check('left-up', (r) => Math.abs(r.arms.left.pose[2] - start.arms.left.pose[2] - 8) < 1);
  await jog('right', 'Z+');
  await check('right-up', (r) => Math.abs(r.arms.right.pose[2] - start.arms.right.pose[2] - 8) < 1);
  assert.equal(
    await p.locator('#mode,#unit,#pivot,#jointLines,#fieldsleft,#fieldsright').count(),
    0,
  );
  await set('distanceRange', 5);
  await slide('#gripleft', '35');
  await p.locator('[data-side=left][data-jog="Z+"]').click({ modifiers: ['Shift'] });
  await finish();
  await check(
    'pose-grip',
    (r) => r.arms.left.grip === 35 && r.last.errors.left[0] < 3 && !r.last.errors.right,
  );
  const moved = await state();
  for (const side of ['left', 'right']) {
    await click('#home' + side);
    await finish();
    await check(
      side + '-home',
      (r) =>
        r.id === start.id &&
        Object.keys(r.last.target).join() === side &&
        r.arms[side].grip === moved.arms[side].grip &&
        Math.abs(r.arms[side].pose[2] - start.arms[side].pose[2]) < 1,
    );
  }
  await click('.panel.left [data-grip="100"]');
  await finish();
  const before = await state();
  // The API still rejects unreachable targets atomically even without a pose editor.
  await p.evaluate(() =>
    send('move', {
      poses: { left: [-300, -352, 1800, 0, 0, 90] },
      absolute: true,
      grips: { left: 0 },
    }),
  );
  await wait(() => !busy && last?.type === 'error');
  await check('reject-pose-and-grip', (r) => r.step === before.step && r.arms.left.grip === 100);
  assert.equal(await p.locator('#steps, #stepBox, .bar input[type=range]').count(), 0);
  await click('#advance');
  await finish();
  await check('advance', (r) => r.step === before.step + 1);
  await p.selectOption('#clock', 'auto');
  await wait((n) => current.running && current.step > n, before.step + 12);
  await click('#pause');
  await wait(() => !busy && !current.running);
  const frozen = await state();
  await p.waitForTimeout(600);
  await check('pause', (r) => r.step === frozen.step);
  await click('#pause');
  await wait((n) => current.running && current.step > n, frozen.step);
  await p.selectOption('#clock', 'step');
  await wait(() => !current.running && !busy);
  await check('resume', (r) => r.step > frozen.step);
  await capture('operation');
  await p.evaluate(() => {
    window.records = [];
    document.addEventListener(
      'click',
      (e) => {
        if (!e.target.closest('[data-jog]')) return;
        const begin = performance.now(),
          s = current.step;
        const sample = { s };
        window.records.push(sample);
        const watch = new MutationObserver(() => {
          if (current?.step > s) {
            sample.image = performance.now() - begin;
            watch.disconnect();
          }
        });
        watch.observe(document.querySelector('#stamp'), { childList: true });
        requestAnimationFrame(() => (sample.local = performance.now() - begin));
      },
      true,
    );
  });
  for (let i = 0; i < 50; i++) {
    const r = await jog('left', i % 2 ? 'Z-' : 'Z+');
    if (r.last.missed) throw Error('motion missed');
  }
  const samples = await p.evaluate(() => window.records);
  fs.writeFileSync(dir + '/latency.json', JSON.stringify(samples));
  console.log(
    'p95',
    ...['local', 'image'].map((k) => samples.map((s) => s[k]).sort((a, b) => a - b)[47]),
  );
  await p.selectOption('#clock', 'auto');
  await wait(() => current.running);
  await p.reload();
  await wait(() => connected && current && !current.running && !busy);
  await check('disconnect-pause', (r) => !r.fatal);
  const changed = (await state()).id;
  await click('#reset');
  await wait((ep) => episode !== ep, changed);
  await idle();
  await capture('home');
};
