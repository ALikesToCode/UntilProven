/**
 * Budget guard, offline/live separation, and uncertain-billing quarantine for UntilProven v2.
 *
 * Guarantees:
 * - Offline dry-run and replay modes emit `billing_status: "offline_mock"` and refuse live dispatch.
 * - Live mode refuses to run whenever total or per-job cap is 0.
 * - In-flight pending reservations count toward BOTH the hard cap and the 80% pause threshold.
 * - Requests with uncertain billing (timeout after dispatch, ambiguous retries, missing cost,
 *   malformed usage, mid-flight drop) are quarantined (`uncertain_quarantined`) and never blindly retried.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { BillingStatus, UsageObject, zeroUsage } from './schema';

export type RunMode = 'offline-dry-run' | 'replay' | 'live';

export type BudgetGuardErrorCode =
  | 'LIVE_CAP_ZERO'
  | 'LIVE_BLOCKED_IN_OFFLINE_MODE'
  | 'PER_JOB_CAP_EXCEEDED'
  | 'TOTAL_CAP_EXCEEDED'
  | 'PAUSE_THRESHOLD_REACHED'
  | 'PAUSED_THRESHOLD'
  | 'QUARANTINED_NO_RETRY';

export class BudgetGuardError extends Error {
  constructor(
    readonly code: BudgetGuardErrorCode,
    message: string,
  ) {
    super(message);
    this.name = 'BudgetGuardError';
  }
}

export interface BillingGuardConfig {
  mode: RunMode;
  totalBudgetCapUsd: number;
  perJobBudgetCapUsd: number;
  /** Ratio in (0, 1] at which further dispatches pause. Defaults to 0.80 (80%). */
  pauseThresholdRatio?: number;
  /** Maximum quarantined calls before pausing further paid dispatch. Defaults to 3. */
  maxQuarantinedCalls?: number;
  /** Optional directory where forensic quarantine JSON records are written. */
  quarantineDir?: string;
}

export interface CallReservation {
  callKey: string;
  reservedUsd: number;
  mode: RunMode;
}

export interface CallSettlementInput {
  inputTokens?: number | null;
  outputTokens?: number | null;
  cachedInputTokens?: number | null;
  reportedCostUsd?: number | null;
  billedCostUsd?: number | null;
  timedOutAfterDispatch?: boolean;
  ambiguousRetries?: number;
  usageMalformed?: boolean;
  connectionDroppedMidFlight?: boolean;
  detail?: string;
}

export interface SettlementResult {
  billingStatus: BillingStatus;
  usage: UsageObject;
  quarantined: boolean;
  quarantineReason: string | null;
  conservativeExposureUsd: number;
}

export interface BudgetSnapshot {
  mode: RunMode;
  totalBudgetCapUsd: number;
  perJobBudgetCapUsd: number;
  pauseThresholdRatio: number;
  confirmedSpendUsd: number;
  pendingUsd: number;
  quarantinedExposureUsd: number;
  projectedSpendUsd: number;
  utilizationRatio: number;
  paused: boolean;
  pauseReason: string | null;
  quarantinedCount: number;
}

export class BillingGuard {
  readonly mode: RunMode;
  readonly totalBudgetCapUsd: number;
  readonly perJobBudgetCapUsd: number;
  readonly pauseThresholdRatio: number;
  readonly maxQuarantinedCalls: number;
  private readonly quarantineDir: string | null;

  private confirmedSpendUsd = 0;
  private quarantinedExposureUsd = 0;
  private readonly pending = new Map<string, number>();
  private readonly quarantined = new Map<string, string>();
  private paused = false;
  private pauseReason: string | null = null;

  constructor(config: BillingGuardConfig) {
    this.mode = config.mode;
    this.totalBudgetCapUsd = config.totalBudgetCapUsd;
    this.perJobBudgetCapUsd = config.perJobBudgetCapUsd;
    this.pauseThresholdRatio = config.pauseThresholdRatio ?? 0.8;
    this.maxQuarantinedCalls = config.maxQuarantinedCalls ?? 3;
    this.quarantineDir = config.quarantineDir ?? null;
  }

  /** Refuses live inference when running in offline/replay mode OR when cap == 0. */
  assertAllowsLiveInference(): void {
    if (this.mode !== 'live') {
      throw new BudgetGuardError(
        'LIVE_BLOCKED_IN_OFFLINE_MODE',
        `Live inference is blocked in "${this.mode}" mode.`,
      );
    }
    if (this.totalBudgetCapUsd <= 0 || this.perJobBudgetCapUsd <= 0) {
      throw new BudgetGuardError(
        'LIVE_CAP_ZERO',
        `Live inference refused: budget cap must be > 0 (total=${this.totalBudgetCapUsd}, perJob=${this.perJobBudgetCapUsd}).`,
      );
    }
  }

  /** Hydrates cumulative spend and quarantined keys from a resumed ledger. */
  hydrate(state: {
    confirmedSpendUsd: number;
    quarantinedCalls: Array<{ callKey: string; reason: string; exposureUsd: number }>;
  }): void {
    this.confirmedSpendUsd = Math.max(0, state.confirmedSpendUsd);
    for (const item of state.quarantinedCalls) {
      if (!this.quarantined.has(item.callKey)) {
        this.quarantined.set(item.callKey, item.reason);
        this.quarantinedExposureUsd += Math.max(0, item.exposureUsd);
      }
    }
    this.evaluatePauseCondition();
  }

  isQuarantined(callKey: string): boolean {
    return this.quarantined.has(callKey);
  }

  /** Reserves budget before dispatching a model call. Counts pending reservations against hard cap and 80% pause threshold. */
  reserve(callKey: string, estimatedMaxCostUsd: number): CallReservation {
    if (this.quarantined.has(callKey)) {
      throw new BudgetGuardError(
        'QUARANTINED_NO_RETRY',
        `Refusing blind retry for uncertain-billing call "${callKey}": ${this.quarantined.get(callKey)}`,
      );
    }
    if (this.mode !== 'live') {
      return { callKey, reservedUsd: 0, mode: this.mode };
    }

    this.assertAllowsLiveInference();

    if (this.paused) {
      throw new BudgetGuardError('PAUSED_THRESHOLD', `Dispatch paused: ${this.pauseReason ?? 'budget pause active'}`);
    }
    if (estimatedMaxCostUsd > this.perJobBudgetCapUsd) {
      throw new BudgetGuardError(
        'PER_JOB_CAP_EXCEEDED',
        `Call "${callKey}" estimated cost $${estimatedMaxCostUsd.toFixed(4)} exceeds per-job cap $${this.perJobBudgetCapUsd.toFixed(4)}.`,
      );
    }

    const committedAndPending = this.confirmedSpendUsd + this.pendingTotal() + this.quarantinedExposureUsd;
    const projected = committedAndPending + estimatedMaxCostUsd;
    const pauseLimit = this.totalBudgetCapUsd * this.pauseThresholdRatio;

    if (projected > this.totalBudgetCapUsd + 1e-12) {
      throw new BudgetGuardError(
        'TOTAL_CAP_EXCEEDED',
        `Call "${callKey}" projected total $${projected.toFixed(4)} exceeds total cap $${this.totalBudgetCapUsd.toFixed(4)}.`,
      );
    }
    if (committedAndPending >= pauseLimit - 1e-12 || projected >= pauseLimit - 1e-12) {
      this.paused = true;
      this.pauseReason = `Projected spend $${projected.toFixed(4)} reached ${Math.round(this.pauseThresholdRatio * 100)}% pause threshold ($${pauseLimit.toFixed(4)} of $${this.totalBudgetCapUsd.toFixed(4)}).`;
      throw new BudgetGuardError('PAUSE_THRESHOLD_REACHED', this.pauseReason);
    }

    this.pending.set(callKey, Math.max(0, estimatedMaxCostUsd));
    return { callKey, reservedUsd: estimatedMaxCostUsd, mode: this.mode };
  }

  /** Settles a reserved call, classifying uncertain billing into quarantine rather than blind retry. */
  settle(reservation: CallReservation, input: CallSettlementInput): SettlementResult {
    this.pending.delete(reservation.callKey);

    if (this.mode !== 'live') {
      return {
        billingStatus: 'offline_mock',
        usage: {
          input_tokens: input.inputTokens ?? 0,
          output_tokens: input.outputTokens ?? 0,
          cached_input_tokens: input.cachedInputTokens ?? 0,
          reported_cost_usd: 0,
          billed_cost_usd: 0,
        },
        quarantined: false,
        quarantineReason: null,
        conservativeExposureUsd: 0,
      };
    }

    const reasons: string[] = [];
    if (input.timedOutAfterDispatch) reasons.push('timed out after live request dispatch');
    if ((input.ambiguousRetries ?? 0) > 0) reasons.push(`${input.ambiguousRetries} retry attempt(s) with ambiguous upstream billing`);
    if (input.connectionDroppedMidFlight) reasons.push('connection dropped mid-flight');
    if (input.usageMalformed) reasons.push('malformed usage payload');
    if (input.reportedCostUsd === null || input.reportedCostUsd === undefined) reasons.push('missing reported_cost_usd on live call');

    if (reasons.length > 0) {
      const reason = reasons.join('; ');
      const exposure = Math.max(reservation.reservedUsd, input.reportedCostUsd ?? 0, input.billedCostUsd ?? 0);
      this.quarantined.set(reservation.callKey, reason);
      this.quarantinedExposureUsd += exposure;
      this.writeForensicRecord(reservation.callKey, reason, exposure, input);
      this.evaluatePauseCondition();
      return {
        billingStatus: 'uncertain_quarantined',
        usage: {
          input_tokens: input.inputTokens ?? null,
          output_tokens: input.outputTokens ?? null,
          cached_input_tokens: input.cachedInputTokens ?? null,
          reported_cost_usd: input.reportedCostUsd ?? null,
          billed_cost_usd: null,
        },
        quarantined: true,
        quarantineReason: reason,
        conservativeExposureUsd: exposure,
      };
    }

    const billed = input.billedCostUsd ?? input.reportedCostUsd ?? 0;
    this.confirmedSpendUsd += Math.max(0, billed);
    this.evaluatePauseCondition();
    return {
      billingStatus: 'confirmed',
      usage: {
        input_tokens: input.inputTokens ?? 0,
        output_tokens: input.outputTokens ?? 0,
        cached_input_tokens: input.cachedInputTokens ?? 0,
        reported_cost_usd: input.reportedCostUsd ?? 0,
        billed_cost_usd: billed,
      },
      quarantined: false,
      quarantineReason: null,
      conservativeExposureUsd: 0,
    };
  }

  /** Releases a reservation when dispatch failed BEFORE any external request was sent (confirmed $0). */
  cancelBeforeDispatch(reservation: CallReservation): UsageObject {
    this.pending.delete(reservation.callKey);
    return zeroUsage();
  }

  snapshot(): BudgetSnapshot {
    const pendingUsd = this.pendingTotal();
    const projectedSpendUsd = this.confirmedSpendUsd + pendingUsd + this.quarantinedExposureUsd;
    const utilizationRatio = this.totalBudgetCapUsd > 0 ? projectedSpendUsd / this.totalBudgetCapUsd : 0;
    return {
      mode: this.mode,
      totalBudgetCapUsd: this.totalBudgetCapUsd,
      perJobBudgetCapUsd: this.perJobBudgetCapUsd,
      pauseThresholdRatio: this.pauseThresholdRatio,
      confirmedSpendUsd: this.confirmedSpendUsd,
      pendingUsd,
      quarantinedExposureUsd: this.quarantinedExposureUsd,
      projectedSpendUsd,
      utilizationRatio,
      paused: this.paused,
      pauseReason: this.pauseReason,
      quarantinedCount: this.quarantined.size,
    };
  }

  private pendingTotal(): number {
    let total = 0;
    for (const amount of this.pending.values()) total += amount;
    return total;
  }

  private evaluatePauseCondition(): void {
    if (this.mode !== 'live') return;
    if (this.quarantined.size >= this.maxQuarantinedCalls) {
      this.paused = true;
      this.pauseReason = `Quarantined call count (${this.quarantined.size}) reached limit (${this.maxQuarantinedCalls}).`;
      return;
    }
    const projected = this.confirmedSpendUsd + this.pendingTotal() + this.quarantinedExposureUsd;
    const pauseLimit = this.totalBudgetCapUsd * this.pauseThresholdRatio;
    if (this.totalBudgetCapUsd > 0 && projected >= pauseLimit - 1e-12) {
      this.paused = true;
      this.pauseReason = `Spend + pending + quarantine ($${projected.toFixed(4)}) reached ${Math.round(this.pauseThresholdRatio * 100)}% pause threshold ($${pauseLimit.toFixed(4)}).`;
    }
  }

  private writeForensicRecord(callKey: string, reason: string, exposureUsd: number, input: CallSettlementInput): void {
    if (!this.quarantineDir) return;
    mkdirSync(this.quarantineDir, { recursive: true });
    const safeName = callKey.replace(/[^A-Za-z0-9._-]+/g, '_');
    const path = join(this.quarantineDir, `${safeName}.json`);
    const payload = {
      call_key: callKey,
      quarantined_at: new Date().toISOString(),
      reason,
      conservative_exposure_usd: exposureUsd,
      detail: input.detail ?? null,
    };
    writeFileSync(path, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
  }
}
