import React, { useCallback, useEffect, useState } from 'react';
import ForgeReconciler, { Inline, SectionMessage, SectionMessageAction, Spinner, Stack, Text } from '@forge/react';
import { events, rovo } from '@forge/bridge';
import type { ContractView, CriterionView, EvidenceView } from '../services/view';
import { api, messageOf } from './api';
import { AddCriterion } from './components/AddCriterion';
import { AskVerifier } from './components/AskVerifier';
import { Criterion } from './components/Criterion';
import { CriterionModal } from './components/CriterionModal';
import { GateNotice } from './components/GateNotice';
import { EvidenceModal } from './components/EvidenceModal';
import { HistoryModal } from './components/HistoryModal';
import { NoContract } from './components/NoContract';
import { RepairBrief } from './components/RepairBrief';
import { ReviewModal } from './components/ReviewModal';
import { Summary } from './components/Summary';
import { VERIFIER, blockedPrompt, hasTrouble, verifierPrompt, waitingForReview } from './text';
import { forgetWatch, recallWatch, rememberWatch } from './watch';

type Dialog =
  | { type: 'evidence'; criterion: CriterionView }
  | { type: 'edit'; criterion: CriterionView }
  | { type: 'review'; criterion: CriterionView; evidence: EvidenceView }
  | { type: 'history' }
  | null;

/** How often, and for how long, the panel looks for the Proof Verifier's verdicts. */
const WATCH_EVERY_MS = 8_000;
const WATCH_FOR_MS = 5 * 60_000;

/** The name under which the panel remembers that it looks for a repair brief. */
const briefWatch = (issueKey: string): string => `${issueKey}.brief`;

const App = () => {
  const [view, setView] = useState<ContractView | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [addingSuggested, setAddingSuggested] = useState(false);
  const [rovoOn, setRovoOn] = useState(false);
  const [watchUntil, setWatchUntil] = useState(0);
  const [briefUntil, setBriefUntil] = useState(0);

  const load = useCallback(async () => {
    try {
      setView(await api.getContract());
      setProblem(null);
    } catch (error) {
      setProblem(messageOf(error));
    }
  }, []);

  useEffect(() => {
    void load();
    // Jira tells the panel when the work item changes, for example when someone edits
    // the description or moves it to another status.
    const subscription = events.on('JIRA_ISSUE_CHANGED', () => void load());
    return () => {
      void subscription.then((s) => s.unsubscribe()).catch(() => undefined);
    };
  }, [load]);

  useEffect(() => {
    rovo
      .isEnabled()
      .then(setRovoOn)
      .catch(() => setRovoOn(false));
  }, []);

  // Jira draws the panel again when Rovo chat opens beside the work item. The new panel
  // goes on looking where the one before it stopped.
  const issueKey = view?.issue.key ?? null;
  useEffect(() => {
    if (!issueKey) return;
    setWatchUntil((current) => current || recallWatch(issueKey, Date.now()));
    setBriefUntil((current) => current || recallWatch(briefWatch(issueKey), Date.now()));
  }, [issueKey]);

  // The Proof Verifier records its verdicts from Rovo chat, and Jira does not tell the
  // panel about them. So after the chat opens, look again every few seconds for a while.
  const waiting = view ? waitingForReview(view) : 0;
  useEffect(() => {
    if (!watchUntil || !issueKey) return undefined;
    const stop = () => {
      forgetWatch(issueKey);
      setWatchUntil(0);
    };
    if (waiting === 0) {
      stop();
      return undefined;
    }
    const timer = setInterval(() => {
      if (Date.now() > watchUntil) stop();
      else void load();
    }, WATCH_EVERY_MS);
    return () => clearInterval(timer);
  }, [watchUntil, waiting, issueKey, load]);

  // The same for a repair brief: look until one shows up that was written after the question.
  const briefAt = view?.brief?.at ?? 0;
  useEffect(() => {
    if (!briefUntil || !issueKey) return undefined;
    const stop = () => {
      forgetWatch(briefWatch(issueKey));
      setBriefUntil(0);
    };
    if (briefAt >= briefUntil - WATCH_FOR_MS) {
      stop();
      return undefined;
    }
    const timer = setInterval(() => {
      if (Date.now() > briefUntil) stop();
      else void load();
    }, WATCH_EVERY_MS);
    return () => clearInterval(timer);
  }, [briefUntil, briefAt, issueKey, load]);

  const askWhy = async () => {
    if (!view) return;
    const until = Date.now() + WATCH_FOR_MS;
    rememberWatch(briefWatch(view.issue.key), until);
    try {
      await rovo.open({ type: 'forge', ...VERIFIER, prompt: blockedPrompt(view.issue.key) });
      setBriefUntil(until);
    } catch {
      forgetWatch(briefWatch(view.issue.key));
      setProblem('Rovo chat did not open from here. Open Rovo chat yourself and choose the Proof Verifier agent.');
    }
  };

  const askVerifier = async () => {
    if (!view) return;
    const until = Date.now() + WATCH_FOR_MS;
    // Noted before the chat opens, because Jira may draw the panel again as soon as it does.
    rememberWatch(view.issue.key, until);
    try {
      await rovo.open({ type: 'forge', ...VERIFIER, prompt: verifierPrompt(view.issue.key) });
      setWatchUntil(until);
    } catch {
      forgetWatch(view.issue.key);
      setProblem('Rovo chat did not open from here. Open Rovo chat yourself and choose the Proof Verifier agent.');
    }
  };

  const saved = (next: ContractView) => {
    setView(next);
    setDialog(null);
    setProblem(null);
  };

  const addSuggested = async () => {
    setAddingSuggested(true);
    try {
      saved(await api.addSuggested());
    } catch (error) {
      setProblem(messageOf(error));
    } finally {
      setAddingSuggested(false);
    }
  };

  if (!view) {
    return problem ? (
      <SectionMessage appearance="error" title="UntilProven could not load">
        <Text>{problem}</Text>
      </SectionMessage>
    ) : (
      <Spinner label="Loading the done contract" />
    );
  }

  if (!view.exists) return <NoContract view={view} onChanged={saved} />;

  const now = Date.now();
  const missing = view.suggestions.length;
  return (
    <Stack space="space.150">
      <Summary view={view} onHistory={() => setDialog({ type: 'history' })} onRefresh={() => void load()} />
      <GateNotice view={view} onChanged={saved} />
      {problem && (
        <SectionMessage appearance="error">
          <Text>{problem}</Text>
        </SectionMessage>
      )}
      {rovoOn && view.canEdit && waiting > 0 && <AskVerifier waiting={waiting} asked={watchUntil > 0} onAsk={() => void askVerifier()} />}
      <RepairBrief
        view={view}
        now={now}
        canAsk={rovoOn && view.canEdit && view.summary.state !== 'proven' && hasTrouble(view)}
        asked={briefUntil > 0}
        onAsk={() => void askWhy()}
        onChanged={saved}
        onProblem={setProblem}
      />
      {view.criteria.length === 0 && (
        <Text color="color.text.subtle">This contract has no criteria yet. Add the first one below.</Text>
      )}
      {view.criteria.map((criterion) => (
        <Criterion
          key={criterion.id}
          criterion={criterion}
          canEdit={view.canEdit}
          now={now}
          onAddEvidence={() => setDialog({ type: 'evidence', criterion })}
          onEdit={() => setDialog({ type: 'edit', criterion })}
          onReview={(evidence) => setDialog({ type: 'review', criterion, evidence })}
        />
      ))}
      {missing > 0 && view.canEdit && (
        <SectionMessage
          appearance="information"
          actions={[
            <SectionMessageAction key="add" onClick={addSuggested}>
              {addingSuggested ? 'Adding' : missing === 1 ? 'Add it' : 'Add them'}
            </SectionMessageAction>,
          ]}
        >
          <Text>
            {missing === 1
              ? `One criterion for this work item is not in the contract: "${view.suggestions[0]?.text}"`
              : `${missing} criteria for this work item are not in the contract, for example "${view.suggestions[0]?.text}"`}
          </Text>
        </SectionMessage>
      )}
      {view.canEdit && <AddCriterion onChanged={saved} />}
      {!view.canEdit && (
        <Inline>
          <Text size="small" color="color.text.subtle">
            You can read this contract. Changing it or adding evidence needs permission to edit the work item.
          </Text>
        </Inline>
      )}
      {dialog?.type === 'evidence' && <EvidenceModal criterion={dialog.criterion} onClose={() => setDialog(null)} onSaved={saved} />}
      {dialog?.type === 'edit' && <CriterionModal criterion={dialog.criterion} onClose={() => setDialog(null)} onSaved={saved} />}
      {dialog?.type === 'review' && (
        <ReviewModal
          criterion={dialog.criterion}
          evidence={dialog.evidence}
          canAdmin={view.canAdmin}
          onClose={() => setDialog(null)}
          onSaved={saved}
        />
      )}
      {dialog?.type === 'history' && <HistoryModal issueKey={view.issue.key} onClose={() => setDialog(null)} />}
    </Stack>
  );
};

ForgeReconciler.render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
