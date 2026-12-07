// Agents › Inventeur d'histoires : il invente des histoires pour Ange (⚙ paramètres, ✨ nouvelle histoire, 🤖 auto)
// et les range dans son répertoire, où tu les classes par dossiers (glisser une histoire sur un dossier, ou la liste).
// (creerElement vient de meteo.js, ajouterBulle de app.js, boutonLiseuse d'effets.js)
(() => {
  const fenetre = document.getElementById("p-inventeur");
  const zone = fenetre?.querySelector(".outil-contenu");
  if (!zone) return;
  const TOUTES = "\u0000toutes", NON_CLASSEES = "";
  let donnees = null;                 // { reglages, options, en_cours, histoires }
  let ouvert = false;                 // le panneau des paramètres est-il déplié ?
  let idee = "";                      // l'idée tapée pour la prochaine histoire
  let dossierVu = TOUTES;             // le dossier affiché dans le répertoire
  let suivi = null;
  let enLecture = null, finLecture = null;   // l'histoire que Néo lit à voix haute

  const envoyer = async (url, corps) => {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corps) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { ajouterBulle("erreur", d.erreur || "L'Inventeur d'histoires n'a pas pu le faire."); return null; }
    return d;
  };

  async function charger() {
    try { donnees = await (await fetch("/conteur")).json(); } catch { donnees = null; }
    dessiner();
    clearTimeout(suivi);
    if (donnees?.en_cours) suivi = setTimeout(charger, 3000);   // il écrit : on surveille la fin
  }

  async function enregistrer(champs) {
    const d = await envoyer("/conteur/reglages", champs);
    if (d) donnees.reglages = d.reglages;
  }

  async function creer() {
    if (!(await envoyer("/conteur/creer", { demande: idee }))) return;
    idee = "";
    ajouterBulle("systeme", "✍️ L'Inventeur d'histoires écrit une nouvelle histoire… elle arrivera dans son répertoire d'ici une minute.");
    charger();
  }

  // --- petits éléments de formulaire ---
  function liste(valeurs, actuelle, libelles = {}) {
    const s = creerElement("select");
    for (const v of valeurs) {
      const o = creerElement("option", "", libelles[v] ?? v);
      o.value = v;
      if (v === actuelle) o.selected = true;
      s.append(o);
    }
    return s;
  }
  function champ(libelle, element, large = false) {
    const l = creerElement("label", "conteur-champ" + (large ? " large" : ""));
    l.append(creerElement("span", "", libelle), element);
    return l;
  }
  function texte(cle, placeholder, long = false) {
    const e = creerElement(long ? "textarea" : "input");
    e.value = donnees.reglages[cle] || "";
    e.placeholder = placeholder;
    e.addEventListener("change", () => enregistrer({ [cle]: e.value }));
    return e;
  }
  function choix(cle, valeurs, libelles) {
    const s = liste(valeurs, donnees.reglages[cle], libelles);
    s.addEventListener("change", () => enregistrer({ [cle]: s.value }).then(dessiner));
    return s;
  }
  function caseACocher(libelle, coche, quandChange) {
    const l = creerElement("label", "conteur-case");
    const c = creerElement("input"); c.type = "checkbox"; c.checked = Boolean(coche);
    c.addEventListener("change", () => quandChange(c.checked));
    l.append(c, creerElement("span", "", libelle));
    return l;
  }
  function bouton(texteBouton, titre, action, classe = "") {
    const b = creerElement("button", "fiches-bouton " + classe, texteBouton);
    b.type = "button"; b.title = titre;
    b.addEventListener("click", (e) => { e.stopPropagation(); action(); });
    return b;
  }

  // --- l'affichage ---
  function dessiner() {
    zone.replaceChildren();
    if (!donnees) { zone.append(creerElement("div", "fiches-vide", "L'Inventeur d'histoires est injoignable.")); return; }
    const r = donnees.reglages;
    zone.append(barre(r), creerElement("div", "conteur-resume", resume(r)));
    if (ouvert) zone.append(parametres(r));
    zone.append(repertoire(r));
  }

  function resume(r) {
    const auteur = r.auteur === "varier" ? "un écrivain différent à chaque fois" : `à la manière de ${r.auteur}`;
    return `${r.longueur} · ${r.categorie} · ${r.format} · ${r.ton} · ${auteur}`
      + `${r.classique ? ` · d'après « ${r.classique} »` : ""}${r.serie ? " · en série" : ""}`;
  }

  function barre(r) {
    const b = creerElement("div", "conteur-barre");
    const regl = bouton("⚙ PARAMÈTRES", "Longueur, catégorie, écrivain, format, ton, ce qu'il doit savoir sur Ange…",
                        () => { ouvert = !ouvert; dessiner(); }, ouvert ? "actif" : "");
    const champIdee = creerElement("input", "conteur-idee");
    champIdee.placeholder = "Une idée ? (facultatif : « un hérisson qui veut voler »)";
    champIdee.value = idee;
    champIdee.addEventListener("input", () => { idee = champIdee.value; });
    champIdee.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); creer(); } });
    const cible = liste(["", ...r.dossiers], r.dossier_cible, { "": "📂 Non classées" });
    cible.className = "conteur-cible";
    cible.title = "Le dossier où ranger les nouvelles histoires";
    cible.addEventListener("change", () => enregistrer({ dossier_cible: cible.value }));
    const go = bouton(donnees.en_cours ? "✍️ IL ÉCRIT…" : "✨ NOUVELLE HISTOIRE",
                      "Il écrit une histoire avec tes paramètres et la range dans le dossier choisi", creer, "fiches-ajouter");
    go.disabled = donnees.en_cours;
    const auto = caseACocher(`🤖 Auto ${r.auto.heure}`, r.auto.actif, (v) => enregistrer({ auto: { actif: v } }).then(dessiner));
    auto.title = "Mode auto : il invente lui-même une nouvelle histoire chaque jour à cette heure";
    b.append(regl, champIdee, cible, go, auto);
    return b;
  }

  function parametres(r) {
    const o = donnees.options;
    const bloc = creerElement("div", "conteur-parametres");
    const grille = creerElement("div", "conteur-grille");
    const classique = texte("classique", "Aucune (histoire nouvelle)");
    classique.setAttribute("list", "conteur-classiques");
    const dl = creerElement("datalist"); dl.id = "conteur-classiques";
    for (const c of o.classiques) { const op = creerElement("option"); op.value = c; dl.append(op); }
    grille.append(
      champ("Longueur", choix("longueur", o.longueurs)),
      champ("Catégorie d'histoire", choix("categorie", o.categories)),
      champ("Format", choix("format", o.formats)),
      champ("Ton", choix("ton", o.tons)),
      champ("Écrivain dont imiter le style", choix("auteur", ["varier", ...o.auteurs], { varier: "🎲 Un différent à chaque fois" })),
      champ("Histoire classique à revisiter", classique),
      champ("Thème ou sujet", texte("theme", "Ex. : la mer, l'automne, le premier jour d'école")),
      champ("Âge d'Ange", texte("age", "Ex. : 4 ans")),
      champ("Personnages à utiliser", texte("personnages", "Ex. : Pixou le renard, Lapinou le doudou"), true),
      champ("Valeur ou message", texte("morale", "Ex. : le partage, oser essayer, la patience"), true),
      champ("Ce qu'il doit savoir sur Ange (goûts, peurs, doudou, famille…)",
            texte("infos", "Ex. : Ange adore les renards et les étoiles, a un peu peur du noir, son doudou s'appelle Lapinou.", true), true),
      champ("Autres consignes", texte("consignes", "Ex. : pas de loup, prénoms alsaciens, une chanson au milieu…", true), true),
      dl);
    const cases = creerElement("div", "conteur-cases");
    const heure = creerElement("input"); heure.type = "time"; heure.value = r.auto.heure;
    heure.addEventListener("change", () => enregistrer({ auto: { heure: heure.value } }).then(dessiner));
    cases.append(
      caseACocher("Série : continuer les aventures des mêmes personnages", r.serie, (v) => enregistrer({ serie: v })),
      caseACocher("Mode auto : varier catégories et formats tout seul", r.auto.varier, (v) => enregistrer({ auto: { varier: v } })),
      caseACocher("Mode auto : la raconter à voix haute dès qu'elle est prête", r.auto.lire, (v) => enregistrer({ auto: { lire: v } })),
      champ("Heure du mode auto", heure));
    bloc.append(grille, cases, creerElement("div", "conteur-note",
      "Il imite le style des écrivains (rythme, procédés, humour) mais écrit toujours une histoire originale. "
      + "Ces réglages servent aussi quand tu demandes une histoire à Néo à voix haute."));
    return bloc;
  }

  function repertoire(r) {
    const hist = donnees.histoires || [];
    const compte = (nom) => nom === TOUTES ? hist.length : hist.filter((h) => (h.dossier || "") === nom).length;
    const rep = creerElement("div", "conteur-repertoire");

    // À gauche : les dossiers
    const gauche = creerElement("div", "conteur-dossiers");
    const ligneDossier = (nom, libelle, modifiable) => {
      const l = creerElement("div", "conteur-dossier" + (dossierVu === nom ? " actif" : ""));
      l.append(creerElement("span", "nom", libelle), creerElement("span", "compte", String(compte(nom))));
      l.addEventListener("click", () => { dossierVu = nom; dessiner(); });
      if (nom !== TOUTES) {                     // on y dépose une histoire en la glissant
        l.addEventListener("dragover", (e) => { e.preventDefault(); l.classList.add("survol"); });
        l.addEventListener("dragleave", () => l.classList.remove("survol"));
        l.addEventListener("drop", async (e) => {
          e.preventDefault(); l.classList.remove("survol");
          const id = e.dataTransfer.getData("text/histoire");
          if (id && await envoyer("/conteur/classer", { id, dossier: nom })) charger();
        });
      }
      if (modifiable) {
        l.append(bouton("✎", "Renommer le dossier", async () => {
          const nouveau = prompt("Nouveau nom du dossier :", nom);
          if (nouveau && nouveau.trim() !== nom && await envoyer("/conteur/dossier", { action: "renommer", nom, nouveau })) {
            if (dossierVu === nom) dossierVu = nouveau.trim();
            charger();
          }
        }, "petit"), bouton("✕", "Supprimer le dossier (ses histoires vont dans « Non classées »)", async () => {
          if (confirm(`Supprimer le dossier « ${nom} » ?\nSes histoires ne sont pas effacées : elles reviennent dans « Non classées ».`)
              && await envoyer("/conteur/dossier", { action: "supprimer", nom })) {
            if (dossierVu === nom) dossierVu = TOUTES;
            charger();
          }
        }, "petit"));
      }
      return l;
    };
    gauche.append(creerElement("div", "conteur-titre", "DOSSIERS"), ligneDossier(TOUTES, "📚 Toutes", false),
                  ligneDossier(NON_CLASSEES, "📂 Non classées", false),
                  ...r.dossiers.map((d) => ligneDossier(d, "📁 " + d, true)),
                  bouton("+ NOUVEAU DOSSIER", "Créer un dossier pour classer les histoires", async () => {
                    const nom = prompt("Nom du nouveau dossier :", "");
                    if (nom && nom.trim() && await envoyer("/conteur/dossier", { action: "creer", nom })) charger();
                  }, "conteur-nouveau"));

    // À droite : les histoires du dossier choisi
    const droite = creerElement("div", "conteur-histoires");
    const vues = dossierVu === TOUTES ? hist : hist.filter((h) => (h.dossier || "") === dossierVu);
    if (!vues.length) droite.append(creerElement("div", "fiches-vide",
      hist.length ? "Aucune histoire dans ce dossier. Glisse une histoire ici, ou choisis ce dossier dans sa liste."
                  : "Pas encore d'histoire. Clique sur ✨ NOUVELLE HISTOIRE, ou demande à Néo de t'en raconter une."));
    for (const h of [...vues].reverse()) droite.append(carteHistoire(h, r));
    rep.append(gauche, droite);
    return rep;
  }

  function carteHistoire(h, r) {
    const c = creerElement("div", "conteur-histoire" + (h.racontee ? " racontee" : ""));
    c.draggable = true;
    c.addEventListener("dragstart", (e) => { e.dataTransfer.setData("text/histoire", h.id); c.classList.add("glisse"); });
    c.addEventListener("dragend", () => c.classList.remove("glisse"));
    const [resume, style] = String(h.resume || "").split("\n(");
    const date = h.date ? new Date(h.date + "T12:00").toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }) : "";
    c.append(creerElement("div", "titre", h.titre),
             creerElement("div", "meta", [date, h.longueur, style ? style.replace(/\)$/, "") : "", h.personnages].filter(Boolean).join(" · ")));
    if (resume) c.append(creerElement("div", "resume", resume));
    const actions = creerElement("div", "actions");
    const classer = liste(["", ...r.dossiers], h.dossier || "", { "": "📂 Non classées" });
    classer.title = "Ranger dans un dossier";
    classer.addEventListener("click", (e) => e.stopPropagation());
    classer.addEventListener("change", async () => { if (await envoyer("/conteur/classer", { id: h.id, dossier: classer.value })) charger(); });
    const lit = enLecture === h.id;
    const lire = bouton(lit ? "■ STOP" : "🔊 LIRE", lit ? "Arrêter la lecture" : "Néo lit cette histoire à voix haute", async () => {
      clearTimeout(finLecture);
      if (enLecture === h.id) { enLecture = null; await envoyer("/interrompre", {}); dessiner(); return; }
      if (!(await envoyer(`/conteur/lire/${h.id}`, {}))) return;
      enLecture = h.id;
      // (environ 14 caractères par seconde à voix haute : le bouton redevient « LIRE » à la fin)
      finLecture = setTimeout(() => { enLecture = null; dessiner(); }, 4000 + (h.contenu || "").length * 75);
      dessiner();
    }, "conteur-lire" + (lit ? " actif" : ""));
    actions.append(
      lire,
      boutonLiseuse(h.titre, h.contenu || ""),
      classer,
      bouton(h.racontee ? "✓ RACONTÉE" : "○ PAS ENCORE RACONTÉE", "Cocher quand tu l'as racontée à Ange", async () => {
        if (await envoyer(`/fiches/biblio/histoires/${h.id}`, { racontee: !h.racontee })) charger();
      }, h.racontee ? "actif" : ""),
      bouton("🗑", "Supprimer cette histoire", async () => {
        if (confirm(`Supprimer l'histoire « ${h.titre} » ?`) && await envoyer(`/fiches/biblio/histoires/${h.id}/supprimer`, {})) charger();
      }, "petit"));
    c.append(actions);
    return c;
  }

  // On recharge quand la fenêtre s'ouvre, et quand une histoire change (créée par Néo, modifiée ailleurs…)
  let etaitOuverte = false;
  new MutationObserver(() => {
    const ouverte = fenetre.classList.contains("ouverte");
    if (ouverte && !etaitOuverte) charger();
    etaitOuverte = ouverte;
  }).observe(fenetre, { attributes: true, attributeFilter: ["class"] });
  // Dans la Bibliothèque › Histoires pour Ange : un rappel de l'endroit où il travaille
  (window.extrasFiches ||= {}).histoires = () => {
    const n = creerElement("div", "conteur-note", "✨ Pour en inventer de nouvelles, les ranger dans des dossiers et régler le style : Agents › Inventeur d'histoires.");
    n.style.cursor = "pointer";
    n.addEventListener("click", () => document.querySelector('[data-fenetre="p-inventeur"]')?.click());
    return n;
  };
  window.addEventListener("neo-evenement", (e) => {
    const a = e.detail || {};
    if (a.type === "fiches_modifiees" && a.categorie === "histoires") charger();
    if (a.type === "interruption" && enLecture) { enLecture = null; clearTimeout(finLecture); dessiner(); }
  });
  charger();
})();
