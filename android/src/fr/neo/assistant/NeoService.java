package fr.neo.assistant;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Shader;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.media.audiofx.AcousticEchoCanceler;
import android.media.audiofx.NoiseSuppressor;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Base64;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.widget.Toast;

import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

/**
 * Le service de Néo, qui tourne tant que l'appli est ouverte (même en arrière-plan) :
 * - la BULLE par-dessus les autres applis : toucher = revenir dans Néo, appui long = parler à Néo,
 *   glisser = la déplacer, la lâcher tout en bas = la cacher ;
 * - le MICRO natif : le son part directement au serveur (µ-law 16 kHz, comme la page), même depuis
 *   une autre appli, et même écran verrouillé ; la voix de Néo est jouée par la page de l'appli.
 */
public class NeoService extends Service {
    static final String PREMIER_PLAN = "premier_plan";
    static final String PARLER = "parler";            // allumer / éteindre le micro (bulle, notification, touche)
    static final String MONTRER_BULLE = "montrer_bulle";
    static final String CACHER_BULLE = "cacher_bulle";
    static final String ARRETER_MICRO = "arreter_micro";
    static final int TAUX = 16000;
    static final long SANS_PAROLE_MAX = 90000;        // ms sans rien entendre : le micro se coupe tout seul

    static NeoService instance;
    static volatile String page;                      // l'identifiant de la page de Néo (window.NEO_PAGE)

    private WindowManager fenetres;
    private Bulle bulle;
    private WindowManager.LayoutParams placement;
    private final Handler principal = new Handler(Looper.getMainLooper());

    private volatile boolean ecoute;
    private volatile long derniereActivite;
    private Thread capteur, expediteur;
    private final LinkedBlockingQueue<byte[]> aEnvoyer = new LinkedBlockingQueue<byte[]>();

    /** Montrer / cacher la bulle. Appel direct (même processus) : un démarrage de service serait refusé
     *  par Android 12+ au moment où l'appli passe en arrière-plan. */
    static void bulle(Context contexte, boolean montrer) {
        if (instance != null) {
            if (montrer) instance.montrerBulle(); else instance.cacherBulle();
        } else if (montrer) {
            commander(contexte, MONTRER_BULLE);
        }
    }

    static void commander(Context contexte, String action) {
        Intent intention = new Intent(contexte, NeoService.class).setAction(action);
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                contexte.startForegroundService(intention);
            } else {
                contexte.startService(intention);
            }
        } catch (RuntimeException e) {
            // démarrage refusé par Android (arrière-plan) : rien à faire
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        instance = this;
        fenetres = (WindowManager) getSystemService(WINDOW_SERVICE);
    }

    @Override
    public int onStartCommand(Intent intention, int drapeaux, int id) {
        passerAuPremierPlan();
        String action = intention != null ? intention.getAction() : null;
        if (PARLER.equals(action)) {
            basculerMicro(!ecoute);
        } else if (ARRETER_MICRO.equals(action)) {
            basculerMicro(false);
        } else if (MONTRER_BULLE.equals(action)) {
            montrerBulle();
        } else if (CACHER_BULLE.equals(action)) {
            cacherBulle();
        }
        return START_NOT_STICKY;
    }

    /** La notification permanente (obligatoire pour rester actif) ; elle a un bouton « Parler ». */
    private void passerAuPremierPlan() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        Notification.Builder n;
        if (Build.VERSION.SDK_INT >= 26) {
            nm.createNotificationChannel(new NotificationChannel("neo", "Néo prêt", NotificationManager.IMPORTANCE_MIN));
            n = new Notification.Builder(this, "neo");
        } else {
            n = new Notification.Builder(this).setPriority(Notification.PRIORITY_MIN);
        }
        int immuable = Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0;
        PendingIntent ouvrir = PendingIntent.getActivity(this, 0,
                new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), immuable);
        PendingIntent parler = PendingIntent.getService(this, 1,
                new Intent(this, NeoService.class).setAction(PARLER), immuable);
        n.setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(ecoute ? "Néo t'écoute…" : "Néo est prêt")
                .setContentText(ecoute ? "Parle, ou touche « Parler » pour couper le micro" : "Appui long sur la bulle pour lui parler")
                .setContentIntent(ouvrir)
                .setOngoing(true)
                .addAction(new Notification.Action.Builder(null, ecoute ? "Couper le micro" : "Parler", parler).build());
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                int type = ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE;
                if (micAutorise()) {
                    type |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
                }
                startForeground(1, n.build(), type);
            } else {
                startForeground(1, n.build());
            }
        } catch (RuntimeException e) {
            // Android refuse (lancé depuis l'arrière-plan) : on réessaiera au prochain passage dans l'appli
        }
    }

    private boolean micAutorise() {
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    static boolean bulleAutorisee(Context contexte) {
        return Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(contexte);
    }

    // ------------------------------------------------------------------ la bulle

    void montrerBulle() {
        SharedPreferences reglages = getSharedPreferences("neo", MODE_PRIVATE);
        if (bulle != null || !bulleAutorisee(this)) {
            return;
        }
        int taille = (int) (58 * getResources().getDisplayMetrics().density);
        placement = new WindowManager.LayoutParams(taille, taille,
                Build.VERSION.SDK_INT >= 26 ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                                            : WindowManager.LayoutParams.TYPE_PHONE,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
                PixelFormat.TRANSLUCENT);
        placement.gravity = Gravity.TOP | Gravity.LEFT;
        placement.x = reglages.getInt("bulle_x", 0);
        placement.y = reglages.getInt("bulle_y", getResources().getDisplayMetrics().heightPixels / 3);
        bulle = new Bulle(this);
        try {
            fenetres.addView(bulle, placement);
        } catch (RuntimeException e) {
            bulle = null;
        }
    }

    void cacherBulle() {
        if (bulle != null) {
            try {
                fenetres.removeView(bulle);
            } catch (RuntimeException e) {
                // déjà retirée
            }
            bulle = null;
        }
    }

    private void revenirDansNeo() {
        startActivity(new Intent(this, MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT));
    }

    /** La bulle : l'icône de Néo dans un rond, avec un anneau cyan (prêt) ou rouge qui pulse (il écoute). */
    private class Bulle extends View {
        private final Paint fond = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint image = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint anneau = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Bitmap icone;
        private float departX, departY;
        private int placeX, placeY;
        private boolean deplace, appuiLong;
        private final int seuil;
        private final Runnable surAppuiLong = new Runnable() {
            @Override
            public void run() {
                appuiLong = true;
                performHapticFeedback(HapticFeedbackConstants.LONG_PRESS);
                if (page == null) {
                    revenirDansNeo();          // la page de Néo n'est pas encore prête : on l'ouvre
                } else {
                    basculerMicro(!ecoute);
                }
            }
        };
        private final Runnable pulsation = new Runnable() {
            @Override
            public void run() {
                invalidate();
                if (ecoute) {
                    postDelayed(this, 40);
                }
            }
        };

        Bulle(Context contexte) {
            super(contexte);
            icone = BitmapFactory.decodeResource(getResources(), R.mipmap.ic_launcher);
            fond.setColor(0xF0010409);
            anneau.setStyle(Paint.Style.STROKE);
            seuil = ViewConfiguration.get(contexte).getScaledTouchSlop();
        }

        void miseAJour() {
            removeCallbacks(pulsation);
            post(pulsation);
        }

        @Override
        protected void onDraw(Canvas toile) {
            float c = getWidth() / 2f, r = c - 4 * getResources().getDisplayMetrics().density;
            toile.drawCircle(c, c, r, fond);
            if (icone != null) {
                BitmapShader motif = new BitmapShader(icone, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
                Matrix m = new Matrix();
                float echelle = (2 * r) / Math.min(icone.getWidth(), icone.getHeight());
                m.setScale(echelle, echelle);
                m.postTranslate(c - icone.getWidth() * echelle / 2, c - icone.getHeight() * echelle / 2);
                motif.setLocalMatrix(m);
                image.setShader(motif);
                toile.drawCircle(c, c, r, image);
            }
            float d = getResources().getDisplayMetrics().density;
            if (ecoute) {
                double t = (SystemClock.uptimeMillis() % 1200) / 1200.0;
                anneau.setColor(Color.argb((int) (255 * (0.55 + 0.45 * Math.sin(t * 2 * Math.PI))), 255, 60, 80));
                anneau.setStrokeWidth(3.5f * d);
            } else {
                anneau.setColor(0xCC2EE6FF);
                anneau.setStrokeWidth(2f * d);
            }
            toile.drawCircle(c, c, r, anneau);
        }

        @Override
        public boolean onTouchEvent(MotionEvent e) {
            switch (e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    departX = e.getRawX();
                    departY = e.getRawY();
                    placeX = placement.x;
                    placeY = placement.y;
                    deplace = false;
                    appuiLong = false;
                    postDelayed(surAppuiLong, ViewConfiguration.getLongPressTimeout());
                    return true;
                case MotionEvent.ACTION_MOVE:
                    float dx = e.getRawX() - departX, dy = e.getRawY() - departY;
                    if (!deplace && Math.hypot(dx, dy) > seuil && !appuiLong) {
                        deplace = true;
                        removeCallbacks(surAppuiLong);
                    }
                    if (deplace) {
                        placement.x = placeX + (int) dx;
                        placement.y = placeY + (int) dy;
                        fenetres.updateViewLayout(this, placement);
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                case MotionEvent.ACTION_CANCEL:
                    removeCallbacks(surAppuiLong);
                    if (deplace) {
                        poser();
                    } else if (!appuiLong && e.getActionMasked() == MotionEvent.ACTION_UP) {
                        revenirDansNeo();
                    }
                    return true;
            }
            return false;
        }

        /** Lâchée : collée au bord le plus proche ; tout en bas de l'écran = cachée jusqu'au prochain départ. */
        private void poser() {
            int largeur = getResources().getDisplayMetrics().widthPixels;
            int hauteur = getResources().getDisplayMetrics().heightPixels;
            if (placement.y > hauteur * 0.86) {
                Toast.makeText(getContext(), "Bulle cachée (elle reviendra la prochaine fois que tu quittes Néo)",
                        Toast.LENGTH_SHORT).show();
                principal.post(new Runnable() {
                    @Override
                    public void run() {
                        cacherBulle();
                    }
                });
                return;
            }
            placement.x = placement.x + getWidth() / 2 < largeur / 2 ? 0 : largeur - getWidth();
            placement.y = Math.max(0, placement.y);
            fenetres.updateViewLayout(this, placement);
            getSharedPreferences("neo", MODE_PRIVATE).edit()
                    .putInt("bulle_x", placement.x).putInt("bulle_y", placement.y).apply();
        }
    }

    // ------------------------------------------------------------------ le micro

    /** Le micro : allumé → éteint, éteint → allumé (touche du téléphone). */
    void basculer() {
        basculerMicro(!ecoute);
    }

    /** Allume / éteint le micro natif. Toujours appelé sur le fil principal. */
    void basculerMicro(final boolean allumer) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            principal.post(new Runnable() {
                @Override
                public void run() {
                    basculerMicro(allumer);
                }
            });
            return;
        }
        if (allumer == ecoute) {
            signaler(null);
            return;
        }
        if (allumer) {
            if (page == null) {
                revenirDansNeo();
                return;
            }
            if (!micAutorise()) {
                signaler("Autorise le micro pour Néo (ouvre l'appli, ou Réglages Android › Applis › Néo › Autorisations).");
                revenirDansNeo();
                return;
            }
            ecoute = true;
            derniereActivite = SystemClock.elapsedRealtime();
            passerAuPremierPlan();       // la notification et le type « micro » à jour
            aEnvoyer.clear();
            capteur = new Thread(new Runnable() {
                @Override
                public void run() {
                    capter();
                }
            }, "neo-micro");
            expediteur = new Thread(new Runnable() {
                @Override
                public void run() {
                    expedier();
                }
            }, "neo-envoi");
            capteur.start();
            expediteur.start();
        } else {
            ecoute = false;
            aEnvoyer.clear();
            new Thread(new Runnable() {
                @Override
                public void run() {
                    poster("/ecoute/fin", "{}");
                }
            }).start();
            passerAuPremierPlan();
        }
        signaler(null);
    }

    /** Une erreur pendant l'écoute : le micro s'éteint et la page l'affiche. */
    private void arretSurErreur(final String message) {
        principal.post(new Runnable() {
            @Override
            public void run() {
                if (ecoute) {
                    basculerMicro(false);
                }
                signaler(message);
            }
        });
    }

    /** Prévient la page (bouton micro) et la bulle. */
    private void signaler(String erreur) {
        if (bulle != null) {
            bulle.miseAJour();
        }
        MainActivity activite = MainActivity.instance;
        if (activite != null) {
            activite.js("window.neoMicroAndroid && window.neoMicroAndroid(" + ecoute + ","
                    + (erreur == null ? "null" : org.json.JSONObject.quote(erreur)) + ")");
        }
        if (erreur != null && !MainActivity.visible) {     // on est dans une autre appli : petit message
            Toast.makeText(this, erreur, Toast.LENGTH_LONG).show();
        }
    }

    /** La page a vu passer de l'activité (phrase entendue, réponse de Néo) : on n'arrête pas le micro. */
    void activite() {
        derniereActivite = SystemClock.elapsedRealtime();
    }

    private void capter() {
        int minimum = AudioRecord.getMinBufferSize(TAUX, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        AudioRecord enregistreur;
        try {
            enregistreur = new AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, TAUX,
                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(minimum, TAUX));
        } catch (RuntimeException e) {
            arretSurErreur("Micro indisponible.");
            return;
        }
        if (enregistreur.getState() != AudioRecord.STATE_INITIALIZED) {
            enregistreur.release();
            arretSurErreur("Micro indisponible (une autre appli l'utilise ?).");
            return;
        }
        AcousticEchoCanceler echo = null;
        NoiseSuppressor bruit = null;
        if (AcousticEchoCanceler.isAvailable()) {
            echo = AcousticEchoCanceler.create(enregistreur.getAudioSessionId());
            if (echo != null) echo.setEnabled(true);
        }
        if (NoiseSuppressor.isAvailable()) {
            bruit = NoiseSuppressor.create(enregistreur.getAudioSessionId());
            if (bruit != null) bruit.setEnabled(true);
        }
        short[] tampon = new short[TAUX / 4];               // 250 ms
        try {
            enregistreur.startRecording();
            while (ecoute) {
                int lus = 0;
                while (ecoute && lus < tampon.length) {
                    int n = enregistreur.read(tampon, lus, tampon.length - lus);
                    if (n < 0) {
                        arretSurErreur("Le micro a été coupé par le téléphone.");
                        return;
                    }
                    lus += n;
                }
                if (lus > 0) {
                    byte[] paquet = new byte[lus];
                    for (int i = 0; i < lus; i++) {
                        paquet[i] = mulaw(tampon[i]);
                    }
                    aEnvoyer.offer(paquet);
                }
                if (SystemClock.elapsedRealtime() - derniereActivite > SANS_PAROLE_MAX) {
                    arretSurErreur(null);       // personne ne parle depuis longtemps : on coupe
                }
            }
        } catch (RuntimeException e) {
            arretSurErreur("Le micro s'est arrêté.");
        } finally {
            try {
                enregistreur.stop();
            } catch (RuntimeException e) {
                // déjà arrêté
            }
            enregistreur.release();
            if (echo != null) echo.release();
            if (bruit != null) bruit.release();
        }
    }

    /** Les paquets partent dans l'ordre ; si le réseau est lent, ce qui s'est accumulé part d'un coup (8 s max). */
    private void expedier() {
        while (ecoute) {
            byte[] premier;
            try {
                premier = aEnvoyer.poll(500, TimeUnit.MILLISECONDS);
            } catch (InterruptedException e) {
                return;
            }
            if (premier == null) continue;
            ArrayList<byte[]> lot = new ArrayList<byte[]>();
            lot.add(premier);
            int total = premier.length;
            while (aEnvoyer.peek() != null && total + aEnvoyer.peek().length <= TAUX * 8) {
                byte[] suivant = aEnvoyer.poll();
                lot.add(suivant);
                total += suivant.length;
            }
            byte[] tout = new byte[total];
            int pos = 0;
            for (byte[] morceau : lot) {
                System.arraycopy(morceau, 0, tout, pos, morceau.length);
                pos += morceau.length;
            }
            String corps = "{\"son\":\"" + Base64.encodeToString(tout, Base64.NO_WRAP) + "\"}";
            String[] reponse = poster("/ecoute/son", corps);
            if (!ecoute) return;
            if (reponse != null && "401".equals(reponse[0])) {
                arretSurErreur("Néo te demande de te reconnecter : ouvre l'appli.");
                return;
            }
            if (reponse != null && "503".equals(reponse[0])) {
                String message = "L'écoute est impossible pour le moment.";
                try {
                    message = new org.json.JSONObject(reponse[1]).optString("erreur", message);
                } catch (org.json.JSONException e) {
                    // réponse illisible : message par défaut
                }
                arretSurErreur(message);
                return;
            }
        }
    }

    /** Un envoi au serveur, avec la connexion de l'appli (cookie) et l'identifiant de la page. {code, corps} ou null. */
    static String[] poster(String chemin, String json) {
        String identifiant = page;
        if (identifiant == null) return null;
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(MainActivity.ADRESSE + chemin.substring(1)).openConnection();
            c.setConnectTimeout(10000);
            c.setReadTimeout(20000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json");
            c.setRequestProperty("Origin", "https://" + MainActivity.HOTE);
            c.setRequestProperty("X-Neo-Page", identifiant);
            String cookie = CookieManager.getInstance().getCookie(MainActivity.ADRESSE);
            if (cookie != null) c.setRequestProperty("Cookie", cookie);
            byte[] octets = json.getBytes("UTF-8");
            c.setFixedLengthStreamingMode(octets.length);
            OutputStream sortie = c.getOutputStream();
            sortie.write(octets);
            sortie.close();
            int code = c.getResponseCode();
            InputStream entree = code < 400 ? c.getInputStream() : c.getErrorStream();
            StringBuilder texte = new StringBuilder();
            if (entree != null) {
                byte[] b = new byte[4096];
                int n;
                while ((n = entree.read(b)) > 0) texte.append(new String(b, 0, n, "UTF-8"));
                entree.close();
            }
            return new String[]{String.valueOf(code), texte.toString()};
        } catch (Exception e) {
            return null;                 // réseau coupé : le paquet est perdu, on continue
        } finally {
            if (c != null) c.disconnect();
        }
    }

    /** µ-law (G.711) : 1 octet par échantillon, comme la page. */
    static byte mulaw(short echantillon) {
        int s = echantillon;
        int signe = s < 0 ? 0x80 : 0;
        if (s < 0) s = -s;
        if (s > 32767) s = 32767;
        s = Math.min(s + 132, 32635);
        int exposant = 7;
        for (int masque = 0x4000; (s & masque) == 0 && exposant > 0; masque >>= 1) exposant--;
        int mantisse = (s >> (exposant + 3)) & 0x0f;
        return (byte) (~(signe | (exposant << 4) | mantisse) & 0xff);
    }

    @Override
    public void onTaskRemoved(Intent racine) {
        arreterTout();               // l'appli a été fermée (balayée) : plus de bulle ni de micro
        stopSelf();
    }

    void arreterTout() {
        ecoute = false;
        if (bulle != null) {
            try {
                fenetres.removeView(bulle);
            } catch (RuntimeException e) {
                // déjà retirée
            }
            bulle = null;
        }
    }

    @Override
    public void onDestroy() {
        arreterTout();
        instance = null;
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intention) {
        return null;
    }
}
