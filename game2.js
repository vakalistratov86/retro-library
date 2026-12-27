'use strict';
// A separate view keeps the library's filters and selection intact.
// Save dialogs retain the exact hashes the user saw until the server rechecks them.
window.rlGame = (() => {
  const view = $('game-view');
  const dialog = document.createElement('dialog');
  dialog.id = 'gd-dialog';
  dialog.className = 'gd-dialog';
  dialog.setAttribute('aria-labelledby', 'gd-title');
  document.body.append(dialog);

  const t = (key, vars) => window.RL.t(key, vars);
  const tr = (key, vars) => escapeHTML(t(key, vars));
  const msg = text => text ? window.RL.msg(text) : '';
  const meta = g => window.RL.metadata(g) || {};
  const metadataState = value => metadataStates[value] ? t(metadataStates[value]) : '';
  const tabs = {overview:'Обзор', saves:'Сохранения', files:'Файлы', artwork:'Оформление', settings:'Настройки игры', history:'История'};
  const saveStatuses = {synced:'Совпадает', local:'На NAS', conflict:'Сравнить', remote:'На Apple TV', blocked:'Приостановлено', error:'Ошибка'};
  const E = escapeHTML;
  const icon = (name, width=19) => window.rlIcon(name, width);
  const basename = path => path.split('/').pop();
  const current = () => state?.games.find(g => g.path === detailPath);
  const fmt = time => {
    const value = new Date(typeof time === 'number' && time < 1e11 ? time*1000 : time);
    return !time || isNaN(value) ? '—' : window.RL.date(value, {day:'2-digit', month:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit'});
  };
  const button = (action, name, label, cls='', attrs='') =>
    `<button type="button" class="gd-btn ${cls}" data-gd="${action}" ${attrs}>${name ? icon(name) : ''}${E(label)}</button>`;
  const round = (action, name, label, attrs='') => button(action,name,'','gd-round',`title="${E(label)}" aria-label="${E(label)}" ${attrs}`);
  const link = (action, label) => button(action,'',label,'gd-link');
  const fact = (name, value) => `<div class="gd-fact"><span>${E(name)}</span><b>${E(value || '—')}</b></div>`;
  const note = (text, warn=false) => `<p class="gd-note${warn?' gd-warn':''}">${icon(warn?'circle-alert':'info')}<span>${E(text)}</span></p>`;
  const headline = (label, actions='', text='') =>
    `<div class="gd-heading"><div><h2>${E(label)}</h2>${text ? '<p>'+E(text)+'</p>' : ''}</div><div class="gd-actions">${actions}</div></div>`;
  const settings = () => state.settings || {};
  let tab = 'overview', back = 'library', scroll = 0;
  let heroHTML = '', paneHTML = '', actionHTML = '';
  let cache, loading, loadId = 0;
  let context = {}, busy = false;

  function open(path, next='overview') {
    if (!state?.games.some(g => g.path === path)) return toast(t('Игра не найдена в библиотеке'));
    if (selectedView !== 'game') {
      back = selectedView || 'library';
      scroll = window.scrollY;
    }
    cache = loading = null;
    loadId++;
    detailPath = path;
    tab = Object.hasOwn(tabs,next) ? next : 'overview';
    view.style.removeProperty('--gd-reserve');
    closePlacement();
    showView('game');
    window.scrollTo(0,0);
  }

  function go(next) {
    closePlacement();
    tab = next;
    render();
    view.querySelector('[aria-selected=true]')?.focus({preventScroll:true});
  }

  function hero(g) {
    const m = meta(g), summary = window.rlSummary(g);
    const facts = [m.year,m.genre,m.players ? t('Игроки · {count}',{count:m.players}) : null].filter(Boolean).map(E);
    const previous = {library:t('Библиотека'),home:t('Главная'),favorites:t('Избранное'),sync:t('Синхронизация')}[back] || t('Назад');
    return `<div class="gd-crumb">${button('back','arrow-left',previous,'gd-link')}${icon('chevron-right',15)}
        ${E(g.system)}${icon('chevron-right',15)}<span>${E(g.label)}</span></div>
      <div class="gd-hero">
        <div class="gd-bkg"><img data-rl-scene alt="" src="${E(window.rlBackdrop(g))}"></div>
        <button type="button" class="gd-art" data-gd="artwork" aria-label="${tr('Посмотреть оформление')}">${window.rlArt(g)}</button>
        <div class="gd-title"><h1 title="${E(g.label)}">${E(g.label)}</h1>
          <div class="gd-meta"><b>${E(g.system)}</b>${facts.map(f=>'<i></i>'+f).join('')}</div>
          ${summary?`<div class="gd-desc"><p>${E(summary)}</p></div>`:''}
          <div class="gd-actions" id="game-actions"></div>
        </div>
      </div>
      <div id="gd-placement" class="gd-box" role="group" aria-label="${tr('Действия с плейлистом')}" hidden></div>
      <div class="gd-tabs" role="tablist" aria-label="${tr('Карточка игры')}">${Object.entries(tabs).map(([k,label]) =>
        `<button id="gd-tab-${k}" role="tab" type="button" aria-controls="gd-pane" data-gd="${k}">${tr(label)}${k==='saves'?'<span class="gd-count"></span>':''}</button>`
      ).join('')}</div>`;
  }

  function core(g) {
    const name = g.core_name;
    return name && name!=='DETECT' ? (name.match(/\(([^()]*)\)$/)?.[1] || name) : t('Не указано');
  }
  function gameStatus(g) {
    if (!g.selected) return t('Игра не выбрана');
    if (g.missing_files?.length) return t('Нет комплекта на NAS');
    if (!state.online) return t('Ждём подключения');
    const s = gameState(g), plist = state.files[playlistPath(g)]?.state;
    if (s !== 'present') return states[s] || t('Не проверено');
    if (plist === 'conflict') return t('Плейлист отличается');
    if (plist !== 'present') return t('Ожидает плейлист');
    return t('Игра на Apple TV');
  }
  const toggle = g => `<button type="button" data-gd="select" role="switch" aria-label="${tr('На Apple TV')}" aria-checked="${Boolean(g.selected)}" class="gd-switch"></button>`;
  const presentOnTV = g => g.selected && state.online && gameState(g)==='present' && state.files[playlistPath(g)]?.state==='present';
  function actions(g) {
    const present = presentOnTV(g), liked = window.rlFavorite(g.path);
    const label = !g.selected ? t('Добавить на Apple TV') : present ? t('На Apple TV') : gameStatus(g);
    const favorite = liked ? t('Убрать из избранного') : t('В избранное');
    const withSaves = !g.selected && g.save_count && settings().push_saves!==false;
    return `<button type="button" class="gd-btn ${!g.selected?'gd-gold':present?'gd-present':'gd-tint'}"
        id="where-game" data-gd="${g.selected?'placement':'select'}"
        title="${E(withSaves?t('На Apple TV с сохранениями'):label)}"
        ${g.selected?'aria-expanded="false" aria-controls="gd-placement"':''}>
        ${icon(!g.selected?'monitor-up':present?'monitor-check':'clock-3',20)}<span>${E(label)}</span>${g.selected?icon('chevron-down',15):''}
      </button>
      <button type="button" class="gd-btn" id="like-game" data-gd="favorite" aria-pressed="${liked}" title="${E(favorite)}" aria-label="${E(favorite)}">
        ${icon('heart',20)}<span>${liked?tr('В избранном'):tr('В избранное')}</span>
      </button>`;
  }
  function closePlacement(restore=false) {
    const menu=$('gd-placement');
    if(!menu || menu.hidden)return;
    menu.hidden=true;
    $('where-game').setAttribute('aria-expanded','false');
    if(restore)$('where-game').focus({preventScroll:true});
  }
  function placement(g) {
    const menu=$('gd-placement'), trigger=$('where-game');
    if(!menu.hidden || !g.selected)return closePlacement(true);
    menu.innerHTML=`<div><b>${presentOnTV(g)?tr('В плейлисте {system}',{system:g.system}):tr('Выбрано для Apple TV')}</b>
      <small>${E(gameStatus(g))}</small></div>
      ${button('files','file-check',t('Файлы и проверка'))}${button('select','list-minus',t('Убрать из плейлиста…'))}`;
    trigger.setAttribute('aria-expanded','true');
    menu.hidden=false;
    const rect=trigger.getBoundingClientRect();
    menu.style.left=Math.max(12,Math.min(rect.left,document.documentElement.clientWidth-menu.offsetWidth-12))+'px';
    const height=menu.offsetHeight;
    const top=rect.bottom+height+20>innerHeight && rect.top>height+20 ? rect.top-height-8 : rect.bottom+8;
    menu.style.top=Math.max(12,Math.min(top,innerHeight-height-12))+'px';
    menu.querySelector('button').focus({preventScroll:true});
  }
  function dismissPlacement(event){
    if(!event.target.closest?.('#where-game,#gd-placement'))closePlacement();
  }
  document.addEventListener('pointerdown',dismissPlacement);
  document.addEventListener('focusin',dismissPlacement);
  window.addEventListener('scroll',()=>closePlacement(),{passive:true});
  window.addEventListener('resize',()=>{closePlacement();view.style.removeProperty('--gd-reserve')});

  function device(g) {
    const present = presentOnTV(g);
    const count = g.save_conflicts ? t('Конфликты · {count}',{count:g.save_conflicts}) : g.save_count ? fileCount(g.save_count) : t('Подробнее');
    return `<div class="gd-box gd-device">
      <div class="gd-between"><h3>${icon('tv-minimal',23)}Apple TV</h3></div>
      <div class="gd-between"><span class="gd-inline ${present?'gd-ok':''}">${icon(present?'circle-check':'clock-3',16)}${E(gameStatus(g))}</span>
        <small>${E(date(state.checked))}</small></div>
      <button type="button" class="gd-gamefile" data-gd="files">${icon('file-check-2',22)}
        <span>${E(basename(g.path))}<small>${E(g.system)} · ${E(core(g))}</small></span></button>
      <button type="button" data-gd="saves" class="gd-inline gd-save-link">${icon('save')}${tr('Сохранения')}<span>${E(count)}</span>${icon('chevron-right',16)}</button>
      ${g.selected ? button('sync','refresh-cw',t('Синхронизировать библиотеку'),'gd-tint') : ''}
    </div>`;
  }
  function media(g) {
    const art = g.artwork || [];
    return [g.cover || art[0],art[2],art[1]].map((path,k) => ({
      label:[t('Обложка'),t('Заставка'),t('Игровой процесс')][k],
      path,
      src:path ? '/cover/'+encodeURIComponent(path)+'?v='+encodeURIComponent(g.art_version||'') : ''
    }));
  }
  function imageBox(img,n) {
    return `<figure><button class="gd-image" type="button" data-gd="zoom" data-n="${n}" aria-label="${tr('Увеличить · {title}',{title:img.label})}" ${img.src?'':'disabled'}>
      ${img.src?`<img data-rl-media alt="${E(img.label)}" src="${E(img.src)}"><span>${icon('expand',17)}</span>`:icon('image',31)+t('Нет изображения')}
    </button><figcaption>${E(img.label)}</figcaption></figure>`;
  }
  function overview(g) {
    const m = meta(g);
    const region = m.region==='USA'?t('США'):m.region;
    const description = String(m.description?.text||'').trim();
    const warning = g.compatibility==='unsupported'||g.requires_ecwolf ? g.compatibility_reason : null;
    return `<div class="gd-overview">
      <section class="game-story"><h2>${tr('Об игре')}</h2>
        ${description?description.split(/\r?\n\s*\r?\n/).map(p=>`<p>${E(p)}</p>`).join(''):`<p>${E(['queued','processing'].includes(m.state)?metadataState(m.state):t('Описание пока не добавлено'))}</p>`}
        ${sources(m)}
      </section>
      <section class="game-facts"><h2>${tr('Характеристики')}</h2>${fact(t('Платформа'),g.system)}${fact(t('Год выпуска'),m.year)}${fact(t('Разработчик'),m.developer)}
        ${fact(t('Издатель'),m.publisher)}${region?fact(t('Регион'),region):''}${m.language||!region?fact(t('Язык'),window.rlLanguage(m.language)):''}
        ${fact(t('Жанр'),m.genre)}${m.players?fact(t('Игроки'),m.players):''}
      </section>
      <section class="game-shots"><h2>${tr('Скриншоты')}</h2><div class="gd-shots">${media(g).slice(1).map((img,n)=>imageBox(img,n+1)).join('')}</div></section>
      ${device(g)}
    </div>${warning?note(msg(warning),true):''}${g.save_warning ? note(msg(g.save_warning),true) : ''}`;
  }
  const thumb = img => img.src ? `<img data-rl-media alt="" src="${E(img.src)}">` : icon('image',30);
  function artwork(g) {
    return headline(t('Оформление'),button('upload','upload',t('Загрузить обложку PNG'),'gd-gold'),
      t('Тема RetroArch меняет оформление только на Apple TV. Здесь показана карточка Retro Library.'))+
      `<div class="gd-media">${media(g).map(imageBox).join('')}
        <figure><button type="button" class="gd-image gd-example" data-gd="zoom-card" aria-label="${tr('Увеличить карточку Retro Library')}">${window.rlArt(g)}</button>
          <figcaption>${tr('В Retro Library')}</figcaption></figure></div>
        <div class="gd-footer">${note(t('Ручную обложку сохраняем при повторном поиске. Формат PNG, до 10 МБ.'))}${link('themes',t('Темы RetroArch'))}</div>`;
  }
  function files(g) {
    const list = [[g.path,t('Файл игры')],...(g.dependencies||[]).map(p=>[p,t('Зависимость')]),[playlistPath(g),t('Плейлист')]];
    for (const art of media(g)) if(art.path) list.push([art.path,art.label]);
    const inventory = new Map((state.inventory||[]).map(f=>[f.path,f]));
    const lines = list.map(([path,label]) => {
      const bad = g.missing_files?.includes(path);
      const item = !g.selected ? {state:'disabled'} : bad ? {state:'blocked'} : state.files[path] || {state:'unknown'};
      return `<tr><td><span class="gd-inline">${icon('file',17)}<span title="${E(path)}">${E(basename(path))}</span></span></td>
        <td>${label}</td><td>${bytes(inventory.get(path)?.size)}</td><td>${fileStatus(item)}</td></tr>`;
    }).join('');
    return headline(t('Файлы игры'),button('bios','folder-open',t('BIOS и файлы'))+'<span data-gd-verify></span>',
      t('Глубокая проверка сравнивает содержимое файлов без записи на Apple TV.'))+
      `<div class="gd-pair"><div><div class="gd-box gd-table"><table><thead><tr><th>${tr('Файл')}</th><th>${tr('Тип')}</th><th>${tr('Размер')}</th><th>Apple TV</th></tr></thead><tbody>${lines}</tbody></table>
      <div data-gd-report></div></div></div>
      <div class="gd-box gd-pad"><h3>${icon('gamepad-2',23)}${tr('Запуск в RetroArch')}</h3>
        <div data-gd-readiness></div>${link('settings',t('Настройки игры'))}</div></div>`;
  }
  function gameSettings(g) {
    const push = settings().push_saves!==false;
    return headline(t('Настройки игры'),button('edit','pencil',t('Редактировать карточку')), t('Выбор игры изменяется сразу. Общие правила синхронизации задаются в настройках.'))+
      `<div class="gd-pair"><div class="gd-box gd-pad">
        <h3>${icon('tv-minimal')}${tr('Синхронизация с Apple TV')}</h3>
        <div class="gd-pref"><div><b>${tr('Добавить в плейлист {system}',{system:g.system})}</b><p>${tr('Восстанавливать недостающие файлы при подключении.')}</p></div>${toggle(g)}</div>
        <div class="gd-pref"><div><b>${tr('Сохранения вместе с игрой')}</b><p>${push?t('Передача включена для совместимых файлов.'):t('Передача сохранений на Apple TV отключена.')}</p></div>${link('saves',fileCount(g.save_count||0))}</div>
        <div class="gd-pref"><div><b>${tr('Автоматический перенос')}</b><p>${tr('Настройки сохранений, проверок и подключения.')}</p></div>${link('preferences',t('Настроить'))}</div>
        ${note(t('При снятии выбора игра исчезнет из плейлиста. Её файлы и сохранения останутся на обоих устройствах.'))}
      </div>
      <div class="gd-box gd-pad"><h3>${icon('file')}${tr('Файл на NAS')}</h3><p class="gd-path">${E(g.path)}</p>
        ${fact(t('Система'),g.system)}${fact(t('Ядро в плейлисте'),core(g))}${fact(t('Язык'),window.rlLanguage(meta(g).language))}${link('files',t('Файлы и совместимость'))}</div></div>${catalogStatus(g)}`;
  }

  // Only reload save metadata for the active game. Never apply a late response to another game's view.
  async function loadSaves(g,force=false) {
    if (!force && (loading || (cache && Date.now()-cache.loaded<4000))) return;
    const token = ++loadId;
    loading = token;
    let result;
    try {
      const r = await fetch('/api/saves?path='+encodeURIComponent(g.path), {cache:'no-store',signal:AbortSignal.timeout(20000)});
      const data = await r.json();
      if (!r.ok || !Array.isArray(data.slots)) throw Error(data.error||t('Не удалось получить список сохранений.'));
      result = data;
    } catch (e) {
      result = {error:e.message, slots:[]};
    }
    if (token!==loadId) return;
    loading = null;
    if (g.path!==detailPath) return;
    cache = {...result,loaded:Date.now()};
    if (selectedView==='game' && ['saves','history'].includes(tab)) render();
  }

  function slotTitle(s) {
    if (s.kind !== 'state') return t('В игре');
    const match = s.path.match(/\.state(\d*)$/i);
    if (match) return t('Слот {slot}',{slot:match[1]||0});
    return /\.auto$/i.test(s.path) ? t('Автослот') : t('Состояние');
  }
  function version(v) {
    return v ? `<span>${fmt(v.time)}<small>${bytes(v.size)}</small></span>` : '<span class="gd-dim">—</span>';
  }
  function statusLabel(s) {
    return t(saveStatuses[s.status] || 'Не проверено');
  }
  function slotTable(kind, slots, g) {
    const isState = kind==='state';
    const title = isState ? t('Состояния RetroArch') : t('Внутриигровые сохранения');
    const name = isState ? 'layers':'memory-stick';
    const set = slots.filter(s=>s.kind===kind);
    if (!set.length) {
      return `<div class="gd-box gd-empty">${icon(name,22)}<div><b>${title}</b><p>${isState?t('Пока нет сохранённых состояний.'):t('Отдельных файлов сохранения (.srm или .sav) пока нет.')}</p></div></div>`;
    }
    const rows = set.map(s => {
      const conflict = s.status==='conflict' && g.selected;
      const text = !g.selected && s.status==='conflict' ? t('Конфликт') : statusLabel(s);
      const n = slots.indexOf(s);
      const badge = conflict ? button('compare','arrow-right-left',text,'gd-tint',`data-n="${n}"`) :
        `<span class="gd-inline ${s.status==='synced'?'gd-ok':s.status==='error'||s.status==='blocked'?'gd-warn':''}">
          ${icon(s.status==='synced'?'circle-check':s.status==='local'?'hard-drive':s.status==='remote'?'tv-minimal':'circle-alert',16)}${E(text)}</span>`;
      return `<tr><td><div class="gd-slot"><span class="gd-num">${icon('save',20)}</span>
        <div><b>${E(slotTitle(s))}</b><small>${E(s.path)}</small></div></div></td>
        <td>${version(s.local)}</td><td>${version(s.remote)}</td>
        <td>${badge}</td><td>${round('versions','history',t('Версии · {file}',{file:s.path}),'data-n="'+n+'"')}</td></tr>
        ${s.message?`<tr><td colspan="5" class="gd-warn">${E(msg(s.message))}</td></tr>`:''}`;
    }).join('');
    return `<div class="gd-box gd-table gd-saves"><div class="gd-table-title"><h3>${icon(name)}${title}</h3>
      <span>${fileCount(set.length)}</span>${isState?'<small>'+E(core(g))+'</small>':''}</div>
      <table><thead><tr><th>${tr('Файл')}</th><th>NAS</th><th>Apple TV</th><th>${tr('Состояние')}</th><th aria-label="${tr('История')}"></th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  function saves(g) {
    const slots = cache?.slots || [];
    const conflict = slots.filter(s=>s.status==='conflict');
    const good = slots.length && slots.every(s=>s.status==='synced');
    const heading = headline(t('Сохранения игры'),
      (slots.length ? button('all-versions','history',t('История версий')) : '')+
      (g.selected ? button('sync','refresh-cw',t('Синхронизировать'),'gd-gold') : button('select','monitor-up',t('Добавить игру на Apple TV'),'gd-gold')));
    if(!cache) return heading+note(t('Читаем список сохранений…'));
    if(cache.error) return heading+note(msg(cache.error),true)+button('retry-saves','refresh-cw',t('Повторить'));
    const info = conflict.length ? t('Требуют выбора · {count}',{count:conflict.length}) : good ? t('Копии совпадают') : slots.length ? t('Сохранения · {count}',{count:slots.length}) : t('Пока нет сохранений');
    const warning = cache.warning || g.save_warning;
    const rules = settings();
    const autoInfo = (rules.push_saves===false?t('Перенос сохранений на приставку отключён.'):t('С игрой на Apple TV отправятся недостающие совместимые сохранения.'))+' '+
      (rules.pull_saves===false?t('Получение прогресса отключено.'):t('После выхода из игры оставь RetroArch открытым, чтобы получить прогресс на NAS.'));
    const art = media(g)[2];
    return heading+
      `<div class="gd-pair"><div class="gd-slots">
        ${!g.selected?note(t('Игра не выбрана для Apple TV. Синхронизация приостановлена, на экране данные последней проверки.')):
          !state.online?note(t('Apple TV недоступна. Показаны результаты последней проверки.')):''}
        ${warning?note(msg(warning),true):''}
        ${slotTable('state',slots,g)}${slotTable('save',slots,g)}
        ${cache.checked?'<p>'+tr('Последняя сверка · {time}',{time:fmt(cache.checked)})+'</p>':''}</div>
        <div class="gd-box gd-rules"><div class="gd-banner">${art.src?thumb(art):''}
        <span class="gd-inline ${good?'gd-ok':''}">${icon(good?'circle-check':'save',17)}${info}</span></div>
        <div class="gd-pad"><h3>${icon('monitor-up')}${tr('Вместе с игрой')}</h3><p>${autoInfo}</p>
          ${link('rules',t('Совместимость сохранений'))}${link('preferences',t('Настройки синхронизации'))}</div></div></div>`;
  }
  function history(g) {
    const keys = [g.path,basename(g.path),g.label,...(cache?.slots || []).map(s=>basename(s.path))];
    const items = (state.events||[]).filter(e=>e.path===g.path || (!e.path && keys.some(k=>k && e.message?.includes(k))));
    const content = items.length ? items.map(e=>`<div class="gd-event">${icon('history',18)}<time>${fmt(e.time)}</time><span>${E(msg(e.message))}</span></div>`).join('') :
      '<p>'+tr('В текущем журнале нет событий, связанных с этой игрой.')+'</p>';
    return headline(t('История игры'),button('activity','history',t('Весь журнал')),t('События этой игры из журнала текущего запуска.'))+
      `<div class="gd-pair"><div class="gd-box gd-pad">${content}</div>
       <div class="gd-box gd-pad"><h3>${icon('tv-minimal')}Apple TV</h3>${fact(t('Игра'),gameStatus(g))}
       ${fact(t('Сохранения'),fileCount(g.save_count||0))}${fact(t('Последняя проверка'),fmt(state.checked))}${link('saves',t('История сохранений'))}</div></div>`;
  }

  function showDialog(title, subtitle, html, ctx={}) {
    context = {...ctx,path:detailPath};
    dialog.innerHTML = `<div class="gd-between"><small>${E(subtitle)}</small>${round('close','x',t('Закрыть'))}</div>
      <h2 id="gd-title">${E(title)}</h2>${html}<p role="alert" hidden></p>`;
    if (!dialog.open) dialog.showModal();
    else dialog.querySelector('button').focus({preventScroll:true});
    dialog.scrollTop = 0;
  }
  function versions(g, slot=null) {
    const slots = slot ? [slot] : cache.slots;
    const items = [];
    let list='';
    for (const s of slots) {
      const versions = s.history || [];
      list += `<h3>${E(slotTitle(s))} · ${E(s.path)}</h3>`;
      for(const [v,label] of [[s.local,'NAS'],[s.remote,'Apple TV']]) {
        if (v) list += `<div class="gd-rev">${icon(label==='NAS'?'hard-drive':'tv-minimal')}<b>${label}</b>${version(v)}<small>${tr('Последняя сверка')}</small></div>`;
      }
      if(s.missing_after_conflict && g.selected && s.local) {
        const n = items.push({slot:s,version:s.local})-1;
        list+=button('restore','monitor-up',t('Отправить текущую копию NAS'),'gd-tint','data-n="'+n+'"');
      }
      if(!versions.length) list+='<p>'+tr('Предыдущих версий нет.')+'</p>';
      for(const v of versions) {
        const name = {nas:'NAS',tv:'Apple TV',capture:t('Архив')}[v.source] || t('Копия');
        const n = items.push({slot:s,version:v})-1;
        const act = v.sha256===s.local?.sha256 ? t('На NAS') :
          s.status==='conflict' && g.selected ? button('compare-rev','',t('Сравнить'),'gd-link',`data-n="${n}"`) :
          s.local && (s.missing_after_conflict || !['blocked','error'].includes(s.status)) ?
            button('restore','',t('Вернуть'),'gd-link',`data-n="${n}"`) : '';
        list+=`<div class="gd-rev">${icon('history')}<b>${name}</b>${version(v)}<span>${act}</span></div>`;
      }
    }
    showDialog(t('История версий'),g.label,list,{items});
  }
  function compare(g,s) {
    const choice = (key,title,name,v) => `<div class="gd-box gd-pad">
        <h3>${icon(name,23)}${title}</h3>${version(v)}
        <small>SHA-256 · ${E(v?.sha256?.slice(0,12))}…</small>
        ${button('choose-'+key,'',t('Выбрать {title}',{title}),'gd-tint',s.local?.sha256&&s.remote?.sha256?'':'disabled')}</div>`;
    showDialog(t('Какая версия нужна на обоих устройствах?'),g.label+' / '+slotTitle(s),
      `<p>${E(s.path)}</p><p>${tr('Содержимое файлов различается. По дате нельзя точно определить, где больше прогресса.')}</p>
       <div class="gd-choices">${choice('nas','NAS','hard-drive',s.local)}${choice('tv','Apple TV','tv-minimal',s.remote)}</div>
       ${note(t('Пока ты не выберешь версию, этот слот не будет заменён. Обе копии останутся в истории.'))}
       <div class="gd-footer">${link('selected-versions',t('История версий'))}${button('close','',t('Решить позже'))}</div>`,{slot:s});
  }
  function confirmVersion(g, s, choice, v) {
    const question = v && g.selected ? t('Заменить файл на NAS и на Apple TV?') :
      choice==='nas' ? t('Заменить файл на Apple TV?') : t('Заменить файл на NAS?');
    const target = v || (choice==='nas'?s.local:s.remote);
    const intent = {path:g.path,slot:s.path,local:s.local.sha256,remote:s.remote?.sha256||null};
    if(v) Object.assign(intent,{version:v.sha256,selected:g.selected});
    else intent.choice=choice;
    showDialog(question,g.label+' / '+slotTitle(s),
      `<p>${E(s.path)}</p>
       <div class="gd-rev">${icon('save')}<b>${v?t('Из истории'):choice==='nas'?t('С NAS'):t('С Apple TV')}</b>${version(target)}</div>
       ${note(t('Заверши игру перед заменой. Другие слоты и настройки не изменятся. Копии останутся в истории.'),true)}
       <div class="gd-footer">${button('cancel-resolution','arrow-left',t('Назад'))}${button('apply-version','check',t('Подтвердить замену'),'gd-gold')}</div>`,
      {slot:s,intent,selected:g.selected});
  }

  function sources(m) {
    const urls = [...new Set([m.description?.url,...(m.sources || []),...Object.values(m.artwork_sources||{})].map(publicSource).filter(Boolean))];
    if(!urls.length) return '';
    const wiki = publicSource(m.description?.url);
    const field = {releaseyear:t('год'),genre:t('жанр'),developer:t('разработчик'),publisher:t('издатель')};
    function sourceName(url) {
      const {hostname,pathname} = new URL(url);
      if(hostname.endsWith('.wikipedia.org'))return 'Wikipedia';
      if(hostname==='www.wikidata.org')return 'Wikidata';
      if(hostname==='www.mobygames.com')return 'MobyGames';
      if(hostname==='www.thegameisafootarcade.com' && pathname.endsWith('/Robocop-3-Game-Manual.pdf'))return t('Руководство для NES');
      if(['github.com','raw.githubusercontent.com'].includes(hostname)){
        const key=pathname.match(/\/metadat\/([a-z]+)\//)?.[1];
        if(pathname.startsWith('/libretro/'))return field[key]?'Libretro · '+field[key]:'Libretro';
        return 'GitHub';
      }
      return hostname;
    }
    return `<div class="gd-sources game-sources"><span>${tr('Источники')}</span>
      ${urls.map(url=>`<a href="${E(url)}" target="_blank" rel="noopener noreferrer">${E(sourceName(url))}${icon('external-link',14)}</a>`).join('')}
      ${wiki && new URL(wiki).hostname.endsWith('.wikipedia.org')?'<small>'+tr('Wikipedia · CC BY-SA 4.0 · описание может быть сокращено.')+'</small>':''}</div>`;
  }
  function catalogStatus(g) {
    const m = meta(g);
    const fields = {year:t('год'),genre:t('жанр'),developer:t('разработчик'),publisher:t('издатель')};
    const missing = (m.missing_fields||Object.keys(fields).filter(k=>!m[k])).map(k=>fields[k]||k);
    const match = {crc32:t('совпадение CRC32'),title:t('по названию'),manual:t('выбрано вручную'),verified:t('проверенная запись'),wikidata:t('по названию и платформе')};
    const text = [m.manual?t('Ручные правки'):metadataState(m.state),match[m.match]].filter(Boolean).join(' · ');
    const message = [msg(m.error), missing.length?t('Не найдены {fields}',{fields:missing.join(', ')}):'',
      m.warnings?.length?t('Часть источников временно недоступна'):'',
      m.next_retry?t('Следующий поиск {time}',{time:fmt(m.next_retry)}):''].filter(Boolean).join('. ');
    return `<div class="gd-footer gd-catalog"><div>${fact(t('В каталоге'),m.title)}${fact(t('Поиск'),text)}</div>
      ${message?note(message):''}</div>`;
  }
  function edit(g) {
    // Never submit display translations as original library metadata.
    const m=g.metadata||{}, display=meta(g);
    const translated = ['genre','language','developer','publisher'].some(key=>display[key]!==m[key]) ||
      display.description?.text !== m.description?.text || window.rlLanguage(m.language)!==(m.language || '');
    const field = (key,title,value) => `<label>${E(title)}<input name="${key}" value="${E(value)}" maxlength="240" ${key==='label'?'required':key==='year'?'inputmode="numeric" pattern="[0-9]{4}"':''}></label>`;
    const searchBusy = ['queued','processing'].includes(m.state);
    const choices = !m.candidates?.length ? '' : `<label>${tr('Похожие игры')}<select id="gd-candidate">${m.candidates.map(c=>
      `<option value="${E(c.title)}">${E(c.title)}${c.year?' · '+E(c.year):''}</option>`).join('')}</select></label>
      ${button('match','check',t('Использовать совпадение'),'gd-tint')}`;
    showDialog(t('Редактировать игру'),g.system+' / '+basename(g.path),
      `<div class="gd-editor"><div><div class="gd-cover">${thumb(media(g)[0])}</div>
        <input hidden type="file" id="gd-png" accept=".png,image/png">
        ${button('pick-png','image',t('Загрузить обложку'))}
        <small id="gd-png-status" role="status">${tr('Обложка обновится сразу после загрузки PNG.')}</small>${sources(m)}</div>
       <div>${translated ? note(t('Здесь показаны исходные данные библиотеки. Перевод отображается только при просмотре.')) : ''}<form id="gd-edit">
         ${field('label',t('Название в библиотеке и плейлисте'),g.label)}
         <div class="gd-fields">${field('year',t('Год'),m.year)}${field('genre',t('Жанр'),m.genre)}${field('language',t('Язык'),m.language)}
           ${field('developer',t('Разработчик'),m.developer)}${field('publisher',t('Издатель'),m.publisher)}</div>
         <label>${tr('Описание')}<textarea name="description" rows="3" maxlength="6000">${E(m.description?.text||'')}</textarea></label>
       </form>
       <div class="gd-search">${choices}
         ${button('lookup','refresh-cw',searchBusy?t('Поиск в очереди'):t('Повторить поиск информации'),'gd-link',searchBusy?'disabled':'')}
         <p>${E(msg(m.error) || metadataState(m.state))} ${tr('Поиск заменяет описание и сведения из каталога. Ручная обложка сохранится.')}</p>
       </div></div></div>
       <div class="gd-footer">${button('close','',t('Отмена'))}<button class="gd-btn gd-gold" form="gd-edit" type="submit">${icon('check')}${tr('Сохранить')}</button></div>`);
  }
  function transfer(g) {
    const blocked = g.missing_files?.length;
    const auto = settings().auto!==false;
    const text = blocked ? t('Сначала добавь недостающие файлы на NAS.') :
      !state.online ? t('Открой RetroArch на приставке и оставь его в главном меню.') :
      auto ? t('При открытом RetroArch передача начнётся автоматически.') : t('Автоматическая проверка выключена. Запусти синхронизацию вручную.');
    const saved = settings().push_saves===false ? t('Отключено в настройках') : msg(g.save_warning) || (g.save_count ? t('{count} на NAS',{count:fileCount(g.save_count)}) : t('Нет сохранений на NAS'));
    showDialog(t('Игра выбрана для Apple TV'),g.label,
      `<p>${text}</p>${fact(t('Игра и обложки'),fileCount(1+(g.dependencies?.length||0)+media(g).filter(a=>a.path).length))}
        ${fact(t('Сохранения'),saved)}${fact(t('Плейлист'),g.system)}
        ${note(t('Уже переданные файлы проверяются повторно. При конфликте сохранений выбери нужную версию вручную.'))}
        <div class="gd-footer">${link('saves',t('Сохранения'))}${button('queue','list-checks',t('Открыть очередь'),'gd-gold')}</div>`);
  }
  function rules(g) {
    showDialog(t('Как подбираются сохранения'),g.label,
      `<p>${tr('Оригинал, перевод и мод считаются разными версиями игры. Состояние RetroArch требует совместимого ядра.')}</p>
        ${fact(t('Платформа'),g.system)}${fact(t('Файл'),basename(g.path))}${fact(t('Ядро'),core(g))}
        ${note(t('Если путь совпадает у нескольких игр или совместимость не подтверждена, автоматический перенос спорного файла приостанавливается.'),true)}
        <div class="gd-footer">${link('preferences',t('Настройки'))}${button('close','check',t('Понятно'),'gd-gold')}</div>`);
  }

  const pages = {overview,saves,files,artwork,settings:gameSettings,history};
  // verification.js updates these nodes on every progress poll. Reparent, don't copy them.
  const sticky = {'verify-game':'verify','game-verification':'report','game-readiness':'readiness'};
  function render() {
    if(selectedView!=='game') return;
    const g=current();
    if(!g) {
      if(dialog.open)dialog.close();
      showView('library');
      return;
    }
    if(['saves','history'].includes(tab))loadSaves(g);
    const header=hero(g), controls=actions(g), content=pages[tab](g);
    const tabChanged=view.dataset.tab!==tab;
    const focused = view.contains(document.activeElement) && document.activeElement;
    const key = focused?.dataset?.gd;
    // A shorter tab must not force the browser to scroll the header down.
    // Reserve only the height already visible, even during asynchronous save reads.
    if((tabChanged || paneHTML!==content) && heroHTML===header){
      view.style.setProperty('--gd-reserve',Math.max(0,Math.ceil(innerHeight-view.getBoundingClientRect().top))+'px');
    }
    if(heroHTML!==header) {
      const pane=$('gd-pane') || document.createElement('div');
      pane.id='gd-pane';
      pane.setAttribute('role','tabpanel');
      view.innerHTML=header;
      view.append(pane);
      heroHTML=header;
      actionHTML='';
    }
    if(actionHTML!==controls){
      closePlacement();
      $('game-actions').innerHTML=controls;
      actionHTML=controls;
    }
    const count=view.querySelector('.gd-count');
    const badge=String(g.save_count||'');
    const warning=Boolean(g.save_conflicts||g.save_warning);
    if(count.dataset.count!==badge||count.dataset.warning!==String(warning)){
      count.innerHTML=(badge?'<b>'+E(badge)+'</b>':'')+(warning?icon('circle-alert',16):'');
      count.dataset.count=badge;
      count.dataset.warning=String(warning);
    }
    for(const el of view.querySelectorAll('[role=tab]')){
      const active=el.dataset.gd===tab;
      el.setAttribute('aria-selected',String(active));
      el.tabIndex=active?0:-1;
    }
    if(tabChanged || paneHTML!==content){
      const pane=$('gd-pane'), nodes=Object.keys(sticky).map($);
      view.dataset.tab=tab;
      pane.setAttribute('aria-labelledby','gd-tab-'+tab);
      pane.innerHTML=content;
      paneHTML=content;
      for(const node of nodes) {
        const holder = pane.querySelector('[data-gd-'+sticky[node.id]+']') || $('game-check');
        if(node.parentNode!==holder) holder.append(node);
      }
      if(tab==='files') {
        $('verify-game').className='gd-btn gd-gold';
        renderReadiness(g);
      }
    }
    if(key&&!focused.isConnected) [...view.querySelectorAll('[data-gd]')].find(el=>el.dataset.gd===key && el.dataset.n===focused.dataset.n)?.focus({preventScroll:true});
  }

  async function act(action, el, g) {
    const n=Number(el?.dataset.n);
    if(Object.hasOwn(tabs,action)) {
      if(dialog.open)dialog.close();
      return go(action);
    }
    const nav={activity:'activity',bios:'bios',preferences:'settings',themes:'themes',queue:'sync'};
    if(Object.hasOwn(nav,action)) {
      if(dialog.open)dialog.close();
      return showView(nav[action]);
    }
    switch(action) {
      case 'back': showView(back);window.scrollTo(0,scroll);break;
      case 'close': dialog.close();break;
      case 'favorite': await window.rlToggleFavorite(g.path);render();break;
      case 'upload':
        coverGame=g;$('cover-input').click();break;
      case 'zoom-card':
        showDialog(t('В Retro Library'),g.label,`<img data-rl-media class="gd-zoom" alt="" src="${E(window.rlCardURL(g))}">`);break;
      case 'pick-png': $('gd-png').click();break;
      case 'save-png': {
        const file=el.files[0];
        if(!file) return;
        el.value='';
        dialog.querySelector('[role=alert]').hidden=true;
        await upload(file,{kind:'cover',system:g.system,label:g.label});
        await refresh();
        if(current()?.path===g.path && dialog.open) {
          dialog.querySelector('.gd-cover').innerHTML=thumb(media(current())[0]);
          $('gd-png-status').textContent=t('Новая обложка добавлена.');
        }
        break;
      }
      case 'placement': placement(g);break;
      case 'zoom': {
        const image=media(g)[n];
        if(image.src)showDialog(image.label,g.label,`<img data-rl-media class="gd-zoom" alt="${image.label}" src="${E(image.src)}">`);
        break;
      }
      case 'edit': edit(g);break;
      case 'apply-edit': {
        const fields=Object.fromEntries(new FormData($('gd-edit')));
        await post('/api/game/edit',{path:g.path,...fields});
        dialog.close();toast(t('Карточка обновлена'));await refresh();break;
      }
      case 'match':
      case 'lookup':
        if(!confirm(t('Запустить поиск заново? Несохранённые изменения формы будут потеряны.')))return;
        await post('/api/metadata',{path:g.path,chosen:action==='match'?$('gd-candidate').value:undefined});
        dialog.close();toast(t('Поиск информации запущен'));await refresh();break;
      case 'select':
        closePlacement(true);
        if(!g.selected && !allowSelection([g.path]))return;
        if(g.selected && !confirm(t('Убрать игру из плейлиста Apple TV? Файлы и сохранения останутся на NAS и на приставке.')))return;
        await post('/api/selection',{paths:[g.path],selected:!g.selected});
        await refresh();
        if(detailPath===g.path && selectedView==='game' && current()?.selected)transfer(current());
        else toast(g.selected?t('Игра исключена из синхронизации'):t('Игра выбрана для Apple TV'));
        break;
      case 'sync':
        await post('/api/sync');
        toast(t('Запущена общая проверка и синхронизация'));
        if(tab!=='saves') showView('sync');
        setTimeout(refresh,1000);break;
      case 'rules': rules(g);break;
      case 'retry-saves': return loadSaves(g,true);
      case 'versions': versions(g,cache.slots[n]);break;
      case 'all-versions': versions(g);break;
      case 'selected-versions': versions(g,context.slot);break;
      case 'compare': compare(g,cache.slots[n]);break;
      case 'compare-rev': compare(g,context.items[n].slot);break;
      case 'choose-nas':
      case 'choose-tv': confirmVersion(g,context.slot,action.slice(7));break;
      case 'restore': confirmVersion(g,context.items[n].slot,null,context.items[n].version);break;
      case 'cancel-resolution':
        if(context.intent.version)versions(g,context.slot);else compare(g,context.slot);
        break;
      case 'apply-version':
        if(g.selected!==context.selected)throw Error(t('Выбор игры изменился. Открой сравнение заново.'));
        await post(context.intent.version?'/api/saves/restore':'/api/saves/resolve',context.intent);
        dialog.close();toast(t('Сохранение обновлено'));
        await Promise.all([loadSaves(g,true),refresh()]);break;
    }
  }

  async function run(action,el) {
    const g=current();
    if(busy||!g||selectedView!=='game'||(dialog.open && g.path!==context.path))return;
    busy=true;
    const owner=dialog.open?dialog:view;
    owner.setAttribute('aria-busy','true');
    try { await act(action,el,g); }
    catch(error) {
      const box=dialog.querySelector('[role=alert]');
      if(dialog.open && box){
        box.textContent=msg(error.message);
        box.hidden=false;
        box.scrollIntoView({block:'nearest'});
      }
      else toast(msg(error.message));
      if(action==='apply-version')loadSaves(g,true);
    } finally {busy=false;owner.removeAttribute('aria-busy')}
  }
  for(const root of [view,dialog])root.addEventListener('click',e=>{
    const button=e.target.closest('[data-gd]');
    if(button) run(button.dataset.gd,button);
  });
  view.addEventListener('keydown',e=>{
    if(e.key==='Escape' && !$('gd-placement').hidden){
      e.preventDefault();closePlacement(true);return;
    }
    if(!e.target.matches('[role=tab]')||!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;
    e.preventDefault();
    const keys=Object.keys(tabs);
    const n=e.key==='Home'?0:e.key==='End'?keys.length-1:keys.indexOf(tab)+(e.key==='ArrowRight'?1:-1);
    go(keys[(n+keys.length)%keys.length]);
  });
  dialog.addEventListener('submit',e=>{ e.preventDefault();run('apply-edit',e.target); });
  dialog.addEventListener('change',e=>{ if(e.target.id==='gd-png')run('save-png',e.target); });
  dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault()});
  return {open,render};
})();
