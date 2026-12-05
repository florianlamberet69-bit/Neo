// La fenêtre Agenda : le calendrier du mois et les rendez-vous du jour choisi (rangés dans data/agenda.json)
// (creerElement vient de meteo.js, deuxChiffres de app.js)
const zoneCalendrier = document.getElementById("calendrier");
const zoneJour = document.getElementById("agenda-jour");
const champTitre = document.getElementById("rdv-titre");
const champHeure = document.getElementById("rdv-heure");
let rendezVous = [];

const dateIso = (d) => `${d.getFullYear()}-${deuxChiffres(d.getMonth() + 1)}-${deuxChiffres(d.getDate())}`;
const aujourdhui = () => dateIso(new Date());
let moisAffiche = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
let jourAgenda = aujourdhui();       // le jour choisi (AAAA-MM-JJ)

// Envoie une modification au serveur (en JSON, comme l'exige sa sécurité). Renvoie true si c'est bon.
async function envoyerAgenda(adresse, donnees = {}) {
  const reponse = await fetch(adresse, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(donnees),
  });
  if (!reponse.ok) {
    const details = await reponse.json().catch(() => ({}));
    ajouterBulle("erreur", "Agenda : " + (details.erreur || "modification impossible."));
  }
  return reponse.ok;
}

async function chargerAgenda() {
  rendezVous = await (await fetch("/agenda")).json();
  dessinerCalendrier();
  afficherJour();
}

function bouton(classe, texte, action) {
  const b = creerElement("button", classe, texte);
  b.type = "button";
  b.addEventListener("click", action);
  return b;
}

function changerMois(n) {
  moisAffiche = new Date(moisAffiche.getFullYear(), moisAffiche.getMonth() + n, 1);
  dessinerCalendrier();
}

function choisirJourAgenda(iso) {
  jourAgenda = iso;
  dessinerCalendrier();
  afficherJour();
}

function dessinerCalendrier() {
  const annee = moisAffiche.getFullYear(), mois = moisAffiche.getMonth();
  const entete = creerElement("div", "cal-entete");
  entete.append(
    bouton("cal-nav", "‹", () => changerMois(-1)),
    creerElement("span", "cal-mois", moisAffiche.toLocaleDateString("fr-FR", { month: "long", year: "numeric" }).toUpperCase()),
    bouton("cal-nav", "›", () => changerMois(1)),
    bouton("cal-nav", "AUJ.", () => {
      moisAffiche = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
      choisirJourAgenda(aujourdhui());
    }),
  );
  const grille = creerElement("div", "cal-grille");
  for (const nom of ["L", "M", "M", "J", "V", "S", "D"]) grille.append(creerElement("span", "cal-nom", nom));
  const decalage = (new Date(annee, mois, 1).getDay() + 6) % 7;        // pour que la semaine commence le lundi
  for (let i = 0; i < decalage; i++) grille.append(creerElement("span", ""));
  const nbJours = new Date(annee, mois + 1, 0).getDate();               // le "jour 0" du mois suivant = le dernier jour
  for (let n = 1; n <= nbJours; n++) {
    const iso = `${annee}-${deuxChiffres(mois + 1)}-${deuxChiffres(n)}`;
    const ceJour = rendezVous.filter((r) => r.date === iso);
    const caseJour = bouton("cal-jour", String(n), () => choisirJourAgenda(iso));
    if (iso === aujourdhui()) caseJour.classList.add("aujourdhui");
    if (iso === jourAgenda) caseJour.classList.add("choisi");
    if (ceJour.length) {
      const points = creerElement("span", "cal-points");
      for (const r of ceJour.slice(0, 3)) points.append(creerElement("i", r.auteur === "neo" ? "par-neo" : "par-toi"));
      caseJour.append(points);
      caseJour.title = ceJour.map((r) => (r.heure ? r.heure + " " : "") + r.titre).join("\n");
    }
    grille.append(caseJour);
  }
  zoneCalendrier.replaceChildren(entete, grille);
}

function afficherJour() {
  const titre = new Date(jourAgenda + "T12:00")
    .toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" }).toUpperCase();
  const morceaux = [creerElement("div", "agenda-titre", titre)];
  const liste = rendezVous.filter((r) => r.date === jourAgenda);
  if (!liste.length) {
    morceaux.push(creerElement("div", "agenda-vide", "Rien de prévu ce jour-là."));
    const prochain = rendezVous.find((r) => r.date >= aujourdhui());
    if (prochain) {
      const jour = new Date(prochain.date + "T12:00").toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
      morceaux.push(creerElement("div", "agenda-vide", `Prochain : ${prochain.titre} — ${jour}`));
    }
  }
  for (const r of liste) {
    const ligne = creerElement("div", "rdv " + (r.auteur === "neo" ? "par-neo" : "par-toi"));
    const horaire = r.heure ? r.heure + (r.fin ? "–" + r.fin : "") : "JOURNÉE";
    ligne.append(
      creerElement("span", "rdv-heure", horaire),
      creerElement("span", "", r.titre + (r.lieu ? " · " + r.lieu : "")),
      bouton("note-supprimer", "×", () => {
        if (confirm(`Supprimer « ${r.titre} » ?`)) envoyerAgenda(`/agenda/${r.id}/supprimer`);
      }),
    );
    morceaux.push(ligne);
  }
  zoneJour.replaceChildren(...morceaux);
}

// Ajouter un rendez-vous au jour choisi
document.getElementById("agenda-ajout").addEventListener("submit", async (e) => {
  e.preventDefault();
  const titre = champTitre.value.trim();
  if (!titre) return;
  if (await envoyerAgenda("/agenda", { titre, date: jourAgenda, heure: champHeure.value || null })) {
    champTitre.value = "";
    champHeure.value = "";
  }
});

// Un rappel : la fenêtre clignote en doré pendant 10 secondes
function signalerRappel() {
  const fenetre = document.getElementById("p-agenda");
  fenetre.classList.add("alerte");
  setTimeout(() => fenetre.classList.remove("alerte"), 10000);
}

setInterval(dessinerCalendrier, 60 * 1000);   // à minuit, "aujourd'hui" change de case
chargerAgenda();
