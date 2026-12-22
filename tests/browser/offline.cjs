const { chromium } = require("playwright-core"),
  assert = require("node:assert");
(async () => {
  const b = await chromium.launch({ channel: "chrome", headless: true });
  try {
    const p = await b.newPage({ viewport: { width: 1440, height: 950 } });
    p.setDefaultTimeout(18000);
    const external = [],
      errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    await p.route("**/*", (route) => {
      if (new URL(route.request().url()).hostname !== "127.0.0.1") {
        external.push(route.request().url());
        return route.abort();
      }
      return route.continue();
    });
    await p.addInitScript(() =>
      Object.defineProperty(navigator, "onLine", { get: () => false }),
    );

    p.on("pageerror", (e) => console.log("ERROR", e.message));
    p.on("console", (m) => console.log(m.text().slice(0, 130)));
    const click = (a) =>
        p
          .locator('[data-do="' + a + '"]')
          .first()
          .click(),
      fill = (name, s) => p.locator('dialog [name="' + name + '"]').fill(s),
      submit = async () => {
        await p.locator("form [type=submit]").click();
        await p.waitForSelector("dialog", { state: "hidden" });
      };
    await p.goto("http://127.0.0.1:" + process.argv[2] + "/");
    await p.waitForSelector('#geo .town')
    await p.reload()
    await p.waitForSelector('#geo .town')
    assert.equal(await p.locator('#login,[data-do=signout]').count(),0)
    await click("edit")
    await click("deleteCase")
    await click("close")
    await click("edit")
    await click("deleteCase")
    await submit()
    await p.reload()
    await p.waitForSelector('[data-do="restoreCase:1"]')
    await click("restoreCase:1")
    await submit()
    await p.waitForSelector('#geo .town')
    console.log("DELETE AND RESTORE PASSED")
    console.log("DIRECT OPEN PASSED")
    assert.deepEqual(await p.locator(".scrub span").allTextContents(),["7:34 PM","9:54 PM"])
    assert.deepEqual(await p.evaluate(()=>["00:00:00","09:05:00","12:00:00","23:59:59"].map(t=>time("2026-12-18T"+t))),["12:00:00 AM","9:05:00 AM","12:00:00 PM","11:59:59 PM"])
    console.log("AM/PM PASSED")
    assert(await p.getByText("Case subject: Rohan Mehra",{exact:true}).count())
    await click('account')
    assert.equal(await p.locator('dialog [type=password]').count(),0)
    await fill('name','Test Investigator')
    await submit()
    await p.reload()
    await p.waitForSelector('#geo .town')
    assert.equal(await p.locator('.accountBtn b').innerText(),'TI')
    console.log('PROFILE PASSED')
    for(const width of [805,900,901,1024,1440]){
      await p.setViewportSize({width,height:860})
      if(width<=900&&!await p.locator("aside").isVisible())await click('menu')
      if(width>=901&&!await p.locator("aside").isVisible())await click("menu")
      await p.waitForTimeout(300)
      assert(await p.locator("aside").isVisible())
      const before=await p.evaluate(()=>liveMap.getZoom())
      await p.locator(".leaflet-control-zoom-in").click({timeout:3000})
      assert(await p.evaluate(()=>liveMap.getZoom())>before)
      await p.locator(".leaflet-control-zoom-out").click({timeout:3000})
      assert.equal(await p.evaluate(()=>liveMap.getZoom()),before)
      if(width===805){
        await p.screenshot({path:"work/sidebar-open.png"})
        await click("menu");await p.waitForTimeout(250)
        await p.locator(".leaflet-control-zoom-in").click({timeout:3000})
        await p.locator(".leaflet-control-zoom-out").click()
        await click("menu")
      }
    }
    await p.setViewportSize({width:1440,height:950})
    console.log('ACCOUNT AND SIDEBAR ZOOM PASSED')


    await p.waitForSelector("#geo .town");
    await p.screenshot({ path: "work/map.png" });
    await p.locator(".mapBtns button").first().click();
    await p.waitForTimeout(450);
    await p.screenshot({ path: "work/india.png" });
    await click("go:vault");
    await click("verifyAll");
    await submit();
    assert.equal(await p.locator("td .verified").count(), 5);
    await click("file:1");
    await p.screenshot({ path: "work/summary.png" });
    await click("close");
    await click("go:overview");
    await p.waitForSelector(".leads");
    await p.locator(".leads summary").click();
    await p.waitForSelector(".lead");
    await p.screenshot({ path: "work/signals.png", fullPage: true });
    await click("search");
    await p.fill("#find", "Where did someone spend money?");
    await p.waitForSelector("#related .match");
    assert.match(await p.locator("#related").innerText(), /Parking|payment/);
    await click("close");
    await click("go:claims");
    await click("claim");
    await fill(
      "body",
      "I was at Home from 8 PM to 10 PM. I did not call anyone during that time.",
    );
    await p.waitForSelector(".draft:nth-child(2)");
    await p.screenshot({ path: "work/drafts.png" });
    assert.equal(
      await p.locator(".draft select").last().inputValue(),
      "No outgoing calls",
    );
    await click("close");
    await click("go:register");
    await click("new");
    await fill("title", "121");
    await fill("reference", "FIR 123");
    await fill("subject", "Shreya");
    await fill("incident", "2026-12-21");
    await submit();
    await click("go:register");
    await click("open:1");
    await p.waitForSelector("h1:text('Harbour Road warehouse theft')");
    await p.keyboard.press("Control+k");
    for (const query of ["Shreya","fir123","SK-2026-002","121"]) {
      await p.fill("#find",query);
      assert.equal(await p.locator('#matches [data-do="open:2"]').count(),1);
    }
    await p.waitForTimeout(500);
    assert.equal(await p.locator("#related").innerText(),"");
    await p.press("#find","Enter");
    await p.waitForSelector("h1:text('121')");
    console.log("CROSS-CASE SEARCH PASSED");
    await click("go:claims");
    await click("claim");
    await fill("body", "I was at Home from 8 PM to 10 PM.");
    await click("suggest");
    await p.waitForFunction(
      () => document.querySelector("[name=place]")?.value === "Home",
    );
    await submit();
    await click("go:vault");
    await click("upload");
    await fill("device", "Phone 2");
    await p.selectOption("[name=linked]", "1");
    await p.setInputFiles("[name=files]", {
      name: "track.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        "timestamp,type,location,latitude,longitude\n2026-12-21 20:01,GPS,Market,18.42,73.88\n2026-12-21 20:25,GPS,Home,18.44,73.89",
      ),
    });
    await submit();
    await click("go:overview");
    await p.waitForSelector(".inspector .conflict");
    await click("event:20");
    await p.locator('dialog [data-do="detail:5"]').click();
    await p.getByText("Add note",{exact:true}).click()
    await fill("note", "Confirm custody");
    await submit();
    await p.waitForSelector("text=Confirm custody");
    await click("go:vault");
    await click("file:6");
    await p.locator("dialog summary").click();
    await click("verify:6");
    await p.waitForSelector("text=Hash matched");
    await click("go:vault");
    await click("file:6");
    await click("clock:6");
    await fill("correction", "-120");
    await fill("reason", "Reference clock");
    await submit();
    await p.reload();
    await p.waitForSelector(".inspector");
    assert.equal(await p.locator("tbody .support").count(), 1);
    await click("go:audit");
    await p.selectOption("#historyType","reviews");
    await p.waitForSelector("text=superseded");
    await click("go:reviews");
    assert.equal(await p.locator("main [data-do='go:audit']").count(),0)
    assert.equal(await p.locator("main table").count(),1)
    assert.equal(await p.locator(".brand").innerText(),"SatyaKhoj")
    await p.locator('button[data-do="detail:5"]').first().click()
    assert.equal(await p.locator('dialog [name=reviewer]').count(),0)
    await submit()
    await p.waitForSelector('tbody tr[data-do="detail:5"]',{timeout:4000})
    assert(await p.locator('tbody').first().innerText().then(t=>t.includes("Reviewed")))
    console.log("REVIEW WITHOUT NOTE PASSED")
    await click("finalize")
    await p.selectOption('dialog [name=outcome]',"Inconclusive")
    await fill("note","Need a second source.")
    await submit()
    await p.reload()
    await p.waitForSelector(".badge.final")
    await click("go:report")
    assert.match(await p.locator(".brief").innerText(),/Need a second source/)
    await click("go:register")
    await p.selectOption("#label","final")
    assert.equal(await p.locator("#rows tbody tr").count(),1)
    await click("go:reviews")
    await click("reopen")
    await fill("reason","New record found")
    await submit()
    await p.waitForSelector('[data-do="finalize"]')
    console.log("FINAL REVIEW AND REOPEN PASSED")
    await click("switch");
    assert.equal(await p.locator('dialog [data-do="archive"]').count(), 0);
    await click("edit");
    await p.waitForSelector("dialog [name=title]");
    await click("close");
    await click("go:register");
    assert.equal(await p.locator('main [data-do="archive"]').count(), 0);
    await click("edit");
    await fill("title", "Updated case title");
    await submit();
    await p.waitForSelector('h1:text("Updated case title")');
    await click("go:register");
    console.log("CASE EDIT WITHOUT ARCHIVE PASSED");
    await click("new");
    assert(!/IST/.test(await p.locator("dialog").innerText()))
    assert(!/Local database/.test(await p.locator("aside").innerText()))
    await fill("title", "Interview test");
    await fill("subject", "Rohan Mehra");
    await fill("incident", "2026-12-18");
    await submit();
    await click("go:claims");
    await click("claim");
    await p.setInputFiles("#txt", "demo/interview.txt");
    await p.waitForSelector(".draft:nth-child(2)");
    await submit();
    assert.equal(await p.locator("tbody tr").count(), 2);
    await click("go:vault");
    await click("upload");
    await fill("device", "Handset 1");
    await p.selectOption("[name=linked]", "1");
    await p.setInputFiles("[name=files]", "demo/conversation.txt");
    await submit();
    await click("go:analysis");
    await p.waitForSelector(".lead");
    const results = await p.locator(".leads").innerText();
    console.log(results.slice(0, 850));
    assert.match(results, /Possible mismatch/);
    assert.match(results, /Other speaker/);
    await p.locator(".lead button").first().click();
    await p.waitForSelector("dialog pre");
    await click("close");
    await click("go:report");
    await p.waitForSelector(".brief .lead");
    await click("go:vault");
    await click("upload");
    await p.selectOption("[name=linked]", "1");
    await p.setInputFiles("[name=files]", "demo/india-history.json");
    await submit();
    await click("file:8");
    assert.match(await p.locator(".briefList").innerText(), /Jaipur/);
    await p.locator("dialog [data-do^='mapFile']").click();
    await p.waitForSelector("#geo .town");
    await p.screenshot({ path: "work/import.png" });
    await p.selectOption("#fixDay", "2026-12-19");
    assert.match(await p.locator(".inspector").innerText(), /Jaipur/);
    await p.selectOption("#fixDay", "");
    await p.locator('[aria-label="Find a place"]').click();
    await p.fill("#placeName", "Kibithu");
    await p.waitForSelector("#placeResults button");
    assert.match(
      await p.locator("#placeResults").innerText(),
      /Arunachal Pradesh/,
    );
    await p.locator("#placeResults button").first().click();
    await p.waitForSelector(".leaflet-popup");
    assert.match(
      await p.locator(".leaflet-popup").innerText(),
      /Reference only/,
    );
    await p.locator(".leaflet-popup-close-button").click();
    await p.locator(".streetSwitch").click();
    await p.waitForSelector("#toast:text('Offline map active')");
    await p.locator(".mapBtns button").nth(1).click();
    await p.locator('[aria-label="Expand map"]').click();
    await p.waitForFunction(() => document.fullscreenElement !== null);
    await p.evaluate(() => document.exitFullscreen());
    await p.waitForFunction(() => document.fullscreenElement === null);
    await p.waitForTimeout(300);

    await click("step:-1");
    await p.waitForSelector(".inspector");
    assert.match(await p.locator(".inspector").innerText(), /Jaipur/);
    await click("go:register");
    await click("new");
    assert.equal(await p.locator("dialog select").count(), 0);
    assert.equal(await p.locator("[name=zone]").inputValue(), "330");
    await click("close");
    await click("go:report");
    await p.waitForSelector(".brief .lead");
    await p.evaluate(() => (window.print = () => {}));
    await click("print");
    await p.waitForFunction(() =>
      document.querySelector("#print").innerText.includes("SHA-256"),
    );
    await p.pdf({ path: "work/offline-report.pdf" });
    await click("go:overview");
    await click("edit");
    await click("deleteCase");
    await submit();
    await click("removeCase:3");
    await fill("confirmation","wrong");
    await p.click("dialog [type=submit]");
    await p.waitForSelector("dialog .error:text('exact case ID')");
    await fill("confirmation","SK-2026-003");
    await submit();
    await p.reload();
    await p.waitForSelector('main .metrics');
    await click("go:register");
    await p.waitForSelector("#rows tbody tr");
    assert.equal(await p.locator('[data-do="restoreCase:3"]').count(),0);
    assert.equal(await p.locator("#rows tbody tr").count(),2);
    console.log("PERMANENT REMOVAL PASSED");
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    console.log("OFFLINE RUN PASSED. Zero external requests.");
    console.log("GOOGLE HISTORY PASSED");
    console.log("AI DEMO PASSED");
    console.log("WRITE TESTS PASSED");
  } finally {
    await b.close();
  }
})();
