package fr.neo.assistant;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/**
 * « Parler à Néo » : une 2e icône, sans fenêtre, à mettre sur la touche programmable du téléphone
 * (ou sur l'écran d'accueil). Néo tourne déjà : le micro s'allume / s'éteint là où on est.
 * Néo n'est pas ouvert : l'appli s'ouvre et le micro s'allume dès que la page est prête.
 */
public class ParlerActivity extends Activity {
    @Override
    protected void onCreate(Bundle etat) {
        super.onCreate(etat);
        if (NeoService.instance != null && NeoService.page != null && MainActivity.instance != null) {
            NeoService.instance.basculer();
        } else {
            startActivity(new Intent(this, MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    .putExtra(MainActivity.EXTRA_PARLER, true));
        }
        finish();
    }
}
