// The plan seen from right above, drawn as the live map of footprint-map draws it (MIT, same author): each thing by its form and what it
// is made of. A whole SVG file as text and the place it covers: a page shows it as one picture, which costs a browser less than its hundreds of
// pieces. elements: those of the plan; W, H: its size, drawn past when they go past it; look: the colours; fine: whether to draw what is only seen from close; views: the models seen from above (things.py).
function dressed(elements, W, H, look, fine, views = VIEWS) {
  const el = (tag, attrs = {}, to) => { const e = { tag, attrs, kids: [] }; to?.kids.push(e); return e };
  const safe = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const text = e => !fine && /\bfine\b/.test(e.attrs.class) ? "" : `<${e.tag}${Object.entries(e.attrs).map(([k, v]) => v == null ? "" : ` ${k}="${safe(v)}"`).join("")}>${e.kids.map(text).join("")}</${e.tag}>`;
  const lerp = (a, b, f) => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f], pts = P => P.map(p => p.map(v => +v.toFixed(2)).join(",")).join(" ");
  const round = P => { const X = P.map(p => p[0]), Y = P.map(p => p[1]); return [Math.min(...X), Math.min(...Y), Math.max(...X), Math.max(...Y)] };
  const area = P => Math.abs(P.reduce((v, p, i) => { const q = P[(i + 1) % P.length]; return v + p[0] * q[1] - q[0] * p[1] }, 0));
  const inside = (P, x, y) => P.reduce((r, a, i) => { const b = P[(i + 1) % P.length]; return (a[1] > y) !== (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0] ? !r : r }, false);
  const outline = s => {
    if (s.form === "points") return s.points;
    const a = (s.angle_deg || 0) * Math.PI / 180, c = Math.cos(a), n = Math.sin(a), l = s.length_m / 2, w = s.width_m / 2;
    return (s.form === "rectangle" ? [[-l, -w], [l, -w], [l, w], [-l, w]] : [...Array(24).keys()].map(i => [l * Math.cos(i * Math.PI / 12), w * Math.sin(i * Math.PI / 12)])).map(([p, q]) => [s.x + p * c - q * n, s.y + p * n + q * c]);
  };
  const E = elements.filter(e => e.look !== "invisible").sort((a, b) => RANK[a.does] - RANK[b.does]).map(e => ({ ...e, points: outline(e.shape), round: e.shape.form === "ellipse", crown: e.crown && { points: outline(e.crown), round: e.crown.form === "ellipse" }, roof: e.roof && { form: "flat", ...e.roof, over: outline(e.roof.over || e.shape), panels: (e.roof.panels || []).map(outline) } }));
  const middleOf = P => [P.reduce((v, p) => v + p[0], 0) / P.length, P.reduce((v, p) => v + p[1], 0) / P.length];
  // Places spread evenly over a tile, a third number from 0 to 1 with each: always the same ones, so that nothing moves from one look to the next.
  const MANY = 1000, few = n => Math.max(1, Math.min(MANY, Math.round(n))); // pieces drawn in one thing, at most: those of a very large one lie further apart
  const spread = (n, w, h, from = 1) => Array.from({ length: few(n) }, (_, i) => [(i + from) * .7548777 % 1 * w, (i + from) * .5698403 % 1 * h, (i + from) * .618034 % 1]);
  // What crosses an edge of a tile comes in again by the other one: no seam.
  const wrapped = (x, y, r, w, h) => [-w, 0, w].flatMap(a => [-h, 0, h].map(b => [x + a, y + b])).filter(([x, y]) => x > -r && x < w + r && y > -r && y < h + r);
  const mm = v => +v.toFixed(3), box = (x, y, w, h) => `M${mm(x)} ${mm(y)}h${mm(w)}v${mm(h)}h${mm(-w)}z`;
  const disc = (x, y, r) => `M${mm(x - r)} ${mm(y)}a${mm(r)} ${mm(r)} 0 1 0 ${mm(2 * r)} 0a${mm(r)} ${mm(r)} 0 1 0 ${mm(-2 * r)} 0`;
  // A texture for each material, told from the others by its form, not its colour alone. Quiet: people, ways and cars come first.
  // `fine` is left out from afar, where a `joint` is drawn wider instead: what stays is enough to know the material.
  function patterns(defs) {
    let w, h, at;
    const tile = (id, x, y) => { w = x; h = y; at = el("pattern", { id: "t-" + id, width: mm(w), height: mm(h), patternUnits: "userSpaceOnUse" }, defs) };
    const fill = (c, o, d) => el("path", { class: c, d, "fill-opacity": o, "stroke-width": 0 }, at), line = (c, o, width, d) => el("path", { class: c, d, "stroke-width": width, "stroke-opacity": o }, at);
    const discs = (c, o, n, r1, r2, from, dx = 0) => fill(c, o, spread(n, w, h, from).flatMap(([x, y, z]) => { const r = r1 + (r2 - r1) * z; return wrapped(x + dx * r, y + dx * r, r, w, h).map(p => disc(...p, r)) }).join(""));
    // Rows of things a by b, each row half a thing further: planks, slabs, slates. Some are darker or lighter.
    const rows = (id, a, b, n, m, width, o, tone, toned) => {
      tile(id, a * n, b * m);
      for (const [c, from] of [["deep", 1], ["lit", 50]]) fill(c, tone, spread(toned, n, m, from).map(([x, y]) => [Math.floor(x) * a + (Math.floor(y) % 2) * a / 2, Math.floor(y) * b]).flatMap(([x, y]) => [box(x, y, a, b), ...(x + a > w + .001 ? [box(x - w, y, a, b)] : [])]).join(""));
      let d = ""; for (let i = 0; i < m; i++) { d += `M0 ${mm(i * b)}H${mm(w)}`; for (let j = 0; j < n; j++) d += `M${mm((j + (i % 2 ? .5 : 0)) * a)} ${mm(i * b)}v${mm(b)}` }
      line("l-deep " + (b < .3 ? "fine" : "joint"), o, width, d);
    };
    const blades = (n, from) => spread(n, w, h, from).map(([x, y, z]) => `M${mm(x)} ${mm(y)}l${mm(.05 + .08 * z)} -.2m.05 .2l.13 -.14`).join("");
    tile("grass", 6.1, 5.3); discs("deep", .06, 34, .1, .26, 1); discs("lit", .08, 26, .09, .22, 200); line("l-deep fine", .16, .04, blades(20, 9)); line("l-lit fine", .3, .04, blades(20, 80));
    for (const id of ["gravel", "gravel_dark"]) { tile(id, 1.3, 1.2); discs("deep", .16, 60, .02, .04, 1); discs("lit", .24, 50, .018, .036, 90); discs("deep fine", .18, 60, .01, .02, 200) }
    tile("earth", 2.7, 2.3); discs("deep", .09, 14, .08, .2, 1); discs("deep fine", .2, 40, .02, .05, 30); discs("lit fine", .2, 26, .02, .045, 90);
    tile("bed", 2.7, 2.3); discs("deep", .16, 13, .13, .27, 1, .3); discs("f-leaves", 1, 13, .13, .27, 1); discs("lit", .2, 13, .06, .13, 1, -.5); for (const [i, c] of ["f-bloom", "f-bloom2", "f-bloom3"].entries()) discs(c, .9, 6, .035, .06, 30 + 9 * i); discs("deep fine", .18, 12, .02, .045, 90);
    tile("flowers", 1.1, .9); for (const [i, c] of ["f-bloom", "f-bloom2", "f-bloom3"].entries()) discs(c, .95, 5, .04, .07, 30 + 9 * i);
    tile("crops", 2.1, 1.4); // two rows of vegetables, a furrow between
    fill("deep", .13, box(0, .02, w, .16) + box(0, .72, w, .16)); fill("f-leaves", 1, [0, .7].flatMap((y, k) => spread(6, 1, .1, k * 9 + 1).flatMap(([, j, z], i) => wrapped((i + k / 2) * .35, y + .4 + j, .2, w, h).map(p => disc(...p, .14 + .06 * z)))).join("")); fill("lit fine", .2, [.36, 1.06].flatMap((y, k) => [0, 1, 2, 3, 4, 5].map(i => disc((i + .15 + k / 2) * .35, y, .06))).join(""));
    tile("asphalt", 2.9, 2.6); discs("deep", .05, 34, .05, .12, 300); discs("deep fine", .2, 80, .012, .03, 1); discs("lit fine", .28, 60, .012, .028, 200);
    tile("concrete", 4, 4); fill("deep", .035, box(0, 0, 2, 2) + box(2, 2, 2, 2)); discs("deep fine", .16, 90, .012, .028, 60); line("l-deep joint", .24, .04, "M0 0H4M0 2H4M0 0V4M2 0V4"); // poured in panels
    rows("paving", .9, .6, 4, 4, .035, .22, .04, 4); rows("setts", .26, .14, 10, 14, .022, .26, .09, 34);
    rows("wood", 1.7, .2, 2, 8, .024, .38, .08, 4); line("l-deep fine", .16, .015, spread(14, w, 16, 7).map(([x, y]) => `M${mm(Math.min(x, w - .6))} ${mm(Math.floor(y) * .1 + .06)}h.5`).join(""));
    rows("slate", .34, .26, 8, 8, .022, .3, .07, 14); rows("shingle", .52, .3, 6, 6, .035, .3, .12, 10);
    tile("logs", 2.08, 1.2); // side by side, two rows deep
    const logs = [0, .6].flatMap((y, k) => { let x = 0; return [...Array(8).keys()].map(i => { const z = [.2, .32, .24, .3, .22, .28, .3, .22][(i + 3 * k) % 8], log = [x, y, z, (i + 3 * k) % 4]; x += z; return log }) });
    for (const [o, tone] of [[.12, 0], [.28, 1]]) fill("deep", o, logs.filter(l => l[3] === tone).map(([x, y, z]) => box(x, y, z, .6)).join(""));
    fill("lit", .2, logs.map(([x, y, z]) => box(x + z * .28, y + .03, z * .26, .54)).join("")); line("l-deep", .5, .03, logs.map(([x, y]) => `M${mm(x)} ${y}v.6`).join(""));
    line("l-deep joint", .5, .06, "M0 0H2.08M0 .6H2.08");
    tile("stone", 2.7, 2.4); fill("deep", .3, box(0, 0, w, h)); // stones of any form, close to one another: each keeps what is nearer to it than to the next
    { const all = spread(13, w, h, 3).map(([x, y, z], i) => [x + .16 * Math.sin(7 * i), y + .16 * Math.cos(11 * i), z]), near = all.flatMap(([x, y, z]) => [-w, 0, w].flatMap(a => [-h, 0, h].map(b => [x + a, y + b, z])));
      const cells = [];
      for (const [x, y, z] of near) {
        if (x < -.9 || x > w + .9 || y < -.9 || y > h + .9) continue;
        let P = [[x - 1, y - 1], [x + 1, y - 1], [x + 1, y + 1], [x - 1, y + 1]];
        for (const [u, v] of near) {
          const l = Math.hypot(u - x, v - y), past = q => ((q[0] - x) * (u - x) + (q[1] - y) * (v - y)) / l - l / 2 + .05; if (!l || l > 3) continue;
          P = P.flatMap((p, i) => { const q = P[(i + 1) % P.length], a = past(p), b = past(q); return [...(a <= 0 ? [p] : []), ...(a * b < 0 ? [lerp(p, q, a / (a - b))] : [])] });
        }
        cells.push([z, "M" + P.map(p => p.map(mm).join(" ")).join("L") + "z"]);
      }
      const some = f => cells.filter(c => f(c[0])).map(c => c[1]).join("");
      el("path", { class: "f-stone", "stroke-width": .04, d: some(() => true) }, at); fill("lit", .11, some(z => z > .65)); fill("deep", .08, some(z => z < .35)); }
    tile("mesh", .5, .5); line("l-lit", .5, .03, "M0 0L.5 .5M.5 0L0 .5");
    tile("glass", .7, 1.1); fill("lit", .22, "M.12 1.1L.42 0H.58L.28 1.1z"); line("l-lit joint", .7, .05, "M0 0V1.1M0 0H.7");
    tile("metal", .3, 1); fill("deep", .16, box(.02, 0, .09, 1)); fill("lit", .3, box(.13, 0, .07, 1)); // ribs
    tile("tarp", 2.2, 1.5); // folds
    for (const [c, o, y] of [["l-deep", .12, 0], ["l-lit", .45, .07]]) line(c, o, .06, [.2, .57, .95, 1.32].map((v, i) => `M0 ${mm(v + y)}q.55 ${i % 2 ? .1 : -.13} 1.1 0t1.1 0`).join(""));
    tile("water", 2.6, 2); discs("deep", .05, 4, .3, .6, 1); line("l-lit", .42, .05, "M.2 .4q.2 -.16 .4 0t.4 0M1.5 .9q.2 -.16 .4 0t.4 0M.5 1.5q.2 -.16 .4 0t.4 0");
    tile("pool", .5, .5); line("l-lit", .2, .03, "M0 0H.5M0 0V.5"); // its tiles, under the water
    tile("leaves", 2.3, 1.9); // tufts, each lit on one side
    for (const [c, o, by, size] of [["deep", .13, .25, 1], ["f-leaves", 1, 0, .92], ["lit", .1, -.22, .6]]) fill(c, o, [[.4, .45, .34], [1.15, .3, .26], [1.8, .7, .36], [.95, 1.05, .32], [.3, 1.35, .24], [1.55, 1.5, .3]].map(([x, y, r]) => disc(x + r * by, y + r * by, r * size)).join(""));
    discs("deep fine", .2, 34, .02, .05, 1); discs("lit fine", .22, 34, .02, .045, 70);
  }
  let laid = 0;
  function laying(look, from, turn, to) { const id = "u" + laid++; el("pattern", { id, href: "#t-" + look, patternTransform: `translate(${from}) rotate(${turn.toFixed(1)})` }, to); return `url(#${id})` } // a texture set along a side
  function dress(e, to) {
    if (e.crown) e = { ...e, look: "logs", thing: null, colour: null }; // its trunk
    const P = e.points, f = e.colour ? "c-" + e.colour.slice(1) : `f-${e.look}`, d = "M" + P.map(p => p.map(v => +v.toFixed(3)).join(" ")).join("L") + (e.does === "line" ? "" : "z"), add = (c, more = {}, at = to) => el("path", { class: c, d, ...more }, at);
    const big = P.map((p, i) => [p, P[(i + 1) % P.length]]).sort((a, b) => Math.hypot(b[1][0] - b[0][0], b[1][1] - b[0][1]) - Math.hypot(a[1][0] - a[0][0], a[1][1] - a[0][1]))[0]; // its longest side: slabs and planks follow it
    const turn = Math.atan2(big[1][1] - big[0][1], big[1][0] - big[0][0]) * 180 / Math.PI, wide = Math.sqrt(area(P) / 2);
    const texture = look => { add("texture", { fill: laying(look, big[0], turn, to) }) };
    const shadow = (by, more = {}) => add("shadow" + (e.does === "line" ? " line" : ""), { transform: `translate(${.7 * by} ${by})`, "stroke-width": 0, ...more });
    if (e.beyond) { add("street"); return texture("asphalt") }
    if (e.does === "line") {
      // A dash of no length with a round end is a dot: the posts of a fence, the bumps of a hedge.
      const [w, post, every] = { leaves: [.6, .95, .55], mesh: [.07, .2, 2] }[e.look] || [.14, .26, 2];
      shadow(e.look === "leaves" ? .25 : .1, { "stroke-width": w, "stroke-dasharray": "none" });
      add(f + " line", { "stroke-width": w }); if (e.look === "wood") add("l-deep line fine", { "stroke-width": w, "stroke-opacity": .35, "stroke-dasharray": ".03 .27", "stroke-linecap": "butt" }); return add(f + " line" + (e.look === "leaves" ? "" : " fine"), { "stroke-width": post, "stroke-dasharray": `0 ${every}` });
    }
    if (e.look === "steps") { // stepping stones, left then right, on whatever is under them. shortcut: a straight strip, a bent one needs an area for each part
      const { x, y, l, w } = laidOut(P, turn), n = few(l / .5), g = el("g", { transform: `translate(${mm(x)} ${mm(y)}) rotate(${turn.toFixed(1)})` }, to), r = Math.min(.23, w * .28);
      const all = [...Array(n).keys()].map(i => [(i + .5) * l / n - l / 2, (i % 2 ? 1 : -1) * (w / 2 - r)]), stones = by => all.map(([a, b], i) => disc(a, b, by * r * (.94 + .12 * (i * .618 % 1)))).join("");
      el("path", { class: "f-earth", "stroke-width": 0, "fill-opacity": .55, d: stones(1.3) }, g); return el("path", { class: "f-steps", "stroke-width": 0, d: stones(1) }, g);
    }
    if (e.does === "ground" || e.does === "movable") { add(f, { "stroke-width": 0, ...(e.does === "movable" ? { "fill-opacity": .6 } : {}) }); return texture(e.look) }
    if (e.thing === "shed" && P.length === 4) { shadow(.35); return roof({ form: "gable", over: P, panels: [] }, f, to) }
    if (views[e.thing]) return modelled(e, views[e.thing], f, to);
    if (THINGS[e.thing]) return object(e, f, turn, shadow, to);
    if (e.look === "leaves") { // a tree when round, else a hedge or a bush: its edge is made of bumps
      const bump = Math.min(.9, Math.max(.12, wide * .42)), edge = { "stroke-width": bump, "stroke-dasharray": `0 ${bump * .62}` };
      if (e.does !== "covered") shadow(e.does === "closed" ? Math.min(.55, .2 + wide * .2) : .1, edge);
      const g = el("g", e.does === "covered" ? { class: "over" } : {}, to);
      add(f, edge, g); if (!e.round) return texture("leaves");
      const [x, y] = middleOf(P), r = wide / 1.25;
      for (const [a, b, c, k, o] of [[.2, .28, .62, "deep", .13], [-.18, -.2, .72, "lit", .1], [-.34, -.36, .36, "lit", .13]]) el("circle", { class: k, cx: x + a * r, cy: y + b * r, r: c * r, "fill-opacity": o }, g);
      return;
    }
    if (e.look === "water") {
      if (e.does === "closed") shadow(.12);
      if (e.does === "closed") { // a pool: its edge and its tiles
        const rim = Math.min(.3, wide * .16); add("f-paving", { "stroke-width": rim }); add(f, { "stroke-width": 0 }); texture("pool"); add("l-deep", { "stroke-width": rim * .7, "stroke-opacity": .16 }); return texture("water");
      }
      const edge = P.reduce((v, p, i) => { const q = P[(i + 1) % P.length]; return v + Math.hypot(q[0] - p[0], q[1] - p[1]) }, 0);
    if (edge ** 2 > 14 * area(P)) { // a stream: its banks, a few stones along them, and the way it flows
      add("f-earth", { "stroke-width": .9 }); add("deep", { stroke: "#24302a", "stroke-width": .35, "fill-opacity": .1, "stroke-opacity": .25, style: "stroke:#24302a" }); add(f, { "stroke-width": 0 }); texture("water");
      const around = P.flatMap((p, i) => { const q = P[(i + 1) % P.length], n = Math.min(Math.ceil(MANY / P.length), few(Math.hypot(q[0] - p[0], q[1] - p[1]) / .8)); return [...Array(n).keys()].map(k => lerp(p, q, k / n)) });
      return el("path", { class: "f-stone", "stroke-width": .02, style: "stroke:#8f9187", d: around.map(([x, y], i) => { const k = (i * .618034) % 1; return k < .55 ? disc(x + .3 * Math.sin(5 * i), y + .3 * Math.cos(7 * i), .1 + .25 * k) : "" }).join("") }, to);
    }
    // A pond: stones all around, and what floats on it.
      const stone = Math.min(.5, wide * .2), [x, y] = middleOf(P), w = wide * .3;
      add("l-deep", { "stroke-width": stone * 1.15, "stroke-opacity": .35 }); add(f, { "stroke-width": 0 }); add("deep", { "fill-opacity": .1 }); texture("water");
      for (const [size, k] of [[1.05, 0], [.78, 1]]) add("f-stone line", { "stroke-width": mm(stone * size), "stroke-dasharray": `0 ${mm(stone * 2)}`, "stroke-dashoffset": mm(-stone * k) });
      return el("path", { class: "f-leaves", "stroke-width": 0, d: [[-.7, -.5, .2], [-.35, -.75, .14], [.75, .55, .18]].map(([a, b, r]) => `M${mm(x + a * w)} ${mm(y + b * w)}l${mm(r * w)} ${mm(-r * w * .4)}a${mm(r * w * 1.08)} ${mm(r * w * 1.08)} 0 1 1 ${mm(-r * w * .3)} ${mm(-r * w * .6)}z`).join("") }, to);
    }
    if (e.does === "go_around" && e.look === "stone") { // a rockery, or a border when it is narrow: its stones one by one
      const { x, y, l, w } = laidOut(P, turn), c = Math.cos(turn * Math.PI / 180), s = Math.sin(turn * Math.PI / 180), n = few(l / w), [x0, y0, x1, y1] = round(P);
      const all = P.length === 4 && w < .5 ? [...Array(n).keys()].map(i => { const u = (i + .5) * l / n - l / 2, z = i * .618034 % 1; return [x + u * c, y + u * s, w / 2 * (.8 + .3 * z), z] })
        : spread(Math.ceil((x1 - x0) * (y1 - y0) / .09), x1 - x0, y1 - y0).map(([u, v, z]) => [x0 + u, y0 + v, .12 + .13 * z, z]).filter(([u, v]) => inside(P, u, v));
      if (all.length > n) add("f-earth", { "stroke-width": 0 });
      const some = (k, by) => all.map(([u, v, r, z]) => "M" + [...Array(7).keys()].map(i => { const a = i * 2 * Math.PI / 7 + z * 6, q = k * r * (.86 + .14 * Math.sin(7 * i + 9 * z)); return `${mm(u - by * r + 1.1 * q * Math.cos(a))} ${mm(v - by * r + q * Math.sin(a))}` }).join("L") + "z").join("");
      el("path", { class: "f-stone", style: "stroke:#7d7f76", "stroke-width": .025, d: some(1, 0) }, to); return el("path", { class: "lit", "fill-opacity": .28, d: some(.55, .14) }, to);
    }
    if (e.does === "go_around") { add(f, { "stroke-width": .08 }); return texture(e.look === "earth" ? "bed" : e.look) } // a bed and what grows in it
    if (e.does === "covered") { // a frame one walks under: it hides nothing
      add(f, { "fill-opacity": .12, "stroke-width": .12 }); const id = "u" + laid++, p = el("pattern", { id, width: .55, height: .55, patternUnits: "userSpaceOnUse", patternTransform: `translate(${big[0]}) rotate(${turn.toFixed(1)})` }, to);
      el("rect", { class: f, "stroke-width": 0, width: .14, height: .55 }, p); return add("", { fill: `url(#${id})`, "fill-opacity": .85 });
    }
    shadow(e.does === "enclosed" ? .55 : Math.min(.3, .08 + wide * .14));
    if (e.does === "enclosed" && !e.roof && P.length === 4 && e.look !== "mesh") return roof({ form: e.look === "building" ? "hip" : "gable", over: P, panels: [] }, f, to);
    add(f, { "stroke-width": .08 });
    if (e.look === "earth" && wide > .15) { // a pot or a planter: what grows shows inside
      const [x, y] = middleOf(P); return el("path", { class: "f-leaves", d, "stroke-width": wide * .16, "stroke-dasharray": `0 ${wide * .15}`, transform: `translate(${x} ${y}) scale(.68) translate(${-x} ${-y})` }, to), add("texture", { fill: laying("flowers", big[0], turn, to), transform: `translate(${x} ${y}) scale(.68) translate(${-x} ${-y})` });
    }
    if (e.look === "logs" && e.round) { // one alone is a stump: its rings
      const [x, y] = middleOf(P); return el("path", { class: "l-deep", "stroke-width": mm(wide * .04), "stroke-opacity": .4, d: [.12, .24, .36].map(r => disc(x, y, r * wide)).join("") + `M${x} ${y}l${mm(wide * .4)} ${mm(wide * .2)}` }, to);
    }
    if (e.look === "stone" && e.round) { // a boulder: uneven, lit from above
      const { x, y, l, w } = laidOut(P, turn), g = el("g", { transform: `translate(${mm(x)} ${mm(y)}) rotate(${turn.toFixed(1)})` }, to), ring = (k, by) => "M" + [...Array(9).keys()].map(i => { const a = i * 40 * Math.PI / 180, r = k * (.86 + .14 * Math.sin(7 * i + 5 * x + 3 * y)); return `${mm(r * l / 2 * Math.cos(a) - by * l)} ${mm(r * w / 2 * Math.sin(a) - by * w)}` }).join("L") + "z";
      to.kids.splice(to.kids.length - 2, 1); el("path", { class: f, "stroke-width": .02, d: ring(1, 0) }, g); el("path", { class: "lit", "fill-opacity": .22, d: ring(.68, .06) }, g); return el("path", { class: "lit", "fill-opacity": .25, d: ring(.34, .1) }, g);
    }
    if (wide > .3) texture(e.look === "building" ? "concrete" : e.look);
    add("l-lit", { "stroke-width": .05, "stroke-opacity": .25 });
    if (e.roof) roof(e.roof, e.roof.cover ? "c-" + e.roof.cover : f, to);
  }
  // What a thing is, when the plan says it: drawn from above, x along its length `l`, y across `w`, in its own material `f`.
  // d: a rounded block of this class; the seats look at the closest table.
  const seat = (d, f, l, w, soft) => { d(f, -l / 2, -w / 2, l, w, .08); if (soft) d("f-tarp", -l * .25, -w * .34, l * .7, w * .68, .08, .9); d("deep", -l / 2, -w / 2, l * .22, w, .06, .35); if (soft) for (const y of [-w / 2, w * .34]) d("deep", -l / 2, y, l * .9, w * .16, .05, .25) };
  const THINGS = {
    table: (d, f, l, w) => { d(f, -l / 2, -w / 2, l, w, .09); d("fill:look", -l / 2 + .05, -w / 2 + .05, l - .1, w - .1, .06); d("lit", -l / 2 + .05, -w / 2 + .05, l - .1, w - .1, .06, .22) },
    chair: (d, f, l, w) => seat(d, f, l, w), armchair: (d, f, l, w) => seat(d, f, l, w, true),
    chest: (d, f, l, w) => { d(f, -l / 2, -w / 2, l, w, .05); d("lit", -l / 2 + .05, -w / 2 + .05, l - .1, w * .55, .03, .2); d("deep", -l / 2, w * .28, l, .03, 0, .4); d("f-metal", -.06, w * .24, .12, .1, .02) },
    cabinet: (d, f, l, w) => { d(f, -l / 2, -w / 2, l, w, .03); d("lit", -l / 2 + .05, -w / 2 + .05, l - .1, w - .22, .02, .25); d("deep", -l / 2, w / 2 - .09, l, .03, 0, .45); d("deep", -.012, w / 2 - .08, .024, .08, 0, .7) },
    tunnel: (d, f, l, w) => { d("f-crops", -l / 2, -w / 2, l, w, .1); if (f !== "f-crops") for (const y of [-.22, .22]) for (let x = -l / 2 + .2; x < l / 2 - .1; x += Math.max(.3, l / MANY)) d("f-leaves", x - .11, y * w - .11, .22, .22, .11); if (f === "f-crops") d("fill:look", -l / 2, -w / 2, l, w, 0); else d(f, -l / 2, -w / 2, l, w, .1, .55); const n = Math.max(2, few(l / .5)); for (let i = 0; i <= n; i++) d("lit", -l / 2 + i * (l - .05) / n, -w / 2, .05, w, 0, .75); d("lit", -l / 2, -w * .16, l, w * .14, .03, .4) },
    conifer: (d, f, l, w) => { const r = Math.min(l, w) / 2; for (const [k, a] of [[1.12, 0], [.8, 12], [.48, 5]]) for (let i = 0; i < 15; i++) { d(k < .5 ? "lit" : "f-leaves", 0, -r * .13 * k, r * k, r * .26 * k, r * .13, k < .5 ? .1 : 1, `rotate(${a + 24 * i})`); if (k === .8) d("deep", r * .1, -.012, r * .9, .024, 0, .3, `rotate(${a + 24 * i})`) } },
    ivy_tree: (d, f, l, w) => { const r = Math.min(l, w) / 2; d("f-leaves", -r * .8, -r * .8, 1.6 * r, 1.6 * r, r * .8); d("deep", -r * .8, -r * .8, 1.6 * r, 1.6 * r, r * .8, .3); for (let i = 0; i < 24; i++) { const z = i * .618034 % 1, q = r * (.3 + .16 * z), at = r * (.95 - .3 * (i % 3)) - q; d("f-leaves", at, -q, 2 * q, 2 * q, q, .9, `rotate(${mm(137.5 * i)})`); d(i % 2 ? "deep" : "lit", at + q * .3, -q * .7, q * 1.4, q * 1.4, q * .7, .13, `rotate(${mm(137.5 * i)})`) } },
    fruit_tree: (d, f, l, w) => { const r = Math.min(l, w) / 2; d(f, -r * .5, -r * .5, r, r, r / 2); for (let i = 0; i < 8; i++) d(f, r * .2, -r * .45, r * .95, r * .9, r * .45, 1, `rotate(${45 * i})`); d("lit", -r * .7, -r * .75, r, r, r / 2, .16); for (const [x, y, z] of spread(Math.round(6 + 8 * r), 1.6 * r, 1.6 * r)) { const q = Math.min(r, 1.2) * (.07 + .05 * z); d("f-fruit", x - .8 * r - q, y - .8 * r - q, 2 * q, 2 * q, q) } },
  };
  // The middle, the length and the width of an area, along this direction.
  function laidOut(P, turn) {
    const c = Math.cos(turn * Math.PI / 180), s = Math.sin(turn * Math.PI / 180), [u1, v1, u2, v2] = round(P.map(([x, y]) => [x * c + y * s, y * c - x * s])), u = (u1 + u2) / 2, v = (v1 + v2) / 2;
    return { x: u * c - v * s, y: u * s + v * c, l: u2 - u1, w: v2 - v1 };
  }
  function object(e, f, turn, shadow, to) {
    let { x, y, l, w } = laidOut(e.points, turn);
    if (e.thing === "chair" || e.thing === "armchair") {
      const far = q => { const m = middleOf(q.points); return Math.hypot(m[0] - x, m[1] - y) }, near = E.filter(q => q.thing === "table").sort((a, b) => far(a) - far(b))[0];
      if (near && far(near) < 3) { // straight to its closest edge, not to its middle: chairs along a long table stay side by side
        const Q = near.points, [px, py] = Q.map((a, i) => { const b = Q[(i + 1) % Q.length], k = Math.max(0, Math.min(1, ((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2))); return lerp(a, b, k) }).sort((a, b) => Math.hypot(a[0] - x, a[1] - y) - Math.hypot(b[0] - x, b[1] - y))[0];
        const q = Math.round((Math.atan2(py - y, px - x) * 180 / Math.PI - turn) / 90); turn += 90 * q; if (q % 2) [l, w] = [w, l];
      }
    }
    shadow(Math.min(.3, .08 + Math.sqrt(l * w) * .1));
    const g = el("g", { transform: `translate(${mm(x)} ${mm(y)}) rotate(${turn.toFixed(1)})` }, to);
    THINGS[e.thing]((k, x, y, w, h, r, o = 1, transform = "") => el("rect", { x: mm(x), y: mm(y), width: mm(w), height: mm(h), rx: mm(r), "fill-opacity": o, "stroke-width": 0, ...(transform ? { transform } : {}), ...(k.startsWith("fill:") ? { class: "texture", fill: laying(e.look, [x, y], 0, g) } : { class: k }) }, g), f, l, w);
  }
  function painted(name, lit, f) { // the colour of a facet with its light; none for what has no single one
    const c = name?.match(/#\w{6}$/)?.[0] || PAINT[name ? "f-" + name : f], [to, k] = lit > 0 ? [[255, 255, 255], lit * .3] : [[36, 48, 42], -(lit || 0) * .34];
    return c && "#" + [1, 3, 5].map((i, j) => { const v = parseInt(c.slice(i, i + 2), 16); return Math.round(v + (to[j] - v) * k).toString(16).padStart(2, "0") }).join("");
  }
  // A model seen from above, put as `things.frame` puts it: `front_deg` first, else its longer side along the longer one.
  function modelled(e, { size: [L, W], seen }, f, to) {
    const P = e.points, s = e.shape, far = i => +Math.hypot(P[(i + 1) % P.length][0] - P[i][0], P[(i + 1) % P.length][1] - P[i][1]).toFixed(3), i = P.reduce((m, _, j) => far(j) > far(m) ? j : m, 0), j = (i + 1) % P.length;
    let a = s.form === "points" ? Math.atan2(P[j][1] - P[i][1], P[j][0] - P[i][0]) * 180 / Math.PI : s.angle_deg || 0, { x, y, l, w } = laidOut(P, a);
    const k = e.front_deg != null ? ((Math.round((e.front_deg - 90 - a) / 90) % 4) + 4) % 4 : +(L >= W ? w > l * 1.05 : l > w * 1.05);
    a += 90 * k; if (k % 2) [l, w] = [w, l];
    const c = Math.cos(a * Math.PI / 180) / 2, n = Math.sin(a * Math.PI / 180) / 2, at = ([u, v]) => [u * l * c - v * w * n, u * l * n + v * w * c];
    if (!fine) { // from afar, what is less than a pixel is not drawn; where a thing is made of that, a bush of small leaves, it is one shape of their mean colour
      const big = [], little = [], sum = [0, 0, 0, 0]; let wide = 0;
      for (const [look, lit, edges, rings] of seen) {
        const [near, far] = [[], []]; let m = 0;
        for (const R of rings) { const [x0, y0, x1, y1] = round(R), a = (x1 - x0) * l / 2, b = (y1 - y0) * w / 2; if (a < .075 && b < .075) { far.push(R); m += a * b } else { near.push(R); wide += a * b } }
        if (near.length) big.push([look, lit, edges, near]);
        const c = far.length && painted(look, lit, f); if (c) { little.push(...far); [1, 3, 5].forEach((i, k) => sum[k] += m * parseInt(c.slice(i, i + 2), 16)); sum[3] += m }
      }
      seen = sum[3] > wide || !big.length && sum[3] ? [...big, ["#" + sum.slice(0, 3).map(v => Math.round(v / sum[3]).toString(16).padStart(2, "0")).join(""), 0, false, little]] : big;
    }
    const fit = seen.flatMap(q => q[3].flat()).reduce((m, p) => { const [dx, dy] = at(p); return P.reduce((m, A, i) => { // smaller when a corner would go past the outline
      const B = P[(i + 1) % P.length], ex = B[0] - A[0], ey = B[1] - A[1], d = dx * ey - dy * ex, t = ((A[0] - x) * ey - (A[1] - y) * ex) / d, q = ((A[0] - x) * dy - (A[1] - y) * dx) / d; return t > 1e-9 && q >= -1e-9 && q <= 1 + 1e-9 ? Math.min(m, t) : m }, m) }, 1);
    const by = Math.min(.3, .08 + Math.sqrt(l * w) * .1), path = rings => rings.map(R => "M" + R.map(p => { const q = at(p); return `${mm(x + fit * q[0])} ${mm(y + fit * q[1])}` }).join("L") + "z").join("");
    el("path", { class: "shadow", d: path(seen.flatMap(q => q[3])), transform: `translate(${mm(.7 * by)} ${mm(by)})`, "stroke-width": 0 }, to);
    for (const [look, lit, edges, rings] of seen) {
      const d = path(rings), own = look?.match(/#\w{6}$/)?.[0], one = !fine && painted(look, lit, f), c = one || own, paint = c ? { style: `fill:${c};stroke:${c}` } : { class: look ? "f-" + look : f }; // from afar, one path with its light in its colour
      el("path", { d, ...paint, "stroke-width": .008 }, to);
      if (look === "water") el("path", { d, class: "texture", fill: laying("water", [x, y], a, to) }, to);
      if (lit && !one) el("path", { d, class: lit > 0 ? "lit" : "deep", "fill-opacity": mm(Math.abs(lit) * (lit > 0 ? .3 : .34)) }, to);
      if (edges) el("path", { d, class: "l-deep fine", "stroke-width": .012, "stroke-opacity": .3 }, to);
    }
  }
  // A roof: its slopes, each lit by the way it faces, what covers it and the solar panels on it.
  function roof(r, f, to) {
    const far = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]), half = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], O = r.over, mid = middleOf(O), way = (r.angle_deg || 0) * Math.PI / 180;
    const cover = f.slice(2), poly = (c, P, more) => el("polygon", { class: c, points: pts(P), ...more }, to);
    // The sides A-B and C-D follow the ridge, or go down with a roof of one slope.
    let [A, B, C, D] = O; const runs = (a, b) => r.angle_deg == null ? far(a, b) : Math.abs((b[0] - a[0]) * Math.cos(way) + (b[1] - a[1]) * Math.sin(way)) / far(a, b);
    if (O.length === 4 && runs(A, B) < runs(B, C)) [A, B, C, D] = [B, C, D, A];
    const turn = Math.atan2(B[1] - A[1], B[0] - A[0]) * 180 / Math.PI, lean = r.form === "lean";
    poly(f, O, { "stroke-width": .1 });
    // Rows along the ridge; ribs, panes and planks down the slope. A lean roof is set along its slope, not its ridge.
    poly("texture", O, { fill: laying({ building: "slate", sheet: "metal" }[cover] || cover, A, turn + (lean !== (cover === "wood") ? 90 : 0), to) });
    const shade = (P, dx, dy) => { const sun = -(dx * .55 + dy * .83) / (Math.hypot(dx, dy) || 1); poly(sun > 0 ? "lit" : "deep", P, { "fill-opacity": (Math.abs(sun) * (sun > 0 ? .16 : .24)).toFixed(3) }) }; // dx, dy: where the slope goes down
    if (lean) shade(O, Math.cos(way), Math.sin(way));
    else if (r.form !== "flat" && O.length === 4) {
      const l = far(A, B), hip = r.form === "gable" ? 0 : Math.min(far(B, C) / 2, l * .4) / l, n = half(B, C), m = half(D, A), R = lerp(n, m, hip), S = lerp(m, n, hip);
      for (const side of [[A, B, R, S], ...(hip ? [[B, C, R]] : []), [C, D, S, R], ...(hip ? [[D, A, S]] : [])]) { const c = half(side[0], side[1]); shade(side, c[0] - mid[0], c[1] - mid[1]) }
      if (hip) el("path", { class: "l-lit", "stroke-width": .05, "stroke-opacity": .28, d: `M${A}L${S}L${D}M${B}L${R}L${C}` }, to);
      el("path", { class: "l-lit", "stroke-width": .1, "stroke-opacity": .55, d: `M${S}L${R}` }, to);
    } else poly("l-lit", O.map(p => lerp(p, mid, .06)), { "stroke-width": .05, "stroke-opacity": .3 });
    poly("l-lit", O, { "stroke-width": .06, "stroke-opacity": .45 });
    for (let P of r.panels) { // modules of about 1.7 by 0.85 m
      if (far(P[0], P[1]) < far(P[1], P[2])) P = [P[1], P[2], P[3], P[0]];
      const [a, b, c, d] = P, n = few(far(a, b) / 1.7), m = few(far(b, c) / .85); let lines = "";
      for (let i = 1; i < n; i++) lines += `M${lerp(a, b, i / n)}L${lerp(d, c, i / n)}`;
      for (let i = 1; i < m; i++) lines += `M${lerp(a, d, i / m)}L${lerp(b, c, i / m)}`;
      poly("panel", P, { "stroke-width": .06 }); if (lines) el("path", { class: "panel fine", "stroke-width": .035, d: lines }, to);
    }
  }
  const PAINT = Object.fromEntries([...Object.entries(look).filter(([, c]) => c[0] !== "none").map(([k, [fill]]) => ["f-" + k, fill]), ...Object.entries({ brick: "#c0937c", slats: "#7d858c", timber: "#c39a66", pane: "#8fa9b8", panel: "#5d6f82", frame: "#f0f0ec" }).map(([k, c]) => ["f-" + k, c]),
    ...Object.entries({ slate: "#858d98", shingle: "#a39c92", glass: "#bfdcdc", sheet: "#f3efe4", tarp: "#e9ecee" }).map(([k, c]) => ["c-" + k, c]), ...E.map(e => e.colour).filter(Boolean).map(c => ["c-" + c.slice(1), c])]); // the colour of each class
  const root = el("g", { id: "ground" });
  patterns(el("defs", {}, root));
  for (const e of E) dress(e, el("g", {}, root));
  for (const e of E) if (e.crown) dress({ ...e, ...e.crown, crown: null }, el("g", { class: "crown" }, root)); // the leaves of a tree whose trunk alone is on the ground, seen through
  const style = Object.entries(PAINT).map(([k, c]) => `.${k}{fill:${c};stroke:${c}}`).join("")
    + "#ground{stroke-linejoin:round;stroke-linecap:round}#ground .line{fill:none}.shadow{fill:#24302a;stroke:#24302a;opacity:.2}.f-bloom{fill:#e08aa4}.f-bloom2{fill:#f0c24e}.f-bloom3{fill:#a98ad0}.f-fruit{fill:#c23b3f}.f-building{stroke:#5b4a3a}"
    + ".lit{fill:#fff;stroke:none}.deep{fill:#24302a;stroke:none}.l-lit{fill:none;stroke:#fff}.l-deep{fill:none;stroke:#24302a}.panel{fill:#33465f;stroke:#c9d3df;stroke-opacity:.75}#ground .texture{stroke:none}.over{opacity:.72}.crown{opacity:.62}" + (fine ? "" : ".joint{stroke-width:.09}");
  const [x0, y0, x1, y1] = round([[0, 0], [W, H], ...E.flatMap(e => [...e.points, ...(e.crown?.points || [])])]).map((v, i) => i < 2 ? Math.max(-Math.max(W, H), Math.floor(v) - 1) : Math.min([W, H][i - 2] + Math.max(W, H), Math.ceil(v) + 1)), all = [x0, y0, x1 - x0, y1 - y0];
  return { box: all, svg: `<svg xmlns="http://www.w3.org/2000/svg" x="${x0}" y="${y0}" width="${all[2]}" height="${all[3]}" viewBox="${all.join(" ")}"><style>${style}</style>${text(root)}</svg>` };
}
