const $ = (id) => document.getElementById(id);
let state,
  who = 0,
  page = 0,
  tab = 0,
  layer = 0,
  minute = 720,
  playing = false,
  busy = false;
const code = (i) => "P" + String(i).padStart(3, "0");
const hh = (m) =>
  String(Math.floor(m / 60)).padStart(2, "0") +
  ":" +
  String(m % 60).padStart(2, "0");
const num = (v) => Number(v.toFixed(2));
const person = (i) => state.people[i];
const row = (l, r) =>
  '<div class="row">' + l + '<div class="grow"></div><b>' + r + "</b></div>";
const empty = (t) => '<p style="padding:12px 0">' + t + "</p>";
const meter = (k, v) =>
  row(k, "<span>" + num(v) + "</span>").replace(
    "<b>",
    '<div class="barline"><i style="width:' + v + '%"></i></div><b>',
  );
const buddy = (id, type) =>
  '<button class="person" data-person="' +
  id +
  '">' +
  person(id).name +
  " <small>" +
  type +
  '</small><div class="grow"></div>›</button>';
const topics = [
  "生活条件",
  "资产基尼",
  "前 10% 资产占比",
  "实际雇佣份数",
  "互认友谊",
  "设备持有人",
  "雇主 · 旧固定采样",
  "受雇 · 旧固定采样",
  "未成年人",
  "伴侣对数",
  "近期雇主",
  "近期受雇",
  "自由时间基尼",
  "人均自由分钟",
  "清醒时间自主占比 %",
  "平均睡眠债 · 分",
  "睡眠债基尼",
  "人均学习分钟",
  "人均社交分钟",
  "机会错失率 %",
  "人均可用常规窗口",
  "人均决策记录",
  "全镇产量",
  "商品成交量",
  "市场单价",
  "人均通勤分钟",
  "岗位退出涉及人数",
  "尚未完成新班次",
  "未完成培训",
  "已首次复工",
  "复工者平均等待天数",
  "新增病例",
  "当前病休",
  "停课与停托 · 1 为是",
  "成人照护总小时",
  "成人病休人数",
  "病休补助支出",
  "设备欠款余额",
  "新增赊购金额",
  "作坊清算数",
  "累计未收回款",
  "实际房租总额",
  "自住房估价",
  "自住业主",
  "外围租户",
  "断供损失件数",
  "剩余原料储备",
  "外流与退休人数",
  "养老金支出",
  "累进附加税",
  "免费夜校报名",
  "累计并购",
  "作坊产线总数",
  "产线集中度 HHI",
  "已升级作坊",
  "新能源采购件数",
  "新能源独立生产者",
  "未招满名额",
  "受雇者平均日薪",
  "今日实际雇主人数",
  "初始居民生活均分",
  "在世初始居民",
  "成人净资产中位数",
  "成人负净值人数",
  "自用商品件数",
  "成人缺餐次数",
  "连续三窗雇主 · 每窗 ≥15 天",
  "连续三窗受雇 · 每窗 ≥15 天",
  "雇主 · 84 天中 ≥43 天",
  "受雇 · 84 天中 ≥43 天",
  "雇主 · 180 天中 ≥91 天",
  "受雇 · 180 天中 ≥91 天",
  "已观察 84 天的成人",
  "已观察 180 天的成人",
  "比较新报价人数",
  "拒绝新报价人数",
  "续约份数",
  "当日开放岗位",
  "当日生产投入费用",
  "回访成交件数",
  "技能中位数",
  "技能 ≥29.99 的成人",
];
const keys = [
  "happy",
  "gini",
  "top",
  "contracts",
  "ties",
  "assets",
  "stableBoss",
  "stableWorker",
  "children",
  "couples",
  "owners",
  "workers",
  "freeGini",
  "freeMinutes",
  "autonomy",
  "debtMinutes",
  "debtGini",
  "studyMinutes",
  "socialMinutes",
  "missedRate",
  "windows",
  "choices",
  "output",
  "salesUnits",
  "price",
  "transit",
  "displaced",
  "unplaced",
  "training",
  "reemployed",
  "returnDays",
  "cases",
  "sick",
  "schoolClosed",
  "careHours",
  "sickAbsent",
  "sickSupport",
  "loans",
  "financed",
  "failures",
  "badDebt",
  "rentPaid",
  "housingPrice",
  "homes",
  "periphery",
  "materialLoss",
  "reserve",
  "absentLabor",
  "pensions",
  "reformTax",
  "courses",
  "mergers",
  "lines",
  "concentration",
  "upgrades",
  "greenSales",
  "greenJobs",
  "vacancies",
  "averagePay",
  "activeBoss",
  "founderHappy",
  "founders",
  "netMedian",
  "negativeNet",
  "ownUse",
  "missedMeals",
  "alignedBoss",
  "alignedWorker",
  "majority84Boss",
  "majority84Worker",
  "majority180Boss",
  "majority180Worker",
  "eligible84",
  "eligible180",
  "entrants",
  "declines",
  "renewals",
  "postings",
  "inputCosts",
  "repeatSales",
  "skillMedian",
  "skillCeiling",
];
const focusKeys = {
  innovation: [
    "upgrades",
    "displaced",
    "unplaced",
    "reemployed",
    "contracts",
    "output",
  ],
  credit: ["loans", "financed", "failures", "badDebt", "contracts", "assets"],
  housing: [
    "housingPrice",
    "rentPaid",
    "homes",
    "periphery",
    "transit",
    "freeMinutes",
  ],
  resources: [
    "reserve",
    "materialLoss",
    "price",
    "output",
    "salesUnits",
    "contracts",
  ],
  population: [
    "absentLabor",
    "pensions",
    "averagePay",
    "careHours",
    "contracts",
    "vacancies",
  ],
  reform: [
    "reformTax",
    "courses",
    "studyMinutes",
    "unplaced",
    "freeGini",
    "top",
  ],
  merger: [
    "mergers",
    "concentration",
    "lines",
    "averagePay",
    "price",
    "assets",
  ],
  boom: [
    "greenJobs",
    "greenSales",
    "vacancies",
    "averagePay",
    "contracts",
    "output",
  ],
  automation: keys.slice(26, 31),
  wave: keys.slice(31, 37),
};
let chartMode = "当前冲击";
function chartGroups() {
  const code =
    state.cfg.scenario !== "none"
      ? state.cfg.scenario
      : Object.keys(state.regimes).at(-1);
  const focused =
    focusKeys[code] ||
    (state.reform
      ? focusKeys.automation
      : state.history.some((v) => v.cases)
        ? focusKeys.wave
        : keys.slice(0, 10));
  return {
    当前冲击: [...new Set([...focused, "gini", "happy"])],
    社会分层: [...keys.slice(0, 6), ...keys.slice(-16, -8), ...keys.slice(6, 12), "activeBoss", "founderHappy", "founders", "netMedian", "negativeNet"],
    劳动市场: ["contracts", "activeBoss", "averagePay", "vacancies", ...keys.slice(-8), "output", "salesUnits"],
    时间与生活: [...keys.slice(12, 22), "missedMeals"],
    就业与疫情: keys.slice(26, 37),
    产业与资源: [
      ...keys.slice(22, 26),
      ...keys.slice(45, 47),
      ...keys.slice(51, keys.indexOf("activeBoss")),
      "ownUse",
    ],
    信贷与住房: keys.slice(37, 45),
    人口与保障: [
      ...keys.slice(47, 51),
      "careHours",
      "sickSupport",
      "averagePay",
      "children",
    ],
  };
}

const colors = ["#0a896b", "#b6763e", "#8375ae", "#287ca3", "#369486"];
function spark(c, series, color, full = false) {
  const p = c.getContext("2d"),
    w = c.width,
    h = c.height;
  if (!series.length) return;
  const vals = series.length > 1 ? series : [series[0], series[0]];
  let lo = Math.min(...vals),
    hi = Math.max(...vals);
  if (full) {
    for (let k of [0.12, 0.5, 0.88])
      line(
        p,
        [
          [0, k * h],
          [w, k * h],
        ],
        "#e8efeb",
        2,
      );
  }
  let pts = vals.map((v, i) => [
    (i * w) / (vals.length - 1),
    h * (0.88 - 0.76 * (hi === lo ? 0.5 : (v - lo) / (hi - lo))),
  ]);
  let grad = p.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, color + "44");
  grad.addColorStop(1, color + "02");
  poly(p, [[0, h], ...pts, [w, h]], grad);
  line(p, pts, color, 4);
  disk(p, w - 5, pts.at(-1)[1], 5, color);
}
function summary() {
  const h = state.history,
    m = h.at(-1);
  $("stats").innerHTML = [
    ["在世居民", m.population, "population"],
    ["生活均分", m.happy, "happy"],
    ["资产基尼", m.gini.toFixed(3), "gini"],
    ["当日雇佣", m.contracts, "contracts"],
    ["互认友谊", m.ties, "ties"],
  ]
    .map(
      ([title, v, k], i) =>
        '<div class="metric"><span>' +
        title +
        "</span><b>" +
        v +
        '</b><canvas width="200" height="72" id="mini' +
        i +
        '"></canvas></div>',
    )
    .join("");
  ["population", "happy", "gini", "contracts", "ties"].forEach((k, i) =>
    spark(
      $("mini" + i),
      h.slice(-60).map((a) => a[k]),
      colors[i],
    ),
  );
  if (page !== 2) return;
  const compare = state.reference?.find((t) => t.day === state.day);
  const groups = chartGroups();
  const selection = groups[chartMode];
  function observed(k, day) {
    if (/^(aligned|majority84|stable)/.test(k)) return day.eligible84 > 0;
    if (k.startsWith("majority180")) return day.eligible180 > 0;
    return true;
  }
  function seriesFor(k) {
    return h.filter((t) => observed(k, t));
  }
  $("charts").innerHTML =
    '<div class="chartNav">' +
    Object.keys(groups)
      .map(
        (name) =>
          '<button type="button" data-category="' +
          name +
          '" aria-pressed="' +
          (chartMode === name) +
          '">' +
          name +
          "</button>",
      )
      .join("") +
    "</div>" +
    selection
      .map(
        (k, i) =>
          '<div class="panel"><div class="row"><h2>' +
          topics[keys.indexOf(k)] +
          '</h2><div class="grow"></div><b>' +
          (observed(k, m) ? m[k] : "观察期未满") +
          (k === "top" ? "%" : "") +
          "</b></div>" +
          (state.parent && observed(k, m)
            ? "<p>原世界 " +
              state.parent +
              " 同日 · " +
              (compare
                ? compare[k] +
                  "　差值 " +
                  (m[k] > compare[k] ? "+" : "") +
                  Number((m[k] - compare[k]).toFixed(4))
                : "仅完整日对照") +
              "</p>"
            : "") +
          '<canvas id="chart' +
          i +
          '" width=860 height=196></canvas><p>' +
          (observed(k, m)
            ? "第 " + seriesFor(k)[0].day + " 至 " + m.day + " 天 · 最低 " +
              Math.min(...seriesFor(k).map((t) => t[k])) +
              " · 最高 " + Math.max(...seriesFor(k).map((t) => t[k]))
            : "有完整观察记录后显示趋势") +
          "</p></div>",
      )
      .join("") +
    '<div class="panel"><h2>当日市场</h2>' +
    Object.entries(state.market)
      .map(([k, v]) =>
        row(
          {
            supply: "供给",
            demand: "需求",
            sold: "付费成交",
            ownUse: "自用",
            repeat: "回访成交",
            price: "单价",
            waste: "损耗",
            recovered: "回收发放（份）",
            recoveryCost: "回收处理费（币）",
            reserveOpen: "期初储备（份）",
            reserveExpired: "到期损耗（份）",
            reserveReleased: "从储备发放（份）",
            reserveStored: "新入库（份）",
            reserveTarget: "按需目标库存（份）",
            reserveClose: "期末储备（份）",
            freshPacks: "当日回收直发（份）",
            storageCost: "入库保鲜费（币）",
            eligible: "符合领取条件（人）",
            unserved: "未领到（人）",
            familyMeals: "家庭分餐（餐）",
            otherSupport: "其他监护人出资（币）",
          }[k],
          v,
        ),
      )
      .join("") +
      (state.meals
        ? [["成人", state.meals.adult], ["儿童", state.meals.child]]
            .map(([name, group]) =>
              row(name + "全天零餐 / 人数", group.zero + " / " + group.n) +
              row(name + "距三餐合计缺口", group.gap + " 餐"))
            .join("")
        : row("全天进餐统计", "日末结算")) +
    Object.entries(state.development || {}).map(([k, v]) => row({
      healthMean: "平均营养健康指数", healthLow: "健康指数低于 80（人）",
      support: "儿童平均学习准备度", lessons: "学校及居家课程（分钟）",
      care: "儿童获得照护（分钟）",
    }[k], v)).join("") +
    row("成人现金", m.adultCash) +
    row("未成年人现金", m.childCash) +
    row("公共账户", state.fund) +
    row("全镇现金合计", state.total) +
    "</div>" +
    societyPanel() +
    '<div class="panel"><h2>如何判断分层</h2><p style="line-height:2;margin-top:16px">以成年居民现金、设备折余值和住房估价减设备欠款计算资产分布，基尼和前 10% 占比将负净值截为零，净资产中位数保留负值。最近 28 天超过一半的天数实际雇人或受雇才归类，少于 7 天不判定。连续三窗从观察日倒推 84 天，分成三个 28 天段，每段至少 15 天。旧固定采样要求最近三个固定采样日的滚动位置和当前一致。两种计数均可为零。收入差距或一次雇佣本身不能证明阶级固化。</p></div>';
  document.querySelectorAll("[data-category]").forEach((btn) => {
    btn.onclick = () => {
      chartMode = btn.dataset.category;
      summary();
      eventsPanel();
    };
  });
  selection.forEach((k, i) =>
    spark(
      $("chart" + i),
      seriesFor(k).map((t) => t[k]),
      colors[i % 5],
      true,
    ),
  );
}
function developmentProfile(p) {
  if (!p.alive || p.born >= state.day || !state.day) return "";
  let html = "";
  if (state.cfg.nutrition_health && p.health_load != null) {
    const h = p.nutrition_health;
    html += row("营养健康 · 最近结算", h == null ? "待结算" : h.toFixed(2) + " / 100");
    html += row("当日生产效率系数", (100 - 20 * p.health_load).toFixed(2) + "%");
    if (p.nutrition_week?.length) html += row("已结算餐数 · 近七日", p.nutrition_week.join(" · "));
  }
  if (state.cfg.child_growth && p.age < 18 && p.care_kind != null) {
    if (p.readiness != null) html += row("学习准备度 · 最近结算", p.readiness.toFixed(2) + " / 100");
    if (state.minute === 1440) {
      html += row(p.care_kind + " · 当日", p.care_minutes + " 分钟");
      html += row("学校及居家课程", p.school_minutes + " 分钟");
      html += row("成长记录", p.development_days + " 天");
    }
  }
  if (p.education_total != null) html += row("累计课程", p.education_total + " 分钟");
  return html;
}
function profile() {
  const p = state.person;
  $("profile").innerHTML =
    '<div class="profile"><canvas width="24" height="24" id="face"></canvas><div><b>' +
    p.name +
    '</b><span class="badge" title="最近 28 天占多数的劳动位置，至少观察 7 天">近期 · ' +
    p.role +
    "</span><small>" +
    code(p.id) +
    " · " +
    p.age +
    " 岁 · 当日 " +
    (p.alive ? p.job : "已离世") +
    '</small></div></div><div class="trio">' +
    [
      ["可用现金", p.cash],
      ["生活条件", p.welfare],
      ["心情", p.mood > 0 ? "+" + p.mood : p.mood],
    ]
      .map(([k, v]) => "<div><small>" + k + "</small><b>" + v + "</b></div>")
      .join("") +
    "</div>" + developmentProfile(p);
  portrait($("face"), p.id);
  const friends = person(who).friends;
  const validDays = p.history.filter((x) => x !== "学习");
  const workSummary = validDays.length
    ? row(
        "近 " + validDays.length + " 天 · 雇人 / 受雇 / 自营",
        ["雇主", "受雇", "自营"]
          .map((x) => validDays.filter((v) => v === x).length)
          .join(" / "),
      )
    : "";
  let content = "";
  if (tab === 0) {
    content =
      timePanel(p) +
      "<h3>今日行程</h3>" +
      (p.plan
        .map(
          ([a, z, t, s]) =>
            '<div class="row slot"><time>' +
            hh(a) +
            '</time><i class="dot" style="--dot:' +
            colors[s % 5] +
            '"></i>' +
            t +
            '<div class="grow"></div><small>' +
            places[s] +
            "</small></div>",
        )
        .join("") || empty("起点快照 · 尚未生成日程")) +
      "<h3>行动依据</h3>" +
      ((p.reasoning || [])
        .map((t) => '<p class="why">' + t + "</p>")
        .join("") || empty("尚无决策记录")) +
      "<h3>生活记录</h3>" +
      ([...p.diary]
        .reverse()
        .map(([d, i, type, t]) => row("<small>D" + d + "</small>", t))
        .join("") || empty("等待第一段经历"));
  } else if (tab === 1) {
    content =
      "<h3>家庭</h3>" +
      [
        ...(p.partner == null ? [] : [buddy(p.partner, "伴侣")]),
        ...p.parents.map((i) => buddy(i, "家长")),
        ...p.kids.map((i) => buddy(i, "孩子")),
      ].join("") +
      (p.expect ? row("预计迎接孩子", "第 " + p.expect + " 天") : "") +
      "<h3>朋友 · " +
      friends.length +
      "</h3>" +
      (friends
        .map((i) =>
          buddy(i, "好感 " + p.links[i].l + " · 信任 " + p.links[i].t),
        )
        .join("") || empty("暂无互认朋友")) +
      (state.cfg.civic ? "<h3>最近来信</h3>" +
        ((p.letters||[]).map(([d,n,m])=>row("D"+d+" "+safeText(n),safeText(m))).join("") || empty("暂无来信")) +
        "<h3>转述 · 尚未核实</h3>" +
        (p.news||[]).map(([d,n,o,m])=>row("D"+d+" "+safeText(n),safeText(o+" · "+m))).join("") :
      "<h3>最近交流 · 规则模板</h3>") +
      p.chat
        .slice()
        .reverse()
        .map(([d, i, t]) => row("D" + d, t))
        .join("");
  } else if (tab === 2) {
    content =
      "<h3>生活条件</h3>" +
      ["睡眠", "实际进餐", "现金", "联结", "自主", "技能"]
        .map((k, i) => meter(k, p.parts[i]))
        .join("") +
      row("今日进餐 / 缺餐", (p.meals || 0) + " / " + (p.missed_meals || 0)) +
      (state.cfg.civic ? researchDetails(p) : "<h3>五维倾向 · 规则值</h3>" +
      ["开放", "尽责", "外向", "宜人", "情绪敏感"]
        .map((k, i) => meter(k, p.traits[i]))
        .join("") +
      row("群体认同 · 规则估计", num(p.identity)) +
      row(
        "接触样本",
        Object.values(p.circles || {}).reduce((a, b) => a + b, 0),
      ) +
      row(
        "感知设备持有率差",
        p.belief == null ? "证据不足" : p.belief + " 个百分点",
      ) +
      Object.entries(p.group)
        .map(([k, v]) => row("对" + k + "的经验项", v))
        .join("") +
      "") +
      row("激活度", p.drive) +
      row("精力", p.energy) +
      "<h3>近期劳动位置 · 每 28 天</h3><p>" +
      (p.career.join(" → ") || "观察天数不足") +
      "</p>" +
      (p.debate || [])
        .map((d) => '<p class="why">D' + d[0] + " · " + d[1] + "</p>")
        .join("") +
      (state.cfg.civic ? "" : "<p>认同和倾向由程序计算。交流与议题为模板，不能作为居民自述。</p>");
  } else {
    content =
      workSummary +
      row("家庭照护", (p.care || 0) + " 小时") +
      (p.late_shift && p.hours ? row("本日履约", "照护后错峰出发") : "") +
      row("今日工资", p.paid || 0) +
      row("销售回款", p.sales || 0) +
      row("生产投入", p.input_cost || 0) +
      row("税前经营净流量", minute === 1440 ? p.profit || 0 : "日末结算") +
      row("通用技能 / 最强专业", (p.general || 0).toFixed(2) + " / " + Math.max(0, ...(p.specialty || [])).toFixed(2)) +
      row("剩余餐数", p.pantry ?? p.saved_food) +
      (state.cfg.recover_food || state.cfg.reserve_food
        ? row("回收物资", p.recovered_pack ? (p.from_reserve ? "跨日储备一份" : "当晚回收一份") : "未领取")
        : "") +
      (state.cfg.family_supper ? row("分出 / 收到（餐）", (p.meal_given || 0) + " / " + (p.meal_received || 0)) : "") +
      row("儿童食物款净收支", (p.balance || []).reduce((total, [name, amount]) =>
        name === "抚养" ? total + amount : total, 0) + " 币") +
      row("近 84 天 · 雇人 / 受雇", p.labor_days?.length >= 84
        ? ["雇主", "受雇"].map((role) => p.labor_days.slice(-84).filter((r) => r === role).length).join(" / ")
        : "观察期未满") +
      row("实物库存", p.stock) +
      row("今日计算配额", p.compute || 0) +
      row("设备剩余寿命", p.tool + " 天") +
      row("今日净变化", p.balance_day || 0) +
      (p.worker != null ? buddy(p.worker, "今天的雇主") : "") +
      (p.staff || []).map((i) => buddy(i, "今天的雇员")).join("") +
      "<h3>资金明细</h3>" +
      p.balance.map(([k, v]) => row(k, v > 0 ? "+" + v : v)).join("");
  }
  const previous = $("detail").scrollTop;
  $("detail").innerHTML = content;
  $("detail").scrollTop = previous;
  highlight();
}
function highlight() {
  $("minute").disabled = !state.day || state.day === state.history[0].day;
  $("minute").value = state.day ? minute : 0;
  $("branch").disabled = minute !== 1440;
  $("fork").disabled = minute !== 1440;
  $("fork").title = minute !== 1440 ? "请先推进至 24:00 后分支" : "";
  dailyRhythm();
  $("hour").textContent = state.day ? hh(minute) : "初始快照";
  document.querySelectorAll(".slot").forEach((el, i) => {
    let [a, b] = state.person.plan[i];
    el.classList.toggle("hit", a <= minute && minute < b);
  });
}
function matches() {
  let term = $("search").value.trim().toLowerCase();
  return state.people.filter((p) =>
    (p.name + code(p.id) + p.job + p.role).toLowerCase().includes(term),
  );
}
function roster() {
  let rows = matches();
  const index = $("sort").selectedIndex;
  if (index)
    rows.sort(
      (a, b) =>
        [
          0,
          b.cash - a.cash,
          a.welfare - b.welfare,
          b.friends.length - a.friends.length,
        ][index],
    );
  $("roster").innerHTML =
    rows
      .map(
        (p) =>
          '<button class="' +
          (who === p.id ? "selected" : "") +
          '" data-person="' +
          p.id +
          '"><small>' +
          code(p.id) +
          "</small><b>" +
          p.name +
          "</b><span>" +
          p.job +
          '</span><div class="grow"></div><span>' +
          p.cash +
          ' 币</span><span class="badge">' +
          (p.alive ? "近期 · " + p.role : "已离世") +
          "</span></button>",
      )
      .join("") || empty("没有匹配的居民");
}
function feed() {
  let rows = state.events.filter(
    (a) => !$("filter").selectedIndex || a[2] === $("filter").value,
  );
  $("eventCount").textContent = rows.length + " 条";
  $("events").innerHTML =
    rows
      .slice()
      .reverse()
      .map(
        ([d, i, type, t]) =>
          '<button data-person="' +
          i +
          '"><span class="badge">' +
          type +
          "</span><b>" +
          person(i).name +
          "</b>" +
          t +
          "</button>",
      )
      .join("") ||
    empty(
      state.day
        ? "当日没有此类事件"
        : "所有居民从相同资产、技能和关系起步。点击运行开始观察。",
    );
}
function societyPanel() {
  if (!state.cfg.civic) return "";
  const s = state.survey;
  const fiscal = state.treasury;
  const rates = Object.entries(state.sectors || {}).map(([sector, m]) =>
    row(sector, [m.supply, m.private, m.public, m.unused].join(" / "))).join("");
  if (!rates) return "";
  const overview = s.reports == null ? "" :
    '<div class="panel"><h2>生活与共同活动</h2>' +
    row("自主社团 / 今日共同行动", s.clubs + " / " + s.joint) +
    row("主观满意度 · 当日报告", s.reports ? s.reported + " / 10（" + s.reports + " 人）" : "无自报") +
    row("有可量化目标的居民", s.goalCount) +
    row("可比社交选择 · 次", s.matched) +
    row("零餐 · 未到晚市", s.missedMarket) + row("零餐 · 钱不足", s.noCash) +
    row("零餐 · 足额下单未买到", s.unfilledFood) + row("零餐 · 其余", s.otherZero) +
    row("公共期初 / 收入 / 支出 / 期末", [fiscal.opening, fiscal.receipts, fiscal.outgoings, fiscal.closing].join(" / ")) +
    row("其中公共返还", fiscal.rebates) + "</div>";
  return '<div class="panel"><h2>晚市供需</h2><p>供应 / 私人使用 / 公共采购 / 损耗或闲置</p>' +
    rates + row("农业留存至晚市后", state.sectors["农业"].carry) + "</div>" + overview;
}
function safeText(value) {
  const el = document.createElement("span");
  el.textContent = value;
  return el.innerHTML;
}
function researchDetails(p) {
  const rating = p.reports?.at(-1);
  const profile = state.portrait;
  const group = state.membership;
  return "<h3>个人目标与自报</h3>" +
    row("目标", safeText(p.goal)) +
    row("目标进度", p.goalProgress == null ? "尚无量化目标" : p.goalProgress + "%") +
    row("生活满意度", rating ? "D" + rating[0] + " · " + rating[1] + " / 10" : "无自报") +
    row("社团", group ? group.name + " · " + group.members.length + " 人" : "未加入") +
    row("有亲历交易的对象", Object.keys(p.experience || {}).length) +
    (p.lastReflection ? "<p>" + safeText(p.lastReflection) + "</p>" : "") +
    (profile.n ? row("五项自评（1–5）",profile.dimensions.join(" / ")) +
      row("探索性偏好 · 非量表",profile.exploratory + " · " + profile.n + " 次") : "") +
    "<h3>行为倾向 · 规则更新</h3>" +
    ["开放", "尽责", "外向", "宜人", "情绪敏感"].map((k,i)=>meter(k,p.traits[i])).join("") +
    "<p>行为倾向和生活条件由环境计算。群体认同须另行审阅原话与可比选择。</p>";
}
function eventsPanel() {
  const shock = state.shock;
  const m = state.history.at(-1);
  const conditions = [];
  for (const [key, period] of Object.entries(state.regimes)) {
    const list = focusKeys[key]
      .slice(0, 3)
      .map((k) => topics[keys.indexOf(k)] + " " + m[k]);
    conditions.push(
      "<strong>" +
        period.name +
        "</strong> · 第 " +
        period.start +
        (period.end ? "–" + period.end + " 天" : " 天起长期生效") +
        "　" +
        list.join("　"),
    );
  }
  if (state.reform)
    conditions.push(
      "第 " +
        state.reform +
        " 天起退出 9 个职业 · 受影响 " +
        m.displaced +
        " 人，未完成新班次 " +
        m.unplaced +
        " 人，已首次复工 " +
        m.reemployed +
        " 人",
    );
  if (m.sick || m.cases)
    conditions.push(
      "新增 " +
        m.cases +
        " 人 · 病休 " +
        m.sick +
        " 人 · " +
        (m.schoolClosed ? "暂停到校与集中托育" : "正常开学") +
        " · 今日补助 " +
        m.sickSupport +
        " 币",
    );
  const panel = $("impact");
  panel.hidden = !conditions.length;
  function reason(p) {
    if (p.sick) return "病休";
    if (p.incubating) return "新增";
    if (p.displaced && !p.returned) return "转岗";
    if (p.away) return "外出";
    if (p.pensioner) return "退休";
    if (state.regimes.housing && p.outer) return "外围租户";
    if (state.regimes.credit && p.loan) return "分期";
    if (p.lines) return "并购";
    if (p.upgraded) return "已升级";
    if (p.greenAssigned) return "新能源经历";
    return "";
  }
  const affected = state.people.filter((p) => p.alive && reason(p));
  panel.innerHTML =
    conditions.map((t) => "<div>" + t + "</div>").join("") +
    (affected.length
      ? '<div class="affected">追踪居民 ' +
        affected
          .slice(0, 6)
          .map(
            (p) =>
              '<button data-person="' +
              p.id +
              '">' +
              p.name +
              " · " +
              reason(p) +
              "</button>",
          )
          .join("") +
        "</div>"
      : "");
  const banner = $("notice");
  banner.hidden = !shock;
  if (shock) {
    banner.className = shock.kind === "压力" ? "stress" : "";
    banner.innerHTML =
      "<strong>" +
      shock.name +
      "</strong><span>第 " +
      shock.start +
      "–" +
      shock.end +
      " 天</span><b>" +
      shock.kind +
      "</b><div>" +
      shock.description +
      "</div>";
  }
  if (page !== 2) return;
  const seen = new Map();
  for (const point of state.history) {
    if (point.shock && !seen.has(point.shockStart))
      seen.set(point.shockStart, point);
  }
  const box = document.createElement("section");
  box.className = "panel incidents";
  box.innerHTML =
    "<h2>全镇事件记录</h2><p>空档日触发概率 " +
    state.cfg.event_rate +
    "% · 选择事件查看首个存档日</p>";
  for (const point of [...seen.values()].reverse()) {
    const button = document.createElement("button");
    button.textContent =
      "第 " +
      point.shockStart +
      (point.shockEnd === point.shockStart ? "" : "–" + point.shockEnd) +
      " 天 · " +
      point.shock;
    button.onclick = () => {
      stop();
      if (point.day <= state.last) seek(point.day, 1440);
      else seek(point.day, minute);
      document.querySelector("nav button").click();
      window.scrollTo(0, 0);
    };
    box.append(button);
  }
  if (!seen.size) box.append("暂无外部事件");
  const explanation = document.createElement("p");
  explanation.textContent =
    "当日用工份数与雇主人数分别统计。近期位置取近 28 天多数，持续位置最早第 84 天可判定。结构性冲击只标记启动日，存续期见顶部。首次复工按完成首个新班次计算，平均等待仅含已复工者。病休单独记录，可与待转岗状态重合。";
  box.append(explanation);
  $("charts").prepend(box);
}
function render() {
  const s = state,
    base = s.history[0].day;
  $("worlds").innerHTML = s.worlds
    .map(
      ([id, parent, d]) =>
        '<option value="' +
        id +
        '">世界 ' +
        id +
        " · " +
        s.labels[id] +
        (parent ? " · 源自 " + parent : "") +
        "</option>",
    )
    .join("");
  $("worlds").value = s.id;
  $("date").textContent =
    "第 " +
    s.day +
    " 天　/　种子 " +
    s.seed +
    "　·　" +
    (s.cfg.hiring ? "允许雇佣" : "禁止雇佣") +
    "　·　" +
    s.cfg.term +
    " 天合约 · 工时上限 " +
    s.cfg.work_limit +
    " 小时" +
    (s.cfg.scenario === "automation"
      ? " · 培训 " + s.cfg.seats + " 席/天"
      : s.cfg.scenario === "wave"
        ? " · 病休补助 " + s.cfg.sick_pay + " 币/天"
        : s.cfg.event_rate === 0
          ? " · 无随机事件"
          : "") +
    (minute < 1440 ? " · " + hh(minute) + " 日内数据，生活评分沿用上日" : "");
  $("day").textContent = "第 " + s.day + " 天 · 存档至 " + s.last + " 天";
  Object.assign($("slider"), {
    min: base,
    max: Math.max(s.day, s.last),
    value: s.day,
  });
  $("json").href =
    "/snapshot.json?id=" + s.id + "&day=" + s.day + "&minute=" + minute;
  $("csv").href = "/history.csv?id=" + s.id;
  $("grid").classList.toggle("hidden", page === 2);
  $("town").classList.toggle("hidden", page !== 0);
  $("directory").classList.toggle("hidden", page !== 1);
  $("charts").classList.toggle("hidden", page !== 2);
  summary();
  eventsPanel();
  profile();
  feed();
  roster();
  draw();
  statusText();
}
function statusText() {
  $("play").textContent = playing ? "Ⅱ 暂停" : "▶ 运行";
  $("status").textContent =
    state.day <= state.last && (minute < 1440 || state.day < state.last)
      ? playing
        ? "▶ 历史回放"
        : "历史回看"
      : playing
        ? "● 运行中"
        : "已暂停";
}
async function request(data = {}) {
  if (busy) {
    await new Promise((resolve) => setTimeout(resolve, 80));
    return request(data);
  }
  busy = true;
  $("error").textContent = "";
  try {
    const result = await fetch("/api", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ who, ...data }),
    });
    const msg = await result.json();
    if (!result.ok) throw Error(msg.error);
    if (msg.minute == null) {
      $("error").textContent =
        "这是旧版本服务。请用 LifeLab.cmd 启动新版，打开 http://127.0.0.1:8772";
      return;
    }
    state = msg;
    minute = msg.minute;
    who = state.person.id;
    render();
  } catch (e) {
    playing = false;
    $("error").textContent = e.message;
  } finally {
    busy = false;
  }
}
function stop() {
  playing = false;
  statusText();
}
function move(n) {
  const s = state;
  if (s.day > s.last)
    return request({ action: "step", id: s.id, day: s.last, count: n });
  if (s.day < s.last)
    return request({ id: s.id, day: Math.min(s.last, s.day + n) });
  return request({ action: "step", id: s.id, day: s.day, count: n });
}
async function selectAgent(i) {
  if (busy) {
    stop();
    await new Promise((resolve) => setTimeout(resolve, 80));
    return selectAgent(i);
  }
  $("search").value = "";
  $("matches").hidden = true;
  $("detail").scrollTop = 0;
  await request({ id: state.id, day: state.day, minute, who: i });
  if (innerWidth <= 820)
    document.querySelector("aside").scrollIntoView({ behavior: "smooth" });
}
function switcher(selector, key, func) {
  const buttons = document.querySelectorAll(selector);
  buttons.forEach(
    (btn) =>
      (btn.onclick = () => {
        buttons.forEach((b) =>
          b.classList.toggle(key === "page" ? "on" : "active", b === btn),
        );
        func(+btn.dataset[key]);
      }),
  );
}
switcher("nav button", "page", (v) => {
  page = v;
  render();
});
switcher("#layers button", "layer", (v) => {
  layer = v;
  draw();
});
switcher("#tabs button", "tab", (v) => {
  tab = v;
  $("detail").scrollTop = 0;
  profile();
});
document.addEventListener("click", (e) => {
  let btn = e.target.closest("[data-person]");
  if (btn) selectAgent(+btn.dataset.person);
  if (!e.target.closest(".search")) $("matches").hidden = true;
});
$("prev").onclick = () =>
  selectAgent((who + state.people.length - 1) % state.people.length);
$("succ").onclick = () => selectAgent((who + 1) % state.people.length);
$("search").oninput = () => {
  $("matches").hidden = !$("search").value;
  $("matches").innerHTML =
    matches()
      .slice(0, 20)
      .map((p) => buddy(p.id, code(p.id) + " · " + p.job))
      .join("") || "没有匹配的居民";
  roster();
};
$("filter").onchange = feed;
$("sort").onchange = roster;
$("play").onclick = () => {
  playing = !playing;
  statusText();
  if (playing && !state.day) seek(1, 0);
};
$("next").onclick = () => {
  stop();
  move(1);
};
$("fast").onclick = () => {
  stop();
  move(30);
};
$("origin").onclick = () => {
  stop();
  request({ id: state.id, day: state.history[0].day });
};
$("latest").onclick = () => {
  stop();
  request({ id: state.id });
};
function seek(day, target) {
  if (day > state.last && target === 1440) return move(1);
  return request({ id: state.id, day, minute: target });
}
function tick(amount) {
  if (minute === 1440) return seek(state.day + 1, amount);
  return seek(state.day, Math.min(1440, minute + amount));
}
$("tick").onclick = () => {
  stop();
  tick(5);
};
$("minute").oninput = () => {
  stop();
  $("hour").textContent = hh(+$("minute").value);
};
$("minute").onchange = () => {
  stop();
  seek(state.day, +$("minute").value);
};
$("activity").onclick = (e) => {
  if ($("minute").disabled) return;
  stop();
  seek(state.day, 5 * Math.floor((e.offsetX / e.target.clientWidth) * 288));
};
$("slider").onpointerdown = stop;
$("slider").onchange = () => {
  stop();
  seek(+$("slider").value, +$("slider").value > state.last ? minute : 1440);
};
$("worlds").onchange = () => {
  stop();
  request({ id: +$("worlds").value, who: 0 });
};
function settings() {
  stop();
  const inputs = {
    n: ["初始人口", 8, 200],
    seed: ["随机种子", 0, 999999],
    event_rate: ["空档日事件概率 %", 0, 100],
    shock_day: ["指定冲击发生日", 1, 100000],
    seats: ["每日转岗培训名额", 0, 200],
    sick_pay: ["每日病休补助（币）", 0, 50],
    work_limit: ["每日工时上限", 4, 10],
    guarantee: ["基本保障目标（币）", 0, 50],
    term: ["合约天数", 1, 60],
    capital: ["设备价格", 50, 500],
    care: ["托育名额", 0, 500],
    tax: ["税率 %", 0, 80],
    recovery_percent: ["余货可回收比例 %", 0, 100],
    reserve_capacity: ["储备上限（份，0 按初始人数，最多每人一份）", 0, 200],
    year: ["每年天数", 12, 360],
  };
  const cfg = { recovery_percent: 100, reserve_capacity: 0, ...state.cfg, n: state.initial, seed: state.seed };
  let html = "";
  for (let [k, [name, min, max]] of Object.entries(inputs))
    html +=
      "<label>" +
      name +
      '<input type=number name="' +
      k +
      '" required min=' +
      min +
      " max=" +
      max +
      " value=" +
      cfg[k] +
      "></label>";
  html +=
    '<label>额外算力<select name="compute"><option value="off">关闭</option><option value="paid">付费购买</option><option value="universal">全民配额</option></select></label>';
  for (let [k, name] of Object.entries({
    flex_start: "照护后错峰履约（最迟 12:00）",
    joint_food: "监护人合付儿童食物款",
    family_supper: "晚市采购后家庭分餐",
    recover_food: "晚市余货回收（每份公共支出 1 币）",
    reserve_food: "跨日储备（含当晚回收，入库另付 1 币）",
    adaptive_reserve: "按需补库（近 14 晚日均缺口 × 3）",
    nutrition_health: "营养反馈（影响次日体力和工作效率）",
    child_growth: "儿童成长（照护、进餐与学习）",
    public_care: "免费公共托育",
    hiring: "允许私人雇佣",

    family: "恋爱与生育",
    inherit: "允许继承",
    referral: "朋友引荐",
    open_clubs: "全镇随机接触",
  }))
    html +=
      "<label>" +
      name +
      '<input type=checkbox name="' +
      k +
      '" ' +
      (cfg[k] ? "checked" : "") +
      "></label>";
  html =
    '<label>指定一次冲击<select name="scenario"><option value="none">不指定</option>' +
    Object.entries(state.scenarios)
      .map(
        ([key, details]) =>
          '<option value="' + key + '">' + details[0] + "</option>",
      )
      .join("") +
    '</select></label><p id="mechanism"></p>' +
    html;
  html += '<label>监护人照护分配<select name="careMode"><option value="random">随机分配（基线）</option><option value="schedule">优先保障已签班次</option><option value="rotate">按近七天照护负担轮换</option></select></label>';
  $("options").innerHTML = html;
  $("form").elements.careMode.value = cfg.rotate_care ? "rotate" : cfg.coordinate_care ? "schedule" : "random";
  const intervention = $("form").elements.scenario;
  intervention.value = cfg.scenario;
  intervention.onchange = () => {
    $("mechanism").textContent =
      state.scenarios[intervention.value]?.[2] ||
      "按空档日概率抽取事件。设为 0 可创建无随机事件的对照。";
  };
  intervention.onchange();
  $("form").elements.compute.value = cfg.compute;
  const form = $("form").elements;
  form.adaptive_reserve.onchange = () => {
    if (form.adaptive_reserve.checked) form.reserve_food.checked = true;
  };
  form.reserve_food.onchange = () => {
    if (!form.reserve_food.checked) form.adaptive_reserve.checked = false;
  };
  $("settings").showModal();
}
$("setup").onclick = settings;
$("fork").onclick = settings;
$("close").onclick = () => $("settings").close();
$("form").onsubmit = (e) => {
  e.preventDefault();
  const cfg = {};
  for (let el of $("form").elements)
    if (el.name)
      cfg[el.name] =
        el.type === "checkbox"
          ? el.checked
          : el.type === "number"
            ? +el.value
            : el.value;
  const { seed, n, careMode, ...policies } = cfg;
  policies.coordinate_care = careMode === "schedule";
  policies.rotate_care = careMode === "rotate";
  const fresh = e.submitter.id === "fresh";
  policies.learning = false;
  const active = state.regimes[cfg.scenario];
  if (
    !fresh &&
    active &&
    cfg.shock_day > state.day &&
    (!active.end || cfg.shock_day <= active.end)
  ) {
    alert("相同制度仍然生效，请在上次冲击结束后触发或从更早日期分支");
    return;
  }
  if (
    !fresh &&
    cfg.scenario !== "none" &&
    cfg.shock_day <= state.day &&
    (cfg.shock_day !== state.cfg.shock_day ||
      cfg.scenario !== state.cfg.scenario)
  ) {
    alert("请将指定冲击安排在分支日之后");
    return;
  }
  if (
    !fresh &&
    state.reform &&
    cfg.scenario === "automation" &&
    cfg.shock_day > state.day
  ) {
    alert("本世界这批岗位已经退出。请在改革前分支。");
    return;
  }
  if (
    !fresh &&
    (seed !== state.seed || n !== state.initial || cfg.year !== state.cfg.year)
  ) {
    alert("人口、种子与每年天数只能在新世界中设置");
    return;
  }
  $("settings").close();
  request({
    id: state.id,
    day: state.day,
    action: fresh ? "new" : "fork",
    seed,
    n,
    cfg: policies,
    who: fresh ? 0 : who,
  });
};
$("legend").innerHTML = roles
  .map(
    (s, i) =>
      '<span><i class="dot" style="--dot:' +
      palette[i] +
      '"></i>' +
      s +
      "</span>",
  )
  .join("");
setInterval(() => {
  if (!playing || busy || !state) return;
  tick(15 * Number($("speed").value));
}, 150);
async function init() {
  const params = new URLSearchParams(location.search);
  const resident = Number(params.get("who"));
  if (Number.isSafeInteger(resident) && resident >= 0) who = resident;
  await request(params.has("world") ? { id: Number(params.get("world")) } : {});
  if (!state) return;
  if (params.get("panel") === "social")
    document.querySelector('nav button[data-page="2"]').click();
  if (params.get("panel") === "resident")
    document.querySelector('nav button[data-page="1"]').click();
  const day = Number(params.get("day"));
  const minuteOfDay = Number(params.get("minute"));
  if (
    day > state.history[0].day &&
    day <= state.last &&
    minuteOfDay >= 0 &&
    minuteOfDay <= 1440 &&
    minuteOfDay % 5 === 0
  ) {
    await seek(day, minuteOfDay);
  }
}
init();
