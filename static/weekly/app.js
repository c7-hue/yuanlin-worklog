'use strict';
const paths={
 calendar:'M4 5h16a1 1 0 011 1v14a1 1 0 01-1 1H4a1 1 0 01-1-1V6a1 1 0 011-1ZM7 3v4M17 3v4M3 10h18M7 14h2m3 0h2m3 0h.1M7 17h2m3 0h2',
 clip:'M9 5H6Q4 5 4 7V20Q4 22 6 22H18Q20 22 20 20V7Q20 5 18 5H15M9 3h6v4H9ZM8 12h8M8 16h5',
 history:'M3 10a9 9 0 11.7 6M3 4v6h6m3-3v6l3 2',
 help:'M22 12a10 10 0 11-20 0 10 10 0 1120 0ZM9 9a3 3 0 116 0c0 3-3 2.7-3 5m0 3h.01',
 person:'M16 8a4 4 0 11-8 0 4 4 0 018 0ZM4 21a8 7 0 0116 0',
 pen:'M16 4l4 4M4 20l4-1L21 6q1-1 0-2l-1-1q-1-1-2 0L5 16ZM13 20h8',
 book:'M12 6v15Q8 18 2 19V4Q8 3 12 6Q16 3 22 4V19Q16 18 12 21',
 left:'M15 6l-6 6 6 6',right:'M9 6l6 6-6 6',down:'M6 9l6 6 6-6',
 download:'M12 2v13M7 10l5 5 5-5M3 15v4a2 2 0 002 2h14a2 2 0 002-2v-4',
 send:'M22 2L9 15l-7-4L22 2l-8 20-5-7',
 check:'M5 12l4 4 10-10',cloud:'M7 19H6A5 5 0 115 9a7 7 0 0114-1 6 6 0 010 11M9 16l3 3 5-6',
 team:'M13 8a4 4 0 11-8 0 4 4 0 018 0ZM2 21a7 6 0 0114 0M16 4a4 4 0 010 8m2 3q4 1 4 6',
 close:'M6 6l12 12M18 6L6 18'
};
const $=id=>document.getElementById(id);
const icon=k=>'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[k]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(el=>el.outerHTML=icon(el.dataset.icon));
const esc=x=>String(x??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const DAY=86400000, iso=d=>new Date(d).toISOString().slice(0,10);
const add=(s,n)=>iso(Date.parse(s)+n*DAY);
const monday=s=>add(s,-((new Date(s).getUTCDay()+6)%7));
const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
const cn=(s,year=true)=>(year?s.slice(0,4)+'年':'')+Number(s.slice(5,7))+'月'+Number(s.slice(8,10))+'日';
const period=s=>cn(s)+' – '+cn(add(s,4),add(s,4).slice(0,4)!==s.slice(0,4));
const days=['周一','周二','周三','周四','周五'],states=['未设置','已完成','部分完成','未完成','调整计划'];
const questions=['本周最重要的工作成果','未完成的工作及原因','本周遇到的问题 / 风险','需要团队或负责人协助的事项','下周优先推进的工作'];
const hints=['记录实际完成的主要成果，可粘贴文件链接','哪些计划没有完成？主要原因是什么？','是否影响工作进度或交付质量？','需要谁提供什么支持？','列出下周最重要的 1–3 项工作'];
const remote=window.weeklyAdapter;
let daily={};
let who='',records={},week=document.body.dataset.start,phase='plan',historyOpen=false,doc={},timer,failed=false;
function toast(t){$('toast').textContent=t;$('toast').className='show';clearTimeout(timer);timer=setTimeout(()=>$('toast').className='',3100)}
function saved(s){$('saved').innerHTML=(s.includes('已')?icon('cloud'):'')+esc(s)}
function showIdentity(){
 $('name').textContent=who||'填写姓名';document.querySelector('.avatar').innerHTML=who?esc(Array.from(who)[0]):icon('person');
 $('identity').disabled=true;$('identity').style.opacity=1;$('identity').lastElementChild.style.display='none'
}
function modal(title,html,ok,run){
 let m=$('modal');
 m.innerHTML='<form><div class="dialogtitle"><h2>'+title+'</h2><button type="button" aria-label="关闭">'+icon('close')+'</button></div>'+html+'<div class="footrow">'+(run?'<button type="button" class="outline">取消</button>':'')+'<button class="primary">'+ok+'</button></div></form>';
 m.querySelectorAll('button[type=button]').forEach(b=>b.onclick=()=>m.close());
 m.querySelector('form').onsubmit=e=>{e.preventDefault();if(run){let next=run();if(next===false)return;m.close();if(typeof next==='function')next()}else m.close()};
 m.showModal();
}
function persist(action='draft'){
 doc.name=who;doc.updated=new Date().toISOString();records[week]=doc;
 const key=week,row=doc;
 saved('保存中…');
 remote.save(key,row,action,(result,message)=>{
   if(!result){
     failed=true;
     if(action!=='draft')row[action+'Done']=false;
     if(key===week){saved('保存失败');syncBadge()}
     toast(message);return
   }
   failed=false;
   row.planDone=result.planDone;row.reviewDone=result.reviewDone;
   if(key===week){saved('已保存');syncBadge()}
   if(historyOpen)showHistory();
   if(action!=='draft')toast('已提交至团队周报')
 });
}
function change(key,value){
 doc[key]=value;
 if(key.startsWith('review')||key.startsWith('actual')||key==='date')doc.reviewDone=false;
 else if(!key.startsWith('state'))doc.planDone=false;
 else doc.reviewDone=false;
 persist();syncBadge()
}
function syncBadge(){
 let done=doc[phase+'Done'];
 $('badge').textContent=done?'已提交':'草稿';$('badge').classList.toggle('done',!!done);
 $('submit').innerHTML=done?icon('check')+'已提交':icon('send')+'提交'+(phase==='plan'?'计划':'复盘');$('submit').disabled=!!done;
}
function resize(t){if(!t.offsetWidth)return;t.style.height='auto';t.style.height=(t.scrollHeight+2)+'px'}
const stretch=()=>document.querySelectorAll('td textarea').forEach(resize);
function area(k,placeholder,label,rows=2){return '<textarea rows="'+rows+'" maxlength="5000" data-key="'+k+'" aria-label="'+label+'" placeholder="'+placeholder+'">'+esc(doc[k])+'</textarea>'}
function status(i){
 let v=Number(doc['state'+i]||0);
 return '<div class="status"><div class="tag s'+v+'"><b>'+states[v]+'</b>'+icon('down')+'<select aria-label="'+days[i]+'状态" data-key="state'+i+'">'+states.map((s,k)=>'<option value="'+k+'" '+(k===v?'selected':'')+'>'+s+'</option>').join('')+'</select></div></div>'
}
function grid(review){
 let cols=review?['日期','当天计划完成的工作','预期成果 / 交付物','实际完成情况','状态']:['日期','当天计划完成的工作','预期成果 / 交付物','是否遇到困难','状态'];
 return '<div class="gridtable"><table><colgroup><col style="width:10%"><col style="width:28%"><col style="width:24%"><col style="width:23%"><col style="width:15%"></colgroup><thead><tr>'+cols.map(x=>'<th scope="col">'+x+'</th>').join('')+'</tr></thead><tbody>'+days.map((day,i)=>{
 let d=add(week,i);
 let keys=['plan','goal',review?'actual':'issue'];
 return '<tr class="'+(d===today?'today':'')+'"><td><strong>'+day+'</strong><small>'+d.slice(5).replace('-','/')+'</small></td>'+keys.map((k,j)=>'<td data-label="'+cols[j+1]+'" class="'+(review&&j<2?'read':'')+'">'+(review&&j<2?esc(doc[k+i]||'—'):area(k+i,['填写工作内容','填写预期成果',review?'填写实际完成情况':'如有困难，请说明'][j],day+cols[j+1]))+'</td>').join('')+'<td>'+status(i)+'</td></tr>'
 }).join('')+'</tbody></table></div>'
}
function dailyReference(){
 const entries=Array.from({length:7},(_,i)=>add(week,i)).filter(x=>daily[x]);
 if(!entries.length)return '';
 return '<details><summary>参考本周日报（'+entries.length+' 份）</summary>'+entries.map(key=>{
   const d=daily[key];
   return '<div class="daily-ref"><b>'+cn(key,false)+' · '+esc(d.status)+'</b><p>'+esc(d.planned_work)+'</p><p>预期成果 / 交付物　'+esc(d.expected_result||'—')+'</p><p>下一步　'+esc(d.tomorrow_plan||'—')+'</p></div>'
 }).join('')+'</details>';
}
function render(){
 historyOpen=false;$('history').hidden=true;$('paper').hidden=false;$('badge').hidden=false;$('weekbar').hidden=false;
 $('home').classList.add('active');$('archives').classList.remove('active');
 const review=phase==='review';
 $('title').textContent=review?'周五工作复盘':'每周工作计划';
 $('rangeText').textContent=period(week);
 $('plan').classList.toggle('active',!review);$('review').classList.toggle('active',review);syncBadge();
 if(review){
 $('area').innerHTML='<div class="reviewline"><h2>本周完成情况</h2><label>复盘日期<input type="date" id="date" data-key="date" required value="'+esc(doc.date||add(week,4))+'"></label></div><details open><summary>对照每日计划，补充实际成果与完成状态</summary>'+grid(true)+'</details>'+dailyReference()+'<div class="reviews">'+questions.map((q,i)=>'<label class="field">'+(i+1)+'. '+q+area('review'+i,hints[i],q,3)+'</label>').join('')+'</div>';
 $('area').querySelector('details').ontoggle=stretch;
 }else{
 $('area').innerHTML=grid(false)+'<div class="section">'+icon('team')+'<h2>本周协调事项</h2></div><div class="pair"><label class="field">本周需要协调的事项 <em>（选填）</em>'+area('coord','填写需要跨成员或部门协调的工作','本周需要协调的事项')+'</label><label class="field">需要谁提供什么协助 / 希望何时解决'+area('help','填写协助人、具体需求和期望解决时间','需要谁提供什么协助 / 希望何时解决')+'</label></div><p class="note">工作安排应具体、可检查。如计划有变化，请及时更新并说明原因。</p>';
 }
 stretch()
}
function openWeek(s,p=phase){
 week=monday(s);phase=p;doc=records[week]||{};$('team').search='?week='+week;showIdentity();
 saved(failed?'保存失败':records[week]?'已保存':'自动保存');
 render()
}

function showHistory(){
 historyOpen=true;$('title').textContent='历史记录';$('weekbar').hidden=true;$('paper').hidden=true;$('history').hidden=false;$('badge').hidden=true;
 $('home').classList.remove('active');$('archives').classList.add('active');
 let weeks=Object.keys(records).sort().reverse();
 $('history').innerHTML=weeks.length?weeks.map(w=>{
 let r=records[w];
 return '<div class="record"><div><strong>'+period(w)+'</strong><p>'+esc(r.name||'未填写姓名')+'　计划'+(r.planDone?'已提交':'草稿')+' · 复盘'+(r.reviewDone?'已提交':'草稿')+'</p></div><button class="outline" data-w="'+w+'" data-p="plan">查看计划</button><button class="outline" data-w="'+w+'" data-p="review">查看复盘</button></div>'
 }).join(''):'<div class="empty"><p>还没有保存的工作计划</p><button class="primary" id="start">填写本周计划</button></div>';
 if($('start'))$('start').onclick=()=>openWeek(today,'plan');
 $('history').querySelectorAll('[data-w]').forEach(b=>b.onclick=()=>openWeek(b.dataset.w,b.dataset.p))
}
$('area').oninput=e=>{
 const t=e.target,k=t.dataset.key;if(!k)return;
 if(t.tagName==='SELECT'){let tag=t.parentNode;tag.className='tag s'+t.value;tag.querySelector('b').textContent=states[t.value]}
 if(t.closest('td')&&t.tagName==='TEXTAREA')resize(t);
 change(k,t.value)
}
$('guide').onclick=()=>modal('填写说明','<p><b>周一计划</b>　逐日填写工作、预期成果和困难。涉及协作时，写明协助人和期望时间。</p><p><b>周五复盘</b>　逐日补充实际情况，更新状态，记录本周成果、原因、风险、所需支持和下周优先事项。</p><p>'+'记录保存至当前登录账号。提交后团队可以查看对应部分。'+'修改已提交的内容后可以重新提交。导出 Word 包含计划和复盘。</p>','知道了');

$('prev').onclick=()=>openWeek(add(week,-7));$('next').onclick=()=>openWeek(add(week,7));$('now').onclick=()=>openWeek(today);
$('range').onclick=()=>modal('选择工作周','<label class="field">选择该周任意一天<input type="date" min="1901-01-01" max="9998-12-31" id="pick" required value="'+week+'"></label>','确定',()=>()=>openWeek($('pick').value));
$('plan').onclick=()=>{phase='plan';render()};$('review').onclick=()=>{phase='review';render()};
$('home').onclick=()=>openWeek(week,'plan');$('archives').onclick=showHistory;
function submit(){

 const plan=phase==='plan',action=plan?'计划':'复盘';
 if(!days.some((_,i)=>doc[(plan?'plan':'review')+i]?.trim())){
 toast(plan?'请先填写至少一天的工作安排':'请先填写本周复盘内容');$('area').querySelector('[data-key="'+(plan?'plan':'review')+'0"]').focus();return
 }
 if(!plan&&!$('date').value){$('date').reportValidity();return}
 modal('提交'+action,'<p><b>'+esc(who)+'</b>　'+period(week)+'</p><p>'+'提交后，团队成员可以看到本次'+action+'及每日状态。另一页未提交的草稿仍仅自己可见。'+'</p>','确认提交',()=>()=>{
 if(!plan)doc.date=$('date').value;persist(phase);$('submit').disabled=true;$('submit').textContent='提交中…';

 })
}
$('submit').onclick=submit;
$('export').onclick=()=>{try{downloadWord(doc,week,who)}catch{toast('导出失败，请重试')}};
window.addEventListener('resize',stretch);
async function init(){
 $('paper').inert=true;document.querySelector('header').inert=true;$('weekbar').inert=true;
 try{const data=await remote.load();who=data.name;records=data.records;daily=data.daily||{}}
 catch{$('paper').innerHTML='<p class="note">暂时无法载入计划，请确认登录后刷新页面。</p>';$('weekbar').hidden=true;document.querySelector('header').inert=false;document.querySelectorAll('header button').forEach(b=>b.disabled=true);return}
 $('paper').inert=false;document.querySelector('header').inert=false;$('weekbar').inert=false;
 openWeek(week)
}
init()
