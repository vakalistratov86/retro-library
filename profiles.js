'use strict';
const profileUI=(()=>{
const esc=escapeHTML;
const icons={
 sliders:'M3 6h5m5 0h8M3 12h10m5 0h3M3 18h3m5 0h10 M8 4h5v4H8z M13 10h5v4h-5z M6 16h5v4H6z',
 download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
 upload:'M12 16V3M7 8l5-5 5 5M4 15v5h16v-5',
 tv:'M4 4h16a2 2 0 012 2v10a2 2 0 01-2 2H4a2 2 0 01-2-2V6a2 2 0 012-2M8 21h8',
 sync:'M3 11a9 9 0 0 1 15-6l3 3m0-6v6h-6M21 13a9 9 0 0 1-15 6l-3-3m0 6v-6h6',
 edit:'M4 16 16 4q2-2 4 0t0 4L8 20l-5 1zM14 6l4 4',
 delete:'M4 6h16M9 6V3h6v3M6 6l1 14h10l1-14M10 10v6m4-6v6',
 shield:'M12 2 3 6v5q1 7 9 11 8-4 9-11V6zM8 12l3 3 5-6',
 game:'M7 6h10c2 0 3 2 3.5 4l1.2 7a2.5 2.5 0 0 1-4.3 2L14 15H10l-3.4 4a2.5 2.5 0 0 1-4.3-2l1.2-7C4 8 5 6 7 6Z M6 11h4m-2-2v4m7-1h.1m2-2h.1',
 bolt:'M13 2 4 14h7l-1 8 10-13h-8z',arrow:'M3 12h18m-6-6 6 6-6 6',chev:'M9 6l6 6-6 6',
 file:'M6 2h8l5 5v15H5V2zm8 0v6h5M8 12h8m-8 4h6',history:'M4 5v5h5M4 10a9 9 0 1 1 1 7M12 7v5l3 2'
};
const svg=n=>'<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[n]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(i=>i.innerHTML=svg(i.dataset.icon));
let data={profiles:[]}, selected, mode='diff', busy=false, fresh=false, problem='';
let themeChoice='night-air';
const themeNames={original:'Исходная','night-air':'Ночной эфир'};
const themeButtons=document.querySelectorAll('#profiles-view [data-theme]');
function showTheme(){
 const name=themeNames[data.theme];
 $('theme-status').textContent=name?(fresh?'На Apple TV · ':'При проверке · ')+name:'Нет данных о теме';
 if(data.themePreview&&!$('theme-preview').src){
  $('theme-preview').onload=()=>$('theme-preview').hidden=false;
  $('theme-preview').src='/night-air.png';
 }
 themeButtons.forEach(b=>{
  b.disabled=busy;
  b.setAttribute('aria-pressed',String(themeChoice===b.dataset.theme));
 });
 if(data.themeQueued){
  $('theme-status').textContent='Ночной эфир · Ждём RetroArch';
  $('theme-send').textContent='Отменить установку';
  $('theme-send').disabled=busy;
  themeButtons.forEach(b=>b.disabled=true);
  return;
 }
 const restore=themeChoice==='original';
 if(!fresh&&!restore&&data.theme==='original'){
  $('theme-send').textContent='При подключении';
  $('theme-send').disabled=busy;
  return;
 }
 $('theme-send').textContent=restore?'Вернуть исходную':data.theme===themeChoice?'Проверить файлы темы':'Применить тему';
 $('theme-send').disabled=busy||!fresh||!name||(restore&&(!data.themeBase||data.theme==='original'));
}
themeButtons.forEach(b=>b.onclick=()=>{themeChoice=b.dataset.theme;showTheme()});
function changeTheme(){
 if(data.themeQueued){request('theme-cancel');return}
 const theme=themeChoice,revision=data.revision;
 if(!fresh){
  modal('Установить при подключении?', '<p>Когда RetroArch станет доступен, NAS один раз проверит настройки и установит «Ночной эфир». Если оформление изменилось, установка остановится.</p><p class="note">Откройте RetroArch в главном меню. После сообщения об установке в журнале перезапустите приложение.</p>',
   'Поставить в очередь',()=>request('theme-queue',{theme,revision}));
  return;
 }
 const restore=theme==='original',repair=theme===data.theme;
 const body=restore?'Вернём оформление из снимка перед установкой. Остальные настройки останутся прежними.':
 'Установим фоны, значки и шрифт XMB. Создадим отдельные миниатюры игр в рамке телевизора. Расположение элементов задаёт RetroArch.';
 modal(restore?'Вернуть исходную тему?':repair?'Проверить «Ночной эфир»?':'Применить «Ночной эфир»?',
 '<p>'+body+'</p><p class="note">Перед изменением настроек сохраним снимок на NAS. Игры, сохранения и исходные обложки останутся на месте.</p>'+
 '<p>Закройте игру и оставьте RetroArch открытым до завершения проверки. После смены темы перезапустите приложение.</p>',
 restore?'Вернуть исходную':repair?'Проверить файлы':'Применить тему', async()=>{
  $('ok').textContent='Проверяем файлы…';
  const ok=await request('theme',{theme,revision});
  if(ok)toast('Тема «'+themeNames[theme]+'». '+(data.verifiedAssets?'Проверено файлов: '+data.verifiedAssets+'. ':'')+'Перезапустите RetroArch.');
  else $('ok').textContent='Закрыть и обновить';
  if(!ok)$('form').onsubmit=e=>{e.preventDefault();$('modal').close();request('refresh')};
  return ok;
 });
}
$('theme-send').onclick=changeTheme;
const labels={
 audio_latency:'Задержка звука',audio_sync:'Синхронизация звука',audio_rate_control:'Коррекция частоты звука',
 audio_rate_control_delta:'Предел коррекции',audio_out_rate:'Частота звука',audio_resampler:'Ресемплер звука',
 video_vsync:'Вертикальная синхронизация',video_swap_interval:'Интервал VSync',video_shader_enable:'Шейдеры',
 video_hard_sync:'Жёсткая синхронизация GPU',video_frame_delay:'Задержка кадра',video_frame_delay_auto:'Автозадержка кадра',
 video_waitable_swapchains:'Ожидание вывода кадров',rewind_enable:'Перемотка',run_ahead_enabled:'Опережение кадров',
 preemptive_frames_enable:'Упреждающие кадры',nestopia_audio_type:'Режим звука',nestopia_favored_system:'Регион',
 nestopia_overclock:'Частота CPU',nestopia_blargg_ntsc_filter:'Фильтр NTSC',snes9x_region:'Регион',snes9x_blargg:'Фильтр NTSC',
 snes9x_audio_interpolation:'Интерполяция звука',snes9x_overclock_cycles:'Разгон CPU',
 genesis_plus_gx_region_detect:'Регион',genesis_plus_gx_blargg_ntsc_filter:'Фильтр NTSC',genesis_plus_gx_ym2612:'Синтезатор FM',
 pcsx_rearmed_neon_enhancement_enable:'Повышенное разрешение',pcsx_rearmed_spu_thread:'Отдельный поток звука',
 pcsx_rearmed_frameskip_type:'Пропуск кадров',pcsx_rearmed_spu_reverb:'Реверберация',pcsx_rearmed_dithering:'Дизеринг',
 dosbox_pure_force60fps:'Частота вывода',dosbox_pure_cycles:'Циклы CPU',dosbox_pure_cpu_core:'Ядро CPU',dosbox_pure_audiorate:'Частота звука'
};
function format(key,v){
 if(v==null)return 'По умолчанию';
 if(key==='dosbox_pure_force60fps')return v==='true'?'60 кадров/с':v==='false'?'Авто':v;
 if(['audio_latency','video_frame_delay'].includes(key))return v+' мс';
 if(['dosbox_pure_audiorate','audio_out_rate'].includes(key))return v+' Гц';
 const text={true:'Вкл.',false:'Выкл.',disabled:'Выкл.',enabled:'Вкл.',auto:'Авто',mono:'Моно',stereo:'Стерео',sinc:'Sinc'};
 return Object.hasOwn(text,v)?text[v]:v;
}
const current=()=>data.profiles.find(p=>p.id===data.active);
const previous=()=>data.profiles.find(p=>p.id===data.undo);
function render(){
 showTheme();
 const profiles=data.profiles;
 $('profile-alert').hidden=!problem;
 $('profile-alert').textContent=problem;
 $('active').textContent=current()?.name||(data.checked?'Свои настройки':'Не определён');
 $('time').textContent=date(data.checked);
 $('connection').textContent=busy?'Обмен данными…':fresh?'RetroArch доступен':'Нет свежих данных';
 $('connection').classList.toggle('offline',!fresh);
 $('count').textContent=profiles.length;
 $('list').innerHTML=profiles.map(p=>{
  const icon=p.kind==='preset'?'game':p.kind==='rollback'?'history':'sliders';
  const sub=p.kind==='preset'?(p.system==='all'?'5 систем · 60 Гц':({NES:'Nestopia',SNES:'Snes9x','Mega Drive':'Genesis Plus GX',PlayStation:'PCSX-ReARMed',DOS:'DOSBox Pure'})[p.system]):date(p.created);
  return '<button class="choice" data-id="'+p.id+'" aria-pressed="'+(p===selected)+'"><i class="tile">'+svg(icon)+'</i><div><strong>'+esc(p.name)+'</strong><small>'+esc(sub)+'</small></div>'+(current()===p?'<span class="pill">'+(fresh?'На Apple TV':'Совпадал')+'</span>':'<i class="chev">'+svg('chev')+'</i>')+'</button>';
 }).join('')||'<p class="muted">Сохраните первый профиль с Apple TV.</p>';
 document.querySelectorAll('#list .choice').forEach(b=>b.onclick=()=>{selected=profiles.find(p=>p.id===b.dataset.id);mode='diff';render()});
 for(const id of ['refresh','save','remove','edit'])$(id).disabled=busy;
 $('profile-detail').hidden=!selected;
 if(!selected)return;
 const diff=selected.changes;
 $('title').textContent=selected.name;
 $('description').textContent=selected.desc||'Сохранено с Apple TV · '+date(selected.created);
 $('remove').hidden=current()===selected||data.themeBase===selected.id;
 $('total').textContent=diff?.length??'—';
 $('size').textContent=selected.files.length;
 $('diff').setAttribute('aria-pressed',mode==='diff');
 $('contents').setAttribute('aria-pressed',mode==='contents');
 $('details').innerHTML=mode==='contents'?selected.files.map(path=>'<div class="file"><i>'+svg('file')+'</i>'+esc(path)+'</div>').join(''):
 !diff?'<div class="empty-state">Откройте RetroArch и нажмите «Обновить».</div>':
 !diff.length?'<div class="empty-state">Настройки совпадают с '+(fresh?'Apple TV':'последней проверкой')+'</div>':
 '<table><thead><tr><th>Параметр</th><th>'+(fresh?'На Apple TV':'При проверке')+'</th><th></th><th>В профиле</th></tr></thead><tbody>'+
 diff.map(r=>'<tr><td><strong>'+esc(labels[r.key]||r.key)+'</strong><small>'+esc(r.path.replace(/^config\//,''))+'</small></td><td>'+esc(format(r.key,r.old))+'</td><td class="arrow">'+svg('arrow')+'</td><td>'+esc(format(r.key,r.new))+'</td></tr>').join('')+'</tbody></table>';
 $('details').scrollTop=0;
 $('safe').textContent=!fresh?'Обновите сравнение перед отправкой.':diff?.length?'Перед заменой сохраним текущие настройки на NAS для отката.':'Настройки на устройстве актуальны.';
 $('send').disabled=!diff?.length||!fresh||busy;
 $('undo').hidden=!!diff?.length||!previous()?.changes?.length;
 $('undo').disabled=busy||!fresh;
 $('send').hidden=!$('undo').hidden;
}
async function request(op,body={}){
 if(busy||!state)return false;
 busy=true;problem='';render();
 try{
  const result=await post('/api/profiles/'+op,body);
  const id=result.selected||selected?.id;
  data=result;
  selected=data.profiles.find(p=>p.id===id)||data.profiles.find(p=>p.system==='all')||data.profiles[0];
  if(['refresh','save','send','theme'].includes(op))fresh=true;
  if(['refresh','send','theme-queue'].includes(op))themeChoice='night-air';
  if(op==='theme')themeChoice=data.theme;
  if(op!=='refresh')mode='diff';
  return true;
 }catch(e){
  if(['refresh','send','save','theme'].includes(op))fresh=false;
  problem=e.message||'Не удалось получить настройки';
  if(op==='send'||op==='theme'){
   try{data=await post('/api/profiles/list');selected=data.profiles.find(p=>p.id===body.id)||data.profiles[0]}catch{}
  }
  return false;
 }finally{busy=false;render()}
}
async function open(){
 if(busy)return;
 fresh=false;
 if(await request('list')&&state.online)await request('refresh');
}
function modal(title,body,ok,callback,danger=false){
 $('prompt').textContent=title;
 $('body').innerHTML=body;
 $('ok').className=danger?'danger':'primary';
 $('ok').textContent=ok;
 $('form').onsubmit=async e=>{
  e.preventDefault();
  $('ok').disabled=$('cancel').disabled=true;
  $('modal-error').textContent='';
  try{
   if(await callback())$('modal').close();
   else $('modal-error').textContent=problem;
  }finally{$('ok').disabled=$('cancel').disabled=false}
 };
 $('modal-error').textContent='';
 $('modal').showModal()
}
function editor(save){
 modal(save?'Сохранить с Apple TV':'Изменить профиль',
 (save?'<p>Сохраним общие настройки RetroArch, параметры ядер, игр и раскладки управления в отдельный профиль на NAS. Игры и сохранения в него не входят.</p><p class="note">Закройте игру. Сохраните изменения в RetroArch и оставьте приложение открытым.</p>':'')+
 '<label>Название профиля<input id="name" required maxlength="70" placeholder="Например, Для гостиной"></label><label>Описание<textarea id="desc" maxlength="320" rows="3" placeholder="Что важно запомнить об этих настройках"></textarea></label>',
 save?'Сохранить на NAS':'Сохранить',async()=>{
  if(!await request(save?'save':'edit',{id:save?null:selected.id,name:$('name').value,desc:$('desc').value}))return false;
  toast('Профиль сохранён');return true
 });
 if(!save){$('name').value=selected.name;$('desc').value=selected.desc}
 $('name').focus()
}
function send(){
 const p=selected,revision=data.revision;
 const changes=p.changes||[];
 if(!fresh||!changes.length)return;
 const paths=[...new Set(changes.map(r=>r.path))];
 modal('Отправить на Apple TV?', '<p>Применить профиль <b>«'+esc(p.name)+'»</b>? Изменится файлов — '+paths.length+'.</p>'+
 '<div class="paths">'+paths.map(path=>'<div>'+esc(path)+(changes.some(r=>r.path===path&&r.new==='Убрать')?' · убрать':'')+'</div>').join('')+'</div>'+
 '<p class="note">Перед заменой сохраним копию для отката. Игры и сохранения останутся на месте.</p>'+
 '<p>Сначала закройте игру и оставьте RetroArch открытым. После отправки перезапустите RetroArch.</p>',
 'Отправить на Apple TV',async()=>{
  if(!await request('send',{id:p.id,revision,version:p.version}))return false;
  toast('Файлы проверены. Перезапустите RetroArch на Apple TV.');return true
 })
}
$('save').onclick=()=>editor(true);$('edit').onclick=()=>editor(false);
$('send').onclick=send;
$('undo').onclick=()=>{selected=previous();mode='diff';render();send()};
$('remove').onclick=()=>modal('Удалить профиль с NAS?','<p>Профиль «'+esc(selected.name)+'» будет удалён с NAS. Настройки на Apple TV сохранятся.</p>','Удалить',async()=>{
 if(!await request('delete',{id:selected.id}))return false;
 toast('Профиль удалён');return true
},true);
$('refresh').onclick=()=>request('refresh');
$('cancel').onclick=document.querySelector('#modal .close').onclick=()=>{if(!busy)$('modal').close()};
$('modal').oncancel=e=>{if(busy)e.preventDefault()};
$('diff').onclick=()=>{mode='diff';render()};$('contents').onclick=()=>{mode='contents';render()};
return {open,checkQueue:queued=>{if(!busy&&data.themeQueued!==undefined&&queued!==data.themeQueued)open()}};
})();
