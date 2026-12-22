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
    await click("go:graph")
    await p.waitForSelector(".branch")
    await p.locator(".branch").first().click()
    await p.locator(".explore").click()
    await p.locator(".branch").first().click()
    await p.locator(".sourceRow").first().click()
    await p.waitForSelector("dialog pre")
    await click('close')
    await p.screenshot({path:'work/graph.png'})
    console.log('GRAPH PASSED')
    await click('go:assistant')
    await p.locator('#examples button').first().click()
    await p.waitForSelector('#answers .sourceRow')
    assert.match(await p.locator('#answers').innerText(),/Civic Square/)
    await p.locator('.sourceRow').first().click()
    await p.waitForSelector("dialog pre")
    await click('close')
    await p.fill('#askForm input','आखिरी कॉल कब आया')
    await p.click('#askForm button')
    await p.waitForSelector('#answers .sourceRow')
    await p.waitForSelector('#answers h2:text("Incoming call records")')
    assert.equal(await p.locator('#answers .sourceRow').count(),1)
    await p.screenshot({path:'work/assistant.png'})
    await p.fill('#askForm input','पैसे का भुगतान')
    await p.click('#askForm button')
    await p.waitForSelector('#answers h2:text("Receipts")')
    await p.fill('#askForm input','घर वापस')
    await p.click('#askForm button')
    await p.waitForSelector('#answers h2:text("Related records")')
    await p.locator('#examples button').nth(1).click()
    await p.waitForSelector('#answers h2:text("Potential conflicts")')
    console.log('ASSISTANT PASSED')
    await click('go:vault')
    await click('upload')
    await click('scan')
    const image=await p.evaluate(()=>{
      const canvas=document.createElement('canvas');canvas.width=850;canvas.height=440
      const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,850,440)
      ctx.font='32px Arial';ctx.fillStyle='black'
      ;['LAKE VIEW CAFE','Branch: Jaipur','18/12/2026  08:14 PM','Order 529','Grand Total: INR 650.00'].forEach((s,i)=>ctx.fillText(s,65,70+i*65))
      return canvas.toDataURL().split(',')[1]
    })
    await p.setInputFiles('[name=image]',{name:'receipt.png',mimeType:'image/png',buffer:Buffer.from(image,'base64')})
    await p.waitForSelector('[name=transcript]',{timeout:30000})
    console.log('OCR fields',await p.locator('[name=transcript]').inputValue(),await p.locator('[name=stamp]').inputValue())
    assert.match(await p.locator('[name=transcript]').inputValue(),/Jaipur/)
    assert.match(await p.locator('[name=stamp]').inputValue(),/20:14/)
    await fill('transcript','Reviewed cafe receipt')
    await p.screenshot({path:'work/scan.png'})
    await submit()
    await p.waitForSelector('text=receipt.png')
    await click('go:assistant')
    await p.locator('#examples button').last().click()
    await p.waitForSelector('#answers .sourceRow')
    await p.locator('.sourceRow').filter({hasText:'Reviewed cafe receipt'}).click()
    await p.waitForSelector('dialog pre')
    assert.match(await p.locator('dialog pre').innerText(),/Jaipur/)
    await click('close')
    const original=await p.evaluate(async()=>{const f=c.files.find(x=>x.name==='receipt.png');const r=await fetch('/api/cases/'+c.id+'/original/'+f.id);return btoa(String.fromCharCode(...new Uint8Array(await r.arrayBuffer())))})
    assert.equal(original,image)
    console.log('OCR AND ORIGINAL PASSED')
    if(await p.locator('dialog[open]').count()) await click('close')
    await click('go:vault')
    await click('upload')
    const extra=Buffer.from(await p.evaluate(()=>{
      const canvas=document.createElement('canvas')
      canvas.width=850
      canvas.height=440
      const ctx=canvas.getContext('2d')
      ctx.fillStyle='white'
      ctx.fillRect(0,0,850,440)
      ctx.fillStyle='black'
      ctx.font='32px Arial'
      ;['RIVER BOOKS','City: Delhi','18/12/2026  08:14 PM','Total: INR 120.00'].forEach((s,i)=>ctx.fillText(s,60,70+i*66))
      return canvas.toDataURL().split(',')[1]
    }),'base64')
    await p.setInputFiles('[name=files]',[
      {name:'network.csv',mimeType:'text/csv',buffer:Buffer.from('timestamp,SSID,city\n2026-12-18 21:01,Guest,Delhi')},
      {name:'checkout.png',mimeType:'image/png',buffer:extra}
    ])
    await p.waitForSelector('[name=image1_transcript]',{timeout:45000})
    assert.equal(await p.locator('[name=image1_category]').inputValue(),'Receipt')
    assert.match(await p.locator('[name=image1_stamp]').inputValue(),/20:14/)
    assert.equal(await p.locator('dialog form').evaluate(form=>form.checkValidity()),false)
    await p.check('#imageReview input[type=checkbox]')
    await submit()
    await p.waitForSelector('text=checkout.png')
    assert(await p.getByText('Wi-Fi (inferred)',{exact:true}).count())
    const stored=await p.evaluate(async()=>{
      const f=c.files.find(x=>x.name==='checkout.png')
      const r=await fetch('/api/cases/'+c.id+'/original/'+f.id)
      return btoa(String.fromCharCode(...new Uint8Array(await r.arrayBuffer())))
    })
    assert.equal(stored,extra.toString('base64'))
    console.log('MIXED UPLOAD PASSED')
    await click('upload')
    await p.setInputFiles('[name=files]',[
      {name:'memo.eml',mimeType:'message/rfc822',buffer:Buffer.from('From: mira@example.invalid\nSubject: Meeting\n\nLotus Plaza <script>alert(1)</script>')},
      {name:'calls.xml',mimeType:'text/xml',buffer:Buffer.from('<smses><sms address="555" type="1" date="1797604200000" body="Bring the key"/></smses>')},
      process.argv[3]
    ].map(f=>typeof f==='string'?{name:'camera.avi',mimeType:'video/x-msvideo',buffer:require('fs').readFileSync(f)}:f))
    await fill('frameInterval','1')
    await fill('videoStart','2026-12-18T20:00:00')
    await p.locator('dialog [type=submit]').click()
    await p.waitForSelector('text=camera.avi',{timeout:85000})
    await p.locator('tr').filter({hasText:'camera.avi'}).getByText('Details').click()
    await p.locator('.keyrecord button').click()
    await p.waitForSelector('dialog .extracted')
    assert.match(await p.locator('dialog').innerText(),/DELHI 1234/)
    await click('close')
    await click('search')
    await p.fill('#find','Lotus Plaza')
    await p.locator('#matches button').first().click()
    assert.match(await p.locator('dialog').innerText(),/Excluded from timeline/)
    assert.equal(await p.locator('dialog script').count(),0)
    await click('close')
    console.log('VIDEO, SMS AND UNDATED EMAIL PASSED')
    assert.deepEqual(errors,[])
    assert.deepEqual(external,[])

  } finally {
    await b.close();
  }
})();
