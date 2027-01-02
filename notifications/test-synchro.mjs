// Tests des appareils reliés, lancés avec test.mjs.
import {test} from "node:test";
import assert from "node:assert/strict";
import {Synchro} from "./synchro.js";
import {DatabaseSync} from "node:sqlite";

const T = Date.parse("2027-01-02T12:00Z"), appareil = n => String(n).repeat(32);
function groupe(){
  const base = new DatabaseSync(":memory:");
  const s = new Synchro({exec:(requete, ...valeurs) => { const lignes = base.prepare(requete).all(...valeurs); return {toArray:() => lignes}; }});
  const appelle = (action, demande, quand = T) => s.repond(action, demande, quand);
  const echange = (cle, n, rev, changements, quand) => appelle("POST /synchro", {cle, appareil:appareil(n), rev, changements}, quand);
  return {appelle, echange};
}

test("appareils reliés : un code sert une fois, dix minutes", () => {
  const {appelle, echange} = groupe(), [, {cle, code}] = appelle("POST /liaison", {});
  echange(cle, 1, 0, {}); // l'appli n'affiche le code qu'après ce premier échange
  assert.match(code, /^\d{8}$/);
  assert.equal(appelle("POST /liaison/code", {code:"abc"})[0], 404);
  assert.deepEqual(appelle("POST /liaison/code", {code}), [200, {cle}]);
  assert.equal(appelle("POST /liaison/code", {code})[0], 404);
  const autre = appelle("POST /liaison", {cle})[1];
  assert.equal(autre.cle, cle);
  assert.equal(appelle("POST /liaison/code", {code:autre.code}, T + 11 * 60000)[0], 404);
});

test("appareils reliés : impossible de deviner un code", () => {
  const {appelle} = groupe(), {code} = appelle("POST /liaison", {})[1];
  for(let i=0; i<60; i++) appelle("POST /liaison/code", {code:"x"});
  assert.equal(appelle("POST /liaison/code", {code})[0], 429);
});

test("appareils reliés : chacun reçoit ce que l'autre a changé", () => {
  const {appelle, echange} = groupe(), {cle} = appelle("POST /liaison", {})[1];
  assert.deepEqual(echange(cle, 1, 0, {"t:rugby::Ulster":1, "r:hideScores":false}), [200, {rev:1, entrees:{"t:rugby::Ulster":1, "r:hideScores":false}, appareils:1}]);
  assert.equal(echange(cle, 2, 0, {"h:canal":1})[1].appareils, 2);
  assert.deepEqual(echange(cle, 1, 1, {})[1].entrees, {"h:canal":1});
  assert.deepEqual(echange(cle, 1, 2, {"t:rugby::Ulster":null})[1].entrees, {"t:rugby::Ulster":null});
  assert.deepEqual(echange(cle, 2, 2, {})[1], {rev:3, entrees:{"t:rugby::Ulster":null}, appareils:2});
  assert.deepEqual(echange(cle, 2, 3, {"t:<img>":1, "z:x":1, "t:trop":"x".repeat(3000)})[1], {rev:3, entrees:{}, appareils:2});
});

test("appareils reliés : clé inconnue, départs et oubli", () => {
  const {appelle, echange} = groupe(), {cle} = appelle("POST /liaison", {})[1];
  assert.equal(echange(appareil(9), 1, 0, {})[0], 410);
  assert.equal(echange("x", 1, 0, {})[0], 400);
  echange(cle, 1, 0, {"h:canal":1}); echange(cle, 2, 0, {});
  appelle("DELETE /synchro", {cle, appareil:appareil(1)});
  assert.equal(echange(cle, 2, 0, {})[0], 200);
  appelle("DELETE /synchro", {cle, appareil:appareil(2)});
  assert.equal(echange(cle, 2, 0, {})[0], 410);
  const ancien = appelle("POST /liaison", {})[1].cle;
  echange(ancien, 1, 0, {});
  appelle("POST /liaison", {}, T + 401 * 86400000);
  assert.equal(echange(ancien, 1, 0, {}, T + 401 * 86400000)[0], 410);
});
