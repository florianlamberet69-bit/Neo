// Mise en forme des textes de Néo (Markdown simple) : titres, listes, gras, italique, code, citations,
// tableaux, liens. Tout le texte est d'abord « échappé » : rien de ce qu'il contient ne peut devenir du code
// dans la page (sécurité). Seuls les liens http(s) deviennent cliquables.

function echapperHtml(texte) {
  return texte.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
              .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

// La mise en forme à l'intérieur d'une ligne (le texte est déjà échappé)
function miseEnFormeLigne(t) {
  const codes = [];
  // le code `entre accents` est mis de côté pour ne pas être transformé
  t = t.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
  t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
                '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  t = t.replace(/(^|[\s(])(https?:\/\/[^\s<]+[^\s<.,;:!?)])/g,
                '$1<a href="$2" target="_blank" rel="noopener noreferrer">$2</a>');
  t = t.replace(/\*\*([^*]+?)\*\*/g, "<strong>$1</strong>").replace(/__([^_]+?)__/g, "<strong>$1</strong>");
  t = t.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\*)/g, "$1<em>$2</em>");
  t = t.replace(/(^|[^_\w])_([^_\s][^_]*?)_(?!\w)/g, "$1<em>$2</em>");
  t = t.replace(/~~([^~]+)~~/g, "<del>$1</del>");
  return t.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[i]}</code>`);
}

const celluleTableau = (ligne) => ligne.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

// Transforme un texte Markdown en HTML sûr
function rendreMarkdown(source) {
  const lignes = echapperHtml(String(source ?? "")).replace(/\r\n?/g, "\n").split("\n");
  const html = [];
  let paragraphe = [];
  const finirParagraphe = () => {
    if (paragraphe.length) html.push("<p>" + paragraphe.map(miseEnFormeLigne).join("<br>") + "</p>");
    paragraphe = [];
  };
  for (let i = 0; i < lignes.length; i++) {
    const ligne = lignes[i];
    // Bloc de code ``` … ```
    if (/^\s*```/.test(ligne)) {
      finirParagraphe();
      const code = [];
      for (i++; i < lignes.length && !/^\s*```/.test(lignes[i]); i++) code.push(lignes[i]);
      html.push("<pre><code>" + code.join("\n") + "</code></pre>");
      continue;
    }
    if (!ligne.trim()) { finirParagraphe(); continue; }
    // Titres
    const titre = ligne.match(/^\s*(#{1,6})\s+(.*)$/);
    if (titre) {
      finirParagraphe();
      const niveau = Math.min(titre[1].length + 2, 6);   // # → h3 (les fenêtres sont petites)
      html.push(`<h${niveau}>${miseEnFormeLigne(titre[2])}</h${niveau}>`);
      continue;
    }
    // Trait de séparation
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(ligne)) { finirParagraphe(); html.push("<hr>"); continue; }
    // Tableau : une ligne avec des | suivie d'une ligne de tirets
    if (ligne.includes("|") && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(lignes[i + 1] || "")) {
      finirParagraphe();
      const entete = celluleTableau(ligne);
      const corps = [];
      for (i += 2; i < lignes.length && lignes[i].includes("|") && lignes[i].trim(); i++) corps.push(celluleTableau(lignes[i]));
      i--;
      html.push("<table><thead><tr>" + entete.map((c) => `<th>${miseEnFormeLigne(c)}</th>`).join("") + "</tr></thead><tbody>"
        + corps.map((l) => "<tr>" + l.map((c) => `<td>${miseEnFormeLigne(c)}</td>`).join("") + "</tr>").join("")
        + "</tbody></table>");
      continue;
    }
    // Citation
    if (/^\s*&gt;/.test(ligne)) {
      finirParagraphe();
      const cite = [];
      for (; i < lignes.length && /^\s*&gt;/.test(lignes[i]); i++) cite.push(lignes[i].replace(/^\s*&gt;\s?/, ""));
      i--;
      html.push("<blockquote>" + cite.map(miseEnFormeLigne).join("<br>") + "</blockquote>");
      continue;
    }
    // Listes (à puces ou numérotées), avec un niveau d'indentation
    const puce = /^(\s*)([-*+•]|\d+[.)])\s+(.*)$/;
    if (puce.test(ligne)) {
      finirParagraphe();
      const numerotee = /\d/.test(ligne.match(puce)[2]);
      const elements = [];
      for (; i < lignes.length; i++) {
        const m = lignes[i].match(puce);
        if (m && m[1].length <= 1 && /\d/.test(m[2]) !== numerotee) break;   // une autre sorte de liste commence
        if (m) elements.push({ retrait: m[1].length > 1, texte: m[3] });
        else if (lignes[i].trim() && /^\s{2,}/.test(lignes[i]) && elements.length) elements.at(-1).texte += "<br>" + lignes[i].trim();
        else break;
      }
      i--;
      const balise = numerotee ? "ol" : "ul";
      let rendu = `<${balise}>`, dansSous = false;
      for (const el of elements) {
        if (el.retrait && !dansSous) { rendu = rendu.replace(/<\/li>$/, "") + "<ul>"; dansSous = true; }
        else if (!el.retrait && dansSous) { rendu += "</ul></li>"; dansSous = false; }
        rendu += `<li>${miseEnFormeLigne(el.texte)}</li>`;
      }
      if (dansSous) rendu += "</ul></li>";
      html.push(rendu + `</${balise}>`);
      continue;
    }
    paragraphe.push(ligne);
  }
  finirParagraphe();
  return html.join("");
}

// --- Les bulles de la conversation ---
// Le texte brut est gardé dans bulle.brut (pour copier, pour la liseuse) ; l'affichage est mis en forme.
// Chaque message de toi ou de Néo a un petit bouton ⧉ pour le copier.
function remplirBulle(bulle, texte) {
  bulle.brut = texte;
  const misEnForme = bulle.classList.contains("neo") || bulle.classList.contains("toi");
  if (!misEnForme) { bulle.textContent = texte; return; }
  if (!bulle.contenu) {
    bulle.contenu = document.createElement("div");
    bulle.contenu.className = "bulle-contenu";
    const copier = document.createElement("button");
    copier.type = "button";
    copier.className = "bulle-copier";
    copier.title = "Copier ce message";
    copier.textContent = "⧉";
    copier.addEventListener("click", async (e) => {
      e.stopPropagation();
      await navigator.clipboard.writeText(bulle.brut || "");
      copier.textContent = "✓";
      setTimeout(() => { copier.textContent = "⧉"; }, 1200);
    });
    bulle.replaceChildren(copier, bulle.contenu);
  }
  // Néo est mis en forme ; ton message reste tel que tu l'as écrit
  if (bulle.classList.contains("neo")) bulle.contenu.innerHTML = rendreMarkdown(texte);
  else bulle.contenu.textContent = texte;
}

// Ajoute du texte à une bulle qui s'écrit (la mise en forme est refaite au plus une fois par image)
function completerBulle(bulle, morceau) {
  bulle.brut = (bulle.brut || "") + morceau;
  if (bulle.rendu) return;
  bulle.rendu = requestAnimationFrame(() => {
    bulle.rendu = 0;
    remplirBulle(bulle, bulle.brut);
    const fil = bulle.parentElement;
    if (fil) fil.scrollTop = fil.scrollHeight;
  });
}

// Le texte d'une bulle, tel qu'il a été écrit
const texteBulle = (bulle) => (bulle.brut !== undefined ? bulle.brut : bulle.textContent);

// Avant d'envoyer un très long texte à Néo : on prévient (ça consomme beaucoup, et au-delà d'une
// certaine taille Néo ne peut plus tout lire d'un coup). Renvoie true si on peut envoyer.
const LONG_TEXTE = 20000, TROP_LONG_TEXTE = 500000;
function confirmerLongTexte(texte) {
  if (texte.length < LONG_TEXTE) return true;
  const caracteres = texte.length.toLocaleString("fr-FR");
  const jetons = Math.round(texte.length / 3.5).toLocaleString("fr-FR");
  if (texte.length >= TROP_LONG_TEXTE) {
    return confirm(`Ce texte fait ${caracteres} caractères (environ ${jetons} jetons).\n\n`
      + "C'est probablement trop long pour que Néo le lise d'un coup : il risque de refuser. "
      + "Mieux vaut le découper en plusieurs parties.\n\nL'envoyer quand même ?");
  }
  return confirm(`Ce texte fait ${caracteres} caractères (environ ${jetons} jetons).\n\n`
    + "Néo va le lire en entier, ce qui consomme plus que d'habitude.\n\nL'envoyer ?");
}
