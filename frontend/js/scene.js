import * as THREE from '../vendor/three.module.min.js';

const AMBER = 0xffb454, CYAN = 0x66d9ff, CORAL = 0xff7383, BASE = 0x8796e8;
const NODES = {
  queued:    { name: 'Input guardrail', at: [-13, 0, 3],  info: 'Your topic is checked by Bedrock Guardrails before it is queued.' },
  recall:    { name: 'Memory',          at: [-7, -4.5, 1], info: 'Looks for a cached or recent report on the same topic.' },
  search:    { name: 'Research',        at: [-7.5, 1, -1], info: 'Lists key facts from the model\u2019s own knowledge. It does not browse the web.' },
  summarize: { name: 'Summarize',       at: [-2.5, -0.5, -3], info: 'Condenses the findings into structured points.' },
  write:     { name: 'Write',           at: [3, 1.5, -2.5], info: 'Drafts the report, and revises it if the critic rejects it.' },
  verify:    { name: 'Verify',          at: [8, -0.5, -0.5], info: 'A critic checks consistency and logic.' },
  guard:     { name: 'Output guardrail', at: [13, 0, 3],  info: 'The finished report is safety-checked.' },
};
const PATH = [['queued', 'recall'], ['recall', 'search'], ['search', 'summarize'], ['summarize', 'write'], ['write', 'verify'], ['verify', 'guard']];

function shape(key) {
  if (key === 'queued' || key === 'guard') return new THREE.TorusGeometry(1.5, 0.12, 12, 64);
  if (key === 'recall') return new THREE.CylinderGeometry(1, 1, 1.1, 24, 3);
  if (key === 'search') return new THREE.IcosahedronGeometry(1.25, 1);
  if (key === 'summarize') return new THREE.ConeGeometry(1.2, 1.9, 6);
  if (key === 'write') return new THREE.TorusKnotGeometry(0.8, 0.27, 100, 12);
  return new THREE.OctahedronGeometry(1.35);
}

export function createScene(canvas, labelRoot, info) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x0c1540, 0.012);
  const camera = new THREE.PerspectiveCamera(46, 1, 0.1, 300);
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

  scene.add(new THREE.HemisphereLight(0xcfd8ff, 0x10163a, 1.6));
  const sun = new THREE.DirectionalLight(0xffffff, 1.8);
  sun.position.set(5, 10, 8);
  const spot = new THREE.PointLight(AMBER, 0, 18, 1.4);
  scene.add(sun, spot);

  const nodes = {};
  for (const [key, def] of Object.entries(NODES)) {
    const geometry = shape(key);
    const group = new THREE.Group();
    group.position.set(...def.at);
    const core = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({
      color: BASE, metalness: 0.35, roughness: 0.25, transparent: true, opacity: 0.75, flatShading: true,
    }));
    const wire = new THREE.LineSegments(new THREE.EdgesGeometry(geometry, 25),
      new THREE.LineBasicMaterial({ color: BASE, transparent: true, opacity: 0.8 }));
    core.add(wire);
    group.add(core);
    if (key === 'queued' || key === 'guard') core.rotation.y = Math.PI / 2.6;
    core.userData.key = key;
    scene.add(group);

    const label = document.createElement('button');
    label.type = 'button';
    label.className = 'label';
    label.textContent = def.name;
    label.addEventListener('click', () => focus(key));
    labelRoot.append(label);
    nodes[key] = { group, core, wire, label, glow: 0 };
  }

  function link(from, to, lift, color, count) {
    const a = new THREE.Vector3(...NODES[from].at), b = new THREE.Vector3(...NODES[to].at);
    const mid = a.clone().lerp(b, 0.5).add(new THREE.Vector3(0, lift, 0));
    const curve = new THREE.QuadraticBezierCurve3(a, mid, b);
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(curve.getPoints(50)),
      new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.3 }));
    const positions = new Float32Array(count * 3);
    const geometry = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(positions, 3));
    const dots = new THREE.Points(geometry, new THREE.PointsMaterial({
      color, size: 0.22, transparent: true, opacity: 0.5, depthWrite: false, blending: THREE.AdditiveBlending,
    }));
    dots.frustumCulled = false;
    scene.add(line, dots);
    return { from, to, curve, line, dots, positions, count, phase: 0 };
  }
  const links = PATH.map(([a, b]) => link(a, b, 1.5, CYAN, 26));
  const retry = link('verify', 'write', 5, CORAL, 26);
  retry.line.material.opacity = 0.08;
  retry.dots.visible = false;

  function cloud(count, spread, size, opacity) {
    const data = new Float32Array(count * 3).map(() => (Math.random() - 0.5) * spread);
    const geometry = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(data, 3));
    const points = new THREE.Points(geometry, new THREE.PointsMaterial({ color: 0xbfc9ff, size, transparent: true, opacity }));
    scene.add(points);
    return points;
  }
  const stars = cloud(1400, 160, 0.18, 0.55);
  const floor = new THREE.GridHelper(90, 45, 0x3d52b0, 0x24347c);
  floor.position.y = -8;
  floor.material.transparent = true;
  floor.material.opacity = 0.45;
  scene.add(floor);

  let active = null, focused = null, retrying = false;
  const view = { yaw: 0, pitch: 0.22, zoom: 1 };
  const target = new THREE.Vector3();
  let width = 1, height = 1, fit = 30;

  function resize() {
    width = canvas.clientWidth; height = canvas.clientHeight;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    // On wide screens, centre the scene in the space beside the console.
    const panel = width > 860 ? 356 : 0;
    camera.setViewOffset(width, height, -panel / 2, 0, width, height);
    const usable = (width - panel) / height;
    fit = Math.max(22, 17 / (Math.tan(THREE.MathUtils.degToRad(23)) * usable));
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  function focus(key) {
    focused = key;
    info.hidden = !key;
    if (key) info.textContent = NODES[key].info;
  }

  let drag = null;
  canvas.addEventListener('pointerdown', (e) => {
    drag = { x: e.clientX, y: e.clientY, moved: 0 };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('pointermove', (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    view.yaw -= dx * 0.005;
    view.pitch = THREE.MathUtils.clamp(view.pitch + dy * 0.004, -0.15, 1.1);
    drag = { x: e.clientX, y: e.clientY, moved: drag.moved + Math.abs(dx) + Math.abs(dy) };
  });
  const ray = new THREE.Raycaster();
  canvas.addEventListener('pointerup', (e) => {
    if (drag && drag.moved < 6) {
      const box = canvas.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - box.left) / width) * 2 - 1, -((e.clientY - box.top) / height) * 2 + 1), camera);
      const hit = ray.intersectObjects(Object.values(nodes).map((n) => n.core), false)[0];
      focus(hit ? hit.object.userData.key : null);
    }
    drag = null;
  });
  canvas.addEventListener('pointercancel', () => { drag = null; });
  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    view.zoom = THREE.MathUtils.clamp(view.zoom * (1 + e.deltaY * 0.001), 0.45, 1.8);
  }, { passive: false });

  const clock = new THREE.Clock();
  const projected = new THREE.Vector3();
  const wanted = new THREE.Vector3();
  renderer.setAnimationLoop(() => {
    const dt = Math.min(clock.getDelta(), 0.05);
    const t = calm ? 0 : clock.elapsedTime;
    const ease = calm ? 1 : 1 - Math.exp(-dt * 3);
    const key = focused || active;

    wanted.set(0, -0.6, 0);
    if (key) wanted.lerp(nodes[key].group.position, focused ? 0.9 : 0.5);
    target.lerp(wanted, ease);
    const distance = fit * view.zoom * (focused ? 0.55 : active ? 0.85 : 1);
    const yaw = view.yaw + Math.sin(t * 0.15) * 0.06;
    wanted.set(Math.sin(yaw) * Math.cos(view.pitch), Math.sin(view.pitch), Math.cos(yaw) * Math.cos(view.pitch))
      .multiplyScalar(distance).add(target);
    camera.position.lerp(wanted, ease);
    camera.lookAt(target);
    camera.updateMatrixWorld();

    let i = 0;
    for (const [name, node] of Object.entries(nodes)) {
      const on = name === active;
      node.glow += ((on ? 1 : 0) - node.glow) * ease;
      const color = on ? AMBER : BASE;
      node.core.material.color.setHex(color);
      node.core.material.emissive.setHex(AMBER).multiplyScalar(node.glow * 0.45);
      node.wire.material.color.setHex(color);
      node.core.scale.setScalar(1 + node.glow * (0.28 + Math.sin(t * 4) * 0.05));
      if (name !== 'queued' && name !== 'guard' && !calm) node.core.rotation.y += dt * (0.25 + node.glow * 1.6);
      node.group.position.y = NODES[name].at[1] + Math.sin(t * 0.9 + i++) * 0.18;

      projected.copy(node.group.position);
      projected.y -= 2.1;
      projected.project(camera);
      node.label.hidden = projected.z > 1;
      node.label.style.transform = `translate(-50%, -50%) translate(${(projected.x + 1) * width / 2}px, ${(1 - projected.y) * height / 2}px)`;
      node.label.classList.toggle('active', on);
    }
    spot.intensity = active ? 30 : 0;
    if (active) spot.position.copy(nodes[active].group.position).add(new THREE.Vector3(0, 2, 2));

    retry.dots.visible = retrying;
    retry.line.material.opacity = retrying ? 0.8 : 0.08;
    for (const l of [...links, retry]) {
      const live = l === retry ? retrying : l.to === active;
      l.phase += calm ? 0 : dt * (live ? 0.45 : 0.07);
      l.dots.material.opacity = live ? 1 : 0.35;
      for (let k = 0; k < l.count; k++) {
        l.curve.getPoint((k / l.count + l.phase) % 1, projected);
        projected.toArray(l.positions, k * 3);
      }
      l.dots.geometry.attributes.position.needsUpdate = true;
    }
    stars.rotation.y = t * 0.008;
    renderer.render(scene, camera);
  });

  return {
    setStage(stage, draft = 1) {
      active = NODES[stage] ? stage : null;
      retrying = stage === 'write' && draft > 1;
      if (active) focus(null);
    },
    reset() { view.yaw = 0; view.pitch = 0.22; view.zoom = 1; focus(null); },
  };
}
