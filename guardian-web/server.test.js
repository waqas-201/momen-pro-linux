/* global Buffer */
'use strict';

const { describe, it, before, after } = require('node:test');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { createServerApp, resolveInsideDist } = require('../server');

function rawHttpGet(baseUrl, rawPath) {
  return new Promise((resolve, reject) => {
    const u = new URL(baseUrl);
    const req = http.request(
      {
        hostname: u.hostname,
        port: u.port,
        path: rawPath,
        method: 'GET',
      },
      (res) => {
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          resolve({
            status: res.statusCode,
            headers: res.headers,
            text: Buffer.concat(chunks).toString('utf8'),
          });
        });
      }
    );
    req.on('error', reject);
    req.end();
  });
}

async function startTempServer() {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'momen-guardian-test-'));
  const distDir = path.join(tmpDir, 'dist');
  const storePath = path.join(tmpDir, 'data', 'store.json');
  fs.mkdirSync(distDir, { recursive: true });
  fs.writeFileSync(path.join(distDir, 'index.html'), '<html><body>Momen App</body></html>', 'utf8');
  fs.writeFileSync(path.join(distDir, 'bundle.js'), 'console.log("ok");', 'utf8');

  const { server } = createServerApp({ distDir, storePath });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  const address = server.address();
  const baseUrl = `http://127.0.0.1:${address.port}`;

  return { tmpDir, distDir, storePath, server, baseUrl };
}

async function jsonReq(baseUrl, reqPath, options = {}) {
  const res = await fetch(`${baseUrl}${reqPath}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
  });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  return { status: res.status, headers: res.headers, data };
}

describe('Guardian Server, Portal, and REST API', () => {
  let ctx;

  before(async () => {
    ctx = await startTempServer();
  });

  after(async () => {
    await new Promise((resolve) => ctx.server.close(resolve));
    fs.rmSync(ctx.tmpDir, { recursive: true, force: true });
  });

  it('serves static dist/ files and blocks path-traversal attempts', async () => {
    const rootRes = await fetch(`${ctx.baseUrl}/`);
    assert.equal(rootRes.status, 200);
    assert.equal(rootRes.headers.get('x-content-type-options'), 'nosniff');
    assert.equal(rootRes.headers.get('access-control-allow-origin'), '*');
    const html = await rootRes.text();
    assert.match(html, /Momen App/);

    const headRes = await fetch(`${ctx.baseUrl}/bundle.js`, { method: 'HEAD' });
    assert.equal(headRes.status, 200);
    assert.equal(await headRes.text(), '');

    assert.equal(resolveInsideDist('/../../etc/passwd', ctx.distDir), null);
    assert.equal(resolveInsideDist('/%2e%2e/package.json', ctx.distDir), null);

    const traversal1 = await rawHttpGet(ctx.baseUrl, '/../../etc/passwd');
    assert.equal(traversal1.status, 400);

    const traversal2 = await rawHttpGet(ctx.baseUrl, '/%2e%2e/%2e%2e/package.json');
    assert.equal(traversal2.status, 400);

    const nulByte = await rawHttpGet(ctx.baseUrl, '/index.html%00.js');
    assert.equal(nulByte.status, 400);
  });

  it('serves the Guardian web portal assets and blocks internal JS/JSON files', async () => {
    const infoRes = await fetch(`${ctx.baseUrl}/guardian`);
    assert.equal(infoRes.status, 200);
    const infoHtml = await infoRes.text();
    assert.match(infoHtml, /Guardian Portal/);

    const profilePageRes = await fetch(`${ctx.baseUrl}/guardian/mp_demo1234?token=abc`);
    assert.equal(profilePageRes.status, 200);
    assert.match(await profilePageRes.text(), /Friend Secret Key/);

    const cssRes = await fetch(`${ctx.baseUrl}/guardian/styles.css`);
    assert.equal(cssRes.status, 200);
    assert.match(cssRes.headers.get('content-type'), /text\/css/);

    const jsRes = await fetch(`${ctx.baseUrl}/guardian/app.js`);
    assert.equal(jsRes.status, 200);
    assert.match(jsRes.headers.get('content-type'), /javascript/);

    const leakedStore = await fetch(`${ctx.baseUrl}/guardian/store.js`);
    assert.equal(leakedStore.status, 404);

    const leakedData = await fetch(`${ctx.baseUrl}/guardian/data/store.json`);
    assert.equal(leakedData.status, 404);

    const corsPreflight = await fetch(`${ctx.baseUrl}/api/guardian/register`, {
      method: 'OPTIONS',
    });
    assert.equal(corsPreflight.status, 204);
    assert.equal(corsPreflight.headers.get('access-control-allow-origin'), '*');
    assert.match(corsPreflight.headers.get('access-control-allow-methods'), /POST/);
  });

  it('registers profile without leaking secretKey to app, validates friend link, and respects canViewMissedPrayers', async () => {
    const reg = await jsonReq(ctx.baseUrl, '/api/guardian/register', {
      method: 'POST',
      body: JSON.stringify({
        userName: 'Waqas',
        friendName: 'Bilal',
        permissions: {
          allowUninstallApproval: false,
          allowEmergencyBypass: true,
          allowAppInstallApproval: true,
          canViewMissedPrayers: false,
        },
      }),
    });

    assert.equal(reg.status, 201);
    assert.ok(reg.data.profileId);
    assert.ok(reg.data.friendToken);
    assert.equal(
      reg.data.friendPath,
      `/guardian/${reg.data.profileId}?token=${reg.data.friendToken}`
    );
    assert.match(reg.data.secretKeyHash, /^[a-f0-9]{64}$/);
    assert.equal(reg.data.secretKey, undefined);

    // Update live status including missed prayers
    const statusRes = await jsonReq(ctx.baseUrl, '/api/guardian/status', {
      method: 'POST',
      body: JSON.stringify({
        profileId: reg.data.profileId,
        enabled: true,
        blockedAppsCount: 4,
        missedPrayersToday: ['fajr', 'asr'],
        isLockedForDay: true,
        antiUninstallLocked: true,
        requireInstallApproval: true,
      }),
    });
    assert.equal(statusRes.status, 200);
    assert.equal(statusRes.data.lockState.isLockedForDay, true);

    // Invalid token must be rejected
    const badProfile = await jsonReq(
      ctx.baseUrl,
      `/api/guardian/profile/${reg.data.profileId}?token=wrong-token`,
      { method: 'GET' }
    );
    assert.equal(badProfile.status, 403);

    // Valid friend token returns secretKey matching secretKeyHash, and hides missed prayers
    const goodProfile = await jsonReq(
      ctx.baseUrl,
      `/api/guardian/profile/${reg.data.profileId}?token=${encodeURIComponent(reg.data.friendToken)}`,
      { method: 'GET' }
    );
    assert.equal(goodProfile.status, 200);
    assert.equal(goodProfile.data.userName, 'Waqas');
    assert.equal(goodProfile.data.friendName, 'Bilal');
    assert.match(goodProfile.data.secretKey, /^MP-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}$/);

    const expectedHash = crypto
      .createHash('sha256')
      .update(goodProfile.data.secretKey, 'utf8')
      .digest('hex');
    assert.equal(expectedHash, reg.data.secretKeyHash);

    // canViewMissedPrayers === false redacts prayer details
    assert.equal(goodProfile.data.lockState.prayerDetailsVisible, false);
    assert.equal(goodProfile.data.lockState.missedPrayersToday, null);
    assert.equal(goodProfile.data.lockState.missedPrayersCount, null);
    assert.equal(goodProfile.data.lockState.isLockedForDay, null);
    assert.equal(goodProfile.data.lockState.enabled, true);
    assert.equal(goodProfile.data.lockState.blockedAppsCount, 4);
  });

  it('enforces granular friend permissions on approval requests and direct grants', async () => {
    const reg = await jsonReq(ctx.baseUrl, '/api/guardian/register', {
      method: 'POST',
      body: JSON.stringify({
        userName: 'Amina',
        friendName: 'Sara',
        permissions: {
          allowUninstallApproval: false,
          allowEmergencyBypass: true,
          allowAppInstallApproval: false,
          canViewMissedPrayers: true,
        },
      }),
    });
    assert.equal(reg.status, 201);
    const { profileId, friendToken } = reg.data;

    // App requests uninstall_app
    const reqRes = await jsonReq(ctx.baseUrl, '/api/guardian/request', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        type: 'uninstall_app',
        reason: 'Want to uninstall',
      }),
    });
    assert.equal(reqRes.status, 201);
    const requestId = reqRes.data.request.id;

    // Friend CANNOT approve uninstall when allowUninstallApproval is false
    const approveDeniedByPerm = await jsonReq(ctx.baseUrl, '/api/guardian/approve', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        token: friendToken,
        requestId,
        decision: 'approve',
      }),
    });
    assert.equal(approveDeniedByPerm.status, 403);

    // Direct grant for install_app also blocked when allowAppInstallApproval is false
    const directInstallBlocked = await jsonReq(ctx.baseUrl, '/api/guardian/approve', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        token: friendToken,
        action: 'install_app',
        decision: 'approve',
      }),
    });
    assert.equal(directInstallBlocked.status, 403);

    // Friend CAN deny the pending uninstall request
    const denyRes = await jsonReq(ctx.baseUrl, '/api/guardian/approve', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        token: friendToken,
        requestId,
        decision: 'deny',
      }),
    });
    assert.equal(denyRes.status, 200);
    assert.equal(denyRes.data.decision, 'denied');
    assert.equal(denyRes.data.request.status, 'denied');
  });

  it('supports request -> approve -> poll -> ack and secretKey / one-time approvalCode verify', async () => {
    const reg = await jsonReq(ctx.baseUrl, '/api/guardian/register', {
      method: 'POST',
      body: JSON.stringify({
        userName: 'Yusuf',
        friendName: 'Omar',
        permissions: {
          allowUninstallApproval: true,
          allowEmergencyBypass: true,
          allowAppInstallApproval: true,
          canViewMissedPrayers: true,
        },
      }),
    });
    const { profileId, friendToken } = reg.data;

    const profileRes = await jsonReq(
      ctx.baseUrl,
      `/api/guardian/profile/${profileId}?token=${encodeURIComponent(friendToken)}`,
      { method: 'GET' }
    );
    const secretKey = profileRes.data.secretKey;

    // Request emergency bypass
    const reqRes = await jsonReq(ctx.baseUrl, '/api/guardian/request', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        type: 'emergency_bypass',
        appName: 'WhatsApp',
        reason: 'Family call',
        durationMinutes: 15,
      }),
    });
    assert.equal(reqRes.status, 201);
    const requestId = reqRes.data.request.id;

    // Friend approves request
    const appRes = await jsonReq(ctx.baseUrl, '/api/guardian/approve', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        token: friendToken,
        requestId,
        decision: 'approve',
      }),
    });
    assert.equal(appRes.status, 200);
    assert.equal(appRes.data.decision, 'approved');
    assert.match(appRes.data.approvalCode, /^AP-[A-Z0-9]{4}-[A-Z0-9]{4}$/);
    assert.ok(appRes.data.expiresAtMs > Date.now());

    // App polls without friendToken
    const poll1 = await jsonReq(ctx.baseUrl, `/api/guardian/poll/${profileId}`, {
      method: 'GET',
    });
    assert.equal(poll1.status, 200);
    assert.equal(poll1.data.friendToken, undefined);
    assert.equal(poll1.data.secretKey, undefined);
    assert.equal(poll1.data.approvals.length, 1);
    assert.equal(poll1.data.approvals[0].action, 'emergency_bypass');
    assert.equal(poll1.data.approvals[0].appName, 'WhatsApp');
    const approvalId = poll1.data.approvals[0].id;

    // Without acknowledgment, approval remains active on next poll
    const poll2 = await jsonReq(ctx.baseUrl, `/api/guardian/poll/${profileId}`, {
      method: 'GET',
    });
    assert.equal(poll2.data.approvals.length, 1);

    // Acknowledge via ?ack= consumes the approval
    const pollAck = await jsonReq(
      ctx.baseUrl,
      `/api/guardian/poll/${profileId}?ack=${encodeURIComponent(approvalId)}`,
      { method: 'GET' }
    );
    assert.equal(pollAck.status, 200);
    assert.equal(pollAck.data.approvals.length, 0);

    // Verify secret key (case-insensitive & trimmed)
    const verifyKeyOk = await jsonReq(ctx.baseUrl, '/api/guardian/verify', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        action: 'uninstall_app',
        secretKey: `  ${secretKey.toLowerCase()}  `,
      }),
    });
    assert.equal(verifyKeyOk.status, 200);
    assert.equal(verifyKeyOk.data.valid, true);
    assert.equal(verifyKeyOk.data.method, 'secret_key');

    const verifyKeyBad = await jsonReq(ctx.baseUrl, '/api/guardian/verify', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        action: 'uninstall_app',
        secretKey: 'MP-0000-0000-0000',
      }),
    });
    assert.equal(verifyKeyBad.status, 200);
    assert.equal(verifyKeyBad.data.valid, false);

    // Direct install approval -> verify one-time approvalCode -> replay fails
    const installGrant = await jsonReq(ctx.baseUrl, '/api/guardian/approve', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        token: friendToken,
        action: 'install_app',
        appName: 'Notion',
        durationMinutes: 10,
      }),
    });
    assert.equal(installGrant.status, 200);
    const code = installGrant.data.approvalCode;

    const verifyCodeOk = await jsonReq(ctx.baseUrl, '/api/guardian/verify', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        action: 'install_app',
        approvalCode: code,
      }),
    });
    assert.equal(verifyCodeOk.status, 200);
    assert.equal(verifyCodeOk.data.valid, true);
    assert.equal(verifyCodeOk.data.method, 'approval_code');

    const verifyCodeReplay = await jsonReq(ctx.baseUrl, '/api/guardian/verify', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        action: 'install_app',
        approvalCode: code,
      }),
    });
    assert.equal(verifyCodeReplay.status, 200);
    assert.equal(verifyCodeReplay.data.valid, false);
  });

  it('rotates friend link & secret key while preserving active missed-prayer and uninstall locks, and persists to disk', async () => {
    const reg = await jsonReq(ctx.baseUrl, '/api/guardian/register', {
      method: 'POST',
      body: JSON.stringify({
        userName: 'Hamza',
        friendName: 'Tariq',
      }),
    });
    const { profileId, friendToken: oldToken, secretKeyHash: oldHash } = reg.data;

    const oldProfileRes = await jsonReq(
      ctx.baseUrl,
      `/api/guardian/profile/${profileId}?token=${encodeURIComponent(oldToken)}`,
      { method: 'GET' }
    );
    const oldSecretKey = oldProfileRes.data.secretKey;

    // Activate whole-day lock + anti-uninstall lock
    await jsonReq(ctx.baseUrl, '/api/guardian/status', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        enabled: true,
        blockedAppsCount: 6,
        missedPrayersToday: ['fajr'],
        isLockedForDay: true,
        antiUninstallLocked: true,
        requireInstallApproval: true,
      }),
    });

    // Rotate credentials
    const rot = await jsonReq(ctx.baseUrl, '/api/guardian/rotate', {
      method: 'POST',
      body: JSON.stringify({ profileId }),
    });
    assert.equal(rot.status, 200);
    assert.notEqual(rot.data.friendToken, oldToken);
    assert.notEqual(rot.data.secretKeyHash, oldHash);
    assert.equal(rot.data.lockState.isLockedForDay, true);
    assert.equal(rot.data.lockState.antiUninstallLocked, true);
    assert.deepEqual(rot.data.lockState.missedPrayersToday, ['fajr']);

    // Old token & old secretKey are invalidated
    const oldTokenAccess = await jsonReq(
      ctx.baseUrl,
      `/api/guardian/profile/${profileId}?token=${encodeURIComponent(oldToken)}`,
      { method: 'GET' }
    );
    assert.equal(oldTokenAccess.status, 403);

    const oldKeyVerify = await jsonReq(ctx.baseUrl, '/api/guardian/verify', {
      method: 'POST',
      body: JSON.stringify({
        profileId,
        action: 'emergency_bypass',
        secretKey: oldSecretKey,
      }),
    });
    assert.equal(oldKeyVerify.data.valid, false);

    // New server reading same store.json preserves rotated profile and active lockState
    const { server: server2 } = createServerApp({
      distDir: ctx.distDir,
      storePath: ctx.storePath,
    });
    await new Promise((resolve) => server2.listen(0, '127.0.0.1', resolve));
    const baseUrl2 = `http://127.0.0.1:${server2.address().port}`;

    try {
      const reloadedProfile = await jsonReq(
        baseUrl2,
        `/api/guardian/profile/${profileId}?token=${encodeURIComponent(rot.data.friendToken)}`,
        { method: 'GET' }
      );
      assert.equal(reloadedProfile.status, 200);
      assert.equal(reloadedProfile.data.lockState.isLockedForDay, true);
      assert.equal(reloadedProfile.data.lockState.antiUninstallLocked, true);
      assert.deepEqual(reloadedProfile.data.lockState.missedPrayersToday, ['fajr']);

      const newKeyVerify = await jsonReq(baseUrl2, '/api/guardian/verify', {
        method: 'POST',
        body: JSON.stringify({
          profileId,
          action: 'emergency_bypass',
          secretKey: reloadedProfile.data.secretKey,
        }),
      });
      assert.equal(newKeyVerify.data.valid, true);
    } finally {
      await new Promise((resolve) => server2.close(resolve));
    }
  });

  it('serves health endpoint and redirects / to /guardian when dist is absent', async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'momen-guardian-nodist-'));
    const storePath = path.join(tmpDir, 'store.json');
    const { server } = createServerApp({
      distDir: path.join(tmpDir, 'missing-dist'),
      storePath,
    });
    await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
    const baseUrl = `http://127.0.0.1:${server.address().port}`;

    try {
      const healthRes = await jsonReq(baseUrl, '/api/guardian/health', { method: 'GET' });
      assert.equal(healthRes.status, 200);
      assert.equal(healthRes.data.ok, true);
      assert.equal(healthRes.data.storage, 'file');

      const rootRes = await fetch(`${baseUrl}/`, { redirect: 'manual' });
      assert.equal(rootRes.status, 302);
      assert.equal(rootRes.headers.get('location'), '/guardian');
    } finally {
      await new Promise((resolve) => server.close(resolve));
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});
