// Scores en direct des sources que la page ne peut pas lire elle-même : MotoGP refuse les autres sites,
// PandaScore (LoL) et Highlightly (hand, volley) demandent une clé, gardée ici. Foot, rugby, F1, MMA et tennis :
// la page les lit chez ESPN (voir « Le direct » dans index.html).
// La réponse est gardée `duree` : peu importe combien d'appareils demandent. Rien n'est lu si personne ne demande.

const MINUTE = 60000;
const LIGUES_LOL = "4197,4198,293,294,297"; // les mêmes que LOL dans maj/maj.py

export const SOURCES = {
  moto:{duree:20000, demandes:() => ["https://api.motogp.pulselive.com/motogp/v1/timing-gateway/livetiming-lite"], trie:([d]) => moto(d)},
  lol:{duree:MINUTE, cle:"PANDASCORE_TOKEN", entete:cle => ({Authorization:"Bearer " + cle}),
    // « past » donne ceux qui viennent de finir.
    demandes:() => ["running?sort=-begin_at", "past?filter[status]=finished&sort=-end_at"].map(etat => `https://api.pandascore.co/lol/matches/${etat}&filter[league_id]=${LIGUES_LOL}&per_page=10`),
    trie:(listes, maintenant) => lol(listes.flat(), maintenant)},
  hand:highlightly("handball", hand),
  volley:highlightly("volleyball", volley)
};

/* Offre gratuite : 100 lectures par jour et par sport. Une toutes les 5 minutes au plus, moins souvent si
   ce qu'il reste ne tiendrait pas jusqu'au soir (UTC). */
function highlightly(sport, trie){
  return {duree:5 * MINUTE, parJour:95, cle:"HIGHLIGHTLY_KEY", entete:cle => ({"x-rapidapi-key":cle}), trie:listes => ({matchs:listes.flatMap(trie)}),
    // Peu après minuit, les matchs de la veille au soir se jouent encore.
    demandes:maintenant => [...new Set([maintenant - 3 * 60 * MINUTE, maintenant].map(jourUTC))].map(jour => `https://${sport}.highlightly.net/matches?date=${jour}&limit=100`)};
}
function jourUTC(ms){ return new Date(ms).toISOString().slice(0, 10); }

export function moto({head, rider}){
  const pilotes = Object.values(rider || {}).sort((a, b) => a.order - b.order).map(p => `${p.rider_name} ${p.rider_surname}`), j = String(head.datet);
  return {categorie:head.category, seance:head.session_shortname, jour:`${j.slice(0, 4)}-${j.slice(4, 6)}-${j.slice(6)}`, fini:head.session_status_id === "F", pilotes};
}

export function lol(matchs, maintenant){
  return {matchs:matchs.filter(m => m.opponents.length === 2 && (m.status === "running" || m.status === "finished" && maintenant - Date.parse(m.end_at) < 6 * 60 * MINUTE)).map(m => {
    const fini = m.status === "finished", score = m.opponents.map(o => (m.results || []).find(r => r.team_id === o.opponent.id)?.score);
    const manches = (m.games || []).filter(g => g.status === "finished").length;
    // Un score qui ne suit pas les manches déjà jouées n'est pas à jour : on ne dit que « en cours ».
    const sur = score.every(Number.isInteger) && (fini || m.number_of_games > 1 && score[0] + score[1] === manches);
    return {noms:m.opponents.map(o => o.opponent.name), score:sur ? score : null, fini, texte:fini || m.number_of_games < 2 || !sur ? "" : `manche ${manches + 1}`, spoil:manches > 1};
  })};
}

const ETATS_HAND = {"First half":"1re mi-temps", "Half time":"mi-temps", "Second half":"2e mi-temps", "Extra time":"prolongation", "Break time":"prolongation", "Penalties":"tirs au but"};
const SETS = ["first", "second", "third", "fourth", "fifth"];
const paire = v => { const m = String(v || "").match(/^(\d+) - (\d+)$/); return m ? [Number(m[1]), Number(m[2])] : null; };
function commences(reponse, lit){ // lit : {texte, spoil, sets} d'un match en cours ou fini, sinon null
  return (reponse.data || []).flatMap(m => {
    const etat = m.state?.description || "", fini = /^Finished/.test(etat), score = m.state?.score || {}, lu = lit(etat, score, fini);
    return lu ? [{noms:[m.homeTeam.name, m.awayTeam.name], femmes:/women/i.test(m.league?.name), score:paire(score.current), fini, ...lu}] : [];
  });
}
export function hand(reponse){
  return commences(reponse, (etat, score, fini) => fini || etat in ETATS_HAND ? {texte:ETATS_HAND[etat] || "", spoil:/Extra|Break|Penalties/.test(etat)} : null);
}
export function volley(reponse){
  return commences(reponse, (etat, score, fini) => {
    const n = SETS.findIndex(s => etat.toLowerCase() === s + " set") + 1;
    if(!fini && !n) return null;
    return {texte:n ? n + (n === 1 ? "er" : "e") + " set" : "", spoil:n > 3, sets:SETS.map(s => paire(score[s + "Set"])).filter(Boolean)}; // un 4e set dit que personne n'a gagné 3-0
  });
}

/* stock : {get, put} du service. Donne [code HTTP, réponse] ; un échec est gardé aussi longtemps qu'une réponse,
   pour ne pas insister auprès d'une source en panne. */
const enCours = new Map();
export async function direct(nom, env, stock, maintenant, lis = fetch){
  const source = Object.hasOwn(SOURCES, nom) ? SOURCES[nom] : null;
  if(!source) return [404, {}];
  const cle = source.cle && env[source.cle];
  if(source.cle && !cle) return [503, {}];
  if(!enCours.has(nom)) enCours.set(nom, relit(nom, source, cle, stock, maintenant, lis).finally(() => enCours.delete(nom)));
  return enCours.get(nom);
}
async function relit(nom, source, cle, stock, maintenant, lis){
  const garde = await stock.get("direct-" + nom), jour = jourUTC(maintenant), demandes = source.demandes(maintenant);
  const lectures = garde && garde.jour === jour ? garde.lectures : 0;
  const reste = (Date.parse(jour) + 86400000 - maintenant) * demandes.length / Math.max(1, (source.parJour || Infinity) - lectures);
  if(garde && maintenant - garde.lu < Math.max(source.duree, reste)) return garde.reponse;
  if(source.parJour && lectures >= source.parJour) return [503, {}];
  let reponse;
  try{
    const lus = await Promise.all(demandes.map(async url => {
      const r = await lis(url, {headers:{"User-Agent":"matchenda", ...(cle ? source.entete(cle) : {})}, signal:AbortSignal.timeout(8000)});
      if(!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }));
    reponse = [200, source.trie(lus, maintenant)];
  }catch(e){
    console.error("direct", nom, e.message);
    reponse = [502, {}];
  }
  await stock.put("direct-" + nom, {lu:maintenant, jour, lectures:lectures + demandes.length, reponse});
  return reponse;
}
