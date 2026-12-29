(()=>{
 const states={pending:'待审批',approved:'已批准',returned:'已退回',rejected:'已拒绝'};
 const groups=['硬件物料','研发打样','软件与服务','办公设备','市场调研','其他'];
 const money=n=>'¥'+(n/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
 const dateTime=s=>new Date(s).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
 const status=s=>'<span class="flag '+s+'">'+states[s]+'</span>';
 const sum=arr=>arr.reduce((total,i)=>total+i.price*i.qty,0);
 const control=(text,act,cls='outline')=>'<button type="button" class="'+cls+'" data-budget="'+act+'">'+text+'</button>';
 let rows=[],tab='all',search='',month='',generation=0;
 const isBoss=()=>owner;
 const applicant=()=>me;
 async function request(body){
  const r=await fetch(document.body.dataset.budgetUrl,body?{method:'POST',headers:{
    'Content-Type':'application/json','X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]').value
  },body:JSON.stringify(body)}:{cache:'no-store'});
  if(r.redirected)throw Error('请重新登录。');
  const data=await r.json();if(!r.ok)throw Error(data.message||'操作失败');return data
 }
 window.renderBudget=async()=>{
  const seq=++generation;
  $('title').textContent=isBoss()?'采购预算审批':'我的采购申请';
  $('badge').textContent=isBoss()?'主管理员':'员工';
  $('sub').textContent=isBoss()?'核对采购明细，审批团队预算':'提交采购需求，跟踪审批进度';
  $('center').innerHTML='<p class="empty">正在读取申请…</p>';
  $('overview').hidden=true;
  try{
   const data=await request();
   if(activePage!=='budget'||generation!==seq)return;
   rows=data;draw()
  }catch(e){if(activePage==='budget'&&generation===seq)$('center').innerHTML='<div class="empty">无法加载采购申请　'+control('重新加载','refresh')+'</div>'}
 };
 function draw(){
  const pending=rows.filter(r=>r.status==='pending'),approved=rows.filter(r=>r.status==='approved'&&new Date(Date.parse(r.reviewed)+28800000).toISOString().slice(0,7)===today.slice(0,7));
  $('overview').hidden=false;
  $('overview').innerHTML=[['clip','待审批申请',pending.length+' 笔','pending'],['history','待审批金额',money(pending.reduce((n,r)=>n+r.cents,0)),'pending'],['check','本月已批准',money(approved.reduce((n,r)=>n+r.cents,0)),'current']].map(([pic,label,n,act])=>control('<i>'+icon(pic)+'</i><span><small>'+label+'</small><strong>'+n+'</strong></span>',act,'budgetMetric')).join('');
  $('overview').insertAdjacentHTML('beforeend','<a class="shopping-entry" href="/shopping/"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"><path d="M6 8V5a6 6 0 0 1 12 0v3M3 8h18l-1 13H4zM9 12v5"/></svg><strong>待购清单</strong><span><b id="shopping-pending">—</b> 项待购买</span><small>进入记录 →</small></a>');
  fetch('/shopping/summary/',{cache:'no-store'}).then(r=>r.ok?r.json():null).then(d=>{if(d&&$('shopping-pending'))$('shopping-pending').textContent=d.pending_count}).catch(()=>{});
  $('center').innerHTML='<div class="toolbar"><h2>'+(isBoss()?'团队采购申请':'申请记录')+'</h2><div class="actions">'+control('刷新','refresh')+(!isBoss()?control('＋ 新建申请','new','primary'):'')+'</div></div><div class="budgetTools"><div class="budgetTabs">'+Object.entries({all:'全部',...states}).map(([k,v])=>control(v+(k==='pending'?' '+pending.length:''),'tab:'+k,tab===k?'active':'')).join('')+'</div><input id="budgetFind" aria-label="搜索采购" type="search" placeholder="搜索物品、申请人或用途" value="'+esc(search)+'"></div><div id="orders"></div><p class="sheet-note">'+(month?'仅显示本月批准的申请。点击「全部」恢复列表。':'金额单位为人民币。本月已批准金额按审批日期统计，审批通过后仍需另行采购和付款。')+'</p>';
  $('budgetFind').oninput=e=>{search=e.target.value;list()};list()
 }
 function list(){
  const matches=rows.filter(r=>(tab==='all'||r.status===tab)&&(!month||r.reviewed&&new Date(Date.parse(r.reviewed)+28800000).toISOString().startsWith(month))&&[r.name,r.detail.category,r.detail.purpose,...r.detail.items.map(i=>i.item)].join(' ').toLowerCase().includes(search.trim().toLowerCase()));
  $('orders').innerHTML=matches.length?'<div class="purchaseRow heading">'+['采购内容','申请人','申请金额','预计采购日期','状态','操作'].map(x=>'<span>'+x+'</span>').join('')+'</div>'+matches.map(r=>{
   const d=r.detail,can=isBoss()&&r.status==='pending';
   return '<div class="purchaseRow"><div><b>'+esc(d.items[0].item)+(d.items.length>1?' 等 '+d.items.length+' 项':'')+'</b><small>'+esc(d.category)+' · '+dateTime(r.submitted)+' 提交</small></div><div class="buyer">'+esc(r.name)+'<small>'+esc(r.dept)+'</small></div><strong>'+money(r.cents)+'</strong><span class="need">'+esc(d.due)+'</span><div>'+status(r.status)+'</div>'+control(can?'审批':'详情','show:'+r.id,can?'primary':'outline')+'</div>'
  }).join(''):'<div class="empty">'+icon('clip')+'暂无符合条件的申请</div>'
 }
 function form(r){
  const d=r?.detail||{};
  const earliest=add(today,-3);
  const content='<p class="recordinfo">申请人　'+esc(applicant().name)+'　'+esc(applicant().dept)+'</p><div class="two"><label class="field">费用类别'+select('category','费用类别',groups.map(v=>[v,v]),d.category)+'</label><label class="field">预计采购日期<input type="date" name="due" min="'+earliest+'" required value="'+(d.due>=earliest?d.due:earliest)+'"></label></div><div class="itemsHead"><b>采购明细</b>'+control('＋ 添加物品','add','link')+'</div><div id="lines"></div><div class="total">申请总额 <strong id="sum"></strong></div><div class="two"><label class="field">采购用途<textarea name="purpose" required maxlength="1000" placeholder="用于哪个项目或任务？">'+esc(d.purpose)+'</textarea></label><label class="field">申请原因<textarea name="reason" required maxlength="1000" placeholder="为什么现在需要采购？">'+esc(d.reason)+'</textarea></label></div><label class="field">供应商或报价来源（选填）<input name="vendor" maxlength="200" placeholder="商家名称、报价说明或链接" value="'+esc(d.vendor)+'"></label>';
  dialog(r?'修改采购申请':'新建采购申请',content,btn('取消','close')+submitLabel(r?'保存并重新提交':'提交审批'),async v=>{
   const items=readItems();if(!items.length||items.some(i=>!i.item||!Number.isInteger(i.qty)||i.qty<1||i.price<=0)||!v.purpose.trim()||!v.reason.trim())throw Error('请完整填写物品、数量、单价、用途和申请原因');
   await request({...v,action:r?'update':'submit',id:r?.id,items});reset()
  },true);
  drawer.classList.add('purchaseDialog');(d.items||[{}]).forEach(line);$('lines').oninput=total
 }
 function line(v={}){
  if($('lines').children.length>=30)return;
  const row=document.createElement('div');row.className='purchaseItem';
  row.innerHTML='<label>物品名称 / 规格<input class="item" required maxlength="100" placeholder="如：手环传感器模组" value="'+esc(v.item)+'"></label><label>数量<input class="qty" type="number" min="1" max="99999" step="1" required value="'+(v.qty||1)+'"></label><label>单价（元）<input class="price" type="number" min="0.01" max="9999999.99" step="0.01" required placeholder="0.00" value="'+(v.price?(v.price/100).toFixed(2):'')+'"></label><span>小计<b></b></span><button type="button" aria-label="移除物品">'+icon('close')+'</button>';
  row.querySelector('button').onclick=()=>{if($('lines').children.length>1){row.remove();total()}};$('lines').append(row);total()
 }
 function readItems(){return [...$('lines').children].map(row=>({item:row.querySelector('.item').value.trim(),qty:Number(row.querySelector('.qty').value),price:Math.round(Number(row.querySelector('.price').value)*100)}))}
 function total(){const items=readItems();items.forEach((i,k)=>{$('lines').children[k].querySelector('b').textContent=money(i.qty*i.price);$('lines').children[k].querySelector('button').disabled=items.length===1});$('sum').textContent=money(sum(items))}
 function reset(){tab='all';month=search=''}
 function detail(r){
  const d=r.detail,can=isBoss()&&r.status==='pending';
  let html='<div class="budgetMeta">'+status(r.status)+' <span>'+esc(r.name)+' · '+esc(r.dept)+'</span> <span>'+dateTime(r.submitted)+' 提交</span></div><p>预计采购日期　'+esc(d.due)+'　 ·　'+esc(d.category)+'</p><div class="costs">'+d.items.map(i=>'<div><span>'+esc(i.item)+'<small>'+money(i.price)+' × '+i.qty+'</small></span><b>'+money(i.price*i.qty)+'</b></div>').join('')+'<div class="total">申请总额<strong>'+money(r.cents)+'</strong></div></div>'+[['采购用途',d.purpose],['申请原因',d.reason],['报价来源',d.vendor]].filter(x=>x[1]).map(([l,t])=>'<div class="detail"><strong>'+l+'</strong><p>'+esc(t)+'</p></div>').join('');
  if(can)html+='<label class="field">审批意见<textarea id="opinion" maxlength="1000" placeholder="退回或拒绝时，请填写具体原因"></textarea></label>';
  if(r.reviewed)html+='<div class="tip">审批人　'+esc(r.reviewerName)+'　'+dateTime(r.reviewed)+'<p>'+esc(r.note||'已批准')+'</p></div>';
  const canEdit=r.status==='pending'||r.applicant===me.id||isBoss();
  dialog('采购申请详情',html,(canEdit?control('编辑','edit:'+r.id,'outline'):'')+(can?control('拒绝','rejected','red')+control('退回补充','returned')+control('批准预算','approved','primary'):btn('关闭','close')),null);
  drawer.dataset.order=r.id
 }
 function decide(action,r){
  const note=$('opinion').value.trim();
  if(action!=='approved'&&!note){drawer.querySelector('.err').textContent='请先填写审批意见，说明原因。';$('opinion').focus();return}
  const label={approved:'批准',returned:'退回',rejected:'拒绝'}[action];
  confirmBox.innerHTML='<h2>确认'+label+'这笔采购申请？</h2><p>'+esc(r.name)+' · '+esc(r.detail.items[0].item)+' · <b>'+money(r.cents)+'</b></p><p>'+esc(note||'此操作仅批准预算，不会发起付款。')+'</p><div class="err"></div><div class="footrow"><button class="outline">取消</button><button class="primary">确认'+label+'</button></div>';
  confirmBox.querySelector('.outline').onclick=()=>confirmBox.close();
  confirmBox.querySelector('.primary').onclick=async e=>{
   e.target.disabled=true;
   try{await request({action,id:r.id,note});confirmBox.close();drawer.close();toast(statusText(action));await window.renderBudget()}
   catch(err){e.target.disabled=false;confirmBox.querySelector('.err').textContent=err.message}
  };confirmBox.showModal()
 }
 const statusText=k=>'采购申请'+states[k];
 document.addEventListener('click',e=>{
  const button=e.target.closest('[data-budget]');if(!button||activePage!=='budget')return;
  const [act,k]=button.dataset.budget.split(':');
  if(act==='refresh')return window.renderBudget();
  if(act==='new')return form();
  if(act==='add')return line();
  if(act==='show')return detail(rows.find(r=>r.id===k));
  if(act==='edit')return form(rows.find(r=>r.id===k));
  if(act==='revise')return form(rows.find(r=>r.id===drawer.dataset.order));
  if(['approved','returned','rejected'].includes(act))return decide(act,rows.find(r=>r.id===drawer.dataset.order));
  reset();tab=k||act;if(act==='current'){tab='approved';month=today.slice(0,7)}draw()
 })
})();
