// Ouvre l'appli dans un vrai navigateur : node --test tests/ecrans.mjs (demande Playwright et Chromium).
// Lancé par .github/workflows/ecrans.yml à chaque pull request.
import assert from "node:assert/strict";
import http from "node:http";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
import {DatabaseSync} from "node:sqlite";
import {after, before, test} from "node:test";
import {Synchro} from "../notifications/synchro.js";
const {chromium, devices} = createRequire(import.meta.url)("playwright");

const RACINE = new URL("../", import.meta.url);
const TYPES = {html:"text/html", js:"text/javascript", json:"application/json", svg:"image/svg+xml", png:"image/png", webmanifest:"application/manifest+json"};
const PREFS = {teams:["rugby::Stade Toulousain", "handball::France"], channels:["canal"]};
const evenements = JSON.parse(readFileSync(new URL("events.json", RACINE), "utf8")).events;
const LIGNE = {id:"essai", sport:"rugby", competition:"top14", title:"Stade Toulousain – RC Toulon (J99)", venue:"Stade", date:"2027-01-02",
  time:"16:00", status:"upcoming", important:true};

let serveur, navigateur, adresse;
before(async () => {
  serveur = http.createServer((demande, reponse) => {
    const chemin = decodeURIComponent(new URL(demande.url, "http://x").pathname).slice(1) || "index.html";
    try {
      const contenu = readFileSync(new URL(chemin, RACINE));
      reponse.writeHead(200, {"Content-Type":TYPES[chemin.split(".").pop()] || "application/octet-stream"}).end(contenu);
    } catch { reponse.writeHead(404).end(); }
  });
  await new Promise(suite => serveur.listen(0, "127.0.0.1", suite));
  adresse = `http://localhost:${serveur.address().port}/`;
  navigateur = await chromium.launch();
});
after(async () => { await navigateur?.close(); serveur?.close(); });

const TELEPHONE = {...devices["iPhone 14"]}, PC = {viewport:{width:1440, height:900}};
delete TELEPHONE.defaultBrowserType;

// Page ouverte à une date fixe, avec la liste de ses erreurs. ajout : évènement ajouté au calendrier.
// direct : réponse des sources de scores en direct, d'après l'adresse demandée ; sans elle, aucune ne répond.
async function ouvre(t, ecran, {quand = "2027-01-02T10:00:00+01:00", ajout, resumes, direct, cache = false} = {}){
  const contexte = await navigateur.newContext({...ecran, locale:"fr-FR", timezoneId:"Europe/Paris", serviceWorkers:cache ? "allow" : "block"});
  t.after(() => contexte.close());
  await contexte.addInitScript(p => localStorage.setItem("agenda-sportif-prefs-v1", JSON.stringify(p)), PREFS);
  const page = await contexte.newPage(), erreurs = [];
  page.on("pageerror", e => erreurs.push(e.message));
  if(ajout) await page.route("**/events.json*", r => r.fulfill({json:{updatedAt:quand, events:[...evenements, ...[ajout].flat()]}}));
  if(resumes) await page.route("**/resumes.json*", r => r.fulfill({json:resumes}));
  for(const source of ["https://site.api.espn.com/**", "https://*.workers.dev/**"]) await page.route(source, r => {
    const json = direct && direct(r.request().url());
    return json ? r.fulfill({json, headers:{"Access-Control-Allow-Origin":"*"}}) : r.abort();
  });
  if(quand) await page.clock.setFixedTime(new Date(quand));
  await page.goto(adresse);
  await page.locator("#main .hero").waitFor();
  return {page, contexte, erreurs, texte:async () => (await page.locator("#main").innerText()).replace(/\s+/g, " ")};
}

test("chaque compétition du calendrier existe dans l'appli", () => {
  const page = readFileSync(new URL("index.html", RACINE), "utf8");
  const debut = page.indexOf("var SPORTS"), sports = page.slice(debut, page.indexOf("\n  ];", debut));
  const inconnues = [...new Set(evenements.flatMap(e => [e.sport, e.competition]))].filter(id => !sports.includes(`id:"${id}"`));
  assert.deepEqual(inconnues, []);
});

for(const [nom, ecran] of [["téléphone", TELEPHONE], ["PC", PC]]){
  test(`les écrans s'ouvrent sans erreur sur ${nom}`, async t => {
    const {page, erreurs, texte} = await ouvre(t, ecran);
    for(const vue of ["calendar", "results", "settings", "home"]){
      await page.locator(`#tabbar [data-go="${vue}"]`).click();
      await page.waitForTimeout(200);
      assert.ok((await texte()).length > 80, `${vue} est vide`);
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `${vue} déborde`);
    }
    await page.locator(".hero .open").click();
    await page.locator("#closeSheet").click();
    assert.deepEqual(erreurs, []);
  });
}

test("PC : l'accueil montre tous les matchs du jour et la page reste dans l'écran", async t => {
  const {page, erreurs} = await ouvre(t, PC, {ajout:Array.from({length:10}, (_, i) => ({...LIGNE, id:"essai"+i, title:`Équipe ${i} – Adversaire ${i} (J99)`}))});
  for(let i=0; i<10; i++) assert.equal(await page.locator(`.col-main .row[data-open="essai${i}"]`).count(), 1);
  for(const [largeur, hauteur] of [[1000, 700], [1366, 768], [2560, 1440]]){
    await page.setViewportSize({width:largeur, height:hauteur});
    await page.locator('#tabbar [data-go="results"]').click();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `résultats, ${largeur}`);
    await page.locator('#tabbar [data-go="calendar"]').click();
    for(const vue of ["day", "week", "month", "3", "12"]){
      await page.locator(`[data-cal-view="${vue}"]`).click();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `calendrier ${vue}, ${largeur}`);
    }
  }
  assert.deepEqual(erreurs, []);
});

test("recherche : une équipe, une date", async t => {
  const {page, erreurs} = await ouvre(t, TELEPHONE, {ajout:{...LIGNE, date:"2027-01-03"}});
  await page.locator('[data-go="search"]').first().click();
  for(const mots of ["toulouse", "demain", "toulon demain"]){
    await page.fill("#query", mots);
    await page.waitForTimeout(200);
    assert.match((await page.locator("#results").innerText()).replace(/\s+/g, " "), /Stade Toulousain – RC Toulon/, mots);
  }
  assert.deepEqual(erreurs, []);
});

test("match commencé : en cours, puis résultat à venir", async t => {
  const pendant = await ouvre(t, TELEPHONE, {quand:"2027-01-02T16:30:00+01:00", ajout:LIGNE});
  assert.match(await pendant.texte(), /en cours/);
  const apres = await ouvre(t, TELEPHONE, {quand:"2027-01-02T20:00:00+01:00", ajout:LIGNE});
  assert.match(await apres.texte(), /16:00 résultat à venir Top 14 Stade Toulousain – RC Toulon/);
});

/* ---------- Direct ---------- */

const etat = (name, state, plus) => ({type:{name, state, completed:state==="post"}, ...plus});
const espn = (status, domicile, exterieur) => ({events:[{id:"1", status, competitions:[{competitors:[
  {homeAway:"away", team:{displayName:exterieur[0]}, score:exterieur[1]}, {homeAway:"home", team:{displayName:domicile[0]}, score:domicile[1]}]}]}]});
// Revient sur l'appli un peu plus tard : elle relit le direct.
async function plusTard(page, quand){
  await page.clock.setFixedTime(new Date(quand));
  await page.evaluate(() => window.dispatchEvent(new Event("pageshow")));
}

test("direct : score du rugby derrière l'œil, mis à jour, puis terminé", async t => {
  let reponse = {events:[
    ...espn(etat("STATUS_SCHEDULED", "pre", {period:0}), ["Toulon", "0"], ["Stade Toulousain", "0"]).events, // la même affiche à l'envers
    ...espn(etat("STATUS_FIRST_HALF", "in", {period:1, displayClock:"1'"}), ["Stade Toulousain", "13"], ["Toulon", "7"]).events]};
  const {page, erreurs, texte} = await ouvre(t, PC, {quand:"2027-01-02T16:30:00+01:00", ajout:LIGNE,
    direct:url => url.includes("rugby/270559/scoreboard?dates=20270102") && reponse});
  const ligne = page.locator(".row", {has:page.locator('[data-open="essai"]')}), oeil = ligne.locator("[data-reveal]");
  await oeil.waitFor();
  assert.match(await ligne.innerText(), /1re mi-temps/);
  assert.doesNotMatch(await texte(), /\b13\b/);
  await oeil.click();
  assert.match((await ligne.innerText()).replace(/\s+/g, " "), /Stade Toulousain 13 RC Toulon 7/);
  assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem("agenda-sportif-prefs-v1")).seen.essai), undefined);

  await ligne.locator('[data-open="essai"]').click();
  reponse = espn(etat("STATUS_SECOND_HALF", "in", {period:2, displayClock:"1'"}), ["Stade Toulousain", "20"], ["Toulon", "7"]);
  await plusTard(page, "2027-01-02T17:20:00+01:00");
  const tete = page.locator("#sheet .sheet-head");
  await tete.getByText("20", {exact:true}).waitFor();
  assert.match(await tete.innerText(), /En direct : 2e mi-temps/);
  await page.locator("#closeSheet").click();
  await ligne.getByText("20", {exact:true}).waitFor();

  reponse = espn(etat("STATUS_FINAL", "post", {period:2}), ["Stade Toulousain", "27"], ["Toulon", "7"]);
  await plusTard(page, "2027-01-02T18:00:00+01:00");
  await ligne.getByText("terminé").waitFor();
  assert.match(await ligne.innerText(), /27/);
  assert.deepEqual(erreurs, []);
});

test("direct : une prolongation ne se dit qu'avec le score, un match reporté ne dit rien", async t => {
  const foot = {...LIGNE, sport:"football", competition:"ldc", title:"Real Madrid – Inter Milan (Ligue des Champions, finale)"};
  const {page} = await ouvre(t, PC, {quand:"2027-01-02T17:50:00+01:00", ajout:foot,
    direct:() => espn(etat("STATUS_OVERTIME", "in", {period:3, displayClock:"105'+2'"}), ["Real Madrid", "1"], ["Internazionale", "1"])});
  const ligne = page.locator(".row", {has:page.locator('[data-open="essai"]')});
  await ligne.locator("[data-reveal]").waitFor();
  assert.doesNotMatch(await ligne.innerText(), /prolongation|105/);
  assert.match(await ligne.innerText(), /en cours/);
  await ligne.locator("[data-reveal]").click();
  assert.match(await ligne.innerText(), /105\+2'\s*prolongation/);

  const reporte = await ouvre(t, TELEPHONE, {quand:"2027-01-02T16:30:00+01:00", ajout:foot,
    direct:() => espn(etat("STATUS_POSTPONED", "post", {period:0, type:{name:"STATUS_POSTPONED", state:"post", completed:false}}), ["Real Madrid", "0"], ["Internazionale", "0"])});
  await reporte.page.waitForTimeout(500);
  assert.equal(await reporte.page.locator('.row [data-reveal="essai"]').count(), 0);
  assert.match(await reporte.texte(), /en cours/);
});

test("direct : F1, moto, tennis, MMA, LoL, hand et volley", async t => {
  const pilote = (n, order) => ({order, athlete:{displayName:n, shortName:n.replace(/^(\S)\S* /, "$1. ")}});
  const combat = (id, date, a, b, status, gagnant) => ({id, date, status, competitors:[a, b].map((n, i) => ({order:i+1, winner:i===gagnant, athlete:{displayName:n}}))});
  const jeux = (...v) => v.map(([value, winner]) => ({value, winner}));
  const sources = {
    "racing/f1":{events:[{id:"77", competitions:[{type:{abbreviation:"Race"}, status:etat("STATUS_IN_PROGRESS", "in", {period:12}),
      competitors:[pilote("Oscar Piastri", 2), pilote("Max Verstappen", 1), pilote("Pierre Gasly", 4), pilote("George Russell", 3)]}]}]},
    "tennis/atp":{events:[{id:"154-2027", groupings:[{competitions:[{id:"5", status:etat("STATUS_IN_PROGRESS", "in"), competitors:[
      {order:2, linescores:jeux([4, false], [2, false])}, {order:1, linescores:jeux([6, true], [3, false])}]}]}]}]},
    "mma/ufc":{events:[{competitions:[combat("0", "A", "Jean Prélim", "Paul Prélim", etat("STATUS_FINAL", "post", {period:1}), 0),
      combat("1", "B", "Chris Curtis", "Geoff Neal", etat("STATUS_FINAL", "post", {period:2}), 1),
      combat("2", "B", "Diego Ferreira", "MarQuel Mederos", etat("STATUS_IN_PROGRESS", "in", {period:3})),
      combat("3", "B", "Steve Garcia", "Yair Rodriguez", etat("STATUS_SCHEDULED", "pre", {period:0}))]}]},
    "direct/moto":{categorie:"MotoGP", seance:"RAC", jour:"2027-01-02", fini:false, pilotes:["Marc MARQUEZ", "Fabio QUARTARARO", "Jorge MARTIN"]},
    "direct/lol":{matchs:[{noms:["Fnatic", "Karmine Corp"], score:[0, 1], fini:false, texte:"manche 2", spoil:false}]},
    "direct/hand":{matchs:[{noms:["Kuwait", "France"], femmes:true, score:[1, 2], fini:false, texte:""}, {noms:["Kuwait", "France"], femmes:false, score:[9, 17], fini:false, texte:"mi-temps"}]},
    "direct/volley":{matchs:[{noms:["France", "Turkey"], femmes:true, score:[2, 1], fini:false, texte:"4e set", spoil:true, sets:[[25, 23], [20, 25], [25, 19], [3, 1]]}]}
  };
  const ajout = [["evt-f1-77-course", "f1", "f1", "Formule 1 — Course, GP : Qatar"], ["evt-tennis-5", "tennis", "open-australie", "Carlos Alcaraz – Jannik Sinner (Open d'Australie, finale messieurs)"],
    ["ufc", "mma", "ufc", "UFC Fight Night — Rodríguez vs. Garcia"], ["moto", "moto", "motogp", "MotoGP — Course, GP : Qatar"], ["lol", "esport", "lec", "LEC Hiver 2027 — Karmine Corp – Fnatic"],
    ["hand", "handball", "mondial-hand", "France – Koweït (Mondial hommes, groupe C)"], ["volley", "volley", "vnl", "France – Turquie (Ligue des Nations femmes)"]]
    .map(([id, sport, competition, title]) => ({...LIGNE, id, sport, competition, title}));
  const {page, erreurs} = await ouvre(t, PC, {quand:"2027-01-02T16:30:00+01:00", ajout, direct:url => sources[Object.keys(sources).find(s => url.includes(s))]});
  const voit = async id => {
    const ligne = page.locator(".col-main .row", {has:page.locator(`[data-open="${id}"]`)});
    await ligne.locator("[data-reveal]").waitFor();
    const avant = (await ligne.innerText()).replace(/\s+/g, " ");
    await ligne.locator("[data-reveal]").click();
    return [avant, (await ligne.innerText()).replace(/\s+/g, " ")];
  };
  let [avant, apres] = await voit("evt-f1-77-course");
  assert.match(avant, /tour 12/); assert.doesNotMatch(avant, /Verstappen/);
  assert.match(apres, /1 ?M\. Verstappen 2 ?O\. Piastri 3 ?G\. Russell/);
  [avant, apres] = await voit("evt-tennis-5");
  assert.doesNotMatch(avant, /2e set/);
  assert.match(apres, /2e set.*Carlos Alcaraz 1 Jannik Sinner 0/);
  [avant, apres] = await voit("ufc");
  assert.doesNotMatch(avant, /Neal/); assert.doesNotMatch(apres, /Prélim/);
  assert.match(apres, /En cours : Diego Ferreira – MarQuel Mederos \(round 3\) Geoff Neal bat Chris Curtis \(round 2\)/);
  [avant, apres] = await voit("moto");
  assert.match(apres, /1 ?M\. MARQUEZ 2 ?F\. QUARTARARO/);
  [avant, apres] = await voit("lol");
  assert.match(avant, /manche 2/);
  assert.match(apres, /Karmine Corp 1 Fnatic 0/);
  [avant, apres] = await voit("hand");
  assert.match(apres, /mi-temps.*France 17 Koweït 9/);
  [avant, apres] = await voit("volley");
  assert.doesNotMatch(avant, /4e set/);
  assert.match(apres, /4e set.*France 2 Turquie 1/);
  assert.deepEqual(erreurs, []);
});

test("résumé au titre qui donne le score : caché jusqu'au résultat", async t => {
  const fini = {...LIGNE, sport:"football", competition:"ligue1", title:"RC Lens – OGC Nice", date:"2027-01-01", status:"finished", result:"2 – 1"};
  const {page} = await ouvre(t, TELEPHONE, {ajout:fini, resumes:{essai:{url:"https://www.youtube.com/watch?v=x", source:"Ligue 1", titre:"x", score:true}}});
  const carte = page.locator(".recap", {hasText:"OGC Nice"}), lien = carte.locator("[data-recap]");
  await carte.waitFor();
  assert.equal(await lien.count(), 0);
  await carte.locator("[data-reveal]").click();
  await lien.waitFor();
});

test("s'ouvre sans réseau", async t => {
  const {page, contexte, texte} = await ouvre(t, TELEPHONE, {quand:null, cache:true});
  await page.evaluate(() => navigator.serviceWorker.ready);
  await contexte.setOffline(true);
  await page.reload();
  await page.locator("#main .hero").waitFor();
  assert.match(await texte(), /^Hors ligne\. Calendrier du /);
});

test("fiches : équipe depuis un match, pilote, joueur du club, retour", async t => {
  const {page, erreurs, texte} = await ouvre(t, TELEPHONE, {ajout:{...LIGNE, date:"2027-01-03"}});
  await page.locator('[data-go="search"]').first().click();
  await page.fill("#query", "toulon demain");
  await page.locator('#results [data-open="essai"]').click();
  await page.locator("#sheet [data-share]").waitFor(); // la fiche finit de monter
  assert.match(await page.locator(".sheet-head .line").innerText(), /Top 14, 99e journée/);
  assert.doesNotMatch(await page.locator("#sheet").innerText(), /J99/);
  await page.locator('.sheet-head [data-fiche="rugby::RC Toulon"]').click();
  assert.match(await texte(), /RC Toulon Suivre Prochains matchs .*Classements Masqué/);
  await page.locator("[data-fiche-eye]").click();
  assert.match(await texte(), /Classements Top 14 2026-27 .* points \d+e/);
  await page.locator("#main [data-follow]").click();
  assert.match(await texte(), /RC Toulon Suivi /);
  await page.locator("#back").click();
  assert.equal(await page.locator("#query").inputValue(), "toulon demain");
  for(const [mots, attendu] of [["quartararo", /Prochaines courses .*Résultats/], ["dembele", /Attaquant.*Ousmane Dembélé .*Ligue 1 .*matchs?/]]){
    await page.fill("#query", mots);
    await page.locator("#results [data-fiche]").first().click();
    await page.waitForTimeout(300);
    assert.match(await texte(), attendu);
    await page.locator("#back").click();
  }
  assert.deepEqual(erreurs, []);
});

test("phases finales : le vainqueur est en face de son match suivant", async t => {
  const {page, erreurs} = await ouvre(t, TELEPHONE);
  await page.locator('[data-sport="esport"]:visible').first().click();
  await page.locator('[data-past="2"]').click();
  await page.locator('[data-table^="bracket worlds"]').click();
  assert.equal(await page.locator(".won").count(), 0); // scores masqués au départ, et les qualifiés aussi
  assert.deepEqual(await page.locator(".tie").evaluateAll(l => [...new Set(l.map(m => m.querySelector(".side").innerText))]), ["Affiche masquée"]);
  await page.locator("[data-all-scores]").click();
  const tours = await page.locator(".round").evaluateAll(l => l.map(r => [...r.querySelectorAll(".tie")].map(m => m.querySelector(".won > span")?.firstChild.textContent)));
  assert.deepEqual(tours.map(l => l.length), [4, 2, 1]);
  const affiches = await page.locator(".round").nth(1).locator(".tie").evaluateAll(l => l.map(m => m.innerText));
  tours[0].forEach((gagnant, i) => assert.ok(affiches[Math.floor(i/2)].includes(gagnant), gagnant));
  assert.deepEqual(erreurs, []);
});

test("aucun spoil : l'affiche d'une demi-finale reste masquée jusqu'au résultat du quart", async t => {
  const cc = {sport:"rugby", competition:"champcup", venue:"Stade de Toulon", important:true};
  const {page, erreurs, texte} = await ouvre(t, TELEPHONE, {quand:"2027-05-01T10:00:00+02:00", ajout:[
    {...cc, id:"q1", title:"Stade Toulousain – Leinster (Champions Cup, quart de finale)", date:"2027-04-30", time:"16:00", status:"finished", result:"20 – 10"},
    {...cc, id:"q2", title:"Ulster – RC Toulon (Champions Cup, quart de finale)", date:"2027-04-30", time:"18:00", status:"finished", result:"20 – 30"},
    {...cc, id:"demi", title:"Stade Toulousain – RC Toulon (Champions Cup, demi-finale)", date:"2027-05-01", time:"21:00", status:"upcoming"}]});
  const ligne = page.locator('[data-open="demi"]').first();
  const lu = async () => (await page.locator("#main").innerHTML()).match(/<button class="row" data-open="demi".*?<\/button>/s)[0];
  assert.match(await lu(), /Demi-finale, affiche masquée/);
  assert.doesNotMatch(await lu(), /Toulo|Suivi/);
  await page.locator('[data-go="mine"]').first().click();
  assert.match(await texte(), /Champions Cup : suite masquée/);
  assert.equal(await page.locator('[data-open="demi"]').count(), 0);
  await page.locator('[data-go="search"]').first().click();
  await page.fill("#query", "toulon");
  assert.equal(await page.locator('#results [data-open="demi"]').count(), 0);
  await page.fill("#query", "demi-finale");
  await ligne.click();
  assert.doesNotMatch(await page.locator("#sheet").innerHTML(), /Toulo/);
  await page.locator("#sheet [data-unmask]").click();
  assert.match((await page.locator("#sheet").innerText()).replace(/\s+/g, " "), /Stade Toulousain RC Toulon .*Stade de Toulon/i);
  assert.deepEqual(erreurs, []);
});

test("de la fiche au classement entier, et retour", async t => {
  const {page, erreurs, texte} = await ouvre(t, TELEPHONE);
  await page.locator('[data-go="search"]').first().click();
  await page.fill("#query", "toulouse");
  await page.locator('#results [data-fiche="rugby::Stade Toulousain"]').first().click();
  assert.equal(await page.locator("[data-standing]").count(), 0); // résultats masqués
  await page.locator("[data-fiche-eye]").click();
  await page.locator('[data-standing="top14"]').click();
  assert.equal(await page.locator("#main tbody tr:not(.cut)").count(), 14);
  assert.match(await page.locator("[data-here]").innerText(), /Stade Toulousain/);
  await page.locator("#back").click();
  assert.match(await texte(), /^Stade Toulousain|Rugby Stade Toulousain/);
  assert.deepEqual(erreurs, []);
});

test("phases finales : une place à pourvoir ouvre ses poules", async t => {
  const {page, erreurs, texte} = await ouvre(t, TELEPHONE);
  await page.locator('#tabbar [data-go="tables"]').click();
  await page.locator('[data-table-sport="rugby"]').click();
  await page.locator('[data-table^="bracket cdm-rugby"]').click();
  await page.locator('[data-pools$="3e CEF"]').click();
  assert.match(await texte(), /place réservée au 3e de l'une des poules C, E ou F\..*Poule C Nom Argentine.*Poule E.*France.*Poule F/);
  await page.locator('[data-pool="A"]').click();
  assert.deepEqual(await page.locator("#main .section").allInnerTexts(), ["Poule A"]);
  await page.locator('#main [data-fiche="rugby::Australie"]').first().click();
  await page.locator("#back").click();
  assert.deepEqual(await page.locator("#main .section").allInnerTexts(), ["Poule A"]);
  assert.deepEqual(erreurs, []);
});

test("combattant : physique visible, palmarès et combats derrière l'œil", async t => {
  const {page, erreurs, texte} = await ouvre(t, TELEPHONE);
  await page.locator('[data-go="search"]').first().click();
  await page.fill("#query", "ciryl");
  await page.locator('#results [data-fiche="mma::Gane"]').first().click();
  await page.locator(".facts").waitFor();
  assert.match(await texte(), /Ciryl Gane .*36 ans .*1,96 m .*Palmarès Masqué/);
  assert.doesNotMatch(await texte(), /victoire|défaite|[Cc]hampion|Pereira|titre/);
  await page.locator("[data-fiche-eye]").click();
  assert.match(await texte(), /victoires .*Titres gagnés 20\d\d UFC poids lourds.*Combats passés .*Alex Pereira KO technique, round 2/);
  assert.deepEqual(erreurs, []);
});

for(const [sport, equipe, recherche, attendu] of [
  ["rugby", "Stade Toulousain", "toulouse", /Effectif 20\d\d-\d\d Coach : \S+ .*Piliers .*Talonneurs .*Demis de mêlée .*Source : Wikipédia/],
  ["esport", "T1", "t1", /Effectif Coach : \S+ .*Top, .*Jungle, .*Mid, .*Bot, .*Support, /],
  ["handball", "France", "france", /Effectif masculin .*Coach : \S+ .*But .*Pivot .*Effectif féminin .*Coach : /],
  ["volley", "France", "france", /Effectif masculin .*Coach : \S+ .*Passe .*Libero .*Effectif féminin .*Coach : /],
]) test(`effectif et coach : ${sport}`, async t => {
  const {page, erreurs, texte} = await ouvre(t, PC);
  await page.locator('[data-go="search"]').first().click();
  await page.fill("#query", recherche);
  await page.locator(`#results [data-fiche="${sport}::${equipe}"]`).first().click();
  await page.locator(".mate").first().waitFor();
  assert.match(await texte(), attendu);
  assert.deepEqual(erreurs, []);
});

test("compositions d'un match de rugby", async t => {
  const {page, erreurs} = await ouvre(t, TELEPHONE, {ajout:LIGNE});
  const equipe = (cote, debut) => ({homeAway:cote, roster:Array.from({length:23}, (_, i) => ({jersey:String(23-i), captain:i===22, athlete:{displayName:`${debut} ${23-i}`}}))});
  let rosters = [{homeAway:"home"}, {homeAway:"away"}];
  await page.route("**/compos.json", r => r.fulfill({json:{essai:"270559/1"}}));
  await page.route("https://site.api.espn.com/**", r => r.fulfill({json:{rosters}, headers:{"Access-Control-Allow-Origin":"*"}}));
  const compo = page.locator("#lineup"), ouvreFiche = () => page.locator('[data-open="essai"]').first().click();
  await ouvreFiche();
  await compo.getByText("Pas encore publiées.").waitFor();
  await page.locator("#closeSheet").click();
  rosters = [equipe("away", "Visiteur"), equipe("home", "Local")];
  await ouvreFiche();
  await compo.getByText("Remplaçants").first().waitFor();
  assert.match((await compo.innerText()).replace(/\s+/g, " "), /^Compositions Stade Toulousain 1 Local 1 \(c\) 2 Local 2 .* 15 Local 15 Remplaçants 16 Local 16 .*RC Toulon 1 Visiteur 1/);
  assert.deepEqual(erreurs, []);
});

for(const [cle, recherche, attendu] of [["football::Paris Saint-Germain", "paris saint", /Coach : \S+/], ["tennis::Carlos Alcaraz", "alcaraz", /Coachs? : \S+/], ["natation::Léon Marchand", "marchand", /Coachs? : .*Bowman/], ["mma::Gane", "gane", /Coach : Fernand Lopez/]])
  test(`coach : ${cle}`, async t => {
    const {page, erreurs, texte} = await ouvre(t, TELEPHONE);
    await page.locator('[data-go="search"]').first().click();
    await page.fill("#query", recherche);
    await page.locator(`#results [data-fiche="${cle}"]`).first().click();
    await page.locator("#main").getByText(/Coachs? :/).first().waitFor();
    assert.match(await texte(), attendu);
    assert.deepEqual(erreurs, []);
  });

test("le gagnant est en gras, seulement quand le résultat est affiché", async t => {
  const joue = {venue:"Salle", date:"2027-01-02", time:"08:00", status:"finished", important:true};
  const {page, erreurs} = await ouvre(t, TELEPHONE, {ajout:[
    {...joue, id:"g1", sport:"rugby", competition:"top14", title:"Stade Toulousain – RC Toulon (J99)", result:"10 – 20"},
    {...joue, id:"g2", sport:"rugby", competition:"top14", title:"Lyon OU – Section Paloise (J99)", result:"15 – 15"},
    {...joue, id:"g3", sport:"football", competition:"ldc", title:"Arsenal – Napoli", result:"1 – 1 (4-3 t.a.b.)"},
    {...joue, id:"g4", sport:"boxe", competition:"wba", title:"Tyson Fury – Anthony Joshua (titre WBA)", result:"Joshua bat Fury (KO, round 2)"},
    {...joue, id:"g5", sport:"moto", competition:"motogp", title:"MotoGP — Course, GP de France", result:"1. J. Zarco — 2. M. Márquez"}]});
  await page.locator('#tabbar [data-go="results"]').click();
  const gras = id => page.locator(`.line-row:has([data-open="${id}"])`).locator(".won > span:first-child, .winner").evaluateAll(l => l.map(x => x.firstChild.textContent));
  assert.equal(await page.locator(".won, .lost, .winner").count(), 0);
  for(const [id, attendu] of [["g1", ["RC Toulon"]], ["g2", []], ["g3", ["Arsenal"]], ["g4", ["Anthony Joshua"]], ["g5", ["J. Zarco"]]]){
    await page.locator(`[data-reveal="${id}"]`).click();
    assert.deepEqual(await gras(id), attendu, id);
  }
  assert.equal(await page.locator('[data-open="g1"] .lost .heart').count(), 1); // le cœur reste à l'équipe suivie
  await page.locator('[data-open="g1"]').click();
  assert.match(await page.locator("#sheet h2 .won").textContent(), /RC Toulon.*vainqueur/);
  await page.locator("#sheet [data-reveal]").click();
  assert.equal(await page.locator("#sheet .won, #sheet .lost").count(), 0);
  assert.deepEqual(erreurs, []);
});

test("aucun nom en gras avant la fin du match, puis le gagnant seul", async t => {
  // Les noms affichés en gras (graisse lue à l'écran), partout dans la page et dans la fiche ouverte.
  const gras = page => page.locator("#main, #sheet").evaluateAll(zones => zones.flatMap(z =>
    [...z.querySelectorAll(".hero h2 .duel, .duel > span:first-child, .row .name, .step, .step *, .side > span:first-child")]
      .filter(x => x.textContent.trim() && getComputedStyle(x).fontWeight>=600).map(x => x.firstChild.textContent)));
  const pilote = (n, order) => ({order, athlete:{displayName:n, shortName:n.replace(/^(\S)\S* /, "$1. ")}});
  let fini = false;
  const direct = url => {
    const statut = fini ? etat("STATUS_FINAL", "post", {period:2}) : etat("STATUS_SECOND_HALF", "in", {period:2, displayClock:"60'"});
    if(url.includes("rugby/270559")) return espn(statut, ["Stade Toulousain", "20"], ["Toulon", "7"]);
    if(url.includes("racing/f1")) return {events:[{id:"77", competitions:[{type:{abbreviation:"Race"}, status:statut, competitors:["Max Verstappen", "Oscar Piastri", "George Russell"].map((n, i) => pilote(n, i+1))}]}]};
  };
  const ajout = [LIGNE, {...LIGNE, id:"evt-f1-77-course", sport:"f1", competition:"f1", title:"Formule 1 — Course, GP : Qatar"}];
  for(const ecran of [TELEPHONE, PC]){
    const course = ecran===PC ? ["M. Verstappen"] : []; // sur téléphone, un jour chargé, la course n'est pas dans la liste
    fini = false;
    const {page, erreurs} = await ouvre(t, ecran, {quand:"2027-01-02T17:20:00+01:00", ajout, direct});
    await page.locator('.hero [data-reveal="essai"]').waitFor();
    assert.deepEqual(await gras(page), []); // rien d'affiché
    await page.locator('.hero [data-reveal="essai"]').click();
    assert.match(await page.locator(".hero").innerText(), /20 – 7/);
    if(course.length){
      await page.locator('.row [data-reveal="evt-f1-77-course"]').click();
      assert.match(await page.locator("#main").innerText(), /M\. Verstappen/);
    }
    assert.deepEqual(await gras(page), []); // score du direct affiché : mener n'est pas gagner
    await page.locator('.hero [data-open="essai"]').click();
    await page.locator("#sheet h2 .duel").first().waitFor();
    assert.deepEqual(await gras(page), []);
    await page.locator("#closeSheet").click();
    fini = true;
    await plusTard(page, "2027-01-02T18:20:00+01:00");
    await page.locator('.row [data-open="essai"] .won').first().waitFor();
    assert.deepEqual([...new Set(await gras(page))].sort(), [...course, "Stade Toulousain"]);
    await page.locator('[data-reveal="essai"]').first().click();
    assert.deepEqual([...new Set(await gras(page))], course); // masqué de nouveau
    assert.deepEqual(erreurs, []);
  }
});

test("podium et combats : une ligne chacun, les commentaires dans la fiche", async t => {
  const joue = {venue:"Salle", date:"2027-01-02", time:"08:00", status:"finished", important:true};
  const {page, erreurs} = await ouvre(t, TELEPHONE, {ajout:[
    {...joue, id:"p1", sport:"moto", competition:"motogp", title:"MotoGP — Course, GP de France", result:"1. J. Zarco (sous la pluie) — 2. M. Márquez — 3. P. Acosta — Ducati championne"},
    {...joue, id:"p2", sport:"mma", competition:"ufc", title:"UFC 999 — Moicano vs. Nolan", result:"Nolan bat Moicano (KO, round 3, 1:28) et garde son titre ; co-main : Smith bat Brown (déc. unanime, 30-27, 29-28)"}]});
  await page.locator('#tabbar [data-go="results"]').click();
  const lignes = ou => page.locator(`${ou} .step`).evaluateAll(l => l.map(x => x.textContent));
  for(const id of ["p1", "p2"]) await page.locator(`[data-reveal="${id}"]`).click();
  assert.deepEqual(await lignes('[data-open="p1"]'), ["1J. Zarco", "2M. Márquez", "3P. Acosta"]);
  assert.deepEqual(await lignes('[data-open="p2"]'), ["KO, round 3, 1:28", "Smith bat Brown, déc. unanime"]);
  await page.locator('[data-open="p1"]').click();
  assert.deepEqual(await lignes("#sheet"), ["1J. ZarcoSous la pluie", "2M. Márquez", "3P. AcostaDucati championne"]);
  assert.deepEqual(erreurs, []);
});

test("résumés : une vidéo ouverte est marquée et quitte « À voir »", async t => {
  const {page, contexte, erreurs} = await ouvre(t, TELEPHONE);
  await contexte.route(/youtube|dailymotion/, r => r.fulfill({body:"vidéo"}));
  await page.locator('#tabbar [data-go="results"]').click();
  await page.locator('[data-result-only="resultTodo"]').click();
  const lien = page.locator("#found a[data-recap]").first(), id = await lien.getAttribute("data-recap");
  await Promise.all([contexte.waitForEvent("page"), lien.click()]);
  await page.locator(`#found [data-recap="${id}"]`).waitFor({state:"detached"});
  await page.locator('[data-result-only="resultTodo"]').click();
  await page.locator(`#found [data-open="${id}"]`).click();
  await page.getByText("Revoir le résumé sans spoil").waitFor();
  await page.locator("#sheet [data-watched]").click();
  assert.match(await page.locator("#sheet a[data-recap]").innerText(), /^Voir le résumé/);
  assert.deepEqual(erreurs, []);
});

test("face-à-face derrière l'œil, et calendrier limité à mes chaînes", async t => {
  const {page, erreurs} = await ouvre(t, TELEPHONE, {ajout:[
    {...LIGNE, id:"aller", title:"RC Toulon – Stade Toulousain (J1)", date:"2026-09-02", status:"finished", result:"12 – 34"},
    LIGNE, {...LIGNE, id:"ailleurs", title:"Lyon OU – Section Paloise (J99)", watch:["dazn"]}]});
  await page.locator('#tabbar [data-go="calendar"]').click();
  await page.locator('[data-cal-view="day"]').click();
  assert.equal(await page.locator('[data-open="ailleurs"]').count(), 1);
  await page.locator("#calMine").click();
  assert.equal(await page.locator('[data-open="ailleurs"]').count(), 0);
  await page.locator('[data-open="essai"]').click();
  assert.doesNotMatch(await page.locator("#form").textContent(), /12|34|Face/);
  await page.locator("[data-form]").click();
  assert.match(await page.locator("#form").textContent(), /Face-à-face.*RC Toulon 12 – 34 Stade Toulousain/);
  assert.deepEqual(erreurs, []);
});

test("pilotes suivis sous le podium, et règles de chaque sport", async t => {
  const {page, contexte, erreurs, texte} = await ouvre(t, TELEPHONE);
  await contexte.addInitScript(p => localStorage.setItem("agenda-sportif-prefs-v1", JSON.stringify(p)), {...PREFS, hideScores:false, teams:["moto::Fabio Quartararo", "moto::Pedro Acosta"]});
  await page.reload();
  await page.locator('#tabbar [data-go="results"]').click();
  await page.fill("#resultQuery", "finale de valence");
  const course = page.locator('#found [data-open="evt-49"]');
  await course.locator(".step").nth(3).waitFor();
  assert.match(await course.locator(".step").nth(3).textContent(), /^(\d+|NC)F\. Quartararo$/);
  assert.match(await course.locator(".step:has(.heart)").first().textContent(), /^3P\. Acosta/);
  await page.locator('#tabbar [data-go="settings"]').click();
  await page.locator('#main [data-go="rules"]').click();
  await page.locator(".rule").first().waitFor();
  const regles = JSON.parse(readFileSync(new URL("regles.json", RACINE), "utf8")).sports;
  for(const sport of Object.keys(regles)){
    await page.locator(`[data-rules-sport="${sport}"]`).click();
    assert.equal(await page.locator(".rule").count(), regles[sport].parties.length+(regles[sport].nouveau ? 1 : 0), sport);
  }
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.locator("#back").click();
  assert.match(await texte(), /Mes chaînes/);
  assert.deepEqual(erreurs, []);
});

/* ---------- Appareils reliés : le vrai synchro.js, derrière une adresse interceptée ---------- */

function service(){
  const base = new DatabaseSync(":memory:");
  const synchro = new Synchro({exec:(requete, ...valeurs) => { const lignes = base.prepare(requete).all(...valeurs); return {toArray:() => lignes}; }});
  const etat = {coupe:false, demandes:0};
  etat.branche = async contexte => {
    await contexte.route("**/notifications.json", r => r.fulfill({json:{url:"https://service.test"}}));
    await contexte.route("https://service.test/**", r => {
      if(etat.coupe) return r.abort();
      etat.demandes++;
      const q = r.request(), action = q.method() + " " + new URL(q.url()).pathname, entetes = {"Access-Control-Allow-Origin":"*", "Access-Control-Allow-Headers":"Content-Type", "Access-Control-Allow-Methods":"GET, PUT, POST, DELETE"};
      if(q.method() === "OPTIONS") return r.fulfill({status:204, headers:entetes});
      const [status, json] = synchro.repond(action, q.postDataJSON() || {}, Date.now()) || [404, {}];
      return r.fulfill({status, json, headers:entetes});
    });
  };
  return etat;
}
async function appareil(t, s, ecran, prefs){
  const contexte = await navigateur.newContext({...ecran, locale:"fr-FR", timezoneId:"Europe/Paris", serviceWorkers:"block"});
  t.after(() => contexte.close());
  await s.branche(contexte);
  const page = await contexte.newPage(), erreurs = [];
  page.on("pageerror", e => erreurs.push(e.message));
  await page.goto(adresse);
  if(prefs){ await page.evaluate(p => localStorage.setItem("agenda-sportif-prefs-v1", JSON.stringify(p)), prefs); await page.reload(); }
  await page.locator("#main *").first().waitFor();
  const lis = () => page.evaluate(() => JSON.parse(localStorage.getItem("agenda-sportif-prefs-v1")));
  // Ce que fait un retour sur l'appli.
  const revient = async () => { await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange"))); await page.waitForTimeout(400); };
  const ouvreLien = async () => { await page.locator('#tabbar [data-go="settings"]').click(); await page.locator('#main [data-go="link"]').click(); };
  const code = async () => { await page.locator("#linkCode").click(); return (await page.locator(".link-code").innerText()); };
  const saisit = async c => { await page.fill("#linkInput", c); await page.locator("#linkUse").click(); };
  return {page, contexte, erreurs, lis, revient, ouvreLien, code, saisit};
}
const regles = p => ({equipes:[...p.teams].sort(), chaines:[...p.channels].sort(), masque:p.hideScores, tennis:p.enabledSports.tennis, ordre:p.sportOrder});

test("appareils reliés : un PC neuf reprend le téléphone, puis chacun suit l'autre", async t => {
  const s = service();
  const tel = await appareil(t, s, TELEPHONE, {...PREFS, sportOrder:["rugby", "moto"], enabledSports:{tennis:false}, hideScores:false, colors:{rugby:"#1456D9"}, calView:"week"});
  const pc = await appareil(t, s, PC);
  await tel.ouvreLien();
  const code = await tel.code();
  assert.match(code, /^\d{4} \d{4}$/);
  assert.ok(await tel.page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await pc.page.locator('[data-go="link"]').click(); // depuis l'écran de bienvenue
  await pc.saisit("0000 0000");
  await pc.page.getByText("Ce code n'est pas le bon").waitFor();
  await pc.saisit(code);
  await pc.page.getByText("2 appareils reliés").waitFor();
  const a = await tel.lis(), b = await pc.lis();
  assert.deepEqual(regles(b), regles(a));
  assert.equal(b.colors.rugby, "#1456D9");
  assert.equal(b.calView, "month"); // propre à l'appareil
  await tel.page.getByText("2 appareils reliés").waitFor({timeout:8000}); // le téléphone l'apprend seul

  // Deux changements différents, chacun de son côté : les deux restent.
  await pc.page.locator('#tabbar [data-go="settings"]').first().click();
  await pc.page.locator('#main [data-sport-switch="volley"]').click();
  await tel.page.locator('#tabbar [data-go="settings"]').click();
  await tel.page.locator('#main [data-channel="canal"]').click();
  await pc.page.waitForTimeout(1300);
  await pc.revient(); await tel.revient();
  for(const x of [await tel.lis(), await pc.lis()]){
    assert.equal(x.enabledSports.volley, false);
    assert.deepEqual(x.channels, []);
  }
  // Au repos, rien ne tourne en boucle.
  const avant = s.demandes;
  await pc.page.waitForTimeout(1500);
  assert.ok(s.demandes - avant <= 2);

  // Hors ligne : le changement part au retour du réseau.
  s.coupe = true;
  await tel.page.locator('#main [data-sport-switch="boxe"]').click();
  await tel.page.waitForTimeout(1200);
  s.coupe = false;
  await tel.revient(); await pc.revient();
  assert.equal((await pc.lis()).enabledSports.boxe, false);

  // Délié, le PC garde ses réglages et ne suit plus.
  await pc.ouvreLien();
  await pc.page.locator("#linkLeave").click();
  await pc.page.getByText("n'est plus relié").waitFor();
  await tel.page.locator('#main [data-sport-switch="boxe"]').click();
  await tel.page.waitForTimeout(1200);
  await pc.revient();
  assert.equal((await pc.lis()).enabledSports.boxe, false);
  assert.deepEqual([...tel.erreurs, ...pc.erreurs], []);
});

for(const [garde, masque, sport] of [["theirs", true, "moto"], ["mine", false, "rugby"]]){
  test(`appareils reliés : deux appareils déjà réglés, on garde « ${garde} »`, async t => {
    const s = service(), vu = evenements.slice(0, 2).map(e => e.id);
    const tel = await appareil(t, s, TELEPHONE, {...PREFS, sportOrder:["moto"], seen:{[vu[0]]:1}});
    const pc = await appareil(t, s, PC, {teams:["rugby::Ulster"], channels:["dazn"], hideScores:false, sportOrder:["rugby"], seen:{[vu[1]]:1}});
    await tel.ouvreLien(); await pc.ouvreLien();
    await pc.saisit(await tel.code());
    await pc.page.locator(`[data-link-keep="${garde}"]`).click();
    await pc.page.getByText("2 appareils reliés").waitFor();
    await pc.page.waitForTimeout(300);
    await tel.revient();
    const a = await tel.lis(), b = await pc.lis();
    assert.deepEqual(regles(a), regles(b));
    assert.deepEqual(regles(b), {equipes:["handball::France", "rugby::Stade Toulousain", "rugby::Ulster"], chaines:["canal", "dazn"], masque, tennis:true, ordre:[sport]});
    for(const x of [a, b]) assert.deepEqual(Object.keys(x.seen).sort(), [...vu].sort());
    assert.deepEqual([...tel.erreurs, ...pc.erreurs], []);
  });
}

test("accueil : les matchs finis du jour ont leur bloc, sous ceux à venir", async t => {
  const fini = {...LIGNE, id:"fini", title:"Équipe finie – Adversaire (J99)", time:"18:30", status:"finished", result:"20 – 10"};
  const {page, erreurs, texte} = await ouvre(t, TELEPHONE, {quand:"2027-01-02T19:00:00+01:00", ajout:[fini, {...LIGNE, id:"soir", time:"21:30"}]});
  const lu = await texte();
  assert.ok(lu.indexOf("Terminés aujourd'hui") > lu.indexOf("Aujourd'hui samedi 2 janvier"), "le bloc manque ou passe avant");
  assert.equal(await page.locator('.done-today [data-open="fini"]').count(), 1);
  assert.equal(await page.locator('.rows:not(.done-today) [data-open="fini"]').count(), 0);
  assert.equal(await page.locator(".older [data-open=fini], .older [data-recap=fini]").count(), 0); // plus dans « À rattraper »
  assert.deepEqual(erreurs, []);
});

test("semaine : les jours passés et vides tiennent en une ligne", async t => {
  const {page, erreurs, texte} = await ouvre(t, TELEPHONE);
  await page.locator('#tabbar [data-go="calendar"]').click();
  await page.getByRole("button", {name:"Semaine", exact:true}).click();
  const lu = await texte();
  assert.match(lu, /Lundi à vendredi/);
  assert.doesNotMatch(lu, /Mardi 29 décembre/);
  assert.match(lu, /Samedi 2 janvier/);
  assert.deepEqual(erreurs, []);
});

test("moto : l'affiche est la course du Grand Prix, ses séances dessous", async t => {
  const {page, erreurs} = await ouvre(t, TELEPHONE);
  await page.locator('.chips [data-sport="moto"], .chips button:has-text("Moto")').first().click();
  const affiche = (await page.locator("#main .hero").innerText()).replace(/\s+/g, " ");
  assert.match(affiche, /GP Thaïlande Course/);
  assert.match(affiche, /ven\. 10:00 qualification du sprint/);
  assert.match(affiche, /Dimanche 7 mars/);
  // Tout l'encadré dans la police du texte, sans gras ni italique.
  const polices = await page.locator("#main .hero, #main .hero *").evaluateAll(l => [...new Set(l.filter(x => !x.closest("svg")).map(x => { const s = getComputedStyle(x); return [s.fontFamily.split(",")[0], s.fontStyle, s.fontWeight].join(" "); }))]);
  assert.equal(polices.length, 1, polices.join(" / "));
  assert.match(polices[0], /Barlow"? normal [45]00$/);
  assert.deepEqual(erreurs, []);
});

test("réglages : état des sources, en panne puis rétabli", async t => {
  // Le service de notifications répond : sinon « injoignable » chasse parfois le message attendu.
  const {page, erreurs, texte} = await ouvre(t, TELEPHONE, {direct:url => url.endsWith("/etat") && {pannes:{}}});
  await page.route("**/etat.json*", r => r.fulfill({json:{pannes:{MotoGP:"2027-01-01"}, saisons:{"rugby::top14":"2026-06-27"}}}));
  await page.reload();
  await page.locator("#main .hero").waitFor();
  await page.locator('#tabbar [data-go="settings"]').click();
  await page.getByText("ne répond plus depuis le 1er janvier").waitFor();
  assert.match(await texte(), /Top 14 : dernier match le 27 juin/);
  await page.unroute("**/etat.json*");
  await page.reload();
  await page.locator("#main .hero").waitFor();
  await page.locator('#tabbar [data-go="settings"]').click();
  await page.getByText("Toutes les sources répondent.").waitFor();
  assert.deepEqual(erreurs, []);
});
