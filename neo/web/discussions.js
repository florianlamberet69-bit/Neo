// Les discussions sauvegardées : boutons SAUVEGARDER / EFFACER de la fenêtre Communication,
// et la fenêtre Bibliothèque › Discussions (classer, relire, reprendre, supprimer).
// (creerElement vient de meteo.js, ajouterBulle de app.js)
(() => {
  const fenetre = document.getElementById("p-discussions");
  const zone = fenetre.querySelector(".outil-contenu");
  const formSauvegarde = document.getElementById("conv-sauvegarde");
  let donnees = { discussions: [], classements: [], courante: null };
  let filtre = "tous", recherche = "", ouverte = null, edition = false;

  async function envoyer(adresse, corps = {}) {
    const reponse = await fetch(adresse, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps),
    });
    const details = await reponse.json().catch(() => ({}));
    if (!reponse.ok) ajouterBulle("erreur", details.erreur || "Action impossible.");
    return reponse.ok ? details : null;
  }

  function bouton(classe, texte, action, titre) {
    const b = creerElement("button", "fiches-bouton " + classe, texte);
    b.type = "button";
    if (titre) b.title = titre;
    b.addEventListener("click", action);
    return b;
  }

  const dateLisible = (d) => d ? new Date(d.replace(" ", "T")).toLocaleDateString("fr-FR",
    { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "";

  // --- La fenêtre Communication : SAUVEGARDER (avec titre et classement) et EFFACER ---

  document.getElementById("conv-sauver").addEventListener("click", () => {
    formSauvegarde.hidden = !formSauvegarde.hidden;
    if (!formSauvegarde.hidden) document.getElementById("conv-titre").focus();
  });

  formSauvegarde.addEventListener("submit", async (e) => {
    e.preventDefault();
    const titre = document.getElementById("conv-titre").value.trim();
    const classement = document.getElementById("conv-classement").value.trim();
    const r = await envoyer("/discussions/sauvegarder", { titre, classement });
    if (r) {
      ajouterBulle("systeme", `Rangé dans Bibliothèque › Discussions : « ${r.titre} » (${r.classement})`);
      formSauvegarde.hidden = true;
      formSauvegarde.reset();
    }
  });

  document.getElementById("conv-effacer").addEventListener("click", () => {
    if (confirm("Effacer la discussion ?\nElle sera rangée dans Bibliothèque › Discussions, tu pourras la retrouver.")) {
      envoyer("/discussions/effacer");     // la fenêtre se vide à l'annonce « conversation_effacee »
    }
  });

  // --- La fenêtre Discussions ---

  async function charger() {
    donnees = await (await fetch("/discussions")).json();
    const liste = document.getElementById("liste-classements");
    liste.replaceChildren(...donnees.classements.map((c) => new Option(c)));
    if (ouverte && !donnees.discussions.some((d) => d.id === ouverte.id)) ouverte = null;
    if (ouverte) await ouvrir(ouverte.id, false);
    else afficher();
  }

  async function ouvrir(id, editer = false) {
    const reponse = await fetch("/discussions/" + id);
    if (!reponse.ok) { ouverte = null; afficher(); return; }
    ouverte = await reponse.json();
    edition = editer;
    afficher();
  }

  function afficher() {
    if (ouverte) return afficherLecture();
    const morceaux = [];
    // Les filtres : Tous + chaque classement utilisé
    const utilises = [...new Set(donnees.discussions.map((d) => d.classement || "non classé"))].sort();
    if (filtre !== "tous" && !utilises.includes(filtre)) filtre = "tous";
    const filtres = creerElement("div", "disc-filtres");
    for (const f of ["tous", ...utilises]) {
      const n = f === "tous" ? donnees.discussions.length : donnees.discussions.filter((d) => (d.classement || "non classé") === f).length;
      filtres.append(bouton("disc-filtre" + (f === filtre ? " choisi" : ""), `${f} (${n})`, () => { filtre = f; afficher(); }));
    }
    const champ = creerElement("input", "disc-recherche");
    champ.placeholder = "Chercher un titre...";
    champ.value = recherche;
    champ.addEventListener("input", () => { recherche = champ.value; afficherListe(liste); });
    morceaux.push(filtres, champ);
    const liste = creerElement("div", "fiches-liste");
    morceaux.push(liste);
    zone.replaceChildren(...morceaux);
    afficherListe(liste);
  }

  function afficherListe(liste) {
    const mot = recherche.trim().toLowerCase();
    const choix = donnees.discussions.filter((d) => (filtre === "tous" || (d.classement || "non classé") === filtre)
      && (!mot || d.titre.toLowerCase().includes(mot)));
    liste.replaceChildren();
    if (!choix.length) {
      liste.append(creerElement("div", "fiches-vide", donnees.discussions.length
        ? "Aucune discussion ne correspond." : "Aucune discussion sauvegardée. Utilise SAUVEGARDER ou EFFACER dans la fenêtre Communication."));
    }
    for (const d of choix) {
      const carte = creerElement("div", "fiche disc-carte" + (d.id === donnees.courante ? " en-cours" : ""));
      const corps = creerElement("div", "fiche-corps");
      corps.append(creerElement("div", "fiche-titre", d.titre),
                   creerElement("div", "fiche-details", `${d.classement} · ${dateLisible(d.modifiee)} · ${d.nb_messages} messages`
                     + (d.id === donnees.courante ? " · EN COURS" : "")));
      carte.append(corps);
      carte.title = "Clic : relire cette discussion";
      carte.addEventListener("click", () => ouvrir(d.id));
      liste.append(carte);
    }
  }

  function afficherLecture() {
    const d = ouverte;
    const entete = creerElement("div", "disc-entete");
    entete.append(bouton("", "‹ RETOUR", () => { ouverte = null; edition = false; afficher(); }),
                  creerElement("span", "disc-titre", d.titre));
    const actions = creerElement("div", "disc-actions");
    actions.append(
      bouton("", "REPRENDRE", async () => {
        if (await envoyer(`/discussions/${d.id}/reprendre`)) ajouterBulle("systeme", `Discussion reprise : « ${d.titre} »`);
      }, "La remettre dans la fenêtre Communication pour continuer"),
      bouton("", "⤢ LIRE EN GRAND", () => ouvrirLiseuse(d.titre, d.messages.map((m) =>
        (m.role === "user" ? "TOI" : "NÉO") + " ›\n" + m.content).join("\n\n────────\n\n")), "Toute la discussion dans la liseuse"),
      bouton("", "RENOMMER / CLASSER", () => { edition = !edition; afficher(); }),
      bouton("disc-supprimer", "SUPPRIMER", async () => {
        if (confirm(`Supprimer définitivement « ${d.titre} » ?`) && await envoyer(`/discussions/${d.id}/supprimer`)) {
          ouverte = null;
        }
      }),
    );
    const morceaux = [entete, creerElement("div", "fiche-details", `${d.classement} · créée le ${dateLisible(d.creee)}`), actions];
    if (edition) {
      const form = creerElement("form", "disc-edition");
      const titre = creerElement("input"); titre.value = d.titre; titre.maxLength = 120;
      const classement = creerElement("input"); classement.value = d.classement; classement.maxLength = 30;
      classement.setAttribute("list", "liste-classements");
      const ok = creerElement("button", "fiches-bouton fiches-valider", "OK"); ok.type = "submit";
      form.append(titre, classement, ok);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (await envoyer(`/discussions/${d.id}`, { titre: titre.value, classement: classement.value })) edition = false;
      });
      morceaux.push(form);
    }
    const messages = creerElement("div", "fiches-liste disc-messages");
    for (const m of d.messages) {
      const auto = m.role === "user" && m.content.startsWith("[Tâche automatique");
      const b = creerElement("div", "bulle " + (auto ? "systeme" : m.role === "user" ? "toi" : "neo"), m.content);
      messages.append(b);
    }
    morceaux.push(messages);
    zone.replaceChildren(...morceaux);
  }

  window.rafraichirDiscussions = charger;
  charger();
})();
