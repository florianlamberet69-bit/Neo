// Néo Trading pour débutants : noms en clair, mots simples, glossaire au survol, résumé « En bref »,
// visite guidée, et le mode Simple / Expert (Simple par défaut). Chargé AVANT trading.js.
"use strict";

// ---------------------------------------------------------------- les actifs en clair -------------------
const NOMS = {
  BTCUSDT: ["Bitcoin", "crypto"], ETHUSDT: ["Ethereum", "crypto"], SOLUSDT: ["Solana", "crypto"], BNBUSDT: ["BNB", "crypto"],
  XRPUSDT: ["XRP", "crypto"], ADAUSDT: ["Cardano", "crypto"], DOGEUSDT: ["Dogecoin", "crypto"], AVAXUSDT: ["Avalanche", "crypto"],
  LINKUSDT: ["Chainlink", "crypto"], NEARUSDT: ["NEAR", "crypto"], PEPEUSDT: ["Pepe", "crypto"], STRKUSDT: ["Starknet", "crypto"],
  SUIUSDT: ["Sui", "crypto"], TRXUSDT: ["Tron", "crypto"], LTCUSDT: ["Litecoin", "crypto"], DOTUSDT: ["Polkadot", "crypto"],
  AAPL: ["Apple", "action"], NVDA: ["Nvidia", "action"], MSFT: ["Microsoft", "action"], AMZN: ["Amazon", "action"],
  GOOGL: ["Google", "action", "Alphabet : Google, YouTube, Android"], META: ["Meta", "action", "Facebook, Instagram, WhatsApp"], TSLA: ["Tesla", "action"], AMD: ["AMD", "action"],
  AVGO: ["Broadcom", "action"], NFLX: ["Netflix", "action"], JPM: ["JPMorgan", "action"], ASML: ["ASML", "action"],
  "MC.PA": ["LVMH", "action", "Luxe : Louis Vuitton, Dior, Moët…"], "AIR.PA": ["Airbus", "action"], "TTE.PA": ["TotalEnergies", "action"], "SAN.PA": ["Sanofi", "action", "Laboratoire pharmaceutique français"],
  SPY: ["S&P 500", "etf", "Fonds qui contient les 500 plus grandes entreprises américaines"], QQQ: ["Nasdaq 100", "etf", "Fonds des 100 géants de la tech américaine"],
  IWM: ["Russell 2000", "etf", "Fonds de 2 000 petites entreprises américaines"], GLD: ["Or (fonds)", "matiere", "Fonds qui suit le prix de l'or"], TLT: ["Obligations US", "etf", "Prêts à l'État américain sur 20 ans et plus : souvent un refuge"],
  "GC=F": ["Or", "matiere"], "EURUSD=X": ["Euro contre dollar", "forex"],
};
const TYPES = {
  crypto: ["🪙", "Cryptomonnaie : très volatile, ça bouge beaucoup et vite, jour et nuit."],
  action: ["🏢", "Action : une petite part d'une entreprise. Elle monte si l'entreprise va bien."],
  etf: ["🧺", "Fonds (ETF) : un panier de nombreux placements, plus diversifié donc moins risqué."],
  matiere: ["🥇", "Matière première (or…) : souvent une valeur refuge quand les marchés ont peur."],
  forex: ["💱", "Devise : le prix d'une monnaie dans une autre."],
};
function infoActif(s) {
  const n = NOMS[s];
  const sug = (typeof etat !== "undefined" && etat?.suggestions?.find((x) => x.symbole === s)) || null;
  const type = n?.[1] || sug?.type || (/USDT$|USDC$/.test(s) ? "crypto" : /=X$/.test(s) ? "forex" : "action");
  return { nom: n?.[0] || sug?.nom || s.replace(/USDT$/, ""), type, icone: (TYPES[type] || TYPES.action)[0],
           explication: (n?.[2] ? n[2] + ". " : "") + (TYPES[type] || TYPES.action)[1] };
}
const nomActif = (s) => infoActif(s).nom;

// ---------------------------------------------------------------- les décisions en mots simples -------
const DECISIONS = {
  "ACHAT FORT": ["Acheter ++", "Les agents sont nettement d'accord : ils pensent que ça va monter."],
  "ACHAT": ["Acheter", "Plutôt à la hausse : les agents en prendraient un peu."],
  "CONSERVER": ["Garder", "Pas de signal clair : on ne touche à rien."],
  "ALLÉGER": ["Réduire", "Plutôt à la baisse : les agents en vendraient une partie."],
  "VENTE": ["Vendre", "Les agents pensent que ça va baisser : mieux vaut ne pas en avoir."],
};
const decisionSimple = (d) => DECISIONS[d]?.[0] || d;

// ---------------------------------------------------------------- le glossaire ------------------------
const GLOSSAIRE = {
  simulation: ["Simulation", "Tout se passe avec de l'argent fictif, mais aux vrais prix du marché. Tu peux apprendre et tester sans rien risquer."],
  capital: ["Capital", "La valeur totale de ton portefeuille fictif : l'argent disponible + la valeur de ce que les agents ont acheté."],
  performance: ["Gain / perte", "Combien le portefeuille a gagné ou perdu depuis le départ, en pourcentage."],
  liquidites: ["Argent disponible", "La partie qui n'est pas investie. Les agents en gardent toujours une réserve, par prudence."],
  position: ["Position", "Ce que tu possèdes sur un actif (ex. 1 500 $ d'actions Airbus). « Ouvrir » une position = acheter, la « fermer » = tout revendre."],
  actif: ["Actif", "Tout ce qu'on peut acheter et revendre : une action, une crypto, l'or, une devise…"],
  pilote: ["Pilote automatique", "À intervalle régulier, les agents regardent chaque actif suivi et achètent ou vendent seuls selon leur avis."],
  autonome: ["Mode autonome", "Les agents font tout : ils choisissent eux-mêmes quoi suivre, règlent leur stratégie, achètent, vendent, se réunissent chaque jour et t'écrivent un rapport. Toujours dans tes limites."],
  bougie: ["Bougie", "Un petit rectangle = ce qu'a fait le prix pendant une période (15 min, 1 h…). Vert : le prix a monté. Rouge : il a baissé. Les traits fins montrent le plus haut et le plus bas."],
  intervalle: ["Intervalle", "La durée représentée par chaque point du graphique : 15 minutes, 1 heure, 4 heures ou 1 jour. Plus court = plus de détails, plus de bruit."],
  ema: ["Moyennes mobiles (EMA)", "Le prix moyen des 20 et 50 dernières périodes. Quand la courte passe au-dessus de la longue, c'est souvent le signe d'une tendance à la hausse."],
  bollinger: ["Bandes de Bollinger", "Une zone autour du prix habituel. Un prix qui sort de la bande est inhabituellement haut ou bas : il a tendance à y revenir."],
  volume: ["Volume", "La quantité échangée. Un mouvement de prix avec beaucoup de volume est plus « sérieux »."],
  consensus: ["Avis des agents", "La moyenne des avis des agents à chaque instant. Barre verte : ils pensent que ça va monter. Rouge : baisser. Plus la barre est grande, plus ils sont sûrs."],
  score: ["Score", "L'avis combiné des agents, de -1 (vendre absolument) à +1 (acheter absolument). Autour de 0 : pas d'avis."],
  risque: ["Niveau de risque", "Quand le marché s'agite anormalement, les agents réduisent automatiquement la taille de leurs achats."],
  turbulence: ["Turbulence", "Mesure à quel point le marché se comporte bizarrement par rapport à d'habitude. Au-delà du seuil, les agents se mettent à l'abri."],
  atr: ["Volatilité", "De combien le prix bouge en moyenne sur une période. Plus c'est élevé, plus c'est risqué."],
  stop: ["Stop suiveur", "Un filet de sécurité : si un actif recule de X % depuis son plus haut, il est vendu automatiquement pour limiter la perte."],
  reserve: ["Réserve", "La part de l'argent qui n'est jamais investie, pour amortir les mauvaises surprises."],
  perte_max: ["Perte maximale (coupe-circuit)", "Si le portefeuille perd plus que ce pourcentage depuis son plus haut, tout est vendu et les agents s'arrêtent. Toi seul peux changer ce réglage."],
  part_max: ["Part maximale par actif", "Les agents ne mettent jamais plus que cette part du capital sur un seul actif : on ne met pas tous ses œufs dans le même panier."],
  diversification: ["Diversification", "Répartir l'argent sur plusieurs actifs différents, pour qu'une mauvaise surprise sur l'un ne fasse pas tout chuter."],
  frais: ["Frais", "Chaque achat ou vente coûte un peu (ici 0,1 %). C'est pour ça que les agents évitent d'acheter et vendre trop souvent."],
  entrainement: ["Entraînement", "Les agents testent leurs règles sur l'historique des prix, puis on vérifie sur une période qu'ils n'ont jamais vue, pour éviter qu'ils se trompent en « apprenant par cœur »."],
  sharpe: ["Ratio de Sharpe", "Le gain obtenu par rapport au risque pris. Au-dessus de 1 : bien. Négatif : la stratégie a perdu de l'argent."],
  debat: ["Débat IA", "Plusieurs IA jouent des rôles (optimiste, pessimiste, prudent…), cherchent les actualités, débattent puis Néo Trader IA tranche. Plus lent et payant, mais plus réfléchi."],
  memoire: ["Mémoire de Néo", "Ce que Néo a retenu sur cet actif : ses opérations passées, ce qu'elles ont rapporté, et les leçons tirées. Le Stratège et les agents qui débattent la relisent avant de décider."],
  correlation: ["Corrélation", "Deux actifs « corrélés » montent et baissent en même temps. En avoir plusieurs, c'est comme n'en avoir qu'un : le gestionnaire du capital réduit donc ces achats."],
  horaires: ["Horaires des Bourses", "Les actions ne s'échangent que Bourse ouverte (Paris 9 h – 17 h 30, New York 15 h 30 – 22 h heure française, en semaine). Les cryptos, elles, s'échangent jour et nuit."],
  fiabilite: ["Fiabilité d'un agent", "24 h après chaque avis, Néo regarde si le prix est allé dans le sens annoncé. Le pourcentage = combien de fois l'agent a eu raison."],
  lecon: ["Leçons", "Quelques jours après une décision, Néo compare ce qu'il avait prévu à ce qui s'est vraiment passé, et en retient une leçon."],
  salle: ["Salle des agents", "Un salon de discussion où les agents parlent entre eux et avec toi. Tu peux leur poser des questions, comme dans un groupe."],
  agent_tendance: ["Agent Tendance", "Il suit le mouvement : si le prix monte depuis un moment, il pense que ça va continuer."],
  agent_momentum: ["Agent Momentum", "Il repère quand le mouvement accélère ou ralentit, comme un coureur qui prend de la vitesse."],
  agent_contrarien: ["Agent Contrarien", "Il fait l'inverse de la foule : si ça a trop monté, il pense que ça va redescendre (et inversement)."],
  agent_cassure: ["Agent Cassure", "Il guette le moment où le prix sort de sa zone habituelle : record récent = signal d'achat."],
  agent_apprenti: ["Agent Apprenti", "Une petite IA qui a appris toute seule, par essais et erreurs, quand acheter ou vendre sur l'historique."],
};

// la bulle d'aide qui suit la souris sur tout élément [data-aide]
const bulleAide = document.createElement("div");
bulleAide.id = "bulle-aide";
document.body.appendChild(bulleAide);
document.addEventListener("mouseover", (e) => {
  const el = e.target.closest("[data-aide]");
  const g = el && GLOSSAIRE[el.dataset.aide];
  if (!g) { bulleAide.style.display = "none"; return; }
  bulleAide.innerHTML = `<b>${g[0]}</b>${g[1]}`;
  bulleAide.style.display = "block";
  const r = el.getBoundingClientRect();
  const gauche = Math.min(window.innerWidth - bulleAide.offsetWidth - 10, Math.max(10, r.left));
  const haut = r.bottom + 8 + bulleAide.offsetHeight > window.innerHeight ? r.top - bulleAide.offsetHeight - 8 : r.bottom + 8;
  bulleAide.style.left = gauche + "px";
  bulleAide.style.top = haut + "px";
});

// ---------------------------------------------------------------- mode Simple / Expert ----------------
const estSimple = () => document.body.classList.contains("simple");
function appliquerMode(simple) {
  document.body.classList.toggle("simple", simple);
  localStorage.setItem("trading-mode", simple ? "simple" : "expert");
  const b = document.getElementById("bouton-mode");
  if (b) {
    b.textContent = simple ? "🌱 Simple" : "🎓 Expert";
    b.title = simple ? "Affichage simplifié pour débuter. Clique pour voir tous les détails techniques."
                     : "Tous les détails techniques. Clique pour revenir à l'affichage simplifié.";
  }
}
appliquerMode(localStorage.getItem("trading-mode") !== "expert");

// ---------------------------------------------------------------- les raisons des ordres en clair ------
function raisonSimple(o) {
  const r = o.raison || "";
  if (/^Stop suiveur/.test(r)) return "Filet de sécurité : le prix avait trop reculé depuis son plus haut, vendu pour limiter la perte.";
  if (/^Coupe-circuit/.test(r)) return "Coupe-circuit : le portefeuille avait trop perdu, tout a été vendu par sécurité.";
  if (/retiré de la liste/.test(r)) return "Le Stratège ne voulait plus suivre cet actif : revendu.";
  const frein = r.match(/; ((?:évolue|ressemble)[^;]*)$/);
  if (frein && o.sens === "achat") return raisonSimple({ ...o, raison: r.replace(frein[0], "") }) + " Achat réduit : il " + frein[1].replace(/^évolue/, "évolue").replace(/ : achat (très )?réduit$/, "") + ".";
  if (/salle des agents/.test(r)) return "Décidé par Néo Trader IA pendant une discussion dans la salle des agents.";
  if (/^Ordre manuel/.test(r)) return "Ordre passé par toi.";
  const m = r.match(/score ([+-]?\d+[.,]\d+)/);
  if (m) {
    const s = parseFloat(m[1].replace(",", "."));
    const qui = /débat/.test(r) ? "l'équipe IA, après débat," : "les agents";
    if (o.sens === "achat") return `${qui[0].toUpperCase() + qui.slice(1)} pensai${/équipe/.test(qui) ? "t" : "ent"} que ça allait monter (${s >= 0.4 ? "avis fort" : "avis modéré"}).`;
    return s < 0 ? `${qui[0].toUpperCase() + qui.slice(1)} voyai${/équipe/.test(qui) ? "t" : "ent"} une baisse arriver.`
                 : "L'avis des agents a faibli : une partie a été revendue pour réduire le risque.";
  }
  return r;
}

// ---------------------------------------------------------------- « En bref » -------------------------
function heure(t) { return new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }); }
function rendreEnBref() {
  const zone = document.getElementById("en-bref");
  if (!zone || !etat) return;
  const pf = etat.portefeuille, r = etat.reglages, a = etat.autonome || {};
  const investi = pf.total - pf.cash;
  const pos = [...pf.positions].sort((x, y) => y.valeur - x.valeur);
  const phrases = [];
  phrases.push(`Tes agents gèrent <b>${argent(pf.total)}</b> d'argent fictif : <b class="${classe(pf.rendement)}">${pct(pf.rendement)}</b> depuis le départ (${argent(r.capital_initial)}).`);
  phrases.push(pos.length
    ? `Ils ont investi <b>${Math.round(investi / pf.total * 100)} %</b> dans ${pos.slice(0, 4).map((p) => `${infoActif(p.symbole).icone} ${nomActif(p.symbole)} <span class="${classe(p.gain)}">${pct(p.gain_pct)}</span>`).join(", ")}${pos.length > 4 ? ` et ${pos.length - 4} autre(s)` : ""} ; le reste est gardé de côté.`
    : "Ils n'ont rien acheté pour l'instant : tout l'argent attend une bonne occasion.");
  if (a.actif) {
    const occupe = (etat.taches || []).find((t) => t.type.startsWith("autonome-"));
    phrases.push(occupe ? `🤖 En ce moment : ${occupe.etape.toLowerCase()}…`
      : `🤖 Mode autonome : ils décident tout seuls. Prochaine vérification vers ${heure((etat.dernier_tour || Date.now() / 1000) + r.periode_min * 60)}.`);
  } else if (r.pilote) {
    phrases.push(`Le pilote est allumé : ils revérifient chaque actif toutes les ${Math.round(r.periode_min)} min.`);
  } else {
    phrases.push(`Tout est à l'arrêt. Clique sur <b>🤖 Autonome</b> pour laisser les agents faire, ou sur <b>Pilote auto</b>.`);
  }
  const dernier = etat.ordres.find((o) => o.statut === "execute");
  if (dernier) phrases.push(`Dernière opération (${date(dernier.execute_le || dernier.date)}) : <b class="${dernier.sens === "achat" ? "hausse" : "baisse"}">${dernier.sens === "achat" ? "achat" : "vente"}</b> de ${argent(dernier.montant)} de ${nomActif(dernier.symbole)}.`);
  const lecon = etat.apprendre?.[0];
  if (lecon && Date.now() / 1000 - lecon.date < 36 * 3600) phrases.push(`<span class="lien-lecon" onclick="ouvrirVue('v-lecons')">📖 Leçon du jour : ${echapper(lecon.titre)}</span>`);
  zone.innerHTML = `<span class="titre-bref">En bref</span> ${phrases.join(" ")}`;
}

// ---------------------------------------------------------------- explication de la décision d'un actif -
function expliquerDecision(a) {
  const d = a.decision_finale;
  const pour = a.agents.filter((x) => x.signal > 0.1).length, contre = a.agents.filter((x) => x.signal < -0.1).length;
  const info = infoActif(a.symbole);
  const avis = /ACHAT/.test(d) ? `pensent que <b>${info.nom}</b> va plutôt <b class="hausse">monter</b>`
    : /VENTE|ALLÉGER/.test(d) ? `pensent que <b>${info.nom}</b> va plutôt <b class="baisse">baisser</b>`
    : `n'ont <b>pas d'avis net</b> sur ${info.nom}`;
  const risque = a.risque.facteur >= 0.8 ? "calme" : a.risque.facteur >= 0.5 ? "un peu agité" : "très agité : ils restent prudents";
  const part = a.conviction_finale * etat.reglages.max_par_actif * 100;
  const h = etat.horaires?.[a.symbole];
  return `Les agents ${avis}. ${pour} sur ${a.agents.length} voient une hausse, ${contre} une baisse. Le marché est ${risque}.` +
    (part >= 0.5 ? ` Ils y mettraient environ <b>${part.toFixed(0)} %</b> de ton capital.` : " Ils n'y mettraient rien pour l'instant.") +
    (h && !h[0] ? ` <span data-aide="horaires">🌙 ${h[1]} : ils attendront l'ouverture pour agir.</span>` : "");
}
const AGENTS_SIMPLES = {
  tendance: "suit la tendance", momentum: "repère l'accélération", contrarien: "va à contre-courant",
  cassure: "guette les records", apprenti: "IA qui a appris seule",
};

// ---------------------------------------------------------------- aide et visite guidée ----------------
const ETAPES_VISITE = [
  ["#tete .chiffre", "Ton portefeuille fictif", "Ici : combien il vaut, combien il a gagné ou perdu, et l'argent pas encore investi. Rien n'est réel : c'est pour apprendre sans risque."],
  ["#zone-auto", "Laisse les agents faire", "Le mode 🤖 Autonome : les agents choisissent quoi acheter, quand vendre, se réunissent et t'écrivent un rapport. Tu fixes juste leurs limites."],
  ["#liste", "Les actifs suivis", "Les placements que les agents surveillent, avec leur avis en un mot : Acheter, Garder, Réduire, Vendre. Clique sur un nom pour le voir en détail."],
  ["#centre", "Le graphique", "L'évolution du prix. En bas, les barres vertes et rouges montrent l'avis des agents au fil du temps. Les triangles : leurs achats (▲) et ventes (▼)."],
  ["#ia", "L'avis des agents", "La décision pour l'actif affiché, expliquée en clair, et ce que pense chaque agent. Passe la souris sur un mot souligné pour une explication."],
  ["#bas", "Ton portefeuille en détail", "Ce que tu possèdes, l'historique des opérations expliquées, les leçons tirées. La Salle des agents te permet de discuter avec eux."],
];
function ouvrirAide() {
  const fond = document.createElement("div");
  fond.id = "fenetre-aide";
  const termes = Object.entries(GLOSSAIRE).filter(([k]) => !k.startsWith("agent_"))
    .map(([, [t, x]]) => `<div class="terme"><b>${t}</b><span>${x}</span></div>`).join("");
  const agents = Object.entries(GLOSSAIRE).filter(([k]) => k.startsWith("agent_"))
    .map(([, [t, x]]) => `<div class="terme"><b>${t}</b><span>${x}</span></div>`).join("");
  fond.innerHTML = `<div class="carte-aide">
    <button class="fermer" title="Fermer">✕</button>
    <h2>Comment marche Néo Trading ?</h2>
    <ol class="etapes-aide">
      <li><b>Des agents observent les marchés.</b> Cinq agents spécialisés regardent les prix, chacun avec sa méthode, et donnent leur avis.</li>
      <li><b>Néo Trader IA tranche.</b> Il combine leurs avis (et, si tu le demandes, un débat entre IA avec les actualités) : acheter, garder, réduire ou vendre.</li>
      <li><b>Le gestionnaire du capital dose.</b> Il décide combien mettre, sans jamais dépasser tes limites (part maximale, réserve, filet de sécurité).</li>
      <li><b>Tout est fictif.</b> Les prix sont réels, l'argent ne l'est pas : tu apprends sans rien risquer.</li>
      <li><b>Ils apprennent.</b> Ils comparent leurs décisions à ce qui s'est vraiment passé, et en tirent des leçons.</li>
    </ol>
    <div class="ligne-aide"><button class="bouton principal" id="lancer-visite">▶ Faire la visite guidée</button></div>
    <h3>Les mots du trading</h3><div class="termes">${termes}</div>
    <h3>Les agents</h3><div class="termes">${agents}</div>
    <p class="discret">⚠️ Même les meilleurs agents se trompent : les résultats passés ne garantissent pas l'avenir. C'est pour ça que tout reste en simulation.</p>
  </div>`;
  document.body.appendChild(fond);
  fond.addEventListener("click", (e) => {
    if (e.target === fond || e.target.closest(".fermer")) fond.remove();
    if (e.target.closest("#lancer-visite")) { fond.remove(); visite(0); }
  });
}
function visite(i) {
  document.getElementById("visite")?.remove();
  document.querySelectorAll(".surligne-visite").forEach((x) => x.classList.remove("surligne-visite"));
  if (i >= ETAPES_VISITE.length) { localStorage.setItem("trading-visite", "1"); return; }
  const [sel, titre, texte] = ETAPES_VISITE[i];
  const cible = document.querySelector(sel);
  const r = cible.getBoundingClientRect();
  cible.classList.add("surligne-visite");
  const b = document.createElement("div");
  b.id = "visite";
  b.innerHTML = `<div class="compte-visite">${i + 1} / ${ETAPES_VISITE.length}</div><b>${titre}</b><p>${texte}</p>
    <div class="ligne-aide"><button class="bouton" data-v="fin">Passer</button><button class="bouton principal" data-v="suite">${i + 1 < ETAPES_VISITE.length ? "Suivant →" : "C'est compris !"}</button></div>`;
  document.body.appendChild(b);
  const largeur = 340;
  let gauche = r.right + 14, haut = r.top;
  if (gauche + largeur > window.innerWidth) gauche = Math.max(10, r.left - largeur - 14);
  if (gauche < 10 || r.width > window.innerWidth * 0.5) { gauche = Math.min(window.innerWidth - largeur - 10, Math.max(10, r.left + 20)); haut = r.bottom + 12; }
  if (haut + 200 > window.innerHeight) haut = Math.max(10, r.top - 210);
  b.style.left = gauche + "px"; b.style.top = Math.max(10, haut) + "px";
  b.addEventListener("click", (e) => {
    const v = e.target.closest("[data-v]")?.dataset.v;
    if (v === "suite") visite(i + 1);
    if (v === "fin") visite(ETAPES_VISITE.length);
  });
}
