const assert = require('node:assert/strict');

module.exports = async ({ p, click, wait, idle, state, finish, capture, open }) => {
  const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  async function choose(key, task, standard = false) {
    if (!(await p.locator('#picker').isVisible())) await click('#pick');
    await click('[data-platform="' + key + '"]');
    await wait(
      (k) => document.querySelectorAll('#catalog [data-task]').length === (k === 'dojo' ? 54 : 50),
      key,
      15000,
    );
    await click('[data-task="' + task + '"]');
    if (key === 'twin') await capture('twin-picker');
    await open(task, standard);
    const f = await state();
    assert(!f.fatal, JSON.stringify(f.last));
    assert.equal(f.task, task);
    assert.equal(f.step, 0);
    assert(f.images.length === 3 && f.images.every((n) => n > 5000));
    assert.equal(await p.evaluate(() => Boolean(current.camera)), key === 'twin');
    return f;
  }
  let f = await choose('twin', 'adjust_bottle', true);
  await p.check('#gridToggle');
  await p.selectOption('#gridPlane', 'table');
  const g = await p.evaluate(() => {
    const z = referencePlane().z;
    const dist = [0, 100].map((x) => headCamera.onPlane(...headCamera.project(x, 0, z), z));
    return { z, dist, wrist: sides.map((s) => headCamera.project(...current.arms[s].pose)) };
  });
  assert.equal(g.z, 740);
  assert(Math.abs(g.dist[1][0] - g.dist[0][0] - 100) < 1e-6);
  assert(g.wrist.every(([x, y]) => x >= 0 && x < 640 && y >= 0 && y < 480));
  await capture('twin-main');
  await click('[data-side=left][data-jog="X+"]');
  let r = await finish();
  assert(Math.abs(r.arms.left.pose[0] - f.arms.left.pose[0] - 10) < 1);
  await click('[data-side=left] [data-grip="0"]');
  r = await finish();
  assert(r.arms.left.opening < 2);
  await click('[data-side=left] [data-grip="100"]');
  r = await finish();
  assert(r.arms.left.opening > 98);
  await p.locator('#gripright').evaluate((el) => {
    el.value = '35';
    el.dispatchEvent(new Event('input'));
  });
  await p.locator('[data-side=right][data-jog="Z+"]').click({ modifiers: ['Shift'] });
  r = await finish();
  assert(
    Math.abs(r.arms.right.opening - 35) < 2 &&
      Math.abs(r.arms.right.pose[2] - f.arms.right.pose[2] - 10) < 1,
  );
  await click('#homeright');
  r = await finish();
  assert(Math.abs(r.arms.right.pose[2] - f.arms.right.pose[2]) < 1);
  await p.selectOption('#clock', 'auto');
  await wait((n) => current.running && current.step > n + 1, r.step, 15000);
  await click('#pause');
  await wait(() => !busy && !current.running, null, 15000);
  await p.selectOption('#clock', 'step');
  const old = await state();
  await click('#advance');
  r = await finish();
  assert.equal(r.step, old.step + 1);
  await p.reload();
  await wait(() => connected && current && current.platform === 'twin', null, 15000);
  assert.equal((await state()).step, r.step);
  await click('#reset');
  await wait((id) => id !== episode, r.id, 10000);
  await idle();
  assert.equal((await state()).step, 0);
  console.log('pause, advance, reconnect, reset passed');
  await click('header [data-lang=zh]');
  await capture('twin-zh');
  await choose('twin', 'shake_bottle');
  assert.equal(await p.evaluate(() => current.seed), 2);
  await choose('dojo', 'stack_blocks');
  await click('[data-side=left][data-jog="Z+"]');
  r = await finish();
  assert(!r.last.missed);
  await choose('twin', 'stack_blocks_two');
  await p.selectOption('#gridPlane', 'auto');
  await capture('twin-final');
  assert.deepEqual(errors, []);
  console.log('PASS browser');
};
