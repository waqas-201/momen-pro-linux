'use strict';

const { createRequestHandler } = require('../server');

let cachedHandler = null;

function getHandler() {
  if (!cachedHandler) {
    cachedHandler = createRequestHandler().handler;
  }
  return cachedHandler;
}

module.exports = async function vercelHandler(req, res) {
  const handler = getHandler();
  return handler(req, res);
};
