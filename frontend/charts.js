/* charts.js — tiny dependency-free SVG charts (no external libraries) */
const SVGNS = "http://www.w3.org/2000/svg";
function el(tag, attrs = {}, text) {
  const e = document.createElementNS(SVGNS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  return e;
}
function svgRoot(w, h) {
  const s = el("svg", { viewBox: `0 0 ${w} ${h}`, width: "100%",
    preserveAspectRatio: "xMidYMid meet", style: "font-family:Segoe UI,sans-serif" });
  return s;
}

/* Horizontal bar chart. data: [{label, value, color?}] */
function hbar(container, data, opts = {}) {
  container.innerHTML = "";
  if (!data.length) { container.innerHTML = '<p class="hint">No data.</p>'; return; }
  const W = 520, rowH = 30, padL = 150, padR = 60, padT = 10, padB = 10;
  const H = padT + padB + data.length * rowH;
  const max = Math.max(...data.map(d => d.value), opts.min || 0.0001);
  const s = svgRoot(W, H);
  data.forEach((d, i) => {
    const y = padT + i * rowH;
    const bw = Math.max(1, (d.value / max) * (W - padL - padR));
    s.appendChild(el("text", { x: padL - 8, y: y + rowH / 2 + 4, "text-anchor": "end",
      "font-size": 12, fill: "#33475b" }, d.label));
    s.appendChild(el("rect", { x: padL, y: y + 5, width: bw, height: rowH - 12,
      rx: 4, fill: d.color || "#1f6f9f" }));
    s.appendChild(el("text", { x: padL + bw + 6, y: y + rowH / 2 + 4, "font-size": 12,
      fill: "#33475b" }, opts.fmt ? opts.fmt(d.value) : d.value));
  });
  container.appendChild(s);
}

/* Area chart for hourly profile. data: [{hour, flow}] with optional night band */
function areaChart(container, data, opts = {}) {
  container.innerHTML = "";
  if (!data.length) { container.innerHTML = '<p class="hint">No data.</p>'; return; }
  const W = 520, H = 260, padL = 46, padR = 12, padT = 12, padB = 28;
  const xs = data.map(d => d.hour), ys = data.map(d => d.flow);
  const xmin = Math.min(...xs), xmax = Math.max(...xs), ymax = Math.max(...ys) * 1.1 || 1;
  const X = h => padL + ((h - xmin) / (xmax - xmin || 1)) * (W - padL - padR);
  const Y = v => H - padB - (v / ymax) * (H - padT - padB);
  const s = svgRoot(W, H);
  // night band
  if (opts.band) {
    s.appendChild(el("rect", { x: X(opts.band[0]), y: padT, width: X(opts.band[1]) - X(opts.band[0]),
      height: H - padT - padB, fill: "#f0a83a", opacity: .15 }));
  }
  // axes
  s.appendChild(el("line", { x1: padL, y1: H - padB, x2: W - padR, y2: H - padB, stroke: "#cbd6df" }));
  [0, .5, 1].forEach(t => {
    const yy = Y(ymax * t);
    s.appendChild(el("line", { x1: padL, y1: yy, x2: W - padR, y2: yy, stroke: "#eef3f7" }));
    s.appendChild(el("text", { x: padL - 6, y: yy + 4, "text-anchor": "end", "font-size": 10,
      fill: "#8798a5" }, Math.round(ymax * t)));
  });
  let dpath = `M ${X(xs[0])} ${Y(ys[0])}`;
  for (let i = 1; i < xs.length; i++) dpath += ` L ${X(xs[i])} ${Y(ys[i])}`;
  const apath = dpath + ` L ${X(xs[xs.length - 1])} ${H - padB} L ${X(xs[0])} ${H - padB} Z`;
  s.appendChild(el("path", { d: apath, fill: "#1f6f9f", opacity: .18 }));
  s.appendChild(el("path", { d: dpath, fill: "none", stroke: "#1f6f9f", "stroke-width": 2 }));
  [0, 6, 12, 18, 23].forEach(h => s.appendChild(el("text", { x: X(h), y: H - 8,
    "text-anchor": "middle", "font-size": 10, fill: "#8798a5" }, h)));
  container.appendChild(s);
}

/* Dual line: hourly flow (light) + daily MNF (red). series: [{ts,flow}], mnf:[{date,mnf}] */
function flowChart(container, series, mnf) {
  container.innerHTML = "";
  if (!series.length) { container.innerHTML = '<p class="hint">No readings.</p>'; return; }
  const W = 1040, H = 320, padL = 52, padR = 14, padT = 14, padB = 34;
  const t0 = new Date(series[0].ts).getTime();
  const t1 = new Date(series[series.length - 1].ts).getTime();
  const allV = series.map(d => d.flow).concat(mnf.map(d => d.mnf));
  const ymax = Math.max(...allV) * 1.08 || 1;
  const X = t => padL + ((t - t0) / (t1 - t0 || 1)) * (W - padL - padR);
  const Y = v => H - padB - (v / ymax) * (H - padT - padB);
  const s = svgRoot(W, H);
  s.appendChild(el("line", { x1: padL, y1: H - padB, x2: W - padR, y2: H - padB, stroke: "#cbd6df" }));
  [0, .5, 1].forEach(t => {
    const yy = Y(ymax * t);
    s.appendChild(el("line", { x1: padL, y1: yy, x2: W - padR, y2: yy, stroke: "#eef3f7" }));
    s.appendChild(el("text", { x: padL - 6, y: yy + 4, "text-anchor": "end", "font-size": 10,
      fill: "#8798a5" }, Math.round(ymax * t)));
  });
  let fp = "";
  series.forEach((d, i) => { const x = X(new Date(d.ts).getTime()), y = Y(d.flow);
    fp += (i ? " L " : "M ") + x + " " + y; });
  s.appendChild(el("path", { d: fp, fill: "none", stroke: "#1f6f9f", "stroke-width": 1, opacity: .8 }));
  if (mnf.length) {
    let mp = "";
    mnf.forEach((d, i) => { const x = X(new Date(d.date + "T03:00:00").getTime()), y = Y(d.mnf);
      mp += (i ? " L " : "M ") + x + " " + y; });
    s.appendChild(el("path", { d: mp, fill: "none", stroke: "#c0392b", "stroke-width": 2.4 }));
  }
  // legend
  s.appendChild(el("rect", { x: W - 220, y: 8, width: 14, height: 3, fill: "#1f6f9f" }));
  s.appendChild(el("text", { x: W - 202, y: 13, "font-size": 11, fill: "#5b6b78" }, "Hourly flow"));
  s.appendChild(el("rect", { x: W - 120, y: 8, width: 14, height: 3, fill: "#c0392b" }));
  s.appendChild(el("text", { x: W - 102, y: 13, "font-size": 11, fill: "#5b6b78" }, "Daily MNF"));
  container.appendChild(s);
}
