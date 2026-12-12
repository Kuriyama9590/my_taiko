"use strict";

const byId = id => document.getElementById(id);
const data = window.TAIKO_DATA || {};
const list = value => Array.isArray(value) ? value : [];
const num = value => Number.isFinite(value) ? value.toFixed(2) : "—";
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const motionAllowed = () => !reducedMotion.matches && document.documentElement.dataset.fx !== "off";

function node(tag, value, className) {
  const element = document.createElement(tag);
  if (value != null) element.textContent = value;
  if (className) element.className = className;
  return element;
}

function svg(tag, attributes) {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  return element;
}

function showOverview() {
  const summary = data.summary || {};
  const starScore = star => {
    const count = summary.stars?.[star];
    return count ? count.cleared + "/" + count.total : "—";
  };
  byId("data-warning").hidden = Boolean(data.summary);
  byId("latest-date").textContent = summary.date || "—";
  const metrics = [["Rating V2", num(summary.rating)], ["段位", summary.dan], ["★9 通关", starScore(9)], ["★10 通关", starScore(10)], ["金冠 / 虹冠", (summary.gold ?? "—") + " / " + (summary.rainbow ?? "—")]];
  for (const [label, value] of metrics) {
    const item = node("div", null, "metric");
    item.append(node("span", label), node("strong", value ?? "—"));
    byId("metrics").append(item);
  }
  const session = summary.session;
  byId("session").hidden = !session;
  if (!session) return;
  byId("session-date").textContent = session.date || summary.date;
  for (const [key, label] of [["plays", "游玩局数"], ["charts", "出勤谱面"], ["new_charts", "初次游玩"], ["new_clears", "新增通关"], ["improved", "刷新成绩"]]) {
    const box = node("div");
    box.append(node("strong", session[key] ?? "—"), node("small", label));
    byId("session-counts").append(box);
  }
  byId("milestones").replaceChildren(...list(session.milestones).map(m => node("li", m)));
  byId("milestones").hidden = !list(session.milestones).length;
}

function setupHistory() {
  const history = list(data.ratingHistory);
  if (!history.length) {
    byId("history").hidden = true;
    return;
  }
  const latest = history.at(-1);
  const axes = Object.keys(latest.dims || {});
  const select = byId("snapshot");
  history.forEach((snap, index) => select.add(new Option(snap.date, index)));
  const values = history.flatMap(snap => Object.values(snap.dims || {})).filter(Number.isFinite);
  const low = Math.min(5, Math.floor(Math.min(...values)));
  const high = Math.max(10, Math.ceil(Math.max(...values)));
  function render() {
    const other = history[Number(select.value)] || history[0];
    const plot = byId("radar");
    plot.replaceChildren();
    const cx = 225, cy = 165, radius = 112;
    const point = (index, distance) => {
      const angle = Math.PI * (2 * index / axes.length - 0.5);
      return [cx + distance * Math.cos(angle), cy + distance * Math.sin(angle)];
    };
    plot.append(svg("circle", {cx, cy, r:radius + 9, fill:"#302128", stroke:"#ac5a49", "stroke-width":6}));
    for (let i = 0; i < 24; i++) {
      const angle = i * Math.PI / 12;
      plot.append(svg("circle", {cx:cx + (radius + 9) * Math.cos(angle), cy:cy + (radius + 9) * Math.sin(angle), r:2.2, fill:"#eec778"}));
    }
    for (let step = 1; step <= 5; step++) {
      const ring = axes.map((_, i) => point(i, radius * step / 5).join(",")).join(" ");
      plot.append(svg("polygon", {points:ring, stroke:"#75656b", fill:"none", "stroke-width":0.8}));
    }
    axes.forEach((axis, i) => {
      const [x, y] = point(i, radius);
      plot.append(svg("line", {x1:cx, y1:cy, x2:x, y2:y, stroke:"#74636d", "stroke-width":0.7}));
      const [tx, ty] = point(i, radius + 34);
      const anchor = Math.abs(tx - cx) < 1 ? "middle" : tx > cx ? "start" : "end";
      const label = svg("text", {x:tx, y:ty + 4, "text-anchor":anchor});
      label.textContent = axis;
      plot.append(label);
    });
    function shape(snap, color, dashed) {
      if (!axes.length || axes.some(key => !Number.isFinite(snap.dims?.[key]))) return;
      const points = axes.map((key, i) => point(i, radius * (snap.dims[key] - low) / (high - low)));
      plot.append(svg("polygon", {points:points.map(p => p.join(",")).join(" "), fill:dashed ? "none" : "#ff4d4f26", stroke:color, "stroke-width":dashed ? 2 : 3, "stroke-dasharray":dashed ? "5 4" : "none"}));
      if (!dashed) points.forEach(([x,y]) => plot.append(svg("circle", {cx:x,cy:y,r:2.7,fill:color})));
    }
    shape(latest, "#ff7771", false);
    shape(other, "#55e3df", true);
    byId("dims").replaceChildren(...axes.map(axis => {
      const row = node("div", null, "dim-row");
      row.append(node("span", axis), node("span", num(latest.dims[axis])), node("span", num(other.dims?.[axis])));
      return row;
    }));
    const floor = other.top20_floor == null ? "未记录" : num(other.top20_floor);
    const diff = latest.rating - other.rating;
    const delta = diff > 0 ? "+" + num(diff) : num(diff);
    byId("rating-diff").textContent = "Rating " + num(other.rating) + " → " + num(latest.rating) + "（" + delta + "）　前 20 末位 " + floor + " → " + num(latest.top20_floor);
  }
  select.addEventListener("change", render);
  render();
}

function setupRanks() {
  const entries = list(data.top20);
  const ranks = byId("rank-list");
  byId("best-count").textContent = entries.length + " 张谱面";
  entries.forEach((entry, index) => {
    const card = node("li", null, "rank-card");
    const head = node("div", null, "rank-head");
    head.append(node("span", "第 " + (entry.rank ?? index + 1) + " 位"), node("b", num(entry.rating)));
    const meta = ["★" + entry.stars, entry.face, Number.isFinite(entry.acc) ? "准度 " + num(entry.acc) + "%" : ""].filter(Boolean);
    card.append(head, node("h3", entry.title), node("small", meta.join("　")));
    if ([entry.good,entry.ok,entry.ng].every(Number.isFinite)) {
      card.append(node("div", entry.good + " 良　" + entry.ok + " 可　" + entry.ng + " 不可", "rank-judgment"));
    }
    card.hidden = index >= 6;
    ranks.append(card);
  });
  const more = byId("more-ranks");
  more.hidden = entries.length <= 6;
  more.addEventListener("click", () => {
    const expanded = more.getAttribute("aria-expanded") !== "true";
    [...ranks.children].slice(6).forEach(card => { card.hidden = !expanded; });
    more.setAttribute("aria-expanded", expanded);
    more.textContent = expanded ? "收起至前六位" : "展开全部名次";
  });
  ranks.addEventListener("pointermove", event => {
    const card = event.target.closest(".rank-card");
    if (!card || event.pointerType !== "mouse" || !motionAllowed()) return;
    const box = card.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width;
    const y = (event.clientY - box.top) / box.height;
    card.style.setProperty("--rx", (0.5 - y) * 6 + "deg");
    card.style.setProperty("--ry", (x - 0.5) * 6 + "deg");
    card.style.setProperty("--mx", x * 100 + "%");
    card.style.setProperty("--my", y * 100 + "%");
  });
  ranks.addEventListener("pointerout", event => {
    const card = event.target.closest(".rank-card");
    if (card && !card.contains(event.relatedTarget)) card.removeAttribute("style");
  });
}

function setupAtlas() {
  const songs = list(data.progress);
  const tiers = byId("tier"), star = byId("star"), crown = byId("crown"), query = byId("query");
  const status = byId("status");
  for (const tier of list(data.tiers)) tiers.add(new Option(tier.tier, tier.tier));
  const stars = byId("stars"), detail = byId("song-detail");
  let matches = [], selection = -1;
  const crownType = row => ["金", "银", "虹"].includes(row.crown) ? row.crown : "无";
  const colors = {金:"gold", 银:"silver", 虹:"rainbow", 无:"clear"};
  const slot = row => row.tier + " · " + row.slotRow + " 行 " + row.slotColumn + " 列";
  if (songs.some(row => row.status === "已通关" && crownType(row) === "无")) {
    const legend = node("span","通关无冠");
    legend.prepend(node("i",null,"swatch clear"));
    document.querySelector(".atlas-legend").append(legend);
  }
  function show(index) {
    const row = matches[index];
    if (!row) return;
    const previous = stars.children[selection];
    if (previous) {
      previous.setAttribute("aria-pressed", false);
      previous.tabIndex = -1;
    }
    selection = index;
    stars.children[index].setAttribute("aria-pressed", true);
    stars.children[index].tabIndex = 0;
    const fields = [["状态",row.status],["皇冠",crownType(row) === "无" ? "无冠" : crownType(row) + "冠"],["档位",slot(row)],["机台最高分",row.score?.toLocaleString("zh-CN")],["游玩次数",row.plays]];
    if ([row.good,row.ok,row.ng].every(Number.isFinite)) fields.push(["良 / 可 / 不可",[row.good,row.ok,row.ng].join(" / ")]);
    const dl = node("dl");
    for (const [label, value] of fields) dl.append(node("dt", label), node("dd", value ?? "—"));
    detail.replaceChildren(node("small", "★" + row.stars + "　" + row.face), node("h3", row.title), dl);
    if (row.author) dl.before(node("p",row.author,"song-author"));
    if (row.titleNote) detail.append(node("p",row.titleNote,"song-note"));
  }
  function filter() {
    const term = query.value.trim().normalize("NFKC").toLocaleLowerCase();
    const previousId = matches[selection]?.id;
    matches = songs.filter(row =>
      (!star.value || String(row.stars) === star.value) &&
      (!tiers.value || (row.stars === 10 && tiers.value === row.tier)) &&
      (!crown.value || crown.value === crownType(row)) &&
      (!status.value || status.value === row.status) &&
      (!term || [row.title,row.titleJp,row.author].some(title => String(title || "").normalize("NFKC").toLocaleLowerCase().includes(term))));
    byId("result-count").textContent = matches.length + " / " + songs.length + " 张谱面";
    selection = -1;
    stars.replaceChildren(...matches.map((row, index) => {
      const color = row.status === "已通关" ? colors[crownType(row)] : row.status === "已玩未通关" ? "failed" : "none";
      const dot = node("button", null, "star " + color);
      dot.title = row.title + "　★" + row.stars + " " + row.face + "　" + slot(row) + "　" + row.status;
      dot.setAttribute("aria-label",dot.title);
      dot.setAttribute("aria-pressed",false);
      dot.tabIndex = -1;
      dot.dataset.index = index;
      return dot;
    }));
    if (matches.length) show(Math.max(0,matches.findIndex(row => row.id === previousId)));
    else detail.replaceChildren(node("h3","没有匹配的谱面"),node("p","试试其他曲名，或重置筛选条件。"));
  }
  function pick(event) {
    const dot = event.target.closest(".star");
    if (dot && Number(dot.dataset.index) !== selection) show(Number(dot.dataset.index));
  }
  stars.addEventListener("click", event => {
    pick(event);
    const dot = event.target.closest(".star");
    const dialog = byId("song-dialog");
    if (dot && matchMedia("(max-width:670px)").matches && dialog.showModal) {
      byId("dialog-song").replaceChildren(...Array.from(detail.children, child => child.cloneNode(true)));
      dialog.showModal();
    }
  });
  stars.addEventListener("focusin", pick);
  stars.addEventListener("keydown", event => {
    if (!event.key.startsWith("Arrow")) return;
    event.preventDefault();
    const cols = getComputedStyle(stars).gridTemplateColumns.split(" ").length;
    const step = {ArrowLeft:-1, ArrowRight:1, ArrowUp:-cols, ArrowDown:cols}[event.key];
    const index = Math.max(0, Math.min(matches.length - 1, selection + step));
    stars.children[index]?.focus();
  });
  query.addEventListener("input",filter);
  crown.addEventListener("change",filter);
  status.addEventListener("change",filter);
  star.addEventListener("change",() => { if (star.value === "9") tiers.value = ""; filter(); });
  tiers.addEventListener("change",() => { if (tiers.value) star.value = "10"; filter(); });
  function reset(tier = "") {
    query.value = crown.value = status.value = "";
    tiers.value = tier;
    star.value = tier ? "10" : "";
    filter();
  }
  byId("reset").addEventListener("click",() => reset());
  byId("tier-list").addEventListener("click",event => {
    const button = event.target.closest(".tier-row");
    if (!button) return;
    reset(button.dataset.tier);
    tiers.focus({preventScroll:true});
    byId("atlas").scrollIntoView();
  });
  filter();
}

function showHonors() {
  const tierList = byId("tier-list");
  for (const tier of list(data.tiers)) {
    const row = node("button", null, "tier-row");
    row.dataset.tier = tier.tier;
    row.setAttribute("aria-label","查看 " + tier.tier + " 的 " + tier.total + " 张谱面，已通关 " + tier.cleared + " 张");
    const track = node("span", null, "tier-track");
    const bar = node("i", null, "tier-fill");
    bar.style.setProperty("--pct", (tier.total ? Math.min(100,tier.cleared / tier.total * 100) : 0) + "%");
    track.append(bar);
    row.append(node("span",tier.tier),track,node("b",tier.cleared + " / " + tier.total));
    tierList.append(row);
  }
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) { tierList.classList.add("reveal"); observer.disconnect(); }
    });
    observer.observe(tierList);
  }
  const crowns = list(data.crowns);
  byId("crown-count").textContent = crowns.length + " 张谱面";
  for (const row of crowns) {
    const item = node("li");
    const icon = svg("svg", {class:"icon", "aria-hidden":true});
    icon.append(svg("use", {href:"#i-crown"}));
    const label = node("div",row.title);
    label.append(node("small","★" + row.stars + "　" + row.face + "　" + row.crown + "冠"));
    item.append(icon,label);
    byId("crown-wall").append(item);
  }
}

// Draw behind the stage. The opening frame catches a shell in mid-bloom.
function setupHanabi() {
  const sky = byId("hanabi"), ctx = sky.getContext("2d");
  if (!ctx) return {draw() {}, clear() {}};
  const tau = Math.PI * 2;
  let width, height, elapsed = 0, visible = true;
  const stars = Array.from({length:105}, () => [Math.random(), Math.random(), Math.random()*tau]);
  const colors = [
    ["#ff7862","#ffce7a"], ["#5cf3ed","#fff2aa"],
    ["#ffc85d","#ff987c"], ["#ffa1cf","#f2cdff"]
  ];
  // Seconds from the first bloom, desktop and phone positions, radius, palette.
  const score = [
    [0,    .445,.32, .89,.18, .235,0],
    [.68,  .935,.54, .12,.62, .19,1],
    [1.55, .375,.79, .88,.77, .13,2],
    [2.25, .54,.62,  .73,.32, .21,3],
    [3.1,  .89,.25,  .10,.91, .22,2],
    [3.55, .42,.29,  .84,.13, .18,1],
    [4.65, .965,.72, .13,.58, .17,0],
    [5.6,  .49,.42,  .9,.68,  .26,2],
    [6.15, .35,.84,  .06,.76, .14,3],
    [7.15, .915,.41, .83,.19, .235,1],
    [7.95, .51,.15,  .84,.88, .16,0],
    [8.8,  .385,.66, .12,.58, .16,2],
    [9.35, .95,.73,  .92,.61, .19,3]
  ];
  function resize() {
    width = sky.clientWidth;
    height = sky.clientHeight;
    const scale = Math.min(devicePixelRatio || 1, 1.5);
    sky.width = Math.ceil(width * scale);
    sky.height = Math.ceil(height * scale);
    ctx.setTransform(scale,0,0,scale,0,0);
    ctx.globalCompositeOperation = "lighter";
    ctx.lineCap = "round";
  }
  resize();
  if ("ResizeObserver" in window) new ResizeObserver(resize).observe(sky);
  else window.addEventListener("resize",resize);
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; }).observe(sky);
  }

  function glow(x,y,r,color,opacity) {
    const light = ctx.createRadialGradient(x,y,0,x,y,r);
    light.addColorStop(0,color);
    light.addColorStop(1,color + "00");
    ctx.globalAlpha = opacity;
    ctx.fillStyle = light;
    ctx.fillRect(x-r,y-r,2*r,2*r);
  }
  function shell(x,y,r,palette,t) {
    const [outer,inner] = colors[palette];
    if (t < 0) {
      // Short, curved launch trail with a slowing ascent.
      for (let i=0; i<20; i++) {
        const u = -t + i*.015;
        const sx = x + r*.22*u, sy = y + height*(u*u + .3*u);
        ctx.globalAlpha = (.85-i*.04)*Math.min(1,(t+.8)*4);
        ctx.fillStyle = i ? inner : "#fffad8";
        ctx.fillRect(sx,sy,1.8,2.5);
        if (!i) glow(sx,sy,10,inner,.7);
      }
      return;
    }
    const willow = palette === 2;
    const reach = 1-Math.exp(-2.6*t);
    const past = Math.max(.18*t,t-(willow ? .48 : .28));
    const tail = 1-Math.exp(-2.6*past);
    const fade = Math.max(0,1-t/2.25)*Math.min(1,t*5);
    glow(x,y,r*(.16+reach),outer,.26*fade);
    if (t<.48) glow(x,y,r*.29,inner,.75*(1-t/.48));
    for (let i=0; i<78; i++) {
      const core = i>=52;
      const a = tau * (i + .10*Math.sin(i*7.8)) / (core ? 26 : 52) + palette;
      const distance = r*(core ? .49 : 1)*(.92 + (palette === 3 ? .22 : .08)*Math.sin(i*13.7));
      const dx = Math.cos(a)*distance, dy = Math.sin(a)*distance;
      const gravity = r*((willow ? .35 : .16)+.035*Math.cos(i));
      const sx = x + dx*reach + t*t*3, sy = y + dy*reach + gravity*t*t;
      const color = core ? inner : outer;
      if (i%2 === 0 && t<1.55) {
        ctx.globalAlpha = fade*.28;
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x+dx*reach*.25,y+dy*reach*.25);
        ctx.quadraticCurveTo(x+dx*reach,y+dy*reach,sx,sy);
        ctx.stroke();
      }
      ctx.globalAlpha = fade*.85;
      ctx.strokeStyle = color;
      ctx.lineWidth = core ? 1.1 : 1.55;
      ctx.beginPath();
      ctx.moveTo(x+dx*tail+past*past*3, y+dy*tail+gravity*past*past);
      ctx.quadraticCurveTo(sx,y+dy*reach+gravity*past*past,sx,sy);
      ctx.stroke();
      ctx.globalAlpha = fade*(.72+.28*Math.cos(13*t+i*12));
      ctx.fillStyle = i%3 ? color : "#fff6c8";
      ctx.fillRect(sx-1,sy-1,2.4,2.4);
      if (i%3 === 0) glow(sx,sy,5,color,ctx.globalAlpha*.65);
    }
  }
  function clear() { ctx.clearRect(0,0,width,height); }
  function draw(dt,strong) {
    if (!visible) return;
    elapsed += dt;
    clear();
    ctx.fillStyle = "#ffe9ba";
    for (const [x,y,phase] of stars) {
      ctx.globalAlpha = .36+.33*Math.sin(elapsed*2+phase);
      ctx.fillRect(x*width,y*height,1.45,1.45);
    }
    const phone = width <= 670;
    const radius = phone ? Math.min(width*.8,350) : Math.min(height,width*.4);
    const time = elapsed*(strong ? 1 : .68) + .36;
    for (const [start,x,y,mx,my,size,palette] of score) {
      const age = (time-start+11.2)%10.4-.8;
      if (age < -.8 || age > 2.25) continue;
      shell((phone ? mx : x)*width,(phone ? my : y)*height,radius*size,palette,age);
    }
  }
  return {draw,clear};
}

function setupAtmosphere() {
  const hanabi = setupHanabi();
  const canvas = byId("atmosphere"), ctx = canvas.getContext("2d");
  const fx = byId("fx"), defaultTitle = fx.title;
  const labels = {soft:"柔", strong:"强", off:"关"};
  let level = "strong";
  let frame = 0, lastTime = 0, width = 0, height = 0, floaters = [], sparks = [];
  function size() {
    const previousWidth = width;
    width = window.innerWidth;
    height = window.innerHeight;
    const density = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.ceil(width * density);
    canvas.height = Math.ceil(height * density);
    ctx?.setTransform(density,0,0,density,0,0);
    if (width !== previousWidth && frame) seed();
  }
  function seed() {
    const number = level === "strong" ? Math.min(115,Math.ceil(width/10)) : 16;
    floaters = Array.from({length:number},(_,i) => ({
      x:Math.random()*width, y:Math.random()*height, angle:Math.random()*7,
      speed:14+Math.random()*23, size:1.3+Math.random()*3.2, petal:i%3 === 0
    }));
  }
  function loop(time) {
    frame = 0;
    if (!ctx || document.hidden || !motionAllowed()) return;
    // Ambient particles need only 30 frames per second.
    if (time - lastTime < 30) { frame = requestAnimationFrame(loop); return; }
    const dt = Math.min((time - lastTime)/1000, 0.075);
    lastTime = time;
    hanabi.draw(dt,level === "strong");
    ctx.clearRect(0,0,width,height);
    for (const p of floaters) {
      p.angle += dt * 0.7;
      p.x += (4 + Math.sin(p.angle)*13) * dt;
      p.y += (p.petal ? p.speed : -p.speed*0.65) * dt;
      if (p.y > height+6 || p.y < -6) { p.y = p.petal ? -4 : height+4; p.x = Math.random()*width; }
      if (p.x > width+6) p.x = -4;
      if (p.x < -6) p.x = width+4;
      ctx.save();
      ctx.translate(p.x,p.y);
      ctx.rotate(p.angle);
      ctx.fillStyle = p.petal ? "rgba(255,175,172,.65)" : "rgba(255,201,118,.78)";
      ctx.globalAlpha = p.petal ? .8 : .6+.4*Math.sin(p.angle*4);
      ctx.beginPath();
      if (p.petal) {
        const r = p.size;
        ctx.scale(.75+.25*Math.sin(p.angle*3),1);
        ctx.moveTo(0,r*1.8);
        ctx.bezierCurveTo(-r*1.6,r*.3,-r,-r,-r*.36,-r*1.55);
        ctx.lineTo(0,-r*.9);
        ctx.lineTo(r*.36,-r*1.55);
        ctx.bezierCurveTo(r,-r,r*1.6,r*.3,0,r*1.8);
      } else ctx.arc(0,0,p.size*.42,0,Math.PI*2);
      ctx.fill();
      ctx.restore();
    }
    sparks = sparks.filter(p => p.life > 0);
    for (const p of sparks) {
      const oldX = p.x, oldY = p.y;
      p.x += p.dx*dt; p.y += p.dy*dt; p.dy += 95*dt; p.life -= dt;
      ctx.globalAlpha = Math.max(0,Math.min(1,p.life*1.7));
      ctx.beginPath();
      ctx.lineWidth = 1.8; ctx.strokeStyle = p.color; ctx.moveTo(oldX,oldY); ctx.lineTo(p.x,p.y); ctx.stroke();
    }
    ctx.globalAlpha = 1;
    frame = requestAnimationFrame(loop);
  }
  function apply() {
    const active = reducedMotion.matches ? "off" : level;
    document.documentElement.dataset.fx = active;
    fx.disabled = reducedMotion.matches;
    fx.title = fx.disabled ? "系统已开启减少动态效果，特效已关闭" : defaultTitle;
    fx.querySelector("span").textContent = "特效 · " + labels[active];
    fx.setAttribute("aria-label",fx.disabled ? fx.title : "特效强度：" + labels[active] + "，点击切换");
    cancelAnimationFrame(frame); frame = 0;
    size(); sparks = []; hanabi.clear();
    if (ctx && !document.hidden && motionAllowed()) {
      seed();
      lastTime = performance.now();
      frame = requestAnimationFrame(loop);
    }
  }
  fx.addEventListener("click",() => {
    level = {strong:"soft",soft:"off",off:"strong"}[level];
    apply();
  });
  reducedMotion.addEventListener("change",apply);
  document.addEventListener("visibilitychange",apply);
  window.addEventListener("resize",size);
  apply();
  return function burst(x,y,kind,combo) {
    if (!ctx || !motionAllowed()) return;
    const celebration = combo > 0 && combo % 8 === 0;
    const amount = (celebration ? 50 : 14) * (level === "strong" ? 1.5 : 1);
    const palette = celebration ? ["#ffd071","#fc8077","#79e6dc"] : [kind === "don" ? "#ff7771" : "#76eee2","#ffce89"];
    for (let i=0;i<amount;i++) {
      const a = Math.PI*2*i/amount;
      const speed = (celebration ? 125 : 45) + Math.random()*70;
      sparks.push({x,y,dx:Math.cos(a)*speed,dy:Math.sin(a)*speed,life:.32+Math.random()*.38,color:palette[i%palette.length]});
    }
    sparks = sparks.slice(-220);
  };
}

function setupSound() {
  const toggle = byId("sound");
  const Audio = window.AudioContext || window.webkitAudioContext;
  let context, enabled = false;
  function paint() {
    toggle.setAttribute("aria-pressed",enabled);
    toggle.querySelector("span").textContent = "音效 · " + (enabled ? "开" : "关");
  }
  toggle.disabled = !Audio;
  toggle.addEventListener("click",async () => {
    enabled = !enabled;
    paint();
    if (!enabled) return;
    try {
      if (!context) context = new Audio();
      await context.resume();
    } catch {
      enabled = false;
      paint();
      toggle.title = "当前浏览器无法播放鼓声";
    }
  });
  return function play(kind) {
    if (!enabled || !context || context.state !== "running") return;
    const now = context.currentTime;
    const tone = (type,start,end,duration,volume) => {
      const osc = context.createOscillator(), gain = context.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(start,now);
      osc.frequency.exponentialRampToValueAtTime(end,now+duration);
      gain.gain.setValueAtTime(.001,now);
      gain.gain.exponentialRampToValueAtTime(volume,now+.004);
      gain.gain.exponentialRampToValueAtTime(.001,now+duration);
      osc.connect(gain).connect(context.destination);
      osc.onended = () => { osc.disconnect(); gain.disconnect(); };
      osc.start(now); osc.stop(now+duration+.01);
    };
    if (kind === "don") {
      tone("sine",175,61,.29,.32);
      tone("triangle",490,120,.048,.13);
    } else {
      tone("triangle",1040,570,.072,.14);
      tone("sine",1630,905,.046,.095);
    }
  };
}

function setupDrum(burst,play) {
  const drum = byId("drum"), comboLabel = byId("combo"), judge = byId("judgment");
  const state = byId("play-state"), start = byId("start-challenge"), lane = byId("lane");
  const pattern = ["don","don","ka","don","ka","ka","don","don","ka","don","ka","ka","don","ka","don","don"];
  const beatMs = 60000/112, leadMs = 1500, windowMs = 180;
  const keys = {KeyF:"don",KeyJ:"don",KeyD:"ka",KeyK:"ka"};
  let mode = "free", run = null, combo = 0, previousHit = 0, frame = 0, judgeTimer;
  function count(value) { combo = value; comboLabel.textContent = String(value); }
  function stop() {
    cancelAnimationFrame(frame);
    run = null;
    lane.querySelectorAll(".beat").forEach(el => el.remove());
    start.textContent = "开始挑战";
  }
  function changeMode(value) {
    stop();
    mode = value;
    count(0); previousHit = 0;
    byId("free").setAttribute("aria-pressed",mode === "free");
    byId("challenge").setAttribute("aria-pressed",mode === "challenge");
    byId("rhythm").hidden = mode !== "challenge";
    state.textContent = mode === "free" ? "点鼓心打「咚」，点鼓边打「咔」。" : "原创 16 拍 · 112 BPM。红咚青咔，在音符抵达圆圈时击打。";
  }
  byId("free").addEventListener("click",() => changeMode("free"));
  byId("challenge").addEventListener("click",() => changeMode("challenge"));
  function feedback(kind, label) {
    const rect = drum.getBoundingClientRect();
    judge.textContent = label;
    clearTimeout(judgeTimer);
    judgeTimer = setTimeout(()=>{ judge.textContent = ""; },450);
    if (!motionAllowed()) return;
    const duration = 220;
    // Cancel the previous squash on fast rolls so the drum always returns to rest.
    drum.getAnimations().forEach(anim => anim.cancel());
    drum.animate([{transform:"scale(0.96,0.94)"},{transform:"scale(1.012)"},{transform:"scale(1)"}],{duration});
    judge.getAnimations().forEach(anim => anim.cancel());
    judge.animate([{opacity:1,transform:"scale(.75)"},{opacity:1,transform:"scale(1.2)"},{opacity:0,transform:"translateY(-16px)"}],{duration:450});
    const wave = node("i",null,"hit-wave " + kind);
    drum.append(wave);
    const ripple = wave.animate([{transform:"scale(.55)",opacity:.85},{transform:"scale(1.23)",opacity:0}],{duration:350});
    ripple.onfinish = () => wave.remove();
    burst(rect.left+rect.width*.5,rect.top+rect.height*.42,kind,combo);
  }
  function frameChallenge(now) {
    if (!run) return;
    while (run.index < pattern.length && now > run.start + run.index*beatMs + windowMs) {
      run.notes[run.index].hidden = true;
      run.index++;
      count(0);
    }
    if (run.index === pattern.length) {
      state.textContent = "完成 " + run.hits + " / " + pattern.length + " 拍，最高 " + run.best + " 连击。";
      stop();
      start.textContent = "再挑战一次";
      return;
    }
    for (let i = run.index;i < run.notes.length;i++) {
      const eta = run.start + i*beatMs - now;
      const dot = run.notes[i];
      dot.hidden = eta > leadMs;
      if (!dot.hidden) dot.style.left = (14 + 86*eta/leadMs) + "%";
    }
    frame = requestAnimationFrame(frameChallenge);
  }
  start.addEventListener("click",() => {
    if (run) { changeMode("challenge"); return; }
    count(0);
    const notes = pattern.map(kind => {
      const note = node("i",null,"beat " + kind + "-dot");
      note.hidden=true; lane.append(note); return note;
    });
    run = {start:performance.now()+leadMs, index:0, hits:0, best:0, notes};
    state.textContent = "红咚青咔，音符到圈时击打。";
    start.textContent = "结束挑战";
    frame = requestAnimationFrame(frameChallenge);
  });
  function hit(kind) {
    const now = performance.now();
    play(kind);
    let label = kind === "don" ? "咚" : "咔";
    if (mode === "free") {
      count(now-previousHit <= 1200 ? combo+1 : 1);
      previousHit = now;
      if (combo % 8 === 0) label = "良";
    } else if (run && run.index < pattern.length) {
      const offset = Math.abs(now - (run.start + run.index*beatMs));
      if (offset <= windowMs && kind === pattern[run.index]) {
        label = offset <= 105 ? "良" : "可";
        count(combo+1);
        run.hits++; run.best = Math.max(run.best,combo);
        run.notes[run.index].hidden = true; run.index++;
      } else { label = "不可"; count(0); }
    }
    feedback(kind,label);
  }
  // Judge at contact, including simultaneous touches, before the player lifts a finger.
  drum.addEventListener("pointerdown",event => {
    if (event.button !== 0) return;
    const rect = drum.getBoundingClientRect();
    const x = (event.clientX - rect.left - rect.width/2)/(drum.offsetWidth/2);
    const y = (event.clientY - rect.top - rect.height/2)/(drum.offsetHeight/2);
    hit(Math.hypot(x,y) > .70 ? "ka" : "don");
  });
  drum.addEventListener("click",event => {
    // Native keyboard and assistive activations have no preceding pointerdown.
    if (event.detail === 0 && !event.pointerType) hit("don");
  });
  drum.addEventListener("keydown",event => {
    if (event.repeat && event.key === "Enter") event.preventDefault();
  });
  document.addEventListener("keydown",event => {
    if (event.repeat || event.ctrlKey || event.altKey || event.metaKey || event.isComposing || !keys[event.code]) return;
    if (document.querySelector("dialog[open]")) return;
    if (event.target instanceof Element && (event.target.isContentEditable || event.target.closest("input,textarea,select"))) return;
    event.preventDefault(); hit(keys[event.code]);
  });
  document.addEventListener("visibilitychange",() => { if (document.hidden && run) changeMode("challenge"); });
}

showOverview();
setupHistory();
setupRanks();
setupAtlas();
showHonors();
setupDrum(setupAtmosphere(),setupSound());
