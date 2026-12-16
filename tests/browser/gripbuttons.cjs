const assert = require('node:assert/strict');

module.exports = async ({ p, open, idle, wait, state, click, capture }) => {
  if (
    !(await p.evaluate(
      () =>
        current?.task === 'stack_blocks' && !current.standard && !current.end && current.step === 0,
    ))
  )
    await open('stack_blocks');
  await idle();
  assert.equal(await p.locator('.grip input[type=checkbox]').count(), 0);
  assert.equal(await p.locator('.grip [data-grip]').count(), 6);
  const slide = (s, v) =>
    p.locator('#grip' + s).evaluate((r, n) => {
      r.value = n;
      r.dispatchEvent(new Event('input', { bubbles: true }));
    }, v);
  const command = async (action, targets) => {
    const a = await state();
    await action();
    await wait(
      (n) =>
        !busy && current && waiting === null && (current.commands > n || last?.type === 'error'),
      a.cmd,
      12000,
    );
    const b = await state();
    assert.equal(b.cmd, a.cmd + 1);
    assert.deepEqual(b.last.grips, targets);
    for (const side of ['left', 'right']) {
      const goal = targets[side] ?? a.arms[side].grip;
      assert.equal(b.arms[side].grip, goal);
      assert(Math.abs(b.arms[side].opening - goal) < 1);
    }
  };
  for (const s of ['left', 'right']) {
    const button = (v) => click('.grip[data-side=' + s + '] [data-grip="' + v + '"]');
    for (const goal of [0, 100, s === 'left' ? 35 : 62]) {
      if (goal !== 0 && goal !== 100) {
        const n = (await state()).cmd;
        await slide(s, goal);
        assert.equal((await state()).cmd, n);
      }
      await command(() => button(goal === 0 || goal === 100 ? goal : 'custom'), { [s]: goal });
    }
  }
  await click('header [data-lang=zh]');
  await capture('grip-working');
  await p.reload();
  await idle();
  assert.equal(await p.inputValue('#gripleft'), '35');
  assert.equal(await p.inputValue('#gripright'), '62');
  await slide('left', 75);
  await command(() => click('[data-side=left][data-jog="Z+"]'), {});
  await command(
    () => p.locator('[data-side=left][data-jog="Z-"]').click({ modifiers: ['Shift'] }),
    { left: 75 },
  );
  await click('#keyConfig');
  await click('[data-bind="right:grip0"]');
  await p.keyboard.press('g');
  await click('#keys .close');
  await command(() => p.keyboard.press('g'), { right: 0 });
  await command(() => click('#homeleft'), {});
  await command(() => click('#homeright'), {});
  console.log('PASS');
};
