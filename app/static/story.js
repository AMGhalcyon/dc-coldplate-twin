// "How it works" (decisions.md D44): scrolling moves the camera along the path of the heat. Every number comes from
// dcct.viz.scene.story_values; the equations are those of docs/physics.md.
import { blend, createScene, heat, POSES } from "./rack_scene.js";
import { createLabels } from "./labels.js";

// --- MathML ------------------------------------------------------------------------------------------------
const tag = (name) => (...parts) => `<${name}>${parts.join("")}</${name}>`;
const mrow = tag("mrow"), over = (a, b) => `<mfrac>${mrow(a)}${mrow(b)}</mfrac>`, sup = (a, b) => tag("msup")(mrow(a), mrow(b));
const s = (name, low) => (low ? tag("msub")(tag("mi")(name), tag("mtext")(low)) : tag("mi")(name)); // a symbol with its subscript
const GAP = "<mspace width='0.17em'/>", o = tag("mo"), n = tag("mn"), eq = (...parts) => `<math display="block">${mrow(...parts)}</math>`;
const group = (...parts) => mrow(o("("), ...parts, o(")")), dV = "<mover><mi>V</mi><mo>˙</mo></mover>", dm = "<mover><mi>m</mi><mo>˙</mo></mover>";

// --- numbers -----------------------------------------------------------------------------------------------
const f = (x, digits = 1) => x.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
const deg = (T_C) => `${f(T_C)} °C`, kW = (W, digits = 1) => `${f(W / 1e3, digits)} kW`;
const facts = (...rows) => `<dl>${rows.map(([name, value]) => `<dt>${name}</dt><dd>${value}</dd>`).join("")}</dl>`;
const bars = (rows) => { const most = Math.max(...rows.map((r) => r[1])); return `<div class="bars">${rows.map(([name, K]) => `<span>${name}</span><i style="width:${(100 * K / most).toFixed(1)}%"></i><b>${f(K)} K</b>`).join("")}</div>`; };
function passes(residuals) { // the change per pass on a log scale
  const x = (i) => 46 + i * 330 / (residuals.length - 1), y = (K) => 14 + 13 * (1.2 - Math.log10(K));
  const grid = [1, 1e-3, 1e-6].map((K, i) => `<line x1="40" x2="384" y1="${y(K)}" y2="${y(K)}"/><text x="0" y="${y(K) + 4}">${["1 K", "10⁻³", "10⁻⁶"][i]}</text>`).join("");
  return `<svg class="passes" viewBox="0 0 390 130" role="img" aria-label="The largest temperature change falls from ${f(residuals[0])} K to below a millionth of a kelvin in ${residuals.length} passes">${grid}${residuals.map((K, i) => `<circle cx="${x(i)}" cy="${y(K)}" r="3"/>`).join("")}<text x="40" y="128">pass 1</text><text x="384" y="128" text-anchor="end">pass ${residuals.length}</text></svg>`;
}

// --- the steps: where the camera is, the temperature reached, the readings on the model, the text ---------------
const at = (side) => (part, name, value) => ({ part, side, name, value }), top = at("top"), low = at("bottom");

function storySteps(v) {
  const d = v.scene, mm = (x_m) => +(1e3 * x_m).toFixed(2), { w_c_m, w_f_m, H_c_m, t_b_m, A_src_W_m, W_m } = d.plate, T_wall = d.T_tcs_sup + v.steps.conv + v.steps.cal, T_out = d.T_tcs_sup + v.steps.cal;
  return [
    { pose: "iso", T: d.T_j_max, labels: [top("rack", "Rack", kW(d.P_IT_W)), top("fans", "Outdoor air", deg(d.T_amb)), low("waterPump", "Water pump", `${f(d.V_fws_lpm, 0)} L/min`)],
      html: `<h1>Follow the heat out of an AI rack</h1><p>Scroll to travel from one chip to the outdoor air. This is the whole model: a 120 kW rack, two pumps, a heat exchanger, a dry cooler and a chiller.</p><p>Every number is solved by the project’s physics model, here at ${f(100 * v.u, 0)} % load with ${f(d.T_amb, 0)} °C outside.</p>` },
    { pose: "tray", T: d.T_j_max, labels: [top("chip", "GPU", `${f(v.chip.P_gpu_W, 0)} W`)],
      html: `<h2>A hotter chip uses more power</h2><p>Each of the 18 trays holds four GPUs and two CPUs. Part of a GPU’s power follows its load. The rest is leakage, which grows with temperature, so power and temperature have to be solved together.</p>
        ${eq(s("P", "gpu"), o("="), s("u"), group(n(1), o("−"), s("f", "leak")), s("TDP"), o("+"), s("f", "leak"), GAP, s("TDP"), GAP, sup(s("e"), mrow(s("β"), group(s("T", "j"), o("−"), s("T", "ref")))))}
        ${facts(["GPU power", `${f(v.chip.P_gpu_W, 0)} W`], ["of which leakage", `${f(v.chip.P_leak_W, 0)} W`], ["Chip rise per 1 K warmer coolant", `${f(v.chip.feedback_gain, 2)} K`])}` },
    { pose: "plate", T: T_wall, labels: [top("cover", "Cover", "steel"), top("base", "Copper base", `${mm(t_b_m)} mm + fins`), low("die", "Chip", deg(d.T_j_max)), low("lid", "Lid and paste", `${mm(A_src_W_m)} mm wide`)],
      html: `<h2>Down through paste and copper</h2><p>The heat crosses the chip’s lid, a thin layer of thermal paste and the copper base, where it spreads from ${mm(A_src_W_m)} mm to ${mm(W_m)} mm of fins. Each layer resists, and each resistance costs some kelvin.</p>
        ${eq(s("T", "j"), o("="), s("T", "in"), o("+"), s("Q"), group(s("R", "jc"), o("+"), s("R", "TIM"), o("+"), s("R", "base"), o("+"), s("R", "conv"), o("+"), s("R", "cal")))}
        ${bars([["Chip to lid", v.steps.jc], ["Thermal paste", v.steps.TIM], ["Copper base", v.steps.base], ["Fins to coolant", v.steps.conv], ["Coolant warming", v.steps.cal]])}
        <p>Added to coolant arriving at ${deg(d.T_tcs_sup)}, they give the chip’s ${deg(d.T_j_max)}.</p>` },
    { pose: "channels", T: T_wall, labels: [],
      html: `<h2>${v.plate.N_ch} channels, each ${mm(w_c_m)} mm wide</h2><p>Coolant runs between fins ${mm(H_c_m)} mm tall and ${mm(w_f_m)} mm thick. In gaps this narrow the flow stays laminar: smooth layers, no turbulence. The narrow gap itself is what makes the heat transfer strong.</p>
        ${eq(s("Re"), o("="), over(mrow(s("ρ"), s("v"), s("D", "h")), s("μ")), o(","), "<mspace width='1em'/>", s("h"), o("="), over(mrow(s("Nu"), s("k")), s("D", "h")))}
        ${facts(["Coolant speed", `${f(v.plate.v_ms, 2)} m/s`], [`Reynolds number (laminar below ${f(v.plate.Re_max, 0)})`, f(v.plate.Re, 0)], ["Heat transfer coefficient", `${f(v.plate.h_Wm2K, 0)} W/m²K`])}` },
    { pose: "fins", T: T_out, labels: [],
      html: `<h2>The coolant picks the heat up</h2><p>A fin is cooler at its tip than at its root, so it works at ${f(100 * v.plate.eta_fin, 0)} % of its ideal. Along each channel the coolant warms by ${f(v.steps.cal)} K. More flow would cut that rise, but costs pump power.</p>
        ${eq(s("η", "f"), o("="), over(mrow(o("tanh"), group(s("m"), s("H", "c"))), mrow(s("m"), s("H", "c"))), o(","), "<mspace width='1em'/>", s("ΔT"), o("="), over(s("Q"), mrow(dm, s("c", "p"))))}
        ${facts(["Coolant into the plate", deg(d.T_tcs_sup)], ["Coolant out of a GPU plate", deg(T_out)])}` },
    { pose: "manifold", T: d.T_tcs_ret, labels: [top("supply", "Coolant in", deg(d.T_tcs_sup)), top("back", "Coolant out", deg(d.T_tcs_ret))],
      html: `<h2>${v.flow.plates} plates share one flow</h2><p>One manifold feeds every tray and one collects the warm coolant. Inside a tray, GPU and CPU branches see the same pressure drop, so the flow divides itself until the two match.</p>
        ${eq(s("Δp", "GPU branch"), o("="), s("Δp", "CPU branch"))}
        ${facts(["Through each GPU plate", `${f(v.flow.gpu_lpm, 2)} L/min`], ["Through each CPU branch", `${f(v.flow.cpu_lpm, 2)} L/min`], ["Mixed return, with the rack’s other heat", deg(d.T_tcs_ret)])}` },
    { pose: "pump", T: d.T_tcs_ret, labels: [top("chipPump", "Chip pump", `${f(d.V_tcs_lpm, 0)} L/min`)],
      html: `<h2>The chip pump settles where two curves meet</h2><p>The pump gives less pressure as flow rises; the loop asks for more. They meet at one flow. Slowing the pump saves power quickly, and leaves every plate with less coolant.</p>
        ${eq(s("Δp", "pump"), group(dV, o(","), s("s")), o("="), s("Δp", "loop"), group(dV))}
        ${facts(["Pump speed", `${f(100 * d.s_tcs, 0)} %`], ["Pressure drop of the loop", `${f(v.flow.dp_kPa, 0)} kPa`], ["Electric power", `${f(d.W_pump_tcs_W, 0)} W`])}` },
    { pose: "exchanger", T: d.T_fws_ret, labels: [top("exchanger", "Heat exchanger", kW(d.Q_cdu_W))],
      html: `<h2>Two liquids, never mixed</h2><p>At the foot of the rack the coolant hands its heat to the building’s water through thin steel plates. They flow in opposite directions, so the water can leave almost as warm as the coolant arrives.</p>
        ${eq(s("Q"), o("="), s("ε"), s("C", "min"), group(s("T", "coolant in"), o("−"), s("T", "water in")))}
        ${facts(["Effectiveness ε", f(v.cdu.eps, 2)], ["Water in", deg(d.T_fws_sup)], ["Water out", deg(d.T_fws_ret)])}` },
    { pose: "cooler", T: d.T_air_out, labels: [top("fans", "Fans", `${f(100 * d.s_fan, 0)} %`)],
      html: `<h2>Outdoors, the fans take over</h2><p>The facility pump sends the warm water to a dry cooler, where fans pull outdoor air across finned tubes. Fan power follows the cube of speed: at ${f(100 * d.s_fan, 0)} % speed the fans use ${f(100 * d.W_fan_W / v.cooler.W_rated_W, 0)} % of their full power.</p>
        ${eq(s("W", "fan"), o("="), s("W", "rated"), sup(s("s"), n(3)))}
        ${facts(["Heat rejected", kW(d.Q_dc_W)], ["Fan power", `${f(d.W_fan_W, 0)} of ${f(v.cooler.W_rated_W, 0)} W`], ["Air in and out", `${f(d.T_amb)} to ${deg(d.T_air_out)}`])}` },
    { pose: "chiller", T: d.T_amb, labels: [top("chiller", "Chiller", "off")],
      html: `<h2>When the air is too warm</h2><p>Here the chiller is off. At ${f(v.hot_day.T_amb, 0)} °C outside, air alone could not bring the water back to ${f(d.T_fws_sup, 0)} °C, and the chiller would have to do the rest by compression.</p>
        ${eq(s("W", "chiller"), o("="), over(s("Q", "trim"), s("COP")))}
        ${facts([`Left for the chiller at ${f(v.hot_day.T_amb, 0)} °C`, kW(v.hot_day.Q_trim_W)], ["Its COP (heat moved per unit of power)", f(v.hot_day.COP)], ["Its electric power", kW(v.hot_day.W_chiller_W)])}` },
    { pose: "loop", T: d.T_amb, labels: [low("waterHot", "Water from rack", deg(d.T_fws_ret)), low("waterCold", "Water to rack", deg(d.T_fws_sup))],
      html: `<h2>Everything depends on everything</h2><p>Chip power sets the coolant temperature, which sets the chip power. The solver starts from a guess and goes round the loop until no temperature moves by more than a millionth of a kelvin.</p>
        ${passes(v.loop.residuals_K)}
        ${facts(["Passes needed", v.loop.iterations], ["Heat in minus heat out, whole plant", `${f(v.loop.plant_W, 3)} W`])}` },
    { pose: "rack", T: d.T_j_max, labels: [top("rack", "Hottest chip", deg(d.T_j_max))],
      html: `<h2>The trade this project optimizes</h2><p>Warmer water needs far less cooling power, but makes the chips hotter and leakier. The best setting moves with load and weather, so the optimizer searches for it and the solver checks the answer.</p>
        <table><thead><tr><th>Water</th><th>Chip</th><th>IT (kW)</th><th>Cooling (kW)</th><th>Total (kW)</th></tr></thead><tbody>${v.trade.map((r) => `<tr><td>${f(r.T_fws_set, 0)} °C</td><td>${f(r.T_j_max)} °C</td><td>${f(r.P_IT_W / 1e3)}</td><td>${f(r.P_cool_W / 1e3)}</td><td>${f(r.P_total_W / 1e3)}</td></tr>`).join("")}</tbody></table>` },
    { pose: "iso", T: d.T_amb, labels: [top("rack", "Hottest chip", deg(d.T_j_max)), top("chiller", "Chiller", "off"), top("fans", "Fans", `${f(100 * d.s_fan, 0)} %`), low("waterHot", "Water from rack", deg(d.T_fws_ret)), low("waterCold", "Water to rack", deg(d.T_fws_sup))],
      html: `<h2>The whole twin, solved</h2><p>${kW(d.P_IT_W)} of computing, moved outdoors with ${kW(d.P_cool_W)} of pumps and fans. On the live page you can change the load, the weather and the settings, and see where the heat goes.</p>` },
  ];
}

// --- scrolling ------------------------------------------------------------------------------------------------
const RAIL = [10, 90], HOLD = 0.3; // the camera rests for this share of the way at both ends of a step
const smooth = (x) => { const k = Math.min(1, Math.max(0, x)); return k * k * (3 - 2 * k); };

function scrollerOf(node) {
  for (let e = node; e; e = e.parentNode ?? e.host) {
    if (e instanceof Element && /auto|scroll/.test(getComputedStyle(e).overflowY)) return e;
  }
  return document.scrollingElement;
}

export async function mount(root, values) {
  const story = root.querySelector(".story"), stage = root.querySelector(".stage"), canvas = stage.querySelector("canvas"), rail = root.querySelector(".rail");
  const steps = storySteps(values), scroller = scrollerOf(story);
  root.querySelector(".steps").innerHTML = steps.map((step) => `<section>${step.html.replace(/(\d) (%|°C|K\b|k?W\b|mm\b|L\/min)/g, "$1\u00a0$2")}</section>`).join("");
  const sections = [...root.querySelectorAll("section")];
  rail.innerHTML = [20, 40, 60, 80].map((T) => `<i data-t="${T}" style="top:${railAt(T)}%"></i>`).join("") + '<div class="mark"><b></b></div>';
  function railAt(T_C) { return 100 * (RAIL[1] - T_C) / (RAIL[1] - RAIL[0]); }

  function bleed() { // from edge to edge of Streamlit's page, without styling Streamlit itself
    story.style.cssText = "";
    const box = story.getBoundingClientRect(), page = scroller.getBoundingClientRect();
    story.style.marginLeft = `${page.left - box.left}px`; story.style.width = `${scroller.clientWidth}px`;
    story.style.marginTop = `${page.top - box.top - scroller.scrollTop}px`;
    story.style.setProperty("--view", `${scroller.clientHeight}px`);
  }
  bleed();
  const watch = new ResizeObserver(bleed); watch.observe(scroller);

  let labels = null, scene = null, p = 0, drawn = -1, step = -1;
  const narrow = () => scroller.clientWidth <= 760;
  function target() { // 2.4 = 40 % of the way from step 2 to step 3
    const page = scroller.getBoundingClientRect(), middle = page.top + page.height / 2, mids = sections.map((e) => { const r = e.getBoundingClientRect(); return (narrow() ? r.bottom - page.height / 2 : r.top + r.height / 2); });
    const i = mids.findIndex((y) => y > middle);
    if (i === 0) return 0;
    return i < 0 ? steps.length - 1 : i - 1 + (middle - mids[i - 1]) / (mids[i] - mids[i - 1]);
  }
  function poseOf(i) { // the whole plant has to fit beside the text
    const name = steps[i].pose, pose = POSES[name];
    if (name !== "iso" && name !== "loop") return pose;
    const back = (from, k) => ({ ...from, off: from.off.map((x) => k * x) });
    return narrow() ? back(POSES.loopTall, 1.6) : back(pose, name === "loop" ? 1.95 : 1.85);
  }
  function onFrame(dt) {
    if (!labels) return;
    const goal = target();
    p = scene.still() ? Math.round(goal) : p + (goal - p) * (1 - Math.exp(-7 * dt));
    if (Math.abs(goal - p) < 1e-4) p = goal;
    const i = Math.min(steps.length - 2, Math.floor(p)), k = smooth((p - i - HOLD) / (1 - 2 * HOLD)), near = k < 0.5 ? i : i + 1;
    if (p !== drawn) {
      drawn = p;
      scene.set(blend(poseOf(i), poseOf(i + 1), k));
      const T_C = steps[i].T + (steps[i + 1].T - steps[i].T) * k, mark = rail.querySelector(".mark");
      for (const tick of rail.querySelectorAll("i")) tick.style.color = Math.abs(tick.dataset.t - T_C) < 3 ? "transparent" : "";
      mark.style.top = `${railAt(T_C)}%`; mark.style.setProperty("--heat", `#${heat(T_C).getHexString()}`); mark.firstChild.textContent = deg(T_C);
    }
    if (near !== step) { step = near; labels.set(steps[step].labels); }
    const w = stage.clientWidth, h = stage.clientHeight;
    const text = sections[step].firstElementChild.getBoundingClientRect().top - stage.getBoundingClientRect().top;
    if (narrow()) stage.style.setProperty("--text", `${Math.min(h, Math.max(0, text))}px`); // the picture fades out above the heading
    labels.frame(narrow() ? { right: w - 84, bottom: text, top: 56, opacity: k === 0 || k === 1 ? 1 : 0 } : { left: w * 0.42, right: w - 110, top: 56, opacity: k === 0 || k === 1 ? 1 : 0 });
  }
  try {
    scene = await createScene(canvas, values.scene, { onFrame });
  } catch (error) { // the text, equations and numbers still work
    console.warn("The 3D view could not start:", error);
    root.querySelector(".wait").textContent = "This browser could not show the 3D model. The text is complete.";
    return { update() {}, dispose() { watch.disconnect(); } };
  }
  root.querySelector(".wait").remove();
  const aim = () => { if (narrow()) scene.shift(0.1, 0.2); else scene.shift(-0.19, 0); drawn = -1; };
  aim();
  const turn = new ResizeObserver(aim); turn.observe(stage);
  p = target();
  labels = createLabels(root.querySelector(".labels"), scene);
  return { update() {}, dispose() { watch.disconnect(); turn.disconnect(); scene.dispose(); } };
}
