import {test} from "node:test";
import assert from "node:assert/strict";
import {direct, hand, lol, moto} from "./direct.js";

const H = Date.parse("2027-01-15T18:00Z");
const serie = plus => ({status:"running", number_of_games:3, opponents:[{opponent:{id:1, name:"Karmine Corp"}}, {opponent:{id:2, name:"Fnatic"}}],
  results:[{team_id:2, score:0}, {team_id:1, score:1}], games:[{status:"finished"}, {status:"running"}, {status:"not_started"}], ...plus});
function stock(){ const m = new Map(); return {get:async k => m.get(k), put:async (k, v) => { m.set(k, v); }}; }

test("direct LoL : le score suit les manches jouées, sinon il se tait", () => {
  assert.deepEqual(lol([serie()], H).matchs, [{noms:["Karmine Corp", "Fnatic"], score:[1, 0], fini:false, texte:"manche 2", spoil:false}]);
  assert.equal(lol([serie({results:[{team_id:1, score:0}, {team_id:2, score:0}]})], H).matchs[0].score, null);
  assert.equal(lol([serie({number_of_games:1, games:[{status:"running"}]})], H).matchs[0].score, null);
  assert.equal(lol([serie({status:"finished", end_at:"2027-01-10T18:00Z"})], H).matchs.length, 0);
});

test("direct moto : ordre des pilotes et séance", () => {
  const d = moto({head:{category:"MotoGP", session_shortname:"RAC", datet:20270307, session_status_id:"S"},
    rider:{2:{order:2, rider_name:"Marc", rider_surname:"MARQUEZ"}, 1:{order:1, rider_name:"Fabio", rider_surname:"QUARTARARO"}}});
  assert.deepEqual(d, {categorie:"MotoGP", seance:"RAC", jour:"2027-03-07", fini:false, pilotes:["Fabio QUARTARARO", "Marc MARQUEZ"]});
});

test("direct hand : seulement les matchs commencés", () => {
  const m = (description, current) => ({homeTeam:{name:"France"}, awayTeam:{name:"Norway"}, state:{description, score:{current}}});
  assert.deepEqual(hand({data:[m("Not started", null), m("Half time", "13 - 15")]}).matchs, [{noms:["France", "Norway"], score:[13, 15], fini:false, texte:"mi-temps", spoil:false}]);
});

test("direct : réponse gardée, clé obligatoire, plafond de lectures, panne", async () => {
  let lus = 0;
  const lis = async () => { lus++; return {ok:true, json:async () => ({data:[]})}; }, env = {HIGHLIGHTLY_KEY:"x"}, s = stock();
  assert.equal((await direct("hand", {}, s, H, lis))[0], 503);
  assert.equal((await direct("constructor", env, s, H, lis))[0], 404);
  await Promise.all([direct("hand", env, s, H, lis), direct("hand", env, s, H, lis)]);
  await direct("hand", env, s, H + 60000, lis);
  assert.equal(lus, 1);
  for(let i = 1; i < 120; i++) await direct("hand", env, s, Date.parse("2027-01-16T00:00Z") + i * 300000, lis);
  assert.equal(lus, 1 + 95);
  assert.equal((await direct("moto", env, stock(), H, async () => ({ok:false, status:403})))[0], 502);
});
