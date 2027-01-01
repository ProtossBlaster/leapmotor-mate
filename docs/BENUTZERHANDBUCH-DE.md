# LeapMotor Mate — Benutzerhandbuch

> **Mate-Version:** v5.16.2 · **Sprache:** Deutsch

## Neu in Version 5.16.2

- **Übersicht** (#564, @maxtkirk): Während ein T03 lädt, zeigt sein Bild die Ladeklappe offen mit eingestecktem Ladestecker, wie die offizielle App. Vorher war das Kabel zu sehen und die Klappe blieb geschlossen.

### Neu in Version 5.16.1

- **Ladevorgänge** (#563, @arekm): Nach einer Änderung zeigt die Zeile sofort die neuen kWh. Vorher behielt ein Ladevorgang zuhause, der auf einen öffentlichen Typ geändert wurde, oder ein zusammengeführter nach der Eingabe der kWh der Ladesäule die alten, bis der Tag neu geöffnet wurde. Auch das Preisfeld folgt den Kosten.
- **Statistik** (#563): Ein zusammengeführter Ladevorgang zählt einmal, wie unter Ladevorgänge. Vorher zählte er einmal je Teil.
- **Wallbox** (#563): **Letzter Ladevorgang zuhause** zeigt die Kosten des ganzen Ladevorgangs. Vorher waren es bei einem zusammengeführten die seines letzten Teils.
- **Berichte** (#563): Die Zahl über der Karte, **Fahrten des Monats**, ist dieselbe wie bei *Fahrten gesamt*. Vorher war es die Zahl der auf der Karte gezeichneten Linien.
- **Dezimalzahlen** (#563): Übersicht, Batteriezustand, Ladevorgänge und Einstellungen schreiben sie in der Sprache der Oberfläche: 96,1 und nicht 96.1.

### Neu in Version 5.16.0

- **Design** (#562, @m4rt0s): Die drei Schaltflächen am Ende des Menüs wählen *Hell*, *Dunkel* oder *Wie das Gerät*. Mate startet weiterhin dunkel. Eine Seite mit Diagrammen lädt neu, um sie in den neuen Farben zu zeichnen, und wartet, solange Sie etwas eingegeben und nicht gesendet haben.
- **Menü** (#562, @m4rt0s): Zuerst kommen die meistgeöffneten Seiten (Übersicht, Fahrten, Ladevorgänge, Statistik, Befehle, Fahrzeug), dann die anderen unter *Aktivität*, *Auswertung* und *Auto*. Auf einem breiten Bildschirm klappt die Schaltfläche neben dem Design das Menü auf seine Symbole ein; auf dem Telefon ist die Menü-Schaltfläche jetzt links. Die Adressen der Seiten sind dieselben.
- **Farben**: Die Grautöne des dunklen Designs sind neutral, vorher waren sie blau, und die Kacheln in Fahrten und *Statistik → Monate* haben keinen farbigen Verlauf mehr.

### Neu in Version 5.15.3

- **Ladevorgänge → ✎** (#560, @m4rt0s): **OK** oder Enter ohne Änderung des Betrags schließt das Feld. Vorher wurde die Schätzung als gezahlter Gesamtbetrag gespeichert, und der Ladevorgang folgte weder seinem Typ noch dem Tarif oder später eingetragenen kWh. Ein Ladevorgang, dem das passiert ist, trägt noch **eingegeben**: Mate kann ihn nicht von einem wirklich gezahlten Preis unterscheiden, und *Zurücksetzen* im ✎ holt den berechneten Wert zurück. Eine Schätzung, die genau dem gezahlten Betrag entspricht, gehört in die Zeile **✎ Manuell** des Typ-Menüs.
- **Ladevorgänge**: Ein zusammengeführter Ladevorgang zeigt seine gesamten Kosten, sobald Sie Typ, Preis, Ort oder kWh ändern. Vorher zeigte die Zeile nur den ersten Teil, bis der Tag neu geöffnet wurde; die gespeicherten Kosten stimmten.
- **Übersicht** (#561, @m4rt0s): Bei offener vorderer linker Tür zeichnet das Bild des Autos sie vor der hinteren.

### Neu in Version 5.15.2

- **Einstellungen → Automatische Sicherung** (#555, @ikorpershoek): Eine Sicherung auf ein NAS über SMB wird jetzt fertig. Vorher konnte sie im Ordner eine leere `.tmp.db`-Datei hinterlassen und nie enden, ohne jede Meldung. Mate erstellt die Kopie neben seiner Datenbank und legt nur die fertige Datei in den Ordner. Die tägliche Sicherung hält das Auslesen des Autos nicht mehr auf, wenn der Ordner langsam ist oder nicht antwortet; nach einer Stunde ohne Antwort sagt es die Karte. Bereits vorhandene leere `.tmp.db`-Dateien können gelöscht werden.
- **V2L**: Der Block in der Übersicht zeigt zwei Werte, **Aus der Batterie**, das ist gemessen, und **Am Verbraucher, geschätzt**. Der frühere einzelne Wert konnte viel zu hoch sein, wenn das Auto vor der Sitzung geschlafen hatte: Bei einem Zähler, der 45 Wh maß, zeigte er 101. *Statistik → V2L gesamt* ist jetzt, was die Batterie verlassen hat, mit der Schätzung darunter, und frühere Sitzungen werden neu berechnet. In Home Assistant gibt es einen neuen Sensor, **`V2L Battery Energy`**; `V2L Power` und `V2L Session Energy` sind die Schätzung und können daher niedriger sein als vorher.

### Neu in Version 5.15.1

- **Ladevorgänge** (#558): Das Löschen eines zusammengeführten Ladevorgangs löscht alle seine Teile, wie bei den Fahrten. Vorher verschwand nur der erste: Die übrigen standen auf keiner Seite, wurden in der Statistik aber gezählt. Mate führt einen durch eine Pause geteilten Ladevorgang von selbst zusammen, es konnte also auch ohne eigenes Zutun passieren. Bereits zurückgebliebene Teile erscheinen wieder als eigene Ladevorgänge auf der Seite, wo Sie sie ansehen und löschen können.
- **Ladepreise** (#559): Ein Ladevorgang zu Hause, dessen Preis von einem Home-Assistant-Sensor kommt, bleibt nicht mehr ohne Kosten. Mit *Immer zu Hause* suchte Mate nur einen Festpreis und überging den Sensor, ebenso die Zeitfenster: Jetzt zählt beides, und Ladevorgänge ohne Kosten werden berechnet, soweit der Verlauf des Sensors zurückreicht. Die Kosten entstehen wenige Minuten nach dem Ende des Ladevorgangs, ohne dass Mate geöffnet wird, und antwortet Home Assistant nicht, fragt Mate erneut. Fehlt der Ersatzpreis, sagt die Seite es und zeigt das Feld.

### Neu in Version 5.15.0

- **Fahrzeug vorbereiten → Geplante Vorbereitungen** (#556): Ein Plan, den die offizielle App unter Android geschrieben hat, hindert Mate nicht mehr daran, die anderen zu speichern oder zu löschen. Vorher antwortete die Seite *unsupported payload fields* oder *preparation items must be explicitly enabled*. Ein in der App ausgeschalteter Punkt erscheint nicht mehr als eingeschaltet, und *Bearbeiten* wählt ihn nicht mehr aus. Lässt sich die Liste nicht aus der Leapmotor-Cloud lesen, sagt die Seite es und sendet nichts: Vorher ließ ein Speichern nur den neuen Plan im Auto, und ein Löschen entfernte alle.
- **Diagramme** (#557, @arekm): Jede Linie hat ihren Namen über ihrem Streifen, in ihrer Farbe und auf der Seite ihrer Skala: Fahrten, Ladevorgänge, Wallbox, *Fahrzeug → Reifendruck pro Tag* und *Statistik → Diagramme*, wo auch die Ereignisstreifen einen Namen haben. Der Name schaltet die Linie ein und aus, wie vorher die Legende, und die im Browser gemerkte Auswahl bleibt. *Statistik → Verbrauch* benennt seine Reihen ebenso. Nach einem Update lädt der Browser die neuen Skripte von selbst; eine während des Updates offene Seite zeigt die Namen nach dem Neuladen.
- **Einstellungen → Automatische Sicherung**: Im Home-Assistant-Add-on kann der Ordner in `/share` liegen, die Kopien können also auf ein NAS gehen, das in Home Assistant als Netzwerkspeicher mit der Verwendung *Share* hinzugefügt ist. Im Add-on und in Docker wird ein Ordner abgelehnt, der nicht auf einem eingebundenen Volume liegt: Die Sicherung galt als erledigt und ging verloren, wenn der Container neu erstellt wurde. War ein solcher gespeichert, schlägt die nächste Sicherung fehl und die Karte nennt den Grund.

### Neu in Version 5.14.0

- **Fahrten: Wind und Wetter** (#554, @moknik): Die Seite einer Fahrt zeigt das Wetter der Fahrt, den Wind mit seinen Böen und wie viel davon entlang der Strecke Gegen- oder Rückenwind war. Die Daten kommen von Open-Meteo, auch für die bereits aufgezeichneten Fahrten: Mate ergänzt sie von selbst, bis zu zwölf alle fünf Minuten. Es nutzt dieselbe GPS-Spur wie das Höhenprofil und läuft daher nur, solange dieser Schalter an ist; *Einstellungen → Fahrt-Standardwerte → Wind und Wetter der Fahrt* schaltet nur das Wetter ab.
- **Einstellungen → Automatische Sicherung** (#555, @moknik): Ein Ordner, der kein vollständiger Pfad ist (`\\nas\freigabe` unter Linux, `smb://…`, ein bloßer Name), bekommt eine Meldung, die sagt, was einzugeben ist, statt als innerhalb der Mate-Installation abgelehnt zu werden. `//nas/freigabe` wird außerhalb von Windows jetzt abgelehnt: Es galt als lokaler Ordner, sodass die Sicherung in Docker und im Add-on als erledigt gemeldet wurde und im Container blieb. War es gespeichert, schlägt die nächste Sicherung mit diesem Grund fehl: Geben Sie einen eingebundenen Ordner an oder, im Add-on, einen innerhalb von `/data`.

### Neu in Version 5.13.1

- **Einstellungen → Automatische Sicherung**: Eine Kopie, die die Integritätsprüfung nicht besteht, wird nicht behalten, und keine ältere Sicherung wird dafür entfernt. In 5.13.0 wurde sie behalten, und die stündlichen Wiederholungen auf einer beschädigten Datenbank konnten alle guten Sicherungen ersetzen. Die Dateien im Ordner bleiben unangetastet: Stand in 5.13.0 auf der Karte *integrity check*, sind die ab diesem Moment geschriebenen Kopien beschädigt.
- **Datenbank wiederherstellen** behält das in *Einstellungen → Zugang* gesetzte Passwort. Vorher ließ eine Sicherung, die älter als das Passwort war, Mate im Netz offen. Ist kein Passwort gesetzt, kommt das der Sicherung zurück.
- **Navigation**: Der von einer Suche gefundene Ort wird als Text angezeigt. Er kommt vom Suchdienst (standardmäßig OpenStreetMap, das jeder bearbeiten kann), und die Seite las ihn als HTML.
- **Zugang**: Ein Buchstabe mit Akzent oder Umlaut in `MATE_AUTH_PASSWORD` lässt die Anmeldung nicht mehr scheitern. Die Karte erscheint auch unter dem Home-Assistant-Add-on: Das Passwort gilt für Port 4000, falls Sie ihn geöffnet haben; das Panel fragt nie danach.

### Neu in Version 5.13.0

- **Einstellungen → Automatische Sicherung** (#542, @moknik): Einmal am Tag, ab der gewählten Stunde, schreibt Mate eine datierte Kopie der Datenbank (`leapmotor_mate-JJJJMMTT-HHMM.db.gz`, dasselbe Format wie der Export, also nimmt die Wiederherstellung sie an) in einen Ordner und behält die neuesten (standardmäßig 14). *Jetzt sichern* macht sofort eine. `secret.key` mitzukopieren ist freiwillig: ohne fragt eine Wiederherstellung erneut nach Leapmotor-Passwort und PIN; mit kann jeder, der den Ordner öffnen kann, sie entschlüsseln. Mates eigene Installation und sein Datenordner selbst werden abgelehnt. In Docker muss der Ordner ein eingebundenes Volume sein; im Home-Assistant-Add-on übersteht nur ein Ordner in `/data` (z. B. `/data/backup`). Aus, bis Sie es einschalten.
- **Fahrten** (#551): Meldet das Auto die gesunkene Batterie vor dem Kilometerstand, wird eine Fahrt, die Mate nicht gesehen hat, mit der Batterie von vor dem Abfall rekonstruiert, nicht mit 0 kWh. Ihre Dauer bleibt leer, weil sich aus diesen Messwerten nicht sagen lässt, wann sie gefahren wurde.
- **Ereignisse** (#552, @moknik): Die prozentgenaue Bewegung der Sonnenblende erscheint als *Sonnenblende verstellen*.

### Neu in Version 5.12.0

- **Ladevorgänge** (#547, @arekm): Die Karte des laufenden Ladevorgangs zeigt, wie lange er schon läuft, wie viel Energie er in die Batterie gebracht hat und das vom Auto angekündigte Ende, mit der Zeile dessen, was die Messwerte sagen (Batterie- und Außentemperatur, mittlere Leistung). Im Ladediagramm steht die *Restzeit* des Autos über zwei Stunden in Stunden.
- **Ladevorgänge richtig gezählt** (#547, @arekm): Ein mit eingestecktem Kabel pausierter Ladevorgang endet nach seiner Pause; einer, der abgesteckt wurde, während Mate das Auto nicht sah, zählt bis voll, wenn mehr als 15 Minuten vergangen sind; der erste Messwert eines Ladevorgangs gehört ihm; das geschätzte Ende liegt bei der Zeitumstellung nicht mehr eine Stunde daneben. Gespeicherte Ladevorgänge behalten ihre Werte.
- **Befehle** (#548, @moknik): Auf einem B10 hat die Kachel der Sonnenblende einen Schieberegler in 5-%-Schritten. Das Auto kann nur öffnen oder schließen, also misst Mate die Bewegung aus und stoppt sie mit dem Gegenbefehl, dann korrigiert es nach der vom Auto gemeldeten Position, in höchstens drei Durchgängen. Andere Modelle behalten den Balken und die zwei Tasten.

### Neu in Version 5.11.0

- **Standardtyp für neue Ladevorgänge** (D#536): In den *Einstellungen* steht neben *Immer zu Hause* jetzt *Immer öffentlich*. Damit wird jeder neue Ladevorgang am Ende als AC oder DC markiert und mit dem Preis dieses Typs berechnet. HPC kann Mate nicht erkennen: Diese Ladevorgänge werden als DC markiert und von Hand korrigiert, ebenso kostenlose und solche zu Hause.
- **Statistik → Diagramme** (#537, @arekm): Eine fertige Ansicht ändert, was gezeichnet wird, und behält den gewählten Zeitraum; die gezeichnete Ansicht ist markiert. Vorher wechselte jede Ansicht zu einem eigenen Zeitraum (der Reifendruck zu 90 Tagen): Um dessen Verlauf zu sehen, wählen Sie jetzt einen langen Zeitraum. Das Ende eines Von–bis-Zeitraums bleibt wie eingestellt, auch wenn es in der aktuellen Minute oder später liegt.

### Neu in Version 5.10.5

- **Ereignisse** (#534, @arekm): Die Änderungen, die in einem Messwert des Autos ankamen, stehen in einem gemeinsamen Band, die Uhrzeit nur in der ersten Zeile. Das Auto gibt für den ganzen Messwert eine Uhrzeit, ihre Reihenfolge ist also nicht bekannt; vorher standen sie mit derselben Sekunde untereinander, und ein Auto, das im selben Messwert verriegelt wurde, in dem eine Tür schloss, konnte wirken, als sei es vor dem Schließen der Tür verriegelt worden.

### Neu in Version 5.10.4

- **Ereignisse** (#532, @arekm): Eine Änderung, die in einem einzigen Messwert zu sehen ist, wird aufgeführt — eine Tür, die wenige Sekunden offen war, die Heckklappe, die zum Einladen geöffnet wurde. Vorher erschien eine Änderung erst, wenn zwei Messwerte hintereinander sie bestätigten; das Sonnenrollo wartet weiterhin auf den zweiten. Ein Messwert ohne das Signal des Schlosses, einer Tür, der Heckklappe oder eines Fensters zählt nicht mehr als entriegelt oder geschlossen. Bereits gespeicherte Ereignisse werden nicht neu berechnet.
- **Einrichtung** (#533, @eliday15): Wenn das Konto sich anmeldet, aber kein Auto hat, sagt der Assistent, das Auto vom Eigentümerkonto in der offiziellen App mit diesem Konto zu teilen oder zu warten, bis der Händler es verknüpft. Der Grund einer fehlgeschlagenen Erkennung steht im Log.

### Neu in Version 5.10.3

- **Ladevorgänge** (#530, @68pandreas): Ein Ladevorgang, der 100 % erreicht hat, während Mate das Fahrzeug nicht sehen konnte (Netz oder Cloud länger als 15 Minuten vor dem ersten Wert bei 100 % weg, Kabel noch gesteckt), zählt seine Energie bis 100 %. Vorher zählte er nur bis zum letzten beim Laden gesehenen Prozentwert. Bereits gespeicherte Ladevorgänge werden einmal neu berechnet.
- **Ereignisse** (#529, @arekm): Die Vordertüren heißen *Tür vorne links* und *Tür vorne rechts*, auch in ntfy-Benachrichtigungen, statt Fahrer- und Beifahrertür, die bei Rechtslenkern vertauscht waren.

### Neu in Version 5.10.2

- **Abmelden**: In den *Einstellungen* erscheint die Karte *Fahrzeug* mit *Abmelden* und *Konto löschen / Zurücksetzen* auch dann, wenn Mate das Fahrzeug noch nicht gelesen hat (die Übersicht zeigt «Warte auf erste Daten»). Vorher erschien sie erst nach dem ersten Lesen, und ohne sie konnte man sich nicht abmelden und mit einem anderen Benutzer oder Passwort neu einrichten.

### Neu in Version 5.10.1

- **T03** (#510, @chengler): Auf dem T03 wird die Kachel *Klima AUTO* zu *Klima*, ein einziger Schalter wie in der offiziellen App: Sie ist an, sobald die Klimatisierung läuft, *Ausschalten* schaltet sie ab und *Einschalten* startet den letzten Modus, den Mate bei laufender Klimatisierung gelesen hat (Kühlen, Heizen oder Lüften; Kühlen, wenn keiner gelesen wurde). Der T03 hat keinen AUTO-Modus.

### Neu in Version 5.10.0

- **Diagramme** (#525, @arekm): Jedes Diagramm hat bei jeder Zahl seiner Skala eine dezente waagrechte Linie, so lässt sich ein Wert ohne Darüberfahren ablesen: Fahrten, Ladevorgänge, Reifenverlauf, Statistik, Akkugesundheit, Verbrauchsrangliste und Monatsbericht.
- **Akkugesundheit** (#525, @arekm): Die Skala der geschätzten Kapazität pro Ladung geht in ganzen Schritten, jede Zahl ist der Wert ihrer Linie (40, 45 … 75); Verbrauchsrangliste und Standverlust zeigen bis zu zwei Nachkommastellen.

### Neu in Version 5.9.1

- **T03** (#510, @chengler): Auf dem T03 hat die Klima-Karte keine Kachel *A/C aus* mehr. *Ausschalten* auf der eingeschalteten Kachel (Kühlen, Heizen oder Lüften) sendet dasselbe vollständige Ausschalten; auch die offizielle App hat diese Taste nicht.

### Neu in Version 5.9.0

- **Übersicht** (#520, @arekm): Während das Auto lädt, zeigt das Lade-Kästchen auch, wie schnell sich der Akku füllt, „+7,4 %/h“, und wie schnell die Reichweite wächst, „Reichweite +30 km/h“. Beides wird über die letzte halbe Stunde der Messwerte des Autos gemessen, von einem Anstieg des Ladestands zum nächsten. Die Zeile erscheint, wenn der Ladestand zweimal gestiegen ist, und nicht bei 100 %.
- **Übersicht** (#523, @Dawe02): Auf der Statuskarte hat *Status* eine eigene Zeile, *Tempo* und *Gang* stehen darunter, damit das Wort in jeder Sprache hineinpasst.
- **Diagnose** (#524, @arekm): Der Abschnitt zum Fahrtenverlauf aus der Cloud im Paket beschreibt auch die Ladeeinträge der Cloud: ihren Zeitraum, den Typ, den die Cloud ihnen gibt, und wie viele eine Position tragen.

### Neu in Version 5.8.0

- **Statistik** (#519, @arekm): Die Seite ist in Reiter geteilt, jeder unter seiner eigenen Adresse: *Summen*, *Verbrauch*, *Energie*, *Monate*, *Diagramme*. *Diagramme* zeichnet beliebige Messwerte des Autos über bis zu 90 Tage, mit einem Streifen, was das Auto tat, Streifen gewählter Ereignisse und sechs fertigen Ansichten (*Verlust im Stand*, *Laden*, *Reifendruck*, *Innenraum*, *Fahren*, *Sicherheit*). *Monate* öffnet den neuesten Monat, wenn er zum ersten Mal gezeigt wird.
- **Ereignisse** (#519): Die Seite liest nur die Ereignisse um ihren Zeitraum: dieselben Zeilen, schneller gelesen.

### Neu in Version 5.7.1

- **Übersicht** (#521, @arekm): Die Karte *Letzter Ladevorgang* beginnt mit dem Tag und den Uhrzeiten der Ladung, „03 Dez 2026“ und „21:10 → 04 Dez 05:40“, wie ihre Zeile unter *Ladevorgänge* sie zeigt.

### Neu in Version 5.7.0

- **Karte** (D#518, @Kejanj): Während das Auto fährt, zeichnet die Kartenseite die laufende Fahrt als rote Linie, die wächst, und entfernt sie, wenn die Fahrt endet. Das Kästchen, das das Auto ausblendet, blendet auch sie aus.
- **T03** (#510, @chengler): Auf dem T03 gibt es kein Enteisen mehr (Befehle, Klimaplanung, Home-Assistant-Knopf, Befehl): Das Auto ignoriert es, und die offizielle App hat es für ihn nicht.

### Neu in Version 5.6.2

- **Statistik** (#517, @arekm): neue Beschriftungen für die Ladesitzungen, den Einklappen-Knopf und die Rekuperation pro Tag; die Zahlen der Temperaturkurve verwenden das Dezimalzeichen der Sprache.
- **Demo** (#517): Sie endet, wenn sie erzeugt wird, in einer laufenden Ladung.

### Neu in Version 5.6.1

Die ntfy-Benachrichtigungen von 5.6.0 verwenden nur Module, die die MateDesktop-App mitbringt. Sonst ändert sich nichts.

### Neu in Version 5.6.0

- **Fahrverbrauch** (D#512, @nico89612): Eine Fahrt mit einer Wartezeit in P bei eingeschaltetem Auto zeigt den Verbrauch beim Fahren, mit „davon X kWh geparkt“ unter der Energie; die Fahrtseite zeigt auch den Wert der ganzen Fahrt. Energie und Kosten der Fahrt ändern sich nicht.
- **Fahrtenbuch** (D#513, @synb10se): Jede Fahrt hat einen Typ (Geschäftlich / Privat), einen Zweck und einen Geschäftspartner, in der Notizkarte der Fahrtseite und im CSV-Export der Fahrten.
- **ntfy-Benachrichtigungen** (D#515, @maginius): Einstellungen → *ntfy-Benachrichtigungen* sendet die Änderungen der Ereignisseite (Verriegelung, Türen, Fenster, Kabel, Klima, READY…) an ein ntfy-Thema. Aus, bis sie eingeschaltet werden; anfangs ist keine Gruppe angehakt; *Test senden* sendet eine Nachricht.
- **Verriegeln bei eingeschaltetem Auto in P** (D#507, @RickvDijk): Verriegeln geht durch, solange das Auto noch an ist, wenn die letzte Messung jünger als eine Minute ist und 0 km/h und Gang P zeigt. Alle anderen Befehle werden in diesem Zustand wie bisher abgelehnt.
- **Vom Auto bestätigte Befehle** (D#511, @chengler): Ein Befehl, den die Cloud nur angenommen hat, erscheint auf der Ereignisseite als im Fahrzeugzustand gesehen nach n s oder nicht gesehen innerhalb von 60 s.
- **T03-Klima** (#510, @chengler): Die Kacheln Kühlen / Heizen / Lüften und Umluft zeigen den Zustand des Autos.
- **kWh der Ladestation** (D#505, @synb10se): Das Feld für die von der Ladestation gelieferten kWh erscheint, sobald der Typ einer neuen Ladung gewählt ist.

### Neu in Version 5.5.0

**Eine Inspektion trägt mehrere Punkte auf einmal ein.** Auf der Seite Wartung nimmt **+ Inspektion
eintragen** die bei einem Werkstattbesuch erledigten Punkte, in einer Liste angehakt, mit Datum,
Kilometerstand, Gesamtkosten und Notiz nur einmal (danke an @VladimirB78). Die Inspektion steht als ein
Eintrag mit ihren Punkten im Fahrtenbuch, und die nächste Fälligkeit jedes Punkts verschiebt sich.

### Neu in Version 5.4.2

**Eine Fahrt, die das Auto später erneut sendet, erscheint nur einmal.** Manchmal sendet das Auto nach
Stunden ohne Nachricht die Messwerte einer früheren Fahrt auf einmal, jeden mit der Zeit, zu der er
gesendet wird. Mate zeigte diese Fahrt ein zweites Mal, zur falschen Zeit. Wenn der Leapmotor-Cloud-Verlauf
dieselbe Fahrt hat, werden beide zu einer: die Zeiten des Verlaufs, dazu Strecke, Kilometerstand und
Akku aus den Messwerten.

### Neu in Version 5.4.1

**Ein abgelehntes Formular sagt, warum.** Lehnt Mate ein Formular ab — *Zeiten korrigieren* mit einem
breiteren Zeitraum, *Bearbeiten* einer von Hand eingetragenen Ladung mit fehlendem Wert und die anderen —,
erscheint der Grund rot unter dem Formular statt *Dieser Teil konnte nicht geladen werden. (400)*
(danke an @matttiaromano).

### Neu in Version 5.4.0

**Die Zeiten eines wiederhergestellten Ladevorgangs lassen sich korrigieren.** Ein *✨ automatisch
erkannter* Ladevorgang beginnt und endet an den zwei Messungen, zwischen denen Mate ihn gesehen hat. Mit
*✏️ Zeiten korrigieren* werden Beginn und Ende innerhalb dieser Spanne verschoben: Energie und
Akkustand bleiben wie gemessen, von Mate berechnete Kosten folgen dem neuen Beginn. Von Hand
eingetragene Kosten bleiben. Die Spanne kann nur kleiner werden; für die volle Spanne den Ladevorgang
löschen und erneut wiederherstellen (@matttiaromano, #501).

**Unter dem Temperaturdiagramm die Steigung einer Geraden.** In *Statistik → Verbrauch vs.
Außentemperatur* sagt eine Zeile, um wie viele kWh/100 km sich der Verbrauch je 10 °C wärmer laut einer
Geraden durch dieselben Fahrten ändert, mit ihrem r². Sie geht nicht an Home Assistant (D#498).

### Neu in Version 5.3.1

**Kroatisch.** Mate spricht Kroatisch: *Einstellungen → Sprache → Hrvatski* (danke an @daleonidas).

### Neu in Version 5.3.0

**Das Temperaturdiagramm liest die richtigen Fahrten und zeigt, wie sicher seine Kurve ist.** In
*Statistik → Verbrauch über der Außentemperatur* ist jeder Punkt eine Fahrt der letzten zwei Jahre mit dem
Verbrauch, den *Fahrten* zeigt, eine zusammengeführte Fahrt ist ein Punkt, und längere Fahrten wiegen in
der Kurve mehr. Ein schattiertes Band zeigt, wie sicher die Kurve ist, und zeigt man auf das Diagramm,
erscheint der Wert der Kurve bei dieser Temperatur mit seinem ±. Die vier Zahlen für Home Assistant werden
genauso berechnet (@arekm, #503).

**Zusammengeführte Fahrten mit Range Extender, und leichtere Seiten.** Eine zusammengeführte Fahrt mit
einem Tankstopp zwischen ihren Abschnitten zählt das Tanken nicht mehr als verbranntes Benzin, und eine,
in der der Generator in irgendeinem Abschnitt lief, hat keinen elektrischen Verbrauch. *Übersicht*,
*Fahrten* und die Seite einer Fahrt lesen nur die Historie um die gezeigten Fahrten (@arekm, #502).

**Neue Fahrten werden nach einer arbeitsreichen Nacht wieder ergänzt.** War die Datenbank im falschen
Moment belegt, blieben Außentemperatur, Höhenmeter und getEC neuer Fahrten bis zu einem Neustart von Mate
aus; jetzt ergänzt sie der nächste Durchlauf (@arekm, #504).

### Neu in Version 5.2.1

**Ein Ladevorgang hinter eingefrorenen Daten wird nicht mehr verworfen.** Liefert die Cloud tagelang
dieselben Daten und wird das Auto in der Zeit geladen, bleibt als einzige Spur ein Ladestand, der in einer
Abfrage springt. Mate maß diesen Ladevorgang ab der Abfrage davor, 30 Sekunden, und verwarf ihn als
unmöglich. Jetzt beginnt er bei der ersten Lesung des Ladestands, von dem er ausging; Beginn und Dauer sind
eine Grenze, nicht die echten. Auch *Einstellungen → Verpasste Ladevorgänge wiederherstellen* findet ihn,
auch einen vor 5.2.1 verlorenen (@matttiaromano, #501).

### Neu in Version 5.2.0

**Der Trend des Verbrauchs über der Temperatur ist eine Kurve, und seine Zahlen kommen in Home
Assistant an.** Unter *Statistiken* war der Trend von *Verbrauch über der Außentemperatur* eine Gerade;
jetzt ist er eine Kurve, a·T³ + b·T² + c·T + d, nur zwischen der kältesten und der wärmsten Fahrt
gezeichnet. Unter dem Diagramm steht die Formel mit ihren vier Zahlen und ihrem r². Mit MQTT werden
dieselben Zahlen zu den Sensoren `Consumption Trend a`…`d`, bei einem Range Extender zusätzlich
`Fuel Trend a`…`d`, sodass eine Automatisierung aus einer vorhergesagten Temperatur einen Verbrauch
machen kann (@hristouzunovaz, D#498).

### Neu in Version 5.1.1

**Vor 3.10.6 aufgezeichnete Fahrten geben die Kilometer einer Funkstille zurück.** Bis 3.10.6 nahm eine
Fahrt, die nach einer Funkstille der Cloud begann, ihren Start aus dem letzten Messwert vor der Stille und
trug so die währenddessen gefahrenen Kilometer: Eine Fahrt von 1 km konnte 59 km zeigen. Beim ersten Start
schreibt 5.1.1 diese Fahrten ab dem Messwert neu, der sie eröffnet hat, und verschiebt die Kilometer nach
*Kilometer ohne Verbindung gemessen*, unter *Statistik* und über dem Kalender der *Fahrten*. Mit 3.10.6
oder später aufgezeichnete Fahrten ändern sich nicht (@adoewa, #497).

### Neu in Version 5.1.0

**Ein Fahrtenbuch auf der Wartungsseite.** Halten Sie mit Datum fest, was mit dem Auto passiert:
Reifenwechsel, Umbauten, Pannen, Schäden, jeweils mit einer Notiz und, wenn Sie wollen, den Kosten.
Lassen Sie den Kilometerstand leer, nimmt Mate den, den es an dem Tag gelesen hat. Auch ein Service des
offiziellen Plans bekommt Kosten (D#493, @DanielBrol).

**Sommer- und Winterreifen aus dem Fahrtenbuch.** Die Kilometer jedes Satzes beginnen an dem Tag, an dem
er laut seinem Eintrag montiert wurde: Der Wechsel kann jedes Jahr auf einen anderen Tag fallen, und Sie
können die Kilometer hinzufügen, die jeder Satz vor Mate gefahren ist. Die zwei festen Tage der 5.0.0
werden einmal zu einem Eintrag pro Wechsel, mit denselben Summen, und ihre Karte in den *Einstellungen*
entfällt (D#493).

**Die letzte Ladung auf 100 %.** Die Seite *Batteriezustand* zeigt die letzte Ladung, die bei 100 %
endete, ihren Tag, wie lange her und wo. Eine LFP-Batterie braucht ab und zu eine Ladung auf 100 %, damit
sich die Zellen ausgleichen und der Ladestand richtig gemessen wird; die Seite setzt keine eigene Grenze
(D#490, @Tommy73LMB05).

### Neu in Version 5.0.1

**Ein Befehl aus Home Assistant verliert die PIN des Autos nicht mehr.** Ein über MQTT gesendeter Befehl
konnte, während Mate gerade einen Messwert speicherte, ohne PIN abgehen und mit „Vehicle PIN is missing“
abgelehnt werden, und der Messwert dieses Moments ging verloren („Frame processing failed“). Der Poller
von Mate nutzt seine Datenbank jetzt aus nur einem Thread zur gleichen Zeit (@chengler, #495).

### Neu in Version 5.0.0

**Sommer- und Winterreifen, jeder Satz mit seinen eigenen Kilometern.** Aus, bis Sie es unter
*Einstellungen → 🛞 Sommer- und Winterreifen* einschalten. Wählen Sie den Tag, an dem die Winterreifen,
und den, an dem die Sommerreifen montiert werden; die Tage wiederholen sich jedes Jahr. Die Seite
*Wartung* zeigt dann den montierten Satz, die Kilometer dieser Saison und die Summe jedes Satzes, gezählt
aus dem Kilometerstand, den Mate bereits hat, vergangene Saisons eingeschlossen (D#493, @DanielBrol).

### Neu in Version 4.31.0

**Ein von der Leapmotor-App gekürztes Passwort wird benannt.** Die App kann nur die ersten 16 Zeichen eines
Passworts übernehmen, ohne Hinweis. Lehnt die Cloud ein längeres ab, sagt der Einrichtungsassistent, es mit
seinen ersten 16 Zeichen zu versuchen (#492, @arekm; #482).

**Die Zeilen der Übersicht schließen bündig.** Bei einem Auto, das einige Temperaturen nicht sendet, blieb
eine Zeile halb leer: ein T03 zeigte *Klima-Ziel* allein in der linken Hälfte (#491, @matttiaromano).

### Neu in Version 4.30.0

**Home Assistant stellt die Klima-Zieltemperatur ein.** Eine neue beschreibbare Zahl, *AC Target
Temperature* (18–32 °C), stellt die Zieltemperatur wie die Seite *Befehle* ein: Modus, Gebläse und
Umluft der Klimaanlage bleiben. Der Sensor *AC Target* bleibt, wie er war (#489, @michapr).

### Neu in Version 4.29.0

**Die Übersicht warnt bei einem Reifen.** Unter den Temperaturen auf der *Übersicht* nennt die Zeile
*Reifendruck* das Wort des schlechtesten Reifens: *Zu niedrig* oder *Zu hoch* in Rot, *Niedrig* oder *Hoch*
in Orange, *Normal* in Grün, nach derselben Regel wie die Reifen auf *Fahrzeug* (der eigene Alarm des Autos
oder unter 2,0 bar ist zu niedrig). Sie verlinkt auf *Fahrzeug*; beim Zeigen auf eine Warnung erscheinen
die Reifen (D#483, @michapr).

**Zwei Fahrten mit dem Auto ohne Empfang dazwischen bleiben zwei Einschaltvorgänge.** Ein Auto, das dort
parkt, wo es die Cloud nicht erreicht, verbindet die Fahrt davor und danach nicht mehr zu einer, sodass die
Fahrt vor *Mit offiziellen Daten umwandeln* nicht mehr zusammengeführt werden will (#487, @michapr).

**Das Diagnosepaket enthält die Ladewerte** der letzten 10 AC- und 10 DC-Ladungen und nennt die Uhr, auf
der jede seiner Zeiten steht (#485, @arekm).

### Neu in Version 4.28.0

**Der Druck jedes Reifens Tag für Tag.** Unter den Reifen auf *Fahrzeug* zeichnet das Diagramm
*Reifendruck pro Tag* den niedrigsten (durchgezogen) und höchsten (gestrichelt) Druck jedes Reifens an
jedem Tag, über 30 oder 90 Tage, darunter die Außentemperatur derselben Tage, wenn du sie eingeschaltet
hast. Zeigt man auf einen Tag, nennt jeder Reifen seinen niedrigsten – höchsten Wert. Ein Tag ohne Messung
ist eine Lücke. Die Historie beginnt mit diesem Update (D#483, @michapr).

**Der Kraftstoff eines Autos mit Range Extender in Home Assistant.** Drei MQTT-Sensoren: `Fuel Level` (%),
`Fuel Volume` (L) und `Fuel Range` (km). Ein leerer Tank zeigt 0; ein reines Elektroauto bekommt sie nicht
(#481, @michapr).

**Wann der Ladevorgang voraussichtlich endet.** In der Übersicht zeigt der Lade-Chip beim Zeigen oder
Antippen *Ende ca. 14:40*, die Uhrzeit, die *Ladevorgänge* unter *Restzeit* zeigt, wo jetzt ebenfalls
*Ende ca.* steht. Von @arekm (#484).

### Neu in Version 4.27.1

**Eine Seite, die sich selbst neu lädt, lässt stehen, was du eingetippt hast.** Was eingetippt und nicht
gespeichert ist, eine Notiz oder ein Wert, hält das Neuladen der Seite jetzt auf, bis du es speicherst oder
zurücknimmst (*Abbrechen*, wo es das gibt): Eine Fahrtnotiz, eingetippt und mit einem Klick daneben
verlassen, war beim nächsten Neuladen weg. Von @arekm (#479).

**Das Ende eines Ladevorgangs lädt *Ladevorgänge* neu, wenn du die Seite nicht benutzt.** Bisher lud sie
sofort neu, egal was du gerade tatst, und sprang nach oben. Jetzt wartet sie wie *Fahrten* am Ende einer
Fahrt, behält deine Position und zeigt auch einen Ladevorgang, auf den zwischen zwei Aktualisierungen der
nächste folgte (#479).

**Ein von Hand eingegebener Ladevorgang braucht ein Datum, das Mate lesen kann.** Das Datumsfeld eines
Browsers nimmt ein Jahr mit fünf Ziffern an: Ein vergangener Ladevorgang mit dem Jahr 72026 wurde
gespeichert, blieb für immer der *Letzte Ladevorgang* der Übersicht, mit SoC 0% → 0%, und war auf der Seite
*Ladevorgänge* nicht zu finden. Jetzt lehnt Mate ein Datum ab, das es nicht lesen kann, die Übersicht zeigt
„—“ für einen SoC, den der Ladevorgang nicht trägt, und ein bereits so gespeicherter Ladevorgang steht über
dem Kalender von *Ladevorgänge*, um sein Datum mit ✏️ *Bearbeiten* zu korrigieren oder ihn zu löschen
(@ebagnoli, #451).

### Neu in Version 4.27.0

**Die laufende Fahrt steht live auf der Seite Fahrten.** Während das Auto fährt, zeigt *Fahrten* oben
*🚗 Fahrt*: LIVE oder das Alter der letzten Messung, wann die Fahrt begann, die bisher gefahrene Strecke,
den Ladestand am Start und jetzt sowie das Diagramm *Fahrtdaten*, alle 30 Sekunden aktualisiert. Endet die
Fahrt, lädt die Seite einmal neu, um sie unter den Fahrten zu zeigen, wenn du sie gerade nicht benutzt, und
behält deine Position. Von @arekm (#477).

**Eine Seite, die sich selbst neu lädt, behält deine Position.** *Batteriezustand*, eine Fahrt und die
anderen Seiten, die sich alle 30 Sekunden selbst neu laden, kehren dorthin zurück, wo du gelesen hast, auch
wenn ein Block der Seite einen Moment später ankommt (#476).

### Neu in Version 4.26.0

**Der „←“ führt dorthin zurück, woher du kommst.** In Home Assistant gibt es keine Zurück-Taste, also ist
der „←“ oben auf einer Seite der Rückweg. Eine Fahrt, die aus den *Letzten Fahrten* der Übersicht, aus
*Ähnliche Fahrten* oder aus einer Suche in Fahrten geöffnet wird, hat jetzt „← Übersicht“, „← Ähnliche
Fahrten“ oder „← Fahrten“ und führt dorthin zurück, mit der Zeile der Fahrt im Bild. Ein Ladevorgang, der
aus einer Fahrt geöffnet wird (⚡ ▸ *Ladevorgang ansehen →*), führt zur Fahrt zurück, und einer, der von
einem Ladeort auf der Karte geöffnet wird, zur Karte mit demselben Mittelpunkt und Zoom. Die Pfeile ‹ ›
behalten den Rückweg, und die Karte behält ihre Ansicht beim Neuladen. Von @arekm (#473, #474).

**Eine Suche in Fahrten bleibt in der Adresse.** Beim Neuladen erscheint dieselbe Suche, und in Fahrten und
Ladevorgänge öffnet *Zurück zum Kalender* den Monat, den der Kalender zeigte, nicht den, mit dem die Seite
geöffnet wurde.

**Jedes Auto hat seine SoH-Referenz.** Mit zwei Autos wurde die Batteriegesundheit beider an einer einzigen
Referenz gemessen, und sie für ein Auto zu setzen änderte auch die des anderen (#472). Öffne *Einstellungen
→ Batterie* mit jedem Auto ausgewählt und prüfe seine *SoH-Referenz*.

### Neu in Version 4.25.0

**Eine Sicherheitsversion: bitte aktualisieren.** Eine Webseite einer anderen Website konnte ein Mate ohne
Passwort steuern, die Türen eingeschlossen. Ohne Passwort antwortet Mate jetzt nur auf die Namen eines
Heimnetzes: eine IP-Adresse, `localhost`, einen Namen ohne Punkt, `.local`, `.lan`, `.home`, `.home.arpa`,
`.internal`. Wenn Sie es über einen öffentlichen Namen öffnen (einen DuckDNS-Namen, einen Tailscale-Namen
`*.ts.net`, einen Reverse Proxy, der seinen öffentlichen Namen weitergibt), legen Sie unter
*Einstellungen → Zugang* ein Passwort fest, indem Sie Mate über seine Adresse im Netz öffnen, oder tragen Sie
den Namen in `MATE_ALLOWED_HOSTS` ein (siehe `.env.example`).

**Außerdem in dieser Version.** Mit Passwort melden Sie sich nach dem Update einmal neu an, und eine
Passwortänderung meldet alle anderen ab. Das Home-Assistant-Token geht an einen öffentlichen Namen nur über
eine geprüfte Verbindung. Als Add-on bleibt das Panel unverändert; Port 4000, falls Sie ihn geöffnet haben,
lehnt Formulare und Frames anderer Websites ab. Die Desktop-App braucht für diese Version MateDesktop 1.2.3;
1.2.2 bittet darum, eine neuere App herunterzuladen.

### Neu in Version 4.24.0

**Tschechisch.** Mate spricht Tschechisch: *Einstellungen → Sprache → Čeština* (danke an @petrw1).

**Ein Schalter für das Höhenprofil.** *Einstellungen → Fahrt-Standardwerte → Höhenprofil und Temperatur der
Fahrt*: Ohne Haken schickt Mate die GPS-Spur einer beendeten Fahrt nicht mehr von selbst an Open-Meteo. Die
Schaltfläche **Höhenprofil berechnen** auf der Seite einer Fahrt schlägt diese Fahrt weiterhin auf Wunsch nach.

**Ein geparktes Auto bleibt, wo es steht.** Ein geparktes Auto westlich von Greenwich oder südlich des Äquators
springt nicht mehr an den gespiegelten Punkt, wenn seine GPS-Werte das Minuszeichen verlieren. Die *Location*
in Home Assistant behält die letzte Position, wenn das Auto keine hat, und ein Auto, das keinen Reifendruck
sendet, zeigt ihn als unbekannt statt 0 bar.

**Laden, in der richtigen Richtung gelesen.** Ein angestecktes Auto, das seine Klimaanlage aus der Batterie
versorgt, gilt nicht mehr als ladend, und eine Ladung, die das Auto pausiert, bleibt eine Ladung.

### Neu in Version 4.23.0

**Die Karte zeigt, wo das Auto ist.** Auf der Karte zeigt eine Markierung jetzt die letzte bekannte
Position des Autos, wie in der Übersicht, und folgt dem Auto, solange die Seite offen ist; der
Kartenausschnitt bleibt, wo Sie ihn hingelegt haben. Zum Ausblenden entfernen Sie den Haken bei *Letzte
bekannte Position* in der Zeile unter der Karte: Die Seite merkt sich Ihre Wahl.

### Neu in Version 4.22.0

**Die letzten Fahrten sind die Zeilen von Fahrten.** In der Übersicht zeigt *Letzte Fahrten* jede Fahrt
jetzt als ihre Zeile unter Fahrten, ohne die Route: wo sie begann und endete, die Batterie davor und
danach, die verbrauchte Energie und woher diese Zahl stammt (zum Beispiel *Vom Auto gemessen*). Die
Übersicht nennt keine Kosten; die Listen unter Fahrten schon. Unter Fahrten gibt jede Zeile jetzt ihre kWh
zwischen Strecke und Verbrauch an, und eine Zeile neben der Seitenleiste zeigt Start- und Zielort
vollständig; ein Ort, der noch abgeschnitten ist, zeigt seinen vollen Namen, wenn du mit der Maus darüberfährst.

### Neu in Version 4.21.0

**Kostenlose Ladevorgänge haben ihr eigenes Segment in Zuhause / Öffentlich.** Unter Ladevorgänge zählte ein
Ladevorgang vom Typ **Gratis** als Öffentlich; jetzt hat er ein eigenes limettengrünes Segment und eine
Kachel **🆓 Gratis**, die nur erscheint, wenn es einen gibt. Ein Heimladevorgang, den du als gratis
markiert hast (zum Beispiel Solarstrom), bleibt unter Zuhause. Die Legende beider Ringe ist kompakter:
jede Art zeigt ihre Ladevorgänge und ihren Namen, darunter die kWh und den Anteil.

### Neu in Version 4.20.0

**Fahrten zeigt die verbrauchte Energie.** Eine fünfte Kachel unter Fahrten zeigt die Energie, die alle
deine Fahrten verbraucht haben, dieselbe Zahl wie *Verbrauchte Energie* in der Statistik; auch die
Überschrift eines Tages, der Monatsstreifen und die Summe einer Suche zeigen ihre kWh. Die Energiekarte
zeigt neben Strecke und Durchschnitt den *Gesamtverbrauch* des Autos; die beiden können leicht abweichen,
weil die Cloud nach Datum zählt und Mate nach den aufgezeichneten Fahrten. Monate und Jahre der Statistik
ergeben jetzt genau die *Verbrauchte Energie*.

### Neu in Version 4.19.0

**Das Gebläse hat so viele Stufen wie das Auto.** Die Cloud teilt Mate mit, wie viele Gebläsestufen
die Fernklimatisierung jedes Autos hat. Bei einem Auto mit mehr als sieben, etwa einem B10 mit neun, zeigt
die Fahrzeugseite „x / 9", der Gebläseregler unter Befehle reicht von 1 bis 9, und die Zahl *Fan Level* in
Home Assistant geht bis 9. Andere Autos behalten 1 bis 7.

**Die Rekuperation einer Fahrt zählt die Zeit, für die jede Messung steht.** Jede Messung beim Bremsen
zählt jetzt für die Zeit seit der vorherigen Messung des Autos, nicht für das Abfrageintervall; neue
Fahrten zeigen daher mehr Rekuperation als bisher. Bereits erfasste Fahrten behalten ihren Wert.

### Neu in Version 4.18.1

**Der Location-Tracker in Home Assistant folgt der Zone des Autos.** Der device_tracker
`Location`, den Mate über MQTT veröffentlicht, zeigte `home`, sobald das Auto eine Position sendete,
wo immer es war. Jetzt zeigt er die Zone der Koordinaten des Autos: `home`, `not_home` oder den Namen
einer anderen Zone; ohne GPS zeigt er `not_home`. Eine Automation, die damit prüfte, ob das Auto zu
Hause ist, sieht das Auto jetzt wegfahren.

### Neu in Version 4.18.0

**Jedes Auto hat seine eigene Bedien-PIN.** Unter *Einstellungen → Fahrzeug* heißt das Formular
„Bedien-PIN dieses Autos", mit dem Modell und dem Ende der FIN; bei zwei Autos wählt man zuerst das
Auto („Alle Autos" gibt es nicht mehr). Die dort eingegebene PIN ist die, die Befehle verwenden: bei
einem einzigen Auto konnte sie dort gespeichert werden, wo Befehle sie nicht lasen. Eine von einer
früheren Version gespeicherte PIN wird beim Start von Mate zur PIN des Autos. Ein Befehl an ein Auto
ohne PIN wird nicht gesendet, und die Seite sagt, sie unter Einstellungen → Fahrzeug einzugeben. Wird
ein Befehl nach dem Update wegen einer falschen PIN abgelehnt, geben Sie die PIN dort noch einmal ein.

### Neu in Version 4.17.0

**Das Ladefeld zeigt, wann der Ladevorgang endet.** Auf der Seite *Ladevorgänge* zeigt *Ladestatus*
unter der Restzeit die Uhrzeit, zu der der Ladevorgang endet, z. B. „Ende ca. 14:30", mit dem Tag, wenn
er an einem anderen endet. Gezählt wird ab dem Zeitpunkt, an dem das Auto die Restminuten gemessen hat,
daher verschiebt ein einige Minuten alter Messwert sie nicht.

### Neu in Version 4.16.3

**Eine umgezogene Wallbox wird wiedergefunden.** Mate lernt aus den gemessenen Ladevorgängen, wo Ihre
Wallbox steht, und ordnet den Wallbox-Zähler nur Ladevorgängen dort zu. Nach einem Umzug blieben die
Ladevorgänge zu Hause ohne ihn. Jetzt liest ein Ladevorgang abseits dieses Ortes den Zähler trotzdem und
behält ihn, wenn der Zähler mit dem Auto gestiegen ist (mehr als 2 kWh, nie stehend, während das Auto lud);
diese Ladevorgänge verlegen den Ort an Ihr neues Zuhause. Vor dieser Version erfasste Ladevorgänge
ändern sich nicht.

### Neu in Version 4.16.2

**Die Karte nimmt den Bildschirm ein, auf dem sie ist.** Die Karte der Seite *Karte* nimmt jetzt die
ganze Breite der Seite ein und endet dort, wo die Zeile darunter mit *Angezeigte Fahrten* und *Angezeigte
Stationen* noch auf den Bildschirm passt: größer auf einem großen Monitor, kleiner auf einem Laptop,
mindestens 400 px. Sie folgt dem Fenster, wenn Sie es in der Größe ändern.

### Neu in Version 4.16.1

**Ein T03 zeigt sein Ladeziel.** Bei einem T03 blieb die Karte *Ziel der geplanten Ladung* auf der Seite
Ladevorgänge direkt nach dem Speichern leer, und das *Charge Limit* in Home Assistant blieb unbekannt: der
Status des Autos enthält es nicht. Mate liest es jetzt aus dem Ladeplan des Autos, der es enthält.

### Neu in Version 4.16.0

**Die Karte der Übersicht zeichnet die letzte Fahrt von heute.** Unter dem Punkt des Autos zeichnet die
Karte *Letzte bekannte Position* jetzt die Strecke der letzten Fahrt: die laufende, während Sie fahren, und
die heute beendete für den Rest des Tages. Die Linien sind die der Fahrtseite. Nach Mitternacht ist die
Karte wieder leer.

**Befehle werden nicht mehr abgelehnt, weil die Uhr des Computers ein paar Sekunden nachgeht.** Vor einem
Befehl prüft Mate die Zeit der letzten Abfrage des Autos und lehnte eine ab, die nach der Uhr des Computers
lag (*Command not sent: state_timestamp_invalid*). Eine Abfrage bis zu einer Minute voraus gilt jetzt als
aktuell.

### Neu in Version 4.15.12

**Beim T03 sagt die Karte des Ladeziels, was sie ist.** Die Karte *Ziel der geplanten Ladung* auf der
Seite Ladevorgänge sagte, ihr Wert sei nicht das obere Limit der Auto-App. Beim T03 ist er es: Ein
Besitzer hat über die Karte 92 % und dann 90 % eingestellt, und die offizielle App zeigte beide als oberes
Ladelimit. Bei einem Auto mit der einfachen Ladeplanung, etwa dem T03, sagt die Karte das jetzt.

### Neu in Version 4.15.11

**Der Kilometerstand über MQTT fällt nicht mehr auf 0 km.** Wenn eine Abfrage des Autos keinen
Kilometerstand enthält, wie manche beim T03, veröffentlichte Mate 0 km über MQTT (der
Kilometerstand-Sensor in Home Assistant) und schickte 0 km an ABRP. Eine solche Abfrage veröffentlicht
jetzt nichts für den Kilometerstand: Der Sensor behält den letzten Wert, wie es die Reichweite schon tat,
und ABRP bekommt keinen Kilometerstand.

### Neu in Version 4.15.10

**Der Batteriezustand liest eine fehlende Temperatur nicht mehr als 0 °C.** Bei einem Auto, das seine
Batterietemperatur nicht sendet, etwa dem T03, speicherte eine Abfrage der Weboberfläche während eines
Ladevorgangs 0 °C, und der *Batteriezustand* ließ den Ladevorgang als kalt geladen weg. Eine fehlende
Temperatur bleibt jetzt leer, und die bereits gespeicherten 0 °C eines solchen Autos gelten nicht mehr als
Messwerte.

### Neu in Version 4.15.9

**Der Batteriezustand zählt die Ladevorgänge eines T03.** Der T03 meldet seinen Ladestand in ganzen
Prozentpunkten, und die Seite *Batteriezustand* hielt jeden Punkt, den er beim AC-Laden gewann, für eine
Neukalibrierung der Batterie und ließ den Ladevorgang weg: Die Seite blieb ohne Wert. Jetzt ist ein Punkt
nach dem anderen ein normaler Anstieg; ein echter Sprung lässt einen Ladevorgang weiterhin weg. Auch
bereits aufgezeichnete Ladevorgänge zählen.

### Neu in Version 4.15.8

**Der Einrichtungsassistent bietet die Range-Extender-Pakete an.** Ein C10 oder B10 mit Range-Extender
kann im Einrichtungsassistenten unter *Batteriepaket* sein Paket wählen (*28.4 kWh — REEV* oder
*18.8 kWh — REEV*). Bisher ließ die offizielle Version diese Pakete aus der Liste weg.

**Das Diagnosepaket zeigt, was die Cloud geantwortet hat.** Mit angehakter *Systeminfo* enthält die Datei
aus *Einstellungen → Diagnose → Diagnose herunterladen* einen Abschnitt mit den Antworten der Cloud auf
Mates letzte Anfragen: wie viele pro Endpunkt, und jede Anmeldung, Erneuerung und abgelehnte Antwort mit
ihrer Uhrzeit. Er enthält keine Parameter, keine FIN und keine Tokens.

### Neu in Version 4.15.7

**Der Batteriezustand zählt einen zusammengeführten Ladevorgang ganz.** Ein Ladevorgang, den das Auto in
Teilen gemeldet hat und der zu einer Sitzung zusammengeführt wurde (von Mate nach einer kurzen Pause oder
von Hand mit *Mit vorherigem zusammenführen* auf der Seite *Ladevorgänge*), liefert der Seite
*Batteriezustand* jetzt die Energie aller Teile. Bisher zählte nur der erste Teil: Der Ladevorgang fehlte
im Diagramm oder ergab eine Kapazität aus nur einem Teil der Sitzung.

### Neu in Version 4.15.6

**Der MQTT-Stecker-Sensor folgt dem Kabel.** Mit MQTT ist der Sensor *Plug Connected* (und für EVCC
`evcc/plugged`) jetzt immer dann an, wenn die Übersicht das Kabel zeigt: auch nach einem beendeten
Ladevorgang oder während ein Ladevorgang auf seinen Zeitplan wartet, mit dem Kabel noch eingesteckt.
Bisher folgte er nur der Ladesitzung und ging bei noch eingestecktem Kabel aus.

**Das Fahrzeugbild erscheint sofort.** Während das Auto lädt, zeigt die Übersicht sofort das Auto mit
seinem Kabel und setzt die Ladeanimation ein, sobald sie bereit ist, statt einige Sekunden eine leere
Karte. Nach einem Neustart von Mate wartet auch das erste Bild nicht mehr auf einen Download.

### Neu in Version 4.15.5

**Batteriezustand behält Ihre Ansichten.** Die Seite aktualisiert sich weiterhin selbst, wenn sie offen
bleibt, und jetzt kommen die auf ihren beiden Diagrammen gewählten Ansichten (*Distanz*, *% verloren*,
*pro Datum*) mit ihr zurück: Sie stehen in der Adresse der Seite, so wie ein Kalender seinen Monat hält.

**Das Diagramm eines laufenden Ladevorgangs flackert nicht mehr.** Bei jeder Aktualisierung, alle
30 Sekunden, war die Karte kurz ohne Diagramm und die Seite darunter sprang; jetzt nimmt das neue
Diagramm den Platz des alten ein.

**Die Außentemperatur nach einem Neustart.** Lehnt Open-Meteo die erste Abfrage nach einem Neustart von
Mate ab, behält Mate den Wert der letzten Position des Autos, wenn er jünger als 20 Minuten ist, statt
bis zu 20 Minuten ohne Wert zu bleiben.

### Neu in Version 4.15.4

**Die Außentemperatur ohne GPS.** Sendet die Cloud für ein stehendes Auto keine GPS-Position, fragt
Mate die Außentemperatur an der letzten bekannten Position des Autos ab, solange sich der
Kilometerstand seitdem nicht geändert hat. Bisher blieb der Wert stehen, und nach einem Neustart von
Mate fehlte er.

### Neu in Version 4.15.3

**Die Wallbox-Linie bleibt beim Ladevorgang.** Mit aktivierter Wallbox und eingerichtetem Home
Assistant speichert Mate jetzt die Messwerte der Wallbox zu jedem Ladevorgang zu Hause. Die grüne Linie
*Wallbox (AC)* im Diagramm verschwindet daher nicht mehr, wenn Home Assistant seinen Verlauf löscht,
und das Diagramm öffnet sich schneller. Einmalig nach dem Update werden die Linien früherer
Ladevorgänge aus dem übernommen, was Home Assistant noch gespeichert hat (#419, @arekm).

**Ein Helper für eigene kWh in Wh.** Mit der Preisart *Eigene kWh (Home Assistant)* wird ein
Home-Assistant-Helper, der Wh meldet, jetzt in kWh abgerechnet (#419).

**Uhrzeiten der Diagramme auf dem Handy.** Auf dem Handy überlappen sich die Uhrzeiten unter dem
Diagramm eines Ladevorgangs oder einer Fahrt nicht mehr.

### Neu in Version 4.15.2

**Das Diagramm eines Ladevorgangs kommt mit dem Öffnen der Zeile.** Im Kalender Ladevorgänge wird das
Diagramm eines Ladevorgangs angefordert, sobald Sie seine Zeile öffnen, auch auf dem Handy, wo es unter
dem Bildschirmrand liegt, und es zeichnet höchstens einen Messwert pro Pixel seiner Breite, sodass ein
nächtlicher Ladevorgang um ein Mehrfaches schneller erscheint. Gezeichnet werden echte Messwerte, und
eine Pause unterbricht die Linie weiterhin (#417, @arekm).

**Eine geöffnete Zeile kommt in Sicht.** Eine Ladezeile, die Sie am unteren Bildschirmrand öffnen,
scrollt jetzt, sobald ihr Diagramm gezeichnet ist, gerade so weit nach oben, dass sie ganz zu sehen ist,
oder bis zu ihrem Anfang, wenn sie höher als der Bildschirm ist. Mit *Alle aufklappen* geöffnete Zeilen
bleiben, wo sie sind (#418, @arekm).

### Neu in Version 4.15.1

**Ein Ladevorgang endet, wenn keine Energie mehr fließt.** Nach dem Laden hält das Auto bei
eingestecktem Kabel seine Ladesitzung noch eine Weile offen. Mate beendet den Ladevorgang jetzt, wenn
keine Energie mehr fließt, sodass Endzeit und Dauer die des eigentlichen Ladens sind; sobald der Akku das
im Auto eingestellte Ladelimit erreicht hat, zeigt die Übersicht *Laden abgeschlossen* statt *Lädt*
(#414, @arekm).

**Eine Zeile, die an einem anderen Tag endet, sagt an welchem.** In den Kalendern Ladevorgänge und
Fahrten zeigt ein Ladevorgang oder eine Fahrt, die am Tag nach dem Beginn endet, diesen Tag vor der
Endzeit, zum Beispiel „23:05 → 09 Okt 06:40" (#415, @arekm).

### Neu in Version 4.15.0

**Ein Ladevorgang liest sich wie eine Fahrt.** Im Kalender der Ladevorgänge ist jeder Ladevorgang jetzt
eine Zeile, daneben ein kleines Bild seiner Kurve; ein Klick öffnet sie darunter, mit der Energie, der
Batterietemperatur, der Außentemperatur und der durchschnittlichen Leistung, dem Diagramm, der Notiz und
den Aktionen. *Alle aufklappen* öffnet alle Zeilen des Tages. Mit Umschalt-Klick, Ziehen oder Gedrückthalten
eines Tages öffnest du mehrere Tage zugleich, mit den Summen des Zeitraums und jedes Tages (#412, @arekm).

**Die Leistung einer langsamen Ladung.** *Ladestatus* auf der Seite Ladevorgänge und die laufende Ladung
in der Übersicht zeigen jetzt auch die Leistung einer Ladung unter 3 A, was bei einem C10 mit etwa 720 V eine
Ladung zu Hause unter etwa 2,2 kW ist: vorher stand dort 0,00 kW (#409).

**Ein hier gespeicherter Zeitplan erscheint sofort.** Nachdem du auf der Seite *Planung* ein Ladefenster
gespeichert und das Auto es bestätigt hat, zeigt die Übersicht sofort das neue Fenster, statt bis zu 30
Minuten lang das alte (#395).

### Neu in Version 4.14.2

**Ein abgelehntes Passwort wird beim Namen genannt.** Wenn Leapmotor die E-Mail und das Passwort ablehnt,
die du Mate gegeben hast, sagt die Übersicht jetzt „das Passwort wurde abgelehnt“ und verweist auf das
Leapmotor-Konto in den Einstellungen, und Mate wartet eine Stunde, bevor es dasselbe Passwort erneut
versucht, statt alle 5 Minuten (#411). Ein Passwort, das du in den Einstellungen änderst, wird sofort
versucht.

### Neu in Version 4.14.1

**Eine Messung bleibt bei ihrem Auto.** Bei einem Konto mit zwei Autos konnte eine Messung, die Mate
nach einem Befehl oder mit der Schaltfläche 🔄 Aktualisieren abrief, beim anderen Auto landen, wenn du in
der Seitenleiste das Auto gewechselt hast, während die Cloud antwortete: Dieses Auto zeigte dann einen
Tag mit Tausenden Kilometern und einen Standby-Verlust, den es nie hatte. Die Messung wird jetzt immer
bei dem Auto gespeichert, von dem sie stammt (#338). Eine Zeile, die schon beim falschen Auto liegt,
bleibt, wo sie ist.

### Neu in Version 4.14.0

**Mate schreibt die Notiz eines Ladevorgangs nicht mehr selbst.** Bisher schrieb Mate mit den
Standardeinstellungen auf jeden Ladevorgang, den es abschloss, eine Notiz — die Adresse, die Uhrzeiten,
die Temperaturen — und schickte, um die Adresse zu finden, die Position jedes Ladevorgangs außerhalb des
Zuhauses an OpenStreetMap, auch bei ausgeschalteter Adresssuche. Beides hört auf: Die Notiz gehört Ihnen,
wie die einer Fahrt seit 4.13.0, und vorher geschriebene Notizen bleiben, wie sie sind. Die Uhrzeiten
stehen in der Überschrift des Ladevorgangs, die Temperaturen in seinem Diagramm und die Adresse in seiner
📍-Zeile. Ein Ladevorgang, der dort noch keine Adresse hat, etwa ein älterer, hat **🧭** neben 📍: Es
fragt sofort den unter *Einstellungen → Adresssuche* gewählten Dienst, auch bei ausgeschaltetem Schalter,
und zeichnet die Zeile neu; kommt keine Adresse, sagt eine Zeile darunter, warum. *Notiz von selbst
schreiben* verschwindet aus dieser Karte. Auch das 🧭 einer Fahrt sagt jetzt, warum keine Adresse kam:
Der Dienst hat dort nichts, oder woran die Anfrage scheiterte. Von @arekm (#406).

**Mate in Home Assistant aus einer Docker-Installation.** Mit hass_ingress im Standardmodus `ingress`
tragen Sie in `MATE_FRAME_ANCESTORS` die Adresse ein, mit der Sie Home Assistant öffnen. Die README
erklärt jetzt, was ein Mate-Passwort in einem Frame bewirkt (#407).

### Neu in Version 4.13.1

**Jeder Ladevorgang zeigt, wo er stattfand.** Neben 📍 zeigt ein Ladevorgang die Ladestation mit ihrer
Adresse dahinter; ohne Ladestation Ihren Ladeort dort, mit „(Ladeort)“, oder die Adresse — auch für einen
Ladevorgang zu Hause. Die Adressen kommen aus derselben Suche wie die der Fahrten, sodass ein Ladevorgang
dort, wo schon eine Fahrt endete, keine Anfrage kostet; der Schalter unter *Einstellungen → Adresssuche*,
jetzt **Adressen von Fahrten und Ladevorgängen nachschlagen** genannt, gilt für beide. Ladevorgänge, die
älter als drei Tage sind, werden nicht von selbst nachgeschlagen. Die Suche unter Ladevorgänge und unter
Ereignisse findet einen Ladevorgang über seine Adresse, seinen Ort oder seine Postleitzahl, und die
Ladevorgänge-CSV erhält `place` und `address`. Bei einer zusammengeführten Fahrt, deren letztes Stück in
den letzten drei Tagen endete, wird jetzt auch der Start nachgeschlagen, wenn das erste Stück früher
endete. Von @arekm (#405).

### Neu in Version 4.13.0

**Fahrten zeigen, wo sie begonnen und geendet haben.** Die Zeile einer Fahrt lautet „A → B“, die
*Fahrtübersicht* auf ihrer Seite nennt beide Enden, ebenso die Zeilen für Beginn und Ende der Fahrt
unter Ereignisse. Ein Ende innerhalb eines Ihrer Ladeorte zeigt dessen Namen mit „(Ladeort)“; sonst ist
es die Adresse. Mate schlägt die Adressen kurz nach dem Ende einer Fahrt nach, mit dem Dienst aus
*Einstellungen → Adresssuche*; der neue Schalter **Start und Ziel von Fahrten nachschlagen** dort
schaltet das ab, und nach dem Update steht er so, wie **Notiz von selbst schreiben** stand. Fahrten, die
älter als drei Tage sind, werden nicht von selbst nachgeschlagen: 🧭 neben einer fehlenden Adresse in
der *Fahrtübersicht* schlägt diese Fahrt sofort nach. Die Suche findet eine Fahrt über jedes ihrer
beiden Enden, und die Fahrten-CSV erhält `start_place` und `end_place`. Mate schreibt die Notiz einer
Fahrt nicht mehr von selbst — **Notiz von selbst schreiben** gilt jetzt nur noch für Ladevorgänge — und
die zuvor geschriebenen Notizen bleiben, wie sie sind. Von @arekm (#404).

### Neu in Version 4.12.1

**Beim Neuladen bleiben Sie im Monat, den Sie gerade ansehen.** In den Kalendern Fahrten,
Ladevorgänge, Wallbox und Tankvorgänge steht der angezeigte Monat in der Adresse der Seite (zum Beispiel
`?month=2026-09`), sodass ein Neuladen — Ihres oder das, das die Seite von selbst macht — zu diesem
Monat zurückkehrt, mit dem Tag oder Zeitraum, den Sie geöffnet hatten; bisher ging es immer zum
aktuellen Monat zurück. Die Zurück-Taste des Browsers nach dem Öffnen einer Fahrt tut dasselbe. **Zu
heute springen** nimmt den Monat wieder aus der Adresse. Wenn ein Ladevorgang endet, lädt sich die Seite
Ladevorgänge von selbst neu und bleibt jetzt im Monat, den Sie ansehen: Der neue Ladevorgang liegt im
aktuellen Monat, einen Klick auf **Zu heute springen** entfernt. Bei den Tankvorgängen zeichnet ein
hinzugefügter oder gelöschter Tankvorgang den angezeigten Monat neu, nicht mehr den aktuellen. Von
@arekm (#403).

### Neu in Version 4.12.0

**Mehrere Tage auf einmal im Fahrten-Kalender.** Eine Woche, ein Wochenende oder ein Urlaub öffnet sich
mit einer einzigen Geste: am Computer per **Umschalt-Klick** auf einen zweiten Tag oder durch **Ziehen**
der Maus über die Tage; auf dem Handy einen Tag **gedrückt halten** — ein gestrichelter Rahmen markiert
ihn — und dann den letzten **antippen**. Die Schublade öffnet sich mit einer Überschrift für den ganzen
Zeitraum — Akku, Fahrzeit, Kilometer und die übrigen Zahlen eines Tages — und darunter jeder Tag mit
Fahrten, der neueste zuerst, mit seiner eigenen Überschrift. Ein Zeitraum bleibt im angezeigten Monat.
Das Datum eines Tages unter dem Zeitraum öffnet diesen Tag allein, mit seiner 🔗-Schaltfläche zum
Zusammenführen von Fahrten, die ein Zeitraum nicht hat. Die anderen Kalender öffnen weiterhin einen
Tag pro Klick. Eine Zeile unter dem Fahrten-Kalender nennt die drei Gesten. Von @arekm (#402).

Hat das Auto zwischen der ersten und der letzten Fahrt geladen — über ein paar Tage fast immer —, liest
sich der Akku des Zeitraums wie der eines Tages mit einer Ladung: was die Fahrten verbraucht und was die
Ladungen hinzugefügt haben, und jede der beiden Zahlen sagt, was sie zählt, wenn Sie mit dem Zeiger
darauf bleiben oder sie antippen. Die Zahl des Zeitraums muss daher nicht der Summe seiner Tage
entsprechen: Ein Tag ohne Ladung reicht von seinem ersten bis zu seinem letzten Messwert und zählt auch,
was das Auto zwischen seinen Fahrten im Stand verloren hat.

**Die Schublade zeigt den zuletzt gewählten Tag.** Zwei schnell nacheinander gewählte Tage schickten
zwei Anfragen nebeneinander, und eine langsame Antwort für den ersten Tag konnte die Schublade unter dem
Rahmen des zweiten füllen — in allen vier Kalendern. Jetzt ersetzt eine neue Wahl die Anfrage, die noch
unterwegs ist, und der Streifen **Erneut versuchen** eines nicht geladenen Tages verschwindet, sobald Sie
einen anderen anfordern. Von @arekm (#402).

### Neu in Version 4.11.2

**Die Sonnenblende trägt in jeder Sprache den Namen der offiziellen App.** Die Seiten nannten sie
„Panoramadach“ auf den Kacheln Fahrzeug und Befehle, „Dachrollo“ in den Bestätigungen, „Sonnenrollo“
in den Ereignissen und „Sonnenschutz“ im Hinweis während der Fahrt. Auf Deutsch heißt sie jetzt
überall **Sonnenblende**: auf den Kacheln, in den Bestätigungen („Sonnenblende öffnen?“) und in den
Ereignissen („Sonnenblende zu 40 % offen“). Auch die anderen Sprachen übernehmen die Namen der App
(#391). In Home Assistant ändert sich nichts.

### Neu in Version 4.11.1

**Auf Italienisch heißt das Sonnenrollo jetzt „Parasole".** Die italienischen Seiten nannten es auf
drei Arten: „Tetto panoramico" auf den Kacheln Fahrzeug und Befehle, „tendina" in den Ereignissen
und den Bestätigungen, und „parasole" im Hinweis während der Fahrt. Jetzt heißt es überall
„Parasole", wie in der offiziellen App. Auf Deutsch und in Home Assistant ändert sich nichts.

### Neu in Version 4.11.0

**Der T03 bekommt seine Fenster unter Befehle zurück.** Seit 4.0.0 suchte Mate nach dem Fenstercode,
den der B10 und der C10 melden, und ein T03 meldet einen anderen: Auf einem T03 versteckte die Kachel
**Fenster** unter Befehle ihre Schaltfläche **Öffnen** / **Schließen**, und der verbliebene
Schieberegler antwortete *„Command not sent"*. Jetzt genügt einer der beiden Codes, und ein T03 bekommt
die Position auf seiner eigenen Skala von 0 bis 100. Noch nicht an einem T03 ausprobiert (#400). Wo das
Auto selbst die Fenster nicht erlaubt, verschwindet der Schieberegler jetzt zusammen mit der
Schaltfläche.

**Mate startet auf einem freigegebenen NAS-Ordner.** Seit 4.0.0 hielt ein Datenordner, der keine
Dateiberechtigungen behält — wie es der freigegebene Ordner eines NAS mit eigenen Zugriffsregeln sein
kann —, Mate beim Start mit *„Private directory permissions required"* an. Jetzt startet Mate dort und
schreibt einmal ins Log, dass die Berechtigungen dieses Ordners entscheiden, wer die Kontodateien lesen
kann. Auf einem gewöhnlichen Datenträger wird ein für alle offener Datenordner weiterhin abgelehnt
(#401).

**Das Sonnenrollo in Prozent.** Die Dach-Kachel auf der Seite Fahrzeug und die Sonnenrollo-Kachel unter
Befehle zeigen, wie weit das Sonnenrollo offen ist; auf halbem Weg angehalten, bietet die Kachel unter
Befehle sowohl **Öffnen** als auch **Schließen** an, die beiden Positionen, die das Auto ausführt. Die
Seite Ereignisse zeigt, wo es angehalten hat, und Home Assistant bekommt einen Sensor **Sunshade
Position** in %. Von @arekm (#391).

**Eine kurze Fahrt, die die Cloud mit 0,0 kWh liest, behält diesen Wert.** Mate hielt diese Antwort für
ein Fehlen, fragte sechs Stunden lang erneut und ließ die Fahrt ohne Energie. Zeigte der Akku an beiden
Enden denselben Wert, behält die Fahrt jetzt 0,0 kWh und zählt in den Durchschnitten; bei einer Fahrt,
bei der der Akku gesunken ist oder nicht gelesen wurde, bleibt eine Null keine Antwort. Von @arekm
(#394).

**Die ⓘ öffnen sich beim Antippen.** Die ⓘ neben der Außentemperatur in der Übersicht und neben dem
maximalen Strom der Wallbox öffnen sich jetzt beim Antippen, auch in der Home-Assistant-App, und ein
neues ⓘ neben **READY** sagt, was dieser Zustand bedeutet. Von @arekm (#399).

**Das Support-Paket sagt, was Ihr Konto mit dem Auto tun darf**: seine Rechte und ob das Auto mit Ihnen
geteilt ist, neben dem, was das Auto meldet — ein Befehl kann aus dem einen oder dem anderen Grund
abgelehnt werden.

### Neu in Version 4.10.0

**Akku und Fahrzeit des Tages unter Fahrten.** Öffnen Sie einen Tag im Kalender der Fahrten: Seine
Überschrift zeigt jetzt, wie viel Akku die Fahrten des Tages verbraucht haben, *84,4% → 51,6% (−32,8%)*
von der ersten bis zur letzten Fahrt — oder, wenn das Auto zwischendurch geladen hat, was die Fahrten
verbraucht und was die Ladungen hinzugefügt haben, *−45,3%* und *⚡ +40,2%* —, dazu die Fahrzeit des
Tages, ohne rekonstruierte Fahrten, wie die Statistik sie zählt. Fehlt ein Messwert, erscheint der
Akkuwert nicht, statt geraten zu werden. Jede Zahl in der Überschrift des Tages und in der Monatsleiste
sagt, was sie ist, wenn Sie mit dem Zeiger darauf zeigen oder sie antippen. Die Zeile jeder Fahrt zeigt
ihre Akkuänderung, *84,4→51,6% (−32,8%)*, auch auf dem Handy, wo die Uhrzeiten der Fahrt nicht mehr
verdrängt werden. Von @arekm (#392).

**„Schätzung wiederherstellen" nur, wo es eine gibt.** Auf der Seite einer Fahrt erschien die
Schaltfläche auch bei Fahrten ohne zurückgelegte Schätzung, wo sie nach einer Bestätigung fragte und
dann nichts änderte. Jetzt erscheint sie nur dort, wo sie eine Schätzung zurückholen kann. Von @arekm
(#396).

**Ein Ladeplan wartet auf die Antwort des Autos.** Das Speichern eines Ladeplans oder das Senden eines
Ziels an das Navi wartet jetzt, bis das Auto meldet, dass es ihn ausgeführt hat — so lange, wie die
Cloud ihm gibt: bei einem B10 30 s, wenn das Auto schläft, und 5 s, wenn es wach ist. „Plan
gespeichert" heißt, dass das Auto ihn übernommen hat; bleibt das Auto stumm, erscheint der
**bernsteinfarbene** Hinweis, dass es nicht rechtzeitig bestätigt hat, und Mate behält die Zeiten, die
es hatte. Jeder Befehl schreibt jetzt eine Zeile ins Log: was er gesendet hat, ohne Adresse und
Koordinaten eines Ziels, und was die Cloud geantwortet hat (#395).

### Neu in Version 4.9.2

**Ein Ende sagt, dass seine Zeit nach dem Zustand davor kam.** Auf der Ereignisseite las sich
„Verriegelt · 4 min“ wie ein Auto, das seit vier Minuten verriegelt ist, obwohl diese Minuten die Zeit
waren, in der es entriegelt war. Jetzt steht dort „Verriegelt · nach 4 min“. Das Ende einer Fahrt und
eines Ladevorgangs behält seine Zahl: die Dauer der Fahrt oder des Ladevorgangs.

**Die Zeile, zu der Sie zurückkehren, landet im Bild, auch auf einem langsamen Telefon.** Zurück von
einer Fahrt mit eingeblendeter Karte konnte ein Telefon, das langsam zeichnet, diese Zeile unterhalb
des Bildschirms lassen.

**Die Ereignisseite liest nur die Tage, die sie zeigt**, und beim Herunterscrollen einer langen Liste
setzt sie diese nicht mehr für jedes Stück neu zusammen: jedes weitere Stück kommt sofort. Auf einem
Raspberry Pi ist auch das Einlesen der Historie beim ersten Start leichter, und mit eingestellter
GPS-Aufbewahrung behält eine noch laufende Fahrt ihre Ereignisse wie ihre Positionen.

### Neu in Version 4.9.1

**Die Ereignisliste verrutscht nicht mehr unter Ihnen.** Beim Durchblättern eines langen
Zeitraums änderten die Stunden- und Tagesüberschriften über Ihnen ihre Höhe, sobald der Browser sie
einholte, und das Gelesene verschob sich um einige Pixel — bis zu 25 auf einmal. Die
Stunden- und Tagesüberschriften geben nun die Höhe an, die sie wirklich einnehmen werden; sie
verschieben das Gelesene nicht mehr.

### Neu in Version 4.9.0

**Ein Einstecken ist ein Ladevorgang.** Sie stecken abends ein und morgens aus, und die Seite
Ladevorgänge zeigte vier Sitzungen. Das Auto zerteilt sie: Es meldet das Kabel als abgezogen, sobald
der Strom aufhört — und genau so sieht von innen eine Wallbox aus, die die Last verteilt, ein Lader,
der der Sonne folgt, oder ein Netz, das die Leistung rationiert. Die Teile werden jetzt von selbst
wieder zusammengesetzt, wenn die Pause unter sechs Minuten liegt und sich sonst nichts geändert hat
— dieselbe Verbindung, die die Schaltfläche **Mit vorheriger verbinden** herstellt, mit all ihren
Prüfungen. Nichts wird überschrieben: **Trennen** gibt die Teile genau so zurück, wie das Auto sie
gemeldet hat, und ein von Ihnen getrennter Ladevorgang wird nie wieder verbunden. Beim ersten Start
kommen auch die Nächte, die schon in Ihrer Datenbank stehen, wieder zusammen.

**Die Energie einer Fahrt kann nicht mehr doppelt so groß sein wie das, was die Batterie verloren
hat.** Eine Fahrt von 7 km stand im Verbrauchsdiagramm bei 41,4 kWh/100km, weil der Wert der Cloud
2,90 kWh betrug, wo die Batterie 1,07 verloren hatte. Mate wies einen Wert über dem Doppelten der
Batterie schon zurück, aber nur, wenn er auch über 60 kWh/100km lag. Ist der Ladestand um einen
ganzen Punkt oder mehr gefallen — eine echte Messung, nicht zwei oder drei Zehntel Rundung —, genügt
das Doppelte der Batterie jetzt allein. Bereits umgestellte Fahrten gehen beim ersten Start zur
Schätzung aus der Batterie zurück.

**Die ohne Verbindung gemessenen Kilometer sagen, wie viele davon zurückgekommen sind.** Fahrten,
die Leapmotors eigene Historie für einen Zeitraum der Stille zurückgibt, erscheinen nun neben dieser
Zahl, in den Statistiken und auf dem Monat im Fahrtenkalender. Abgezogen werden sie nicht: Diese
Kilometer wurden trotzdem ohne Verbindung gefahren, und die Stille lässt sich weiterhin nicht
zwischen dem Ende einer Fahrt, einer Pause und dem Beginn der nächsten aufteilen.

**Die Kapazitätseinstellung sagt, warum die Kilowattstunden der offiziellen App höher liegen.** Die
offizielle App rechnet mit dem gesamten Pack, Puffer eingeschlossen; Mate rechnet mit dem nutzbaren
Teil. Dieselbe Energie, an einem anderen 100 % gemessen.

### Neu in Version 4.8.0

**Eine Ereignisseite erzählt Moment für Moment, was das Auto getan hat.** Verriegelt, entriegelt,
Türen, Fenster, Kabel, Klima, READY, Fahrten, Ladevorgänge und die Befehle, die Sie geschickt haben
— ein Anfang und ein Ende sind zwei Zeilen, verbunden durch eine Linie in der Farbe der Gruppe, so
dass auf einen Blick zu sehen ist, was gleichzeitig geschah und wie lange. Eine Karte neben der
Liste sagt wo; die Filter nach Wort, Gruppe und Art stehen in der Adresse, ein Link oder ein Neuladen
behält sie also. Die Ereignisse werden aus den Positionen abgeleitet, die Mate ohnehin speichert:
auf einer bestehenden Installation liest der erste Start die ganze Geschichte nach, eine Scheibe pro
Abfrage, und die Seite sagt, wie weit sie ist. Mit Dank an **@arekm**, der sie geschrieben hat.

**Eine Fahrt endet, wenn das Auto endet.** Jemanden abholen — nicht ausschalten, nur P und warten —
schloss die Fahrt nach einer Minute und begann beim Weiterfahren eine zweite. Die Fahrt endet jetzt
mit der Messung, die das Auto **ausgeschaltet** zeigt: in P zu warten, während das Auto an bleibt,
ist ein Halt innerhalb der Fahrt, wie an einer roten Ampel. Eine Besorgung ist eine Fahrt, und der
offizielle Verbrauch, den die Cloud vom Einschalten bis zum Ausschalten misst, gehört ihr ganz.

**Ein Fehler, den Mate aufgeschoben hat, verdeckt nicht mehr den echten.** Mate hält eine Minute
zwischen zwei Anmeldungen ein, und die Abfrage, die in diese Minute fiel, meldete „Login temporarily
deferred after a recent attempt" — Worte über unseren eigenen Zeitgeber, die an die Stelle des
Fehlers traten, der die Cloud wirklich fernhält.

### Neu in Version 4.7.18

**Das Wiederherstellen einer Sicherung funktioniert unter Windows.** Auf MateDesktop für Windows
antwortete das Wiederherstellen einer Datenbanksicherung mit einem Fehler, weil die Datei nicht
ersetzt werden konnte, solange Mate sie offen hielt. Die Sicherung geht jetzt in die laufende
Datenbank hinein; sonst ändert sich nichts.

**Ein Ausfall zur Cloud sagt, warum.** Wo Protokoll, Einrichtungsseite und Diagnosepaket nur
„Cloud transport failed“ oder „stage=transport“ sagten, fügen sie jetzt ein Wort hinzu:
„dns_failure“, „timeout“, „connection_refused“, „certificate_rejected“ und so weiter.

**Eine Docker-Installation aktualisieren:** Das Handbuch empfiehlt Watchtower nicht mehr, es wurde
archiviert. Image ziehen und Container neu anlegen.

### Neu in Version 4.7.17

**Die Übersicht zeigt das Kabel, solange die Wallbox es hält.** Eine Wallbox mit Zeitplan nimmt das Kabel
und gibt keinen Strom, bis ihr Fenster beginnt; die Übersicht zeigte dann kein Kabel. Sie liest es jetzt
auch vom AC-Anschluss des Autos: das Etikett über dem Auto sagt „Kabel angeschlossen (Lädt nicht)“ oder
„(Laden abgeschlossen)“, und das Wort unter dem Auto sagt „Geparkt“. Von @arekm.

### Neu in Version 4.7.16

**Ein Schreibzugriff, der die Datenbank belegt vorfindet, blockiert nicht mehr alle nachfolgenden.** Ein
Schreibzugriff, der zu lange auf die Datenbank gewartet hatte, ließ seine Transaktion offen, und von da an
schlug jeder Schreibzugriff mit „database is locked“ fehl, bis der Container neu gestartet wurde: 17
Stunden Verlust auf einer Installation. Jeder Abfragezyklus beendet diese Transaktion jetzt zuerst und
vermerkt das im Protokoll.

**Ein T03 liest seinen Ladeplan wieder aus.** Nach dem Speichern zeigte die Seite Ladevorgänge „Kein
Ladeplan“, weil die Konfiguration des T03 keinen enthält. Mate liest ihn jetzt dort, wo die frühere
Bibliothek ihn las, nur bei einem Auto, dessen Konfiguration nicht sagt, ob der Ladeplan aktiv ist oder
wann er beginnt.

**Bericht heißt Berichte**, im Menü und auf der Seite, wie jeder andere Menüeintrag.

### Neu in Version 4.7.15

**Ein T03 speichert seinen Ladeplan wieder.** Seit 4.7.7 lehnte die Seite Ladevorgänge es ab, den
Ladeplan eines T03 zu speichern oder sein Ladelimit zu setzen („complete current charging configuration
is required"). Mate ergänzt jetzt, was der T03 nicht meldet, wie es die frühere Bibliothek tat.

### Neu in Version 4.7.14

**Das Diagramm des laufenden Ladevorgangs, live.** Während das Auto lädt, zeigt die Seite Ladevorgänge
oben bei den Karten das Diagramm *📈 Ladedaten* dieses Ladevorgangs, das mit jeder Abfrage wächst. Zu
Hause zeichnet es die Linie der Wallbox neben der des Autos; eine Pause mit eingestecktem Kabel steht als
0 kW. Wenn keine Messwerte mehr kommen, steht statt LIVE das Alter des letzten. Von @arekm.

**Der Monatsbericht heißt jetzt Bericht**, im Menü und auf der Seite. Sonst ändert sich nichts.

### Neu in Version 4.7.13

**Ein T03 nimmt wieder Befehle an.** Seit 4.7.7 kam kein Befehl bei einem T03 an; mit 4.7.12 endete
jeder mit „signal". Vor einem Befehl prüft Mate den letzten Messwert des Autos, und den eines T03 suchte
es an der falschen Stelle.

**Ein fehlender Ladestand ist nicht 0 %.** *Aktualisieren* speicherte einen Messwert ohne Ladestand als
0 %. Jetzt speichert es nichts, wie der Poller, und die so gespeicherten Positionen werden einmalig beim
ersten Start entfernt.

### Neu in Version 4.7.12

**Ein T03 zeigt seine Messwerte.** Mit 4.7.11 wurde ein T03 wieder gelesen, aber Mate zeigte 0 %, 0 km
und 0 °C: Die Cloud antwortet einem T03 mit benannten Feldern, und 4.7.11 las sie als nummerierte. Jetzt
werden sie über ihren Namen gelesen, und die mit 0 % gespeicherten Positionen werden beim ersten Start
einmalig entfernt.

**Das Diagnosepaket lässt auch benannte Koordinaten weg.** Wenn du ein Paket veröffentlicht hast, das auf
einem T03 mit 4.7.11 erstellt wurde, enthält es die Position deines Autos: lösche es.

### Neu in Version 4.7.11

**Ein T03 wird wieder gelesen.** Seit 4.7.7 bekam ein T03 bei jeder Abfrage von der Cloud „No data
found", und Mate zeichnete nichts auf. Mate fragt ein Auto, das es noch nie gelesen hat, jetzt unter
dem Modell an, unter dem die Cloud es führt, und danach an der Adresse, die die frühere Bibliothek
nutzte; der Weg, der antwortet, bleibt für dieses Auto. Autos, die schon gelesen wurden, werden genau
wie bisher gelesen.

**Ladedaten.** Unter jeder Ladung öffnet *📈 Ladedaten* ein Diagramm in Bändern wie bei einer Fahrt:
die Leistung mit den Minuten, die das Auto noch veranschlagte, der Ladestand und die Temperaturen —
die der kältesten Zelle und, wenn eingeschaltet, die der Außenluft.

### Neu in Version 4.7.10

**Ein C10 mit Range Extender zeigt wieder Ladestrom und Ladeleistung.** Seit 4.0.0 hat Mate beim
AC-Laden eines C10 mit Range Extender den Batteriestrom und die daraus berechnete Leistung verworfen:
Home Assistant zeigte *Charge Current* und *Charge Power* als unbekannt, und die Höchstleistung jeder
Ladung stand bei 0,0 kW. Der Sensor des Autos misst sehr wohl, und beide sind zurück. Ladungen, die
vor diesem Update aufgezeichnet wurden, behalten 0,0 kW: ihr Strom wurde nicht gespeichert.

### Neu in Version 4.7.9

**Frühere Monate der Fahrten aus der Leapmotor-Cloud.** Unter **Einstellungen → Fahrtenverlauf aus
der Cloud**, mit eingeschaltetem **Fahrten aus der Leapmotor-Cloud importieren**, listet das neue Menü
**Auch frühere Monate importieren, ab** die Monate von September 2026 bis zum letzten Monat. Einmal
wählen genügt: Mate lädt diesen Monat und alle folgenden je einmal, und abgelaufene Monate kommen von
selbst hinzu. Die Zeile unter dem Menü sagt, was die Wahl hinzufügt. Die Leapmotor-Cloud hat keine
einzelne Fahrt vor September 2026.

**Die Batteriegesundheit öffnet sich schneller**, ebenso das Leistungsdiagramm einer Ladung
([#363](https://github.com/ProtossBlaster/leapmotor-mate/pull/363), von @hubcasale): gemessen an vier
Monaten Verlauf, von etwa 1,4 s auf 0,05 s.

### Neu in Version 4.7.8

**Eine neue Installation startet sauber.** Beim ersten Start mit leerem Datenordner konnten die
beiden Prozesse von Mate die neue Datenbank im selben Moment öffnen, und der aufzeichnende brach mit
„database is locked" ab. Er wartet jetzt die wenigen Millisekunden, die der andere braucht. Bestehende
Installationen waren davon nie betroffen.

### Neu in Version 4.7.7

**Für die Einrichtung ist nichts mehr herunterzuladen.** Das Zertifikat der Leapmotor-App, das Mate
für die Anmeldung braucht — für alle gleich, es identifiziert die App und nicht Sie —, ist jetzt in
Mate enthalten und wird beim ersten Start von selbst installiert. Der Einrichtungsassistent geht
direkt zu Ihrem Konto: Der Zertifikatsschritt und sein Link sind entfallen. Eine Installation, die das
Zertifikat bereits hat, behält es; eines, das im alten Exportformat mit Attributzeilen am Anfang
hochgeladen wurde, wird als die Kopie neu geschrieben, die Mate mitbringt — es ist dasselbe
Zertifikat —, und die bisherigen Dateien bleiben in einem Sicherungsordner neben den Daten.

**Mate läuft nur noch mit seinem eigenen Cloud-Client.** Der Client ist seit 4.0 der von Mate, doch
eine Installation, deren erste Prüfung nie abgeschlossen wurde, wurde auf die Drittanbieter-Bibliothek
zurückgesetzt, die Mate früher verwendete. Diese Bibliothek und der Rückfall darauf sind entfernt:
Jede Installation verwendet den Client von Mate. Eine, die noch auf der alten Bibliothek lief, meldet
sich beim ersten Start einmal mit dem neuen Client an. Im Diagnosepaket lautet die Zeile
`Cloud client` für alle `independent (mate-api)`.

**Ein C10 zeigt neben einem vollen Akku nicht mehr 0 km an.** Beim Einschlafen sendet der C10 seine
Reichweite als 0, obwohl der Akku noch geladen ist, und die Übersicht zeigte „100 % · 0 km". Mate
nimmt diese Null nicht mehr als Messwert: Die Übersicht behält die letzte vom Auto gemeldete
Reichweite, und Home Assistant behält seinen letzten Wert. Unter 5 % Ladung zählt eine Null weiterhin,
denn ein leerer Akku kann sie bedeuten.

**Die Kostenkarte zählt einen zusammengeführten Ladevorgang nur einmal.** In der Statistik meldete die
Karte der Kosten pro 100 km einen fehlenden Preis, wenn es sich um eine von zwei Zeilen handelte, die
Sie zusammengeführt hatten. Sie zählt Ladevorgänge jetzt so, wie die Seite Ladevorgänge sie zeigt;
Euro und kWh ändern sich nicht.

### Neu in Version 4.7.6

**Eine Fahrt endet jetzt, wenn Sie das Auto ausschalten.** Mate erklärt eine Fahrt für beendet, wenn
das Auto etwa eine Minute in P gestanden hat — und schrieb diese *ganze* Minute bisher in die Fahrt.
Das Ende — Zeit, Ladestand, Kilometerstand, Position und Kraftstoff — kommt nun aus der ersten Messung
dieses Halts, die das Auto als **ausgeschaltet** zeigt. Über vier Monate Verlauf eines Besitzers hat
das das Ende von 183 Fahrten verschoben, um 7 bis 54 Sekunden (im Schnitt 42). Zu sehen ist es bei
kurzen Fahrten: ein 1-km-Stück, das 2,9 Minuten bei 21 km/h anzeigte, zeigt jetzt 2,2 Minuten bei
27 km/h. Kilometer, kWh und Verbrauch bleiben unverändert.

Wenn Sie aussteigen, um ein Tor zu öffnen, und wieder einsteigen, um in die Lücke zurückzusetzen,
bleibt es eine Fahrt. Ein Auto, das in P eingeschaltet bleibt, oder eines, das nicht meldet, ob es an
ist, behält das Ende, das Mate vorher geschrieben hat.
⚠️ **Bereits aufgezeichnete Fahrten ändern sich nicht** — es gilt ab dieser Version.

ℹ️ Bei einer Fahrt von einem oder zwei Kilometern gibt die Cloud ihre Energie manchmal als 0,0 kWh an,
und Mate bevorzugt den Wert des Autos gegenüber der eigenen Schätzung. Einige sehr kurze Fahrten können
daher `0,00 kWh/100 km` anzeigen, wo vorher eine Schätzung von wenigen Hundertsteln stand.

**Die Seite „Ladevorgänge" öffnet sofort.** Das Öffnen der Ladevorgänge oder eines Tages im Kalender
las bisher das gesamte Positionsprotokoll für jeden Ladevorgang der Seite. Auf einer Datenbank mit
381.076 Positionszeilen ging es von **880 ms auf 1 ms**, bei gleichen Zahlen auf dem Bildschirm.

**Einem zusammengeführten Ladevorgang können Sie den Ort direkt zuweisen.** Vorher musste man ihn
trennen, den Ort zuweisen und wieder zusammenführen; jetzt gilt der Ort für die ganze Gruppe.
Zusammenführen und Trennen laden außerdem nicht mehr die ganze Seite neu und verlieren den
betrachteten Tag nicht.

### Neu in Version 4.7.5

Zwei Änderungen, beide in einem einzigen Diagnosepaket eines Nutzers gefunden.

**Mate kennt jetzt den B03X.** Die Leapmotor-Cloud meldet den *chinesischen* Projektnamen eines
Fahrzeugs — der in Europa als B03X verkaufte Crossover kommt also als `A10` an, und Mate hatte
keinen Eintrag dafür. Seine Batterie fiel damit auf den Wert für ein Mate unbekanntes Fahrzeug
zurück, 65,0 kWh, den der B03X nie hatte; und der Assistent bot keine Variante an, also gab der
erste angekommene Besitzer eine Zahl von Hand ein. Er gab 53,0 ein, den Wert aus dem Datenblatt —
die **Nenn**kapazität — während dieses Feld die **nutzbare** erwartet, also die Energie, die das Auto
tatsächlich entnehmen lässt. Der Assistent bietet nun beide B03X-Batterien an: **39,0 kWh**
(Nennwert 39,8, 292 km WLTP) und **52,0 kWh** (Nennwert 53,0, 382 km).

⚠️ **Eine bereits eingetragene Kapazität lässt Mate unberührt** — eine selbst gewählte Zahl wird nie
überschrieben. Ein B03X mit 53,0 liest jede Energieangabe etwa 2 % zu niedrig; auf 52,0 ändern unter
**Einstellungen → Batterie**, und ab dann stimmt sie.

**Der B03 ist nicht der B03X.** Ein Zeichen Unterschied, und zwei verschiedene Autos: der B03 ist die
Schräghecklimousine, rund 10 cm kürzer. Er ist absichtlich noch nicht in Mate — er ist nicht im
Verkauf und die Werte seiner Batterie sind nirgends veröffentlicht. Zwei Dinge, die auch der B03X
nicht hat: einen geprüften Wartungsplan und eine gemessene Fensteröffnungsskala, weshalb der
Fensterprozentsatz falsch sein kann.

**Wenn Sie ein Diagnosepaket senden, steht darin jetzt, warum Ihre Installation noch den älteren
Cloud-Client nutzt** — Zustand, Grund und der letzte Umstellungsversuch. Die Identität Ihres Kontos
steht weiterhin nie in einem Paket.

### Neu in Version 4.7.4

Drei Änderungen von einem Mitwirkenden. Zwei betreffen Mate, das weniger fragt; die dritte ein Signal,
das, wenn das Auto es nicht sendete, notiert wurde, als hätte das Auto geantwortet.

**Mate fragt die Außentemperatur nicht mehr nach, wenn der Wetterdienst ablehnt.** Der Wert kommt von
einem kostenlosen Dienst mit einem Tageskontingent. Eine fehlgeschlagene Anfrage hinterließ nichts,
also fragte die nächste Abfrage erneut, und jede danach ebenso — an einem Tag mit aufgebrauchtem
Kontingent waren das 432 Ablehnungen in weniger als vier Stunden. Eine fehlgeschlagene Anfrage wartet
jetzt zwanzig Minuten, genau so lange, wie einem guten Wert ohnehin schon vertraut wird; gemessen über
vier Stunden abgelehnter Anfragen: vorher 480, jetzt 12. Schlägt die allererste Anfrage nach einem
Start fehl, bleiben Sie zwanzig Minuten ohne Außentemperatur; ein bereits vorhandener Wert bleibt
erhalten wie bisher.

**Ein READY, das das Auto nicht gesendet hat, wird nicht mehr als „aus" notiert.** READY sagt, ob das
Auto eingeschaltet ist, und Mate erkennt daran, ob zwei Fahrten zu einem Einschaltvorgang gehören —
davon hängt ab, wann es das Zusammenführen zweier Fahrten anbietet. Ein Frame kann ohne ankommen, und
dieses Fehlen wurde als Null gespeichert. Ein Halt in P, bei dem das Auto nicht sagte, ob es an war,
hielt zwei Fahrten in einem Einschaltvorgang, wie lange er auch dauerte; das verhält sich jetzt genau
wie ein sichtbares Ausschalten, und ein paar Sekunden in P zum Umschalten eines Fahrmodus lassen die
Fahrt zusammen. Die Statuskarte zeigt einen Strich für einen Wert, den das Auto nie gesendet hat. Für
ein Auto, das READY meldet, ändert sich nichts: die gesamte echte Historie wird identisch
rekonstruiert.

Ebenfalls in dieser Version, von Ihrer Installation aus unsichtbar: Mates eigene Testsuite ruft die
Außenwelt nicht mehr an. Sie löste bei jedem Lauf 187 externe Adressen auf — genug, dass zwei Läufe in
einer Stunde das Stundenkontingent aufbrauchten, das GitHub einer Adresse gewährt, und eine
Installation hinter derselben Adresse danach ihre eigene Update-Prüfung abgelehnt bekam.

### Neu in Version 4.7.3

Zwei Änderungen, beide von Menschen, die Mate benutzen, und eine davon korrigiert etwas, das dieses
Projekt öffentlich falsch gesagt hat.

**Mate fragt den Cloud-Dienst nicht mehr alle zwei Stunden nach einer Anmeldung.** Version 4.4.0
hatte gelernt, eine Sitzung zu erneuern statt sie mit einer Anmeldung neu zu kaufen, und nannte dafür
etwa eine Anmeldung pro Woche. So war es nicht: die Erneuerung wurde nur genutzt, wenn die Cloud
mitten in einer Anfrage ein Token ablehnte, also kostete eine ganz normal ablaufende Sitzung trotzdem
eine Anmeldung — gemessen auf einer echten Installation, eine alle 119 Minuten, zwölf pro Tag,
während das daneben gespeicherte Erneuerungsticket noch eine Woche gültig war. Diese Cloud rationiert
Anmeldungen, und eine abgelehnte Anmeldung ist ein Zeitraum, in dem Mate überhaupt nichts empfängt:
keine Karte, keine Dauer, keine Geschwindigkeit. Nach der Korrektur, auf derselben Installation:
sechs Erneuerungen in einer Nacht und keine einzige Anmeldung. Für Sie gibt es nichts zu tun.

**Ein Ladeort kann sagen, was für eine Ladestation er ist.** Ladeorte waren für ein zweites Zuhause
gedacht, also setzte jeder gespeicherte Ort seine Ladevorgänge auf Zuhause — auch eine Station bei
der Arbeit oder eine kostenlose kommunale. Ein Ort trägt jetzt seinen eigenen Typ (Zuhause, AC, DC,
HPC oder Kostenlos), und der Typ bestimmt den Preis genauso wie das Abzeichen: ein als AC mit 0,45
angelegter Ort berechnet 10 kWh mit 4,50, und ein als Kostenlos angelegter kostet nichts, welcher
Tarif auch an ihm hängen geblieben ist. Ihre vorhandenen Orte lesen Zuhause, genau wie vorher. Einen
Ort einem Ladevorgang zuzuweisen lädt nicht mehr die ganze Seite neu, der in Ladevorgänge geöffnete
Tag bleibt also offen.

### Neu in Version 4.7.2

Neun Dinge, die Mate bereits wusste und nicht nutzte.

**Kilometer, die Sie gefahren sind, während Mate das Auto nicht sehen konnte, bleiben erhalten.**
Hat sich der Kilometerstand bewegt, während Mate ohne Verbindung war, ist dieser Sprung die einzige
Spur der Fahrt — und er ging in zwei Fällen verloren: wenn die zurückkehrende Meldung überhaupt
keinen Kilometerstand trug, und wenn Sie sofort nach der Ankunft eingesteckt haben. Beides wird
jetzt rekonstruiert. Liegt ein Ladevorgang zwischen den beiden Meldungen, bleiben die Kilometer ohne
Energiewert: die Batteriedifferenz über eine Ladung hinweg ist nicht das, was die Fahrt verbraucht
hat.

**Eine Meldung, die das Auto nicht gesendet hat, wird nicht mehr als Null gespeichert.** Eine
fehlende Geschwindigkeit und ein gemessener Stillstand sahen im Verlauf gleich aus; ein fehlender
und ein unveränderter Kilometerstand ebenso.

**Eine von einer Uhrumstellung unterbrochene Fahrt endet dort, wo sie wirklich endete.** Geht die Uhr
Ihres Rechners während der Fahrt zurück — eine NTP-Korrektur, ein aufwachender Raspberry Pi — wurde
die Fahrt auf der falschen Meldung geschlossen und nahm von dort auch Kilometerstand und SoC des
Endes.

**Ein Ladevorgang, den das Auto nicht mehr meldet, wird trotzdem gezeichnet.** Drosseln Sie die
Wallbox mitten in der Sitzung und das Auto meldet den Ladevorgang unterhalb seines Erkennungsstroms
nicht mehr, endete das Leistungsdiagramm in dieser Minute, während die Ladung noch Stunden lief. Das
Diagramm, der Wallbox-Vergleich, die Zeitfenster-Aufteilung und die Kosten im dynamischen Tarif
lesen jetzt die ganze Sitzung. Ihre Kilowattstunden und Ihre Summen waren nie betroffen.

**Beschriftungen landen nicht mehr auf ihren Werten** in Sprachen mit langen Wörtern — vor allem
Spanisch, auf der Übersichtskarte.

**Eine Installation, die beim alten Cloud-Client geblieben ist, versucht es erneut.** Diese
Entscheidung wurde ein einziges Mal getroffen, etliche Versionen früher, und eine Prüfung, die
einfach in einen Timeout lief oder auf eine belegte Datenbank traf, wurde behandelt, als wäre sie
eine Antwort.

**Das €/kWh eines Ladevorgangs sagt jetzt, durch welche Kilowattstunden es teilt** — die von der
Ladesäule abgegebenen oder die in der Batterie angekommenen. Beide Zahlen waren richtig; es fehlte
das Wort.

**Ein Ladeplan, den Ihr Auto nicht angenommen hat, geht jetzt durch.** Veröffentlicht das Auto eine
der Einstellungen, die Mate ausliest und unverändert zurückschreibt, mit einem unerwarteten Wert, so
schlug das Speichern des Plans — oder das Ändern der SoC-Grenze — vollständig fehl. Diese
Einstellungen gehören dem Auto, nicht Mate: was es sagt, geht unverändert zurück.

### Neu in Version 4.7.1

Nichts Neues auf dem Bildschirm: fünf Stellen, an denen Mate vor dem Ende dessen aufhörte, was es
gerade tat.

**Ein Verbindungsabriss lässt eine Fahrt nicht mehr halb aufgezeichnet zurück.** Verliert Mate
während der Fahrt die Cloud und steht das Auto geparkt oder am Kabel, wenn die Verbindung innerhalb
einer halben Stunde zurückkommt, endet die Fahrt dort und behält die Kilometer aus der Lücke. Nach
längerem Schweigen endet sie bei dem, was das Auto zuletzt gemeldet hat, und die Kilometer danach
werden behandelt wie alle anderen außer Reichweite gefahrenen. Vorher blieb die Fahrt einfach offen,
bis der Poller neu startete, und die nächste Fahrt öffnete eine zweite daneben. Fahrten, die eine
frühere Version offen gelassen hat, werden beim nächsten Abruf aufgeräumt. ⚠️ Mit eingestellter
**GPS-Aufbewahrung** bleiben die Punkte einer noch laufenden Fahrt jetzt bis zu ihrem Ende erhalten,
weil ihr Ende aus ihnen gelesen wird.

**Das Leistungsdiagramm einer zusammengeführten Ladung zeichnet jetzt die ganze Sitzung.** Die
Wallbox mitten in der Nacht herunterzuregeln beendete das Diagramm in genau diesem Moment, während
die Sitzung noch stundenlang weiterlief. Die Kilowattstunden und die Kosten waren immer richtig — nur
die Zeichnung hörte auf.

**Zwei Meldungen sagen mehr.** Ein Ladeplan, den Mate nicht sendet, nennt jetzt die fehlerhafte
Einstellung und den Wert, den Ihr Auto dafür veröffentlicht hat, statt eines Satzes, der auf drei
verschiedene Einstellungen passte. Und auf einer Installation, die gerade aktualisiert wird, bricht
ein harmloser Zusammenstoß zwischen Mates beiden Hälften den Rest der Datenbank-Aktualisierung nicht
mehr ab.

**Ein Tippen auf das Logo oben auf der Seite bringt Sie zur Startseite**, am Telefon wie am Rechner.

### Neu in Version 4.7.0

**Wenn Sie eine Leapmotor mit Range-Extender fahren, ist Mate jetzt auch für Sie.** Diese Modelle
ließen sich nur mit dem BetaTester-Build lesen; ihre Seiten — die REEV-Seite, das Benzin je Fahrt und
je Zeitraum und die **REEV-Batteriepakete im Einrichtungsassistenten** — sind nun im gewöhnlichen
Add-on und im gewöhnlichen Docker-Image.

**Der Benzinwert ist der des Autos selbst.** Leapmotors Historie hält für jede Fahrt fest, wie viel
Benzin das Auto verbraucht haben will — das ist die Zahl, die die offizielle App zeigt. Mate rechnete
sie sich selbst aus, aus dem Tankstand an beiden Enden der Fahrt, und auf der einen Fahrt, auf der sich
alle drei vergleichen ließen, kam sie **20,7 % niedriger** heraus: 3,886 L gegen 4,9. Jetzt gewinnt
der Wert des Autos; der Tank bleibt als Rückfall für eine Fahrt, zu der Leapmotor keinen Eintrag hat,
und jede Zahl sagt, welche der beiden Sie sehen. ⚠️ **Manche alten Fahrten lesen sich nach dem Update
anders**: Leapmotors Fenster umfasst etwa 28 Tage, ältere Fahrten behalten also die Antwort des Tanks,
rund ein Fünftel niedriger.

**Eine Fahrt, die nichts verbrannt hat, sagt das jetzt.** Ein Range-Extender fährt meist elektrisch,
und solche Fahrten zeigten gar nichts an — genau wie eine Fahrt, deren Tank Mate nicht lesen konnte.
Liest der Zähler des Autos an beiden Enden denselben Wert, ist das eine Messung, und sie steht jetzt
als `0 L` mit *rein elektrisch* daneben. Das Leere bedeutet wieder nur eines: wir wissen es nicht.

**Rekuperation ist wieder Bremsen.** Bei einem Range-Extender lädt der Generator den Akku während der
Fahrt nach, und Mate zählte das als beim Bremsen zurückgewonnene Energie — auf der einen messbaren
Fahrt waren es 89 %. Das zählt es nicht mehr. Der Wert bleibt bei einem Range-Extender verborgen wie
bisher, aber was gespeichert wird, ist jetzt ehrlich.

**Ein Neustart beschädigt keine Fahrt mehr.** Startet Mate mitten in einer Fahrt neu, wird diese Fahrt
danach aus dem bereits Aufgezeichneten geschlossen. Früher verlor sie den Kilometerstand am Ende, den
Tankstand am Ende und die gesamte Rekuperation, die 0,00 kWh anzeigte — **Letzteres auch bei rein
elektrischen Autos**. Alle drei werden jetzt aus den Messwerten der Fahrt selbst rekonstruiert.

Außerdem: Wenn Ihre Datenbank keine Schreibvorgänge annimmt — manche Netzwerkfreigaben tun das —
versucht die tägliche Bereinigung es nicht mehr bei jeder einzelnen Abfrage erneut; auf der
Installation, die das gemeldet hat, waren es 266 Versuche in vier Stunden.

### Neu in Version 4.6.0

Bei jeder Abfrage während der Fahrt liest Mate die Leistung, die aus der Batterie geht, die Temperatur
ihrer kältesten Zelle, die Reichweitenschätzung und die Außenluft. Gespeichert wurde alles, gezeigt
fast nichts davon. Diese vier Messwerte bleiben nun **bei der Fahrt selbst** und stehen auf ihrer
Seite: **Max. Leistung** und **Max. Rekuperation**, die Batterie- und die Außentemperatur als Bereich
vom niedrigsten zum höchsten Wert der Fahrt statt als Mittelwert, und — unter der Dauer — wie viel
davon **in Fahrt, im Stand und ohne Daten** war, als ganze Minuten, die zusammen die Dauer darüber
ergeben. Neben der Durchschnittsgeschwindigkeit steht jetzt der **Median** derselben Messwerte, der
bei einer Fahrt halb Autobahn, halb Stau mehr sagt als der Durchschnitt.

Das Diagramm unter der Karte heißt jetzt **Fahrtdaten**: ein Diagramm in drei Bändern auf einer
Zeitachse — Geschwindigkeit und Leistung, SoC und Reichweite, Höhe und Batterietemperatur — mit einem
gemeinsamen Hinweisfeld. Seine Legende schaltet jede Linie ein und aus, und die Auswahl bleibt in
diesem Browser gespeichert.

Die **Höchstgeschwindigkeit** ist korrigiert: wo Leapmotors eigener Datensatz dieser Fahrt der Fahrt
zugeordnet ist, kommt der Wert vom Auto und nicht von Mates schnellster Messung. Mates Messwerte
liegen etwa elf Sekunden auseinander, ein kürzerer Spitzenwert war also nie darin — über 38 Fahrten
lag die Messung bei 37 unter dem Wert des Autos.

⚠️ **Fahrten von vor dieser Version bekommen diese Messwerte einmalig beim Start von Mate**, und nur
aus Abfragen, deren Positionszeile noch in der Datenbank steht. Wenn eine GPS-Aufbewahrung eingestellt
ist, steht bei älteren Fahrten ein Strich: bei 7 Tagen lassen sich etwa 3 % ihrer Punkte füllen, bei
30 Tagen ein Fünftel, bei 90 Tagen sieben Zehntel. Mit der Voreinstellung — alles behalten — alle.
Jede Fahrt von jetzt an hat die Messwerte, unabhängig von dieser Einstellung.

### Neu in Version 4.5.5

Diese Version entfernt zwei Dinge und fügt keines hinzu; beide betrafen Software-Updates des
Autos. Die Zeile „OTA-Updates“ in der Übersicht sagte **Keine**, sobald im Posteingang des Kontos
keine Update-Nachricht lag — und über dein Auto wusste sie nie etwas: Leapmotor nennt die
Versionen nur dem Konto, dem es gehört, und Mate soll auf einem Konto laufen, mit dem das Auto
geteilt ist, das überhaupt keine Fahrzeugmeldungen erhält. Also sagte sie für immer „Keine“, und
unter dieser Beschriftung liest sich „Keine“ als „du bist aktuell“. ⚠️ Die Entität **OTA Update
Notice** in Home Assistant geht mit — in drei Diagnosepaketen fand sie in 44 erfolgreichen
Abfragen null Meldungen — wer eine Automatisierung darauf gebaut hat, verliert also deren
Entität. Sonst ändert sich nichts, und in deine Daten wird nichts geschrieben.

### Neu in Version 4.5.4

An dem, was du siehst, ändert sich in dieser Version nichts: sie ist für uns. Seit 4.5.3 speichert
Mate die Fahrtenhistorie, die Leapmotors eigene Cloud führt — dieselben Daten, die die offizielle
App in ihrer Fahrtenansicht zeigt — und jeder Datensatz nennt den Benzinverbrauch dieser Fahrt. Bei
einem Fahrzeug mit Range Extender ist das ein zweiter, unabhängiger Wert neben dem, den Mate schon
aus dem Tankzähler des Autos liest, und er lag in der Datenbank, ohne dass man ihn auslesen konnte.
Er reist jetzt im Diagnosepaket mit, und der Diagnosetext sagt, ob diese Historie angekommen ist und
ob das Kraftstofffeld gefüllt oder glatt null ist. Bei einem reinen Elektroauto ist es bei jeder
Fahrt null — die richtige Antwort, kein Schweigen. In deine Daten wird nichts geschrieben, und von
der Cloud wird nichts Neues abgefragt.

### Neu in Version 4.5.3

Mate ist noch schneller, und diesmal liegt es nicht an den Fragen, sondern am Fragen selbst. Jeder
Lesevorgang öffnete eine neue Verbindung zur Datenbank, und bei einem kleinen Lesevorgang war das der
größte Teil der Kosten; jetzt gibt es eine pro Thread. Und die Batteriezustandsschätzung las jedes
Einzelbild jeder Ladung, nur um herauszufinden, dass niemand mit eingeschalteter Heizung im Auto
gesessen hatte — das ist jetzt eine indizierte Prüfung. Gemessen auf einem echten Add-on mit neunzig
Tagen Verlauf: Übersicht 0,213 s → 0,048, Batterie 0,129 → 0,012, Ladungen 0,278 → 0,035, Statistik
0,489 → 0,163, der Batteriezustand 1,150 → 0,114. An dem, was Sie sehen, hat sich nichts geändert.

### Neu in Version 4.5.2

Mate ist schneller, auf jeder Seite. Die langsamsten Seiten stellten der Datenbank immer wieder dieselbe Frage — in welcher Zeitzone eine Uhrzeit anzuzeigen ist, einmal pro Zeile; welches Auto Sie ansehen, siebenundachtzigmal für eine einzige Karte; ob das Auto als Steckdose genutzt wurde, durch Lesen einer ganzen Woche an Daten — und jede dieser Fragen öffnete ihre eigene Verbindung zur Datenbank. Jetzt werden sie einmal gestellt. Die Batterieseite wartet nicht mehr auf ihre zwei langen Berechnungen: sie erscheint, und Zustand und Standby-Verbrauch werden danach nachgeladen. Gemessen auf einem echten Add-on mit neunzig Tagen Verlauf: Batterie 3,526 s → 0,121 s, Statistik 2,679 → 0,448, Fahrten 1,696 → 0,406, Einstellungen 1,613 → 0,413. An dem, was Sie sehen, hat sich nichts geändert.

### Neu in Version 4.5.1

Mate lädt schneller. Die Entscheidung, welche Schaltflächen Ihr Auto zeigen darf, las die Datenbank 156-mal pro Seite — einmal je Befehl, drei Einstellungen jeweils, und jede öffnete ihre eigene Verbindung. Jetzt werden sie einmal gelesen. Auf einem Add-on, das von einer SD-Karte läuft, war das der Großteil der Wartezeit. Die Karte „Cloud-Verbindung“ in den Einstellungen baut sich nicht mehr bei jedem Laden der Seite auf: sie holt ihre Zahlen, wenn Sie sie öffnen. Und das Menü behält seinen Platz — ein Eintrag weiter unten warf es zurück nach oben, und der eben benutzte Eintrag war wieder außerhalb des Bildes.

### Neu in Version 4.5.0

Die Übersicht sagt jetzt, ob ihren Daten zu trauen ist. Neben der Überschrift sitzt eine kleine Kachel: **Mate → Cloud → Auto**, zwei Punkte, und wer mit der Maus darüber fährt (oder tippt), bekommt die Fakten dahinter — wie lange der Poller läuft, ob die Cloud ihn hereinlässt und wann sie zuletzt geantwortet hat, wann das Auto den letzten Datensatz geschickt hat und was es dabei tat. Solange alles läuft, steht dort nicht mehr. Kann Mate selbst nicht abrufen, wird die Kachel rot und sagt, was daraus folgt: wann der letzte Datensatz kam, wann der nächste Versuch ist, der Fehler der Cloud und — nur wenn die Cloud das Passwort genannt hat — dass das Passwort zu prüfen ist. Bisher sah eine Cloud, die die Anmeldungen einer Installation neun Tage lang abwies, genauso aus wie ein Auto, das in der Garage schläft: „vor 9 Std. gesehen“, und sonst nichts.

Home Assistant erfährt dasselbe. Jedes Auto bekommt einen **Data Link**-Sensor (`sensor.<auto>_data_link`) mit `fresh`, `no_new_data`, `age_unknown`, `login_refused` oder `fetch_failed`, und seit wann, der Fehler und der nächste Versuch stehen als Attribute daneben. Er wird auch veröffentlicht, während Mate eine abgewiesene Anmeldung abwartet, und läuft nach 21 Minuten von selbst ab — `unavailable` heißt also, dass der Poller stehen geblieben ist, nicht dass das Auto still ist. Eine Automation genügt: benachrichtige mich, wenn er eine Stunde lang weder `fresh` noch `no_new_data` war.

In den Einstellungen gibt es eine neue Karte **📡 Cloud-Verbindung**: die letzten 24 Stunden als Streifen aus Fünf-Minuten-Fenstern und sieben Tage an Zählern — wie viele Abfragen, wie viele einen aktuellen Datensatz brachten, wie viele fehlschlugen, wie viele die Cloud abwies und wie viele Anmeldungen jeder Teil von Mate verbraucht hat. Jede Zelle und jede Bezeichnung erklärt sich beim Überfahren selbst. Dieselbe Tabelle liegt jetzt auch im Diagnosepaket.

Zwei kleinere Dinge. Ein Alter jenseits eines Tages wird in Tagen geschrieben: neun Tage ohne Kontakt lasen sich als „vor 216 Std.“. Und Mates eigene Zustandsprüfung meldet keinen toten Prozess mehr, während die Cloud ihn nicht hereinlässt: er wartet, und das sagt er jetzt.

Unter der Energie einer Fahrt heißt die Bezeichnung **getEC** jetzt **Vom Auto gemessen**: sie war der Name eines Cloud-Endpunkts, kein Wort für Menschen. **Leapmotor-Cloud** wird aus demselben Grund zu **Leapmotor-Verlauf** — beide Zahlen kommen aus der Cloud, und der Unterschied ist, welche: die Fahrt, wie der Fahrtverlauf der Cloud sie festhält, oder die Energie, die das Auto selbst in diesem Fenster gemessen hat. **Mate-Schätzung** bleibt unverändert.

> Dieses Handbuch richtet sich an alle, die Mate *nutzen*, nicht an die, die es entwickeln. Es erklärt, wie
> Sie es von Grund auf einrichten und was jede Seite tut. Für die internen technischen Details gibt es `ARCHITECTURE.md`.

---

## Inhaltsverzeichnis

1. [Was Mate ist (und was nicht)](#1-was-mate-ist-und-was-nicht)
2. [Bevor Sie beginnen: die Voraussetzungen](#2-bevor-sie-beginnen-die-voraussetzungen)
3. [Installation](#3-installation)
4. [Erster Start: die geführte Einrichtung](#4-erster-start-die-geführte-einrichtung)
5. [Die Oberfläche kennenlernen](#5-die-oberfläche-kennenlernen)
6. [Die Seiten, eine nach der anderen](#6-die-seiten-eine-nach-der-anderen)
   - [Übersicht](#übersicht) · [Fahrten](#fahrten) · [Karte](#karte) · [Ladevorgänge](#ladevorgänge)
   - [Ladepreise](#ladepreise) · [Statistik](#statistik) · [Ereignisse](#ereignisse) · [Berichte](#berichte)
   - [Batteriezustand](#batteriezustand) · [Wartung](#wartung) · [Befehle](#befehle)
   - [Planung](#planung) · [Fahrzeug vorbereiten](#fahrzeug-vorbereiten)
   - [Navigation](#navigation) · [Fahrzeug](#fahrzeug) · [Wallbox](#wallbox)
7. [Einstellungen](#7-einstellungen)
8. [Die Integrationen im Detail (Wallbox, ABRP, MQTT)](#8-die-integrationen-im-detail)
9. [Demo-Modus](#9-demo-modus)
10. [Häufige Fragen und Fehlerbehebung](#10-häufige-fragen-und-fehlerbehebung)
11. [Glossar](#11-glossar)

---

## 1. Was Mate ist (und was nicht)

**LeapMotor Mate** ist eine Anwendung, die Sie selbst installieren (self-hosted) und die als „Begleiter" für Ihr
elektrisches Leapmotor-Auto dient. Sie verbindet sich mit der **Leapmotor-Cloud** (derselben, mit der auch die
offizielle App spricht), liest den Zustand des Autos aus und rekonstruiert daraus eigenständig:

- Ihre **Fahrten** (Strecke, Dauer, Verbrauch, Rekuperation beim Bremsen);
- Ihre **Ladevorgänge** (Energie, Leistung, Typ, Kosten);
- die **Kosten** und die **Effizienz** über die Zeit;
- den **Batteriezustand** und die **Wartungsfälligkeiten**.

Zusätzlich können Sie damit **Befehle aus der Ferne senden** (Verriegeln, Klima, Fahrzeug vorbereiten,
Planungen…) und, wenn Sie möchten, die Daten mit **Home Assistant** (über MQTT), mit
**A Better Routeplanner (ABRP)** und mit Ihrer **Wallbox** verbinden.

**Was Mate NICHT tut / wichtige Einschränkungen:**

- **Es spricht nicht direkt mit dem Auto.** Alles läuft über die Leapmotor-Cloud. Wenn Mate die Cloud
  „abfragt" (Polling), liest es den **zuletzt bekannten Zustand**: Es weckt das Auto *nicht* auf und entlädt die
  Batterie *nicht*. Es ist ein sicherer und günstiger Vorgang.
- **Batterieelektrisch und mit Range-Extender.** Unterstützt werden **T03, B03X, B05, B10, C10**. Ihre
  **REEV**-Versionen, mit Range-Extender auf Benzin, werden ab **4.7.0** unterstützt: die REEV-Seite,
  die Benzinwerte je Fahrt und je Zeitraum sowie die REEV-Batteriepakete im Einrichtungsassistenten
  sind alle im gewöhnlichen Build. Bei einem Range-Extender wird **keine** Rekuperation angezeigt —
  ein Generator, der den Akku während der Fahrt nachlädt, lässt sich nicht vom Bremsen unterscheiden
  — und der elektrische Verbrauch einer Generator-Fahrt bleibt im BetaTester-Build, wo er beobachtet
  werden kann.
- **Nur europäische Cloud (Leapmotor International / Stellantis).** Konten, die auf Servern anderer Regionen
  (z. B. China) registriert sind, können sich nicht anmelden. Außerhalb Europas ist Mate derzeit nicht nutzbar.
- **Es ist kein Buchhaltungswerkzeug.** Es schätzt die Kosten *anhand der Telemetrie*; es verfolgt keine
  Zahlungsmethoden, Rechnungen oder Abonnements der Ladesäulen.

---

## 2. Bevor Sie beginnen: die Voraussetzungen

Um Mate einzurichten, benötigen Sie drei Dinge:

1. **Ein Leapmotor-Konto, das nur für Mate bestimmt ist.** ⚠️ **Sehr wichtig.** Erstellen (oder bestimmen) Sie
   ein Leapmotor-Konto, das Sie **ausschließlich** für Mate verwenden. Leapmotor erlaubt nur wenige gleichzeitige
   Sitzungen pro Konto: Ist dasselbe Konto auch in der offiziellen App, in einer anderen Integration oder in einer
   zweiten Mate-Instanz angemeldet, „verdrängen" sich die Clients gegenseitig die Sitzung. Das Ergebnis ist eine
   Flut von *„Token ungültig"* / wiederholten erneuten Anmeldungen, das Auto geht **offline** und es gehen
   **Daten verloren** (nicht erfasste Fahrten und Ladevorgänge). Das ist die häufigste Ursache der gemeldeten Probleme.
   *Lösung:* ein zweites Konto mit einem **nur in Mate verwendeten Passwort**.

2. **Für das App-Zertifikat ist nichts herunterzuladen.** Mate braucht für die Anmeldung das
   TLS-Zertifikat der Leapmotor-App (`app.crt` + `app.key`) — es ist für **alle gleich** (es ist das der
   App, nicht das Ihres Kontos). Es ist in Mate enthalten und wird beim ersten Start von selbst
   installiert: Sie werden nie danach gefragt.

3. **E-Mail, Passwort und Bedien-PIN des Autos.** Der **vierstellige PIN** ist derselbe, den Sie auch in der
   offiziellen App verwenden, um die Fernbefehle (Verriegeln, Klima…) zu autorisieren.

> 💡 Sie wollen nur einen Blick darauf werfen, ohne etwas einzurichten? Überspringen Sie alles und nutzen Sie den
> **[Demo-Modus](#9-demo-modus)**: Mate startet mit einem Monat realistischer Beispieldaten, ohne Auto und ohne Konto.

---

## 3. Installation

Mate läuft auf dieselbe Weise in drei Umgebungen (die Oberfläche ist identisch):

- **Als Add-on von Home Assistant** — der einfachste Weg, wenn Sie bereits Home Assistant haben. Man fügt das
  Add-on-Repository hinzu, installiert „LeapMotor Mate" und öffnet es aus der Seitenleiste von HA (Ingress). In
  diesem Fall kann Mate auch Ihre **Wallbox** direkt aus Home Assistant auslesen.
- **Als eigenständiger Docker-Container** (zum Beispiel auf einem NAS) — über `docker-compose`. In diesem Fall ist
  die App vom Browser aus über **Port 4000** erreichbar (`http://ADRESSE-DES-SERVERS:4000`).
- **Als Desktop-Anwendung** — [**MateDesktop**](https://github.com/ProtossBlaster/MateDesktop) ist dasselbe
  Mate, verpackt für **macOS und Windows**, für alle, die weder Home Assistant noch Docker betreiben:
  herunterladen, öffnen, und derselbe Einrichtungsassistent erscheint. Unter Windows wird es **in einer
  `.zip`** ausgeliefert — erst entpacken, dann den Installer starten: Eine blanke `.exe` aus dem Internet
  hat bei SmartScreen noch keinen Ruf und wird beim Eintreten gestoppt. Der Webserver lauscht nur auf diesem
  Computer; für den Zugriff von einem anderen Gerät verwenden Sie Docker oder das Add-on.

Die Schritt-für-Schritt-Anleitungen zur Installation (Repository, Compose usw.) finden Sie im **README** des
Projekts und auf der **Docker-Hub**-Seite. Nach dem Start ist der *erste Zugriff* für beide gleich und wird hier
unten beschrieben.

> 📱 **Auf dem Handy.** Mate ist keine Handy-App und kann keine sein: Es muss über Jahre hinweg die
> Cloud abfragen, und ein Handy hält an, was im Hintergrund läuft. Sie können es aber **auf den
> Startbildschirm legen**: Öffnen Sie Mate im Browser des Handys und wählen Sie *Teilen → Zum
> Home-Bildschirm* auf dem iPhone bzw. *⋮ → Zum Startbildschirm hinzufügen* auf Android. Es bekommt
> Mates eigenes Symbol und öffnet sich im Vollbild, ohne Adress- und Werkzeugleiste — rund 110 px
> Bildschirm zurück. Es bleibt eine Verknüpfung zu dem Server, den Sie betreiben: Ist der aus,
> öffnet sie nichts.

> 🔒 **Backup.** Alle Daten von Mate liegen in einem dauerhaften Ordner (`/data`): die Datenbank, der
> Verschlüsselungsschlüssel der Geheimnisse (`secret.key`) und das Zertifikat. Wenn Sie ein Backup erstellen,
> **sichern Sie die Datenbank zusammen mit ihrer `secret.key`** — ohne den Schlüssel sind gespeicherte Passwörter
> und Token nicht mehr lesbar. Über die Seite Einstellungen können Sie jederzeit ein Backup der Datenbank herunterladen.
> Wenn Sie eine Datenbank **ohne** ihren Schlüssel wiederherstellen, schreibt Mate das jetzt namentlich ins Log —
> welche Geheimnisse es nicht lesen kann und was zu tun ist — statt später als Anmeldefehler zu scheitern.
> Fahrten, Ladevorgänge und Kosten sind nicht verschlüsselt und kommen immer zurück.


**Wie Mate aktualisiert wird.** Das Abzeichen **↑ vX.Y.Z** neben der Version, oben links, bedeutet,
dass auf GitHub eine neuere Release liegt (alle 6 Stunden geprüft). Es ist ein Hinweis, keine
Schaltfläche: Was du drückst, hängt davon ab, wie du Mate betreibst.

- **Home-Assistant-Add-on** — nichts von Hand zu tun. Home Assistant bietet das Update am Add-on
  selbst an, und es zu drücken ist die ganze Prozedur. Ist das Abzeichen noch nicht da:
  *Add-on Store → ⋮ → Nach Updates suchen*. Deine Daten (`/data`) bleiben, wo sie sind.
- **Docker** — das neue Image holen und den Container neu erstellen:

  ```
  docker pull ghcr.io/protossblaster/leapmotor-mate:latest
  docker compose up -d          # oder: docker rm -f <container> && docker run … wie zuvor
  ```

  Die Datenbank liegt im Volume, nicht im Image — es geht nichts verloren.
- **MateDesktop** — nichts herunterzuladen: Die App holt Mate **bei jedem Start** aus dem Repository,
  Schließen und erneutes Öffnen *ist* also das Update.

**Was sich in v3.14.2 ändert 🆕**

- **Zusammenführbare Fahrten werden nur einmal gezeichnet.** Die Ansicht schlug Paare vor, also
  erschien eine Fahrt zwischen zwei anderen doppelt. Eine Kette von Fahrten ist jetzt ein Block mit
  einem Verbinder zwischen je zwei Nachbarn — die Zusammenführung selbst bleibt unverändert.
- **Der Halt innerhalb einer zusammengeführten Fahrt ist im Diagramm markiert**, schattiert und mit
  seiner Dauer beschriftet: Er sieht nicht mehr nach Signalverlust aus.
- **Die Notiz eines zusammengeführten Ladevorgangs beschreibt die ganze Sitzung**, nicht nur das
  erste Stück.
- **Restzeit und „Ziel der geplanten Ladung"** heißen jetzt, was sie sind: das Ziel der LADEPLANUNG
  des Autos, und nur solange diese eingeschaltet ist. Das obere Limit aus der Auto-App meldet die
  Cloud nicht.
- **Die Einstellungen warnen, wenn der Erkennungsschwellwert über dem Strom liegt, den das Auto
  zieht.** Ein zu hoher Wert speichert nicht „keine Ladevorgänge" — er speichert den halben.
- **Das Diagnosepaket lädt auch vom Telefon herunter.** Es war eine Seitennavigation, die ein Home-
  Assistant-Webview stillschweigend verwirft; jetzt ist es ein normaler Download-Link.

**In v3.14.3–3.14.4 🆕** — mit zwei Autos erreicht ein **Befehl das Auto, das du gewählt hast, und ist für dessen Modell gebaut**. Bis zu diesen Versionen blieb die Sitzung zur Cloud auf dem zuerst gelisteten Fahrzeug: Verriegeln, Kofferraum, Fenster, Klima und die Ladebefehle gingen dorthin, egal was die Auswahl sagte — ebenso das Fahrzeugbild und die Verbrauchswerte aus der Cloud. Auch das Modell wurde von diesem Auto gelesen: bei einem Konto mit zwei **verschiedenen** Modellen wurden Fensterstellung, Klima und A/C-Aus nach den Regeln des falschen Autos gebaut. Bei einem Auto, oder bei zwei gleichen Modellen, ändert sich nichts.

**In v3.14.5 🆕** — zwei weitere Stellen antworteten noch für die ganze Installation statt für das gewählte Auto: die **zwischengespeicherten Verbrauchswerte** (man sah die Statistik eines Autos, wechselte innerhalb einer halben Stunde und bekam die Kilowattstunden des ersten) und der **Servicebeginn** der Wartung, dessen Übergabedatum und Kilometerstand von beiden Autos geteilt wurden — und daraus werden alle Fälligkeiten gerechnet. Bei einem Auto ändert sich nichts.

**In v3.14.6 🆕** — die Zeile **Sicherheit** erscheint nicht mehr bei Autos, die sie nicht melden. Der C10 sendet dieses Signal überhaupt nicht (an zwei C10 gemessen, einer davon über siebzehn Tage am Stück), und das Fehlen als Null zu lesen ergab *„Inaktiv“* — was in einer Sicherheitszeile heißt: *dein Auto ist nicht geschützt*. Ein Auto, das es meldet, etwa der B10, bleibt unverändert.

---

## 4. Erster Start: die geführte Einrichtung

Beim ersten Zugriff zeigt Mate einen **Assistenten** (geführtes Verfahren). Oben können Sie die Sprache wählen
(🇩🇪 Deutsch). Dann:

### Schritt 0 — Wählen Sie, wie Sie beginnen

Zwei Schaltflächen:

- **▶ Mein Auto einrichten** — die eigentliche Einrichtung (weiter unten).
- **🧪 Demo ausprobieren** — wechselt in den Demo-Modus mit Beispieldaten. Sie können jederzeit aussteigen.

### Schritt 1 — Anmeldung am Konto

Geben Sie ein:

- **E-Mail des Leapmotor-Kontos**
- **Passwort**
- **Bedien-PIN** (4 Stellen)

> ⚠️ Hier erinnert Sie Mate daran, ein **nur für Mate bestimmtes Konto** zu verwenden (siehe
> [Voraussetzungen](#2-bevor-sie-beginnen-die-voraussetzungen)).

Drücken Sie **🔍 Mein Auto erkennen**. Mate prüft die Zugangsdaten und liest aus der Cloud **Modell und
Fahrgestellnummer (VIN)**. Wenn alles gut geht, sehen Sie eine Karte „Auto erkannt" mit `Leapmotor <Modell> · VIN
···xxxxxx`.

### Schritt 2 — Batterie

Je nach Modell:

- Wenn die europäische Version **nur eine einzige Variante** der Batterie hat, erkennt Mate sie selbst (z. B. T03 →
  37,3 kWh);
- wenn es **mehrere Varianten** gibt (z. B. B10 Pro 56,2 kWh / Pro Max 67,1 kWh; C10 RWD 67,0 / AWD 81,9), wählen
  Sie Ihre;
- wenn die Erkennung nicht gelingt, können Sie die **Kapazität von Hand eingeben** (in kWh).

> Die angegebene Kapazität ist die **nutzbare/netto** (die, die für Verbrauch und Kosten wirklich zählt) und kann
> später jederzeit unter Einstellungen → Batterie korrigiert werden.
> Daneben steht die **SoH-Referenz**: die Neukapazität, an der die Batteriegesundheit gemessen wird.
> Mate erfasst sie beim ersten Speichern der Kapazität und rührt sie danach nicht mehr an — damit ein
> gemessener (bereits gealterter) Wert die Gesundheit nicht auf ~100 % zurücksetzt und die Alterung
> verbirgt. Wurde sie falsch erfasst, kann die Gesundheit über 100 % liegen: dort korrigierbar.
> Mit mehreren Autos hat jedes seine eigene: das Feld zeigt die des ausgewählten Autos.

> **Wenn ein Standardwert von Mate inzwischen widerlegt wurde 🆕**, sagt es Einstellungen → Akku
> an Ort und Stelle und bietet den korrigierten Wert per Schaltfläche an — er wird nie hinter
> deinem Rücken überschrieben. Heute betrifft das den **C10 RWD**: 69,9 kWh ist der
> Typenschildwert, echte Ladevorgänge ergeben netto 67,0.

### Schritt 3 — Verbinden

Drücken Sie **Verbinden & starten**. Mate speichert die Konfiguration, verbindet sich und führt Sie zur
**Übersicht**. Ab diesem Moment beginnt der „Poller", im Hintergrund Daten zu sammeln: Die ersten Fahrten und
Ladevorgänge erscheinen nach und nach, während Sie fahren und laden.

---

## 5. Die Oberfläche kennenlernen

Die Oberfläche besteht aus:

- **Seitenmenü (Sidebar)** — die Liste der Seiten (siehe unten): zuerst die meistgeöffneten, dann die übrigen in
  drei Gruppen, *Aktivität*, *Auswertung* und *Auto*. Auf kleinem Bildschirm öffnet es sich mit dem Symbol ☰.
- **Design und Breite des Menüs 🆕** — die drei Schaltflächen am Ende des Menüs wählen das Design: *Hell*, *Dunkel*
  (damit startet Mate) oder *Wie das Gerät*, das dem Telefon oder Computer folgt. Die Schaltfläche daneben klappt
  das Menü auf einem breiten Bildschirm auf seine Symbole ein. Beides bleibt in diesem Browser gespeichert;
  in MateDesktop bis D1.2.5 gilt es, bis Sie es schließen.
- **Kopfzeile (Header)** — Titel der Seite, ein eventueller **Hinweis auf ein verfügbares Update** (↑ vX.Y.Z) und
  die Schaltfläche **Jetzt aktualisieren**.
- **Schaltfläche „Jetzt aktualisieren"** — erzwingt ein sofortiges Auslesen des Fahrzeugzustands, ohne auf den
  automatischen Zyklus zu warten. Nützlich, nachdem Sie einen Befehl gegeben haben.
- **Streifen „nie eingerichtet" 🆕** — ein oranger Streifen oben auf jeder Seite, wenn ein Auto
  **von selbst** zu Mate gekommen ist, ohne den Assistenten zu durchlaufen: Das passiert dem **zweiten
  Auto** in einer Installation, in der die Anmeldung bereits erfolgt war. Solange niemand für es
  geantwortet hat, nutzt dieses Auto den **Standard-Akku seines Modells**, was seine kWh, seinen Preis
  je kWh und seinen Verbrauch verfälscht. Die Schaltfläche öffnet den Assistenten, wo Akku und PIN
  gewählt werden.

Am Ende des Menüs finden Sie **Einstellungen** und **Abmelden** — Letzteres *nur, wenn Sie ein
Zugangspasswort gesetzt haben*; es beendet die Passwort-Sitzung und sonst nichts. Ohne Passwort ist
es nicht da, weil es nichts zu beenden gibt.

**Um die PIN des Autos zu ändern 🆕** — wenn Sie sie am Auto ändern, muss nichts getrennt werden:
unter **Einstellungen → Fahrzeug** finden Sie unter der Kontoadresse die **Bedien-PIN dieses Autos**.
Jedes Auto hat seine eigene PIN, die am Auto eingestellt wird; bei zwei Autos wählen Sie zuerst das
Auto. Sie wird zweimal eingegeben, mit einem Auge zum Nachlesen, und gilt sofort — sowohl für Befehle
von der Seite als auch für die aus Home Assistant. Gewünscht von **@alextchao** (#225).

**Wenn zwei Leapmotor dasselbe Konto teilen 🆕** — in der Kopfzeile erscheint eine **Fahrzeugauswahl**,
neben dem Modell-Abzeichen. Sie ist erst ab dem zweiten Auto da: mit einem Leapmotor ändert sich gar
nichts. Wähle ein Auto, und alles folgt ihm — Übersicht, Statistiken, Fahrten, Ladevorgänge,
Berichte, die Befehle, die dieses Auto zulässt, und seine Home-Assistant-Entitäten. Deine Wahl
bleibt gespeichert. Auf dem Telefon steht die Auswahl im ☰-Menü, unter der Überschrift.

Die Einstellungen bleiben gemeinsam, weil sie unter einem Dach selten abweichen: Preise, Währung,
Zeitzone, Zuhause-Position. Was dem Auto gehört, bleibt beim Auto — seine Akkukapazität, seine
**Bedien-PIN**, sein **A-Better-Route-Planner-Token**, ob es ein Range-Extender ist, was man ihm befehlen kann und welche Sensoren es
wirklich hat. Beide Autos betreut **ein einziges Mate**: ein Poller, eine Datenbank, eine Sitzung zur
Leapmotor-Cloud, statt zweier Installationen, die sich gegenseitig abmelden.

**Um das Leapmotor-Konto zu trennen** — etwas ganz anderes — gehen Sie zu **Einstellungen → Fahrzeug
→ 🔓 Abmelden**. Das löscht die gespeicherten Zugangsdaten und öffnet den Einrichtungsassistenten
erneut; Zertifikat, Fahrten und Ladevorgänge bleiben.

Viele Seiten **aktualisieren sich von selbst** etwa alle 30 Sekunden, sodass die „lebendigen" Werte (Status,
laufender Ladevorgang…) frisch bleiben, ohne die Seite neu zu laden.

Ein Kalender hält den angezeigten Monat in der Adresse der Seite, sodass ein Neuladen — das der Seite
oder Ihres — diesen Monat mit dem geöffneten Tag oder Zeitraum zurückbringt; **Zu heute springen** kehrt
zum aktuellen Monat zurück. **Batteriezustand** hält ebenso die auf seinen beiden Diagrammen gewählten
Ansichten in der Adresse.

**Sprache, Währung und Einheiten** ändern Sie unter *Einstellungen → 🌍 Sprache & Währung*:

- **Sprache:** Italiano, English, Français, Deutsch, Polski, Nederlands, Português, Español, Čeština, Hrvatski.
  *(Ein geschriebenes Handbuch wie dieses gibt es auf Deutsch, Englisch, Italienisch, Französisch und Spanisch.)*
- **Währung:** für die Kosten (€, £, …).
- **Einheiten:** metrisch (km, °C) oder imperial UK/US (Meilen, °F). Die Daten bleiben immer in km/°C gespeichert;
  es ändert sich nur, wie sie **angezeigt** werden.

---

## 6. Die Seiten, eine nach der anderen

Die Reihenfolge hier unten entspricht der des Seitenmenüs.

### Übersicht
**(Menü: Übersicht)** — Die Startseite. Oben gibt es eine **Hauptkarte** mit dem Bild des Autos und dem
Live-Status:

- **Ladestand (SoC)** und geschätzte Reichweite;
- **Statussymbole**, die die Farbe wechseln: Verriegelung (grün = verriegelt, bernsteinfarben = offen),
  Kofferraum (rot, wenn offen), Fenster (violett, wenn offen), Klima usw.;
- **Schnellbefehle** (schließen/öffnen, Auto finden…), die bereits den aktuellen Zustand „kennen";
- wenn das Auto **lädt**, zeigt eine **Animation** den Energiefluss und ein Schild mit der Schätzung der Zeit
  „bis X %" (X = das Ladelimit, das Sie im Auto eingestellt haben);
- ein Schild **„Kabel angeschlossen (Lädt nicht / Laden abgeschlossen)"**, wenn das Kabel eingesteckt ist, aber gerade nicht
  aktiv geladen wird; *Laden abgeschlossen*, sobald der Akku das im Auto eingestellte Ladelimit erreicht
  hat. Daneben erscheint, wenn ein **geplantes Laden** eingestellt ist, das
  Zeitfenster des Autos (zum Beispiel **„Laden 01:50 – 12:00"**) — die Antwort auf „das Kabel
  steckt, warum wird nicht geladen?".

Wenn das Auto über den **V2L-Adapter** (Vehicle-to-Load) ein externes Gerät versorgt, erscheint ein **V2L-Block**
mit dem **Status** (Aktiv / Inaktiv) und zwei Zeilen, jede mit ihrer Leistung und der Energie der Sitzung:
**Aus der Batterie** ist, was das Auto misst: alles, was die Batterie verlässt, für Ihr Gerät und für das Auto
selbst. **Am Verbraucher, geschätzt** ist dieser Wert abzüglich des Eigenverbrauchs des Autos und trägt ein **~**
davor. Das Auto sagt nicht, wie viel an der Steckdose ankommt; Mate zieht deshalb ab, was es unmittelbar vorher
verbraucht hat, und nie weniger als 300 W. Der Eigenverbrauch schwankt, bei kleinen Lasten kann die Schätzung daher
weit danebenliegen: Bei einem B10, der ein Haus über einen Zähler versorgte, schätzte Mate 60 Wh, wo der Zähler 45
maß, während 118 die Batterie verließen. Für einen genauen Wert setzen Sie einen Zähler an die Last.
Die Leistung ist der Durchschnitt der letzten Minute, und der Balken reicht bis 3500 W. Der Block aktualisiert sich
etwa alle **10 s**, solange eine Sitzung läuft. Verliert das Auto das Netz, wird nichts gezählt, bis es wieder da
ist. Er ist **schreibgeschützt**: V2L wird am Auto gestartet (Gang auf **P** + ein angeschlossenes Gerät), nicht aus
Mate.

Weiter unten finden Sie Ministatistiken und einen **Indikator für die „Fahrzeug-Reaktion"** (ein Punkt
🟢/🟡/🔴, ⚪ wenn keine Daten vorliegen): Er fasst zusammen, wie zuverlässig das Auto auf die zuletzt gesendeten
Befehle reagiert hat.

Die Karte **Letzte bekannte Position** zeichnet auch den GPS-Verlauf der letzten Fahrt von heute — unterwegs
den der laufenden Fahrt —, so wie ihn das Detail der Fahrt zeigt.

**Der letzte Ladevorgang nennt beides 🆕** — die Kachel **Letzter Ladevorgang** führt dieselbe Zahl
wie seine Zeile in Ladevorgänge: zu Hause, mit einem Wallbox-Zähler, die kWh **🔌 Wallbox (zu zahlen)**, darunter
das, was im Akku ankam — *🔋 12,0 kWh in der Batterie (DC) · Wirkungsgrad 81 %*; anderswo die Zahl
der Batterie, mit den kWh der Ladesäule in einer eigenen Zeile, wo Sie sie eingetragen haben. Die
Kosten darunter sind die Kosten der Zahl darüber. Früher stand dort nur die Zahl der Batterie,
neben Kosten, die auf der anderen gerechnet waren.

**Die Reichweite bei Ihrem Ladelimit — und bei 100 % 🆕** — unter der geschätzten Reichweite zeigt
Mate, wie weit das Auto **bei dem Limit käme, auf das Sie wirklich laden** (etwa 80 %), daneben den
Wert bei 100 %. Meldet das Auto kein Limit unter 100, steht dort nur eine Zeile, damit dieselbe Zahl
nie zweimal erscheint.

**Die Außentemperatur, aus dem Wetter 🆕** — die Leapmotor-Cloud sendet die Innenraumtemperatur, aber
nie die Luft draußen, und die offizielle App auch nicht. Ist der Schalter an, fragt Mate, solange das
Auto wach ist, [Open-Meteo](https://open-meteo.com) zu seiner Position — höchstens alle 20 Minuten
oder alle 10 km, je nachdem, was zuerst eintritt — und zeigt den Wert neben dem Innenraumwert. Es ist
**standardmäßig aus**, weil die Abfrage die Position des Autos an Open-Meteo sendet: Der einzige
Schalter liegt unter *Einstellungen → Standardwerte für Fahrten*. Derselbe Wert wird zu einer
**Außentemperatur**-Entität in Home Assistant und gibt jeder Fahrt Messungen unterwegs, aus denen
ihre höchste und niedrigste Temperatur stammt. Sendet die Cloud keine GPS-Position, nimmt Mate die
letzte, die es hatte, aber nur, solange sich der Kilometerstand nicht geändert hat; ein Auto, das ohne
GPS gefahren wird, behält den letzten Wert.

#### Die drei Temperaturen: Innenraum, A/C-Ziel, Batterie
Nicht jeder Leapmotor sendet alle drei. Mate unterscheidet **drei verschiedene Situationen**, denn sie
zu verwechseln erzeugt absurde Werte:

- **der Sensor ist vorhanden, dieses Update hat ihn aber nicht mitgebracht** → die Zeile bleibt und
  zeigt **„—"**;
- **die Null ist ein echter Messwert** (ein Batteriepaket tatsächlich bei 0 °C, im Winter) → Mate zeigt
  **0 °C**, denn das ist der Messwert, auf den es am meisten ankommt;
- **das Auto sendet diesen Sensor nie** → die Zeile wird **gar nicht angezeigt**, und die zugehörige
  Home-Assistant-Entität wird **entfernt**.

Der letzte Fall ist **gemessen, nicht aus dem Modell abgeleitet**: Mate sagt es erst nach etwa einer
halben Stunde Updates, in denen dieser Wert nie eingetroffen ist — eine frische Installation zeigt also
alle Zeilen, und wenn ein Sensor zu antworten beginnt, **kommt die Zeile (und die Entität) von selbst**
innerhalb weniger Stunden zurück.

Wenn Sie die Temperaturbedingung in **Fahrzeug vorbereiten** nutzen („nur über 25 °C vorkühlen"), löst
eine **unbekannte** Temperatur die Vorbereitung nicht aus und schreibt das ins Protokoll. Früher galt sie
als 0 °C, sodass bei einem Auto ohne Innenraumsensor die Bedingung „unter 5 °C" bei **jedem Update, das
ganze Jahr über** erfüllt war.

### Fahrten
**(Menü: Fahrten)** — Die Liste Ihrer Fahrten, eine pro Fahrt. Für jede Fahrt sehen Sie **Strecke, Dauer,
Verbrauch (kWh/100 km), zurückgewonnene Energie** beim Bremsen und die geschätzten **Kosten**.

- Wenn Sie auf eine Fahrt klicken, öffnen Sie das **Detail** mit dem **GPS-Verlauf** auf der Karte und den Daten
  dieser einzelnen Fahrt.
- Die Überschrift eines im Kalender geöffneten Tages zeigt, wie viel Akku seine Fahrten verbraucht haben:
  *84,4% → 51,6% (−32,8%)*, oder bei einer Ladung zwischen den Fahrten *−45,3%* verbraucht und *⚡ +40,2%* geladen,
  dazu die Fahrzeit des Tages. Auf dem Handy zeigt auch die Zeile jeder Fahrt ihren Akkustand,
  *84,4→51,6% (−32,8%)*, unter der Dauer.
  Umschalt-Klick, Ziehen der Maus über die Tage oder, auf dem Handy, Gedrückthalten eines Tages öffnet
  **mehrere Tage auf einmal**: eine Überschrift für den ganzen Zeitraum, darunter jeder Tag mit seiner eigenen.
- Sie können zwei versehentlich getrennte Fahrten **zusammenführen** (Zusammenführen 🔗) oder sie wieder
  **trennen** und eine Fahrt **löschen**.
- Kurze Pausen (Ampeln, Staus) **trennen** eine Fahrt **nicht**: Eine Fahrt bleibt eine einzige Zeile.
- **Eine von der Cloud verlassene Fahrt endet, als das Auto zuletzt gesprochen hat.** Bricht die
  Verbindung während der Fahrt ab, schließt Mate die Fahrt nach einer halben Stunde selbst — datiert
  sie aber auf die **letzte echte Nachricht**, nicht auf den Moment, in dem es das bemerkt hat. So
  enthält die Dauer keine halbe Stunde Stille und die Durchschnittsgeschwindigkeit bleibt ehrlich.
- **Ein Verbindungsabbruch lässt keine Fahrt offen.** Verliert Mate während der Fahrt die Cloud und
  fährt das Auto noch, wenn die Verbindung binnen einer halben Stunde zurückkommt, läuft die Fahrt
  einfach weiter. Steht das Auto dann schon oder lädt es, endet die Fahrt dort, und die Kilometer
  aus der Lücke gehören zu ihr. Nach einer längeren Stille endet die Fahrt bei der letzten Nachricht
  des Autos davor, und die Kilometer danach werden wie alle anderen behandelt, die ohne Verbindung
  gefahren wurden.
- **Eine Fahrt endet, wenn das Auto endet 🆕.** Eine Fahrt wird mit der Messung geschlossen, die das
  Auto **ausgeschaltet** zeigt, und aus dieser Messung stammt ihr Ende: Uhrzeit, Ladestand,
  Kilometerstand, Position und Kraftstoff. **In P zu warten, während das Auto an bleibt, ist deshalb
  ein Halt innerhalb der Fahrt** und nicht ihr Ende – jemanden abholen und zurückfahren ist eine
  Fahrt und nicht zwei, und der offizielle Verbrauch, den die Cloud vom Einschalten bis zum
  Ausschalten misst, gehört dann ganz zu dieser einen Fahrt, ohne zusammenzuführende Hälften. Es ist
  die erste Messung, die das Auto ausgeschaltet *gesehen* hat; nach einer Verbindungslücke liegt sie
  deshalb später als das Ausschalten selbst. Ein Auto, das nicht meldet, ob es an ist, wird wie
  bisher nach etwa einer Minute in P geschlossen – ebenso eine Fahrt, deren Messung in P ein Bild
  ist, das die Cloud seit einer halben Stunde wiederholt. Das Ende bleibt bei der letzten Messung,
  wenn der Messung beim Ausschalten etwas fehlt oder eine spätere einen anderen Kilometerstand
  zeigt. Findet Mate beim Neustart eine noch offene Fahrt vor, während das Auto schon steht,
  schließt es sie an ihrem letzten aufgezeichneten Punkt; eine Fahrt, die einen halben Tag in P
  steht, während sich das Auto weiter als eingeschaltet meldet, wird dort geschlossen, wo es
  stehengeblieben ist.
- **Kilometer, die Mate nicht gesehen hat, werden keiner Fahrt davor oder danach zugeschlagen.**
  Reißt die Verbindung zur Cloud länger ab als eine kurze Lücke innerhalb einer Fahrt (siehe oben),
  fährt das Auto weiter, Mate sieht es aber nicht; kehrt die Verbindung zurück, findet es nur einen
  weitergelaufenen Kilometerstand vor. In diesem Sprung können das Ende einer Fahrt, eine Pause und
  der Beginn einer weiteren stecken, und **nichts sagt, wie es sich aufteilt**. Steht das Auto dann,
  ist der Ladestand nicht gestiegen und wurde in dieser Zeit kein Ladevorgang erkannt, baut Mate aus
  dem Sprung allein eine Fahrt ohne Route nach. Andernfalls (wenn schon eine neue Fahrt läuft, das
  Auto lädt oder der Ladestand gestiegen ist) ordnet Mate die Kilometer niemandem zu. Eine Zeile
  über dem Kalender nennt Kilometer, Ladung und Kosten dieses Monats, die Seite **Statistiken** die
  Gesamtsumme: *gemessen, aber keiner bestimmten Fahrt zuzuordnen — deshalb aus Strecken, Verbrauch
  und Kosten herausgehalten.*
  ⚠️ Darum kann Mates eigene Summe unter dem Kilometerstand des Autos liegen: die Differenz ist
  genau diese Zeile.
- **Offizieller Verbrauch aus der Cloud 🆕** — sofern vorhanden, stammen **Verbrauch, Effizienz und
  Kosten** einer Fahrt aus der **offiziellen Leapmotor-Angabe** (der echten Aufteilung **Fahren / Klima /
  Sonstiges**) statt nur aus der Batterie-%-Schätzung. Direkt nach einer Fahrt sehen Sie die Schätzung mit
  dem Hinweis **⏳ vorläufig**; sobald die Cloud die Daten verarbeitet hat (meist einige Dutzend Minuten),
  wird sie **von selbst** durch den offiziellen Wert ersetzt und die **Aufschlüsselung** erscheint im
  Detail. Ältere Fahrten haben eine Schaltfläche **„Mit offiziellen Daten umwandeln“**. Wenn die Cloud die
  Daten einer Fahrt nicht hat (kommt vor, bei jedem vernetzten Auto), bleibt die **Schätzung** — kein
  Fehler. **Immer aktiv**, keine Einrichtung.
- **Höhenmeter und Außentemperatur.** Die Leapmotor-Cloud liefert weder das eine noch das andere:
  Ein paar Minuten nach dem Ende einer Fahrt gleicht Mate deren GPS-Spur mit
  [Open-Meteo](https://open-meteo.com) ab (kostenlos, ohne Schlüssel, ohne Konto). Das Detail
  bekommt dadurch eine **Höhenlinie im Diagramm Fahrtdaten**, die **überwundenen und abgefahrenen**
  Höhenmeter (Zeile *Anstieg / Abstieg*; ihr ⓘ sagt, wie sie gezählt werden) sowie die **höchste und
  niedrigste** Temperatur der Fahrt — kein Mittelwert, sodass eine Auffahrt vom Tal zum Pass den
  echten Abfall zeigt. Zusammen erklären die beiden einen guten Teil des Verbrauchs einer Fahrt:
  Steigen kostet Energie, Kälte kostet Reichweite. Fahrten, die vor dieser Funktion aufgezeichnet
  wurden, haben eine Schaltfläche **Höhenprofil berechnen**, und die automatische Abfrage lässt sich in
  *Einstellungen → Fahrt-Standardwerte → Höhenprofil und Temperatur der Fahrt* abschalten. Ist der Schalter für die Außentemperatur an (siehe *Übersicht*), stammen
  die Temperaturen der Fahrt aus den **unterwegs** genommenen Messungen; diese nachträgliche Abfrage
  bleibt der Rückfall für ältere Fahrten 🆕.
- **Wind und Wetter 🆕.** Mit derselben GPS-Spur fragt Mate Open-Meteo, wie das Wetter während der
  Fahrt war. *Wetter* ist der bedeutendste Zustand, mit dem mittleren Regen pro Stunde und der
  Bewölkung; *Wind* die mittlere Geschwindigkeit in 10 m Höhe, woher er wehte (der Pfeil zeigt, wohin)
  und die stärkste Böe; *Gegen-/Rückenwind* der Teil, der dem Auto entgegen oder von hinten wehte, im
  Mittel über die Strecke: Eine Hin- und Rückfahrt bei gleichmäßigem Wind liegt nahe null. Die Werte
  sind stündlich, eine kurze Fahrt hat also die ihrer Stunde. Auch bereits aufgezeichnete Fahrten
  werden ergänzt, bis zu zwölf alle fünf Minuten; eine ohne GPS-Spur oder mit höchstens 300 m behält
  den Strich. Gesendet werden höchstens fünf Punkte der Strecke und die Tage der Fahrt, nur solange der
  Schalter für das Höhenprofil an ist; *Einstellungen → Fahrt-Standardwerte → Wind und Wetter der Fahrt*
  schaltet nur das Wetter ab.
- **Fahrzeit und Standzeit 🆕.** Unter der Dauer teilt das Detail sie in Fahrzeit und Standzeit
  während der Fahrt (Ampeln, Stau), aus Mates Messungen im Abstand einiger Sekunden. Eine Pause
  zwischen zusammengeführten Fahrten zählt zu keinem von beiden, und eine Lücke in den Messungen
  erscheint als *ohne Daten*, statt einem der beiden zugeschlagen zu werden.
- **Median-Tempo 🆕.** Unter dem Ø-Tempo nennt das Detail den Median derselben Messungen während der
  Fahrt, also das Tempo, unter dem die Hälfte von ihnen lag. Ein kurzes schnelles Stück hebt den
  Durchschnitt einer Stadtfahrt, während der Median ihr übliches Tempo behält.
- **Höchstgeschwindigkeit vom Auto 🆕.** Wird der Cloud-Datensatz des Autos einer Fahrt zugeordnet
  (derselbe, der den offiziellen Verbrauch liefert), zeigt das Detail die vom Auto selbst gemessene
  Höchstgeschwindigkeit. Mates eigene Messungen liegen einige Sekunden auseinander und verpassen
  kurze Spitzen — bei einem B10 um bis zu 21 km/h —, daher behält eine Fahrt ohne diesen Datensatz
  den gemessenen Wert, markiert mit einem ⓘ.
- **Max. Leistung und max. Rekuperation 🆕.** Das Detail nennt die höchste von der Batterie
  abgegebene und die höchste beim Bremsen zurückfließende Leistung, aus Spannung und Strom der
  Batterie, die Mate bei jeder Aktualisierung liest. Die Messungen liegen einige Sekunden
  auseinander, eine kurze Spitze dazwischen entgeht also: Die Werte sind eine Untergrenze, und das ⓘ
  daneben sagt das. Bei einem Range-Extender nicht angezeigt, wie die Rekuperation.
- **Batterietemperatur 🆕.** Das Auto meldet eine einzige Batterietemperatur — die seiner kältesten
  Zelle, in ganzen Grad —, und das Detail zeigt ihre Werte während der Fahrt als eine Spanne vom
  niedrigsten zum höchsten, etwa 19 – 22 °C; das ⓘ neben der Zeile sagt, dass es die kälteste Zelle
  ist. Im Winter zeigt die Spanne, wie kalt die Batterie war und wie weit die Fahrt sie erwärmt hat.
- **Diagramm Fahrtdaten 🆕.** Das Diagramm unter der Karte heißt *Fahrtdaten* und ist in Streifen
  geteilt, die eine Zeitachse, eine Cursorlinie und ein Hover-Fenster gemeinsam haben, darin die
  Linien nach Streifen gruppiert: **Fahrt** (Geschwindigkeit und Batterieleistung — über null
  abgegeben, unter null zurückfließend), **Batterie** (SoC und vom Auto geschätzte Reichweite) und
  **Höhe mit Batterietemperatur** (der kältesten Zelle). Ein Streifen hat höchstens zwei Skalen, je
  eine pro Seite, jede mit der Einheit oben und den Zahlen in der Farbe ihrer Linie. Der Name jeder
  Linie über ihrem Streifen schaltet sie ein und aus — ein leeres Quadrat steht für eine ausgeschaltete
  Linie —, und ein Streifen, dessen Linien alle aus sind, klappt zu. Anfangs sind alle Linien
  eingeschaltet; die Auswahl merkt sich der Browser für alle Fahrten. Das Hover-Fenster beginnt mit
  der Uhrzeit auf die Sekunde und der Minute der Fahrt. Während das Auto fährt, steht dasselbe Diagramm
  live oben auf der Seite Fahrten, unter *🚗 Fahrt*: es nennt, wann die Fahrt begann und bei welchem
  Ladestand, wie weit das Auto bisher gefahren ist, und wächst mit jeder Abfrage.

- **Wo eine Fahrt begann und endete 🆕** — die Zeile einer Fahrt zeigt **„A → B“**, und die
  *Fahrtübersicht* auf ihrer Seite nennt beide Enden. Ein Ende in einem Ihrer **Ladeorte** zeigt dessen
  Namen mit dem Zusatz „(Ladeort)“, ein umbenannter Ladeort benennt diese Fahrten also um; anderswo ist es
  die Adresse (ein Geschäft oder eine Tankstelle mit Namen, sonst Straße und Hausnummer, dann der Ort).
  Mate sucht sie kurz nach dem Ende einer Fahrt beim in *Einstellungen → Adresssuche* gewählten Dienst, wo
  ein Schalter diese Suche abstellt. Eine fehlende Adresse, etwa bei einer älteren Fahrt, sucht 🧭 in der
  *Fahrtübersicht* sofort. Das Suchfeld findet eine Fahrt über jedes ihrer Enden. Mate schreibt keine
  Adressen mehr in die Notiz einer Fahrt, die Ihnen gehört; früher geschriebene Notizen bleiben, wie sie
  sind.
- **Ihre Notiz + Fahr-Tags 🆕** (#107) — im Detail einer Fahrt können Sie eine **freie Notiz** (Verkehr,
  Wetter, Streckentyp, jede Anmerkung) schreiben und den verwendeten **Fahrmodus** (Comfort / Normal /
  Sport) sowie **One-Pedal** (ein/aus) angeben. Mate kann sie nicht vom Auto lesen — Leapmotor sendet sie
  nicht an die Cloud — Sie tragen sie also von Hand ein; sie helfen zu erklären, warum zwei ähnliche
  Fahrten unterschiedlich verbraucht haben.

- **Ein gesuchter Zeitraum summiert sich selbst 🆕** — die Datumsfilter konnten schon immer jedes
  Fenster auswählen, aber die Ergebnisse listeten ihre Karten und summierten nichts: Ein
  Abrechnungszeitraum, der kein Kalendermonat ist, musste von Hand addiert werden. Über den
  Ergebnissen stehen jetzt **Fahrten, km und Kosten** dieses Zeitraums — dieselben Zahlen, aus
  derselben Quelle wie die Monatszeile über dem Kalender.

### Ladevorgänge
**(Menü: Ladevorgänge)** — Die Liste der Ladevorgänge. Für jede: **hinzugefügte Energie (kWh)**, **Spitzenleistung**,
**Typ** und **Kosten**, mit dem **tatsächlichen €/kWh** gut sichtbar.

- **Ein Ladevorgang ist eine Zeile 🆕** — die Liste liest sich wie die der Fahrten, mit einer Miniatur der
  Ladekurve in jeder Zeile: oben die Leistung (kW), darunter der Ladestand (%). Ein Klick auf eine Zeile
  öffnet darunter den Rest: die Energie im Detail, das Diagramm, Ihre Notiz und die Aktionen. Typ, 🆓, ✎
  und 📍 werden direkt in der Zeile bearbeitet. **Alle aufklappen** in der Überschrift eines Tages, eines
  Zeitraums oder einer Suche öffnet jede Zeile, **Alle zuklappen** schließt sie.

Der Typ ist mit einem Etikett klassifiziert:


- **Das Banner „zu bestätigen" bringt Sie hin 🆕** (#240) — wenn ein Ladevorgang ohne Typ endet,
  erscheint oben auf der Seite ein Streifen. **Klicken Sie darauf**: er öffnet den Ladevorgang an
  seinem Tag im Kalender und hebt ihn hervor, statt Sie den Tag suchen zu lassen.
- **Wenn ein Teil der Seite nicht lädt 🆕** — mehrere Blöcke in Mate füllen sich erst kurz nach dem
  Öffnen der Seite. Scheitert einer davon, **sagt er es jetzt darunter**, mit dem Fehler und einem
  **Erneut versuchen**, statt eine leere Fläche ohne Erklärung zu hinterlassen.
- **Zuhause** (Ihre Wallbox **oder eine Haushaltssteckdose**), **AC** (öffentlicher Wechselstrom),
  **Schnell/FAST** (DC), **HPC** (Ultraschnellladung) und **Gratis**; unten im Menü **✎ Manuell** für
  den gezahlten Gesamtbetrag (siehe unten). Ein Ladevorgang, den noch niemand bestätigt hat, steht
  auf **❓ Zu bestätigen**, bis jemand einen Typ wählt.
- **Zuhause bedeutet nicht Wallbox.** *Zuhause* sagt, **wo** Sie geladen haben, nicht woraus — auch
  eine gewöhnliche Steckdose in der Garage ist ein Ladevorgang zuhause. Für die Abrechnung macht das
  einen Unterschied: Ist der Zähler einer Wallbox eingebunden (siehe *Wallbox* weiter unten), wird
  der Ladevorgang über die **vom Zähler gelieferte Energie** abgerechnet; ohne ihn über die **in der
  Batterie angekommene Energie**, genau wie ein öffentlicher Ladevorgang. Dazwischen liegt der
  Wärmeverlust des Ladegeräts, typischerweise 10–15 %.
- **✎ Manuell — der gezahlte Gesamtbetrag** — für öffentliche Ladesäulen mit komplizierten Tarifen
  (Abonnements, Sitzungskosten…) tragen Sie **den tatsächlich gezahlten Gesamtbetrag von Hand
  ein**: Typ-Menü öffnen, den Betrag in der Zeile **✎ Manuell** ganz unten eintippen, **OK** (das
  **✎** neben dem Typ ist dasselbe Feld). Er überschreibt die automatische Schätzung und **lässt
  den Typ des Ladevorgangs unangetastet**: Ein Ladevorgang ohne Typ liest sich dann als
  **✎ Manuell** und wartet nicht mehr auf Bestätigung, einer mit Typ behält ihn. Die Kosten in der
  Zeile tragen den Vermerk **eingegeben** statt **geschätzt**, und *Zurücksetzen* im ✎ holt den
  berechneten Wert zurück. Ladevorgänge, die Sie vor v3.16.0 so eingetragen haben, lesen sich wieder
  als **✎ Manuell**, mit ihrem Preis: Es ist nichts zu tun.
  Das ✎ öffnet sich mit dem aktuellen Betrag, und **OK** ohne Änderung speichert nichts.
- **Zuhause / Öffentlich 🆕** — neben der Karte *AC-/DC-Verteilung* steht eine zweite:
  **Zuhause**, **Öffentlich**, **🆓 Gratis**, **✎ Manuell** und **Zu bestätigen**, als Ring und je eine
  Kachel (die letzten drei nur, wenn es welche gibt). Sie ergeben immer die Zahl der Ladevorgänge
  darüber: Ein Ladevorgang mit von Hand eingetragenem Preis zählt nicht als öffentlich, einer vom Typ
  Gratis auch nicht, und einer, der noch auf seinen Typ wartet, erscheint als wartend. Ein als gratis
  markierter Heimladevorgang bleibt unter Zuhause.
- **Ein von der Cloud verlassener Ladevorgang endet, wenn zuletzt Strom floss 🆕** (#289) — schläft
  das Auto mit gestecktem Kabel ein, sagt die Cloud das nicht: Sie wiederholt weiter die letzte
  Nachricht, die sie hat, und darin gilt das Kabel nach wie vor als gesteckt. Der Ladevorgang blieb
  offen, bis das Auto wieder aufwachte — vier Stunden als neunzehn verbucht, und in der Liste war
  bis zum Abschluss nichts zu sehen. Nach einer halben Stunde ohne neue Nachricht schließt Mate ihn
  nun selbst und datiert ihn auf die **letzte Messung mit tatsächlichem Strom**: Die Dauer enthält
  die Nacht des Schweigens nicht mehr. Eine Pause der Wallbox bleibt unangetastet — dort ist das
  Auto wach, und die Nachrichten kommen weiter.
- **Die kWh der Ladesäule 🆕** (#222) — an einer öffentlichen Ladesäule hat Mate **keinen Zähler**: es
  liest nur, was in die Batterie ging, während die Säule abrechnet, was aus ihrem eigenen Zähler kam.
  Diesen Wert können Sie eintragen: in der geöffneten Zeile, unter der Energie, gibt es ein **✎**; das
  Feld **öffnet sich nur, wenn Sie es öffnen**, und ist **immer leer** — ein versehentlicher Klick
  ändert also nichts, und ein leeres OK lässt alles wie es war. *Entfernen* nimmt einen falschen Wert
  zurück. Von da an **bepreist** diese Zahl die Ladung, genau wie der Wallbox-Zähler zu Hause, und
  zeigt den **Wirkungsgrad** (wie viel das Bordladegerät in Wärme umgewandelt hat). Die Energie, die
  Mate ausweist, bleibt die **an der Batterie gemessene**. Bei einem **zusammengefügten Ladevorgang**
  deckt die eingetragene Zahl die Teile ab, für die sie eingetragen wurde — eine später hinzugefügte
  Sitzung zählt für sich — und wenn die Teile auf unterschiedlichen Zahlen abgerechnet werden (der
  Zähler erfasste einen Teil und den anderen nicht, oder Sie trugen die Zahl vor dem Zusammenfügen
  auf einem Teil ein), führen die Zeile und die Übersicht die Summe, unter dem Wort *geliefert*, und
  das €/kWh teilt durch sie 🆕. Wirkungsgrad und Verlust neben den eingetragenen Zahlen erscheinen
  nur, wenn diese Zahlen jeden Teil abdecken. Ein Zähler, der nur einen Teil erfasst hat, lässt Sie
  die eingetragene Solarenergie weiterhin sehen und korrigieren.
- **Was gezählt wird und was nicht 🆕** — eine Ladung erscheint in diesen Vergleichen nur, wenn sie
  **beide** Werte hat, den des Zählers und den der Batterie. Mit nur einem von beiden käme das
  Verhältnis über 100 %, was keine Ladestation kann. **Laufende Ladungen bleiben außen vor**: eine
  Sitzung, die noch ankommt, hat noch keine Summe zum Vergleichen und zählt mit, sobald sie endet.
- **Der Monat nennt beides 🆕** — über dem Kalender: *„154,93 kWh geliefert · 142,57 in der Batterie"*.
  Das Erste kam aus den Zählern (Wallbox oder die von Ihnen eingetragenen kWh), das Zweite kam im
  Akku an. Dazwischen liegt der Umwandlungsverlust, den Sie bezahlen.
  **Gesamtenergie** auf der Ladeseite und **Geladene Energie** in der Statistik sind dieselbe
  *gelieferte* Zahl, mit *in der Batterie* darunter, wenn die beiden sich unterscheiden. Eine Regel
  für jede Summe: der Wallbox-Zähler, wo es einen gibt, die eingetragenen kWh der Ladesäule, wo Sie
  sie eingetragen haben, sonst die Zahl der Batterie.
- Auch Ladevorgänge, die stattgefunden haben, während das Auto ausgeschaltet/offline war, werden aus dem Sprung des
  Ladestands **rekonstruiert**.
- **Ihre Notiz 🆕** (#107) — jeder Ladevorgang hat eine **freie Notiz** (in der geöffneten Zeile, unter dem
  Diagramm) für das, was die Zahlen nicht erfassen: wo die Ladesäule stand, Schatten/Unterstand, ihre
  Zuverlässigkeit, die Parkbedingungen, das Wetter, jede persönliche Anmerkung. *📝 Notiz hinzufügen* oder
  ✏️ neben einer Notiz öffnet das Feld.
- **Wo ein Ladevorgang stattfand 🆕** — neben 📍 zeigt ein Ladevorgang die Ladestation und ihre Adresse, sonst
  Ihren **Ladeort** dort oder die Adresse, gesucht wie bei den Fahrten. Eine fehlende Adresse, etwa bei
  einem älteren Ladevorgang, sucht 🧭 neben 📍 sofort. Das Suchfeld findet einen Ladevorgang darüber, und
  der Export der Ladevorgänge enthält sie. Mate schreibt nichts mehr in die Notiz eines Ladevorgangs, die
  Ihnen gehört; früher geschriebene Notizen bleiben, wie sie sind.
- **Der Kilometerstand des Ladevorgangs 🆕** (#237) — jede Sitzung trägt jetzt **den Kilometerstand
  zum Zeitpunkt ihres Beginns**. Mate schreibt ihn selbst auf alles, was es sieht, und hat ihn einmal
  aus den bereits gespeicherten Ladevorgängen zurückgeholt. Bei einem Ladevorgang, den **Sie**
  eintragen, gibt es ein Feld *Kilometerstand*: es ist der einzige Weg, einer Sitzung von vor der
  Mate-Installation überhaupt Kilometer zu geben — aus jenen Tagen kann sie nichts liefern.
  Eingetragen in **Ihrer** Einheit (km oder Meilen).
- **Wie weit das Auto zwischen zwei Ladevorgängen gefahren ist 🆕** (#237) — in der Zeile, nach AC/DC:
  *🛣 122 km*, laut Kilometerzähler des Autos. Erscheint nur, wenn **beide** Ladevorgänge ihren Wert
  tragen, und nur wenn das Auto sich wirklich bewegt hat: zwei Sitzungen am selben Nachmittag schreiben
  nichts, statt eine Null zu drucken.
- **Ladevorgänge aus einer Tabelle importieren (CSV)** — *Ladevorgänge aus CSV importieren* gibt
  Ihnen eine **kommentierte Vorlage**; Sie füllen sie in Excel oder Numbers aus und laden sie wieder
  hoch. Nur zwei Spalten sind Pflicht, Datum und Energie; der Rest — Kosten, AC/DC, Lade-Prozente,
  Endzeit und der **Kilometerstand 🆕** — ist optional. Der **Export** der Ladevorgänge lässt sich so
  wie er ist wieder importieren. **Dieselbe Datei erneut zu importieren erzeugt keine Duplikate mehr
  🆕** (#237): eine Zeile, die zu einer bereits gespeicherten Sitzung passt, **ergänzt** sie (trägt
  den Kilometerstand ein), statt eine zweite hinzuzufügen, und Mate sagt Ihnen, wie viele
  hinzugefügt und wie viele ergänzt wurden. Vorher verdoppelte sich alles lautlos. ⚠️ Bei einer
  bereits gespeicherten Sitzung wird **nur** der Kilometerstand geschrieben: Kosten, die Mate aus
  einer echten Ladekurve errechnet hat, werden nie überschrieben.

- **Mehrere Tage auf einmal 🆕** — der Kalender öffnet einen Zeitraum genau wie der der Fahrten
  (Umschalt-Klick, Ziehen der Maus über die Tage oder, auf dem Handy, Gedrückthalten eines Tages): eine
  Überschrift mit den Sitzungen, kWh und Kosten des Zeitraums, darunter jeder Tag mit seiner eigenen. Die
  Überschrift eines geöffneten Tages trägt dieselben Summen.
- **Ein gesuchter Zeitraum summiert sich selbst 🆕** — über den Ergebnissen stehen **Sitzungen,
  gelieferte kWh (mit dem Batteriewert daneben) und Kosten** dieses Fensters. Strom, der vom 22. bis
  zum 21. abgerechnet wird — oder jeder andere Zeitraum, der kein Kalendermonat ist — muss nicht
  mehr von Hand addiert werden.

- **Diagramm Ladedaten 🆕** — in der geöffneten Zeile steht zuerst, was die Messwerte sagen: die Temperatur
  der Batterie vom ersten bis zum letzten Messwert, die Außenluft vom tiefsten bis zum höchsten Wert und
  die mittlere Leistung; darunter ein Diagramm in Bändern auf der Zeitachse der Sitzung, wie bei einer
  Fahrt: **Laden** (die DC-Leistung des Autos, bei einer Heimladung mit zugeordneter Wallbox daneben deren
  AC-Leistung, und wie viele Minuten das Auto noch veranschlagte), **Batterie** (SoC) und **Temperaturen**
  (die der kältesten Zelle und, wenn die Außentemperatur in den Einstellungen eingeschaltet ist, die
  Außenluft am Standort des Autos). Der Name jeder Linie über ihrem Band schaltet sie ein und aus, ein Band
  ohne eingeschaltete Linie klappt zusammen, die Wahl merkt sich der Browser, und das Hover-Feld beginnt
  mit der Uhrzeit und der Zeit seit der ersten Messung. Der AC-DC-Vergleich auf der Wallbox-Seite ist
  dasselbe Diagramm. Während eine Ladung läuft, steht dasselbe Diagramm live bei den Karten oben auf der
  Seite, bei einer Heimladung mit der Linie der Wallbox neben der des Autos: es nennt, wann die Ladung
  begann und bei welchem Ladestand, und wächst mit jeder Abfrage.

### Statistik
**Reiter und Diagramme 🆕** (5.8.0) — Die Statistik ist in Reiter geteilt: *Summen* (die Werte unten), *Verbrauch* (die Sechs-Wochen-Werte des Autos, das Diagramm gegen die Außentemperatur, der Trend aus der Cloud), *Energie* (die Summen des Autos aus der Cloud; nicht in der Demo), *Monate* und *Diagramme*. *Diagramme* zeichnet beliebige Messwerte des Autos über einen gewählten Zeitraum (*24 Stunden* bis *90 Tage*, ◀ ▶ zum Verschieben, − + für die Länge, oder von–bis; höchstens 90 Tage). Jede Größe hat ihr Band; darüber zeigt ein Streifen, was das Auto tat (geparkt, schlafend, fahrend, ladend, keine Messungen…); darunter Streifen der gewählten Ereignisse. Gezeichnet werden nur frische Messungen, jede Spalte behält ihren niedrigsten und höchsten Wert, nichts wird gemittelt; Messungen mehr als 30 Minuten auseinander lassen eine Lücke, die bei langsamen Größen eine blasse gestrichelte Linie überbrückt. *Standzeiten einklappen* verkürzt lange Standzeiten auf eine gestrichelte Linie: die Zeitachse ist dann nicht mehr gleichmäßig. Eine fertige Ansicht ändert, was gezeichnet wird, und behält den gewählten Zeitraum; die gezeichnete Ansicht ist markiert. Unter dem Diagramm: die Zeit in jedem Zustand und wie viel des Zeitraums frische Messungen abdecken.

**(Menü: Statistik)** — Ihre Durchschnitte und Summen über die Zeit: **Strecke der erfassten
Fahrten** 🆕 (früher *Gesamtstrecke*, war aber immer schon die Summe der abgeschlossenen Fahrten —
nicht der Kilometerzähler des Autos) und Anzahl der Fahrten,
**durchschnittliche Strecke pro Fahrt**, **Fahrzeit**, **durchschnittlicher Verbrauch** (gewichtet nach der
Strecke) und **bester**, **verbrauchte und geladene Energie** (die geladene Energie ist das, was die Ladesäulen
**geliefert** haben, mit der Zahl **in der Batterie** darunter — dasselbe Paar wie auf der
Ladeseite 🆕), **Rekuperation** insgesamt und im Durchschnitt,
Anzahl der **Ladesitzungen**, mit den entsprechenden **Trends** (Effizienz und Rekuperation über die Zeit). Die
Summen enthalten auch eine Karte **V2L gesamt**: die Energie, die über die gesamte Historie bei V2L die Batterie
verlassen hat, darunter die Schätzung dessen, was bei den Geräten ankam.

**Verbrauch über der Außentemperatur 🆕** — ein Punkt je Fahrt ab 3 km aus den letzten zwei Jahren (eine zusammengeführte Fahrt ist ein
Punkt): ihr Verbrauch, wie ihn *Fahrten* zeigt, über der Lufttemperatur, in der sie gefahren wurde, mit einer gestrichelten Trendkurve hindurch,
a·T³ + b·T² + c·T + d mit T in °C, gezeichnet zwischen der kältesten und der wärmsten Fahrt. Unter dem
Diagramm stehen ihre vier Zahlen und ihr r² (wie viel der Streuung die Kurve erklärt, von 0 bis 1); sie
erscheint ab 8 Fahrten bei mindestens 4 verschiedenen Temperaturen. Längere Fahrten wiegen mehr, so
liest sich die Kurve als Energie je tatsächlich gefahrenem Kilometer. Das schattierte Band um sie zeigt,
wie sicher die Kurve ist: mit 95 % Konfidenz liegt der wahre Trend darin, schmal, wo es viele Fahrten
gab. Zeigt man auf das Diagramm, nennt ein Kasten die Temperatur unter dem Zeiger und den Wert der
Kurve dort mit seinem ±; auf einem Punkt listet er auch dessen Fahrten. Bei einem Range Extender hat Benzin
seine eigene. Das ist
die Antwort auf die Frage, die sich jeder Besitzer stellt, wenn es kalt wird — *wie viel schluckt
MEIN Auto wirklich bei 5 °C?* — aus Ihrem eigenen Fahren statt aus einer Tabelle. Die Fahrten müssen
dafür eine Außentemperatur tragen (siehe *Übersicht*); bei realistischen Daten ist das Muster nach
etwa einem Monat Fahren lesbar.

**Kosten pro 100 km 🆕** — was 100 km wirklich kosten: **die ausgegebenen Euro**, geteilt durch **die
gefahrenen Kilometer**. Kein Preis pro kWh und keine Schätzung — die Summe des Bezahlten über der
Summe des Gefahrenen, also einschließlich der kWh, die das Auto nirgendwohin bewegt haben (Klima,
Vorkonditionierung, Verluste des Ladegeräts).

**Die Euro und die Kilometer stammen aus demselben Zeitraum 🆕** (#237) — ein Ladevorgang, der
**vor** der ersten aufgezeichneten Fahrt endete, hat keine eigenen Kilometer, durch die er geteilt
werden könnte, und geht nicht in die Zahl ein. Wer ein Jahr alter Ladevorgänge von Hand eingetragen
hatte, sah Monate an Ausgaben durch die Kilometer eines einzigen Nachmittags geteilt: die Zahl fiel
zehnfach zu hoch aus. Ein Ladevorgang **nach** der letzten Fahrt behält sein Geld dagegen — diese
Kilometer kommen morgen.

**Und es kann durch den Kilometerzähler des Autos teilen 🆕** (#237) — tragen Ihre Ladevorgänge einen
Kilometerstand (siehe *Ladevorgänge*), misst Mate die Strecke zwischen dem ersten und dem letzten
mit dem Zähler des Autos statt mit den rekonstruierten Fahrten: von voll zu voll, wie Kraftstoff
schon immer gemessen wurde. **Das funktioniert auch ganz ohne aufgezeichnete Fahrten**, also genau
für den, der alles in ein Heft geschrieben hat und Mate Monate später installiert. Mate wählt
selbst die Grundlage, die **mehr von dem bepreist, was Sie tatsächlich ausgegeben haben**, und sagt
unter der Zahl, welche — „über die 18422 km laut Kilometerzähler" statt „über die erfassten km".
Bei einer gewöhnlichen Historie gewinnen die Fahrten und es ändert sich nichts. Bei einer Version mit Range Extender kommt der
Kraftstoff neben dem Strom dazu — der **verbrauchte** Kraftstoff, zu dem Preis, den der Tank gekostet
hat, nicht die ganze Tankfüllung: eine bezahlte Tankfüllung steckt größtenteils noch im Tank 🆕. Fehlt bei einer Ladung der Preis, sagt die Karte es, denn der echte
Wert liegt dann höher. Sie folgt Ihren Einheiten: in Meilen wird daraus „pro 100 mi".

Neben dem Geld zeigt die Karte jetzt auch, **wie viele kWh diese 100 km gekostet haben**, mit dem
Hinweis *„inkl. Standzeiten" 🆕*. Das ist eine Bilanz und keine Summe von Fahrten: die im Zeitraum
geladene Energie, abzüglich dessen, was am Ende noch im Akku war und am Anfang nicht. Es umfasst
also alles, was den Akku verlassen hat — Fahren, Klima, Vorkonditionierung, Verluste des Ladegeräts
— und liegt deshalb **höher als der Verbrauch oben auf der Seite Fahrten**. Fehlt bei einer Ladung
in diesem Zeitraum der Energiewert, sagt die Karte auch das: die Zahl ist dann ein Mindestwert.

**Seit wann diese Zahlen gelten 🆕** — eine Zeile am Seitenanfang erinnert daran, dass **alle**
Summen der Statistik das sind, was Mate seit der Installation erfasst hat, mit dem Startdatum — und
**nicht** der Gesamtstand des Fahrzeugtachos.

**Was jede Zahl abdeckt 🆕** — *Durchschnittsverbrauch* ist der Mittelwert über die Kilometer, die
einen Verbrauch **haben**; darunter erscheint „über 452 km von 509 km", wenn das weniger als die Gesamtstrecke
ist. *Verbrauchte Energie* summiert nur die Fahrten, deren Energie Mate kennt: eine Fahrt ohne diesen
Wert wird **ausgelassen** statt als Null gezählt, und die Kachel sagt, über wie viele Fahrten sie
spricht. Bei einem Auto, bei dem jede Fahrt ihren Verbrauch trägt — also fast immer — erscheint
davon nichts.

### Befehle
**(Menü: Befehle)** — Die **Fernbefehle**. Von hier aus können Sie:

- **verriegeln/entriegeln**, den **Kofferraum** öffnen, das **Auto finden** (Hupe/Lichter);
- die **Sonnenblende** des Dachs öffnen oder schließen: Die Kachel zeigt, wie weit sie offen ist,
  und nach einem Halt auf halbem Weg bietet sie **Öffnen** (ganz) und **Schließen** an, die einzigen
  beiden, die das Auto ausführt;
- das **Klima** steuern: Kühlen, Heizen, Enteisen, Lüften, **Ausschalten**;
- **Sitzheizung**, **Lenkrad** und **Spiegel** aktivieren (wo unterstützt);
- das **Ladelimit** verwalten.

**Die Klimakarte** zeigt für jeden Modus eine eigene **Kachel** — **A/C AUTO · Kühlen · Heizen · Lüften ·
Enteisen** — und es leuchtet immer **nur eine gleichzeitig**, genau dem echten Modus des Autos entsprechend, wie in
der offiziellen App. Darunter gibt es drei Bedienelemente: einen **Temperatur-Schieberegler**, einen
**Lüfter-Schieberegler** (Stufe 1–7, bei Autos mit mehr Stufen mehr, z. B. 1–9) und einen **Umluft-Schalter** (Frischluft ↔ Umluft):

- In den **drei manuellen Modi** (Kühlen / Heizen / Lüften) stellen Sie **Zieltemperatur** und **Lüfterstufe** ein;
  das Auto **bleibt in diesem Modus und behält den Wert**.
- Im **AUTO**-Modus regelt das Auto Lüfter und Umluft selbst: Diese beiden Bedienelemente zeigen den aktuellen Wert
  daher nur **lesend** an, während die **Temperatur weiterhin einstellbar** bleibt.
- **Lüften** schaltet zuverlässig echte Lüftung (**nur Luft**, weder Heizen noch Kühlen) aus jedem Zustand ein.

Wenn Sie einen Befehl geben, aktualisiert Mate die Oberfläche sofort „optimistisch" und bestätigt ihn dann bei der
nächsten Auslesung. Wenn die Cloud annimmt, das Auto aber nicht innerhalb weniger Sekunden bestätigt, sehen Sie
einen **bernsteinfarbenen** Hinweis („gesendet, könnte funktioniert haben") — das ist kein Fehler: Oft geht der
Befehl trotzdem durch (hängt vom Empfang/Standby des Autos ab).

### Fahrzeug
**(Menü: Fahrzeug)** — Die Karte mit dem **vollständigen Zustand** des Autos: alle auf Ihrem Modell verfügbaren
Sensoren (Ladung, Reichweite, Innentemperatur, Gang, Türen, Fenster, Reifen, Verriegelungen, Ladezustand…). Mate
liest jetzt auch die **Lüfterstufe** (1–7, bei Autos mit mehr Stufen mehr, z. B. 1–9), die **Luftumwälzung** (Frischluft / Umluft) und den **aktiven
Klimamodus** (AUTO / Kühlen / Heizen / Lüften) aus. Mate zeigt **nur das, was Ihr Auto wirklich meldet** (manche
Modelle stellen bestimmte Daten nicht bereit). Die Kachel der Sonnenblende zeigt, wie weit sie offen
ist — „40%“ über „Offen“ —, wie es die Fensterkacheln tun.

### Karte
**(Menü: Karte)** — Alle Orte, an denen Sie gefahren sind, auf einer einzigen Karte. Die aktuelle Position des
Autos ist dabei (hat das letzte Datum aus der Cloud kein gültiges GPS, **behält Mate die letzte gültige
Position** bei, anstatt die Karte verschwinden zu lassen), und dazu:

- **Die Strecke jeder Fahrt**, als zusammenhängende Linie gezeichnet statt als lose Punkte, und nie über zwei
  verschiedene Fahrten hinweg verbunden.
- **Eine gestrichelte magentafarbene Brücke dort, wo das Signal verloren ging.** Ein Tunnel, ein Funkloch, ein
  Aussetzer der Cloud: Ist die Lücke zwischen zwei aufgezeichneten Punkten deutlich größer als der Abtastrhythmus
  *dieser* Fahrt, zeichnet Mate die Verbindung **gestrichelt** statt durchgezogen. Eine durchgezogene Linie
  heißt *hier ist das Auto wirklich gefahren*; eine gestrichelte heißt *hier haben wir es verloren*, und die
  Gerade zwischen den Enden ist keine Straße.
- **Häufige Orte**, als Blasen in der Größe Ihrer Aufenthaltshäufigkeit, und die **Ladesäulen**, die Sie
  benutzt haben.
- **„Angezeigte Fahrten“**, ein Feld in der Legendenzeile. Eine lange Historie macht die Karte zu einem
  Gewirr überlagerter Linien; Sie können sie daher auf die N zuletzt gefahrenen Fahrten begrenzen. **0 heißt
  alle**, und so beginnt es. Die Begrenzung lässt jede gezeichnete Strecke außerdem näher an der echten
  Straße liegen, weil sich das Punktebudget auf weniger Fahrten verteilt.

### Ereignisse
**(Menü: Ereignisse)** — Was das Auto getan hat, Moment für Moment: entriegelt und wieder verriegelt, eine
Tür oder die Heckklappe geöffnet und geschlossen, das Kabel ein und aus, die Klimaanlage an und aus, READY
an und aus, wo die Sonnenblende stehen blieb, jede Fahrt und jeder Ladevorgang von Beginn bis Ende und jeder aus Mate gesendete Befehl. Die
Liste öffnet die letzten drei Tage, Neuestes zuerst, in einer Karte mit einer Überschrift pro Tag und einer
dünnen Linie pro Stunde; der Punkt einer Zeile hat die Farbe des Chips ihrer Gruppe. Die Schaltflächen über
den Chips reichen weiter zurück — 3, 7 oder 30 Tage, 3, 6 oder 12 Monate oder Alle —, gezählt ab heute;
unter ⚙ eingegebene Daten haben Vorrang. Ein langer Zeitraum kommt in Teilen zu tausend Zeilen, der nächste
wird geladen, sobald das Ende der Liste sichtbar wird.

- **Beginn und Ende sind zwei Zeilen, verbunden durch eine Linie.** Links von den Uhrzeiten verbindet eine
  Linie in der Farbe der Gruppe den Punkt eines Endes mit dem seines Beginns, wie in einer grafischen
  Git-Historie; so sieht man auf einen Blick, was gleichzeitig lief und wie lange. Das Ende sagt, wie
  lange der Zustand dauerte — „Heckklappe geschlossen · nach 35s“ —, und ein Klick auf die Linie oder einen
  Punkt hebt das Paar und seine beiden Zeilen hervor, ohne die Liste zu verschieben. Liegt der Beginn vor
  den angezeigten Tagen, läuft die Linie blass über den unteren Rand der Liste hinaus, und das Ende nennt
  ihn: „ab 02 Okt 2026 14:20:05“. Ein noch laufender Zustand führt seine Linie bis nach oben und sagt
  **(läuft)** nur, wenn der letzte Datensatz des Autos frisch ist; wiederholt die Cloud einen alten (das
  Auto schläft oder ist ohne Empfang), nennt die Zeile stattdessen die Zeit dieses Datensatzes.
- **Die Sonnenblende ist eine Zeile dort, wo sie stehen blieb** — „Sonnenblende zu 50 % offen“, „Sonnenblende
  geschlossen“ — ohne Linie und ohne „nach“: Sie bleibt tagelang offen, und eine Linie würde nur die ganze
  Seite durchqueren. Ein Wert, der nur in einem Datensatz erscheint, wird nicht
  aufgeführt: die Sonnenblende auf dem Weg oder ein Halt, der kürzer war als der Abstand zwischen zwei Datensätzen.
- **Die Zeiten sind die des Autos, auf die Sekunde**: die Zeit des ersten Datensatzes, der den neuen
  Zustand zeigte. Mit dem Zeiger über einer Uhrzeit erscheint sie neben der
  Zeit, zu der Mate die Zeile erfasst hat. Fahrten, Ladevorgänge und Befehle haben nur die Uhr von Mate,
  deshalb kann ihre Reihenfolge neben einem Signal aus denselben Sekunden um diese Sekunden abweichen.
- **Ein Ende beantwortet seine eigene Frage.** READY aus: wie weit das Auto fuhr und der Ladestand vorher
  und nachher. Klima an: geparkt oder während der Fahrt, die Zieltemperatur und die Außentemperatur; Klima
  aus: der Innenraum vorher und nachher. Kabel getrennt: die geladene Energie und, wenn der erste
  Ladevorgang mehr als fünf Minuten nach dem Einstecken begann (eine Wallbox, die auf ihren Zeitplan
  wartet), wie lange es wartete. Das Ende einer Fahrt oder eines Ladevorgangs trägt die Zahlen von Fahrten
  und Ladevorgängen. Diese Zahlen heben sich vom Rest der Zeile ab; Kosten sind grün, die Zeit bis zum
  Ladebeginn bernsteinfarben.
- **Orte**: eine Zeile an einem Ihrer Ladeorte (*Ladepreise → Ladeorte*) nennt ihn; Start oder Ziel einer
  Fahrt anderswo nennt seine Adresse, wie in Fahrten, und ein Ladevorgang heißt wie in seiner Zeile in
  Ladevorgänge.
- **Die Karte** bleibt verborgen, bis **🗺 Karte zeigen** über der Liste sie öffnet (auf einem breiten
  Bildschirm neben der Liste, auf dem Telefon oder einem schmaleren darüber), und beim nächsten Besuch ist
  sie so, wie Sie sie verlassen haben. Jede Zeile mit einer Position hat ein 🌍: Es öffnet bei Bedarf die
  Karte, hebt den Punkt der Zeile hervor, holt ihn ins Bild und hebt die Zeile und die andere Hälfte ihres
  Paares hervor. Ein Klick auf einen Punkt hebt ihn und seine Zeilen hervor und blättert die Liste zu
  seiner neuesten Zeile; die Zeile unter dem Zeiger hebt ihren Punkt hervor, solange der Zeiger dort
  bleibt. Ein Punkt steht für eine Stelle von etwa 110 m oder für einen ganzen Ladeort. Die Zeile einer
  Fahrt oder eines Ladevorgangs öffnet diese, und **← Ereignisse** dort führt zur Liste zurück, wie sie
  war.
- **Ein Datensatz macht ein Ereignis.** Eine Tür ist kürzer offen, als zwei Datensätze auseinanderliegen,
  deshalb wird eine Änderung beim ersten Datensatz aufgeführt, der sie zeigt. Eine Änderung, die das Auto
  zwischen zwei eigenen Meldungen zurücknahm, wird nie gesehen.
- **Filter**: ein Wort (der Name des Ereignisses, das Ergebnis eines Befehls, ein Ort, wo eine Fahrt
  begann oder endete oder ein Ladevorgang stattfand — Name oder volle Adresse — oder die Notiz einer Fahrt
  oder eines Ladevorgangs), die Gruppen-Chips
  (Sicherheit, Türen, Fenster, Reifen, Laden, Klima, Fahren, Befehle) und unter ⚙ ein Zeitraum und einzelne Arten.
  Die Filter stehen in der Adresse, ein Link oder ein Neuladen behält sie.
- **Verlauf**: Die Ereignisse werden aus den Positionen abgeleitet, die Mate bereits speichert; auf einer
  bestehenden Installation liest der erste Start den ganzen Verlauf zurück, ein Stück pro Abfrage, und bis
  dahin sagt die Seite, wie weit sie ist. Ereignisse bleiben so lange wie die Positionen (*Einstellungen →
  Datenbank*).

### Wallbox
**(Menü: Wallbox)** — Wenn Sie eine Wallbox verbunden haben (siehe
[Integrationen](#8-die-integrationen-im-detail)), sehen Sie hier ihre Daten **live** (Leistung, Energie), die
**Zusammenfassung** und die Liste der **Sitzungen** sowie gegebenenfalls die **Steuerungen** (z. B. maximaler
Strom), wenn Ihre Wallbox sie über Home Assistant bereitstellt.


Wenn dein Auto **nicht angeschlossen** ist, sagt die Karte es beim Namen — *„C10 nicht angeschlossen"* —
denn an der Wallbox kann ein fremdes Auto hängen, und diese Live-Werte wären dann nicht deine. Die
Kostenkachel heißt **Letzter Ladevorgang zuhause**: Ein Ladevorgang bekommt seinen Preis erst, wenn er
endet, also ist diese Zahl nie die laufende Sitzung.

> „Zuhause" heißt in Mate **Wallbox oder Haushaltssteckdose**: Ein Ladevorgang kann diese Kennzeichnung
> tragen, ohne dass deine Wallbox beteiligt war.

### Batteriezustand
**(Menü: Batteriezustand)** — Eine **Schätzung des Gesundheitszustands (SoH)** der Batterie: wie viel nutzbare
Kapazität gegenüber dem Neuzustand verblieben ist. Für jeden Ladevorgang teilt Mate die Energie, die es als in den
Akku fließend **gemessen** hat (Spannung × Strom, über die Sitzung integriert), durch den Prozentsatz, den
dieser Ladevorgang hinzugefügt hat. Dieses Verhältnis ist eine Schätzung der Kapazität des gesamten Akkus, und ihr
Verlauf über die Zeit — oder über die Kilometer, ganz wie Sie wollen — ist die Alterung.

Drei Dinge zur Berechnung, denn sie ändern die Bedeutung der Zahl.


- **Eine Funkstille lässt die Batterie nicht mehr altern 🆕** (#241) — die Kapazität wird als
  Energie im Verhältnis zum gestiegenen SoC gemessen. Wo das Auto länger als eine Viertelstunde
  nichts meldet, wird diese Energie bewusst nicht gezählt (niemand weiß, was das Ladegerät
  inzwischen tat) — und **jetzt wird auch der SoC dieses Abschnitts nicht mehr gezählt**. Zuvor
  konnte ein Ladevorgang mit einer Stunde Stille 81 % anzeigen, obwohl der Akku bei 100 % lag.
- **Bei normaler Verbindung ändert sich nichts.** Wo das Auto wie gewohnt meldet, sind die Werte
  auf ein Zehntel identisch; nur Ladevorgänge mit echten Lücken verschieben sich — nach oben,
  dorthin, wo sie hingehörten.
- **Die Rechnung endet bei 95 %.** Bei einem LFP-Akku ändert sich die Spannung in der Mitte des Bereichs kaum,
  daher **zählt** das BMS die Ladung, statt sie zu lesen, und driftet; nahe am oberen Ende steigt die Kurve
  endlich an und das BMS **richtet sich neu aus** — es fügt Prozentpunkte hinzu, für die keine Energie bezahlt
  hat. Sie mitzuzählen ließe den Akku kleiner erscheinen, und am schlimmsten bei einer kurzen Nachladung bis
  100 %, wo sie den größten Teil des Anstiegs ausmachen. Die Rechnung endet daher bei 95 %: Der Ladevorgang zählt
  weiterhin, nur sein letztes Stück bleibt außen vor.
- **Größere Ladevorgänge wiegen mehr, und zwar anteilig.** Die Kennzahl summiert Energie und Prozentsatz der
  jüngsten Ladevorgänge, statt einzeln zu mitteln: Ein Ladevorgang über 50 Punkte wiegt etwa viermal so viel wie einer
  über 13. Und dafür wird nichts verworfen.
- **Kalte Ladevorgänge werden angezeigt, aber ausgeschlossen** — ein LFP liest im Kalten zu niedrig — ebenso Ladevorgänge,
  die fast leer begonnen haben, oder solche, bei denen das BMS springt.

**Die Zahl trägt ein ± bei sich, und das ist der ehrliche Teil.** Es ist die **Streuung** der dahinterliegenden
Ladevorgänge, keine Genauigkeit: Die Energie ist gemessen, aber der Prozentsatz, durch den sie geteilt wird, ist
eine Zahl, die das BMS gezählt hat — und die driftet. Ein schmales Band heißt, dass Ihre Ladevorgänge untereinander
übereinstimmen, nicht dass der Akku wirklich diese Größe hat. Bei einem einzigen Ladevorgang erscheint gar kein ±:
Eine Messung hat keine Streuung zu berichten.

Es ist also eine **Schätzung** — keine Labordiagnose — und sie stabilisiert sich, je mehr Ladevorgänge sich
ansammeln.

**Letzte Ladung auf 100 %.** Oben auf der Seite: die letzte abgeschlossene Ladung, die bei 100 %
endete, mit Tag, vor wie vielen Tagen und wo, benannt wie unter *Ladevorgänge*. Eine bei 99,9 % gestoppte
Ladung zählt nicht. Eine LFP-Batterie wird ab und zu auf 100 % geladen, damit sich die Zellen ausgleichen
und der Ladestand richtig gemessen wird; wie oft, entscheiden Sie, und die Seite setzt keine Schwelle
(D#490, @Tommy73LMB05).

### Berichte
**(Menü: Berichte)** — Eine Zusammenfassung **Monat für Monat**: wie viel Sie gefahren sind, wie viel Energie
Sie verbraucht und geladen haben, wie viel Sie ausgegeben haben. Praktisch, um die Entwicklung im Auge zu behalten.
Er enthält außerdem die Karten **offizieller Verbrauch** (Heute / Diese Woche / Dieser Monat) aus der Cloud.

Er öffnet immer den **laufenden Monat**, auch am Ersten ohne einen einzigen Kilometer: ein leerer
Monat sagt das, statt Ihnen stillschweigend den vorherigen zu zeigen. Und für einen noch leeren Monat
erscheint kein Vergleich mit dem vorherigen — jede Kachel läse −100 %, was den Kalender beschreibt
und nicht Ihr Fahren.

**Woher der Verbrauch kommt und wann Mate ihn übergeht.** *Durchschnittsverbrauch* und
*Gesamtverbrauch* sind normalerweise die offizielle Monatssumme des Autos. Diese Summe ist nur so vollständig
wie die Verbindung Ihres Autos war: Konnte das Auto während einer Fahrt die Cloud nicht erreichen,
fehlt diese Fahrt darin. Liegt die Summe weit unter dem, was Mates eigene Fahrten für denselben
Monat ergeben, zeigt Mate **die eigene Zahl** — dieselbe wie auf der Seite Fahrten — und schreibt es
unter die Kachel. Die Aufteilung Fahren / Klima / Sonstiges bleibt die des Autos, mit einer Zeile,
die sagt, dass sie nur den in der Cloud angekommenen Teil abdeckt.

### Ladepreise
**(Menü: Ladepreise)** — Hier legen Sie fest, **was Sie für die Energie zahlen**, damit Mate die Kosten berechnen
kann. Sie können einen Preis **für jeden Ladetyp** (Zuhause, AC, Schnell, HPC) festlegen und wählen zwischen:

- **Festtarif** (ein einziger €/kWh);
- **Zeitfenster (TOU)** — unterschiedliche Preise je nach Wochentag und Tageszeit (z. B. F1/F2/F3, Nacht
  günstiger).
- **Dynamisch (Home-Assistant-Sensor) 🆕** — Mate liest den Preis aus einer Entität, die sich **über
  die Zeit ändert** (Nordpool, Tibber, die Integration Ihres Versorgers), und gewichtet ihn über die
  Leistungskurve der Sitzung: Ein Ladevorgang über einen Preiswechsel hinweg wird mit dem
  abgerechnet, was jeder seiner Teile wirklich gekostet hat. Der **Ersatzpreis** gilt, wenn der Sensor zu
  einem Ladevorgang nichts sagen kann: Home Assistant behält standardmäßig zehn Tage Verlauf. Solange er
  fehlt, zeigt die Seite das Feld und weist darauf hin, dass ein solcher Ladevorgang ohne Kosten bliebe;
  nach dem Speichern wird das Feld wieder ausgeblendet.
- **Eigene kWh (Home Assistant) 🆕** — für den Fall, dass der Preis fest ist, **wie viel des
  Ladevorgangs Sie bezahlt haben** aber nicht. Mit Solar auf dem Dach kommt nur ein Teil der Sitzung
  aus dem Netz, und diese Aufteilung kennt weder das Auto noch die Cloud — ein Home-Assistant-Helper
  schon. Wählen Sie die Entität mit den kWh, die abgerechnet werden sollen; am Ende des Ladevorgangs
  liest Mate sie aus und multipliziert sie mit Ihrem Festpreis. **Die Energie, die Mate für den
  Ladevorgang ausweist, ändert sich nicht** — sie bleibt die, die in der Batterie angekommen ist;
  aus Ihrer Zahl wird nur der Preis gebildet. Fehlt die Entität oder antwortet sie nicht, fällt der
  Ladevorgang auf den Festpreis über die gemessenen kWh zurück.

- **Solar-kWh (manuell) 🆕** — derselbe Fall wie oben, ohne Home Assistant. Wählen Sie das, wenn Sie
  Solar haben und lieber selbst eintragen, Ladevorgang für Ladevorgang, wie viele kWh von Ihrem Dach
  kamen: Mate zieht sie von dem ab, was die Wallbox gemessen hat, und rechnet Ihnen nur den Rest ab.
  In der geöffneten Zeile erscheint unter der Energie ein Feld **☀️ Solar**, und daneben
  steht die Rechnung ausgeschrieben — „20,0 abgegeben − 8,0 Solar = 12,0 bezahlt" — damit eine
  verkehrt herum eingetragene Zahl sofort auffällt. Ein Wert über dem, was die Wallbox gemessen hat,
  wird abgelehnt. Das Feld erscheint nur bei Zuhause-Ladungen, die die Wallbox wirklich gemessen
  hat: ohne diese Messung gibt es nichts zum Abziehen, und eine Zeile sagt das. **Die Energie, die
  Mate ausweist, ändert sich nicht** — sie bleibt die gemessene; aus Ihrer Zahl wird nur der Preis.

> Die letzten drei gelten nur für **Zuhause**-Ladungen: Eine öffentliche Sitzung rechnet ihr
> Betreiber ab, und ein Helper von Ihnen hat ihr keinen Preis zu geben.

Der Preis für **Zuhause** speist die Kosten der Heimladungen und, in der Folge, die Kosten der Fahrten (berechnet
auf dem „durchschnittlichen" Energiepreis in der Batterie zum Zeitpunkt der Fahrt).

> Die Änderungen an den Preisen gelten **nur für zukünftige Ladevorgänge**: Bereits berechnete Kosten ändern sich
> nicht. Mit den Zeitfenstern können Sie auch wählen, *wie* eine Sitzung auf die Fenster aufgeteilt wird —
> *Genaue Aufteilung* (anhand der realen Leistungskurve) oder *Nach Startzeit* (die ganze Sitzung zu dem Fenster,
> in dem sie begonnen hat).

> **Keine Obergrenze mehr beim Preis 🆕** — die Felder verweigerten jeden Wert über `9,99`, eine
> Grenze, die nur zu Tarifen in Euro oder Dollar passte. Island, Japan, Korea und Ungarn rechnen
> Strom in Zehnern oder Hunderten Währungseinheiten je kWh ab: Tragen Sie die Zahl genau so ein. Die
> **isländische Krone** steht in der Währungsliste, und jeder Betrag zeigt jetzt **mindestens zwei
> Nachkommastellen**, damit auf dem Bildschirm nichts gerundet wird.

### Planung
**(Menü: Planung)** — Die **Planungen** des Autos:

- **Geplantes Laden** (und das **Ladelimit**);
- **Geplantes Klima** — 5 Voreinstellungen (Kühlen / Heizen / Lüften / Enteisen / Auto) mit künftiger Startzeit;
  Sie können sie erstellen, ändern und abbrechen.

### Fahrzeug vorbereiten
**(Menü: Fahrzeug vorbereiten)** — Die Funktion „**das Auto mit einem Tipp vorbereiten**": Sie bringt den
Innenraum auf die gewünschte Temperatur (und verbundene Funktionen) **sofort** oder zu einer **geplanten Zeit**.
Sie können auch alles ausschalten.

**🆕 Automatisch beim Einschalten** — Statt jedes Mal die Taste zu drücken, können Sie Mate die
Vorbereitung **von selbst ausführen lassen, sobald das Auto in den Ready-Zustand geht** (Einschalten).
Aktivieren Sie **Automatisch beim Einschalten**, legen Sie einmal fest, was sie tun soll — Klima-Preset
und Wunschtemperatur, wie weit die Fenster geöffnet werden, **Belüftung oder Heizung** der Sitze
Fahrer/Beifahrer, Lenkrad- und Spiegelheizung — und speichern Sie.

Sie können eine **optionale Bedingung für die Innentemperatur** hinzufügen: die Vorbereitung **nur
ausführen, wenn der Innenraum über** einem Wert liegt (z. B. nur über 25 °C vorkühlen) **oder nur, wenn
er unter** einem liegt (z. B. nur unter 5 °C vorheizen). **Lassen Sie die Bedingung aus, läuft sie bei
jedem Einschalten**, unabhängig von der Temperatur. Zwei Dinge zur Bedingung: Sie betrachtet die
**Innen**temperatur (das Auto liefert keine Außentemperatur) und wird **einmalig entschieden, im Moment
des Einschaltens** — ändert sich der Innenraum später während der Fahrt, löst sie kein zweites Mal aus.

Sie läuft **einmal pro Einschalten** (sie wiederholt sich nicht, solange Sie eingeschaltet bleiben, und
auch nicht für eine spätere Fahrt in derselben Sitzung), ignoriert kurze Signalstörungen und löst nie
erneut aus, nur weil Mate neu gestartet ist.

### Navigation
**(Menü: Navigation)** — *Sendet ein Ziel an die Navigation des Autos* und **findet die Ladestationen in der
Nähe**. Die Seite hat drei Teile:

- **Ziel** — geben Sie eine **Adresse** ein (und, falls nötig, die **Stadt**), drücken Sie **Suchen**: Das Ziel
  erscheint auf der Karte und mit **🧭 Ans Auto senden** schicken Sie es an die Navigation an Bord. *Die Suche nach
  Adresse erfordert einen Geocoding-Schlüssel* (siehe [Einstellungen → Adresssuche](#7-einstellungen)).
- **⚡ Ladestationen — „Ladestationen finden"** — sucht die **öffentlichen Ladestationen rund um das Auto** (nutzt
  dessen aktuelle GPS-Position). Sie können einstellen:
  - **Max. Entfernung** — 500 m, 1, 2, **5 km** (Standard) oder 10 km;
  - **Ergebnisse pro Seite** — 25, 50 oder 100;
  - **Netz / Betreiber** (optional) — um einen bestimmten Anbieter zu filtern (z. B. Electra, Ionity, Enel X Way,
    Be Charge, Plenitude, A2A, Atlante, Ewiva, Tesla…).

  Die Ergebnisse erscheinen sowohl als **⚡-Markierungen auf der Karte** als auch in einer **Liste** darunter, mit
  **Name, Entfernung** und, wo verfügbar, der **Echtzeit-Verfügbarkeit** (🟢/🔴 „jetzt verfügbar", z. B. im
  öffentlichen italienischen Netz). Tippen Sie eine Station in der Liste an, um sie **auf der Karte zu sehen**, und
  mit einem Klick können Sie sie **als Ziel verwenden** und dann ans Auto senden. Wenn im gewählten Radius nichts
  liegt, erweitert Mate und zeigt **die nächstgelegenen**.

  > Die Stationssuche **erfordert keine Schlüssel** (sie nutzt offene Karten + öffentliche Stationsdatenbanken);
  > die optionalen Schlüssel unter *Einstellungen → ⚡ Ladestationen* (OpenChargeMap, TomTom) reichern sie an. Es
  > ist jedoch nötig, dass das Auto eine bekannte **GPS-Position** hat.
- **Aktuelle Position des Autos** — die Adresse des Autos und eine Karte mit seiner 🚗-Markierung.

### Wartung
**(Menü: Wartung)** — Die **Wartungsfälligkeiten** Ihres Autos, basierend auf dem **offiziellen Programm Ihres
Modells** (T03, B05, B10, C10). Für jeden Service (z. B. Inspektion, Bremsflüssigkeit, Innenraumfilter, Reifen…)
sehen Sie zwei Annäherungsbalken: einen für die **Kilometer** und einen für die **Zeit**, denn fällig wird, was
zuerst eintritt.

- Sie können einen **Service erfassen** („heute bei X km erledigt") direkt von der Seite aus: Die nächste
  Fälligkeit wird neu berechnet.
- Für ein **neues Auto** ohne Vorgeschichte können Sie ein **Referenzdatum/-kilometerstand** festlegen, damit die
  Fälligkeiten ab der Übergabe starten („erste Inspektion in…") statt als „nie durchgeführt" zu erscheinen.
- Das **Zulassungs-/Übergabedatum** ist jetzt editierbar: Klicken Sie auf das **✏️** neben dem gespeicherten
  Datum, um einen Fehler zu korrigieren (der neue Wert überschreibt den alten).
- Die Strecken berücksichtigen die gewählte Einheit (km oder Meilen).
- **Fahrtenbuch** (D#493, @DanielBrol): **+ Hinzufügen** speichert einen Eintrag mit Art
  (Winterreifen montiert, Sommerreifen montiert, Umbau, Panne, Schaden, Sonstiges), Datum,
  Kilometerstand, Kosten und Notiz. Ein leer gelassener Kilometerstand ist der, den Mate an dem Tag
  gelesen hat, oder am letzten Tag davor mit einem Messwert. 🗑 löscht einen Eintrag. Auch ein Service
  des Plans bekommt Kosten. Die Kosten bleiben auf dieser Seite: Sie werden nicht zu den Ladekosten addiert.
- **Inspektion** (D#509, @VladimirB78): **+ Inspektion eintragen** speichert mehrere Punkte des Plans,
  die bei einem Werkstattbesuch erledigt wurden: anhaken, dann Datum, Kilometerstand, Gesamtkosten und
  Notiz einmal angeben. Ein leerer Kilometerstand ist der, den Mate an dem Tag gelesen hat. Die Inspektion
  ist ein 🧰-Eintrag im Fahrtenbuch mit ihren Punkten und den Gesamtkosten; jeder Punkt gilt an dem Tag
  als erledigt, seine nächste Fälligkeit verschiebt sich. 🗑 an der Inspektion löscht sie samt ihren
  Punkten, nach einer Bestätigung.
- **Sommer- und Winterreifen**: Die 🛞-Karte erscheint mit dem ersten Reifeneintrag des Fahrtenbuchs.
  Sie zeigt den montierten Satz, die Kilometer dieser Saison und die Summe jedes Satzes. Jeder Satz
  zählt ab dem Tag, an dem er laut seinem Eintrag montiert wurde; vor dem ersten Eintrag ist kein Satz
  bekannt und nichts wird gezählt. Tage ohne Messwert werden nicht geschätzt: Die Strecke geht an den Tag
  des nächsten Messwerts. *Kilometer jedes Satzes vor Mate* addiert, was jeder Satz vor dem ersten
  Messwert von Mate gefahren ist. Wenn Sie die zwei festen Tage der 5.0.0 benutzt haben, hat Mate sie
  einmal in Einträge umgewandelt, mit denselben Summen.

---

## 7. Einstellungen

**(Menü: ⚙️ Einstellungen)** — Die Seite ist in **Ziehharmonika-Karten** organisiert: Sie öffnen jeweils eine. Sie
ist in drei Spalten unterteilt.

**Spalte 1 — Fahrzeug und Fahren**

- **🌍 Sprache & Währung** — Sprache der Oberfläche, Währung der Kosten, **Einheiten** (metrisch/imperial).
- **Fahrzeug** — Modell und VIN Ihres Autos sowie **mit welchem Leapmotor-Konto sich diese Instanz
  anmeldet**. Das Konto ist wichtig, wenn Sie Mate mehrfach betreiben — eine zweite Instanz, eine zum
  Testen, eine pro Auto: Modell und VIN beschreiben das *Auto*, zwei Instanzen am selben Auto waren von
  innen also bisher nicht zu unterscheiden. Hier gibt es auch die Schaltfläche **🔓 Vom Konto abmelden**
  (Logout), um ein anderes Konto zu verbinden: Sie löscht *nur* die gespeicherten Zugangsdaten, **nicht** Ihre
  Fahrten/Ladevorgänge und auch nicht das Zertifikat.
- **Batterie** — die **Kapazität** in kWh, die für alle Berechnungen verwendet wird; korrigierbar. Wenn Mate eine
  aus Ihren Daten „gemessene" Schätzung hat, schlägt es sie Ihnen vor.
- **Abfrageintervall** — wie oft Mate den Zustand aus der Cloud liest, mit zwei Schiebereglern: **geparkt**
  (10 s–5 min, Standard 30 s) und **in Fahrt** (10–60 s, Standard 10 s). Häufigeres Auslesen entlädt das Auto
  nicht, erzeugt aber mehr Verkehr zur Cloud.
- **Ladeerkennung** — die **Stromschwelle** (in Ampere), oberhalb derer Mate „laufender Ladevorgang" annimmt. Nur
  herabsetzen, wenn Sie sehr langsame, nicht erkannte Ladevorgänge haben.

- **Standardtyp für neue Ladevorgänge: Immer zu Hause** — ohne Wallbox und ohne Home Assistant gibt es nichts, was Mate
  sagt, wo ein Ladevorgang stattgefunden hat: Jede Sitzung entsteht ohne Typ und muss von Hand
  gekennzeichnet werden — viele gleiche Klicks für jemanden, der nur zu Hause lädt, womöglich mit
  mehreren kurzen Nachladungen am Tag. Mit dieser Option entsteht ein neuer Ladevorgang als
  **Zuhause** und bleibt für die seltene öffentliche Sitzung änderbar. Der **Typ** gilt nur nach vorn
  — Ladevorgänge von vor dem Einschalten bleiben ohne Typ, genau wie sie sind — und das Einschalten
  verlangt eine ausdrückliche Bestätigung, damit es nie versehentlich passiert.
- **Und mit Preis, nicht nur mit Etikett 🆕** — ein als **Zuhause** entstandener Ladevorgang kam
  bisher mit grüner Plakette und ohne Kosten an, denn die Preisberechnung lief nur bei einer
  *Bestätigung* — von Hand oder von der Wallbox. Da er bereits bestätigt entstand, ging er durch
  keine von beiden. Jetzt wird er genau so berechnet, als hätten Sie seine Plakette selbst gedrückt
  — Zeitzonen-Tarife lesen die Stunde des Ladevorgangs, nicht die jetzige — und auch die bereits
  vorhandenen ohne Preis werden nachgetragen. Ein von Ihnen eingetragener Betrag wird nie
  überschrieben, und ein als kostenlos markierter Ladevorgang bleibt kostenlos.
- **Standardtyp für neue Ladevorgänge: Immer öffentlich 🆕** (5.11.0) — für alle, die nie zu Hause laden.
  Damit wird jeder neue Ladevorgang am Ende als **AC** oder **DC** markiert, nach der höchsten erreichten
  Leistung, und mit dem Preis dieses Typs berechnet. **HPC** ist die Kategorie der Ladesäule, das Auto
  meldet sie nicht: Diese Ladevorgänge werden als DC markiert und von Hand korrigiert, ebenso kostenlose
  und solche zu Hause. Ein von Ihrer Wallbox gemessener Ladevorgang bleibt zu bestätigen, ebenso einer,
  den Mate rekonstruiert hat, nachdem das Auto offline war. Ladevorgänge von vor dem Einschalten erhalten
  weder Typ noch Preis. Nur eine der beiden Optionen kann aktiv sein, und das Einschalten verlangt eine
  Bestätigung.

**Spalte 2 — Integrationen**

- **ABRP** — Senden von Telemetrie an A Better Routeplanner (siehe [§8](#8-die-integrationen-im-detail)).
- **Adresssuche** — der Dienst, um Adressen ↔ Koordinaten auf der Seite Navigation zu übersetzen und Start
  und Ziel Ihrer Fahrten sowie den Ort Ihrer Ladevorgänge zu benennen (Geoapify *empfohlen*, LocationIQ,
  TomTom). Erfordert einen kostenlosen **Schlüssel** des gewählten Dienstes; ohne ihn nutzt Mate den
  schlüssellosen Dienst von OpenStreetMap.
- **⚡ Ladestationen** — aktiviert die **Namen der Ladestationen** bei den Ladevorgängen (📍) und akzeptiert optionale
  Schlüssel (OpenChargeMap, TomTom), um die Suche anzureichern. Standardmäßig **deaktiviert**.
- **Wallbox** — verbinden Sie Ihre Wallbox für die **realen Kosten** und die eventuellen Steuerungen (siehe
  [§8](#8-die-integrationen-im-detail)).
- **MQTT → Home Assistant** — veröffentlicht die Daten des Autos als Entitäten in Home Assistant (siehe
  [§8](#8-die-integrationen-im-detail)).

**Spalte 3 — Daten und Wartung**

- **🔐 Zugang** — ein Passwort, um Mate zu öffnen. Es lohnt sich: ohne eines kann alles in Ihrem Netz
  Mate öffnen, und Mate kann Ihr Auto öffnen.

  Unter dem **Home-Assistant-Add-on** fragt das Panel nie danach, weil der Ingress bereits jede
  Anfrage authentifiziert: Dort gilt das Passwort für **Port 4000**, der geschlossen ist, solange Sie
  ihn nicht in der Konfiguration des Add-ons öffnen. Ist es verloren, setzen Sie im
  Home-Assistant-Panel ein neues; was unten zu `MATE_AUTH_PASSWORD` steht, gilt für Docker.

  Sie geben es **zweimal** ein, denn es lässt sich danach nirgends mehr nachlesen — gespeichert wird
  ein gesalzener Hash, nie der Klartext. **Wenn Sie es verlieren**, sind Sie nicht endgültig
  ausgesperrt: das Feld *Neues Passwort* fragt das alte nicht ab, Sie vergeben also von jedem noch
  angemeldeten Gerät aus einfach ein neues. Ist kein Gerät mehr angemeldet, überschreibt die
  Umgebungsvariable `MATE_AUTH_PASSWORD` das gespeicherte: geben Sie sie dem Container mit einem
  neuen Passwort, starten Sie ihn neu und melden Sie sich damit an. ⚠️ Sie *überschreibt* es, sie
  ersetzt es nicht: der vergessene Hash bleibt darunter in der Datenbank, und solange die Variable
  gesetzt ist, kann **Einstellungen → Zugang** ihn weder ändern noch löschen. Behalten Sie die
  Variable also: von da an ist sie das Passwort, und entfernen Sie sie, ist wieder das vergessene
  zuständig.

- **Datenbank** — Größe der DB und **Aufbewahrung der Positionen** (Retention): Sie können die
  GPS-Punkte „für immer" behalten (Standard) oder die älter als 6/12/18/24 Monate löschen, um Platz
  zu sparen. *Es werden nur die Positionen entfernt*: Fahrten (mit Strecke und den Messwerten
  unterwegs), Ladevorgänge und Ladekurven bleiben erhalten.
  Die Punkte einer noch laufenden Fahrt bleiben, bis sie endet, denn ihr Ende wird aus ihnen gelesen.
- **Export / Backup** — laden Sie **Fahrten (CSV)**, **Ladevorgänge (CSV)** und ein **Backup der Datenbank** herunter.
  Das Backup kommt **gzip-komprimiert** (`leapmotor_mate.db.gz`) 🆕 und wird in Stücken gesendet,
  damit auch eine große Datenbank nie ganz in den Speicher muss. Die Wiederherstellung nimmt
  **sowohl** die komprimierte Datei **als auch** ein vor dieser Änderung gesichertes `.db` an — nichts
  von dem, was Sie schon haben, hört auf zu funktionieren, und eine kleinere Datei lässt sich
  leichter aufbewahren oder dorthin synchronisieren, wo Sie sichern.
- **Automatische Sicherung** — einmal am Tag, ab der gewählten Stunde, eine datierte Kopie der Datenbank in
  einem Ordner Ihrer Wahl; die neuesten bleiben erhalten (standardmäßig 14). *Jetzt sichern* schreibt
  sofort eine. Welcher Ordner:
  - **Home-Assistant-Add-on**: einer in `/data` oder `/share`. Ein NAS fügen Sie in Home Assistant als
    Netzwerkspeicher mit der Verwendung *Share* hinzu: Es erscheint in `/share` unter dem vergebenen Namen,
    `/share/NAS/mate` ist also ein Ordner auf dem NAS. `/data/backup` verlässt den Rechner nur mit den
    Sicherungen von Home Assistant, wenn sie das Add-on enthalten.
  - **Docker**: ein Ordner auf einem eingebundenen Volume, mit seinem Pfad im Container
    (`-v /srv/mate-backup:/backup`, dann `/backup`).
  - **MateDesktop**: jeder Ordner des Computers, auch einer, den ein Sync-Client hochlädt.

  Ein Ordner im Container wird abgelehnt: Die Sicherung wäre weg, wenn der Container neu erstellt wird, und
  das geschieht bei jedem Update.
  Mate erstellt die Kopie neben seiner Datenbank und legt dann die fertige Datei in den Ordner: Während der
  Sicherung braucht der eigene Datenträger Platz für eine zweite Kopie der Datenbank.
- **🩺 Diagnose** — eine Momentaufnahme des Systems (Version, Modell, Zählwerte, letzte Abfrage, aktive
  Integrationen), die Möglichkeit, die **Logs anzusehen** (Poller/Web) und vor allem ein **Diagnosepaket
  herunterzuladen**, indem Sie die gewünschten Teile ankreuzen (Info, Poller-Log, Web-Log, **Rohsignale**). Das
  Paket ist **bereits von sensiblen Daten bereinigt**: **GPS entfernt** und VIN/Geheimnisse verschleiert, sodass es
  sicher anzuhängen ist, wenn Sie um Hilfe bitten. Die Integrationszeile führt den **Wallbox-Schalter** und
  **Home Assistant** getrennt auf: Ersteres sagt, ob die Funktion aktiviert ist, Letzteres nur, ob Mate HA
  erreichen kann. Es gibt auch eine **Suche nach verpassten Ladevorgängen**, während das Auto schlief.

  🆕 **Die Schieberegler, die Mates Verhalten ändern, brauchen jetzt ein Speichern.** Abfragetakt,
  Ladeerkennung, die erweiterten Schwellen: sie speicherten, sobald man den Regler losließ — ein
  Finger, der beim Scrollen darüberfuhr, änderte den Wert ungefragt. Der Regler bewegt sich weiterhin
  frei; geschrieben wird erst beim Speichern. **Und jede solche Änderung wird festgehalten** — wann,
  von was, auf was — und erscheint im Paket, sodass „es hat sich von selbst geändert" prüfbar wird.

  🆕 Das Paket enthält jetzt auch **die Zeilen selbst** — die Ladevorgänge und Fahrten der letzten
  zwei Wochen, direkt aus der Datenbank — sowie einen Abschnitt, der **jedes Mal auflistet, wenn sich
  die Batterie im Stand gefüllt hat**, zusammen mit dem, was Mate in diesem Moment sah: ob sich das
  Kabel gemeldet hat, ob Mate auf „lädt" geschlossen hat, den Strom, und ob die Daten frisch
  eintrafen oder die Cloud eine alte Messung wiederholte. Nichts Neues über Sie: es ist das, was Mate
  ohnehin aufzeichnete, endlich dort notiert, wo der Support es lesen kann. Weiterhin ohne Positionen.
- **⚙️ Erweitert** — Feineinstellungen für erfahrene Benutzer: Mindestschwelle, um einen übersprungenen Ladevorgang zu
  **rekonstruieren**, Schwelle des **Ruhestromverlusts (Vampire Drain)**, kW-Schwelle, um **DC** zu unterscheiden,
  und Mindesttemperatur für die Berechnung des **Batteriezustands**. Es gibt eine Schaltfläche, um die
  **Standardwerte wiederherzustellen**.

> 🆕 Wenn eine neue Funktion ankommt, kann ihre Karte ein **Neu**-Abzeichen anzeigen, bis Sie sie das erste Mal
> öffnen.

---

## 8. Die Integrationen im Detail

Alle Integrationen sind **optional** und standardmäßig **deaktiviert**. Sie werden über die **Einstellungen**
konfiguriert.

### Wallbox (für die realen Ladekosten)
Wenn Sie Ihre Wallbox verbinden, verwendet Mate die **tatsächlich gelieferte Energie** (auf der Wechselstromseite),
um die Kosten der Heimladungen zu berechnen, statt sie aus der Änderung des Prozentsatzes zu schätzen.

Mate liest die Wallbox **über Home Assistant**:

1. Aktivieren Sie unter *Einstellungen → Wallbox* die Option **Wallbox vorhanden**.
2. **Wenn Sie das Add-on von Home Assistant nutzen**, kann Mate HA von selbst erreichen: Es ist nicht nötig,
   Adresse oder Token einzugeben.
3. **Wenn Sie Mate als eigenständigen Docker nutzen**, geben Sie die **URL von Home Assistant** ein (z. B.
   `http://192.168.1.10:8123`) und ein **langlebiges Zugriffstoken** von HA und drücken dann **Verbindung testen**.
4. Mit den **Schlüsselwörtern** können Sie Mate helfen, die richtigen Entitäten Ihrer Wallbox zu erkennen (z. B.
   `wallbox, charger, evse, keba, pulsar`). Einige bekannte Wallboxen (z. B. V2C Trydan) werden automatisch erkannt;
   die „Fallen"-Entitäten (Solar/Haus) werden ausgeschlossen.
5. Öffnen Sie die Entitätsliste, um zu prüfen, ob Mate die richtigen **Energie-/Leistungssensoren** erfasst hat.
6. Option **„Zuhause automatisch"**: weist Ladevorgänge, die an Ihrer Wallbox erfolgt sind, automatisch das Etikett
   **Zuhause** zu.

### ABRP (A Better Routeplanner)
Sendet die Telemetrie des Autos an ABRP für die Routenplanung in Echtzeit.

1. Aktivieren Sie unter *Einstellungen → ABRP* die Option **ABRP aktivieren**.
2. Fügen Sie Ihr ABRP-**Token** ein (Sie finden es in den „Generic"-/Telemetrie-Einstellungen Ihres ABRP-Kontos).
3. Speichern. Der Status der Integration erscheint in der Kopfzeile der Karte.

### MQTT → Home Assistant
Veröffentlicht den Zustand des Autos (Ladung, Reichweite, Position, Türen, Ladezustand…) als **Entitäten in Home
Assistant**, mit **Auto-Discovery**. Sie können das Auto auch über die Entitäten von HA **steuern** — einschließlich eines beschreibbaren **Ladelimits** (`number`) zum Einstellen des Ziel-SoC und einer beschreibbaren **Ladeplan**-`text`-Entität, die einen JSON-Plan für Automationen entgegennimmt (`{"start":"23:00","soc":90}` — jedes Feld ist optional, und was Sie weglassen, bleibt unverändert). Zum Klima kommen die **beschreibbare Lüfterstufe** (`number`, 1–7, bei Autos mit mehr Stufen mehr, z. B. 1–9), der **beschreibbare Umluft-Schalter** (Frischluft ↔ Umluft) und ein **Klimamodus**-Sensor (AUTO / Kühlen / Heizen / Lüften) hinzu. Außerdem gibt es vier **schreibgeschützte** V2L-Entitäten: **`V2L Active`** (Binärsensor), **`V2L Power`** (W) und **`V2L Session Energy`** (Wh), die Schätzung dessen, was beim Verbraucher ankommt, und **`V2L Battery Energy`** (Wh), was in der Sitzung die Batterie verlassen hat, sowie einen Binärsensor **`Ready`**, der angeht, sobald das Auto eingeschaltet ist — noch bevor es losfährt, also solange eine Automatisierung überhaupt noch handeln kann. Ein Sensor **`Sunshade Position`** zeigt, wie weit die Sonnenblende offen ist, in % (0 = geschlossen); der Binärsensor **`Sunshade`** bleibt, wie er war, und ist bei jeder Öffnung an. Bei einem Auto mit Range Extender gibt es drei Kraftstoff-Sensoren: **`Fuel Level`** (%), **`Fuel Volume`** (L, die Liter, die das Auto zählt) und **`Fuel Range`** (km allein mit Kraftstoff); ein leerer Tank zeigt 0, und ein reines Elektroauto bekommt sie nicht. Die vier Zahlen des Trends des Verbrauchs über der Temperatur (siehe *Statistiken*) sind die Sensoren **`Consumption Trend a`**, **`b`**, **`c`**, **`d`** (kWh/100 km, mit T in °C), bei einem Range Extender zusätzlich **`Fuel Trend a`**…**`d`** (L/100 km); sie sind nicht gerundet, und ihre Attribute nennen `t_min` und `t_max`, die Temperaturen, auf denen die Kurve berechnet ist (außerhalb davon ist sie eine Vermutung), `n` Fahrten und `r2`. Sie werden alle 5 Minuten neu berechnet und sind unbekannt, nie 0, solange es keine Kurve gibt.

Entitäten, die **Ihr** Auto nicht unterstützt, bleiben Ihnen nicht: Was das Modell nicht hat (Sitzheizung,
Lenkrad…), wird gar nicht erst erzeugt, und eine **Temperatur-Entität**, deren Sensor das Auto nie gemeldet
hat, wird **entfernt** — nicht für immer auf `unknown` stehen gelassen. Die Entfernung kommt, wenn die
Belege kommen (etwa eine halbe Stunde Updates), ohne Neustart, und wenn der Sensor zu antworten beginnt,
**kehrt die Entität zurück**.

Zuletzt sind zwei weitere Entitäten dazugekommen 🆕: **Klimaleistung**, die Watt, die die Klimaanlage
gerade zieht (so sieht eine Automatisierung, dass der Innenraum geheizt oder gekühlt wird), und
**Außentemperatur**, die Lufttemperatur aus dem Wetter — Letztere nur, solange der entsprechende
Schalter an ist (siehe *Übersicht*).

Und noch eine 🆕: **OTA-Update-Hinweis**, an, wenn im Postfach Ihres Leapmotor-Kontos eine Nachricht
über ein Software-Update liegt, mit Titel und Datum der Nachricht als Attribute — genug, damit eine
Automatisierung Sie benachrichtigt. Richtig verstanden: Das Postfach gehört zum **Konto**, bei zwei
Fahrzeugen erscheint derselbe Hinweis also an beiden, und er sagt, dass eine Nachricht eingetroffen
ist, nicht dass Ihr Fahrzeug ein Update offen hat. Leapmotor veröffentlicht keinen Update-Status,
eine Versionsnummer gibt es daher nicht.

1. Bereiten Sie einen **MQTT-Broker** vor (üblicherweise das *Mosquitto*-Add-on in Home Assistant).
2. Aktivieren Sie unter *Einstellungen → MQTT* die Option **MQTT aktivieren** und füllen Sie aus:
   - **Broker** (z. B. `192.168.1.10` oder `core-mosquitto`) und **Port** (Standard `1883`);
   - **Benutzername** und **Passwort** des Brokers;
   - **Präfix** der Topics (Standard `leapmotor`);
   - Optionen: **Discovery** (empfohlen), **TLS** und **TLS unsicher**, wenn Sie selbstsignierte Zertifikate
     verwenden.
3. Drücken Sie **Verbindung testen**, um die Verbindung zu prüfen, dann **Speichern**. Innerhalb weniger Sekunden
   erscheinen die Entitäten in Home Assistant.

> Für die Befehle über MQTT verlangt das Auto weiterhin den PIN: Mate verwendet ihn automatisch mit den
> gespeicherten Zugangsdaten.

---

**Wenn mehrere Mate denselben Broker nutzen 🆕** — etwa das normale Add-on und das BetaTester-Add-on
— geben Sie jedem ein **eigenes Topic-Präfix** (*Einstellungen → MQTT*). Bei gleichem Präfix und
gleichem Auto sind sie für Home Assistant **ein Gerät**: das zweite scheint nicht zu funktionieren,
und vor allem wird **jeder Befehl zweimal ausgeführt**. Mate erkennt das jetzt und sagt es; die
BetaTester-Version zieht von selbst um, die normale bleibt immer stehen.

## 9. Demo-Modus

Der **Demo-Modus** dient dazu, Mate ohne Auto und ohne Konto auszuprobieren: Er startet mit **einem Monat
fingierter, aber realistischer Daten**. Sie können ihn auf zwei Arten aktivieren:

- über den Assistenten beim ersten Start, Schaltfläche **🧪 Demo ausprobieren**;
- oder indem Sie den Container mit der Variablen `MATE_DEMO=1` starten.

In der Demo: Die Daten sind ausdrücklich fingiert (Abzeichen **DEMO**), die Befehle sind **simuliert** (es wird
kein Auto kontaktiert) und ein Banner oben bleibt immer sichtbar mit der Schaltfläche zum **Verlassen**. Beim
Verlassen kehrt Mate zur normalen Konfiguration zurück.

---

## 10. Häufige Fragen und Fehlerbehebung

**Das Auto geht oft „offline" / ich sehe ständig „Token ungültig".**
Fast immer liegt es daran, dass **dasselbe Leapmotor-Konto anderswo verwendet wird** (offizielle App, eine andere
Integration, eine zweite Mate-Instanz). Verwenden Sie ein **nur für Mate bestimmtes Konto** und **ändern Sie
dessen Passwort**, indem Sie es nur hier benutzen (so wird der andere Client hinausgeworfen und kehrt nicht
zurück). Siehe [Voraussetzungen](#2-bevor-sie-beginnen-die-voraussetzungen).

**Mate meldet „incorrect account or password", die App meldet sich aber an.**
Die Leapmotor-App kann nur die ersten 16 Zeichen eines Passworts übernehmen und den Rest ohne Hinweis
verwerfen. Ist Ihr Passwort länger und haben Sie es in der App eingegeben oder eingefügt, versuchen Sie
es in Mate nur mit seinen ersten 16 Zeichen. Andernfalls prüfen Sie, ob die E-Mail-Adresse die des
Kontos ist, ohne zusätzliche Zeichen.

**Ein Befehl meldet „Timeout" / bernsteinfarbener Hinweis.**
Das ist (in der Regel) kein Problem von Mate. Die Befehle erfolgen in *Echtzeit* und hängen von der
**Erreichbarkeit des Autos** ab (Empfang, Standby). Mate versucht es erneut, und oft geht der Befehl trotzdem
durch. Der Indikator **„Fahrzeug-Reaktion"** in der Übersicht gibt Ihnen einen Eindruck von der Lage.

**Nach einer Offline-Phase fehlen Fahrten oder Kilometer.**
Wenn das Auto unerreichbar war, können einige Daten nicht erfasst worden sein. Die Ladevorgänge, die „im Schlaf"
erfolgten, werden in der Regel aus dem Sprung des Ladestands **rekonstruiert**; die verlorenen Kilometer lassen
sich nicht immer wiederherstellen. Die **Suche nach verpassten Ladevorgängen** (Einstellungen → Diagnose) hilft, nicht
erfasste Ladevorgänge wiederzufinden.

**Ich sehe einen seltsamen Ladevorgang / absurde Kosten.**
Mate hat Schutzmechanismen gegen unmögliche Werte (z. B. Wallbox-Zähler, die den Gesamtwert seit Inbetriebnahme
melden). Auch der umgekehrte Fall ist abgedeckt: Bleibt der Wallbox-Zähler mitten im Ladevorgang **stehen**,
während das Auto weiter Strom zieht, vertraut Mate seinem Gesamtwert für diesen Ladevorgang nicht mehr und
rechnet über die in der Batterie angekommene Energie ab — der Zählerwert wäre um alles zu niedrig, was er im
Stillstand versäumt hat. Dazu kommt ein dritter Fall: Bleibt ein Ladevorgang länger als zehn Minuten offen, **ohne dass der Zähler überhaupt gelesen wurde** — Home Assistant aus, Mate mitten im Ladevorgang neu gestartet —, ist der Gesamtwert ebenfalls keine Messung dieses Ladevorgangs, und es geschieht dasselbe. (Der Zähler wird weiter gelesen, während die Cloud **des Autos** nicht antwortet: Er steht in Ihrem Haus, nicht dahinter.) Und ein Wirkungsgrad über 100 % ist unmöglich und wird deshalb nie angezeigt.
Wenn ein öffentlicher Ladevorgang einen komplizierten Tarif hat, tragen Sie den gezahlten
Gesamtbetrag in **✎ Manuell** ein, ganz unten im Menü seines Typs.

**Das Diagramm des Ruhestromverlusts (Vampire Drain) ist leer.**
Es braucht in den letzten Tagen mindestens eine **lange Parkphase** mit einem messbaren Ladungsrückgang. Wenn das
Auto immer am Laden ist oder im geparkten Zustand schläft, kann es an Material fehlen. Mate erfasst auch den
Rückgang, der sich erst beim Aufwachen „offenbart".
Eine weitere häufige Ursache ist die **Schwelle des Ruhestromverlusts** unter *Einstellungen → Erweitert*: Wenn
Sie sie über die realen Rückgänge Ihres Autos angehoben haben, zeichnet das Diagramm nichts. Setzen Sie sie wieder
auf etwa **0,2** (oder drücken Sie **Reset**) und die Fenster erscheinen wieder. Seit **v1.22.4** sagt die Seite es
Ihnen ausdrücklich — sie zeigt trotzdem den typischen Wert und einen Hinweis „unter Ihrer Schwelle", statt leer zu
wirken.
Seit **v3.10.5** folgt auf das Diagramm zusätzlich **die zuletzt verworfene Standphase** mit ihrer Dauer, ihrem
Rückgang und dem Grund — ein Diagramm, das seit Tagen nicht wächst, wirkt damit nicht mehr defekt. Meist lautet der
Grund, dass das Auto **0,1 %** verloren hat, also einen einzigen Schritt seines Ladesensors: darunter lässt sich ein
Rückgang nicht vom Rauschen unterscheiden, und Mate zeichnet lieber nichts als eine erfundene Zahl.

**Ich habe eine Leapmotor REEV (Hybrid mit Range-Extender).**
Ab **4.7.0** unterstützt, im gewöhnlichen Build: die REEV-Seite, das Benzin je Fahrt und je Zeitraum
und die REEV-Batteriepakete im Assistenten. Das BetaTester-Build wird dafür nicht mehr gebraucht.
Der Benzinwert ist der des Autos selbst, aus Leapmotors Historie je Fahrt — dieselbe Zahl, die die
offizielle App zeigt. Wo die Cloud keinen Eintrag zu einer Fahrt hat, rechnet Mate die Liter aus dem
Tank aus, und jede Zahl sagt, welche der beiden auf dem Bildschirm steht. Das Fenster der Cloud
umfasst etwa 28 Tage, in einer langen Historie lesen ältere Fahrten also die Antwort des Tanks, die
rund 20 % niedriger ausfällt.
Eine Fahrt, die nichts verbrannt hat, liest `0 L` mit *rein elektrisch* daneben — das ist nicht
dasselbe wie eine Fahrt, deren Tank nicht gelesen werden konnte: die bleibt leer.
Bei einem Range-Extender wird die **Rekuperation** nicht angezeigt, weil ein Generator, der den Akku
während der Fahrt nachlädt, sich nicht vom Bremsen unterscheiden lässt.
Sie nutzen bereits das BetaTester-Build? Sie müssen nicht wechseln — es funktioniert weiter. Wenn Sie
möchten, ist es eine Sicherung und eine Wiederherstellung, in dieser Reihenfolge:
[Vom BetaTester-Build zum offiziellen](BETA-TO-OFFICIAL.md).

**Mate empfängt keine Daten, und ich habe eine Firewall (Synology oder eine andere).**
Mate muss von außen nie erreichbar sein. Die einzige **eingehende** Regel, die es braucht, ist TCP
**4001** aus dem eigenen Netz, damit Sie die Seite öffnen können. Alles andere ist **ausgehend**: DNS
auf Port 53, dann HTTPS auf 443 zu `app-gw-global-master.leapmotor-international.de` und
`appgateway.leapmotor-international.de` — derselbe Lastverteiler in AWS Frankfurt, dessen Adressen
wechseln: Erlauben Sie die Namen oder die Region und legen Sie nie die Adressen von heute fest.
Deshalb ändert es nichts, dem Firewall-Profil Ports oder Länder hinzuzufügen: Diese Regeln
beschreiben **eingehende** Verbindungen, und die Antworten der Cloud kommen über eine Verbindung
zurück, die Mate selbst geöffnet hat. Was es stoppt, ist die abschließende „alles verbieten"-Regel
des Profils, angewandt auf den Verkehr, der die Docker-Bridge verlässt.
Auf einer Synology hat das funktioniert
([#384](https://github.com/ProtossBlaster/leapmotor-mate/issues/384)): Lesen Sie das Netz des
Containers — sein Gateway und seine Adresse, zum Beispiel `172.28.0.1` und `172.28.0.2` — und legen
Sie dann eine Regel an, die **alle Ports** für diesen ganzen Bereich erlaubt (`172.28.0.1` bis
`172.28.255.254`), und schieben Sie sie **ganz nach oben**, über die anderen. Der Rest des Profils,
das „alles verbieten" eingeschlossen, kann genau so bleiben.
Seit **4.7.18** endet eine fehlgeschlagene Verbindung im Protokoll und auf der Einrichtungsseite mit
einem Wort — `dns_failure`, `connection_refused`, `timeout`, `network_unreachable`… —, das auf einen
Blick sagt, ob der Rechner den Namen nicht auflösen oder die Adresse nicht erreichen kann. Seit
**4.8.0** wird dieses Wort nicht mehr von Mates eigener Meldung „login temporarily deferred"
verdeckt.

**Ich bin nicht in Europa.**
Derzeit funktioniert Mate nur mit der **europäischen** Leapmotor-Cloud. Konten auf Servern anderer Regionen können
sich nicht anmelden.

**Wie mache ich ein Backup?**
Unter *Einstellungen → Export/Backup* laden Sie die Datenbank (und die CSVs) herunter. Bewahren Sie die DB
**zusammen mit ihrer `secret.key`** auf.

---

## 11. Glossar

- **SoC** (*State of Charge*) — Ladestand der Batterie in Prozent.
- **SoH** (*State of Health*) — Gesundheitszustand der Batterie: verbleibende Kapazität gegenüber dem Neuzustand.
- **AC / DC** — Wechselstrom (langsames Laden, zu Hause/an AC-Säulen) / Gleichstrom (Schnell- und
  Ultraschnellladen).
- **Zuhause / AC / Schnell (FAST) / HPC / Gratis** — die Ladetypen, die Mate erkennt oder die Sie zuweisen können;
  ein Ladevorgang ohne Typ liest sich als **✎ Manuell**, wenn Sie seinen Preis eingetragen haben,
  sonst als **❓ Zu bestätigen**; „HPC" ist das Laden mit sehr hoher Leistung.
- **TOU** (*Time-of-Use*) — Tarif mit **Zeitfenstern** (unterschiedliche Preise je Tag/Stunde).
- **Regen** (Rekuperation) — Energie, die beim Bremsen/Vom-Gas-Gehen **zurückgewonnen** und wieder in die Batterie
  gespeist wird.
- **Vampire Drain** — was das Auto im **komplett ausgeschalteten** Zustand verbraucht, gemessen vom
  Ausschalten bis zum nächsten Einschalten. **Enthält Heizen/Kühlen bei ausgeschaltetem Auto** (so
  gewollt: Auto aus → zählt als Verlust). Leerlauf bei *eingeschaltetem* Auto (geparkt, Motor/Klima an)
  zählt hier nicht.
- **Polling** — das regelmäßige Auslesen des Fahrzeugzustands aus der Cloud (entlädt das Auto nicht).
- **Wallbox** — Ihre heimische Ladestation.
- **Poller / Web** — die beiden internen Komponenten von Mate: der *Poller* sammelt die Daten, das *Web* zeigt die
  Oberfläche. Für Sie als Benutzer ist das ein Detail: Sie arbeiten zusammen.
- **VIN** — die Fahrgestellnummer des Autos; sie identifiziert Ihr Fahrzeug eindeutig.
- **Bedien-PIN** — der vierstellige PIN des Autos, am Auto eingestellt und nötig, um die Fernbefehle
  zu autorisieren.

---

> 📌 **Hinweis zur Pflege des Handbuchs.** Dieses Dokument beschreibt die Version **v3.11.0**. Wenn sich etwas für
> den Benutzer Sichtbares ändert (eine neue Seite, eine Option, ein Ablauf), aktualisieren Sie den entsprechenden
> Abschnitt und die Versionszeile oben. Es ist als Grundlage für die Übersetzungen (EN/FR/DE) gedacht: Die Struktur
> ist bewusst dieselbe wie die der Oberfläche.
