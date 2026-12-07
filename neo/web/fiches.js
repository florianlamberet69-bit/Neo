// Espace de travail, Life et Bibliothèque : une fenêtre par sous-catégorie (Heures, Dépenses, Livres...).
// Chaque fenêtre montre ses totaux, ses fiches et un formulaire d'ajout / modification,
// fabriqués à partir de la description envoyée par le serveur (/fiches/schema).
// (creerElement vient de meteo.js, ajouterBulle de app.js)
(() => {
  const fenetres = [...document.querySelectorAll(".fiches-fenetre")];
  const etat = {};                          // pour chaque sous-catégorie : données et fiche en cours d'édition
  const liens = { projets: [], contacts: [] };   // pour les menus « Projet » et « Client »
  let schema = null;
  const ECHEANCE = { taches: "echeance", documents: "expiration", abonnements: "prochaine",
                     vehicule: "prochaine", sante: "prochaine", suivi: "prochaine" };
  const EXPORT = ["heures", "depenses"];    // les sous-catégories qu'on peut télécharger pour Excel
  const TAILLE_MAX = 15 * 1024 * 1024;      // 15 Mo par fichier joint

  const crayon = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2">'
    + '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="M14 6l4 4"/></svg>';
  const trombone = '<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2">'
    + '<path d="M20 11l-8 8a5 5 0 0 1-7-7l9-9a3.5 3.5 0 0 1 5 5l-9 9a2 2 0 0 1-3-3l8-8"/></svg>';

  const iso = (d) => d.toISOString().slice(0, 10);
  const aujourdhuiIso = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return iso(d); };
  const dansJours = (n) => { const d = new Date(aujourdhuiIso() + "T12:00"); d.setDate(d.getDate() + n); return iso(d); };
  const nomAffiche = (nom) => /^[0-9a-f]{8}-/.test(nom) ? nom.slice(9) : nom;   // « a1b2c3d4-scan.pdf » → « scan.pdf »

  function petitBouton(classe, texte, action, titre) {
    const b = creerElement("button", "fiches-bouton " + classe, texte);
    b.type = "button";
    if (titre) b.title = titre;
    b.addEventListener("click", action);
    return b;
  }

  function lienExterne(adresse, texte, classe = "") {
    const a = creerElement("a", classe, texte);
    a.href = adresse;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  }

  // Envoie des données au serveur. Renvoie la réponse (objet) si c'est bon, sinon null.
  async function envoyer(adresse, donnees = {}) {
    const reponse = await fetch(adresse, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(donnees),
    });
    const details = await reponse.json().catch(() => ({}));
    if (!reponse.ok) {
      ajouterBulle("erreur", details.erreur || "Modification impossible.");
      return null;
    }
    return details;
  }

  // Envoie un fichier choisi sur le PC. Renvoie son nom de stockage, ou null.
  async function envoyerFichier(fichier) {
    if (fichier.size > TAILLE_MAX) {
      ajouterBulle("erreur", `« ${fichier.name} » est trop gros (15 Mo maximum).`);
      return null;
    }
    const contenu = await new Promise((ok, echec) => {
      const lecteur = new FileReader();
      lecteur.onload = () => ok(String(lecteur.result).split(",")[1] || "");   // on enlève « data:...;base64, »
      lecteur.onerror = echec;
      lecteur.readAsDataURL(fichier);
    });
    const reponse = await envoyer("/piece-jointe", { nom: fichier.name, contenu });
    return reponse ? reponse.fichier : null;
  }

  // --- Mise en forme des valeurs ---

  const formatEuros = (v) => Number(v).toLocaleString("fr-FR", { style: "currency", currency: "EUR" });

  function dureeMinutes(f) {
    if (!f.debut || !f.fin) return 0;
    const [h1, m1] = f.debut.split(":").map(Number), [h2, m2] = f.fin.split(":").map(Number);
    let m = h2 * 60 + m2 - (h1 * 60 + m1);
    if (m < 0) m += 24 * 60;                // travail qui passe minuit
    return Math.max(0, m - (Number(f.pause) || 0));
  }
  const heuresTexte = (m) => `${Math.floor(m / 60)}h${String(m % 60).padStart(2, "0")}`;

  function nomLie(type, id) {
    const liste = type === "projet" ? liens.projets : liens.contacts;
    return (liste.find((x) => x.id === id) || {}).nom || id;
  }

  // Une valeur prête à afficher : du texte, ou un lien (adresse web, fichier joint)
  function valeurLisible(champ, v) {
    if (v === undefined || v === null || v === "") return null;
    switch (champ.type) {
      case "date": return new Date(v + "T12:00").toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
      case "euros": return formatEuros(v);
      case "minutes": return v + " min";
      case "nombre": return Number(v).toLocaleString("fr-FR");
      case "case": return v ? "oui" : null;
      case "projet": case "contact": return nomLie(champ.type, v);
      case "long": return v.length > 140 ? v.slice(0, 140) + "…" : v;
      case "url": return lienExterne(v, v.replace(/^https?:\/\/(www\.)?/, "").slice(0, 50), "fiche-lien");
      case "fichier": {
        const a = lienExterne("/piece-jointe/" + encodeURIComponent(v), "", "fiche-fichier");
        a.innerHTML = trombone;
        a.append(" " + nomAffiche(v));
        a.title = "Ouvrir le fichier";
        return a;
      }
      default: return v;
    }
  }

  // Le texte complet d'une fiche pour la liseuse : un champ par ligne, les textes longs en entier
  function texteComplet(cat, f, titre) {
    const lignes = [];
    for (const champ of cat.champs) {
      const v = f[champ.cle];
      if (v === undefined || v === null || v === "" || champ.cle === cat.titre) continue;
      if (champ.type === "case") { if (v) lignes.push(champ.libelle); continue; }
      let valeur;
      if (champ.type === "fichier") valeur = nomAffiche(v);
      else if (champ.type === "url" || champ.type === "long") valeur = v;
      else valeur = valeurLisible(champ, v);
      lignes.push(champ.type === "long" ? `${champ.libelle} :\n${valeur}\n` : `${champ.libelle} : ${valeur}`);
    }
    return [titre, "", ...lignes].join("\n").trim();
  }

  // --- Chargement ---

  async function chargerLiens() {
    for (const cat of ["projets", "contacts"]) {
      liens[cat] = (await (await fetch(`/fiches/travail/${cat}`)).json()).fiches;
    }
  }

  async function charger(fenetre) {
    const s = etat[fenetre.dataset.categorie];
    s.donnees = await (await fetch(`/fiches/${fenetre.dataset.section}/${fenetre.dataset.categorie}`)).json();
    afficher(fenetre);
  }

  // Appelée par app.js quand une fiche change (par toi ou par Néo) : on recharge les fenêtres de la section
  window.rafraichirFiches = async (section, categorie) => {
    if (section === "travail" && (categorie === "projets" || categorie === "contacts")) await chargerLiens();
    for (const f of fenetres) {
      if (f.dataset.section === section && !etat[f.dataset.categorie].edition) charger(f);
    }
  };

  // --- Affichage ---

  function afficher(fenetre) {
    const section = fenetre.dataset.section, categorie = fenetre.dataset.categorie, s = etat[categorie];
    const cat = schema[section].categories[categorie];
    const morceaux = [fenetre.querySelector("h2")];

    if (s.edition) {                         // formulaire ouvert : il prend toute la place
      morceaux.push(formulaire(fenetre, cat));
      fenetre.replaceChildren(...morceaux);
      return;
    }

    // Les totaux + les boutons
    const ligne = creerElement("div", "fiches-barre");
    const stats = creerElement("div", "fiches-stats");
    for (const [nom, valeur] of Object.entries(s.donnees.stats)) {
      const bloc = creerElement("span", "fiches-stat");
      bloc.append(creerElement("b", "", valeur), creerElement("small", "", nom));
      stats.append(bloc);
    }
    ligne.append(stats);
    if (EXPORT.includes(categorie)) {
      const lien = creerElement("a", "fiches-bouton", "EXPORT CSV");
      lien.href = `/fiches/${section}/${categorie}/export.csv`;
      lien.title = "Télécharger pour Excel";
      ligne.append(lien);
    }
    ligne.append(petitBouton("fiches-ajouter", "+ AJOUTER", () => { s.edition = "nouvelle"; afficher(fenetre); }));
    morceaux.push(ligne);
    // Des outils en plus pour certaines sous-catégories (ex. le Conteur dans « Histoires pour Ange »)
    if (window.extrasFiches?.[categorie]) morceaux.push(window.extrasFiches[categorie](fenetre));

    // Les échéances proches de cette sous-catégorie
    const proches = s.donnees.echeances.filter((e) => e.categorie === categorie).slice(0, 4);
    if (proches.length) {
      const zone = creerElement("div", "fiches-echeances");
      for (const e of proches) {
        const quand = new Date(e.date + "T12:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
        zone.append(creerElement("span", e.depasse ? "depasse" : "", `${quand} · ${e.texte.split(" : ").slice(1).join(" : ")}`));
      }
      morceaux.push(zone);
    }

    // La liste des fiches
    const liste = creerElement("div", "fiches-liste");
    if (!s.donnees.fiches.length) liste.append(creerElement("div", "fiches-vide", "Rien pour l'instant. Clique sur + AJOUTER, ou demande à Néo."));
    for (const f of s.donnees.fiches) liste.append(carte(fenetre, cat, f));
    morceaux.push(liste);
    fenetre.replaceChildren(...morceaux);
  }

  function carte(fenetre, cat, f) {
    const section = fenetre.dataset.section, categorie = fenetre.dataset.categorie, s = etat[categorie];
    const element = creerElement("div", "fiche " + (f.auteur === "neo" ? "par-neo" : "par-toi"));
    const cleEcheance = ECHEANCE[categorie];
    if (cleEcheance && f[cleEcheance] && !f.faite && f.actif !== false) {
      if (f[cleEcheance] < aujourdhuiIso()) element.classList.add("en-retard");
      else if (f[cleEcheance] <= dansJours(30)) element.classList.add("bientot");
    }
    if (f.faite || f.actif === false || f.etat === "terminé" || f.etat === "lu" || f.lu) element.classList.add("terminee");

    // Case à cocher directe : tâche faite, lien lu
    const caseDirecte = { taches: "faite", liens: "lu" }[categorie];
    if (caseDirecte) {
      const coche = creerElement("input", "fiche-coche");
      coche.type = "checkbox";
      coche.checked = Boolean(f[caseDirecte]);
      coche.title = caseDirecte === "faite" ? "Faite" : "Lu";
      coche.addEventListener("change", () => envoyer(`/fiches/${section}/${categorie}/${f.id}`, { [caseDirecte]: coche.checked }));
      element.append(coche);
    }

    const corps = creerElement("div", "fiche-corps");
    let titre, exclus = [cat.titre, caseDirecte];
    if (categorie === "heures") {
      titre = `${valeurLisible({ type: "date" }, f.date)} · ${f.debut}–${f.fin} · ${heuresTexte(dureeMinutes(f))}`;
      exclus = ["date", "debut", "fin"];
    } else if (categorie === "depenses") {
      titre = `${formatEuros(f.montant)} · ${f.libelle || f.categorie || "Dépense"}`;
      exclus = ["montant", "libelle"];
    } else if (categorie === "livres") {
      titre = f.titre + (f.ecrivain ? " — " + f.ecrivain : "") + (f.note ? "  " + "★".repeat(Number(f.note)) : "");
      exclus.push("ecrivain", "note");
    } else {
      titre = f[cat.titre] || valeurLisible({ type: "date" }, f.date) || cat.nom;
    }
    corps.append(creerElement("div", "fiche-titre", titre));

    // Les détails : « Libellé : valeur · Libellé : valeur », avec les liens cliquables
    const details = creerElement("div", "fiche-details");
    const ajouterDetail = (libelle, v) => {
      if (details.childNodes.length) details.append(" · ");
      if (v instanceof Node) {
        if (libelle) details.append(libelle + " : ");
        details.append(v);
      } else details.append(libelle ? `${libelle} : ${v}` : v);
    };
    for (const champ of cat.champs) {
      if (exclus.includes(champ.cle)) continue;
      const v = valeurLisible(champ, f[champ.cle]);
      if (v === null) continue;
      if (champ.type === "case") ajouterDetail("", champ.libelle);
      else if (champ.type === "fichier" || champ.type === "url") ajouterDetail("", v);
      else ajouterDetail(champ.libelle, v);
    }
    if (categorie === "projets" && s.donnees.details && s.donnees.details[f.id]) {
      const d = s.donnees.details[f.id];
      ajouterDetail("", `${d.heures} passées · ${d.taches} tâche(s) à faire`);
    }
    if (details.childNodes.length) corps.append(details);
    element.append(corps);

    // tout le texte, sans rien couper ; dans la liseuse, le cadre d'écriture modifie les textes longs de la fiche
    element.append(boutonLiseuse(titre, () => texteComplet(cat, f, titre), "", () => ({
      cibles: cat.champs.filter((champ) => champ.type === "long").map((champ) => ({
        libelle: champ.libelle,
        cle: `fiche-${f.id}-${champ.cle}`,   // le même brouillon que depuis la recherche
        valeur: f[champ.cle] || "",
        enregistrer: async (nouveau, poster) => {
          if (!await poster(`/fiches/${section}/${categorie}/${f.id}`, { [champ.cle]: nouveau })) return null;
          f[champ.cle] = nouveau;
          return texteComplet(cat, f, titre);
        },
      })),
    })));
    const modifier = petitBouton("fiche-modifier", "", () => { s.edition = f; afficher(fenetre); }, "Modifier");
    modifier.innerHTML = crayon;
    const nom = f[cat.titre] || cat.nom;
    element.append(modifier, petitBouton("fiche-supprimer", "×", () => {
      if (confirm(`Supprimer « ${String(nom).slice(0, 60)} » ?`)) envoyer(`/fiches/${section}/${categorie}/${f.id}/supprimer`);
    }, "Supprimer"));
    return element;
  }

  // --- Le formulaire (ajout ou modification) ---

  function formulaire(fenetre, cat) {
    const section = fenetre.dataset.section, categorie = fenetre.dataset.categorie, s = etat[categorie];
    const fiche = s.edition === "nouvelle" ? null : s.edition;
    const form = creerElement("form", "fiches-form");
    form.autocomplete = "off";
    form.append(creerElement("div", "fiches-form-titre", fiche ? "Modifier" : "Ajouter"));
    const grille = creerElement("div", "fiches-grille");
    const champs = {};

    for (const champ of cat.champs) {
      // (un champ fichier n'est pas une <label> : un clic sur son nom déclencherait le bouton RETIRER)
      const bloc = creerElement(champ.type === "fichier" ? "div" : "label", "fiches-champ" + (["long", "fichier", "url"].includes(champ.type) ? " large" : ""));
      bloc.append(creerElement("span", "", champ.libelle + (champ.obligatoire ? " *" : "")));
      let saisie;
      const valeur = fiche ? fiche[champ.cle] : undefined;
      if (champ.type === "long") {
        saisie = creerElement("textarea");
      } else if (["choix", "projet", "contact"].includes(champ.type)) {
        saisie = creerElement("select");
        saisie.append(new Option("—", ""));
        const options = champ.type === "choix" ? champ.options.map((o) => [o, o])
          : (champ.type === "projet" ? liens.projets : liens.contacts).map((x) => [x.id, x.nom]);
        for (const [v, texte] of options) saisie.append(new Option(texte, v));
      } else if (champ.type === "fichier") {
        saisie = creerElement("input");
        saisie.type = "file";
        saisie.retirer = false;
        if (valeur) {                          // le fichier actuel, avec un bouton pour le retirer
          const actuel = creerElement("span", "fichier-actuel");
          actuel.append(valeurLisible(champ, valeur), petitBouton("", "RETIRER", () => {
            saisie.retirer = true;
            actuel.remove();
          }));
          bloc.append(actuel);
        }
      } else {
        saisie = creerElement("input");
        saisie.type = { date: "date", heure: "time", minutes: "number", nombre: "number", euros: "number",
                        case: "checkbox", url: "url" }[champ.type] || "text";
        if (champ.type === "euros") saisie.step = "0.01";
        if (["minutes", "nombre", "euros"].includes(champ.type)) saisie.min = "0";
        if (champ.type === "texte") saisie.maxLength = 300;
        if (champ.type === "url") saisie.placeholder = "https://...";
      }
      if (champ.type === "case") {
        // Nouvelle fiche : un abonnement est actif par défaut
        saisie.checked = fiche ? Boolean(valeur) : champ.cle === "actif";
        bloc.classList.add("case");
      } else if (champ.type === "fichier") {
        // rien à préremplir : un champ fichier ne peut pas l'être
      } else if (valeur !== undefined && valeur !== null) {
        saisie.value = valeur;
      } else if (!fiche && champ.cle === "date") {
        saisie.value = aujourdhuiIso();    // nouvelle fiche : la date du jour par défaut
      }
      champs[champ.cle] = [champ, saisie];
      bloc.append(saisie);
      grille.append(bloc);
    }
    form.append(grille);

    const boutons = creerElement("div", "fiches-form-boutons");
    const valider = creerElement("button", "fiches-bouton fiches-valider", "ENREGISTRER");
    valider.type = "submit";
    boutons.append(petitBouton("", "ANNULER", () => { s.edition = null; charger(fenetre); }), valider);
    form.append(boutons);

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      valider.disabled = true;
      try {
        const donnees = {};
        for (const [cle, [champ, saisie]] of Object.entries(champs)) {
          if (champ.type === "fichier") {
            if (saisie.files.length) {             // un nouveau fichier choisi : on l'envoie d'abord
              const nom = await envoyerFichier(saisie.files[0]);
              if (!nom) return;
              donnees[cle] = nom;
            } else if (saisie.retirer) donnees[cle] = "";
            continue;
          }
          const v = champ.type === "case" ? saisie.checked : saisie.value.trim();
          if (fiche || v !== "") donnees[cle] = v;   // en modification, un champ vidé est effacé
        }
        const adresse = `/fiches/${section}/${categorie}` + (fiche ? `/${fiche.id}` : "");
        if (await envoyer(adresse, donnees)) {
          s.edition = null;
          charger(fenetre);
        }
      } finally {
        valider.disabled = false;
      }
    });
    setTimeout(() => form.querySelector("input:not([type=checkbox]):not([type=file]), textarea, select")?.focus(), 0);
    return form;
  }

  // --- Le menu : un clic sur « Espace de travail », « Life »... cache ou montre ses sous-catégories ---

  for (const groupe of document.querySelectorAll(".groupe-menu")) {
    const cle = "menu-replie-" + groupe.dataset.groupe;
    groupe.classList.toggle("replie", localStorage.getItem(cle) === "1");
    groupe.querySelector(".titre-groupe").addEventListener("click", () => {
      groupe.classList.toggle("replie");
      localStorage.setItem(cle, groupe.classList.contains("replie") ? "1" : "0");
    });
  }

  // --- Démarrage ---

  async function demarrer() {
    schema = await (await fetch("/fiches/schema")).json();
    await chargerLiens();
    for (const f of fenetres) {
      etat[f.dataset.categorie] = { donnees: null, edition: null };
      charger(f);
    }
  }

  setInterval(() => {                        // à minuit, les retards et les échéances changent
    for (const f of fenetres) if (!etat[f.dataset.categorie]?.edition) charger(f);
  }, 30 * 60 * 1000);
  demarrer();
})();
