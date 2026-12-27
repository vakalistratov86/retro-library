'use strict';
// Reuse the existing transfer, backup and verification controls. Polling updates
// those controls even while a settings form or a confirmation dialog is open.
window.managedUI = (() => {
  const icon = (name, size = 20) => window.rlIcon(name, size);
  const esc = escapeHTML;
  const main = document.querySelector('main');
  const bar = $('page-title').closest('header');
  const find = (css, root = main) => root.querySelector(css);
  const all = (css, root = main) => [...root.querySelectorAll(css)];
  const pages = {
    sync: ['refresh-cw', 'Синхронизация', 'Состояние библиотеки и передача файлов на Apple TV.'],
    bios: ['folder-check', 'BIOS и файлы', 'Проверка системных файлов и сравнение библиотеки с Apple TV.'],
    profiles: ['sliders-horizontal', 'Конфигурации', 'Сравнивайте настройки RetroArch и переключайте профили на Apple TV.'],
    themes: ['palette', 'Темы RetroArch', 'Каталог оформления XMB для Apple TV.'],
    backup: ['archive', 'Резервные копии', 'Игры, BIOS, плейлисты, оформление, профили и сохранения в одном архиве.'],
    activity: ['history', 'Журнал', 'Последние 80 событий с момента запуска сервиса.'],
    settings: ['settings', 'Настройки', 'Правила переноса игр, сохранений и оформления.'],
    connection: ['network', 'Подключение', 'Параметры файлового сервера RetroArch на Apple TV.'],
    general: ['settings-2', 'Общие настройки', 'Параметры библиотеки на NAS.']
  };
  const nav = Object.keys(pages).filter(k => !['connection','general'].includes(k));
  const next = icon('chevron-right',17);
  const ctl = (action, name, text, primary=false) =>
    '<button type="button" class="'+(primary?'primary':'secondary')+'" data-m-action="'+action+'">'+icon(name,18)+text+'</button>';
  const badge = n => '<span class="mg-icon">'+icon(n,22)+'</span>';
  const rows = (items) => items.map(([k,v])=>'<div class="mg-pair"><span>'+esc(k)+'</span><b>'+esc(v||'—')+'</b></div>').join('');
  const jump = (to,name,title,sub,id='') => '<button class="mg-jump" data-m-action="'+to+'">'+icon(name,21)+
     '<span><b>'+esc(title)+'</b><small'+(id?' id="'+id+'"':'')+'>'+esc(sub)+'</small></span>'+next+'</button>';
  const formKeys = ['settings','general'];
  const drafts = {settings:{},general:{}};
  let active='', saving=false, galleryLoaded=false, expandedSaves=false;
  main.insertAdjacentHTML('afterbegin','<section id="mg-side" aria-label="Управление" hidden>'+
    '<p>Управление</p><nav aria-label="Разделы управления">'+nav.map(k=>
      '<button data-m-action="'+k+'">'+icon(pages[k][0])+pages[k][1]+'</button>').join('')+'</nav>'+
    '<button class="mg-scene" data-m-action="themes"><img alt="" hidden><span>Тема RetroArch</span><strong id="mg-theme">Открыть каталог</strong>'+next+'</button></section>');
  bar.insertAdjacentHTML('beforeend','<div id="mg-actions" hidden></div>');
  for(const key of ['sync','settings','connection','general']) {
    if(!$(key+'-view')) $('library-view').insertAdjacentHTML('beforebegin','<section id="'+key+'-view" class="view" hidden></section>');
  }
  // Existing artwork and cards are optional. Never use a broken preview as
  // content or fetch a remote image supplied by a game metadata record.
  const banner = system => state?.theme_id&&'/api/art/banner?system='+encodeURIComponent(system)+'&theme='+encodeURIComponent(state.theme_id);
  function picture(img, urls) {
    const list = urls.filter(Boolean);
    const key = list.join('|');
    if(img.dataset.key === key)return;
    img.dataset.key=key;
    img.hidden=true;
    const fallback=()=>{
      if(img.dataset.key!==key)return;
      const src=list.shift();
      if(src) img.src=src;
      else {img.hidden=true;img.onerror=null;img.removeAttribute('src')}
    };
    img.onload=()=>{img.hidden=false};
    img.onerror=fallback;
    fallback();
  }
  const displayTheme=id=>id==='original'?'Исходная':id.split('-').map(t=>t.charAt(0).toUpperCase()+t.slice(1)).join(' ');
  function applyThemePreview(){
    const t=$('tname').textContent;
    const known=t && !['—','Нет данных','Нет данных о теме'].includes(t);
    const label=known?t:state?.theme_id?displayTheme(state.theme_id):'Открыть каталог';
    $('mg-theme').textContent=label;
    if($('mg-settings-theme'))$('mg-settings-theme').textContent=label;
    if($('mg-settings-profile'))$('mg-settings-profile').textContent=$('active').textContent||'Открыть профили';
    const current=$('tcurrent').getAttribute('src');
    if(active) picture(find('.mg-scene img'), [banner('menu'),current]);
  }
  // Queue and meters share state with renderProgress(), which owns every byte
  // counter, ETA and the per-file SHA-256 round-trip indicator.
  const transfer=$('transfer'), stats=find('.stats'), syncPage=$('sync-view');
  syncPage.append(stats,transfer);
  all('article',stats).forEach((a,n)=>a.insertAdjacentHTML('afterbegin', badge(['library-big','gamepad-2','files','hard-drive'][n])));
  const core=document.createElement('div');
  core.className='mg-transfer-panel';
  core.innerHTML='<div class="mg-transfer-art"><img alt="" id="mg-scene-bg" hidden><img alt="" id="mg-scene-card" hidden>'+
    '<div><div class="mg-dir">'+icon('arrow-right-left',16)+'<span id="mg-direction"></span></div><strong id="mg-scene-title"></strong><small id="mg-scene-sub"></small></div></div>';
  core.append(find('.transfer-top',transfer),find('.transfer-main',transfer));
  core.insertAdjacentHTML('beforeend','<div class="mg-steps">'+['Сверка файлов','Передача','Проверка','Плейлисты'].map((s,j)=>
    '<span><em>'+(j+1)+'</em>'+s+'</span>').join('')+'</div><div id="mg-status"></div>');
  transfer.prepend(core);
  const qb=find('.queue-body',transfer);
  if(!$('queue-saves')) {
    $('queue-system').parentElement.insertAdjacentHTML('beforebegin','<div>'+icon('save')+'<span>Сохранения</span><b id="queue-saves">—</b></div>');
  }
  qb.insertAdjacentHTML('beforeend','<button class="mg-text" data-m-action="activity">Журнал операций '+icon('arrow-right',17)+'</button>');
  transfer.insertAdjacentHTML('beforeend','<div class="mg-save-area"><div class="mg-save-summary">'+badge('save')+
     '<div><h3>Сохранения</h3><span id="mg-save-state"></span></div><button class="mg-text" data-m-action="settings" id="mg-to-saves"></button></div>'+
     '<div id="mg-conflicts" hidden></div></div><button class="mg-sync-policy" data-m-action="settings">'+badge('timer')+
     '<span><b id="mg-policy-title"></b><small id="mg-policy-sub"></small></span>'+next+'</button>');
  const transferHeading={offline:'Нет подключения',scanning:'Проверяем файлы',blocked:'Требуется внимание',done:'Синхронизация'};
  function gameArtwork(img,g){
    picture(img,[g&&'/api/art/card?path='+encodeURIComponent(g.path),g?.cover&&'/cover/'+encodeURIComponent(g.cover)]);
  }
  function saveStats(s){
    const summary=s.save_sync||{};
    const issue=g=>g.save_conflicts||g.save_warning;
    const tasks=s.games.filter(issue);
    const ready=s.games.filter(g=>g.save_count&&!issue(g));
    const visible=expandedSaves?tasks.concat(ready):tasks;
    const affected=visible.map(g=>'<button data-m-game="'+esc(g.path)+'"><span>'+esc(g.label)+' · '+esc(g.system)+'</span>'+
      '<small'+(issue(g)?'':' class="mg-ready"')+'>'+esc(g.save_conflicts?'Конфликтов: '+g.save_conflicts:g.save_warning||fileCount(g.save_count))+'</small>'+next+'</button>').join('');
    const warnings=(summary.errors||[]).map(e=>'<p>'+esc(e.message||e.error||e)+'</p>').join('');
    const box=$('mg-conflicts'), html=affected+warnings;
    if(saveStats.last!==html){saveStats.last=html;box.innerHTML=html}
    box.hidden=!html;
    const note=[];
    if(summary.conflicts)note.push('Отличаются: '+summary.conflicts);
    if(summary.pending)note.push('Ожидают: '+summary.pending);
    if(summary.pulled)note.push('На NAS: +'+summary.pulled);
    if(summary.sent)note.push('На Apple TV: +'+summary.sent);
    if(!note.length)note.push(summary.checked?'Проверка '+date(summary.checked):'Нет данных о последней проверке');
    if(summary.total!=null)note.unshift(fileCount(summary.total));
    $('mg-save-state').textContent=note.join(' · ');
    const b=$('mg-to-saves');
    b.removeAttribute('aria-expanded');
    delete b.dataset.mGame;
    if(ready.length&&ready.length+tasks.length>1){
      b.dataset.mAction='show-saves';
      b.setAttribute('aria-expanded',String(expandedSaves));
      b.innerHTML=(expandedSaves?'Свернуть':'Все игры')+icon('arrow-right',17);
    }else if(tasks.length+ready.length===1){
      b.dataset.mGame=(tasks[0]||ready[0]).path;
      delete b.dataset.mAction;
      b.innerHTML=(tasks.length?'Проверить':'К слотам')+icon('arrow-right',17);
    }else{
      b.dataset.mAction='settings';
      b.innerHTML='Настройки'+icon('arrow-right',17);
    }
  }
  function progress(s){
    if(!active||!s)return;
    if(active==='bios')verifySummary(s);
    if(active==='connection'||active==='settings'||active==='general')deviceStatus(s);
    if(active!=='sync')return;
    const p=s.progress,cur=p?.current,step=transfer.dataset.step;
    const g=cur&&s.games.find(x=>x.path===cur.game);
    const running=cur&&!find('.transfer-main',transfer).hidden;
    const scene=g?.system||'menu';
    const artKey=[scene,s.theme_id,g?.path,g?.art_version].join('|');
    if(core.dataset.key!==artKey) {
      core.dataset.key=artKey;
      picture($('mg-scene-bg'),[g&&'/api/art/hero?path='+encodeURIComponent(g.path),banner(scene)]);
      gameArtwork($('mg-scene-card'),g);
    }
    $('mg-direction').textContent=step==='offline'?'Ожидание подключения':cur?.direction==='pull'?'Apple TV → NAS':running?'NAS → Apple TV':'NAS ↔ Apple TV';
    $('mg-scene-title').textContent=g?.label||transferHeading[step]||$('current-game').textContent||'Apple TV';
    $('mg-scene-sub').textContent=g?g.system+' · '+(g.save_count?fileCount(g.save_count)+' сохранений':'Файлы игры'):
      s.online?'RetroArch доступен':s.online===false?'Откройте RetroArch на Apple TV':'Проверяем соединение';
    $('mg-status').textContent=step==='offline'?'Оставьте RetroArch открытым в главном меню.'+
      (s.settings?.auto===false?' Нажмите «Синхронизировать», чтобы повторить проверку.':' После подключения сервис заново проверит файлы.'):
      step==='done'&&s.last_success?'Последняя успешная сверка · '+date(s.last_success):'';
    const phase=step==='done'?4:step==='scanning'?0:cur?.path?.startsWith('playlists/')?3:step==='verify'?2:running?1:-1;
    all('.mg-steps span').forEach((item,n)=>{
      item.classList.toggle('mg-now',phase===n);
      item.classList.toggle('mg-done',phase>n);
    });
    $('mg-policy-title').textContent=s.settings?.auto===false?'Ручная синхронизация':'Автосинхронизация';
    $('mg-policy-sub').textContent=s.settings?.auto===false?'Изменить настройки':'Интервал проверки · '+(s.settings?.interval||s.interval)+' с';
    if(p?.queue?.saves==null)$('queue-saves').textContent=p?0:'—';
    saveStats(s);
  }

  const settingDefs={
    settings:[
      ['Синхронизация',[
        ['auto','refresh-cw','Автоматическая проверка','Проверять доступность RetroArch и восстанавливать отсутствующие файлы.'],
        ['interval','timer','Интервал проверки','От 15 до 3600 секунд.'],
        ['upload_selected','list-plus','Новые игры на Apple TV','Включать перенос по умолчанию в окне загрузки.']
      ]],
      ['Сохранения',[
        ['pull_saves','save','Забирать прогресс с Apple TV','Хранить новые версии на NAS вместе с историей.'],
        ['push_saves','monitor-up','Передавать вместе с игрой','Включать недостающие слоты совместимого ядра.'],
        [null,'git-compare-arrows','Если версии различаются','При конфликте ни одна версия не заменится без подтверждения.','Спросить меня']
      ]]
    ],
    general:[
      ['Интерфейс Retro Library',[
        ['remember_view','layout-grid','Вид библиотеки','Запоминать последний режим отображения на этом устройстве.'],
        [null,'clock','Язык и формат времени','Русский интерфейс, 24-часовой формат.','ru-RU']
      ]],
      ['Источники и каталог',[
        ['metadata','image','Метаданные и изображения','Поиск через Libretro, Wikipedia и Wikidata после загрузки.'],
        ['themes_online','palette','Онлайн-каталог тем','Использовать проверенный каталог и локальный кэш при недоступности сети.']
      ]]
    ]
  };
  function settingRow([key,ico,title,help,value]){
    const tag=key?'label':'div';
    const ctrl=!key?'<strong>'+value+'</strong>':key==='interval'?
     '<span class="mg-seconds"><input name="interval" required type="number" step="1" min="15" max="3600" aria-label="Интервал проверки, секунд"> c</span>':
     '<input type="checkbox" name="'+key+'" class="mg-toggle" role="switch">';
    return '<'+tag+' class="mg-option">'+icon(ico,21)+'<span><b>'+title+'</b><small>'+help+'</small></span>'+ctrl+'</'+tag+'>';
  }
  function card(title,content){
    return '<article class="mg-box"><h2>'+esc(title)+'</h2>'+content+'</article>';
  }
  function deviceCard(){
    return '<article class="mg-box mg-device-widget"><div class="mg-image"><img hidden alt=""><div><h2>Apple TV</h2><span class="mg-connected"></span></div><p></p></div>'+
      jump('connection','network','Подключение','HTTP и WebDAV')+
      jump('profiles','sliders-horizontal','Профиль RetroArch','Открыть профили','mg-settings-profile')+
      jump('themes','palette','Тема RetroArch','Открыть каталог','mg-settings-theme')+'</article>'+
      card('Библиотека',jump('general','settings-2','Общие настройки','Интерфейс, каталог и метаданные')+
      jump('backup','archive','Резервные копии','Архивы и восстановление'));
  }
  function deviceStatus(s){
    const widget=find('.mg-device-widget');
    if(!widget)return;
    const label=find('.mg-connected',widget);
    label.textContent=s.online?'На связи':s.online===false?'Нет связи':'Проверяем';
    label.classList.toggle('mg-online',!!s.online);
    const build=s.build&&s.build!=='unknown'?s.build.replace(/^app-store-/,'App Store · '):'Сборка не задана';
    find('.mg-image p',widget).textContent=active==='connection'?'Последняя проверка · '+date(s.checked):'RetroArch · '+build;
  }
  function prepareSettings(name){
    const root=$(name+'-view');
    if(!state||!root)return;
    for(const k of [...formKeys,'connection']) if(k!==name)$(k+'-view').replaceChildren();
    const conn=name==='connection';
    const config=state.settings||{};
    const left=conn?
      card('Параметры устройства',rows([['Адрес в локальной сети',state.target],['Сборка RetroArch',state.build&&state.build!=='unknown'?state.build.replace(/^app-store-/,'App Store · '):'Не указана'],['Файловый сервер','HTTP · порт 80'],['Файловый доступ','WebDAV · порт 8080']])+
        '<p>Адрес и сборка задаются в параметрах приложения TrueNAS. Для проверки оставьте RetroArch открытым в главном меню.</p>')+
      card('Библиотека на NAS',rows([['Версия Retro Library',state.version],['Игры',gameCount(state.games.length)],['Файлов в библиотеке',fileCount(state.total_files)],['Размер библиотеки',bytes(state.total_bytes)]])):
      '<form id="mg-preferences">'+settingDefs[name].map(([title,fields])=>card(title,fields.map(settingRow).join(''))).join('')+
        '<div id="mg-settings-error" role="alert"></div></form>';
    root.innerHTML='<div class="mg-columns"><div>'+left+'</div><div>'+deviceCard()+'</div></div>';
    if(conn){
      const widget=find('.mg-device-widget');
      find('[data-m-action="connection"]',widget).remove();
      widget.insertAdjacentHTML('beforeend',jump('sync','refresh-cw','Синхронизация','Открыть очередь и результаты проверки'));
    }else{
      const form=$('mg-preferences');
      form.dataset.group=name;
      const draft=drafts[name];
      for(const field of form.querySelectorAll('input[name]')){
        const key=field.name;
        if(field.type==='checkbox')field.checked=draft[key]??Boolean(config[key]);
        else field.value=draft[key]??config.interval??state.interval;
        if(state.capabilities?.[key]===false||config[key]==null) {
          field.disabled=true;
          field.closest('label').querySelector('small').textContent=state.capabilities?.[key]===false?
            'Запрещено настройками контейнера.':'Параметр недоступен в текущей версии сервиса.';
        }
      }
      form.oninput=({target:f})=>{
        draft[f.name]=f.type==='checkbox'?f.checked:f.value;
        if((f.type==='checkbox'?f.checked:f.valueAsNumber)===state.settings[f.name])delete draft[f.name];
        $('mg-settings-error').textContent='';
      };
      form.onsubmit=saveSettings;
    }
    picture(find('.mg-image img', root),[banner('PlayStation'),banner('menu')]);
    applyThemePreview();deviceStatus(state);
    // Read the cached profile report; editing settings must not itself connect to RetroArch.
    post('/api/profiles/list').then(data=>{
      if(!root.contains($('mg-settings-profile')))return;
      $('mg-settings-profile').textContent=data.profiles.find(p=>p.id===data.active)?.name||(data.checked?'Свои настройки':'Не определён');
      const theme=data.theme&&displayTheme(data.theme);
      if(theme&&$('mg-settings-theme').textContent==='Открыть каталог')$('mg-settings-theme').textContent=theme;
    }).catch(()=>{ /* The current backup may hold the profile lock. */ });
  }
  async function saveSettings(e){
    e.preventDefault();
    if(saving||!state)return;
    const form=e.target;
    const draft=drafts[form.dataset.group];
    const submitted={...draft},payload={};
    for(const field of form.querySelectorAll('input[name]')){
      if(field.disabled||!Object.hasOwn(draft,field.name))continue;
      payload[field.name]=field.type==='checkbox'?field.checked:field.valueAsNumber;
    }
    if(!Object.keys(payload).length){toast('Нет изменений');return}
    const button=$('mg-save-settings');
    const info=$('mg-settings-error');
    saving=true;
    button.disabled=true;
    for(const field of form.elements)if(!field.disabled){field.dataset.editable='yes';field.disabled=true}
    try{
      const r=await post('/api/settings',payload);
      state.settings=r.settings;
      for(const key of Object.keys(payload)){
        if(draft[key]===submitted[key])delete draft[key];
      }
      toast('Настройки сохранены');
      await refresh();
    }catch(err){
      info.textContent=err.message;
      if(!info.isConnected)toast(err.message);
    }finally{
      button.disabled=false;saving=false;
      for(const field of form.querySelectorAll('[data-editable]')){field.disabled=false;delete field.dataset.editable}
    }
  }
  function syncFields(s){
    const form=$('mg-preferences');
    if(!form||saving)return;
    const draft=drafts[form.dataset.group];
    for(const f of form.querySelectorAll('input[name]')){
      if(f.disabled||f===document.activeElement||Object.hasOwn(draft,f.name))continue;
      if(f.type==='checkbox')f.checked=!!s.settings?.[f.name];
      else if(f.name==='interval')f.value=s.settings?.interval||s.interval;
    }
  }
  const pageSize=20;
  let filePage=0;
  const fileWrap=$('files-table').closest('.table-wrap');
  fileWrap.insertAdjacentHTML('afterend','<div id="mg-paging"></div>');
  function pageFiles(){
    const filter=$('file-filter').value;
    const count=state.inventory.filter(f=>!filter||f.state===filter).length;
    filePage=Math.min(filePage,Math.max(0,Math.ceil(count/pageSize)-1));
    all('tr',$('files-table')).forEach((row,n)=>{row.hidden=Math.floor(n/pageSize)!==filePage});
    const range=count?(filePage*pageSize+1)+'–'+Math.min(count,(filePage+1)*pageSize)+' из '+count:'';
    const content='<span>'+range+'</span><button aria-label="Назад" data-m-action="prev" '+(filePage?'':'disabled')+'>'+icon('chevron-left',17)+'</button>'+
        '<b>'+(filePage+1)+'</b><button aria-label="Далее" data-m-action="next" '+((filePage+1)*pageSize>=count?'disabled':'')+'>'+next+'</button>';
    if($('mg-paging').innerHTML!==content)$('mg-paging').innerHTML=content;
    $('mg-paging').hidden=count<=pageSize;
  }
  $('file-filter').addEventListener('change',()=>{filePage=0;pageFiles()});
  find('.check-panel',$('bios-view')).insertAdjacentHTML('beforeend','<div id="mg-check-progress" hidden><progress aria-label="Глубокая проверка" max="1"></progress><p></p></div>');
  function verifySummary(s){
    const panel=$('mg-check-progress'),v=s.verification;
    panel.hidden=!v||v.phase==='error'||!v.total;
    if(panel.hidden)return;
    const p=find('progress',panel);
    p.max=v.total;p.value=v.done;
    find('p',panel).textContent=v.phase==='running'?'Идёт проверка без записи на Apple TV':'Совпало по SHA-256 · '+v.done+' из '+v.total+
      (v.total>v.done?' · Требуют внимания: '+(v.total-v.done):'');
  }
  const backup=$('backup-view');
  const copyBox=find('.backup-grid article',backup);
  find('h2',copyBox).textContent='Новая копия';
  find('.panel-icon',copyBox).remove();
  const notes=find('.note-panel',backup);
  const noteText=notes.innerHTML;
  notes.innerHTML='<div id="mg-last-archive"></div><details class="mg-help"><summary>Как хранятся и проверяются архивы</summary>'+noteText+'</details>';
  $('capture').classList.add('mg-toggle');
  function backupSummary(s){
    const latest=s.backups.reduce((a,b)=>!a||String(b.created)>String(a.created)?b:a,null);
    const box=$('mg-last-archive');
    const stamp=JSON.stringify(latest);
    if(box.dataset.key!==stamp){
      box.dataset.key=stamp;
      const title=latest?date(latest.created):'Копий пока нет';
      const sub=latest?bytes(latest.size)+' · '+fileCount(latest.capture?.files||0)+' из RetroArch':'Создайте копию или загрузите TAR.';
      box.innerHTML='<div class="mg-image"><img alt="" hidden><span>Последняя копия</span><h2>'+esc(title)+'</h2><p>'+esc(sub)+'</p></div>'+
        (latest?'<div class="mg-proof">'+icon('shield-check')+'SHA-256 проверен</div><p>Снимок Apple TV · '+esc(latest.capture?date(latest.capture.captured):'не получен')+'</p>':'');
      picture(find('img',box),[banner('DOS'),banner('menu')]);
    }
    for(const b of all('.backup-delete',backup))b.disabled=$('backup-start').disabled;
  }

  const logs=$('activity-view');
  const logTopics=[
    ['Все события','history',null,'activity'],
    ['Ошибки','triangle-alert',/ошиб|не удалось|конфликт|отказ|не совпада|не хватает|невозможн/i,'bios'],
    ['Сохранения','save',/сохранени|сохранён|слот|прогресс|\.state|\.srm|\.sav/i,'sync'],
    ['Архивы','archive',/резервн|архив|\.tar/i,'backup'],
    ['Настройки','settings-2',/профил|конфигурац|тем[ыауе]|оформлен/i,'profiles'],
    ['Синхронизация','refresh-cw',/синхрон|плейлист|восстановлен|проверк|ожидани|apple tv/i,'sync']
  ];
  let topic=0, selectedEvent='', keyEvents='';
  logs.innerHTML='<div class="mg-log-buttons">'+logTopics.map(([label],k)=>'<button data-m-log="'+k+'">'+label+'</button>').join('')+
    '</div><div class="mg-columns"><div id="mg-log-list"></div><article id="mg-log-detail" class="mg-box"></article></div>';
  function showJournal(s){
    const stamp=JSON.stringify([s.events,selectedEvent,topic]);
    if(stamp===keyEvents)return;
    const target=$('mg-log-list'),detail=$('mg-log-detail');
    all('[data-m-log]',logs).forEach(b=>b.setAttribute('aria-pressed',String(+b.dataset.mLog===topic)));
    const list=s.events.filter(e=>!topic||logTopics[topic][2].test(e.message));
    const key=e=>e.time+'|'+e.message;
    const current=list.find(e=>key(e)===selectedEvent)||list[0];
    const typeOf=e=>logTopics.find(row=>row[2]?.test(e.message))||logTopics[0];
    detail.hidden=!current;
    if(!current){
      target.innerHTML='<p class="muted">Событий пока нет.</p>';
      keyEvents=stamp;return;
    }
    selectedEvent=key(current);
    target.innerHTML=list.map(e=>{
      const [,ico]=typeOf(e);
      return '<button class="mg-log-row" aria-pressed="'+(e===current)+'" data-m-event="'+s.events.indexOf(e)+'">'+
         '<time>'+esc(date(e.time))+'</time>'+badge(ico)+'<span>'+esc(e.message)+'</span>'+next+'</button>';
    }).join('');
    const [label,, ,dest]=typeOf(current);
    const game=s.games.find(g=>g.path&&current.message.includes(g.path))||
      s.games.filter(g=>g.label&&current.message.includes(g.label)).sort((a,b)=>b.label.length-a.label.length)[0];
    const go=game?'<button class="primary" data-m-game="'+esc(game.path)+'">Сохранения игры '+icon('arrow-right',17)+'</button>':
      dest==='activity'?'':ctl(dest,pages[dest][0],pages[dest][1]);
    detail.innerHTML='<div class="mg-image"><img hidden alt=""><span>'+esc(label)+'</span><h2>'+esc(game?.label||'Retro Library')+'</h2>'+
      '<p>'+esc(date(current.time))+'</p></div><p class="mg-message">'+esc(current.message)+'</p>'+
      (game?rows([['Платформа',game.system],['Ядро',game.core_name||game.core],['Сохранений',String(game.save_count||0)]]):'')+go;
    picture(find('img',detail),[game&&'/api/art/hero?path='+encodeURIComponent(game.path),banner(game?.system||'menu')]);
    keyEvents=JSON.stringify([s.events,selectedEvent,topic]);
  }
  const policyAction=()=>ctl('settings','settings-2','Настройки');
  function pageActions(k){
    switch(k){
      case 'sync':return policyAction()+ctl('sync-now','refresh-cw','Синхронизировать',true);
      case 'bios':return ctl('add-bios','plus','Добавить файлы');
      case 'profiles':return ctl('themes','palette','Каталог тем');
      case 'themes':return ctl('profiles','sliders-horizontal','Конфигурации');
      case 'backup':return ctl('import','upload','Загрузить TAR');
      case 'activity':return ctl('reload','refresh-cw','Обновить');
      case 'connection':return ctl('settings','arrow-left','Назад')+ctl('sync-now','refresh-cw','Синхронизировать',true);
      default:return(k==='general'?ctl('settings','arrow-left','Назад'):'')+
        '<button type="submit" class="primary" form="mg-preferences" id="mg-save-settings">'+icon('check',18)+'Сохранить изменения</button>';
    }
  }
  main.addEventListener('click',e=>{
    if(!active)return;
    const node=e.target.closest('[data-m-action],[data-m-game],[data-m-log],[data-m-event]');
    if(!node)return;
    const {mAction:op,mGame,mLog,mEvent}=node.dataset;
    if(op&&Object.hasOwn(pages,op)){showView(op);return}
    if(!state)return;
    if(mGame){window.rlGame?.open(mGame,'saves');return}
    if(mLog!=null){topic=Number(mLog);selectedEvent='';showJournal(state);return}
    if(mEvent!=null){
      const entry=state.events[Number(mEvent)];
      if(entry){selectedEvent=entry.time+'|'+entry.message;showJournal(state)}
      return;
    }
    if(op==='reload')refresh();
    if(op==='show-saves'){expandedSaves=!expandedSaves;saveStats(state)}
    if(op==='sync-now')$('sync').click();
    if(op==='import'&&!$('backup-import').disabled)$('backup-import').click();
    if(op==='add-bios'){
      $('upload-kind').value='bios';
      $('upload-kind').dispatchEvent(new Event('change'));
      $('add').click();
    }
    if(op==='next'||op==='prev'){filePage+=op==='next'?1:-1;pageFiles();fileWrap.scrollTop=0}
  });
  function view(k){
    const managed=Object.hasOwn(pages,k);
    if(active==='themes'&&k!=='themes')themeGallery.embed(false);
    active=managed?k:'';
    document.body.classList.toggle('rl-managed',managed);
    $('mg-side').hidden=$('mg-actions').hidden=!managed;
    $('save').hidden=k!=='profiles';
    if(!managed)return;
    bar.hidden=false;
    const page=pages[k];
    $('page-title').textContent=k==='activity'?'Журнал операций':page[1];
    $('page-subtitle').textContent=page[2];
    $('mg-actions').innerHTML=pageActions(k);
    const subsection=['general','connection'].includes(k)?'settings':k;
    for(const node of all('#mg-side nav button')){
      if(node.dataset.mAction===subsection){
        node.setAttribute('aria-current','page');
        node.parentElement.scrollLeft=node.offsetLeft-node.parentElement.offsetLeft;
      }else node.removeAttribute('aria-current');
    }
    if(k==='profiles'||k==='themes'){
      $('profiles-view').hidden=false;
      if(k==='themes')themeGallery.embed(true);
      galleryLoaded=!!state;
      if(state)profileUI.open();
    }
    if(formKeys.includes(k)||k==='connection')prepareSettings(k);
    if(k==='sync'){stats.hidden=transfer.hidden=false;core.dataset.key=''}
    applyThemePreview();
    window.scrollTo(0,0);
  }
  function update(k,s){
    if(!active||k!==active)return;
    if(s.theme_id&&!$('tcurrent').getAttribute('src'))$('mg-theme').textContent=displayTheme(s.theme_id);
    if(k==='themes'&&!galleryLoaded){galleryLoaded=true;profileUI.open()}
    if(k==='themes')profileUI.checkQueue(s.themeQueued);
    if(k==='bios')pageFiles();
    if(k==='backup'){
      backupSummary(s);
      find('button[data-m-action="import"]',$('mg-actions')).disabled=$('backup-import').disabled;
    }
    if(k==='activity')showJournal(s);
    if((formKeys.includes(k)||k==='connection')&&!$(k+'-view').childElementCount)prepareSettings(k);
    if(formKeys.includes(k))syncFields(s);
    progress(s);
  }
  return {view,update,progress,applyThemePreview};
})();
