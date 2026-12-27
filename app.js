'use strict';
let state=null, selectedSystem='', selectedView='home', queue=[], uploading=false, coverGame=null;
const $=id=>document.getElementById(id);
const escapeHTML=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const bytes=n=>{if(n===undefined||n===null)return '—';const units=['Б','КБ','МБ','ГБ','ТБ'];let i=0;while(n>=1024&&i<4){n/=1024;i++}return new Intl.NumberFormat(RL.locale,{maximumFractionDigits:i>1?1:0}).format(n)+' '+RL.t(units[i])};
const date=t=>t?RL.date(t,{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):RL.t('ещё нет');
const states={
 get blocked(){return RL.t('Нет комплекта на NAS')},
 get held(){return RL.t('Приостановлено')},
 get disabled(){return RL.t('Отключено')},
 get present(){return RL.t('На Apple TV')},
 get missing(){return RL.t('В очереди')},
 get update(){return RL.t('Обновление')},
 get conflict(){return RL.t('Отличается')},
 get unknown(){return RL.t('Не проверено')}
};
const pill=s=>'<span class="pill '+escapeHTML(s)+'">'+(states[s]||RL.t('Не проверено'))+'</span>';
function toast(message){$('toast').textContent=RL.msg(message);$('toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').hidden=true,6500)}
async function post(url,data={}){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},body:JSON.stringify(data)});const body=await r.json();if(!r.ok)throw Error(RL.msg(body.error)||RL.t('Ошибка запроса'));return body}
function showView(view){
 selectedView=view;
 document.body.dataset.view=view;
 document.querySelectorAll('.view').forEach(e=>e.hidden=e.id!==view+'-view');
 document.querySelectorAll('.nav').forEach(e=>e.classList.toggle('active',e.dataset.view===view));
 window.managedUI?.view(view);
 renderView();
}
function renderView(){
 window.rlHeader?.();
 if(!state)return;
 if(['library','home','favorites'].includes(selectedView))renderGames();
 if(selectedView==='game')window.rlGame?.render();
 if(selectedView==='bios')renderFiles();
 if(selectedView==='backup')renderBackups();
 window.managedUI?.update(selectedView,state);
}
// Shared by the home carousel and the persistent game header. Keep the
// original, attributed description intact for Overview and the editor.
function rlSummary(game){
 const desc=RL.metadata(game)?.description;
 const text=String(desc?.summary?.trim()||desc?.text||'').trim().replace(/\s+/g,' ');
 const limit=154;
 if(!text)return '';
 if(!desc?.summary){
  const end=text.match(/^.{36,153}?[.!?…](?=\s|$)/u);
  if(end)return end[0];
 }
 const chars=Array.from(text);
 if(chars.length<=limit)return text;
 const start=chars.slice(0,limit-1).join('');
 const split=start.lastIndexOf(' ');
 return (split>limit/2?start.slice(0,split):start).replace(/[,;:\s–—-]+$/u,'')+'…';
}
function gameState(g){if(!g.selected)return 'disabled';if(g.missing_files?.length)return 'blocked';const values=[g.path,...(g.dependencies||[])].map(p=>state.files[p]?.state||'unknown');for(const s of ['blocked','conflict','held','missing','update','unknown'])if(values.includes(s))return s;return 'present'}
function platformIcon(system,badge=false){
 const platform=state.platforms?.[system]||system;
 const attrs=badge?'class="platform-icon system-label" title="'+escapeHTML(system)+'"':'class="platform-icon"';
 return '<span '+attrs+' aria-hidden="true" data-platform="'+escapeHTML(platform)+'">'+escapeHTML(system)+'</span>';
}
function renderFiles(){renderPlaylistIssues();$('bios-table').innerHTML=state.bios.map(b=>'<tr><td>'+escapeHTML(b.path.split('/').pop())+'</td><td>'+bytes(b.size)+'</td><td><span class="pill '+(b.known_good?'present':b.known_good===false?'conflict':'')+'">'+(b.known_good?RL.t('MD5 совпадает'):b.known_good===false?RL.t('MD5 не совпадает'):RL.t('Нет эталона'))+'</span></td><td>'+pill(state.files[b.path]?.state||'unknown')+'</td></tr>').join('')||'<tr><td colspan="4">'+RL.t('BIOS пока нет')+'</td></tr>';const filter=$('file-filter').value;$('files-table').innerHTML=state.inventory.filter(f=>!filter||f.state===filter).map(f=>'<tr><td class="path">'+escapeHTML(f.path)+'</td><td>'+bytes(f.size)+'</td><td>'+fileStatus(f)+'</td></tr>').join('')||'<tr><td colspan="3">'+RL.t('Нет файлов для этого фильтра')+'</td></tr>'}
function renderBackups(){
 const sel=$('backup-destination'),old=sel.value;
 sel.innerHTML=state.destinations.map(d=>'<option value="'+escapeHTML(d.id)+'">'+escapeHTML(RL.msg(d.label))+' · '+RL.t('свободно')+' '+bytes(d.free)+'</option>').join('');
 if([...sel.options].some(o=>o.value===old))sel.value=old;
 const savedSlots=state.games.reduce((n,g)=>n+(g.save_count||0),0);
 $('capture-status').textContent=RL.t('Слотов на NAS')+': '+savedSlots+'. '+(state.capture?RL.t('Последний полный снимок')+': '+date(state.capture.captured)+' · '+fileCount(state.capture.files)+'.':RL.t('Полного снимка ещё нет. Для его получения откройте RetroArch.'));
 const b=state.backup, r=state.restore||{}, restoring=['checking','verifying','importing','restoring','capturing-current','sending-saves'].includes(r.phase), busy=['capturing','copying','verifying'].includes(b.phase)||restoring;
 $('backup-start').disabled=busy; $('backup-import').disabled=busy;
 const phases={capturing:RL.t('Получаем сохранения с Apple TV…'),copying:RL.t('Создаём архив')+': '+(b.done||0)+' '+RL.t('из')+' '+fileCount(b.total||0),verifying:RL.t('Сверяем SHA-256 всех файлов архива…'),complete:RL.t('Готово. Архив проверен и доступен для скачивания.'),error:RL.t('Ошибка')+': '+RL.msg(b.error)};
 $('backup-progress').textContent=(phases[b.phase]||'')+(b.note?' '+RL.msg(b.note):'');
 $('backup-list').innerHTML=state.backups.map(b=>'<article class="backup-record"><div><strong>'+escapeHTML(b.name)+'</strong><p>'+date(b.created)+' · '+bytes(b.size)+' · '+RL.t('SHA-256 проверены')+'</p><p>'+RL.t('Профили NAS')+': '+(b.profiles||0)+' · '+RL.t('Файлы настроек Apple TV')+': '+(b.settings??'—')+'</p><p>'+RL.t('Слоты NAS')+': '+(b.save_slots??'—')+' · '+RL.t('Полный снимок')+': '+(b.capture?date(b.capture.captured):RL.t('нет'))+'</p>'+(b.note?'<p>'+escapeHTML(RL.msg(b.note))+'</p>':'')+'<details><summary>'+RL.t('SHA-256 архива')+'</summary><p class="path">'+escapeHTML(b.sha256)+'</p></details></div><div class="backup-actions"><button class="secondary restore-button" data-name="'+escapeHTML(b.name)+'" '+(busy?'disabled':'')+'>'+RL.t('Восстановить')+'</button><a class="secondary" href="/api/backup/download?name='+encodeURIComponent(b.name)+'" download>'+RL.t('Скачать архив')+'</a></div></article>').join('')||'<p class="muted">'+RL.t('Готовых копий пока нет. Создайте первую или загрузите TAR-архив.')+'</p>';
 document.querySelectorAll('.restore-button').forEach(button=>button.onclick=async()=>{
  try{await post('/api/restore/preview',{name:button.dataset.name});$('restore-saves').checked=false;$('restore-name').textContent=button.dataset.name;$('restore-summary').textContent=RL.t('Проверяем контрольные суммы архива…');$('restore-confirm').disabled=true;$('restore-progress').textContent='';$('restore-dialog').showModal();setTimeout(refresh,800)}catch(e){toast(e.message)}
 });
 const rp={checking:RL.t('Проверяем SHA-256 архива…'),verifying:RL.t('Повторно проверяем архив перед восстановлением…'),importing:RL.t('Загружаем архив…'),restoring:RL.t('Восстанавливаем файлы')+': '+(r.done||0)+' '+RL.t('из')+' '+(r.total||0), 'capturing-current':RL.t('Сохраняем текущий прогресс Apple TV перед заменой…'),'sending-saves':RL.t('Возвращаем сохранения и настройки на Apple TV…'),complete:RL.t('Готово. Восстановлено на NAS')+': '+(r.restored||0)+'. '+RL.t('Профили NAS')+': '+(r.profiles||0)+'. '+RL.t('На Apple TV')+': '+(r.saves_restored||0)+'.',error:RL.t('Ошибка')+': '+RL.msg(r.error)};
 $('restore-status').textContent=rp[r.phase]||'';
 if($('restore-dialog').open){
  $('restore-confirm').disabled=r.phase!=='ready';
  $('restore-saves').disabled=r.phase!=='ready'||!r.saves;
  if(r.phase==='ready'){
   $('restore-name').textContent=r.name;
   $('restore-summary').textContent=RL.t('Добавить')+': '+r.add+' · '+RL.t('Заменить')+': '+r.replace+' · '+RL.t('Без изменений')+': '+r.unchanged+'. '+RL.t('Сохранится новых игр')+': '+(r.games_preserved||0)+'. '+RL.t('Карточек в копии')+': '+(r.metadata_count||0)+'. '+RL.t('Избранных тем в копии')+': '+(r.favorites_count||0)+'. '+RL.t('Профили NAS')+': '+(r.profiles||0)+'. '+RL.t('Настройки Apple TV')+': '+(r.settings||0)+'. '+RL.t('Слотов NAS с историей')+': '+(r.save_slots||0)+'. '+RL.t('Полный снимок')+': '+fileCount(r.saves)+(r.capture?' '+RL.t('от')+' '+date(r.capture.captured):'')+'.';
  }
  $('restore-progress').textContent=(rp[r.phase]||'')+(r.rollback?' '+RL.t('Текущие версии')+': '+r.rollback:'');
 }
}

const pluralRules={ru:new Intl.PluralRules('ru'),en:new Intl.PluralRules('en')};
function quantity(n,one,few,many){
 return (n??0).toLocaleString(RL.locale)+' '+RL.t(({one,few}[pluralRules[RL.lang].select(n)]||many));
}
const fileCount=n=>quantity(n,'файл','файла','файлов');
const gameCount=n=>quantity(n,'игра','игры','игр');
function duration(seconds){
 const t=Math.max(1,Math.ceil(seconds)),h=Math.floor(t/3600),m=Math.floor(t/60)%60,s=t%60;
 return '≈ '+[h?h+' '+RL.t('ч'):'',m?m+' '+RL.t('мин'):'',s&&!h?s+' '+RL.t('с'):''].filter(Boolean).join(' ');
}
function setMeter(key,done,total){
 const pct=total?(done>=total?100:Math.min(99,Math.round(done*100/total))):null;
 const bar=$(key+'-bar');
 bar.style.width=(total?Math.min(100,done*100/total):0)+'%';
 if(pct===null)bar.removeAttribute('aria-valuenow');
 else bar.setAttribute('aria-valuenow',pct);
 const label=pct===null?'—':pct+'%';
 if(key==='current'){$('percent').textContent=label;return}
 $(key+'-pct').textContent=label;
 const denom=document.createElement('em');
 denom.textContent='/ '+(total??'—');
 $(key+'-count').replaceChildren((done??'—')+' ',denom);
}
const categories={downloads:'Файлы игр',thumbnails:'Изображения',system:'BIOS',saves:'Сохранения',playlists:'Плейлисты'};
function renderProgress({phase,online,error,checked,progress:p}){
 renderVerification();
 const cur=p?.current, offline=phase==='waiting', failed=phase==='error', scanning=['starting','scanning'].includes(phase);
 const pending=p?Object.values(p.queue).reduce((a,b)=>a+b,0):null;
 const incomplete=p&&(p.conflicts||pending||p.games<p.games_total);
 const step=offline||failed?'offline':scanning?'scanning':phase==='syncing'?cur?.stage||'prepare':incomplete?'blocked':'done';
 const active=phase==='syncing'&&cur;
 $('device-status').textContent=online?RL.t('RetroArch доступен'):online===false?RL.t('Нет связи'):phase==='idle'?RL.t('Нет проверки'):RL.t('Проверяем');
 $('device-status').className='pill '+(online?'present':'missing');
 $('last-check').textContent=RL.t('Последняя проверка')+': '+date(checked);
 let msg='';
 if(failed)msg=RL.t('Ошибка синхронизации')+': '+RL.msg(error);
 else if(offline)msg=state.settings?.auto===false?RL.t('Откройте RetroArch на Apple TV и нажмите «Синхронизировать».'):RL.t('Откройте RetroArch на Apple TV. Сервис повторит проверку автоматически.');
 const saveIssues=Number(state.save_sync?.conflicts||0);
 if(saveIssues)msg+=(msg?' ':'')+RL.t('Конфликтов сохранений')+': '+saveIssues+'. '+RL.t('Выберите версию в карточке игры или в разделе «Синхронизация».');
 if(p?.conflicts>saveIssues)msg+=(msg?' ':'')+RL.t('Проблемных файлов')+': '+(p.conflicts-saveIssues)+'. '+RL.t('Подробнее в разделе «BIOS и файлы».');
 else if(step==='blocked'&&!msg)msg=RL.t('Остались недоступные файлы. Проверьте комплектность дисков и дорожек на NAS.');
 $('connection-banner').textContent=msg;
 $('connection-banner').hidden=!msg;
 window.rlUpdateHomeSync?.(state);
 setMeter('games',p?.games,p?.games_total);
 setMeter('files',p?.files,p?.files_total);
 for(const key of Object.keys(categories))$('queue-'+key).textContent=p?.queue[key]??'—';
 $('queue-sub').textContent=pending===null?RL.t('Состав очереди'):pending?RL.t('В очереди')+' '+fileCount(pending):RL.t('Очередь пуста');
 $('transfer').dataset.step=step;
 $('heading').textContent=({offline:RL.t('Восстановление приостановлено'),scanning:RL.t('Проверяем Apple TV'),
  blocked:RL.t('Восстановление не завершено'),done:!p?RL.t('Проверка ещё не проводилась'):p.files_total?RL.t('Синхронизация завершена'):RL.t('Нет файлов для восстановления')})[step]||RL.t('Восстановление на Apple TV');
 const eta=$('queue-eta');
 if(step==='done')eta.textContent=p?gameCount(p.games)+' '+RL.t('и')+' '+fileCount(p.files)+' '+RL.t('на Apple TV'):RL.t('Ожидаем первую сверку');
 else if(offline)eta.textContent=p?RL.t('Сверка от')+' '+date(state.last_success):RL.t('Ожидаем подключения');
 else if(failed||step==='blocked')eta.textContent=state.settings?.auto===false?RL.t('Ручная проверка'):RL.t('Интервал проверки')+' · '+state.interval+' '+RL.t('с');
 else if(scanning)eta.textContent=state.verification?.phase==='running'?'SHA-256 · '+state.verification.done+' '+RL.t('из')+' '+state.verification.total:RL.t('Сверяем файлы');
 else if(cur?.stalled)eta.textContent=RL.t('Ожидаем ответ Apple TV');
 else if(cur?.queue_eta!=null){
  const time=document.createElement('strong');
  time.textContent=duration(cur.queue_eta);
  eta.replaceChildren(RL.t('До завершения')+' ',time);
 }else eta.textContent=RL.t('Оцениваем время…');
 const show=cur&&!scanning;
 document.querySelector('.transfer-main').hidden=!show;
 if(show){
  const game=state.games.find(g=>g.path===cur.game),kind=cur.path.split('/')[0];
  const verify=cur.stage==='verify',waiting=cur.stalled||!active;
  $('current-game').textContent=game?.label||RL.t(categories[kind]);
  $('current-system').textContent=game?.system||'';
  $('current-system').hidden=!game;
  const img=$('current-cover');
  img.hidden=!game?.cover;
  if(game?.cover){
   const url='/cover/'+encodeURIComponent(game.cover);
   if(img.getAttribute('src')!==url)img.src=url;
  }
  $('file-name').textContent=cur.path.split('/').pop();
  $('phase').textContent=!active?RL.t('Пауза'):cur.stalled?RL.t('Ожидание'):verify?RL.t('Проверка файла'):cur.stage==='prepare'?RL.t('Подготовка'):RL.t('Передача');
  setMeter('current',cur.done,cur.size);
  $('volume').textContent=(verify?RL.t('Проверено')+' ':'')+bytes(cur.done)+' '+RL.t('из')+' '+bytes(cur.size);
  $('speed').textContent=waiting?'—':cur.speed?bytes(cur.speed)+RL.t('/с'):RL.t('Измеряем скорость…');
  $('file-eta').textContent=waiting?'':cur.done===cur.size?RL.t('Ожидаем подтверждение'):
   cur.eta!=null?(verify?RL.t('До конца проверки')+' ':RL.t('До конца передачи')+' ')+duration(cur.eta):'';
 }
 window.rlProgress?.(cur,show);
 window.managedUI?.progress(state);
}
let progressRequest=false,revision=0;
function serviceError(e){
 $('connection-banner').hidden=false;
 $('connection-banner').textContent=RL.t('Не удалось связаться с сервисом NAS.')+' '+e.message;
 if(state)window.rlUpdateHomeSync?.({...state,serviceError:$('connection-banner').textContent});
 $('speed').textContent='—';
 $('queue-eta').textContent=RL.t('Нет связи с NAS');
 $('file-eta').textContent='';
}
async function pollProgress(){
 if(!state||progressRequest||document.hidden)return;
 const before=revision;
 progressRequest=true;
 try{
  const response=await fetch('/api/progress',{signal:AbortSignal.timeout(4500)});
  if(!response.ok)throw Error(RL.t('Сервис недоступен'));
  const data=await response.json();
  if(before===revision){
   const finished=state.verification?.phase==='running'&&data.verification?.phase!=='running';
   Object.assign(state,data);
   if(finished){await refresh();return}
   renderProgress(data);
  }
 }catch(e){if(before===revision)serviceError(e)}
 finally{progressRequest=false}
}
async function refresh(){
 try{
  const response=await fetch('/api/state');
  if(!response.ok)throw Error(RL.t('Сервис недоступен'));
  const firstLoad=!state;
  state=await response.json();
  if(firstLoad&&selectedView==="profiles")profileUI.open();
  else if(selectedView==="profiles")profileUI.checkQueue(state.themeQueued);
  revision++;
  drawStats();
  if(!$('upload-system').options.length){
   $('upload-system').innerHTML=state.systems.map(s=>'<option>'+escapeHTML(s)+'</option>').join('');
   $('upload-sync').checked=state.settings.upload_selected;
  }
  renderView();
  renderProgress(state);
 }catch(e){serviceError(e)}
}
function drawStats(){
  $('device-ip').textContent=state.target;
  $('stat-games').textContent=$('nav-count').textContent=state.games.length;
  $('stat-systems').textContent=quantity(new Set(state.games.map(g=>g.system)).size,'система','системы','систем');
  $('stat-size').textContent=bytes(state.total_bytes);
  $('stat-files').textContent=fileCount(state.total_files)+' '+RL.t('на NAS');
}
window.addEventListener('rl-language',()=>{
 window.managedUI?.languageChanged?.();
 if(!state)return window.rlHeader?.();
 drawStats();
 renderQueue();
 renderView();
 renderProgress(state);
});
document.querySelectorAll('.nav').forEach(b=>b.onclick=()=>showView(b.dataset.view));$('file-filter').onchange=renderFiles;
$('sync').onclick=async()=>{try{await post('/api/sync');toast(RL.t('Проверка Apple TV запущена'));setTimeout(refresh,1200)}catch(e){toast(e.message)}};
$('add').onclick=()=>{$('upload-sync').checked=state?.settings?.upload_selected??true;hint();$('upload-dialog').showModal()};
function hint(){const kind=$('upload-kind').value; $('upload-sync').closest('label').hidden=kind!=='rom';const s=$('upload-system').value;$('system-field').hidden=kind==='bios';$('format-hint').textContent=kind==='bios'?'BIOS: .bin, .rom, .bios, .dat':({NES:'NES: .nes, .fds, .zip',SNES:'SNES: .smc, .sfc, .zip','Mega Drive':'Mega Drive: .md, .gen, .smd, .bin, .zip',PlayStation:'PlayStation: .bin + .cue, .chd, .iso, .pbp, .m3u',DOS:'DOS: .dosz, .zip'})[s]}
$('upload-kind').onchange=hint;$('upload-system').onchange=hint;
function queueFiles(files){if(uploading)return;queue=[...files].sort((a,b)=>{const rank=n=>/\.m3u$/i.test(n)?2:/\.cue$/i.test(n)?1:0;return rank(a.name)-rank(b.name)}).map(file=>({file,status:'ожидает'}));renderQueue()}
function renderQueue(){$('upload-queue').innerHTML=queue.map(q=>'<div class="queue-item '+(q.error?'error':q.done?'done':'')+'"><span>'+escapeHTML(q.file.name)+' · '+bytes(q.file.size)+'</span><span>'+escapeHTML(RL.msg(q.status))+'</span></div>').join('')}
$('upload-files').onchange=e=>queueFiles(e.target.files);$('dropzone').ondragover=e=>{e.preventDefault();$('dropzone').classList.add('drag')};$('dropzone').ondragleave=()=>$('dropzone').classList.remove('drag');$('dropzone').ondrop=e=>{e.preventDefault();$('dropzone').classList.remove('drag');queueFiles(e.dataTransfer.files)};
function upload(file,params,onProgress){return new Promise((resolve,reject)=>{const xhr=new XMLHttpRequest();xhr.open('POST','/api/upload?'+new URLSearchParams({...params,name:file.name}));xhr.setRequestHeader('X-CSRF-Token',state.csrf);xhr.setRequestHeader('Content-Type','application/octet-stream');xhr.upload.onprogress=e=>{if(e.lengthComputable&&onProgress)onProgress(Math.round(e.loaded/e.total*100))};xhr.onerror=()=>reject(Error(RL.t('Соединение прервано')));xhr.onload=()=>{try{const d=JSON.parse(xhr.responseText);if(xhr.status>=400)reject(Error(RL.msg(d.error)));else resolve(d)}catch(e){reject(Error(RL.t('Некорректный ответ сервера')))}};xhr.send(file)})}
$('upload-start').onclick=async()=>{if(!queue.length){toast(RL.t('Сначала выберите файлы'));return}uploading=true;$('upload-start').disabled=true;$('upload-files').disabled=true;$('upload-kind').disabled=true;$('upload-system').disabled=true;$('upload-progress').hidden=false;const params={kind:$('upload-kind').value,system:$('upload-system').value,sync:$('upload-sync').checked};for(const q of queue){if(q.done)continue;q.error=false;q.status='загрузка…';renderQueue();try{const r=await upload(q.file,params,p=>{$('upload-progress').value=p;q.status=p+'%';renderQueue()});q.done=true;q.status=r.duplicate?'уже есть':'готово'}catch(e){q.status=e.message;q.error=true}renderQueue()}uploading=false;$('upload-start').disabled=false;$('upload-files').disabled=false;$('upload-kind').disabled=false;$('upload-system').disabled=false;$('upload-progress').hidden=true;toast(queue.some(q=>q.error)?RL.t('Некоторые файлы не загружены. Причина указана в списке.'):RL.t('Файлы добавлены в библиотеку'));await refresh()};
$('cover-input').onchange=async e=>{const file=e.target.files[0];if(!file||!coverGame)return;try{await upload(file,{kind:'cover',system:coverGame.system,label:coverGame.label});toast(RL.t('Обложка добавлена'));await refresh()}catch(err){toast(err.message)}e.target.value=''};
$('backup-start').onclick=async()=>{try{$('backup-start').disabled=true;await post('/api/backup',{destination:$('backup-destination').value,capture:$('capture').checked});toast(RL.t('Создание резервной копии запущено'));setTimeout(refresh,800)}catch(e){toast(e.message);$('backup-start').disabled=false}};

$('restore-confirm').onclick=async()=>{try{$('restore-confirm').disabled=true;await post('/api/restore',{name:state.restore.name,saves:$('restore-saves').checked});toast(RL.t('Восстановление запущено'));setTimeout(refresh,800)}catch(e){toast(e.message)}};
$('backup-import').onchange=async e=>{
 const file=e.target.files[0];if(!file)return;
 $('backup-import').disabled=true;$('import-progress').textContent=RL.t('Загрузка 0%');
 try{
  await new Promise((resolve,reject)=>{const xhr=new XMLHttpRequest();xhr.open('POST','/api/backup/import');xhr.setRequestHeader('X-CSRF-Token',state.csrf);xhr.setRequestHeader('Content-Type','application/octet-stream');xhr.upload.onprogress=e=>{if(e.lengthComputable)$('import-progress').textContent=RL.t('Загрузка')+' '+Math.round(e.loaded/e.total*100)+'%'};xhr.upload.onload=()=>$('import-progress').textContent=RL.t('Архив загружен. Проверяем SHA-256…');xhr.onerror=()=>reject(Error(RL.t('Соединение прервано')));xhr.onload=()=>{try{const body=JSON.parse(xhr.responseText);if(xhr.status>=400)reject(Error(RL.msg(body.error)));else resolve(body)}catch(e){reject(Error(RL.t('Ошибка ответа сервера')))}};xhr.send(file)});
  $('import-progress').textContent=RL.t('Архив загружен и проверен');await refresh();$('restore-saves').checked=false;$('restore-dialog').showModal();renderBackups();
 }catch(err){$('import-progress').textContent=err.message;toast(err.message)}finally{$('backup-import').disabled=false;e.target.value=''}
};
window.addEventListener('DOMContentLoaded',()=>{showView('home');refresh();setInterval(refresh,5000);setInterval(pollProgress,1000)},{once:true});
