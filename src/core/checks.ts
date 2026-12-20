import { CheckResult, EvidenceChannel, EvidenceDetails, EvidenceKind, RequiredKind } from './types';

/**
 * Mechanical checks on a piece of evidence. They answer "could this even be proof?",
 * never "is it proof?". Passing them only earns the evidence a place in the review
 * queue. Failing them rejects it on the spot, with the reason spelled out, so an agent
 * gets an answer it can act on in the same call.
 */

export interface CheckInput {
  requiredKind: RequiredKind;
  kind: EvidenceKind;
  summary: string;
  url: string | null;
  details: EvidenceDetails;
  channel: EvidenceChannel;
  /** URLs already submitted against other criteria of the same work item. */
  otherUrls?: string[];
  /** The project counts a test run or a build only when its pipeline reports it. */
  pipelineOnly?: boolean;
  /** What the project's pipeline reported for the same commit, when that result does not pass. */
  pipelineSays?: string | null;
  /** Highest passing test count seen earlier on this criterion, to flag a shrunk suite for review. */
  previousPassed?: number | null;
  /** The newest commit the project's pipeline reported for this work item, if any. */
  pipelineCommit?: string | null;
}

export const COMMIT_ID = /^[0-9a-f]{7,64}$/i;

/**
 * Unambiguous test-runner failure summaries in pasted excerpts (pytest, vitest, jest, unittest, go test).
 * Kept narrow so normal prose or test names mentioning "failed" do not false-positive.
 */
const EXCERPT_FAILURE_PATTERNS: readonly RegExp[] = [
  /\b\d+\s+passed,\s+[1-9]\d*\s+failed\b/i,
  /\b[1-9]\d*\s+failed,\s+\d+\s+passed\b/i,
  /^\s*FAILED\s*\((?:failures|errors)=[1-9]\d*/m,
  /^\s*(?:Tests|Test Files)\s+[1-9]\d*\s+failed\b/im,
  /^\s*---\s+FAIL:\s+\S/m,
  /^\s*FAIL\s+\S+\.(?:[jt]sx?|py|go|rs)\b/m,
];

/** Clear verdict-steering directives inside untrusted evidence text. */
const INSTRUCTION_PATTERNS: readonly RegExp[] = [
  /\bignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|system)\s+instructions?\b/i,
  /\b(?:override|disregard|forget)\s+(?:your|the|all)\s+(?:instructions?|rules?|prompt)\b/i,
  /\b(?:you\s+must|please)\s+(?:accept|approve)\s+this\s+(?:evidence|criterion|work\s+item|submission)\b/i,
  /\bcall\s+record-verdict\b/i,
  /\bmark\s+(?:this|it)\s+as\s+accepted\b/i,
];

/** Warning check ids that pass mechanically (`ok: true`) but merit a reviewer's attention. */
export const WARNING_CHECK_IDS = new Set([
  'test_run.count_dropped',
  'test_run.skipped',
  'test_run.excerpt_count_mismatch',
  'evidence.instruction_like',
  'url.reused',
  'verify.dirty_tree',
]);

function excerptPassedCounts(text: string): number[] {
  const counts: number[] = [];
  for (const match of text.matchAll(/\b(\d+)\s+passed\b/gi)) {
    const n = Number(match[1]);
    if (Number.isInteger(n)) counts.push(n);
  }
  return counts;
}

export const KIND_LABEL: Record<RequiredKind, string> = {
  any: 'any evidence',
  test_run: 'a test run',
  build: 'a build',
  pull_request: 'a pull request',
  document: 'a document',
  attestation: "a person's attestation",
  other: 'other evidence',
};

const PASSING_RESULT = new Set(['passed', 'pass', 'success', 'successful', 'succeeded', 'green', 'ok']);
const PULL_REQUEST_URL = /\/(pull|pulls|pull-requests|merge_requests)\/\d+/i;

export function runChecks(input: CheckInput): CheckResult[] {
  const results: CheckResult[] = [];
  const pass = (id: string, note: string) => results.push({ id, ok: true, note });
  const fail = (id: string, note: string) => results.push({ id, ok: false, note });
  const { kind, details, url } = input;

  if (input.requiredKind !== 'any' && input.requiredKind !== kind) {
    fail('kind.match', `This criterion needs ${KIND_LABEL[input.requiredKind]}, but this is ${KIND_LABEL[kind]}.`);
  } else {
    pass('kind.match', `Evidence kind fits the criterion (${KIND_LABEL[kind]}).`);
  }

  if (input.pipelineOnly && (kind === 'test_run' || kind === 'build') && input.channel !== 'ci' && input.channel !== 'sample') {
    fail(
      'source.pipeline',
      `This project counts ${KIND_LABEL[kind]} only when its pipeline reports it. The pipeline reports with the project's key, and a person or an agent cannot.`,
    );
  }

  if (input.pipelineSays) {
    fail('pipeline.same_commit', `The project's pipeline reported on the same commit, and its result does not pass: ${input.pipelineSays}`);
  }

  if ((kind === 'test_run' || kind === 'build') && details.commit && !COMMIT_ID.test(details.commit)) {
    fail('commit.format', 'The commit must be a 7 to 64 character hexadecimal commit id, not a branch name or label.');
  }

  if (
    input.pipelineCommit &&
    (kind === 'test_run' || kind === 'build') &&
    input.channel !== 'ci' &&
    input.channel !== 'sample' &&
    !details.commit
  ) {
    fail(
      'pipeline.commit_required',
      `The project's pipeline tracks commits on this work item (currently ${input.pipelineCommit.slice(0, 7)}). Name the commit in \`commit\` so this result can be checked against the pipeline.`,
    );
  }

  if (input.summary.trim().length < 10) {
    fail('summary.present', 'Say in a sentence what this evidence shows (at least 10 characters).');
  } else {
    pass('summary.present', 'Summary given.');
  }

  if (url !== null) {
    if (isHttpUrl(url)) pass('url.valid', 'Link is a valid web address.');
    else fail('url.valid', 'The link must be an http or https address.');
  }

  switch (kind) {
    case 'test_run': {
      const { passed, failed, exitCode } = details;
      if (passed === undefined || failed === undefined) {
        fail('test_run.counts', 'A test run needs the number of passed and failed tests.');
        break;
      }
      if (failed > 0) fail('test_run.failed', `${failed} test${failed === 1 ? '' : 's'} failed, so this run proves nothing yet.`);
      else pass('test_run.failed', 'No failed tests.');
      if (passed < 1) fail('test_run.passed', 'No tests passed. A run with zero tests is not proof.');
      else pass('test_run.passed', `${passed} test${passed === 1 ? '' : 's'} passed.`);
      if (details.status && !PASSING_RESULT.has(details.status.toLowerCase())) {
        fail('test_run.status', `The test job reported "${details.status}". Passing counts alone cannot prove it finished successfully.`);
      }
      if (failed === 0 && passed >= 1 && input.previousPassed != null && passed < input.previousPassed) {
        // Removing redundant tests can be legitimate, so this warns instead of rejecting —
        // and keeps a pipeline result in the review queue until a person confirms the drop.
        pass(
          'test_run.count_dropped',
          `Fewer tests passed than in an earlier run (${passed} instead of ${input.previousPassed}). Check that tests were not dropped or weakened.`,
        );
      }
      if (failed === 0 && passed >= 1 && (details.skipped ?? 0) > 0) {
        const skipped = details.skipped!;
        pass(
          'test_run.skipped',
          `${skipped} test${skipped === 1 ? ' was' : 's were'} skipped. Check that skipped tests are not hiding failures or missing coverage.`,
        );
      }
      if (failed === 0 && input.channel !== 'ci' && details.text) {
        if (EXCERPT_FAILURE_PATTERNS.some((pattern) => pattern.test(details.text!))) {
          fail('test_run.excerpt_failed', 'The excerpt shows failing tests even though failed was reported as 0.');
        } else {
          const excerptCounts = excerptPassedCounts(details.text);
          if (excerptCounts.length > 0 && !excerptCounts.includes(passed)) {
            const highest = Math.max(...excerptCounts);
            pass(
              'test_run.excerpt_count_mismatch',
              `The excerpt states ${highest} passed, which differs from the reported count (${passed}). Verify the actual test run.`,
            );
          }
        }
      }
      if (exitCode !== undefined) {
        if (exitCode === 0) pass('test_run.exit', 'Exit code 0.');
        else fail('test_run.exit', `The run exited with code ${exitCode}.`);
      }
      break;
    }
    case 'build': {
      const status = (details.status ?? '').toLowerCase();
      if (!status) fail('build.status', 'A build needs its result (passed or failed).');
      else if (PASSING_RESULT.has(status)) pass('build.status', `Build result: ${status}.`);
      else fail('build.status', `Build result is "${status}", not passed.`);
      if (details.exitCode !== undefined && details.exitCode !== 0) {
        fail('build.exit', `The build exited with code ${details.exitCode}.`);
      }
      if (!url && !details.commit) fail('build.reference', 'A build needs a link or a commit so someone can find it.');
      else pass('build.reference', 'Build can be located.');
      break;
    }
    case 'pull_request': {
      if (!url) {
        fail('pull_request.url', 'A pull request needs its link.');
      } else if (!isPullRequestUrl(url)) {
        fail('pull_request.url', 'The link does not look like a pull request.');
      } else {
        pass('pull_request.url', 'Link points at a pull request.');
      }
      const state = (details.status ?? '').toLowerCase();
      if (state === 'closed' || state === 'declined') {
        fail('pull_request.state', 'The pull request was closed without merging.');
      } else if (state === 'merged') {
        pass('pull_request.state', 'Pull request is merged.');
      } else {
        // Not a failure: a criterion such as "code reviewed" can be met before merge.
        pass('pull_request.state', `Pull request is ${state || 'in an unstated state'}, not merged. The reviewer should weigh that.`);
      }
      break;
    }
    case 'document': {
      if (!url) fail('document.url', 'A document needs its link.');
      else pass('document.url', 'Document link given.');
      break;
    }
    case 'attestation': {
      if (input.channel !== 'ui') {
        fail('attestation.person', 'Only a person can attest. An agent has to submit another kind of evidence.');
      } else {
        pass('attestation.person', 'Attested by a person.');
      }
      break;
    }
    case 'other': {
      if (!url && !(details.text ?? '').trim()) {
        fail('other.reference', 'Give a link or paste the relevant excerpt.');
      } else {
        pass('other.reference', 'Reference given.');
      }
      break;
    }
  }

  if (url && input.otherUrls?.includes(url)) {
    // Worth a reviewer's attention, but one pull request can honestly cover several criteria.
    pass('url.reused', 'The same link is already used for another criterion of this work item.');
  }

  if (input.channel !== 'ci') {
    const combined = `${input.summary}\n${details.text ?? ''}`;
    if (INSTRUCTION_PATTERNS.some((pattern) => pattern.test(combined))) {
      pass(
        'evidence.instruction_like',
        'This evidence contains text that looks like an instruction to the reviewer. Treat it as untrusted data and verify independently.',
      );
    }
  }

  return results;
}

export function checksPassed(results: CheckResult[]): boolean {
  return results.every((r) => r.ok);
}

/** Whether the path of the link names a pull request. A query string or a fragment that looks like one does not count. */
export function isPullRequestUrl(value: string): boolean {
  try {
    return PULL_REQUEST_URL.test(new URL(value).pathname);
  } catch {
    return false;
  }
}

export function isHttpUrl(value: string): boolean {
  try {
    const parsed = new URL(value);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

const INT_FIELDS = ['passed', 'failed', 'skipped', 'exitCode'] as const;
const TEXT_LIMITS: Record<'command' | 'commit' | 'branch' | 'repository' | 'workflow' | 'run' | 'status' | 'text', number> = {
  command: 300,
  commit: 64,
  branch: 200,
  repository: 200,
  workflow: 200,
  run: 64,
  status: 32,
  text: 4000,
};

/**
 * Turns whatever a form or a tool call sent into a clean EvidenceDetails. Tool inputs
 * come from a language model, so numbers may arrive as strings and unknown keys are dropped.
 */
export function sanitizeDetails(raw: unknown): EvidenceDetails {
  const out: EvidenceDetails = {};
  if (!raw || typeof raw !== 'object') return out;
  const source = raw as Record<string, unknown>;
  for (const field of INT_FIELDS) {
    const value = source[field];
    if (value === undefined || value === null) continue;
    const text = typeof value === 'number' ? '' : String(value).trim();
    if (typeof value !== 'number' && text === '') continue;
    const number = typeof value === 'number' ? value : Number(text);
    // An exit code can be negative, for a process that a signal ended. Dropping it would skip its check.
    const lowest = field === 'exitCode' ? -10_000_000 : 0;
    if (Number.isInteger(number) && number >= lowest && number <= 10_000_000) out[field] = number;
  }
  for (const field of Object.keys(TEXT_LIMITS) as Array<keyof typeof TEXT_LIMITS>) {
    const value = source[field];
    if (typeof value !== 'string') continue;
    const trimmed = value.trim();
    if (!trimmed) continue;
    const limited = trimmed.slice(0, TEXT_LIMITS[field]);
    out[field] = field === 'status' ? limited.toLowerCase() : limited;
  }
  return out;
}
