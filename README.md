# LoxBerry-Plugin BLE-Scanner NG

Version 1.3.55

Erkennt Bluetooth-Low-Energy-Geräte in Reichweite und meldet dem Loxone
Miniserver, ob ein hinterlegter Tag anwesend ist — samt Signalstärke,
Zeitstempel und, wo das Gerät sie mitsendet, Temperatur, Luftfeuchte und
Batteriestand. Typischer Einsatz: Schlüsselanhänger als Anwesenheitserkennung.

## Neu in 1.3.55

- **Behoben – „ausgefallen“ zu früh gemeldet:** Wurde der Dienst neu gestartet, während der Bluetooth-Adapter kurz weg war, galt der Ausfall als nie beendet. Wochen später meldete das Plugin schon den nächsten kurzen Aussetzer sofort statt erst nach fünf Minuten. Die fünf Minuten zählen jetzt nur noch beobachtete Zeit.
- **Behoben – fehlende Entwarnung:** Kam der Adapter nach einem gemeldeten Ausfall erst mit einem Neustart zurück, blieb „wieder in Ordnung“ aus. Jetzt meldet der Dienst die Rückkehr, sobald die Suche nach dem Start läuft.
- **Behoben – Ausfall ohne eingerichteten Tag:** Ist kein Tag aktiv, meldet das Plugin weder einen Ausfall des Scanners noch seine Rückkehr. Der Healthcheck sagte in diesem Fall schon bisher nur „Noch nicht eingerichtet“.
- **Behoben – Ausfall im laufenden Betrieb blieb stumm:** Antwortete Bluetooth nicht mehr, etwa weil der Adapter abgezogen oder gesperrt war oder `bluetoothd` stand, versuchte der Dienst nur, sich neu zu verbinden. Jetzt meldet er nach fünf Minuten „Der Bluetooth-Scanner ist ausgefallen“. `server/ok` und `server/adapter_ok` gehen in diesem Fall sofort auf 0, bis wieder ein Gerät empfangen wird; bisher blieben beide auf 1. Den Grund zeigt der Reiter *Test*. Das gilt, solange „Adapter wiederbeleben, wenn nichts mehr ankommt“ eingeschaltet ist, und das ist es ab Werk.
- **Behoben – Dienst angehalten:** Wurde der Dienst mit dem Knopf angehalten, während der Scanner als ausgefallen gemeldet war, blieb ein andauernder Ausfall nach dem nächsten Start stumm, und nach einem behobenen kam Tage später noch „läuft wieder“. Mit dem Anhalten ist die Meldung jetzt erledigt: Ein andauernder Ausfall wird nach fünf Minuten neu gemeldet, eine Entwarnung kommt nicht mehr. Nach einem Neustart des Dienstes oder einem Update gilt eine gemeldete Störung wie bisher als gemeldet.
- **Behoben – Entwarnung ging verloren:** Ließ sich „läuft wieder“ in dem Augenblick nicht weitergeben, etwa weil der LoxBerry überlastet war, blieb die Entwarnung aus und der nächste Ausfall ebenfalls. Jetzt versucht es das Plugin erneut, erst nach einer Minute, dann in wachsendem Abstand bis zu einer Viertelstunde.
- **Ansagen und SignalBot:** Hat sich eine Störung schon erledigt, bevor die Meldung hinausgeht, wird sie nicht mehr gesendet. Was während einer laufenden Ansage dazukommt, geht gleich danach hinaus und bleibt nicht liegen. Tritt dieselbe Störung nach einer Entwarnung bald wieder ein und hält an, kommt die zweite Meldung, sobald die eingestellte Sperre („Dieselbe Meldung frühestens wieder nach“) vorbei ist; bisher blieb sie aus. Wird eine Meldung eingeschaltet, während die Störung schon besteht, kommt sie nach der üblichen Wartezeit einmal; bisher blieb sie aus. Wer die Ansage ausschaltet, während eine Meldung noch auf das Ende der Sperre wartet, bekommt sie über SignalBot, sofern das eingeschaltet ist.
- **Healthcheck bei voller oder gesperrter Speicherkarte:** Lassen sich Daten- oder Konfigurationsordner des Plugins nicht beschreiben, nennt der Healthcheck das jetzt als Warnung.
- **SignalBot ohne Broker:** Ist der MQTT-Broker gerade nicht erreichbar, holt das Plugin die Meldung nach, sobald er wieder da ist, auch die Entwarnung. Bisher ging sie verloren.

## Neu in 1.3.54

- **Neu – Zustand im Healthcheck des LoxBerry:** Das Plugin meldet dem LoxBerry selbst, ob es arbeitet. Geprüft wird: der Dienst und das Alter seines letzten Lebenszeichens, der Zugriff auf den Bluetooth-Adapter und der Empfang, die Verbindung zum MQTT-Broker, Thermometer ohne Messwert oder mit falschem Bind-Key, die Dateien mit den Schlüsseln und die Haken im MQTT-Gateway V2. Zu sehen ist das in LoxBerry unter *Healthcheck*.
- Fehlt in der `general.json` die Angabe, ob das MQTT-Gateway von selbst startet (LoxBerry 3.0), gilt es jetzt wie bei LoxBerry selbst als eingeschaltet. Bisher meldete das Plugin dort zu Unrecht, das Gateway sei aus.
- Fehlt die Einstellungsdatei oder eine der Schlüsseldateien (`bindkey.json`, `irk.json`) oder ist sie leer oder beschädigt, etwa nach einem Stromausfall, holt das Öffnen der Plugin-Seite sie aus der Zweitschrift zurück und sagt es. Bisher zeigte die Seite dann die Werkseinstellungen, und schon eine Sprachansage konnte auch die Zweitschrift damit überschreiben. Auch eine Aktualisierung überschreibt die Zweitschrift dann nicht mehr.
- Bricht eine Aktualisierung ab, liegen danach die mitgelieferten Werkseinstellungen im Konfigurationsordner. Das Plugin erkennt das jetzt und holt die eigenen Einstellungen aus der Zweitschrift zurück. Bisher galten dann die Werkseinstellungen.
- Während einer Aktualisierung fassen „Starten“ und „Neu starten“ den Dienst nicht an und sagen es. Die Installation startet ihn am Ende selbst, wenn er vorher lief; „Anhalten“ wirkt weiterhin und gilt auch danach.
- Wird eine abgebrochene Aktualisierung wiederholt, etwa nach einem Stromausfall, kommen Einstellungen und Daten auf den Stand davor zurück.
- Springt die Uhr des LoxBerry während einer Aktualisierung zurück, ruht der Hintergrundlauf trotzdem bis zu ihrem Ende. Bisher konnte er mitten in der Aktualisierung anlaufen.

## Neu in 1.3.53

- **Neuer Reiter „Schaubild“:** Er zeigt die Anwesenheit je Tag über 24 Stunden, den Empfang beim Kommen und Gehen mit den beiden Schwellen und die kurzen Aussetzer mit der Frist „Abwesend nach“. Schwellen und Frist lassen sich im Bild ziehen und übernehmen. Testmodus, Kalibrierung und Batterielauf sind dort ab Werk gesperrt; der Probelauf zeigt, was gesendet würde, und darunter stehen die letzten 20 Befehle.
- Die Live-Ansicht fragt nur noch ab, solange die Seite sichtbar ist.
- **Berichtigt – Entfernen eines anderen Plugins:** LoxBerry ruft beim Entfernen eines Plugins auch die Entfernungsskripte der Plugins auf, deren Name gleich beginnt. Dieses Plugin prüft jetzt, ob es selbst gemeint ist, und tut sonst nichts.
- Das Entfernungsskript erkennt das LoxBerry-Verzeichnis nur noch an, wenn darin `config/system/general.json` liegt.
- Eingaben, die nur aus Ziffern bestehen dürfen, werden ohne die PHP-Erweiterung `ctype` geprüft.
- **Berichtigt:** „Testmeldung senden“ und „Testansage“ zeigen ihre Erfolgsmeldung; bisher blieb sie aus.
- Beschriftungen sind mit ihrem Eingabefeld verbunden: Ein Klick auf den Text setzt den Cursor in das Feld, und ein Vorleseprogramm nennt es.
- Kommt ein Eingabewert als Liste statt als Text, antwortet das Plugin mit „400“ und einer Erklärung statt mit einer PHP-Meldung.
- **Neu – Zertifikat des Miniservers:** Ist die Verbindung zum Miniserver verschlüsselt, prüft das Plugin jetzt dessen Zertifikat: anerkannte Stelle und Loxone-Name des Miniservers. Lässt es sich nicht prüfen, verbindet das Plugin wie bisher und meldet es im Protokoll und im Reiter *Test*. Wer das nicht will, wählt unter *Einstellungen* → *Verbindung zum Miniserver* „verschlüsselt, nur mit geprüftem Zertifikat“; dann sendet der HTTP-Weg in diesem Fall nichts.
- Reiter *Test*: Ist ein Eintrag der Sprachausgabe ungültig, nennt die Prüfzeile ihn samt Grund. Bisher stand dort nur, dass die Ansage aus ist.

## Neu in 1.3.52

- Gemeinsames Sprachmodul 1.5.1 (Beitrag von Liver64, AWM-Abfuhr PR #4): Ist das Plugin Sonos4Lox auf demselben LoxBerry installiert und sind dort Zonen eingerichtet, wird die Sonos-Zone (Sprachausgabe und weitere Ausgabeziele) aus einer Liste gewählt statt von Hand eingetippt. Ohne Sonos4Lox bleibt das Eingabefeld. Ein gespeicherter Zonenname, den Sonos4Lox nicht mehr kennt, bleibt erhalten und wählbar.
- Interne Verweise in Kommentaren vereinheitlicht; am Verhalten ändert sich nichts.
- In der Oberfläche fehlte an einzelnen Stellen das Leerzeichen zwischen zwei Angaben, weil PHP den Zeilenumbruch hinter `?>` verschluckt (etwa „Zustandaus“ statt „Zustand aus“); berichtigt.

## Neu in 1.3.50

- **Themen-Präfix auf einem gemeinsamen Bereich (Entscheidung des Hausherrn 23.11.2026 „Nur gemeinsame Bereiche“):** Ein MQTT-Präfix, das einer der gemeinsamen Bereiche unter `haus/` ist oder darin beginnt (`haus/<bereich>` bzw. `haus/<bereich>/…` für abfahrt, abfuhr, alarm, ansage, anwesenheit, energie, fahrzeug, kalender, klima, pv, raumklima, sonne, speicher, strompreis, szene, tag, tuer, usv, wetter), weisen Speichern im Reiter *MQTT* und das Zurückspielen einer Sicherung jetzt mit Namen ab: Dort liefern die Plugins einander Zustände ohne eigenes Präfix. `haus` allein und andere Präfixe unter `haus/` (etwa `haus/fenster`) bleiben erlaubt; Groß und Klein zählen wie bei MQTT. Ist ein solches Präfix schon gespeichert, ändert sich am Betrieb nichts – das Plugin sendet weiter darunter, nennt es einmal im Protokoll, und der Reiter *Test* zeigt die Zeile „Liegt das Themen-Präfix außerhalb der gemeinsamen Bereiche unter haus/?“ rot. Liste und Texte kommen aus dem gemeinsamen Modul `haus_bereiche.php` bzw. `haus_bereiche.py` im Dienst (die Oberfläche nimmt ohnehin kein Präfix mit Schrägstrich an).
- **Statusmeldungen an SignalBot (Auftrag des Hausherrn 23.11.2026):** Im Reiter *Einstellungen* steht unter den Sprachansagen der neue Block „Meldungen an SignalBot“, ab Werk aus. Eingeschaltet schickt das Plugin dieselben Anlässe, die es ansagen kann – je Anlass eigener Haken, auch ohne eingerichtete Ansage – als Nachricht über MQTT an das Plugin SignalBot (Thema `haus/meldung/<ordner>`, nie retained; SignalBot ab 0.9.44 mit „Meldungen unter haus/meldung annehmen“ und diesem Ordner unter „Meldungen anderer Plugins annehmen von“). Dieselbe Meldung frühestens wieder nach der eingestellten Sperre (Vorgabe 60 Minuten), „wieder da“ nur nach einer gemeldeten Störung, höchstens 10 Nachrichten je Stunde, darüber eine Sammelzeile; die Nachtruhe stellt SignalBot. Ein Text, der wie ein Zugangsdatum aussieht, geht nicht hinaus. Der Knopf „Testmeldung senden“ prüft den Weg mit Quittung, die Zeile darunter nennt die letzte. Gemeinsames Modul `meldung.php`, Texte im Abschnitt `[SIGNALMELDUNG]`.
- Gemeinsames Sicherungsmodul auf 1.3.0 nachgezogen (Einheitlichkeit, wie in der Welle Lade-Beanstandungen); am Verhalten von „Einstellungen sichern“ und „Einstellungen zurückspielen“ ändert sich nichts.

## Neu in 1.3.49

- **Berichtigt – reservierter Name `datum_text` unter `haus/klima/`:** Ein Thermometer mit dem Namen `datum_text` wird jetzt wie `zaehler` oder `heute` abgewiesen: beim Speichern beanstandet, im Reiter Test gemeldet und nicht gesendet. Weatherdata sendet seit 0.9.13 das Thema `haus/wetter/datum_text`; der Name fehlte in der Liste der reservierten Namen (Regeln/07). Oberfläche und Dienst führen dieselbe Liste; der Reiter Test vergleicht sie weiter.

## Neu in 1.3.48

- **Berichtigt – reservierte Namen unter `haus/anwesenheit/` und `haus/tag/`:** Bisher landete eine Person namens „Jemand“ oder „Zaehler“ (auch aus der WLAN-Zuordnung) unter `haus/anwesenheit/jemand` bzw. `haus/anwesenheit/zaehler` und überschrieb die Sammelaussage oder das Lebenszeichen; ebenso ein Tag mit dem Alias `zaehler` unter `haus/tag/`. Solche Namen werden jetzt abgewiesen und gemeldet, nicht umbenannt: Unter `haus/anwesenheit/` sind `jemand`, `zaehler` und `anbieter` reserviert, unter `haus/tag/` `zaehler` und `anbieter`. Der Dienst sendet unter einem solchen Namen nichts, die Person zählt nicht in `haus/anwesenheit/jemand`, und das Protokoll nennt sie einmal. Der Reiter Test zeigt die Zeile „Haus-Themen“ rot, und beim Speichern wird die Einstellung beanstandet (gespeichert wird dann nichts). Abhilfe: Person bzw. Alias umbenennen oder den Haken abnehmen.
- Reiter Test: Die reservierten Namen der Haus-Themen (`haus/anwesenheit`, `haus/tag`, `haus/klima`) werden zwischen Oberfläche und Dienst verglichen, wie schon die reservierten Zweignamen.

## Neu in 1.3.47

- Gemeinsames Sprachmodul 1.5.0 (Entscheidung des Hausherrn 22.11.2026): Die Nachtruhe der Ansagen kann an Nicht-Schultagen (Samstag, Sonntag, Feiertage, Ferien) später enden. Neues Feld „Nachtruhe an Nicht-Schultagen bis“ bei „Wann gesprochen wird“, ab Werk leer: Dann gilt die Zeit, die im Plugin Ferien und Feiertage eingestellt ist (MQTT-Thema `haus/ansage/nachtruhe_frei_bis`); ohne sie endet die Nachtruhe wie an Schultagen. Ob heute ein Schultag ist, sagt `haus/kalender/heute/frei` (nur bei `haus/kalender/datum` = heute); ohne diese Aussage zählen nur Samstag und Sonntag. Dringende Ansagen übergehen die Nachtruhe wie bisher. Ohne Vorgabe und ohne eigene Zeit ändert sich nichts.
- Reiter Test: neue Zeile zum Ende der Nachtruhe an Nicht-Schultagen (Quelle der Zeit, Art des heutigen Tages).

## Neu in 1.3.46

- **Geändert – Namen unter `haus/anwesenheit/` und `haus/tag/` nach der gemeinsamen Namensregel (Entscheidung des Hausherrn 22.11.2026):** Die Namen entstehen jetzt wie unter `haus/klima/` und in den übrigen Plugins: klein, Umlaute ausgeschrieben, jede Folge anderer Zeichen außer a–z, 0–9, `_` und `-` wird ein einziges `_`, ein `_` am Anfang und am Ende fällt weg, höchstens 40 Zeichen. Bisher wurde auch `-` zu `_`, und jedes Zeichen wurde einzeln ersetzt. **Ein Name mit `-`, mit mehreren Leer- oder Sonderzeichen hintereinander oder mit solchen Zeichen am Anfang oder Ende ändert sich deshalb** (Beispiel: „Gäste-Zimmer Süd“ war `gaeste_zimmer_sued`, ist jetzt `gaeste-zimmer_sued`); Namen aus Buchstaben, Ziffern und einzelnen Leerzeichen bleiben gleich. Die zurückbehaltenen Themen unter dem alten Namen räumt das Plugin über seine Merkliste ab. Wer einen solchen Namen in einem anderen Plugin (etwa MG iSmart oder Renault NG, „Bei Ankunft sofort abfragen“) oder in Loxone eingetragen hat, trägt den neuen ein. Ein aus der Cloud neu übernommener Tag bekommt seinen Alias nach derselben Regel; bestehende Aliase bleiben, wie sie sind. Gemessen auf dem Arbeitsrechner (Python mit nachgebildetem Broker, PHP 7.4 und 8.4); am Gerät nicht gemessen.

## Neu in 1.3.45

- Die Kopfzeile zeigt jetzt die installierte Fassung, einheitlich in allen Plugins.
- **Neu, ab Werk aus – Werte der Thermometer für andere Plugins (`haus/klima/<name>/…`, Hausregel für Haus-Themen):** Mit dem Haken „Werte der Thermometer für andere Plugins bereitstellen“ (Reiter Einstellungen) und je Thermometer dem Haken „für andere Plugins (haus/klima)“ samt Name (vorbelegt aus der Bezeichnung; erlaubt sind a–z, 0–9, `_` und `-`, höchstens 40 Zeichen, ein ungültiger oder doppelter Name wird beanstandet, nicht umgeschrieben) sendet der Dienst `temperatur` (°C, eine Nachkommastelle, ohne Aussage −999), `feuchte` (%, ganzzahlig, −1), bei RuuviTag `druck` (hPa, −1), `zeit` (Unix-Zeit der letzten brauchbaren Messung, −1) und `anbieter` = `ble_scanner_ng`, alle retained, bei Änderung und alle 30 Minuten voll; liegt die letzte Messung über eine Stunde zurück, gehen die Werte ohne Aussage hinaus. Lebenszeichen `haus/klima/zaehler/ble_scanner_ng` je Minute, nie retained. So kommen die Werte der Xiaomi-Thermometer (LYWSDCGQ/01ZM, LYWSD03MMC mit ATC/pvvx und weitere erkannte Formate) im Plugin Raumklima an. Einen Namen, den ein anderes Plugin hält, überschreibt der Scanner nicht; der Reiter Test nennt ihn. Ausgeschaltet, bei geändertem Namen, bei MQTT aus, nach dem Zurückspielen und bei der Deinstallation räumt das Plugin seine eigenen `haus/klima`-Themen ab, mit Nachlesen am Broker. Neue Prüfzeile „Thermometer für andere Plugins (haus/klima/…)“ im Reiter Test (liest am Broker zurück), Themenliste im Reiter MQTT. Gemessen auf dem Arbeitsrechner an nachgebildeten Werbedaten und einer Broker-Attrappe; am Gerät nicht gemessen.

## Neu in 1.3.44

- **Neu – Prüfzeile „Ist die Systemuhr synchron?“ (gemeinsames Uhrmodul):** Der Reiter „Test“ vergleicht die Systemuhr des LoxBerry mit der Kopfzeile Date der Antworten von der Xiaomi-Cloud und meldet nur: Haken bis 30 s Abweichung, gelber Punkt darüber, ohne Messung „nicht feststellbar“. `timedatectl` steht nur als Hinweis dabei. Die letzte Abweichung liegt in `data/plugins/ble_scanner_ng/uhr.json`; dafür liest das Plugin bei den Anfragen beim Holen der Schlüssel (gemeinsames Modul xiaomi_cloud.php 1.0.2) die Kopfzeile Date mit, am Abruf selbst ändert sich nichts. Die Cloud wird nur beim Holen der Schlüssel gefragt; eine Messung älter als 30 Tage gilt deshalb als „nicht feststellbar“. Ob eine falsche Uhr die Anmeldung bricht, ist nicht gemessen. Gemessen auf dem Arbeitsrechner: Selbsttest des Moduls unter PHP 7.4, 8.4 und 8.5 und mit Python, Kreuzprobe PHP/Python, Syntax aller geänderten Dateien; die Messung gegen die echte Cloud und am Gerät ist nicht gemessen.

## Neu in 1.3.43

- **Geändert – gemeinsame Abfrage der Upgrade-Marke:** Beide Takte (Minutentakt, Takt alle fünf Minuten) ruhen während einer Aktualisierung jetzt mit dem gemeinsamen Block statt mit der eigenen Abfrage. Für den Wächter (Takt alle fünf Minuten): eine Marke bis 300 s in der Zukunft galt bisher; jetzt gilt sie nicht. Ist die Marke eine Stunde oder älter, liegt sie in der Zukunft oder enthält sie keine Unixzeit, gilt sie nicht, damit eine abgebrochene Aktualisierung den Takt nicht dauerhaft stilllegt. Alle Plugins dieser Reihe fragen die Marke mit demselben Block ab. Es wirkt schon beim Update auf diese Fassung, denn der Installer legt die Takte der neuen Fassung vor der Lücke an, und das `preupgrade.sh` der neuen Fassung legt die Marke an. Gemessen in einer Nachstellung des Update-Ablaufs auf dem Arbeitsrechner (WSL); am Gerät nicht gemessen.
- **Geändert – Befehlsbrücke 1.0.3:** Während einer Aktualisierung legen Wächter und Start der Befehlsbrücke nichts mehr an. Bis 1.0.2 entstanden in der Lücke `befehle/`, die Optionsdateien und die Sperrdatei, bevor die Marke den Start abwies. Gemessen in einer Nachstellung auf dem Arbeitsrechner (WSL); am Gerät nicht gemessen.
- **Gemeinsames Sprachmodul 1.4.4:** Das Modul bringt einen gemeinsamen Weg mit, die Einstellungen der Sprachausgabe in der Konfiguration zu prüfen: unbekannte Einträge verwerfen, jeden ungültigen Eintrag einzeln nennen und alles mit denselben Sätzen melden. Dieses Plugin ruft diesen Weg nicht auf; an seinem Verhalten ändert sich dadurch nichts. Gemessen auf dem Arbeitsrechner: Abschrift byte-gleich mit der Stammfassung 1.4.4, Abschnitt [ANSAGE] der Sprachdateien um die drei Sätze dieses Wegs ergänzt und gleich der Textdatei 1.4.4 (317 Schlüssel), Syntax unter PHP 7.4 und 8.4; am Gerät nicht gemessen.

## Neu in 1.3.42

- **Verhalten geändert – Einstellungen sichern und zurückspielen mit dem gemeinsamen Sicherungsmodul 1.2.11:** Die beiden Knöpfe im Reiter *Einstellungen* verhalten sich jetzt wie in den übrigen Plugins dieser Reihe.
  - Zwischen dem Feld für die Sicherungsdatei und dem Knopf *Zurückspielen* steht ein Haken „Ja, die geltenden Einstellungen durch die Sicherung ersetzen“, ab Werk aus. Ohne ihn wird die Datei nicht gelesen und nichts geändert, und die Meldung sagt es.
  - Eine Einstellung in der Datei, die diese Fassung nicht kennt, weist die Datei nicht mehr als Ganzes ab. Sie wird verworfen und in der Meldung mit ihrem Namen genannt, nie mit ihrem Wert; die übrigen Einstellungen werden zurückgespielt. Das gilt auch für einen Bind-Key oder IRK-Schlüssel zu einem Tag, den die Datei nicht enthält. Bis 1.3.41 wies ein solcher Eintrag die ganze Datei ab.
  - Ein leerer Wert in der Datei überschreibt keinen gesetzten mehr; der bisherige bleibt und wird genannt.
  - Eine Datei mit einem unzulässigen Wert ändert weiter gar nichts; die Meldung nennt jetzt die Einstellung und den Grund, nicht mehr den Wert.
  - Einträge der geltenden Konfigurationsdatei, die diese Fassung nicht kennt, fallen beim Zurückspielen weg und werden mit Namen genannt. Bis 1.3.41 fielen sie schon beim Lesen still weg.
  - Die neue Sicherungsdatei trägt einen Kopf mit Kennzeichen und Fassung (`_plugin`, `_fassung`). Das Kennzeichen bleibt das bisherige `ble_scanner_ng`; neu ist nur, dass es oben als `_plugin` steht und nicht mehr im Feld `_`. Sicherungen der Fassungen 1.3.20 bis 1.3.41 werden weiter angenommen; die Meldung sagt „ältere Sicherung erkannt“. Die Fassungen bis 1.3.19 lieferten keine Sicherungsdatei.
- **Zweitschrift bei jedem Speichern:** Die Zweitschriften von Konfiguration, `bindkey.json` und `irk.json` neben dem Konfigurationsordner werden jetzt bei jedem Speichern erneuert, nicht nur beim Update. Bisher stellte die Heilung nach einem Verlust den Stand des letzten Updates wieder her.
- **Rechte:** Die Konfigurationsdatei `ble_scanner_ng.cfg` wird mit 0600 statt 0640 geschrieben, wie ihre Zweitschrift. Alle Leser laufen als Benutzer `loxberry`. Eine bestehende Datei bekommt die neuen Rechte bei der Installation.
- **Knopf „Dokumentation“:** `plugin.cfg` nennt jetzt `WEBSITE=` mit diesem Repository.
- Gemessen mit dem Prüfstand auf dem Arbeitsrechner unter PHP 7.4 und 8.4, der über einen Webserver die echten Knöpfe drückt; Sicherungen aller 22 Fassungen 1.3.20 bis 1.3.41 werden angenommen. Am Gerät nicht gemessen.
- **Sicherungsmodul 1.2.11:** Wandelt ein Plugin beim Zurückspielen eine Sicherung aus einer Textdatei um, sagt die Meldung das jetzt mit einem gemeinsamen Satz, und Mängel darin werden in allen Plugins mit denselben Bezeichnungen genannt. Dieses Plugin wandelt keine Textdateien um; an seinem Verhalten ändert sich dadurch nichts. Gemessen mit dem Prüfstand auf dem Arbeitsrechner unter PHP 7.4 und 8.4. Am Gerät nicht gemessen.

## Neu in 1.3.41

- **Verbindung zum Miniserver wie LoxBerry:** Im Reiter *Einstellungen* steht unter dem HTTP-Weg die neue Auswahl *Verbindung zum Miniserver* mit *wie LoxBerry*, *unverschlüsselt* und *verschlüsselt (TLS)* (Schlüssel `tls` in `ble_scanner_ng.cfg`: `auto`, `0`, `1`). Jeder andere Wert wird abgewiesen, im Formular wie beim Zurückspielen einer Sicherung; steht er von Hand in der Datei, sendet das Plugin nichts an den Miniserver und sagt es im Reiter *Test* und einmal je Lauf im Protokoll. *Wie LoxBerry* verbindet verschlüsselt, wenn `general.json` den Miniserver mit `Preferhttps` 1 oder `Transport` `https` führt, und nimmt dann `Porthttps` (fehlt er oder ist er ungültig: 443), sonst `Port` (fehlt er oder ist er ungültig: 80). Das gilt für den HTTP-Weg des Dienstes und für den Knopf *Probewert an Miniserver senden* im Reiter *Test*; beide bauen die Adresse an einer Stelle (`ms_url()` im Dienst, `bl_ms_url()` in der Oberfläche). Bisher sprach das Plugin den Miniserver immer mit `http://<Adresse>:<Port>` an und las `Porthttps` und `Preferhttps` nicht. Das Zertifikat des Miniservers wird nicht beglaubigt, wie beim LoxBerry selbst. Eine Änderung startet den laufenden Dienst neu; das Protokoll nennt beim Start, wohin der HTTP-Weg sendet, und eine Änderung gegenüber dem vorigen Lauf.
- **Bestehende Anlagen:** Die Einstellung gab es bisher nicht. Nach dem Update gilt *wie LoxBerry*, und die Vervollständigung trägt `tls=auto` in die Konfigurationsdatei ein. Führt der LoxBerry den Miniserver mit https, sendet ein eingeschalteter HTTP-Weg ab dieser Fassung verschlüsselt an den https-Port. Wer *unverschlüsselt* ausdrücklich wählt, behält das; führt der LoxBerry den Miniserver aber mit https, zeigen das Formular und die Zeile *Passt die Verbindungsart zum LoxBerry?* im Reiter *Test* das rot mit dem Rat, auf *wie LoxBerry* zu stellen, und das Protokoll nennt den Widerspruch einmal je Lauf. Eine Sicherung aus einer früheren Fassung wird weiter zurückgespielt; dann gilt *wie LoxBerry*. Die Zeile im Reiter *Test* vergleicht außerdem die Einstellung mit dem, womit der laufende Dienst wirklich sendet.
- **Umleitung auf https:** Einer Umleitung wird nicht mehr gefolgt. Bisher folgte der Dienst ihr und trug dabei Benutzer und Kennwort zur Adresse aus der Umleitung mit (auf dem Arbeitsrechner gegen einen eigenen Server gemessen); auch der Probewert folgte ihr. Leitet der Miniserver auf https um, schreibt der Dienst das einmal je Lauf als eigene Zeile ins Protokoll („Der Miniserver verlangt eine verschluesselte Verbindung (Umleitung auf https) …“), der Reiter *Test* zeigt die Zeile *Leitet der Miniserver auf https um?* rot, und der Probewert sagt es unter der Antwort. Anlass: nach dem Update der Miniserver-Firmware auf 17.3 am 11.11.2026 leitete der Miniserver `http://…:80` mit 308 auf eine https-Adresse unter `dyndns.loxonecloud.com` um.
- **Reiter Einstellungen:** Die Zeile *Angesprochen wird:* zeigt jetzt die Adresse mit Schema und Port, an die gesendet wird, und was der LoxBerry sagt; bisher stand dort wörtlich `&rarr;` statt eines Pfeils.
- Die Einstellung betrifft den MQTT-Weg nicht; er läuft über das MQTT-Gateway des LoxBerry.
- Geprüft im Selbsttest des Dienstes (neue Gruppe *Verbindung zum Miniserver*) und in einem Prüfstand auf dem Arbeitsrechner mit einer `general.json` wie am Gerät gemessen, unter PHP 7.4, 8.4 und 8.5, dazu gegen eigene Server auf dem Arbeitsrechner (Umleitung, https mit selbstsigniertem Zertifikat); am Gerät ist die neue Fassung noch nicht gemessen.

## Neu in 1.3.40

- **Konfiguration wird nach einem Update vervollständigt:** Fehlen in der Konfigurationsdatei Einstellungen, die eine neuere Fassung mitbringt, trägt das Plugin sie jetzt einmal mit ihrer Vorgabe in die Datei ein – in `postupgrade.sh` nach dem Zurückspielen und beim Start des Dienstes. Das Installationsprotokoll bzw. das Dienstprotokoll nennt die ergänzten Namen. Bisher ergänzten Dienst und Oberfläche fehlende Einstellungen nur beim Lesen; in die Datei kamen sie erst beim nächsten Speichern im Formular. Gemessen am Gerät nach dem Update auf 1.3.38: es fehlten `espresense`, `espresense_praefix`, `espresense_zuordnung`, `raum_anwesenheit` und `raum_personen`; alle fünf sind ab Werk aus bzw. leer, das Verhalten war also richtig.
- Eingefügt werden nur die fehlenden Zeilen, vor den Tag-Zeilen; alle übrigen Zeilen bleiben byteweise stehen, auch Schlüssel, die das Plugin nicht kennt, ebenso Zeilenenden und Rechte. Eine Datei ohne `[CONFIG]` wird nicht angefasst. Geschrieben wird über `bl_lib.php` (neu: `bin/bl_vervollstaendigen.php`); der Dienst schreibt die Datei weiterhin nicht selbst. Am LoxBerry an einer Kopie der echten Konfiguration gemessen (PHP 7.4.33: fünf Zeilen dazu, keine weg, 640 und Eigentümer unverändert, zweiter Lauf schreibt nichts); der Aufruf beim Dienststart ist am Gerät noch nicht gemessen.

## Neu in 1.3.39

- **Reiter „Einbindung in Loxone“, Seite „BLE-Scanner NG Tags“:** Bild und Tabelle zeigen jetzt auch die vier Eingänge für „Personen und Räume melden“ (Nr. 24 bis 27: `blescanner_person_Person1_raum`, `blescanner_person_Person1_raum_seit`, `blescanner_summary_raum_wohnzimmer_anzahl`, `blescanner_summary_raum_wohnzimmer_namen`), dazu ein Hinweis, dass der Schalter ab Werk aus ist. Die Themen gibt es seit 1.3.36; bisher fehlten sie auf dieser Seite. Bild und Bausteine stimmen jetzt mit der Seite im Musterprojekt überein. Am Verhalten des Plugins ändert sich nichts.

## Neu in 1.3.38

- **Neuinstallation spielt keine Zweitschrift mehr ein:** `postinstall.sh` spielt die Zweitschriften von Konfiguration, `irk.json` und `bindkey.json` nur noch bei einem Update zurück, also wenn die Marke `<Ordner>.upgrade_laeuft` liegt. Bisher geschah das auch bei einer Neuinstallation, sobald eine Zweitschrift noch dalag, die `preinstall.sh` nicht beiseitelegen konnte – obwohl `preinstall.sh` meldet, dass sie nicht eingespielt wird. Liegt bei einer Neuinstallation noch eine Zweitschrift, sagt das Installationsprotokoll es jetzt in einer Warnung.
- **Neuinstallation ohne alten Sollmerker:** `preinstall.sh` entfernt bei einer Neuinstallation auch den Merker `<Ordner>.soll_laufen` einer früheren Installation. Stand darin „angehalten“ und misslang der erste Start, blieb der Dienst bisher dauerhaft aus, weil Wächter und Systemstart diesen Merker beachten.
- **Raum einer Person mit mehreren Tags:** Hat eine Person mehrere anwesende Tags in verschiedenen Räumen, gilt jetzt der Raum des Tags, der zuletzt den Raum gewechselt hat. Haben die Tags ihren Raum gleich lange, bleibt der bisherige Raum der Person; erst danach entscheidet, welcher Tag zuletzt gesehen wurde. Bisher entschied allein die letzte Sichtung, und bei einem ruhenden Schlüssel im Flur und einer Uhr im Wohnzimmer sprang `person/<Person>/raum` mit fast jedem Paket (im Selbsttest nachgestellt: 15 bis 17 Wechsel in 40 Durchläufen, jetzt keiner; ein echter Umzug ergibt genau einen Wechsel). Gemessen ist das im Selbsttest, nicht mit echten Empfängern.
- **WLAN-Kopplung beim Neueinlesen der Konfiguration:** Verliert eine Person ihren letzten Tag, steht sie aber bei eingeschalteter WLAN-Kopplung noch in der Zuordnung, löscht der Dienst nur noch ihre Themen aus BLE (`present`, `last_seen_ts`, `raum`, `raum_seit`). `anwesend_gesamt` und `quelle` bleiben stehen, denn sie kommen weiter aus dem WLAN-Scanner. Bisher wurde der ganze Zweig `person/<Person>` gelöscht. Das Aufräumen nach einer Neuanmeldung am Broker machte es schon richtig.
- **Sprachansagen nach einer Beanstandung:** Über dem Formular steht jetzt der Hinweis, dass die eingetippten Werte wieder im Formular stehen. Kein Sprechtoken aus der Liste der gemeinsamen Sprachausgabe reist mehr in die Zwischendatei `ansage_eingaben.json`, auch ein mitgeschicktes HomePod-Token nicht. Die Zwischendatei trägt einen Zeitpunkt und gilt nur 120 Sekunden; sie wird mit 0600 angelegt, bevor ihr Inhalt geschrieben wird.
- **Reiter Test, Zeile zu den Haus-Themen:** Die Zeile prüft jetzt dieselben Namen, die der Dienst sendet – auch die Personen, die nur aus der WLAN-Zuordnung kommen, und gleichnamige Personen mit Zusatz `_2`, `_3`. Bisher fehlten beide in der Prüfung, und die Zeile blieb grün, obwohl im Abbild ein Name fehlte.
- **Sicherung und Schlüssel:** Ein Bind-Key- oder IRK-Eintrag in einer Sicherung, der nicht passt (falsche Form oder kein Tag dazu in derselben Datei), ist jetzt eine Beanstandung; die ganze Datei wird abgelehnt, und es wird nichts geändert. Bisher wurde ein solcher Eintrag erst nach dem Schreiben der Konfiguration mit einem Hinweis übergangen. Ist beim Sichern `bindkey.json` oder `irk.json` vorhanden, aber kein lesbares JSON, wird das Sichern mit einer Meldung abgewiesen; bisher stand dafür still eine leere Tabelle in der Sicherung. Eine wirklich leere Tabelle wird weiter als `{}` gesichert. Steht in einer eigenen Sicherung ein Schlüssel ohne Tag, nennt der Kopf der Datei das wie jeden anderen Wert, der das Zurückspielen nicht bestehen würde.
- **Ansage-Brücke des Dienstes:** `bin/bl_ansage.php` nimmt eine LoxBerry-Wurzel nur noch an, wenn `config/plugins`, `data/plugins` und `config/system/general.json` vorhanden sind; sonst antwortet es mit `KENNUNG=WURZEL` und Rückgabewert 1.
- **Hilfe:** Der Abschnitt über die Werbedaten sagt jetzt richtig, dass verschlüsselte MiBeacon-Pakete der Fassung 4/5 mit Bind-Key gelesen werden und nur die alte verschlüsselte Form (Fassung 2/3) nicht; die offene Qingping-Form ist genannt. Neu sind die Abschnitte „Bind-Key und Xiaomi-Cloud“, „ESPresense und weitere Raum-Empfänger“ und „Personen und Räume“.
- **Zeitpunkte nach einem Neustart:** Beim Start liest der Dienst seine eigenen zurückbehaltenen Werte `<Tag>/present_since`, `<Tag>/raum_seit` und `person/<Person>/raum_seit` samt Anwesenheit und Raum einmal vom Broker – über denselben Weg, mit dem er auch Altwerte abräumt. Ist die Anwesenheit bzw. der Raum nach dem Start derselbe wie vorher, bleibt der alte Zeitpunkt stehen; hat er sich geändert, gilt der neue. Ein Wert, der keine ganze Zahl ist, in der Zukunft liegt oder vor 2020, wird nicht übernommen; dann gilt wie bisher die Startzeit. Bisher sprangen alle drei Zeitpunkte nach jedem Neustart auf die Startzeit, auch wenn sich nichts geändert hatte. Gemessen im Selbsttest und gegen einen Probe-Broker auf dem Arbeitsrechner, nicht am Gerät.
- **Sicherung mit anders geschriebener Kennung:** Das Zurückspielen nimmt eine Kennung jetzt genau so an wie die Tag-Tabelle beim Speichern – beide rufen dieselbe Funktion. Bisher wies das Zurückspielen eine Kennung ab, die das Formular annimmt und vereinheitlicht, etwa `irk:handy`, eine klein geschriebene MAC oder `ib:` in Kleinbuchstaben („Feld kennung“). Eine Sicherung, die das Plugin selbst geschrieben hat, war davon nicht betroffen; ihr Rundlauf ist für MAC, iBeacon und IRK im Prüfstand gemessen. Ein IRK-Tag ohne Alias wird weiter abgelehnt, wie im Formular.
- **Raum-Empfänger halten den Anhänger anwesend (ab Werk aus):** Mit dem neuen Haken im Reiter *Einstellungen* unter „Mehrere Scanner“ zählt eine frische Meldung eines Raum-Empfängers (ESPresense-Knoten oder weiterer LoxBerry) als Sichtung, wenn dieser LoxBerry den Tag nicht hört. Das gilt nur für einen ausdrücklich zugeordneten Tag (Paar in der ESPresense-Zuordnung oder Kennung gleich dem Alias), nur innerhalb von „Abwesend nach“ und nur ab der Mindest-Signalstärke. `person/<Person>/quelle` sagt dann `empfaenger` (mit WLAN `empfaenger+wlan`); die bisherigen Werte behalten ihre Bedeutung. Der Haken wirkt nur mit eingeschalteter Raumzuordnung und reist in der Sicherung mit. `scanner/<dieser Scanner>/<Tag>/present` zeigt weiter nur, was dieser LoxBerry selbst hört: kommt die Anwesenheit allein vom Empfänger, steht dort 0 (ohne Aussage -1); nur `<Tag>/present` und die Personen-Themen gehen auf 1. Ausgeschaltet sendet der Dienst Wort für Wort dasselbe wie bisher. Gemessen nur im Selbsttest.
- **Hilfe zu `<Tag>/raum` und `person/<Person>/raum`:** Der Abschnitt „Personen und Räume“ sagt jetzt, dass `<Tag>/raum` nach dem Verschwinden eines Anhängers noch den letzten Raum zeigt, bis die letzte Meldung älter ist als 30 Sekunden bzw. als „Abwesend nach“, wenn das länger ist. Für „Person ist da und in Raum X“ gilt `person/<Person>/raum`; es zeigt `-`, sobald die Person nicht da ist.
- **Namenstabelle, `person/<Person>/quelle`:** Die Beschreibung im Reiter *Einbindung in Loxone* sagte, das Thema komme nur mit eingeschalteter WLAN-Kopplung. Es kommt seit 1.3.28 immer, ohne Kopplung als `ble`; so steht es jetzt dort, in beiden Sprachen.
- **Gemeinsames Sprachmodul 1.4.3:** Als LoxBerry-Wurzel aus `LBHOMEDIR` gilt für die Sprachausgabe nur noch ein Ordner mit `config/plugins`, `data/plugins` und `config/system/general.json`; bis 1.4.2 genügte `config/system`, und ein Prüfstand oder Rest mit diesem Ordner wurde wie ein LoxBerry gelesen. Auf einem LoxBerry ändert sich nichts.

## Neu in 1.3.37

- Miniserver-Passwort mit Sonderzeichen: Dienst und Oberfläche melden sich beim HTTP-Weg jetzt mit dem Klartext aus `Admin_raw`/`Pass_raw` der LoxBerry-Einstellungen an. Bisher nahmen sie die für Adressen kodierte Form (aus `!` wurde `%21`), und der Miniserver antwortete mit HTTP 401. Fehlen die Klartextfelder, wird die kodierte Form zurückgewandelt.

## Neu in 1.3.36

**Anwesenheitserkennung je Raum.** Bis 1.3.35 sagte das Plugin, ob jemand zu Hause ist. Ab dieser Fassung kann es auch sagen, *in welchem Raum* eine Person ist. Dafür hört in jedem Raum eine kleine ESP32-Platine mit der freien Firmware ESPresense mit, und der Raum mit dem stärksten Signal gewinnt. Je Person kommt dann `person/<Person>/raum`, je Raum die Zahl und die Namen der anwesenden Personen. Dafür sind drei Schalter nötig, alle ab Werk aus: Raumzuordnung, ESPresense-Empfänger und „Personen und Räume melden“. Wer nichts einschaltet, merkt keinen Unterschied; die Anwesenheit „zu Hause / weg“ (`present`) arbeitet wie bisher. Gemessen ist der neue Weg bisher nur im Selbsttest, nicht mit echten Empfängern im Haus.

- **ESPresense-Empfänger in der Raumzuordnung (ab Werk aus):** Kleine ESP32-Platinen mit der freien Firmware [ESPresense](https://espresense.com/) können in jedem Raum mithören. Mit dem neuen Haken im Reiter *Einstellungen* unter „Mehrere Scanner“ nimmt die Raumzuordnung ihre Meldungen `espresense/devices/<Kennung>/<Raum>` dazu. Der Raum des Empfängers mit dem stärksten Signal wird dann als `<Tag>/raum` gesendet, mit derselben Hysterese wie bei mehreren LoxBerrys. Das wirkt nur bei eingeschalteter Raumzuordnung und eingeschaltetem MQTT, und die Empfänger müssen am selben Broker hängen.
- **Zuordnung:** Welche ESPresense-Kennung zu welchem Tag gehört, steht im Feld „Zuordnung ESPresense-Kennung = Tag-Alias“. Heißt die Kennung in ESPresense schon wie der Alias, braucht es keinen Eintrag. Gehörte Kennungen ohne Zuordnung nennt der Reiter *Test*; aus ihnen füllt man die Zuordnung.
- **Anwesenheit:** `present` bleibt die Aussage dieses LoxBerry. Ein Empfänger nennt nur den Raum.
- **Zuordnungen als Tabelle:** „Zuordnung WLAN-Name = Person“ und die neue ESPresense-Zuordnung stehen jetzt in einer Tabelle mit einer Zeile je Paar statt in einem einzeiligen Feld mit Kommas. Gespeichert wird unverändert dieselbe Liste; bestehende Zuordnungen bleiben, wie sie sind. Eine fehlerhafte Zeile wird einzeln gemeldet und behält ihren bisherigen Eintrag, die übrigen werden gespeichert. Wer beide Felder einer Zeile leert, löscht das Paar.
- **Neuinstallation:** Auch die Zweitschriften der IRK-Schlüssel und der Bind-Keys einer früheren Installation werden jetzt beiseitegelegt und nicht ungefragt wieder eingespielt; die Deinstallation räumt deren `.alt`- und `.neu`-Reste mit ab.
- **Zweitschriften:** `irk.json` und `bindkey.json` werden nur noch gesichert und zurückgespielt, wenn sie wirklich gültiges JSON sind – eine abgeschnittene Datei gilt nicht mehr.
- **Einstellungen nach einer Beanstandung:** Eingetippte Werte und Haken bei Messwert-Frist, Xiaomi-Region, BTHome, IRK-Auflösung, Anwesenheit für andere Plugins und der Befehlsbrücke bleiben stehen, und die Felder für IRK und Bind-Key verschwinden nicht mehr aus der Tag-Tabelle.
- **ESPresense ohne Raumzuordnung:** Der Haken wird gespeichert; der Hinweis darauf sperrt das Speichern nicht mehr.
- **Reiter Test:** Ein Klick auf den Reiter startet die Selbstprüfung, statt nur auf „Jetzt prüfen“ zu verweisen.
- **Kleinere Berichtigungen:** Die mitgelieferte Konfiguration trägt alle Vorgaben; die Fassung wird bei Bedarf auch aus der Plugin-Datenbank gelesen; der Dienststart über die Oberfläche erbt keine Eingabe und keine weiteren Deskriptoren des Webservers.
- **Personen und Räume (ab Werk aus):** Mit dem neuen Haken „Personen und Räume melden“ und eingeschalteter Raumzuordnung kommen je Person mit Tag `person/<Person>/raum` (der Raum ihres zuletzt gesehenen anwesenden Tags, `-` wenn sie nicht da ist) und `person/<Person>/raum_seit`, dazu je Raum `summary/raum/<Raum>/anzahl` (zurückbehalten) und `summary/raum/<Raum>/namen` (flüchtig, leer wenn niemand da ist). Ein Raum erscheint, sobald einmal jemand darin war, und meldet danach 0 bis zum nächsten Dienststart. Beim Ausschalten räumt der Dienst die Themen aus dem Broker. Die Raumzeilen im Reiter *Einbindung in Loxone* erscheinen, sobald der Dienst den Raum einmal gemeldet hat.
- **Xiaomi-Cloud, Captcha beim Codeversand:** Verlangt Xiaomi für den Versand des Zweitfaktor-Codes ein Captcha, steht das Bild jetzt im Reiter; die Zeichen gehen mit demselben Weg (Mail oder SMS) erneut hinaus. Eine Sperre wegen zu vieler Versuche wird als solche gemeldet, mit dem Code aus der Antwort.
- **Xiaomi-Cloud, mehrere Geräte auf einmal:** In der Geräteliste lassen sich mehrere Thermometer anhaken und mit „Angehakte übernehmen“ in einem Griff übernehmen – bisher brauchte jedes weitere Gerät eine neue Anmeldung. Jedes Gerät bekommt seine eigene Meldung; ein Gerät ohne MAC oder ohne brauchbaren Schlüssel wird gemeldet und übersprungen.

## Neu in 1.3.35

- Sprachdateien: Die Texte stehen jetzt in der Reihenfolge, in der der Spracherzeuger sie schreibt. Schlüssel und Texte sind unverändert; an der Oberfläche ändert sich nichts.

## Neu in 1.3.34

- Gemeinsames Sprachmodul 1.4.2: Wird eine Ansage bewusst nicht gesprochen (gerade eben schon gesagt, gesperrt oder Ruhezeit), steht das im Protokoll jetzt so – und nicht mehr als Fehler.

## Neu in 1.3.33

- **Update:** Scheitert die Sicherung oder die Marke, bricht das Update ab und die bisherige Fassung bleibt.
- **Sprechtoken:** Ein von Hand eingetragenes Alexa- oder Google-Token wird nicht mehr vom Token des Nachbar-Plugins überschrieben.
- **Anwesenheit:** Ein blinder oder stummer Bluetooth-Adapter meldet nicht mehr „alle abwesend“: `present`, `person/<P>/present` und `summary/present` stehen dann auf -1 (keine Aussage). In sehr stillen Umgebungen, in denen über die Frist gar kein Gerät zu hören ist, gilt das ebenfalls.
- **Dienststart:** Nach einem Neustart oder Update bleibt der letzte Stand stehen, bis die Frist des Tags gelaufen ist; ein gehörter Tag meldet sich sofort. Kein kurzes „alle abwesend“ mehr.
- **iBeacon- und IRK-Tags:** Sie fallen nicht mehr nach zehn Minuten heraus, Tag-Frist und `last_seen` stimmen.
- **Reiter Test:** Die Zeile „Vorgaben“ ist im Normalzustand nicht mehr rot.
- **Formular:** Ein beanstandeter Tafel- oder HomePod-Name bleibt zur Korrektur im Feld stehen.

## Neu in 1.3.32

- Vor einem Download wird jeder offene Ausgabepuffer geleert: PHP-Warnungen oder Reste landen nicht mehr in der heruntergeladenen Datei.

## Neu in 1.3.31

**Ab dieser Fassung sind die Sprachansagen ab Werk an, auch nach einem Update, wenn Sie die Ausgabeart nie gespeichert haben.** Eine gespeicherte Einstellung bleibt, wie sie ist, auch „aus“. **Ausschalten:** Reiter *Einstellungen*, Abschnitt *Sprachansagen*, Ausgabeart **„aus“** wählen und speichern; das bleibt auch nach jedem weiteren Update aus.

* **Was angesagt wird:** nur der Ausfall des Scanners (Bluetooth-Adapter oder BlueZ nicht nutzbar), und wieder da (nur nach einer angesagten Störung); nachts schweigt das. Ankunft und Anwesenheit werden nicht angesagt.
* **Wohin:** ab Werk zugleich Loxone Music Server (braucht seine Adresse), Google-Lautsprecher über Chromecast4lox (braucht dort ein Standardgerät oder hier den Namen) und Amazon Echo über Alexa-NG. Ein Ziel, das nicht bereitsteht, wird ohne Fehler übergangen; der Abschnitt *Sprachansagen* sagt, was ihm fehlt. Das Sprechtoken der beiden Plugins müssen Sie nicht abschreiben: Es wird übernommen, in der Konfiguration gespeichert und nachgezogen; ein von Hand eingetragenes bleibt.
* **Wann nicht:** Nachtruhe 22 bis 7 Uhr (einstellbar, wird nicht nachgeholt; Dringendes spricht trotzdem), dieselbe Ansage höchstens einmal in 30 Minuten (einstellbar) und solange Loxone das retained MQTT-Thema `haus/ansage/ruhe` auf 1 setzt (das gilt auch für Dringendes). Die Testansage spricht immer. Ausgabeart, Ziele und Regeln reisen in der Sicherung mit, das Sprechtoken nie.
* **Der Dienst wartet nicht auf Lautsprecher:** Gesprochen wird in einem eigenen Vorgang.


## Neu in 1.3.30

Pflegefassung der Nachtwelle (29.10.2026), ohne neue Funktion und ohne Änderung am Verhalten:

* **Befehlsbrücke 1.0.2** (gemeinsame Stammfassung). Die Vorlage „MQTT-Befehle“ (`VQ_BLE-Scanner-NG_MQTT.xml`) baut das Plugin selbst; sie hatte schon
  Windows-Zeilenenden (CRLF). Ein Neuimport ist nicht nötig.
* **Reiter Test, neue Zeile „Gateway V2: sind alle Datenpunkte der Hakenliste angehakt?“** Unter MQTT-Gateway V2
  liest das Plugin `config/system/subscriptions.json` und nennt jeden Datenpunkt des Musterprojekts (Reiter Einbindung, Spalte „Musterprojekt“; Textthemen ausgenommen),
  der dort nicht angehakt ist, und jeden, bei dem „Noncached“ nicht stimmt (`server/ok` braucht es, die übrigen nicht).
  Unter Gateway V1 und bei ausgeschalteter MQTT-Veröffentlichung heißt die Zeile „trifft nicht zu“.
* **Xiaomi-Cloud 1.0.1** (gemeinsames Modul, wie Saugroboter und Xiaomi Licht). Der Abruf der Bind-Keys bleibt,
  wie er war: ein Gerät je Übernahme. Neu im Modul sind die Mehrfachauswahl und ein Captcha beim Code-Versand –
  dieses Plugin bietet beides nicht an; lehnt Xiaomi den Versand ab, meldet der Kasten das wie bisher.

## Neu in 1.3.29

**Xiaomi-Thermometer, auch verschlüsselt.** Der Dienst liest jetzt neben dem offenen MiBeacon (runder Mi-Fühler
LYWSDCGQ/01ZM = `cleargrass.sensor_ht.dk1`, Fassung 2) auch **verschlüsselte MiBeacon-Pakete der Fassung 4/5**
(LYWSD03MMC, MJWSD05MMC, LYWSD02MMC, XMWSDJ04MMC u. a.): AES-CCM mit dem **Bind-Key** des Geräts, der MIC wird
geprüft – ein falscher Schlüssel ergibt keinen Wert, sondern die Lage „Bind-Key passt nicht“. Dazu die
**Qingping-Form** (ServiceData `0xFDCD`, offen). Verschlüsselte Pakete der alten Form (Fassung 2/3) werden bewusst
nicht entschlüsselt (kein prüfbarer MIC).

- **Bind-Key je MAC-Zeile** (Reiter *Einstellungen*, „Mehr Einstellungen“): Passwortfeld, nie vorbefüllt, 32 Hex
  (24 Hex der alten Form werden mit Hinweis gespeichert), Haken „Schlüssel löschen“. Ablage in `bindkey.json`
  (0600, Zweitschrift beim Update wie `irk.json`); angezeigt wird nur „hinterlegt“/„fehlt“ – nie Ziffern.
- **Bind-Key aus der Xiaomi-Cloud holen**: Anmeldung mit Konto und Kennwort (nie gespeichert, nie protokolliert),
  Captcha-Bild und Zweitfaktor per Mail/SMS im Plugin, Liste nur der Bluetooth-Geräte (Name, Modell, MAC, Region –
  ohne Schlüssel), „Übernehmen“ setzt den Schlüssel am Tag mit dieser MAC oder legt einen neuen Tag an. Gebaut auf
  dem neuen gemeinsamen Stammmodul `xiaomi_cloud.php` 1.0.0 (herausgelöst aus dem Saugroboter-Abruf).
- **Neue Themen je Thermometer über das MQTT-Gateway V2**: `<Tag>/sensor/lage` (0 frisch, 1 noch kein Messwert seit
  dem Start, 2 verschlüsselt ohne Schlüssel, 3 Schlüssel passt nicht, 4 veraltet, 5 alte Form; zurückbehalten) und
  `<Tag>/sensor/alter` (Sekunden seit dem letzten gültigen Messwert, −1 nie). Namenstabelle und V2-Hakenliste führen
  beide; das Musterprojekt hat 24 statt 22 Haken.
- **−1-Regel für Messwerte**: nach der neuen Frist `messwert_frist` (Werk 1800 s, 300–21600) geht die Temperatur als
  **−999** (−1 °C ist ein echter Wert) und die Feuchte als −1 hinaus; die Batterie wird nach 24 h ohne Batteriesatz −1.
  Bis 1.3.28 blieb der letzte Wert eines verstummten Fühlers in Loxone stehen.
- **Sicherung mit Schlüsseln**: Abschnitte `bindkeys` und `irk` (die IRK fehlten bisher), Kopf-Hinweis „wie ein
  Passwort behandeln“. Eine Sicherung aus 1.3.28 lässt die hinterlegten Schlüssel stehen. Rückweg: 1.3.28 weist eine
  1.3.29-Sicherung wegen der neuen Abschnitte ab.
- **IRK-Anzeige ohne Ziffern** (bisher die letzten vier Hex).
- **Reiter Test**: Prüfzeilen „AES-CCM (MiBeacon)“ (NIST SP 800-38C Anhang C, Beispiel 1 und 2, über den Weg des
  Dienstes), „Bind-Keys“ (Schlüssel ohne Tag, Rechte) und je Thermometer Lage, Alter, Format und Schlüssel.
- Befehlsbrücke 1.0.1 (gemeinsame Stammfassung). `MI_TYPEN` berichtigt: 0x0387 ist der MHO-C401, der MHO-C303 0x06D3.
- `python3-cryptography` bleibt optional: ohne das Paket rechnet AES in reinem Python (eine Entschlüsselung unter 1 ms).
- Am Gerät mit einem verschlüsselnden Fühler noch **nicht** gemessen (Nonce-Aufbau nach ble_monitor, gegen eine
  zweite Umsetzung geprüft); der Cloud-Abruf nur gegen eine Attrappe.

## Neu in 1.3.28

Das Plugin sendet seine Werte wie bisher selbst über MQTT; das Musterprojekt und der Reiter *Einbindung in Loxone*
nehmen sie jetzt über das MQTT-Gateway in **einfache Virtuelle Eingänge** (Namenstabelle mit Kopierknopf,
V2-Hakenliste). Die Vorlage mit Virtuellen HTTP-Eingängen an `http://localhost` ist entfallen.

- **Lebenszeichen** `status/zaehler`: zählt höchstens alle 30 s eins weiter (0–999), nie retained; mit
  zweitem Themenzweig je Scanner zusätzlich `scanner/<name>/status/zaehler`. `server/ts` bleibt für den Bestand.
- **Befehle aus Loxone** über die gemeinsame Befehlsbrücke: `<präfix>/befehl/testmodus <Zweig>`,
  `…/kalibrierung <Zweig>` und `…/batterie 1` (eingreifend, zweiter Haken, höchstens einmal je Stunde). Beide
  Haken ab Werk aus; Quittung unter `<präfix>/befehl/<Name>/quittung`. Neues Paket `mosquitto-clients`, Wächter
  in `cron.01min`. Das Ergebnis einer Kalibrierung kommt einmal als `<Tag>/kalibrierung`.
- **`person/<P>/anwesend_gesamt` kommt immer** – ohne WLAN-Kopplung als BLE-Anwesenheit (Quelle `ble`);
  „keine Aussage“ ist jetzt `-1` statt `-`. `battery` sendet `-1` für Tags mit „Batterie lesen“ ohne Wert.
- **Wechselnde Adressen (IRK)**, ab Werk aus: Tag `IRK:<Name>`, Schlüssel in `irk.json` (0600).
- **BTHome v2** (Shelly BLU u. a., unverschlüsselt), bei Neuinstallation an: Messwerte und Taster
  (`<Tag>/button`, je Druck einmal).
- **Anwesenheit für andere Plugins** über `haus/anwesenheit/<person>`, `haus/anwesenheit/jemand`,
  `haus/anwesenheit/zaehler` und `haus/tag/<name>/da` (Hausregel Haus-Themen), ab Werk aus.
- **Testmodus live** im Reiter *Test*.
- Berichtigt: ein Signal kostet kein D-Bus-GetAll mehr (B9), der Takt folgt einem neuen Intervall (B10), die
  Ankunfts-Entprellung zählt Pakete statt Runden (B11 – ein einzelnes Paket schaltet nicht mehr an), Raumdaten
  unter Sperre (B12), der Batterielauf sperrt abwesende Tags nicht mehr bis zum Neustart und „Batterie sofort“
  wirkt auch vor der Sollzeit (B13/E1/F4), MiBeacon mit Capability-Byte (B14), vollständige Formattabelle (B15),
  Altoptionen `min`/`raum` werden mit Hinweis verworfen (B19), ein Suchlauf verliert keine Tag-Zeile mehr und
  Trennzeichen werden beanstandet statt still entfernt (B24/E2), Fassung aus `pluginversion()`/`plugin.cfg` (B21),
  Kachel „aktive Tags“ (B26), Themenanzeige vollständig (B25), Sprachvergleich über alle Abschnitte (B22),
  Hakenskripte mit gemeinsamer `bin/bl_haken.sh` und einheitlicher Wurzelprüfung (V9, B7), Rechte 0640 nach dem
  Zurückspielen (B8), D-Bus-Richtlinie richtig gelesen (B5), Helfer und Wurzel in `postroot.sh` (B2), Helfer
  bleibt für eine Zweitinstallation (B23), Texte zu „Dienst anhalten“, MiBeacon und Testmodus (B20, B28, E3).

## Neu in 1.3.27

Pflege ohne neues Verhalten: Oberfläche, Loxone-Vorlage, Dienst und MQTT arbeiten wie in 1.3.26.

* **Kein Neuimport nötig** – die Vorlage ist bytegleich mit 1.3.26, im eigenen Loxone-Projekt ändert sich
  nichts.
* Berichtigt: ein Kommentar in `bin/bl_beacon.py` (über `SENSORTHEMEN`) versprach noch, bei fehlendem
  Sprachschlüssel springe die Beschreibung aus der Liste ein. Das traf nicht zu (der Rückfall wurde nie
  aufgerufen und ist seit 1.3.25 entfernt). Der Kommentar sagt jetzt, was wirklich geschieht (englischer
  Text, sonst der Schlüssel), und kennzeichnet die Beschreibung als Lesehilfe. Die Liste selbst und ihre Form
  sind unverändert.
* Gerendert unter PHP 7.4, 8.4 und 8.5 (Seiten unverändert), nicht am Gerät angesehen.

## Neu in 1.3.26

Pflege ohne neues Verhalten: Oberfläche, Loxone-Vorlage, Dienst und MQTT sind unverändert.

* **Kein Neuimport nötig** – die Vorlage ist bytegleich mit 1.3.25, im eigenen Loxone-Projekt ändert sich
  nichts.
* Aufgeräumt: der Messwert-Katalog (aus `SENSORTHEMEN` in `bin/bl_beacon.py`) trägt die Beschreibung nicht
  mehr mit. Sie war nur für die mit 1.3.25 entfernte Funktion `bl_sensor_text()` gedacht; die Beschriftung
  eines Messwerts kommt aus der Sprachdatei. Grenzen und Einheiten liest das Plugin weiter aus derselben
  Liste, die Prüfzeile im Reiter Test vergleicht sie wie bisher mit dem eingebauten Rückfall.
* Gerendert unter PHP 7.4, 8.4 und 8.5 (Seiten unverändert), nicht am Gerät angesehen.

## Neu in 1.3.25

Textnachzug zur Seite „BLE-Scanner NG Tags“ aus dem LoxBerry-Plugins Musterprojekt: ein Texteingang, den ein
Statustext bisher nur nannte, ist jetzt angeschlossen.

* **Status „Person 1 mit WLAN (BLE)“ (Nr. 13):** zeigt, worüber die Person erkannt wurde. Die Zeile V1 heißt
  „zu Hause (erkannt über `<v2>`)“, an V2 liegt Nr. 12, der Virtuelle Texteingang
  `blescanner_person_Person1_quelle` (ble, wlan oder ble+wlan). Bisher stand dort nur der Hinweis, die Quelle
  stehe in diesem Texteingang.
* **Kein Neuimport nötig** – Vorlage und Dienst sind unverändert. Wer die Seite schon gebaut hat, legt im
  eigenen Projekt `blescanner_person_Person1_quelle` an V2 des Status und passt den Text der Zeile V1 an.
* Bild der Seite „BLE-Scanner NG Tags“ neu aus dem Musterprojekt.
* Aufgeräumt: die nie aufgerufene Funktion `bl_sensor_text()` ist entfernt; NOTICE nennt die Änderungen bis
  1.3.25.
* Gerendert unter PHP 7.4, 8.4 und 8.5, nicht am Gerät angesehen.

## Neu in 1.3.24

Einbindung in Loxone in Vollausstattung: drei Seiten aus dem LoxBerry-Plugins Musterprojekt mit drei Bildern
und je einer Schritt-für-Schritt-Anleitung („So übernehmen Sie diese Seite“). Sie ersetzen im Reiter
*Einbindung in Loxone*, Schritt 7, die Baustein-Liste mit 19 Zeilen und die Messwert-Tabelle.

* **Seite „BLE-Scanner NG“** (27 Zeilen): läuft der Scanner, wer ist zu Hause? Störung aus dem Letzten Willen
  `server/online`, „hört kein Bluetooth“ (`server/ok`) und dem Lebenszeichen `server/ts`
  (Analogwertvalidierung, Tmc 120 s) mit 600 s Bestätigung und Meldung; Anwesenheit je Person aus
  `person/<P>/present`, nur gültig mit `server/online`, 2 Minuten entprellt; die fertigen Schaltsignale
  „Jemand zu Hause (BLE)“ und „Niemand zu Hause (BLE)“ (bei Störung 0 – eine tote Erkennung schaltet keine
  Abwesenheitslogik), Kommen/Gehen-Impulse, zwei Status, Meldung „alle gegangen“.
* **Seite „BLE-Scanner NG Tags“** (15 Zeilen): ein Schlüsselanhänger im Detail – Signalstufe, Signalstärke,
  Entfernung, Batterie mit Meldung –, die Anwesenheit zusammen mit dem WiFi-Scanner NG und drei
  Texteingänge.
* **Seite „BLE-Scanner NG Messwerte“** (13 Zeilen): Xiaomi-Thermometer mit Temperatur und Feuchte
  (Statistik), Batterie, Status und den Meldungen „Batterie schwach“ und „verstummt“.
* Die Namen der Gateway-Eingänge rechnet die Tabelle aus den Einstellungen (Präfix, Person und Alias der
  Tags, Tmc aus dem Intervall); ohne Tags stehen die Beispielnamen des Musterprojekts da. Spaltenkopf
  „Name“ statt „Name (Vorschlag)“.
* **Berichtigt – wer nach der bisherigen Liste gebaut hat, bitte ansehen:** „Abwesenheit gilt“ war ein UND
  hinter einer Flankenerkennung und damit nur ein Impuls von einer Sekunde, kein Zustand; die Formeln „Wie
  lange schon weg“ und „Alter des Lebenszeichens“ hatten keinen Eingang für die Uhrzeit und erkannten einen
  hängenden Dienst deshalb nicht. Die Seiten lösen beides mit „Niemand zu Hause (BLE)“ und der
  Analogwertvalidierung.
* **Loxone-Vorlage** (Knopf „Vorlage für Loxone Config erzeugen“): neu je Person `person_<P>_present` und
  `person_<P>_last_seen_ts`, mit eingeschalteter WLAN-Kopplung `person_<P>_anwesend_gesamt`; ganze Zahlen
  tragen `<v.0>` statt `<v.1>` (Entfernung, Temperatur, Feuchte und Luftdruck bleiben `<v.1>`). Die Titel
  aller übrigen Befehle bleiben gleich, bestehende Importe gelten weiter. **Neuimport:** wer die
  Personen-Eingänge nutzen will, legt sie von Hand an (Name genau wie der Gateway-Name, z. B.
  `blescanner_person_Person1_present`) – ein zweiter Import der Vorlage ergibt doppelte Eingänge; ein
  frisches Projekt importiert die neue Vorlage. Der Dienst sendet unverändert.
* Hilfe zu Einbindung und Ausfallerkennung angepasst. Gerendert unter PHP 7.4, 8.4 und 8.5, die Vorlage
  gegen eine Attrappe erzeugt; nicht am Gerät angesehen.

## Neu in 1.3.23

Baustein-Liste in der Schreibweise des Leitungswerkzeugs.

* **Baustein-Liste (Reiter Einbindung in Loxone, Schritt 7):** Der negierte Eingang an „Abwesenheit
  gilt“ heißt jetzt `I2 = #18 (negiert)` statt „I2 = #18 invertiert“; bei den vier Eingängen des
  Dienstes steht „kommt über das Gateway“ in Klammern hinter dem Strich. Gleiche Bausteine, gleiche
  Verbindungen.
* Gerendert unter PHP 7.4, 8.4 und 8.5, nicht am Gerät angesehen.

## Neu in 1.3.22

Kopf wie alle Hausplugins: Statusübersicht über den Reitern, Zusammenfassung oben im ersten Reiter.

* **Zusammenfassung** des Plugins in einem grünen Kasten oben im Reiter Einstellungen.
* Die Statuskacheln über den Reitern (Dienst, anwesend, aktive Tags, Sekunden seit dem letzten
  Empfang und seit dem letzten Abbild) bleiben, wie sie sind.
* Nur Oberfläche; gerendert unter PHP 7.4, 8.4 und 8.5, nicht am Gerät angesehen.

## Neu in 1.3.21

Verbesserungen aus dem Durchgang vom 30.09.2026 (Verbesserungsliste
`Pruefung-Durchgang-2026-09-29/VERBESSERUNGEN_OFFEN.md`). Gemessen an Attrappen
für bluez, Broker und WLAN-Scanner unter PHP 7.4, 8.3 und 8.5; nicht am Gerät.

* `person/<P>/last_seen_ts` geht beim Wechsel sofort hinaus, sonst höchstens
  alle 60 s (bisher in jedem Takt).
* Reiter Logdateien: Dienst- und Startprotokoll getrennt und benannt; die
  Prüfzeile „Protokoll“ misst jetzt das Dienstprotokoll.
* Fehlen Bluetooth-Adapter oder bluez, steht oben ein Kasten mit dem nötigen
  Befehl zum Abtippen.
* **Neu, ab Werk aus: Anwesenheit zusammen mit dem WiFi-Scanner NG.** Je Person
  lässt sich ein WLAN-Gerät zuordnen; `person/<P>/anwesend_gesamt` ist 1, wenn
  eine Quelle „da“ sagt, 0 wenn beide „weg“ sagen, und `…/quelle` nennt `ble`
  oder `wlan`. Schweigt der WiFi-Scanner, zählt BLE allein, und der Reiter Test
  sagt es. Der WiFi-Scanner muss dafür über MQTT senden (nicht UDP).
* Nach einer Beanstandung wird nichts gespeichert; die eingetippten Werte stehen
  wieder im Formular. „Einstellungen sichern“ warnt gelb bei Werten, die das
  eigene Zurückspielen nicht bestünden.

## Neu in 1.3.20 — der Dienst kommt nach dem Systemstart wieder, und ein Wächter hält ihn am Leben

Durchgang vom 29./30.09.2026 mit vier Prüfern (Code, Oberfläche, Installer,
MQTT). Befunde mit Datei:Zeile:
`Pruefung-Durchgang-2026-09-29/BLE-Scanner_BEFUNDE_UND_VERBESSERUNGEN.md`.

**Warum am LoxBerry kein Dienst lief (im Systemprotokoll gemessen).** Beim
Systemstart schrieb `daemon` als root „Starte …“ in die Protokolldatei. Fehlte
sie, weil die Logwartung sie abgeräumt hatte, legte root sie neu an – und der
Dienst, der als `loxberry` startet, durfte nicht hineinschreiben: „Permission
denied“, kein Dienst bis zum nächsten Systemstart. Jetzt legt `daemon` die
Datei als `loxberry` an, und der Dienst schreibt sein Protokoll selbst.

**Wächter.** `cron/cron.05min` prüft Prozess und Alter der Zustandsdatei und
startet den Dienst neu, solange der Sollmerker neben dem Datenordner
„ein“ sagt – gebremst, mit Neustartgrenze. „Angehalten“ über die Oberfläche
bleibt angehalten, auch über Updates und Neustarts.

**Dienst**

* Ein zweiter Start läuft gegen eine Sperre; zweimal „Dienst starten“ ergibt
  einen Dienst.
* Nach einem Neustart von `bluetoothd` verbindet sich der Dienst neu
  (NameOwnerChanged). Bis 1.3.19 blieb er danach blind, bis der Prozess neu
  startete – ausgerechnet der Rat im eigenen Protokoll löste das aus.
* Das Protokoll schreibt der Dienst selbst; nach einer Kappung gehen keine
  Zeilen mehr in eine gelöschte Datei. Gleiche Fehlermeldungen höchstens
  stündlich.

**Sichern und Zurückspielen funktionieren zum ersten Mal.** Beide Knöpfe
endeten seit 1.3.6 in einem PHP-Fehler (falsche Zahl von Argumenten). Die
Sicherung enthält jetzt auch die Tags; beim Zurückspielen wird jeder Wert wie
im Formular geprüft, danach der Dienst nachgezogen.

**MQTT**

* Ein entfernter oder abgehakter Tag behält im Broker nicht mehr `present=1`:
  beim Start räumt der Dienst jeden Zweig ab, der nicht mehr aktiv ist.
* `raum` und `name` ohne Aussage gehen als `-` hinaus, nicht als Altwert.
* `server/ts` höchstens alle 30 s, `last_seen_ts` und `server/letzte_sichtung`
  nur beim Wechsel und höchstens alle 60 s – statt zwölfmal je Minute.
* Das Plugin führt `mqtt_subscriptions.cfg` selbst; die Themenliste nennt
  auch die Zweige `person/` und `scanner/`.
* `present` gilt in Loxone nur zusammen mit `server/online` (Letzter Wille).
  Die Hilfe und die Baustein-Liste sagen das jetzt, und die Ausfallerkennung
  hängt an `server/online` und am Alter von `server/ts`, nicht an `server/ok`.

**Oberfläche**

* Jedes Absenden endet mit einer Umleitung; F5 startet keinen zweiten Dienst.
* Läuft kein Dienst, sagt ein Kasten oben, was zu tun ist, und Kacheln, Live-
  Ansicht und Reiter Test zeigen „keine Aussage“ statt alter grüner Werte.
* Eingaben werden abgewiesen statt still gekürzt; eine vertippte Adresse
  löscht keinen Tag mehr.
* Die Selbstprüfung läuft nur im Reiter Test, nicht bei jedem Seitenaufruf.

**Installation**

* Eine Neuinstallation spielt keine alten Einstellungen mehr ein
  (`preinstall.sh`, `.alt`); die Upgrade-Marke gilt ohne Altersgrenze.
* Eine abgeschnittene Konfiguration überschreibt beim Update nicht mehr die
  heile Zweitschrift; eine alte Upgrade-Sicherung wird nicht eingespielt.
* Die sudoers-Kommentare sagen ehrlich, dass `loxberry` über `lbdefaults`
  ohnehin weitreichende Rechte hat; die Regel lässt kein Argument mehr zu.

## Neu in 1.3.19 — der Broker wird aufgeräumt, und ein Archiv lässt die Anlage in Ruhe

Nachlese nach den Hausregeln vom 18., 19. und 24.09.2026. Gemessen in WSL/Ubuntu
an Wegwerfbäumen, mit echtem paho-mqtt gegen einen eigenen Prüfbroker, der das
Retain-Kennzeichen **jedes empfangenen Pakets** aufschreibt — **nicht am Gerät**.
Prüfstand, Erwartung und Messprotokolle: `Pruefung-BLE-Scanner-1.3.19/`.
Bluetooth wird dabei nicht angefasst.

### Retain: was der Dienst über sich selbst sagt, bleibt nicht stehen

| Thema | bis 1.3.18 | seit 1.3.19 |
|---|---|---|
| `server/ok` | retained | flüchtig — der Name `ok` ist nach der Hausregel nie retained |
| `server/adapter_ok` | retained | flüchtig — der Dienst schließt es aus ausbleibenden Sichtungen und eigenen D-Bus-Fehlern, das ist ein Ausfallmerker, keine Aussage des Adapters |
| `server/online` | retained, als Letzter Wille | unverändert — `online=1` bei jeder Anmeldung, `online=0` setzt der Broker selbst |

Stirbt der Dienst, stünden `ok=1` und `adapter_ok=1` sonst für immer im Broker, und
nach einem Neustart von Broker oder Gateway läse Loxone „in Ordnung" von einem
Dienst, der nicht mehr läuft. Der Preis: nach einem solchen Neustart fehlen beide,
bis der Dienst wieder sendet.

**Altwerte werden einmal abgeräumt — und nachgelesen.** Nach der Anmeldung fragt
der Dienst den Broker, was unter dem Präfix noch zurückbehalten steht, das nach der
Tabelle flüchtig ist (`server/ok`, `server/adapter_ok`, und aus der Zeit bis 1.3.11
jedes Messwertthema), löscht es mit leerer Nutzlast, schickt den gültigen Wert
sofort flüchtig hinterher und liest nach. Erst dann entsteht der Merker
`data/plugins/<ordner>/retain_altlast` (mit Präfix, Scannername und Themenliste —
ein Merker einer anderen Fassung zählt nicht). Verweigert der Broker das Lesen
(SUBACK 0x80), weist er die Anmeldung ab oder bleibt etwas stehen, gibt es keinen
Merker, eine Warnung im Protokoll und einen neuen Versuch nach einer Stunde.
Themen, deren Stamm diese Linie nicht kennt, und der Zweig `scanner/<anderer>/…`
eines anderen Scanners bleiben unberührt.

**Die Deinstallation räumt ab.** Bis 1.3.18 gab `uninstall` nur einen Hinweis aus,
und `server/online 0` eines entfernten Plugins blieb für immer stehen — das
verletzt die Bedingung, unter der der Letzte Wille retained sein darf. Jetzt ruft
`uninstall` nach dem Anhalten des Dienstes `ble_scanner_ng.py --mqtt-leeren`
(mit `timeout -k 5 60`), löscht alle zurückbehaltenen Themen der Linie und liest
nach; was nicht geht, steht als `<INFO>`/`<WARNING>` in der Ausgabe.

**Ein Präfixwechsel baut die Verbindung neu auf.** Bis 1.3.18 wurde zur Laufzeit
nur das Präfix umgesetzt: der Letzte Wille blieb auf dem alten `server/online`,
auf dem neuen ging `online=1` nie hinaus, und die Themen des alten Präfixes blieben
stehen. Jetzt entsteht eine neue Verbindung mit neuem Willen, und die
zurückbehaltenen Themen des alten Präfixes werden abgeräumt (auch nach einem
Neustart über die Oberfläche; das zuletzt benutzte Präfix steht in
`data/plugins/<ordner>/mqtt_praefix`).

### Wurzel, Archiv und Pfade

* **Die Wurzel verlangt `config/system/general.json`** — in Python, PHP und
  `uninstall`. Ohne sie wurde ein fremder Baum mit `config/plugins` für den
  LoxBerry gehalten; `uninstall` löschte dort die Zweitschrift.
* **Ohne Wurzel keine Pfade ab `/`.** Python bildete dann `/config/plugins/…`,
  PHP fragte `/templates/plugins/…` und `/config/system/general.json`, dazu stand
  ein festes Heimverzeichnis als Rückfall da. `uninstall`, `preupgrade.sh`,
  `postinstall.sh` und `postupgrade.sh` warnen jetzt und tun nichts, statt ab der
  Laufwerkswurzel zu arbeiten oder Ordner in einem fremden Baum anzulegen.
* **Ein ausgepacktes Archiv fasst die Anlage nicht an.** Bis 1.3.18 nahm es
  unterhalb einer echten Wurzel — oder mit `LBHOMEDIR` allein, wie es am Gerät
  gesetzt ist — Konfiguration, Daten, Broker und Dienst der Anlage: „Dienst
  starten" aus dem Archiv startete den Dienst der Anlage, „Testmodus" schrieb in
  ihre Steuerdatei, und `ble_scanner_ng.py` lief als zweiter Dienst. Die Anlage
  gilt jetzt nur, wenn die Datei dort installiert liegt oder `LBHOMEDIR` **und**
  `LBPPLUGINDIR` gesetzt sind; sonst arbeitet alles im eigenen Baum, und Dienst
  und Knöpfe verweigern mit Begründung.
* **Eine Zweitinstallation findet ihren Ordner.** Die Oberfläche las den
  Ordnernamen zwei Ebenen zu hoch (`htmlauth`) und fiel auf `ble_scanner_ng`
  zurück — `ble_scanner_ng01` arbeitete auf der Konfiguration der ersten.
* **Abbild und Auftragsdatei tragen den Ordnernamen**
  (`/run/shm/<ordner>_status.json`, `…_steuer.json`). Bis 1.3.18 hießen sie für
  jede Installation gleich: der Dienst einer Zweitinstallation schrieb sein
  Abbild über das der ersten, und ein Testmodus-Auftrag der einen Oberfläche
  landete beim Dienst der anderen. Für die gewöhnliche Installation
  (`ble_scanner_ng`) bleibt der Name derselbe. Liegen beim ersten Start einer
  Zweitinstallation noch Dateien unter dem alten Namen und gibt es keine
  Erstinstallation daneben, sind es ihre eigenen: das Abbild wird entfernt, ein
  Auftrag übernommen; gibt es die Erstinstallation, bleiben sie unberührt. Die
  Deinstallation räumt nach derselben Regel ab.

### Kleineres

* **Testmodus, Kalibrieren, Batterielauf ohne laufenden Dienst** werden
  abgewiesen statt eingereiht; der Dienst verwirft einen Auftrag, der älter als
  60 Sekunden ist (bis 1.3.18 fuhr der nächste Start einen Stunden alten
  Testmodus hoch).
* **`timeout -k`** an allen vier Stellen der Oberfläche (Suchlauf,
  Selbstprüfung, `bluetoothctl`): ein Befehl, der SIGTERM nicht annimmt, hielt die
  Seite bis zu seinem eigenen Ende fest (gemessen: 28 statt 7 Sekunden).
* **Marke und Merker der Aktualisierung** gelten mit 300 Sekunden Vorlauf; eine
  Uhr, die keine Zahl liefert, bricht `postupgrade.sh` nicht mehr ab.
* **Nach einer Aktualisierung** rät `postinstall.sh` nicht mehr zur
  Ersteinrichtung; `postupgrade.sh` sagt „abgeschlossen", wenn Tags eingetragen
  sind.
* **Dämpfung** wird unter deutscher Locale mit Punkt gespeichert (`%F` statt `%f`).
* **Probewert im Reiter *Test*** liest die Antwort über `fopen` statt über die
  Kopfzeilenvariable, die PHP 8.5 schon beim Übersetzen als veraltet meldet. Dabei
  fiel ein alter Fehler weg: war ein zweiter Miniserver nicht erreichbar, zeigte
  die Seite dort die Statuszeile des **vorigen** („HTTP/1.0 500 …") statt
  „Keine Antwort". Statuszeile und Text bei 200, 301, 404 und 500 sind vorher wie
  nachher gleich (gemessen).
* **Die Kachel „anwesend"** warnt nicht mehr bei einem Abbild ohne dieses Feld.
* `VERSION_RUECKFALL` steht wieder auf der Nummer dieses Ordners.

Kein Baustein der Loxone-Konfiguration hängt an einem Thema dieser Linie (Projektdatei
vom 11.09.2026 gelesen); es fällt auch keines weg.

**Am Gerät ist nichts davon gemessen.** Offen bleibt dort insbesondere, ob der
Mosquitto des LoxBerry die Löschungen so annimmt wie der Prüfbroker, und der
Aufruf von `uninstall` durch `plugininstall.pl`.

## Neu in 1.3.18 — nichts wird mehr weggeräumt, bevor der Ersatz nachweislich steht

Zwei Fehlerklassen aus der Bestandsmessung vom 18.09.2026, beide in
WSL/Ubuntu an einem Wegwerfbaum gemessen, **nicht am Gerät**. Der Prüfstand
steht mit Erwartung und Messprotokollen unter `Pruefung-BLE-Scanner-1.3.18/`;
es wird kein Dienst gestartet, und **Bluetooth wird dabei nicht angefasst**.

**Klasse D — die alte Sicherung fiel, bevor die neue stand.** `preupgrade.sh`
begann mit `rm -rf` auf den Sicherungsordner und füllte ihn erst danach.
Bricht das Upgrade in dieser Lücke ab — abgebrochener Installer, volle Karte,
Stromausfall — und stößt der Anwender es danach erneut an, dann ist der
Datenordner durch `purge_installation` längst weg, es gibt nichts Neues zu
sichern, und der zweite Lauf löscht die einzige Abschrift des Standes.
Gemessen: **2 von 3 Dateien verloren** (die ganze Konfiguration und
`verlauf.csv`); übrig blieb nur die Zweitschrift neben dem Konfigordner.
Dieselbe Bauart steckte an vier weiteren Stellen.

**Klasse C — die Zweitschrift wurde nach Größe statt nach Inhalt beurteilt.**
Eine abgeschnittene Datei ist nicht leer: sie bestand jedes `[ -s ]`, galt als
brauchbar und verdrängte den heilen Stand. Gemessen: 34 Byte verdrängten 958.

| Lage | bis 1.3.17 | seit 1.3.18 |
|---|---|---|
| Sicherung beim Upgrade | `rm -rf` auf die alte, dann füllen | in `<ordner>.upgrade_sicherung.neu` bauen, jede Datei byteweise gegenprüfen, dann umbenennen; die alte fällt erst danach |
| nichts zu sichern (nach `purge_installation`) | die alte Sicherung fiel trotzdem | sie bleibt unangetastet, und das steht im Protokoll |
| Zweitschrift `<ordner>.backup.ble_scanner_ng.cfg` | `[ -s ]`, dann `cp -p` unmittelbar darüber | Inhaltsprüfung (`[CONFIG]`, mindestens ein `schlüssel=wert`, Zeilenumbruch als letztes Byte), dann über eine Nebendatei und `mv` |
| „Zweitschrift angelegt" im Protokoll | stand auch da, wenn nichts kopiert wurde | nur nach nachgewiesener Wirkung; sonst `<WARNING>` mit Ablageort |
| `verlauf.csv` zurückholen | `[ ! -s ]` entschied, das `rm -f` der Rettung fiel unbedingt | Inhaltsprüfung (Kopfzeile, Datenzeile mit Unixzeit), und die Rettung fällt erst, wenn der Verlauf steht |
| Konfiguration zurückspielen | `rm -rf` auf die Sicherung, auch wenn das `cp` scheiterte | die Sicherung bleibt liegen, solange etwas nicht angekommen ist |
| `postinstall.sh`, verlorene Konfiguration | `[ ! -f ] || [ ! -s ]`, dann `cp` unmittelbar aufs Ziel | Inhaltsprüfung auf **beiden** Seiten, und zurückgespielt wird über eine Nebendatei |
| Bluetooth-Helfer in `postroot.sh` | `cat >` unmittelbar auf die Datei | daneben schreiben, auf Vollständigkeit prüfen, dann umbenennen |

Gemessen wurde mit `ulimit -f 0` beziehungsweise `ulimit -f 1` — jeder
Schreibvorgang scheitert, `mkdir`, `rm` und `mv` gelingen weiter. Das ist die
volle Karte, nicht der Stromausfall; dass ENOSPC dieselbe Reihenfolge erzwingt
wie SIGXFSZ, ist abgeleitet und nicht gemessen. Vorher **12 von 18 Prüfzeilen
rot**, nachher **18 von 18 grün**, zwei Läufe wortgleich. Als Gegenprobe lief
`GardenaSmartSystem 1.2.10` in derselben Lage durch die gleiche Messung: 0 von
3 Dateien verloren, vorher wie nachher. Jede der zehn Korrekturen wurde
einzeln in einer Kopie zurückgebaut; **10 von 10** machten genau ihre Zeile
rot.

**Am Gerät ist nichts davon gemessen.** Der Aufruf über `plugininstall.pl`,
echte Rechte und ein echter Benutzer `loxberry` fehlen in WSL.

## Neu in 1.3.17 — der eigene Dienst wird argumentweise erkannt, und `daemon` startet nicht mehr blind

Zwei Fehlerklassen, beide am 18.09.2026 in WSL/Ubuntu an einem Wegwerfbaum
gemessen, nicht am Gerät. Der Prüfstand steht mit README unter
`Pruefung-BLE-Scanner-1.3.17/`; der Dienst ist darin ein Platzhalter, und
**Bluetooth wird dabei nicht angefasst**.

### Wer „unser Dienst" ist, entschied bisher eine Zeichenkette

An sechs Stellen — `uninstall/uninstall`, `preupgrade.sh`, `postinstall.sh`,
`postupgrade.sh` und in der Oberfläche `bl_lib.php` — galt jeder Prozess als
eigener Dienst, in dessen Befehlszeile irgendwo `ble_scanner_ng.py` vorkam.
Das trifft auch einen Editor, ein `tail` auf der Datei, ein `python3 -c` mit
dem Namen im Text und den Dienst einer **zweiten** Installation. Gemessen
wurde nicht der Verdacht, sondern der Schaden:

| Lage | bis 1.3.16 | seit 1.3.17 |
|---|---|---|
| In `dienst.pid` steht die Nummer eines fremden Prozesses | `<INFO> Halte den BLE-Scanner NG an (PID …)` — der fremde Prozess war tot | `<INFO> Kein laufender Dienst gefunden.` — er lebt |
| Ohne PID-Datei, ein `tail` auf der Dienstdatei | derselbe Schaden | er lebt |
| Der Dienst einer zweiten Installation | wurde von der Deinstallation mit beendet | er lebt |
| `bl_dienst_pid()` in der Oberfläche | lieferte die Nummer des fremden Prozesses, und „Dienst anhalten" beendete ihn | liefert 0 |
| **Zwei** eigene Dienste (nach einem Update möglich) | einer blieb stehen | beide werden beendet |
| `postinstall.sh`/`postupgrade.sh`, während nur ein fremder Prozess läuft | „Es läuft schon ein Dienst" — der eigene startete **nicht** | er startet |

Ein Treffer hat jetzt **genau zwei Argumente**: einen Python-Interpreter und
den vollen Dienstpfad **dieser** Installation; dazu muss der Prozess dem
Benutzer `loxberry` gehören. Behandelt werden **alle** Treffer, und vor dem
`kill -9` wird neu gesucht statt angenommen. Gibt es den Benutzer `loxberry`
nicht, wird nicht geraten: die Deinstallation sagt es und lässt den Dienst in
Ruhe.

### `daemon/daemon` startete bedingungslos

Diese Datei läuft beim Systemstart als `root`. Sie fragt jetzt zweierlei,
bevor sie startet:

* **Läuft schon einer?** Argumentweise gesucht, nicht über die PID-Datei —
  die löscht der Installer beim Upgrade zusammen mit dem Datenordner, und ein
  Dienst, der das Update überlebt hat, war danach unsichtbar. Gemessen: zwei
  Prozesse statt einem. Die gefundene Nummer wird in die PID-Datei
  nachgetragen, damit die Oberfläche den Dienst wieder sieht.
* **Läuft gerade eine Aktualisierung?** `preupgrade.sh` legt dazu seit 1.3.14
  die Marke `data/plugins/<ordner>.upgrade_laeuft` mit der Unixzeit an. Ist
  sie höchstens eine Stunde alt, startet `daemon` nicht — sonst liefe der
  Dienst mitten im Update mit der mitgelieferten Vorgabe-Konfiguration an.
  Eine ältere, eine in der Zukunft liegende und eine Marke ohne Zeitpunkt
  gelten nicht; eine abgebrochene Installation darf das Plugin nicht für immer
  stilllegen. **Ist die Uhr nicht lesbar, gilt die Marke** — ein Schutz fällt
  geschlossen aus. Dieselbe Berichtigung in `postinstall.sh`, das bis 1.3.16
  bei stummer Uhr jedes Upgrade für eine Neuinstallation hielt.

`uninstall` räumt die beiden Merker neben dem Datenordner
(`.upgrade_laeuft`, `.lief_vor_update`) jetzt mit weg; bis 1.3.16 blieben sie
auf dem Gerät liegen.

**Was hier bewusst nicht gebaut wurde:** dieses Plugin führt keinen Schalter
„eingeschaltet". Der Knopf *Dienst anhalten* im Reiter *Test* beendet nur den
Prozess — nach dem nächsten Neustart läuft er wieder. Einen solchen Schalter
einzuführen wäre eine neue Funktion und nicht das Nachziehen eines Befundes;
das entscheidet der Betreiber, nicht diese Fassung. Der Zustand steht als
Kommentar in `daemon/daemon`, damit ihn niemand für behoben hält.

Prüfstand: 54 Prüfzeilen in 31 Lagen. Vor den Korrekturen 31 grün und **23
rot**, danach 54 grün und 0 rot. Jede der zwölf Korrekturen wurde einzeln in
einer Kopie zurückgebaut; jedes Mal wurde genau die zugehörige Zeile rot
(12 von 12).

## Neu in 1.3.15 — die Loxone-Vorlage ist reproduzierbar

**Ein Befund an der Neuerung aus 1.3.14, gefunden beim Nachmessen am Gerät —
nachdem 1.3.14 schon veröffentlicht war.** Wer 1.3.14 einsetzt und die Vorlage
im Reiter *Einbindung in Loxone* herunterlädt, bekommt je nach Augenblick einen
anderen Satz virtueller Eingänge. Diese Fassung behebt das.

**Welche Messwerte ein Tag bekommt, entscheidet sein Beaconformat — nicht sein
letztes Paket.** Das ist am 13.09.2026 am Gerät aufgefallen, nachdem die erste
Fassung dieser Änderung schon stand: MiBeacon wechselt die Satzarten (0x1004
nur Temperatur, 0x1006 nur Feuchte, 0x100D beides, 0x100A Batterie), und das
Abbild des Dienstes trägt immer nur das zuletzt Gesehene. In vier Messungen
über 22 Sekunden:

```
16:26:58  Tag1: feuchte,folge,temperatur   Tag2: feuchte,folge,temperatur
16:27:13  Tag1: feuchte,folge              Tag2: feuchte,folge,temperatur
16:27:20  Tag1: feuchte,folge,temperatur   Tag2: folge,temperatur
```

Die Vorlage war damit **nicht reproduzierbar** — zweimal heruntergeladen,
zweimal ein anderer Satz Eingänge, und in Loxone fehlte dann ein Wert. Jetzt
sagt `FORMAT_GROESSEN` in `bin/bl_beacon.py`, was ein Format liefern kann; das
Abbild entscheidet weiterhin, **ob** ein Tag überhaupt Messwerte liefert (ein
Schlüsselanhänger bekommt keine), aber nicht mehr **welche**. Am Gerät
nachgemessen: sechs Läufe in 31 Sekunden, jedes Mal dieselben acht Eingänge —
vorher 6, 6, 6, 5, 4. Eine Prüfzeile hält die Tabelle gegen die
`_sammle()`-Aufrufe der fünf Dekoder, damit sie nicht wegdriftet.

## Neu in 1.3.14 — Messwerte in Loxone

**Das Plugin las Temperatur und Luftfeuchte, aber sie kamen nie am Miniserver
an.** Seit 1.3.13 liest es ein Xiaomi-Thermometer `MJ_HT_V1` (LYWSDCGQ/01ZM)
ab Werk — der Dienst veröffentlicht die Werte auch:

```
blescanner/<Tag>/sensor/temperatur      21.4      flüchtig
blescanner/<Tag>/sensor/feuchte         48.0      flüchtig
blescanner/<Tag>/sensor/batterie        97        flüchtig
```

Nur auf der Loxone-Seite gab es sie nicht. Die Funktion, aus der die Vorlage
`VI_BLE-Scanner-NG.xml` entsteht, kannte `distance`, `battery`, `raum` — und
keinen einzigen Messwert. Wer die Vorlage importierte, bekam **keine Zeile**
für Temperatur oder Luftfeuchte, und die Bausteinliste im Reiter *Einbindung
in Loxone* führte sie ebenso wenig. Nirgends stand, wie die Themen heißen.

**Am schwersten wiegt, dass die Prüfung dazu schwieg.** Das Plugin hält im
Reiter *Test* seine Themenliste gegen die tatsächlichen `_senden()`-Aufrufe im
Quelltext — genau gegen diesen Fall gebaut, und ihr eigener Kommentar
beschreibt ihn wörtlich:

> „Eine Liste, die niemand nachmisst, läuft auseinander — und dann legt die
> Loxone-Vorlage virtuelle Eingänge an, die dauerhaft auf 0 stehen, ohne jede
> Fehlermeldung."

Sie fand `sensor/` auch. Aber `sensor/` stand auf ihrer Ausnahmeliste, unter
Themen, „die in der Anleitung bewusst nur bei eingeschalteter Einstellung
stehen". Für `distance`, `battery` und `raum` stimmt das. Für `sensor/` nicht:
dafür gab es keine Einstellung und keinen Eintrag. **Eine Ausnahme, die einen
echten Fehler stumm schaltet, ist schlimmer als keine Prüfung — sie erzeugt
Vertrauen.**

Was 1.3.14 daraus macht:

* **Die Messwerte stehen in der Vorlage** — mit Grenzen und Einheit
  (−45…90 °C, 0…100 %, 500…1200 hPa, 0…100 %, 500…4500 mV). Es sind **neun**
  Größen, gelesen aus `SENSORTHEMEN` in `bin/bl_beacon.py`.
* **Nur für Tags, die wirklich senden.** Ein Schlüsselanhänger bekäme sonst
  Eingänge, die dauerhaft auf 0 stehen — genau die Karteileichen, gegen die der
  Themenvergleich gebaut ist. Die Vorlage wird also erst vollständig, wenn der
  Sensor einmal gesendet hat; der Reiter sagt das. **Welche** Größen ein Tag
  bekommt, entscheidet seit 1.3.15 sein Beaconformat — siehe den Abschnitt
  darüber.
* **Ein eigener Abschnitt** im Reiter *Einbindung in Loxone* mit allen neun
  Messwerten, Namensvorschlag, Wertebereich und Bedeutung. Bewusst **nicht** in
  der großen Bausteintabelle: deren Einträge verweisen mit ihrer Nummer
  aufeinander (13 Stellen über beide Sprachdateien), eine Zeile in der Mitte
  verschiebt alle folgenden — still, ohne dass etwas rot wird. Messwerte
  brauchen ohnehin keinen Logikbaustein.
* **Die Ausnahme heißt nicht mehr „ignorieren".** Der Themenvergleich fragt
  jetzt zweierlei: darf es heute fehlen (Einstellung aus, Tag hat noch nicht
  gesendet)? *Und*: gibt es überhaupt irgendwo einen Eintrag dafür? Fehlt der,
  meldet er es als vergessenes Thema. Mit dieser Prüfung hätte sich der Mangel
  oben von selbst gemeldet.
* **Eine neue Prüfzeile hält die Grenzen zusammen.** Dieselben Zahlen stehen in
  `bin/bl_beacon.py` (zum Verwerfen unplausibler Werte) und in der Vorlage (als
  Min/Max). Zwei Listen laufen auseinander — in dieser Linie ist das schon
  dreimal passiert. Die Prüfung liest die Python-Datei und vergleicht.

Ein Hinweis für die Praxis: Messwerte gehen **flüchtig** hinaus, nicht
zurückbehalten. Nach einem Neustart des Miniservers steht der Eingang auf 0,
bis der Sensor das nächste Mal sendet — das ist Absicht, sonst zeigte Loxone
nach einem Ausfall einen alten Wert als aktuell.

## Neu in 1.3.14 — drei Befunde aus einem echten Upgrade-Protokoll

1.3.13 ist am 13.09.2026 auf der Entwicklungsanlage über 1.3.11 installiert
worden. Das Installationsprotokoll endete mit `ALLES ERLEDIGT!` — und enthielt
trotzdem drei Befunde. Zwei davon hätte man ohne Protokoll nie bemerkt.

### Der Merker für den Upgrade-Fall hat nie getragen

`preupgrade.sh` legte zwei Merker an: `upgrade_laeuft` (dies ist ein Upgrade,
`postinstall.sh` soll den Dienst also **nicht** starten) und `lief_vor_update`
(der Dienst lief, `postupgrade.sh` soll ihn also wieder starten). Beide lagen
**in** `data/plugins/ble_scanner_ng/` — und genau diesen Ordner räumt der
Installer zwischen `preupgrade.sh` und `postinstall.sh` restlos ab
(`plugininstall.pl`: `&purge_installation` im Upgrade-Zweig, `:886` → `:1629 ff.`).

Im Protokoll steht es Zeile für Zeile:

```
13:00:06  Plugin is already installed -> proceeding with upgrade
13:00:13  removed '.../data/plugins/ble_scanner_ng/upgrade_laeuft'
13:01:16  <INFO> Neuinstallation - der Dienst wird gestartet.
13:01:22  <INFO> Der Dienst lief vor dem Update nicht und wurde nicht gestartet.
```

Derselbe Lauf nennt sich oben ein Upgrade und unten eine Neuinstallation. Zwei
Folgen, beide unerwünscht:

* `postinstall.sh` hielt **jedes** Upgrade für eine Neuinstallation und startete
  den Dienst — auch einen, den jemand bewusst angehalten hatte.
* Der Neustart nach einem Update lief nie an, weil `lief_vor_update` bei
  `postupgrade.sh` ebenso wenig ankam. Damit war der Befund aus 1.3.13 (das
  `su loxberry -c`, das als `loxberry` nicht funktioniert) nur **halb** behoben:
  die Ursache war weg, der auslösende Merker aber auch.

Beide Merker liegen jetzt **neben** dem Ordner (`<ordner>.upgrade_laeuft`,
`<ordner>.lief_vor_update`) — dieselbe Stelle und derselbe Grund wie beim
Sicherungsordner: `rm -rf .../<ordner>/` trifft den Nachbarn mit dem Punkt
nicht. Im Merker steht der Zeitpunkt, nicht nichts; wer ihn liest, prüft sein
Alter (eine Stunde), damit der Rest eines abgebrochenen Upgrades nicht später
eine echte Neuinstallation als Upgrade ausweist. Beidseitig geeicht: der Merker
überlebt das Abräumen, und die Altersprüfung fällt bei leerem, unlesbarem, zu
altem und in der Zukunft liegendem Merker.

### Eine Warnung bei jedem Upgrade, die nicht gelingen konnte

`postupgrade.sh` versuchte `usermod -a -G bluetooth loxberry` und meldete bei
Misserfolg `<WARNING> Gruppenzuordnung bluetooth konnte nicht gesetzt werden.`
Das stand bei jedem Upgrade im Protokoll und war doppelt falsch:

* Es konnte gar nicht gelingen. LoxBerry ruft `postupgrade.sh` mit
  `sudo -n -u loxberry` auf (`plugininstall.pl`, Zeile 1336) — `usermod`
  verlangt root. Dieselbe Klasse wie das `su loxberry -c`, das in 1.3.13 aus
  genau diesem Skript verschwunden ist.
* Die Gruppe wird überhaupt nicht gebraucht. bluez 5.82 liefert
  `/usr/share/dbus-1/system.d/bluetooth.conf` mit `<policy context="default">`,
  und das gilt für jeden Benutzer. `postinstall.sh` misst das seit 1.3.12
  richtig und sagt es im selben Protokoll 20 Zeilen vorher — nur hier war die
  alte, falsche Annahme stehen geblieben.

`postupgrade.sh` prüft jetzt dasselbe wie `postinstall.sh`: die Regel, nicht die
Gruppe. Eine Gruppenmitgliedschaft wird weder gesetzt noch verlangt.

### Die Selbstprüfung behauptete, statt zu messen

Sie führte die Zeile „BlueZ über D-Bus (Suche, RSSI, RemoveDevice)" als nicht
prüfbar und gab als Grund an, es sei „kein Bluetooth-Adapter und kein laufendes
bluetoothd erreichbar". Das war ein **unbedingtes** `p.offen(...)` ohne jede
Messung — und am Gerät nachgemessen falsch: `/org/bluez/hci0` antwortete, neun
Geräte waren sichtbar. Die drei Zeilen daneben begründen sich ehrlich mit
„braucht ein Gerät"; diese eine log.

Neu ist `bluez_ueber_dbus()`: sie fragt den **Dienst**, während `adapterlage()`
den **Kernel** fragt (`/sys/class/bluetooth`). Beides kann auseinanderliegen —
ein angemeldeter Adapter ohne laufendes `bluetoothd` ist genau der Fall, den die
alte Zeile behauptete. Gemessen am Gerät: `org.bluez fuehrt hci0, 9 Geraet(e)
sichtbar.` Beidseitig geeicht, alle drei Zweige erreicht (richtiger Adapter →
Haken, erfundener Adapter → Kreuz, Dienst tot → Strich mit gedeutetem Grund).
Offen bleibt in „Nicht prüfbar ohne Gerät" nur noch, was ohne ein zweites Gerät
wirklich nicht geht.

Die Selbstprüfung zählt damit **119 Fälle, 0 Fehlschläge** (111 bestanden,
8 nicht prüfbar), am Gerät gemessen.

## Neu in 1.3.13

### Xiaomi-Sensoren werden gelesen (MiBeacon, `0xFE95`)

Am 13.09.2026 **am Gerät gemessen**, nachdem das eingebaute Bluetooth des
Raspberry Pi 4 eingeschaltet war: ein *Mi Temperature and Humidity Monitor*
(LYWSDCGQ/01ZM, in der Werbung `MJ_HT_V1`) sendet seine Werte
**unverschlüsselt in der Werbung** — ohne Kopplung, ohne Verbindung.

```
ServiceData 0000fe95 (18 B): 50 20 AA 01 83 FF EE DD CC BB AA 0D 10 04 0A 01 E2 01
                             └───┘ └──┘ └┘ └──────────┘ └───┘ └┘ └──────┘
                             Rahmen Typ  Z   MAC rückw.   Art    L   Werte
→ 26,6 °C / 48,2 %
```

| Bit im Rahmen | Bedeutung |
|---|---|
| `0x0008` | **verschlüsselt** |
| `0x0010` | MAC dabei |
| `0x0020` | Capability-Byte dabei |
| `0x0040` | Werte dabei |

| Satzart | Inhalt |
|---|---|
| `0x1004` | Temperatur, 2 B vorzeichenbehaftet, /10 → °C |
| `0x1006` | Luftfeuchte, 2 B, /10 → % |
| `0x100A` | Batteriestand, 1 B, % |
| `0x100D` | beides, 4 B (Temperatur, dann Feuchte) |

Damit gehen `<tag>/sensor/temperatur`, `…/feuchte`, `…/batterie` und
`…/folge` hinaus — dieselben Themen wie bei ATC/pvvx und RuuviTag, ohne
eine neue Zeile in der Loxone-Vorlage.

**Drei Dinge, die dieser Dekoder bewusst anders macht als die übrigen:**

1. **Er prüft den Absender.** Das Paket trägt die MAC des Geräts, das
   gemessen hat. Stimmt sie nicht mit der Adresse überein, von der das Paket
   kam, wird **nichts** geliefert — sonst schreibt ein Nachbarpaket fremde
   Temperaturen in den eigenen Tag. `deuten()` nimmt dafür ein drittes
   Argument; wer es leer lässt, verzichtet auf die Prüfung, und das steht im
   Quelltext, damit es eine Entscheidung ist und kein Versehen.
2. **Bei einem verschlüsselten Paket schweigt er nicht.** Neuere Xiaomi-Geräte
   (und jedes, das in der Mi-Home-App gebunden wurde) verschlüsseln die Werte
   mit einem Bindungsschlüssel, den dieses Plugin nicht hat. Statt gar nichts
   zu melden, gibt der Dekoder ein Ergebnis mit leeren Werten und dem Hinweis
   `verschluesselt` zurück — so kann die Oberfläche den **Grund** nennen.
3. **Er ist an zwei verschiedenen Satzarten desselben Geräts gemessen**
   (`0x100D` und `0x1004`), nicht nur gegen eine Beschreibung. Ein Dekoder, der
   nur `0x100D` kennt, schweigt bei der Hälfte der Pakete.

Die Eichung (`python3 bin/bl_beacon.py`) prüft **35 Fälle**, darunter drei
Gegenproben, die **rot werden müssen**: ein fremder Absender, ein
verschlüsseltes Paket und ein Paket ohne Wertebit. Beide Richtungen sind
gefahren worden — nimmt man die Absenderprüfung heraus, fällt genau eine
Zeile; verdreht man die Bitmaske (`0x40` statt `0x08` für „verschlüsselt" —
**mein eigener Irrtum beim ersten Versuch**), fallen vier.

### Behoben — die Selbstprüfung ließ ihre Arbeitsordner liegen

Am Gerät gemessen: unter `/tmp` lagen **45 Arbeitsordner** dieser
Selbstprüfung.

| Vorsilbe | Anzahl |
|---|---|
| `ble_selbsttest_` | 35 |
| `ble_cfg_` | 5 |
| `ble_log_` | 5 |

**Neun davon gehörten `loxberry`** — also Läufen über die Oberfläche. Die
Datei rief dreimal `tempfile.mkdtemp()` und kein einziges Mal `rmtree`. Auf dem
LoxBerry liegt `/tmp` auf einer Ramdisk: kein Platzproblem (3,3 MB von 1,9 GB),
aber jeder Knopfdruck hinterließ drei Ordner, und sie blieben bis zum
Neustart.

Jetzt gehen die Ordner dieses Laufs in einem `finally` weg — auch wenn eine
Gruppe mit einer Ausnahme abbricht, was genau der Fall war, der sie
hinterließ. Rückstände **früherer** Läufe räumt die Prüfung selbst ab, mit
drei Wachen: nur die eigenen Vorsilben, nur was dem eigenen Benutzer gehört,
nur älter als eine Stunde — ein Lauf dauert Sekunden, also kann sie keinem
gleichzeitigen Lauf die Arbeit wegnehmen.

Dazu eine neue Prüfgruppe *Eigene Rückstände* mit drei Zeilen, beidseitig
geeicht: macht man `_entfernen()` wirkungslos, werden zwei davon rot. Beim
ersten Lauf auf dem Entwicklungsrechner hat sie **252** eigene Altlasten
abgeräumt.

### Behoben — die Symbole trugen ein C2PA-Manifest

Die fünf Dateien unter `icons/` waren gegenüber 1.3.12 gewachsen: jede PNG um
genau 5 770 Byte, die SVG von 1 880 auf 9 652 Zeichen. Nachgemessen ist der
**Bildinhalt byteweise gleich** (dieselbe IDAT-Prüfsumme); dazugekommen war
allein ein `caBX`-Block in den PNG und ein `<metadata><c2pa:manifest>` in der
SVG — Herkunftsangaben eines Werkzeugs, das die Dateien angefasst hat. Sie
gehören nicht in ein Plugin-Archiv; die sauberen Dateien aus 1.3.12 sind
wieder eingesetzt.

### Berichtigt — zwei Lücken und eine Falschaussage im README

Zu 1.3.10 und 1.3.11 fehlte hier jeder Abschnitt, obwohl beide Tags auf GitHub
stehen; sie sind unten nachgetragen. Umgekehrt stand „Neu in 1.3.8" da, **ohne
dass es diesen Tag gibt** — siehe dort.


## Neu in 1.3.12 — am Gerät gemessen, und der Retain-Hausstandard

Diese Fassung ist am 13.09.2026 **an der Anlage** entstanden: SSH stand, der
Broker stand, und 1.3.11 war soeben installiert. Gemessen wurde am
installierten Stand, nicht am Archiv.

### Retain je Thema (Hausstandard seit 03.09.2026)

Bis 1.3.11 ging **alles** zurückbehalten hinaus — `senden()` hatte
`retain=True` als Vorgabe, und `_senden()` gab nie etwas anderes mit. Damit war
auch `server/ts` retained, also das **Lebenszeichen**: zurückbehalten zeigt es
auf Dauer „lebt", und genau dafür ist es nicht da.

Jetzt entscheidet eine Tabelle je **Themenstamm**: **21 zurückbehalten, 8
flüchtig.**

| Art | Themen | Retain |
|---|---|---|
| Zustände je Tag | `present`, `level`, `name`, `raum` | **ja** |
| Zeitstempel | `last_seen_ts`, `present_since`, `battery_ts`, `raum_seit` | **ja** |
| Batteriestand | `battery` | **ja** |
| Zustände des Dienstes | `server/online`, `server/ok`, `server/adapter_ok`, `server/letzte_sichtung`, `server/version`, `server/scanner` | **ja** |
| Zusammenfassung | `summary/present`, `summary/tags`, `summary/tags_gesamt` | **ja** |
| Personen, zweiter Scannerzweig | `person/present`, `person/last_seen_ts`, `scanner/present` | **ja** |
| Messwerte mit Zeitbezug | `rssi`, `rssi_avg`, `distance`, `sensor/*`, `scanner/rssi` | nein |
| eine Dauer, die von selbst altert | `last_seen` | nein |
| Lebenszeichen | `server/ts` | **nie** |
| regelmäßig leer | `summary/names` | nein |

Drei Regeln, die der Hausstandard ausdrücklich nennt und die hier alle gelten:
entschieden wird je Themenstamm und nicht je Aufruf; ein Thema **ohne** Eintrag
geht flüchtig hinaus; und ein **leerer** Wert geht nie retained hinaus — eine
leere Nutzlast löscht ein zurückbehaltenes Thema. Die Tabelle steht in
`bin/bl_common.py` und in `bl_lib.php`; eine Prüfzeile im Reiter *Test* hält
beide Seiten **und den Sendecode** gegeneinander und wird rot, sobald ein
Eintrag fehlt. Die Thementabelle im Reiter *MQTT* hat jetzt eine Spalte
*Retain*.

*Zur Abwägung bei `battery`:* der Wert entsteht einmal täglich über eine
Verbindung. Ohne Retain fehlte er nach einem Neustart des Miniservers bis zu
24 Stunden, und der Zweck — vor der leeren Knopfzelle warnen — wäre dahin. Als
„zuletzt gültiger Wert" mit eigenem Zeitstempel daneben kann er nicht für
aktuell gehalten werden. Der laufend aus den Werbedaten gelesene
Spannungswert ist dagegen ein Messwert und steht unter `sensor`.

### Behoben — der Dienst lief nach der Installation überhaupt nicht

Am Gerät gemessen, unmittelbar nach der Installation von 1.3.11: **kein
Prozess, keine PID-Datei, kein Abbild, Protokoll 0 Byte.** Zwei Lücken,
unabhängig voneinander:

1. **Der Installer startet den Daemon nie.** Am Quelltext nachgemessen
   (`plugininstall.pl`, Zeilen 1126–1143): er kopiert die Datei, setzt Rechte
   und Eigentümer — und das ist alles. Gestartet wird sie erst beim nächsten
   Systemstart. `postinstall.sh` startet den Dienst jetzt, wenn dies eine
   **Neuinstallation** ist.
2. **Der Neustart nach einem Update hat nie funktioniert.** `postupgrade.sh`
   rief `su loxberry -c` — aber LoxBerry ruft `postupgrade.sh` schon mit
   `sudo -n -u loxberry` auf. Am Gerät gemessen: `su: Authentication failure`,
   Rückgabewert 1; und weil die Zeile ihre Ausgabe umleitete, stand darüber
   nichts im Protokoll. Jetzt ohne `su`, und geprüft wird die **Wirkung**
   (läuft ein Prozess?), nicht der Rückgabewert von `nohup` — der ist immer 0.
   `daemon/daemon` behält sein `su`: das läuft als root.

### Behoben — eine Falschaussage über BlueZ, vier Jahre alt

Das Plugin behauptete an vier Stellen, BlueZ bringe eine Richtlinie für die
Gruppe `bluetooth` mit — gemessen an bluez 5.64. An **bluez 5.82-1.1+rpt2**
nachgemessen: diese Regel gibt es nicht mehr. Stattdessen steht dort

    <policy context="default">
      <allow send_destination="org.bluez"/>
    </policy>

also eine Erlaubnis für **jeden** Benutzer; die Gruppe `bluetooth` existiert
(gid 116) und ist **leer**. Die Installation warnte trotzdem zweimal, die
Gruppenzuordnung genüge nicht — das schickte den Anwender auf die Suche nach
einem Rechteproblem, das es nicht gab. Die Prüfung misst die Richtlinie jetzt
und sagt, was sie findet.

Zur zweiten Warnung desselben Blocks: das `usermod` konnte nie gelingen, weil
`postinstall.sh` **als `loxberry` läuft**. Der Versuch ist entfallen; wo eine
Gruppe wirklich gebraucht wird, nennt das Protokoll den Befehl zum Abtippen —
als `<INFO>`, denn eine fehlende fremde Voraussetzung ist kein Fehler des
Plugins.

### Behoben — der Dienst schwieg, solange er blind war

Solange BlueZ nicht erreichbar ist, versucht `verbinden_mit_geduld()` es alle
30 Sekunden — und die Hauptschleife wurde nie erreicht. Folge: **kein Abbild,
keine MQTT-Meldung.** Am Gerät gemessen: nach 34 Sekunden Laufzeit gab es keine
Zustandsdatei, und in der Selbstprüfung stand bei jeder Zeile, die das Abbild
braucht, ein Strich. Die Oberfläche konnte „läuft, ist aber blind" nicht von
„läuft nicht" unterscheiden.

Jetzt meldet der Dienst die Störung, **bevor** er wartet: `server/ok=0`,
`server/adapter_ok=0`, ein frisches `server/ts` und ein Abbild mit dem Grund im
Klartext. Die zuletzt gemessenen Werte werden dabei **nicht** überschrieben —
ein unerreichbares BlueZ darf nicht „alle abwesend" melden.

### Behoben — 18 von 24 Knöpfen hatten keine Wirkung

Gefunden beim Bauen des neuen Knopfes, am **gerenderten HTML** gemessen, nicht
am Quelltext:

| | 1.3.11 | 1.3.12 |
|---|---|---|
| Formulare | 24 | 24 |
| davon mit Formulartoken | **6** | **24** |

Der Wachposten in `index.php` weist jede Absendung ohne gültiges Token ab, leert
`$_POST` und meldet `WACHE.FEHLT` — richtig so. Nur stand der Aufruf
`<?php echo bl_fmt(); ?>` bei 17 Formularen auf der Zeile **nach** `</form>`.
Ein verstecktes Feld ausserhalb eines Formulars wird nie mitgesendet. Im
Quelltext sieht beides gleich aus, im Browser auch — und danach tut der Knopf
nichts, während die Seite aussieht wie vorher. Betroffen waren *Selbstprüfung*,
*Status*, *Tags*, *Sichtbar*, *Themen*, *Verlauf*, *Bluetooth*, *Konfiguration*,
*Umgebung*, *MQTT-Info*, *Start*, *Neu starten*, *Anhalten*, *Probewert* und
*Batterie* — also praktisch der ganze Reiter *Test*.

Das Token steht jetzt **innerhalb** jedes Formulars, und eine neue Prüfzeile
„Tragen alle Formulare ihr Token?" liest den Quelltext von `index.php` und
zählt. Geeicht, indem ein Token wieder nach draußen gelegt wurde: die Zeile
wird rot und sagt „25 Formulare, 24 mit Token, 1 ohne".

**Warum es so lange unsichtbar war:** der Wirkungstest des Hauses prüft die
Gestalt der Formulare und meldete 25 Absendungen als in Ordnung — er drückt
die Knöpfe nicht gegen den Wachposten. Gefunden wurde es erst, als ein eigener
Prueflauf *nichts* messen konnte: die erste Vermutung war der eigene Prüfstand,
und sie war falsch.

### Behoben — Kleineres, alles gemessen

* **Die Fehlerdeutung kannte die Zeitgrenze nicht.** Ist kein Adapter da,
  antwortet der D-Bus mit `org.freedesktop.DBus.Error.TimedOut` nach 25 s.
  `dbus_fehler_deuten()` kannte nur `AccessDenied`, `ServiceUnknown` und
  `UnknownObject` — der Anwender bekam den rohen D-Bus-Text. Jetzt steht dort
  ein Satz, der sagt, was zu tun ist.
* **Neue Prüfzeile „Ist ein Bluetooth-Adapter vorhanden?"** Sie misst
  `/sys/class/bluetooth` und `systemctl is-active bluetooth` und hängt nicht
  am Abbild des Dienstes. Das ist die Frage vor allen anderen. Fehlt der
  Adapter, geht sie noch einen Schritt weiter und unterscheidet **fehlende
  Hardware** von **gesperrtem Treiber** — im zweiten Fall nennt sie die Datei
  und die Modulnamen. „Kein Adapter vorhanden" schickt sonst jemanden einen
  USB-Stecker kaufen, den er nicht braucht (siehe unten).
* **`bl_selbsttest.py --json` verschmutzte seine eigene Antwort.** Das Modul
  des Dienstes protokollierte nach **stdout**, und `json_decode` scheiterte an
  den vorangestellten Zeilen. Das Protokoll geht jetzt nach stderr (die
  Startskripte leiten `2>&1` um, im Protokoll steht also alles wie vorher), und
  die Oberfläche holt das JSON zeilenweise von hinten.
* **Ein Tag-Alias darf nicht `server`, `summary`, `person`, `scanner` oder
  `sensor` heißen.** Sonst stritte `<alias>/present` mit `summary/present` um
  dieselbe Stelle, und die Retain-Tabelle ordnete das Thema dem falschen Stamm
  zu. Wird abgewiesen und gemeldet.
* **Der Rückfallwert der Fassungsnummer stand seit 1.3.0 auf `1.3.0`.** Im
  Sandkasten meldete der Dienst „BLE-Scanner NG 1.3.0 startet", obwohl 1.3.11
  lief; auf einer Installation fiel es nicht auf, weil `fassung.txt` davorsteht.
  `fassung_setzen.py` kennt diese Konstante nicht und zieht sie nie mit. Jetzt
  steht die `plugin.cfg` davor — die gibt es im ausgepackten Archiv, und sie
  wird gepflegt.
* **Ein toter Sprachschlüssel** (`LOX.S2_TEXT`, seit 1.3.11 durch
  `bl_abo_text()` ersetzt) ist entfallen. 507 Schlüssel je Sprache,
  deckungsgleich.
* **Ein toter Zweig im eigenen Umbau.** Beim Herausnehmen der
  BlueZ-Gruppenbehauptung war der Zweig nur mit `if False:` stillgelegt statt
  entfernt — Quelltext, der dem nächsten Leser weiterhin erzählt, die Gruppe
  sei ein Weg. Jetzt ist er weg.

### Was an dieser Anlage offen bleibt — und woran es wirklich liegt

**Dieser LoxBerry hat Bluetooth, es ist aber abgeschaltet.** Das ist die
Berichtigung einer eigenen Fehlannahme: zuerst sah es nach fehlender Hardware
aus. Nachgemessen am 13.09.2026 ist das Gegenteil der Fall — der Raspberry Pi 4
hat ein eingebautes Bluetooth (CYW43455 am PL011-UART), und es ist vollständig
verdrahtet:

| gemessen | Ergebnis |
|---|---|
| Gerätebaum `/proc/device-tree/soc/serial@7e201000` | `status: okay`, Kindknoten `bluetooth`, `compatible brcm,bcm43438-bt` |
| serdev-Bus | `serial0-0` angemeldet … **aber kein Treiber gebunden** |
| Firmware `/lib/firmware/brcm/BCM4345C0.hcd` | vorhanden |
| `bluetooth.service`, `hciuart.service` | beide `enabled` |
| Module `bluetooth`, `btbcm`, `hci_uart` | als `.ko.xz` vorhanden |
| `/boot/firmware/config.txt` | `dtoverlay=disable-wifi` — **kein** `disable-bt` |
| `/etc/modprobe.d/dietpi-disable_bluetooth.conf` | `blacklist hci_uart, hidp, rfcomm, btbcm, bnep, bluetooth` |

Gehalten wird es also von **einer einzigen Datei**: DietPi hat Bluetooth bei der
Einrichtung abgeschaltet. Das ist eine Absicht des Systembesitzers, keine
Störung — und deshalb nimmt das Plugin sie **nicht** zurück. Was es seit 1.3.12
tut: es **benennt** sie. Die Prüfzeile „Ist ein Bluetooth-Adapter vorhanden?"
unterscheidet jetzt drei Fälle statt einem:

* kein Gerätebaum-Eintrag → hier hilft nur ein USB-Adapter,
* Eintrag vorhanden und eine Blacklist gefunden → **Datei und Modulnamen werden
  genannt**, dazu der Befehl,
* Eintrag vorhanden, keine Blacklist → Hinweis auf `systemctl status bluetooth`.

### Neu: der Knopf „Bluetooth einschalten" im Reiter *Test*

Weil genau zwei Befehle fehlen, gibt es sie jetzt auf Knopfdruck. Der Weg dahin
folgt dem Hausmuster für Rechte (Regeln/06). Ehrlich gesagt (berichtigt in
1.3.20): `loxberry` ist über `/etc/sudoers.d/lbdefaults` ohnehin faktisch root —
dort darf der Benutzer ohne Kennwort `systemctl`, `apt-get`, `dpkg` und
`reboot`. Die Regel dieses Plugins begrenzt darüber hinaus nichts; der Aufbau
unten schützt vor Versehen, nicht vor Missbrauch:

* `postroot.sh` — das **einzige** Skript dieses Plugins, das als root läuft —
  schreibt einen Helfer nach `/usr/local/sbin/ble_scanner_ng_bluetooth`,
  `root:root`, `0755`.
* `sudoers/sudoers` nennt **genau diesen einen Pfad mit dem leeren Argument
  `""`** — erst damit ist nur der Aufruf ohne Argumente erlaubt; eine Regel ohne
  Argumentliste ließe nach `sudoers(5)` jedes Argument zu. LoxBerry
  legt die Datei beim Installieren nach `<home>/system/sudoers/ble_scanner_ng`
  ab — dasselbe Verzeichnis wie `/etc/sudoers.d`, am Gerät über die
  Inode-Nummer nachgemessen — und entfernt sie beim Deinstallieren wieder.
* **Warum nicht einfach ein Skript in `bin/`?** Damit der Inhalt des Helfers
  unter der Aufsicht von `postroot.sh` steht und kein Umbau im Plugin-Ordner
  ihn versehentlich verändert. Ein Weg nach Root, den es sonst nicht gäbe, wäre
  es nicht — den hat `loxberry` über `lbdefaults` ohnehin. Die Selbstprüfung
  hält die Gestalt fest („die sudo-Regel zeigt nicht in den Plugin-Ordner",
  „… nennt keine Argumente").
* Der Helfer ändert **keine Datei unter `/etc`**. Er lädt `hci_uart` (und
  versucht `btusb` für einen eingesteckten Adapter), wartet bis
  `/sys/class/bluetooth` da ist und startet dann `bluetooth.service` — vorher
  wäre der Start wirkungslos und hätte trotzdem Erfolg gemeldet.
* Danach wird **nachgemessen**, nicht gehofft: der Knopf antwortet mit der neuen
  Adapterlage, und wenn der Adapter jetzt da ist, mit dem Hinweis, dass der
  Dienst einmal neu starten muss — er hat beim Anlauf noch keinen gesehen.
* Und er sagt, was er **nicht** kann: es gilt bis zum nächsten Neustart.

Am Gerät gemessen (13.09.2026, der Helfer von Hand als root ausgeführt): von
„kein `/sys/class/bluetooth`" zu `hci0`, `bluetooth.service active`, Rückgabe 0
— danach fand der Suchlauf des Plugins sieben Geräte, darunter einen Marstek
Venus E, eine Grundfos SCALA und ein MJ_HT_V1. **Nicht** gemessen ist der Weg
über die sudo-Regel selbst: das Einspielen von `/etc/sudoers.d/ble_scanner_ng`
und des root-Helfers geschieht bei der Installation, nicht aus einer
Fernsitzung. Die Regel ist mit `visudo -cf` geprüft („parsed OK").

Von Hand geht es weiterhin:

Einschalten, gemessen und nachvollziehbar:

```
sudo modprobe hci_uart          # zieht bluetooth und btbcm mit
sudo systemctl start bluetooth
```

Eine `blacklist`-Zeile verhindert nur das **selbsttätige** Laden, nicht ein
ausdrückliches `modprobe` — `modprobe --show-depends hci_uart` löst die ganze
Kette trotz der Sperre auf. Bis zum nächsten Neustart hält das.

**Dauerhaft** geht es auf einem DietPi mit einem Befehl. Er muss als **root**
laufen — der Benutzer `loxberry` darf ihn nicht, also zuerst `su -`:

```
su -
sudo /boot/dietpi/func/dietpi-set_hardware bluetooth enable
```

Am Gerät gemessen (13.09.2026): entfernt `dtoverlay=disable-bt` aus
`/boot/firmware/config.txt`, stellt `pi-bluetooth` sicher, **löscht
`/etc/modprobe.d/dietpi-disable_bluetooth.conf`**, lädt die Module, hebt eine
`rfkill`-Sperre auf und schaltet `bluetooth.service` sowie — auf einem Pi bis
einschließlich 4 — `hciuart` dauerhaft ein. Danach kommt `hci0` nach jedem
Neustart von selbst.

Wer lieber klickt: `dietpi-config` → *Advanced Options* → *Bluetooth* macht
dasselbe.

Beides gehört dem System, nicht dem Plugin: `dietpi-config` würde eine
Pluginänderung an dieser Datei beim nächsten Lauf ohnehin überschreiben. Die
Datei ist für DietPi nicht nur Wirkung, sondern **Schalterstellung** — im
Quelltext steht an der Stelle, die sie schreibt, `keep as flag for
dietpi-config`. Deshalb ist ein Umbenennen von Hand der schlechtere Weg: es
wirkt, aber DietPi hält Bluetooth danach weiter für abgeschaltet.

## Neu in 1.3.11

**Eine unvollständige Sicherung wird nicht mehr zurückgespielt.**

Bis 1.3.10 war die Vorgabenliste der Ausgangspunkt, und nur was in der
hochgeladenen Datei stand, wurde darüber geschrieben. Eine Sicherung mit einem
**einzigen** Schlüssel lief damit ohne Beanstandung durch, wurde gespeichert —
und alle übrigen Einstellungen fielen auf Werk zurück. Quittiert mit
„1 Wert übernommen".

Gemessen am VolkswagenID-Plugin 0.9.11 am 03.09.2026 unter PHP 7.4 **und** 8.4:
dort fiel dabei auch das Aktionstoken auf `''`, und jede im Miniserver
eingetragene Adresse war **stumm ungültig**. Am 07.09.2026 über den Bestand
ausgerollt (30 Linien), hier mit `TEXT.SICH_FEHLEND`.

Der Hausstandard sagt: eine halb gültige Datei ändert **gar nichts**. Verglichen
wird gegen die **Vorgaben**, nicht gegen die Liste der bekannten Schlüssel —
was ausserhalb der Konfigurationsdatei liegt, fällt nicht auf Werk zurück und
darf fehlen.

Geändert: `webfrontend/htmlauth/bl_lib.php` und beide Sprachdateien. Sonst
nichts.

## Neu in 1.3.10

**paho-mqtt 2.x: die Fassung wird abgetastet, nicht angenommen — und der
Abschied richtig gelesen.**

Am Gerät an paho-mqtt **2.1.0** gemessen (06.09.2026). Zwei Dinge:

* `mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)` schreibt unter 2.x eine
  `DeprecationWarning` in **jedes** Protokoll, und paho 1.x kennt die
  Aufzählung überhaupt nicht. Jetzt wird VERSION2 genommen, wo es sie gibt,
  und auf 1.x sauber zurückgefallen.
* **Die Rückrufe haben je Fassung verschiedene Argumente.** `on_disconnect`
  kommt unter VERSION1 mit `(rc)`, unter VERSION2 mit
  `(flags, rc, properties)`. Wer blind das dritte Argument als Code liest,
  bekommt unter VERSION2 die *DisconnectFlags* — und meldete **jeden sauberen
  Abschied als Abriss**. Der Code wird jetzt aus der richtigen Stelle genommen.

Das betrifft jede Linie, die paho benutzt: auf dieser Anlage stehen 1.6.1 und
2.1.0 **nebeneinander**, je nach Plugin. Geändert: `bin/ble_scanner_ng.py`.
Sonst nichts.

## Neu in 1.3.9

**Der Dienst konnte sein Protokoll verlieren, ohne dass es auffiel.**

Am 06.09.2026 an einem laufenden LoxBerry gemessen — aufgefallen am
Heimkino-Plugin, das sieben Stunden lief und keine Protokolldatei hatte:
`log/plugins` liegt auf einer **Ramdisk** (`/dev/zram0`). Wird sie geleert,
ist die Datei fort — und ein `logging.FileHandler`, der sie beim Start
**einmal** geöffnet hat, schreibt bis zum nächsten Neustart in einen
gelöschten Inode. Es gibt keine Fehlermeldung; es gibt gar nichts.

Diese Fassung benutzt deshalb `logging.handlers.WatchedFileHandler`. Der
prüft bei jeder Zeile Gerätenummer und Inode und öffnet nötigenfalls neu; er
steht in der Standardbibliothek und ist für genau diesen Fall gebaut.

Auf dem Gerät geeicht, in beide Richtungen: mit dem alten Handler ist die
Zeile nach dem Löschen verloren, mit dem neuen steht sie in der wieder
angelegten Datei. Auf einem Windows-Arbeitsplatz lässt sich das nicht
messen — dort kann eine offene Datei gar nicht gelöscht werden.

Dieselbe Bauart hatten APC-UPS NG, BLE-Scanner NG, Heimkino und Ultraschall
Entfernung; alle vier sind am selben Tag nachgezogen worden. Über alle
Plugin-Ordner gezählt (06.09.2026) benutzen jetzt genau diese vier den
`WatchedFileHandler`.

**Eine fünfte Stelle ist offen und soll hier benannt sein, statt zu fehlen:**
Skoda Connect NG stand hier zunächst als Ausnahme mit der Begründung, ein Cron
starte das Programm bei jedem Lauf neu. Nachgemessen trifft das nicht zu: der
Cron ruft dort nur `waechter` und `wachzeichen`; der eigentliche Dienst läuft
dauerhaft (`bin/dienst.sh`, `nohup … &`). In diesem Zweig steht ein
`RotatingFileHandler` — der hält ebenfalls einen offenen Deskriptor und öffnet
nur bei seiner **eigenen** Größenrotation neu, nicht wenn die Datei unter ihm
verschwindet. Die Bauart ist dort also dieselbe, nur in anderem Gewand, und
noch nicht behoben.

**Weiter:** die Fassungszeile im Kopf dieser Datei stand noch auf
1.3.5. Hier stand „während 1.3.8 veröffentlicht war" — das ist berichtigt:
veröffentlicht war damals **1.3.7**, einen Tag `v1.3.8` gibt es nicht.


## Neu in 1.3.8 — diese Nummer ist nie veröffentlicht worden

Am 13.09.2026 an der Tag-Liste des Repositoriums gemessen: von `v1.0.0` bis
`v1.3.12` stehen **23 Tags**, und `v1.3.8` ist **nicht** darunter. Der hier
beschriebene Stand hat die Anwender also mit **1.3.9** erreicht. Der Abschnitt
bleibt stehen, weil der Inhalt stimmt — die Überschrift ist kein Datum,
sondern der Ordnername, unter dem gearbeitet wurde.

- **Das Auswahlfeld zeichnet seinen Pfeil selbst.** Bis 1.3.7 kam er von der
  Oberfläche des LoxBerry. Am 05.09.2026 am Gerät gemessen (LoxBerry 4.0.0.15,
  `system/css/components.css`): deren Regel `.lb-content select`
  gibt es erst seit der neuen Oberfläche, und jede eigene Feldregel mit der
  Kurzform `background:` löscht sie wieder. Darauf soll sich eine
  Plugin-Oberfläche nicht verlassen (`Regeln/04`). Sonst ist an dieser
  Fassung nichts geändert.

## Fassung 1.3.5

**Ein Befund, und er kam aus dem Betrieb.** Beim Einspielen meldet der
Pluginprüfer von LoxBerry:

```
WARNING BLE-Scanner NG: HARDCODED PATH'S: Das Plugin nutzt einen hardkodierten
Pfad zu <LoxBerry-Wurzel> … /uninstall/uninstall
```

In `uninstall/uninstall` stand ein fester Rückfall auf das übliche
Installationsverzeichnis. Es war die einzige Stelle im gesamten Plugin-Bestand
dieses Hauses, die der Prüfer beim Einspielen wirklich meldet — alle übrigen
Fundstellen stehen in Dateien *mit* Endung, und die überspringt er.

Die Wurzel wird jetzt **gesucht statt gesetzt**, nach dem Hausmuster: vom
eigenen Ablageort aufwärts, bis ein Verzeichnis gefunden ist, das
`config/plugins` **und** `data/plugins` trägt — mit **harter Obergrenze von
acht Ebenen**. Die Grenze ist kein Beiwerk: ohne sie läuft die Suche bis zur
Wurzel des Dateisystems durch und nimmt das erste Verzeichnis, das die beiden
Namen zufällig trägt. Auf dem Entwicklungsrechner war das das Laufwerk selbst.

**Und ein zweiter Befund kam beim Lesen dazu:** die Datei führte *zwei*
Wurzelvariablen. `BASE` oben mit dem harten Rückfall, und ganz am Ende ein
eigenes `UN_BASE` ohne jeden — dazu ein eigenes `UN_FOLDER` ohne den
Vorgabewert, den `PDIR` weiter oben längst hatte. Fehlten die Argumente, tat
der letzte Block still nichts, während der Rest der Datei arbeitete. Zwei
Wahrheiten über dieselbe Sache in einer Datei; jetzt ist es eine.

**Fail closed:** findet die Suche nichts, wird **nichts gelöscht**, sondern
genannt, was liegenbleibt. Das ist hier nicht gleichgültig — in der
Zweitschrift stehen MAC-Adressen und die Klarnamen der überwachten Personen.

Geeicht in vier Lagen: mit den Argumenten des Installers, nur über
`LBHOMEDIR`, ohne beides mit dem Skript im Baum, und als Gegenprobe außerhalb
jedes Baums — dort räumt es nichts weg und sagt es.

Sonst ist 1.3.5 inhaltlich gleich 1.3.4.

> **Zu den Fassungen 1.3.1 bis 1.3.4** steht in dieser Datei nichts; die
> Kopfzeile war zwei Fassungen lang auf 1.3.2 stehengeblieben. Die Anmerkungen
> dazu stehen auf den Release-Seiten des Repositories — nachgesehen, alle vier
> tragen einen Text. Sie werden hier nicht nacherzählt.

## Fassung 1.3.0

Zwei Dinge auf einmal: die Befunde einer zeilenweisen Durchsicht sind behoben,
und der Funktionsumfang ist erweitert. Die vollständige Liste steht in `NOTICE`
(Apache-Lizenz, Abschnitt 4 b); hier die Punkte, die für den Betrieb zählen.

### Behoben — drei stille Falschaussagen

**Die PHP-Seite hatte die Parser-Korrekturen aus 1.2.0 nie bekommen.**
`bl_common.py` beschreibt in zwei ausführlichen Kommentaren, welche zwei Fehler
des Konfigurationslesers behoben wurden. Behoben wurden sie nur in Python.
Gemessen an einem Klick auf *Speichern*, ohne irgendetwas zu ändern:

    VORHER   tag1=AA:BB:CC:DD:EE:FF
             tag2=11:22:33:44:55:66|1|Schluessel | Justin

    NACHHER  tag1=11:22:33:44:55:66|1|Schluessel

Ein Tag gelöscht, einer umbenannt. Beide Leser werden jetzt im Reiter *Test* an
einer Reihe von Prüffällen gegeneinander gehalten — eine Prüfung, die rot wird,
sobald sie wieder auseinanderlaufen.

**`last_seen` sprang nach zehn Minuten auf −1.** Gemessen an der echten
Auswertung des Dienstes:

| zuletzt gesehen vor | present | last_seen (1.2.10) | last_seen (1.3.0) |
|---|---|---|---|
| 599 s | 0 | 599 | 599 |
| 601 s | 0 | **−1** | 601 |

−1 ist in der eigenen Themenliste als „nie gesehen" dokumentiert. Ursache:
`einlesen()` ließ auch die Sichtungen **konfigurierter** Tags nach zehn Minuten
verfallen. Sie verfallen nicht mehr, und zusätzlich gibt es `last_seen_ts` —
einen echten Zeitstempel. MQTT ist ein Push-Weg; dort ist das Alter beim Senden
immer null, die Gegenseite soll rechnen.

**Zurückbehaltene Themen entfernter Tags blieben für immer stehen.** Wer einen
Anhänger austauschte, hatte danach dauerhaft `…/present=1` im Broker — in
Loxone nicht von einer echten Anwesenheit zu unterscheiden. Sie werden jetzt
mit leerer Nutzlast gelöscht.

### Behoben — Betrieb

* **`preupgrade.sh` fand den laufenden Dienst ohne PID-Datei nie.** Das
  Suchmuster hieß `[b]le_scanner.py`, der Dienst heißt `ble_scanner_ng.py`;
  gemessen null Treffer. Gesucht wird jetzt argumentweise über `/proc`.
* **Nach einem Update startete den Dienst niemand wieder.** `postupgrade.sh`
  tut es jetzt — aber nur, wenn er vorher lief.
* **Der Aufräumer entkoppelte fremde Bluetooth-Geräte.** `RemoveDevice`
  löscht bei einem gekoppelten Gerät die Kopplung; eine fremde Tastatur verlor
  sie lautlos. `Paired`, `Trusted` und `Connected` werden jetzt verschont.
* **Der HTTP-Weg verwarf Zustandswechsel endgültig**, wenn der Miniserver
  gerade gesperrt war. Jetzt wird der Sollwert gemerkt und wiederholt — und er
  trägt dieselben Werte wie MQTT.
* **Das Protokoll wuchs unbegrenzt auf einer Ramdisk** und wurde von zwei
  Schreibern zugleich gefüllt.
* **Die Fassungsnummer stand an drei Stellen verschieden** (1.2.10 / 1.2.9 /
  1.2.0). Sie steht jetzt an einer: `postinstall.sh` schreibt sie nach
  `fassung.txt`, beide Seiten lesen von dort.
* **Zeitrechnung auf die monotone Uhr umgestellt.** Auf einem Pi ohne
  Echtzeituhr springt die Uhr beim ersten NTP-Abgleich — rückwärts wurde
  dadurch jedes je gesehene Gerät als anwesend gemeldet.
* **`uninstall/uninstall`** riet einen falschen Ordnernamen und ließ die
  Zweitschrift der Konfiguration liegen. Die ist eine Anwesenheitsliste des
  Haushalts, und eine spätere Neuinstallation holte sie ungefragt zurück.

### Neu — ruhigere Anwesenheit

* **Ereignisgesteuerter Betrieb.** BlueZ meldet jede Änderung über
  `PropertiesChanged`, statt dass alle paar Sekunden das gesamte
  Objektverzeichnis abgefragt wird. Der Dienst sieht damit **jedes**
  Werbepaket statt einer Stichprobe je Runde — für eine Mittelung ist das der
  Unterschied zwischen brauchbar und nicht. `python3-gi` stand seit jeher in
  `dpkg/apt` und wurde nie benutzt; jetzt trägt es diesen Betrieb. Fehlt es,
  fällt der Dienst auf den Abfragebetrieb zurück und sagt es im Protokoll.
* **Glättung und Hysterese.** Median plus gleitendes Mittel statt des zuletzt
  empfangenen Wertes; die Signalstufe wechselt erst bei einer Überschreitung um
  3 dB. Ein Anhänger, der genau auf der Schwelle liegt, erzeugt damit keine
  Flanke mehr in jeder Runde.
* **Ankunfts-Entprellung und Mindest-Signalstärke.** Bis 1.2.10 war die Logik
  unsymmetrisch: beim Gehen 30 Sekunden Geduld, beim Kommen genügte **ein**
  Paket beliebiger Stärke. Beides ist jetzt einstellbar, ab Werk neutral.
* **Wachhund.** Erkennt, wenn gar nichts mehr ankommt, und setzt in Stufen
  Suche und Adapter neu auf. Das ist der häufigste Dauerbetriebsfehler dieser
  Geräteklasse — und die Prüfung im Reiter *Test*, die davor warnen sollte,
  konnte bis 1.2.10 gar nicht ansprechen.

### Neu — mehr als anwesend/abwesend

* **Adresstyp je Gerät**: *fest*, *statisch zufällig* oder *wechselt*. Der
  häufigste Anwenderfehler — das Telefon als Tag — wird dort abgefangen, wo er
  entsteht: in der Fundliste.
* **Werbedaten dekodieren**: iBeacon, Eddystone (UID/URL/TLM), ATC/pvvx,
  RuuviTag und — seit 1.3.13 — MiBeacon (Xiaomi/Mijia, `0xFE95`). Ein
  Xiaomi-Thermometer `MJ_HT_V1` liefert damit Temperatur und Luftfeuchte je
  Raum, ohne WLAN und ohne Cloud, und **ab Werk**: die freie Firmware ist nur
  noch für die neueren, verschlüsselt sendenden Geräte nötig. Jede Dekodierung
  prüft Länge und Plausibilität; passt etwas nicht, wird **nichts**
  veröffentlicht. Wohin die Werte in Loxone gehen, steht im Reiter
  *Einbindung in Loxone* und weiter unten unter „Messwerte in Loxone".
* **Entfernungsschätzung** in Metern, mit einem Kalibrierknopf im Reiter *Test*.
* **Batteriestand** aus Eddystone-TLM und RuuviTag ohne Verbindung, sonst je
  Tag einschaltbar über GATT (ab Werk aus — der Scan steht dabei still, und
  manche Schlüsselfinder piepen).
* **Verlauf** von Kommen und Gehen mit eigenem Reiter. Daraus nennt das Plugin
  eine Zahl für *Abwesend nach*, statt sie raten zu lassen.
* **Einstellungen je Tag**, **Themen-Alias** (entkoppelt die
  Loxone-Konfiguration von der Hardware) und **Personen**: mehrere Tags, ein
  Mensch, und `person/<Name>/present` ist das ODER darüber.
* **Mehrere Scanner**: eigener Themenzweig je Scanner und Raumzuordnung mit
  Hysterese und Ausgleichswert.
* **Herzschlag**: `server/ts` kommt höchstens alle 30 s (seit 1.3.20),
  `server/ok` und `server/adapter_ok` sagen, ob der Dienst wirklich arbeitet. Ohne einen
  solchen Zeitstempel sieht ein toter Dienst in Loxone genauso aus wie ein
  ruhiges Haus.

### Neu — Oberfläche

Sechs Reiter statt vier: *Einstellungen*, **MQTT**, *Einbindung in Loxone*,
**Verlauf**, *Test*, *Logdateien*. MQTT hat einen eigenen Reiter mit eigenem
Speicher-Handler; Beanstandungen werden gesammelt und angezeigt, statt Eingaben
stillschweigend auf die Vorgabe zurückzubiegen; die Statuskacheln erneuern sich
selbst; Tags lassen sich mit einem Haken entfernen; der Suchlauf wirft die
getippten Zeilen nicht mehr weg.

Der Reiter *Test* hat eine **Selbstprüfung**: je Zeile eine Frage mit Haken,
Kreuz oder Strich. Ein Strich ist kein Haken — was nicht gemessen werden
konnte, steht als Strich da.

## Einbindung in Loxone

Der Reiter *Einbindung in Loxone* führt Schritt für Schritt hin: Tags eintragen, Abo, Vorlage, und in
Schritt 7 drei fertig verbundene Seiten mit Anleitung, Tabelle und Bild – „BLE-Scanner NG“ (Ausfall und
Anwesenheit je Person), „BLE-Scanner NG Tags“ (ein Anhänger im Detail, WLAN-Kopplung) und „BLE-Scanner NG
Messwerte“ (Thermometer). Die Bausteine stehen fertig verbunden im
[LoxBerry-Plugins Musterprojekt](https://github.com/timanders22/LoxBerry-Plugins-Musterprojekt),
einer gemeinsamen Projektdatei mit allen Plugin-Seiten und Vorlagen.

## MQTT-Themen

Je Tag unter `<Präfix>/<T>/`, wobei `<T>` die Adresse ohne Trennzeichen oder
der eingetragene Alias ist:

| Thema | Art | Bedeutung |
|---|---|---|
| `present` | digital | Tag in Reichweite |
| `rssi` | analog | Signalstärke in dBm, −255 wenn außer Reichweite |
| `rssi_avg` | analog | geglättete Signalstärke |
| `level` | analog | 3 nah, 2 mittel, 1 schwach, 0 weg |
| `last_seen` | analog | Sekunden seit der letzten Sichtung |
| `last_seen_ts` | analog | Zeitstempel der letzten Sichtung |
| `present_since` | analog | Zeitstempel des letzten Wechsels |
| `name` | Text | Bezeichnung des Tags |

Auf Wunsch dazu `distance`, `battery`, `battery_ts`, `raum`, `raum_seit` und
`sensor/<Wert>`.

Allgemein: `server/online`, `server/ok`, `server/ts`, `server/adapter_ok`,
`server/letzte_sichtung`, `server/version`, `server/scanner`,
`summary/present`, `summary/tags`, `summary/tags_gesamt`, `summary/names`,
`person/<Name>/present` und `person/<Name>/last_seen_ts` (wie `last_seen_ts`
je Tag: beim Wechsel der Anwesenheit sofort, sonst höchstens alle 60 s).

Nie zurückbehalten sind die Messwerte (`rssi`, `rssi_avg`, `distance`,
`last_seen`, `sensor/…`), das Lebenszeichen `server/ts`, `summary/names` und —
seit 1.3.19 — `server/ok` und `server/adapter_ok`. `server/online` ist der
Letzte Wille: zurückbehalten, `1` bei jeder Anmeldung, `0` setzt der Broker; die
Deinstallation räumt es ab. Die Tabelle steht im Reiter *MQTT*.

## Anwesenheit mit dem WLAN-Scanner (ab Werk aus)

Im Reiter *Einstellungen*, Abschnitt „Anwesenheit mit dem WLAN-Scanner“, lässt
sich je Person die Anwesenheit aus diesem Plugin mit der aus dem Plugin
**WiFi-Scanner NG** zusammenführen. Ab Werk ist das aus; eine eingerichtete
Anlage sendet nach dem Update nichts Neues.

* **Quelle:** nur die MQTT-Themen des WiFi-Scanners, nie seine Dateien:
  `wifi_ng/<Name>` (0/1, retained), das Lebenszeichen `wifi_ng/status/ts` und
  `wifi_ng/status/ok` (je Lauf, ohne Retain) und `wifi_ng/status/interval`
  (Takt in Minuten). Belegt in WiFi-Scanner NG 3.2.9, `bin/check.pl` und
  `bin/mqtt_listener.pl`. Der WiFi-Scanner sendet nur dann über MQTT, wenn dort
  **UDP ausgeschaltet** ist.
* **Einstellung:** der Haken „Anwesenheit mit dem WLAN-Scanner zusammenführen“
  und die Zuordnung `WLAN-Name=Person, …` – links der Name, unter dem der
  WiFi-Scanner die Person sendet, rechts der Name aus der Zusatzangabe
  *Person* der Tags.
* **Gesendet** je Zuordnung, beide retained:
  `person/<Person>/anwesend_gesamt` – 1, wenn eine Quelle „da“ sagt; 0, wenn
  beide „weg“ sagen; `-` ohne Aussage – und `person/<Person>/quelle` – `ble`,
  `wlan`, `ble+wlan` oder `-`; seit 1.3.38 auch `empfaenger` bzw.
  `empfaenger+wlan`, wenn die Person nur über Raum-Empfänger anwesend ist
  (Schalter „Raum-Empfänger halten den Anhänger anwesend“).
* **Schweigt der WiFi-Scanner** (kein Lebenszeichen seit dreimal seinem Takt,
  mindestens 3 Minuten, oder `status/ok` ungleich 1), zählt nur BLE; der Reiter
  *Test* sagt es in einer eigenen Zeile. Ein zurückbehaltenes Lebenszeichen
  aus einer älteren WiFi-Scanner-Fassung zählt nicht als Lebenszeichen.
* **Abschalten** oder eine Person aus der Zuordnung nehmen: der Dienst räumt
  ihre beiden Themen am Broker ab (mit Nachlesen); die Deinstallation ebenso.

## Dateien

| Datei | Zweck |
|---|---|
| `bin/ble_scanner_ng.py` | Dienst: Scan, Auswertung, MQTT, HTTP |
| `bin/bl_common.py` | Pfade, Konfiguration, BlueZ-Zugriff |
| `bin/bl_beacon.py` | Werbedaten dekodieren, mit eigener Eichung |
| `bin/bl_discover.py` | Gerätesuche für die Oberfläche |
| `bin/bl_selbsttest.py` | Selbstprüfung der Python-Seite |
| `bin/bl_lesen.py` | Konfigurationsleser von außen abfragbar |
| `webfrontend/htmlauth/index.php` | Oberfläche, sechs Reiter |
| `webfrontend/htmlauth/bl_lib.php` | Konfiguration, Themen, Loxone-Vorlage |
| `webfrontend/htmlauth/bl_test.php` | Selbstprüfung und Aktionen |
| `webfrontend/htmlauth/bl_live.php` | Zustandsdatei als JSON (angemeldet) |
| `config/ble_scanner_ng.cfg` | Konfiguration |
| `postroot.sh` | läuft als root; legt den Bluetooth-Helfer in `/usr/local/sbin` ab |
| `sudoers/sudoers` | sudo-Regel auf genau diesen Helfer, ohne Argumente |

Beide Sprachdateien werden direkt gepflegt; jeder Schlüssel steht in beiden.

## Voraussetzungen

- LoxBerry ab 3.0.0
- Ein Bluetooth-Adapter mit BLE-Unterstützung. Beim Raspberry Pi 3, 4 und 5 ist er eingebaut — er kann aber abgeschaltet sein (DietPi tut das bei der Einrichtung). Der Reiter *Test* sagt, welcher der beiden Fälle vorliegt, und hat einen Knopf zum Einschalten.
- Das MQTT-Gateway ist seit LoxBerry 3 Bestandteil des Systems (System →
  MQTT Gateway) und muss auf Autostart stehen

## Bekannte Grenze

Mobiltelefone, Uhren und Kopfhörer wechseln ihre Bluetooth-Adresse regelmäßig
und taugen deshalb nicht zur Anwesenheitserkennung. Seit 1.3.0 muss man das
nicht mehr ausprobieren: die Fundliste sagt es. Wer ein Telefon trotzdem
einbinden will, lässt es als iBeacon werben und trägt die Kennung
`ib:UUID:major:minor` ein — die bleibt stabil.

## Was nicht am Gerät gemessen ist

Ehrlichkeitshalber, weil es den Umgang mit Fehlerberichten erleichtert.
**Seit 1.3.13 ist ein Teil davon erledigt:** am 13.09.2026 lief diese Linie zum
ersten Mal an einem LoxBerry mit eingeschaltetem Bluetooth. Gemessen wurden der
Suchlauf (sieben Geräte), die Adapterlage und der MiBeacon-Dekoder an einem
echten LYWSDCGQ/01ZM, an **zwei** verschiedenen Satzarten.

Offen bleibt:

* wie dicht `PropertiesChanged` tatsächlich feuert (davon hängt die Breite des
  Glättungsfensters ab; mit `dbus-monitor` zu messen),
* ob `org.bluez.Battery1` in der BlueZ-Fassung des LoxBerry aktiv ist — dafür
  fehlt ein verbindungsfähiges Gerät mit Batteriedienst,
* die Anordnung der ATC/pvvx- und RuuviTag-Nutzdaten an einem echten Sensor;
  diese drei Dekoder sind weiter nur gegen ihre Formatbeschreibung geprüft,
* ob ein verschlüsseltes MiBeacon-Paket richtig als solches erkannt wird —
  geprüft ist das an einem **gebauten** Paket, nicht an einem gebundenen Gerät.

Die Selbstprüfung im Reiter *Test* führt diese Punkte als Strich, nicht als
Haken.

## Herkunft und Pflege

Grundlage ist das Plugin **BLE-Scanner** von **Christian Woerstenfeld**,
Version 2021.2.3, Apache-Lizenz 2.0
([Woersty/LoxBerry-Plugin-BLE-Scanner](https://github.com/Woersty/LoxBerry-Plugin-BLE-Scanner)).
Die dort beschriebene Bedienung gilt für das Original, nicht für diese Fassung.

**Die urheberrechtliche Nennung bleibt bei ihm** und steht dort, wo die
Apache-Lizenz sie verlangt: in `NOTICE` (samt Liste der Änderungen nach
Abschnitt 4 b), hier im README, in der Hilfeseite und im Kopf der
Python-Dateien.

**Maintainer dieser Fortführung:** [timanders22](https://github.com/timanders22).
Fehlermeldungen und Wünsche bitte als Issue in **diesem** Repository.

## Lizenz

Apache-Lizenz 2.0, wie das Ausgangsprojekt.
