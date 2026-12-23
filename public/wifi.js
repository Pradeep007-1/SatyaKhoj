"use strict";

function wifiView() {
  const ids = new Set(c.events.filter((e) => e.wifi).map((e) => e.fid));
  const choices = files()
    .filter((f) => ids.has(f.id))
    .map((f) => [f.id, f.name]);
  return [
    "Wi-Fi & DHCP analysis",
    "Network leases, NAT, roaming & MAC review · " + timezone(c.zone),
    upload().replace("Add evidence", "Upload logs"),
    '<section class="panel pad">' +
      '<div class="row wrap" id="wifiFilters">' +
      '<label>Source<select id="wifiFile"><option value="">All Wi-Fi / DHCP files</option>' +
      opt(Object.fromEntries(choices), "") +
      "</select></label>" +
      '<label>Device / IP / User<input id="wifiQuery" type="text" placeholder="MAC, Private IP, Public IP, Hostname or User" maxlength="100"></label>' +
      '<label>AP / BSSID / SSID<input id="wifiAp" type="text" placeholder="Filter by location or AP" maxlength="80"></label>' +
      '<label>From<input id="wifiFrom" type="datetime-local"></label>' +
      '<label>To<input id="wifiTo" type="datetime-local"></label>' +
      '<label>IP scope<select id="wifiScope"><option value="">All scopes</option><option>Private</option><option>Public</option><option>CGNAT</option><option>Link-local</option><option>Loopback</option></select></label>' +
      '<label>Assignment<select id="wifiAssign"><option value="">All</option><option>Static</option><option>Dynamic</option><option>Unknown</option></select></label>' +
      '<button id="wifiRun" class="primary">Apply</button>' +
      "</div>" +
      '<p id="wifiCount"></p>' +
      '<details><summary>Import format &amp; forensic limits</summary>' +
      "<p>Supports CSV, JSON and TXT (dnsmasq / DHCP syslog / key=value router logs). Columns: MAC Address, Private IP, Public IP, Assignment (Static/Dynamic), Lease Start, Lease End, AP / Location, BSSID, SSID, Auth User, Hostname, Gateway.</p>" +
      "<p><strong>Important:</strong> An IP address or MAC address does not identify a person. Shared public IPs (NAT), DHCP IP reassignment, randomised (locally administered) MACs and device clock skew must be verified against corroborating records.</p>" +
      "</details></section>" +
      '<div id="wifiSummaryCards"></div>' +
      '<div id="wifiResults"></div>',
  ];
}

function bindWifi() {
  const root = $("#wifiResults");
  const cards = $("#wifiSummaryCards");
  const sourceLink = (e) =>
    btn("event:" + e.id, h(file(e.fid).name + " · " + e.ref), "file-search", "flat");

  function panel(title, note, columns, rowFns) {
    const section = document.createElement("section");
    section.className = "panel";
    section.innerHTML =
      '<div class="bar"><h2>' +
      h(title) +
      "</h2>" +
      flex +
      "<small>" +
      h(note) +
      "</small></div>";
    const body = document.createElement("div");
    section.append(body);
    root.append(section);
    let limit = 25;
    function showRows() {
      body.innerHTML = table(
        columns,
        rowFns.slice(0, limit).map((fn) => fn()),
      );
      if (rowFns.length > limit) {
        const more = document.createElement("button");
        more.className = "text";
        more.textContent = "Show more (" + (rowFns.length - limit) + " remaining)";
        more.onclick = () => {
          limit += 50;
          showRows();
        };
        body.append(more);
      }
    }
    showRows();
  }

  function run() {
    root.replaceChildren();
    cards.replaceChildren();
    const fid = $("#wifiFile").value;
    const needle = $("#wifiQuery").value.trim().toLowerCase();
    const apNeedle = $("#wifiAp").value.trim().toLowerCase();
    const fromVal = $("#wifiFrom").value;
    const toVal = $("#wifiTo").value;
    const scope = $("#wifiScope").value;
    const assign = $("#wifiAssign").value;

    const all = c.events.filter((e) => e.wifi && (!fid || e.fid == fid));
    const rows = all.filter((e) => {
      if (e.failed) return false;
      const w = e.wifi;
      if (scope && w.privateScope !== scope && w.publicScope !== scope) return false;
      if (assign && w.assignment !== assign) return false;
      if (fromVal && e.stamp < fromVal) return false;
      if (toVal && e.stamp > toVal + ":59") return false;
      if (apNeedle) {
        const apText = [w.ap, w.bssid, w.ssid, e.location].join(" ").toLowerCase();
        if (!apText.includes(apNeedle)) return false;
      }
      if (needle) {
        const hay = [
          w.mac,
          w.privateIp,
          w.publicIp,
          w.hostname,
          w.authUser,
          w.gateway,
          w.bssid,
          w.ssid,
          w.ap,
        ]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(needle)) return false;
      }
      return true;
    });

    $("#wifiCount").textContent =
      rows.length +
      " matching records" +
      (all.length > rows.length ? " of " + all.length + " total" : "");

    if (!rows.length) {
      root.innerHTML =
        '<p class="notice">No matching Wi-Fi / DHCP records. Upload a CSV, JSON, or TXT DHCP/router log, or relax your filters.</p>';
      return;
    }

    // Deterministic client-side correlation for filtered view
    const uniqueMacs = new Set();
    const randMacs = new Set();
    const pubToMacs = new Map();
    const privToRows = new Map();
    const macToAps = new Map();
    const gateways = new Set();
    let missingEnds = 0;

    for (const e of rows) {
      const w = e.wifi;
      const mac = w.mac || "";
      if (mac) {
        uniqueMacs.add(mac);
        if (w.randomized) randMacs.add(mac);
        const apKey = w.bssid || w.ap || "";
        if (apKey) {
          if (!macToAps.has(mac)) macToAps.set(mac, new Set());
          macToAps.get(mac).add(apKey);
        }
      }
      if (w.publicIp) {
        if (!pubToMacs.has(w.publicIp)) pubToMacs.set(w.publicIp, new Set());
        pubToMacs.get(w.publicIp).add(mac || w.hostname || e.ref);
      }
      if (w.privateIp) {
        if (!privToRows.has(w.privateIp)) privToRows.set(w.privateIp, []);
        privToRows.get(w.privateIp).push(e);
      }
      if (w.gateway) gateways.add(w.gateway);
      if (!w.leaseEnd) missingEnds++;
    }

    const sharedPub = [...pubToMacs.entries()]
      .filter(([, s]) => s.size > 1)
      .sort((a, b) => b[1].size - a[1].size);

    const reassigned = [];
    const overlaps = [];
    for (const [ip, list] of privToRows.entries()) {
      const macSet = new Set(list.map((r) => r.wifi.mac).filter(Boolean));
      if (macSet.size > 1) {
        reassigned.push([ip, macSet, list]);
        const sorted = list.slice().sort((a, b) => a.stamp.localeCompare(b.stamp));
        for (let i = 0; i < sorted.length - 1; i++) {
          const a = sorted[i], b = sorted[i + 1];
          if (a.wifi.mac && b.wifi.mac && a.wifi.mac !== b.wifi.mac && a.wifi.leaseEnd && b.wifi.leaseStart < a.wifi.leaseEnd) {
            overlaps.push([ip, a, b]);
          }
        }
      }
    }

    const roaming = [...macToAps.entries()].filter(([, s]) => s.size > 1);

    cards.innerHTML =
      '<div class="grid stats">' +
      '<div class="panel stat"><small>Unique MACs</small><strong>' + uniqueMacs.size + "</strong></div>" +
      '<div class="panel stat"><small>Shared Public IPs (NAT)</small><strong>' + sharedPub.length + "</strong></div>" +
      '<div class="panel stat"><small>Reassigned Private IPs</small><strong>' + reassigned.length + "</strong></div>" +
      '<div class="panel stat"><small>Randomised MACs</small><strong>' + randMacs.size + "</strong></div>" +
      '<div class="panel stat"><small>Overlapping Leases</small><strong>' + overlaps.length + "</strong></div>" +
      '<div class="panel stat"><small>Multi-AP Roaming</small><strong>' + roaming.length + "</strong></div>" +
      "</div>" +
      (gateways.size > 1 || missingEnds
        ? '<p class="notice">' +
          (gateways.size > 1 ? "Multiple gateways detected (" + gateways.size + ") — verify clock synchronisation across devices. " : "") +
          (missingEnds ? missingEnds + " record(s) have no lease expiry / disconnect timestamp." : "") +
          "</p>"
        : "");

    if (sharedPub.length) {
      panel(
        "Shared public IPs (NAT)",
        "Multiple devices behind one public IP — do not attribute an action from public IP alone",
        "Public IP|Devices|Sample MACs",
        sharedPub.map(([ip, set]) => () =>
          tr("", h(ip), set.size, h([...set].slice(0, 6).join(", ")))
        ),
      );
    }

    if (reassigned.length) {
      panel(
        "DHCP private IP reassignments",
        "Same private IP assigned to multiple MAC addresses over time",
        "Private IP|Distinct MACs|Records|MAC addresses",
        reassigned.map(([ip, set, list]) => () =>
          tr("", h(ip), set.size, list.length, h([...set].slice(0, 6).join(", ")))
        ),
      );
    }

    if (overlaps.length) {
      panel(
        "Overlapping DHCP leases",
        "Potential clock skew, rogue DHCP, or duplicate lease windows requiring verification",
        "Private IP|Device A|Device B|Overlap start|Sources",
        overlaps.map(([ip, a, b]) => () =>
          tr(
            "",
            h(ip),
            h(a.wifi.mac),
            h(b.wifi.mac),
            h(stamp(b.wifi.leaseStart)),
            sourceLink(a) + " " + sourceLink(b),
          )
        ),
      );
    }

    if (roaming.length) {
      panel(
        "Multi-AP roaming devices",
        "Same MAC observed across multiple access points / BSSIDs",
        "MAC|AP count|APs / BSSIDs",
        roaming.map(([mac, set]) => () =>
          tr("", h(mac), set.size, h([...set].join(", ")))
        ),
      );
    }

    panel(
      "Wi-Fi & DHCP records",
      "Sorted chronologically · select a row to inspect original source record & provenance",
      "Lease start|MAC|Private IP|Public IP|Assignment|AP / SSID|Flags|Source",
      rows.map((e) => {
        const w = e.wifi;
        const priv = w.privateIp
          ? w.privateIp + " (" + w.privateScope + (w.privateClass ? ", " + w.privateClass : "") + ")"
          : "—";
        const pub = w.publicIp ? w.publicIp + " (" + w.publicScope + ")" : "—";
        return () =>
          tr(
            "event:" + e.id,
            sub(stamp(e.stamp), w.leaseEnd ? "Until " + stamp(w.leaseEnd) : "No end"),
            sub(w.mac || "—", w.hostname || w.authUser || ""),
            h(priv),
            h(pub),
            h(w.assignment),
            sub(w.ap || "—", [w.ssid, w.bssid].filter(Boolean).join(" · ")),
            h((w.flags || []).join(" · ") || "—"),
            sourceLink(e),
          );
      }),
    );
  }

  $("#wifiRun").onclick = run;
  $("#wifiFilters").onkeydown = (e) => {
    if (e.key === "Enter") run();
  };
  run();
}
