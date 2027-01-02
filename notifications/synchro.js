// Réglages partagés entre les appareils reliés. Aucun accès au réseau : tout se teste avec `node --test`.
// Un groupe d'appareils n'a pas de compte, seulement une clé secrète que chacun garde. Un nouvel appareil
// la reçoit contre un code à 8 chiffres, valable dix minutes et une seule fois.
// Les réglages sont une liste d'entrées, {"t:rugby::Stade Toulousain": 1} (voir flat dans index.html) :
// deux appareils qui changent deux choses différentes gardent les deux ; pour la même, le dernier arrivé l'emporte.

const DUREE_CODE = 10 * 60000;
const MAX_ESSAIS = 60;               // codes faux acceptés en dix minutes, tous appareils confondus
const MAX_GROUPES = 200, MAX_APPAREILS = 10, MAX_ENTREES = 8000;
const OUBLI = 400 * 86400000;        // appareil jamais revenu, ou match vu il y a plus d'un an
const ENTREE = /^[scfokrtvwhnem]:[^<>"]{1,150}$/;

export const TABLES = [
  "CREATE TABLE IF NOT EXISTS groupes (cle TEXT PRIMARY KEY, rev INTEGER DEFAULT 0)",
  "CREATE TABLE IF NOT EXISTS codes (code TEXT PRIMARY KEY, cle TEXT, fin INTEGER)",
  "CREATE TABLE IF NOT EXISTS appareils (cle TEXT, appareil TEXT, vu INTEGER, PRIMARY KEY (cle, appareil))",
  "CREATE TABLE IF NOT EXISTS entrees (cle TEXT, nom TEXT, valeur TEXT, rev INTEGER, quand INTEGER, PRIMARY KEY (cle, nom))",
  "CREATE INDEX IF NOT EXISTS entrees_rev ON entrees (cle, rev)"
];

const secret = v => typeof v === "string" && /^[0-9a-f]{32}$/.test(v);
function hasard(){ return [...crypto.getRandomValues(new Uint8Array(16))].map(o => o.toString(16).padStart(2, "0")).join(""); }
function huitChiffres(){
  let n;
  do n = crypto.getRandomValues(new Uint32Array(1))[0]; while(n >= 4200000000); // pas de chiffre plus fréquent qu'un autre
  return String(n % 100000000).padStart(8, "0");
}

export class Synchro {
  constructor(sql){
    this.sql = sql;
    this.rates = []; // heures des codes faux
    for(const table of TABLES) sql.exec(table);
  }
  lignes(requete, ...valeurs){ return this.sql.exec(requete, ...valeurs).toArray(); }

  efface(cle){ for(const table of ["groupes", "codes", "appareils", "entrees"]) this.sql.exec(`DELETE FROM ${table} WHERE cle = ?`, cle); }
  menage(maintenant){
    this.sql.exec("DELETE FROM codes WHERE fin < ?", maintenant);
    this.sql.exec("DELETE FROM appareils WHERE vu < ?", maintenant - OUBLI);
    for(const {cle} of this.lignes("SELECT cle FROM groupes WHERE cle NOT IN (SELECT cle FROM appareils) AND cle NOT IN (SELECT cle FROM codes)")) this.efface(cle);
  }

  // Donne [code HTTP, réponse], ou null si l'action n'est pas d'ici.
  repond(action, demande, maintenant){
    if(action === "POST /liaison") return this.nouveauCode(demande, maintenant);
    if(action === "POST /liaison/code") return this.utiliseCode(demande, maintenant);
    if(action === "POST /synchro") return this.echange(demande, maintenant);
    if(action === "DELETE /synchro") return this.quitte(demande);
    return null;
  }

  // Sans clé, crée un groupe ; avec, donne un code pour y ajouter un appareil.
  nouveauCode({cle}, maintenant){
    this.menage(maintenant);
    if(cle === undefined){
      if(this.lignes("SELECT COUNT(*) AS n FROM groupes")[0].n >= MAX_GROUPES) return [503, {}];
      cle = hasard();
      this.sql.exec("INSERT INTO groupes (cle) VALUES (?)", cle);
    }
    else if(!secret(cle)) return [400, {}];
    else if(!this.lignes("SELECT 1 FROM groupes WHERE cle = ?", cle).length) return [410, {}];
    this.sql.exec("DELETE FROM codes WHERE cle = ?", cle); // un seul code à la fois
    let code;
    do code = huitChiffres(); while(this.lignes("SELECT 1 FROM codes WHERE code = ?", code).length);
    this.sql.exec("INSERT INTO codes (code, cle, fin) VALUES (?, ?, ?)", code, cle, maintenant + DUREE_CODE);
    return [200, {cle, code, duree:DUREE_CODE}];
  }

  utiliseCode({code}, maintenant){
    this.rates = this.rates.filter(quand => maintenant - quand < DUREE_CODE);
    if(this.rates.length >= MAX_ESSAIS) return [429, {}];
    const trouve = typeof code === "string" && this.lignes("SELECT cle FROM codes WHERE code = ? AND fin >= ?", code, maintenant)[0];
    if(!trouve){ this.rates.push(maintenant); return [404, {}]; }
    this.sql.exec("DELETE FROM codes WHERE code = ?", code);
    return [200, {cle:trouve.cle}];
  }

  // Range les changements de l'appareil, puis lui donne tout ce qui a changé depuis sa dernière visite (rev).
  echange({cle, appareil, rev, changements}, maintenant){
    if(!secret(cle) || !secret(appareil) || !Number.isInteger(rev)) return [400, {}];
    const groupe = this.lignes("SELECT rev FROM groupes WHERE cle = ?", cle)[0];
    if(!groupe) return [410, {}];
    const connu = this.lignes("SELECT vu FROM appareils WHERE cle = ? AND appareil = ?", cle, appareil)[0];
    if(!connu && this.lignes("SELECT COUNT(*) AS n FROM appareils WHERE cle = ?", cle)[0].n >= MAX_APPAREILS) return [503, {}];
    if(!connu || maintenant - connu.vu > 86400000) this.sql.exec("INSERT OR REPLACE INTO appareils (cle, appareil, vu) VALUES (?, ?, ?)", cle, appareil, maintenant);

    const recus = Object.entries(changements && typeof changements === "object" ? changements : {}).slice(0, 500)
      .map(([nom, valeur]) => [nom, JSON.stringify(valeur)]).filter(([nom, valeur]) => ENTREE.test(nom) && valeur.length < 2000);
    if(recus.length){
      this.sql.exec("DELETE FROM entrees WHERE cle = ? AND quand < ? AND substr(nom, 1, 2) IN ('v:', 'w:', 'e:')", cle, maintenant - OUBLI);
      if(this.lignes("SELECT COUNT(*) AS n FROM entrees WHERE cle = ?", cle)[0].n + recus.length > MAX_ENTREES) return [413, {}];
      groupe.rev++;
      this.sql.exec("UPDATE groupes SET rev = ? WHERE cle = ?", groupe.rev, cle);
      for(const [nom, valeur] of recus) this.sql.exec("INSERT OR REPLACE INTO entrees (cle, nom, valeur, rev, quand) VALUES (?, ?, ?, ?, ?)", cle, nom, valeur, groupe.rev, maintenant);
    }
    const entrees = Object.fromEntries(this.lignes("SELECT nom, valeur FROM entrees WHERE cle = ? AND rev > ?", cle, rev).map(l => [l.nom, JSON.parse(l.valeur)]));
    return [200, {rev:groupe.rev, entrees, appareils:this.lignes("SELECT COUNT(*) AS n FROM appareils WHERE cle = ?", cle)[0].n}];
  }

  // Le dernier appareil parti, il ne reste rien.
  quitte({cle, appareil}){
    if(!secret(cle) || !secret(appareil)) return [400, {}];
    this.sql.exec("DELETE FROM appareils WHERE cle = ? AND appareil = ?", cle, appareil);
    if(!this.lignes("SELECT 1 FROM appareils WHERE cle = ?", cle).length) this.efface(cle);
    return [200, {}];
  }
}
