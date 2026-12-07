// La fenêtre Météo : ta position → la météo du moment, de la semaine et heure par heure.
// Prévisions Météo-France (via Open-Meteo) tant qu'elles existent (~4 jours), complétées par le modèle mondial.
const zoneMeteo = document.getElementById("meteo");
let derniereMeteo = null;   // la dernière météo reçue (pour réafficher sans tout recharger)
let derniereVille = "";
let jourChoisi = null;      // le jour affiché heure par heure (0 = aujourd'hui, null = aucun)
let lieuChoisi = null;      // la ville cherchée { lat, lon, nom } (null = ta position)

// Les codes météo internationaux (WMO) → une description
const CODES_METEO = {
  0: "Ciel dégagé", 1: "Peu nuageux", 2: "Partiellement nuageux", 3: "Couvert",
  45: "Brouillard", 48: "Brouillard givrant",
  51: "Bruine légère", 53: "Bruine", 55: "Bruine forte", 56: "Bruine verglaçante", 57: "Bruine verglaçante",
  61: "Pluie faible", 63: "Pluie", 65: "Forte pluie", 66: "Pluie verglaçante", 67: "Pluie verglaçante",
  71: "Neige faible", 73: "Neige", 75: "Forte neige", 77: "Grains de neige",
  80: "Averses", 81: "Averses", 82: "Fortes averses", 85: "Averses de neige", 86: "Averses de neige",
  95: "Orage", 96: "Orage et grêle", 99: "Orage et grêle",
};
const decrire = (code) => CODES_METEO[code] || "Inconnu";

// Chaque code météo → l'une des familles d'icônes
function typeMeteo(code) {
  if (code === 0) return "soleil";
  if (code <= 2) return "eclaircie";
  if (code === 3) return "nuage";
  if (code <= 48) return "brouillard";
  if (code <= 57) return "bruine";
  if (code <= 67 || (code >= 80 && code <= 82)) return "pluie";
  if (code <= 77 || code === 85 || code === 86) return "neige";
  if (code >= 95) return "orage";
  return "inconnu";
}

// Les icônes holographiques, dessinées sur une grille de 24 × 24
const NUAGE = '<path class="nuage" d="M6.5 18h10.5a3.5 3.5 0 0 0 .4-7A5.5 5.5 0 0 0 7 10.5 3.75 3.75 0 0 0 6.5 18z"/>';
const NUAGE_HAUT = `<g transform="translate(0 -3)">${NUAGE}</g>`;   // le nuage remonté pour laisser place à la pluie
const NUAGE_DECALE = `<g transform="translate(2 1)">${NUAGE}</g>`;  // le nuage devant un petit soleil ou une lune
const ICONES = {
  soleil: '<circle class="or" cx="12" cy="12" r="4.5"/>'
        + '<path class="or rayons" d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1"/>',
  lune: '<path class="or" d="M19 14.5A7.5 7.5 0 1 1 9.5 5a6 6 0 0 0 9.5 9.5z"/>',
  eclaircie: '<circle class="or" cx="8" cy="8" r="3"/><path class="or" d="M8 2.5V4M2.5 8H4M4.1 4.1l1 1M11.9 4.1l-1 1"/>'
           + NUAGE_DECALE,
  eclaircie_nuit: '<path class="or" d="M11.5 9.5A4 4 0 1 1 6.5 4.5a3.2 3.2 0 0 0 5 5z"/>' + NUAGE_DECALE,
  nuage: NUAGE,
  brouillard: NUAGE_HAUT + '<path class="brume" d="M4 18h11"/><path class="brume decale" d="M9 21h11"/>',
  bruine: NUAGE_HAUT + '<path d="M8 19v1M12 20v1M16 19v1"/>',
  pluie: NUAGE_HAUT + '<path d="M8 18l-1 3M12 18l-1 3M16 18l-1 3"/>',
  neige: NUAGE_HAUT + '<path d="M8 19v.01M12 21v.01M16 19v.01M10 22v.01M14 22v.01"/>',
  orage: NUAGE_HAUT + '<path class="or" d="M12.5 15 10 19h4l-2.5 4"/>',
  inconnu: '<path d="M9 9a3 3 0 1 1 4 2.8c-.6.3-1 .8-1 1.5V14M12 17.5v.01"/>',
};

// Ces dessins sont écrits par nous, dans le code (aucune donnée extérieure) : sans risque
function dessin(svg) {
  const boite = document.createElement("span");
  boite.innerHTML = svg;
  return boite.firstElementChild;
}

function icone(code, petite, nuit) {
  let type = typeMeteo(code);
  if (nuit && type === "soleil") type = "lune";             // la nuit, pas de soleil !
  if (nuit && type === "eclaircie") type = "eclaircie_nuit";
  return dessin(`<svg class="icone-meteo${petite ? " petite" : ""}" viewBox="0 0 24 24" aria-hidden="true">`
              + `${ICONES[type]}</svg>`);
}

// Une flèche qui montre où va le vent (la météo donne d'où il vient)
function fleche(direction) {
  const svg = dessin('<svg class="fleche-vent" viewBox="0 0 10 10" aria-hidden="true"><path d="M5 1v8M2 6l3 3 3-3"/></svg>');
  svg.style.transform = `rotate(${Number(direction) || 0}deg)`;
  return svg;
}

// Une valeur : celle de Météo-France si elle existe, sinon celle du modèle mondial
const prendre = (tableau, i) => (Array.isArray(tableau) ? tableau[i] : tableau);
function valeur(bloc, cle, i) {
  return prendre(bloc[cle + "_meteofrance_seamless"], i) ?? prendre(bloc[cle + "_best_match"], i)
      ?? prendre(bloc[cle], i);
}
const deMeteoFrance = (bloc, cle, i) => bloc[cle + "_meteofrance_seamless"]?.[i] != null;
const auPlus = (v, seuil) => v != null && v <= seuil;   // "v ≤ seuil", en ignorant les valeurs manquantes

// Estimation simple du gel (ce n'est pas une alerte officielle)
function gel(h, i) {
  const air = valeur(h, "temperature_2m", i), sol = valeur(h, "soil_temperature_0cm", i);
  if (auPlus(air, 0) || auPlus(sol, 0)) return "GEL";
  if (auPlus(air, 3) && auPlus(valeur(h, "dew_point_2m", i), 0)) return "GEL POSSIBLE";   // gelée blanche au ras du sol
  return "";
}

// Crée un petit élément de page avec du texte (textContent = affiché comme du texte, sécurité)
function creerElement(balise, classe, texte) {
  const e = document.createElement(balise);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte;
  return e;
}

const nomDuJour = (date, options) => new Date(date + "T12:00").toLocaleDateString("fr-FR", options);
const millimetres = (v) => (v ?? 0).toLocaleString("fr-FR", { maximumFractionDigits: 1 });

async function chargerMeteo(lat, lon, nom) {
  lat = lat.toFixed(2);   // arrondi à ~1 km : pas besoin de plus précis (vie privée)
  lon = lon.toFixed(2);
  const [m, lieu] = await Promise.all([
    fetch(`https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}`
        + "&models=meteofrance_seamless,best_match"
        + "&current=temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,wind_direction_10m,weather_code,is_day"
        + "&hourly=temperature_2m,weather_code,precipitation_probability,precipitation,dew_point_2m,"
        + "wind_speed_10m,wind_gusts_10m,wind_direction_10m,soil_temperature_0cm,is_day"
        + "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&forecast_days=8&timezone=auto")
      .then((r) => r.json()),
    nom ? Promise.resolve({ city: nom })          // on connaît déjà le nom
        : fetch(`https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=${lat}&longitude=${lon}&localityLanguage=fr`)
            .then((r) => r.json()).catch(() => ({})),   // le nom de la ville est un bonus
  ]);
  if (!nom) {   // ta vraie position : on la prête à Néo (gardée en mémoire seulement, jamais sur le disque)
    fetch("/position", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lat: Number(lat), lon: Number(lon), ville: lieu.city || lieu.locality || "" }),
    }).catch(() => {});
    afficherPosition({ ville: lieu.city || lieu.locality || "" });   // le nom de ta ville, sur le radar
  }
  afficherMeteo(m, lieu.city || lieu.locality || "Ta position");
}

// Un clic sur un jour : on ouvre son détail (ou on le referme si c'était déjà lui)
function choisirJour(j) {
  jourChoisi = jourChoisi === j ? null : j;
  if (lieuChoisi) retourDans = RETOUR_AUTO;   // tu consultes encore : on relance le compte à rebours
  if (derniereMeteo) afficherMeteo(derniereMeteo, derniereVille);
}

function afficherMeteo(m, ville) {
  derniereMeteo = m;
  derniereVille = ville;
  const c = m.current, d = m.daily;
  const arrondi = (v) => (v == null ? "–" : Math.round(v) + "°");

  // En haut : le lieu
  const entete = creerElement("div", "meteo-lieu", "◎ " + ville);

  // La météo du moment : l'icône, la température, et à côté le temps qu'il fait (clic = aujourd'hui heure par heure)
  const actuel = creerElement("div", "meteo-actuel" + (jourChoisi === 0 ? " choisi" : ""));
  actuel.title = "Clic : aujourd'hui heure par heure";
  const resume = creerElement("div", "meteo-resume");
  resume.append(creerElement("div", "meteo-ciel", decrire(valeur(c, "weather_code"))),
                creerElement("div", "meteo-extremes",
                             `↑ ${arrondi(valeur(d, "temperature_2m_max", 0))}   ↓ ${arrondi(valeur(d, "temperature_2m_min", 0))}`),
                creerElement("div", "meteo-ressenti", "ressenti " + arrondi(valeur(c, "apparent_temperature"))));
  actuel.append(icone(valeur(c, "weather_code"), false, valeur(c, "is_day") === 0),
                creerElement("span", "meteo-temp", arrondi(valeur(c, "temperature_2m"))), resume);
  actuel.addEventListener("click", () => choisirJour(0));

  // Le vent, l'humidité, la pluie : en colonne, à droite du temps qu'il fait
  const pluie = valeur(d, "precipitation_probability_max", 0);
  const details = creerElement("div", "meteo-details");
  const info = (titre, ...valeurs) => {
    const ligne = creerElement("div", "meteo-info");
    const v = creerElement("span", "meteo-valeur");
    v.append(...valeurs);
    ligne.append(creerElement("span", "meteo-libelle", titre), v);
    return ligne;
  };
  details.append(info("Vent", Math.round(valeur(c, "wind_speed_10m")) + " km/h ", fleche(valeur(c, "wind_direction_10m"))),
                 info("Humidité", valeur(c, "relative_humidity_2m") + " %"),
                 info("Pluie", (pluie ?? "–") + " %"));
  actuel.append(details);

  // Les 7 prochains jours : une barre montre les températures du jour sur l'échelle de la semaine
  const jours = creerElement("div", "meteo-jours");
  const mins = [], maxs = [];
  for (let j = 1; j < d.time.length; j++) { mins.push(valeur(d, "temperature_2m_min", j)); maxs.push(valeur(d, "temperature_2m_max", j)); }
  const bas = Math.min(...mins.filter((v) => v != null)), haut = Math.max(...maxs.filter((v) => v != null));
  const echelle = (v) => (haut > bas ? (v - bas) / (haut - bas) : 0.5);
  for (let j = 1; j < d.time.length; j++) {
    const jour = creerElement("div", "meteo-jour" + (jourChoisi === j ? " choisi" : ""));
    jour.title = "Clic : heure par heure";
    const mini = valeur(d, "temperature_2m_min", j), maxi = valeur(d, "temperature_2m_max", j);
    const barre = creerElement("span", "meteo-barre");
    const plein = creerElement("span", "meteo-barre-plein");
    if (mini != null && maxi != null) {
      plein.style.bottom = (echelle(mini) * 100).toFixed(0) + "%";
      plein.style.top = ((1 - echelle(maxi)) * 100).toFixed(0) + "%";
    }
    barre.append(plein);
    const p = valeur(d, "precipitation_probability_max", j);
    jour.append(creerElement("span", "meteo-nom-jour", nomDuJour(d.time[j], { weekday: "short" }).replace(".", "").toUpperCase()),
                icone(valeur(d, "weather_code", j), true),
                creerElement("span", "meteo-max", arrondi(maxi)), barre,
                creerElement("span", "meteo-min", arrondi(mini)),
                creerElement("span", "meteo-pluie-jour" + (p >= 50 ? " forte" : ""), p == null ? "" : p + " %"));
    jour.addEventListener("click", () => choisirJour(j));
    jours.append(jour);
  }

  const lien = creerElement("a", "meteo-lien", "Météo agricole ›");
  lien.href = "https://www.lameteoagricole.net/";
  lien.target = "_blank";
  lien.rel = "noopener";

  const morceaux = [entete, actuel, jours];
  if (jourChoisi !== null) morceaux.push(heureParHeure(m, jourChoisi));
  morceaux.push(lien);
  zoneMeteo.replaceChildren(...morceaux);
}

// Le tableau heure par heure d'un jour
function heureParHeure(m, j) {
  const h = m.hourly, date = m.daily.time[j];
  const maintenant = m.current.time.slice(0, 13);   // ex. "2026-12-05T14" = l'heure en cours
  const table = document.createElement("table");
  const entete = table.insertRow();
  for (const titre of ["Heure", "Ciel", "Temp.", "Rosée", "Pluie", "Vent km/h", "Rafales"]) {
    entete.append(creerElement("th", "", titre));
  }
  let meteoFrance = false;
  h.time.forEach((t, i) => {
    if (!t.startsWith(date)) return;                          // une heure d'un autre jour
    if (j === 0 && t.slice(0, 13) < maintenant) return;       // aujourd'hui : seulement les heures à venir
    if (deMeteoFrance(h, "temperature_2m", i)) meteoFrance = true;
    const alerte = gel(h, i);
    const ligne = table.insertRow();
    if (alerte) ligne.className = "gel";
    const cellule = (...contenu) => { const td = ligne.insertCell(); td.append(...contenu); return td; };
    cellule(t.slice(11, 13) + "h");
    cellule(icone(valeur(h, "weather_code", i), true, valeur(h, "is_day", i) === 0));
    const temp = cellule(Math.round(valeur(h, "temperature_2m", i)) + "°");
    if (alerte) temp.append(creerElement("span", "badge-gel", alerte));
    cellule(Math.round(valeur(h, "dew_point_2m", i)) + "°");
    cellule(`${valeur(h, "precipitation_probability", i) ?? "–"} % · ${millimetres(valeur(h, "precipitation", i))} mm`);
    cellule(Math.round(valeur(h, "wind_speed_10m", i)) + " ", fleche(valeur(h, "wind_direction_10m", i)));
    cellule(Math.round(valeur(h, "wind_gusts_10m", i)) + " km/h");
  });
  const bloc = creerElement("div", "meteo-heures");
  bloc.append(
    creerElement("div", "meteo-titre-heures",
                 nomDuJour(date, { weekday: "long", day: "numeric", month: "long" }).toUpperCase() + " · HEURE PAR HEURE"),
    table,
    creerElement("div", "meteo-source", meteoFrance
      ? "Prévisions Météo-France (AROME / ARPEGE)"
      : "Prévisions du modèle mondial (Météo-France ne prévoit pas aussi loin)"),
  );
  return bloc;
}

// On demande ta position à Windows, puis on charge la météo
async function localiser() {
  // Un lieu fixé dans les réglages de Néo (config.LIEU) passe avant la position de Windows, qui peut se tromper
  const fixe = await fetch("/meteo/lieu").then((r) => r.json()).then((d) => d.lieu).catch(() => null);
  if (fixe && !lieuChoisi) {
    afficherPosition({ lat: fixe.lat, lon: fixe.lon, precision: 1500, ville: fixe.nom });
    chargerMeteo(fixe.lat, fixe.lon, fixe.nom)
      .catch(() => { zoneMeteo.textContent = "Météo indisponible (pas d'internet ?)."; });
    return;
  }
  if (!navigator.geolocation) {
    zoneMeteo.textContent = "Localisation impossible sur ce navigateur.";
    return;
  }
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      // Le radar affiche ta position précise (elle reste sur ton PC, rien n'est envoyé)
      afficherPosition({ lat: pos.coords.latitude, lon: pos.coords.longitude, precision: pos.coords.accuracy });
      if (lieuChoisi) return;   // entre-temps, tu as choisi une ville : on ne l'écrase pas
      chargerMeteo(pos.coords.latitude, pos.coords.longitude)
        .catch(() => { zoneMeteo.textContent = "Météo indisponible (pas d'internet ?)."; });
    },
    () => {
      zoneMeteo.textContent = "Position refusée ou introuvable. Vérifie Paramètres Windows › "
                            + "Confidentialité et sécurité › Localisation.";
    },
    { maximumAge: 15 * 60 * 1000, timeout: 15000 },   // une position de moins de 15 min suffit
  );
}

// --- La barre de recherche ---
const champVille = document.getElementById("meteo-ville");
const listeVilles = document.getElementById("meteo-suggestions");
let attenteRecherche = null;   // petit délai pour ne pas chercher à chaque lettre
let villesTrouvees = [];

function decrireVille(v) {
  return [v.admin2, v.admin1, v.country].filter((x) => x && x !== v.name).join(", ");
}

async function chercherVilles(texte) {
  const reponse = await fetch("https://geocoding-api.open-meteo.com/v1/search?count=5&language=fr&format=json&name="
                              + encodeURIComponent(texte));
  villesTrouvees = (await reponse.json()).results || [];
  listeVilles.replaceChildren(...villesTrouvees.map((v) => {
    const ligne = creerElement("li", "", `› ${v.name} — ${decrireVille(v)}`);
    ligne.addEventListener("click", () => choisirVille(v));
    return ligne;
  }));
}

function choisirVille(v) {
  lieuChoisi = { lat: v.latitude, lon: v.longitude, nom: v.name };
  jourChoisi = null;
  retourDans = RETOUR_AUTO;                    // le compte à rebours démarre
  champVille.value = "";
  listeVilles.replaceChildren();
  zoneMeteo.textContent = "Chargement de la météo de " + v.name + "...";
  actualiser();
}

champVille.addEventListener("input", () => {
  clearTimeout(attenteRecherche);
  const texte = champVille.value.trim();
  if (texte.length < 2) { listeVilles.replaceChildren(); return; }
  attenteRecherche = setTimeout(() => chercherVilles(texte).catch(() => {}), 300);   // on attend 0,3 s de pause
});

document.getElementById("meteo-recherche").addEventListener("submit", (e) => {
  e.preventDefault();                          // Entrée = la 1re suggestion
  if (villesTrouvees[0]) choisirVille(villesTrouvees[0]);
});

// --- Retour à ta position ---
const RETOUR_AUTO = 2 * 60;   // secondes avant de revenir à ta position après une recherche
const zoneRetour = document.getElementById("meteo-retour");
let retourDans = 0;           // le compte à rebours, en secondes

// Revenir à la météo de ta position (bouton ICI, ou fin du compte à rebours)
function revenirIci() {
  lieuChoisi = null;
  jourChoisi = null;
  zoneRetour.textContent = "";
  zoneMeteo.textContent = "Localisation en cours...";
  actualiser();
}

document.getElementById("meteo-ici").addEventListener("click", revenirIci);

// Chaque seconde : on fait avancer le compte à rebours
setInterval(() => {
  if (!lieuChoisi) return;
  retourDans--;
  if (retourDans <= 0) { revenirIci(); return; }
  const minutes = Math.floor(retourDans / 60), secondes = String(retourDans % 60).padStart(2, "0");
  zoneRetour.textContent = `Retour à ta position dans ${minutes}:${secondes}`;
}, 1000);

// Met à jour la météo : la ville cherchée, ou ta position
function actualiser() {
  if (lieuChoisi) {
    chargerMeteo(lieuChoisi.lat, lieuChoisi.lon, lieuChoisi.nom)
      .catch(() => { zoneMeteo.textContent = "Météo indisponible (pas d'internet ?)."; });
  } else {
    localiser();
  }
}

actualiser();
setInterval(actualiser, 30 * 60 * 1000);   // mise à jour toutes les 30 minutes
