// Node 24+, Chrome, and curl. Public website modules are fetched, not distributed.
const fs=require('node:fs/promises'), path=require('node:path'), os=require('node:os');
const http=require('node:http'), crypto=require('node:crypto');
const zlib=require('node:zlib');
const vm=require('node:vm');
const run=require('node:util').promisify(require('node:child_process').execFile);
const {spawn}=require('node:child_process');
const {setTimeout:delay}=require('node:timers/promises');
const website='https://www.markji.com', cdn='https://cdn-ali.markji.com/markji/frontend/prod/';
const imageErrorPath='/assets/images/error-pic.png';
const imageErrorKey='@official/image-error.png';
const editorName='chunk-6W7CM3HY.js';
const editorDigest='c3bde3c28a0344b196be79bfb8040ac928dc1a8616b5e2e0ab10ff3630f3d101';
const parserDigest='c01b408908c6b8a4913fc8ff0da000412e92db2004de3008c08ec839ae9efdcf';
const stylesDigest='bd8c9a17e9a06484665e3d2d76bc5c5facb585789ce6e71188088021b8573345';
const stylesName=/^styles-[A-Z0-9]+\.css$/;
const chunk=/^(?:chunk|main|polyfills|scripts)-[A-Z0-9]+\.js$/;
const demo=String.raw`### 本地验卡
正面第一行
正面第二行
---
[E##x^2+1]
[E##a===b]
[E##\notARealCommand]
===
<b>未闭合探针
---
[Pic#ID/demo-ok#]
[Pic#ID/demo-missing#]`;
const officialDemo=String.raw`### 官网卡面自检
第 1 张
---
[E##[F#1#\text{(甲)}]+a===b]
===
第 2 张
---
[E##[F#1#\text{(甲}]\allowbreak [F#1#\text{乙)}]]
`;
const sha=s=>crypto.createHash('sha256').update(s).digest('hex');
// Decode until two distinct visible colors are found. PNG's filters reconstruct
// from the prior row or pixels to the left, so the top-left crop is sufficient.
function hasVisibleVariation(filtered,width,height,channels){
 const stride=1+width*channels;let prev=Buffer.alloc(stride-1),row=Buffer.alloc(stride-1),baseline;
 function paeth(a,b,c){
  const p=a+b-c,pa=Math.abs(p-a),pb=Math.abs(p-b),pc=Math.abs(p-c);
  return pa<=pb&&pa<=pc?a:pb<=pc?b:c;
 }
 for(let y=0;y<height;y++){
  const start=y*stride,filter=filtered[start];
  if(filter>4)throw Error('PNG 滤波类型无效');
  for(let x=0;x<row.length;x++){
   const a=x<channels?0:row[x-channels],b=prev[x],c=x<channels?0:prev[x-channels];
   row[x]=filtered[start+1+x]+(filter===0?0:filter===1?a:filter===2?b:filter===3?((a+b)>>1):paeth(a,b,c));
   if(x%channels!==channels-1)continue;
   const pixel=x-channels+1,alpha=channels===4?row[x]:255;
   const composite=v=>Math.round((row[pixel+v]*alpha+255*(255-alpha))/255);
   const rgb=composite(0)*65536+composite(1)*256+composite(2);
   if(baseline===undefined)baseline=rgb;
   else if(baseline!==rgb)return true;
  }
  [prev,row]=[row,prev];
 }
 return false;
}
// Keep the top-left Chrome PNG rectangle without resampling or changing PNG filter dependencies.
function inspectCardPng(png,height,width=png.readUInt32BE(16)){
 const original=png.readUInt32BE(20),originalWidth=png.readUInt32BE(16);
 const header=Buffer.from(png.subarray(16,29));
 const channels={2:3,6:4}[header[9]];
 if(!Number.isInteger(height)||height<1||height>original||!Number.isInteger(width)||width<1||width>originalWidth||
    !channels||header[8]!==8||header[10]||header[11]||header[12])
  throw Error('无法无损裁切 Chrome PNG');
 const data=[],chunks=[];
 for(let p=8;p+12<=png.length;){
  const size=png.readUInt32BE(p),type=png.toString('ascii',p+4,p+8),end=p+12+size;
  if(end>png.length)throw Error('PNG 数据块不完整');
  if(type==='IDAT')data.push(png.subarray(p+8,end-4));
  else if(type!=='IHDR'&&type!=='IEND')chunks.push(png.subarray(p,end));
  p=end;
 }
 const stride=1+originalWidth*channels,targetStride=1+width*channels;
 const raw=zlib.inflateSync(Buffer.concat(data),{maxOutputLength:stride*original});
 if(raw.length!==stride*original)throw Error('PNG 行数不一致');
 const chunk=(type,body)=>{
  const out=Buffer.alloc(body.length+12);
  out.writeUInt32BE(body.length);out.write(type,4);body.copy(out,8);
  out.writeUInt32BE(zlib.crc32(out.subarray(4,-4)),out.length-4);return out;
 };
 const cropped=width===originalWidth?raw.subarray(0,stride*height):Buffer.allocUnsafe(targetStride*height);
 if(width!==originalWidth)for(let y=0;y<height;y++)raw.copy(cropped,y*targetStride,y*stride,y*stride+targetStride);
 const pixelStatus=hasVisibleVariation(cropped,width,height,channels)?'varied':'uniform';
 if(height===original&&width===originalWidth)return {png,pixelStatus};
 header.writeUInt32BE(width,0);header.writeUInt32BE(height,4);
 return {png:Buffer.concat([png.subarray(0,8),chunk('IHDR',header),...chunks,
  chunk('IDAT',zlib.deflateSync(cropped)),chunk('IEND',Buffer.alloc(0))]),pixelStatus};
}
const bundled=path.basename(__dirname)==='markji-preview';
const base=process.env.MARKJI_PREVIEW_CACHE?path.resolve(process.env.MARKJI_PREVIEW_CACHE):
 bundled?path.join(process.env.LOCALAPPDATA||process.env.XDG_CACHE_HOME||path.join(os.homedir(),'.cache'),'MemoCardest','markji-preview'):
 path.join(__dirname,'..','work','preview-runs');
const logo=Buffer.from('PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSI1NzgiIGhlaWdodD0iNDYyIiB2aWV3Qm94PSIzMzggMzg0IDU3OCA0NjIiPgogIDxkZWZzPgogICAgPGxpbmVhckdyYWRpZW50IGlkPSJncmVlbiI+PHN0b3Agc3RvcC1jb2xvcj0iIzgxQzJBQiIvPjxzdG9wIG9mZnNldD0iMSIgc3RvcC1jb2xvcj0iIzQ1Qzc5NyIvPjwvbGluZWFyR3JhZGllbnQ+CiAgICA8bGluZWFyR3JhZGllbnQgaWQ9InllbGxvdyI+PHN0b3Agc3RvcC1jb2xvcj0iI0U5OUQyNyIvPjxzdG9wIG9mZnNldD0iMSIgc3RvcC1jb2xvcj0iI0Y1QTkwNSIvPjwvbGluZWFyR3JhZGllbnQ+CiAgICA8bGluZWFyR3JhZGllbnQgaWQ9Im9yYW5nZSI+PHN0b3Agc3RvcC1jb2xvcj0iI0RDNjYzRSIvPjxzdG9wIG9mZnNldD0iMSIgc3RvcC1jb2xvcj0iI0VCNUMyRCIvPjwvbGluZWFyR3JhZGllbnQ+CiAgPC9kZWZzPgogIDxwYXRoIGZpbGw9InVybCgjZ3JlZW4pIiBkPSJNNDk5LjYgNTgwLjIgMzYzIDQ3OC40QzMyNSA0NTAgMzQzIDM4NS4zIDM5NiAzODUuM1E0MTUgMzg1LjMgNDI4LjIgMzk1LjNMNTgyLjEgNTA5IDU2MiA1NDhaIi8+CiAgPHBhdGggZmlsbD0idXJsKCNvcmFuZ2UpIiBkPSJNNDcwLjggNjYwLjMgMzU5LjQgNzQ4LjZDMzI1IDc3NiAzMzYuMyA4MzIuNiAzODAuNyA4NDIuNFE0MDYgODQ4IDQyNi4xIDgzMi4zTDU1Ny4xIDcyOS42IDU0MCA2ODJaIi8+CiAgPHBhdGggZmlsbD0idXJsKCN5ZWxsb3cpIiBkPSJNNDk5LjYgNTgwLjIgNTgyLjEgNTA5IDY0NC40IDU1NUM2NzguNSA1ODAuMiA2NzguNyA2MjkgNjQ2IDY1Ni41TDU1Ny4xIDcyOS42IDQ3MC44IDY2MC4zIDUzNi44IDYwOFoiLz4KICA8cGF0aCBmaWxsPSJ1cmwoI29yYW5nZSkiIGQ9Ik02NDkgNzQxLjdIODY5QzkyOSA3NDEuNyA5MjkuNSA4MzguOCA4NjUuNSA4MzguOEg2NDYuN0M1ODMgODM4LjggNTkxLjUgNzQxLjcgNjQ5IDc0MS43WiIvPgo8L3N2Zz4=','base64');
async function retireScratch(job,parent,created){
 if(path.dirname(job)!==parent||!/^run-[a-zA-Z0-9]{6}$/.test(path.basename(job)))
  throw Error('临时目录不在预期范围');
 const current=await fs.lstat(job).catch(e=>{if(e.code==='ENOENT')return null;throw e});
 if(!current)return;
 if(!current.isDirectory()||created.dev!==current.dev||created.ino!==current.ino||
    await fs.realpath(job)!==job)throw Error('临时目录已被替换，保留供检查');
 await fs.rm(job,{recursive:true,force:true,maxRetries:4,retryDelay:120});
}
async function get(url,signal){
 for(let attempt=0;;attempt++){
  try{return (await run('curl.exe',['-fLsS','--compressed','--max-time','20',url],
   {signal,maxBuffer:20e6,windowsHide:true})).stdout}
  catch(e){if(attempt||e.code!==28||signal.aborted)throw e}
 }
}
const fontRules=css=>(css.match(/@font-face\{[^}]+\}/g)||[]).filter(x=>x.includes('KaTeX'));
const fontNames=css=>[...new Set([...fontRules(css).join('').matchAll(/\.\/media\/(KaTeX_[\w-]+\.woff2)/g)].map(x=>x[1]))].sort();
const validWoff2=b=>b.length>=48&&b.toString('ascii',0,4)==='wOF2'&&b.readUInt32BE(8)===b.length;
function snapshotStyles({assets,meta}){
 const {stylesheet,fonts:expected,entrySha256}=meta.paint||{};
 const css=stylesheet&&assets.get(stylesheet);
 if(!/^[a-f0-9]{64}$/.test(entrySha256)||!stylesName.test(stylesheet)||
  typeof css!=='string'||sha(css)!==stylesDigest)throw Error('官网卡面未验：快照没有匹配的同批官网样式');
 const names=fontNames(css);
 if(!names.length||!Array.isArray(expected)||JSON.stringify(expected)!==JSON.stringify(names))
  throw Error('官网卡面未验：同批 KaTeX 字体清单不完整');
 const fonts=new Map(names.map(n=>{
  const encoded=assets.get('media/'+n);
  const font=Buffer.from(encoded||'','base64');
  if(!validWoff2(font)||font.toString('base64')!==encoded)throw Error('官网卡面未验：字体无效 '+n);
  return [n,font];
 }));
 return {css,fonts};
}
function readSnapshot(s){
 const {meta}=s,assets=new Map(s.assets);
 if(s.assets.length!==assets.size||assets.size!==Object.keys(meta.files).length||
    [...assets].some(([n,v])=>!Object.hasOwn(meta.files,n)||typeof v!=='string'||sha(v)!==meta.files[n]))
  throw Error('已验快照哈希不一致');
 return {meta,assets};
}
const refs=s=>[...new Set([...s.matchAll(/["']\.\/((?:chunk|main)-[A-Z0-9]+\.js)["']/g)].map(m=>m[1]))];
async function acquire(fullCard=false,entry,signal=AbortSignal.timeout(120000)){
 entry??=await get(website,signal);
 const initial=[...new Set([...entry.matchAll(/https:\/\/cdn-ali\.markji\.com\/markji\/frontend\/prod\/([\w-]+\.js)["']/g)].map(m=>m[1]).filter(n=>chunk.test(n)))];
 if(!initial.some(n=>n.startsWith('main-')))throw Error('官网入口未找到或 CDN 结构已变');
 const all=new Map(); let todo=initial;
 while(todo.length){
  if(all.size+todo.length>500)throw Error('官网依赖数量超出试验上限');
  for(let i=0;i<todo.length;i+=6)await Promise.all(todo.slice(i,i+6).map(async n=>all.set(n,await get(cdn+n,signal))));
  todo=[...new Set([...all.values()].flatMap(refs))].filter(n=>!all.has(n));
 }
 const one=(values,label)=>{if(values.length!==1)throw Error(label+'候选数：'+values.length);return values[0]};
 const [editor,editorSource]=one([...all].filter(([,s])=>s.includes('setCardPreviewList(){')&&s.includes('splitBulkImportContent(')&&s.includes('"card-preview"')),'导入预览入口');
 const m=editorSource.match(/getCardPreviewList\([^)]*\)\{return \w+\.map\(\w+=>\{let \w+=([\w$]+)\(/);
 if(!m)throw Error('找不到预览实际调用的正文解析函数');
 const imports=[...editorSource.matchAll(/import\{([^}]+)\}from["']\.\/(chunk-[A-Z0-9]+\.js)["']/g)];
 const resolved=imports.flatMap(i=>i[1].split(',').map(x=>x.trim().split(/\s+as\s+/)).filter(([a,b])=>(b||a)===m[1]).map(([name])=>({file:i[2],name})));
 const parser=one(resolved,'正文解析模块');
 const [renderer,renderSource]=one([...all].filter(([,s])=>s.includes('selectors:[["markji-card"]]')&&s.includes('katex-error')&&s.includes('renderToString:')),'公式渲染模块');
 const k=one([...renderSource.matchAll(/([\w$]+)=\{version:"[^"]+",render:[\w$]+,renderToString:[\w$]+,ParseError:/g)],'公式引擎导出');
 const assets=new Map();
 function keep(n){if(assets.has(n))return;const s=all.get(n);if(!s)throw Error('依赖缺失 '+n);assets.set(n,s);refs(s).forEach(keep)}
 keep(parser.file);keep(renderer);
 if(all.has('polyfills-DEWIADCV.js'))keep('polyfills-DEWIADCV.js');
 let paint;
 if(fullCard){
  assets.set(editor,editorSource);
  const stylesheet=one([...new Set([...entry.matchAll(/https:\/\/cdn-ali\.markji\.com\/markji\/frontend\/prod\/([\w-]+\.css)["']/g)]
   .map(m=>m[1]).filter(n=>stylesName.test(n)))],'官网入口样式');
  const css=await get(cdn+stylesheet,signal),fonts=fontNames(css);
  if(sha(css)!==stylesDigest||!fonts.length)throw Error('官网卡面未验：官网样式已变或字体清单未识别');
  assets.set(stylesheet,css);
  await Promise.all(fonts.map(async n=>{
   const {stdout:font}=await run('curl.exe',['-fsS','--max-time','12',cdn+'media/'+n],
    {signal,maxBuffer:500000,windowsHide:true,encoding:'buffer'});
   if(!validWoff2(font))throw Error('官网卡面未验：官网下载的字体无效 '+n);
   assets.set('media/'+n,font.toString('base64'));
  }));
  paint={entrySha256:sha(entry),stylesheet,fonts};
  const png=await run('curl.exe',['-fsS','--max-time','8',website+imageErrorPath],
   {signal,maxBuffer:1e6,windowsHide:true,encoding:'buffer'}).then(r=>r.stdout,()=>null);
  if(png?.subarray(0,8).equals(Buffer.from('89504e470d0a1a0a','hex')))assets.set(imageErrorKey,png.toString('base64'));
 }
 const meta={origin:website,fetchedAt:new Date().toISOString(),editor,editorSha256:sha(editorSource),parser,renderer,katex:k[1],...(paint?{paint}:{}),files:Object.fromEntries([...assets].sort().map(([n,s])=>[n,sha(s)]))};
 return {assets,meta};
}
function normalizeWebPaste(raw){
 const lines=raw.replace(/\r\n?/g,'\n').split('\n');
 let first=0;
 while(first<lines.length&&!lines[first].trim())first++;
 // The header is container metadata only when both fields occur together at the start.
 if(lines[first]?.startsWith('牌组名称：')&&lines[first+1]?.startsWith('牌组简介：')){
  lines[first]='';lines[first+1]='';
 }
 let lastWord=-1;
 for(let i=0;i<=lines.length;i++){
  if(i===lines.length||lines[i].startsWith('###')){
   if(lastWord>=0&&lines[lastWord]==='===')lines[lastWord]='';
   lastWord=-1;
  }else if(lines[i].trim())lastWord=i;
 }
 return lines.join('\n');
}
function officialSplitter(source){
 if(sha(source)!==editorDigest)throw Error('官网 TXT 分卡器未验：导入模块版本不匹配');
 const start=source.indexOf('splitBulkImportContent(e){');
 const mark=source.indexOf('markDuplicateChapters(e){',start);
 const skip=source.indexOf('mergeCardsIntoFirstSameNameChapter(e){',mark);
 const cards=source.indexOf('getCardList(e,t,i){',skip);
 const end=source.indexOf('checkCardAndChapterLength(){',cards);
 if(!(start>=0&&start<mark&&mark<skip&&skip<cards&&cards<end&&end-start<10000))
  throw Error('官网 TXT 分卡器未验：方法边界未识别');
 // Execute only the pinned splitter methods; no app startup, I/O, or account state.
 const code=new vm.Script('(()=>{const ranges=[],c={'+source.slice(start,mark)+','+
  source.slice(mark,skip)+','+source.slice(cards,end)+
  ',bulkImportContent:input,parserSetting:{chapter_marker:{use_type:"DEFAULT"}},'+
  'appliedParserSettingValue:{chapter_marker:"###",card_separator:"\\n===\\n",answer_line:"\\n---\\n"},'+
  'highlightConfigSub:{next(){}},getCreatedChapter(){}};'+
  'return {chapters:c.splitBulkImportContent(r=>ranges.push(r)),ranges}})()');
 return input=>code.runInNewContext({input},{timeout:1500,contextCodeGeneration:{strings:false,wasm:false}});
}
function auditOfficialImport(split,raw,inventory){
 const pasted=normalizeWebPaste(raw), direct=raw.replace(/\r\n?/g,'\n');
 const flatten=({chapters,ranges})=>{
  let at=0;return chapters.flatMap((ch,chapterIndex)=>ch.cards.map(body=>{
   const {start,end}=ranges[at++];
   return {chapter:ch.isAutoCreate?null:ch.name,sourceLine:start,sourceLastLine:end,body,chapterIndex};
  }));
 };
 const directCards=flatten(split(direct)), expected=flatten(split(pasted)), lines=pasted.split('\n');
 const shape=({chapter,sourceLine,sourceLastLine})=>({chapter,sourceLine,sourceLastLine});
 const disagreements=[];
 for(let i=0;i<Math.max(expected.length,inventory.length);i++){
  const a=inventory[i],b=expected[i];
  if(!a||!b||a.chapter!==b.chapter||a.sourceLine!==b.sourceLine||a.sourceLastLine!==b.sourceLastLine||
     b.body!==lines.slice(a.sourceLine-1,a.sourceLastLine).join('\n').trim())disagreements.push(i+1);
 }
 const directPasteMatches=directCards.length===expected.length&&directCards.every((a,i)=>{
  const b=expected[i];return a.chapter===b.chapter&&a.body===b.body;
 });
 return {splitter:'official-web-default',editorSha256:editorDigest,webPasteSha256:sha(pasted),webPaste:pasted,
  rawPasteMatches:directPasteMatches,rawPasteCardCount:directCards.length,cardCount:expected.length,
  inventory:expected.map(shape),disagreements};
}
const css=`
*{box-sizing:border-box}body{margin:0;background:#fff;color:#303234;font:15px/1.55 -apple-system,BlinkMacSystemFont,"Microsoft YaHei",sans-serif}
.import-header{height:60px;border-bottom:1px solid #ededed;display:flex;justify-content:space-between;align-items:center;gap:12px;padding:0 24px}
.brand{display:flex;align-items:center;gap:8px;font-size:15px;font-weight:600}.brand img{width:24px;height:24px;object-fit:contain}
.modes{display:flex;background:#f4f4f4;border-radius:7px;padding:2px}.modes button{font:inherit;color:inherit;border:0;border-radius:5px;background:transparent;padding:4px 24px;cursor:pointer}.modes [aria-pressed=true]{background:#fff}
.workspace{display:grid;grid-template-columns:1fr 1fr;min-height:calc(100vh - 60px)}
.source-pane{padding:22px 5.2% 28px}.preview-pane{background:#f6f6f6;padding:22px 5.2% 28px 10.5%;min-width:0}
.pane-title{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0 0 12px;font-size:16px;font-weight:400}
.preview-pane .pane-title{padding-bottom:14px;border-bottom:1px solid #ececec}.muted{font-size:13px;color:#777;white-space:nowrap}
.bulk-import-editor{display:flex;border:2px solid #ececec;height:calc(100vh - 155px);min-height:240px}.bulk-import-editor:focus-within{border-color:#60ad9b}
textarea{display:block;flex:1;min-width:0;height:100%;resize:none;border:0;outline:none;padding:18px 20px;font:inherit;color:inherit;background:transparent;line-height:1.6}
textarea::placeholder{color:#737373;font-style:italic}
.gutter{display:none;overflow:hidden;flex:0 0 42px;text-align:right;background:#f7f7f7;color:#888;padding:18px 8px;font:inherit;line-height:24px;margin:0;user-select:none}.professional .gutter{display:block}
.professional textarea{white-space:pre;overflow:auto;line-height:24px}
.workspace{position:relative}.jump-controls{display:none;position:absolute;z-index:2;left:50%;top:clamp(85px,17vh,145px);transform:translateX(-50%);flex-direction:column;border:3px solid #fff;border-radius:22px;background:#fff;box-shadow:0 0 0 1px #ececec}
.professional .jump-controls{display:flex}.jump-controls button{border:0;background:#f5f5f5;color:#333;width:34px;height:34px;font-size:20px;cursor:pointer}.jump-controls button:first-child{border-radius:18px 18px 0 0;margin-bottom:1px}.jump-controls button:last-child{border-radius:0 0 18px 18px}.jump-controls button:hover:not(:disabled){background:#e4f2ed}.jump-controls button:disabled{color:#aaa;cursor:default}
.card-preview.is-active article{border-color:#60ad9b}.evidence .jump-controls{display:none}
.equation-state{display:block;color:#666}
@media(max-width:680px){.jump-controls{left:auto;right:6px;transform:none}}
.evidence .workspace{display:block}.evidence .source-pane,.evidence .modes,.evidence .chapter-preview,.evidence .card-preview[hidden]{display:none}.evidence .preview-pane{padding:22px}
.evidence .workspace{min-height:100vh}.evidence .card-index{min-width:2em}
.evidence .import-header,.evidence .preview-pane>.pane-title,.evidence .card-index{display:none}
.evidence .preview-pane{background:white;padding:0}
.evidence .card-preview{margin:0}
.evidence article{border:0;border-radius:0;padding:14px 18px}
.evidence .evidence-side{display:block;font-size:12px;color:#555;margin:2px 0 6px}
.evidence .evidence-state{display:block;font-size:12px;color:#555;border-top:1px solid #ddd;margin:10px 0 6px;padding-top:6px}
details{position:relative;flex:none;font-size:13px;color:#519f8f}summary{cursor:pointer;list-style:none}summary::-webkit-details-marker{display:none}
.help-text{position:absolute;right:0;top:100%;z-index:1;min-width:180px;padding:10px 12px;border:1px solid #eee;border-radius:5px;background:#fff;color:#555}
.chapter-preview{display:block;color:#519f8f;margin:10px 0}.card-preview{display:flex;align-items:flex-start;gap:10px;margin:0 0 12px}.card-index{color:#888;font-size:12px;padding-top:10px}
article{min-width:0;flex:1;background:#fff;border:1px solid #eee;border-radius:5px;padding:10px 14px}p{margin:1px 0;white-space:pre-wrap;overflow-wrap:anywhere}hr{border:0;border-top:1px dashed #d3d3d3}
.bad,.unknown{display:block;padding:4px 8px;color:#9a2530;background:#fff2f2}.unknown{color:#6b5800;background:#fffae8}img{max-width:100%}.empty{margin:12px 0}
.live-card-content{min-width:0;flex:1}.live-media-note{display:block;margin:4px 2px;color:#666;font-size:12px}
.live-preview:not(.evidence) .live-card-content>article{padding:15px 32px}
.live-preview:not(.evidence){--source-edge:2.6vw}
.live-preview:not(.evidence) .import-header{padding-left:var(--source-edge)}
.live-preview:not(.evidence) .source-pane{padding-inline:var(--source-edge)}
/* The official PNG has 33px of transparent canvas before the mark. */
.live-preview .brand img{width:32px;height:32px;flex:none;margin-left:-2.75px}
.live-preview:not(.evidence) .source-pane :is(textarea,.gutter){
 font:14px/21px "PingFang SC","Helvetica Neue","Microsoft Yahei","Hiragino Sans GB","Microsoft Sans serif","WenQuanYi Micro Hei",sans-serif;
 letter-spacing:normal
}
.live-preview:not(.evidence) .source-pane textarea{padding:20px}
.live-preview:not(.evidence) .source-pane .gutter{padding-block:20px}
.preview-links{display:grid;gap:0;margin-top:10px;flex:none}
.preview-links button,.preview-links a{display:block;width:100%;min-height:44px;padding:0;color:#267e6f;text-align:left;font:inherit;font-size:14px;line-height:44px;border:0;background:none;text-decoration:none;cursor:pointer}
.preview-links button:hover,.preview-links a:hover{text-decoration:underline}
.preview-links button:disabled{cursor:wait}
.preview-link-status{font-size:13px;color:#77592e}
@media(max-width:680px){.workspace{grid-template-columns:1fr}.bulk-import-editor{height:270px}.preview-pane,.source-pane{padding:18px}.pane-title{font-size:14px}}
@media(max-width:680px){
 .live-preview:not(.evidence){--source-edge:18px}
 .live-preview:not(.evidence) .live-card-content>article{padding-inline:clamp(14px,5vw,32px)}
}
/* Like the official importer, the right pane itself scrolls, including its title. */
@media(min-width:681px) and (min-height:300px){
 .live-preview:not(.evidence){--source-edge:5vw}
 .live-preview:not(.evidence) .workspace{height:calc(100dvh - 60px);min-height:0}
 .live-preview:not(.evidence) .source-pane{display:flex;flex-direction:column;min-height:0;overflow-y:auto;padding-block:12px 10px}
 .live-preview:not(.evidence) .source-pane .pane-title{flex:0 0 44px;margin:0}
 .live-preview:not(.evidence) .bulk-import-editor{height:auto;flex:1 0 110px;min-height:110px}
 .live-preview:not(.evidence) .preview-pane{min-height:0;overflow-y:auto;overscroll-behavior-y:contain;padding-bottom:120px}
}
`;
function browserCode(raw,meta,focus=0,official=false,scroll=0,fullCard=false,mediaEntries=[],cardWidth=null,interactive=false){
 return `const brand=document.createElement('div');
brand.className='brand';
const brandIcon=document.createElement('img');brandIcon.src='/mc4-logo.svg';brandIcon.alt='';brand.append(brandIcon);
brand.append('检查平台');document.querySelector('.import-header').prepend(brand);
const {${meta.parser.name}:parse}=await import('/b/${meta.parser.file}');
const {offlineKatex:katex,OfflineEquation}=await import('/b/${meta.renderer}');
const fullCard=${fullCard};
const interactive=${interactive};
const media=new Map(${JSON.stringify(mediaEntries)});
let officialCard;
if(fullCard){
 const css=document.createElement('link');css.rel='stylesheet';css.href='/official.css';
 await new Promise((ok,fail)=>{css.onload=ok;css.onerror=fail;document.head.append(css)});
 const adapter=await import('/official-editor.mjs');
 const root=await adapter.startEditor('polyfills-DEWIADCV.js',[...media],{interactive});
 officialCard={...adapter,...root};
}
if(${official}){const css=document.createElement('link');css.rel='stylesheet';css.href='/official-equation.css';await new Promise((ok,fail)=>{css.onload=ok;css.onerror=fail;document.head.append(css)})}
const source=document.querySelector('textarea'),out=document.querySelector('main'),previewPane=out.parentElement;
document.querySelector('.source-pane .pane-title span').textContent='TXT预览';
const focus=${focus};
if(focus||fullCard&&!interactive)document.body.classList.add('evidence');
if(interactive)document.body.classList.add('live-preview');
const chromeButton=document.querySelector('[data-open-chrome]');
if(chromeButton)chromeButton.onclick=async()=>{
 chromeButton.disabled=true;
 const status=document.querySelector('.preview-link-status');
 status.hidden=true;
 try{
  if(!(await fetch('/open-chrome',{method:'POST'})).ok)throw Error('Chrome launch failed');
 }catch{
  status.textContent='无法打开 Chrome，请把当前预览地址复制到 Chrome 浏览器。';
  status.hidden=false;
 }finally{chromeButton.disabled=false}
};
const cardWidth=${cardWidth};
if(cardWidth)Object.assign(out.style,{width:cardWidth+'px',overflowX:'clip'});
source.value=${JSON.stringify(raw)};
const gutter=document.querySelector('.gutter');
function lineNumbers(){gutter.textContent=source.value.split('\\n').map((_,i)=>i+1).join('\\n');gutter.scrollTop=source.scrollTop}
for(const button of document.querySelectorAll('.modes button'))button.onclick=()=>{
 document.body.classList.toggle('professional',button.dataset.mode==='professional');
 for(const peer of document.querySelectorAll('.modes button'))peer.setAttribute('aria-pressed',String(peer===button));
 lineNumbers();
};
source.addEventListener('scroll',()=>{gutter.scrollTop=source.scrollTop});
const add=(p,t,s,c)=>{let e=document.createElement(t);if(s!==undefined)e.textContent=s;if(c)e.className=c;p.append(e);return e};
const compactCardText=text=>text.replace(/[\\s\\u200B\\uFEFF]/g,'');
const hasSubstantiveText=text=>/[^\\s\\p{Default_Ignorable_Code_Point}]/u.test(text);
const controls=add(document.querySelector('.workspace'),'div',undefined,'jump-controls');
controls.setAttribute('role','group');controls.setAttribute('aria-label','源文与卡片跳转');
const left=add(controls,'button','←'),right=add(controls,'button','→');
for(const [button,label] of [[left,'跳到 TXT 源文'],[right,'跳到对应卡片']]){button.title=label;button.setAttribute('aria-label',label);button.disabled=true}
let ranges=[],active;
function highlight(item){
 active?.row.classList.remove('is-active');active=item;item.row.classList.add('is-active');
}
function toSource(item){
 if(!item)return;highlight(item);source.focus({preventScroll:true});source.setSelectionRange(item.start,item.end);
 const line=source.value.slice(0,item.start).split('\\n').length-1;
 const lineHeight=parseFloat(getComputedStyle(source).lineHeight);
 source.scrollTop=Math.max(0,line*lineHeight-source.clientHeight/3);gutter.scrollTop=source.scrollTop;
 if(source.getBoundingClientRect().top<0)source.scrollIntoView({block:'nearest'});
}
function independentPreview(){return getComputedStyle(previewPane).overflowY==='auto'}
left.onclick=()=>{
 const pane=independentPreview()?previewPane.getBoundingClientRect():null;
 const top=Math.max(0,pane?.top??0),bottom=Math.min(innerHeight,pane?.bottom??innerHeight);
 toSource(active||ranges.find(({row})=>{const rect=row.getBoundingClientRect();return rect.bottom>top&&rect.top<bottom})||ranges[0]);
};
right.onclick=()=>{
 const offset=source.selectionStart,item=ranges.find(r=>r.start<=offset&&offset<=r.end);
 if(!item)return;highlight(item);
 if(independentPreview()){
  const row=item.row.getBoundingClientRect(),pane=previewPane.getBoundingClientRect();
  const inset=Math.max(0,(previewPane.clientHeight-row.height)/2);
  previewPane.scrollBy({top:row.top-pane.top-inset,behavior:'smooth'});
 }else item.row.scrollIntoView({block:'center',behavior:'smooth'});
};
let revision=0,liveHosts=[];
async function render(){
 const rev=++revision;delete document.body.dataset.result;lineNumbers();
 if(interactive){for(const host of liveHosts)officialCard.unmount(host);liveHosts=[];officialCard.errors.length=0}
 out.replaceChildren();ranges=[];active=undefined;let cards=0,inventory=[],findings=[],pending=[],coverage={equations:0,imageLoaded:0,imageFailed:0,answerLines:0};
 const mounts=[];
 let sectionStart=0;
 for(const [i,section] of source.value.split(/^###/m).entries()){
  const lines=section.split('\\n'),title=i?lines.shift().trim():'';
  if(!i)while(lines.length&&/^(?:[ \\t]*$|牌组(?:名称|简介)：)/.test(lines[0]))lines.shift();
  if(title&&lines.join('').trim())add(out,'small',title,'chapter-preview');
  const content=lines.join('\\n');let cursor=sectionStart+section.length-content.length;
  for(const [index,part] of content.split(/(^[ \\t]*===[ \\t]*$)/m).entries()){
   const base=cursor;cursor+=part.length;
   const body=part.trim();if(index%2||!body)continue;
   const start=base+part.length-part.trimStart().length;
   const row=add(out,'div',undefined,'card-preview');add(row,'span',String(++cards),'card-index');
   const prefix=source.value.slice(0,start),sourceLine=prefix.split('\\n').length;
   const sourceColumn=prefix.length-prefix.lastIndexOf('\\n');
   const position=offset=>{
    const prefix=body.slice(0,offset),lastBreak=prefix.lastIndexOf('\\n');
    return {line:sourceLine+prefix.split('\\n').length-1,
     column:lastBreak<0?sourceColumn+offset:offset-lastBreak};
   };
   const range=(from,to,kind)=>({kind,start:position(from),end:position(to),
    ...(kind==='card'?{}:{text:body.slice(from,to)})});
   const nodeRange=(n,pattern)=>Number.isInteger(n?.start)&&Number.isInteger(n?.stop)&&
    n.start>=0&&n.stop>=n.start&&n.stop<body.length&&(!pattern||pattern.test(body.slice(n.start,n.stop+1)))?
     range(n.start,n.stop+1,'parser_node'):undefined;
   inventory.push({card:cards,chapter:title||null,chapterIndex:i,sourceLine,sourceLastLine:sourceLine+body.split('\\n').length-1});
   const item={row,start,end:start+body.length,sourceRange:fullCard?range(0,body.length,'card'):undefined};ranges.push(item);
   row.onclick=()=>highlight(item);row.ondblclick=()=>{if(document.body.classList.contains('professional'))toSource(item)};
   if(focus&&focus!==cards)row.hidden=true;
   if(fullCard&&focus&&focus!==cards)continue;
   const a=add(interactive?add(row,'div',undefined,'live-card-content'):row,'article');let side='front';
   if(focus===cards)add(a,'small','题面','evidence-side').dataset.side='front';
   const issue=(kind,value,sourceRange)=>findings.push({card:cards,side,kind,value,sourceRange});
   function show(p,n){
    switch(n.type){
     case 'paragraph': {const q=add(p,'p');n.paragraph.children.forEach(x=>show(q,x));break}
     case 'textRun': {const t=n.textRun.text;p.append(document.createTextNode(t));if(/<\\/?[a-z][^>]*>|\\[(?:E|F|Pic)#/i.test(t))issue('possible_raw_markup',t);break}
     case 'answerLine':add(p,'hr');side='back';coverage.answerLines++;if(focus===cards)add(p,'span','答案面','evidence-side').dataset.side='back';break;
     case 'equation': {
      if(OfflineEquation){
       const clozes=(n.equation.children||[]).filter(x=>x.type==='cloze').map(x=>x.cloze.index);
       const frame=add(p,p===a?'div':'span');
       const states=clozes.length?[true,false]:[false];
       let failed=false;
       for(const hidden of states){
        const wrap=add(frame,'span');wrap.style.display='block';
        if(clozes.length)add(wrap,'small',hidden?'隐藏答案':'显示答案','equation-state');
        const q=add(wrap,'span',undefined,'official-equation');
        const renderer=new OfflineEquation(q);
        try{
         renderer.render(n.equation,{displayMode:p===a,hiddenClozeIndexes:new Set(hidden?clozes:[])});
         const err=q.querySelector('.katex-error');
         if(err){failed=true;findings.push({card:cards,side,kind:'formula_error',state:clozes.length?(hidden?'hidden':'revealed'):undefined,value:err.textContent})}
         else if(!clozes.length){
          // Unknown commands can render as red inline KaTeX text, without a .katex-error wrapper.
          const exposed=[...q.querySelectorAll('.katex-html span[style]')].find(e=>{
           const t=e.textContent;return e.style.color==='rgb(204, 0, 0)'&&t.charCodeAt(0)===92&&/^[A-Za-z]+$/.test(t.slice(1));
          });
          if(exposed)try{katex.renderToString(n.equation.expression,{throwOnError:true,strict:'ignore'})}
          catch(e){if(!(e instanceof katex.ParseError))throw e;failed=true;issue('formula_error',exposed.textContent)}
         }
        }finally{renderer.destroy()}
       }
       if(!failed)coverage.equations++;
       break;
      }
      if(n.equation.children?.length){issue('unsupported','equation_cloze');add(p,'span',n.equation.expression,'unknown');break}
      const q=add(p,'span');if(p===a)q.style.display='block';
      const opts={output:'mathml',strict:'ignore'};
      try{katex.render(n.equation.expression,q,{...opts,throwOnError:true});coverage.equations++;issue('equation_renderer_unverified',n.equation.expression)}
      catch(e){if(!(e instanceof katex.ParseError))throw e;issue('generic_formula_unverified',n.equation.expression);katex.render(n.equation.expression,q,{...opts,throwOnError:false,errorColor:'#a92c36'})}
      break
     }
     case 'gallery':n.gallery.children.forEach(x=>show(p,x));break;
     case 'image': {
      const id=n.image.imageId, card=cards, imageSide=side;
      if(!document.body.dataset.demo||!['demo-ok','demo-missing'].includes(id)){issue('image_unverified',id);add(p,'span','图片未验证：'+id,'unknown');break}
      const img=add(p,'img');img.alt=id;
      pending.push(new Promise(resolve=>{
        img.onload=()=>{coverage.imageLoaded++;resolve()};
        img.onerror=()=>{coverage.imageFailed++;findings.push({card,side:imageSide,kind:'image_failed',value:id});img.replaceWith(Object.assign(document.createElement('span'),{className:'bad',textContent:'图片加载失败：'+id}));resolve()};
        img.src=id==='demo-ok'?'/ok.svg':'/missing.png';
      }));break
     }
     default:issue('unsupported',n.type);add(p,'span','未验证 '+n.type+'：'+body.slice(n.start,n.stop+1),'unknown');
    }
   }
   const nodes=parse(body);
   if(!fullCard)nodes.forEach(n=>show(a,n));
   else{
    let clozes=false,answerLines=0;const equations=[],images=[],audios=[];
    const expected={front:{runs:[],content:false,textClozes:0},back:{runs:[],content:false,textClozes:0}};
    const tagPattern=/\\[(?:E|F|T|P|Choice|Pic|Audio|Card|URL)#/gi;
    const hasRawMarkup=n=>{
     const text=n.textRun.text;
     if(/<\\/?[a-z][^>]*>/i.test(text))return true;
     const visible=[...text.matchAll(tagPattern)];
     if(!visible.length)return false;
     // Suppress only when the corresponding source span proves an explicit escape.
     if(!Number.isInteger(n.start)||!Number.isInteger(n.stop))return true;
     const raw=body.slice(n.start,n.stop+1), candidates=[...raw.matchAll(tagPattern)];
     return candidates.length!==visible.length||candidates.some((m,i)=>{
      let j=n.start+m.index;
      while(j>0&&body.charCodeAt(j-1)===92)j--;
      return m[0]!==visible[i][0]||(n.start+m.index-j)%2===0;
     });
    };
    const inspect=n=>{
     switch(n.type){
      case 'paragraph': n.paragraph.children.forEach(inspect); break;
      case 'textRun': {
       const run=compactCardText(n.textRun.text);
       if(run&&hasSubstantiveText(run)){expected[side].runs.push(run);expected[side].content=true}
       else if(/\\p{Default_Ignorable_Code_Point}/u.test(n.textRun.text))
        expected[side].invisibleText??=nodeRange(n);
       if(hasRawMarkup(n))issue('possible_raw_markup',n.textRun.text,nodeRange(n));
       break;
      }
      case 'answerLine': side='back';coverage.answerLines++;answerLines++;break;
      case 'equation': {
       expected[side].content=true;coverage.equations++;
       equations.push({input:n.equation,side,sourceRange:nodeRange(n,/^\\[E#/)});
       clozes||=n.equation.children?.some(x=>x.type==='cloze')||false;
       break;
      }
      case 'cloze': expected[side].content=true;expected[side].textClozes++;clozes=true;break;
      case 'gallery':n.gallery.children.forEach(inspect);break;
      case 'image':
       expected[side].content=true;
       images.push({id:n.image.imageId,mask:n.image.maskId,side,sourceRange:nodeRange(n,/^\\[Pic#/i)});
       if(n.image.maskId)issue('image_mask_unverified',n.image.imageId,images.at(-1).sourceRange);
       break;
      case 'audio': {
       expected[side].content=true;
       const sourceRange=nodeRange(n,/^\\[Audio#/i),id=n.audio.audioId;
       if(!id?.trim())issue('audio_reference_unverified','音频缺少 ID/ 引用',sourceRange);
       audios.push({side,id,sourceRange});
       n.audio.children?.forEach(inspect);
       break;
      }
      case 'choice':expected[side].content=true;issue('choice_interaction_unverified','编辑预览会标出正确选项；学习端交互与答案隐藏未验',nodeRange(n));break;
      default:expected[side].content=true;issue('official_editor_node_unverified',n.type,nodeRange(n));
     }
    };
    nodes.forEach(inspect);
    if(!answerLines&&/(?:^|\\n)---$/.test(body)){
     findings.push({card:cards,side:'front',kind:'dangling_answer_divider_unverified',
      value:'卡末 --- 显示为题面文本；检查是否漏写答案，或是否有意显示分隔符',
      sourceRange:range(body.length-3,body.length,'literal')});
    }
    for(const face of answerLines?['front','back']:['front']){
     if(!expected[face].content){
      const invisible=expected[face].invisibleText;
      findings.push({card:cards,side:face,kind:'body_side_empty',
       value:invisible?'仅含不可见格式字符，未形成正文':face==='front'?'题面解析后无正文':'有答案线，但答案面解析后无正文',
       sourceRange:invisible});
     }
    }
    const card=cards,host=officialCard.mount(a,nodes);
    if(interactive)liveHosts.push(host);
    if(clozes&&focus===card){
     const front=a.querySelector('[data-side="front"]');
     front.dataset.state='hidden';
     front.textContent='题面 · 挖空未揭晓';
    }
    mounts.push({card,host,equations,images,audios,expected,answerLines,state:clozes?'hidden':undefined});
    if(clozes&&!interactive){
     const label=add(a,'small','揭晓挖空','evidence-state');
     if(focus===card)Object.assign(add(a,'small','题面','evidence-side').dataset,{side:'front',state:'revealed'});
     mounts.push({card,host:officialCard.mount(a,nodes),equations,images,audios,expected,answerLines,state:'revealed',label});
    }
   }
  }
  sectionStart+=section.length+3;
 }
 left.disabled=right.disabled=!ranges.length;
 await Promise.all(pending);if(${official})await document.fonts.ready;
 let katexFontLoad,clozeCoverage;
 const formulaElements=[], imageElements=[];
 if(fullCard){
  await officialCard.settleEditors();
  const revealed=await Promise.all(mounts.filter(x=>x.state==='revealed').map(async x=>{
   try{return await officialCard.revealEditor(x.host)}
   catch{return false}
  }));
  await officialCard.settleEditors();
  await document.fonts.ready;
  katexFontLoad=[...document.fonts].filter(f=>f.family.includes('KaTeX')&&f.status!=='unloaded')
   .map(f=>({family:f.family,weight:f.weight,style:f.style,status:f.status}));
  clozeCoverage=[];
  let revealIndex=0;
  for(const {card,host,state,equations,images,audios,expected,answerLines,label} of mounts){
   const markers=host.querySelectorAll('markji-answer-line'),marker=markers[0];
   const sideOf=element=>element&&marker&&(marker.compareDocumentPosition(element)&Node.DOCUMENT_POSITION_FOLLOWING)?'back':'front';
   const put=(kind,value,element,sourceRange)=>{
    const finding={card,kind,value,state,side:sideOf(element),sourceRange};
    findings.push(finding);
    if(focus===card&&element&&['formula_error','possible_formula_source'].includes(kind))formulaElements.push([finding,element]);
   };
   const editor=host.querySelector('[data-slate-editor]');
   if(!editor)put('official_editor_unverified','missing editor DOM');
   else if(markers.length!==answerLines)findings.push({card,side:'back',kind:'rendered_answer_line_unverified',state,value:'官网组件的答案线与解析结果不一致'});
   else{
    for(const face of ['front','back']){
     const wanted=audios.filter(a=>a.side===face);
     const icons=[...editor.querySelectorAll('markji-audio .audio-icon svg')].filter(e=>{
      const r=e.getBoundingClientRect();
      return sideOf(e)===face&&r.width>0&&r.height>0&&getComputedStyle(e).visibility==='visible';
     });
     if(wanted.length!==icons.length)findings.push({card,side:face,state,kind:'audio_control_unverified',
      value:'音频按钮数量或位置与正文不一致',sourceRange:wanted[0]?.sourceRange});
     else for(const a of wanted)if(a.id?.trim()) findings.push({card,side:face,state,kind:'audio_playback_unverified',
      value:a.id,sourceRange:a.sourceRange});
    }
    const visible={front:'',back:''};
    for(const e of editor.querySelectorAll('[data-slate-string]')){
     if(e.getClientRects().length&&getComputedStyle(e).visibility==='visible')visible[sideOf(e)]+=compactCardText(e.textContent);
    }
    for(const face of ['front','back']){
     let offset=0;
     if(expected[face].runs.some(run=>{
      const match=visible[face].indexOf(run,offset);
      if(match<0)return true;
      offset=match+run.length;
      return false;
     }))findings.push({card,side:face,state,kind:'rendered_text_unverified',value:'解析出的普通正文未在对应面按序找到'});
    }
   }
   const eqHosts=[...host.querySelectorAll('markji-equation')];
   if(state){
    const hidden={front:0,back:0};
    for(const target of host.querySelectorAll(officialCard.hiddenSelector))hidden[sideOf(target)]++;
    const reveal=state==='revealed'?revealed[revealIndex++]:null;
    clozeCoverage.push({card,state,hidden,...(reveal?{reveal}:{})});
    if(state==='revealed'&&!reveal?.complete){
     label.textContent='揭晓挖空（未确认）';
     for(const face of hidden.front||hidden.back?['front','back'].filter(x=>hidden[x]):['front'])
      findings.push({card,side:face,state,kind:'official_editor_unverified',value:'cloze reveal not confirmed'});
    }
    if(state==='hidden'){
     const textHidden={front:0,back:0};
     for(const target of host.querySelectorAll('.cloze-wrapper.text-hide'))if(!target.closest('markji-equation'))textHidden[sideOf(target)]++;
     for(const face of ['front','back'])if(textHidden[face]<expected[face].textClozes)
      findings.push({card,side:face,state,kind:'official_editor_unverified',value:'text cloze hidden state not confirmed'});
     if(eqHosts.length===equations.length)for(let i=0;i<equations.length;i++){
      const equation=equations[i];
      if(equation.input.children?.some(x=>x.type==='cloze')&&!eqHosts[i].querySelector(officialCard.hiddenSelector))
       findings.push({card,side:equation.side,state,kind:'official_editor_unverified',
        value:'equation cloze hidden state not confirmed',sourceRange:equation.sourceRange});
     }
    }
   }
   const equationFor=element=>{
    if(eqHosts.length!==equations.length||markers.length!==answerLines)return;
    const i=eqHosts.indexOf(element?.closest('markji-equation'));
    return i>=0&&equations[i].side===sideOf(eqHosts[i])?equations[i]:undefined;
   };
   const imgHosts=[...host.querySelectorAll('markji-image')];
   for(const [i,{id,mask,side,sourceRange}] of images.entries()){
    const e=imgHosts.length===images.length?imgHosts[i]:null;
    const item=media.get(id), status=e?.dataset.exportImageState, img=e?.querySelector('img.content-img');
    const reference={card,side,state,imageIndex:i,value:id,sourceRange};
    if(item?.sha256&&!mask&&sideOf(e)===side&&status==='ready'&&img?.complete&&img.naturalWidth>0&&img.naturalHeight>0&&
       img.currentSrc===new URL(item.url,location.href).href){
     const r=img.getBoundingClientRect(),s=getComputedStyle(img), flags=[];
     const round=n=>Math.round(n*100)/100;
     const ratio=img.naturalHeight/img.naturalWidth;
     const scale=Math.min(r.width/img.naturalWidth,r.height/img.naturalHeight);
     if(!r.width||!r.height||s.visibility!=='visible'||Number(s.opacity)<.99)flags.push('paint_not_ready');
     if(ratio>=3)flags.push('source_tall');
     if(r.height>innerHeight)flags.push('spans_capture');
     if(scale>0&&scale<1/3)flags.push('strong_downscale');
     if(scale>=2)flags.push('strong_upscale');
     const frame=out.getBoundingClientRect();
     if(r.width>=.60*frame.width&&r.height>=.55*innerHeight)flags.push('viewport_dominant_image');
     if(r.left<frame.left-2||r.right>frame.right+2)flags.push('outside_card_width');
     const layout={naturalAspectHeightOverWidth:round(ratio),elementWidth:round(r.width),
      elementHeight:round(r.height),scaleEstimate:round(scale),fit:s.objectFit,flags};
     coverage.imageLoaded++;
     const itemEvidence={...reference,kind:'image_origin_unverified',imageState:status,
       imageSha256:item.sha256,width:img.naturalWidth,height:img.naturalHeight,layout};
     findings.push(itemEvidence);
     if(focus===card)imageElements.push([itemEvidence,img]);
     if(flags.includes('paint_not_ready')||flags.includes('outside_card_width'))
      findings.push({...reference,kind:'image_layout_unverified',layout});
     continue;
    }
    const kind=item&&(status==='error'||item.missing)?'local_image_failed':'image_unverified';
    if(kind==='local_image_failed')coverage.imageFailed++;
    const errorIcon=e?.querySelector('.error-pic-wrapper img');
    findings.push({...reference,kind,imageState:status??'not_rendered',
     ...(kind==='local_image_failed'?{imageFailureCause:item.missing?'mapped_file_missing':'component_load_error',
      errorPlaceholder:errorIcon?.naturalWidth>0?'loaded':'unverified'}:{})});
   }
   if(eqHosts.length!==equations.length||eqHosts.some(e=>!e.querySelector('.katex,.katex-error')))put('official_editor_unverified','missing equation output');
   for(const e of host.querySelectorAll('.katex-error'))put('formula_error',e.textContent,e,equationFor(e)?.sourceRange);
   for(const eq of eqHosts){
    const exposed=new Map();
    for(const e of eq.querySelectorAll('.katex-html span[style]')){
     const t=e.textContent;
     if(e.style.color==='rgb(204, 0, 0)'&&t.charCodeAt(0)===92&&/^[A-Za-z]+$/.test(t.slice(1)))exposed.set(t,e);
    }
    if(!exposed.size)continue;
    const {input,sourceRange}=equationFor(eq)??{};let invalid=false;
    if(input&&!input.children?.some(c=>c.type==='cloze'))try{katex.renderToString(input.expression,{throwOnError:true,strict:'ignore'})}
    catch(e){if(!(e instanceof katex.ParseError))throw e;invalid=true}
    for(const [t,e] of exposed)put(invalid?'formula_error':'possible_formula_source',t,e,sourceRange);
   }
   if(focus===card&&marker){
    const label=document.createElement('span');label.className='evidence-side';label.dataset.side='back';label.textContent='答案面';
    if(state)label.dataset.state=state;
    marker.after(label);
   }
   for(const e of host.querySelectorAll('p, markji-equation, .katex-display')){
    if(e.clientWidth>0&&e.scrollWidth>e.clientWidth+2)
     put('horizontal_overflow_unverified','官网卡面组件内容超出本地截图宽度',e,equationFor(e)?.sourceRange);
   }
  }
  if(officialCard.errors.length)throw Error('官网卡面预览初始化未完成：'+officialCard.errors.join('; '));
 }
 if(rev!==revision)return;
 if(interactive){
  const notes=new Map();
  for(const {card,kind} of findings){
   const message=kind.startsWith('audio_')?'音频播放未验':
    ['image_unverified','image_layout_unverified','image_mask_unverified','local_image_failed'].includes(kind)?'图片显示未验或加载失败':null;
   if(message){if(!notes.has(card))notes.set(card,new Set());notes.get(card).add(message)}
  }
  for(const [card,messages] of notes)add(ranges[card-1].row.querySelector('.live-card-content'),'small',
   [...messages].join(' · '),'live-media-note');
 }
 document.querySelector('#status').textContent=cards+' 张卡片';
 if(!cards)out.replaceChildren(),add(out,'p','无内容可预览','empty');
 let capture;
 if(focus){
  const row=ranges[focus-1]?.row;if(!row)throw Error('未找到指定卡片');
  const rect=row.getBoundingClientRect();
  const top=Math.floor(rect.top),bottom=Math.ceil(rect.bottom);
  const y=${scroll};
  const markers=[...row.querySelectorAll('[data-side]')].map(e=>({side:e.dataset.side,state:e.dataset.state,y:Math.round(e.getBoundingClientRect().top)}));
  const coveredFrom=Math.max(top,y),coveredTo=Math.min(bottom,y+innerHeight);
  const regions=markers.flatMap((m,i)=>coveredFrom<(markers[i+1]?.y??bottom)&&coveredTo>m.y?[{side:m.side,state:m.state}]:[]);
  const formulaLocations=formulaElements.flatMap(([f,e])=>{
   const boxes=[...e.getClientRects()].filter(x=>x.width>0&&x.height>0);
   if(!boxes.length||getComputedStyle(e).visibility!=='visible')return [];
   const {kind,value,side,state,sourceRange}=f;
   return [{kind,value,side,state,sourceRange,
    visibleInSegment:boxes.some(r=>r.bottom>coveredFrom&&r.top<coveredTo&&r.right>0&&r.left<(cardWidth??innerWidth))}];
  });
  const imageLocations=imageElements.map(([f,img])=>{
   const r=img.getBoundingClientRect(), width=cardWidth??innerWidth;
   let clipped=!img.checkVisibility({opacityProperty:true,visibilityProperty:true})||
    r.left<0||r.right>width||r.width<=0||r.height<=0||
    (getComputedStyle(img).objectFit==='cover'&&Math.abs(r.width/r.height-f.width/f.height)>.02);
   for(let parent=img.parentElement;!clipped&&parent&&parent!==row;parent=parent.parentElement){
    const {overflowX,overflowY}=getComputedStyle(parent),p=parent.getBoundingClientRect();
    const left=p.left+parent.clientLeft,top=p.top+parent.clientTop;
    clipped=overflowX!=='visible'&&(r.left<left-1||r.right>left+parent.clientWidth+1)||
     overflowY!=='visible'&&(r.top<top-1||r.bottom>top+parent.clientHeight+1);
   }
   const {side,state,imageIndex,value,imageSha256,layout}=f;
   const imageTop=Math.floor(r.top),imageBottom=Math.ceil(r.bottom);
   return {side,state,imageIndex,value,imageSha256,layout,imageTop,imageBottom,clipped};
  });
  if(y){document.body.style.transform='translateY(-'+y+'px)';document.documentElement.style.overflow='hidden'}
  capture={card:focus,top,bottom,y,viewWidth:innerWidth,viewHeight:innerHeight,cardWidth,
   coveredFrom,coveredTo,sides:[...new Set(regions.map(m=>m.side))],regions,
   ...(formulaLocations.length?{formulaLocations}:{}),
   ...(imageLocations.length?{imageLocations}:{}),
   horizontallyClipped:[...row.querySelectorAll('article, p, .official-equation, markji-editor, markji-equation, .katex-display, .equation')].some(e=>e.scrollWidth>e.clientWidth+2&&e.clientWidth>0)};
 }
 if(fullCard)for(const f of findings)f.sourceRange??=ranges[f.card-1]?.sourceRange;
 document.body.dataset.result=encodeURIComponent(JSON.stringify({cards,inventory,coverage,findings,capture,katexFontLoad,clozeCoverage,firstTwoLines:[...(out.querySelector('article')?.querySelectorAll('p')??[])].slice(0,2).map(e=>e.textContent)}));
}
let debounce,chain=Promise.resolve();
source.addEventListener('input',()=>{
 if(!interactive){void render();return}
 lineNumbers();clearTimeout(debounce);
 debounce=setTimeout(()=>{chain=chain.then(render).catch(error=>{
  document.querySelector('#status').textContent='官网卡面预览失败';
  add(out,'p',String(error.message??error),'bad');
 })},180);
});
if(interactive)await (chain=render());else await render();`;
}
function page(demoMode,live){
 const links='<nav class="preview-links" aria-label="浏览与项目链接">'+
  '<button type="button" data-open-chrome title="在 Chrome 打开本机预览；不会带上尚未保存的编辑">前往 Chrome 浏览器浏览</button>'+
  '<a href="https://moka-master.app.workbuddy.host/?sharecode=ZYHGDS4GEB" target="_blank" rel="noopener noreferrer">墨卡大师 网页</a>'+
  '<a href="https://github.com/Cognifair/memo-cardest" target="_blank" rel="noopener noreferrer">墨卡大师 Github</a>'+
  '<span class="preview-link-status" role="status" hidden></span></nav>';
 return `<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src ${live?"'self'":"'none'"}; object-src 'none'"><title>检查平台</title><style>${css}</style><body${demoMode?' data-demo="1"':''}><header class="import-header"><div class="modes" role="group" aria-label="编辑视图"><button data-mode="simple" aria-pressed="true">简单</button><button data-mode="professional" aria-pressed="false">专业</button></div></header><div class="workspace"><section class="source-pane"><div class="pane-title"><span>将内容粘贴到文本框中，调整文本格式生成多张卡片</span><details><summary>使用帮助</summary><div class="help-text">### 章节名<br>=== 分割卡片<br>--- 分隔正反面<br>内容仅在本地预览。</div></details></div><div class="bulk-import-editor"><pre class="gutter" aria-hidden="true"></pre><textarea aria-label="TXT 源文" spellcheck="false" placeholder="###章节名&#10;内容 1&#10;---&#10;答案 1&#10;===&#10;内容 2&#10;---&#10;答案 2"></textarea></div>${live?links:''}</section><section class="preview-pane"><h1 class="pane-title">卡片预览 <span id="status" role="status" class="muted">正在启动…</span></h1><main aria-label="卡片预览列表"></main></section></div><script type=module src="/app.mjs"></script></body></html>`;
}
// Mapped raster images need real decode and paint time before screenshot;
// Chrome's one-shot virtual-time screenshot can return a blank image layer.
async function renderMappedImages(chrome,profile,url,width,file){
 const child=spawn(chrome,['--headless','--no-first-run','--disable-extensions','--disable-background-networking',
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--user-data-dir='+profile,
  '--remote-debugging-port=0','--force-prefers-reduced-motion','--hide-scrollbars','about:blank'],
  {windowsHide:true,stdio:'ignore'});
 let startupError,socket,id=0;
 child.on('error',e=>{startupError=e});
 const pending=new Map();
 try{
  const deadline=Date.now()+18000;
  let target;
  do{
   if(startupError||child.exitCode!==null)throw startupError??Error('Chrome 截图进程提前退出');
   const port=await fs.readFile(path.join(profile,'DevToolsActivePort'),'utf8').catch(()=>null);
   if(port){
    const tabs=await fetch('http://127.0.0.1:'+Number(port.split('\n')[0])+'/json/list',
     {signal:AbortSignal.timeout(900)}).then(r=>r.json()).catch(()=>[]);
    target=tabs.find?.(t=>t.type==='page')?.webSocketDebuggerUrl;
   }
   if(!target)await delay(50);
  }while(!target&&Date.now()<deadline);
  if(!target)throw Error('等待本机截图会话启动超时');
  const endpoint=new URL(target);
  if(endpoint.hostname!=='127.0.0.1'&&endpoint.hostname!=='localhost')throw Error('拒绝非本机截图会话');
  socket=new WebSocket(target);
  await new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>reject(Error('连接本机截图会话超时')),3000);
   socket.addEventListener('open',()=>{clearTimeout(timer);resolve()},{once:true});
   socket.addEventListener('error',()=>{clearTimeout(timer);reject(Error('无法连接本机截图会话'))},{once:true});
  });
  socket.addEventListener('message',event=>{
   const message=JSON.parse(event.data),entry=pending.get(message.id);
   if(!entry)return;
   clearTimeout(entry.timer);pending.delete(message.id);
   if(message.error)entry.reject(Error(message.error.message));
   else entry.resolve(message.result);
  });
  socket.addEventListener('close',()=>{
   for(const entry of pending.values()){
    clearTimeout(entry.timer);entry.reject(Error('本机截图会话提前关闭'));
   }
   pending.clear();
  });
  const call=(method,params={})=>new Promise((resolve,reject)=>{
   if(socket.readyState!==WebSocket.OPEN){reject(Error('本机截图会话未连接'));return}
   const key=++id;
   const timer=setTimeout(()=>{pending.delete(key);reject(Error('本机截图会话超时：'+method))},20000);
   pending.set(key,{resolve,reject,timer});
   socket.send(JSON.stringify({id:key,method,params}));
  });
  await call('Emulation.setDeviceMetricsOverride',{width,height:766,deviceScaleFactor:1,mobile:false});
  await call('Page.navigate',{url});
  const evaluate=async(expression,awaitPromise=false)=>{
   const r=await call('Runtime.evaluate',{expression,awaitPromise,returnByValue:true});
   if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description??r.exceptionDetails.text);
   return r.result.value;
  };
  let ready;
  do{
   ready=await evaluate('document.body?.dataset.result ?? null').catch(()=>null);
   if(!ready)await delay(50);
  }while(!ready&&Date.now()<deadline);
  if(!ready)throw Error('本机图片页未产出预览结果');
  const painted=await evaluate(`(async()=>{
   const decoded=await Promise.allSettled([...document.querySelectorAll('img.content-img')]
    .filter(img=>img.complete&&img.naturalWidth>0).map(img=>img.decode()));
   await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
   return decoded.every(x=>x.status==='fulfilled');
  })()`,true);
  if(!painted)throw Error('至少一张本机图片尚未成功解码，截图待复核');
  const {data}=await call('Page.captureScreenshot',{format:'png',fromSurface:true,captureBeyondViewport:false});
  await fs.writeFile(file,Buffer.from(data,'base64'));
  return {...JSON.parse(decodeURIComponent(ready)),imageCapture:'decode_then_paint'};
 }finally{
  for(const entry of pending.values())clearTimeout(entry.timer);
  if(socket?.readyState===WebSocket.OPEN){
   socket.send(JSON.stringify({id:++id,method:'Browser.close'}));
   if(child.exitCode===null)await delay(250);
  }
  socket?.close();
  if(child.exitCode===null)child.kill();
 }
}
async function render(snapshot,raw,file,profile,demoMode,keepOpen=false,focus=0,scroll=0,width=940,fullCard=false,localMedia=new Map(),cardWidth=null,mediaPreflight=false,interactive=keepOpen,handoff=null){
 const {assets,meta}=snapshot;
 const source=assets.get(meta.renderer);
 const renderer=source.match(/([\w$]+)=class\{constructor\((\w+)\)\{this\.equationElement=\2,this\.clozeBorderAligner=null/);
 const clozeStyles=[...new Set([...source.matchAll(/'([^']*markji-equation-cloze-hidden>\.markji-equation-cloze-answer[^']*)'/g)].map(x=>x[1]))];
 // The experiment's stylesheet is only paired with the exact bundle it was tested against.
 const pinned='6ff604c01c280331f081eee72de0bf912afac1077937c35db25c85cc4b8869e8';
 const work=path.join(__dirname,'../work');
 const verifiedPaint=fullCard?snapshotStyles(snapshot):null;
 const global=verifiedPaint?.css??(meta.files[meta.renderer]===pinned?await fs.readFile(path.join(work,'official-styles.css'),'utf8').catch(()=>null):null);
 let equationCss='',fonts=verifiedPaint?.fonts??new Map();
 if(global&&meta.files[meta.renderer]===pinned&&renderer&&clozeStyles.length===1){
  const rules=fontRules(global);
  const layout=(global.match(/[^{}]+\{[^{}]*\}/g)||[]).filter(x=>x.slice(0,x.indexOf('{')).includes('.katex'));
  const names=fontNames(global);
  if(!fullCard)try{
   const dirs=(await fs.readdir(work)).filter(x=>/^equation-check-/.test(x));
   for(const n of names){for(const dir of dirs){const f=await fs.readFile(path.join(work,dir,n)).catch(()=>null);if(f){fonts.set(n,f);break}}}
  }catch{}
  if(names.length&&fonts.size===names.length&&layout.length)equationCss=rules.join('\n')+layout.join('\n')+clozeStyles[0].replaceAll('[_nghost-%COMP%]','.official-equation')+'.official-equation{--core-color:#36b59d}';
 }
 let editorAdapter,polyfills;
 if(fullCard){
  const name='polyfills-DEWIADCV.js';
  polyfills=assets.get(name);
  if(!equationCss||meta.editor!==editorName||meta.editorSha256!==editorDigest||meta.files[editorName]!==editorDigest||
     meta.renderer!=='chunk-N65SLLUP.js'||meta.parser.file!=='chunk-WVMAU7TU.js'||
     meta.files['chunk-WVMAU7TU.js']!==parserDigest||
     !polyfills||sha(polyfills)!=='29b9283edd6b2d7c7ac287b79c35c2f716c07b40908498a66a069b0f3fac629f'||
     meta.files['chunk-KH3H2LY6.js']!=='fe8deebb45ecc1d1cfe5dbbd65cab4ecc3224b36c44fc2b0b87df154cc27ff9f'||
     meta.files['chunk-YZONKEU3.js']!=='41cb3f4d3cc88ea68bbf93df3148957375db7e8d36b619c2a8283f8c61824550')
   throw Error('官网卡面未验：当前快照不是已验证的预览组件构建');
  editorAdapter=await fs.readFile(path.join(__dirname,'markji-official-editor.mjs'),'utf8');
 }
 const js=browserCode(raw,meta,focus,!!equationCss&&!fullCard,scroll,fullCard,
  [...localMedia].map(([id,{url,sha256,missing}])=>[id,{url,sha256,missing}]),cardWidth,interactive);
 const imageRoutes=new Map([...localMedia.values()].filter(x=>x.url).map(x=>[x.url,x]));
 const errorPlaceholder=fullCard&&assets.has(imageErrorKey)?Buffer.from(assets.get(imageErrorKey),'base64'):null;
 const chrome=process.env.MARKJI_CHROME||path.join(process.env.ProgramFiles||'C:/Program Files','Google/Chrome/Application/chrome.exe');
 const server=http.createServer((req,res)=>{
  const u=req.url;let data,type;
  if(u==='/open-chrome'&&keepOpen){
   const host='127.0.0.1:'+server.address().port,origin='http://'+host;
   if(req.method!=='POST'){res.writeHead(405,{Allow:'POST'}).end();return}
   if(req.headers.host!==host||req.headers.origin!==origin){res.writeHead(403).end();return}
   const child=spawn(chrome,[origin+'/'],{detached:true,stdio:'ignore'});
   child.once('error',()=>res.writeHead(503).end());
   child.once('spawn',()=>{child.unref();res.writeHead(204).end()});
   return;
  }
  if(u==='/'){data=page(demoMode,keepOpen);type='text/html'}
  else if(u==='/handoff-health'&&keepOpen&&handoff){data=JSON.stringify(handoff);type='application/json'}
  else if(u==='/mc4-logo.svg'){data=logo;type='image/svg+xml'}
  else if(u==='/app.mjs'){data=js;type='text/javascript'}
  else if(u==='/official-editor.mjs'&&fullCard){data=editorAdapter;type='text/javascript'}
  else if(u==='/b/polyfills-DEWIADCV.js'&&fullCard){data=polyfills;type='text/javascript'}
  else if(u==='/official.css'&&fullCard){data=global;type='text/css'}
  else if(u==='/official-equation.css'&&equationCss){data=equationCss;type='text/css'}
  else if(u.startsWith('/media/')&&fonts.has(u.slice(7))){data=fonts.get(u.slice(7));type='font/woff2'}
  else if(imageRoutes.has(u)){({data,type}=imageRoutes.get(u))}
  else if(errorPlaceholder&&u===imageErrorPath){data=errorPlaceholder;type='image/png'}
  else if(u==='/ok.svg'&&demoMode){data='<svg xmlns="http://www.w3.org/2000/svg" width="170" height="35"><rect width="170" height="35" rx="6" fill="#d8f1e7"/><text x="10" y="23" fill="#195741">Local image OK</text></svg>';type='image/svg+xml'}
  else if(u.startsWith('/b/')&&assets.has(u.slice(3))){const n=u.slice(3);data=assets.get(n)+(n===meta.renderer?'\nexport {'+meta.katex+' as offlineKatex};'+(equationCss?'\nexport {'+renderer[1]+' as OfflineEquation};':'\nexport const OfflineEquation=undefined;')+(fullCard?'\nexport const offlineEditorTokens={user:$a,ai:Yo,service:dn,message:$t,masks:Cr,debug:Im,audio:Wl,audioPlayer:su,hotkeys:Nn,dialog:Vo,popover:jr,empty:En,of:st,scroll:qp};':''):'');type='text/javascript'}
  if(data===undefined){res.writeHead(404).end();return}
  res.writeHead(200,{'Content-Type':type.startsWith('image/')?type:type+'; charset=utf-8',
   'X-Content-Type-Options':'nosniff','Cache-Control':'no-store'}).end(data);
 });
 await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(keepOpen?Number(process.env.MARKJI_PREVIEW_PORT||0):0,'127.0.0.1',resolve)});
 if(keepOpen){console.log('预览窗口：http://127.0.0.1:'+server.address().port+'/ （Ctrl+C 关闭）');return}
 try{
 const url='http://127.0.0.1:'+server.address().port+'/';
 let result;
 if(fullCard&&(localMedia.size||mediaPreflight))result=await renderMappedImages(chrome,profile,url,width,file);
 else{
  const {stdout}=await run(chrome,['--headless','--no-first-run','--disable-extensions','--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--user-data-dir='+profile,'--window-size='+width+',920','--force-device-scale-factor=1','--hide-scrollbars','--virtual-time-budget=7500','--screenshot='+file,'--dump-dom',url],{maxBuffer:8e6,timeout:25000,windowsHide:true});
  const match=stdout.match(/<body[^>]* data-result="([^"]+)"/);
  if(!match)throw Error('离线冷启动未产出预览结果');
  result=JSON.parse(decodeURIComponent(match[1]));
 }
 if(fullCard&&(!Array.isArray(result.katexFontLoad)||result.katexFontLoad.some(f=>f.status!=='loaded')))
  throw Error('官网卡面未验：浏览器未成功加载所用 KaTeX 字体');
 let png=await fs.readFile(file);if(png.length<29||png.subarray(1,4).toString()!=='PNG')throw Error('未生成有效 PNG');
 if(result.capture){
  if(result.imageCapture)result.capture.imageCapture=result.imageCapture;
  result.capture.pngWidth=png.readUInt32BE(16);
  if(result.capture.pngWidth<result.capture.viewWidth||png.readUInt32BE(20)<result.capture.viewHeight)
   throw Error('PNG 未覆盖实测视口：'+JSON.stringify(result.capture));
  const {png:trimmed,pixelStatus}=inspectCardPng(png,result.capture.coveredTo-result.capture.y,cardWidth??result.capture.pngWidth);
  if(trimmed!==png){await fs.writeFile(file,trimmed);png=trimmed}
  result.capture.pngHeight=png.readUInt32BE(20);
  result.capture.pngWidth=png.readUInt32BE(16);
  result.capture.pngSha256=sha(png);
  result.capture.pixelStatus=pixelStatus;
 }
 return {...result,cardRenderer:fullCard?'official-web-editor':'local-shell',
  ...(fullCard?{cardRendererAssets:{stylesSha256:sha(global),polyfillsSha256:sha(polyfills),
   stylesheet:cdn+meta.paint.stylesheet,fontSha256:Object.fromEntries([...fonts].map(([n,b])=>[n,sha(b)])),
   ...(errorPlaceholder?{imageErrorPlaceholderSha256:sha(errorPlaceholder)}:{})}}:{}),
  equationRenderer:equationCss?'official-web':'generic-katex'};
 }finally{server.closeAllConnections();server.close()}
}
function smoke(r){
 if(r.cards!==2||r.coverage.answerLines!==2||r.coverage.equations!==2||r.coverage.imageLoaded!==1||r.coverage.imageFailed!==1||
  r.firstTwoLines.join('|')!=='正面第一行|正面第二行'||!r.findings.some(x=>['formula_error','generic_formula_unverified'].includes(x.kind))||!r.findings.some(x=>x.kind==='possible_raw_markup'))
  throw Error('合成样卡未通过：'+JSON.stringify(r));
}
async function loadLocalMedia(file){
 const manifest=await fs.realpath(path.resolve(file));
 const stat=await fs.stat(manifest);
 if(!stat.isFile()||stat.size>4e6)throw Error('图片清单必须是 4 MB 以内的普通 JSON 文件');
 const root=path.dirname(manifest), doc=JSON.parse((await fs.readFile(manifest,'utf8')).replace(/^\uFEFF/,''));
 if(doc?.schema!==1||!doc.images||typeof doc.images!=='object'||Array.isArray(doc.images))
  throw Error('图片清单需要 schema:1 与 images 对象');
 const items=Object.entries(doc.images), result=new Map();
 if(items.length>10000)throw Error('本地图片超过清单数量上限（10000）');
 const inside=target=>{const rel=path.relative(root,target);return rel&&!path.isAbsolute(rel)&&!rel.split(path.sep).includes('..')};
 for(const [id,name] of items){
  if(!/^[A-Za-z0-9_.-]{1,150}$/.test(id)||id==='.'||id==='..'||typeof name!=='string'||!name||path.isAbsolute(name)||name.includes(':'))
   throw Error('本地图片清单需要合法 ID 和相对图片路径');
  const target=path.resolve(root,name);
  const type={'.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.webp':'image/webp','.gif':'image/gif'}[path.extname(target).toLowerCase()];
  if(!inside(target)||!type)throw Error('本地图片只能使用清单目录内的 PNG/JPEG/WebP/GIF');
  result.set(id,{type,target,url:'/local-image/'+result.size});
 }
 return async ids=>{
  let total=0;const media=new Map();
  for(const id of new Set(ids)){
   const item=result.get(id);if(!item)continue;
   const real=await fs.realpath(item.target).catch(e=>{if(e.code==='ENOENT')return null;throw e});
   if(!real){media.set(id,{missing:true});continue}
   if(!inside(real))throw Error('本地图片实际路径越过清单目录');
   const handle=await fs.open(real);
   try{
    const stat=await handle.stat();
    if(!stat.isFile()||stat.size>12e6||total+stat.size>64e6)
     throw Error('本地图片不是普通文件或超出大小上限（单文件 12 MB，同卡 64 MB）');
    const data=Buffer.alloc(stat.size);
    let offset=0;
    while(offset<data.length){
     const {bytesRead}=await handle.read(data,offset,data.length-offset,offset);
     if(!bytesRead)break;
     offset+=bytesRead;
    }
    const after=await handle.stat(), sha256=sha(data);
    if(offset!==stat.size||after.size!==stat.size||after.mtimeMs!==stat.mtimeMs||
       item.sha256&&item.sha256!==sha256)throw Error('本地图片在批次中变更，请重取证');
    item.sha256=sha256;
    total+=data.length;
    media.set(id,{type:item.type,data,sha256,url:item.url});
   }finally{await handle.close()}
  }
  return media;
 };
}
const imageKinds=new Set(['image_origin_unverified','image_unverified','local_image_failed']);
const imageKey=x=>JSON.stringify([x.value,x.side,x.state??null,x.imageIndex]);
// Bind new captures to the local renderer and browser as well as the official assets.
async function captureRuntime(){
 const chrome=process.env.MARKJI_CHROME||path.join(process.env.ProgramFiles||'C:/Program Files','Google/Chrome/Application/chrome.exe');
 const browser=await fs.stat(chrome);
 return sha(JSON.stringify([process.platform,os.release(),chrome,browser.size,browser.mtimeMs,
  sha(await fs.readFile(__filename)),sha(await fs.readFile(path.join(__dirname,'markji-official-editor.mjs')))]));
}
async function readCandidates(report,cardWidth,runtime){
 let input='';
 process.stdin.setEncoding('utf8');
 for await(const chunk of process.stdin)input+=chunk;
 const old=JSON.parse(input),equal=require('node:util').isDeepStrictEqual;
 // Earlier G4 v2 indices bound the official component, its assets, origin and width only.
 if(old.renderer!=='official-web-editor'||old.renderer!==report.cardRenderer||old.origin!==report.origin||
    old.width!==cardWidth||old.runtime!==null&&old.runtime!==runtime||
    !equal(old.files,report.engine.files)||!equal(old.assets,report.cardRendererAssets))return null;
 return old;
}
function shotName(card,index){
 return 'card-'+String(card).padStart(3,'0')+(index?'-part-'+String(index+1).padStart(2,'0'):'')+'.png';
}
async function reuseCard(previous,card,item,lines,refs,media,dest){
 const prior=previous.cards[card-1];
 if(!prior||prior.chapter!==item.chapter||
    prior.content!==sha(lines.slice(item.sourceLine-1,item.sourceLastLine).join('\n')))return null;
 const old=prior.evidence,segments=old.segments;
 // Match the bytes actually loaded for this card, not just an ID or a manifest path.
 if(!segments.length||segments.some(s=>s.card!==old.card||s.cardWidth!==previous.width||
    s.pixelStatus!=='varied'||s.horizontallyClipped!==false||s.formulaLocations?.length||
    (s.imageLocations??[]).length!==refs.length))return null;
 for(const ref of refs){
  const image=media.get(ref.value);
  if(!image?.sha256||!imageCovered(ref,segments)||
     segments[0].imageLocations.find(x=>imageKey(x)===imageKey(ref)).imageSha256!==image.sha256)return null;
 }
 // Never follow paths in an old report. Check the entire ordered set before writing
 // any parts; a missing tail must cause a fresh capture of this whole card.
 const buffers=[];
 for(const s of segments){
  if(!/^[a-f0-9]{64}$/.test(s.pngSha256))return null;
  const png=await fs.readFile(path.join(previous.directory,s.pngSha256)).catch(()=>null);
  if(!png||sha(png)!==s.pngSha256||png.length<33||png.readUInt32BE(16)!==s.pngWidth||
     png.readUInt32BE(20)!==s.pngHeight)return null;
  buffers.push(png);
 }
 const record={card,complete:true,file:shotName(card,0),segments:[],
  reusedFrom:{reportSha256:previous.report,card:old.card}};
 for(const [i,part] of segments.entries()){
  const file=shotName(card,i),target=path.join(dest,file);
  await fs.writeFile(target,buffers[i]);
  record.segments.push({...part,card,file,path:target});
 }
 return record;
}
function imageCovered(reference,segments){
 let edge=null, box=null;
 for(const part of segments){
  const locations=(part.imageLocations??[]).filter(x=>imageKey(x)===imageKey(reference));
  if(locations.length!==1||part.imageCapture!=='decode_then_paint')return false;
  const {imageSha256,imageTop,imageBottom,clipped}=locations[0];
  if(clipped!==false||!Number.isInteger(imageTop)||!Number.isInteger(imageBottom)||
     imageTop<part.top||imageBottom>part.bottom||imageTop>=imageBottom||
     !/^[a-f0-9]{64}$/.test(imageSha256))return false;
  const next=[imageTop,imageBottom,imageSha256];
  if(!box){box=next;edge=imageTop}
  else if(box.some((v,i)=>v!==next[i]))return false;
  const start=Math.max(imageTop,part.coveredFrom),end=Math.min(imageBottom,part.coveredTo);
  if(end>start){
   if(start>edge||!part.regions.some(x=>x.side===reference.side&&x.state===reference.state))return false;
   edge=Math.max(edge,end);
  }
 }
 return box!==null&&edge===box[1];
}
async function main(){
 const argv=process.argv.slice(2), args=[];
 let mediaFile,cardWidth=null,jobs=null,reuse=false;
 for(let i=0;i<argv.length;i++){
  if(argv[i]==='--reuse-stdin'){
   reuse=true;
  }else if(argv[i]==='--media-manifest'){
   if(mediaFile||!argv[i+1]||argv[i+1].startsWith('--'))throw Error('--media-manifest 需要唯一的清单路径');
   mediaFile=argv[++i];
  }else if(argv[i]==='--width'){
   const value=argv[++i];
   if(cardWidth!==null||!/^[0-9]{3}$/.test(value??'')||+value<320||+value>900)
    throw Error('--width 需要唯一的卡面宽度：320–900 CSS px');
   cardWidth=+value;
  }else if(argv[i]==='--jobs'){
   const value=argv[++i];
   if(jobs!==null||!/^[1-4]$/.test(value??''))throw Error('--jobs 需要唯一的并发数：1–4');
   jobs=+value;
  }else args.push(argv[i]==='--card'?'--card='+(argv[++i]??''):argv[i]);
 }
 const offline=args.includes('--offline'), live=args.includes('--serve'), gate=args.includes('--gate'), all=args.includes('--all-cards')||args.includes('--all'), issues=args.includes('--issues');
 const refresh=args.includes('--refresh-cache'),fresh=args.includes('--fresh');
 const cardFlag=/^--card=[1-9]\d*$/;
 const picked=[...new Set(args.filter(a=>cardFlag.test(a)).map(a=>Number(a.slice(7))))];
 const explicitOfficial=args.includes('--official-card'),legacyShell=args.includes('--legacy-shell');
 const flags=['--offline','--fresh','--refresh-cache','--serve','--gate','--all-cards','--all','--issues','--official-card','--legacy-shell'], positional=args.filter(a=>!flags.includes(a)&&!cardFlag.test(a)),input=positional[0];
 const captureMode=all||issues||picked.length>0||gate;
 const fullCard=refresh||live||captureMode&&!legacyShell;
 if(reuse&&!(gate&&all&&explicitOfficial))throw Error('增量取证仅限完整官网卡面门禁');
 if(fresh&&offline||refresh&&(args.length!==1||mediaFile||jobs!==null||cardWidth!==null))
  throw Error('--refresh-cache 必须独立使用；--fresh 和 --offline 不能同时使用');
 if(jobs!==null&&!captureMode)throw Error('--jobs 仅支持截图模式');
 if(mediaFile&&!fullCard)throw Error('--media-manifest 仅支持官网卡面截图或人工预览');
 if(cardWidth!==null&&(!fullCard||live))throw Error('--width 仅支持官网卡面截图模式');
 if(legacyShell&&(explicitOfficial||gate))throw Error('--legacy-shell 仅供自绘诊断，不能与 --official-card 或 --gate 合用');
 if(positional.length>2||args.some(a=>a.startsWith('--')&&!flags.includes(a)&&!cardFlag.test(a))||
    captureMode&&(!input||live)||(legacyShell||explicitOfficial)&&!captureMode||Number(all)+Number(issues)+Number(!!picked.length)>1||picked.some(n=>!Number.isSafeInteger(n)))
  throw Error('用法：node markji-preview.cjs [输入.txt] [结果目录] [--offline] [--serve | [--gate] [--all | --issues | --card N ...]]');
 await fs.mkdir(base,{recursive:true});
 const scratchParent=await fs.realpath(base);
 const job=await fs.mkdtemp(path.join(scratchParent,'run-'));
 const scratchIdentity=await fs.lstat(job);
 try{
 const bytes=input?await fs.readFile(path.resolve(input)):Buffer.from(demo);
 const raw=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
 const mediaFor=mediaFile?await loadLocalMedia(mediaFile):null;
 let lint;
 if(gate){
  const script=process.env.MARKJI_TXT_LINTER||path.resolve(__dirname,'..','txt','lint_txt.py');
  if(!await fs.stat(script).then(x=>x.isFile(),()=>false))throw Error('缺少 MC4 内置 TXT 校验器；请修复安装');
  const frozen=path.join(job,'input.txt');await fs.writeFile(frozen,bytes);
  const member=process.env.MARKJI_MEMBER||'free';
  if(!['free','pro'].includes(member))throw Error('MARKJI_MEMBER 必须为 free 或 pro');
  try{const {stdout}=await run(process.env.MARKJI_PYTHON||'python',['-X','utf8','-B',script,frozen,'--char-limit',member==='pro'?'4500':'1800'],{timeout:15000});lint=JSON.parse(stdout)}
  catch(e){if(!e.stdout)throw e;lint=JSON.parse(e.stdout);if(!lint.errors?.length)throw e}
 }
 const legacy=path.join(base,'last-good.json');
 const last=fullCard?path.join(base,'last-good-official-card.json'):legacy;
 let snapshot,origin='fresh',fallbackReason,demoReport;
 async function prove(s){
  const view=path.join(job,'smoke.png'),profile=await fs.mkdtemp(path.join(job,'chrome-'));
  if(!fullCard){const r=await render(s,demo,view,profile,true);smoke(r);return r}
  const r=await render(s,officialDemo,view,profile,false,false,0,0,940,true);
  if(r.cards!==2||r.coverage.answerLines!==2||r.coverage.equations!==2||!r.katexFontLoad.length||r.findings.length!==1||
     !r.findings.some(f=>f.card===2&&f.side==='back'&&f.state==='revealed'&&f.kind==='formula_error'))
   throw Error('官网卡面合成烟测未通过');
  return r;
 }
 async function useSnapshot(){
  snapshot=readSnapshot(JSON.parse(await fs.readFile(last,'utf8')));
  demoReport=await prove(snapshot);
 }
 if(offline||fullCard&&!fresh&&!refresh){
  origin='offline-snapshot';
  if(offline)fallbackReason='用户指定离线';
  try{await useSnapshot()}
  catch(e){throw Error('无法使用已验快照；请运行 --refresh-cache 刷新组件后重试：'+e.message)}
 }else{
  try{
   const signal=AbortSignal.timeout(120000);
   const entry=refresh?await get(website,signal):undefined;
   if(entry!==undefined){
    try{
     const cached=readSnapshot(JSON.parse(await fs.readFile(last,'utf8')));
     if(cached.meta.paint?.entrySha256===sha(entry)){
      await prove(cached);
      console.log(JSON.stringify({status:'unchanged',cache:last,checkedAt:new Date().toISOString(),fetchedAt:cached.meta.fetchedAt,editorSha256:cached.meta.editorSha256}));
      return;
     }
    }catch{ /* Missing or invalid local snapshot: rebuild and validate. */ }
   }
   snapshot=await acquire(fullCard,entry,signal);demoReport=await prove(snapshot);
   const payload=JSON.stringify({meta:snapshot.meta,assets:[...snapshot.assets]});
   const staged=path.join(job,'verified.json');
   await fs.writeFile(staged,payload);
   await fs.rename(staged,last);
  }catch(e){
   if(refresh){
    let cacheStatus;
    try{
     await useSnapshot();
     cacheStatus='已有快照通过本地自检。可用 check_txt_visual.py capture … --offline 继续本地逐卡验收；这不代表已适配最新版官网或已验真实客户端';
    }catch(cacheError){
     cacheStatus=cacheError.code==='ENOENT'&&cacheError.path===last
      ?'没有找到已有快照，暂不能离线取证'
      :'已有快照未通过本地自检，暂不能离线取证：'+cacheError.message;
    }
    throw Error('官网组件刷新失败，未替换缓存：'+e.message+'\n'+cacheStatus);
   }
   fallbackReason=e.message;origin='fallback-snapshot';
   try{await useSnapshot()}catch(cache){throw Error(fallbackReason+'；无法使用已验快照：'+cache.message)}
  }
 }
 if(refresh){
  console.log(JSON.stringify({status:'refreshed',cache:last,fetchedAt:snapshot.meta.fetchedAt,editorSha256:snapshot.meta.editorSha256}));
  return;
 }
 const root=positional[1]?path.resolve(positional[1]):__dirname;
 await fs.mkdir(root,{recursive:true});
 const dest=positional[1]&&!captureMode?root:await fs.mkdtemp(path.join(root,'preview-'));
 const screenshot=path.join(captureMode?job:dest,'preview.png');
 const result=input||live?await render(snapshot,input?raw:'',screenshot,await fs.mkdtemp(path.join(job,'chrome-')),
  false,false,0,0,940,fullCard,new Map(),cardWidth,!!mediaFor&&!live,live):demoReport;
 if(!input&&!live)await fs.copyFile(path.join(job,'smoke.png'),screenshot);
 if(!result.cards&&(!live||input))throw Error('输入没有可预览卡片');
 const report={origin,fallbackReason,inputSha256:sha(bytes),engine:snapshot.meta,smoke:'passed',clientPreview:'not_checked',aiVisualReview:'not_run',screenshotCoverage:captureMode?'card evidence only':'first viewport only',...result};
 if(captureMode&&fullCard){
  const editor=snapshot.assets.get(editorName);
  const {webPaste,...importAudit}=auditOfficialImport(officialSplitter(editor),raw,result.inventory);
  const webPastePath=importAudit.disagreements.length?null:path.join(dest,'web-paste.txt');
  if(webPastePath)await fs.writeFile(webPastePath,webPaste);
  report.webImport={...importAudit,webPastePath};
  for(const i of importAudit.disagreements)
   result.findings.push({card:Math.min(i,result.cards),side:'front',kind:'web_split_mismatch',
    value:'官网默认分卡或原文范围不一致，序号 '+i+' 待验'});
 }
 if(gate||captureMode){
  if(picked.some(n=>n>result.cards))throw Error('指定卡号超出范围（总共 '+result.cards+' 张）');
  const imageReferences=new Map();
  for(const f of result.findings)if(imageKinds.has(f.kind)&&Number.isInteger(f.imageIndex)){
   if(!imageReferences.has(f.card))imageReferences.set(f.card,[]);
   imageReferences.get(f.card).push(f);
  }
  const clientOnly=new Set(['choice_interaction_unverified','audio_playback_unverified']);
  const clientChecks=result.findings.filter(x=>clientOnly.has(x.kind));
  let localFindings=result.findings.filter(x=>!clientOnly.has(x.kind));
  const match=lint?lint.card_count===result.cards&&lint.answer_line_count===result.coverage.answerLines:null;
  const evidence=[];
  const flagged=[...new Set(localFindings.map(x=>x.card))].sort((a,b)=>a-b);
  const selected=all?Array.from({length:result.cards},(_,i)=>i+1):picked.length?picked:issues?flagged:flagged.slice(0,12);
  const runtime=gate&&all?await captureRuntime():null;
  const previous=reuse?await readCandidates(report,cardWidth,runtime):null;
  const lines=previous?raw.replace(/\r\n?/g,'\n').split('\n'):[];
  const captureStarted=performance.now();
  const workers=Math.min(jobs??1,selected.length);
  let nextIndex=0;
  async function captureCard(card){
   const record={card,segments:[],complete:false};
   const captureFindings=[];
   const refs=imageReferences.get(card)??[];
   let edge=null,bounds=null,scroll=0;
   try{
    const localMedia=mediaFor?await mediaFor(refs.map(x=>x.value)):new Map();
    if(previous){
     const cached=await reuseCard(previous,card,result.inventory[card-1],lines,refs,localMedia,dest);
     if(cached)return {record:cached,captureFindings};
    }
    for(let i=0;i<32;i++){
     const file=shotName(card,i);
     const {capture,findings}=await render(snapshot,raw,path.join(dest,file),await fs.mkdtemp(path.join(job,'chrome-')),false,false,card,scroll,940,fullCard,localMedia,cardWidth);
     for(const f of findings)if(['local_image_failed','image_layout_unverified'].includes(f.kind)&&
        !captureFindings.some(x=>x.kind===f.kind&&imageKey(x)===imageKey(f)))captureFindings.push(f);
     record.segments.push({file,path:path.join(dest,file),...capture});
     if(capture.pixelStatus==='uniform'){
      for(const side of capture.sides){
       const finding={card,side,kind:'screenshot_uniform_unverified',value:file,pixelStatus:'uniform'};
       captureFindings.push(finding);
      }
      throw Error('截图像素为单色；几何完整不等于有画面');
     }
     if(!bounds){bounds=[capture.top,capture.bottom];edge=capture.top;record.file=file}
     if(capture.top!==bounds[0]||capture.bottom!==bounds[1]||capture.coveredFrom>edge||capture.coveredTo<=edge)throw Error('截图范围不连续或页面高度变化');
     edge=capture.coveredTo;
     if(edge>=capture.bottom){record.complete=true;break}
     scroll=Math.max(0,edge-100);
    }
    if(!record.complete)throw Error('超出分段截图上限');
   }catch(e){record.error=e.message}
   return {record,captureFindings};
  }
  const outcomes=new Array(selected.length);
  const progressFile=process.env.MEMO_VISUAL_CAPTURE_COUNT;
  const writeProgress=progressFile?require('node:fs').writeFileSync:null;
  let captured=0;
  await Promise.all(Array.from({length:workers},async()=>{
   while(nextIndex<selected.length){
    const index=nextIndex++;
    outcomes[index]=await captureCard(selected[index]);
    if(outcomes[index].record.complete){
     captured++;
     try{if(writeProgress)writeProgress(progressFile,String(captured))}catch{}
    }
   }
  }));
  const captureMilliseconds=Math.round(performance.now()-captureStarted);
  const accounted=new Set();
  for(const {record,captureFindings} of outcomes){
   evidence.push(record);
   localFindings.push(...captureFindings);
   for(const ref of imageReferences.get(record.card)??[]){
    if(captureFindings.some(f=>f.kind==='local_image_failed'&&imageKey(f)===imageKey(ref)))accounted.add(ref);
    else if(record.complete&&imageCovered(ref,record.segments)&&!captureFindings.some(f=>imageKey(f)===imageKey(ref))){
     accounted.add(ref);
     const location=record.segments[0].imageLocations.find(x=>imageKey(x)===imageKey(ref));
     clientChecks.push({...ref,kind:'image_origin_unverified',imageSha256:location.imageSha256});
    }
   }
  }
  localFindings=localFindings.filter(f=>!accounted.has(f)).sort((a,b)=>a.card-b.card);
  const blocking=localFindings.filter(x=>['formula_error','image_failed','local_image_failed','body_side_empty'].includes(x.kind));
  const unknown=localFindings.filter(x=>!blocking.includes(x));
  report.clientChecks=clientChecks.map(f=>({...f,officialStatus:'not_checked'}));
  report.mediaReferences=[...imageReferences.values()].flat().map(({card,value,side,state,imageIndex})=>({card,value,side,state,imageIndex}));
  report.findings=localFindings.map(f=>({...f,localStatus:blocking.includes(f)?'local_error':'unverified',officialStatus:'not_checked'}));
  const changed=sha(await fs.readFile(path.resolve(input)))!==report.inputSha256;
  const unfinished=evidence.some(r=>!r.complete||r.segments.some(s=>s.horizontallyClipped));
  const scope=all?'all_cards':picked.length?'selected_cards':'flagged_only';
  const allCardsCaptured=evidence.length===result.cards&&evidence.every(r=>r.complete);
  const sameFormula=(a,b)=>a.kind===b.kind&&a.value===b.value&&a.side===b.side&&a.state===b.state&&
   JSON.stringify(a.sourceRange)===JSON.stringify(b.sourceRange?.kind==='card'?undefined:b.sourceRange);
  report.findings=report.findings.map(f=>{
   const parts=evidence.find(r=>r.card===f.card)?.segments??[];
   const exact=parts.filter(p=>p.formulaLocations?.some(x=>x.visibleInSegment&&sameFormula(x,f)));
   const candidates=parts.filter(s=>fullCard&&f.state?
    s.regions.some(r=>r.state===f.state&&(r.side===f.side||f.kind==='rendered_answer_line_unverified')):
    s.sides.includes(f.side)||f.kind==='rendered_answer_line_unverified');
   return {...f,screenshotMatch:exact.length?'formula_location':candidates.length?'side_and_state':'no_capture',
    screenshotPaths:(exact.length?exact:candidates).map(s=>s.path)};
  });
  const reused=evidence.filter(r=>r.reusedFrom).length;
  const captureStats={reused,rendered:evidence.length-reused,
   rendered_cards:evidence.filter(r=>!r.reusedFrom).map(r=>r.card)};
  report.screenshots={scope,allCardsCaptured,inputChanged:changed,selected,evidence,workers,captureMilliseconds,
   runtime,captureStats,...(cardWidth?{cardWidth}: {})};
  if(gate){
   const verdict=lint?.errors?.length?'block':origin==='fallback-snapshot'?'unverified':blocking.length?'block':!match||changed||unknown.length||unfinished?'unverified':'pass';
   report.gate={verdict,countAndAnswerLinesMatch:match,inputChanged:changed,lint,blocking,unverified:unknown,evidence,evidenceScope:scope,allCardsCaptured,aiVisualReview:'not_run'};
   process.exitCode=verdict==='pass'?0:verdict==='block'?2:3;
  }else if(changed||unfinished||fullCard&&origin==='fallback-snapshot')process.exitCode=3;
 }
 await fs.writeFile(path.join(dest,'report.json'),JSON.stringify(report,null,2));
 console.log(JSON.stringify({origin,parser:snapshot.meta.parser,cardRenderer:result.cardRenderer,cards:result.cards,inputSha256:report.inputSha256,findings:report.findings.length,verdict:report.gate?.verdict,output:dest,report:path.join(dest,'report.json'),captureStats:report.screenshots?.captureStats,screenshots:report.screenshots?.evidence.map(e=>({card:e.card,complete:e.complete,files:e.segments.map(s=>s.path),error:e.error})),fallbackReason}));
 if(live){
  const media=mediaFor?await mediaFor(result.findings.filter(f=>imageKinds.has(f.kind)).map(f=>f.value)):new Map();
  const identities=[...media].map(([id,item])=>[id,item.sha256??null]).sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0);
  const scope=process.env.MARKJI_PREVIEW_HANDOFF_SCOPE;
  await render(snapshot,input?raw:'',null,null,false,true,0,0,940,true,media,null,false,true,
   {txt_sha256:sha(bytes),token:process.env.MARKJI_PREVIEW_HANDOFF_TOKEN??'',media_sha256:sha(JSON.stringify(identities)),
    ...(scope?{scope_sha256:scope}:{})});
 }
 }finally{
  // The only recursive cleanup is this invocation's own, identity-checked
  // scratch. Never remove an output, saved snapshot, or prior run.
  await retireScratch(job,scratchParent,scratchIdentity)
   .catch(error=>{console.error('未清理本次临时目录：'+job+'；'+error.message)});
 }
}
if(require.main===module)main().catch(e=>{console.error(e.message);process.exitCode=1});
else module.exports={inspectCardPng,officialSplitter,auditOfficialImport,normalizeWebPaste,readSnapshot,snapshotStyles};
