'use strict';
const fs=require('node:fs/promises'), path=require('node:path'),crypto=require('node:crypto');
const exec=require('node:util').promisify(require('node:child_process').execFile);
const sha=s=>crypto.createHash('sha256').update(s).digest('hex');
const version=meta=>sha(JSON.stringify(Object.entries(meta.files).sort()));
const scheduled=path.join(__dirname,'..','windows','refresh-preview-task.ps1');
async function powershell(action,base,message=''){
 const {stdout}=await exec('powershell.exe',['-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',scheduled,'-'+action],
  {windowsHide:true,timeout:12000,env:{...process.env,MARKJI_PREVIEW_CACHE:base,MC4_REFRESH_MESSAGE:message}});
 return stdout.trim();
}
async function read(file){
 try{return JSON.parse(await fs.readFile(file,'utf8'))}
 catch(e){if(e.code==='ENOENT'||e instanceof SyntaxError)return null;throw e}
}
async function save(file,value){
 const tmp=file+'.'+crypto.randomUUID()+'.tmp';
 try{await fs.writeFile(tmp,JSON.stringify(value),{flag:'wx'});await fs.rename(tmp,file)}
 finally{await fs.unlink(tmp).catch(()=>{})}
}
async function offer(base,status=()=>powershell('Status',base)){
 const file=path.join(base,'schedule.json');
 if((await read(file))?.decision)return;
 const task=await status();
 if(task==='installed')return 'installed';
 if(task!=='missing')throw Error('定时任务来源或状态不明，不覆盖');
 try{await fs.writeFile(file,JSON.stringify({decision:'offered'}),{flag:'wx'})}
 catch(e){if(e.code==='EEXIST')return;throw e}
 return 'ask';
}
async function recordFailure(base,detail,notify=msg=>powershell('Notify',base,msg)){
 const day=new Date().toLocaleDateString('sv-SE');
 const id=sha(day+detail.reason).slice(0,20);
 await save(path.join(base,'refresh-error.json'),detail);
 const log=path.join(base,'refresh-errors.jsonl');
 await fs.appendFile(log,JSON.stringify(detail)+'\n');
 const marker=path.join(base,'notice-'+id);
 try{await fs.writeFile(marker,day,{flag:'wx'})}catch(e){if(e.code==='EEXIST')return;throw e}
 try{await notify(detail.message)}
 catch(e){await fs.appendFile(log,JSON.stringify({at:detail.at,notificationError:e.message.slice(0,400)})+'\n')}
}
async function selectSnapshot({base,readSnapshot,prove,fetchEntry,acquire,offline,refresh,fresh,expected,windows=process.platform==='win32',notify}){
 const current=path.join(base,'last-good-official-card.json'),backup=path.join(base,'previous-good-official-card.json');
 const errorFile=path.join(base,'refresh-error.json');
 let failure=await read(errorFile),bad,chosen;
 async function local(){
  for(const file of [current,backup]){
   try{
    const saved=await read(file);
    if(!saved)continue;
    const s=readSnapshot(saved);
    if(expected&&version(s.meta)!==expected)continue;
    const demo=await prove(s);
    return {snapshot:s,demo,origin:'offline-snapshot',file,saved};
   }catch(e){bad=e.message}
  }
 }
 if(!refresh&&!fresh)chosen=await local();
 if(!chosen&&(offline||expected))throw Error(expected?'本批已验组件不在当前或上一版缓存，请重新取证':'离线模式无可用的官网组件快照'+(bad?'：'+bad:''));
 if(!chosen){
  let entry;
  try{
   const signal=AbortSignal.timeout(210000);
   entry=await fetchEntry(signal);
   let old=await local();
   if(!fresh&&old?.file===current&&old.snapshot.meta.paint.entrySha256===sha(entry)){
    chosen={...old,status:'unchanged'};
   }else{
    const s=await acquire(true,entry,signal);
    const saved={meta:s.meta,assets:[...s.assets]};
    const candidate=readSnapshot(saved),demo=await prove(candidate,true);
    if(old?.file===current&&version(old.snapshot.meta)!==version(candidate.meta))await save(backup,old.saved);
    await save(current,saved);
    // The first capture and later captures use identical persisted evidence.
    chosen={snapshot:candidate,demo,origin:'offline-snapshot',status:'refreshed'};
   }
   await fs.unlink(errorFile).catch(e=>{if(e.code!=='ENOENT')throw e});
   failure=null;
  }catch(e){
   chosen=await local();
   const network=!entry||e.name==='AbortError'||e.name==='TimeoutError'||/curl(?:\.exe)?\b/i.test(e.message);
   const reason=network?'网络异常，未能完成官网版本检查或资源下载':e.message.split('\n')[0].slice(0,200);
   const changed=!!(entry&&chosen&&chosen.snapshot.meta.paint.entrySha256!==sha(entry));
   const message=(changed?'官网入口已变化，新版未启用。':'')+reason+'。'+(chosen?
    '继续使用 '+chosen.snapshot.meta.fetchedAt.slice(0,10)+' 已验证快照。':'没有可用快照，视觉检查暂停。');
   failure={at:new Date().toISOString(),reason,message,changed,detail:e.message.slice(0,800)};
   await recordFailure(base,failure,windows?notify:async()=>{}).catch(err=>console.error('更新状态保存失败：'+err.message));
   if(refresh||!chosen)throw Error('官网组件更新失败：'+message+'\n'+failure.detail+(bad?'\n本地快照：'+bad:''));
  }
 }
 const meta=chosen.snapshot.meta;
 const update={version:version(meta),fetchedAt:meta.fetchedAt,status:chosen.status||'cached'};
 if(failure)update.warning=failure.message;
 if(chosen.file===backup&&!expected)update.warning='当前快照不可用，已重新验证上一版 '+meta.fetchedAt.slice(0,10)+'。'+(update.warning||'');
 if(update.warning)console.error('官网组件更新警告：'+update.warning);
 return {...chosen,update};
}
module.exports={offer,selectSnapshot,recordFailure,version};
