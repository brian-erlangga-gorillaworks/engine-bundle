'use strict';
const el=id=>document.getElementById(id),key='runner.desk.review.20261215';
const items=[];
function add(parent,tag,text){
 const child=document.createElement(tag);
 if(text)child.textContent=text.replaceAll('**','').replaceAll(String.fromCharCode(96),'');
 parent.append(child);return child;
}
function update(){
 const selected=items.filter(x=>x.box.checked).map(x=>x.id);
 el('count').textContent=selected.length+' of '+items.length+' selected';
 el('copy').disabled=!selected.length;
 el('result').textContent='';
 try{localStorage.setItem(key,JSON.stringify(selected))}catch{el('result').textContent='Selections only last while this tab stays open.'}
}
function render(md){
 const list=el('list');list.textContent='';
 let group,selected=[];
 try{const v=JSON.parse(localStorage.getItem(key));if(Array.isArray(v))selected=v}catch{}
 for(const line of md.split(/\r?\n/)){
  if(/^## [123] ·/.test(line)){
   add(list,'h2',line.slice(3));group=add(list,'div');group.className='options';
  }else if(line.startsWith('| ☐ ')){
   const cells=line.split('|').slice(1,-1).map(c=>c.trim());
   const id=cells[0].slice(-2),label=add(group,'label'),box=add(label,'input');
   box.type='checkbox';box.checked=selected.includes(id);box.onchange=update;
   add(label,'i',id);const text=add(label,'span');
   add(text,'b',cells[1]);if(cells.length===5)add(text,'span',cells[2]);
   add(text,'span','Success  ·  '+cells.at(-2));add(label,'em',cells.at(-1));
   items.push({id,box,title:cells[1].split('**.')[0].replaceAll('**','')});
  }
 }
 for(const n of ['first','all','clear'])el(n).onclick=()=>{
  for(const x of items)x.box.checked=n==='all'||(n==='first'&&Number(x.id)<=6);
  update();
 };
 el('copy').onclick=async()=>{
  const text='North Star shortlist\n'+items.filter(x=>x.box.checked).map(x=>x.id+' · '+x.title).join('\n');
  try{await navigator.clipboard.writeText(text);el('result').textContent='Copied. Paste the shortlist into your development chat.'}
  catch{el('result').textContent=text}
 };
 update();
}
fetch('/review.md').then(r=>{if(!r.ok)throw Error();return r.text()}).then(render).catch(()=>{el('list').textContent='Could not load the review list. Refresh North Star.'});
