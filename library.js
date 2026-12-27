'use strict';
// Shared with game2.js and verification.js.
let detailPath=null;
const metadataStates={queued:'В очереди оформления',processing:'Ищем информацию…',ready:'Оформлено',partial:'Сведения неполные',needs_review:'Уточните игру',not_found:'Совпадение не найдено',error:'Поиск недоступен'};
function publicSource(url){
  try {
    const u=new URL(url);
    const allowed=['github.com','raw.githubusercontent.com','ru.wikipedia.org','en.wikipedia.org','www.wikidata.org',
      'www.mobygames.com','www.thegameisafootarcade.com'];
    return u.protocol==='https:'&&!u.username&&!u.password&&!u.port&&allowed.includes(u.hostname)?u.href:null;
  } catch {return null}
}

// The header is shared by the library and management screens. Keep lookup
// helpers public so the game detail page uses the same favorites and artwork.
const libraryUI = (() => {
  const batchSize = 24, prefetchDistance = 320;
  let shelfGames = [], renderLimit = batchSize, pendingFrame = 0;
  const t = (key, vars) => window.RL.t(key, vars);
  const tr = (key, vars) => escapeHTML(t(key, vars));
  const meta = g => window.RL.metadata(g) || {};
  function languageName(value) {
    if(!value) return '';
    if (window.RL.lang === 'ru') return value;
    // Keep language codes and punctuation in mixed tags such as "Русский / EN".
    return String(value).replace(/[А-Яа-яЁё]+(?: [А-Яа-яЁё]+)*/g, name => {
      const key = name[0].toUpperCase()+name.slice(1).toLowerCase();
      const translated = t(key);
      return translated===key ? name : translated;
    });
  }
  const libraryViews = ['home', 'library', 'favorites'];
  const management = () => [
    ['sync','refresh-cw',t('Синхронизация')], ['bios','folder-check',t('BIOS и файлы')],
    ['profiles','sliders-horizontal',t('Конфигурации')], ['themes','palette',t('Темы RetroArch')],
    ['backup','archive',t('Резервные копии')], ['activity','history',t('Журнал')], ['settings','settings',t('Настройки')]
  ];
  const blankFilters = () => ({genre:'', language:'', location:'', saves:''});
  const htmlCache = new WeakMap();
  const icon = (name,size=20) => window.rlIcon(name,size);
  const esc = escapeHTML;
  let filters = blankFilters(), sort = 'added', layout = 'grid', focusedPath = '', heroIndex = 0;
  let busy = false, remembered = false, previousView = null, mounted = false;
  const selection = new Set();
  let bulk = false;
  const favoritesPending = new Set();

  function setHTML(el, value) {
    // Preserve focus, decoded art and scroll position across background scans.
    if (htmlCache.get(el) === value) return;
    el.innerHTML = value;
    htmlCache.set(el, value);
  }

  const findGame = path => state?.games.find(g => g.path === path);
  const marked = path => Boolean(state?.favorites?.includes(path));
  async function toggleFavorite(path) {
    if (!findGame(path) || favoritesPending.has(path)) return;
    favoritesPending.add(path);
    try {
      await post('/api/favorite',{path, favorite:!marked(path)});
      await refresh();
    } catch (error) {
      toast(window.RL.msg(error.message));
    } finally {
      favoritesPending.delete(path);
    }
    return marked(path);
  }

  const imageURL = (path,g) => '/cover/' + encodeURIComponent(path) + '?v=' + encodeURIComponent(g.art_version || '');
  const cardURL = g => '/api/art/card?' + new URLSearchParams({
    path:g.path, v:g.art_version || ''
  });
  const backdrop = g => '/api/art/banner?' + new URLSearchParams({system:g.system,v:state?.web_art_version || ''});
  function art(g, flat=false, priority=false) {
    const path = g.cover || g.artwork?.[0];
    const url = path && imageURL(path,g);
    // The built-in media templates also handle games without a box scan.
    const source = flat ? url : cardURL(g);
    // A cover is a fallback, never a second layer behind a transparent cartridge.
    const picture = source ? `<img data-rl-media loading="lazy" decoding="async" ${priority?'fetchpriority="high"':''} src="${esc(source)}"
        ${!flat && url ? `data-rl-fallback="${esc(url)}"` : ''} alt="">` : '';
    return `<span class="rl-art${picture ? '' : ' rl-missing'}">${picture}
      <span class="rl-placeholder">${platformIcon(g.system)}<b>${esc(g.label)}</b></span></span>`;
  }
  document.addEventListener('error', event => {
    const node = event.target;
    if (!(node instanceof HTMLImageElement)) return;
    if (node.dataset.rlFallback) {
      const fallback=node.dataset.rlFallback;
      delete node.dataset.rlFallback;
      node.src=fallback;
    } else if (node.parentElement?.classList.contains('rl-art')) {
      node.parentElement.classList.add('rl-missing');
    } else if (node.hasAttribute('data-rl-scene')) {
      node.hidden=true;
    }
  },true);
  document.addEventListener('load',async event=>{
    const node=event.target;
    if(!(node instanceof HTMLImageElement) || !node.matches('[data-rl-media],[data-rl-scene]'))return;
    const src=node.currentSrc;
    // Wait for the complete frame even if the browser paints PNGs incrementally.
    try { await node.decode?.(); } catch { /* A changed or detached image can cancel decoding. */ }
    if(node.currentSrc===src && node.complete && node.naturalWidth)node.classList.add('rl-loaded');
  },true);
  Object.assign(window,{
    rlFavorite:marked, rlToggleFavorite:toggleFavorite, isFavorite:g=>marked(g.path),
    toggleFavorite:g=>toggleFavorite(g.path), rlArt:art, rlBackdrop:backdrop, rlCardURL:cardURL, rlLanguage:languageName
  });

  function languagePicker() {
    const {lang,preference}=window.RL;
    const label=tr('Язык интерфейса');
    const names={ru:'Русский',en:'English',auto:tr('Как в браузере')};
    const option=key=>`<button type="button" role="menuitemradio" tabindex="-1"
      lang="${key==='auto'?lang:key}" data-rl-language="${key}" aria-checked="${preference===key}">
      ${names[key]}${icon('check',18)}</button>`;
    return `<div class="rl-language">
      <button type="button" id="rl-language" title="${label}" aria-label="${label} · ${names[lang]}"
        aria-haspopup="menu" aria-expanded="false" aria-controls="rl-languages">
        ${icon('globe',19)}<span>${lang.toUpperCase()}</span>${icon('chevron-down',14)}
      </button>
      <div id="rl-languages" role="menu" aria-label="${label}" hidden>
        <div class="rl-language-label" aria-hidden="true">${label}</div>
        ${option('ru')}${option('en')}<div role="separator"></div>${option('auto')}
      </div>
    </div>`;
  }
  function showLanguages(open) {
    const menu=$('rl-languages');
    if(menu.hidden===!open)return;
    menu.hidden=!open;
    $('rl-language').setAttribute('aria-expanded',String(open));
    if(open)menu.querySelector('[aria-checked=true]').focus({preventScroll:true});
  }
  function languageKeys(event) {
    if(!event.target.closest('.rl-language'))return;
    const key=event.key, menu=$('rl-languages');
    if(menu.hidden) {
      if(key==='ArrowDown'||key==='ArrowUp'){
        event.preventDefault();
        showLanguages(true);
      }
      return;
    }
    if(key==='Escape'||key==='Tab') {
      if(key==='Escape')event.preventDefault();
      showLanguages(false);
      $('rl-language').focus({preventScroll:true});
      return;
    }
    const items=[...menu.querySelectorAll('[data-rl-language]')];
    const i=items.indexOf(document.activeElement);
    const next={ArrowDown:(i+1)%items.length,ArrowUp:(i+items.length-1)%items.length,Home:0,End:items.length-1};
    if(Object.hasOwn(next,key)){
      event.preventDefault();
      items[next[key]].focus();
    }
  }

  let navLanguage;
  function refreshNavigation() {
    // Auto and a manual selection can have the same effective language.
    const languageKey=window.RL.lang+':'+window.RL.preference;
    if(navLanguage===languageKey && $('search'))return;
    const nav=$('rl-nav');
    const query=$('search')?.value || '';
    nav.innerHTML=`<div class="rl-wrap"><button type="button" class="rl-logo" data-rl-nav="home">
      <img src="/Hybrid.svg" alt="" width="42" height="42">Retro Library</button>
      <nav class="rl-links" aria-label="${tr('Разделы')}">
        <button data-rl-nav="home">${tr('Главная')}</button><button data-rl-nav="library">${tr('Библиотека')}</button>
        <button data-rl-nav="favorites">${tr('Избранное')}</button>
        <div class="rl-manage"><button id="rl-more" aria-expanded="false" aria-controls="rl-sections">${tr('Управление')} ${icon('chevron-down',16)}</button>
          <div id="rl-sections" hidden>${management().map(([view,name,label])=>
            `<button data-rl-nav="${view}">${icon(name)} ${esc(label)}</button>`).join('')}</div>
        </div>
      </nav>
      <div class="rl-tools">
        <label class="rl-search">${icon('search',19)}<input type="search" id="search" placeholder="${tr('Найти игру')}" aria-label="${tr('Найти игру')}"><kbd>Ctrl K</kbd></label>
        <button id="rl-tv" data-rl-nav="connection" aria-label="${tr('Подключение Apple TV')}">${icon('tv-minimal',19)}<span>Apple TV</span><i></i>${icon('chevron-down',14)}</button>
        ${languagePicker()}
        <button class="rl-settings" data-rl-nav="settings" title="${tr('Настройки')}" aria-label="${tr('Настройки')}">${icon('settings',23)}</button>
      </div></div>`;
    $('search').value=query;
    $('search').oninput=()=>{
      if(selectedView!=='library' && selectedView!=='favorites'){
        resetFilters(false);
        go('library');
      }else restart();
    };
    $('system-tabs').setAttribute('aria-label', t('Фильтр по платформе'));
    navLanguage=languageKey;
  }

  function setup() {
    if(mounted) return;
    mounted=true;
    const nav=$('rl-nav');
    // Keep progress updates independent of the carousel and decoded artwork.
    $('home-view').innerHTML='<section id="rl-home-sync" aria-labelledby="rl-sync-title" hidden></section><div id="rl-home-content"></div>';
    $('library-view').replaceChildren();

    $('library-view').innerHTML=`<div id="rl-shelf">
      <div class="rl-bar"><h1 id="collection-title"></h1><div id="rl-buttons"></div></div>
      <div class="rl-toolbar">
        <div id="system-tabs" role="group"></div>
        <div id="rl-view-tools"></div>
      </div>
      <div id="rl-tags"></div>
      <div id="rl-batch" hidden></div>
      <div id="games"></div>
      <div id="rl-summary"></div></div>`;
    if('IntersectionObserver' in window) {
      const observer=new IntersectionObserver(entries=>{
        if(entries.some(entry=>entry.isIntersecting))requestBatch();
      },{rootMargin:`0px 0px ${prefetchDistance}px`});
      observer.observe($('rl-summary'));
    } else {
      window.addEventListener('scroll',requestBatch,{passive:true});
      window.addEventListener('resize',requestBatch);
    }
    document.body.insertAdjacentHTML('beforeend',`<dialog class="rl-popup" id="rl-filter" aria-labelledby="rl-ftitle"></dialog>
      <dialog class="rl-popup" id="rl-actions" aria-labelledby="rl-atitle"></dialog>`);
    nav.addEventListener('keydown',languageKeys);
    nav.addEventListener('click', event => {
      const option=event.target.closest('[data-rl-language]');
      if(option) {
        showLanguages(false);
        if(option.dataset.rlLanguage!==window.RL.preference)window.RL.setLanguage(option.dataset.rlLanguage);
        // Changing the UI language rebuilds the navigation, including the trigger.
        $('rl-language').focus({preventScroll:true});
        return;
      }
      if(event.target.closest('#rl-language')) {
        showLanguages($('rl-languages').hidden);
        return;
      }
      // Library and favorites share the controls and filters.
      const dest=event.target.closest('[data-rl-nav]');
      if(dest) {
        closeMenu();
        const view=dest.dataset.rlNav;
        if (view === 'library' || view === 'favorites') {
          if (selectedView!=='game' || view!==previousView) {
            resetFilters();
            renderLimit=batchSize;selection.clear();bulk=false;focusedPath='';
          }
        }
        go(dest.dataset.rlNav);
      } else if (event.target.closest('#rl-more')) {
        const menu=$('rl-sections');
        menu.hidden=!menu.hidden;
        $('rl-more').setAttribute('aria-expanded',String(!menu.hidden));
      }
    });
    for(const type of ['click','focusin'])document.addEventListener(type,event=>{
      if(!event.target.closest('.rl-manage')) closeMenu();
      if(!event.target.closest('.rl-language'))showLanguages(false);
    });
    document.addEventListener('keydown',event=>{
      if(event.key==='Escape' && !$('rl-sections').hidden) {
        closeMenu();
        $('rl-more').focus();
      }
      if((event.ctrlKey || event.metaKey) && event.key.toLowerCase()==='k' && !document.querySelector('dialog[open]')) {
        event.preventDefault();
        $('search').focus();
        $('search').select();
      }
    });

    for(const id of ['home-view','rl-shelf','rl-filter','rl-actions']) {
      $(id).addEventListener('click',handleClick);
      $(id).addEventListener('change',handleChange);
    }
    $('rl-filter').onsubmit=event=>{
      event.preventDefault();
      const f=Object.fromEntries(new FormData(event.target));
      selectedSystem=f.system;
      for(const key in filters) filters[key]=f[key] || '';
      $('rl-filter').close();restart();
    };
    $('rl-filter').onclick=event=>{
      if(event.target.id==='rl-reset'){
        resetFilters();$('rl-filter').close();restart();
      }
    };
  }
  function closeMenu() {
    if($('rl-sections').hidden) return;
    $('rl-sections').hidden=true;
    $('rl-more').setAttribute('aria-expanded','false');
  }
  function go(dest) {
    showView(dest);
    window.scrollTo(0,0);
  }
  function header() {
    setup();
    refreshNavigation();
    const inLibrary=libraryViews.includes(selectedView);
    document.body.classList.toggle('rl-library', inLibrary);
    document.body.dataset.rlView=selectedView;
    if (previousView!==selectedView && selectedView!=='game') {
      renderLimit=batchSize;selection.clear();bulk=false;focusedPath='';
      previousView=selectedView;
    }
    document.querySelectorAll('.rl-links [data-rl-nav]').forEach(node=>{
      const active=node.dataset.rlNav===(selectedView==='game'?'library':selectedView);
      if(active)node.setAttribute('aria-current','page');else node.removeAttribute('aria-current');
    });
    $('rl-more').classList.toggle('rl-current',!inLibrary && selectedView!=='game');
    const online=state?.online;
    const tv=$('rl-tv');
    tv.dataset.online=online===true ? 'yes' : online===false ? 'no' : 'unknown';
    tv.title=online===true ? t('RetroArch доступен') : online===false ? t('Нет связи с Apple TV') : t('Проверяем Apple TV');
    tv.setAttribute('aria-label',t('{status} · Открыть подключение', {status:tv.title}));
    $('search').disabled=!state;
    if(state&&!remembered){
      remembered=true;
      try {
        if(state.settings?.remember_view!==false && localStorage.getItem('retro.library.view')==='list')layout='list';
      } catch { /* Private browsing may disable persistence. */ }
    }
  }
  window.rlHeader=header;
  const recent=(a,b)=>(Date.parse(b.added)||0)-(Date.parse(a.added)||0);
  const alphabetical=(a,b)=>a.label.localeCompare(b.label,window.RL.locale,{numeric:true});
  const sorters={
    added:recent,name:alphabetical,
    year:(a,b)=>(Number(b.metadata?.year)||0)-(Number(a.metadata?.year)||0),
    system:(a,b)=>a.system.localeCompare(b.system)||alphabetical(a,b)
  };
  const sorting=()=>({added:t('По дате добавления'),name:t('По названию'),year:t('По году выпуска'),system:t('По платформе')});
  function gameLanguage(g, raw=false) {
    const value=(raw ? g.metadata : meta(g))?.language;
    if (value) return raw ? value : languageName(value);
    const tag=(g.label+' '+g.path).match(/[\[(](rus|ru|russian|eng|en|english|ja|jp|jpn|japan)[\])]/i)?.[1]?.toLowerCase();
    return tag?.startsWith('r') ? 'RU' : tag?.startsWith('e') ? 'EN' : tag?.startsWith('j') ? 'JA' : '';
  }
  function visible(games) {
    const query=$('search').value.toLocaleLowerCase(window.RL.locale).trim();
    return games.filter(g=>{
      if(selectedSystem&&selectedSystem!==g.system) return false;
      if(filters.genre&&filters.genre!==g.metadata?.genre)return false;
      if(filters.language&&filters.language!==gameLanguage(g,true))return false;
      if(filters.location==='tv'&&!g.selected || filters.location==='nas'&&g.selected)return false;
      if(filters.saves==='saved'&&!g.save_count || filters.saves==='none'&&g.save_count)return false;
      if(filters.saves==='warning'&&!g.save_conflicts&&!g.save_warning)return false;
      if(!query)return true;
      const m=meta(g);
      return [g.label,m.title,m.genre,m.developer,m.publisher,g.metadata?.title,g.metadata?.genre,g.system,g.metadata?.developer,g.metadata?.publisher,g.path.split('/').pop()]
        .join(' ').toLocaleLowerCase(window.RL.locale).includes(query);
    }).sort(sorters[sort]);
  }
  const catalog=()=>selectedView==='favorites' ? state.games.filter(g=>marked(g.path)) : state.games;
  function resetFilters(search=true) {
    selectedSystem='';filters=blankFilters();
    if(search)$('search').value='';
  }
  function restart() {
    renderLimit=batchSize;focusedPath='';selection.clear();render();
  }
  function filtersDialog() {
    const options=(values,current)=>values.map(([value,text])=>`<option value="${esc(value)}"${current===value?' selected':''}>${esc(text)}</option>`).join('');
    // Preserve filter values across language changes while showing localized names.
    const choices=(key,display)=>[...new Map(state.games.map(g=>[key(g),display(g)||key(g)]).filter(([raw])=>raw))]
      .sort((a,b)=>a[1].localeCompare(b[1],window.RL.locale));
    const field=(key,label,name,pairs,value=filters[key])=>`<label>${icon(name,19)} ${esc(label)}
      <select name="${key}">${options([['',t('Все')],...pairs],value)}</select></label>`;
    const d=$('rl-filter');
    d.innerHTML=`<form>
      <button type="button" data-rl="close" class="rl-close" aria-label="${tr('Закрыть')}">${icon('x')}</button>
      <h2 id="rl-ftitle">${tr('Фильтры')}</h2><p>${tr('Массовый выбор действует на игры, подходящие под фильтры.')}</p>
      ${field('system',t('Платформа'),'gamepad-2',state.systems.map(s=>[s,s]),selectedSystem)}
      ${field('genre',t('Жанр'),'library-big',choices(g=>g.metadata?.genre,g=>meta(g).genre))}
      ${field('language',t('Язык игры'),'filter',choices(g=>gameLanguage(g,true),g=>gameLanguage(g)))}
      ${field('location',t('Размещение'),'tv-minimal',[['tv',t('Выбрано для Apple TV')],['nas',t('Не выбрано для Apple TV')]])}
      ${field('saves',t('Сохранения'),'save',[['saved',t('Есть сохранения')],['none',t('Нет сохранений')],['warning',t('Нужна проверка')]])}
      <div class="rl-form-actions"><button type="button" id="rl-reset" class="rl-btn">${tr('Сбросить')}</button>
      <button type="submit" class="rl-btn rl-primary">${tr('Применить фильтры')}</button></div>
    </form>`;
    d.showModal();
  }

  function menu(g) {
    const d=$('rl-actions');
    const item=(act,name,title)=>`<button data-rl="${act}" data-path="${esc(g.path)}">${icon(name)} ${esc(title)}</button>`;
    d.innerHTML=`<button class="rl-close" data-rl="close" aria-label="${tr('Закрыть')}">${icon('x')}</button>
      <h2 id="rl-atitle">${esc(g.label)}</h2>
      ${item('open','gamepad-2',t('Открыть карточку'))}
      ${item('choose',g.selected?'monitor-off':'monitor-up',g.selected?t('Исключить из плейлиста Apple TV'):t('Выбрать для Apple TV'))}
      ${item('saves','save',t('Сохранения')+(g.save_count?' · '+g.save_count:''))}
      ${item('files','folder-check',t('Файлы игры и ядро'))}
      ${item('cover','image-plus',g.cover?t('Заменить обложку PNG'):t('Загрузить обложку PNG'))}
      <p>${tr('При выборе игры передаются совместимые сохранения согласно настройкам. Снятие выбора не удаляет файлы на Apple TV.')}</p>`;
    d.showModal();
  }
  const favoriteBtn=g=>`<button class="rl-heart" data-rl="favorite" data-path="${esc(g.path)}" aria-pressed="${marked(g.path)}"
    title="${marked(g.path)?t('Убрать из избранного'):t('В избранное')}" aria-label="${tr('Избранное · {title}',{title:g.label})}">${icon('heart',18)}</button>`;
  const checkBtn=g=>`<button class="rl-tick" data-rl="mark" data-path="${esc(g.path)}" aria-pressed="${selection.has(g.path)}"
      aria-label="${tr('Выбрать {title}',{title:g.label})}">${icon('check',15)}</button>`;
  function locationInfo(g) {
    const s=gameState(g);
    const msg = {
      disabled:['hard-drive','NAS',t('Не выбрана для Apple TV. Уже загруженные файлы не удаляются.')],
      present:['tv-minimal','Apple TV',t('Файлы игры на Apple TV')],
      unknown:['clock-3',t('Выбрано'),t('Выбрано для Apple TV. Файлы ещё не проверены.')],
      blocked:['triangle-alert',t('Нет файлов'),t('Неполный комплект на NAS')],
      conflict:['circle-alert',t('Отличия'),t('Файл на Apple TV отличается')],
      held:['circle-alert',t('Пауза'),t('Восстановление приостановлено')],
      missing:['clock-3',t('В очереди'),t('Файлы ещё не переданы')],
      update:['refresh-cw',t('Обновление'),t('Ожидает обновления')]
    }[s];
    return `<button type="button" class="rl-place rl-${s}" data-rl="${bulk?'mark':'choose'}" data-path="${esc(g.path)}"
          aria-pressed="${bulk?selection.has(g.path):g.selected}" title="${esc(msg[2])} · ${bulk?t('Выделить'):g.selected?t('Снять выбор'):t('Включить синхронизацию')}"
          aria-label="${esc(g.label)} · ${esc(msg[2])}">${icon(msg[0],16)} <span>${esc(msg[1])}</span></button>`;
  }
  function warning(g) {
    const note=g.save_conflicts?t('Конфликт сохранений'):g.save_warning ? window.RL.msg(g.save_warning) : '';
    return gameWarning(g) + (note ? `<button class="rl-alert" data-rl="saves" data-path="${esc(g.path)}">${icon('circle-alert',13)}${esc(note)}</button>` : '');
  }
  function card(g,n) {
    const path=esc(g.path),active=bulk&&selection.has(g.path),title=esc(g.label);
    return `<article class="rl-card${active?' rl-checked':''}">
      <div class="rl-well rl-hue-${n%12}">
        <button class="rl-open" data-rl="${bulk?'mark':'open'}" data-path="${path}" aria-label="${bulk?t('Выбрать'):t('Открыть')} ${title}">${art(g,false,n<6)}</button>
        ${favoriteBtn(g)}${bulk ? checkBtn(g) : ''}
      </div>
      <div class="rl-card-info">
        <button class="rl-card-title" data-rl="${bulk?'mark':'open'}" data-path="${path}" title="${title}">${title}</button>
        ${warning(g)}
        <div class="rl-card-footer">
          <div class="rl-card-facts">
            <span class="rl-card-system">${esc(g.system)}${g.metadata?.year?` <span>${esc(g.metadata.year)}</span>`:''}</span>
            ${locationInfo(g)}
          </div>
          <button class="rl-opts" data-rl="menu" data-path="${path}" aria-label="${tr('Действия · {title}',{title:g.label})}">${icon('ellipsis',20)}</button>
        </div>
      </div>
    </article>`;
  }
  // The one-second progress snapshot contains aggregate counts. Only a
  // full library snapshot has the individual paths needed for drill-down.
  let lastFiles, fileGroups, nasError='';
  function syncGroups(s){
    if(lastFiles===s.files && fileGroups)return fileGroups;
    const groups={lists:[],saves:[],issues:[],conflicts:[]};
    for(const [path,f] of Object.entries(s.files||{})){
      if(path.startsWith('playlists/')){
        groups.lists.push(f);
        if(f.state==='conflict')groups.conflicts.push(path);
      }else if(/^(saves|states)\//.test(path))groups.saves.push(f);
      if(['conflict','held','blocked'].includes(f.state))groups.issues.push(path);
    }
    lastFiles=s.files;
    return fileGroups=groups;
  }
  function homeSyncData(s){
    const p=s.progress, saved=s.last_sync_summary, save=s.save_sync||{}, verify=s.verification;
    const {lists,saves,issues,conflicts}=syncGroups(s);
    const selected=s.games.filter(g=>g.selected);
    const warning=selected.find(g=>g.save_conflicts||g.save_warning);
    const playlist=conflicts.length===1 ? conflicts[0] : '';
    const system=s.systems.find(key=>'playlists/'+s.platforms?.[key]+'.lpl'===playlist);
    const pending=Object.values(p?.queue||{}).reduce((a,b)=>a+b,0);
    const manual=s.settings?.auto===false;
    const failed=nasError||s.phase==='error';
    const running=['scanning','syncing','starting'].includes(s.phase)||verify?.phase==='running'||save.pending>0;
    const waiting=s.phase==='waiting'||s.online===false&&!running;
    const stale=!!(failed||waiting||!p);
    const checked=stale?saved?.checked||s.last_success:s.checked;
    const present=items=>items.filter(f=>f.state==='present').length;
    const snapshot=saved && (stale || s.phase==='idle' && saved.checked===s.checked &&
      saved.files===p.files && saved.files_total===p.files_total) ? saved : p && (!stale||checked) ? {
      games:p.games,games_total:p.games_total,files:p.files,files_total:p.files_total,
      saves:present(saves),saves_total:saves.length,playlists:present(lists),playlists_total:lists.length
    } : {};
    const automatic=manual ? t('Автосинхронизация отключена') : '';
    const saveIssue=save.conflicts||warning?.save_conflicts;
    const pendingSelection=p&&selected.length!==p.games_total;
    let mode='ok', label=t('Всё синхронизировано'), progress='';
    if(nasError){mode='offline';label=t('Нет связи с NAS')}
    else if(failed){mode='issue';label=t('Ошибка синхронизации')}
    else if(waiting){mode='offline';label=t('RetroArch недоступен')}
    else if(running){
      mode='busy';
      label=s.phase==='syncing'?t('Синхронизация'):t('Проверяем файлы');
      if(verify?.phase==='running'&&verify.total)progress=Math.floor(100*verify.done/verify.total)+'%';
      else if(p?.current?.stalled)progress=t('Ожидание');
    }else if(!p||!s.online){
      mode='offline';label=automatic||t('Ожидаем первую сверку');
    }else if(issues.length||p.conflicts||saveIssue||warning||save.errors?.length){
      mode='issue';
      label=saveIssue?t('Конфликт сохранений'):playlist?t('Плейлист {name} отличается',{name:system||playlist.split('/').pop()}):
        conflicts.length?t('Плейлисты с отличиями'):save.errors?.length||warning?t('Проверьте сохранения'):t('Проверьте файлы');
    }else if(pendingSelection||pending||p.games<p.games_total||p.files<p.files_total){
      mode='issue';label=t('Ожидает синхронизации');
    }else if(!p.files_total){
      mode='offline';label=t('Нет файлов для восстановления');
    }
    const stamp=checked&&new Date(checked).toDateString()===new Date().toDateString()
      ? RL.date(checked,{hour:'2-digit',minute:'2-digit',hourCycle:'h23'}) : checked?date(checked):'';
    const time=running&&!stale ? progress : stale&&stamp ? t('Сверка в {time}',{time:stamp}) : stamp;
    const compare=!!(playlist && issues.length===1 && mode==='issue' && !stale && !saveIssue && !warning && !save.errors?.length);
    const action=compare?t('Сравнить'):waiting&&!failed?t('Как подключить'):t('Подробнее');
    const savedOff=s.settings?.pull_saves===false&&s.settings?.push_saves===false;
    const fileProgress=verify?.phase==='running'&&verify.total&&!failed;
    const values=[
      ['gamepad-2',t('Игры'),snapshot.games,snapshot.games_total],
      ['list-checks',t('Плейлисты'),snapshot.playlists,snapshot.playlists_total],
      fileProgress ? ['files',t('Проверено'),verify.done,verify.total] : ['files',t('Файлы'),snapshot.files,snapshot.files_total],
      ['save',t('Сохранения'),savedOff?null:snapshot.saves,savedOff?null:snapshot.saves_total]
    ];
    const metrics=values.map(([name,title,done,total])=>
      `<div class="rl-sync-metric${done<total?' rl-sync-fault':''}">${icon(name,24)}<div><small>${esc(title)}</small>
        <b>${done==null?'—':esc(done)}${total==null?'':`<span>${tr('из')} ${esc(total)}</span>`}</b></div></div>`).join('');
    const link=(view,text)=>`<button data-rl="sync-page" data-view="${view}">${esc(text)} ${icon('arrow-right',16)}</button>`;
    const detail=(title,body,button)=>`<div><strong>${esc(title)}</strong>${esc(body)}${button}</div>`;
    const gaming=stale?(checked?t('Последняя успешная сверка · {date}',{date:date(checked)}):t('Ожидаем первую сверку')):
      t('Выбрано для Apple TV · {count}',{count:gameCount(selected.length)})+' · '+t('Не выбрано · {count}',{count:gameCount(s.games.length-selected.length)});
    const network=nasError|| (waiting ? t('Откройте RetroArch на Apple TV и включите файловый сервер.') :
      failed?RL.msg(s.error):'');
    const hashes=verify?.phase==='complete'&&!verify.path&&verify.checked ?
      t('Последняя проверка SHA-256 · {done} из {total} · {time}',{done:verify.done,total:verify.total,time:date(verify.checked)}) : '';
    const fileNote=issues.length?t('Проблемных файлов')+' · '+issues.length+' · '+issues[0].split('/').pop():
      pending?t('В очереди')+' · '+fileCount(pending):hashes||t('По наличию файлов. Ядро и плейлист проверяются отдельно.');
    const saveNote=saveIssue?t('Конфликтов сохранений')+' · '+saveIssue:save.errors?.length?RL.msg(save.errors[0]):
      warning?RL.msg(warning.save_warning):savedOff?t('Синхронизация сохранений отключена'):
      snapshot.saves_total?t('Совпадают · {done} из {total}',{done:snapshot.saves,total:snapshot.saves_total}):
      snapshot.saves_total===0?t('Пока нет сохранений'):t('Ожидаем первую сверку');
    const details=detail(nasError?t('Нет связи с NAS'):network?t('Подключение Apple TV'):t('Игры на Apple TV'),[network,automatic,gaming].filter(Boolean).join(' · '),
       link('sync',t('Синхронизация')))+
      detail(t('Плейлисты и файлы'),fileNote,link('bios',t('BIOS и файлы')))+
      detail(t('Сохранения'),saveNote,warning ? `<button data-rl="saves" data-path="${esc(warning.path)}">${esc(warning.label)} ${icon('arrow-right',16)}</button>`:
        link('settings',t('Настройки')));
    return {mode,label,time,metrics,details,action,compare,playlist};
  }
  function renderHomeSync(s){
    const panel=$('rl-home-sync');
    if(!panel||!s||selectedView!=='home')return;
    const data=homeSyncData(s);
    if(panel.hidden){
      panel.innerHTML=`<div class="rl-sync-row"><div class="rl-sync-heading"><div id="rl-sync-icon"></div>
        <div><h2 id="rl-sync-title"></h2><div id="rl-sync-state" role="status"></div></div></div>
        <div id="rl-sync-metrics"></div><button id="rl-sync-toggle" data-rl="sync-details" aria-expanded="false"></button></div>
        <div id="rl-sync-details" hidden></div>`;
      panel.hidden=false;
    }
    const button=$('rl-sync-toggle'), detail=$('rl-sync-details');
    panel.dataset.mode=data.mode;
    setHTML($('rl-sync-title'),tr('Синхронизация с Apple TV'));
    setHTML($('rl-sync-icon'),icon({ok:'monitor-check',issue:'triangle-alert',busy:'refresh-cw',offline:'monitor-off'}[data.mode],28));
    setHTML($('rl-sync-state'),esc(data.label)+(data.time?`<span>${esc(data.time)}</span>`:''));
    setHTML($('rl-sync-metrics'),data.metrics);
    setHTML(detail,data.details);
    if(data.compare){
      button.dataset.rl='sync-compare';button.dataset.playlist=data.playlist;
      button.setAttribute('aria-haspopup','dialog');button.removeAttribute('aria-expanded');button.removeAttribute('aria-controls');
      detail.hidden=true;
    }else{
      button.dataset.rl='sync-details';delete button.dataset.playlist;button.removeAttribute('aria-haspopup');
      button.setAttribute('aria-controls',detail.id);button.setAttribute('aria-expanded',String(!detail.hidden));
    }
    button.setAttribute('aria-label',data.action);
    setHTML(button,`<span>${esc(data.action)}</span>${icon(data.compare?'arrow-right':'chevron-down',17)}`);
  }
  window.rlUpdateHomeSync=snapshot=>{
    nasError=snapshot?.serviceError||'';
    if(state)renderHomeSync(snapshot===state?state:{...state,...snapshot});
  };
  function home(games) {
    renderHomeSync(state);
    const recentGames=[...games].sort(recent);
    const now=new Date();
    const epochWeek=Math.floor((Date.UTC(now.getFullYear(),now.getMonth(),now.getDate())+3*86400000)/604800000);
    const candidates=recentGames.filter(g=>g.cover && !g.missing_files?.length);
    const pool=candidates.length ? candidates : recentGames;
    const featured=Array.from({length:Math.min(5,pool.length)},(_,k)=>pool[(epochWeek+k)%pool.length]);
    if(!featured.length){
      setHTML($('rl-home-content'),`<div class="rl-nogames"><img src="${esc(backdrop({system:'menu'}))}" data-rl-scene alt="">
        <div><h1>Retro Library</h1><p>${tr('Добавьте игры на NAS, чтобы выбрать их для Apple TV.')}</p>
        <button class="rl-btn rl-primary" data-rl="add">${icon('plus')} ${tr('Добавить файлы')}</button></div></div>`);
      return;
    }
    heroIndex%=featured.length;
    const g=featured[heroIndex],m=meta(g),heroID=esc(g.path);
    const desc=window.rlSummary(g);
    const wiki=publicSource(m.description?.url);
    // Keep Wikipedia excerpts and attribution together. Other artwork and text
    // are always read from the user's library, not from demo content.
    const credit=wiki && new URL(wiki).hostname.endsWith('.wikipedia.org') ? `<a class="rl-credit" href="${esc(wiki)}" target="_blank" rel="noopener noreferrer">${tr('Wikipedia · CC BY-SA 4.0 · фрагмент')}</a>` : '';
    const heroFacts=[`<b>${esc(g.system)}</b>`,esc(m.year),esc(m.genre),
        m.players ? icon('users-round',18)+esc(m.players) : ''].filter(Boolean).join('<i></i>');
    const platforms=state.systems.map((system,k)=>{
      const count=games.filter(item=>item.system===system).length;
      return `<button class="rl-platform rl-hue-${k%12}" data-rl="system" data-system="${esc(system)}" title="${esc(system)}" aria-label="${esc(system)} · ${gameCount(count)}">
        <img src="${esc(backdrop({system}))}" data-rl-scene alt="">${platformIcon(system)}<small>${gameCount(count)}</small></button>`;
    }).join('');
    const pager=featured.length>1 ? `<div class="rl-slides">
        ${featured.map((it,index)=>`<button data-rl="slide" data-index="${index}" title="${esc(it.label)}" aria-label="${esc(it.label)}" aria-pressed="${index===heroIndex}"></button>`).join('')}
        <button data-rl="prev" aria-label="${tr('Предыдущая игра')}">${icon('chevron-left')}</button>
        <button data-rl="next" aria-label="${tr('Следующая игра')}">${icon('chevron-right')}</button></div>` : '';
    setHTML($('rl-home-content'),`<div class="rl-hero">
      <div class="rl-scene">
        <img class="rl-banner" data-rl-scene src="${esc(backdrop(g))}" alt="">
        <div class="rl-exhibit">${art(g,false,true)}</div>
      </div>
      <div class="rl-major">
        <div class="rl-kicker">${tr('Игра недели')}</div>
        <h1 class="${g.label.length>30?'rl-long':g.label.length>16?'rl-medium':''}" title="${esc(g.label)}">${esc(g.label)}</h1>
        <div class="rl-facts">${heroFacts}</div>
        ${desc ? `<p>${esc(desc)}</p>${credit}` : ''}
        <div class="rl-ctas"><button class="rl-btn rl-primary" data-rl="open" data-path="${heroID}">${tr('Открыть карточку')} ${icon('arrow-right')}</button>${favoriteBtn(g)}</div>
      </div>${pager}</div>
      <div class="rl-platforms">${platforms}</div>
      <div class="rl-recent"><h2>${tr('Недавно добавлены')}</h2><button data-rl="all">${tr('Вся библиотека')} ${icon('arrow-right',18)}</button></div>
      <div class="rl-cards">${recentGames.slice(0,6).map(card).join('')}</div>`);
  }
  function table() {
    return `<div class="rl-list">
      <div class="rl-table">
        <div class="rl-row rl-legend"><span>${tr('Игра')}</span><span>${tr('Платформа')}</span><span>${tr('Год')}</span><span>${tr('Жанр')}</span><span>${tr('Язык')}</span><span>${tr('Хранение')}</span></div>
        <div id="rl-items"></div>
      </div>
      <article id="rl-preview-panel" class="rl-preview"></article>
    </div>`;
  }
  function listRow(g) {
    const active=focusedPath===g.path;
    return `<div class="rl-row${active?' rl-focus':''}">
          <button class="rl-select" data-rl="${bulk?'mark':'preview'}" data-path="${esc(g.path)}" title="${esc(g.label)}" aria-pressed="${bulk?selection.has(g.path):active}">
            ${bulk?`<span class="rl-tick" aria-pressed="${selection.has(g.path)}">${icon('check',15)}</span>`:`<span class="rl-thumb">${art(g,true)}</span>`}
            <span>${esc(g.label)}</span>
          </button>
          <span>${esc(g.system)}</span><span>${esc(g.metadata?.year||'—')}</span>
          <span title="${esc(meta(g).genre)}">${esc(meta(g).genre||'—')}</span>
          <span>${esc(gameLanguage(g)||'—')}</span>${locationInfo(g)}${favoriteBtn(g)}
        </div>`;
  }
  function listPreview(active) {
    const preview=active.artwork ? [active.artwork[2],active.artwork[1]].filter(Boolean).map(path=>
        `<img data-rl-media loading="lazy" src="${esc(imageURL(path,active))}" alt="">`).join(''):'';
    const m=meta(active);
    const facts=[[t('Разработчик'),m.developer],[t('Издатель'),m.publisher],[t('Игроки'),m.players],
                 [t('Язык'),gameLanguage(active)],[t('Сохранения'),active.save_count||null]].filter(([,v])=>v);
    return `<div class="rl-preview-land"><img data-rl-scene src="${esc(backdrop(active))}" alt=""></div>
        <div class="rl-preview-top">${art(active)}
          <div class="rl-caption"><h2 title="${esc(active.label)}">${esc(active.label)}</h2>${favoriteBtn(active)}</div>
          <div class="rl-meta">${[active.system,m.year,m.genre].filter(Boolean).map(esc).join('<i></i>')}</div>
        </div>
        <div class="rl-preview-body">
          ${warning(active)}
          ${facts.map(([name,value])=>`<div class="rl-prop">${esc(name)}<b>${esc(value)}</b></div>`).join('')}
          ${preview?`<div class="rl-snaps">${preview}</div>`:''}
          <button class="rl-btn rl-primary" data-rl="open" data-path="${esc(active.path)}">${tr('Открыть карточку')} ${icon('arrow-right')}</button>
        </div>`;
  }

  // Append only the new batch. On a state refresh keep unchanged cards mounted.
  function renderItems(start=0) {
    const container=$('rl-items');
    const end=Math.min(renderLimit,shelfGames.length);
    const template=document.createElement('template');
    const extra=document.createDocumentFragment();
    for(let i=start;i<end;i++) {
      const g=shelfGames[i];
      const html=layout==='grid'?card(g,i):listRow(g);
      const old=container.children[i];
      if(old && htmlCache.get(old)===html)continue;
      template.innerHTML=html;
      const item=template.content.firstElementChild;
      htmlCache.set(item,html);
      if(old)old.replaceWith(item);
      else extra.append(item);
    }
    while(container.childElementCount>end)container.lastElementChild.remove();
    container.append(extra);
  }
  function requestBatch() {
    if(pendingFrame || renderLimit>=shelfGames.length)return;
    pendingFrame=requestAnimationFrame(()=>{
      pendingFrame=0;
      if(selectedView!=='library' && selectedView!=='favorites')return;
      if(renderLimit>=shelfGames.length || $('rl-summary').getBoundingClientRect().top>innerHeight+prefetchDistance)return;
      const start=renderLimit;
      renderLimit+=batchSize;
      renderItems(start);
      if(state.progress?.current)progress(state.progress.current,state.phase==='syncing');
      requestBatch(); // A tall viewport can fit more than one batch.
    });
  }
  function metadataNotice() {
    const incomplete=state.games.filter(g=>['year','genre','developer','publisher'].some(k=>!g.metadata?.[k])).length;
    if(state.metadata_current)return t('Оформляем игры · осталось в очереди {count}',{count:state.metadata_queue||0});
    if(incomplete)return t('Неполные сведения · {count}',{count:gameCount(incomplete)});
    if(!state.games.length)return '';
    return t('Основные сведения заполнены · без описания {count}',{count:state.games.filter(g=>!meta(g).description?.text).length});
  }
  function shelf() {
    const sortNames=sorting();
    const collection=catalog(), games=visible(collection);
    const favorites=selectedView==='favorites';
    shelfGames=games;
    const counts=new Map();
    for(const g of collection) counts.set(g.system,(counts.get(g.system)||0)+1);
    const tvCount=collection.filter(g=>g.selected).length;
    const activeFilters=Object.values(filters).filter(Boolean).length;
    const filtered=activeFilters||selectedSystem||$('search').value;
    $('rl-shelf').classList.toggle('rl-bulk',bulk);
    setHTML($('collection-title'),(favorites?t('Избранное'):t('Библиотека'))+`<span>${collection.length}</span>`);
    setHTML($('rl-buttons'),bulk?
      `<button class="rl-btn" data-rl="bulk">${tr('Отмена')}</button>
       <button class="rl-btn" data-rl="remove" ${!selection.size||busy?'disabled':''}>${icon('list-checks',17)} ${tr('Убрать из плейлистов')}</button>
       <button class="rl-btn rl-primary" data-rl="send" ${!selection.size||busy?'disabled':''}>${icon('monitor-up',17)} ${tr('Добавить на Apple TV')}</button>` :
      `<span id="selected-count" title="${tr('Выбрано для синхронизации')}">${icon('monitor-check',19)} ${tr('На Apple TV')} <b>${tvCount}</b></span>
       <button class="rl-btn" data-rl="sync">${icon('refresh-cw',18)} ${tr('Синхронизировать')}</button>
       <button class="rl-btn rl-primary" data-rl="add">${icon('plus',20)} ${tr('Добавить игру')}</button>`);
    setHTML($('system-tabs'),['',...state.systems].map(system=>
       `<button data-rl="system" data-system="${esc(system)}" aria-pressed="${selectedSystem===system}" aria-label="${esc(system||t('Все игры'))}">${esc(system||t('Все игры'))}${system ? ` <span>${counts.get(system)||0}</span>` : ''}</button>`).join(''));
    setHTML($('rl-view-tools'),`
      ${bulk?'':`<button class="rl-btn" data-rl="bulk">${icon('list-checks',17)} ${tr('Выбрать')}</button>`}
      <button class="rl-btn" data-rl="filter">${icon('sliders-horizontal',17)} ${tr('Фильтры')}${activeFilters?' · '+activeFilters:''}</button>
      <label class="rl-sort">${icon('arrow-down-wide-narrow',19)}${sortNames[sort]}${icon('chevron-down',15)}
        <select id="rl-sort" aria-label="${tr('Порядок сортировки')}">${Object.entries(sortNames).map(([v,n])=>
          `<option value="${v}" ${v===sort?'selected':''}>${n}</option>`).join('')}</select>
      </label>
      <div class="rl-switch" role="group" aria-label="${tr('Вид библиотеки')}">
        ${['grid','list'].map((m,n)=>`<button aria-label="${n?t('Список'):t('Сетка')}" data-rl="layout" data-mode="${m}" aria-pressed="${m===layout}">${icon(n?'list':'layout-grid',19)}</button>`).join('')}
      </div>`);
    $('rl-tags').hidden=!filtered;
    setHTML($('rl-tags'),filtered?`<span>${tr('Найдено · {count}',{count:gameCount(games.length)})}</span>
      <button data-rl="clear">${tr('Сбросить фильтры')} ${icon('x',15)}</button>`:'');
    $('rl-batch').hidden=!bulk;
    if(bulk) {
      const current=new Set(games.map(g=>g.path));
      for(const path of selection)if(!current.has(path))selection.delete(path);
      setHTML($('rl-batch'),`<b>${tr('Выбрано · {count}',{count:gameCount(selection.size)})}</b>
        <button id="select-visible" data-rl="select">${tr('Выбрать все ({count})',{count:games.length})}</button>
        <button id="deselect-visible" data-rl="deselect">${tr('Снять выбор')}</button>
        <p>${tr('Совместимые сохранения переносятся вместе с играми по настройкам. При удалении из плейлиста файлы остаются на NAS и Apple TV.')}</p>`);
    }
    const emptyMessage=filtered?t('Нет игр по выбранным фильтрам'):favorites?t('Здесь будут игры, которые вы отметили сердцем'):t('В библиотеке пока нет игр');
    setHTML($('games'),!games.length?
      `<div class="rl-empty">${icon(favorites?'heart':'library-big',42)}<h2>${emptyMessage}</h2>
       <button class="rl-btn" data-rl="${filtered?'clear':favorites?'all':'add'}">${filtered?t('Сбросить фильтры'):favorites?t('В библиотеку'):t('Добавить игру')}</button></div>`:
      layout==='grid'?'<div id="rl-items" class="rl-cards"></div>':table());
    if(games.length) {
      if(layout==='list') {
        const active=games.find(g=>g.path===focusedPath)||games[0];
        focusedPath=active.path;
        setHTML($('rl-preview-panel'),listPreview(active));
      }
      renderItems();
    }
    setHTML($('rl-summary'),`<p id="metadata-status">${esc(metadataNotice())}</p>`);
    requestBatch();
  }
  function render() {
    if(!state)return;
    header();
    const isHome=selectedView==='home';
    const inShelf=selectedView==='library'||selectedView==='favorites';
    if(inShelf) {
      const parent=$(selectedView+'-view');
      if($('rl-shelf').parentElement!==parent)parent.append($('rl-shelf'));
      shelf();
    }
    if(isHome)home(state.games);
    if((isHome || inShelf)&&state.progress?.current)progress(state.progress.current,state.phase==='syncing');
  }

  let progressGame='';
  function progress(cur,show) {
    if(!state || !mounted)return;
    const active=show&&cur ? cur.game : '';
    if(!active&&!progressGame)return;
    // Both views can stay mounted when navigating during a transfer.
    for(const button of document.querySelectorAll('#rl-shelf .rl-place, #home-view .rl-place')){
      const path=button.dataset.path;
      if(path===active && active){
        button.classList.add('rl-transferring');
        button.querySelector('span').textContent=$('percent').textContent;
        button.title=$('phase').textContent;
      }else if(button.classList.contains('rl-transferring')){
        const game=findGame(path);
        if(game)button.outerHTML=locationInfo(game);
      }
    }
    progressGame=active;
  }
  window.rlProgress=progress;
  async function setSelected(paths,selected) {
    if(busy)return;
    const wanted=new Set(paths);
    const games=state.games.filter(g=>wanted.has(g.path)&&g.selected!==selected);
    const changes=games.map(g=>g.path);
    if(!changes.length){toast(t('Выбор уже сохранён'));return;}
    if(selected&&!allowSelection(changes))return;
    if(!selected && !confirm(t('Исключить из плейлистов Apple TV ({count})? Файлы и сохранения останутся на NAS и приставке.',{count:changes.length})))return;
    busy=true;
    try{
      await post('/api/selection',{paths:changes,selected});
      selection.clear();bulk=false;
      const count=gameCount(changes.length);
      toast(selected ? t('Выбрано для Apple TV · {count}',{count}) : t('Отключена синхронизация · {count}',{count}));
      await refresh();
    }catch(error){toast(window.RL.msg(error.message))}
    finally{busy=false;render()}
  }
  function handleChange(event) {
    if(event.target.id==='rl-sort') {
      sort=event.target.value;renderLimit=batchSize;focusedPath='';render();
    }
  }
  function handleClick(event) {
    const target=event.target.closest('button[data-rl]');
    if(!target||target.disabled||!state)return;
    const {rl:cmd,path}=target.dataset;
    const game=path && findGame(path);
    target.closest('dialog')?.close();
    if(path&&!game)return;
    switch(cmd) {
      case 'sync-details':{
        const details=$('rl-sync-details');
        details.hidden=!details.hidden;
        target.setAttribute('aria-expanded',String(!details.hidden));return;
      }
      case 'sync-compare':return comparePlaylist(target.dataset.playlist);
      case 'sync-page':go(target.dataset.view);return;
      case 'close': return;
      case 'favorite': return toggleFavorite(path);
      case 'open':case 'saves':case 'files':return window.rlGame.open(path,cmd==='open'?'overview':cmd);
      case 'menu':return menu(game);
      case 'cover':coverGame=game;$('cover-input').click();return;
      case 'choose':return setSelected([path],!game.selected);
      case 'preview':
        if(matchMedia('(max-width:800px)').matches) return window.rlGame.open(path,'overview');
        focusedPath=path;render();return;
      case 'all':resetFilters();go('library');return;
      case 'next':heroIndex++;render();return;
      case 'prev':heroIndex+=Math.max(1,document.querySelectorAll('[data-rl="slide"]').length)-1;render();return;
      case 'slide':heroIndex=Number(target.dataset.index);render();return;
      case 'filter':filtersDialog();return;
      case 'clear':resetFilters();restart();return;
      case 'sync':go('sync');$('sync').click();return;
      case 'add':
        if(!uploading) {
          $('upload-kind').value='rom';
          if(selectedSystem)$('upload-system').value=selectedSystem;
        }
        $('add').click();return;
      case 'system':
        if(selectedView==='home')resetFilters();
        selectedSystem=target.dataset.system;
        if(selectedView==='home')go('library');else restart();
        return;
      case 'layout':
        if(layout!==target.dataset.mode){renderLimit=batchSize;focusedPath='';}
        layout=target.dataset.mode;
        try{
          if(state.settings?.remember_view!==false)localStorage.setItem('retro.library.view',layout);
          else localStorage.removeItem('retro.library.view');
        }catch{/* Layout still works for the current page. */}
        render();return;
      case 'mark':if(selection.has(path))selection.delete(path);else selection.add(path);render();return;
      case 'bulk':bulk=!bulk;selection.clear();render();return;
      case 'select':for(const g of visible(catalog()))selection.add(g.path);render();return;
      case 'deselect':selection.clear();render();return;
      case 'remove':case 'send':return setSelected([...selection],cmd==='send');
    }
  }
  return {render,visible:()=>visible(catalog())};
})();
function renderGames(){libraryUI.render()}
function visibleGames(){return libraryUI.visible()}

let deleteBackupName=null;
function attachBackupDeleteButtons(){
 document.querySelectorAll('.backup-record').forEach((row,index)=>{
  if(row.querySelector('.backup-delete'))return;
  const record=state.backups[index],button=document.createElement('button');button.type='button';button.className='secondary backup-delete';button.textContent=window.RL.t('Удалить');button.onclick=()=>{deleteBackupName=record.name;$('delete-backup-name').textContent=record.name;$('delete-backup-error').textContent='';$('delete-backup-dialog').showModal()};row.querySelector('.backup-actions').append(button);
 });
}
const baseRenderBackups=renderBackups;
renderBackups=function(){baseRenderBackups();attachBackupDeleteButtons()};

$('delete-backup-confirm').onclick=async()=>{try{$('delete-backup-confirm').disabled=true;await post('/api/backup/delete',{name:deleteBackupName});$('delete-backup-dialog').close();toast(window.RL.t('Резервная копия удалена'));await refresh()}catch(e){$('delete-backup-error').textContent=window.RL.msg(e.message)}finally{$('delete-backup-confirm').disabled=false}};
