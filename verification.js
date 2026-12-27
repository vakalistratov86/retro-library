'use strict';
// A selected title, a matching file and a working core are three different facts.
function playlistPath(g){return 'playlists/'+state.platforms[g.system]+'.lpl'}
function gameBadge(g){
 const s=gameState(g);
 if(s==='present')return '<span class="pill present">Файлы на ТВ</span>';
 return pill(s);
}
function gameWarning(g){
 if(g.compatibility==='unsupported')return '<div class="game-warning">Ядро недоступно</div>';
 if(g.requires_ecwolf)return '<div class="game-warning">Требуется ECWolf</div>';
 if(g.selected&&state.files[playlistPath(g)]?.state==='conflict')return '<div class="game-warning">Плейлист отличается</div>';
 return '';
}
function allowSelection(paths){
 const risky=state.games.filter(g=>paths.includes(g.path)&&
  (g.compatibility==='unsupported'||g.requires_ecwolf||g.missing_files?.length));
 if(!risky.length)return true;
 const list=risky.slice(0,5).map(g=>g.label+' — '+(g.missing_files?.length?'неполный комплект на NAS':g.compatibility_reason));
 return confirm('Игры, требующие внимания ('+risky.length+')\n\n'+list.join('\n')+'\n\nВыбрать для синхронизации? Неполные наборы не отправляются.');
}
function evidence(f){
 if(!f)return '';
 if(f.verification==='sha256')return 'SHA-256 · '+date(f.verified_at);
 if(f.verification==='size')return 'Только размер';
 if(f.state==='conflict'&&f.size!==f.remote_size)return 'Разный размер';
 return '';
}
function fileStatus(f){
 const note=evidence(f);
 return pill(f.state)+(note?'<small class="proof">'+escapeHTML(note)+'</small>':'');
}
function renderReadiness(g){
 const ps=state.files[playlistPath(g)]?.state;
 const st=gameState(g), paths=[g.path,...g.dependencies];
 const value=st==='present'?'На Apple TV · '+paths.length+' из '+paths.length:states[st];
 const rows=[
  ['Синхронизация',g.selected?'Включена':'Отключена. Файлы на ТВ могут сохраниться.'],
  ['Файлы',g.missing_files?.length?'Проблем на NAS: '+g.missing_files.length:value],
  ['Плейлист',!g.selected?'Игра исключена из плана':ps==='present'?'Совпадает с планом':ps==='conflict'?'Отличается · откройте «BIOS и файлы»':states[ps]||'Не проверено'],
  ['Ядро',g.core_name&&g.core_name!=='DETECT'?g.core_name:'Не указано'],
  ['Совместимость',g.compatibility_reason]
 ];
 $('game-readiness').innerHTML=rows.map(([k,v])=>'<p><strong>'+k+'</strong><span>'+escapeHTML(v)+'</span></p>').join('');
 $('game-files').innerHTML=paths.map(p=>{
  const missing=g.missing_files?.includes(p);
  const item=missing?{state:'blocked'}:g.selected?state.files[p]:null;
  return '<li><span>'+escapeHTML(p)+'</span>'+fileStatus(item||{state:g.selected?'unknown':'disabled'})+'</li>';
 }).join('');
 $('verify-game').hidden=!g.selected;
 renderVerification();
}
function renderVerification(){
 const v=state.verification;
 const busy=v?.phase==='running';
 $('verify-all').disabled=busy;
 $('verify-game').disabled=busy;
 for(const id of ['verify-status','game-verification']){
  const box=$(id);
  box.hidden=!v||(id==='game-verification'&&v.path!==detailPath);
  if(box.hidden)continue;
  const name=v.path?state.games.find(g=>g.path===v.path)?.label||v.path:'Вся синхронизация';
  const lines=[name+' · '+(busy?'Проверено '+v.done+' из '+v.total:
    v.phase==='error'?'Ошибка проверки. '+v.error:'Результат проверки от '+date(v.checked)+' · Совпало по SHA-256 '+v.done+' из '+v.total)];
  if(busy&&v.current)lines.push(v.current);
  if(v.problems?.length){
   lines.push('Нет файла или есть отличия',...v.problems.slice(0,8));
   if(v.problems.length>8)lines.push('Другие файлы видны в таблице ниже.');
  }
  box.textContent=lines.join('\n');
  box.classList.toggle('has-issue',v.phase==='error'||Boolean(v.problems?.length));
 }
}
async function verify(path){
 try{
  $('verify-game').disabled=$('verify-all').disabled=true;
  await post('/api/verify',{path});
  await refresh();
 }catch(e){renderVerification();toast(e.message)}
}
$('verify-all').onclick=()=>verify('');
$('verify-game').onclick=()=>verify(detailPath);

function renderPlaylistIssues(){
 const issues=Object.entries(state.files).filter(([p,f])=>p.startsWith('playlists/')&&p.endsWith('.lpl')&&f.state==='conflict');
 const panel=$('playlist-issues');
 panel.hidden=!issues.length;
 if(!issues.length)return;
 panel.innerHTML='<h2>Плейлисты с отличиями</h2>'+issues.map(([p])=>
  '<div><strong>'+escapeHTML(p.split('/').pop())+'</strong><button class="secondary" data-list="'+escapeHTML(p)+'">Сравнить версии</button></div>').join('');
 for(const b of panel.querySelectorAll('button'))b.onclick=()=>comparePlaylist(b.dataset.list);
}
let currentPreview=null, previewId=0;
const dialog=$('playlist-dialog');
const apply=$('playlist-apply');
$('playlist-cancel').onclick=()=>dialog.close();
dialog.onclose=()=>{previewId++;currentPreview=null};
async function comparePlaylist(path){
 const id=++previewId;
 currentPreview=null;
 apply.disabled=true;
 $('playlist-heading').textContent=path.split('/').pop();
 $('playlist-summary').textContent='Сравниваем с выбранными играми на NAS и проверяем файлы на Apple TV…';
 $('playlist-diff').replaceChildren();
 $('playlist-message').textContent='';
 dialog.showModal();
 try{
  const p=await post('/api/playlists/preview',{path});
  if(id!==previewId)return;
  currentPreview=p;
  $('playlist-summary').textContent='Игр на Apple TV — '+p.device_count+'. После замены — '+p.nas_count+'.';
  const groups={added:'Добавятся',removed:'Исчезнут из плейлиста',changed:'Изменятся',settings:'Настройки',blocked:'Проблемы с файлами'};
  for(const [key,title] of Object.entries(groups)){
   if(!p[key].length)continue;
   const group=document.createElement('details'), summary=document.createElement('summary'), list=document.createElement('ul');
   summary.textContent=title+' ('+p[key+'_count']+')';
   group.open=true;
   for(const text of p[key]){
    const li=document.createElement('li');
    li.textContent=text;list.append(li);
   }
   if(p[key+'_count']>p[key].length){
    const more=document.createElement('li');more.textContent='Показаны первые '+p[key].length;list.append(more);
   }
   group.append(summary,list);
   $('playlist-diff').append(group);
  }
  const incompatible=state.games.filter(g=>g.selected&&playlistPath(g)===path&&g.compatibility==='unsupported');
  if(incompatible.length){
   const notice=document.createElement('p');
   notice.className='game-warning';
   notice.textContent='Недоступное ядро у игр: '+incompatible.map(g=>g.label).join(', ')+'. Замена плейлиста не устанавливает ядро.';
   $('playlist-diff').append(notice);
  }
  $('playlist-message').textContent=p.blocked_count?'Устраните проблемы с файлами перед заменой.':
   p.can_apply?'На Apple TV изменится только этот плейлист. Прежняя версия сохранится на NAS. Файлы игр останутся на месте.':'Замена не требуется.';
  apply.disabled=!p.can_apply;
 }catch(e){
  if(id===previewId)$('playlist-summary').textContent=e.message;
 }
}
apply.onclick=async()=>{
 if(!currentPreview||apply.disabled)return;
 const {path,token}=currentPreview;
 const id=previewId;
 apply.disabled=true;
 $('playlist-cancel').disabled=true;
 dialog.querySelector('.close').disabled=true;
 dialog.oncancel=e=>e.preventDefault();
 $('playlist-message').textContent='Сохраняем предыдущую версию и проверяем плейлист…';
 try{
  await post('/api/playlists/resolve',{path,token});
  dialog.close();
  toast('Плейлист заменён. Предыдущая версия сохранена на NAS.');
  await refresh();
 }catch(e){
  if(id===previewId)$('playlist-message').textContent=e.message+' Закройте окно и повторите сравнение.';
 }finally{
  dialog.oncancel=null;
  $('playlist-cancel').disabled=false;
  dialog.querySelector('.close').disabled=false;
 }
};
