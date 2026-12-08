package fr.neo.assistant;

import android.Manifest;
import android.content.ActivityNotFoundException;
import android.content.ContentResolver;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.provider.ContactsContract;
import android.telephony.SmsManager;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/**
 * Ce que Néo peut faire sur le téléphone. Les demandes arrivent de la page (window.NeoAndroid.agir) ;
 * le résultat repart par window.neoTelephoneFini(id, {texte} ou {erreur}).
 * La confirmation de Florian (SMS, appel) est déjà vérifiée par le serveur avant d'arriver ici.
 */
final class Telephone {
    private final MainActivity activite;

    Telephone(MainActivity activite) {
        this.activite = activite;
    }

    void agir(final String id, String json) {
        final JSONObject d;
        try {
            d = new JSONObject(json);
        } catch (JSONException e) {
            finir(id, null, "Demande illisible.");
            return;
        }
        final String action = d.optString("action");
        String permission = null;
        if ("contact".equals(action)) permission = Manifest.permission.READ_CONTACTS;
        if ("sms".equals(action)) permission = Manifest.permission.SEND_SMS;
        if ("appeler".equals(action)) permission = Manifest.permission.CALL_PHONE;
        if (permission != null && activite.checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
            if (!MainActivity.visible) {
                finir(id, null, "L'appli Néo n'a pas encore l'autorisation (" + nomPermission(permission)
                        + ") : demande à Florian d'ouvrir Néo pour l'accepter, ou de l'activer dans les réglages Android.");
                return;
            }
            activite.demanderPuis(permission, new Runnable() {
                @Override
                public void run() {
                    faire(id, action, d);
                }
            });
            return;
        }
        faire(id, action, d);
    }

    private static String nomPermission(String p) {
        if (Manifest.permission.READ_CONTACTS.equals(p)) return "contacts";
        if (Manifest.permission.SEND_SMS.equals(p)) return "SMS";
        return "appels";
    }

    private static final java.util.Set<String> ECRAN = new java.util.HashSet<String>(java.util.Arrays.asList(
            "ecran", "toucher", "appui_long", "ecrire", "defiler", "bouton"));

    /** Piloter l'écran : fait l'action, attend que l'écran bouge, puis renvoie le nouvel écran. */
    private void piloter(final String id, final String action, final JSONObject d) {
        final NeoAccessibilite pilote = NeoAccessibilite.instance;
        if (pilote == null) {
            finir(id, null, "Le pilotage de l'écran n'est pas activé. Florian doit aller dans Réglages Android › "
                    + "Accessibilité › Néo (applis téléchargées) et l'activer. Si c'est grisé : Réglages › Applis › Néo › "
                    + "menu ⋮ › « Autoriser les paramètres restreints », puis réessayer.");
            return;
        }
        new Thread(new Runnable() {
            @Override
            public void run() {
                String erreur = null;
                Integer element = d.has("element") && !d.isNull("element") ? Integer.valueOf(d.optInt("element")) : null;
                try {
                    if ("toucher".equals(action) || "appui_long".equals(action)) {
                        erreur = pilote.toucher(element == null ? 0 : element, "appui_long".equals(action));
                    } else if ("ecrire".equals(action)) {
                        erreur = pilote.ecrire(element, d.optString("texte"), d.optBoolean("valider"));
                    } else if ("defiler".equals(action)) {
                        erreur = pilote.defiler(element, d.optString("direction", "bas"));
                    } else if ("bouton".equals(action)) {
                        erreur = pilote.bouton(d.optString("bouton"));
                    }
                    if (erreur != null) {
                        finir(id, null, erreur);
                        return;
                    }
                    if (!"ecran".equals(action)) {
                        Thread.sleep("bouton".equals(action) ? 1200 : 900);   // le temps que l'appli réagisse
                    }
                    String ecran = pilote.decrire();
                    finir(id, ("ecran".equals(action) ? "" : "Fait. Nouvel écran :\n") + ecran, null);
                } catch (InterruptedException e) {
                    finir(id, null, "Interrompu.");
                } catch (RuntimeException e) {
                    finir(id, null, "Échec du pilotage : " + e.getMessage());
                }
            }
        }, "neo-pilote").start();
    }

    private void faire(String id, String action, JSONObject d) {
        if (ECRAN.contains(action)) {
            piloter(id, action, d);
            return;
        }
        try {
            if ("media".equals(action)) {
                String[] r = NeoMedias.commande(activite, d.optString("commande"));
                finir(id, r[0], r[1]);
            } else if ("musique".equals(action)) {
                String[] r = NeoMedias.jouer(activite, d.optString("recherche"), d.optString("appli"));
                finir(id, r[0], r[1]);
            } else if ("contact".equals(action)) {
                if (!autorise(Manifest.permission.READ_CONTACTS)) {
                    finir(id, null, "Florian a refusé l'accès aux contacts.");
                    return;
                }
                finir(id, chercherContacts(d.optString("qui"), "mail".equals(d.optString("genre"))), null);
            } else if ("sms".equals(action)) {
                if (!autorise(Manifest.permission.SEND_SMS)) {
                    finir(id, null, "Florian a refusé l'envoi de SMS par Néo.");
                    return;
                }
                envoyerSms(d.optString("numero"), d.optString("texte"));
                finir(id, "SMS envoyé à " + d.optString("qui", d.optString("numero")) + ".", null);
            } else if ("appeler".equals(action)) {
                String numero = d.optString("numero");
                if (autorise(Manifest.permission.CALL_PHONE)) {
                    lancer(new Intent(Intent.ACTION_CALL, Uri.fromParts("tel", numero, null)));
                    finir(id, "Appel en cours vers " + d.optString("qui", numero) + ".", null);
                } else {
                    lancer(new Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", numero, null)));
                    finir(id, "Le numéro est composé : Florian doit appuyer sur « Appeler » (pas d'autorisation d'appel direct).", null);
                }
            } else if ("mail".equals(action)) {
                JSONArray liste = d.optJSONArray("adresses");
                String[] adresses = new String[liste == null ? 0 : liste.length()];
                for (int i = 0; i < adresses.length; i++) adresses[i] = liste.optString(i);
                Intent mail = new Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:"));
                mail.putExtra(Intent.EXTRA_EMAIL, adresses);
                mail.putExtra(Intent.EXTRA_SUBJECT, d.optString("sujet"));
                mail.putExtra(Intent.EXTRA_TEXT, d.optString("texte"));
                lancer(mail);
                finir(id, "Le mail est prêt dans l'appli de mail.", null);
            } else if ("ouvrir".equals(action)) {
                ouvrirAppli(id, d.optString("appli"));
            } else if ("applis".equals(action)) {
                StringBuilder texte = new StringBuilder("Applis installées : ");
                boolean premier = true;
                for (String nom : applis().keySet()) {
                    texte.append(premier ? "" : ", ").append(nom);
                    premier = false;
                }
                finir(id, texte.toString(), null);
            } else if ("lien".equals(action)) {
                Uri lien = Uri.parse(d.optString("lien"));
                String schema = lien.getScheme() == null ? "" : lien.getScheme().toLowerCase(Locale.ROOT);
                if (schema.isEmpty() || schema.equals("intent") || schema.equals("file") || schema.equals("content")
                        || schema.equals("javascript") || schema.equals("tel")) {
                    finir(id, null, "Ce genre de lien n'est pas autorisé (pour appeler : action « appeler »).");
                    return;
                }
                lancer(new Intent(Intent.ACTION_VIEW, lien));
                finir(id, "Lien ouvert.", null);
            } else {
                finir(id, null, "Action inconnue : " + action);
            }
        } catch (ActivityNotFoundException e) {
            finir(id, null, "Aucune appli du téléphone ne sait faire ça.");
        } catch (RuntimeException e) {
            finir(id, null, "Échec sur le téléphone : " + e.getMessage());
        }
    }

    private boolean autorise(String permission) {
        return activite.checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    private void lancer(Intent intention) {
        intention.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        activite.startActivity(intention);
    }

    private void envoyerSms(String numero, String texte) {
        SmsManager sms = Build.VERSION.SDK_INT >= 31 ? activite.getSystemService(SmsManager.class) : SmsManager.getDefault();
        ArrayList<String> morceaux = sms.divideMessage(texte);
        if (morceaux.size() > 1) {
            sms.sendMultipartTextMessage(numero, null, morceaux, null, null);
        } else {
            sms.sendTextMessage(numero, null, texte, null, null);
        }
    }

    /** Les contacts dont le nom ressemble : une ligne « Nom<TAB>numéro (ou adresse) » chacun. */
    private String chercherContacts(String nom, boolean mail) {
        ContentResolver contenu = activite.getContentResolver();
        Uri source = mail ? ContactsContract.CommonDataKinds.Email.CONTENT_FILTER_URI
                          : ContactsContract.CommonDataKinds.Phone.CONTENT_FILTER_URI;
        String colonne = mail ? ContactsContract.CommonDataKinds.Email.ADDRESS
                              : ContactsContract.CommonDataKinds.Phone.NUMBER;
        LinkedHashMap<String, String> trouves = new LinkedHashMap<String, String>();
        Cursor c = contenu.query(Uri.withAppendedPath(source, Uri.encode(nom)),
                new String[]{ContactsContract.Contacts.DISPLAY_NAME, colonne}, null, null, null);
        if (c != null) {
            try {
                while (c.moveToNext() && trouves.size() < 15) {
                    String valeur = c.getString(1);
                    if (valeur == null) continue;
                    String cle = mail ? valeur.toLowerCase(Locale.ROOT) : valeur.replaceAll("[^\\d+]", "");
                    if (!trouves.containsKey(cle)) trouves.put(cle, c.getString(0) + "\t" + valeur);
                }
            } finally {
                c.close();
            }
        }
        // Un nom identique au mot près passe devant (« Maman » plutôt que « Mamie et maman »)
        List<String> exacts = new ArrayList<String>();
        for (String ligne : trouves.values()) {
            if (simplifier(ligne.split("\t")[0]).equals(simplifier(nom))) exacts.add(ligne);
        }
        List<String> lignes = exacts.size() == 1 ? exacts : new ArrayList<String>(trouves.values());
        StringBuilder texte = new StringBuilder();
        for (String ligne : lignes) texte.append(ligne).append('\n');
        return texte.toString();
    }

    /** Nom affiché → paquet, pour toutes les applis qu'on peut lancer. */
    private Map<String, String> applis() {
        PackageManager pm = activite.getPackageManager();
        Intent lanceur = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        Map<String, String> applis = new java.util.TreeMap<String, String>(String.CASE_INSENSITIVE_ORDER);
        for (ResolveInfo info : pm.queryIntentActivities(lanceur, 0)) {
            String nom = String.valueOf(info.loadLabel(pm));
            if (!info.activityInfo.packageName.equals(activite.getPackageName())) {
                applis.put(nom, info.activityInfo.packageName);
            }
        }
        return applis;
    }

    private void ouvrirAppli(String id, String demande) {
        String voulu = simplifier(demande);
        Map<String, String> applis = applis();
        String meilleur = null;
        int score = 0;
        List<String> proches = new ArrayList<String>();
        for (Map.Entry<String, String> appli : applis.entrySet()) {
            String nom = simplifier(appli.getKey());
            int s = nom.equals(voulu) ? 3 : nom.startsWith(voulu) ? 2 : (nom.contains(voulu) || voulu.contains(nom)) && nom.length() > 2 ? 1 : 0;
            if (s > 0) proches.add(appli.getKey());
            if (s > score) {
                score = s;
                meilleur = appli.getKey();
            }
        }
        if (meilleur == null) {
            finir(id, null, "Aucune appli « " + demande + " » sur le téléphone. Utilise l'action « applis » pour voir la liste.");
            return;
        }
        int egaux = 0;
        for (String nom : proches) {
            String n = simplifier(nom);
            int s = n.equals(voulu) ? 3 : n.startsWith(voulu) ? 2 : 1;
            if (s == score) egaux++;
        }
        if (egaux > 1) {
            finir(id, null, "Plusieurs applis possibles : " + proches + ". Demande à Florian laquelle.");
            return;
        }
        Intent lancement = activite.getPackageManager().getLaunchIntentForPackage(applis.get(meilleur));
        if (lancement == null) {
            finir(id, null, "Impossible d'ouvrir " + meilleur + ".");
            return;
        }
        lancer(lancement);
        finir(id, meilleur + " est ouvert.", null);
    }

    private static String simplifier(String texte) {
        String sans = Normalizer.normalize(texte == null ? "" : texte, Normalizer.Form.NFD).replaceAll("\\p{M}", "");
        return sans.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]", "");
    }

    private void finir(String id, String texte, String erreur) {
        JSONObject r = new JSONObject();
        try {
            if (texte != null) r.put("texte", texte);
            if (erreur != null) r.put("erreur", erreur);
        } catch (JSONException e) {
            // impossible avec des chaînes
        }
        activite.js("window.neoTelephoneFini && window.neoTelephoneFini(" + JSONObject.quote(id) + "," + r + ")");
    }
}
