"""La météo pour Néo : prévisions Météo-France (via Open-Meteo), complétées par le modèle mondial."""
import json
import urllib.parse
import urllib.request
from datetime import date

from neo import config
from neo.agenda import JOURS

ADRESSE_PREVISIONS = "https://api.open-meteo.com/v1/forecast"
ADRESSE_VILLES = "https://geocoding-api.open-meteo.com/v1/search"
MODELES = ("meteofrance_seamless", "best_match")   # Météo-France d'abord, le modèle mondial ensuite
DIRECTIONS = ["N", "NE", "E", "SE", "S", "SO", "O", "NO"]

# Les codes météo internationaux (WMO) → une description
CODES_METEO = {
    0: "ciel dégagé", 1: "peu nuageux", 2: "partiellement nuageux", 3: "couvert",
    45: "brouillard", 48: "brouillard givrant",
    51: "bruine légère", 53: "bruine", 55: "bruine forte", 56: "bruine verglaçante", 57: "bruine verglaçante",
    61: "pluie faible", 63: "pluie", 65: "forte pluie", 66: "pluie verglaçante", 67: "pluie verglaçante",
    71: "neige faible", 73: "neige", 75: "forte neige", 77: "grains de neige",
    80: "averses", 81: "averses", 82: "fortes averses", 85: "averses de neige", 86: "averses de neige",
    95: "orage", 96: "orage et grêle", 99: "orage et grêle",
}

# (latitude, longitude, ville) envoyée par la fenêtre Météo : gardée en mémoire, jamais sur le disque
position_actuelle = None


def lieu_fixe():
    """Le lieu choisi dans config.LIEU (latitude, longitude, nom), ou None."""
    l = getattr(config, "LIEU", None)
    return (l["lat"], l["lon"], l["nom"]) if isinstance(l, dict) and "lat" in l and "lon" in l else None


position_actuelle = lieu_fixe()


def _telecharger(adresse, parametres):
    url = adresse + "?" + urllib.parse.urlencode(parametres)
    with urllib.request.urlopen(url, timeout=15) as reponse:
        return json.load(reponse)


def _valeur(bloc, cle, i=None):
    """La valeur de Météo-France si elle existe, sinon celle du modèle mondial."""
    for modele in MODELES:
        serie = bloc.get(f"{cle}_{modele}")
        v = serie[i] if isinstance(serie, list) else serie
        if v is not None:
            return v
    v = bloc.get(cle)
    return v[i] if isinstance(v, list) else v


def _de_meteo_france(bloc, cle, i):
    serie = bloc.get(f"{cle}_meteofrance_seamless")
    return isinstance(serie, list) and serie[i] is not None


def _au_plus(v, seuil):
    return v is not None and v <= seuil


def _nombre(v, decimales=0):
    """12.34 → « 12 » (ou « 12,3 » avec 1 décimale) ; valeur manquante → « ? »."""
    if v is not None and round(v, decimales) == 0:
        v = 0          # évite d'afficher « -0 »
    return "?" if v is None else f"{v:.{decimales}f}".replace(".", ",")


def _jour(iso):
    d = date.fromisoformat(iso)
    return f"{JOURS[d.weekday()]} {d.strftime('%d/%m')}"


def trouver_lieu(nom):
    """Cherche une ville. Renvoie (latitude, longitude, description) ou None."""
    resultats = _telecharger(ADRESSE_VILLES, {"name": nom, "count": 1, "language": "fr", "format": "json"})
    if not resultats.get("results"):
        return None
    v = resultats["results"][0]
    details = ", ".join(x for x in (v.get("admin1"), v.get("country")) if x)
    return v["latitude"], v["longitude"], f"{v['name']} ({details})" if details else v["name"]


def resume(lat, lon, nom, jour=None):
    """Le texte envoyé à Néo : la semaine, ou le détail heure par heure d'un jour (AAAA-MM-JJ)."""
    m = _telecharger(ADRESSE_PREVISIONS, {
        "latitude": round(lat, 2), "longitude": round(lon, 2),
        "models": ",".join(MODELES),
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,wind_speed_10m,weather_code",
        "hourly": "temperature_2m,weather_code,precipitation_probability,precipitation,dew_point_2m,"
                  "wind_speed_10m,wind_gusts_10m,wind_direction_10m,soil_temperature_0cm",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
                 "precipitation_probability_max,wind_gusts_10m_max",
        "forecast_days": 8, "timezone": "auto",
    })
    c, d, h = m["current"], m["daily"], m["hourly"]
    lignes = [
        f"Lieu : {nom}",
        f"Maintenant : {_nombre(_valeur(c, 'temperature_2m'))} °C (ressenti {_nombre(_valeur(c, 'apparent_temperature'))}), "
        f"{CODES_METEO.get(_valeur(c, 'weather_code'), 'temps inconnu')}, vent {_nombre(_valeur(c, 'wind_speed_10m'))} km/h, "
        f"humidité {_nombre(_valeur(c, 'relative_humidity_2m'))} %.",
    ]
    if jour is None:
        lignes.append("Les 8 prochains jours :")
        for i, iso in enumerate(d["time"]):
            tmin = _valeur(d, "temperature_2m_min", i)
            source = "Météo-France" if _de_meteo_france(d, "temperature_2m_max", i) else "modèle mondial"
            ligne = (f"- {_jour(iso)} : {CODES_METEO.get(_valeur(d, 'weather_code', i), 'temps inconnu')}, "
                     f"{_nombre(tmin)} à {_nombre(_valeur(d, 'temperature_2m_max', i))} °C, "
                     f"pluie {_nombre(_valeur(d, 'precipitation_sum', i), 1)} mm "
                     f"({_nombre(_valeur(d, 'precipitation_probability_max', i))} %), "
                     f"rafales jusqu'à {_nombre(_valeur(d, 'wind_gusts_10m_max', i))} km/h [{source}]")
            lignes.append(ligne + (" ; risque de gel" if _au_plus(tmin, 0) else ""))
        return "\n".join(lignes)

    heures = [i for i, t in enumerate(h["time"]) if t.startswith(jour)]
    if not heures:
        return None                                   # date hors des 8 jours de prévision
    lignes.append(f"Heure par heure, {_jour(jour)} :")
    for i in heures:
        air, sol, rosee = (_valeur(h, cle, i) for cle in ("temperature_2m", "soil_temperature_0cm", "dew_point_2m"))
        gel = ("GEL" if _au_plus(air, 0) or _au_plus(sol, 0)
               else "gel possible" if _au_plus(air, 3) and _au_plus(rosee, 0) else "")
        direction = _valeur(h, "wind_direction_10m", i)
        vers = DIRECTIONS[round(direction / 45) % 8] if direction is not None else "?"
        lignes.append(
            f"- {h['time'][i][11:13]}h : {_nombre(air)} °C, rosée {_nombre(rosee)}, "
            f"{CODES_METEO.get(_valeur(h, 'weather_code', i), 'temps inconnu')}, "
            f"pluie {_nombre(_valeur(h, 'precipitation_probability', i))} % / {_nombre(_valeur(h, 'precipitation', i), 1)} mm, "
            f"vent {_nombre(_valeur(h, 'wind_speed_10m', i))} km/h de {vers} "
            f"(rafales {_nombre(_valeur(h, 'wind_gusts_10m', i))})" + (f" [{gel}]" if gel else ""))
    return "\n".join(lignes)
