const assert = require('node:assert/strict');

module.exports = async ({ p, click, wait, idle, state, finish, capture, report }) => {
  if (!(await p.evaluate(() => current))) {
    await click('[data-task=stack_blocks]');
    await click('#open');
    await idle();
  }
  await click('#pick');
  await click('[data-task=stack_blocks]');
  await p.selectOption('#standard', 'no');
  const set = async (seed) =>
    p.locator('#seed').evaluate((el, v) => {
      el.value = v;
      el.dispatchEvent(new Event('input', { bubbles: true }));
    }, seed);
  await set(3);
  await wait(() => !!$('opening').textContent, null, 45000);
  const before = await state();
  await click('#picker .close');
  await p.waitForTimeout(400);
  assert.deepEqual(await state(), before);
  console.log('cancel preserved episode and frame');
  await click('#pick');
  await click('[data-task=stack_bowls]');
  await p.selectOption('#standard', 'no');
  await set(2);
  await wait(() => $('opening').textContent.includes('Preloading'), null, 60000);
  await click('#open');
  await wait(() => !$('loading').hidden);
  await capture('switch-progress');
  await idle();
  const a = await state();
  assert.equal(a.task, 'stack_bowls');
  assert(a.last.prepared);
  assert.equal(a.step, 0);
  assert.equal(await p.evaluate(() => current.seed), 2);
  assert.notEqual(a.id, before.id);
  await click('[data-range=angleRange] [data-preset="2"]');
  await click('[data-side=left][data-jog="W+"]');
  const next = await finish();
  assert(Math.abs(next.arms.left.pose[5] - a.arms.left.pose[5] - 2) < 0.6);
  await click('#reset');
  await wait((ep) => episode !== ep, a.id);
  await idle();
  assert.equal((await state()).step, 0);
  assert.equal(await p.inputValue('#angleRange'), '10');
  assert.equal(await p.locator('[data-range=angleRange] [aria-pressed=true]').innerText(), '10');
  // At +90 degrees of yaw a positive world X rotation reduces Euler pitch.
  const start = await state();
  await click('[data-range=angleRange] [data-preset="2"]');
  await click('[data-side=left][data-jog="R+"]');
  const end = await finish();
  assert(Math.abs(start.arms.left.pose[5] - 90) < 0.1);
  assert(Math.abs(end.arms.left.pose[4] - start.arms.left.pose[4] + 2) < 0.6);
  assert(end.last.errors.left[1] < 0.6);
  console.log('PASS');
};
