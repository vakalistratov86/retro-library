'use strict';
// Shared with game2.js and verification.js.
let detailPath=null;
const metadataStates={queued:'В очереди оформления',processing:'Ищем информацию…',ready:'Оформлено',partial:'Сведения неполные',needs_review:'Уточните игру',not_found:'Совпадение не найдено',error:'Поиск недоступен'};
function publicSource(url){try{const u=new URL(url);return u.protocol==='https:'&&['github.com','raw.githubusercontent.com','ru.wikipedia.org','en.wikipedia.org','www.wikidata.org'].includes(u.hostname)?u.href:null}catch{return null}}

// The header is shared by the library and management screens. Keep lookup
// helpers public so the game detail page uses the same favorites and artwork.
const libraryUI = (() => {
  const pageSize = 12;
  const libraryViews = ['home', 'library', 'favorites'];
  const management = [
    ['sync','refresh-cw','Синхронизация'], ['bios','folder-check','BIOS и файлы'],
    ['profiles','sliders-horizontal','Конфигурации'], ['themes','palette','Темы RetroArch'],
    ['backup','archive','Резервные копии'], ['activity','history','Журнал'], ['settings','settings','Настройки']
  ];
  const blankFilters = () => ({genre:'', language:'', location:'', saves:''});
  const htmlCache = new WeakMap();
  const icon = (name,size=20) => window.rlIcon(name,size);
  const esc = escapeHTML;
  let filters = blankFilters(), sort = 'added', layout = 'grid', page = 1, focusedPath = '', heroIndex = 0;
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
      toast(error.message);
    } finally {
      favoritesPending.delete(path);
    }
    return marked(path);
  }

  const imageURL = (path,g) => '/cover/' + encodeURIComponent(path) + '?v=' + encodeURIComponent(g.art_version || '');
  const artURL = (kind,g) => '/api/art/' + kind + '?' + new URLSearchParams({
    path:g.path, v:g.art_version || '', theme:state?.theme_id || ''
  });
  const backdrop = g => '/api/art/banner?' + new URLSearchParams({system:g.system,theme:state?.theme_id || '',v:state?.theme_version || ''});
  function art(g, flat=false) {
    const path = g.cover || g.artwork?.[0];
    const url = path && imageURL(path,g);
    // Installed card templates can draw a labelled cartridge even without a box scan.
    const source = !flat && (url || state?.theme_id) ? artURL('card',g) : url;
    const loading = !flat && url && state?.theme_id ? '<img loading="lazy" class="rl-plain" src="'+esc(url)+'" alt="">' : '';
    const picture = source ? `<img loading="lazy" decoding="async" src="${esc(source)}"
        ${!flat && url ? `data-rl-fallback="${esc(url)}"` : ''} alt="">` : '';
    return `<span class="rl-art${picture ? '' : ' rl-missing'}">${loading}${picture}
      <span class="rl-placeholder">${platformIcon(g.system)}<b>${esc(g.label)}</b></span></span>`;
  }
  document.addEventListener('error', event => {
    const node = event.target;
    if (!(node instanceof HTMLImageElement)) return;
    if(node.classList.contains('rl-plain')) {node.remove();return}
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
  document.addEventListener('load',event=>{
    const node=event.target;
    if(node instanceof HTMLImageElement && node.hasAttribute('data-rl-fallback')){
      node.parentElement?.querySelector('.rl-plain')?.remove();
    }
    if(node instanceof HTMLImageElement && node.classList.contains('rl-keyart')) {
      node.parentNode.classList.add('rl-has-keyart');
    }
  },true);
  Object.assign(window,{
    rlFavorite:marked, rlToggleFavorite:toggleFavorite, isFavorite:g=>marked(g.path),
    toggleFavorite:g=>toggleFavorite(g.path), rlArt:art, rlBackdrop:backdrop
  });

  function setup() {
    if(mounted) return;
    mounted=true;
    const nav=$('rl-nav');
    $('library-view').replaceChildren();
    nav.innerHTML=`<div class="rl-wrap"><button type="button" class="rl-logo" data-rl-nav="home">
      <img src="/Hybrid.svg" alt="" width="42" height="42">Retro Library</button>
      <nav class="rl-links" aria-label="Разделы">
        <button data-rl-nav="home">Главная</button><button data-rl-nav="library">Библиотека</button>
        <button data-rl-nav="favorites">Избранное</button>
        <div class="rl-manage"><button id="rl-more" aria-expanded="false" aria-controls="rl-sections">Управление ${icon('chevron-down',16)}</button>
          <div id="rl-sections" hidden>${management.map(([view,name,label])=>
            `<button data-rl-nav="${view}">${icon(name)} ${label}</button>`).join('')}</div>
        </div>
      </nav>
      <div class="rl-tools">
        <label class="rl-search">${icon('search',19)}<input type="search" id="search" placeholder="Найти игру" aria-label="Найти игру"><kbd>Ctrl K</kbd></label>
        <button id="rl-tv" data-rl-nav="connection" aria-label="Подключение Apple TV">${icon('tv-minimal',19)}<span>Apple TV</span><i></i>${icon('chevron-down',14)}</button>
        <button class="rl-settings" data-rl-nav="settings" title="Настройки" aria-label="Настройки">${icon('settings',23)}</button>
      </div></div>`;
    $('library-view').innerHTML=`<div id="rl-shelf">
      <div class="rl-bar"><h1 id="collection-title"></h1><div id="rl-buttons"></div></div>
      <div class="rl-toolbar">
        <div id="system-tabs" role="group" aria-label="Фильтр по платформе"></div>
        <div id="rl-view-tools"></div>
      </div>
      <div id="rl-tags"></div>
      <div id="rl-batch" hidden></div>
      <div id="games"></div>
      <div id="rl-summary"></div></div>`;
    document.body.insertAdjacentHTML('beforeend',`<dialog class="rl-popup" id="rl-filter" aria-labelledby="rl-ftitle"></dialog>
      <dialog class="rl-popup" id="rl-actions" aria-labelledby="rl-atitle"></dialog>`);
    // Library and favorites deliberately share the controls, paging and filters.
    nav.addEventListener('click', event => {
      const dest=event.target.closest('[data-rl-nav]');
      if(dest) {
        closeMenu();
        const view=dest.dataset.rlNav;
        if (view === 'library' || view === 'favorites') {
          if (selectedView!=='game' || view!==previousView) {
            resetFilters();
            page=1;selection.clear();bulk=false;focusedPath='';
          }
        }
        go(dest.dataset.rlNav);
      } else if (event.target.closest('#rl-more')) {
        const menu=$('rl-sections');
        menu.hidden=!menu.hidden;
        $('rl-more').setAttribute('aria-expanded',String(!menu.hidden));
      }
    });
    document.addEventListener('click', event=>{
      if(!event.target.closest('.rl-manage')) closeMenu();
    });
    document.addEventListener('focusin',event=>{
      if(!event.target.closest('.rl-manage')) closeMenu();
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
    $('search').oninput=()=>{
      if(selectedView!=='library' && selectedView!=='favorites'){
        resetFilters(false);
        go('library');
      }else restart();
    };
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
    const inLibrary=libraryViews.includes(selectedView);
    document.body.classList.toggle('rl-library', inLibrary);
    document.body.dataset.rlView=selectedView;
    if (previousView!==selectedView && selectedView!=='game') {
      page=1;selection.clear();bulk=false;focusedPath='';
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
    tv.title=online===true ? 'RetroArch доступен' : online===false ? 'Нет связи с Apple TV' : 'Проверяем Apple TV';
    tv.setAttribute('aria-label',tv.title+' · Открыть подключение');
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
  const alphabetical=(a,b)=>a.label.localeCompare(b.label,'ru',{numeric:true});
  const sorters={
    added:recent,name:alphabetical,
    year:(a,b)=>(Number(b.metadata?.year)||0)-(Number(a.metadata?.year)||0),
    system:(a,b)=>a.system.localeCompare(b.system)||alphabetical(a,b)
  };
  const sortNames={added:'По дате добавления',name:'По названию',year:'По году выпуска',system:'По платформе'};
  function gameLanguage(g) {
    if (g.metadata?.language) return g.metadata.language;
    const tag=(g.label+' '+g.path).match(/[\[(](rus|ru|russian|eng|en|english|ja|jp|jpn|japan)[\])]/i)?.[1]?.toLowerCase();
    return tag?.startsWith('r') ? 'RU' : tag?.startsWith('e') ? 'EN' : tag?.startsWith('j') ? 'JA' : '';
  }
  function visible(games) {
    const query=$('search').value.toLocaleLowerCase().trim();
    return games.filter(g=>{
      if(selectedSystem&&selectedSystem!==g.system) return false;
      if(filters.genre&&filters.genre!==g.metadata?.genre)return false;
      if(filters.language&&filters.language!==gameLanguage(g))return false;
      if(filters.location==='tv'&&!g.selected || filters.location==='nas'&&g.selected)return false;
      if(filters.saves==='saved'&&!g.save_count || filters.saves==='none'&&g.save_count)return false;
      if(filters.saves==='warning'&&!g.save_conflicts&&!g.save_warning)return false;
      if(!query)return true;
      return [g.label,g.metadata?.title,g.metadata?.genre,g.system,g.metadata?.developer,g.metadata?.publisher,g.path.split('/').pop()]
        .join(' ').toLocaleLowerCase().includes(query);
    }).sort(sorters[sort]);
  }
  const catalog=()=>selectedView==='favorites' ? state.games.filter(g=>marked(g.path)) : state.games;
  function resetFilters(search=true) {
    selectedSystem='';filters=blankFilters();
    if(search)$('search').value='';
  }
  function restart() {
    page=1;focusedPath='';selection.clear();render();
  }
  function filtersDialog() {
    const options=(values,current)=>values.map(([value,text])=>`<option value="${esc(value)}"${current===value?' selected':''}>${esc(text)}</option>`).join('');
    const choices=fn=>[...new Set(state.games.map(fn).filter(Boolean))].sort().map(v=>[v,v]);
    const field=(key,label,name,pairs,value=filters[key])=>`<label>${icon(name,19)} ${label}
      <select name="${key}">${options([['','Все'],...pairs],value)}</select></label>`;
    const d=$('rl-filter');
    d.innerHTML=`<form>
      <button type="button" data-rl="close" class="rl-close" aria-label="Закрыть">${icon('x')}</button>
      <h2 id="rl-ftitle">Фильтры</h2><p>Массовый выбор действует на игры, подходящие под фильтры.</p>
      ${field('system','Платформа','gamepad-2',state.systems.map(s=>[s,s]),selectedSystem)}
      ${field('genre','Жанр','library-big',choices(g=>g.metadata?.genre))}
      ${field('language','Язык игры','filter',choices(gameLanguage))}
      ${field('location','Размещение','tv-minimal',[['tv','Выбрано для Apple TV'],['nas','Не выбрано для Apple TV']])}
      ${field('saves','Сохранения','save',[['saved','Есть сохранения'],['none','Нет сохранений'],['warning','Нужна проверка']])}
      <div class="rl-form-actions"><button type="button" id="rl-reset" class="rl-btn">Сбросить</button>
      <button type="submit" class="rl-btn rl-primary">Применить фильтры</button></div>
    </form>`;
    d.showModal();
  }


  function menu(g) {
    const d=$('rl-actions');
    const item=(act,name,title)=>`<button data-rl="${act}" data-path="${esc(g.path)}">${icon(name)} ${title}</button>`;
    d.innerHTML=`<button class="rl-close" data-rl="close" aria-label="Закрыть">${icon('x')}</button>
      <h2 id="rl-atitle">${esc(g.label)}</h2>
      ${item('open','gamepad-2','Открыть карточку')}
      ${item('choose',g.selected?'monitor-off':'monitor-up',g.selected?'Исключить из плейлиста Apple TV':'Выбрать для Apple TV')}
      ${item('saves','save','Сохранения'+(g.save_count?' · '+g.save_count:''))}
      ${item('files','folder-check','Файлы игры и ядро')}
      ${item('cover','image-plus',g.cover?'Заменить обложку PNG':'Загрузить обложку PNG')}
      <p>При выборе игры передаются совместимые сохранения согласно настройкам. Снятие выбора не удаляет файлы на Apple TV.</p>`;
    d.showModal();
  }
  const favoriteBtn=g=>`<button class="rl-heart" data-rl="favorite" data-path="${esc(g.path)}" aria-pressed="${marked(g.path)}"
    title="${marked(g.path)?'Убрать из избранного':'В избранное'}" aria-label="Избранное · ${esc(g.label)}">${icon('heart',18)}</button>`;
  const checkBtn=g=>`<button class="rl-tick" data-rl="mark" data-path="${esc(g.path)}" aria-pressed="${selection.has(g.path)}"
      aria-label="Выбрать ${esc(g.label)}">${icon('check',15)}</button>`;
  function locationInfo(g) {
    const s=gameState(g);
    const msg = {
      disabled:['hard-drive','NAS','Не выбрана для Apple TV. Уже загруженные файлы не удаляются.'],
      present:['tv-minimal','Apple TV','Файлы игры на Apple TV'],
      unknown:['clock-3','Выбрано','Выбрано для Apple TV. Файлы ещё не проверены.'],
      blocked:['triangle-alert','Нет файлов','Неполный комплект на NAS'],
      conflict:['circle-alert','Отличия','Файл на Apple TV отличается'],
      held:['circle-alert','Пауза','Восстановление приостановлено'],
      missing:['clock-3','В очереди','Файлы ещё не переданы'],
      update:['refresh-cw','Обновление','Ожидает обновления']
    }[s];
    return `<button type="button" class="rl-place rl-${s}" data-rl="${bulk?'mark':'choose'}" data-path="${esc(g.path)}"
          aria-pressed="${bulk?selection.has(g.path):g.selected}" title="${msg[2]} · ${bulk?'Выделить':g.selected?'Снять выбор':'Включить синхронизацию'}"
          aria-label="${esc(g.label)} · ${msg[2]}">${icon(msg[0],16)} <span>${msg[1]}</span></button>`;
  }
  function warning(g) {
    const note=g.save_conflicts?'Конфликт сохранений':g.save_warning||'';
    return gameWarning(g) + (note ? `<button class="rl-alert" data-rl="saves" data-path="${esc(g.path)}">${icon('circle-alert',13)}${esc(note)}</button>` : '');
  }
  function card(g,n) {
    const path=esc(g.path),active=bulk&&selection.has(g.path),title=esc(g.label);
    return `<article class="rl-card${active?' rl-checked':''}">
      <div class="rl-well rl-hue-${n%12}">
        <button class="rl-open" data-rl="${bulk?'mark':'open'}" data-path="${path}" aria-label="${bulk?'Выбрать':'Открыть'} ${title}">${art(g)}</button>
        ${favoriteBtn(g)}${bulk ? checkBtn(g) : ''}
      </div>
      <div class="rl-caption">
        <button data-rl="${bulk?'mark':'open'}" data-path="${path}" title="${title}">${title}</button>
        <button class="rl-opts" data-rl="menu" data-path="${path}" aria-label="Действия · ${title}">${icon('ellipsis',20)}</button>
      </div>
      <div class="rl-meta">${esc(g.system)} ${g.metadata?.year?' <i></i> '+esc(g.metadata.year):''}${locationInfo(g)}</div>
      ${warning(g)}
    </article>`;
  }
  function home(games) {
    const recentGames=[...games].sort(recent);
    const now=new Date();
    const epochWeek=Math.floor((Date.UTC(now.getFullYear(),now.getMonth(),now.getDate())+3*86400000)/604800000);
    const candidates=recentGames.filter(g=>g.cover && !g.missing_files?.length);
    const pool=candidates.length ? candidates : recentGames;
    const featured=Array.from({length:Math.min(5,pool.length)},(_,k)=>pool[(epochWeek+k)%pool.length]);
    if(!featured.length){
      setHTML($('home-view'),`<div class="rl-nogames"><img src="${esc(backdrop({system:'menu'}))}" data-rl-scene alt="">
        <div><h1>Retro Library</h1><p>Добавьте игры на NAS, чтобы выбрать их для Apple TV.</p>
        <button class="rl-btn rl-primary" data-rl="add">${icon('plus')} Добавить файлы</button></div></div>`);
      return;
    }
    heroIndex%=featured.length;
    const g=featured[heroIndex],m=g.metadata||{},heroID=esc(g.path);
    const desc=m.description?.text;
    const wiki=publicSource(m.description?.url);
    // Keep Wikipedia excerpts and attribution together. Other artwork and text
    // are always read from the user's library, not from demo content.
    const credit=wiki ? `<a class="rl-credit" href="${esc(wiki)}" target="_blank" rel="noopener noreferrer">Wikipedia · CC BY-SA 4.0 · фрагмент</a>` : '';
    const heroFacts=[`<b>${esc(g.system)}</b>`,esc(m.year),esc(m.genre),
        m.players ? icon('users-round',18)+esc(m.players) : ''].filter(Boolean).join('<i></i>');
    const platforms=state.systems.map((system,k)=>{
      const count=games.filter(item=>item.system===system).length;
      return `<button class="rl-platform rl-hue-${k%12}" data-rl="system" data-system="${esc(system)}" title="${esc(system)}" aria-label="${esc(system)} · ${gameCount(count)}">
        <img src="${esc(backdrop({system}))}" data-rl-scene alt="">${platformIcon(system)}<small>${gameCount(count)}</small></button>`;
    }).join('');
    const pager=featured.length>1 ? `<div class="rl-slides">
        ${featured.map((it,index)=>`<button data-rl="slide" data-index="${index}" title="${esc(it.label)}" aria-label="${esc(it.label)}" aria-pressed="${index===heroIndex}"></button>`).join('')}
        <button data-rl="prev" aria-label="Предыдущая игра">${icon('chevron-left')}</button>
        <button data-rl="next" aria-label="Следующая игра">${icon('chevron-right')}</button></div>` : '';
    setHTML($('home-view'),`<div class="rl-hero">
      <div class="rl-scene">
        <img class="rl-banner" data-rl-scene src="${esc(backdrop(g))}" alt="">
        <img class="rl-keyart" data-rl-scene src="${esc(artURL('hero',g))}" alt="">
        <div class="rl-exhibit">${art(g)}</div>
      </div>
      <div class="rl-major">
        <div class="rl-kicker">Игра недели</div>
        <h1 class="${g.label.length>30?'rl-long':g.label.length>16?'rl-medium':''}" title="${esc(g.label)}">${esc(g.label)}</h1>
        <div class="rl-facts">${heroFacts}</div>
        ${desc ? `<p>${esc(desc)}</p>${credit}` : ''}
        <div class="rl-ctas"><button class="rl-btn rl-primary" data-rl="open" data-path="${heroID}">Открыть карточку ${icon('arrow-right')}</button>${favoriteBtn(g)}</div>
      </div>${pager}</div>
      <div class="rl-platforms">${platforms}</div>
      <div class="rl-recent"><h2>Недавно добавлены</h2><button data-rl="all">Вся библиотека ${icon('arrow-right',18)}</button></div>
      <div class="rl-cards">${recentGames.slice(0,6).map(card).join('')}</div>`);
  }
  function table(games) {
    const active=games.find(g=>g.path===focusedPath)||games[0];
    focusedPath=active.path;
    const preview=active.artwork ? [active.artwork[2],active.artwork[1]].filter(Boolean).map(path=>
        `<img loading="lazy" src="${esc(imageURL(path,active))}" alt="">`).join(''):'';
    const m=active.metadata||{};
    const facts=[['Разработчик',m.developer],['Издатель',m.publisher],['Игроки',m.players],
                 ['Язык',gameLanguage(active)],['Сохранения',active.save_count||null]].filter(([,v])=>v);
    return `<div class="rl-list">
      <div class="rl-table">
        <div class="rl-row rl-legend"><span>Игра</span><span>Платформа</span><span>Год</span><span>Жанр</span><span>Язык</span><span>Хранение</span></div>
        ${games.map(g=>`<div class="rl-row${active===g?' rl-focus':''}">
          <button class="rl-select" data-rl="${bulk?'mark':'preview'}" data-path="${esc(g.path)}" title="${esc(g.label)}" aria-pressed="${bulk?selection.has(g.path):active===g}">
            ${bulk?`<span class="rl-tick" aria-pressed="${selection.has(g.path)}">${icon('check',15)}</span>`:`<span class="rl-thumb">${art(g,true)}</span>`}
            <span>${esc(g.label)}</span>
          </button>
          <span>${esc(g.system)}</span><span>${esc(g.metadata?.year||'—')}</span>
          <span title="${esc(g.metadata?.genre)}">${esc(g.metadata?.genre||'—')}</span>
          <span>${esc(gameLanguage(g)||'—')}</span>${locationInfo(g)}${favoriteBtn(g)}
        </div>`).join('')}
      </div>
      <article class="rl-preview">
        <div class="rl-preview-land"><img data-rl-scene src="${esc(backdrop(active))}" alt="">
          <img data-rl-scene class="rl-keyart" src="${esc(artURL('hero',active))}" alt=""></div>
        <div class="rl-preview-top">${art(active)}
          <div class="rl-caption"><h2 title="${esc(active.label)}">${esc(active.label)}</h2>${favoriteBtn(active)}</div>
          <div class="rl-meta">${[active.system,m.year,m.genre].filter(Boolean).map(esc).join('<i></i>')}</div>
        </div>
        <div class="rl-preview-body">
          ${warning(active)}
          ${facts.map(([name,value])=>`<div class="rl-prop">${esc(name)}<b>${esc(value)}</b></div>`).join('')}
          ${preview?`<div class="rl-snaps">${preview}</div>`:''}
          <button class="rl-btn rl-primary" data-rl="open" data-path="${esc(active.path)}">Открыть карточку ${icon('arrow-right')}</button>
        </div>
      </article>
    </div>`;
  }


  function pages(count) {
    const max=Math.ceil(count/pageSize);
    if(!max)return '';
    const button=(p,label,more='')=>`<button data-rl="page" data-page="${p}" ${more} ${p<1||p>max?'disabled':''}>${label}</button>`;
    const items=[];
    let last=0;
    for(let n=1;n<=max;n++){
      if(max>7 && n!==1 && n!==max && Math.abs(page-n)>2) continue;
      if(last && n>last+1)items.push('…');
      items.push(button(n,n,n===page?'aria-current="page"':''));
      last=n;
    }
    return `<div class="rl-pager"><span id="result-count">${(page-1)*pageSize+1}–${Math.min(page*pageSize,count)} из ${gameCount(count)}</span>
      ${max>1?`<div>${button(page-1,icon('chevron-left',16),'aria-label="Предыдущая страница"')}${items.join('')}${button(page+1,icon('chevron-right',16),'aria-label="Следующая страница"')}</div>`:''}</div>`;
  }
  function metadataNotice() {
    const incomplete=state.games.filter(g=>['year','genre','developer','publisher'].some(k=>!g.metadata?.[k])).length;
    if(state.metadata_current)return 'Оформляем игры · осталось в очереди '+(state.metadata_queue||0);
    if(incomplete)return 'Неполные сведения · '+gameCount(incomplete);
    if(!state.games.length)return '';
    return 'Основные сведения заполнены · без описания '+state.games.filter(g=>!g.metadata?.description?.text).length;
  }
  function shelf() {
    const collection=catalog(), games=visible(collection);
    const favorites=selectedView==='favorites';
    page=Math.min(page,Math.max(1,Math.ceil(games.length/pageSize)));
    const slice=games.slice((page-1)*pageSize,page*pageSize);
    const counts=new Map();
    for(const g of collection) counts.set(g.system,(counts.get(g.system)||0)+1);
    const tvCount=collection.filter(g=>g.selected).length;
    const activeFilters=Object.values(filters).filter(Boolean).length;
    const filtered=activeFilters||selectedSystem||$('search').value;
    $('rl-shelf').classList.toggle('rl-bulk',bulk);
    setHTML($('collection-title'),(favorites?'Избранное':'Библиотека')+`<span>${collection.length}</span>`);
    setHTML($('rl-buttons'),bulk?
      `<button class="rl-btn" data-rl="bulk">Отмена</button>
       <button class="rl-btn" data-rl="remove" ${!selection.size||busy?'disabled':''}>${icon('list-checks',17)} Убрать из плейлистов</button>
       <button class="rl-btn rl-primary" data-rl="send" ${!selection.size||busy?'disabled':''}>${icon('monitor-up',17)} Добавить на Apple TV</button>` :
      `<span id="selected-count" title="Выбрано для синхронизации">${icon('monitor-check',19)} На Apple TV <b>${tvCount}</b></span>
       <button class="rl-btn" data-rl="sync">${icon('refresh-cw',18)} Синхронизировать</button>
       <button class="rl-btn rl-primary" data-rl="add">${icon('plus',20)} Добавить игру</button>`);
    setHTML($('system-tabs'),['',...state.systems].map(system=>
       `<button data-rl="system" data-system="${esc(system)}" aria-pressed="${selectedSystem===system}" aria-label="${esc(system||'Все игры')}">${esc(system||'Все игры')}${system ? ` <span>${counts.get(system)||0}</span>` : ''}</button>`).join(''));
    setHTML($('rl-view-tools'),`
      ${bulk?'':`<button class="rl-btn" data-rl="bulk">${icon('list-checks',17)} Выбрать</button>`}
      <button class="rl-btn" data-rl="filter">${icon('sliders-horizontal',17)} Фильтры${activeFilters?' · '+activeFilters:''}</button>
      <label class="rl-sort">${icon('arrow-down-wide-narrow',19)}${sortNames[sort]}${icon('chevron-down',15)}
        <select id="rl-sort" aria-label="Порядок сортировки">${Object.entries(sortNames).map(([v,n])=>
          `<option value="${v}" ${v===sort?'selected':''}>${n}</option>`).join('')}</select>
      </label>
      <div class="rl-switch" role="group" aria-label="Вид библиотеки">
        ${['grid','list'].map((m,n)=>`<button aria-label="${n?'Список':'Сетка'}" data-rl="layout" data-mode="${m}" aria-pressed="${m===layout}">${icon(n?'list':'layout-grid',19)}</button>`).join('')}
      </div>`);
    $('rl-tags').hidden=!filtered;
    setHTML($('rl-tags'),filtered?`<span>Найдено · ${gameCount(games.length)}</span>
      <button data-rl="clear">Сбросить фильтры ${icon('x',15)}</button>`:'');
    $('rl-batch').hidden=!bulk;
    if(bulk) {
      const current=new Set(games.map(g=>g.path));
      for(const path of selection)if(!current.has(path))selection.delete(path);
      setHTML($('rl-batch'),`<b>Выбрано · ${gameCount(selection.size)}</b>
        <button id="select-visible" data-rl="select">Выбрать все (${games.length})</button>
        <button id="deselect-visible" data-rl="deselect">Снять выбор</button>
        <p>Совместимые сохранения переносятся вместе с играми по настройкам. При удалении из плейлиста файлы остаются на NAS и Apple TV.</p>`);
    }
    const emptyMessage=filtered?'Нет игр по выбранным фильтрам':favorites?'Здесь будут игры, которые вы отметили сердцем':'В библиотеке пока нет игр';
    setHTML($('games'),!slice.length?
      `<div class="rl-empty">${icon(favorites?'heart':'library-big',42)}<h2>${emptyMessage}</h2>
       <button class="rl-btn" data-rl="${filtered?'clear':favorites?'all':'add'}">${filtered?'Сбросить фильтры':favorites?'В библиотеку':'Добавить игру'}</button></div>`:
      layout==='grid'?`<div class="rl-cards">${slice.map(card).join('')}</div>`:table(slice));
    setHTML($('rl-summary'),pages(games.length)+`<p id="metadata-status">${esc(metadataNotice())}</p>`);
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
    if(!changes.length){toast('Выбор уже сохранён');return;}
    if(selected&&!allowSelection(changes))return;
    if(!selected && !confirm('Исключить из плейлистов Apple TV ('+changes.length+')? Файлы и сохранения останутся на NAS и приставке.'))return;
    busy=true;
    try{
      await post('/api/selection',{paths:changes,selected});
      selection.clear();bulk=false;
      toast(selected ? 'Выбрано для Apple TV · '+gameCount(changes.length) : 'Отключена синхронизация · '+gameCount(changes.length));
      await refresh();
    }catch(error){toast(error.message)}
    finally{busy=false;render()}
  }
  function handleChange(event) {
    if(event.target.id==='rl-sort') {
      sort=event.target.value;page=1;focusedPath='';render();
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
      case 'page':page=Number(target.dataset.page);render();window.scrollTo(0,0);return;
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
  const record=state.backups[index],button=document.createElement('button');button.type='button';button.className='secondary backup-delete';button.textContent='Удалить';button.onclick=()=>{deleteBackupName=record.name;$('delete-backup-name').textContent=record.name;$('delete-backup-error').textContent='';$('delete-backup-dialog').showModal()};row.querySelector('.backup-actions').append(button);
 });
}
const baseRenderBackups=renderBackups;
renderBackups=function(){baseRenderBackups();attachBackupDeleteButtons()};

$('delete-backup-confirm').onclick=async()=>{try{$('delete-backup-confirm').disabled=true;await post('/api/backup/delete',{name:deleteBackupName});$('delete-backup-dialog').close();toast('Резервная копия удалена');await refresh()}catch(e){$('delete-backup-error').textContent=e.message}finally{$('delete-backup-confirm').disabled=false}};
