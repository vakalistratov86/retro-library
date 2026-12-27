'use strict';
const verifyText=(key,values)=>window.RL.t(key,values);
const verifyMessage=value=>window.RL.msg(value??'');
// A selected title, a matching file and a working core are three different facts.
function playlistPath(g){return 'playlists/'+state.platforms[g.system]+'.lpl'}
function gameBadge(g){
 const s=gameState(g);
 if(s==='present')return '<span class="pill present">'+escapeHTML(verifyText('Файлы на ТВ'))+'</span>';
 return pill(s);
}
function gameWarning(g){
 if(g.compatibility==='unsupported')return '<div class="game-warning">'+escapeHTML(verifyText('Ядро недоступно'))+'</div>';
 if(g.requires_ecwolf)return '<div class="game-warning">'+escapeHTML(verifyText('Требуется ECWolf'))+'</div>';
 if(g.selected&&state.files[playlistPath(g)]?.state==='conflict')return '<div class="game-warning">'+escapeHTML(verifyText('Плейлист отличается'))+'</div>';
 return '';
}
function allowSelection(paths){
 const risky=state.games.filter(g=>paths.includes(g.path)&&
  (g.compatibility==='unsupported'||g.requires_ecwolf||g.missing_files?.length));
 if(!risky.length)return true;
 const list=risky.slice(0,5).map(g=>g.label+' — '+(g.missing_files?.length?verifyText('неполный комплект на NAS'):verifyMessage(g.compatibility_reason)));
 return confirm(verifyText('Игры, требующие внимания ({count})',{count:risky.length})+'\n\n'+list.join('\n')+'\n\n'+
   verifyText('Выбрать для синхронизации? Неполные наборы не отправляются.'));
}
function evidence(f){
 if(!f)return '';
 if(f.verification==='sha256')return 'SHA-256 · '+date(f.verified_at);
 if(f.verification==='size')return verifyText('Только размер');
 if(f.state==='conflict'&&f.size!==f.remote_size)return verifyText('Разный размер');
 return '';
}
function fileStatus(f){
 const note=evidence(f);
 return pill(f.state)+(note?'<small class="proof">'+escapeHTML(note)+'</small>':'');
}
function renderReadiness(g){
 const ps=state.files[playlistPath(g)]?.state;
 const st=gameState(g), paths=[g.path,...g.dependencies];
 const value=st==='present'?verifyText('На Apple TV · {count} из {count}',{count:paths.length}):verifyText(states[st]||'Не проверено');
 const rows=[
  [verifyText('Синхронизация'),g.selected?verifyText('Включена'):verifyText('Отключена. Файлы на ТВ могут сохраниться.')],
  [verifyText('Файлы'),g.missing_files?.length?verifyText('Проблем на NAS: {count}',{count:g.missing_files.length}):value],
  [verifyText('Плейлист'),!g.selected?verifyText('Игра исключена из плана'):ps==='present'?verifyText('Совпадает с планом'):ps==='conflict'?verifyText('Отличается · откройте «BIOS и файлы»'):verifyText(states[ps]||'Не проверено')],
  [verifyText('Ядро'),g.core_name&&g.core_name!=='DETECT'?g.core_name:verifyText('Не указано')],
  [verifyText('Совместимость'),verifyMessage(g.compatibility_reason)]
 ];
 $('game-readiness').innerHTML=rows.map(([k,v])=>'<p><strong>'+escapeHTML(k)+'</strong><span>'+escapeHTML(v)+'</span></p>').join('');
 $('game-files').innerHTML=paths.map(p=>{
  const missing=g.missing_files?.includes(p);
  const item=missing?{state:'blocked'}:g.selected?state.files[p]:null;
  return '<li><span>'+escapeHTML(p)+'</span>'+fileStatus(item||{state:g.selected?'unknown':'disabled'})+'</li>';
 }).join('');
 $('verify-game').hidden=!g.selected;
 renderVerification();
}
function renderVerification(){
 const v=state.verification;
 const busy=v?.phase==='running';
 $('verify-all').disabled=busy;
 $('verify-game').disabled=busy;
 for(const id of ['verify-status','game-verification']){
  const box=$(id);
  box.hidden=!v||(id==='game-verification'&&v.path!==detailPath);
  if(box.hidden)continue;
  const name=v.path?state.games.find(g=>g.path===v.path)?.label||v.path:verifyText('Вся синхронизация');
  const counts={done:v.done,total:v.total};
  const lines=[name+' · '+(busy?verifyText('Проверено {done} из {total}',counts):
    v.phase==='error'?verifyText('Ошибка проверки. {error}',{error:verifyMessage(v.error)}):
     verifyText('Результат проверки от {date} · Совпало по SHA-256 {done} из {total}',{...counts,date:date(v.checked)}))];
  if(busy&&v.current)lines.push(v.current);
  if(v.problems?.length){
   lines.push(verifyText('Нет файла или есть отличия'),...v.problems.slice(0,8));
   if(v.problems.length>8)lines.push(verifyText('Другие файлы видны в таблице ниже.'));
  }
  box.textContent=lines.join('\n');
  box.classList.toggle('has-issue',v.phase==='error'||Boolean(v.problems?.length));
 }
}
async function verify(path){
 try{
  $('verify-game').disabled=$('verify-all').disabled=true;
  await post('/api/verify',{path});
  await refresh();
 }catch(e){renderVerification();toast(verifyMessage(e.message))}
}
$('verify-all').onclick=()=>verify('');
$('verify-game').onclick=()=>verify(detailPath);

function renderPlaylistIssues(){
 const issues=Object.entries(state.files).filter(([p,f])=>p.startsWith('playlists/')&&p.endsWith('.lpl')&&f.state==='conflict');
 const panel=$('playlist-issues');
 panel.hidden=!issues.length;
 if(!issues.length)return;
 panel.innerHTML='<h2>'+escapeHTML(verifyText('Плейлисты с отличиями'))+'</h2>'+issues.map(([p])=>
  '<div><strong>'+escapeHTML(p.split('/').pop())+'</strong><button class="secondary" data-list="'+escapeHTML(p)+'">'+escapeHTML(verifyText('Сравнить версии'))+'</button></div>').join('');
 for(const b of panel.querySelectorAll('button'))b.onclick=()=>comparePlaylist(b.dataset.list);
}
let currentPreview=null, previewId=0, previewError='', resolutionError='';
const dialog=$('playlist-dialog');
const apply=$('playlist-apply');
$('playlist-cancel').onclick=()=>dialog.close();
dialog.onclose=()=>{previewId++;currentPreview=null};
async function comparePlaylist(path){
 const id=++previewId;
 currentPreview=null;
 previewError=resolutionError='';
 apply.disabled=true;
 $('playlist-heading').textContent=path.split('/').pop();
 $('playlist-summary').textContent=verifyText('Сравниваем с выбранными играми на NAS и проверяем файлы на Apple TV…');
 $('playlist-diff').replaceChildren();
 $('playlist-message').textContent='';
 dialog.showModal();
 try{
  const p=await post('/api/playlists/preview',{path});
  if(id!==previewId)return;
  currentPreview=p;
  renderComparison(p);
  apply.disabled=!p.can_apply;
 }catch(e){
  if(id===previewId){previewError=e.message;$('playlist-summary').textContent=verifyMessage(previewError)}
 }
}
function renderComparison(p){
  const closed=new Set([...$('playlist-diff').querySelectorAll('details:not([open])')].map(d=>d.dataset.group));
  $('playlist-diff').replaceChildren();
  $('playlist-summary').textContent=verifyText('Игр на Apple TV — {current}. После замены — {next}.',{current:p.device_count,next:p.nas_count});
  const groups={added:verifyText('Добавятся'),removed:verifyText('Исчезнут из плейлиста'),changed:verifyText('Изменятся'),settings:verifyText('Настройки'),blocked:verifyText('Проблемы с файлами')};
  for(const [key,title] of Object.entries(groups)){
   if(!p[key].length)continue;
   const group=document.createElement('details'), summary=document.createElement('summary'), list=document.createElement('ul');
   summary.textContent=title+' ('+p[key+'_count']+')';
   group.dataset.group=key;
   group.open=!closed.has(key);
   for(const text of p[key]){
    const li=document.createElement('li');
    li.textContent=key==='blocked'||key==='settings'?verifyMessage(text):text;list.append(li);
   }
   if(p[key+'_count']>p[key].length){
    const more=document.createElement('li');more.textContent=verifyText('Показаны первые {count}',{count:p[key].length});list.append(more);
   }
   group.append(summary,list);
   $('playlist-diff').append(group);
  }
  const incompatible=state.games.filter(g=>g.selected&&playlistPath(g)===p.path&&g.compatibility==='unsupported');
  if(incompatible.length){
   const notice=document.createElement('p');
   notice.className='game-warning';
   notice.textContent=verifyText('Недоступное ядро у игр: {games}. Замена плейлиста не устанавливает ядро.',{games:incompatible.map(g=>g.label).join(', ')});
   $('playlist-diff').append(notice);
  }
  $('playlist-message').textContent=p.blocked_count?verifyText('Устраните проблемы с файлами перед заменой.'):
   p.can_apply?verifyText('На Apple TV изменится только этот плейлист. Прежняя версия сохранится на NAS. Файлы игр останутся на месте.'):verifyText('Замена не требуется.');
}
function verifyLanguageChanged(){
 if(state)renderVerification();
 if(!dialog.open)return;
 if(currentPreview)renderComparison(currentPreview);
 else $('playlist-summary').textContent=previewError?verifyMessage(previewError):verifyText('Сравниваем с выбранными играми на NAS и проверяем файлы на Apple TV…');
 if($('playlist-cancel').disabled)$('playlist-message').textContent=verifyText('Сохраняем предыдущую версию и проверяем плейлист…');
 if(resolutionError)$('playlist-message').textContent=verifyMessage(resolutionError)+' '+verifyText('Закройте окно и повторите сравнение.');

}
apply.onclick=async()=>{
 if(!currentPreview||apply.disabled)return;
 const {path,token}=currentPreview;
 const id=previewId;
 apply.disabled=true;
 $('playlist-cancel').disabled=true;
 dialog.querySelector('.close').disabled=true;
 dialog.oncancel=e=>e.preventDefault();
 $('playlist-message').textContent=verifyText('Сохраняем предыдущую версию и проверяем плейлист…');
 try{
  await post('/api/playlists/resolve',{path,token});
  dialog.close();
  toast(verifyText('Плейлист заменён. Предыдущая версия сохранена на NAS.'));
  await refresh();
 }catch(e){
  if(id===previewId){
   resolutionError=e.message;
   $('playlist-message').textContent=verifyMessage(resolutionError)+' '+verifyText('Закройте окно и повторите сравнение.');
  }
 }finally{
  dialog.oncancel=null;
  $('playlist-cancel').disabled=false;
  dialog.querySelector('.close').disabled=false;
 }
};
