// The three.js scene behind the hero's picture of how FormalLabs works, left to right, looping every LOOP_SECONDS:
//   0.2 s   Code             code tiles drift in from the left
//   2.4 s   Verification IR  they fly into a glowing prism
//   3.9 s   Proofs           cubes, one per proof obligation, come out to a lattice and turn green one after another
//   7.4 s   Agent            one cube, red, lifts out; an agent orb flies to it and circles it
//   8.9 s   Sanitizer        a red flash on the cube: the sanitizer confirms the bug
//   9.9 s   Patch            a patch slots onto the cube; it turns green and drops back into the lattice
//   12.9 s                   the lattice shrinks away and the loop starts again
// buildScene(canvas, compact) draws into the canvas and returns draw(time), resize(width, height, anchors) and
// dispose(). Every object's state is a function of the time in the loop alone, so any moment can be drawn directly.
// NOTE. `compact` (a phone) draws fewer code tiles and a lattice one cube deep.
// NOTE. The labels' anchors and times are HeroPipeline.svelte's stages; they follow this timeline.
// Imported by HeroPipeline.svelte only after the first contentful paint, so three.js is not in the first bundle.
import {
  AdditiveBlending, AmbientLight, BoxGeometry, CanvasTexture, Color, CylinderGeometry, DirectionalLight, DoubleSide,
  EdgesGeometry, LineBasicMaterial, LineSegments, Mesh, MeshBasicMaterial, MeshStandardMaterial, PerspectiveCamera,
  PointLight, QuadraticBezierCurve3, SRGBColorSpace, Scene, SphereGeometry, Sprite, SpriteMaterial, Vector3, WebGLRenderer
} from 'three';

export const LOOP_SECONDS = 14;
export const PATCH_MOMENT = 11.0;  // the patch on the cube and the cube green: the still frame for reduced motion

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
  }
  const failingIndex = (3 + 2) * depth + depth - 1;  // the middle column's top front cube
  const failing = cubes[failingIndex];

  // Agent: a bright orb with a glow
  const orb = new Mesh(new SphereGeometry(0.12, 24, 16), new MeshBasicMaterial({ color: '#ede9fe' }));
  scene.add(orb);
  const orbGlow = glow('#a855f7');
  const liftAt = (time) => 1.5 * (phase(time, 7.4, 8.1) - phase(time, 11.2, 11.9));
  const approach = new QuadraticBezierCurve3(new Vector3(-2.4, 3.2, 0.6), new Vector3(0.4, 3.6, 1.6),
    failing.userData.slot.clone().add(new Vector3(-0.8, 1.5, 0)));
  const orbitAt = (time) => {
    const angle = Math.PI + (time - 8.7) * 2.8;  // starts on the cube's left, where the approach ends
    return failing.userData.slot.clone()
      .add(new Vector3(0.8 * Math.cos(angle), liftAt(time) + 0.25 * Math.sin(angle), 0.8 * Math.sin(angle)));
  };
  const exit = new Vector3(4.6, 3.4, 0.6);
  const orbAt = (time) => time < 8.7 ? approach.getPoint(phase(time, 7.7, 8.7))
    : time < 11.1 ? orbitAt(time) : orbitAt(11.1).lerp(exit, phase(time, 11.1, 11.8));

  // Sanitizer: a red flash and a red light on the cube
  const flash = glow('#f43f5e');

  // Patch: a green plate that slots onto the cube's top
  const patchGeometry = new BoxGeometry(0.56, 0.07, 0.56);
  const patch = new Mesh(patchGeometry, new MeshStandardMaterial({ color: '#064e3b', emissive: '#10b981',
    emissiveIntensity: 0.9, transparent: true }));
  patch.add(outline(patchGeometry, '#6ee7b7'));
  scene.add(patch);

  function draw(time) {
    // Code: each tile drifts in from the left, waits, then flies into the prism and shrinks away
    tiles.forEach((tile, index) => {
      const arrive = phase(time, 0.2 + index * 0.35, 1.3 + index * 0.35);
      const absorb = phase(time, 2.4 + index * 0.25, 3.2 + index * 0.25);
      tile.position.copy(tile.userData.rest)
        .add(new Vector3(-2.2 * (1 - arrive), 0.05 * Math.sin(2 * time + index), 0)).lerp(prismCenter, absorb);
      tile.scale.setScalar(1 - 0.85 * absorb);
      tile.material.opacity = arrive * (1 - absorb);
      tile.visible = arrive > 0 && absorb < 1;
    });
    // Verification IR: the prism turns a third of a turn per loop and glows as code goes in and cubes come out
    const intake = pulse(time, 2.4, 4.0) + 0.8 * pulse(time, 3.9, 5.6);
    prism.rotation.y = (time / LOOP_SECONDS) * (2 * Math.PI / 3);
    prism.material.emissiveIntensity = 0.4 + 0.9 * intake;
    prismGlow.material.opacity = 0.3 + 0.5 * intake;
    prismGlow.scale.setScalar(2.6 + 0.8 * intake);
    // Proofs: each cube flies out of the prism to its place, then turns green (the failing one red) in turn
    cubes.forEach((cube, index) => {
      const emerge = phase(time, 3.9 + index * 1.4 / cubes.length, 4.5 + index * 1.4 / cubes.length);
      const vanish = phase(time, 12.9 + index * 0.03, 13.4 + index * 0.03);
      const decided = phase(time, 5.3 + index * 1.8 / cubes.length, 5.6 + index * 1.8 / cubes.length);
      cube.position.copy(prismCenter).lerp(cube.userData.slot, emerge);
      cube.scale.setScalar(Math.max(0.001, (0.3 + 0.7 * emerge) * (1 - vanish)));
      cube.visible = emerge > 0 && vanish < 1;
      cube.material.emissive.lerpColors(pending, index === failingIndex ? unproven : proved, decided);
      cube.material.emissiveIntensity = 0.3 + 0.5 * decided + 0.6 * pulse(time, 12.0, 12.8);
    });
    // Agent: the failing cube lifts out and back; it flashes with the sanitizer and turns green with the patch
    const confirm = pulse(time, 8.9, 9.6);
    failing.position.y += liftAt(time);
    failing.rotation.y = 0.6 * liftAt(time) * Math.sin(1.5 * time);
    failing.material.emissive.lerp(proved, phase(time, 10.5, 10.9));
    failing.material.emissiveIntensity += 0.9 * confirm;
    // Each cube's edges are its color, lighter
    cubes.forEach((cube) => cube.children[0].material.color.copy(cube.material.emissive).lerp(white, 0.45));
    // The orb approaches, circles the cube and leaves
    const orbScale = phase(time, 7.7, 8.0) * (1 - phase(time, 11.5, 11.9));
    orb.position.copy(orbAt(time));
    orb.scale.setScalar(Math.max(0.001, orbScale));
    orbGlow.position.copy(orb.position);
    orbGlow.scale.setScalar(Math.max(0.001, 0.9 * orbScale));
    orb.visible = orbGlow.visible = orbScale > 0;
    // Sanitizer: the flash spreads from the cube and fades
    flash.position.copy(failing.position);
    flash.scale.setScalar(1.2 + 3.4 * phase(time, 8.9, 9.8));
    flash.material.opacity = pulse(time, 8.9, 9.8);
    flash.visible = flash.material.opacity > 0;
    flashLight.position.copy(failing.position);
    flashLight.intensity = 14 * confirm;
    // Patch: the plate comes down onto the cube, rides it back into the lattice and fades into it
    patch.position.copy(failing.position).add(new Vector3(0, 1.1 - 0.835 * phase(time, 9.9, 10.5), 0));
    patch.rotation.y = failing.rotation.y;
    patch.material.opacity = phase(time, 9.8, 10.1) * (1 - phase(time, 11.4, 11.9));
    patch.visible = patch.material.opacity > 0;
    renderer.render(scene, camera);
  }

  // Fits the scene's width (or its height, if that is tighter) into the canvas; returns each anchor's place in pixels
  const target = new Vector3(0, 0.6, 0), viewDirection = new Vector3(0.2, 0.35, 1).normalize();
  function resize(width, height, anchors) {
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    const halfView = Math.tan((camera.fov * Math.PI) / 360);
    const distance = Math.max(4.2 / (halfView * camera.aspect), 2.4 / halfView);  // half-width 4.2, half-height 2.4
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
