// The three.js scene behind the hero's picture of how FormalLabs works, left to right, looping every LOOP_SECONDS:
//   0.0 s   Code             three code tiles drift in from the left, beside the lattice's empty slots, outlined
//   2.4 s   Verification IR  they fly into a glowing prism; the camera then moves in on the prism and the lattice
//   3.6 s   Proofs           nine cubes, one per proof obligation, come out to the lattice and turn green one after
//                            another; the one whose proof fails turns a dim, pulsing red with red edges
//   6.5 s   Agent            that cube lifts out, a dashed line back to its slot; an agent orb, a ring turning
//                            round it, flies to it and swings to its front
//   8.7 s   Sanitizer        a red flash, and the cube glows red: the sanitizer confirms the bug
//   10.0 s  Patch            a patch slots onto the cube and it turns green, the orb back at its left
//   11.4 s                   it drops back into its slot with a green flash: every cube is green
//   12.9 s                   the lattice shrinks away, the camera moves back out, and the loop starts again
// buildScene(canvas) draws into the canvas and returns draw(time, summary), resize(width, height), project(points)
// and dispose(). Every object's state, and the camera's, is a function of the time in the loop alone, so any moment
// can be drawn directly. The scene is the same at every width: three code tiles and a 3 by 3 lattice, one cube deep.
// NOTE. draw(PATCH_MOMENT, true) is the summary still for reduced motion, framed as at the start: the code tiles stay
//       in place, the patched cube is green with a faint red glow behind it for the sanitizer and a dashed line back
//       to its slot, and the orb is where it hovers in the Agent stage, so every stage shows in one frame.
// NOTE. The canvas is transparent over the page's black, so HeroPipeline.svelte can draw the still's path behind it.
// NOTE. The labels' anchors and times are HeroPipeline.svelte's stages; they follow this timeline and layout.
// Imported by HeroPipeline.svelte only after the first contentful paint, so three.js is not in the first bundle.
import {
  AdditiveBlending, AmbientLight, BoxGeometry, BufferGeometry, CanvasTexture, Color, CylinderGeometry, DirectionalLight,
  DoubleSide, EdgesGeometry, Line, LineBasicMaterial, LineDashedMaterial, LineSegments, Mesh, MeshBasicMaterial,
  MeshStandardMaterial, PerspectiveCamera, PointLight, QuadraticBezierCurve3, RingGeometry, SRGBColorSpace, Scene,
  SphereGeometry, Sprite, SpriteMaterial, Vector3, WebGLRenderer
} from 'three';

export const LOOP_SECONDS = 14;
export const PATCH_MOMENT = 11.0;  // the patch on the cube and the orb beside it: the summary still's moment

const unit = (value) => Math.min(1, Math.max(0, value));
// How far time is through [start, end], eased: 0 before, 1 after
export const phase = (time, start, end) => {
  const linear = unit((time - start) / (end - start));
  return linear * linear * (3 - 2 * linear);
};
// 0 at start and end, 1 halfway
const pulse = (time, start, end) => Math.sin(Math.PI * unit((time - start) / (end - start)));

// A canvas drawn once and used as a texture
function paintTexture(width, height, paint) {
  const surface = document.createElement('canvas');
  surface.width = width;
  surface.height = height;
  paint(surface.getContext('2d'));
  const texture = new CanvasTexture(surface);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}
const outline = (geometry, color) => new LineSegments(new EdgesGeometry(geometry), new LineBasicMaterial({ color }));

export function buildScene(canvas) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor('#000000', 0);  // transparent over the page's own black
  const scene = new Scene();
  const camera = new PerspectiveCamera(30, 1, 0.1, 100);
  const sun = new DirectionalLight('#ffffff', 1.6), flashLight = new PointLight('#f43f5e', 0, 6);
  sun.position.set(3, 6, 5);
  scene.add(new AmbientLight('#ffffff', 0.6), sun, flashLight);
  const pendingColor = new Color('#3f3f46'), provedColor = new Color('#10b981'), unprovenColor = new Color('#f43f5e');
  const unconfirmedFailureColor = new Color('#3a0d16');  // a failed proof the sanitizer has not confirmed yet
  const whiteColor = new Color('#ffffff');

  // A soft round glow, added to whatever is behind it
  const glowTexture = paintTexture(64, 64, (context) => {
    const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32);
    gradient.addColorStop(0, 'rgba(255,255,255,1)');
    gradient.addColorStop(0.35, 'rgba(255,255,255,0.3)');
    gradient.addColorStop(1, 'rgba(255,255,255,0)');
    context.fillStyle = gradient;
    context.fillRect(0, 0, 64, 64);
  });
  const glow = (color) => {
    const sprite = new Sprite(new SpriteMaterial({ map: glowTexture, color, blending: AdditiveBlending,
      depthWrite: false }));
    scene.add(sprite);
    return sprite;
  };

  // Code: tiles whose face is indented lines of colored bars, as code looks from afar
  const codeTexture = paintTexture(160, 100, (context) => {
    context.fillStyle = '#0b0b10';
    context.fillRect(0, 0, 160, 100);
    context.strokeStyle = '#38bdf8';
    context.lineWidth = 4;
    context.strokeRect(2, 2, 156, 96);
    [[0, 60, '#a855f7'], [1, 84, '#e4e4e7'], [2, 56, '#38bdf8'], [1, 72, '#10b981'], [0, 24, '#a855f7']]
      .forEach(([indent, width, color], line) => {
        context.fillStyle = color;
        context.fillRect(16 + indent * 16, 16 + line * 15, width, 7);
      });
  });
  const tileGeometry = new BoxGeometry(1.1, 0.69, 0.04);
  const tileCount = 3;
  const tiles = [];
  for (let index = 0; index < tileCount; index++) {
    const tile = new Mesh(tileGeometry, new MeshBasicMaterial({ map: codeTexture, transparent: true }));
    tile.rotation.y = 0.35;
    tile.userData.rest = new Vector3(-3.3 + (index % 2) * 0.3, ((tileCount - 1) / 2 - index) * 0.62 + 0.1, 0);
    tiles.push(tile);
    scene.add(tile);
  }

  // Verification IR: a translucent triangular prism with bright edges and a glow inside
  const prismCenter = new Vector3(-1.2, 0, 0);
  const prismGeometry = new CylinderGeometry(0.8, 0.8, 1.8, 3);
  const prism = new Mesh(prismGeometry, new MeshStandardMaterial({ color: '#a855f7', emissive: '#6d28d9',
    transparent: true, opacity: 0.3, roughness: 0.2, side: DoubleSide, depthWrite: false }));
  prism.add(outline(prismGeometry, '#c4b5fd'));
  prism.position.copy(prismCenter);
  scene.add(prism);
  const prismGlow = glow('#8b5cf6');
  prismGlow.position.copy(prismCenter);

  // Proofs: a 3 by 3 wall of cubes, numbered column by column, bottom to top, in the order they are proved
  const cubeGeometry = new BoxGeometry(0.46, 0.46, 0.46);
  const cubes = [];
  for (let column = 0; column < 3; column++) for (let row = 0; row < 3; row++) {
    const cube = new Mesh(cubeGeometry, new MeshStandardMaterial({ color: '#101016', roughness: 0.4,
      metalness: 0.3 }));
    cube.add(outline(cubeGeometry));
    cube.userData.slot = new Vector3(2.2 + (column - 1) * 0.8, (row - 1) * 0.8 - 0.1, 0);
    cubes.push(cube);
    scene.add(cube);
    // Each slot is outlined, dimly, while its cube is away
    const slotOutline = outline(cubeGeometry, '#71717a');
    slotOutline.material.transparent = true;
    slotOutline.position.copy(cube.userData.slot);
    cube.userData.slotOutline = slotOutline;
    scene.add(slotOutline);
  }
  // The left column's top cube: decided third, so the failure shows early, with room for labels on its right
  const failingIndex = 2;
  const failing = cubes[failingIndex];
  const failingCubeEdge = outline(cubeGeometry, '#f43f5e');  // a second red edge just outside the first, a thicker line
  failingCubeEdge.scale.setScalar(1.07);
  failing.add(failingCubeEdge);
  // A dashed line from the slot's top up to the lifted cube, one unit long before it is scaled to the gap
  const liftedCubeTether = new Line(new BufferGeometry().setFromPoints([new Vector3(0, 0, 0), new Vector3(0, 1, 0)]),
    new LineDashedMaterial({ color: '#a1a1aa', dashSize: 0.07, gapSize: 0.06, transparent: true }));
  liftedCubeTether.computeLineDistances();
  liftedCubeTether.position.copy(failing.userData.slot).add(new Vector3(0, 0.23, 0));
  scene.add(liftedCubeTether);

  // Agent: a bright orb with a lavender glow, its own color, and a ring that turns round it as it scans
  const orb = new Mesh(new SphereGeometry(0.12, 24, 16), new MeshBasicMaterial({ color: '#ede9fe' }));
  const agentScanRing = new Mesh(new RingGeometry(0.19, 0.21, 40), new MeshBasicMaterial({ color: '#c4b5fd',
    side: DoubleSide, transparent: true, opacity: 0.8 }));
  orb.add(agentScanRing);
  scene.add(orb);
  const orbGlow = glow('#c4b5fd');
  const liftAt = (time) => 1.5 * (phase(time, 6.5, 7.2) - phase(time, 11.4, 12.1));
  const approach = new QuadraticBezierCurve3(new Vector3(-1.0, 3.7, 0.6), new Vector3(0.0, 3.4, 1.2),
    failing.userData.slot.clone().add(new Vector3(-0.8, 1.5, 0)));
  // From the cube's left, where the approach ends, round to its front-left (the camera's side) for the sanitizer's
  // flash and back to its left while the patch goes on, clear of the patch and of the labels above and right of it
  const orbitAt = (time) => {
    const angle = Math.PI - 1.2 * Math.sin(Math.PI * phase(time, 7.8, 10.6));  // eased, so it starts and stops gently
    return failing.userData.slot.clone()
      .add(new Vector3(0.8 * Math.cos(angle), liftAt(time) + 0.4 * Math.sin(angle), 0.8 * Math.sin(angle)));
  };
  const exit = new Vector3(0.9, 4.3, 0.6);  // straight up, between the agent's label and the sanitizer's
  const orbAt = (time) => time < 7.8 ? approach.getPoint(phase(time, 6.8, 7.8))
    : time < 11.1 ? orbitAt(time) : orbitAt(11.1).lerp(exit, phase(time, 11.1, 11.8));

  // Sanitizer: a red flash and a red light on the cube; the same glow flashes green when the cube is back in its slot
  const flash = glow('#f43f5e');

  // Patch: a green plate that slots onto the cube's top
  const patchGeometry = new BoxGeometry(0.56, 0.07, 0.56);
  const patch = new Mesh(patchGeometry, new MeshStandardMaterial({ color: '#064e3b', emissive: '#10b981',
    emissiveIntensity: 0.9, transparent: true }));
  patch.add(outline(patchGeometry, '#6ee7b7'));
  scene.add(patch);

  // The camera frames the whole pipeline while the code is in view, then moves in on the prism and the lattice.
  // Each framing is a target and the half-width and half-height to fit around it, in scene units.
  const wideFraming = { target: new Vector3(-0.15, 0.75, 0), halfWidth: 3.85, halfHeight: 2.55 };
  const closeFraming = { target: new Vector3(0.6, 0.8, 0), halfWidth: 2.75, halfHeight: 2.7 };
  const viewDirection = new Vector3(0.2, 0.35, 1).normalize(), cameraTarget = new Vector3();
  function frameCamera(closeFrameProgress) {
    const halfView = Math.tan((camera.fov * Math.PI) / 360);
    const halfWidth = wideFraming.halfWidth + (closeFraming.halfWidth - wideFraming.halfWidth) * closeFrameProgress;
    const halfHeight = wideFraming.halfHeight + (closeFraming.halfHeight - wideFraming.halfHeight) * closeFrameProgress;
    const distance = Math.max(halfWidth / (halfView * camera.aspect), halfHeight / halfView);  // the tighter fit
    cameraTarget.lerpVectors(wideFraming.target, closeFraming.target, closeFrameProgress);
    camera.position.copy(cameraTarget).addScaledVector(viewDirection, distance);
    camera.lookAt(cameraTarget);
    camera.updateMatrixWorld();
  }

  function draw(time, summary = false) {
    // In after the code is absorbed, out again as the lattice shrinks away; the summary keeps the wide framing
    frameCamera(summary ? 0 : phase(time, 3.0, 4.0) * (1 - phase(time, 12.9, 13.7)));
    const lift = liftAt(time);
    // Code: each tile drifts in from the left, waits, then flies into the prism and shrinks away (the summary waits)
    tiles.forEach((tile, index) => {
      const arrive = phase(time, index * 0.35, 1.1 + index * 0.35);
      const absorb = summary ? 0 : phase(time, 2.4 + index * 0.25, 3.2 + index * 0.25);
      tile.position.copy(tile.userData.rest)
        .add(new Vector3(-2.2 * (1 - arrive), 0.05 * Math.sin(2 * time + index), 0)).lerp(prismCenter, absorb);
      tile.scale.setScalar(1 - 0.85 * absorb);
      tile.material.opacity = arrive * (1 - absorb);
      tile.visible = arrive > 0 && absorb < 1;
    });
    // Verification IR: the prism turns a third of a turn per loop and glows as code goes in and cubes come out
    const intake = pulse(time, 2.4, 4.0) + 0.8 * pulse(time, 3.5, 5.3);
    prism.rotation.y = (time / LOOP_SECONDS) * (2 * Math.PI / 3);
    prism.material.emissiveIntensity = 0.4 + 0.9 * intake;
    prismGlow.material.opacity = 0.3 + 0.5 * intake;
    prismGlow.scale.setScalar(2.6 + 0.8 * intake);
    // Proofs: each cube flies out of the prism to its slot, then turns green in turn; the failing one turns dim red
    let failingDecided = 0;
    cubes.forEach((cube, index) => {
      const emerge = phase(time, 3.6 + index * 1.2 / cubes.length, 4.2 + index * 1.2 / cubes.length);
      const vanish = phase(time, 12.9 + index * 0.03, 13.4 + index * 0.03);
      const decided = phase(time, 4.6 + index * 1.5 / cubes.length, 4.9 + index * 1.5 / cubes.length);
      const proves = index === failingIndex ? 0 : decided;
      if (index === failingIndex) failingDecided = decided;
      cube.position.copy(prismCenter).lerp(cube.userData.slot, emerge);
      cube.scale.setScalar(Math.max(0.001, (0.3 + 0.7 * emerge) * (1 - vanish)));
      cube.visible = emerge > 0 && vanish < 1;
      cube.material.emissive.lerpColors(pendingColor, provedColor, proves);
      cube.material.emissiveIntensity = 0.3 + 0.5 * proves + 0.6 * pulse(time, 12.1, 12.8);
      // Its slot's outline shows while the cube is away: before it comes, while it is lifted, after it vanishes
      const away = Math.max(1 - emerge, vanish, index === failingIndex ? lift / 1.5 : 0);
      cube.userData.slotOutline.material.opacity = 0.6 * away;
      cube.userData.slotOutline.visible = away > 0;
    });
    // The failing cube: dim red and pulsing slowly once its proof fails, red when the sanitizer confirms the bug, green
    // once patched (the summary shows it patched)
    const confirmed = phase(time, 8.7, 9.1), fixed = summary ? 1 : phase(time, 10.7, 11.1);
    const unconfirmedFailureProgress = failingDecided * (1 - confirmed);
    failing.position.y += lift;
    failing.rotation.y = 0.6 * lift * Math.sin(1.5 * time);
    failing.material.emissive.lerp(unconfirmedFailureColor, failingDecided).lerp(unprovenColor, confirmed)
      .lerp(provedColor, fixed);
    failing.material.emissiveIntensity += unconfirmedFailureProgress
      * (0.45 + 0.3 * (1 - Math.cos(2 * Math.PI * time / 1.6))) + 0.5 * confirmed + 0.9 * pulse(time, 8.7, 9.5);
    // Each cube's edges are its color, lighter; the failing cube's are red, and doubled, from its verdict until fixed
    cubes.forEach((cube) => cube.children[0].material.color.copy(cube.material.emissive).lerp(whiteColor, 0.45));
    failing.children[0].material.color.lerp(unprovenColor, failingDecided * (1 - fixed));
    failingCubeEdge.visible = failingDecided * (1 - fixed) > 0.5;
    // The dashed line spans the gap between the slot's top and the lifted cube's bottom
    liftedCubeTether.scale.y = Math.max(0.001, lift - 0.46);
    liftedCubeTether.material.opacity = 0.8 * unit(lift - 0.46);
    liftedCubeTether.visible = lift > 0.46;
    // The orb approaches, swings to the cube's front and back, and leaves; the summary shows it where it is in the
    // Agent stage
    const orbScale = phase(time, 6.8, 7.1) * (1 - phase(time, 11.5, 11.9));
    orb.position.copy(orbAt(summary ? 8.2 : time));
    orb.scale.setScalar(Math.max(0.001, orbScale));
    agentScanRing.rotation.set(1.2 + 0.4 * Math.sin(3 * time), 2 * time, 0);
    orbGlow.position.copy(orb.position);
    orbGlow.scale.setScalar(Math.max(0.001, 0.9 * orbScale));
    orb.visible = orbGlow.visible = orbScale > 0;
    // Sanitizer: the flash spreads from the cube and fades; back in its slot, a smaller green one. The summary keeps
    // a faint red glow behind the patched cube.
    const landingFlash = 0.7 * pulse(time, 12.0, 12.6);
    flash.material.color.copy(time < 11 || summary ? unprovenColor : provedColor);
    flash.position.copy(failing.position).add(new Vector3(0, 0, summary ? -0.35 : 0));
    flash.scale.setScalar(summary ? 2.6
      : time < 11 ? 1.2 + 2.6 * phase(time, 8.7, 9.9) : 1.0 + 1.4 * phase(time, 12.0, 12.6));
    flash.material.opacity = summary ? 0.5 : Math.max(pulse(time, 8.7, 9.9), landingFlash);
    flash.visible = flash.material.opacity > 0;
    flashLight.position.copy(failing.position);
    flashLight.intensity = summary ? 0 : 14 * pulse(time, 8.7, 9.5);
    // Patch: the plate comes down onto the cube, rides it back into the lattice and fades into it
    patch.position.copy(failing.position).add(new Vector3(0, 0.55 - 0.285 * phase(time, 10.1, 10.7), 0));
    patch.rotation.y = failing.rotation.y;
    patch.material.opacity = phase(time, 10.0, 10.3) * (1 - phase(time, 11.6, 12.1));
    patch.visible = patch.material.opacity > 0;
    renderer.render(scene, camera);
  }

  let canvasSize = [1, 1];
  function resize(width, height) {
    canvasSize = [width, height];
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  // Each scene point's place in the canvas, in pixels, as the last drawn frame's camera sees it
  const project = (scenePoints) => scenePoints.map((scenePoint) => {
    const normalizedPoint = new Vector3(...scenePoint).project(camera);
    return [((normalizedPoint.x + 1) / 2) * canvasSize[0], ((1 - normalizedPoint.y) / 2) * canvasSize[1]];
  });

  function dispose() {
    scene.traverse((object) => { object.geometry?.dispose(); object.material?.dispose(); });
    [glowTexture, codeTexture].forEach((texture) => texture.dispose());
    renderer.dispose();
  }
  return { draw, resize, project, dispose };
}
