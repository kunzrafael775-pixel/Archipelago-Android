# SD-Karte und Hintergrundladen

## Was sich geaendert hat

- Die App zeigt sofort den Hauptbildschirm. Die Worlds (offizielle Games
  und eigene APworlds) laedt der Archipelago-Launcher wie vorgesehen in
  seinem `WorldLoading`-Thread im Hintergrund; danach aktualisiert er
  die Game-Liste per `Clock.schedule_once` (`finish_loading`). Die
  Liste wird vorher geleert und die Karten werden genau einmal gebaut,
  also keine doppelten Game-Karten. Waehrend des Ladens steht oben
  „Games werden im Hintergrund geladen ...“.
- Es gibt keine synchrone Welt-Vorladung mehr in `main.py` und keinen
  `AP_TEST_WORLDS`-Filter: offizielle Games und gueltige eigene
  APworlds sind am Ende beide verfuegbar.
- Neue Logik liegt in Extra-Dateien: `sd_card.py` (SD-Karte) und
  `background_loading.py` (Hintergrundladen/Hauptbildschirm).

## Echte SD-Karte per Storage Access Framework (SAF)

- Die `.apworld`-Dateien werden in dem Ordner gespeichert, den du im
  Android-Systemdialog auswaehlst. Waehle dort einen Ordner auf der
  **eingelegten SD-Karte**, z. B. `Archipelago/worlds` auf der Karte.
  Es wird kein Pfad fest verdrahtet: `/storage/emulated/0` waere der
  interne gemeinsame Speicher und wird nicht mehr verwendet, und es
  wird auch kein `/storage/XXXX-XXXX`-Pfad geraten.
- Die erteilte URI-Berechtigung wird dauerhaft gespeichert
  (`takePersistableUriPermission`) und derselbe Ordner wird zum
  Installieren (`.apworld` antippen) und zum Laden verwendet.
- Archipelagos Weltlader liest von echten Dateipfaden, SAF-URIs sind
  keine Pfade. Deshalb spiegelt die App die APworlds beim Laden aus dem
  SAF-Ordner in einen app-privaten Cache und der unveraenderte
  Weltlader liest von dort. Gespeichert bleiben die Dateien auf der
  SD-Karte; der Cache ist nur eine Lesekopie und wird bei jedem Start
  mit dem SD-Ordner abgeglichen (entfernte Dateien verschwinden auch
  aus dem Cache).
- Eine ungueltige/inkompatible APworld wird einzeln protokolliert und
  uebersprungen; sie verhindert weder den App-Start noch das Laden
  anderer Games. Beim Installieren wird eine ungueltige Datei gar nicht
  erst auf die SD-Karte geschrieben.

## Berechtigungen

- Fuer SAF ist **keine** Speicher-Berechtigung noetig. Deshalb sind
  `MANAGE_EXTERNAL_STORAGE` („Alle Dateien verwalten“),
  `READ_EXTERNAL_STORAGE` und `WRITE_EXTERNAL_STORAGE` aus
  `buildozer.spec` entfernt. Es bleibt nur `INTERNET`.
- Die einzige „Berechtigung“ ist deine Ordnerauswahl im Systemdialog;
  sie gilt nur fuer genau diesen Ordner und kann in den
  Android-Einstellungen unter Apps > Archipelago jederzeit entzogen
  werden. Danach fragt die App beim naechsten Start erneut.

## Ordner pro Geraet: Tablet intern, Handy SD-Karte

Die App erzwingt keinen Ort. Die Ordnerauswahl gilt pro Geraet und
wird nur auf diesem Geraet gespeichert:

- **Tablet:** Waehle im Systemdialog einen `Archipelago`-Ordner im
  internen Hauptspeicher.
- **Handy:** Waehle im Systemdialog einen `Archipelago`-Ordner auf
  der eingelegten SD-Karte.

In dem gewaehlten Ordner legt die App die Unterordner `Players`
(YAMLs), `worlds` (APworlds) und `output` (generierte Spiele) an und
benutzt sie: APworlds werden aus `worlds` geladen und dorthin
installiert, YAMLs aus `Players` werden fuer Generate gespiegelt,
generierte Spiele werden aus dem App-Ordner nach `output` kopiert
(ca. alle 30 Sekunden, solange die App offen ist). APworlds, die
noch direkt im gewaehlten Ordner liegen (Altbestand), werden weiter
mitgeladen. Ehrliche Grenze: Archipelago selbst liest/schreibt nur
mit echten Dateipfaden, deshalb sind `Players`/`output` Spiegel-
Kopien - eine YAML, die du in der App aenderst, wird nicht
automatisch zurueck in den `Players`-Ordner geschrieben.

## Erste Einrichtung

1. App starten. Der Hauptbildschirm erscheint sofort, die offiziellen
   Games laden im Hintergrund.
2. Nach etwa einer Sekunde oeffnet sich der Systemdialog zur
   Ordnerauswahl. Waehle den Ordner auf der SD-Karte, in dem deine
   `.apworld`-Dateien liegen (oder liegen sollen), und bestaetige mit
   „Diesen Ordner verwenden“ / „Zulassen“.
3. App einmal neu starten. Ab dann werden deine APworlds von der
   SD-Karte zusammen mit den offiziellen Games im Hintergrund geladen.
4. Neue APworld installieren: Datei antippen und Archipelago waehlen.
   Sie wird in den SD-Ordner kopiert und „<Dateiname> successfully
   installed“ angezeigt. War die App schon offen, erscheint das neue
   Game nach einem Neustart.
5. Brichst du die Ordnerauswahl ab, laufen nur die offiziellen Games;
   die App fragt beim naechsten Start wieder.

## Ehrliche Einschraenkungen

- Nach der ersten Ordnerauswahl ist ein Neustart noetig, weil das
  Hintergrundladen da schon laeuft. Das ist Absicht, damit der Start
  nicht blockiert.
- `Players`-YAMLs und `output` liegen im app-privaten Ordner. Das
  Log (`log.txt`) liegt dagegen im externen App-Ordner
  `Android/data/org.archipelago.unofficial.archipelago/files/` und
  wird bei einem Ladefehler zusaetzlich in den gewaehlten
  SD-Karten-Ordner kopiert, damit es gefunden und gesendet werden
  kann. Die eigentliche Fehlermeldung steht ausserdem direkt oben in
  der App.
- Wird die SD-Karte entfernt oder die Berechtigung entzogen, laden nur
  die offiziellen Games; der Fehler steht im Log.
- Der Build-Workflow (`.github/workflows/build-apk.yml`) kann von Bo
  nicht gestartet und nicht geaendert werden (fehlende
  Workflow-Berechtigung). Manuell starten: GitHub > Archipelago-Android
  > Actions > Build APK > Run workflow. Die sichtbare Version bleibt
  0.6.8, nur die interne Versionsnummer steigt (1013), und der
  APK-Dateiname behaelt `arm64-v8a`.
