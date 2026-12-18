const activityColors = {
  睡眠: "#55699b",
  工作: "#d5924d",
  通勤: "#a77358",
  照护: "#c47798",
  学习: "#469fc0",
  社交: "#417e67",
  休闲: "#8ac9aa",
  用餐: "#dac76e",
  生活: "#94a6ad",
};
const durationLabel = (v) =>
  (v >= 60 ? Math.floor(v / 60) + "时" : "") +
  (v % 60 || !v ? (v % 60) + "分" : "");

function dailyRhythm() {
  const chart = $("rhythm");
  chart.hidden = !state.day;
  if (!state.day) return;
  const ctx = $("activity").getContext("2d");
  const slots = Array.from({ length: 288 }, () => ({}));
  for (const p of state.people) {
    if (!p.alive) continue;
    for (const [a, b, , , key] of p.plan) {
      for (let i = a / 5; i < Math.min(b, minute + 5) / 5; i++)
        slots[i][key] = (slots[i][key] || 0) + 1;
    }
  }
  ctx.clearRect(0, 0, 1152, 116);
  slots.forEach((counts, i) => {
    const total = Object.values(counts).reduce((sum, n) => sum + n, 0);
    if (!total) return;
    let y = 116;
    for (const [key, color] of Object.entries(activityColors)) {
      if (!counts[key]) continue;
      const size = (116 * counts[key]) / total;
      ctx.fillStyle = color;
      y -= size;
      ctx.fillRect(i * 4, Math.floor(y), 4, Math.ceil(size) + 1);
    }
  });
  const counts = slots[Math.min(287, minute / 5)];
  $("activityKey").innerHTML = Object.entries(activityColors)
    .map(
      ([name, color]) =>
        '<span><i class="dot" style="--dot:' +
        color +
        '"></i>' +
        name +
        " <b>" +
        (counts[name] || 0) +
        "</b></span>",
    )
    .join("");
  $("sample").textContent =
    minute === 1440 ? "23:55 · 人数" : hh(minute) + " · 人数";
}
function timePanel(p) {
  if (!p.alive || !p.plan.length) return "";
  const [a, b, title, place] = p.plan.at(-1);
  const until = b + (p.queue || []).reduce((sum, x) => sum + x[0], 0);
  const next =
    until >= 1440
      ? p.sleep_left
        ? "次日 " + hh(p.sleep_left)
        : "次日"
      : hh(until);
  const clock = minute === 1440 ? "全日已结算" : title + " · " + places[place];
  const line =
    minute === 1440
      ? "已记录 " +
        durationLabel(Object.values(p.minutes).reduce((sum, n) => sum + n, 0))
      : hh(a) + "–" + hh(b) + " · 剩余 " + durationLabel(b - minute);
  const record = p.decisions
    .map(
      ([t, what, why, kind]) =>
        '<div class="choice"><time>' +
        hh(t) +
        "</time><div><b>" +
        what +
        "</b> · " +
        kind +
        "<p>" +
        why +
        "</p></div></div>",
    )
    .reverse()
    .join("");
  const conflicts = p.missed
    .map(([t, what, why]) => row(hh(t) + " " + what, why))
    .join("");
  return (
    '<div class="now"><b>' +
    clock +
    "</b><p>" +
    line +
    "</p>" +
    (minute < 1440 ? "<p>下次可决策约 " + next + "</p>" : "") +
    "</div>" +
    row("常规窗口 / 决策记录", (p.windows || 0) + " / " + p.decisions.length) +
    row("睡眠债 / 未读通知", durationLabel(p.debt) + " / " + p.inbox.length) +
    (p.displaced
      ? row("退出职业", p.previous_job) +
        row("转岗培训", p.training + " / 3") +
        row(
          p.returned ? "首次复工" : p.hours ? "首班进行中" : "等待复工",
          p.returned
            ? "第 " + p.returned + " 天"
            : p.hours
              ? "尚未结班"
              : state.day - p.displaced + " 天",
        )
      : "") +
    (p.case_log?.length
      ? row(
          "最近一次接触",
          "第 " + p.case_log.at(-1)[0] + " 天 · " + p.case_log.at(-1)[1],
        ) +
        row(
          "健康状态",
          p.sick
            ? "病休至第 " + p.sick_until + " 天"
            : p.incubating
              ? "新增病例"
              : "已恢复",
        ) +
        row("今日病休补助", p.support || 0)
      : "") +
    row("目标", p.goal) +
    row("住房", p.home ? "自住" : p.outer ? "外围租住" : "核心区租住") +
    (p.extraCommute ? row("额外单程通勤", p.extraCommute + " 分钟") : "") +
    (p.loan ? row("未还设备款", p.loan + " 币") : "") +
    (p.tool
      ? row(
          "生产线 / 技术",
          1 + (p.lines || 0) + " 条 · " + (p.upgraded ? "已升级" : "常规"),
        )
      : "") +
    (p.rawLost ? row("原料短缺损失", p.rawLost + " 件") : "") +
    (p.pensioner ? row("今日养老金", p.pension + " 币") : "") +
    (p.away ? row("外出务工至", "第 " + p.away_until + " 天") : "") +
    (p.newCourse ? row("教育支持", "免费夜校") : "") +
    (p.extraTax ? row("累进附加税", p.extraTax + " 币") : "") +
    meter("精力", p.energy) +
    meter("饱腹", p.satiety) +
    meter("社交需求", p.social_need) +
    "<h3>时间分配 · 已过 " +
    durationLabel(Object.values(p.minutes).reduce((a, b) => a + b, 0)) +
    "</h3>" +
    Object.entries(p.minutes)
      .map(([k, v]) =>
        row(
          '<i class="dot" style="--dot:' + activityColors[k] + '"></i>' + k,
          durationLabel(v),
        ),
      )
      .join("") +
    (conflicts ? "<h3>错过的机会</h3>" + conflicts : "") +
    "<h3>决策记录</h3>" +
    (record || empty("尚未做出决定"))
  );
}
