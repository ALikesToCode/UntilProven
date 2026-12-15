import { describe, expect, it } from 'vitest';
import { keyFromHeaders } from '../src/core/receipt';
import { GUIDE_WORKFLOW, SAMPLE_LABEL } from '../src/core/sample';
import { PROOF_PROPERTY_KEY } from '../src/jira/gateway';
import { entries, manifest, repoFile, resourceFile, value } from './helpers/manifest';

/**
 * Identifiers that installed Jira copies, stored data, existing pipelines or external
 * registries depend on. Changing any of these breaks existing installations without a
 * migration, so this test pins them across future renames.
 */
describe('immutable Forge, Jira and compatibility identifiers', () => {
  it('keeps the Forge app ids unchanged', () => {
    expect(manifest).toContain('  id: ari:cloud:ecosystem::app/8c9b1b0d-9480-40dc-b852-5f17375dd7fd');
    expect(repoFile('scripts/deploy-marketplace.sh')).toContain('8e9618ee-0af4-4f2a-95af-436f5d28f0b9');
  });

  it('keeps every Forge module key unchanged', () => {
    expect(entries('jira:issuePanel').map((e) => e.key)).toEqual(['proof-of-done-panel']);
    expect(entries('jira:projectPage').map((e) => e.key)).toEqual(['proof-of-done-project']);
    expect(entries('jira:projectSettingsPage').map((e) => e.key)).toEqual(['proof-of-done-project-settings']);
    expect(entries('jira:workflowValidator').map((e) => e.key)).toEqual(['proof-is-complete']);
    expect(entries('jira:entityProperty').map((e) => e.key)).toEqual(['proof-state']);
    expect(entries('rovo:mcp').map((e) => e.key)).toEqual(['proof-of-done-mcp']);
    expect(entries('rovo:agent').map((e) => e.key)).toEqual(['proof-verifier']);
    expect(entries('webtrigger').map((e) => e.key)).toEqual(['pipeline-receipt']);
    expect(entries('sql').map((e) => e.key)).toEqual(['proof-store']);
  });

  it('keeps the Jira entity property key matching in the manifest and gateway', () => {
    const entity = entries('jira:entityProperty')[0]!;
    expect(value(entity.block, 'propertyKey')).toBe('proof-of-done');
    expect(PROOF_PROPERTY_KEY).toBe('proof-of-done');
  });

  it('resolves every icon referenced by the manifest', () => {
    for (const module of ['jira:issuePanel', 'jira:projectPage', 'jira:projectSettingsPage', 'rovo:agent']) {
      for (const entry of entries(module)) {
        const icon = value(entry.block, 'icon');
        expect(icon, `${module}:${entry.key}`).toMatch(/^resource:icons;[\w-]+\.svg$/);
        expect(resourceFile(icon), icon).toContain('<svg');
      }
    }
  });

  it('keeps stored Jira sample markers and the legacy pipeline header working', () => {
    expect(SAMPLE_LABEL).toBe('proof-of-done-sample');
    expect(GUIDE_WORKFLOW).toBe('proof-of-done-guided-run');
    expect(keyFromHeaders({ 'x-proof-of-done-key': ['legacy-token'] })).toBe('legacy-token');
  });

  it('keeps the Forge SQL table names unchanged', () => {
    const schema = repoFile('src/store/schema.ts');
    for (const table of [
      'pod_contracts',
      'pod_criteria',
      'pod_evidence',
      'pod_verdicts',
      'pod_events',
      'pod_project_settings',
      'pod_samples',
      'pod_pipeline_keys',
    ]) {
      expect(schema, table).toContain(`CREATE TABLE IF NOT EXISTS ${table}`);
    }
  });

  it('keeps the funding.json project guid unchanged', () => {
    const funding = JSON.parse(repoFile('funding.json')) as { projects: Array<{ guid: string }> };
    expect(funding.projects[0]?.guid).toBe('proof-of-done');
  });
});
