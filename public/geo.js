// Local vector map. Street tiles are opt-in and scoped to one case.
let liveMap, basePromise, streetCase, viewport;
const demoPins = {
  "Lakeview Apartments": [19.1204, 72.9051],
  "Civic Square": [19.088, 72.853],
  "Harbour Road": [18.975, 72.847],
  "East Wharf": [19.023, 72.971],
  "Central Market": [19.073, 72.989],
};
function points() {
  const actual = c.events.map(e=> e.mapPlace ? {...e,lat:e.mapPlace.lat,lon:e.mapPlace.lon} : e).filter(
    (e) => Number.isFinite(e.lat) && Number.isFinite(e.lon),
  );
  if (actual.length) return actual;
  if (!c.sample) return [];
  return c.events
    .filter((e) => e.fid === 1 && Object.hasOwn(demoPins, e.location))
    .map((e) => ({
      ...e,
      lat: demoPins[e.location][0],
      lon: demoPins[e.location][1],
      demoPin: true,
    }));
}
function caseTime(value) {
  return stamp(new Date(Date.parse(value) + c.zone * 60000).toISOString());
}
function dateSpan(b) {
  return (
    dt(b.start) +
    (b.start.slice(0, 10) === b.end.slice(0, 10) ? "" : " – " + dt(b.end))
  );
}
function mapComparisons(e){
  return claims().filter(a=>a.mapPlace && e.mapKm?.[a.id]!=null)
}
function pinType(e){
  return e.demoPin?'Illustrative':e.mapPlace?(e.mapPlace.mention?'Text mention':'Approximate'):'Coordinates'
}
function separation(e,a){
  const km=e.mapKm[a.id]
  return (km===0?'Same map point':'≈ '+km.toLocaleString('en-IN')+' km')+' · '+a.mapPlace.name+' centre'
}
function sourceFacts(e) {
  const facts = [];
  if(e.inferredFrom)facts.push(e.type+' inferred from '+e.inferredFrom+'. Context only.')
  if(e.suggestedType)facts.push('Possible '+e.suggestedType+' based on wording. Check the original.')
  if(e.amount&&!e.ocr)facts.push('Amount · '+e.amount)
  if(e.mapIssue)facts.push(e.mapIssue)
  if(e.mapPlace)facts.push(pinType(e)+' · '+e.mapPlace.name+', '+e.mapPlace.region+' (place centre, no GPS)')
  for(const a of mapComparisons(e))facts.push(ref(a)+' · '+separation(e,a)+' · straight line')
  if (e.source) facts.push("Source · " + e.source);
  if (e.lat != null)
    facts.push(
      e.lat.toFixed(5) +
        ", " +
        e.lon.toFixed(5) +
        (e.accuracy != null ? " · ±" + e.accuracy + " m" : ""),
    );
  if (e.locality)
    facts.push(
      "Nearest indexed place · " +
        e.locality +
        ", " +
        e.region +
        " (" +
        e.localKm +
        " km)",
    );
  if (e.nearby && e.nearby !== e.locality)
    facts.push(e.nearKm + " km from " + e.nearby + " centre");
  if (e.entities?.place?.length)
    facts.push("Places mentioned · " + e.entities.place.join(", "));
  if (e.entities?.organization?.length)
    facts.push("Organisations · " + e.entities.organization.join(", "));
  if (e.entities?.person?.length)
    facts.push("Names · " + e.entities.person.join(", "));
  return facts.length ? "<p>" + facts.map(h).join("<br>") + "</p>" : "";
}
function inspectFile(f) {
  const [n, skipped] = JSON.parse(f.skipped),
    b = f.brief;
  const rows = c.events.filter((e) => e.fid === f.id);
  const undated = (c.undated || []).filter(e=>e.fid===f.id);
  const gps = points().find((e) => e.fid === f.id);
  const entries = [
    [
      "Source",
      [f.device !== f.name ? f.device : "", ...(b?.sources || [])]
        .filter(Boolean)
        .join(" · ") || f.name,
    ],
    ["Map", [b?.pins ? b.pins + " coordinate records" : "",rows.some(e=>e.mapPlace)? rows.filter(e=>e.mapPlace).length+" approximate":"",rows.some(e=>e.mapIssue)?"Some names unresolved":""].filter(Boolean).join(" · ")],
    ["Records", f.total + " · " + (f.detected?.join(", ") || b?.types.join(", ") || (f.archived ? "Archived" : "Undated"))],
    ["Date", b ? dateSpan(b) : ""],
    [
      "Time",
      b
        ? time(b.start) +
          (b.end !== b.start ? " – " + time(b.end) : "") +
          " · " +
          timezone(c.zone)
        : "",
    ],
    ["Places", b?.places.join(" → ")],
    ["Mentioned", b?.mentions.join(", ")],
    ["Clock", f.correction ? f.correction + " s correction" : ""],
    ["Skipped", n ? n + " · " + skipped.join(", ") : ""],
  ];
  const highlight =
    rows.find((e) => result(e) === "conflict") ||
    rows.find((e) => e.mentioned) ||
    rows[0];
  show(
    "Evidence details",
    `<h3 class="filename">${h(f.name)}</h3>
 ${verification(f)}<dl class="briefList">${entries
   .filter((x) => x[1])
   .map(([label, t]) => "<dt>" + label + "</dt><dd>" + h(t) + "</dd>")
   .join("")}</dl>
 ${soundRows(f.id).length && f.verified!==false ? btn("audio:"+f.id,"Listen and read transcript","play","primary") : ""}
 ${undated.length && !soundRows(f.id).length ? '<details open><summary>Outside timeline · '+undated.length+'</summary><small>Missing or invalid date and time. Search with Ctrl+K.</small>'+undated.slice(0,50).map(e=>btn("undated:"+e.id,h(e.ref+" · "+e.detail.slice(0,100)),"file-search","wide")).join("")+(undated.length>50?"<small>Showing first 50</small>":"")+"</details>" : ""}
 ${highlight ? '<div class="keyrecord">' + badge(result(highlight)) + btn("event:" + highlight.id, h(time(highlight.stamp) + " · " + (highlight.mentioned ? highlight.detail : highlight.location || highlight.detail) + " · " + highlight.ref), "arrow-up-right", "text") + "</div>" : ""}
 <div class="row wrap">${gps ? btn("mapFile:" + gps.id, "View map", "map", "primary") : ""}
 <a class="button" download href="/api/cases/${c.id}/original/${f.id}">${icon("download")}Download</a>
 ${c.archived || c.conclusion ? "" : btn("clock:" + f.id, "Adjust clock", "clock-3")}</div>
 <details class="filetools"><summary>File options</summary>
 <div class="row wrap">${c.archived ? "" : btn("verify:" + f.id, "Verify hash", "shield-check") + (c.conclusion ? "" : btn("attribute:" + f.id, "Attribution", "link-2") + btn("toggleFile:" + f.id, f.archived ? "Restore" : "Archive", "archive"))}</div>
 <small>SHA-256</small><pre>${h(f.sha)}</pre></details>`,
  );
}
function disposeMap() {
  if (liveMap) {
    liveMap.remove();
    liveMap = null;
  }
}
function localMap(m, coords, e) {
  if (!basePromise)
    basePromise = fetch("/public/india.json").then((r) => r.json());
  return basePromise
    .then((data) => {
      if (liveMap !== m) return;
      const renderer = L.canvas({ padding: 0.25 });
      const shapes = L.layerGroup().addTo(m);
      function layer(id, style) {
        const group = L.geoJSON(
          { type: "GeometryCollection", geometries: data[id] },
          {
            interactive: false,
            renderer,
            style: { ...style, interactive: false },
          },
        );
        return group;
      }
      const coast = layer("coast", {
        fillColor: "#eff1e9",
        fillOpacity: 1,
        weight: 0,
        stroke: false,
      });
      const states = layer("states", {
        fillColor: "#d9e8d9",
        fillOpacity: 0.6,
        weight: 0.7,
        color: "#89a69a",
        opacity: 0.8,
      });
      const land = layer("land", {
        fillColor: "#eff1e9",
        fillOpacity: 1,
        color: "#eff1e9",
        weight: 1.3,
      });
      const towns = layer("urban_areas", {
        fillColor: "#d9dfdc",
        fillOpacity: 0.8,
        stroke: false,
      });
      const lakes = layer("lakes", {
        fillColor: "#add3e1",
        fillOpacity: 1,
        stroke: false,
      });
      const rivers = layer("rivers_lake_centerlines", {
        color: "#a4ccda",
        weight: 1.4,
      });
      const roads = layer("roads", { color: "#fffef9", opacity: 1, weight: 2 });
      const labels = L.layerGroup().addTo(m);
      function update() {
        const z = m.getZoom();
        shapes.clearLayers();
        labels.clearLayers();
        if (streetCase === c.id) return;
        coast.addTo(shapes);
        land.addTo(shapes);
        if (z < 8) states.addTo(shapes);
        if (z >= 7) towns.addTo(shapes);
        lakes.addTo(shapes);
        if (z >= 6) rivers.addTo(shapes);
        if (z >= 7) roads.addTo(shapes);
        const used = coords
          .slice(0, 100)
          .map((q) => m.latLngToContainerPoint(q));
        const focus = m.latLngToContainerPoint([e.lat, e.lon]);
        used.push({ x: focus.x, y: focus.y - 36 });
        for (const [name, lat, lon, pop] of data.cities) {
          if (!m.getBounds().contains([lat, lon])) continue;
          if ((z < 6 && pop < 900000) || (z < 8 && pop < 150000)) continue;
          const p = m.latLngToContainerPoint([lat, lon]);
          if (
            p.x < 40 ||
            p.x > m.getSize().x - 36 ||
            p.y < 30 ||
            p.y > m.getSize().y - 16
          )
            continue;
          if (
            used.some(
              (q) => Math.abs(q.x - p.x) < 86 && Math.abs(q.y - p.y) < 27,
            )
          )
            continue;
          used.push(p);
          L.marker([lat, lon], {
            keyboard: false,
            interactive: false,
            icon: L.divIcon({
              className: "town",
              html: h(name),
              iconSize: [100, 18],
              iconAnchor: [50, 9],
            }),
          }).addTo(labels);
          if (used.length > 148) break;
        }
      }
      m.on("moveend basechange", update);
      update();
    })
    .catch(() => {
      if (liveMap === m)
        toast("Local map unavailable. GPS markers are still shown.");
    });
}
function showMap(list, e) {
  const holder = $("#geo");
  const m = (liveMap = L.map(holder, {
    attributionControl: false,
    scrollWheelZoom: false,
    minZoom: 2,
    maxZoom: 18,
    zoomSnap: 0.25,
    zoomAnimation: false,
    fadeAnimation: false,
    markerZoomAnimation: false,
    preferCanvas: true,
  }));
  const resizeObserver = new ResizeObserver(() => {
    if(liveMap===m) m.invalidateSize({pan:false,debounceMoveend:true});
  });
  resizeObserver.observe(holder);
  m.once("unload",()=>resizeObserver.disconnect());
  const coords = list.map((t) => [t.lat, t.lon]);
  const comparisons=mapComparisons(e)
  const bounds = L.latLngBounds(coords)
  for(const a of comparisons)bounds.extend([a.mapPlace.lat,a.mapPlace.lon])
  const fit = () =>
    m.fitBounds(bounds, {
      paddingTopLeft: [55, 66],
      paddingBottomRight: [55, 42],
      maxZoom: 12,
    });
  if (
    viewport?.cid === c.id &&
    viewport.manual &&
    viewport.rev === c.revision
  ) {
    m.setView(viewport.center, viewport.z);
    if (!m.getBounds().pad(-0.1).contains([e.lat, e.lon]))
      m.panTo([e.lat, e.lon], { animate: false });
  } else fit();
  const remember = () => {
    viewport = {
      cid: c.id,
      rev: c.revision,
      center: m.getCenter(),
      z: m.getZoom(),
      manual: true,
    };
  };
  m.on("dragend zoomend", remember);
  const scale = L.control.scale({ imperial: false, maxWidth: 80 }).addTo(m);
  m.createPane("trace");
  m.getPane("trace").style.zIndex = 440;
  const renderer = L.canvas({ pane: "trace" });
  const previousByFile = new Map();
  for (let j = 0; j < list.length; j++) {
    const t = list[j];
    const prior = previousByFile.get(t.fid);
    if (
      prior &&
      !prior.mapPlace && !t.mapPlace && !prior.failed &&
      prior.linked &&
      t.linked &&
      !t.failed &&
      !t.inconsistent &&
      !prior.inconsistent &&
      prior.stamp.slice(0, 10) === t.stamp.slice(0, 10)
    ) {
      L.polyline([[prior.lat, prior.lon], coords[j]], {
        interactive: false,
        color: "#1d536a",
        opacity: 0.88,
        weight: 2.5,
        dashArray: "6 5",
        renderer,
      }).addTo(m);
    }
    previousByFile.set(t.fid, t);
  }
  for(const a of comparisons){
    const point=[a.mapPlace.lat,a.mapPlace.lon]
    L.circleMarker(point,{renderer,radius:15,color:'#4450a5',weight:3,fillOpacity:0.05})
      .addTo(m).bindTooltip(h('Claim · '+a.place+' · '+ref(a)))
      .on('click',()=>inspectClaim(a))
    if(e.mapKm[a.id]>0)L.polyline([point,[e.lat,e.lon]],{renderer,interactive:false,color:'#565da1',weight:1.8,dashArray:'2 6'}).addTo(m)
  }
  function approx(t,focus){
    const size=focus?17:12
    const color=t.mapPlace.mention?'mentionPin':'areaPin'
    return L.marker([t.lat,t.lon],{title:pinType(t)+' · '+t.mapPlace.name,
      zIndexOffset:focus?900:0,icon:L.divIcon({className:'placePin '+color,iconSize:[size,size],html:'<i></i>'})}).addTo(m)
  }
  const markers = new Map();
  list.forEach((t) => {
    if (t.lat !== e.lat || t.lon !== e.lon) markers.set(t.lat + "," + t.lon, t);
  });
  for (const t of markers.values()) {
    const marker = t.mapPlace ? approx(t,false) : L.circleMarker([t.lat, t.lon], {
      renderer,
      color: "white",
      weight: 2,
      radius: 6,
      fill: true,
      fillOpacity: 1,
      fillColor: t.linked ? "#1c475c" : "#828e9a",
    }).addTo(m);
    marker.on("click", () => {
      selected = t.id;
      draw();
    });
    marker.bindTooltip(h(pinType(t)+" · "+time(t.stamp) + " · " + (t.mapPlace?.name || t.location || t.type)));
  }
  const active = e.mapPlace ? approx(e,true) : L.circleMarker([e.lat, e.lon], {
    renderer,
    color: "#fff",
    fillColor:
      !e.linked || e.failed
        ? "#828e9a"
        : result(e) === "conflict"
          ? "#b83e30"
          : "#086d67",
    fillOpacity: 1,
    radius: 8,
    weight: 3,
  }).addTo(m);
  if (e.accuracy && !e.mapPlace)
    L.circle([e.lat, e.lon], {
      radius: e.accuracy,
      color: "#116c68",
      weight: 1,
      renderer,
      interactive: false,
    }).addTo(m);
  const caption = (e.mapPlace ? "≈ "+e.mapPlace.name : e.location || e.type) + " · " + time(e.stamp);
  active
    .bindTooltip(h(caption), {
      permanent: true,
      direction: "top",
      offset: [0, -9],
      className: "fixLabel",
    })
    .openTooltip();
  m.on("zoomend", () => {
    if (m.getZoom() < 6) active.closeTooltip();
    else active.openTooltip();
  });
  if (!navigator.onLine) streetCase = null;
  const controls = L.control({ position: "topright" });
  let tiles;
  const apply = () => {
    if (streetCase === c.id) {
      tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 18,
      }).addTo(m);
      tiles.once("tileerror", () => {
        if (liveMap === m && streetCase === c.id) {
          streetCase = null;
          apply();
          toast("Street tiles unavailable. Showing offline map.");
        }
      });
    } else if (tiles) {
      tiles.remove();
      tiles = null;
    }
    holder.querySelector(".streetSwitch").textContent =
      streetCase === c.id ? "Offline" : "Streets";
    holder.querySelector(".mapCredit:not(.pinKey)").innerHTML =
      (e.demoPin ? "Illustrative pins · " : "") +
      (streetCase === c.id
        ? '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a>'
        : 'Natural Earth · DataMeet · <a href="https://www.geonames.org/" target="_blank" rel="noopener">GeoNames</a>');
    m.fire("basechange");
  };
  controls.onAdd = () => {
    const box = L.DomUtil.create("div", "mapBtns");
    box.innerHTML =
      '<button type="button">India</button><button type="button">Fit</button><button type="button" class="streetSwitch">Streets</button>';
    L.DomEvent.disableClickPropagation(box);
    const [india, all, street] = box.children;
    const find = document.createElement("button");
    find.type = "button";
    find.innerHTML = icon("search", 15);
    find.title = "Find a place";
    find.setAttribute("aria-label", find.title);
    find.onclick = () => findPlace(m, e);
    box.append(find);
    const expand = document.createElement("button");
    expand.type = "button";
    expand.title = "Expand map";
    expand.setAttribute("aria-label", expand.title);
    expand.innerHTML = icon("maximize-2", 15);
    box.append(expand);
    expand.onclick = () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else
        holder
          .requestFullscreen()
          .catch(() => toast("Full screen unavailable."));
    };
    const handleSize = () => m.invalidateSize();
    const offline = () => {
      streetCase = null;
      apply();
    };
    document.addEventListener("fullscreenchange", handleSize);
    window.addEventListener("offline", offline);
    m.once("unload", () => {
      document.removeEventListener("fullscreenchange", handleSize);
      window.removeEventListener("offline", offline);
    });

    india.onclick = () => {
      m.fitBounds(
        [
          [6, 67],
          [37.7, 98],
        ],
        { padding: [7, 7] },
      );
      remember();
    };
    all.onclick = () => {
      fit();
      viewport = null;
    };
    street.onclick = () => {
      if (!navigator.onLine) {
        toast("Offline map active. Street tiles need internet.");
        return;
      }
      if (streetCase === c.id) {
        streetCase = null;
        apply();
        return;
      }
      show(
        "Street map",
        '<p>OpenStreetMap will receive requests for the area you view. Files and names stay on this computer.</p><div class="row end"><button type="button" data-do="close">Cancel</button><button type="button" id="enableTiles" class="primary">Use street map</button></div>',
      );
      $("#enableTiles").onclick = () => {
        modal.close();
        streetCase = c.id;
        apply();
      };
    };
    return box;
  };
  controls.addTo(m);
  if(comparisons.length||list.some(t=>t.mapPlace)){
    const key=L.control({position:'bottomleft'})
    key.onAdd=()=>{
      const div=L.DomUtil.create('div','mapCredit pinKey')
      div.innerHTML=[
        list.some(t=>!t.mapPlace&&!t.demoPin)?'<b>●</b> Coordinates':'',
        list.some(t=>t.mapPlace&&!t.mapPlace.mention)?'<b class="areaPin">◆</b> Approx.':'',
        list.some(t=>t.mapPlace?.mention)?'<b class="mentionPin">◆</b> Mention':'',
        comparisons.length?'<b class="claimPin">◯</b> Claim':''
      ].filter(Boolean).join(' &nbsp; ')
      return div
    }
    key.addTo(m)
  }
  const credit = L.control({ position: "bottomright" });
  credit.onAdd = () => L.DomUtil.create("div", "mapCredit");
  credit.addTo(m);
  apply();
  localMap(m, coords, e);
}
