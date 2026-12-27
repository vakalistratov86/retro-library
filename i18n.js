'use strict';
// Served with the bundled dictionaries. The Russian source strings are also
// the fallback for an untranslated message. Never rewrite a server response.
window.RL = (() => {
  const {messages, ...views} = window.retroStrings;
  delete window.retroStrings;
  const en = Object.assign(Object.create(null), messages, ...Object.values(views));
  const options = ['auto', 'ru', 'en'];
  const keys = {ui:'retro-library.language', metadata:'retro-library.metadata-language'};
  const read = key => {
    try {
      const value = localStorage.getItem(keys[key]);
      if (options.includes(value)) return value;
    } catch { /* Storage is optional in private windows. */ }
    return 'auto';
  };
  let preference = read('ui'), metadataPreference = read('metadata');
  function language() {
    if (preference !== 'auto') return preference;
    const tags = navigator.languages?.length ? navigator.languages : [navigator.language];
    for (const tag of tags) {
      const code = String(tag).toLowerCase().split('-')[0];
      if (code === 'ru' || code === 'en') return code;
    }
    return 'en';
  }
  let lang = language();
  const locale = () => lang === 'ru' ? 'ru-RU' : 'en-US';
  function t(key, args) {
    const value = lang === 'en' ? (en[key] ?? key) : key;
    if (!args || typeof value !== 'string') return value;
    return value.replace(/\{(\w+)\}/g, (original, name) =>
      Object.hasOwn(args, name) ? String(args[name]) : original);
  }
  function date(value, options) {
    if (value == null || value === '') return '—';
    const instant = new Date(value);
    return Number.isNaN(instant.getTime()) ? '—' : instant.toLocaleString(locale(), options);
  }
  // Old archives and the API contain Russian diagnostics. Match only known
  // messages and their explicit parameters, never substrings in user content.
  const patterns = [], prefixes = [], suffixes = [];
  for (const source of Object.keys(messages)) {
    if (source.includes('{0}')) {
      const parts = source.split(/\{\d+\}/g).map(s=>s.replace(/[.*+?^\${}()|[\]\\]/g,'\\$&'));
      patterns.push([source,new RegExp('^'+parts.join('([\\s\\S]*?)')+'$')]);
    } else if (source.endsWith(' ')) prefixes.push(source);
    else if (source.startsWith(' ')) suffixes.push(source);
  }
  function msg(text, depth = 0) {
    if (lang === 'ru' || typeof text !== 'string' || !/[а-яё]/i.test(text) || depth > 3) return text;
    if (Object.hasOwn(en,text)) return t(text);
    for (const [source,pattern] of patterns) {
      const match = pattern.exec(text);
      if (match) return t(source,match.slice(1).map(s=>msg(s,depth+1)));
    }
    for (const prefix of prefixes) {
      if (text.startsWith(prefix)) return t(prefix)+msg(text.slice(prefix.length),depth+1);
    }
    for (const suffix of suffixes) {
      if (text.endsWith(suffix)) return text.slice(0,-suffix.length)+t(suffix);
    }
    return text;
  }
  function metadata(game) {
    const record = game?.metadata || {};
    const target = metadataPreference === 'auto' ? lang : metadataPreference;
    return {...record, ...record.translations?.[target]};
  }

  // Bind the static HTML once, before other scripts render the dynamic UI.
  // Updating text nodes preserves input values, child icons and event handlers.
  const bindings = [];
  function bind(node, attr) {
    const original = attr ? node.getAttribute(attr) : node.data;
    const key = original?.trim();
    if (!key || !Object.hasOwn(en,key)) return;
    bindings.push(() => {
      if (!node.isConnected) return;
      const translated = original.replace(key,()=>t(key));
      if (attr) node.setAttribute(attr,translated);
      else node.data = translated;
    });
  }
  const walker = document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) bind(walker.currentNode);
  for (const node of document.querySelectorAll('[title],[placeholder],[aria-label],[alt]')) {
    for (const attr of ['title','placeholder','aria-label','alt']) bind(node,attr);
  }
  function render(notify) {
    lang = language();
    document.documentElement.lang = lang;
    for (const update of bindings) update();
    if (notify) window.dispatchEvent(new CustomEvent('rl-language',{detail:{lang,metadataPreference}}));
  }
  function set(key,value) {
    if (!options.includes(value)) return;
    if (key === 'ui') preference = value;
    else metadataPreference = value;
    try { localStorage.setItem(keys[key],value); } catch { /* Keep in this tab. */ }
    render(true);
  }
  window.addEventListener('languagechange',()=>{ if (preference==='auto') render(true); });
  window.addEventListener('storage',e=>{
    if (e.key===keys.ui || e.key===keys.metadata || e.key===null) {
      preference=read('ui');
      metadataPreference=read('metadata');
      render(true);
    }
  });
  render(false);
  return Object.freeze({
    t, msg, date, metadata,
    get lang(){return lang;}, get locale(){return locale();},
    get preference(){return preference;}, get metadataPreference(){return metadataPreference;},
    setLanguage:value=>set('ui',value), setMetadataLanguage:value=>set('metadata',value)
  });
})();
