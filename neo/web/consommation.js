// --- Les cartes des IA : tokens et coût du mois en euros. Un clic = Néo passe sur cette IA ---
const zoneCartes = document.getElementById("ia-cartes");

// 48213 → "48,2 k" ; 1250000 → "1,25 M"
function formaterTokens(n) {
  if (n >= 1e6) return (n / 1e6).toFixed(2).replace(".", ",") + " M";
  if (n >= 1e3) return (n / 1e3).toFixed(1).replace(".", ",") + " k";
  return String(n);
}

function formaterEuros(e) {
  return e.toLocaleString("fr-FR", { style: "currency", currency: "EUR",
                                      minimumFractionDigits: 2, maximumFractionDigits: e < 1 ? 3 : 2 });
}

async function chargerConsommation() {
  const donnees = await (await fetch("/consommation")).json();
  zoneCartes.replaceChildren();
  for (const m of donnees.modeles) {
    const carte = document.createElement("button");
    carte.type = "button";
    carte.className = "ia-carte" + (m.actif ? " actif" : "");
    carte.title = `${m.nom} (${m.role}) · ${formaterTokens(m.tokens)} tokens ce mois-ci\n`
      + (m.actif ? "IA utilisée par Néo" : "Clic : passer Néo sur " + m.nom);
    const ligne = (classe, texte) => {
      const span = document.createElement("span");
      span.className = classe;
      span.textContent = texte;
      carte.append(span);
    };
    ligne("ia-nom", m.nom);
    ligne("ia-role", m.actif ? "● actif" : m.role);
    ligne("ia-tokens", formaterTokens(m.tokens) + " tokens");
    ligne("ia-cout", formaterEuros(m.euros));
    if (!m.actif) carte.addEventListener("click", () => choisirIA(m.id, m.nom));
    zoneCartes.append(carte);
  }
  zoneCartes.title = `Ce mois-ci · estimation (1 $ = ${donnees.taux.toFixed(3).replace(".", ",")} €)`;
}

async function choisirIA(modele, nom) {
  const reponse = await fetch("/modele", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ modele }),
  });
  if (reponse.ok) ajouterBulle("systeme", "Néo utilise maintenant " + nom + ".");
  else ajouterBulle("erreur", "Impossible de changer d'IA.");
  // la mise à jour des cartes arrive par le canal en direct (événement "consommation")
}

chargerConsommation();
