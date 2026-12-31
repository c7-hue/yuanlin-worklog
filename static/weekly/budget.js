(()=>{
 const states={pending:'待审批',approved:'已批准',returned:'已退回',rejected:'已拒绝'};
 const groups=['硬件物料','研发打样','软件与服务','办公设备','市场调研','其他'];
 const money=n=>'¥'+(n/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
 const dateTime=s=>new Date(s).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
 const status=s=>'<span class="flag '+s+'">'+states[s]+'</span>';
 const sum=arr=>arr.reduce((total,i)=>total+i.price*i.qty,0);
 const control=(text,act,cls='outline')=>'<button type="button" class="'+cls+'" data-budget="'+act+'">'+text+'</button>';
 let rows=[],tab='all',search='',month='',generation=0;
 let shoppingStatus='pending';
 const filters=[['pending','待购买'],['bought','已购买'],['all','全部记录']];
 if($('toast').textContent)toast($('toast').textContent);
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
  if(isBoss())connectSocket();
  const seq=++generation;
  const selected=shoppingParam();
  if(filters.some(([value])=>value===selected)){
   tab='shopping';shoppingStatus=selected;
  }else if(tab==='shopping')reset();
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
 const metric=(pic,label,value)=>'<i>'+icon(pic)+'</i><span><small>'+label+'</small><strong>'+value+'</strong></span>';
 let shoppingItems=null;
 function draw(){
  const pending=rows.filter(r=>r.status==='pending'),approved=rows.filter(r=>r.status==='approved'&&new Date(Date.parse(r.reviewed)+28800000).toISOString().slice(0,7)===today.slice(0,7));
  const shopping=tab==='shopping';
  const target=location.pathname+(shopping?'?shopping='+shoppingStatus:'')+'#budget';
  if(location.pathname+location.search+location.hash!==target)history.replaceState(null,'',target);
  $('overview').hidden=false;
  $('overview').innerHTML=[
   control(metric('clip','待审批申请',pending.length+' 笔'),'pending','budgetMetric'),
   control(metric('history','待审批金额',money(pending.reduce((n,r)=>n+r.cents,0))),'pending','budgetMetric'),
   control(metric('check','本月已批准',money(approved.reduce((n,r)=>n+r.cents,0))),'current','budgetMetric'),
   control(metric('bag','待购清单','<span id="shopping-pending">—</span> 项'),'tab:shopping','budgetMetric')
  ].join('');
  const heading=shopping?'<div class="shoppingTitle"><h2>待购清单</h2>'+select('shoppingStatus','购买状态',filters,shoppingStatus)+'</div>':'<h2>'+(isBoss()?'团队采购申请':'申请记录')+'</h2>';
  const action=shopping?'<a class="primary" href="'+esc(document.body.dataset.shoppingCreate)+'">＋ 添加待购物品</a>':(!isBoss()?control('＋ 新建申请','new','primary'):'');
  const tabs=Object.entries({all:'全部',...states,shopping:'待买'}).map(([k,v])=>
   control(v+(k==='pending'?' '+pending.length:''),'tab:'+k,tab===k?'active':'')
  ).join('');
  const placeholder=shopping?'搜索物品、规格或记录人':'搜索物品、申请人或用途';
  const note=shopping?'<span id="shopping-total"></span>物品仅供团队记录，无需审批。':
   month?'仅显示本月批准的申请。点击「全部」恢复列表。':'金额单位为人民币。本月已批准金额按审批日期统计，审批通过后仍需另行采购和付款。';
  $('center').innerHTML='<div class="toolbar">'+heading+'<div class="actions">'+control('刷新','refresh')+action+'</div></div>'+
   '<div class="budgetTools"><div class="budgetTabs">'+tabs+'</div><input id="budgetFind" aria-label="'+(shopping?'搜索待购物品':'搜索采购')+'" type="search" placeholder="'+placeholder+'" value="'+esc(search)+'"></div>'+
   '<div id="orders"></div><p class="sheet-note">'+note+'</p>';
  $('budgetFind').oninput=e=>{search=e.target.value;list()};
  if(shopping)$('f-shoppingStatus').onchange=e=>{shoppingStatus=e.target.value;search='';draw()};
  shoppingItems=null;
  list();
  loadShopping($('shopping-pending'),shopping)
 }
 async function loadShopping(counter,includeItems){
  try{
   const url=document.body.dataset.shoppingSummary+(includeItems?'?include=items&status='+shoppingStatus:'');
   const response=await fetch(url,{cache:'no-store'});
   if(!response.ok||response.redirected)throw Error();
   const data=await response.json();
   if(!counter.isConnected)return;
   counter.textContent=data.pending_count;
   if(includeItems){shoppingItems=data.items;list()}
  }catch{
   if(includeItems&&counter.isConnected){
    $('orders').innerHTML='<div class="empty">无法加载待购清单　'+control('重新加载','refresh')+'</div>'
   }
  }
 }
 const tableHeader=(labels,cls='')=>'<div class="purchaseRow heading '+cls+'">'+labels.map(x=>'<span>'+x+'</span>').join('')+'</div>';
 function listShopping(){
  if(shoppingItems===null){
   $('orders').innerHTML='<div class="empty">正在读取待购物品…</div>';
   return
  }
  const query=search.trim().toLowerCase();
  const matches=shoppingItems.filter(i=>[i.name,i.specification,i.category,i.creator,i.notes].join(' ').toLowerCase().includes(query));
  $('shopping-total').textContent=matches.length+' 项 · 预计合计 '+money(matches.reduce((n,i)=>n+i.subtotal,0))+'　';
  if(!matches.length){
   $('orders').innerHTML='<div class="empty">'+icon('bag')+(query?'没有匹配的物品':shoppingStatus==='bought'?'暂无已购物品':'暂无待购物品')+'</div>';
   return
  }
  $('orders').innerHTML=tableHeader(['物品 / 规格','记录人','预计小计','预计购买','状态','操作'],'shoppingItem')+matches.map(i=>{
   const bought=i.status==='bought';
   return '<div class="purchaseRow shoppingItem"><div><b>'+esc(i.name)+' × '+esc(i.quantity)+'</b><small>'+esc([i.category,i.specification].filter(Boolean).join(' · '))+'</small></div>'+
    '<div class="buyer">'+esc(i.creator)+'</div><strong>'+money(i.subtotal)+'<small>单价 '+money(i.unit_price)+'</small></strong><span class="need expected">'+esc(i.expected_date||'未定')+'</span>'+
    '<div><span class="flag '+(bought?'approved">已买':'pending">待买')+'</span></div>'+
    '<div class="itemActions"><a href="'+esc(i.edit_url)+'">编辑</a>'+control(bought?'标记待买':'标记已买','toggleItem:'+i.id,'')+control('删除','deleteItem:'+i.id,'removeItem')+'</div>'+
    (i.notes?'<div class="itemNotes">'+esc(i.notes)+'</div>':'')+'</div>'
  }).join('')
 }
 function changeItem(button,id,remove){
  const item=shoppingItems.find(i=>i.id===id);
  if(!item)return;
  if(!remove)return saveItem(button,item,false);
  confirmBox.innerHTML='<h2>删除待购记录？</h2><p>“'+esc(item.name)+'”将从团队清单中移除，删除后无法恢复。</p>'+
   '<div class="footrow"><button class="outline">取消</button><button class="primary danger">确认删除</button></div>';
  confirmBox.querySelector('.outline').onclick=()=>confirmBox.close();
  confirmBox.querySelector('.primary').onclick=()=>{confirmBox.close();saveItem(button,item,true)};
  confirmBox.showModal()
 }
 async function saveItem(button,item,remove){
  const status=item.status==='bought'?'pending':'bought';
  const actions=button.closest('.itemActions');
  actions.querySelectorAll('button').forEach(b=>b.disabled=true);
  try{
   const response=await fetch(remove?item.delete_url:item.toggle_url,{
    method:'POST',headers:{Accept:'application/json','X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]').value},
    body:remove?null:new URLSearchParams({status})
   });
   if(!response.ok||response.redirected)throw Error();
   if(activePage==='budget')draw();
   toast(remove?'已删除待购记录':status==='bought'?'已标记为已买':'已恢复为待买')
  }catch{
   actions.querySelectorAll('button').forEach(b=>b.disabled=false);
   toast('更新失败，请刷新后重试。')
  }
 }
 function list(){
  if(tab==='shopping')return listShopping();
  const matches=rows.filter(r=>(tab==='all'||r.status===tab)&&(!month||r.reviewed&&new Date(Date.parse(r.reviewed)+28800000).toISOString().startsWith(month))&&[r.name,r.detail.category,r.detail.purpose,...r.detail.items.map(i=>i.item)].join(' ').toLowerCase().includes(search.trim().toLowerCase()));
  $('orders').innerHTML=matches.length?tableHeader(['采购内容','申请人','申请金额','采购时间','状态','操作'])+matches.map(r=>{
   const d=r.detail,can=isBoss()&&r.status==='pending';
   return '<div class="purchaseRow"><div><b>'+esc(d.items[0].item)+(d.items.length>1?' 等 '+d.items.length+' 项':'')+'</b><small>'+esc(d.category)+' · '+dateTime(r.submitted)+' 提交</small></div><div class="buyer">'+esc(r.name)+'<small>'+esc(r.dept)+'</small></div><strong>'+money(r.cents)+'</strong><span class="need">'+esc(d.due)+'</span><div>'+status(r.status)+'</div>'+control(can?'审批':'详情','show:'+r.id,can?'primary':'outline')+'</div>'
  }).join(''):'<div class="empty">'+icon('clip')+'暂无符合条件的申请</div>'
 }
 function form(r){
  const d=r?.detail||{};
  const earliest=add(today,-3);
  const content='<p class="recordinfo">申请人　'+esc(applicant().name)+'　'+esc(applicant().dept)+'</p><div class="two"><label class="field">费用类别'+select('category','费用类别',groups.map(v=>[v,v]),d.category)+'</label><label class="field">采购时间<input type="date" name="due" min="'+earliest+'" required value="'+esc(d.due||today)+'">'+(d.due&&d.due<earliest?'<small>原采购时间已超出补填范围，请重新选择。</small>':'')+'</label></div><div class="itemsHead"><b>采购明细</b>'+control('＋ 添加物品','add','link')+'</div><div id="lines"></div><div class="total">申请总额 <strong id="sum"></strong></div><div class="two"><label class="field">采购用途<textarea name="purpose" required maxlength="1000" placeholder="用于哪个项目或任务？">'+esc(d.purpose)+'</textarea></label><label class="field">申请原因<textarea name="reason" required maxlength="1000" placeholder="为什么现在需要采购？">'+esc(d.reason)+'</textarea></label></div><label class="field">供应商或报价来源（选填）<input name="vendor" maxlength="200" placeholder="商家名称、报价说明或链接" value="'+esc(d.vendor)+'"></label>';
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
  let html='<div class="budgetMeta">'+status(r.status)+' <span>'+esc(r.name)+' · '+esc(r.dept)+'</span> <span>'+dateTime(r.submitted)+' 提交</span></div><p>采购时间　'+esc(d.due)+'　 ·　'+esc(d.category)+'</p><div class="costs">'+d.items.map(i=>'<div><span>'+esc(i.item)+'<small>'+money(i.price)+' × '+i.qty+'</small></span><b>'+money(i.price*i.qty)+'</b></div>').join('')+'<div class="total">申请总额<strong>'+money(r.cents)+'</strong></div></div>'+[['采购用途',d.purpose],['申请原因',d.reason],['报价来源',d.vendor]].filter(x=>x[1]).map(([l,t])=>'<div class="detail"><strong>'+l+'</strong><p>'+esc(t)+'</p></div>').join('');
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
   try{await request({action,id:r.id,note});selfActionAt=Date.now();confirmBox.close();drawer.close();toast(statusText(action));await window.renderBudget()}
   catch(err){e.target.disabled=false;confirmBox.querySelector('.err').textContent=err.message}
  };confirmBox.showModal()
 }
 const statusText=k=>'采购申请'+states[k];
 let socket=null,retries=0,wsTimer=null,wsDenied=false,selfActionAt=0;
 function scheduleReconnect(){
  clearTimeout(wsTimer);
  wsTimer=setTimeout(connectSocket,Math.min(30000,3000*2**retries++))
 }
 function connectSocket(){
  if(!isBoss()||wsDenied)return;
  if(socket&&(socket.readyState===WebSocket.OPEN||socket.readyState===WebSocket.CONNECTING))return;
  const url=(location.protocol==='https:'?'wss://':'ws://')+location.host+'/ws/purchases/';
  try{socket=new WebSocket(url)}catch{return scheduleReconnect()}
  socket.onopen=()=>{retries=0};
  socket.onclose=e=>{
   socket=null;
   if(e.code===4403){wsDenied=true;return}
   scheduleReconnect()
  };
  socket.onerror=()=>{if(socket)socket.close()};
  socket.onmessage=e=>{
   let msg;try{msg=JSON.parse(e.data)}catch{return}
   if(!msg||msg.type!=='purchase_changed')return;
   if(Date.now()-selfActionAt>2500)toast('有新采购申请，列表已自动更新');
   if(activePage==='budget')window.renderBudget()
  }
 }
 document.addEventListener('visibilitychange',()=>{
  if(!document.hidden&&isBoss()&&(!socket||socket.readyState===WebSocket.CLOSED))connectSocket()
 });
 document.addEventListener('click',e=>{
  const button=e.target.closest('[data-budget]');if(!button||activePage!=='budget')return;
  const [act,k]=button.dataset.budget.split(':');
  if(act==='toggleItem'||act==='deleteItem')return changeItem(button,k,act==='deleteItem');
  if(act==='tab'&&k==='shopping')shoppingStatus='pending';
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
