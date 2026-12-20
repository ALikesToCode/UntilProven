import { describe, expect, it } from 'vitest';
import { parseTestCounts } from '../src/local/test-counts';

describe('local test runner summaries', () => {
  it.each([
    ['# pass 3\n# fail 0\n# pass 0\n# fail 1', 3, 1],
    ['ℹ pass 6\nℹ fail 0\nℹ skipped 1', 6, 0],
    ['Tests 1 failed\nTests 4 passed', 4, 1],
    ['Tests: 2 failed, 5 passed, 7 total', 5, 2],
    ['test result: ok. 2 passed; 0 failed; 0 ignored\ntest result: FAILED. 1 passed; 1 failed; 0 ignored', 3, 1],
    ['== 2 failed, 4 passed, 1 error in 2.01s ==', 4, 3],
    ['2 passed, 1 skipped in 0.23s', 2, 0],
    ['Ran 12 tests in 2.500s\n\nFAILED (failures=1, errors=1, skipped=2)', 8, 2],
    ['Ran 2 tests in 0.50s\nOK (skipped=1)', 1, 0],
    ['Ran 4 tests in 0.1s\nOK (skipped=1, expected failures=2)', 1, 0],
    ['Ran 5 tests in 0.1s\nFAILED (failures=1, unexpected successes=1)', 3, 2],
    ['\u001b[32m    Tests  5 passed (5)\u001b[0m\r\n', 5, 0],
  ] as const)('reads counts from %s', (log, passed, failed) => {
    expect(parseTestCounts(log)).toMatchObject({ passed, failed });
  });

  it.each([
    'Test Suites: 1 failed, 1 passed\nTests: 3 passed',
    'Test Files  1 failed | 2 passed (3)\nTests  4 passed (4)',
    '# pass 5\n# fail 0\n# cancelled 1',
    'Tests 2 passed\nErrors 1 error',
  ])('keeps runner failures even when no test case failed', (log) => {
    expect(parseTestCounts(log)).toMatchObject({ runnerFailed: true });
  });

  it('counts skipped tests and declines to invent missing totals', () => {
    expect(parseTestCounts('# pass 2\n# fail 0\n# skipped 2\n# todo 1')).toEqual({ passed: 2, failed: 0, skipped: 3 });
    expect(parseTestCounts('tests will report failures\nAll 5 passed')).toBeNull();
    expect(parseTestCounts('# pass 16')).toBeNull();
    expect(parseTestCounts('Tests passed for the feature')).toBeNull();
  });
});
