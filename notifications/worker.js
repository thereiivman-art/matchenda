/* Service de notifications de Matchenda (Cloudflare Workers, offre gratuite).
   Chaque minute, il compare le calendrier en ligne aux réglages de chaque appareil abonné.
   Il relaie aussi quelques scores en direct (direct.js).
   Il garde l'adresse de notification de l'appareil et ses réglages, et les réglages communs
   des appareils reliés entre eux (synchro.js).
   Mis en ligne par .github/workflows/notifications.yml. */
import {DurableObject} from "cloudflare:workers";
import {actionsALancer, aEnvoyer, aParis, fenetre, horairesAEnvoyer, horairesChanges, horairesDe, nettoie, pannesAEnvoyer, resumesAEnvoyer, resultatsAttendus} from "./choix.js";
import {direct} from "./direct.js";
import {envoie, nouvellesCles} from "./push.js";
import {Synchro} from "./synchro.js";

const RELECTURE = 10 * 60000;   // le calendrier est relu toutes les 10 minutes
const ATTENTE_ESSAI = 3000;     // le temps de fermer l'appli et de verrouiller le téléphone (l'appli annonce 3 secondes)
const MAX_ABONNES = 200, MAX_ENVOIS = 40; // l'offre gratuite limite à 50 requêtes par passage
// Seulement les services de notification des navigateurs, pour ne pas servir de relais vers d'autres sites.
const SERVICES = /^https:\/\/([a-z0-9-]+\.)*(push\.apple\.com|fcm\.googleapis\.com|push\.services\.mozilla\.com|notify\.windows\.com)\//;

export class Service extends DurableObject {
  constructor(ctx, env){
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.sql.exec("CREATE TABLE IF NOT EXISTS abonnes (adresse TEXT PRIMARY KEY, p256dh TEXT, auth TEXT, regles TEXT, essai INTEGER DEFAULT 0)");
    this.sql.exec("CREATE TABLE IF NOT EXISTS envois (adresse TEXT, cle TEXT, quand INTEGER, PRIMARY KEY (adresse, cle))");
    this.reglages = new Synchro(this.sql);
  }
  direct(nom){ return direct(nom, this.env, this.ctx.storage, Date.now()); }
  synchro(action, demande){ return this.reglages.repond(action, demande, Date.now()); }

  async cles(){
    let cles = await this.ctx.storage.get("cles");
    if(!cles){
      const neuves = await nouvellesCles();
      cles = await this.ctx.storage.get("cles"); // une autre requête a pu passer entre-temps
      if(!cles) await this.ctx.storage.put("cles", cles = neuves);
    }
    return cles;
  }
  async clePublique(){ return (await this.cles()).publique; }

  abonne({adresse, p256dh, auth, regles}){
    const connu = this.sql.exec("SELECT 1 FROM abonnes WHERE adresse = ?", adresse).toArray().length;
    if(!connu && this.sql.exec("SELECT COUNT(*) AS n FROM abonnes").one().n >= MAX_ABONNES) return false;
    this.sql.exec("INSERT INTO abonnes (adresse, p256dh, auth, regles) VALUES (?, ?, ?, ?) ON CONFLICT (adresse) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth, regles = excluded.regles",
      adresse, p256dh, auth, JSON.stringify(nettoie(regles)));
    return true;
  }
  oublie(adresse){
    this.sql.exec("DELETE FROM abonnes WHERE adresse = ?", adresse);
    this.sql.exec("DELETE FROM envois WHERE adresse = ?", adresse);
  }

  // Donne le code du service de notification, 0 s'il est injoignable.
  async envoie(abonne, message){
    let code = 0;
    try{ code = (await envoie(abonne, message, await this.cles(), this.env.SITE)).status; }catch(e){ console.error("envoi", e); }
    if(code === 404 || code === 410) this.oublie(abonne.adresse); // appli supprimée ou notifications coupées
    else if(code < 200 || code > 299) console.error("envoi refusé", code);
    return code;
  }
  abonneA(adresse){ return this.sql.exec("SELECT * FROM abonnes WHERE adresse = ?", adresse).toArray()[0]; }
  // Accepte ou refuse l'essai ; l'envoi suit, quelques secondes plus tard.
  demandeEssai(adresse){
    const abonne = this.abonneA(adresse);
    if(!abonne) return 404;
    if(Date.now() - abonne.essai < 5000) return 429;
    this.sql.exec("UPDATE abonnes SET essai = ? WHERE adresse = ?", Date.now(), adresse);
    return 200;
  }
  async essai(adresse){
    const abonne = this.abonneA(adresse);
    if(abonne) await this.envoie(abonne, {cles:["essai"], titre:"Matchenda", corps:"Les notifications marchent sur cet appareil."});
  }

  async lis(fichier){
    const r = await fetch(this.env.SITE + fichier, {cf:{cacheTtl:0}});
    if(!r.ok) throw new Error(`${fichier} : HTTP ${r.status}`);
    return r.json();
  }
  async calendrier(maintenant){
    let c = await this.ctx.storage.get("calendrier");
    if(c && maintenant - c.lu < RELECTURE) return c;
    try{
      const [evenements, resumes, etat] = await Promise.all([this.lis("events.json"), this.lis("resumes.json"), this.lis("etat.json").catch(() => null)]);
      const de = aParis(maintenant - 5 * 86400000).slice(0, 10), a = aParis(maintenant + 3 * 86400000).slice(0, 10);
      const aujourdhui = aParis(maintenant).slice(0, 10), connus = await this.ctx.storage.get("horaires");
      await this.ctx.storage.put("calendrier-horaires", horairesDe(evenements.events, aujourdhui));
      c = {lu:maintenant, changes:connus ? horairesChanges(evenements.events, connus, aujourdhui) : [], nouveaux:true, evenements:fenetre(evenements.events, de, a), resumes:Object.keys(resumes), etat};
      await this.ctx.storage.put("calendrier", c);
    }catch(e){
      console.error("calendrier", e); // on garde le précédent
    }
    return c;
  }

  async constats(){ return await this.ctx.storage.get("constats") || {}; }
  // Ce que le service voit tomber lui-même : {source: date de début}. ok : la source remarche.
  async signale(nom, ok, maintenant){
    const constats = await this.ctx.storage.get("constats") || {};
    if(ok ? !(nom in constats) : nom in constats) return;
    if(ok) delete constats[nom]; else constats[nom] = aParis(maintenant).slice(0, 10);
    await this.ctx.storage.put("constats", constats);
  }

  async resultatsAttendus(maintenant){
    const c = await this.calendrier(maintenant);
    return !!c && resultatsAttendus(c.evenements, maintenant);
  }

  async passage(maintenant){
    if(this.enCours) return 0; // un passage trop long ne doit pas envoyer deux fois
    this.enCours = true;
    try{ return await this.previens(maintenant); }finally{ this.enCours = false; }
  }
  async previens(maintenant){
    const abonnes = this.sql.exec("SELECT * FROM abonnes").toArray();
    if(!abonnes.length) return 0;
    const c = await this.calendrier(maintenant);
    if(!c) return 0;
    this.sql.exec("DELETE FROM envois WHERE quand < ?", maintenant - 3 * 86400000);

    // Résumés parus depuis le dernier passage de jour ; rien au premier, ni la nuit.
    let nouveaux = [], changes = [];
    if(Number(aParis(maintenant).slice(11, 13)) >= 8){
      const connus = await this.ctx.storage.get("resumes");
      if(connus) nouveaux = c.resumes.filter(id => !connus.includes(id));
      if(!connus || nouveaux.length) await this.ctx.storage.put("resumes", c.resumes);
      if(c.nouveaux){ // une fois par relecture du calendrier ; la nuit, les changements attendent
        changes = c.changes;
        await this.ctx.storage.put("horaires", await this.ctx.storage.get("calendrier-horaires"));
        await this.ctx.storage.put("calendrier", {...c, changes:[], nouveaux:false});
      }
    }

    // Pannes : celles des scripts (etat.json) et celles que le service constate lui-même (signale).
    const constats = await this.ctx.storage.get("constats") || {}, dites = await this.ctx.storage.get("saisons-dites") || {};
    const etat = {pannes:{...(c.etat && c.etat.pannes), ...constats}, saisons:c.etat && c.etat.saisons};
    let envois = 0;
    for(const abonne of abonnes){
      const regles = nettoie(JSON.parse(abonne.regles)); // peut dater d'une version précédente
      for(const m of [...aEnvoyer(c.evenements, regles, maintenant), ...resumesAEnvoyer(c.evenements, regles, nouveaux), ...horairesAEnvoyer(changes, regles, maintenant), ...pannesAEnvoyer(etat, regles, maintenant)]){
        if(m.unefois){ // au-delà des trois jours que durent les envois
          m.cles = m.cles.filter(cle => !(dites[abonne.adresse] || []).includes(cle));
          if(!m.cles.length) continue;
        }
        const deja = m.cles.every(cle => this.sql.exec("SELECT 1 FROM envois WHERE adresse = ? AND cle = ?", abonne.adresse, cle).toArray().length);
        if(deja || envois >= MAX_ENVOIS) continue;
        envois++;
        const code = await this.envoie(abonne, m);
        if(code === 404 || code === 410) break;
        if(code >= 200 && code <= 299){ // sinon, nouvel essai au passage suivant
          for(const cle of m.cles) this.sql.exec("INSERT OR REPLACE INTO envois (adresse, cle, quand) VALUES (?, ?, ?)", abonne.adresse, cle, maintenant);
          if(m.unefois){
            dites[abonne.adresse] = [...(dites[abonne.adresse] || []), ...m.cles].slice(-50);
            await this.ctx.storage.put("saisons-dites", Object.fromEntries(Object.entries(dites).filter(([adresse]) => abonnes.some(a => a.adresse === adresse))));
          }
        }
      }
    }
    return envois;
  }
}

/* Lance les actions GitHub qui mettent à jour le calendrier : les horaires de GitHub ont souvent des heures
   de retard. Demande le secret DECLENCHEUR_TOKEN ; sans lui, rien n'est lancé d'ici. */
async function lanceActions(env, maintenant){
  if(!env.DECLENCHEUR_TOKEN) return;
  const actions = actionsALancer(maintenant);
  if(!actions.length && await service(env).resultatsAttendus(maintenant)) actions.push("resultats");
  for(const action of actions){
    const r = await fetch(`https://api.github.com/repos/${env.DEPOT}/actions/workflows/${action}.yml/dispatches`, {
      method:"POST", body:JSON.stringify({ref:"main"}),
      headers:{Authorization:"Bearer " + env.DECLENCHEUR_TOKEN, Accept:"application/vnd.github+json", "User-Agent":"matchenda"}
    }).catch(erreur => ({ok:false, status:erreur.message}));
    if(!r.ok) console.error("action non lancée", action, r.status); // jeton expiré ? les horaires de GitHub restent en secours
    // Refusé (401, 403, 404) : le jeton a expiré ou perdu ses droits. Une erreur passagère ne compte pas.
    if(r.ok || [401, 403, 404].includes(r.status)) await service(env).signale("Jeton GitHub (lancement des mises à jour)", r.ok, maintenant);
  }
}

function service(env){ return env.SERVICE.get(env.SERVICE.idFromName("matchenda")); }

export default {
  async scheduled(passage, env, ctx){
    ctx.waitUntil(lanceActions(env, passage.scheduledTime)); // ne retarde pas les notifications
    await service(env).passage(passage.scheduledTime);
  },

  async fetch(requete, env, ctx){
    const entetes = {"Access-Control-Allow-Origin":new URL(env.SITE).origin, "Access-Control-Allow-Methods":"GET, PUT, POST, DELETE", "Access-Control-Allow-Headers":"Content-Type", "Access-Control-Max-Age":"86400"};
    const reponse = (code, corps = {}) => Response.json(corps, {status:code, headers:entetes});
    const action = requete.method + " " + new URL(requete.url).pathname;
    if(requete.method === "OPTIONS") return new Response(null, {status:204, headers:entetes});
    if(action === "GET /cle") return reponse(200, {cle:await service(env).clePublique()});
    if(action === "GET /etat") return reponse(200, {pannes:await service(env).constats()}); // pour la page Réglages
    const source = action.match(/^GET \/direct\/(\w+)$/);
    if(source) return reponse(...await service(env).direct(source[1]));

    let demande;
    try{
      const texte = await requete.text();
      demande = texte.length <= 60000 && JSON.parse(texte);
    }catch(e){ /* traité juste après */ }
    if(/^(POST|DELETE) \/(liaison|liaison\/code|synchro)$/.test(action)){
      const faite = demande && typeof demande === "object" && await service(env).synchro(action, demande);
      return faite ? reponse(...faite) : reponse(400);
    }
    const permis = a => typeof a === "string" && a.length < 1000 && (SERVICES.test(a) || (!!env.SERVICE_D_ESSAI && a.startsWith(env.SERVICE_D_ESSAI)));
    if(!demande || !permis(demande.adresse)) return reponse(400);

    if(action === "PUT /abonnement"){
      if(!/^[\w-]{87}$/.test(demande.p256dh) || !/^[\w-]{22}$/.test(demande.auth)) return reponse(400);
      return reponse(await service(env).abonne(demande) ? 200 : 503);
    }
    if(action === "DELETE /abonnement"){ await service(env).oublie(demande.adresse); return reponse(200); }
    if(action === "POST /essai"){
      const code = await service(env).demandeEssai(demande.adresse);
      // La réponse part tout de suite : l'appli peut être fermée pendant l'attente.
      if(code === 200) ctx.waitUntil(new Promise(suite => setTimeout(suite, ATTENTE_ESSAI)).then(() => service(env).essai(demande.adresse)));
      return reponse(code);
    }
    return reponse(404);
  }
};
