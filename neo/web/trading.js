// Néo Trading : l'interface (graphique, agents, Néo Trader IA, gestionnaire du capital, salle des agents).
// Tout est dessiné à la main (canvas), sans bibliothèque, comme le reste de Néo.
"use strict";

const $ = (id) => document.getElementById(id);
const COULEURS = { texte: "#e4e2ff", hausse: "#2fd18b", baisse: "#ff5c7a", violet: "#a98bff", cyan: "#5fd8ff", or: "#ffc65c",
                   texte2: "#a3a0c8", texte3: "#6e6b95", grille: "rgba(169, 139, 255, 0.07)", fond: "#0a0918" };
const DPR = () => window.devicePixelRatio || 1;

let etat = null;                  // la vue d'ensemble (/trading/etat)
let analyse = null;               // l'analyse de l'actif affiché
let actif = localStorage.getItem("trading-actif") || "BTCUSDT";
let calques = new Set(JSON.parse(localStorage.getItem("trading-calques") || '["ema","boll","ordres"]'));
let vueActive = "v-aujourdhui";
const enAnalyse = new Set();

// ---------------------------------------------------------------- outils -----------------------------------
async function api(url, corps) {
  const options = corps === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) };
  const r = await fetch(url, options);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.erreur || `erreur ${r.status}`);
  return d;
}
function toast(texte, duree = 3500) {
  const t = $("toast");
  t.textContent = texte;
  t.style.display = "block";
  clearTimeout(toast.minuteur);
  toast.minuteur = setTimeout(() => (t.style.display = "none"), duree);
}
const devise = () => (etat ? etat.reglages.devise : "USD");
function argent(v, dec = 0) {
  if (v === null || v === undefined || isNaN(v)) return "—";
  return v.toLocaleString("fr-FR", { minimumFractionDigits: dec, maximumFractionDigits: dec }) + " " + (devise() === "USD" ? "$" : devise());
}
function prix(v) {
  if (v === null || v === undefined || isNaN(v)) return "—";
  const a = Math.abs(v);
  const dec = a >= 1000 ? 2 : a >= 1 ? 3 : a >= 0.01 ? 5 : 8;
  return v.toLocaleString("fr-FR", { minimumFractionDigits: Math.min(dec, 2), maximumFractionDigits: dec });
}
const pct = (v, dec = 2) => (v === null || v === undefined || isNaN(v) ? "—" : (v > 0 ? "+" : "") + (v * 100).toFixed(dec).replace(".", ",") + " %");
const classe = (v) => (v > 0 ? "hausse" : v < 0 ? "baisse" : "");
const echapper = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const date = (t, avecHeure = true) => new Date(t * 1000).toLocaleString("fr-FR", avecHeure ?
  { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" } : { day: "2-digit", month: "short", year: "2-digit" });
function puce(decision) {
  if (!decision) return "";
  const c = /ACHAT/.test(decision) ? "achat" : /VENTE|ALLÉGER/.test(decision) ? "vente" : "neutre";
  const aide = DECISIONS[decision]?.[1] || "";
  return `<span class="puce ${c}" title="${aide}">${estSimple() ? decisionSimple(decision) : decision}</span>`;
}
function preparerToile(toile) {
  const r = toile.getBoundingClientRect();
  const d = DPR();
  if (toile.width !== Math.round(r.width * d) || toile.height !== Math.round(r.height * d)) {
    toile.width = Math.round(r.width * d);
    toile.height = Math.round(r.height * d);
  }
  const ctx = toile.getContext("2d");
  ctx.setTransform(d, 0, 0, d, 0, 0);
  ctx.clearRect(0, 0, r.width, r.height);
  return { ctx, l: r.width, h: r.height };
}

// ---------------------------------------------------------------- en-tête ----------------------------------
function rendreTete() {
  const pf = etat.portefeuille;
  $("t-total").textContent = argent(pf.total);
  $("t-perf").innerHTML = `<span class="${classe(pf.rendement)}">${pct(pf.rendement)}</span>`;
  $("t-cash").textContent = argent(pf.cash);
  $("t-coupe").hidden = !pf.coupe_circuit;
  const pilote = etat.reglages.pilote;
  $("t-mode").textContent = (etat.reglages.mode === "simulation" ? "SIMULATION" : "RÉEL") + (pilote ? " EN COURS" : "");
  $("t-mode").classList.toggle("en-cours", pilote);
  $("simu-lancer").textContent = pilote ? "⏸ Arrêter la simulation" : "▶ Lancer la simulation";
  $("simu-statut").textContent = pilote
    ? `En cours : Néo analyse ta liste toutes les ${etat.reglages.periode_min} min` + (etat.dernier_tour ? ` (dernier tour : ${date(etat.dernier_tour)})` : " (premier tour dans moins d'une minute)")
    : `À l'arrêt. Capital de départ : ${argent(etat.reglages.capital_initial)}.`;
  if (document.activeElement !== $("simu-capital")) $("simu-capital").value = etat.reglages.capital_initial;
  $("pilote").classList.toggle("actif", etat.reglages.pilote);
  $("pilote").title = etat.reglages.pilote
    ? `Pilote actif : un tour toutes les ${etat.reglages.periode_min} min` + (etat.dernier_tour ? ` (dernier : ${date(etat.dernier_tour)})` : "")
    : "Néo Trader IA décide et le gestionnaire du capital passe les ordres tout seul";
}
async function rendreMoteurs() {
  try {
    const m = await api("/trading/moteurs");
    const noms = { docker: "Docker", freqtrade: "Freqtrade", hummingbot: "Hummingbot", lean: "LEAN" };
    $("moteurs").innerHTML = Object.entries(noms).map(([k, n]) =>
      `<span class="moteur" title="${echapper(m[k]?.detail)}"><i class="voyant ${m[k]?.ok ? "ok" : ""}"></i>${n}</span>`).join("");
    rendreMoteurs.dernier = m;
    if (vueActive === "v-moteurs") rendreVueMoteurs();
  } catch { /* le serveur redémarre */ }
}
setInterval(() => ($("horloge").textContent = new Date().toLocaleTimeString("fr-FR")), 1000);

$("pilote").addEventListener("click", async () => {
  const actifMaintenant = !etat.reglages.pilote;
  if (actifMaintenant && !confirm(`Activer le pilote automatique ?\n\nToutes les ${etat.reglages.periode_min} minutes, Néo Trader IA analyse ta liste et le gestionnaire du capital passe les ordres (en ${etat.reglages.mode === "simulation" ? "simulation, argent fictif" : "RÉEL"}).`)) return;
  await api("/trading/reglages", { pilote: actifMaintenant });
  toast(actifMaintenant ? "Pilote automatique activé" : "Pilote automatique arrêté");
  rafraichir();
});

// Étiquette SIMULATION : petit panneau pour lancer / arrêter / remettre à zéro
$("t-mode").addEventListener("click", (e) => {
  e.stopPropagation();
  $("panneau-simu").hidden = !$("panneau-simu").hidden;
});
document.addEventListener("click", (e) => {
  if (!$("zone-simu").contains(e.target)) $("panneau-simu").hidden = true;
});
$("simu-lancer").addEventListener("click", async () => {
  const lancer = !etat.reglages.pilote;
  try {
    await api("/trading/reglages", { pilote: lancer });
    toast(lancer ? "Simulation lancée : premier tour dans moins d'une minute" : "Simulation arrêtée");
    $("panneau-simu").hidden = true;
    rafraichir();
  } catch (err) { toast(err.message); }
});
$("simu-zero").addEventListener("click", async () => {
  const capital = Number($("simu-capital").value);
  if (!(capital >= 100)) return toast("Indique un capital d'au moins 100.");
  if (!confirm(`Remettre la simulation à zéro avec ${argent(capital)} ?\n\nLes positions, ordres et la courbe simulés seront effacés.`)) return;
  try {
    await api("/trading/reglages", { reinitialiser: true, capital_initial: capital });
    toast("Simulation remise à zéro");
    rafraichir();
  } catch (err) { toast(err.message); }
});

// Mode autonome : les agents choisissent, règlent, achètent et vendent seuls
function rendreAutonome() {
  const a = etat.autonome;
  if (!a) return;
  $("bouton-auto").classList.toggle("actif", a.actif);
  $("auto-activer").textContent = a.actif ? "⏸ Arrêter le mode autonome" : "▶ Activer le mode autonome";
  const occupe = (etat.taches || []).find((t) => t.type.startsWith("autonome-"));
  $("auto-statut").textContent = occupe
    ? `En cours : ${occupe.etape}…`
    : a.actif
      ? `Actif. Prochain choix du Stratège : ${a.prochain_choix * 1000 <= Date.now() ? "imminent" : date(a.prochain_choix)} · prochaine réunion : ${a.prochaine_reunion * 1000 <= Date.now() ? "après le choix" : date(a.prochaine_reunion)}.`
      : "À l'arrêt.";
  const c = a.choix;
  $("auto-choix").textContent = c
    ? `🧭 Dernier choix du Stratège (${date(c.date)}) :\n${c.liste.join(", ")} · bougies ${c.reglages.intervalle} · tour toutes les ${Math.round(c.reglages.periode_min)} min · ${Math.round(c.reglages.max_par_actif * 100)} % max par actif · stop ${Math.round(c.reglages.stop_suiveur * 100)} %` +
      (c.retires.length ? `\nRetirés (vendus) : ${c.retires.join(", ")}` : "") + (c.explication ? `\n\n${c.explication}` : "")
    : "";
  $("auto-rapport").textContent = a.rapport ? `📰 Rapport du ${date(a.rapport.date)}\n\n${a.rapport.texte}` : "";
  for (const cle of ["max_actifs", "part_max", "reserve_mini"]) {
    const champ = $("borne-" + cle);
    if (document.activeElement !== champ) champ.value = cle === "max_actifs" ? a.bornes[cle] : Math.round(a.bornes[cle] * 100);
  }
  $("borne-debat_continu").checked = a.bornes.debat_continu;
  $("auto-verrou").textContent = `🔒 Restent à toi : la perte maximale (${Math.round(etat.reglages.drawdown_max * 100)} %, coupe-circuit qui arrête tout) et le mode simulation.`;
  $("auto-choisir").disabled = $("auto-reunion").disabled = !!occupe;
}
$("bouton-auto").addEventListener("click", (e) => {
  e.stopPropagation();
  $("panneau-auto").hidden = !$("panneau-auto").hidden;
});
document.addEventListener("click", (e) => {
  if (!$("zone-auto").contains(e.target)) $("panneau-auto").hidden = true;
});
$("auto-activer").addEventListener("click", async () => {
  const activer = !etat.autonome.actif;
  if (activer && !confirm("Activer le mode autonome ?\n\nLes agents vont choisir eux-mêmes les actifs, régler leur stratégie, acheter et vendre SANS te demander (argent fictif), et se réunir chaque jour. Ils resteront dans tes limites.")) return;
  try {
    await api("/trading/autonome", { actif: activer });
    toast(activer ? "Mode autonome activé : le Stratège fait son premier choix dans moins d'une minute" : "Mode autonome arrêté");
    rafraichir();
  } catch (err) { toast(err.message); }
});
for (const [id, quoi] of [["auto-choisir", "choix"], ["auto-reunion", "reunion"]]) {
  $(id).addEventListener("click", async () => {
    try {
      await api("/trading/autonome/maintenant", { quoi });
      toast(quoi === "choix" ? "Le Stratège parcourt le marché…" : "Réunion lancée : suis-la dans la salle des agents");
      rafraichir();
    } catch (err) { toast(err.message); }
  });
}
for (const cle of ["max_actifs", "part_max", "reserve_mini", "debat_continu"]) {
  $("borne-" + cle).addEventListener("change", async (e) => {
    const v = cle === "debat_continu" ? e.target.checked : cle === "max_actifs" ? Number(e.target.value) : Number(e.target.value) / 100;
    try {
      await api("/trading/autonome", { bornes: { [cle]: v } });
      toast("Limite enregistrée");
      rafraichir();
    } catch (err) { toast(err.message); }
  });
}

// ---------------------------------------------------------------- liste de surveillance -------------------
function analyseDe(symbole) {
  return etat?.analyses.find((a) => a.symbole === symbole && a.intervalle === etat.reglages.intervalle);
}
function rendreListe() {
  const liste = etat.reglages.liste;
  $("nb-symboles").textContent = liste.length;
  $("symboles").innerHTML = liste.map((s) => {
    const a = analyseDe(s);
    const info = infoActif(s);
    const titre = estSimple() ? `<span class="icone-actif" title="${info.explication}">${info.icone}</span>${echapper(info.nom)}<span class="code">${s}</span>` : s;
    const sous = estSimple() ? "" : echapper(info.nom === s ? "" : info.nom);
    return `<div class="symbole ${s === actif ? "actif" : ""}" data-symbole="${s}">
      <span class="nom">${titre}<button class="retirer" data-retirer="${s}" title="Ne plus suivre">✕</button></span>
      <span class="prix">${a ? prix(a.prix) : "…"}</span>
      <span class="sous">${sous} ${a ? puce(a.decision_finale || a.decision) : ""}${etat.horaires?.[s] && !etat.horaires[s][0] ? `<span class="ferme-badge" title="${etat.horaires[s][1]}">🌙 fermé</span>` : ""}</span>
      <span class="var ${classe(a?.variation_24h)}">${a ? pct(a.variation_24h) : ""}</span></div>`;
  }).join("") || `<div class="vide">Ajoute un actif ci-dessus.</div>`;
  for (const s of liste) if (!analyseDe(s)) analyseEnFond(s);
}
async function analyseEnFond(s) {             // une seule à la fois : la première fois, les agents s'entraînent
  if (enAnalyse.size || enAnalyse.has(s)) return;
  enAnalyse.add(s);
  try { await api(`/trading/analyse/${encodeURIComponent(s)}`); } catch (e) { console.warn(s, e.message); }
  enAnalyse.delete(s);
  rafraichir();
}
$("symboles").addEventListener("click", async (e) => {
  const retirer = e.target.closest("[data-retirer]");
  if (retirer) {
    e.stopPropagation();
    await api("/trading/reglages", { liste: etat.reglages.liste.filter((s) => s !== retirer.dataset.retirer) });
    return rafraichir();
  }
  const ligne = e.target.closest("[data-symbole]");
  if (ligne) choisirActif(ligne.dataset.symbole);
});
$("ajout").addEventListener("submit", async (e) => {
  e.preventDefault();
  const s = $("nouveau").value.trim().toUpperCase();
  if (!s) return;
  $("nouveau").value = "";
  if (!etat.reglages.liste.includes(s)) await api("/trading/reglages", { liste: [...etat.reglages.liste, s] });
  await rafraichir();
  choisirActif(s);
});
function choisirActif(s) {
  actif = s;
  localStorage.setItem("trading-actif", s);
  analyse = null;
  rendreListe();
  chargerAnalyse();
  if (["v-debat", "v-entrainement"].includes(vueActive)) rendreVue();
}

// ---------------------------------------------------------------- l'analyse de l'actif -------------------
async function chargerAnalyse() {
  const s = actif;
  $("a-symbole").textContent = estSimple() ? `${infoActif(s).icone} ${nomActif(s)}` : s;
  if (!analyse) $("chargement").style.display = "flex";
  $("chargement").textContent = "Lecture du marché… (la première fois, les agents s'entraînent : quelques secondes)";
  try {
    const a = await api(`/trading/analyse/${encodeURIComponent(s)}`);
    if (s !== actif) return;
    analyse = a;
    $("chargement").style.display = "none";
    rendreAnalyse();
  } catch (e) {
    if (s !== actif) return;
    const reseau = /timed out|injoignable|urlopen|handshake|connexion/i.test(e.message);
    $("chargement").style.display = "flex";
    $("chargement").innerHTML = reseau
      ? `<div style="text-align:center">📡 Le marché de ${echapper(nomActif(s))} ne répond pas pour l'instant (connexion lente ou coupée).<br>
         <span class="discret">Nouvel essai automatique dans 15 secondes…</span></div>`
      : `<div style="text-align:center">Impossible de lire ce marché.<br><span class="discret">${echapper(e.message)}</span></div>`;
    if (analyse) $("chargement").style.display = "none";
    clearTimeout(chargerAnalyse.essai);
    if (reseau) chargerAnalyse.essai = setTimeout(() => { if (s === actif) chargerAnalyse(); }, 15000);
  }
}
function rendreAnalyse() {
  const a = analyse;
  if (!a) return;
  $("a-prix").textContent = prix(a.prix);
  $("a-var").innerHTML = `<span class="${classe(a.variation_24h)}">${pct(a.variation_24h)} 24 h</span>`;
  const info = infoActif(a.symbole);
  $("a-symbole").textContent = estSimple() ? `${info.icone} ${info.nom}` : a.symbole;
  $("a-type").textContent = estSimple() ? `${a.symbole} · ${info.explication}` : [info.nom, a.type].filter(Boolean).join(" · ");
  // Néo Trader IA
  const d = a.decision_finale;
  $("d-verdict").textContent = estSimple() ? decisionSimple(d) : d;
  $("d-explication").innerHTML = estSimple() ? expliquerDecision(a) : "";
  $("d-verdict").style.color = /ACHAT/.test(d) ? COULEURS.hausse : /VENTE|ALLÉGER/.test(d) ? COULEURS.baisse : "#e4e2ff";
  $("d-detail").classList.toggle("expert", true);
  $("d-detail").innerHTML = `Score ${a.score_final > 0 ? "+" : ""}${a.score_final.toFixed(3)} · exposition visée ${(a.conviction_finale * etat.reglages.max_par_actif * 100).toFixed(1).replace(".", ",")} % du capital`;
  $("d-jauge").style.left = `${50 + Math.max(-1, Math.min(1, a.score_final / 0.6)) * 50}%`;
  $("d-debat").innerHTML = a.debat
    ? `Débat IA du ${date(a.debat.date)} : <b>${a.debat.note_fr}</b> (confiance ${(a.debat.confiance * 100).toFixed(0)} %, sentiment ${a.debat.sentiment > 0 ? "+" : ""}${a.debat.sentiment.toFixed(2)})`
    : estSimple() ? `Avis des 5 agents automatiques. Pour un avis plus réfléchi (actualités, débat), clique sur « Faire débattre l'IA ».`
    : `Décision des agents quantitatifs seuls — lance une analyse profonde pour faire débattre l'équipe IA`;
  // agents
  $("agents").innerHTML = a.agents.map((x) => {
    const v = x.signal, larg = Math.abs(v) * 50;
    const c = v >= 0 ? COULEURS.hausse : COULEURS.baisse;
    const avis = v > 0.1 ? "voit une hausse" : v < -0.1 ? "voit une baisse" : "sans avis";
    const f = etat.fiabilite?.[a.symbole]?.[x.id];
    const fg = etat.fiabilite?.["*"]?.[x.id];
    const fiab = f && f[1] >= 5 ? `a eu raison ${Math.round(f[0] / f[1] * 100)} % du temps ici (${f[1]} avis)`
      : fg && fg[1] >= 5 ? `a eu raison ${Math.round(fg[0] / fg[1] * 100)} % du temps (${fg[1]} avis, tous actifs)` : "";
    return `<div class="agent" data-aide="agent_${x.id}">
      <div class="haut"><span class="icone">${x.icone}</span><div><div class="nom">${x.nom}</div>
        <div class="source">${estSimple() ? `<span class="phrase-agent">${AGENTS_SIMPLES[x.id] || ""}</span>` : echapper(x.source)}</div></div>
      <span class="valeur ${classe(v)}">${estSimple() ? avis : (v > 0 ? "+" : "") + v.toFixed(2)}</span></div>
      <div class="signal"><i style="left:${v >= 0 ? 50 : 50 - larg}%;width:${larg}%;background:${c}"></i></div>
      ${fiab ? `<div class="fiab" data-aide="fiabilite">${fiab}</div>` : ""}
      <div class="stats expert"><span>poids <b>${(x.poids * 100).toFixed(0)} %</b></span><span>réussite <b>${(x.validation.reussite * 100).toFixed(0)} %</b></span>
      <span>Sharpe <b>${x.validation.sharpe}</b></span><span>validation <b class="${classe(x.validation.rendement)}">${pct(x.validation.rendement, 1)}</b></span></div></div>`;
  }).join("");
  $("r-facteur").textContent = estSimple() ? (a.risque.facteur >= 0.8 ? "normale" : a.risque.facteur >= 0.5 ? "réduite" : "très réduite") : `${(a.risque.facteur * 100).toFixed(0)} %`;
  $("r-facteur").className = a.risque.facteur < 0.5 ? "baisse" : "";
  const agit = a.risque.turbulence / (a.risque.seuil_turbulence || 1);
  $("r-turb").textContent = estSimple() ? (agit < 0.5 ? "calme" : agit < 1 ? "modérée" : "forte") : `${a.risque.turbulence} / ${Math.round(a.risque.seuil_turbulence)}`;
  $("r-atr").textContent = a.risque.atr_pct ? (a.risque.atr_pct * 100).toFixed(2).replace(".", ",") + " %" : "—";
  rendreMemoire();
  chargerActus();
  dessinerGraphe();
}
function rendreMemoire() {
  const s = actif, m = etat?.memoire_actifs?.[s];
  $("memoire-nom").textContent = nomActif(s);
  const lecons = (etat?.lecons || []).filter((l) => l.symbole === s).slice(0, 2);
  const ops = (etat?.ordres || []).filter((o) => o.symbole === s && o.statut === "execute").slice(0, 2);
  const lignes = [];
  if (m) lignes.push(`${m.achats} achat(s), ${m.ventes} vente(s)` + (m.ventes ? `, ${m.gagnantes} vente(s) gagnante(s) sur ${m.ventes}, résultat <b class="${classe(m.gain)}">${argent(m.gain, 2)}</b>` : "") + ".");
  for (const o of ops) lignes.push(`${date(o.date)} : <b class="${o.sens === "achat" ? "hausse" : "baisse"}">${o.sens}</b> — ${echapper(raisonSimple(o))}`);
  for (const l of lecons) lignes.push(`📖 ${echapper(l.texte.slice(0, 260))}${l.texte.length > 260 ? "…" : ""}`);
  $("memoire-actif").innerHTML = lignes.map((x) => `<div style="margin-bottom:5px">${x}</div>`).join("")
    || `<span class="discret">Rien encore : la mémoire se remplit à chaque opération et à chaque leçon sur ${echapper(nomActif(s))}.</span>`;
}
async function chargerActus() {
  const s = actif;
  if (chargerActus.pour === s && Date.now() - chargerActus.quand < 10 * 60000) return;
  chargerActus.pour = s; chargerActus.quand = Date.now();
  $("actus").innerHTML = `<span class="discret">Lecture des actualités…</span>`;
  const liste = await api(`/trading/actualites/${encodeURIComponent(s)}`).catch(() => []);
  if (s !== actif) return;
  $("actus").innerHTML = liste.map((t) => `<a href="${echapper(t.lien)}" target="_blank" rel="noopener noreferrer">${echapper(t.titre)}${t.date ? `<span class="quand">${date(t.date)}</span>` : ""}</a>`).join("")
    || `<span class="discret">Pas d'actualités trouvées pour ${echapper(nomActif(s))}.</span>`;
}

// ---------------------------------------------------------------- le graphique en chandeliers ----------
const intervallesNoms = { "15m": "15 min", "1h": "1 h", "4h": "4 h", "1d": "1 j" };
function rendreIntervalles() {
  $("intervalles").innerHTML = etat.intervalles.map((i) =>
    `<button data-i="${i}" class="${i === etat.reglages.intervalle ? "actif" : ""}">${intervallesNoms[i]}</button>`).join("");
}
$("intervalles").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-i]");
  if (!b || b.dataset.i === etat.reglages.intervalle) return;
  await api("/trading/reglages", { intervalle: b.dataset.i });
  analyse = null;
  await rafraichir();
  chargerAnalyse();
});
$("calques").addEventListener("click", (e) => {
  const b = e.target.closest("[data-calque]");
  if (!b) return;
  const c = b.dataset.calque;
  calques.has(c) ? calques.delete(c) : calques.add(c);
  localStorage.setItem("trading-calques", JSON.stringify([...calques]));
  dessinerGraphe();
});
let survol = null;                                   // index de la bougie sous la souris
let geo = null;                                      // la géométrie du dernier dessin (pour la souris)
function dessinerGraphe() {
  const voir = (c) => calques.has(c) && !estSimple();
  for (const b of $("calques").querySelectorAll("button")) b.classList.toggle("actif", calques.has(b.dataset.calque));
  if (!analyse) return;
  const g = analyse.graphique;
  const { ctx, l, h } = preparerToile($("graphe"));
  const n = g.c.length;
  const marge = { g: 8, d: 70, h: 28, b: 22 };
  const hScore = Math.round(h * 0.13), hVol = Math.round(h * 0.1);
  const basPrix = h - marge.b - hScore - hVol - 12;
  const largeur = l - marge.g - marge.d;
  const pas = largeur / n;
  const x = (i) => marge.g + (i + 0.5) * pas;
  let mini = Infinity, maxi = -Infinity;
  for (let i = 0; i < n; i++) {
    mini = Math.min(mini, g.l[i]); maxi = Math.max(maxi, g.h[i]);
    if (voir("boll") && g.boll_bas[i] !== null) { mini = Math.min(mini, g.boll_bas[i]); maxi = Math.max(maxi, g.boll_haut[i]); }
  }
  const ecart = (maxi - mini) || maxi * 0.01;
  mini -= ecart * 0.04; maxi += ecart * 0.04;
  const y = (v) => marge.h + (1 - (v - mini) / (maxi - mini)) * (basPrix - marge.h);
  geo = { marge, pas, n, x, y, basPrix, hScore, hVol, l, h, mini, maxi };

  // grille et axe des prix (discrets)
  ctx.font = "11px Consolas, monospace";
  ctx.textBaseline = "middle";
  for (let k = 0; k <= 5; k++) {
    const v = mini + (maxi - mini) * k / 5, yy = y(v);
    ctx.strokeStyle = COULEURS.grille; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(marge.g, yy); ctx.lineTo(l - marge.d, yy); ctx.stroke();
    ctx.fillStyle = COULEURS.texte3; ctx.fillText(prix(v), l - marge.d + 6, yy);
  }
  // axe du temps
  ctx.textBaseline = "alphabetic";
  const etiquettes = Math.max(2, Math.floor(largeur / 110));
  for (let k = 0; k < etiquettes; k++) {
    const i = Math.round((k + 0.5) * n / etiquettes);
    if (i >= n) continue;
    ctx.fillStyle = COULEURS.texte3;
    ctx.fillText(date(g.t[i], etat.reglages.intervalle !== "1d"), x(i) - 30, h - 6);
  }
  // Bollinger : une bande très douce
  if (voir("boll")) {
    ctx.beginPath();
    let debut = true;
    for (let i = 0; i < n; i++) if (g.boll_haut[i] !== null) { debut ? ctx.moveTo(x(i), y(g.boll_haut[i])) : ctx.lineTo(x(i), y(g.boll_haut[i])); debut = false; }
    for (let i = n - 1; i >= 0; i--) if (g.boll_bas[i] !== null) ctx.lineTo(x(i), y(g.boll_bas[i]));
    ctx.closePath();
    ctx.fillStyle = "rgba(169, 139, 255, 0.06)"; ctx.fill();
    for (const cle of ["boll_haut", "boll_bas"]) tracer(ctx, g[cle], x, y, "rgba(169, 139, 255, 0.35)", 1);
  }
  // volume (mode Expert seulement)
  const vMax = estSimple() ? Infinity : Math.max(...g.v) || 1;
  const baseVol = basPrix + 6 + hVol;
  for (let i = 0; i < n; i++) {
    const hv = g.v[i] / vMax * hVol;
    ctx.fillStyle = g.c[i] >= g.o[i] ? "rgba(47, 209, 139, 0.25)" : "rgba(255, 92, 122, 0.25)";
    ctx.fillRect(x(i) - pas * 0.35, baseVol - hv, Math.max(1, pas * 0.7), hv);
  }
  // chandeliers (Expert) ou courbe du prix (Simple)
  const corps = Math.max(1, Math.min(14, pas * 0.68));
  if (estSimple()) {
    const monte = g.c[n - 1] >= g.c[0];
    const couleur = monte ? COULEURS.hausse : COULEURS.baisse;
    const degrade = ctx.createLinearGradient(0, marge.h, 0, basPrix);
    degrade.addColorStop(0, monte ? "rgba(47, 209, 139, 0.22)" : "rgba(255, 92, 122, 0.22)");
    degrade.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.beginPath(); ctx.moveTo(x(0), basPrix);
    for (let i = 0; i < n; i++) ctx.lineTo(x(i), y(g.c[i]));
    ctx.lineTo(x(n - 1), basPrix); ctx.closePath(); ctx.fillStyle = degrade; ctx.fill();
    tracer(ctx, g.c, x, y, couleur, 2);
  }
  for (let i = 0; i < n && !estSimple(); i++) {
    const monte = g.c[i] >= g.o[i];
    ctx.strokeStyle = ctx.fillStyle = monte ? COULEURS.hausse : COULEURS.baisse;
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(Math.round(x(i)) + 0.5, y(g.h[i])); ctx.lineTo(Math.round(x(i)) + 0.5, y(g.l[i])); ctx.stroke();
    const y1 = y(Math.max(g.o[i], g.c[i])), y2 = y(Math.min(g.o[i], g.c[i]));
    ctx.fillRect(x(i) - corps / 2, y1, corps, Math.max(1, y2 - y1));
  }
  if (voir("ema")) {
    tracer(ctx, g.ema20, x, y, COULEURS.cyan, 1.6);
    tracer(ctx, g.ema50, x, y, COULEURS.or, 1.6);
  }
  // ordres exécutés sur cet actif
  geo.marqueurs = [];
  if (calques.has("ordres") && etat) {
    for (const o of etat.ordres) {
      if (o.symbole !== analyse.symbole || o.statut !== "execute") continue;
      const t = o.execute_le || o.date;
      if (t < g.t[0]) continue;
      let i = g.t.findIndex((tt) => tt > t) - 1;
      if (i < 0) i = n - 1;
      const achat = o.sens === "achat";
      const yy = achat ? y(g.l[i]) + 12 : y(g.h[i]) - 12;
      geo.marqueurs.push({ i, o });
      ctx.fillStyle = achat ? COULEURS.hausse : COULEURS.baisse;
      ctx.strokeStyle = COULEURS.fond; ctx.lineWidth = 2;
      ctx.beginPath();
      if (achat) { ctx.moveTo(x(i), yy - 6); ctx.lineTo(x(i) - 6, yy + 5); ctx.lineTo(x(i) + 6, yy + 5); }
      else { ctx.moveTo(x(i), yy + 6); ctx.lineTo(x(i) - 6, yy - 5); ctx.lineTo(x(i) + 6, yy - 5); }
      ctx.closePath(); ctx.stroke(); ctx.fill();
    }
  }
  // étiquette du dernier prix
  const yp = y(g.c[n - 1]);
  ctx.setLineDash([3, 3]); ctx.strokeStyle = "rgba(228, 226, 255, 0.35)";
  ctx.beginPath(); ctx.moveTo(marge.g, yp); ctx.lineTo(l - marge.d, yp); ctx.stroke(); ctx.setLineDash([]);
  ctx.fillStyle = g.c[n - 1] >= g.o[n - 1] ? COULEURS.hausse : COULEURS.baisse;
  ctx.beginPath(); ctx.roundRect(l - marge.d + 2, yp - 9, marge.d - 4, 18, 4); ctx.fill();
  ctx.fillStyle = COULEURS.fond; ctx.textBaseline = "middle"; ctx.fillText(prix(g.c[n - 1]), l - marge.d + 6, yp);
  // la bande du consensus de Néo Trader IA (barres divergentes autour de zéro)
  const yz = h - marge.b - hScore / 2, ech = hScore / 2 / 0.6;
  ctx.fillStyle = COULEURS.texte3; ctx.textBaseline = "alphabetic"; ctx.font = "10px Segoe UI";
  ctx.fillText(estSimple() ? "Avis des agents au fil du temps (vert = acheter, rouge = vendre)" : "Consensus Néo", marge.g, h - marge.b - hScore - 2);
  ctx.strokeStyle = "rgba(110, 107, 149, 0.5)"; ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(marge.g, yz + 0.5); ctx.lineTo(l - marge.d, yz + 0.5); ctx.stroke();
  for (let i = 0; i < n; i++) {
    const s = Math.max(-0.6, Math.min(0.6, g.score[i]));
    ctx.fillStyle = s >= 0 ? "rgba(47, 209, 139, 0.75)" : "rgba(255, 92, 122, 0.75)";
    const hh = Math.abs(s) * ech;
    ctx.fillRect(x(i) - Math.max(0.5, pas * 0.35), s >= 0 ? yz - hh : yz, Math.max(1, pas * 0.7), Math.max(0.5, hh));
  }
  // réticule
  if (survol !== null && survol < n) {
    ctx.strokeStyle = "rgba(228, 226, 255, 0.3)"; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(x(survol), marge.h); ctx.lineTo(x(survol), h - marge.b); ctx.stroke();
    ctx.setLineDash([]);
  }
  $("legende").innerHTML = (voir("ema") ? `<span><i style="background:${COULEURS.cyan}"></i>EMA 20</span><span><i style="background:${COULEURS.or}"></i>EMA 50</span>` : "") +
    (voir("boll") ? `<span><i style="background:rgba(169,139,255,.6)"></i>Bollinger 20, 2σ</span>` : "");
}
function tracer(ctx, valeurs, x, y, couleur, epaisseur) {
  ctx.strokeStyle = couleur; ctx.lineWidth = epaisseur; ctx.lineJoin = "round";
  ctx.beginPath();
  let debut = true;
  valeurs.forEach((v, i) => { if (v === null) return; debut ? ctx.moveTo(x(i), y(v)) : ctx.lineTo(x(i), y(v)); debut = false; });
  ctx.stroke();
}
$("graphe").addEventListener("mousemove", (e) => {
  if (!geo || !analyse) return;
  const r = e.currentTarget.getBoundingClientRect();
  const mx = e.clientX - r.left, my = e.clientY - r.top;
  const i = Math.floor((mx - geo.marge.g) / geo.pas);
  if (i < 0 || i >= geo.n || mx > geo.l - geo.marge.d) { survol = null; $("infobulle").style.display = "none"; return dessinerGraphe(); }
  survol = i;
  dessinerGraphe();
  const c = $("graphe").getContext("2d");
  c.strokeStyle = "rgba(228, 226, 255, 0.3)"; c.setLineDash([4, 4]);
  c.beginPath(); c.moveTo(geo.marge.g, my); c.lineTo(geo.l - geo.marge.d, my); c.stroke(); c.setLineDash([]);
  const g = analyse.graphique;
  const lignes = estSimple() ? [["Prix", prix(g.c[i])],
    ["Sur la période", `<span class="${classe(g.c[i] - g.o[i])}">${pct(g.c[i] / g.o[i] - 1)}</span>`],
    ["Avis des agents", `<span class="${classe(g.score[i])}">${g.score[i] > 0.12 ? "acheter" : g.score[i] < -0.08 ? "vendre" : "garder"}</span>`]] : [["Ouverture", prix(g.o[i])], ["Haut", prix(g.h[i])], ["Bas", prix(g.l[i])], ["Clôture", prix(g.c[i])],
    ["Variation", `<span class="${classe(g.c[i] - g.o[i])}">${pct(g.c[i] / g.o[i] - 1)}</span>`],
    ["EMA 20 / 50", `${prix(g.ema20[i])} / ${prix(g.ema50[i])}`], ["Consensus Néo", `<span class="${classe(g.score[i])}">${g.score[i] > 0 ? "+" : ""}${g.score[i].toFixed(3)}</span>`]];
  const bulle = $("infobulle");
  const ops = (geo.marqueurs || []).filter((m) => m.i === i).map((m) => m.o);   // une opération ici : pourquoi ?
  bulle.innerHTML = `<b>${date(g.t[i])}</b>` + lignes.map(([a, b]) => `<div class="l"><span class="discret">${a}</span><span class="mono">${b}</span></div>`).join("") +
    ops.map((o) => `<div class="pourquoi-op">${phraseOperation(o)}<div><b>Pourquoi ?</b> ${echapper(raisonSimple(o))}</div></div>`).join("");
  bulle.style.display = "block";
  const gauche = mx + 16 + bulle.offsetWidth > geo.l ? mx - 16 - bulle.offsetWidth : mx + 16;
  bulle.style.left = `${gauche}px`;
  bulle.style.top = `${Math.min(my + 12, geo.h - bulle.offsetHeight - 4)}px`;
});
$("graphe").addEventListener("mouseleave", () => { survol = null; $("infobulle").style.display = "none"; dessinerGraphe(); });

// ---------------------------------------------------------------- courbes (capital, validation) ----------
function dessinerCourbes(toile, series, options = {}) {
  const { ctx, l, h } = preparerToile(toile);
  const marge = { g: 8, d: 74, h: 22, b: 20 };
  const toutes = series.flatMap((s) => s.valeurs);
  if (toutes.length < 2) {
    ctx.fillStyle = COULEURS.texte3; ctx.font = "12px Segoe UI";
    ctx.fillText(options.vide || "Pas encore de données.", 14, 30);
    return;
  }
  let mini = Math.min(...toutes, options.base ?? Infinity), maxi = Math.max(...toutes, options.base ?? -Infinity);
  const e = (maxi - mini) || Math.abs(maxi) * 0.01 || 1;
  mini -= e * 0.08; maxi += e * 0.08;
  const n = Math.max(...series.map((s) => s.valeurs.length));
  const x = (i) => marge.g + i / (n - 1) * (l - marge.g - marge.d);
  const y = (v) => marge.h + (1 - (v - mini) / (maxi - mini)) * (h - marge.h - marge.b);
  ctx.font = "11px Consolas, monospace"; ctx.textBaseline = "middle";
  for (let k = 0; k <= 4; k++) {
    const v = mini + (maxi - mini) * k / 4;
    ctx.strokeStyle = COULEURS.grille; ctx.beginPath(); ctx.moveTo(marge.g, y(v)); ctx.lineTo(l - marge.d, y(v)); ctx.stroke();
    ctx.fillStyle = COULEURS.texte3; ctx.fillText(options.format ? options.format(v) : v.toFixed(2), l - marge.d + 6, y(v));
  }
  if (options.base !== undefined) {
    ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(163, 160, 200, 0.4)";
    ctx.beginPath(); ctx.moveTo(marge.g, y(options.base)); ctx.lineTo(l - marge.d, y(options.base)); ctx.stroke(); ctx.setLineDash([]);
  }
  for (const s of series) {
    if (s.aire) {
      const grad = ctx.createLinearGradient(0, marge.h, 0, h - marge.b);
      grad.addColorStop(0, s.couleur + "55"); grad.addColorStop(1, s.couleur + "00");
      ctx.beginPath(); s.valeurs.forEach((v, i) => (i ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(i), y(v))));
      ctx.lineTo(x(s.valeurs.length - 1), h - marge.b); ctx.lineTo(x(0), h - marge.b); ctx.closePath();
      ctx.fillStyle = grad; ctx.fill();
    }
    tracer(ctx, s.valeurs, x, y, s.couleur, 2);
    const der = s.valeurs.length - 1;                                       // étiquette directe en bout de courbe
    ctx.fillStyle = COULEURS.texte; ctx.font = "11px Segoe UI"; ctx.textBaseline = "middle";
    ctx.fillText(s.nom, Math.min(x(der) - 4 - ctx.measureText(s.nom).width, l - marge.d - 60), y(s.valeurs[der]) - 10);
  }
  if (series.length > 1) {                                                   // légende
    let px = marge.g + 4;
    ctx.font = "11px Segoe UI"; ctx.textBaseline = "middle";
    for (const s of series) {
      ctx.fillStyle = s.couleur; ctx.fillRect(px, 9, 12, 2);
      ctx.fillStyle = COULEURS.texte2; ctx.fillText(s.nom, px + 16, 10);
      px += 30 + ctx.measureText(s.nom).width;
    }
  } else if (options.titre) {
    ctx.fillStyle = COULEURS.texte2; ctx.font = "11px Segoe UI"; ctx.fillText(options.titre, marge.g + 4, 10);
  }
  toile._courbes = { series, x, y, marge, n, l, h, options };
}
function survolCourbes(toile) {
  toile.addEventListener("mousemove", (e) => {
    const c = toile._courbes;
    if (!c) return;
    const r = toile.getBoundingClientRect();
    const mx = e.clientX - r.left;
    const i = Math.round((mx - c.marge.g) / (c.l - c.marge.g - c.marge.d) * (c.n - 1));
    if (i < 0 || i >= c.n) return;
    dessinerCourbes(toile, c.series, c.options);
    const ctx = toile.getContext("2d");
    ctx.strokeStyle = "rgba(228, 226, 255, 0.3)"; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(c.x(i), c.marge.h); ctx.lineTo(c.x(i), c.h - c.marge.b); ctx.stroke(); ctx.setLineDash([]);
    const textes = c.series.filter((s) => s.valeurs[i] !== undefined).map((s) => {
      ctx.fillStyle = s.couleur; ctx.strokeStyle = COULEURS.fond; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(c.x(i), c.y(s.valeurs[i]), 4, 0, 7); ctx.stroke(); ctx.fill();
      return `${s.nom} : ${c.options.format ? c.options.format(s.valeurs[i]) : s.valeurs[i]}`;
    });
    const t = c.options.temps?.[i];
    const lignes = [t ? date(t) : "", ...textes].filter(Boolean);
    ctx.font = "11px Segoe UI";
    const larg = Math.max(...lignes.map((x) => ctx.measureText(x).width)) + 16;
    const bx = c.x(i) + 10 + larg > c.l ? c.x(i) - 10 - larg : c.x(i) + 10;
    ctx.fillStyle = "rgba(10, 9, 26, 0.95)"; ctx.strokeStyle = "#3a3566"; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.roundRect(bx, 24, larg, lignes.length * 16 + 8, 6); ctx.fill(); ctx.stroke();
    ctx.fillStyle = "#e4e2ff"; ctx.textBaseline = "top";
    lignes.forEach((x, k) => ctx.fillText(x, bx + 8, 29 + k * 16));
  });
  toile.addEventListener("mouseleave", () => toile._courbes && dessinerCourbes(toile, toile._courbes.series, toile._courbes.options));
}
survolCourbes($("g-capital"));
survolCourbes($("g-validation"));

// ---------------------------------------------------------------- les tâches longues --------------------
async function suivreTache(ident, zone, texte, barre, quandFini) {
  zone.style.display = "block";
  for (;;) {
    let t;
    try { t = await api(`/trading/tache/${ident}`); } catch { break; }
    texte.textContent = t.etape;
    barre.style.width = `${Math.round(t.part * 100)}%`;
    if (t.statut !== "en_cours") {
      if (t.statut === "erreur") toast("Erreur : " + t.erreur, 7000);
      break;
    }
    await new Promise((r) => setTimeout(r, 900));
  }
  setTimeout(() => (zone.style.display = "none"), 1200);
  quandFini?.();
}
$("b-entrainer").addEventListener("click", async () => {
  const { tache } = await api("/trading/entrainer", { symbole: actif });
  suivreTache(tache, $("progression"), $("p-texte"), $("p-barre"), async () => {
    toast("Agents entraînés : regarde l'onglet Entraînement");
    await rafraichir(); chargerAnalyse(); if (vueActive === "v-entrainement") rendreVue();
  });
});
$("b-debat").addEventListener("click", async () => {
  const { tache } = await api("/trading/debattre", { symbole: actif });
  toast("L'équipe IA débat (environ une minute)…");
  suivreTache(tache, $("progression"), $("p-texte"), $("p-barre"), async () => {
    await rafraichir(); chargerAnalyse();
    ouvrirVue("v-debat");
  });
});
$("b-decider").addEventListener("click", async () => {
  $("b-decider").disabled = true;
  try {
    const r = await api("/trading/decider", { symbole: actif });
    if (!r.ordre) toast(`Néo Trader IA : ${r.decision} — le gestionnaire du capital ne change rien (position déjà à sa cible).`, 5000);
    else if (r.ordre.statut === "en_attente") { toast(`Ordre proposé : ${r.ordre.sens} ${argent(r.ordre.montant)} — à valider dans l'onglet Ordres.`, 5000); ouvrirVue("v-ordres"); }
    else toast(`${r.ordre.sens === "achat" ? "Achat" : "Vente"} exécuté : ${argent(r.ordre.montant)} de ${r.ordre.symbole} (${r.ordre.moteur})`, 5000);
  } catch (e) { toast(e.message, 6000); }
  $("b-decider").disabled = false;
  await rafraichir(); chargerAnalyse();
});

// ---------------------------------------------------------------- onglets du bas ------------------------
function ouvrirVue(id) {
  if (document.body.classList.contains("salle-ouverte")) basculerSalle(false);
  vueActive = id;
  for (const b of $("onglets").querySelectorAll("button")) b.classList.toggle("actif", b.dataset.vue === id);
  for (const v of document.querySelectorAll(".vue")) v.classList.toggle("active", v.id === id);
  rendreVue();
}
$("onglets").addEventListener("click", (e) => { const b = e.target.closest("[data-vue]"); if (b) ouvrirVue(b.dataset.vue); });
function rendreVue() {
  if (!etat) return;
  ({ "v-aujourdhui": rendreAujourdhui, "v-portefeuille": rendrePortefeuille, "v-ordres": rendreOrdres, "v-debat": rendreDebat, "v-entrainement": rendreEntrainement,
     "v-lecons": rendreLecons, "v-bilan": rendreBilan, "v-capital": rendreCapital, "v-equipe": rendreEquipe, "v-moteurs": rendreVueMoteurs, "v-journal": rendreJournal })[vueActive]?.();
}

// --- Onglet « Mes agents » : donner un nom à chacun (utilisé partout : salle, débats, entraînement) ---
function rendreEquipe() {
  const perso = (m) => m.nom !== m.defaut || (m.icone && m.icone !== m.icone_defaut) || (m.couleur && m.couleur !== (m.couleur_defaut || null));
  const carte = (m) => `<div class="membre" data-id="${m.id}" style="${m.couleur ? `border-color:${m.couleur}55` : ""}">
      <div class="ligne"><span class="pastille" style="${m.couleur ? `background:${m.couleur}22;color:${m.couleur}` : ""}">${m.icone || echapper(initiales(m.nom))}</span>
        <input type="text" maxlength="30" value="${echapper(m.nom)}" aria-label="Nom de l'agent" data-nom-agent="${m.id}">
        ${perso(m) ? `<button class="bouton retour" data-nom-defaut="${m.id}" title="Revenir au nom, à l'avatar et à la couleur d'origine">↺</button>` : ""}</div>
      <div class="ligne avatar-choix">
        <span class="discret">Avatar</span><input type="text" maxlength="4" value="${echapper(m.icone || "")}" placeholder="🙂" data-icone-agent="${m.id}" title="Un emoji (Windows + . pour les choisir)">
        ${["🦊", "🐻", "🦉", "🐺", "🦁", "🐯", "🤖", "🧠", "🧙", "🕵️"].map((e) => `<button class="emoji" data-emoji="${e}" data-pour="${m.id}">${e}</button>`).join("")}
        <input type="color" value="${m.couleur || "#a98bff"}" data-couleur-agent="${m.id}" title="Sa couleur">
      </div>
      ${m.nom !== m.defaut ? `<div class="defaut">Rôle : ${echapper(m.defaut)}</div>` : ""}
      <div class="role">${echapper(m.role)}</div></div>`;
  const groupe = (g) => etat.equipe.filter((m) => m.groupe === g).map(carte).join("");
  $("v-equipe").innerHTML = `<div class="discret" style="margin-bottom:10px">Donne le nom que tu veux à chaque agent : clique sur son nom,
      écris, puis appuie sur Entrée. Il sera utilisé partout (salle des agents, débats, entraînement), et les agents de la salle se présenteront avec.</div>
    <div class="equipe-groupe">LA SALLE DES AGENTS — ils discutent et décident</div><div class="equipe">${groupe("salle")}</div>
    <div class="equipe-groupe">LES AGENTS DE CALCUL — ils lisent les graphiques</div><div class="equipe">${groupe("calcul")}</div>`;
}
async function renommerAgent(id, nom, champs = { nom }) {
  try {
    const d = await api("/trading/agents/nom", { id, ...champs });
    etat.equipe = d.equipe;
    const noms = Object.fromEntries(d.equipe.map((m) => [m.id, m.nom]));
    for (const a of etat.agents) a.nom = noms[a.id] || a.nom;
    if (typeof salle !== "undefined" && salle.participants)
      for (const m of d.equipe) if (salle.participants[m.id]) Object.assign(salle.participants[m.id], { nom: m.nom, couleur: m.couleur, icone: m.icone });
    if ("nom" in champs) toast(nom ? `C'est noté : il s'appelle maintenant « ${nom} ».` : "Nom, avatar et couleur d'origine rétablis.");
    else toast("C'est noté.");
    if (typeof rendreTable === "function" && salle.parametres) { rendreTable(); rendreMessages(); }
    rendreEquipe();
  } catch (e) { toast(e.message); }
}
$("v-equipe").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.dataset.nomAgent) e.target.blur();
});
$("v-equipe").addEventListener("change", (e) => {
  const d = e.target.dataset;
  if (d.nomAgent) renommerAgent(d.nomAgent, e.target.value.trim());
  else if (d.iconeAgent) renommerAgent(d.iconeAgent, null, { icone: e.target.value.trim() });
  else if (d.couleurAgent) renommerAgent(d.couleurAgent, null, { couleur: e.target.value });
});
$("v-equipe").addEventListener("click", (e) => {
  const b = e.target.closest("[data-nom-defaut]");
  if (b) renommerAgent(b.dataset.nomDefaut, "", { nom: "", icone: "", couleur: "" });
  const em = e.target.closest("[data-emoji]");
  if (em) renommerAgent(em.dataset.pour, null, { icone: em.dataset.emoji });
});

async function chargerComparaison() {
  if (Date.now() - (chargerComparaison.quand || 0) < 5 * 60000) return;
  chargerComparaison.quand = Date.now();
  try { chargerComparaison.donnees = await api("/trading/comparaison"); if (vueActive === "v-portefeuille") rendrePortefeuille(); } catch { /* plus tard */ }
}
function ecartCourbe() {
  const v = etat.courbe.map((p) => p[1]).concat(etat.reglages.capital_initial);
  return Math.max(...v) - Math.min(...v);
}
function rendrePortefeuille() {
  const pf = etat.portefeuille;
  chargerComparaison();
  const series = [{ nom: "Tes agents", couleur: COULEURS.violet, valeurs: etat.courbe.map((p) => p[1]), aire: true }];
  const comp = chargerComparaison.donnees;
  if (comp && etat.courbe.length > 1) {
    const cap = etat.reglages.capital_initial, debut = comp.debut;
    if (comp.spy.length) {
      const ref = (comp.spy.find((p) => p[0] >= debut) || comp.spy[0])[1];
      const prixA = (t) => { let v = comp.spy[0][1]; for (const p of comp.spy) { if (p[0] > t) break; v = p[1]; } return v; };
      series.push({ nom: "Tout sur le S&P 500", couleur: COULEURS.cyan, valeurs: etat.courbe.map((p) => cap * prixA(p[0]) / ref) });
    }
    series.push({ nom: "Livret à 3 %", couleur: COULEURS.or, valeurs: etat.courbe.map((p) => cap * Math.pow(1 + comp.livret, Math.max(0, p[0] - debut) / 31557600)) });
  }
  dessinerCourbes($("g-capital"), series,
    { base: etat.reglages.capital_initial, format: (v) => argent(v, ecartCourbe() < 50 ? 2 : 0), titre: "Valeur du portefeuille", temps: etat.courbe.map((p) => p[0]),
      vide: "La courbe du capital apparaîtra après les premières décisions." });
  const lignes = pf.positions.map((p) => `<tr><td data-aide="position"><b>${estSimple() ? infoActif(p.symbole).icone + " " + echapper(nomActif(p.symbole)) : p.symbole}</b></td><td class="n">${argent(p.valeur)}</td>
     <td class="n">${(p.part * 100).toFixed(1).replace(".", ",")} %</td><td class="n ${classe(p.gain)}">${pct(p.gain_pct)}</td></tr>`).join("");
  $("positions").innerHTML = `
    <table><tr><th>Position</th><th class="n">Valeur</th><th class="n">Part</th><th class="n">Gain</th></tr>
    ${lignes || `<tr><td colspan="4" class="vide">Aucune position : tout est en liquidités.</td></tr>`}
    <tr><td class="discret" data-aide="liquidites">Disponible</td><td class="n">${argent(pf.cash)}</td><td class="n">${(pf.cash / pf.total * 100).toFixed(1).replace(".", ",")} %</td><td></td></tr></table>
    <div class="titre-bloc" style="padding-left:0;margin-top:10px">Acheter ou vendre toi-même · ${echapper(nomActif(actif))}</div>
    <form id="manuel" style="display:flex;gap:6px">
      <input id="m-montant" type="number" min="0" step="10" placeholder="Montant (${devise()})" style="flex:1;min-width:0">
      <button class="bouton" type="button" data-sens="achat" style="color:${COULEURS.hausse}">Acheter</button>
      <button class="bouton" type="button" data-sens="vente" style="color:${COULEURS.baisse}" title="Vide = tout vendre">Vendre</button>
    </form><div class="discret" style="font-size:11px;margin-top:6px">Exécuté en simulation, au prix du marché, frais de 0,1 % compris.</div>`;
  $("manuel").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-sens]");
    if (!b) return;
    try {
      const o = await api("/trading/ordre", { symbole: actif, sens: b.dataset.sens, montant: Number($("m-montant").value) || 0 });
      toast(o.statut === "execute" ? `${o.sens === "achat" ? "Acheté" : "Vendu"} : ${argent(o.montant)} de ${o.symbole}` : `Refusé : ${o.erreur}`);
    } catch (err) { toast(err.message); }
    rafraichir();
  });
}

function rendreOrdres() {
  const attente = etat.en_attente;
  $("nb-attente").hidden = !attente.length;
  $("nb-attente").textContent = attente.length;
  if (estSimple()) {
    const phrase = (o) => {
      const achat = o.sens === "achat";
      const etatTxt = o.statut === "execute" ? "" : o.statut === "en_attente" ? " — <b style=\"color:#ffc65c\">attend ton accord</b>" : ` — <span class="baisse">${o.statut === "refuse" ? "refusé" : o.statut}${o.erreur ? " (" + echapper(o.erreur) + ")" : ""}</span>`;
      const gain = o.gain !== undefined ? ` <span class="${classe(o.gain)}">${o.gain >= 0 ? "gain" : "perte"} ${argent(Math.abs(o.gain), 2)}</span>` : "";
      return `<div class="message"><div class="qui">${date(o.date)} · ${infoActif(o.symbole).icone} ${echapper(nomActif(o.symbole))}</div>
        <b class="${achat ? "hausse" : "baisse"}">${achat ? "Acheté" : "Vendu"}</b> pour ${argent(o.montant, 0)} au prix de ${prix(o.prix_execute || o.prix)}.${gain}${etatTxt}
        <div class="discret">Pourquoi : ${echapper(raisonSimple(o))}</div>
        ${o.statut === "en_attente" ? `<div style="margin-top:6px"><button class="bouton" data-valider="${o.id}" style="color:${COULEURS.hausse}">Accepter</button> <button class="bouton" data-refuser="${o.id}">Refuser</button></div>` : ""}</div>`;
    };
    $("v-ordres").innerHTML = [...attente, ...etat.ordres.filter((o) => o.statut !== "en_attente")].map(phrase).join("")
      || `<div class="vide">Aucune opération pour l'instant. Quand les agents achèteront ou vendront, chaque opération sera expliquée ici.</div>`;
    return;
  }
  const ligne = (o) => `<tr><td>${date(o.date)}</td><td><b>${o.symbole}</b></td>
    <td class="${o.sens === "achat" ? "hausse" : "baisse"}">${o.sens}</td><td class="n">${argent(o.montant, 2)}</td>
    <td class="n">${prix(o.prix_execute || o.prix)}</td><td>${o.moteur}</td>
    <td>${o.statut === "en_attente" ? `<button class="bouton" data-valider="${o.id}" style="color:${COULEURS.hausse}">Valider</button>
        <button class="bouton" data-refuser="${o.id}">Refuser</button>` : o.statut === "execute" ? "exécuté" + (o.gain !== undefined ? ` <span class="${classe(o.gain)}">(${argent(o.gain, 2)})</span>` : "") : `<span class="baisse">${o.statut}</span>`}</td>
    <td class="discret">${echapper(o.raison)}${o.remarque ? " · " + echapper(o.remarque) : ""}</td></tr>`;
  $("v-ordres").innerHTML = (attente.length ? `<div class="titre-bloc" style="padding-left:0;color:${COULEURS.or}">En attente de ta validation</div>
    <table>${attente.map(ligne).join("")}</table><br>` : "") +
    `<table><tr><th>Date</th><th>Actif</th><th>Sens</th><th class="n">Montant</th><th class="n">Prix</th><th>Moteur</th><th>Statut</th><th>Raison</th></tr>
     ${etat.ordres.filter((o) => o.statut !== "en_attente").map(ligne).join("") || `<tr><td colspan="8" class="vide">Aucun ordre pour l'instant.</td></tr>`}</table>`;
}
document.addEventListener("click", async (e) => {
  const v = e.target.closest("[data-valider],[data-refuser]");
  if (!v) return;
  const accepter = !!v.dataset.valider;
  try {
    const o = await api(`/trading/valider/${v.dataset.valider || v.dataset.refuser}`, { accepter });
    toast(accepter ? (o.statut === "execute" ? `Ordre exécuté : ${o.sens} ${argent(o.montant)} de ${o.symbole}` : `Refusé : ${o.erreur}`) : "Ordre refusé");
  } catch (err) { toast(err.message); }
  await rafraichir();
  if (document.body.classList.contains("salle-ouverte")) chargerSalle(true);
});

function nomChoisi(nomOrigine) {       // un nom d'origine (« Chercheur haussier ») → le nom que tu as choisi
  const m = etat.equipe?.find((x) => x.defaut === nomOrigine);
  return m ? m.nom : nomOrigine;
}
async function rendreDebat() {
  const d = await api(`/trading/debat/${encodeURIComponent(actif)}`).catch(() => ({}));
  if (!d.journal) {
    $("v-debat").innerHTML = `<div class="vide">Pas encore de débat sur ${actif}. Clique sur « Analyse profonde » : l'analyste des actualités cherche sur le web,
      les chercheurs haussier et baissier débattent, le trader propose, l'équipe du risque discute, puis Néo Trader IA tranche
      (rôles repris de TradingAgents).</div>`;
    return;
  }
  $("v-debat").innerHTML = `<div class="discret" style="margin-bottom:8px">Débat du ${date(d.date)} sur ${d.symbole} — décision : <b style="color:#fff">${d.note_fr}</b>
     (confiance ${(d.confiance * 100).toFixed(0)} %) · IA : ${d.modeles.map((m) => etat.modeles_ia[m] || m).join(" / ")}</div>` +
    d.journal.map((m, i) => `<div class="message ${i === d.journal.length - 1 ? "final" : ""}"><div class="qui">${echapper(nomChoisi(m.role))}</div>${echapper(m.texte)}</div>`).join("");
}

async function rendreEntrainement() {
  const m = await api(`/trading/modele/${encodeURIComponent(actif)}`).catch(() => ({}));
  if (!m.stats) {
    $("entrainement").innerHTML = `<div class="vide">Les agents ne se sont pas encore entraînés sur ${actif}.</div>`;
    dessinerCourbes($("g-validation"), []);
    return;
  }
  const v = m.validation;
  dessinerCourbes($("g-validation"), [
    { nom: nomChoisi("Néo Trader IA"), couleur: COULEURS.violet, valeurs: v.neo },
    { nom: "Acheter et garder", couleur: "#8b88ad", valeurs: v.garder }],
    { base: 1, format: (x) => pct(x - 1, 1), temps: v.temps });
  const noms = Object.fromEntries(etat.agents.map((a) => [a.id, a.nom]));
  const lignes = Object.entries(m.stats).map(([k, s]) => `<tr><td><b>${noms[k]}</b></td>
    <td class="n">${pct(s.entrainement.rendement, 1)}</td><td class="n">${pct(s.validation.rendement, 1)}</td>
    <td class="n">${(s.validation.reussite * 100).toFixed(0)} %</td><td class="n">${s.validation.sharpe}</td><td class="n">${(m.poids[k] * 100).toFixed(0)} %</td></tr>`).join("");
  $("entrainement").innerHTML = `
    <div class="discret" style="font-size:11px;margin-bottom:6px">Entraîné le ${date(m.date)} sur ${m.bougies} bougies de ${m.intervalle}.
      Réglages cherchés du ${date(m.periode.debut, false)} au ${date(m.periode.coupe, false)}, jugés ensuite sur des données jamais vues (jusqu'au ${date(m.periode.fin, false)}).</div>
    <table><tr><th>Agent</th><th class="n">Entraîn.</th><th class="n">Validation</th><th class="n">Réussite</th><th class="n">Sharpe</th><th class="n">Poids</th></tr>${lignes}</table>
    <table style="margin-top:10px"><tr><th>Validation (frais compris)</th><th class="n">${echapper(nomChoisi("Néo Trader IA"))}</th><th class="n">Garder</th></tr>
      <tr><td>Rendement</td><td class="n ${classe(v.neo_stats.rendement)}">${pct(v.neo_stats.rendement, 1)}</td><td class="n ${classe(v.garder_stats.rendement)}">${pct(v.garder_stats.rendement, 1)}</td></tr>
      <tr><td>Pire baisse</td><td class="n">${pct(v.neo_stats.drawdown, 1)}</td><td class="n">${pct(v.garder_stats.drawdown, 1)}</td></tr>
      <tr><td>Sharpe annualisé</td><td class="n">${v.neo_stats.sharpe}</td><td class="n">${v.garder_stats.sharpe}</td></tr>
      <tr><td>Opérations</td><td class="n">${v.trades}</td><td class="n">1</td></tr></table>
    <div class="discret" style="font-size:11px;margin-top:8px">Les résultats passés ne garantissent pas les résultats futurs : c'est pourquoi tout se fait d'abord en simulation.</div>`;
}

function rendreLecons() {
  const l = etat.lecons;
  const jour = (etat.apprendre || []).map((x, i) => `<div class="carte-lecon"><div class="titre-lecon">📖 ${i ? "" : "Leçon du jour — "}${echapper(x.titre)}</div>
    <div class="discret" style="font-size:11px;margin-bottom:4px">${date(x.date)}</div>${echapper(x.texte)}</div>`).slice(0, 3).join("")
    || `<div class="carte-lecon"><div class="titre-lecon">📖 La leçon du jour</div>Chaque soir, Néo écrit une petite leçon de trading à partir de ce que tes agents ont vraiment fait dans la journée. La première arrivera ce soir si les agents travaillent.</div>`;
  $("v-lecons").innerHTML = jour + `<div class="discret" style="margin-bottom:8px">Comme le « Reflector » de TradingAgents : un jour (crypto) ou trois (bourse) après chaque
    analyse profonde, Néo Trader IA compare sa décision au résultat réel et en tire une leçon, relue lors des décisions suivantes.</div>` +
    (l.length ? l.map((x) => `<div class="message"><div class="qui">${x.symbole} · ${date(x.date)} · <span class="${classe(x.rendement)}">${pct(x.rendement, 1)}</span></div>${echapper(x.texte)}</div>`).join("")
      : `<div class="vide">Aucune leçon pour l'instant : elles viennent après les premières analyses profondes.</div>`);
}

function rendreCapital() {
  const r = etat.reglages;
  const champ = (cle, libelle, aide, min, max, pasv, enPct = true) => `<label>${libelle}
    <input type="number" data-reglage="${cle}" data-pct="${enPct}" min="${enPct ? min * 100 : min}" max="${enPct ? max * 100 : max}" step="${pasv}" value="${enPct ? +(r[cle] * 100).toFixed(2) : r[cle]}">
    <span class="aide">${aide}</span></label>`;
  const options = Object.entries(etat.modeles_ia).map(([k, n]) => `<option value="${k}">${n}</option>`).join("");
  $("v-capital").innerHTML = `
    <div class="discret" style="margin-bottom:10px">Le gestionnaire central du capital est le seul à passer des ordres. Il reçoit la décision de Néo Trader IA
      et la dimensionne selon ces règles (modèles de risque de LEAN).</div>
    <div class="reglages">
      ${champ("max_par_actif", "Part maximale par actif (%)", "Une conviction maximale n'engage jamais plus que cette part du capital.", 0.01, 1, 1)}
      ${champ("reserve_min", "Réserve de liquidités (%)", "Toujours gardée de côté, quoi qu'il arrive.", 0, 0.95, 1)}
      ${champ("stop_suiveur", "Stop suiveur (%)", "Une position qui recule d'autant depuis son plus haut est vendue (TrailingStop de LEAN).", 0.01, 0.5, 0.5)}
      ${champ("drawdown_max", "Perte maximale du portefeuille (%)", "Au-delà : tout est vendu et le pilote s'arrête (coupe-circuit).", 0.02, 0.8, 1)}
      ${champ("periode_min", "Pilote : un tour toutes les (minutes)", "Le pilote analyse toute ta liste à ce rythme.", 1, 1440, 1, false)}
      <label>Profondeur du pilote<select data-reglage="profondeur_auto">
        <option value="quant">Agents quantitatifs seuls (gratuit)</option><option value="debat">+ débat IA toutes les 6 h (Claude, payant)</option></select>
        <span class="aide">Le débat IA consulte Claude ~10 fois par actif.</span></label>
      <label>IA rapide (débats)<select data-reglage="modele_rapide">${options}</select><span class="aide">Les rôles qui débattent (« quick thinking »).</span></label>
      <label>IA forte (décisions)<select data-reglage="modele_fort">${options}</select><span class="aide">Le responsable de la recherche et Néo Trader IA (« deep thinking »).</span></label>
      <label class="case-a-cocher" style="flex-direction:row"><input type="checkbox" data-reglage="validation" ${r.validation ? "checked" : ""}> Chaque ordre attend ma validation</label>
    </div>
    <div class="titre-bloc" style="padding-left:0;margin-top:14px">🔔 Alertes de Néo</div>
    <div class="reglages">
      <label class="case-a-cocher" style="flex-direction:row"><input type="checkbox" data-alerte="actif" ${r.alertes?.actif !== false ? "checked" : ""}> Me prévenir quand ça bouge fort</label>
      <label class="case-a-cocher" style="flex-direction:row"><input type="checkbox" data-alerte="voix" ${r.alertes?.voix !== false ? "checked" : ""}> Néo le dit à voix haute</label>
      <label>Portefeuille : variation sur 24 h (%)<input type="number" data-alerte="portefeuille" min="0.5" max="50" step="0.5" value="${+((r.alertes?.portefeuille ?? 0.03) * 100).toFixed(1)}"><span class="aide">Au-delà, Néo te prévient (au plus une fois toutes les 6 h).</span></label>
      <label>Un actif suivi : variation sur 24 h (%)<input type="number" data-alerte="marche" min="1" max="90" step="1" value="${+((r.alertes?.marche ?? 0.08) * 100).toFixed(0)}"><span class="aide">Si un actif s'envole ou chute d'autant (une fois toutes les 12 h par actif).</span></label>
    </div>
    <div class="titre-bloc" style="padding-left:0;margin-top:14px">Portefeuille simulé</div>
    <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
      <input id="c-initial" type="number" min="100" step="100" value="${r.capital_initial}" style="width:140px">
      <button class="bouton" id="c-reinit">Remettre à zéro avec ce capital</button>
      ${etat.portefeuille.coupe_circuit ? `<button class="bouton" id="c-rearmer" style="color:${COULEURS.or}">Réarmer le coupe-circuit</button>` : ""}
      <span class="discret">Mode : <b>${r.mode === "simulation" ? "simulation (argent fictif)" : "réel"}</b> — le mode réel viendra avec la connexion d'un exchange, chaque ordre demandant ta validation.</span>
    </div>`;
  for (const s of $("v-capital").querySelectorAll("select[data-reglage]")) s.value = r[s.dataset.reglage];
  $("v-capital").onchange = async (e) => {
    const al = e.target.closest("[data-alerte]");
    if (al) {
      const v = al.type === "checkbox" ? al.checked : Number(al.value) / 100;
      try { await api("/trading/reglages", { alertes: { [al.dataset.alerte]: v } }); toast("Alerte enregistrée"); } catch (err) { toast(err.message); }
      return rafraichir();
    }
    const el = e.target.closest("[data-reglage]");
    if (!el) return;
    const v = el.type === "checkbox" ? el.checked : el.tagName === "SELECT" ? el.value : Number(el.value) / (el.dataset.pct === "true" ? 100 : 1);
    try { await api("/trading/reglages", { [el.dataset.reglage]: v }); toast("Réglage enregistré"); } catch (err) { toast(err.message); }
    rafraichir();
  };
  $("c-reinit").onclick = async () => {
    if (!confirm("Remettre le portefeuille simulé à zéro ? Les positions et l'historique des ordres seront effacés.")) return;
    await api("/trading/reglages", { reinitialiser: true, capital_initial: Number($("c-initial").value) });
    toast("Portefeuille remis à zéro"); rafraichir();
  };
  if ($("c-rearmer")) $("c-rearmer").onclick = async () => { await api("/trading/reglages", { rearmer: true }); rafraichir(); };
}

function rendreVueMoteurs() {
  const m = rendreMoteurs.dernier || {};
  const r = etat.reglages.moteurs;
  const carte = (cle, nom, licence, role, detail) => `<div class="message"><div class="qui" style="display:flex;gap:8px;align-items:center">
      <i class="voyant ${m[cle]?.ok ? "ok" : ""}"></i>${nom} <span class="discret" style="font-weight:normal">${licence}</span>
      ${cle in r ? `<label class="case-a-cocher" style="margin-left:auto;font-weight:normal"><input type="checkbox" data-moteur="${cle}" ${r[cle] ? "checked" : ""}> utiliser</label>` : ""}</div>
      ${role}<div class="discret" style="margin-top:4px">État : ${echapper(m[cle]?.detail || "inconnu")}. ${detail}</div></div>`;
  $("v-moteurs").innerHTML =
    carte("docker", "Docker Desktop", "", "Fait tourner les trois moteurs, chacun dans son conteneur isolé.", "Après l'installation, un redémarrage du PC peut être nécessaire.") +
    carte("freqtrade", "Freqtrade", "GPL-3.0 · piloté par son API, aucun code copié", "Exécute les ordres crypto décidés par Néo (forceenter / forceexit), en dry-run : argent fictif, prix réels de l'exchange.", "Adresse : http://127.0.0.1:8080") +
    carte("hummingbot", "Hummingbot", "Apache 2.0", "La tenue de marché (market making) : une poche de capital confiée par le gestionnaire du capital.", "Adresse de son API : http://127.0.0.1:8000") +
    carte("lean", "LEAN (QuantConnect)", "Apache 2.0", "Le banc d'essai professionnel : backtests des stratégies de Néo avant de les laisser trader. Ses modèles (EmaCross, MACD, RSI, stop suiveur, perte maximale) sont déjà repris dans nos agents.", "");
  $("v-moteurs").onchange = async (e) => {
    const c = e.target.closest("[data-moteur]");
    if (!c) return;
    await api("/trading/reglages", { moteurs: { [c.dataset.moteur]: c.checked } });
    rafraichir();
  };
}

function rendreJournal() {
  $("v-journal").innerHTML = etat.journal.map((j) => `<div class="ligne-journal ${j.niveau}"><span class="discret mono">${date(j.date)}</span> ${echapper(j.texte)}</div>`).join("")
    || `<div class="vide">Le journal est vide.</div>`;
}

// ---------------------------------------------------------------- la salle des agents -----------------
let salle = { messages: [], participants: {}, parametres: null, dernier: 0, enCours: [] };
function basculerSalle(ouvrir = !document.body.classList.contains("salle-ouverte")) {
  document.body.classList.toggle("salle-ouverte", ouvrir);
  $("bouton-salle").classList.toggle("actif", ouvrir);
  localStorage.setItem("trading-salle", ouvrir ? "1" : "0");
  if (ouvrir) { chargerSalle(true); $("s-texte").focus(); }
  else { requestAnimationFrame(() => { dessinerGraphe(); rendreVue(); }); }
}
$("bouton-salle").addEventListener("click", () => basculerSalle());
const initiales = (nom) => nom.split(/\s+/).map((m) => m[0]).join("").slice(0, 2).toUpperCase();

async function chargerSalle(tout = false) {
  let d;
  try { d = await api(`/trading/salle?depuis=${tout ? 0 : salle.dernier}`); } catch { return; }
  salle.participants = d.participants;
  salle.enCours = d.en_cours;
  if (tout) salle.messages = [];
  const nouveaux = d.messages.filter((m) => !salle.messages.some((x) => x.id === m.id));
  salle.messages.push(...nouveaux);
  if (salle.messages.length) salle.dernier = salle.messages[salle.messages.length - 1].date;
  if (!salle.parametres || tout) { salle.parametres = d.parametres; remplirParametres(); }
  rendreTable();
  if (nouveaux.length || tout) rendreMessages();
  else rendreEcrit();
  const t = d.en_cours[0];
  $("s-progression").style.display = t ? "block" : "none";
  if (t) { $("s-p-texte").textContent = t.etape; $("s-p-barre").style.width = `${Math.round(t.part * 100)}%`; }
  $("s-discuter").disabled = !!t;
}
function rendreTable() {
  const p = salle.parametres;
  const parle = salle.enCours[0]?.parle;
  $("s-table").innerHTML = `<div class="siege"><div class="avatar" style="background:#e4e2ff">TOI</div>Toi</div>` +
    Object.entries(salle.participants).map(([k, a]) => `<div class="siege ${p.participants.includes(k) ? "" : "absent"} ${parle === k ? "parle" : ""}"
      data-mention="${k}" title="Interpeller : @${k}" style="color:${a.couleur}"><div class="avatar ${a.icone ? "emoji" : ""}" style="background:${a.couleur}">${a.icone || initiales(a.nom)}</div>
      <span style="color:var(--texte-2)">${a.nom}</span></div>`).join("");
}
function rendreMessages() {
  const zone = $("s-messages");
  const enBas = zone.scrollHeight - zone.scrollTop - zone.clientHeight < 80;
  zone.innerHTML = salle.messages.length ? salle.messages.map((m) => {
    if (m.auteur === "systeme") return `<div class="bulle systeme">${echapper(m.texte)}</div>`;
    if (m.auteur === "toi") return `<div class="bulle toi"><div class="qui">Toi <span>${date(m.date)}</span></div>${surligner(m.texte)}</div>`;
    const a = salle.participants[m.auteur] || { nom: m.auteur, couleur: COULEURS.violet };
    const o = m.ordre && etat ? etat.ordres.find((x) => x.id === m.ordre) : null;
    const ordre = m.ordre ? `<div class="ordre"><b style="color:${COULEURS.or}">Ordre proposé :</b> ${echapper(m.ordre_resume)}
      ${o && o.statut === "en_attente" ? `<button class="bouton" data-valider="${o.id}" style="color:${COULEURS.hausse}">Valider</button><button class="bouton" data-refuser="${o.id}">Refuser</button>`
        : `<span class="discret">${o ? (o.statut === "execute" ? "exécuté" : o.statut) : ""}</span>`}</div>` : "";
    return `<div class="bulle" style="--c:${a.couleur}"><div class="qui">${a.icone ? a.icone + " " : ""}${echapper(a.nom)} <span>${date(m.date)}</span></div>${surligner(m.texte)}${ordre}</div>`;
  }).join("") : `<div class="vide">La salle est vide. Pose une question aux agents, interpelle-en un avec @, ou laisse-les discuter entre eux.<br><br>
     Les paramètres à droite (actif, horizon, risque, budget, consignes) sont lus par tous les agents.</div>`;
  rendreEcrit();
  if (enBas || salle.messages[salle.messages.length - 1]?.auteur === "toi") zone.scrollTop = zone.scrollHeight;
}
function surligner(texte) {
  return echapper(texte).replace(/@(\w+)/g, '<b style="color:var(--violet)">@$1</b>').replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
}
function rendreEcrit() {
  document.querySelector("#s-messages .ecrit")?.remove();
  const parle = salle.enCours[0]?.parle;
  if (parle && salle.participants[parle]) {
    const div = document.createElement("div");
    div.className = "ecrit";
    div.textContent = `${salle.participants[parle].nom} écrit…`;
    $("s-messages").appendChild(div);
  }
  rendreTable();
}
function remplirParametres() {
  const p = salle.parametres;
  if (document.activeElement !== $("sp-symbole")) $("sp-symbole").value = p.symbole;
  if (document.activeElement !== $("sp-budget")) $("sp-budget").value = p.budget;
  if (document.activeElement !== $("sp-consignes")) $("sp-consignes").value = p.consignes;
  $("sp-web").checked = p.recherche_web;
  for (const c of document.querySelectorAll("#s-parametres .choix")) {
    for (const b of c.querySelectorAll("button")) b.classList.toggle("actif", String(p[c.dataset.param]) === b.dataset.valeur);
  }
  $("sp-participants").innerHTML = Object.entries(salle.participants).map(([k, a]) => `<label class="case-a-cocher">
    <input type="checkbox" data-participant="${k}" ${p.participants.includes(k) ? "checked" : ""}><i style="background:${a.couleur}"></i>${a.nom}</label>`).join("");
}
async function enregistrerParametres(champs) {
  salle.parametres = await api("/trading/salle/parametres", champs);
  remplirParametres();
  rendreTable();
}
$("s-parametres").addEventListener("click", (e) => {
  const b = e.target.closest(".choix button");
  if (b) enregistrerParametres({ [b.parentElement.dataset.param]: b.parentElement.dataset.param === "tours" ? Number(b.dataset.valeur) : b.dataset.valeur });
});
$("s-parametres").addEventListener("change", (e) => {
  const t = e.target;
  if (t.dataset.participant) {
    const liste = [...document.querySelectorAll("[data-participant]")].filter((c) => c.checked).map((c) => c.dataset.participant);
    enregistrerParametres({ participants: liste });
  } else if (t.id === "sp-web") enregistrerParametres({ recherche_web: t.checked });
  else if (t.id === "sp-symbole") enregistrerParametres({ symbole: t.value.trim().toUpperCase() });
  else if (t.id === "sp-budget") enregistrerParametres({ budget: Number(t.value) });
  else if (t.id === "sp-consignes") enregistrerParametres({ consignes: t.value }).then(() => toast("Consignes enregistrées : tous les agents les liront"));
});
$("s-table").addEventListener("click", (e) => {
  const s = e.target.closest("[data-mention]");
  if (!s) return;
  const zone = $("s-texte");
  zone.value = `@${s.dataset.mention} ` + zone.value.replace(/^@\w+\s*/, "");
  zone.focus();
});
$("s-raccourcis").addEventListener("click", (e) => {
  const b = e.target.closest("[data-texte]");
  if (b) { $("s-texte").value = b.dataset.texte; envoyerSalle(); }
});
$("s-texte").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); envoyerSalle(); }
});
$("s-texte").addEventListener("input", (e) => { e.target.style.height = "auto"; e.target.style.height = Math.min(160, e.target.scrollHeight) + "px"; });
$("s-saisie").addEventListener("submit", (e) => { e.preventDefault(); envoyerSalle(); });
async function envoyerSalle() {
  const texte = $("s-texte").value.trim();
  if (!texte) return;
  $("s-texte").value = "";
  $("s-texte").style.height = "auto";
  try { await api("/trading/salle/message", { texte }); } catch (e) { toast(e.message); }
  chargerSalle();
}
$("s-discuter").addEventListener("click", async () => {
  try { await api("/trading/salle/discuter", {}); } catch (e) { toast(e.message); }
  chargerSalle();
});
$("s-vider").addEventListener("click", async () => {
  if (!confirm("Vider la salle ? La conversation sera effacée.")) return;
  await api("/trading/salle/vider", {});
  salle.dernier = 0;
  chargerSalle(true);
});
(function bouclerSalle() {                     // rapide quand un agent parle, lent sinon
  const ouverte = document.body.classList.contains("salle-ouverte");
  if (ouverte) chargerSalle();
  setTimeout(bouclerSalle, ouverte && salle.enCours.length ? 1500 : 5000);
})();

// ---------------------------------------------------------------- rafraîchissements ---------------------
async function rafraichir() {
  try { etat = await api("/trading/etat"); } catch (e) { toast("Serveur de Néo injoignable : " + e.message); return; }
  if ($("suggestions").children.length === 0) {
    $("suggestions").innerHTML = etat.suggestions.map((s) => `<option value="${s.symbole}">${s.nom}</option>`).join("");
  }
  rendreTete();
  rendreAutonome();
  rendreEnBref();
  rendreListe();
  rendreIntervalles();
  $("nb-attente").hidden = !etat.en_attente.length;
  $("nb-attente").textContent = etat.en_attente.length;
  if (!["v-debat", "v-entrainement", "v-capital"].includes(vueActive)) rendreVue();
  if (analyse) dessinerGraphe();
  if (typeof apresRafraichir === "function") apresRafraichir();
}
window.addEventListener("resize", () => { dessinerGraphe(); rendreVue(); });

(async function demarrer() {
  await rafraichir();
  if (!etat) return;
  if (!etat.reglages.liste.includes(actif)) actif = etat.reglages.liste[0] || "BTCUSDT";
  $("a-symbole").textContent = actif;
  chargerAnalyse();
  rendreMoteurs();
  if (location.hash === "#salle" || localStorage.getItem("trading-salle") === "1") basculerSalle(true);
  setInterval(rafraichir, 6000);
  setInterval(chargerAnalyse, 45000);
  setInterval(rendreMoteurs, 20000);
})();

// ---------------------------------------------------------------- Simple / Expert, aide, première visite --
$("bouton-mode").addEventListener("click", () => {
  appliquerMode(!estSimple());
  rendreListe();
  if (analyse) rendreAnalyse(); else $("a-symbole").textContent = estSimple() ? `${infoActif(actif).icone} ${nomActif(actif)}` : actif;
  if (estSimple() && ["v-entrainement", "v-moteurs", "v-journal"].includes(vueActive)) ouvrirVue("v-portefeuille"); else rendreVue();
  toast(estSimple() ? "Affichage simple : l'essentiel, expliqué en clair" : "Affichage expert : tous les détails techniques");
});
$("bouton-aide").addEventListener("click", ouvrirAide);
appliquerMode(estSimple());
if (!localStorage.getItem("trading-visite")) setTimeout(() => visite(0), 2500);

// ---------------------------------------------------------------- le bilan de la semaine ---------------------
async function rendreBilan() {
  const zone = $("v-bilan");
  if (!rendreBilan.jours) rendreBilan.jours = 7;
  zone.innerHTML = `<div class="discret">Calcul du bilan…</div>`;
  const b = await api(`/trading/bilan?jours=${rendreBilan.jours}`).catch((e) => ({ erreur: e.message }));
  if (vueActive !== "v-bilan") return;
  if (b.erreur) { zone.innerHTML = `<div class="vide">Bilan impossible : ${echapper(b.erreur)}</div>`; return; }
  const periode = { 1: "aujourd'hui", 7: "cette semaine", 30: "ce mois-ci" }[b.jours] || `sur ${b.jours} jours`;
  const max = Math.max(1, ...b.actifs.map((a) => Math.abs(a.total)));
  const comparaison = b.spy === null ? "" : ` Pendant ce temps, le S&P 500 (les 500 plus grandes entreprises américaines) a fait <b class="${classe(b.spy)}">${pct(b.spy)}</b> :
    tes agents ont fait <b>${b.variation >= b.spy ? "mieux" : "moins bien"}</b> que si tout avait été placé dessus.`;
  zone.innerHTML = `
    <div style="display:flex;gap:6px;margin-bottom:10px">${[1, 7, 30].map((j) => `<button class="bouton ${j === b.jours ? "principal" : ""}" data-jours="${j}" style="grid-column:auto">${{ 1: "Jour", 7: "Semaine", 30: "Mois" }[j]}</button>`).join("")}</div>
    <div class="bilan-resume">${periode[0].toUpperCase() + periode.slice(1)}, ton portefeuille fictif est passé de <b>${argent(b.debut_valeur)}</b> à <b>${argent(b.fin_valeur)}</b>
      (<b class="${classe(b.variation)}">${pct(b.variation)}</b>), avec ${b.operations} opération(s).${comparaison}
      ${b.meilleur ? `<br>👍 Meilleur placement : <b>${echapper(nomActif(b.meilleur.symbole))}</b> (${argent(b.meilleur.total, 2)}).` : ""}
      ${b.pire ? ` 👎 Moins bon : <b>${echapper(nomActif(b.pire.symbole))}</b> (${argent(b.pire.total, 2)}).` : ""}</div>
    ${b.actifs.map((a) => {
      const larg = Math.abs(a.total) / max * 50;
      return `<div class="bilan-ligne"><span>${infoActif(a.symbole).icone} ${echapper(nomActif(a.symbole))}</span>
        <div class="bilan-barre"><i style="left:${a.total >= 0 ? 50 : 50 - larg}%;width:${larg}%;background:${a.total >= 0 ? COULEURS.hausse : COULEURS.baisse}"></i></div>
        <b class="n ${classe(a.total)}" style="text-align:right">${argent(a.total, 2)}</b>
        <div class="bilan-raison">${a.operations} opération(s)${a.latent ? ` · en cours : ${argent(a.latent, 2)} (pas encore vendu)` : ""}${a.raisons.length ? " · " + echapper(a.raisons[0]) : ""}</div></div>`;
    }).join("") || `<div class="vide">Aucune opération sur la période.</div>`}
    <div class="discret" style="font-size:11px;margin-top:10px">« En cours » = gain ou perte sur ce qui est encore détenu : il peut encore changer tant que ce n'est pas vendu.</div>`;
  zone.onclick = (e) => { const j = e.target.closest("[data-jours]"); if (j) { rendreBilan.jours = Number(j.dataset.jours); rendreBilan(); } };
}
