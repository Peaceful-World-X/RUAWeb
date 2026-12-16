const fs = require('node:fs');
const path = require('node:path');

module.exports = async ({ p, click, idle, finish, state, capture, dir, wait }) => {
  const slide = async (sel, n) =>
    p.locator(sel).evaluate((el, v) => {
      el.value = String(v);
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
    }, n);
  for (const task of process.argv.slice(5)) {
    const actions = JSON.parse(fs.readFileSync(path.join(__dirname, task + '.json'), 'utf8'));
    const log = [];
    for (const [i, cmd] of actions.entries()) {
      const { op, poses, grips = {} } = cmd;
      if (op === 'open') {
        const old = (await state()).id;
        if (!(await p.locator('#picker').isVisible())) await click('#pick');
        await click('[data-task="' + task + '"]');
        await slide('#seed', String(cmd.seed));
        await p.selectOption('#standard', 'yes');
        await click('#open');
        await wait((ep) => episode !== ep, old);
        await idle();
      } else if (op === 'advance') {
        await p.evaluate((steps) => send('advance', { steps }), cmd.steps);
      } else if (!poses) {
        const s = Object.keys(grips)[0];
        await click('.grip[data-side="' + s + '"] [data-grip="' + grips[s] + '"]');
      } else {
        // Archived trajectories use absolute coordinates, now absent from the jog UI.
        await p.evaluate(
          ({ poses, grips }) => send('move', { poses, grips, frame: 'world', absolute: true }),
          { poses, grips },
        );
      }
      const r = await finish();
      log.push(r);
      console.log(task, i, r.step, r.score, r.end);
      fs.writeFileSync(dir + '/' + task + '-episode.json', JSON.stringify(log));
      if (i === 0 || r.end || op === 'advance' || (!poses && op === 'move'))
        await capture(task + '-' + i);
      if (r.end) break;
    }
    const success = log.at(-1).end === 'success';
    console.log('Native result', task, success);
    if (success)
      for (const [i, img] of (await p.evaluate(() => current.images)).entries())
        fs.writeFileSync(dir + '/' + task + '-' + i + '.jpg', Buffer.from(img, 'base64'));
  }
};
