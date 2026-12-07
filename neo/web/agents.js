// Les agents : fenêtres Assistants, Tâches auto et Journal, et l'étiquette de l'assistant actif
// dans la fenêtre Communication. (creerElement vient de meteo.js, ajouterBulle de app.js)
(() => {
  const zoneAssistants = document.querySelector("#p-assistants .outil-contenu");
  const zoneTaches = document.querySelector("#p-automatiques .outil-contenu");
  const zoneJournal = document.querySelector("#p-journal-auto .outil-contenu");
  const etiquette = document.getElementById("assistant-actif");
  const JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];
  let donnees = null;
  let editionAssistant = null, editionTache = null;      // null, "nouveau" ou l'objet modifié
  const ouverts = new Set();                              // les résultats du journal affichés en entier

  const crayon = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2">'
    + '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M14 6l4 4"/></svg>';
  const couleur = (nom) => `var(--${nom || "violet"})`;

  async function envoyer(adresse, corps = {}) {
    const reponse = await fetch(adresse, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps),
    });
    const details = await reponse.json().catch(() => ({}));
    if (!reponse.ok) ajouterBulle("erreur", details.erreur || "Action impossible.");
    return reponse.ok;
  }

  function bouton(classe, texte, action, titre) {
    const b = creerElement("button", "fiches-bouton " + classe, texte);
    b.type = "button";
    if (titre) b.title = titre;
    b.addEventListener("click", (e) => { e.stopPropagation(); action(); });
    return b;
  }

  function boutonsCarte(modifier, supprimer) {
    const m = bouton("fiche-modifier", "", modifier, "Modifier");
    m.innerHTML = crayon;
    return [m, bouton("fiche-supprimer", "×", supprimer, "Supprimer")];
  }

  // Un champ de formulaire avec son libellé
  function champ(libelle, saisie, large = false) {
    const bloc = creerElement("label", "fiches-champ" + (large ? " large" : ""));
    bloc.append(creerElement("span", "", libelle), saisie);
    return bloc;
  }

  function liste(options, valeur) {
    const s = creerElement("select");
    for (const [v, texte] of options) s.append(new Option(texte, v));
    s.value = valeur ?? options[0][0];
    return s;
  }

  const dateLisible = (d) => new Date(d.replace(" ", "T")).toLocaleDateString("fr-FR",
    { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

  async function charger() {
    donnees = await (await fetch("/agents")).json();
    afficherEtiquette();
    afficherAssistants();
    afficherTaches();
    afficherJournal();
  }

  // --- L'étiquette dans la fenêtre Communication ---

  function afficherEtiquette() {
    const a = donnees.assistants.find((x) => x.id === donnees.actif);
    etiquette.hidden = !a;
    if (a) {
      etiquette.textContent = "● " + a.nom;
      etiquette.style.setProperty("--accent", couleur(a.couleur));
    }
  }
  etiquette.addEventListener("click", () => envoyer("/agents/actif", { id: null }));

  // --- Les assistants ---

  function afficherAssistants() {
    if (editionAssistant) return zoneAssistants.replaceChildren(formulaireAssistant());
    const barre = creerElement("div", "fiches-barre");
    barre.append(creerElement("div", "fiches-stats outil-aide", "Clique sur un assistant pour lui parler."),
                 bouton("", "+ NOUVEL ASSISTANT", () => { editionAssistant = "nouveau"; afficherAssistants(); }));
    const cartes = creerElement("div", "fiches-liste");
    const neo = creerElement("div", "fiche agent-carte" + (donnees.actif ? "" : " actif"));
    neo.style.setProperty("--accent", "var(--cyan)");
    neo.append(creerElement("div", "fiche-corps"));
    neo.firstChild.append(creerElement("div", "fiche-titre", "Néo" + (donnees.actif ? "" : "  · ACTIF")),
                          creerElement("div", "fiche-details", "L'assistant normal, sans spécialité"));
    neo.addEventListener("click", () => donnees.actif && envoyer("/agents/actif", { id: null }));
    cartes.append(neo);
    for (const a of donnees.assistants) {
      const actif = a.id === donnees.actif;
      const carte = creerElement("div", "fiche agent-carte" + (actif ? " actif" : ""));
      carte.style.setProperty("--accent", couleur(a.couleur));
      const corps = creerElement("div", "fiche-corps");
      corps.append(creerElement("div", "fiche-titre", a.nom + (actif ? "  · ACTIF" : "")),
                   creerElement("div", "fiche-details", a.description || ""));
      carte.append(corps, boutonLiseuse(a.nom,
        [a.description, a.consignes ? "Consignes :\n" + a.consignes : "",
         a.infos ? "Ce qu'il doit savoir :\n" + a.infos : ""].filter(Boolean).join("\n\n")), ...boutonsCarte(
        () => { editionAssistant = a; afficherAssistants(); },
        () => confirm(`Supprimer l'assistant « ${a.nom} » ?`) && envoyer(`/agents/assistants/${a.id}/supprimer`)));
      carte.title = actif ? "Assistant actif" : "Clic : parler à " + a.nom;
      carte.addEventListener("click", () => !actif && envoyer("/agents/actif", { id: a.id }));
      cartes.append(carte);
    }
    zoneAssistants.replaceChildren(barre, cartes);
  }

  function formulaireAssistant() {
    const a = editionAssistant === "nouveau" ? null : editionAssistant;
    const form = creerElement("form", "fiches-form");
    const nom = creerElement("input"); nom.maxLength = 40; nom.value = a?.nom || "";
    const description = creerElement("input"); description.maxLength = 120; description.value = a?.description || "";
    const teinte = liste(donnees.couleurs.map((c) => [c, c]), a?.couleur || "violet");
    const consignes = creerElement("textarea"); consignes.value = a?.consignes || "";
    consignes.placeholder = "Ex. : Tu es mon coach sportif. Tu me proposes des séances adaptées...";
    consignes.style.minHeight = "140px";
    const infos = creerElement("textarea"); infos.value = a?.infos || "";
    infos.placeholder = "Ex. : Ange a 4 ans, adore les renards et les étoiles, a un peu peur du noir. "
                      + "Son doudou s'appelle Lapinou. Pas d'histoires de loups.";
    infos.style.minHeight = "90px";
    const grille = creerElement("div", "fiches-grille");
    grille.append(champ("Nom *", nom), champ("Couleur", teinte), champ("Spécialité (courte)", description, true),
                  champ("Consignes : son rôle, son ton, ce qu'il doit faire *", consignes, true),
                  champ("Ce qu'il doit savoir : des informations que tu lui transmets (il les lit à chaque fois)", infos, true));
    const boutons = creerElement("div", "fiches-form-boutons");
    const ok = creerElement("button", "fiches-bouton fiches-valider", "ENREGISTRER"); ok.type = "submit";
    boutons.append(bouton("", "ANNULER", () => { editionAssistant = null; afficherAssistants(); }), ok);
    form.append(creerElement("div", "fiches-form-titre", a ? "Modifier l'assistant" : "Nouvel assistant"), grille, boutons);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const corps = { nom: nom.value, description: description.value, couleur: teinte.value, consignes: consignes.value,
                      infos: infos.value };
      if (await envoyer(a ? `/agents/assistants/${a.id}` : "/agents/assistants", corps)) {
        editionAssistant = null;
        charger();
      }
    });
    return form;
  }

  // --- Les tâches automatiques ---

  function quand(t) {
    if (t.frequence === "hebdomadaire") return `Chaque ${JOURS[t.jour ?? 0]} à ${t.heure}`;
    if (t.frequence === "mensuel") return `Le ${t.jour ?? 1} de chaque mois à ${t.heure}`;
    return `Chaque jour à ${t.heure}`;
  }

  function afficherTaches() {
    if (editionTache) return zoneTaches.replaceChildren(formulaireTache());
    const barre = creerElement("div", "fiches-barre");
    barre.append(creerElement("div", "fiches-stats outil-aide", "Néo les exécute seul, à l'heure prévue, tant qu'il est lancé."),
                 bouton("", "+ NOUVELLE TÂCHE", () => { editionTache = "nouveau"; afficherTaches(); }));
    const cartes = creerElement("div", "fiches-liste");
    if (!donnees.taches.length) cartes.append(creerElement("div", "fiches-vide", "Aucune tâche automatique."));
    for (const t of donnees.taches) {
      const carte = creerElement("div", "fiche" + (t.actif ? "" : " terminee-legere"));
      const coche = creerElement("input", "fiche-coche");
      coche.type = "checkbox";
      coche.checked = Boolean(t.actif);
      coche.title = t.actif ? "Active (clic : désactiver)" : "Désactivée (clic : activer)";
      coche.addEventListener("change", () => envoyer(`/agents/taches/${t.id}`, { actif: coche.checked }));
      const agent = donnees.assistants.find((a) => a.id === t.agent);
      const details = [quand(t), donnees.modeles[t.modele] || t.modele, agent ? "par " + agent.nom : null,
                       t.voix ? "à voix haute" : null, t.lot ? "en lot (½ prix)" : null, t.actif ? "prochaine : " + dateLisible(t.prochaine) : "désactivée"];
      const corps = creerElement("div", "fiche-corps");
      corps.append(creerElement("div", "fiche-titre", t.nom),
                   creerElement("div", "fiche-details", details.filter(Boolean).join(" · ")),
                   creerElement("div", "fiche-details tache-consigne", t.consigne));
      const lancer = bouton("tache-lancer", "LANCER", async () => {
        if (await envoyer(`/agents/taches/${t.id}/lancer`)) ajouterBulle("systeme", `Tâche lancée : ${t.nom}`);
      }, "L'exécuter maintenant pour essayer");
      const lire = boutonLiseuse(t.nom, details.filter(Boolean).join(" · ") + "\n\nConsigne :\n" + t.consigne);
      carte.append(coche, corps, lancer, lire, ...boutonsCarte(
        () => { editionTache = t; afficherTaches(); },
        () => confirm(`Supprimer la tâche « ${t.nom} » ?`) && envoyer(`/agents/taches/${t.id}/supprimer`)));
      cartes.append(carte);
    }
    zoneTaches.replaceChildren(barre, cartes);
  }

  function formulaireTache() {
    const t = editionTache === "nouveau" ? null : editionTache;
    const form = creerElement("form", "fiches-form");
    const nom = creerElement("input"); nom.maxLength = 60; nom.value = t?.nom || "";
    const consigne = creerElement("textarea"); consigne.value = t?.consigne || "";
    consigne.placeholder = "Ex. : Fais-moi la liste des tâches en retard et propose un ordre pour les rattraper.";
    const frequence = liste([["quotidien", "Chaque jour"], ["hebdomadaire", "Chaque semaine"], ["mensuel", "Chaque mois"]], t?.frequence);
    const jour = creerElement("select");
    const heure = creerElement("input"); heure.type = "time"; heure.value = t?.heure || "08:00";
    const blocJour = champ("Jour", jour);
    const majJours = (valeur) => {           // les choix du jour dépendent de la fréquence
      const f = frequence.value;
      blocJour.hidden = f === "quotidien";
      const options = f === "hebdomadaire" ? JOURS.map((j, i) => [i, j]) : [...Array(28)].map((_, i) => [i + 1, "le " + (i + 1)]);
      jour.replaceChildren(...options.map(([v, texte]) => new Option(texte, v)));
      jour.value = valeur ?? options[0][0];
    };
    majJours(t?.jour ?? undefined);
    frequence.addEventListener("change", () => majJours());
    const agent = liste([["", "Néo"], ...donnees.assistants.map((a) => [a.id, a.nom])], t?.agent || "");
    const modele = liste(Object.entries(donnees.modeles), t?.modele || "claude-haiku-5-5");
    const voix = creerElement("input"); voix.type = "checkbox"; voix.checked = Boolean(t?.voix);
    const actif = creerElement("input"); actif.type = "checkbox"; actif.checked = t ? Boolean(t.actif) : true;
    const lot = creerElement("input"); lot.type = "checkbox"; lot.checked = Boolean(t?.lot);
    const caseLot = champ("Économique : API Batch, moitié prix, résultat en différé (souvent < 1 h)", lot);
    caseLot.classList.add("case");
    const caseVoix = champ("Lire le résultat à voix haute", voix); caseVoix.classList.add("case");
    const caseActif = champ("Active", actif); caseActif.classList.add("case");
    const grille = creerElement("div", "fiches-grille");
    grille.append(champ("Nom *", nom), champ("Fréquence", frequence), blocJour, champ("Heure", heure),
                  champ("Exécutée par", agent), champ("IA (Haiku = la moins chère)", modele),
                  champ("Consigne : ce que Néo doit faire *", consigne, true), caseVoix, caseLot, caseActif);
    const boutons = creerElement("div", "fiches-form-boutons");
    const ok = creerElement("button", "fiches-bouton fiches-valider", "ENREGISTRER"); ok.type = "submit";
    boutons.append(bouton("", "ANNULER", () => { editionTache = null; afficherTaches(); }), ok);
    form.append(creerElement("div", "fiches-form-titre", t ? "Modifier la tâche" : "Nouvelle tâche automatique"), grille, boutons);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const corps = { nom: nom.value, consigne: consigne.value, frequence: frequence.value, heure: heure.value,
                      agent: agent.value || null, modele: modele.value, voix: voix.checked, lot: lot.checked, actif: actif.checked };
      if (frequence.value !== "quotidien") corps.jour = Number(jour.value);
      if (await envoyer(t ? `/agents/taches/${t.id}` : "/agents/taches", corps)) {
        editionTache = null;
        charger();
      }
    });
    return form;
  }

  // --- Le journal des tâches ---

  function afficherJournal() {
    const barre = creerElement("div", "fiches-barre");
    barre.append(creerElement("div", "fiches-stats outil-aide", `${donnees.journal.length} résultat(s) · clic sur un résultat pour le lire en entier`));
    if (donnees.journal.length) {
      barre.append(bouton("", "VIDER", () => confirm("Vider le journal des tâches ?") && envoyer("/agents/journal/vider")));
    }
    const cartes = creerElement("div", "fiches-liste");
    if (!donnees.journal.length) cartes.append(creerElement("div", "fiches-vide", "Aucun résultat pour l'instant."));
    for (const j of donnees.journal) {
      const carte = creerElement("div", "fiche journal-carte" + (j.erreur ? " journal-erreur" : "") + (ouverts.has(j.id) ? " ouvert" : ""));
      const corps = creerElement("div", "fiche-corps");
      corps.append(creerElement("div", "fiche-titre", `${j.nom} · ${dateLisible(j.date)}`),
                   creerElement("div", "fiche-details journal-texte", j.erreur || j.texte));
      carte.append(corps, boutonLiseuse(`${j.nom} · ${dateLisible(j.date)}`, j.erreur || j.texte, "seul"));
      carte.addEventListener("click", () => {
        if (ouverts.has(j.id)) ouverts.delete(j.id); else ouverts.add(j.id);
        carte.classList.toggle("ouvert");
      });
      cartes.append(carte);
    }
    zoneJournal.replaceChildren(barre, cartes);
  }

  window.rafraichirAgents = () => {
    // pendant une modification, on ne recharge pas (pour ne pas effacer ce que tu tapes)
    if (!editionAssistant && !editionTache) charger();
  };
  setInterval(window.rafraichirAgents, 60 * 1000);    // les « prochaine exécution » restent à jour
  charger();
})();
