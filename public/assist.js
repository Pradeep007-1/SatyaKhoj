let cachedLeads, extractTimer, searchTimer;
function currentLeads() {
  return cachedLeads?.caseId === c.id && cachedLeads.revision === c.revision
    ? cachedLeads
    : null;
}
function leadNotes(e) {
  return (currentLeads()?.items || [])
    .filter((l) => l.event === e.id)
    .map(
      (l) =>
        `<div class="noticeBlock pad"><strong>Text match · ${ref(claim(l.claim))} · ${h(l.label)}</strong><p>${h(l.reason)}</p><small>“${h(claim(l.claim).body)}”</small></div>`,
    )
    .join("");
}
function leadBody(data, print = false) {
  return (
    data.items
      .map((l) => {
        const e = eventAt(l.event),
          a = claim(l.claim),
          source = file(e.fid).name + " · " + e.ref;
        return `<div class="lead"><div class="row"><code>${ref(a)}</code><strong>${h(l.label)}</strong>${flex}<small>${h(stamp(e.stamp))}</small></div>
 <p>${h(e.detail)}</p><small>Compared with “${h(a.body)}”</small><p>${h(l.reason)}</p>
 ${print ? h(source) : btn("event:" + e.id, h(source), "file-search", "text")}</div>`;
      })
      .join("") +
    '<small class="method">Automated matches don’t change the assessment. Verify the speaker and context.' +
    (data.limited
      ? " Limited to the first 30 claims."
      : "") +
    "</small>"
  );
}
function printLeads() {
  const d = currentLeads();
  return d?.items.length
    ? '<section class="panel"><div class="bar"><h2>Text matches</h2></div>' +
        leadBody(d, true) +
        "</section>"
    : "";
}
async function reportAnalysis() {
  const target = c;
  if (!currentLeads()) {
    try {
      const d = await api("/" + target.id + "/signals");
      if (target === c && c.revision === d.revision)
        cachedLeads = { ...d, caseId: c.id };
    } catch {
      toast("Text matches unavailable.");
    }
  }
  if (view === "report" && target === c && $(".brief"))
    $(".brief").innerHTML = reportText();
}
async function refreshLeads() {
  const root = $("#assist"),
    target = c;
  if (
    !claims().length ||
    !c.events.some(
      (e) => e.linked && /^(message|email|receipt|record)$/i.test(e.type),
    )
  )
    return;
  root.innerHTML =
    '<small class="method">Checking records…</small>';
  try {
    const d = currentLeads() || (await api("/" + target.id + "/signals"));
    if (target !== c || c.revision !== d.revision) {
      root.textContent = "Case updated. Reload to refresh.";
      return;
    }
    cachedLeads = { ...d, caseId: c.id };
    if (!root.isConnected) return;
    const n = d.items.length;
    root.innerHTML = `<details class="panel leads" ${view === "analysis" ? "open" : ""}><summary>${icon("scan-line", 18)}<strong>Text matches</strong><span>${n ? n + " to review" : "None found"}</span>${flex}${icon("chevron-down")}</summary>${leadBody(d)}</details>`;
  } catch {
    root.innerHTML =
      '<small class="method">Text matching unavailable.</small>';
  }
}
function relatedSearch(input) {
  const root = $("#related"),
    query = input.value.trim();
  clearTimeout(searchTimer);
  root.innerHTML = "";
  if (query.length < 3 || !/\p{L}/u.test(query) || !c.events.length) return;
  root.innerHTML = "<small>Searching…</small>";
  searchTimer = setTimeout(async () => {
    const data = new FormData();
    data.set("query", query);
    try {
      const res = await api("/" + c.id + "/search", data);
      if (!root.isConnected || input.value.trim() !== query) return;
      if (res.revision !== c.revision) {
        root.textContent = "Case changed. Reload to search.";
        return;
      }
      const items = res.ids
        .map(eventAt)
        .filter(
          (e) =>
            e &&
            !(time(e.stamp) + " · " + e.detail + " " + e.location)
              .toLowerCase()
              .includes(query.toLowerCase()),
        );
      root.innerHTML =
        '<div class="cap">Related by meaning' +
        (res.limited ? " · First 1,000 events" : "") +
        "</div>" +
        (items
          .map((e) =>
            btn(
              "event:" + e.id,
              h(time(e.stamp) + " · " + e.detail + " " + e.location),
              kindIcon(e),
              "match",
            ),
          )
          .join("") || "<small>No additional matches.</small>");
    } catch {
      root.textContent = "Semantic search unavailable.";
    }
  }, 350);
}
function autoForm() {
  show(
    "Record statement",
    `<small>Paste a statement or upload a TXT file.</small>
 <input type="file" id="txt" accept=".txt">${area("Original statement", "body")}
 <div class="row">${btn("suggest", "Extract claims", "scan-line")}<small id="hint" role="status"></small></div>
 <div id="drafts"></div>${field("Source reference (optional)", "ref", "", "text", "")}`,
    "batch",
    "Confirm claims",
    "",
    "claims",
  );
  const el = $("dialog form").elements;
  el.body.placeholder =
    "I was at home from 8 PM to 10 PM. I did not make any calls during that time.";
  const wait = () => {
    clearTimeout(extractTimer);
    $("[data-do=suggest]").style.display = "";
    $("#drafts").innerHTML = "";
    $(".error").textContent = "";
    $("form [type=submit]").disabled = true;
    $("#hint").textContent = "";
    if (el.body.value.trim())
      extractTimer = setTimeout(() => {
        if (el.body.isConnected && modal.open) runExtraction();
      }, 750);
  };
  el.body.oninput = wait;
  wait();
  $("#txt").onchange = async (ev) => {
    const f = ev.target.files[0];
    if (!f) return;
    if (f.size > 8000)
      return ($(".error").textContent = "Use up to 2,000 characters.");
    const text = await f.text();
    if (text.length > 2000)
      return ($(".error").textContent = "Use up to 2,000 characters.");
    el.body.value = text;
    el.ref.value = f.name;
    wait();
  };
}
async function runExtraction() {
  clearTimeout(extractTimer);
  const form = $("dialog form"),
    txt = form.elements.body.value,
    root = $("#drafts"),
    hint = $("#hint"),
    data = new FormData();
  if (!txt.trim()) {
    hint.textContent = "Enter a statement first.";
    return;
  }
  const submit = $("form [type=submit]"),
    trigger = $("[data-do=suggest]");
  if (root.children.length) return;
  data.set("text", txt);
  hint.textContent = "Extracting claims…";
  trigger.disabled = true;
  let items;
  try {
    items = await api("/" + c.id + "/extract", data);
  } catch (err) {
    hint.textContent = err.message;
    return;
  } finally {
    trigger.disabled = false;
  }
  if (!root.isConnected || txt !== form.elements.body.value) return;
  trigger.style.display = "none";
  hint.textContent =
    items.length +
    " claim" +
    (items.length === 1 ? "" : "s") +
    " · Check details";
  root.innerHTML = items
    .map(
      (a, i) => `<section class="draft">
 <div class="row"><strong>Claim ${i + 1}</strong>${flex}${items.length > 1 ? '<label class="omit"><input type="checkbox"> Skip</label>' : ""}</div>
 <blockquote>${h(a.body)}</blockquote>${a.note ? "<small>" + h(a.note) + "</small>" : ""}
 <fieldset>${select("Claim type", "kind", { "": "Choose type", "At location": "At location", "Outgoing call": "Made an outgoing call", "No outgoing calls": "No outgoing calls" }, a.kind)}
 ${field("Claimed location", "place", a.place)}
 <div class="dates">${field("Start · " + timezone(c.zone), "start", a.start, "datetime-local")}${field("End (exclusive)", "end", a.end, "datetime-local")}</div></fieldset></section>`,
    )
    .join("");
  root.querySelectorAll(".draft").forEach((row, i) => {
    row.original = items[i].body;
    const kind = row.querySelector("select"),
      place = row.querySelector("[name=place]"),
      skip = row.querySelector("[type=checkbox]");
    kind.onchange = () => {
      place.parentElement.hidden = place.disabled =
        kind.value !== "At location";
    };
    kind.onchange();
    if (skip)
      skip.onchange = () => {
        row.querySelector("fieldset").disabled = skip.checked;
      };
  });
  submit.disabled = false;
}
async function saveClaims(form) {
  const rows = [...form.querySelectorAll(".draft")].filter(
    (row) => !row.querySelector("fieldset").disabled,
  );
  if (!rows.length) {
    $(".error").textContent = "Select at least one claim.";
    return;
  }
  const data = new FormData();
  data.set("ref", form.elements.ref.value);
  data.set("count", rows.length);
  rows.forEach((row, i) => {
    data.set(i + "_body", row.original);
    for (const field of row.querySelectorAll("[name]"))
      data.set(i + "_" + field.name, field.value);
  });
  await mutate("batch", data, "claims");
}
