/* global __dirname */
'use strict';

const http = require('http');
const fs = require('fs');
const path = require('path');
const { createStore } = require('./guardian-web/store');
const { createPostgresStore } = require('./guardian-web/pg-store');
const { handleGuardianRequest } = require('./guardian-web/router');

const DEFAULT_PORT = 8081;
const DEFAULT_DIST_DIR = path.join(__dirname, 'dist');
const DEFAULT_STORE_PATH = path.join(__dirname, 'guardian-web', 'data', 'store.json');

const MIME_TYPES = {
  '.html': 'text/html',
  '.js': 'application/javascript',
  '.css': 'text/css',
  '.json': 'application/json',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
  '.woff': 'font/woff',
  '.ttf': 'font/ttf',
};

/**
 * Resolves a request path to a file inside distDir, or null if the path would
 * escape the served directory. `path.join` alone is not enough: a URL such as
 * `/../../etc/passwd` is normalised by the join and lands outside distDir.
 */
function resolveInsideDist(reqPath, distDir = DEFAULT_DIST_DIR) {
  let decoded;
  try {
    decoded = decodeURIComponent(reqPath);
  } catch {
    // Malformed percent-encoding: treat as not found rather than crashing.
    return null;
  }
  // A NUL byte truncates the path in some syscalls; refuse it and any '..' segment outright.
  if (decoded.includes('\0') || decoded.split(/[\\/]/).includes('..')) return null;

  const candidate = path.resolve(distDir, '.' + path.posix.normalize(decoded));
  const root = path.resolve(distDir) + path.sep;
  if (candidate !== path.resolve(distDir) && !candidate.startsWith(root)) {
    return null;
  }
  return candidate;
}

function createConfiguredStore(options = {}) {
  if (options.store) {
    return options.store;
  }
  const dbUrl =
    options.databaseUrl || process.env.DATABASE_URL || process.env.POSTGRES_URL || '';
  if (dbUrl && !options.storePath) {
    return createPostgresStore(dbUrl);
  }
  const storePath =
    options.storePath || process.env.GUARDIAN_STORE_PATH || DEFAULT_STORE_PATH;
  return createStore(storePath);
}

function createRequestHandler(options = {}) {
  const distDir = options.distDir || DEFAULT_DIST_DIR;
  const store = createConfiguredStore(options);

  async function handler(req, res) {
    try {
      const handled = await handleGuardianRequest(req, res, store);
      if (handled) return;
    } catch {
      if (!res.headersSent) {
        res.writeHead(500, { 'Content-Type': 'application/json; charset=utf-8' });
        res.end(JSON.stringify({ error: 'Internal Server Error' }));
      }
      return;
    }

    if (req.method !== 'GET' && req.method !== 'HEAD') {
      res.writeHead(405, { Allow: 'GET, HEAD' });
      res.end('Method Not Allowed');
      return;
    }

    const reqPath = (req.url || '/').split('?')[0].split('#')[0] || '/';
    const resolved = resolveInsideDist(reqPath === '/' ? '/index.html' : reqPath, distDir);

    if (!resolved) {
      res.writeHead(400);
      res.end('Bad Request');
      return;
    }

    let filePath = resolved;

    // If path doesn't exist, fall back to index.html (SPA routing)
    if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      filePath = path.join(distDir, 'index.html');
    }

    if (!fs.existsSync(filePath)) {
      if (reqPath === '/') {
        res.writeHead(302, { Location: '/guardian' });
        res.end();
        return;
      }
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Not Found');
      return;
    }

    const ext = path.extname(filePath).toLowerCase();
    const contentType = MIME_TYPES[ext] || 'application/octet-stream';

    fs.readFile(filePath, (err, content) => {
      if (err) {
        res.writeHead(500);
        res.end('Error loading ' + reqPath);
        return;
      }
      res.writeHead(200, {
        'Content-Type': contentType,
        'X-Content-Type-Options': 'nosniff',
        'Access-Control-Allow-Origin': '*',
      });
      res.end(req.method === 'HEAD' ? undefined : content);
    });
  }

  return { handler, store };
}

function createServerApp(options = {}) {
  const { handler, store } = createRequestHandler(options);
  const server = http.createServer(handler);
  return { server, store };
}

if (require.main === module) {
  const port = process.env.PORT ? Number(process.env.PORT) : DEFAULT_PORT;
  const host = process.env.HOST || '127.0.0.1';
  const { server } = createServerApp();
  server.listen(port, host, () => {
    console.log(`Server running at http://${host}:${port}`);
  });
}

module.exports = {
  createServerApp,
  createRequestHandler,
  resolveInsideDist,
};
