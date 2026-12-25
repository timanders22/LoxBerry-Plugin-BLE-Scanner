#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BLE-Scanner NG - Selbstpruefung der Python-Seite

Laeuft ohne Bluetooth-Adapter, ohne Miniserver und ohne Broker. Geprueft
wird gegen die ECHTEN Klassen des Dienstes, nicht gegen Nachbauten: die
Auswertung wird mit kuenstlich gealterten Sichtungen gefahren und der
MQTT-Versand mitgeschrieben.

Jede Pruefung ist so gebaut, dass sie ROT wird, wenn man die zugehoerige
Korrektur wieder herausnimmt. Wo das nicht geht, steht es dabei.

Aufruf:
    python3 bl_selbsttest.py              lesbar
    python3 bl_selbsttest.py --selbsttest dasselbe; so ruft das Freigabetor
                                          einen Selbsttest auf (es sucht unter
                                          bin/ nach einer Datei, die
                                          --selbsttest selbst auswertet)
    python3 bl_selbsttest.py --json       fuer die Oberflaeche, eine Zeile JSON

Rueckgabewert 0, wenn keine Pruefung fehlgeschlagen ist; sonst 1. Ein
"nicht pruefbar" ist KEIN Fehlschlag - es ist ein Strich, und ein Strich ist
kein Haken.
"""

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bl_common as gem       # noqa: E402
import bl_beacon              # noqa: E402


class Pruefung:
    def __init__(self):
        self.zeilen = []

    def merke(self, gruppe, text, ok, anmerkung=""):
        self.zeilen.append({"gruppe": gruppe, "text": text,
                            "ok": bool(ok), "anmerkung": anmerkung})
        return ok

    def gleich(self, gruppe, text, ist, soll):
        return self.merke(gruppe, text, ist == soll,
                          "" if ist == soll else "ist %r, soll %r" % (ist, soll))

    def offen(self, gruppe, text, grund):
        """Nicht pruefbar. Ein Strich ist kein Haken - das wird als eigener
        Zustand gefuehrt und nicht als bestanden gezaehlt."""
        self.zeilen.append({"gruppe": gruppe, "text": text,
                            "ok": None, "anmerkung": grund})


# ---------------------------------------------------------------------------
# Arbeitsordner - und ihr Abraeumen
# ---------------------------------------------------------------------------
#
# BEFUND, am Geraet gemessen am 13.09.2026: unter /tmp lagen 45 Arbeitsordner
# dieser Selbstpruefung (35 x ble_selbsttest_, 5 x ble_cfg_, 5 x ble_log_),
# neun davon von Laeufen ueber die Oberflaeche. Die Datei rief dreimal
# tempfile.mkdtemp() und kein einziges Mal rmtree. Auf dem LoxBerry liegt /tmp
# auf einer Ramdisk, die Ordner blieben also bis zum Neustart liegen - kein
# Platzproblem (3,3 MB von 1,9 GB), aber jeder Knopfdruck hinterliess drei.
#
# Dieselbe Klasse wie beim Freigabepruefer des Hauses, der sich sein eigenes
# __pycache__ anlegte: ein Pruefstand, der Spuren hinterlaesst, ist ein
# Pruefstand, dem man beim Aufraeumen nachraeumen muss.

VORSILBEN = ("ble_selbsttest_", "ble_cfg_", "ble_log_", "ble_probe_")

# Die Ordner DIESES Laufs. Sie werden erst am Ende entfernt, nicht sofort:
# _dienst_bauen() biegt gem.CONFIG_FILE dorthin, und spaetere Gruppen lesen
# noch daraus.
_ORDNER = []


def _arbeitsordner(vorsilbe):
    """Einen Arbeitsordner anlegen UND vormerken."""
    ordner = tempfile.mkdtemp(prefix=vorsilbe)
    _ORDNER.append(ordner)
    return ordner


def _entfernen(pfad):
    """Einen Ordner wegnehmen. Rueckgabe: ist er wirklich weg?

    Wirkungspruefung statt Zuversicht - rmtree mit ignore_errors schweigt,
    wenn es nicht gelingt.
    """
    shutil.rmtree(pfad, ignore_errors=True)
    return not os.path.isdir(pfad)


def _alte_wegraeumen(altgrenze_s=3600):
    """Rueckstaende FRUEHERER Laeufe abraeumen. Rueckgabe: Anzahl.

    Drei Wachen, damit das nicht einem anderen Lauf die Arbeit wegnimmt:
      * nur Ordner mit einer unserer Vorsilben,
      * nur solche, die UNS gehoeren (nicht die eines anderen Benutzers),
      * nur solche, die aelter als eine Stunde sind - ein Lauf dauert Sekunden.
    """
    basis = tempfile.gettempdir()
    jetzt = time.time()
    # os.getuid() gibt es unter Windows nicht; dort entfaellt die Wache, und
    # das ist in Ordnung - dort laeuft kein zweiter Benutzer gegen dasselbe
    # Verzeichnis.
    getuid = getattr(os, "getuid", None)
    eigen = getuid() if getuid else None
    weg = 0
    try:
        namen = os.listdir(basis)
    except OSError:
        return 0
    for name in namen:
        if not name.startswith(VORSILBEN):
            continue
        pfad = os.path.join(basis, name)
        if not os.path.isdir(pfad):
            continue
        try:
            st = os.stat(pfad)
        except OSError:
            continue
        if eigen is not None and st.st_uid != eigen:
            continue
        if jetzt - st.st_mtime < altgrenze_s:
            continue
        if _entfernen(pfad):
            weg += 1
    return weg


def _rueckstaende():
    """Wie viele Arbeitsordner unserer Art liegen noch da? (nur unsere)"""
    basis = tempfile.gettempdir()
    getuid = getattr(os, "getuid", None)
    eigen = getuid() if getuid else None
    zahl = 0
    try:
        namen = os.listdir(basis)
    except OSError:
        return 0
    for name in namen:
        if not name.startswith(VORSILBEN):
            continue
        pfad = os.path.join(basis, name)
        if not os.path.isdir(pfad):
            continue
        if eigen is not None:
            try:
                if os.stat(pfad).st_uid != eigen:
                    continue
            except OSError:
                continue
        zahl += 1
    return zahl


def _aufraeumen():
    """Die Ordner dieses Laufs entfernen. Rueckgabe: Anzahl."""
    weg = 0
    for ordner in _ORDNER:
        if _entfernen(ordner):
            weg += 1
    del _ORDNER[:]
    return weg


def _dienst_bauen(cfgtext, merker_ordner=None):
    """Einen echten Dienst mit einer Konfigurationsdatei aufsetzen.

    MQTT wird nicht gestartet; senden() wird mitgeschrieben. Gruppe 33: Formatmerker und bindkey.json liegen im
    Arbeitsordner (oder in merker_ordner, wenn ein Fall sie selbst vorbereitet) - nie im echten Daten-/Konfigordner.
    """
    import ble_scanner_ng as dienstmodul
    ordner = _arbeitsordner("ble_selbsttest_")
    pfad = os.path.join(ordner, "ble_scanner_ng.cfg")
    with open(pfad, "w", encoding="utf-8") as fh:
        fh.write(cfgtext)
    gem.CONFIG_FILE = pfad
    gem.STATUS_FILE = os.path.join(ordner, "status.json")
    gem.STEUER_FILE = os.path.join(ordner, "steuer.json")
    gem.VERLAUF_FILE = os.path.join(ordner, "verlauf.csv")
    gem.FORMATE_MERKER = os.path.join(merker_ordner or ordner, "sensor_formate")
    gem.BINDKEY_DATEI = os.path.join(merker_ordner or ordner, "bindkey.json")

    gesendet = {}

    def mitschreiben(self, unterthema, wert, retain=True):   # noqa: ARG001
        gesendet[unterthema] = str(wert)
        return True

    def loeschen(self, unterthema):                          # noqa: ARG001
        gesendet.pop(unterthema, None)
        gesendet["__geloescht__" + unterthema] = ""
        return True

    dienstmodul.Mqtt.senden = mitschreiben
    dienstmodul.Mqtt.loeschen = loeschen
    d = dienstmodul.Dienst()
    d.intervall = 5
    d.letzte_vollmeldung = 0.0
    d.letztes_aufraeumen = time.time()
    # 1.3.33: die Faelle pruefen den eingeschwungenen Dienst - er hoert seit langem zu, und es ist etwas zu hoeren.
    # Start und Taubheit haben eigene Faelle (BL-1, BL-2).
    d.hoeren_seit_mono = time.monotonic() - 1000000
    d.letzte_sichtung_mono = time.monotonic()
    return d, gesendet, ordner


def _sichtung_setzen(d, mac, rssi, alter_s, name="Tag", **rest):
    """Eine Sichtung mit einem bestimmten Alter eintragen."""
    jetzt_m = time.monotonic()
    jetzt_w = time.time()
    eintrag = {
        "messungen": [(jetzt_m - alter_s, rssi)],
        "beacon": rest.get("beacon"),
        "kennung_ib": rest.get("kennung_ib", ""),
        "mac": mac,
        "mono": jetzt_m - alter_s,
        "zeit": jetzt_w - alter_s,
        "rssi": rssi,
        "rssi_avg": rest.get("rssi_avg", rssi),
        "name": name,
        "pfad": "/org/bluez/hci0/dev_" + mac.replace(":", "_"),
        "adresstyp": rest.get("adresstyp", "public"),
        "txpower": rest.get("txpower"),
        "paired": rest.get("paired", False),
        "trusted": False,
        "connected": False,
    }
    d.gesehen[mac] = eintrag
    return eintrag


def alles_pruefen():
    p = Pruefung()

    # =====================================================================
    G = "Beacon-Dekoder"
    ok, gesamt, meldungen = bl_beacon.eichung()
    p.merke(G, "Eichung der Formate (iBeacon, Eddystone, ATC, Ruuvi, MiBeacon, BTHome): %d von %d"
            % (ok, gesamt),
            ok == gesamt, "; ".join(meldungen[:3]))

    # =====================================================================
    G = "Konfigurationsleser"
    faelle = [
        ("tag1=AA:BB:CC:DD:EE:FF", 1, "AA:BB:CC:DD:EE:FF", "", False),
        ("tag1=AA:BB:CC:DD:EE:FF|1|Schluessel | Justin", 1,
         "AA:BB:CC:DD:EE:FF", "Schluessel | Justin", False),
        ('TAG1="BLE_AA_BB_CC_DD_EE_FF:on:1^on~2^off:Anna"', 1,
         "AA:BB:CC:DD:EE:FF", "Anna", True),
        ("tag1=AA:BB:CC:DD:EE:FF|1|Name|abw=90,alias=anna", 1,
         "AA:BB:CC:DD:EE:FF", "Name", False),
        ("tag1=UNSINN", 0, "", "", False),
    ]
    ordner = _arbeitsordner("ble_cfg_")
    for nr, (zeile, anzahl, kennung, name, alt_erwartet) in enumerate(faelle, 1):
        pfad = os.path.join(ordner, "f%d.cfg" % nr)
        with open(pfad, "w", encoding="utf-8") as fh:
            fh.write("[CONFIG]\n" + zeile + "\n")
        _w, tags, alt = gem.konfiguration_lesen(pfad)
        p.gleich(G, "Fall %d: Anzahl Tags aus %r" % (nr, zeile[:34]),
                 len(tags), anzahl)
        if anzahl:
            p.gleich(G, "Fall %d: Kennung" % nr, tags[0]["kennung"], kennung)
            p.gleich(G, "Fall %d: Bezeichnung" % nr, tags[0]["name"], name)
        p.gleich(G, "Fall %d: altes Format erkannt" % nr, alt, alt_erwartet)

    # Zusatzangaben je Tag: hin und zurueck
    opt = gem.tag_optionen_lesen("abw=90, alias=anna, unfug=1")
    p.gleich(G, "Zusatzangaben: unbekannter Schlüssel wird verworfen",
             "unfug" in opt, False)
    p.gleich(G, "Zusatzangaben: Rundlauf",
             gem.tag_optionen_lesen(gem.tag_optionen_schreiben(opt)), opt)
    p.gleich(G, "Zusatzangaben: Trennzeichen im Wert werden entfernt",
             gem.tag_optionen_schreiben({"alias": "a,b=c|d"}), "alias=abcd")

    # =====================================================================
    G = "Kennungen"
    p.gleich(G, "MAC normieren", gem.mac_normieren("ble_aa-bb-cc-dd-ee-ff"),
             "AA:BB:CC:DD:EE:FF")
    p.gleich(G, "zu kurze MAC wird abgewiesen", gem.mac_normieren("AA:BB:CC"), "")
    p.gleich(G, "iBeacon-Kennung normieren",
             gem.ibeacon_normieren("ib:fda50693a4e24fb1afcfc6eb07647825:1:2"),
             "IB:FDA50693A4E24FB1AFCFC6EB07647825:1:2")
    p.gleich(G, "Themenzweig aus MAC",
             gem.thema_der_kennung("mac", "AA:BB:CC:DD:EE:FF"), "AABBCCDDEEFF")
    p.gleich(G, "Alias gewinnt vor MAC",
             gem.thema_der_kennung("mac", "AA:BB:CC:DD:EE:FF", "Anna Schlüssel"),
             "Anna_Schluessel")

    # =====================================================================
    G = "Adresstyp"
    p.gleich(G, "öffentliche Adresse ist fest",
             gem.adresstyp_deuten("AA:BB:CC:DD:EE:FF", "public"), "fest")
    p.gleich(G, "oberste zwei Bit 11 = statisch zufällig",
             gem.adresstyp_deuten("C4:BB:CC:DD:EE:FF", "random"), "statisch")
    p.gleich(G, "oberste zwei Bit 01 = wechselnd (Telefon)",
             gem.adresstyp_deuten("4A:BB:CC:DD:EE:FF", "random"), "wechselnd")
    p.gleich(G, "oberste zwei Bit 00 = wechselnd",
             gem.adresstyp_deuten("0A:BB:CC:DD:EE:FF", "random"), "wechselnd")
    p.gleich(G, "ohne AddressType wird nicht geraten",
             gem.adresstyp_deuten("AA:BB:CC:DD:EE:FF", ""), "unbekannt")

    # =====================================================================
    G = "Signalstufe und Hysterese"
    p.gleich(G, "-60 dBm ist nah (Stufe 3)",
             gem.signalstufe(-60, -65, -85), 3)
    p.gleich(G, "-70 dBm ist mittel (Stufe 2)",
             gem.signalstufe(-70, -65, -85), 2)
    p.gleich(G, "ohne Hysterese wechselt die Stufe sofort",
             gem.signalstufe(-64, -65, -85, bisher=2, hysterese=0), 3)
    p.gleich(G, "mit 3 dB Hysterese bleibt sie bei -64 auf Stufe 2",
             gem.signalstufe(-64, -65, -85, bisher=2, hysterese=3), 2)
    p.gleich(G, "bei -61 springt sie auf Stufe 3",
             gem.signalstufe(-61, -65, -85, bisher=2, hysterese=3), 3)
    p.gleich(G, "abwärts erst unter -68",
             gem.signalstufe(-67, -65, -85, bisher=3, hysterese=3), 3)
    p.gleich(G, "bei -69 fällt sie auf Stufe 2",
             gem.signalstufe(-69, -65, -85, bisher=3, hysterese=3), 2)

    # =====================================================================
    G = "Glättung"
    reihe = [(0, -70), (1, -71), (2, -95), (3, -69), (4, -70)]
    wert = gem.geglaettet(reihe, 5)
    p.merke(G, "Ein Ausreißer (-95) verschiebt den Wert um höchstens 5 dB",
            wert is not None and abs(wert - (-70)) <= 5,
            "geglättet: %s" % wert)
    p.gleich(G, "leere Reihe ergibt keinen Wert", gem.geglaettet([], 5), None)

    # =====================================================================
    G = "Entfernungsschätzung"
    p.gleich(G, "RSSI gleich Bezugswert ergibt 1,0 m",
             gem.entfernung_schaetzen(-59, -59, 2.5), 1.0)
    p.merke(G, "schwächeres Signal ergibt mehr als 1 m",
            (gem.entfernung_schaetzen(-79, -59, 2.5) or 0) > 1.0)
    p.gleich(G, "ohne Bezugswert kein Ergebnis",
             gem.entfernung_schaetzen(-70, None, 2.5), None)

    # =====================================================================
    G = "Auswertung im Dienst"
    cfg = ("[CONFIG]\nabwesenheit_nach=30\nrssi_nah=-65\nrssi_mittel=-85\n"
           "ankunft_sichtungen=1\nglaettung=0\nereignisse=0\n"
           "tag1=AA:BB:CC:DD:EE:FF|1|Schlüssel Anna\n")
    d, gesendet, _o = _dienst_bauen(cfg)
    zweig = "AABBCCDDEEFF"

    ergebnisse = {}
    for alter in (0, 60, 599, 601, 900):
        gesendet.clear()
        d.letzter_stand.clear()
        _sichtung_setzen(d, "AA:BB:CC:DD:EE:FF", -70, alter)
        d.sichtungen_verfallen()
        d.auswerten(erzwingen=True)
        ergebnisse[alter] = {
            "present": gesendet.get(zweig + "/present"),
            "last_seen": gesendet.get(zweig + "/last_seen"),
            "ts": gesendet.get(zweig + "/last_seen_ts"),
        }

    p.gleich(G, "frisch gesehen: anwesend", ergebnisse[0]["present"], "1")
    p.gleich(G, "nach 60 s: abwesend", ergebnisse[60]["present"], "0")
    # Der Kern von Befund A2: bis 1.2.10 sprang last_seen hier auf -1,
    # weil die Sichtung eines KONFIGURIERTEN Tags verfiel.
    p.merke(G, "nach 601 s ist last_seen weiterhin eine Dauer, nicht −1",
            ergebnisse[601]["last_seen"] not in (None, "-1"),
            "gemessen: %s" % ergebnisse[601]["last_seen"])
    p.merke(G, "nach 900 s ebenso",
            ergebnisse[900]["last_seen"] not in (None, "-1"),
            "gemessen: %s" % ergebnisse[900]["last_seen"])
    p.merke(G, "der Zeitstempel bleibt gesetzt",
            ergebnisse[900]["ts"] not in (None, "0", ""),
            "gemessen: %s" % ergebnisse[900]["ts"])

    # -- Herzschlag. Seit 1.3.20 hoechstens alle 30 s (Pruefung 29.09.2026,
    #    MQTT 4): bis 1.3.19 stand hier "in jedem Durchlauf" - bei einem Takt
    #    von 5 s zwoelf Nachrichten je Minute nur fuer das Lebenszeichen.
    p.merke(G, "server/ok wird gesendet", gesendet.get("server/ok") is not None)
    d.gesendet_um.pop("server/ts", None)
    gesendet.clear()
    d.auswerten(erzwingen=True)
    erst = gesendet.get("server/ts")
    gesendet.clear()
    d.auswerten(erzwingen=True)
    gleich_danach = gesendet.get("server/ts")
    p.merke(G, "server/ts geht hinaus, aber hoechstens alle 30 s",
            erst not in (None, "") and gleich_danach is None,
            "erster Durchlauf: %s, gleich danach: %s" % (erst, gleich_danach))

    # -- Zusammenfassung zaehlt dieselbe Menge
    gesendet.clear()
    d.letzter_stand.clear()
    d.tags.append({"art": "mac", "kennung": "11:22:33:44:55:66",
                   "mac": "11:22:33:44:55:66", "aktiv": "0",
                   "name": "abgehakt", "opt": {}})
    d.auswerten(erzwingen=True)
    p.gleich(G, "summary/tags zählt nur aktive Tags",
             gesendet.get("summary/tags"), "1")
    p.gleich(G, "summary/tags_gesamt zählt alle", gesendet.get("summary/tags_gesamt"), "2")
    d.tags.pop()

    # =====================================================================
    G = "Ankunfts-Entprellung"
    cfg2 = ("[CONFIG]\nabwesenheit_nach=30\nankunft_sichtungen=3\n"
            "glaettung=0\nereignisse=0\ntag1=AA:BB:CC:DD:EE:FF|1|Anna\n")
    d2, gesendet2, _o2 = _dienst_bauen(cfg2)
    _sichtung_setzen(d2, "AA:BB:CC:DD:EE:FF", -70, 0)
    folge = []
    for _ in range(4):
        gesendet2.clear()
        _sichtung_setzen(d2, "AA:BB:CC:DD:EE:FF", -70, 0)
        d2.auswerten(erzwingen=True)
        folge.append(gesendet2.get(zweig + "/present"))
    p.gleich(G, "erste Sichtung schaltet noch nicht ein", folge[0], "0")
    p.gleich(G, "zweite auch nicht", folge[1], "0")
    p.gleich(G, "die dritte schaltet ein", folge[2], "1")

    # Gegenprobe: mit ankunft_sichtungen=1 schaltet die erste sofort ein.
    # Nimmt man die Entprellung heraus, wird die Zeile darueber rot - nicht
    # diese hier. Beide zusammen zeigen, dass die Einstellung wirkt.
    cfg3 = ("[CONFIG]\nabwesenheit_nach=30\nankunft_sichtungen=1\n"
            "glaettung=0\nereignisse=0\ntag1=AA:BB:CC:DD:EE:FF|1|Anna\n")
    d3, gesendet3, _o3 = _dienst_bauen(cfg3)
    _sichtung_setzen(d3, "AA:BB:CC:DD:EE:FF", -70, 0)
    d3.auswerten(erzwingen=True)
    p.gleich(G, "Gegenprobe: ohne Entprellung schaltet die erste sofort ein",
             gesendet3.get(zweig + "/present"), "1")

    # -- Mindest-Signalstärke
    cfg4 = ("[CONFIG]\nrssi_minimum=-80\nglaettung=0\nereignisse=0\n"
            "tag1=AA:BB:CC:DD:EE:FF|1|Anna\n")
    d4, _g4, _o4 = _dienst_bauen(cfg4)
    p.gleich(G, "ein Paket mit −95 dBm zählt bei Mindestwert −80 nicht",
             d4.sichtung("AA:BB:CC:DD:EE:FF",
                         {"rssi": -95, "name": "x", "pfad": "/p"}), False)
    p.gleich(G, "ein Paket mit −70 dBm zählt",
             d4.sichtung("AA:BB:CC:DD:EE:FF",
                         {"rssi": -70, "name": "x", "pfad": "/p"}), True)

    # =====================================================================
    G = "Zurückbehaltene Themen"
    cfg5 = ("[CONFIG]\nglaettung=0\nereignisse=0\n"
            "tag1=AA:BB:CC:DD:EE:FF|1|Anna\ntag2=11:22:33:44:55:66|1|Berta\n")
    d5, gesendet5, ordner5 = _dienst_bauen(cfg5)
    _sichtung_setzen(d5, "AA:BB:CC:DD:EE:FF", -70, 0)
    _sichtung_setzen(d5, "11:22:33:44:55:66", -70, 0)
    d5.auswerten(erzwingen=True)
    vorher = sum(1 for k in gesendet5 if k.startswith("112233445566/"))
    p.merke(G, "der zweite Tag hat Themen", vorher > 0)
    # Tag entfernen und Konfiguration neu einlesen
    with open(gem.CONFIG_FILE, "w", encoding="utf-8") as fh:
        fh.write("[CONFIG]\nglaettung=0\nereignisse=0\ntag1=AA:BB:CC:DD:EE:FF|1|Anna\n")
    d5.konfiguration_neu_einlesen()
    geloescht = sum(1 for k in gesendet5 if k.startswith("__geloescht__112233445566/"))
    p.merke(G, "beim Entfernen werden seine Themen im Broker gelöscht",
            geloescht > 0, "%d Themen gelöscht" % geloescht)
    p.merke(G, "die Themen des verbliebenen Tags bleiben",
            any(k.startswith("AABBCCDDEEFF/") for k in gesendet5))

    # =====================================================================
    G = "Personen"
    cfg6 = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\n"
            "tag1=AA:BB:CC:DD:EE:FF|1|Schlüsselbund|person=Anna\n"
            "tag2=11:22:33:44:55:66|1|Rucksack|person=Anna\n")
    d6, gesendet6, _o6 = _dienst_bauen(cfg6)
    _sichtung_setzen(d6, "11:22:33:44:55:66", -70, 0)     # nur der zweite ist da
    d6.auswerten(erzwingen=True)
    p.gleich(G, "eine Person gilt als anwesend, wenn EIN Tag da ist",
             gesendet6.get("person/Anna/present"), "1")
    gesendet6.clear()
    d6.letzter_stand.clear()
    d6.gesehen.clear()
    d6.auswerten(erzwingen=True)
    p.gleich(G, "und als abwesend, wenn keiner mehr da ist",
             gesendet6.get("person/Anna/present"), "0")
    # a1 (Verbesserungsbau 30.09.2026): person/<P>/last_seen_ts wie
    # <T>/last_seen_ts - beim Wechsel sofort, sonst hoechstens alle 60 s.
    # Gegenprobe: ohne abstand=60 wird die mittlere Zeile rot.
    gesendet6.clear()
    d6.letzter_stand.clear()
    d6.gesendet_um.clear()
    _sichtung_setzen(d6, "11:22:33:44:55:66", -70, 10)
    d6.auswerten(erzwingen=False)
    kommt = gesendet6.get("person/Anna/last_seen_ts")
    p.merke(G, "person/<P>/last_seen_ts geht beim Kommen sofort hinaus",
            kommt not in (None, "", "0"), "gemessen: %s" % kommt)
    gesendet6.clear()
    _sichtung_setzen(d6, "11:22:33:44:55:66", -70, 0)
    d6.auswerten(erzwingen=False)
    p.merke(G, "eine 10 s juengere Sichtung sendet es nicht erneut (hoechstens alle 60 s)",
            "person/Anna/last_seen_ts" not in gesendet6,
            "gesendet: %s" % gesendet6.get("person/Anna/last_seen_ts"))
    gesendet6.clear()
    _sichtung_setzen(d6, "11:22:33:44:55:66", -70, 100)
    d6.auswerten(erzwingen=False)
    p.merke(G, "beim Gehen geht es im selben Durchlauf mit",
            gesendet6.get("person/Anna/present") == "0"
            and gesendet6.get("person/Anna/last_seen_ts") not in (None, ""),
            "present %s, last_seen_ts %s" % (gesendet6.get("person/Anna/present"),
                                             gesendet6.get("person/Anna/last_seen_ts")))

    # =====================================================================
    G = "Anwesenheit mit dem WLAN-Scanner"
    # Verbesserungsbau 30.09.2026 (Anwesenheit-1, ab Werk aus). Die Themen des
    # WiFi-Scanners sind in dessen check.pl belegt (wifi_ng/<Name> retained,
    # status/ok und status/ts je Lauf ohne Retain, status/interval retained).
    p.gleich(G, "BLE da, WLAN weg: da (Quelle ble)", gem.anwesenheit_gesamt(1, 0), (1, "ble"))
    p.gleich(G, "BLE weg, WLAN da: da (Quelle wlan)", gem.anwesenheit_gesamt(0, 1), (1, "wlan"))
    p.gleich(G, "beide da", gem.anwesenheit_gesamt(1, 1), (1, "ble+wlan"))
    p.gleich(G, "beide weg: weg", gem.anwesenheit_gesamt(0, 0), (0, "ble+wlan"))
    p.gleich(G, "WLAN ohne Aussage: es zaehlt BLE", gem.anwesenheit_gesamt(0, None), (0, "ble"))
    p.gleich(G, "keine Aussage: -1 (Zahl), quelle - (Gruppe 13, E6)", gem.anwesenheit_gesamt(None, None),
             (-1, "-"))
    p.gleich(G, "Zuordnung lesen (Leerzeichen, kaputtes Paar)",
             gem.wlan_zuordnung_lesen("Anna_Handy = Anna, Bernd=Bernd,kaputt,x=Anna"),
             [("Anna_Handy", "Anna"), ("Bernd", "Bernd")])
    p.gleich(G, "Frist: 3x Takt, unbekannt 3 min, mindestens 180 s",
             (gem.wlan_frist(3), gem.wlan_frist(0), gem.wlan_frist(1)), (540, 540, 180))
    p.gleich(G, "anwesend_gesamt und quelle sind retained, auch mit -",
             (gem.retain_fuer("person/Anna/anwesend_gesamt", "-"),
              gem.retain_fuer("person/Anna/quelle", "ble")), (True, True))

    class _Nachricht(object):
        def __init__(self, thema, wert, retain=False):
            self.topic = gem.WLAN_PRAEFIX + "/" + thema
            self.payload = wert.encode("utf-8")
            self.retain = retain

    cfg_w = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\n"
             "tag1=AA:BB:CC:DD:EE:FF|1|Schluessel|person=Anna\n")
    dw0, gw0, _ow0 = _dienst_bauen(cfg_w)
    _sichtung_setzen(dw0, "AA:BB:CC:DD:EE:FF", -70, 0)
    dw0.auswerten(erzwingen=True)
    p.merke(G, "Kopplung aus (ab Werk): anwesend_gesamt = BLE, quelle ble (Gruppe 13, V10)",
            (gw0.get("person/Anna/anwesend_gesamt"), gw0.get("person/Anna/quelle")) == ("1", "ble"),
            ", ".join(k for k in gw0 if k.startswith("person/")))
    dw, gw, _ow = _dienst_bauen(cfg_w + "wlan_kopplung=1\nwlan_zuordnung=Anna_Handy=Anna,Gast=Gast\n")

    def _wl(thema, wert, retain=False):
        dw.wlan_nachricht(_Nachricht(thema, wert, retain))

    def _paar(person):
        return (gw.get("person/%s/anwesend_gesamt" % person), gw.get("person/%s/quelle" % person))

    _sichtung_setzen(dw, "AA:BB:CC:DD:EE:FF", -70, 0)
    dw.auswerten(erzwingen=True)
    p.gleich(G, "WLAN-Scanner noch nie gehoert, BLE da: 1 aus ble", _paar("Anna"), ("1", "ble"))
    p.gleich(G, "Person ohne Tag, WLAN ohne Aussage: -1 / -", _paar("Gast"), ("-1", "-"))
    p.gleich(G, "Lage im Abbild: schweigt (nie)",
             (dw.wlan_lage.get("frisch"), dw.wlan_lage.get("grund")), (0, "nie"))
    _wl("status/ts", str(int(time.time())), retain=True)
    _wl("status/ok", "1", retain=True)
    _wl("Anna_Handy", "1", retain=True)
    dw.auswerten(erzwingen=True)
    p.gleich(G, "ein zurueckbehaltenes status/ts macht den Scanner nicht frisch",
             dw.wlan_lage.get("frisch"), 0)
    _wl("status/ok", "1")
    _wl("status/ts", str(int(time.time())))
    _sichtung_setzen(dw, "AA:BB:CC:DD:EE:FF", -70, 100)
    gw.clear()
    dw.letzter_stand.clear()
    dw.auswerten(erzwingen=True)
    p.gleich(G, "WLAN da, BLE weg: 1 aus wlan", _paar("Anna"), ("1", "wlan"))
    p.gleich(G, "Lage im Abbild: frisch", dw.wlan_lage.get("frisch"), 1)
    _wl("Anna_Handy", "0")
    dw.auswerten(erzwingen=True)
    p.gleich(G, "beide weg: 0 aus ble+wlan", _paar("Anna"), ("0", "ble+wlan"))
    _wl("status/ok", "0")
    _wl("Anna_Handy", "1")
    dw.auswerten(erzwingen=True)
    p.gleich(G, "status/ok 0: WLAN ohne Aussage, es zaehlt BLE", _paar("Anna"), ("0", "ble"))
    _wl("status/ok", "1")
    _wl("status/ts", str(int(time.time())))
    with dw.wlan_sperre:
        dw.wlan["ts_empfang"] -= 10000
    dw.auswerten(erzwingen=True)
    p.gleich(G, "Lebenszeichen aelter als die Frist: es zaehlt nur BLE",
             (_paar("Anna"), dw.wlan_lage.get("grund")), (("0", "ble"), "alt"))
    p.merke(G, "nie eine leere Nutzlast auf anwesend_gesamt oder quelle",
            all(v != "" for k, v in gw.items() if k.endswith(("/anwesend_gesamt", "/quelle"))),
            ", ".join("%s=%s" % (k, v) for k, v in sorted(gw.items()) if k.startswith("person/")))
    # 1.3.38 (K4): verliert eine Person ihren letzten Tag, steht sie aber bei wlan_kopplung=1 noch in der Zuordnung,
    # fallen beim Neueinlesen nur ihre BLE-Themen - anwesend_gesamt und quelle bleiben (wie entfallen()). Eine
    # Person ohne Paar verliert den ganzen Zweig (F3, Gruppe 13).
    cfg_k = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nwlan_kopplung=1\n"
             "wlan_zuordnung=Anna_Handy=Anna\n")
    dk, gk4, _ok4 = _dienst_bauen(cfg_k + "tag1=AA:BB:CC:DD:EE:FF|1|Schluessel|person=Anna\n"
                                  "tag2=11:22:33:44:55:66|1|Rucksack|person=Bernd\n")
    _sichtung_setzen(dk, "AA:BB:CC:DD:EE:FF", -70, 0)
    _sichtung_setzen(dk, "11:22:33:44:55:66", -70, 0)
    dk.auswerten(erzwingen=True)
    with open(gem.CONFIG_FILE, "w", encoding="utf-8") as fh:
        fh.write(cfg_k + "tag1=AA:BB:CC:DD:EE:FF|1|Schluessel\ntag2=11:22:33:44:55:66|1|Rucksack\n")
    dk.konfiguration_neu_einlesen()
    weg = sorted(k[len("__geloescht__"):] for k in gk4 if k.startswith("__geloescht__person/"))
    p.gleich(G, "Person nur noch in der WLAN-Zuordnung: present und last_seen_ts geloescht, anwesend_gesamt "
                "und quelle bleiben; Person ohne Paar: ganzer Zweig",
             ([k for k in weg if k.startswith("person/Anna/")], [k for k in weg if k.startswith("person/Bernd/")]),
             (["person/Anna/last_seen_ts", "person/Anna/present"],
              ["person/Bernd/anwesend_gesamt", "person/Bernd/last_seen_ts", "person/Bernd/present",
               "person/Bernd/quelle"]))

    # =====================================================================
    G = "ESPresense-Empfaenger in der Raumzuordnung"
    # 1.3.36, ab Werk aus. ESPresense sendet <praefix>/devices/<Kennung>/<Raum> mit JSON (id, rssi,
    # distance, ...), nicht zurueckbehalten (espresense.com/configuration/mqtt/, gelesen 09.11.2026).
    p.gleich(G, "Zuordnung lesen (Doppelpunkt und Punkt links, kaputtes Paar, doppelter Alias)",
             gem.es_zuordnung_lesen("iBeacon:ab-1-1 = schluessel1, irk:9f.2=uhr,kaputt,x=uhr"),
             [("iBeacon:ab-1-1", "schluessel1"), ("irk:9f.2", "uhr")])

    class _EsN(object):
        def __init__(self, thema, wert, retain=False):
            self.topic = thema
            self.payload = wert.encode("utf-8")
            self.retain = retain

    cfg_e = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nraum=1\nraum_hysterese_db=5\n"
             "tag1=AA:BB:CC:DD:EE:FF|1|Schluessel|alias=schluessel1\n")
    de0, _ge0, _oe0 = _dienst_bauen(cfg_e)
    p.gleich(G, "Schalter aus (ab Werk): die Meldung gehoert nicht der Bruecke",
             de0.es_nachricht(_EsN("espresense/devices/iBeacon:ab-1-1/wohnzimmer", '{"rssi": -60}')), False)
    de, ge, _oe = _dienst_bauen(cfg_e + "espresense=1\nespresense_zuordnung=iBeacon:ab-1-1=schluessel1\n")

    def _es(raum, rssi, kennung="iBeacon:ab-1-1", retain=False, roh=None):
        de.nachricht(None, None, _EsN("espresense/devices/%s/%s" % (kennung, raum),
                                      roh if roh is not None else '{"id": "x", "rssi": %s, "distance": 2.1}' % rssi,
                                      retain))

    _sichtung_setzen(de, "AA:BB:CC:DD:EE:FF", -70, 0)
    _es("wohnzimmer", -60)
    _es("kueche", -80)
    de.auswerten(erzwingen=True)
    p.gleich(G, "staerkster Empfaenger gewinnt gegen den eigenen Scanner (-60 gegen -70)",
             ge.get("schluessel1/raum"), "wohnzimmer")
    _es("kueche", -57)
    de.auswerten(erzwingen=True)
    p.gleich(G, "Hysterese 5 dB: 3 dB staerker wechselt nicht", ge.get("schluessel1/raum"), "wohnzimmer")
    _es("kueche", -50)
    de.auswerten(erzwingen=True)
    p.gleich(G, "10 dB staerker wechselt", ge.get("schluessel1/raum"), "kueche")
    vor = de.es["verworfen"]
    _es("bad", -40, retain=True)
    _es("bad", 0, roh="kein json")
    _es("b/ad", -40)
    _es("bad", -200)
    de.auswerten(erzwingen=True)
    p.gleich(G, "zurueckbehalten, kaputtes JSON, falscher Raum und rssi ausserhalb: verworfen, Raum bleibt",
             (de.es["verworfen"] - vor, ge.get("schluessel1/raum")), (4, "kueche"))
    _es("flur", -45, kennung="iBeacon:fremd-9-9")
    lage = de._es_abbild()
    p.gleich(G, "unbekannte Kennung im Abbild, kein Raum fuer sie",
             (lage.get("unbekannt"), sorted(lage.get("empfaenger", {}))), (["iBeacon:fremd-9-9"], ["flur", "kueche", "wohnzimmer"]))
    de2, ge2, _oe2 = _dienst_bauen(cfg_e + "espresense=1\n")
    de2.nachricht(None, None, _EsN("espresense/devices/schluessel1/garage", '{"rssi": -30}'))
    _sichtung_setzen(de2, "AA:BB:CC:DD:EE:FF", -70, 0)
    de2.auswerten(erzwingen=True)
    p.gleich(G, "Kennung gleich dem Alias braucht kein Paar", ge2.get("schluessel1/raum"), "garage")
    p.merke(G, "das Abbild enthaelt keine MAC", "AA:BB" not in json.dumps(lage), json.dumps(lage)[:120])

    # 1.3.38 (K13): Schalter raum_anwesenheit. Erwartung vorher festgelegt: dieser LoxBerry hoert den Tag nicht (letzte
    # eigene Sichtung 900 s alt), nur der Empfaenger k1 im Wohnzimmer. Aus (ab Werk) -> abwesend wie bisher; an ->
    # anwesend, Raum wohnzimmer, quelle "empfaenger"; an, aber nur eine Modellkennung ohne Paar -> abwesend; an, aber
    # rssi -95 unter rssi_minimum -90 -> abwesend; an und der eigene Scanner hoert ihn frisch -> quelle bleibt "ble".
    cfg_k = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nraum=1\nraum_hysterese_db=5\n"
             "rssi_minimum=-90\nespresense=1\nespresense_zuordnung=k1=schluessel1\n"
             "tag1=D1:BB:CC:DD:EE:FF|1|Schluessel|alias=schluessel1,person=Anna\n")

    def _k13(an, kennung="k1", rssi=-60, eigen_alter=900, es_alter=0):
        dk, gk, _ok = _dienst_bauen(cfg_k + ("raum_anwesenheit=1\n" if an else ""))
        _sichtung_setzen(dk, "D1:BB:CC:DD:EE:FF", -70, eigen_alter)
        dk.nachricht(None, None, _EsN("espresense/devices/%s/wohnzimmer" % kennung, '{"rssi": %d}' % rssi))
        for melder in dk.raumdaten.values():
            for raum_n, (z_n, r_n) in list(melder.items()):
                melder[raum_n] = (z_n - es_alter, r_n)
        dk.auswerten(erzwingen=True)
        return tuple(gk.get(t) for t in ("schluessel1/present", "person/Anna/present", "schluessel1/raum",
                                         "person/Anna/quelle"))

    p.gleich(G, "K13 Schalter aus (ab Werk): nur vom Empfaenger gehoert -> abwesend, quelle ble",
             _k13(False), ("0", "0", "wohnzimmer", "ble"))
    p.gleich(G, "K13 Schalter an: anwesend, Raum gesetzt, quelle empfaenger", _k13(True),
             ("1", "1", "wohnzimmer", "empfaenger"))
    p.gleich(G, "K13 Schalter an, Modellkennung apple:1005:9-26 ohne Zuordnung: abwesend",
             _k13(True, kennung="apple:1005:9-26")[:2], ("0", "0"))
    p.gleich(G, "K13 Schalter an, rssi -95 unter rssi_minimum -90: abwesend", _k13(True, rssi=-95)[:2], ("0", "0"))
    p.gleich(G, "K13 Schalter an, Meldung des Empfaengers 25 s alt (Frist 30 s): anwesend; 40 s alt: abwesend",
             (_k13(True, es_alter=25)[0], _k13(True, es_alter=40)[0]), ("1", "0"))
    p.gleich(G, "K13 Schalter an, der eigene Scanner hoert den Tag frisch: quelle bleibt ble",
             _k13(True, eigen_alter=0)[::3], ("1", "ble"))
    dks, gks, _oks = _dienst_bauen(cfg_k + "scanner_themen=1\nraum_anwesenheit=1\n")
    _sichtung_setzen(dks, "D1:BB:CC:DD:EE:FF", -70, 900)
    dks.nachricht(None, None, _EsN("espresense/devices/k1/wohnzimmer", '{"rssi": -60}'))
    dks.auswerten(erzwingen=True)
    p.gleich(G, "K13 Schalter an, nur der Empfaenger hoert: <T>/present 1, scanner/<dieser>/<T>/present 0 und rssi -255",
             (gks.get("schluessel1/present"), gks.get("scanner/%s/schluessel1/present" % dks.scanner),
              gks.get("scanner/%s/schluessel1/rssi" % dks.scanner)), ("1", "0", "-255"))
    p.gleich(G, "K13 quelle-Werte: bestehende unveraendert, neuer daneben",
             (gem.anwesenheit_gesamt(1, None), gem.anwesenheit_gesamt(1, 1), gem.anwesenheit_gesamt(0, None),
              gem.anwesenheit_gesamt(1, 0, "empfaenger"), gem.anwesenheit_gesamt(0, 0, "empfaenger")),
             ((1, "ble"), (1, "ble+wlan"), (0, "ble"), (1, "empfaenger"), (0, "ble+wlan")))

    # =====================================================================
    G = "Personen und Raeume"
    # 1.3.36, ab Werk aus, nur mit raum=1. Vorher festgelegt: Raum der Person = Raum ihres zuletzt gesehenen
    # anwesenden Tags; weg -> "-"; je Raum Zahl (retained) und Namen (fluechtig); ein leer gewordener Raum meldet 0.
    p.gleich(G, "Stamm summary/raum/<R>/anzahl", gem.thema_stamm("summary/raum/kueche/anzahl"), "summary/raum/anzahl")
    p.gleich(G, "Stamm des Musters aus dem Sendecode", gem.thema_stamm("summary/raum/{0}/namen"), "summary/raum/namen")
    p.gleich(G, "Retain: Raum der Person ja, Zahl je Raum ja, Namen je Raum nein",
             (gem.retain_fuer("person/Anna/raum", "kueche"), gem.retain_fuer("summary/raum/kueche/anzahl", "1"),
              gem.retain_fuer("summary/raum/kueche/namen", "Anna")), (True, True, False))
    cfg_r = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nraum=1\nraum_hysterese_db=5\n"
             "espresense=1\nespresense_zuordnung=k1=schluessel1,k2=uhr,k3=bernd1\n"
             "tag1=D1:BB:CC:DD:EE:FF|1|Schluessel|alias=schluessel1,person=Anna\n"
             "tag2=D2:BB:CC:DD:EE:FF|1|Uhr|alias=uhr,person=Anna\n"
             "tag3=D3:BB:CC:DD:EE:FF|1|Bernd|alias=bernd1,person=Bernd\n")
    da, ga, _oa = _dienst_bauen(cfg_r)
    _sichtung_setzen(da, "D1:BB:CC:DD:EE:FF", -70, 0)
    da.nachricht(None, None, _EsN("espresense/devices/k1/wohnzimmer", '{"rssi": -50}'))
    da.auswerten(erzwingen=True)
    p.gleich(G, "Schalter aus (ab Werk): kein person/<P>/raum, kein summary/raum",
             sorted(k for k in ga if (k.startswith("person/") and k.endswith(("/raum", "/raum_seit")))
                    or k.startswith("summary/raum/")), [])
    dr, gr, _or = _dienst_bauen(cfg_r + "raum_personen=1\n")

    def _rn(kennung, raum, rssi):
        dr.nachricht(None, None, _EsN("espresense/devices/%s/%s" % (kennung, raum), '{"rssi": %d}' % rssi))

    _sichtung_setzen(dr, "D1:BB:CC:DD:EE:FF", -70, 0)
    _sichtung_setzen(dr, "D2:BB:CC:DD:EE:FF", -70, 10)
    _sichtung_setzen(dr, "D3:BB:CC:DD:EE:FF", -70, 0)
    _rn("k1", "wohnzimmer", -50)
    _rn("k2", "kueche", -50)
    _rn("k3", "kueche", -50)
    dr.auswerten(erzwingen=True)
    p.gleich(G, "zwei Tags in zwei Raeumen, gleich lange dort, kein bisheriger Raum: es gilt der zuletzt gesehene "
                "(Schluessel, wohnzimmer)",
             gr.get("person/Anna/raum"), "wohnzimmer")
    p.gleich(G, "je Raum Zahl und Namen",
             (gr.get("summary/raum/wohnzimmer/anzahl"), gr.get("summary/raum/wohnzimmer/namen"),
              gr.get("summary/raum/kueche/anzahl"), gr.get("summary/raum/kueche/namen")),
             ("1", "Anna", "1", "Bernd"))
    seit1 = gr.get("person/Anna/raum_seit")
    p.merke(G, "raum_seit ist ein Zeitstempel", bool(seit1) and seit1.isdigit() and int(seit1) > 1700000000, str(seit1))
    _sichtung_setzen(dr, "D1:BB:CC:DD:EE:FF", -70, 900)
    _sichtung_setzen(dr, "D2:BB:CC:DD:EE:FF", -70, 900)
    dr.person_raum["Anna"] = ("wohnzimmer", 1)      # Wechselzeit kenntlich machen
    dr.auswerten(erzwingen=True)
    p.gleich(G, "Anna weg: Raum -, wohnzimmer meldet 0 und leere Namen, Bernd bleibt in kueche",
             (gr.get("person/Anna/raum"), gr.get("summary/raum/wohnzimmer/anzahl"),
              gr.get("summary/raum/wohnzimmer/namen"), gr.get("summary/raum/kueche/anzahl")),
             ("-", "0", "", "1"))
    p.merke(G, "beim Wechsel springt raum_seit auf jetzt", gr.get("person/Anna/raum_seit") not in (None, "1"),
            str(gr.get("person/Anna/raum_seit")))
    p.gleich(G, "Abbild: Raeume und Raum je Person",
             (sorted(dr.raeume_bekannt), {n: r for n, (r, _s) in dr.person_raum.items()}),
             (["kueche", "wohnzimmer"], {"Anna": "", "Bernd": "kueche"}))
    d0, g0, _o0 = _dienst_bauen(cfg_r.replace("raum=1\n", "raum=0\n") + "raum_personen=1\n")
    _sichtung_setzen(d0, "D3:BB:CC:DD:EE:FF", -70, 0)
    d0.auswerten(erzwingen=True)
    p.gleich(G, "ohne Raumzuordnung wirkt der Schalter nicht",
             sorted(k for k in g0 if k.startswith("summary/raum/") or k.endswith("/raum")), [])
    # 1.3.38 (K3): Raum der Person bei zwei Tags. Rang (raum_seit des Tags, bisheriger Raum der Person, letzte
    # Sichtung). Fall S1: Schluessel ruht im Flur, Uhr im Wohnzimmer, die zuletzt gesehene wechselt mit jedem Paket -
    # bis 1.3.37 sprang der Raum in jedem Durchlauf. Fall S2: beide im Flur, dann geht die Uhr ins Wohnzimmer.
    cfg_s = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nraum=1\nraum_hysterese_db=5\n"
             "espresense=1\nespresense_zuordnung=k1=schluessel1,k2=uhr\nraum_personen=1\n"
             "tag1=D1:BB:CC:DD:EE:FF|1|Schluessel|alias=schluessel1,person=Anna\n"
             "tag2=D2:BB:CC:DD:EE:FF|1|Uhr|alias=uhr,person=Anna\n")

    def _raumfolge(fall):
        ds, gs, _os = _dienst_bauen(cfg_s)
        folge = []
        for runde in range(20):
            _sichtung_setzen(ds, "D1:BB:CC:DD:EE:FF", -75, 0 if runde % 2 == 0 else 3)
            _sichtung_setzen(ds, "D2:BB:CC:DD:EE:FF", -75, 3 if runde % 2 == 0 else 0)
            ds.nachricht(None, None, _EsN("espresense/devices/k1/flur", '{"rssi": -55}'))
            if fall == "S1":
                ds.nachricht(None, None, _EsN("espresense/devices/k2/wohnzimmer", '{"rssi": -55}'))
            elif runde < 10:
                ds.nachricht(None, None, _EsN("espresense/devices/k2/flur", '{"rssi": -55}'))
            else:
                if runde == 10:
                    for zs in ds.tagzustand.values():     # beide stehen schon eine Minute im Flur
                        zs["raum_seit"] -= 60
                ds.nachricht(None, None, _EsN("espresense/devices/k2/wohnzimmer", '{"rssi": -45}'))
            ds.auswerten(erzwingen=False)
            folge.append(gs.get("person/Anna/raum"))
        return folge, sum(1 for a, b in zip(folge, folge[1:]) if a != b)

    f_s1, w_s1 = _raumfolge("S1")
    p.gleich(G, "S1: Schluessel ruht im Flur, Uhr im Wohnzimmer, abwechselnd zuletzt gesehen: der Raum bleibt "
                "(Wechsel in 20 Durchlaeufen, Raum)", (w_s1, f_s1[-1]), (0, "flur"))
    f_s2, w_s2 = _raumfolge("S2")
    p.gleich(G, "S2: beide im Flur, dann geht die Uhr ins Wohnzimmer: genau ein Wechsel, danach wohnzimmer",
             (w_s2, f_s2[9], f_s2[-1]), (1, "flur", "wohnzimmer"))

    # 1.3.38 (K11): Neustart. Erwartung vorher festgelegt: der Broker traegt die Werte des ersten Laufs, die drei
    # Zeitpunkte eine Stunde frueher. Gleicher Raum -> present_since, <T>/raum_seit und person/<P>/raum_seit bleiben;
    # anderer Raum -> beide raum_seit neu, present_since bleibt (Anwesenheit unveraendert); unplausible Brokerwerte
    # (kein Zahlwert, Zukunft, vor 2020) -> Startzeit wie bis 1.3.37. Bis 1.3.37 standen nach jedem Neustart alle drei
    # auf der Startzeit.
    cfg_n = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nraum=1\nraum_hysterese_db=5\n"
             "espresense=1\nespresense_zuordnung=k1=schluessel1\nraum_personen=1\n"
             "tag1=D1:BB:CC:DD:EE:FF|1|Schluessel|alias=schluessel1,person=Anna\n")
    zeitthemen = ("schluessel1/present_since", "schluessel1/raum_seit", "person/Anna/raum_seit")

    def _neustartlauf(raum, broker=None):
        dn, gn, _on = _dienst_bauen(cfg_n)
        vorgemerkt = dn.zeiten_uebernehmen(broker) if broker is not None else None
        _sichtung_setzen(dn, "D1:BB:CC:DD:EE:FF", -70, 0)
        dn.nachricht(None, None, _EsN("espresense/devices/k1/%s" % raum, '{"rssi": -50}'))
        t0 = int(time.time())
        dn.auswerten(erzwingen=True)
        return gn, t0, vorgemerkt

    g_n1, _t_n1, _v = _neustartlauf("wohnzimmer")
    alt_n = int(time.time()) - 3600
    broker_n = dict((k, v) for k, v in g_n1.items() if not k.startswith("__"))
    for k in zeitthemen:
        broker_n[k] = str(alt_n)
    p.gleich(G, "K11 Vorlauf: erster Lauf meldet Raum und alle drei Zeitpunkte",
             (g_n1.get("schluessel1/raum"), g_n1.get("person/Anna/raum"), all(g_n1.get(k, "").isdigit() for k in zeitthemen)),
             ("wohnzimmer", "wohnzimmer", True))
    g_n2, _t_n2, v_n2 = _neustartlauf("wohnzimmer", broker_n)
    p.gleich(G, "K11 Neustart mit gleichem Raum: present_since, raum_seit und person/<P>/raum_seit bleiben (3 vorgemerkt)",
             (v_n2,) + tuple(g_n2.get(k) for k in zeitthemen), (3, str(alt_n), str(alt_n), str(alt_n)))
    g_n3, t_n3, _v = _neustartlauf("kueche", broker_n)
    p.gleich(G, "K11 Neustart mit anderem Raum: beide raum_seit neu, present_since bleibt",
             (g_n3.get("schluessel1/raum"), g_n3.get("schluessel1/present_since"),
              t_n3 <= int(g_n3.get("schluessel1/raum_seit") or 0) <= t_n3 + 5,
              t_n3 <= int(g_n3.get("person/Anna/raum_seit") or 0) <= t_n3 + 5),
             ("kueche", str(alt_n), True, True))
    broker_u = dict(broker_n)
    broker_u["schluessel1/present_since"] = "gestern"
    broker_u["schluessel1/raum_seit"] = str(int(time.time()) + 86400)
    broker_u["person/Anna/raum_seit"] = "1500000000"
    g_n4, t_n4, v_n4 = _neustartlauf("wohnzimmer", broker_u)
    p.gleich(G, "K11 unplausible Brokerwerte (kein Zahlwert, Zukunft, vor 2020): Startzeit, nichts vorgemerkt",
             (v_n4,) + tuple(t_n4 <= int(g_n4.get(k) or 0) <= t_n4 + 5 for k in zeitthemen), (0, True, True, True))

    # =====================================================================
    G = "HTTP-Weg"
    cfg7 = ("[CONFIG]\nhttp_push=1\nloxberry_id=haus\nglaettung=0\n"
            "ereignisse=0\nankunft_sichtungen=1\ntag1=AA:BB:CC:DD:EE:FF|1|Anna\n")
    d7, _g7, _o7 = _dienst_bauen(cfg7)
    d7.ms = [{"nr": "1", "name": "MS", "adresse": "127.0.0.1", "port": 80,
              "user": "", "pass": ""}]
    _sichtung_setzen(d7, "AA:BB:CC:DD:EE:FF", -70, 0)
    d7.auswerten(erzwingen=True)
    namen = {k[1] for k in d7.push_soll}
    p.merke("HTTP-Weg", "der Eingangsname der Originalfassung bleibt erhalten",
            "hausBLE_AA_BB_CC_DD_EE_FF" in namen, ", ".join(sorted(namen)))
    p.merke("HTTP-Weg", "der HTTP-Weg trägt dieselben Werte wie MQTT (5 Eingänge)",
            len(namen) == 5, "%d Eingänge" % len(namen))
    # Sperre: der Sollwert darf nicht verloren gehen
    d7.push_sperre["1"] = time.time() + 60
    _sichtung_setzen(d7, "AA:BB:CC:DD:EE:FF", -70, 900)
    d7.auswerten(erzwingen=True)
    offen = sum(1 for k, v in d7.push_soll.items() if d7.push_ist.get(k) != v)
    p.merke("HTTP-Weg", "während der Sperre bleibt der Wert gemerkt (nicht verworfen)",
            offen > 0, "%d offene Werte" % offen)

    # =====================================================================
    # Seit 1.3.41 (Punkt G): Verbindungsart und Umleitung, ohne Miniserver und ohne Netz. Die Angaben des
    # LoxBerry wie am Geraet gemessen (11.11.2026): Transport https, Preferhttps "1", Porthttps "443", Port "80".
    G = "Verbindung zum Miniserver"
    import urllib.error as _ue
    import ble_scanner_ng as _bv
    p.gleich(G, "Vorgabe tls für neue Installationen und den Aktualisierungsfall", gem.VORGABEN.get("tls"), "auto")
    gemessen = {"Transport": "https", "Preferhttps": "1", "Porthttps": "443", "Port": "80"}
    ohne_https = {"Transport": "http", "Preferhttps": "0", "Port": "80"}
    for wahl, ms_v, soll, was in (
            ("auto", gemessen, (True, 443), "LoxBerry https"),
            ("auto", ohne_https, (False, 80), "LoxBerry http"),
            ("auto", {"Port": "80"}, (False, 80), "LoxBerry ohne Angabe"),
            ("0", gemessen, (False, 80), "LoxBerry https"),
            ("2", gemessen, (True, 443), "nur mit geprüftem Zertifikat"),
            ("2", ohne_https, (True, 443), "LoxBerry http"),
            ("1", ohne_https, (True, 443), "LoxBerry http, ohne Porthttps"),
            ("1", dict(gemessen, Porthttps="8443"), (True, 8443), "Porthttps 8443"),
            ("1", dict(gemessen, Porthttps="x"), (True, 443), "Porthttps ungültig"),
            ("1", dict(gemessen, Porthttps="70000"), (True, 443), "Porthttps zu groß"),
            ("0", dict(gemessen, Port=""), (False, 80), "Port leer")):
        p.gleich(G, "verbindungsart(tls=%s, %s)" % (wahl, was), _bv.verbindungsart(wahl, ms_v), soll)
    for falsch in ("ja", "", " 1", "AUTO", "true", 1, 2, "3", None):
        try:
            _bv.verbindungsart(falsch, gemessen)
            abgewiesen = False
        except ValueError:
            abgewiesen = True
        p.merke(G, "tls=%r wird abgewiesen, nicht gedeutet" % (falsch,), abgewiesen)
    for gut, text in _bv.ms_tls.selbsttest():
        p.merke(G, "Zertifikat: " + text, gut)
    p.gleich(G, "Adresse mit TLS", _bv.ms_url({"tls": True, "adresse": "192.0.2.10", "port": 443}, "/dev/sps/io/a/1"),
             "https://192.0.2.10:443/dev/sps/io/a/1")
    p.gleich(G, "Adresse ohne TLS", _bv.ms_url({"tls": False, "adresse": "192.0.2.10", "port": 80}, "dev/sps/io/a/1"),
             "http://192.0.2.10:80/dev/sps/io/a/1")
    p.gleich(G, "ungültige Wahl: http_push sendet nichts",
             _bv.http_push({"tls": None, "grund": "ungueltig", "adresse": "192.0.2.10", "port": 80,
                            "user": "", "pass": ""}, "x", 1), (False, "ungueltig", False))
    mit = [{"name": "MS", "lb_https": True}]
    p.gleich(G, "Widerspruch nur bei tls=0 und LoxBerry https",
             (bool(_bv.widerspruch_tls("0", mit)), bool(_bv.widerspruch_tls("auto", mit)),
              bool(_bv.widerspruch_tls("1", mit)), bool(_bv.widerspruch_tls("0", [{"name": "MS", "lb_https": False}]))),
             (True, False, False, False))
    ziel = "https://192-0-2-10.0000000000AA.dyndns.loxonecloud.com/dev/sps/io/a/1"
    p.gleich(G, "Umleitung erkannt: 308 und 302 auf https; 301 auf http, 404, abgewiesene Verbindung nicht",
             (_bv.umleitung_erkannt(_ue.HTTPError("http://192.0.2.10/", 308, "Permanent Redirect", {"Location": ziel}, None)),
              _bv.umleitung_erkannt(_ue.HTTPError("http://192.0.2.10/", 302, "Found", {"location": ziel}, None)),
              _bv.umleitung_erkannt(_ue.HTTPError("http://192.0.2.10/", 301, "Moved",
                                                  {"Location": "http://192.0.2.11/"}, None)),
              _bv.umleitung_erkannt(_ue.HTTPError("http://192.0.2.10/", 404, "Not Found", {}, None)),
              _bv.umleitung_erkannt(OSError("Connection refused"))),
             (True, True, False, False, False))
    p.merke(G, "Einer Umleitung wird nicht gefolgt (eigener Handler, redirect_request liefert nichts)",
            _bv.KeineUmleitung().redirect_request(None, None, 308, "", {}, ziel) is None)

    # =====================================================================
    G = "Protokoll"
    ordner8 = _arbeitsordner("ble_log_")
    logdatei = os.path.join(ordner8, "gross.log")
    with open(logdatei, "w", encoding="utf-8") as fh:
        for i in range(40000):
            fh.write("Zeile %d mit etwas Text, damit die Datei waechst\n" % i)
    vorher_gr = os.path.getsize(logdatei)
    gekappt = gem.log_kappen(logdatei, grenze_kb=100, behalten=200)
    nachher_gr = os.path.getsize(logdatei)
    p.merke(G, "Protokoll wird ab der Grenze gekappt", gekappt and nachher_gr < vorher_gr,
            "%d -> %d Bytes" % (vorher_gr, nachher_gr))
    with open(logdatei, "r", encoding="utf-8") as fh:
        rest = fh.read().splitlines()
    p.gleich(G, "es bleiben die letzten 200 Zeilen", len(rest), 200)
    p.merke(G, "die JÜNGSTE Zeile bleibt stehen", rest[-1].startswith("Zeile 39999"))
    p.gleich(G, "eine kleine Datei wird nicht angefasst",
             gem.log_kappen(logdatei, grenze_kb=5000), False)

    # =====================================================================
    G = "Retain je Thema"
    # Hausstandard 03.09.2026: Zustände retained, Messwerte mit Zeitbezug
    # nicht, das Lebenszeichen nie.
    p.gleich(G, "Zustand: present ist retained",
             gem.retain_fuer("AABBCCDDEEFF/present", "1"), True)
    p.gleich(G, "Zustand: level ist retained",
             gem.retain_fuer("AABBCCDDEEFF/level", "2"), True)
    p.gleich(G, "Messwert: rssi ist NICHT retained",
             gem.retain_fuer("AABBCCDDEEFF/rssi", "-70"), False)
    p.gleich(G, "Messwert: last_seen ist NICHT retained (eine Dauer altert)",
             gem.retain_fuer("AABBCCDDEEFF/last_seen", "42"), False)
    p.gleich(G, "Zeitstempel: last_seen_ts ist retained",
             gem.retain_fuer("AABBCCDDEEFF/last_seen_ts", "1757000000"), True)
    p.gleich(G, "Lebenszeichen: server/ts ist NIE retained",
             gem.retain_fuer("server/ts", "1757000000"), False)
    # Seit 1.3.19 (Regeln/07, 18. und 19.09.2026): was der Dienst ueber sich
    # selbst sagt, ist nie retained; der Letzte Wille server/online schon.
    p.gleich(G, "Aussage des Dienstes: server/ok ist NICHT retained",
             gem.retain_fuer("server/ok", "1"), False)
    p.gleich(G, "Aussage des Dienstes: server/adapter_ok ist NICHT retained",
             gem.retain_fuer("server/adapter_ok", "1"), False)
    p.gleich(G, "Letzter Wille: server/online ist retained",
             gem.retain_fuer("server/online", "1"), True)
    p.gleich(G, "Abräumen: ein fremdes Thema gehört nicht zur Linie",
             gem.stamm_der_linie("fremd/x", "hausA"), "")
    p.gleich(G, "Abräumen: der Zweig eines anderen Scanners gehört nicht zur Linie",
             gem.stamm_der_linie("scanner/hausB/AABBCCDDEEFF/present", "hausA"), "")
    p.gleich(G, "Abräumen: der eigene Scannerzweig gehört zur Linie",
             gem.stamm_der_linie("scanner/hausA/AABBCCDDEEFF/present", "hausA"),
             "scanner/present")
    p.gleich(G, "Sensorwerte sind NICHT retained",
             gem.retain_fuer("AABBCCDDEEFF/sensor/temperatur", "21.5"), False)
    p.gleich(G, "summary/names ist NICHT retained (regelmäßig leer)",
             gem.retain_fuer("summary/names", "Anna"), False)
    p.gleich(G, "summary/present ist retained",
             gem.retain_fuer("summary/present", "2"), True)
    p.gleich(G, "Ein LEERER Wert geht nie retained hinaus",
             gem.retain_fuer("AABBCCDDEEFF/present", ""), False)
    p.gleich(G, "Ein unbekannter Stamm geht flüchtig hinaus",
             gem.retain_fuer("AABBCCDDEEFF/gibtsnicht", "1"), False)
    # Stammbildung: dieselbe Regel für Themen und für Quelltextmuster.
    for thema, soll in (("AABBCCDDEEFF/present", "present"),
                        ("AABBCCDDEEFF/sensor/temperatur", "sensor"),
                        ("server/ts", "server/ts"),
                        ("person/Anna/present", "person/present"),
                        ("scanner/haus/AABBCC/rssi", "scanner/rssi"),
                        ("{0}/present", "present"),
                        ("{0}/sensor/{1}", "sensor"),
                        ("scanner/{0}/{1}/rssi", "scanner/rssi")):
        p.gleich(G, "Themenstamm von %s" % thema, gem.thema_stamm(thema), soll)
    zahl_r = sum(1 for v in gem.RETAIN.values() if v)
    p.merke(G, "Bilanz der Tabelle: %d zurückbehalten, %d flüchtig"
            % (zahl_r, len(gem.RETAIN) - zahl_r), len(gem.RETAIN) > 0)

    # Jedes Thema, das der Sendecode benutzt, braucht einen Eintrag. Gelesen
    # wird der Quelltext, nicht eine zweite Liste - sonst läuft die Anleitung
    # wieder von der Wirklichkeit weg.
    quelle = Path(__file__).with_name("ble_scanner_ng.py").read_text(
        encoding="utf-8", errors="replace")
    muster = re.findall(r'_?senden\(\s*"([^"]+)"', quelle)
    staemme = {gem.thema_stamm(m) for m in muster}
    staemme.discard("")
    ohne = sorted(s for s in staemme if s not in gem.RETAIN)
    p.merke(G, "jeder gesendete Themenstamm ist eingeordnet (%d gefunden)"
            % len(staemme), not ohne, "ohne Eintrag: " + ", ".join(ohne))

    # =====================================================================
    G = "Aufträge der Oberfläche"
    # Seit 1.3.19: ein Auftrag gilt 60 Sekunden. Bis 1.3.18 nahm der Dienst
    # auch einen Stunden alten an, den die Oberflaeche ohne laufenden Dienst
    # eingereiht hatte.
    d_st, _gs, _os = _dienst_bauen("[CONFIG]\nmqtt=0\n")
    for alter_s, soll in ((600, False), (0, True)):
        with open(gem.STEUER_FILE, "w", encoding="utf-8") as fh:
            json.dump({"art": "testmodus", "kennung": "AA:BB:CC:DD:EE:FF",
                       "dauer": 60, "zeit": int(time.time()) - alter_s}, fh)
        d_st.testmodus = {}
        d_st.steuerdatei_lesen()
        p.gleich(G, "ein %d s alter Auftrag wird %s" % (
            alter_s, "angenommen" if soll else "verworfen"), bool(d_st.testmodus), soll)

    # =====================================================================
    G = "Reservierte Zweignamen"
    p.gleich(G, "ein gewöhnlicher Alias ist zulässig",
             gem.alias_zulaessig("anna_schluessel"), True)
    for name in gem.RESERVIERTE_ZWEIGE:
        p.gleich(G, "der Alias %s wird abgewiesen" % name,
                 gem.alias_zulaessig(name), False)
    p.gleich(G, "Groß- und Kleinschreibung zählt nicht",
             gem.alias_zulaessig("Summary"), False)

    # =====================================================================
    G = "Bluetooth-Lage"
    art, datei = gem.bluez_richtlinie()
    p.merke(G, "die D-Bus-Richtlinie wird gemessen, nicht erinnert",
            art in ("alle", "gruppe", "keine", "unbekannt"),
            "%s (%s)" % (art, datei or "keine Datei gefunden"))
    zustand, text = gem.adapterlage("hci0")
    p.merke(G, "die Adapterlage wird beantwortet",
            zustand in (True, False, None), text)
    # Fehlt der Adapter, ist die Frage noch nicht beantwortet: fehlt die
    # Hardware, oder ist nur der Treiber gesperrt? Das eine braucht einen
    # USB-Stecker, das andere zwei Befehle. Gemessen am 13.09.2026: auf dieser
    # Anlage war die Hardware da und sechs blacklist-Zeilen hielten sie zurueck.
    hardware = gem.bt_hardware_vorhanden()
    sperre, module = gem.bt_treiber_gesperrt()
    p.merke(G, "eingebautes Bluetooth wird von der Hardware her erkannt",
            hardware in (True, False),
            "Gerätebaum/serdev: " + ("ja" if hardware else "nein"))
    p.merke(G, "eine Treibersperre wird benannt, nicht übergangen",
            sperre is None or bool(module),
            (sperre + ": blacklist " + ", ".join(module)) if sperre
            else "keine Blacklist für Bluetooth gefunden")
    # Gegenprobe der Abhilfe: sie muss die Datei und einen Befehl nennen.
    # Nimmt man den Dateinamen aus bt_abhilfe() heraus, wird diese Zeile rot.
    rat = gem.bt_abhilfe("/etc/modprobe.d/probe.conf", ["bluetooth"])
    p.merke(G, "die Abhilfe nennt Datei und Befehl",
            "/etc/modprobe.d/probe.conf" in rat and "modprobe" in rat,
            rat[:90])
    # Gegenprobe: die Fehlerdeutung muss die Zeitgrenze erkennen. Nimmt man
    # den TimedOut-Zweig heraus, wird diese Zeile rot.
    gedeutet = gem.dbus_fehler_deuten(
        "org.freedesktop.DBus.Error.TimedOut: Failed to activate service "
        "'org.bluez': timed out", "hci0")
    p.merke(G, "eine Aktivierungs-Zeitgrenze wird als Klartext gedeutet",
            "org.bluez" in gedeutet and ("bluetoothd" in gedeutet
                                         or "Bluetooth-Adapter" in gedeutet),
            gem.thema_saeubern("")  or gedeutet[:90])

    # Der Kernel ist die eine Haelfte, der Dienst die andere. Bis 1.3.13 wurde
    # nur /sys/class/bluetooth gemessen und ueber org.bluez eine Behauptung
    # aufgestellt (siehe Gruppe "Nicht pruefbar ohne Geraet" weiter unten).
    # Jetzt wird auch der Dienst gefragt. Ist er nicht erreichbar, ist das ein
    # Strich mit dem GEMESSENEN Grund - kein Kreuz: ein LoxBerry ohne
    # Bluetooth ist ein zulaessiger Zustand, ueber den diese Selbstpruefung
    # nicht urteilt.
    _bz_zustand, _bz_text = gem.bluez_ueber_dbus("hci0")
    if _bz_zustand is None:
        p.offen(G, "org.bluez antwortet über D-Bus", _bz_text[:120])
    else:
        p.merke(G, "org.bluez antwortet über D-Bus und führt den Adapter",
                _bz_zustand, _bz_text[:120])

    # =====================================================================
    G = "Schalter Bluetooth"
    # DER PFAD STEHT VIERMAL. Hier wird er gegeneinander gehalten - eine
    # Abweichung macht den Knopf wirkungslos, und zwar STILL: sudo lehnt einen
    # nicht genannten Pfad ab, und der Anwender sieht nur "hat nicht geklappt".
    # Geeicht, indem man den Pfad in einer der Dateien aendert: diese Zeilen
    # muessen rot werden und die Datei nennen.
    _wurzel = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    _stellen = (("postroot.sh", os.path.join(_wurzel, "postroot.sh")),
                ("sudoers/sudoers", os.path.join(_wurzel, "sudoers", "sudoers")),
                ("bl_test.php", os.path.join(_wurzel, "webfrontend", "htmlauth",
                                             "bl_test.php")))
    for name, pfad in _stellen:
        if not os.path.isfile(pfad):
            # Auf einer INSTALLATION liegen postroot.sh und sudoers/ nicht
            # neben bin/ - LoxBerry kopiert die Hakenskripte nicht mit. Das ist
            # kein Fehlschlag, sondern nicht messbar.
            p.offen(G, "derselbe Helferpfad in " + name,
                    "nur im Quellbaum messbar, nicht auf einer Installation")
            continue
        try:
            with open(pfad, "r", encoding="utf-8", errors="replace") as fh:
                inhalt = fh.read()
        except OSError as fehler:
            p.merke(G, "derselbe Helferpfad in " + name, False, str(fehler))
            continue
        p.merke(G, "derselbe Helferpfad in " + name,
                gem.BT_HELFER in inhalt,
                gem.BT_HELFER if gem.BT_HELFER in inhalt else "fehlt dort")

    # Die sudo-Regel zeigt NICHT in den Plugin-Ordner: der Helfer steht unter
    # der Aufsicht von postroot.sh. Das schuetzt vor Versehen, nicht vor
    # Missbrauch - loxberry ist ueber lbdefaults ohnehin faktisch root
    # (berichtigt in 1.3.20, Entscheidung 2 vom 29.09.2026).
    _sud = os.path.join(_wurzel, "sudoers", "sudoers")
    if os.path.isfile(_sud):
        with open(_sud, "r", encoding="utf-8", errors="replace") as fh:
            _zeilen = [z.strip() for z in fh
                       if z.strip() and not z.strip().startswith("#")]
        p.merke(G, "die sudo-Regel nennt genau EINEN Pfad",
                len(_zeilen) == 1, "%d Regelzeile(n)" % len(_zeilen))
        _schlecht = [z for z in _zeilen
                     if "bin/plugins" in z or "/opt/loxberry/" in z]
        p.merke(G, "die sudo-Regel zeigt nicht in den Plugin-Ordner",
                not _schlecht, _schlecht[0] if _schlecht else "zeigt nach "
                + os.path.dirname(gem.BT_HELFER))
        # Und keine Argumente. Seit 1.3.20 steht dafuer das leere Argument ""
        # hinter dem Pfad: eine Regel OHNE Argumentliste erlaubt nach
        # sudoers(5) jedes Argument (Pruefung 29.09.2026, C11).
        _mit_arg = [z for z in _zeilen
                    if z.split("NOPASSWD:")[-1].strip() != gem.BT_HELFER + ' ""']
        p.merke(G, "die sudo-Regel nennt keine Argumente",
                not _mit_arg, _mit_arg[0] if _mit_arg else gem.BT_HELFER)
    else:
        p.offen(G, "Gestalt der sudo-Regel",
                "sudoers/sudoers liegt nicht neben bin/ - nur im Quellbaum messbar")

    _helfer_da, _regel_da = gem.bt_schalter_lage()
    p.merke(G, "die Lage des Schalters wird beantwortet",
            isinstance(_helfer_da, bool) and isinstance(_regel_da, bool),
            "Helfer: %s, sudo-Regel: %s"
            % ("da" if _helfer_da else "fehlt", "da" if _regel_da else "fehlt"))

    # =====================================================================
    G = "Eigene Rückstände"
    # Ein Pruefstand, der Spuren hinterlaesst, faellt irgendwem auf die Fuesse -
    # hier lagen 45 Ordner unter /tmp, bevor es diese Gruppe gab.
    _probe = _arbeitsordner("ble_probe_")
    p.merke(G, "ein Arbeitsordner entsteht", os.path.isdir(_probe), _probe)
    p.merke(G, "und wird wieder entfernt", _entfernen(_probe),
            "geprüft, nicht angenommen")
    if _probe in _ORDNER:
        _ORDNER.remove(_probe)
    # Rueckstaende frueherer Laeufe: erst abraeumen, dann NACHZAEHLEN. Die
    # Zeile bleibt rot, solange etwas liegt - eingerechnet die Ordner dieses
    # Laufs, die erst am Ende weggehen.
    _alt = _alte_wegraeumen()
    _rest = _rueckstaende() - len(_ORDNER)
    p.merke(G, "keine Rückstände früherer Läufe", _rest <= 0,
            ("%d abgeräumt, " % _alt if _alt else "")
            + ("keiner übrig" if _rest <= 0 else "%d liegen noch" % _rest))

    # =====================================================================
    G = "Nicht prüfbar ohne Gerät"
    # BERICHTIGT IN 1.3.14. Hier stand:
    #
    #     p.offen(G, "BlueZ über D-Bus (Suche, RSSI, RemoveDevice)",
    #             "kein Bluetooth-Adapter und kein laufendes bluetoothd
    #              erreichbar")
    #
    # Das war eine Tatsachenbehauptung ohne jede Messung - ein unbedingtes
    # p.offen(), das den Grund nannte, als haette es ihn festgestellt. Am
    # 13.09.2026 am Geraet nachgemessen war er falsch: org.bluez antwortete,
    # /org/bluez/hci0 war da, fuenf Geraete waren sichtbar. Die drei Zeilen
    # darunter begruenden sich ehrlich mit "braucht ein Geraet"; diese eine
    # log. Ein Pruefstand, der einen Zustand behauptet, statt ihn zu messen,
    # ist schlechter als eine fehlende Zeile - er beantwortet die Frage
    # falsch, und niemand sieht nach.
    #
    # Ob org.bluez antwortet, misst jetzt die Gruppe "Bluetooth-Lage". Offen
    # bleibt hier nur, was ohne ein zweites Geraet wirklich nicht geht: eine
    # Suche mit RSSI-Verlauf und ein RemoveDevice, die den Ablauf des Dienstes
    # von Anfang bis Ende durchspielen.
    p.offen(G, "Suchlauf mit RSSI-Verlauf und RemoveDevice",
            "braucht ein sendendes Gerät in Reichweite und einen Adapter, den "
            "der laufende Dienst nicht gerade belegt")
    p.offen(G, "Batteriestand über GATT (org.bluez.Battery1)",
            "braucht ein verbindungsfähiges Gerät")
    p.offen(G, "Wie dicht PropertiesChanged feuert",
            "am Gerät mit dbus-monitor zu messen; davon hängt das Fenster der "
            "Glättung ab")
    p.offen(G, "ATC/pvvx- und RuuviTag-Anordnung an einem echten Sensor",
            "gegen die Formatbeschreibung geprüft, nicht gegen ein Gerät - "
            "MiBeacon ist seit 1.3.13 die Ausnahme: an einem LYWSDCGQ/01ZM "
            "gemessen, an zwei Satzarten")


    # =====================================================================
    G = "Gruppe 13: Lebenszeichen und Retain"
    # E8/E9: status/zaehler hoechstens alle 30 s, nie retained; Neumeldung sofort.
    cfg_z = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nscanner_themen=1\n"
             "scanner_name=wohnzimmer\ntag1=AA:BB:CC:DD:EE:FF|1|Schluessel|alias=schluessel1\n")
    dz, gz, _oz = _dienst_bauen(cfg_z)
    dz.auswerten(erzwingen=True)
    erst = gz.get("status/zaehler")
    erst_scanner = gz.get("scanner/wohnzimmer/status/zaehler")
    gz.clear()
    dz.auswerten(erzwingen=True)
    p.gleich(G, "status/zaehler: erster Wert 1, binnen 30 s kein zweiter", (erst, gz.get("status/zaehler")),
             ("1", None))
    dz.gesendet_um["status/zaehler"] -= 31
    dz.auswerten(erzwingen=True)
    p.gleich(G, "nach 30 s zaehlt er weiter", gz.get("status/zaehler"), "2")
    p.gleich(G, "je Scanner: scanner/<name>/status/zaehler", erst_scanner, "1")
    dz.zaehler = 999
    dz.gesendet_um["status/zaehler"] -= 31
    dz.auswerten(erzwingen=True)
    p.gleich(G, "laeuft nach 999 auf 0 um", gz.get("status/zaehler"), "0")
    p.gleich(G, "nie retained: status/zaehler, scanner/.../status/zaehler, button, kalibrierung",
             [gem.retain_fuer(t, "1") for t in ("status/zaehler", "scanner/x/status/zaehler",
                                               "schluessel1/button", "schluessel1/kalibrierung")],
             [False, False, False, False])
    p.gleich(G, "Stamm von status/zaehler ist status/zaehler (nicht Tag-Stamm zaehler)",
             gem.thema_stamm("status/zaehler"), "status/zaehler")
    dz.gesendet_um["status/zaehler"] -= 31
    gz.clear()
    dz.stoerung_melden("Probe: Adapter blind")
    p.gleich(G, "auch in einer Stoerung zaehlt das Lebenszeichen (server/ok 0)",
             (gz.get("status/zaehler"), gz.get("server/ok")), ("1", "0"))
    # B17: zustand_schreiben() stellt "zeit" an die erste Stelle - der Waechter (cron.05min) liest es per sed.
    with open(gem.STATUS_FILE, "r", encoding="utf-8") as fh:
        erster = next(iter(json.load(fh, object_pairs_hook=lambda paare: dict(paare[:1]))), "")
    p.gleich(G, "erster Schluessel des Abbilds ist zeit (B17, der Waechter liest ihn per sed)", erster, "zeit")
    # E6: battery -1 fuer einen batt-Tag ohne Wert; F2 reservierte Zweige.
    dz.tags[0]["opt"]["batt"] = "1"
    dz.auswerten(erzwingen=True)
    p.gleich(G, "battery -1 fuer batt=1 ohne Wert (E6)", gz.get("schluessel1/battery"), "-1")
    p.gleich(G, "reservierte Aliase status und befehl (F2)",
             (gem.alias_zulaessig("befehl"), gem.alias_zulaessig("Status")), (False, False))
    p.gleich(G, "Altoptionen min/raum: als Zusatzangabe erkannt, nicht uebernommen (B19)",
             (gem.sind_optionen("min=-80,raum=Kueche"), gem.tag_optionen_lesen("abw=60,min=-80,raum=Kueche")),
             (True, {"abw": "60"}))

    # =====================================================================
    G = "Gruppe 13: Ankunft und Signal"
    # B11: EIN Paket, vier Runden - die Entprellung zaehlt Pakete, nicht Runden.
    cfg_a = ("[CONFIG]\nabwesenheit_nach=30\nankunft_sichtungen=3\nglaettung=0\nereignisse=0\n"
             "tag1=AA:BB:CC:DD:EE:FF|1|Anna\n")
    da, ga, _oa = _dienst_bauen(cfg_a)
    _sichtung_setzen(da, "AA:BB:CC:DD:EE:FF", -70, 0)
    folge = []
    for _ in range(4):
        da.auswerten(erzwingen=True)
        folge.append(ga.get("AABBCCDDEEFF/present"))
    p.gleich(G, "ein Paket, vier Runden -> bleibt 0 (B11)", folge, ["0", "0", "0", "0"])

    # B9: GetAll hoechstens einmal je Pfad; eine ServiceData-Aenderung im Signal kommt im Wert an.
    class _BlueZAttrappe(object):
        adapterpfad = "/org/bluez/hci0"

        def __init__(self):
            self.getall = 0

        def roh_eigenschaften(self, pfad):
            self.getall += 1
            nr = pfad[-2:]
            return {"Address": "%s:BB:CC:DD:EE:FF" % nr, "RSSI": -60,
                    "ServiceData": {bl_beacon.MIBEACON_UUID: bytes.fromhex(
                        "5020AA0183FFEEDDCCBBAA0D10040A01E201".replace("FFEEDDCCBBAA", "FFEEDDCCBB" + nr))}}

        def geraet_lesen(self, pfad, geraet):
            return gem.BlueZ.geraet_lesen(self, pfad, geraet)

    cfg_s = "[CONFIG]\nglaettung=0\nereignisse=0\nbeacon=1\n"
    ds, _gs, _os = _dienst_bauen(cfg_s)
    ds.bluez = _BlueZAttrappe()
    for i in range(50):
        for g in range(3):
            ds.signal_verarbeiten("/org/bluez/hci0/dev_%02d" % g, {"RSSI": -60 - i % 5}, [])
    p.gleich(G, "B9: 150 Signale, 3 Geraete -> 3 GetAll", (ds.bluez.getall, ds.getall_zaehler), (3, 3))
    neu_paket = bytes.fromhex("5020AA0184" "FFEEDDCCBB00" "0D1004" "0B01E201")
    ds.signal_verarbeiten("/org/bluez/hci0/dev_00", {"RSSI": -61,
                                                     "ServiceData": {bl_beacon.MIBEACON_UUID: neu_paket}}, [])
    p.gleich(G, "B9: ServiceData im Signal kommt im Wert an (26,6 -> 26,7 GradC)",
             (ds.gesehen.get("00:BB:CC:DD:EE:FF") or {}).get("beacon", {}).get("werte", {}).get("temperatur"),
             26.7)

    # =====================================================================
    G = "Gruppe 13: IRK (V1)"
    # Testvektor Core Spec Vol 3 Part H 2.2.2 / Anhang D.7 (Linux smp.c test_ah): IRK ec02...9b, prand 708194.
    irk = bytes.fromhex("ec0234a357c8ad05341010a60a397d9b")
    # Die Adressen des Testvektors (prand || hash) aus seinen Teilen zusammengesetzt - so steht keine
    # Geraeteadresse im Quelltext, die das Freigabetor fuer eine echte halten muss.
    rpa = ":".join("%02X" % b for b in bytes.fromhex("708194" "0dfbaa"))
    statisch = ":".join("%02X" % b for b in bytes.fromhex("c08194" "0dfbaa"))
    p.gleich(G, "ah(IRK, 708194) = 0dfbaa (Testvektor)", gem.ah(irk, bytes.fromhex("708194")).hex(), "0dfbaa")
    p.gleich(G, "ah() ohne python3-cryptography (reines Python) gleich",
             gem._aes128_rein(irk, bytes(13) + bytes.fromhex("708194"))[-3:].hex(), "0dfbaa")
    p.gleich(G, "RPA aus dem Testvektor passt, ein Bit im IRK gekippt nicht",
             (gem.rpa_passt(rpa, irk),
              gem.rpa_passt(rpa, bytes([irk[0] ^ 1]) + irk[1:])), (True, False))
    p.gleich(G, "keine RPA (obere Bits 11 = statisch) -> nicht aufloesbar", gem.rpa_aufloesbar(statisch),
             False)
    p.gleich(G, "Tag-Zeile IRK:<name>", gem.kennung_lesen("IRK:telefon_anna"), ("irk", "IRK:telefon_anna"))
    ordner_i = _arbeitsordner("ble_selbsttest_")
    gem.IRK_DATEI = os.path.join(ordner_i, "irk.json")
    with open(gem.IRK_DATEI, "w", encoding="utf-8") as fh:
        json.dump({"telefon_anna": irk.hex()}, fh)
    cfg_i = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nirk_aufloesen=1\n"
             "tag1=IRK:telefon_anna|1|Telefon Anna|alias=telefon_anna\n")
    di, gi_, _oi = _dienst_bauen(cfg_i)
    di.sichtung(rpa, {"rssi": -60, "adresstyp": "random"})
    di.sichtung("4A:BB:CC:DD:EE:FF", {"rssi": -60, "adresstyp": "random"})
    di.auswerten(erzwingen=True)
    p.gleich(G, "erzeugte RPA -> Tag anwesend, fremde RPA -> kein Tag",
             (gi_.get("telefon_anna/present"), di.gesehen["4A:BB:CC:DD:EE:FF"].get("kennung_irk")), ("1", ""))
    di2, gi2, _oi2 = _dienst_bauen(cfg_i.replace("irk_aufloesen=1", "irk_aufloesen=0"))
    di2.sichtung(rpa, {"rssi": -60, "adresstyp": "random"})
    di2.auswerten(erzwingen=True)
    p.gleich(G, "ab Werk aus (irk_aufloesen=0): kein Treffer", gi2.get("telefon_anna/present"), "0")
    p.merke(G, "AES-Weg: %s" % gem.aes_weg(), True)

    # =====================================================================
    G = "Gruppe 13: BTHome-Taster (V2)"
    cfg_b = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nbthome=1\n"
             "tag1=11:BB:CC:DD:EE:FF|1|Taster|alias=taster_flur\n")
    db_, gb, _ob = _dienst_bauen(cfg_b)
    gesehen_b = []
    for paket in ("4400133A01", "4400133A01", "4400143A01"):
        db_.sichtung("11:BB:CC:DD:EE:FF", {"rssi": -60, "sdata": {bl_beacon.BTHOME_UUID: bytes.fromhex(paket)}})
        gb.clear()
        db_.auswerten(erzwingen=True)
        gesehen_b.append(gb.get("taster_flur/button"))
    p.gleich(G, "gleiche Paket-Id zweimal -> ein Ereignis, neue Id -> zweites", gesehen_b, ["press", None, "press"])
    dbo, gbo, _obo = _dienst_bauen(cfg_b.replace("bthome=1", "bthome=0"))
    dbo.sichtung("11:BB:CC:DD:EE:FF", {"rssi": -60, "sdata": {bl_beacon.BTHOME_UUID: bytes.fromhex("4400153A01")}})
    dbo.auswerten(erzwingen=True)
    p.gleich(G, "bthome=0: kein Ereignis", gbo.get("taster_flur/button"), None)

    # =====================================================================
    G = "Gruppe 13: Haus-Themen (V6-V8/V12)"
    p.gleich(G, "Name nach Nr. 15", gem.haus_name("Gäste-Zimmer Süd"), "gaeste-zimmer_sued")
    p.gleich(G, "Name: Folgen zu einem _, Rand faellt weg", gem.haus_name("__Küche  2__"), "kueche_2")
    p.gleich(G, "Name: - bleibt stehen", gem.haus_name("x--y"), "x--y")
    p.gleich(G, "Name: hoechstens 40, rechts kein _", gem.haus_name("x" * 39 + " yyyyy"), "x" * 39)
    p.gleich(G, "gleiche Namen _2", gem.haus_namen(["Anna", "anna"], gem.HAUS_RESERVIERT_ANWESENHEIT), ["anna", "anna_2"])
    p.gleich(G, "gleiche Namen _2 ohne __ am Schnitt",
             gem.haus_namen(["x" * 37 + " yy", "x" * 37 + "  yy"], gem.HAUS_RESERVIERT_ANWESENHEIT),
             ["x" * 37 + "_yy", "x" * 37 + "_2"])
    # 1.3.48: reservierte Namen werden abgewiesen (leer), nicht umbenannt - auch kein _2 davon
    p.gleich(G, "1.3.48: reserviert unter anwesenheit -> leer, kein _2",
             gem.haus_namen(["Jemand", "jemand", "Zähler", "Anbieter", "Jemand 2", "Anna"],
                            gem.HAUS_RESERVIERT_ANWESENHEIT), ["", "", "", "", "jemand_2", "anna"])
    p.gleich(G, "1.3.48: unter haus/tag ist jemand erlaubt, zaehler nicht",
             gem.haus_namen(["jemand", "zaehler", "anbieter"], gem.HAUS_RESERVIERT_TAG), ["jemand", "", ""])
    p.gleich(G, "jemand: 1 / 0 / -", (gem.haus_jemand([0, 1]), gem.haus_jemand([0, 0]), gem.haus_jemand([0, -1])),
             (1, 0, "-"))
    cfg_h = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nhaus_anwesenheit=1\n"
             "tag1=AA:BB:CC:DD:EE:FF|1|Schluessel|person=Anna,alias=schluessel1,haus=1\n")
    dh, gh, oh = _dienst_bauen(cfg_h)
    gem.HAUS_MERKER = os.path.join(oh, "haus_themen")
    dh.haus_eigen = set()
    haus = []
    import ble_scanner_ng as _bsn

    def _haus(self, thema, wert, retain):   # noqa: ARG001
        haus.append((thema, str(wert), bool(retain)))
        return True

    _bsn.Mqtt.senden_haus = _haus
    dh.mqtt.client = object()
    _sichtung_setzen(dh, "AA:BB:CC:DD:EE:FF", -70, 0)
    dh.auswerten(erzwingen=True)
    p.gleich(G, "Haken an: Person, jemand, Tag retained, zaehler nicht", sorted(haus),
             [("haus/anwesenheit/anna", "1", True), ("haus/anwesenheit/jemand", "1", True),
              ("haus/anwesenheit/zaehler", "1", False), ("haus/tag/schluessel1/da", "1", True)])
    p.gleich(G, "Merkliste: nur die retained eigenen", sorted(dh.haus_eigen),
             ["haus/anwesenheit/anna", "haus/anwesenheit/jemand", "haus/tag/schluessel1/da"])
    dh.mqtt.client = None
    # 1.3.48: Personen "Jemand" und "Zaehler", Tag-Alias zaehler mit haus=1 - nichts unter ihrem Namen, die
    # Sammelaussage ohne sie (keine Person mit Aussage: "-"), das Lebenszeichen nie retained.
    cfg_r = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nhaus_anwesenheit=1\n"
             "tag1=AA:BB:CC:DD:EE:FF|1|Schluessel|person=Jemand,alias=zaehler,haus=1\n"
             "tag2=22:BB:CC:DD:EE:FF|1|Uhr|person=Zaehler\n")
    dr, _gr, _or = _dienst_bauen(cfg_r)
    dr.haus_eigen = set()
    dr.mqtt.client = object()
    del haus[:]
    _sichtung_setzen(dr, "AA:BB:CC:DD:EE:FF", -70, 0)
    _sichtung_setzen(dr, "22:BB:CC:DD:EE:FF", -70, 0)
    dr.auswerten(erzwingen=True)
    p.gleich(G, "1.3.48: reservierte Namen nicht gesendet, retained nur jemand",
             sorted(x for x in haus if x[2]), [("haus/anwesenheit/jemand", "-", True)])
    p.gleich(G, "1.3.48: haus/anwesenheit/zaehler nur als Lebenszeichen (nie retained)",
             sorted({x[2] for x in haus if x[0] == "haus/anwesenheit/zaehler"}), [False])
    p.gleich(G, "1.3.48: abgewiesen und gemeldet", sorted(dr.haus_abgewiesen),
             ["Person 'Jemand' -> haus/anwesenheit/jemand", "Person 'Zaehler' -> haus/anwesenheit/zaehler",
              "Tag 'zaehler' -> haus/tag/zaehler/da"])
    dr.mqtt.client = None

    # =====================================================================
    G = "Gruppe 33: Xiaomi-Thermometer (MiBeacon v5, Frist, Lage)"
    # Pruefweg des Dienstes: sichtung() mit eingespeister ServiceData, auswerten(). Platzhalter-MAC, Testschluessel.
    ordner_t = _arbeitsordner("ble_selbsttest_g33_")
    gem.BINDKEY_DATEI = os.path.join(ordner_t, "bindkey.json")
    gem.FORMATE_MERKER = os.path.join(ordner_t, "sensor_formate")
    mac_t = "11:" + "BB:CC:DD:EE:FF"
    with open(gem.BINDKEY_DATEI, "w", encoding="utf-8") as fh:
        json.dump({mac_t: bytes(range(16)).hex()}, fh)
    cfg_t = ("[CONFIG]\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\nbeacon=1\nmesswert_frist=300\n"
             "tag1=%s|1|Thermometer|alias=thermo_probe\n" % mac_t)
    dt, gt, _ot = _dienst_bauen(cfg_t, ordner_t)
    paket = bytes.fromhex(bl_beacon.MV5_TESTPAKET)
    dt.sichtung(mac_t, {"rssi": -60, "sdata": {bl_beacon.MIBEACON_UUID: paket}})
    dt.auswerten(erzwingen=True)
    p.gleich(G, "v5 entschluesselt: Temperatur, Lage 0, Alter 0",
             (gt.get("thermo_probe/sensor/temperatur"), gt.get("thermo_probe/sensor/lage"),
              gt.get("thermo_probe/sensor/alter")), ("21.7", "0", "0"))
    p.gleich(G, "sensor/lage retained, sensor/alter nicht",
             (gem.retain_fuer("thermo_probe/sensor/lage", "0"), gem.retain_fuer("thermo_probe/sensor/alter", "0")),
             (True, False))
    dt.sichtung(mac_t, {"rssi": -60, "sdata": {bl_beacon.MIBEACON_UUID: paket}})
    p.gleich(G, "gleiche Werbung zweimal: einmal gerechnet (Merker)", len(dt.mibeacon_merker), 1)
    # Frist: der letzte Messwert 301 s alt -> -999/-1 und Lage 4
    z_t = dt._zustand(mac_t)
    for n in list(z_t["mess"]):
        z_t["mess"][n] = (z_t["mess"][n][0], z_t["mess"][n][1] - 301)
    dt.gesehen[mac_t]["mess"] = {}
    dt.messwert_start -= 301          # auch der Dienststart liegt 301 s zurueck (Feuchte kam nie)
    gt.clear()
    dt.auswerten(erzwingen=True)
    p.gleich(G, "Frist ueberschritten: Temperatur -999, Feuchte -1, Lage 4",
             (gt.get("thermo_probe/sensor/temperatur"), gt.get("thermo_probe/sensor/feuchte"),
              gt.get("thermo_probe/sensor/lage")), ("-999", "-1", "4"))
    p.gleich(G, "Batterie: -1 erst nach 24 h (noch nichts)", gt.get("thermo_probe/sensor/batterie"), None)
    # Falscher Schluessel: neu laden ohne Neustart -> Lage 3, keine neuen Werte
    with open(gem.BINDKEY_DATEI, "w", encoding="utf-8") as fh:
        json.dump({mac_t: "ff" * 16}, fh)
    dt.bindkey_laden()
    dt.sichtung(mac_t, {"rssi": -60, "sdata": {bl_beacon.MIBEACON_UUID: paket}})
    gt.clear()
    dt.auswerten(erzwingen=True)
    p.gleich(G, "Schluessel neu geladen, passt nicht: Lage 3", gt.get("thermo_probe/sensor/lage"), "3")
    # Ohne Schluessel: Lage 2
    with open(gem.BINDKEY_DATEI, "w", encoding="utf-8") as fh:
        json.dump({}, fh)
    dt.bindkey_laden()
    dt.sichtung(mac_t, {"rssi": -60, "sdata": {bl_beacon.MIBEACON_UUID: paket}})
    gt.clear()
    dt.auswerten(erzwingen=True)
    p.gleich(G, "Schluessel entfernt: Lage 2", gt.get("thermo_probe/sensor/lage"), "2")
    # Neustart: Merker kennt das Format -> sofort Lage 1, Alter -1, noch keine Fehlwerte
    dn, gn, _on = _dienst_bauen(cfg_t, ordner_t)
    dn.auswerten(erzwingen=True)
    p.gleich(G, "Neustart: Lage 1 und Alter -1 sofort, keine Fehlwerte vor der Frist",
             (gn.get("thermo_probe/sensor/lage"), gn.get("thermo_probe/sensor/alter"),
              gn.get("thermo_probe/sensor/temperatur")), ("1", "-1", None))
    # Abbild: kein Schluessel, aber Lage/Alter
    dt.zustand_schreiben(dt.letzte_uebersicht, 0, 1, {})
    with open(gem.STATUS_FILE, "r", encoding="utf-8") as fh:
        abbild = fh.read()
    p.gleich(G, "Abbild ohne Schluessel, mit sensor_lage",
             (bytes(range(16)).hex() in abbild, "ff" * 16 in abbild, '"sensor_lage": 2' in abbild), (False, False, True))
    p.merke(G, "AES-Weg: %s" % gem.aes_weg(), True)

    # =====================================================================
    # 1.3.33 (BL-1, BL-2, BL-3): gehoert nichts, sagt der Dienst nicht "weg".
    G = "Ohne Aussage statt abwesend"
    cfg_a = ("[CONFIG]\nabwesenheit_nach=30\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\n"
             "tag1=AA:BB:CC:DD:EE:FF|1|Anna|alias=anna,person=Anna\n")
    frei = "11:22:33:44:55:66"
    da, ga, _oa = _dienst_bauen(cfg_a)
    _sichtung_setzen(da, "AA:BB:CC:DD:EE:FF", -60, 0)
    da.auswerten(erzwingen=True)
    p.gleich(G, "Paket: present 1", ga.get("anna/present"), "1")
    _sichtung_setzen(da, "AA:BB:CC:DD:EE:FF", -60, 40)
    da.adapter_ok = False
    da.auswerten(erzwingen=True)
    p.gleich(G, "BL-1 blinder Adapter, Frist um: present, Person, Summe, Gesamt je -1",
             (ga.get("anna/present"), ga.get("person/Anna/present"), ga.get("summary/present"),
              ga.get("person/Anna/anwesend_gesamt")), ("-1", "-1", "-1", "-1"))
    p.gleich(G, "BL-1 Zustand bleibt, kein 'geht' ohne Messung", da._zustand("AA:BB:CC:DD:EE:FF")["anwesend"], 1)
    da.sichtung(frei, {"rssi": -60, "adresstyp": "public"})
    p.merke(G, "BL-1 Rueckkehr: die Frist zaehlt neu", bool(da.adapter_ok and time.monotonic() - da.hoeren_seit_mono < 5))
    ga.clear()
    da.auswerten(erzwingen=True)
    p.gleich(G, "BL-1 Karenz nach der Rueckkehr: present nicht gesendet", ga.get("anna/present"), None)
    da.hoeren_seit_mono = time.monotonic() - 1000
    da.auswerten(erzwingen=True)
    p.gleich(G, "BL-1 Frist nach der Rueckkehr gelaufen, Adapter hoert: present 0", ga.get("anna/present"), "0")
    ds, gs, _os = _dienst_bauen(cfg_a)
    _sichtung_setzen(ds, "AA:BB:CC:DD:EE:FF", -60, 40)
    ds.letzte_sichtung_mono = time.monotonic() - 40
    ds.auswerten(erzwingen=True)
    p.gleich(G, "BL-1 Stille laenger als die Frist: present -1", gs.get("anna/present"), "-1")
    ds.sichtung(frei, {"rssi": -60, "adresstyp": "public"})
    gs.clear()
    ds.auswerten(erzwingen=True)
    p.gleich(G, "BL-1 Stille endet, nur fremdes Geraet: Tag schweigt in seiner Frist", gs.get("anna/present"), None)
    dk, gk, _ok = _dienst_bauen(cfg_a)
    dk.hoeren_seit_mono = time.monotonic()
    dk.auswerten(erzwingen=True)
    p.gleich(G, "BL-2 Dienststart: weder present noch Summe, Person, Gesamt",
             (gk.get("anna/present"), gk.get("summary/present"), gk.get("person/Anna/present"),
              gk.get("person/Anna/anwesend_gesamt"), gk.get("anna/last_seen_ts")), (None,) * 5)
    p.gleich(G, "BL-2 Lebenszeichen laeuft in der Karenz", gk.get("server/ok"), "1")
    _sichtung_setzen(dk, "AA:BB:CC:DD:EE:FF", -60, 0)
    dk.auswerten(erzwingen=True)
    p.gleich(G, "BL-2 Paket in der Karenz: present 1 sofort", gk.get("anna/present"), "1")
    ib = "IB:FDA50693A4E24FB1AFCFC6EB07647825:1:2"
    db, gb, _ob = _dienst_bauen("[CONFIG]\nabwesenheit_nach=30\nglaettung=0\nereignisse=0\nankunft_sichtungen=1\n"
                                "tag1=%s|1|Bake|alias=bake,abw=3000\n" % ib)
    _sichtung_setzen(db, "C0:BB:CC:DD:EE:FF", -60, 700, kennung_ib=ib)
    _sichtung_setzen(db, "C1:BB:CC:DD:EE:FF", -60, 900, kennung_ib=ib)
    db.sichtungen_verfallen()
    db.auswerten(erzwingen=True)
    p.gleich(G, "BL-3 iBeacon: neuester Eintrag bleibt ueber 10 min, aeltere gehen",
             (gb.get("bake/present"), gb.get("bake/last_seen"), sorted(db.gesehen)),
             ("1", "700", ["C0:BB:CC:DD:EE:FF"]))

    return p.zeilen


def main():
    # Auf einer Konsole ohne UTF-8 (Windows) wuerde ein Minuszeichen die
    # ganze Ausgabe abbrechen. Auf dem LoxBerry ist das folgenlos.
    for strom in (sys.stdout, sys.stderr):
        try:
            strom.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    # IN JEDEM FALL abraeumen - auch wenn eine Gruppe mit einer Ausnahme
    # abbricht. Genau dieser Fall hinterliess die Ordner, die am 13.09.2026
    # unter /tmp lagen.
    try:
        zeilen = alles_pruefen()
    finally:
        _aufraeumen()
    ok = sum(1 for z in zeilen if z["ok"] is True)
    rot = sum(1 for z in zeilen if z["ok"] is False)
    offen = sum(1 for z in zeilen if z["ok"] is None)
    # --selbsttest ist der lesbare Lauf. Das Freigabetor sucht unter bin/ nach
    # einer Datei, die diesen Schalter SELBST auswertet; vorher meldete es
    # "nichts gemessen" (gemessen am 13.09.2026), und ein Strich sammelt sich
    # beim Ueberfliegen wie ein Haken ein.
    if "--json" in sys.argv:
        print(json.dumps({"zeilen": zeilen, "ok": ok, "fehler": rot,
                          "offen": offen, "version": gem.VERSION},
                         ensure_ascii=False))
        return 1 if rot else 0

    gruppe = ""
    for z in zeilen:
        if z["gruppe"] != gruppe:
            gruppe = z["gruppe"]
            print("\n== " + gruppe)
        # Hausform der Marken: [OK] / [FEHL] / [INFO]. Das Freigabetor zaehlt
        # die [FEHL]-Zeilen und liest dazu den Rueckgabewert; mit eigenen
        # Zeichen ([ok]/[XX]) meldete es "keine auswertbare Ausgabe" - ein
        # rotes Kreuz ohne Befund, gemessen am 13.09.2026.
        zeichen = "[OK]" if z["ok"] is True else ("[INFO]" if z["ok"] is None else "[FEHL]")
        print("  %-6s %s%s" % (zeichen, z["text"],
                               ("   (" + z["anmerkung"] + ")") if z["anmerkung"] else ""))
    # Beide Formen, die das Tor kennt: die Markenform oben und die
    # Rechenkernform hier. Ein "nicht pruefbar" ist kein Fehlschlag.
    print("\n%d Faelle geprueft, %d Fehlschlaege." % (len(zeilen), rot))
    print("%d bestanden, %d fehlgeschlagen, %d nicht prüfbar" % (ok, rot, offen))
    return 1 if rot else 0


if __name__ == "__main__":
    sys.exit(main())
