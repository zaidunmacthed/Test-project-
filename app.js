(() => {
  'use strict';

  const MAX_WARNINGS = 3;
  const STRICT_WARNING_MESSAGE = 'You are in Study Hours!!';
  const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;
  const RING_RADIUS = 114;
  const RING_CIRCUMFERENCE = 2 * Math.PI * RING_RADIUS;

  const elements = {
    authView: document.getElementById('authView'),
    googleLoginBtn: document.getElementById('googleLoginBtn'),
    loginTabBtn: document.getElementById('loginTabBtn'),
    registerTabBtn: document.getElementById('registerTabBtn'),
    authForm: document.getElementById('authForm'),
    authUsername: document.getElementById('authUsername'),
    authPassword: document.getElementById('authPassword'),
    authError: document.getElementById('authError'),
    authSubmitBtn: document.getElementById('authSubmitBtn'),
    appShell: document.getElementById('appShell'),
    userBadge: document.getElementById('userBadge'),
    logoutBtn: document.getElementById('logoutBtn'),
    statusPill: document.getElementById('statusPill'),
    fullscreenBtn: document.getElementById('fullscreenBtn'),
    closeAppBtn: document.getElementById('closeAppBtn'),
    taskInput: document.getElementById('taskInput'),
    ringProgress: document.getElementById('ringProgress'),
    timeDisplay: document.getElementById('timeDisplay'),
    timerSubtext: document.getElementById('timerSubtext'),
    startPauseBtn: document.getElementById('startPauseBtn'),
    resetBtn: document.getElementById('resetBtn'),
    warningCountText: document.getElementById('warningCountText'),
    pips: [
      document.getElementById('pip1'),
      document.getElementById('pip2'),
      document.getElementById('pip3'),
    ],
    presetBtns: Array.from(document.querySelectorAll('.preset-btn')),
    customHours: document.getElementById('customHours'),
    customMinutes: document.getElementById('customMinutes'),
    customSeconds: document.getElementById('customSeconds'),
    applyCustomBtn: document.getElementById('applyCustomBtn'),
    strictModeToggle: document.getElementById('strictModeToggle'),
    soundToggle: document.getElementById('soundToggle'),
    sessionsCompleted: document.getElementById('sessionsCompleted'),
    minutesStudied: document.getElementById('minutesStudied'),
    warningModal: document.getElementById('warningModal'),
    warningModalCard: document.getElementById('warningModalCard'),
    warningBadge: document.getElementById('warningBadge'),
    warningTitle: document.getElementById('warningTitle'),
    warningMessage: document.getElementById('warningMessage'),
    modalPips: [
      document.getElementById('modalPip1'),
      document.getElementById('modalPip2'),
      document.getElementById('modalPip3'),
    ],
    returnToStudyBtn: document.getElementById('returnToStudyBtn'),
    infoModal: document.getElementById('infoModal'),
    infoBadge: document.getElementById('infoBadge'),
    infoTitle: document.getElementById('infoTitle'),
    infoMessage: document.getElementById('infoMessage'),
    infoCloseBtn: document.getElementById('infoCloseBtn'),
    notesCountPill: document.getElementById('notesCountPill'),
    noteFileInput: document.getElementById('noteFileInput'),
    newQuickNoteBtn: document.getElementById('newQuickNoteBtn'),
    uploadNotesBtn: document.getElementById('uploadNotesBtn'),
    notesDropZone: document.getElementById('notesDropZone'),
    notesList: document.getElementById('notesList'),
    notesEmptyList: document.getElementById('notesEmptyList'),
    noteViewerPlaceholder: document.getElementById('noteViewerPlaceholder'),
    noteViewerActive: document.getElementById('noteViewerActive'),
    activeNoteBadge: document.getElementById('activeNoteBadge'),
    activeNoteName: document.getElementById('activeNoteName'),
    activeNoteMeta: document.getElementById('activeNoteMeta'),
    downloadNoteBtn: document.getElementById('downloadNoteBtn'),
    deleteNoteBtn: document.getElementById('deleteNoteBtn'),
    noteTextEditor: document.getElementById('noteTextEditor'),
    notePdfFrame: document.getElementById('notePdfFrame'),
    noteImageWrap: document.getElementById('noteImageWrap'),
    noteImagePreview: document.getElementById('noteImagePreview'),
    noteUnsupportedWrap: document.getElementById('noteUnsupportedWrap'),
  };

  const state = {
    authMode: 'login', // 'login' | 'register'
    googleEnabled: false,
    user: null,
    totalSeconds: 25 * 60,
    remainingSeconds: 25 * 60,
    status: 'idle', // 'idle' | 'running' | 'paused'
    warningsUsed: 0,
    endTimestampMs: null,
    tickIntervalId: null,
    stats: { sessionsCompleted: 0, totalFocusSeconds: 0 },
    audioCtx: null,
    notes: [],
    activeNoteId: null,
    noteSaveTimer: null,
  };

  async function apiRequest(url, options = {}) {
    const res = await fetch(url, {
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
      ...options,
    });
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(payload.error || `Request failed (${res.status})`);
      err.status = res.status;
      throw err;
    }
    return payload;
  }

  function showAuthError(message) {
    if (!message) {
      elements.authError.textContent = '';
      elements.authError.classList.add('hidden');
      return;
    }
    elements.authError.textContent = message;
    elements.authError.classList.remove('hidden');
  }

  function setAuthMode(mode) {
    state.authMode = mode;
    const isLogin = mode === 'login';
    elements.loginTabBtn.classList.toggle('active', isLogin);
    elements.registerTabBtn.classList.toggle('active', !isLogin);
    elements.loginTabBtn.setAttribute('aria-selected', String(isLogin));
    elements.registerTabBtn.setAttribute('aria-selected', String(!isLogin));
    elements.authSubmitBtn.textContent = isLogin ? 'Sign In' : 'Create Account';
    elements.authPassword.setAttribute(
      'autocomplete',
      isLogin ? 'current-password' : 'new-password'
    );
    showAuthError('');
  }

  function showAuthGate() {
    clearTimerInterval();
    state.user = null;
    state.status = 'idle';
    state.endTimestampMs = null;
    state.warningsUsed = 0;
    state.notes = [];
    state.activeNoteId = null;
    elements.appShell.classList.add('hidden');
    elements.authView.classList.remove('hidden');
    document.title = 'Sign In — StudyLock';
    elements.authUsername.focus();
  }

  async function enterAuthenticatedApp(user, stats) {
    state.user = user;
    state.stats = stats || { sessionsCompleted: 0, totalFocusSeconds: 0 };
    elements.userBadge.textContent = `@${user.username}`;
    elements.authView.classList.add('hidden');
    elements.appShell.classList.remove('hidden');
    elements.authPassword.value = '';
    showAuthError('');
    render();
    await loadNotesFromServer();
  }

  function isSessionActive() {
    return state.status === 'running' || state.status === 'paused';
  }

  function isStudyHoursLocked() {
    return Boolean(state.user) && elements.strictModeToggle.checked && isSessionActive();
  }

  function formatDuration(totalSec) {
    const safe = Math.max(0, Math.floor(totalSec));
    const hours = Math.floor(safe / 3600);
    const minutes = Math.floor((safe % 3600) / 60);
    const seconds = safe % 60;
    const mm = String(minutes).padStart(2, '0');
    const ss = String(seconds).padStart(2, '0');
    if (hours > 0) {
      return `${String(hours).padStart(2, '0')}:${mm}:${ss}`;
    }
    return `${mm}:${ss}`;
  }

  function formatFocusTime(totalSec) {
    const mins = Math.round(totalSec / 60);
    if (mins < 60) return `${mins}m`;
    const hrs = Math.floor(mins / 60);
    const rem = mins % 60;
    return rem === 0 ? `${hrs}h` : `${hrs}h ${rem}m`;
  }

  function playTone(type) {
    if (!elements.soundToggle.checked) return;
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;

    try {
      if (!state.audioCtx) {
        state.audioCtx = new AudioCtx();
      }
      if (state.audioCtx.state === 'suspended') {
        state.audioCtx.resume();
      }
      const ctx = state.audioCtx;
      const now = ctx.currentTime;

      if (type === 'warning') {
        [0, 0.16].forEach((offset) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = 'triangle';
          osc.frequency.setValueAtTime(520, now + offset);
          osc.frequency.exponentialRampToValueAtTime(340, now + offset + 0.12);
          gain.gain.setValueAtTime(0.16, now + offset);
          gain.gain.exponentialRampToValueAtTime(0.001, now + offset + 0.13);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(now + offset);
          osc.stop(now + offset + 0.14);
        });
      } else {
        [523.25, 659.25, 783.99].forEach((freq, idx) => {
          const offset = idx * 0.14;
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = 'sine';
          osc.frequency.setValueAtTime(freq, now + offset);
          gain.gain.setValueAtTime(0.14, now + offset);
          gain.gain.exponentialRampToValueAtTime(0.001, now + offset + 0.35);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(now + offset);
          osc.stop(now + offset + 0.36);
        });
      }
    } catch {
      // Ignore audio autoplay restrictions
    }
  }

  function renderRing() {
    elements.ringProgress.style.strokeDasharray = `${RING_CIRCUMFERENCE}`;
    const fraction =
      state.totalSeconds > 0 ? state.remainingSeconds / state.totalSeconds : 0;
    const offset = RING_CIRCUMFERENCE * (1 - Math.max(0, Math.min(1, fraction)));
    elements.ringProgress.style.strokeDashoffset = `${offset}`;
  }

  function renderWarnings() {
    elements.warningCountText.textContent = `${state.warningsUsed} / ${MAX_WARNINGS}`;
    elements.pips.forEach((pip, idx) => {
      pip.classList.toggle('used', idx < state.warningsUsed);
    });
    elements.modalPips.forEach((pip, idx) => {
      pip.classList.toggle('used', idx < state.warningsUsed);
    });
  }

  function renderControls() {
    const active = isSessionActive();
    const locked = isStudyHoursLocked();

    elements.appShell.classList.toggle('focus-active', state.status === 'running');

    if (state.status === 'running') {
      elements.statusPill.textContent = locked ? 'Study Hours Locked' : 'Focusing';
      elements.statusPill.className = 'status-pill active';
      elements.startPauseBtn.textContent = 'Pause';
      elements.timerSubtext.textContent = locked
        ? 'Focus lock active — 3 warnings protect this session'
        : 'Study session in progress';
    } else if (state.status === 'paused') {
      elements.statusPill.textContent = locked ? 'Paused (Locked)' : 'Paused';
      elements.statusPill.className = 'status-pill paused';
      elements.startPauseBtn.textContent = 'Resume Study';
      elements.timerSubtext.textContent = locked
        ? 'Timer paused — Study Hours lock still active'
        : 'Timer paused';
    } else {
      elements.statusPill.textContent = 'Ready';
      elements.statusPill.className = 'status-pill';
      elements.startPauseBtn.textContent = 'Start Study Hours';
      elements.timerSubtext.textContent = 'Set a timer & start studying';
    }

    elements.resetBtn.disabled = !active || locked;
    elements.resetBtn.title = locked
      ? 'Reset is disabled during Strict Study Hours'
      : 'Reset timer';

    elements.strictModeToggle.disabled = active;
    elements.applyCustomBtn.disabled = active;
    elements.customHours.disabled = active;
    elements.customMinutes.disabled = active;
    elements.customSeconds.disabled = active;
    elements.presetBtns.forEach((btn) => {
      btn.disabled = active;
    });
  }

  function renderStats() {
    elements.sessionsCompleted.textContent = String(state.stats.sessionsCompleted);
    elements.minutesStudied.textContent = formatFocusTime(state.stats.totalFocusSeconds);
  }

  function render() {
    const formatted = formatDuration(state.remainingSeconds);
    elements.timeDisplay.textContent = formatted;
    if (state.user) {
      document.title = isSessionActive()
        ? `${formatted} — StudyLock`
        : 'StudyLock — Focus Timer & Study Hours Guard';
    }

    renderRing();
    renderWarnings();
    renderControls();
    renderStats();
  }

  function clearTimerInterval() {
    if (state.tickIntervalId !== null) {
      clearInterval(state.tickIntervalId);
      state.tickIntervalId = null;
    }
  }

  function setDuration(seconds, activePresetMinutes = null) {
    if (isSessionActive()) return;
    const clamped = Math.max(1, Math.min(12 * 3600, Math.floor(seconds)));
    state.totalSeconds = clamped;
    state.remainingSeconds = clamped;
    state.warningsUsed = 0;

    const hrs = Math.floor(clamped / 3600);
    const mins = Math.floor((clamped % 3600) / 60);
    const secs = clamped % 60;
    elements.customHours.value = String(hrs);
    elements.customMinutes.value = String(mins);
    elements.customSeconds.value = String(secs);

    elements.presetBtns.forEach((btn) => {
      const btnMins = Number(btn.dataset.minutes);
      btn.classList.toggle('active', activePresetMinutes !== null && btnMins === activePresetMinutes);
    });

    render();
  }

  async function handleTimerComplete() {
    clearTimerInterval();
    state.status = 'idle';
    state.remainingSeconds = 0;
    state.endTimestampMs = null;
    state.warningsUsed = 0;

    try {
      const updated = await apiRequest('/api/stats/complete', {
        method: 'POST',
        body: JSON.stringify({ durationSeconds: state.totalSeconds }),
      });
      state.stats = updated;
    } catch {
      state.stats.sessionsCompleted += 1;
      state.stats.totalFocusSeconds += state.totalSeconds;
    }

    closeWarningModal();
    render();
    playTone('complete');

    const topic = elements.taskInput.value.trim();
    const msg = topic
      ? `Great work! You completed "${topic}" (${formatDuration(state.totalSeconds)}).`
      : `Great work! You completed your ${formatDuration(state.totalSeconds)} study session.`;
    openInfoModal('SESSION COMPLETE', 'Study Hours Finished!', msg, () => {
      state.remainingSeconds = state.totalSeconds;
      render();
    });
  }

  function tick() {
    if (state.status !== 'running' || state.endTimestampMs === null) return;
    const msLeft = state.endTimestampMs - Date.now();
    const secsLeft = Math.ceil(msLeft / 1000);
    if (secsLeft <= 0) {
      handleTimerComplete();
      return;
    }
    if (secsLeft !== state.remainingSeconds) {
      state.remainingSeconds = secsLeft;
      render();
    }
  }

  function startTimer() {
    if (state.remainingSeconds <= 0) {
      state.remainingSeconds = state.totalSeconds;
    }
    if (state.status === 'idle') {
      state.warningsUsed = 0;
    }
    state.status = 'running';
    state.endTimestampMs = Date.now() + state.remainingSeconds * 1000;
    clearTimerInterval();
    state.tickIntervalId = setInterval(tick, 250);
    render();
  }

  function pauseTimer() {
    if (state.status !== 'running') return;
    tick();
    clearTimerInterval();
    state.status = 'paused';
    state.endTimestampMs = null;
    render();
  }

  function resetTimer() {
    if (isStudyHoursLocked()) return;
    clearTimerInterval();
    state.status = 'idle';
    state.endTimestampMs = null;
    state.remainingSeconds = state.totalSeconds;
    state.warningsUsed = 0;
    render();
  }

  function triggerShake() {
    elements.warningModalCard.classList.remove('shake');
    void elements.warningModalCard.offsetWidth;
    elements.warningModalCard.classList.add('shake');
  }

  function showStrictWarning(warningNumber) {
    elements.warningTitle.textContent = STRICT_WARNING_MESSAGE;

    if (warningNumber === 1) {
      elements.warningBadge.textContent = 'STRICT WARNING 1 OF 3';
      elements.warningMessage.textContent =
        'Closing the app is restricted during Study Hours. 2 warnings remaining before exit is unlocked.';
    } else if (warningNumber === 2) {
      elements.warningBadge.textContent = 'STRICT WARNING 2 OF 3';
      elements.warningMessage.textContent =
        'Closing the app is still blocked! 1 warning remaining before exit is unlocked.';
    } else {
      elements.warningBadge.textContent = 'STRICT WARNING 3 OF 3 — FINAL';
      elements.warningMessage.textContent =
        'Final warning! One more close attempt will end your Study Hours session and allow exit.';
    }

    renderWarnings();
    elements.warningModal.classList.remove('hidden');
    triggerShake();
    playTone('warning');
    elements.returnToStudyBtn.focus();
  }

  function closeWarningModal() {
    elements.warningModal.classList.add('hidden');
  }

  let onInfoModalClose = null;

  function openInfoModal(badge, title, message, onClose = null) {
    elements.infoBadge.textContent = badge;
    elements.infoTitle.textContent = title;
    elements.infoMessage.textContent = message;
    onInfoModalClose = onClose;
    elements.infoModal.classList.remove('hidden');
    elements.infoCloseBtn.focus();
  }

  function closeInfoModal() {
    elements.infoModal.classList.add('hidden');
    if (typeof onInfoModalClose === 'function') {
      const cb = onInfoModalClose;
      onInfoModalClose = null;
      cb();
    }
  }

  function unlockAndExitSession() {
    clearTimerInterval();
    state.status = 'idle';
    state.endTimestampMs = null;
    state.remainingSeconds = state.totalSeconds;
    state.warningsUsed = 0;
    closeWarningModal();

    if (document.fullscreenElement && document.exitFullscreen) {
      document.exitFullscreen().catch(() => {});
    }

    render();
    window.close();

    openInfoModal(
      'STUDY HOURS UNLOCKED',
      'Session Closed',
      'All 3 strict warnings were triggered, so your study session has ended. If your browser kept this tab open, you can now close it safely.'
    );
  }

  function attemptCloseApp() {
    if (!isStudyHoursLocked()) {
      clearTimerInterval();
      state.status = 'idle';
      state.endTimestampMs = null;
      state.remainingSeconds = state.totalSeconds;
      state.warningsUsed = 0;
      render();
      window.close();
      openInfoModal(
        'APP READY TO CLOSE',
        'No Active Study Lock',
        'You are not in locked Study Hours. You may close this browser tab anytime.'
      );
      return;
    }

    if (state.warningsUsed < MAX_WARNINGS) {
      state.warningsUsed += 1;
      showStrictWarning(state.warningsUsed);
      return;
    }

    unlockAndExitSession();
  }

  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen?.().catch(() => {});
    } else {
      document.exitFullscreen?.().catch(() => {});
    }
  }

  // --- Auth Listeners ---
  elements.googleLoginBtn.addEventListener('click', () => {
    if (!state.googleEnabled) {
      showAuthError(
        'Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env (see .env.example) and restart server.py.'
      );
      return;
    }
    window.location.href = '/api/auth/google/login';
  });

  elements.loginTabBtn.addEventListener('click', () => setAuthMode('login'));
  elements.registerTabBtn.addEventListener('click', () => setAuthMode('register'));

  elements.authForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const username = elements.authUsername.value.trim();
    const password = elements.authPassword.value;
    if (username.length < 3) {
      showAuthError('Username must be at least 3 characters.');
      return;
    }
    if (password.length < 6) {
      showAuthError('Password must be at least 6 characters.');
      return;
    }

    showAuthError('');
    elements.authSubmitBtn.disabled = true;
    const endpoint =
      state.authMode === 'login' ? '/api/auth/login' : '/api/auth/register';

    try {
      const data = await apiRequest(endpoint, {
        method: 'POST',
        body: JSON.stringify({ username, password }),
      });
      await enterAuthenticatedApp(data.user, data.stats);
    } catch (err) {
      showAuthError(err.message);
    } finally {
      elements.authSubmitBtn.disabled = false;
    }
  });

  elements.logoutBtn.addEventListener('click', async () => {
    if (isStudyHoursLocked()) {
      attemptCloseApp();
      return;
    }
    try {
      await apiRequest('/api/auth/logout', { method: 'POST' });
    } catch {
      // Ignore logout network error
    }
    showAuthGate();
  });

  // --- Timer & Focus Listeners ---
  elements.startPauseBtn.addEventListener('click', () => {
    if (state.status === 'running') {
      pauseTimer();
    } else {
      startTimer();
    }
  });

  elements.resetBtn.addEventListener('click', resetTimer);

  elements.presetBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      const mins = Number(btn.dataset.minutes);
      if (mins > 0) {
        setDuration(mins * 60, mins);
      }
    });
  });

  elements.applyCustomBtn.addEventListener('click', () => {
    const hrs = Math.max(0, Math.min(12, Number(elements.customHours.value) || 0));
    const mins = Math.max(0, Math.min(59, Number(elements.customMinutes.value) || 0));
    const secs = Math.max(0, Math.min(59, Number(elements.customSeconds.value) || 0));
    const total = hrs * 3600 + mins * 60 + secs;
    if (total <= 0) {
      openInfoModal('INVALID TIMER', 'Set a Valid Duration', 'Please enter at least 1 second for your study timer.');
      return;
    }
    setDuration(total, null);
  });

  elements.closeAppBtn.addEventListener('click', attemptCloseApp);
  elements.returnToStudyBtn.addEventListener('click', closeWarningModal);
  elements.infoCloseBtn.addEventListener('click', closeInfoModal);
  elements.fullscreenBtn.addEventListener('click', toggleFullscreen);

  document.addEventListener('fullscreenchange', () => {
    elements.fullscreenBtn.textContent = document.fullscreenElement
      ? 'Exit Fullscreen'
      : 'Fullscreen';
  });

  document.addEventListener('keydown', (event) => {
    if (!state.user) return;
    if (event.key === 'Escape') {
      if (!elements.warningModal.classList.contains('hidden')) {
        closeWarningModal();
        return;
      }
      if (!elements.infoModal.classList.contains('hidden')) {
        closeInfoModal();
        return;
      }
      if (isStudyHoursLocked()) {
        event.preventDefault();
        attemptCloseApp();
      }
    }
  });

  window.addEventListener('beforeunload', (event) => {
    if (isStudyHoursLocked()) {
      event.preventDefault();
      event.returnValue = '';
    }
  });

  // --- Study Notes (Server SQLite Persistence per User) ---
  function classifyFile(file) {
    const name = (file.name || '').toLowerCase();
    const type = (file.type || '').toLowerCase();
    if (type === 'application/pdf' || name.endsWith('.pdf')) return 'pdf';
    if (
      type.startsWith('image/') ||
      /\.(png|jpe?g|webp|gif|svg|bmp)$/i.test(name)
    ) {
      return 'image';
    }
    if (
      type.startsWith('text/') ||
      type === 'application/json' ||
      /\.(txt|md|markdown|csv|json|log|py|js|ts|html|css)$/i.test(name)
    ) {
      return 'text';
    }
    return 'other';
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function noteBadgeLabel(note) {
    const ext = note.name.includes('.') ? note.name.split('.').pop().toUpperCase() : '';
    if (ext && ext.length <= 5) return ext;
    return note.kind.toUpperCase();
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result || '');
        const commaIdx = result.indexOf(',');
        resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
      };
      reader.onerror = () => reject(reader.error || new Error('Failed to read file'));
      reader.readAsDataURL(file);
    });
  }

  function renderNotesList() {
    const count = state.notes.length;
    elements.notesCountPill.textContent = count === 1 ? '1 file' : `${count} files`;

    Array.from(elements.notesList.querySelectorAll('.note-item')).forEach((el) => el.remove());
    elements.notesEmptyList.classList.toggle('hidden', count > 0);

    state.notes.forEach((note) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `note-item${note.id === state.activeNoteId ? ' active' : ''}`;
      btn.setAttribute('role', 'listitem');

      const top = document.createElement('div');
      top.className = 'note-item-top';

      const nameEl = document.createElement('span');
      nameEl.className = 'note-item-name';
      nameEl.textContent = note.name;

      const badgeEl = document.createElement('span');
      badgeEl.className = 'note-type-badge';
      badgeEl.textContent = noteBadgeLabel(note);

      top.appendChild(nameEl);
      top.appendChild(badgeEl);

      const metaEl = document.createElement('span');
      metaEl.className = 'note-item-meta';
      const dateStr = new Date(note.updatedAt).toLocaleDateString();
      metaEl.textContent = `${formatBytes(note.size)} • ${dateStr}`;

      btn.appendChild(top);
      btn.appendChild(metaEl);

      btn.addEventListener('click', () => selectNote(note.id));
      elements.notesList.appendChild(btn);
    });
  }

  function renderActiveNote() {
    const note = state.notes.find((n) => n.id === state.activeNoteId) || null;
    if (!note) {
      elements.noteViewerPlaceholder.classList.remove('hidden');
      elements.noteViewerActive.classList.add('hidden');
      elements.notePdfFrame.src = 'about:blank';
      elements.noteImagePreview.removeAttribute('src');
      return;
    }

    elements.noteViewerPlaceholder.classList.add('hidden');
    elements.noteViewerActive.classList.remove('hidden');
    elements.activeNoteBadge.textContent = noteBadgeLabel(note);
    elements.activeNoteName.textContent = note.name;
    elements.activeNoteMeta.textContent = `${formatBytes(note.size)}`;

    elements.noteTextEditor.classList.add('hidden');
    elements.notePdfFrame.classList.add('hidden');
    elements.noteImageWrap.classList.add('hidden');
    elements.noteUnsupportedWrap.classList.add('hidden');

    const contentUrl = `/api/notes/${encodeURIComponent(note.id)}/content`;

    if (note.kind === 'text') {
      elements.noteTextEditor.value = note.textContent || '';
      elements.noteTextEditor.classList.remove('hidden');
    } else if (note.kind === 'pdf') {
      elements.notePdfFrame.src = contentUrl;
      elements.notePdfFrame.classList.remove('hidden');
    } else if (note.kind === 'image') {
      elements.noteImagePreview.src = contentUrl;
      elements.noteImagePreview.alt = note.name;
      elements.noteImageWrap.classList.remove('hidden');
    } else {
      elements.noteUnsupportedWrap.classList.remove('hidden');
    }
  }

  function selectNote(id) {
    state.activeNoteId = id;
    renderNotesList();
    renderActiveNote();
  }

  async function handleUploadedFiles(fileList) {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;

    let lastAddedId = null;
    for (const file of files) {
      if (file.size > MAX_UPLOAD_BYTES) {
        openInfoModal(
          'FILE TOO LARGE',
          'Upload Limit Exceeded',
          `"${file.name}" exceeds the 15 MB per-file upload limit.`
        );
        continue;
      }

      const kind = classifyFile(file);
      const body = {
        name: file.name || 'Untitled Note',
        mimeType: file.type || 'text/plain',
        kind,
      };

      if (kind === 'text') {
        body.textContent = await file.text();
      } else {
        body.contentBase64 = await fileToBase64(file);
      }

      try {
        const res = await apiRequest('/api/notes', {
          method: 'POST',
          body: JSON.stringify(body),
        });
        state.notes.unshift(res.note);
        lastAddedId = res.note.id;
      } catch (err) {
        if (err.status === 401 && !isStudyHoursLocked()) {
          showAuthGate();
          return;
        }
        openInfoModal('UPLOAD FAILED', 'Could Not Save Note', err.message);
      }
    }

    if (lastAddedId) {
      selectNote(lastAddedId);
    } else {
      renderNotesList();
    }
  }

  async function createQuickNote() {
    const existingQuick = state.notes.filter((n) => n.name.startsWith('Quick Note ')).length;
    try {
      const res = await apiRequest('/api/notes', {
        method: 'POST',
        body: JSON.stringify({
          name: `Quick Note ${existingQuick + 1}.md`,
          mimeType: 'text/markdown',
          kind: 'text',
          textContent: '',
        }),
      });
      state.notes.unshift(res.note);
      selectNote(res.note.id);
      elements.noteTextEditor.focus();
    } catch (err) {
      if (err.status === 401 && !isStudyHoursLocked()) {
        showAuthGate();
        return;
      }
      openInfoModal('NOTE ERROR', 'Could Not Create Note', err.message);
    }
  }

  function downloadActiveNote() {
    const note = state.notes.find((n) => n.id === state.activeNoteId);
    if (!note) return;

    const link = document.createElement('a');
    link.download = note.name;
    if (note.kind === 'text') {
      const blob = new Blob([note.textContent || ''], { type: note.mimeType || 'text/plain' });
      const url = URL.createObjectURL(blob);
      link.href = url;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } else {
      link.href = `/api/notes/${encodeURIComponent(note.id)}/content`;
      document.body.appendChild(link);
      link.click();
      link.remove();
    }
  }

  async function deleteActiveNote() {
    if (!state.activeNoteId) return;
    const idToDelete = state.activeNoteId;
    try {
      await apiRequest(`/api/notes/${encodeURIComponent(idToDelete)}`, {
        method: 'DELETE',
      });
      state.notes = state.notes.filter((n) => n.id !== idToDelete);
      state.activeNoteId = state.notes.length > 0 ? state.notes[0].id : null;
      renderNotesList();
      renderActiveNote();
    } catch (err) {
      openInfoModal('DELETE FAILED', 'Could Not Delete Note', err.message);
    }
  }

  elements.uploadNotesBtn.addEventListener('click', () => {
    elements.noteFileInput.click();
  });

  elements.newQuickNoteBtn.addEventListener('click', createQuickNote);

  elements.noteFileInput.addEventListener('change', async (event) => {
    await handleUploadedFiles(event.target.files);
    elements.noteFileInput.value = '';
  });

  elements.notesDropZone.addEventListener('click', () => {
    elements.noteFileInput.click();
  });

  elements.notesDropZone.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      elements.noteFileInput.click();
    }
  });

  elements.notesDropZone.addEventListener('dragover', (event) => {
    event.preventDefault();
    elements.notesDropZone.classList.add('drag-over');
  });

  elements.notesDropZone.addEventListener('dragleave', () => {
    elements.notesDropZone.classList.remove('drag-over');
  });

  elements.notesDropZone.addEventListener('drop', async (event) => {
    event.preventDefault();
    elements.notesDropZone.classList.remove('drag-over');
    if (event.dataTransfer?.files?.length) {
      await handleUploadedFiles(event.dataTransfer.files);
    }
  });

  elements.noteTextEditor.addEventListener('input', () => {
    const note = state.notes.find((n) => n.id === state.activeNoteId);
    if (!note || note.kind !== 'text') return;
    note.textContent = elements.noteTextEditor.value;
    note.size = new Blob([note.textContent]).size;
    note.updatedAt = Date.now();
    elements.activeNoteMeta.textContent = `${formatBytes(note.size)}`;

    clearTimeout(state.noteSaveTimer);
    state.noteSaveTimer = setTimeout(async () => {
      try {
        await apiRequest(`/api/notes/${encodeURIComponent(note.id)}`, {
          method: 'PUT',
          body: JSON.stringify({ textContent: note.textContent }),
        });
        renderNotesList();
      } catch {
        // Ignore transient autosave error
      }
    }, 300);
  });

  elements.downloadNoteBtn.addEventListener('click', downloadActiveNote);
  elements.deleteNoteBtn.addEventListener('click', deleteActiveNote);

  async function loadNotesFromServer() {
    try {
      const data = await apiRequest('/api/notes');
      state.notes = data.notes || [];
      state.activeNoteId = state.notes.length > 0 ? state.notes[0].id : null;
    } catch {
      state.notes = [];
      state.activeNoteId = null;
    }
    renderNotesList();
    renderActiveNote();
  }

  async function bootstrapApp() {
    const params = new URLSearchParams(window.location.search);
    const oauthError = params.get('auth_error');
    if (oauthError) {
      window.history.replaceState({}, document.title, window.location.pathname);
    }

    try {
      const providers = await apiRequest('/api/auth/providers');
      state.googleEnabled = Boolean(providers.googleEnabled);
    } catch {
      state.googleEnabled = false;
    }

    try {
      const data = await apiRequest('/api/auth/me');
      await enterAuthenticatedApp(data.user, data.stats);
    } catch {
      showAuthGate();
      if (oauthError) {
        showAuthError(oauthError);
      }
    }
  }

  bootstrapApp();
})();
