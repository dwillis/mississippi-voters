// Choropleth rendering for the msvoters site. No map library and no build
// step: scripts/build_geo.sh already projected the boundary coordinates, so
// this only has to de-quantize them and fit them into an SVG viewBox.
"use strict";

// --- TopoJSON ---------------------------------------------------------------

// Decode a TopoJSON object into [{props, rings}]. Arcs are delta-encoded
// integers plus a transform; shared arcs are referenced by index, and a
// negative index means "that arc, reversed".
function topoDecode(topo, objectName) {
  const t = topo.transform;
  const arcs = topo.arcs.map((arc) => {
    let x = 0, y = 0;
    return arc.map(([dx, dy]) => {
      x += dx; y += dy;
      return t ? [x * t.scale[0] + t.translate[0], y * t.scale[1] + t.translate[1]]
               : [x, y];
    });
  });
  const ring = (i) => (i < 0 ? arcs[~i].slice().reverse() : arcs[i]);
  const line = (idx) => idx.reduce(
    (pts, i, n) => pts.concat(n === 0 ? ring(i) : ring(i).slice(1)), []);
  const obj = topo.objects[objectName] || Object.values(topo.objects)[0];
  const geoms = obj.type === "GeometryCollection" ? obj.geometries : [obj];
  return geoms.map((g) => ({
    props: g.properties || {},
    rings: g.type === "Polygon" ? g.arcs.map(line)
         : g.type === "MultiPolygon" ? g.arcs.flat().map(line)
         : [],
  }));
}

// Fit every shape into a w x h box and return SVG path strings.
function topoPaths(shapes, w, h, pad = 4) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const s of shapes) for (const r of s.rings) for (const [x, y] of r) {
    if (x < x0) x0 = x; if (x > x1) x1 = x;
    if (y < y0) y0 = y; if (y > y1) y1 = y;
  }
  const k = Math.min((w - 2 * pad) / (x1 - x0), (h - 2 * pad) / (y1 - y0));
  const ox = pad + ((w - 2 * pad) - k * (x1 - x0)) / 2;
  const oy = pad + ((h - 2 * pad) - k * (y1 - y0)) / 2;
  const px = (x) => (ox + k * (x - x0)).toFixed(1);
  const py = (y) => (oy + k * (y1 - y)).toFixed(1);  // projected y is north-up
  return shapes.map((s) => ({
    props: s.props,
    d: s.rings.map((r) => "M" + r.map(([x, y]) => px(x) + "," + py(y)).join("L") + "Z").join(""),
  }));
}

// --- Colour -----------------------------------------------------------------

// Ramps live in site.css so light and dark swap in one place.
const ramp = (name) => css(name).split(/\s+/).filter(Boolean);

// Quantile of |value| that the diverging domain is anchored on.
const DIVERGING_CLIP = 0.98;

// Binned, not continuous: easier to read and to legend. A diverging scale is
// forced symmetric about zero, so a colour means the same magnitude on either
// side. Expects an odd-length ramp with a neutral middle step.
function binScale(values, colors, diverging) {
  const v = values.filter((x) => x != null && isFinite(x)).sort((a, b) => a - b);
  const nodata = css("--map-nodata");
  if (!v.length) return { colors, bins: [], diverging, color: () => nodata };
  let bins;
  if (diverging) {
    // Anchor the domain on a high quantile of |value|, not the maximum: one
    // outlier district would otherwise push every other unit into the neutral
    // middle bin and blank the map. Anything beyond it saturates the end bins,
    // which the legend already reads as "<= first" and "> last".
    const abs = v.map(Math.abs).sort((a, b) => a - b);
    const m = abs[Math.floor(DIVERGING_CLIP * (abs.length - 1))]
              || abs[abs.length - 1] || 1;
    const n = (colors.length - 1) / 2;
    bins = [];
    for (let i = n; i >= 1; i--) bins.push(-m * i / (n + 1));
    for (let i = 1; i <= n; i++) bins.push(m * i / (n + 1));
  } else {
    bins = Array.from({ length: colors.length - 1 },
      (_, i) => v[Math.floor(((i + 1) / colors.length) * (v.length - 1))]);
  }
  return {
    colors, bins, diverging,
    color: (x) => {
      if (x == null || !isFinite(x)) return nodata;
      let i = 0;
      while (i < bins.length && x > bins[i]) i++;
      return colors[Math.min(i, colors.length - 1)];
    },
  };
}

// --- Drawing ----------------------------------------------------------------

// Every path carries a <title>, so identity is never colour-alone, and is
// focusable, so the map is keyboard-reachable. A sorted table alongside it
// (see maps.html) is the non-visual route to the same numbers.
function drawMap(svg, paths, keyOf, valueOf, scale, labelOf, onPick) {
  svg.setAttribute("viewBox", "0 0 " + svg.dataset.w + " " + svg.dataset.h);
  svg.innerHTML = paths.map((p) => {
    const k = keyOf(p.props);
    return '<path d="' + p.d + '" fill="' + scale.color(valueOf(k)) + '"' +
           ' data-k="' + esc(k) + '" tabindex="0" role="img">' +
           "<title>" + esc(labelOf(k)) + "</title></path>";
  }).join("");
  const pick = (e) => {
    const el = e.target.closest("path");
    if (el) onPick(el.dataset.k);
  };
  svg.addEventListener("mousemove", pick);
  svg.addEventListener("focusin", pick);
  svg.addEventListener("mouseleave", () => onPick(null));
}

function drawLegend(el, scale, fmt) {
  const edges = scale.bins.map(fmt);
  el.innerHTML = scale.colors.map((c, i) =>
    '<span class="sw"><i style="background:' + c + '"></i>' +
    '<b>' + (i === 0 ? "≤ " + edges[0]
            : i === scale.colors.length - 1 ? "> " + edges[edges.length - 1]
            : "≤ " + edges[i]) + '</b></span>').join("") +
    '<span class="sw"><i style="background:' + css("--map-nodata") + '"></i><b>no data</b></span>';
}
