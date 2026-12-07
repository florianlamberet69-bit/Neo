// Agents › Développeur vocal : l'agent qui relit vos échanges vocaux, ajuste les réglages de la conversation
// et liste les corrections de code à faire. (creerElement vient de meteo.js, ajouterBulle de app.js)
(() => {
  const fenetre = document.getElementById("p-developpeur");
  const zone = fenetre?.querySelector(".outil-contenu");
  if (!zone) return;
  let donnees = null;

  async function charger() {
    try { donnees = await (await fetch("/developpeur")).json(); } catch { donnees = null; }
    dessiner();
  }
  const envoyer = async (url, corps = {}) => {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { ajouterBulle("erreur", d.erreur || "Le développeur vocal n'a pas pu le faire."); return null; }
    return d;
  };
  const bouton = (texte, titre, action, classe = "") => {
    const b = creerElement("button", "fiches-bouton " + classe, texte);
    b.type = "button"; b.title = titre;
    b.addEventListener("click", action);
    return b;
  };

  function dessiner() {
    zone.replaceChildren();
    if (!donnees) { zone.append(creerElement("div", "fiches-vide", "Le développeur vocal est injoignable.")); return; }
    const barre = creerElement("div", "conteur-barre");
    const go = bouton(donnees.en_cours ? "🔍 IL ANALYSE…" : "🔍 ANALYSER MAINTENANT",
      "Il relit le journal de vos échanges vocaux et les temps de réponse, en discute avec l'IA et améliore Néo",
      async () => { if (await envoyer("/developpeur/analyser")) { donnees.en_cours = true; dessiner(); } }, "fiches-ajouter");
    go.disabled = donnees.en_cours;
    const quand = donnees.derniere_analyse
      ? "Dernière analyse : " + new Date(donnees.derniere_analyse * 1000).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" })
      : "Pas encore d'analyse (il en fait une par jour, après vos conversations).";
    barre.append(go, creerElement("span", "conteur-resume", quand));
    zone.append(barre);

    // Les réglages qu'il ajuste tout seul
    const regl = creerElement("div", "conteur-parametres");
    regl.append(creerElement("div", "conteur-titre", "RÉGLAGES QU'IL AJUSTE TOUT SEUL"));
    for (const r of donnees.reglages) {
      const l = creerElement("div", "dev-reglage");
      const change = r.valeur !== r.depart;
      l.append(creerElement("b", change ? "dev-change" : "", `${r.valeur}`),
               creerElement("span", "", ` ${r.explication} (départ ${r.depart}, entre ${r.min} et ${r.max})`));
      if (change) l.append(bouton("↺", "Remettre la valeur de départ", async () => {
        const d = await envoyer("/developpeur/remettre", { cle: r.cle });
        if (d) { donnees = d; dessiner(); }
      }, "petit"));
      regl.append(l);
    }
    zone.append(regl);

    // Ses rapports
    if (!donnees.rapports.length) zone.append(creerElement("div", "fiches-vide",
      "Aucun rapport pour l'instant. Parle un peu avec Néo, puis clique sur « Analyser maintenant »."));
    for (const r of donnees.rapports) {
      const c = creerElement("div", "conteur-histoire dev-rapport");
      c.append(creerElement("div", "titre", "📋 " + r.date), creerElement("div", "resume", r.resume || ""));
      const liste = (titre, elements) => {
        if (!elements?.length) return;
        c.append(creerElement("div", "meta", titre));
        const ul = creerElement("ul");
        for (const e of elements) ul.append(creerElement("li", "", e));
        c.append(ul);
      };
      liste("CE QU'IL A CONSTATÉ", r.diagnostic);
      liste("CE QU'IL A RÉGLÉ LUI-MÊME", r.changements);
      liste("CORRECTIONS DE CODE PROPOSÉES (à confier à Claude Code)", r.suggestions);
      if (r.suggestions?.length) c.append(bouton("📋 COPIER LES CORRECTIONS", "Copier pour les donner à Claude Code", () => {
        navigator.clipboard?.writeText("Corrections proposées par le développeur vocal de Néo (" + r.date + ") :\n- " + r.suggestions.join("\n- "));
        ajouterBulle("systeme", "📋 Corrections copiées : colle-les à Claude Code.");
      }));
      zone.append(c);
    }
  }

  let etaitOuverte = false;
  new MutationObserver(() => {
    const ouverte = fenetre.classList.contains("ouverte");
    if (ouverte && !etaitOuverte) charger();
    etaitOuverte = ouverte;
  }).observe(fenetre, { attributes: true, attributeFilter: ["class"] });
  window.addEventListener("neo-evenement", (e) => {
    const a = e.detail || {};
    if (a.type === "developpeur") {
      if (a.etat === "fini") ajouterBulle("systeme", "🛠️ Le développeur vocal a fini son analyse : Agents › Développeur vocal.");
      if (a.etat === "erreur") ajouterBulle("erreur", "Le développeur vocal n'a pas pu analyser (IA injoignable ?).");
      charger();
    }
  });
})();
