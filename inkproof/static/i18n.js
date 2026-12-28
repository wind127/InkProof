'use strict';

// Store only language choices. A blocked storage API must not prevent pairing or review.
const i18n = (() => {
  const key = 'inkproof.languages';
  const languages = ['zh-CN', 'en'];
  let ui = 'auto', output = '';
  try {
    const saved = JSON.parse(localStorage.getItem(key));
    if (languages.includes(saved?.ui)) ui = saved.ui;
    if ([...languages, 'interface'].includes(saved?.output)) output = saved.output;
  } catch { /* Keep defaults for this page. */ }

  function browserLocale() {
    for (const tag of [...(navigator.languages || []), navigator.language]) {
      const base = tag?.toLowerCase().split('-')[0];
      if (base === 'zh') return 'zh-CN';
      if (base === 'en') return 'en';
    }
    return 'en';
  }

  let locale = ui === 'auto' ? browserLocale() : ui;
  return {
    get ui() { return ui; },
    get locale() { return locale; },
    get output() { return output; },
    // An unset preference preserves the existing workspace / direct-mode defaults.
    get reviewLanguage() { return output === 'interface' ? locale : output; },
    serverText(value) { return locale === 'en' ? serverTextEn(value) : value; },
    save(nextUI, nextOutput) {
      ui = languages.includes(nextUI) ? nextUI : 'auto';
      output = [...languages, 'interface'].includes(nextOutput) ? nextOutput : '';
      locale = ui === 'auto' ? browserLocale() : ui;
      try {
        localStorage.setItem(key, JSON.stringify({ui, output}));
        return true;
      } catch { return false; }
    },
  };
})();

function tr(zh, en) {
  return i18n.locale === 'en' ? en : zh;
}
