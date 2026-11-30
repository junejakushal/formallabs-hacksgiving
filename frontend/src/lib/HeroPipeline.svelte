<script>
  // The hero's picture of how FormalLabs works: code, Verification IR, proofs, agent, sanitizer, patch, as one looping
  // three.js scene (heroScene.js), with each stage's label as HTML over the canvas, lit while its stage plays.
  // NOTE. heroScene.js, and three.js with it, is imported once the page's first content is painted, and only when the
  // browser gives a WebGL2 context. The box keeps its height whatever is shown, so nothing on the page moves.
  // NOTE. Reduced motion draws the scene's summary once (the patch moment, with the code tiles still in place and the
  //       patched cube still lifted), every label lit and numbered, joined in order by a dotted path behind the scene;
  //       without WebGL2 the six stages show as a numbered list.
  // Each label sits beside its object (above, below, left or right of an anchor point in the scene) and follows the
  // camera. A label stays after its stage, its pill dimmed but its number at full strength; when the patched cube is
  // back in its slot, Proofs is lit again and the agent's three labels leave.
  // The loop runs only while the tab is visible and at least half of the box is on screen; time pauses rather than
  // skips, so a phone that scrolls the box into view sees the loop from its start.
  // The `heroTime` query parameter (seconds into the loop) holds the scene still at that moment, for screenshots.
  // Used by the hero in App.svelte.
  import { onMount } from 'svelte';

  // Each stage's label: a line for the list without WebGL2, its color, its anchor in the scene and the side of it the
  // label sits on, when it is lit (seconds into the loop), when it leaves (default LABEL_RESET_SECONDS), and when it
  // is lit again
  const STAGES = [
    { name: 'Code', detail: 'your C program', color: '#38bdf8', anchor: [-3.3, 1.1, 0], side: 'above',
      from: 0.0, to: 2.8, leaves: 2.8 },
    { name: 'Verification IR', detail: 'a checkable model of it', color: '#a855f7', anchor: [-1.2, -0.9, 0.6],
      side: 'below', from: 2.5, to: 4.2 },
    { name: 'Proofs', detail: 'proved, or unproven', color: '#10b981', anchor: [2.2, -1.13, 0.23], side: 'below',
      from: 4.0, to: 6.6, again: 12.0 },
    { name: 'Agent', detail: 'sent where a proof fails', color: '#ede9fe', anchor: [0.36, 2.28, 0.17], side: 'left',
      from: 6.6, to: 8.6, leaves: 11.9 },
    { name: 'Sanitizer', detail: 'confirms the bug', color: '#f43f5e', anchor: [1.4, 2.75, 0], side: 'above',
      from: 8.6, to: 10.1, leaves: 11.9 },
    { name: 'Patch', detail: 'a fix, then verified again', color: '#10b981', anchor: [1.76, 2.2, 0], side: 'right',
      from: 10.1, to: 11.9, leaves: 11.9 }
  ];
  const LABEL_RESET_SECONDS = 13.0;  // every label leaves as the lattice shrinks away
  const OFFSET_BY_SIDE = { above: [0, -1], below: [0, 1], left: [-1, 0], right: [1, 0] };
  const DESCRIPTION = 'How FormalLabs works, in six steps. 1, Code: tiles of source code drift in. 2, Verification IR: ' +
    'they pass into a glowing prism, the Verification IR. 3, Proofs: a lattice of cubes comes out, one per proof ' +
    'obligation, and they turn green one after another as they are proved; one turns a dim red, its proof failed. ' +
    '4, Agent: that cube lifts out, and an AI agent flies to it. 5, Sanitizer: a red flash, and the cube glows red: ' +
    'the sanitizer confirms the bug. 6, Patch: a patch slots onto the cube, it turns green and drops back into the ' +
    'lattice, now all green.';

  let host, canvas, trailLine;
  const labels = [];
  let mode = $state('loading');  // 'scene' once the first frame is drawn; 'row' without WebGL2

  onMount(() => {
    const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    const seek = new URLSearchParams(location.search).get('heroTime');
    let pipeline = null, scene = null, frameRequest = 0, lastFrame = 0, loopTime = 0, onScreen = false, stopped = false;
    let labelSizes = [];
    // The frame to hold, as [time, summary]: a seek holds the loop at that moment; reduced motion holds the summary
    const held = () => seek !== null && Number.isFinite(Number(seek)) ? [Number(seek) % pipeline.LOOP_SECONDS, false]
      : reducedMotion.matches ? [pipeline.PATCH_MOMENT, true] : null;

    // Draws one moment and places each label beside its anchor, inside the box. A label shows from its stage on and
    // is lit while its stage plays (`--lit`); the summary shows and lights every label and draws the path through them.
    function show(time, summary) {
      scene.draw(time, summary);
      const [containerWidth, containerHeight] = [host.clientWidth, host.clientHeight];
      const clampLabelCoordinate = (coordinate, halfExtent, containerExtent) =>
        Math.min(Math.max(coordinate, halfExtent + 4), containerExtent - halfExtent - 4);
      const labelCenters = scene.project(STAGES.map((stage) => stage.anchor)).map(([left, top], index) => {
        const [width, height] = labelSizes[index];
        const [horizontalDirection, verticalDirection] = OFFSET_BY_SIDE[STAGES[index].side];
        return [clampLabelCoordinate(left + horizontalDirection * (width / 2 + 6), width / 2, containerWidth),
          clampLabelCoordinate(top + verticalDirection * (height / 2 + 6), height / 2, containerHeight)];
      });
      STAGES.forEach((stage, index) => {
        const arrivalProgress = pipeline.phase(time, stage.from, stage.from + 0.35);
        const leaves = Math.min(stage.leaves ?? LABEL_RESET_SECONDS, LABEL_RESET_SECONDS);
        const shown = arrivalProgress * (1 - pipeline.phase(time, leaves, leaves + 0.5))
          * (1 - pipeline.phase(time, LABEL_RESET_SECONDS, LABEL_RESET_SECONDS + 0.6));
        const lit = arrivalProgress * (1 - pipeline.phase(time, stage.to, stage.to + 0.4))
          + (stage.again ? pipeline.phase(time, stage.again, stage.again + 0.35) : 0);
        labels[index].style.opacity = String(summary ? 1 : shown);
        labels[index].style.setProperty('--lit', String(summary ? 1 : lit));
        labels[index].style.transform =
          `translate(${labelCenters[index][0]}px, ${labelCenters[index][1]}px) translate(-50%, -50%)`;
      });
      trailLine.setAttribute('points',
        summary ? labelCenters.map((labelCenter) => labelCenter.join(',')).join(' ') : '');
    }
    function frame(now) {
      loopTime = (loopTime + Math.min(now - lastFrame, 100) / 1000) % pipeline.LOOP_SECONDS;  // a long gap is one frame
      lastFrame = now;
      show(loopTime, false);
      frameRequest = requestAnimationFrame(frame);
    }
    // Runs the loop only while the scene moves, the tab is visible and the box is on screen; else shows the still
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
      scene.resize(host.clientWidth, host.clientHeight);
      labelSizes = labels.map((label) => [label.offsetWidth, label.offsetHeight]);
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
        scene = pipeline.buildScene(canvas);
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
    const screenObserver = new IntersectionObserver(([entry]) => {
      onScreen = entry.intersectionRatio >= 0.5;
      update();
    }, { threshold: 0.5 });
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
  <svg class="trail" aria-hidden="true"><polyline bind:this={trailLine} /></svg>
  <div class="picture" role="img" aria-label={DESCRIPTION}><canvas bind:this={canvas}></canvas></div>
  <ol class="stages" aria-label="How FormalLabs works" aria-hidden={mode !== 'row'}>
    {#each STAGES as stage, index (stage.name)}
      <li bind:this={labels[index]} style="--stage-color: {stage.color}">
        <span class="stage"><span class="number" aria-hidden="true">{index + 1}</span><span class="name">{stage.name}</span></span>
        <span class="detail">{stage.detail}</span>
      </li>
    {/each}
  </ol>
</div>

<style>
  .pipeline { position: relative; height: 440px; }
  .picture, canvas, .trail { position: absolute; inset: 0; width: 100%; height: 100%; }
  canvas { mask-image: radial-gradient(ellipse at center, black 68%, transparent 90%); }  /* soft edges */
  /* The still's path from step 1 to step 6, faint and dotted, behind the scene and the labels */
  .trail { overflow: visible; }
  .trail polyline { fill: none; stroke: rgba(228, 228, 231, 0.4); stroke-width: 1.5; stroke-dasharray: 0.5 6;
    stroke-linecap: round; }
  .stages { list-style: none; }
  .stages li { position: absolute; left: 0; top: 0; opacity: 0; pointer-events: none; }
  /* --lit is 1 while the stage plays and 0 after it: the pill and the name dim, the number keeps its full color */
  .stage {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 5px 11px;
    border-radius: 9999px;
    background: rgba(10, 10, 14, calc(0.45 + 0.3 * var(--lit, 1)));
    border: 1px solid rgba(255, 255, 255, calc(0.04 + 0.06 * var(--lit, 1)));
    font-family: var(--font-mono);
    font-size: 11px;
    color: #d4d4d8;
    white-space: nowrap;
  }
  .name { opacity: calc(0.6 + 0.4 * var(--lit, 1)); }
  .number { color: var(--stage-color); font-weight: 700; text-shadow: 0 0 8px var(--stage-color); }
  .detail { display: none; }
  /* Without WebGL2: the six stages as a numbered list, each with its line, the labels in one column */
  .row .picture, .row .trail { display: none; }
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
