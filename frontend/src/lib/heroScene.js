// The three.js scene behind the hero's picture of how FormalLabs works, left to right, looping every LOOP_SECONDS:
//   0.2 s   Code             code tiles drift in from the left, beside the lattice's empty slots, outlined
//   2.4 s   Verification IR  they fly into a glowing prism
//   3.6 s   Proofs           cubes, one per proof obligation, come out to the lattice and turn green one after
//                            another; the one whose proof fails stays dark, with red edges
//   6.5 s   Agent            that cube lifts out; an agent orb flies to it and swings round its front
//   8.7 s   Sanitizer        a red flash, and the cube glows red: the sanitizer confirms the bug
//   10.0 s  Patch            a patch slots onto the cube; it turns green and drops back into the lattice
//   12.9 s                   the lattice shrinks away and the loop starts again
// buildScene(canvas, compact) draws into the canvas and returns draw(time, summary), resize(width, height, anchors)
// and dispose(). Every object's state is a function of the time in the loop alone, so any moment can be drawn directly.
// NOTE. draw(PATCH_MOMENT, true) is the summary still for reduced motion: the code tiles stay in place, the failing
//       cube stays red under its green patch, and the orb is where it circles in the Agent stage, so every stage shows
//       in one frame.
// NOTE. `compact` (a phone) draws fewer code tiles and a lattice one cube deep.
// NOTE. The labels' anchors and times are HeroPipeline.svelte's stages; they follow this timeline.
// Imported by HeroPipeline.svelte only after the first contentful paint, so three.js is not in the first bundle.
import {
  AdditiveBlending, AmbientLight, BoxGeometry, CanvasTexture, Color, CylinderGeometry, DirectionalLight, DoubleSide,
  EdgesGeometry, LineBasicMaterial, LineSegments, Mesh, MeshBasicMaterial, MeshStandardMaterial, PerspectiveCamera,
  PointLight, QuadraticBezierCurve3, SRGBColorSpace, Scene, SphereGeometry, Sprite, SpriteMaterial, Vector3, WebGLRenderer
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

export function buildScene(canvas, compact) {
  const renderer = new WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setClearColor('#000000');  // the page's own black
  const scene = new Scene();
  const camera = new PerspectiveCamera(30, 1, 0.1, 100);
  const sun = new DirectionalLight('#ffffff', 1.6), flashLight = new PointLight('#f43f5e', 0, 6);
  sun.position.set(3, 6, 5);
  scene.add(new AmbientLight('#ffffff', 0.6), sun, flashLight);
  const pending = new Color('#3f3f46'), proved = new Color('#10b981'), unproven = new Color('#f43f5e');
  const white = new Color('#ffffff');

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
  const tileCount = compact ? 3 : 4;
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

  // Proofs: a 3 by 3 wall of cubes, two deep (one when compact), numbered left to right in the order they are proved
  const cubeGeometry = new BoxGeometry(0.46, 0.46, 0.46);
  const depth = compact ? 1 : 2;
  const cubes = [];
  for (let column = 0; column < 3; column++) for (let row = 0; row < 3; row++) for (let layer = 0; layer < depth; layer++) {
    const cube = new Mesh(cubeGeometry, new MeshStandardMaterial({ color: '#101016', roughness: 0.4,
      metalness: 0.3 }));
    cube.add(outline(cubeGeometry));
    cube.userData.slot = new Vector3(2.2 + (column - 1) * 0.8, (row - 1) * 0.8 - 0.1, (layer - depth + 1) * 0.8);
    cubes.push(cube);
    scene.add(cube);
    if (layer === depth - 1) {  // the front face's slots are outlined, dimly, while their cubes are away
      const slotOutline = outline(cubeGeometry, '#71717a');
      slotOutline.material.transparent = true;
      slotOutline.position.copy(cube.userData.slot);
      cube.userData.slotOutline = slotOutline;
      scene.add(slotOutline);
    }
  }
  const failingIndex = (3 + 2) * depth + depth - 1;  // the middle column's top front cube
  const failing = cubes[failingIndex];

  // Agent: a bright orb with a lavender glow, its own color
  const orb = new Mesh(new SphereGeometry(0.12, 24, 16), new MeshBasicMaterial({ color: '#ede9fe' }));
  scene.add(orb);
  const orbGlow = glow('#c4b5fd');
  const liftAt = (time) => 1.5 * (phase(time, 6.5, 7.2) - phase(time, 11.4, 12.1));
  const approach = new QuadraticBezierCurve3(new Vector3(-2.4, 3.2, 0.6), new Vector3(0.4, 3.6, 1.6),
    failing.userData.slot.clone().add(new Vector3(-0.8, 1.5, 0)));
  // From the cube's left, where the approach ends, round its front (the camera's side) to its right, rising over it
  const orbitAt = (time) => {
    const angle = Math.PI - (time - 7.8) * 0.9;
    return failing.userData.slot.clone()
      .add(new Vector3(0.8 * Math.cos(angle), liftAt(time) + 0.4 * Math.sin(angle), 0.8 * Math.sin(angle)));
  };
  const exit = new Vector3(4.6, 3.4, 0.6);
  const orbAt = (time) => time < 7.8 ? approach.getPoint(phase(time, 6.8, 7.8))
    : time < 11.1 ? orbitAt(time) : orbitAt(11.1).lerp(exit, phase(time, 11.1, 11.8));

  // Sanitizer: a red flash and a red light on the cube
  const flash = glow('#f43f5e');

  // Patch: a green plate that slots onto the cube's top
  const patchGeometry = new BoxGeometry(0.56, 0.07, 0.56);
  const patch = new Mesh(patchGeometry, new MeshStandardMaterial({ color: '#064e3b', emissive: '#10b981',
    emissiveIntensity: 0.9, transparent: true }));
  patch.add(outline(patchGeometry, '#6ee7b7'));
  scene.add(patch);

  function draw(time, summary = false) {
    const lift = liftAt(time);
    // Code: each tile drifts in from the left, waits, then flies into the prism and shrinks away (the summary waits)
    tiles.forEach((tile, index) => {
      const arrive = phase(time, 0.2 + index * 0.35, 1.3 + index * 0.35);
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
    // Proofs: each cube flies out of the prism to its slot, then turns green in turn; the failing one stays dark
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
      cube.material.emissive.lerpColors(pending, proved, proves);
      cube.material.emissiveIntensity = 0.3 + 0.5 * proves + 0.6 * pulse(time, 12.1, 12.8);
      // Its slot's outline shows while the cube is away: before it comes, while it is lifted, after it vanishes
      const slotOutline = cube.userData.slotOutline;
      if (slotOutline) {
        const away = Math.max(1 - emerge, vanish, index === failingIndex ? lift / 1.5 : 0);
        slotOutline.material.opacity = 0.6 * away;
        slotOutline.visible = away > 0;
      }
    });
    // Agent: the failing cube lifts out and back; the sanitizer turns it red, the patch green (the summary keeps it red)
    const confirmed = phase(time, 8.7, 9.1), fixed = summary ? 0 : phase(time, 10.7, 11.1);
    failing.position.y += lift;
    failing.rotation.y = 0.6 * lift * Math.sin(1.5 * time);
    failing.material.emissive.lerp(unproven, confirmed).lerp(proved, fixed);
    failing.material.emissiveIntensity += 0.5 * confirmed + 0.9 * pulse(time, 8.7, 9.5);
    // Each cube's edges are its color, lighter; the failing cube's are red from its verdict until it is fixed
    cubes.forEach((cube) => cube.children[0].material.color.copy(cube.material.emissive).lerp(white, 0.45));
    failing.children[0].material.color.lerp(unproven, failingDecided * (1 - fixed));
    // The orb approaches, swings round the cube and leaves; the summary shows it where it is in the Agent stage
    const orbScale = phase(time, 6.8, 7.1) * (1 - phase(time, 11.5, 11.9));
    orb.position.copy(orbAt(summary ? 8.2 : time));
    orb.scale.setScalar(Math.max(0.001, orbScale));
    orbGlow.position.copy(orb.position);
    orbGlow.scale.setScalar(Math.max(0.001, 0.9 * orbScale));
    orb.visible = orbGlow.visible = orbScale > 0;
    // Sanitizer: the flash spreads from the cube and fades
    flash.position.copy(failing.position);
    flash.scale.setScalar(1.2 + 2.6 * phase(time, 8.7, 9.9));
    flash.material.opacity = pulse(time, 8.7, 9.9);
    flash.visible = flash.material.opacity > 0;
    flashLight.position.copy(failing.position);
    flashLight.intensity = 14 * pulse(time, 8.7, 9.5);
    // Patch: the plate comes down onto the cube, rides it back into the lattice and fades into it
    patch.position.copy(failing.position).add(new Vector3(0, 1.1 - 0.835 * phase(time, 10.1, 10.7), 0));
    patch.rotation.y = failing.rotation.y;
    patch.material.opacity = phase(time, 10.0, 10.3) * (1 - phase(time, 11.6, 12.1));
    patch.visible = patch.material.opacity > 0;
    renderer.render(scene, camera);
  }

  // Fits the scene's width (or its height, if that is tighter) into the canvas; returns each anchor's place in pixels
  // NOTE. The target is the middle of what is drawn: from the code tiles' left edge to the lattice's right, and from
  //       the labels under the prism to the one over the lifted cube.
  const target = new Vector3(-0.15, 0.75, 0), viewDirection = new Vector3(0.2, 0.35, 1).normalize();
  function resize(width, height, anchors) {
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    const halfView = Math.tan((camera.fov * Math.PI) / 360);
    const distance = Math.max(3.85 / (halfView * camera.aspect), 2.55 / halfView);  // half-width 3.85, half-height 2.55
    camera.position.copy(target).addScaledVector(viewDirection, distance);
    camera.lookAt(target);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    return anchors.map((anchor) => {
      const point = new Vector3(...anchor).project(camera);
      return [((point.x + 1) / 2) * width, ((1 - point.y) / 2) * height];
    });
  }

  function dispose() {
    scene.traverse((object) => { object.geometry?.dispose(); object.material?.dispose(); });
    [glowTexture, codeTexture].forEach((texture) => texture.dispose());
    renderer.dispose();
  }
  return { draw, resize, dispose };
}
