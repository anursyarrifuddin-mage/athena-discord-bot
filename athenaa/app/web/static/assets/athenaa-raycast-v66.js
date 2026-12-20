(function () {
  'use strict';

  const state = {
    token: window.localStorage.getItem('athenaa_session_token') || '',
    user: null,
    oauthConfigured: true,
    guilds: [],
    guildId: window.localStorage.getItem('athenaa_last_guild_id') || '',
    activeTab: 'player',
    miniTab: 'upnext',
    music: null,
    lyricsKey: '',
    lyricsLines: [],
    lyricsPlain: '',
    ws: null,
    wsRetry: 1000,
    searchResults: [],
    searchTimer: null,
    tickTimer: null,
    toastTimer: null,
  };

  const $ = (id) => document.getElementById(id);

  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function fmtTime(sec) {
    const s = Math.max(0, Math.floor(Number(sec) || 0));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return String(m).padStart(2, '0') + ':' + String(r).padStart(2, '0');
  }

  function notify(msg, isError) {
    const el = $('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.toggle('err', !!isError);
    el.classList.remove('hidden');
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => el.classList.add('hidden'), 3600);
  }

  function authHeaders(extra) {
    const h = Object.assign({ 'Content-Type': 'application/json' }, extra || {});
    if (state.token) h['Authorization'] = 'Bearer ' + state.token;
    return h;
  }

  async function apiJson(url, opts) {
    const o = Object.assign({ credentials: 'include' }, opts || {});
    o.headers = authHeaders(o.headers);
    const res = await fetch(url, o);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || data.detail || ('HTTP ' + res.status));
    }
    return data;
  }

  function getActiveGuildObj() {
    return state.guilds.find((g) => String(g.guild_id) === String(state.guildId)) || null;
  }

  function isCurrentGuildAdmin() {
    const g = getActiveGuildObj();
    if (!state.user || !g) return false;
    if (typeof g.is_guild_admin === 'boolean') return g.is_guild_admin;
    if (Array.isArray(g.admin_user_ids)) return g.admin_user_ids.includes(String(state.user.id));
    return !!state.user.isAdmin;
  }

  // =========================================================================
  // Auth & Discord OAuth2 Flow
  // =========================================================================
  function captureUrlToken() {
    const params = new URLSearchParams(window.location.search);
    const tok = params.get('session_token');
    if (tok) {
      state.token = tok.trim();
      window.localStorage.setItem('athenaa_session_token', state.token);
      params.delete('session_token');
      const cleanUrl = window.location.pathname + (params.toString() ? '?' + params.toString() : '');
      window.history.replaceState({}, '', cleanUrl);
    }
  }

  async function checkSession() {
    captureUrlToken();
    try {
      const data = await apiJson('/api/auth/session');
      state.oauthConfigured = !!data.oauth_configured;
      if (data.authenticated && data.user) {
        state.user = data.user;
        if (data.session_token) {
          state.token = data.session_token;
          window.localStorage.setItem('athenaa_session_token', state.token);
        }
        $('login-modal').classList.add('hidden');
      } else {
        state.user = null;
        if (state.oauthConfigured) {
          $('login-modal').classList.remove('hidden');
        }
      }
    } catch {
      state.user = null;
    }
    renderUserHeader();
  }

  async function startDiscordLogin() {
    try {
      const data = await apiJson('/api/auth/discord/url');
      if (data.url) {
        window.location.href = data.url;
      } else {
        notify(data.error || 'Discord OAuth2 belum dikonfigurasi.', true);
      }
    } catch (err) {
      notify(err.message, true);
    }
  }

  async function logout() {
    try {
      await apiJson('/api/auth/logout', { method: 'POST' });
    } catch {}
    state.token = '';
    state.user = null;
    window.localStorage.removeItem('athenaa_session_token');
    renderUserHeader();
    $('login-modal').classList.remove('hidden');
    notify('Kamu telah keluar dari sesi Discord.');
  }

  function renderUserHeader() {
    const nameEl = $('user-name');
    const roleEl = $('user-role');
    const avEl = $('user-avatar');
    const authBtn = $('btn-auth-action');
    const navSet = $('nav-settings-btn');
    const navSetBadge = $('nav-settings-badge');
    const mobSet = $('mob-settings-btn');

    if (state.user) {
      const uname = state.user.name || 'Discord User';
      const adm = isCurrentGuildAdmin();
      nameEl.textContent = uname;
      avEl.textContent = uname.charAt(0).toUpperCase();
      roleEl.textContent = adm ? 'Admin Server' : 'Member';
      roleEl.classList.toggle('member', !adm);
      authBtn.textContent = 'Keluar';

      navSet.classList.toggle('locked', !adm);
      navSetBadge.textContent = adm ? 'Admin' : 'Locked';
      if (mobSet) mobSet.disabled = !adm;
      if (!adm && state.activeTab === 'settings') {
        switchTab('player');
      }
    } else {
      nameEl.textContent = 'Belum Login';
      avEl.textContent = '?';
      roleEl.textContent = 'Guest';
      roleEl.classList.add('member');
      authBtn.textContent = 'Login';
      navSet.classList.add('locked');
      navSetBadge.textContent = 'Locked';
    }
  }

  // Listen for OAuth popup/tab completion
  window.addEventListener('message', (ev) => {
    if (ev.origin !== window.location.origin) return;
    if (ev.data && ev.data.type === 'OAUTH_AUTH_SUCCESS' && ev.data.session_token) {
      state.token = ev.data.session_token;
      window.localStorage.setItem('athenaa_session_token', state.token);
      bootstrap();
    }
  });
  if (typeof BroadcastChannel !== 'undefined') {
    try {
      const bc = new BroadcastChannel('athenaa_oauth');
      bc.onmessage = (ev) => {
        if (ev.data && ev.data.type === 'OAUTH_AUTH_SUCCESS' && ev.data.session_token) {
          state.token = ev.data.session_token;
          window.localStorage.setItem('athenaa_session_token', state.token);
          bootstrap();
        }
      };
    } catch {}
  }

  // =========================================================================
  // Guilds & Tab Navigation
  // =========================================================================
  async function loadGuilds() {
    try {
      const data = await apiJson('/api/guilds');
      state.guilds = Array.isArray(data.guilds) ? data.guilds : [];
      const sel = $('guild-select');
      sel.innerHTML = '';
      if (!state.guilds.length) {
        const opt = document.createElement('option');
        opt.value = '';
        opt.textContent = 'Tidak ada server mutual';
        sel.appendChild(opt);
        if (typeof sel._rcSync === 'function') sel._rcSync();
        state.guildId = '';
        return;
      }

      const preferred =
        (data.active_voice_guild_id && state.guilds.some((g) => String(g.guild_id) === String(data.active_voice_guild_id))
          ? String(data.active_voice_guild_id)
          : '') ||
        (state.guildId && state.guilds.some((g) => String(g.guild_id) === String(state.guildId)) ? state.guildId : '') ||
        String(state.guilds[0].guild_id);

      state.guildId = preferred;
      window.localStorage.setItem('athenaa_last_guild_id', state.guildId);

      state.guilds.forEach((g) => {
        const opt = document.createElement('option');
        opt.value = String(g.guild_id);
        opt.textContent = g.guild_name || ('Server ' + g.guild_id);
        if (String(g.guild_id) === state.guildId) opt.selected = true;
        sel.appendChild(opt);
      });
      if (typeof sel._rcSync === 'function') sel._rcSync();
      renderUserHeader();
    } catch (err) {
      notify('Gagal memuat daftar server: ' + err.message, true);
    }
  }

  // =========================================================================
  // Athenaa v1.5.1 Motion Engine (Native WAAPI Spring Choreography)
  // =========================================================================
  const _prefersReducedMotion = () =>
    typeof window !== 'undefined' &&
    window.matchMedia &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const Motion = {
    EASE: 'cubic-bezier(0.22, 1, 0.36, 1)',
    staggerIn(nodes, opts = {}) {
      if (_prefersReducedMotion()) return;
      const list = Array.from(nodes || []).filter((el) => el && typeof el.animate === 'function');
      if (!list.length) return;
      const y = opts.y ?? 12;
      const duration = opts.duration ?? 300;
      const stagger = opts.stagger ?? 36;
      const maxItems = opts.maxItems ?? 16;
      list.slice(0, maxItems).forEach((el, idx) => {
        try {
          el.animate(
            [
              { opacity: 0, transform: `translateY(${y}px) scale(0.992)` },
              { opacity: 1, transform: 'translateY(0) scale(1)' },
            ],
            {
              duration,
              delay: idx * stagger,
              easing: Motion.EASE,
              fill: 'both',
            }
          );
        } catch {}
      });
    },
    tabEnter(sectionEl) {
      if (!sectionEl || _prefersReducedMotion()) return;
      const cards = sectionEl.querySelectorAll('.rc-card, .rc-kv, .rc-list-row');
      if (cards.length) {
        Motion.staggerIn(cards, { y: 12, duration: 290, stagger: 38, maxItems: 14 });
      } else {
        Motion.staggerIn([sectionEl], { y: 8, duration: 240, stagger: 0, maxItems: 1 });
      }
    },
    revealTrackHero(titleEl, artistEl, coverEl) {
      if (_prefersReducedMotion()) return;
      if (coverEl && typeof coverEl.animate === 'function') {
        try {
          coverEl.animate(
            [
              { opacity: 0.4, transform: 'scale(0.93)' },
              { opacity: 1, transform: 'scale(1)' },
            ],
            { duration: 320, easing: Motion.EASE }
          );
        } catch {}
      }
      Motion.staggerIn([titleEl, artistEl], { y: 8, duration: 280, stagger: 55, maxItems: 2 });
    },
    staggerDropdown(dropEl) {
      if (!dropEl || _prefersReducedMotion()) return;
      Motion.staggerIn(dropEl.querySelectorAll('.rc-drop-row'), {
        y: 6,
        duration: 210,
        stagger: 22,
        maxItems: 12,
      });
    },
    bootEntrance() {
      if (_prefersReducedMotion()) return;
      Motion.staggerIn(
        document.querySelectorAll('.rc-left-pane .rc-nav-btn, .rc-left-pane .rc-kv'),
        { y: 8, duration: 260, stagger: 24, maxItems: 10 }
      );
      const activeView = document.querySelector('#main-stage > section:not(.hidden)');
      if (activeView) Motion.tabEnter(activeView);
      Motion.staggerIn(
        document.querySelectorAll('.rc-right-pane .rc-card, .rc-right-pane .rc-kv'),
        { y: 10, duration: 290, stagger: 45, maxItems: 6 }
      );
    },
  };


  // =========================================================================
  // Athenaa v1.5.1: Ambient Visualizer, Drag-and-Drop Reorder, & Music Wrapped
  // =========================================================================
  function initAmbientVisualizer() {
    const viz = $('ambient-visualizer');
    if (!viz || viz.childElementCount > 0) return;
    for (let i = 0; i < 28; i++) {
      const bar = document.createElement('span');
      bar.style.animationDelay = ((i * 0.055) % 0.85).toFixed(2) + 's';
      bar.style.animationDuration = (0.68 + (i % 6) * 0.12).toFixed(2) + 's';
      viz.appendChild(bar);
    }
  }

  function syncAmbientVisualizer(isPlaying, isPaused) {
    initAmbientVisualizer();
    const viz = $('ambient-visualizer');
    if (!viz) return;
    viz.classList.toggle('playing', Boolean(isPlaying && !isPaused));
  }

  async function reorderQueueTrack(fromIdx, toIdx) {
    if (!state.guildId || fromIdx === toIdx || fromIdx < 0 || toIdx < 0) return;
    try {
      await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/music/reorder', {
        method: 'POST',
        body: JSON.stringify({ from_index: fromIdx, to_index: toIdx }),
      });
      await loadMusicState();
    } catch (e) {
      notify(e.message || 'Gagal mengurutkan ulang antrean.', true);
    }
  }

  function wireQueueDragAndDrop(containerEl) {
    if (!containerEl) return;
    let dragFromIdx = -1;
    containerEl.querySelectorAll('[data-q-drag-idx]').forEach((row) => {
      row.addEventListener('dragstart', (ev) => {
        dragFromIdx = Number(row.getAttribute('data-q-drag-idx'));
        row.classList.add('rc-dragging');
        if (ev.dataTransfer) {
          ev.dataTransfer.effectAllowed = 'move';
          ev.dataTransfer.setData('text/plain', String(dragFromIdx));
        }
      });
      row.addEventListener('dragend', () => {
        row.classList.remove('rc-dragging');
        containerEl.querySelectorAll('.rc-drag-over').forEach((n) => n.classList.remove('rc-drag-over'));
      });
      row.addEventListener('dragover', (ev) => {
        ev.preventDefault();
        if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move';
        row.classList.add('rc-drag-over');
      });
      row.addEventListener('dragleave', () => {
        row.classList.remove('rc-drag-over');
      });
      row.addEventListener('drop', (ev) => {
        ev.preventDefault();
        row.classList.remove('rc-drag-over');
        const toIdx = Number(row.getAttribute('data-q-drag-idx'));
        const fromIdx = dragFromIdx >= 0 ? dragFromIdx : Number((ev.dataTransfer && ev.dataTransfer.getData('text/plain')) || -1);
        dragFromIdx = -1;
        if (fromIdx >= 0 && toIdx >= 0 && fromIdx !== toIdx) {
          reorderQueueTrack(fromIdx, toIdx);
        }
      });
    });
  }

  async function loadMusicStats() {
    if (!state.guildId) return;
    const sumEl = $('wrapped-summary');
    const gridEl = $('wrapped-grid');
    if (!sumEl || !gridEl) return;
    try {
      const data = await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/music/stats');
      const totalPlays = Number((data && data.total_plays) || 0);
      const totalMin = Math.round(Number((data && data.total_duration_sec) || 0) / 60);
      sumEl.textContent = totalPlays + ' lagu diputar · ' + totalMin.toLocaleString('id-ID') + ' menit';

      const colHtml = (title, items, fmtLeft, fmtRight) => {
        const rows = (items || []).slice(0, 5).map((it, idx) =>
          '<div class="rc-wrapped-item"><span>#' + (idx + 1) + ' ' + esc(fmtLeft(it)) + '</span><strong>' + esc(fmtRight(it)) + '</strong></div>'
        ).join('') || '<div style="font-size:11.5px;color:var(--ink-3);">Belum ada data</div>';
        return '<div class="rc-wrapped-col"><h4>' + title + '</h4>' + rows + '</div>';
      };

      gridEl.innerHTML =
        colHtml('TOP LAGU', data.top_tracks, (t) => t.title, (t) => t.plays + 'x') +
        colHtml('TOP ARTIS', data.top_artists, (a) => a.artist, (a) => a.plays + 'x') +
        colHtml('TOP DJ / REQUESTER', data.top_requesters, (d) => d.name, (d) => d.plays + 'x');
    } catch {
      sumEl.textContent = 'Statistik belum tersedia';
    }
  }

  function switchTab(tabName) {
    if (tabName === 'settings' && !isCurrentGuildAdmin()) {
      notify('Pengaturan Server hanya dapat diakses oleh Admin Server ini.', true);
      return;
    }
    state.activeTab = tabName;
    ['player', 'queue', 'academy', 'rpg', 'settings'].forEach((t) => {
      const el = $('view-' + t);
      if (el) el.classList.toggle('hidden', t !== tabName);
    });
    document.querySelectorAll('[data-tab]').forEach((btn) => {
      btn.classList.toggle('active', btn.getAttribute('data-tab') === tabName);
    });
    const activeSection = $('view-' + tabName);
    if (activeSection) Motion.tabEnter(activeSection);
    if (tabName === 'queue') loadMusicStats();
    if (tabName === 'academy') loadAcademy();
    if (tabName === 'rpg') loadRpg();
    if (tabName === 'settings') loadSettings();
  }

  // =========================================================================
  // Real-Time WebSocket & Music State Sync
  // =========================================================================
  function connectWebSocket() {
    if (state.ws) {
      try { state.ws.close(); } catch {}
      state.ws = null;
    }
    if (!state.guildId) return;
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const qs = new URLSearchParams({ guild_id: state.guildId });
    if (state.token) qs.set('session_token', state.token);
    const ws = new WebSocket(proto + '//' + window.location.host + '/ws?' + qs.toString());
    state.ws = ws;

    ws.onopen = () => {
      state.wsRetry = 1000;
      $('ws-dot').classList.remove('off');
      $('ws-text').textContent = 'WS Live';
    };
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'MUSIC_STATE_UPDATE' && String(msg.guild_id) === String(state.guildId) && msg.state) {
          state.music = msg.state;
          renderMusicState();
        }
      } catch {}
    };
    ws.onclose = () => {
      $('ws-dot').classList.add('off');
      $('ws-text').textContent = 'Reconnecting';
      setTimeout(() => {
        if (state.ws === ws) connectWebSocket();
      }, state.wsRetry);
      state.wsRetry = Math.min(8000, state.wsRetry * 1.5);
    };
  }

  async function loadMusicState() {
    if (!state.guildId) return;
    try {
      state.music = await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/music/state');
      renderMusicState();
    } catch {}
  }

  async function sendControl(action, value, itemId) {
    if (!state.guildId) return;
    try {
      const res = await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/music/control', {
        method: 'POST',
        body: JSON.stringify({ action: action, value: value, item_id: itemId || '' }),
      });
      if (res.state) {
        state.music = res.state;
        renderMusicState();
      }
    } catch (err) {
      notify(err.message, true);
    }
  }

  function renderMusicState() {
    const m = state.music;
    if (!m) return;
    const tr = m.current_track;
    const q = Array.isArray(m.queue) ? m.queue : [];
    const filterName = String(m.audio_filter || 'normal').toLowerCase();

    $('nav-queue-count').textContent = String(q.length);
    $('player-vc-label').textContent = 'VOICE · ' + String(m.voice_channel_name || 'STANDBY').toUpperCase();
    $('player-host-label').textContent = 'Host: ' + (m.host_username || '—');
    $('right-vc-name').textContent = m.voice_channel_name || 'Standby';

    if (tr) {
      const trackAnimKey = String(tr.item_id || tr.id || tr.title || '');
      const trackChanged = Boolean(trackAnimKey && state._lastAnimatedTrackKey !== trackAnimKey);
      $('player-title').textContent = tr.title || 'Tanpa Judul';
      $('player-artist').textContent = tr.artist || 'Unknown Artist';
      if (trackChanged) {
        state._lastAnimatedTrackKey = trackAnimKey;
        Motion.revealTrackHero($('player-title'), $('player-artist'), $('player-cover'));
      }
      $('player-meta').textContent =
        'Requester: ' + (tr.requester_name || '—') +
        ' · Vol ' + (m.volume || 80) + '%' +
        ' · Loop ' + String(m.loop_mode || 'off').toUpperCase();

      const coverHtml = tr.thumbnail_url
        ? '<img src="' + esc(tr.thumbnail_url) + '" alt="' + esc(tr.title) + '" referrerpolicy="no-referrer" />'
        : '<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="#C4A4DA" stroke-width="1.8"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>';
      $('player-cover').innerHTML = coverHtml;
      $('right-cover').innerHTML = tr.thumbnail_url
        ? '<img src="' + esc(tr.thumbnail_url) + '" alt="' + esc(tr.title) + '" referrerpolicy="no-referrer" />'
        : '<svg width="38" height="38" viewBox="0 0 24 24" fill="none" stroke="#C4A4DA" stroke-width="1.6"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg><span style="font-size:13px;font-weight:700;">' + esc(tr.title) + '</span>';
      $('dock-cover').innerHTML = tr.thumbnail_url
        ? '<img src="' + esc(tr.thumbnail_url) + '" alt="" referrerpolicy="no-referrer" />'
        : '♪';

      $('dock-title').textContent = tr.title || 'Tanpa Judul';
      $('dock-artist').textContent = (tr.artist || '') + ' · ' + (m.voice_channel_name || 'Voice');
      $('right-requester').textContent = tr.requester_name || '—';
      $('right-source').textContent =
        tr.source_type === 'spotify_matched' ? 'YouTube Music' : tr.source_type === 'radio' ? 'Live Radio' : 'YouTube Audio';

      const dur = Math.max(1, Number(tr.duration_sec) || 0);
      const pos = Math.min(dur, Math.max(0, Number(m.position_sec) || 0));
      $('time-pos').textContent = fmtTime(pos);
      $('time-dur').textContent = fmtTime(dur);
      $('seek-slider').max = String(dur);
      $('seek-slider').value = String(pos);

      const playingNow = m.is_playing && !m.is_paused;
      $('btn-play-pause').textContent = playingNow ? 'Jeda Pemutaran' : 'Lanjutkan';
      $('dock-play').textContent = playingNow ? 'Jeda' : 'Putar';

      const lKey = (tr.title || '') + '::' + (tr.artist || '');
      if (lKey !== state.lyricsKey) {
        state.lyricsKey = lKey;
        loadLyrics(tr.title || '', tr.artist || '');
      } else {
        highlightActiveLyric(pos);
      }
    } else {
      $('player-title').textContent = 'Belum ada lagu aktif';
      $('player-artist').textContent = 'Ketik judul lagu atau paste link di kolom atas lalu tekan Enter';
      $('player-meta').textContent = 'Vol ' + (m.volume || 80) + '% · Loop ' + String(m.loop_mode || 'off').toUpperCase();
      $('dock-title').textContent = 'Tidak ada lagu aktif';
      $('dock-artist').textContent = 'Athenaa Voice Console';
      $('right-requester').textContent = '—';
      $('right-source').textContent = '—';
      $('time-pos').textContent = '00:00';
      $('time-dur').textContent = '00:00';
      $('seek-slider').value = '0';
      $('btn-play-pause').textContent = 'Putar';
      $('dock-play').textContent = 'Putar';
      if (state.lyricsKey) {
        state.lyricsKey = '';
        state.lyricsLines = [];
        state.lyricsPlain = '';
        $('lyrics-status').textContent = 'Menunggu Lagu';
        $('lyrics-container').innerHTML = '<div style="font-size:12px;color:var(--ink-3);padding:16px 4px;">Putar lagu untuk memuat lirik sinkron real-time otomatis dari LRCLIB.</div>';
      }
    }

    // DSP Filter Pills
    $('dsp-active-label').textContent = filterName.toUpperCase();
    $('right-dsp').textContent = filterName.toUpperCase();
    document.querySelectorAll('#dsp-pills .rc-pill').forEach((btn) => {
      btn.classList.toggle('active', btn.getAttribute('data-dsp') === filterName);
    });

    // Dock Toggles & Volume
    $('dock-loop').textContent = 'Loop: ' + String(m.loop_mode || 'off').toUpperCase();
    $('dock-loop').classList.toggle('active', m.loop_mode && m.loop_mode !== 'off');
    $('btn-autoplay').textContent = m.autoplay ? 'Autoplay ON' : 'Autoplay OFF';
    $('btn-autoplay').classList.toggle('active', !!m.autoplay);
    $('btn-247').textContent = m.mode_247 ? '24/7 ON' : '24/7 OFF';
    $('btn-247').classList.toggle('active', !!m.mode_247);
    $('vol-slider').value = String(m.volume || 80);
    $('vol-label').textContent = String(m.volume || 80) + '%';

    // Sidebar Live Status & Equalizer
    const playingEq = !!(tr && m.is_playing && !m.is_paused);
    const eqEl = $('right-eq');
    if (eqEl) eqEl.classList.toggle('playing', playingEq);
    const sideVc = $('side-status-vc');
    if (sideVc) sideVc.textContent = m.voice_channel_name || 'Standby';
    const gObj = getActiveGuildObj();
    const sideAm = $('side-status-automod');
    if (sideAm && gObj) {
      const amOn = Boolean(Number(gObj.automod_badwords_enabled) || Number(gObj.automod_antilink_enabled) || Number(gObj.automod_antispam_enabled));
      sideAm.textContent = amOn ? 'Aktif' : 'Nonaktif';
      sideAm.style.color = amOn ? '#C4A4DA' : 'var(--ink-3)';
    }

    // Live Voice Listeners in Right Panel
    const listeners = Array.isArray(m.voice_listeners) ? m.voice_listeners : [];
    const lCnt = $('right-listener-count');
    if (lCnt) lCnt.textContent = String(listeners.length);
    const lBox = $('right-listeners');
    if (lBox) {
      if (!listeners.length) {
        lBox.innerHTML = '<span style="color:var(--ink-3);">Belum ada pendengar</span>';
      } else {
        lBox.innerHTML = listeners.map((u) =>
          '<span class="rc-listener-chip' + (u.is_host ? ' host' : '') + '">' + esc(u.name) + (u.is_host ? ' · Host' : '') + '</span>'
        ).join('');
      }
    }

    // Right Next Queue Preview with Quick Remove (×)
    const nextBox = $('right-next-queue');
    if (!q.length) {
      nextBox.innerHTML = '<span style="color:var(--ink-3);">Antrean kosong</span>';
    } else {
      nextBox.innerHTML = q.slice(0, 20).map((it, idx) =>
        '<div class="rc-kv-row" style="align-items:center;">' +
        '  <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1;">' + (idx + 1) + '. ' + esc(it.title) + '</span>' +
        '  <span style="display:inline-flex;align-items:center;gap:4px;flex-shrink:0;">' +
        '    <span class="rc-ts">' + fmtTime(it.duration_sec) + '</span>' +
        '    <button class="rc-x-btn" data-rq-rem="' + esc(it.item_id) + '" type="button" title="Hapus dari antrean">×</button>' +
        '  </span>' +
        '</div>'
      ).join('');
      nextBox.querySelectorAll('[data-rq-rem]').forEach((b) =>
        b.addEventListener('click', () => sendControl('remove_item', null, b.getAttribute('data-rq-rem')))
      );
    }

    renderMiniPlayerList(q, Array.isArray(m.recent_tracks) ? m.recent_tracks : []);
    renderQueueTab(tr, q);
  }

  function renderMiniPlayerList(queueArr, recentArr) {
    const box = $('player-mini-list');
    if (!box) return;
    if (state.miniTab === 'recent') {
      if (!recentArr.length) {
        box.innerHTML = '<div style="font-size:11.5px;color:var(--ink-3);padding:8px 4px;">Belum ada riwayat lagu yang diputar pada sesi ini.</div>';
        return;
      }
      box.innerHTML = recentArr.map((tr, i) =>
        '<div class="rc-mini-item">' +
        '  <div style="min-width:0;flex:1;"><div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + esc(tr.title) + '</div>' +
        '  <div style="font-size:10.5px;color:var(--ink-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + esc(tr.artist || 'YouTube Music') + '</div></div>' +
        '  <button class="rc-btn-ghost" style="padding:4px 9px;font-size:10.5px;" data-rec-play="' + i + '" type="button">Putar Lagi</button>' +
        '</div>'
      ).join('');
      box.querySelectorAll('[data-rec-play]').forEach((b) =>
        b.addEventListener('click', () => playTrackPayload(recentArr[Number(b.getAttribute('data-rec-play'))], true))
      );
      return;
    }

    if (!queueArr.length) {
      box.innerHTML = '<div style="font-size:11.5px;color:var(--ink-3);padding:8px 4px;">Antrean kosong. Ketik judul lagu di kotak pencarian atas lalu tekan Enter.</div>';
      return;
    }
    box.innerHTML = queueArr.map((it, idx) =>
      '<div class="rc-mini-item">' +
      '  <div style="display:flex;align-items:center;gap:8px;min-width:0;flex:1;">' +
      '    <span class="rc-num">' + String(idx + 1).padStart(2, '0') + '</span>' +
      '    <div style="min-width:0;"><div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + esc(it.title) + '</div>' +
      '    <div style="font-size:10.5px;color:var(--ink-2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + esc(it.artist) + '</div></div>' +
      '  </div>' +
      '  <div style="display:flex;align-items:center;gap:5px;flex-shrink:0;">' +
      '    <button class="rc-btn-primary" style="padding:4px 8px;font-size:10.5px;" data-mq-play="' + esc(it.item_id) + '" type="button">Play</button>' +
      '    <button class="rc-x-btn" data-mq-rem="' + esc(it.item_id) + '" type="button" title="Hapus dari antrean">×</button>' +
      '  </div>' +
      '</div>'
    ).join('');
    box.querySelectorAll('[data-mq-play]').forEach((b) =>
      b.addEventListener('click', () => sendControl('play_item', null, b.getAttribute('data-mq-play')))
    );
    box.querySelectorAll('[data-mq-rem]').forEach((b) =>
      b.addEventListener('click', () => sendControl('remove_item', null, b.getAttribute('data-mq-rem')))
    );
  }

  function renderQueueTab(currentTrack, queueArr) {
    const box = $('queue-list');
    let html = '';
    if (currentTrack) {
      html +=
        '<div class="rc-list-row" style="background:rgba(196,164,218,0.08);border:1px solid var(--border-active);margin-bottom:8px;">' +
        '  <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1;">' +
        '    <span class="rc-ts">▶</span>' +
        '    <div style="min-width:0;"><div style="font-weight:700;color:var(--lilac);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + esc(currentTrack.title) + '</div>' +
        '    <div style="font-size:11px;color:var(--ink-2);">' + esc(currentTrack.artist) + ' · Diminta oleh ' + esc(currentTrack.requester_name || '—') + '</div></div>' +
        '  </div>' +
        '  <span class="rc-ts">' + fmtTime(currentTrack.duration_sec) + '</span>' +
        '</div>';
    }
    if (!queueArr.length) {
      html += '<div style="font-size:12px;color:var(--ink-3);padding:14px 4px;">Tidak ada lagu berikutnya di antrean. Gunakan kotak pencarian di atas untuk menambahkan lagu.</div>';
    } else {
      html += queueArr.map((it, idx) =>
        '<div class="rc-list-row">' +
        '  <div style="display:flex;align-items:center;gap:10px;min-width:0;flex:1;">' +
        '    <span class="rc-num">' + String(idx + 1).padStart(2, '0') + '</span>' +
        '    <div style="min-width:0;"><div style="font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">' + esc(it.title) + '</div>' +
        '    <div style="font-size:11px;color:var(--ink-2);">' + esc(it.artist) + ' · ' + esc(it.requester_name || '—') + '</div></div>' +
        '  </div>' +
        '  <div style="display:flex;align-items:center;gap:6px;flex-shrink:0;">' +
        '    <span class="rc-ts" style="margin-right:4px;">' + fmtTime(it.duration_sec) + '</span>' +
        '    <button class="rc-btn-primary" style="padding:5px 10px;font-size:11px;" data-q-play="' + esc(it.item_id) + '" type="button">Play</button>' +
        '    <button class="rc-btn-ghost" style="padding:5px 8px;font-size:11px;" data-q-top="' + esc(it.item_id) + '" type="button" title="Pindah ke Paling Atas">↑</button>' +
        '    <button class="rc-btn-danger" data-q-remove="' + esc(it.item_id) + '" type="button" title="Hapus lagu dari antrean">Remove</button>' +
        '  </div>' +
        '</div>'
      ).join('');
    }
    box.innerHTML = html;

    box.querySelectorAll('[data-q-play]').forEach((b) =>
      b.addEventListener('click', () => sendControl('play_item', null, b.getAttribute('data-q-play')))
    );
    box.querySelectorAll('[data-q-top]').forEach((b) =>
      b.addEventListener('click', () => sendControl('move_to_top', null, b.getAttribute('data-q-top')))
    );
    wireQueueDragAndDrop(box);
    box.querySelectorAll('[data-q-remove]').forEach((b) =>
      b.addEventListener('click', () => sendControl('remove_item', null, b.getAttribute('data-q-remove')))
    );
  }

  // =========================================================================
  // Synced LRCLIB Lyrics
  // =========================================================================
  async function loadLyrics(title, artist) {
    $('lyrics-status').textContent = 'Memuat...';
    try {
      const data = await apiJson('/api/music/lyrics?title=' + encodeURIComponent(title) + '&artist=' + encodeURIComponent(artist));
      const lines = Array.isArray(data.synced_lines) ? data.synced_lines : [];
      state.lyricsLines = lines;
      state.lyricsPlain = data.plain_lyrics || '';
      if (lines.length) {
        $('lyrics-status').textContent = 'Synced · LIVE';
        $('lyrics-container').innerHTML = lines.map((ln, idx) =>
          '<div class="rc-lyric-line" data-lyric-idx="' + idx + '"><span class="rc-ts">' + fmtTime(ln.time_sec) + '</span><span>' + esc(ln.text) + '</span></div>'
        ).join('');
        highlightActiveLyric((state.music && state.music.position_sec) || 0);
      } else if (state.lyricsPlain) {
        $('lyrics-status').textContent = 'Lirik Teks';
        $('lyrics-container').innerHTML = '<pre style="white-space:pre-wrap;font-family:var(--font-sans);font-size:12.5px;color:var(--ink-2);line-height:1.6;">' + esc(state.lyricsPlain) + '</pre>';
      } else {
        $('lyrics-status').textContent = 'Tidak Ditemukan';
        $('lyrics-container').innerHTML = '<div style="font-size:12px;color:var(--ink-3);padding:14px 4px;">Lirik belum tersedia di LRCLIB untuk lagu ini.</div>';
      }
    } catch {
      $('lyrics-status').textContent = 'Offline';
    }
  }

  function highlightActiveLyric(posSec) {
    if (!state.lyricsLines.length) return;
    let activeIdx = -1;
    for (let i = 0; i < state.lyricsLines.length; i++) {
      if (posSec >= Number(state.lyricsLines[i].time_sec || 0)) activeIdx = i;
      else break;
    }
    const nodes = document.querySelectorAll('#lyrics-container .rc-lyric-line');
    nodes.forEach((n, idx) => {
      const isAct = idx === activeIdx;
      const wasAct = n.classList.contains('active');
      n.classList.toggle('active', isAct);
      if (isAct && !wasAct) {
        n.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    });
  }

  // =========================================================================
  // Unified Search Box (Dropdown + Enter-to-Play + Cmd/Ctrl+K)
  // =========================================================================
  async function playTrackPayload(tr, playNow) {
    if (!state.guildId) {
      notify('Pilih server Discord terlebih dahulu.', true);
      return;
    }
    try {
      const res = await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/music/play', {
        method: 'POST',
        body: JSON.stringify({
          title: tr.title || 'Lagu',
          artist: tr.artist || 'YouTube Music',
          album: tr.album || '',
          duration_sec: tr.duration_sec || 180,
          source_type: tr.source_type || 'youtube',
          source_url: tr.source_url || '',
          thumbnail_url: tr.thumbnail_url || '',
          play_now: !!playNow,
        }),
      });
      if (res.state) {
        state.music = res.state;
        renderMusicState();
      }
      $('search-dropdown').classList.remove('open');
      $('search-input').value = '';
      state.searchResults = [];
      notify(playNow ? ('Memutar: ' + (tr.title || 'Lagu')) : ('Ditambahkan ke antrean: ' + (tr.title || 'Lagu')));
    } catch (err) {
      notify(err.message, true);
    }
  }

  function renderSearchDropdown(items, loading) {
    const drop = $('search-dropdown');
    if (loading) {
      drop.innerHTML = '<div class="rc-drop-head">Mencari di YouTube Music &amp; Spotify...</div>';
      drop.classList.add('open');
      return;
    }
    if (!items.length) {
      drop.innerHTML = '<div class="rc-drop-head">Tidak ditemukan hasil. Tekan Enter untuk mencoba putar langsung.</div>';
      drop.classList.add('open');
      return;
    }
    drop.innerHTML =
      '<div class="rc-drop-head">Hasil Pencarian — Tekan Enter untuk Putar Hasil Pertama</div>' +
      items.slice(0, 12).map((tr, i) =>
        '<div class="rc-drop-row">' +
        '  ' + (tr.thumbnail_url ? '<img class="rc-drop-thumb" src="' + esc(tr.thumbnail_url) + '" alt="" referrerpolicy="no-referrer" />' : '<div class="rc-drop-thumb"></div>') +
        '  <div class="rc-drop-info">' +
        '    <div class="rc-drop-title">' + esc(tr.title) + '</div>' +
        '    <div class="rc-drop-sub">' + esc(tr.artist || 'YouTube Music') + ' · ' + fmtTime(tr.duration_sec) + (tr.album && tr.album !== 'YouTube Music' ? ' · <span style="color:var(--lilac);">' + esc(tr.album) + '</span>' : '') + '</div>' +
        '  </div>' +
        '  <div style="display:flex;gap:6px;flex-shrink:0;">' +
        '    <button class="rc-btn-primary" style="padding:5px 11px;font-size:11px;" data-sr-play="' + i + '" type="button">Putar</button>' +
        '    <button class="rc-btn-ghost" style="padding:5px 9px;font-size:11px;" data-sr-add="' + i + '" type="button">+ Antrean</button>' +
        '  </div>' +
        '</div>'
      ).join('');
    drop.classList.add('open');

    drop.querySelectorAll('[data-sr-play]').forEach((b) =>
      b.addEventListener('click', () => playTrackPayload(items[Number(b.getAttribute('data-sr-play'))], true))
    );
    drop.querySelectorAll('[data-sr-add]').forEach((b) =>
      b.addEventListener('click', () => playTrackPayload(items[Number(b.getAttribute('data-sr-add'))], false))
    );
  }

  async function handleSearchEnter(query) {
    if (state.searchResults.length > 0) {
      return playTrackPayload(state.searchResults[0], true);
    }
    try {
      notify('Memuat lagu / tautan...');
      const res = await apiJson('/api/music/resolve', {
        method: 'POST',
        body: JSON.stringify({ input: query }),
      });
      const tr = res.track || (res.results && res.results[0]);
      if (tr) {
        if (res.is_playlist) {
          tr.source_type = 'spotify_playlist';
          tr.source_url = query;
        }
        await playTrackPayload(tr, true);
      } else {
        await playTrackPayload({ title: query, artist: 'Pencarian Langsung', source_type: 'youtube', source_url: query.startsWith('http') ? query : '' }, true);
      }
    } catch (err) {
      notify(err.message, true);
    }
  }

  // =========================================================================
  // Academy Tasks & Modules
  // =========================================================================
  async function loadAcademy() {
    if (!state.guildId) return;
    try {
      const data = await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/tasks');
      const tasks = Array.isArray(data.tasks) ? data.tasks : [];
      const atts = Array.isArray(data.attachments) ? data.attachments : [];
      const activeCount = tasks.filter((t) => !t.is_completed).length;
      $('nav-task-count').textContent = String(activeCount);
      const stT = $('side-status-tasks'); if (stT) stT.textContent = String(activeCount);

      const tBox = $('tasks-list');
      tBox.innerHTML = !tasks.length
        ? '<div style="font-size:12px;color:var(--ink-3);padding:10px 4px;">Belum ada tugas akademik terdaftar.</div>'
        : tasks.map((t) =>
            '<div class="rc-list-row">' +
            '  <label class="rc-chk" style="flex:1;min-width:0;">' +
            '    <input type="checkbox" data-task-toggle="' + esc(t.task_id) + '"' + (t.is_completed ? ' checked' : '') + ' />' +
            '    <div style="min-width:0;"><div style="font-weight:600;' + (t.is_completed ? 'text-decoration:line-through;opacity:0.5;' : '') + '">' + esc(t.title) + '</div>' +
            '    <div style="font-size:11px;color:var(--ink-2);">' + esc(t.course_name) + ' · Deadline ' + esc(new Date(t.deadline_iso).toLocaleString('id-ID')) + '</div></div>' +
            '  </label>' +
            '  <button class="rc-btn-danger" data-task-del="' + esc(t.task_id) + '" type="button">Hapus</button>' +
            '</div>'
          ).join('');

      tBox.querySelectorAll('[data-task-toggle]').forEach((chk) =>
        chk.addEventListener('change', async () => {
          try {
            await apiJson('/api/tasks/' + encodeURIComponent(chk.getAttribute('data-task-toggle')) + '/toggle', { method: 'POST' });
            loadAcademy();
          } catch (err) { notify(err.message, true); }
        })
      );
      tBox.querySelectorAll('[data-task-del]').forEach((btn) =>
        btn.addEventListener('click', async () => {
          try {
            await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/tasks/' + encodeURIComponent(btn.getAttribute('data-task-del')), { method: 'DELETE' });
            loadAcademy();
          } catch (err) { notify(err.message, true); }
        })
      );

      const mBox = $('modules-list');
      mBox.innerHTML = !atts.length
        ? '<div style="font-size:12px;color:var(--ink-3);padding:8px 4px;">Belum ada modul diunggah.</div>'
        : atts.map((a) =>
            '<div class="rc-list-row">' +
            '  <div style="min-width:0;"><div style="font-weight:600;">' + esc(a.original_filename) + '</div><div style="font-size:11px;color:var(--ink-2);">Oleh ' + esc(a.uploaded_by) + ' · ' + Math.round((a.size_bytes || 0) / 1024) + ' KB</div></div>' +
            '  <a class="rc-btn-ghost" style="text-decoration:none;padding:5px 10px;font-size:11px;" href="/api/modules/' + encodeURIComponent(a.attachment_id) + '/download">Unduh</a>' +
            '</div>'
          ).join('');
    } catch {}
  }

  // =========================================================================
  // Leaderboard & AFK
  // =========================================================================
  async function loadRpg() {
    if (!state.guildId) return;
    try {
      const data = await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/rpg');
      const lb = Array.isArray(data.leaderboard) ? data.leaderboard : [];
      const afks = Array.isArray(data.afk_list) ? data.afk_list : [];

      $('leaderboard-list').innerHTML = !lb.length
        ? '<div style="font-size:12px;color:var(--ink-3);">Belum ada data EXP.</div>'
        : lb.map((u, i) =>
            '<div class="rc-list-row">' +
            '  <div style="display:flex;align-items:center;gap:10px;"><span class="rc-num">#' + (i + 1) + '</span><strong>' + esc(u.display_name || u.username) + '</strong></div>' +
            '  <span class="rc-ts">Lv.' + (u.level || 1) + ' · ' + (u.total_exp || u.exp || 0) + ' EXP</span>' +
            '</div>'
          ).join('');

      const aBox = $('afk-list');
      aBox.innerHTML = !afks.length
        ? '<div style="font-size:12px;color:var(--ink-3);">Tidak ada anggota yang sedang AFK.</div>'
        : afks.map((a) =>
            '<div class="rc-list-row">' +
            '  <div><strong>' + esc(a.username) + '</strong><div style="font-size:11px;color:var(--ink-2);">' + esc(a.reason) + '</div></div>' +
            '  <button class="rc-btn-danger" data-afk-del="' + esc(a.user_id) + '" type="button">Cabut</button>' +
            '</div>'
          ).join('');
      aBox.querySelectorAll('[data-afk-del]').forEach((b) =>
        b.addEventListener('click', async () => {
          try {
            await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/afk/' + encodeURIComponent(b.getAttribute('data-afk-del')), { method: 'DELETE' });
            loadRpg();
          } catch (err) { notify(err.message, true); }
        })
      );
    } catch {}
  }

  // =========================================================================
  // Server Settings & AutoMod Sensor Kata
  // =========================================================================
  async function loadSettings() {
    if (!state.guildId) return;
    const g = getActiveGuildObj();
    $('settings-heading').textContent = 'Pengaturan Multi-Guild Server (' + (g ? g.guild_name : state.guildId) + ')';
    try {
      const data = await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/settings');
      const s = (data && data.settings) || {};
      const setV = (id, v, d) => { const e = $(id); if (e) e.value = (v !== undefined && v !== null && v !== '') ? String(v) : d; };
      const setC = (id, v, d) => { const e = $(id); if (e) e.checked = (v !== undefined && v !== null) ? Boolean(Number(v)) : d; };

      setV('cfg_music_channel_id', s.music_channel_id, '');
      setV('cfg_task_channel_id', s.task_channel_id, '');
      setV('cfg_timezone', s.timezone, 'Asia/Jakarta');
      setV('cfg_reminder_days_before', s.reminder_days_before, '3');
      setV('cfg_exp_cooldown_seconds', s.exp_cooldown_seconds, '60');
      setV('cfg_moodle_ics_url_encrypted', s.moodle_ics_url_encrypted, '');
      setC('cfg_announce_next_track', s.announce_next_track, true);
      setC('cfg_music_247_mode', s.music_247_mode, false);
      setV('cfg_music_autoleave_minutes', s.music_autoleave_minutes, '5');
      setC('cfg_ai_chat_enabled', s.ai_chat_enabled, true);
      setC('cfg_automod_badwords_enabled', s.automod_badwords_enabled, false);
      setC('cfg_automod_antilink_enabled', s.automod_antilink_enabled, false);
      setC('cfg_automod_antispam_enabled', s.automod_antispam_enabled, false);
      setV('cfg_automod_badwords_list', s.automod_badwords_list, 'slot gacor,judol,depo pulsa,maxwin');
      setC('cfg_welcome_enabled', s.welcome_enabled, false);
      setV('cfg_welcome_channel_id', s.welcome_channel_id, '');
      setV('cfg_welcome_message', s.welcome_message, 'Selamat datang {user} di **{server}** (Member #{count}).');
      setV('cfg_autorole_id', s.autorole_id, '');
      setC('cfg_goodbye_enabled', s.goodbye_enabled, false);
      setV('cfg_goodbye_message', s.goodbye_message, 'Sampai jumpa **{user}**, terima kasih sudah bergabung di {server}.');
      setV('cfg_modlog_channel_id', s.modlog_channel_id, '');
    } catch (err) {
      notify(err.message, true);
    }
  }

  async function saveSettings() {
    if (!state.guildId) return;
    const gV = (id) => { const e = $(id); return e ? e.value.trim() : ''; };
    const gC = (id) => { const e = $(id); return e && e.checked ? 1 : 0; };
    const payload = {
      music_channel_id: gV('cfg_music_channel_id'),
      task_channel_id: gV('cfg_task_channel_id'),
      timezone: gV('cfg_timezone') || 'Asia/Jakarta',
      reminder_days_before: Number(gV('cfg_reminder_days_before') || 3),
      exp_cooldown_seconds: Number(gV('cfg_exp_cooldown_seconds') || 60),
      moodle_ics_url_encrypted: gV('cfg_moodle_ics_url_encrypted'),
      announce_next_track: gC('cfg_announce_next_track'),
      music_247_mode: gC('cfg_music_247_mode'),
      music_autoleave_minutes: Math.max(1, Math.min(60, Number(gV('cfg_music_autoleave_minutes') || 5))),
      ai_chat_enabled: gC('cfg_ai_chat_enabled'),
      automod_badwords_enabled: gC('cfg_automod_badwords_enabled'),
      automod_antilink_enabled: gC('cfg_automod_antilink_enabled'),
      automod_antispam_enabled: gC('cfg_automod_antispam_enabled'),
      automod_badwords_list: gV('cfg_automod_badwords_list'),
      welcome_enabled: gC('cfg_welcome_enabled'),
      welcome_channel_id: gV('cfg_welcome_channel_id'),
      welcome_message: gV('cfg_welcome_message'),
      autorole_id: gV('cfg_autorole_id'),
      goodbye_enabled: gC('cfg_goodbye_enabled'),
      goodbye_message: gV('cfg_goodbye_message'),
      modlog_channel_id: gV('cfg_modlog_channel_id'),
    };
    try {
      await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/settings', {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
      $('settings-save-status').textContent = 'Pengaturan server & sensor kata berhasil disimpan secara real-time.';
      $('settings-save-status').style.color = '#C4A4DA';
      notify('Pengaturan server tersimpan.');
    } catch (err) {
      $('settings-save-status').textContent = err.message;
      $('settings-save-status').style.color = '#FDA4AF';
      notify(err.message, true);
    }
  }

  // =========================================================================
  // Event Wiring & Bootstrap
  // =========================================================================
  function wireEvents() {
    $('btn-discord-login').addEventListener('click', startDiscordLogin);
    $('btn-auth-action').addEventListener('click', () => (state.user ? logout() : startDiscordLogin()));

    $('guild-select').addEventListener('change', (e) => {
      state.guildId = e.target.value;
      window.localStorage.setItem('athenaa_last_guild_id', state.guildId);
      renderUserHeader();
      connectWebSocket();
      loadMusicState();
      loadAcademy();
      if (state.activeTab === 'rpg') loadRpg();
      if (state.activeTab === 'settings') loadSettings();
    });

    document.querySelectorAll('[data-tab]').forEach((btn) =>
      btn.addEventListener('click', () => switchTab(btn.getAttribute('data-tab')))
    );

    // Search Input + Dropdown + Enter-to-Play
    const sInput = $('search-input');
    const sDrop = $('search-dropdown');
    sInput.addEventListener('input', () => {
      const q = sInput.value.trim();
      clearTimeout(state.searchTimer);
      if (!q) {
        state.searchResults = [];
        sDrop.classList.remove('open');
        return;
      }
      renderSearchDropdown([], true);
      state.searchTimer = setTimeout(async () => {
        try {
          const data = await apiJson('/api/music/search?q=' + encodeURIComponent(q));
          state.searchResults = Array.isArray(data.results) ? data.results : [];
          renderSearchDropdown(state.searchResults, false);
        } catch {
          state.searchResults = [];
          renderSearchDropdown([], false);
        }
      }, 220);
    });
    sInput.addEventListener('focus', () => {
      if (sInput.value.trim() && state.searchResults.length) sDrop.classList.add('open');
    });
    sInput.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') {
        const q = sInput.value.trim();
        if (!q) return;
        ev.preventDefault();
        handleSearchEnter(q);
      } else if (ev.key === 'Escape') {
        sDrop.classList.remove('open');
        sInput.blur();
      }
    });
    document.addEventListener('click', (ev) => {
      if (!ev.target.closest('#search-wrap')) sDrop.classList.remove('open');
    });
    document.querySelectorAll('[data-mini-tab]').forEach((btn) =>
      btn.addEventListener('click', () => {
        state.miniTab = btn.getAttribute('data-mini-tab') || 'upnext';
        document.querySelectorAll('[data-mini-tab]').forEach((b) => b.classList.toggle('active', b === btn));
        if (state.music) {
          renderMiniPlayerList(
            Array.isArray(state.music.queue) ? state.music.queue : [],
            Array.isArray(state.music.recent_tracks) ? state.music.recent_tracks : []
          );
        }
      })
    );

    document.addEventListener('keydown', (ev) => {
      if ((ev.metaKey || ev.ctrlKey) && ev.key.toLowerCase() === 'k') {
        ev.preventDefault();
        sInput.focus();
        sInput.select();
        return;
      }
      const tag = (ev.target && ev.target.tagName) ? ev.target.tagName.toLowerCase() : '';
      if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
      if (ev.code === 'Space') {
        ev.preventDefault();
        const paused = !state.music || state.music.is_paused || !state.music.is_playing;
        sendControl(paused ? 'resume' : 'pause');
      } else if (ev.shiftKey && ev.key === 'ArrowRight') {
        ev.preventDefault();
        sendControl('skip');
      }
    });

    // Player & Dock Controls
    const togglePlay = () => {
      const paused = !state.music || state.music.is_paused || !state.music.is_playing;
      sendControl(paused ? 'resume' : 'pause');
    };
    $('btn-play-pause').addEventListener('click', togglePlay);
    $('dock-play').addEventListener('click', togglePlay);
    $('btn-skip').addEventListener('click', () => sendControl('skip'));
    $('dock-skip').addEventListener('click', () => sendControl('skip'));
    $('btn-replay').addEventListener('click', () => sendControl('replay'));
    $('btn-stop').addEventListener('click', () => sendControl('stop'));
    $('btn-clear-q-inline').addEventListener('click', () => sendControl('clear_queue'));
    $('btn-clear-q').addEventListener('click', () => sendControl('clear_queue'));
    $('btn-shuffle-q').addEventListener('click', () => sendControl('shuffle'));
    $('dock-shuffle').addEventListener('click', () => sendControl('shuffle'));

    $('dock-loop').addEventListener('click', () => {
      const cur = (state.music && state.music.loop_mode) || 'off';
      const nxt = cur === 'off' ? 'one' : cur === 'one' ? 'queue' : 'off';
      sendControl('loop', nxt);
    });
    $('btn-autoplay').addEventListener('click', () => sendControl('autoplay', !(state.music && state.music.autoplay)));
    $('btn-247').addEventListener('click', () => sendControl('mode_247', !(state.music && state.music.mode_247)));
    $('seek-slider').addEventListener('change', (e) => sendControl('seek', Number(e.target.value)));
    $('vol-slider').addEventListener('change', (e) => sendControl('volume', Number(e.target.value)));

    // DSP Filter Pills
    document.querySelectorAll('#dsp-pills .rc-pill').forEach((btn) =>
      btn.addEventListener('click', () => sendControl('filter', btn.getAttribute('data-dsp')))
    );

    // Academy & AFK & Settings forms
    $('btn-sync-waskita').addEventListener('click', async () => {
      try {
        await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/tasks/sync-moodle', { method: 'POST', body: '{}' });
        notify('Sinkronisasi kalender Waskita selesai.');
        loadAcademy();
      } catch (err) { notify(err.message, true); }
    });
    $('form-add-task').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/tasks', {
          method: 'POST',
          body: JSON.stringify({
            course_name: $('task-course').value.trim(),
            title: $('task-title').value.trim(),
            deadline_iso: new Date($('task-deadline').value).toISOString(),
          }),
        });
        $('form-add-task').reset();
        notify('Tugas berhasil ditambahkan.');
        loadAcademy();
      } catch (err) { notify(err.message, true); }
    });
    $('module-file-input').addEventListener('change', (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/modules/upload', {
            method: 'POST',
            body: JSON.stringify({ filename: file.name, size_bytes: file.size, content_base64: reader.result }),
          });
          notify('Modul berhasil diunggah.');
          loadAcademy();
        } catch (err) { notify(err.message, true); }
      };
      reader.readAsDataURL(file);
      e.target.value = '';
    });
    $('form-set-afk').addEventListener('submit', async (e) => {
      e.preventDefault();
      try {
        await apiJson('/api/guilds/' + encodeURIComponent(state.guildId) + '/afk', {
          method: 'POST',
          body: JSON.stringify({ reason: $('afk-reason').value.trim() }),
        });
        $('afk-reason').value = '';
        notify('Status AFK dipasang.');
        loadRpg();
      } catch (err) { notify(err.message, true); }
    });
    $('btn-save-settings').addEventListener('click', saveSettings);

    // Smooth 1s local scrubber tick when playing
    clearInterval(state.tickTimer);
    state.tickTimer = setInterval(() => {
      if (state.music && state.music.is_playing && !state.music.is_paused && state.music.current_track) {
        const dur = Number(state.music.current_track.duration_sec) || 0;
        if (state.music.position_sec < dur) {
          state.music.position_sec += 1;
          $('time-pos').textContent = fmtTime(state.music.position_sec);
          $('seek-slider').value = String(state.music.position_sec);
          highlightActiveLyric(state.music.position_sec);
        }
      }
    }, 1000);
  }

  function initCustomSelects() {
    document.querySelectorAll('select.rc-select').forEach((sel) => {
      if (sel._rcEnhanced) return;
      sel._rcEnhanced = true;
      sel.classList.add('rc-select-native-hidden');
      sel.tabIndex = -1;

      const wrap = document.createElement('div');
      wrap.className = 'rc-cselect';

      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'rc-cselect-btn';
      btn.setAttribute('aria-haspopup', 'listbox');
      btn.setAttribute('aria-expanded', 'false');
      if (sel.getAttribute('aria-label')) {
        btn.setAttribute('aria-label', sel.getAttribute('aria-label'));
      }

      const lbl = document.createElement('span');
      lbl.className = 'rc-cselect-label';
      lbl.textContent = 'Pilih Server';

      const chev = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      chev.setAttribute('width', '13');
      chev.setAttribute('height', '13');
      chev.setAttribute('viewBox', '0 0 24 24');
      chev.setAttribute('fill', 'none');
      chev.setAttribute('stroke', '#C4A4DA');
      chev.setAttribute('stroke-width', '2.2');
      chev.setAttribute('aria-hidden', 'true');
      chev.classList.add('rc-cselect-chev');
      chev.innerHTML = '<polyline points="6 9 12 15 18 9"></polyline>';

      btn.appendChild(lbl);
      btn.appendChild(chev);

      const menu = document.createElement('div');
      menu.className = 'rc-cselect-menu hidden';
      menu.setAttribute('role', 'listbox');

      wrap.appendChild(btn);
      wrap.appendChild(menu);
      sel.parentNode.insertBefore(wrap, sel.nextSibling);

      let activeIdx = 0;

      function closeMenu(restoreFocus) {
        wrap.classList.remove('open');
        menu.classList.add('hidden');
        btn.setAttribute('aria-expanded', 'false');
        if (restoreFocus) btn.focus();
      }

      function renderOptions() {
        const opts = Array.from(sel.options);
        const selIdx = sel.selectedIndex >= 0 ? sel.selectedIndex : 0;
        const currentOpt = opts[selIdx];
        lbl.textContent = currentOpt ? currentOpt.textContent : 'Pilih Server';
        activeIdx = selIdx;
        menu.innerHTML = '';

        opts.forEach((o, idx) => {
          const row = document.createElement('div');
          const isSelected = idx === selIdx;
          row.className = 'rc-cselect-opt' + (isSelected ? ' selected' : '');
          row.setAttribute('role', 'option');
          row.setAttribute('aria-selected', isSelected ? 'true' : 'false');

          const txt = document.createElement('span');
          txt.className = 'rc-cselect-opt-txt';
          txt.textContent = o.textContent;
          row.appendChild(txt);

          if (isSelected) {
            const tick = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
            tick.setAttribute('width', '13');
            tick.setAttribute('height', '13');
            tick.setAttribute('viewBox', '0 0 24 24');
            tick.setAttribute('fill', 'none');
            tick.setAttribute('stroke', '#C4A4DA');
            tick.setAttribute('stroke-width', '2.5');
            tick.setAttribute('aria-hidden', 'true');
            tick.innerHTML = '<polyline points="20 6 9 17 4 12"></polyline>';
            row.appendChild(tick);
          }

          row.addEventListener('mouseenter', () => {
            activeIdx = idx;
            Array.from(menu.children).forEach((c, ci) => c.classList.toggle('focused', ci === idx));
          });

          row.addEventListener('click', () => {
            if (sel.value !== o.value) {
              sel.value = o.value;
              sel.dispatchEvent(new Event('change', { bubbles: true }));
            }
            renderOptions();
            closeMenu(true);
          });

          menu.appendChild(row);
        });
      }

      function openMenu() {
        renderOptions();
        wrap.classList.add('open');
        menu.classList.remove('hidden');
        btn.setAttribute('aria-expanded', 'true');
        Array.from(menu.children).forEach((c, ci) => c.classList.toggle('focused', ci === activeIdx));
        Array.from(menu.querySelectorAll('.rc-cselect-opt')).slice(0, 14).forEach((el, idx) => {
          if (typeof el.animate === 'function') {
            try {
              el.animate(
                [
                  { opacity: 0, transform: 'translateY(6px)' },
                  { opacity: 1, transform: 'translateY(0)' },
                ],
                { duration: 210, delay: idx * 20, easing: Motion.EASE, fill: 'both' }
              );
            } catch {}
          }
        });
      }

      let targetScroll = 0;
      let wheelRaf = 0;
      menu.addEventListener('wheel', (ev) => {
        if (menu.scrollHeight <= menu.clientHeight) return;
        ev.preventDefault();
        ev.stopPropagation();
        if (!wheelRaf) targetScroll = menu.scrollTop;
        const maxScroll = Math.max(0, menu.scrollHeight - menu.clientHeight);
        targetScroll = Math.max(0, Math.min(maxScroll, targetScroll + ev.deltaY));
        if (!wheelRaf) {
          const tick = () => {
            const diff = targetScroll - menu.scrollTop;
            if (Math.abs(diff) < 0.6) {
              menu.scrollTop = targetScroll;
              wheelRaf = 0;
              return;
            }
            menu.scrollTop += diff * 0.24;
            wheelRaf = requestAnimationFrame(tick);
          };
          wheelRaf = requestAnimationFrame(tick);
        }
      }, { passive: false });

      btn.addEventListener('click', () => {
        if (wrap.classList.contains('open')) closeMenu(false);
        else openMenu();
      });

      wrap.addEventListener('keydown', (ev) => {
        const opts = Array.from(sel.options);
        if (!opts.length) return;
        const isOpen = wrap.classList.contains('open');
        if (!isOpen) {
          if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp' || ev.key === 'Enter' || ev.key === ' ') {
            ev.preventDefault();
            openMenu();
          }
          return;
        }
        if (ev.key === 'Escape') {
          ev.preventDefault();
          closeMenu(true);
        } else if (ev.key === 'Tab') {
          closeMenu(false);
        } else if (ev.key === 'ArrowDown') {
          ev.preventDefault();
          activeIdx = (activeIdx + 1) % opts.length;
          Array.from(menu.children).forEach((c, ci) => c.classList.toggle('focused', ci === activeIdx));
        } else if (ev.key === 'ArrowUp') {
          ev.preventDefault();
          activeIdx = (activeIdx - 1 + opts.length) % opts.length;
          Array.from(menu.children).forEach((c, ci) => c.classList.toggle('focused', ci === activeIdx));
        } else if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          const chosen = opts[activeIdx];
          if (chosen && sel.value !== chosen.value) {
            sel.value = chosen.value;
            sel.dispatchEvent(new Event('change', { bubbles: true }));
          }
          renderOptions();
          closeMenu(true);
        }
      });

      document.addEventListener('mousedown', (ev) => {
        if (wrap.classList.contains('open') && !wrap.contains(ev.target)) {
          closeMenu(false);
        }
      });

      const mo = new MutationObserver(() => renderOptions());
      mo.observe(sel, { childList: true, subtree: true, attributes: true });

      sel._rcSync = renderOptions;
      renderOptions();
    });
  }

  async function bootstrap() {
    initCustomSelects();
    initAmbientVisualizer();
    Motion.bootEntrance();
    await checkSession();
    if (!state.user && state.oauthConfigured) {
      return;
    }
    await loadGuilds();
    connectWebSocket();
    loadMusicState();
    loadAcademy();
  }

  wireEvents();
  bootstrap();
})();
