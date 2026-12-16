'use strict';
const assert = require('node:assert/strict');

module.exports = async ({ p, click, wait, idle, state, finish, capture, open, report }) => {
  const errors = [];
  p.on('pageerror', (e) => errors.push(e.message));
  const editor = p.locator('#vectors');
  const settle = async () => {
    await wait(() => !busy && waiting === null && $('blockRun').hidden, null, 45000);
    return state();
  };
  const run = async (value) => {
    await editor.fill(value);
    assert(await p.isEnabled('#runVector'), await p.innerText('#vectorInfo'));
    await click('#runVector');
    return settle();
  };
  const reset = async () => {
    const ep = await p.evaluate(() => episode);
    await click('#reset');
    await wait((prev) => episode !== prev, ep, 12000);
    await idle();
  };
  for (const platform of ['dojo', 'twin']) {
    if (await p.evaluate((k) => config && (config.platform || 'dojo') === k, platform))
      await reset();
    else {
      if (!(await p.locator('#picker').isVisible())) await click('#pick');
      await click('[data-platform=' + platform + ']');
      await open(platform === 'twin' ? 'stack_blocks_two' : 'stack_blocks');
    }
    const start = await state();
    assert(!start.fatal);
    await click('[data-input=pad]');
    assert.equal(await p.getAttribute('[data-gain="50"]', 'aria-pressed'), 'true');
    assert.equal(await p.getAttribute('[data-plane=XYZ]', 'aria-pressed'), 'true');
    await p.check('#padQuick');
    const pad = p.locator('.padArm[data-side=right]');
    const values = async () => (await pad.locator('.padValues b').allTextContents()).map(Number);
    const surface = async (selector) => {
      const el = pad.locator(selector);
      await el.scrollIntoViewIfNeeded();
      const box = await el.boundingBox();
      assert(box && box.width && box.height, selector);
      return (x, y) => [box.x + x * box.width, box.y + y * box.height];
    };
    const at = await surface('.planeBoard');
    await p.mouse.move(...at(0.5, 0.5));
    await p.mouse.down();
    await p.mouse.move(...at(0.63, 0.43), { steps: 9 });
    assert.equal((await state()).cmd, 0);
    await p.keyboard.press('Escape');
    await p.mouse.up();
    assert.equal((await state()).cmd, 0);
    assert.deepEqual(await values(), [0, 0, 0, 0, 0, 0]);

    // Drag over the full Z rail. Only releasing at 44% should send +6 mm.
    const rail = await surface('.axisRail');
    await p.mouse.move(...rail(0.5, 0.5));
    await p.mouse.down();
    await p.mouse.move(...rail(0.5, 0.44), { steps: 10 });
    const preview = await values();
    assert(Math.abs(preview[2] - 6) < 0.5, JSON.stringify(preview));
    assert.deepEqual(preview, [0, 0, preview[2], 0, 0, 0]);
    assert.deepEqual(await p.evaluate(() => [current.commands, current.step, busy, waiting]), [
      0,
      start.step,
      false,
      null,
    ]);
    await p.mouse.up();
    let r = await settle();
    assert.equal(r.cmd, 1);
    assert(Math.abs(r.arms.right.pose[2] - start.arms.right.pose[2] - 6) < 1.5);
    await p.uncheck('#padQuick');
    await click('[data-plane=RPY]');
    assert.equal(await p.getAttribute('[data-gain="50"]', 'aria-pressed'), 'true');
    await click('[data-gain="5"]');
    const rotate = await surface('.planeBoard');
    await p.mouse.click(...rotate(0.65, 0.35));
    const rp = await values();
    assert(Math.abs(rp[3] - 1.5) < 0.2 && Math.abs(rp[4] - 1.5) < 0.2, JSON.stringify(rp));
    await click('[data-input=vector]');
    await editor.fill('rel 0 0 5 0 0 0\nmalformed row');
    assert(await p.isDisabled('#runVector'));
    await editor.press('Control+Enter');
    assert.equal((await state()).cmd, 1);
    r = await run('L 0 0 6 0 0 0 0\nR 0 0 4 0 0 0 1');
    assert.equal(r.cmd, 3);
    assert(!r.last.missed);
    assert.equal(r.arms.left.grip, 0);
    assert.equal(r.arms.right.grip, 100);
    assert(Math.abs(r.arms.left.pose[2] - start.arms.left.pose[2] - 6) < 1.5);
    assert(Math.abs(r.arms.right.pose[2] - start.arms.right.pose[2] - 10) < 1.5);
    const rightPose = r.arms.right.pose;
    const absolute = [...rightPose];
    absolute[2] -= 5;
    r = await run('right abs ' + absolute.join(' '));
    assert.equal(r.cmd, 4);
    assert(!r.last.missed);
    assert(Math.abs(r.arms.right.pose[2] - absolute[2]) < 1.5);
    const before = r;
    const dz = [0, 0, 3, 0, 0, 0];
    await editor.fill(JSON.stringify({ actions: [dz, dz], arm: 'right', mode: 'rel' }));
    await editor.press('Control+Enter');
    r = await settle();
    assert.equal(r.cmd, 6);
    assert(r.last.frameSeq > 0);
    assert(Math.abs(r.arms.left.pose[2] - before.arms.left.pose[2]) < 1.5);
    assert(Math.abs(r.arms.right.pose[2] - before.arms.right.pose[2] - 6) < 1.5);
    assert.deepEqual([r.arms.left.grip, r.arms.right.grip], [0, 100]);
    r = await run('L 0 0 -3 0 0 0\nR 2500 0 0 0 0 0\nR 0 0 8 0 0 0');
    assert.equal(r.cmd, 7);
    assert.equal(r.last.type, 'error');
    await p.waitForTimeout(400);
    assert.equal((await state()).cmd, 7);
    await editor.fill(Array(20).fill('left 0 0 1 0 0 0').join('\n'));
    await click('#runVector');
    await wait(() => current.commands > 7, null, 10000);
    await click('#pause');
    const paused = await settle();
    await p.waitForTimeout(400);
    assert(paused.cmd < 27);
    assert.equal((await state()).cmd, paused.cmd);
    await click('#sampleChunk');
    assert.equal(await editor.inputValue(), 'L 0 0 0 0 0 0 1\nR 0 0 0 0 0 0 1');
    // Zero relative deltas with a grip must leave the wrist target untouched.
    for (const [line, g] of [
      ['L-0-0-0-0-0-0-0\nR 0 0 0 0 0 0 0', 0],
      [await editor.inputValue(), 100],
    ]) {
      const prev = await state();
      const next = await run(line);
      assert.equal(next.cmd, prev.cmd + 2);
      assert.deepEqual(next.last.target, {});
      for (const side of ['left', 'right']) {
        assert.equal(next.arms[side].grip, g);
        assert(Math.abs(next.arms[side].opening - g) < 2);
        assert(
          next.arms[side].pose
            .slice(0, 3)
            .every((x, i) => Math.abs(x - prev.arms[side].pose[i]) < 1.5),
        );
      }
    }
    await capture('extra-' + platform);
    assert.deepEqual(errors, []);
    report({
      test: 'wrist-extra',
      platform,
      sequential: true,
      absolute: true,
      rightMatrix: true,
      stopOnError: true,
      pause: true,
      pass: true,
    });
  }
};
