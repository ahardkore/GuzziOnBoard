/* Shared HTML-escaping helper for browser UI modules. */
(() => {
  'use strict';

  const ENTITIES = {
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  };

  function gobEscapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, (c) => ENTITIES[c]);
  }

  globalThis.gobEscapeHtml = gobEscapeHtml;
})();
