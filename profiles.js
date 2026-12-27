'use strict';
const profileUI=(()=>{
const esc=escapeHTML;
const t=(key,values)=>window.RL.t(key,values);
const msg=value=>window.RL.msg(value??'');
const profileName=p=>msg(p.name);
let redrawModal;
function profileDescription(p){
 return p.desc?msg(p.desc):t('Сохранено с Apple TV · {date}',{date:date(p.created)});
}
function settingName(key){
 const hidden=key.match(/^Другие параметры \((\d+)\)$/);
 return hidden?t('Другие параметры ({count})',{count:hidden[1]}):t(labels[key]||key);
}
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
let data={profiles:[]}, selected, mode='diff', busy=false, fresh=false, problem='', lastOnline;

function showTheme(){
 themeGallery.status(data,fresh,busy);
}
function changeTheme(row){
 const theme=row.id,revision=data.revision;
 const restore=theme==='original',repair=theme===data.theme;
 const offline=!fresh||!state?.online;
 redrawModal=()=>changeTheme(row);
 const name=msg(row.name);
 const title=offline?t('Установить «{name}» при подключении?',{name}):restore?t('Вернуть исходную тему?'):
   repair?t('Проверить «{name}»?',{name}):t('Применить «{name}»?',{name});
 const detail=restore?t('Вернём оформление из снимка перед установкой. Остальные настройки останутся прежними.'):
  t('Установим «{name}» и миниатюры выбранных игр.',{name})+' '+
  (row.cards?t('Оформление карточек задано темой.'):t('В этом каталоге нет данных карточек. Для новых миниатюр доступны только плоские шаблоны.'))+' '+
 (row.wallpapers?t('Фоны установятся вместе с темой. XMB будет менять их при переключении плейлистов.'):t('Расположение элементов задаёт XMB.'));
 const note=offline?t('Установка запустится один раз при подключении RetroArch. Если оформление изменится, передача остановится. Результат появится в журнале.'):t('Закройте игру и оставьте RetroArch открытым до завершения проверки.');
 modal(title,'<p>'+esc(detail)+'</p><p class="note">'+esc(t('Перед изменением настроек сохраним снимок на NAS. Игры, сохранения и исходные обложки останутся на месте.'))+
  '</p><p>'+esc(note)+' '+esc(t('После передачи полностью закройте и снова откройте RetroArch. Если оформление сбрасывается, отключите сохранение конфигурации при выходе перед повторной передачей.'))+'</p>',
 offline?t('Поставить в очередь'):restore?t('Вернуть исходную'):repair?t('Проверить файлы'):t('Применить тему'), async()=>{
  $('ok').textContent=t('Проверяем файлы…');
  const ok=await request(offline?'theme-queue':'theme',{theme,revision,version:row.version});
  if(ok)toast(offline?t('«{name}» ожидает подключения.',{name}):[
    t('Тема «{name}».',{name}),data.verifiedAssets?t('Проверено файлов: {count}.',{count:data.verifiedAssets}):'',
    t('Перезапустите RetroArch. Просмотр кадров — Start, затем поиск (X).')].filter(Boolean).join(' '));
  else{
   redrawModal=null;
   $('ok').textContent=t('Закрыть и обновить');
   $('form').onsubmit=e=>{e.preventDefault();$('modal').close();open()};
  }
  return ok;
 });
}
themeGallery.onChoose(changeTheme);
$('theme-cancel').onclick=()=>request('theme-cancel');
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
 if(v==null)return t('По умолчанию');
 if(key==='dosbox_pure_force60fps')return v==='true'?t('60 кадров/с'):v==='false'?t('Авто'):v;
 if(['audio_latency','video_frame_delay'].includes(key))return t('{number} мс',{number:v});
 if(['dosbox_pure_audiorate','audio_out_rate'].includes(key))return t('{number} Гц',{number:v});
 const text={true:'Вкл.',false:'Выкл.',disabled:'Выкл.',enabled:'Вкл.',auto:'Авто',mono:'Моно',stereo:'Стерео',sinc:'Sinc'};
 return Object.hasOwn(text,v)?t(text[v]):t(String(v));
}
const current=()=>data.profiles.find(p=>p.id===data.active);
const previous=()=>data.profiles.find(p=>p.id===data.undo);
function render(){
 showTheme();
 const profiles=data.profiles;
 $('profile-alert').hidden=!problem;
 $('profile-alert').textContent=msg(problem);
 $('active').textContent=current()?profileName(current()):(data.checked?t('Свои настройки'):t('Не определён'));
 $('time').textContent=date(data.checked);
 $('connection').textContent=busy?t('Обмен данными…'):fresh?t('RetroArch доступен'):t('Нет свежих данных');
 $('connection').classList.toggle('offline',!fresh);
 $('count').textContent=profiles.length;
 $('list').innerHTML=profiles.map(p=>{
  const icon=p.kind==='preset'?'game':p.kind==='rollback'?'history':'sliders';
  const sub=p.kind==='preset'?(p.system==='all'?t('5 систем · 60 Гц'):({NES:'Nestopia',SNES:'Snes9x','Mega Drive':'Genesis Plus GX',PlayStation:'PCSX-ReARMed',DOS:'DOSBox Pure'})[p.system]):date(p.created);
  return '<button class="choice" data-id="'+esc(p.id)+'" aria-pressed="'+(p===selected)+'"><i class="tile">'+svg(icon)+'</i><div><strong>'+esc(profileName(p))+'</strong><small>'+esc(sub)+'</small></div>'+(current()===p?'<span class="pill">'+(fresh?t('На Apple TV'):t('Совпадал'))+'</span>':'<i class="chev">'+svg('chev')+'</i>')+'</button>';
 }).join('')||'<p class="muted">'+esc(t('Сохраните первый профиль с Apple TV.'))+'</p>';
 document.querySelectorAll('#list .choice').forEach(b=>b.onclick=()=>{selected=profiles.find(p=>p.id===b.dataset.id);mode='diff';render()});
 for(const id of ['refresh','save','remove','edit'])$(id).disabled=busy;
 $('profile-detail').hidden=!selected;
 if(!selected)return;
 const diff=selected.changes;
 const cover=document.querySelector('#profile-detail .intro');
 const system=selected.system&&selected.system!=='all'?selected.system:'menu';
 const pack=state?.web_art_version||'';
 if(cover.dataset.system!==system+'|'+pack){
  cover.dataset.system=system+'|'+pack;
  cover.style.backgroundImage='linear-gradient(90deg, #191c22fa 25%, #191c22ac 75%, #191c22b3),url("'+window.rlBackdrop({system})+'")';
 }
 $('title').textContent=profileName(selected);
 $('description').textContent=profileDescription(selected);
 $('remove').hidden=current()===selected||data.themeBase===selected.id;
 $('total').textContent=diff?.length??'—';
 $('size').textContent=selected.files.length;
 $('diff').setAttribute('aria-pressed',mode==='diff');
 $('contents').setAttribute('aria-pressed',mode==='contents');
 $('details').innerHTML=mode==='contents'?selected.files.map(path=>'<div class="file"><i>'+svg('file')+'</i>'+esc(path)+'</div>').join(''):
 !diff?'<div class="empty-state">'+esc(t('Откройте RetroArch и нажмите «Обновить».'))+'</div>':
 !diff.length?'<div class="empty-state">'+esc(fresh?t('Настройки совпадают с Apple TV'):t('Настройки совпадают с последней проверкой'))+'</div>':
 '<table><thead><tr><th>'+esc(t('Параметр'))+'</th><th>'+esc(fresh?t('На Apple TV'):t('При проверке'))+'</th><th></th><th>'+esc(t('В профиле'))+'</th></tr></thead><tbody>'+
 diff.map(r=>'<tr><td><strong>'+esc(settingName(r.key))+'</strong><small>'+esc(r.path.replace(/^config\//,''))+'</small></td><td>'+esc(format(r.key,r.old))+'</td><td class="arrow">'+svg('arrow')+'</td><td>'+esc(format(r.key,r.new))+'</td></tr>').join('')+'</tbody></table>';
 $('details').scrollTop=0;
 $('safe').textContent=!fresh?t('Обновите сравнение перед отправкой.'):diff?.length?t('Перед заменой сохраним текущие настройки на NAS для отката.'):t('Настройки на устройстве актуальны.');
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
  if(op!=='refresh')mode='diff';
  return true;
 }catch(e){
  if(['refresh','send','save','theme'].includes(op))fresh=false;
  problem=e.message||t('Не удалось получить настройки');
  if(op==='send'||op==='theme'){
   try{data=await post('/api/profiles/list');selected=data.profiles.find(p=>p.id===body.id)||data.profiles[0]}catch{}
  }
  return false;
 }finally{busy=false;render()}
}
async function open(){
 if(busy)return;
 lastOnline=state?.online;
 themeGallery.load();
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
   else $('modal-error').textContent=msg(problem);
  }finally{$('ok').disabled=$('cancel').disabled=false}
 };
 $('modal-error').textContent='';
 if(!$('modal').open)$('modal').showModal();
}
function editor(save){
 redrawModal=()=>editor(save);
 modal(save?t('Сохранить с Apple TV'):t('Изменить профиль'),
 (save?'<p>'+esc(t('Сохраним общие настройки RetroArch, параметры ядер, игр и раскладки управления в отдельный профиль на NAS. Игры и сохранения в него не входят.'))+
  '</p><p class="note">'+esc(t('Закройте игру. Сохраните изменения в RetroArch и оставьте приложение открытым.'))+'</p>':'')+
 '<label>'+esc(t('Название профиля'))+'<input id="name" required maxlength="70" placeholder="'+esc(t('Например, Для гостиной'))+'"></label>'+
 '<label>'+esc(t('Описание'))+'<textarea id="desc" maxlength="320" rows="3" placeholder="'+esc(t('Что важно запомнить об этих настройках'))+'"></textarea></label>',
 save?t('Сохранить на NAS'):t('Сохранить'),async()=>{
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
 redrawModal=send;
 const paths=[...new Set(changes.map(r=>r.path))];
 modal(t('Отправить на Apple TV?'),'<p>'+esc(t('Применить профиль «{name}»? Изменится файлов — {count}.',{name:profileName(p),count:paths.length}))+'</p>'+
 '<div class="paths">'+paths.map(path=>'<div>'+esc(path)+(changes.some(r=>r.path===path&&r.new==='Убрать')?' · '+esc(t('убрать')):'')+'</div>').join('')+'</div>'+
 '<p class="note">'+esc(t('Перед заменой сохраним копию для отката. Игры и сохранения останутся на месте.'))+'</p>'+
 '<p>'+esc(t('Сначала закройте игру и оставьте RetroArch открытым. После отправки перезапустите RetroArch.'))+'</p>',
 t('Отправить на Apple TV'),async()=>{
  if(!await request('send',{id:p.id,revision,version:p.version}))return false;
  toast('Файлы проверены. Перезапустите RetroArch на Apple TV.');return true
 })
}
$('save').onclick=()=>editor(true);$('edit').onclick=()=>editor(false);
$('send').onclick=send;
$('undo').onclick=()=>{selected=previous();mode='diff';render();send()};
$('remove').onclick=function remove(){
 redrawModal=remove;
 modal(t('Удалить профиль с NAS?'),'<p>'+esc(t('Профиль «{name}» будет удалён с NAS. Настройки на Apple TV сохранятся.',{name:profileName(selected)}))+'</p>',t('Удалить'),async()=>{
 if(!await request('delete',{id:selected.id}))return false;
 toast('Профиль удалён');return true
 },true);
};
$('refresh').onclick=()=>request('refresh');
$('cancel').onclick=document.querySelector('#modal .close').onclick=()=>{if(!busy)$('modal').close()};
$('modal').oncancel=e=>{if(busy)e.preventDefault()};
$('diff').onclick=()=>{mode='diff';render()};$('contents').onclick=()=>{mode='contents';render()};
function checkQueue(queued){
 if(busy)return;
 if((data.themeQueued!==undefined&&queued!==data.themeQueued)||(state.online&&!lastOnline)){
  open();
  return;
 }
 if(lastOnline&&!state.online){
  fresh=false;
  render();
 }
 lastOnline=state.online;
}
function languageChanged(){
 if(data.profiles.length||data.checked||problem)render();
 if(!$('modal').open||busy||!redrawModal)return;
 const name=$('name')?.value,desc=$('desc')?.value,failed=$('modal-error').textContent;
 redrawModal();
 if(name!=null&&$('name')){$('name').value=name;$('desc').value=desc}
 if(failed)$('modal-error').textContent=msg(problem);
}
return {open,checkQueue,languageChanged};
})();
