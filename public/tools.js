// The reference pin is deliberately separate from the timeline and never saved.
async function findPlace(m, fix) {
  show(
    "Find a place",
    '<input type="search" id="placeName" placeholder="City, town or village" aria-label="Place name" autofocus><label>State or union territory<select id="placeRegion"><option value="">All India</option></select></label><div id="placeResults"></div>',
  );
  const box = $("#placeName"),
    region = $("#placeRegion"),
    out = $("#placeResults");
  let cursor = 0,
    wait;
  async function lookup() {
    const current = ++cursor;
    const query = box.value.trim();
    try {
      const res = await fetch(
        "/api/places?" +
          new URLSearchParams({ q: query, region: region.value }),
      );
      if (!res.ok) throw Error();
      const { regions, results } = await res.json();
      if (!out.isConnected || current !== cursor) return;
      if (region.length === 1)
        for (const [key, name] of Object.entries(regions).sort((a, b) =>
          a[1].localeCompare(b[1]),
        ))
          region.add(new Option(name, key));
      out.innerHTML =
        query.length < 2
          ? "<small>Search the offline place index.</small>"
          : results.length
            ? ""
            : "<small>No indexed match. Try a different spelling.</small>";
      for (const item of results) {
        const pos = L.latLng(item.lat, item.lon);
        const distance = pos.distanceTo([fix.lat, fix.lon]) / 1000;
        const b = document.createElement("button");
        b.type = "button";
        b.className = "match";
        b.innerHTML =
          icon("map-pin") +
          "<span>" +
          h(item.name) +
          "<small>" +
          h(item.region) +
          " · " +
          item.lat.toFixed(4) +
          ", " +
          item.lon.toFixed(4) +
          "</small></span>" +
          flex +
          "<small>" +
          distance.toFixed(1) +
          " km</small>";
        b.onclick = () => {
          if (m !== liveMap) return;
          modal.close();
          if (m.reference) m.reference.remove();
          m.reference = L.layerGroup().addTo(m);
          L.circleMarker(pos, {
            radius: 7,
            color: "#fff",
            fillColor: "#694a97",
            weight: 2,
            fillOpacity: 1,
            pane: "trace",
          }).addTo(m.reference);
          const content = document.createElement("div");
          content.textContent = item.name + ", " + item.region;
          const note = document.createElement("small");
          note.textContent =
            distance.toFixed(2) +
            " km from selected " +
            (fix.demoPin ? "illustrative pin" : "record") +
            " · Reference only";
          content.append(note);
          m.fitBounds([pos, [fix.lat, fix.lon]], {
            maxZoom: 12,
            padding: [65, 80],
          });
          L.popup({ maxWidth: 220 })
            .setLatLng(pos)
            .setContent(content)
            .openOn(m);
        };
        out.append(b);
      }
    } catch {
      if (current === cursor) out.textContent = "Local lookup unavailable.";
    }
  }
  box.oninput = () => {
    cursor++;
    clearTimeout(wait);
    wait = setTimeout(lookup, 200);
  };
  region.onchange = lookup;
  lookup();
}
function verification(f) {
  if (f.verified === undefined) return "";
  return (
    '<small class="' +
    (f.verified ? "verified" : "alert") +
    '">' +
    (f.verified ? "Hash matched" : "Hash mismatch") +
    " · " +
    caseTime(f.checked) +
    "</small>"
  );
}
function checkFiles() {
  const active = files(),
    pending = active.filter((f) => !f.linked).length,
    missing = active.reduce((n, f) => n + JSON.parse(f.skipped)[0], 0);
  show(
    "Verify originals",
    "<p>Compare " +
      active.length +
      " active files with their original SHA-256 hashes.</p><p>" +
      pending +
      " unlinked files · " +
      missing +
      " skipped records</p><small>The result is saved in History.</small>",
    "verifyAll",
    "Verify files",
    "",
    "vault",
  );
}
function fileWarnings() {
  const failures = files().filter((f) => f.verified === false);
  return failures.length
    ? '<div class="notice alert" role="alert">Hash mismatch · Excluded from assessments: ' +
        h(failures.map((f) => f.name).join(", ")) +
        "</div>"
    : "";
}
function mapFilters(list) {
  const ids = [...new Set(list.map((e) => e.fid))];
  const dates = [...new Set(list.map((e) => e.stamp.slice(0, 10)))];
  if (ids.length < 2 && dates.length < 2) return "";
  const picker = (id, title, arr, value, label) =>
    '<select aria-label="' +
    title +
    '" id="' +
    id +
    '"><option value="">' +
    title +
    "</option>" +
    arr
      .map(
        (x) =>
          '<option value="' +
          x +
          '" ' +
          (x == value ? "selected" : "") +
          ">" +
          h(label(x)) +
          "</option>",
      )
      .join("") +
    "</select>";
  return (
    '<div class="mapFilters">' +
    (ids.length > 1
      ? picker("fixFile", "All files", ids, fixFile, (i) => file(i).name)
      : "") +
    (dates.length > 1 ? picker("fixDay", "All dates", dates, fixDay, dt) : "") +
    "</div>"
  );
}
let fixFile = "",
  fixDay = "";
function filteredPoints() {
  return points().filter(
    (e) =>
      (!fixFile || e.fid == fixFile) && (!fixDay || e.stamp.startsWith(fixDay)),
  );
}
function bindFilters() {
  for (const id of ["fixFile", "fixDay"]) {
    const el = document.getElementById(id);
    if (!el) continue;
    el.onchange = () => {
      if (id === "fixFile") fixFile = el.value;
      else fixDay = el.value;
      if (!filteredPoints().length) {
        if (id === "fixFile") fixDay = "";
        else fixFile = "";
        toast("Other filter cleared. No matching readings.");
      }
      viewport = null;
      selected = filteredPoints()[0]?.id;
      draw();
    };
  }
}
