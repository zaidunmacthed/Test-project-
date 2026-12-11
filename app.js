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
    identifierField: document.getElementById('identifierField'),
    identifierLabel: document.getElementById('identifierLabel'),
    emailField: document.getElementById('emailField'),
    usernameField: document.getElementById('usernameField'),
    authIdentifier: document.getElementById('authIdentifier'),
    authEmail: document.getElementById('authEmail'),
    authUsername: document.getElementById('authUsername'),
    authPassword: document.getElementById('authPassword'),
    authHint: document.getElementById('authHint'),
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
    startBreakBtn: document.getElementById('startBreakBtn'),
    sessionModeBadge: document.getElementById('sessionModeBadge'),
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
    togglePreviewBtn: document.getElementById('togglePreviewBtn'),
    noteTextEditor: document.getElementById('noteTextEditor'),
    noteMarkdownPreview: document.getElementById('noteMarkdownPreview'),
    notePdfFrame: document.getElementById('notePdfFrame'),
    noteImageWrap: document.getElementById('noteImageWrap'),
    noteImagePreview: document.getElementById('noteImagePreview'),
    noteUnsupportedWrap: document.getElementById('noteUnsupportedWrap'),
    ambientStatus: document.getElementById('ambientStatus'),
    ambientVolume: document.getElementById('ambientVolume'),
    soundChips: Array.from(document.querySelectorAll('.sound-chip')),
    todoForm: document.getElementById('todoForm'),
    todoInput: document.getElementById('todoInput'),
    todoList: document.getElementById('todoList'),
    todoEmpty: document.getElementById('todoEmpty'),
    todoSummary: document.getElementById('todoSummary'),
    clearDoneTodosBtn: document.getElementById('clearDoneTodosBtn'),
    dailyGoalBar: document.getElementById('dailyGoalBar'),
    dailyGoalText: document.getElementById('dailyGoalText'),
    dailyGoalInput: document.getElementById('dailyGoalInput'),
    autoBreakToggle: document.getElementById('autoBreakToggle'),
    focusIntegrityText: document.getElementById('focusIntegrityText'),
    tabSwitchText: document.getElementById('tabSwitchText'),
  };

  const state = {
    authMode: 'login', // 'login' | 'register'
    googleEnabled: false,
    providersError: null,
    user: null,
    sessionMode: 'study', // 'study' | 'break'
    savedStudySeconds: 25 * 60,
    totalSeconds: 25 * 60,
    remainingSeconds: 25 * 60,
    status: 'idle', // 'idle' | 'running' | 'paused'
    warningsUsed: 0,
    endTimestampMs: null,
    tickIntervalId: null,
    stats: { sessionsCompleted: 0, totalFocusSeconds: 0 },
    audioCtx: null,
    ambientType: 'off',
    ambientNodes: null,
    ambientGain: null,
    todos: [],
    dailyGoalMinutes: 120,
    dailyStudiedMinutes: 0,
    tabSwitches: 0,
    historyLocked: false,
    wasFullscreenLocked: false,
    lastGuardTriggerMs: 0,
    notePreviewMode: false,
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

  function showAuthHint(message) {
    if (!message) {
      elements.authHint.textContent = '';
      elements.authHint.classList.add('hidden');
      return;
    }
    elements.authHint.textContent = message;
    elements.authHint.classList.remove('hidden');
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
    elements.identifierField.classList.toggle('hidden', !isLogin);
    elements.emailField.classList.toggle('hidden', isLogin);
    elements.usernameField.classList.toggle('hidden', isLogin);
    elements.identifierLabel.textContent = 'Gmail or Username';
    elements.authIdentifier.placeholder = 'you@gmail.com or username';
    elements.authSubmitBtn.textContent = isLogin ? 'Sign In' : 'Create Account';
    elements.authPassword.setAttribute(
      'autocomplete',
      isLogin ? 'current-password' : 'new-password'
    );
    showAuthHint('');
    showAuthError('');
  }

  function showAuthGate() {
    clearTimerInterval();
    stopAmbientSound();
    clearActiveLockState();
    state.user = null;
    state.historyLocked = false;
    state.wasFullscreenLocked = false;
    state.sessionMode = 'study';
    state.status = 'idle';
    state.endTimestampMs = null;
    state.warningsUsed = 0;
    state.notes = [];
    state.activeNoteId = null;
    elements.appShell.classList.add('hidden');
    elements.authView.classList.remove('hidden');
    document.title = 'Sign In — StudyLock';
    if (state.authMode === 'login') {
      elements.authIdentifier.focus();
    } else {
      elements.authEmail.focus();
    }
  }

  async function enterAuthenticatedApp(user, stats) {
    state.user = user;
    state.stats = stats || { sessionsCompleted: 0, totalFocusSeconds: 0 };
    elements.userBadge.textContent = user.email ? user.email : `@${user.username}`;
    elements.authView.classList.add('hidden');
    elements.appShell.classList.remove('hidden');
    elements.authPassword.value = '';
    showAuthError('');
    loadUserLabState();
    render();
    restoreActiveLockState();
    await loadNotesFromServer();
  }

  function isSessionActive() {
    return state.status === 'running' || state.status === 'paused';
  }

  function isStudyHoursLocked() {
    return (
      Boolean(state.user) &&
      state.sessionMode === 'study' &&
      elements.strictModeToggle.checked &&
      isSessionActive()
    );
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
    elements.sessionModeBadge.textContent =
      state.sessionMode === 'break' ? 'BREAK PROTOCOL' : 'STUDY PROTOCOL';
    elements.startBreakBtn.textContent =
      state.sessionMode === 'break' ? 'Study Mode' : '5m Break';
    elements.startBreakBtn.disabled = active && state.sessionMode === 'study';

    if (state.status === 'running') {
      if (state.sessionMode === 'break') {
        elements.statusPill.textContent = 'Recharge Break';
        elements.statusPill.className = 'status-pill paused';
        elements.startPauseBtn.textContent = 'Pause Break';
        elements.timerSubtext.textContent = 'Unlocked recharge break in progress';
      } else {
        elements.statusPill.textContent = locked ? 'Study Hours Locked' : 'Focusing';
        elements.statusPill.className = 'status-pill active';
        elements.startPauseBtn.textContent = 'Pause';
        elements.timerSubtext.textContent = locked
          ? 'Focus lock active — 3 warnings protect this session'
          : 'Study session in progress';
      }
    } else if (state.status === 'paused') {
      elements.statusPill.textContent = locked ? 'Paused (Locked)' : 'Paused';
      elements.statusPill.className = 'status-pill paused';
      elements.startPauseBtn.textContent =
        state.sessionMode === 'break' ? 'Resume Break' : 'Resume Study';
      elements.timerSubtext.textContent = locked
        ? 'Timer paused — Study Hours lock still active'
        : 'Timer paused';
    } else {
      elements.statusPill.textContent = state.sessionMode === 'break' ? 'Break Ready' : 'Ready';
      elements.statusPill.className = 'status-pill';
      elements.startPauseBtn.textContent =
        state.sessionMode === 'break' ? 'Start 5m Break' : 'Start Study Hours';
      elements.timerSubtext.textContent =
        state.sessionMode === 'break'
          ? 'Recharge break ready (unlocked)'
          : 'Set a timer & start studying';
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
    state.sessionMode = 'study';
    const clamped = Math.max(1, Math.min(12 * 3600, Math.floor(seconds)));
    state.savedStudySeconds = clamped;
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
    state.historyLocked = false;
    state.wasFullscreenLocked = false;
    clearActiveLockState();

    closeWarningModal();
    playTone('complete');

    if (state.sessionMode === 'break') {
      state.sessionMode = 'study';
      state.totalSeconds = state.savedStudySeconds;
      state.remainingSeconds = state.savedStudySeconds;
      render();
      openInfoModal(
        'BREAK COMPLETE',
        'Recharge Complete',
        'Break finished! Your study timer is ready for the next Study Hours session.'
      );
      return;
    }

    const completedSeconds = state.totalSeconds;
    try {
      const updated = await apiRequest('/api/stats/complete', {
        method: 'POST',
        body: JSON.stringify({ durationSeconds: completedSeconds }),
      });
      state.stats = updated;
    } catch {
      state.stats.sessionsCompleted += 1;
      state.stats.totalFocusSeconds += completedSeconds;
    }

    addDailyMinutes(Math.max(1, Math.round(completedSeconds / 60)));
    render();

    const topic = elements.taskInput.value.trim();
    const offerBreak = elements.autoBreakToggle.checked;
    const msg = topic
      ? `Great work! You completed "${topic}" (${formatDuration(completedSeconds)}).`
      : `Great work! You completed your ${formatDuration(completedSeconds)} study session.`;
    openInfoModal(
      'SESSION COMPLETE',
      'Study Hours Finished!',
      offerBreak ? `${msg} Ready for a 5-minute recharge break?` : msg,
      () => {
        if (offerBreak) {
          switchToBreakMode();
        } else {
          state.remainingSeconds = state.totalSeconds;
          render();
        }
      }
    );
  }

  function switchToBreakMode() {
    if (isSessionActive() && state.sessionMode === 'study') return;
    clearTimerInterval();
    state.status = 'idle';
    state.endTimestampMs = null;
    state.warningsUsed = 0;
    if (state.sessionMode === 'study') {
      state.sessionMode = 'break';
      state.totalSeconds = 5 * 60;
      state.remainingSeconds = 5 * 60;
    } else {
      state.sessionMode = 'study';
      state.totalSeconds = state.savedStudySeconds;
      state.remainingSeconds = state.savedStudySeconds;
    }
    render();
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
      if (state.sessionMode === 'study') {
        state.tabSwitches = 0;
        renderTelemetry();
      }
    }
    state.status = 'running';
    state.endTimestampMs = Date.now() + state.remainingSeconds * 1000;
    clearTimerInterval();
    state.tickIntervalId = setInterval(tick, 250);
    if (isStudyHoursLocked()) {
      armExitGuards(true);
      persistActiveLockState();
    }
    render();
  }

  function pauseTimer() {
    if (state.status !== 'running') return;
    tick();
    clearTimerInterval();
    state.status = 'paused';
    state.endTimestampMs = null;
    persistActiveLockState();
    render();
  }

  function resetTimer() {
    if (isStudyHoursLocked()) return;
    clearTimerInterval();
    state.status = 'idle';
    state.endTimestampMs = null;
    state.remainingSeconds = state.totalSeconds;
    state.warningsUsed = 0;
    state.historyLocked = false;
    state.wasFullscreenLocked = false;
    clearActiveLockState();
    render();
  }

  function clearActiveLockState() {
    if (!state.user) return;
    try {
      localStorage.removeItem(userStorageKey('active_lock'));
    } catch {
      // Ignore storage errors
    }
  }

  function persistActiveLockState() {
    if (!state.user) return;
    if (!isStudyHoursLocked()) {
      clearActiveLockState();
      return;
    }
    try {
      localStorage.setItem(
        userStorageKey('active_lock'),
        JSON.stringify({
          status: state.status,
          totalSeconds: state.totalSeconds,
          remainingSeconds: state.remainingSeconds,
          endTimestampMs: state.endTimestampMs,
          warningsUsed: state.warningsUsed,
          taskText: elements.taskInput.value,
        })
      );
    } catch {
      // Ignore storage errors
    }
  }

  function installHistoryTrap() {
    if (!isStudyHoursLocked() || state.historyLocked) return;
    try {
      const url = window.location.href;
      window.history.pushState({ studylockRole: 'back' }, '', url);
      window.history.pushState({ studylockRole: 'active' }, '', url);
      window.history.pushState({ studylockRole: 'forward' }, '', url);
      state.historyLocked = true;
      window.history.back();
    } catch {
      // Ignore history restrictions
    }
  }

  function armExitGuards(requestFullscreen = false) {
    if (!isStudyHoursLocked()) return;
    installHistoryTrap();
    if (requestFullscreen && !document.fullscreenElement) {
      document.documentElement.requestFullscreen?.()
        .then(() => {
          state.wasFullscreenLocked = true;
        })
        .catch(() => { });
    }
  }

  function restoreActiveLockState() {
    if (!state.user) return;
    let saved = null;
    try {
      saved = JSON.parse(localStorage.getItem(userStorageKey('active_lock')) || 'null');
    } catch {
      saved = null;
    }
    if (!saved || (saved.status !== 'running' && saved.status !== 'paused')) return;

    let remaining = Math.max(0, Number(saved.remainingSeconds) || 0);
    let endTs = saved.endTimestampMs ? Number(saved.endTimestampMs) : null;
    if (saved.status === 'running' && endTs) {
      remaining = Math.ceil((endTs - Date.now()) / 1000);
      if (remaining <= 0) {
        clearActiveLockState();
        return;
      }
    }

    state.sessionMode = 'study';
    elements.strictModeToggle.checked = true;
    state.totalSeconds = Math.max(1, Number(saved.totalSeconds) || remaining || 1500);
    state.savedStudySeconds = state.totalSeconds;
    state.remainingSeconds = Math.max(1, remaining);
    state.status = saved.status;
    state.endTimestampMs = saved.status === 'running' ? endTs : null;
    state.warningsUsed = Math.max(0, Math.min(MAX_WARNINGS, Number(saved.warningsUsed) || 0));
    if (typeof saved.taskText === 'string' && saved.taskText) {
      elements.taskInput.value = saved.taskText;
    }

    clearTimerInterval();
    if (state.status === 'running') {
      state.tickIntervalId = setInterval(tick, 250);
    }
    armExitGuards(false);
    render();
    attemptRestrictedExit('reload');
  }

  function triggerShake() {
    elements.warningModalCard.classList.remove('shake');
    void elements.warningModalCard.offsetWidth;
    elements.warningModalCard.classList.add('shake');
  }

  const WARNING_CONTEXT_LABELS = {
    tab: 'Leaving the StudyLock tab is restricted during Study Hours.',
    back: 'Navigating back with browser Back is blocked during Study Hours.',
    forward: 'Navigating forward with browser Forward is blocked during Study Hours.',
    fullscreen: 'Exiting Study Fullscreen is restricted during Study Hours.',
    reload: 'Reloading the page does not clear Study Hours.',
    shortcut: 'Navigation and refresh shortcuts are restricted during Study Hours.',
    button: 'Closing or signing out is restricted during Study Hours.',
  };

  function showStrictWarning(warningNumber, source = 'button') {
    const context = WARNING_CONTEXT_LABELS[source] || WARNING_CONTEXT_LABELS.button;
    elements.warningTitle.textContent = STRICT_WARNING_MESSAGE;

    if (warningNumber === 1) {
      elements.warningBadge.textContent = 'STRICT WARNING 1 OF 3';
      elements.warningMessage.textContent =
        `${context} 2 warnings remaining before exit is unlocked.`;
    } else if (warningNumber === 2) {
      elements.warningBadge.textContent = 'STRICT WARNING 2 OF 3';
      elements.warningMessage.textContent =
        `${context} 1 warning remaining before exit is unlocked.`;
    } else {
      elements.warningBadge.textContent = 'STRICT WARNING 3 OF 3 — FINAL';
      elements.warningMessage.textContent =
        `Final warning! ${context} One more leave attempt will end your Study Hours session and allow exit.`;
    }

    renderWarnings();
    persistActiveLockState();
    document.title = `⚠️ ${STRICT_WARNING_MESSAGE}`;
    elements.warningModal.classList.remove('hidden');
    triggerShake();
    playTone('warning');
    elements.returnToStudyBtn.focus();
  }

  function closeWarningModal() {
    elements.warningModal.classList.add('hidden');
    render();
    if (isStudyHoursLocked() && !document.fullscreenElement) {
      document.documentElement.requestFullscreen?.()
        .then(() => {
          state.wasFullscreenLocked = true;
        })
        .catch(() => { });
    }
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
    state.historyLocked = false;
    state.wasFullscreenLocked = false;
    clearActiveLockState();
    closeWarningModal();

    if (document.fullscreenElement && document.exitFullscreen) {
      document.exitFullscreen().catch(() => { });
    }

    render();
    window.close();

    openInfoModal(
      'STUDY HOURS UNLOCKED',
      'Session Closed',
      'All 3 strict warnings were triggered, so your study session has ended. If your browser kept this tab open, you can now close it safely.'
    );
  }

  function attemptRestrictedExit(source = 'button') {
    const now = Date.now();
    if (now - state.lastGuardTriggerMs < 300) return;
    state.lastGuardTriggerMs = now;
    attemptCloseApp(source);
  }

  function attemptCloseApp(source = 'button') {
    if (!isStudyHoursLocked()) {
      clearTimerInterval();
      state.status = 'idle';
      state.endTimestampMs = null;
      state.remainingSeconds = state.totalSeconds;
      state.warningsUsed = 0;
      clearActiveLockState();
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
      showStrictWarning(state.warningsUsed, source);
      return;
    }

    unlockAndExitSession();
  }

  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen?.().catch(() => { });
    } else {
      document.exitFullscreen?.().catch(() => { });
    }
  }

  // --- Auth Listeners ---
  elements.googleLoginBtn.addEventListener('click', () => {
    showAuthHint('');
    if (state.providersError) {
      showAuthError(state.providersError);
      return;
    }
    if (!state.googleEnabled) {
      showAuthError(
        'Google OAuth is not configured on this server. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in your hosting Environment Variables (or .env locally) and restart/redeploy.'
      );
      return;
    }
    window.location.href = '/api/auth/google/login';
  });

  elements.loginTabBtn.addEventListener('click', () => setAuthMode('login'));
  elements.registerTabBtn.addEventListener('click', () => setAuthMode('register'));

  elements.authForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const password = elements.authPassword.value;
    let payload;
    let endpoint;

    if (state.authMode === 'login') {
      const identifier = elements.authIdentifier.value.trim();
      if (!identifier) {
        showAuthError('Please enter your Gmail/email or username.');
        return;
      }
      if (password.length < 6) {
        showAuthError('Password must be at least 6 characters.');
        return;
      }
      endpoint = '/api/auth/login';
      payload = { identifier, password };
    } else {
      const email = elements.authEmail.value.trim();
      const username = elements.authUsername.value.trim();
      if (!email && !username) {
        showAuthError('Please enter your Gmail/email address.');
        return;
      }
      if (username && username.length < 3) {
        showAuthError('Username must be at least 3 characters.');
        return;
      }
      if (password.length < 6) {
        showAuthError('Password must be at least 6 characters.');
        return;
      }
      endpoint = '/api/auth/register';
      payload = { email, username, password };
    }

    showAuthError('');
    elements.authSubmitBtn.disabled = true;

    try {
      const data = await apiRequest(endpoint, {
        method: 'POST',
        body: JSON.stringify(payload),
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
      attemptRestrictedExit('button');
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

  elements.closeAppBtn.addEventListener('click', () => attemptRestrictedExit('button'));
  elements.returnToStudyBtn.addEventListener('click', closeWarningModal);
  elements.infoCloseBtn.addEventListener('click', closeInfoModal);
  elements.fullscreenBtn.addEventListener('click', toggleFullscreen);

  document.addEventListener('fullscreenchange', () => {
    const isFs = Boolean(document.fullscreenElement);
    elements.fullscreenBtn.textContent = isFs ? 'Exit Fullscreen' : 'Fullscreen';
    if (isFs && isStudyHoursLocked()) {
      state.wasFullscreenLocked = true;
      return;
    }
    if (!isFs && state.wasFullscreenLocked) {
      state.wasFullscreenLocked = false;
      if (isStudyHoursLocked()) {
        attemptRestrictedExit('fullscreen');
      }
    }
  });

  document.addEventListener('pointerdown', () => {
    if (isStudyHoursLocked() && !state.historyLocked) {
      installHistoryTrap();
    }
  });

  document.addEventListener('keydown', (event) => {
    if (!state.user) return;
    const keyLower = (event.key || '').toLowerCase();
    const isReloadOrCloseShortcut =
      event.key === 'F5' ||
      ((event.ctrlKey || event.metaKey) && (keyLower === 'r' || keyLower === 'w')) ||
      (event.altKey && (event.key === 'ArrowLeft' || event.key === 'ArrowRight'));

    if (isStudyHoursLocked() && isReloadOrCloseShortcut) {
      event.preventDefault();
      attemptRestrictedExit(
        event.key === 'ArrowLeft' ? 'back' : event.key === 'ArrowRight' ? 'forward' : 'shortcut'
      );
      return;
    }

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
        attemptRestrictedExit('shortcut');
      }
    }
  });

  window.addEventListener('popstate', (event) => {
    if (!isStudyHoursLocked()) {
      state.historyLocked = false;
      return;
    }
    const role = event.state && event.state.studylockRole;
    if (role === 'active') {
      return;
    }
    if (role === 'back') {
      try {
        window.history.forward();
      } catch {
        // Ignore
      }
      attemptRestrictedExit('back');
      return;
    }
    if (role === 'forward') {
      try {
        window.history.back();
      } catch {
        // Ignore
      }
      attemptRestrictedExit('forward');
      return;
    }
    state.historyLocked = false;
    installHistoryTrap();
    attemptRestrictedExit('back');
  });

  window.addEventListener('beforeunload', (event) => {
    if (isStudyHoursLocked()) {
      persistActiveLockState();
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
    elements.noteMarkdownPreview.classList.add('hidden');
    elements.togglePreviewBtn.classList.add('hidden');
    elements.notePdfFrame.classList.add('hidden');
    elements.noteImageWrap.classList.add('hidden');
    elements.noteUnsupportedWrap.classList.add('hidden');

    const contentUrl = `/api/notes/${encodeURIComponent(note.id)}/content`;

    if (note.kind === 'text') {
      elements.togglePreviewBtn.classList.remove('hidden');
      elements.togglePreviewBtn.textContent = state.notePreviewMode ? 'Edit' : 'Preview';
      if (state.notePreviewMode) {
        elements.noteMarkdownPreview.innerHTML = renderSafeMarkdown(note.textContent || '');
        elements.noteMarkdownPreview.classList.remove('hidden');
      } else {
        elements.noteTextEditor.value = note.textContent || '';
        elements.noteTextEditor.classList.remove('hidden');
      }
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
      state.notePreviewMode = false;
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
  elements.togglePreviewBtn.addEventListener('click', () => {
    state.notePreviewMode = !state.notePreviewMode;
    renderActiveNote();
  });
  elements.startBreakBtn.addEventListener('click', switchToBreakMode);

  // --- Safe Markdown Preview ---
  function escapeHtml(raw) {
    return String(raw)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatInlineMd(escapedLine) {
    return escapedLine
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/\*([^*]+)\*/g, '<em>$1</em>');
  }

  function renderSafeMarkdown(source) {
    const safe = escapeHtml(source || '');
    if (!safe.trim()) {
      return '<p class="note-meta">Nothing written yet. Click <strong>Edit</strong> to start typing.</p>';
    }
    const lines = safe.split('\n');
    const out = [];
    let inCode = false;
    let inList = false;

    const closeList = () => {
      if (inList) {
        out.push('</ul>');
        inList = false;
      }
    };

    for (const line of lines) {
      if (line.trim().startsWith('```')) {
        closeList();
        if (!inCode) {
          inCode = true;
          out.push('<pre><code>');
        } else {
          inCode = false;
          out.push('</code></pre>');
        }
        continue;
      }
      if (inCode) {
        out.push(`${line}\n`);
        continue;
      }
      if (line.startsWith('### ')) {
        closeList();
        out.push(`<h3>${formatInlineMd(line.slice(4))}</h3>`);
      } else if (line.startsWith('## ')) {
        closeList();
        out.push(`<h2>${formatInlineMd(line.slice(3))}</h2>`);
      } else if (line.startsWith('# ')) {
        closeList();
        out.push(`<h1>${formatInlineMd(line.slice(2))}</h1>`);
      } else if (line.startsWith('&gt; ')) {
        closeList();
        out.push(`<blockquote>${formatInlineMd(line.slice(5))}</blockquote>`);
      } else if (line.startsWith('- ') || line.startsWith('* ')) {
        if (!inList) {
          inList = true;
          out.push('<ul>');
        }
        out.push(`<li>${formatInlineMd(line.slice(2))}</li>`);
      } else if (!line.trim()) {
        closeList();
      } else {
        closeList();
        out.push(`<p>${formatInlineMd(line)}</p>`);
      }
    }
    closeList();
    if (inCode) out.push('</code></pre>');
    return out.join('');
  }

  // --- Ambient Focus Soundscape Synth (Web Audio API) ---
  function stopAmbientSound() {
    if (state.ambientNodes) {
      state.ambientNodes.forEach((node) => {
        try {
          node.stop?.();
          node.disconnect?.();
        } catch {
          // Ignore already-stopped nodes
        }
      });
      state.ambientNodes = null;
    }
    if (state.ambientGain) {
      try {
        state.ambientGain.disconnect();
      } catch {
        // Ignore
      }
      state.ambientGain = null;
    }
  }

  function startAmbientSound(type) {
    stopAmbientSound();
    state.ambientType = type;
    elements.soundChips.forEach((chip) => {
      chip.classList.toggle('active', chip.dataset.sound === type);
    });
    const labels = { off: 'Off', rain: 'Rain', gamma: '40Hz', drone: 'Pad' };
    elements.ambientStatus.textContent = labels[type] || 'Off';

    if (type === 'off') return;

    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;

    try {
      if (!state.audioCtx) state.audioCtx = new AudioCtx();
      if (state.audioCtx.state === 'suspended') state.audioCtx.resume();
      const ctx = state.audioCtx;
      const masterGain = ctx.createGain();
      const volume = (Number(elements.ambientVolume.value) || 35) / 100;
      masterGain.gain.setValueAtTime(volume * 0.25, ctx.currentTime);
      masterGain.connect(ctx.destination);
      state.ambientGain = masterGain;

      const nodes = [];
      if (type === 'rain') {
        const bufferSize = ctx.sampleRate * 2;
        const buffer = ctx.createBuffer(1, bufferSize, ctx.sampleRate);
        const data = buffer.getChannelData(0);
        let lastOut = 0;
        for (let i = 0; i < bufferSize; i += 1) {
          const white = Math.random() * 2 - 1;
          lastOut = (lastOut + 0.02 * white) / 1.02;
          data[i] = lastOut * 3.5;
        }
        const source = ctx.createBufferSource();
        source.buffer = buffer;
        source.loop = true;
        const filter = ctx.createBiquadFilter();
        filter.type = 'lowpass';
        filter.frequency.setValueAtTime(700, ctx.currentTime);
        source.connect(filter);
        filter.connect(masterGain);
        source.start();
        nodes.push(source, filter);
      } else if (type === 'gamma') {
        [200, 240].forEach((freq) => {
          const osc = ctx.createOscillator();
          const oscGain = ctx.createGain();
          osc.type = 'sine';
          osc.frequency.setValueAtTime(freq, ctx.currentTime);
          oscGain.gain.setValueAtTime(0.35, ctx.currentTime);
          osc.connect(oscGain);
          oscGain.connect(masterGain);
          osc.start();
          nodes.push(osc, oscGain);
        });
      } else if (type === 'drone') {
        const filter = ctx.createBiquadFilter();
        filter.type = 'lowpass';
        filter.frequency.setValueAtTime(360, ctx.currentTime);
        filter.connect(masterGain);
        nodes.push(filter);
        [110, 164.81, 220].forEach((freq) => {
          const osc = ctx.createOscillator();
          const oscGain = ctx.createGain();
          osc.type = 'triangle';
          osc.frequency.setValueAtTime(freq, ctx.currentTime);
          oscGain.gain.setValueAtTime(0.22, ctx.currentTime);
          osc.connect(oscGain);
          oscGain.connect(filter);
          osc.start();
          nodes.push(osc, oscGain);
        });
      }
      state.ambientNodes = nodes;
    } catch {
      // Ignore Web Audio blocks
    }
  }

  elements.soundChips.forEach((chip) => {
    chip.addEventListener('click', () => startAmbientSound(chip.dataset.sound || 'off'));
  });

  elements.ambientVolume.addEventListener('input', () => {
    if (state.ambientGain && state.audioCtx) {
      const volume = (Number(elements.ambientVolume.value) || 0) / 100;
      state.ambientGain.gain.setValueAtTime(volume * 0.25, state.audioCtx.currentTime);
    }
  });

  // --- Micro-Tasks, Daily Goal & Telemetry (Per-User Local Persistence) ---
  function todayKey() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  function userStorageKey(suffix) {
    return `studylock_${suffix}_${state.user ? state.user.id : 'anon'}`;
  }

  function loadUserLabState() {
    try {
      const savedTodos = JSON.parse(localStorage.getItem(userStorageKey('todos')) || '[]');
      state.todos = Array.isArray(savedTodos) ? savedTodos : [];
    } catch {
      state.todos = [];
    }

    try {
      const savedGoal = Number(localStorage.getItem(userStorageKey('goal')) || 120);
      state.dailyGoalMinutes = Math.max(15, Math.min(600, savedGoal || 120));
    } catch {
      state.dailyGoalMinutes = 120;
    }
    elements.dailyGoalInput.value = String(state.dailyGoalMinutes);

    try {
      const dailyObj = JSON.parse(localStorage.getItem(userStorageKey('daily')) || '{}');
      state.dailyStudiedMinutes = dailyObj.date === todayKey() ? Number(dailyObj.minutes) || 0 : 0;
    } catch {
      state.dailyStudiedMinutes = 0;
    }

    state.tabSwitches = 0;
    renderTodos();
    renderDailyGoal();
    renderTelemetry();
  }

  function saveTodos() {
    try {
      localStorage.setItem(userStorageKey('todos'), JSON.stringify(state.todos));
    } catch {
      // Ignore storage errors
    }
  }

  function addDailyMinutes(mins) {
    state.dailyStudiedMinutes += mins;
    try {
      localStorage.setItem(
        userStorageKey('daily'),
        JSON.stringify({ date: todayKey(), minutes: state.dailyStudiedMinutes })
      );
    } catch {
      // Ignore storage errors
    }
    renderDailyGoal();
  }

  function renderDailyGoal() {
    const goal = Math.max(15, state.dailyGoalMinutes);
    const pct = Math.min(100, Math.round((state.dailyStudiedMinutes / goal) * 100));
    elements.dailyGoalText.textContent = `${state.dailyStudiedMinutes} / ${goal}m`;
    elements.dailyGoalBar.style.width = `${pct}%`;
  }

  function renderTelemetry() {
    elements.tabSwitchText.textContent = String(state.tabSwitches);
    const score = Math.max(40, 100 - state.tabSwitches * 10);
    elements.focusIntegrityText.textContent = `${score}% Focus`;
  }

  function renderTodos() {
    Array.from(elements.todoList.querySelectorAll('.todo-item')).forEach((el) => el.remove());
    elements.todoEmpty.classList.toggle('hidden', state.todos.length > 0);
    const doneCount = state.todos.filter((t) => t.done).length;
    elements.todoSummary.textContent = `${doneCount} / ${state.todos.length}`;

    state.todos.forEach((item) => {
      const li = document.createElement('li');
      li.className = `todo-item${item.done ? ' done' : ''}`;

      const label = document.createElement('label');
      label.className = 'todo-label';

      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = Boolean(item.done);
      cb.addEventListener('change', () => {
        item.done = cb.checked;
        saveTodos();
        renderTodos();
      });

      const span = document.createElement('span');
      span.textContent = item.text;

      label.appendChild(cb);
      label.appendChild(span);

      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'todo-del-btn';
      delBtn.setAttribute('aria-label', 'Delete task');
      delBtn.textContent = '×';
      delBtn.addEventListener('click', () => {
        state.todos = state.todos.filter((t) => t.id !== item.id);
        saveTodos();
        renderTodos();
      });

      li.appendChild(label);
      li.appendChild(delBtn);
      elements.todoList.appendChild(li);
    });
  }

  elements.todoForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const text = elements.todoInput.value.trim();
    if (!text) return;
    state.todos.unshift({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      text,
      done: false,
    });
    elements.todoInput.value = '';
    saveTodos();
    renderTodos();
  });

  elements.clearDoneTodosBtn.addEventListener('click', () => {
    state.todos = state.todos.filter((t) => !t.done);
    saveTodos();
    renderTodos();
  });

  elements.dailyGoalInput.addEventListener('change', () => {
    const val = Math.max(15, Math.min(600, Number(elements.dailyGoalInput.value) || 120));
    state.dailyGoalMinutes = val;
    elements.dailyGoalInput.value = String(val);
    try {
      localStorage.setItem(userStorageKey('goal'), String(val));
    } catch {
      // Ignore
    }
    renderDailyGoal();
  });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden && isStudyHoursLocked()) {
      state.tabSwitches += 1;
      renderTelemetry();
      attemptRestrictedExit('tab');
    }
  });

  const navLinks = Array.from(document.querySelectorAll('.nav-link'));
  navLinks.forEach((link) => {
    link.addEventListener('click', (event) => {
      const href = link.getAttribute('href') || '';
      if (href.startsWith('#')) {
        event.preventDefault();
        const target = document.getElementById(href.slice(1));
        target?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
      navLinks.forEach((item) => item.classList.remove('active'));
      link.classList.add('active');
    });
  });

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

    state.providersError = null;
    try {
      const providers = await apiRequest('/api/auth/providers');
      state.googleEnabled = Boolean(providers.googleEnabled);
    } catch (err) {
      state.googleEnabled = false;
      const statusLabel = err && err.status ? ` (${err.status})` : '';
      state.providersError = `Backend API unreachable${statusLabel}: /api/auth/providers failed. Deploy StudyLock as a Python Web Service running server.py, not as a Static Site.`;
    }

    try {
      const data = await apiRequest('/api/auth/me');
      await enterAuthenticatedApp(data.user, data.stats);
    } catch {
      showAuthGate();
      if (oauthError) {
        showAuthError(oauthError);
      } else if (state.providersError) {
        showAuthError(state.providersError);
      }
    }
  }

  bootstrapApp();
})();
