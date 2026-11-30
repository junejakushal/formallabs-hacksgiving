<script>
  // The hero's picture of how FormalLabs works: code, Verification IR, proofs, agent, sanitizer, patch, as one looping
  // three.js scene (heroScene.js), with each stage's label as HTML over the canvas, lit while its stage plays.
  // NOTE. heroScene.js, and three.js with it, is imported once the page's first content is painted, and only when the
  // browser gives a WebGL2 context. The box keeps its height whatever is shown, so nothing on the page moves.
  // NOTE. Reduced motion draws the patch moment once; without WebGL2 the six stages show as an HTML row.
  // The loop runs only while the tab is visible and the hero is on screen; time pauses rather than skips.
  // The `heroTime` query parameter (seconds into the loop) holds the scene still at that moment, for screenshots.
  // Used by the hero in App.svelte.
  import { onMount } from 'svelte';

  // Each stage's label: its color, its place in the scene, and when it is lit (seconds into the loop)
  const STAGES = [
    { name: 'Code', color: '#38bdf8', anchor: [-3.3, 1.75, 0], from: 0.2, to: 2.8 },
    { name: 'Verification IR', color: '#a855f7', anchor: [-1.2, -1.5, 0], from: 2.5, to: 4.6 },
    { name: 'Proofs', color: '#10b981', anchor: [2.2, -1.5, 0.6], from: 4.2, to: 7.3 },
    { name: 'Agent', color: '#a855f7', anchor: [0.5, 1.6, 0.6], from: 7.6, to: 8.9 },
    { name: 'Sanitizer', color: '#f43f5e', anchor: [3.4, 1.7, 0.6], from: 8.9, to: 9.9 },
    { name: 'Patch', color: '#10b981', anchor: [2.2, 3.0, 0.6], from: 9.9, to: 12.8 }
  ];
  const DESCRIPTION = 'How FormalLabs works, in six steps. Code: tiles of source code drift in. Verification IR: they ' +
    'pass into a glowing prism, the Verification IR. Proofs: a lattice of cubes comes out, one per proof obligation, ' +
    'and they turn green one after another as they are proved. Agent: one cube turns red and lifts out, and an AI ' +
    'agent circles it. Sanitizer: a red flash on the cube, the sanitizer confirms the bug. Patch: a patch slots onto ' +
    'the cube, it turns green and drops back into the lattice.';

  let host, canvas;
  const labels = [];
  let mode = $state('loading');  // 'scene' once the first frame is drawn; 'row' without WebGL2

  onMount(() => {
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    const seek = new URLSearchParams(location.search).get('heroTime');
    let pipeline = null, scene = null, frameRequest = 0, lastFrame = 0, loopTime = 0, onScreen = false, stopped = false;
    const stillTime = () => seek !== null && Number.isFinite(Number(seek)) ? Number(seek) % pipeline.LOOP_SECONDS
      : reducedMotion.matches ? pipeline.PATCH_MOMENT : null;

    // Draws one moment; lights each label while its stage plays, dims it after, and fades all at the loop's end
    function show(time) {
      scene.draw(time);
      STAGES.forEach((stage, index) => {
        const lit = pipeline.phase(time, stage.from, stage.from + 0.35);
        const dimmed = pipeline.phase(time, stage.to, stage.to + 0.4);
        labels[index].style.opacity = String(lit * (1 - 0.4 * dimmed) * (1 - pipeline.phase(time, 13.0, 13.7)));
      });
    }
    function frame(now) {
      loopTime = (loopTime + Math.min(now - lastFrame, 100) / 1000) % pipeline.LOOP_SECONDS;  // a long gap is one frame
      lastFrame = now;
      show(loopTime);
      frameRequest = requestAnimationFrame(frame);
    }
    // Runs the loop only while the scene moves, the tab is visible and the hero is on screen; else shows the still
    function update() {
      if (!scene) return;
      const still = stillTime();
      const run = still === null && onScreen && document.visibilityState === 'visible';
      if (run && !frameRequest) {
        lastFrame = performance.now();
        frameRequest = requestAnimationFrame(frame);
      }
      if (!run && frameRequest) {
        cancelAnimationFrame(frameRequest);
        frameRequest = 0;
      }
      if (still !== null) show(still);
    }
    function fit() {
      const places = scene.resize(host.clientWidth, host.clientHeight, STAGES.map((stage) => stage.anchor));
      places.forEach(([left, top], index) => {
        const halfWidth = labels[index].offsetWidth / 2;  // each label stays inside the box
        const inside = Math.min(Math.max(left, halfWidth + 4), host.clientWidth - halfWidth - 4);
        labels[index].style.transform = `translate(${inside}px, ${top}px) translate(-50%, -50%)`;
      });
      show(stillTime() ?? loopTime);  // resizing clears the canvas
    }

    async function start() {
      if (stopped) return;
      const probe = document.createElement('canvas').getContext('webgl2');
      if (!probe) {
        mode = 'row';
        return;
      }
      probe.getExtension('WEBGL_lose_context')?.loseContext();
      try {
        pipeline = await import('./heroScene.js');
        if (stopped) return;
        scene = pipeline.buildScene(canvas, host.clientWidth < 520);
      } catch (error) {
        console.error('The hero animation could not start; its stages show as text instead.', error);
        mode = 'row';
        return;
      }
      fit();
      mode = 'scene';
      update();
    }

    const resizeObserver = new ResizeObserver(() => scene && fit());
    resizeObserver.observe(host);
    document.fonts.ready.then(() => scene && fit());  // the labels' widths change with the font
    const screenObserver = new IntersectionObserver(([entry]) => { onScreen = entry.isIntersecting; update(); });
    screenObserver.observe(host);
    document.addEventListener('visibilitychange', update);
    reducedMotion.addEventListener('change', update);
    // Starts once the page's first content is on screen; without paint timing, after the next frame
    const paintObserver = new PerformanceObserver((entries) => {
      if (entries.getEntriesByName('first-contentful-paint').length) setTimeout(start);
    });
    if (PerformanceObserver.supportedEntryTypes?.includes('paint')) paintObserver.observe({ type: 'paint', buffered: true });
    else requestAnimationFrame(() => setTimeout(start));
    return () => {
      stopped = true;
      cancelAnimationFrame(frameRequest);
      paintObserver.disconnect();
      resizeObserver.disconnect();
      screenObserver.disconnect();
      document.removeEventListener('visibilitychange', update);
      reducedMotion.removeEventListener('change', update);
      scene?.dispose();
    };
  });
</script>

<div class="pipeline" class:row={mode === 'row'} data-mode={mode} bind:this={host}>
  <div class="picture" role="img" aria-label={DESCRIPTION}><canvas bind:this={canvas}></canvas></div>
  <ol class="stages" aria-label="How FormalLabs works" aria-hidden={mode !== 'row'}>
    {#each STAGES as stage, index (stage.name)}
      <li bind:this={labels[index]} style="--stage-color: {stage.color}">
        <span class="stage"><span class="dot"></span>{stage.name}</span>
      </li>
    {/each}
  </ol>
</div>

<style>
  .pipeline { position: relative; height: 440px; }
  .picture, canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
  canvas { mask-image: radial-gradient(ellipse at center, black 62%, transparent 85%); }  /* soft edges */
  .stages { list-style: none; }
  .stages li { position: absolute; left: 0; top: 0; opacity: 0; pointer-events: none; }
  .stage {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 5px 11px;
    border-radius: 9999px;
    background: rgba(10, 10, 14, 0.75);
    border: 1px solid rgba(255, 255, 255, 0.1);
    font-family: var(--font-mono);
    font-size: 11px;
    color: #d4d4d8;
    white-space: nowrap;
  }
  .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--stage-color); box-shadow: 0 0 8px var(--stage-color); }
  /* Without WebGL2: the six stages as a row that wraps, arrows between them */
  .row .picture { display: none; }
  .row .stages {
    position: absolute;
    inset: 0;
    display: flex;
    flex-wrap: wrap;
    align-content: center;
    justify-content: center;
    gap: 14px 8px;
    padding: 24px;
  }
  .row .stages li { position: static; opacity: 1; }
  .row .stages li:not(:last-child)::after { content: '→'; margin-left: 8px; color: var(--text-faint); }
  @media (max-width: 600px) {
    .pipeline { height: 320px; }
    .stage { padding: 4px 9px; font-size: 10px; }
  }
</style>
