import asyncio, datetime as dt, json, re, sys
from playwright.async_api import async_playwright
PART=sys.argv[1] if len(sys.argv)>1 else ""   # oracle, layout or rest; blank runs everything
URL="http://localhost:8765/"
T=json.load(open("test_codes.json"))   # written by tests/make_test_site.py
CODES,KEYS,B=T["codes"],T["keys"],T["rota"]
fails=[]; passes=0; outside=[]
def ok(c,msg):
    global passes
    if c: passes+=1
    else: fails.append(msg); print("FAIL:",msg)
async def newpage(b,iso,w=430,h=1000,me=None,sw="block"):
    ctx=await b.new_context(viewport={"width":w,"height":h},timezone_id="Europe/London",service_workers=sw,reduced_motion="no-preference")
    await ctx.route(re.compile(r"https://(?!wa\.me).*"),lambda r:(outside.append(r.request.url),r.abort())[1])
    pg=await ctx.new_page(); errs=[]
    pg.on("pageerror",lambda e:errs.append("pageerror "+str(e)))
    pg.on("console",lambda m:errs.append("console "+m.text) if m.type=="error" and "fonts" not in m.text and "Failed to load resource" not in m.text else None)
    await pg.clock.install(time=dt.datetime.fromisoformat(iso))
    if me: await ctx.add_init_script(f"try{{if(!sessionStorage.seeded){{sessionStorage.seeded=1;localStorage.setItem('ff_key','{KEYS[me]}')}}}}catch(e){{}}")
    await pg.goto(URL); await pg.clock.run_for(300)
    await pg.wait_for_selector('#sw' if me else '#cf',timeout=8000); await pg.wait_for_function("()=>lastSync>0||offline")
    return ctx,pg,errs
ORACLE="""()=>{ // independent re-implementation of who is on the floor right now
 const out=[];const toM=t=>+t.slice(0,2)*60+ +t.slice(3);
 for(const s of (BAKED.shifts[nowKey]||[])){
  if((s.t=='f'||s.t=='r')&&toM(s.a)<=nowMin&&nowMin<toM(s.b))out.push(s.id);
  else if(s.t=='k'&&toM(s.a)<=nowMin&&nowMin<toM(s.a)+15)out.push(s.id)}
 return [...new Set(out)].sort()}"""
NEXT_ORACLE="""()=>{const toM=t=>+t.slice(0,2)*60+ +t.slice(3);
 const f=(BAKED.shifts[nowKey]||[]).filter(s=>s.t=='f'&&toM(s.a)>nowMin);
 if(!f.length)return[];const lo=Math.min(...f.map(s=>toM(s.a)));return[...new Set(f.filter(s=>toM(s.a)==lo).map(s=>s.id))].sort()}"""
async def main():
    async with async_playwright() as p:
        b=await p.chromium.launch(executable_path=__import__("os").environ.get("CHROME","/usr/bin/google-chrome"),args=["--no-sandbox"])
        ids=[x['id'] for x in B['people']]
        days=sorted(B['shifts']); times=["05:20","06:00","09:00","12:23","14:30","19:30","21:59","22:05","23:30"]
        if PART in ('','oracle'):
            # T1/T2: every date, several times, picker screen -> oracle + no errors
            ctx,pg,errs=await newpage(b,days[0]+"T06:00:00",me="tom")
            n=0
            for k in days:
                for t in times:
                    await pg.clock.set_fixed_time(dt.datetime.fromisoformat(f"{k}T{t}:00"))
                    res=await pg.evaluate("()=>{tick();const d=document.createElement('div');d.innerHTML=onNowCard();return {on:onShiftNow().on.map(s=>s.id).sort(),card:d.textContent}}")
                    exp=await pg.evaluate(ORACLE)
                    nxt=await pg.evaluate("()=>onShiftNow().next.map(s=>s.id).sort()")
                    nexp=await pg.evaluate(NEXT_ORACLE)
                    ok(nxt==nexp,f"next-up mismatch {k} {t}: app {nxt} vs oracle {nexp}")
                    ok(('Nobody else today' in res['card'])==(not nexp),f"'Nobody else today' wrong {k} {t}")
                    n+=1
                    ok(res['on']==exp,f"on-shift mismatch {k} {t}: app {res['on']} vs oracle {exp}")
            print("T2 oracle checks:",n); ok(not errs,f"errors in on-shift check: {errs[:3]}"); await ctx.close()
        if PART in ('','layout'):
            # T3: every person x every day: renders without error, no overflow, widths
            for w in (320,375,430):
                ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",w=w,me='peter')
                for pid in ids:
                    await pg.evaluate(f"()=>{{me='{pid}';LAST='';}}")
                    for k in days[::3]:
                        await pg.clock.set_fixed_time(dt.datetime.fromisoformat(f"{k}T12:23:00"))
                        ov=await pg.evaluate(f"()=>{{tick();sel='{k}';render();const de=document.documentElement;return [de.scrollWidth,innerWidth,document.querySelectorAll('.tg').length,document.querySelectorAll('.card h2').length]}}")
                        ok(ov[0]<=ov[1],f"horizontal overflow {w}px {pid} {k}: {ov}")
                ok(not errs,f"errors at {w}: {errs[:3]}"); await ctx.close()
            print("T3 done")
        if PART in ('','rest'):
            # T4: manager overview only for the manager and owner
            for pid in ids:
                ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me=pid)
                ok(await pg.evaluate("()=>me")==pid,f"code opened the wrong person for {pid}")
                hasm=await pg.evaluate("()=>[...document.querySelectorAll('.card h2')].map(x=>x.innerText)")
                ok(('Manager overview' in hasm)==(pid in ('peter','aaron')),f"manager card visibility wrong for {pid}: {hasm}")
                ok('Team this week' not in hasm,f"week grid still shown to {pid}")
                await ctx.close()
            # manager card sits below everything staff see
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='peter')
            ok(await pg.evaluate("()=>{const a=document.querySelector('.times').getBoundingClientRect().top,m=document.querySelector('#mgr').getBoundingClientRect().top,h=document.querySelector('.hero').getBoundingClientRect().top;return h<a&&a<m}"),'manager card not below the staff view')
            await ctx.close()
            # manager and owner open on today: on now, who follows, everyone on today's rota (independent check), today's classes; no week grid
            for pid in ('peter','aaron'):
                ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",w=375,me=pid)
                for k,t in (("2026-12-21","05:00"),("2026-12-21","09:10"),("2026-12-21","12:23"),("2026-12-21","18:00"),("2026-12-21","22:05"),("2026-12-21","23:30"),("2026-12-25","10:00"),("2026-12-26","08:45")):
                    await pg.clock.set_fixed_time(dt.datetime.fromisoformat(f"{k}T{t}:00"))
                    v=await pg.evaluate("()=>{tick();sel=nowKey;render();const y=q=>document.querySelector(q).getBoundingClientRect().top;return {on:document.querySelectorAll('.td b').length,later:[...document.querySelectorAll('.td .lt:not(.at) span:first-child')].map(x=>x.innerText).sort(),cls:document.querySelectorAll('.cr').length,live:document.querySelectorAll('.cr.on').length,rows:[...document.querySelectorAll('.tdr .row')].map(x=>x.innerText.replace(/\\s+/g,' ')),days:document.querySelectorAll('.day:not(.tdr),.tg').length,order:y('.td')<y('.tdr')&&y('.tdr')<y('.cls')&&y('.cls')<y('.strip')&&y('.strip')<y('.times'),ov:document.documentElement.scrollWidth<=innerWidth}}")
                    nm=lambda i: 'You' if i==pid else next(x['n'] for x in B['people'] if x['id']==i)
                    exp=sorted(nm(i) for i in await pg.evaluate(NEXT_ORACLE))
                    sh=B['shifts'].get(k,[]); f12=lambda s:f"{(int(s[:2])+11)%12+1}{'' if s[3:]=='00' else ':'+s[3:]}{'am' if int(s[:2])<12 else 'pm'}"
                    order=list(dict.fromkeys(s['id'] for s in sorted(sh,key=lambda s:s['a'])))
                    ok([x.split(' ')[0] for x in v['rows']]==[nm(i) for i in order],f"{pid} today's rota order wrong at {k} {t}: {v['rows']}")
                    ok(all(f12(s['a']) in next(x for x in v['rows'] if x.startswith(nm(s['id']))) and (s['t']=='k' or f12(s['b']) in next(x for x in v['rows'] if x.startswith(nm(s['id'])))) for s in sh),f"{pid} today's times wrong at {k} {t}: {v['rows']}")
                    on=await pg.evaluate(ORACLE)
                    live=sum(c['a']<=t<c['b'] for c in B['classes'][k])
                    ok(v['later']==exp and v['on']==len(on),f"{pid} today card wrong at {k} {t}: {v} expected {on} then {exp}")
                    ok(v['cls']==len(B['classes'][k]) and v['live']==live and v['days']==0 and v['order'] and v['ov'],f"{pid} opening view wrong at {k} {t}: {v}")
                await pg.clock.set_fixed_time(dt.datetime.fromisoformat("2026-12-21T12:23:00")); await pg.evaluate("()=>{tick();sel=nowKey;render()}")
                await pg.click('.chip >> nth=2'); v=await pg.evaluate("()=>[document.querySelectorAll('.day').length,document.querySelectorAll('.cls').length,document.querySelector('.day:not(.tdr) h3').innerText]")
                ok(v[:2]==[2,2] and '23' in v[2],f"{pid} another day did not open: {v}")
                await pg.click('.chip >> nth=0'); ok(await pg.evaluate("()=>document.querySelectorAll('.day').length")==1,f"{pid} tapping today did not close the other day")
                ok(not errs,f"{pid} errors {errs[:2]}"); await ctx.close()
            # T5: quiet refresh keeps DOM, no replayed animation
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='tom')
            await pg.evaluate("()=>{window.__mark=document.querySelector('.hero');}")
            await pg.evaluate("()=>refresh()")
            same=await pg.evaluate("()=>window.__mark===document.querySelector('.hero')"); ok(same,"refresh() replaced DOM although nothing changed")
            await pg.clock.set_fixed_time(dt.datetime.fromisoformat("2026-12-21T12:24:30"))
            await pg.evaluate("()=>refresh()")
            cls=await pg.evaluate("()=>app.className"); ok(cls=='quiet',"refresh not quiet: "+cls)
            await pg.click(".chip >> nth=2"); ok(await pg.evaluate("()=>app.className")=='quiet',"chip tap not quiet")
            await ctx.close()
            # T7: day rollover
            ctx,pg,errs=await newpage(b,"2026-12-21T23:59:00",me='tom')
            await pg.evaluate("()=>{sel=nowKey}")
            await pg.clock.set_fixed_time(dt.datetime.fromisoformat("2026-12-22T00:01:00")); await pg.evaluate("()=>refresh()")
            ok(await pg.evaluate("()=>sel")=='2026-12-22',"sel did not roll over at midnight"); await ctx.close()
            # T8: holiday block expiry
            for iso,exp in (("2026-12-20T12:00:00",True),("2027-01-03T12:00:00",True),("2027-01-04T12:00:00",False)):
                ctx,pg,errs=await newpage(b,iso,me='tom'); has=await pg.evaluate("()=>!!document.querySelector('.times .wish')")
                ok(has==exp,f"holiday block at {iso}: {has}"); await ctx.close()
            # T9: rel() wording + gym status edges
            ctx,pg,errs=await newpage(b,"2026-12-21T12:00:00",me='tom')
            r=await pg.evaluate("()=>[rel({k:'2026-12-22',s:{a:'12:00',b:'13:00'},live:false}),rel({k:'2026-12-23',s:{a:'12:00',b:'13:00'},live:false}),rel({k:'2026-12-22',s:{a:'11:00',b:'13:00'},live:false})]")
            ok(r[0]=='Starts in 1 day' and r[1]=='Starts in 2 days',f"rel wording {r}")
            for iso,exp in (("2026-12-21T05:29:00",False),("2026-12-21T05:30:00",True),("2026-12-21T21:59:00",True),("2026-12-21T22:00:00",False),("2026-12-25T10:00:00",False),("2026-12-24T14:00:00",False),("2026-12-24T13:59:00",True)):
                await pg.clock.set_fixed_time(dt.datetime.fromisoformat(iso)); o=await pg.evaluate("()=>{tick();return gymStatus()}")
                ok(o['open']==exp,f"gymStatus at {iso}: {o}")
            await ctx.close()
            # T10: offline via service worker
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='tom',sw="allow")
            await pg.evaluate("()=>navigator.serviceWorker.ready.then(()=>1)"); await pg.wait_for_timeout(1500)
            await ctx.set_offline(True); await pg.reload(); await pg.wait_for_selector('.hero')
            txt=await pg.inner_text("#app"); ok("Tom" in txt and await pg.evaluate("()=>document.querySelector('.logo').complete&&document.querySelector('.logo').naturalWidth>0"),"offline load/logo failed")
            await ctx.close()
            # refresh button
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='tom',sw="allow")
            await pg.wait_for_timeout(1200)
            async with pg.expect_navigation(timeout=8000): await pg.click('#rf')
            await pg.wait_for_selector('.hero')
            ok('Tom' in await pg.inner_text('h1'),'refresh lost the chosen person'); await ctx.close()
            # class teachers: who is on now and next, studio classes only, opening times, and no shift rota
            for pid,nm in (('tommy','Tommy'),('caitlin','Caitlin')):
                ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",w=375,me=pid)
                ok(nm in await pg.inner_text('h1'),f"{pid} greeted wrongly")
                v=await pg.evaluate("()=>({hero:document.querySelectorAll('.hero').length,day:document.querySelectorAll('.day').length,stats:document.querySelectorAll('.stats').length,now:document.querySelector('.onnow').innerText,times:!!document.querySelector('.times'),rows:document.querySelectorAll('.cr').length,cls:document.querySelector('.cls').innerText,mine:document.querySelectorAll('.cw.me').length,dots:document.querySelectorAll('.chip.work').length})")
                ok((v['hero'],v['day'],v['stats'])==(0,0,0),f"{pid} shown shift cards: {v}")
                ok('is on shift now until' in v['now'] and 'next from' in v['now'],f"{pid} on-now bar wrong: {v['now']}")
                ok(v['times'] and v['rows']==2 and 'Reformer' not in v['cls'],f"{pid} classes or times wrong: {v}")
                ok(v['mine']==(1 if pid=='tommy' else 0) and v['dots']==3,f"{pid} own classes not marked: {v}")
                await pg.click('.chip >> nth=4'); ok('closed' in await pg.inner_text('.cls'),f"{pid} Christmas Day not shown as closed")
                await pg.click('#nx'); ok(await pg.evaluate("()=>document.querySelectorAll('.cr').length")==2,f"{pid} next week failed")
                ok(not errs,f"{pid} errors {errs[:2]}"); await ctx.close()
            # WhatsApp: managers can message whoever is on now, next, or on a day's rota; nobody else can reach a number
            for pid in ids:
                ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",w=320,me=pid); mg=pid in ('peter','aaron')
                v=await pg.evaluate("()=>({n:Object.keys(TEL).length,card:[...document.querySelectorAll('.td .wa')].map(x=>x.getAttribute('aria-label')+' '+x.href),rows:[...document.querySelectorAll('.tdr .wa')].map(x=>x.getAttribute('aria-label').split(' ')[1]),small:[...document.querySelectorAll('.wa')].filter(x=>{const r=x.getBoundingClientRect();return r.width<40||r.height<40}).length,ov:document.documentElement.scrollWidth<=innerWidth})")
                ok(v['ov'] and v['small']==0,f"{pid} WhatsApp buttons overflow or too small: {v}")
                if not mg: ok('treatment room' not in (await pg.inner_text('#app')).lower(),f"{pid} shown the treatment room line")
                if not mg: ok(v['n']==0 and not v['card'] and not v['rows'],f"{pid} can reach phone numbers: {v}")
                else:
                    who=await pg.evaluate(ORACLE)+await pg.evaluate(NEXT_ORACLE); names={x['id']:x['n'] for x in B['people']}
                    want=[f"Message {names[i]} on WhatsApp https://wa.me/447700900{ids.index(i):03}" for i in who+['alexiya'] if i not in (pid,'lauren')]   # Alexia is always there, in the treatment room
                    ok(v['card']==want,f"{pid} WhatsApp links wrong: {v['card']} vs {want}")
                    ok('Alexia' in (await pg.inner_text('.td')).split('TREATMENT ROOM')[-1],f"{pid} treatment room line missing")
                    ok(sorted(v['rows'])==sorted({names[s['id']] for s in B['shifts']['2026-12-21'] if s['id'] not in (pid,'lauren')}),f"{pid} rota WhatsApp links wrong: {v['rows']}")
                ok('7700900' not in await pg.evaluate("()=>JSON.stringify(BAKED)+JSON.stringify(SEALED)"),f"number readable for {pid}"); await ctx.close()
            # the owner has no shifts, so no cards about his own; the manager's own next shift comes first
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='aaron'); ok(await pg.evaluate("()=>document.querySelectorAll('.hero,.stats').length")==0,'owner shown own-shift cards'); await ctx.close()
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='peter'); ok(await pg.evaluate("()=>{const y=q=>document.querySelector(q).getBoundingClientRect().top;return y('.hero')<y('.td')&&y('.td')<y('.tdr')}"),'manager own shift not first'); await ctx.close()
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='amber')
            ok(await pg.evaluate("()=>!!document.querySelector('.onnow')&&!!document.querySelector('.hero')"),'front desk staff lost the on-now bar'); await ctx.close()
            # T11: codes. Nothing about staff is readable before a code is entered.
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",w=375)
            src=await pg.content()
            # 'Peter' is left out because the screen itself says to ask Peter
            ok(not any(re.search(rf"\b{x['n']}\b",src) for x in B['people'] if x['id']!='peter'),"a staff name is readable before unlocking")
            ok(await pg.evaluate("()=>BAKED===null&&R===null"),"rota available before unlocking")
            ok(await pg.evaluate("()=>document.documentElement.scrollWidth<=innerWidth"),"code screen overflows")
            await pg.click('#cf button'); ok('Type the code' in await pg.inner_text('#cmsg'),'empty code not handled')
            await pg.fill('#code','AAAAA-AAAAA'); await pg.click('#cf button')
            await pg.wait_for_function("()=>document.querySelector('#cmsg').innerText.includes('not right')")
            ok(await pg.evaluate("()=>R===null&&!localStorage.getItem('ff_key')"),'wrong code unlocked something')
            await pg.fill('#code',' '+CODES['alexiya'].lower().replace('-',' ')+' '); await pg.click('#cf button')
            await pg.wait_for_selector('.hero'); ok('Alexia' in await pg.inner_text('h1'),'right code opened the wrong person')
            await pg.reload(); await pg.wait_for_selector('.hero'); ok('Alexia' in await pg.inner_text('h1'),'code not remembered')
            pg.once('dialog',lambda d:asyncio.ensure_future(d.dismiss())); await pg.click('#sw')
            ok('Alexia' in await pg.inner_text('h1'),'cancelled sign-out still signed out')
            pg.once('dialog',lambda d:asyncio.ensure_future(d.accept())); await pg.click('#sw'); await pg.wait_for_selector('#cf')
            await pg.reload(); await pg.wait_for_selector('#cf'); ok(await pg.evaluate("()=>R===null"),'still open after sign-out')
            ok(not errs,f"errs {errs[:2]}"); await ctx.close()
            # T12: someone leaves. A phone that was signed in is shut out by the next update; everyone else carries on.
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='dylan')
            await ctx.route(re.compile(r'.*/rota\.json.*'),lambda r:r.fulfill(path='revoked.json',content_type='application/json'))
            await pg.reload(); await pg.wait_for_selector('#cf')
            ok('no longer works' in await pg.inner_text('.sub'),'leaver not told the code stopped'); ok(await pg.evaluate("()=>R===null&&!localStorage.getItem('ff_key')"),'leaver still has access')
            await pg.fill('#code',CODES['dylan']); await pg.click('#cf button')
            await pg.wait_for_function("()=>document.querySelector('#cmsg').innerText.includes('not right')"); await ctx.close()
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='tom')
            await ctx.route(re.compile(r'.*/rota\.json.*'),lambda r:r.fulfill(path='revoked.json',content_type='application/json'))
            await pg.reload(); await pg.wait_for_selector('.hero'); ok('Tom' in await pg.inner_text('h1'),'cancelling one code affected someone else'); await ctx.close()
            # T13: opening from the saved copy, live updates, and no signal
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='tom')
            ok(await pg.evaluate("()=>!!localStorage.getItem('ff_rota')&&!localStorage.getItem('ff_rota').includes('Dylan')"),'saved copy missing or readable')
            gate=asyncio.Event()
            async def slow(r): await gate.wait(); await r.continue_()
            await ctx.route(re.compile(r'.*/rota\.json.*'),slow)
            await pg.reload(); await pg.wait_for_selector('.hero',timeout=3000); ok('Tom' in await pg.inner_text('h1'),'did not open from the saved copy while the network was slow'); gate.set()
            await pg.wait_for_function("()=>lastSync>0"); await ctx.unroute(re.compile(r'.*/rota\.json.*'))
            await ctx.close()
            # a leaver whose app is already open is shut out when the next rota arrives, without closing it
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='dylan'); await pg.wait_for_selector('.hero')
            await ctx.route(re.compile(r'.*/rota\.json.*'),lambda r:r.fulfill(path='revoked.json',content_type='application/json'))
            await pg.evaluate("()=>update()"); await pg.wait_for_selector('#cf'); ok(await pg.evaluate("()=>R===null&&!localStorage.getItem('ff_key')"),'open app kept a leaver signed in'); await ctx.close()
            # a changed rota reaches an open app and is pointed out
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='dylan'); await pg.wait_for_selector('.hero')
            await ctx.route(re.compile(r'.*/rota\.json.*'),lambda r:r.fulfill(path='changed.json',content_type='application/json'))
            await pg.evaluate("()=>update()"); await pg.wait_for_selector('.banner'); ok('11am' in await pg.inner_text('.banner'),'changed shift not pointed out: '+await pg.inner_text('.banner')); ok(not errs,f"live update errors {errs[:2]}"); await ctx.close()
            # T14: days that only come into view, or months that open or close, are not changes; real changes always are
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='tom'); await pg.wait_for_selector('.hero')
            r=await pg.evaluate("""()=>{const o={},J=JSON.parse(JSON.stringify(R)),D=Object.keys(J.shifts).sort().filter(k=>k>nowKey&&J.shifts[k].some(s=>s.id==me)),S='ff_sig_'+me,T='ff_to_'+me,today=nowKey;
              const cut=t=>{const c=JSON.parse(JSON.stringify(J));c.to=t;for(const k in c.shifts)if(k>t)delete c.shifts[k];return c},mid=D[Math.floor(D.length/2)],last=D[D.length-1],clear=()=>{localStorage.removeItem(S);localStorage.removeItem(T)};
              o.days=D.length;clear();R=cut(J.to);changes();const now=NOW;nowKey=D[8];NOW=new Date(D[8]+'T12:00');o.roll=changes().length;nowKey=today;NOW=now;
              R=cut(mid);o.close=changes().length;R=cut(J.to);o.open=changes().length;
              R.shifts[last].find(s=>s.id==me).a='10:07';o.edit=changes();ackChanges();o.ack=changes().length;
              R.shifts[last]=R.shifts[last].filter(s=>s.id!=me);o.gone=changes();
              clear();R=cut(J.to);const w=sigNow();for(const k in w)if(k>mid)delete w[k];localStorage.setItem(S,JSON.stringify(w));o.older=changes().length;o.olderAgain=changes().length;
              clear();localStorage.setItem(S,JSON.stringify(w));R.shifts[D[0]]=R.shifts[D[0]].filter(s=>s.id!=me);o.olderReal=changes().length;return o}""")
            ok(r['days']>5 and [r[k] for k in('roll','close','open','ack','older','olderAgain')]==[0]*6,f'false rota change: {r}')
            ok(len(r['edit'])==1 and '10:07' in r['edit'][0] and len(r['gone'])==1 and 'removed' in r['gone'][0] and r['olderReal']==1,f'real rota change missed: {r}')
            ok(not errs,f"changes errs {errs[:2]}"); await ctx.close()
            # signal drops or the server misbehaves: nobody is signed out and the rota stays up
            for how in ('abort','500','rubbish'):
                ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='tom'); await pg.wait_for_selector('.hero')
                await ctx.route(re.compile(r'.*/rota\.json.*'),(lambda r:r.abort()) if how=='abort' else (lambda r:r.fulfill(status=500,body='x')) if how=='500' else (lambda r:r.fulfill(body='<html>')))
                await pg.reload(); await pg.wait_for_selector('.hero'); await pg.wait_for_function("()=>offline"); 
                await pg.click('#rf'); await pg.wait_for_function("()=>!document.querySelector('#rf').disabled")
                ok(await pg.evaluate("()=>!!R&&!!localStorage.getItem('ff_key')") and 'No signal' in await pg.inner_text('.foot'),f"{how}: lost the rota or did not say there is no signal"); await ctx.close()
            # signed in on an older version, first open has no signal: keep the code and say so
            ctx,pg,errs=await newpage(b,"2026-12-21T12:23:00",me='tom'); await pg.wait_for_selector('.hero')
            await ctx.route(re.compile(r'.*/rota\.json.*'),lambda r:r.abort()); await pg.evaluate("()=>localStorage.removeItem('ff_rota')"); await pg.reload()
            await pg.wait_for_function("()=>document.querySelector('h1')&&document.querySelector('h1').innerText.includes('No signal')"); ok(await pg.evaluate("()=>!!localStorage.getItem('ff_key')"),'code forgotten when offline'); await ctx.close()
        await b.close()
asyncio.run(main()); ok(not outside,f"app contacted another site: {outside[:3]}"); print(f"\nPASS {passes}  FAIL {len(fails)}")
for f in fails[:30]: print(" -",f)
raise SystemExit(bool(fails))
