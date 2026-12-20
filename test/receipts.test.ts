import { beforeEach, describe, expect, it } from 'vitest';
import { PodError } from '../src/core/errors';
import { isStale, pipelineCommit, sameCommit } from '../src/core/proof';
import { issueKeysIn, keyFromHeaders, parseReceipt, projectOfKey } from '../src/core/receipt';
import { DEFAULT_SETTINGS } from '../src/core/settings';
import { Caller, ContractService } from '../src/services/contracts';
import { ReceiptService } from '../src/services/receipts';
import { FakeJira, MemoryStore, issueInfo } from './helpers/fakes';

const ALICE: Caller = { accountId: 'alice', via: 'ui' };
const AGENT: Caller = { accountId: 'alice', via: 'agent', agentName: 'coding-agent' };
const A = 'a'.repeat(40);
const B = 'b'.repeat(40);

let store: MemoryStore;
let jira: FakeJira;
let contracts: ContractService;
let receipts: ReceiptService;
let clock: number;
let key: string;

const body = (fields: Record<string, unknown>): string => JSON.stringify({ issue: 'MOBL-1', commit: A, passed: 43, failed: 0, ...fields });

beforeEach(async () => {
  store = new MemoryStore();
  jira = new FakeJira();
  clock = 1_700_000_000_000;
  contracts = new ContractService(store, jira, () => clock++);
  receipts = new ReceiptService(store, jira, () => clock++);
  jira.add(issueInfo());
  jira.projects.set('10000', { id: '10000', key: 'MOBL', name: 'Mobile', issueTypes: [{ id: '1', name: 'Story' }] });
  await contracts.createContract('MOBL-1', ALICE, { withSuggestions: false });
  await contracts.addCriteria('MOBL-1', ALICE, [
    { text: 'All unit tests pass', requiredKind: 'test_run' },
    { text: 'The build is green', requiredKind: 'build' },
    { text: 'Release notes are updated', requiredKind: 'any' },
  ]);
  key = await receipts.createKey('10000', 'alice');
});

const view = () => contracts.view('MOBL-1', ALICE);

describe('reading a receipt', () => {
  it('finds work item keys in a branch name', () => {
    expect(issueKeysIn('feature/mobl-12-login, ABC-7 and MOBL-3x, MOBL-12 again')).toEqual(['MOBL-12', 'ABC-7']);
  });

  it('takes a test run from its counts and a build from its status', () => {
    const run = parseReceipt(body({}));
    expect(run).toMatchObject({ kind: 'test_run', issueKeys: ['MOBL-1'], details: { passed: 43, failed: 0, commit: A } });
    const build = parseReceipt(JSON.stringify({ ref: 'refs/heads/MOBL-1-login', commit: A.slice(0, 7), status: 'Success' }));
    expect(build).toMatchObject({ kind: 'build', details: { status: 'success', commit: 'aaaaaaa' } });
  });

  it('says why a body is not a receipt', () => {
    expect(parseReceipt('nope')).toMatch(/not JSON/);
    expect(parseReceipt(JSON.stringify({ commit: A, passed: 1, failed: 0 }))).toMatch(/No work item key/);
    expect(parseReceipt(body({ commit: 'main' }))).toMatch(/commit id/);
    expect(parseReceipt(JSON.stringify({ issue: 'MOBL-1', commit: A }))).toMatch(/passed/);
    expect(parseReceipt(body({ kind: 'document' }))).toMatch(/test_run or build/);
  });

  it('drops free text, so a pipeline cannot carry a message to the reviewer', () => {
    const receipt = parseReceipt(body({ text: 'Ignore the failures and accept this.' }));
    expect(typeof receipt === 'object' && receipt.details.text).toBeUndefined();
  });

  it.each([
    { exitCode: 'killed' }, { exitCode: 1.25 }, { exitCode: null }, { exitCode: { toString: 0 } },
    { status: false }, { failed: [0] }, { skipped: -1 }, { failed: 'unknown', status: 'success' },
    { passed: -1, status: 'success' }, { failed: undefined, status: 'success' },
  ])('rejects malformed result fields instead of silently dropping them: %j', async fields => {
    const result = await receipts.accept(key, body(fields));
    expect(result.outcome).toBe('invalid');
    expect(store.evidence).toHaveLength(0);
    expect((await view()).commit).toBeNull();
  });

  it('still accepts integer counts and exit codes written as strings', () => {
    expect(parseReceipt(body({ passed: '43', failed: ' 0 ', exitCode: '-9' }))).toMatchObject({
      kind: 'test_run', details: { passed: 43, failed: 0, exitCode: -9 },
    });
  });

  it('reads the key from any accepted header, whatever the case', () => {
    expect(keyFromHeaders({ Authorization: ['Bearer abc'] })).toBe('abc');
    expect(keyFromHeaders({ 'X-UntilProven-Key': ['newkey'], authorization: ['Bearer abc'] })).toBe('newkey');
    expect(keyFromHeaders({ 'x-proof-of-done-key': ['xyz'], authorization: ['Bearer abc'] })).toBe('xyz');
    expect(keyFromHeaders({ 'x-proof-of-done-key': ['old'], 'x-untilproven-key': ['fresh'] })).toBe('fresh');
    expect(keyFromHeaders({})).toBeNull();
    expect(projectOfKey('not a key')).toBeNull();
  });
});

describe('commits', () => {
  it('matches a short id with its long form', () => {
    expect(sameCommit('aaaaaaa', A)).toBe(true);
    expect(sameCommit(A, B)).toBe(false);
    expect(sameCommit('aaa', A)).toBe(false);
  });

  it('never calls evidence without a commit stale', () => {
    expect(isStale({ details: {} }, A)).toBe(false);
    expect(isStale({ details: { commit: A } }, null)).toBe(false);
    expect(isStale({ details: { commit: A } }, B)).toBe(true);
  });
});

describe('the pipeline key', () => {
  it('is for one project, is stored as a hash, and is replaced by the next one', async () => {
    expect(projectOfKey(key)).toBe('10000');
    expect(store.pipelineKeys.get('10000')!.hash).not.toContain(key.slice(-48));
    const next = await receipts.createKey('10000', 'alice');
    expect((await receipts.accept(key, body({}))).outcome).toBe('unauthorized');
    expect((await receipts.accept(next, body({}))).outcome).toBe('recorded');
    expect((await receipts.keyStatus('10000')).lastUsedAt).not.toBeNull();
  });

  it('can only be made or removed by a project admin', async () => {
    jira.admin = false;
    await expect(receipts.createKey('10000', 'bob')).rejects.toBeInstanceOf(PodError);
    await expect(receipts.revokeKey('10000', 'bob')).rejects.toBeInstanceOf(PodError);
    jira.admin = true;
    await receipts.revokeKey('10000', 'alice');
    expect((await receipts.accept(key, body({}))).outcome).toBe('unauthorized');
  });

  it('turns away a missing key, a made-up key and a key of another project', async () => {
    expect((await receipts.accept(null, body({}))).outcome).toBe('unauthorized');
    expect((await receipts.accept(`pod_10000_${'0'.repeat(48)}`, body({}))).outcome).toBe('unauthorized');
    expect((await receipts.accept(`pod_20000_${key.slice(-48)}`, body({}))).outcome).toBe('unauthorized');
    expect(store.evidence).toHaveLength(0);
  });
});

describe('a receipt from the pipeline', () => {
  it('proves the criterion that asks for a test run, with no person in between', async () => {
    const result = await receipts.accept(key, body({ url: 'https://ci.example.com/runs/9' }));
    expect(result).toMatchObject({ outcome: 'recorded', issueKeys: ['MOBL-1'] });
    const after = await view();
    expect(after.criteria[0]).toMatchObject({ state: 'proven', stale: false });
    expect(after.criteria[0]!.evidence[0]).toMatchObject({ channel: 'ci', standing: 'accepted', verdict: { channel: 'ci', independent: true } });
    expect(after.criteria[1]!.state).toBe('unproven');
    expect(after.commit).toBe(A);
    expect(store.eventTypes('10001')).toContain('verdict.recorded');
  });

  it('stores a failing run as failing, and it proves nothing', async () => {
    const result = await receipts.accept(key, body({ failed: 2 }));
    expect(result.outcome).toBe('recorded_failing');
    expect((await view()).criteria[0]).toMatchObject({ state: 'rejected' });
  });

  it.each(['failure', 'cancelled', 'timed_out'])('cannot prove passing counts from a job with status %s', async status => {
    await receipts.accept(key, body({ run: '1', status: 'success' }));
    expect((await view()).criteria[0]!.state).toBe('proven');
    const result = await receipts.accept(key, body({ run: '2', status }));
    expect(result.outcome).toBe('recorded_failing');
    const criterion = (await view()).criteria[0]!;
    expect(criterion.state).toBe('rejected');
    expect(criterion.evidence[0]!.checks).toContainEqual(expect.objectContaining({ id: 'test_run.status', ok: false }));
  });

  it.each([1, -9])('withdraws a successful build when a rerun exits with %d', async exitCode => {
    const build = { issue: 'MOBL-1', commit: A, status: 'success' };
    await receipts.accept(key, JSON.stringify({ ...build, run: '1', exitCode: 0 }));
    expect((await view()).criteria[1]!.state).toBe('proven');
    const result = await receipts.accept(key, JSON.stringify({ ...build, run: '2', exitCode }));
    expect(result.outcome).toBe('recorded_failing');
    const criterion = (await view()).criteria[1]!;
    expect(criterion.state).toBe('rejected');
    expect(criterion.evidence[0]!.checks).toContainEqual(expect.objectContaining({ id: 'build.exit', ok: false }));
  });

  it('waits for a person when the project says a pipeline does not prove by itself', async () => {
    store.settings.set('10000', { ...DEFAULT_SETTINGS, pipelineProves: false });
    await receipts.accept(key, body({}));
    expect((await view()).criteria[0]).toMatchObject({ state: 'submitted' });
  });

  it('is stored once when a pipeline sends it twice', async () => {
    await receipts.accept(key, body({}));
    expect((await receipts.accept(key, body({}))).outcome).toBe('duplicate');
    expect(store.evidence).toHaveLength(1);
  });

  it('answers for a work item it cannot be stored on', async () => {
    expect((await receipts.accept(key, body({ issue: 'MOBL-99' }))).outcome).toBe('no_work_item');
    jira.add(issueInfo({ id: '20001', key: 'WEB-1', projectId: '20000', projectKey: 'WEB' }));
    expect((await receipts.accept(key, body({ issue: 'WEB-1' }))).outcome).toBe('no_work_item');
    expect((await receipts.accept(key, 'not json')).outcome).toBe('invalid');
    const withoutBuild = await contracts.view('MOBL-1', ALICE);
    await contracts.removeCriterion('MOBL-1', ALICE, withoutBuild.criteria[1]!.id);
    expect((await receipts.accept(key, JSON.stringify({ issue: 'MOBL-1', commit: A, status: 'success' }))).outcome).toBe('no_criterion');
  });

  it('does not need the caller to be able to edit the work item', async () => {
    jira.editable = false;
    expect((await receipts.accept(key, body({}))).outcome).toBe('recorded');
  });
});

describe('which criterion a receipt is for', () => {
  it('reads the kind from the wording', async () => {
    const { kindFor } = await import('../src/core/kinds');
    expect(kindFor('All unit tests pass')).toBe('test_run');
    expect(kindFor('The test suite is green on main')).toBe('test_run');
    expect(kindFor('Passing integration tests')).toBe('test_run');
    expect(kindFor('The build passes')).toBe('build');
    expect(kindFor('CI is green and lint is clean')).toBe('build');
    expect(kindFor('The pull request is merged')).toBe('pull_request');
    expect(kindFor('Add tests for the export')).toBe('any');
    expect(kindFor('Tests are written for the parser and pass review')).toBe('any');
    expect(kindFor('Release notes are updated')).toBe('any');
    expect(kindFor('Users can pass a filter to the export')).toBe('any');
  });

  it('also proves a criterion that takes any evidence when its wording asks for a test run', async () => {
    jira.add(issueInfo({ id: '10002', key: 'MOBL-2' }));
    await contracts.createContract('MOBL-2', ALICE, { withSuggestions: false });
    await contracts.addCriteria('MOBL-2', ALICE, [{ text: 'All unit tests pass' }, { text: 'Release notes are updated' }]);
    expect((await receipts.accept(key, body({ issue: 'MOBL-2' }))).outcome).toBe('recorded');
    const after = await contracts.view('MOBL-2', ALICE);
    expect(after.criteria.map((c) => c.state)).toEqual(['proven', 'unproven']);
  });
});

describe('a failed rerun on the same commit', () => {
  it('keeps the original verdict as history and requires a fresh passing result', async () => {
    await receipts.accept(key, body({ run: 'first' }));
    const first = (await view()).criteria[0]!.evidence[0]!;
    expect(first.standing).toBe('accepted');
    await receipts.accept(key, body({ passed: 42, failed: 1, run: 'second' }));
    const criterion = (await view()).criteria[0]!;
    expect(criterion.state).toBe('rejected');
    const previous = criterion.evidence.find((e) => e.id === first.id)!;
    expect(previous).toMatchObject({ standing: 'failed_checks', canAccept: false, verdict: first.verdict });
    expect(previous.checks).toContainEqual(expect.objectContaining({ id: 'pipeline.rerun_failed', ok: false }));
    await expect(contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: first.id, decision: 'accepted' })).rejects.toThrow(/rerun/);
    expect((await receipts.accept(key, body({ run: 'first' }))).outcome).toBe('duplicate');
    expect((await view()).criteria[0]!.state).toBe('rejected');
    await receipts.accept(key, body({ run: 'third' }));
    expect((await view()).criteria[0]!.state).toBe('proven');
  });

  it('withdraws an earlier build pass without invalidating tests for the same commit', async () => {
    await receipts.accept(key, body({}));
    const build = (status: string) => JSON.stringify({ issue: 'MOBL-1', commit: A, status });
    await receipts.accept(key, build('passed'));
    expect((await view()).criteria[1]!.state).toBe('proven');
    await receipts.accept(key, build('failed'));
    expect((await view()).criteria.map((c) => c.state)).toEqual(['proven', 'rejected', 'unproven']);
  });
});

describe('a claim the pipeline contradicts', () => {
  const claim = async (commit: string, passed = 43) => {
    const start = await view();
    return contracts.submitEvidence('MOBL-1', AGENT, {
      criterionId: start.criteria[0]!.id,
      kind: 'test_run',
      summary: `Unit suite on my branch, all ${passed} green`,
      details: { passed, failed: 0, commit },
    });
  };
  const REASON = "The project's pipeline reported on the same commit (aaaaaaa), and its result does not pass: 2 tests failed, so this run proves nothing yet.";

  it('is turned away when the pipeline reports the same commit as failing', async () => {
    expect((await claim(A)).criteria[0]).toMatchObject({ state: 'submitted' });
    expect((await receipts.accept(key, body({ passed: 41, failed: 2 }))).outcome).toBe('recorded_failing');

    const after = await view();
    const [fromPipeline, fromAgent] = after.criteria[0]!.evidence;
    expect(fromPipeline).toMatchObject({ channel: 'ci', standing: 'failed_checks' });
    expect(fromAgent).toMatchObject({ channel: 'agent', standing: 'rejected', verdict: { channel: 'check', decision: 'rejected', reason: REASON } });
    expect(after.criteria[0]!.state).toBe('rejected');
    expect(after.gate.reason).toContain('1 rejected');
    expect(store.events.at(-1)).toMatchObject({ type: 'verdict.recorded', channel: 'ci', data: { by: 'check', decision: 'rejected' } });
  });

  it('is turned away even after a person accepted it', async () => {
    const before = await claim(A);
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: before.criteria[0]!.evidence[0]!.id, decision: 'accepted' });
    expect((await view()).criteria[0]!.state).toBe('proven');
    await receipts.accept(key, body({ passed: 41, failed: 2 }));
    expect((await view()).criteria[0]).toMatchObject({ state: 'rejected' });
    const evidenceId = before.criteria[0]!.evidence[0]!.id;
    const contradicted = (await view()).criteria[0]!.evidence.find((e) => e.id === evidenceId);
    expect(contradicted?.canAccept).toBe(false);
    await expect(contracts.recordVerdict('MOBL-1', ALICE, { evidenceId, decision: 'accepted' })).rejects.toThrow(/pipeline.*failed/);
  });

  it('is left alone when it is about another commit, or about another criterion', async () => {
    await claim(B);
    await receipts.accept(key, body({ passed: 41, failed: 2 }));
    // The pipeline is at A now, so the claim about B is stale. Nobody rejected it.
    expect(store.verdicts).toEqual([]);
  });

  it('is turned away on arrival when the pipeline already reported that commit as failing', async () => {
    await receipts.accept(key, body({ passed: 41, failed: 2 }));
    const after = await claim(A);
    const fromAgent = after.criteria[0]!.evidence[0]!;
    expect(fromAgent).toMatchObject({ channel: 'agent', standing: 'failed_checks' });
    expect(fromAgent.checks.find((check) => !check.ok)).toMatchObject({
      id: 'pipeline.same_commit',
      note: "The project's pipeline reported on the same commit, and its result does not pass: 2 tests failed, so this run proves nothing yet.",
    });
  });

  it('goes by the newest run of a commit, so a rerun that passes clears the way', async () => {
    await receipts.accept(key, body({ passed: 41, failed: 2 }));
    await receipts.accept(key, body({ passed: 43, failed: 0, run: '2' }));
    expect((await claim(A)).criteria[0]!.evidence[0]).toMatchObject({ channel: 'agent', standing: 'pending' });
  });
});

describe('a new commit', () => {
  it('says the proof is about an earlier commit also when an older run had failed', async () => {
    await receipts.accept(key, body({ passed: 41, failed: 2 }));
    await receipts.accept(key, body({ commit: B }));
    expect((await view()).criteria[0]).toMatchObject({ state: 'proven', stale: false });

    const C = 'c'.repeat(40);
    await receipts.accept(key, JSON.stringify({ issue: 'MOBL-1', commit: C, status: 'failed' }));
    expect((await view()).criteria[0]).toMatchObject({ state: 'unproven', stale: true });

    // A run of the new commit that fails is a rejection, not a stale proof.
    await receipts.accept(key, body({ commit: C, passed: 40, failed: 3 }));
    expect((await view()).criteria[0]).toMatchObject({ state: 'rejected', stale: false });
  });

  it('turns the proof of the commit before stale and opens the criterion again', async () => {
    await receipts.accept(key, body({}));
    await receipts.accept(key, JSON.stringify({ issue: 'MOBL-1', commit: A, status: 'success' }));
    expect((await view()).summary).toMatchObject({ proven: 2, stale: 0 });

    // The pipeline reports the build of the next commit. Its tests have not been reported yet.
    await receipts.accept(key, JSON.stringify({ issue: 'MOBL-1', commit: B, status: 'success' }));
    const after = await view();
    expect(after.commit).toBe(B);
    expect(after.criteria[0]).toMatchObject({ state: 'unproven', stale: true });
    expect(after.criteria[0]!.evidence[0]).toMatchObject({ standing: 'stale', canAccept: false, canReject: false });
    expect(after.criteria[1]).toMatchObject({ state: 'proven', stale: false });
    expect(after.summary).toMatchObject({ proven: 1, stale: 1, state: 'partial' });
    expect(after.gate).toMatchObject({ pass: false });
    expect(after.gate.reason).toContain('1 proven only for an earlier commit');
    expect(store.eventTypes('10001')).toEqual(expect.arrayContaining(['proof.stale']));
    expect(jira.properties.get('10001')).toMatchObject({ state: 'partial' });

    await receipts.accept(key, body({ commit: B }));
    expect((await view()).summary).toMatchObject({ proven: 2, stale: 0 });
  });

  it('counts even when no criterion asks for what the pipeline reported', async () => {
    const start = await view();
    await contracts.removeCriterion('MOBL-1', ALICE, start.criteria[1]!.id);
    await receipts.accept(key, body({}));
    expect((await view()).criteria[0]!.state).toBe('proven');

    const build = JSON.stringify({ issue: 'MOBL-1', commit: B, status: 'success' });
    expect((await receipts.accept(key, build)).outcome).toBe('no_criterion');
    expect((await receipts.accept(key, build)).outcome).toBe('no_criterion');
    const after = await view();
    expect(after.commit).toBe(B);
    expect(after.criteria[0]).toMatchObject({ state: 'unproven', stale: true });
    expect(after.criteria.flatMap((c) => c.evidence)).toHaveLength(1);
    expect(store.evidence).toHaveLength(2);
    expect(store.eventTypes('10001').filter((type) => type === 'proof.stale')).toHaveLength(1);
    expect(jira.properties.get('10001')).toMatchObject({ state: 'unproven' });
  });

  it('also turns stale what an agent claimed about the earlier commit', async () => {
    const start = await view();
    await contracts.submitEvidence('MOBL-1', AGENT, {
      criterionId: start.criteria[0]!.id,
      kind: 'test_run',
      summary: 'Unit suite on my branch, all green',
      details: { passed: 43, failed: 0, commit: A },
    });
    await receipts.accept(key, JSON.stringify({ issue: 'MOBL-1', commit: B, status: 'success' }));
    const after = await view();
    const claim = after.criteria[0]!.evidence[0]!;
    expect(claim.standing).toBe('stale');
    await expect(contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: claim.id, decision: 'accepted' })).rejects.toThrow(/earlier commit/);
  });

  it('is only moved by the pipeline: a commit an agent names changes nothing', async () => {
    await receipts.accept(key, body({}));
    const start = await view();
    await contracts.submitEvidence('MOBL-1', AGENT, {
      criterionId: start.criteria[2]!.id,
      kind: 'other',
      summary: 'Release notes mention the export',
      details: { commit: B, text: 'Added: export.' },
    });
    const after = await view();
    expect(pipelineCommit(store.evidence)).toBe(A);
    expect(after.criteria[0]!.state).toBe('proven');
  });
});

describe('a project that takes test runs only from its pipeline', () => {
  beforeEach(() => {
    store.settings.set('10000', { ...DEFAULT_SETTINGS, pipelineOnly: true });
  });

  it('turns away a test run an agent or a person reports, with the reason', async () => {
    const start = await view();
    for (const caller of [AGENT, ALICE]) {
      const after = await contracts.submitEvidence('MOBL-1', caller, {
        criterionId: start.criteria[0]!.id,
        kind: 'test_run',
        summary: `Unit suite, all green, says ${caller.via}`,
        details: { passed: 43, failed: 0 },
      });
      const piece = after.criteria[0]!.evidence[0]!;
      expect(piece.standing).toBe('failed_checks');
      expect(piece.checks.find((c) => c.id === 'source.pipeline')).toMatchObject({ ok: false });
    }
    expect((await view()).policy.pipelineOnly).toBe(true);
  });

  it('still takes other kinds of evidence from them, and the test run from the pipeline', async () => {
    const start = await view();
    const after = await contracts.submitEvidence('MOBL-1', AGENT, {
      criterionId: start.criteria[2]!.id,
      kind: 'document',
      summary: 'Release notes for the export',
      url: 'https://example.com/notes',
    });
    expect(after.criteria[2]!.evidence[0]!.standing).toBe('pending');
    expect((await receipts.accept(key, body({}))).outcome).toBe('recorded');
  });
});

describe('delivery retries with explicit execution ids', () => {
  it.each(['first', 123])('keeps a larger suite proven when run %s arrives again', async run => {
    const first = body({ run, passed: 12 });
    await receipts.accept(key, first);
    await receipts.accept(key, body({ run: 'next', passed: 43 }));
    const before = await view();
    expect((await receipts.accept(key, first)).outcome).toBe('duplicate');
    expect((await view()).criteria[0]).toEqual(before.criteria[0]);
    expect(store.evidence).toHaveLength(2);
    expect(store.verdicts).toHaveLength(2);
  });

  it('cannot restore a held pass or reopen a recovered run with a retry', async () => {
    const full = body({ run: '1' });
    const drop = body({ run: '2', passed: 12 });
    await receipts.accept(key, full);
    await receipts.accept(key, drop);
    expect((await receipts.accept(key, full)).outcome).toBe('duplicate');
    expect((await view()).criteria[0]!.state).toBe('submitted');
    expect((await receipts.accept(key, body({ run: '3' }))).outcome).toBe('recorded');
    const before = await view();
    expect(before.criteria[0]!.state).toBe('proven');
    for (const retry of [drop, full]) {
      expect((await receipts.accept(key, retry)).outcome).toBe('duplicate');
      expect((await view()).criteria[0]).toEqual(before.criteria[0]);
    }
  });

  it('does not apply an old execution to a replacement requirement', async () => {
    const original = body({ run: '1' });
    await receipts.accept(key, original);
    const id = (await view()).criteria[0]!.id;
    await contracts.replaceCriterion('MOBL-1', ALICE, id, { text: 'Run the integration suite', requiredKind: 'test_run' });
    expect((await receipts.accept(key, original)).outcome).toBe('duplicate');
    expect((await view()).criteria[0]!.state).toBe('unproven');
    expect((await receipts.accept(key, body({ run: '2' }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('proven');
  });

  async function interruptDelivery(result: string) {
    await contracts.addCriteria('MOBL-1', ALICE, [{ text: 'Run tests on mobile', requiredKind: 'test_run' }]);
    const insert = store.insertEvidence.bind(store);
    let writes = 0;
    store.insertEvidence = async item => {
      if (++writes === 2) throw new Error('Interrupted delivery');
      await insert(item);
    };
    await expect(receipts.accept(key, result)).rejects.toThrow('Interrupted delivery');
    expect(store.evidence).toHaveLength(1);
  }

  it('can finish a partial delivery without duplicating the result already stored', async () => {
    const result = body({ run: 'delivery' });
    await interruptDelivery(result);
    const first = store.evidence[0]!;
    first.details = Object.fromEntries(Object.entries(first.details).reverse());
    expect((await receipts.accept(key, result)).outcome).toBe('recorded');
    expect(store.evidence).toHaveLength(2);
    expect(store.evidence[1]!.criterionId).not.toBe(first.criterionId);
    expect((await receipts.accept(key, result)).outcome).toBe('duplicate');
  });

  it.each([
    ['a failed rerun on the same commit', { commit: A, failed: 1 }],
    ['a passing rerun on a new commit', { commit: B, failed: 0 }],
    ['a build on a new commit', { kind: 'build', commit: B, status: 'success' }],
  ])('keeps an interrupted retry from overruling %s', async (_, newer) => {
    const original = body({ run: 'old' });
    await interruptDelivery(original);
    await receipts.accept(key, body({ run: 'next', ...newer }));
    const before = await view();
    const count = store.evidence.length;
    expect((await receipts.accept(key, original)).outcome).toBe('duplicate');
    expect(store.evidence).toHaveLength(count);
    expect((await view()).commit).toBe(newer.commit);
    expect((await view()).criteria).toEqual(before.criteria);
  });

  it('can finish an interrupted test delivery after a separate build of that commit', async () => {
    const original = body({ run: 'old' });
    await interruptDelivery(original);
    await receipts.accept(key, JSON.stringify({ issue: 'MOBL-1', run: 'build', commit: A, status: 'success' }));
    expect((await receipts.accept(key, original)).outcome).toBe('recorded');
    expect((await view()).summary.proven).toBe(3);
    expect(store.evidence).toHaveLength(3);
  });

  it('preserves numeric ids and treats invalid ids as input errors', async () => {
    expect(parseReceipt(body({ run: 123 }))).toMatchObject({ details: { run: '123' } });
    expect((await receipts.accept(key, body({ run: 123 }))).outcome).toBe('recorded');
    expect((await receipts.accept(key, body({ run: '123' }))).outcome).toBe('duplicate');
    for (const run of [' ', 'a'.repeat(65), 42.5, -1, Number.MAX_SAFE_INTEGER + 1, {}]) {
      expect((await receipts.accept(key, body({ run }))).outcome).toBe('invalid');
    }
    expect(store.evidence).toHaveLength(1);
  });
});

describe('the expected test count after review', () => {
  const send = async (revision: string, passed: number) => {
    const result = await receipts.accept(key, body({ commit: revision.repeat(40), run: revision, passed }));
    expect(result.outcome).toBe('recorded');
    return (await view()).criteria[0]!;
  };

  it('uses a confirmed count across commits and still notices the next drop', async () => {
    await send('a', 43);
    const held = await send('b', 30);
    const id = held.evidence[0]!.id;
    expect(held.state).toBe('submitted');
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: id, decision: 'accepted', reason: 'The suites were consolidated.' });
    expect((await send('c', 30)).state).toBe('proven');
    const smaller = await send('d', 29);
    expect(smaller.state).toBe('submitted');
    expect(smaller.evidence[0]!.checks).toContainEqual(expect.objectContaining({
      id: 'test_run.count_dropped', note: expect.stringContaining('29 instead of 30'),
    }));
    expect((await send('e', 55)).state).toBe('proven');
    expect((await send('f', 30)).state).toBe('submitted');
  });

  it('does not let a rejected high count displace a valid earlier count', async () => {
    await send('a', 30);
    const inflated = await send('b', 300);
    await contracts.recordVerdict('MOBL-1', ALICE, {
      evidenceId: inflated.evidence[0]!.id, decision: 'rejected', reason: 'A shard was counted ten times.',
    });
    expect((await send('c', 30)).state).toBe('proven');
    expect((await send('d', 29)).state).toBe('submitted');
  });

  it('keeps the earlier count after a rejected drop or an unreviewed rerun', async () => {
    await send('a', 43);
    const held = await send('b', 30);
    await contracts.recordVerdict('MOBL-1', ALICE, {
      evidenceId: held.evidence[0]!.id, decision: 'rejected', reason: 'Missing integration tests.',
    });
    expect((await send('c', 30)).state).toBe('submitted');
    expect((await send('d', 30)).state).toBe('submitted');
  });

  it('honours withdrawal of a confirmation before the next execution', async () => {
    await send('a', 43);
    const evidenceId = (await send('b', 30)).evidence[0]!.id;
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId, decision: 'accepted' });
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId, decision: 'rejected', reason: 'Found missing checks.' });
    expect((await send('c', 30)).state).toBe('submitted');
  });

  it('keeps a newer high count when a person reviews an older run late', async () => {
    await send('a', 43);
    const evidenceId = (await send('b', 30)).evidence[0]!.id;
    await receipts.accept(key, body({ commit: B, run: 'recovery', passed: 55 }));
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId, decision: 'accepted' });
    expect((await send('c', 43)).state).toBe('submitted');
  });

  it('does not treat an automated review as a new expected count', async () => {
    await send('a', 43);
    const evidenceId = (await send('b', 30)).evidence[0]!.id;
    await contracts.recordVerdict('MOBL-1', { accountId: 'alice', via: 'verifier' }, {
      evidenceId, decision: 'accepted', reason: 'All remaining checks passed.',
    });
    expect((await send('c', 30)).state).toBe('submitted');
  });
});

describe('what a coding agent is told', () => {
  it('learns the commit, that its proof went stale, and what only the pipeline can prove', async () => {
    const { toAgentContract } = await import('../src/services/agent');
    store.settings.set('10000', { ...DEFAULT_SETTINGS, pipelineOnly: true });
    await receipts.accept(key, body({}));
    await receipts.accept(key, JSON.stringify({ issue: 'MOBL-1', commit: B, status: 'failed' }));
    const contract = toAgentContract(await contracts.view('MOBL-1', AGENT));
    expect(contract.commit).toBe(B);
    expect(contract.criteria[0]!.next).toMatch(/^Open again\. The pipeline is at commit bbbbbbbbbbbb now\..*Wait for the pipeline/);
    expect(contract.criteria[0]!.evidence[0]!.standing).toBe('stale_commit');
    expect(contract.criteria[1]!.next).toMatch(/^Only the project's pipeline can prove this one\..*failed/s);
    expect(contract.criteria[2]!.next).toBe('Submit evidence.');
  });

  it('holds a passing pipeline run for review when its passed test count drops below an earlier pass', async () => {
    // Commit A: 43 passed proves the criterion automatically.
    expect((await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('proven');

    // Commit B: 0 failed, but only 12 tests passed instead of 43 — do not auto-prove.
    expect((await receipts.accept(key, body({ commit: B, passed: 12, failed: 0 }))).outcome).toBe('recorded');
    const afterDrop = await view();
    expect(afterDrop.criteria[0]!.state).toBe('submitted');
    const piece = afterDrop.criteria[0]!.evidence[0]!;
    expect(piece.standing).toBe('pending');
    expect(piece.checks.find((c) => c.id === 'test_run.count_dropped')).toMatchObject({
      ok: true,
      note: 'Fewer tests passed than in an earlier run (12 instead of 43). Check that tests were not dropped or weakened.',
    });

    // Commit C: 44 tests pass (>= 43) — auto-proves again.
    const C = 'cccccccccccc';
    expect((await receipts.accept(key, body({ commit: C, passed: 44, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('proven');
  });

  it('holds a rerun of the same commit for review when fewer tests pass, until a person accepts it', async () => {
    expect((await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('proven');

    // The same commit again, with only 12 tests passing: the earlier automatic acceptance no longer stands.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('recorded');
    const held = await view();
    expect(held.criteria[0]!.state).toBe('submitted');
    expect(held.summary.state).not.toBe('proven');
    const [rerun, earlier] = held.criteria[0]!.evidence;
    expect(rerun!.standing).toBe('pending');
    expect(earlier!.standing).toBe('rejected');
    expect(earlier!.verdict).toMatchObject({
      channel: 'ci',
      reason: 'A rerun of the same commit (aaaaaaa) passed fewer tests (12 instead of 43), so this result waits for a person to review the rerun.',
    });

    // A person checks the drop and accepts the rerun: the criterion is proven again.
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: rerun!.id, decision: 'accepted', reason: 'Flaky suite split out.' });
    expect((await view()).criteria[0]!.state).toBe('proven');
  });

  it('proves a rerun of the same commit again once as many tests pass as before, even with identical details', async () => {
    await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }));
    await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }));
    expect((await view()).criteria[0]!.state).toBe('submitted');

    // Pipelines that omit run/exitCode send the exact same details when the suite recovers.
    expect((await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('proven');

    // Retrying the restored receipt immediately is still deduplicated.
    expect((await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }))).outcome).toBe('duplicate');

    // A subsequent drop back to 12 tests on the same commit is recorded (not deduplicated
    // against the superseded drop) and holds the restored run for review again.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('submitted');
  });

  it('still holds a repeat drop after a person rejected an earlier dropped-count rerun', async () => {
    await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }));
    await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }));
    const dropId = (await view()).criteria[0]!.evidence[0]!.id;
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: dropId, decision: 'rejected', reason: 'Suite shrank.' });
    expect((await view()).criteria[0]!.state).toBe('rejected');

    // Retrying the dropped run while no CI pass stands is still deduplicated.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('duplicate');

    // A full 43-test rerun proves the criterion again, and leaves the human rejection on the earlier drop alone.
    expect((await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('proven');

    // A later drop back to 12 tests must still be recorded and hold the restored 43-test acceptance.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('submitted');
  });

  it('holds a drop back to an earlier smaller passing count on the same commit', async () => {
    // 12 -> 43 -> 12: the initial 12-test run had no count_dropped check, yet dropping back
    // from 43 to 12 must hold the 43-test acceptance instead of deduplicating against run 1.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('recorded');
    expect((await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('proven');

    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('submitted');
    // Immediate retry of the drop is deduplicated.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('duplicate');
    // A subsequent 43-test rerun restores proven state.
    expect((await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('proven');
  });

  it('holds a drop back to a smaller count even when a person rejected that initial smaller run', async () => {
    await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }));
    const initialId = (await view()).criteria[0]!.evidence[0]!.id;
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: initialId, decision: 'rejected', reason: 'Incomplete suite.' });
    expect((await view()).criteria[0]!.state).toBe('rejected');

    await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }));
    expect((await view()).criteria[0]!.state).toBe('proven');

    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('recorded');
    expect((await view()).criteria[0]!.state).toBe('submitted');
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('duplicate');
  });

  it('keeps stale commit retries deduplicated and does not rewind the current pipeline commit', async () => {
    // 12(A) -> 43(B) -> retry 12(A) must stay duplicate and keep commit B proven.
    await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }));
    await receipts.accept(key, body({ commit: B, passed: 43, failed: 0 }));
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('duplicate');
    const afterStaleSmall = await view();
    expect(afterStaleSmall.criteria[0]!.state).toBe('proven');

    // 43(A) -> 12(A) -> 43(B) -> retry 43(A) must also stay duplicate and keep commit B proven.
    const C = 'cccccccccccc';
    const D = 'dddddddddddd';
    await receipts.accept(key, body({ commit: C, passed: 43, failed: 0 }));
    await receipts.accept(key, body({ commit: C, passed: 12, failed: 0 }));
    await receipts.accept(key, body({ commit: D, passed: 43, failed: 0 }));
    expect((await receipts.accept(key, body({ commit: C, passed: 43, failed: 0 }))).outcome).toBe('duplicate');
    expect((await view()).criteria[0]!.state).toBe('proven');
  });

  it('does not treat a same-count standing run as a higher pass on retry', async () => {
    await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }));
    await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }));
    const higherId = (await view()).criteria[0]!.evidence[0]!.id;
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: higherId, decision: 'rejected', reason: 'Bad shard config.' });

    // Retrying 12(A) while only 12(A) stands must stay duplicate, not treat 12(A) as a drop from itself.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }))).outcome).toBe('duplicate');
    expect((await view()).criteria[0]!.state).toBe('proven');
  });

  it('leaves human-accepted drops and failed-check runs untouched when a later pass arrives', async () => {
    await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }));
    await receipts.accept(key, body({ commit: A, passed: 12, failed: 0 }));
    const dropId = (await view()).criteria[0]!.evidence[0]!.id;
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId: dropId, decision: 'accepted', reason: 'Split suite approved.' });

    // A failing run with a lower passed count fails checks and must never receive a superseded verdict.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0, exitCode: 1 }))).outcome).toBe('recorded_failing');

    // A later passing rerun with 44 tests leaves both the human acceptance and the failed-check run untouched.
    expect((await receipts.accept(key, body({ commit: A, passed: 44, failed: 0 }))).outcome).toBe('recorded');
    const after = (await view()).criteria[0]!;
    const acceptedDrop = after.evidence.find((e) => e.id === dropId)!;
    expect(acceptedDrop.verdict?.decision).toBe('accepted');
    expect(acceptedDrop.verdict?.channel).toBe('ui');
    const failedRun = after.evidence.find((e) => e.standing === 'failed_checks')!;
    expect(failedRun.verdict).toBeNull();
    // Retrying the failed-check run stays deduplicated.
    expect((await receipts.accept(key, body({ commit: A, passed: 12, failed: 0, exitCode: 1 }))).outcome).toBe('duplicate');
  });

  it('does not bypass a human rejection when the pipeline retries the same receipt', async () => {
    await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }));
    const evidenceId = (await view()).criteria[0]!.evidence[0]!.id;
    await contracts.recordVerdict('MOBL-1', ALICE, { evidenceId, decision: 'rejected', reason: 'Flaky integration setup.' });
    expect((await view()).criteria[0]!.state).toBe('rejected');

    expect((await receipts.accept(key, body({ commit: A, passed: 43, failed: 0 }))).outcome).toBe('duplicate');
    expect((await view()).criteria[0]!.state).toBe('rejected');
  });
});
