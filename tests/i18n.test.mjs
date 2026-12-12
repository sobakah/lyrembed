// The page's translations (lyrembed/static/i18n.js). Run by pytest through
// test_page_scripts, or directly: node --test tests/i18n.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';

// The module reads its catalogue once, when it loads: a copy of it per page.
let copies = 0;
async function load(content) {
  globalThis.document = { getElementById: () => (content === null ? null : { textContent: content }) };
  copies += 1;
  return import(`../lyrembed/static/i18n.js?${copies}`);
}

test('translates with the catalogue in the page', async () => {
  const { language, tr, trn } = await load(JSON.stringify({
    language: 'de', messages: { 'Open {name}': ['{name} öffnen'], '{n} track': ['{n} Titel', '{n} Titel (viele)'] },
    plural: Array.from({ length: 200 }, (_, n) => (n === 1 ? 0 : 1)),
  }));
  assert.equal(language, 'de');
  assert.equal(tr('Open {name}', { name: 'A' }), 'A öffnen');
  assert.equal(trn('{n} track', '{n} tracks', 1), '1 Titel');
  assert.equal(trn('{n} track', '{n} tracks', 302), '302 Titel (viele)');
  assert.equal(tr('Not in it'), 'Not in it');
});

test('is in English when an older lyrembed serves the page after an update', async () => {
  for (const content of ['@catalogue@', null]) {
    const { language, tr, trn } = await load(content);
    assert.equal(language, 'en');
    assert.equal(tr('Open {name}', { name: 'A' }), 'Open A');
    assert.equal(trn('{n} track', '{n} tracks', 1), '1 track');
    assert.equal(trn('{n} track', '{n} tracks', 250), '250 tracks');
  }
});
