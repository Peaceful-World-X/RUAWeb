const fs = require('node:fs');

module.exports = async ({ p, open, click, idle, finish, state, capture, dir, wait }) => {
  const trials = [];
  for (const standard of [true, false]) {
    await open('stack_blocks', standard);
    const start = await state();
    if (start.step !== 0) throw Error('invalid reset');
    const steps = async (n) => {
      await p.evaluate((steps) => send('advance', { steps }), n);
      return await finish();
    };
    const a = await steps(545);
    if (a.end || a.step !== 545) throw Error('early end');
    const b = await steps(10);
    if (standard ? b.end !== 'limit' || b.step !== 550 : b.end || b.step !== 555)
      throw Error('bad limit');
    trials.push({ standard, a, b });
    console.log(standard, b.step, b.end);
    await capture(standard ? 'standard' : 'practice');
    fs.writeFileSync(dir + '/limits.json', JSON.stringify(trials));
  }
};
