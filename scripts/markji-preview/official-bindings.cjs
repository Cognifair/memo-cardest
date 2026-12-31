'use strict';
// Derive ephemeral bundle bindings from structural landmarks, never from a build number.
function one(xs,label){
 if(xs.length!==1)throw Error('官网组件接口无法唯一识别：'+label+' ('+xs.length+')');
 return xs[0];
}
function splitterModule(source){
 const method=(name,next)=>{
  const start=source.search(new RegExp(name+'\\([\\w$,]*\\)\\{'));
  const end=source.search(new RegExp(next+'\\([\\w$,]*\\)\\{'));
  if(start<0||end<start||end-start>10000||source[end-1]!=='}')throw Error('官网分卡方法边界未识别：'+name);
  return source.slice(start,end);
 };
 // Serve the methods as an isolated browser module. No downloaded JS runs in Node.
 const methods=[method('splitBulkImportContent','markDuplicateChapters'),
  method('markDuplicateChapters','mergeCardsIntoFirstSameNameChapter'),
  method('getCardList','checkCardAndChapterLength')];
 return 'export function split(input){const ranges=[],c={'+methods.join(',')+
  ',bulkImportContent:input,parserSetting:{chapter_marker:{use_type:"DEFAULT"}},'+
  'appliedParserSettingValue:{chapter_marker:"###",card_separator:"\\n===\\n",answer_line:"\\n---\\n"},'+
  'highlightConfigSub:{next(){}},getCreatedChapter(){}};'+
  'return {chapters:c.splitBulkImportContent(r=>ranges.push(r)),ranges}}';
}
function angular(assets){
 const patterns={
  boot:/rootComponent:[\w$]+,platformRef:[\w$]+==null\?void 0:[\w$]+\.platformRef/,
  define:/ngContentSelectors:[\w$]+\.ngContentSelectors,onPush:/,
  create:/\.elementInjector\|\|[\w$]+\(\);return new [\w$]+\([\w$]+\)\.create\(/,
  zone:/\.ignoreChangesOutsideZone,[\w$]+=[\w$]+==null\?void 0:[\w$]+\.scheduleInRootZone/
 };
 const refs={};
 for(const [role,pattern] of Object.entries(patterns)){
  const hits=[];
  for(const [file,s] of assets){
   if(!file.startsWith('chunk-'))continue;
   const i=s.search(pattern);
   if(i<0)continue;
   const name=s.slice(Math.max(0,i-300),i).split('function ').pop().match(/^([\w$]+)\([\w$,]*\)\{/)?.[1];
   if(name)hits.push({file,name});
  }
  refs[role]=one(hits,role);
 }
 return refs;
}
function resolve(snapshot){
 const {meta,assets}=snapshot;
 const source=assets.get(meta.renderer);
 const at=source.indexOf('selectors:[["markji-editor"]]');
 const start=source.lastIndexOf('=(()=>{let ',at);
 const editor=source.slice(0,start).match(/([\w$]+)$/)?.[1];
 if(at<0||start<0||!editor)throw Error('找不到官网编辑器类');
 const scope=source.slice(start,at);
 const tokens={};
 const props={user:'userHelper',ai:'aiHelper',service:'editorService',message:'message',
  masks:'activeMaskIndexMap',debug:'isDebugMode',audio:'createAudioDialogComponent',
  hotkeys:'hotkeyManager',dialog:'dialog',popover:'popover',scroll:'_scrollDispat(?:ch)?er'};
 for(const [key,prop] of Object.entries(props)){
  const pattern=new RegExp('this\\.'+prop+'=[\\w$]+\\(([\\w$]+)\\)','g');
  tokens[key]=one([...new Set([...(key==='scroll'?source:scope).matchAll(pattern)].map(m=>m[1]))],prop);
 }
 const audio=source.indexOf('selectors:[["markji-audio"]]');
 tokens.audioPlayer=source.slice(audio-170,audio).match(/\(([\w$]+)\)\)\},[\w$]+\.(?:\\u0275|ɵ)cmp=/)?.[1];
 const rx=source.match(/([\w$]+)\(\{masks:\[\],status:"error"\}\)\)\):([\w$]+)/);
 tokens.of=rx?.[1];tokens.empty=rx?.[2];
 if(!tokens.of||!tokens.empty||!tokens.audioPlayer)throw Error('官网音频或图片依赖未识别');
 const polyfills=one([...assets.keys()].filter(n=>/^polyfills-[A-Z0-9]+\.js$/.test(n)),'polyfills');
 const bindings=angular(assets),modules={polyfills,editor:meta.renderer},suffix=new Map();
 for(const [role,{file,name}] of Object.entries(bindings)){
  modules[role]=file;
  suffix.set(file,(suffix.get(file)||'')+'\nexport {'+name+' as mc4_'+role+'};');
 }
 suffix.set(meta.renderer,(suffix.get(meta.renderer)||'')+'\nexport {'+editor+' as mc4_editor};\nexport const offlineEditorTokens={'+
  Object.entries(tokens).map(([k,v])=>k+':'+v).join(',')+'};');
 return {modules,suffix,splitter:splitterModule(assets.get(meta.editor))};
}
module.exports={resolve,angular,splitterModule};
