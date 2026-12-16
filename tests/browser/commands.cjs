'use strict';

// Run with node tests/browser/commands.cjs. No DOM or simulator required.
const assert = require('node:assert/strict');
const { parse, format, maxRows } = require('../../web/commands.js');

const L = [1, -2, 3, 4, -5, 6];
const R = [-7, 8, 9, -10, 11, 12];
const l = L.join(' '),
  r = R.join(' ');
const left = { mode: 'single', frame: 'world', absolute: false, poses: { left: L }, grips: {} };
const right = { ...left, absolute: true, poses: { right: R }, grips: { right: 100 } };
const zero = [0, 0, 0, 0, 0, 0];
const openLeft = { ...left, poses: { left: zero }, grips: { left: 100 } };
const closedRight = { ...left, poses: { right: zero }, grips: { right: 0 } };
const rightAbs = Object.freeze({ arm: 'right', kind: 'abs' });
let accepted = 0,
  rejected = 0;

function valid(source, expected, defaults) {
  const result = parse(source, defaults);
  assert.deepEqual(result, expected, source);
  // Editing the GUI defaults after formatting must never retarget a saved block.
  const text = result.map(format).join('\n');
  for (const next of [rightAbs, { arm: 'left', kind: 'rel' }]) {
    assert.deepEqual(parse(text, next), expected, text);
  }
  accepted++;
}

function invalid(source, defaults, zh = false) {
  // A bad row must throw before parse can return any part of the block.
  assert.throws(() => parse(source, defaults, zh), undefined, source);
  rejected++;
}

// Text syntax, row-local overrides and explicit, unambiguous output.
valid(' \t\r\n', []);
valid(l, [left]);
valid('0 0 0 0 0 0 1', [openLeft], { arm: 'left' });
valid('0 0 0 0 0 0 0', [closedRight], { arm: 'right' });
valid(r + ' 1', [right], rightAbs);
valid('ChUnK: REL LeFt +1，−2, 3. 4e0\t-5E+0 .6e1；\r\n' + r + ' 1;', [left, right], rightAbs);
valid('chunk\nright abs ' + r + ' 1; ' + l, [right, left]);
valid('right ' + r + ' 0', [{ ...right, absolute: false, grips: { right: 0 } }]);
valid('abs ' + l, [{ ...left, absolute: true }]);
valid('rel ' + r, [{ ...left, poses: { right: R } }], rightAbs);
valid('l rel ' + l + '\nr abs ' + r + ' 1', [left, right], rightAbs);
valid('left rel ' + l + '\nright abs ' + r + ' 1', [left, right]);

// Each row targets one arm. Only the engine uses percentages for the gripper.
valid('L 0 0 0 0 0 0 1\nR 0 0 0 0 0 0 0', [openLeft, closedRight]);
valid('L-0-0-0-0-0-0-1', [openLeft]);
valid('R--5-0-0-0-0-0-0', [{ ...closedRight, poses: { right: [-5, 0, 0, 0, 0, 0] } }]);
valid('L ' + l + ' 1\nL ' + l, [{ ...left, grips: { left: 100 } }, left]);
const mixed = [left, right, openLeft, closedRight];
const canonical = ['L rel ' + l, 'R abs ' + r + ' 1', 'L rel 0 0 0 0 0 0 1', 'R rel 0 0 0 0 0 0 0'];
assert.deepEqual(mixed.map(format), canonical);
valid(canonical.join('\n'), mixed, rightAbs);

// JSON vectors, matrices and envelopes share the same validation rules.
valid(JSON.stringify(L), [left]);
valid(JSON.stringify([...R, 1]), [right], rightAbs);
valid('chunk: ' + JSON.stringify([L, [...zero, 1]]), [left, openLeft]);
valid(JSON.stringify({ actions: [[...R, 1]], arm: 'right', mode: 'abs' }), [right]);
valid(
  JSON.stringify({ actions: [L, [...zero, 1]], arm: 'left', mode: 'rel' }),
  [left, openLeft],
  rightAbs,
);
valid(JSON.stringify({ chunk: [...zero, 0], arm: 'right', mode: 'rel' }), [closedRight], rightAbs);
for (const bad of ['[1,]', '{', 'chunk: [[1,2,3,4,5,6],]']) invalid(bad);
for (const bad of [{}, { actions: L, chunk: L }, { actions: L, extra: 1 }]) {
  invalid(JSON.stringify(bad));
}
for (const bad of [[], { chunk: [] }, { actions: null }, { actions: l }]) {
  invalid(JSON.stringify(bad));
}
for (const options of [{ arm: 'other' }, { mode: 'world' }, { arm: null }, { mode: false }]) {
  invalid(JSON.stringify({ actions: L, ...options }));
}
for (const bad of ['1', true, null, {}, [1]]) {
  invalid(JSON.stringify([L, [bad, ...L.slice(1)]]));
  invalid(JSON.stringify([...L, bad]));
}
invalid(JSON.stringify([L, 1]));
invalid('[1e999,2,3,4,5,6]');

// Empty blocks, missing fields, wrong widths, illegal tokens and ambiguous targets.
for (const bad of ['chunk:', ' ;；\n ']) invalid(bad);
for (const bad of [',' + l, l + ',', '1, ，-2,3,4,-5,6']) invalid(bad);
for (const n of [1, 2, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14, 15]) {
  invalid(Array(n).fill(0).join(' '));
  invalid(JSON.stringify(Array(n).fill(0)));
}
for (const token of ['NaN', 'Infinity', '0x10', '1e', '2mm', '1+2', 'foo()', '--1']) {
  invalid(token + ' 2 3 4 5 6');
}
for (const prefix of ['left right', 'rel abs', 'left left', 'L R', 'middle', 'world']) {
  invalid(prefix + ' ' + l);
}
invalid(l, { arm: 'bad' });
invalid(l, { kind: 'bad' });
for (const arm of ['center', 'both']) {
  invalid(l, { arm });
  invalid(arm + ' ' + l);
  invalid('abs ' + arm + ' ' + l);
  invalid(JSON.stringify({ actions: [L], arm, mode: 'rel' }));
  invalid(JSON.stringify({ chunk: [L], arm, mode: 'abs' }));
}
for (const row of [
  [...L, ...R],
  [...L, 0, ...R, 1],
]) {
  for (const prefix of ['', 'L ', 'R ', 'left ', 'abs right ']) invalid(prefix + row.join(' '));
  invalid(JSON.stringify({ actions: [L, row] }));
}

// Strict workspace radius, inclusive angle limits and binary gripper commands.
valid('3999.99 0 0 -360 360 1e-8', [
  { ...left, poses: { left: [3999.99, 0, 0, -360, 360, 1e-8] } },
]);
for (const x of ['1e999', '-1e8', '100000000']) invalid(x + ' 0 0 0 0 0');
for (const xyz of ['4000 0 0', '0 0 -4000', '3000 3000 0']) invalid(xyz + ' 0 0 0');
invalid('L ' + l + '\nR 0 0 0 0 0 -360.01');
invalid(l + ';' + r + ';0 0 0 360.01 0 0');
for (const grip of [-1, -0.01, 0.5, 2, 37.5, 100, 100.01, 101]) {
  invalid('L ' + l + '\nR ' + r + ' ' + grip);
  invalid(JSON.stringify([L, [...R, grip]]));
}
invalid('L-0-0-0-0-0-0-100');
invalid('L ' + l + '\nR 4000 0 0 0 0 0 1', {}, true);
invalid('chunk-1 2 3 4 5 6');
valid('left rel -0 2 0 0 0 0 -0', [
  { ...left, poses: { left: [0, 2, 0, 0, 0, 0] }, grips: { left: 0 } },
]);
valid(l, [left]); // Previous failures must not leak state.

assert.equal(maxRows, 256);
const full = Array(256).fill(L);
valid(Array(256).fill(l).join(';\n'), Array(256).fill(left));
valid(JSON.stringify(full), Array(256).fill(left));
invalid(Array(257).fill(l).join('\n'));
invalid(JSON.stringify([...full, L]));
console.log(
  'commands: ' +
    accepted +
    ' valid blocks (two round trips each), ' +
    rejected +
    ' invalid blocks rejected',
);
