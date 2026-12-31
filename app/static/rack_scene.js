// Light, camera and motion for the 3D rack, shared by the live page and the physics page (decisions.md D44).
import * as T from "./three-0.188.0.min.js";
import { build, loadAssets, PARTS, PLATE } from "./rack_model.js";

const SLOW = 0.25; // coolant is drawn at a quarter of its solved speed, so that the eye can follow it
const FAN_TURNS_PER_S = 1.1; // drawn speed at full fan; the model has no fan rpm
const LPM_TO_MS = 1 / 6e4 / (Math.PI * 0.0225 ** 2); // speed in the drawn pipe
const BACKGROUND = 0x0b1613, LAMP = 9;
const HEAT = [[10, 0x2f86ad], [30, 0x6fb6d0], [34, 0x8fc3cc], [38, 0xc2b08c], [42, 0xc98348], [55, 0xcb6c30], [75, 0xc95f26], [90, 0xc85a22], [92, 0xd0301c]];

export function heat(T_C, out = new T.Color()) {
  const k = HEAT.findIndex(([t]) => t >= T_C);
  if (k <= 0) return out.set(HEAT.at(k)[1]); // below the first colour, or above the last
  const [a, b] = [HEAT[k - 1], HEAT[k]];
  return out.set(a[1]).lerp(new T.Color(b[1]), (T_C - a[0]) / (b[0] - a[0]));
}

// A pose: what the camera looks at, from where (relative), how wide the subject is (aspect), and the state of
// the model: slide = tray out, explode = plate apart, clear = casings to glass, spread = exchanger apart,
// heat and air = the moving marks; light = the lamp's place (relative), lamp = its strength
const pose = (look, off, more = {}) => ({ look, off, wide: 1.6, slide: 0, explode: 0, clear: 0, spread: 0, heat: 0, air: 0, light: [-0.5, 1.25, 0.75], lamp: 1, ...more });
const near = (dx, dy, dz) => [PLATE[0] + dx, PLATE[1] + dy, PLATE[2] + dz];
export const POSES = {
  loop: pose([0.10, 0.52, 0], [-1.0, 1.05, 5.35], { wide: 1.83 }),
  loopTall: pose([-0.35, 0.62, 0.1], [-3.9, 1.75, 3.6], { wide: 1.2 }),
  iso: pose([-0.02, 0.45, 0], [-3.1, 2.7, 4.2], { wide: 1.7 }),
  rack: pose([PARTS.supply[0] + 0.40, 0.72, 0.15], [1.15, 0.5, 2.3], { wide: 1.0 }),
  tray: pose([PLATE[0] - 0.115, PLATE[1] - 0.02, PLATE[2] - 0.05], [0.42, 0.62, 0.78], { wide: 1.35, slide: 1 }),
  plate: pose(near(0, 0.041, 0), [0.135, 0.105, 0.235], { wide: 1.3, slide: 1, explode: 1, heat: 1 }),
  channels: pose(near(-0.0270, 0.0318, 0.018), [-0.0175, 0.0088, 0.0052], { wide: 1.5, slide: 1, explode: 1, light: [1.3, 0.68, -0.4], lamp: 0.45 }),
  fins: pose(near(0.002, 0.034, 0), [-0.075, 0.022, 0.085], { wide: 1.5, slide: 1, explode: 1, light: [-0.9, 0.6, 1.1] }),
  pump: pose([PARTS.chipPump[0] - 0.06, 0.2, 0.3], [0.62, 0.34, 1.05], { wide: 1.3, clear: 1 }),
  manifold: pose([PARTS.back[0] - 0.2, 0.72, 0.45], [0.75, 0.3, 1.35], { wide: 1.2, clear: 1 }),
  exchanger: pose([PARTS.exchanger[0] + 0.05, 0.235, 0.09], [-1.02, 0.3, 0.62], { wide: 1.3, clear: 1, spread: 1 }),
  cooler: pose([1.62, 0.78, 0], [-1.5, 1.05, 3.0], { wide: 1.4, air: 1 }),
  chiller: pose([0.12, 0.45, -0.1], [-0.75, 0.55, 2.1], { wide: 1.4 }),
};

const V = (a) => new T.Vector3(...a);
export function blend(a, b, t) {
  const from = V(a.off), to = V(b.off), d0 = from.length(), d1 = to.length(), d = d0 ** (1 - t) * d1 ** t;
  const w = Math.abs(d1 - d0) < 0.05 * d0 ? t : (d - d0) / (d1 - d0); // the aim closes in as fast as the distance does
  const mix = (x, y) => x + (y - x) * t, out = { ...b };
  out.look = V(a.look).lerp(V(b.look), w).toArray();
  out.off = from.normalize().lerp(to.normalize(), t).setLength(d).toArray();
  out.light = V(a.light).lerp(V(b.light), t).toArray();
  for (const k of ["wide", "slide", "explode", "clear", "spread", "heat", "air", "lamp"]) out[k] = mix(a[k], b[k]);
  return out;
}

function studio(renderer) { // a dark room with softboxes, which the metal reflects
  const room = new T.Scene(), size = 12;
  const dome = new T.Mesh(new T.SphereGeometry(size, 32, 16), new T.MeshBasicMaterial({ side: T.BackSide, vertexColors: true }));
  const y = dome.geometry.attributes.position, tint = new Float32Array(y.count * 3);
  for (let i = 0; i < y.count; i++) new T.Color(0x39433f).lerp(new T.Color(0xb9c4c0), Math.max(0, y.getY(i) / size) ** 0.8).multiplyScalar(y.getY(i) < 0 ? 0.35 : 1).toArray(tint, i * 3);
  dome.geometry.setAttribute("color", new T.BufferAttribute(tint, 3));
  room.add(dome);
  const panel = (w, h, at, light, color = 0xffffff) => {
    const m = new T.Mesh(new T.PlaneGeometry(w, h), new T.MeshBasicMaterial({ color: new T.Color(color).multiplyScalar(light), side: T.DoubleSide }));
    m.position.set(...at); m.lookAt(0, 0, 0); room.add(m);
  };
  panel(6, 1.6, [0, 7, 2], 7); panel(1, 6, [-7, 2.5, 3], 8, 0xffead2); panel(0.8, 6, [7, 2.5, 2], 6, 0xd9ecf5);
  panel(7, 1.4, [0, 4, -8], 5, 0xffe4c8); panel(4, 0.5, [1, 2, 8], 3);
  const gen = new T.PMREMGenerator(renderer), map = gen.fromScene(room, 0.015).texture;
  gen.dispose();
  return map;
}

export async function createScene(canvas, data, { drag = false, onFrame } = {}) {
  const assets = await loadAssets();
  const renderer = new T.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.toneMapping = T.NeutralToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFShadowMap;
  renderer.shadowMap.autoUpdate = false; // redrawn when the pose changes
  const scene = new T.Scene();
  scene.background = new T.Color(BACKGROUND);
  scene.environment = studio(renderer);
  scene.environmentIntensity = 0.85;
  const model = build(scene, assets, data.plate), { M } = model;
  Object.assign(M.floor, { envMap: scene.environment, envMapIntensity: 0.12 }); // no softbox glare on the floor
  Object.assign(M.channel, { envMap: scene.environment, envMapIntensity: 2.4 }); // the coolant sits in the fins' shade
  const key = new T.SpotLight(0xfff4e8, LAMP, 0, 0.7, 0.9, 0), rim = new T.DirectionalLight(0xcfe6ee, 1.6);
  key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.radius = 1.5;
  rim.position.set(2.5, 2.2, -4);
  scene.add(key, key.target, rim);
  const camera = new T.PerspectiveCamera(30, 1, 0.002, 30), still = matchMedia("(prefers-reduced-motion: reduce)");
  let controls = null, now = POSES.loop, shift = [0, 0], inside = false, ratio = Math.min(devicePixelRatio, 2), frame = 0, visible = true;
  if (drag) {
    controls = new T.OrbitControls(camera, canvas);
    Object.assign(controls, { enableDamping: true, enablePan: false, enableZoom: false, minPolarAngle: 0.4, maxPolarAngle: 1.5, rotateSpeed: 0.55 });
    canvas.style.touchAction = "pan-y"; // a vertical swipe still scrolls the page
  }

  function set(p) {
    now = p;
    const look = V(p.look), off = V(p.off).multiplyScalar(back(p)), reach = off.length() * 0.8;
    camera.position.copy(look).add(off);
    camera.lookAt(look);
    controls?.target.copy(look);
    model.slide(p.slide); model.explode(p.explode); model.spreadExchanger(p.spread); model.clear(inside || p.clear > 0.5);
    model.heat.mesh.visible = p.heat > 0.5; model.air.mesh.visible = p.air > 0.5;
    key.intensity = LAMP * p.lamp;
    key.target.position.copy(look);
    key.position.copy(look).add(V(p.light).multiplyScalar(reach));
    key.shadow.bias = -0.0003; key.shadow.normalBias = 0.0012 * Math.min(1, reach);
    Object.assign(key.shadow.camera, { near: reach * 0.25, far: reach * 6 });
    key.shadow.camera.updateProjectionMatrix();
    renderer.shadowMap.needsUpdate = true;
  }

  function update(d) {
    data = d;
    const paint = (m, T_C) => { heat(T_C, m.color); m.emissive.copy(m.color); };
    paint(M.tcsHot, d.T_tcs_ret); paint(M.tcsCold, d.T_tcs_sup); paint(M.fwsHot, d.T_fws_ret); paint(M.fwsCold, d.T_fws_sup);
    paint(M.bandHot, d.T_tcs_ret); paint(M.bandCold, d.T_tcs_sup); paint(M.chip, d.T_j_first);
    const along = model.water.geometry, y = along.attributes.position, tint = along.attributes.color;
    for (let i = 0; i < y.count; i++) heat(d.T_tcs_sup + (d.T_tcs_ret - d.T_tcs_sup) * (y.getX(i) / data.plate.L_m + 0.5)).toArray(tint.array, i * 3);
    tint.needsUpdate = true;
    for (const [n, g] of Object.entries(model.routes)) g.visible = Number(n) === d.gpus_in_series;
    renderer.shadowMap.needsUpdate = true;
  }

  const back = (p) => Math.max(1, p.wide / camera.aspect); // a narrow canvas needs more distance
  function pose() { // the present pose, from where the reader turned the camera
    return controls ? { ...now, off: camera.position.clone().sub(controls.target).divideScalar(back(now)).toArray() } : now;
  }

  let sized = false;
  function resize() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    const held = sized ? pose() : now;
    sized = true;
    renderer.setPixelRatio(ratio);
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    if (shift[0] || shift[1]) camera.setViewOffset(w, h, shift[0] * w, shift[1] * h, w, h);
    camera.updateProjectionMatrix();
    set(held);
  }
  const watch = new ResizeObserver(resize), seen = new IntersectionObserver(([e]) => { visible = e.isIntersecting; });
  watch.observe(canvas); seen.observe(canvas);

  const at = new T.Vector3();
  function place(part) { // a part's place on the canvas [px]
    at.set(...PARTS[part]).project(camera);
    return [(at.x + 1) / 2 * canvas.clientWidth, (1 - at.y) / 2 * canvas.clientHeight];
  }

  let last = performance.now(), slowFrames = 0;
  function draw(time) {
    frame = requestAnimationFrame(draw);
    const gap = (time - last) / 1000, dt = Math.min(0.05, gap); last = time;
    if (!visible || document.hidden) return;
    slowFrames = gap > 0.045 && gap < 0.5 ? slowFrames + 1 : Math.max(0, slowFrames - 1);
    if (slowFrames > 25 && ratio > 1) { ratio = Math.max(1, ratio * 0.75); slowFrames = 0; resize(); } // a slow GPU gets fewer pixels
    const step = still.matches ? 0 : dt;
    const slide = (m, lpm) => { m.map.offset.x -= lpm * LPM_TO_MS * SLOW * step / 0.5; };
    slide(M.fwsHot, data.V_fws_lpm); slide(M.fwsCold, data.V_fws_lpm); slide(M.tcsHot, data.V_tcs_lpm); slide(M.tcsCold, data.V_tcs_lpm);
    M.channel.map.offset.x -= data.V_tcs_lpm * 0.0012 * step;
    for (const f of model.fans) f.rotation.y -= data.s_fan * FAN_TURNS_PER_S * 2 * Math.PI * step;
    if (data.W_chiller_W > 0) model.chillerFan.rotation.y -= FAN_TURNS_PER_S * 2 * Math.PI * step;
    if (now.heat > 0.5) model.heat.move(0.22 * step, (t, c) => heat(data.T_j_first + (data.T_tcs_ret - data.T_j_first) * t, c));
    if (now.air > 0.5) model.air.move(0.5 * data.s_fan * step, (t, c) => heat(data.T_amb + (data.T_air_out - data.T_amb) * Math.min(1, 2 * t), c));
    model.air.mesh.visible = now.air > 0.5 && data.s_fan > 0;
    onFrame?.(dt);
    controls?.update();
    renderer.render(scene, camera);
  }
  update(data); resize();
  model.heat.move(0, (_, c) => heat(data.T_j_max, c)); model.air.move(0, (_, c) => heat(data.T_amb, c));
  frame = requestAnimationFrame(draw);
  return {
    set, update, place, pose, camera, renderer, controls, still: () => still.matches, aspect: () => camera.aspect,
    see(on) { inside = on; model.clear(on || now.clear > 0.5); renderer.shadowMap.needsUpdate = true; }, // casings to glass
    shift(x, y) { shift = [x, y]; if (!x && !y) camera.clearViewOffset(); resize(); },
    dispose() { cancelAnimationFrame(frame); watch.disconnect(); seen.disconnect(); controls?.dispose(); renderer.dispose(); renderer.forceContextLoss(); },
  };
}
