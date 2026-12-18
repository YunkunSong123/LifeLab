const canvas = document.querySelector("#map"),
  ctx = canvas.getContext("2d");
const places = [
  "车站街",
  "旧厂房",
  "河岸公园",
  "大学坡",
  "居民巷",
  "商务区",
  "山脚村",
  "云端社区",
];
const centres = [
  [155, 125],
  [475, 114],
  [867, 126],
  [165, 437],
  [494, 429],
  [875, 437],
  [310, 264],
  [695, 272],
];
const palette = ["#2776aa", "#117760", "#cc7842", "#885aab", "#586976"];
const roles = ["自营", "雇主", "受雇", "成长中", "其他"];
const color = (p) =>
  palette[roles.includes(p.role) ? roles.indexOf(p.role) : 4];
function random(k) {
  return (((Math.sin(k * 989.243 + 4) * 49235) % 1) + 1) % 1;
}
function disk(c, x, y, r, fill) {
  c.beginPath();
  c.arc(x, y, r, 0, 7);
  c.fillStyle = fill;
  c.fill();
}
function line(c, points, stroke, width) {
  c.beginPath();
  for (let [x, y] of points) c.lineTo(x, y);
  c.strokeStyle = stroke;
  c.lineWidth = width;
  c.lineJoin = "round";
  c.stroke();
}
function poly(c, points, fill) {
  c.beginPath();
  for (let [x, y] of points) c.lineTo(x, y);
  c.closePath();
  c.fillStyle = fill;
  c.fill();
}
const bg = document.createElement("canvas");
bg.width = 1100;
bg.height = 610;
const b = bg.getContext("2d");
function rect(x, y, w, h, c) {
  b.fillStyle = c;
  b.fillRect(x, y, w, h);
}
function tree(x, y, r) {
  disk(b, x + 4, y + 3, r * 0.84, "#8ebf87");
  rect(x - 2, y - r, 5, r + 4, "#956b40");
  disk(b, x, y - r, r, "#478a63");
  disk(b, x - 2, y - r - 4, r * 0.9, "#66aa6a");
  disk(b, x - 4, y - r - 8, r * 0.62, "#98c96c");
}
function house(x, y, w, h, roof, walls, kind) {
  b.save();
  b.translate(x, y);
  poly(
    b,
    [
      [0, 0],
      [w + 12, 0],
      [w + 30, -16],
      [15, -22],
    ],
    "#8aae80",
  );
  rect(0, -h, w, h, walls);
  poly(
    b,
    [
      [w, 0],
      [w + 15, -14],
      [w + 15, -h - 14],
      [w, -h],
    ],
    "#b69d7e",
  );
  rect(0, -5, w, 5, "#bd9d79");
  for (let j = 0; j < Math.floor(h / 22); j++) {
    for (let i = 6; i < w - 12; i += 18) {
      rect(i, -h + 6 + 20 * j, 12, 13, "#fffae8");
      rect(i + 1, -h + 7 + 20 * j, 10, 10, "#53758a");
      rect(i + 1, -h + 7 + 20 * j, 5, 5, "#93c7ca");
    }
  }
  rect(w / 2 - 7, -19, 14, 19, "#724f46");
  rect(w / 2 - 5, -17, 9, 16, "#9a6848");
  poly(
    b,
    [
      [-4, -h],
      [w + 4, -h],
      [w + 21, -h - 21],
      [13, -h - 21],
    ],
    roof,
  );
  rect(-4, -h, w + 8, 4, "#715850");
  for (let i = 3; i < w; i += 7)
    line(
      b,
      [
        [i, -h - 2],
        [i + 13, -h - 19],
      ],
      "#ffffff32",
      2,
    );
  if (kind === 0) {
    for (let i = 0; i < 6; i++)
      rect((i * w) / 6, -h + 3, w / 6, 8, i % 2 ? "#ffefbf" : roof);
  } else if (kind === 1) {
    rect(w - 8, -h - 42, 11, 30, "#915b46");
    rect(w - 9, -h - 42, 13, 4, "#e4b78d");
  } else if (kind === 3) {
    poly(
      b,
      [
        [0, -h],
        [w / 2, -h - 19],
        [w, -h],
      ],
      "#fdf0d6",
    );
    disk(b, w / 2, -h - 6, 6, "#90604c");
    disk(b, w / 2, -h - 6, 4, "#fffce2");
  }
  b.restore();
}
function river(y) {
  return 695 + 45 * Math.cos(y / 87) - y * 0.046;
}
function landscape() {
  rect(0, 0, 1100, 610, "#c6dfa9");
  for (let i = 0; i < 2600; i++)
    rect(
      random(i) * 1100,
      random(i + 5000) * 610,
      2 + random(i + 220) * 6,
      2,
      i % 2 ? "#bad997" : "#d5e7b7",
    );
  const stream = Array.from({ length: 70 }, (_, i) => [river(i * 10), i * 10]);
  for (let [width, col] of [
    [105, "#99c990"],
    [87, "#f4d9a1"],
    [77, "#60adc4"],
    [68, "#82cbd8"],
  ])
    line(b, stream, col, width);
  for (let i = 0; i < 150; i++) {
    const y = random(i) * 610;
    rect(river(y) + random(i + 9) * 53 - 30, y, 8, 1.5, "#bde5e6");
  }
  for (let path of [
    [
      [-5, 202],
      [154, 202],
      [300, 200],
      [530, 206],
      [673, 206],
      [900, 206],
      [1110, 190],
    ],
    [
      [-5, 504],
      [345, 498],
      [536, 511],
      [752, 515],
      [1100, 502],
    ],
    [
      [287, -5],
      [287, 100],
      [301, 200],
      [265, 385],
      [273, 620],
    ],
    [
      [553, -5],
      [553, 128],
      [530, 206],
      [543, 355],
      [566, 511],
      [566, 620],
    ],
    [
      [971, -5],
      [966, 190],
      [959, 335],
      [975, 510],
      [973, 620],
    ],
    [
      [5, 347],
      [182, 348],
      [265, 385],
      [545, 355],
      [955, 335],
      [1100, 345],
    ],
  ]) {
    line(b, path, "#aebf8f", 30);
    line(b, path, "#f6e4bd", 26);
    line(b, path, "#f2d9ad", 19);
  }
  for (let y of [206, 349, 513]) {
    let x = river(y) - 53;
    for (let i = 0; i < 106; i += 7) rect(x + i, y - 16, 6.7, 32, "#bd8958");
    for (let j of [-17, 15]) {
      rect(x, y + j, 110, 4, "#875637");
      for (let i = 0; i <= 105; i += 21)
        rect(x + i, y + j - 3, 5, 7, "#a57249");
    }
  }
  for (let i = 0; i < 350; i++) {
    let x = random(i + 400) * 1100,
      y = random(i + 900) * 620;
    if (
      x < 46 ||
      y < 24 ||
      x > 1040 ||
      y > 578 ||
      (Math.abs(x - river(y)) < 78 && Math.abs(x - river(y)) > 53)
    ) {
      if (Math.min(...[203, 345, 510].map((t) => Math.abs(t - y))) > 33)
        tree(x, y, 8 + random(i) * 15);
    }
  }
  for (let [x, y] of [
    [60, 185],
    [225, 144],
    [370, 130],
    [598, 156],
    [64, 440],
    [102, 411],
    [236, 450],
    [331, 480],
    [492, 564],
    [759, 465],
    [906, 489],
    [1000, 125],
    [845, 344],
    [485, 293],
    [514, 278],
    [187, 295],
    [39, 258],
    [400, 570],
  ])
    for (let i = 0; i < 4; i++)
      tree(x + i * 10, y + random(x + i) * 23, 10 + random(y + i) * 8);
  house(82, 133, 61, 39, "#ce6549", "#f6d08b", 0);
  house(150, 109, 49, 35, "#d1874b", "#fff0c4", 0);
  house(391, 114, 79, 45, "#727c98", "#e6b490", 1);
  house(471, 123, 50, 33, "#8a7481", "#d79a74", 1);
  for (let i = 0; i < 9; i++)
    tree(823 + Math.cos(i * 0.7) * 58, 115 + Math.sin(i * 0.7) * 31, 15);
  disk(b, 873, 112, 28, "#f8eed1");
  disk(b, 873, 112, 22, "#71bfcb");
  disk(b, 873, 112, 9, "#ecf8eb");
  for (let i = 0; i < 5; i++) {
    rect(64, 237 + i * 16, 108, 14, "#bd995d");
    for (let j = 0; j < 9; j++)
      disk(b, 70 + j * 11, 243 + i * 16, 4, i % 2 ? "#87af4a" : "#edbb55");
  }
  house(243, 280, 57, 37, "#ab6645", "#feebc0", 0);
  house(322, 271, 45, 31, "#bc6744", "#ffe4c0", 2);
  house(726, 289, 70, 51, "#4b91a3", "#edf1df", 2);
  house(806, 273, 40, 42, "#427599", "#c7dbe1", 2);
  house(104, 455, 90, 56, "#bd654d", "#f6d7af", 3);
  house(360, 451, 51, 32, "#cb7250", "#f6e9c7", 2);
  house(436, 441, 44, 33, "#428d80", "#fff1d1", 2);
  house(492, 459, 37, 32, "#d7914a", "#f5dbb1", 2);
  house(784, 467, 56, 85, "#536e87", "#dbe5df", 2);
  house(850, 459, 57, 61, "#4b8696", "#e7ded1", 2);
  for (let [x, y] of [
    [140, 560],
    [370, 176],
    [399, 321],
    [945, 565],
    [930, 231],
    [179, 512],
    [580, 350],
  ]) {
    rect(x, y, 22, 6, "#ab7954");
    rect(x, y + 8, 22, 3, "#875c3a");
  }
}
landscape();
function portrait(c, id) {
  let p = c.getContext("2d");
  p.clearRect(0, 0, 24, 24);
  const skin = ["#ffcea1", "#efb68e", "#d09a78"][id % 3],
    hair = ["#50362e", "#282f3c", "#895343", "#493a46"][id % 4];
  function box(x, y, w, h, col) {
    p.fillStyle = col;
    p.fillRect(x, y, w, h);
  }
  box(4, 20, 16, 5, palette[id % 4]);
  box(7, 18, 10, 5, palette[id % 4]);
  box(10, 16, 4, 4, skin);
  box(5, 6, 14, 10, hair);
  box(7, 3, 10, 5, hair);
  box(6, 4, 12, 4, hair);
  box(6, 8, 12, 8, skin);
  box(8, 15, 8, 3, skin);
  box(5, 11, 14, 3, skin);
  box(5, 6, 5, 4, hair);
  box(9, 6, 6, 2, hair);
  box(15, 7, 3, 2, hair);
  if (id % 2) {
    box(5, 8, 2, 10, hair);
    box(17, 7, 2, 11, hair);
  }
  box(9, 11, 1, 2, hair);
  box(14, 11, 1, 2, hair);
  box(11, 15, 2, 1, "#b56553");
}

let spots = [];
function current(p) {
  return (
    p.plan.find(
      (a) => a[0] <= Math.min(minute, 1435) && a[1] > Math.min(minute, 1435),
    ) || [0, 1440, "初始", 4]
  );
}
function draw() {
  const c = ctx;
  const label =
    layer === 1
      ? "交友网络 · 深色线连接选中居民"
      : layer === 2
        ? "当日雇佣 · 线连接双方"
        : "小镇地图";
  const title = document.querySelector("#town h2");
  if (title.textContent !== label) title.textContent = label;
  $("hour").hidden = Boolean(layer);
  document.querySelector(".clock").classList.toggle("hidden", Boolean(layer));
  c.drawImage(bg, 0, 0);
  const people = state.people.filter((p) => p.alive);
  spots = [];
  let taken = [];
  for (let p of people) {
    let site = current(p)[3],
      x,
      y;
    if (layer || !state.day) site = Math.floor(random(p.id + 171) * 8);
    const [sx, sy] = centres[site];
    for (let i = 0; i < 90; i++) {
      const a = random(p.id + site * 300 + i * 120) * Math.PI * 2;
      const r = Math.sqrt(random(p.id * 317 + i * 11 + 3)) * (1 + i * 0.014);
      x = Math.max(14, Math.min(1086, sx + Math.cos(a) * r * 133));
      y = Math.max(44, Math.min(599, sy + Math.sin(a) * r * 83));
      if (
        Math.abs(x - river(y)) < 46 ||
        centres.some(
          ([u, v]) => Math.abs(x - u) < 63 && Math.abs(y - v - 27) < 32,
        )
      )
        continue;
      if (!taken.some((q) => Math.hypot(q.x - x, q.y - y) < 20)) break;
    }
    spots[p.id] = { x, y, id: p.id };
    taken.push(spots[p.id]);
  }
  if (layer) {
    c.fillStyle = "#eff8f1e5";
    c.fillRect(0, 0, 1100, 610);
    for (const p of people) {
      let peers = layer === 1 ? p.friends : p.worker == null ? [] : [p.worker];
      for (let j of peers) {
        if (!spots[j] || (layer === 1 && j < p.id)) continue;
        let strong = [p.id, j].includes(who);
        line(
          c,
          [
            [spots[p.id].x, spots[p.id].y],
            [spots[j].x, spots[j].y],
          ],
          strong ? "#0c6257" : layer === 1 ? "#58978455" : "#b17440b0",
          strong ? 4 : 1.8,
        );
      }
    }
  }
  for (const [i, [x, y]] of centres.entries()) {
    if (layer) break;
    c.fillStyle = "#fffef4ef";
    c.beginPath();
    c.roundRect(x - 48, y + 14, 96, 28, 7);
    c.fill();
    c.fillStyle = "#314f42";
    c.font = "bold 16px Microsoft YaHei";
    c.textAlign = "center";
    c.fillText(places[i], x, y + 34);
  }
  function person(id, selected) {
    const { x, y } = spots[id],
      p = state.people[id],
      coat = color(p);
    c.save();
    c.translate(x, y);
    if (selected) {
      c.scale(1.45, 1.45);
      disk(c, 0, -3, 13, "#fff");
      disk(c, 0, -3, 11, "#193b3e");
    }
    disk(c, 1, 3, 6, "#26503448");
    if (layer === 0) {
      c.fillStyle = "#293d48";
      c.fillRect(-4, 0, 3, 6);
      c.fillRect(1, 0, 3, 6);
      c.fillStyle = coat;
      c.fillRect(-6, -5, 12, 8);
      disk(c, 0, -9, 6, "#493931");
      disk(c, 0, -7, 4.9, "#ffd4a5");
      c.fillStyle = "#453a38";
      c.fillRect(-3, -8, 1.5, 2);
      c.fillRect(2, -8, 1.5, 2);
    } else {
      disk(c, 0, -2, 8, "#fff");
      disk(c, 0, -2, 6, coat);
    }
    if (selected) {
      c.fillStyle = "#163e3a";
      c.beginPath();
      c.roundRect(-29, -46, 58, 22, 6);
      c.fill();
      poly(
        c,
        [
          [-5, -25],
          [0, -19],
          [5, -25],
        ],
        "#163e3a",
      );
      c.fillStyle = "white";
      c.font = "bold 12px Microsoft YaHei";
      c.fillText(p.name, 0, -31);
    }
    c.restore();
  }
  for (let p of people) if (p.id !== who) person(p.id, false);
  if (spots[who]) person(who, true);
}
function nearest(e) {
  let r = canvas.getBoundingClientRect();
  let x = ((e.clientX - r.left) * 1100) / r.width,
    y = ((e.clientY - r.top) * 610) / r.height;
  return spots
    .filter(Boolean)
    .map((p) => [Math.hypot(p.x - x, p.y - y - 4), p.id])
    .sort((a, b) => a[0] - b[0])
    .find((v) => v[0] < 22)?.[1];
}
canvas.onclick = (e) => {
  let i = nearest(e);
  if (i != null) selectAgent(i);
};
canvas.onmousemove = (e) => {
  let id = nearest(e),
    tip = document.getElementById("tip");
  tip.style.display = id == null ? "none" : "block";
  if (id != null) {
    const p = state.people[id];
    tip.textContent = p.name + " · " + current(p)[2];
    tip.style.left =
      Math.min(e.offsetX + 10, canvas.clientWidth - tip.offsetWidth) + "px";
    tip.style.top = Math.max(e.offsetY - 42, 0) + "px";
  }
};
canvas.onmouseleave = () =>
  (document.getElementById("tip").style.display = "none");
