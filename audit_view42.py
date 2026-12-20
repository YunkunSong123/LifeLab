"""Build a self-contained viewer from the three daily audit extracts."""

import csv
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "output" / "audit42"
DATES = range(1, 514)


def rows(name):
    reader = gzip.open if name.endswith(".gz") else open
    with reader(ROOT / name, "rt", encoding="utf-8-sig", newline="") as file:
        yield from csv.DictReader(file)


def by_day(name):
    data = list(rows(name))
    if [int(row["日"]) for row in data] != list(DATES):
        raise ValueError(f"{name} 日期不完整或重复")
    return data


def extract():
    checks = by_day("日检.csv.gz")
    supply = by_day("food_supply.csv")
    people = [[] for _ in DATES]
    models, jobs, markets = [], [], []

    def code(names, value):
        if value not in names:
            names.append(value)
        return names.index(value)

    for r in rows("居民日.csv.gz"):
        day = int(r["日"])
        if day not in DATES:
            raise ValueError("居民日期超出范围")
        people[day - 1].append(
            [
                int(r["居民"]),
                code(models, r["模型"]),
                code(jobs, r["职业"]),
                int(r["工作分钟"]),
                int(r["超基础分钟"]),
                int(r["期初餐数"]),
                int(r["全天实吃"]),
                int(r["结余餐数"]),
                code(markets, r["晚市"]),
                int(r["基础工时可赶上晚市"]),
                float(r["幸福"]),
            ]
        )
    days = []
    for check, food, group in zip(checks, supply, people, strict=True):
        group.sort()
        zero = sum(row[6] == 0 for row in group)
        if (
            [row[0] for row in group] != list(range(100))
            or zero != int(check["零餐"])
            or zero != int(food["全镇零餐人数"])
        ):
            raise ValueError(f"第{check['日']}天明细与日报不一致")
        days.append(
            {
                "day": int(check["日"]),
                "event": check["当日事件"],
                "rules": check["生效制度"].replace("|", "、"),
                "happy": float(check["幸福均值"]),
                "zero": zero,
                "stock": int(food["晚市供给份"]),
                "orders": int(food["申请份"]),
                "gap": int(food["总缺口份"]),
                "miss": int(food["首份未获人数"]),
                "people": group,
            }
        )
    return {"days": days, "models": models, "jobs": jobs, "markets": markets}


PAGE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>青禾镇 · 世界一逐日核查</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f5f1;color:#193832;font:15px/1.6 system-ui,"Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1220px;margin:auto;padding:28px 20px}header,nav,.filters,.bar{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
header,.bar{justify-content:space-between}h1,h2,p{margin:0}h1{font-size:26px}h2{font-size:18px}
small,footer,.hint{color:#506662;font-size:13px}button,input,select{font:inherit;border:1px solid #b5c6c0;border-radius:7px;background:white;padding:5px 10px;color:inherit}
button,select,input[type=checkbox]{cursor:pointer}button:hover{background:#deebe4}button:disabled{opacity:.4;cursor:default}input[type=number]{width:82px}select{max-width:100%}
#line{width:100%;accent-color:#08705e;padding:0;margin:14px 0;cursor:pointer}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:#407368;border-radius:12px;overflow:hidden;margin:14px 0}
.stats div{padding:12px 18px;background:#154e43;color:#d2e8df;font-size:14px}.stats b{display:block;color:white;font-size:26px}
#reasons{margin:5px 0 20px}.filters{margin:10px 0}.hint{background:#fff3dd;border-left:3px solid #c18534;padding:8px 12px;color:#775023}
.scroll{border:1px solid #d6dfda;max-height:65vh;overflow:auto;background:white;border-radius:9px;margin:12px 0}
table{border-collapse:separate;border-spacing:0;width:100%;white-space:nowrap;text-align:right;font-size:14px}
th,td{padding:8px 10px;border-bottom:1px solid #e6ece9}th{background:#e1ebe6;position:sticky;top:0;z-index:1}
td:first-child,th:first-child{position:sticky;left:0;background:#edf3ef;font-weight:650}th:first-child{z-index:2}
td:nth-child(2),th:nth-child(2),td:nth-child(3),th:nth-child(3){text-align:left}
tr.zero td{background:#fff2e9}tr.zero td:nth-child(7){font-weight:700;color:#a23919}tbody tr:hover td{background:#e1f3ed}
@media(max-width:740px){main{padding:16px 12px}.stats{grid-template-columns:1fr 1fr}.stats div{padding:8px 12px}.stats b{font-size:22px}h1{font-size:22px}}
</style>
<main>
<header><div><small>青禾镇　/　世界一　/　0.34 封存数据</small><h1>逐日核查</h1></div>
<nav><button id="prev">前一天</button><label>第 <input id="day" type="number" min="1" max="513" value="1"> 天</label><button id="next">后一天</button><button id="last">末日</button></nav></header>
<input type="range" id="line" min="1" max="513" value="1" aria-label="选择日期">
<div class="bar"><h2 id="date"></h2><span id="event"></span></div>
<div class="stats">
<div>全天零餐人数<b id="zero"></b></div><div>晚市供给 / 申请（份）<b id="supply"></b></div>
<div>申请缺口（份）<b id="gap"></b></div><div>全镇幸福均值<b id="happy"></b></div></div>
<p id="reasons"></p>
<div class="bar"><h2>居民明细</h2><span id="count" aria-live="polite"></span></div>
<div class="filters"><label>居民编号 <input id="resident" type="number" min="0" max="99" placeholder="0–99"></label>
<select id="model" aria-label="模型"><option value="">全部模型</option></select>
<label><input id="only" type="checkbox"> 只看零餐</label>
<label><input id="late" type="checkbox"> 只看假设可赶上</label>
<button id="clear">清除筛选</button></div>
<p class="hint">“假设可赶上”仅推算取消超出基础工时的部分后，时间上能否赶上晚市。未验证本人会下单、买到或吃上饭。零餐原因按当日晚市状态归类，无法据此确定唯一原因。</p>
<div class="scroll" id="scroll"><table><thead><tr>
<th>编号</th><th>模型</th><th>职业或状态</th><th>工作分钟</th><th>超基础分钟</th><th>期初餐数</th><th>实吃餐数</th><th>结余餐数</th><th>晚市</th><th>假设可赶上</th><th>幸福</th>
</tr></thead><tbody id="body"></tbody></table></div>
<footer>汇总始终覆盖当天全镇，筛选仅作用于居民明细。食材申请按份计，实吃按餐计。来源为日检、居民日、food_supply 三份核查表。页面内置全部 513 天记录，可离线使用。</footer>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
const el=id=>document.getElementById(id);
const {days,models,jobs,markets}=JSON.parse(el('data').textContent);
let n=1;
models.forEach((m,i)=>el('model').add(new Option(m,i)));
function filtered(rows,id,model,zeroOnly,lateOnly){
  return rows.filter(r=>(id===''||r[0]===Number(id))&&(model===''||r[1]===Number(model))
    &&(!zeroOnly||r[6]===0)&&(!lateOnly||r[9]===1));
}
function render(){
  const d=days[n-1], reasons=new Map();
  for(const r of d.people) if(!r[6]){
    const name=markets[r[8]];
    reasons.set(name,(reasons.get(name)||0)+1);
  }
  el('date').textContent='第 '+n+' 天 / 513 天';
  el('event').textContent='当日事件　'+(d.event||'无')+'　 ·　生效制度　'+(d.rules||'无');
  el('zero').textContent=d.zero+' 人';
  el('supply').textContent=d.stock+' / '+d.orders;
  el('gap').textContent=d.gap;
  el('happy').textContent=d.happy.toFixed(1);
  el('reasons').textContent='首份未获 '+d.miss+' 人　 ·　零餐者晚市状态　'+
    ([...reasons].map(([name,num])=>name+' '+num+' 人').join('，')||'当日无人零餐');
  const rows=filtered(d.people,el('resident').value,el('model').value,el('only').checked,el('late').checked);
  el('count').textContent=rows.length+' / '+d.people.length+' 人';
  const body=el('body');
  body.replaceChildren();
  if(!rows.length){
    const cell=body.insertRow().insertCell();
    cell.colSpan=11;
    cell.textContent='暂无匹配居民，请修改筛选条件。';
  }
  for(const r of rows){
    const row=body.insertRow(), model=models[r[1]];
    if(!r[6])row.className='zero';
    for(const v of [r[0],model.split('/').pop(),jobs[r[2]],...r.slice(3,8),markets[r[8]],r[9]?'是（推算）':'—',r[10].toFixed(1)]){
      row.insertCell().textContent=v;
    }
    row.cells[1].title=model;
  }
  el('scroll').scrollTop=0;
}
function go(value){
  if(value!==''&&Number.isInteger(Number(value)))n=Math.max(1,Math.min(513,Number(value)));
  el('day').value=el('line').value=n;
  el('prev').disabled=n===1;
  el('next').disabled=el('last').disabled=n===513;
  render();
}
el('prev').onclick=()=>go(n-1);
el('next').onclick=()=>go(n+1);
el('last').onclick=()=>go(513);
el('line').oninput=e=>go(e.target.value);
el('day').onchange=e=>go(e.target.value);
el('day').onkeydown=e=>{if(e.key==='Enter')go(e.target.value)};
for(const id of ['model','resident','only','late'])el(id).oninput=render;
el('clear').onclick=()=>{
  el('resident').value=el('model').value='';
  el('only').checked=el('late').checked=false;
  render();
};
go(1);
</script></html>"""


if __name__ == "__main__":
    data = json.dumps(extract(), ensure_ascii=False, separators=(",", ":"))
    page = PAGE.replace("__DATA__", data.replace("<", r"\u003c"))
    (ROOT / "逐日核查.html").write_text(page, encoding="utf-8")
