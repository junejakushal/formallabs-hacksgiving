<script>
  // The hero's picture of how FormalLabs works: code, Verification IR, proofs, agent, sanitizer, patch, as one looping
  // three.js scene (heroScene.js), with each stage's label as HTML over the canvas, lit while its stage plays.
  // NOTE. heroScene.js, and three.js with it, is imported once the page's first content is painted, and only when the
  // browser gives a WebGL2 context. The box keeps its height whatever is shown, so nothing on the page moves.
  // NOTE. Reduced motion draws the scene's summary once (the patch moment, with the code tiles still in place and the
  //       failing cube still red), every label lit and numbered; without WebGL2 the six stages show as a numbered list.
  // The loop runs only while the tab is visible and the hero is on screen; time pauses rather than skips.
  // The `heroTime` query parameter (seconds into the loop) holds the scene still at that moment, for screenshots.
  // Used by the hero in App.svelte.
  import { onMount } from 'svelte';

  // Each stage's label: a line for the list without WebGL2, its color, its place in the scene, when it is lit (seconds
  // into the loop), and its opacity once its stage is over (the code's tiles are gone by then)
  const STAGES = [
    { name: 'Code', detail: 'your C program', color: '#38bdf8', anchor: [-3.3, 1.75, 0], from: 0.2, to: 2.8, after: 0 },
    { name: 'Verification IR', detail: 'a model of it', color: '#a855f7', anchor: [-1.2, -1.5, 0], from: 2.5, to: 4.2 },
    { name: 'Proofs', detail: 'proved, or unproven', color: '#10b981', anchor: [2.2, -1.5, 0.6], from: 4.0, to: 6.6 },
    { name: 'Agent', detail: 'sent where a proof fails', color: '#ede9fe', anchor: [0.7, 2.75, 0.3], from: 6.6, to: 8.6 },
    { name: 'Sanitizer', detail: 'confirms the bug', color: '#f43f5e', anchor: [3.4, 1.7, 0.6], from: 8.6, to: 10.1 },
    { name: 'Patch', detail: 'a fix, then tested', color: '#10b981', anchor: [2.2, 3.0, 0.6], from: 10.1, to: 12.8 }
  ];
  const DESCRIPTION = 'How FormalLabs works, in six steps. 1, Code: tiles of source code drift in. 2, Verification IR: ' +
    'they pass into a glowing prism, the Verification IR. 3, Proofs: a lattice of cubes comes out, one per proof ' +
    'obligation, and they turn green one after another as they are proved; one stays dark with red edges, its proof ' +
    'failed. 4, Agent: that cube lifts out, and an AI agent circles it. 5, Sanitizer: a red flash, and the cube glows ' +
    'red: the sanitizer confirms the bug. 6, Patch: a patch slots onto the cube, it turns green and drops back into ' +
    'the lattice.';

  let host, canvas;
  const labels = [];
  let mode = $state('loading');  // 'scene' once the first frame is drawn; 'row' without WebGL2

  onMount(() => {
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    const seek = new URLSearchParams(location.search).get('heroTime');
    let pipeline = null, scene = null, frameRequest = 0, lastFrame = 0, loopTime = 0, onScreen = false, stopped = false;
    // The frame to hold, as [time, summary]: a seek holds the loop at that moment; reduced motion holds the summary
    const held = () => seek !== null && Number.isFinite(Number(seek)) ? [Number(seek) % pipeline.LOOP_SECONDS, false]
      : reducedMotion.matches ? [pipeline.PATCH_MOMENT, true] : null;

    // Draws one moment; lights each label while its stage plays, dims it after, and fades all at the loop's end.
    // The summary lights every label.
    function show(time, summary) {
      scene.draw(time, summary);
      STAGES.forEach((stage, index) => {
        const lit = pipeline.phase(time, stage.from, stage.from + 0.35);
        const dimmed = (1 - (stage.after ?? 0.6)) * pipeline.phase(time, stage.to, stage.to + 0.4);
        const opacity = summary ? 1 : lit * (1 - dimmed) * (1 - pipeline.phase(time, 13.0, 13.7));
        labels[index].style.opacity = String(opacity);
      });
    }
    function frame(now) {
      loopTime = (loopTime + Math.min(now - lastFrame, 100) / 1000) % pipeline.LOOP_SECONDS;  // a long gap is one frame
      lastFrame = now;
      show(loopTime, false);
      frameRequest = requestAnimationFrame(frame);
    }
    // Runs the loop only while the scene moves, the tab is visible and the hero is on screen; else shows the still
    function update() {
      if (!scene) return;
      const hold = held();
      const run = !hold && onScreen && document.visibilityState === 'visible';
      if (run && !frameRequest) {
        lastFrame = performance.now();
        frameRequest = requestAnimationFrame(frame);
      }
      if (!run && frameRequest) {
        cancelAnimationFrame(frameRequest);
        frameRequest = 0;
      }
      if (hold) show(...hold);
    }
    function fit() {
      const places = scene.resize(host.clientWidth, host.clientHeight, STAGES.map((stage) => stage.anchor));
      // Each label stays inside the box
      const inside = (place, half, size) => Math.min(Math.max(place, half + 4), size - half - 4);
      places.forEach(([left, top], index) => {
        const x = inside(left, labels[index].offsetWidth / 2, host.clientWidth);
        const y = inside(top, labels[index].offsetHeight / 2, host.clientHeight);
        labels[index].style.transform = `translate(${x}px, ${y}px) translate(-50%, -50%)`;
      });
      show(...(held() ?? [loopTime, false]));  // resizing clears the canvas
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
        <span class="stage"><span class="number" aria-hidden="true">{index + 1}</span>{stage.name}</span>
        <span class="detail">{stage.detail}</span>
      </li>
    {/each}
  </ol>
</div>

<style>
  .pipeline { position: relative; height: 440px; }
  .picture, canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
  canvas { mask-image: radial-gradient(ellipse at center, black 68%, transparent 90%); }  /* soft edges */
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
  .number { color: var(--stage-color); font-weight: 700; text-shadow: 0 0 8px var(--stage-color); }
  .detail { display: none; }
  /* Without WebGL2: the six stages as a numbered list, each with its line, the labels in one column */
  .row .picture { display: none; }
  .row .stages {
    position: absolute;
    inset: 0;
    display: grid;
    grid-template-columns: max-content max-content;
    align-content: center;
    justify-content: center;
    gap: 10px 12px;
  }
  .row .stages li {
    position: static;
    opacity: 1;
    display: grid;
    grid-template-columns: subgrid;  /* every step's line starts in the same column */
    grid-column: span 2;
    align-items: center;
  }
  .row .stage { font-size: 12px; }
  .row .detail { display: block; font-size: 13px; color: var(--text-secondary); }
  @media (max-width: 600px) {
    .pipeline { height: 260px; }
    .stage { padding: 4px 9px; }
  }
</style>
