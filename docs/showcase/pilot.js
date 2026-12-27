'use strict';
const el = id => document.getElementById(id);
const {names, groups, quality, queries, batches, requests, rollback} = window.RESULTS;
const focusGroup = groups['noisy=False,wrong=2'];
const {counts, covered, spread, recall} = focusGroup;
const pct = x => (100*x).toFixed(2);
const radar = el('radar');
const domain = el('domain');
let order = 0;
let selected = 9;

function switcher(id, update) {
  const buttons = [...el(id).querySelectorAll('button')];
  buttons.forEach((button,i) => {
    button.onclick = () => {
      buttons.forEach((b,k) => b.setAttribute('aria-pressed', String(k===i)));
      update(i);
    };
  });
  update(0);
}

function point(i,r) {
  const angle = i*Math.PI/5;
  return [320+Math.sin(angle)*r,202-Math.cos(angle)*r];
}
const path = radii => 'M'+radii.map((r,i) => point(i,r)).join('L')+'Z';
const contour = m => path(covered[m].map((n,i)=>190*n/counts[i]));
const ring = r => path(names.map(()=>r));
radar.innerHTML = '<defs><linearGradient id="ocean" x2=".8" y2="1"><stop stop-color="#59b4fa" stop-opacity=".44"/><stop offset="1" stop-color="#74d5fa" stop-opacity=".13"/></linearGradient></defs>'
  + [38,76,114,152].map(r=>'<path d="'+ring(r)+'" fill="none" stroke="#426580"/>').join('')
  + names.map((_,i)=>'<path d="M320 202L'+point(i,152)+'" stroke="#51748c" stroke-dasharray="3 5"/>').join('')
  + '<path d="'+contour(0)+'" fill="none" stroke="#91aabe" stroke-dasharray="5 6"/><path id="poly"/>'
  + [20,40,60,80].map(v=>'<text class="tick" x="314" y="'+(204-v*1.9)+'" text-anchor="end">'+v+'%</text>').join('')
  + names.map((name,i)=>{
    const [x,y]=point(i,176);
    const side = i%5===0?'middle':i<5?'start':'end';
    return '<g role="button" tabindex="0"><circle r="5" stroke="#081c31"/><text x="'+x+'" y="'+(y+6)+'" text-anchor="'+side+'">'+name+'</text></g>';
  }).join('');

const nodes = [...radar.querySelectorAll('g')];
function draw() {
  el('poly').setAttribute('d',contour(order));
  nodes.forEach((node,i)=>{
    const dot=node.firstElementChild;
    const rate=covered[order][i]/counts[i];
    const [x,y]=point(i,190*rate);
    dot.setAttribute('cx',x);
    dot.setAttribute('cy',y);
    dot.setAttribute('fill',i===selected?'#ffcb70':'#87ceff');
    dot.setAttribute('r',i===selected?7:5);
    node.setAttribute('aria-label',names[i]+' '+pct(rate)+'%');
    node.setAttribute('aria-pressed',String(i===selected));
  });
  const n=counts[selected], k=covered[order][selected];
  el('selected').innerHTML=names[selected]+'　<b>'+k+' / '+n+' 人</b> 至少被问两次 · '+pct(k/n)+'%';
}
function choose(i) {
  selected=i;
  domain.selectedIndex=i;
  draw();
  el('comparison').innerHTML=covered.map((row,m)=>{
    const rate=pct(row[i]/counts[i]);
    return '<div><div class="row"><b>'+['固定顺序','会话换序'][m]+'</b><span>'+row[i]+' / '+counts[i]+' 人　'+rate+'%</span></div>'
      +'<div class="track"><div class="'+(m?'second':'')+'" style="width:'+rate+'%"></div></div></div>';
  }).join('');
}
nodes.forEach((node,i)=>{
  domain.add(new Option(names[i],i));
  node.onclick=()=>choose(i);
  node.onkeydown=e=>{
    if (e.key==='Enter'||e.key===' ') {e.preventDefault();choose(i);}
  };
});
domain.onchange=()=>choose(domain.selectedIndex);
choose(selected);
switcher('order',i=>{order=i;draw();});
el('spread').innerHTML=pct(spread[0])+' → <em>'+pct(spread[1])+'</em>';
el('recall').textContent=recall.map(x=>pct(x)+'%').join(' → ');

const replies = [
  ['“蓝组每天十时提交日报。”','示例引用了第 3 页的第一行。解释里的“十时提交日报”只出现在第二行，属于绿组。'],
  ['“蓝组每天九时提交日报。”','检查发现解释里的连续六字来自未选行。撤下这句解释，只展示第一行原文与出处。'],
  ['“蓝组每天九时提交日报。”','解释和所选行一致，可以同时保留解释、引文与出处。']
];
switcher('answer', i=>{
  el('quote').textContent=replies[i][0];
  el('why').textContent=replies[i][1];
  el('other').classList.toggle('hot',i===0);
});
el('scores').innerHTML=[
  ['召回标注来源',quality.retrieved],['选中标注来源',quality.selected],
  ['撤下可疑解释',quality.guarded],['同模型严格评审通过',quality.original_strict+' → '+quality.guarded_strict]
].map(([k,v])=>'<div><strong>'+v+'</strong>'+k+'（题）</div>').join('');

const steps=[
  ['会话入口','FastAPI 核对用户和线程归属。问答事件通过 SSE 返回，写请求还需验证来源和 CSRF 令牌。','blob/main/server.py'],
  ['多轮问答','LangGraph 根据问题上下文编排检索与回答。用户的对话记忆不作为公共答案缓存。','tree/main/agents'],
  ['混合检索','用 RRF 合并 BM25 与向量召回结果，再按特征排序。向量服务不可用时可以退回关键词检索。','tree/main/retrieval'],
  ['行级核验','检查选段范围和解释中来自未选行的连续文字。可疑解释被撤下，非法选段仍要拒绝。','blob/main/scripts/course_excerpt_answer.py'],
  ['练习与复习','题目归因证据不足时暂缓更新长期掌握度。确认归因后，作答、画像、复习卡与回执在一个事务内提交。','tree/main/quiz'],
  ['学习分析','可选的 Spring Boot 服务从 MySQL 查询趋势、编排到期复习。普通作答仍使用 Python 事务。','tree/main/learning-analytics']
];
switcher('flow',i=>{
  const [title,detail,url]=steps[i];
  el('module').textContent=title;
  el('detail').textContent=detail;
  el('source').href='https://github.com/AKArrok/CISP-Pilot/'+url;
});
switcher('days', i=>{
  const [before,after]=queries[i?30:7];
  const rows=[['指标','建索引前','建索引后'],...['实际访问行数','查询 P95','批插中位数¹'].map((title,k)=>{
    const fmt=n=>k?n.toFixed(2)+' ms':n.toLocaleString('en-US');
    return [title,fmt(before[k]),fmt(after[k])];
  })];
  el('sql').innerHTML=rows.map(row=>'<div class="row">'+row.map(v=>'<span>'+v+'</span>').join('')+'</div>').join('')
    +'<small>¹ 每批 1,000 条</small>';
});
el('replay').textContent='本机合成实验第 3 轮，'+batches+' 组共 '+requests+' 次请求。同组提交号和内容相同，结果一致，最终记入 '+batches+' 次作答。四次同号改选均返回 409。';
el('sequence').textContent=rollback.map((v,i)=>['故障','重试','回放'][i]+' '+v).join(' → ');

const dialog=document.querySelector('dialog');
const video=dialog.querySelector('video');
document.querySelectorAll('[data-time]').forEach(btn=>{
  btn.onclick=()=>{
    if(!dialog.open)dialog.showModal();
    video.currentTime=Number(btn.dataset.time);
    video.play().catch(()=>{ /* native controls remain available */ });
  };
});
el('close').onclick=()=>dialog.close();
dialog.onclose=()=>video.pause();

