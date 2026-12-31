'use strict';
const test=require('node:test'), assert=require('node:assert/strict');
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),crypto=require('node:crypto');
const {selectSnapshot,offer,version}=require('./preview-cache.cjs');
const {readSnapshot}=require('./markji-preview.cjs');
const sha=s=>crypto.createHash('sha256').update(s).digest('hex');
function candidate(css){
 const assets=new Map([['styles-A.css',css],['chunk-A.js','editor'],['chunk-B.js','parser'],['chunk-C.js','renderer']]);
 return {assets,meta:{origin:'https://www.markji.com',editor:'chunk-A.js',editorSha256:sha('editor'),renderer:'chunk-C.js',
  parser:{name:'p',file:'chunk-B.js'},katex:'k',files:Object.fromEntries([...assets].map(([k,v])=>[k,sha(v)])),
  paint:{entrySha256:sha(css)},fetchedAt:'2026-11-29T01:00:00Z'}};
}
async function setup(t){
 const base=await fs.mkdtemp(path.join(os.tmpdir(),'mc4-preview-test-'));
 t.after(()=>fs.rm(base,{recursive:true,force:true}));
 let entry='old',hits=0;
 const notices=[];
 const opts={base,readSnapshot,windows:true,notify:async message=>notices.push(message),
  fetchEntry:async()=>{hits++;if(!entry)throw Error('network');return entry},
  acquire:async(_,e)=>candidate(e),prove:async s=>{if(s.assets.get('styles-A.css')==='broken')throw Error('分卡不兼容')}};
 return {base,notices,hits:()=>hits,set:x=>entry=x,go:(flags={})=>selectSnapshot({...opts,...flags})};
}
test('zero cache, cache hit, style change, pinned handoff and previous recovery',async t=>{
 const x=await setup(t);
 const v=(await x.go()).update.version;
 await x.go();assert.equal(x.hits(),1);
 assert.equal((await x.go({refresh:true})).status,'unchanged');
 x.set('changed styles');
 const upgraded=await x.go({refresh:true});
 assert.notEqual(v,version(upgraded.snapshot.meta));
 assert.equal((await x.go({expected:v})).update.version,v);
 await assert.rejects(x.go({expected:'unavailable'}),/重新取证/);
 await fs.writeFile(path.join(x.base,'last-good-official-card.json'),'corrupt');
 assert.equal((await x.go({offline:true})).update.version,v);
 assert.equal(x.hits(),3);
});
test('failed updates warn once, preserve known good, recover and clear',async t=>{
 const x=await setup(t),first=await x.go();
 x.set('broken');
 await assert.rejects(x.go({refresh:true}),/分卡不兼容/);
 const recovered=await x.go({fresh:true});
 assert.equal(recovered.update.version,first.update.version);
 assert.match((await x.go()).update.warning,/继续使用/);
 assert.equal(x.notices.length,1);
 x.set('new');
 assert.equal((await x.go({refresh:true})).update.warning,undefined);
 assert.equal((await x.go()).update.warning,undefined);
 x.set(null);
 await assert.rejects(x.go({refresh:true}),/网络异常/);
 assert.doesNotMatch((await x.go()).update.warning,/已变化/);
});
test('no cache cannot opt in to unvalidated rendering',async t=>{
 const x=await setup(t);x.set(null);
 await assert.rejects(x.go({offline:true}),/离线模式/);
 assert.equal(x.hits(),0);
 await assert.rejects(x.go(),/视觉检查暂停/);
 x.set('broken');
 await assert.rejects(x.go(),/分卡不兼容/);
 await assert.rejects(x.go({offline:true}),/离线模式/);
});
test('do not replace an installed task or repeat the opt-in',async t=>{
 const {base}=await setup(t);
 assert.equal(await offer(base,async()=>'installed'),'installed');
 await assert.rejects(offer(base,async()=>'conflict'),/不覆盖/);
 assert.equal(await offer(base,async()=>'missing'),'ask');
 assert.equal(await offer(base,async()=>assert.fail()),undefined);
});
