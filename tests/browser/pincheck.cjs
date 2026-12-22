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
    const openFromRegister = async id => {
      await p.waitForSelector('main h1:text-is("Case register")')
      assert.equal(await p.locator('[data-do="switch"], #geo, .dossier').count(), 0)
      await p.locator('#rows button[data-do="open:' + id + '"]').click()
    }
    await p.addInitScript(() => localStorage.setItem('satyaKhojCase','1'))
    await p.goto("http://127.0.0.1:" + process.argv[2] + "/");
    await openFromRegister(1)
    await p.waitForSelector('#geo .town')
    await p.reload()
    await openFromRegister(1)
    await p.waitForSelector('#geo .town')
    assert.equal(await p.locator('#login,[data-do=signout]').count(),0)
    await click("go:register");
    await click("new");
    await fill("title", "Demo");
    await fill("subject", "Shreya");
    await fill("incident", "2026-12-21");
    await submit();
    await openFromRegister(2);
    await click("go:claims");
    await click("claim");
    await fill("body", "I was at Mumbai from 8 PM to 10 PM.");
    await click("suggest");
    await p.waitForFunction(
      () => document.querySelector("[name=place]")?.value === "Mumbai",
    );
    await submit();
    await click("go:vault");
    await click("upload");
    await fill("device", "Phone 2");
    await p.selectOption("[name=linked]", "1");
    await p.setInputFiles('[name=files]',{name:'city.csv',mimeType:'text/csv',buffer:Buffer.from('timestamp,city\n2026-12-21 20:01,Delhi\n2026-12-21 20:10,Rampur')})
    await submit()
    await click('go:overview')
    await p.waitForSelector('#geo .areaPin i')
    assert.match(await p.locator('.inspector').innerText(),/Delhi/)
    assert.match(await p.locator('.separation').innerText(),/1,1\d\d.*Mumbai/)
    assert.equal(await p.evaluate(()=>points().length),1)
    await p.screenshot({path:'work/onlycity.png'})
    await click('upload')
    await p.selectOption('[name=linked]','1')
    await p.setInputFiles('[name=files]',[
      {name:'chat.txt',mimeType:'text/plain',buffer:Buffer.from('21/12/2026, 20:13 - Shreya: I am in Jaipur')},
      {name:'fix.csv',mimeType:'text/csv',buffer:Buffer.from('timestamp,lat,lon\n2026-12-21 20:26,23.0225,72.5714')}])
    await submit()
    await click('go:overview')
    await p.waitForSelector('#geo .mentionPin i')
    await p.locator('#geo .mentionPin i').click()
    await p.waitForSelector('.inspector:has-text("Jaipur")')
    assert.match(await p.locator('.pinKey').innerText(),/Coordinates.*Approx.*Mention.*Claim/s)
    await p.screenshot({path:'work/mixedpins.png'})
    await click('step:1')
    assert.equal(await p.evaluate(()=>eventAt(selected).lat),23.0225)
    assert.equal(await p.evaluate(()=>Object.values(liveMap._layers).filter(l=>l instanceof L.Polyline&&l.options.dashArray==='6 5').length),0)
    await p.setViewportSize({width:805,height:860})
    await click('menu')
    await p.locator('.leaflet-control-zoom-in').click()
    await p.locator('.leaflet-control-zoom-out').click()
    assert.deepEqual(errors,[])
    assert.deepEqual(external,[])
    console.log('OFFLINE CITY AND GPS TEST PASSED')

  } finally {
    await b.close();
  }
})();
