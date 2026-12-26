'use strict';
let state=null, selectedSystem='', selectedView='library', queue=[], uploading=false, coverGame=null;
const $=id=>document.getElementById(id);
const escapeHTML=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const bytes=n=>{if(n===undefined||n===null)return '—';const units=['Б','КБ','МБ','ГБ','ТБ'];let i=0;while(n>=1024&&i<4){n/=1024;i++}return new Intl.NumberFormat('ru',{maximumFractionDigits:i>1?1:0}).format(n)+' '+units[i]};
const date=t=>t?new Date(t).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'ещё нет';
const states={blocked:'Нет комплекта на NAS',held:'Приостановлено',disabled:'Отключено',present:'На Apple TV',missing:'В очереди',update:'Обновление',conflict:'Отличается',unknown:'Не проверено'};
const pill=s=>'<span class="pill '+escapeHTML(s)+'">'+(states[s]||'Не проверено')+'</span>';
function toast(message){$('toast').textContent=message;$('toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').hidden=true,6500)}
async function post(url,data={}){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},body:JSON.stringify(data)});const body=await r.json();if(!r.ok)throw Error(body.error||'Ошибка запроса');return body}
function showView(view){selectedView=view;document.querySelectorAll('.view').forEach(e=>e.hidden=e.id!==view+'-view');document.querySelectorAll('.nav').forEach(e=>e.classList.toggle('active',e.dataset.view===view));const info={profiles:['Конфигурации RetroArch','Настройте оформление меню и выберите профиль для Apple TV.'],library:['Библиотека','Все ваши игры. Всегда под рукой.'],bios:['BIOS и файлы','Полный состав библиотеки и состояние Apple TV.'],backup:['Резервные копии','Сохраните коллекцию на отдельный носитель.'],activity:['Журнал','Добавление файлов, восстановление и резервные копии.']}[view];$('page-title').textContent=info[0];$('page-subtitle').textContent=info[1];
 const config=view==='profiles';
 document.querySelectorAll('header .header-actions,.stats,#transfer').forEach(el=>el.hidden=config);
 $('save').hidden=!config;
 if(config&&state)profileUI.open();
 renderView()}
function renderView(){if(!state)return;if(selectedView==='library')renderGames();if(selectedView==='bios')renderFiles();if(selectedView==='backup')renderBackups();if(selectedView==='activity')$('events').innerHTML=state.events.length?state.events.map(e=>'<div class="event"><time>'+date(e.time)+'</time><span>'+escapeHTML(e.message)+'</span></div>').join(''):'Событий пока нет.'}
function gameState(g){if(!g.selected)return 'disabled';if(g.missing_files?.length)return 'blocked';const values=[g.path,...(g.dependencies||[])].map(p=>state.files[p]?.state||'unknown');for(const s of ['blocked','conflict','held','missing','update','unknown'])if(values.includes(s))return s;return 'present'}
function platformIcon(system,badge=false){
 const platform=state.platforms?.[system]||system;
 const attrs=badge?'class="platform-icon system-label" title="'+escapeHTML(system)+'"':'class="platform-icon"';
 return '<span '+attrs+' aria-hidden="true" data-platform="'+escapeHTML(platform)+'">'+escapeHTML(system)+'</span>';
}
function systemTabs(systems){
 const tabs=$('system-tabs');
 const button=(key,title,inner)=>'<button type="button" data-system="'+escapeHTML(key)+'" title="'+escapeHTML(title)+'" aria-label="'+escapeHTML(title)+'" aria-pressed="'+(selectedSystem===key)+'" class="'+(selectedSystem===key?'selected':'')+'">'+inner+'</button>';
 tabs.innerHTML=button('','Все системы','Все системы')+systems.map(key=>button(key,key,platformIcon(key))).join('');
 tabs.onclick=e=>{
  const target=e.target.closest('button[data-system]');
  if(!target||!tabs.contains(target))return;
  selectedSystem=target.dataset.system;
  for(const b of tabs.children){
   b.classList.toggle('selected',b===target);
   b.setAttribute('aria-pressed',String(b===target));
  }
  renderGames();
 };
}
function renderFiles(){renderPlaylistIssues();$('bios-table').innerHTML=state.bios.map(b=>'<tr><td>'+escapeHTML(b.path.split('/').pop())+'</td><td>'+bytes(b.size)+'</td><td><span class="pill '+(b.known_good?'present':b.known_good===false?'conflict':'')+'">'+(b.known_good?'MD5 совпадает':b.known_good===false?'MD5 не совпадает':'Нет эталона')+'</span></td><td>'+pill(state.files[b.path]?.state||'unknown')+'</td></tr>').join('')||'<tr><td colspan="4">BIOS пока нет</td></tr>';const filter=$('file-filter').value;$('files-table').innerHTML=state.inventory.filter(f=>!filter||f.state===filter).map(f=>'<tr><td class="path">'+escapeHTML(f.path)+'</td><td>'+bytes(f.size)+'</td><td>'+fileStatus(f)+'</td></tr>').join('')||'<tr><td colspan="3">Нет файлов для этого фильтра</td></tr>'}
function renderBackups(){
 const sel=$('backup-destination'),old=sel.value;
 sel.innerHTML=state.destinations.map(d=>'<option value="'+escapeHTML(d.id)+'">'+escapeHTML(d.label)+' · свободно '+bytes(d.free)+'</option>').join('');
 if([...sel.options].some(o=>o.value===old))sel.value=old;
 $('capture-status').textContent=state.capture?'Последняя копия сохранений: '+date(state.capture.captured)+' · '+state.capture.files+' файлов.':'Сохранения ещё не получены. Откройте RetroArch перед копированием.';
 const b=state.backup, r=state.restore||{}, restoring=['checking','verifying','importing','restoring','capturing-current','sending-saves'].includes(r.phase), busy=['capturing','copying','verifying'].includes(b.phase)||restoring;
 $('backup-start').disabled=busy; $('backup-import').disabled=busy;
 const phases={capturing:'Получаем сохранения с Apple TV…',copying:'Создаём архив: '+(b.done||0)+' из '+(b.total||0)+' файлов',verifying:'Сверяем SHA-256 всех файлов архива…',complete:'Готово. Архив проверен и доступен для скачивания.',error:'Ошибка: '+b.error};
 $('backup-progress').textContent=(phases[b.phase]||'')+(b.note?' '+b.note:'');
 $('backup-list').innerHTML=state.backups.map(b=>'<article class="backup-record"><div><strong>'+escapeHTML(b.name)+'</strong><p>'+date(b.created)+' · '+bytes(b.size)+' · SHA-256 проверены</p><p>Профили NAS: '+(b.profiles||0)+' · Файлы настроек Apple TV: '+(b.settings??'—')+'</p><p>Сохранения: '+(b.capture?date(b.capture.captured):'не получены')+'</p>'+(b.note?'<p>'+escapeHTML(b.note)+'</p>':'')+'<details><summary>SHA-256 архива</summary><p class="path">'+escapeHTML(b.sha256)+'</p></details></div><div class="backup-actions"><button class="secondary restore-button" data-name="'+escapeHTML(b.name)+'" '+(busy?'disabled':'')+'>Восстановить</button><a class="secondary" href="/api/backup/download?name='+encodeURIComponent(b.name)+'" download>Скачать архив</a></div></article>').join('')||'<p class="muted">Готовых копий пока нет. Создайте первую или загрузите TAR-архив.</p>';
 document.querySelectorAll('.restore-button').forEach(button=>button.onclick=async()=>{
  try{await post('/api/restore/preview',{name:button.dataset.name});$('restore-saves').checked=false;$('restore-name').textContent=button.dataset.name;$('restore-summary').textContent='Проверяем контрольные суммы архива…';$('restore-confirm').disabled=true;$('restore-progress').textContent='';$('restore-dialog').showModal();setTimeout(refresh,800)}catch(e){toast(e.message)}
 });
 const rp={checking:'Проверяем SHA-256 архива…',verifying:'Повторно проверяем архив перед восстановлением…',importing:'Загружаем архив…',restoring:'Восстанавливаем файлы: '+(r.done||0)+' из '+(r.total||0), 'capturing-current':'Сохраняем текущий прогресс Apple TV перед заменой…','sending-saves':'Возвращаем сохранения и настройки на Apple TV…',complete:'Готово. Восстановлено на NAS: '+(r.restored||0)+'. Профили NAS: '+(r.profiles||0)+'. На Apple TV: '+(r.saves_restored||0)+'.',error:'Ошибка: '+r.error};
 $('restore-status').textContent=rp[r.phase]||'';
 if($('restore-dialog').open){
  $('restore-confirm').disabled=r.phase!=='ready';
  $('restore-saves').disabled=r.phase!=='ready'||!r.saves;
  if(r.phase==='ready'){
   $('restore-name').textContent=r.name;
   $('restore-summary').textContent='Добавить: '+r.add+' · Заменить: '+r.replace+' · Без изменений: '+r.unchanged+'. Сохранится новых игр: '+(r.games_preserved||0)+'. Карточек в копии: '+(r.metadata_count||0)+'. Избранных тем в копии: '+(r.favorites_count||0)+'. Профили NAS: '+(r.profiles||0)+'. Настройки Apple TV: '+(r.settings||0)+'. Всего с сохранениями: '+r.saves+' файлов'+(r.capture?' от '+date(r.capture.captured):'')+'.';
  }
  $('restore-progress').textContent=(rp[r.phase]||'')+(r.rollback?' Текущие версии: '+r.rollback:'');
 }
}
const plural=new Intl.PluralRules('ru');
function quantity(n,one,few,many){
 return n+' '+({one,few}[plural.select(n)]||many);
}
const fileCount=n=>quantity(n,'файл','файла','файлов');
const gameCount=n=>quantity(n,'игра','игры','игр');
function duration(seconds){
 const t=Math.max(1,Math.ceil(seconds)),h=Math.floor(t/3600),m=Math.floor(t/60)%60,s=t%60;
 return '≈ '+[h?h+' ч':'',m?m+' мин':'',s&&!h?s+' с':''].filter(Boolean).join(' ');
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
const categories={downloads:'Файлы игр',thumbnails:'Изображения',system:'BIOS',playlists:'Плейлисты'};
function renderProgress({phase,online,error,checked,progress:p}){
 renderVerification();
 const cur=p?.current, offline=phase==='waiting', failed=phase==='error', scanning=['starting','scanning'].includes(phase);
 const pending=p?Object.values(p.queue).reduce((a,b)=>a+b,0):null;
 const incomplete=p&&(p.conflicts||pending||p.games<p.games_total);
 const step=offline||failed?'offline':scanning?'scanning':phase==='syncing'?cur?.stage||'prepare':incomplete?'blocked':'done';
 const active=phase==='syncing'&&cur;
 $('device-status').textContent=online?'RetroArch доступен':online===false?'Нет связи':'Проверяем';
 $('device-status').className='pill '+(online?'present':'missing');
 $('last-check').textContent='Последняя проверка: '+date(checked);
 let msg='';
 if(failed)msg='Ошибка синхронизации: '+error;
 else if(offline)msg='Откройте RetroArch на Apple TV. Сервис повторит проверку автоматически.';
 if(p?.conflicts)msg+=(msg?' ':'')+'Проблемных файлов: '+p.conflicts+'. Подробнее в разделе «BIOS и файлы».';
 else if(step==='blocked'&&!msg)msg='Остались недоступные файлы. Проверьте комплектность дисков и дорожек на NAS.';
 $('connection-banner').textContent=msg;
 $('connection-banner').hidden=!msg;
 setMeter('games',p?.games,p?.games_total);
 setMeter('files',p?.files,p?.files_total);
 for(const key of Object.keys(categories))$('queue-'+key).textContent=p?.queue[key]??'—';
 $('queue-sub').textContent=pending===null?'Состав очереди':pending?'В очереди '+fileCount(pending):'Очередь пуста';
 $('transfer').dataset.step=step;
 $('heading').textContent=({offline:'Восстановление приостановлено',scanning:'Проверяем Apple TV',
  blocked:'Восстановление не завершено',done:p?.files_total?'Восстановление завершено':'Нет файлов для восстановления'})[step]||'Восстановление на Apple TV';
 const eta=$('queue-eta');
 if(step==='done')eta.textContent=p?gameCount(p.games)+' и '+fileCount(p.files)+' на Apple TV':'Ожидаем первую сверку';
 else if(offline)eta.textContent=p?'Сверка от '+date(state.last_success):'Ожидаем подключения';
 else if(failed||step==='blocked')eta.textContent='Интервал проверки · '+state.interval+' с';
 else if(scanning)eta.textContent=state.verification?.phase==='running'?'SHA-256 · '+state.verification.done+' из '+state.verification.total:'Сверяем файлы';
 else if(cur?.stalled)eta.textContent='Ожидаем ответ Apple TV';
 else if(cur?.queue_eta!=null){
  const time=document.createElement('strong');
  time.textContent=duration(cur.queue_eta);
  eta.replaceChildren('До завершения ',time);
 }else eta.textContent='Оцениваем время…';
 const show=cur&&!scanning;
 document.querySelector('.transfer-main').hidden=!show;
 if(show){
  const game=state.games.find(g=>g.path===cur.game),kind=cur.path.split('/')[0];
  const verify=cur.stage==='verify',waiting=cur.stalled||!active;
  $('current-game').textContent=game?.label||categories[kind];
  $('current-system').textContent=game?.system||'';
  $('current-system').hidden=!game;
  const img=$('current-cover');
  img.hidden=!game?.cover;
  if(game?.cover){
   const url='/cover/'+encodeURIComponent(game.cover);
   if(img.getAttribute('src')!==url)img.src=url;
  }
  $('file-name').textContent=cur.path.split('/').pop();
  $('phase').textContent=!active?'Пауза':cur.stalled?'Ожидание':verify?'Проверка файла':cur.stage==='prepare'?'Подготовка':'Передача';
  setMeter('current',cur.done,cur.size);
  $('volume').textContent=(verify?'Проверено ':'')+bytes(cur.done)+' из '+bytes(cur.size);
  $('speed').textContent=waiting?'—':cur.speed?bytes(cur.speed)+'/с':'Измеряем скорость…';
  $('file-eta').textContent=waiting?'':cur.done===cur.size?'Ожидаем подтверждение':
   cur.eta!=null?(verify?'До конца проверки ':'До конца передачи ')+duration(cur.eta):'';
 }
 for(const input of document.querySelectorAll('.game-select')){
  const card=input.closest('.game'),badge=card.querySelector('.game-bottom .pill');
  const current=show&&cur.game===input.dataset.path&&input.checked;
  card.classList.toggle('active-game',Boolean(current));
  if(current){
   badge.className='pill transferring';
   badge.textContent=$('phase').textContent+' · '+$('percent').textContent;
  }else if(badge.classList.contains('transferring')){
   const game=state.games.find(g=>g.path===input.dataset.path);
   if(game)badge.outerHTML=gameBadge(game);
  }
 }
}
let progressRequest=false,revision=0;
function serviceError(e){
 $('connection-banner').hidden=false;
 $('connection-banner').textContent='Не удалось связаться с сервисом NAS. '+e.message;
 $('speed').textContent='—';
 $('queue-eta').textContent='Нет связи с NAS';
 $('file-eta').textContent='';
}
async function pollProgress(){
 if(!state||progressRequest||document.hidden)return;
 const before=revision;
 progressRequest=true;
 try{
  const response=await fetch('/api/progress',{signal:AbortSignal.timeout(4500)});
  if(!response.ok)throw Error('Сервис недоступен');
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
  if(!response.ok)throw Error('Сервис недоступен');
  const firstLoad=!state;
  state=await response.json();
  if(firstLoad&&selectedView==="profiles")profileUI.open();
  else if(selectedView==="profiles")profileUI.checkQueue(state.themeQueued);
  revision++;
  $('device-ip').textContent=state.target;
  $('stat-games').textContent=$('nav-count').textContent=state.games.length;
  $('stat-systems').textContent=quantity(new Set(state.games.map(g=>g.system)).size,'система','системы','систем');
  $('stat-size').textContent=bytes(state.total_bytes);
  $('stat-files').textContent=fileCount(state.total_files)+' на NAS';
  if(!$('upload-system').options.length){
   $('upload-system').innerHTML=state.systems.map(s=>'<option>'+escapeHTML(s)+'</option>').join('');
   systemTabs(state.systems);
  }
  renderView();
  renderProgress(state);
 }catch(e){serviceError(e)}
}
document.querySelectorAll('.nav').forEach(b=>b.onclick=()=>showView(b.dataset.view));$('file-filter').onchange=renderFiles;
$('sync').onclick=async()=>{try{await post('/api/sync');toast('Проверка Apple TV запущена');setTimeout(refresh,1200)}catch(e){toast(e.message)}};
$('add').onclick=()=>{$('upload-dialog').showModal()};
function hint(){const kind=$('upload-kind').value,s=$('upload-system').value;$('system-field').hidden=kind==='bios';$('format-hint').textContent=kind==='bios'?'BIOS: .bin, .rom, .bios, .dat':({NES:'NES: .nes, .fds, .zip',SNES:'SNES: .smc, .sfc, .zip','Mega Drive':'Mega Drive: .md, .gen, .smd, .bin, .zip',PlayStation:'PlayStation: .bin + .cue, .chd, .iso, .pbp, .m3u',DOS:'DOS: .dosz, .zip'})[s]}
$('upload-kind').onchange=hint;$('upload-system').onchange=hint;
function queueFiles(files){if(uploading)return;queue=[...files].sort((a,b)=>{const rank=n=>/\.m3u$/i.test(n)?2:/\.cue$/i.test(n)?1:0;return rank(a.name)-rank(b.name)}).map(file=>({file,status:'ожидает'}));renderQueue()}
function renderQueue(){$('upload-queue').innerHTML=queue.map(q=>'<div class="queue-item '+(q.error?'error':q.done?'done':'')+'"><span>'+escapeHTML(q.file.name)+' · '+bytes(q.file.size)+'</span><span>'+escapeHTML(q.status)+'</span></div>').join('')}
$('upload-files').onchange=e=>queueFiles(e.target.files);$('dropzone').ondragover=e=>{e.preventDefault();$('dropzone').classList.add('drag')};$('dropzone').ondragleave=()=>$('dropzone').classList.remove('drag');$('dropzone').ondrop=e=>{e.preventDefault();$('dropzone').classList.remove('drag');queueFiles(e.dataTransfer.files)};
function upload(file,params,onProgress){return new Promise((resolve,reject)=>{const xhr=new XMLHttpRequest();xhr.open('POST','/api/upload?'+new URLSearchParams({...params,name:file.name}));xhr.setRequestHeader('X-CSRF-Token',state.csrf);xhr.setRequestHeader('Content-Type','application/octet-stream');xhr.upload.onprogress=e=>{if(e.lengthComputable&&onProgress)onProgress(Math.round(e.loaded/e.total*100))};xhr.onerror=()=>reject(Error('Соединение прервано'));xhr.onload=()=>{try{const d=JSON.parse(xhr.responseText);if(xhr.status>=400)reject(Error(d.error));else resolve(d)}catch(e){reject(Error('Некорректный ответ сервера'))}};xhr.send(file)})}
$('upload-start').onclick=async()=>{if(!queue.length){toast('Сначала выберите файлы');return}uploading=true;$('upload-start').disabled=true;$('upload-files').disabled=true;$('upload-kind').disabled=true;$('upload-system').disabled=true;$('upload-progress').hidden=false;const params={kind:$('upload-kind').value,system:$('upload-system').value,sync:$('upload-sync').checked};for(const q of queue){if(q.done)continue;q.error=false;q.status='загрузка…';renderQueue();try{const r=await upload(q.file,params,p=>{$('upload-progress').value=p;q.status=p+'%';renderQueue()});q.done=true;q.status=r.duplicate?'уже есть':'готово'}catch(e){q.status=e.message;q.error=true}renderQueue()}uploading=false;$('upload-start').disabled=false;$('upload-files').disabled=false;$('upload-kind').disabled=false;$('upload-system').disabled=false;$('upload-progress').hidden=true;toast(queue.some(q=>q.error)?'Некоторые файлы не загружены. Причина указана в списке.':'Файлы добавлены в библиотеку');await refresh()};
$('cover-input').onchange=async e=>{const file=e.target.files[0];if(!file||!coverGame)return;try{await upload(file,{kind:'cover',system:coverGame.system,label:coverGame.label});toast('Обложка добавлена');await refresh()}catch(err){toast(err.message)}e.target.value=''};
$('backup-start').onclick=async()=>{try{$('backup-start').disabled=true;await post('/api/backup',{destination:$('backup-destination').value,capture:$('capture').checked});toast('Создание резервной копии запущено');setTimeout(refresh,800)}catch(e){toast(e.message);$('backup-start').disabled=false}};

$('restore-confirm').onclick=async()=>{try{$('restore-confirm').disabled=true;await post('/api/restore',{name:state.restore.name,saves:$('restore-saves').checked});toast('Восстановление запущено');setTimeout(refresh,800)}catch(e){toast(e.message)}};
$('backup-import').onchange=async e=>{
 const file=e.target.files[0];if(!file)return;
 $('backup-import').disabled=true;$('import-progress').textContent='Загрузка 0%';
 try{
  await new Promise((resolve,reject)=>{const xhr=new XMLHttpRequest();xhr.open('POST','/api/backup/import');xhr.setRequestHeader('X-CSRF-Token',state.csrf);xhr.setRequestHeader('Content-Type','application/octet-stream');xhr.upload.onprogress=e=>{if(e.lengthComputable)$('import-progress').textContent='Загрузка '+Math.round(e.loaded/e.total*100)+'%'};xhr.upload.onload=()=>$('import-progress').textContent='Архив загружен. Проверяем SHA-256…';xhr.onerror=()=>reject(Error('Соединение прервано'));xhr.onload=()=>{try{const body=JSON.parse(xhr.responseText);if(xhr.status>=400)reject(Error(body.error));else resolve(body)}catch(e){reject(Error('Ошибка ответа сервера'))}};xhr.send(file)});
  $('import-progress').textContent='Архив загружен и проверен';await refresh();$('restore-saves').checked=false;$('restore-dialog').showModal();renderBackups();
 }catch(err){$('import-progress').textContent=err.message;toast(err.message)}finally{$('backup-import').disabled=false;e.target.value=''}
};
window.addEventListener('DOMContentLoaded',()=>{refresh();setInterval(refresh,5000);setInterval(pollProgress,1000)},{once:true});
