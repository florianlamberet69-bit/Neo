#!/usr/bin/env bash
# Fabrique l'appli Android de Néo (Neo.apk) sans Android Studio : aapt2, javac, d8, zipalign, apksigner.
# Sur le serveur : bash android/construire.sh <adresse du Néo en ligne, ex. neo-serveur.tailXXXX.ts.net>
# Il faut : un JDK (openjdk-21-jdk-headless), le SDK Android dans $ANDROID_SDK (build-tools + platforms;android-34), zip.
# La clé de signature est créée la 1re fois dans $CLES (à garder précieusement : sans elle, pas de mise à jour
# de l'appli sans la désinstaller).
set -euo pipefail

HOTE="${1:?Donne l adresse du Néo en ligne (ex. neo-serveur.tail1234.ts.net)}"
ICI="$(cd "$(dirname "$0")" && pwd)"
SDK="${ANDROID_SDK:-/opt/android-sdk}"
BT="$(ls -d "$SDK"/build-tools/* | sort -V | tail -1)"
JAR="$SDK/platforms/android-34/android.jar"
CLES="${CLES:-/root/neo-android}"
VERSION="${VERSION:-1.0}"
CODE_VERSION="${CODE_VERSION:-$(date +%y%m%d%H)}"
SORTIE="${SORTIE:-$ICI/Neo.apk}"
T="$(mktemp -d)"
trap 'rm -rf "$T"' EXIT

echo "Outils : $(basename "$BT"), Néo à https://$HOTE, version $VERSION ($CODE_VERSION)"

# La clé de signature (une seule fois)
mkdir -p "$CLES" && chmod 700 "$CLES"
if [ ! -f "$CLES/neo.keystore" ]; then
  head -c 24 /dev/urandom | base64 | tr -d '/+=' > "$CLES/mot-de-passe"
  chmod 600 "$CLES/mot-de-passe"
  keytool -genkeypair -keystore "$CLES/neo.keystore" -storetype PKCS12 -alias neo -keyalg RSA -keysize 3072 \
    -validity 20000 -dname "CN=Neo, O=Neo" -storepass "$(cat "$CLES/mot-de-passe")" >/dev/null 2>&1
  echo "Clé de signature créée : $CLES/neo.keystore"
fi

# Les réglages de l'appli (adresse du serveur, version)
mkdir -p "$T/gen/fr/neo/assistant"
cat > "$T/gen/fr/neo/assistant/BuildConfigNeo.java" <<EOF
package fr.neo.assistant;
final class BuildConfigNeo {
    static final String HOTE = "$HOTE";
    static final String VERSION = "$VERSION";
}
EOF

# 1. Ressources + manifeste
"$BT/aapt2" compile --dir "$ICI/res" -o "$T/res.zip"
"$BT/aapt2" link -o "$T/base.apk" -I "$JAR" --manifest "$ICI/AndroidManifest.xml" -A "$ICI/assets" \
  --java "$T/gen" --min-sdk-version 24 --target-sdk-version 34 \
  --version-code "$CODE_VERSION" --version-name "$VERSION" "$T/res.zip"
# 2. Code Java → classes → dex
mkdir -p "$T/classes" "$T/dex"
# (pas de lambdas dans le code : android.jar n'a pas LambdaMetafactory)
javac -nowarn -source 1.8 -target 1.8 -bootclasspath "$JAR" -classpath "$JAR" -d "$T/classes" \
  $(find "$ICI/src" "$T/gen" -name '*.java') > "$T/javac.log" 2>&1 \
  || { grep -v "warning: \[options\]" "$T/javac.log"; echo "❌ Erreur de compilation Java"; exit 1; }
"$BT/d8" --release --min-api 24 --lib "$JAR" --output "$T/dex" $(find "$T/classes" -name '*.class')
# 3. Assemblage, alignement, signature
cp "$T/base.apk" "$T/non-signe.apk"
(cd "$T/dex" && zip -q -j "$T/non-signe.apk" classes.dex)
"$BT/zipalign" -f -p 4 "$T/non-signe.apk" "$T/aligne.apk"
"$BT/apksigner" sign --ks "$CLES/neo.keystore" --ks-pass "file:$CLES/mot-de-passe" --out "$SORTIE" "$T/aligne.apk"
"$BT/apksigner" verify "$SORTIE"
echo "✅ $SORTIE ($(du -h "$SORTIE" | cut -f1))"
