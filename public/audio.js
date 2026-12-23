"use strict";

function soundRows(fid) {
  return (c.undated || []).filter(e => e.fid === fid && e.audio)
    .sort((a,b) => a.audio.start - b.audio.start);
}
function soundRef(e) {
  return "F-" + pad(e.fid) + " · " + file(e.fid).name + " · " + e.ref + " · E-" + e.id;
}
function soundClaim(e) {
  const d=e.audio.claim || {};
  show("Review spoken statement",
    '<p>'+h(soundRef(e))+'</p><blockquote>'+h(e.raw)+'</blockquote>'+
    '<small>Confirm the speaker, date and exact wording. '+h(d.note || "")+'</small>'+
    area("Statement", "body")+
    select("Claim type","kind",{"":"Choose type","At location":"At location","Outgoing call":"Made an outgoing call","No outgoing calls":"No outgoing calls"},d.kind||"")+
    field("Claimed location","place",d.place)+
    '<div class="dates">'+field("Start · "+timezone(c.zone),"start",d.start,"datetime-local")+
    field("End (exclusive)","end",d.end,"datetime-local")+'</div>'+
    '<input type="hidden" name="audioEvent" value="'+e.id+'">'+
    '<label class="omit"><input required type="checkbox"> I checked the speaker and statement against the recording.</label>',
    "claim","Confirm statement","","analysis");
  const fields=$("dialog form").elements;
  fields.body.value=e.raw;
  fields.kind.onchange=()=>{fields.place.parentElement.hidden=fields.place.disabled=fields.kind.value!=="At location"};
  fields.kind.onchange();
}

function openAudio(f, selected=0) {
  const rows=soundRows(f.id);
  if(!rows.length || f.archived || f.verified===false)return inspectFile(f);
  const readOnly=c.archived || c.conclusion;
  const first=rows[0];
  show("Audio evidence",
    '<div class="row wrap"><strong class="filename">'+h(f.name)+'</strong>'+flex+
    btn("file:"+f.id,"Details","file-search")+'</div>'+
    '<small>F-'+pad(f.id)+' · Whisper · '+h(({en:'English',hi:'Hindi'})[first.metadata.Language]||first.metadata.Language)+' · Offsets from start</small>'+
    '<div class="soundControls"><audio controls preload="metadata" src="/api/cases/'+c.id+'/audio/'+f.id+'"></audio>'+
    '<div class="row"><input id="soundFind" type="search" aria-label="Search transcript" placeholder="Search transcript or notes">'+
    '<button type="button" id="marks" aria-pressed="false">Bookmarks</button></div></div>'+
    '<small>Voice labels are estimates. Claim screening checks up to six first-person segments. Confirm words and times by listening.</small>'+
    (!first.linked?'<p>Unlinked recording. Link the verified source to compare spoken claims.</p>':'')+
    (first.metadata["Claim model"]?'<p>Claim suggestions unavailable. Review the transcript manually.</p>':'')+
    '<div id="soundList"></div><small id="soundStatus" role="status"></small>');
  const player=$("dialog audio"), list=$("#soundList"),find=$("#soundFind"),marks=$("#marks");
  player.onerror=()=>{$("#soundStatus") && ($("#soundStatus").textContent="Playback failed. Verify the file and browser codec support.")};
  let stopAt=null;
  player.ontimeupdate=()=>{
    if(stopAt!==null && player.currentTime>=stopAt){player.pause();stopAt=null}
  };
  player.onpause=()=>{stopAt=null};
  const filters=[];
  for(const e of rows) {
    const a=e.audio,d=a.claim;
    const section=document.createElement("section");
    section.className="soundRow";
    section.innerHTML='<div class="row wrap"><button type="button" class="jump">'+h(e.ref)+'</button>'+
      '<small>'+(a.speaker?"Speaker "+a.speaker:"Voice unassigned")+'</small>'+flex+
      (readOnly?(a.bookmark?"Bookmarked":""):'<button class="mark" type="button"></button>')+'</div>'+
      '<p>'+h(e.detail)+'</p>'+
      (d?'<small>Suggested · '+h([d.kind,d.place,period(d),d.note].filter(Boolean).join(" · "))+'</small>':"")+
      (d?.count?'<p><strong>Potential conflict · '+d.count+' records</strong></p>'+
        d.conflicts.map(id=>{const x=eventAt(id);return btn("event:"+id,h(file(x.fid).name+" · "+x.ref+" · "+time(x.stamp)),"file-search","text")}).join(""):"")+
      (readOnly?'<p>'+h(a.note)+'</p>':'<details><summary>Investigator note</summary><textarea rows="2" maxlength="1000" aria-label="Investigator note">'+h(a.note)+'</textarea><button type="button" class="saveNote">Save note</button></details>'+
        (e.raw && e.linked?'<button type="button" class="reviewAudio">Review statement</button>':""))+
      '<small role="status"></small>';
    list.append(section);
    const status=section.lastElementChild;
    section.querySelector(".jump").onclick=async()=>{
      player.currentTime=a.start;
      stopAt=a.end;
      try{await player.play()}catch{status.textContent="Press play to listen."}
    };
    const review=section.querySelector(".reviewAudio");
    if(review)review.onclick=()=>{player.pause();soundClaim(e)};
    filters.push(()=>section.hidden=(marks.getAttribute("aria-pressed")==="true"&&!a.bookmark)||
      ![e.detail,a.note].join(" ").toLowerCase().includes(find.value.trim().toLowerCase()));
    if(e.id===selected)requestAnimationFrame(()=>section.scrollIntoView({block:"center"}));
    if(readOnly)continue;
    const mark=section.querySelector(".mark"), save=section.querySelector(".saveNote");
    const paint=()=>{
      mark.textContent=a.bookmark?"Bookmarked":"Bookmark";
      mark.setAttribute("aria-pressed",String(a.bookmark));
    };
    paint();
    async function annotate(toggle) {
      if(busy)return;
      busy=true;
      mark.disabled=save.disabled=true;
      const data=new FormData();
      const cid=c.id;
      const note=toggle?a.note:section.querySelector("textarea").value;
      const bookmark=toggle?!a.bookmark:a.bookmark;
      Object.entries({id:e.id,revision:c.revision,note,bookmark:Number(bookmark)}).forEach(([k,v])=>data.set(k,v));
      try{
        const updated=await api("/"+cid+"/audioNote",data);
        if(c.id===cid){c=updated;a.note=note;a.bookmark=bookmark;paint();filter()}
        status.textContent="Saved";
      }catch(err){status.textContent=err.message}
      finally{busy=false;mark.disabled=save.disabled=false}
    }
    mark.onclick=()=>annotate(true);
    save.onclick=()=>annotate(false);
  }
  function filter(){
    filters.forEach(fn=>fn());
    $("#soundStatus").textContent=list.querySelectorAll("section:not([hidden])").length+" of "+rows.length+" segments";
  }
  find.oninput=filter;
  marks.onclick=()=>{marks.setAttribute("aria-pressed",String(marks.getAttribute("aria-pressed")!=="true"));filter()};
  filter();
}

modal.addEventListener("close",()=>{if(!modal.open)modal.querySelector("audio")?.pause()});
