(function () {
  'use strict';

  const ACTION_LABELS = {
    emergency_bypass: 'Emergency Bypass',
    uninstall_app: 'Uninstall / Remove Admin',
    install_app: 'New App Install',
  };

  const ACTION_PERMISSION_KEY = {
    emergency_bypass: 'allowEmergencyBypass',
    uninstall_app: 'allowUninstallApproval',
    install_app: 'allowAppInstallApproval',
  };

  const state = {
    profileId: null,
    token: null,
    profile: null,
    keyRevealed: false,
    pollTimer: null,
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function formatTime(ms) {
    if (!ms) return '—';
    try {
      return new Date(ms).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch {
      return '—';
    }
  }

  function formatRemaining(expiresAtMs) {
    const diffSec = Math.max(0, Math.round((expiresAtMs - Date.now()) / 1000));
    const mins = Math.floor(diffSec / 60);
    const secs = diffSec % 60;
    return mins > 0 ? `${mins}m ${secs}s left` : `${secs}s left`;
  }

  function parseRoute() {
    const path = window.location.pathname.replace(/\/+$/, '');
    const match = /^\/guardian\/([^/]+)$/.exec(path);
    const params = new URLSearchParams(window.location.search);
    return {
      profileId: match ? decodeURIComponent(match[1]) : null,
      token: params.get('token') || '',
    };
  }

  function showView(viewId) {
    ['info-view', 'loading-view', 'error-view', 'dashboard-view'].forEach((id) => {
      const node = document.getElementById(id);
      if (node) node.classList.toggle('hidden', id !== viewId);
    });
    const headerMeta = document.getElementById('header-meta');
    if (headerMeta) {
      headerMeta.classList.toggle('hidden', viewId !== 'dashboard-view');
    }
  }

  function showError(message) {
    const msgEl = document.getElementById('error-message');
    if (msgEl) msgEl.textContent = message;
    showView('error-view');
  }

  function showDirectFeedback(message, isError) {
    const box = document.getElementById('direct-action-feedback');
    if (!box) return;
    box.textContent = message;
    box.classList.toggle('is-error', Boolean(isError));
    box.classList.remove('hidden');
  }

  async function apiRequest(url, options) {
    const res = await fetch(url, options);
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    if (!res.ok) {
      const msg = (data && data.error) || `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return data;
  }

  async function sendDecision(payload) {
    return apiRequest('/api/guardian/approve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        profileId: state.profileId,
        token: state.token,
        ...payload,
      }),
    });
  }

  function renderIdentityAndStatus(profile) {
    const lock = profile.lockState || {};
    const perms = profile.permissions || {};

    document.getElementById('user-name').textContent = profile.userName || 'Momen User';
    document.getElementById('friend-name').textContent = profile.friendName || 'Friend';

    const protBadge = document.getElementById('protection-badge');
    protBadge.textContent = lock.enabled ? 'Protection Active' : 'Protection Paused';
    protBadge.className = lock.enabled ? 'pill pill-success' : 'pill pill-neutral';

    const lockBadge = document.getElementById('daily-lock-badge');
    if (perms.canViewMissedPrayers && lock.isLockedForDay) {
      lockBadge.textContent = 'Whole-Day Lock Active';
      lockBadge.className = 'pill pill-danger';
      lockBadge.classList.remove('hidden');
    } else {
      lockBadge.classList.add('hidden');
    }

    document.getElementById('metric-blocked-apps').textContent = String(
      lock.blockedAppsCount ?? 0
    );
    document.getElementById('metric-anti-uninstall').textContent = lock.antiUninstallLocked
      ? 'Locked'
      : 'Off';
    document.getElementById('metric-install-approval').textContent = lock.requireInstallApproval
      ? 'Required'
      : 'Off';

    document.getElementById('last-updated-text').textContent = lock.updatedAtMs
      ? `Synced ${formatTime(lock.updatedAtMs)}`
      : 'Not synced yet';

    const prayerContent = document.getElementById('missed-prayers-content');
    clearNode(prayerContent);

    if (!perms.canViewMissedPrayers) {
      prayerContent.appendChild(
        el('span', 'pill pill-neutral', 'Missed-prayer details kept private by user')
      );
      return;
    }

    const missed = Array.isArray(lock.missedPrayersToday) ? lock.missedPrayersToday : [];
    const missedCount =
      typeof lock.missedPrayersCount === 'number' ? lock.missedPrayersCount : missed.length;

    if (missed.length > 0) {
      prayerContent.appendChild(el('span', 'pill pill-danger', 'Missed today:'));
      missed.forEach((prayer) => {
        prayerContent.appendChild(el('span', 'pill pill-gold', prayer));
      });
    } else if (missedCount > 0) {
      prayerContent.appendChild(
        el('span', 'pill pill-danger', `${missedCount} missed prayer(s) today`)
      );
    } else if (lock.isLockedForDay) {
      prayerContent.appendChild(el('span', 'pill pill-danger', 'Daily lock active'));
    } else {
      prayerContent.appendChild(el('span', 'pill pill-success', 'No missed prayers today'));
    }
  }

  function renderSecretKey(profile) {
    const codeEl = document.getElementById('secret-key-display');
    const toggleBtn = document.getElementById('toggle-key-btn');
    const secretKey = profile.secretKey || '';

    if (state.keyRevealed) {
      codeEl.textContent = secretKey;
      toggleBtn.textContent = 'Hide Key';
    } else {
      codeEl.textContent = 'MP-••••-••••-••••';
      toggleBtn.textContent = 'Reveal Key';
    }
  }

  function renderActiveApprovals(profile) {
    const card = document.getElementById('active-approvals-card');
    const list = document.getElementById('active-approvals-list');
    clearNode(list);

    const active = Array.isArray(profile.activeApprovals) ? profile.activeApprovals : [];
    if (active.length === 0) {
      card.classList.add('hidden');
      return;
    }

    card.classList.remove('hidden');
    active.forEach((apr) => {
      const item = el('div', 'approval-item');
      const top = el('div', 'request-top');
      top.appendChild(el('h3', 'request-title', ACTION_LABELS[apr.action] || apr.action));
      top.appendChild(el('span', 'pill pill-success', formatRemaining(apr.expiresAtMs)));
      item.appendChild(top);

      if (apr.appName) {
        item.appendChild(el('p', 'request-meta', `App: ${apr.appName}`));
      }
      if (apr.approvalCode) {
        const codeWrap = el('div');
        codeWrap.appendChild(el('span', 'approval-code-badge', apr.approvalCode));
        item.appendChild(codeWrap);
      }
      list.appendChild(item);
    });
  }

  function renderPendingRequests(profile) {
    const list = document.getElementById('pending-requests-list');
    const countPill = document.getElementById('pending-count-pill');
    clearNode(list);

    const perms = profile.permissions || {};
    const requests = Array.isArray(profile.requests) ? profile.requests : [];
    const pending = requests.filter((r) => r.status === 'pending');

    countPill.textContent = `${pending.length} pending`;
    countPill.className = pending.length > 0 ? 'pill pill-gold' : 'pill pill-neutral';

    if (pending.length === 0) {
      list.appendChild(el('p', 'muted-copy', 'No pending approval requests right now.'));
      return;
    }

    pending.forEach((reqItem) => {
      const card = el('div', 'request-item');
      const top = el('div', 'request-top');
      top.appendChild(el('h3', 'request-title', ACTION_LABELS[reqItem.type] || reqItem.type));
      top.appendChild(el('span', 'pill pill-gold', formatTime(reqItem.createdAtMs)));
      card.appendChild(top);

      const details = [];
      if (reqItem.appName) details.push(`App: ${reqItem.appName}`);
      if (reqItem.durationMinutes) details.push(`Duration: ${reqItem.durationMinutes} min`);
      if (details.length > 0) {
        card.appendChild(el('p', 'request-meta', details.join(' · ')));
      }
      if (reqItem.reason) {
        card.appendChild(el('p', 'request-meta', `Reason: "${reqItem.reason}"`));
      }

      const permKey = ACTION_PERMISSION_KEY[reqItem.type];
      const allowed = Boolean(perms[permKey]);

      const actions = el('div', 'actions-row');
      const approveBtn = el('button', 'btn btn-primary', 'Approve');
      approveBtn.type = 'button';
      approveBtn.disabled = !allowed;
      if (!allowed) {
        approveBtn.title = `Disabled by ${profile.userName}`;
      }
      approveBtn.addEventListener('click', async () => {
        approveBtn.disabled = true;
        try {
          const result = await sendDecision({
            requestId: reqItem.id,
            decision: 'approve',
          });
          showDirectFeedback(
            `Approved ${ACTION_LABELS[reqItem.type] || reqItem.type}. Code: ${result.approvalCode}`,
            false
          );
          await loadProfile();
        } catch (err) {
          showDirectFeedback(err.message, true);
          approveBtn.disabled = !allowed;
        }
      });

      const denyBtn = el('button', 'btn btn-danger', 'Deny');
      denyBtn.type = 'button';
      denyBtn.addEventListener('click', async () => {
        denyBtn.disabled = true;
        try {
          await sendDecision({
            requestId: reqItem.id,
            decision: 'deny',
          });
          showDirectFeedback(
            `Denied ${ACTION_LABELS[reqItem.type] || reqItem.type} request.`,
            false
          );
          await loadProfile();
        } catch (err) {
          showDirectFeedback(err.message, true);
          denyBtn.disabled = false;
        }
      });

      actions.appendChild(approveBtn);
      actions.appendChild(denyBtn);
      if (!allowed) {
        actions.appendChild(el('span', 'pill pill-neutral', 'Approval not permitted'));
      }
      card.appendChild(actions);
      list.appendChild(card);
    });
  }

  function renderDirectControls(profile) {
    const grid = document.getElementById('direct-controls-grid');
    clearNode(grid);
    const perms = profile.permissions || {};

    let count = 0;

    if (perms.allowEmergencyBypass) {
      count += 1;
      const tile = el('div', 'control-tile');
      tile.appendChild(el('h3', '', 'Grant Emergency Bypass'));
      tile.appendChild(
        el('p', '', 'Temporarily pause app blocking when your friend genuinely needs access.')
      );

      const row = el('div', 'control-row');
      const select = el('select');
      [5, 15, 30, 60].forEach((mins) => {
        const opt = el('option', '', `${mins} minutes`);
        opt.value = String(mins);
        if (mins === 15) opt.selected = true;
        select.appendChild(opt);
      });

      const noteInput = el('input');
      noteInput.type = 'text';
      noteInput.placeholder = 'Optional app or note';

      const btn = el('button', 'btn btn-gold', 'Grant Bypass');
      btn.type = 'button';
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const result = await sendDecision({
            action: 'emergency_bypass',
            decision: 'approve',
            durationMinutes: Number(select.value),
            appName: noteInput.value.trim() || undefined,
          });
          showDirectFeedback(
            `Emergency bypass active for ${result.durationMinutes}m. Code: ${result.approvalCode}`,
            false
          );
          noteInput.value = '';
          await loadProfile();
        } catch (err) {
          showDirectFeedback(err.message, true);
        } finally {
          btn.disabled = false;
        }
      });

      row.appendChild(select);
      row.appendChild(noteInput);
      row.appendChild(btn);
      tile.appendChild(row);
      grid.appendChild(tile);
    }

    if (perms.allowAppInstallApproval) {
      count += 1;
      const tile = el('div', 'control-tile');
      tile.appendChild(el('h3', '', 'Approve New App Install'));
      tile.appendChild(
        el('p', '', 'Grant a temporary pass for installing a new app on the guarded device.')
      );

      const row = el('div', 'control-row');
      const appInput = el('input');
      appInput.type = 'text';
      appInput.placeholder = 'App name (optional)';

      const select = el('select');
      [10, 15, 30].forEach((mins) => {
        const opt = el('option', '', `${mins} minutes`);
        opt.value = String(mins);
        if (mins === 15) opt.selected = true;
        select.appendChild(opt);
      });

      const btn = el('button', 'btn btn-primary', 'Approve Install');
      btn.type = 'button';
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const result = await sendDecision({
            action: 'install_app',
            decision: 'approve',
            durationMinutes: Number(select.value),
            appName: appInput.value.trim() || undefined,
          });
          showDirectFeedback(
            `App install pass granted (${result.durationMinutes}m). Code: ${result.approvalCode}`,
            false
          );
          appInput.value = '';
          await loadProfile();
        } catch (err) {
          showDirectFeedback(err.message, true);
        } finally {
          btn.disabled = false;
        }
      });

      row.appendChild(appInput);
      row.appendChild(select);
      row.appendChild(btn);
      tile.appendChild(row);
      grid.appendChild(tile);
    }

    if (perms.allowUninstallApproval) {
      count += 1;
      const tile = el('div', 'control-tile');
      tile.appendChild(el('h3', '', 'Approve Uninstall / Remove Admin'));
      tile.appendChild(
        el(
          'p',
          '',
          'Issues a 10-minute one-time authorization to unlock anti-uninstall protection.'
        )
      );

      const row = el('div', 'control-row');
      const btn = el('button', 'btn btn-danger', 'Issue Uninstall Unlock');
      btn.type = 'button';
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const result = await sendDecision({
            action: 'uninstall_app',
            decision: 'approve',
            durationMinutes: 10,
          });
          showDirectFeedback(
            `Uninstall unlock issued (${result.durationMinutes}m). Code: ${result.approvalCode}`,
            false
          );
          await loadProfile();
        } catch (err) {
          showDirectFeedback(err.message, true);
        } finally {
          btn.disabled = false;
        }
      });

      row.appendChild(btn);
      tile.appendChild(row);
      grid.appendChild(tile);
    }

    if (count === 0) {
      grid.appendChild(
        el(
          'p',
          'muted-copy',
          'View & key-custody mode only: no remote approval controls were enabled by the user.'
        )
      );
    }
  }

  function renderHistory(profile) {
    const card = document.getElementById('history-card');
    const list = document.getElementById('history-list');
    clearNode(list);

    const resolved = (profile.requests || [])
      .filter((r) => r.status !== 'pending')
      .slice(0, 8);

    if (resolved.length === 0) {
      card.classList.add('hidden');
      return;
    }

    card.classList.remove('hidden');
    resolved.forEach((reqItem) => {
      const item = el('div', 'request-item');
      const top = el('div', 'request-top');
      top.appendChild(el('h3', 'request-title', ACTION_LABELS[reqItem.type] || reqItem.type));
      const badgeClass =
        reqItem.status === 'approved' ? 'pill pill-success' : 'pill pill-danger';
      top.appendChild(el('span', badgeClass, reqItem.status.toUpperCase()));
      item.appendChild(top);

      const parts = [formatTime(reqItem.resolvedAtMs || reqItem.createdAtMs)];
      if (reqItem.appName) parts.push(reqItem.appName);
      if (reqItem.approvalCode) parts.push(`Code: ${reqItem.approvalCode}`);
      item.appendChild(el('p', 'request-meta', parts.join(' · ')));
      list.appendChild(item);
    });
  }

  function renderDashboard(profile) {
    state.profile = profile;
    renderIdentityAndStatus(profile);
    renderSecretKey(profile);
    renderActiveApprovals(profile);
    renderPendingRequests(profile);
    renderDirectControls(profile);
    renderHistory(profile);
    showView('dashboard-view');
  }

  async function loadProfile() {
    if (!state.profileId || !state.token) return;
    try {
      const profile = await apiRequest(
        `/api/guardian/profile/${encodeURIComponent(state.profileId)}?token=${encodeURIComponent(state.token)}`
      );
      renderDashboard(profile);
    } catch (err) {
      showError(err.message);
    }
  }

  async function copySecretKey() {
    const feedback = document.getElementById('copy-feedback');
    const key = state.profile && state.profile.secretKey;
    if (!key) return;

    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(key);
      } else {
        const temp = document.createElement('textarea');
        temp.value = key;
        temp.style.position = 'fixed';
        temp.style.opacity = '0';
        document.body.appendChild(temp);
        temp.select();
        document.execCommand('copy');
        document.body.removeChild(temp);
      }
      feedback.textContent = 'Secret key copied to clipboard.';
    } catch {
      feedback.textContent = 'Could not copy automatically — reveal and copy manually.';
    }

    setTimeout(() => {
      if (feedback.textContent === 'Secret key copied to clipboard.') {
        feedback.textContent = '';
      }
    }, 3000);
  }

  function bindEvents() {
    document.getElementById('toggle-key-btn').addEventListener('click', () => {
      state.keyRevealed = !state.keyRevealed;
      if (state.profile) renderSecretKey(state.profile);
    });

    document.getElementById('copy-key-btn').addEventListener('click', copySecretKey);
    document.getElementById('refresh-btn').addEventListener('click', loadProfile);
    document.getElementById('retry-btn').addEventListener('click', () => {
      showView('loading-view');
      loadProfile();
    });

    const manualForm = document.getElementById('manual-open-form');
    manualForm.addEventListener('submit', (event) => {
      event.preventDefault();
      const pid = document.getElementById('manual-profile-id').value.trim();
      const tok = document.getElementById('manual-token').value.trim();
      if (!pid || !tok) return;
      window.location.href = `/guardian/${encodeURIComponent(pid)}?token=${encodeURIComponent(tok)}`;
    });
  }

  function init() {
    bindEvents();
    const { profileId, token } = parseRoute();

    if (!profileId) {
      showView('info-view');
      return;
    }

    if (!token) {
      showError('This Guardian link is missing its friend token. Ask your friend to re-share the full link.');
      return;
    }

    state.profileId = profileId;
    state.token = token;
    showView('loading-view');
    loadProfile();

    state.pollTimer = setInterval(() => {
      if (state.profileId && state.token && !document.hidden) {
        loadProfile();
      }
    }, 10000);
  }

  init();
})();
