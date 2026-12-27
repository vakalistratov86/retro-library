'use strict';
// Browser-independent regression tests. Run with node --test scripts/test_i18n.cjs.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {join} = require('node:path');
const vm = require('node:vm');

const read = file=>readFileSync(join(__dirname,'..',file),'utf8');
const catalogs = Object.fromEntries(['messages','interface','games','manage'].map(
  key=>[key,JSON.parse(read('locales/'+key+'.json'))]));

function browser(languages,store=new Map()) {
  const events = {};
  const window = {
    retroStrings:catalogs,
    addEventListener(name,fn){events[name]=fn;},
    dispatchEvent(evt){events[evt.type]?.(evt);}
  };
  const title={data:'  Библиотека ',isConnected:true};
  const input={isConnected:true,placeholder:'Найти игру',value:'Demo',
    getAttribute(k){return this[k];},setAttribute(k,v){this[k]=v;}};
  const document={
    documentElement:{},
    createTreeWalker(){return {nextNode(){if(this.currentNode)return null;return this.currentNode=title;}};},
    querySelectorAll(){return [input];}
  };
  const context = {
    window,document,navigator:{languages},NodeFilter:{SHOW_TEXT:4},
    CustomEvent:class {constructor(type,options){this.type=type;this.detail=options.detail;}},
    localStorage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)}
  };
  vm.runInNewContext(read('i18n.js'),context);
  return {api:window.RL,events,document,title,input};
}

test('first supported browser language and independent persistent preferences',()=>{
  const store=new Map();
  const {api,document,events,title,input}=browser(['de-DE','ru-RU','en-US'],store);
  assert.equal(api.lang,'ru');
  const changes=[];
  events['rl-language']=e=>changes.push(e.detail.lang);
  api.setLanguage('en');
  assert.equal(document.documentElement.lang,'en');
  assert.equal(title.data,'  Library ');
  assert.equal(input.placeholder,'Find a game');
  assert.equal(input.value,'Demo');
  api.setMetadataLanguage('ru');
  const other=browser(['ru'],store).api;
  assert.equal(other.lang,'en');
  assert.equal(other.metadataPreference,'ru');
  api.setLanguage('invalid');
  api.setLanguage('auto');
  assert.deepEqual(changes,['en','en','ru']);
  assert.equal(title.data,'  Библиотека ');
  assert.equal(input.placeholder,'Найти игру');
  assert.equal(browser(['ja-JP']).api.lang,'en');
  assert.equal(browser(['en-GB','ru']).api.locale,'en-US');
});

test('blocked storage keeps language functional in the current tab',()=>{
  const blocked=()=>{throw new Error('Storage disabled');};
  const {api}=browser(['en'],{get:blocked,set:blocked});
  api.setLanguage('ru');
  assert.equal(api.locale,'ru-RU');
  assert.equal(api.date(null),'—');
});

test('keep the original description and credits when a translation is missing',()=>{
  const {api}=browser(['ru']);
  const game={metadata:{description:{text:'Описание',url:'ru'},genre:'Экшен',
    translations:{en:{description:{text:'Description',url:'en'},genre:'Action'}}}};
  const before=JSON.stringify(game);
  api.setMetadataLanguage('en');
  assert.equal(api.metadata(game).description.url,'en');
  assert.equal(api.lang,'ru');
  api.setLanguage('en');
  api.setMetadataLanguage('ru');
  assert.equal(api.metadata(game).description.text,'Описание');
  api.setMetadataLanguage('auto');
  assert.equal(api.metadata(game).genre,'Action');
  assert.equal(api.metadata({metadata:{genre:'Custom'}}).genre,'Custom');
  assert.equal(JSON.stringify(game),before);
});

test('translate structured events, nested errors and built-in themes only for display',()=>{
  const {api}=browser(['en']);
  assert.equal(api.msg('Проверена тема «Ночной эфир», файлов: 42'),'Theme verified: “Night Air”. Files: 42');
  assert.equal(api.msg('Ошибка синхронизации: Игра не найдена'),'Sync error: Game not found');
  assert.equal(api.msg('Ошибка восстановления: Версия не найдена'),'Restore error: Version not found');
  assert.equal(api.msg('Моя игра / Библиотека.zip'),'Моя игра / Библиотека.zip');
  assert.equal(api.t('Конфликтов: {count}',{count:4}),'Conflicts: 4');
  api.setLanguage('ru');
  assert.equal(api.msg('Игра не найдена'),'Игра не найдена');
});
