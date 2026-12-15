import type { ReactElement } from 'react';
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { SAMPLE_ITEMS } from '../src/core/sample';
import { DEFAULT_SETTINGS } from '../src/core/settings';
import type { IssueInfo } from '../src/jira/gateway';
import { Caller, ContractService } from '../src/services/contracts';
import { GateService } from '../src/services/gate';
import { doc, h, p, ul } from './helpers/adf';
import { issueInfo } from './helpers/fakes';
import { Page, mount } from './helpers/page';
import { World, resetWorld, world } from './helpers/world';

/**
 * Mounts the three pages on stand-ins for Forge and uses them as a person would. The
 * resolvers, the services and the checks underneath are the real ones. This covers
 * what the pages say and do. How Jira draws them needs a browser.
 */

vi.mock('@forge/react', () => import('./helpers/forge-react'));
vi.mock('@forge/bridge', () => import('./helpers/forge-bridge'));
vi.mock('@forge/api', () => ({
  default: {},
  route: () => '',
  isForgePlatformError: () => false,
  webTrigger: { getUrl: async () => 'https://example.webtrigger.atlassian.app/public/abc' },
}));
vi.mock('../src/store/sql-store', async () => {
  const helpers = await import('./helpers/world');
  return {
    SqlContractStore: class {
      constructor() {
        return helpers.forward(() => helpers.world().store);
      }
    },
  };
});
vi.mock('../src/jira/forge-gateway', async () => {
  const helpers = await import('./helpers/world');
  return {
    ForgeJiraGateway: class {
      constructor() {
        return helpers.forward(() => helpers.world().jira);
      }
    },
  };
});
vi.mock('../src/graph/forge-graph', async () => {
  const helpers = await import('./helpers/world');
  return {
    ForgeGraphGateway: class {
      constructor() {
        return helpers.forward(() => helpers.world().graph);
      }
    },
  };
});

const DESCRIPTION = doc(
  p('As a user I want to log in.'),
  h(2, 'Acceptance criteria'),
  ul('Login works with email and password', 'All unit tests pass', 'Release notes are updated'),
);

const ALICE: Caller = { accountId: 'alice', via: 'ui' };
const BOB: Caller = { accountId: 'bob', via: 'ui' };
const AGENT: Caller = { accountId: 'alice', via: 'agent', agentName: 'claude-code' };
const VERIFIER: Caller = { accountId: 'alice', via: 'verifier' };

const TEST_RUN = { kind: 'test_run', summary: 'Full unit suite on the login branch', url: 'https://ci.example.com/runs/42', details: { passed: 120, failed: 0 } };
const FAILED_RUN = { kind: 'test_run', summary: 'Unit suite after the login change', details: { passed: 118, failed: 2 } };
const PULL_REQUEST = { kind: 'pull_request', summary: 'The change that adds the login form', url: 'https://github.com/acme/mobile/pull/12', details: { status: 'merged' } };

let pages: Record<'panel' | 'project' | 'settings', ReactElement>;
const mounted: Page[] = [];

beforeAll(async () => {
  // Each page module hands its root to ForgeReconciler when it loads.
  const { rendered } = await import('./helpers/forge-react');
  const root = async (load: () => Promise<unknown>): Promise<ReactElement> => {
    await load();
    return rendered.at(-1)!;
  };
  pages = {
    panel: await root(() => import('../src/frontend/issue-panel')),
    project: await root(() => import('../src/frontend/project-page')),
    settings: await root(() => import('../src/frontend/project-settings')),
  };
});

/** A tab's session storage. A browser has one, and Node has one only from version 25 on. */
function tabStorage(): Storage {
  const held = new Map<string, string>();
  return {
    getItem: (name: string) => held.get(name) ?? null,
    setItem: (name: string, value: string) => void held.set(name, value),
    removeItem: (name: string) => void held.delete(name),
    clear: () => held.clear(),
    key: () => null,
    get length() {
      return held.size;
    },
  };
}

// The panel notes in the tab's storage that it looks for verdicts. A new test is a new tab.
beforeEach(() => {
  vi.stubGlobal('sessionStorage', tabStorage());
});

afterEach(() => {
  for (const page of mounted.splice(0)) page.unmount();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function show(page: ReactElement): Promise<Page> {
  const shown = await mount(page);
  mounted.push(shown);
  return shown;
}

/** The badges that say where a piece of evidence comes from. */
const SOURCES = ["Agent's claim", 'Typed by a person', 'Pipeline', 'Sample pipeline', 'Teamwork Graph', 'Sample data'];
/** The badges that say how things stand, without the ones that say where evidence comes from. */
const states = (page: Page): string[] => page.labels('Lozenge').filter((label) => !SOURCES.includes(label));
const sources = (page: Page): string[] => page.labels('Lozenge').filter((label) => SOURCES.includes(label));

/** A fresh world with MOBL-1 in it, for the issue panel of that work item. */
function onWorkItem(overrides: Partial<IssueInfo> = {}): World {
  const fresh = resetWorld();
  const issue = fresh.jira.add(issueInfo({ description: DESCRIPTION, ...overrides }));
  fresh.extension = { issue: { id: issue.id, key: issue.key }, project: { id: issue.projectId, key: issue.projectKey } };
  return fresh;
}

/** A fresh world for a page of the project Mobile Dev. */
function onProject(): World {
  const fresh = resetWorld();
  fresh.extension = { project: { id: '10000', key: 'MOBL' } };
  return fresh;
}

/** The service behind the resolvers, for what happens away from the page. */
const elsewhere = (): ContractService => new ContractService(world().store, world().jira);

/** A contract on MOBL-1 with the three criteria of the description. */
const contract = () => elsewhere().createContract('MOBL-1', ALICE, { withSuggestions: true });

/** A contract whose first criterion has a passing test run from Alice's coding agent. Returns the id of that evidence. */
async function contractWithAgentEvidence(): Promise<string> {
  const created = await contract();
  const view = await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: created.criteria[0]!.id, ...TEST_RUN });
  return view.criteria[0]!.evidence[0]!.id;
}

/** A contract whose first criterion has a merged pull request from Alice's coding agent. */
async function contractWithPullRequest(): Promise<void> {
  const created = await contract();
  await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: created.criteria[0]!.id, ...PULL_REQUEST });
}

const count = (items: string[], wanted: string): number => items.filter((item) => item === wanted).length;

describe('the issue panel', () => {
  it('offers the criteria it found and starts the contract with them', async () => {
    onWorkItem();
    const page = await show(pages.panel);
    expect(page.text()).toContain('A done contract lists what has to be true before MOBL-1 can close');
    expect(page.text()).toContain('3 criteria were found for this work item:');
    expect(page.text()).toContain('From the description, under "Acceptance criteria"');
    expect(page.buttons()).toEqual(['Create contract with these 3 criteria', 'Start empty']);

    await page.press('Create contract with these 3 criteria');
    expect(page.text()).toContain('0 of 3 criteria proven');
    expect(page.text()).toContain('Not ready to close. 3 of 3 criteria are not proven (3 with no evidence).');
    expect(page.labels('Lozenge')).toEqual(['Not proven', 'No evidence', 'No evidence', 'No evidence']);
    expect(world().calls).toEqual(['getContract', 'createContract']);
  });

  it('starts an empty contract and offers the criteria it leaves out', async () => {
    onWorkItem();
    const page = await show(pages.panel);
    await page.press('Start empty');
    expect(page.labels('Lozenge')).toEqual(['No criteria']);
    expect(page.text()).toContain('This contract has no criteria yet. Add the first one below.');
    expect(page.text()).toContain('3 criteria for this work item are not in the contract, for example "Login works with email and password"');

    await page.press('Add them');
    expect(page.text()).toContain('0 of 3 criteria proven');
    expect(page.buttons()).not.toContain('Add them');
  });

  it('takes a typed criterion where the description has none', async () => {
    onWorkItem({ description: null });
    const page = await show(pages.panel);
    expect(page.text()).toContain('No acceptance criteria were found in the description.');
    await page.press('Add criterion');
    expect(page.text()).toContain('Write the criterion first (at least 3 characters).');

    await page.type('criterion', 'Login works with a passkey');
    await page.pick('criterion-kind', 'test_run');
    await page.press('Add criterion');
    expect(page.text()).toContain('0 of 1 criterion proven');
    expect(page.text()).toContain('Not ready to close. The one criterion has no evidence.');
    expect(page.labels('Lozenge')).toEqual(['Not proven', 'No evidence', 'Needs a test run']);
    expect(page.text()).toContain('Added by hand');

    await page.type('criterion', 'login works with a passkey');
    await page.press('Add criterion');
    expect(page.text()).toContain('"login works with a passkey" is already in the contract.');
  });

  it('shows what an agent submitted and what the checks turned away', async () => {
    onWorkItem();
    const created = await contract();
    await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: created.criteria[0]!.id, ...TEST_RUN });
    await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: created.criteria[1]!.id, ...FAILED_RUN });
    const page = await show(pages.panel);
    expect(states(page)).toEqual(['Not proven', 'Waiting for a check', 'Waiting for a check', 'Evidence rejected', 'Failed checks', 'No evidence']);
    // Each piece of evidence says where it comes from, and the summary says what still blocks closing.
    expect(sources(page)).toEqual(["Agent's claim", "Agent's claim"]);
    expect(page.text()).toContain('What still blocks it');
    expect(page.text()).toContain('Login works with email and password: One piece of evidence waits for a check.');
    expect(page.text()).toContain('All unit tests pass: The evidence was turned away. 2 tests failed, so this run proves nothing yet.');
    expect(page.text()).toContain('Release notes are updated: No evidence yet.');
    expect(page.text()).toContain('Submitted by the agent claude-code, just now');
    expect(page.text()).toContain('120 passed, 0 failed');
    expect(page.text()).toContain('2 tests failed, so this run proves nothing yet.');
    expect(page.all('Link').map((link) => link.props['href'])).toEqual(['https://ci.example.com/runs/42']);
    // Evidence that failed its checks is not up for review.
    expect(count(page.buttons(), 'Review')).toBe(1);
    expect(page.text()).toContain('1 piece of evidence waits for a check.');
  });

  it.each(['javascript:alert(document.domain)', 'data:text/html,<script>alert(1)</script>'])(
    'shows evidence that came with the link %s without a link',
    async (url) => {
      onWorkItem();
      const created = await contract();
      await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: created.criteria[0]!.id, kind: 'document', summary: 'The release notes for the login change', url });
      const page = await show(pages.panel);
      expect(page.labels('Lozenge')).toContain('Failed checks');
      expect(page.text()).toContain('The link must be an http or https address.');
      expect(page.all('Link')).toEqual([]);
      expect(page.text()).not.toContain(url);
    },
  );

  it('hands the waiting evidence to the Proof Verifier and picks up its verdict', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    onWorkItem();
    const evidenceId = await contractWithAgentEvidence();
    const page = await show(pages.panel);

    await page.press('Ask Proof Verifier');
    expect(world().rovoOpened).toEqual([
      { type: 'forge', agentKey: 'proof-verifier', agentName: 'Proof Verifier', prompt: 'Review the evidence that waits for a verdict on MOBL-1.' },
    ]);
    expect(page.text()).toContain('The Proof Verifier has the evidence in Rovo chat. Its verdicts show up here.');

    await elsewhere().recordVerdict('MOBL-1', VERIFIER, { evidenceId, decision: 'accepted', reason: 'The run covers the login path and nothing failed.' });
    expect(page.text()).not.toContain('Accepted by the Proof Verifier');

    await page.run(() => vi.advanceTimersByTime(8_000));
    expect(page.text()).toContain('Accepted by the Proof Verifier, asked by');
    expect(page.text()).toContain('just now. The run covers the login path and nothing failed.');
    expect(page.text()).toContain('1 of 3 criteria proven');
    // Nothing waits any more, so the panel stops asking and stops looking.
    expect(page.buttons()).not.toContain('Ask Proof Verifier');
    const calls = world().calls.length;
    await page.run(() => vi.advanceTimersByTime(60_000));
    expect(world().calls).toHaveLength(calls);
  });

  it('stops looking for verdicts after five minutes', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
    onWorkItem();
    await contractWithAgentEvidence();
    const page = await show(pages.panel);
    await page.press('Ask Proof Verifier');

    await page.run(() => vi.advanceTimersByTime(4 * 60_000));
    expect(page.text()).toContain('The Proof Verifier has the evidence in Rovo chat.');
    expect(count(world().calls, 'getContract')).toBe(1 + 30);

    await page.run(() => vi.advanceTimersByTime(2 * 60_000));
    expect(page.text()).toContain('1 piece of evidence waits for a check.');
    const calls = world().calls.length;
    await page.run(() => vi.advanceTimersByTime(60_000));
    expect(world().calls).toHaveLength(calls);
  });

  it('goes on looking for the verdict when Jira draws the panel again', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    onWorkItem();
    const evidenceId = await contractWithAgentEvidence();
    await (await show(pages.panel)).press('Ask Proof Verifier');

    // Rovo chat opens beside the work item, and Jira puts a new panel where the old one was.
    mounted.pop()!.unmount();
    const page = await show(pages.panel);
    expect(page.text()).toContain('The Proof Verifier has the evidence in Rovo chat. Its verdicts show up here.');

    await elsewhere().recordVerdict('MOBL-1', VERIFIER, { evidenceId, decision: 'accepted', reason: 'The run covers the login path and nothing failed.' });
    await page.run(() => vi.advanceTimersByTime(8_000));
    expect(page.text()).toContain('Accepted by the Proof Verifier, asked by');

    // With the verdict in, a panel drawn after this one has nothing left to look for.
    mounted.pop()!.unmount();
    const later = await show(pages.panel);
    const calls = world().calls.length;
    await later.run(() => vi.advanceTimersByTime(60_000));
    expect(world().calls).toHaveLength(calls);
  });

  it('says so when Rovo chat does not open', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    onWorkItem().rovoOpenFails = true;
    await contractWithAgentEvidence();
    const page = await show(pages.panel);
    await page.press('Ask Proof Verifier');
    expect(page.text()).toContain('Rovo chat did not open from here. Open Rovo chat yourself and choose the Proof Verifier agent.');
    expect(page.text()).toContain('1 piece of evidence waits for a check.');

    // No chat has the evidence, so a panel drawn after this one does not look for verdicts either.
    mounted.pop()!.unmount();
    const later = await show(pages.panel);
    expect(later.text()).toContain('1 piece of evidence waits for a check.');
    const calls = world().calls.length;
    await later.run(() => vi.advanceTimersByTime(60_000));
    expect(world().calls).toHaveLength(calls);
  });

  it('asks the Proof Verifier why a work item is blocked and shows its repair brief', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    onWorkItem();
    const created = await contract();
    await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: created.criteria[1]!.id, ...FAILED_RUN });
    const page = await show(pages.panel);
    expect(page.text()).toContain('The Proof Verifier can explain what blocks this and write a repair brief for the coding agent.');

    await page.press('Ask why it is blocked');
    expect(world().rovoOpened).toEqual([
      { type: 'forge', agentKey: 'proof-verifier', agentName: 'Proof Verifier', prompt: 'Explain what blocks MOBL-1 and write a repair brief for the coding agent.' },
    ]);
    expect(page.text()).toContain('The Proof Verifier is explaining this in Rovo chat. Its repair brief shows up here.');

    const brief = 'All unit tests pass: 2 tests failed in the run the agent sent.\nFix them and send the full run again.';
    await elsewhere().writeBrief('MOBL-1', VERIFIER, brief);
    await page.run(() => vi.advanceTimersByTime(8_000));
    expect(page.text()).toContain('Repair brief for the coding agent');
    expect(page.text()).toContain('All unit tests pass: 2 tests failed in the run the agent sent.');
    expect(page.text()).toContain('Fix them and send the full run again.');
    expect(page.text()).toContain('Written by the Proof Verifier just now, asked by');
    expect(page.text()).toContain('It is advice and proves nothing. The verdicts stay with you.');
    // The brief is in, so the panel stops looking.
    const calls = world().calls.length;
    await page.run(() => vi.advanceTimersByTime(60_000));
    expect(world().calls).toHaveLength(calls);
    // It decided nothing.
    expect(page.text()).toContain('0 of 3 criteria proven');

    await page.press('Remove brief');
    expect(page.text()).not.toContain('Repair brief for the coding agent');
    expect(page.buttons()).toContain('Ask why it is blocked');
  });

  it('offers no explanation where nothing was turned away, and shows a brief to someone who cannot edit', async () => {
    const fresh = onWorkItem();
    await contractWithAgentEvidence();
    const page = await show(pages.panel);
    expect(page.buttons()).not.toContain('Ask why it is blocked');
    mounted.pop()!.unmount();

    await elsewhere().writeBrief('MOBL-1', VERIFIER, 'Login works with email and password: the run covers it, and it waits for a review.');
    fresh.jira.editable = false;
    const reader = await show(pages.panel);
    expect(reader.text()).toContain('Repair brief for the coding agent');
    expect(reader.buttons()).not.toContain('Remove brief');
    expect(reader.buttons()).not.toContain('Ask again');
  });

  it('leaves the Proof Verifier out where Rovo is off', async () => {
    onWorkItem().rovoEnabled = false;
    await contractWithAgentEvidence();
    const page = await show(pages.panel);
    expect(page.buttons()).not.toContain('Ask Proof Verifier');
    expect(page.buttons()).toContain('Review');
  });

  it('lets a person accept what their own agent submitted', async () => {
    onWorkItem();
    await contractWithAgentEvidence();
    const page = await show(pages.panel);

    await page.press('Review');
    expect(page.dialog.text()).toContain('Review evidence');
    expect(page.dialog.text()).toContain('Test run. Submitted by the agent claude-code');
    expect(page.dialog.text()).toContain('120 tests passed.');
    expect(page.dialog.buttons()).toEqual(['Cancel', 'Reject', 'Accept']);

    await page.dialog.press('Accept');
    expect(page.all('Modal')).toHaveLength(0);
    expect(states(page)).toEqual(['Partly proven', 'Proven', 'Accepted', 'No evidence', 'No evidence']);
    expect(page.text()).toContain('Not ready to close. 2 of 3 criteria are not proven (2 with no evidence).');
  });

  it('asks for a reason before it rejects', async () => {
    onWorkItem();
    await contractWithAgentEvidence();
    const page = await show(pages.panel);

    await page.press('Review');
    await page.dialog.press('Reject');
    expect(page.dialog.text()).toContain('Say why this evidence does not prove the criterion.');
    expect(world().calls).not.toContain('recordVerdict');

    await page.dialog.type('verdict-reason', 'The run is from another branch.');
    await page.dialog.press('Reject');
    expect(page.all('Modal')).toHaveLength(0);
    expect(states(page)).toEqual(['Not proven', 'Evidence rejected', 'Rejected', 'No evidence', 'No evidence']);
    expect(page.text()).toContain('just now. The run is from another branch.');
  });

  it('shows the reviewer what the Teamwork Graph holds about a pull request', async () => {
    const { graph } = onWorkItem();
    await contractWithPullRequest();
    graph.link('10001', [{ state: 'open' }]);
    const page = await show(pages.panel);

    await page.press('Review');
    expect(page.dialog.text()).toContain('Teamwork Graph');
    expect(page.dialog.text()).toContain('The evidence says this pull request is merged, but the Teamwork Graph has it as open.');
    expect(states(page.dialog)).toEqual(['Waiting for a check', 'Differs']);
    expect(world().calls).toEqual(['getContract', 'getGraphNote']);
    expect(graph.asked).toEqual(['10001']);
    // The note is advice. The decision stays with the reviewer.
    expect(page.dialog.buttons()).toEqual(['Cancel', 'Reject', 'Accept']);
    await page.dialog.press('Accept');
    expect(states(page)).toEqual(['Partly proven', 'Proven', 'Accepted', 'No evidence', 'No evidence']);
  });

  it('says it is asking the graph until the answer is there', async () => {
    const { graph } = onWorkItem();
    await contractWithPullRequest();
    graph.link('10001', [{}]);
    const page = await show(pages.panel);
    const answer = graph.hold();

    await page.start('Review');
    expect(page.dialog.text()).toContain('Asking what Jira links to this work item.');
    expect(states(page.dialog)).toEqual(['Waiting for a check']);
    // The reviewer does not have to wait for it.
    expect(page.dialog.buttons()).toEqual(['Cancel', 'Reject', 'Accept']);

    answer();
    await page.settle();
    expect(page.dialog.text()).not.toContain('Asking what Jira links to this work item.');
    expect(page.dialog.text()).toContain('The Teamwork Graph links this pull request to the work item and has it as merged.');
    expect(states(page.dialog)).toEqual(['Waiting for a check', 'Confirmed']);
  });

  it('says so when the graph gives no answer, and reviews without it', async () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    const { graph } = onWorkItem();
    await contractWithPullRequest();
    graph.mood = 'down';
    const page = await show(pages.panel);

    await page.press('Review');
    expect(world().calls).toEqual(['getContract', 'getGraphNote']);
    expect(page.dialog.text()).toContain('The Teamwork Graph did not answer. You can judge without it, or ask again.');
    expect(page.dialog.text()).not.toContain('Asking what Jira links');
    expect(states(page.dialog)).toEqual(['Waiting for a check']);
    expect(page.dialog.buttons()).toEqual(['Ask again', 'Cancel', 'Reject', 'Accept']);
    expect(warn).toHaveBeenCalledTimes(1);

    await page.dialog.press('Accept');
    expect(page.all('Modal')).toHaveLength(0);
    expect(states(page)).toEqual(['Partly proven', 'Proven', 'Accepted', 'No evidence', 'No evidence']);
  });

  it('asks the graph again when the reviewer wants it to', async () => {
    vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    const { graph } = onWorkItem();
    await contractWithPullRequest();
    graph.mood = 'down';
    const page = await show(pages.panel);
    await page.press('Review');

    graph.mood = 'up';
    graph.link('10001', [{}]);
    await page.dialog.press('Ask again');
    expect(world().calls).toEqual(['getContract', 'getGraphNote', 'getGraphNote']);
    expect(page.dialog.text()).not.toContain('did not answer');
    expect(page.dialog.text()).toContain('The Teamwork Graph links this pull request to the work item and has it as merged.');
    expect(states(page.dialog)).toEqual(['Waiting for a check', 'Confirmed']);
    expect(page.dialog.buttons()).toEqual(['Cancel', 'Reject', 'Accept']);
  });

  it('does not ask the graph about a test run', async () => {
    const { graph } = onWorkItem();
    await contractWithAgentEvidence();
    const page = await show(pages.panel);

    await page.press('Review');
    expect(page.dialog.text()).not.toContain('Teamwork Graph');
    expect(page.dialog.text()).not.toContain('Asking what Jira links');
    expect(world().calls).toEqual(['getContract']);
    expect(graph.asked).toEqual([]);
  });

  it('tones down Review and matches the reason hint once evidence is already decided', async () => {
    onWorkItem();
    await contractWithAgentEvidence();
    const page = await show(pages.panel);

    const buttonNamed = (label: string) => page.all('Button').find((button) => (button.children ?? []).join('') === label);
    expect(buttonNamed('Review')!.props['appearance']).toBe('primary');

    await page.press('Review');
    expect(page.dialog.text()).toContain('Needed to reject. Worth a line when you accept, so the next reader knows what you checked.');
    await page.dialog.type('verdict-reason', 'The run skipped the integration tests.');
    await page.dialog.press('Reject');

    expect(buttonNamed('Review')!.props['appearance']).toBe('default');
    await page.press('Review');
    expect(page.dialog.buttons()).toEqual(['Cancel', 'Accept']);
    expect(page.dialog.text()).toContain('Worth a line when you accept, so the next reader knows what you checked.');
    expect(page.dialog.text()).not.toContain('Needed to reject.');

    await page.dialog.press('Accept');
    expect(buttonNamed('Reject')!.props['appearance']).toBe('default');
    await page.press('Reject');
    expect(page.dialog.buttons()).toEqual(['Cancel', 'Reject']);
    expect(page.dialog.text()).toContain('Needed to reject, so the next reader knows why.');
    expect(page.dialog.text()).not.toContain('when you accept');
  });

  it('lets a project admin save a rejection reason as a project note for future agents', async () => {
    const fresh = onWorkItem();
    await contractWithAgentEvidence();
    const page = await show(pages.panel);

    await page.press('Review');
    await page.dialog.type('verdict-reason', 'Call the description service instead of hardcoding tool text.');
    await page.dialog.tick('Save this rejection reason as a project note for future coding agents', true);
    await page.dialog.press('Reject');

    expect(fresh.store.settings.get('10000')!.agentNotes).toEqual([
      'Call the description service instead of hardcoding tool text.',
    ]);
    await page.press('History');
    expect(page.dialog.text()).toContain('saved a project note for future coding agents: "Call the description service instead of hardcoding tool text."');
  });

  it('hides the project note option in Review for non-admins', async () => {
    const fresh = onWorkItem();
    fresh.jira.admin = false;
    await contractWithAgentEvidence();
    const page = await show(pages.panel);

    await page.press('Review');
    expect(page.dialog.text()).not.toContain('Save this rejection reason as a project note');
  });

  it('checks evidence entered by hand before it stores it, and leaves the verdict to someone else', async () => {
    onWorkItem();
    await contract();
    const page = await show(pages.panel);

    await page.press('Add evidence');
    expect(page.dialog.text()).toContain('Login works with email and password');
    await page.dialog.press('Add evidence');
    expect(page.dialog.text()).toContain('Choose what kind of evidence this is.');

    await page.dialog.pick('evidence-kind', 'test_run');
    await page.dialog.type('evidence-summary', 'Full unit suite on the login branch');
    await page.dialog.type('evidence-passed', '118');
    await page.dialog.type('evidence-failed', '2');
    await page.dialog.press('Add evidence');
    expect(page.dialog.text()).toContain('This would not count as evidence yet');
    expect(page.dialog.text()).toContain('2 tests failed, so this run proves nothing yet.');
    expect(world().calls).not.toContain('submitEvidence');

    await page.dialog.type('evidence-failed', '0');
    await page.dialog.type('evidence-command', 'npm test');
    await page.dialog.press('Add evidence');
    expect(page.all('Modal')).toHaveLength(0);
    expect(page.text()).toContain('Added by hand, just now');
    expect(page.text()).toContain('118 passed, 0 failed');
    expect(page.text()).toContain('Command: npm test');
    // Someone alone on a site reads here how to get past the rule.
    expect(page.text()).toContain(
      "You added this evidence, so someone else has to accept it. A project admin can turn that rule off for a team of one, in the project's UntilProven settings.",
    );
    expect(page.buttons()).not.toContain('Review');

    // A second person opens the panel.
    world().accountId = 'bob';
    await page.press('Refresh');
    await page.press('Review');
    await page.dialog.press('Accept');
    expect(states(page)).toEqual(['Partly proven', 'Proven', 'Accepted', 'No evidence', 'No evidence']);
  });

  it('shows a pasted excerpt with its line breaks and folds a long one', async () => {
    const log = Array.from({ length: 8 }, (_, index) => `deploy step ${index + 1} ok`).join('\n');
    onWorkItem();
    await contract();
    const page = await show(pages.panel);

    await page.press('Add evidence');
    await page.dialog.pick('evidence-kind', 'other');
    await page.dialog.type('evidence-summary', 'The end of the deploy log on staging');
    await page.dialog.type('evidence-text', log);
    await page.dialog.press('Add evidence');
    expect(page.all('CodeBlock').map((block) => block.props['text'])).toEqual([log.split('\n').slice(0, 6).join('\n')]);

    await page.press('Show the whole excerpt');
    expect(page.all('CodeBlock')[0]!.props).toMatchObject({ text: log, showLineNumbers: false, shouldWrapLongLines: true });
    await page.press('Show less of the excerpt');

    // The review dialog shows all of it, because the reviewer has to read it.
    world().accountId = 'bob';
    await page.press('Refresh');
    await page.press('Review');
    expect(page.dialog.all('CodeBlock').map((block) => block.props['text'])).toEqual([log]);
    expect(page.dialog.buttons()).toEqual(['Cancel', 'Reject', 'Accept']);
  });

  it('starts the form on the kind the wording suggests, and locks it when the criterion needs one kind', async () => {
    onWorkItem();
    const created = await contract();
    await elsewhere().replaceCriterion('MOBL-1', ALICE, created.criteria[0]!.id, { text: created.criteria[0]!.text, requiredKind: 'pull_request' });
    const page = await show(pages.panel);

    await page.press('Add evidence', 1);
    expect(page.dialog.text()).toContain('All unit tests pass');
    expect(page.dialog.field('evidence-kind').props).toMatchObject({ isDisabled: false, value: { value: 'test_run' } });
    await page.dialog.press('Cancel');
    expect(page.all('Modal')).toHaveLength(0);

    await page.press('Add evidence', 2);
    expect(page.dialog.text()).toContain('Release notes are updated');
    expect(page.dialog.field('evidence-kind').props).toMatchObject({ value: { value: 'document' } });
    await page.dialog.press('Cancel');

    await page.press('Add evidence', 0);
    expect(page.dialog.field('evidence-kind').props).toMatchObject({ isDisabled: true, value: { value: 'pull_request' } });
    expect(page.dialog.text()).toContain('This criterion only takes a pull request.');
    await page.dialog.type('evidence-summary', 'Adds the email and password form to the login screen');
    await page.dialog.type('evidence-url', 'https://example.com/login');
    await page.dialog.press('Add evidence');
    expect(page.dialog.text()).toContain('The link does not look like a pull request.');

    await page.dialog.type('evidence-url', 'https://github.com/example/shop/pull/7');
    await page.dialog.pick('evidence-state', 'merged');
    await page.dialog.press('Add evidence');
    expect(page.all('Modal')).toHaveLength(0);
    expect(page.labels('Lozenge').slice(0, 4)).toEqual(['Not proven', 'Waiting for a check', 'Needs a pull request', 'Waiting for a check']);
    expect(page.text()).toContain('State: merged');
  });

  it('counts an attestation by the assignee as a self-review', async () => {
    onWorkItem({ assigneeAccountId: 'alice' });
    await contract();
    const page = await show(pages.panel);

    await page.press('Add evidence', 2);
    await page.dialog.pick('evidence-kind', 'attestation');
    expect(page.dialog.text()).toContain('An attestation is your own word.');
    await page.dialog.type('evidence-summary', 'I read the published notes and the login change is in them.');
    await page.dialog.press('Add evidence');
    expect(page.text()).toContain('Attested by the assignee of this work item.');
    expect(states(page)).toEqual(['Not proven', 'No evidence', 'No evidence', 'Needs a second person', 'Self-reviewed']);
    expect(page.text()).toContain('1 piece of evidence waits for a check.');
  });

  it('lets a team of one review its own evidence and says that it did', async () => {
    const fresh = onWorkItem();
    await fresh.store.saveSettings('10000', { ...DEFAULT_SETTINGS, requireIndependent: false });
    const created = await contract();
    await elsewhere().submitEvidence('MOBL-1', ALICE, { criterionId: created.criteria[0]!.id, ...TEST_RUN });
    const page = await show(pages.panel);

    await page.press('Review');
    await page.dialog.press('Accept');
    expect(states(page)).toEqual(['Partly proven', 'Proven, self-reviewed', 'Self-reviewed', 'No evidence', 'No evidence']);
  });

  it('changes and removes a criterion, and keeps both in the history', async () => {
    onWorkItem();
    await contractWithAgentEvidence();
    const page = await show(pages.panel);

    await page.press('Edit');
    expect(page.dialog.text()).toContain('This criterion has evidence. Changing or removing it retires that evidence');
    await page.dialog.type('criterion-text', 'Login works with email, password and a passkey');
    await page.dialog.press('Save');
    expect(page.all('Modal')).toHaveLength(0);
    expect(page.text()).toContain('Login works with email, password and a passkey');
    expect(page.text()).not.toContain('Submitted by the agent');
    // The old wording was changed on purpose, so the panel does not offer it again.
    expect(page.buttons()).not.toContain('Add it');

    await page.press('Edit', 1);
    await page.dialog.press('Remove');
    expect(page.text()).toContain('0 of 2 criteria proven');
    expect(page.text()).not.toContain('All unit tests pass');

    await page.press('History');
    const history = page.dialog.text();
    expect(history).toContain('Proof history of MOBL-1');
    expect(history).toContain('created the contract with 3 criteria');
    expect(history).toContain('through an agent, just now');
    expect(history).toContain('submitted test run evidence for "Login works with email and password".');
    expect(history).toContain('changed "Login works with email and password" to "Login works with email, password and a passkey"');
    expect(history).toContain('removed the criterion "All unit tests pass"');
    await page.dialog.press('Close');
    expect(page.all('Modal')).toHaveLength(0);
  });

  it('folds away evidence beyond the newest two', async () => {
    onWorkItem();
    const created = await contract();
    for (const run of ['first', 'second', 'third']) {
      await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: created.criteria[0]!.id, ...TEST_RUN, summary: `The ${run} run of the unit suite` });
    }
    const page = await show(pages.panel);
    expect(count(page.labels('Lozenge'), 'Waiting for a check')).toBe(1 + 2);

    await page.press('Show 1 older');
    expect(count(page.labels('Lozenge'), 'Waiting for a check')).toBe(1 + 3);
    await page.press('Show less');
    expect(page.buttons()).toContain('Show 1 older');
  });

  it('warns on a work item that was closed without proof', async () => {
    onWorkItem({ statusName: 'Done', statusCategory: 'done' });
    await contract();
    const page = await show(pages.panel);
    expect(page.text()).toContain('MOBL-1 is Done, but it is not proven');
    expect(page.text()).toContain('3 of 3 criteria are not proven (3 with no evidence).');
    expect(page.text()).not.toContain('Not ready to close.');
  });

  it('says a proven work item can close', async () => {
    onWorkItem();
    const created = await contract();
    for (const [index, criterion] of created.criteria.entries()) {
      const view = await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: criterion.id, ...TEST_RUN });
      await elsewhere().recordVerdict('MOBL-1', BOB, { evidenceId: view.criteria[index]!.evidence[0]!.id, decision: 'accepted' });
    }
    const page = await show(pages.panel);
    expect(page.labels('Lozenge')[0]).toBe('Proven');
    expect(page.text()).toContain('All 3 criteria are proven. This work item can close.');
    expect(page.all('ProgressBar')[0]!.props).toMatchObject({ value: 1, appearance: 'success' });
    expect(page.buttons()).not.toContain('Ask Proof Verifier');
  });

  it('lets someone who administers the project let a work item through, with a reason', async () => {
    const fresh = onWorkItem();
    await contract();
    const page = await show(pages.panel);
    await page.press('Let it through without proof');
    expect(page.dialog.text()).toContain('This proves nothing. The work item goes on counting as not proven.');
    await page.dialog.press('Let it through');
    expect(page.dialog.text()).toContain('Say why, in at least 10 characters.');

    await page.dialog.type('pass-reason', 'Hotfix for the outage, proof follows tomorrow.');
    await page.dialog.press('Let it through');
    expect(page.all('Modal')).toHaveLength(0);
    expect(page.text()).toContain('Let through the done gate, without proof');
    expect(page.text()).toContain('for 30 more minutes. Reason: Hotfix for the outage, proof follows tomorrow. It is still not proven.');
    expect(page.buttons()).not.toContain('Let it through without proof');
    expect(page.labels('Lozenge')[0]).toBe('Not proven');
    expect(fresh.store.events.at(-1)).toMatchObject({ type: 'gate.pass_granted', actorAccountId: 'alice' });
    expect(await new GateService(fresh.store, fresh.jira).validate('MOBL-1', 'bob')).toEqual({ result: true });
  });

  it('hides the pass warning once every criterion is proven', async () => {
    onWorkItem();
    const created = await contract();
    const page = await show(pages.panel);
    await page.press('Let it through without proof');
    await page.dialog.type('pass-reason', 'Hotfix for the outage, proof follows tomorrow.');
    await page.dialog.press('Let it through');
    expect(page.text()).toContain('Let through the done gate, without proof');

    for (const [index, criterion] of created.criteria.entries()) {
      const view = await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: criterion.id, ...TEST_RUN });
      await elsewhere().recordVerdict('MOBL-1', BOB, { evidenceId: view.criteria[index]!.evidence[0]!.id, decision: 'accepted' });
    }
    await page.press('Refresh');
    expect(page.text()).toContain('All 3 criteria are proven. This work item can close.');
    expect(page.text()).not.toContain('Let through the done gate, without proof');
    expect(page.text()).not.toContain('It is still not proven.');
  });

  it('does not offer that to someone who does not administer the project', async () => {
    const fresh = onWorkItem();
    await contract();
    fresh.jira.admin = false;
    const page = await show(pages.panel);
    expect(page.buttons()).not.toContain('Let it through without proof');
  });

  it('says so when the validator could not check a moment ago, and how to go on', async () => {
    const fresh = onWorkItem();
    await contract();
    const getBundle = fresh.store.getBundle.bind(fresh.store);
    fresh.store.getBundle = async () => {
      throw new Error('The database did not answer.');
    };
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    vi.spyOn(console, 'warn').mockImplementation(() => undefined);
    expect((await new GateService(fresh.store, fresh.jira).validate('MOBL-1', 'bob')).result).toBe(false);
    fresh.store.getBundle = getBundle;

    const page = await show(pages.panel);
    expect(page.text()).toContain('The validator could not check, and refused');
    expect(page.text()).toContain("The app's storage did not answer, so it could not check MOBL-1. This project refuses a transition the app cannot check.");
    expect(page.buttons()).toContain('Let it through without proof');
  });

  it('is read-only for someone who cannot edit the work item', async () => {
    const fresh = onWorkItem();
    await contractWithAgentEvidence();
    fresh.jira.editable = false;
    fresh.jira.admin = false;
    const page = await show(pages.panel);
    expect(page.text()).toContain('You can read this contract. Changing it or adding evidence needs permission to edit the work item.');
    expect(page.text()).toContain('Submitted by the agent claude-code');
    expect(page.buttons()).toEqual(['Refresh', 'History']);
  });

  it('tells someone who cannot edit the work item why there is no contract to create', async () => {
    onWorkItem().jira.editable = false;
    const page = await show(pages.panel);
    expect(page.text()).toContain('You need permission to edit this work item to create its contract.');
    expect(page.buttons()).toEqual([]);
  });

  it('says why it could not load', async () => {
    resetWorld().extension = { issue: { id: '10001' } };
    const page = await show(pages.panel);
    expect(page.text()).toContain('UntilProven could not load');
    expect(page.text()).toContain('Work item 10001 does not exist, or you do not have access to it.');
  });

  it('keeps the details of an unexpected failure out of the page and logs them', async () => {
    onWorkItem().jira.getIssue = async () => {
      throw new Error('Jira is down');
    };
    const logged = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const page = await show(pages.panel);
    expect(page.text()).toContain('Something went wrong on our side. Try again in a moment.');
    expect(page.text()).not.toContain('Jira is down');
    expect(logged).toHaveBeenCalledOnce();
    expect(logged).toHaveBeenCalledWith('UntilProven: getContract failed. Error: Jira is down');
  });
});

describe('the project page', () => {
  it('explains itself on a project with no contracts', async () => {
    onProject();
    const page = await show(pages.project);
    expect(page.text()).toContain('Done means proven. This page shows what in Mobile Dev needs someone now, and which work items still lack proof.');
    expect(page.labels('Lozenge')).toEqual([]);
    expect(page.text()).toContain('Needs someone now');
    expect(page.text()).toContain('Closed without proof');
    expect(page.text()).toContain('Nothing was opened, closed or proven in the last 7 days.');
    expect(page.text()).toContain('No done contracts in this project yet');
    expect(page.text()).toContain('No work item in this project has a done contract yet.');
    expect(page.labels('Tab')).toEqual(['Work under contract', 'Settings']);
    expect(page.all('DynamicTable')).toHaveLength(0);
    expect(world().calls).toEqual(['getProject', 'getGuide']);
  });

  it('offers the guided run to someone who administers the project, and to nobody else', async () => {
    const fresh = onProject();
    const page = await show(pages.project);
    expect(page.text()).toContain('See a false "done" caught, in one minute');
    expect(page.text()).toContain('every record it adds is labelled as sample data');
    expect(page.buttons()).toContain('Start the one-minute run');

    fresh.jira.admin = false;
    const other = await show(pages.project);
    expect(other.text()).not.toContain('See a false "done" caught');
    expect(other.buttons()).not.toContain('Start the one-minute run');
  });

  it('walks through the guided run, with the done gate\'s answer after every step', async () => {
    const fresh = onProject();
    const page = await show(pages.project);
    await page.press('Start the one-minute run');
    expect(page.text()).toContain('1. The app made MOBL-100 with a done contract of one criterion: "All checkout tests pass".');
    expect(page.text()).toContain('The done gate says: The one criterion has no evidence.');
    expect(page.text()).toContain('Step 1 of 6');
    expect(page.all('Link').map((link) => link.props['href'])).toContain('https://example.atlassian.net/browse/MOBL-100');

    await page.press('Next: The agent says it is done');
    expect(page.text()).toContain('The done gate says: The evidence for the one criterion waits for a check.');
    await page.press('Next: The pipeline reports the same commit');
    expect(page.text()).toContain("3. The pipeline ran commit a1f3c9e itself: 10 passed, 2 failed. The app turned the agent's claim away.");
    expect(page.text()).toContain('The done gate says: The evidence for the one criterion was turned away.');
    await page.press('Next: The agent pushes a fix');
    await page.press('Next: The agent pushes one more commit');
    expect(page.text()).toContain('The done gate says: The proof of the one criterion is about an earlier commit.');
    await page.press('Next: The pipeline tests the new commit');

    const answers = page.labels('Lozenge').filter((label) => label === 'Can close' || label === 'Cannot close');
    expect(answers).toEqual(['Cannot close', 'Cannot close', 'Cannot close', 'Can close', 'Cannot close', 'Can close']);
    expect(page.text()).toContain('That is the whole loop');
    expect(page.text()).toContain('Done');
    expect(page.buttons().filter((label) => label.startsWith('Next:'))).toEqual([]);
    // The page read the project again after each step, so the work item is in the table, marked as a sample.
    expect(page.text()).toContain('Sample: Apply a discount code at checkout');
    // It is not one of the five samples.
    expect(page.buttons()).toContain('Load sample data');

    await page.press('Remove the sample');
    expect(fresh.jira.issues.size).toBe(0);
    expect(page.buttons()).toContain('Start the one-minute run');
  });

  it('shows where the guided run stands to someone who comes back to the page', async () => {
    onProject();
    const first = await show(pages.project);
    await first.press('Start the one-minute run');
    await first.press('Next: The agent says it is done');
    const again = await show(pages.project);
    expect(again.text()).toContain('Step 2 of 6');
    expect(again.buttons()).toContain('Next: The pipeline reports the same commit');
  });

  it('loads the sample data in one click and removes it again', async () => {
    const fresh = onProject();
    const page = await show(pages.project);
    await page.press('Load sample data');
    expect(count(fresh.calls, 'loadSample')).toBe(SAMPLE_ITEMS.length);
    expect(page.text()).toContain('Sample data is loaded');
    expect(page.text()).toContain('4 work items have a done contract.');
    expect(page.text()).toContain('Sample: Lock an account after five failed logins');
    expect(page.all('DynamicTable')[0]!.props['rows']).toHaveLength(4);
    expect(page.labels('Lozenge')).toEqual(expect.arrayContaining(['Proven', 'Partly proven', 'Not proven', 'Done', 'In Progress']));

    expect(page.labels('Lozenge')).not.toContain('Busy, not climbing');
    expect(page.text()).toContain('prove them or reopen them');

    await page.press('Remove sample data');
    expect(page.text()).toContain('This deletes the 5 sample work items, their proof and any subtasks that someone added under them.');
    await page.press('Keep them');
    expect(fresh.jira.issues.size).toBe(SAMPLE_ITEMS.length);

    await page.press('Remove sample data');
    await page.press('Delete them');
    expect(fresh.jira.issues.size).toBe(0);
    expect(page.text()).toContain('No done contracts in this project yet');
    expect(page.all('DynamicTable')).toHaveLength(0);
  });

  it('says which sample work items Jira would not delete', async () => {
    const fresh = onProject();
    const page = await show(pages.project);
    await page.press('Load sample data');
    fresh.jira.failDelete = true;
    await page.press('Remove sample data');
    await page.press('Delete them');
    expect(page.text()).toContain('Jira would not delete MOBL-100, MOBL-101, MOBL-102, MOBL-103, MOBL-104. Delete them in Jira, then remove the sample data again.');
    expect(page.text()).toContain('Sample data is loaded');
  });

  it('stops loading the sample when Jira refuses a work item', async () => {
    const fresh = onProject();
    fresh.jira.failCreate = 'Jira returned 400 when creating a work item.';
    const page = await show(pages.project);
    await page.press('Load sample data');
    expect(page.text()).toContain('Jira would not create a sample work item in Mobile Dev. Jira returned 400 when creating a work item.');
    expect(count(fresh.calls, 'loadSample')).toBe(1);
    expect(page.buttons()).toContain('Load sample data');
  });

  it('lists the work under contract, the work that needs attention first', async () => {
    const fresh = onProject();
    fresh.jira.add(issueInfo({ description: DESCRIPTION }));
    fresh.jira.add(issueInfo({ id: '10002', key: 'MOBL-2', summary: 'Password reset', description: DESCRIPTION, statusName: 'Done', statusCategory: 'done' }));
    const first = await contract();
    await elsewhere().submitEvidence('MOBL-1', AGENT, { criterionId: first.criteria[0]!.id, ...TEST_RUN });
    await elsewhere().createContract('MOBL-2', ALICE, { withSuggestions: true });
    const page = await show(pages.project);
    expect(page.text()).toContain('2 work items have a done contract. Work that was closed without proof comes first, then evidence that waits for a check.');
    expect(page.all('Link').map((link) => link.props['href'])).toEqual([
      'https://example.atlassian.net/browse/MOBL-2',
      'https://example.atlassian.net/browse/MOBL-1',
    ]);
    expect(page.text()).toContain('Closed without proof. 3 of 3 not proven.');
    expect(page.text()).toContain('1 waiting for a check.');
    // With contracts in the project, the sample is a quiet offer.
    expect(page.text()).toContain('Want to see every state of the app at once?');
    expect(page.buttons()).toContain('Load sample data');
  });

  it('reads the meter over another window', async () => {
    const fresh = onProject();
    const page = await show(pages.project);
    await page.pick('meter-window', '30');
    expect(page.text()).toContain('Nothing was opened, closed or proven in the last 30 days.');
    expect(page.field('meter-window').props['value']).toMatchObject({ value: '30' });
    expect(fresh.calls).toEqual(['getProject', 'getGuide', 'getProject']);
  });

  it('saves the settings an admin changes', async () => {
    const fresh = onProject();
    const page = await show(pages.project);
    await expect(page.press('Save settings')).rejects.toThrow('disabled');

    expect(page.field('strict-gate').props['value']).toBe('refuse');
    expect(page.text()).toContain('If the app cannot read this setting either, it refuses.');
    await page.choose('gate-mode', 'bounce');
    await page.choose('strict-gate', 'allow');
    await page.tick('Treat a work item that has no contract as not proven', true);
    expect(page.text()).toContain('You have changes that are not saved.');
    await page.press('Save settings');
    expect(page.text()).toContain('Saved.');
    expect(page.text()).not.toContain('You have changes that are not saved.');
    expect(fresh.store.settings.get('10000')).toMatchObject({
      gateMode: 'bounce',
      enforceWithoutContract: true,
      requireIndependent: true,
      strictGate: false,
    });
  });

  it('adds a project rule and removes it again', async () => {
    const fresh = onProject();
    const page = await show(pages.project);
    await page.press('Add rule');
    expect(page.text()).toContain('Write the rule first (at least 3 characters).');

    await page.type('rule', 'All unit tests pass');
    await page.pick('rule-kind', 'test_run');
    await page.pick('rule-types', ['Story']);
    await page.press('Add rule');
    expect(page.text()).toContain('Needs a test run. Applies to Story.');
    await page.type('rule', 'all unit tests pass');
    await page.press('Add rule');
    expect(page.text()).toContain('This project already has that rule.');

    await page.press('Save settings');
    expect(page.text()).toContain('Saved.');
    const rules = fresh.store.settings.get('10000')!.rules;
    expect(rules).toMatchObject([{ text: 'All unit tests pass', requiredKind: 'test_run', issueTypes: ['Story'] }]);
    expect(rules[0]!.id).not.toBe('');

    await page.press('Remove');
    expect(page.text()).toContain('No rules yet.');
    await page.press('Save settings');
    expect(fresh.store.settings.get('10000')!.rules).toEqual([]);
  });

  it('adds a note for coding agents in settings and removes it again', async () => {
    const fresh = onProject();
    const page = await show(pages.project);
    await page.press('Add note');
    expect(page.text()).toContain('Write the note first (at least 3 characters).');

    await page.type('agent-note', 'Do not skip integration tests.');
    await page.press('Add note');
    expect(page.text()).toContain('Do not skip integration tests.');
    await page.type('agent-note', 'do not skip integration tests.');
    await page.press('Add note');
    expect(page.text()).toContain('This project already has that note.');

    await page.press('Save settings');
    expect(fresh.store.settings.get('10000')!.agentNotes).toEqual(['Do not skip integration tests.']);

    await page.press('Remove');
    expect(page.text()).toContain('No notes yet.');
    await page.press('Save settings');
    expect(fresh.store.settings.get('10000')!.agentNotes).toEqual([]);
  });

  it('shows the rules to someone who does not administer the project, with no way to change them', async () => {
    onProject().jira.admin = false;
    const page = await show(pages.project);
    expect(page.text()).toContain('A project admin can also load sample data here.');
    expect(page.text()).toContain('These are the rules of proof for Mobile Dev. Someone who administers the project can change them.');
    expect(page.field('gate-mode').props['isDisabled']).toBe(true);
    expect(page.buttons()).toEqual([]);
  });

  it('says why it could not load', async () => {
    resetWorld().extension = { project: { id: '999' } };
    const page = await show(pages.project);
    expect(page.text()).toContain('UntilProven could not load');
    expect(page.text()).toContain('This project does not exist, or you do not have access to it.');
  });
});

describe('the project settings page', () => {
  it('shows the rules of proof and saves a change', async () => {
    const fresh = onProject();
    const page = await show(pages.settings);
    expect(page.text()).toContain("The rules of proof for Mobile Dev. The meter and the work under contract are on the project's UntilProven page.");
    expect(page.field('gate-mode').props['value']).toBe('warn');

    await page.tick('Evidence has to be accepted by someone other than the person who entered it', false);
    await page.press('Save settings');
    expect(page.text()).toContain('Saved.');
    expect(fresh.store.settings.get('10000')).toMatchObject({ requireIndependent: false });
  });

  it("makes the pipeline's key, shows it once with the step to add, and removes it", async () => {
    const fresh = onProject();
    const page = await show(pages.settings);
    expect(fresh.calls).toEqual(['getProject']);
    await page.press('Set up the pipeline');
    expect(page.text()).toContain('This project has no pipeline key');

    await page.press('Create a key');
    const key = /pod_10000_[0-9a-f]{48}/.exec(JSON.stringify(page.all('CodeBlock').map((block) => block.props['text'])))?.[0];
    expect(key).toBeDefined();
    expect(page.text()).toContain('Copy the key now. It is not shown again.');
    expect(JSON.stringify(page.all('CodeBlock').map((block) => block.props['text']))).toContain('https://example.webtrigger.atlassian.app/public/abc');
    expect(fresh.store.pipelineKeys.get('10000')!.hash).not.toContain(key!.slice(-48));

    await page.press('Remove the key');
    expect(page.text()).toContain('This project has no pipeline key');
    expect(page.text()).not.toContain('Copy the key now');
    expect(fresh.store.pipelineKeys.size).toBe(0);
  });

  it('locks the rules for someone who does not administer the project', async () => {
    onProject().jira.admin = false;
    const page = await show(pages.settings);
    expect(page.text()).toContain('Someone who administers the project can change them.');
    expect(page.buttons()).toEqual([]);
  });

  it('says why it could not load', async () => {
    resetWorld();
    const page = await show(pages.settings);
    expect(page.text()).toContain('UntilProven could not load');
    expect(page.text()).toContain('This page only works inside a project.');
  });
});
