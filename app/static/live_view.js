// The live page's 3D view (decisions.md D44): the solved point on the model, and the steps the heat falls down.
import { blend, createScene, heat, POSES } from "./rack_scene.js";
import { createLabels } from "./labels.js";

const VIEWS = { loop: "Whole loop", rack: "Rack", tray: "Tray", plate: "Cold plate" };
const MOVE_S = 1.5, LOW_C = -12, HIGH_C = 105, FALL_PX = 150; // the temperature steps' fixed scale
const deg = (T_C) => `${T_C.toFixed(1)} °C`, kW = (W) => `${(W / 1e3).toFixed(1)} kW`, pct = (x) => `${Math.round(100 * x)} %`;
const top = (part, name, value, alert) => ({ part, side: "top", name, value, alert });
const bottom = (part, name, value) => ({ part, side: "bottom", name, value });

// the plate that opens is the first on its branch, so with two in series it is not the hottest
const opened = (d) => [d.gpus_in_series === 2 ? "First chip in series" : "Hottest chip", deg(d.T_j_first), d.T_j_first > d.T_limit];

const readings = {
  loop: (d) => [top("rack", "Hottest chip", deg(d.T_j_max), d.T_j_max > d.T_limit), top("fans", "Dry cooler fans", pct(d.s_fan)),
    top("chiller", "Chiller", d.W_chiller_W > 0 ? kW(d.W_chiller_W) : "off"),
    bottom("waterHot", "Water from rack", deg(d.T_fws_ret)), bottom("waterCold", "Water to rack", deg(d.T_fws_sup)),
    bottom("waterPump", "Water pump", `${Math.round(d.V_fws_lpm)} L/min`)],
  rack: (d) => [top("supply", "Coolant in", deg(d.T_tcs_sup)), top("back", "Coolant out", deg(d.T_tcs_ret)),
    bottom("exchanger", "Heat exchanger", kW(d.Q_cdu_W)), bottom("chipPump", "Chip pump", `${Math.round(d.V_tcs_lpm)} L/min`)],
  tray: (d) => [top("chip", ...opened(d))],
  plate: (d) => [top("cover", "Cover", "steel"), top("base", "Base and fins", "copper"), bottom("die", ...opened(d))],
};

function falls(list, d) { // chip, coolant, water, air, outdoors: each on the same scale
  const steps = [["Hottest chip", d.T_j_max], ["Coolant out", d.T_tcs_ret], ["Water out", d.T_fws_ret], [d.s_fan > 0 ? "Air out" : "Fans off", d.T_air_out], ["Outdoor air", d.T_amb]];
  const y = (T_C) => FALL_PX * (HIGH_C - Math.min(HIGH_C, Math.max(LOW_C, T_C))) / (HIGH_C - LOW_C);
  if (!list.children.length) {
    list.innerHTML = steps.map((_, i) => `<li>${i ? '<div class="drop"></div>' : '<div class="limit"><i></i></div>'}<div class="level"><b></b><span></span></div></li>`).join("");
  }
  steps.forEach(([name, T_C], i) => {
    const li = list.children[i], level = li.querySelector(".level");
    level.style.top = `${y(T_C)}px`; level.style.setProperty("--heat", `#${heat(T_C).getHexString()}`);
    li.querySelector("span").textContent = name;
    li.querySelector("b").textContent = name === "Fans off" ? "Chiller on" : deg(T_C);
    if (!i) return;
    const before = y(steps[i - 1][1]), drop = li.querySelector(".drop");
    drop.style.top = `${Math.min(before, y(T_C))}px`; drop.style.height = `${Math.abs(y(T_C) - before) + 4}px`;
  });
  const limit = list.querySelector(".limit");
  limit.classList.toggle("broken", d.T_j_max > d.T_limit);
  limit.style.top = `${y(d.T_limit)}px`; limit.firstChild.textContent = `limit ${d.T_limit} °C`;
}

export async function mount(root, data, onFail) {
  const box = root.querySelector(".live"), stage = root.querySelector(".stage"), canvas = stage.querySelector("canvas"), tools = root.querySelector(".tools"), list = root.querySelector(".fall");
  falls(list, data);
  let scene;
  const poseOf = (view) => (view === "loop" && scene.aspect() < 1.15 ? POSES.loopTall : POSES[view]);
  let view = "loop", from = null, to = null, t = 1, inside = false, labels = null;
  function onFrame(dt) {
    if (!labels) return;
    if (t < 1) {
      t = scene.still() ? 1 : Math.min(1, t + dt / MOVE_S);
      scene.set(blend(from, to, t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2));
    }
    labels.frame({ opacity: t < 1 ? 0 : 1 });
  }
  try {
    scene = await createScene(canvas, data, { drag: true, onFrame });
  } catch (error) {
    console.warn("The 3D view could not start:", error);
    box.classList.add("flat");
    onFail();
    return { update: (d) => falls(list, d), dispose() {} };
  }
  stage.querySelector(".wait").remove();
  scene.set(poseOf(view));
  labels = createLabels(root.querySelector(".labels"), scene);

  const say = (d) => canvas.setAttribute("aria-label", `3D model of the cooling loop. Hottest chip ${deg(d.T_j_max)}, coolant ${deg(d.T_tcs_sup)} to ${deg(d.T_tcs_ret)}.`);
  function show(d) { data = d; scene.update(d); labels.set(readings[view](d)); falls(list, d); say(d); }
  const buttons = Object.entries(VIEWS).map(([name, text]) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = text; b.setAttribute("aria-pressed", String(name === view));
    b.onclick = () => {
      from = scene.pose(); view = name; to = poseOf(view); t = 0;
      buttons.forEach((other) => other.setAttribute("aria-pressed", String(other === b)));
      labels.set(readings[view](data));
    };
    return b;
  });
  const see = document.createElement("button");
  see.type = "button"; see.className = "inside"; see.textContent = "See inside"; see.setAttribute("aria-pressed", "false");
  see.onclick = () => { inside = !inside; scene.see(inside); see.setAttribute("aria-pressed", String(inside)); };
  tools.replaceChildren(...buttons, see);
  show(data);
  return { update: show, dispose: scene.dispose };
}
