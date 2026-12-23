const field = (title, name, value = "", type = "text", extra = "required") =>
  `<label>${title}<input type="${type}" name="${name}" value="${h(value)}" ${extra}></label>`;
const area = (title, name) =>
  `<label>${title}<textarea name="${name}" rows="3" required maxlength="2000"></textarea></label>`;
const select = (title, name, values, v) =>
  `<label>${title}<select name="${name}" required>${opt(values, v)}</select></label>`;
function show(
  title,
  content,
  action = "",
  save = "Save",
  id = "",
  dest = view,
) {
  modal.querySelector("audio")?.pause();
  modal.innerHTML = `<form><div class="bar"><h2>${title}</h2>${flex}${btn("close", "", "x", "flat", "Close")}</div><div class="inside">${content}<div class="error" role="alert"></div></div>${action ? "<footer>" + btn("close", "Cancel") + '<button class="primary" type="submit">' + save + "</button></footer>" : ""}</form>`;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  $("dialog form").onsubmit = async (ev) => {
    ev.preventDefault();
    if (!action || busy || ev.target.querySelector('[type=submit]')?.disabled) return;
    if (action === "batch") return saveClaims(ev.target);
    const body = new FormData(ev.target);
    if (id) body.set("id", id);
    await mutate(action, body, dest);
  };
}
async function mutate(action, body, dest) {
  if (busy) return;
  busy = true;
  const target = ["restoreCase","removeCase"].includes(action) ? cases.find(x => x.id === Number(body.get("id"))) : c;
  if (target) body.set("revision", target.revision);
  const b = $("dialog [type=submit]");
  if (b) b.disabled = true;
  const progress = $("dialog #progress");
  if (progress && action==="import") progress.textContent = body.has("audioLanguage") ? "Transcribing locally and checking claims… Keep this window open." : "Checking files and extracting records…";
  try {
    const result = await api(action === "new" ? "" : "/" + target.id + "/" + action, body);
    if (action === "deleteCase" || action === "removeCase") {
      await load();
      if (c) go("register");
      const panel = $("#deletedCases");
      if (panel) {
        panel.open = true;
        panel.scrollIntoView({block:"nearest"});
      }
      toast(action === "removeCase" ? "Case permanently removed." : "Case moved to Deleted cases.");
      return;
    }
    const previous = new Set((c?.files||[]).map(f=>f.id));
    c = result;
    localStorage.satyaKhojCase = c.id;
    cases = await api("");
    selected = null;
    go(dest);
    if(action==="import") {
      const sound=files().find(f=>!previous.has(f.id) && soundRows(f.id).length);
      if(sound){openAudio(sound);toast("Audio saved · SHA-256 matched");return}
    }
    toast(
      action === "verifyAll"
        ? c.audit[0].detail
        : action === "verify"
          ? c.audit[0].action
          : action === "import"
            ? (c.undated?.some(e=>!e.audio && !e.site) ? "Evidence added. Check Details for undated records." : "Evidence added. Timeline updated.")
            : "Saved.",
    );
  } catch (err) {
    if (progress) progress.textContent = "";
    if (modal.open) $(".error").textContent = err.message;
    else toast(err.message);
  } finally {
    busy = false;
    if (b) b.disabled = false;
  }
}
function caseForm(edit) {
  let x = edit ? c : {};
  show(
    edit ? "Edit case" : "Register a case",
    field("Case title", "title", x.title) +
      field("Reference or FIR number", "reference", x.reference, "text", "") +
      field("Case officer", "officer", x.officer || signedIn) +
      (edit
        ? ""
        : field("Subject", "subject") +
          field(
            "Incident date",
            "incident",
            new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10),
            "date",
          ) +
          '<input type="hidden" name="zone" value="330">'),
    edit ? "edit" : "new",
    edit ? "Save changes" : "Create case",
    "",
    "overview",
  );
  if (edit) $("dialog footer").insertAdjacentHTML("afterbegin",btn("deleteCase","Delete case","","removeCase"));
}
function attribution(f = {}) {
  return (
    field(
      "Device (optional)",
      "device",
      f.device,
      "text",
      f.id ? "required" : "",
    ) +
    select(
      "Subject link",
      "linked",
      { 0: "Unverified · context only", 1: "Linked to " + c.subject },
      f.linked ?? 0,
    )
  );
}
function uploader() {
  show(
    "Import evidence",
    `<label class="drop">${icon("file-up", 26)}<b>Select files or drop them here</b><small>CDR (CSV, XLS, XLSX) · CSV, JSON, TXT, SMS XML · EML, MSG, MBOX<br>JPG, JPEG, PNG, WebP, BMP, TIFF<br>MP4, MOV, AVI, MKV, WebM · MP3, WAV, M4A · 12 MB total</small><input type="file" name="files" multiple required accept=".mp3,.wav,.m4a,.csv,.xls,.xlsx,.json,.txt,.jpg,.jpeg,.png,.webp,.bmp,.tif,.tiff,.eml,.msg,.mbox,.xml,.mp4,.mov,.avi,.mkv,.webm"></label>
 <fieldset id="audioOptions" hidden disabled><label>Recording language<select name="audioLanguage"><option value="">Auto-detect</option><option value="hi">Hindi</option><option value="en">English</option></select></label><small>One recording up to 5 minutes. Check the transcript before confirming a statement.</small></fieldset>
 <fieldset id="clipOptions" hidden disabled>
 <label>Sample every (seconds)<input name="frameInterval" type="number" min="1" max="120" step="1" value="5" required></label>
 <label>Video start · ${timezone(c.zone)} (optional)<input name="videoStart" type="datetime-local" step="1"></label>
 <small>One clip up to 1080p, 120 seconds and 12 samples. Without a start, frames use the creation tag if available or stay outside the timeline. OCR only, no audio.</small>
 </fieldset><small id="progress" role="status"></small><div id="imageReview" hidden></div>
 ${btn("scan","Read screenshot or receipt","scan-line","wide")}
 ${attribution()}<p>Link verified devices only. Default time zone: ${timezone(c.zone)}.</p>
 <details><summary>Formats and sample rows</summary><pre>timestamp,type,location,detail
${c.incident} 20:01,GPS,Home,Fix
${c.incident} 20:31,Outgoing call,,42 s</pre>For maps, include latitude and longitude. Google Timeline visits, paths and location records are supported. Use ISO dates or DD/MM/YYYY.</details>`,
    "import",
    "Register evidence",
    "",
    view==="cdr" ? "cdr" : "vault",
  );
  const d = $(".drop");
  const input = d.querySelector("input");
  input.onchange = () => reviewImages(input);
  d.ondragover = (e) => e.preventDefault();
  d.ondrop = (e) => {
    e.preventDefault();
    input.files = e.dataTransfer.files;
    input.onchange();
  };
}
function recordText(e) {
  return [e.content, e.source, e.ref, e.metadata && JSON.stringify(e.metadata)].filter(Boolean).join(" ");
}
function extractedFields(e) {
  if (!e.metadata) return "";
  function format(value) {
    if (Array.isArray(value)) return value.map(format).join("\n");
    if (value && typeof value === "object")
      return Object.entries(value).map(([k,v]) => k+" · "+format(v)).join("\n");
    return String(value ?? "");
  }
  const fields = Object.entries(e.metadata).filter(([,v]) => format(v));
  return '<dl class="briefList extracted">' + fields.map(([k,v]) =>
    "<dt>"+h(k)+"</dt><dd>"+h(format(v))+"</dd>").join("") + "</dl>" +
    (e.content ? "<h3>"+(e.type==="Email" ? "Message body" : "Frame or image OCR")+"</h3><pre>"+h(e.content)+"</pre>" : "") +
    (e.truncated ? "<small>Excerpt only. Download the original for the complete body.</small>" : "");
}
function inspectUndated(id) {
  const e = c.undated.find(x => x.id === id);
  if (!e) return;
  if(e.audio && !e.failed)return openAudio(file(e.fid),e.id);
  show("Source inspection", "<h3>"+h(e.detail)+"</h3>"+
    '<p>No usable absolute time. Excluded from timeline comparisons.</p>'+
    (e.failed ? "<p>Hash mismatch</p>" : "")+
    btn("file:"+e.fid,h(file(e.fid).name+" · "+e.ref),"file-text","text")+
    "<small>"+h(e.original)+"</small>"+extractedFields(e)+
    (e.ocr ? "<h3>Unedited OCR</h3>" : "")+(!e.content ? "<pre>"+h(e.raw)+"</pre>" : ""));
}
function inspectEvent(e) {
  const f = file(e.fid);
  show(
    "Source inspection",
    `<div class="row">${badge(result(e, claimFilter))}${flex}<code>E-${pad(e.id)}</code></div><h3>${h(e.detail)}</h3>
 <p>${h(e.location || e.type)} · ${h(f.device)} · ${e.linked ? "Linked" : "Unlinked"}</p>
 ${e.ocr ? '<p>Reviewed transcription' + (e.amount ? ' · Amount ' + h(e.amount) : '') + '</p>' : ''}
 ${(e.mapPlace||e.lat!=null)&&!e.failed?btn("mapFile:"+e.id,"View map","map","text"):""}${sourceFacts(e)}<small>Recorded · ${h(e.original)}<br>Corrected · ${stamp(e.stamp)} ${timezone(c.zone)} (${f.correction} s)</small>
 ${e.cdr?.reference ? btn("undated:"+e.cdr.reference,"View tower reference","file-search","text") : ""}${extractedFields(e)}${leadNotes(e)}<hr><div class="cap">Source record</div>${btn("file:" + f.id, h(f.name + " · " + e.ref), "file-text", "text")}${e.ocr ? '<h3>Unedited OCR</h3>' : ''}${e.content ? "" : "<pre>"+h(e.raw)+"</pre>"}
 ${claims()
   .map(
     (a) =>
       `<div class="compare"><div class="row">${badge(e.results[a.id])}${flex}${btn("detail:" + a.id, ref(a) + " · Review", "arrow-up-right", "text")}</div><p>${h(a.body)}</p><small>${h(reason(e, a))}</small></div>`,
   )
   .join("")}`,
  );
}
function reason(e, a) {
  const r = e.results[a.id];
  if (e.failed) return "File hash mismatch. Excluded from assessment.";
  if (e.inconsistent)
    return "The coordinates are far from the recorded place. Check the source.";
  if (r === "outside") return "Outside " + period(a) + ".";
  if (r === "unlinked") return "No confirmed link to this subject.";
  if (e.cdr && a.kind === "At location") {
    const d = e.cdr, km = d.distanceKm?.[a.id];
    if (d.issue) return d.issue;
    if (!d.coords) return (d.basis || "No tower coordinates") + ". Check the cell site list.";
    if (km == null) return "Check the call type and claimed city. No reliable tower comparison.";
    return towerLabel(e, a) + ". " + (r === "conflict"
      ? "Beyond the " + d.threshold + " km review threshold. Verify the serving cell and subscriber."
      : "A nearby tower cannot confirm presence.") + " Tower coordinates are not handset GPS.";
  }
  if (e.distances?.[a.id] != null)
    return (
      e.distances[a.id] +
      " km from the centre of " +
      a.place +
      ". " +
      (r === "conflict"
        ? "Beyond the 50 km review threshold."
        : "Proximity alone cannot confirm a visit.")
    );
  if (e.inferredFrom) return "Inferred from " + e.inferredFrom + ". Context only.";
  if (e.mentioned) return "A place mentioned in text is not a GPS fix.";
  if (r === "context") return "This record cannot verify the claim.";
  return a.kind === "At location"
    ? e.location +
        (r === "support" ? " matches " : " differs from ") +
        a.place +
        ". Check device possession and alternate names."
    : "Outgoing call inside the claim window. Confirm who used the device.";
}
function inspectClaim(a) {
  show(
    "Statement " + ref(a),
    `<div class="row">${a.archived ? badge("archived") : badge(a.status)}${flex}${c.archived || c.conclusion ? "" : btn("toggleClaim:" + a.id, a.archived ? "Restore" : "Archive", "archive", "text")}</div><h3>“${h(a.body)}”</h3><small>${period(a)} · ${h(a.place || a.kind)} · ${h(a.ref)}</small>
 ${a.archived ? "" : evidenceList(a)}${a.review ? "<p>" + h(a.review.reviewer + " · " + a.review.decision + (a.review.note ? " — " + a.review.note : "")) + "</p>" : ""}
 ${c.archived || c.conclusion || a.archived ? "" : "<hr><h2>Review statement</h2>" + select("Decision", "decision", { Reviewed: "Reviewed", "Follow up": "Follow up", Disputed: "Disputed" }) + '<details><summary>Add note</summary><textarea name="note" aria-label="Note" rows="2" maxlength="2000"></textarea></details>'}`,
    c.archived || c.conclusion || a.archived ? "" : "review",
    "Save review",
    a.id,
    "reviews",
  );
  const clip=(c.undated||[]).find(e=>e.audio && !e.failed && a.ref===soundRef(e));
  if(clip)$("dialog blockquote,dialog h3")?.insertAdjacentHTML("afterend",btn("undated:"+clip.id,"Listen to source","play","text"));
  if (a.review && $("dialog [name=decision]")) {
    $("dialog [name=decision]").value=a.review.decision;
    $("dialog [name=note]").value=a.review.note || "";
    if (a.review.note) $("dialog details textarea[name=note]").closest("details").open=true;
  }
}
function search() {
  show(
    "Search cases and evidence",
    '<input type="search" id="find" aria-label="Search cases and evidence" placeholder="Case title, ID, FIR, person or keyword" autofocus><div id="matches"></div><div id="related"></div>',
  );
  const arr = [
    ...c.claims.map((a) => ["detail:" + a.id, a.body, "quote"]),
    ...c.files.map((f) => ["file:" + f.id, f.name, "files"]),
    ...(c.undated || []).map(e => ["undated:"+e.id, (e.audio?e.ref+" · ":"No time · ")+e.detail, "file-text", recordText(e)]),
    ...c.events.map((e) => [
      "event:" + e.id,
      time(e.stamp) + " · " + e.detail + " " + e.location,
      kindIcon(e), recordText(e),
    ]),
  ];
  const input = $("#find");
  input.oninput = () => {
    const query = searchKey(input.value);
    const hits = cases.filter(x => !isDeleted(x) && matchesCase(x,query))
      .sort((a,b) => caseRank(a,query) - caseRank(b,query));
    const caseLinks = hits.slice(0,40).map(x =>
      btn("open:" + x.id, "<span>" + sub(x.title, [code(x), x.reference, x.subject, x.archived ? "Archived" : ""].filter(Boolean).join(" · ")) + "</span>", "folder-open", "match")
    ).join("");
    const evidence = query ? arr.filter(t => searchKey(t[1]+" "+(t[3]||"")).includes(query))
      .slice(0,40).map(([act,t,i]) => btn(act,h(t),i,"match")).join("") : "";
    $("#matches").innerHTML =
      ((caseLinks ? '<div class="cap">Cases</div>' + caseLinks : "") +
       (evidence ? '<div class="cap">Within ' + h(c.title) + '</div>' + evidence : "")) ||
      "<p>No exact matches</p>";
    if (hits.length) {
      clearTimeout(searchTimer);
      $("#related").replaceChildren();
    } else relatedSearch(input);
  };
  input.onkeydown = ev => {
    if (ev.key === "Enter") {
      ev.preventDefault();
      $("#matches button")?.click();
    }
  };
  input.oninput();
}
document.addEventListener("input", (ev) => {
  const id = ev.target.id,
    v = ev.target.value;
  if (!["term", "claimFilter", "day", "label", "source"].includes(id)) return;
  if (id === "term") q = v;
  if (id === "day") day = v;
  if (id === "claimFilter") claimFilter = v;
  if (id === "source") source = v;
  if (id === "label") label = v;
  pageNo = 0;
  filterRows();
});
document.addEventListener("keydown", (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
    ev.preventDefault();
    if (c && !modal.open) search();
  }
  if (ev.key === "Escape") document.body.classList.remove("mobileNav");
});
document.addEventListener("click", async (ev) => {
  const target = ev.target.closest("[data-do]");
  if (!target || busy) return;
  const [act, v] = target.dataset.do.split(":"),
    id = +v,
    f = c && file(id);
  try {
    if (c?.conclusion && ["edit","archive","claim","upload","scan","attribute","clock","toggleClaim","toggleFile","deleteCase"].includes(act)) {
      go("reviews");
      toast("Reopen the case to make changes.");
      return;
    }
    switch (act) {
      case "signout":await signOut();break;
      case "account":accountDialog();break;
      case "menu":
        document.body.classList.toggle(
          innerWidth <= 900 ? "mobileNav" : "hideNav",
        );
        break;
      case "go":
        go(v);
        break;
      case "switch":
        show(
          "Switch case",
          cases.filter(x => !isDeleted(x))
            .map((x) =>
              btn(
                "open:" + x.id,
                h(
                  code(x) + " · " + x.title + (x.archived ? " · Archived" : ""),
                ),
                "folder-open",
                "match",
              ),
            )
            .join("") +
            '<hr><div class="row wrap">' +
            btn("new", "New case", "plus", "primary") +
            btn("go:register", "All cases") +
            caseAction() +
            "</div>",
        );
        break;
      case "open":
        await load(id);
        break;
      case "search":
        search();
        break;
      case "page":
        pageNo += id;
        filterRows();
        break;
      case "select":
        selected = id;
        draw();
        break;
      case "mapFile":
        viewport = null;
        selected = eventAt(id)?.id;
        go("overview", String(eventAt(id).fid));
        break;
      case "zoom":
        zoom = Math.min(2, Math.max(1, zoom + id * 0.25));
        draw();
        break;
      case "step":
        step(id);
        break;
      case "close":
        modal.close();
        break;
      case "new":
        caseForm(false);
        break;
      case "deleteCase":
        show("Delete case?", sub(c.title,code(c)) +
          "<p>This moves the case and its evidence to Case register → Deleted cases. You can restore them there.</p>",
          act,"Delete case","","register");
        $("dialog [type=submit]").className = "confirmRemove";
        break;
      case "removeCase": {
        const entry = cases.find(x => x.id === id && isDeleted(x));
        if (!entry) break;
        const body = new FormData();
        body.set("id", entry.id);
        body.set("confirmation", code(entry));
        await mutate(act, body, "register");
        break;
      }
      case "restoreCase": {
        const entry = cases.find(x => x.id === id && isDeleted(x));
        if (entry) show("Restore case?",sub(entry.title,code(entry)),act,"Restore case",id,"overview");
        break;
      }
      case "finalize":
        show("Finalize case", sub(c.title,code(c)) +
          select("Investigator conclusion","outcome",{"":"Select a conclusion","Alibi supported":"Alibi supported","Alibi contradicted":"Alibi contradicted","Inconclusive":"Inconclusive"},"") +
          field("Reviewed by","reviewer",signedIn === "Investigator" ? c.officer : signedIn,"text",'required maxlength="100"') +
          area("Reasons for this conclusion","note") +
          "<small>Finalizing locks changes until you reopen the case.</small>",
          act,"Save and finalize","","reviews");
        break;
      case "reopen":
        show("Reopen case",sub(c.title,code(c))+area("Reason for reopening","reason")+
          "<small>The previous conclusion will remain in History.</small>",act,"Reopen case","","reviews");
        break;
      case "edit":
        caseForm(true);
        break;
      case "claim":
        autoForm();
        break;
      case "scan": scanImage();break;
      case "upload":
        uploader();
        break;
      case "suggest":
        await runExtraction();
        break;
      case "audio": openAudio(f);break;
      case "file":
        inspectFile(f);
        break;
      case "detail":
        inspectClaim(claim(id));
        break;
      case "undated": inspectUndated(id); break;
      case "event":
        inspectEvent(eventAt(id));
        break;
      case "verifyAll":
        checkFiles();
        break;
      case "verify": {
        let b = new FormData();
        b.set("id", id);
        await mutate(act, b, "audit");
        break;
      }
      case "clock":
        show(
          "Clock correction",
          "<p>" +
            h(f.name) +
            "</p>" +
            field(
              "Total seconds to add",
              "correction",
              f.correction,
              "number",
              'required min="-86400" max="86400"',
            ) +
            "<small>Two minutes fast? Enter −120. Original times stay on file. Changes reset reviews.</small>" +
            '<div id="impact"></div>' +
            area("Reference used for correction", "reason"),
          act,
          "Apply correction",
          id,
          "vault",
        );
        previewClock(f);
        break;
      case "attribute":
        show(
          "Attribution",
          attribution(f) + area("Basis for this change", "reason"),
          act,
          "Update link",
          id,
          "vault",
        );
        break;
      case "archive":
      case "toggleClaim":
      case "toggleFile": {
        let x = act === "archive" ? c : act === "toggleFile" ? f : claim(id),
          verb = x.archived ? "Restore" : "Archive";
        show(
          verb + " record",
          "<p>" +
            h(x.name || x.title || x.body) +
            "</p><p>You can restore archived items. Evidence changes reset reviews.</p>",
          act,
          verb,
          id || "",
          act === "archive"
            ? "register"
            : act === "toggleFile"
              ? "vault"
              : "claims",
        );
        break;
      }
      case "export":
      case "json": {
        const link = document.createElement("a");
        link.href = URL.createObjectURL(
          new Blob([JSON.stringify(act === "json" ? c.audit : c, null, 2)], {
            type: "application/json",
          }),
        );
        link.download =
          code(c) + (act === "json" ? "-history.json" : "-case.json");
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 5000);
        break;
      }
      case "print":
        await reportAnalysis();
        if (view !== "report") break;
        $("#print").innerHTML = reportText();
        window.print();
        break;
      case "help":
        show(
          "Help",
          "<h3>Start a case</h3><p>Open Case register → New case. Add statements and evidence, then check the timeline.</p><h3>Check a finding</h3><p>Select an event to see its source. Open the statement to record your decision.</p><p>Text matches are automated suggestions. Verify the speaker and context.</p><p>Use fictional data only. Files on disk are not encrypted.</p>" +
            rules(),
        );
        break;
    }
  } catch (error) {
    toast(error.message);
  }
});
startWorkspace().catch(
  (e) => (main.textContent = "Unable to load cases. " + e.message),
);
