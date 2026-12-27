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

  const tabs = {overview:'Обзор', saves:'Сохранения', files:'Файлы', artwork:'Оформление', settings:'Настройки игры', history:'История'};
  const saveStatuses = {synced:'Совпадает', local:'На NAS', conflict:'Сравнить', remote:'На Apple TV', blocked:'Приостановлено', error:'Ошибка'};
  const E = escapeHTML;
  const icon = (name, width=19) => window.rlIcon(name, width);
  const basename = path => path.split('/').pop();
  const current = () => state?.games.find(g => g.path === detailPath);
  const banner = g => '/api/art/hero?'+new URLSearchParams({path:g.path,v:g.art_version||''});
  const fmt = t => {
    const value = new Date(typeof t === 'number' && t < 1e11 ? t*1000 : t);
    return !t || isNaN(value) ? '—' : value.toLocaleString('ru-RU', {day:'2-digit', month:'2-digit', year:'numeric', hour:'2-digit', minute:'2-digit'});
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
  let tab = 'overview', back = 'library', scroll = 0, signature = '';
  let cache, loading, loadId = 0;
  let context = {}, busy = false;

  function open(path, next='overview') {
    if (!state?.games.some(g => g.path === path)) return toast('Игра не найдена в библиотеке');
    if (selectedView !== 'game') {
      back = selectedView || 'library';
      scroll = window.scrollY;
    }
    cache = loading = null;
    loadId++;
    detailPath = path;
    tab = Object.hasOwn(tabs,next) ? next : 'overview';
    signature = '';
    showView('game');
    window.scrollTo(0,0);
  }

  function go(next) {
    tab = next;
    render();
    view.querySelector('[aria-selected=true]')?.focus({preventScroll:true});
  }

  function hero(g) {
    const m = g.metadata || {}, favorite = window.rlFavorite(g.path);
    const description = m.description?.text || '';
    const status = metadataStates[m.state] || 'Описание пока не добавлено';
    const wiki = publicSource(m.description?.url);
    const credit = wiki && description ? `<a href="${E(wiki)}" target="_blank" rel="noopener noreferrer">Wikipedia · CC BY-SA 4.0 · фрагмент</a>` : '';
    const facts = [m.year,m.genre,m.players ? m.players+' чел.' : null].filter(Boolean).map(E);
    const heroArt = g.banner ? `<img data-rl-scene alt="" src="${E(banner(g))}">` : '';
    const previous = {library:'Библиотека',home:'Главная',favorites:'Избранное',sync:'Синхронизация'}[back] || 'Назад';
    return `<div class="gd-bkg"><img data-rl-scene alt="" src="${E(window.rlBackdrop(g))}">${heroArt}</div>
      <div class="gd-crumb">${button('back','arrow-left',previous,'gd-link')}${icon('chevron-right',15)}
        ${E(g.system)}${icon('chevron-right',15)}<span>${E(g.label)}</span></div>
      <div class="gd-hero">
        <button type="button" class="gd-art" data-gd="artwork" aria-label="Посмотреть оформление">${window.rlArt(g)}</button>
        <div class="gd-title"><h1 title="${E(g.label)}">${E(g.label)}</h1>
          <div class="gd-meta"><b>${E(g.system)}</b>${facts.map(f=>'<i></i>'+f).join('')}</div>
          <div class="gd-desc"><p>${E(description || status)}</p>
          ${link('about', description ? 'Описание и источники' : 'Сведения об игре')}${credit}</div>
          <div class="gd-actions">${button('edit','pencil','Редактировать','gd-gold')}
          ${round('favorite','heart',favorite?'Убрать из избранного':'В избранное','aria-pressed="'+favorite+'"')}
          ${round('more','ellipsis','Действия с игрой')}</div>
        </div>
      </div>
      <div class="gd-tabs" role="tablist" aria-label="Карточка игры">${Object.entries(tabs).map(([k,label]) =>
        `<button id="gd-tab-${k}" role="tab" type="button" aria-selected="${tab===k}" aria-controls="gd-pane" tabindex="${tab===k?0:-1}" data-gd="${k}">${label}${k==='saves' && g.save_count ? '<b>'+E(g.save_count)+'</b>' : ''}${k==='saves' && (g.save_conflicts||g.save_warning)?icon('circle-alert',16):''}</button>`
      ).join('')}</div>`;
  }

  function core(g) {
    const name = g.core_name;
    return name && name!=='DETECT' ? (name.match(/\(([^()]*)\)$/)?.[1] || name) : 'Не указано';
  }
  function gameStatus(g) {
    if (!g.selected) return 'Игра не выбрана';
    if (g.missing_files?.length) return 'Нет комплекта на NAS';
    if (!state.online) return 'Ждём подключения';
    const s = gameState(g), plist = state.files[playlistPath(g)]?.state;
    if (s !== 'present') return states[s] || 'Не проверено';
    if (plist === 'conflict') return 'Плейлист отличается';
    if (plist !== 'present') return 'Ожидает плейлист';
    return 'Игра на Apple TV';
  }
  const toggle = g => `<button type="button" data-gd="select" role="switch" aria-label="На Apple TV" aria-checked="${Boolean(g.selected)}" class="gd-switch"></button>`;
  function device(g) {
    const present = g.selected && state.online && gameState(g)==='present' && state.files[playlistPath(g)]?.state==='present';
    const count = g.save_conflicts ? 'Конфликты · '+g.save_conflicts : g.save_count ? fileCount(g.save_count) : 'Подробнее';
    return `<div class="gd-box gd-device">
      <div class="gd-between"><h3>${icon('tv-minimal',23)}Apple TV</h3>${toggle(g)}</div>
      <div class="gd-between"><span class="gd-inline ${present?'gd-ok':''}">${icon(present?'circle-check':'clock-3',16)}${E(gameStatus(g))}</span>
        <small>${E(date(state.checked))}</small></div>
      <button type="button" class="gd-gamefile" data-gd="files">${icon('file-check-2',22)}
        <span>${E(basename(g.path))}<small>${E(g.system)} · ${E(core(g))}</small></span></button>
      <button type="button" data-gd="saves" class="gd-inline gd-save-link">${icon('save')}Сохранения<span>${E(count)}</span>${icon('chevron-right',16)}</button>
      ${g.selected ? button('sync','refresh-cw','Синхронизировать','gd-tint') : button('select','monitor-up',g.save_count && settings().push_saves!==false?'На Apple TV с сохранениями':'Добавить на Apple TV','gd-tint')}
    </div>`;
  }
  function media(g) {
    const art = g.artwork || [];
    return [g.cover || art[0],art[2],art[1]].map((path,k) => ({
      label:['Обложка','Заставка','Игровой процесс'][k],
      path,
      src:path ? '/cover/'+encodeURIComponent(path)+'?v='+encodeURIComponent(g.art_version||'') : ''
    }));
  }
  function imageBox(img,n) {
    return `<figure><button class="gd-image" type="button" data-gd="zoom" data-n="${n}" aria-label="Увеличить · ${img.label}" ${img.src?'':'disabled'}>
      ${img.src?`<img alt="${img.label}" src="${E(img.src)}"><span>${icon('expand',17)}</span>`:icon('image',31)+'Нет изображения'}
    </button><figcaption>${img.label}</figcaption></figure>`;
  }
  function overview(g) {
    const m = g.metadata || {};
    const warning = g.compatibility==='unsupported'||g.requires_ecwolf ? g.compatibility_reason : null;
    return `<div class="gd-overview">
      <div><h2>Скриншоты</h2><div class="gd-shots">${media(g).slice(1).map((img,n)=>imageBox(img,n+1)).join('')}</div></div>
      <div><h2>Об игре</h2>${fact('Платформа',g.system)}${fact('Год выпуска',m.year)}${fact('Разработчик',m.developer)}
      ${fact('Издатель',m.publisher)}${fact('Язык',m.language)}${fact(m.players?'Игроки':'Жанр',m.players||m.genre)}</div>
      ${device(g)}
    </div>${warning?note(warning,true):''}${g.save_warning ? note(g.save_warning,true) : ''}`;
  }
  const thumb = img => img.src ? `<img alt="" src="${E(img.src)}">` : icon('image',30);
  function artwork(g) {
    const preview = g.banner ? `<button type="button" class="gd-landscape" data-gd="zoom-banner" aria-label="Увеличить фон карточки"><img src="${E(banner(g))}" alt="">${icon('expand',18)}</button>` : '';
    return headline('Оформление',link('about','Источники')+button('upload','upload','Загрузить обложку PNG','gd-gold'),
      'Тема RetroArch меняет оформление только на Apple TV. Здесь показана карточка Retro Library.')+
      `<div class="gd-media">${media(g).map(imageBox).join('')}
        <figure><button type="button" class="gd-image gd-example" data-gd="zoom-card" aria-label="Увеличить карточку Retro Library">${window.rlArt(g)}</button>
          <figcaption>В Retro Library</figcaption></figure></div>
        <div class="gd-box gd-wallpaper">${preview}
          <div><h3>Фон карточки</h3><p>${g.banner?'Выбрано изображение для этой игры.':'Используется фон платформы.'}
            Для карточки и главной страницы подойдёт широкое изображение PNG до 10 МБ.</p></div>
          ${button('pick-banner','image',g.banner?'Заменить фон PNG':'Загрузить фон PNG','gd-tint')}
        </div>
        <div class="gd-footer">${note('Ручную обложку сохраняем при повторном поиске. Формат PNG, до 10 МБ.')}${link('themes','Темы RetroArch')}</div>`;
  }
  function files(g) {
    const list = [[g.path,'Файл игры'],...(g.dependencies||[]).map(p=>[p,'Зависимость']),[playlistPath(g),'Плейлист']];
    for (const art of media(g)) if(art.path) list.push([art.path,art.label]);
    const inventory = new Map((state.inventory||[]).map(f=>[f.path,f]));
    const lines = list.map(([path,label]) => {
      const bad = g.missing_files?.includes(path);
      const item = !g.selected ? {state:'disabled'} : bad ? {state:'blocked'} : state.files[path] || {state:'unknown'};
      return `<tr><td><span class="gd-inline">${icon('file',17)}<span title="${E(path)}">${E(basename(path))}</span></span></td>
        <td>${label}</td><td>${bytes(inventory.get(path)?.size)}</td><td>${fileStatus(item)}</td></tr>`;
    }).join('');
    return headline('Файлы игры',button('bios','folder-open','BIOS и файлы')+'<span data-gd-verify></span>',
      'Глубокая проверка сравнивает содержимое файлов без записи на Apple TV.')+
      `<div class="gd-pair"><div><div class="gd-box gd-table"><table><thead><tr><th>Файл</th><th>Тип</th><th>Размер</th><th>Apple TV</th></tr></thead><tbody>${lines}</tbody></table>
      <div data-gd-report></div></div></div>
      <div class="gd-box gd-pad"><h3>${icon('gamepad-2',23)}Запуск в RetroArch</h3>
        <div data-gd-readiness></div>${link('settings','Настройки игры')}</div></div>`;
  }
  function gameSettings(g) {
    const push = settings().push_saves!==false;
    return headline('Настройки игры',button('edit','pencil','Редактировать'), 'Выбор игры изменяется сразу. Общие правила синхронизации задаются в настройках.')+
      `<div class="gd-pair"><div class="gd-box gd-pad">
        <h3>${icon('tv-minimal')}Синхронизация с Apple TV</h3>
        <div class="gd-pref"><div><b>Добавить в плейлист ${E(g.system)}</b><p>Восстанавливать недостающие файлы при подключении.</p></div>${toggle(g)}</div>
        <div class="gd-pref"><div><b>Сохранения вместе с игрой</b><p>${push?'Передача включена для совместимых файлов.':'Передача сохранений на Apple TV отключена.'}</p></div>${link('saves',fileCount(g.save_count||0))}</div>
        <div class="gd-pref"><div><b>Автоматический перенос</b><p>Настройки сохранений, проверок и подключения.</p></div>${link('preferences','Настроить')}</div>
        ${note('При снятии выбора игра исчезнет из плейлиста. Её файлы и сохранения останутся на обоих устройствах.')}
      </div>
      <div class="gd-box gd-pad"><h3>${icon('file')}Файл на NAS</h3><p class="gd-path">${E(g.path)}</p>
        ${fact('Система',g.system)}${fact('Ядро в плейлисте',core(g))}${fact('Язык',g.metadata?.language)}${link('files','Файлы и совместимость')}</div></div>`;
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
      if (!r.ok || !Array.isArray(data.slots)) throw Error(data.error||'Не удалось получить список сохранений.');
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
    if (s.kind !== 'state') return 'В игре';
    const match = s.path.match(/\.state(\d*)$/i);
    if (match) return 'Слот '+(match[1]||0);
    return /\.auto$/i.test(s.path) ? 'Автослот' : 'Состояние';
  }
  function version(v) {
    return v ? `<span>${fmt(v.time)}<small>${bytes(v.size)}</small></span>` : '<span class="gd-dim">—</span>';
  }
  function statusLabel(s) {
    return saveStatuses[s.status] || 'Не проверено';
  }
  function slotTable(kind, slots, g) {
    const isState = kind==='state';
    const title = isState ? 'Состояния RetroArch' : 'Внутриигровые сохранения';
    const name = isState ? 'layers':'memory-stick';
    const set = slots.filter(s=>s.kind===kind);
    if (!set.length) {
      return `<div class="gd-box gd-empty">${icon(name,22)}<div><b>${title}</b><p>${isState?'Пока нет сохранённых состояний.':'Отдельных файлов сохранения (.srm или .sav) пока нет.'}</p></div></div>`;
    }
    const rows = set.map(s => {
      const conflict = s.status==='conflict' && g.selected;
      const text = !g.selected && s.status==='conflict' ? 'Конфликт' : statusLabel(s);
      const n = slots.indexOf(s);
      const badge = conflict ? button('compare','arrow-right-left',text,'gd-tint',`data-n="${n}"`) :
        `<span class="gd-inline ${s.status==='synced'?'gd-ok':s.status==='error'||s.status==='blocked'?'gd-warn':''}">
          ${icon(s.status==='synced'?'circle-check':s.status==='local'?'hard-drive':s.status==='remote'?'tv-minimal':'circle-alert',16)}${text}</span>`;
      return `<tr><td><div class="gd-slot"><span class="gd-num">${icon('save',20)}</span>
        <div><b>${E(slotTitle(s))}</b><small title="${E(s.path)}">${E(basename(s.path))}</small></div></div></td>
        <td>${version(s.local)}</td><td>${version(s.remote)}</td>
        <td>${badge}</td><td>${round('versions','history','Версии · '+basename(s.path),'data-n="'+n+'"')}</td></tr>
        ${s.message?`<tr><td colspan="5" class="gd-warn">${E(s.message)}</td></tr>`:''}`;
    }).join('');
    return `<div class="gd-box gd-table gd-saves"><div class="gd-table-title"><h3>${icon(name)}${title}</h3>
      <span>${fileCount(set.length)}</span>${isState?'<small>'+E(core(g))+'</small>':''}</div>
      <table><thead><tr><th>Файл</th><th>NAS</th><th>Apple TV</th><th>Состояние</th><th aria-label="История"></th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }
  function saves(g) {
    const slots = cache?.slots || [];
    const conflict = slots.filter(s=>s.status==='conflict');
    const good = slots.length && slots.every(s=>s.status==='synced');
    const heading = headline('Сохранения игры',
      (slots.length ? button('all-versions','history','История версий') : '')+
      (g.selected ? button('sync','refresh-cw','Синхронизировать','gd-gold') : button('select','monitor-up','Добавить игру на Apple TV','gd-gold')));
    if(!cache) return heading+note('Читаем список сохранений…');
    if(cache.error) return heading+note(cache.error,true)+button('retry-saves','refresh-cw','Повторить');
    const info = conflict.length ? 'Требуют выбора · '+conflict.length : good ? 'Копии совпадают' : slots.length ? 'Сохранения · '+slots.length : 'Пока нет сохранений';
    const warning = cache.warning || g.save_warning;
    const rules = settings();
    const autoInfo = (rules.push_saves===false?'Перенос сохранений на приставку отключён.':'С игрой на Apple TV отправятся недостающие совместимые сохранения.')+' '+
      (rules.pull_saves===false?'Получение прогресса отключено.':'После выхода из игры оставь RetroArch открытым, чтобы получить прогресс на NAS.');
    const art = media(g)[2];
    return heading+
      `<div class="gd-pair"><div class="gd-slots">
        ${!g.selected?note('Игра не выбрана для Apple TV. Синхронизация приостановлена, на экране данные последней проверки.'):
          !state.online?note('Apple TV недоступна. Показаны результаты последней проверки.'):''}
        ${warning?note(warning,true):''}
        ${slotTable('state',slots,g)}${slotTable('save',slots,g)}
        ${cache.checked?'<p>Последняя сверка · '+fmt(cache.checked)+'</p>':''}</div>
        <div class="gd-box gd-rules"><div class="gd-banner">${art.src?thumb(art):''}
        <span class="gd-inline ${good?'gd-ok':''}">${icon(good?'circle-check':'save',17)}${info}</span></div>
        <div class="gd-pad"><h3>${icon('monitor-up')}Вместе с игрой</h3><p>${autoInfo}</p>
          ${link('rules','Совместимость сохранений')}${link('preferences','Настройки синхронизации')}</div></div></div>`;
  }
  function history(g) {
    const keys = [g.path,basename(g.path),g.label,...(cache?.slots || []).map(s=>basename(s.path))];
    const items = (state.events||[]).filter(e=>e.path===g.path || (!e.path && keys.some(k=>k && e.message?.includes(k))));
    const content = items.length ? items.map(e=>`<div class="gd-event">${icon('history',18)}<time>${fmt(e.time)}</time><span>${E(e.message)}</span></div>`).join('') :
      '<p>В текущем журнале нет событий, связанных с этой игрой.</p>';
    return headline('История игры',button('activity','history','Весь журнал'),'События этой игры из журнала текущего запуска.')+
      `<div class="gd-pair"><div class="gd-box gd-pad">${content}</div>
       <div class="gd-box gd-pad"><h3>${icon('tv-minimal')}Apple TV</h3>${fact('Игра',gameStatus(g))}
       ${fact('Сохранения',fileCount(g.save_count||0))}${fact('Последняя проверка',fmt(state.checked))}${link('saves','История сохранений')}</div></div>`;
  }

  function showDialog(title, subtitle, html, ctx={}) {
    context = {...ctx,path:detailPath};
    dialog.innerHTML = `<div class="gd-between"><small>${E(subtitle)}</small>${round('close','x','Закрыть')}</div>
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
      list += `<h3>${E(slotTitle(s))} · ${E(basename(s.path))}</h3>`;
      for(const [v,label] of [[s.local,'NAS'],[s.remote,'Apple TV']]) {
        if (v) list += `<div class="gd-rev">${icon(label==='NAS'?'hard-drive':'tv-minimal')}<b>${label}</b>${version(v)}<small>Последняя сверка</small></div>`;
      }
      if(s.missing_after_conflict && g.selected && s.local) {
        const n = items.push({slot:s,version:s.local})-1;
        list+=button('restore','monitor-up','Отправить текущую копию NAS','gd-tint','data-n="'+n+'"');
      }
      if(!versions.length) list+='<p>Предыдущих версий нет.</p>';
      for(const v of versions) {
        const name = {nas:'NAS',tv:'Apple TV',capture:'Архив'}[v.source] || 'Копия';
        const n = items.push({slot:s,version:v})-1;
        const act = v.sha256===s.local?.sha256 ? 'На NAS' :
          s.status==='conflict' && g.selected ? button('compare-rev','','Сравнить','gd-link',`data-n="${n}"`) :
          s.local && (s.missing_after_conflict || !['blocked','error'].includes(s.status)) ?
            button('restore','','Вернуть','gd-link',`data-n="${n}"`) : '';
        list+=`<div class="gd-rev">${icon('history')}<b>${name}</b>${version(v)}<span>${act}</span></div>`;
      }
    }
    showDialog('История версий',g.label,list,{items});
  }
  function compare(g,s) {
    const choice = (key,title,name,v) => `<div class="gd-box gd-pad">
        <h3>${icon(name,23)}${title}</h3>${version(v)}
        <small>SHA-256 · ${E(v?.sha256?.slice(0,12))}…</small>
        ${button('choose-'+key,'','Выбрать '+title,'gd-tint',s.local?.sha256&&s.remote?.sha256?'':'disabled')}</div>`;
    showDialog('Какая версия нужна на обоих устройствах?',g.label+' / '+slotTitle(s),
      `<p>${E(s.path)}</p><p>Содержимое файлов различается. По дате нельзя точно определить, где больше прогресса.</p>
       <div class="gd-choices">${choice('nas','NAS','hard-drive',s.local)}${choice('tv','Apple TV','tv-minimal',s.remote)}</div>
       ${note('Пока ты не выберешь версию, этот слот не будет заменён. Обе копии останутся в истории.')}
       <div class="gd-footer">${link('selected-versions','История версий')}${button('close','','Решить позже')}</div>`,{slot:s});
  }
  function confirmVersion(g, s, choice, v) {
    const replace = v ? (g.selected?'на NAS и на Apple TV':'на NAS') : choice==='nas'?'на Apple TV':'на NAS';
    const target = v || (choice==='nas'?s.local:s.remote);
    const intent = {path:g.path,slot:s.path,local:s.local.sha256,remote:s.remote?.sha256||null};
    if(v) Object.assign(intent,{version:v.sha256,selected:g.selected});
    else intent.choice=choice;
    showDialog('Заменить файл '+replace+'?',g.label+' / '+slotTitle(s),
      `<p>${E(s.path)}</p>
       <div class="gd-rev">${icon('save')}<b>${v?'Из истории':choice==='nas'?'С NAS':'С Apple TV'}</b>${version(target)}</div>
       ${note('Заверши игру перед заменой. Другие слоты и настройки не изменятся. Копии останутся в истории.',true)}
       <div class="gd-footer">${button('cancel-resolution','arrow-left','Назад')}${button('apply-version','check','Подтвердить замену','gd-gold')}</div>`,
      {slot:s,intent,selected:g.selected});
  }


  function sources(m) {
    const urls = [...new Set([m.description?.url,...(m.sources || []),...Object.values(m.artwork_sources||{})].map(publicSource).filter(Boolean))];
    if(!urls.length) return '';
    return `<div class="gd-sources"><b>Источники информации и изображений</b>
      ${urls.map(url=>`<a href="${E(url)}" target="_blank" rel="noopener noreferrer">${E(new URL(url).hostname)}${icon('external-link',15)}</a>`).join('')}
      ${publicSource(m.description?.url)?'<small>Wikipedia · CC BY-SA 4.0 · описание может быть сокращено.</small>':''}</div>`;
  }
  function about(g) {
    const m = g.metadata || {};
    const fields = {year:'год',genre:'жанр',developer:'разработчик',publisher:'издатель'};
    const missing = (m.missing_fields||Object.keys(fields).filter(k=>!m[k])).map(k=>fields[k]||k);
    const match = {crc32:'совпадение CRC32',title:'по названию',manual:'выбрано вручную',verified:'проверенная запись',wikidata:'по названию и платформе'};
    const text = [m.manual?'Ручные правки':metadataStates[m.state],match[m.match]].filter(Boolean).join(' · ');
    const message = [m.error, missing.length?'Не найдены '+missing.join(', '):'',m.warnings?.length?'Часть источников временно недоступна':'',m.next_retry?'Следующий поиск '+fmt(m.next_retry):''].filter(Boolean).join('. ');
    showDialog(g.label,'Сведения об игре',`<p>${E(m.description?.text||'Описание не найдено.')}</p>
      ${fact('В каталоге',m.title)}${fact('Система',g.system)}${fact('Поиск',text)}
      ${sources(m)}${message?note(message):''}<div class="gd-footer">${button('edit','pencil','Редактировать','gd-gold')}</div>`);
  }
  function edit(g) {
    const m=g.metadata||{};
    const field = (key,title,value) => `<label>${title}<input name="${key}" value="${E(value)}" maxlength="240" ${key==='label'?'required':key==='year'?'inputmode="numeric" pattern="[0-9]{4}"':''}></label>`;
    const searchBusy = ['queued','processing'].includes(m.state);
    const choices = !m.candidates?.length ? '' : `<label>Похожие игры<select id="gd-candidate">${m.candidates.map(c=>
      `<option value="${E(c.title)}">${E(c.title)}${c.year?' · '+E(c.year):''}</option>`).join('')}</select></label>
      ${button('match','check','Использовать совпадение','gd-tint')}`;
    showDialog('Редактировать игру',g.system+' / '+basename(g.path),
      `<div class="gd-editor"><div><div class="gd-cover">${thumb(media(g)[0])}</div>
        <input hidden type="file" id="gd-png" accept=".png,image/png">
        ${button('pick-png','image','Загрузить обложку')}
        <small id="gd-png-status" role="status">Обложка обновится сразу после загрузки PNG.</small>${sources(m)}</div>
       <div><form id="gd-edit">
         ${field('label','Название в библиотеке и плейлисте',g.label)}
         <div class="gd-fields">${field('year','Год',m.year)}${field('genre','Жанр',m.genre)}${field('language','Язык',m.language)}
           ${field('developer','Разработчик',m.developer)}${field('publisher','Издатель',m.publisher)}</div>
         <label>Описание<textarea name="description" rows="3" maxlength="6000">${E(m.description?.text||'')}</textarea></label>
       </form>
       <div class="gd-search">${choices}
         ${button('lookup','refresh-cw',searchBusy?'Поиск в очереди':'Повторить поиск информации','gd-link',searchBusy?'disabled':'')}
         <p>${E(m.error || metadataStates[m.state] || '')} Поиск заменяет описание и сведения из каталога. Ручная обложка сохранится.</p>
       </div></div></div>
       <div class="gd-footer">${button('close','','Отмена')}<button class="gd-btn gd-gold" form="gd-edit" type="submit">${icon('check')}Сохранить</button></div>`);
  }
  function transfer(g) {
    const blocked = g.missing_files?.length;
    const auto = settings().auto!==false;
    const text = blocked ? 'Сначала добавь недостающие файлы на NAS.' :
      !state.online ? 'Открой RetroArch на приставке и оставь его в главном меню.' :
      auto ? 'При открытом RetroArch передача начнётся автоматически.' : 'Автоматическая проверка выключена. Запусти синхронизацию вручную.';
    const saved = settings().push_saves===false ? 'Отключено в настройках' : g.save_warning || (g.save_count ? fileCount(g.save_count)+' на NAS' : 'Нет сохранений на NAS');
    showDialog('Игра выбрана для Apple TV',g.label,
      `<p>${text}</p>${fact('Игра и обложки',fileCount(1+(g.dependencies?.length||0)+media(g).filter(a=>a.path).length))}
        ${fact('Сохранения',saved)}${fact('Плейлист',g.system)}
        ${note('Уже переданные файлы проверяются повторно. При конфликте сохранений выбери нужную версию вручную.')}
        <div class="gd-footer">${link('saves','Сохранения')}${button('queue','list-checks','Открыть очередь','gd-gold')}</div>`);
  }
  function rules(g) {
    showDialog('Как подбираются сохранения',g.label,
      `<p>Оригинал, перевод и мод считаются разными версиями игры. Состояние RetroArch требует совместимого ядра.</p>
        ${fact('Платформа',g.system)}${fact('Файл',basename(g.path))}${fact('Ядро',core(g))}
        ${note('Если путь совпадает у нескольких игр или совместимость не подтверждена, автоматический перенос спорного файла приостанавливается.',true)}
        <div class="gd-footer">${link('preferences','Настройки')}${button('close','check','Понятно','gd-gold')}</div>`);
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
    const html = hero(g)+`<div id="gd-pane" role="tabpanel" aria-labelledby="gd-tab-${tab}">${pages[tab](g)}</div>`;
    if(html===signature) return;
    signature=html;
    const focused = view.contains(document.activeElement) && document.activeElement;
    const key = focused?.dataset?.gd;
    const x = view.querySelector('.gd-tabs')?.scrollLeft || 0;
    const nodes = Object.keys(sticky).map($);
    view.dataset.tab=tab;
    view.innerHTML = html;
    for(const node of nodes) {
      const holder = view.querySelector('[data-gd-'+sticky[node.id]+']') || $('game-check');
      if(node.parentNode!==holder) holder.append(node);
    }
    if(tab==='files') {
      $('verify-game').className='gd-btn gd-gold';
      renderReadiness(g);
    }
    const bar = view.querySelector('.gd-tabs');
    bar.scrollLeft = x;
    const selected = bar.querySelector('[aria-selected=true]');
    if(selected.offsetLeft < bar.scrollLeft || selected.offsetLeft+selected.offsetWidth>bar.scrollLeft+bar.clientWidth)
      bar.scrollLeft = selected.offsetLeft-16;
    if(key) [...view.querySelectorAll('[data-gd]')].find(el=>el.dataset.gd===key && el.dataset.n===focused.dataset.n)?.focus({preventScroll:true});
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
        showDialog('В Retro Library',g.label,`<img class="gd-zoom" alt="" src="${E(window.rlCardURL(g))}">`);break;
      case 'zoom-banner':
        showDialog('Фон карточки',g.label,`<img class="gd-zoom" alt="" src="${E(banner(g))}">`);break;
      case 'pick-banner': {
        const input=document.createElement('input');
        input.type='file';
        input.accept='.png,image/png';
        input.onchange=()=>{
          if(current()?.path===g.path && input.files.length)run('save-banner',input);
        };
        input.click();
        break;
      }
      case 'save-banner':
        await upload(el.files[0],{kind:'banner',system:g.system,label:g.label});
        toast('Фон карточки обновлён');
        await refresh();break;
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
          $('gd-png-status').textContent='Новая обложка добавлена.';
        }
        break;
      }
      case 'more':
        showDialog('Действия с игрой',g.label,
          `<div class="gd-list">${button('about','book-open','Описание и источники')}
          ${button('artwork','images','Оформление игры')}${button('files','file','Файлы и проверка')}
          ${button('saves','save','Сохранения')}${button('settings','settings','Настройки игры')}</div>`);
        break;
      case 'zoom': {
        const image=media(g)[n];
        if(image.src)showDialog(image.label,g.label,`<img class="gd-zoom" alt="${image.label}" src="${E(image.src)}">`);
        break;
      }
      case 'about': about(g);break;
      case 'edit': edit(g);break;
      case 'apply-edit': {
        const fields=Object.fromEntries(new FormData($('gd-edit')));
        await post('/api/game/edit',{path:g.path,...fields});
        dialog.close();toast('Карточка обновлена');await refresh();break;
      }
      case 'match':
      case 'lookup':
        if(!confirm('Запустить поиск заново? Несохранённые изменения формы будут потеряны.'))return;
        await post('/api/metadata',{path:g.path,chosen:action==='match'?$('gd-candidate').value:undefined});
        dialog.close();toast('Поиск информации запущен');await refresh();break;
      case 'select':
        if(!g.selected && !allowSelection([g.path]))return;
        if(g.selected && !confirm('Убрать игру из плейлиста Apple TV? Файлы и сохранения останутся на NAS и на приставке.'))return;
        await post('/api/selection',{paths:[g.path],selected:!g.selected});
        await refresh();
        if(detailPath===g.path && selectedView==='game' && current()?.selected)transfer(current());
        else toast(g.selected?'Игра исключена из синхронизации':'Игра выбрана для Apple TV');
        break;
      case 'sync':
        await post('/api/sync');
        toast('Запущена общая проверка и синхронизация');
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
        if(g.selected!==context.selected)throw Error('Выбор игры изменился. Открой сравнение заново.');
        await post(context.intent.version?'/api/saves/restore':'/api/saves/resolve',context.intent);
        dialog.close();toast('Сохранение обновлено');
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
        box.textContent=error.message;
        box.hidden=false;
        box.scrollIntoView({block:'nearest'});
      }
      else toast(error.message);
      if(action==='apply-version')loadSaves(g,true);
    } finally {busy=false;owner.removeAttribute('aria-busy')}
  }
  for(const root of [view,dialog])root.addEventListener('click',e=>{
    const button=e.target.closest('[data-gd]');
    if(button) run(button.dataset.gd,button);
  });
  view.addEventListener('keydown',e=>{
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
