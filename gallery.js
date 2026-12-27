'use strict';
const themeGallery=(()=>{
 const dialog=$('gallery'), zoom=$('zoom'), grid=$('g-grid'), limit=6;
 let rows=[], favorites=new Set(), choice, page=0, onlyStars=false, embedded=false;
 let device={}, fresh=false, busy=false, loading=false, choose, issue='', checked='';
 const lookup=id=>rows.find(t=>t.id===id);
 const preview=t=>t?.preview?'/theme-preview/'+encodeURIComponent(t.id)+'?v='+encodeURIComponent(t.preview):'';
 const online=()=>fresh&&state?.online;

 // Only the last device report identifies the active theme. A selected
 // catalog card or a queued installation may describe a different theme.
 function summary(info,catalog=rows){
  const current=catalog.find(t=>t.id===info.theme);
  return {
   name:current?.name||(info.theme==='original'?'Исходная':info.theme),
   preview:preview(current),
   profile:info.profiles?.find(p=>p.id===info.active)?.name||(info.checked?'Свои настройки':'Не определён')
  };
 }
 async function cachedSummary(){
  const info=await post('/api/profiles/list');
  if(!info.theme||info.theme==='original'||lookup(info.theme))return summary(info);
  const data=await fetch('/api/themes').then(r=>r.json()).catch(()=>({}));
  return summary(info,data.themes||[]);
 }

 function picture(img,t){
  const url=t&&preview(t);
  if(!url){img.hidden=true;img.removeAttribute('src');return}
  if(img.getAttribute('src')===url&&!img.hidden)return;
  img.hidden=false;
  img.onerror=()=>{img.alt='Превью недоступно';if(img.id==='tcurrent')img.hidden=true};
  img.src=url;
 }

 function status(info,isFresh,working){
  device=info;fresh=isFresh;busy=working;
  const current=lookup(device.theme);
  const report=summary(info);
  $('tname').textContent=report.name||'Нет данных';
  $('tstatus').textContent=device.themeQueued?'Ждёт подключения · '+device.queuedTheme:
    !device.theme?'Обновите данные':online()?'На Apple TV':'При последней проверке';
  $('tstatus').className=device.themeQueued?'waiting':online()?'':'idle';
  $('theme-restore').hidden=!device.themeBase||device.theme==='original'||device.themeQueued;
  $('theme-restore').disabled=busy||!online();
  $('theme-restore').title=online()?'':'Откройте RetroArch и обновите данные Apple TV';
  $('theme-cancel').hidden=!device.themeQueued;
  $('theme-cancel').disabled=busy;
  $('catalog-total').textContent=loading?'…':rows.length;
  picture($('tcurrent'),current);
  if(Object.hasOwn(info,'theme'))window.managedUI?.applyThemePreview(report);
  if(dialog.open)render();
 }

 function actions(){
  const item=lookup(choice),same=device.theme===choice;
  for(const id of ['apply','zoomapply']){
   $(id).disabled=!item||busy||loading||!device.theme||!!device.themeQueued;
   $(id).textContent=device.themeQueued?'В очереди':!item?'Выбрать тему':
     !online()?'При подключении':same?'Проверить файлы':'Выбрать тему';
  }
  $('large').disabled=!item||!preview(item);
  const note=issue||(device.themeQueued?'В очереди «'+device.queuedTheme+'». Для смены темы отмените установку.':
   embedded?'':'Тема меняет только оформление RetroArch на Apple TV.');
  $('g-note').hidden=!note;$('g-note').textContent=note;
 }

 function select(id){
  choice=id;
  for(const b of grid.querySelectorAll('.pick')){
   const yes=b.dataset.id===choice;
   b.setAttribute('aria-pressed',String(yes));
   b.parentElement.classList.toggle('chosen',yes);
   b.querySelector('.mark').hidden=!yes;
  }
  actions();
 }

 async function star(id,button){
  button.disabled=true;
  try{
   const result=await post('/api/themes/favorite',{id,starred:!favorites.has(id)});
   favorites=new Set(result.favorites);
   if(onlyStars)render();
   else{
    button.setAttribute('aria-pressed',String(favorites.has(id)));
    button.textContent=favorites.has(id)?'★':'☆';
   }
  }catch(e){issue=e.message;actions()}
  finally{button.disabled=false}
 }

 function render(){
  const normalize=s=>s.trim().toLowerCase().replaceAll('ё','е');
  const term=normalize($('query').value),style=$('style').value;
  const filtered=rows.filter(t=>normalize(t.name).includes(term)&&(!style||style===t.style)&&(!onlyStars||favorites.has(t.id)));
  const pages=Math.ceil(filtered.length/limit);
  page=Math.max(0,Math.min(pages-1,page));
  const shown=filtered.slice(page*limit,(page+1)*limit);
  if(!shown.some(t=>t.id===choice))choice=shown[0]?.id;
  $('g-count').textContent=filtered.length;
  $('range').textContent=filtered.length?(page*limit+1)+'–'+(page*limit+shown.length)+' из '+filtered.length:'0 из '+rows.length;
  grid.replaceChildren();
  for(const item of shown){
   const el=document.createElement('article');
   el.className='gc';
   el.innerHTML='<button class="pick"><img alt=""><span class="g-caption"><b></b><small></small></span><span class="inuse"></span><span class="mark" aria-hidden="true">✓</span></button><button class="star"></button>';
   const b=el.querySelector('.pick'),fav=el.querySelector('.star'),tag=el.querySelector('.inuse');
   b.dataset.id=item.id;
   const title=b.querySelector('b');
   title.textContent=title.title=item.name;
   b.querySelector('small').textContent=item.style+' · '+item.font;
   tag.hidden=device.theme!==item.id;
   tag.textContent=online()?'На Apple TV':'При проверке';
   picture(b.querySelector('img'),item);
   b.onclick=()=>select(item.id);
   b.ondblclick=showPreview;
   fav.setAttribute('aria-label','Избранное · '+item.name);
   fav.setAttribute('aria-pressed',String(favorites.has(item.id)));
   fav.textContent=favorites.has(item.id)?'★':'☆';
   fav.onclick=()=>star(item.id,fav);
   grid.appendChild(el);
  }
  if(!rows.length){
   const empty=document.createElement('div');
   empty.className='noitems';
   empty.textContent=loading?'Получаем каталог…':'В каталоге пока нет тем. Попробуйте обновить его позже.';
   grid.append(empty);
  }else if(!shown.length){
   grid.innerHTML='<div class="noitems">Нет тем по выбранным условиям<button id="reset" class="secondary">Сбросить фильтры</button></div>';
   $('reset').onclick=()=>{$('query').value=$('style').value='';onlyStars=false;filter()};
  }
  grid.scrollTop=0;
  $('paging').replaceChildren();
  function pageButton(text,index,aria){
   const b=document.createElement('button');
   b.textContent=text;b.setAttribute('aria-label',aria);b.disabled=index<0||index>=pages;
   if(index===page)b.setAttribute('aria-current','page');
   b.onclick=()=>{page=index;render()};$('paging').appendChild(b);
  }
  if(pages>1){
   pageButton('‹',page-1,'Предыдущая страница');
   const start=Math.min(Math.max(0,page-1),Math.max(pages-3,0));
   for(let i=start;i<Math.min(pages,start+3);i++)pageButton(String(i+1),i,'Страница '+(i+1));
   pageButton('›',page+1,'Следующая страница');
  }
  select(choice);
 }

 function filter(){
  page=0;
  $('faves').setAttribute('aria-pressed',String(onlyStars));
  $('faves').textContent=(onlyStars?'★':'☆')+' Избранное';
  render();
 }

 async function load(force=false){
  if(loading)return;
  loading=true;
  $('reload-themes').disabled=true;
  if(force)$('reload-themes').textContent='Загрузка…';
  actions();
  try{
   const data=force?await post('/api/themes/refresh'):await (await fetch('/api/themes')).json();
   if(!data.themes)throw Error(data.error||'Нет данных каталога');
   rows=data.themes;
   issue=data.error||'';
   checked=data.checked;
   favorites=new Set(data.favorites);
   const style=$('style').value;
   $('style').replaceChildren(new Option('Все стили',''));
   for(const name of new Set(rows.map(t=>t.style)))$('style').add(new Option(name,name));
   if(rows.some(t=>t.style===style))$('style').value=style;
   $('reload-themes').title='Обновить каталог · Последняя проверка '+date(checked);
  }catch(e){issue=e.message}
  finally{
   loading=false;$('reload-themes').disabled=false;$('reload-themes').textContent='Обновить каталог';
   status(device,fresh,busy);
  }
 }

 function showPreview(){
  const item=lookup(choice);
  if(!item||!preview(item))return;
  picture($('zoomphoto'),item);
  $('zoomtitle').textContent=item.name;
  $('mg-theme-info').textContent=[item.style,item.font,item.version,item.wallpapers?'Фоны для плейлистов':'',item.cards?'Карточки игр':''].filter(Boolean).join(' · ');
  zoom.showModal();
 }
 function ask(){
  if($('apply').disabled)return;
  const item=lookup(choice);
  zoom.close();
  if(!embedded)dialog.close();
  choose(item);
 }
 $('theme-restore').onclick=()=>choose({id:'original',name:'Исходная'});
 $('query').oninput=filter;$('style').onchange=filter;
 $('faves').onclick=()=>{onlyStars=!onlyStars;filter()};
 $('large').onclick=showPreview;$('back').onclick=()=>zoom.close();
 $('apply').onclick=$('zoomapply').onclick=ask;
 $('reload-themes').onclick=()=>load(true);
 for(const d of [dialog,zoom])d.querySelector('.gx').onclick=()=>d.close();
 $('zoomphoto').insertAdjacentHTML('afterend','<p id="mg-theme-info"></p>');
 function init(){
  $('query').value=$('style').value='';onlyStars=false;choice=device.theme;
  page=Math.max(0,Math.floor(rows.findIndex(t=>t.id===choice)/limit));
  $('faves').setAttribute('aria-pressed','false');$('faves').textContent='☆ Избранное';
  render();
 }
 $('browse').onclick=()=>{
  init();dialog.showModal();load();
 };
 function embed(open){
  if(embedded===open)return;
  if(zoom.open)zoom.close();
  if(dialog.open)dialog.close();
  embedded=open;
  dialog.classList.toggle('mg-inline',open);
  if(open){init();dialog.show()}
 }
 return {load,status,embed,cachedSummary,onChoose:cb=>{choose=cb}};
})();
