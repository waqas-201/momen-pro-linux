/* global Buffer */
'use strict';

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const KEY_ALPHABET = '23456789ABCDEFGHJKLMNPQRSTUVWXYZ';
const VALID_REQUEST_TYPES = new Set(['emergency_bypass', 'uninstall_app', 'install_app']);
const VALID_VERIFY_ACTIONS = new Set([
  'emergency_bypass',
  'uninstall_app',
  'install_app',
  'verify_key',
]);

const PERMISSION_FOR_ACTION = {
  emergency_bypass: 'allowEmergencyBypass',
  uninstall_app: 'allowUninstallApproval',
  install_app: 'allowAppInstallApproval',
};

const DEFAULT_PERMISSIONS = {
  allowUninstallApproval: true,
  allowEmergencyBypass: true,
  allowAppInstallApproval: true,
  canViewMissedPrayers: true,
};

function randomFromAlphabet(length) {
  const bytes = crypto.randomBytes(length);
  let out = '';
  for (let i = 0; i < length; i += 1) {
    out += KEY_ALPHABET[bytes[i] % KEY_ALPHABET.length];
  }
  return out;
}

function generateSecretKey() {
  return `MP-${randomFromAlphabet(4)}-${randomFromAlphabet(4)}-${randomFromAlphabet(4)}`;
}

function generateApprovalCode() {
  return `AP-${randomFromAlphabet(4)}-${randomFromAlphabet(4)}`;
}

function generateFriendToken() {
  return crypto.randomBytes(24).toString('base64url');
}

function generateId(prefix) {
  return `${prefix}_${crypto.randomBytes(8).toString('hex')}`;
}

function normalizeSecret(value) {
  return typeof value === 'string' ? value.trim().toUpperCase() : '';
}

function hashSecret(value) {
  return crypto.createHash('sha256').update(normalizeSecret(value), 'utf8').digest('hex');
}

function safeEqualString(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string') return false;
  const bufA = Buffer.from(a, 'utf8');
  const bufB = Buffer.from(b, 'utf8');
  if (bufA.length !== bufB.length) return false;
  return crypto.timingSafeEqual(bufA, bufB);
}

function normalizePermissions(input) {
  const src = input && typeof input === 'object' ? input : {};
  return {
    allowUninstallApproval:
      src.allowUninstallApproval !== undefined
        ? Boolean(src.allowUninstallApproval)
        : DEFAULT_PERMISSIONS.allowUninstallApproval,
    allowEmergencyBypass:
      src.allowEmergencyBypass !== undefined
        ? Boolean(src.allowEmergencyBypass)
        : DEFAULT_PERMISSIONS.allowEmergencyBypass,
    allowAppInstallApproval:
      src.allowAppInstallApproval !== undefined
        ? Boolean(src.allowAppInstallApproval)
        : DEFAULT_PERMISSIONS.allowAppInstallApproval,
    canViewMissedPrayers:
      src.canViewMissedPrayers !== undefined
        ? Boolean(src.canViewMissedPrayers)
        : DEFAULT_PERMISSIONS.canViewMissedPrayers,
  };
}

function clampDurationMinutes(value, fallback = 15) {
  const num = Number(value);
  if (!Number.isFinite(num) || num <= 0) return fallback;
  return Math.min(240, Math.max(1, Math.round(num)));
}

function sanitizeText(value, fallback, maxLen = 160) {
  if (typeof value !== 'string') return fallback;
  const trimmed = value.trim();
  if (!trimmed) return fallback;
  return trimmed.slice(0, maxLen);
}

function isValidProfileId(id) {
  return typeof id === 'string' && /^[a-zA-Z0-9_-]{4,64}$/.test(id);
}

class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function requireFriendAuth(profile, token) {
  if (typeof token !== 'string' || !token || !safeEqualString(token, profile.friendToken)) {
    throw new HttpError(403, 'Invalid or missing friend token');
  }
}

/** Build a brand-new profile record and public registration payload. */
function buildNewProfile(payload) {
  const body = payload && typeof payload === 'object' ? payload : {};
  let profileId = body.profileId;
  if (profileId !== undefined && profileId !== null && profileId !== '') {
    if (!isValidProfileId(profileId)) {
      throw new HttpError(400, 'profileId must be 4-64 alphanumeric, dash, or underscore chars');
    }
  } else {
    profileId = generateId('mp');
  }

  const now = Date.now();
  const friendToken = generateFriendToken();
  const secretKey = generateSecretKey();
  const secretKeyHash = hashSecret(secretKey);
  const permissions = normalizePermissions(body.permissions);

  const profile = {
    profileId,
    userName: sanitizeText(body.userName, 'Momen User', 80),
    friendName: sanitizeText(body.friendName, 'Accountability Friend', 80),
    friendToken,
    secretKey,
    secretKeyHash,
    permissions,
    lockState: {
      enabled: false,
      blockedAppsCount: 0,
      missedPrayersToday: [],
      missedPrayersCount: 0,
      isLockedForDay: false,
      antiUninstallLocked: false,
      requireInstallApproval: false,
      updatedAtMs: now,
    },
    requests: [],
    approvals: [],
    createdAtMs: now,
    rotatedAtMs: null,
  };

  return {
    profile,
    response: {
      profileId,
      friendToken,
      friendPath: `/guardian/${profileId}?token=${friendToken}`,
      secretKeyHash,
      permissions: { ...profile.permissions },
    },
  };
}

/** Rotate credentials on *profile* in place while preserving lockState. */
function applyRotateProfile(profile, payload) {
  const body = payload && typeof payload === 'object' ? payload : {};
  const now = Date.now();
  profile.friendToken = generateFriendToken();
  profile.secretKey = generateSecretKey();
  profile.secretKeyHash = hashSecret(profile.secretKey);
  profile.rotatedAtMs = now;

  if (body.friendName !== undefined) {
    profile.friendName = sanitizeText(body.friendName, profile.friendName, 80);
  }
  if (body.userName !== undefined) {
    profile.userName = sanitizeText(body.userName, profile.userName, 80);
  }
  if (body.permissions !== undefined) {
    profile.permissions = normalizePermissions({
      ...profile.permissions,
      ...(body.permissions && typeof body.permissions === 'object' ? body.permissions : {}),
    });
  }

  // Anti-bypass guarantee: rotation NEVER clears active lockState or missedPrayersToday.
  return {
    mutated: true,
    response: {
      profileId: profile.profileId,
      friendToken: profile.friendToken,
      friendPath: `/guardian/${profile.profileId}?token=${profile.friendToken}`,
      secretKeyHash: profile.secretKeyHash,
      permissions: { ...profile.permissions },
      lockState: { ...profile.lockState },
    },
  };
}

/** Update live lock/prayer status on *profile* in place. */
function applyUpdateStatus(profile, payload) {
  const body = payload && typeof payload === 'object' ? payload : {};
  const next = { ...profile.lockState };

  if (body.enabled !== undefined) next.enabled = Boolean(body.enabled);
  if (body.blockedAppsCount !== undefined) {
    const count = Number(body.blockedAppsCount);
    next.blockedAppsCount = Number.isFinite(count) && count >= 0 ? Math.floor(count) : 0;
  }
  if (body.missedPrayersToday !== undefined) {
    if (Array.isArray(body.missedPrayersToday)) {
      next.missedPrayersToday = body.missedPrayersToday
        .filter((item) => typeof item === 'string' && item.trim())
        .map((item) => item.trim().slice(0, 32));
      next.missedPrayersCount = next.missedPrayersToday.length;
    } else {
      const count = Number(body.missedPrayersToday);
      next.missedPrayersToday = [];
      next.missedPrayersCount = Number.isFinite(count) && count >= 0 ? Math.floor(count) : 0;
    }
  }
  if (body.isLockedForDay !== undefined) next.isLockedForDay = Boolean(body.isLockedForDay);
  if (body.antiUninstallLocked !== undefined) {
    next.antiUninstallLocked = Boolean(body.antiUninstallLocked);
  }
  if (body.requireInstallApproval !== undefined) {
    next.requireInstallApproval = Boolean(body.requireInstallApproval);
  }
  if (body.nightCurfewEnabled !== undefined) {
    next.nightCurfewEnabled = Boolean(body.nightCurfewEnabled);
  }
  if (body.adultShieldLocked !== undefined) {
    next.adultShieldLocked = Boolean(profile.lockState.adultShieldLocked || body.adultShieldLocked);
  }
  next.updatedAtMs = Date.now();

  profile.lockState = next;
  return {
    mutated: true,
    response: {
      ok: true,
      profileId: profile.profileId,
      lockState: { ...profile.lockState },
    },
  };
}

/** Build the friend-authenticated portal view for *profile*. */
function buildFriendProfileView(profile, token) {
  requireFriendAuth(profile, token);

  const now = Date.now();
  const canViewPrayers = Boolean(profile.permissions.canViewMissedPrayers);
  const lockState = {
    enabled: profile.lockState.enabled,
    blockedAppsCount: profile.lockState.blockedAppsCount,
    isLockedForDay: canViewPrayers ? profile.lockState.isLockedForDay : null,
    missedPrayersToday: canViewPrayers ? [...profile.lockState.missedPrayersToday] : null,
    missedPrayersCount: canViewPrayers ? profile.lockState.missedPrayersCount : null,
    prayerDetailsVisible: canViewPrayers,
    antiUninstallLocked: profile.lockState.antiUninstallLocked,
    requireInstallApproval: profile.lockState.requireInstallApproval,
    nightCurfewEnabled: Boolean(profile.lockState.nightCurfewEnabled),
    adultShieldLocked: Boolean(profile.lockState.adultShieldLocked),
    updatedAtMs: profile.lockState.updatedAtMs,
  };

  const requests = profile.requests
    .slice()
    .sort((a, b) => b.createdAtMs - a.createdAtMs)
    .slice(0, 50)
    .map((req) => ({ ...req }));

  const activeApprovals = profile.approvals
    .filter((apr) => !apr.consumed && apr.expiresAtMs > now)
    .map((apr) => ({
      id: apr.id,
      requestId: apr.requestId,
      action: apr.action,
      appName: apr.appName,
      durationMinutes: apr.durationMinutes,
      approvalCode: apr.approvalCode,
      createdAtMs: apr.createdAtMs,
      expiresAtMs: apr.expiresAtMs,
    }));

  return {
    profileId: profile.profileId,
    userName: profile.userName,
    friendName: profile.friendName,
    permissions: { ...profile.permissions },
    secretKey: profile.secretKey,
    secretKeyHash: profile.secretKeyHash,
    lockState,
    requests,
    activeApprovals,
    createdAtMs: profile.createdAtMs,
    rotatedAtMs: profile.rotatedAtMs,
  };
}

/** Append a new approval request onto *profile* in place. */
function applyCreateRequest(profile, payload) {
  const body = payload && typeof payload === 'object' ? payload : {};
  const type = body.type;
  if (!VALID_REQUEST_TYPES.has(type)) {
    throw new HttpError(400, 'type must be emergency_bypass, uninstall_app, or install_app');
  }

  const request = {
    id: generateId('req'),
    profileId: profile.profileId,
    type,
    appName: sanitizeText(body.appName, null, 120),
    reason: sanitizeText(body.reason, '', 300),
    durationMinutes:
      type === 'uninstall_app'
        ? clampDurationMinutes(body.durationMinutes, 10)
        : clampDurationMinutes(body.durationMinutes, 15),
    status: 'pending',
    createdAtMs: Date.now(),
    resolvedAtMs: null,
    expiresAtMs: null,
    approvalCode: null,
  };

  profile.requests.push(request);
  if (profile.requests.length > 100) {
    profile.requests = profile.requests.slice(-100);
  }

  return {
    mutated: true,
    response: { request: { ...request } },
  };
}

/** Apply an approve/deny friend decision onto *profile* in place. */
function applyApproveOrDeny(profile, payload) {
  const body = payload && typeof payload === 'object' ? payload : {};
  requireFriendAuth(profile, body.token);

  const decision = body.decision === 'deny' ? 'deny' : 'approve';
  let targetRequest = null;
  let action = body.action || body.type;

  if (body.requestId) {
    targetRequest = profile.requests.find((r) => r.id === body.requestId);
    if (!targetRequest) {
      throw new HttpError(404, 'Approval request not found');
    }
    if (targetRequest.status !== 'pending') {
      throw new HttpError(409, `Request already ${targetRequest.status}`);
    }
    action = targetRequest.type;
  }

  if (!VALID_REQUEST_TYPES.has(action)) {
    throw new HttpError(400, 'action must be emergency_bypass, uninstall_app, or install_app');
  }

  const now = Date.now();

  if (decision === 'deny') {
    let mutated = false;
    if (targetRequest) {
      targetRequest.status = 'denied';
      targetRequest.resolvedAtMs = now;
      mutated = true;
    }
    return {
      mutated,
      response: {
        ok: true,
        decision: 'denied',
        action,
        request: targetRequest ? { ...targetRequest } : null,
      },
    };
  }

  const permKey = PERMISSION_FOR_ACTION[action];
  if (!profile.permissions[permKey]) {
    throw new HttpError(
      403,
      `Permission '${permKey}' is disabled by ${profile.userName}`
    );
  }

  const durationMinutes = clampDurationMinutes(
    body.durationMinutes ?? (targetRequest ? targetRequest.durationMinutes : undefined),
    action === 'uninstall_app' ? 10 : 15
  );
  const expiresAtMs = now + durationMinutes * 60 * 1000;
  const approvalCode = generateApprovalCode();
  const appName = sanitizeText(
    body.appName ?? (targetRequest ? targetRequest.appName : null),
    null,
    120
  );

  const approval = {
    id: generateId('apr'),
    requestId: targetRequest ? targetRequest.id : null,
    action,
    appName,
    durationMinutes,
    approvalCode,
    approvalCodeHash: hashSecret(approvalCode),
    createdAtMs: now,
    expiresAtMs,
    consumed: false,
    consumedAtMs: null,
  };

  profile.approvals.push(approval);
  if (profile.approvals.length > 100) {
    profile.approvals = profile.approvals.slice(-100);
  }

  if (targetRequest) {
    targetRequest.status = 'approved';
    targetRequest.resolvedAtMs = now;
    targetRequest.expiresAtMs = expiresAtMs;
    targetRequest.durationMinutes = durationMinutes;
    targetRequest.approvalCode = approvalCode;
  }

  return {
    mutated: true,
    response: {
      ok: true,
      decision: 'approved',
      approvalId: approval.id,
      action,
      appName,
      approvalCode,
      expiresAtMs,
      durationMinutes,
      request: targetRequest ? { ...targetRequest } : null,
    },
  };
}

/** Acknowledge any supplied approval IDs and return unconsumed active approvals. */
function applyPollApprovals(profile, ackIds = []) {
  const now = Date.now();
  let mutated = false;

  if (Array.isArray(ackIds) && ackIds.length > 0) {
    const ackSet = new Set(ackIds.filter((id) => typeof id === 'string' && id));
    for (const apr of profile.approvals) {
      if (ackSet.has(apr.id) && !apr.consumed) {
        apr.consumed = true;
        apr.consumedAtMs = now;
        mutated = true;
      }
    }
  }

  const approvals = profile.approvals
    .filter((apr) => !apr.consumed && apr.expiresAtMs > now)
    .map((apr) => ({
      id: apr.id,
      requestId: apr.requestId,
      action: apr.action,
      appName: apr.appName,
      durationMinutes: apr.durationMinutes,
      createdAtMs: apr.createdAtMs,
      expiresAtMs: apr.expiresAtMs,
    }));

  const requests = profile.requests
    .slice(-25)
    .reverse()
    .map((req) => ({
      id: req.id,
      type: req.type,
      appName: req.appName,
      status: req.status,
      durationMinutes: req.durationMinutes,
      createdAtMs: req.createdAtMs,
      resolvedAtMs: req.resolvedAtMs,
      expiresAtMs: req.expiresAtMs,
    }));

  return {
    mutated,
    response: {
      profileId: profile.profileId,
      approvals,
      requests,
    },
  };
}

/** Mark approval IDs as consumed in *profile*. */
function applyAckApprovals(profile, payload) {
  const body = payload && typeof payload === 'object' ? payload : {};
  const ids = [];
  if (typeof body.approvalId === 'string' && body.approvalId) ids.push(body.approvalId);
  if (Array.isArray(body.approvalIds)) {
    for (const id of body.approvalIds) {
      if (typeof id === 'string' && id) ids.push(id);
    }
  }

  const idSet = new Set(ids);
  const consumedIds = [];
  const now = Date.now();
  for (const apr of profile.approvals) {
    if (idSet.has(apr.id) && !apr.consumed) {
      apr.consumed = true;
      apr.consumedAtMs = now;
      consumedIds.push(apr.id);
    }
  }

  return {
    mutated: consumedIds.length > 0,
    response: {
      ok: true,
      profileId: profile.profileId,
      consumedIds,
    },
  };
}

/** Verify a Friend Secret Key or consume a one-time approvalCode. */
function applyVerifyCredential(profile, payload) {
  const body = payload && typeof payload === 'object' ? payload : {};
  const action = body.action || 'verify_key';
  if (!VALID_VERIFY_ACTIONS.has(action)) {
    throw new HttpError(
      400,
      'action must be emergency_bypass, uninstall_app, install_app, or verify_key'
    );
  }

  const now = Date.now();
  const secretKey = normalizeSecret(body.secretKey);
  const approvalCode = normalizeSecret(body.approvalCode);

  if (secretKey) {
    const candidateHash = hashSecret(secretKey);
    const valid = safeEqualString(candidateHash, profile.secretKeyHash);
    if (!valid) {
      return {
        mutated: false,
        response: { valid: false, action, method: 'secret_key', expiresAtMs: null },
      };
    }
    const defaultMinutes = action === 'uninstall_app' ? 10 : 15;
    const expiresAtMs =
      action === 'verify_key' ? null : now + defaultMinutes * 60 * 1000;
    return {
      mutated: false,
      response: { valid: true, action, method: 'secret_key', expiresAtMs },
    };
  }

  if (approvalCode) {
    const codeHash = hashSecret(approvalCode);
    const match = profile.approvals.find(
      (apr) =>
        !apr.consumed &&
        apr.expiresAtMs > now &&
        (action === 'verify_key' || apr.action === action) &&
        safeEqualString(apr.approvalCodeHash, codeHash)
    );

    if (!match) {
      return {
        mutated: false,
        response: { valid: false, action, method: 'approval_code', expiresAtMs: null },
      };
    }

    match.consumed = true;
    match.consumedAtMs = now;

    return {
      mutated: true,
      response: {
        valid: true,
        action: match.action,
        method: 'approval_code',
        expiresAtMs: match.expiresAtMs,
      },
    };
  }

  throw new HttpError(400, 'Provide either secretKey or approvalCode');
}

/**
 * Persistent JSON-backed store for Guardian profiles, locks, requests, and approvals.
 * Writes atomically via temp file + rename in the same directory.
 */
function createStore(storePath) {
  const resolvedPath = path.resolve(storePath);

  function loadData() {
    if (!fs.existsSync(resolvedPath)) {
      return { version: 1, profiles: {} };
    }
    const raw = fs.readFileSync(resolvedPath, 'utf8');
    if (!raw.trim()) {
      return { version: 1, profiles: {} };
    }
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== 'object' || typeof parsed.profiles !== 'object') {
      return { version: 1, profiles: {} };
    }
    return { version: parsed.version || 1, profiles: parsed.profiles };
  }

  let state = loadData();

  function persist() {
    const dir = path.dirname(resolvedPath);
    fs.mkdirSync(dir, { recursive: true });
    const tmpPath = path.join(
      dir,
      `${path.basename(resolvedPath)}.tmp-${process.pid}-${crypto.randomBytes(4).toString('hex')}`
    );
    fs.writeFileSync(tmpPath, JSON.stringify(state, null, 2), { encoding: 'utf8', mode: 0o600 });
    fs.renameSync(tmpPath, resolvedPath);
  }

  function requireProfile(profileId) {
    if (!isValidProfileId(profileId)) {
      throw new HttpError(400, 'Invalid profileId');
    }
    const profile = state.profiles[profileId];
    if (!profile) {
      throw new HttpError(404, 'Profile not found');
    }
    return profile;
  }

  function withProfileMutation(profileId, fn) {
    const profile = requireProfile(profileId);
    const { mutated, response } = fn(profile);
    if (mutated) persist();
    return response;
  }

  function registerProfile(payload) {
    const { profile, response } = buildNewProfile(payload);
    if (state.profiles[profile.profileId]) {
      throw new HttpError(409, 'Profile already exists; use /api/guardian/rotate instead');
    }
    state.profiles[profile.profileId] = profile;
    persist();
    return response;
  }

  return {
    storePath: resolvedPath,
    healthCheck: () => ({ ok: true, storage: 'file' }),
    registerProfile,
    rotateProfile: (payload) =>
      withProfileMutation(payload && payload.profileId, (p) => applyRotateProfile(p, payload)),
    updateStatus: (payload) =>
      withProfileMutation(payload && payload.profileId, (p) => applyUpdateStatus(p, payload)),
    getFriendProfile: (profileId, token) =>
      buildFriendProfileView(requireProfile(profileId), token),
    createRequest: (payload) =>
      withProfileMutation(payload && payload.profileId, (p) => applyCreateRequest(p, payload)),
    approveOrDeny: (payload) =>
      withProfileMutation(payload && payload.profileId, (p) => applyApproveOrDeny(p, payload)),
    pollApprovals: (profileId, ackIds = []) =>
      withProfileMutation(profileId, (p) => applyPollApprovals(p, ackIds)),
    ackApprovals: (payload) =>
      withProfileMutation(payload && payload.profileId, (p) => applyAckApprovals(p, payload)),
    verifyCredential: (payload) =>
      withProfileMutation(payload && payload.profileId, (p) => applyVerifyCredential(p, payload)),
  };
}

module.exports = {
  createStore,
  hashSecret,
  generateSecretKey,
  generateApprovalCode,
  HttpError,
  isValidProfileId,
  buildNewProfile,
  applyRotateProfile,
  applyUpdateStatus,
  buildFriendProfileView,
  applyCreateRequest,
  applyApproveOrDeny,
  applyPollApprovals,
  applyAckApprovals,
  applyVerifyCredential,
};
