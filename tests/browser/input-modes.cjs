'use strict';
const assert = require('node:assert/strict');

module.exports = async ({ p, open, click, wait, idle, state, capture, report }) => {
  const pad = '.padArm[data-side=left]';
  const other = '.padArm[data-side=right]';
  const board = p.locator(pad + ' .planeBoard');
  const rail = p.locator(pad + ' .axisRail');
  const zero = [0, 0, 0, 0, 0, 0];
  const vectors = p.locator('#vectors');
  const left = 'left rel 0 0 5 0 0 0';
  const result = { test: 'input-modes' };
  let stage = 'reset';

  async function values(arm = pad) {
    const raw = await p.locator(arm + ' .padValues b').allTextContents();
    assert(
      raw.length === 6 && raw.every((v) => v.trim() && Number.isFinite(Number(v))),
      JSON.stringify(raw),
    );
    return raw.map(Number);
  }
  async function checkGain(limit) {
    assert.equal(await p.getAttribute('[data-gain="' + limit + '"]', 'aria-pressed'), 'true');
    const scale = await p.innerText('#padScale');
    assert.deepEqual(scale.match(/\d+/g)?.map(Number), [limit, limit / 5], scale);
  }
  async function point(surface, x, y) {
    await surface.scrollIntoViewIfNeeded();
    const box = await surface.boundingBox();
    assert(box && box.width && box.height, stage);
    await p.mouse.click(box.x + x * box.width, box.y + y * box.height);
  }
  function near(actual, expected, tolerance = 0.5) {
    assert(
      actual.every((v, i) => Math.abs(v - expected[i]) < tolerance),
      stage + ' ' + JSON.stringify({ expected, actual }),
    );
  }
  async function unchanged(before) {
    const actual = await p.evaluate(() => [episode, current.commands, current.step, busy, waiting]);
    assert.deepEqual(actual, [before.id, before.cmd, before.step, false, null], stage);
  }
  // A block can be idle between rows. Wait for the final frame and the block UI to close.
  async function settled() {
    await wait(
      () =>
        fatal ||
        (connected &&
          current &&
          !busy &&
          waiting === null &&
          document.getElementById('blockRun').hidden),
      null,
      60000,
    );
    const r = await state();
    assert(!r.fatal && r.last?.type !== 'error', JSON.stringify(r.last));
    return r;
  }
  async function move(selector, before, count, deltaLeft, deltaRight = [0, 0, 0]) {
    await click(selector);
    const after = await settled();
    assert.equal(after.id, before.id);
    assert.equal(after.cmd, before.cmd + count, stage);
    assert(
      after.step > before.step && !after.last.missed && !after.last.stopped,
      JSON.stringify(after.last),
    );
    for (const [side, expected] of [
      ['left', deltaLeft],
      ['right', deltaRight],
    ]) {
      const delta = expected.map((_, i) => after.arms[side].pose[i] - before.arms[side].pose[i]);
      assert(
        delta.every((v, i) => Math.abs(v - expected[i]) < 1.5),
        stage + ' ' + side + ' XYZ ' + JSON.stringify({ expected, delta }),
      );
    }
    return after;
  }

  try {
    if (!(await p.evaluate(() => current?.task || config?.task))) await open('stack_blocks');
    await idle();
    const old = await p.evaluate(() => ({ id: episode, task: current?.task || config.task }));
    if (await p.evaluate(() => current?.running)) {
      await click('#pause');
      await wait(() => !current.running && !busy && waiting === null, null, 15000);
    }
    await click('#reset');
    await wait((id) => episode !== id, old.id, 10000);
    await idle();
    const start = await state();
    assert(!start.fatal, JSON.stringify(start.last));
    assert.equal(start.task, old.task);
    result.task = start.task;
    assert.deepEqual([start.cmd, start.step], [0, 0]);
    const jog = p.locator('[data-side=left][data-jog="Z+"]');
    assert.equal(await p.getAttribute('[data-input=keys]', 'aria-pressed'), 'true');
    assert((await jog.isVisible()) && !(await board.isVisible()) && !(await vectors.isVisible()));

    stage = 'XYZ preview';
    await click('[data-input=pad]');
    assert.equal(await p.isChecked('#padQuick'), false);
    for (const s of ['left', 'right']) {
      const marks = await p
        .locator('.padArm[data-side=' + s + '] .axisRail .railTick')
        .evaluateAll((nodes) => nodes.map((n) => n.getBoundingClientRect().y));
      assert.equal(marks.length, 11);
      const step = (marks[10] - marks[0]) / 10;
      assert(step > 0 && marks.every((y, i) => Math.abs(y - marks[0] - i * step) < 0.1));
    }
    assert.equal(await p.getAttribute('[data-plane=XYZ]', 'aria-pressed'), 'true');
    const gains = await p
      .locator('#gain [data-gain]')
      .evaluateAll((nodes) => nodes.map((n) => Number(n.dataset.gain)));
    assert.deepEqual(gains, [5, 50, 100]);
    await checkGain(50);
    assert.equal(await p.locator('#runPads, #padCount').count(), 0);
    for (const arm of [pad, other]) assert(await p.isDisabled(arm + ' .applyPad'));
    await p.keyboard.press('w');
    await unchanged(start);
    await point(board, 0.56, 0.44);
    const xy = await values();
    near(xy, [6, 6, 0, 0, 0, 0]);
    assert.deepEqual(xy.slice(2), [0, 0, 0, 0]);
    await capture('input-pad');
    await unchanged(start);
    stage = 'apply pad';
    const applied = await move(pad + ' .applyPad', start, 1, xy.slice(0, 3));
    result.xy = xy;

    stage = 'snap and Z rail';
    await click('[data-gain="5"]');
    await p.uncheck('#padSnap');
    await point(board, 0.515, 0.25);
    const free = await values();
    assert(free[0] > 0 && free[0] < 0.3, JSON.stringify(free));
    await p.check('#padSnap');
    await point(board, 0.515, 0.25);
    const snapped = await values();
    assert.equal(snapped[0], 0);
    near(snapped, [0, 2.5, 0, 0, 0, 0], 0.2);
    await point(board, 0.7, 0.25);
    await point(rail, 0.5, 0.8);
    const xyz = await values();
    near(xyz, [2, 2.5, -3, 0, 0, 0], 0.2);

    stage = 'RPY preview and plane switching';
    await click('[data-plane=RPY]');
    await checkGain(50);
    await click('[data-gain="100"]');
    await checkGain(100);
    assert.deepEqual(await values(), xyz);
    await point(board, 0.4, 0.45);
    await point(rail, 0.5, 0.575);
    const six = await values();
    assert.deepEqual(six.slice(0, 3), xyz.slice(0, 3));
    near(six.slice(3), [-20, 10, -15], 1);
    await click('[data-plane=XYZ]');
    await checkGain(5);
    assert.deepEqual(await values(), six);
    await click('[data-gain="50"]');
    await point(p.locator(other + ' .planeBoard'), 0.46, 0.58);
    const rightDraft = await values(other);
    near(rightDraft, [-4, -8, 0, 0, 0, 0]);
    assert.deepEqual(await values(), six);
    for (const arm of [pad, other]) assert(await p.isEnabled(arm + ' .applyPad'));
    await unchanged(applied);

    let currentState = applied;
    for (const [arm, side] of [
      [pad, 'left'],
      [other, 'right'],
    ]) {
      for (const [button, goal] of [
        ['[data-pad-grip="0"]', 0],
        ['[data-pad-grip="1"]', 100],
      ]) {
        stage = side + ' pad grip ' + goal;
        const before = currentState;
        currentState = await move(arm + ' ' + button, before, 1, [0, 0, 0]);
        assert.deepEqual(currentState.last.grips, { [side]: goal });
        assert.deepEqual(currentState.last.target, {});
        for (const key of ['left', 'right']) {
          const expected = key === side ? goal : before.arms[key].grip;
          assert.equal(currentState.arms[key].grip, expected);
          assert(Math.abs(currentState.arms[key].opening - expected) < 2, stage + ' ' + key);
        }
        assert.deepEqual(await values(), six);
        assert.deepEqual(await values(other), rightDraft);
      }
    }

    stage = 'zero one pad at a time';
    await click(pad + ' [data-zero]');
    assert.deepEqual(await values(), zero);
    assert.deepEqual(await values(other), rightDraft);
    assert((await p.isDisabled(pad + ' .applyPad')) && (await p.isEnabled(other + ' .applyPad')));
    stage = 'apply right pad';
    currentState = await move(
      other + ' .applyPad',
      currentState,
      1,
      [0, 0, 0],
      rightDraft.slice(0, 3),
    );
    await click(other + ' [data-zero]');
    assert.deepEqual(await values(other), zero);
    await unchanged(currentState);

    stage = 'pad independent from chunk editor';
    assert.equal(await p.locator('#appendPad').count(), 0);
    assert(!/chunk|动作块/i.test(await p.innerText('#padView')));
    await click('[data-input=vector]');
    assert.equal(await vectors.inputValue(), '');
    assert.equal(
      await p.locator('#vectorArm [data-arm=center], #vectorArm [data-arm=both]').count(),
      0,
    );
    await vectors.fill(left);
    await click('[data-input=pad]');
    await point(board, 0.56, 0.44);
    await click('[data-plane=RPY]');
    await checkGain(100);
    await point(rail, 0.5, 0.425);
    await click('[data-plane=XYZ]');
    await checkGain(50);
    await click('[data-input=vector]');
    assert.equal(await vectors.inputValue(), left);
    await unchanged(currentState);

    stage = 'keyboard and invalid row';
    await vectors.fill(left + '\n');
    await vectors.press('w');
    assert.equal(await vectors.inputValue(), left + '\nw');
    assert(await p.locator('#vectorInfo.invalid').isVisible());
    assert(await p.isDisabled('#runVector'));
    await unchanged(currentState);

    stage = 'vector formats';
    for (const input of [
      'L 0 0 0 0 0 0 1\nR 0 0 0 0 0 0 0',
      'L-0-0-0-0-0-0-1',
      '0 0 5 0 0 0',
      '0 0 5 0 0 0 1',
      JSON.stringify({ actions: [zero, [...zero, 1]], arm: 'left', mode: 'rel' }),
    ]) {
      await vectors.fill(input);
      assert(await p.isEnabled('#runVector'), input);
    }
    for (const input of [
      'center 0 0 5 0 0 0',
      'both 0 0 5 0 0 0',
      'L 0 0 0 0 0 0 -1',
      'R 0 0 0 0 0 0 0.5',
      'L 0 0 0 0 0 0 2',
      '0 0 0 0 0 0 100',
      JSON.stringify([[...zero, 100]]),
      ...[12, 14].flatMap((n) => [Array(n).fill(0).join(' '), JSON.stringify([Array(n).fill(0)])]),
    ]) {
      await vectors.fill(input);
      assert(await p.isDisabled('#runVector'), input);
      assert(await p.locator('#vectorInfo.invalid').isVisible(), input);
    }
    await unchanged(currentState);

    stage = 'single vector';
    await vectors.fill(left);
    const one = await move('#runVector', currentState, 1, [0, 0, 5]);
    stage = 'sequential L/R block';
    await vectors.fill('L 0 0 6 0 0 0 0\nR 0 0 4 0 0 0 1');
    await capture('input-vectors');
    await unchanged(one);
    const block = await move('#runVector', one, 2, [0, 0, 6], [0, 0, 4]);
    assert.deepEqual([block.arms.left.grip, block.arms.right.grip], [0, 100]);

    // Alternate small Z offsets so even a slow stop cannot accumulate a large displacement.
    stage = 'stop JSON matrix';
    const rows = Array.from({ length: 16 }, (_, i) => [0, 0, i % 2 ? -5 : 5, 0, 0, 0]);
    await vectors.fill(JSON.stringify(rows));
    await click('#runVector');
    await p.locator('#blockRun').waitFor({ state: 'visible', timeout: 5000 });
    await capture('input-block');
    await wait((n) => fatal || last?.type === 'error' || current.commands > n, block.cmd, 45000);
    await click('#stopBlock');
    const stopped = await settled();
    assert.equal(stopped.id, start.id);
    result.executedRows = stopped.cmd - block.cmd;
    assert.deepEqual([stopped.arms.left.grip, stopped.arms.right.grip], [0, 100]);
    assert(result.executedRows > 0 && result.executedRows < rows.length, JSON.stringify(result));
    await click('[data-input=keys]');
    assert((await jog.isVisible()) && !(await vectors.isVisible()));
    await capture('input-keys');
    await unchanged(stopped);
    report({ ...result, commands: stopped.cmd, pass: true });
  } catch (error) {
    report({ ...result, stage, pass: false, reason: error.message });
    await capture('input-error').catch(() => {});
    throw error;
  }
};
