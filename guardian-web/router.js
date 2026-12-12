/* global Buffer, __dirname */
'use strict';

const fs = require('fs');
const path = require('path');
const { HttpError } = require('./store');

const MAX_BODY_BYTES = 64 * 1024;
const PORTAL_DIR = __dirname;

const PORTAL_ASSETS = {
  '/guardian/styles.css': {
    file: path.join(PORTAL_DIR, 'styles.css'),
    contentType: 'text/css; charset=utf-8',
  },
  '/guardian/app.js': {
    file: path.join(PORTAL_DIR, 'app.js'),
    contentType: 'application/javascript; charset=utf-8',
  },
};

function setCorsHeaders(res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Authorization');
  res.setHeader('X-Content-Type-Options', 'nosniff');
}

function sendJson(res, status, data) {
  setCorsHeaders(res);
  const body = JSON.stringify(data);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function sendError(res, err) {
  const status = err && typeof err.status === 'number' ? err.status : 500;
  const message =
    status >= 500
      ? 'Internal Server Error'
      : err && err.message
        ? err.message
        : 'Bad Request';
  sendJson(res, status, { error: message });
}

function readJsonBody(req) {
  if (req.body !== undefined) {
    if (typeof req.body === 'string') {
      const trimmed = req.body.trim();
      if (!trimmed) return Promise.resolve({});
      try {
        const parsed = JSON.parse(trimmed);
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          return Promise.reject(new HttpError(400, 'JSON body must be an object'));
        }
        return Promise.resolve(parsed);
      } catch {
        return Promise.reject(new HttpError(400, 'Invalid JSON body'));
      }
    }
    if (Buffer.isBuffer(req.body)) {
      const trimmed = req.body.toString('utf8').trim();
      if (!trimmed) return Promise.resolve({});
      try {
        const parsed = JSON.parse(trimmed);
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          return Promise.reject(new HttpError(400, 'JSON body must be an object'));
        }
        return Promise.resolve(parsed);
      } catch {
        return Promise.reject(new HttpError(400, 'Invalid JSON body'));
      }
    }
    if (!req.body || typeof req.body !== 'object' || Array.isArray(req.body)) {
      return Promise.reject(new HttpError(400, 'JSON body must be an object'));
    }
    return Promise.resolve(req.body);
  }

  return new Promise((resolve, reject) => {
    const chunks = [];
    let totalBytes = 0;
    let settled = false;

    req.on('data', (chunk) => {
      if (settled) return;
      totalBytes += chunk.length;
      if (totalBytes > MAX_BODY_BYTES) {
        settled = true;
        reject(new HttpError(413, 'Request body too large'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });

    req.on('end', () => {
      if (settled) return;
      settled = true;
      const raw = Buffer.concat(chunks).toString('utf8').trim();
      if (!raw) {
        resolve({});
        return;
      }
      try {
        const parsed = JSON.parse(raw);
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
          reject(new HttpError(400, 'JSON body must be an object'));
          return;
        }
        resolve(parsed);
      } catch {
        reject(new HttpError(400, 'Invalid JSON body'));
      }
    });

    req.on('error', () => {
      if (settled) return;
      settled = true;
      reject(new HttpError(400, 'Failed to read request body'));
    });
  });
}

function serveFile(res, filePath, contentType, isHead) {
  fs.readFile(filePath, (err, content) => {
    if (err) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Not Found');
      return;
    }
    res.writeHead(200, {
      'Content-Type': contentType,
      'X-Content-Type-Options': 'nosniff',
      'Cache-Control': 'no-cache',
    });
    res.end(isHead ? undefined : content);
  });
}

/**
 * Handles `/api/guardian/*` and `/guardian*` requests.
 * Returns `true` if the request matched and was handled, `false` otherwise.
 */
async function handleGuardianRequest(req, res, store) {
  const parsedUrl = new URL(req.url || '/', 'http://localhost');
  const pathname = parsedUrl.pathname;

  if (pathname.startsWith('/api/guardian')) {
    setCorsHeaders(res);

    if (req.method === 'OPTIONS') {
      res.writeHead(204);
      res.end();
      return true;
    }

    try {
      if (req.method === 'GET' && pathname === '/api/guardian/health') {
        const health =
          typeof store.healthCheck === 'function'
            ? await store.healthCheck()
            : { ok: true, storage: 'file' };
        sendJson(res, 200, health);
        return true;
      }

      if (req.method === 'POST' && pathname === '/api/guardian/register') {
        const body = await readJsonBody(req);
        const result = await store.registerProfile(body);
        sendJson(res, 201, result);
        return true;
      }

      if (req.method === 'POST' && pathname === '/api/guardian/rotate') {
        const body = await readJsonBody(req);
        const result = await store.rotateProfile(body);
        sendJson(res, 200, result);
        return true;
      }

      if (req.method === 'POST' && pathname === '/api/guardian/status') {
        const body = await readJsonBody(req);
        const result = await store.updateStatus(body);
        sendJson(res, 200, result);
        return true;
      }

      if (req.method === 'POST' && pathname === '/api/guardian/request') {
        const body = await readJsonBody(req);
        const result = await store.createRequest(body);
        sendJson(res, 201, result);
        return true;
      }

      if (req.method === 'POST' && pathname === '/api/guardian/approve') {
        const body = await readJsonBody(req);
        const result = await store.approveOrDeny(body);
        sendJson(res, 200, result);
        return true;
      }

      if (req.method === 'POST' && pathname === '/api/guardian/ack') {
        const body = await readJsonBody(req);
        const result = await store.ackApprovals(body);
        sendJson(res, 200, result);
        return true;
      }

      if (req.method === 'POST' && pathname === '/api/guardian/verify') {
        const body = await readJsonBody(req);
        const result = await store.verifyCredential(body);
        sendJson(res, 200, result);
        return true;
      }

      const profileMatch = /^\/api\/guardian\/profile\/([^/]+)$/.exec(pathname);
      if (req.method === 'GET' && profileMatch) {
        let profileId;
        try {
          profileId = decodeURIComponent(profileMatch[1]);
        } catch {
          throw new HttpError(400, 'Malformed profileId');
        }
        const token = parsedUrl.searchParams.get('token') || '';
        const result = await store.getFriendProfile(profileId, token);
        sendJson(res, 200, result);
        return true;
      }

      const pollMatch = /^\/api\/guardian\/poll\/([^/]+)$/.exec(pathname);
      if (req.method === 'GET' && pollMatch) {
        let profileId;
        try {
          profileId = decodeURIComponent(pollMatch[1]);
        } catch {
          throw new HttpError(400, 'Malformed profileId');
        }
        const ackParam = parsedUrl.searchParams.get('ack') || '';
        const ackIds = ackParam
          ? ackParam
              .split(',')
              .map((s) => s.trim())
              .filter(Boolean)
          : [];
        const result = await store.pollApprovals(profileId, ackIds);
        sendJson(res, 200, result);
        return true;
      }

      if (req.method !== 'GET' && req.method !== 'POST') {
        res.setHeader('Allow', 'GET, POST, OPTIONS');
        sendJson(res, 405, { error: 'Method Not Allowed' });
        return true;
      }

      sendJson(res, 404, { error: 'Unknown guardian API endpoint' });
      return true;
    } catch (err) {
      sendError(res, err);
      return true;
    }
  }

  if (pathname === '/guardian' || pathname.startsWith('/guardian/')) {
    if (req.method !== 'GET' && req.method !== 'HEAD') {
      res.writeHead(405, { Allow: 'GET, HEAD' });
      res.end('Method Not Allowed');
      return true;
    }

    const isHead = req.method === 'HEAD';
    const asset = PORTAL_ASSETS[pathname];
    if (asset) {
      serveFile(res, asset.file, asset.contentType, isHead);
      return true;
    }

    // Reject path traversal or unexpected file extensions under /guardian/
    if (pathname.includes('..') || pathname.includes('\0') || pathname.includes('.')) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Not Found');
      return true;
    }

    serveFile(
      res,
      path.join(PORTAL_DIR, 'index.html'),
      'text/html; charset=utf-8',
      isHead
    );
    return true;
  }

  return false;
}

module.exports = {
  handleGuardianRequest,
};
