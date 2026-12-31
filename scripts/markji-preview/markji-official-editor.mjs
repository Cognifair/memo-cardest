// Local adapter for the verified Angular preview build, never the website's app root.
export async function startEditor(modules,entries=[],{interactive=false}={}){
 const script=document.createElement('script');
 script.src='/b/'+modules.polyfills;
 await new Promise((ok,fail)=>{script.onload=ok;script.onerror=fail;document.head.append(script)});
 const [{mc4_boot:boot},{mc4_define:define},{mc4_create:create},{mc4_zone:zone},{mc4_editor:Editor,offlineEditorTokens:tokens}]=
  await Promise.all(['boot','define','create','zone','editor'].map(role=>import('/b/'+modules[role])));
 class Root{}
 Root.ɵfac=()=>new Root();
 Root.ɵcmp=define({type:Root,selectors:[['memo-preview-root']],standalone:true,decls:0,vars:0,template(){}});
 document.body.append(document.createElement('memo-preview-root'));
 const {user,ai,service,message,masks,debug,audio,audioPlayer,hotkeys,dialog,popover,empty,of,scroll}=tokens;
 const errors=[];
 const app=await boot(Root,{providers:[zone({eventCoalescing:true,runCoalescing:true}),
  {provide:user,useValue:{isVip:false}},{provide:ai,useValue:{hasAIPermission:false}},
  {provide:service,useValue:{isDisabledEdit:true}},
  {provide:message,useValue:{warning(){},error(x){errors.push(String(x))}}},
  {provide:masks,useValue:new Map},{provide:debug,useValue:()=>false},
  {provide:audio,useValue:null},
  {provide:audioPlayer,useValue:{pauseAudio(){},playAudio(){if(!interactive)throw Error('本地截图不验证音频播放')}}},
  {provide:hotkeys,useValue:{getHotkeys:()=>[]}},
  {provide:dialog,useValue:{}},{provide:popover,useValue:{}},{provide:scroll,useValue:{scrolled:()=>empty}}]});
 const media=new Map(entries);
 const reply={media:{getFile(id){
  const item=media.get(id);
  return !item?empty:of(item.url?{url:item.url,info:{}}:undefined);
 },getMasks:id=>id?empty:of([]),updateFile(){}},getNodes:()=>empty};
 return {
  errors,
  mount(parent,nodes){
   const host=document.createElement('markji-editor');parent.append(host);
   const ref=create(Editor,{hostElement:host,environmentInjector:app.injector});
   for(const [key,value] of Object.entries({isEditing:false,withGapArea:false,enableToolbar:false,contentStructure:nodes,cardDataSource:reply}))ref.setInput(key,value);
   app.attachView(ref.hostView);
   ref.changeDetectorRef.detectChanges();
   mountedRefs.set(host,ref);
   return host;
  },
  unmount(host){
   const ref=mountedRefs.get(host);
   if(!ref)return;
   mountedRefs.delete(host);
   app.detachView(ref.hostView);
   ref.destroy();
  }
 };
}
const mountedRefs=new WeakMap;
const frame=()=>new Promise(ok=>setTimeout(ok,60));
export async function settleEditors(){
 await frame();
 await document.fonts.ready;
}
export const hiddenSelector='.cloze-wrapper.text-hide, .markji-equation-cloze-hidden, .markji-equation-cloze-fallback-hidden';
export async function revealTargets(query,click,maxSteps=80){
 // A click can replace the entire equation DOM. Measure progress by the
 // remaining hidden controls, and let other clozes reveal if one gets stuck.
 let targets=query(),index=0,steps=0;
 const initial=targets.length;
 while(index<targets.length&&steps<maxSteps){
  await click(targets[index]);
  steps++;
  const next=query();
  index=next.length<targets.length?0:index+1;
  targets=next;
 }
 return {initial,remaining:targets.length,steps,complete:initial>0&&targets.length===0};
}
export async function revealEditor(host){
 return revealTargets(()=>[...host.querySelectorAll(hiddenSelector)],async target=>{
  target.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));
  mountedRefs.get(host)?.changeDetectorRef.detectChanges();
  await frame();
 });
}
