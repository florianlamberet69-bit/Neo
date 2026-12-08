package fr.neo.assistant;

import android.app.SearchManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.media.AudioManager;
import android.media.MediaMetadata;
import android.media.session.MediaController;
import android.media.session.MediaSessionManager;
import android.media.session.PlaybackState;
import android.os.Bundle;
import android.os.SystemClock;
import android.provider.MediaStore;
import android.provider.Settings;
import android.service.notification.NotificationListenerService;
import android.view.KeyEvent;

import java.text.Normalizer;
import java.util.List;
import java.util.Locale;

/**
 * La musique et les vidéos : lecture, pause, suivant, aléatoire, ce qui joue… sur l'appli qui joue en ce moment
 * (YouTube Music, Spotify, Deezer…). Pour connaître le titre et l'aléatoire, Android exige « l'accès aux
 * notifications » (Réglages › Notifications › Accès aux notifications › Néo) ; sans lui, seules les touches
 * lecture / pause / suivant / précédent marchent (comme les boutons d'un casque).
 * Ce service ne lit ni ne garde aucune notification.
 */
public class NeoMedias extends NotificationListenerService {

    static boolean autorise(Context contexte) {
        String liste = Settings.Secure.getString(contexte.getContentResolver(), "enabled_notification_listeners");
        return liste != null && liste.contains(contexte.getPackageName() + "/");
    }

    private static MediaController lecteurActif(Context contexte) {
        if (!autorise(contexte)) return null;
        MediaSessionManager msm = (MediaSessionManager) contexte.getSystemService(Context.MEDIA_SESSION_SERVICE);
        List<MediaController> sessions;
        try {
            sessions = msm.getActiveSessions(new ComponentName(contexte, NeoMedias.class));
        } catch (SecurityException e) {
            return null;
        }
        MediaController enPause = null;
        for (MediaController c : sessions) {
            PlaybackState etat = c.getPlaybackState();
            if (etat != null && etat.getState() == PlaybackState.STATE_PLAYING) return c;
            if (enPause == null) enPause = c;
        }
        return enPause;
    }

    /** Renvoie {texte, erreur} (l'un des deux est null). */
    static String[] commande(Context contexte, String commande) {
        MediaController c = lecteurActif(contexte);
        if (c == null) {
            if ("infos".equals(commande) || "aleatoire".equals(commande) || "repeter".equals(commande)) {
                if (!autorise(contexte)) {
                    return new String[]{null, "Pour ça, Florian doit activer l'accès aux notifications pour Néo "
                            + "(Réglages › Notifications › Accès aux notifications). En attendant, utilise le pilotage de l'écran."};
                }
                return new String[]{null, "Aucune musique ni vidéo en cours sur le téléphone."};
            }
            int touche = "lecture".equals(commande) ? KeyEvent.KEYCODE_MEDIA_PLAY
                    : "pause".equals(commande) ? KeyEvent.KEYCODE_MEDIA_PAUSE
                    : "suivant".equals(commande) ? KeyEvent.KEYCODE_MEDIA_NEXT : KeyEvent.KEYCODE_MEDIA_PREVIOUS;
            AudioManager audio = (AudioManager) contexte.getSystemService(Context.AUDIO_SERVICE);
            long t = SystemClock.uptimeMillis();
            audio.dispatchMediaKeyEvent(new KeyEvent(t, t, KeyEvent.ACTION_DOWN, touche, 0));
            audio.dispatchMediaKeyEvent(new KeyEvent(t, t, KeyEvent.ACTION_UP, touche, 0));
            return new String[]{"C'est fait (" + commande + ").", null};
        }
        MediaController.TransportControls t = c.getTransportControls();
        String appli = nomAppli(contexte, c.getPackageName());
        if ("lecture".equals(commande)) t.play();
        else if ("pause".equals(commande)) t.pause();
        else if ("suivant".equals(commande)) t.skipToNext();
        else if ("precedent".equals(commande)) t.skipToPrevious();
        else if ("aleatoire".equals(commande) || "repeter".equals(commande)) {
            String voulu = "aleatoire".equals(commande) ? "shuffle|aleatoire|melange" : "repeat|repeter|boucle";
            PlaybackState etat = c.getPlaybackState();
            if (etat != null && etat.getCustomActions() != null) {
                for (PlaybackState.CustomAction a : etat.getCustomActions()) {
                    String nom = simplifier(a.getName() + " " + a.getAction());
                    if (nom.matches(".*(" + voulu + ").*")) {
                        t.sendCustomAction(a, new Bundle());
                        return new String[]{appli + " : « " + a.getName() + " » activé.", null};
                    }
                }
            }
            return new String[]{null, appli + " ne permet pas ça à distance : passe par le pilotage de l'écran "
                    + "(ouvre le lecteur, puis touche le bouton aléatoire / répéter)."};
        } else if (!"infos".equals(commande)) {
            return new String[]{null, "Commande inconnue."};
        }
        if ("infos".equals(commande)) {
            return new String[]{decrire(c, appli), null};
        }
        return new String[]{appli + " : c'est fait (" + commande + ").", null};
    }

    private static String decrire(MediaController c, String appli) {
        StringBuilder texte = new StringBuilder(appli).append(" : ");
        PlaybackState etat = c.getPlaybackState();
        texte.append(etat != null && etat.getState() == PlaybackState.STATE_PLAYING ? "en lecture" : "en pause");
        MediaMetadata m = c.getMetadata();
        if (m != null) {
            String titre = m.getString(MediaMetadata.METADATA_KEY_TITLE);
            String artiste = m.getString(MediaMetadata.METADATA_KEY_ARTIST);
            String album = m.getString(MediaMetadata.METADATA_KEY_ALBUM);
            if (titre != null) texte.append(", « ").append(titre).append(" »");
            if (artiste != null) texte.append(" de ").append(artiste);
            if (album != null) texte.append(" (album ").append(album).append(")");
        }
        return texte.append('.').toString();
    }

    /** Cherche et joue directement dans une appli de musique (comme « Ok Google, mets … sur YouTube Music »). */
    static String[] jouer(Context contexte, String recherche, String nomAppli) {
        String paquet = trouverAppli(contexte, nomAppli);
        Intent intention = new Intent(MediaStore.INTENT_ACTION_MEDIA_PLAY_FROM_SEARCH);
        intention.putExtra(SearchManager.QUERY, recherche);
        intention.putExtra(MediaStore.EXTRA_MEDIA_FOCUS, "vnd.android.cursor.item/*");
        intention.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        if (paquet != null) intention.setPackage(paquet);
        if (contexte.getPackageManager().queryIntentActivities(intention, 0).isEmpty()) {
            return new String[]{null, (paquet == null ? "Appli « " + nomAppli + " » introuvable" : nomAppli
                    + " ne sait pas jouer une recherche directement") + " : ouvre-la et utilise le pilotage de l'écran."};
        }
        contexte.startActivity(intention);
        return new String[]{"Recherche « " + recherche + " » lancée dans " + (paquet == null ? "l'appli de musique"
                : nomAppli(contexte, paquet)) + ". (Vérifie avec media infos dans quelques secondes si besoin.)", null};
    }

    private static String trouverAppli(Context contexte, String nom) {
        String voulu = simplifier(nom);
        if (voulu.isEmpty() || voulu.equals("youtubemusic") || voulu.equals("ytmusic")) {
            return "com.google.android.apps.youtube.music";
        }
        PackageManager pm = contexte.getPackageManager();
        Intent lanceur = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        for (ResolveInfo info : pm.queryIntentActivities(lanceur, 0)) {
            if (simplifier(String.valueOf(info.loadLabel(pm))).contains(voulu)) return info.activityInfo.packageName;
        }
        return null;
    }

    private static String nomAppli(Context contexte, String paquet) {
        try {
            PackageManager pm = contexte.getPackageManager();
            return String.valueOf(pm.getApplicationLabel(pm.getApplicationInfo(paquet, 0)));
        } catch (PackageManager.NameNotFoundException e) {
            return paquet;
        }
    }

    private static String simplifier(String texte) {
        String sans = Normalizer.normalize(texte == null ? "" : texte, Normalizer.Form.NFD).replaceAll("\\p{M}", "");
        return sans.toLowerCase(Locale.ROOT).replaceAll("[^a-z0-9]", "");
    }
}
