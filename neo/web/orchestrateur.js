// --- La rubrique « Orchestrateur » : quelle IA répond (en direct), le mode, le conseiller, les chiffres ---
const carteOrch = document.getElementById("carte-orch");
const panneauOrch = document.getElementById("panneau-orch");
const NIVEAUX = { rapide: "petite", courant: "courante", expert: "exigeante" };
let derniereDecision = null;

function el(balise, classe, texte) {
  const e = document.createElement(balise);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte;
  return e;
}

function majCarte(r) {
  carteOrch.replaceChildren();
  const ia = derniereDecision ? derniereDecision.ia : "Orchestrateur";
  carteOrch.append(el("span", "ia-nom", "🧭 " + ia));
  const mode = r ? r.reglages.mode : "auto";
  carteOrch.append(el("span", "ia-tokens", mode === "auto" ? "auto" : "forcé"));
  carteOrch.classList.toggle("orch-force", mode !== "auto");
  carteOrch.title = "Orchestrateur : l'IA qui répond à chaque demande"
    + (derniereDecision ? "\nDernière : " + derniereDecision.ia + " (" + derniereDecision.raison + ")" : "")
    + "\nClic : le panneau (forcer une IA, conseiller, chiffres)";
}

async function chargerOrchestrateur() {
  let r;
  try { r = await (await fetch("/orchestrateur")).json(); } catch { return; }
  if (r.decisions && r.decisions.length) derniereDecision = r.decisions[0];
  majCarte(r);
  if (panneauOrch.hidden) return;

  panneauOrch.replaceChildren();
  panneauOrch.append(el("div", "voix-titre", "MODE"));
  for (const [mode, libelle] of Object.entries(r.modes)) {
    const b = el("button", "orch-mode" + (r.reglages.mode === mode ? " actif" : ""), libelle);
    b.type = "button";
    b.addEventListener("click", () => reglerOrchestrateur({ mode }));
    panneauOrch.append(b);
  }
  panneauOrch.append(el("div", "voix-info orch-aide",
    "Automatique : petites demandes → Haiku ; questions courantes → Sonnet à l'oral, Haiku conseillé par ton IA à "
    + "l'écrit ; demandes exigeantes → ton IA. Jamais au-dessus de l'IA choisie dans sa carte."));

  panneauOrch.append(el("div", "voix-titre", "CONSEILLER (ADVISOR)"));
  const ligne = el("label", "orch-case");
  const coche = el("input"); coche.type = "checkbox"; coche.checked = r.reglages.conseiller;
  coche.addEventListener("change", () => reglerOrchestrateur({ conseiller: coche.checked }));
  ligne.append(coche, " Haiku peut consulter ton IA pour le plan (tâches auto, questions courantes à l'écrit)");
  panneauOrch.append(ligne);
  const ligneVocal = el("label", "orch-case");
  const cocheVocal = el("input"); cocheVocal.type = "checkbox"; cocheVocal.checked = r.reglages.vocal_haiku;
  cocheVocal.addEventListener("change", () => reglerOrchestrateur({ vocal_haiku: cocheVocal.checked }));
  ligneVocal.append(cocheVocal, " À l'oral aussi : Haiku conseillé par ton IA (moins cher ; quelques secondes de plus quand il consulte)");
  panneauOrch.append(ligneVocal);
  if (r.panne_conseiller) panneauOrch.append(el("div", "voix-info orch-alerte", "⚠ Refusé par l'API pour cette session : " + r.panne_conseiller));

  const s = r.resume, n = s.niveaux || {};
  panneauOrch.append(el("div", "voix-titre", "CHIFFRES"));
  panneauOrch.append(el("div", "voix-info", `${n.rapide || 0} petites · ${n.courant || 0} courantes · ${n.expert || 0} exigeantes`));
  panneauOrch.append(el("div", "voix-info", `${s.conseils || 0} consultations du conseiller` + (s.conseils_echoues ? ` (${s.conseils_echoues} échouées)` : "")));
  panneauOrch.append(el("div", "voix-info", `Économie estimée : ${s.economie_pourcent || 0} % (${(s.economie_dollars || 0).toFixed(2)} $)`
    + " — hors coût des consultations"));

  panneauOrch.append(el("div", "voix-titre", "DERNIÈRES DÉCISIONS"));
  if (!r.decisions.length) panneauOrch.append(el("div", "voix-info", "Aucune depuis le démarrage."));
  for (const d of r.decisions.slice(0, 12)) {
    const bloc = el("div", "orch-decision");
    bloc.append(el("span", "orch-heure", d.quand), el("span", "voix-nom", d.ia),
                el("span", "voix-desc", " · " + (NIVEAUX[d.niveau] || d.niveau) + (d.conseils ? " · " + d.conseils + " conseil(s)" : "")));
    bloc.title = (d.question ? "« " + d.question + " »\n" : "") + d.raison;
    panneauOrch.append(bloc);
  }
}

async function reglerOrchestrateur(corps) {
  const reponse = await fetch("/orchestrateur", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) });
  if (!reponse.ok) ajouterBulle("erreur", "Impossible de régler l'orchestrateur.");
  chargerOrchestrateur();
}

// En direct : chaque décision (événement relayé par app.js)
window.addEventListener("neo-orchestration", (e) => {
  derniereDecision = e.detail;
  majCarte(null);
  carteOrch.animate([{ boxShadow: "0 0 0 var(--violet)" }, { boxShadow: "0 0 14px var(--violet)" }, { boxShadow: "0 0 0 var(--violet)" }],
                    { duration: 700 });
  chargerOrchestrateur();
});
window.addEventListener("neo-orchestrateur-modifie", () => chargerOrchestrateur());

carteOrch.addEventListener("click", (e) => {
  e.stopPropagation();
  panneauOrch.hidden = !panneauOrch.hidden;
  if (!panneauOrch.hidden) chargerOrchestrateur();
});
panneauOrch.addEventListener("click", (e) => e.stopPropagation());
document.addEventListener("click", () => { panneauOrch.hidden = true; });
chargerOrchestrateur();
