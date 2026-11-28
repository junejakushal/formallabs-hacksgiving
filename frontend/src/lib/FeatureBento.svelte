<script>
  let { onTriggerLiveRun = () => {}, liveRuns = [] } = $props();

  // Interactive SDK & Workflow Showcase Tabs ("Integrate this weekend")
  const sdkTabs = [
    {
      id: 'actions',
      label: 'GitHub Actions',
      badge: 'OIDC',
      file: '.github/workflows/formallabs.yml',
      code: `name: FormalLabs
on: [push]

jobs:
  verify:
    permissions:
      id-token: write
    uses: junejakushal/formallabs-hacksgiving/.github/workflows/verify.yml@main`
    },
    {
      id: 'vir',
      label: 'Forma VIR',
      badge: 'SMT Proof',
      file: '.formallabs/vir.json',
      code: `{
  "schema": "forma.vir/v1",
  "target": "scheduler::priority_queue",
  "deadline_ms": 25000,
  "obligations": [
    {
      "id": "monotonic_order",
      "forall": ["left: u8", "right: u8"],
      "domain": "0..=2",
      "assert": "schedule(left, right)[0] <= schedule(left, right)[1]"
    }
  ]
}`
    },
    {
      id: 'schedule',
      label: 'Schedule Fixture',
      badge: 'Finite Domain',
      file: 'demo/schedule.json',
      code: `{
  "order": "ascending",
  "domain": [0, 1, 2],
  "invariant": "All 9 priority pairs (left, right) sort monotonically",
  "notification": {
    "provider": "resend",
    "on_violation": "immediate"
  }
}`
    },
    {
      id: 'curl',
      label: 'REST API',
      badge: 'cURL',
      file: 'trigger-run.sh',
      code: `curl -fsS https://formallabs-juneja.fly.dev/api/runs \\
  -H "Authorization: Bearer $FORMALLABS_CI_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{
    "repo": "demo/formallabs-hacksgiving",
    "ref": "refs/heads/main",
    "sha": "1111111111111111111111111111111111111111",
    "job": 42,
    "attempt": 1
  }'`
    },
    {
      id: 'resend',
      label: 'Resend Alert',
      badge: 'Email SDK',
      file: 'notify.py',
      code: `request(
  "https://api.resend.com/emails",
  {
    "from": "FormalLabs <alerts@formallabsai.xyz>",
    "to": [github_user_email],
    "subject": "FormalLabs run needs attention",
    "text": f"Run {run['id']} for {run['repo']} needs attention.\\n{BASE}/runs/{run['id']}"
  },
  {"Authorization": f"Bearer {RESEND_API_KEY}", "Idempotency-Key": f"formallabs/{run['id']}"}
)`
    }
  ];

  let selectedSdk = $state('actions');
  let copiedCode = $state(false);

  function copyCurrentCode() {
    const active = sdkTabs.find(t => t.id === selectedSdk);
    if (active && navigator.clipboard) {
      navigator.clipboard.writeText(active.code);
      copiedCode = true;
      setTimeout(() => (copiedCode = false), 1800);
    }
  }

  // Interactive Sandbox ("First-class developer experience" -> Test Mode Simulator)
  let selectedPolicy = $state('ascending');
  let simLogs = $state([
    {
      time: '00:01:12 UTC',
      status: 'HTTP 200',
      policy: 'ascending',
      verdict: 'PASSED',
      detail: '{ "engine": "Demo verifier", "cases": 9, "flagged": false, "violations": 0 }'
    },
    {
      time: '00:00:48 UTC',
      status: 'HTTP 200',
      policy: 'descending',
      verdict: 'FLAGGED',
      detail: '{ "engine": "Demo verifier", "cases": 9, "flagged": true, "violations": 3, "resend": "Sent" }'
    }
  ]);

  let isSimulating = $state(false);

  async function runSimulator() {
    isSimulating = true;
    const timestamp = new Date().toISOString().slice(11, 19) + ' UTC';
    if (selectedPolicy === 'ascending') {
      simLogs = [
        {
          time: timestamp,
          status: 'HTTP 200',
          policy: 'ascending',
          verdict: 'PASSED',
          detail: '{ "check": "Ascending schedule order", "cases": 9, "flagged": false, "evidence": [] }'
        },
        ...simLogs.slice(0, 4)
      ];
    } else if (selectedPolicy === 'descending') {
      simLogs = [
        {
          time: timestamp,
          status: 'HTTP 200',
          policy: 'descending',
          verdict: 'FLAGGED',
          detail: '{ "check": "Ascending schedule order", "cases": 9, "flagged": true, "evidence": [{"input":[0,1],"output":[1,0]},{"input":[0,2],"output":[2,0]},{"input":[1,2],"output":[2,1]}] }'
        },
        ...simLogs.slice(0, 4)
      ];
    } else {
      simLogs = [
        {
          time: timestamp,
          status: 'HTTP 200',
          policy: 'forma-vir',
          verdict: 'PROVED',
          detail: '{ "engine": "Forma SMT", "verdict": "Proved", "obligations": {"proved": 12, "failed": 0, "unknown": 0} }'
        },
        ...simLogs.slice(0, 4)
      ];
    }
    setTimeout(() => {
      isSimulating = false;
    }, 250);
  }

  // Interactive Split Inspector ("Inspect every counterexample")
  const proofFiles = [
    {
      id: 'passing',
      name: 'schedule.json (Ascending)',
      status: 'Passed',
      engine: 'Demo verifier',
      cases: 9,
      violations: 0,
      notification: 'Not needed',
      json: `{
  "order": "ascending"
}`,
      matrix: [
        { pair: '[0, 0]', out: '[0, 0]', ok: true },
        { pair: '[0, 1]', out: '[0, 1]', ok: true },
        { pair: '[0, 2]', out: '[0, 2]', ok: true },
        { pair: '[1, 0]', out: '[0, 1]', ok: true },
        { pair: '[1, 1]', out: '[1, 1]', ok: true },
        { pair: '[1, 2]', out: '[1, 2]', ok: true },
        { pair: '[2, 0]', out: '[0, 2]', ok: true },
        { pair: '[2, 1]', out: '[1, 2]', ok: true },
        { pair: '[2, 2]', out: '[2, 2]', ok: true }
      ]
    },
    {
      id: 'flagged',
      name: 'schedule.flagged.json (Descending)',
      status: 'Flagged',
      engine: 'Demo verifier',
      cases: 9,
      violations: 3,
      notification: 'Sent via Resend',
      json: `{
  "order": "descending"
}`,
      matrix: [
        { pair: '[0, 0]', out: '[0, 0]', ok: true },
        { pair: '[0, 1]', out: '[1, 0]', ok: false },
        { pair: '[0, 2]', out: '[2, 0]', ok: false },
        { pair: '[1, 0]', out: '[1, 0]', ok: false },
        { pair: '[1, 1]', out: '[1, 1]', ok: true },
        { pair: '[1, 2]', out: '[2, 1]', ok: false },
        { pair: '[2, 0]', out: '[2, 0]', ok: false },
        { pair: '[2, 1]', out: '[2, 1]', ok: false },
        { pair: '[2, 2]', out: '[2, 2]', ok: true }
      ]
    },
    {
      id: 'vir',
      name: '.formallabs/vir.json (Forma SMT)',
      status: 'Proved',
      engine: 'Forma SMT',
      cases: 9,
      violations: 0,
      notification: 'Not needed',
      json: `{
  "engine": "Forma SMT",
  "artifact_limit_kib": 256,
  "solver_deadline_s": 25,
  "obligations": {
    "proved": 9,
    "failed": 0,
    "unknown": 0
  }
}`,
      matrix: [
        { pair: 'OBL-01', out: 'UNSAT (Proved)', ok: true },
        { pair: 'OBL-02', out: 'UNSAT (Proved)', ok: true },
        { pair: 'OBL-03', out: 'UNSAT (Proved)', ok: true },
        { pair: 'OBL-04', out: 'UNSAT (Proved)', ok: true },
        { pair: 'OBL-05', out: 'UNSAT (Proved)', ok: true },
        { pair: 'OBL-06', out: 'UNSAT (Proved)', ok: true },
        { pair: 'OBL-07', out: 'UNSAT (Proved)', ok: true },
        { pair: 'OBL-08', out: 'UNSAT (Proved)', ok: true },
        { pair: 'OBL-09', out: 'UNSAT (Proved)', ok: true }
      ]
    }
  ];

  let selectedProofId = $state('flagged');
  let activeProof = $derived(proofFiles.find(f => f.id === selectedProofId) || proofFiles[0]);

  // 3x3 Feature Grid ("Verify invariants, not just unit tests")
  const capabilities = [
    {
      acronym: 'OIDC',
      title: 'Zero-secret GitHub Actions',
      desc: 'Authenticate push workflows directly with GitHub OIDC tokens verified against GitHub’s JWKS endpoint.'
    },
    {
      acronym: 'SPRITE',
      title: 'Isolated Fly Sprite workers',
      desc: 'Ephemeral Sprite execution holds an active lease during verification and scales to zero when idle.'
    },
    {
      acronym: 'SMT',
      title: 'Forma VIR proof engine',
      desc: 'Submit a 256 KiB checked-in VIR artifact and run bounded 25-second SMT solver obligations per commit.'
    },
    {
      acronym: 'SHA',
      title: 'Exact-commit provenance',
      desc: 'Fetches fixtures at the exact 40-character Git SHA via the GitHub App installation token or connector gateway.'
    },
    {
      acronym: 'RESEND',
      title: 'Idempotent Resend alerts',
      desc: 'Flagged regressions automatically dispatch transactional notifications with per-run idempotency keys.'
    },
    {
      acronym: 'CLAUDE',
      title: 'One-sentence AI synthesis',
      desc: 'Optional Claude Haiku 4.5 integration distills counterexample matrices into crisp human-readable summaries.'
    },
    {
      acronym: 'SQLITE',
      title: 'Durable Fly Volume queue',
      desc: 'Persistent SQLite state recovers interrupted runs on boot and maintains an auditable timeline of worker events.'
    },
    {
      acronym: 'FERNET',
      title: 'Encrypted session cookies',
      desc: 'Browser GitHub sessions use __Host- cookies encrypted with Fernet keys and automatic OAuth token refresh.'
    },
    {
      acronym: 'FINITE',
      title: 'Exhaustive domain sweeps',
      desc: 'Evaluates all 9 priority pairs across the synthetic scheduling domain to guarantee total ordering compliance.'
    }
  ];
</script>

<!-- SECTION 1: Trust / Architecture Bar -->
<section class="spotlight-horizon section-pad">
  <div class="container">
    <p class="trust-caption">
      Built for high-assurance engineering teams running on modern cloud infrastructure
    </p>
    <div class="logo-grid">
      <div class="logo-cell">
        <span class="logo-mark">◆</span>
        <span>Fly.io Machines</span>
      </div>
      <div class="logo-cell">
        <span class="logo-mark">◈</span>
        <span>Fly Sprites</span>
      </div>
      <div class="logo-cell">
        <span class="logo-mark">●</span>
        <span>GitHub Actions OIDC</span>
      </div>
      <div class="logo-cell">
        <span class="logo-mark">▲</span>
        <span>Forma SMT Solver</span>
      </div>
      <div class="logo-cell">
        <span class="logo-mark">✦</span>
        <span>Resend Delivery</span>
      </div>
      <div class="logo-cell">
        <span class="logo-mark">◎</span>
        <span>Claude Haiku 4.5</span>
      </div>
    </div>
  </div>
</section>

<!-- SECTION 2: SDK / Workflow Showcase ("Integrate this weekend") -->
<section class="section-pad">
  <div class="container center-header">
    <div class="squircle-3d" style="--glow-color: rgba(16, 185, 129, 0.4);">
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#34d399" stroke-width="1.75">
        <polyline points="16 18 22 12 16 6"></polyline>
        <polyline points="8 6 2 12 8 18"></polyline>
      </svg>
    </div>

    <h2 class="section-h2">
      <span class="text-gradient-metallic">Verify invariants</span>
      <span class="text-gradient-spectrum"> this weekend</span>
    </h2>
    <p class="section-sub">
      Drop a 7-line reusable GitHub Actions workflow or check in a Forma VIR artifact. Every push dispatches an isolated Fly Sprite run with auditable counterexamples.
    </p>

    <!-- Tab Bar -->
    <div class="sdk-tab-bar">
      {#each sdkTabs as tab (tab.id)}
        <button
          class="sdk-tab {selectedSdk === tab.id ? 'active' : ''}"
          onclick={() => (selectedSdk = tab.id)}
        >
          <span>{tab.label}</span>
          <span class="sdk-badge">{tab.badge}</span>
        </button>
      {/each}
    </div>

    <!-- Code Editor Window -->
    {#each sdkTabs.filter(t => t.id === selectedSdk) as activeTab (activeTab.id)}
      <div class="code-window bento-card">
        <div class="code-window-header">
          <div class="window-dots">
            <span class="dot red"></span>
            <span class="dot yellow"></span>
            <span class="dot green"></span>
          </div>
          <div class="window-filename font-mono-code">{activeTab.file}</div>
          <button class="copy-btn font-mono-code" onclick={copyCurrentCode}>
            {copiedCode ? 'Copied ✓' : 'Copy snippet'}
          </button>
        </div>
        <div class="code-window-body font-mono-code">
          {#each activeTab.code.split('\n') as line, idx}
            <div class="code-line">
              <span class="line-num">{idx + 1}</span>
              <span class="line-text">{line}</span>
            </div>
          {/each}
        </div>
        <div class="code-window-footer">
          <span class="footer-hint">SHA-pinned reusable workflow · Read-only repository contents</span>
          <a href="#dashboard" class="footer-link">Explore live runs →</a>
        </div>
      </div>
    {/each}
  </div>
</section>

<!-- SECTION 3: 2-Column Bento ("First-class developer experience") -->
<section class="section-pad">
  <div class="container">
    <div class="left-header">
      <h2 class="section-h2 text-gradient-metallic">First-class verification experience</h2>
      <p class="section-sub">
        We are a team of systems engineers who love formal methods and clean developer ergonomics. Our goal is to give every GitHub push an instant, deterministic proof record.
      </p>
    </div>

    <div class="bento-grid-2">
      <!-- Left Card: Interactive Test Mode Simulator -->
      <div class="bento-card bento-bottomless bento-pad">
        <div class="bento-head">
          <h3>Interactive policy simulator</h3>
          <p>
            Simulate a passing ascending schedule, a descending ordering regression, or a Forma SMT obligation check right in the browser.
          </p>
        </div>

        <div class="sim-controls">
          <select class="sim-select font-mono-code" bind:value={selectedPolicy} aria-label="Select verification policy">
            <option value="ascending">demo/schedule.json → "order": "ascending"</option>
            <option value="descending">demo/schedule.flagged.json → "order": "descending"</option>
            <option value="forma-vir">.formallabs/vir.json → Forma SMT Obligations</option>
          </select>
          <button class="btn-primary-white sim-send" onclick={runSimulator} disabled={isSimulating}>
            {isSimulating ? 'Running…' : 'Evaluate'}
          </button>
        </div>

        <div class="sim-log-stream font-mono-code">
          {#each simLogs as item, i (i)}
            <div class="sim-log-item">
              <div class="sim-log-meta">
                <span class="sim-http">{item.status}</span>
                <span class="status-badge {item.verdict === 'FLAGGED' ? 'status-flagged' : 'status-passed'}">
                  {item.verdict}
                </span>
                <span class="sim-time">{item.time}</span>
              </div>
              <div class="sim-log-json">{item.detail}</div>
            </div>
          {/each}
        </div>
      </div>

      <!-- Right Card: Modular Verification Pipeline & Resend Webhooks -->
      <div class="bento-card bento-bottomless bento-pad">
        <div class="bento-head">
          <h3>Modular Sprite & Resend pipeline</h3>
          <p>
            Real-time telemetry from the moment GitHub Actions mints an OIDC token to Sprite invariant evaluation and Resend email delivery.
          </p>
        </div>

        <div class="timeline-card">
          <div class="timeline-step">
            <div class="tl-node emerald"></div>
            <div class="tl-content">
              <div class="tl-row">
                <span class="status-badge status-passed">OIDC Verified</span>
                <span class="tl-meta font-mono-code">token.actions.githubusercontent.com</span>
              </div>
              <p class="tl-desc">Validated RS256 JWT signature & pinned workflow SHA</p>
            </div>
          </div>

          <div class="timeline-step">
            <div class="tl-node cyan"></div>
            <div class="tl-content">
              <div class="tl-row">
                <span class="status-badge status-running">Sprite Dispatched</span>
                <span class="tl-meta font-mono-code">POST /internal/verify</span>
              </div>
              <p class="tl-desc">Fetched exact commit snapshot via GitHub connector gateway</p>
            </div>
          </div>

          <div class="timeline-step">
            <div class="tl-node rose"></div>
            <div class="tl-content">
              <div class="tl-row">
                <span class="status-badge status-flagged">Invariant Flagged</span>
                <span class="tl-meta font-mono-code">3 / 9 pairs violated</span>
              </div>
              <p class="tl-desc">Priority pair [0, 1] sorted descending → [1, 0]</p>
            </div>
          </div>

          <div class="timeline-step">
            <div class="tl-node violet"></div>
            <div class="tl-content">
              <div class="tl-row">
                <span class="status-badge status-passed">Resend Delivered</span>
                <span class="tl-meta font-mono-code">api.resend.com/emails</span>
              </div>
              <p class="tl-desc">Idempotency-Key: formallabs/run_id · Instant alert delivered</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>
</section>

<!-- SECTION 4: Interactive Split Proof Inspector ("Develop proofs with total visibility") -->
<section class="section-pad">
  <div class="container center-header">
    <div class="squircle-3d" style="--glow-color: rgba(56, 189, 248, 0.4);">
      <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#38bdf8" stroke-width="1.75">
        <path d="M12 2L2 7l10 5 10-5-10-5z"></path>
        <path d="M2 17l10 5 10-5"></path>
        <path d="M2 12l10 5 10-5"></path>
      </svg>
    </div>

    <h2 class="section-h2 text-gradient-metallic">Inspect every counterexample</h2>
    <p class="section-sub">
      Switch between passing schedules, flagged regressions, and Forma SMT obligations to see the exact finite-domain evidence stored on every run.
    </p>

    <div class="inspector-window bento-card">
      <div class="code-window-header">
        <div class="window-dots">
          <span class="dot red"></span>
          <span class="dot yellow"></span>
          <span class="dot green"></span>
        </div>
        <div class="window-filename font-mono-code">FormalLabs Proof Workbench · 9-Pair Finite Domain</div>
        <div class="inspector-status">
          <span class="status-badge {activeProof.status === 'Flagged' ? 'status-flagged' : 'status-passed'}">
            {activeProof.status}
          </span>
        </div>
      </div>

      <div class="inspector-grid">
        <!-- Left File Tree -->
        <div class="inspector-sidebar">
          <div class="sidebar-title font-mono-code">FIXTURES & ARTIFACTS</div>
          {#each proofFiles as file (file.id)}
            <button
              class="file-item {selectedProofId === file.id ? 'active' : ''}"
              onclick={() => (selectedProofId = file.id)}
            >
              <span class="file-dot {file.status === 'Flagged' ? 'rose' : 'emerald'}"></span>
              <span class="file-name font-mono-code">{file.name}</span>
            </button>
          {/each}

          <div class="sidebar-meta">
            <div class="meta-kv">
              <span>Engine</span>
              <strong class="font-mono-code">{activeProof.engine}</strong>
            </div>
            <div class="meta-kv">
              <span>Domain Cases</span>
              <strong class="font-mono-code">{activeProof.cases} pairs</strong>
            </div>
            <div class="meta-kv">
              <span>Violations</span>
              <strong class="font-mono-code">{activeProof.violations}</strong>
            </div>
            <div class="meta-kv">
              <span>Resend Mail</span>
              <strong class="font-mono-code">{activeProof.notification}</strong>
            </div>
          </div>
        </div>

        <!-- Middle Input Artifact Source -->
        <div class="inspector-code font-mono-code">
          <div class="pane-label">COMMITTED ARTIFACT AT SHA</div>
          <pre>{activeProof.json}</pre>
        </div>

        <!-- Right Finite Domain Evaluation Matrix -->
        <div class="inspector-matrix">
          <div class="pane-label font-mono-code">EVALUATION EVIDENCE (3×3 PRIORITY PAIRS)</div>
          <div class="matrix-grid">
            {#each activeProof.matrix as cell, idx (idx)}
              <div class="matrix-cell {cell.ok ? 'ok' : 'violated'}">
                <div class="matrix-pair font-mono-code">Input {cell.pair}</div>
                <div class="matrix-out font-mono-code">→ {cell.out}</div>
                <div class="matrix-tag font-mono-code">{cell.ok ? 'MONOTONIC' : 'VIOLATION'}</div>
              </div>
            {/each}
          </div>
        </div>
      </div>
    </div>
  </div>
</section>

<!-- SECTION 5: 3x3 Feature Grid ("Reach mathematical certainty, not flaky CI") -->
<section class="spotlight-horizon section-pad">
  <div class="container">
    <div class="left-header">
      <h2 class="section-h2 text-gradient-metallic">
        Reach mathematical certainty,<br />not flaky test suites
      </h2>
    </div>

    <div class="feature-grid-9">
      {#each capabilities as cap (cap.acronym)}
        <div class="feature-cell">
          <div class="feature-tag font-mono-code">{cap.acronym}</div>
          <h3>{cap.title}</h3>
          <p>{cap.desc}</p>
        </div>
      {/each}
    </div>
  </div>
</section>

<style>
  .section-pad {
    padding: 88px 0;
  }

  .container {
    max-width: 1200px;
    margin: 0 auto;
    padding: 0 24px;
  }

  .center-header {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
  }

  .left-header {
    max-width: 640px;
    margin-bottom: 48px;
  }

  .section-h2 {
    font-size: clamp(2.25rem, 4.5vw, 3.5rem);
    font-weight: 600;
    letter-spacing: -0.035em;
    line-height: 1.12;
    margin: 22px 0 16px;
  }

  .section-sub {
    color: var(--text-secondary);
    font-size: 17px;
    line-height: 1.6;
    max-width: 620px;
  }

  /* Trust bar */
  .trust-caption {
    text-align: center;
    color: var(--text-muted);
    font-size: 14px;
    margin-bottom: 32px;
  }

  .logo-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
    gap: 16px;
  }

  .logo-cell {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 18px 16px;
    border-radius: 16px;
    border: 1px solid rgba(255, 255, 255, 0.05);
    background: rgba(255, 255, 255, 0.015);
    color: #a1a1aa;
    font-size: 14px;
    font-weight: 500;
    transition: all 0.2s ease;
  }
  .logo-cell:hover {
    color: #ffffff;
    border-color: rgba(255, 255, 255, 0.14);
    background: rgba(255, 255, 255, 0.035);
  }
  .logo-mark {
    color: #10b981;
    font-size: 13px;
  }

  /* SDK Tabs */
  .sdk-tab-bar {
    display: flex;
    flex-wrap: wrap;
    justify-content: center;
    gap: 10px;
    margin: 36px 0 24px;
  }

  .sdk-tab {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 10px 16px;
    border-radius: 14px;
    border: 1px solid var(--border-hairline);
    background: rgba(255, 255, 255, 0.02);
    color: var(--text-secondary);
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.2s ease;
  }
  .sdk-tab:hover {
    color: #ffffff;
    border-color: rgba(255, 255, 255, 0.18);
  }
  .sdk-tab.active {
    color: #ffffff;
    border-color: rgba(16, 185, 129, 0.45);
    background: linear-gradient(180deg, rgba(16, 185, 129, 0.12) 0%, rgba(255, 255, 255, 0.02) 100%);
    box-shadow: 0 10px 28px -10px rgba(16, 185, 129, 0.4);
  }

  .sdk-badge {
    font-family: var(--font-mono);
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 6px;
    background: rgba(255, 255, 255, 0.06);
    color: #d4d4d8;
  }

  /* Code Window */
  .code-window {
    width: 100%;
    max-width: 880px;
    text-align: left;
    background: #050507;
  }

  .code-window-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 14px 20px;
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

  .window-filename {
    font-size: 12px;
    color: var(--text-secondary);
  }

  .copy-btn {
    padding: 5px 11px;
    border-radius: 8px;
    border: 1px solid var(--border-hairline);
    background: rgba(255, 255, 255, 0.04);
    font-size: 11px;
    color: #d4d4d8;
    cursor: pointer;
    transition: all 0.15s ease;
  }
  .copy-btn:hover {
    background: rgba(255, 255, 255, 0.1);
    color: #ffffff;
  }

  .code-window-body {
    padding: 22px 20px;
    overflow-x: auto;
    font-size: 13px;
    line-height: 1.7;
  }

  .code-line {
    display: flex;
    gap: 18px;
    white-space: pre;
  }
  .line-num {
    width: 24px;
    text-align: right;
    color: #52525b;
    user-select: none;
  }
  .line-text {
    color: #e4e4e7;
  }

  .code-window-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 20px;
    border-top: 1px solid var(--border-hairline);
    background: rgba(255, 255, 255, 0.015);
    font-size: 12px;
    color: var(--text-muted);
  }
  .footer-link {
    color: #34d399;
    font-weight: 500;
  }

  /* Bento 2-Col */
  .bento-grid-2 {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
    gap: 24px;
  }

  .bento-pad {
    padding: 32px;
  }

  .bento-head h3 {
    font-size: 22px;
    font-weight: 600;
    letter-spacing: -0.02em;
    margin-bottom: 8px;
  }
  .bento-head p {
    color: var(--text-secondary);
    font-size: 14px;
    line-height: 1.6;
    margin-bottom: 24px;
  }

  .sim-controls {
    display: flex;
    gap: 10px;
    margin-bottom: 18px;
  }

  .sim-select {
    flex: 1;
    padding: 10px 12px;
    border-radius: 12px;
    border: 1px solid var(--border-strong);
    background: #08080c;
    color: #e4e4e7;
    font-size: 12px;
    outline: none;
  }

  .sim-send {
    padding: 10px 16px;
    font-size: 13px;
  }

  .sim-log-stream {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .sim-log-item {
    padding: 12px 14px;
    border-radius: 12px;
    background: rgba(0, 0, 0, 0.65);
    border: 1px solid var(--border-hairline);
    font-size: 12px;
  }

  .sim-log-meta {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 6px;
  }
  .sim-http {
    color: #10b981;
    font-weight: 600;
  }
  .sim-time {
    margin-left: auto;
    color: var(--text-muted);
    font-size: 11px;
  }
  .sim-log-json {
    color: #a1a1aa;
    word-break: break-all;
    font-size: 11.5px;
  }

  /* Timeline */
  .timeline-card {
    display: flex;
    flex-direction: column;
    gap: 18px;
    position: relative;
    padding-left: 8px;
  }
  .timeline-step {
    display: flex;
    gap: 14px;
    align-items: flex-start;
  }
  .tl-node {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    margin-top: 6px;
    flex-shrink: 0;
  }
  .tl-node.emerald { background: #10b981; box-shadow: 0 0 10px #10b981; }
  .tl-node.cyan { background: #38bdf8; box-shadow: 0 0 10px #38bdf8; }
  .tl-node.rose { background: #f43f5e; box-shadow: 0 0 10px #f43f5e; }
  .tl-node.violet { background: #a855f7; box-shadow: 0 0 10px #a855f7; }

  .tl-content {
    flex: 1;
    padding: 12px 14px;
    border-radius: 12px;
    border: 1px solid var(--border-hairline);
    background: rgba(255, 255, 255, 0.015);
  }
  .tl-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 6px;
    flex-wrap: wrap;
  }
  .tl-meta {
    font-size: 11px;
    color: var(--text-muted);
  }
  .tl-desc {
    font-size: 13px;
    color: var(--text-secondary);
  }

  /* Split Inspector Window */
  .inspector-window {
    width: 100%;
    margin-top: 36px;
    text-align: left;
    background: #050508;
  }

  .inspector-grid {
    display: grid;
    grid-template-columns: 270px 260px 1fr;
    min-height: 360px;
  }
  @media (max-width: 960px) {
    .inspector-grid {
      grid-template-columns: 1fr;
    }
  }

  .inspector-sidebar {
    border-right: 1px solid var(--border-hairline);
    padding: 18px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    background: rgba(255, 255, 255, 0.01);
  }

  .sidebar-title, .pane-label {
    font-size: 11px;
    color: var(--text-muted);
    letter-spacing: 0.06em;
    margin-bottom: 8px;
  }

  .file-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 12px;
    border-radius: 10px;
    border: 1px solid transparent;
    background: transparent;
    color: var(--text-secondary);
    text-align: left;
    cursor: pointer;
    font-size: 12px;
    transition: all 0.15s ease;
  }
  .file-item:hover {
    background: rgba(255, 255, 255, 0.04);
    color: #ffffff;
  }
  .file-item.active {
    background: rgba(255, 255, 255, 0.06);
    border-color: var(--border-strong);
    color: #ffffff;
  }

  .file-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    flex-shrink: 0;
  }
  .file-dot.emerald { background: #10b981; box-shadow: 0 0 6px #10b981; }
  .file-dot.rose { background: #f43f5e; box-shadow: 0 0 6px #f43f5e; }

  .sidebar-meta {
    margin-top: auto;
    padding-top: 16px;
    border-top: 1px solid var(--border-hairline);
    display: flex;
    flex-direction: column;
    gap: 8px;
    font-size: 12px;
  }
  .meta-kv {
    display: flex;
    justify-content: space-between;
    color: var(--text-muted);
  }
  .meta-kv strong {
    color: #e4e4e7;
    font-weight: 500;
  }

  .inspector-code {
    border-right: 1px solid var(--border-hairline);
    padding: 18px;
    background: rgba(0, 0, 0, 0.4);
  }
  .inspector-code pre {
    font-size: 12.5px;
    color: #34d399;
    line-height: 1.65;
    white-space: pre-wrap;
  }

  .inspector-matrix {
    padding: 18px;
  }
  .matrix-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 10px;
  }
  @media (max-width: 600px) {
    .matrix-grid {
      grid-template-columns: repeat(2, 1fr);
    }
  }

  .matrix-cell {
    padding: 12px;
    border-radius: 10px;
    border: 1px solid var(--border-hairline);
    background: rgba(255, 255, 255, 0.02);
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .matrix-cell.ok {
    border-color: rgba(16, 185, 129, 0.22);
    background: rgba(16, 185, 129, 0.04);
  }
  .matrix-cell.violated {
    border-color: rgba(244, 63, 94, 0.35);
    background: rgba(244, 63, 94, 0.08);
  }
  .matrix-pair {
    font-size: 11px;
    color: var(--text-secondary);
  }
  .matrix-out {
    font-size: 13px;
    font-weight: 600;
    color: #ffffff;
  }
  .matrix-tag {
    font-size: 10px;
    margin-top: 2px;
  }
  .matrix-cell.ok .matrix-tag { color: #34d399; }
  .matrix-cell.violated .matrix-tag { color: #fb7185; }

  /* 3x3 Feature Grid */
  .feature-grid-9 {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 36px 32px;
  }
  .feature-cell {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .feature-tag {
    align-self: flex-start;
    font-size: 11px;
    font-weight: 600;
    color: #34d399;
    padding: 3px 9px;
    border-radius: 6px;
    background: rgba(16, 185, 129, 0.1);
    border: 1px solid rgba(16, 185, 129, 0.22);
    margin-bottom: 4px;
  }
  .feature-cell h3 {
    font-size: 18px;
    font-weight: 600;
    color: #ffffff;
    letter-spacing: -0.015em;
  }
  .feature-cell p {
    font-size: 14px;
    color: var(--text-secondary);
    line-height: 1.6;
  }
</style>
