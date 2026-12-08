package fr.neo.assistant;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.util.ArrayList;
import java.util.Arrays;

/**
 * L'appli Néo : affiche le Néo en ligne en plein écran.
 * - Le micro est autorisé une fois (permission Android), puis donné à la page de Néo seulement.
 * - Le son de la voix de Néo part sans qu'il faille toucher l'écran.
 * - Les liens vers d'autres sites s'ouvrent dans le navigateur ; seul Néo s'affiche ici.
 * - Pas de réseau ou Tailscale coupé : une page d'explication avec « Réessayer ».
 * - En quittant l'appli : la bulle Néo par-dessus les autres applis (NeoService), et le micro natif.
 * - Néo peut envoyer des SMS, appeler, préparer des mails, ouvrir les applis (Telephone).
 */
public class MainActivity extends Activity {
    static final String HOTE = BuildConfigNeo.HOTE;
    static final String ADRESSE = "https://" + HOTE + "/";
    static final String HORS_LIGNE = "file:///android_asset/hors-ligne.html";
    static final int DEMANDE_MICRO = 1;
    static final int DEMANDE_FICHIER = 2;
    static final int DEMANDE_ACTION = 3;
    static final int DEMANDE_ACCUEIL = 4;
    static final String EXTRA_PARLER = "parler";

    static MainActivity instance;
    static volatile boolean visible;
    private boolean parlerDesQuePret;
    private Runnable apresPermission;
    private Telephone telephone;

    private WebView vue;
    private PermissionRequest microEnAttente;
    private ValueCallback<Uri[]> fichiersEnAttente;

    @Override
    protected void onCreate(Bundle etat) {
        super.onCreate(etat);
        instance = this;
        telephone = new Telephone(this);
        parlerDesQuePret = getIntent().getBooleanExtra(EXTRA_PARLER, false);
        NeoService.page = null;
        NeoService.commander(this, NeoService.PREMIER_PLAN);
        vue = new WebView(this);
        vue.setBackgroundColor(0xFF010409);
        setContentView(vue);

        WebSettings reglages = vue.getSettings();
        reglages.setJavaScriptEnabled(true);
        reglages.setDomStorageEnabled(true);
        reglages.setMediaPlaybackRequiresUserGesture(false);      // la voix de Néo part toute seule
        reglages.setAllowFileAccess(false);
        reglages.setUserAgentString(reglages.getUserAgentString() + " NeoAndroid/" + BuildConfigNeo.VERSION);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(vue, false);
        vue.addJavascriptInterface(new Pont(), "NeoAndroid");

        vue.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest demande) {
                Uri adresse = demande.getUrl();
                if (HOTE.equals(adresse.getHost()) || adresse.toString().startsWith("file:///android_asset/")) {
                    return false;
                }
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, adresse));   // autre site : le navigateur
                } catch (ActivityNotFoundException e) {
                    // rien pour l'ouvrir : on ignore
                }
                return true;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest demande, WebResourceError erreur) {
                if (demande.isForMainFrame()) {
                    v.loadUrl(HORS_LIGNE);
                }
            }

            @Override
            public void onPageFinished(WebView v, String adresse) {
                CookieManager.getInstance().flush();          // la connexion est gardée même si l'appli est fermée
            }
        });

        vue.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(final PermissionRequest demande) {
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        boolean micro = Arrays.asList(demande.getResources()).contains(PermissionRequest.RESOURCE_AUDIO_CAPTURE);
                        if (!micro || !HOTE.equals(demande.getOrigin().getHost())) {
                            demande.deny();
                            return;
                        }
                        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                            demande.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                        } else {
                            microEnAttente = demande;
                            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, DEMANDE_MICRO);
                        }
                    }
                });
            }

            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> rappel, FileChooserParams parametres) {
                if (fichiersEnAttente != null) {
                    fichiersEnAttente.onReceiveValue(null);
                }
                fichiersEnAttente = rappel;
                try {
                    startActivityForResult(parametres.createIntent(), DEMANDE_FICHIER);
                } catch (ActivityNotFoundException e) {
                    fichiersEnAttente = null;
                    return false;
                }
                return true;
            }
        });

        if (etat != null) {
            vue.restoreState(etat);
        } else {
            vue.loadUrl(ADRESSE);
        }
        accueil();
    }

    /** Première ouverture : les autorisations utiles, expliquées une fois. */
    private void accueil() {
        final SharedPreferences reglages = getSharedPreferences("neo", MODE_PRIVATE);
        if (reglages.getBoolean("accueil_fait", false) || Build.VERSION.SDK_INT < 23) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("Néo sur ton téléphone")
                .setMessage("Pour que Néo t'aide vraiment, Android va te demander :\n\n"
                        + "• le micro (pour lui parler, même depuis une autre appli)\n"
                        + "• les contacts, les SMS et les appels (il ne s'en sert que si tu le lui demandes, "
                        + "et te relit toujours le message avant d'envoyer)\n"
                        + "• « Afficher par-dessus les autres applis » : la bulle Néo pour revenir ou lui parler "
                        + "(appui long) sans ouvrir l'appli.\n\n"
                        + "Ensuite, pour qu'il pilote tes applis et ta musique, l'appli te guidera vers deux réglages.")
                .setCancelable(false)
                .setPositiveButton("Continuer", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface d, int i) {
                        reglages.edit().putBoolean("accueil_fait", true).apply();
                        ArrayList<String> demandes = new ArrayList<String>(Arrays.asList(
                                Manifest.permission.RECORD_AUDIO, Manifest.permission.READ_CONTACTS,
                                Manifest.permission.SEND_SMS, Manifest.permission.CALL_PHONE));
                        if (Build.VERSION.SDK_INT >= 33) {
                            demandes.add(Manifest.permission.POST_NOTIFICATIONS);
                        }
                        requestPermissions(demandes.toArray(new String[0]), DEMANDE_ACCUEIL);
                    }
                })
                .show();
    }

    private AlertDialog dialoguePilotage;

    /** Le pilotage des applis et l'accès à la musique : Android oblige à les activer à la main, on guide. */
    private void verifierPilotage() {
        final SharedPreferences reglages = getSharedPreferences("neo", MODE_PRIVATE);
        if (!reglages.getBoolean("accueil_fait", false) || (dialoguePilotage != null && dialoguePilotage.isShowing())) {
            return;
        }
        if (!NeoService.bulleAutorisee(this) && !reglages.getBoolean("bulle_plus_tard", false)) {
            dialoguePilotage = new AlertDialog.Builder(this)
                    .setTitle("La bulle Néo")
                    .setMessage("Pour voir la bulle quand tu quittes Néo (toucher = revenir, appui long = lui parler), "
                            + "active « Néo » dans « Afficher par-dessus les autres applis ».")
                    .setPositiveButton("Activer", new DialogInterface.OnClickListener() {
                        @Override
                        public void onClick(DialogInterface d, int i) {
                            demanderBulle();
                        }
                    })
                    .setNegativeButton("Plus tard", new DialogInterface.OnClickListener() {
                        @Override
                        public void onClick(DialogInterface d, int i) {
                            reglages.edit().putBoolean("bulle_plus_tard", true).apply();
                        }
                    })
                    .show();
            return;
        }
        final boolean pilote = NeoAccessibilite.active(this);
        final boolean medias = NeoMedias.autorise(this);
        if ((pilote || reglages.getBoolean("pilotage_plus_tard", false))
                && (medias || reglages.getBoolean("medias_plus_tard", false))) {
            return;
        }
        final String cle = pilote ? "medias_plus_tard" : "pilotage_plus_tard";
        String message = pilote
                ? "Pour que Néo sache ce qui joue et mette l'aléatoire directement : active « Néo » dans "
                  + "Accès aux notifications (il ne lit pas tes notifications)."
                : "Pour que Néo pilote tes applis (YouTube Music, réglages, n'importe quelle appli) : "
                  + "Accessibilité › Applis téléchargées › « Néo — piloter le téléphone » › Activer.";
        message += "\n\nSi l'option est grisée (« paramètre restreint ») : Réglages › Applis › Néo › menu ⋮ en haut "
                + "à droite › « Autoriser les paramètres restreints », puis recommence.";
        dialoguePilotage = new AlertDialog.Builder(this)
                .setTitle(pilote ? "Néo et ta musique" : "Laisser Néo piloter le téléphone")
                .setMessage(message)
                .setPositiveButton("Activer", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface d, int i) {
                        try {
                            startActivity(new Intent(pilote ? "android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS"
                                                            : Settings.ACTION_ACCESSIBILITY_SETTINGS));
                        } catch (ActivityNotFoundException e) {
                            startActivity(new Intent(Settings.ACTION_SETTINGS));
                        }
                    }
                })
                .setNegativeButton("Plus tard", new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface d, int i) {
                        reglages.edit().putBoolean(cle, true).apply();
                    }
                })
                .show();
    }

    private void demanderBulle() {
        if (NeoService.bulleAutorisee(this)) {
            return;
        }
        try {
            startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName())));
        } catch (ActivityNotFoundException e) {
            // réglage introuvable sur ce téléphone
        }
    }

    /** Exécute du JavaScript dans la page de Néo. */
    void js(final String code) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (vue != null) {
                    vue.evaluateJavascript(code, null);
                }
            }
        });
    }

    /** Demande une autorisation Android, puis lance « ensuite » (qui revérifie si elle a été accordée). */
    void demanderPuis(final String permission, final Runnable ensuite) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                apresPermission = ensuite;
                requestPermissions(new String[]{permission}, DEMANDE_ACTION);
            }
        });
    }

    private void micro(final boolean allumer) {
        if (allumer && checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            demanderPuis(Manifest.permission.RECORD_AUDIO, new Runnable() {
                @Override
                public void run() {
                    if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                        micro(true);
                    } else {
                        js("window.neoMicroAndroid && window.neoMicroAndroid(false, 'Micro refusé : autorise-le pour Néo dans les réglages Android.')");
                    }
                }
            });
            return;
        }
        if (NeoService.instance != null) {
            NeoService.instance.basculerMicro(allumer);
        } else {
            NeoService.commander(this, NeoService.PREMIER_PLAN);
            vue.postDelayed(new Runnable() {
                @Override
                public void run() {
                    if (NeoService.instance != null) {
                        NeoService.instance.basculerMicro(allumer);
                    }
                }
            }, 400);
        }
    }

    @Override
    protected void onNewIntent(Intent intention) {
        super.onNewIntent(intention);
        if (intention.getBooleanExtra(EXTRA_PARLER, false)) {
            if (NeoService.page != null) {
                micro(true);
            } else {
                parlerDesQuePret = true;
            }
        }
    }

    /** Ce que la page de Néo peut demander à l'appli (window.NeoAndroid dans app.js). */
    class Pont {
        @JavascriptInterface
        public void ecranAllume(final boolean oui) {      // micro ouvert : l'écran ne se met pas en veille
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    if (oui) {
                        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    } else {
                        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    }
                }
            });
        }

        @JavascriptInterface
        public void reessayer() {                         // depuis la page hors ligne
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    vue.loadUrl(ADRESSE);
                }
            });
        }

        @JavascriptInterface
        public void pageNeo(final String page) {          // la page est prête : l'appli connaît son identifiant
            NeoService.page = page;
            if (parlerDesQuePret) {
                parlerDesQuePret = false;
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        MainActivity.this.micro(true);
                    }
                });
            }
        }

        @JavascriptInterface
        public void micro(final boolean allumer) {        // le bouton micro de la page
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    MainActivity.this.micro(allumer);
                }
            });
        }

        @JavascriptInterface
        public void activite() {                          // Néo entend / répond : le micro reste allumé
            if (NeoService.instance != null) {
                NeoService.instance.activite();
            }
        }

        @JavascriptInterface
        public void agir(final String id, final String json) {   // SMS, appel, mail, appli… (outil « telephone »)
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    telephone.agir(id, json);
                }
            });
        }

        @JavascriptInterface
        public String version() {
            return BuildConfigNeo.VERSION;
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] resultats) {
        if (code == DEMANDE_ACTION && apresPermission != null) {
            Runnable ensuite = apresPermission;
            apresPermission = null;
            NeoService.commander(this, NeoService.PREMIER_PLAN);   // le micro autorisé : le service le sait
            ensuite.run();
            return;
        }
        if (code == DEMANDE_ACCUEIL) {
            NeoService.commander(this, NeoService.PREMIER_PLAN);
            if (NeoService.bulleAutorisee(this)) {
                verifierPilotage();
            } else {
                demanderBulle();          // au retour des réglages, onResume proposera le pilotage
            }
            return;
        }
        if (code == DEMANDE_MICRO && microEnAttente != null) {
            if (resultats.length > 0 && resultats[0] == PackageManager.PERMISSION_GRANTED) {
                microEnAttente.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
            } else {
                microEnAttente.deny();
            }
            microEnAttente = null;
        }
    }

    @Override
    protected void onActivityResult(int code, int resultat, Intent donnees) {
        if (code == DEMANDE_FICHIER && fichiersEnAttente != null) {
            fichiersEnAttente.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(resultat, donnees));
            fichiersEnAttente = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (vue.canGoBack()) {
            vue.goBack();
        } else {
            moveTaskToBack(true);       // « retour » ne ferme pas Néo : il passe en arrière-plan
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle etat) {
        super.onSaveInstanceState(etat);
        vue.saveState(etat);
    }

    // La page n'est PAS mise en pause quand on quitte l'appli : elle continue de recevoir les annonces
    // et de jouer la voix de Néo pendant qu'on est dans une autre appli (micro par la bulle ou la touche).
    @Override
    protected void onStart() {
        super.onStart();
        visible = true;
        NeoService.bulle(this, false);
    }

    @Override
    protected void onResume() {
        super.onResume();
        NeoService.commander(this, NeoService.PREMIER_PLAN);   // autorisations peut-être changées dans les réglages
        verifierPilotage();
    }

    @Override
    protected void onStop() {
        visible = false;
        if (!isFinishing() && !isChangingConfigurations()) {
            NeoService.bulle(this, true);
        }
        super.onStop();
    }

    @Override
    protected void onDestroy() {
        if (instance == this) {
            instance = null;
            NeoService.page = null;
            if (NeoService.instance != null) {
                NeoService.instance.arreterTout();
                NeoService.instance.stopSelf();
            }
        }
        vue.destroy();
        super.onDestroy();
    }
}
