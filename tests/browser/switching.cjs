const assert = require('node:assert/strict');

module.exports = async ({ p, click, wait, idle, state, finish, capture, report }) => {
  const check = async (task, ready = false, standard = false, seed = 0) => {
    const ep = await p.evaluate(() => episode);
    if (!(await p.locator('#picker').isVisible())) await click('#pick');
    await click('[data-task="' + task + '"]');
    await p.selectOption('#standard', standard ? 'yes' : 'no');
    await p.locator('#seed').evaluate((el, v) => {
      el.value = v;
      el.dispatchEvent(new Event('input', { bubbles: true }));
    }, seed);
    if (ready) {
      await wait(
        () => $('opening').classList.contains('prepared') && $('opening').textContent !== '',
        null,
        130000,
      );
      await capture('prepared');
    }
    await p.evaluate(() =>
      document
        .querySelector('#open')
        .addEventListener('click', () => (window.startClick = performance.now()), { once: true }),
    );
    await click('#open');
    await wait((old) => episode !== old, ep, 10000);
    await idle();
    const elapsed = await p.evaluate(() => Math.round(performance.now() - window.startClick));
    const a = await state();
    assert(!a.fatal, JSON.stringify(a.last));
    assert.equal(a.task, task);
    assert.equal(a.step, 0);
    assert.equal(a.cmd, 0);
    assert(a.images.every((v) => v > 5000));
    assert.deepEqual(await p.evaluate(() => [current.seed, current.standard]), [seed, standard]);
    if (ready) assert.equal(a.last.prepared, true);
    report({
      task,
      ready,
      standard,
      seed,
      elapsed,
      hit: !!a.last.prepared,
      server: a.last.seconds,
      images: a.images,
    });
  };
  await check('stack_blocks', true);
  assert.equal(await p.locator('#mode,#unit,#pivot').count(), 0);
  for (const r of ['distanceRange', 'angleRange']) {
    for (const v of [2, 5, 10, 20, 50]) {
      await click('[data-range="' + r + '"] [data-preset="' + v + '"]');
      assert.equal(await p.inputValue('#' + r), String(v));
      assert.equal(
        await p.locator('[data-range="' + r + '"] [aria-pressed=true]').innerText(),
        String(v),
      );
      assert.equal(await p.locator('output[for="' + r + '"]').innerText(), String(v));
    }
  }
  assert.equal((await state()).step, 0);
  await click('[data-range=distanceRange] [data-preset="2"]');
  await click('[data-range=angleRange] [data-preset="5"]');
  await capture('presets-en');
  await click('header [data-lang=zh]');
  await capture('presets-zh');
  const before = await state();
  await click('[data-side=left][data-jog="Z+"]');
  const next = await finish();
  assert(Math.abs(next.arms.left.pose[2] - before.arms.left.pose[2] - 2) < 0.6);
  await check('stack_bowls', true);
  await click('[data-side=right][data-jog="Z+"]');
  await finish();
  await check('stack_blocks', true);
  await check('stack_bowls', false, true, 1);
  await click('[data-side=left][data-jog="Z+"]');
  const done = await finish();
  assert.equal(done.cmd, 1);
  assert(!done.last.missed);
  await check('stack_blocks', true);
  console.log('PASS');
};
