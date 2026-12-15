import React, { useState } from 'react';
import {
  Box,
  Button,
  Checkbox,
  ErrorMessage,
  Heading,
  HelperMessage,
  Inline,
  LoadingButton,
  RadioGroup,
  SectionMessage,
  Select,
  Stack,
  Text,
  Textfield,
} from '@forge/react';
import { PASS_MINUTES } from '../../../core/proof';
import type { GateMode, ProjectRule, ProjectSettings, RequiredKind } from '../../../core/types';
import type { ProjectView } from '../../../services/project-view';
import { messageOf, projectApi } from '../../api';
import { GATE_MODES, UNCHECKED_MODES } from '../../project-text';
import { REQUIRED } from '../../text';
import { KIND_OPTIONS } from '../AddCriterion';
import { Line } from '../Line';
import { PipelineCard } from './PipelineCard';
import { card, kindSelect, typeSelect } from '../styles';

interface Props {
  view: ProjectView;
  onSaved: (settings: ProjectSettings) => void;
}

const same = (a: ProjectSettings, b: ProjectSettings): boolean => JSON.stringify(a) === JSON.stringify(b);

const ruleLine = (rule: ProjectRule): string => {
  const needs = rule.requiredKind === 'any' ? 'any evidence' : REQUIRED[rule.requiredKind].toLowerCase();
  const scope = rule.issueTypes.length === 0 ? 'every work item type' : rule.issueTypes.join(', ');
  return `Needs ${needs}. Applies to ${scope}.`;
};

/** The project's rules of proof. Project admins change them. Everyone else can read them. */
export const SettingsForm = ({ view, onSaved }: Props) => {
  const [draft, setDraft] = useState<ProjectSettings>(view.settings);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [ruleText, setRuleText] = useState('');
  const [ruleKind, setRuleKind] = useState<RequiredKind>('any');
  const [ruleTypes, setRuleTypes] = useState<string[]>([]);
  const [ruleProblem, setRuleProblem] = useState<string | null>(null);
  const [noteText, setNoteText] = useState('');
  const [noteProblem, setNoteProblem] = useState<string | null>(null);
  // The rule field is uncontrolled so typing never waits. Changing the key clears it.
  const [round, setRound] = useState(0);
  const [noteRound, setNoteRound] = useState(0);
  const locked = !view.canAdmin;
  const typeOptions = view.issueTypes.map((name) => ({ label: name, value: name }));

  const change = (patch: Partial<ProjectSettings>) => {
    setDraft((current) => ({ ...current, ...patch }));
    setSaved(false);
  };

  const addRule = () => {
    const text = ruleText.replace(/\s+/g, ' ').trim();
    if (text.length < 3) {
      setRuleProblem('Write the rule first (at least 3 characters).');
      return;
    }
    if (draft.rules.some((rule) => rule.text.toLowerCase() === text.toLowerCase())) {
      setRuleProblem('This project already has that rule.');
      return;
    }
    if (draft.rules.length >= 20) {
      setRuleProblem('A project can have 20 rules.');
      return;
    }
    // The app gives a new rule its id when it saves.
    change({ rules: [...draft.rules, { id: '', text, requiredKind: ruleKind, issueTypes: ruleTypes }] });
    setRuleText('');
    setRuleKind('any');
    setRuleTypes([]);
    setRuleProblem(null);
    setRound((n) => n + 1);
  };

  const addNote = () => {
    const text = noteText.replace(/\s+/g, ' ').trim();
    if (text.length < 3) {
      setNoteProblem('Write the note first (at least 3 characters).');
      return;
    }
    if (draft.agentNotes.some((note) => note.toLowerCase() === text.toLowerCase())) {
      setNoteProblem('This project already has that note.');
      return;
    }
    if (draft.agentNotes.length >= 20) {
      setNoteProblem('A project can have 20 notes.');
      return;
    }
    change({ agentNotes: [...draft.agentNotes, text] });
    setNoteText('');
    setNoteProblem(null);
    setNoteRound((n) => n + 1);
  };

  const save = async () => {
    setSaving(true);
    setProblem(null);
    try {
      const settings = await projectApi.saveSettings(draft);
      setDraft(settings);
      setSaved(true);
      onSaved(settings);
    } catch (error) {
      setProblem(messageOf(error));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Stack space="space.300">
      {locked && (
        <SectionMessage appearance="information">
          <Text>These are the rules of proof for {view.project.name}. Someone who administers the project can change them.</Text>
        </SectionMessage>
      )}

      <Stack space="space.100">
        <Heading size="xsmall" as="h3">
          When a work item is closed without proof
        </Heading>
        <RadioGroup
          name="gate-mode"
          isDisabled={locked}
          options={GATE_MODES.map((mode) => ({ name: 'gate-mode', value: mode.value, label: mode.label }))}
          value={draft.gateMode}
          onChange={(event) => change({ gateMode: String(event.target.value) as GateMode })}
        />
        <HelperMessage>
          This reacts a moment after the work item is closed. To stop the close itself, add the "UntilProven is complete" validator
          to the transition in the workflow editor. The validator works unless this is set to do nothing.
        </HelperMessage>
      </Stack>

      <Stack space="space.100">
        <Heading size="xsmall" as="h3">
          When the validator cannot check a work item
        </Heading>
        <RadioGroup
          name="strict-gate"
          isDisabled={locked}
          options={UNCHECKED_MODES.map((mode) => ({ name: 'strict-gate', value: mode.value, label: mode.label }))}
          value={draft.strictGate ? 'refuse' : 'allow'}
          onChange={(event) => change({ strictGate: String(event.target.value) !== 'allow' })}
        />
        <HelperMessage>
          This is for a transition that carries the validator, at a moment when Jira or the app's storage does not answer, or when the
          app may not read the work item. If the app cannot read this setting either, it refuses. Someone who administers the project
          can let one work item through from its UntilProven panel for {PASS_MINUTES} minutes, with a reason that is kept. If the
          panel does not load either, a Jira admin can take the validator off the transition.
        </HelperMessage>
      </Stack>

      <Stack space="space.100">
        <Heading size="xsmall" as="h3">
          Who can prove a criterion
        </Heading>
        <Checkbox
          isDisabled={locked}
          isChecked={draft.requireIndependent}
          onChange={(event) => change({ requireIndependent: Boolean(event.target.checked) })}
          label="Evidence has to be accepted by someone other than the person who entered it"
        />
        <HelperMessage>
          A person reviewing what their own coding agent submitted counts as someone else. Turn this off for a team of one. Proof that
          was self-reviewed stays labelled as such.
        </HelperMessage>
      </Stack>

      <Stack space="space.100">
        <Heading size="xsmall" as="h3">
          Results from the pipeline
        </Heading>
        <Checkbox
          isDisabled={locked}
          isChecked={draft.pipelineProves}
          onChange={(event) => change({ pipelineProves: Boolean(event.target.checked) })}
          label="A passing result that the pipeline reports proves its criterion without a person"
        />
        <Checkbox
          isDisabled={locked}
          isChecked={draft.pipelineOnly}
          onChange={(event) => change({ pipelineOnly: Boolean(event.target.checked) })}
          label="A test run or a build counts only when the pipeline reports it"
        />
        <HelperMessage>
          The pipeline reports with the project's key, below. An agent and a person do not hold it, so they cannot write its results.
          When the pipeline reports a newer commit, proof of an earlier commit stops counting.
        </HelperMessage>
        {!locked && <PipelineCard />}
      </Stack>

      <Stack space="space.100">
        <Heading size="xsmall" as="h3">
          Work items without a contract
        </Heading>
        <Checkbox
          isDisabled={locked}
          isChecked={draft.enforceWithoutContract}
          onChange={(event) => change({ enforceWithoutContract: Boolean(event.target.checked) })}
          label="Treat a work item that has no contract as not proven"
        />
        <HelperMessage>Leave this off while only part of the project uses contracts.</HelperMessage>
      </Stack>

      <Stack space="space.100">
        <Heading size="xsmall" as="h3">
          Project rules
        </Heading>
        <Text size="small" color="color.text.subtle">
          A rule is a criterion that every new contract in this project starts with, next to the ones from the work item's description.
        </Text>
        {draft.rules.length === 0 && <Text color="color.text.subtle">No rules yet.</Text>}
        {draft.rules.map((rule) => (
          <Box key={rule.id || rule.text} xcss={card}>
            <Inline spread="space-between" alignBlock="center">
              <Stack space="space.025">
                <Line weight="medium">{rule.text}</Line>
                <Line size="small" color="color.text.subtle">
                  {ruleLine(rule)}
                </Line>
              </Stack>
              {!locked && (
                <Button appearance="subtle" spacing="compact" onClick={() => change({ rules: draft.rules.filter((r) => r !== rule) })}>
                  Remove
                </Button>
              )}
            </Inline>
          </Box>
        ))}
        {!locked && (
          <Stack space="space.100">
            <Textfield
              key={`rule-${round}`}
              name="rule"
              placeholder="Add a rule, for example: All unit tests pass"
              maxLength={500}
              onChange={(event) => setRuleText(String(event.target.value ?? ''))}
            />
            <Inline space="space.100" alignBlock="center" shouldWrap>
              <Box xcss={kindSelect}>
                <Select
                  inputId="rule-kind"
                  options={KIND_OPTIONS}
                  value={KIND_OPTIONS.find((option) => option.value === ruleKind)}
                  onChange={(option: { value: RequiredKind } | null) => setRuleKind(option?.value ?? 'any')}
                />
              </Box>
              <Box xcss={typeSelect}>
                <Select
                  key={`rule-types-${round}`}
                  inputId="rule-types"
                  isMulti
                  placeholder="Every work item type"
                  options={typeOptions}
                  onChange={(options: Array<{ value: string }> | null) => setRuleTypes((options ?? []).map((option) => option.value))}
                />
              </Box>
              <Button onClick={addRule}>Add rule</Button>
            </Inline>
            {ruleProblem && <ErrorMessage>{ruleProblem}</ErrorMessage>}
          </Stack>
        )}
      </Stack>

      <Stack space="space.100">
        <Heading size="xsmall" as="h3">
          Notes for coding agents
        </Heading>
        <Text size="small" color="color.text.subtle">
          Short lessons saved from past reviews. Coding agents receive these in get-context-pack before they change code in this project.
        </Text>
        {draft.agentNotes.length === 0 && <Text color="color.text.subtle">No notes yet.</Text>}
        {draft.agentNotes.map((note) => (
          <Box key={note} xcss={card}>
            <Inline spread="space-between" alignBlock="center">
              <Line>{note}</Line>
              {!locked && (
                <Button appearance="subtle" spacing="compact" onClick={() => change({ agentNotes: draft.agentNotes.filter((n) => n !== note) })}>
                  Remove
                </Button>
              )}
            </Inline>
          </Box>
        ))}
        {!locked && (
          <Stack space="space.100">
            <Inline space="space.100" alignBlock="center">
              <Textfield
                key={`note-${noteRound}`}
                name="agent-note"
                placeholder="Add a note, for example: Call the description service instead of hardcoding tool text"
                maxLength={500}
                onChange={(event) => setNoteText(String(event.target.value ?? ''))}
              />
              <Button onClick={addNote}>Add note</Button>
            </Inline>
            {noteProblem && <ErrorMessage>{noteProblem}</ErrorMessage>}
          </Stack>
        )}
      </Stack>

      {!locked && (
        <Stack space="space.100">
          <Inline space="space.150" alignBlock="center">
            <LoadingButton appearance="primary" isLoading={saving} isDisabled={same(draft, view.settings)} onClick={save}>
              Save settings
            </LoadingButton>
            {saved && same(draft, view.settings) && (
              <Text size="small" color="color.text.success">
                Saved.
              </Text>
            )}
            {!same(draft, view.settings) && (
              <Text size="small" color="color.text.subtle">
                You have changes that are not saved.
              </Text>
            )}
          </Inline>
          {problem && (
            <SectionMessage appearance="error">
              <Text>{problem}</Text>
            </SectionMessage>
          )}
        </Stack>
      )}
    </Stack>
  );
};
