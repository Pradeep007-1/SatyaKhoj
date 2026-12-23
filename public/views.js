const table = (cols, rows) =>
  `<div class="scroll"><table><thead><tr>${cols
    .split("|")
    .map((t) => "<th>" + t + "</th>")
    .join(
      "",
    )}</tr></thead><tbody>${rows.join("")}</tbody></table>${rows.length ? "" : '<div class="empty">No matching records</div>'}</div>`;
const tr = (act, ...cols) =>
  "<tr " +
  (act ? 'data-do="' + act + '"' : "") +
  ">" +
  cols.map((t) => "<td>" + t + "</td>").join("") +
  "</tr>";
const sub = (t, s) =>
  "<strong>" + h(t) + "</strong><small>" + h(s) + "</small>";
const opt = (obj, val) =>
  Object.entries(obj)
    .map(
      ([k, v]) =>
        `<option value="${h(k)}" ${k == val ? "selected" : ""}>${h(v)}</option>`,
    )
    .join("");
const col = (ico, content) =>
  '<div class="row">' + icon(ico) + "<div>" + content + "</div></div>";
function statementTable(arr) {
  return table(
    "Ref|Statement|Claim window|Assessment|Records|",
    arr.map((a) =>
      tr(
        "detail:" + a.id,
        "<code>" + ref(a) + "</code>",
        '<div class="quote">' + h(a.body) + "</div>",
        sub(
          time(a.start) + " – " + time(a.end),
          dt(a.start) +
            (a.start.slice(0, 10) !== a.end.slice(0, 10)
              ? " → " + dt(a.end)
              : ""),
        ),
        a.archived ? badge("archived") : badge(a.status),
        a.conflicts + " conflicting · " + a.supports + " supporting",
        btn("detail:" + a.id, "", "chevron-right", "flat", "Inspect statement"),
      ),
    ),
  );
}
function statements() {
  return [
    "Statements",
    h(c.subject) + " · " + timezone(c.zone),
    newClaim(),
    '<section class="panel">' +
      (c.claims.length
        ? statementTable(c.claims)
        : blank(
            "No statements",
            "Paste a statement or upload a text file.",
            newClaim(),
          )) +
      "</section>" +
      rules(),
  ];
}
function rules() {
  return '<details class="panel help"><summary>How comparisons work</summary><p>Only linked records from the start time up to, but excluding, the end time count. GPS and Wi-Fi place names must match exactly, ignoring capitalization. Each reading covers one moment. For GPS without a place label, a fix more than 50 km from a recognised Indian city centre flags a possible conflict after allowing for reported accuracy. Nearby fixes alone cannot confirm presence.</p><p>A linked CDR can flag a potential conflict when its tower is over 100 km from the claimed city centre. This review threshold does not describe coverage. A tower cannot establish the location of a person. Missed calls and unresolved sites do not count for this check.</p><p>An outgoing call can contradict a denial. Missing records prove nothing. Conflicts take priority. Reviewer decisions stay separate.</p></details>';
}
function vault() {
  return [
    "Evidence vault",
    files().length + (files().length === 1 ? " active file" : " active files"),
    (files().length && !c.archived
      ? btn("verifyAll", "Verify all", "shield-check")
      : "") + upload(),
    '<section class="panel">' +
      (c.files.length
        ? table(
            "File|Source|Linked to|Time range|Records|",
            c.files.map((f) =>
              tr(
                "file:" + f.id,
                col(
                  "file-text",
                  sub(f.name, "F-" + pad(f.id) + " · " + (f.detected?.join(", ") || f.brief?.types.join(", ") || (f.archived ? "Archived" : "Undated"))) +
                    verification(f),
                ),
                h(
                  f.device === f.name
                    ? f.brief?.sources.join(", ") || "—"
                    : f.device,
                ),
                f.archived
                  ? badge("archived")
                  : f.linked
                    ? item("link-2", c.subject)
                    : badge("unlinked"),
                f.brief
                  ? sub(
                      time(f.brief.start) + " – " + time(f.brief.end),
                      dateSpan(f.brief),
                    )
                  : "—",
                f.total + (soundRows(f.id).length ? " segments" : (c.undated || []).some(e=>e.fid===f.id) ? " · Undated records" : "") +
                  (JSON.parse(f.skipped)[0]
                    ? " · " + JSON.parse(f.skipped)[0] + " skipped"
                    : ""),
                soundRows(f.id).length && f.verified!==false ? btn("audio:"+f.id,"Listen","play") : btn("file:" + f.id, "Details", "file-search"),
              ),
            ),
          )
        : blank(
            "No evidence yet",
            "Add records, messages, email, images or short video clips.",
            upload(),
          )) +
      "</section>",
  ];
}
function filters(extra = "") {
  return `<div class="tools"><label class="query">${icon("search")}<input id="term" type="search" aria-label="Filter rows" value="${h(q)}" placeholder="Search records"></label>${extra}<small id="count"></small></div><div id="rows"></div><div id="pager"></div>`;
}
function deletedCases() {
  const deleted = cases.filter(isDeleted);
  if (!deleted.length) return "";
  return `<details id="deletedCases" class="panel" ${c ? "" : "open"}><summary class="bar">Deleted cases (${deleted.length})</summary>` +
    table("Case|Subject|",deleted.map(x => tr("",sub(x.title,code(x)),h(x.subject),
      '<div class="row deletedActions">' +
      btn("restoreCase:" + x.id,"Restore","archive-restore") +
      btn("removeCase:" + x.id,"Remove","","removeCase","Remove " + code(x) + " permanently") + "</div>"))) + "</details>";
}
function searchKey(value) {
  return String(value ?? "").normalize("NFKC").trim().toLowerCase().replace(/\s+/g," ");
}
function caseRank(x,query) {
  return [x.title,code(x),x.reference].some(value => searchKey(value) === query) ? 0 : 1;
}
function matchesCase(x,query) {
  const parts = [x.title,code(x),x.reference,x.subject,x.officer,x.incident].map(searchKey);
  return !query || parts.some(value => value.includes(query)) ||
    [code(x), x.reference].some(value => {
      const compact = s => searchKey(s).replace(/[\s./_-]+/g,"");
      return compact(query) && compact(value).includes(compact(query));
    });
}
function caseAction() {
  if (c.conclusion) return btn("go:reviews","Review case","circle-check");
  return c.archived
    ? btn("archive", "Restore case", "archive-restore")
    : btn("edit", "Edit case", "pen-line");
}
function register() {
  return [
    "Case register",
    cases.filter((x) => !x.archived).length +
      " active · " +
      cases.filter((x) => x.archived === 1).length +
      " archived",
    btn("new", "New case", "plus", "primary"),
    '<section class="panel">' +
      filters(
        '<select id="label" aria-label="Case status"><option value="">All cases</option><option value="active">Active</option><option value="open">In review</option><option value="newCase">New</option><option value="followup">Follow up</option><option value="ready">Ready to finalize</option><option value="final">Finalized</option><option value="archived">Archived</option></select>',
      ) +
      `</section>
<section class="panel"><div class="bar"><h2>Selected case</h2>${flex}${caseAction()}</div>
<div class="dossier"><div>${sub(c.title, code(c) + " · " + c.reference)}</div><div>${sub(c.officer, "Case officer")}</div><div>${sub(dt(c.incident), "Incident date")}</div><div>${sub(timezone(c.zone), "Fixed offset")}</div></div>
<div class="bar">${caseBadge(c)}<small>${conflicts().length} of ${claims().length} statements flagged</small>${flex}${btn("go:overview", "Open overview", "arrow-up-right", "text")}</div></section>` + deletedCases(),
  ];
}
function timeline() {
  return [
    "Evidence timeline",
    item("clock-3", timezone(c.zone)) +
      "Corrected times · Select an event to view its source.",
    upload(),
    '<section class="panel" id="plot"></section><section class="panel">' +
      filters(
        `<select id="claimFilter"  aria-label="Statement"><option value="">All statements</option>${opt(Object.fromEntries(claims().map((a) => [a.id, ref(a) + " · " + (a.place || a.kind)])), claimFilter)}</select><select id="source" aria-label="Source"><option value="">All sources</option>${opt(Object.fromEntries(files().map((f) => [f.id, f.name])), source)}</select><select id="label" aria-label="Assessment"><option value="">All labels</option>${opt(
          Object.fromEntries(
            Object.entries(statuses)
              .slice(0, 6)
              .map(([k, v]) => [k, v[0]]),
          ),
          label,
        )}</select><input type="date" id="day" aria-label="Event date">`,
      ) +
      "</section>",
  ];
}
function audit() {
  return [
    "History",
    timezone(c.zone) + " · " + c.audit.length + " entries",
    btn("json", "Export history", "download"),
    '<section class="panel">' + filters('<select id="historyType" aria-label="History type"><option value="">All activity</option><option value="reviews">Review decisions</option></select>') + "</section>",
  ];
}
function filterRows() {
  const match = (v) => String(v).toLowerCase().includes(q.trim().toLowerCase());
  let list, cols, row;
  if (view === "timeline") {
    list = c.events.filter(
      (e) =>
        (!source || e.fid == source) &&
        (!label || label === result(e, claimFilter)) &&
        (!day || e.stamp.startsWith(day)) &&
        match([
          e.detail, recordText(e),
          e.location,
          e.region,
          e.locality,
          e.type, eventCategory(e),
          e.stamp,
          e.ref,
          file(e.fid).name,
          file(e.fid).device,
        ]),
    );
    cols = "Time ↑|Event|Location|Source record|Assessment|";
    row = (e) =>
      tr(
        "event:" + e.id,
        sub(time(e.stamp), dt(e.stamp)),
        col(kindIcon(e), sub(eventCategory(e), eventDescription(e))),
        h((e.mentioned ? "Mentions " : "") + (e.location || "—")) +
          (e.region ? "<small>" + h(e.region) + "</small>" : "") +
          (e.inconsistent
            ? '<small class="alert">Check coordinates</small>'
            : ""),
        sub(file(e.fid).name, e.ref),
        badge(result(e, claimFilter)),
        btn("event:" + e.id, "", "arrow-up-right", "flat", "Inspect event"),
      );
  } else if (view === "register") {
    list = cases.filter(
      (x) =>
        !isDeleted(x) && (!label || (x.archived ? label === "archived" : label === "active" || x.stage === label)) &&
        matchesCase(x, searchKey(q)),
    );
    cols = "Case|Subject|Officer|Statements|Files|Status|";
    row = (x) =>
      tr(
        "open:" + x.id,
        sub(x.title, code(x) + " · " + x.reference),
        h(x.subject),
        h(x.officer),
        x.claims,
        x.files,
        caseBadge(x),
        btn("open:" + x.id, "Open", "arrow-right", "text"),
      );
  } else {
    const type=$("#historyType");
    if(type)type.onchange=()=>{pageNo=0;filterRows()};
    if(type?.value==="reviews"){
      list=c.reviews.filter(r=>match([r.decision,r.reviewer,r.note,"S-"+pad(r.claim)]))
      cols="Date and time|Statement|Decision|Reviewer|Note"
      row=r=>tr("",caseTime(r.created),"S-"+pad(r.claim),h(r.decision)+(r.valid?"":" · superseded"),h(r.reviewer),h(r.note||"—"))
    }else{
    list = c.audit.filter((x) => match(Object.values(x)));
    cols = "Date and time|Action|Recorded by|Details";
    row = (x) =>
      tr("", caseTime(x.created), h(x.action), h(x.actor), h(x.detail));
    }
  }
  $("#count").textContent =
    list.length + (list.length === 1 ? " record" : " records");
  $("#rows").innerHTML = table(
    cols,
    list.slice(pageNo * 30, pageNo * 30 + 30).map(row),
  );
  if (view === "timeline") plotEvents(list);
  $("#pager").innerHTML =
    list.length > 30
      ? '<div class="bar">' +
        (pageNo ? btn("page:-1", "Previous", "chevron-left") : "") +
        flex +
        "Page " +
        (pageNo + 1) +
        " of " +
        Math.ceil(list.length / 30) +
        flex +
        ((pageNo + 1) * 30 < list.length
          ? btn("page:1", "Next", "chevron-right")
          : "") +
        "</div>"
      : "";
}
function towerLabel(e, a) {
  const d = e.cdr;
  return "Tower " + (d.cell || "") + (d.near ? " near " + d.near : "") +
    " · " + d.distanceKm[a.id] + " km from " + a.place + " centre";
}
function evidenceList(a, print = false) {
  let arr = links(a);
  return arr.length
    ? table(
        "Assessment|Time|Record|Reference",
        arr.map((e) =>
          tr(
            print ? "" : "event:" + e.id,
            badge(e.results[a.id]),
            a.start.slice(0, 10) !== a.end.slice(0, 10)
              ? stamp(e.stamp)
              : time(e.stamp),
            e.cdr?.distanceKm?.[a.id] != null
              ? sub(towerLabel(e,a), "Tower site only · " + e.type)
              : h(e.location || e.detail),
            print
              ? h(file(e.fid).name + " · " + e.ref)
              : btn(
                  "event:" + e.id,
                  h(file(e.fid).name + " · " + e.ref),
                  "file-search",
                  "text",
                ),
          ),
        ),
      )
    : '<p class="empty">No comparable records within this window.</p>';
}
function card(a, print = false) {
  return `<section class="panel"><div class="pad"><div class="row"><code>${ref(a)}</code>${badge(a.status)}${flex}${print ? "" : btn("detail:" + a.id, c.conclusion ? "View" : "Review", "arrow-right")}</div><h3>“${h(a.body)}”</h3><small>${period(a)}${a.ref ? " · " + h(a.ref) : ""} · ${h(a.place || a.kind)}</small>${a.review ? "<p>" + h(a.review.decision + " · " + a.review.reviewer + (a.review.note ? " — " + a.review.note : "")) + "</p>" : ""}</div>${evidenceList(a, print)}</section>`;
}
function analysis() {
  return [
    "Contradictions",
    conflicts().length +
      (conflicts().length === 1 ? " statement flagged" : " statements flagged"),
    btn("go:reviews", "Review case", "clipboard-check"),
    '<div id="assist"></div>' +
      (conflicts().length
        ? conflicts()
            .map((a) => card(a))
            .join("")
        : blank(
            "No potential conflicts",
            "Check for missing or unlinked records.",
            btn("go:claims", "Check statements"),
          )) +
      rules(),
  ];
}
function conclusionText() {
  const result=c.conclusion;
  if (!result) return "";
  return `<section class="panel pad"><div class="cap">Investigator conclusion</div><h2>${h(result.outcome)}</h2><p style="white-space:pre-wrap;overflow-wrap:anywhere">${h(result.note)}</p><small>${h(result.reviewer)} · ${caseTime(result.created)}</small></section>`;
}
function reviews() {
  const all=claims();
  const count=all.filter(a => a.review).length;
  const failed=files().some(f => f.verified === false);
  const hint=c.conclusion ? "Finalized" : !all.length ? "Add a statement to begin the review." :
    failed ? "Resolve failed evidence checks before finalizing." :
    c.stage==="followup" ? "Resolve follow-ups before finalizing." :
    c.stage==="ready" ? "All statements reviewed" : count+" of "+all.length+" reviewed";
  const action = c.archived ? "" : c.conclusion ? btn("reopen","Reopen case","pen-line") :
    !all.length ? newClaim() : c.stage==="ready" && !failed ? btn("finalize","Finalize case","circle-check","primary") :
    failed ? btn("go:vault","Check evidence","files") : "";
  return [
    "Review case",
    hint,
    action,
    conclusionText() + '<section class="panel">' +
      table(
        "Statement|Assessment|Review|Reviewer|",
        claims().map((a) =>
          tr(
            "detail:" + a.id,
            sub(ref(a), a.body),
            badge(a.status),
            a.review ? sub(a.review.decision, a.review.note || "") : "Pending",
            h(a.review?.reviewer || "—"),
            btn("detail:" + a.id, c.conclusion || c.archived ? "View" : a.review ? "Edit review" : "Review", "arrow-right", "text"),
          ),
        ),
      ) +
      "</section>",
  ];
}
function reportText() {
  return `<div class="panel pad"><div class="cap">SatyaKhoj · Case report ${c.sample ? "· Fictional case" : ""}</div><h1>${h(c.title)}</h1><p>${code(c)} · ${h(c.reference)} · ${dt(c.incident)} · ${timezone(c.zone)}</p><p>Subject — ${h(c.subject)} &nbsp; Officer — ${h(c.officer)}</p><p>${claims().length} statements · ${files().length} active files · ${conflicts().length} potential conflicts</p><small>Revision ${c.revision} · Generated ${caseTime(new Date().toISOString())}</small></div>
   ${conclusionText() || "<p>Case status · " + caseBadge(c) + "</p>"}${fileWarnings()}${claims()
     .map((a) => card(a, true))
     .join("")}${printLeads()}<h2>Evidence register</h2>
 ${files()
   .map(
     (f) =>
       '<div class="panel pad">' +
       sub(
         f.name,
         f.device +
           " · " +
           (f.linked ? "Linked" : "Unlinked") +
           " · " +
           f.correction +
           " s correction · " +
           JSON.parse(f.skipped)[0] +
           " skipped",
       ) +
       verification(f) +
       "<code>SHA-256 " +
       h(f.sha) +
       "</code></div>",
   )
   .join("")}
 ${c.wifiSummary ? '<h2>Wi-Fi &amp; DHCP summary</h2><div class="panel pad"><p>' +
   h(c.wifiSummary.totalRecords + " records · " + c.wifiSummary.uniqueDevices + " unique MACs · " +
     c.wifiSummary.sharedPublicIps.length + " shared public IP(s) (NAT) · " +
     c.wifiSummary.reassignedIps.length + " reassigned private IP(s) · " +
     c.wifiSummary.randomizedMacs.length + " randomised MAC(s) · " +
     c.wifiSummary.overlappingLeases.length + " overlapping lease(s)") +
   '</p><small>An IP or MAC address does not identify a person. Verify NAT sharing, DHCP reassignment and clock skew.</small></div>' : ""}
 <p>Verify device use, place names and clock corrections. Missing records cannot confirm a statement. A SHA-256 hash verifies byte integrity only — it does not independently prove authenticity or lawful acquisition.</p>`;
}
function report() {
  return [
    "Case report",
    "Report preview · PDF or JSON",
    btn("export", "Case JSON", "download") +
      btn("print", "Print / Save PDF", "printer", "primary"),
    '<div class="brief">' + reportText() + "</div>",
  ];
}
