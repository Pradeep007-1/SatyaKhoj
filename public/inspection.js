function previewClock(f) {
  const el = $("[name=correction]");
  el.oninput = () => {
    const delta = Number(el.value);
    if (!Number.isInteger(delta) || Math.abs(delta) > 86400) {
      $("#impact").innerHTML = "";
      return;
    }
    const items = c.events.filter((e) => e.fid === f.id);
    let changes = [];
    for (const e of items) {
      const stamp = new Date(Date.parse(e.time + "Z") + delta * 1000)
        .toISOString()
        .slice(0, 19);
      for (const a of claims()) {
        const was = a.start <= e.stamp && e.stamp < a.end,
          inside = a.start <= stamp && stamp < a.end;
        if (was !== inside)
          changes.push([ref(a), e.ref, inside ? "Enters" : "Leaves", stamp]);
      }
    }
    $("#impact").innerHTML =
      `<div class="pad noticeBlock"><strong>Window preview · ${changes.length} changes</strong><small>${f.archived ? "Restore this file to compare its records." : "Assessments update when saved."}</small>
 ${changes
   .slice(0, 6)
   .map(
     ([s, r, v, t]) =>
       "<p>" + h(r) + " · " + v + " " + s + " at " + stamp(t) + "</p>",
   )
   .join("")}${changes.length > 6 ? "…" : ""}</div>`;
  };
  el.oninput();
}
function plotEvents(list) {
  const root = $("#plot");
  root.hidden = !list.length;
  if (!list.length) return;
  let start = Date.parse(list[0].stamp + "Z"),
    end = Date.parse(list.at(-1).stamp + "Z");
  if (start === end) {
    start -= 60000;
    end += 60000;
  }
  let range = end - start,
    lanes = new Map();
  for (const e of list) {
    const name = eventCategory(e),
      percent = ((Date.parse(e.stamp + "Z") - start) * 100) / range;
    if (!lanes.has(name)) lanes.set(name, new Map());
    const points = lanes.get(name),
      slot = Math.round(percent * 2);
    if (!points.has(slot) || result(e, claimFilter) === "conflict")
      points.set(slot, { e, percent });
  }
  let ticks = Array.from({ length: 6 }, (_, i) => {
    const date = new Date(start + (i * range) / 5).toISOString();
    return (
      '<code style="left:' +
      i * 20 +
      '%">' +
      (range >= 86400000 ? date.slice(5, 10) + " " : "") +
      time(date, false) +
      "</code>"
    );
  }).join("");
  let rows = [...lanes]
    .map(
      ([name, pts]) =>
        `<div class="lane"><div>${icon(kindIcon({ type: name }), 15)}${h(name)}</div><div class="ruler">${[...pts.values()].map(({ e, percent }) => `<button class="tick ${result(e, claimFilter)}" data-do="event:${e.id}" style="left:${percent}%" title="${h(time(e.stamp) + " · " + eventDescription(e))}"></button>`).join("")}</div></div>`,
    )
    .join("");
  root.innerHTML = `<div class="bar"><h2>Activity by source</h2>${flex}<small>Points may overlap</small></div><div class="scroll"><div class="plot"><div class="lane"><small>${dt(list[0].stamp)}</small><div class="axis">${ticks}</div></div>${rows}</div></div>`;
}
