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
  let onglet = ["bord", "analyse", "histo", "conseil", "marches", "longterme"].includes(location.hash.slice(1)) ? location.hash.slice(1) : localStorage.getItem("desk-onglet") || "bord";
  let sel = localStorage.getItem("desk-sel") || null;   // l'actif étudié dans l'onglet Analyse
  const ouverts = new Set();                      // épisodes du fil dépliés
  const bougiesCache = {};
  const t0 = performance.now();

  const ETOILE = `<svg viewBox="-12 -12 24 24" fill="currentColor">${Array.from({ length: 12 }, (_, i) =>
    `<rect x="-1.1" y="-11" width="2.2" height="${i % 2 ? 8.5 : 10.5}" rx="1.1" transform="rotate(${i * 30})"/>`).join("")}<circle r="2.4"/></svg>`;

  // ------------------------------------------------------------------ aide au survol + message ---------------
  const AIDE = {
    simulation: ["Simulation", "Tout se passe avec de l'argent fictif, mais aux vrais prix du marché. Tu apprends et testes sans rien risquer."],
    desk_cout: ["Budget des IA", "Ce que les IA ont coûté aujourd'hui (Fable, Opus, la recherche web de Sonnet, le tri et les leçons de Haiku) sur le budget du jour. Le budget est étalé : à chaque heure, on ne peut avoir dépensé que la part écoulée de la journée (plus une heure d'avance), et une réserve est gardée pour le bilan du soir — le desk n'est donc plus aveugle l'après-midi. Avant d'appeler Fable (≈ 0,25 $), Haiku (≈ 0,01 $) regarde si un candidat vaut vraiment la peine. Les prévisions à plusieurs mois (une fois par semaine) sont comptées à part. Budget conseillé : 1 $ par jour — les mesures montrent que les IA ne battent pas les frais sur le court terme ; elles servent de recherche et de surveillance, pas de source de gain."],
    desk_peur: ["Peur & avidité", "Un indice de 0 à 100 publié chaque jour pour les cryptos (volatilité, volumes, réseaux sociais, part du bitcoin…). Sous 20 : peur extrême, souvent proche d'un creux ; au-dessus de 80 : euphorie, souvent proche d'un sommet. Il est lu à contre-courant, et sa fiabilité réelle est mesurée sur nos propres opérations."],
    desk_sources: ["Fiabilité des sources", "Chaque source complémentaire (foule = part des comptes qui parient à la hausse, lue à contre-courant ; acheteurs = achats au marché contre ventes sur 4 h ; intérêt = argent frais engagé dans les contrats sur 24 h ; peur = indice peur & avidité) donne un avis hausse / baisse / neutre au moment de chaque ouverture, réelle ou fantôme. À la clôture, on compte si les opérations allaient dans son sens ou contre lui, et lesquelles ont gagné. Après 20 opérations notées : « fiable » si les opérations dans son sens gagnent nettement plus souvent (15 points d'écart ou plus), « à ignorer » si ce n'est pas le cas. Sans attendre, chaque source est aussi testée chaque semaine sur l'historique récent (≈ 3 semaines pour les trois premières, 3 ans pour l'indice) : « fiable » seulement si, dans le sens de son avis, le gain moyen dépasse les frais de façon nette. Fable et Opus voient les deux verdicts avant chaque décision."],
    desk_risque_desks: ["Risque par desk", "Le gain seul ne suffit pas : un desk peut gagner par chance en prenant de gros risques. Pour chacun : le pire recul (la plus grosse baisse depuis un sommet, en $ et en part de l'argent qui lui est confié), le rapport gain / pire recul (au-dessus de 1, le gain dépasse la pire baisse traversée) et la régularité (ratio de Sharpe, calculé dès 7 jours : au-dessus de 1, c'est bon ; sous 0, ça perd). Le bilan du soir s'appuie sur ces chiffres pour répartir l'argent entre les desks."],
    desk_role: ["Rôle des IA", "Les mesures du 23 décembre ont montré qu'aucun signal crypto à court terme ne bat les frais : les seuls avantages mesurés sont ceux des desks sans IA (tendance, momentum). En mode « surcouche », Fable et Opus n'ouvrent plus leurs propres paris : ils surveillent les positions des desks sans IA et peuvent en ALLÉGER une (moitié ou totalité, 12 h à 5 jours) face à un risque précis et daté (annonce, résultats, nouvelle grave). Chaque allègement est noté à la fin : perte évitée ou gain manqué, frais compris. En « automatique », le passage en surcouche se fait si, après 60 jours (moins, ce serait juger sur du hasard), le desk IA a rapporté au moins 1 $ de moins pour 100 $ confiés que chacun des desks sans IA ; l'argent qui lui était réservé peut alors aller à ces desks (jusqu'à 90 %, par le bilan du soir)."],
    desk_rapport: ["Rapport de la semaine", "Fait automatiquement chaque lundi (sans IA, donc gratuit) : ce que chaque desk a gagné ou perdu sur 7 jours, rapporté à l'argent qui lui est confié (« pour 100 $ »), sa pire baisse, ses opérations, ce que les IA ont coûté (et combien d'appels à Fable le tri de Haiku a évités), les changements d'allocation décidés au bilan et le verdict des sources. C'est le bon rythme pour juger : un jour, c'est surtout du hasard."],
    desk_frein: ["Frein de sécurité", "Surveille le compte ENTIER, tous desks confondus. Si sa valeur recule de 10 % depuis son plus haut, toutes les mises des IA et la taille des desks sans IA sont divisées par deux (levée automatique quand le compte remonte). À −20 %, plus aucune ouverture ni rééquilibrage : rien ne repart sans ton accord (bouton « Reprendre », qui prend la valeur du moment comme nouveau point de départ). Les positions déjà ouvertes gardent leurs stops."],
    desk_references: ["Face aux placements simples", "Le vrai juge d'un système de trading : aurait-il mieux valu ne rien faire de compliqué ? On compare le compte à trois placements passifs : garder du bitcoin, un fonds S&P 500 (SPY), et un portefeuille 60 % actions / 40 % obligations d'État américaines (IEF). Mis à jour chaque heure. Sur quelques jours, l'écart ne veut rien dire ; sur plusieurs mois, si le compte ne bat pas ces références, sa complexité ne sert à rien."],
    desk_revue: ["Revue mensuelle des réglages", "Chaque soir, Fable et Opus PROPOSENT des changements de réglages, mais ils ne sont plus appliqués tout de suite : changer les règles chaque jour, c'est s'adapter au hasard de la veille et ne jamais pouvoir mesurer quoi que ce soit. Tous les 30 jours, la revue n'applique que les changements proposés au moins 3 fois dans le mois, toujours dans le même sens (à la valeur médiane, ±30 % au plus, 3 changements au plus). Les consignes écrites, elles, restent mises à jour chaque soir."],
    desk_courtier: ["Exécution réelle (comptes de test)", "Étape 2 avant l'argent réel : les positions du desk sont reproduites toutes les 2 minutes sur de vrais courtiers, mais sur des comptes de TEST (argent fictif fourni par le courtier) : Binance démo pour les cryptos, Alpaca paper pour les actions américaines. On mesure ce que la simulation ne voit pas : le prix vraiment obtenu (en « pb », points de base : 10 pb = 0,1 % ; positif = moins bien que prévu), les ordres refusés et les actifs indisponibles. Les actions de Paris et les contrats à terme restent simulés. Aucune adresse de courtier réel n'est acceptée par le programme."],
    desk_garde_fou: ["Garde-fous techniques", "Ils protègent contre une panne ou un emballement du PROGRAMME (pas contre le marché, c'est le rôle du frein). Aucune ouverture si : les données de marché manquent depuis 10 min ; un prix fait un bond absurde (plus de 25 % en 15 s) ; le prix d'une crypto date de plus de 3 min ; plus de 80 ordres ont été passés dans l'heure ; un ordre dépasserait la moitié du compte. Les fermetures et les stops, eux, jouent toujours. Le bandeau rouge « le desk ne tourne plus » apparaît si la boucle du desk est bloquée depuis 2 min ; « serveur injoignable » si la page ne reçoit plus rien. Une copie du compte est faite chaque jour sur le serveur (30 jours gardés) ; recuperer-sauvegardes-desk.ps1 les rapatrie sur ton PC."],
    desk_certitude: ["Talent ou chance ?", "Un résultat positif peut venir de la chance. Ce tableau calcule, à partir des gains et pertes de chaque jour, la probabilité que la moyenne soit vraiment positive (un test statistique classique), et combien de mois il faudrait encore, au même rythme, pour en être sûr à 95 %. Avec des gains réguliers, il faut souvent 6 à 18 mois. Tant que la probabilité est sous 80 %, aucune conclusion ferme : ni « ça marche », ni « ça ne marche pas »."],
    desk_vol: ["Agitation du compte", "La volatilité annuelle estimée du compte entier, en tenant compte du fait que les cryptos bougent ensemble (corrélations, 60 derniers jours). Au-delà de 20 %, les desks sans IA rétrécissent d'autant. Au test sur 2020-2026, une cible plus basse (12-15 %) faisait PERDRE de l'argent (on rétrécit juste avant les rebonds) : c'est donc un coupe-circuit pour les périodes extrêmes, pas un pilote permanent."],
    desk_reel: ["Prêt pour l'argent réel ?", "Les conditions à remplir TOUTES avant de mettre de l'argent réel, vérifiées automatiquement : assez de recul (90 jours), battre un placement simple (60/40), une perte maximale contenue, une probabilité d'avantage réel d'au moins 80 %, une exécution réelle mesurée sur les comptes de test, un frein jamais déclenché au niveau d'arrêt, et un test sur l'historique solide sur ses deux moitiés et qui reste probable à 95 % même en tenant compte du nombre de variantes essayées (plus on essaie de variantes sur les mêmes données, plus la meilleure est flatteuse par hasard). Même « PRÊT », on commence avec une petite somme que l'on peut perdre."],
    desk_regime: ["Régime de marché", "Chaque heure, le système lit l'état du marché avec des mesures objectives : le prix face à ses moyennes 50 et 200 jours, l'efficacité (le prix va-t-il droit ou fait-il des allers-retours ?), la volatilité et son rang sur l'année, la corrélation entre cryptos, la part des secteurs boursiers en hausse, le VIX (la peur mesurée par les options). Il en tire un régime — haussier calme, haussier agité, sans direction, baissier, crise — retenu seulement s'il dure (le plus fréquent des 5 derniers jours), et des signaux précoces (volatilité qui s'accélère, tout qui bouge ensemble, hausse portée par peu de secteurs, moyenne franchie, saut du VIX). Mesuré sur 2019-2026 : le régime annonce surtout le RISQUE des semaines suivantes (en Bourse, volatilité 12 % en régime calme contre 26 % en crise), presque pas la direction. Ce que ça change : le desk tendance réduit ses positions dans les allers-retours ; les mises des IA baissent en crise ; Fable, Opus et Haiku reçoivent le régime, les alertes et leurs propres résultats par régime pour adapter leurs décisions."],
    desk_efficacite: ["Allers-retours", "L'efficacité de Kaufman sur 30 jours : la distance parcourue par le prix divisée par le chemin total. 1 = ligne droite, proche de 0 = le prix revient sans cesse sur ses pas. Sous 0,3, le desk tendance réduit sa position en proportion (au moins 30 % de la taille gardée) : dans les allers-retours, suivre la tendance coûte surtout des frais. Au test 2020-2026 : Sharpe 1,68 → 1,82, pire recul −10,5 % → −6,7 %, frais divisés par deux."],
    desk_tresorerie: ["Trésorerie", "Une bonne partie du compte n'est pas investie (la part des IA attend des occasions, les desks sans IA n'utilisent que leur part). Chez un vrai courtier, cet argent est placé dans un fonds monétaire et rapporte le taux des bons du Trésor américains à 3 mois (≈ 4 %/an fin 2026). La simulation le compte désormais, au taux réel du jour. Au test 2020-2026 : +3,6 points par an. Seul l'argent vraiment libre rapporte (pas les marges engagées, pas l'argent des ventes à découvert)."],
    desk_euros: ["Le compte en euros", "Le desk compte en dollars, mais toi tu vis en euros. Ici : la valeur du compte convertie au cours du jour, ton gain en euros, et la part de ce gain (ou de cette perte) qui vient SEULEMENT de la variation du dollar face à l'euro depuis le départ. Si le dollar baisse de 10 %, un compte qui gagne 5 % en dollars perd de l'argent en euros. En réel, ce risque peut se couvrir ; ici, il est d'abord mesuré."],
    desk_ventes: ["Paris à la baisse du desk tendance", "Le desk tendance vend à découvert les cryptos en baisse. Pour un particulier en France, ces contrats (« perpétuels ») sont souvent interdits ou restreints selon la plateforme : si c'est le cas, décoche — le desk ne tiendra que les cryptos en hausse (au test 2020-2026, c'est aussi bon : Sharpe 1,79 contre 1,68, mais −7,7 % en 2022, année de baisse, contre +2,8 %)."],
    desk_momentum: ["Desk momentum (sans IA)", "Chaque mois environ, la MOITIÉ du desk détient à parts égales les 8 actions dont la hausse sur 12 mois, sans compter le dernier mois, est la plus forte, parmi 55 grandes valeurs américaines et européennes. Le dernier mois est exclu car les actions qui viennent de bondir ont tendance à reculer un peu. L'AUTRE MOITIÉ détient les 4 fonds indiciels (secteurs, pays, or, obligations…) les plus forts selon la même règle, seulement s'ils montent : les fonds n'ont pas le biais « grandes valeurs d'aujourd'hui » des actions (au test 2020-2026 : actions seules Sharpe 1,50 mais gonflé par ce biais, fonds 1,33, mélange 1,39). 8 plutôt que 5 pour moins dépendre d'une seule action (au test 2019-2026, top 5 : +32 % par an, Sharpe 0,98 ; top 10 : Sharpe 0,88), contre 0,67 pour le S&P 500 — mais avec des reculs jusqu'à −38 %. Biais restant : ce sont les grandes valeurs d'aujourd'hui. Sans IA donc sans coût ; un ordre attend l'ouverture de sa Bourse. Le bilan du soir peut ajuster cette part (±10 points au plus par soir)."],
    desk_desks: ["Deux desks, un compte", "Le desk CRYPTOS (24 h/24, hausse ou baisse, levier possible) et le desk BOURSE (actions et ETF en achat seul ; futures d'indices et de matières premières en achat ou en vente, sans levier) décident en parallèle, chacun avec son duo Fable + Opus, sur le même argent. Les actifs sont vérifiés en continu (gratuit) ; les IA ne sont appelées que pour une vraie occasion."],
    desk_positions: ["Positions ouvertes", "Toutes les positions des trois desks. La jauge va du stop (perte maximale prévue, à gauche) à l'objectif (à droite) ; le point = le prix actuel, le trait blanc = le prix d'entrée. Les positions du desk tendance sont regroupées : clique sur la ligne pour les voir."],
    desk_repartition: ["Où est l'argent", "La valeur du compte découpée : l'argent libre (cash), ce qui est engagé par chaque desk (mise + résultat en cours). Dessous : combien est parié à la hausse et à la baisse."],
    desk_risque: ["Risque aux stops", "Ce que le compte perdrait, depuis les prix actuels, si TOUS les stops des desks IA étaient touchés en même temps (le pire cas prévu). Le desk tendance n'a qu'un stop de catastrophe à 35 % : il n'est pas compté."],
    desk_exposition: ["Exposition", "Montant total parié à la hausse (▲) et à la baisse (▼), tous desks confondus. « Net » = hausse − baisse, en part du compte : un chiffre proche de 0 veut dire que les paris se compensent."],
    desk_graphe: ["Le graphique", "Choisis l'unité de temps (une bougie = 5 min, 15 min, 1 h, 4 h ou 1 jour) et les indicateurs. Molette = zoom, glisser = remonter dans le temps, double-clic = revenir au présent. Survole une bougie pour lire son ouverture, ses plus haut / plus bas, sa clôture et son volume. MM = moyenne mobile ; Bollinger = l'enveloppe des variations habituelles ; RSI > 70 = surachat, < 30 = survente ; MACD = l'élan (histogramme vert = l'élan monte)."],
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
    desk_face: ["Les IA face au desk tendance", "Le desk tendance (sans IA, sans coût) sert d'étalon : si Fable et Opus ne font pas mieux que lui, leurs décisions ne valent pas leur prix. Gains en dollars, frais et financement compris (les deux ensemble = le gain du compte). « Pour 100 $ confiés » corrige la différence de taille : le desk tendance ne gère qu'une part du compte. Dessous : les opérations crypto des IA dans le sens de la tendance des 30 jours, ou contre elle. Fable et Opus voient tout cela avant chaque décision et en tirent une conclusion chaque soir."],
    desk_actif: ["Positions et opérations sur cet actif", "Tout ce qui s'est passé sur cet actif, quel que soit le desk : positions en cours (résultat, financement, stop et objectif, raison de l'entrée, note d'Opus), opérations terminées, décisions des IA et ajustements du desk tendance. « Acheter moi-même » ouvre TA position, sans durée maximale ni stop automatique (seulement ceux que tu choisis). Les IA apprennent de tes opérations. 🔒 verrouillée = elles n'y touchent jamais ; 🔓 non verrouillée = Fable peut proposer de la fermer ou de la réduire, et seulement si Opus est d'accord. Tu peux changer le verrou à tout moment."],
    desk_prev: ["Prévisions à plusieurs mois", "Chaque semaine, Sonnet cherche sur le web ce qui peut compter dans les mois à venir (banques centrales, résultats, régulation…), puis Fable prévoit pour chaque actif la probabilité d'être plus haut dans 1, 3 et 6 mois (▲ vert = hausse probable, ▼ rouge = baisse ; plus la case est colorée, plus il est sûr de lui) et la variation médiane. ⚡ = la prévision à 1 mois va contre la tendance des 30 derniers jours (celle que suit le desk tendance). ↑↓ = changement depuis la semaine dernière. Clique sur une ligne pour voir le cône."],
    desk_cone: ["Le cône des possibles", "À gauche, le prix des derniers mois. À droite, ce que Fable prévoit : la ligne pointillée est la médiane (une chance sur deux de finir au-dessus), la zone colorée la fourchette 10 % – 90 % (8 chances sur 10 de finir dedans, si Fable est bien calibré). Plus le cône s'ouvre, plus l'avenir est incertain."],
    desk_palmares: ["Palmarès", "Chaque prévision est notée quand son échéance arrive. Score de Brier : 0 = parfait, 0,25 = pile ou face — plus bas = meilleur. On le compare à la règle sans IA « la tendance des 30 derniers jours continue ». Bon sens = la direction était juste. Fourchette tenue = le prix a fini dans la fourchette 10-90 % (visé : 80 %). Un horizon est « prouvé » après assez de prévisions échues ET s'il bat les deux références : alors seulement (en mode auto) les desks en tiennent compte."],
    desk_reeq: ["Fiches de rééquilibrage", "Chaque jour vers 1 h, le desk tendance remet chaque crypto dans le sens de sa tendance des 30 derniers jours, à une taille qui dépend de son agitation (plus elle s'agite, plus la position est petite : chacune pèse le même risque). Une position n'est retouchée que si la taille visée s'écarte de plus de 35 % : sinon on la garde, pour ne pas payer de frais pour rien. Clique sur une fiche pour le détail."],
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
          <button data-onglet="longterme">⑥ Long terme</button>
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
        <div id="b-desks"></div>
        <div id="b-gauche">
          ${bloc("b-positions", "Positions ouvertes", "desk_positions", '<div id="b-positions-corps"></div>')}
          ${bloc("d-courbe", "Courbe du capital", "", "<canvas></canvas>")}
          ${bloc("b-face", "Les IA face au desk tendance", "desk_face", '<div id="b-face-corps"></div><canvas></canvas><div id="b-face-legende"></div>')}
          ${bloc("b-fil", "Fil des décisions", "desk_fil", '<div id="b-fil-liste"></div>')}
        </div>
        <div id="b-droite">
          ${bloc("b-repartition", "Où est l'argent", "desk_repartition", '<div id="b-repartition-corps"></div>')}
          ${bloc("b-regime", "Régime de marché", "desk_regime", '<div id="b-regime-corps"></div>')}
          ${bloc("b-climat", "Climat du marché", "desk_macro", '<div id="b-climat-corps"></div>')}
          ${bloc("b-reel", "Prêt pour l'argent réel ?", "desk_reel", '<div id="b-reel-corps"></div>')}
          ${bloc("b-courtier", "Exécution réelle · comptes de test", "desk_courtier", '<div id="b-courtier-corps"></div>')}
          ${bloc("b-avenir", "À venir", "", '<div id="b-avenir-corps"></div>')}
        </div>
      </section>

      <section class="d-onglet" id="o-analyse">
        ${bloc("a-liste", "Tous les actifs", "desk_liste", '<div id="a-liste-corps"></div>')}
        <div id="a-droite">
          <div id="a-entete" class="d-bloc"></div>
          ${bloc("a-moi", "Positions et opérations sur cet actif", "desk_actif", '<div id="a-moi-corps"></div>')}
          <div id="d-coeur" class="d-bloc">
            <div class="d-entete-coeur" style="left:14px">◆ FABLE 5.2 · ANNEAU D'ONDES<br><small id="d-prix-fable"></small></div>
            <div class="d-entete-coeur" style="left:50%;transform:translateX(-50%);text-align:center" data-aide="desk_coeur">CŒUR « QUANTIQUE »<br><span id="d-psi" style="font-size:13px;color:#e9fbff"></span></div>
            <div class="d-entete-coeur" style="right:14px;text-align:right">OPUS 5.5 · ORBITE <span id="d-orbite-classe">DES CRYPTOS</span> ◆<br><small id="d-prix-opus"></small></div>
            <canvas></canvas>
            <div class="d-etiquette" id="d-et-fable"></div>
            <div class="d-etiquette" id="d-et-coeur"></div>
            <div class="d-etiquette" id="d-et-opus"></div>
          </div>
          ${bloc("a-prix", "Prix", "desk_graphe", '<div id="g-outils"></div><div id="g-ohlc"></div><canvas></canvas>', "d-prix")}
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
        ${bloc("c-revue", "Réglages proposés · revue tous les 30 jours", "desk_revue", '<div id="c-revue-corps"></div>')}
        ${bloc("c-rapport", "Rapport de la semaine · chaque lundi, sans IA", "desk_rapport", '<div id="c-rapport-corps"></div>')}
        <div id="c-bilans"></div>
      </section>

      <section class="d-onglet" id="o-longterme">
        <div id="l-tete" class="d-bloc"></div>
        ${bloc("l-grille", "Prévisions à 1, 3 et 6 mois · Fable", "desk_prev", '<div id="l-grille-corps"></div>')}
        ${bloc("l-detail", "Le cône des possibles", "desk_cone", '<canvas></canvas><div id="l-detail-corps"></div>')}
        ${bloc("l-palmares", "Palmarès · les prévisions notées à l'échéance", "desk_palmares", '<div id="l-palmares-corps"></div>')}
        ${bloc("l-reeq", "Desk tendance · fiches de rééquilibrage", "desk_reeq", '<div id="l-reeq-corps"></div>')}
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
          <label class="case"><input type="checkbox" data-c="momentum_active"> Desk momentum actions (sans IA)</label>
          <label>Part du compte pour le desk momentum<input type="number" data-r="momentum_part" min="0" max="0.5" step="0.05"></label>
          <label>Budget des IA par jour ($)<input type="number" data-r="budget_jour" min="0" max="50" step="0.5"></label>
          <label class="large" data-aide="desk_role">Rôle des IA<select id="d-role"><option value="auto">automatique : surcouche si, après 60 jours, elles font nettement moins bien que les desks sans IA</option><option value="trader">elles ouvrent leurs propres opérations</option><option value="surcouche">surcouche : elles protègent seulement les desks sans IA</option></select></label>
          <label class="case"><input type="checkbox" data-c="tri_haiku"> Haiku trie avant d'appeler Fable (économise)</label>
          <label class="case"><input type="checkbox" data-c="execution_test"> Reproduire sur les comptes de test (Binance démo, Alpaca paper)</label>
          <label class="case" data-aide="desk_tresorerie"><input type="checkbox" data-c="tresorerie"> L'argent qui dort rapporte le taux monétaire</label>
          <label class="case" data-aide="desk_ventes"><input type="checkbox" data-c="tendance_ventes"> Desk tendance : paris à la baisse permis</label>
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
    setTimeout(brancherGraphe, 0);

    el("d-onglets").onclick = (e) => { const b = e.target.closest("[data-onglet]"); if (b) choisirOnglet(b.dataset.onglet); };
    el("d-marche").onclick = async () => {
      if (!D) return;
      const actif = !D.reglages.actif;
      if (actif && !confirm("Démarrer les deux desks ? Fable 5.2 et Opus 5.5 décideront seuls (argent fictif). " +
        `Budget de ${D.reglages.budget_jour} $ par jour, étalé sur la journée (une décision de Fable ≈ 0,15 à 0,30 $, recherche web comprise ; le tri de Haiku ≈ 0,01 $).`)) return;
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
      else if (t.id === "d-role") corps = { role_ia: t.value };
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
    zone.addEventListener("change", async (e) => {
      const t = e.target.closest("[data-lt-r]");
      if (!t) return;
      await envoyer("/trading/desk/longterme/reglages", { [t.dataset.ltR]: t.type === "checkbox" ? t.checked : t.value });
      chargerLT(true);
    });
    zone.addEventListener("click", async (e) => {
      if (e.target.closest("#d-frein-reprendre")) {
        if (!confirm("Reprendre le trading après le frein de sécurité ? La valeur actuelle devient le nouveau point de référence.")) return;
        await envoyer("/trading/desk/frein/reprendre", {});
        aTemps = 0;
        return charger();
      }
      const f = e.target.closest("[data-fermer]");
      if (f) {
        e.stopPropagation();
        if (!confirm("Fermer cette position maintenant, au prix du marché ?")) return;
        await envoyer("/trading/desk/fermer/" + f.dataset.fermer, {});
        aTemps = 0;
        return charger();
      }
      if (e.target.closest("#a-acheter")) {
        const n = (id) => el(id).value === "" ? null : Number(el(id).value);
        const corps = { symbole: sel, montant: n("a-montant"), sens: el("a-sens").value, stop_pct: n("a-stop"),
                        objectif_pct: n("a-objectif"), note: el("a-note").value, verrou: el("a-verrou").checked };
        if (!corps.montant) return toast("Indique un montant.");
        if (!confirm(`${corps.sens === "short" ? "Vendre à découvert" : "Acheter"} ${dollars(corps.montant, 0)} de ${libelle(piece(sel))} au prix du marché ?\n`
          + `Stop : ${corps.stop_pct ? corps.stop_pct + " %" : "aucun"} · objectif : ${corps.objectif_pct ? corps.objectif_pct + " %" : "aucun"} · `
          + (corps.verrou ? "🔒 verrouillée (les IA n'y touchent pas)" : "🔓 non verrouillée (Fable pourra proposer de la fermer)"))) return;
        const r = await envoyer("/trading/desk/acheter", corps);
        if (!r || !r.ok) return toast(r ? r.message : "Échec de l'achat.");
        toast("C'est fait : position ouverte.");
        ["a-montant", "a-stop", "a-objectif", "a-note"].forEach((id) => (el(id).value = ""));
        aTemps = 0;
        return charger();
      }
      const mr = e.target.closest("[data-moi-regler]");
      if (mr) {
        const stop = prompt("Stop en % sous le prix ACTUEL (vide = aucun stop) :", "");
        if (stop === null) return;
        const obj = prompt("Objectif en % au-dessus du prix ACTUEL (vide = aucun objectif) :", "");
        if (obj === null) return;
        const r = await envoyer("/trading/desk/moi/" + mr.dataset.moiRegler, { stop_pct: stop.trim() === "" ? null : Number(stop.replace(",", ".")),
                                                                            objectif_pct: obj.trim() === "" ? null : Number(obj.replace(",", ".")) });
        toast(r && r.ok ? "Stop et objectif enregistrés." : (r && r.message) || "Échec.");
        aTemps = 0;
        return charger();
      }
      const mv = e.target.closest("[data-moi-verrou]");
      if (mv) {
        const v = mv.dataset.v === "1";
        if (!v && !confirm("Déverrouiller ? Fable pourra proposer de fermer ou réduire cette position (seulement avec l'accord d'Opus).")) return;
        await envoyer("/trading/desk/moi/" + mv.dataset.moiVerrou, { verrou: v });
        aTemps = 0;
        return charger();
      }
      const ep = e.target.closest("[data-episode]");
      if (ep) { const k = ep.dataset.episode; ouverts.has(k) ? ouverts.delete(k) : ouverts.add(k); return rendreFil(); }
      if (e.target.closest("#b-groupe-tendance")) { tendanceOuverte = !tendanceOuverte; return rendreBord(); }
      const ol = e.target.closest("[data-onglet-lien]");
      if (ol) return choisirOnglet(ol.dataset.ongletLien);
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
      if (e.target.closest("#c-rapport-faire")) {
        await envoyer("/trading/desk/conseil/rapport", {});
        toast("Rapport de la semaine mis à jour");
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
      const lt = e.target.closest("[data-lt]");
      if (lt) { ltSel = lt.dataset.lt; localStorage.setItem("desk-lt", ltSel); rendreGrille(); return rendreDetailLT(); }
      const rq = e.target.closest("[data-reeq]");
      if (rq) { const k = rq.dataset.reeq; reeqOuverts.has(k) ? reeqOuverts.delete(k) : reeqOuverts.add(k); return rendreReeq(); }
      if (e.target.closest("#l-prevoir")) {
        if (!confirm("Lancer une série de prévisions maintenant ? Sonnet cherche le contexte sur le web, puis Fable prévoit tous les actifs (≈ 1 à 2 $, 3 à 6 min).")) return;
        const r = await envoyer("/trading/desk/longterme/prevoir", {});
        toast(r && r.lance ? "Prévisions lancées (3 à 6 min)…" : "Des prévisions sont déjà en cours.");
        return setTimeout(() => chargerLT(true), 1500);
      }
      const s = e.target.closest("[data-sel]");
      if (s) { sel = s.dataset.sel; localStorage.setItem("desk-sel", sel); G.recul = 0; G.n = 120; choisirOnglet("analyse"); }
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

  let horsLigneDepuis = null;
  function horsLigne(oui) {
    let b = document.getElementById("d-hors-ligne");
    if (!oui) { horsLigneDepuis = null; if (b) b.remove(); return; }
    horsLigneDepuis = horsLigneDepuis || new Date();
    if (!b) { b = document.createElement("div"); b.id = "d-hors-ligne"; document.body.appendChild(b); }
    b.textContent = `⛔ Serveur injoignable depuis ${horsLigneDepuis.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })} : les chiffres affichés ne sont plus à jour.`;
  }

  async function charger() {
    try {
      const r = await fetch("/trading/desk");
      if (r.status === 401) { location.href = "/connexion"; return; }
      if (!r.ok) throw new Error("erreur " + r.status);
      D = await r.json();
      horsLigne(false);
    } catch (e) { horsLigne(true); return; }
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
    else if (onglet === "longterme") chargerLT();
    else rendreHisto();
    reglages();
  }

  const minuitLocal = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d.getTime() / 1000; };
  const prochainUTC = (h, m) => { const d = new Date(); d.setUTCHours(h, m, 0, 0); if (d < new Date()) d.setUTCDate(d.getUTCDate() + 1); return d.getTime() / 1000; };
  const dans = (t) => { const s = t - Date.now() / 1000; return s <= 60 ? "maintenant" : "dans " + duree(s); };
  const val = (x, dec = 0) => `<span class="${x >= 0 ? "d-hausse" : "d-baisse"}">${signe(x, dec)}</span>`;
  const risqueStop = (p) => Math.max(0, p.notionnel * (p.sens === "long" ? (p.prix || p.entree) - p.sl : p.sl - (p.prix || p.entree)) / (p.prix || p.entree));

  function etatCourt(d, r) {
    if (d.en_cours) return ["analyse", "Fable et Opus analysent…"];
    if (!r.actif) return ["pause", "en pause"];
    const t = d.balayage ? d.balayage.texte.split(" · ").slice(-1)[0] : "";
    const m = t.match(/dans (\d+) min/);
    if (/appel de Fable/.test(t)) return ["analyse", "Fable décide…"];
    if (/maximal de positions/.test(t)) return ["plein", "complet : plus de place"];
    if (/Bourses fermées/.test(t)) return ["pause", "marchés fermés"];
    if (/quota/.test(t)) return ["pause", "quota du jour atteint"];
    if (/surcouche : prochain/.test(t)) return ["veille", "🛡 surcouche : " + t.split(": ").slice(1).join(": ")];
    if (/rien à protéger|surcouche : rien/.test(t)) return ["veille", "🛡 surcouche : rien à protéger"];
    if (/surveillent/.test(t)) return ["analyse", "🛡 surcouche : surveillance en cours"];
    if (/aucune position du desk/.test(t)) return ["veille", "🛡 surcouche : rien à protéger"];
    if (/budget IA/.test(t)) return ["pause", "budget IA du moment atteint : reprend bientôt"];
    if (/crédit de l'API/.test(t)) return ["pause", "⚠ crédit de l'API Anthropic épuisé"];
    if (/capital libre/.test(t)) return ["plein", "part du compte des IA entièrement engagée"];
    if (/annonce économique/.test(t)) return ["pause", "annonce économique majeure : on n'ouvre rien autour"];
    if (/tri : on attend/.test(t)) return ["veille", "Haiku : rien qui vaille Fable"];
    if (/rien d'assez net/.test(t)) return ["veille", "aucun signal net : il surveille"];
    if (/nouvelle occasion/.test(t)) return ["veille", "occasion repérée · Fable " + (m ? "dans " + m[1] + " min" : "bientôt")];
    if (m) return ["veille", "il surveille · prochain avis de Fable ≤ " + m[1] + " min"];
    return ["veille", t || "premier passage…"];
  }

  function rendreBord() {
    const c = D.compte, r = D.reglages, perf = c.valeur - c.depart, P = D.positions;
    const ia = P.filter((p) => !p.tendance && !p.manuel && !p.momentum), td = P.filter((p) => p.tendance), mes = P.filter((p) => p.manuel);
    const mo = P.filter((p) => p.momentum), B = D.budget || { jour: 1, permis: 0 };
    const debutJour = minuitLocal(), pj = D.courbe.find((x) => x[0] >= debutJour) || D.courbe[0];
    const jour = pj ? c.valeur - pj[1] : 0;
    const hausse = P.filter((p) => p.sens === "long").reduce((a, p) => a + p.notionnel, 0);
    const baisse = P.filter((p) => p.sens !== "long").reduce((a, p) => a + p.notionnel, 0);
    const risque = ia.reduce((a, p) => a + risqueStop(p), 0);
    const realise = Object.values(c.par_classe).reduce((a, x) => a + (x.total || 0), 0);
    const F = D.frein || { niveau: 0 };
    const G = D.garde_fou || {};
    const bandeauGF = (G.battement > 120 ? `<div class="k-frein n2" data-aide="desk_garde_fou">⛔ <b>LE DESK NE TOURNE PLUS</b> depuis ${Math.round(G.battement / 60)} min : les prix et les stops ne sont plus suivis. Redémarre Néo sur le serveur.</div>` : "")
      + (G.motif ? `<div class="k-frein n1" data-aide="desk_garde_fou">⚠ <b>GARDE-FOU</b> : ${esc(G.motif)} — aucune ouverture pour l'instant (les stops jouent toujours).</div>` : "");
    el("b-kpi").innerHTML = bandeauGF + `${F.niveau ? `<div class="k-frein n${F.niveau}" data-aide="desk_frein">${F.niveau === 2
        ? `⛔ <b>FREIN DE SÉCURITÉ</b> : le compte a reculé de ${pct(F.recul || 0, 1)} depuis son sommet (${dollars(F.sommet, 0)}). Plus aucune ouverture ni rééquilibrage jusqu'à ton accord. <button class="d-bouton petit" id="d-frein-reprendre" type="button">Reprendre</button>`
        : `⚠ <b>FREIN DE SÉCURITÉ</b> : recul de ${pct(F.recul || 0, 1)} depuis le sommet (${dollars(F.sommet, 0)}) → toutes les mises sont divisées par deux.`}</div>` : ""}
      <div class="k grand"><small>VALEUR DU COMPTE</small><b class="${perf < 0 ? "d-baisse" : "d-hausse"}">${dollars(c.valeur)}</b>
        <span>${val(perf, 2)} (${(perf / c.depart * 100).toFixed(2)} %) depuis le départ (${dollars(c.depart, 0)})</span>
        ${D.euros ? `<span data-aide="desk_euros">≈ ${Math.round(D.euros.valeur).toLocaleString("fr-FR")} € · <span class="${D.euros.gain >= 0 ? "d-hausse" : "d-baisse"}">${D.euros.gain >= 0 ? "+" : "−"}${Math.abs(Math.round(D.euros.gain)).toLocaleString("fr-FR")} €</span> <small class="d-gris">dont dollar ${D.euros.effet_dollar >= 0 ? "+" : "−"}${Math.abs(Math.round(D.euros.effet_dollar)).toLocaleString("fr-FR")} €</small></span>` : ""}</div>
      <div class="k"><small>AUJOURD'HUI</small><b class="${jour >= 0 ? "d-hausse" : "d-baisse"}">${signe(jour)}</b><span>${(jour / (c.valeur - jour) * 100).toFixed(2)} % depuis minuit</span></div>
      <div class="k"><small>EN COURS</small><b class="${c.ouvert >= 0 ? "d-hausse" : "d-baisse"}">${signe(c.ouvert)}</b><span>${P.length} position${P.length > 1 ? "s" : ""} · cash ${pct(c.cash / c.valeur)}</span></div>
      <div class="k" data-aide="desk_exposition"><small>EXPOSITION</small><b><span class="d-hausse">▲${dollars(hausse, 0)}</span> <span class="d-baisse">▼${dollars(baisse, 0)}</span></b>
        <span>net ${((hausse - baisse) / c.valeur * 100).toFixed(0)} % du compte</span></div>
      <div class="k" data-aide="desk_risque"><small>RISQUE AUX STOPS</small><b class="${risque > 0 ? "d-baisse" : ""}">${risque > 0 ? "−" + dollars(risque, 0) : "aucun"}</b>
        <span>${pct(risque / c.valeur, 1)} du compte au pire</span></div>
      <div class="k"><small>OPÉRATIONS FINIES</small><b>${c.operations}</b><span>${c.gagnes} gagnée${c.gagnes > 1 ? "s" : ""} · ${c.perdus} perdue${c.perdus > 1 ? "s" : ""} · ${val(realise)}</span></div>
      <div class="k" data-aide="desk_cout"><small>IA AUJOURD'HUI</small><b class="${D.appels.cout >= B.permis ? "d-baisse" : ""}">${dollars(D.appels.cout, 2)} <span class="d-gris" style="font-size:12px">/ ${dollars(B.jour, 0)}</span></b>
        ${D.alerte_api ? `<span class="d-baisse">⚠ ${esc(D.alerte_api.texte)}</span>` : ""}
        <span>${D.appels.n} décision${D.appels.n > 1 ? "s" : ""} de Fable${D.appels.tri ? ` · Haiku en a évité ${D.appels.tri_non || 0}/${D.appels.tri}` : ""} · permis à cette heure ${dollars(B.permis, 2)}</span></div>`;

    // ---- les trois desks, même présentation
    const eps = episodes();
    const tuile = (cl, nom, sous, coul) => {
      const d = (D.desks || {})[cl] || {}, pos = ia.filter((p) => p.classe === cl), [code, etat] = etatCourt(d, r);
      const latent = pos.reduce((a, p) => a + gainPos(p), 0), res = c.par_classe[cl] || { total: 0, n: 0 };
      const auj = eps.filter((e) => e.desk === cl && !e.evenement && e.t >= debutJour).length;
      const cands = (D.classement?.liste || []).filter((x) => x.classe === cl && x.code !== "position" && x.code !== "ferme" && x.code !== "faible").slice(0, 4);
      const der = eps.find((e) => e.desk === cl && !e.evenement), rd = der ? resumeEpisode(der) : null;
      return `<div class="d-bloc b-desk ${cl}" style="--c:${coul}">
        <div class="b-desk-tete"><i class="b-pt ${code}"></i><b>${nom}</b><span class="d-gris">${sous}</span></div>
        <div class="b-desk-etat" title="${esc(d.balayage?.texte || "")}">${esc(etat)}${d.balayage ? ` <span class="d-gris">· ${heure(d.balayage.t)}</span>` : ""}</div>
        <div class="b-chiffres"><div><small>positions</small><b>${pos.length}/${r.positions_max}</b></div><div><small>en cours</small><b>${val(latent)}</b></div>
          <div><small>réalisé</small><b>${val(res.total)}</b></div><div><small>décisions auj.</small><b>${auj}</b></div></div>
        <div class="b-ligne"><small>À l'étude</small>${cands.map((x) => `<span class="b-cand ${x.code}" data-sel="${x.symbole}" title="${esc(x.statut)}">${esc(libelle(x))} <span class="${x.sens === "long" ? "d-hausse" : "d-baisse"}">${x.sens === "long" ? "▲" : "▼"}${pct(x.mc)}</span></span>`).join("") || '<span class="d-gris">rien de net pour l\'instant</span>'}</div>
        <div class="b-ligne"><small>Dernier tour</small>${rd ? `<span class="b-der ${rd.etat}">${heure(der.t)} · ${rd.titre.replace(/<[^>]+>/g, "")} → ${rd.resultat.replace(/<[^>]+>/g, "")}${rd.note != null ? ` · Opus ${rd.note.toFixed(2)}` : ""}</span>` : '<span class="d-gris">aucun aujourd\'hui</span>'}</div>
      </div>`;
    };
    const T = D.tendance || {}, resT = c.par_classe.tendance || { total: 0 };
    const latT = td.reduce((a, p) => a + gainPos(p), 0), engT = td.reduce((a, p) => a + p.notionnel, 0);
    const fortes = Object.entries(T.cibles || {}).sort((a, b) => Math.abs(b[1].tendance) - Math.abs(a[1].tendance)).slice(0, 4);
    const tuileTendance = `<div class="d-bloc b-desk tendance" style="--c:#ffd479" data-aide="desk_tendance">
        <div class="b-desk-tete"><i class="b-pt ${r.tendance_active ? "veille" : "pause"}"></i><b>DESK TENDANCE</b><span class="d-gris">sans IA · ${D.tendance_jours} jours · ${pct(r.tendance_part)} du compte</span></div>
        ${(D.manques || {}).tendance ? `<div class="b-desk-etat d-baisse" title="${esc("Argent engagé par : " + D.manques.tendance.qui)}">⚠ il manque ${dollars(D.manques.tendance.manque, 0)} d'argent libre pour atteindre sa taille</div>` : ""}
        <div class="b-desk-etat">${!r.tendance_active ? "arrêté" : T.t ? `rééquilibré à ${heure(T.t)} · prochain ${dans(prochainUTC(0, 5))}` : "premier rééquilibrage imminent"}</div>
        <div class="b-chiffres"><div><small>positions</small><b>${td.length} <span class="d-gris" style="font-size:11px">${td.filter((p) => p.sens === "long").length}▲ ${td.filter((p) => p.sens !== "long").length}▼</span></b></div>
          <div><small>en cours</small><b>${val(latT)}</b></div><div><small>réalisé</small><b>${val(resT.total)}</b></div><div><small>engagé</small><b>${dollars(engT, 0)}</b></div></div>
        ${Object.entries(T.cibles || {}).some(([, x]) => x.efficacite != null && x.efficacite < 0.3) ? `<div class="b-ligne" data-aide="desk_efficacite"><small>Allers-retours (taille réduite)</small>${Object.entries(T.cibles).filter(([, x]) => x.efficacite != null && x.efficacite < 0.3).map(([sym, x]) => `<span class="b-cand" data-sel="${sym}">${esc(court(sym))} <small class="d-gris">${x.efficacite.toFixed(2).replace(".", ",")}</small></span>`).join("")}</div>` : ""}
        <div class="b-ligne"><small>Plus fortes tendances</small>${fortes.map(([sym, x]) => `<span class="b-cand" data-sel="${sym}">${esc(court(sym))} <span class="${x.tendance >= 0 ? "d-hausse" : "d-baisse"}">${x.tendance >= 0 ? "▲" : "▼"}${Math.abs(x.tendance * 100).toFixed(0)} %</span></span>`).join("") || '<span class="d-gris">—</span>'}</div>
        <div class="b-ligne"><small>Règle</small><span class="d-gris">chaque crypto dans le sens de sa tendance sur ${D.tendance_jours} j, taille selon son agitation</span></div>
      </div>`;
    const M = D.momentum || {}, resM = c.par_classe.momentum || { total: 0 };
    const latM = mo.reduce((a, p) => a + gainPos(p), 0), engM = mo.reduce((a, p) => a + p.notionnel, 0);
    const prochainM = M.prochain || (M.t ? M.t + 28 * 86400 : 0);
    const tuileMomentum = `<div class="d-bloc b-desk momentum" style="--c:#8dffb4" data-aide="desk_momentum">
        <div class="b-desk-tete"><i class="b-pt ${r.momentum_active && r.momentum_part > 0 ? "veille" : "pause"}"></i><b>DESK MOMENTUM</b><span class="d-gris">sans IA · actions + fonds · ${pct(r.momentum_part || 0)} du compte</span></div>
        ${(D.manques || {}).momentum ? `<div class="b-desk-etat d-baisse" title="${esc("Argent engagé par : " + D.manques.momentum.qui)}">⚠ il manque ${dollars(D.manques.momentum.manque, 0)} d'argent libre pour atteindre sa taille</div>` : ""}
        <div class="b-desk-etat">${!(r.momentum_active && r.momentum_part > 0) ? "arrêté" : M.en_cours ? "rééquilibrage en cours…"
          : (M.en_attente || []).length ? `en attente d'ouverture de Bourse : ${M.en_attente.join(", ")}`
          : M.t ? `rééquilibré le ${new Date(M.t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })} · prochain ${dans(prochainM * 1000 - Date.now() > 0 ? prochainM : Date.now() / 1000)}` : "premier rééquilibrage à l'ouverture de la Bourse"}</div>
        <div class="b-chiffres"><div><small>positions</small><b>${new Set(mo.map((p) => p.symbole)).size}/${(M.garder || 3) + (M.fonds || []).length}</b></div><div><small>en cours</small><b>${val(latM)}</b></div>
          <div><small>réalisé</small><b>${val(resM.total)}</b></div><div><small>engagé</small><b>${dollars(engM, 0)}</b></div></div>
        <div class="b-ligne"><small>Classement 12 mois</small>${(M.classement || []).slice(0, (M.garder || 3) + 2).map(([sym, x], i) => `<span class="b-cand${i < (M.garder || 3) ? " position" : ""}" data-sel="${sym}">${i + 1}. ${esc(sym)} <span class="${x >= 0 ? "d-hausse" : "d-baisse"}">${x >= 0 ? "▲" : "▼"}${Math.abs(x * 100).toFixed(0)} %</span></span>`).join("") || '<span class="d-gris">—</span>'}</div>
        ${(M.classement_fonds || []).length ? `<div class="b-ligne"><small>Fonds 12 mois</small>${M.classement_fonds.slice(0, 6).map(([sym, x], i) => `<span class="b-cand${(M.fonds || []).includes(sym) ? " position" : ""}" data-sel="${sym}">${i + 1}. ${esc(sym)} <span class="${x >= 0 ? "d-hausse" : "d-baisse"}">${x >= 0 ? "▲" : "▼"}${Math.abs(x * 100).toFixed(0)} %</span></span>`).join("")}</div>` : ""}
        <div class="b-ligne"><small>Règle</small><span class="d-gris">moitié : les ${M.garder || 3} actions les plus fortes sur 12 mois (hors dernier mois) parmi ${(M.classement || []).length || 55} grandes valeurs ; moitié : les 4 fonds indiciels les plus forts, s'ils montent ; à parts égales ; en 4 tranches revues chacune toutes les 4 semaines (une par semaine)</span></div>
      </div>`;
    const RI = D.role_ia || { mode: "trader" }, sc = RI.mode === "surcouche";
    el("b-desks").innerHTML = tuile("crypto", "DESK CRYPTOS", sc ? "Fable + Opus · 🛡 surcouche du desk tendance" : "Fable + Opus · 24 h/24 · levier", "#ff9d6c")
      + tuile("action", "DESK BOURSE", sc ? "Fable + Opus · 🛡 surcouche du desk momentum" : "Fable + Opus · actions, ETF, futures", "#c3b1ff") + tuileTendance + tuileMomentum;

    rendrePositions([...mes, ...ia, ...mo], td);
    rendreRepartition(P, c);
    rendreClimat();
    rendreAvenir();
    el("d-courbe-info").innerHTML = `sommet ${dollars(c.sommet, 0)}` + (c.pire_recul < 0 ? ` · pire recul <span class="d-baisse">${signe(c.pire_recul, 0)}</span>` : "");
    rendreFil(eps);
    dessinerCourbe();
    rendreFace();
    rendreCourtier();
    rendreReel();
    rendreRegime();
  }

  const COUL_REGIME = { "haussier calme": "#4fe3a1", "haussier agité": "#ffd166", "sans direction": "#9fb3c8", "baissier": "#ff9f6b", "crise": "#ff5d73" };
  function rendreRegime() {
    const G = D.regime;
    if (!G || (!G.crypto && !G.action)) { el("b-regime-corps").innerHTML = '<span class="d-gris">première lecture dans l\'heure</span>'; return; }
    const pc = (x) => x == null ? "—" : `${Math.round(x * 100)} %`;
    const carte = (k, nom) => { const x = G[k]; if (!x) return "";
      const j = Math.max(0, Math.round((Date.now() / 1000 - (x.depuis || Date.now() / 1000)) / 86400));
      const mes = [x.efficacite != null ? `efficacité ${x.efficacite.toFixed(2).replace(".", ",")}` : "",
        x.vol20 ? `volatilité ${pc(x.vol20)} <small>(rang ${pc(x.rang_vol)})</small>` : "",
        x.correlation != null ? `corrélation ${x.correlation.toFixed(2).replace(".", ",")}` : "",
        x.participation != null ? `${k === "crypto" ? "cryptos" : "secteurs"} au-dessus de leur moyenne 200 j : ${pc(x.participation)}` : "",
        x.vix ? `VIX ${x.vix.toFixed(1).replace(".", ",")}` : ""].filter(Boolean).join(" · ");
      return `<div class="ct-carte"><span><small class="d-gris">${nom}</small> <b style="color:${COUL_REGIME[x.nom] || "#e9fbff"}">${esc(x.nom.toUpperCase())}</b> <small class="d-gris">depuis ${j} j</small></span>
        <span class="d-gris" style="font-size:11px">prix ${x.prix > x.m200 ? "au-dessus" : "sous"} sa moyenne 200 j, ${x.prix > x.m50 ? "au-dessus" : "sous"} sa moyenne 50 j · ${mes}</span>
        <span style="font-size:11px">→ ${esc((G.effets || {})[x.nom] || "")}</span>
        ${(x.alertes || []).map((a) => `<span class="d-baisse" style="font-size:11px">⚠ ${esc(a)}</span>`).join("")}</div>`; };
    const pr = Object.entries(G.par_regime || {});
    el("b-regime-corps").innerHTML = carte("crypto", "Cryptos (bitcoin)") + carte("action", "Bourse (S&amp;P 500)")
      + (pr.length ? `<div class="ct-liste"><small class="d-gris">Les IA selon le régime à l'ouverture :</small>${pr.map(([k, x]) => `<span>${esc(k)} : ${x.n} op., ${x.gagnes} gagnantes, <span class="${x.total >= 0 ? "d-hausse" : "d-baisse"}">${x.total >= 0 ? "+" : "−"}${Math.abs(x.total).toFixed(2).replace(".", ",")} $</span></span>`).join("")}</div>` : "")
      + ((G.historique || []).length ? `<div class="ct-liste"><small class="d-gris">Derniers changements :</small>${G.historique.slice(0, 4).map((h) => `<span>${new Date(h.t * 1000).toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit" })} ${h.classe === "crypto" ? "cryptos" : "Bourse"} : ${esc(h.de)} → <b>${esc(h.vers)}</b></span>`).join("")}</div>` : "");
  }

  function rendreReel() {
    const P = D.pret_reel;
    if (!P) return;
    const ok = P.criteres.filter((c) => c.ok).length;
    el("b-reel-info").innerHTML = P.pret ? '<b class="d-hausse">PRÊT</b>' : `<b class="d-baisse">PAS PRÊT</b> · ${ok}/${P.criteres.length}`;
    el("b-reel-corps").innerHTML = `<div class="ct-liste">${P.criteres.map((c) => `<span>${c.ok ? '<b class="d-hausse">✓</b>' : '<b class="d-baisse">✗</b>'} ${esc(c.nom)} <small class="d-gris">— ${esc(c.detail)}</small></span>`).join("")}</div>`;
  }

  function rendreCourtier() {
    const K = D.courtier;
    if (!K) return;
    const r = D.reglages;
    el("b-courtier-info").textContent = r.execution_test === false ? "en pause (réglages ⚙)" : K.configures.length ? "toutes les 2 min" : "";
    const carte = (k) => { const c = K.comptes[k];
      if (!c.configure) return `<div class="ct-carte"><b>${esc(c.nom)}</b><span class="d-gris">non branché : clés absentes du fichier .env du serveur</span></div>`;
      const ec = c.ecart_moyen_pb;
      return `<div class="ct-carte"><b>${esc(c.nom)}</b> <i class="d-pt ${c.ok ? "occasion" : ""}"></i>
        ${c.ok === false ? `<span class="d-baisse">${esc(c.erreur || "erreur")}</span>` : ""}
        ${c.valeur != null ? `<span>compte de test : <b>${dollars(c.valeur, 0)}</b>${c.latent != null ? ` · latent ${signe(c.latent)}` : ""}</span>` : ""}
        <span>${c.executions} ordre${c.executions > 1 ? "s" : ""} réel${c.executions > 1 ? "s" : ""} · écart prix obtenu / simulé :
          ${ec == null ? '<span class="d-gris">pas encore mesuré</span>' : `<b class="${ec > 5 ? "d-baisse" : "d-hausse"}">${ec >= 0 ? "+" : ""}${ec.toString().replace(".", ",")} pb</b> <small class="d-gris">(${c.ecart_mesures} mesures)</small>`}</span>
        ${(c.ecarts || []).length ? `<span class="d-baisse">⚠ ${c.ecarts.length} position(s) non reproduite(s) : ${c.ecarts.slice(0, 4).map((x) => `${esc(x.symbole)} (${esc(x.raison)})`).join(" · ")}</span>` : ""}
        ${c.t ? `<small class="d-gris">aligné ${new Date(c.t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })}</small>` : ""}</div>`; };
    el("b-courtier-corps").innerHTML = carte("binance") + carte("alpaca") +
      (K.dernieres.length ? `<div class="ct-liste">${K.dernieres.slice(0, 6).map((x) => `<span>${new Date(x.t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })} ${esc(x.symbole)} ${x.cote === "achat" ? "▲" : "▼"} ${x.prix ? dollars(x.prix, x.prix < 10 ? 4 : 2) : '<span class="d-gris">en attente</span>'}${x.ecart_pb != null ? ` <small class="${x.ecart_pb > 5 ? "d-baisse" : "d-gris"}">${x.ecart_pb >= 0 ? "+" : ""}${x.ecart_pb} pb</small>` : ""}</span>`).join("")}</div>` : "");
  }

  // ---- les IA face au desk tendance : chiffres, sens de la tendance, courbes
  const COUL_IA = "#5fd8ff";
  function certitudeTable() {
    const CE = D.certitude || {};
    const noms = [["compte", "Le compte"], ["ia", "Desks IA"], ["tendance", "Tendance"], ["momentum", "Momentum"]].filter(([k]) => CE[k]);
    const VC = D.vol_compte;
    const agit = VC ? `<div class="f-moi" data-aide="desk_vol"><small class="d-gris">Agitation du compte :</small> <b>${(VC.vol * 100).toFixed(0)} %/an</b> <span class="d-gris">(coupe-circuit à ${(VC.cible * 100).toFixed(0)} %${VC.facteur < 1 ? ` → desks sans IA ×${VC.facteur.toFixed(2)}` : " : pas de réduction"})</span></div>` : "";
    if (!noms.length) return agit;
    return `<div class="d-table f-table f-ref" data-aide="desk_certitude"><div class="d-th"><span>Talent ou chance ?</span><span>Jours</span><span>Rendement / an</span><span>Probabilité d'un vrai avantage</span><span>Pour en être sûr</span></div>
      ${noms.map(([k, nom]) => { const x = CE[k]; return `<div class="d-tr"><span>${nom}</span><span>${x.jours}</span><span class="${x.rendement_an >= 0 ? "d-hausse" : "d-baisse"}">${x.rendement_an >= 0 ? "+" : "−"}${Math.abs(x.rendement_an * 100).toFixed(1).replace(".", ",")} %</span>
        <span><b class="${x.proba >= 0.8 ? "d-hausse" : x.proba < 0.5 ? "d-baisse" : ""}">${Math.round(x.proba * 100)} %</b></span>
        <span>${x.proba >= 0.95 ? '<span class="d-hausse">c\'est établi</span>' : x.mois_restants != null ? `encore ~${x.mois_restants.toFixed(0)} mois` : '<span class="d-gris">aucun avantage visible</span>'}</span></div>`; }).join("")}</div>${agit}`;
  }

  function referencesTable() {
    const R = D.references;
    if (!R || !R.depuis) return "";
    const per = [["depuis", "Depuis le départ"], ["mois", "30 jours"], ["semaine", "7 jours"]].filter(([k]) => R[k]);
    const cell = (x) => `<span class="${x >= 0 ? "d-hausse" : "d-baisse"}">${x >= 0 ? "+" : ""}${(x * 100).toFixed(2)} %</span>`;
    return `<div class="d-table f-table f-ref" data-aide="desk_references"><div class="d-th"><span>Face aux placements simples</span><span>Le compte</span><span>Bitcoin</span><span>S&amp;P 500</span><span>60 / 40</span></div>
      ${per.map(([k, nom]) => { const x = R[k]; return `<div class="d-tr"><span>${nom}</span><span><b>${cell(x.compte)}</b></span>${["bitcoin", "sp500", "60_40"].map((r) => `<span>${cell(x[r])}</span>`).join("")}</div>`; }).join("")}</div>`;
  }

  function rendreFace() {
    const cp = D.comparaison;
    if (!cp) return;
    const fin = cp.periodes[cp.periodes.length - 1];
    const lignes = cp.periodes.filter((p, i) => i === cp.periodes.length - 1 || (p.ia != null && (p.ia !== fin.ia || p.tendance !== fin.tendance)));
    const tete = (x) => x.ia == null ? "" : Math.abs(x.ia - x.tendance) < 0.5 ? '<span class="d-gris">à égalité</span>'
      : x.ia > x.tendance ? `<span style="color:${COUL_IA}">IA devant de ${dollars(x.ia - x.tendance, 0)}</span>`
      : `<span style="color:${COUL.veille}">tendance devant de ${dollars(x.tendance - x.ia, 0)}</span>`;
    const pour100 = (g, c) => c > 0 ? `<small class="d-gris"> · ${(g / c * 100 >= 0 ? "+" : "")}${(g / c * 100).toFixed(2)} $ pour 100 $</small>` : "";
    const sens = (k, nom) => { const x = cp.sens[k];
      return `<div class="f-sens"><small>${nom}</small>${x.n ? `<b>${val(x.gain)}</b><span>${x.n} op. · ${x.gagnes} gagnée${x.gagnes > 1 ? "s" : ""} (${pct(x.gagnes / x.n)})</span>` : '<span class="d-gris">aucune opération</span>'}</div>`; };
    const nSens = cp.sens.avec.n + cp.sens.contre.n;
    el("b-face-info").innerHTML = cp.part ? `tendance : ${pct(cp.part)} du compte` : '<span class="d-gris">desk tendance arrêté</span>';
    el("b-face-corps").innerHTML = `
      <div class="d-table f-table"><div class="d-th"><span>Période</span><span>Desks IA</span><span>Desk tendance</span><span>Qui mène</span></div>
        ${lignes.map((p) => `<div class="d-tr"><span>${esc(p.nom)}</span>
          <span>${val(p.ia)}${p === fin ? pour100(p.ia, cp.confie.ia) : ""}</span>
          <span>${val(p.tendance)}${p === fin ? pour100(p.tendance, cp.confie.tendance) : ""}</span><span>${tete(p)}</span></div>`).join("")}</div>
      ${cp.risque ? `<div class="d-table f-table f-risque" data-aide="desk_risque_desks"><div class="d-th"><span>Risque</span><span>Pire recul</span><span>Gain / recul</span><span>Régularité (Sharpe)</span></div>
        ${[["ia", "Desks IA"], ["tendance", "Tendance"], ["momentum", "Momentum"], ["moi", "Toi"]].filter(([k]) => cp.risque[k] && (k === "ia" || cp.risque[k].recul || (cp.operations[k] || {}).n || D.positions.some((p) => (k === "moi" ? p.manuel : p[k]))))
          .map(([k, nom]) => { const x = cp.risque[k]; return `<div class="d-tr"><span>${nom}</span><span>${val(x.recul, 0)}${x.recul_pct != null ? ` <small class="d-gris">${(x.recul_pct * 100).toFixed(1)} % de sa part</small>` : ""}</span>
            <span>${x.gain_sur_recul != null ? `<b class="${x.gain_sur_recul >= 1 ? "d-hausse" : x.gain_sur_recul < 0 ? "d-baisse" : ""}">${x.gain_sur_recul.toFixed(2)}</b>` : '<span class="d-gris">—</span>'}</span>
            <span>${x.sharpe != null ? `<b class="${x.sharpe >= 1 ? "d-hausse" : x.sharpe < 0 ? "d-baisse" : ""}">${x.sharpe.toFixed(2)}</b> <small class="d-gris">${x.jours} j</small>` : `<span class="d-gris">dans ${Math.max(1, 7 - x.jours)} j</span>`}</span></div>`; }).join("")}</div>` : ""}
      ${certitudeTable()}
      ${referencesTable()}
      ${cp.part_momentum || cp.operations.momentum?.n ? `<div class="f-moi" style="color:#8dffb4">📈 Desk momentum actions (sans IA, ${pct(cp.part_momentum)} du compte) : <b>${val(fin.momentum || 0)}</b> depuis le début${cp.confie.momentum ? ` <small class="d-gris">· ${((fin.momentum || 0) / cp.confie.momentum * 100).toFixed(2)} $ pour 100 $</small>` : ""} · ${cp.operations.momentum?.n || 0} terminée(s)</div>` : ""}
      ${D.tresorerie && D.tresorerie.gain ? `<div class="f-moi" style="color:#9fd3ff" data-aide="desk_tresorerie">🏦 Trésorerie : <b>${val(D.tresorerie.gain, 2)}</b> d'intérêts sur l'argent qui dort${D.tresorerie.taux ? ` <small class="d-gris">(taux monétaire ${D.tresorerie.taux.toFixed(2).replace(".", ",")} %/an)</small>` : ""}</div>` : ""}
      ${cp.operations.moi?.n || D.positions.some((p) => p.manuel) ? `<div class="f-moi">🔒 Tes propres positions : <b>${val(fin.moi || 0)}</b> depuis le début · ${cp.operations.moi?.n || 0} terminée(s)</div>` : ""}
      <div class="f-bas"><div class="f-sens-titre" title="Opérations crypto des IA, selon la tendance des ${cp.jours} jours au moment d'ouvrir">Les IA et la tendance ${cp.jours} j</div>
        ${sens("avec", "dans le sens")}${sens("contre", "contre elle")}
        ${nSens && nSens < 10 ? `<span class="d-gris f-peu">${nSens} opération${nSens > 1 ? "s" : ""} : trop peu pour conclure</span>` : ""}</div>
      ${cp.conclusion ? `<div class="f-conclusion"><small>◆ Conclusion du bilan du ${new Date(cp.conclusion.t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}</small><p>${esc(cp.conclusion.texte)}</p></div>` : ""}`;
    dessinerFace();
  }

  function dessinerFace() {
    const { ctx, l, h } = toile(el("b-face").querySelector("canvas"));
    const cp = D.comparaison, fin = cp.periodes[cp.periodes.length - 1];
    const pts = [...(D.courbe_desks || []), [Date.now() / 1000, fin.ia, fin.tendance]];
    el("b-face-legende").innerHTML = `<span><i style="background:${COUL_IA}"></i>desks IA (Fable + Opus)</span><span><i style="background:${COUL.veille}"></i>desk tendance (sans IA)</span>`
      + (pts.length < 4 ? '<span class="d-gris">la courbe s\'enrichit d\'un point toutes les 10 min</span>' : "");
    const tmin = pts[0][0], tmax = pts[pts.length - 1][0];
    const vs = pts.flatMap((p) => [p[1], p[2]]), mn = Math.min(0, ...vs), mx = Math.max(0, ...vs), marge = (mx - mn) * 0.12 || 1;
    const X = (t) => 12 + (tmax > tmin ? (t - tmin) / (tmax - tmin) : 1) * (l - 82), Y = (v) => 8 + (1 - (v - mn + marge) / (mx - mn + 2 * marge)) * (h - 26);
    ctx.font = "10px Consolas"; ctx.fillStyle = COUL.gris; ctx.textAlign = "right";
    for (let k = 0; k <= 2; k++) {
      const v = mn - marge + (mx - mn + 2 * marge) * k / 2;
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(12, Y(v)); ctx.lineTo(l - 70, Y(v)); ctx.stroke();
      ctx.fillText((v >= 0 ? "+" : "−") + "$" + Math.abs(Math.round(v)).toLocaleString("en-US"), l - 4, Y(v) + 3);
    }
    ctx.setLineDash([2, 5]); ctx.strokeStyle = "rgba(233, 251, 255, 0.35)";
    ctx.beginPath(); ctx.moveTo(12, Y(0)); ctx.lineTo(l - 70, Y(0)); ctx.stroke(); ctx.setLineDash([]);
    for (const [i, coul] of [[2, COUL.veille], [1, COUL_IA]]) {
      ctx.strokeStyle = coul; ctx.lineWidth = 1.6; ctx.shadowColor = coul; ctx.shadowBlur = 6;
      ctx.beginPath(); pts.forEach((p, j) => (j ? ctx.lineTo(X(p[0]), Y(p[i])) : ctx.moveTo(X(p[0]), Y(p[i])))); ctx.stroke();
      ctx.shadowBlur = 0; ctx.lineWidth = 1;
      ctx.fillStyle = coul; ctx.beginPath(); ctx.arc(X(tmax), Y(pts[pts.length - 1][i]), 3, 0, 7); ctx.fill();
    }
    ctx.fillStyle = COUL.gris; ctx.textAlign = "left"; ctx.fillText(jourHeure(tmin), 12, h - 4);
    ctx.textAlign = "right"; ctx.fillText("maintenant", l - 70, h - 4);
  }

  let tendanceOuverte = false;
  // le momentum est tenu en 4 tranches : une seule ligne par action à l'écran
  function fusionMomentum(liste) {
    const out = [], par = {};
    liste.forEach((p) => {
      if (!p.momentum) { out.push(p); return; }
      const q = par[p.symbole];
      if (!q) { par[p.symbole] = { ...p, _u: p.notionnel / p.entree, _n: 1 }; out.push(par[p.symbole]); return; }
      q._u += p.notionnel / p.entree; q.notionnel += p.notionnel; q.marge += p.marge; q._n += 1;
      q.entree = q.notionnel / q._u; q.ouvert_le = Math.min(q.ouvert_le, p.ouvert_le);
    });
    return out;
  }

  function rendrePositions(ia, td) {
    ia = fusionMomentum(ia);
    const ligne = (p) => {
      const g = gainPos(p), px = p.prix || p.entree;
      const v = (x) => p.sens === "long" ? (x - p.sl) / ((p.tp - p.sl) || 1) : (p.sl - x) / ((p.sl - p.tp) || 1);
      const ici = Math.max(0, Math.min(1, v(px))), entree = Math.max(0, Math.min(1, v(p.entree)));
      const desk = p.tendance ? "tendance" : p.manuel ? "moi" : p.momentum ? "momentum" : p.classe;
      return `<div class="b-pos" data-sel="${p.symbole}" title="${esc(p.raison)}">
        <span><i style="color:${couleur(p)}">●</i> <b>${esc(libelle(p))}</b></span>
        <span class="d-tag ${desk}">${desk === "action" ? "bourse" : desk === "crypto" ? "crypto" : desk === "moi" ? (p.verrou ? "🔒 toi" : "🔓 toi") : desk === "momentum" ? "momentum" : "tendance"}</span>
        <span class="${p.sens === "long" ? "d-hausse" : "d-baisse"}">${sensTxt(p)}</span>
        <span>${dollars(p.notionnel, 0)}</span>
        <span class="d-gris">${prixTxt(p.entree)} → <span style="color:#e9fbff">${prixTxt(px)}</span></span>
        <span><b class="${g >= 0 ? "d-hausse" : "d-baisse"}">${signe(g)}</b> <small class="d-gris">${(g / p.marge * 100).toFixed(1)} %</small></span>
        ${p.tendance || p.momentum ? `<span class="d-gris">${esc((p.raison || "").split(p.momentum ? "→" : ",")[0])}</span>` : p.manuel ? `<span class="d-gris">stop ${p.stop_pct ? prixTxt(p.sl) : "aucun"} · objectif ${p.objectif_pct ? prixTxt(p.tp) : "aucun"}</span>` : `<span class="d-jauge" data-aide="desk_jauge"><span class="d-j-sl">${p.suiveur ? "🛡" : ""}${prixTxt(p.sl)}</span>
          <span class="d-j-barre"><i class="d-j-entree" style="left:${entree * 100}%"></i><i class="d-j-prix ${g >= 0 ? "haut" : "bas"}" style="left:${ici * 100}%"></i></span>
          <span class="d-j-tp">${prixTxt(p.tp)}</span></span>`}
        <span class="d-gris">${duree(Date.now() / 1000 - p.ouvert_le)}</span>
        <span>${p.tendance || p.momentum ? "" : `<button data-fermer="${p.id}" title="Fermer maintenant">✕</button>`}</span></div>`;
    };
    const latT = td.reduce((a, p) => a + gainPos(p), 0), engT = td.reduce((a, p) => a + p.notionnel, 0);
    el("b-positions-info").textContent = `${ia.length + td.length} ouvertes`;
    el("b-positions-corps").innerHTML = (ia.length + td.length ? `<div class="b-pos b-pos-tete"><span>Actif</span><span>Desk</span><span>Sens</span><span>Taille</span>
        <span>Entrée → prix</span><span>Résultat</span><span>Stop → objectif</span><span>Depuis</span><span></span></div>` : "")
      + (ia.map(ligne).join("") || `<div class="d-vide">Aucune position des desks IA : ils attendent une occasion avec une espérance positive.</div>`)
      + (td.length ? `<div class="b-pos b-groupe" id="b-groupe-tendance"><span><i style="color:#ffd479">●</i> <b>${td.length} cryptos</b></span><span class="d-tag tendance">tendance</span>
          <span><span class="d-hausse">${td.filter((p) => p.sens === "long").length}▲</span> <span class="d-baisse">${td.filter((p) => p.sens !== "long").length}▼</span></span>
          <span>${dollars(engT, 0)}</span><span class="d-gris">rééquilibré chaque jour</span><span><b class="${latT >= 0 ? "d-hausse" : "d-baisse"}">${signe(latT)}</b></span>
          <span class="d-gris">${tendanceOuverte ? "▴ replier" : "▾ voir les " + td.length}</span><span></span><span></span></div>`
          + (tendanceOuverte ? td.sort((a, b) => gainPos(a) - gainPos(b)).map(ligne).join("") : "") : "");
  }

  function rendreRepartition(P, c) {
    const part = (f) => P.filter(f).reduce((a, p) => a + p.marge + gainPos(p), 0);
    const morceaux = [["Cash libre", Math.max(0, c.cash), "#3d5a6c"], ["Desk cryptos", part((p) => !p.tendance && !p.manuel && !p.momentum && p.classe === "crypto"), "#ff9d6c"],
      ["Desk bourse", part((p) => !p.tendance && !p.manuel && !p.momentum && p.classe === "action"), "#c3b1ff"], ["Desk tendance", part((p) => p.tendance), "#ffd479"],
      ["Desk momentum", part((p) => p.momentum), "#8dffb4"], ["Mes positions", part((p) => p.manuel), "#7ee0ff"]];
    const tot = morceaux.reduce((a, m) => a + Math.max(0, m[1]), 0) || 1;
    const hausse = P.filter((p) => p.sens === "long").reduce((a, p) => a + p.notionnel, 0), baisse = P.filter((p) => p.sens !== "long").reduce((a, p) => a + p.notionnel, 0);
    const hb = hausse + baisse || 1;
    el("b-repartition-corps").innerHTML = `<div class="b-barre">${morceaux.map((m) => `<i style="width:${Math.max(0, m[1]) / tot * 100}%;background:${m[2]}" title="${m[0]}"></i>`).join("")}</div>
      ${morceaux.map((m) => `<div class="b-leg"><i style="background:${m[2]}"></i><span>${m[0]}</span><b>${dollars(m[1], 0)}</b><span class="d-gris">${pct(m[1] / tot)}</span></div>`).join("")}
      <div class="d-sous-titre">Paris à la hausse / à la baisse</div>
      <div class="b-barre"><i style="width:${hausse / hb * 100}%;background:var(--d-long)"></i><i style="width:${baisse / hb * 100}%;background:var(--d-short)"></i></div>
      <div class="b-leg2"><span class="d-hausse">▲ ${dollars(hausse, 0)}</span><span class="d-baisse">▼ ${dollars(baisse, 0)}</span></div>`;
  }

  function rendreClimat() {
    const m = D.macro || {}, L = m.liste || [];
    const pick = ["^GSPC", "^NDX", "^FCHI", "^VIX", "^TNX", "DX-Y.NYB", "GC=F", "CL=F"].map((s) => L.find((x) => x.symbole === s)).filter(Boolean);
    const vix = L.find((x) => x.symbole === "^VIX"), spx = L.find((x) => x.symbole === "^GSPC");
    const humeur = vix ? (vix.prix < 15 ? ["calme", "d-hausse"] : vix.prix < 20 ? ["normal", ""] : vix.prix < 30 ? ["nerveux", "d-baisse"] : ["panique", "d-baisse"]) : null;
    el("b-climat-info").innerHTML = m.t ? `<span class="b-lien" data-onglet-lien="marches">détails →</span>` : "";
    el("b-climat-corps").innerHTML = pick.length ? `${humeur ? `<div class="b-humeur">Marché <b class="${humeur[1]}">${humeur[0]}</b> (VIX ${vix.prix.toFixed(1)})${spx ? ` · S&P 500 ${spx.moy50 >= 0 ? '<span class="d-hausse">au-dessus</span>' : '<span class="d-baisse">en dessous</span>'} de sa moyenne 50 j` : ""}</div>` : ""}
      <div class="b-climat">${pick.map((x) => `<div><span>${esc(x.nom.replace(/ \((future|ETF|peur)\)/, ""))}</span><b>${x.symbole === "^TNX" ? x.prix.toFixed(2) + " %" : prixTxt(x.prix).replace("$", "")}</b>${val0(x.j1)}</div>`).join("")}</div>`
      : `<div class="d-vide">Premier relevé dans quelques minutes…</div>`;
    const S = D.sources || {}, pa = S.peur;
    const coulPeur = (v) => v <= 25 ? "d-baisse" : v >= 75 ? "d-hausse" : "";
    const VERD = { "fiable": "d-hausse", "à ignorer": "d-baisse", "faible": "", "à l'essai": "d-gris" };
    el("b-climat-corps").innerHTML += `
      ${pa ? `<div class="b-humeur" data-aide="desk_peur">Cryptos : peur & avidité <b class="${coulPeur(pa.valeur)}">${pa.valeur}/100</b> <span class="d-gris">(${esc(pa.texte)}, hier ${pa.veille})</span></div>` : ""}
      ${S.bloquant ? `<div class="b-humeur d-baisse">⏸ Annonce majeure : ${esc(S.bloquant.pays + " " + S.bloquant.titre)} à ${heure(S.bloquant.t)} — aucune ouverture autour</div>` : ""}
      ${(S.calendrier || []).length ? `<div class="d-sous-titre">Annonces économiques majeures</div>${S.calendrier.slice(0, 4).map((e) => `<div class="b-cal"><span class="d-gris">${new Date(e.t * 1000).toLocaleString("fr-FR", { weekday: "short", hour: "2-digit", minute: "2-digit" })}</span> <b>${esc(e.pays)}</b> ${esc(e.titre)}${e.prevu ? ` <span class="d-gris">prévu ${esc(e.prevu)}</span>` : ""}</div>`).join("")}` : ""}
      <div class="d-sous-titre" data-aide="desk_sources">Fiabilité des sources</div>
      <div class="b-cal d-gris"><span style="display:inline-block;width:78px"></span><span style="display:inline-block;width:150px">sur l'historique</span>sur nos opérations</div>
      ${Object.keys(S.noms || {}).map((k) => { const x = (S.notes || {})[k]; const n = x ? x.accord.n + x.contre.n : 0;
        const h = ((S.pretest || {}).resultats || {})[k];
        return `<div class="b-cal" title="${esc(S.noms[k])}"><b style="display:inline-block;width:78px">${esc(k)}</b><span style="display:inline-block;width:150px">${h ? `<span class="${VERD[h.verdict] ?? "d-gris"}">${h.verdict}</span>${h.gain_moyen != null ? ` <span class="d-gris">${h.gain_moyen >= 0 ? "+" : ""}${(h.gain_moyen * 100).toFixed(2)} %</span>` : ""}` : '<span class="d-gris">test à venir</span>'}</span><span class="${VERD[x ? x.verdict : "à l'essai"]}">${x ? x.verdict : "à l'essai"}</span>${x && x.ecart != null ? ` (${x.ecart >= 0 ? "+" : ""}${(x.ecart * 100).toFixed(0)} pts)` : ""} <span class="d-gris">· ${n}/${S.preuve}</span></div>`; }).join("")}`;
  }
  const val0 = (x) => `<span class="${x >= 0 ? "d-hausse" : "d-baisse"}">${x >= 0 ? "+" : ""}${(x * 100).toFixed(1)} %</span>`;

  function rendreAvenir() {
    const r = D.reglages, cs = D.conseil || {}, b = D.bourses, items = [];
    const bilanFait = cs.dernier && cs.dernier >= minuitLocal();
    items.push(["🧠", "Bilan du soir (Fable × Opus)", cs.en_cours ? "en cours…" : r.conseil_actif === false ? "désactivé" : (bilanFait ? `fait à ${heure(cs.dernier)} · prochain ` : "") + dans(prochainUTC(21, 30)), "conseil"]);
    if (r.tendance_active) items.push(["↻", "Rééquilibrage du desk tendance", dans(prochainUTC(0, 5)), null]);
    const M = D.momentum || {};
    if (r.momentum_active && r.momentum_part > 0) items.push(["📈", "Rééquilibrage du desk momentum", (M.en_attente || []).length
      ? "en attente : " + M.en_attente.join(", ") : M.t ? "le " + new Date((M.t + 28 * 86400) * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long" }) : "à la prochaine ouverture de la Bourse", null]);
    items.push(["🏛", "Bourse de New York", (b.newyork[0] ? "ouverte" : "fermée") + " — " + b.newyork[1], null]);
    items.push(["🏛", "Bourse de Paris", (b.paris[0] ? "ouverte" : "fermée") + " — " + b.paris[1], null]);
    const macro = (D.veille || {})._macro;
    if (macro && macro.texte) items.push(["📅", "Calendrier économique", macro.texte.length > 170 ? macro.texte.slice(0, 170) + "…" : macro.texte, "marches"]);
    if ((cs.consignes || []).length) items.push(["📌", `${cs.consignes.length} consigne(s) du conseil en vigueur`, cs.consignes[0].slice(0, 110) + (cs.consignes[0].length > 110 ? "…" : ""), "conseil"]);
    el("b-avenir-corps").innerHTML = items.map(([i, t, d, lien]) => `<div class="b-avenir"${lien ? ` data-onglet-lien="${lien}"` : ""}><span>${i}</span><div><b>${esc(t)}</b><p>${esc(d)}</p></div></div>`).join("");
  }

  function rendreFil(eps) {
    eps = eps || episodes();
    el("b-fil-info").textContent = eps.length ? `${eps.filter((e) => !e.evenement).length} tours récents` : "";
    el("b-fil-liste").innerHTML = eps.slice(0, 25).map((e) => carteEpisode(e)).join("")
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
    el("a-prix-info").textContent = pos && !pos.tendance ? "entrée, stop et objectif de la position" : pos ? "position du desk tendance (pas de stop serré)" : mc ? "stop et objectif que proposerait le moteur" : "";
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
    rendreActif();
  }

  // ---- tout ce qui concerne l'actif choisi : positions de tous les desks, historique, achat à la main
  let A = null, aSym = null, aTemps = 0, formSym = null;
  const FAM = { ia: "IA", tendance: "tendance", moi: "toi", momentum: "momentum" };
  const famTag = (p) => p.famille === "moi" ? `<span class="d-tag moi">${p.verrou ? "🔒" : "🔓"} toi</span>`
    : p.famille === "tendance" ? '<span class="d-tag tendance">tendance</span>' : p.famille === "momentum" ? '<span class="d-tag momentum">momentum</span>' : `<span class="d-tag ${p.classe}">IA · ${p.classe === "action" ? "bourse" : "crypto"}</span>`;
  const niveau = (v, entree, sens) => { if (!v || v >= entree * 50 || v <= 0) return "aucun";
    return `${prixTxt(v)} <small class="d-gris">(${pcTxt((v / entree - 1) * 100 * 1, 1)})</small>`; };

  async function rendreActif(force = false) {
    if (!sel) return;
    if (force || aSym !== sel || Date.now() - aTemps > 10000) {
      const sym = sel;
      aTemps = Date.now();
      try {
        const r = await fetch("/trading/desk/actif/" + encodeURIComponent(sym));
        if (r.ok && sel === sym) { A = await r.json(); aSym = sym; }
      } catch (e) { return; }
    }
    if (!A || A.symbole !== sel) return;
    const f = piece(sel), nom = libelle(f);
    if (formSym !== sel) {                         // le formulaire n'est refait qu'au changement d'actif (sinon la saisie serait effacée)
      formSym = sel;
      el("a-moi-corps").innerHTML = `<div id="a-achat"></div><div id="a-moi-liste"></div>`;
      el("a-achat").innerHTML = `
        <details class="a-achat"><summary>🛒 Acheter moi-même · ${esc(nom)}</summary>
          <div class="a-achat-grille">
            <label>Montant ($)<input type="number" id="a-montant" min="10" step="10" placeholder="ex. 500"></label>
            <label>Sens<select id="a-sens"><option value="long">achat (je parie sur la hausse)</option>${A.vente_possible ? '<option value="short">vente à découvert (sur la baisse)</option>' : ""}</select></label>
            <label>Stop (%) <small>facultatif</small><input type="number" id="a-stop" min="0.5" max="90" step="0.5" placeholder="aucun"></label>
            <label>Objectif (%) <small>facultatif</small><input type="number" id="a-objectif" min="0.5" max="1000" step="1" placeholder="aucun"></label>
            <label class="large">Pourquoi ? <small>(les IA le liront et en tireront des leçons)</small><input type="text" id="a-note" maxlength="300" placeholder="ex. bear market, placement long terme"></label>
            <label class="case large"><input type="checkbox" id="a-verrou" checked> 🔒 Verrouiller : les IA n'y touchent jamais (sinon Fable peut proposer de la fermer, avec l'accord d'Opus)</label>
          </div>
          <div class="a-achat-bas"><span class="d-gris" id="a-achat-info"></span><button class="d-bouton" id="a-acheter" type="button">Valider l'achat</button></div>
        </details>`;
    }
    el("a-achat-info").textContent = `argent libre ${dollars(A.cash, 0)} · frais ${(A.frais * 100).toFixed(2)} % · levier 1` + (A.ouvert ? "" : " · Bourse fermée : achat à l'ouverture");
    el("a-moi-info").textContent = A.positions.length ? `${A.positions.length} en cours` : "";

    const pf = A.par_famille, resume = Object.entries(pf).map(([k, x]) => `<span class="c-puce">${FAM[k]} : ${x.n} op. · ${x.gagnes} gagnée${x.gagnes > 1 ? "s" : ""} · <span class="${x.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(x.gain, 0)}</span></span>`).join("");
    const pos = A.positions.map((p) => { const px = p.prix || p.entree, rp = p.resultat;
      return `<div class="a-pos ${p.famille}">
        <div class="a-pos-tete">${famTag(p)}<b>${sensTxt(p)}</b><span>${dollars(p.notionnel, 0)}</span>
          <span>${prixTxt(p.entree)} → ${prixTxt(px)}</span><b class="${rp >= 0 ? "d-hausse" : "d-baisse"}">${signe(rp)} <small>(${pcTxt(rp / p.notionnel * 100, 1)})</small></b>
          <span class="d-gris">depuis ${duree(Date.now() / 1000 - p.ouvert_le)}</span>
          <span class="a-pos-boutons">${p.famille === "moi" ? `<button data-moi-regler="${p.id}" title="Changer stop / objectif">⚙</button>
            <button data-moi-verrou="${p.id}" data-v="${p.verrou ? 0 : 1}" title="${p.verrou ? "Déverrouiller : Fable pourra proposer de la fermer" : "Verrouiller : les IA n'y toucheront plus"}">${p.verrou ? "🔓" : "🔒"}</button>` : ""}
            ${p.famille !== "tendance" && p.famille !== "momentum" ? `<button data-fermer="${p.id}" title="Fermer maintenant">✕</button>` : ""}</span></div>
        <div class="a-pos-detail"><span>stop <b>${niveau(p.sl, p.entree)}</b></span><span>objectif <b>${niveau(p.tp, p.entree)}</b></span>
          ${p.financement ? `<span>financement <b>${signe(-p.financement)}</b></span>` : ""}
          ${p.verif != null ? `<span>note d'Opus <b>${p.verif.toFixed(2)}</b></span>` : ""}${p.proba_gain != null ? `<span>proba de Fable <b>${pct(p.proba_gain)}</b></span>` : ""}
          ${p.tendance_fond != null ? `<span>tendance 30 j à l'entrée <b class="${p.tendance_fond >= 0 ? "d-hausse" : "d-baisse"}">${pcTxt(Math.expm1(p.tendance_fond) * 100)}</b></span>` : ""}</div>
        ${p.raison ? `<p class="a-raison">${esc(p.raison)}</p>` : ""}</div>`; }).join("");
    const fills = A.fills.map((y) => `<div class="a-fill"><div class="a-fill-l">${famTag(y)}<span>${sensTxt(y)} · ${dollars(y.notionnel, 0)}</span>
        <span class="d-gris">${jourHeure(y.ouvert_le)} → ${jourHeure(y.ferme_le)} (${duree(y.ferme_le - y.ouvert_le)})</span>
        <span>${prixTxt(y.entree)} → ${prixTxt(y.sortie)}</span><span>${esc(motifTxt(y))}</span>
        <b class="${y.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(y.gain)}</b></div>
      ${y.raison ? `<p class="a-raison">${esc(y.raison)}${y.financement ? ` · financement ${signe(-y.financement)}` : ""}</p>` : ""}</div>`).join("");
    const ISSUE = { ordre: "ordre passé", attendre: "attente", refus: "refusé", "mise trop petite": "mise trop petite", fermeture: "a fermé ta position" };
    const journal = A.journal.map((j) => `<div class="d-mini-ligne"><span class="d-gris">${jourHeure(j.t)}</span>
      <span>${esc(ISSUE[j.issue] || j.issue)}${j.sens ? " · " + esc(j.sens) : ""}${j.opus != null ? ` · Opus ${Number(j.opus).toFixed(2)}` : ""} — ${esc((j.raison || "").slice(0, 200))}</span></div>`).join("");
    const reeq = A.reequilibrages.slice(0, 8).map((x) => `<div class="d-mini-ligne"><span class="d-gris">${jourHeure(x.t)}</span>
      <span>tendance ${pcTxt(Math.expm1(x.tendance) * 100)} · ${esc(x.action)} · ${dollars(Math.abs(x.avant), 0)} → ${dollars(Math.abs(x.apres), 0)} ${x.apres > 0 ? "▲" : x.apres < 0 ? "▼" : ""}</span>
      <b>${x.gain != null ? signe(x.gain) : ""}</b></div>`).join("");
    el("a-moi-liste").innerHTML = (resume ? `<div class="a-resume">${resume}</div>` : "")
      + `<div class="d-sous-titre">En cours</div>` + (pos || `<div class="d-vide">Aucune position sur ${esc(nom)}.</div>`)
      + `<div class="d-sous-titre">Opérations terminées (${A.fills.length})</div>` + (fills || `<div class="d-vide">Aucune pour l'instant.</div>`)
      + (journal ? `<div class="d-sous-titre">Décisions des IA sur ${esc(nom)}</div><div class="d-liste">${journal}</div>` : "")
      + (reeq ? `<div class="d-sous-titre">Desk tendance sur ${esc(nom)}</div><div class="d-liste">${reeq}</div>` : "");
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

  function rendreRevue() {
    const V = typeof D !== "undefined" && D && D.revue;
    if (!V) { el("c-revue-corps").innerHTML = ""; return; }
    const proch = new Date(((V.derniere || Date.now() / 1000) + V.jours * 86400) * 1000);
    el("c-revue-info").textContent = `prochaine le ${proch.toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}`;
    const par = {};
    V.en_attente.forEach((p) => (par[p.parametre] = par[p.parametre] || []).push(p));
    const der = V.dernieres[0];
    el("c-revue-corps").innerHTML = `
      ${Object.keys(par).length ? `<div class="r-bas">${Object.entries(par).map(([k, l]) => `<div><small>${esc(k)}</small>${l.map((p) => `${p.avant} → <b>${p.apres}</b>`).join(" · ")}
        <span class="d-gris"> — ${l.length}/${V.min} proposition${l.length > 1 ? "s" : ""}${new Set(l.map((p) => p.apres > p.avant)).size > 1 ? ", sens contraires" : ""}</span></div>`).join("")}</div>`
        : '<div class="d-vide">Aucune proposition de réglage en attente ce mois-ci.</div>'}
      ${der ? `<div class="r-bas"><div><small>Dernière revue (${new Date(der.t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })})</small>${der.changements.filter((c) => c.statut === "appliqué").map((c) => `${esc(c.parametre)} ${c.avant} → ${c.apres}`).join(", ") || "aucun changement"}${der.ecartes.length ? ` <span class="d-gris">· écartés : ${esc(der.ecartes.join(", "))}</span>` : ""}</div></div>` : ""}`;
  }

  function rendreRapport() {
    const R = (C.rapports || [])[0];
    el("c-rapport-info").innerHTML = `${R ? `du ${new Date(R.debut * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })} au ${new Date(R.t * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })} · ` : ""}<button class="d-bouton petit" id="c-rapport-faire" type="button">↻ Faire le rapport maintenant</button> <a class="d-bouton petit" href="/trading/desk/export/fiscal?annee=${new Date().getFullYear()}" download title="Toutes les opérations closes de l'année, au format tableur, classées comme pour la déclaration d'impôts">⬇ Export impôts ${new Date().getFullYear()}</a>`;
    if (!R) { el("c-rapport-corps").innerHTML = '<div class="d-vide">Premier rapport lundi vers 1 h 30 (heure de Paris), ou maintenant avec le bouton.</div>'; return; }
    const ordre = ["ia", "tendance", "momentum", "tresorerie", "moi"].filter((k) => R.desks[k] && (k !== "moi" || R.desks[k].ouvertes || R.desks[k].operations));
    const c = R.cout, evol = R.valeur_debut ? R.valeur - R.valeur_debut : null;
    const op = (x) => `${x.symbole} ${x.sens === "long" ? "▲" : "▼"} <b class="${x.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(x.gain)}</b> <span class="d-gris">${esc(x.famille)}</span>`;
    el("c-rapport-corps").innerHTML = `
      <div class="r-tete"><div><small>COMPTE</small><b>${dollars(R.valeur, 0)}</b>${evol != null ? `<span class="${evol >= 0 ? "d-hausse" : "d-baisse"}">${signe(evol, 0)} sur la semaine</span>` : ""}</div>
        <div><small>COÛT DES IA</small><b>${dollars(c.total, 2)}</b><span>${c.decisions} décisions de Fable · Haiku en a évité ${c.tri_non}/${c.tri}${c.previsions ? ` · prévisions ${dollars(c.previsions, 2)}` : ""}</span></div>
        <div><small>MEILLEUR DESK</small><b>${R.meilleur ? esc(R.desks[R.meilleur].nom) : "—"}</b><span>au rendement pour 100 $ confiés</span></div></div>
      <div class="d-table r-table"><div class="d-th"><span>Desk</span><span>Gain</span><span>Pour 100 $</span><span>Pire recul</span><span>Opérations closes</span></div>
        ${ordre.map((k) => { const x = R.desks[k]; return `<div class="d-tr"><span>${esc(x.nom)}</span><span>${x.gain == null ? '<span class="d-gris">—</span>' : val(x.gain, 2)}</span>
          <span>${x.pour100 == null ? '<span class="d-gris">—</span>' : val(x.pour100, 2)}</span><span>${val(x.recul, 0)}</span>
          <span>${x.operations} <span class="d-gris">(${x.gagnees} gagnée${x.gagnees > 1 ? "s" : ""}) · ${x.ouvertes} ouverte${x.ouvertes > 1 ? "s" : ""}</span></span></div>`; }).join("")}</div>
      <div class="r-bas">
        <div><small>Décisions des IA</small>${Object.entries(R.decisions).map(([k, n]) => `<span class="c-puce">${esc(k)} ${n}</span>`).join("") || '<span class="d-gris">aucune</span>'}</div>
        <div><small>Meilleures opérations</small>${R.meilleures.map(op).join(" · ") || '<span class="d-gris">aucune</span>'}</div>
        <div><small>Pires opérations</small>${R.pires.map(op).join(" · ") || '<span class="d-gris">aucune</span>'}</div>
        <div><small>Allocation</small>tendance ${pct(R.parts.tendance)} · momentum ${pct(R.parts.momentum)} · IA ${pct(R.parts.ia)}${R.allocation.length ? ` — modifiée cette semaine : ${R.allocation.map((a) => `${a.parametre} ${a.avant} → ${a.apres}`).join(", ")}` : ""}</div>
        <div><small>Sources (test sur l'historique)</small>${Object.entries(R.sources).map(([k, v]) => `${esc(k)} : ${esc(v)}`).join(" · ") || '<span class="d-gris">—</span>'}</div>
        ${Object.keys(R.manques || {}).length ? `<div class="d-baisse"><small>À court d'argent</small>${Object.entries(R.manques).map(([k, m]) => `desk ${k} : il manquait ${dollars(m.manque, 0)}`).join(" · ")}</div>` : ""}
      </div>`;
  }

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
          mettent à jour leurs consignes et <b>proposent</b> des réglages : ceux-ci ne s'appliquent qu'à la revue mensuelle, s'ils ont été proposés au moins 3 fois dans le même sens. ${C.en_cours ? '<b class="c-encours">● réunion en cours…</b>' :
          rg.conseil_actif ? `Prochain bilan : <b>${prochain.toLocaleString("fr-FR", { weekday: "long", hour: "2-digit", minute: "2-digit" })}</b>.` : "Bilan automatique désactivé."}</span></div>
      </div>
      <div class="c-options">
        <label class="case"><input type="checkbox" data-cr="conseil_actif" ${rg.conseil_actif ? "checked" : ""}> Bilan chaque soir</label>
        <label class="case"><input type="checkbox" data-cr="conseil_modifie" ${rg.conseil_modifie ? "checked" : ""}> Les IA peuvent modifier les réglages</label>
        <button class="d-bouton" id="c-lancer" type="button" ${C.en_cours ? "disabled" : ""}>🧠 Faire le bilan maintenant</button>
      </div>`;
    rendreRapport();
    rendreRevue();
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
        ${st.face ? `<span class="c-puce" title="Sur la période du bilan, frais compris">IA ${signe(st.face.ia, 0)} · tendance ${signe(st.face.tendance, 0)}</span>` : ""}
        <span class="c-puce ${appliques ? "chg" : ""}">${appliques ? appliques + " réglage(s) changé(s)" : "réglages inchangés"}</span>
        <span class="d-droite d-gris">${dollars(b.cout, 2)} · ${ouvert ? "▴" : "▾"}</span></div>`;
    if (!ouvert) return `<div class="d-bloc c-bilan">${tete}<div class="c-resume-court">${esc(sy.resume)}</div></div>`;
    const avis = (o.avis || []).map((x) => `<li><span class="c-avis ${x.position === "contre" ? "non" : "ok"}">${esc(x.position)}</span>
      <b>${esc(PARAM_FR[x.parametre] || x.parametre)}</b> ${x.position !== "contre" ? "→ " + esc(valParam(x.parametre, x.valeur)) : ""} — ${esc(x.raison)}</li>`).join("");
    const props = (a.propositions || []).map((x) => `<li><b>${esc(PARAM_FR[x.parametre] || x.parametre)}</b> → ${esc(valParam(x.parametre, x.valeur))} — ${esc(x.raison)}</li>`).join("");
    const chg = b.changements.map((c, i) => `<div class="d-tr"><b>${esc(PARAM_FR[c.parametre] || c.parametre)}</b>
        <span>${esc(valParam(c.parametre, c.avant))} → <b>${esc(valParam(c.parametre, c.apres))}</b>${c.limite ? ` <span class="d-gris" title="valeur voulue ${esc(valParam(c.parametre, c.voulu))}, bornée par les garde-fous">(borné)</span>` : ""}</span>
        <span class="c-statut ${c.annule ? "annule" : c.statut === "appliqué" ? "ok" : c.statut.startsWith("proposé") ? "attente" : "non"}">${c.annule ? "annulé" : esc(c.statut)}</span>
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
          ${sy.face_a_la_tendance ? `<small>Face au desk tendance</small><p>${esc(sy.face_a_la_tendance)}</p>` : ""}
          ${sy.consignes.length ? `<small>Consignes pour demain</small>${liste(sy.consignes, "")}` : ""}
          <small>À vérifier au prochain bilan</small><p class="d-gris">${esc(sy.a_surveiller)}</p>
          ${sy.pour_l_utilisateur ? `<div class="c-demande"><small>✉ Ils te demandent</small><p>${esc(sy.pour_l_utilisateur)}</p></div>` : ""}</div>
      </div>
      ${chg ? `<div class="d-sous-titre" style="margin:12px 12px 5px">Réglages</div><div class="d-table c-chg"><div class="d-th"><span>Réglage</span><span>Avant → après</span><span>Statut</span><span>Pourquoi</span><span></span></div>${chg}</div>` : ""}
    </div>`;
  }

  // ------------------------------------------------------------------ ⑥ long terme -------------------------
  let L = null, lTemps = 0, ltSel = localStorage.getItem("desk-lt") || null;
  const reeqOuverts = new Set(), ltBougies = {};
  const H_NOMS = { "1m": "1 mois", "3m": "3 mois", "6m": "6 mois" };
  const pcTxt = (x, dec = 0) => (x >= 0 ? "+" : "−") + Math.abs(x).toFixed(dec) + " %";

  async function chargerLT(force = false) {
    if (!force && L && Date.now() - lTemps < (L.en_cours ? 5000 : 60000)) return rendreLT();
    lTemps = Date.now();
    try {
      const r = await fetch("/trading/desk/longterme");
      if (r.ok) L = await r.json();
    } catch (e) { /* on garde l'ancien */ }
    rendreLT();
    if (L && L.en_cours) setTimeout(() => onglet === "longterme" && chargerLT(true), 5000);
  }

  function rendreLT() {
    if (!L || onglet !== "longterme") return;
    const S = L.derniere, rg = L.reglages;
    const regime = (fam, nom) => { const x = S && S.regimes[fam]; if (!x) return "";
      return `<div class="l-regime ${x.etat === "haussier" ? "h" : x.etat === "baissier" ? "b" : ""}"><small>${nom}</small><b>${esc(x.etat)}</b><p>${esc(x.texte)}</p></div>`; };
    el("l-tete").innerHTML = `
      <div class="l-intro"><div><b>LONG TERME</b><span>Ce que Fable prévoit pour les prochains mois, noté à l'échéance — et le détail du desk tendance.
        ${L.en_cours ? `<b class="c-encours">● ${esc(L.etape || "prévisions en cours…")}</b>` : S ? `Série du <b>${new Date(S.t * 1000).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })}</b> (${dollars(S.cout, 2)})` +
          (rg.actif && L.prochaine ? ` · prochaine ${dans(L.prochaine)}` : "") : "Pas encore de prévisions."}</span></div>
        <div class="c-options">
          <label class="case"><input type="checkbox" data-lt-r="actif" ${rg.actif ? "checked" : ""}> Chaque semaine</label>
          <label title="auto : seulement les horizons prouvés par leur palmarès">Les desks en tiennent compte
            <select data-lt-r="dans_decisions">${[["auto", "quand c'est prouvé"], ["toujours", "toujours"], ["jamais", "jamais"]].map(([v, t]) => `<option value="${v}" ${rg.dans_decisions === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>
          <button class="d-bouton" id="l-prevoir" type="button" ${L.en_cours ? "disabled" : ""}>🔮 Prévoir maintenant</button></div></div>
      ${S ? `<div class="l-regimes">${regime("crypto", "Cryptos")}${regime("bourse", "Bourse")}</div>` : ""}`;
    rendreGrille();
    rendreDetailLT();
    rendrePalmares();
    rendreReeq();
  }

  function rendreGrille() {
    const S = L.derniere;
    if (!S) { el("l-grille-corps").innerHTML = `<div class="d-vide" style="padding:14px">La première série arrive bientôt (≈ 1,5 $, 3 à 6 minutes) — ou lance-la avec « Prévoir maintenant ».</div>`; return; }
    const prec = L.precedente?.previsions || {};
    const syms = Object.keys(S.previsions);
    if (!ltSel || !S.previsions[ltSel]) ltSel = syms[0];
    const cellule = (sym, h) => {
      const x = S.previsions[sym].h[h], a = prec[sym]?.h?.[h], f = Math.min(1, Math.abs(x.p - 0.5) * 2.6);
      const fond = x.p >= 0.5 ? `rgba(47, 227, 160, ${0.06 + f * 0.5})` : `rgba(255, 92, 122, ${0.06 + f * 0.5})`;
      const evol = a && Math.abs(x.p - a.p) >= 0.05 ? `<i class="l-evol">${x.p > a.p ? "↑" : "↓"}</i>` : "";
      return `<span class="l-case" style="background:${fond}" title="P(hausse) ${pct(x.p)} · fourchette ${pcTxt(x.bas)} / ${pcTxt(x.haut)}${a ? " · semaine dernière " + pct(a.p) : ""}">
        <b>${x.p >= 0.5 ? "▲" : "▼"}${pct(x.p)}</b><small>${pcTxt(x.med, 1)}</small>${evol}</span>`;
    };
    const ligne = (sym) => { const p = S.previsions[sym], t30 = p.tendance30, p1 = p.h["1m"].p;
      const contre = t30 != null && (p1 - 0.5) * t30 < 0 && Math.abs(p1 - 0.5) >= 0.05;
      return `<div class="l-tr ${sym === ltSel ? "sel" : ""}" data-lt="${sym}"><span><b>${esc(L.noms[sym] || court(sym))}</b>${contre ? ' <span title="La prévision à 1 mois va contre la tendance des 30 derniers jours">⚡</span>' : ""}</span>
        <span>${prixTxt(p.prix)}</span><span class="${t30 >= 0 ? "d-hausse" : "d-baisse"}">${t30 == null ? "—" : (t30 >= 0 ? "▲" : "▼") + (Math.abs(Math.expm1(t30)) * 100).toFixed(0) + " %"}</span>
        ${Object.keys(H_NOMS).map((h) => cellule(sym, h)).join("")}</div>`; };
    const groupe = (nom, liste) => liste.length ? `<div class="l-groupe">${nom}</div>` + liste.map(ligne).join("") : "";
    el("l-grille-info").textContent = `${syms.length} actifs`;
    el("l-grille-corps").innerHTML = `<div class="l-th"><span>Actif</span><span>Prix</span><span>Tendance 30 j</span><span>1 mois</span><span>3 mois</span><span>6 mois</span></div>`
      + groupe("Cryptos", syms.filter((s) => s.endsWith("USDT"))) + groupe("Bourse", syms.filter((s) => !s.endsWith("USDT")));
  }

  function rendreDetailLT() {
    const S = L.derniere, p = S && S.previsions[ltSel];
    if (!p) { el("l-detail-corps").innerHTML = ""; el("l-detail-info").textContent = ""; toile(el("l-detail").querySelector("canvas")); return; }
    el("l-detail-info").innerHTML = `<b>${esc(L.noms[ltSel] || court(ltSel))}</b> · <span class="b-lien" data-sel="${ltSel}">analyse →</span>`;
    const ch = p.chiffres || {};
    el("l-detail-corps").innerHTML = `
      <div class="l-hs">${Object.entries(H_NOMS).map(([h, n]) => { const x = p.h[h];
        return `<div><small>${n}</small><b class="${x.p >= 0.5 ? "d-hausse" : "d-baisse"}">${pct(x.p)} de hausse</b><span>médiane ${pcTxt(x.med, 1)} · ${pcTxt(x.bas)} à ${pcTxt(x.haut)}</span></div>`; }).join("")}</div>
      <p class="l-texte"><b>Scénario</b> ${esc(p.scenario)}</p>
      <p class="l-texte"><b>Catalyseurs</b> ${esc(p.catalyseurs)}</p>
      <p class="l-texte"><b>Ce qui le ferait échouer</b> ${esc(p.risque)}</p>
      <p class="d-gris l-chiffres">1 mois ${ch.m1 != null ? pcTxt(ch.m1 * 100) : "—"} · 3 mois ${ch.m3 != null ? pcTxt(ch.m3 * 100) : "—"} · 1 an ${ch.a1 != null ? pcTxt(ch.a1 * 100) : "—"} ·
        agitation ${ch.vol != null ? (ch.vol * 100).toFixed(0) + " %/an" : "—"} · moyenne 200 j ${ch.m200 != null ? pcTxt(ch.m200 * 100) : "—"} · depuis le plus haut ${ch.recul != null ? pcTxt(ch.recul * 100) : "—"}</p>`;
    const sym = ltSel;
    if (ltBougies[sym]) return dessinerCone(sym);
    fetch("/trading/desk/bougies/" + encodeURIComponent(sym) + "?i=1d").then((r) => r.json()).then((d) => {
      if (Array.isArray(d)) { ltBougies[sym] = d; if (ltSel === sym) dessinerCone(sym); }
    }).catch(() => {});
  }

  function dessinerCone(sym) {
    const { ctx, l, h } = toile(el("l-detail").querySelector("canvas"));
    const p = L.derniere.previsions[sym], t0 = L.derniere.t, J = 86400;
    const passe = (ltBougies[sym] || []).filter((b) => b.t >= t0 - 200 * J);
    const futur = [[t0, p.prix, p.prix, p.prix], ...Object.entries(L.horizons).map(([k, j]) => {
      const x = p.h[k]; return [t0 + j * J, p.prix * (1 + x.bas / 100), p.prix * (1 + x.med / 100), p.prix * (1 + x.haut / 100)]; })];
    const tmin = passe.length ? passe[0].t : t0 - 200 * J, tmax = futur[futur.length - 1][0];
    const vs = [...passe.map((b) => b.c), ...futur.flatMap((f) => [f[1], f[3]])];
    const mn = Math.min(...vs), mx = Math.max(...vs);
    const lg = (v) => Math.log(v), a = lg(mn) - 0.04, b = lg(mx) + 0.04;
    const X = (t) => 10 + (t - tmin) / (tmax - tmin) * (l - 80), Y = (v) => 10 + (1 - (lg(v) - a) / (b - a)) * (h - 30);
    ctx.font = "10px Consolas"; ctx.textAlign = "right";
    for (let k = 0; k <= 4; k++) {
      const v = Math.exp(a + (b - a) * k / 4);
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(10, Y(v)); ctx.lineTo(l - 70, Y(v)); ctx.stroke();
      ctx.fillStyle = COUL.gris; ctx.fillText(prixTxt(v), l - 4, Y(v) + 3);
    }
    const coul = p.h["6m"].p >= 0.5 ? "47, 227, 160" : "255, 92, 122";
    ctx.fillStyle = `rgba(${coul}, 0.13)`; ctx.beginPath();
    futur.forEach((f, i) => (i ? ctx.lineTo(X(f[0]), Y(f[3])) : ctx.moveTo(X(f[0]), Y(f[3]))));
    [...futur].reverse().forEach((f) => ctx.lineTo(X(f[0]), Y(f[1]))); ctx.closePath(); ctx.fill();
    ctx.strokeStyle = `rgba(${coul}, 0.45)`; ctx.lineWidth = 1;
    for (const i of [1, 3]) { ctx.beginPath(); futur.forEach((f, j) => (j ? ctx.lineTo(X(f[0]), Y(f[i])) : ctx.moveTo(X(f[0]), Y(f[i])))); ctx.stroke(); }
    ctx.setLineDash([4, 4]); ctx.strokeStyle = `rgb(${coul})`; ctx.lineWidth = 1.5;
    ctx.beginPath(); futur.forEach((f, j) => (j ? ctx.lineTo(X(f[0]), Y(f[2])) : ctx.moveTo(X(f[0]), Y(f[2])))); ctx.stroke(); ctx.setLineDash([]);
    if (passe.length > 1) {
      ctx.strokeStyle = COUL.texte; ctx.lineWidth = 1.4; ctx.beginPath();
      passe.forEach((x, i) => (i ? ctx.lineTo(X(x.t), Y(x.c)) : ctx.moveTo(X(x.t), Y(x.c)))); ctx.stroke();
    }
    ctx.lineWidth = 1; ctx.textAlign = "center"; ctx.fillStyle = COUL.gris;
    ctx.strokeStyle = "rgba(95, 216, 255, 0.3)"; ctx.beginPath(); ctx.moveTo(X(t0), 8); ctx.lineTo(X(t0), h - 20); ctx.stroke();
    ctx.fillText("prévision", X(t0), h - 6);
    futur.slice(1).forEach((f, i) => { ctx.fillText(Object.values(H_NOMS)[i], X(f[0]), h - 6);
      ctx.fillStyle = `rgb(${coul})`; ctx.beginPath(); ctx.arc(X(f[0]), Y(f[2]), 2.5, 0, 7); ctx.fill(); ctx.fillStyle = COUL.gris; });
    ctx.textAlign = "left"; ctx.fillText(new Date(tmin * 1000).toLocaleDateString("fr-FR", { month: "short", year: "2-digit" }), 10, h - 6);
  }

  function rendrePalmares() {
    const P = L.palmares, total = Object.values(P).reduce((a, x) => a + x.n, 0);
    const brier = (v) => v == null ? "—" : v.toFixed(3);
    const barre = (v, coul) => v == null ? "" : `<i style="width:${Math.min(100, v / 0.35 * 100)}%;background:${coul}"></i>`;
    el("l-palmares-info").textContent = L.reglages.dans_decisions === "jamais" ? "non lues par les desks" : "";
    const cartes = Object.entries(H_NOMS).map(([h, nom]) => { const x = P[h];
      return `<div class="l-carte"><div class="l-carte-tete"><b>${nom}</b><span class="l-statut ${x.prouve ? "ok" : x.n >= L.preuve_min ? "non" : ""}">${esc(x.statut)}</span></div>
        <div class="l-progres"><i style="width:${Math.min(100, x.n / L.preuve_min * 100)}%"></i></div>
        <div class="l-brier"><span>Fable</span><span class="l-b">${barre(x.brier, COUL.fable)}</span><b>${brier(x.brier)}</b>
          <span>tendance</span><span class="l-b">${barre(x.brier_tendance, COUL.veille)}</span><b>${brier(x.brier_tendance)}</b>
          <span>pile ou face</span><span class="l-b">${barre(0.25, "#4a6474")}</span><b>0.250</b></div>
        <div class="l-mini"><span>bon sens <b>${x.bon_sens == null ? "—" : pct(x.bon_sens)}</b></span><span>fourchette tenue <b>${x.fourchette == null ? "—" : pct(x.fourchette)}</b> <small>(visé 80 %)</small></span></div>
        ${x.calibration.length ? `<div class="l-calib">${x.calibration.map((c) => `<span title="${c.n} prévisions entre ${pct(c.de)} et ${pct(c.a)}">annoncé ${pct(c.p)} → réel ${pct(c.reel)} <small>(${c.n})</small></span>`).join("")}</div>` : ""}</div>`; }).join("");
    const notes = L.notes.slice(0, 12).map((n) => `<div class="d-tr l-note"><span>${esc(L.noms[n.sym] || court(n.sym))}</span><span>${H_NOMS[n.h]}</span>
      <span>${n.p >= 0.5 ? "▲" : "▼"}${pct(n.p)} · ${pcTxt(n.bas)}/${pcTxt(n.haut)}</span><span class="${n.ret >= 0 ? "d-hausse" : "d-baisse"}">${pcTxt(n.ret, 1)}</span>
      <span>${(n.p > 0.5) === n.hausse ? "✔ bon sens" : "✗ mauvais sens"}${n.dans_fourchette ? "" : " · hors fourchette"}</span></div>`).join("");
    el("l-palmares-corps").innerHTML = (total ? "" : `<div class="d-vide" style="padding:10px 0">Aucune prévision arrivée à échéance${L.prochaine_echeance ? ` : la première sera notée ${dans(L.prochaine_echeance)}` : ""}. D'ici là, les desks ne les lisent pas (mode « quand c'est prouvé »).</div>`)
      + `<div class="l-cartes">${cartes}</div>` + (notes ? `<div class="d-sous-titre" style="margin:10px 0 4px">Dernières prévisions notées</div><div class="d-table">${notes}</div>` : "");
  }

  function rendreReeq() {
    const R = L.reequilibrages || [];
    el("l-reeq-info").textContent = R.length ? `${R.length} fiche${R.length > 1 ? "s" : ""}` : "";
    if (!R.length) { el("l-reeq-corps").innerHTML = `<div class="d-vide" style="padding:10px 0">Les fiches commencent au prochain rééquilibrage (vers 1 h du matin).</div>`; return; }
    const ACT = { "ouverte": "ouverte", "gardée": "gardée", "ajustée": "taille ajustée", "retournée": "sens retourné", "fermée": "fermée", "trop petite": "trop petite" };
    const montant = (v) => !v ? '<span class="d-gris">—</span>' : `<span class="${v > 0 ? "d-hausse" : "d-baisse"}">${v > 0 ? "▲" : "▼"} ${dollars(Math.abs(v), 0)}</span>`;
    el("l-reeq-corps").innerHTML = R.map((f) => {
      const k = String(f.t), ouvert = reeqOuverts.has(k), n = (a) => f.lignes.filter((x) => x.action === a).length;
      const tete = `<div class="l-reeq-tete" data-reeq="${k}"><b>${new Date(f.t * 1000).toLocaleString("fr-FR", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</b>
        <span class="c-puce">budget ${dollars(f.budget, 0)} (${pct(f.part)})</span>
        <span class="c-puce">${n("ouverte")} ouverte(s) · ${n("retournée")} retournée(s) · ${n("ajustée")} ajustée(s) · ${n("gardée")} gardée(s)</span>
        <span class="c-puce">réalisé ${signe(f.realise, 0)} · frais ${dollars(f.frais, 2)}</span><span class="d-droite d-gris">${ouvert ? "▴" : "▾"}</span></div>`;
      if (!ouvert) return `<div class="l-reeq">${tete}</div>`;
      const lignes = [...f.lignes].sort((a, b) => Math.abs(b.tendance) - Math.abs(a.tendance)).map((x) => `<div class="d-tr">
        <span><b>${esc(court(x.symbole))}</b></span><span class="${x.tendance >= 0 ? "d-hausse" : "d-baisse"}">${x.tendance >= 0 ? "▲" : "▼"}${(Math.abs(Math.expm1(x.tendance)) * 100).toFixed(0) + " %"}</span>
        <span>${(x.vol * 100).toFixed(0)} %/an</span><span>${pct(Math.abs(x.poids), 1)}</span><span>${montant(x.avant)} → ${montant(x.apres)}</span>
        <span class="l-act ${x.action.replace(/\s/g, "-")}">${ACT[x.action] || esc(x.action)}${x.action === "gardée" && x.ecart != null ? ` <small>(écart ${pct(x.ecart)})</small>` : ""}</span>
        <span>${x.gain != null ? val(x.gain) : x.latent != null ? `<span class="d-gris">en cours ${signe(x.latent, 0)}</span>` : "—"}</span><span>${x.frais ? dollars(x.frais, 2) : "—"}</span></div>`).join("");
      return `<div class="l-reeq ouvert">${tete}<div class="d-table l-reeq-table"><div class="d-th"><span>Crypto</span><span>Tendance 30 j</span><span>Agitation</span><span>Part du budget</span><span>Avant → après</span><span>Action</span><span>Résultat</span><span>Frais</span></div>${lignes}</div></div>`;
    }).join("");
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
    if (document.activeElement !== el("d-role")) el("d-role").value = r.role_ia || "auto";
    if (document.activeElement !== el("d-actions")) el("d-actions").value = (r.actions || []).join(", ");
    if (document.activeElement !== el("d-etf")) el("d-etf").value = (r.etf || []).join(", ");
    if (document.activeElement !== el("d-futures")) el("d-futures").value = (r.futures || []).join(", ");
    if (document.activeElement !== el("d-capital")) el("d-capital").value = r.capital_depart;
    el("d-cout-info").textContent = `Aujourd'hui : ${D.appels.n} décision(s) de Fable, coût des IA ≈ ${dollars(D.appels.cout, 3)} sur ${dollars(r.budget_jour ?? 1, 2)} (permis à cette heure : ${dollars((D.budget || {}).permis || 0, 2)}).`;
  }

  // ------------------------------------------------------------------ le graphique des prix ----------------
  const UNITES = [["5m", "5 min"], ["15m", "15 min"], ["1h", "1 h"], ["4h", "4 h"], ["1d", "1 jour"]];
  const INDICS = [["mm20", "MM 20", "#e9fbff"], ["mm50", "MM 50", "#ffd479"], ["mm200", "MM 200", "#c3b1ff"], ["boll", "Bollinger", "#5fd8ff"],
                  ["vol", "Volume", "#6f8fa3"], ["rsi", "RSI", "#ff9d6c"], ["macd", "MACD", "#2fe3a0"]];
  const G = { unite: JSON.parse(localStorage.getItem("desk-unite") || "{}"), ind: new Set(JSON.parse(localStorage.getItem("desk-indics") || '["mm20","mm50","vol","rsi","macd"]')),
              n: 120, recul: 0, survol: null, glisse: null };
  const uniteDe = (sym) => G.unite[piece(sym).classe || "crypto"] || (piece(sym).classe === "action" ? "1h" : "15m");

  function outilsGraphe(sym) {
    const u = uniteDe(sym), cl = piece(sym).classe;
    el("g-outils").innerHTML = `<div class="g-groupe">${UNITES.filter(([k]) => !(k === "5m" && cl === "action")).map(([k, n]) => `<button class="g-b${k === u ? " actif" : ""}" data-unite="${k}">${n}</button>`).join("")}</div>
      <div class="g-groupe">${INDICS.map(([k, n, c]) => `<button class="g-b${G.ind.has(k) ? " actif" : ""}" data-indic="${k}" style="--c:${c}">${n}</button>`).join("")}</div>`;
  }

  function chargerBougies(sym, force = false) {
    const u = uniteDe(sym), cle = sym + "|" + u, cache = bougiesCache[cle];
    if (!force && cache && Date.now() - cache.t < (u === "5m" || u === "15m" ? 30000 : 120000)) return;
    bougiesCache[cle] = { t: Date.now(), donnees: cache?.donnees };
    fetch("/trading/desk/bougies/" + encodeURIComponent(sym) + "?i=" + u).then((r) => r.json()).then((d) => {
      if (Array.isArray(d)) { bougiesCache[cle].donnees = d; if (onglet === "analyse" && sel === sym) dessinerPrix(el("a-prix")); }
    }).catch(() => {});
  }

  // indicateurs (calculés sur toute la série, puis on n'en montre qu'une fenêtre)
  const mm = (v, n) => v.map((_, i) => i < n - 1 ? null : v.slice(i - n + 1, i + 1).reduce((a, x) => a + x, 0) / n);
  const mme = (v, n) => { const k = 2 / (n + 1), r = []; v.forEach((x, i) => r.push(i ? x * k + r[i - 1] * (1 - k) : x)); return r; };
  function calculs(b) {
    const c = b.map((x) => x.c), m20 = mm(c, 20);
    const ec = c.map((_, i) => i < 19 ? null : Math.sqrt(c.slice(i - 19, i + 1).reduce((a, x) => a + (x - m20[i]) ** 2, 0) / 20));
    const rsi = [null]; let mh = 0, mb = 0;
    for (let i = 1; i < c.length; i++) {
      const d = c[i] - c[i - 1], h = Math.max(d, 0), ba = Math.max(-d, 0);
      if (i <= 14) { mh += h / 14; mb += ba / 14; rsi.push(i < 14 ? null : mb ? 100 - 100 / (1 + mh / mb) : 100); continue; }
      mh = (mh * 13 + h) / 14; mb = (mb * 13 + ba) / 14; rsi.push(mb ? 100 - 100 / (1 + mh / mb) : 100);
    }
    const e12 = mme(c, 12), e26 = mme(c, 26), macd = c.map((_, i) => e12[i] - e26[i]), sig = mme(macd, 9);
    return { mm20: m20, mm50: mm(c, 50), mm200: mm(c, 200), haut: m20.map((m, i) => m == null ? null : m + 2 * ec[i]),
             bas: m20.map((m, i) => m == null ? null : m - 2 * ec[i]), rsi, macd: macd.map((x, i) => i < 26 ? null : x),
             sig: sig.map((x, i) => i < 34 ? null : x), volmm: mm(b.map((x) => x.v), 20) };
  }

  function dateCourte(t, u) {
    const d = new Date(t * 1000);
    return u === "1d" ? d.toLocaleDateString("fr-FR", { day: "2-digit", month: "short" })
      : u === "4h" ? d.toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit" }) + "h"
      : d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  }

  function dessinerPrix(zone) {
    const sym = zone.dataset.sym, u = uniteDe(sym), tout = bougiesCache[sym + "|" + u]?.donnees;
    if (!el("g-outils").dataset.sym || el("g-outils").dataset.sym !== sym + u + [...G.ind].join()) { outilsGraphe(sym); el("g-outils").dataset.sym = sym + u + [...G.ind].join(); }
    const { ctx, l, h } = toile(zone.querySelector("canvas"));
    if (!tout || tout.length < 5) { ctx.fillStyle = COUL.gris; ctx.font = "12px Consolas"; ctx.fillText("Chargement des bougies…", 14, h / 2); el("g-ohlc").innerHTML = ""; return; }
    const K = calculs(tout);
    G.n = Math.max(20, Math.min(tout.length, G.n)); G.recul = Math.max(0, Math.min(tout.length - G.n, G.recul));
    const i0 = tout.length - G.n - G.recul, i1 = tout.length - G.recul, b = tout.slice(i0, i1);
    const pos = D.positions.find((p) => p.symbole === sym), f = piece(sym), der = tout[tout.length - 1].c;
    // niveaux : ceux de la position (desks IA), sinon ceux que proposerait le moteur ; jamais les bornes « de catastrophe » du desk tendance
    let niveaux = null;
    if (pos && !pos.tendance) niveaux = { tp: pos.tp, sl: pos.sl, entree: pos.entree, propose: false };
    else if (pos) niveaux = { entree: pos.entree, propose: false };
    else if (f.mc) niveaux = f.sens === "long" ? { tp: der * (1 + f.mc.tp), sl: der * (1 - f.mc.sl), propose: true }
                                              : { tp: der * (1 - f.mc.tp), sl: der * (1 + f.mc.sl), propose: true };
    // panneaux
    const avecRSI = G.ind.has("rsi"), avecMACD = G.ind.has("macd"), axeT = 18;
    const hRSI = avecRSI ? 62 : 0, hMACD = avecMACD ? 70 : 0;
    const basPrix = h - axeT - hRSI - hMACD - 6, droite = l - 74, pas = droite / b.length;
    let mn = Math.min(...b.map((x) => x.l)), mx = Math.max(...b.map((x) => x.h));
    const ecart = mx - mn || mx * 0.01;
    const dedans = (v) => v != null && v > mn - ecart * 0.6 && v < mx + ecart * 0.6;    // un niveau trop loin n'écrase pas les bougies
    if (niveaux) ["tp", "sl", "entree"].forEach((k) => { if (dedans(niveaux[k])) { mn = Math.min(mn, niveaux[k]); mx = Math.max(mx, niveaux[k]); } });
    if (G.ind.has("boll")) b.forEach((_, j) => { const i = i0 + j; if (K.haut[i] != null) { mn = Math.min(mn, K.bas[i]); mx = Math.max(mx, K.haut[i]); } });
    const marge = (mx - mn) * 0.06; mn -= marge; mx += marge;
    const Y = (v) => 8 + (1 - (v - mn) / ((mx - mn) || 1)) * (basPrix - 8);
    const X = (j) => j * pas + pas / 2;
    ctx.font = "10px Consolas";
    // grille + axe des prix
    ctx.textAlign = "right";
    for (let k = 0; k <= 5; k++) {
      const v = mn + (mx - mn) * k / 5;
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(0, Y(v)); ctx.lineTo(droite, Y(v)); ctx.stroke();
      ctx.fillStyle = COUL.gris; ctx.fillText(prixTxt(v).replace("$", ""), l - 4, Y(v) + 3);
    }
    // axe du temps
    ctx.textAlign = "center"; ctx.fillStyle = COUL.gris;
    const tous = Math.max(1, Math.round(b.length / Math.max(2, Math.floor(droite / 90))));
    for (let j = Math.ceil(30 / pas); j < b.length; j += tous) {
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(X(j), 4); ctx.lineTo(X(j), h - axeT); ctx.stroke();
      ctx.fillText(dateCourte(b[j].t, u), X(j), h - 5);
    }
    // zones de gain / perte
    if (niveaux && niveaux.tp != null) {
      const e = niveaux.entree ?? der;
      if (dedans(niveaux.tp)) { ctx.fillStyle = "rgba(47, 227, 160, 0.06)"; ctx.fillRect(0, Math.min(Y(niveaux.tp), Y(e)), droite, Math.abs(Y(niveaux.tp) - Y(e))); }
      if (dedans(niveaux.sl)) { ctx.fillStyle = "rgba(255, 92, 122, 0.06)"; ctx.fillRect(0, Math.min(Y(niveaux.sl), Y(e)), droite, Math.abs(Y(niveaux.sl) - Y(e))); }
    }
    // Bollinger
    const ligne = (serie, coul, larg = 1.2, tirets = null) => {
      ctx.strokeStyle = coul; ctx.lineWidth = larg; if (tirets) ctx.setLineDash(tirets); ctx.beginPath(); let debut = true;
      b.forEach((_, j) => { const v = serie[i0 + j]; if (v == null) return; debut ? ctx.moveTo(X(j), Y(v)) : ctx.lineTo(X(j), Y(v)); debut = false; });
      ctx.stroke(); ctx.setLineDash([]); ctx.lineWidth = 1;
    };
    if (G.ind.has("boll")) {
      ctx.fillStyle = "rgba(95, 216, 255, 0.05)"; ctx.beginPath(); let premier = true;
      b.forEach((_, j) => { const v = K.haut[i0 + j]; if (v == null) return; premier ? ctx.moveTo(X(j), Y(v)) : ctx.lineTo(X(j), Y(v)); premier = false; });
      for (let j = b.length - 1; j >= 0; j--) { const v = K.bas[i0 + j]; if (v != null) ctx.lineTo(X(j), Y(v)); }
      ctx.fill(); ligne(K.haut, "rgba(95, 216, 255, 0.55)", 1, [3, 3]); ligne(K.bas, "rgba(95, 216, 255, 0.55)", 1, [3, 3]);
    }
    // volume (en bas du panneau des prix)
    if (G.ind.has("vol")) {
      const vmax = Math.max(...b.map((x) => x.v)) || 1, hv = (basPrix - 8) * 0.18;
      b.forEach((x, j) => { ctx.fillStyle = x.c >= x.o ? "rgba(47, 227, 160, 0.22)" : "rgba(255, 92, 122, 0.22)";
        ctx.fillRect(X(j) - pas * 0.35, basPrix - x.v / vmax * hv, pas * 0.7, x.v / vmax * hv); });
      ctx.strokeStyle = "rgba(233, 251, 255, 0.35)"; ctx.beginPath(); let d0 = true;
      b.forEach((_, j) => { const v = K.volmm[i0 + j]; if (v == null) return; const y = basPrix - v / vmax * hv; d0 ? ctx.moveTo(X(j), y) : ctx.lineTo(X(j), y); d0 = false; });
      ctx.stroke();
    }
    // bougies
    b.forEach((x, j) => {
      const cx = X(j), haut = x.c >= x.o, larg = Math.max(1, pas * 0.68);
      ctx.strokeStyle = ctx.fillStyle = haut ? COUL.long : COUL.short;
      ctx.beginPath(); ctx.moveTo(cx, Y(x.h)); ctx.lineTo(cx, Y(x.l)); ctx.stroke();
      const y0 = Math.min(Y(x.o), Y(x.c)), hb = Math.max(1, Math.abs(Y(x.o) - Y(x.c)));
      if (haut && pas > 5) { ctx.fillStyle = "rgba(47, 227, 160, 0.25)"; ctx.fillRect(cx - larg / 2, y0, larg, hb); ctx.strokeRect(cx - larg / 2 + 0.5, y0 + 0.5, larg - 1, hb - 1); }
      else ctx.fillRect(cx - larg / 2, y0, larg, hb);
    });
    // moyennes mobiles
    if (G.ind.has("mm20")) ligne(K.mm20, "rgba(233, 251, 255, 0.75)");
    if (G.ind.has("mm50")) ligne(K.mm50, "rgba(255, 212, 121, 0.85)");
    if (G.ind.has("mm200")) ligne(K.mm200, "rgba(195, 177, 255, 0.85)");
    // niveaux
    const etiquette = (v, texte, coul, plein) => {
      if (!dedans(v) && !plein) return;
      ctx.setLineDash([4, 4]); ctx.strokeStyle = coul; ctx.beginPath(); ctx.moveTo(0, Y(v)); ctx.lineTo(droite, Y(v)); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = plein ? coul : "rgba(4, 10, 18, 0.92)"; ctx.fillRect(droite + 2, Y(v) - 8, 70, 16); ctx.strokeRect(droite + 2, Y(v) - 8, 70, 16);
      ctx.fillStyle = plein ? "#04121c" : coul; ctx.textAlign = "center"; ctx.fillText(texte, droite + 37, Y(v) + 4);
    };
    if (niveaux) {
      if (niveaux.entree) etiquette(niveaux.entree, "ENTRÉE", "#e9fbff");
      if (niveaux.tp != null) etiquette(niveaux.tp, niveaux.propose ? "objectif ?" : "OBJECTIF", COUL.long);
      if (niveaux.sl != null) etiquette(niveaux.sl, niveaux.propose ? "stop ?" : pos.suiveur ? "STOP 🛡" : "STOP", COUL.short);
    }
    if (!G.recul) etiquette(der, prixTxt(der).replace("$", ""), der >= b[0].c ? COUL.long : COUL.short, true);
    // panneaux RSI et MACD
    let haut = basPrix + 6;
    const panneau = (hp, titre) => { ctx.strokeStyle = "rgba(95, 216, 255, 0.14)"; ctx.beginPath(); ctx.moveTo(0, haut); ctx.lineTo(l, haut); ctx.stroke();
      ctx.fillStyle = COUL.gris; ctx.textAlign = "left"; ctx.fillText(titre, 4, haut + 11); const y0 = haut; haut += hp; return y0; };
    if (avecRSI) {
      const y0 = panneau(hRSI, "RSI 14"), YR = (v) => y0 + 4 + (1 - v / 100) * (hRSI - 8);
      ctx.fillStyle = "rgba(255, 157, 108, 0.06)"; ctx.fillRect(0, YR(70), droite, YR(30) - YR(70));
      [30, 70].forEach((v) => { ctx.setLineDash([2, 4]); ctx.strokeStyle = "rgba(233, 251, 255, 0.25)"; ctx.beginPath(); ctx.moveTo(0, YR(v)); ctx.lineTo(droite, YR(v)); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = COUL.gris; ctx.textAlign = "right"; ctx.fillText(v, l - 4, YR(v) + 3); });
      ctx.strokeStyle = "#ff9d6c"; ctx.lineWidth = 1.3; ctx.beginPath(); let d0 = true;
      b.forEach((_, j) => { const v = K.rsi[i0 + j]; if (v == null) return; d0 ? ctx.moveTo(X(j), YR(v)) : ctx.lineTo(X(j), YR(v)); d0 = false; }); ctx.stroke(); ctx.lineWidth = 1;
      const rv = K.rsi[i1 - 1]; if (rv != null) { ctx.fillStyle = rv > 70 ? COUL.short : rv < 30 ? COUL.long : "#ff9d6c"; ctx.textAlign = "left"; ctx.fillText(rv.toFixed(0) + (rv > 70 ? " surachat" : rv < 30 ? " survente" : ""), 50, y0 + 11); }
    }
    if (avecMACD) {
      const y0 = panneau(hMACD, "MACD 12/26/9");
      const vals = b.map((_, j) => [K.macd[i0 + j], K.sig[i0 + j]]).flat().filter((v) => v != null);
      const am = Math.max(...vals.map(Math.abs), 1e-12), YM = (v) => y0 + hMACD / 2 - v / am * (hMACD / 2 - 6);
      ctx.strokeStyle = "rgba(233, 251, 255, 0.2)"; ctx.beginPath(); ctx.moveTo(0, YM(0)); ctx.lineTo(droite, YM(0)); ctx.stroke();
      b.forEach((_, j) => { const m = K.macd[i0 + j], sg = K.sig[i0 + j]; if (m == null || sg == null) return; const hist = m - sg, prec = (K.macd[i0 + j - 1] ?? m) - (K.sig[i0 + j - 1] ?? sg);
        ctx.fillStyle = hist >= 0 ? (hist >= prec ? "rgba(47, 227, 160, 0.7)" : "rgba(47, 227, 160, 0.35)") : (hist <= prec ? "rgba(255, 92, 122, 0.7)" : "rgba(255, 92, 122, 0.35)");
        ctx.fillRect(X(j) - pas * 0.3, Math.min(YM(0), YM(hist)), Math.max(1, pas * 0.6), Math.abs(YM(hist) - YM(0))); });
      ligne2(ctx, b, i0, K.macd, YM, X, "#5fd8ff"); ligne2(ctx, b, i0, K.sig, YM, X, "#ff9d6c");
    }
    // survol : réticule + valeurs
    const j = G.survol != null ? Math.max(0, Math.min(b.length - 1, Math.floor(G.survol.x / pas))) : b.length - 1, x = b[j];
    if (G.survol) {
      ctx.strokeStyle = "rgba(233, 251, 255, 0.35)"; ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(X(j), 4); ctx.lineTo(X(j), h - axeT); ctx.stroke();
      if (G.survol.y < basPrix) { ctx.beginPath(); ctx.moveTo(0, G.survol.y); ctx.lineTo(droite, G.survol.y); ctx.stroke(); ctx.setLineDash([]);
        const v = mn + (1 - (G.survol.y - 8) / (basPrix - 8)) * (mx - mn);
        ctx.fillStyle = "#1c3444"; ctx.fillRect(droite + 2, G.survol.y - 8, 70, 16); ctx.fillStyle = "#e9fbff"; ctx.textAlign = "center"; ctx.fillText(prixTxt(v).replace("$", ""), droite + 37, G.survol.y + 4); }
      ctx.setLineDash([]);
      ctx.fillStyle = "#1c3444"; const tt = dateCourte(x.t, u === "1d" ? "1d" : "4h") + (u !== "1d" ? " " + new Date(x.t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" }) : "");
      const lt = ctx.measureText(tt).width + 10; ctx.fillRect(X(j) - lt / 2, h - axeT + 1, lt, axeT - 2); ctx.fillStyle = "#e9fbff"; ctx.textAlign = "center"; ctx.fillText(tt, X(j), h - 5);
    }
    const varb = (x.c / x.o - 1) * 100, i = i0 + j, fx = (v) => v == null ? "—" : prixTxt(v).replace("$", "");
    el("g-ohlc").innerHTML = `<span class="d-gris">${new Date(x.t * 1000).toLocaleString("fr-FR", { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</span>
      <span>O <b>${fx(x.o)}</b></span><span>H <b>${fx(x.h)}</b></span><span>B <b>${fx(x.l)}</b></span><span>C <b class="${varb >= 0 ? "d-hausse" : "d-baisse"}">${fx(x.c)}</b></span>
      <span class="${varb >= 0 ? "d-hausse" : "d-baisse"}">${varb >= 0 ? "+" : ""}${varb.toFixed(2)} %</span><span>Vol <b>${x.v >= 1e6 ? (x.v / 1e6).toFixed(2) + " M" : x.v >= 1e3 ? (x.v / 1e3).toFixed(1) + " k" : x.v.toFixed(0)}</b></span>
      ${G.ind.has("mm20") ? `<span style="color:#e9fbff">MM20 ${fx(K.mm20[i])}</span>` : ""}${G.ind.has("mm50") ? `<span style="color:#ffd479">MM50 ${fx(K.mm50[i])}</span>` : ""}
      ${G.ind.has("mm200") ? `<span style="color:#c3b1ff">MM200 ${fx(K.mm200[i])}</span>` : ""}${G.ind.has("rsi") && K.rsi[i] != null ? `<span style="color:#ff9d6c">RSI ${K.rsi[i].toFixed(0)}</span>` : ""}
      ${G.ind.has("macd") && K.macd[i] != null && K.sig[i] != null ? `<span style="color:${K.macd[i] >= K.sig[i] ? "#2fe3a0" : "#ff5c7a"}">MACD ${K.macd[i] >= K.sig[i] ? "▲ élan haussier" : "▼ élan baissier"}</span>` : ""}
      <span class="d-gris">${b.length} bougies${G.recul ? " · dans le passé (double-clic = présent)" : ""}</span>`;
    G.geo = { pas, droite, basPrix };
  }
  function ligne2(ctx, b, i0, serie, Yf, X, coul) {
    ctx.strokeStyle = coul; ctx.lineWidth = 1.2; ctx.beginPath(); let d0 = true;
    b.forEach((_, j) => { const v = serie[i0 + j]; if (v == null) return; d0 ? ctx.moveTo(X(j), Yf(v)) : ctx.lineTo(X(j), Yf(v)); d0 = false; });
    ctx.stroke(); ctx.lineWidth = 1;
  }

  function brancherGraphe() {
    const zone = el("a-prix"), cv = zone.querySelector("canvas");
    el("g-outils").addEventListener("click", (e) => {
      const bu = e.target.closest("[data-unite]"), bi = e.target.closest("[data-indic]");
      if (bu) { const cl = piece(sel).classe || "crypto"; G.unite[cl] = bu.dataset.unite; localStorage.setItem("desk-unite", JSON.stringify(G.unite)); G.recul = 0; G.n = 120; chargerBougies(sel, true); }
      if (bi) { const k = bi.dataset.indic; G.ind.has(k) ? G.ind.delete(k) : G.ind.add(k); localStorage.setItem("desk-indics", JSON.stringify([...G.ind])); }
      el("g-outils").dataset.sym = ""; dessinerPrix(zone);
    });
    const pt = (e) => { const r = cv.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
    cv.addEventListener("mousemove", (e) => {
      const p = pt(e);
      if (G.glisse && G.geo) { const d = Math.round((p.x - G.glisse.x) / G.geo.pas); if (d) { G.recul = Math.max(0, G.recul + d); G.glisse.x = p.x; } }
      G.survol = G.geo && p.x < G.geo.droite ? p : null; dessinerPrix(zone);
    });
    cv.addEventListener("mouseleave", () => { G.survol = null; G.glisse = null; dessinerPrix(zone); });
    cv.addEventListener("mousedown", (e) => { G.glisse = pt(e); });
    window.addEventListener("mouseup", () => { G.glisse = null; });
    cv.addEventListener("wheel", (e) => { e.preventDefault(); G.n = Math.round(G.n * (e.deltaY > 0 ? 1.15 : 0.87)); dessinerPrix(zone); }, { passive: false });
    cv.addEventListener("dblclick", () => { G.recul = 0; G.n = 120; dessinerPrix(zone); });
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
    const X = (i) => 12 + i / (pts.length - 1) * (l - 82), Y = (v) => 10 + (1 - (v - mn + marge) / (mx - mn + 2 * marge)) * (h - 30);
    ctx.font = "10px Consolas"; ctx.fillStyle = COUL.gris; ctx.textAlign = "right";
    for (let k = 0; k <= 3; k++) {
      const v = mn - marge + (mx - mn + 2 * marge) * k / 3;
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(12, Y(v)); ctx.lineTo(l - 70, Y(v)); ctx.stroke();
      ctx.fillText("$" + Math.round(v).toLocaleString("en-US"), l - 4, Y(v) + 3);
    }
    ctx.setLineDash([2, 5]); ctx.strokeStyle = "rgba(233, 251, 255, 0.35)";
    ctx.beginPath(); ctx.moveTo(12, Y(D.compte.depart)); ctx.lineTo(l - 70, Y(D.compte.depart)); ctx.stroke(); ctx.setLineDash([]);
    const iJour = pts.findIndex((x) => x[0] >= minuitLocal());
    if (iJour > 0) { ctx.strokeStyle = "rgba(95, 216, 255, 0.25)"; ctx.beginPath(); ctx.moveTo(X(iJour), 10); ctx.lineTo(X(iJour), h - 20); ctx.stroke();
      ctx.fillStyle = "rgba(95, 216, 255, 0.6)"; ctx.textAlign = "left"; ctx.fillText("minuit", X(iJour) + 4, 20); }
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
    ctx.fillText(jourHeure(pts[0][0]), 12, h - 6); ctx.textAlign = "right"; ctx.fillText(jourHeure(pts[pts.length - 1][0]), l - 70, h - 6);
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
  window.addEventListener("resize", () => { if (!D) return; if (onglet === "bord") { dessinerCourbe(); if (D.comparaison) dessinerFace(); } if (onglet === "analyse") dessinerPrix(el("a-prix")); });
  requestAnimationFrame(animer);
})();
