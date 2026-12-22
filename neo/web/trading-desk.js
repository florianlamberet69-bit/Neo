// Néo Trading · le Desk : Claude Fable 5.2 (le plus puissant d'Anthropic) décide, Claude Opus 5.5 vérifie.
// Deux desks en parallèle (cryptos / actions) sur un compte commun. Quatre onglets : Tableau de bord, Analyse,
// Historique & apprentissage, Conseil des IA (le bilan du soir), Marchés (tableau macro + widgets TradingView). Tout est dessiné à la main (canvas). Données : /trading/desk.
"use strict";
(() => {
  const el = (id) => document.getElementById(id);
  const COUL = { fable: "#ff9d6c", opus: "#5fd8ff", long: "#2fe3a0", short: "#ff5c7a", core: "#a98bff", veille: "#ffd479",
                 texte: "#d9f3ff", gris: "#6f8fa3", grille: "rgba(95, 216, 255, 0.07)" };
  const PASTILLES = { BTC: "#f7931a", ETH: "#8c9eff", SOL: "#b67cff", XRP: "#cfd8dc", DOGE: "#e1b84a", AVAX: "#ff5c6c",
                      LINK: "#4d7cff", SUI: "#6fbcf0", LTC: "#a6b3c4", BNB: "#f3ba2f", ADA: "#3d8bff", ZEC: "#f4b728" };
  const SIGNAUX_FR = {
    flux: ["Flux d'ordres", "qui achète ou vend « au marché » ces 30 dernières minutes"],
    volatilite: ["Tendance 24 h", "le mouvement des dernières 24 h rapporté à l'agitation habituelle"],
    carnet: ["Carnet d'ordres", "ordres d'achat contre ordres de vente posés près du prix"],
    baleines: ["Baleines", "les plus grosses transactions : plutôt des achats ou des ventes ?"],
    financement: ["Financement", "ce que paient les acheteurs à crédit ; trop élevé = foule trop optimiste (lu à contre-courant)"],
    tendance: ["Tendance", "le prix face à ses moyennes 50 et 200 jours"],
    momentum: ["Momentum 12 mois", "la hausse sur un an, hors dernier mois (effet le plus documenté en Bourse)"],
    volume: ["Volume", "l'activité des 5 derniers jours face à la normale, dans le sens du mouvement"],
    force: ["Force relative", "l'action face au S&P 500 sur 20 jours"],
    rsi: ["RSI", "surachat (> 70) ou survente (< 30) sur 14 jours, lu comme un rappel élastique"],
  };
  const court = (s) => String(s || "").replace("USDT", "");
  const couleur = (p) => PASTILLES[court(p.symbole)] || (p.classe === "action" ? "#9fe3c4" : "#9fc0d2");
  const libelle = (p) => p.classe === "action" ? (p.symbole.endsWith("=F") && p.nom && p.nom !== p.symbole ? p.nom : court(p.symbole).replace(/\.PA$/, "")) : court(p.symbole);
  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const dollars = (v, dec = 2) => (v == null || isNaN(v)) ? "—" :
    "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  const signe = (v, dec = 2) => (v >= 0 ? "+" : "-") + dollars(Math.abs(v), dec);
  const pct = (v, dec = 0) => (v * 100).toFixed(dec) + " %";
  const prixTxt = (v) => { if (v == null) return "—"; const a = Math.abs(v);
    return "$" + v.toLocaleString("en-US", { maximumFractionDigits: a >= 1000 ? 0 : a >= 10 ? 2 : a >= 1 ? 3 : 5,
                                             minimumFractionDigits: a >= 1000 ? 0 : 2 }); };
  const heure = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  const jourHeure = (t) => new Date(t * 1000).toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  const duree = (s) => s < 3600 ? Math.round(s / 60) + " min" : s < 86400 * 2 ? (s / 3600).toFixed(1).replace(".0", "") + " h" : Math.round(s / 86400) + " j";
  const nomDesk = (cl) => cl === "crypto" ? "cryptos" : "bourse";
  const sensTxt = (p) => p.classe === "action" ? (p.sens === "short" ? "vente" : "achat") : (p.sens === "long" ? "long" : "short") + " " + p.levier + "x";
  const gainPos = (p) => (p.sens === "long" ? 1 : -1) * ((p.prix || p.entree) - p.entree) / p.entree * p.notionnel;
  const quantite = (p) => { const q = p.notionnel / p.entree;
    return q >= 100 ? Math.round(q).toLocaleString("fr-FR") : q.toLocaleString("fr-FR", { maximumSignificantDigits: 4 }); };
  const esperance = (mc) => mc ? mc.p * mc.b - (1 - mc.p) : null;

  let D = null;                                   // la dernière vue du desk
  let onglet = ["bord", "analyse", "histo", "conseil", "marches"].includes(location.hash.slice(1)) ? location.hash.slice(1) : localStorage.getItem("desk-onglet") || "bord";
  let sel = localStorage.getItem("desk-sel") || null;   // l'actif étudié dans l'onglet Analyse
  const ouverts = new Set();                      // épisodes du fil dépliés
  const bougiesCache = {};
  const t0 = performance.now();

  const ETOILE = `<svg viewBox="-12 -12 24 24" fill="currentColor">${Array.from({ length: 12 }, (_, i) =>
    `<rect x="-1.1" y="-11" width="2.2" height="${i % 2 ? 8.5 : 10.5}" rx="1.1" transform="rotate(${i * 30})"/>`).join("")}<circle r="2.4"/></svg>`;

  // ------------------------------------------------------------------ aide au survol + message ---------------
  const AIDE = {
    simulation: ["Simulation", "Tout se passe avec de l'argent fictif, mais aux vrais prix du marché. Tu apprends et testes sans rien risquer."],
    desk_cout: ["Coût des IA", "Décisions prises aujourd'hui (les deux desks ensemble) sur le maximum autorisé, et ce qu'elles ont coûté : Fable, Opus, la recherche web de Sonnet et les leçons de Haiku."],
    desk_desks: ["Deux desks, un compte", "Le desk CRYPTOS (24 h/24, hausse ou baisse, levier possible) et le desk BOURSE (actions et ETF en achat seul ; futures d'indices et de matières premières en achat ou en vente, sans levier) décident en parallèle, chacun avec son duo Fable + Opus, sur le même argent. Les actifs sont vérifiés en continu (gratuit) ; les IA ne sont appelées que pour une vraie occasion."],
    desk_jauge: ["Stop → objectif", "Où en est le prix entre le stop (à gauche, la perte maximale prévue) et l'objectif (à droite). Le trait blanc = le prix d'entrée. 🛡 = le stop a été remonté (stop suiveur) : la position ne peut plus perdre, ou presque."],
    desk_fil: ["Fil des décisions", "Chaque carte = un tour d'un desk : la recherche d'actualités, la proposition de Fable, l'avis d'Opus et le résultat. Clique sur une carte pour lire tout le raisonnement."],
    desk_coeur: ["Le cœur « quantique »", "Une mise en scène de l'actif étudié : à gauche Fable (les ondes s'agitent quand il réfléchit), au centre la flèche penche vers LONG (hausse) ou SHORT/ÉVITER (baisse) selon la probabilité, à droite Opus et l'orbite des actifs de la même famille (vert = penche à la hausse, rouge = à la baisse). Rien de quantique : c'est une image de la probabilité calculée par le moteur."],
    desk_signaux: ["Ce qui pousse le prix", "Chaque barre = la contribution d'un signal à la décision : sa valeur × son poids, dans le sens appris sur l'historique. Vers la droite = pousse à la hausse, vers la gauche = à la baisse. « fiable » = son effet passé dépasse le hasard ; « bruit » = pas encore prouvé ; « contredit » = il a annoncé l'inverse ces dernières semaines : il est presque ignoré (le lire à l'envers a perdu de l'argent au test sur l'historique)."],
    desk_verdict: ["Le verdict du moteur", "Avant même d'appeler les IA, le moteur estime : la probabilité de hausse (signaux), la part de trajectoires gagnantes (Monte-Carlo), le rapport gain moyen / perte moyenne, et l'espérance E = p × b − (1 − p) : ce qu'on gagne en moyenne pour 1 $ risqué. Sans E > 0, pas d'opération."],
    desk_mc: ["Monte-Carlo", "On rejoue 80 fois l'avenir proche (12 h pour une crypto, 10 jours de Bourse pour une action) en piochant au hasard dans les variations passées. Les bandes montrent où le prix finit le plus souvent ; la barre de droite compte combien d'avenirs touchent l'objectif, le stop, ou finissent entre les deux."],
    desk_infos: ["Actualités et historique", "Ce que la veille web (Claude Sonnet) a trouvé sur cet actif, le calendrier économique, et ce que le desk a déjà fait dessus."],
    desk_fantome: ["Opérations fantômes", "Quand Opus refuse une idée de Fable (ou que le Monte-Carlo est défavorable), on la suit quand même, sans argent. Si les fantômes perdent, les refus nous protègent ; s'ils gagnent, on est trop prudents."],
    desk_lecons: ["Leçons", "Après chaque opération close, Claude Haiku en tire une leçon d'une phrase. Fable et Opus relisent les dernières avant chaque décision."],
    desk_brier: ["Fiabilité des prévisions", "Le score de Brier mesure si les probabilités annoncées étaient justes : (probabilité − résultat)², en moyenne. 0 = parfait, 0,25 = pile ou face. On compare Fable au Monte-Carlo : le plus bas est le plus fiable."],
    desk_apprentissage: ["Ce que le desk a appris", "Chaque jour, le moteur mesure sur l'historique si chaque signal a vraiment annoncé la suite (corrélation de rang). S'il a annoncé l'inverse de façon nette, il est presque ignoré (le test sur l'historique a montré que le lire à l'envers fait perdre). Après chaque opération, les signaux qui avaient raison gagnent un peu de poids (« ajustement »)."],
    desk_conseil: ["Le conseil du soir", "Chaque soir à 22 h 30 (heure de Paris), Fable relit sa journée (opérations, attentes, refus, fantômes) et fait son auto-analyse ; Opus la critique et fait la sienne ; Fable conclut. Ils peuvent changer certains réglages — seulement s'ils sont d'accord tous les deux, dans des limites étroites (au plus ±30 % par soir) — et écrire des consignes que les deux desks liront avant chaque décision. Tu peux annuler n'importe quel changement."],
    desk_tendance: ["Desk tendance (sans IA)", "La seule stratégie crypto qui a gagné au test sur l'historique : chaque crypto est tenue dans le sens de sa tendance des 30 derniers jours (hausse → achat, baisse → vente à découvert), avec une taille inversement proportionnelle à son agitation, pour que chacune pèse le même risque. Rééquilibré une fois par jour (vers 1 h du matin), sans IA donc sans coût. Les positions durent souvent des semaines."],
    desk_macro: ["Ce que les IA voient", "Indices, taux, dollar, matières premières et indice de la peur (VIX), relus toutes les 5 minutes sur Yahoo Finance (jusqu'à 15 min de retard pour les futures). Ce tableau est ajouté à chaque décision de Fable et d'Opus : il leur donne le « climat » du marché. Ces marchés ne sont pas tradés : sur 10 ans, les suivre par tendance ne battait pas le S&P 500."],
    desk_tv: ["TradingView", "Les widgets officiels et gratuits de TradingView, en direct, pour toi. Les IA ne peuvent pas les lire (TradingView n'autorise pas la récupération automatique de ses données) : elles utilisent le tableau de gauche."],
    desk_consignes: ["Consignes en vigueur", "Des règles courtes tirées par Fable et Opus de leurs propres erreurs. Elles sont ajoutées à chaque décision des deux desks, jusqu'au prochain bilan qui les garde, les corrige ou les retire. ✕ = la retirer toi-même."],
    desk_liste: ["Tous les actifs", "Triés du plus prometteur au moins prometteur, recalculés en continu. Le pourcentage = trajectoires gagnantes du Monte-Carlo dans le sens indiqué (▲ hausse, ▼ baisse). Clique pour étudier un actif."],
  };
  function toast(t, d = 4000) {
    const z = el("toast"); z.textContent = t; z.style.display = "block";
    clearTimeout(toast.m); toast.m = setTimeout(() => (z.style.display = "none"), d);
  }
  document.addEventListener("mouseover", (e) => {
    const cible = e.target.closest("[data-aide]"), b = el("bulle-aide");
    const a = cible && AIDE[cible.dataset.aide];
    if (!a) { b.style.display = "none"; return; }
    b.innerHTML = `<b>${esc(a[0])}</b>${esc(a[1])}`;
    b.style.display = "block";
    const r = cible.getBoundingClientRect();
    b.style.left = Math.min(window.innerWidth - 340, Math.max(8, r.left)) + "px";
    b.style.top = (r.bottom + 8 + b.offsetHeight > window.innerHeight ? r.top - b.offsetHeight - 8 : r.bottom + 8) + "px";
  });

  // ------------------------------------------------------------------ structure HTML ------------------------
  const bloc = (id, titre, aide, extra = "", classe = "") =>
    `<div id="${id}" class="d-bloc ${classe}"><div class="d-titre"${aide ? ` data-aide="${aide}"` : ""}>${titre} <span class="d-droite" id="${id}-info"></span></div>${extra}</div>`;

  function construire() {
    const zone = document.createElement("section");
    zone.id = "desk";
    zone.innerHTML = `
      <header id="d-tete" class="d-bloc">
        <div class="d-logos"><div class="d-logo fable" title="Claude Fable 5.2 : décide">${ETOILE}</div>
          <div class="d-logo opus" title="Claude Opus 5.5 : vérifie">${ETOILE}</div></div>
        <div class="d-nom"><small>NÉO TRADING · DEUX DESKS · UN COMPTE</small>
          <h1><span class="f">FABLE 5.2</span><span class="x">×</span><span class="o">OPUS 5.5</span></h1></div>
        <div class="d-badge-simu" data-aide="simulation">SIMULATION<small>argent fictif</small></div>
        <nav id="d-onglets">
          <button data-onglet="bord">① Tableau de bord</button>
          <button data-onglet="analyse">② Analyse</button>
          <button data-onglet="histo">③ Historique & apprentissage</button>
          <button data-onglet="conseil">④ Conseil des IA</button>
          <button data-onglet="marches">⑤ Marchés</button>
        </nav>
        <div class="d-boutons">
          <button class="d-bouton" id="d-marche" type="button">▶ Démarrer</button>
          <button class="d-bouton" id="d-maintenant" type="button" title="Les deux desks font un tour tout de suite (appel payant)">⚡ Décider</button>
          <button class="d-bouton" id="d-bouton-reglages" type="button">⚙</button>
        </div>
        <div id="d-horloge"></div>
      </header>

      <section class="d-onglet" id="o-bord">
        <div id="b-kpi" class="d-bloc"></div>
        <div id="b-desks" data-aide="desk_desks"></div>
        ${bloc("d-courbe", "Courbe du capital", "", "<canvas></canvas>")}
        ${bloc("b-fil", "Fil des décisions", "desk_fil", '<div id="b-fil-liste"></div>')}
      </section>

      <section class="d-onglet" id="o-analyse">
        ${bloc("a-liste", "Tous les actifs", "desk_liste", '<div id="a-liste-corps"></div>')}
        <div id="a-droite">
          <div id="a-entete" class="d-bloc"></div>
          <div id="d-coeur" class="d-bloc">
            <div class="d-entete-coeur" style="left:14px">◆ FABLE 5.2 · ANNEAU D'ONDES<br><small id="d-prix-fable"></small></div>
            <div class="d-entete-coeur" style="left:50%;transform:translateX(-50%);text-align:center" data-aide="desk_coeur">CŒUR « QUANTIQUE »<br><span id="d-psi" style="font-size:13px;color:#e9fbff"></span></div>
            <div class="d-entete-coeur" style="right:14px;text-align:right">OPUS 5.5 · ORBITE <span id="d-orbite-classe">DES CRYPTOS</span> ◆<br><small id="d-prix-opus"></small></div>
            <canvas></canvas>
            <div class="d-etiquette" id="d-et-fable"></div>
            <div class="d-etiquette" id="d-et-coeur"></div>
            <div class="d-etiquette" id="d-et-opus"></div>
          </div>
          ${bloc("a-prix", "Prix", "", "<canvas></canvas>", "d-prix")}
          ${bloc("a-verdict", "Le verdict du moteur", "desk_verdict", '<div id="a-verdict-corps"></div>')}
          ${bloc("a-signaux", "Ce qui pousse le prix · signaux pondérés", "desk_signaux", '<div id="a-signaux-corps"></div>')}
          ${bloc("a-mc", "Monte-Carlo · 80 avenirs simulés", "desk_mc", '<canvas></canvas><div id="a-mc-texte"></div>')}
          ${bloc("a-infos", "Actualités et historique de l'actif", "desk_infos", '<div id="a-infos-corps" class="d-liste"></div>')}
        </div>
      </section>

      <section class="d-onglet" id="o-histo">
        <div id="h-resume" class="d-bloc"></div>
        ${bloc("h-fills", "Opérations terminées", "", '<div id="h-fills-liste" class="d-liste"></div>')}
        ${bloc("h-appris", "Ce que le desk a appris · poids des signaux", "desk_apprentissage", '<div id="h-appris-corps"></div>')}
        ${bloc("d-fantomes", "Le veto d'Opus · opérations fantômes", "desk_fantome", '<div id="d-fantomes-liste" class="d-liste"></div>')}
        ${bloc("d-lecons", "Leçons tirées · Claude Haiku", "desk_lecons", '<div id="d-lecons-liste" class="d-liste"></div>')}
      </section>

      <section class="d-onglet" id="o-conseil">
        <div id="c-tete" class="d-bloc"></div>
        ${bloc("c-consignes", "Consignes en vigueur · lues avant chaque décision", "desk_consignes", '<div id="c-consignes-liste"></div>')}
        <div id="c-bilans"></div>
      </section>

      <section class="d-onglet" id="o-marches">
        ${bloc("m-macro", "Ce que les IA voient · tableau macro", "desk_macro", '<div id="m-macro-corps"></div>')}
        <div id="m-droite">
          ${bloc("m-tv-apercu", "Vue d'ensemble · TradingView", "desk_tv", '<div class="m-tv" id="m-tv-apercu-w"></div>')}
          ${bloc("m-tv-graphe", "Graphique · TradingView", "desk_tv", '<div id="m-symboles"></div><div class="m-tv grand" id="m-tv-graphe-w"></div>')}
          ${bloc("m-tv-agenda", "Calendrier économique · TradingView", "desk_tv", '<div class="m-tv" id="m-tv-agenda-w"></div>')}
        </div>
      </section>

      <div id="d-reglages">
        <h3>RÉGLAGES DU DESK</h3>
        <div class="grille">
          <label>Levier maximal (cryptos)<input type="number" data-r="levier_max" min="1" max="20" step="1"></label>
          <label>Positions en même temps (par desk)<input type="number" data-r="positions_max" min="1" max="10" step="1"></label>
          <label>Fraction de Kelly<input type="number" data-r="kelly_fraction" min="0.1" max="1" step="0.05"></label>
          <label>Mise max par position (part)<input type="number" data-r="mise_max" min="0.02" max="0.5" step="0.01"></label>
          <label>Score mini d'Opus<input type="number" data-r="seuil_verif" min="0.5" max="0.99" step="0.01"></label>
          <label>Monte-Carlo mini (part gagnante)<input type="number" data-r="seuil_mc" min="0.3" max="0.9" step="0.01"></label>
          <label>Décisions de Fable max / jour (2 desks)<input type="number" data-r="appels_max_jour" min="0" max="200" step="1"></label>
          <label>Tour de routine toutes les (min)<input type="number" data-r="pause_min" min="5" max="720" step="5"></label>
          <label>Durée max crypto (heures)<input type="number" data-r="duree_max_h" min="1" max="168" step="1"></label>
          <label>Durée max action (jours)<input type="number" data-r="duree_max_jours_actions" min="1" max="90" step="1"></label>
          <label>Perte max si stop touché (part du compte)<input type="number" data-r="risque_par_operation" min="0.002" max="0.05" step="0.001"></label>
          <label>Recul max avant mises réduites (part)<input type="number" data-r="recul_max" min="0.05" max="0.5" step="0.01"></label>
          <label class="case"><input type="checkbox" data-c="stop_suiveur"> Stop suiveur (protège les gains)</label>
          <label class="case"><input type="checkbox" data-c="actions_actives"> Desk Bourse actif</label>
          <label class="case"><input type="checkbox" data-c="tendance_active"> Desk tendance (sans IA)</label>
          <label>Part du compte pour le desk tendance<input type="number" data-r="tendance_part" min="0" max="0.6" step="0.05"></label>
          <label class="case"><input type="checkbox" data-c="veille_web"> Chercher les actualités sur le web (Sonnet)</label>
          <label class="large">Actions suivies (symboles Yahoo, séparés par des virgules — ex. AAPL, MC.PA)<input type="text" id="d-actions"></label>
          <label class="large">ETF suivis (achat seul — ex. SPY, QQQ, GLD)<input type="text" id="d-etf"></label>
          <label class="large">Futures et matières premières (achat ou vente — ex. GC=F or, CL=F pétrole, ES=F S&P 500)<input type="text" id="d-futures"></label>
          <label>Capital de départ ($)<input type="number" id="d-capital" min="100" step="100"></label>
        </div>
        <p id="d-cout-info"></p>
        <p>Les signaux, la calibration et le Monte-Carlo sont gratuits (données publiques de Binance et Yahoo Finance).
          Seules les décisions appellent les IA : Fable 5.2 décide, Opus 5.5 vérifie — et seulement quand un actif est assez net.</p>
        <div class="d-boutons"><button class="d-bouton" id="d-zero" type="button">↺ Remettre le compte à zéro</button>
          <button class="d-bouton" id="d-fermer-reglages" type="button">Fermer</button></div>
      </div>`;
    document.body.appendChild(zone);

    el("d-onglets").onclick = (e) => { const b = e.target.closest("[data-onglet]"); if (b) choisirOnglet(b.dataset.onglet); };
    el("d-marche").onclick = async () => {
      if (!D) return;
      const actif = !D.reglages.actif;
      if (actif && !confirm("Démarrer les deux desks ? Fable 5.2 et Opus 5.5 décideront seuls (argent fictif). " +
        `Au plus ${D.reglages.appels_max_jour} décisions par jour, environ 0,15 à 0,30 $ chacune (recherche web comprise).`)) return;
      await envoyer("/trading/desk/reglages", { actif });
      charger();
    };
    el("d-maintenant").onclick = async () => {
      el("d-maintenant").disabled = true;
      const r = await envoyer("/trading/desk/maintenant", {});
      toast(r && r.lance ? "Les desks analysent… (30 s à 1 min 30)" : "Une analyse est déjà en cours.");
      setTimeout(charger, 1500);
    };
    el("d-bouton-reglages").onclick = () => el("d-reglages").classList.toggle("ouvert");
    el("d-fermer-reglages").onclick = () => el("d-reglages").classList.remove("ouvert");
    el("d-reglages").addEventListener("change", async (e) => {
      const t = e.target;
      let corps = null;
      if (t.dataset.r) corps = { [t.dataset.r]: Number(t.value) };
      else if (t.dataset.c) corps = { [t.dataset.c]: t.checked };
      else if (t.id === "d-actions") corps = { actions: t.value };
      else if (t.id === "d-etf") corps = { etf: t.value };
      else if (t.id === "d-futures") corps = { futures: t.value };
      if (!corps) return;
      await envoyer("/trading/desk/reglages", corps);
      if (corps.actions !== undefined || corps.etf !== undefined || corps.futures !== undefined) toast("Liste d'actions enregistrée : analyse au prochain passage (quelques minutes).");
      charger();
    });
    el("d-zero").onclick = async () => {
      const capital = Number(el("d-capital").value) || undefined;
      if (!confirm(`Remettre le compte du desk à zéro avec ${dollars(capital || D.reglages.capital_depart, 0)} ? ` +
        "Les opérations passées seront effacées (ce que le desk a appris est gardé).")) return;
      await envoyer("/trading/desk/zero", { capital });
      charger();
    };
    zone.addEventListener("click", async (e) => {
      const f = e.target.closest("[data-fermer]");
      if (f) {
        e.stopPropagation();
        if (!confirm("Fermer cette position maintenant, au prix du marché ?")) return;
        await envoyer("/trading/desk/fermer/" + f.dataset.fermer, {});
        return charger();
      }
      const ep = e.target.closest("[data-episode]");
      if (ep) { const k = ep.dataset.episode; ouverts.has(k) ? ouverts.delete(k) : ouverts.add(k); return rendreFil(); }
      const an = e.target.closest("[data-annuler]");
      if (an) {
        e.stopPropagation();
        const [t, i] = an.dataset.annuler.split("|");
        if (!confirm("Annuler ce changement ? L'ancienne valeur revient tout de suite.")) return;
        await envoyer("/trading/desk/conseil/annuler", { t: Number(t), i: Number(i) });
        return chargerConseil(true);
      }
      const rc = e.target.closest("[data-retirer]");
      if (rc) {
        if (!confirm("Retirer cette consigne ?")) return;
        await envoyer("/trading/desk/conseil/retirer", { i: Number(rc.dataset.retirer) });
        return chargerConseil(true);
      }
      if (e.target.closest("#c-lancer")) {
        if (!confirm("Lancer le bilan maintenant ? Trois appels : Fable, Opus puis Fable (≈ 0,30 à 0,80 $, 1 à 3 min).")) return;
        const r = await envoyer("/trading/desk/conseil/bilan", {});
        toast(r && r.lance ? "Le conseil se réunit… (1 à 3 min)" : "Un bilan est déjà en cours.");
        return setTimeout(() => chargerConseil(true), 1500);
      }
      const cc = e.target.closest("[data-cr]");
      if (cc && cc.tagName === "INPUT") {
        await envoyer("/trading/desk/reglages", { [cc.dataset.cr]: cc.checked });
        return chargerConseil(true);
      }
      const tv = e.target.closest("[data-tv]");
      if (tv) { tvSymbole = tv.dataset.tv; localStorage.setItem("desk-tv", tvSymbole); return grapheTV(); }
      const bt = e.target.closest("[data-bilan]");
      if (bt) { const k = bt.dataset.bilan; bilansOuverts.has(k) ? bilansOuverts.delete(k) : bilansOuverts.add(k); return rendreConseil(); }
      const s = e.target.closest("[data-sel]");
      if (s) { sel = s.dataset.sel; localStorage.setItem("desk-sel", sel); choisirOnglet("analyse"); }
    });
  }

  function choisirOnglet(o) {
    onglet = o;
    localStorage.setItem("desk-onglet", o);
    document.querySelectorAll("#d-onglets [data-onglet]").forEach((b) => b.classList.toggle("actif", b.dataset.onglet === o));
    document.querySelectorAll(".d-onglet").forEach((s) => s.classList.toggle("visible", s.id === "o-" + o));
    el("desk").scrollTop = 0;
    rendre();
  }

  async function envoyer(url, corps) {
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) });
      if (r.status === 401) { location.href = "/connexion"; return null; }
      return await r.json();
    } catch (e) { toast("Serveur injoignable : " + e.message); return null; }
  }

  async function charger() {
    try {
      const r = await fetch("/trading/desk");
      if (r.status === 401) { location.href = "/connexion"; return; }
      if (!r.ok) throw new Error("erreur " + r.status);
      D = await r.json();
    } catch (e) { return; }
    if (!sel || !D.pieces.some((p) => p.symbole === sel)) sel = D.focus;
    rendre();
  }

  const piece = (sym) => (D && D.pieces.find((p) => p.symbole === sym)) || {};
  const rang = (sym) => (D.classement?.liste || []).find((c) => c.symbole === sym);

  // ------------------------------------------------------------------ le fil : la trace regroupée en tours ---
  function episodes() {
    const liste = [], courant = {};
    const fin = (l) => (l.qui === "exec" && /^OUVERT/.test(l.texte)) || (l.qui === "fable" && /^(attendre|actif inconnu)/.test(l.texte))
      || (l.qui === "coeur" && /(aucun ordre|refusé|erreur)/.test(l.texte));
    for (const l of D.trace) {
      const k = l.desk || "";
      const debut = (l.qui === "veille" && /^recherche/.test(l.texte)) || (l.qui === "fable" && /^(étudie|analyse)/.test(l.texte));
      if (debut && !(courant[k] && l.qui === "fable" && !courant[k].lignes.some((x) => x.qui === "fable"))) {
        courant[k] = { cle: k + l.t, desk: l.desk, t: l.t, lignes: [] };
        liste.push(courant[k]);
      }
      if (l.desk && courant[k]) {
        courant[k].lignes.push(l);
        if (fin(l)) courant[k] = null;
      } else if (!l.desk && l.qui !== "balayage") {
        liste.push({ cle: "e" + l.t, evenement: l, t: l.t });
      }
    }
    return liste.reverse();
  }

  function resumeEpisode(ep) {
    const L = ep.lignes, trouve = (qui, re) => L.find((x) => x.qui === qui && re.test(x.texte));
    const prop = trouve("fable", /^signal /), opus = trouve("opus", /^score /), ordre = trouve("exec", /^OUVERT/);
    const attente = trouve("fable", /^attendre/), refus = trouve("coeur", /(aucun ordre|refusé)/), err = trouve("coeur", /erreur/);
    let titre = "Fable étudie les meilleurs candidats…", etat = "encours", resultat = "en cours";
    if (prop) {
      const m = prop.texte.match(/^signal (long|short) (\S+) (\d+)x/);
      titre = m ? `Fable propose : ${ep.desk === "action" ? "achat" : m[1] + " " + m[3] + "x"} <b>${esc(m[2])}</b>` : esc(prop.texte.slice(0, 60));
    }
    if (ordre) { etat = "ok"; resultat = "✔ ordre passé · " + esc(ordre.texte.replace(/^OUVERT \S+ \S+ \S+, /, "").split(", objectif")[0]); }
    else if (refus) { etat = "non"; resultat = "✗ " + esc(refus.texte.split(" : ")[0]); }
    else if (attente) { etat = "attente"; titre = "Fable préfère attendre"; resultat = "aucune opération"; }
    else if (err) { etat = "non"; resultat = esc(err.texte.slice(0, 80)); }
    const note = opus ? opus.texte.match(/^score ([\d.]+)/) : null;
    return { titre, etat, resultat, note: note ? Number(note[1]) : null };
  }

  function carteEpisode(ep, compact = false) {
    if (ep.evenement) {
      const l = ep.evenement;
      return `<div class="d-evt ${l.qui}"><span class="d-gris">${heure(l.t)}</span> ${esc(l.texte)}</div>`;
    }
    const r = resumeEpisode(ep), ouvert = !compact && ouverts.has(ep.cle);
    const corps = ouvert ? `<div class="d-ep-corps">${ep.lignes.map((l) => `<div class="d-ep-ligne ${l.qui}"><span class="qui">${
      { fable: "Fable", opus: "Opus", coeur: "Moteur", exec: "Ordre", veille: "Veille" }[l.qui] || l.qui}</span><span>${esc(l.texte)}</span></div>`).join("")}</div>` : "";
    return `<div class="d-ep ${r.etat}${compact ? " compact" : ""}" ${compact ? "" : `data-episode="${ep.cle}"`}>
      <div class="d-ep-tete"><span class="d-gris">${heure(ep.t)}</span><span class="d-tag ${ep.desk}">${nomDesk(ep.desk)}</span>
        <span class="d-ep-titre">${r.titre}</span>${r.note != null ? `<span class="d-note ${r.note >= D.reglages.seuil_verif ? "ok" : "non"}" title="note d'Opus">Opus ${r.note.toFixed(2)}</span>` : ""}</div>
      <div class="d-ep-res">${r.resultat}${compact ? "" : ` <span class="d-gris">${ouvert ? "▴ replier" : "▾ lire le raisonnement"}</span>`}</div>${corps}</div>`;
  }

  // ------------------------------------------------------------------ rendu --------------------------------
  function rendre() {
    if (!D) return;
    const r = D.reglages;
    const marche = el("d-marche");
    marche.textContent = r.actif ? "EN MARCHE · pause" : "▶ Démarrer";
    marche.classList.toggle("marche", r.actif);
    el("d-maintenant").disabled = D.en_cours;
    el("d-maintenant").textContent = D.en_cours ? "… analyse" : "⚡ Décider";
    document.querySelectorAll("#d-onglets [data-onglet]").forEach((b) => b.classList.toggle("actif", b.dataset.onglet === onglet));
    document.querySelectorAll(".d-onglet").forEach((s) => s.classList.toggle("visible", s.id === "o-" + onglet));
    if (onglet === "bord") rendreBord();
    else if (onglet === "analyse") rendreAnalyse();
    else if (onglet === "conseil") chargerConseil();
    else if (onglet === "marches") rendreMarches();
    else rendreHisto();
    reglages();
  }

  function rendreBord() {
    const c = D.compte, r = D.reglages, perf = c.valeur - c.depart, b = D.bourses;
    el("b-kpi").innerHTML = `
      <div class="k grand"><small>VALEUR DU COMPTE</small><b class="${perf < 0 ? "d-baisse" : "d-hausse"}">${dollars(c.valeur)}</b>
        <span class="${perf >= 0 ? "d-hausse" : "d-baisse"}">${signe(perf)} (${(perf / c.depart * 100).toFixed(2)} %) depuis le départ</span></div>
      <div class="k"><small>EN COURS</small><b class="${c.ouvert >= 0 ? "d-hausse" : "d-baisse"}">${signe(c.ouvert)}</b><span>${D.positions.length} position${D.positions.length > 1 ? "s" : ""} ouverte${D.positions.length > 1 ? "s" : ""}</span></div>
      <div class="k"><small>CASH DISPONIBLE</small><b>${dollars(c.cash, 0)}</b><span>${pct(c.cash / c.valeur)} du compte</span></div>
      <div class="k"><small>OPÉRATIONS FINIES</small><b>${c.operations}</b><span>${c.reussite == null ? "pas encore de bilan" : pct(c.reussite) + " gagnantes"}</span></div>
      <div class="k" data-aide="desk_cout"><small>IA AUJOURD'HUI</small><b>${dollars(D.appels.cout, 2)}</b><span>${D.appels.n}/${r.appels_max_jour} décisions</span></div>
      <div class="k"><small>BOURSES</small><b style="font-size:14px"><span class="${b.newyork[0] ? "d-hausse" : "d-gris"}" title="${esc(b.newyork[1])}">● New York</span><br><span class="${b.paris[0] ? "d-hausse" : "d-gris"}" title="${esc(b.paris[1])}">● Paris</span></b><span>cryptos : 24 h/24</span></div>`;
    const eps = episodes();
    el("b-desks").innerHTML = [["crypto", "DESK CRYPTOS", "24 h/24 · hausse ou baisse · levier"], ["action", "DESK BOURSE", "actions · ETF · futures & matières premières"]].map(([cl, titre, sous]) => {
      const d = (D.desks || {})[cl] || {}, pos = D.positions.filter((p) => p.classe === cl);
      const cands = (D.classement?.liste || []).filter((x) => x.classe === cl && x.code !== "position").slice(0, 5);
      const dernier = eps.find((e) => e.desk === cl);
      const etat = d.en_cours ? "analyse en cours…" : !r.actif ? "desk en pause" : d.balayage ? d.balayage.texte.split(" · ").slice(-1)[0] : "premier balayage…";
      return `<div class="d-bloc d-carte-desk ${cl}${d.en_cours ? " actif" : ""}">
        <div class="d-carte-tete"><b>${d.en_cours ? "◉" : r.actif ? "●" : "○"} ${titre}</b><span class="d-gris">${sous}</span>
          <span class="d-droite">${pos.length}/${r.positions_max} positions</span></div>
        <div class="d-etat">${esc(etat)}${d.balayage && !d.en_cours ? ` <span class="d-gris">· vérifié à ${heure(d.balayage.t)}</span>` : ""}</div>
        <div class="d-sous-titre">Positions ouvertes</div>
        ${pos.map(lignePosition).join("") || `<div class="d-vide">Aucune position : le desk attend une occasion avec une espérance positive.</div>`}
        <div class="d-sous-titre">Meilleurs candidats <span class="d-gris">(clique pour analyser)</span></div>
        <div class="d-cands">${cands.map((x) => `<div class="d-cand ${x.code}" data-sel="${x.symbole}" title="${esc(x.statut)}">
          <b>${esc(libelle(x))}</b><span class="${x.sens === "long" ? "d-hausse" : "d-baisse"}">${x.sens === "long" ? "▲" : "▼"} ${pct(x.mc)}</span><small>${esc(x.statut)}</small></div>`).join("") || `<div class="d-vide">—</div>`}</div>
        <div class="d-sous-titre">Dernière décision</div>
        ${dernier ? carteEpisode(dernier, true) : `<div class="d-vide">Pas encore de décision aujourd'hui.</div>`}
      </div>`;
    }).join("");
    el("b-desks").insertAdjacentHTML("beforeend", carteTendance());
    el("d-courbe-info").innerHTML = c.pire_recul < 0 ? `pire recul <span class="d-baisse">${signe(c.pire_recul, 0)}</span> · sommet ${dollars(c.sommet, 0)}` : "";
    rendreFil(eps);
    dessinerCourbe();
  }

  function carteTendance() {
    const r = D.reglages, T = D.tendance || {}, pos = D.positions.filter((p) => p.tendance);
    const res = (D.compte.par_classe.tendance || { total: 0, n: 0 });
    const latent = pos.reduce((a, p) => a + gainPos(p), 0), engage = pos.reduce((a, p) => a + p.notionnel, 0);
    const cibles = Object.entries(T.cibles || {}).sort((a, b) => Math.abs(b[1].poids) - Math.abs(a[1].poids));
    const lignes = cibles.map(([sym, c]) => {
      const p = pos.find((x) => x.symbole === sym), g = p ? gainPos(p) : null;
      return `<div class="t-ligne" data-sel="${sym}"><b>${esc(court(sym))}</b>
        <span class="${c.tendance >= 0 ? "d-hausse" : "d-baisse"}">${c.tendance >= 0 ? "▲" : "▼"} ${(c.tendance * 100).toFixed(1)} %</span>
        <span class="d-gris">${Math.round(c.vol * 100)} %/an</span>
        <span>${p ? `${p.sens === "long" ? "achat" : "vente"} ${dollars(p.notionnel, 0)}` : '<span class="d-gris">—</span>'}</span>
        <span class="${g == null ? "d-gris" : g >= 0 ? "d-hausse" : "d-baisse"}">${g == null ? "" : signe(g, 0)}</span></div>`;
    }).join("");
    return `<div class="d-bloc d-carte-desk tendance" data-aide="desk_tendance">
      <div class="d-carte-tete"><b>${r.tendance_active ? "●" : "○"} DESK TENDANCE</b><span class="d-gris">sans IA · ${D.tendance_jours} jours · hausse ou baisse · rééquilibré chaque jour</span>
        <span class="d-droite">${r.tendance_active ? `budget ${pct(r.tendance_part)} du compte` : "arrêté"}</span></div>
      <div class="d-etat">${!r.tendance_active ? "Desk arrêté (réglages ⚙)." : T.t ? `Rééquilibré le ${jourHeure(T.t)} · engagé ${dollars(engage, 0)} · en cours <span class="${latent >= 0 ? "d-hausse" : "d-baisse"}">${signe(latent, 0)}</span> · opérations finies <span class="${res.total >= 0 ? "d-hausse" : "d-baisse"}">${signe(res.total, 0)}</span>` : "Premier rééquilibrage dans moins d'une minute…"}</div>
      ${lignes ? `<div class="t-table"><div class="t-ligne t-tete"><span>Crypto</span><span>Tendance ${D.tendance_jours} j</span><span>Agitation</span><span>Position</span><span>En cours</span></div>${lignes}</div>` : ""}
    </div>`;
  }

  function lignePosition(p) {
    const g = gainPos(p), px = p.prix || p.entree;
    // jauge : 0 = stop, 1 = objectif (dans le sens de la position)
    const v = (x) => p.sens === "long" ? (x - p.sl) / ((p.tp - p.sl) || 1) : (p.sl - x) / ((p.sl - p.tp) || 1);
    const ici = Math.max(0, Math.min(1, v(px))), entree = Math.max(0, Math.min(1, v(p.entree)));
    return `<div class="d-pos" data-sel="${p.symbole}" title="${esc(p.raison)}">
      <div class="d-pos-l1"><span style="color:${couleur(p)}">●</span> <b>${esc(libelle(p))}</b>
        <span class="${p.sens === "long" ? "d-hausse" : "d-baisse"}">${sensTxt(p)}</span>
        <span class="d-gris">${quantite(p)} ${p.classe === "action" ? (p.symbole.endsWith("=F") ? "unités" : "part" + (p.notionnel / p.entree >= 2 ? "s" : "")) : esc(court(p.symbole))} · depuis ${duree(Date.now() / 1000 - p.ouvert_le)}</span>
        <span class="d-droite"><b class="${g >= 0 ? "d-hausse" : "d-baisse"}">${signe(g)}</b> <span class="d-gris">(${(g / p.marge * 100).toFixed(1)} %)</span>
        <button data-fermer="${p.id}" title="Fermer maintenant">✕</button></span></div>
      <div class="d-jauge" data-aide="desk_jauge"><span class="d-j-sl">${p.suiveur ? "🛡 " : ""}stop ${prixTxt(p.sl)}</span>
        <div class="d-j-barre"><i class="d-j-entree" style="left:${entree * 100}%"></i><i class="d-j-prix ${g >= 0 ? "haut" : "bas"}" style="left:${ici * 100}%"></i></div>
        <span class="d-j-tp">objectif ${prixTxt(p.tp)}</span></div></div>`;
  }

  function rendreFil(eps) {
    eps = eps || episodes();
    el("b-fil-info").textContent = eps.length ? `${eps.filter((e) => !e.evenement).length} tours récents` : "";
    el("b-fil-liste").innerHTML = eps.slice(0, 40).map((e) => carteEpisode(e)).join("")
      || `<div class="d-vide">Rien encore : démarre le desk, ou clique sur ⚡ Décider.</div>`;
  }

  function rendreAnalyse() {
    const liste = D.classement?.liste || [];
    const ligne = (x, i) => {
      const p = piece(x.symbole);
      return `<div class="d-ligne-actif ${x.code}${x.symbole === sel ? " choisi" : ""}" data-sel="${x.symbole}" title="${esc(x.statut)}">
        <span class="d-gris">${i + 1}</span><span class="pastille" style="background:${couleur(x)}">${esc(libelle(x).slice(0, 4))}</span>
        <b>${esc(libelle(x))}</b><span>${prixTxt(p.prix)}</span>
        <span class="${p.var24 >= 0 ? "d-hausse" : "d-baisse"}">${p.var24 == null ? "" : (p.var24 >= 0 ? "+" : "") + p.var24.toFixed(1) + "%"}</span>
        <span class="${x.sens === "long" ? "d-hausse" : "d-baisse"}">${x.sens === "long" ? "▲" : "▼"}${pct(x.mc)}</span>
        <i class="d-pt ${x.code}" title="${esc(x.statut)}"></i></div>`;
    };
    el("a-liste-corps").innerHTML = ["crypto", "action"].map((cl) =>
      `<div class="d-sous-titre">${cl === "crypto" ? "Cryptos · 24 h/24" : "Bourse · actions, ETF, futures"}</div>` +
      liste.filter((x) => x.classe === cl).map((x) => ligne(x, liste.indexOf(x))).join("")).join("")
      + `<div class="d-legende"><i class="d-pt occasion"></i> à soumettre <i class="d-pt vu"></i> étudié <i class="d-pt position"></i> en position <i class="d-pt faible"></i> faible / fermé</div>`;
    el("a-liste-info").textContent = D.classement ? "vérifiés à " + heure(D.classement.t) : "";

    const f = piece(sel), x = rang(sel), pos = D.positions.find((p) => p.symbole === sel), mc = f.mc;
    el("a-entete").innerHTML = `<span class="pastille" style="background:${couleur(f)}">${esc(libelle(f).slice(0, 4))}</span>
      <div><b>${esc(f.nom || libelle(f))}</b> <span class="d-gris">${esc(f.symbole)} · desk ${nomDesk(f.classe)}</span>
        <div><b style="font-size:20px">${prixTxt(f.prix)}</b> <span class="${f.var24 >= 0 ? "d-hausse" : "d-baisse"}">${f.var24 == null ? "" : (f.var24 >= 0 ? "+" : "") + f.var24.toFixed(2) + (f.classe === "action" ? " % aujourd'hui" : " % sur 24 h")}</span>
        ${f.classe === "action" ? ` · <span class="${f.ouvert ? "d-hausse" : "d-gris"}">${esc(f.horaire || "")}</span>` : ""}</div></div>
      <div class="d-droite">${pos ? `<b class="${gainPos(pos) >= 0 ? "d-hausse" : "d-baisse"}">EN POSITION · ${sensTxt(pos)} · ${signe(gainPos(pos))}</b>` : x ? `<span class="d-statut ${x.code}">${esc(x.statut)}</span>` : ""}</div>`;

    // le cœur
    const dernier = (qui) => [...D.trace].reverse().find((l) => l.qui === qui && (!l.desk || l.desk === f.classe));
    const df = dernier("fable"), dop = dernier("opus");
    el("d-et-fable").innerHTML = `<b>FABLE 5.2 · desk ${nomDesk(f.classe)}</b>${esc(df ? df.texte.slice(0, 90) : "en attente")}`;
    el("d-et-opus").innerHTML = `<b>OPUS 5.5</b>${esc(dop ? dop.texte.slice(0, 90) : "en attente")}`;
    const enCours = (D.desks || {})[f.classe]?.en_cours;
    el("d-et-coeur").innerHTML = `<b>${enCours ? "SUPERPOSITION · ANALYSE" : D.reglages.actif ? "VEILLE ACTIVE" : "DESK EN PAUSE"}</b>P(hausse) ${f.p_long != null ? pct(f.p_long) : "—"} · ${esc(libelle(f))}`;
    el("d-orbite-classe").textContent = f.classe === "action" ? "DE LA BOURSE" : "DES CRYPTOS";
    const m = D.modeles;
    el("d-prix-fable").textContent = `${m.decideur.id} · ${m.decideur.prix[0]} $ / ${m.decideur.prix[1]} $ par 1M`;
    el("d-prix-opus").textContent = `${m.verificateur.id} · ${m.verificateur.prix[0]} $ / ${m.verificateur.prix[1]} $ par 1M`;
    el("d-psi").textContent = f.alpha != null ? `|ψ⟩ = ${f.alpha.toFixed(2)}|L⟩ + ${f.beta.toFixed(2)}|S⟩` : "|ψ⟩ = α|L⟩ + β|S⟩";

    // le prix
    const zp = el("a-prix");
    zp.dataset.sym = sel;
    el("a-prix-info").textContent = (f.classe === "action" ? "bougies 1 h" : "bougies 5 min") + (pos ? " · entrée, stop et objectif de la position" : mc ? " · stop et objectif que proposerait le moteur" : "");
    zp.querySelector(".d-titre").firstChild.textContent = "Prix · " + (f.classe === "action" ? libelle(f) : court(sel) + "-PERP") + " ";
    chargerBougies(sel);

    // le verdict
    const E = esperance(mc), r = D.reglages;
    const mise = mc ? Math.min(r.mise_max, Math.max(0, mc.kelly) * r.kelly_fraction) : 0;
    const verdict = !mc ? ["—", "gris", "En attente de la première analyse."]
      : E > 0.1 && mc.p >= r.seuil_mc ? ["AVANTAGE", "ok", "L'espérance est positive : un bon candidat à soumettre à Fable."]
      : E > 0 ? ["AVANTAGE MINCE", "moyen", "Légèrement positif : les frais et l'incertitude peuvent l'effacer."]
      : ["PAS D'AVANTAGE", "non", "En moyenne, on perdrait : le desk n'ouvre pas."];
    const barre = (v, min, max, centre, coul) => {
      const z = (centre - min) / (max - min) * 100, w = (Math.max(min, Math.min(max, v)) - min) / (max - min) * 100;
      return `<div class="d-barre"><i class="z" style="left:${z}%"></i><i class="v" style="left:${Math.min(z, w)}%;width:${Math.abs(w - z)}%;background:${coul}"></i></div>`;
    };
    el("a-verdict-corps").innerHTML = mc ? `
      <div class="d-verdict-titre ${verdict[1]}">${verdict[0]}<small>${verdict[2]}</small></div>
      <div class="d-mesure"><span>Probabilité de hausse <small>(signaux)</small></span>${barre(f.p_long, 0, 1, 0.5, f.p_long >= 0.5 ? COUL.long : COUL.short)}<b>${pct(f.p_long)}</b></div>
      <div class="d-mesure"><span>Avenirs gagnants <small>(${f.sens === "long" ? (f.classe === "action" ? "achat" : "long") : (f.classe === "action" ? "vente" : "short")}, Monte-Carlo)</small></span>${barre(mc.p, 0, 1, 0.5, mc.p >= 0.5 ? COUL.long : COUL.short)}<b>${pct(mc.p)}</b></div>
      <div class="d-mesure"><span>Gain moyen / perte moyenne <small>(b)</small></span>${barre(mc.b, 0, 3, 1, mc.b >= 1 ? COUL.long : COUL.short)}<b>${mc.b.toFixed(2)}</b></div>
      <div class="d-mesure"><span>Espérance par 1 $ risqué <small>(E)</small></span>${barre(E, -0.6, 0.6, 0, E >= 0 ? COUL.long : COUL.short)}<b class="${E >= 0 ? "d-hausse" : "d-baisse"}">${E >= 0 ? "+" : ""}${E.toFixed(2)} $</b></div>
      <div class="d-mesure"><span>Mise conseillée <small>(Kelly × ${r.kelly_fraction})</small></span>${barre(mise, 0, r.mise_max, 0, COUL.core)}<b>${mise > 0 ? pct(mise, 1) + " du compte" : "rien"}</b></div>
      <p class="d-explique">Objectif ${pct(mc.tp, 1)}, stop ${pct(mc.sl, 1)}, horizon ${f.classe === "action" ? "10 jours de Bourse" : "12 h"}. ${x ? "Statut : " + esc(x.statut) + "." : ""}</p>` : `<div class="d-vide">En attente de la première analyse.</div>`;

    // les signaux pondérés
    const cl = f.classe || "crypto", noms = D.signaux[cl] || [], poids = D.poids[cl] || {}, s = f.signaux || {};
    const contrib = noms.map((n) => { const pw = poids[n] || { signe: 1, poids: 0.2 }; return { n, pw, v: (s[n] ?? 0) * pw.signe * pw.poids, brut: s[n] ?? 0 }; });
    const echelle = Math.max(0.15, ...contrib.map((k) => Math.abs(k.v)));
    el("a-signaux-corps").innerHTML = contrib.map(({ n, pw, v, brut }) => `
      <div class="d-signal" title="${esc((SIGNAUX_FR[n] || [n, ""])[1])}">
        <div class="d-sig-nom"><b>${esc((SIGNAUX_FR[n] || [n])[0])}</b>${pw.net && pw.ic < 0 ? ' <span class="d-badge inv" title="il a annoncé l\'inverse ces dernières semaines : presque ignoré">contredit</span>' : ""}
          ${pw.ic == null ? "" : pw.net ? '<span class="d-badge ok" title="son effet passé dépasse le hasard">fiable</span>' : '<span class="d-badge bruit" title="effet passé pas encore prouvé">bruit</span>'}
          <small>${esc((f.details || {})[n] || "")}</small></div>
        <div class="d-sig-barre"><i class="z"></i><i class="v ${v >= 0 ? "haut" : "bas"}" style="${v >= 0 ? "left:50%" : `left:${50 - Math.abs(v) / echelle * 50}%`};width:${Math.abs(v) / echelle * 50}%"></i></div>
        <div class="d-sig-val"><b class="${v >= 0 ? "d-hausse" : "d-baisse"}">${v >= 0 ? "▲" : "▼"} ${Math.abs(v).toFixed(2)}</b><small>brut ${brut >= 0 ? "+" : ""}${brut.toFixed(2)} · poids ${pct(pw.poids)}</small></div>
      </div>`).join("") + (f.p_long != null ? `<p class="d-explique">Somme pondérée → <b>${pct(f.p_long)}</b> de chances de hausse selon le moteur. ${D.calibration_t ? "Poids calibrés le " + jourHeure(D.calibration_t) + "." : ""}</p>` : "");
    el("a-signaux-info").textContent = "◀ baisse · hausse ▶";

    // Monte-Carlo : texte
    if (mc) {
      const ch = mc.chemins || [], haut = Math.log(1 + mc.tp), bas = Math.log(1 - mc.sl);
      const fins = ch.map((c) => c.c[c.c.length - 1]);
      const tp = fins.filter((v) => v >= haut - 1e-6).length, sl = fins.filter((v) => v <= bas + 1e-6).length;
      const milieu = ch.length - tp - sl, milieuG = ch.filter((c, i) => c.g && fins[i] < haut - 1e-6 && fins[i] > bas + 1e-6).length;
      el("a-mc-texte").innerHTML = `Sur ${ch.length} avenirs : <b class="d-hausse">${tp} touchent l'objectif</b>, <b class="d-baisse">${sl} le stop</b>, ${milieu} finissent entre les deux (${milieuG} en gain). Médiane finale : <b>${pct(Math.exp(mediane(fins)) - 1, 1)}</b>.`;
      el("a-mc-info").textContent = (f.sens === "long" ? "▲ " : "▼ ") + (f.classe === "action" ? "10 jours" : "12 h");
    } else el("a-mc-texte").textContent = "";

    // actualités et historique
    const v = (D.veille || {})[sel], mac = (D.veille || {})._macro;
    const passes = D.fills.filter((y) => y.symbole === sel), fant = (D.ombres.dernieres || []).filter((y) => y.symbole === sel);
    const lec = D.lecons.filter((y) => y.symbole === sel);
    el("a-infos-corps").innerHTML =
      `<div class="d-sous-titre">Actualités (veille web)</div>` +
      (v ? `<div class="d-info${v.risque ? " risque" : ""}">${v.risque ? "⚠ <b>Événement proche</b> · " : ""}${esc(v.actualite)}<small>Prochain événement : ${esc(v.evenement)} · recherché à ${heure(v.t)}</small></div>`
         : `<div class="d-vide">Pas encore recherché : la veille ne cherche que pour les 3 meilleurs candidats, juste avant une décision.</div>`) +
      (mac ? `<div class="d-info macro"><b>Calendrier économique</b> · ${esc(mac.texte)}<small>recherché à ${heure(mac.t)}</small></div>` : "") +
      `<div class="d-sous-titre">Ce que le desk a fait sur ${esc(libelle(f))}</div>` +
      ([...passes.map((y) => `<div class="d-mini-ligne"><span class="d-gris">${jourHeure(y.ferme_le)}</span><span>${sensTxt(y)} · ${motifTxt(y)}</span><b class="${y.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(y.gain)}</b></div>`),
        ...fant.map((y) => `<div class="d-mini-ligne"><span class="d-gris">${jourHeure(y.ferme_le)}</span><span>fantôme · ${esc(y.pourquoi)}</span><b class="${y.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(y.gain)}</b></div>`),
        ...lec.map((y) => `<div class="d-mini-ligne lecon"><span class="d-gris">${jourHeure(y.t)}</span><span>💡 ${esc(y.texte)}</span></div>`)].join("")
        || `<div class="d-vide">Aucune opération sur cet actif pour l'instant.</div>`);
    dessinerPrix(el("a-prix"));
  }

  const mediane = (a) => { const s = [...a].sort((x, y) => x - y); return s.length ? s[Math.floor(s.length / 2)] : 0; };
  const motifTxt = (y) => ({ OBJECTIF: "objectif atteint", STOP: y.suiveur ? "stop suiveur (gain protégé)" : "stop touché", "DURÉE": "durée max",
                             MANUEL: "fermée à la main", "RÉÉQUILIBRAGE": "rééquilibrage (tendance)", "TENDANCE RETOURNÉE": "tendance retournée", "LIQUIDÉ": "liquidée" }[y.motif] || y.motif);

  function rendreHisto() {
    const c = D.compte, pc = c.par_classe, br = D.brier;
    const total = pc.crypto.total + pc.action.total;
    el("h-resume").innerHTML = `
      <div class="k"><small>OPÉRATIONS FINIES</small><b>${c.operations}</b><span>${c.gagnes} gagnées · ${c.perdus} perdues</span></div>
      <div class="k"><small>RÉUSSITE</small><b>${c.reussite == null ? "—" : pct(c.reussite, 1)}</b><span>part des opérations gagnantes</span></div>
      <div class="k"><small>GAIN DES OPÉRATIONS FINIES</small><b class="${total >= 0 ? "d-hausse" : "d-baisse"}">${signe(total)}</b><span>cryptos ${signe(pc.crypto.total, 0)} · actions ${signe(pc.action.total, 0)}</span></div>
      <div class="k"><small>PIRE RECUL</small><b class="${c.pire_recul < 0 ? "d-baisse" : ""}">${c.pire_recul < 0 ? "−" + dollars(-c.pire_recul, 0) : "aucun"}</b><span>plus grosse baisse depuis un sommet</span></div>
      <div class="k"><small>FINANCEMENT PAYÉ</small><b>${signe(-c.frais_financement, 2)}</b><span>coût des positions crypto à levier</span></div>
      <div class="k" data-aide="desk_brier"><small>FIABILITÉ DES PRÉVISIONS</small><b>${br ? (br.fable <= br.mc ? "Fable" : "Monte-Carlo") + " meilleur" : "—"}</b>
        <span>${br ? `Brier Fable ${br.fable.toFixed(3)} · MC ${br.mc.toFixed(3)} (${br.n} op.)` : "après 1 opération finie"}</span></div>`;
    el("h-fills-info").textContent = D.fills.length ? `${D.fills.length} dernières` : "";
    el("h-fills-liste").innerHTML = D.fills.length ? `<div class="d-table"><div class="d-th"><span>Fermée</span><span>Actif</span><span>Sens</span><span>Entrée → sortie</span><span>Durée</span><span>Comment</span><span>Résultat</span></div>` +
      D.fills.map((y) => `<div class="d-tr" data-sel="${y.symbole}" title="${esc(y.raison)}"><span class="d-gris">${jourHeure(y.ferme_le)}</span><b>${esc(libelle(y))}</b>
        <span class="${y.sens === "long" ? "d-hausse" : "d-baisse"}">${sensTxt(y)}</span><span>${prixTxt(y.entree)} → ${prixTxt(y.sortie)}</span>
        <span>${duree(y.ferme_le - y.ouvert_le)}</span><span>${motifTxt(y)}</span><b class="${y.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(y.gain)}</b></div>`).join("") + "</div>"
      : `<div class="d-vide">Aucune opération finie pour l'instant.</div>`;
    el("h-appris-info").textContent = D.calibration_t ? "calibré le " + jourHeure(D.calibration_t) : "calibration en cours…";
    el("h-appris-corps").innerHTML = ["crypto", "action"].map((cl) => `<div class="d-sous-titre">Desk ${nomDesk(cl)}</div>
      <div class="d-table appris"><div class="d-th"><span>Signal</span><span>Poids</span><span>Corrélation passée</span><span>Verdict</span><span>Ajustement</span></div>` +
      (D.signaux[cl] || []).map((n) => { const pw = (D.poids[cl] || {})[n] || {};
        return `<div class="d-tr" title="${esc((SIGNAUX_FR[n] || ["", ""])[1])}"><b>${esc((SIGNAUX_FR[n] || [n])[0])}</b><span>${pct(pw.poids || 0)}</span>
          <span>${pw.ic == null ? "non mesurable" : (pw.ic >= 0 ? "+" : "") + pw.ic.toFixed(3)}</span>
          <span>${pw.ic == null ? '<span class="d-gris">—</span>' : pw.net ? (pw.ic < 0 ? '<span class="d-badge inv">contredit · ignoré</span>' : '<span class="d-badge ok">fiable</span>') : '<span class="d-badge bruit">dans le bruit</span>'}</span>
          <span class="${(pw.appris || 1) >= 1 ? "d-hausse" : "d-baisse"}">×${(pw.appris || 1).toFixed(2)}</span></div>`; }).join("") + "</div>").join("");
    const o = D.ombres;
    el("d-fantomes-info").innerHTML = o.n ? `${o.gagnes}/${o.n} auraient gagné · <span class="${o.total >= 0 ? "d-baisse" : "d-hausse"}">${signe(o.total, 0)}</span>` : (o.en_cours ? `${o.en_cours} en cours` : "");
    el("d-fantomes-liste").innerHTML = (o.n ? `<div class="d-verdict">${o.total < 0 ? `Les refus ont <b class="d-hausse">évité ${dollars(-o.total, 0)} de pertes</b> : le veto protège le compte.`
        : `Les refus ont <b class="d-baisse">laissé passer ${dollars(o.total, 0)} de gains</b> : le desk est peut-être trop prudent (baisse le « score mini d'Opus »).`}</div>` : "") +
      (o.dernieres.map((y) => `<div class="d-mini-ligne"><span class="d-gris">${jourHeure(y.ferme_le)}</span><b>${esc(libelle(y))}</b>
        <span>${y.sens} · ${esc(y.pourquoi)}</span><span class="${y.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(y.gain)}</span></div>`).join("")
        || `<div class="d-vide">${o.en_cours ? o.en_cours + " opération(s) refusée(s) suivie(s) en ce moment…" : "Aucune opération refusée pour l'instant."}</div>`);
    el("d-lecons-info").textContent = D.lecons.length ? D.lecons.length + " récentes" : "";
    el("d-lecons-liste").innerHTML = D.lecons.map((l) => `<div class="d-mini-ligne lecon"><span class="d-gris">${jourHeure(l.t)}</span>
      <b class="${l.gain >= 0 ? "d-hausse" : "d-baisse"}">${esc(court(l.symbole))}</b><span>${esc(l.texte)}</span></div>`).join("")
      || `<div class="d-vide">Une leçon s'écrira après chaque opération close.</div>`;
  }

  // ------------------------------------------------------------------ ④ le conseil des IA -------------------
  let C = null, cTemps = 0, cCle = "";
  const bilansOuverts = new Set();
  const PARAM_FR = { seuil_verif: "Score mini d'Opus", seuil_mc: "Monte-Carlo mini", kelly_fraction: "Fraction de Kelly",
    mise_max: "Mise max par position", risque_par_operation: "Perte max si stop touché", levier_max: "Levier maximal",
    positions_max: "Positions par desk", pause_min: "Tour de routine (min)", duree_max_h: "Durée max crypto (h)",
    duree_max_jours_actions: "Durée max action (jours)" };
  const valParam = (k, v) => ["seuil_mc", "mise_max", "risque_par_operation"].includes(k) ? (v * 100).toFixed(k === "risque_par_operation" ? 1 : 0) + " %"
    : ["seuil_verif", "kelly_fraction"].includes(k) ? Number(v).toFixed(2) : String(v);

  async function chargerConseil(force = false) {
    const cle = D ? `${D.conseil?.dernier}|${D.conseil?.en_cours}|${(D.conseil?.consignes || []).length}` : "";
    if (!force && C && cle === cCle && Date.now() - cTemps < 60000) return rendreConseil();
    cTemps = Date.now(); cCle = cle;
    try {
      const r = await fetch("/trading/desk/conseil");
      if (r.ok) C = await r.json();
    } catch (e) { /* on garde l'ancien */ }
    if (C && C.bilans.length && !bilansOuverts.size) bilansOuverts.add(String(C.bilans[0].t));
    rendreConseil();
  }

  function liste(items, classe) {
    return items && items.length ? `<ul class="c-liste ${classe}">${items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
  }

  function rendreConseil() {
    if (!C || onglet !== "conseil") return;
    // ce soir à l'heure du bilan ; demain si celui de ce soir est déjà passé
    const prochain = new Date(); prochain.setUTCHours(C.heure[0], C.heure[1], 0, 0);
    if (prochain < new Date()) prochain.setUTCDate(prochain.getUTCDate() + 1);
    const rg = C.reglages;
    el("c-tete").innerHTML = `
      <div class="c-intro" data-aide="desk_conseil">
        <div class="d-logos"><div class="d-logo fable">${ETOILE}</div><div class="d-logo opus">${ETOILE}</div></div>
        <div><b>LE CONSEIL DU SOIR</b><span>Fable et Opus relisent leur journée, discutent de leurs erreurs et de ce qui a marché,
          puis ajustent eux-mêmes leurs réglages et leurs consignes. ${C.en_cours ? '<b class="c-encours">● réunion en cours…</b>' :
          rg.conseil_actif ? `Prochain bilan : <b>${prochain.toLocaleString("fr-FR", { weekday: "long", hour: "2-digit", minute: "2-digit" })}</b>.` : "Bilan automatique désactivé."}</span></div>
      </div>
      <div class="c-options">
        <label class="case"><input type="checkbox" data-cr="conseil_actif" ${rg.conseil_actif ? "checked" : ""}> Bilan chaque soir</label>
        <label class="case"><input type="checkbox" data-cr="conseil_modifie" ${rg.conseil_modifie ? "checked" : ""}> Les IA peuvent modifier les réglages</label>
        <button class="d-bouton" id="c-lancer" type="button" ${C.en_cours ? "disabled" : ""}>🧠 Faire le bilan maintenant</button>
      </div>`;
    el("c-consignes-info").textContent = C.consignes.length ? `${C.consignes.length} / 5` : "";
    el("c-consignes-liste").innerHTML = C.consignes.map((c, i) => `<div class="c-consigne"><span>${i + 1}</span><p>${esc(c)}</p>
      <button data-retirer="${i}" title="Retirer cette consigne">✕</button></div>`).join("")
      || `<div class="d-vide">Aucune consigne pour l'instant : le premier bilan en écrira.</div>`;
    el("c-bilans").innerHTML = C.bilans.map(carteBilan).join("") || `<div class="d-bloc"><div class="d-vide" style="padding:16px">
      Pas encore de bilan. Le premier aura lieu ce soir s'il y a eu des décisions dans la journée — ou lance-le maintenant.</div></div>`;
  }

  function carteBilan(b) {
    const k = String(b.t), ouvert = bilansOuverts.has(k), st = b.stats, a = b.auto, o = b.critique, sy = b.synthese;
    const appliques = b.changements.filter((c) => c.statut === "appliqué" && !c.annule).length;
    const tete = `<div class="c-bilan-tete" data-bilan="${k}">
        <b>${new Date(b.t * 1000).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })}</b>
        <span class="c-puce">${st.operations} op. · <span class="${st.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(st.gain, 0)}</span></span>
        <span class="c-puce">${st.decisions} décisions : ${st.ordres} ordres · ${st.attentes} attentes · ${st.refus} refus</span>
        ${st.fantomes ? `<span class="c-puce">fantômes ${signe(st.fantomes_gain, 0)}</span>` : ""}
        <span class="c-puce ${appliques ? "chg" : ""}">${appliques ? appliques + " réglage(s) changé(s)" : "réglages inchangés"}</span>
        <span class="d-droite d-gris">${dollars(b.cout, 2)} · ${ouvert ? "▴" : "▾"}</span></div>`;
    if (!ouvert) return `<div class="d-bloc c-bilan">${tete}<div class="c-resume-court">${esc(sy.resume)}</div></div>`;
    const avis = (o.avis || []).map((x) => `<li><span class="c-avis ${x.position === "contre" ? "non" : "ok"}">${esc(x.position)}</span>
      <b>${esc(PARAM_FR[x.parametre] || x.parametre)}</b> ${x.position !== "contre" ? "→ " + esc(valParam(x.parametre, x.valeur)) : ""} — ${esc(x.raison)}</li>`).join("");
    const props = (a.propositions || []).map((x) => `<li><b>${esc(PARAM_FR[x.parametre] || x.parametre)}</b> → ${esc(valParam(x.parametre, x.valeur))} — ${esc(x.raison)}</li>`).join("");
    const chg = b.changements.map((c, i) => `<div class="d-tr"><b>${esc(PARAM_FR[c.parametre] || c.parametre)}</b>
        <span>${esc(valParam(c.parametre, c.avant))} → <b>${esc(valParam(c.parametre, c.apres))}</b>${c.limite ? ` <span class="d-gris" title="valeur voulue ${esc(valParam(c.parametre, c.voulu))}, bornée par les garde-fous">(borné)</span>` : ""}</span>
        <span class="c-statut ${c.annule ? "annule" : c.statut === "appliqué" ? "ok" : "non"}">${c.annule ? "annulé" : esc(c.statut)}</span>
        <span class="d-gris">${esc(c.raison)}</span>
        <span>${c.statut === "appliqué" && !c.annule ? `<button class="d-bouton petit" data-annuler="${k}|${i}">↺ annuler</button>` : ""}</span></div>`).join("");
    return `<div class="d-bloc c-bilan ouvert">${tete}
      <div class="c-discussion">
        <div class="c-bulle fable"><div class="c-qui">◆ FABLE · auto-analyse</div><p>${esc(a.analyse)}</p>
          <div class="c-deux"><div><small>✔ ce qui a marché</small>${liste(a.positifs, "ok") || '<p class="d-gris">—</p>'}</div>
            <div><small>✗ ses erreurs</small>${liste(a.erreurs, "non") || '<p class="d-gris">—</p>'}</div></div>
          ${props ? `<small>Il propose</small><ul class="c-liste">${props}</ul>` : '<small>Aucun changement proposé.</small>'}</div>
        <div class="c-bulle opus"><div class="c-qui">OPUS · critique et auto-critique ◆</div><p>${esc(o.reponse)}</p>
          <div class="c-deux"><div><small>✔ ce qu'il a bien fait</small>${liste(o.positifs, "ok") || '<p class="d-gris">—</p>'}</div>
            <div><small>✗ ses propres erreurs</small>${liste(o.erreurs, "non") || '<p class="d-gris">—</p>'}</div></div>
          ${avis ? `<small>Son avis sur les réglages</small><ul class="c-liste">${avis}</ul>` : ""}</div>
        <div class="c-bulle fable conclusion"><div class="c-qui">◆ FABLE · conclusion</div><p>${esc(sy.resume)}</p>
          ${sy.consignes.length ? `<small>Consignes pour demain</small>${liste(sy.consignes, "")}` : ""}
          <small>À vérifier au prochain bilan</small><p class="d-gris">${esc(sy.a_surveiller)}</p>
          ${sy.pour_l_utilisateur ? `<div class="c-demande"><small>✉ Ils te demandent</small><p>${esc(sy.pour_l_utilisateur)}</p></div>` : ""}</div>
      </div>
      ${chg ? `<div class="d-sous-titre" style="margin:12px 12px 5px">Réglages</div><div class="d-table c-chg"><div class="d-th"><span>Réglage</span><span>Avant → après</span><span>Statut</span><span>Pourquoi</span><span></span></div>${chg}</div>` : ""}
    </div>`;
  }

  // ------------------------------------------------------------------ ⑤ marchés -----------------------------
  const GROUPES_MACRO = { indices: "Indices", risque: "Risque", taux: "Taux", forex: "Devises", matieres: "Matières premières", futures: "Futures" };
  const TV_SYMBOLES = [["FOREXCOM:SPXUSD", "S&P 500"], ["FOREXCOM:NSXUSD", "Nasdaq 100"], ["TVC:CAC40", "CAC 40"], ["TVC:VIX", "VIX"],
    ["TVC:DXY", "Dollar"], ["FX:EURUSD", "EUR/USD"], ["TVC:US10Y", "Taux 10 ans"], ["OANDA:XAUUSD", "Or"], ["TVC:USOIL", "Pétrole"],
    ["AMEX:SPY", "SPY"], ["NASDAQ:QQQ", "QQQ"], ["BINANCE:BTCUSDT", "Bitcoin"]];
  let tvMonte = false, tvSymbole = localStorage.getItem("desk-tv") || "FOREXCOM:SPXUSD";
  function widgetTV(id, script, config) {
    const zone = el(id);
    zone.innerHTML = '<div class="tradingview-widget-container" style="height:100%;width:100%"><div class="tradingview-widget-container__widget" style="height:100%;width:100%"></div></div>';
    const sc = document.createElement("script");
    sc.src = "https://s3.tradingview.com/external-embedding/embed-widget-" + script + ".js";
    sc.async = true;
    sc.textContent = JSON.stringify(config);
    zone.firstChild.appendChild(sc);
  }
  function grapheTV() {
    el("m-symboles").innerHTML = TV_SYMBOLES.map(([s, n]) => `<button class="d-bouton petit${s === tvSymbole ? " actif" : ""}" data-tv="${s}">${esc(n)}</button>`).join("");
    widgetTV("m-tv-graphe-w", "advanced-chart", { symbol: tvSymbole, interval: "60", timezone: "Europe/Paris", theme: "dark", style: "1",
      locale: "fr", autosize: true, allow_symbol_change: true, hide_side_toolbar: false, backgroundColor: "rgba(6, 12, 22, 1)" });
  }
  function monterTV() {
    if (tvMonte) return;
    tvMonte = true;
    widgetTV("m-tv-apercu-w", "market-overview", { colorTheme: "dark", dateRange: "1D", showChart: true, locale: "fr", isTransparent: true,
      width: "100%", height: "100%", showSymbolLogo: true, tabs: [
        { title: "Indices", symbols: [{ s: "FOREXCOM:SPXUSD", d: "S&P 500" }, { s: "FOREXCOM:NSXUSD", d: "Nasdaq 100" }, { s: "FOREXCOM:DJI", d: "Dow Jones" }, { s: "TVC:CAC40", d: "CAC 40" }, { s: "TVC:SX5E", d: "Euro Stoxx 50" }, { s: "TVC:VIX", d: "VIX" }] },
        { title: "Forex", symbols: [{ s: "FX:EURUSD", d: "EUR/USD" }, { s: "FX:GBPUSD", d: "GBP/USD" }, { s: "FX:USDJPY", d: "USD/JPY" }, { s: "FX:USDCHF", d: "USD/CHF" }, { s: "TVC:DXY", d: "Dollar" }] },
        { title: "Matières", symbols: [{ s: "OANDA:XAUUSD", d: "Or" }, { s: "OANDA:XAGUSD", d: "Argent" }, { s: "TVC:USOIL", d: "Pétrole WTI" }, { s: "TVC:UKOIL", d: "Brent" }, { s: "CAPITALCOM:COPPER", d: "Cuivre" }] },
        { title: "ETF", symbols: [{ s: "AMEX:SPY", d: "SPY" }, { s: "NASDAQ:QQQ", d: "QQQ" }, { s: "AMEX:GLD", d: "GLD" }, { s: "NASDAQ:TLT", d: "TLT" }, { s: "AMEX:EEM", d: "EEM" }] },
        { title: "Taux", symbols: [{ s: "TVC:US02Y", d: "US 2 ans" }, { s: "TVC:US10Y", d: "US 10 ans" }, { s: "TVC:DE10Y", d: "Allemagne 10 ans" }, { s: "TVC:FR10Y", d: "France 10 ans" }] }] });
    grapheTV();
    widgetTV("m-tv-agenda-w", "events", { colorTheme: "dark", isTransparent: true, width: "100%", height: "100%", locale: "fr",
      importanceFilter: "0,1", countryFilter: "us,eu,fr,de,gb,jp,cn" });
  }
  function rendreMarches() {
    monterTV();
    const m = D.macro || {}, liste = m.liste || [];
    el("m-macro-info").textContent = m.t ? "mis à jour à " + heure(m.t) : "";
    const v = (x) => `<span class="${x >= 0 ? "d-hausse" : "d-baisse"}">${(x >= 0 ? "+" : "") + (x * 100).toFixed(1)} %</span>`;
    el("m-macro-corps").innerHTML = liste.length ? Object.entries(GROUPES_MACRO).map(([g, nom]) => {
      const l = liste.filter((x) => x.groupe === g);
      return l.length ? `<div class="d-sous-titre">${nom}</div>` + l.map((x) => `<div class="m-ligne">
        <b>${esc(x.nom)}</b><span class="m-prix">${x.symbole === "^TNX" ? x.prix.toFixed(2) + " %" : prixTxt(x.prix).replace("$", "")}</span>
        <span>${v(x.j1)}</span><span>${v(x.j5)}</span><span>${v(x.j20)}</span>
        <span class="d-gris" title="écart à la moyenne des 50 derniers jours">${x.moy50 >= 0 ? "▲" : "▼"} moy. 50 j</span></div>`).join("") : "";
    }).join("") + '<div class="m-ligne m-legende"><span></span><span></span><span>1 jour</span><span>5 jours</span><span>20 jours</span><span></span></div>'
      : `<div class="d-vide">Premier relevé dans moins de 5 minutes…</div>`;
  }

  function reglages() {
    const r = D.reglages;
    document.querySelectorAll("#d-reglages [data-r]").forEach((i) => { if (document.activeElement !== i) i.value = r[i.dataset.r]; });
    document.querySelectorAll("#d-reglages [data-c]").forEach((i) => (i.checked = !!r[i.dataset.c]));
    if (document.activeElement !== el("d-actions")) el("d-actions").value = (r.actions || []).join(", ");
    if (document.activeElement !== el("d-etf")) el("d-etf").value = (r.etf || []).join(", ");
    if (document.activeElement !== el("d-futures")) el("d-futures").value = (r.futures || []).join(", ");
    if (document.activeElement !== el("d-capital")) el("d-capital").value = r.capital_depart;
    el("d-cout-info").textContent = `Aujourd'hui : ${D.appels.n} décision(s) sur ${r.appels_max_jour}, coût des IA ≈ ${dollars(D.appels.cout, 3)}.`;
  }

  function chargerBougies(sym) {
    const cache = bougiesCache[sym];
    if (cache && Date.now() - cache.t < 60000) return;
    bougiesCache[sym] = { t: Date.now(), donnees: cache?.donnees };
    fetch("/trading/desk/bougies/" + encodeURIComponent(sym)).then((r) => r.json()).then((d) => {
      if (Array.isArray(d)) { bougiesCache[sym].donnees = d; if (onglet === "analyse") dessinerPrix(el("a-prix")); }
    }).catch(() => {});
  }

  // ------------------------------------------------------------------ dessin -------------------------------
  function toile(cv) {
    const r = cv.getBoundingClientRect(), d = window.devicePixelRatio || 1;
    if (cv.width !== Math.round(r.width * d) || cv.height !== Math.round(r.height * d)) {
      cv.width = Math.round(r.width * d); cv.height = Math.round(r.height * d);
    }
    const ctx = cv.getContext("2d");
    ctx.setTransform(d, 0, 0, d, 0, 0);
    ctx.clearRect(0, 0, r.width, r.height);
    return { ctx, l: r.width, h: r.height };
  }

  function dessinerCourbe() {
    const { ctx, l, h } = toile(el("d-courbe").querySelector("canvas"));
    const pts = D.courbe;
    if (pts.length < 2) {
      ctx.fillStyle = COUL.gris; ctx.font = "12px Consolas"; ctx.fillText("La courbe se dessine minute après minute.", 14, h / 2);
      return;
    }
    const vs = pts.map((p) => p[1]), mn = Math.min(...vs, D.compte.depart), mx = Math.max(...vs, D.compte.depart), marge = (mx - mn) * 0.1 || 1;
    const X = (i) => 12 + i / (pts.length - 1) * (l - 70), Y = (v) => 10 + (1 - (v - mn + marge) / (mx - mn + 2 * marge)) * (h - 30);
    ctx.font = "10px Consolas"; ctx.fillStyle = COUL.gris; ctx.textAlign = "right";
    for (let k = 0; k <= 3; k++) {
      const v = mn - marge + (mx - mn + 2 * marge) * k / 3;
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(12, Y(v)); ctx.lineTo(l - 58, Y(v)); ctx.stroke();
      ctx.fillText(v >= 10000 ? (v / 1000).toFixed(1) + "k" : v.toFixed(0), l - 6, Y(v) + 3);
    }
    ctx.setLineDash([2, 5]); ctx.strokeStyle = "rgba(233, 251, 255, 0.35)";
    ctx.beginPath(); ctx.moveTo(12, Y(D.compte.depart)); ctx.lineTo(l - 58, Y(D.compte.depart)); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = "rgba(233, 251, 255, 0.45)"; ctx.textAlign = "left"; ctx.fillText("départ", 16, Y(D.compte.depart) - 4);
    let sommet = vs[0];
    ctx.fillStyle = "rgba(255, 92, 122, 0.18)";
    for (let i = 1; i < pts.length; i++) {
      sommet = Math.max(sommet, vs[i]);
      if (vs[i] < sommet) ctx.fillRect(X(i - 1), Y(sommet), X(i) - X(i - 1) + 0.5, Y(vs[i]) - Y(sommet));
    }
    const fin = vs[vs.length - 1] >= D.compte.depart ? COUL.long : COUL.short;
    ctx.strokeStyle = fin; ctx.lineWidth = 1.6; ctx.shadowColor = fin; ctx.shadowBlur = 8;
    ctx.beginPath(); vs.forEach((v, i) => (i ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v)))); ctx.stroke();
    ctx.shadowBlur = 0; ctx.lineWidth = 1;
    ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(X(pts.length - 1), Y(vs[vs.length - 1]), 3, 0, 7); ctx.fill();
    ctx.fillStyle = COUL.gris; ctx.textAlign = "left";
    ctx.fillText(jourHeure(pts[0][0]), 12, h - 6); ctx.textAlign = "right"; ctx.fillText(jourHeure(pts[pts.length - 1][0]), l - 58, h - 6);
  }

  function dessinerPrix(zone) {
    const sym = zone.dataset.sym, b = bougiesCache[sym]?.donnees;
    const { ctx, l, h } = toile(zone.querySelector("canvas"));
    if (!b || b.length < 5) { ctx.fillStyle = COUL.gris; ctx.font = "12px Consolas"; ctx.fillText("Chargement des bougies…", 14, h / 2); return; }
    const pos = D.positions.find((p) => p.symbole === sym), f = piece(sym), der = b[b.length - 1].c;
    let niveaux = null;                       // sans position : le stop et l'objectif que proposerait le moteur
    if (pos) niveaux = { tp: pos.tp, sl: pos.sl, entree: pos.entree, propose: false };
    else if (f.mc) niveaux = f.sens === "long" ? { tp: der * (1 + f.mc.tp), sl: der * (1 - f.mc.sl), propose: true }
                                              : { tp: der * (1 - f.mc.tp), sl: der * (1 + f.mc.sl), propose: true };
    const vol = b.map((x) => x.v), vmax = Math.max(...vol) || 1;
    let mn = Math.min(...b.map((x) => x.l)), mx = Math.max(...b.map((x) => x.h));
    if (niveaux) { mn = Math.min(mn, niveaux.sl, niveaux.tp); mx = Math.max(mx, niveaux.sl, niveaux.tp); }
    const bas = h - 34, droite = l - 76, pas = droite / b.length;
    const Y = (v) => 14 + (1 - (v - mn) / ((mx - mn) || 1)) * (bas - 20);
    ctx.font = "10px Consolas"; ctx.textAlign = "right";
    for (let k = 0; k <= 4; k++) {
      const v = mn + (mx - mn) * k / 4;
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(0, Y(v)); ctx.lineTo(droite, Y(v)); ctx.stroke();
      ctx.fillStyle = COUL.gris; ctx.fillText(prixTxt(v).replace("$", ""), l - 4, Y(v) + 3);
    }
    if (niveaux) {                                  // zones de gain et de perte
      ctx.fillStyle = "rgba(47, 227, 160, 0.06)";
      ctx.fillRect(0, Math.min(Y(niveaux.tp), Y(niveaux.entree ?? der)), droite, Math.abs(Y(niveaux.tp) - Y(niveaux.entree ?? der)));
      ctx.fillStyle = "rgba(255, 92, 122, 0.06)";
      ctx.fillRect(0, Math.min(Y(niveaux.sl), Y(niveaux.entree ?? der)), droite, Math.abs(Y(niveaux.sl) - Y(niveaux.entree ?? der)));
    }
    b.forEach((x, i) => {
      const cx = i * pas + pas / 2, haut = x.c >= x.o;
      ctx.fillStyle = ctx.strokeStyle = haut ? COUL.long : COUL.short;
      ctx.globalAlpha = 0.35; ctx.fillRect(cx - pas * 0.35, h - 4 - x.v / vmax * 24, pas * 0.7, x.v / vmax * 24); ctx.globalAlpha = 1;
      ctx.beginPath(); ctx.moveTo(cx, Y(x.h)); ctx.lineTo(cx, Y(x.l)); ctx.stroke();
      ctx.fillRect(cx - pas * 0.32, Math.min(Y(x.o), Y(x.c)), pas * 0.64, Math.max(1, Math.abs(Y(x.o) - Y(x.c))));
    });
    ctx.strokeStyle = "rgba(233, 251, 255, 0.7)"; ctx.lineWidth = 1.2; ctx.beginPath();
    b.forEach((x, i) => { if (i < 19) return; const m = b.slice(i - 19, i + 1).reduce((s, y) => s + y.c, 0) / 20;
      const cx = i * pas + pas / 2; i === 19 ? ctx.moveTo(cx, Y(m)) : ctx.lineTo(cx, Y(m)); });
    ctx.stroke(); ctx.lineWidth = 1;
    const etiquette = (v, texte, coul, plein) => {
      ctx.setLineDash([4, 4]); ctx.strokeStyle = coul; ctx.beginPath(); ctx.moveTo(0, Y(v)); ctx.lineTo(droite, Y(v)); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = plein ? coul : "rgba(4, 10, 18, 0.9)"; ctx.fillRect(droite + 2, Y(v) - 8, 72, 16);
      ctx.strokeRect(droite + 2, Y(v) - 8, 72, 16);
      ctx.fillStyle = plein ? "#04121c" : coul; ctx.textAlign = "center"; ctx.fillText(texte, droite + 38, Y(v) + 4);
    };
    if (niveaux) {
      if (niveaux.entree) etiquette(niveaux.entree, "ENTRÉE", "#e9fbff");
      etiquette(niveaux.tp, niveaux.propose ? "objectif ?" : "OBJECTIF", COUL.long);
      etiquette(niveaux.sl, niveaux.propose ? "stop ?" : pos.suiveur ? "STOP 🛡" : "STOP", COUL.short);
    }
    if (pos) {
      const g = gainPos(pos);
      ctx.font = "bold 11px Consolas"; ctx.fillStyle = g >= 0 ? COUL.long : COUL.short; ctx.textAlign = "left";
      ctx.fillText(`${sensTxt(pos).toUpperCase()}  ${signe(g)}`, 8, h - 40);
    }
    etiquette(der, prixTxt(der).replace("$", ""), der >= b[0].c ? COUL.long : COUL.short, true);
    ctx.textAlign = "left";
  }

  // ------------------------------------------------------------------ dessins animés ------------------------
  function animer(maintenant) {
    if (!document.hidden && D && onglet === "analyse") {
      const t = (maintenant - t0) / 1000;
      dessinerCoeur(t);
      dessinerMC(t);
    }
    setTimeout(() => requestAnimationFrame(animer), 33);       // ~30 images/s : reste léger
  }

  function activite(qui, cl) {
    const l = [...D.trace].reverse().find((x) => x.qui === qui && (!x.desk || x.desk === cl));
    const recent = l ? Math.max(0, 1 - (Date.now() / 1000 - l.t) / 90) : 0;
    return Math.min(1, ((D.desks || {})[cl]?.en_cours ? 0.6 : 0.15) + recent);
  }

  function dessinerCoeur(t) {
    const { ctx, l, h } = toile(el("d-coeur").querySelector("canvas"));
    const f = piece(sel), cy = h * 0.5, cl = f.classe || "crypto";
    const ax = l * 0.2, bx = l * 0.5, cx = l * 0.8, R = Math.min(h * 0.27, l * 0.14), cyO = cy - h * 0.04;
    const aF = activite("fable", cl), aO = activite("opus", cl);
    for (let i = 0; i < 70; i++) {
      const u = ((t * (0.12 + aF * 0.25) + i / 70) % 1);
      const versOpus = i % 2;
      const x0 = versOpus ? bx : ax, x1 = versOpus ? cx - R * 0.6 : bx;
      const x = x0 + (x1 - x0) * u, y = cy + Math.sin(u * Math.PI * 3 + i) * (1 - Math.abs(u - 0.5) * 2) * h * 0.06;
      ctx.fillStyle = versOpus ? `rgba(95, 216, 255, ${0.6 * (1 - u)})` : `rgba(255, 220, 120, ${0.7 * u})`;
      ctx.fillRect(x, y, 2, 2);
    }
    ctx.save(); ctx.translate(ax, cy);
    for (let k = 0; k < 26; k++) {
      const r = R * (0.55 + k * 0.03);
      ctx.strokeStyle = `rgba(255, ${150 + k * 3}, ${100 + k * 4}, ${0.08 + 0.32 * (1 - k / 26)})`;
      ctx.beginPath();
      for (let a = 0; a <= 6.3; a += 0.06) {
        const onde = Math.sin(a * (5 + k % 3) + t * (1.2 + aF * 2) + k * 0.4) * R * 0.05 * (0.4 + aF)
                   + Math.sin(a * 2 - t * 0.7) * R * 0.04;
        const x = Math.cos(a) * (r + onde) * 0.82, y = Math.sin(a) * (r + onde);
        a ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      ctx.closePath(); ctx.stroke();
    }
    for (let k = 0; k < 40; k++) {
      const a = -0.6 + k * 0.03, longueur = R * (0.15 + 0.35 * Math.abs(Math.sin(t * 3 + k * 0.7)) * (0.3 + aF));
      ctx.strokeStyle = `rgba(200, 255, 140, ${0.35 + 0.4 * aF})`;
      ctx.beginPath(); ctx.moveTo(Math.cos(a) * R * 1.35, Math.sin(a) * R * 1.35);
      ctx.lineTo(Math.cos(a) * (R * 1.35 + longueur), Math.sin(a) * (R * 1.35 + longueur)); ctx.stroke();
    }
    logo(ctx, 0, 0, R * 0.36, COUL.fable, t * 0.3 * (0.3 + aF));
    boite(ctx, -R * 0.55, -R * 1.18, `α ${f.alpha?.toFixed(2) ?? "—"}`, COUL.fable);
    boite(ctx, R * 0.55, -R * 1.18, `β ${f.beta?.toFixed(2) ?? "—"}`, COUL.fable);
    ctx.restore();

    const rc = Math.min(R * 0.55, h * 0.2);
    ctx.save(); ctx.translate(bx, cy);
    ctx.strokeStyle = "rgba(233, 251, 255, 0.5)"; ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.arc(0, 0, rc, 0, 7); ctx.stroke();
    ctx.strokeStyle = "rgba(233, 251, 255, 0.18)";
    ctx.beginPath(); ctx.ellipse(0, 0, rc, rc * 0.3, 0, 0, 7); ctx.stroke();
    ctx.beginPath(); ctx.ellipse(0, 0, rc * 0.3, rc, 0, 0, 7); ctx.stroke();
    const p = f.p_long ?? 0.5;
    const theta = (1 - p) * Math.PI, phi = t * 0.8;
    const vx = Math.sin(theta) * Math.cos(phi) * rc, vy = -Math.cos(theta) * rc + Math.sin(theta) * Math.sin(phi) * rc * 0.3;
    ctx.strokeStyle = "#fff"; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(vx, vy); ctx.stroke();
    ctx.fillStyle = "#fff"; ctx.shadowColor = "#fff"; ctx.shadowBlur = 12; ctx.beginPath(); ctx.arc(vx, vy, 4, 0, 7); ctx.fill(); ctx.shadowBlur = 0;
    ctx.lineWidth = 1;
    boite(ctx, 0, -rc - 16, "LONG", COUL.long, p >= 0.5);
    boite(ctx, 0, rc + 18, f.classe === "action" && !String(f.symbole).endsWith("=F") ? "ÉVITER" : "SHORT", COUL.short, p < 0.5);
    ctx.restore();

    ctx.save(); ctx.translate(cx, cyO);
    const rs = R * 0.62;
    for (let k = 0; k < 9; k++) {
      const a = t * (0.2 + aO * 0.6) + k * Math.PI / 9;
      ctx.strokeStyle = `rgba(95, 216, 255, ${0.12 + 0.18 * Math.abs(Math.cos(a))})`;
      ctx.beginPath(); ctx.ellipse(0, 0, Math.abs(Math.cos(a)) * rs, rs, 0, 0, 7); ctx.stroke();
    }
    for (let k = -3; k <= 3; k++) {
      ctx.strokeStyle = "rgba(95, 216, 255, 0.14)";
      ctx.beginPath(); ctx.ellipse(0, k * rs / 4, Math.sqrt(1 - (k / 4) ** 2) * rs, rs * 0.08, 0, 0, 7); ctx.stroke();
    }
    logo(ctx, 0, 0, R * 0.3, COUL.opus, -t * 0.25 * (0.3 + aO));
    const orbite = D.pieces.filter((x) => x.classe === cl);
    const n = Math.max(1, orbite.length), ro = R * 1.12;
    orbite.forEach((pc, i) => {
      const a0 = i / n * 6.283 - 1.57, a1 = a0 + 6.283 / n - 0.05;
      const sgn = (pc.p_long ?? 0.5) - 0.5;
      ctx.strokeStyle = sgn >= 0 ? `rgba(47, 227, 160, ${0.3 + Math.min(1, sgn * 4) * 0.7})` : `rgba(255, 92, 122, ${0.3 + Math.min(1, -sgn * 4) * 0.7})`;
      ctx.lineWidth = 4; ctx.beginPath(); ctx.arc(0, 0, ro, a0, a1); ctx.stroke();
    });
    ctx.lineWidth = 1;
    const gains = {};
    D.fills.forEach((x) => (gains[x.symbole] = (gains[x.symbole] || 0) + x.gain));
    orbite.forEach((pc, i) => {
      const a = i / n * 6.283 - 1.57 + t * 0.05, nom = libelle(pc);
      const x = Math.cos(a) * ro, y = Math.sin(a) * ro, choisi = pc.symbole === sel;
      const enPos = D.positions.some((q) => q.symbole === pc.symbole);
      ctx.fillStyle = "#04121c"; ctx.strokeStyle = couleur(pc); ctx.lineWidth = choisi || enPos ? 2.5 : 1.2;
      if (choisi) { ctx.shadowColor = couleur(pc); ctx.shadowBlur = 14; }
      ctx.beginPath(); ctx.arc(x, y, choisi ? 15 : 12, 0, 7); ctx.fill(); ctx.stroke(); ctx.shadowBlur = 0; ctx.lineWidth = 1;
      ctx.fillStyle = couleur(pc); ctx.font = "bold 8px Consolas"; ctx.textAlign = "center"; ctx.fillText(nom.slice(0, 4), x, y + 3);
      const g = gains[pc.symbole];
      if (g) {
        ctx.font = "9.5px Consolas"; ctx.fillStyle = g >= 0 ? COUL.long : COUL.short;
        ctx.fillText((g >= 0 ? "+" : "-") + "$" + Math.abs(g).toFixed(0), x * 1.28, y * 1.28 + 3);
      }
    });
    ctx.restore();
  }

  function logo(ctx, x, y, r, coul, rotation) {
    ctx.save(); ctx.translate(x, y);
    ctx.fillStyle = "rgba(4, 10, 18, 0.95)"; ctx.strokeStyle = coul; ctx.lineWidth = 2;
    ctx.shadowColor = coul; ctx.shadowBlur = 20;
    ctx.beginPath(); ctx.arc(0, 0, r, 0, 7); ctx.fill(); ctx.stroke(); ctx.shadowBlur = 0;
    ctx.rotate(rotation); ctx.fillStyle = coul;
    for (let i = 0; i < 12; i++) {
      ctx.save(); ctx.rotate(i * Math.PI / 6);
      const lg = r * (i % 2 ? 0.55 : 0.72);
      ctx.beginPath(); ctx.roundRect(-r * 0.07, -lg, r * 0.14, lg, r * 0.07); ctx.fill(); ctx.restore();
    }
    ctx.beginPath(); ctx.arc(0, 0, r * 0.16, 0, 7); ctx.fill();
    ctx.restore();
  }

  function boite(ctx, x, y, texte, coul, plein = false) {
    ctx.font = "11px Consolas";
    const lg = ctx.measureText(texte).width + 14;
    ctx.fillStyle = plein ? coul : "rgba(4, 10, 18, 0.9)"; ctx.strokeStyle = coul;
    ctx.fillRect(x - lg / 2, y - 9, lg, 18); ctx.strokeRect(x - lg / 2, y - 9, lg, 18);
    ctx.fillStyle = plein ? "#04121c" : coul; ctx.textAlign = "center"; ctx.fillText(texte, x, y + 4);
  }

  // Monte-Carlo : éventail des avenirs (10-90 % et 25-75 %), médiane, et à droite le décompte des issues
  function dessinerMC(t) {
    const { ctx, l, h } = toile(el("a-mc").querySelector("canvas"));
    const f = piece(sel), mc = f.mc;
    if (!mc || !mc.chemins?.length) { ctx.fillStyle = COUL.gris; ctx.font = "12px Consolas"; ctx.fillText("En attente de la première analyse…", 12, h / 2); return; }
    const haut = Math.log(1 + mc.tp), bas = Math.log(1 - mc.sl), marge = (haut - bas) * 0.1;
    const droite = l - 96;
    const Y = (v) => 8 + (1 - (v - bas + marge) / (haut - bas + 2 * marge)) * (h - 22);
    const n = Math.max(...mc.chemins.map((c) => c.c.length)), X = (i) => 10 + i / ((n - 1) || 1) * (droite - 20);
    const complet = mc.chemins.map((c) => Array.from({ length: n }, (_, i) => c.c[Math.min(i, c.c.length - 1)]));
    const quantile = (i, q) => { const s = complet.map((c) => c[i]).sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.floor(q * s.length))]; };
    const bande = (q1, q2, coul) => {
      ctx.fillStyle = coul; ctx.beginPath();
      for (let i = 0; i < n; i++) ctx.lineTo(X(i), Y(quantile(i, q2)));
      for (let i = n - 1; i >= 0; i--) ctx.lineTo(X(i), Y(quantile(i, q1)));
      ctx.closePath(); ctx.fill();
    };
    const visible = Math.min(1, (t % 10) / 6);
    mc.chemins.forEach((c) => {
      ctx.strokeStyle = c.g ? "rgba(47, 227, 160, 0.13)" : "rgba(255, 92, 122, 0.12)";
      ctx.beginPath();
      const k = Math.max(2, Math.ceil(c.c.length * visible));
      c.c.slice(0, k).forEach((v, i) => (i ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v))));
      ctx.stroke();
    });
    bande(0.1, 0.9, "rgba(95, 216, 255, 0.10)");
    bande(0.25, 0.75, "rgba(95, 216, 255, 0.18)");
    ctx.strokeStyle = "#e9fbff"; ctx.lineWidth = 1.6; ctx.beginPath();
    for (let i = 0; i < n; i++) i ? ctx.lineTo(X(i), Y(quantile(i, 0.5))) : ctx.moveTo(X(i), Y(quantile(i, 0.5)));
    ctx.stroke(); ctx.lineWidth = 1;
    const ligne = (v, texte, coul) => {
      ctx.setLineDash([3, 4]); ctx.strokeStyle = coul; ctx.beginPath(); ctx.moveTo(10, Y(v)); ctx.lineTo(droite - 10, Y(v)); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = coul; ctx.font = "10px Consolas"; ctx.textAlign = "left"; ctx.fillText(texte, 12, Y(v) - 3);
    };
    ligne(haut, `objectif +${pct(mc.tp, 1)}`, COUL.long); ligne(bas, `stop −${pct(mc.sl, 1)}`, COUL.short); ligne(0, "prix actuel", "rgba(233,251,255,0.5)");
    // décompte des issues
    const fins = complet.map((c) => c[n - 1]);
    const nTp = fins.filter((v) => v >= haut - 1e-6).length, nSl = fins.filter((v) => v <= bas + 1e-6).length;
    const nG = mc.chemins.filter((c, i) => c.g && fins[i] < haut - 1e-6).length, nP = fins.length - nTp - nSl - nG;
    const x0 = droite + 8, lg = 26, H = h - 30, tot = fins.length || 1;
    let y = 10;
    [[nTp, COUL.long, "objectif"], [nG, "rgba(47, 227, 160, 0.45)", "gain"], [nP, "rgba(255, 92, 122, 0.45)", "perte"], [nSl, COUL.short, "stop"]].forEach(([k, coul, nom]) => {
      const hh = k / tot * H;
      ctx.fillStyle = coul; ctx.fillRect(x0, y, lg, hh);
      if (hh > 11) { ctx.fillStyle = "#cfe9f6"; ctx.font = "10px Consolas"; ctx.textAlign = "left"; ctx.fillText(`${k} ${nom}`, x0 + lg + 4, y + hh / 2 + 3); }
      y += hh;
    });
  }

  // ------------------------------------------------------------------ démarrage ----------------------------
  function horloge() {
    const d = new Date();
    el("d-horloge").innerHTML = `${d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}<small>${d.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" })} · ${d.toISOString().slice(11, 16)} UTC</small>`;
  }

  construire();
  choisirOnglet(onglet);
  horloge();
  setInterval(horloge, 1000);
  charger();
  setInterval(() => { if (!document.hidden) charger(); }, 5000);
  window.addEventListener("resize", () => { if (!D) return; if (onglet === "bord") dessinerCourbe(); if (onglet === "analyse") dessinerPrix(el("a-prix")); });
  requestAnimationFrame(animer);
})();
