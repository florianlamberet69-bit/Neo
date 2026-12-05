// La fenêtre Notes : le bloc-notes partagé entre toi et Néo (rangé dans data/notes.json)
// (creerElement vient de meteo.js, chargé juste avant)
const listeNotes = document.getElementById("notes-liste");
const champNote = document.getElementById("note-texte");

const dateCourte = (iso) => new Date(iso).toLocaleString("fr-FR",
  { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });

// Envoie une modification au serveur (en JSON, comme l'exige sa sécurité)
async function envoyerNote(adresse, donnees = {}) {
  const reponse = await fetch(adresse, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(donnees),
  });
  if (!reponse.ok) ajouterBulle("erreur", "Le bloc-notes n'a pas pu être modifié.");
}

async function chargerNotes() {
  const notes = await (await fetch("/notes")).json();
  if (!notes.length) {
    listeNotes.replaceChildren(creerElement("div", "note-vide",
      "Aucune note. Écris-en une ci-dessous, ou dis à Néo « note que… »."));
    return;
  }
  listeNotes.replaceChildren(...notes.slice().reverse().map(afficherNote));   // les plus récentes en haut
}

function afficherNote(n) {
  const bloc = creerElement("div", "note " + (n.auteur === "neo" ? "par-neo" : "par-toi"));
  const texte = creerElement("div", "note-texte", n.texte);
  texte.title = "Clic pour modifier";
  texte.addEventListener("click", () => modifierNote(n, texte));
  const supprimer = creerElement("button", "note-supprimer", "×");
  supprimer.type = "button";
  supprimer.title = "Supprimer";
  supprimer.addEventListener("click", () => {
    if (confirm("Supprimer cette note ?")) envoyerNote(`/notes/${n.id}/supprimer`);
  });
  const lire = creerElement("button", "note-lire", "⤢");      // lire la note en grand (liseuse, effets.js)
  lire.type = "button";
  lire.title = "Lire en grand";
  lire.addEventListener("click", () => ouvrirLiseuse("Note · " + dateCourte(n.date), n.texte, {
    // dans la liseuse, le cadre d'écriture modifie la note
    cibles: [{
      cle: "note-" + n.id,              // le même brouillon que depuis la recherche
      libelle: "la note",
      valeur: n.texte,
      enregistrer: async (nouveau, poster) => (nouveau && await poster(`/notes/${n.id}`, { texte: nouveau }) ? nouveau : null),
    }],
  }));
  bloc.append(supprimer, lire, texte,
              creerElement("div", "note-infos", `${n.auteur === "neo" ? "NÉO" : "TOI"} · ${dateCourte(n.date)}`));
  return bloc;
}

// Une zone d'écriture grandit avec son texte (la limite de hauteur est dans style.css, ensuite elle défile)
function agrandirZone(z) {
  z.style.height = "auto";
  z.style.height = z.scrollHeight + 2 + "px";
}

// Modifier une note : son texte devient une zone d'écriture
function modifierNote(n, zone) {
  const editeur = document.createElement("textarea");
  editeur.className = "note-editeur";
  editeur.value = n.texte;
  zone.replaceWith(editeur);
  agrandirZone(editeur);
  editeur.addEventListener("input", () => agrandirZone(editeur));
  editeur.focus();
  let fini = false;
  const terminer = (garder) => {
    if (fini) return;
    fini = true;
    const nouveau = editeur.value.trim();
    if (garder && nouveau && nouveau !== n.texte) envoyerNote(`/notes/${n.id}`, { texte: nouveau });
    else editeur.replaceWith(zone);                 // rien de changé : on remet le texte
  };
  editeur.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); terminer(true); }   // Entrée = enregistrer
    if (e.key === "Escape") terminer(false);                                        // Échap = annuler
  });
  editeur.addEventListener("blur", () => terminer(true));                           // clic ailleurs = enregistrer
}

document.getElementById("notes-ajout").addEventListener("submit", (e) => {
  e.preventDefault();
  const texte = champNote.value.trim();
  if (!texte) return;
  champNote.value = "";
  agrandirZone(champNote);
  envoyerNote("/notes", { texte });
});
champNote.addEventListener("input", () => agrandirZone(champNote));
champNote.addEventListener("keydown", (e) => {   // Entrée = ajouter, Maj+Entrée = nouvelle ligne
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    document.getElementById("notes-ajout").requestSubmit();
  }
});

chargerNotes();
