const { chromium } = await import(process.env.PLAYWRIGHT_CORE_MODULE || 'playwright-core');
import { mkdtemp, mkdir, writeFile, rm } from 'node:fs/promises';
import { createReadStream } from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const web=root;
const fixture=await mkdtemp(path.join(os.tmpdir(),'wc3-resource-test-'));
const mirror=path.join(fixture,'gamedata'), invalid=path.join(fixture,'invalid');
await mkdir(path.join(mirror,'ui'),{recursive:true});await mkdir(path.join(mirror,'maps','sub'),{recursive:true});await mkdir(path.join(mirror,'.stage'),{recursive:true});await mkdir(invalid);
await writeFile(path.join(invalid,'unrelated.txt'),'invalid');
// The upstream prepare-data.sh does not create maps.index.txt; the importer
// must derive it from the selected map archives.
await writeFile(path.join(mirror,'b64.index.txt'),'ui/localized.txt\n');
await mkdir(path.join(mirror,'ui','framedef'),{recursive:true});await writeFile(path.join(mirror,'ui','framedef','globalstrings.fdf'),'synthetic menu strings');
await writeFile(path.join(mirror,'ui','localized.txt'),'Привет');await writeFile(path.join(mirror,'ui','localized.txt.b64'),Buffer.from('Привет').toString('base64'));
await writeFile(path.join(mirror,'ui','texture.dds'),Buffer.from([68,68,83,32,255,128,0]));
await mkdir(path.join(mirror,'sound'),{recursive:true});await writeFile(path.join(mirror,'sound','effect.wav'),Buffer.from('RIFFtestWAVE'));
await writeFile(path.join(mirror,'sound','priority.wav'),Buffer.from('RIFFtestWAVE'));await writeFile(path.join(mirror,'sound','priority.ogg'),Buffer.from('exact'));
await writeFile(path.join(mirror,'maps','demo.w3x'),Buffer.from([0,1,127,128,255]));await writeFile(path.join(mirror,'.stage','unwanted.dat'),'not imported');
await writeFile(path.join(mirror,'maps','sub','Alpha.W3M'),'map2');
await writeFile(path.join(mirror,'maps','not-a-map.txt'),'not a map');
const escaped=[];const mime={'.html':'text/html; charset=utf-8','.js':'application/javascript','.wasm':'application/wasm'};
const server=http.createServer((req,res)=>{const pathname=new URL(req.url,'http://127.0.0.1').pathname;if(pathname.includes('/gamedata/'))escaped.push(pathname);if(!pathname.startsWith('/wc3-demo/'))return res.writeHead(404).end();const target=path.resolve(web,pathname.slice('/wc3-demo/'.length)||'index.html');if(!target.startsWith(web+path.sep))return res.writeHead(400).end();const stream=createReadStream(target);stream.on('error',()=>{if(!res.headersSent)res.writeHead(404).end();else res.destroy()});stream.on('open',()=>{res.setHeader('Content-Type',mime[path.extname(target)]||'application/octet-stream');stream.pipe(res)})});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const url=`http://127.0.0.1:${server.address().port}/wc3-demo/`;
const options={headless:true,args:process.env.CHROMIUM_NO_SANDBOX==='1'?['--no-sandbox']:[]};if(process.env.CHROMIUM_EXECUTABLE)options.executablePath=process.env.CHROMIUM_EXECUTABLE;
const b=await chromium.launch(options);
const context=await b.newContext();const p=await context.newPage();let remote=[];let dismissConfirm=false;let dialogDone=null;p.on('request',r=>{if(r.url().includes('/gamedata/'))remote.push(r.url())});p.on('pageerror',e=>console.log('PAGEERROR',e.message));p.on('dialog',async d=>{if(dismissConfirm){await d.dismiss()}else{await d.accept()}if(dialogDone)dialogDone()});
const go=async()=>{await p.goto(url);await p.waitForFunction(()=>!document.querySelector('#resource-choose').disabled)};
const start=async()=>{await p.evaluate(()=>window.wc3StartEngine=()=>window.__started=true);await p.locator('#resource-start').click();await p.waitForFunction(()=>window.__started===true)};
try{
await go();await p.locator('#resource-folder').setInputFiles(invalid);await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('отсутствует b64.index'));assert(await p.locator('#resource-start').isDisabled());console.log('PASS invalid folder refused');
await p.locator('#resource-folder').setInputFiles(mirror);await p.waitForFunction(()=>!document.querySelector('#resource-start').disabled);console.log('STATUS',await p.locator('#resource-status').innerText());
await p.evaluate(async()=>{const db=await new Promise((resolve,reject)=>{const req=indexedDB.open('wc3-local-resources:'+new URL('./',location.href).pathname);req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error)});await new Promise((resolve,reject)=>{const tx=db.transaction('files','readwrite');tx.objectStore('files').put(new Blob([]),'ui/framedef/globalstrings.fdf');tx.oncomplete=resolve;tx.onabort=()=>reject(tx.error)});db.close()});await p.locator('#resource-start').click();await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('globalstrings.fdf'));assert(!(await p.locator('#resource-start').isDisabled()));await p.locator('#resource-folder').setInputFiles(mirror);await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.startsWith('Готово:'));console.log('PASS empty main menu strings diagnosed before starting');
// Hold the exclusive lock inside the second tab's actual import. A second
// import, clear or start in the first tab must refuse instead of interleaving.
const p2=await context.newPage();p2.on('dialog',d=>d.accept());await p2.goto(url);await p2.waitForFunction(()=>!document.querySelector('#resource-start').disabled);await p2.evaluate(()=>{const original=navigator.locks.request.bind(navigator.locks);navigator.locks.request=function(name,options,callback){return original(name,options,async lock=>{if(lock&&options.mode==='exclusive'){window.__lockHeld=true;await new Promise(resolve=>window.__releaseLock=resolve)}return callback(lock)})}});await p2.locator('#resource-folder').setInputFiles(mirror);await p2.waitForFunction(()=>window.__lockHeld===true);
await p.locator('#resource-folder').setInputFiles(mirror);await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('Другая вкладка'));assert(!(await p.locator('#resource-start').isDisabled()));
await p.locator('#resource-start').click();await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('Не удалось прочитать ресурсы: Другая вкладка'));assert(!(await p.locator('#resource-start').isDisabled()));
await p.locator('#resource-clear').click();await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('Не удалось удалить ресурсы: Другая вкладка'));assert(!(await p.locator('#resource-start').isDisabled()));console.log('PASS concurrent import, clear and start refuse conflicting lock');
// Replacement by another tab can keep file count and size unchanged.
await p2.evaluate(()=>window.__releaseLock());await p2.waitForFunction(()=>document.querySelector('#resource-status').textContent.startsWith('Готово:'));await p.locator('#resource-start').click();await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('изменены в другой вкладке'));assert(await p.locator('#resource-start').isDisabled());assert(!(await p.locator('#resource-clear').isDisabled()));await p2.close();console.log('PASS stale tab refuses replaced mirror');
await go();await start();
let audioAlias=await p.evaluate(async()=>{const read=u=>{const x=new XMLHttpRequest();x.open('GET',u,false);x.send();return {status:x.status,text:x.responseText}};const r=await fetch('gamedata/sound/effect.ogg');return {ogg:read('gamedata/sound/effect.ogg'),flac:read('gamedata/sound/effect.flac'),priority:read('gamedata/sound/priority.ogg'),missing:read('gamedata/sound/absent.ogg'),fetched:await r.text()}});assert.equal(audioAlias.ogg.text,'RIFFtestWAVE');assert.equal(audioAlias.flac.text,'RIFFtestWAVE');assert.equal(audioAlias.priority.text,'exact');assert.equal(audioAlias.missing.status,404);assert.equal(audioAlias.fetched,'RIFFtestWAVE');console.log('PASS WAV fallback for missing OGG and FLAC, exact files win');
let v=await p.evaluate(async()=>{let x=new XMLHttpRequest();x.open('GET','gamedata/maps/demo.w3x?v=x',false);x.overrideMimeType('text/plain; charset=x-user-defined');x.send();const a={status:x.status,bytes:[...x.responseText].map(c=>c.charCodeAt(0)&255),length:x.getResponseHeader('content-length')};let y=new XMLHttpRequest();y.open('GET','gamedata/ui/missing.blp',false);y.send();const bb={status:y.status,text:y.responseText,readyState:y.readyState};const maps=await fetch('gamedata/maps.index.txt');const index=await maps.text();const req=await fetch(new Request(new URL('gamedata/maps.index.txt',location.href),{headers:{'X-Resource-Test':'yes'}}));const viaRequest=await req.text();const missingRequest=await fetch(new Request(new URL('gamedata/missing.txt',location.href)));let z=new XMLHttpRequest();z.open('GET','gamedata/.stage/unwanted.dat',false);z.send();return {a,bb,index,viaRequest,missingRequest:missingRequest.status,stage:z.status}});
assert.equal(v.a.status,200);assert.deepEqual(v.a.bytes,[0,1,127,128,255]);assert.equal(v.a.length,'5');assert.deepEqual(v.bb,{status:404,text:'',readyState:4});assert.equal(v.index,'maps/demo.w3x\nmaps/sub/alpha.w3m\n');assert.equal(v.viaRequest,v.index);assert.equal(v.missingRequest,404);assert.equal(v.stage,404);console.log('PASS sync bytes, Request fetch, 404, stage excluded and sorted map index');
const js=readFileSync(path.join(web,'openwarcraft3.js'),'utf8');let line=js.split('\n').find(x=>x.startsWith('function WC3_FetchRemoteFile('));assert(line);
let r=await p.evaluate(src=>{const result={};const fs={mkdirTree(){},writeFile(path,bytes){result[path]=Array.from(bytes)}};const str={1:'/data/ui/localized.txt',2:'ui/localized.txt',3:'/data/ui/texture.blp',4:'ui/texture.blp',5:'/data/ui/missing.blp',6:'ui/missing.blp'};Module.FS=fs;Module.WC3_B64_SET=new Set(['ui/localized.txt']); const fn=new Function('Module','FS','UTF8ToString',src+';return WC3_FetchRemoteFile;')(Module,fs,n=>str[n]);return {v1:fn(1,2),v2:fn(3,4),v3:fn(5,6),result}},line);
assert.equal(r.v1,12);assert.deepEqual(r.result['/data/ui/localized.txt'],Array.from(new TextEncoder().encode('Привет')));assert.equal(r.v2,7);assert.deepEqual(r.result['/data/ui/texture.blp'],[68,68,83,32,255,128,0]);assert.equal(r.v3,0);console.log('PASS production fetch engine b64 DDS fallback missing');assert.deepEqual(remote,[]);assert.deepEqual(escaped,[]);console.log('PASS no gamedata network');
await go();assert((await p.locator('#resource-status').innerText()).includes('Ресурсы готовы'));await start();v=await p.evaluate(()=>{let x=new XMLHttpRequest();x.open('GET','gamedata/maps/demo.w3x',false);x.overrideMimeType('text/plain; charset=x-user-defined');x.send();return {status:x.status,bytes:Array.from(x.responseText,c=>c.charCodeAt(0)&255)}});assert.equal(v.status,200);assert.deepEqual(v.bytes,[0,1,127,128,255]);console.log('PASS reload persists');assert.deepEqual(remote,[]);assert.deepEqual(escaped,[]);
// Declining replacement must retain the previously imported mirror.
await go();dismissConfirm=true;const rejectedReplacement=new Promise(resolve=>{dialogDone=resolve});await p.locator('#resource-folder').setInputFiles(mirror);await rejectedReplacement;dialogDone=null;dismissConfirm=false;assert(!(await p.locator('#resource-start').isDisabled()));await start();v=await p.evaluate(()=>{let x=new XMLHttpRequest();x.open('GET','gamedata/maps/demo.w3x',false);x.overrideMimeType('text/plain; charset=x-user-defined');x.send();return {status:x.status,bytes:Array.from(x.responseText,c=>c.charCodeAt(0)&255)}});assert.equal(v.status,200);assert.deepEqual(v.bytes,[0,1,127,128,255]);console.log('PASS cancelled replacement keeps old resources');
// Existing hand-written indices take priority over inferred map names.
await writeFile(path.join(mirror,'maps.index.txt'),'maps/custom-order.w3m\n');
await go();await p.locator('#resource-folder').setInputFiles(mirror);await p.waitForFunction(()=>!document.querySelector('#resource-start').disabled && document.querySelector('#resource-status').textContent.startsWith('Готово:'));await start();
assert.equal(await p.evaluate(async()=>await (await fetch('gamedata/maps.index.txt')).text()),'maps/custom-order.w3m\n');console.log('PASS preserve supplied map index');
// Metadata written by the previous deployed version had no generation field.
await go();await p.evaluate(async()=>{const name='wc3-local-resources:'+new URL('./',location.href).pathname;const db=await new Promise((resolve,reject)=>{const req=indexedDB.open(name);req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error)});await new Promise((resolve,reject)=>{const tx=db.transaction('meta','readwrite');const store=tx.objectStore('meta');const get=store.get('ready');get.onsuccess=()=>{const value=get.result;delete value.generation;store.put(value,'ready')};tx.oncomplete=resolve;tx.onabort=()=>reject(tx.error)});db.close()});await go();await start();assert.equal(await p.evaluate(async()=>await (await fetch('gamedata/maps.index.txt')).text()),'maps/custom-order.w3m\n');console.log('PASS legacy metadata without generation');
// Missing files must be caught even if metadata still claims a ready mirror.
await go();await p.evaluate(async()=>{const name='wc3-local-resources:'+new URL('./',location.href).pathname;const db=await new Promise((resolve,reject)=>{const req=indexedDB.open(name);req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error)});await new Promise((resolve,reject)=>{const tx=db.transaction('files','readwrite');tx.objectStore('files').delete('maps/demo.w3x');tx.oncomplete=resolve;tx.onabort=()=>reject(tx.error)});db.close()});await p.locator('#resource-start').click();await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('Ресурсы неполные'));assert(await p.locator('#resource-start').isDisabled());console.log('PASS incomplete mirror cannot start');
// A failed batch leaves an explicit interrupted state and cannot be started.
await go();await p.evaluate(()=>{const original=IDBObjectStore.prototype.put;IDBObjectStore.prototype.put=function(value,key){if(key==='ui/texture.dds')throw new DOMException('Simulated quota failure','QuotaExceededError');return original.call(this,value,key)}});await p.locator('#resource-folder').setInputFiles(mirror);await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('Не удалось импортировать ресурсы'));assert(await p.locator('#resource-start').isDisabled());assert(!(await p.locator('#resource-clear').isDisabled()));await go();assert((await p.locator('#resource-status').innerText()).includes('Предыдущий импорт не завершён'));assert(await p.locator('#resource-start').isDisabled());console.log('PASS interrupted import cannot start and remains recoverable');
await p.locator('#resource-clear').click();await p.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('удалены'));assert(await p.locator('#resource-start').isDisabled());console.log('PASS delete browser copy');
// Rejected playback promises can settle after a skip, fallback, retry or
// another movie has already started. Only the current attempt may show tap.
await go();
const movieRace=await p.evaluate(async()=>{
  const video=document.querySelector('#movie'),tap=document.querySelector('#movie-tap');
  const deferred=[];
  let source='',completed=0;
  Object.defineProperty(video,'src',{configurable:true,get(){return source},set(value){source=value}});
  video.play=()=>new Promise((resolve,reject)=>deferred.push({resolve,reject}));
  video.pause=()=>{};video.load=()=>{};
  Module._WC3_MovieDone=()=>completed++;
  const reject=async i=>{deferred[i].reject(new Error('simulated autoplay rejection'));await Promise.resolve()};
  const visible=()=>tap.style.display==='block';
  const escape=()=>window.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));

  window.__moviePlay('skip.mp4');escape();await reject(0);
  const afterSkip=visible();
  window.__moviePlay('fallback.mp4');video.dispatchEvent(new Event('error'));
  await reject(1);const obsoleteFallback=visible();
  await reject(2);const currentFallback=visible();
  tap.click();video.dispatchEvent(new Event('error'));await reject(3);
  const afterFailedFallback=visible();
  window.__moviePlay('old.mp4');window.__moviePlay('new.mp4');
  await reject(4);const obsoleteMovie=visible();
  await reject(5);const currentMovie=visible();
  tap.click();const afterRetry=visible();await reject(6);const rejectedRetry=visible();
  escape();const afterRetrySkip=visible();
  return {afterSkip,obsoleteFallback,currentFallback,afterFailedFallback,obsoleteMovie,currentMovie,afterRetry,rejectedRetry,afterRetrySkip,completed};
});
assert.deepEqual(movieRace,{afterSkip:false,obsoleteFallback:false,currentFallback:true,afterFailedFallback:false,obsoleteMovie:false,currentMovie:true,afterRetry:false,rejectedRetry:true,afterRetrySkip:false,completed:3});console.log('PASS movie overlay ignores late playback rejection');
const unsupported=await b.newContext();await unsupported.addInitScript(()=>Object.defineProperty(navigator,'locks',{configurable:true,value:undefined}));const noLocks=await unsupported.newPage();await noLocks.goto(url);await noLocks.waitForFunction(()=>document.querySelector('#resource-status').textContent.includes('Web Locks'));assert(await noLocks.locator('#resource-choose').isDisabled());assert(await noLocks.locator('#resource-start').isDisabled());await unsupported.close();console.log('PASS browser without Web Locks refuses safely');
} catch(e){console.error('FAIL',e);process.exitCode=1}finally{await b.close();await new Promise(resolve=>server.close(resolve));await rm(fixture,{recursive:true,force:true})}
