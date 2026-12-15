import api, { __getRuntime, getAppContext } from '@forge/api';
import { LinkedItem, LinkedKind, LinkedWork, toLinkedState } from '../core/graph';
import { GraphGateway } from './gateway';

/**
 * Reads the Teamwork Graph API (Preview) through its curated queries. The call runs
 * as the person using the app, so the graph returns only what they may see.
 *
 * The graph wants every operation named in the shape company_operation, and gives at
 * most 25 rows per field and page. A scope the admin withheld empties a list without an error.
 * It can also refuse one list and answer for another in the same call, so the app asks
 * again for what it left out.
 */

export const LINKED_OPERATION = 'proofofdone_linkedDevelopment';
export const AGAIN_OPERATION = 'proofofdone_linkedDevelopmentAgain';
export const MORE_OPERATION = 'proofofdone_moreDevelopment';

const BUILDS = `edges { node { __typename ... on ExternalBuild { displayName buildNumber url state lastUpdatedAt provider { name } } } }
    pageInfo { hasNextPage endCursor }`;

/** How often the app asks again for a list or a page the graph refused. */
const RETRIES = 2;
/** How many further pages of artifacts the app reads. */
const MORE_PAGES = 3;
/** How long everything after the first question gets, counted from that question. */
const EXTRA_MS = 3_000;

type Json = Record<string, unknown>;

const NAME_LIMIT = 160;
const object = (value: unknown): Json => (value && typeof value === 'object' && !Array.isArray(value) ? (value as Json) : {});

/** One line of text from a tool outside Jira: no line breaks, and not long. */
function line(value: unknown): string {
  if (typeof value !== 'string' && typeof value !== 'number') return '';
  return String(value).replace(/\s+/g, ' ').trim().slice(0, NAME_LIMIT);
}

function link(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  try {
    const parsed = new URL(value.trim());
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.toString() : null;
  } catch {
    return null;
  }
}

function time(value: unknown): string | null {
  const at = typeof value === 'string' || typeof value === 'number' ? new Date(value).getTime() : NaN;
  return Number.isFinite(at) ? new Date(at).toISOString() : null;
}

const common = (node: Json) => ({
  url: link(node['url']),
  provider: line(object(node['provider'])['name']) || null,
  updatedAt: time(node['lastUpdatedAt']),
});

function pullRequest(node: Json): LinkedItem {
  const name = [line(node['displayId']), line(node['title'])].filter(Boolean).join(' ');
  return { kind: 'pull_request', name: name || 'Pull request', state: toLinkedState(node['status']), environment: null, ...common(node) };
}

function deployment(node: Json): LinkedItem {
  const environment = object(node['environment']);
  const type = line(environment['type']).toLowerCase();
  return {
    kind: 'deployment',
    name: line(node['displayName']) || 'Deployment',
    state: toLinkedState(node['state']),
    environment: line(environment['displayName']) || (type && type !== 'unmapped' ? type : null),
    ...common(node),
  };
}

function build(node: Json): LinkedItem {
  const number = line(node['buildNumber']);
  return {
    kind: 'build',
    name: line(node['displayName']) || (number ? `Build ${number}` : 'Build'),
    state: toLinkedState(node['state']),
    environment: null,
    ...common(node),
  };
}

/** One of the three lists the app reads: its name in the answer, the query for it, and how its rows are read. */
interface Part {
  field: string;
  query: string;
  type: string;
  kind: LinkedKind;
  read: (node: Json) => LinkedItem;
}

/** Builds have no query of their own, so they come out of the list of all development artifacts. */
const ARTIFACTS: Part = {
  field: 'artifacts',
  query: `artifacts: jiraWorkItemDevelopmentArtifacts(id: $id, first: 25) {
    ${BUILDS}
  }`,
  type: 'ExternalBuild',
  kind: 'build',
  read: build,
};
const PARTS: Part[] = [
  {
    field: 'pullRequests',
    query: `pullRequests: jiraWorkItemLinkedExternalPullRequests(id: $id, first: 25) {
    edges { node { __typename ... on ExternalPullRequest { title displayId url status lastUpdatedAt provider { name } } } }
    pageInfo { hasNextPage }
  }`,
    type: 'ExternalPullRequest',
    kind: 'pull_request',
    read: pullRequest,
  },
  {
    field: 'deployments',
    query: `deployments: jiraWorkItemLinkedExternalDeployments(id: $id, first: 25) {
    edges { node { __typename ... on ExternalDeployment { displayName url state environment { displayName type } lastUpdatedAt provider { name } } } }
    pageInfo { hasNextPage }
  }`,
    type: 'ExternalDeployment',
    kind: 'deployment',
    read: deployment,
  },
  ARTIFACTS,
];

const queryFor = (operation: string, parts: Part[]) => `query ${operation}($id: ID!) {\n${parts.map((part) => `  ${part.query}`).join('\n')}\n}`;

/** The first question: all three lists of a work item. */
export const LINKED_QUERY = queryFor(LINKED_OPERATION, PARTS);

/** One more page of artifacts. That list also holds every commit and branch, so builds can sit pages in. */
export const MORE_QUERY = `query ${MORE_OPERATION}($id: ID!, $after: String!) {
  artifacts: jiraWorkItemDevelopmentArtifacts(id: $id, first: 25, after: $after) {
    ${BUILDS}
  }
}`;

/** The rows of one page that are of the part's type, and whether the graph has more pages. */
function readPage(connection: unknown, part: Part): { items: LinkedItem[]; more: boolean } {
  const items: LinkedItem[] = [];
  const edges = object(connection)['edges'];
  for (const edge of Array.isArray(edges) ? edges : []) {
    const node = object(object(edge)['node']);
    if (node['__typename'] === part.type) items.push(part.read(node));
  }
  return { items, more: object(object(connection)['pageInfo'])['hasNextPage'] === true };
}

/**
 * Turns the answer to LINKED_QUERY into the app's own shape. The graph can answer for
 * one list and refuse another in the same call. A list it left out is marked as not
 * read in full, and the rest still counts. Null when it gave none of the lists.
 */
export function toLinkedWork(body: unknown): LinkedWork | null {
  const data = object(body)['data'];
  if (!data || typeof data !== 'object') return null;
  const items: LinkedItem[] = [];
  const partial: LinkedKind[] = [];
  let answered = 0;
  for (const part of PARTS) {
    const connection = object(data)[part.field];
    if (!connection || typeof connection !== 'object') {
      partial.push(part.kind);
      continue;
    }
    answered++;
    const page = readPage(connection, part);
    items.push(...page.items);
    if (page.more) partial.push(part.kind);
  }
  return answered > 0 ? { items, partial } : null;
}

/** Where the next page of artifacts starts, when the graph says there is one. */
export function artifactsCursor(body: unknown): string | null {
  const info = object(object(object(object(body)['data'])[ARTIFACTS.field])['pageInfo']);
  const cursor = info['endCursor'];
  return info['hasNextPage'] === true && typeof cursor === 'string' && cursor ? cursor : null;
}

/** Adds the builds of a further page of artifacts. Builds count as read in full once a page says it is the last. */
export function withMoreArtifacts(work: LinkedWork, body: unknown): LinkedWork {
  const connection = object(object(body)['data'])[ARTIFACTS.field];
  if (!connection || typeof connection !== 'object') return work;
  const page = readPage(connection, ARTIFACTS);
  return {
    items: [...work.items, ...page.items],
    partial: page.more ? work.partial : work.partial.filter((kind) => kind !== ARTIFACTS.kind),
  };
}

/** The Atlassian resource identifier of a Jira work item, which is how the graph names it. */
export function workItemAri(cloudId: string, issueId: string): string {
  return `ari:cloud:jira:${cloudId}:issue/${issueId}`;
}

/** What the work gave, or null when it failed or took longer than the time allowed. */
function within<T>(ms: number, work: Promise<T>): Promise<T | null> {
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(null), ms);
    work.then(
      (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      () => {
        clearTimeout(timer);
        resolve(null);
      },
    );
  });
}

const SITE_IN_ARI = /site\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/i;

/** The id of the site this call runs on. Forge keeps it in the installation's context. */
function siteId(): string | null {
  try {
    const fromInstallation = (getAppContext().installation?.contexts ?? []).map((context) => context.cloudId).find(Boolean);
    if (fromInstallation) return fromInstallation;
  } catch {
    // Fall through to the runtime's own context.
  }
  try {
    return SITE_IN_ARI.exec(__getRuntime().contextAri ?? '')?.[1] ?? null;
  } catch {
    return null;
  }
}

export class ForgeGraphGateway implements GraphGateway {
  constructor(private readonly extraMs: number = EXTRA_MS) {}

  async linkedWork(issueId: string): Promise<LinkedWork | null> {
    const cloudId = siteId();
    if (!cloudId || !/^\d{1,18}$/.test(issueId)) return null;
    const id = workItemAri(cloudId, issueId);
    const started = Date.now();
    const left = () => this.extraMs - (Date.now() - started);
    // A further question that fails or comes late leaves what the app has. What it could not read stays marked.
    const further = (query: string, variables: Record<string, string>, operation: string) =>
      left() > 0 ? within(left(), this.ask(query, variables, operation)) : Promise.resolve(null);

    // The three lists. The app asks again for the ones the graph refused.
    const lists: Json = {};
    let missing = PARTS;
    for (let attempt = 0; missing.length > 0 && attempt <= RETRIES; attempt++) {
      const answer =
        attempt === 0
          ? await this.ask(LINKED_QUERY, { id }, LINKED_OPERATION)
          : await further(queryFor(AGAIN_OPERATION, missing), { id }, AGAIN_OPERATION);
      if (!answer) break;
      const data = object(object(answer.body)['data']);
      for (const part of missing) if (data[part.field] && typeof data[part.field] === 'object') lists[part.field] = data[part.field];
      missing = missing.filter((part) => !(part.field in lists));
    }
    let work = toLinkedWork({ data: lists });
    if (!work) return null;

    // Builds share their list with every commit and branch of the work item, so the app reads on for them.
    let cursor = artifactsCursor({ data: lists });
    for (let pages = 0, refused = 0; cursor && pages < MORE_PAGES && refused <= RETRIES; ) {
      const more = await further(MORE_QUERY, { id, after: cursor }, MORE_OPERATION);
      if (!more) break;
      const page = object(object(more.body)['data'])[ARTIFACTS.field];
      if (!page || typeof page !== 'object') {
        refused++;
        continue;
      }
      work = withMoreArtifacts(work, more.body);
      cursor = artifactsCursor(more.body);
      pages++;
    }
    return work;
  }

  /** One question to the graph. Null when it answered with an HTTP error. */
  private async ask(query: string, variables: Record<string, string>, operation: string): Promise<{ body: unknown } | null> {
    const response = await api.asUser().requestTeamworkGraph(query, variables, operation);
    if (!response.ok) {
      console.warn(`UntilProven: the Teamwork Graph answered ${response.status}.`);
      return null;
    }
    const body: unknown = await response.json();
    const errors = object(body)['errors'];
    if (Array.isArray(errors) && errors.length > 0) {
      // One line, and never the answer itself: it can name a team's pull requests.
      console.warn(`UntilProven: the Teamwork Graph reported ${errors.length} problem(s). ${line(object(errors[0])['message'])}`);
    }
    return { body };
  }
}
