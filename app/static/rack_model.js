// The parts of the 3D scene (decisions.md D44). Units: metres; x right, y up, z to the front.
// Solid parts come from scripts/model3d (Blender and CAD). This file adds what follows the solver:
// coolant in every pipe and hose, the plates of the heat exchanger, and the marks for heat and air.
// Only parts of the physics model are drawn. The cold plate follows config/reference_rack.json; every
// other size is illustrative.
import * as T from "./three-0.188.0.min.js";

const TAU = Math.PI * 2;
// the same numbers as in scripts/model3d/build_equipment.py
const TRAYS = 18, PITCH = 0.0445, TRAY_Y = 0.44, OPEN_TRAY = 11, RACK_X = -1.78, SLIDE = 0.56;
const GPU = [[0.115, 0.23], [-0.115, 0.23], [-0.115, 0.09], [0.115, 0.09]], CPU = [[-0.115, -0.07], [0.115, -0.07]];
const ROWS = Array.from({ length: TRAYS }, (_, i) => TRAY_Y + (i + 0.5) * PITCH), CLOSED = ROWS.filter((_, i) => i !== OPEN_TRAY);
const PLATE_Y = -0.0081, PORT_X = 0.046, PORT_Y = PLATE_Y + 0.0155; // the plate on its board, and where its tubes end
const FOOT_PUMP = [0.1, 0.2, 0.36];
export const PLATE = [RACK_X + GPU[0][0], ROWS[OPEN_TRAY] + PLATE_Y, GPU[0][1] + SLIDE]; // the plate that comes apart
export const PARTS = { // where the readings point to
  chip: [PLATE[0], PLATE[1] + 0.01, PLATE[2]], supply: [RACK_X - 0.312, 1.0, 0.47], back: [RACK_X + 0.312, 0.72, 0.47],
  rack: [RACK_X, 1.29, 0.42], exchanger: [RACK_X - 0.14, 0.235, 0.27], chipPump: [RACK_X + 0.1, 0.3, 0.36],
  waterHot: [-0.95, 0.2, 0.62], waterCold: [0.66, 0.31, -0.38], waterPump: [-0.27, 0.44, 0.28],
  chiller: [0.28, 0.78, -0.19], fans: [1.32, 1.12, -0.05], coil: [1.72, 0.7, 0.4],
  // the plate's layers, where they are when it is apart
  die: [PLATE[0] + 0.008, PLATE[1] - 0.003, PLATE[2] + 0.014], lid: [PLATE[0] + 0.018, PLATE[1] + 0.011, PLATE[2] + 0.018],
  base: [PLATE[0] + 0.036, PLATE[1] + 0.034, PLATE[2] + 0.030], cover: [PLATE[0] - 0.012, PLATE[1] + 0.068, PLATE[2] + 0.02],
};

// --- surfaces ------------------------------------------------------------------------------------------

const count = (n) => [...Array(n).keys()];
const V = (x, y, z) => new T.Vector3(x, y, z);

function canvas(w, h, draw, repeat = [1, 1], color = false) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new T.CanvasTexture(c);
  t.wrapS = t.wrapT = T.RepeatWrapping;
  t.repeat.set(...repeat);
  t.anisotropy = 16;
  if (color) t.colorSpace = T.SRGBColorSpace;
  return t;
}

let seed = 7;
const random = () => ((seed = (seed * 16807) % 2147483647) / 2147483647); // the same marks on every visit

function speckle(g, w, h) { // powder coat
  const px = g.createImageData(w, h);
  for (let i = 0; i < px.data.length; i += 4) { px.data.fill(96 + random() * 64, i, i + 3); px.data[i + 3] = 255; }
  g.putImageData(px, 0, 0);
}

function brushed(g, w, h) {
  g.fillStyle = "#a0a0a0"; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 1500; i++) {
    g.fillStyle = `rgba(${random() > 0.5 ? "255,255,255" : "0,0,0"},${random() * 0.12})`;
    g.fillRect(random() * w - w / 3, random() * h, w * (0.3 + random()), 1);
  }
}

function hexHoles(g, w, h) {
  g.fillStyle = "#fff"; g.fillRect(0, 0, w, h);
  g.fillStyle = "#000";
  for (const [x, y] of [[0, 0], [w, 0], [0, h], [w, h], [w / 2, h / 2]]) {
    g.beginPath();
    for (const k of count(6)) g.lineTo(x + w * 0.44 * Math.sin(k * TAU / 6), y + w * 0.44 * Math.cos(k * TAU / 6));
    g.fill();
  }
}

function coil(g, w, h) { // aluminium fins with the tubes showing behind them
  const shade = g.createLinearGradient(0, 0, 0, h);
  shade.addColorStop(0, "#6b7371"); shade.addColorStop(0.32, "#7d8583"); shade.addColorStop(0.5, "#9aa09c"); shade.addColorStop(0.68, "#7d8583"); shade.addColorStop(1, "#6b7371");
  g.fillStyle = shade; g.fillRect(0, 0, w, h);
  g.fillStyle = "rgba(12,16,15,.62)";
  for (let x = 0; x < w; x += 8) g.fillRect(x, 0, 4, h);
}

function streaks(g, w, h) { // faint streaks that make the coolant's motion visible
  g.fillStyle = "#c4c4c4"; g.fillRect(0, 0, w, h);
  g.filter = "blur(2.5px)";
  for (let i = 0; i < 54; i++) {
    const v = random() > 0.45 ? 255 : 96, x = random() * w, y = random() * h, len = 16 + random() * 80, thick = 2 + random() * 5;
    g.fillStyle = `rgba(${v},${v},${v},${0.35 + random() * 0.5})`;
    for (const dx of [-w, 0, w]) g.fillRect(x + dx, y, len, thick);
  }
}

function floorFade(g, w, h) {
  const f = g.createRadialGradient(w / 2, h / 2, w * 0.14, w / 2, h / 2, w * 0.5);
  f.addColorStop(0, "#fff"); f.addColorStop(1, "#000");
  g.fillStyle = f; g.fillRect(0, 0, w, h);
}

function materials(images) { // named as in the Blender build; 1 texture unit there is 1 m
  const grain = canvas(256, 256, speckle, [9, 9]), lines = canvas(512, 512, brushed, [5, 5]);
  const std = (color, roughness, metalness = 0, more = {}) => new T.MeshStandardMaterial({ color, roughness, metalness, ...more });
  const board = images.board;
  board.colorSpace = T.SRGBColorSpace; board.wrapS = board.wrapT = T.RepeatWrapping; board.anisotropy = 16;
  board.repeat.set(1 / 0.44, -1 / 0.66); board.offset.set(0.5, 2);
  images.floor.anisotropy = 8;
  const m = {
    powder: std(0x23282a, 0.5, 0.35, { bumpMap: grain, bumpScale: 0.35 }),
    cabinet: std(0x46544e, 0.48, 0.3, { bumpMap: grain, bumpScale: 0.3 }),
    casting: std(0x1f3a31, 0.5, 0.25, { bumpMap: grain, bumpScale: 1.1 }),
    motor: std(0x2a3130, 0.52, 0.35, { bumpMap: grain, bumpScale: 0.4 }),
    sheet: std(0x9aa1a0, 0.46, 0.95, { roughnessMap: lines }),
    steel: std(0xc6cac7, 0.38, 1, { roughnessMap: lines }),
    polished: std(0xd9dcd8, 0.2, 1),
    alloy: std(0xb9bfbd, 0.42, 1),
    copper: std(0xc97b4c, 0.34, 1, { roughnessMap: lines }),
    brass: std(0xc9a14f, 0.27, 1),
    gold: std(0xd2ab58, 0.3, 1),
    rubber: std(0x15181a, 0.72),
    plastic: std(0x0d0f10, 0.5),
    ferrite: std(0x34383a, 0.7, 0.15),
    ceramic: std(0x8f7a5e, 0.55),
    label: std(0xcfc8b8, 0.7),
    glassDark: std(0x05080a, 0.08, 0.2),
    blade: std(0x3a4345, 0.4, 0.3),
    module: std(0x6f8d83, 0.5, 0.05, { map: board }),
    board: std(0xffffff, 0.5, 0.05, { map: board }),
    substrate: std(0x14302a, 0.45),
    seal: std(0x121415, 0.6),
    paste: std(0xa5a9a8, 0.85),
    vent: std(0x3a4142, 0.45, 0.6, { side: T.DoubleSide, alphaMap: canvas(64, 110, hexHoles, [1 / 0.0052, 1 / 0.0090]), alphaTest: 0.5 }),
    fins: std(0xffffff, 0.5, 0.55, { map: canvas(64, 256, coil, [1 / 0.018, 1 / 0.0425], true) }),
    glass: new T.MeshPhysicalMaterial({ color: 0xffffff, roughness: 0.03, transparent: true, opacity: 0.13, clearcoat: 1, clearcoatRoughness: 0.02, depthWrite: false }),
    floor: std(0x33403b, 0.6, 0, { transparent: true, map: images.floor, alphaMap: canvas(512, 512, floorFade) }),
    bandHot: std(0xffffff, 0.45),
    bandCold: std(0xffffff, 0.45),
    chip: std(0xffffff, 0.35, 0.4, { emissiveIntensity: 0.4 }),
  };
  const flow = canvas(256, 64, streaks);
  for (const name of ["tcsHot", "tcsCold", "fwsHot", "fwsCold"]) m[name] = std(0xffffff, 0.34, 0.45, { map: flow.clone(), emissiveIntensity: 0.08 });
  m.channel = std(0xffffff, 0.2, 0, { map: flow.clone(), vertexColors: true });
  return m;
}

// --- loading ---------------------------------------------------------------------------------------------

const SHADED = ["rack", "tray_open", "exchanger_front", "pump", "cooler", "chiller", "supports", "tray_front"];

export async function loadAssets() {
  const url = (name) => new URL(name, import.meta.url).href, images = new T.TextureLoader();
  const glb = new T.GLTFLoader().setMeshoptDecoder(T.MeshoptDecoder);
  const [equipment, plate, board, floor, ...shade] = await Promise.all([
    glb.loadAsync(url("equipment.glb")), glb.loadAsync(url("cold_plate.glb")), images.loadAsync(url("board.webp")), images.loadAsync(url("ao_floor.webp")),
    ...SHADED.map((name) => images.loadAsync(url(`ao_${name}.webp`)))]);
  board.flipY = false;
  shade.forEach((t) => { t.flipY = false; t.channel = 1; });
  return { equipment: equipment.scene, plate: plate.scene, board, floor, shade: Object.fromEntries(SHADED.map((name, i) => [name, shade[i]])) };
}

const meshesOf = (node) => { const out = []; node.traverse((o) => { if (o.isMesh) out.push(o); }); return out; };

function dress(node, M, shade) { // our materials by name, with the asset's baked shade
  const made = {};
  for (const mesh of meshesOf(node)) {
    const name = mesh.material.name, base = M[name];
    made[name] ??= shade && !name.startsWith("band") ? Object.assign(base.clone(), { aoMap: shade, aoMapIntensity: 1 }) : base;
    mesh.material = made[name];
    mesh.castShadow = mesh.receiveShadow = true;
  }
  return node;
}

// --- helpers ------------------------------------------------------------------------------------------------

function repeat(parent, material, geometry, matrices) {
  const mesh = new T.InstancedMesh(geometry, material, matrices.length);
  matrices.forEach((m, i) => mesh.setMatrixAt(i, Array.isArray(m) ? new T.Matrix4().makeTranslation(...m) : m));
  mesh.castShadow = mesh.receiveShadow = true;
  mesh.frustumCulled = false;
  parent.add(mesh);
  return mesh;
}

class Route extends T.CurvePath { // straight pipe with rounded elbows
  constructor(points, bend) {
    super();
    const p = points.map((q) => V(...q));
    let from = p[0];
    for (let i = 1; i < p.length - 1; i++) {
      const start = p[i].clone().add(p[i - 1].clone().sub(p[i]).setLength(bend)), end = p[i].clone().add(p[i + 1].clone().sub(p[i]).setLength(bend));
      if (from.distanceTo(start) > 1e-6) this.add(new T.LineCurve3(from, start));
      this.add(new T.QuadraticBezierCurve3(start, p[i], end));
      from = end;
    }
    this.add(new T.LineCurve3(from, p.at(-1)));
  }
}

const tube = (curve, r, detail = 90, sides = 18) => new T.TubeGeometry(curve, detail, r, sides);

function solid(parent, material, geometry) {
  const mesh = new T.Mesh(geometry, material);
  mesh.castShadow = mesh.receiveShadow = !material.transparent;
  parent.add(mesh);
  return mesh;
}

function flowing(parent, material, curve, r, detail) { // coolant, with its texture along the path
  const geometry = tube(curve, r, detail), uv = geometry.attributes.uv, length = curve.getLength();
  for (let i = 0; i < uv.count; i++) uv.setX(i, uv.getX(i) * length / 0.5); // one tile = 0.5 m
  return solid(parent, material, geometry);
}

const soft = (w, h, d, r) => new T.RoundedBoxGeometry(w, h, d, 2, r);

// "See inside": casings turn to glass and the coolant in the steel pipes shows
function casing(M) {
  const cases = [], hidden = [], inner = [];
  return {
    solid: (mesh) => { cases.push([mesh, mesh.material]); return mesh; },
    hide: (mesh) => { hidden.push(mesh); return mesh; },
    inner: (mesh) => { mesh.visible = false; inner.push(mesh); return mesh; },
    clear(on) {
      for (const [mesh, material] of cases) { mesh.material = on ? M.glass : material; mesh.castShadow = !on; }
      for (const mesh of hidden) mesh.visible = !on;
      for (const mesh of inner) mesh.visible = on;
    },
  };
}

// --- the rack ---------------------------------------------------------------------------------------------------

function hoses(rack, M, see) {
  const h = TRAYS * PITCH + 0.05, y0 = TRAY_Y + TRAYS * PITCH / 2, places = ROWS.map((y) => [0, y, 0]);
  for (const [side, liquid] of [[-1, M.tcsCold], [1, M.tcsHot]]) {
    const x = side * 0.312, end = side * 0.196, column = [V(x, y0 - h / 2, 0.445), V(x, y0 + h / 2, 0.445)];
    see.inner(flowing(rack, liquid, new T.LineCurve3(...(side < 0 ? column : column.reverse())), 0.016, 8));
    const loop = new T.CatmullRomCurve3([V(x, 0, 0.490), V(x, -0.001, 0.520), V(side * 0.300, -0.009, 0.549), V(side * 0.254, -0.014, 0.560), V(side * 0.210, -0.009, 0.540), V(end, -0.001, 0.482), V(end, 0, 0.434)]);
    see.solid(repeat(rack, M.rubber, tube(loop, 0.0068, 54, 16), places));
    see.inner(repeat(rack, liquid, tube(loop, 0.0046, 54, 10), places));
  }
}

function exchanger(rack, M, see) { // the plates hang behind the front plate, so that they can be drawn apart
  const stack = new T.Group(); stack.position.set(-0.14, 0.235, 0.18 + 0.082); rack.add(stack);
  const plates = count(34).map((i) => [0, 0, -0.157 + i * 0.0045]), gaps = plates.map(([x, y, z]) => [x, y, z + 0.00225]);
  repeat(stack, M.steel, soft(0.128, 0.238, 0.0014, 0.0006), plates);
  const seams = repeat(stack, M.copper, soft(0.126, 0.236, 0.0031, 0.0005), gaps);
  const waters = [[M.tcsHot, 0], [M.fwsCold, 1]].map(([liquid, odd]) => repeat(stack, liquid, soft(0.118, 0.228, 0.0018, 0.0005), gaps.filter((_, i) => i % 2 === odd)));
  repeat(stack, M.steel, soft(0.13, 0.24, 0.006, 0.002), [[0, 0, -0.164]]);

  const pipe = (liquid, points, bend) => {
    see.solid(solid(rack, M.steel, tube(new Route(points, bend), 0.0145, 140, 22)));
    see.inner(flowing(rack, liquid, new Route(points, bend), 0.0105, 140));
  };
  const [px, py, pz] = FOOT_PUMP, end = TRAY_Y - 0.02;
  pipe(M.tcsHot, [[0.312, end, 0.445], [0.312, 0.392, 0.445], [-0.102, 0.392, 0.445], [-0.102, 0.325, 0.445], [-0.102, 0.325, 0.3]], 0.026); // hot return
  pipe(M.tcsCold, [[-0.102, 0.145, 0.3], [-0.102, 0.145, pz], [-0.035, 0.145, pz], [-0.035, py, pz], [px - 0.055, py, pz]], 0.022); // exchanger to pump
  pipe(M.tcsCold, [[px + 0.055, py, pz], [0.27, py, pz], [0.27, py, 0.02], [0.27, 0.376, 0.02], [-0.312, 0.376, 0.02], [-0.312, 0.376, 0.445], [-0.312, end, 0.445]], 0.026); // to the supply manifold
  return (k) => { stack.scale.z = 1 + 1.9 * k; seams.visible = k < 0.02; for (const w of waters) w.visible = k >= 0.02; };
}

function tubing(tray, M, series) { // clear tubes with coolant; in series the second GPU gets the first one's water
  const all = new T.Group(), first = new T.Group(); tray.add(all); all.add(first); // first: tubes of the plate that comes apart
  const run = (material, points, on) => {
    const curve = new Route(points, 0.011);
    solid(on, material, tube(curve, 0.0032, 90, 12));
    solid(on, M.glass, tube(curve, 0.0047, 90, 14));
  };
  const group = (x, z) => (x === GPU[0][0] && z === GPU[0][1] ? first : all), bar = 0.217, high = 0.0102;
  const supply = (x, z) => run(M.tcsCold, x < 0
    ? [[-bar, 0.002, z], [-bar + 0.022, PORT_Y, z], [x - PORT_X, PORT_Y, z]]
    : [[-bar, 0.002, z + 0.026], [-bar + 0.024, high, z + 0.026], [x - PORT_X - 0.030, high, z + 0.026], [x - PORT_X - 0.024, PORT_Y, z], [x - PORT_X, PORT_Y, z]], group(x, z));
  const back = (x, z) => run(M.tcsHot, x > 0
    ? [[x + PORT_X, PORT_Y, z], [bar - 0.022, PORT_Y, z], [bar, 0.002, z]]
    : [[x + PORT_X, PORT_Y, z], [x + PORT_X + 0.024, PORT_Y, z], [x + PORT_X + 0.030, high, z - 0.026], [bar - 0.024, high, z - 0.026], [bar, 0.002, z - 0.026]], group(x, z));
  supply(...CPU[0]); back(...CPU[1]); // the two CPUs share one branch, in series (SPEC §5.4)
  run(M.tcsHot, [[CPU[0][0] + PORT_X, PORT_Y, CPU[0][1]], [0, PORT_Y, CPU[0][1]], [CPU[1][0] - PORT_X, PORT_Y, CPU[1][1]]], all);
  for (const x of [-0.115, 0.115]) {
    supply(x, 0.23); back(x, 0.09);
    if (!series) { back(x, 0.23); supply(x, 0.09); continue; }
    const out = PORT_X + 0.016;
    run(M.tcsHot, [[x + PORT_X, PORT_Y, 0.23], [x + out, PORT_Y, 0.23], [x + out, PORT_Y, 0.16], [x - out, PORT_Y, 0.16], [x - out, PORT_Y, 0.09], [x - PORT_X, PORT_Y, 0.09]], group(x, 0.23));
  }
  all.userData.first = first;
  return all;
}

// --- cold plates --------------------------------------------------------------------------------------------------

function coldPlates(tray, M, cad, p) {
  cad.updateMatrixWorld(true);
  const part = Object.fromEntries(["base", "seal", "cover", "fittings", "screws", "packagesubstrate", "packagedie", "packagelid", "packagepaste"].map((name) => [name, cad.getObjectByName(name)]));
  const { base, seal, cover, fittings, screws } = part;
  const looks = [[base, M.copper], [seal, M.seal], [cover, M.steel], [fittings, M.polished], [screws, M.ferrite]];
  // the other five plates stay closed: no fins, seal or chip needed
  const spots = [...GPU.slice(1), ...CPU].map(([x, z]) => new T.Matrix4().makeTranslation(x, PLATE_Y, z));
  for (const [thing, material] of looks) {
    if (thing === seal) continue;
    for (const mesh of thing === base ? meshesOf(thing).slice(0, 1) : meshesOf(thing)) repeat(tray, material, mesh.geometry, spots.map((s) => s.clone().multiply(mesh.matrixWorld)));
  }
  const g = new T.Group(); g.position.set(GPU[0][0], PLATE_Y, GPU[0][1]); tray.add(g);
  const layer = (rise, ...things) => {
    const l = new T.Group(); l.userData.rise = rise; g.add(l);
    const same = new Map(); // equal fins and screws are drawn in one call
    for (const [thing, material] of things) for (const mesh of meshesOf(thing)) {
      if (!same.has(mesh.geometry)) same.set(mesh.geometry, [material, []]);
      same.get(mesh.geometry)[1].push(mesh.matrixWorld.clone());
    }
    for (const [geometry, [material, places]] of same) repeat(l, material, geometry, places);
    return l;
  };
  layer(0, [part.packagesubstrate, M.substrate], [part.packagedie, M.chip]);
  layer(0.012, [part.packagelid, M.polished], [part.packagepaste, M.paste]);
  const body = layer(0.028, [base, M.copper]);
  layer(0.044, [seal, M.seal]);
  layer(0.058, [cover, M.steel], [fittings, M.polished]);
  layer(0.074, [screws, M.ferrite]);

  // coolant between the fins, warming along the channels; a little shorter than the fins, so their ends show
  const block = new T.BoxGeometry(p.L_m - 0.0004, p.H_c_m * 0.86, p.W_m - 0.0001, 8, 1, 1), at = block.attributes.position, uv = block.attributes.uv;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, 10 * at.getX(i), 100 * (at.getZ(i) + at.getY(i)));
  block.setAttribute("color", new T.Float32BufferAttribute(new Float32Array(uv.count * 3).fill(1), 3));
  const water = new T.Mesh(block, M.channel);
  water.position.y = p.t_b_m + p.H_c_m * 0.43 + 0.00002; body.add(water);
  return { group: g, water, body, layers: [...g.children] };
}

// --- moving marks: heat through the plate, air through the dry cooler --------------------------------------------------

function marks(parent, n, radius, length, path) { // path(t, seeds, out) gives a mark's place at t = 0 to 1
  const mesh = new T.InstancedMesh(new T.CylinderGeometry(radius, radius, length, 6), new T.MeshBasicMaterial({ toneMapped: false }), n);
  const seeds = count(n).map(() => [random(), random(), random(), random()]);
  const here = V(0, 0, 0), next = V(0, 0, 0), up = V(0, 1, 0), turn = new T.Quaternion(), m = new T.Matrix4(), size = V(1, 1, 1), color = new T.Color();
  mesh.frustumCulled = false; mesh.visible = false; parent.add(mesh);
  let clock = 0;
  return { mesh, move(step, paint) {
    clock += step;
    seeds.forEach((s, i) => {
      const t = (clock + s[3]) % 1;
      path(t, s, here); path(Math.min(1, t + 0.01), s, next);
      turn.setFromUnitVectors(up, next.sub(here).normalize());
      size.setScalar(Math.min(1, 8 * t, 8 * (1 - t)));
      mesh.setMatrixAt(i, m.compose(here, turn, size));
      mesh.setColorAt(i, paint(t, color));
    });
    mesh.instanceMatrix.needsUpdate = true; mesh.instanceColor.needsUpdate = true;
  } };
}

// Chip heat goes up through lid, paste and base, spreading from the 40 mm lid to the 60 mm of fins (E7)
const heatPath = (p, body) => (t, s, out) => {
  const top = body.position.y + p.t_b_m + p.H_c_m * 0.8, wide = Math.max(0, (t - 0.45) / 0.55) ** 0.8;
  const span = 0.94 * (p.A_src_W_m + (p.W_m - p.A_src_W_m) * wide);
  out.set((s[0] - 0.5) * span, -0.002 + (top + 0.002) * t, (s[1] - 0.5) * span);
};

// Air goes in through a coil, turns up under a fan and leaves through the guard
const airPath = (t, s, out) => {
  const side = s[2] > 0.5 ? 1 : -1, fan = s[0] > 0.5 ? 0.4 : -0.4, r = 0.09 + 0.2 * s[1], a = s[0] * 40;
  const k = Math.min(1, t / 0.5), lift = Math.max(0, (t - 0.35) / 0.65), x0 = fan + (s[1] - 0.5) * 0.7, y0 = 0.40 + 0.48 * ((s[0] * 7) % 1);
  out.set(x0 + (fan + r * Math.cos(a) - x0) * k * k, y0 + (1.75 - y0) * lift ** 1.4, side * 0.9 * (1 - k) + r * Math.sin(a) * k);
};

// --- everything ------------------------------------------------------------------------------------------------------------

export function build(scene, assets, p) {
  const M = materials(assets), see = casing(M), node = {};
  for (const child of [...assets.equipment.children]) node[child.name] = dress(child, M, assets.shade[child.name]);
  const floor = new T.Mesh(new T.PlaneGeometry(9, 9), M.floor), rack = new T.Group(), tray = new T.Group(), cooler = new T.Group();
  floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
  rack.position.x = RACK_X; tray.position.y = ROWS[OPEN_TRAY]; cooler.position.copy(node.cooler.position);
  scene.add(floor, rack, node.rack, node.manifold_bars, node.manifold_caps, node.exchanger_front, node.pump, node.cooler, node.chiller, node.supports, cooler);
  for (const mesh of meshesOf(node.manifold_bars)) see.solid(mesh);

  const places = CLOSED.map((y) => [0, y, 0]);
  for (const mesh of meshesOf(node.tray_shell)) see.solid(repeat(rack, mesh.material, mesh.geometry, places));
  for (const mesh of meshesOf(node.tray_front)) see.hide(repeat(rack, mesh.material, mesh.geometry, places));
  for (const mesh of meshesOf(node.coupling)) repeat(rack, mesh.material, mesh.geometry, ROWS.map((y) => [0, y, 0]));
  see.inner(repeat(rack, M.copper, soft(0.076, 0.012, 0.076, 0.002), CLOSED.flatMap((y) => [...GPU, ...CPU].map(([x, z]) => [x, y - 0.004, z]))));
  hoses(rack, M, see);
  const spreadExchanger = exchanger(rack, M, see);
  const footPump = node.pump.clone();
  footPump.position.set(...FOOT_PUMP); footPump.scale.setScalar(0.5); rack.add(footPump);

  rack.add(tray); node.tray_open.position.set(0, 0, 0); tray.add(node.tray_open);
  const plate = coldPlates(tray, M, assets.plate, p), routes = { 1: tubing(tray, M, false), 2: tubing(tray, M, true) };

  const wheel = (x, y, z, k) => { const w = node.rotor.clone(); w.position.set(x, y, z); w.scale.setScalar(k); scene.add(w); return w; };
  const fans = [wheel(1.32, 1.045, -0.05, 1), wheel(2.12, 1.045, -0.05, 1)], chillerFan = wheel(0.1, 0.925, -0.42, 0.52);

  const hx = RACK_X - 0.18; // facility water, in clear pipe
  for (const [liquid, line, bend] of [
    [M.fwsHot, [[hx, 0.325, 0.31], [hx, 0.325, 0.62], [-1.12, 0.325, 0.62], [-1.12, 0.2, 0.62], [-0.72, 0.2, 0.62], [-0.72, 0.2, 0.28], [0.72, 0.2, 0.28], [0.72, 0.85, 0.28], [0.865, 0.85, 0.28]], 0.055],
    [M.fwsCold, [[0.865, 0.42, -0.38], [0.66, 0.42, -0.38], [0.66, 0.2, -0.38], [-0.4, 0.2, -0.38], [-0.4, 0.2, 0.02], [-1.12, 0.2, 0.02], [-1.12, 0.145, 0.02], [-1.12, 0.145, 0.5], [hx, 0.145, 0.5], [hx, 0.145, 0.31]], 0.027]]) {
    const curve = new Route(line, bend);
    flowing(scene, liquid, curve, 0.0225, 420);
    solid(scene, M.glass, tube(curve, 0.0285, 420, 28));
  }
  const air = marks(cooler, 170, 0.002, 0.06, airPath);
  Object.assign(air.mesh.material, { transparent: true, opacity: 0.5, depthWrite: false });
  return {
    M, fans, chillerFan, routes, clear: see.clear, spreadExchanger, water: plate.water,
    heat: marks(plate.group, 150, 0.00028, 0.0042, heatPath(p, plate.body)),
    air,
    slide(k) { tray.position.z = SLIDE * k; },
    explode(k) { // the tubes let go before the cover lifts
      for (const l of plate.layers) l.position.y = l.userData.rise * k;
      for (const g of Object.values(routes)) g.userData.first.visible = k < 0.03;
    },
  };
}
