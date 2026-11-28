<script>
  import { onMount } from 'svelte';
  import HeroCube from './lib/HeroCube.svelte';

  // Dashboard / Backend state
  let activeSection = $state('overview'); // 'overview' | 'runs' | 'keys' | 'setup' | 'run-detail'
  let controlTab = $state('setup'); // default to 'setup' for unauthenticated visitors; switches to 'runs' when authenticated

  let authState = $state({
    authenticated: false,
    mode: 'github', // 'admin' | 'github'
    githubEnabled: false,
    githubSignedIn: false,
    repo: '',
    githubSlug: 'formallabs',
    workflowPublisher: 'junejakushal/formallabs-hacksgiving/.github/workflows/verify.yml',
    workflowRelease: 'main'
  });

  let runs = $state([]);
  let keys = $state([]);
  let repos = $state({});
  let selectedRepoFilter = $state('');
  let selectedRun = $state(null);
  let selectedRunEvents = $state([]);

  // Admin Login Modal / Inline Form
  let showAuthModal = $state(false);
  let adminPassword = $state('');
  let authError = $state('');
  let loading = $state(false);

  // API Key Creation State
  let newKeyLabel = $state('');
  let createdKeyToken = $state('');
  let keyCopied = $state(false);


  function getAuthHeaders() {
    const headers = { 'Content-Type': 'application/json' };
    const savedBasic = sessionStorage.getItem('fl_basic_auth');
    if (savedBasic) {
      headers['Authorization'] = `Basic ${savedBasic}`;
    }
    return headers;
  }

  async function fetchDashboardState(quiet = false) {
    if (!quiet) loading = true;
    try {
      const q = selectedRepoFilter ? `?repo=${encodeURIComponent(selectedRepoFilter)}` : '';
      const res = await fetch(`/api/ui/state${q}`, {
        headers: getAuthHeaders(),
        credentials: 'same-origin'
      });
      if (res.status === 401) {
        authState.authenticated = false;
        loading = false;
        return;
      }
      if (res.ok) {
        const data = await res.json();
        const wasAuthed = authState.authenticated;
        authState = {
          authenticated: data.authenticated,
          mode: data.mode || 'github',
          githubEnabled: Boolean(data.github_enabled),
          githubSignedIn: Boolean(data.github_signed_in),
          repo: data.repo || '',
          githubSlug: data.github_slug || 'formallabs',
          workflowPublisher: data.workflow_publisher || 'junejakushal/formallabs-hacksgiving/.github/workflows/verify.yml',
          workflowRelease: data.workflow_release || 'main'
        };
        runs = data.runs || [];
        keys = data.keys || [];
        repos = data.repos || {};
        if (data.authenticated && !wasAuthed && window.location.pathname === '/') {
          controlTab = 'runs';
        }
      }
    } catch (e) {
      // keep existing UI state if offline
    } finally {
      if (!quiet) loading = false;
    }
  }

  async function openRunDetail(runId, pushHistory = true) {
    loading = true;
    try {
      const res = await fetch(`/api/ui/runs/${runId}`, {
        headers: getAuthHeaders(),
        credentials: 'same-origin'
      });
      if (res.status === 401) {
        showAuthModal = true;
        loading = false;
        return;
      }
      if (res.ok) {
        const data = await res.json();
        selectedRun = data.run;
        selectedRunEvents = data.events || [];
        activeSection = 'run-detail';
        if (pushHistory) {
          window.history.pushState({}, '', `/runs/${runId}`);
        }
        const el = document.getElementById('dashboard');
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }
    } finally {
      loading = false;
    }
  }

  async function handleAdminSignIn(e) {
    e.preventDefault();
    authError = '';
    const token = btoa(`admin:${adminPassword}`);
    sessionStorage.setItem('fl_basic_auth', token);
    const res = await fetch('/api/ui/state', {
      headers: getAuthHeaders(),
      credentials: 'same-origin'
    });
    if (res.ok) {
      const data = await res.json();
      if (data.authenticated) {
        showAuthModal = false;
        adminPassword = '';
        await fetchDashboardState();
        return;
      }
    }
    sessionStorage.removeItem('fl_basic_auth');
    authError = 'Invalid admin password. Try your FORMALLABS_ADMIN_PASSWORD.';
  }

  function signOutAdmin() {
    sessionStorage.removeItem('fl_basic_auth');
    authState.authenticated = false;
    runs = [];
    keys = [];
  }

  async function createApiKey(e) {
    e.preventDefault();
    if (!newKeyLabel.trim()) return;
    if (!authState.authenticated) {
      showAuthModal = true;
      return;
    }
    const res = await fetch('/api/ui/keys', {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({ label: newKeyLabel.trim() })
    });
    if (res.status === 401) {
      showAuthModal = true;
      return;
    }
    if (res.ok) {
      const data = await res.json();
      createdKeyToken = data.token;
      newKeyLabel = '';
      await fetchDashboardState(true);
    }
  }

  async function revokeApiKey(id) {
    const res = await fetch('/api/ui/keys', {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify({ revoke: id })
    });
    if (res.ok) {
      await fetchDashboardState(true);
    }
  }

  function navigateTo(view, path = '/') {
    activeSection = view;
    if (view === 'runs' || view === 'keys' || view === 'setup') {
      controlTab = view;
    }
    window.history.pushState({}, '', path);
    if (view !== 'overview') {
      const el = document.getElementById('dashboard');
      if (el) el.scrollIntoView({ behavior: 'smooth' });
    } else {
      window.scrollTo({ top: 0, behavior: 'smooth' });
    }
  }

  function statusClass(run) {
    if (!run) return 'status-skipped';
    const st = run.status;
    if (st === 'running' || st === 'queued') return 'status-running';
    if (st === 'errored') return 'status-flagged';
    if (st === 'skipped' || st === 'inconclusive') return 'status-skipped';
    const res = run.result || {};
    if (res.flagged || res.verdict === 'Flagged') return 'status-flagged';
    return 'status-passed';
  }

  function statusLabel(run) {
    if (!run) return 'Unknown';
    const res = run.result || {};
    if (run.status === 'completed') {
      if (res.verdict) return res.verdict;
      return res.flagged ? 'Flagged' : 'Passed';
    }
    return run.status.charAt(0).toUpperCase() + run.status.slice(1);
  }

  onMount(() => {
    const path = window.location.pathname;
    fetchDashboardState().then(() => {
      const match = path.match(/^\/runs\/([a-f0-9]{24})$/);
      if (match) {
        openRunDetail(match[1], false);
      } else if (path === '/keys') {
        controlTab = 'keys';
        const el = document.getElementById('dashboard');
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      } else if (path === '/setup') {
        controlTab = 'setup';
        const el = document.getElementById('dashboard');
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }
    });

    const interval = setInterval(() => {
      if (authState.authenticated) {
        const hasActive = runs.some(r => r.status === 'queued' || r.status === 'running');
        if (hasActive) {
          fetchDashboardState(true);
          if (activeSection === 'run-detail' && selectedRun) {
            openRunDetail(selectedRun.id, false);
          }
        }
      }
    }, 3000);

    return () => clearInterval(interval);
  });
</script>

<!-- Sticky Frosted Resend Navbar -->
<header class="navbar">
  <div class="nav-inner">
    <a href="/" class="brand" onclick={(e) => { e.preventDefault(); navigateTo('overview', '/'); }}>
      <span class="brand-cube"></span>
      <span class="brand-text">FormalLabs</span>
    </a>

    <nav class="nav-links">
      {#if authState.authenticated}
        <a href="#dashboard" class="nav-link" onclick={(e) => { e.preventDefault(); navigateTo('runs', '/'); }}>
          Runs
        </a>
      {/if}
      {#if authState.authenticated && authState.mode === 'admin'}
        <a href="/keys" class="nav-link" onclick={(e) => { e.preventDefault(); navigateTo('keys', '/keys'); }}>
          API Keys
        </a>
      {/if}
      <a href="/setup" class="nav-link" onclick={(e) => { e.preventDefault(); navigateTo('setup', '/setup'); }}>
        GitHub App
      </a>
      <a href="#proof-workbench" class="nav-link" onclick={(e) => {
        e.preventDefault();
        const el = document.querySelector('.inspector-window');
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }}>
        Proofs
      </a>
      <a href="/health" target="_blank" class="nav-link">
        Status
      </a>
    </nav>

    <div class="nav-actions">
      {#if authState.githubEnabled && !authState.githubSignedIn}
        <a href="/github/login" class="btn-ghost">Sign in with GitHub</a>
      {/if}

      {#if authState.authenticated}
        <span class="auth-indicator font-mono-code">
          <span class="pulse-dot" style="color: #10b981;"></span>
          {authState.githubSignedIn ? 'GitHub OAuth' : 'Operator'}
        </span>
        {#if authState.githubSignedIn}
          <form method="post" action="/github/logout" style="display:inline;">
            <button type="submit" class="btn-ghost">Sign out</button>
          </form>
        {:else}
          <button class="btn-ghost" onclick={signOutAdmin}>Lock</button>
        {/if}
      {:else}
        <button class="btn-ghost" onclick={() => (showAuthModal = true)}>Sign in</button>
      {/if}

      <button
        class="btn-glass"
        onclick={() => {
          const el = document.getElementById('dashboard');
          if (el) el.scrollIntoView({ behavior: 'smooth' });
        }}
      >
        <span>Open Console</span>
        <span>→</span>
      </button>
    </div>
  </div>
</header>

<main>
  <!-- HERO SECTION (Resend Asymmetric 2-Column Split) -->
  <section class="hero-section">
    <div class="hero-container">
      <div class="hero-left">
        <a
          href="#dashboard"
          class="rainbow-pill"
          onclick={(e) => {
            e.preventDefault();
            const el = document.getElementById('dashboard');
            if (el) el.scrollIntoView({ behavior: 'smooth' });
          }}
        >
          <span class="pulse-dot" style="color: #10b981;"></span>
          <span>Forma SMT Proof Pilot & Fly Sprites Verification</span>
          <span style="color: #71717a;">›</span>
        </a>

        <h1 class="hero-h1 font-serif-display text-gradient-metallic">
          Verification for<br />developers
        </h1>

        <p class="hero-subtitle">
          The formal verification engine for modern GitHub engineering teams. Evaluate finite-domain invariants and SMT obligations on isolated Fly Sprites—with instant Resend alerts when regressions surface.
        </p>

        <div class="hero-ctas">
          <button
            class="btn-glass hero-btn"
            onclick={() => {
              const el = document.getElementById('dashboard');
              if (el) el.scrollIntoView({ behavior: 'smooth' });
            }}
          >
            <span>Launch Live Console</span>
            <span>→</span>
          </button>

          <button
            class="btn-ghost hero-btn"
            onclick={() => navigateTo('setup', '/setup')}
          >
            <span>GitHub OIDC Setup</span>
            <span style="color: #71717a;">›</span>
          </button>
        </div>
      </div>

      <div class="hero-right">
        <HeroCube />
      </div>
    </div>
  </section>

  <!-- INTERACTIVE LIVE CONTROL CENTER ("Everything in your control") -->
  <section id="dashboard" class="spotlight-horizon control-section">
    <div class="control-container">
      <div class="control-header">
        <div class="squircle-3d" style="--glow-color: rgba(168, 85, 247, 0.4);">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#c084fc" stroke-width="1.75">
            <rect x="3" y="3" width="18" height="18" rx="3"></rect>
            <path d="M3 9h18"></path>
            <path d="M9 21V9"></path>
          </svg>
        </div>

        <h2 class="control-h2 text-gradient-metallic">Everything in your control</h2>
        <p class="control-sub">
          Inspect live advisory runs, drill into counterexample evidence, manage repository-scoped CI keys, and configure zero-secret GitHub Actions OIDC.
        </p>
      </div>

      <!-- Resend-style illuminated tab selector -->
      <div class="control-tabs">
        {#if authState.authenticated}
          <button
            class="control-tab-card {controlTab === 'runs' && activeSection !== 'run-detail' ? 'active' : ''}"
            onclick={() => { controlTab = 'runs'; activeSection = 'runs'; window.history.pushState({}, '', '/'); }}
          >
            <div class="tab-card-top">
              <span class="tab-icon">◈</span>
              <span class="tab-title">Verification Runs</span>
              <span class="tab-count font-mono-code">{runs.length}</span>
            </div>
            <p class="tab-desc">Authorized commit verification logs for your selected repository.</p>
            <div class="tab-bottom-glow"></div>
          </button>
        {/if}

        {#if authState.authenticated && authState.mode === 'admin'}
          <button
            class="control-tab-card {controlTab === 'keys' && activeSection !== 'run-detail' ? 'active' : ''}"
            onclick={() => { controlTab = 'keys'; activeSection = 'keys'; window.history.pushState({}, '', '/keys'); }}
          >
            <div class="tab-card-top">
              <span class="tab-icon">⌘</span>
              <span class="tab-title">CI API Keys</span>
              <span class="tab-count font-mono-code">{keys.filter(k => !k.revoked).length} active</span>
            </div>
            <p class="tab-desc">Mint and revoke SHA-256 hashed Bearer keys scoped to {authState.repo}.</p>
            <div class="tab-bottom-glow"></div>
          </button>
        {/if}

        <button
          class="control-tab-card {controlTab === 'setup' && activeSection !== 'run-detail' ? 'active' : ''}"
          onclick={() => { controlTab = 'setup'; activeSection = 'setup'; window.history.pushState({}, '', '/setup'); }}
        >
          <div class="tab-card-top">
            <span class="tab-icon">✦</span>
            <span class="tab-title">GitHub OIDC & Forma Setup</span>
            <span class="tab-count font-mono-code">Workflow</span>
          </div>
          <p class="tab-desc">Self-serve GitHub App onboarding and reusable workflow YAML for zero-secret verification.</p>
          <div class="tab-bottom-glow"></div>
        </button>
      </div>

      <!-- Main Console Frame -->
      <div class="console-frame bento-card">
        <div class="console-topbar">
          <div class="window-dots">
            <span class="dot red"></span>
            <span class="dot yellow"></span>
            <span class="dot green"></span>
          </div>

          <div class="console-breadcrumb font-mono-code">
            <span>formallabs</span>
            {#if authState.authenticated && authState.repo}
              <span class="sep">/</span>
              <span>{authState.repo}</span>
            {/if}
            {#if activeSection === 'run-detail' && selectedRun}
              <span class="sep">/</span>
              <span class="crumb-highlight">runs/{selectedRun.id.slice(0, 10)}</span>
            {:else}
              <span class="sep">/</span>
              <span class="crumb-highlight">{controlTab}</span>
            {/if}
          </div>

          <div class="console-actions">
            {#if authState.authenticated}
              <button class="console-action-btn font-mono-code" onclick={() => fetchDashboardState()}>
                ↻ Refresh
              </button>
            {:else if authState.githubEnabled}
              <a href="/github/login" class="console-action-btn highlight font-mono-code">
                Sign in with GitHub →
              </a>
            {:else}
              <button class="console-action-btn highlight font-mono-code" onclick={() => (showAuthModal = true)}>
                Unlock Operator Console →
              </button>
            {/if}
          </div>
        </div>


        <!-- Auth Gate or Active Tab Body -->
        {#if !authState.authenticated && controlTab !== 'setup'}
          <div class="auth-gate">
            <div class="auth-gate-box">
              <div class="auth-badge font-mono-code">AUTHORIZED REPOSITORY ACCESS ONLY</div>
              <h3>Sign in to view verification runs for your repository</h3>
              <p>
                Verification logs are private to authorized repository collaborators. Sign in with GitHub to select a connected repository, or unlock with an operator password.
              </p>
              {#if authState.githubEnabled}
                <div style="margin: 8px 0 12px;">
                  <a href="/github/login" class="btn-primary-white">Sign in with GitHub</a>
                </div>
              {/if}
              <form class="inline-auth-form" onsubmit={handleAdminSignIn}>
                <input
                  type="password"
                  placeholder="Operator password"
                  bind:value={adminPassword}
                  class="auth-input font-mono-code"
                  required
                />
                <button type="submit" class="btn-glass">Operator Unlock</button>
              </form>
              {#if authError}
                <p class="auth-err">{authError}</p>
              {/if}
            </div>
          </div>

        {:else if activeSection === 'run-detail' && selectedRun}
          <!-- RUN DETAILS VIEW -->
          <div class="console-body">
            <div class="detail-header">
              <button
                class="back-btn font-mono-code"
                onclick={() => { activeSection = 'runs'; controlTab = 'runs'; window.history.pushState({}, '', '/'); }}
              >
                ← Back to Runs
              </button>

              <div class="detail-title-row">
                <div>
                  <h3 class="detail-title font-mono-code">
                    {selectedRun.repo} <span class="muted">@</span> {selectedRun.sha.slice(0, 7)}
                  </h3>
                  <p class="detail-sub font-mono-code">
                    Run ID: {selectedRun.id} · Ref: {selectedRun.ref} · Job #{selectedRun.job} (Attempt {selectedRun.attempt})
                  </p>
                </div>
                <div class="detail-badges">
                  <span class="status-badge {statusClass(selectedRun)}">
                    <span class="pulse-dot"></span>
                    {statusLabel(selectedRun)}
                  </span>
                </div>
              </div>
            </div>

            <div class="detail-cards">
              <div class="metric-box">
                <span class="metric-label">VERIFICATION ENGINE</span>
                <strong class="font-mono-code">{selectedRun.result?.engine || 'Forma SMT'} {selectedRun.result?.revision || ''}</strong>
              </div>
              <div class="metric-box">
                <span class="metric-label">DURATION</span>
                <strong class="font-mono-code">{selectedRun.duration || '—'}</strong>
              </div>
              <div class="metric-box">
                <span class="metric-label">RESEND NOTIFICATION</span>
                <strong class="font-mono-code">{selectedRun.notification || 'Pending evaluation'}</strong>
              </div>
              <div class="metric-box">
                <span class="metric-label">CASES EVALUATED</span>
                <strong class="font-mono-code">{selectedRun.result?.cases ?? (selectedRun.result?.obligations ? 'SMT VIR' : '9')}</strong>
              </div>
            </div>

            <div class="detail-split">
              <!-- Event Timeline -->
              <div class="detail-pane">
                <div class="pane-head font-mono-code">WORKER EXECUTION TIMELINE</div>
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>Time (UTC)</th>
                      <th>Event</th>
                    </tr>
                  </thead>
                  <tbody>
                    {#each selectedRunEvents as ev, idx (idx)}
                      <tr>
                        <td class="font-mono-code muted">{ev.time}</td>
                        <td>{ev.message}</td>
                      </tr>
                    {:else}
                      <tr>
                        <td colspan="2" class="muted">Waiting for worker events…</td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
              </div>

              <!-- Evidence & Summary -->
              <div class="detail-pane">
                <div class="pane-head font-mono-code">CHECK SUMMARY & COUNTEREXAMPLE EVIDENCE</div>
                <div class="summary-callout">
                  <p>{selectedRun.result?.summary || 'Waiting for verification results…'}</p>
                </div>
                <pre class="evidence-pre font-mono-code">{JSON.stringify(selectedRun.result?.evidence ?? selectedRun.result?.obligations ?? [], null, 2)}</pre>
              </div>
            </div>
          </div>

        {:else if controlTab === 'runs'}
          <!-- RUNS TABLE VIEW -->
          <div class="console-body">
            {#if authState.mode === 'github'}
              <div class="filter-bar" style="margin-bottom: 20px;">
                <label class="font-mono-code" style="display: flex; align-items: center; gap: 12px;">
                  <span>Authorized Repository</span>
                  <select
                    class="sim-select font-mono-code"
                    bind:value={selectedRepoFilter}
                    onchange={() => fetchDashboardState()}
                  >
                    <option value="">Select a connected repository…</option>
                    {#each Object.entries(repos) as [id, name] (id)}
                      <option value={id}>{name}</option>
                    {/each}
                  </select>
                </label>
              </div>
            {/if}

            {#if authState.mode === 'github' && !selectedRepoFilter}
              <div class="empty-state">
                <h4>Select an authorized repository</h4>
                <p>Choose one of your connected GitHub repositories above to inspect its verification run logs.</p>
              </div>
            {:else if runs.length === 0}
              <div class="empty-state">
                <h4>No verification runs recorded for this repository</h4>
                <p>Push a commit with a VIR artifact to start a verification run.</p>
              </div>
            {:else}
              <div class="table-wrap">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>Repository / Ref</th>
                      <th>Commit SHA</th>
                      <th>Verdict</th>
                      <th>Engine</th>
                      <th>Duration</th>
                      <th>Resend Alert</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {#each runs as run (run.id)}
                      <tr class="clickable-row" onclick={() => openRunDetail(run.id)}>
                        <td>
                          <div class="repo-cell">
                            <strong>{run.repo}</strong>
                            <span class="ref-pill font-mono-code">{run.ref}</span>
                          </div>
                        </td>
                        <td class="font-mono-code">
                          <a
                            href="/runs/{run.id}"
                            class="sha-link"
                            onclick={(e) => { e.preventDefault(); e.stopPropagation(); openRunDetail(run.id); }}
                          >
                            {run.sha.slice(0, 7)}
                          </a>
                        </td>
                        <td>
                          <span class="status-badge {statusClass(run)}">
                            <span class="pulse-dot"></span>
                            {statusLabel(run)}
                          </span>
                        </td>
                        <td class="font-mono-code muted">{run.engine || 'Forma SMT'}</td>
                        <td class="font-mono-code muted">{run.duration}</td>
                        <td class="font-mono-code muted">{run.notification || '—'}</td>
                        <td class="row-arrow font-mono-code">Inspect →</td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
              </div>
            {/if}
          </div>

        {:else if controlTab === 'keys'}
          <!-- API KEYS VIEW -->
          <div class="console-body">
            <div class="keys-header">
              <div>
                <h3>Repository CI Credentials</h3>
                <p class="muted">Create SHA-256 hashed Bearer tokens for <code class="font-mono-code">{authState.repo}</code>.</p>
              </div>

              <form class="create-key-form" onsubmit={createApiKey}>
                <input
                  type="text"
                  placeholder="Key label (e.g. github-actions-prod)"
                  maxlength="80"
                  bind:value={newKeyLabel}
                  class="auth-input font-mono-code"
                  required
                />
                <button type="submit" class="btn-primary-white">Create Key</button>
              </form>
            </div>

            {#if createdKeyToken}
              <div class="new-key-banner">
                <div class="new-key-top">
                  <span class="status-badge status-passed">New CI Key Created · Shown Once</span>
                  <button
                    class="copy-btn font-mono-code"
                    onclick={() => {
                      navigator.clipboard.writeText(createdKeyToken);
                      keyCopied = true;
                      setTimeout(() => (keyCopied = false), 1800);
                    }}
                  >
                    {keyCopied ? 'Copied ✓' : 'Copy Token'}
                  </button>
                </div>
                <pre class="font-mono-code">{createdKeyToken}</pre>
              </div>
            {/if}

            <div class="table-wrap">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>Label</th>
                    <th>Repository Scope</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {#each keys as k (k.id)}
                    <tr>
                      <td class="font-mono-code"><strong>{k.label}</strong></td>
                      <td class="font-mono-code muted">{k.repo}</td>
                      <td>
                        <span class="status-badge {k.revoked ? 'status-flagged' : 'status-passed'}">
                          {k.revoked ? 'Revoked' : 'Active'}
                        </span>
                      </td>
                      <td>
                        {#if !k.revoked}
                          <button class="revoke-btn font-mono-code" onclick={() => revokeApiKey(k.id)}>
                            Revoke
                          </button>
                        {:else}
                          <span class="muted font-mono-code">—</span>
                        {/if}
                      </td>
                    </tr>
                  {:else}
                    <tr>
                      <td colspan="4" class="muted">No API keys created yet. Create one above to authenticate CI runs.</td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            </div>
          </div>

        {:else if controlTab === 'setup'}
          <!-- SETUP / GITHUB OIDC VIEW -->
          <div class="console-body setup-body">
            <div class="setup-grid">
              <div class="setup-steps">
                <h3>Self-Serve GitHub OIDC Onboarding</h3>
                <p class="muted">
                  Run advisory verification on GitHub pushes with zero long-lived secrets and view results for connected repositories.
                </p>

                <ol class="setup-list">
                  <li>
                    <strong>Sign in with GitHub.</strong> Use an account with access to your target repository.
                  </li>
                  <li>
                    <strong>
                      <a
                        href="https://github.com/apps/{authState.githubSlug}/installations/new"
                        target="_blank"
                        rel="noreferrer"
                        class="accent-link"
                      >
                        Install the FormalLabs GitHub App ↗
                      </a>
                    </strong>
                    Choose <em>Only select repositories</em> and grant read-only repository contents access.
                  </li>
                  <li>
                    <strong>Add the workflow.</strong> Create <code class="font-mono-code">.github/workflows/formallabs.yml</code> with the pinned YAML snippet. GitHub OIDC authenticates each push automatically.
                  </li>
                  <li>
                    <strong>Submit Forma VIR.</strong> Include <code class="font-mono-code">.formallabs/vir.json</code> (up to 256 KiB) for Forma SMT proof obligations.
                  </li>
                </ol>
              </div>

              <div class="setup-yaml">
                <div class="pane-head font-mono-code">.github/workflows/formallabs.yml</div>
                <pre class="evidence-pre font-mono-code">name: FormalLabs
on: [push]
jobs:
  verify:
    permissions:
      id-token: write
    uses: {authState.workflowPublisher}@{authState.workflowRelease || 'f18286ebf66bd6ec97c66de9b29fc55635811938'}</pre>
              </div>
            </div>
          </div>
        {/if}
      </div>
    </div>
  </section>

  <!-- EDITORIAL TESTIMONIAL QUOTE -->
  <section class="quote-section">
    <div class="quote-container">
      <div class="quote-mark">“</div>
      <blockquote class="editorial-quote font-serif-display text-gradient-metallic">
        FormalLabs pairs the speed of ephemeral Fly Sprites with deterministic SMT proof obligations and instant Resend alerts. Every commit carries an auditable mathematical record.
      </blockquote>
      <div class="quote-author">
        <div class="author-avatar">FL</div>
        <div class="author-meta">
          <strong>FormalLabs Systems Architecture</strong>
          <span>Fly Machines · Fly Sprites · Forma SMT · Resend</span>
        </div>
      </div>
    </div>
  </section>

  <!-- FINAL SERIF CTA & GIANT WATERMARK FOOTER -->
  <section class="spotlight-horizon final-cta-section">
    <div class="final-cta-inner">
      <h2 class="final-h2 font-serif-display text-gradient-metallic">
        Verification reimagined.<br />Available today.
      </h2>
      <p class="final-sub">
        Connect your repository in two minutes and evaluate every commit on isolated Fly Sprites.
      </p>
      <div class="hero-ctas" style="justify-content: center;">
        <button
          class="btn-glass hero-btn"
          onclick={() => {
            const el = document.getElementById('dashboard');
            if (el) el.scrollIntoView({ behavior: 'smooth' });
          }}
        >
          <span>Get Started in Console</span>
          <span>→</span>
        </button>
        <button class="btn-ghost hero-btn" onclick={() => navigateTo('setup', '/setup')}>
          <span>Read Onboarding Docs</span>
          <span>›</span>
        </button>
      </div>
    </div>

    <!-- Giant Subtle Background Wordmark -->
    <div class="watermark-word" aria-hidden="true">FORMALLABS</div>

    <!-- Footer -->
    <footer class="footer">
      <div class="footer-grid">
        <div class="footer-brand-col">
          <div class="brand">
            <span class="brand-cube"></span>
            <span class="brand-text">FormalLabs</span>
          </div>
          <p class="footer-addr">
            Sprite-hosted CI verification agent checking explicit invariants over finite domains & Forma SMT artifacts.
          </p>
          <div class="operational-pill font-mono-code">
            <span class="pulse-dot" style="color: #10b981;"></span>
            <span>All verification systems operational</span>
          </div>
        </div>

        <div class="footer-col">
          <h4>Platform</h4>
          <a href="#dashboard" onclick={(e) => { e.preventDefault(); navigateTo('runs', '/'); }}>Verification Runs</a>
          <a href="/keys" onclick={(e) => { e.preventDefault(); navigateTo('keys', '/keys'); }}>CI API Keys</a>
          <a href="/setup" onclick={(e) => { e.preventDefault(); navigateTo('setup', '/setup'); }}>GitHub OIDC</a>
          <a href="/health" target="_blank">Health Endpoint</a>
        </div>

        <div class="footer-col">
          <h4>Engines</h4>
          <a href="#dashboard">Forma SMT Solver</a>
          <a href="#dashboard">Finite-Domain Verifier</a>
          <a href="#dashboard">VIR JSON Artifact</a>
          <a href="#dashboard">Claude Haiku Summaries</a>
        </div>

        <div class="footer-col">
          <h4>Infrastructure</h4>
          <a href="https://fly.io" target="_blank" rel="noreferrer">Fly.io Machines</a>
          <a href="https://sprites.dev" target="_blank" rel="noreferrer">Fly Sprites</a>
          <a href="https://resend.com" target="_blank" rel="noreferrer">Resend Email API</a>
          <a href="https://github.com" target="_blank" rel="noreferrer">GitHub Actions</a>
        </div>
      </div>
    </footer>
  </section>
</main>

<!-- Operator Sign-In Modal -->
{#if showAuthModal}
  <div class="modal-backdrop" role="presentation" onclick={() => (showAuthModal = false)}>
    <div class="modal-card bento-card" role="dialog" tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.key === 'Escape' && (showAuthModal = false)}>
      <div class="modal-head">
        <h3>Operator Authentication</h3>
        <button class="modal-close" onclick={() => (showAuthModal = false)}>✕</button>
      </div>
      <p class="modal-desc">
        Sign in with your <code class="font-mono-code">FORMALLABS_ADMIN_PASSWORD</code> to view and trigger live runs or mint repository CI keys.
      </p>
      <form onsubmit={handleAdminSignIn} class="modal-form">
        <input
          type="password"
          placeholder="Admin password"
          bind:value={adminPassword}
          class="auth-input font-mono-code"
          required
        />
        {#if authError}
          <p class="auth-err">{authError}</p>
        {/if}
        <div class="modal-actions">
          <button type="button" class="btn-ghost" onclick={() => (showAuthModal = false)}>Cancel</button>
          <button type="submit" class="btn-primary-white">Sign In</button>
        </div>
      </form>
    </div>
  </div>
{/if}

<style>
  /* Sticky Frosted Header */
  .navbar {
    position: sticky;
    top: 0;
    z-index: 50;
    background: rgba(0, 0, 0, 0.65);
    backdrop-filter: blur(18px);
    -webkit-backdrop-filter: blur(18px);
    border-bottom: 1px solid var(--border-hairline);
  }

  .nav-inner {
    max-width: 1200px;
    margin: 0 auto;
    padding: 16px 24px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 20px;
  }

  .brand {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    font-weight: 600;
    font-size: 16px;
    letter-spacing: -0.02em;
  }

  .brand-cube {
    width: 20px;
    height: 20px;
    border-radius: 6px;
    background: linear-gradient(135deg, #ffffff 0%, #71717a 100%);
    box-shadow: 0 0 16px rgba(255, 255, 255, 0.35);
    position: relative;
  }
  .brand-cube::after {
    content: "";
    position: absolute;
    inset: 4px;
    border-radius: 3px;
    background: #000000;
  }

  .nav-links {
    display: flex;
    align-items: center;
    gap: 28px;
  }
  @media (max-width: 820px) {
    .nav-links {
      display: none;
    }
  }

  .nav-link {
    font-size: 14px;
    color: var(--text-secondary);
    transition: color 0.15s ease;
  }
  .nav-link:hover {
    color: #ffffff;
  }

  .nav-actions {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .auth-indicator {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    font-size: 12px;
    color: #d4d4d8;
    padding: 5px 11px;
    border-radius: 9999px;
    background: rgba(16, 185, 129, 0.1);
    border: 1px solid rgba(16, 185, 129, 0.25);
  }

  /* Hero Section */
  .hero-section {
    position: relative;
    padding: 64px 0 84px;
    overflow: hidden;
  }

  .hero-container {
    max-width: 1200px;
    margin: 0 auto;
    padding: 0 24px;
    display: grid;
    grid-template-columns: 1.12fr 0.88fr;
    align-items: center;
    gap: 48px;
  }
  @media (max-width: 960px) {
    .hero-container {
      grid-template-columns: 1fr;
      text-align: center;
    }
    .hero-left {
      display: flex;
      flex-direction: column;
      align-items: center;
    }
  }

  .hero-h1 {
    font-size: clamp(3.6rem, 7.2vw, 6.2rem);
    margin: 26px 0 22px;
  }

  .hero-subtitle {
    font-size: 18px;
    line-height: 1.65;
    color: var(--text-secondary);
    max-width: 540px;
    margin-bottom: 34px;
  }

  .hero-ctas {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px;
  }

  .hero-btn {
    padding: 13px 24px;
    font-size: 15px;
  }

  /* Control Center Section */
  .control-section {
    padding: 88px 0;
  }

  .control-container {
    max-width: 1200px;
    margin: 0 auto;
    padding: 0 24px;
  }

  .control-header {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
    margin-bottom: 44px;
  }

  .control-h2 {
    font-size: clamp(2.2rem, 4.5vw, 3.4rem);
    font-weight: 600;
    letter-spacing: -0.035em;
    margin: 20px 0 12px;
  }

  .control-sub {
    color: var(--text-secondary);
    font-size: 16.5px;
    max-width: 620px;
  }

  .control-tabs {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 20px;
    margin-bottom: 28px;
  }
  @media (max-width: 860px) {
    .control-tabs {
      grid-template-columns: 1fr;
    }
  }

  .control-tab-card {
    position: relative;
    text-align: left;
    padding: 22px 24px;
    border-radius: 20px;
    border: 1px solid var(--border-hairline);
    background: rgba(255, 255, 255, 0.015);
    cursor: pointer;
    overflow: hidden;
    transition: all 0.22s ease;
  }
  .control-tab-card:hover {
    border-color: rgba(255, 255, 255, 0.16);
    background: rgba(255, 255, 255, 0.03);
  }
  .control-tab-card.active {
    border-color: rgba(16, 185, 129, 0.4);
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.04) 0%, rgba(16, 185, 129, 0.05) 100%);
  }

  .tab-card-top {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 8px;
  }

  .tab-icon {
    font-size: 16px;
    color: var(--text-muted);
    transition: color 0.2s ease;
  }
  .control-tab-card.active .tab-icon {
    color: #10b981;
    text-shadow: 0 0 12px rgba(16, 185, 129, 0.7);
  }

  .tab-title {
    font-size: 16px;
    font-weight: 600;
    color: #ffffff;
  }

  .tab-count {
    margin-left: auto;
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 9999px;
    background: rgba(255, 255, 255, 0.06);
    color: var(--text-secondary);
  }

  .tab-desc {
    font-size: 13px;
    color: var(--text-secondary);
    line-height: 1.55;
  }

  .tab-bottom-glow {
    position: absolute;
    bottom: -18px;
    left: 20%;
    right: 20%;
    height: 28px;
    background: radial-gradient(ellipse at center, rgba(16, 185, 129, 0.55) 0%, transparent 70%);
    opacity: 0;
    transition: opacity 0.25s ease;
    pointer-events: none;
  }
  .control-tab-card.active .tab-bottom-glow {
    opacity: 1;
  }

  /* Console Frame */
  .console-frame {
    background: #050508;
    min-height: 380px;
  }

  .console-topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 14px;
    padding: 14px 22px;
    border-bottom: 1px solid var(--border-hairline);
    background: rgba(255, 255, 255, 0.02);
  }

  .window-dots {
    display: flex;
    gap: 7px;
  }
  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
  }
  .dot.red { background: #ef4444; opacity: 0.75; }
  .dot.yellow { background: #f59e0b; opacity: 0.75; }
  .dot.green { background: #10b981; opacity: 0.75; }

  .console-breadcrumb {
    font-size: 12px;
    color: var(--text-muted);
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .crumb-highlight {
    color: #e4e4e7;
  }

  .console-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .console-action-btn {
    padding: 6px 12px;
    border-radius: 9px;
    border: 1px solid var(--border-strong);
    background: rgba(255, 255, 255, 0.04);
    color: #e4e4e7;
    font-size: 11.5px;
    cursor: pointer;
    transition: all 0.15s ease;
  }
  .console-action-btn:hover {
    background: rgba(255, 255, 255, 0.1);
    border-color: rgba(255, 255, 255, 0.25);
  }
  .console-action-btn.flagged {
    border-color: rgba(244, 63, 94, 0.35);
    color: #fda4af;
  }
  .console-action-btn.flagged:hover {
    background: rgba(244, 63, 94, 0.15);
  }
  .console-action-btn.highlight {
    border-color: rgba(16, 185, 129, 0.4);
    color: #34d399;
  }


  .console-body {
    padding: 26px;
  }

  /* Auth Gate */
  .auth-gate {
    padding: 56px 24px;
    display: flex;
    justify-content: center;
  }
  .auth-gate-box {
    max-width: 480px;
    text-align: center;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
  }
  .auth-badge {
    font-size: 11px;
    color: #34d399;
    padding: 4px 10px;
    border-radius: 9999px;
    background: rgba(16, 185, 129, 0.1);
    border: 1px solid rgba(16, 185, 129, 0.25);
  }
  .auth-gate-box h3 {
    font-size: 22px;
    font-weight: 600;
  }
  .auth-gate-box p {
    font-size: 14px;
    color: var(--text-secondary);
    line-height: 1.6;
  }
  .inline-auth-form {
    display: flex;
    gap: 10px;
    width: 100%;
    margin-top: 6px;
  }
  .auth-input {
    flex: 1;
    padding: 10px 14px;
    border-radius: 12px;
    border: 1px solid var(--border-strong);
    background: #0a0a0f;
    color: #ffffff;
    font-size: 13px;
    outline: none;
  }
  .auth-input:focus {
    border-color: #10b981;
  }
  .auth-err {
    color: #fb7185;
    font-size: 13px;
  }

  /* Tables */
  .table-wrap {
    overflow-x: auto;
  }
  .data-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13.5px;
  }
  .data-table th {
    text-align: left;
    padding: 12px 16px;
    font-size: 11.5px;
    font-weight: 500;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--text-muted);
    border-bottom: 1px solid var(--border-hairline);
  }
  .data-table td {
    padding: 15px 16px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.05);
    vertical-align: middle;
  }
  .clickable-row {
    cursor: pointer;
    transition: background 0.15s ease;
  }
  .clickable-row:hover {
    background: rgba(255, 255, 255, 0.03);
  }
  .repo-cell {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }
  .ref-pill {
    font-size: 11px;
    padding: 2px 8px;
    border-radius: 6px;
    background: rgba(255, 255, 255, 0.05);
    color: var(--text-secondary);
  }
  .sha-link {
    color: #34d399;
    font-weight: 500;
  }
  .row-arrow {
    text-align: right;
    font-size: 12px;
    color: var(--text-muted);
  }
  .clickable-row:hover .row-arrow {
    color: #ffffff;
  }
  .muted {
    color: var(--text-secondary);
  }

  /* Run Detail */
  .detail-header {
    margin-bottom: 24px;
  }
  .back-btn {
    background: transparent;
    border: none;
    color: var(--text-secondary);
    font-size: 12.5px;
    cursor: pointer;
    margin-bottom: 14px;
    padding: 0;
  }
  .back-btn:hover {
    color: #ffffff;
  }
  .detail-title-row {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }
  .detail-title {
    font-size: 20px;
    margin-bottom: 4px;
  }
  .detail-sub {
    font-size: 12px;
    color: var(--text-muted);
  }

  .detail-cards {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 14px;
    margin-bottom: 24px;
  }
  .metric-box {
    padding: 16px;
    border-radius: 14px;
    border: 1px solid var(--border-hairline);
    background: rgba(255, 255, 255, 0.02);
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .metric-label {
    font-size: 10.5px;
    color: var(--text-muted);
    letter-spacing: 0.06em;
  }

  .detail-split {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
  }
  @media (max-width: 900px) {
    .detail-split {
      grid-template-columns: 1fr;
    }
  }
  .detail-pane {
    border: 1px solid var(--border-hairline);
    border-radius: 16px;
    padding: 18px;
    background: rgba(255, 255, 255, 0.01);
  }
  .pane-head {
    font-size: 11px;
    color: var(--text-muted);
    letter-spacing: 0.06em;
    margin-bottom: 14px;
  }
  .summary-callout {
    padding: 14px;
    border-radius: 12px;
    background: rgba(16, 185, 129, 0.06);
    border: 1px solid rgba(16, 185, 129, 0.2);
    margin-bottom: 14px;
    font-size: 13.5px;
    color: #e4e4e7;
  }
  .evidence-pre {
    padding: 16px;
    border-radius: 12px;
    background: #000000;
    border: 1px solid var(--border-hairline);
    font-size: 12px;
    color: #34d399;
    overflow-x: auto;
    line-height: 1.6;
  }

  /* Keys View */
  .keys-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 16px;
    margin-bottom: 24px;
  }
  .create-key-form {
    display: flex;
    gap: 10px;
    min-width: 340px;
  }
  .new-key-banner {
    padding: 16px;
    border-radius: 14px;
    border: 1px solid rgba(16, 185, 129, 0.35);
    background: rgba(16, 185, 129, 0.07);
    margin-bottom: 24px;
  }
  .new-key-top {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
  }
  .new-key-banner pre {
    padding: 12px;
    border-radius: 10px;
    background: #000;
    color: #34d399;
    font-size: 13px;
    overflow-x: auto;
  }
  .revoke-btn {
    padding: 5px 11px;
    border-radius: 8px;
    border: 1px solid rgba(244, 63, 94, 0.35);
    background: rgba(244, 63, 94, 0.1);
    color: #fb7185;
    font-size: 11.5px;
    cursor: pointer;
  }
  .revoke-btn:hover {
    background: rgba(244, 63, 94, 0.22);
  }

  /* Setup View */
  .setup-grid {
    display: grid;
    grid-template-columns: 1.1fr 0.9fr;
    gap: 28px;
    align-items: start;
  }
  @media (max-width: 900px) {
    .setup-grid {
      grid-template-columns: 1fr;
    }
  }
  .setup-steps h3 {
    font-size: 20px;
    margin-bottom: 8px;
  }
  .setup-list {
    margin-top: 18px;
    padding-left: 20px;
    display: flex;
    flex-direction: column;
    gap: 14px;
    color: var(--text-secondary);
    font-size: 14px;
    line-height: 1.6;
  }
  .setup-list strong {
    color: #ffffff;
  }
  .accent-link {
    color: #34d399;
    text-decoration: underline;
    text-underline-offset: 3px;
  }

  .empty-state {
    text-align: center;
    padding: 48px 20px;
  }
  .empty-state h4 {
    font-size: 18px;
    margin-bottom: 8px;
  }
  .empty-state p {
    color: var(--text-secondary);
    font-size: 14px;
    margin-bottom: 20px;
  }
  .empty-actions {
    display: flex;
    justify-content: center;
    gap: 12px;
  }

  /* Editorial Quote */
  .quote-section {
    padding: 72px 24px 96px;
  }
  .quote-container {
    max-width: 860px;
    margin: 0 auto;
    text-align: center;
  }
  .quote-mark {
    font-family: var(--font-serif);
    font-size: 64px;
    line-height: 1;
    color: #34d399;
    margin-bottom: 12px;
  }
  .editorial-quote {
    font-size: clamp(2rem, 3.8vw, 3.1rem);
    line-height: 1.18;
    margin-bottom: 28px;
  }
  .quote-author {
    display: inline-flex;
    align-items: center;
    gap: 12px;
    text-align: left;
  }
  .author-avatar {
    width: 40px;
    height: 40px;
    border-radius: 50%;
    background: linear-gradient(135deg, #10b981, #38bdf8);
    color: #000;
    font-weight: 700;
    font-size: 13px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .author-meta {
    display: flex;
    flex-direction: column;
    font-size: 13px;
  }
  .author-meta span {
    color: var(--text-muted);
    font-size: 12px;
  }

  /* Final CTA & Footer */
  .final-cta-section {
    padding-top: 96px;
    position: relative;
  }
  .final-cta-inner {
    max-width: 780px;
    margin: 0 auto;
    padding: 0 24px 72px;
    text-align: center;
    position: relative;
    z-index: 2;
  }
  .final-h2 {
    font-size: clamp(3rem, 6vw, 4.9rem);
    margin-bottom: 18px;
  }
  .final-sub {
    color: var(--text-secondary);
    font-size: 17px;
    margin-bottom: 32px;
  }

  .watermark-word {
    text-align: center;
    font-size: clamp(4rem, 15vw, 13.5rem);
    font-weight: 800;
    letter-spacing: -0.05em;
    line-height: 0.85;
    background: linear-gradient(180deg, rgba(255, 255, 255, 0.06) 0%, rgba(255, 255, 255, 0.005) 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    background-clip: text;
    user-select: none;
    pointer-events: none;
    margin-bottom: -10px;
  }

  .footer {
    border-top: 1px solid var(--border-hairline);
    padding: 56px 24px 64px;
    background: rgba(0, 0, 0, 0.85);
    position: relative;
    z-index: 2;
  }
  .footer-grid {
    max-width: 1200px;
    margin: 0 auto;
    display: grid;
    grid-template-columns: 1.6fr 1fr 1fr 1fr;
    gap: 36px;
  }
  @media (max-width: 820px) {
    .footer-grid {
      grid-template-columns: 1fr 1fr;
    }
  }
  .footer-addr {
    color: var(--text-muted);
    font-size: 13.5px;
    line-height: 1.6;
    margin: 14px 0 20px;
    max-width: 320px;
  }
  .operational-pill {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 6px 12px;
    border-radius: 9999px;
    border: 1px solid rgba(16, 185, 129, 0.25);
    background: rgba(16, 185, 129, 0.08);
    color: #34d399;
    font-size: 11.5px;
  }
  .footer-col {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .footer-col h4 {
    font-size: 13px;
    font-weight: 600;
    color: #ffffff;
    margin-bottom: 4px;
  }
  .footer-col a {
    font-size: 13.5px;
    color: var(--text-muted);
    transition: color 0.15s ease;
  }
  .footer-col a:hover {
    color: #ffffff;
  }

  /* Modal */
  .modal-backdrop {
    position: fixed;
    inset: 0;
    z-index: 100;
    background: rgba(0, 0, 0, 0.78);
    backdrop-filter: blur(10px);
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 20px;
  }
  .modal-card {
    width: 100%;
    max-width: 440px;
    padding: 28px;
    background: #08080c;
  }
  .modal-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 10px;
  }
  .modal-head h3 {
    font-size: 19px;
  }
  .modal-close {
    background: transparent;
    border: none;
    color: var(--text-muted);
    cursor: pointer;
    font-size: 16px;
  }
  .modal-desc {
    font-size: 13.5px;
    color: var(--text-secondary);
    line-height: 1.55;
    margin-bottom: 18px;
  }
  .modal-form {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .modal-actions {
    display: flex;
    justify-content: flex-end;
    gap: 10px;
  }
</style>
