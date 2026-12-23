function cdrAlerts(calls) {
  const alerts=[], short=new Map(), sims=new Map();
  for(const e of calls) {
    const d=e.cdr, hour=Number(e.stamp.slice(11,13)), t=Date.parse(e.stamp+"Z");
    if(hour>=2 && hour<4)alerts.push(["Night call","2:00–4:00 AM",[e]]);
    if(d.imei && d.imsi) {
      const prev=sims.get(d.imei);
      if(prev && prev.cdr.imsi!==d.imsi)
        alerts.push(["IMSI changed",d.imei,[prev,e]]);
      sims.set(d.imei,e);
    }
    if(!(d.seconds>0 && d.seconds<=10))continue;
    const pair=[d.a,d.b].filter(Boolean).sort();
    const k=d.line || d.imsi || d.imei || (pair.length===2 ? pair.join("/") : "");
    if(!k)continue;
    const q=short.get(k) || [];
    while(q.length && t-Date.parse(q[0].stamp+"Z")>300000)q.shift();
    q.push(e);
    short.set(k,q);
    if(q.length>=4) {
      if(!q.alert || !q.alert.includes(q[0])) {
        q.alert=q.slice();
        alerts.push(["Short-call burst",k,q.alert]);
      } else q.alert.push(e);
    }
  }
  return alerts;
}

"use strict";

function cdrView() {
  const ids = new Set(c.events.filter(e => e.cdr).map(e => e.fid));
  const choices = files().filter(f => ids.has(f.id)).map(f => [f.id,f.name]);
  return ["CDR analysis", "Call detail records · " + timezone(c.zone), upload().replace("Add evidence","Upload CDR"),
    '<section class="panel pad"><div class="row wrap" id="cdrFilters">' +
    '<label>Source<select id="cdrFile"><option value="">All CDR files</option>' +
    opt(Object.fromEntries(choices),"") + '</select></label>' +
    '<label>Number to trace<input id="cdrNumber" type="tel" placeholder="Exact number" maxlength="40"></label>' +
    '<label>Gap threshold (minutes)<input id="cdrGap" type="number" required min="1" max="525600" value="60"></label>' +
    '<button id="cdrRun" class="primary">Apply</button></div><p id="cdrCount"></p>' +
    '<details><summary>Import format</summary><p>CSV, XLSX or XLS · Date, Time, Call Type, A Party, B Party, Duration (seconds), IMEI, IMSI, Cell ID, LAC, Operator. Use text cells for identifiers. A and B are the recorded parties. Check your operator’s codes before linking a file.</p>' +
    '<p>OUT / MOC = outgoing, IN / MTC = incoming. Unknown codes require review. For a separate tower list use Cell ID, LAC, Operator, Latitude, Longitude. A site identifies a tower only.</p></details></section>' +
    '<div id="cdrResults"></div>'];
}

function bindCDR() {
  const number = x => String(x || "").replace(/[ ()-]/g,"");
  const isCall = e => /^(incoming|outgoing|missed) call$/i.test(e.type);
  const parties = d => [...new Set([d.a,d.b,d.line,d.peer].filter(Boolean).map(number))];
  const moment = e => Date.parse(e.stamp + "Z");
  const sourceLink = e => btn("event:"+e.id, h(file(e.fid).name+" · "+e.ref),"file-search","flat");
  const root = $("#cdrResults");
  function panel(title,note,columns,rows) {
    const section = document.createElement("section");
    section.className = "panel";
    section.innerHTML = '<div class="bar"><h2>'+h(title)+'</h2>'+flex+'<small>'+h(note)+'</small></div>';
    const body=document.createElement("div");
    section.append(body);
    root.append(section);
    let limit=25;
    function showRows() {
      body.innerHTML=table(columns,rows.slice(0,limit).map(r=>r()));
      if(rows.length>limit) {
        const more=document.createElement("button");
        more.textContent="Show more";
        more.onclick=()=>{limit+=50;showRows()};
        body.append(more);
      }
    }
    showRows();
    return section;
  }

  function run() {
    if(!$("#cdrGap").reportValidity())return;
    disposeMap();
    root.replaceChildren();
    const fid=$("#cdrFile").value, target=number($("#cdrNumber").value);
    const threshold=Number($("#cdrGap").value || 60);
    const all=c.events.filter(e=>e.cdr && (!fid || e.fid==fid) && (!target || parties(e.cdr).includes(target)));
    const rows=all.filter(e=>!e.failed), calls=rows.filter(isCall);
    const review=rows.filter(e=>e.type==="CDR review");
    $("#cdrCount").textContent=rows.length+" records · "+calls.length+" calls · "+review.length+
      " for review · "+rows.filter(e=>!e.linked).length+" unlinked"+(all.length>rows.length?" · "+(all.length-rows.length)+" failed verification excluded":"");
    if(!rows.length) {
      root.innerHTML='<p class="notice">No matching CDR rows. Import a call detail export or check your filters.</p>';
      return;
    }
    const alerts=cdrAlerts(calls);
    panel("Activity for review", "4+ calls of 1–10 s in 5 min · SIM changes may reflect dual SIM use",
      "Pattern|Time|Detail|Sources",alerts.map(([pattern,detail,g])=>()=>tr("",h(pattern),h(stamp(g.at(-1).stamp)),h(detail),records(g))));
    const mismatches=[];
    const locations=claims().filter(a=>a.kind==="At location");
    for(const e of rows) {
      for(const a of locations) {
        if(e.results[a.id]==="conflict")
          mismatches.push(()=>tr("event:"+e.id,sub(ref(a),a.place),h(stamp(e.stamp)),
            sub(towerLabel(e,a),"Tower site only"),badge("conflict"),sourceLink(e)));
      }
    }
    if(mismatches.length)panel("Tower location conflicts","Linked records · check subscriber and cell coverage",
      "Statement|Time|Cell site|Assessment|Source",mismatches);
    const contacts=new Map(),devices=new Map(),sites=new Map(),sequences=new Map(),gaps=[];
    const collect=(map,k,v)=>{if(!map.has(k))map.set(k,[]);map.get(k).push(v)};
    for(const e of rows) {
      const d=e.cdr;
      if(isCall(e)) {
        let peers=target?parties(d).filter(x=>x!==target):d.peer?[number(d.peer)]:[];
        if(!peers.length && !target && d.a && d.b)peers=[[number(d.a),number(d.b)].sort().join(" ↔ ")];
        for(const p of peers)collect(contacts,p,e);
      }
      for(const [kind,id,other] of [["IMEI",d.imei,d.imsi],["IMSI",d.imsi,d.imei]]) {
        if(!id)continue;
        const k=kind+" · "+id;
        if(!devices.has(k))devices.set(k,{others:new Set(),lines:new Set(),events:[]});
        const group=devices.get(k);
        if(other)group.others.add(other);
        if(d.line)group.lines.add(d.line);
        group.events.push(e);
      }
      if(d.cell || d.coords)collect(sites,JSON.stringify([d.network,d.area,d.cell,d.coords,d.basis]),e);
      const line=target || d.line || d.imsi || d.imei || file(e.fid).name;
      collect(sequences,JSON.stringify([e.fid,line]),e);
    }
    function records(group) {
      return '<details><summary>'+group.length+' records</summary>'+group.slice(0,100).map(sourceLink).join(" ")+
        (group.length>100?'<small>First 100 shown. See the full list below.</small>':'')+'</details>';
    }
    panel("Frequent contacts", "Without a subscriber, pairs are shown together.",
      "Contact or pair|Calls|Known duration|Last call|Sources",
      [...contacts].sort((a,b)=>b[1].length-a[1].length).map(([p,g])=>()=>{
        const known=g.map(e=>e.cdr.seconds).filter(Number.isFinite);
        return tr("",h(p),g.length,known.length?known.reduce((x,y)=>x+y,0)+" s ("+known.length+"/"+g.length+")":"—",
                  h(stamp(g.at(-1).stamp)),records(g));
      }));
    if(devices.size)panel("Devices and SIMs","Multiple associations need review.",
      "Identifier|Associated IMSI or IMEI|Subscriber numbers|Sources",
      [...devices].map(([k,g])=>()=>tr("",h(k),h([...g.others].join(", ")||"—"),h([...g.lines].join(", ")||"—"),records(g.events))));
    if(sites.size){
      const mapped=[...sites.values()].filter(g=>g[0].cdr.coords);
      const section=panel("Cell sites","Tower positions only · no handset GPS",
        "Cell ID|Network / area|Coordinates|Source|Records",
        [...sites.values()].map(g=>()=>{
          const d=g[0].cdr;
          return tr("",h(d.cell || "—"),h([d.network,d.area].filter(Boolean).join(" / ")),
            h(d.coords?.join(", ") || "—"),d.reference?btn("undated:"+d.reference,"View site reference","file-search","flat"):h(d.basis || "Embedded"),records(g));
        }));
      if(mapped.length){
        const box=document.createElement("div");
        box.style.height="310px";
        section.firstChild.after(box);
        const m=liveMap=L.map(box,{scrollWheelZoom:false,preferCanvas:true,attributionControl:false});
        const coords=mapped.map(g=>g[0].cdr.coords);
        m.fitBounds(coords,{padding:[28,28],maxZoom:12});
        streetCase=null;
        localMap(m,coords,{lat:coords[0][0],lon:coords[0][1]});
        m.createPane("cdrPins").style.zIndex=550;
        const renderer=L.canvas({pane:"cdrPins"}).addTo(m);
        const sequence=rows.filter(e=>e.cdr.coords);
        const controls=document.createElement("div");
        controls.className="bar";
        controls.innerHTML='<input aria-label="Tower record" type="range" min="0" value="0" max="'+(sequence.length-1)+'"><button class="flat" type="button"></button>';
        box.after(controls);
        const slider=controls.firstChild, current=controls.lastChild;
        const focus=L.circleMarker(coords[0],{renderer,radius:13,color:"#102f44",fill:false,interactive:false}).addTo(m);
        function selectSite(){
          const event=sequence[Number(slider.value)];
          focus.setLatLng(event.cdr.coords);
          if(!m.getBounds().contains(event.cdr.coords))m.panTo(event.cdr.coords);
          current.textContent=stamp(event.stamp)+" · Cell "+(event.cdr.cell||"—");
          current.onclick=()=>inspectEvent(event);
        }
        slider.oninput=selectSite;
        selectSite();
        for(const g of mapped) {
          const marker=L.circleMarker(g[0].cdr.coords,{renderer,radius:8,color:"#086b66",fillOpacity:.8}).addTo(m);
          const tip=document.createElement("span");
          tip.textContent="Cell "+g[0].cdr.cell+" · "+g.length+" records";
          marker.bindTooltip(tip).on("click",()=>{
            slider.value=sequence.indexOf(g[0]);
            selectSite();
            inspectEvent(g[0]);
          });
        }
      }
    }
    for(const group of sequences.values()) {
      let end=-Infinity,prior;
      for(const e of group) {
        const start=moment(e);
        if(prior && start-end>=threshold*60000) {
          const a=prior,minutes=Math.floor((start-end)/60000);
          gaps.push(()=>tr("",h(file(a.fid).name),minutes+" min",sourceLink(a),sourceLink(e)));
        }
        const finish=start+(isCall(e)?(e.cdr.seconds||0)*1000:0);
        if(finish>end){end=finish;prior=e}
      }
    }
    const towerRows=rows.filter(e=>e.cdr.cell);
    if(towerRows.length)panel("Tower sequence","Chronological connections · site changes do not establish travel",
      "Time|Subscriber or equipment|Cell ID|Site lookup|Source",towerRows.map(e=>()=>tr("event:"+e.id,
      h(stamp(e.stamp)),h(e.cdr.line || e.cdr.imei || "—"),h(e.cdr.cell),h(e.cdr.basis),sourceLink(e))));
    panel("Communication gaps","Within each export · gaps do not establish inactivity.",
      "File|Gap|Previous record|Next record",gaps);
    const context=c.events.filter(e=>!e.cdr && !e.failed && e.linked);
    const related=[];
    let pos=0;
    for(const e of rows){
      if(!e.linked)continue;
      const t=moment(e);
      while(pos<context.length && moment(context[pos])<t-300000)pos++;
      let closest=null;
      for(let j=pos;j<context.length && moment(context[j])<=t+300000;j++){
        if(!closest || Math.abs(t-moment(context[j]))<Math.abs(t-moment(closest)))closest=context[j];
        if(moment(context[j])>=t)break;
      }
      if(closest) {
        const other=closest;
        related.push(()=>tr("",sourceLink(e),Math.round(Math.abs(t-moment(other))/1000)+" s",
          sub(other.type,other.detail.slice(0,90)),sourceLink(other)));
      }
    }
    panel("Nearby evidence","Nearest linked event within 5 minutes · timing alone is inconclusive.",
      "CDR source|Time difference|Other evidence|Source",related);
    panel("Call detail records", "Select a record for original fields.",
      "Time|Type|Parties|Cell ID|Reference",rows.map(e=>()=>tr("event:"+e.id,
        h(stamp(e.stamp)),sub(e.type,e.metadata["Original code"] || e.metadata.Direction),
        h(parties(e.cdr).join(" / ")),h(e.cdr.cell),sourceLink(e))));
  }
  $("#cdrRun").onclick=run;
  $("#cdrFile").onchange=run;
  $("#cdrNumber").onkeydown=e=>{if(e.key==="Enter")run()};
  run();
}
