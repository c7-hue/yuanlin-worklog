'use strict';
// Each document uses a copy of the supplied company template with XML-safe fields.
function zipDocx(files){
 const encode=new TextEncoder(),blocks=[],directory=[];
 const le=(n,count=4)=>Array.from({length:count},(_,i)=>(n>>>(8*i))&255),u=n=>le(n,2);
 let offset=0;
 for(const [path,xml] of Object.entries(files)){
  const name=encode.encode(path),bytes=encode.encode(xml);let crc=-1;
  for(const x of bytes){crc^=x;for(let j=0;j<8;j++)crc=(crc>>>1)^((crc&1)?0xedb88320:0)}
  const common=[...u(20),...u(0),...u(0),...u(0),...u(33),...le(~crc),...le(bytes.length),...le(bytes.length),...u(name.length),...u(0)];
  let head=Uint8Array.from([...le(0x04034b50),...common,...name]);
  blocks.push(head,bytes);
  directory.push(...le(0x02014b50),...u(20),...common,...u(0),...u(0),...u(0),...le(0),...le(offset),...name);
  offset+=head.length+bytes.length;
 }
 const count=blocks.length/2;
 return new Blob([...blocks,Uint8Array.from(directory),Uint8Array.from([...le(0x06054b50),...le(0),...u(count),...u(count),...le(directory.length),...le(offset),...u(0)])],{type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'})
}
function buildWord(data,start,name){
 const values={...data,name,period:cn(start)+'（周一）至'+cn(add(start,4))+'（周五）',date:cn(data.date||add(start,4))};
 const actual=[];
 days.forEach((day,i)=>{
  values['state'+i]=states.slice(1).map((s,j)=>(Number(data['state'+i])===j+1?'☑ ':'☐ ')+s).join('\n');
  if(data['actual'+i]?.trim())actual.push(day+'：'+data['actual'+i]);
 });
 if(actual.length)values.review0=[data.review0,...actual].filter(Boolean).join('\n');
 const key='word/document.xml';
 const xml=templateFiles[key].replace(/\{\{(\w+)\}\}/g,(_,k)=>esc(values[k]||'').replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]/g,'').replace(/\r?\n/g,'</w:t><w:br/><w:t xml:space="preserve">'));
 return zipDocx({...templateFiles,[key]:xml})
}
function downloadWord(data,start,name){
 const blob=buildWord(data,start,name),a=document.createElement('a');
 a.href=URL.createObjectURL(blob);a.download='每周工作计划_'+(name||'员工').replace(/[^\p{L}\p{N}_-]/gu,'_')+'_'+start+'.docx';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000)
}
