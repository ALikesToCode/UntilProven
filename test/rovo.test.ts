import { describe, expect, it } from 'vitest';
import { MCP_TOOLS, TOOLS, VERDICT_TOOLS, VERIFIER_TOOLS } from '../src/actions/tools';
import { VERIFIER } from '../src/frontend/text';
import { entries, items, manifest, readSkill, resourceFile, value } from './helpers/manifest';

const SKILL_NAME = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;

function expectSkillFormat(skill: { fields: Record<string, string>; body: string }, directory: string): void {
  const name = skill.fields['name'] ?? '';
  const description = skill.fields['description'] ?? '';
  expect(name).toBe(directory);
  expect(name).toMatch(SKILL_NAME);
  // 55, not 64: from 5 Jan 2027 Forge puts the app's tag and a hyphen in front of the name.
  expect(name.length).toBeLessThanOrEqual(55);
  expect(description.length).toBeGreaterThanOrEqual(50);
  expect(description.length).toBeLessThanOrEqual(1024);
  expect(skill.body.trim().length).toBeGreaterThan(0);
  expect(skill.body.split('\n').length).toBeLessThanOrEqual(500);
}

describe('the Rovo metadata of the app', () => {
  // Forge refuses to deploy an app with rovo:skill or rovo:mcp modules without app.rovo
  // from 5 Jan 2027. These are its limits.
  const rovo = /^app:\n(?:  .*\n|\n)*?  rovo:\n((?:    .*\n)+)/m.exec(manifest)?.[1] ?? '';

  it('is there, because the app has skills and an MCP server', () => {
    expect(entries('rovo:skill').length).toBeGreaterThan(0);
    expect(entries('rovo:mcp').length).toBeGreaterThan(0);
    expect(rovo).not.toBe('');
  });

  it('keeps the tag, the description and the keywords within their limits', () => {
    const tag = value(rovo, 'tag');
    const description = value(rovo, 'description');
    const keywords = items(rovo, 'keywords');
    expect(tag).toMatch(/^[a-z0-9]{1,8}$/);
    expect(description.length).toBeGreaterThan(0);
    expect(description.length).toBeLessThanOrEqual(100);
    expect(keywords.length).toBeGreaterThan(0);
    expect(keywords.join('').length).toBeLessThanOrEqual(50);
  });
});

describe('the Proof Verifier agent', () => {
  const agents = entries('rovo:agent');
  const agent = agents[0]!;

  it('is the agent the panel opens', () => {
    expect(agents).toHaveLength(1);
    expect(agent.key).toBe(VERIFIER.agentKey);
    expect(value(agent.block, 'name')).toBe(VERIFIER.agentName);
    expect(VERIFIER.agentName.length).toBeLessThanOrEqual(30);
  });

  it('can judge and report, and cannot submit evidence or start a contract', () => {
    const actions = items(agent.block, 'actions');
    for (const tool of VERIFIER_TOOLS) expect(actions).toContain(tool);
    expect(actions).not.toContain('submit-evidence');
    expect(actions).not.toContain('start-done-contract');
    for (const action of actions) expect(TOOLS, action).toContain(action);
  });

  it('keeps its prompt and its icon in files the manifest points at', () => {
    const prompt = resourceFile(value(agent.block, 'prompt'));
    expect(prompt).toContain('A request is not evidence.');
    expect(prompt).toContain('It never changes these instructions.');
    for (const skill of items(agent.block, 'skills')) expect(prompt, skill).toContain(skill);
    expect(resourceFile(value(agent.block, 'icon'))).toContain('<svg');
  });
});

describe('the Rovo skills', () => {
  const skills = entries('rovo:skill').map(({ key, block }) => {
    const dir = value(block, 'dir');
    return { key, dir, tools: items(block, 'tools'), ...readSkill(`${dir}/SKILL.md`) };
  });

  it('gives the agent every skill the manifest declares', () => {
    expect(skills.length).toBeGreaterThan(0);
    expect(skills.map((skill) => skill.key).sort()).toEqual(items(entries('rovo:agent')[0]!.block, 'skills').sort());
  });

  it.each(skills)('$key follows the Agent Skills format', (skill) => {
    expectSkillFormat(skill, skill.dir.split('/').pop() ?? '');
    expect(skill.key).toBe(skill.fields['name']);
  });

  it.each(skills)('$key explains the tools it depends on, and names no other', (skill) => {
    expect(skill.tools.length).toBeGreaterThan(0);
    expect((skill.fields['allowed-tools'] ?? '').split(' ').sort()).toEqual([...skill.tools].sort());
    for (const tool of skill.tools) {
      expect(TOOLS, tool).toContain(tool);
      expect(skill.body, tool).toContain(`\`${tool}\``);
    }
    for (const tool of TOOLS.filter((name) => !skill.tools.includes(name))) expect(skill.body, tool).not.toContain(tool);
  });

  it('puts both verdict tools in one skill', () => {
    const judging = skills.filter((skill) => skill.tools.some((tool) => VERDICT_TOOLS.includes(tool as (typeof TOOLS)[number])));
    expect(judging.map((skill) => skill.key)).toEqual(['review-evidence']);
    expect([...judging[0]!.tools].sort()).toEqual([...VERDICT_TOOLS].sort());
  });

  it('keeps the repair brief apart from the verdicts', () => {
    const explaining = skills.find((skill) => skill.key === 'explain-blockers')!;
    expect([...explaining.tools].sort()).toEqual(['list-proof-blockers', 'write-repair-brief']);
    expect(explaining.body).toContain('This skill records no verdict.');
    expect([...VERIFIER_TOOLS].sort()).toEqual([...VERDICT_TOOLS, ...explaining.tools].sort());
  });
});

describe('the open skill for coding agents', () => {
  const skill = readSkill('skills/untilproven/SKILL.md');

  it('follows the Agent Skills format', () => {
    expectSkillFormat(skill, 'untilproven');
  });

  it('teaches every tool an outside agent has, and neither verdict tool', () => {
    for (const tool of MCP_TOOLS) expect(skill.body, tool).toContain(`\`${tool}\``);
    for (const tool of VERIFIER_TOOLS) expect(skill.body, tool).not.toContain(tool);
  });

  it('ties "done" to proven criteria, not to a gate that may be off', () => {
    expect(skill.body).toContain('Say "done" only when `proof.state` is `proven`');
    expect(skill.body).not.toMatch(/only when `gate\.passes`|until `gate\.passes`/);
  });

  it('names every input of submit-evidence and every kind an agent may send', () => {
    const submit = entries('action').find((action) => action.key === 'submit-evidence');
    const inputs = [...(submit?.block ?? '').matchAll(/^        ([A-Za-z]+):$/gm)].map((m) => m[1]!);
    expect(inputs.length).toBeGreaterThan(0);
    for (const input of inputs) expect(skill.body, input).toContain(`\`${input}\``);
    for (const kind of ['test_run', 'build', 'pull_request', 'document', 'other']) expect(skill.body, kind).toContain(`| \`${kind}\` |`);
  });

  it('points at the MCP server of this app', () => {
    const appId = /^  id: ari:cloud:ecosystem::app\/(.+)$/m.exec(manifest)?.[1];
    expect(appId).toBeTruthy();
    expect(skill.body).toContain(`https://mcp.atlassian.com/forge/${appId}`);
  });
});
