'use strict';

const { Pool } = require('pg');
const {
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
} = require('./store');

/**
 * Postgres-backed Guardian store for serverless environments (e.g. Vercel + Neon).
 * Shares all validation, credential hashing, and permission rules with store.js.
 */
function createPostgresStore(connectionString) {
  if (!connectionString || typeof connectionString !== 'string') {
    throw new Error('Postgres connection string is required');
  }

  const isLocal =
    connectionString.includes('localhost') || connectionString.includes('127.0.0.1');

  const pool = new Pool({
    connectionString,
    max: 5,
    idleTimeoutMillis: 10000,
    connectionTimeoutMillis: 8000,
    ssl: isLocal ? false : { rejectUnauthorized: false },
  });

  let schemaPromise = null;

  function ensureSchema() {
    if (!schemaPromise) {
      schemaPromise = pool
        .query(`
          CREATE TABLE IF NOT EXISTS guardian_profiles (
            profile_id TEXT PRIMARY KEY,
            data JSONB NOT NULL,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
          );
        `)
        .catch((err) => {
          schemaPromise = null;
          throw err;
        });
    }
    return schemaPromise;
  }

  async function withProfileMutation(profileId, fn) {
    if (!isValidProfileId(profileId)) {
      throw new HttpError(400, 'Invalid profileId');
    }
    await ensureSchema();

    const client = await pool.connect();
    try {
      await client.query('BEGIN');
      const res = await client.query(
        'SELECT data FROM guardian_profiles WHERE profile_id = $1 FOR UPDATE',
        [profileId]
      );
      if (res.rows.length === 0) {
        throw new HttpError(404, 'Profile not found');
      }

      const profile = res.rows[0].data;
      const { mutated, response } = fn(profile);
      if (mutated) {
        await client.query(
          'UPDATE guardian_profiles SET data = $2::jsonb, updated_at = NOW() WHERE profile_id = $1',
          [profileId, JSON.stringify(profile)]
        );
      }
      await client.query('COMMIT');
      return response;
    } catch (err) {
      try {
        await client.query('ROLLBACK');
      } catch {
        // ignore rollback error
      }
      throw err;
    } finally {
      client.release();
    }
  }

  async function registerProfile(payload) {
    const { profile, response } = buildNewProfile(payload);
    await ensureSchema();
    const res = await pool.query(
      `INSERT INTO guardian_profiles (profile_id, data, updated_at)
       VALUES ($1, $2::jsonb, NOW())
       ON CONFLICT (profile_id) DO NOTHING
       RETURNING profile_id`,
      [profile.profileId, JSON.stringify(profile)]
    );
    if (res.rows.length === 0) {
      throw new HttpError(409, 'Profile already exists; use /api/guardian/rotate instead');
    }
    return response;
  }

  async function getFriendProfile(profileId, token) {
    if (!isValidProfileId(profileId)) {
      throw new HttpError(400, 'Invalid profileId');
    }
    await ensureSchema();
    const res = await pool.query(
      'SELECT data FROM guardian_profiles WHERE profile_id = $1',
      [profileId]
    );
    if (res.rows.length === 0) {
      throw new HttpError(404, 'Profile not found');
    }
    return buildFriendProfileView(res.rows[0].data, token);
  }

  async function healthCheck() {
    await ensureSchema();
    await pool.query('SELECT 1');
    return { ok: true, storage: 'postgres' };
  }

  return {
    pool,
    healthCheck,
    registerProfile,
    rotateProfile: (payload) =>
      withProfileMutation(payload && payload.profileId, (p) => applyRotateProfile(p, payload)),
    updateStatus: (payload) =>
      withProfileMutation(payload && payload.profileId, (p) => applyUpdateStatus(p, payload)),
    getFriendProfile,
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
    close: () => pool.end(),
  };
}

module.exports = {
  createPostgresStore,
};
