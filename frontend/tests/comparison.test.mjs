import test from 'node:test';
import assert from 'node:assert/strict';
import { nextWeekday, testDates, summarize } from '../lib/research/comparison.ts';
test('a later window skips weekends and incomplete or empty evidence cannot pass', () => {
  assert.equal(nextWeekday('2024-04-05'), '2024-04-08');
  assert.deepEqual(testDates('2024-04-05', 3), ['2024-04-05', '2024-04-08', '2024-04-09']);
  const d = {
    date: '2024-04-05',
    coverage: 'COMPLETE',
    warnings: [],
    examples: [
      {
        state: 'Passed',
        t: 1,
        reason: '',
        trade: { entry: 10, exit: 11, barTime: 2, exitReason: 'Bar close', gross: 10 },
        net: 9.95,
        baseline: 9.95,
      },
      { state: 'Failed', t: 2, reason: '', baseline: -2 },
    ],
  };
  assert.equal(summarize([d], 1).verdict, 'Met the comparison criteria');
  assert.equal(summarize([d], 2).verdict, 'Too few trades');
  assert.equal(summarize([d, { ...d, examples: [] }], 1).verdict, 'Incomplete test window');
});
