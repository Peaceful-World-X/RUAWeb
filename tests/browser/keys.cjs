const assert = require('node:assert/strict'),
  fs = require('node:fs');

module.exports = async ({ p, click, open, idle, finish, state, capture, dir, wait }) => {
  const active = await p.evaluate(() => current?.task);
  if (!active) await capture('chooser');
  await open('stack_blocks', false);
  await idle();
  const s0 = await state();
  assert.equal(s0.task, 'stack_blocks');
  assert.equal(s0.step, 0);
  await capture('overview');
  const ui = async () =>
    p.evaluate(() => ({
      lang: document.documentElement.lang,
      keys: all('[data-shortcut]').map((x) => x.dataset.shortcut),
      nums: all('[type=number]').length,
      ranges: all('[type=range]').length,
      tool: !!document.querySelector('#basis'),
      cjk: document.body.innerText.split('\n').filter((x) => /[一-龥]/.test(x)),
    }));
  const initial = await ui();
  assert.equal(initial.lang, 'en');
  assert.equal(initial.tool, false);
  assert.equal(initial.nums, 0);
  assert.equal(initial.ranges, 5);
  assert.equal(initial.keys.length, 30);
  assert.deepEqual(
    await p.locator('.armTools button').evaluateAll((bs) => bs.map((b) => b.dataset.shortcut)),
    ['Z', 'X', 'C', 'B', 'N', 'M'],
  );
  await click('#keyConfig');
  await capture('bindings');
  await click('[data-bind="left:Y+"]');
  await p.keyboard.press('f');
  await click('#keys .close');
  assert.equal(
    await p.locator('[data-side=left][data-jog="Y+"]').getAttribute('data-shortcut'),
    'F',
  );
  await p.reload();
  await idle();
  await p.keyboard.press('w');
  await p.waitForTimeout(200);
  assert.equal((await state()).step, 0);
  await p.keyboard.down('f');
  await p.keyboard.down('f');
  await p.keyboard.up('f');
  let a = await finish();
  assert.equal(a.cmd, 1);
  assert(Math.abs(a.arms.left.pose[1] - s0.arms.left.pose[1] - 10) < 1);
  await click('#keyConfig');
  await click('#defaults');
  await click('#keys .close');
  await p.keyboard.press('i');
  a = await finish();
  assert(Math.abs(a.arms.right.pose[1] - s0.arms.right.pose[1] - 10) < 1);
  await p.keyboard.press('w');
  a = await finish();
  assert.equal(a.cmd, 3);
  assert(Math.abs(a.arms.left.pose[1] - s0.arms.left.pose[1] - 20) < 1);
  await click('#pick');
  await p.fill('#search', 'w');
  await p.keyboard.press('w');
  await p.keyboard.press('Escape');
  if (await p.locator('#picker').isVisible()) await click('#picker .close');
  assert.equal((await state()).cmd, 3);
  await p.locator('#distanceRange').focus();
  await p.keyboard.press('Shift+ArrowRight');
  await p.keyboard.press('ArrowRight');
  const x = await p.inputValue('#distanceRange');
  assert.equal(x, '11.1');
  await click('header [data-lang=zh]');
  await capture('chinese');
  assert.equal(await p.inputValue('#distanceRange'), x);
  assert.equal((await state()).step, a.step);
  await click('header [data-lang=en]');
  await p.keyboard.press('e');
  const c = await finish();
  assert(Math.abs(c.arms.left.pose[2] - a.arms.left.pose[2] - 11.1) < 1);
  await click('#keyConfig');
  await click('[data-bind="left:home"]');
  await p.keyboard.press('h');
  await click('#keys .close');
  await p.keyboard.press('h');
  const r = await finish();
  assert(Math.abs(r.arms.left.pose[1] - s0.arms.left.pose[1]) < 1);
  assert(Math.abs(r.arms.right.pose[1] - c.arms.right.pose[1]) < 1);
  await capture('ready');
  const ep = (await state()).id;
  await click('#reset');
  await wait((id) => episode !== id, ep);
  await idle();
  await capture('fresh');
  console.log('PASS', (await state()).step);
  fs.writeFileSync(dir + '/keys.json', JSON.stringify({ initial, s0, a, c, r }));
};
