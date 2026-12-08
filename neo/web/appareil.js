// Le micro et la voix SUR L'APPAREIL (téléphone, tablette, ou PC quand Néo est en ligne).
// Sur le PC de Néo lui-même, rien ne change : le micro et l'enceinte restent gérés par Python.
// Ailleurs : le bouton micro capte le son ici, l'envoie au serveur par paquets de 250 ms (µ-law 16 kHz),
// et la voix de Néo est jouée par cet appareil.
(() => {
  const TAUX = 16000, PAQUET = TAUX / 4;          // 250 ms de son par envoi
  let surAppareil = false;                        // false = page ouverte sur le PC de Néo
  let flux = null, contexte = null, noeud = null; // le micro en cours
  let enCours = [], tailleEnCours = 0;
  const lecteur = new Audio();                    // un seul lecteur, débloqué au premier toucher (règle des téléphones)
  lecteur.preload = "auto";
  let lectureId = null;
  // Appli Android de Néo (version avec micro natif) : c'est l'appli qui capte le son et l'envoie au serveur,
  // même quand on est dans une autre appli (bulle, touche du téléphone). Sinon : le micro de la page.
  const android = typeof window.NeoAndroid?.micro === "function" ? window.NeoAndroid : null;
  let microAndroid = false;
  let reprendreAuRetour = false;                  // navigateur : le micro était allumé quand on a quitté la page

  const poster = (adresse, donnees) => fetch(adresse, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(donnees || {}) });

  // --- µ-law (G.711) : 1 octet par échantillon au lieu de 2, sans perte audible pour la voix ---
  function versMulaw(echantillons) {
    const sortie = new Uint8Array(echantillons.length);
    for (let i = 0; i < echantillons.length; i++) {
      let s = Math.trunc(Math.max(-1, Math.min(1, echantillons[i])) * 32767);
      const signe = s < 0 ? 0x80 : 0;
      if (s < 0) s = -s;
      s = Math.min(s + 132, 32635);
      let exposant = 7;
      for (let masque = 0x4000; (s & masque) === 0 && exposant > 0; masque >>= 1) exposant--;
      const mantisse = (s >> (exposant + 3)) & 0x0f;
      sortie[i] = ~(signe | (exposant << 4) | mantisse) & 0xff;
    }
    return sortie;
  }

  function enBase64(octets) {
    let binaire = "";
    for (let i = 0; i < octets.length; i += 0x8000) binaire += String.fromCharCode.apply(null, octets.subarray(i, i + 0x8000));
    return btoa(binaire);
  }

  // Le petit programme qui tourne dans le fil audio : il ramène le son à 16 kHz et le transmet
  const PROCESSEUR = `
    class Capteur extends AudioWorkletProcessor {
      constructor() { super(); this.pas = sampleRate / ${TAUX}; this.pos = 0; }
      process(entrees) {
        const canal = entrees[0] && entrees[0][0];
        if (canal) {
          const sortie = [];
          for (; this.pos < canal.length; this.pos += this.pas) sortie.push(canal[Math.floor(this.pos)]);
          this.pos -= canal.length;
          this.port.postMessage(Float32Array.from(sortie));
        }
        return true;
      }
    }
    registerProcessor("capteur-neo", Capteur);`;

  function envoyerPaquet() {
    if (!tailleEnCours) return;
    const tout = new Float32Array(tailleEnCours);
    let pos = 0;
    for (const morceau of enCours) { tout.set(morceau, pos); pos += morceau.length; }
    enCours = []; tailleEnCours = 0;
    aEnvoyer.push(versMulaw(tout));
    if (!envoiEnCours) envoyerLaFile();
  }

  // Les paquets partent l'un après l'autre, dans l'ordre. Si le réseau est lent, ce qui s'est accumulé
  // pendant un envoi part d'un seul coup au suivant (au lieu d'une file qui s'allonge sans fin).
  let aEnvoyer = [], envoiEnCours = false;
  async function envoyerLaFile() {
    envoiEnCours = true;
    while (aEnvoyer.length && flux) {
      const total = aEnvoyer.reduce((n, a) => n + a.length, 0);
      const octets = new Uint8Array(Math.max(aEnvoyer[0].length, Math.min(total, TAUX * 8)));   // 8 s maximum par envoi
      let pos = 0;
      while (aEnvoyer.length && (pos === 0 || pos + aEnvoyer[0].length <= octets.length)) {
        octets.set(aEnvoyer[0], pos); pos += aEnvoyer.shift().length;
      }
      const r = await poster("/ecoute/son", { son: enBase64(octets.subarray(0, pos)) }).catch(() => null);
      if (r && r.status === 503) {
        const d = await r.json().catch(() => ({}));
        ajouterBulle("erreur", d.erreur || "L'écoute est impossible pour le moment.");
        arreterMicro();
      }
    }
    envoiEnCours = false;
  }

  async function demarrerMicro() {
    try {
      flux = await navigator.mediaDevices.getUserMedia({ audio: {
        echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    } catch (e) {
      flux = null;
      ajouterBulle("erreur", "Micro refusé ou introuvable. Autorise le micro pour Néo dans les réglages de l'appareil.");
      return;
    }
    contexte = new AudioContext();
    const url = URL.createObjectURL(new Blob([PROCESSEUR], { type: "application/javascript" }));
    await contexte.audioWorklet.addModule(url);
    URL.revokeObjectURL(url);
    noeud = new AudioWorkletNode(contexte, "capteur-neo");
    noeud.port.onmessage = (e) => {
      enCours.push(e.data); tailleEnCours += e.data.length;
      if (tailleEnCours >= PAQUET) envoyerPaquet();
    };
    contexte.createMediaStreamSource(flux).connect(noeud);
    // Le téléphone a coupé le micro (autre appli, appel…) : on l'éteint proprement au lieu de rester « allumé » pour rien
    flux.getAudioTracks().forEach((piste) => piste.addEventListener("ended", () => arreterMicro()));
    montrerMicro(true);
    window.NeoAndroid?.ecranAllume(true);   // appli Android : l'écran ne se met pas en veille pendant qu'on parle
  }

  function arreterMicro() {
    if (!flux) return;
    flux.getTracks().forEach((piste) => piste.stop());
    flux = null;
    noeud?.disconnect(); noeud = null;
    contexte?.close(); contexte = null;
    enCours = []; tailleEnCours = 0;
    aEnvoyer = [];
    poster("/ecoute/fin").catch(() => {});
    montrerMicro(false);
    window.NeoAndroid?.ecranAllume(false);
  }

  // --- La voix de Néo jouée ici ---
  function finLecture(id) {
    if (id && id === lectureId) {
      lectureId = null;
      poster("/voix/fini", { id }).catch(() => {});
    }
  }
  lecteur.addEventListener("ended", () => finLecture(lectureId));
  lecteur.addEventListener("error", () => finLecture(lectureId));

  function jouer(id) {
    if (lectureId) finLecture(lectureId);
    lectureId = id;
    lecteur.src = "/voix/lecture/" + encodeURIComponent(id);
    lecteur.play().catch(() => {
      // Le navigateur bloque le son tant qu'on n'a pas touché la page : on prévient une fois
      ajouterBulle("systeme", "🔈 Touche l'écran une fois pour que Néo puisse parler sur cet appareil.");
      finLecture(id);
    });
  }

  // Les téléphones n'autorisent le son qu'après un geste : on « débloque » le lecteur au premier toucher
  const SILENCE = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=";
  function debloquer() {
    if (lectureId) return;
    lecteur.src = SILENCE;
    lecteur.play().catch(() => {});
    removeEventListener("pointerdown", debloquer, true);
  }

  window.addEventListener("neo-evenement", (e) => {
    const a = e.detail;
    if (!surAppareil || !a || (a.page && a.page !== window.NEO_PAGE)) return;
    if (android && a.page === window.NEO_PAGE && ["transcription_direct", "voix_jouer"].includes(a.type)) android.activite();
    switch (a.type) {
      case "telephone_action":
        if (a.page !== window.NEO_PAGE) break;
        if (android) android.agir(a.id, JSON.stringify(a));
        else poster("/telephone/resultat", { id: a.id, erreur: "Cette page n'est pas dans l'appli Android de Néo." }).catch(() => {});
        break;
      case "voix_jouer": if (a.page === window.NEO_PAGE) jouer(a.id); break;
      case "voix_stop": if (a.id === lectureId) { lecteur.pause(); finLecture(a.id); } break;
      case "voix_pause": if (a.id === lectureId) lecteur.pause(); break;
      case "voix_reprise": if (a.id === lectureId) lecteur.play().catch(() => {}); break;
      case "ecoute_appareil_fin":
        if (a.page === window.NEO_PAGE) { if (android) android.micro(false); else arreterMicro(); }
        break;
    }
  });

  // --- Le bouton micro : ici, il allume le micro de CET appareil (et pas celui du PC) ---
  let montrerMicro = () => {};
  document.addEventListener("click", (e) => {
    if (!surAppareil || !e.target.closest?.("#micro")) return;
    e.stopPropagation();                          // le clic n'arrive pas jusqu'au bouton : app.js ne touche pas au micro du PC
    if (android) android.micro(!microAndroid);
    else if (flux) arreterMicro(); else demarrerMicro();
  }, true);

  // --- Appli Android : ce que l'appli nous dit ---
  window.neoMicroAndroid = (actif, erreur) => {      // le micro natif s'allume / s'éteint (bouton, bulle, touche)
    microAndroid = Boolean(actif);
    montrerMicro(microAndroid);
    if (erreur) ajouterBulle("erreur", erreur);
  };
  window.neoTelephoneFini = (id, resultat) => {       // une action sur le téléphone est faite (ou impossible)
    poster("/telephone/resultat", { id, texte: resultat?.texte, erreur: resultat?.erreur }).catch(() => {});
  };
  function presenterAndroid() {
    if (!android || !surAppareil) return;
    android.pageNeo(window.NEO_PAGE);
    poster("/telephone/present").catch(() => {});
  }
  window.addEventListener("neo-connexion", (e) => { if (e.detail?.enLigne) presenterAndroid(); });

  // Navigateur : en quittant la page, le téléphone coupe le micro sans prévenir. On l'éteint nous-mêmes,
  // puis on le rallume au retour (c'était le bug « elle ne m'écoute plus »).
  document.addEventListener("visibilitychange", () => {
    if (android || !surAppareil) return;
    if (document.hidden) {
      reprendreAuRetour = Boolean(flux);
      arreterMicro();
    } else if (reprendreAuRetour) {
      reprendreAuRetour = false;
      demarrerMicro();
    }
  });

  fetch("/acces").then((r) => r.json()).then((etat) => {
    surAppareil = !etat.depuis_le_pc;
    if (!surAppareil) return;
    document.body.classList.add("sur-appareil");
    addEventListener("pointerdown", debloquer, true);
    // Les annonces « micro » parlent du micro du PC : on les ignore ici, ce bouton montre celui de l'appareil
    const afficher = afficherMicro;
    montrerMicro = (actif) => {
      afficher(actif);
      boutonMicro.title = actif ? "Micro de cet appareil allumé : parle à Néo (« c'est bon merci » pour finir)"
                                : "Micro éteint : touche pour parler à Néo depuis cet appareil";
    };
    afficherMicro = () => {};
    montrerMicro(microAndroid);
    presenterAndroid();
  }).catch(() => {});
  addEventListener("pagehide", arreterMicro);
})();
