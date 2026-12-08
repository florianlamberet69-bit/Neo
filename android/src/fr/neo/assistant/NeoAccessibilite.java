package fr.neo.assistant;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Path;
import android.graphics.Rect;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;

import java.util.ArrayList;
import java.util.List;

/**
 * Le pilotage du téléphone par Néo (à activer dans Réglages › Accessibilité › Néo).
 * Néo « lit » l'écran sous forme d'une liste d'éléments numérotés (textes, boutons, champs, listes),
 * puis touche, écrit, fait défiler ou appuie sur Retour / Accueil — comme on le ferait avec le doigt.
 * Rien n'est lu ni fait sans une demande de Néo (et donc de Florian) : le service n'écoute pas l'écran tout seul.
 */
public class NeoAccessibilite extends AccessibilityService {
    static NeoAccessibilite instance;
    static final int MAX_ELEMENTS = 120;

    private final List<AccessibilityNodeInfo> elements = new ArrayList<AccessibilityNodeInfo>();

    static boolean active(Context contexte) {
        if (instance != null) return true;
        String services = Settings.Secure.getString(contexte.getContentResolver(),
                Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
        return services != null && services.contains(contexte.getPackageName() + "/");
    }

    @Override
    protected void onServiceConnected() {
        instance = this;
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent evenement) {
        // rien : Néo lit l'écran seulement quand il en a besoin
    }

    @Override
    public void onInterrupt() {
    }

    @Override
    public void onDestroy() {
        instance = null;
        super.onDestroy();
    }

    // ------------------------------------------------------------------ lire l'écran

    /** La fenêtre de l'appli au premier plan (pas la bulle de Néo, ni le clavier). */
    private AccessibilityNodeInfo racine() {
        AccessibilityNodeInfo active = getRootInActiveWindow();
        if (active != null && !getPackageName().equals(String.valueOf(active.getPackageName()))) {
            return active;
        }
        if (Build.VERSION.SDK_INT >= 21) {
            for (AccessibilityWindowInfo fenetre : getWindows()) {
                if (fenetre.getType() == AccessibilityWindowInfo.TYPE_APPLICATION) {
                    AccessibilityNodeInfo r = fenetre.getRoot();
                    if (r != null && !getPackageName().equals(String.valueOf(r.getPackageName()))) {
                        return r;
                    }
                }
            }
        }
        return active;
    }

    /** L'écran en texte : une ligne par élément utile, numérotée. */
    String decrire() {
        elements.clear();
        AccessibilityNodeInfo r = racine();
        if (r == null) {
            return "Écran illisible pour le moment (écran verrouillé ou en transition). Réessaie dans un instant.";
        }
        StringBuilder texte = new StringBuilder();
        String paquet = String.valueOf(r.getPackageName());
        String appli = paquet;
        try {
            PackageManager pm = getPackageManager();
            appli = String.valueOf(pm.getApplicationLabel(pm.getApplicationInfo(paquet, 0))) + " (" + paquet + ")";
        } catch (PackageManager.NameNotFoundException e) {
            // nom inconnu : on garde le paquet
        }
        if (paquet.equals(getPackageName())) {
            appli += " — c'est l'appli Néo elle-même : ouvre d'abord l'appli à piloter";
        }
        texte.append("Appli à l'écran : ").append(appli).append('\n');
        parcourir(r, texte, 0);
        if (elements.isEmpty()) {
            texte.append("(aucun élément lisible)\n");
        }
        if (elements.size() >= MAX_ELEMENTS) {
            texte.append("(écran très chargé : seuls les ").append(MAX_ELEMENTS).append(" premiers éléments)\n");
        }
        return texte.toString();
    }

    private void parcourir(AccessibilityNodeInfo n, StringBuilder texte, int profondeur) {
        if (n == null || elements.size() >= MAX_ELEMENTS || profondeur > 40) return;
        if (!n.isVisibleToUser()) return;
        String libelle = libelle(n);
        boolean touchable = n.isClickable() || n.isLongClickable();
        boolean champ = n.isEditable();
        boolean liste = n.isScrollable();
        if (!TextUtils.isEmpty(libelle) || champ || liste || (touchable && n.getChildCount() == 0)) {
            elements.add(n);
            texte.append('[').append(elements.size()).append("] ");
            if (champ) texte.append("champ ");
            else if (liste) texte.append("liste défilante ");
            else if (n.isCheckable()) texte.append(n.isChecked() ? "case cochée " : "case non cochée ");
            else if (touchable || parentTouchable(n)) texte.append("bouton ");
            if (n.isPassword()) {
                texte.append("(mot de passe)");
            } else if (!TextUtils.isEmpty(libelle)) {
                texte.append("« ").append(libelle).append(" »");
            } else if (n.getViewIdResourceName() != null) {
                String id = n.getViewIdResourceName();
                texte.append("(sans texte : ").append(id.substring(id.indexOf('/') + 1)).append(')');
            }
            if (n.isSelected()) texte.append(" [sélectionné]");
            if (champ && n.isFocused()) texte.append(" [actif]");
            if (!n.isEnabled()) texte.append(" [grisé]");
            texte.append('\n');
        }
        for (int i = 0; i < n.getChildCount(); i++) {
            parcourir(n.getChild(i), texte, profondeur + 1);
        }
    }

    private static String libelle(AccessibilityNodeInfo n) {
        CharSequence t = n.getText();
        CharSequence d = n.getContentDescription();
        String texte = t == null ? "" : t.toString().trim();
        String desc = d == null ? "" : d.toString().trim();
        String tout = texte.isEmpty() ? desc : (desc.isEmpty() || desc.equals(texte) ? texte : texte + " — " + desc);
        tout = tout.replace('\n', ' ');
        return tout.length() > 90 ? tout.substring(0, 87) + "…" : tout;
    }

    private static boolean parentTouchable(AccessibilityNodeInfo n) {
        AccessibilityNodeInfo p = n.getParent();
        for (int i = 0; p != null && i < 4; i++, p = p.getParent()) {
            if (p.isClickable()) return true;
        }
        return false;
    }

    // ------------------------------------------------------------------ agir

    private AccessibilityNodeInfo element(int numero) {
        if (numero < 1 || numero > elements.size()) return null;
        AccessibilityNodeInfo n = elements.get(numero - 1);
        return n.refresh() ? n : null;       // l'écran a changé : l'élément n'existe plus
    }

    /** Renvoie un message d'erreur, ou null si c'est fait. */
    String toucher(int numero, boolean long_) {
        AccessibilityNodeInfo n = element(numero);
        if (n == null) return "Cet élément n'est plus à l'écran : relis l'écran (action « ecran »).";
        int action = long_ ? AccessibilityNodeInfo.ACTION_LONG_CLICK : AccessibilityNodeInfo.ACTION_CLICK;
        for (AccessibilityNodeInfo p = n; p != null; p = p.getParent()) {
            if ((long_ ? p.isLongClickable() : p.isClickable()) && p.performAction(action)) return null;
        }
        // Pas de bouton « officiel » : on touche l'endroit avec un geste, comme un doigt
        Rect zone = new Rect();
        n.getBoundsInScreen(zone);
        return geste(zone.centerX(), zone.centerY(), zone.centerX(), zone.centerY(), long_ ? 700 : 60)
                ? null : "Impossible de toucher cet élément.";
    }

    String ecrire(Integer numero, String texte, boolean valider) {
        AccessibilityNodeInfo champ = numero != null ? element(numero) : null;
        if (numero != null && champ == null) return "Cet élément n'est plus à l'écran : relis l'écran.";
        if (champ == null) {
            AccessibilityNodeInfo r = racine();
            champ = r == null ? null : r.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        }
        if (champ == null) return "Aucun champ de texte actif : touche d'abord le champ (ou la loupe de recherche).";
        if (!champ.isEditable()) {
            champ.performAction(AccessibilityNodeInfo.ACTION_CLICK);
            AccessibilityNodeInfo r = racine();
            AccessibilityNodeInfo actif = r == null ? null : r.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
            if (actif != null) champ = actif;
        }
        champ.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
        Bundle arguments = new Bundle();
        arguments.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, texte);
        if (!champ.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, arguments)) {
            return "Ce champ refuse le texte.";
        }
        if (valider) {
            if (Build.VERSION.SDK_INT >= 30) {
                champ.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId());
            } else {
                return "Texte écrit, mais ce téléphone ne sait pas « valider » tout seul : touche le bouton Rechercher / Envoyer.";
            }
        }
        return null;
    }

    String defiler(Integer numero, String direction) {
        AccessibilityNodeInfo liste = numero != null ? element(numero) : null;
        if (numero != null && liste == null) return "Cet élément n'est plus à l'écran : relis l'écran.";
        if (liste == null) liste = premiereListe(racine());
        boolean avant = "bas".equals(direction) || "droite".equals(direction);
        for (AccessibilityNodeInfo p = liste; p != null; p = p.getParent()) {
            if (p.isScrollable() && p.performAction(avant ? AccessibilityNodeInfo.ACTION_SCROLL_FORWARD
                                                           : AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD)) {
                return null;
            }
        }
        // Sinon : un glissement du doigt au milieu de l'écran
        int l = getResources().getDisplayMetrics().widthPixels, h = getResources().getDisplayMetrics().heightPixels;
        boolean ok;
        if ("bas".equals(direction)) ok = geste(l / 2, h * 3 / 4, l / 2, h / 4, 350);
        else if ("haut".equals(direction)) ok = geste(l / 2, h / 4, l / 2, h * 3 / 4, 350);
        else if ("droite".equals(direction)) ok = geste(l * 4 / 5, h / 2, l / 5, h / 2, 300);
        else ok = geste(l / 5, h / 2, l * 4 / 5, h / 2, 300);
        return ok ? null : "Impossible de faire défiler.";
    }

    private AccessibilityNodeInfo premiereListe(AccessibilityNodeInfo n) {
        if (n == null) return null;
        if (n.isScrollable() && n.isVisibleToUser()) return n;
        for (int i = 0; i < n.getChildCount(); i++) {
            AccessibilityNodeInfo trouve = premiereListe(n.getChild(i));
            if (trouve != null) return trouve;
        }
        return null;
    }

    String bouton(String nom) {
        int action;
        if ("retour".equals(nom)) action = GLOBAL_ACTION_BACK;
        else if ("accueil".equals(nom)) action = GLOBAL_ACTION_HOME;
        else if ("recents".equals(nom)) action = GLOBAL_ACTION_RECENTS;
        else if ("notifications".equals(nom)) action = GLOBAL_ACTION_NOTIFICATIONS;
        else if ("reglages_rapides".equals(nom)) action = GLOBAL_ACTION_QUICK_SETTINGS;
        else return "Bouton inconnu.";
        return performGlobalAction(action) ? null : "Le téléphone a refusé.";
    }

    private boolean geste(int x1, int y1, int x2, int y2, long duree) {
        if (Build.VERSION.SDK_INT < 24) return false;
        Path chemin = new Path();
        chemin.moveTo(x1, y1);
        chemin.lineTo(x2, y2);
        GestureDescription g = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(chemin, 0, duree)).build();
        return dispatchGesture(g, null, null);
    }
}
