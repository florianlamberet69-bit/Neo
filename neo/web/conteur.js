// Le Conteur, dans Bibliothèque › Histoires pour Ange : ⚙ paramètres des histoires, ✨ nouvelle histoire, mode auto.
// (fiches.js appelle window.extrasFiches.histoires à chaque affichage de la fenêtre ; creerElement vient de meteo.js)
(() => {
  let donnees = null;                 // { reglages, options, en_cours }
  let ouvert = false;                 // le panneau des paramètres est-il déplié ?
  let idee = "";                      // l'idée tapée pour la prochaine histoire
  let zone = null;
  let suivi = null;

  async function charger() {
    try { donnees = await (await fetch("/conteur")).json(); } catch { donnees = null; }
    dessiner();
    clearTimeout(suivi);
    if (donnees?.en_cours) suivi = setTimeout(charger, 3000);   // il écrit : on surveille la fin
  }

  async function enregistrer(champs) {
    const r = await fetch("/conteur/reglages", { method: "POST", headers: { "Content-Type": "application/json" },
                                                 body: JSON.stringify(champs) });
    if (r.ok) donnees.reglages = (await r.json()).reglages;
  }

  async function creer() {
    const r = await fetch("/conteur/creer", { method: "POST", headers: { "Content-Type": "application/json" },
                                              body: JSON.stringify({ demande: idee }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { ajouterBulle("erreur", d.erreur || "Le Conteur n'a pas pu commencer."); return; }
    idee = "";
    ajouterBulle("systeme", "✍️ Le Conteur écrit une nouvelle histoire… elle arrivera ici dans une minute environ.");
    charger();
  }

  function liste(valeurs, actuelle, libelles = {}) {
    const s = creerElement("select");
    for (const v of valeurs) {
      const o = creerElement("option", "", libelles[v] || v);
      o.value = v;
      if (v === actuelle) o.selected = true;
      s.append(o);
    }
    if (actuelle && !valeurs.includes(actuelle)) {          // une valeur tapée à la main
      const o = creerElement("option", "", actuelle); o.value = actuelle; o.selected = true; s.append(o);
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
    s.addEventListener("change", () => enregistrer({ [cle]: s.value }));
    return s;
  }

  function caseACocher(libelle, coche, quandChange) {
    const l = creerElement("label", "conteur-case");
    const c = creerElement("input"); c.type = "checkbox"; c.checked = Boolean(coche);
    c.addEventListener("change", () => quandChange(c.checked));
    l.append(c, creerElement("span", "", libelle));
    return l;
  }

  function dessiner() {
    if (!zone) return;
    zone.replaceChildren();
    if (!donnees) { zone.append(creerElement("div", "fiches-vide", "Le Conteur est injoignable.")); return; }
    const r = donnees.reglages, o = donnees.options;

    // La barre : ⚙ paramètres, l'idée du moment, ✨ créer, et le mode auto
    const barre = creerElement("div", "conteur-barre");
    const regl = creerElement("button", "fiches-bouton" + (ouvert ? " actif" : ""), "⚙ PARAMÈTRES");
    regl.type = "button"; regl.title = "Longueur, catégorie, style d'écrivain, format, ton…";
    regl.addEventListener("click", () => { ouvert = !ouvert; dessiner(); });
    const champIdee = creerElement("input", "conteur-idee");
    champIdee.placeholder = "Une idée pour cette histoire ? (facultatif : « un hérisson qui veut voler »)";
    champIdee.value = idee;
    champIdee.addEventListener("input", () => { idee = champIdee.value; });
    champIdee.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); creer(); } });
    const go = creerElement("button", "fiches-bouton fiches-ajouter", donnees.en_cours ? "✍️ IL ÉCRIT…" : "✨ NOUVELLE HISTOIRE");
    go.type = "button"; go.disabled = donnees.en_cours;
    go.title = "Le Conteur écrit une histoire avec tes paramètres et la range ici";
    go.addEventListener("click", creer);
    const auto = caseACocher(`🤖 Auto (chaque jour à ${r.auto.heure})`, r.auto.actif,
                             (v) => enregistrer({ auto: { actif: v } }).then(dessiner));
    auto.title = "Mode auto : il crée lui-même une nouvelle histoire chaque jour";
    barre.append(regl, champIdee, go, auto);
    zone.append(barre);

    // Le résumé des réglages en une ligne
    const auteur = r.auteur === "varier" ? "un écrivain différent à chaque fois" : `à la manière de ${r.auteur}`;
    zone.append(creerElement("div", "conteur-resume",
      `${r.longueur} · ${r.categorie} · ${r.format} · ${r.ton} · ${auteur}${r.classique ? ` · d'après « ${r.classique} »` : ""}${r.serie ? " · en série" : ""}`));

    if (!ouvert) return;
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
      champ("Autres consignes", texte("consignes", "Ex. : pas de loup, prénoms alsaciens, une chanson au milieu…", true), true),
      dl);
    const cases = creerElement("div", "conteur-cases");
    cases.append(
      caseACocher("Série : continuer les aventures des mêmes personnages", r.serie, (v) => enregistrer({ serie: v })),
      caseACocher("Mode auto : varier catégories et formats tout seul", r.auto.varier, (v) => enregistrer({ auto: { varier: v } })),
      caseACocher("Mode auto : la raconter à voix haute dès qu'elle est prête", r.auto.lire, (v) => enregistrer({ auto: { lire: v } })));
    const heure = creerElement("input"); heure.type = "time"; heure.value = r.auto.heure;
    heure.addEventListener("change", () => enregistrer({ auto: { heure: heure.value } }).then(dessiner));
    cases.append(champ("Heure du mode auto", heure));
    zone.append(grille, cases,
      creerElement("div", "conteur-note", "Il imite le style des écrivains (rythme, procédés, humour) mais écrit toujours une histoire originale. "
        + "Ces réglages servent aussi quand tu lui demandes une histoire à voix haute. Pour lui parler d'Ange (âge, goûts, peurs) : "
        + "Agents › Assistants › Conteur › « Ce qu'il doit savoir »."));
  }

  window.extrasFiches = window.extrasFiches || {};
  window.extrasFiches.histoires = () => {
    zone = creerElement("div", "conteur");
    if (donnees) dessiner(); else charger();
    return zone;
  };
})();
