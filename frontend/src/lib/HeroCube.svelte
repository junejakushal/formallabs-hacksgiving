<script>
  let activeRing = $state(0);
  let hoveredCell = $state(-1);

  // The kinds of proof obligation a memory access gets, as decoration: the accent tile is one that goes to investigation
  const cells = [
    { id: 0, label: 'read', state: 'proved', code: 'in bounds' },
    { id: 1, label: 'write', state: 'proved', code: 'allowed' },
    { id: 2, label: 'read', state: 'proved', code: 'in bounds' },
    { id: 3, label: 'write', state: 'proved', code: 'allowed' },
    { id: 4, label: 'read', state: 'accent', code: 'investigate' },
    { id: 5, label: 'write', state: 'proved', code: 'allowed' },
    { id: 6, label: 'read', state: 'proved', code: 'in bounds' },
    { id: 7, label: 'write', state: 'proved', code: 'allowed' },
    { id: 8, label: 'read', state: 'proved', code: 'in bounds' }
  ];
</script>

<div class="cube-stage">
  <!-- Ambient volumetric light beams -->
  <div class="light-beam beam-1"></div>
  <div class="light-beam beam-2"></div>
  <div class="core-glow"></div>

  <!-- 3D Isometric Verification Monolith / Rubik's Cube -->
  <div class="scene">
    <div class="cube">
      <!-- Front face -->
      <div class="face front">
        {#each cells as cell (cell.id)}
          <div
            class="tile {cell.state}"
            role="presentation"
            onmouseenter={() => hoveredCell = cell.id}
            onmouseleave={() => hoveredCell = -1}
          >
            <span class="tile-label">{cell.label}</span>
            <span class="tile-code">{cell.code}</span>
            <span class="tile-dot"></span>
          </div>
        {/each}
      </div>

      <!-- Back face -->
      <div class="face back">
        {#each cells as cell (cell.id)}
          <div class="tile">
            <span class="tile-label">every</span>
            <span class="tile-code">input</span>
          </div>
        {/each}
      </div>

      <!-- Right face -->
      <div class="face right">
        {#each cells as cell (cell.id)}
          <div class="tile {cell.id === 4 ? 'cyan' : ''}">
            <span class="tile-label">VIR</span>
            <span class="tile-code">model</span>
          </div>
        {/each}
      </div>

      <!-- Left face -->
      <div class="face left">
        {#each cells as cell (cell.id)}
          <div class="tile">
            <span class="tile-label">commit</span>
            <span class="tile-code">SHA</span>
          </div>
        {/each}
      </div>

      <!-- Top face -->
      <div class="face top">
        {#each cells as cell (cell.id)}
          <div class="tile {cell.id % 2 === 0 ? 'proved' : ''}">
            <span class="tile-label">FLY.{cell.id}</span>
          </div>
        {/each}
      </div>

      <!-- Bottom face -->
      <div class="face bottom">
        {#each cells as cell (cell.id)}
          <div class="tile"></div>
        {/each}
      </div>
    </div>
  </div>

  <!-- Floor perspective grid reflection -->
  <div class="floor-grid"></div>

  <!-- Floating telemetry pill below cube -->
  <div class="cube-telemetry">
    <span class="pulse-dot" style="color: #10b981;"></span>
    <span class="font-mono-code">
      {#if hoveredCell >= 0}
        OBLIGATION {cells[hoveredCell].label} → {cells[hoveredCell].code}
      {:else}
        VERIFICATION IR · EVERY INPUT
      {/if}
    </span>
  </div>
</div>

<style>
  .cube-stage {
    position: relative;
    width: 100%;
    height: 440px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    perspective: 1100px;
    user-select: none;
  }

  .light-beam {
    position: absolute;
    pointer-events: none;
    filter: blur(45px);
    opacity: 0.35;
  }
  .beam-1 {
    width: 340px;
    height: 140px;
    top: 8%;
    right: 5%;
    background: linear-gradient(135deg, rgba(255, 255, 255, 0.25), rgba(56, 189, 248, 0.08), transparent);
    transform: rotate(-32deg);
  }
  .beam-2 {
    width: 280px;
    height: 120px;
    bottom: 18%;
    left: 10%;
    background: linear-gradient(135deg, rgba(16, 185, 129, 0.22), rgba(168, 85, 247, 0.1), transparent);
    transform: rotate(-25deg);
  }

  .core-glow {
    position: absolute;
    width: 240px;
    height: 240px;
    border-radius: 50%;
    background: radial-gradient(circle, rgba(16, 185, 129, 0.16) 0%, rgba(56, 189, 248, 0.06) 45%, transparent 70%);
    filter: blur(25px);
    pointer-events: none;
  }

  .scene {
    width: 216px;
    height: 216px;
    perspective: 900px;
    animation: floatCube 6s ease-in-out infinite;
    z-index: 2;
  }

  .cube {
    width: 100%;
    height: 100%;
    position: relative;
    transform-style: preserve-3d;
    transform: rotateX(-22deg) rotateY(-38deg);
    animation: spinSlow 28s linear infinite;
  }
  .scene:hover .cube {
    animation-play-state: paused;
  }

  .face {
    position: absolute;
    width: 216px;
    height: 216px;
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    grid-template-rows: repeat(3, 1fr);
    gap: 6px;
    padding: 6px;
    background: rgba(5, 5, 8, 0.92);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 16px;
    box-shadow: inset 0 0 24px rgba(0, 0, 0, 0.9);
    backface-visibility: visible;
  }

  .front  { transform: rotateY(0deg) translateZ(108px); }
  .back   { transform: rotateY(180deg) translateZ(108px); }
  .right  { transform: rotateY(90deg) translateZ(108px); }
  .left   { transform: rotateY(-90deg) translateZ(108px); }
  .top    { transform: rotateX(90deg) translateZ(108px); }
  .bottom { transform: rotateX(-90deg) translateZ(108px); }

  .tile {
    position: relative;
    background: linear-gradient(145deg, #121217 0%, #07070a 100%);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 9px;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    justify-content: space-between;
    padding: 7px;
    transition: all 0.2s ease;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.12);
  }
  .tile:hover {
    border-color: rgba(16, 185, 129, 0.65);
    background: linear-gradient(145deg, rgba(16, 185, 129, 0.18) 0%, #090d0c 100%);
    transform: translateZ(6px);
  }

  .tile.accent {
    background: linear-gradient(135deg, rgba(16, 185, 129, 0.24) 0%, rgba(56, 189, 248, 0.12) 100%);
    border-color: rgba(16, 185, 129, 0.45);
    box-shadow: 0 0 18px rgba(16, 185, 129, 0.25), inset 0 1px 0 rgba(255, 255, 255, 0.25);
  }

  .tile.cyan {
    background: linear-gradient(135deg, rgba(56, 189, 248, 0.22) 0%, rgba(168, 85, 247, 0.12) 100%);
    border-color: rgba(56, 189, 248, 0.45);
  }

  .tile-label {
    font-family: var(--font-mono);
    font-size: 9px;
    color: #71717a;
    letter-spacing: -0.02em;
  }

  .tile-code {
    font-family: var(--font-mono);
    font-size: 10px;
    font-weight: 600;
    color: #e4e4e7;
  }

  .tile-dot {
    position: absolute;
    top: 7px;
    right: 7px;
    width: 4px;
    height: 4px;
    border-radius: 50%;
    background: #10b981;
    box-shadow: 0 0 6px #10b981;
  }

  .floor-grid {
    position: absolute;
    bottom: 24px;
    width: 340px;
    height: 95px;
    background-image:
      linear-gradient(to right, rgba(255, 255, 255, 0.06) 1px, transparent 1px),
      linear-gradient(to bottom, rgba(255, 255, 255, 0.06) 1px, transparent 1px);
    background-size: 24px 24px;
    transform: rotateX(72deg);
    mask-image: radial-gradient(ellipse at center, black 20%, transparent 72%);
    -webkit-mask-image: radial-gradient(ellipse at center, black 20%, transparent 72%);
    pointer-events: none;
  }

  .cube-telemetry {
    margin-top: 48px;
    display: inline-flex;
    align-items: center;
    gap: 10px;
    padding: 7px 14px;
    border-radius: 9999px;
    background: rgba(255, 255, 255, 0.03);
    border: 1px solid rgba(255, 255, 255, 0.08);
    font-size: 11px;
    color: #a1a1aa;
    z-index: 3;
    backdrop-filter: blur(12px);
  }
</style>
