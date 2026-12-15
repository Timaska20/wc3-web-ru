const { chromium } = await import(process.env.PLAYWRIGHT_CORE_MODULE || 'playwright-core');
import { fileURLToPath } from 'node:url';
import { createServer } from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
const base=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const server=createServer((req,res)=>{const file=path.resolve(base,decodeURIComponent(new URL(req.url,'http://localhost').pathname).slice(1)||'index.html');if(!file.startsWith(base+path.sep)){res.writeHead(403).end();return}try{let data=fs.readFileSync(file);res.writeHead(200,{'content-type':file.endsWith('.js')?'text/javascript':'text/html'});res.end(data)}catch{res.writeHead(404).end()}});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const errors=[];
function memory() {if(!fs.existsSync('/proc/meminfo')) return null;const mem=fs.readFileSync('/proc/meminfo','utf8');return Object.fromEntries([...mem.matchAll(/^(MemAvailable|SwapFree):\s+(\d+)\s+kB/gm)].map(m=>[m[1],+m[2]]))}
const guard=process.env.WC3_TEST_MEMORY_GUARD==='1';const before=guard?memory():null;if(before&&(before.MemAvailable<900*1024||before.SwapFree<500*1024)){console.error('Not enough free memory for browser smoke',before);server.close();process.exit(1)}
const options={headless:true,args:process.env.CHROMIUM_NO_SANDBOX==='1'?['--no-sandbox']:[]};if(process.env.CHROMIUM_EXECUTABLE)options.executablePath=process.env.CHROMIUM_EXECUTABLE;
const browser=await chromium.launch(options);
const monitor=setInterval(()=>{const m=guard?memory():null;if(m&&(m.MemAvailable<700*1024||m.SwapFree<350*1024)){console.error('Guard stopping only the test browser',m);void browser.close()}},1000);
const deadline=setTimeout(()=>{console.error('Browser smoke timed out');void browser.close()},60000);
const context=await browser.newContext({viewport:{width:1024,height:768}});const page=await context.newPage();
page.on('pageerror',e=>errors.push(e.message));
await page.route('**/*',route=>{let u=new URL(route.request().url());return u.hostname==='127.0.0.1'&&u.port===String(server.address().port)?route.continue():route.abort()});
function ok(condition, message){if(!condition)throw new Error(message);console.log('PASS',message)}
try{
 await page.goto(`http://127.0.0.1:${server.address().port}/`);await page.evaluate(()=>{document.getElementById('resources').hidden=true;document.getElementById('browser-controls').hidden=false;window.__sdl=[];['keydown','keyup','keypress'].forEach(type=>window.addEventListener(type,e=>window.__sdl.push(type+':'+e.code)));});
 await page.click('#canvas',{position:{x:100,y:100}});await page.keyboard.down('KeyA');await page.click('#keyboard-toggle');
 ok(await page.evaluate(()=>JSON.stringify(window.__sdl.filter(e=>!e.startsWith('keypress:')))===JSON.stringify(['keydown:KeyA','keyup:KeyA'])),'held key is released when browser takes keyboard');
 const result=await page.evaluate(()=>{let before=window.__sdl.length;let e=new KeyboardEvent('keydown',{key:'b',code:'KeyB',bubbles:true,cancelable:true});document.getElementById('canvas').dispatchEvent(e);return {defaultPrevented:e.defaultPrevented,before,after:window.__sdl.length}});
 ok(!result.defaultPrevented&&result.before===result.after,'released keyboard keeps browser default and does not reach SDL');
 const f12=await page.evaluate(()=>{let target=document.getElementById('keyboard-toggle');let reached=false;target.addEventListener('keydown',()=>{reached=true},{once:true});let e=new KeyboardEvent('keydown',{key:'F12',code:'F12',bubbles:true,cancelable:true});target.dispatchEvent(e);return {reached,defaultPrevented:e.defaultPrevented};});
 ok(f12.reached&&!f12.defaultPrevented,'toolbar receives key events and F12 is not prevented');
 await page.keyboard.up('KeyA');await page.focus('#keyboard-toggle');await page.keyboard.press('Enter');
 ok(await page.getAttribute('#keyboard-toggle','aria-pressed')==='true','focused toolbar button activates using Enter');
 await page.keyboard.press('KeyC');
 ok(await page.evaluate(()=>window.__sdl.filter(e=>!e.startsWith('keypress:')).slice(-2).join(',')==='keydown:KeyC,keyup:KeyC'),'returning keyboard sends events to SDL');
 await page.click('#fullscreen-toggle');await page.waitForFunction(()=>document.fullscreenElement===document.documentElement);ok(await page.isVisible('#browser-controls'),'page fullscreen keeps controls visible');
 await page.click('#fullscreen-toggle');await page.waitForFunction(()=>!document.fullscreenElement);
 await page.evaluate(()=>{let b=document.createElement('button');b.id='canvas-fs-test';b.textContent='test';document.body.appendChild(b);b.onclick=()=>document.getElementById('canvas').requestFullscreen()});
 await page.click('#canvas-fs-test');await page.waitForFunction(()=>document.fullscreenElement===document.documentElement);ok(await page.isVisible('#browser-controls'),'canvas SDL request goes fullscreen on page');
 await page.click('#fullscreen-toggle');await page.waitForFunction(()=>!document.fullscreenElement);
 await page.evaluate(()=>{let b=document.createElement('button');b.id='wrapper-fs-test';b.textContent='test';document.body.appendChild(b);b.onclick=()=>{let c=document.getElementById('canvas');document.addEventListener('fullscreenchange',function change(){let wrapper=c.parentNode;if(document.fullscreenElement===wrapper) return;wrapper.parentNode.insertBefore(c,wrapper);wrapper.parentNode.removeChild(wrapper);document.removeEventListener('fullscreenchange',change)});let w=document.createElement('div');w.id='emscripten-wrapper';c.parentNode.insertBefore(w,c);w.appendChild(c);w.requestFullscreen()}});
 await page.click('#wrapper-fs-test');await page.waitForFunction(()=>document.fullscreenElement?.id==='emscripten-wrapper'&&document.fullscreenElement.contains(document.getElementById('browser-controls'))&&document.fullscreenElement.contains(document.getElementById('movie')));
 ok(await page.evaluate(()=>document.fullscreenElement.contains(document.getElementById('browser-controls'))&&document.fullscreenElement.contains(document.getElementById('movie'))),'dynamic Emscripten wrapper keeps toolbar and movie inside fullscreen');
 await page.click('#fullscreen-toggle');await page.waitForFunction(()=>!document.fullscreenElement&&!document.getElementById('emscripten-wrapper'));
 ok(await page.evaluate(()=>document.body.contains(document.getElementById('canvas'))&&document.body.contains(document.getElementById('browser-controls'))&&document.body.contains(document.getElementById('movie'))),'wrapper exit restores canvas, toolbar and movie');
 await page.evaluate(()=>{document.documentElement.requestFullscreen=()=>Promise.reject(new Error('denied'))});await page.click('#fullscreen-toggle');await page.waitForFunction(()=>document.getElementById('browser-controls-status').textContent.includes('Не удалось'));ok(true,'fullscreen denial is shown to the user');
 await page.evaluate(()=>document.getElementById('canvas').requestFullscreen());await page.waitForTimeout(50);
 ok(errors.length===0,'no uncaught JavaScript errors');
} finally {clearInterval(monitor);clearTimeout(deadline);await context.close().catch(()=>{});await browser.close().catch(()=>{});await new Promise(r=>server.close(r))}
