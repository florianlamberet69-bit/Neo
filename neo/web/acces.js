// Accès à distance : mot de passe et appareils connectés (bouton 🔐 de l'en-tête).
// Chargé en premier : si la connexion d'un appareil a été retirée, toute la page repart vers /connexion.
(() => {
  // Chaque page ouverte a son identifiant : Néo sait ainsi où jouer sa voix (cet appareil ou le PC)
  window.NEO_PAGE = (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2, 12));
  const fetchOrigine = window.fetch.bind(window);
  window.fetch = async (ressource, options = {}) => {
    const entetes = new Headers(options.headers || {});
    entetes.set("X-Neo-Page", window.NEO_PAGE);
    const r = await fetchOrigine(ressource, { ...options, headers: entetes });
    if (r.status === 401 && !location.pathname.startsWith("/connexion")) location.replace("/connexion");
    return r;
  };

  // Rend Néo installable comme une appli (téléphone, tablette, PC)
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});

  document.addEventListener("DOMContentLoaded", () => {
    const zone = document.querySelector(".outils-entete");
    if (!zone) return;
    const conteneur = document.createElement("span");
    conteneur.className = "reglage-acces";
    conteneur.innerHTML = `<button id="acces" class="bouton-entete" type="button" title="Accès à distance : mot de passe et appareils">🔐</button>
      <div id="panneau-acces" hidden></div>`;
    zone.prepend(conteneur);
    const bouton = conteneur.querySelector("#acces"), panneau = conteneur.querySelector("#panneau-acces");

    const date = (t) => new Date(t * 1000).toLocaleString("fr-FR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
    const el = (balise, texte, classe) => { const e = document.createElement(balise); if (texte) e.textContent = texte; if (classe) e.className = classe; return e; };
    const envoyer = (adresse, donnees) => fetch(adresse, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(donnees || {}) }).then(async (r) => ({ ok: r.ok, d: await r.json().catch(() => ({})) }));

    // ⏻ Quitter Néo : seulement sur le PC de Néo (l'appli tourne sans console, il faut un moyen de l'arrêter)
    fetch("/acces").then((r) => r.json()).then((etat) => {
      if (!etat.depuis_le_pc) return;
      const quitter = el("button", "⏻", "bouton-entete");
      quitter.type = "button"; quitter.id = "quitter-neo";
      quitter.title = "Arrêter Néo (micro, voix, tâches automatiques…). Pour le relancer : l'icône Néo du bureau.";
      quitter.addEventListener("click", async () => {
        if (!confirm("Arrêter complètement Néo ?\nIl ne t'écoutera plus et les tâches automatiques s'arrêteront.")) return;
        await envoyer("/arreter");
        setTimeout(() => window.close(), 600);
      });
      zone.append(quitter);
    }).catch(() => {});

    function afficher(etat) {
      panneau.replaceChildren();
      panneau.append(el("h3", "ACCÈS À DISTANCE"));
      panneau.append(el("p", etat.mot_de_passe
        ? "Les autres appareils (téléphone, tablette…) entrent avec ton mot de passe."
        : "Aucun mot de passe : aucun autre appareil ne peut se connecter. Choisis-en un (10 caractères minimum).", "acces-info"));

      // Choisir / changer le mot de passe
      const form = el("form"); form.className = "acces-mdp";
      if (etat.mot_de_passe) form.append(Object.assign(el("input"), { type: "password", placeholder: "Mot de passe actuel", autocomplete: "current-password", name: "actuel" }));
      form.append(Object.assign(el("input"), { type: "password", placeholder: "Nouveau mot de passe", autocomplete: "new-password", name: "nouveau", minLength: 10, required: true }));
      form.append(Object.assign(el("input"), { type: "password", placeholder: "Encore une fois", autocomplete: "new-password", name: "encore", required: true }));
      const ok = el("button", etat.mot_de_passe ? "CHANGER LE MOT DE PASSE" : "CHOISIR LE MOT DE PASSE"); ok.type = "submit";
      const message = el("div", "", "acces-message");
      form.append(ok, message);
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (form.nouveau.value !== form.encore.value) { message.textContent = "Les deux mots de passe ne sont pas identiques."; return; }
        if (etat.mot_de_passe && !confirm("Changer le mot de passe déconnecte tous les autres appareils. Continuer ?")) return;
        const { ok: reussi, d } = await envoyer("/acces/mot-de-passe", { nouveau: form.nouveau.value, actuel: form.actuel?.value });
        if (reussi) { afficher(d); panneau.querySelector(".acces-message").textContent = "Mot de passe enregistré ✓"; }
        else message.textContent = d.erreur || "Impossible.";
      });
      panneau.append(form);

      // Les appareils connectés
      panneau.append(el("h3", `APPAREILS CONNECTÉS (${etat.appareils.length})`));
      if (!etat.appareils.length) panneau.append(el("p", "Aucun pour l'instant.", "acces-info"));
      for (const a of etat.appareils) {
        const ligne = el("div", "", "acces-appareil");
        const infos = el("div");
        infos.append(el("b", a.nom + (a.id === etat.actuel ? " (cet appareil)" : "")));
        infos.append(el("small", `connecté le ${date(a.cree)} · vu le ${date(a.vu)}`));
        const retirer = el("button", "Déconnecter"); retirer.type = "button";
        retirer.addEventListener("click", async () => {
          if (!confirm(`Déconnecter « ${a.nom} » ? Il devra redonner le mot de passe.`)) return;
          const { ok: reussi, d } = await envoyer("/acces/deconnecter", { id: a.id });
          if (reussi) afficher(d);
        });
        ligne.append(infos, retirer);
        panneau.append(ligne);
      }
      if (etat.actuel) {
        const sortir = el("button", "SE DÉCONNECTER DE CET APPAREIL", "acces-sortir"); sortir.type = "button";
        sortir.addEventListener("click", async () => { await envoyer("/deconnexion"); location.replace("/connexion"); });
        panneau.append(sortir);
      }
    }

    bouton.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!panneau.hidden) { panneau.hidden = true; return; }
      afficher(await (await fetch("/acces")).json());
      panneau.hidden = false;
    });
    panneau.addEventListener("click", (e) => e.stopPropagation());
    document.addEventListener("click", () => { panneau.hidden = true; });
  });
})();
