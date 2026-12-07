// Néo Trading — les ajouts : l'onglet « Aujourd'hui », ton objectif, le film d'une journée, le thème clair,
// les notifications quand un agent achète ou vend, et les avatars des agents.
// (chargé après trading.js : il en utilise les outils — etat, api, argent, pct, nomActif…)
"use strict";

// ---------------------------------------------------------------- petits outils --------------------------------
function debutDuJour(t = Date.now() / 1000) { const d = new Date(t * 1000); d.setHours(0, 0, 0, 0); return d.getTime() / 1000; }
function valeurA(t) {                                    // la valeur du portefeuille à l'instant t (courbe du capital)
  let v = null;
  for (const p of etat.courbe) { if (p[0] > t) break; v = p[1]; }
  return v;
}
function membre(id) { return etat?.equipe?.find((m) => m.id === id); }
function avatarDe(m, repli) { return m?.icone || repli; }
function quiADecide(o) {                                 // qui a pris la décision d'une opération
  const r = o.raison || "";
  if (/^Ordre manuel/.test(r)) return { nom: "Toi", icone: "🙂" };
  if (/^Stop suiveur|^Coupe-circuit/.test(r)) { const c = membre("capital"); return { nom: c?.nom || "Gestionnaire du capital", icone: avatarDe(c, "🛡") }; }
  if (/retiré de la liste/.test(r)) return { nom: "Le Stratège", icone: "🧭" };
  const n = membre("neo");
  return { nom: n?.nom || "Néo Trader IA", icone: avatarDe(n, "🤖") };
}
function phraseOperation(o) {
  const q = quiADecide(o);
  return `${q.icone} <b>${echapper(q.nom)}</b> a ${o.sens === "achat" ? '<b class="hausse">acheté</b>' : '<b class="baisse">vendu</b>'}
    ${argent(o.montant)} de ${infoActif(o.symbole).icone} ${echapper(nomActif(o.symbole))}`;
}
const momentOrdre = (o) => o.execute_le || o.date;

// ---------------------------------------------------------------- l'onglet « Aujourd'hui » ---------------------
function rendreAujourdhui() {
  const zone = $("v-aujourdhui");
  if (zone.contains(document.activeElement) && document.activeElement.tagName === "INPUT") return;   // tu écris ton objectif
  const pf = etat.portefeuille, r = etat.reglages, a = etat.autonome || {};
  const minuit = debutDuJour();
  const avant = valeurA(minuit) ?? etat.courbe.find((p) => p[0] >= minuit)?.[1] ?? pf.total;
  const gain = pf.total - avant, gainPct = avant ? pf.total / avant - 1 : 0;
  const ops = etat.ordres.filter((o) => o.statut === "execute" && momentOrdre(o) >= minuit);

  const plan = [];
  if (a.actif) {
    const occupe = (etat.taches || []).find((t) => t.type.startsWith("autonome-"));
    plan.push(occupe ? `🤖 En ce moment : ${echapper(occupe.etape.toLowerCase())}…`
      : `🤖 Mode autonome : prochaine vérification vers <b>${heure((etat.dernier_tour || Date.now() / 1000) + r.periode_min * 60)}</b>.`);
  } else if (r.pilote) {
    plan.push(`🕹 Pilote allumé : prochaine vérification vers <b>${heure((etat.dernier_tour || Date.now() / 1000) + r.periode_min * 60)}</b>.`);
  } else {
    plan.push(`⏸ Tout est à l'arrêt : ils ne feront rien tant que tu n'actives pas <b>🤖 Autonome</b> ou <b>Pilote auto</b>.`);
  }
  for (const s of r.liste) {
    const an = analyseDe(s);
    const d = an?.decision_finale || an?.decision;
    if (!d || d === "CONSERVER") continue;
    const ferme = etat.horaires?.[s] && !etat.horaires[s][0];
    const verbe = { "ACHAT FORT": "acheter franchement", "ACHAT": "acheter un peu", "ALLÉGER": "en revendre une partie", "VENTE": "tout vendre" }[d];
    if (verbe) plan.push(`${infoActif(s).icone} ${echapper(nomActif(s))} : ils pensent <b class="${/ACHAT/.test(d) ? "hausse" : "baisse"}">${verbe}</b>${ferme ? " (à l'ouverture de la Bourse)" : ""}.`);
  }
  for (const p of pf.positions) {
    if (p.gain_pct < -0.05) plan.push(`👀 ${echapper(nomActif(p.symbole))} est surveillé de près (${pct(p.gain_pct)}) : le filet de sécurité vend si la baisse continue.`);
  }
  if (etat.en_attente.length) plan.push(`⏳ <b>${etat.en_attente.length}</b> opération(s) attendent ta validation (onglet Opérations).`);

  zone.innerHTML = `<div class="jour-grille">
    <div class="jour-carte">
      <small>Aujourd'hui</small>
      <div class="jour-chiffre ${classe(gain)}">${gain > 0 ? "+" : ""}${argent(gain, 2)}</div>
      <div class="${classe(gainPct)}">${pct(gainPct)} depuis minuit</div>
      <div class="discret" style="margin-top:6px">Portefeuille : <b>${argent(pf.total)}</b></div>
      <button class="bouton" id="b-film" style="margin-top:10px">🎬 Rejouer une journée</button>
    </div>
    <div class="jour-carte">
      <small>Ce qu'ils ont fait aujourd'hui</small>
      ${ops.length ? ops.slice(0, 6).map((o) => `<div class="jour-op"><span class="mono discret">${heure(momentOrdre(o))}</span> ${phraseOperation(o)}
          <div class="discret">${echapper(raisonSimple(o))}</div></div>`).join("") + (ops.length > 6 ? `<div class="discret">… et ${ops.length - 6} autre(s) (onglet Opérations).</div>` : "")
        : `<div class="discret">Aucune opération aujourd'hui pour l'instant.</div>`}
    </div>
    <div class="jour-carte">
      <small>Ce qu'ils prévoient</small>
      ${plan.map((p) => `<div class="jour-plan">${p}</div>`).join("")}
    </div>
    <div class="jour-carte" id="carte-objectif">${htmlObjectif()}</div>
  </div>`;
}

function htmlObjectif() {
  const o = etat.objectif;
  if (!o) {
    return `<small>Ton objectif</small>
      <div class="discret">Fixe-leur un but : ils en tiennent compte (prudents s'ils sont en avance, plus attentifs aux occasions s'ils sont en retard),
        sans jamais dépasser tes limites.</div>
      <div class="ligne-objectif">Gagner <input id="obj-pct" type="number" min="0.5" max="100" step="0.5" value="5"> %
        en <input id="obj-mois" type="number" min="1" max="36" step="1" value="3"> mois</div>
      <button class="bouton principal" id="obj-fixer">🎯 Fixer l'objectif</button>`;
  }
  const prog = Math.min(1, Math.max(0, o.progression));
  const repere = o.pct ? Math.min(100, Math.max(0, o.attendu / o.pct * 100)) : 0;
  const libelle = { atteint: "🎉 Objectif atteint !", avance: "👍 En avance sur le rythme", retard: "🐢 Un peu en retard sur le rythme" }[o.rythme];
  return `<small>Ton objectif</small>
    <div class="jour-chiffre">${pct(o.pct, 1)} <span class="discret" style="font-size:13px">en ${o.mois} mois</span></div>
    <div class="barre-objectif" title="Le trait blanc : où il faudrait en être aujourd'hui"><i style="width:${prog * 100}%"></i><b style="left:${repere}%"></b></div>
    <div><b>${libelle}</b> : <span class="${classe(o.realise)}">${pct(o.realise)}</span> gagnés, ${pct(o.attendu)} prévus à ce jour.</div>
    <div class="discret" style="margin-top:4px">Jusqu'au ${new Date(o.fin * 1000).toLocaleDateString("fr-FR")} ·
      <a href="#" id="obj-retirer">changer d'objectif</a></div>`;
}

$("v-aujourdhui").addEventListener("click", async (e) => {
  if (e.target.closest("#b-film")) return ouvrirFilm();
  if (e.target.closest("#obj-fixer")) {
    try {
      await api("/trading/reglages", { objectif: { pct: Number($("obj-pct").value) || 5, mois: Number($("obj-mois").value) || 3 } });
      toast("Objectif fixé : les agents en tiendront compte.");
    } catch (err) { toast(err.message); }
    return rafraichir();
  }
  if (e.target.closest("#obj-retirer")) {
    e.preventDefault();
    try { await api("/trading/reglages", { objectif: null }); } catch (err) { toast(err.message); }
    rafraichir();
  }
});

// ---------------------------------------------------------------- le film d'une journée ------------------------
function ouvrirFilm() {
  const jours = [...new Set(etat.courbe.map((p) => debutDuJour(p[0])))].sort((a, b) => b - a);
  if (!jours.length) return toast("Pas encore de journée à rejouer : la courbe du capital est vide.");
  const fond = document.createElement("div");
  fond.className = "fenetre-film";
  fond.innerHTML = `<div class="carte-aide carte-film">
    <button class="fermer" title="Fermer">✕</button>
    <h2>🎬 Rejouer une journée</h2>
    <div class="film-commandes">
      <select id="film-jour">${jours.map((j) => `<option value="${j}">${new Date(j * 1000).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })}</option>`).join("")}</select>
      <button class="bouton principal" id="film-lecture" style="grid-column:auto">▶ Lecture</button>
      <select id="film-vitesse"><option value="40">Lent</option><option value="20" selected>Normal</option><option value="8">Rapide</option></select>
      <span class="mono" id="film-heure"></span>
    </div>
    <canvas id="film-graphe"></canvas>
    <div id="film-ops"></div>
  </div>`;
  document.body.appendChild(fond);
  const film = { jour: jours[0], t: 0, lecture: false, dernier: 0 };
  const charger = () => {
    film.pts = etat.courbe.filter((p) => p[0] >= film.jour && p[0] < film.jour + 86400);
    film.ops = etat.ordres.filter((o) => o.statut === "execute" && momentOrdre(o) >= film.jour && momentOrdre(o) < film.jour + 86400)
      .sort((a, b) => momentOrdre(a) - momentOrdre(b));
    film.debut = film.pts[0]?.[0] ?? film.jour;
    film.fin = Math.max(film.pts[film.pts.length - 1]?.[0] ?? film.jour, ...film.ops.map(momentOrdre));
    film.t = film.debut;
    film.montres = 0;
    $("film-ops").innerHTML = film.ops.length ? "" : `<div class="discret">Aucune opération ce jour-là : seule la valeur du portefeuille a bougé.</div>`;
    dessiner();
  };
  const dessiner = () => {
    const { ctx, l, h } = preparerToile($("film-graphe"));
    const pts = film.pts;
    if (pts.length < 2) { ctx.fillStyle = COULEURS.texte3; ctx.font = "13px Segoe UI"; ctx.fillText("Pas assez de points ce jour-là.", 14, 30); return; }
    const marge = { g: 10, d: 80, h: 16, b: 22 };
    let mini = Math.min(...pts.map((p) => p[1])), maxi = Math.max(...pts.map((p) => p[1]));
    const e = (maxi - mini) || maxi * 0.002 || 1; mini -= e * 0.15; maxi += e * 0.15;
    const x = (t) => marge.g + (t - film.debut) / Math.max(1, film.fin - film.debut) * (l - marge.g - marge.d);
    const y = (v) => marge.h + (1 - (v - mini) / (maxi - mini)) * (h - marge.h - marge.b);
    ctx.font = "11px Consolas, monospace"; ctx.textBaseline = "middle";
    for (let k = 0; k <= 4; k++) {
      const v = mini + (maxi - mini) * k / 4;
      ctx.strokeStyle = COULEURS.grille; ctx.beginPath(); ctx.moveTo(marge.g, y(v)); ctx.lineTo(l - marge.d, y(v)); ctx.stroke();
      ctx.fillStyle = COULEURS.texte3; ctx.fillText(argent(v), l - marge.d + 6, y(v));
    }
    const vus = pts.filter((p) => p[0] <= film.t);
    const monte = vus.length && vus[vus.length - 1][1] >= pts[0][1];
    ctx.strokeStyle = monte ? COULEURS.hausse : COULEURS.baisse; ctx.lineWidth = 2;
    ctx.beginPath(); vus.forEach((p, i) => (i ? ctx.lineTo(x(p[0]), y(p[1])) : ctx.moveTo(x(p[0]), y(p[1])))); ctx.stroke();
    if (vus.length) {
      const p = vus[vus.length - 1];
      ctx.fillStyle = ctx.strokeStyle; ctx.beginPath(); ctx.arc(x(p[0]), y(p[1]), 4, 0, 7); ctx.fill();
      ctx.fillStyle = COULEURS.texte; ctx.font = "12px Segoe UI"; ctx.fillText(argent(p[1], 2), Math.min(x(p[0]) + 8, l - marge.d - 80), y(p[1]) - 12);
    }
    for (const o of film.ops) {
      const t = momentOrdre(o);
      if (t > film.t) break;
      const xx = x(t), achat = o.sens === "achat", yy = y(valeurA(t) ?? pts[0][1]) + (achat ? 14 : -14);
      ctx.fillStyle = achat ? COULEURS.hausse : COULEURS.baisse;
      ctx.beginPath();
      if (achat) { ctx.moveTo(xx, yy - 6); ctx.lineTo(xx - 6, yy + 5); ctx.lineTo(xx + 6, yy + 5); }
      else { ctx.moveTo(xx, yy + 6); ctx.lineTo(xx - 6, yy - 5); ctx.lineTo(xx + 6, yy - 5); }
      ctx.fill();
    }
    ctx.fillStyle = COULEURS.texte3; ctx.font = "11px Segoe UI";
    ctx.fillText(heure(film.debut), marge.g, h - 8); ctx.fillText(heure(film.fin), l - marge.d - 34, h - 8);
    $("film-heure").textContent = heure(film.t);
    while (film.montres < film.ops.length && momentOrdre(film.ops[film.montres]) <= film.t) {   // les opérations apparaissent
      const o = film.ops[film.montres++];
      const div = document.createElement("div");
      div.className = "jour-op apparait";
      div.innerHTML = `<span class="mono discret">${heure(momentOrdre(o))}</span> ${phraseOperation(o)}<div class="discret">${echapper(raisonSimple(o))}</div>`;
      $("film-ops").prepend(div);
    }
  };
  const image = (maintenant) => {
    if (!film.lecture || !document.body.contains(fond)) return;
    const dt = (maintenant - (film.dernier || maintenant)) / 1000;
    film.dernier = maintenant;
    film.t = Math.min(film.fin, film.t + dt * (film.fin - film.debut) / Number($("film-vitesse").value));
    dessiner();
    if (film.t >= film.fin) { film.lecture = false; $("film-lecture").textContent = "↺ Revoir"; return; }
    requestAnimationFrame(image);
  };
  fond.addEventListener("click", (e) => {
    if (e.target === fond || e.target.closest(".fermer")) { film.lecture = false; fond.remove(); return; }
    if (e.target.closest("#film-lecture")) {
      if (film.t >= film.fin) charger();
      film.lecture = !film.lecture;
      film.dernier = 0;
      $("film-lecture").textContent = film.lecture ? "⏸ Pause" : "▶ Lecture";
      if (film.lecture) requestAnimationFrame(image);
    }
  });
  $("film-jour").addEventListener("change", (e) => {
    film.jour = Number(e.target.value); film.lecture = false; $("film-lecture").textContent = "▶ Lecture"; charger();
  });
  charger();
}

// ---------------------------------------------------------------- thème clair / sombre ------------------------
const COULEURS_SOMBRES = { ...COULEURS };
const COULEURS_CLAIRES = { texte: "#1d1b33", texte2: "#4a4770", texte3: "#7a77a0", grille: "rgba(60, 50, 120, 0.09)", fond: "#ffffff",
                           hausse: "#12a368", baisse: "#e0284f", violet: "#6b4fd8", cyan: "#0a8fb8", or: "#c98a00" };
function appliquerTheme(clair) {
  document.body.classList.toggle("clair", clair);
  Object.assign(COULEURS, clair ? COULEURS_CLAIRES : COULEURS_SOMBRES);
  localStorage.setItem("trading-theme", clair ? "clair" : "sombre");
  $("bouton-theme").textContent = clair ? "🌙 Sombre" : "☀ Clair";
  if (analyse) dessinerGraphe();
  if (etat) rendreVue();
}
$("bouton-theme").addEventListener("click", () => appliquerTheme(!document.body.classList.contains("clair")));
appliquerTheme(localStorage.getItem("trading-theme") === "clair");

// ---------------------------------------------------------------- notifications : un agent achète ou vend ------
let ordresConnus = null;
const notificationsActives = () => localStorage.getItem("trading-notifs") !== "non";
function afficherCloche() {
  $("bouton-notifs").textContent = notificationsActives() ? "🔔" : "🔕";
  $("bouton-notifs").title = notificationsActives() ? "Notifications activées : un son et une bulle quand un agent achète ou vend (clic pour couper)"
                                                     : "Notifications coupées (clic pour les activer)";
}
$("bouton-notifs").addEventListener("click", () => {
  localStorage.setItem("trading-notifs", notificationsActives() ? "non" : "oui");
  afficherCloche();
  if (notificationsActives()) {
    if ("Notification" in window && Notification.permission === "default") Notification.requestPermission();
    sonOperation("achat");
    toast("Notifications activées : tu seras prévenu à chaque achat ou vente.");
  }
});
afficherCloche();

let audio = null;
function sonOperation(sens) {                            // deux notes : qui montent pour un achat, qui descendent pour une vente
  try {
    audio = audio || new AudioContext();
    const notes = sens === "achat" ? [660, 880] : [660, 494];
    notes.forEach((f, i) => {
      const o = audio.createOscillator(), g = audio.createGain();
      o.type = "sine"; o.frequency.value = f;
      const t = audio.currentTime + i * 0.14;
      g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.18, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.22);
      o.connect(g).connect(audio.destination); o.start(t); o.stop(t + 0.25);
    });
  } catch { /* son indisponible */ }
}
function bulleOperation(o) {
  const zone = $("notifs");
  const div = document.createElement("div");
  div.className = `notif ${o.sens}`;
  div.innerHTML = `${phraseOperation(o)}<div class="discret">${echapper(raisonSimple(o))}</div>`;
  div.addEventListener("click", () => { div.remove(); choisirActif(o.symbole); });
  zone.prepend(div);
  setTimeout(() => div.classList.add("part"), 9000);
  setTimeout(() => div.remove(), 9600);
  if (document.hidden && "Notification" in window && Notification.permission === "granted") {
    const q = quiADecide(o);
    new Notification("Néo Trading", { body: `${q.nom} a ${o.sens === "achat" ? "acheté" : "vendu"} ${argent(o.montant)} de ${nomActif(o.symbole)}` });
  }
}
function surveillerOperations() {
  const executes = etat.ordres.filter((o) => o.statut === "execute");
  if (ordresConnus && notificationsActives()) {
    const nouveaux = executes.filter((o) => !ordresConnus.has(o.id)).slice(0, 3);
    nouveaux.forEach(bulleOperation);
    if (nouveaux.length) sonOperation(nouveaux[0].sens);
  }
  ordresConnus = new Set(executes.map((o) => o.id));
}

// appelé par rafraichir() (trading.js) après chaque mise à jour
function apresRafraichir() {
  surveillerOperations();
}
