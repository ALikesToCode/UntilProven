/** Only numeric runner summaries leave the verifier. Individual test names stay in the process. */
export interface ParsedTestCounts {
  passed: number;
  failed: number;
  skipped?: number;
  /** A suite, setup step or cancellation can fail without a failed test case. */
  runnerFailed?: boolean;
}

const ANSI_ESCAPE = /\u001b\[[0-9;]*[a-zA-Z]/g;

function suiteSummary(line: string): ParsedTestCounts | null {
  const cargo = /^test result: (ok|FAILED)\.\s+(\d+) passed;\s+(\d+) failed;\s+(\d+) ignored/i.exec(line);
  if (cargo) {
    const failed = Number(cargo[3]);
    return { passed: Number(cargo[2]), failed, skipped: Number(cargo[4]), runnerFailed: !failed && cargo[1]?.toLowerCase() === 'failed' };
  }
  // JS runners label the test row. Pytest uses a comma-separated summary with optional decoration.
  const js = /^Tests:?\s+\d+\s+(?:passed|failed|skipped|pending|todo)\b/i.test(line);
  const pytest = /^(?:=+\s*)?\d+\s+(?:failed|passed|skipped|errors?|xfailed|xpassed|warnings?|deselected)\b/i.test(line)
    && (line.endsWith('=') || /\bin\s+[\d.]+s\b/.test(line));
  if (!js && !pytest) return null;

  let passed = 0;
  let failed = 0;
  let skipped = 0;
  for (const match of line.matchAll(/\b(\d+)\s+(passed|failed|errors?|skipped|pending|todo|xfailed|deselected)\b/gi)) {
    const count = Number(match[1]);
    const label = match[2]!.toLowerCase();
    if (label === 'passed') passed += count;
    else if (label === 'failed' || label.startsWith('error')) failed += count;
    else skipped += count;
  }
  return { passed, failed, skipped };
}

function unittestSummary(line: string, total: number): ParsedTestCounts | null {
  if (!/^(?:OK|FAILED)(?:\s+\(.*\))?$/.test(line)) return null;
  const failures = Number(/[(,]\s*failures=(\d+)/.exec(line)?.[1] ?? 0);
  const errors = Number(/\berrors=(\d+)/.exec(line)?.[1] ?? 0);
  const skipped = Number(/\bskipped=(\d+)/.exec(line)?.[1] ?? 0) + Number(/expected failures=(\d+)/.exec(line)?.[1] ?? 0);
  const failed = failures + errors + Number(/unexpected successes=(\d+)/.exec(line)?.[1] ?? 0);
  return { passed: Math.max(0, total - failed - skipped), failed, skipped, runnerFailed: !failed && line.startsWith('FAILED') };
}

/** Scan all captured lines. A later passing suite must not hide a failure from an earlier suite. */
export function parseTestCounts(rawOutput: string): ParsedTestCounts | null {
  let passed = 0;
  let failed = 0;
  let skipped = 0;
  let runnerFailed = false;
  let sawSummary = false;
  let nodePass: number | null = null;
  let unittestTotal: number | null = null;

  for (const [rawLine] of rawOutput.matchAll(/[^\r\n]+/g)) {
    const line = rawLine.replace(ANSI_ESCAPE, '').trim();
    const node = /^(?:#|ℹ)\s+(pass|fail|cancelled|skipped|todo)\s+(\d+)$/.exec(line);
    if (node) {
      const count = Number(node[2]);
      if (node[1] === 'pass') {
        if (nodePass !== null) runnerFailed = true;
        nodePass = count;
      } else if (node[1] === 'fail') {
        if (nodePass === null) runnerFailed = true;
        passed += nodePass ?? 0;
        failed += count;
        sawSummary = true;
        nodePass = null;
      } else if (node[1] === 'cancelled') {
        if (count > 0) runnerFailed = true;
      } else skipped += count;
      continue;
    }
    if (/^(?:Test (?:Files|Suites):?\s+[1-9]\d*\s+failed|Errors\s+[1-9]\d*\s+errors?)\b/i.test(line)) {
      runnerFailed = true;
      continue;
    }
    const ran = /^Ran (\d+) tests? in [\d.]+s$/.exec(line);
    if (ran) {
      if (unittestTotal !== null) runnerFailed = true;
      unittestTotal = Number(ran[1]);
      continue;
    }
    const unittest = unittestTotal !== null ? unittestSummary(line, unittestTotal) : null;
    if (unittest) unittestTotal = null;
    const counts = unittest ?? suiteSummary(line);
    if (!counts) continue;
    passed += counts.passed;
    failed += counts.failed;
    skipped += counts.skipped ?? 0;
    runnerFailed ||= Boolean(counts.runnerFailed);
    sawSummary = true;
  }

  if (!sawSummary && !runnerFailed) return null;
  if (nodePass !== null || unittestTotal !== null) runnerFailed = true;
  return { passed, failed, ...(skipped ? { skipped } : {}), ...(runnerFailed ? { runnerFailed } : {}) };
}
