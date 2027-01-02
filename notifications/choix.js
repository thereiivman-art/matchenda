// Quoi envoyer, à qui et quand. Aucun accès au réseau : tout se teste avec `node --test`.
import {BROADCASTERS, compOf, compKey, compLabel, feedersOf, hasTime, joinTitle, maskedTitle, teamKeys} from "./partage.js";

const MINUTE = 60000;
const FIN_DE_NUIT = 5;    // comme NIGHT_END dans index.html : la nuit appartient à la veille
const FIN_DU_SILENCE = 8; // l'option « pas la nuit » se tait de minuit à 8 h
export const DELAIS = [5, 15, 60, "veille"];

/* ---------- Heures de Paris ---------- */

// "2027-01-02 21:00"
export function aParis(ms){ return new Date(ms).toLocaleString("sv-SE", {timeZone:"Europe/Paris"}).slice(0, 16); }
function decalage(ms){ return Date.parse(aParis(ms).replace(" ", "T") + "Z") - Math.floor(ms / MINUTE) * MINUTE; }
export function depuisParis(date, heure){
  const brut = Date.parse(`${date}T${heure}Z`);
  return brut - decalage(brut - decalage(brut));
}
function jourAvant(date){ return new Date(Date.parse(date + "T12:00Z") - 86400000).toISOString().slice(0, 10); }
function deNuit(e){ return hasTime(e) ? Number(e.time.slice(0, 2)) < FIN_DE_NUIT : /nuit du \d+ au \d+/.test(e.title); }
export function jourDe(e){ return deNuit(e) ? jourAvant(e.date) : e.date; }

/* ---------- Réglages envoyés par l'appli ---------- */

const texte = v => typeof v === "string" && v.length < 100;
const liste = (v, garde) => Array.isArray(v) ? v.filter(garde).slice(0, 300) : [];

// Ne garde que ce qui est attendu : la requête peut venir de n'importe qui.
export function nettoie(r){
  r = r && typeof r === "object" ? r : {};
  const evenements = {};
  for(const [id, delais] of Object.entries(r.evenements || {}).slice(0, 300))
    if(texte(id)) evenements[id] = liste(delais, d => DELAIS.includes(d));
  return {
    delais: liste(r.delais, d => DELAIS.includes(d)),
    equipes: liste(r.equipes, texte),
    competitions: liste(r.competitions, texte),
    pilotes: liste(r.pilotes, texte), // compétitions des pilotes suivis
    coupees: liste(r.coupees, texte),
    importants: !!r.importants, matin: !!r.matin, resumes: !!r.resumes, horaires: !!r.horaires, silence: !!r.silence,
    pannes: r.pannes !== false, // un abonnement d'avant ce réglage est prévenu aussi
    masque: r.masque !== false, vus: liste(r.vus, texte), // résultats masqués dans l'appli, sauf ceux déjà vus
    evenements
  };
}

function interesse(e, r){
  const cle = compKey(e.sport, e.competition);
  if(r.coupees.includes(cle)) return false;
  const suivi = teamKeys(e).some(k => r.equipes.includes(k));
  if(e.followOnly && !suivi) return false; // premiers tours de tennis
  // Des compétitions choisies dans un sport : les matchs à ne pas manquer des autres ne comptent plus. Même règle que notifDelays.
  const restreint = r.competitions.some(c => c.startsWith(e.sport + "::"));
  return (r.importants && !!e.important && !restreint) || r.competitions.includes(cle) || r.pilotes.includes(cle) || suivi;
}
function choisi(e, r){ return e.id in r.evenements ? r.evenements[e.id].length > 0 : interesse(e, r); }

/* ---------- Messages ---------- */

// « Demi-finale, affiche masquée » tant que l'affiche dévoilerait un qualifié. Même règle que hiddenNames dans index.html.
// Un abonnement enregistré avant ce réglage n'a ni masque ni vus : il est masqué.
function ligne(e, r, evenements){
  const vus = r.vus || [];
  if(r.masque === false || vus.includes("t:" + e.id)) return joinTitle(maskedTitle(e, []));
  return joinTitle(maskedTitle(e, feedersOf(e, evenements).map(f => !!f && !vus.includes(f.id))));
}

function chaine(e){
  const ids = (e.watch ? e : compOf(e.sport, e.competition)).watch || [];
  const b = ids.map(id => BROADCASTERS[id]).find(Boolean);
  return b ? " sur " + b.label.replace(/ \(.*/, "") : "";
}
function competition(e){ return compLabel(e).replace(/ \(.*/, ""); }
function quand(e, delai){
  if(delai !== "veille") return `Dans ${delai === 60 ? "1 h" : delai + " min"}, à ${e.time}`;
  return deNuit(e) ? `Dans la nuit de demain, à ${e.time}` : `Demain à ${e.time}`;
}
function enListe(lignes){
  return lignes.length <= 5 ? lignes.join("\n") : lignes.slice(0, 4).join("\n") + `\net ${lignes.length - 4} autres`;
}

// Chaque message : {cles, titre, corps, id}. Les clés évitent d'envoyer deux fois la même chose.
export function aEnvoyer(evenements, r, maintenant){
  const messages = [], paris = aParis(maintenant), aujourdhui = paris.slice(0, 10), heure = Number(paris.slice(11, 13));
  const silence = r.silence && heure < FIN_DU_SILENCE;

  const groupes = new Map(); // même délai et même heure de début
  for(const e of evenements){
    if(e.status !== "upcoming" || !hasTime(e)) continue;
    const perso = e.id in r.evenements;
    if(silence && !perso) continue;
    const debut = depuisParis(e.date, e.time);
    for(const delai of perso ? r.evenements[e.id] : interesse(e, r) ? r.delais : []){
      const prevu = delai === "veille" ? depuisParis(jourAvant(jourDe(e)), "20:00") : debut - delai * MINUTE;
      // 10 minutes de marge si un envoi échoue ; au-delà, le rappel n'a plus de sens.
      if(maintenant < prevu || maintenant >= debut || maintenant - prevu >= 10 * MINUTE) continue;
      const g = `${delai}|${debut}`;
      if(!groupes.has(g)) groupes.set(g, []);
      groupes.get(g).push({cle:`${e.id}|${delai}|${debut}`, e, delai});
    }
  }
  for(const g of groupes.values()){
    if(g.length >= 3) messages.push({ // un samedi de Top 14 : un seul message
      cles:g.map(x => x.cle), titre:`${g.length} rendez-vous`, corps:quand(g[0].e, g[0].delai) + "\n" + enListe(g.map(x => ligne(x.e, r, evenements)))
    });
    else for(const {cle, e, delai} of g) messages.push({
      cles:[cle], titre:ligne(e, r, evenements), corps:`${quand(e, delai)}${chaine(e)} (${competition(e)})`, id:e.id
    });
  }

  if(r.matin && heure === 9 && Number(paris.slice(14, 16)) < 30){
    const jour = evenements.filter(e => e.status !== "finished" && jourDe(e) === aujourdhui && choisi(e, r))
      .sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time));
    if(jour.length) messages.push({
      cles:[`matin|${aujourdhui}`], titre:jour.length > 1 ? `Aujourd'hui : ${jour.length} rendez-vous` : "Aujourd'hui",
      corps:enListe(jour.map(e => (hasTime(e) ? e.time + " " : "") + ligne(e, r, evenements))), id:jour.length === 1 ? jour[0].id : undefined
    });
  }
  return messages;
}

// Résumés vidéo parus depuis la dernière fois. Jamais le score.
export function resumesAEnvoyer(evenements, r, nouveaux){
  if(!r.resumes) return [];
  const vus = evenements.filter(e => nouveaux.includes(e.id) && choisi(e, r));
  if(vus.length >= 3) return [{cles:vus.map(e => "resume|" + e.id), titre:`${vus.length} résumés disponibles`, corps:enListe(vus.map(e => ligne(e, r, evenements)))}];
  return vus.map(e => ({cles:["resume|" + e.id], titre:"Résumé disponible", corps:`${ligne(e, r, evenements)} (${competition(e)})`, id:e.id}));
}

/* ---------- Horaires fixés ou changés ---------- */

const JOURS = ["dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"];
const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
function enLettres(date){
  const d = new Date(date + "T12:00Z");
  return `${JOURS[d.getUTCDay()]} ${d.getUTCDate() === 1 ? "1er" : d.getUTCDate()} ${MOIS[d.getUTCMonth()]}`;
}
// {identifiant: "2027-01-02 21:05"} des évènements à venir.
export function horairesDe(evenements, aujourdhui){
  return Object.fromEntries(evenements.filter(e => e.status === "upcoming" && e.date >= aujourdhui && compOf(e.sport, e.competition))
    .map(e => [e.id, `${e.date} ${e.time}`]));
}
/* Évènements dont l'heure vient d'être connue ou a changé. Moins de 10 minutes d'écart : les sources ne sont pas
   d'accord entre elles, ce n'est pas un changement. Au tennis, l'heure bouge toute la journée : jamais. */
export function horairesChanges(evenements, connus, aujourdhui){
  return evenements.filter(e => {
    const avant = connus[e.id];
    if(!avant || e.status !== "upcoming" || !hasTime(e) || e.date < aujourdhui || e.sport === "tennis" || !compOf(e.sport, e.competition)) return false;
    return !/\d\d:\d\d$/.test(avant) || Math.abs(depuisParis(e.date, e.time) - depuisParis(...avant.split(" "))) >= 10 * MINUTE;
  }).map(e => ({...e, avant:connus[e.id], feeders:feedersOf(e, evenements).map(f => f && {id:f.id})}));
}
export function horairesAEnvoyer(changes, r, maintenant){
  if(!r.horaires) return [];
  const utiles = changes.filter(e => depuisParis(e.date, e.time) > maintenant &&
    (e.id in r.evenements ? r.evenements[e.id].length : interesse(e, {...r, importants:false, competitions:[], pilotes:[]})));
  const moment = e => `${enLettres(e.date)} à ${e.time}`, cles = e => `horaire|${e.id}|${e.date} ${e.time}`;
  if(utiles.length >= 3) return [{cles:utiles.map(cles), titre:`${utiles.length} horaires fixés ou changés`, corps:enListe(utiles.map(e => `${ligne(e, r, [])} : ${moment(e)}`))}];
  return utiles.map(e => ({cles:[cles(e)], titre:/\d\d:\d\d$/.test(e.avant) ? "Horaire changé" : "Horaire fixé",
    corps:`${ligne(e, r, [])} : ${moment(e)} (${competition(e)})`, id:e.id}));
}

/* ---------- Pannes ---------- */

const ATTENTE_PANNE = 3; // jours : une source refuse parfois les requêtes un moment, la mise à jour suivante rattrape
/* etat : contenu d'etat.json (maj/etat.py), plus ce que le service constate lui-même ({source: date}).
   Un message par état : les clés changent quand une panne s'ajoute, et le service oublie ses envois au bout
   de trois jours, ce qui fait un rappel tant que rien n'est réparé. De jour seulement. */
export function pannesAEnvoyer(etat, r, maintenant){
  const paris = aParis(maintenant), aujourdhui = paris.slice(0, 10), heure = Number(paris.slice(11, 13));
  if(!r.pannes || !etat || heure < 9 || heure >= 21) return [];
  const limite = new Date(Date.parse(aujourdhui + "T12:00Z") - ATTENTE_PANNE * 86400000).toISOString().slice(0, 10);
  const date = v => typeof v === "string" && /^\d{4}-\d\d-\d\d$/.test(v);
  const durables = Object.entries(etat.pannes || {}).filter(([nom, depuis]) => texte(nom) && date(depuis) && depuis <= limite).sort();
  const saisons = Object.entries(etat.saisons || {}).filter(([comp, fin]) => texte(comp) && date(fin)).sort();
  const messages = [];
  if(durables.length) messages.push({cles:durables.map(([nom, depuis]) => `panne|${nom}|${depuis}`),
    titre:durables.length > 1 ? `${durables.length} sources en panne` : "Source en panne",
    corps:enListe(durables.map(([nom, depuis]) => `${nom}, depuis le ${enLettres(depuis).replace(/^\S+ /, "")}`)) + "\nDétail dans Réglages."});
  // Une saison finie se signale une fois : le service garde la liste de celles déjà annoncées (champ « une fois »).
  if(saisons.length) messages.push({cles:saisons.map(([comp, fin]) => `saison|${comp}|${fin}`), unefois:true,
    titre:"Saison à renouveler", corps:enListe(saisons.map(([comp]) => (compOf(...comp.split("::")) || {label:comp}).label.replace(/ \(.*/, ""))) +
      "\nLe script de mise à jour attend les réglages de la saison suivante."});
  return messages;
}

// Les évènements des jours utiles. Le match qu'une affiche dévoilerait peut être plus ancien : on note
// seulement son identifiant avant de couper, pour garder un calendrier léger.
export function fenetre(evenements, de, a){
  return evenements.filter(e => e.date >= de && e.date <= a && compOf(e.sport, e.competition))
    .map(e => ({...e, feeders:feedersOf(e, evenements).map(f => f && {id:f.id})}));
}

/* ---------- Mises à jour du calendrier ---------- */

// Heures de Paris où lancer chaque action de .github/workflows : après les matchs du soir, au réveil
// (nuits américaines), à midi et avant la soirée.
const HORAIRES = {
  maj: ["06:30", "12:40", "18:40", "23:25"],
  resumes: ["07:10", "12:15", "19:10", "23:40"],
  tennis: ["00:50", "03:50", "06:50", "09:50", "13:20", "15:50", "19:20", "21:50"]
};
const MOIS_TENNIS = [1, 2, 5, 6, 7, 8, 9]; // l'action s'arrête d'elle-même hors d'un Grand Chelem
export function actionsALancer(maintenant){
  const paris = aParis(maintenant), heure = paris.slice(11), mois = Number(paris.slice(5, 7));
  return Object.keys(HORAIRES).filter(a => HORAIRES[a].includes(heure) && (a !== "tennis" || MOIS_TENNIS.includes(mois)));
}

/* Résultats : minutes entre le début et la fin habituelle, pour les compétitions qu'un script suit. À partir de là,
   l'action « Résultats » est lancée tous les quarts d'heure, deux heures au plus, jusqu'à ce que le résultat arrive. */
const FINS = {
  top14:110, champcup:110, challengecup:110, "six-nations":110, "cdm-rugby":110, ldc:115, ligue1:115, "mondial-hand":90,
  motogp:50, moto2:45, moto3:45, f1:100, ufc:180, lec:110, lcs:110, lck:110, lpl:110, worlds:110
};
export function resultatsAttendus(evenements, maintenant){
  if(Math.floor(maintenant / MINUTE) % 15 !== 10) return false;
  return evenements.some(e => {
    if(e.status === "finished" || !hasTime(e) || !FINS[e.competition]) return false;
    const fin = depuisParis(e.date, e.time) + FINS[e.competition] * MINUTE;
    return maintenant >= fin && maintenant < fin + 120 * MINUTE;
  });
}
