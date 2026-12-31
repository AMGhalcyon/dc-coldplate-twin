// Readings with a leader line to the part they belong to, in one row above and one below the subject.
const SVG = "http://www.w3.org/2000/svg", GAP = 14, EDGE = 12;

export function createLabels(layer, scene) {
  layer.innerHTML = "";
  const lines = document.createElementNS(SVG, "svg");
  lines.setAttribute("aria-hidden", "true");
  layer.append(lines);
  let shown = [];

  // items: {part, side: "top" | "bottom", name, value, alert}, the most important first
  function set(items) {
    const same = items.length === shown.length && items.every((item, i) => item.part === shown[i].part && item.name === shown[i].name);
    if (!same) {
      for (const s of shown) { s.box.remove(); s.line.remove(); s.dot.remove(); }
      shown = items.map((item) => {
        const box = document.createElement("div"), line = document.createElementNS(SVG, "polyline"), dot = document.createElementNS(SVG, "circle");
        box.className = "reading"; box.append(document.createElement("span"), document.createElement("b"));
        dot.setAttribute("r", 2.5);
        layer.append(box); lines.append(line, dot);
        return { ...item, box, line, dot };
      });
    }
    shown.forEach((s, i) => {
      Object.assign(s, items[i]);
      s.box.firstChild.textContent = s.name; s.box.lastChild.textContent = s.value;
      s.box.classList.toggle("alert", Boolean(s.alert));
      s.w = s.box.offsetWidth; s.h = s.box.offsetHeight;
    });
  }

  // area: the part of the canvas that labels may use [px]; opacity fades them while the camera travels
  function frame({ left = 0, right = layer.clientWidth, top = 0, bottom = layer.clientHeight, opacity = 1 } = {}) {
    layer.style.opacity = opacity;
    if (!opacity) return;
    for (const side of ["top", "bottom"]) {
      let room = right - left - 2 * EDGE;
      const row = [];
      for (const s of shown.filter((item) => item.side === side)) {
        const [x, y] = scene.place(s.part);
        const fits = s.w <= room && x > left && x < right && y > top && y < bottom - (side === "bottom" ? s.h + 30 : 0);
        for (const node of [s.box, s.line, s.dot]) node.style.display = fits ? "" : "none";
        if (fits) { row.push({ s, x, y, at: x - s.w / 2 }); room -= s.w + GAP; }
      }
      if (!row.length) continue;
      row.sort((a, b) => a.x - b.x);
      let edge = left + EDGE;
      for (const r of row) { r.at = Math.max(r.at, edge); edge = r.at + r.s.w + GAP; }
      edge = right - EDGE;
      for (const r of [...row].reverse()) { r.at = Math.min(r.at, edge - r.s.w); edge = r.at - GAP; }
      const up = side === "top", h = Math.max(...row.map((r) => r.s.h)), ys = row.map((r) => r.y);
      const y0 = up ? Math.max(top + EDGE, Math.min(...ys) - 64 - h) : Math.min(bottom - EDGE - h, Math.max(...ys) + 64);
      for (const { s, x, y, at } of row) {
        s.box.style.transform = `translate(${at.toFixed(1)}px,${y0.toFixed(1)}px)`;
        const from = up ? y0 + h + 4 : y0 - 4, bend = up ? from + 14 : from - 14, x0 = Math.min(Math.max(x, at + 6), at + s.w - 6);
        s.line.setAttribute("points", `${x0},${from} ${x0},${bend} ${x},${bend + (up ? 1 : -1) * Math.abs(x - x0)} ${x},${y}`);
        s.dot.setAttribute("cx", x); s.dot.setAttribute("cy", y);
      }
    }
  }
  return { set, frame };
}
