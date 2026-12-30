'use strict';
const paths={
 calendar:'M4 5h16a1 1 0 011 1v14a1 1 0 01-1 1H4a1 1 0 01-1-1V6a1 1 0 011-1ZM7 3v4M17 3v4M3 10h18M7 14h2m3 0h2m3 0h.1M7 17h2m3 0h2',
 clip:'M9 5H6Q4 5 4 7V20Q4 22 6 22H18Q20 22 20 20V7Q20 5 18 5H15M9 3h6v4H9ZM8 12h8M8 16h5',
 history:'M3 10a9 9 0 11.7 6M3 4v6h6m3-3v6l3 2',
 bag:'M4 8h16l-1 13H5L4 8ZM8 10V6a4 4 0 0 1 8 0v4',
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
const endpoint=document.body.dataset.center,drawer=$('drawer'),confirmBox=$('confirm');
const roleNames={owner:'主管理员',manager:'汇报管理员',staff:'员工'};
const labels={planned_work:'今天目标完成',expected_result:'预期成果 / 交付物',tomorrow_plan:'下一步工作计划',difficulty:'遇到的困难 / 需要协助'};
const typeName={daily:'日报',weekly:'周报'};
const shoppingParam=()=>new URLSearchParams(location.search).get('shopping');
let exportRows=[],snapshot,users,me,admin,owner,activePage=location.hash==='#budget'||shoppingParam()?'budget':'hub',kind=location.hash==='#weekly'?'weekly':'daily',day=today;
const requestedDay=new URLSearchParams(location.search).get('week');
if(/^\d{4}-\d{2}-\d{2}$/.test(requestedDay)&&Number.isFinite(Date.parse(requestedDay)))day=requestedDay;
let timer,keyword='',person='',flag='',from='',to='',limit=30;
function toast(msg){$('toast').textContent=msg;$('toast').className='show';clearTimeout(timer);timer=setTimeout(()=>$('toast').className='',3300)}
const btn=(label,id,cls='outline',pic='')=>'<button type="button" class="'+cls+'" data-act="'+id+'">'+(pic?icon(pic):'')+label+'</button>';
function select(name,label,items,value){
 return '<select name="'+name+'" aria-label="'+label+'" id="f-'+name+'">'+items.map(([id,val])=>'<option value="'+esc(id)+'" '+(String(id)===String(value)?'selected':'')+'>'+esc(val)+'</option>').join('')+'</select>'
}
async function api(payload){
 const res=await fetch(endpoint,payload?{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]')?.value||'site'},body:JSON.stringify(payload)}:{cache:'no-store'});
 if(res.redirected)throw Error('登录状态已失效，请刷新页面重新登录。');
 const obj=await res.json().catch(()=>({message:'连接失败，请刷新重试。'}));
 if(!res.ok||obj.message)throw Error(obj.message||'操作未成功。');
 return obj
}
async function loadDashboard(){
 snapshot=await api();
 users=Object.fromEntries(snapshot.members.map(u=>[u.id,u]));me=users[snapshot.me];owner=me.role==='owner';admin=owner||me.role==='manager';
 $('name').textContent=me.name;document.querySelector('.avatar').textContent=Array.from(me.name)[0];
 $('badge').textContent=roleNames[me.role];$('badge').classList.add('done');
 document.querySelector('[data-page=members]').hidden=!owner;
 if(!owner&&activePage==='members')activePage='hub';

 render()
}
function who(u){return '<div class="who"><span class="avatar">'+esc(Array.from(u.name)[0])+'</span><div><strong>'+esc(u.name)+'</strong><small>'+esc(u.dept||roleNames[u.role])+'</small></div></div>'}
function navigate(page){if(page==='budget'||activePage==='budget')history.replaceState(null,'',location.pathname+(page==='budget'?'#budget':''));activePage=page;keyword=person=flag=from=to='';limit=30;render()}
function reportTitle(k,d){return k==='daily'?cn(d):period(d)}
function planLink(start){location.href=snapshot.planUrl+'?week='+start}
function render(){
 const hub=activePage==='hub',members=activePage==='members';
 if(!$('overview'))$('center').insertAdjacentHTML('beforebegin','<section id="overview"></section>');
 const people=snapshot.members.filter(u=>u.active);
 const num=(type,when)=>people.filter(u=>snapshot.rows.some(r=>r.kind===type&&r.day===when&&r.uid===u.id)).length;
 $('overview').hidden=!hub;
 $('overview').innerHTML=[['calendar','今日日报',num('daily',today)+' / '+people.length,'statDay'],['book','本周周报',num('weekly',monday(today))+' / '+people.length,'statWeek'],['history','我的汇报',snapshot.rows.filter(r=>r.uid===me.id).length+' 份','mine']].map(([pic,label,n,cmd])=>btn('<i>'+icon(pic)+'</i><span><small>'+label+'</small><strong>'+n+'</strong></span>',cmd,'')).join('');
 document.querySelectorAll('[data-page]').forEach(b=>b.classList.toggle('active',b.dataset.page===activePage));
 $('center').classList.toggle('finance',activePage==='budget');
 if(activePage==='budget')return window.renderBudget();
 $('badge').textContent=roleNames[me.role];
 $('title').textContent=hub?(admin?'团队汇报管理':'团队工作汇报'):members?'成员与权限管理':'历史工作记录';
 $('sub').textContent=hub?(kind==='daily'?cn(day)+'　'+['周日',...days,'周六'][new Date(day).getUTCDay()]:period(monday(day))):members?'管理成员账号、所属部门和汇报权限':'按成员、时间和工作内容查找已提交的汇报';
 let header=members?'<h2>员工账号</h2>':'<div class="switch">'+btn('工作日报','daily',kind==='daily'?'active':'','clip')+btn('工作周报','weekly',kind==='weekly'?'active':'','book')+'</div>';
 const actions=members?(snapshot.memberUrl?btn('账号与权限管理','accounts','primary','person'):btn('添加成员','add','primary','person')):btn('导出 CSV','csv','outline','download')+btn('写日报','write','primary','pen')+btn('每周计划','plan','outline','calendar');
 let filters=members?'':(hub?'<div class="datebox">'+btn(icon('left'),'prev')+'<input type="date" aria-label="汇报日期" value="'+day+'" id="f-day" min="1901-01-01" max="9998-12-31">'+btn(icon('right'),'next')+btn(kind==='daily'?'今天':'本周','today')+'</div>':'<div class="datebox"><input type="date" id="f-from" aria-label="开始日期" value="'+from+'">至<input type="date" id="f-to" aria-label="结束日期" value="'+to+'"></div>')+
 select('user','筛选成员',[['','全体成员'],...snapshot.members.map(x=>[x.id,x.name+(x.active?'':'（停用）')])],person)+
 select('flag','筛选状态',[['','全部状态'],['yes','已提交'],...(hub?[['no','未提交']]:[]),...(kind==='daily'?states.slice(1).map((s,i)=>[i+1,s]):[['done','已复盘'],['wait','待复盘']])],flag);
 $('center').innerHTML='<div class="toolbar">'+header+'<div class="actions">'+actions+'</div></div><div class="filter">'+filters+'<input type="search" id="search" placeholder="'+(members?'搜索姓名、部门、账号':'搜索姓名或汇报内容')+'" aria-label="关键词" value="'+esc(keyword)+'">'+btn('重置','reset')+'<div class="summary" id="summary"></div></div><div class="entries" id="list"></div><div id="bottom"></div>';
 if(hub){document.querySelector('[data-act=prev]').ariaLabel='上一'+(kind==='daily'?'天':'周');document.querySelector('[data-act=next]').ariaLabel='下一'+(kind==='daily'?'天':'周')}
 $('search').oninput=e=>{keyword=e.target.value;limit=30;listRows()};
 const change=(k,fn)=>{if($('f-'+k))$('f-'+k).onchange=e=>{fn(e.target.value);limit=30;render()}};
 change('day',v=>{if(v&&v>='1901-01-01'&&v<='9998-12-31')day=v});change('user',v=>person=v);change('flag',v=>flag=v);change('from',v=>from=v);change('to',v=>to=v);
 listRows()
}
const header=(items,cls='')=>'<div class="line head '+cls+'">'+items.map(s=>'<div>'+s+'</div>').join('')+'</div>';
const marked=(value,on)=>'<span class="mark '+(on?'':'off')+'">'+value+'</span>';
function listRows(){
 const q=keyword.trim().toLowerCase(),match=str=>str.toLowerCase().includes(q),hub=activePage==='hub';
 let content='',total=0;
 if(activePage==='members'){
  let visible=snapshot.members.filter(u=>match([u.name,u.dept,u.email].join(' ')));total=visible.length;
  content=header(['成员 / 部门','登录账号','权限','状态','操作'],'memberline')+visible.slice(0,limit).map(u=>'<div class="line memberline">'+who(u)+'<div>'+esc(u.email)+'</div><div>'+roleNames[u.role]+'</div><div>'+marked(u.active?'已启用':'已停用',u.active)+'</div><div class="rowbtn">'+btn('管理','member:'+u.id,'')+'</div></div>').join('');
  $('summary').textContent='共 '+total+' 位成员';
  $('bottom').innerHTML='<p class="sheet-note">'+(snapshot.memberUrl?'进入账号管理可新增成员、重置密码、调整权限和停用账号。':'员工可查看已提交的团队汇报，只能修改自己的记录。汇报管理员可以修改、删除全部已提交的汇报。只有主管理员能管理账号。')+'</p>'
 }else{
  const when=kind==='daily'?day:monday(day);
  let rows=snapshot.rows.filter(r=>r.kind===kind&&(hub?r.day===when:(!from||add(r.day,kind==='weekly'?4:0)>=from)&&(!to||r.day<=to)));
  if(hub){
   const present=new Set(rows.map(r=>r.uid));
   for(const u of snapshot.members)if(u.active&&!present.has(u.id))rows.push({uid:u.id,kind,day:when,data:{}});
  }
  const counted=rows.filter(r=>!person||person===r.uid),n=counted.filter(r=>r.id).length;
  $('summary').innerHTML=hub?'<span>已提交 <b>'+n+'</b> / '+counted.length+'</span><div class="bar"><span style="width:'+Math.round(100*n/(counted.length||1))+'%"></span></div>':'';
  rows=counted.filter(r=>{
   const u=users[r.uid],d=r.data;
   if(!u||!match([u.name,u.dept,...Object.values(d)].join(' ')))return false;
   return !flag||(flag==='yes'?!!r.id:flag==='no'?!r.id:flag==='done'?d.reviewDone:flag==='wait'?r.id&&!d.reviewDone:flag===d.state)
  });
  if(!hub&&from&&to&&from>to)rows=[];
  exportRows=rows;
  total=rows.length;
  if(!hub)$('summary').textContent='共 '+total+' 条';
  content=header(['成员 / 部门',kind==='daily'?'汇报日期':'工作周','工作内容','提交状态','操作'])+rows.slice(0,limit).map(r=>{
   const u=users[r.uid],d=r.data,brief=d.planned_work||d.review0||days.map((_,i)=>d['plan'+i]).find(Boolean)||'';
   let buttons=r.id?btn('查看','view:'+r.id,'')+((admin||u.id===me.id)?btn('编辑','edit:'+r.id,''):'')+btn('导出','word:'+r.id,''):u.id===me.id&&(kind==='weekly'||when<=today)?btn('去填写','fill',''):'<span class="muted">—</span>';
   return '<div class="line">'+who(u)+'<div>'+esc(r.day)+(kind==='weekly'?'<small>至 '+add(r.day,4)+'</small>':'')+'</div><div class="cut">'+esc(brief||'—')+(r.id?'<small>'+esc(kind==='daily'?states[d.state]:d.reviewDone?'已复盘':'待复盘')+'</small>':'')+'</div><div>'+marked(r.id?'已提交':'未提交',!!r.id)+'</div><div class="rowbtn">'+buttons+'</div></div>'
  }).join('');
  $('bottom').innerHTML='<p class="sheet-note">'+(admin?'可在汇报详情中修改或删除记录。个人草稿仅本人可见。':'你可以查看团队已提交的汇报，编辑和删除自己的记录。')+'</p>';
  if(owner&&snapshot.members.length===1&&hub)$('bottom').innerHTML+=btn('添加团队成员','add','link','team');
 }
 $('list').innerHTML=content+(total?'':'<div class="empty">'+icon('history')+'<p>'+(from&&to&&from>to?'开始日期不能晚于结束日期':'没有符合条件的记录')+'</p>'+btn('清除筛选','reset')+'</div>');
 if(total>limit)$('bottom').innerHTML+=btn('加载更多','more','link')
}
function dialog(title,html,buttons,action,wide=false){
 drawer.className=wide?'wide':'';
 drawer.innerHTML='<form><div class="dialogtitle"><h2>'+esc(title)+'</h2>'+btn(icon('close'),'close','')+'</div>'+html+'<div class="err" role="alert"></div><div class="footrow">'+buttons+'</div></form>';
 drawer.querySelector('[data-act=close]').ariaLabel='关闭';
 drawer.querySelector('form').onsubmit=async e=>{
  e.preventDefault();if(!action)return;
  const f=e.currentTarget,b=f.querySelector('[type=submit]');if(b.disabled)return;
  b.disabled=true;
  try{await action(Object.fromEntries(new FormData(f)));drawer.close();await loadDashboard();toast('已保存')}
  catch(err){if(drawer.open)f.querySelector('.err').textContent=err.message;else toast(err.message)}finally{b.disabled=false}
 };
 if(!drawer.open)drawer.showModal();drawer.scrollTop=0
}
const submitLabel=s=>'<button class="primary" type="submit">'+s+'</button>';
const input=(key,label,value='',type='text',required=false)=>'<label class="field">'+label+'<input name="'+key+'" value="'+esc(value)+'" type="'+type+'" '+(required?'required':'')+' maxlength="'+(type==='email'?254:50)+'"></label>';
function memberForm(id){
 if(snapshot.memberUrl){location.href=snapshot.memberUrl+(id?id+'/change/':'add/');return}
 let u=users[id]||{};
 let html=input('name','员工姓名',u.name,'text',true)+input('dept','部门',u.dept)+(id?'<p>登录账号　'+esc(u.email)+'</p>':input('email','员工登录邮箱','','email',true))+(id===me.id?'<p>主管理员账号始终启用。</p>':'<label class="field">权限'+select('role','权限',[['staff','员工'],['manager','汇报管理员']],u.role)+'</label>'+(id?'<label><input type="checkbox" name="active" '+(u.active?'checked':'')+'> 启用此账号</label>':''));
 html+='<div class="tip">员工只能编辑自己的汇报。汇报管理员能修改和删除全员的日报、周报。添加账号不会发送邀请，仍需在网站分享设置中单独授权同一邮箱。</div>';
 dialog(id?'管理成员':'添加成员',html,btn('取消','close')+submitLabel('保存'),v=>api({...v,action:'member',active:!id||!!v.active,id,role:v.role||u.role}))
}
function entry(key,label,d,edit,required=false){
 if(edit)return '<label class="field">'+label+(required?' *':'')+'<textarea name="'+key+'" maxlength="5000" rows="2" '+(required?'required':'')+'>'+esc(d[key])+'</textarea></label>';
 return '<div class="detail"><strong>'+label+'</strong><p>'+esc(d[key]||'—')+'</p></div>'
}
function stateField(k,d,edit){
 return edit?'<label class="field">完成状态'+select(k,'完成状态',states.map((s,i)=>[i,s]).slice(k==='state'?1:0),d[k]||'0')+'</label>':'<p>完成状态　'+(states[d[k]]||'未设置')+'</p>'
}
function reportForm(r,edit){
 let d=r.data,u=users[r.uid],weekly=r.kind==='weekly',can=admin||r.uid===me.id;
 let html='<div class="recordinfo">'+esc(u.name)+'　'+reportTitle(r.kind,r.day)+'</div>';
 if(weekly){
  const dailyRows=snapshot.rows.filter(x=>x.uid===r.uid&&x.kind==='daily'&&x.day>=r.day&&x.day<=add(r.day,6)).sort((a,b)=>a.day.localeCompare(b.day));
  if(dailyRows.length)html+='<details><summary>本周关联日报 · '+dailyRows.length+' 份</summary>'+dailyRows.map(x=>'<div class="detail"><strong>'+x.day+'　'+states[x.data.state]+'</strong><p>'+esc(x.data.work)+'</p><p>下一步　'+esc(x.data.next)+'</p></div>').join('')+'</details>'
 }
 if(!weekly){
  if(!r.id)html+='<label class="field">日报日期<input type="date" name="day" value="'+r.day+'" required min="1901-01-01" max="'+today+'"></label>';
  html+=stateField('state',d,edit)+Object.entries(labels).map(([k,l])=>entry(k,l,d,edit,['work','next'].includes(k))).join('')
 }else{
  html+=days.map((s,i)=>'<details '+(!i?'open':'')+'><summary>'+s+'　'+add(r.day,i)+'　'+(states[d['state'+i]]||'未设置')+'</summary><div class="two">'+['当天计划完成的工作','预期成果 / 交付物','是否遇到困难','实际完成情况'].map((l,j)=>entry(['plan','goal','issue','actual'][j]+i,l,d,edit)).join('')+stateField('state'+i,d,edit)+'</div></details>').join('');
  html+='<div class="two">'+entry('coord','本周需要协调的事项',d,edit)+entry('help','协助人、事项和时限',d,edit)+'</div><h3 class="section">周五复盘</h3>'+(edit?input('date','复盘日期',d.date,'date'):'<p>复盘日期　'+esc(d.date||'—')+'</p>')+questions.map((l,i)=>entry('review'+i,l,d,edit)).join('')
 }
 const buttons=(r.id&&can?btn('删除','delete:'+r.id,'red'):'')+(edit?btn('取消','close')+submitLabel(r.id?'保存修改':'提交日报'):btn('导出 Word','word:'+r.id,'outline','download')+(can?btn('编辑','edit:'+r.id,'primary','pen'):''));
 dialog((!r.id?'填写':edit?'编辑':'查看')+typeName[r.kind],html,buttons,edit?v=>{
  const date=v.day||r.day;delete v.day;
  return api({action:'save',id:r.id,version:r.version,day:date,data:v}).then(()=>{if(!r.id){activePage='hub';kind='daily';day=date;flag=person=keyword=''}})
 }:null,weekly)
}
function removeReport(r){
 confirmBox.innerHTML='<h2>确认删除这份'+typeName[r.kind]+'？</h2><p>'+esc(users[r.uid].name)+'　'+reportTitle(r.kind,r.day)+'</p><p>删除后将从团队和个人的已提交记录中移除，无法撤销。</p><div class="err"></div><div class="footrow">'+btn('取消','cancel')+btn('确认删除','remove','primary danger')+'</div>';
 confirmBox.querySelector('[data-act=cancel]').onclick=()=>confirmBox.close();
 confirmBox.querySelector('[data-act=remove]').onclick=async e=>{
  e.target.disabled=true;
  try{await api({action:'delete',id:r.id,version:r.version});confirmBox.close();drawer.close();await loadDashboard();toast('记录已删除')}
  catch(err){confirmBox.querySelector('.err').textContent=err.message;e.target.disabled=false}
 };confirmBox.showModal()
}
function write(d){
 let r=snapshot.rows.find(r=>r.kind==='daily'&&r.day===d&&r.uid===me.id);
 reportForm(r||{uid:me.id,day:d,kind:'daily',data:{state:'1'}},true)
}
function word(r){
 const name=users[r.uid].name;
 if(r.kind==='weekly')return downloadWord(r.data,r.day,name);
 const d=r.data,files={...templateFiles},doc='word/document.xml';
 function para(t,b=false,size=22){
  let encoded=esc(t).replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g,'').replace(/\r?\n/g,'</w:t><w:br/><w:t xml:space="preserve">');
  return '<w:p><w:pPr><w:spacing w:before="120" w:after="80"/></w:pPr><w:r><w:rPr>'+(b?'<w:b/>':'')+'<w:color w:val="173B52"/><w:sz w:val="'+size+'"/></w:rPr><w:t xml:space="preserve">'+encoded+'</w:t></w:r></w:p>'
 }
 const body=para('远聆创新科技 · 每日工作汇报',true,36)+para('员工姓名　'+name+'　　 日期　'+cn(r.day)+'　　 状态　'+states[d.state])+Object.entries(labels).map(([k,l])=>para(l,true,25)+para(d[k]||'—')).join('');
 files[doc]=files[doc].split('<w:body>')[0]+'<w:body>'+body+'<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1340" w:bottom="1340" w:left="1360" w:right="1360" w:header="600" w:footer="600" w:gutter="0"/></w:sectPr></w:body></w:document>';
 const a=document.createElement('a');a.href=URL.createObjectURL(zipDocx(files));a.download='工作日报_'+name.replace(/[^\p{L}\p{N}_-]/gu,'_')+'_'+r.day+'.docx';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000)
}
document.addEventListener('click',e=>{
 const node=e.target.closest('button');if(!node||!snapshot)return;
 if(node.dataset.page)return navigate(node.dataset.page);
 const [cmd,id]=(node.dataset.act||node.id).split(':'),r=snapshot.rows.find(r=>r.id===id);
 switch(cmd){
 case 'statWeek':case 'statDay':kind=cmd==='statWeek'?'weekly':'daily';day=today;navigate('hub');break;
 case 'mine':navigate('history');person=me.id;render();break;
 case 'csv':csvExport();break;
 case 'daily':case 'weekly':kind=cmd;flag='';limit=30;render();break;
 case 'prev':case 'next':day=add(day,(cmd==='prev'?-1:1)*(kind==='daily'?1:7));render();break;
 case 'today':day=today;render();break;
 case 'write':write(today);break;
 case 'plan':planLink(monday(today));break;
 case 'fill':if(kind==='weekly')planLink(monday(day));else write(day);break;
 case 'reset':navigate(activePage);break;
 case 'more':limit+=30;listRows();break;
 case 'close':drawer.close();break;
 case 'add':case 'member':memberForm(id);break;
 case 'accounts':location.href=snapshot.memberUrl;break;
 case 'edit':case 'view':reportForm(r,cmd==='edit');break;
 case 'word':word(r);break;
 case 'delete':removeReport(r);break;
 case 'guide':dialog('工作台使用说明','<p>点击「写日报」记录当天工作，点击「每周计划」填写五天安排和周五复盘。历史记录支持跨日期查询和导出 Word。</p><p>管理员可以查看和编辑成员已提交的汇报，在详情页删除记录。尚未提交的个人周计划草稿不会出现在列表中。</p>',btn('知道了','close','primary'));break;
 case 'identity':dialog('我的账号','<p>'+esc(me.name)+'　'+roleNames[me.role]+'</p><p>'+esc(me.dept)+'</p>',(owner?btn('管理账号','member:'+me.id):'')+(snapshot.dashboard?btn('原工作台','dashboard'):'')+btn('关闭','close','primary'));break;
 case 'dashboard':location.href=snapshot.dashboard;break;
 }
});
document.addEventListener('DOMContentLoaded',()=>loadDashboard().catch(e=>{$('sub').textContent='';$('center').innerHTML='<div class="empty"><p>'+esc(e.message)+'</p>'+btn('重新加载','reload','primary')+'</div>';document.querySelector('[data-act=reload]').onclick=()=>location.reload()}))
function csvExport(){
 if(!exportRows.length)return toast('当前筛选范围内没有记录');
 const isDay=kind==='daily';
 const head=['姓名','部门','日期','提交状态',...(isDay?['完成状态',...Object.values(labels)]:['周五','需要协调的事项','协助人和时限',...questions,...days.flatMap(day=>['计划','交付物','困难','实际情况','完成状态'].map(t=>day+t))])];
 const data=exportRows.map(r=>{
  const d=r.data,u=users[r.uid];
  return [u.name,u.dept,r.day,r.id?'已提交':'未提交',...(isDay?[states[d.state],d.planned_work,d.expected_result,d.tomorrow_plan,d.difficulty]:[add(r.day,4),d.coord,d.help,...questions.map((_,i)=>d['review'+i]),...days.flatMap((_,i)=>[d['plan'+i],d['goal'+i],d['issue'+i],d['actual'+i],states[d['state'+i]]])])]
 });
 const quote=v=>{const s=String(v??'');return '"'+(/^\s*[=+@-]/.test(s)?"'":'')+s.replaceAll('"','""')+'"'};
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob(['\ufeff'+[head,...data].map(row=>row.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));a.download='远聆创新科技_'+typeName[kind]+'_'+day+'.csv';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000)
}
