'use strict';
window.weeklyAdapter=(()=>{
 const url=document.body.dataset.endpoint;
 const versions={},jobs=new Map(),busy=new Set(),outstanding=new Set();
 async function load(){
   const res=await fetch(url,{cache:'no-store'});
   if(!res.ok||res.redirected)throw Error();
   const data=await res.json();
   Object.assign(versions,data.versions);
   return data
 }
 // Serialise writes for a week. An explicit submission always keeps its own snapshot.
 async function send(key){
   if(busy.has(key))return;
   const queue=jobs.get(key);
   if(!queue?.length)return;
   busy.add(key);
   const item=queue.shift();
   let result=null,message='保存失败，请先导出 Word 后检查登录状态或网络。';
   try{
     const res=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json',
        'X-CSRFToken':document.querySelector('[name=csrfmiddlewaretoken]').value},
        body:JSON.stringify({week:key,data:item.data,action:item.action,version:versions[key]||'|'})});
     const json=await res.json();
     if(!res.ok||!json.version){message=json.message||message}
     else{versions[key]=json.version;result=json}
   }catch{}
   busy.delete(key);
   if(!queue.length&&result)outstanding.delete(key);
   if(!queue.length||item.action!=='draft'||!result)item.callback(result,message);
   if(queue.length)send(key)
 }
 function save(key,data,action,callback){
   outstanding.add(key);
   if(!jobs.has(key))jobs.set(key,[]);
   const queue=jobs.get(key);
   if(queue.at(-1)?.action==='draft')queue.pop();
   queue.push({data:{...data},action,callback});
   if(action==='draft')setTimeout(()=>send(key),320);
   else send(key)
 }
 window.addEventListener('beforeunload',e=>{
   if(outstanding.size){e.preventDefault();e.returnValue=''}
 });
 return {load,save}
})();
