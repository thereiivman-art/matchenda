// node construire.mjs && node --test test.mjs
import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {actionsALancer, aEnvoyer, aParis, depuisParis, fenetre, jourDe, nettoie, resumesAEnvoyer} from "./choix.js";
import {chiffre, depuisBase64url, versBase64url} from "./push.js";
import {compOf, oneLine} from "./partage.js";
import {Synchro} from "./synchro.js";
import {DatabaseSync} from "node:sqlite";

const match = (id, plus) => ({id, sport:"rugby", competition:"top14", title:"Stade Toulousain – RC Toulon (J14)", date:"2027-01-02", time:"21:05", status:"upcoming", ...plus});
const regles = plus => nettoie({delais:[15], equipes:["rugby::Stade Toulousain"], ...plus});
const a = (date, heure) => depuisParis(date, heure);

test("heures de Paris, été et hiver", () => {
  assert.equal(new Date(a("2027-01-02", "21:05")).toISOString(), "2027-01-02T20:05:00.000Z");
  assert.equal(new Date(a("2027-07-02", "21:05")).toISOString(), "2027-07-02T19:05:00.000Z");
  assert.equal(aParis(a("2027-03-28", "04:00")), "2027-03-28 04:00"); // nuit du changement d'heure
});

test("rappel d'une équipe suivie, au bon moment seulement", () => {
  const e = [match("m1")], r = regles();
  assert.equal(aEnvoyer(e, r, a("2027-01-02", "20:49")).length, 0);
  assert.deepEqual(aEnvoyer(e, r, a("2027-01-02", "20:50")), [{cles:[`m1|15|${a("2027-01-02", "21:05")}`], titre:"Stade Toulousain – RC Toulon", corps:"Dans 15 min, à 21:05 sur CANAL+ (Top 14)", id:"m1"}]);
  assert.equal(aEnvoyer(e, r, a("2027-01-02", "21:00")).length, 0);
  assert.equal(aEnvoyer([match("m1", {title:"RC Vannes – Racing 92"})], r, a("2027-01-02", "20:50")).length, 0);
  assert.equal(aEnvoyer([match("m1", {time:"--:--"})], r, a("2027-01-02", "20:50")).length, 0);
});

test("un horaire modifié redonne un rappel", () => {
  const avant = aEnvoyer([match("m1")], regles(), a("2027-01-02", "20:50"))[0];
  const apres = aEnvoyer([match("m1", {time:"21:30"})], regles(), a("2027-01-02", "21:15"))[0];
  assert.notDeepEqual(avant.cles, apres.cles);
});

test("volley : une équipe suivie dans une poule sans matchs publiés", () => {
  const e = {id:"p", sport:"volley", competition:"jo-volley", title:"JO 2028 — Volley, poules", date:"2028-07-15", time:"18:00", status:"upcoming", athletes:["France", "Pologne"]};
  assert.equal(aEnvoyer([e], regles({equipes:["volley::France"]}), a("2028-07-15", "17:45")).length, 1);
  assert.equal(aEnvoyer([e], regles({equipes:["volley::Italie"]}), a("2028-07-15", "17:45")).length, 0);
});

test("matchs à ne pas manquer, compétition choisie, compétition coupée", () => {
  const h = a("2027-01-02", "20:50"), e = [match("m1", {title:"RC Vannes – Racing 92", important:true})];
  assert.equal(aEnvoyer(e, regles({importants:true}), h).length, 1);
  assert.equal(aEnvoyer(e, regles({competitions:["rugby::top14"]}), h).length, 1);
  assert.equal(aEnvoyer(e, regles({importants:true, coupees:["rugby::top14"]}), h).length, 0);
});

test("nageur suivi : ses courses seulement", () => {
  const course = (id, plus) => ({id, sport:"natation", competition:"jo-natation", title:"JO 2028 — Natation, finales", date:"2028-07-24", time:"03:00", status:"upcoming", ...plus});
  const e = [course("a", {athletes:["Léon Marchand"]}), course("b", {athletes:["Maxime Grousset"]}), course("c")];
  assert.deepEqual(aEnvoyer(e, regles({equipes:["natation::Léon Marchand"]}), a("2028-07-24", "02:45")).map(m => m.id), ["a"]);
});

test("Moto2 seulement, ou la catégorie d'un pilote suivi", () => {
  const h = a("2027-03-07", "08:50"), course = (competition, important) => ({id:competition, sport:"moto", competition, title:"Moto — Course, GP : Thaïlande", date:"2027-03-07", time:"09:00", status:"upcoming", important});
  const e = [course("motogp", true), course("moto2", false), course("moto3", false)], ids = r => aEnvoyer(e, regles({importants:true, ...r}), h).map(m => m.id);
  assert.deepEqual(ids({}), ["motogp"]);
  assert.deepEqual(ids({competitions:["moto::moto2"]}), ["moto2"]);
  assert.deepEqual(ids({pilotes:["moto::moto3"]}), ["motogp", "moto3"]);
});

test("premiers tours de tennis : seulement pour un joueur suivi", () => {
  const h = a("2027-05-24", "10:50"), e = [{id:"t1", sport:"tennis", competition:"roland-garros", title:"Arthur Fils – Jannik Sinner (Roland-Garros, 1er tour messieurs)", date:"2027-05-24", time:"11:05", status:"upcoming", followOnly:true}];
  assert.equal(aEnvoyer(e, regles({importants:true, competitions:["tennis::roland-garros"]}), h).length, 0);
  assert.equal(aEnvoyer(e, regles({equipes:["tennis::Arthur Fils"]}), h)[0].titre, "Arthur Fils – Jannik Sinner");
});

test("réglage propre à un match", () => {
  const h = a("2027-01-02", "20:05");
  assert.equal(aEnvoyer([match("m1")], regles({evenements:{m1:[60]}}), h)[0].corps, "Dans 1 h, à 21:05 sur CANAL+ (Top 14)");
  assert.equal(aEnvoyer([match("m1")], regles({evenements:{m1:[]}}), a("2027-01-02", "20:50")).length, 0);
});

test("silence la nuit, sauf pour un match choisi", () => {
  const e = [{id:"ufc", sport:"mma", competition:"ufc", title:"UFC 336 — Van vs. Kape", date:"2027-01-31", time:"02:00", status:"upcoming", important:true}], h = a("2027-01-31", "01:45");
  assert.equal(jourDe(e[0]), "2027-01-30");
  assert.equal(aEnvoyer(e, regles({importants:true}), h).length, 1);
  assert.equal(aEnvoyer(e, regles({importants:true, silence:true}), h).length, 0);
  assert.equal(aEnvoyer(e, regles({silence:true, evenements:{ufc:[15]}}), h).length, 1);
  assert.match(aEnvoyer(e, regles({importants:true, delais:["veille"]}), a("2027-01-29", "20:00"))[0].corps, /^Dans la nuit de demain, à 02:00/);
});

test("trois matchs à la même heure : un seul message", () => {
  const m = aEnvoyer(["a", "b", "c"].map(id => match(id)), regles(), a("2027-01-02", "20:50"));
  assert.equal(m.length, 1);
  assert.equal(m[0].cles.length, 3);
  assert.equal(m[0].titre, "3 rendez-vous");
});

test("programme du matin et résumés, sans score", () => {
  const m = aEnvoyer([match("m1"), match("m2", {time:"14:00"})], regles({matin:true}), a("2027-01-02", "09:00"));
  assert.equal(m[0].titre, "Aujourd'hui : 2 rendez-vous");
  assert.equal(m[0].corps, "14:00 Stade Toulousain – RC Toulon\n21:05 Stade Toulousain – RC Toulon");
  const fini = [match("m1", {status:"finished", result:"31 – 6"})];
  assert.equal(resumesAEnvoyer(fini, regles(), ["m1"]).length, 0);
  assert.deepEqual(resumesAEnvoyer(fini, regles({resumes:true}), ["m1"])[0].corps, "Stade Toulousain – RC Toulon (Top 14)");
});

test("réglages reçus nettoyés", () => {
  assert.deepEqual(nettoie(null).delais, []);
  assert.deepEqual(nettoie({delais:[15, 9999, "x"], equipes:[1, "ok"], evenements:{m:[5, null]}}), {...nettoie({}), delais:[15], equipes:["ok"], evenements:{m:[5]}});
});

test("tous les évènements du calendrier donnent un titre", () => {
  const {events} = JSON.parse(readFileSync(new URL("../events.json", import.meta.url), "utf8"));
  for(const e of events) assert.ok(compOf(e.sport, e.competition) && oneLine(e), e.id);
});

test("message chiffré lisible par le seul téléphone", async () => {
  const courbe = {name:"ECDH", namedCurve:"P-256"}, enc = new TextEncoder();
  const tel = await crypto.subtle.generateKey(courbe, true, ["deriveBits"]), auth = crypto.getRandomValues(new Uint8Array(16));
  const pub = new Uint8Array(await crypto.subtle.exportKey("raw", tel.publicKey));
  const m = await chiffre("Début à 21:05", versBase64url(pub), versBase64url(auth));
  const sel = m.slice(0, 16), serveur = m.slice(21, 21 + m[20]), corps = m.slice(21 + m[20]);
  const hkdf = async (s, k, i, n) => crypto.subtle.deriveBits({name:"HKDF", hash:"SHA-256", salt:s, info:i}, await crypto.subtle.importKey("raw", k, "HKDF", false, ["deriveBits"]), n * 8);
  const secret = await crypto.subtle.deriveBits({name:"ECDH", public:await crypto.subtle.importKey("raw", serveur, courbe, false, [])}, tel.privateKey, 256);
  const ikm = await hkdf(auth, secret, Buffer.concat([enc.encode("WebPush: info\0"), pub, serveur]), 32);
  const cle = await crypto.subtle.importKey("raw", await hkdf(sel, ikm, enc.encode("Content-Encoding: aes128gcm\0"), 16), "AES-GCM", false, ["decrypt"]);
  const clair = new Uint8Array(await crypto.subtle.decrypt({name:"AES-GCM", iv:await hkdf(sel, ikm, enc.encode("Content-Encoding: nonce\0"), 12)}, cle, corps));
  assert.equal(clair.at(-1), 2);
  assert.equal(new TextDecoder().decode(clair.slice(0, -1)), "Début à 21:05");
  assert.equal(depuisBase64url(versBase64url(auth)).length, 16);
});

test("mises à jour lancées à l'heure de Paris, été comme hiver", () => {
  assert.deepEqual(actionsALancer(a("2027-01-02", "23:25")), ["maj"]);
  assert.deepEqual(actionsALancer(a("2027-07-02", "23:25")), ["maj"]);
  assert.deepEqual(actionsALancer(a("2027-01-02", "23:26")), []);
  assert.deepEqual(actionsALancer(a("2027-01-20", "03:50")), ["tennis"]);
  assert.deepEqual(actionsALancer(a("2027-03-20", "03:50")), []);
});

test("affiche d'une phase finale : masquée tant qu'elle dévoile un qualifié", () => {
  const e = [match("quart", {title:"Stade Toulousain – Leinster (Champions Cup, quart de finale)", competition:"champcup", date:"2027-04-10", time:"16:00", status:"finished", result:"20 – 10"}),
    match("quart2", {title:"Ulster – RC Toulon (Champions Cup, quart de finale)", competition:"champcup", date:"2027-04-11", time:"16:00", status:"finished", result:"20 – 30"}),
    match("demi", {title:"Stade Toulousain – RC Toulon (Champions Cup, demi-finale)", competition:"champcup", date:"2027-05-01", time:"21:00"})];
  const titre = plus => aEnvoyer(e, regles(plus), a("2027-05-01", "20:45"))[0].titre;
  assert.equal(titre({}), "Demi-finale, affiche masquée");
  assert.equal(titre({vus:["quart"]}), "Stade Toulousain – Nom masqué");
  assert.equal(titre({vus:["t:demi"]}), "Stade Toulousain – RC Toulon");
  assert.equal(titre({masque:false}), "Stade Toulousain – RC Toulon");
  // Le service ne garde que quelques jours : les quarts n'y sont plus.
  const gardes = fenetre(e.map(({feeders, ...x}) => x), "2027-04-26", "2027-05-04");
  assert.equal(gardes.length, 1);
  assert.equal(aEnvoyer(gardes, regles({vus:["quart"]}), a("2027-05-01", "20:45"))[0].titre, "Stade Toulousain – Nom masqué");
});

/* ---------- Appareils reliés ---------- */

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
