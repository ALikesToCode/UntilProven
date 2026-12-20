import { KeyObject, createHash, createPrivateKey, createPublicKey, generateKeyPairSync, sign, verify } from 'node:crypto';
import { lstatSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { basename, dirname, resolve } from 'node:path';
import { PodError } from '../core/errors';
import { Criterion, Evidence, Verdict } from '../core/types';

/**
 * Cryptographic signing and verification for local verdicts using Ed25519.
 *
 * When `.untilproven/state.json` lives inside a shared checkout, anyone who can write
 * to the workspace can edit the JSON directly. A reviewer or CI system that holds an
 * Ed25519 private key outside the agent's reach can sign verdicts over a canonical
 * payload binding the criterion wording, evidence details, and verdict fields.
 *
 * Security boundary: a signature only prevents forgery when the agent cannot read the
 * private key file (for example, the reviewer signs on another machine/account, or CI
 * holds the signing key as a secret and verifies against a trusted keyring outside the
 * PR branch).
 */

export const SIGNATURE_SCHEMA = 'untilproven-verdict-v1';

export interface VerdictSignature {
  schema: typeof SIGNATURE_SCHEMA;
  algorithm: 'ed25519';
  keyId: string;
  /** Base64-encoded Ed25519 signature over canonicalJson(verdictSigningPayload(...)). */
  signature: string;
  signedAt: number;
}

export type VerdictSigner = (criterion: Criterion, evidence: Evidence, verdict: Verdict) => VerdictSignature;

export interface TrustedKeyEntry {
  keyId: string;
  name?: string;
  publicKeyPem: string;
}

export interface TrustedKeyRing {
  version: 1;
  keys: TrustedKeyEntry[];
}

export interface SignatureCheck {
  ok: boolean;
  keyId?: string;
  keyName?: string;
  reason?: string;
}

/** Deterministic JSON encoding with sorted object keys at every depth. */
export function canonicalJson(value: unknown): string {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return `[${value.map((item) => canonicalJson(item)).join(',')}]`;
  const entries = Object.entries(value as Record<string, unknown>)
    .filter(([, entry]) => entry !== undefined)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${canonicalJson(v)}`).join(',')}}`;
}

/** Stable 16-hex-character fingerprint of an Ed25519 public key (SHA-256 of SPKI DER). */
export function keyIdOf(publicKey: KeyObject | string): string {
  const obj = typeof publicKey === 'string' ? createPublicKey(publicKey) : publicKey;
  if (obj.asymmetricKeyType !== 'ed25519') {
    throw new PodError('invalid', `Unsupported signing key type "${obj.asymmetricKeyType ?? 'unknown'}". UntilProven uses Ed25519 keys.`);
  }
  const der = obj.export({ type: 'spki', format: 'der' });
  return createHash('sha256').update(der).digest('hex').slice(0, 16);
}

/** The canonical payload bound by a verdict signature. Changing any field invalidates the signature. */
export function verdictSigningPayload(
  criterion: Pick<Criterion, 'id' | 'text' | 'requiredKind'>,
  evidence: Pick<Evidence, 'id' | 'kind' | 'channel' | 'summary' | 'url' | 'details'>,
  verdict: Pick<Verdict, 'id' | 'issueId' | 'decision' | 'reason' | 'channel' | 'actorAccountId' | 'independent' | 'createdAt'>,
): Record<string, unknown> {
  return {
    schema: SIGNATURE_SCHEMA,
    verdictId: verdict.id,
    issueId: verdict.issueId,
    criterionId: criterion.id,
    criterionText: criterion.text,
    criterionRequiredKind: criterion.requiredKind,
    evidenceId: evidence.id,
    evidenceKind: evidence.kind,
    evidenceChannel: evidence.channel,
    evidenceSummary: evidence.summary,
    evidenceUrl: evidence.url,
    evidenceDetails: evidence.details,
    decision: verdict.decision,
    reason: verdict.reason,
    channel: verdict.channel,
    actorAccountId: verdict.actorAccountId,
    independent: verdict.independent,
    createdAt: verdict.createdAt,
  };
}

/** Generates a fresh Ed25519 keypair for a reviewer or CI verifier. */
export function generateSigningKeyPair(name?: string): {
  privateKeyPem: string;
  publicKeyPem: string;
  keyId: string;
  entry: TrustedKeyEntry;
} {
  const { privateKey, publicKey } = generateKeyPairSync('ed25519');
  const privateKeyPem = privateKey.export({ type: 'pkcs8', format: 'pem' }).toString();
  const publicKeyPem = publicKey.export({ type: 'spki', format: 'pem' }).toString();
  const keyId = keyIdOf(publicKey);
  return {
    privateKeyPem,
    publicKeyPem,
    keyId,
    entry: { keyId, ...(name ? { name } : {}), publicKeyPem },
  };
}

/** Writes a newly generated private key (mode 0600) and optional public keyring entry file. */
export function writeKeyFiles(
  privateKeyPath: string,
  pair: ReturnType<typeof generateSigningKeyPair>,
  publicKeyPath?: string,
): { privatePath: string; publicPath: string | null } {
  const resolvedPrivate = resolve(privateKeyPath);
  const resolvedPublic = publicKeyPath ? resolve(publicKeyPath) : null;
  const destinations = new Set<string>();
  for (const path of [resolvedPrivate, resolvedPublic]) {
    if (!path) continue;
    mkdirSync(dirname(path), { recursive: true });
    const target = resolve(realpathSync(dirname(path)), basename(path));
    if (destinations.has(target)) throw new PodError('invalid', 'Choose different files for the private key and public keyring.');
    if (lstatSync(path, { throwIfNoEntry: false })) throw new PodError('invalid', `Refusing to replace ${path}. Choose a new file.`);
    destinations.add(target);
  }
  writeFileSync(resolvedPrivate, pair.privateKeyPem, { mode: 0o600, flag: 'wx' });
  if (!resolvedPublic) return { privatePath: resolvedPrivate, publicPath: null };
  const ring: TrustedKeyRing = { version: 1, keys: [pair.entry] };
  writeFileSync(resolvedPublic, `${JSON.stringify(ring, null, 2)}\n`, { mode: 0o644, flag: 'wx' });
  return { privatePath: resolvedPrivate, publicPath: resolvedPublic };
}

/** Loads an Ed25519 private key from a file path or raw PEM string. */
export function loadPrivateKey(pathOrPem: string): { privateKey: KeyObject; publicKeyPem: string; keyId: string } {
  const trimmed = pathOrPem.trim();
  let pem: string;
  if (trimmed.startsWith('-----BEGIN ')) {
    pem = trimmed;
  } else {
    try {
      pem = readFileSync(trimmed, 'utf8');
    } catch (error) {
      const code = (error as NodeJS.ErrnoException).code ?? 'unknown error';
      throw new PodError('invalid', `Could not read signing key (${code}). Check the path and file permissions.`);
    }
  }
  let privateKey: KeyObject;
  try {
    privateKey = createPrivateKey(pem);
  } catch (error) {
    throw new PodError('invalid', `Invalid signing private key: ${(error as Error).message}`);
  }
  if (privateKey.asymmetricKeyType !== 'ed25519') {
    throw new PodError('invalid', `Unsupported signing key type "${privateKey.asymmetricKeyType ?? 'unknown'}". UntilProven uses Ed25519 keys.`);
  }
  const publicKey = createPublicKey(privateKey);
  const publicKeyPem = publicKey.export({ type: 'spki', format: 'pem' }).toString();
  return { privateKey, publicKeyPem, keyId: keyIdOf(publicKey) };
}

/** Loads trusted Ed25519 public keys from a JSON keyring file or a raw PEM public key file. */
export function loadTrustedKeys(filePath: string): Map<string, TrustedKeyEntry> {
  let raw: string;
  try {
    raw = readFileSync(filePath, 'utf8').trim();
  } catch (error) {
    throw new PodError('invalid', `Could not read trusted keys file ${filePath}: ${(error as Error).message}`);
  }
  const entries: TrustedKeyEntry[] = [];
  if (raw.startsWith('-----BEGIN PUBLIC KEY-----')) {
    const keyId = keyIdOf(raw);
    entries.push({ keyId, publicKeyPem: raw });
  } else {
    let parsed: unknown;
    try {
      parsed = JSON.parse(raw);
    } catch {
      throw new PodError('invalid', `Trusted keys file ${filePath} is neither valid JSON nor a PEM public key.`);
    }
    const list = Array.isArray(parsed)
      ? parsed
      : parsed && typeof parsed === 'object' && Array.isArray((parsed as Record<string, unknown>)['keys'])
        ? ((parsed as Record<string, unknown>)['keys'] as unknown[])
        : null;
    if (!list) {
      throw new PodError('invalid', `Trusted keys file ${filePath} must be a JSON object with a "keys" array or a PEM public key.`);
    }
    for (const item of list) {
      if (!item || typeof item !== 'object') continue;
      const obj = item as Record<string, unknown>;
      const pem = typeof obj['publicKeyPem'] === 'string' ? obj['publicKeyPem'].trim() : '';
      if (!pem) continue;
      const computedId = keyIdOf(pem);
      const declaredId = typeof obj['keyId'] === 'string' ? obj['keyId'].trim() : '';
      if (declaredId && declaredId !== computedId) {
        throw new PodError('invalid', `Trusted key "${declaredId}" in ${filePath} does not match its public key fingerprint (${computedId}).`);
      }
      entries.push({
        keyId: computedId,
        ...(typeof obj['name'] === 'string' && obj['name'].trim() ? { name: obj['name'].trim() } : {}),
        publicKeyPem: pem,
      });
    }
  }
  if (entries.length === 0) {
    throw new PodError('invalid', `Trusted keys file ${filePath} contains no valid Ed25519 public keys.`);
  }
  return new Map(entries.map((entry) => [entry.keyId, entry]));
}

/** Signs a verdict over its canonical payload. */
export function signVerdict(
  criterion: Pick<Criterion, 'id' | 'text' | 'requiredKind'>,
  evidence: Pick<Evidence, 'id' | 'kind' | 'channel' | 'summary' | 'url' | 'details'>,
  verdict: Pick<Verdict, 'id' | 'issueId' | 'decision' | 'reason' | 'channel' | 'actorAccountId' | 'independent' | 'createdAt'>,
  { privateKey, keyId }: ReturnType<typeof loadPrivateKey>,
  signedAt: number = Date.now(),
): VerdictSignature {
  const payload = canonicalJson(verdictSigningPayload(criterion, evidence, verdict));
  const signature = sign(null, Buffer.from(payload, 'utf8'), privateKey).toString('base64');
  return { schema: SIGNATURE_SCHEMA, algorithm: 'ed25519', keyId, signature, signedAt };
}

/** Verifies a stored signature against a trusted keyring and the current criterion/evidence/verdict records. */
export function verifyVerdictSignature(
  criterion: Pick<Criterion, 'id' | 'text' | 'requiredKind'>,
  evidence: Pick<Evidence, 'id' | 'kind' | 'channel' | 'summary' | 'url' | 'details'>,
  verdict: Pick<Verdict, 'id' | 'issueId' | 'decision' | 'reason' | 'channel' | 'actorAccountId' | 'independent' | 'createdAt'>,
  sig: VerdictSignature | undefined,
  trustedKeys: Map<string, TrustedKeyEntry>,
): SignatureCheck {
  if (!sig) return { ok: false, reason: 'Verdict is unsigned.' };
  if (sig.schema !== SIGNATURE_SCHEMA || sig.algorithm !== 'ed25519' || typeof sig.signature !== 'string') {
    return { ok: false, reason: 'Verdict signature has an unsupported format.' };
  }
  const entry = trustedKeys.get(sig.keyId);
  if (!entry) return { ok: false, keyId: sig.keyId, reason: `Signing key ${sig.keyId} is not in the trusted keyring.` };
  try {
    const publicKey = createPublicKey(entry.publicKeyPem);
    const payload = canonicalJson(verdictSigningPayload(criterion, evidence, verdict));
    const valid = verify(null, Buffer.from(payload, 'utf8'), publicKey, Buffer.from(sig.signature, 'base64'));
    if (!valid) {
      return { ok: false, keyId: sig.keyId, keyName: entry.name, reason: 'Signature does not match the stored criterion, evidence, and verdict.' };
    }
    return { ok: true, keyId: sig.keyId, keyName: entry.name };
  } catch {
    return { ok: false, keyId: sig.keyId, keyName: entry.name, reason: 'Signature could not be verified.' };
  }
}
