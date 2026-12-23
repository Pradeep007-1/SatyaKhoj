"use strict";
const $ = (s) => document.querySelector(s),
  main = $("main"),
  modal = $("dialog");
const h = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (x) => "&#" + x.charCodeAt(0) + ";");
const icon = (s, size = 17) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${shapes[s] || shapes.info}</svg>`;
const btn = (act, text = "", ico = "", cl = "", title = "") =>
  `<button type="button" data-do="${act}" class="${cl}" ${title ? 'title="' + h(title) + '" aria-label="' + h(title) + '"' : ""}>${ico ? icon(ico) : ""}${text}</button>`;
const flex = '<span class="flex"></span>',
  pad = (n) => String(n).padStart(2, "0");
const dt = (d) =>
  new Date(d.slice(0, 10) + "T00:00Z").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
const code = (x) =>
  "SK-" + x.incident.slice(0, 4) + "-" + String(x.id).padStart(3, "0");
const ref = (a) => "S-" + pad(a.id),
  timezone = (z) =>
    z === 330
      ? "IST"
      : z === 0
        ? "UTC"
        : "UTC" +
          (z < 0 ? "−" : "+") +
          pad(Math.floor(Math.abs(z) / 60)) +
          ":" +
          pad(Math.abs(z) % 60);
const time = (d, seconds = true) => {
    const hour = Number(d.slice(11, 13));
    const minutes = d.slice(13, seconds ? 19 : 16);
    return (hour % 12 || 12) + minutes + (hour < 12 ? " AM" : " PM");
  },

  stamp = (d) => dt(d) + " · " + time(d);
const period = (a) =>
  dt(a.start) +
  " · " +
  time(a.start, false) +
  " – " +
  (a.end.slice(0, 10) !== a.start.slice(0, 10) ? dt(a.end) + " · " : "") +
  time(a.end, false);
const item = (ico, v) => `<span class="inline">${icon(ico, 15)}${h(v)}</span>`;
const statuses = {
  support: ["Supported", "circle-check"],
  conflict: ["Potential conflict", "triangle-alert"],
  unknown: ["Insufficient evidence", "circle-minus"],
  context: ["Context only", "info"],
  outside: ["Outside window", "clock-3"],
  unlinked: ["Unlinked", "link-2"],
  open: ["In review", "circle-dot"],
  newCase: ["New", "folder-open"],
  followup: ["Follow up", "clock"],
  ready: ["Ready to finalize", "circle-check"],
  final: ["Finalized", "circle-check"],
  archived: ["Archived", "archive"],
};
function caseBadge(x) {
  return badge(x.archived ? "archived" : x.stage || "open");
}
function badge(k) {
  return `<span class="badge ${k}">${icon(statuses[k][1], 14)}${statuses[k][0]}</span>`;
}
function eventCategory(e) {
  return /^(?:(?:incoming|outgoing|missed|received|dialled|dialed) )?call$/i.test(e.type)
    ? "Call history" : e.type;
}
function eventDescription(e) {
  return eventCategory(e) === e.type ? e.detail : [e.type, e.detail].filter(Boolean).join(" · ");
}
const kindIcon = (e) =>
  ({
    gps: "map-pin",
    location: "locate-fixed",
    "wi-fi": "wifi",
    wifi: "wifi",
    message: "messages-square",
    email: "mail",
    receipt: "receipt",
    photo: "camera",
  })[e.type.toLowerCase()] || (/call/i.test(e.type) ? "phone" : "file-text");
const pages = {
  register: ["Case register", "folder-open"],
  overview: ["Case overview", "layout-dashboard"],
  claims: ["Statements", "quote"],
  vault: ["Evidence vault", "hard-drive"],
  cdr: ["CDR analysis", "phone"],
  wifi: ["Wi-Fi / DHCP", "wifi"],
  timeline: ["Timeline", "chart-gantt"],
  analysis: ["Contradictions", "triangle-alert"],
  graph: ["Evidence graph", "network"],
  assistant: ["Case assistant", "messages-square"],
  reviews: ["Review case", "clipboard-check"],
  report: ["Case report", "file-text"],
  audit: ["History", "history"],
};
let c,
  cases,
  view = "overview",
  selected,
  zoom = 1,
  noticeTimer,
  claimFilter = "",
  q = "",
  label = "",
  day = "",
  source = "",
  pageNo = 0,
  busy = false;
const claims = () => c.claims.filter((a) => !a.archived),
  files = () => c.files.filter((f) => !f.archived),
  conflicts = () => claims().filter((a) => a.conflicts);
const file = (id) => c.files.find((f) => f.id === +id),
  eventAt = (id) => c.events.find((e) => e.id === +id),
  claim = (id) => c.claims.find((a) => a.id === +id);
const links = (a) =>
  c.events.filter((e) => ["conflict", "support"].includes(e.results[a.id]));
function result(e, aid = "") {
  let r = Object.values(e.results);
  return aid
    ? e.results[aid]
    : ["conflict", "support", "unlinked", "context", "outside"].find((x) =>
        r.includes(x),
      ) || "unknown";
}
function toast(text) {
  $("#toast").textContent = text;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => ($("#toast").textContent = ""), 4200);
}
async function api(path, body) {
  const res = await fetch(
    "/api/cases" + path,
    body ? { method: "POST", headers: { "X-SatyaKhoj": "1" }, body } : {},
  );
  if(res.status===401){returnToLogin();throw Error("Sign in again.")}
  let data = await res.json().catch(() => null);
  if (!res.ok || !data)
    throw Error(
      data?.error ||
        (res.status === 413
          ? "Keep uploads under 12 MB."
          : "Request failed. Check the server."),
    );
  return data;
}
const isDeleted = x => x.archived === 2;
async function load(id) {
  cases = await api("");
  const available = cases.filter(x => !isDeleted(x));
  const next = available.find(x => x.id == id) || available.find(x => !x.archived) || available[0];
  c = next ? await api("/" + next.id) : null;
  if (c) localStorage.satyaKhojCase = c.id;
  else localStorage.removeItem("satyaKhojCase");
  selected = null;
  go(c ? "overview" : "register");
}
function go(next, focusFile = "") {
  fixFile = focusFile;
  fixDay = "";
  if (viewport?.cid !== c?.id) viewport = null;
  if (streetCase !== c?.id) streetCase = null;
  modal.close();
  view = next;
  claimFilter = q = label = day = source = "";
  pageNo = 0;
  zoom = 1;
  render();
  window.scrollTo(0, 0);
}
const brandMarkup = `<div class="brand"><img src="/public/mark.svg" alt="" width="42" height="42"><span><span class="saffron">Sat</span>ya<span class="green">Khoj</span></span></div>`;

function render() {
  disposeMap();
  if (!c) {
    $("aside").innerHTML = `${brandMarkup}<nav>${btn("go:register","Case register","folder-open","active")}</nav>`;
    $("header").innerHTML = btn("menu","","panel-left","flat","Toggle sidebar") + flex +
      (sessionEnd ? btn("signout","Sign out","lock-keyhole") : "");
    main.innerHTML = blank("No cases", "Create a case or restore one below.", btn("new","New case","plus","primary")) + deletedCases();
    document.title = "Case register · SatyaKhoj";
    return;
  }
  const link = (k) =>
    btn(
      "go:" + k,
      pages[k][0] +
        (k === "analysis" && conflicts().length
          ? "<b>" + conflicts().length + "</b>"
          : ""),
      pages[k][1],
      view === k ? "active" : "",
    );
  $("aside").innerHTML =
    `${brandMarkup}
 <nav>${link("register")}<hr><div class="caption">Active case</div>
 ${btn("switch", "<span><strong>" + code(c) + "</strong><small>" + h(c.title) + "</small></span>" + icon("chevrons-up-down"), "", "switch")}
 ${["overview", "claims", "vault", "timeline", "cdr", "wifi", "analysis", "graph", "assistant"].map(link).join("")}
 <div class="caption section">Verification</div>${["reviews", "report", "audit"].map(link).join("")}</nav>
 <div class="bottom">${btn("help", "Help", "circle-help")}${sessionEnd ? btn("signout","Sign out","lock-keyhole") : ""}</div>`;
  $("header").innerHTML =
    `${btn("menu", "", "panel-left", "flat", "Toggle sidebar")}<div class="crumb">${btn("go:register", "Cases", "", "flat")}${icon("chevron-right", 14)}${view !== "register" ? btn("go:overview", code(c), "", "flat") + icon("chevron-right", 14) : ""}</div><strong>${pages[view][0]}</strong>${flex}
 ${btn("search", "<span>Search cases</span><kbd>Ctrl K</kbd>", "search", "search", "Search cases and evidence")}
 <button type="button" class="person accountBtn" data-do="account" title="${h(signedIn)}" aria-label="Investigator profile"><b>${h(
   signedIn
     .split(/\s+/)
     .slice(0, 2)
     .map((v) => v[0])
     .join("")
     .toUpperCase(),
 )}</b><div>${h(signedIn)}<small>Investigator</small></div></button>`;
  const [title, sub, actions, html] = {
    overview,
    register,
    claims: statements,
    vault,
    timeline,
    cdr: cdrView, wifi: wifiView, analysis, graph: graphView, assistant: askView,
    reviews,
    report,
    audit,
  }[view]();
  main.innerHTML = `<div class="heading"><div><div class="title"><h1>${h(title)}</h1>${view === "overview" ? caseBadge(c) : ""}</div><div class="sub">${sub}</div></div><div class="row">${actions}</div></div>${c.archived && view !== "register" ? '<div class="notice">Archived case · Read only ' + btn("archive", "Restore case", "archive-restore") + "</div>" : ""}${view === "register" ? "" : fileWarnings()}${html}`;
  if (view === "overview") draw();
  if(view==="cdr") bindCDR();
  if(view==="wifi") bindWifi();
  if(view==="graph") bindGraph();
  if(view==="assistant") bindAsk();
  if ($("#assist")) refreshLeads();
  if (view === "report") reportAnalysis();
  if (["timeline", "register", "audit"].includes(view)) filterRows();
  document.title = pages[view][0] + " · SatyaKhoj";
}
const newClaim = () =>
  c.archived || c.conclusion ? "" : btn("claim", "Record statement", "plus", "primary");
const upload = () =>
  c.archived || c.conclusion ? "" : btn("upload", "Add evidence", "upload", "primary");
const blank = (title, sub, action = "") =>
  `<div class="blank">${icon("folder-open", 30)}<h3>${title}</h3><p>${sub}</p>${action}</div>`;
function overview() {
  const metrics = [
    ["claims", "Statements", claims().length, "quote"],
    ["vault", "Evidence files", files().length, "files"],
    ["timeline", "Timeline events", c.events.length, "chart-gantt"],
    ["analysis", "Potential conflicts", conflicts().length, "triangle-alert"],
  ];
  return [
    c.title,
    item("user-round", "Case subject: " + c.subject) +
      item("calendar-days", dt(c.incident)) +
      item("clock-3", timezone(c.zone)),
    (c.archived ? "" : c.conclusion ? btn("go:reviews","Review case","circle-check") : btn("edit", "Edit case", "pen-line")) +
    btn("go:report", "View report", "file-text") + upload(),
    `${conclusionText()}<section class="metrics">${metrics.map(([k, t, n, i]) => btn("go:" + k, `<span>${t}</span><b>${n}</b>`, i, k === "analysis" && n ? "warn" : "")).join("")}</section>
 <div id="recon"></div><div id="assist"></div>
 <section class="panel"><div class="bar"><h2>Statement assessment</h2>${flex}${btn("go:claims", "All statements " + icon("arrow-right", 15), "", "text")}</div>${claims().length ? statementTable(claims().slice(0, 5)) : blank("No statements yet", "Add a statement to start comparing records.", newClaim())}</section>`,
  ];
}
function draw() {
  let list = filteredPoints(),
    map = !!list.length;
  if (!map) list = c.events;
  const root = $("#recon");
  if (!list.length) {
    root.innerHTML =
      '<section class="panel">' +
      blank("No events yet", "Add evidence with timestamps.", upload()) +
      "</section>";
    return;
  }
  const e =
    list.find((x) => x.id === selected) ||
    list.find((x) => c.sample && x.location === "Harbour Road") ||
    list.find((x) => result(x) === "conflict") ||
    list[0];
  selected = e.id;
  const i = list.indexOf(e),
    a = mapComparisons(e).find(x=>e.results[x.id]===result(e)) || mapComparisons(e)[0] || claims().find((a) => e.results[a.id] === result(e)),
    f = file(e.fid);
  const place = e.location || e.mapPlace?.name || (map ? e.lat + ", " + e.lon : e.type);
  const tick = (t) =>
    list[0].stamp.slice(0, 10) === list.at(-1).stamp.slice(0, 10)
      ? time(t, t.slice(17, 19) !== "00")
      : dt(t).slice(0, -5) + " " + time(t, false);
  const mapView = '<div class="map" id="geo"></div>';
  root.innerHTML = `<section class="panel split"><div class="track"><div class="bar"><h2>${map ? "Location history" : "Event playback"}</h2>${flex}<small>${i + 1} of ${list.length} ${map ? (list.length===1 ? "pin":"pins") : "events"}</small>${btn("go:timeline", "", "arrow-up-right", "flat", "Open timeline")}</div>
 ${map ? mapFilters(points()) : ""}${map ? mapView : '<div class="map grid noMap">' + icon(kindIcon(e), 32) + "<h2>" + h(e.detail) + "</h2>" + stamp(e.stamp) + "<small>${h(e.mapIssue || 'No mapped place or coordinates.')}</small></div>"}
 <div class="player">${btn("step:-1", "", "chevron-left", "flat", "Previous record")}${btn("step:1", "", "chevron-right", "flat", "Next record")}
 <div class="scrub"><input type="range" min="0" max="${list.length - 1}" value="${i}" aria-label="Record position" aria-valuetext="${stamp(e.stamp)}" style="--pct:${(100 * i) / Math.max(list.length - 1, 1)}%"><div><span>${tick(list[0].stamp)}</span><span>${tick(list.at(-1).stamp)}</span></div></div></div></div>
 <div class="inspector"><div class="row">${badge(e.failed || e.inconsistent ? "unknown" : !e.linked ? "unlinked" : result(e))}${flex}<code>${a ? ref(a) : "E-" + pad(e.id)}</code></div>
 <div class="pair"><div class="cap">Statement</div><p>${a ? "“" + h(a.body) + "”" : "No active claim for this event."}</p></div>
 <div class="pair"><div class="cap">${e.mapPlace ? pinType(e)+" · place centre" : "Recorded evidence"}</div><strong>${h(e.mentioned ? "Mentions " + place : place)}</strong><small>${h(e.type)} · ${stamp(e.stamp)} · ${h(e.source && e.source !== e.type ? e.source : f.device)}</small>${mapComparisons(e).map(x=>"<small class=separation>"+h(ref(x)+" · "+separation(e,x)+" · straight line")+"</small>").join("")}${e.locality ? "<small>Near " + h(e.locality) + ", " + h(e.region) + "</small>" : ""}${btn("event:" + e.id, h(f.name) + " · " + h(e.ref), "file-search", "text")}</div>
 ${btn("event:" + e.id, "Inspect record " + icon("arrow-right", 16), "", "wide")}</div></section>`;
  disposeMap();
  if (map) {
    showMap(list, e);
    bindFilters();
  }
  const range = $(".scrub input");
  range.oninput = () => {
    selected = list[+range.value].id;
    range.style.setProperty(
      "--pct",
      (100 * +range.value) / Math.max(1, list.length - 1) + "%",
    );
  };
  range.onchange = () => {
    draw();
    $(".scrub input").focus();
  };
}
function step(dir) {
  let arr = filteredPoints();
  if (!arr.length) arr = c.events;
  let idx = arr.findIndex((x) => x.id === selected);
  selected = arr[(idx + dir + arr.length) % arr.length].id;
  draw();
}
