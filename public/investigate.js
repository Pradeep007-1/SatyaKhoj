"use strict";
shapes.network='<rect x="9" y="2" width="6" height="6" rx="1"/><path d="M12 8v5M5 16v-3h14v3"/><rect x="2" y="16" width="6" height="6" rx="1"/><rect x="16" y="16" width="6" height="6" rx="1"/>';
shapes["messages-square"]='<path d="M4 4h13v10H9l-5 4zM10 17h6l4 4V8"/>';

function sourceRows(events,evidence={}){
 if(!events.length)return '<p>No matching records.</p>';
 return events.map(e=>'<button type="button" class="sourceRow" data-do="event:'+e.id+'"><span>'+h(stamp(e.stamp))+' · '+h(eventCategory(e))+(evidence[e.id]?' · '+h(evidence[e.id]):'')+(e.linked?'':' · Unlinked')+'</span><strong>'+h([e.location,eventDescription(e),e.amount].filter(Boolean).join(' · ').slice(0,320))+'</strong><small>'+h(file(e.fid).name+' · '+e.ref)+' ↗</small></button>').join('')
}
function askView(){
 return ['Case assistant',h(c.subject)+' · '+code(c),'',
 '<section class="panel pad"><form id="askForm" class="row"><input required minlength="2" maxlength="350" name="question" aria-label="Case question" placeholder="Ask about this case…"><button type="submit" class="primary">Ask</button></form><div id="examples" class="row">'+
 ['Where was the device between 8 PM and 10 PM?','Show potential conflicts','Last outgoing call','Show receipts'].map(s=>'<button type="button">'+s+'</button>').join('')+
 '</div><div id="answers" aria-live="polite"><p>Ask about locations, calls, receipts or conflicting records. Search messages in English or Hindi.</p></div></section>']
}
function bindAsk(){
 const form=$('#askForm'),out=$('#answers'),target=c;
 let sequence=0;
 $('#examples').onclick=ev=>{if(ev.target.matches('button')){form.elements.question.value=ev.target.textContent;form.requestSubmit()}};
 form.onsubmit=async ev=>{
  ev.preventDefault();
  const id=++sequence,data=new FormData()
  data.set('query',form.elements.question.value)
  out.textContent='Checking case records…'
  try{
   const reply=await api('/'+target.id+'/ask',data)
   if(target!==c||!out.isConnected||sequence!==id)return
   if(reply.revision!==c.revision)throw Error('Case updated. Refresh to see the latest records.')
   const events=reply.ids.map(eventAt)
   let summary='<p>'+h(reply.summary)+'</p>'
   if(events.length && reply.title==='Linked device locations')summary+='<small>Device readings alone cannot establish who carried it.</small>'
   out.innerHTML='<h2>'+h(reply.title)+' · '+events.length+'</h2><small>'+h(reply.scope||'All dates')+'</small>'+summary+'<div class="answerRows"></div>'
   const box=out.querySelector('.answerRows')
   let count=0
   function more(){
    box.querySelector('.more')?.remove()
    box.insertAdjacentHTML('beforeend',sourceRows(events.slice(count,count+30),reply.evidence))
    count+=30
    if(count<events.length){box.insertAdjacentHTML('beforeend','<button class="more">Show more</button>');box.querySelector('.more').onclick=more}
   }
   if(events.length)more()
  }catch(err){if(sequence===id)out.textContent=err.message}
 }
}
function graphView(){
 return ['Evidence graph',h(c.subject)+' · '+code(c),btn('go:vault','Evidence vault','hard-drive'),
 '<section class="panel pad"><div id="graphBox"></div></section>']
}
function bindGraph(){
 const root=$('#graphBox'),events=c.events.filter(e=>!e.failed)
 if(!events.length){root.innerHTML='<p>No active records to map.</p>';return}
 const nodes=new Map(),edges=new Map()
 function node(kind,value,e){
  if(!value)return
  const key=kind+'|'+value
  if(!nodes.has(key))nodes.set(key,{kind,value,records:new Set()})
  nodes.get(key).records.add(e)
  return key
 }
 function edge(a,b,e){
  if(!a||!b||a===b)return
  for(const [x,y] of [[a,b],[b,a]]){
   if(!edges.has(x))edges.set(x,new Map())
   const m=edges.get(x)
   if(!m.has(y))m.set(y,new Set())
   m.get(y).add(e)
  }
 }
 for(const e of events){
  const f=file(e.fid),src=node('File',f.name,e),device=f.device!==f.name?node('Source',f.device,e):src
  if(e.linked)edge(node('Subject',c.subject,e),device,e)
  else edge(node('Attribution','Unlinked',e),device,e)
  edge(device,src,e)
  edge(src,node('Record type',eventCategory(e),e),e)
  if(e.cdr){
    const d=e.cdr
    const numbers=[...new Set([d.a,d.b,d.line,d.peer].filter(Boolean))].map(n=>node('Number',n,e))
    for(const n of numbers)edge(src,n,e)
    if(d.a && d.b)edge(node('Number',d.a,e),node('Number',d.b,e),e)
    if(d.line && d.peer)edge(node('Number',d.line,e),node('Number',d.peer,e),e)
    const handset=node('IMEI',d.imei,e),sim=node('IMSI',d.imsi,e)
    edge(handset,sim,e)
    for(const k of [handset,sim]){
      edge(src,k,e)
      if(d.line)edge(node('Number',d.line,e),k,e)
    }
    if(d.cell)edge(src,node('Cell site',[d.network,d.area,d.cell].filter(Boolean).join(' / '),e),e)
  }
  if(['Message','Email'].includes(e.type)){
    edge(src,node('Sender',e.source,e),e)
    edge(src,node('Recipient',e.metadata?.Receiver || e.metadata?.Headers?.to,e),e)
  }
  if(e.location)edge(src,node(e.mentioned?'Mention':e.derived?'Nearby':'Location',e.location,e),e)
  for(const [kind,values] of Object.entries(e.entities||{}))for(const v of values)edge(src,node('Mention',v,e),e)
 }
 const keys=[...nodes.keys()].sort((a,b)=>nodes.get(a).kind.localeCompare(nodes.get(b).kind))
 let focus=keys.find(k=>k.startsWith('Subject|'))||keys[0],page=0
 root.innerHTML='<div class="row"><label for="focusNode">Explore</label><select id="focusNode">'+keys.map((k,i)=>'<option value="'+i+'">'+h(nodes.get(k).kind+' · '+nodes.get(k).value)+'</option>').join('')+'</select></div><div class="graphScroll"><div id="networkMap"></div></div><div id="graphNav" class="row"></div><div id="graphRecords"></div>'
 const selectNode=$('#focusNode'),map=$('#networkMap'),nav=$('#graphNav'),records=$('#graphRecords')
 selectNode.onchange=()=>{focus=keys[+selectNode.value];page=0;drawNetwork()}
 function drawNetwork(){
  selectNode.value=keys.indexOf(focus)
  const links=[...edges.get(focus)].sort((a,b)=>b[1].size-a[1].size),shown=links.slice(page*6,page*6+6)
  const height=shown.length*72
  const card=(key,num,cls)=>'<button type="button" class="graphNode '+cls+'" title="'+h(nodes.get(key).value)+'"><small>'+h(nodes.get(key).kind)+' · '+num+'</small><strong>'+h(nodes.get(key).value)+'</strong></button>'
  map.innerHTML='<svg aria-hidden="true" viewBox="0 0 600 '+height+'" preserveAspectRatio="none">'+shown.map((_,i)=>'<path d="M205 '+height/2+' C310 '+height/2+' 290 '+(36+72*i)+' 395 '+(36+72*i)+'" fill="none" stroke="#76a8aa" stroke-width="1.6"/>').join('')+'</svg>'+card(focus,nodes.get(focus).records.size,'origin')+'<div class="branches">'+shown.map(([k,rows])=>card(k,rows.size,'branch')).join('')+'</div>'
  function inspect(key,rows){
   const list=[...rows]
   records.innerHTML='<div class="row"><h2>'+h(nodes.get(key).value)+' · '+list.length+'</h2>'+flex+(key!==focus?'<button class="explore">Explore connections →</button>':'')+'</div><div class="graphList"></div>'
   if(key!==focus)records.querySelector('.explore').onclick=()=>{focus=key;page=0;drawNetwork()}
   let count=0
   function more(){
    records.querySelector('.nextRows')?.remove()
    records.querySelector('.graphList').insertAdjacentHTML('beforeend',sourceRows(list.slice(count,count+20)))
    count+=20
    if(count<list.length){records.insertAdjacentHTML('beforeend','<button class="nextRows">Show more</button>');records.querySelector('.nextRows').onclick=more}
   }
   more()
  }
  map.querySelector('.origin').onclick=()=>inspect(focus,nodes.get(focus).records)
  map.querySelectorAll('.branch').forEach((b,i)=>b.onclick=()=>{map.querySelector('.chosen')?.classList.remove('chosen');b.classList.add('chosen');inspect(...shown[i])})
  nav.innerHTML='<small>Lines show shared records. Mentions do not establish presence.</small>'+flex+(links.length>6?'<button class="prev">←</button><small>'+(page+1)+' / '+Math.ceil(links.length/6)+'</small><button class="next">→</button>':'')
  if(links.length>6){
   nav.querySelector('.prev').disabled=!page
   nav.querySelector('.next').disabled=(page+1)*6>=links.length
   nav.querySelector('.prev').onclick=()=>{page--;drawNetwork()}
   nav.querySelector('.next').onclick=()=>{page++;drawNetwork()}
  }
  inspect(focus,nodes.get(focus).records)
 }
 drawNetwork()
}

function imageFields(d, prefix = "") {
  return '<input type="hidden" name="'+prefix+'digest" value="'+h(d.sha)+'">'+
    select('Image type',prefix+'category',{Receipt:'Receipt',Record:'Screenshot'},d.amount?'Receipt':'Record')+
    '<label>Text<textarea name="'+prefix+'transcript" required maxlength="4000" rows="5">'+h(d.text)+'</textarea></label>'+
    field('Date and time · '+timezone(c.zone)+' (optional)',prefix+'stamp',d.stamp,'datetime-local','step="1"')+
    '<small>Leave blank if unknown. The image will stay outside the timeline.</small>'+
    field('Place (optional)',prefix+'place',d.place,'text','maxlength="160"')+
    field('Amount (optional)',prefix+'amount',d.amount,'text','maxlength="40"')
}

function bindAmount(form, prefix = "") {
  const type=form.elements[prefix+'category']
  type.onchange=()=>form.elements[prefix+'amount'].parentElement.style.display=type.value==='Receipt'?'':'none'
  type.onchange()
}

async function reviewImages(input) {
  const form=input.form, save=form.querySelector('[type=submit]'), panel=form.querySelector('#imageReview')
  const files=Array.from(input.files)
  const sounds=files.filter(f=>/\.(mp3|m4a|wav)$/i.test(f.name))
  const soundOptions=form.querySelector("#audioOptions")
  soundOptions.hidden=soundOptions.disabled=!sounds.length
  const videos=files.filter(f=>/\.(mp4|mov|avi|mkv|webm)$/i.test(f.name))
  const controls=form.querySelector('#clipOptions')
  controls.hidden=controls.disabled=!videos.length
  form.elements.videoStart.value=''
  form.elements.frameInterval.value='5'
  const status=form.querySelector('#progress')
  status.textContent=files.length ? files.length+' selected' : ''
  const run=Symbol()
  input.currentReview=run
  panel.replaceChildren()
  panel.hidden=true
  save.disabled=false
  input.setCustomValidity('')
  if(sounds.length>1){
    input.setCustomValidity("Import one recording at a time.")
    input.reportValidity()
    return
  }
  if(videos.length>1 || files.length>16){
    input.setCustomValidity('Choose at most 16 files, including one video.')
    input.reportValidity()
    return
  }
  if(files.reduce((n,f)=>n+f.size,0)>=12*1024*1024){
    input.setCustomValidity('Keep the combined upload under 12 MB.')
    input.reportValidity()
    return
  }
  const images=files.map((file,index)=>({file,index})).filter(x=>/\.(png|jpe?g|webp|bmp|tiff?)$/i.test(x.file.name))
  if(images.length>6){
    input.setCustomValidity('Select up to six images at once.')
    input.reportValidity()
    return
  }
  if(!images.length)return
  save.disabled=true
  panel.hidden=false
  for(const {file,index} of images){
    const block=document.createElement('section')
    panel.append(block)
    block.textContent='Reading '+file.name+'…'
    const data=new FormData()
    data.set('image',file)
    data.set('auto','1')
    try {
      const d=await api('/'+c.id+'/scan',data)
      if(!panel.isConnected || input.currentReview!==run)return
      block.innerHTML='<hr><strong>'+h(file.name)+'</strong>'
      if(d.photo){
        block.insertAdjacentHTML('beforeend',d.stamp ? '<p>EXIF · '+h(stamp(d.stamp))+' · unverified</p>' : '<p>No time or text detected. Saved as undated on import.</p>')
        continue
      }
      const img=document.createElement('img')
      img.alt=file.name
      img.style.cssText='width:100%;max-height:240px;object-fit:contain'
      block.append(img)
      img.src=d.preview
      const prefix='image'+index+'_'
      block.insertAdjacentHTML('beforeend',imageFields(d,prefix)+
        '<label><input type="checkbox" required> I checked this transcription against the image.</label>')
      bindAmount(form,prefix)
    } catch(err) {
      if(input.currentReview!==run)return
      block.textContent=file.name+' · '+err.message+' Select the files again to retry.'
      return
    }
  }
  save.disabled=false
}


function scanImage(){
 show('Read screenshot or receipt','<label>Image<input type="file" name="image" accept=".png,.jpeg,.jpg,.webp,.bmp,.tif,.tiff" required></label><img id="scanPreview" alt="Original image" hidden><div id="readState" role="status"></div><div id="scanFields"></div>','transcribe','Confirm and save','','vault')
 const form=$('dialog form'),input=form.elements.image,save=form.querySelector('[type=submit]'),fields=$('#scanFields'),status=$('#readState'),img=$('#scanPreview')
 save.disabled=true
 input.onchange=async()=>{
  fields.replaceChildren()
  save.disabled=true
  img.hidden=true
  const selected=input.files[0]
  if(!selected){status.textContent='';return}
  if(selected.size>=12*1024*1024){status.textContent='Keep images under 12 MB.';return}
  status.textContent='Reading text…'
  const data=new FormData(); data.set('image',selected)
  try{
   const d=await api('/'+c.id+'/scan',data)
   if(!fields.isConnected||input.files[0]!==selected)return
   status.textContent='Check the text and any suggested time against the image.'
   img.src=d.preview;img.hidden=false
   fields.innerHTML=imageFields(d)+attribution()
   bindAmount(form)
   save.disabled=false
  }catch(err){if(input.files[0]===selected)status.textContent=err.message}
 }
}
