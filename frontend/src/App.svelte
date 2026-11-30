<script>
  import { onMount, tick } from 'svelte';
  import HeroCube from './lib/HeroCube.svelte';
  import RunReport, { formatDuration } from './lib/RunReport.svelte';

  // Dashboard / Backend state
  let activeSection = $state('overview'); // 'overview' | 'runs' | 'setup' | 'run-detail'
  let controlTab = $state('setup'); // 'setup' when signed out; 'runs' when signed in with GitHub

  let authState = $state({
    authenticated: false,
    githubEnabled: true,
    githubSignedIn: false,
    repo: '',
    githubSlug: 'formallabs',
    workflowPublisher: 'junejakushal/formallabs-hacksgiving/.github/workflows/verify.yml',
    workflowRelease: 'main'
  });

  let runs = $state([]);
  let repos = $state({});
  let selectedRepoFilter = $state('');
  let selectedRun = $state(null);
  let selectedRunEvents = $state([]);
  let loading = $state(false);
  let sessionChecked = $state(false); // until the first state reply, the console shows a loading view, not the signed-out one
  // What the report pane says before a report's text exists, by report status.
  const reportPlaceholder = {
    investigating: 'Waiting for the investigation report.',
    skipped: "The investigation was skipped: the worker's queue was full.",
    'timed out': 'No report arrived within 45 minutes.'
  };

  async function fetchDashboardState(quiet = false) {
    if (!quiet) loading = true;
    try {
      const q = selectedRepoFilter ? `?repo=${encodeURIComponent(selectedRepoFilter)}` : '';
      const res = await fetch(`/api/ui/state${q}`, {
        credentials: 'same-origin'
      });
      if (res.status === 401) {
        authState.authenticated = false;
        authState.githubSignedIn = false;
        loading = false;
        return;
      }
      if (res.ok) {
        const data = await res.json();
        const wasSignedIn = authState.githubSignedIn;
        authState = {
          authenticated: Boolean(data.github_signed_in),
          githubEnabled: Boolean(data.github_enabled),
          githubSignedIn: Boolean(data.github_signed_in),
          repo: data.repo || '',
          githubSlug: data.github_slug || 'formallabs',
          workflowPublisher: data.workflow_publisher || 'junejakushal/formallabs-hacksgiving/.github/workflows/verify.yml',
          workflowRelease: data.workflow_release || 'main'
        };
        runs = data.runs || [];
        repos = data.repos || {};
        if (authState.githubSignedIn && !wasSignedIn && window.location.pathname === '/') {
          controlTab = 'runs';
        }
      }
    } catch (e) {
      // keep existing UI state if offline
    } finally {
      if (!quiet) loading = false;
    }
  }

  // quiet: a background refresh of the open run, with no loading state and no scroll.
  async function openRunDetail(runId, pushHistory = true, quiet = false) {
    if (!quiet) loading = true;
    try {
      const res = await fetch(`/api/ui/runs/${runId}`, {
        credentials: 'same-origin'
      });
      if (res.status === 401) {
        window.location.href = '/github/login';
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
        const el = document.querySelector('.console-frame'); // the run page itself, not the section's heading above it
        if (el && !quiet) el.scrollIntoView({ behavior: 'smooth' });
      }
    } finally {
      if (!quiet) loading = false;
    }
  }

  function navigateTo(view, path = '/') {
    activeSection = view;
    if (view === 'runs' || view === 'setup') {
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

  // The run page's headline badge: with the investigation's structured copy, whether a sanitizer confirmed a bug ("No bug
  // confirmed" only for a finished investigation); without it, the report's state, never an outcome read from its text.
  function investigationOutcome(run) {
    const findings = run.report_details?.findings;
    if (findings?.some((finding) => finding.verdict === 'confirmed')) return { label: 'Bug confirmed', tone: 'bug' };
    if (findings && run.report_status === 'ready') return { label: 'No bug confirmed', tone: 'none' };
    return { investigating: { label: 'Investigating…', tone: 'pending' }, ready: { label: 'Report ready', tone: 'none' },
      failed: { label: 'Investigation failed', tone: 'none' }, skipped: { label: 'Investigation skipped', tone: 'none' },
      'timed out': { label: 'No report', tone: 'none' } }[run.report_status] ?? null;
  }

  // The run page's one line under its title: the run, the engine and the proof run, then the investigation's time and cost
  function formatRunSummaryLine(run) {
    const engine = [run.result?.engine || 'Forma SMT', run.result?.revision].filter(Boolean).join(' ');
    return [`Run ${run.id}`, run.ref, `job #${run.job}, attempt ${run.attempt}`, engine, `proof run ${run.duration || '—'}`,
      run.report_details?.wall_s != null && `investigation ${formatDuration(run.report_details.wall_s)}`,
      run.report_details?.usd != null && `$${run.report_details.usd.toFixed(2)} model cost`].filter(Boolean).join(' · ');
  }

  // The engine's unproven sites by what may go wrong there, so that each explanation is shown once, above its sites
  function sitesByDetail(evidence) {
    const groups = new Map();
    for (const site of evidence) {
      const key = `${site.kind}\n${site.detail}`;
      if (!groups.has(key)) groups.set(key, { kind: site.kind, detail: site.detail, sites: [] });
      groups.get(key).sites.push(site);
    }
    return [...groups.values()];
  }

  onMount(() => {
    const path = window.location.pathname;
    const runMatch = path.match(/^\/runs\/([a-f0-9]{24})$/);
    // A run is requested together with the state and shown when it lands; the page scrolls to it once both are shown,
    // since the signed-in state adds content above it.
    const runShown = runMatch ? openRunDetail(runMatch[1], false, true) : null;
    fetchDashboardState().then(async () => {
      sessionChecked = true;
      if (runShown) {
        await runShown;
        await tick();
        document.querySelector('.console-frame')?.scrollIntoView({ behavior: 'smooth' });
      } else if (path === '/setup') {
        controlTab = 'setup';
        const el = document.getElementById('dashboard');
        if (el) el.scrollIntoView({ behavior: 'smooth' });
      }
    });

    const interval = setInterval(() => {
      if (authState.githubSignedIn) {
        const hasActive = runs.some(r => r.status === 'queued' || r.status === 'running' || r.report_status === 'investigating');
        if (hasActive) {
          fetchDashboardState(true);
          if (activeSection === 'run-detail' && selectedRun) {
            openRunDetail(selectedRun.id, false, true);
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
      {#if authState.githubSignedIn}
        <a href="#dashboard" class="nav-link" onclick={(e) => { e.preventDefault(); navigateTo('runs', '/'); }}>
          Runs
        </a>
      {/if}
      <a href="/setup" class="nav-link" onclick={(e) => { e.preventDefault(); navigateTo('setup', '/setup'); }}>
        Setup
      </a>
      <a href="/health" target="_blank" class="nav-link">
        Status
      </a>
    </nav>

    <div class="nav-actions">
      {#if authState.githubSignedIn}
        <form method="post" action="/github/logout" style="display:inline;">
          <button type="submit" class="btn-glass">Sign out</button>
        </form>
      {:else}
        <a href="/github/login" class="btn-glass">
          <span>Sign in with GitHub</span>
          <span>→</span>
        </a>
      {/if}
    </div>
  </div>
</header>

<main>
  <!-- HERO SECTION (Resend Asymmetric 2-Column Split) -->
  <section class="hero-section">
    <div class="hero-container">
      <div class="hero-left">
        <a
          href="#formal-verification"
          class="rainbow-pill"
          onclick={(e) => {
            e.preventDefault();
            const el = document.getElementById('formal-verification');
            if (el) el.scrollIntoView({ behavior: 'smooth' });
          }}
        >
          <span class="pulse-dot" style="color: #10b981;"></span>
          <span>Formal verification for everyone</span>
          <span style="color: #71717a;">›</span>
        </a>

        <h1 class="hero-h1 font-serif-display text-gradient-metallic">
          Formal verification<br />for every push
        </h1>

        <p class="hero-subtitle">
          <span class="hero-lead">Testing tries the inputs you thought of; formal verification proves the program safe for every input.</span>
          FormalLabs formally verifies your C program on every push and proves it secure using our trusted Verification IR.
          Where a proof fails, an AI agent is sent to look for a real bug: it confirms one only when the project's own sanitizer catches it, and tries to write a fix that FormalLabs then tests.
        </p>

        <div class="hero-ctas">
          {#if authState.githubSignedIn}
            <button
              class="btn-glass hero-btn"
              onclick={() => {
                controlTab = 'runs';
                const el = document.getElementById('dashboard');
                if (el) el.scrollIntoView({ behavior: 'smooth' });
              }}
            >
              <span>View Repository Runs</span>
              <span>→</span>
            </button>
          {:else}
            <a href="/github/login" class="btn-glass hero-btn">
              <span>Sign in with GitHub</span>
              <span>→</span>
            </a>
          {/if}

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

  <!-- WHAT FORMAL VERIFICATION IS: three steps a reader who doesn't write code can follow -->
  <section id="formal-verification" class="explain-section" aria-labelledby="explain-heading">
    <div class="control-container">
      <div class="control-header">
        <h2 id="explain-heading" class="control-h2 text-gradient-metallic">What is formal verification?</h2>
        <p class="control-sub">
          For the C sources your build recipe lists, on every push:
        </p>
      </div>
      <ol class="explain-steps">
        <li>
          <span class="explain-step-name font-mono-code">1 · Model</span>
          <p>Your C code is compiled into our trusted Verification IR, a precise model of what the program does.</p>
        </li>
        <li>
          <span class="explain-step-name font-mono-code">2 · Prove</span>
          <p>Every memory access gets a proof obligation: a read stays inside its buffer, a write lands only in memory the program owns. A solver tries to prove each one for every input, not just the ones a test tried.</p>
        </li>
        <li>
          <span class="explain-step-name font-mono-code">3 · Investigate</span>
          <p>Where a proof fails, an AI agent is sent to find an input that crashes the program. It's a bug only if the project's own sanitizer, a built-in checker, catches it. The agent then tries a fix, which FormalLabs tests.</p>
          <p class="explain-stack">Claude, on a Fly.io Sprite, through the Sprites Anthropic connector.</p>
        </li>
      </ol>
      <p class="explain-outcome">
        A run is <strong>Proved</strong> when every obligation is proved, <strong>Unproven</strong> when a proof fails at a line of your code,
        or <strong>Inconclusive</strong> when one is left unsettled. Without a build recipe, a commit is <strong>Skipped</strong>.
      </p>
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
          {#if authState.githubSignedIn}
            Inspect advisory verification runs for your connected GitHub repositories and drill into SMT proof evidence.
          {:else}
            Configure zero-secret GitHub Actions OIDC verification. Sign in with GitHub to inspect runs for your connected repositories.
          {/if}
        </p>
      </div>

      {#if authState.githubSignedIn}
        <!-- Resend-style illuminated tab selector (only shown when signed in with GitHub) -->
        <div class="control-tabs" style="grid-template-columns: repeat(2, 1fr); max-width: 820px; margin: 0 auto 28px;">
          <button
            class="control-tab-card {controlTab === 'runs' && activeSection !== 'run-detail' ? 'active' : ''}"
            onclick={() => { controlTab = 'runs'; activeSection = 'runs'; window.history.pushState({}, '', '/'); }}
          >
            <div class="tab-card-top">
              <span class="tab-icon">◈</span>
              <span class="tab-title">Verification Runs</span>
              <span class="tab-count font-mono-code">{runs.length}</span>
            </div>
            <p class="tab-desc">Authorized commit verification logs for your connected GitHub repositories.</p>
            <div class="tab-bottom-glow"></div>
          </button>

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
      {/if}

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
            {#if authState.githubSignedIn}
              {#if authState.repo}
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
            {:else if sessionChecked}
              <span class="sep">/</span>
              <span class="crumb-highlight">onboarding</span>
            {/if}
          </div>

          <div class="console-actions">
            {#if authState.githubSignedIn}
              <a
                href="https://github.com/apps/{authState.githubSlug}/installations/new"
                target="_blank"
                rel="noreferrer"
                class="console-action-btn font-mono-code"
                aria-label="Connect Repositories"
              >
                + <span class="action-label">Connect Repositories</span>
              </a>
              <button class="console-action-btn font-mono-code" aria-label="Refresh" onclick={() => fetchDashboardState()}>
                ↻ <span class="action-label">Refresh</span>
              </button>
            {:else if sessionChecked}
              <a href="/github/login" class="console-action-btn highlight font-mono-code">
                Sign in with GitHub →
              </a>
            {/if}
          </div>
        </div>

        <!-- A run is only ever loaded from /api/ui/runs/<id>, which checks the session's access itself -->
        {#if activeSection === 'run-detail' && selectedRun}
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
                <h3 class="detail-title font-mono-code">
                  {selectedRun.repo} <span class="nowrap"><span class="muted">@</span> {selectedRun.sha.slice(0, 7)}</span>
                </h3>
                <div class="detail-badges">
                  <!-- With an investigation, its outcome leads and the engine's verdict is a grey chip: unproven is not a bug -->
                  {#if selectedRun.report_status}
                    {@const outcome = investigationOutcome(selectedRun)}
                    {#if outcome}<span class="outcome-pill {outcome.tone}">{#if outcome.tone === 'pending'}<span class="spinner" aria-hidden="true"></span>{/if}{outcome.label}</span>{/if}
                    <span class="engine-chip font-mono-code">{selectedRun.result?.engine || 'Forma SMT'}: {statusLabel(selectedRun)}</span>
                  {:else}
                    <span class="status-badge {statusClass(selectedRun)}">
                      <span class="pulse-dot"></span>
                      {statusLabel(selectedRun)}
                    </span>
                  {/if}
                </div>
              </div>
              <p class="detail-sub font-mono-code">{formatRunSummaryLine(selectedRun)}</p>
            </div>

            {#if selectedRun.report_status}
              <RunReport details={selectedRun.report_details} report={selectedRun.report} status={selectedRun.report_status}
                         placeholder={reportPlaceholder[selectedRun.report_status] || ''}
                         unprovenCount={selectedRun.result?.obligations?.unproven} investigationStartedAt={selectedRun.finished} />
            {/if}

            <!-- The timeline, then the engine's summary and its sites, one under the other at full width -->
            <div class="detail-split">
              <div class="detail-pane">
                <h5 class="pane-title">Worker timeline</h5>
                <table class="data-table compact-table timeline-table">
                  <thead>
                    <tr>
                      <th>Time (UTC)</th>
                      <th>Event</th>
                    </tr>
                  </thead>
                  <tbody>
                    {#each selectedRunEvents as ev, idx (idx)}
                      <tr>
                        <td class="font-mono-code muted" title={ev.time}>{ev.time.slice(11, 19)}</td>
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

              <div class="detail-pane">
                <h5 class="pane-title">Check summary and evidence</h5>
                <div class="summary-callout">
                  <p>{selectedRun.result?.summary || 'Waiting for verification results…'}</p>
                </div>
                {#if selectedRun.result?.evidence?.[0]?.file}
                  <!-- Folded only when the structured copy has groups: they and its other entries list these sites; open otherwise, as this may be their only full list -->
                  <details class="evidence-details" open={!selectedRun.report_details?.investigation?.length}>
                  <summary>Show {selectedRun.result.evidence.length} unproven {selectedRun.result.evidence.length === 1 ? 'site' : 'sites'}</summary>
                  <table class="data-table compact-table evidence-table">
                    <thead><tr><th>Unproven at</th><th>Function</th></tr></thead>
                    {#each sitesByDetail(selectedRun.result.evidence) as group, groupIndex (groupIndex)}
                      <tbody>
                        <tr><th colspan="2" scope="rowgroup">{group.kind} · {group.sites.length}<span class="muted">{` · ${group.detail}`}</span></th></tr>
                        {#each group.sites as site, index (index)}
                          <tr><td class="font-mono-code">{site.file}:{site.line}</td><td class="font-mono-code">{site.function}</td></tr>
                        {/each}
                      </tbody>
                    {/each}
                  </table>
                  </details>
                {:else}
                  <pre class="evidence-pre font-mono-code">{JSON.stringify(selectedRun.result?.evidence ?? selectedRun.result?.obligations ?? [], null, 2)}</pre>
                {/if}
              </div>
            </div>

          </div>

        {:else if authState.githubSignedIn && controlTab === 'runs'}
          <!-- RUNS TABLE VIEW -->
          <div class="console-body">
            <div class="filter-bar" style="margin-bottom: 20px;">
              <label class="font-mono-code" style="display: flex; align-items: center; gap: 12px;">
                <span>Repository</span>
                <select
                  class="sim-select font-mono-code"
                  bind:value={selectedRepoFilter}
                  onchange={() => fetchDashboardState()}
                >
                  <option value="">All connected repositories</option>
                  {#each Object.entries(repos) as [id, name] (id)}
                    <option value={id}>{name}</option>
                  {/each}
                </select>
              </label>
            </div>

            {#if runs.length === 0}
              <div class="empty-state">
                <h4>No verification runs recorded yet</h4>
                <p>Connect a repository and push a commit with a build recipe to start a verification run.</p>
              </div>
            {:else}
              <div class="table-wrap">
                <table class="data-table">
                  <thead>
                    <tr>
                      <th>Repository</th>
                      <th>Commit SHA</th>
                      <th>Status</th>
                      <th>Engine</th>
                      <th>Duration</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {#each runs as run (run.id)}
                      <tr class="clickable-row" onclick={() => openRunDetail(run.id)}>
                        <td>
                          <div class="repo-cell">
                            <strong>{run.repo}</strong>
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
                        <td class="row-arrow font-mono-code">Inspect →</td>
                      </tr>
                    {/each}
                  </tbody>
                </table>
              </div>
            {/if}
          </div>

        {:else if !sessionChecked}
          <!-- Loading lines, on every page, until the first state reply -->
          <div class="console-body" aria-busy="true">
            <p class="muted">Loading…</p>
            <div class="loading-line"></div><div class="loading-line"></div><div class="loading-line"></div>
          </div>
        {:else}
          <!-- GENERIC SETUP / GITHUB OIDC VIEW (Default when signed out) -->
          <div class="console-body setup-body">
            <div class="setup-grid">
              <div class="setup-steps">
                <h3>Set up FormalLabs on GitHub</h3>
                <p class="muted">
                  Run advisory verification on GitHub pushes and view the results for your connected repositories.
                </p>

                <ol class="setup-list">
                  <li>
                    <strong><a href="/github/login" class="accent-link">Sign in with GitHub.</a></strong> Use an account with access to the repository.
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
                    Choose <em>Only select repositories</em> and select the repositories you want to connect. The app requests read-only repository access.
                  </li>
                  <li>
                    <strong>Add the workflow.</strong> Create <code class="font-mono-code">.github/workflows/formallabs.yml</code> with the YAML snippet. If you already have a push workflow, add the <code class="font-mono-code">verify</code> job under its <code class="font-mono-code">jobs</code> section. GitHub OIDC authenticates the run automatically.
                  </li>
                  <li>
                    <strong>Add a build recipe.</strong> Add <code class="font-mono-code">.formallabs/build.json</code> listing your C sources. A commit without one is skipped.
                  </li>
                  <li>
                    <strong>Commit and push.</strong> Open the FormalLabs job summary in GitHub Actions and follow its dashboard link.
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
        FormalLabs dispatches each pushed commit to an isolated Fly Sprite, and keeps every run's result with its timeline of worker events.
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
        Formal verification,<br />on every push.
      </h2>
      <p class="final-sub">
        Connect your C repository and add a build recipe, and every push is formally verified on an isolated Fly.io Sprite.
      </p>
      <div class="hero-ctas" style="justify-content: center;">
        {#if authState.githubSignedIn}
          <button
            class="btn-glass hero-btn"
            onclick={() => {
              controlTab = 'runs';
              const el = document.getElementById('dashboard');
              if (el) el.scrollIntoView({ behavior: 'smooth' });
            }}
          >
            <span>View Repository Runs</span>
            <span>→</span>
          </button>
        {:else}
          <a href="/github/login" class="btn-glass hero-btn">
            <span>Sign in with GitHub</span>
            <span>→</span>
          </a>
        {/if}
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
            Formal verification of every push with our trusted Verification IR, on Fly.io Sprites.
          </p>
          <div class="operational-pill font-mono-code">
            <span class="pulse-dot" style="color: #10b981;"></span>
            <span>Forma SMT · proof pilot</span>
          </div>
        </div>

        <div class="footer-col">
          <h4>Platform</h4>
          <a href="/github/login">Sign in with GitHub</a>
          <a href="/setup" onclick={(e) => { e.preventDefault(); navigateTo('setup', '/setup'); }}>GitHub OIDC Setup</a>
          <a href="/health" target="_blank">Health Endpoint</a>
        </div>

        <div class="footer-col">
          <h4>Verification</h4>
          <a href="#formal-verification">Trusted Verification IR</a>
          <a href="#formal-verification">Proof obligations</a>
          <a href="#formal-verification">AI investigation</a>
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
    font-size: clamp(3.2rem, 5.6vw, 4.8rem);  /* the headline's second line fits the column whole */
    margin: 26px 0 22px;
  }

  .hero-subtitle {
    font-size: 18px;
    line-height: 1.65;
    color: var(--text-secondary);
    max-width: 540px;
    margin-bottom: 34px;
  }
  .hero-lead {  /* the plain definition, on its own line above the product sentence */
    display: block;
    margin-bottom: 10px;
    color: var(--text-primary);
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

  /* What formal verification is: three steps side by side, stacked on a phone */
  .explain-section {
    padding: 72px 0 24px;
  }
  .explain-steps {
    list-style: none;
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 20px;
    margin: 0;
    padding: 0;
  }
  @media (max-width: 860px) {
    .explain-steps {
      grid-template-columns: 1fr;
    }
  }
  .explain-steps li {
    padding: 24px;
    border: 1px solid var(--border-hairline);
    border-radius: 16px;
    background: rgba(255, 255, 255, 0.02);
  }
  .explain-step-name {
    color: var(--accent-emerald);
    font-size: 13px;
  }
  .explain-steps p {
    margin: 10px 0 0;
    color: var(--text-secondary);
    font-size: 15.5px;
    line-height: 1.6;
  }
  .explain-steps .explain-stack {  /* who does the investigating, under the step's plain description */
    font-size: 13px;
  }
  .explain-outcome {
    margin: 28px auto 0;
    text-align: center;
    color: var(--text-secondary);
    font-size: 15.5px;
  }
  .explain-outcome strong {
    color: var(--text-primary);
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
    color: var(--text-secondary);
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
  @media (max-width: 640px) {
    .action-label {
      display: none; /* a phone keeps the icons, and each button its name for screen readers */
    }
    .window-dots {
      display: none; /* decorative: without them the path and the actions keep one row */
    }
    .console-topbar {
      padding: 12px 14px;
    }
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
  @media (max-width: 640px) {
    .console-body {
      padding: 18px 14px;
    }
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
    margin-bottom: 18px;
  }
  .back-btn {
    background: transparent;
    border: none;
    color: var(--text-secondary);
    font-size: 12.5px;
    cursor: pointer;
    margin-bottom: 8px;
    padding: 0;
  }
  .back-btn:hover {
    color: #ffffff;
  }
  .detail-title-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px 16px;
    flex-wrap: wrap;
    margin-bottom: 6px;
  }
  .detail-title {
    font-size: 20px;
    margin-bottom: 4px;
  }
  .detail-sub {
    font-size: 12.5px;
    color: var(--text-secondary);
  }
  .loading-line {
    height: 14px;
    margin-top: 14px;
    border-radius: 6px;
    background: rgba(255, 255, 255, 0.06);
  }
  .loading-line:nth-of-type(1) { width: 45%; }
  .loading-line:nth-of-type(3) { width: 60%; }

  .detail-badges {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  /* The investigation's outcome, filled when a sanitizer confirmed a bug; the engine's verdict beside it in grey */
  .outcome-pill {
    padding: 5px 14px;
    border-radius: 999px;
    font-size: 14px;
    font-weight: 600;
  }
  .outcome-pill.bug {
    background: #be123c;
    color: #ffffff;
  }
  .outcome-pill.none, .outcome-pill.pending {
    border: 1px solid var(--border-strong);
    background: rgba(255, 255, 255, 0.08);
    color: #e4e4e7;
  }
  .outcome-pill.pending {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    border-color: #7dd3fc;
  }
  .spinner {
    width: 13px;
    height: 13px;
    border: 2px solid #7dd3fc;
    border-top-color: transparent;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { .spinner { animation: none; } }
  .nowrap {
    white-space: nowrap;
  }
  .engine-chip {
    padding: 3px 10px;
    border: 1px solid var(--border-strong);
    border-radius: 999px;
    font-size: 12px;
    color: var(--text-secondary);
  }

  .detail-split {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }
  .pane-title {
    margin-bottom: 10px;
    font-size: 16px;
    font-weight: 600;
    color: #fafafa;
  }
  .timeline-table th:first-child {
    width: 8em;
    white-space: nowrap;
  }
  .evidence-details > summary {
    display: inline-flex;
    padding: 5px 12px;
    border: 1px solid var(--border-strong);
    border-radius: 8px;
    background: rgba(255, 255, 255, 0.04);
    font-size: 14px;
    color: #e4e4e7;
    cursor: pointer;
  }
  .evidence-details > summary:hover {
    background: rgba(255, 255, 255, 0.1);
  }
  .evidence-details > summary:focus-visible {
    outline: 2px solid #7dd3fc;
    outline-offset: 2px;
  }
  .evidence-details[open] > summary {
    margin-bottom: 8px;
  }
  .evidence-table {
    table-layout: fixed; /* long names wrap inside their column instead of widening the table */
  }
  .evidence-table td, .evidence-table th[scope='rowgroup'] {
    overflow-wrap: anywhere;
  }
  .evidence-table th[scope='rowgroup'] {
    padding-top: 14px;
    color: #e4e4e7;
    text-transform: none;
    letter-spacing: 0;
    font-size: 13px;
  }
  .compact-table th, .compact-table td {
    padding: 8px 10px;
    font-size: 13px;
    vertical-align: top;
  }
  .compact-table th {
    color: var(--text-secondary);
  }
  .compact-table td:last-child {
    min-width: 14em; /* the timeline's event and the evidence table's function keep room to read; a narrow pane scrolls instead */
  }
  .detail-pane {
    overflow-x: auto; /* a wide table scrolls inside its pane on a narrow screen */
    border: 1px solid var(--border-hairline);
    border-radius: 16px;
    padding: 18px;
    background: rgba(255, 255, 255, 0.01);
  }
  .pane-head {
    font-size: 12.5px;
    color: var(--text-secondary);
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

  /* Setup View: columns may shrink below their longest line, so the snippet's long line scrolls inside its pre */
  .setup-grid {
    display: grid;
    grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr);
    gap: 28px;
    align-items: start;
  }
  @media (max-width: 900px) {
    .setup-grid {
      grid-template-columns: minmax(0, 1fr);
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
