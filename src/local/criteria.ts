import { PodError } from '../core/errors';
import { inspectCriteria } from '../core/extract';
import { Caller } from '../services/contracts';
import { ContractView, CriterionInput } from '../services/view';
import { LocalApp } from './app';

/** Check the file before retiring the old id. A null replacement retires it without a successor. */
export async function reviseCriterion(
  app: LocalApp,
  person: Caller,
  key: string,
  id: string,
  replacement: CriterionInput | null,
): Promise<ContractView> {
  const view = await app.contracts.view(key, person);
  const current = view.criteria.find(c => c.id === id);
  if (!current) throw new PodError('not_found', `No active criterion has that id. Run "untilproven show ${key}" to list the current ids.`);
  const issue = await app.work.getIssue(key);
  if (!issue) throw new PodError('not_found', `There is no task ${key}.`);
  const { criteria, problems } = inspectCriteria(issue.description);
  if (problems.length) throw new PodError('invalid', `Check tasks/${issue.key}.md first. ${problems.join(' ')}`);
  const listed = new Set(criteria.map(c => c.text));
  const text = replacement?.text.replace(/\s+/g, ' ').trim() ?? '';
  if (text !== current.text && listed.has(current.text)) {
    throw new PodError('conflict', `tasks/${issue.key}.md still lists "${current.text}". Edit the file first.`);
  }
  if (!replacement) return app.contracts.removeCriterion(key, person, id);
  if (current.source === 'description' && !listed.has(text)) {
    throw new PodError('conflict', `Use the new wording from tasks/${issue.key}.md or correct the task file first.`);
  }
  return app.contracts.replaceCriterion(key, person, id, {
    text: replacement.text, requiredKind: replacement.requiredKind ?? current.requiredKind,
  });
}
