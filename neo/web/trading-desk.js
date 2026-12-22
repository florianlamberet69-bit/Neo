// Néo Trading · le Desk : Claude Fable 5.2 (le plus puissant d'Anthropic) décide, Claude Opus 5.5 vérifie.
// Cryptos (Binance) et actions (Yahoo Finance). Tout est dessiné à la main (canvas). Données : /trading/desk.
"use strict";
(() => {
  const el = (id) => document.getElementById(id);
  const COUL = { fable: "#ff9d6c", opus: "#5fd8ff", long: "#2fe3a0", short: "#ff5c7a", core: "#a98bff",
                 texte: "#d9f3ff", gris: "#6f8fa3", grille: "rgba(95, 216, 255, 0.07)" };
  const PASTILLES = { BTC: "#f7931a", ETH: "#8c9eff", SOL: "#b67cff", XRP: "#cfd8dc", DOGE: "#e1b84a", AVAX: "#ff5c6c",
                      LINK: "#4d7cff", SUI: "#6fbcf0", LTC: "#a6b3c4", BNB: "#f3ba2f", ADA: "#3d8bff", ZEC: "#f4b728" };
  const NOMS_SIGNAUX = { flux: "FLUX", volatilite: "VOL 24H", carnet: "CARNET", baleines: "BALEINES", financement: "FINANC.",
                         tendance: "TENDANCE", momentum: "MOMENTUM", volume: "VOLUME", force: "FORCE", rsi: "RSI" };
  const court = (s) => String(s || "").replace("USDT", "");
  const couleur = (p) => PASTILLES[court(p.symbole)] || (p.classe === "action" ? "#9fe3c4" : "#9fc0d2");
  const libelle = (p) => p.classe === "action" ? court(p.symbole).replace(/\.PA$/, "") : court(p.symbole);
  const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const dollars = (v, dec = 2) => (v == null || isNaN(v)) ? "—" :
    "$" + Number(v).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  const signe = (v, dec = 2) => (v >= 0 ? "+" : "-") + dollars(Math.abs(v), dec);
  const prixTxt = (v) => { if (v == null) return "—"; const a = Math.abs(v);
    return "$" + v.toLocaleString("en-US", { maximumFractionDigits: a >= 1000 ? 0 : a >= 10 ? 2 : a >= 1 ? 3 : 5,
                                             minimumFractionDigits: a >= 1000 ? 0 : 2 }); };
  const heure = (t) => new Date(t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  const jourHeure = (t) => new Date(t * 1000).toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

  let D = null;                       // la dernière vue du desk
  let choixManuel = null;             // pièce cliquée dans le bandeau (prioritaire 2 min)
  const bougiesCache = {};
  const t0 = performance.now();

  // L'étoile d'Anthropic (dessinée, pas une image)
  const ETOILE = `<svg viewBox="-12 -12 24 24" fill="currentColor">${Array.from({ length: 12 }, (_, i) =>
    `<rect x="-1.1" y="-11" width="2.2" height="${i % 2 ? 8.5 : 10.5}" rx="1.1" transform="rotate(${i * 30})"/>`).join("")}<circle r="2.4"/></svg>`;

  // ------------------------------------------------------------------ aide au survol + message ---------------
  const AIDE = {
    simulation: ["Simulation", "Tout se passe avec de l'argent fictif, mais aux vrais prix du marché. Tu apprends et testes sans rien risquer."],
    desk_sync: ["SYNC", "À quel point les 12 cryptos sont « d'accord » entre elles : proche de 1 = signaux mélangés, plus bas = le marché penche nettement d'un côté."],
    desk_kelly: ["Kelly f*", "La part du capital que la formule de Kelly conseille de miser sur l'actif suivi, déjà réduite par la fraction choisie (demi-Kelly par défaut). 0 = ne rien miser."],
    desk_cout: ["Coût des IA", "Décisions prises aujourd'hui sur le maximum autorisé, et ce qu'elles ont coûté en appels à Claude (Fable, Opus et Haiku pour les leçons)."],
    desk_reussite: ["Réussite", "La part des opérations closes qui ont gagné de l'argent."],
    desk_recul: ["Pire recul", "La plus grosse baisse du compte depuis son plus haut. C'est la mesure du « mal de mer »."],
    desk_etat: ["L'état |ψ⟩", "Malgré le nom, rien de quantique : les 5 signaux sont combinés en une probabilité de hausse. α² = chance de « long » (parier sur la hausse), β² = chance de « short » (parier sur la baisse)."],
    desk_circuit: ["Circuit des signaux", "Les 5 signaux de l'actif suivi, vert = pousse à la hausse, rouge = à la baisse. La barre à gauche est le poids du signal, calibré chaque jour sur l'historique. « ↺ » = le signal est lu à l'envers, car ces dernières semaines il a annoncé l'inverse de ce qui s'est passé."],
    desk_mc: ["Monte-Carlo", "On rejoue 80 fois l'avenir proche (12 h pour une crypto, 10 jours de Bourse pour une action) en piochant au hasard dans les variations passées. Vert = trajectoire gagnante, rouge = perdante. TP = objectif, SL = stop."],
    desk_fantome: ["Opérations fantômes", "Quand Opus refuse une idée de Fable (ou que le Monte-Carlo est défavorable), on la suit quand même, sans argent. Si les fantômes perdent, les refus nous protègent ; s'ils gagnent, on est trop prudents."],
    desk_lecons: ["Leçons", "Après chaque opération close, Claude Haiku en tire une leçon d'une phrase. Fable et Opus relisent les dernières avant chaque décision."],
    desk_suiveur: ["Stop suiveur", "Quand le prix a avancé d'autant que le risque pris, le stop remonte au prix d'entrée (on ne peut plus perdre) ; plus loin, il suit le prix pour garder une partie du gain."],
    desk_classement: ["Classement en direct", "Les 24 actifs sont recalculés en continu (gratuit) et triés du plus prometteur au moins prometteur. Le pourcentage = trajectoires gagnantes du Monte-Carlo dans le sens indiqué. Seuls les actifs « à soumettre à Fable » déclenchent un appel aux IA ; un actif déjà étudié n'est re-proposé qu'après 3 h, pour ne pas payer deux fois la même analyse."],
    desk_brier: ["Score de Brier", "Mesure si les probabilités annoncées étaient justes : (probabilité − résultat)², en moyenne. 0 = parfait, 0,25 = pas mieux que pile ou face. On compare celui de Fable à celui du Monte-Carlo : le plus bas est le plus fiable."],
    desk_actions: ["Actions", "Des entreprises cotées en Bourse (New York et Paris). Le desk ne fait que les ACHETER (pas de pari à la baisse, pas de levier), et seulement quand leur Bourse est ouverte."],
  };
  function toast(t, duree = 4000) {
    const z = el("toast"); z.textContent = t; z.style.display = "block";
    clearTimeout(toast.m); toast.m = setTimeout(() => (z.style.display = "none"), duree);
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
  function construire() {
    const zone = document.createElement("section");
    zone.id = "desk";
    zone.innerHTML = `
      <header id="d-tete" class="d-bloc">
        <div class="d-logos"><div class="d-logo fable" title="Claude Fable 5.2 : décide">${ETOILE}</div>
          <div class="d-logo opus" title="Claude Opus 5.5 : vérifie">${ETOILE}</div></div>
        <div class="d-nom"><small>NÉO TRADING · DESK À DEUX IA</small>
          <h1><span class="f">FABLE 5.2</span><span class="x">×</span><span class="o">OPUS 5.5</span></h1>
          <small style="color:#6f8fa3">ANTHROPIC · CRYPTOS + ACTIONS</small></div>
        <div class="d-badge-simu" data-aide="simulation">SIMULATION<small>argent fictif</small></div>
        <div class="d-chiffre" data-aide="desk_sync"><small>SYNC</small><b id="d-sync">—</b></div>
        <div class="d-chiffre" data-aide="desk_kelly"><small>KELLY f*</small><b id="d-kelly">—</b></div>
        <div class="d-chiffre" data-aide="desk_cout"><small>IA AUJOURD'HUI</small><b id="d-cout">—</b></div>
        <div class="d-chiffre"><small>BOURSES</small><b id="d-bourses" style="font-size:11.5px">—</b></div>
        <div class="d-boutons">
          <button class="d-bouton" id="d-marche" type="button">▶ Démarrer</button>
          <button class="d-bouton" id="d-maintenant" type="button" title="Fable analyse et décide tout de suite (appel payant, ≈ 0,04 $)">⚡ Décider</button>
          <button class="d-bouton" id="d-bouton-reglages" type="button">⚙ Réglages</button>
        </div>
        <div id="d-horloge"></div>
      </header>
      <div id="d-bandeau" class="d-bloc"></div>
      <div id="d-bandeau-actions" class="d-bloc"></div>
      <div id="d-compte" class="d-bloc">
        <div class="d-titre">Compte papier <span class="d-droite" id="d-perf"></span></div>
        <div id="d-valeur">—</div>
        <div class="d-ligne"><span id="d-depart"></span><span id="d-ouvert"></span></div>
        <div class="d-stats">
          <div><small>OPÉRATIONS</small><b id="d-nb">—</b><small id="d-nb-detail"></small></div>
          <div data-aide="desk_reussite"><small>RÉUSSITE</small><b id="d-reussite">—</b></div>
          <div><small>GAGNÉES / PERDUES</small><b id="d-gp">—</b></div>
          <div data-aide="desk_recul"><small>PIRE RECUL</small><b id="d-recul" class="d-baisse">—</b></div>
        </div>
        <div class="d-ligne" id="d-classes"></div>
        <div id="d-portefeuille"></div>
      </div>
      <div id="d-courbe" class="d-bloc"><div class="d-titre">Courbe du capital <span class="d-droite" id="d-courbe-info"></span></div><canvas></canvas></div>
      <div id="d-coeur" class="d-bloc">
        <div class="d-entete-coeur" style="left:14px">◆ FABLE 5.2 · ANNEAU D'ONDES<br><small id="d-prix-fable"></small></div>
        <div class="d-entete-coeur" style="left:50%;transform:translateX(-50%);text-align:center" data-aide="desk_etat">CŒUR « QUANTIQUE »<br><span id="d-psi" style="font-size:13px;color:#e9fbff"></span></div>
        <div class="d-entete-coeur" style="right:14px;text-align:right">OPUS 5.5 · ORBITE <span id="d-orbite-classe">DES CRYPTOS</span> ◆<br><small id="d-prix-opus"></small></div>
        <canvas></canvas>
        <div class="d-etiquette" id="d-et-fable"></div>
        <div class="d-etiquette" id="d-et-coeur"></div>
        <div class="d-etiquette" id="d-et-opus"></div>
      </div>
      <div class="d-bloc d-prix" id="d-prix-1"><div class="d-titre"></div><canvas></canvas></div>
      <div class="d-bloc d-prix" id="d-prix-2"><div class="d-titre"></div><canvas></canvas></div>
      <div id="d-circuit" class="d-bloc"><div class="d-titre" data-aide="desk_circuit">Circuit des signaux · poids calibrés <span class="d-droite" id="d-calib"></span></div><canvas></canvas></div>
      <div id="d-proba" class="d-bloc"><div class="d-titre" data-aide="desk_etat">Probabilité |ψ|² <span class="d-droite" id="d-mesure">mesure…</span></div><canvas></canvas></div>
      <div id="d-mc" class="d-bloc"><div class="d-titre" data-aide="desk_mc">Monte-Carlo · 80 tirages <span class="d-droite" id="d-mc-p"></span></div><canvas></canvas></div>
      <div id="d-fills" class="d-bloc"><div class="d-titre">Opérations · papier <span class="d-droite">LONG ⇄ SHORT · survol = la raison</span></div><div id="d-fills-liste"></div></div>
      <div id="d-trace" class="d-bloc"><div class="d-titre">Liaison des agents · trace <span class="d-droite" id="d-trace-info"></span></div><div id="d-trace-liste"></div></div>
      <div id="d-classement" class="d-bloc"><div class="d-titre" data-aide="desk_classement">Vue d'ensemble · deux desks en parallèle, un seul compte <span class="d-droite" id="d-classement-info"></span></div><div id="d-desks"></div><div id="d-classement-liste"></div></div>
      <div id="d-fantomes" class="d-bloc"><div class="d-titre" data-aide="desk_fantome">Le veto d'Opus · opérations fantômes <span class="d-droite" id="d-fantomes-info"></span></div><div id="d-fantomes-liste" class="d-liste"></div></div>
      <div id="d-lecons" class="d-bloc"><div class="d-titre" data-aide="desk_lecons">Leçons tirées · Claude Haiku <span class="d-droite" id="d-lecons-info"></span></div><div id="d-lecons-liste" class="d-liste"></div></div>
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
          <label class="case"><input type="checkbox" data-c="actions_actives"> Acheter aussi des actions</label>
          <label class="case"><input type="checkbox" data-c="veille_web"> Chercher les actualités sur le web (Sonnet)</label>
          <label class="large">Actions suivies (symboles Yahoo, séparés par des virgules — ex. AAPL, MC.PA)<input type="text" id="d-actions"></label>
          <label>Capital de départ ($)<input type="number" id="d-capital" min="100" step="100"></label>
        </div>
        <p id="d-cout-info"></p>
        <p>Les signaux, la calibration et le Monte-Carlo sont gratuits (données publiques de Binance et Yahoo Finance).
          Seules les décisions appellent les IA : Fable 5.2 décide, Opus 5.5 vérifie — et seulement quand un signal est assez net.</p>
        <div class="d-boutons"><button class="d-bouton" id="d-zero" type="button">↺ Remettre le compte à zéro</button>
          <button class="d-bouton" id="d-fermer-reglages" type="button">Fermer</button></div>
      </div>`;
    document.body.appendChild(zone);

    el("d-marche").onclick = async () => {
      if (!D) return;
      const actif = !D.reglages.actif;
      if (actif && !confirm("Démarrer le desk ? Fable 5.2 et Opus 5.5 décideront seuls (argent fictif). " +
        `Au plus ${D.reglages.appels_max_jour} décisions par jour, environ 0,15 à 0,30 $ chacune (recherche web comprise).`)) return;
      await envoyer("/trading/desk/reglages", { actif });
      charger();
    };
    el("d-maintenant").onclick = async () => {
      el("d-maintenant").disabled = true;
      const r = await envoyer("/trading/desk/maintenant", {});
      toast(r && r.lance ? "Fable 5.2 analyse tous les actifs… (30 s à 1 min)" : "Une analyse est déjà en cours.");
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
      if (!corps) return;
      await envoyer("/trading/desk/reglages", corps);
      if (corps.actions !== undefined) toast("Liste d'actions enregistrée : analyse au prochain passage (quelques minutes).");
      charger();
    });
    el("d-zero").onclick = async () => {
      const capital = Number(el("d-capital").value) || undefined;
      if (!confirm(`Remettre le compte du desk à zéro avec ${dollars(capital || D.reglages.capital_depart, 0)} ? ` +
        "Les opérations passées seront effacées (ce que le desk a appris est gardé).")) return;
      await envoyer("/trading/desk/zero", { capital });
      charger();
    };
    el("d-fills-liste").addEventListener("click", async (e) => {
      const id = e.target.dataset.fermer;
      if (!id || !confirm("Fermer cette position maintenant, au prix du marché ?")) return;
      await envoyer("/trading/desk/fermer/" + id, {});
      charger();
    });
    for (const id of ["d-bandeau", "d-bandeau-actions"]) el(id).addEventListener("click", (e) => {
      const p = e.target.closest("[data-sym]");
      if (!p || !D) return;
      D.focus = p.dataset.sym;
      choixManuel = { sym: p.dataset.sym, t: Date.now() };
      rendre();
    });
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
    if (choixManuel && Date.now() - choixManuel.t < 120000) D.focus = choixManuel.sym;
    rendre();
  }

  const piece = (sym) => (D && D.pieces.find((p) => p.symbole === sym)) || {};
  const classeFocus = () => piece(D.focus).classe || "crypto";
  function second() {
    const autre = D.positions.find((p) => p.symbole !== D.focus);
    if (autre) return autre.symbole;
    return classeFocus() === "action" ? (D.focus === "BTCUSDT" ? "ETHUSDT" : "BTCUSDT") :
      (D.pieces.find((p) => p.classe === "action" && p.p_long != null)?.symbole || (D.focus === "BTCUSDT" ? "ETHUSDT" : "BTCUSDT"));
  }

  // ------------------------------------------------------------------ rendu (texte) -------------------------
  function bandeau(pieces, vide) {
    if (!pieces.length) return `<div class="d-gris" style="padding:8px 12px">${vide}</div>`;
    return pieces.map((p) => {
      const v = p.var24, n = libelle(p);
      const pos = D.positions.find((x) => x.symbole === p.symbole);
      return `<div class="d-piece${p.symbole === D.focus ? " focus" : ""}${pos ? " en-position" : ""}" data-sym="${p.symbole}" title="${esc(p.nom || p.symbole)}${p.horaire ? " · " + esc(p.horaire) : ""}">
        <div class="pastille" style="background:${couleur(p)}">${n.slice(0, 4)}</div>
        <b>${n}<em class="${v >= 0 ? "d-hausse" : "d-baisse"}" style="font-style:normal;font-weight:400">${v == null ? "" : (v >= 0 ? "+" : "") + v.toFixed(2) + "%"}</em></b>
        <span>${prixTxt(p.prix)}<canvas data-mini="${p.symbole}"></canvas></span></div>`;
    }).join("");
  }

  function rendre() {
    if (!D) return;
    const c = D.compte, r = D.reglages, f = piece(D.focus);
    // en-tête
    const marche = el("d-marche");
    marche.textContent = r.actif ? "EN MARCHE · pause" : "▶ Démarrer";
    marche.classList.toggle("marche", r.actif);
    el("d-maintenant").disabled = D.en_cours;
    el("d-maintenant").textContent = D.en_cours ? "… analyse" : "⚡ Décider";
    const ps = D.pieces.filter((p) => p.classe === "crypto" && p.p_long != null);
    const sync = ps.length ? Math.abs(ps.reduce((s, p) => s + (p.p_long - 0.5) * 2, 0) / ps.length) : null;
    el("d-sync").textContent = sync == null ? "—" : (1 - Math.min(1, sync)).toFixed(2);
    el("d-kelly").textContent = f.mc ? Math.max(0, f.mc.kelly * r.kelly_fraction).toFixed(3) : "—";
    el("d-cout").textContent = `${D.appels.n}/${r.appels_max_jour} · ${dollars(D.appels.cout, 2)}`;
    const b = D.bourses;
    el("d-bourses").innerHTML = `<span class="${b.newyork[0] ? "d-hausse" : "d-gris"}" title="${esc(b.newyork[1])}">● NY</span> ` +
      `<span class="${b.paris[0] ? "d-hausse" : "d-gris"}" title="${esc(b.paris[1])}">● PARIS</span>`;
    // bandeaux
    el("d-bandeau").innerHTML = `<div class="d-rubrique">CRYPTOS<small>24 h/24</small></div>` +
      bandeau(D.pieces.filter((p) => p.classe === "crypto"), "");
    el("d-bandeau-actions").innerHTML = `<div class="d-rubrique" data-aide="desk_actions">ACTIONS<small>achat seul</small></div>` +
      bandeau(D.pieces.filter((p) => p.classe === "action"), r.actions_actives ? "Aucune action suivie : ajoute-en dans ⚙ Réglages." : "Achat d'actions désactivé dans ⚙ Réglages.");
    document.querySelectorAll("#desk canvas[data-mini]").forEach((cv) => miniCourbe(cv, piece(cv.dataset.mini).mini));
    const gainPos = (p) => (p.sens === "long" ? 1 : -1) * ((p.prix || p.entree) - p.entree) / p.entree * p.notionnel;
    const quantite = (p) => {
      const q = p.notionnel / p.entree;
      return q >= 100 ? Math.round(q).toLocaleString("fr-FR") : q.toLocaleString("fr-FR", { maximumSignificantDigits: 4 });
    };
    // compte
    const perf = c.valeur - c.depart;
    el("d-valeur").textContent = dollars(c.valeur);
    el("d-valeur").className = perf < 0 ? "d-baisse" : "";
    el("d-perf").innerHTML = `<span class="${perf >= 0 ? "d-hausse" : "d-baisse"}">${signe(perf)} (${(perf / c.depart * 100).toFixed(2)} %)</span>`;
    el("d-depart").innerHTML = `DÉPART ${dollars(c.depart, 0)} → ${dollars(c.sommet, 0)} <span class="d-gris">(sommet)</span>`;
    el("d-ouvert").innerHTML = `EN COURS <b class="${c.ouvert >= 0 ? "d-hausse" : "d-baisse"}">${signe(c.ouvert)}</b>`;
    el("d-nb").textContent = c.operations + D.positions.length;
    el("d-nb-detail").textContent = `${D.positions.length} en cours · ${c.operations} finie${c.operations > 1 ? "s" : ""}`;
    // portefeuille : ce qu'on détient maintenant
    el("d-portefeuille").innerHTML = D.positions.length
      ? `<div class="d-titre">Portefeuille · ${D.positions.length} position${D.positions.length > 1 ? "s" : ""} <span class="d-droite">cash ${dollars(c.cash, 0)}</span></div>` +
        D.positions.map((p) => {
          const px = p.prix || p.entree, g = gainPos(p);
          return `<div class="d-pf-ligne" title="${esc(p.raison)}"><b>${esc(libelle(p))}</b>
            <span>${quantite(p)} ${p.classe === "action" ? "action" + (p.notionnel / p.entree >= 2 ? "s" : "") : esc(court(p.symbole))}</span>
            <span class="d-gris">${p.classe === "action" ? "achat" : p.sens + " " + p.levier + "x"} · ${prixTxt(p.entree)} → ${prixTxt(px)}</span>
            <span>${dollars(p.marge + g, 0)}</span><span class="${g >= 0 ? "d-hausse" : "d-baisse"}">${signe(g)}</span></div>`;
        }).join("")
      : `<div class="d-gris" style="padding:6px 14px 0;font-size:11px">Rien en portefeuille pour l'instant · cash ${dollars(c.cash, 0)}</div>`;
    el("d-reussite").textContent = c.reussite == null ? "—" : (c.reussite * 100).toFixed(1) + " %";
    el("d-gp").textContent = `${c.gagnes} / ${c.perdus}`;
    el("d-recul").textContent = "-" + dollars(Math.abs(c.pire_recul), 0);
    const pc = c.par_classe;
    const classeTxt = (cl, nom) => {
      const x = pc[cl], enCours = D.positions.filter((p) => p.classe === cl).length;
      return `<span title="${enCours} en cours ; ${x.gagnes} gagnée(s) sur ${x.n} terminée(s) ; gain des terminées">${nom} · ${enCours} en cours · ` +
        `${x.gagnes}/${x.n} gagnées <b class="${x.total >= 0 ? "d-hausse" : "d-baisse"}">${signe(x.total, 0)}</b></span>`;
    };
    el("d-classes").innerHTML = `${classeTxt("crypto", "CRYPTOS")}
      ${classeTxt("action", "ACTIONS")}
      <span class="d-gris">financement ${signe(-c.frais_financement, 0)}</span>
      <span data-aide="desk_brier">BRIER ${D.brier ? `Fable ${D.brier.fable.toFixed(3)} · MC ${D.brier.mc.toFixed(3)}` : "—"}</span>`;
    // étiquettes du cœur
    const dernier = (qui) => [...D.trace].reverse().find((l) => l.qui === qui);
    const df = dernier("fable"), dopus = dernier("opus");
    el("d-et-fable").innerHTML = `<b>FABLE 5.2</b>${esc(df ? df.texte.slice(0, 80) : "en attente")}`;
    el("d-et-opus").innerHTML = `<b>OPUS 5.5</b>${esc(dopus ? dopus.texte.slice(0, 80) : "en attente")}`;
    el("d-et-coeur").innerHTML = `<b>${D.en_cours ? "SUPERPOSITION" : r.actif ? "VEILLE ACTIVE" : "DESK EN PAUSE"}</b>${D.en_cours ? "ANALYSE" : "FOCUS"} ${esc(f.nom || court(D.focus))}…`;
    el("d-orbite-classe").textContent = classeFocus() === "action" ? "DES ACTIONS" : "DES CRYPTOS";
    const m = D.modeles;
    el("d-prix-fable").textContent = `${m.decideur.id} · ${m.decideur.prix[0]} $ entrée · ${m.decideur.prix[1]} $ sortie / 1M`;
    el("d-prix-opus").textContent = `${m.verificateur.id} · ${m.verificateur.prix[0]} $ · ${m.verificateur.prix[1]} $ / 1M`;
    el("d-psi").textContent = f.alpha != null ? `|ψ⟩ = ${f.alpha.toFixed(2)}|L⟩ + ${f.beta.toFixed(2)}|S⟩` : "|ψ⟩ = α|L⟩ + β|S⟩";
    el("d-mc-p").innerHTML = f.mc ? `<span class="${f.mc.kelly > 0 ? "d-hausse" : "d-baisse"}">P ${(f.mc.p * 100).toFixed(0)} %</span> · ${f.sens} ${esc(libelle(f))}` : "";
    el("d-calib").textContent = D.calibration_t ? "calibré " + jourHeure(D.calibration_t) : "calibration en cours…";
    el("d-courbe-info").innerHTML = c.pire_recul < 0 ? `<span class="d-baisse">▼ RECUL MAX ${signe(c.pire_recul, 0)}</span>` : "";
    // opérations (ouvertes puis closes)
    const nomPos = (p) => `<span style="color:${couleur(p)}">●</span> ${esc(libelle(p))}`;
    const lignes = D.positions.map((p) => {
      const g = gainPos(p);
      return `<div class="d-fill ${g >= 0 ? "gagne" : "perdu"}" title="${esc(p.raison)}"><span class="motif OUVERT">OUVERT</span>
        <b>${nomPos(p)}</b>
        <span class="${p.sens === "long" ? "d-hausse" : "d-baisse"}">${p.classe === "action" ? "achat" : p.sens + " " + p.levier + "x"} · ${quantite(p)}${p.suiveur ? ' <span data-aide="desk_suiveur" title="stop suiveur actif">🛡</span>' : ""}</span>
        <span>${prixTxt(p.entree)} → ${prixTxt(p.prix)}</span><span class="gain ${g >= 0 ? "d-hausse" : "d-baisse"}">${signe(g)}</span>
        <button data-fermer="${p.id}" title="Fermer maintenant">✕</button></div>`;
    }).concat(D.fills.map((x) => `<div class="d-fill ${x.gain >= 0 ? "gagne" : "perdu"}" title="${esc(x.raison)}">
        <span class="motif ${x.motif}">${x.motif === "OBJECTIF" ? "TP" : x.motif === "STOP" ? (x.suiveur ? "SL 🛡" : "SL") : x.motif}</span>
        <b>${nomPos(x)}</b>
        <span class="${x.sens === "long" ? "d-hausse" : "d-baisse"}">${x.classe === "action" ? "achat" : x.sens + " " + x.levier + "x"}</span>
        <span>${prixTxt(x.entree)} → ${prixTxt(x.sortie)}</span><span class="gain ${x.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(x.gain)}</span><span></span></div>`));
    el("d-fills-liste").innerHTML = lignes.join("") || `<div class="d-gris" style="padding:14px">Aucune opération pour l'instant. Démarre le desk ou clique sur ⚡ Décider.</div>`;
    // trace
    const liste = el("d-trace-liste");
    const enBas = liste.scrollTop + liste.clientHeight >= liste.scrollHeight - 20;
    liste.innerHTML = D.trace.map((l) => `<div class="d-trace-ligne ${l.qui}"><span class="d-gris">${heure(l.t)}</span>
      <span class="qui">${{ fable: "fable", opus: "opus", coeur: "cœur", exec: "ordre", veille: "veille" }[l.qui] || l.qui}${l.desk ? `<small class="d-tag-desk ${l.desk}">${l.desk === "crypto" ? "crypto" : "actions"}</small>` : ""}</span><span class="texte">${esc(l.texte)}</span></div>`).join("");
    if (enBas) liste.scrollTop = liste.scrollHeight;
    const desks = D.desks || {};
    el("d-desks").innerHTML = [["crypto", "DESK CRYPTOS", "24 h/24 · long ou short"], ["action", "DESK ACTIONS", "heures de Bourse · achat seul"]].map(([k, titre, sous]) => {
      const d = desks[k] || {};
      return `<div class="d-desk ${d.en_cours ? "actif" : ""}"><b>${d.en_cours ? "◉" : "○"} ${titre}</b> <span class="d-gris">${sous} · ${d.positions || 0}/${r.positions_max} positions</span>
        <div>${d.en_cours ? "analyse en cours…" : esc(d.balayage ? d.balayage.texte : "en attente du premier balayage")}${d.balayage && !d.en_cours ? ` <span class="d-gris">(${heure(d.balayage.t)})</span>` : ""}</div></div>`;
    }).join("");
    const cl = D.classement;
    el("d-classement-info").textContent = cl ? `${cl.liste.length} actifs · vérifiés à ${heure(cl.t)} · cryptos chaque minute, actions toutes les 5 min` : "premier balayage…";
    el("d-classement-liste").innerHTML = cl ? cl.liste.map((c, i) => `<div class="d-rang ${c.code}" title="${esc(c.nom)} : ${esc(c.statut)} · P(hausse) ${(c.p_long * 100).toFixed(0)} % · Kelly ${c.kelly >= 0 ? "+" : ""}${c.kelly.toFixed(3)}">
        <span class="d-gris">${i + 1}</span><b>${esc(libelle(c))}</b>
        <span class="${c.sens === "long" ? "d-hausse" : "d-baisse"}">${c.sens === "long" ? "▲" : "▼"} ${(c.mc * 100).toFixed(0)} %</span>
        <small>${esc(c.statut)}</small></div>`).join("") : "";
    el("d-trace-info").textContent = D.derniere_analyse ? "analyse " + heure(D.derniere_analyse) : "";
    // fantômes
    const o = D.ombres;
    el("d-fantomes-info").innerHTML = o.n ? `${o.gagnes}/${o.n} auraient gagné · <span class="${o.total >= 0 ? "d-baisse" : "d-hausse"}">${signe(o.total, 0)}</span>` : (o.en_cours ? `${o.en_cours} en cours` : "");
    el("d-fantomes-liste").innerHTML = (o.n ? `<div class="d-verdict">${o.total < 0 ? `Les refus ont <b class="d-hausse">évité ${dollars(-o.total, 0)} de pertes</b> : le veto protège le compte.`
        : `Les refus ont <b class="d-baisse">laissé passer ${dollars(o.total, 0)} de gains</b> : le desk est peut-être trop prudent (baisse le « score mini d'Opus »).`}</div>` : "") +
      (o.dernieres.map((x) => `<div class="d-mini-ligne"><span class="d-gris">${jourHeure(x.ferme_le)}</span><b>${esc(libelle(x))}</b>
        <span>${x.sens} · ${esc(x.pourquoi)}</span><span class="${x.gain >= 0 ? "d-hausse" : "d-baisse"}">${signe(x.gain)}</span></div>`).join("")
        || `<div class="d-gris" style="padding:8px 2px">${o.en_cours ? o.en_cours + " opération(s) refusée(s) suivie(s) en ce moment…" : "Aucune opération refusée pour l'instant."}</div>`);
    // leçons
    el("d-lecons-info").textContent = D.lecons.length ? D.lecons.length + " récentes" : "";
    el("d-lecons-liste").innerHTML = D.lecons.map((l) => `<div class="d-mini-ligne lecon"><span class="d-gris">${jourHeure(l.t)}</span>
      <b class="${l.gain >= 0 ? "d-hausse" : "d-baisse"}">${esc(court(l.symbole))}</b><span>${esc(l.texte)}</span></div>`).join("")
      || `<div class="d-gris" style="padding:8px 2px">Une leçon s'écrira après chaque opération close.</div>`;
    // réglages
    document.querySelectorAll("#d-reglages [data-r]").forEach((i) => { if (document.activeElement !== i) i.value = r[i.dataset.r]; });
    document.querySelectorAll("#d-reglages [data-c]").forEach((i) => (i.checked = !!r[i.dataset.c]));
    if (document.activeElement !== el("d-actions")) el("d-actions").value = (r.actions || []).join(", ");
    if (document.activeElement !== el("d-capital")) el("d-capital").value = r.capital_depart;
    el("d-cout-info").textContent = `Aujourd'hui : ${D.appels.n} décision(s) sur ${r.appels_max_jour}, coût des IA ≈ ${dollars(D.appels.cout, 3)}.`;
    // graphiques de prix
    titrePrix("d-prix-1", D.focus);
    titrePrix("d-prix-2", second());
    dessinerStatiques();
  }

  function titrePrix(id, sym) {
    const p = piece(sym), pos = D.positions.find((x) => x.symbole === sym);
    const zone = el(id);
    zone.dataset.sym = sym;
    const titre = p.classe === "action" ? `${esc(libelle(p))} <span class="d-gris" style="font-size:11px">${esc(p.nom || "")}</span>` : `${court(sym)}-PERP`;
    zone.querySelector(".d-titre").innerHTML = `<span style="color:${couleur(p)}">●</span> <b>${titre}</b>
      <b>${prixTxt(p.prix)}</b><span class="${p.var24 >= 0 ? "d-hausse" : "d-baisse"}">${p.var24 == null ? "" : (p.var24 >= 0 ? "+" : "") + p.var24.toFixed(2) + (p.classe === "action" ? " % jour" : " % 24 h")}</span>
      <span class="d-droite">${pos ? `<span class="${pos.sens === "long" ? "d-hausse" : "d-baisse"}">● ${pos.classe === "action" ? "ACHETÉ" : pos.sens.toUpperCase() + " " + pos.levier + "x"}${pos.suiveur ? " 🛡" : ""}</span>`
        : p.p_long != null ? `P(hausse) ${(p.p_long * 100).toFixed(0)} %` : ""}${p.classe === "action" ? ` · bougies 1 h · ${esc(p.horaire || "")}` : " · bougies 5 min"}</span>`;
    const cache = bougiesCache[sym];
    if (!cache || Date.now() - cache.t > 60000) {
      bougiesCache[sym] = { t: Date.now(), donnees: cache?.donnees };
      fetch("/trading/desk/bougies/" + encodeURIComponent(sym)).then((r) => r.json()).then((d) => {
        if (Array.isArray(d)) { bougiesCache[sym].donnees = d; dessinerStatiques(); }
      }).catch(() => {});
    }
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

  function miniCourbe(cv, serie) {
    if (!serie || serie.length < 2) return;
    const { ctx, l, h } = toile(cv);
    const s = serie.slice(-48), mn = Math.min(...s), mx = Math.max(...s);
    ctx.strokeStyle = s[s.length - 1] >= s[0] ? COUL.long : COUL.short;
    ctx.lineWidth = 1;
    ctx.beginPath();
    s.forEach((v, i) => { const x = i / (s.length - 1) * l, y = h - 1 - (v - mn) / ((mx - mn) || 1) * (h - 2); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
    ctx.stroke();
  }

  function dessinerStatiques() {
    if (!D) return;
    dessinerCourbe();
    dessinerPrix(el("d-prix-1"));
    dessinerPrix(el("d-prix-2"));
  }

  function dessinerCourbe() {
    const { ctx, l, h } = toile(el("d-courbe").querySelector("canvas"));
    const pts = D.courbe;
    if (pts.length < 2) {
      ctx.fillStyle = COUL.gris; ctx.font = "12px Consolas"; ctx.fillText("La courbe se dessine minute après minute.", 14, h / 2);
      return;
    }
    const vs = pts.map((p) => p[1]), mn = Math.min(...vs), mx = Math.max(...vs), marge = (mx - mn) * 0.1 || 1;
    const X = (i) => 12 + i / (pts.length - 1) * (l - 70), Y = (v) => 10 + (1 - (v - mn + marge) / (mx - mn + 2 * marge)) * (h - 24);
    ctx.font = "10px Consolas"; ctx.fillStyle = COUL.gris; ctx.textAlign = "right";
    for (let k = 0; k <= 3; k++) {
      const v = mn - marge + (mx - mn + 2 * marge) * k / 3;
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(12, Y(v)); ctx.lineTo(l - 58, Y(v)); ctx.stroke();
      ctx.fillText(v >= 10000 ? (v / 1000).toFixed(1) + "k" : v.toFixed(0), l - 6, Y(v) + 3);
    }
    // ligne du capital de départ
    if (D.compte.depart >= mn - marge && D.compte.depart <= mx + marge) {
      ctx.setLineDash([2, 5]); ctx.strokeStyle = "rgba(233, 251, 255, 0.3)";
      ctx.beginPath(); ctx.moveTo(12, Y(D.compte.depart)); ctx.lineTo(l - 58, Y(D.compte.depart)); ctx.stroke(); ctx.setLineDash([]);
    }
    let sommet = vs[0];
    ctx.fillStyle = "rgba(255, 92, 122, 0.18)";
    for (let i = 1; i < pts.length; i++) {
      sommet = Math.max(sommet, vs[i]);
      if (vs[i] < sommet) ctx.fillRect(X(i - 1), Y(sommet), X(i) - X(i - 1) + 0.5, Y(vs[i]) - Y(sommet));
    }
    const g = ctx.createLinearGradient(0, 0, l, 0);
    g.addColorStop(0, "#1f8f6a"); g.addColorStop(1, COUL.long);
    ctx.strokeStyle = g; ctx.lineWidth = 1.6; ctx.shadowColor = COUL.long; ctx.shadowBlur = 8;
    ctx.beginPath(); vs.forEach((v, i) => (i ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v)))); ctx.stroke();
    ctx.shadowBlur = 0;
    ctx.fillStyle = "#fff"; ctx.beginPath(); ctx.arc(X(pts.length - 1), Y(vs[vs.length - 1]), 3, 0, 7); ctx.fill();
  }

  function dessinerPrix(zone) {
    const sym = zone.dataset.sym, b = bougiesCache[sym]?.donnees;
    const { ctx, l, h } = toile(zone.querySelector("canvas"));
    if (!b || b.length < 5) { ctx.fillStyle = COUL.gris; ctx.font = "12px Consolas"; ctx.fillText("Chargement des bougies…", 14, h / 2); return; }
    const pos = D.positions.find((p) => p.symbole === sym);
    const vol = b.map((x) => x.v), vmax = Math.max(...vol) || 1;
    let mn = Math.min(...b.map((x) => x.l)), mx = Math.max(...b.map((x) => x.h));
    if (pos) { mn = Math.min(mn, pos.sl, pos.tp); mx = Math.max(mx, pos.sl, pos.tp); }
    const bas = h - 34, droite = l - 70, pas = droite / b.length;
    const Y = (v) => 14 + (1 - (v - mn) / ((mx - mn) || 1)) * (bas - 20);
    ctx.font = "10px Consolas"; ctx.textAlign = "right";
    for (let k = 0; k <= 4; k++) {
      const v = mn + (mx - mn) * k / 4;
      ctx.strokeStyle = COUL.grille; ctx.beginPath(); ctx.moveTo(0, Y(v)); ctx.lineTo(droite, Y(v)); ctx.stroke();
      ctx.fillStyle = COUL.gris; ctx.fillText(prixTxt(v).replace("$", ""), l - 4, Y(v) + 3);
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
      ctx.fillStyle = plein ? coul : "rgba(4, 10, 18, 0.9)"; ctx.fillRect(droite + 2, Y(v) - 8, 66, 16);
      ctx.strokeRect(droite + 2, Y(v) - 8, 66, 16);
      ctx.fillStyle = plein ? "#04121c" : coul; ctx.textAlign = "center"; ctx.fillText(texte, droite + 35, Y(v) + 4);
    };
    if (pos) {
      etiquette(pos.entree, "ENTRÉE", "#e9fbff");
      etiquette(pos.tp, "TP", COUL.long);
      etiquette(pos.sl, pos.suiveur ? "SL 🛡" : "SL", COUL.short);
      const g = (pos.sens === "long" ? 1 : -1) * ((pos.prix || pos.entree) - pos.entree) / pos.entree * pos.notionnel;
      ctx.font = "bold 11px Consolas"; ctx.fillStyle = g >= 0 ? COUL.long : COUL.short; ctx.textAlign = "left";
      ctx.fillText(`${pos.classe === "action" ? "ACHETÉ" : pos.sens.toUpperCase() + " " + pos.levier + "x"}  ${signe(g)}`, 8, h - 40);
    }
    const der = b[b.length - 1].c;
    etiquette(der, prixTxt(der).replace("$", ""), der >= b[0].c ? COUL.long : COUL.short, true);
    ctx.textAlign = "left";
  }

  // ------------------------------------------------------------------ dessins animés ------------------------
  function animer(maintenant) {
    if (!document.hidden && D) {
      const t = (maintenant - t0) / 1000;
      dessinerCoeur(t);
      dessinerCircuit(t);
      dessinerProba(t);
      dessinerMC(t);
    }
    setTimeout(() => requestAnimationFrame(animer), 33);       // ~30 images/s : reste léger
  }

  function activite(qui) {
    const l = [...D.trace].reverse().find((x) => x.qui === qui);
    const recent = l ? Math.max(0, 1 - (Date.now() / 1000 - l.t) / 90) : 0;
    return Math.min(1, (D.en_cours ? 0.6 : 0.15) + recent);
  }

  function dessinerCoeur(t) {
    const { ctx, l, h } = toile(el("d-coeur").querySelector("canvas"));
    const f = piece(D.focus), cy = h * 0.5;
    const ax = l * 0.2, bx = l * 0.5, cx = l * 0.8, R = Math.min(h * 0.3, l * 0.14), cyO = cy - h * 0.04;
    const aF = activite("fable"), aO = activite("opus");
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
    boite(ctx, -R * 0.05, -R * 1.18, `α ${f.alpha?.toFixed(2) ?? "—"}`, COUL.fable);
    boite(ctx, -R * 0.05, R * 1.22, `β ${f.beta?.toFixed(2) ?? "—"}`, COUL.fable);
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
    boite(ctx, 0, rc + 18, f.classe === "action" ? "ÉVITER" : "SHORT", COUL.short, p < 0.5);
    ctx.restore();

    // Opus : sphère en fil de fer + orbite des actifs de la même famille que l'actif suivi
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
    const orbite = D.pieces.filter((x) => x.classe === (f.classe || "crypto"));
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
      const x = Math.cos(a) * ro, y = Math.sin(a) * ro, focus = pc.symbole === D.focus;
      const enPos = D.positions.some((q) => q.symbole === pc.symbole);
      ctx.fillStyle = "#04121c"; ctx.strokeStyle = couleur(pc); ctx.lineWidth = focus || enPos ? 2.5 : 1.2;
      if (focus) { ctx.shadowColor = couleur(pc); ctx.shadowBlur = 14; }
      ctx.beginPath(); ctx.arc(x, y, focus ? 15 : 12, 0, 7); ctx.fill(); ctx.stroke(); ctx.shadowBlur = 0; ctx.lineWidth = 1;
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

  function dessinerCircuit(t) {
    const { ctx, l, h } = toile(el("d-circuit").querySelector("canvas"));
    const f = piece(D.focus), s = f.signaux || {}, cl = f.classe || "crypto";
    const noms = D.signaux[cl], poids = D.poids[cl] || {};
    const gauche = 112, pasY = (h - 16) / noms.length;
    const portes = ["H", "Ry", "Rz", "T", "X", "Ry", "Rz", "S"];
    ctx.font = "10.5px Consolas";
    noms.forEach((n, i) => {
      const y = 12 + pasY * (i + 0.5), brut = s[n] ?? 0, pw = poids[n] || { signe: 1, poids: 0.2 };
      const v = brut * pw.signe;                         // la valeur telle qu'elle compte (sens calibré)
      ctx.fillStyle = "#cfe9f6"; ctx.textAlign = "left"; ctx.fillText(NOMS_SIGNAUX[n] || n, 4, y + 4);
      if (pw.signe < 0) { ctx.fillStyle = COUL.fable; ctx.fillText("↺", 72, y + 4); }
      ctx.fillStyle = "rgba(169, 139, 255, 0.25)"; ctx.fillRect(84, y - 3, 22, 6);
      ctx.fillStyle = COUL.core; ctx.fillRect(84, y - 3, Math.min(22, pw.poids * 55), 6);
      ctx.strokeStyle = "rgba(207, 233, 246, 0.35)"; ctx.beginPath(); ctx.moveTo(gauche - 4, y); ctx.lineTo(l - 8, y); ctx.stroke();
      const u = (t * 0.25 + i * 0.17) % 1;
      ctx.fillStyle = v >= 0 ? COUL.long : COUL.short;
      ctx.beginPath(); ctx.arc(gauche + u * (l - gauche - 16), y, 2.2, 0, 7); ctx.fill();
      const n2 = 2 + Math.round(Math.abs(v) * 4);
      for (let k = 0; k < n2; k++) {
        const x = gauche + (k + 0.3) * (l - gauche - 50) / 6, porte = portes[(i + k) % portes.length];
        ctx.fillStyle = (k + i) % 3 === 0 ? (v >= 0 ? "rgba(47, 227, 160, 0.85)" : "rgba(255, 92, 122, 0.85)") : "rgba(95, 216, 255, 0.75)";
        ctx.fillRect(x - 9, y - 8, 18, 16);
        ctx.fillStyle = "#04121c"; ctx.textAlign = "center"; ctx.fillText(porte, x, y + 4);
      }
      ctx.strokeStyle = v >= 0 ? COUL.long : COUL.short; ctx.strokeRect(l - 46, y - 8, 40, 16);
      ctx.fillStyle = v >= 0 ? COUL.long : COUL.short; ctx.textAlign = "center"; ctx.fillText((v >= 0 ? "+" : "") + v.toFixed(2), l - 26, y + 4);
    });
    for (let i = 0; i < noms.length - 1; i++) {
      const a = (s[noms[i]] ?? 0) * (poids[noms[i]]?.signe || 1), b = (s[noms[i + 1]] ?? 0) * (poids[noms[i + 1]]?.signe || 1);
      if (a * b <= 0) continue;
      const x = gauche + ((i * 2 + 5) % 6 + 0.75) * (l - gauche - 50) / 6, y1 = 12 + pasY * (i + 0.5), y2 = y1 + pasY;
      ctx.strokeStyle = "rgba(233, 251, 255, 0.6)"; ctx.beginPath(); ctx.moveTo(x, y1); ctx.lineTo(x, y2); ctx.stroke();
      ctx.fillStyle = "#e9fbff"; ctx.beginPath(); ctx.arc(x, y1, 3, 0, 7); ctx.fill();
      ctx.beginPath(); ctx.arc(x, y2, 6, 0, 7); ctx.stroke(); ctx.beginPath(); ctx.moveTo(x - 6, y2); ctx.lineTo(x + 6, y2); ctx.stroke();
    }
  }

  function dessinerProba(t) {
    const { ctx, l, h } = toile(el("d-proba").querySelector("canvas"));
    const f = piece(D.focus), p = f.p_long ?? 0.5, n = 15;
    const binom = (k) => { let c = 1; for (let i = 0; i < k; i++) c = c * (n - i) / (i + 1); return c * p ** k * (1 - p) ** (n - k); };
    const valeurs = Array.from({ length: n + 1 }, (_, k) => binom(k)), mx = Math.max(...valeurs);
    const lg = (l - 20) / valeurs.length;
    valeurs.forEach((v, k) => {
      const bruit = 1 + Math.sin(t * 4 + k * 1.7) * 0.06;
      const hh = v / mx * (h - 34) * bruit, x = 10 + k * lg;
      ctx.fillStyle = k < n / 2 ? `rgba(255, 92, 122, ${0.4 + v / mx * 0.6})` : `rgba(95, 216, 255, ${0.4 + v / mx * 0.6})`;
      ctx.fillRect(x + 2, h - 18 - hh, lg - 4, hh);
    });
    ctx.font = "9.5px Consolas"; ctx.fillStyle = COUL.short; ctx.textAlign = "left"; ctx.fillText(f.classe === "action" ? "états BAISSE" : "états SHORT", 10, h - 5);
    ctx.fillStyle = COUL.opus; ctx.textAlign = "right"; ctx.fillText(f.classe === "action" ? "états HAUSSE" : "états LONG", l - 10, h - 5);
    el("d-mesure").textContent = "mesure" + ".".repeat(1 + Math.floor(t * 2) % 3) + ` P(hausse) ${(p * 100).toFixed(0)} %`;
  }

  function dessinerMC(t) {
    const { ctx, l, h } = toile(el("d-mc").querySelector("canvas"));
    const f = piece(D.focus), mc = f.mc;
    if (!mc) { ctx.fillStyle = COUL.gris; ctx.font = "12px Consolas"; ctx.fillText("En attente de la première analyse…", 12, h / 2); return; }
    const haut = Math.log(1 + mc.tp), bas = Math.log(1 - mc.sl), marge = (haut - bas) * 0.12;
    const Y = (v) => 8 + (1 - (v - bas + marge) / (haut - bas + 2 * marge)) * (h - 18);
    const lmax = Math.max(...mc.chemins.map((c) => c.c.length)) - 1 || 1, X = (i) => 10 + i / lmax * (l - 50);
    const visible = Math.min(1, ((t % 8) / 5));
    mc.chemins.forEach((c) => {
      ctx.strokeStyle = c.g ? "rgba(47, 227, 160, 0.35)" : "rgba(255, 92, 122, 0.3)";
      ctx.beginPath();
      const k = Math.max(2, Math.ceil(c.c.length * visible));
      c.c.slice(0, k).forEach((v, i) => (i ? ctx.lineTo(X(i), Y(v)) : ctx.moveTo(X(i), Y(v))));
      ctx.stroke();
    });
    const ligne = (v, texte, coul) => {
      ctx.setLineDash([3, 4]); ctx.strokeStyle = coul; ctx.beginPath(); ctx.moveTo(10, Y(v)); ctx.lineTo(l - 46, Y(v)); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = coul; ctx.font = "10px Consolas"; ctx.textAlign = "left"; ctx.fillText(texte, l - 42, Y(v) + 3);
    };
    ligne(haut, "TP", COUL.long); ligne(bas, "SL", COUL.short);
    ctx.fillStyle = "#cfe9f6"; ctx.font = "10px Consolas"; ctx.textAlign = "left";
    ctx.fillText(`${f.classe === "action" ? "10 jours" : "12 h"} · gain/perte ${mc.b} · Kelly ${mc.kelly >= 0 ? "+" : ""}${mc.kelly.toFixed(3)}`, 12, h - 4);
  }

  // ------------------------------------------------------------------ démarrage ----------------------------
  function horloge() {
    const d = new Date();
    el("d-horloge").innerHTML = `${d.toISOString().slice(11, 19)} UTC<small>${d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" })} chez toi · ${d.toLocaleDateString("fr-FR", { day: "numeric", month: "short" })}</small>`;
  }

  construire();
  horloge();
  setInterval(horloge, 1000);
  charger();
  setInterval(() => { if (!document.hidden) charger(); }, 5000);
  window.addEventListener("resize", dessinerStatiques);
  requestAnimationFrame(animer);
})();
