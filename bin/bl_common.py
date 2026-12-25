#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BLE-Scanner NG - gemeinsame Grundlagen fuer Dienst und Suchlauf

Pfade, Konfiguration und der eigentliche BlueZ-Zugriff liegen hier, damit
ble_scanner_ng.py und bl_discover.py dieselbe Sicht auf die Geraete haben.

Gescannt wird ueber die **D-Bus-Schnittstelle von BlueZ**. Die alte Fassung
benutzte pybluez (`bluetooth._bluetooth`) und rief `hciconfig` auf - beides
ist seit Jahren abgekuendigt, pybluez gibt es nur fuer Python 2. Der D-Bus-Weg
braucht kein zusaetzliches Paket: bluez, python3-dbus und python3-gi sind auf
LoxBerry 3 und 4 bereits im Grundsystem.

Grundlage ist das Plugin BLE-Scanner von Christian Woerstenfeld (2021.2.3,
Apache-Lizenz 2.0). Die Aenderungen stehen in NOTICE.
"""

import hmac
import json
import os
import re
import socket
import time


def lb_wurzel_ermitteln():
    """Den LoxBerry-Wurzelordner ohne festen Systempfad bestimmen.

    Vom eigenen Ablageort aufwaerts, bis ein Verzeichnis gefunden ist, das
    config/plugins, data/plugins UND config/system/general.json enthaelt.
    Rueckgabe "" heisst: keine Wurzel - jeder Aufrufer faengt das ab.

    BERICHTIGT IN 1.3.19. Bis 1.3.18 genuegten config/plugins und webfrontend.
    Genau diese Ordner hinterlaesst ein Pruefstand auf einem Arbeitsrechner;
    am 05.09.2026 hielt eine solche Suche dort das Laufwerk fuer einen LoxBerry
    und loeschte Daten (Regeln/06). Ein LoxBerry hat immer general.json, ein
    solcher Rest nie. In WSL gemessen (Pruefung-BLE-Scanner-1.3.19, Fall W1).
    """
    d = os.path.dirname(os.path.abspath(__file__))
    for _ in range(8):
        if os.path.isdir(os.path.join(d, "config", "plugins")) \
                and os.path.isdir(os.path.join(d, "data", "plugins")) \
                and os.path.isfile(os.path.join(d, "config", "system", "general.json")):
            return d
        eltern = os.path.dirname(d)
        if eltern == d:
            break
        d = eltern
    return ""


# ---------------------------------------------------------------------------
# Pfade - LoxBerry ersetzt die REPLACE-Marken bei der Installation
# ---------------------------------------------------------------------------

def _ordner_aus_ablageort():
    """Den Plugin-Ordnernamen aus dem eigenen Ablageort ableiten.

    Diese Datei liegt installiert unter <home>/bin/plugins/<ordner>/. Der
    Name des uebergeordneten Verzeichnisses IST der Ordnername.

    Bis 1.2.10 stand hier ein festes "ble_scanner_ng" als Rueckfall. Das war
    geraten: LoxBerry haengt bei einem Namenskonflikt 01, 02 ... an den
    Ordnernamen, und dann zeigte jeder Pfad auf eine fremde oder gar keine
    Installation - worauf konfiguration_lesen() stillschweigend die Vorgaben
    lieferte und der Dienst mit null Tags weiterlief. bl_lib.php leitet den
    Namen seit jeher ab; hier wird es jetzt genauso gemacht.
    """
    eltern = os.path.basename(os.path.dirname(os.path.abspath(__file__)))
    if eltern and eltern not in ("bin", "."):
        return eltern
    return "ble_scanner_ng"


PLUGIN_NAME = "REPLACELBPPLUGINDIR"
CONFIG_DIR = "REPLACELBPCONFIGDIR"
LOG_DIR = "REPLACELBPLOGDIR"
DATA_DIR = "REPLACELBPDATADIR"
_HOME_INSTALLIERT = "REPLACELBHOMEDIR"


def _ist_wurzel(d):
    """Traegt d config/plugins und data/plugins? (Fuer ein ausdruecklich
    genanntes LBHOMEDIR - general.json wird dort nicht verlangt, damit die
    Attrappen der Pruefwerkzeuge weiter tragen; Bauart tb_lbhome() der
    Linie Spotpreis-Tibber.)"""
    return bool(d) and os.path.isdir(os.path.join(d, "config", "plugins")) \
        and os.path.isdir(os.path.join(d, "data", "plugins"))


def _lage():
    """Wo liegt diese Datei, und darf sie die Anlage anfassen?

    Rueckgabe (installiert, wurzel, ordner, gefundene_wurzel).

    NEU IN 1.3.19 (Muster 3 der Nachlese). Bis 1.3.18 nahm ein ausgepacktes
    Archiv unterhalb einer echten Wurzel - oder mit LBHOMEDIR allein, wie es
    am Geraet in /etc/environment steht - Konfiguration, Daten, Protokoll und
    MQTT-Zugang DER ANLAGE: _ordner_aus_ablageort() lieferte fuer bin/ den
    festen Namen, und die Wurzelsuche fand die Anlage. Ein aus dem Archiv
    gestarteter Dienst lief dann neben dem echten, mit dessen Konfiguration
    (in WSL gemessen, Pruefung-BLE-Scanner-1.3.19, Faelle W3 und W4).

    Die Anlage gilt nur, wenn
      * der Installer die Platzhalter ersetzt hat (installiert), oder
      * LBHOMEDIR UND LBPPLUGINDIR ausdruecklich gesetzt sind (so arbeiten
        die Pruefwerkzeuge mit ihrer Attrappe), oder
      * diese Datei physisch unter <wurzel>/bin/plugins/<ordner> liegt.
    Sonst arbeitet alles im eigenen Baum, und der Dienst startet nicht.
    """
    hier = os.path.dirname(os.path.abspath(__file__))
    gefunden = lb_wurzel_ermitteln()
    if not any(x.startswith("REPLACE") for x in (PLUGIN_NAME, CONFIG_DIR, LOG_DIR, DATA_DIR)):
        wurzel = "" if _HOME_INSTALLIERT.startswith("REPLACE") else _HOME_INSTALLIERT
        if not _ist_wurzel(wurzel):
            env = os.environ.get("LBHOMEDIR", "")
            wurzel = env if _ist_wurzel(env) else gefunden
        return True, wurzel, PLUGIN_NAME, gefunden
    env_home = os.environ.get("LBHOMEDIR", "").rstrip("/")
    env_ordner = os.path.basename(os.environ.get("LBPPLUGINDIR", "").rstrip("/"))
    if _ist_wurzel(env_home) and env_ordner not in ("", ".", "bin", "plugins", "html",
                                                    "htmlauth", "webfrontend"):
        return True, env_home, env_ordner, gefunden
    if gefunden:
        soll = os.path.join(gefunden, "bin", "plugins", os.path.basename(hier))
        if os.path.realpath(soll) == os.path.realpath(hier):
            return True, gefunden, os.path.basename(hier), gefunden
    return False, "", "", gefunden or (env_home if _ist_wurzel(env_home) else "")


INSTALLIERT, HOME_DIR, _ORDNER, ARCHIV_WURZEL = _lage()
if INSTALLIERT:
    if PLUGIN_NAME.startswith("REPLACE"):
        PLUGIN_NAME = _ORDNER
        CONFIG_DIR = os.path.join(HOME_DIR, "config", "plugins", _ORDNER)
        LOG_DIR = os.path.join(HOME_DIR, "log", "plugins", _ORDNER)
        DATA_DIR = os.path.join(HOME_DIR, "data", "plugins", _ORDNER)
    ARCHIV_WURZEL = ""
else:
    # Ausgepacktes Archiv, Pruefordner oder Entwicklungsbaum: alles bleibt
    # im eigenen Baum. Bis 1.3.18 wurden die Pfade hier mit leerer Wurzel
    # zusammengesetzt und lauteten /config/plugins/..., /data/plugins/... -
    # absolute Pfade ab der Laufwerkswurzel (Fall W2).
    _BASIS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    PLUGIN_NAME = _ordner_aus_ablageort()
    CONFIG_DIR = os.path.join(_BASIS, "config")
    LOG_DIR = os.path.join(_BASIS, "log")
    DATA_DIR = os.path.join(_BASIS, "data")

CONFIG_FILE = os.path.join(CONFIG_DIR, "ble_scanner_ng.cfg")
VERLAUF_FILE = os.path.join(DATA_DIR, "verlauf.csv")

# Merker des einmaligen Abraeumens und das zuletzt benutzte Themenpraefix
# (ble_scanner_ng.py, Mqtt-Aufraeumen). Beide im Datenordner: purge_installation
# loescht ihn bei jedem Update, danach wird einmal neu nachgesehen - das ist
# gewollt und kostet eine Rueckfrage beim Broker.
ALTLAST_MERKER = os.path.join(DATA_DIR, "retain_altlast")
# Gruppe 33: die erkannten Messformate je Tag ("<kennung>=<format>" je Zeile) - nach einem Neustart geht fuer
# diese Tags sofort sensor/lage 1 hinaus (statt der zurueckbehaltenen Lage 0 des vorigen Laufs).
FORMATE_MERKER = os.path.join(DATA_DIR, "sensor_formate")
PRAEFIX_DATEI = os.path.join(DATA_DIR, "mqtt_praefix")

# Sperrdatei des Dienstes (seit 1.3.20, Regeln/03 "Ein Dauerlaeufer nimmt eine
# Sperrdatei"): ein zweiter Dienst geht mit einem Satz und Rueckgabe 3.
SPERR_DATEI = os.path.join(DATA_DIR, "dienst.lock")

# Die Abo-Datei des MQTT-Gateways (seit 1.3.20, Bauart Einspeisebremse
# eb_abo_datei()): das Gateway V1 liest config/plugins/<ordner>/
# mqtt_subscriptions.cfg und abonniert jede Zeile. Bis 1.3.19 musste der
# Anwender <praefix>/# von Hand eintragen, und nach einem Praefixwechsel stand
# dort das alte (Pruefung 29.09.2026, MQTT 6).
ABO_DATEI = os.path.join(CONFIG_DIR, "mqtt_subscriptions.cfg")


def abo_datei_nachziehen(praefix):
    """mqtt_subscriptions.cfg auf "<praefix>/#" bringen - NUR wenn sie abweicht.

    Rueckgabe: (geschrieben, fehlertext). Dieselbe Regel wie
    bl_abo_datei() in bl_lib.php (die Oberflaeche ruft sie beim Speichern).
    """
    soll = str(praefix or "").strip("/") + "/#"
    if soll == "/#":
        return False, "kein Praefix"
    try:
        with open(ABO_DATEI, "r", encoding="utf-8") as fh:
            if fh.read() == soll + "\n":
                return False, ""
    except OSError:
        pass
    if not os.path.isdir(CONFIG_DIR):
        return False, "Konfigurationsordner fehlt"
    temp = ABO_DATEI + ".tmp.%d" % os.getpid()
    try:
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(soll + "\n")
        os.chmod(temp, 0o644)
        os.replace(temp, ABO_DATEI)
    except OSError as fehler:
        try:
            os.unlink(temp)
        except OSError:
            pass
        return False, str(fehler)
    return True, ""

# Die Ramdisk-Dateien tragen seit 1.3.19 den ORDNERNAMEN. Bis 1.3.18 hiessen
# sie fest ble_scanner_ng_status.json/_steuer.json - eine Zweitinstallation
# (Ordner ble_scanner_ng01) schrieb ihr Abbild ueber das der ersten, und ein
# Testmodus-Auftrag der einen Oberflaeche landete beim Dienst der anderen (in
# WSL gemessen, Pruefung-BLE-Scanner-1.3.19, Faelle Z2 bis Z6). Fuer die
# gewoehnliche Installation (Ordner ble_scanner_ng) bleibt der Name derselbe.
# Entschieden vom Hausherrn am 26.09.2026.
ALTER_RAMDISK_NAME = "ble_scanner_ng"
_SHM = "/run/shm" if os.path.isdir("/run/shm") else "/tmp"
if INSTALLIERT:
    _RAM = re.sub(r"[^A-Za-z0-9_-]", "_", PLUGIN_NAME) or ALTER_RAMDISK_NAME
    STATUS_FILE = _SHM + "/" + _RAM + "_status.json"
    STEUER_FILE = _SHM + "/" + _RAM + "_steuer.json"
else:
    # Nicht die Dateien der Anlage: die Ramdisk-Namen sind fest und fuer
    # jede Installation dieselben.
    STATUS_FILE = os.path.join(DATA_DIR, "ble_scanner_ng_status.json")
    STEUER_FILE = os.path.join(DATA_DIR, "ble_scanner_ng_steuer.json")


# ---------------------------------------------------------------------------
# Fassungsnummer - EINE Quelle
# ---------------------------------------------------------------------------
#
# Bis 1.2.10 stand hier eine zweite, von Hand gepflegte Zahl. Sie war
# 1.2.0, waehrend plugin.cfg 1.2.10 und release.cfg 1.2.9 sagten - drei
# verschiedene Fassungen in einem Archiv, und die aus dieser Datei landete im
# Protokoll und in der Zustandsdatei. Wer damit Hilfe suchte, nannte eine
# Fassung, die es seit acht Staenden nicht mehr gab.
#
# Jetzt schreibt postinstall.sh die Nummer, die der Installer ihm uebergibt
# ($PVERSION), nach <configdir>/fassung.txt. Das ist der einzige Ort, den
# beide Seiten (Python und PHP) lesen. Die Konstante darunter ist nur der
# Rueckfall fuer den nicht installierten Zustand; der Reiter Test misst
# nach, ob beide uebereinstimmen.

# Letzte Rueckfallebene. Sie soll NIE zu sehen sein - und genau deshalb ist
# sie eine Falle: bis 1.3.11 stand hier unveraendert "1.3.0", waehrend das
# Plugin bei 1.3.11 war. Gemessen am 13.09.2026 im Sandkasten: der Dienst
# meldete "BLE-Scanner NG 1.3.0 startet". Auf einer Installation fiel es nicht
# auf, weil fassung.txt davorsteht; im ausgepackten Archiv und in jedem
# Pruefstand stand die falsche Nummer. Werkzeuge/fassung_setzen.py kennt diese
# Konstante nicht (gemessen: 0 Treffer), sie wandert also bei keinem Anheben
# mit.
#
# Deshalb kommt jetzt die plugin.cfg davor: die gibt es im ausgepackten Archiv
# (und nur dort - der Installer kopiert sie nirgendwohin), und sie wird von
# fassung_setzen.py gepflegt. Damit ist die Konstante nur noch fuer den Fall
# da, dass beides fehlt.
#
# UND GENAU DAS IST IN 1.3.13 WIEDER PASSIERT: die Konstante blieb auf
# "1.3.12" stehen, waehrend die Linie auf 1.3.13 ging - nachgemessen am
# 13.09.2026 beim Bauen von 1.3.14, da hinkte sie schon zwei Nummern. Der
# Kommentar darueber hat den Rueckfall vorhergesagt und ihn nicht verhindert,
# weil er nur eine Bitte ist.
#
# UND IN 1.3.20 NOCH EINMAL: "1.3.19" neben plugin.cfg 1.3.20 (Pruefung
# 29.09.2026, C12; im Pruefbaum ging server/version 1.3.19 retained hinaus).
# Seither steht hier KEINE Nummer mehr. Fehlen fassung.txt und plugin.cfg,
# ist die Fassung nicht feststellbar - und genau das wird dann gesagt: leer
# statt erfunden. Der Dienst sendet server/version dann als "-" (Entscheidung
# 5), und bl_fassung() in bl_lib.php liefert ebenfalls leer.
VERSION_RUECKFALL = ""


def fassung():
    """Fassungsnummer - in dieser Reihenfolge:

    1. <configdir>/fassung.txt   - von postinstall.sh aus $PVERSION geschrieben;
                                   das ist der Stand, der INSTALLIERT ist.
    2. plugin.cfg neben dem Plugin - gibt es nur im ausgepackten Archiv.
    3. die Konstante oben        - soll nie gebraucht werden.
    """
    try:
        with open(os.path.join(CONFIG_DIR, "fassung.txt"),
                  "r", encoding="utf-8") as fh:
            wert = fh.read().strip()
        if re.fullmatch(r"\d+(\.\d+){0,3}", wert):
            return wert
    except OSError:
        pass
    # Zwei Ebenen ueber bin/ liegt im Archiv die plugin.cfg.
    try:
        pfad = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "plugin.cfg")
        with open(pfad, "r", encoding="utf-8", errors="replace") as fh:
            for zeile in fh:
                m = re.match(r"\s*VERSION\s*=\s*([0-9.]+)", zeile)
                if m:
                    return m.group(1).strip()
    except OSError:
        pass
    return VERSION_RUECKFALL


VERSION = fassung()


# ---------------------------------------------------------------------------
# Konfiguration
# ---------------------------------------------------------------------------
#
# ACHTUNG: diese Liste muss Schluessel fuer Schluessel zu bl_defaults() in
# webfrontend/htmlauth/bl_lib.php passen. bl_config_write() baut die Datei
# vollstaendig aus bl_defaults() neu auf - ein Schluessel, den nur diese
# Seite kennt, ist nach dem naechsten Speichern weg. Der Reiter Test misst
# die Uebereinstimmung nach (Pruefzeile "Vorgabewerte").

VORGABEN = {
    # -- Grundlage
    "adapter": "hci0",
    "themenpraefix": "blescanner",
    "mqtt": "1",
    "http_push": "0",
    # -- 1.3.41 (Punkt G1, Entscheidung des Hausherrn 11.11.2026): Verbindung zum Miniserver fuer den HTTP-Weg,
    #    "auto" = wie LoxBerry (Preferhttps/Transport in general.json), "0" unverschluesselt, "1" verschluesselt.
    #    Fehlt der Schluessel (Aktualisierungsfall), gilt "auto"; ein stehendes "0" bleibt (G3).
    "tls": "auto",
    "loxberry_id": "",
    "intervall": "5",
    "abwesenheit_nach": "30",
    "aktualisierung": "60",
    "rssi_nah": "-65",
    "rssi_mittel": "-85",
    # -- neu in 1.3.0: Anwesenheit ruhiger machen
    "rssi_minimum": "-100",       # schwaechere Pakete zaehlen nicht als Sichtung
    "ankunft_sichtungen": "1",    # so viele Sichtungen, bevor "anwesend" gilt
    "glaettung": "1",             # RSSI mitteln statt letzten Wert nehmen
    "glaettung_fenster": "5",     # so viele Messungen in den Median
    "hysterese_db": "3",          # Stufenwechsel erst ab dieser Ueberschreitung
    # -- Betrieb
    "betriebsart": "signal",      # signal | abfrage
    "wachhund": "1",              # Adapter wiederbeleben, wenn nichts mehr kommt
    "wachhund_stille": "300",     # Sekunden ohne JEDE Sichtung
    "discovery_rssi": "0",        # 0 = aus, sonst Grenze im BlueZ-Filter
    "log_kappung_kb": "500",      # Protokoll ab dieser Groesse kuerzen
    # -- Aufzeichnung
    "ereignisse": "1",
    "ereignisse_tage": "7",
    # -- Mehrere Scanner
    "scanner_name": "",           # leer = Rechnername
    "scanner_themen": "0",        # zweiten Themenzweig je Scanner senden
    "raum": "0",                  # Raumzuordnung aus mehreren Scannern bilden
    "raum_hysterese_db": "5",
    "raum_ausgleich_db": "0",     # Ausgleich DIESES Scanners
    # -- Personen und Raeume (1.3.36, ab Werk AUS, wirkt nur mit raum=1): person/<P>/raum, person/<P>/raum_seit,
    #    summary/raum/<R>/anzahl und summary/raum/<R>/namen aus der Raumzuordnung der Tags einer Person.
    "raum_personen": "0",
    # -- 1.3.38 (K13, ab Werk AUS, wirkt nur mit raum=1): eine frische Meldung eines Raum-Empfaengers (ESPresense oder
    #    weiterer LoxBerry) zu einem ausdruecklich zugeordneten Tag mit rssi >= rssi_minimum haelt den Tag anwesend;
    #    person/<P>/quelle sagt dann "empfaenger".
    "raum_anwesenheit": "0",
    # -- ESPresense-Empfaenger in der Raumzuordnung (1.3.36, ab Werk AUS): ESP32-Knoten mit der freien
    #    Firmware ESPresense melden <praefix>/devices/<Kennung>/<Raum> mit rssi als JSON; gelesen wird nur
    #    bei eingeschalteter Raumzuordnung. Zuordnung "<ESPresense-Kennung>=<Tag-Alias>, ...".
    "espresense": "0",
    "espresense_praefix": "espresense",
    "espresense_zuordnung": "",
    # -- Abgeleitete Werte
    "entfernung": "0",            # Entfernungsschaetzung veroeffentlichen
    "daempfung": "2.5",           # Pfadverlustexponent n
    "beacon": "1",                # Werbedaten dekodieren (iBeacon, Eddystone, ...)
    # -- Batterie ueber GATT (stoert den Scan - deshalb ab Werk aus)
    "batterie": "0",
    "batterie_uhrzeit": "04:00",
    # -- Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026,
    #    Anwesenheit-1): ab Werk AUS - eine eingerichtete Anlage sendet nach
    #    dem Update nichts Neues. Die Zuordnung "<WLAN-Name>=<Person>, ...".
    "wlan_kopplung": "0",
    "wlan_zuordnung": "",
    # -- Gruppe 13 (1.3.28): Befehlsbruecke (beide Haken ab Werk aus - jeder im Heimnetz kann ueber den
    #    UDP-Eingang des MQTT-Gateways senden), Haus-Themen nach Nr. 15 (ab Werk aus), BTHome v2 (ab Werk 0;
    #    die mitgelieferte Paket-cfg traegt 1, also nur eine Neuinstallation an), IRK-Aufloesung (ab Werk aus).
    "befehle_mqtt_ein": "0",
    "befehle_eingreifend_ein": "0",
    "haus_anwesenheit": "0",
    # -- 1.3.45: haus/klima/<name>/... fuer erkannte Thermometer (Regeln/07 Nr. 15), ab Werk aus
    "haus_klima": "0",
    "bthome": "0",
    "irk_aufloesen": "0",
    # -- Gruppe 33 (1.3.29): Frist der Messwerte (s, 300-21600; danach Temperatur -999, Feuchte -1, Lage 4)
    #    und die Vorwahl der Region im Bind-Key-Abruf aus der Xiaomi-Cloud (kein Geheimnis).
    "messwert_frist": "1800",
    "xiaomi_region": "de",
    "schaubild_takt": "10",
    "schaubild_steuern": "0",
}

# Erlaubte Schluessel der Zusatzangaben je Tag (viertes Feld der Tag-Zeile).
# B19 (Gruppe 13): "min" und "raum" las der Dienst nie (nur _tagzahl(..., "abw", ...); "raum" ist der
# globale Schalter). Sie sind ALTOPTIONEN: beim Lesen als Zusatzangabe erkannt (damit die Zeile nicht als
# Kommentar missdeutet wird), sonst uebergangen; die Oberflaeche verwirft sie beim Speichern mit Hinweis.
# V12: "haus" (=1) gibt den Tag fuer haus/tag/<name>/da frei.
# 1.3.45: "klima" (=<name>) meldet ein Thermometer unter haus/klima/<name>/... (nur mit haus_klima=1).
TAG_OPTIONEN = ("abw", "ref", "alias", "person", "batt", "haus", "klima")
ALTOPTIONEN = ("min", "raum")

# Zweignamen, die der Themenbaum selbst belegt. Ein Tag-Alias darf NICHT so
# heissen, sonst kollidiert "<alias>/present" mit "summary/present" und die
# Retain-Tabelle unten ordnet das Thema dem falschen Stamm zu. Die Oberflaeche
# weist einen solchen Alias ab und sagt es.
# F2 (Gruppe 13): "status" (status/zaehler, status/befehle) und "befehl" (die Befehlsbruecke abonniert
# <praefix>/befehl/#; ein Tag mit dem Alias "befehl" saehe dort wie Befehle aus).
RESERVIERTE_ZWEIGE = ("server", "summary", "person", "scanner", "sensor", "status", "befehl")


# ---------------------------------------------------------------------------
# Retain je Thema - Hausstandard seit 03.09.2026
# ---------------------------------------------------------------------------
#
# "Zustaende retained, Messwerte mit Zeitbezug nicht, das Lebenszeichen nie."
#
# Bis 1.3.11 ging ALLES zurueckbehalten hinaus - senden() hatte retain=True
# als Vorgabe, und _senden() hat den Wert nie mitgegeben. Damit war auch
# server/ts retained, also das Lebenszeichen: zurueckbehalten zeigt es auf
# Dauer "lebt", und genau dafuer ist es nicht da. Gemessen am 13.09.2026 am
# Gerät: unter blescanner/# lag gar nichts zurueckbehalten, weil der Dienst
# dort nie gearbeitet hat - der Fehler war also noch ohne Folgen, aber im
# Quelltext vorhanden.
#
# Drei Regeln, die der Hausstandard dazu ausdruecklich nennt:
#   * Entschieden wird je THEMENSTAMM, nicht je Aufruf. Ein Aufruf, der
#     Lebenszeichen und Zustand zusammen schickt, koennte sonst nur eines
#     von beiden richtig machen.
#   * Ein Thema ohne Eintrag in dieser Tabelle geht FLUECHTIG hinaus. Was
#     niemand eingeordnet hat, darf nicht auf Dauer im Broker stehen.
#   * Ein LEERER Wert geht nie retained hinaus - eine leere Nutzlast loescht
#     ein zurueckbehaltenes Thema. Themen, die regelmaessig leer sind
#     (summary/names, wenn niemand da ist), stehen deshalb ohnehin auf False.
#
# Die Tabelle ist die EINE Quelle: die Oberflaeche liest sie ueber
# bl_lesen.py --vorgaben und zeigt sie in der Thementabelle an; eine
# Pruefzeile im Reiter Test haelt beide Seiten und den Sendecode gegeneinander.
RETAIN = {
    # -- Zustaende je Tag: retained, damit Loxone nach einem Neustart des
    #    Miniservers oder des Gateways sofort den Stand hat.
    "present":        True,
    "level":          True,
    "name":           True,
    "raum":           True,
    # -- Zeitstempel: retained. Ein ABSOLUTER Zeitstempel kann nicht
    #    "aktuell erscheinen" - er sagt genau, wann. Loxone rechnet das
    #    Alter daraus selbst; ohne Retain fehlte die Angabe nach jedem
    #    Neustart des Miniservers.
    "last_seen_ts":   True,
    "present_since":  True,
    "battery_ts":     True,
    "raum_seit":      True,
    # -- Batteriestand: retained. Abwaegung, und sie steht hier, weil sie
    #    nicht selbsterklaerend ist: der Wert entsteht einmal taeglich ueber
    #    eine Verbindung (batterie_uhrzeit). Ohne Retain fehlte er nach einem
    #    Neustart des Miniservers bis zu 24 Stunden - und der Zweck, vor der
    #    leeren Knopfzelle zu warnen, waere dahin. Als "zuletzt gueltiger
    #    Wert" samt eigenem Zeitstempel daneben kann er nicht fuer aktuell
    #    gehalten werden. Der laufend aus den Werbedaten gelesene
    #    Spannungswert ist dagegen ein Messwert und steht unter "sensor".
    "battery":        True,
    # -- Letzter Wille: retained, und nur er (Regeln/07, entschieden am
    #    18.09.2026). online=1 beim Verbinden - auch nach jeder
    #    Neuverbindung - und online=0 als Letzter Wille stehen auf DEMSELBEN
    #    Thema; die 0 setzt der Broker selbst, auch bei einem Absturz. Die
    #    Deinstallation raeumt das Thema ab (ble_scanner_ng.py --mqtt-leeren).
    "server/online":          True,
    # -- Aussagen des Dienstes ueber sich selbst: NIE retained (Regeln/07,
    #    entschieden am 19.09.2026). server/ok ist der Name, den der Hausherr
    #    am 18.09.2026 ausdruecklich ausgenommen hat; server/adapter_ok stellt
    #    der Dienst aus ausbleibenden Sichtungen und eigenen D-Bus-Fehlern
    #    fest, nicht der Adapter (Wachhund, stoerung_melden) - ein
    #    Ausfallmerker der Geraeteschnittstelle. Stirbt der Dienst, stuenden
    #    beide retained auf 1, und nach einem Neustart von Broker oder Gateway
    #    laese Loxone "in Ordnung" von einem Dienst, der nicht mehr laeuft.
    #    Bis 1.3.18 retained; der Altwert wird einmal abgeraeumt und
    #    nachgelesen (Mqtt-Aufraeumen in ble_scanner_ng.py).
    "server/ok":              False,
    "server/adapter_ok":      False,
    # -- Bleiben retained, weil sie auch nach dem Tod des Dienstes wahr
    #    bleiben: der absolute Zeitpunkt der letzten Sichtung, die
    #    installierte Fassung und der Name dieses Scanners.
    "server/letzte_sichtung": True,
    "server/version":         True,
    "server/scanner":         True,
    # -- Zusammenfassung: Zaehlwerte sind Zustaende
    "summary/present":      True,
    "summary/tags":         True,
    "summary/tags_gesamt":  True,
    # -- Personen
    "person/present":       True,
    "person/last_seen_ts":  True,
    # -- Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026): beides
    #    Zustaende, nie leer ("-" ohne Aussage, Entscheidung 5).
    "person/anwesend_gesamt": True,
    "person/quelle":          True,
    # -- Personen und Raeume (1.3.36, raum_personen): der Raum einer Person und seit wann sind Zustaende; die Zahl
    #    der Personen je Raum ebenso. Die Namensliste je Raum ist regelmaessig leer und geht deshalb fluechtig
    #    hinaus (wie summary/names) - die Zahl daneben ist der retained Weg.
    "person/raum":            True,
    "person/raum_seit":       True,
    "summary/raum/anzahl":    True,
    "summary/raum/namen":     False,
    # -- zweiter Themenzweig je Scanner
    "scanner/present":      True,

    # -- Messwerte mit Zeitbezug: NICHT retained. Nach einem Ausfall darf
    #    kein alter Wert als aktuell erscheinen; der virtuelle Eingang traegt
    #    dann seinen Fehlwert nach Ablauf.
    "rssi":          False,
    "rssi_avg":      False,
    "distance":      False,
    "sensor":        False,      # Temperatur, Feuchte, Druck, Spannung
    # Gruppe 33 (1.3.29): die Lage der Messwerte eines Thermometers ist ein Zustand (0 frisch ... 5 alte Form) -
    # retained; gilt nur zusammen mit server/online (ein toter Dienst laesst die letzte Lage stehen).
    "sensor/lage":   True,
    "scanner/rssi":  False,
    # -- last_seen ist eine DAUER und altert damit von selbst. Zurueckbehalten
    #    waere "vor 3 s gesehen" nach einer Woche noch zu lesen. Der
    #    zugehoerige Zeitstempel last_seen_ts ist der retained Weg.
    "last_seen":     False,
    # -- Das Lebenszeichen: NIE retained.
    "server/ts":     False,
    # -- Regelmaessig leer (niemand anwesend). Eine leere Nutzlast loescht ein
    #    retained Thema; die Zahl derselben Sache (summary/present) ist der
    #    retained Weg und ist nie leer.
    "summary/names": False,
    # -- Gruppe 13 (1.3.28): das neue Lebenszeichen fuer Loxone (hoechstens alle 30 s, 0-999, laeuft um) -
    #    NIE retained, wie server/ts; je Scanner zusaetzlich scanner/<name>/status/zaehler (E9).
    "status/zaehler":  False,
    "scanner/zaehler": False,
    # -- Ereignisse und Einmalwerte: ein BTHome-Taster (V2) und das Ergebnis einer Kalibrierung (E5)
    #    sind kein Zustand. Zurueckbehalten loeste ein alter Tastendruck nach jedem Neustart erneut aus.
    "button":          False,
    "kalibrierung":    False,
}


def thema_stamm(unterthema):
    """Aus einem Thema den Stamm machen, unter dem RETAIN es fuehrt.

    Nimmt sowohl ein fertiges Thema als auch ein Muster aus dem Quelltext
    ("{0}/present"), damit die Pruefzeile im Reiter Test denselben Weg geht
    wie der Dienst. Platzhalter der Form {0} werden verworfen.

        AABBCCDDEEFF/present          -> present
        AABBCCDDEEFF/sensor/temperatur-> sensor
        server/ts                     -> server/ts
        person/Anna/present           -> person/present
        scanner/haus/AABBCC/rssi      -> scanner/rssi
    """
    teile = [x for x in str(unterthema or "").split("/")
             if x and not re.fullmatch(r"\{\d\}", x)]
    if not teile:
        return ""
    if "sensor" in teile:
        # Gruppe 33: sensor/lage ist ein eigener Stamm (retained), alle anderen Messwerte "sensor".
        return "sensor/lage" if teile[-1] == "lage" else "sensor"
    if teile[0] == "summary" and len(teile) >= 3 and teile[1] == "raum":
        # 1.3.36: summary/raum/<R>/anzahl -> summary/raum/anzahl (das Muster "summary/raum/{0}/anzahl" ebenso)
        return "summary/raum/" + teile[-1]
    if teile[0] in ("server", "summary", "status"):
        return teile[0] + "/" + (teile[1] if len(teile) > 1 else "")
    if teile[0] in ("person", "scanner"):
        return teile[0] + "/" + teile[-1]
    return teile[-1]


def alte_ramdisk_namen_uebernehmen():
    """Einmal beim Dienststart: die Ramdisk-Dateien unter dem alten, festen
    Namen uebernehmen bzw. aufraeumen - NUR, wenn sie dieser Installation
    gehoeren (seit 1.3.19).

    Gehoeren heisst: dieser Ordner heisst anders als ble_scanner_ng, UND es
    gibt keine Installation unter config/plugins/ble_scanner_ng - dann kann
    die Datei unter dem alten Namen nur von dieser Installation stammen (vor
    dem Update). Gibt es die Erstinstallation, gehoert sie ihr und bleibt
    unberuehrt. Das Abbild wird entfernt (der Dienst schreibt es in jedem
    Durchlauf neu), ein Auftrag wird unter den neuen Namen verschoben - er
    gilt ohnehin nur 60 Sekunden (steuerdatei_lesen()).
    Rueckgabe: Liste der Aenderungen, fuer das Protokoll.
    """
    if not INSTALLIERT or not HOME_DIR or _RAM == ALTER_RAMDISK_NAME:
        return []
    if os.path.isdir(os.path.join(HOME_DIR, "config", "plugins", ALTER_RAMDISK_NAME)):
        return []
    aus = []
    for rest in ("_status.json", "_status.json.tmp"):
        alt = _SHM + "/" + ALTER_RAMDISK_NAME + rest
        try:
            os.unlink(alt)
            aus.append("entfernt " + alt)
        except OSError:
            pass
    alt = _SHM + "/" + ALTER_RAMDISK_NAME + "_steuer.json"
    if os.path.isfile(alt):
        try:
            if os.path.exists(STEUER_FILE):
                os.unlink(alt)
                aus.append("entfernt " + alt)
            else:
                os.replace(alt, STEUER_FILE)
                aus.append("uebernommen " + alt + " -> " + STEUER_FILE)
        except OSError:
            pass
    return aus


def stamm_der_linie(rest, scanner):
    """Gehoert <praefix>/<rest> zu dieser Linie? Rueckgabe: Stamm oder "".

    Fuer das Abraeumen am Broker (ble_scanner_ng.py: Altlasten, altes
    Praefix, --mqtt-leeren). Zur Linie gehoert, was einen Stamm aus RETAIN
    traegt - retained wie fluechtig, denn bis 1.3.11 ging jedes Thema
    retained hinaus. Ausgenommen ist scanner/<anderer>/...: mehrere Scanner
    teilen sich ein Praefix, und deren Themen gehoeren dem anderen.
    Ein Thema ohne bekannten Stamm (fremd) bleibt stehen.
    """
    teile = str(rest or "").split("/")
    if teile and teile[0] == "scanner" and (len(teile) < 2 or teile[1] != scanner):
        return ""
    stamm = thema_stamm(rest)
    return stamm if stamm in RETAIN else ""


def retain_fuer(unterthema, wert=""):
    """Geht dieses Thema zurueckbehalten hinaus?

    Ein leerer Wert NIE - er wuerde ein vorhandenes retained Thema loeschen,
    und dafuer gibt es den eigenen Weg Mqtt.loeschen(). Ein unbekannter Stamm
    ebenfalls nicht.
    """
    if str(wert) == "":
        return False
    return bool(RETAIN.get(thema_stamm(unterthema), False))


# ---------------------------------------------------------------------------
# Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026, Anwesenheit-1)
# ---------------------------------------------------------------------------
#
# Das Praefix des WiFi-Scanners ist dort fest: bin/check.pl sendet
# "wifi_ng/" . mqtt_topic_name(<Name>) retained (0/1) und je Lauf
# wifi_ng/status/ok und wifi_ng/status/ts ohne Retain; der Listener haelt
# wifi_ng/status/interval (Minuten) retained (LoxBerry-Plugin-WiFi-Scanner-NG
# 3.2.9, check.pl:731-762, mqtt_listener.pl:309). Gekoppelt wird nur ueber
# diese Themen, nie ueber Dateien der anderen Linie.
WLAN_PRAEFIX = "wifi_ng"

_ZUORDNUNG_PAAR = re.compile(r"^([A-Za-z0-9_-]{1,40})\s*=\s*([A-Za-z0-9_-]{1,40})$")


def wlan_zuordnung_lesen(text):
    """"Anna_Handy=Anna, Bernd=Bernd" -> [("Anna_Handy", "Anna"), ("Bernd", "Bernd")].

    Links der Name, unter dem der WiFi-Scanner die Person sendet
    (wifi_ng/<Name>), rechts die Person dieses Plugins (person/<Name>/...).
    Ein Paar, das nicht so aussieht, wird uebergangen - die Oberflaeche weist
    es beim Speichern ab; hier kommt nur an, was von Hand in der Datei steht.
    Doppelte Namen: das erste Paar gilt.
    """
    aus = []
    wl = set()
    pe = set()
    for stueck in str(text or "").split(","):
        m = _ZUORDNUNG_PAAR.match(stueck.strip())
        if not m or m.group(1) in wl or m.group(2) in pe:
            continue
        wl.add(m.group(1))
        pe.add(m.group(2))
        aus.append((m.group(1), m.group(2)))
    return aus[:20]


# ESPresense (1.3.36): eine Kennung, wie ESPresense sie im Thema fuehrt - z. B.
# "iBeacon:e5ca1ade-f007-ba11-0000-000000000000-100-1", "irk:..." oder ein selbst
# vergebener Name. Ein Raum, wie er im Knoten eingetragen ist.
ES_KENNUNG = re.compile(r"^[A-Za-z0-9:._-]{1,80}$")
ES_RAUM = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_ES_PAAR = re.compile(r"^([A-Za-z0-9:._-]{1,80})\s*=\s*([A-Za-z0-9_-]{1,40})$")


def es_zuordnung_lesen(text):
    """"iBeacon:abc-1-1=schluessel1, irk:12ab=uhr" -> [("iBeacon:abc-1-1", "schluessel1"), ...].

    Links die Kennung aus ESPresense (espresense/devices/<Kennung>/<Raum>),
    rechts der Alias eines Tags dieses Plugins. Dieselbe Regel wie
    wlan_zuordnung_lesen(): ein Paar, das nicht so aussieht, wird uebergangen
    (die Oberflaeche weist es beim Speichern ab), doppelte Namen: das erste
    Paar gilt, hoechstens 20.
    """
    aus = []
    links = set()
    rechts = set()
    for stueck in str(text or "").split(","):
        m = _ES_PAAR.match(stueck.strip())
        if not m or m.group(1) in links or m.group(2) in rechts:
            continue
        links.add(m.group(1))
        rechts.add(m.group(2))
        aus.append((m.group(1), m.group(2)))
    return aus[:20]


def wlan_frist(intervall_min):
    """Bis wann gilt der WiFi-Scanner als lebendig? Dreimal sein Takt
    (wifi_ng/status/interval in Minuten; unbekannt: 3 min wie ab Werk),
    mindestens 180 s - dieselbe Regel wie Entscheidung 4 (OK ab 3x Takt)."""
    try:
        takt = int(intervall_min)
    except (TypeError, ValueError):
        takt = 0
    if takt <= 0:
        takt = 3
    return max(180, 3 * takt * 60)


def anwesenheit_gesamt(ble, wlan, ble_name="ble"):
    """Beide Quellen zu einer Aussage: (gesamt, quelle).

    1.3.38 (K13): ble_name nennt die BLE-Quelle in quelle. "ble" wie bisher; "empfaenger", wenn die Person nur
    ueber Raum-Empfaenger anwesend ist (Schalter raum_anwesenheit). Die bestehenden Werte behalten ihre Bedeutung.

    ble, wlan: 1 da, 0 weg, None ohne Aussage (WiFi-Scanner schweigt, Person
    ohne aktiven Tag). 1, wenn eine Quelle "da" sagt; 0, wenn alle Quellen mit
    Aussage "weg" sagen; -1 ohne jede Aussage (Gruppe 13, E6: ein Zahlenthema sendet bei
    fehlendem Wert -1 - ein analoger Eingang laese "-" als 0 = "weg", genau die falsche
    Aussage bei schweigenden Quellen). quelle nennt die Quellen, die das Ergebnis tragen;
    ohne Aussage "-" (Text, Entscheidung 5 vom 29.09.2026).
    """
    da = [n for n, w in ((ble_name, ble), ("wlan", wlan)) if w == 1]
    weg = [n for n, w in (("ble", ble), ("wlan", wlan)) if w == 0]
    if da:
        return 1, "+".join(da)
    if weg:
        return 0, "+".join(weg)
    return -1, "-"


# ---------------------------------------------------------------------------
# V1 (Gruppe 13, 1.3.28): wechselnde Adressen (RPA) ueber einen IRK aufloesen
# ---------------------------------------------------------------------------
#
# Ein Telefon oder eine Uhr wirbt mit einer "aufloesbaren Zufallsadresse"
# (Resolvable Private Address, RPA), die sich alle paar Minuten aendert. Wer
# den Identitaetsschluessel (IRK, 16 Byte) des Geraets kennt, kann jede neue
# Adresse ihm zuordnen: die oberen drei Byte der Adresse sind prand, die
# unteren drei der hash, und es gilt hash = ah(IRK, prand).
#
# Quelle: Bluetooth Core Specification, Vol 3, Part H, Abschnitt 2.2.2
# ("Random Address Hash function ah"): ah(k, r) = e(k, r') mod 2^24, r' = 104
# Null-Bit || r, e = AES-128 mit dem hoechstwertigen Byte zuerst.
# Abschnitt 1.3.2.2 der Vol 6 Part B: die zwei hoechsten Bit einer RPA sind 01.
# Testvektor (Beispieldaten der Spezifikation, Anhang D.7), gegengelesen am
# Selbsttest des Linux-Kernels net/bluetooth/smp.c test_ah() - dort in
# Byte-Reihenfolge klein zuerst: IRK ec0234a357c8ad05341010a60a397d9b,
# prand 708194 -> hash 0dfbaa (bl_selbsttest.py, Gruppe "IRK").
#
# Der Schluessel liegt NICHT in ble_scanner_ng.cfg (seit 1.3.42 0600), sondern in
# irk.json (0600) daneben: {"<name>": "<32 Hex>"}. Nie im Protokoll, nie in
# der Oberflaeche - dort nur "hinterlegt" und die letzten vier Hex.
# BlueZ-Kopplung (Bond) wird NICHT angefasst: sie veraenderte fremde Geraete.
#
# AES ohne neues Paket: Python hat kein AES in der Standardbibliothek.
# python3-cryptography wird benutzt, WENN es da ist; sonst rechnet
# _aes128_rein() unten (FIPS-197, nur Verschluesseln eines Blocks) - eine
# Abhaengigkeit, die am Geraet nicht nachzumessen ist, waere schlechter als
# ein gemessener Rueckfall (Bericht Gruppe 13: 5000 Bloecke in Python rein).

IRK_DATEI = os.path.join(CONFIG_DIR, "irk.json")
IRK_NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

_SBOX = None


def _sbox():
    global _SBOX
    if _SBOX is None:
        # S-Box aus der Inversen in GF(2^8) und der affinen Abbildung
        # (FIPS-197, 5.1.1) - gerechnet statt abgetippt.
        p = q = 1
        s = [0] * 256
        s[0] = 0x63
        while True:
            p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
            q ^= q << 1
            q ^= q << 2
            q ^= q << 4
            q &= 0xFF
            if q & 0x80:
                q ^= 0x09
            x = q ^ (((q << 1) | (q >> 7)) & 0xFF) ^ (((q << 2) | (q >> 6)) & 0xFF) \
                ^ (((q << 3) | (q >> 5)) & 0xFF) ^ (((q << 4) | (q >> 4)) & 0xFF)
            s[p] = (x ^ 0x63) & 0xFF
            if p == 1:
                break
        _SBOX = s
    return _SBOX


def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _aes128_rein(schluessel, block):
    """AES-128, ein Block, nur Verschluesseln (FIPS-197). bytes -> bytes."""
    s = _sbox()
    w = list(schluessel)
    rc = 1
    for i in range(16, 176, 4):
        t = w[i - 4:i]
        if i % 16 == 0:
            t = [s[t[1]] ^ rc, s[t[2]], s[t[3]], s[t[0]]]
            rc = _xt(rc)
        w.extend(w[i - 16 + j] ^ t[j] for j in range(4))
    z = [block[i] ^ w[i] for i in range(16)]
    for runde in range(1, 11):
        z = [s[b] for b in z]
        z = [z[(i + 4 * (i % 4)) % 16] for i in range(16)]       # ShiftRows
        if runde != 10:
            neu = []
            for c in range(4):
                a = z[4 * c:4 * c + 4]
                t = a[0] ^ a[1] ^ a[2] ^ a[3]
                neu.extend(a[j] ^ t ^ _xt(a[j] ^ a[(j + 1) % 4]) for j in range(4))
            z = neu
        z = [z[i] ^ w[16 * runde + i] for i in range(16)]
    return bytes(z)


def aes128(schluessel, block):
    """AES-128 eines Blocks - python3-cryptography, wenn vorhanden, sonst rein."""
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        enc = Cipher(algorithms.AES(bytes(schluessel)), modes.ECB()).encryptor()
        return enc.update(bytes(block)) + enc.finalize()
    except Exception:        # noqa: BLE001  (fehlt, alte Fassung, eingeschraenkt)
        return _aes128_rein(bytes(schluessel), bytes(block))


def aes_weg():
    """Welcher AES-Weg traegt? "cryptography" oder "rein" (fuer den Reiter Test)."""
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes  # noqa: F401
        return "cryptography"
    except Exception:        # noqa: BLE001
        return "rein"


def ah(irk, prand):
    """Random Address Hash (Core Vol 3 Part H 2.2.2): 3 Byte hash zu 3 Byte prand."""
    return aes128(irk, bytes(13) + bytes(prand))[-3:]


def rpa_aufloesbar(mac):
    """Ist diese Adresse eine aufloesbare Zufallsadresse (obere zwei Bit 01)?"""
    m = mac_normieren(mac)
    return bool(m) and (int(m[0:2], 16) >> 6) == 0b01


def rpa_passt(mac, irk):
    """Gehoert die Adresse zu diesem IRK? mac in der Form AA:BB:..., irk 16 Byte."""
    m = mac_normieren(mac)
    if not m or not rpa_aufloesbar(m) or len(irk) != 16:
        return False
    roh = bytes.fromhex(m.replace(":", ""))
    return ah(irk, roh[0:3]) == roh[3:6]


def irk_lesen(pfad=None):
    """irk.json lesen: {name: 16 Byte}. Ungueltige Eintraege fallen weg."""
    pfad = pfad or IRK_DATEI
    try:
        with open(pfad, "r", encoding="utf-8") as fh:
            roh = json.load(fh)
    except (OSError, ValueError):
        return {}
    aus = {}
    if not isinstance(roh, dict):
        return aus
    for name, wert in roh.items():
        if IRK_NAME.match(str(name)) and re.fullmatch(r"[0-9A-Fa-f]{32}", str(wert or "")):
            aus[str(name)] = bytes.fromhex(str(wert))
    return aus


# ---------------------------------------------------------------------------
# Gruppe 33 (1.3.29): Bind-Keys der Xiaomi-Thermometer und AES-CCM (MiBeacon v4/v5)
# ---------------------------------------------------------------------------
#
# bindkey.json (0600, neben der Konfiguration, wie irk.json): {MAC: 32 oder 24 Hex}. Der Dienst braucht den
# Schluessel, also eine eigene 0600-Datei (Regeln/05) statt der Konfiguration, die die Oberflaeche anzeigt.
# Der Schluessel steht nie im Protokoll, nie im Abbild, nie auf einer Kommandozeile.
# AES-CCM nach NIST SP 800-38C (RFC 3610) auf EINEM AES-Block: aes128() oben - python3-cryptography, wenn es da
# ist, sonst _aes128_rein(). Derselbe Weg wie bei den IRK; kein neues Paket (Entscheidung E-E2).

BINDKEY_DATEI = os.path.join(CONFIG_DIR, "bindkey.json")


def schluessel_lesen(text):
    """Bind-Key aus Formular, Datei oder Cloud: Leerraum, ':' und '-' weg, klein.
    32 Hex -> (16 Byte, "v45"); 24 Hex -> (12 Byte, "alt" = alte Form v2/v3, nicht lesbar); sonst (None, "")."""
    t = "".join(ch for ch in str(text or "") if ch not in " \t\r\n:-").lower()
    if len(t) in (24, 32) and re.fullmatch(r"[0-9a-f]+", t):
        return bytes.fromhex(t), ("v45" if len(t) == 32 else "alt")
    return None, ""


def bindkey_lesen(pfad=None):
    """bindkey.json lesen: {MAC: (Schluessel, "v45" | "alt")}. Ungueltige Eintraege fallen weg."""
    pfad = pfad or BINDKEY_DATEI
    try:
        with open(pfad, "r", encoding="utf-8") as fh:
            roh = json.load(fh)
    except (OSError, ValueError):
        return {}
    aus = {}
    if not isinstance(roh, dict):
        return aus
    for mac, wert in roh.items():
        m = mac_normieren(mac)
        k, form = schluessel_lesen(wert)
        if m and k is not None:
            aus[m] = (k, form)
    return aus


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


def ccm_entschluesseln(schluessel, nonce, chiffre, mic, aad=b"\x11", aes=None):
    """AES-CCM entschluesseln (NIST SP 800-38C): Klartext oder None, wenn der MIC nicht passt.
    Nonce 7 bis 13 Byte, MIC 4 bis 16 Byte (gerade). MiBeacon v4/v5: Nonce 12 Byte, MIC 4 Byte, AAD 0x11.
    Der MIC wird GEPRUEFT - ein falscher Schluessel ergibt None, nie einen geratenen Wert."""
    aes = aes or aes128
    n = len(nonce)
    m = len(mic)
    if len(schluessel) != 16 or not 7 <= n <= 13 or m not in (4, 6, 8, 10, 12, 14, 16):
        return None
    lq = 15 - n

    def zaehler(i):
        return aes(schluessel, bytes([lq - 1]) + bytes(nonce) + i.to_bytes(lq, "big"))

    chiffre = bytes(chiffre)
    klar = b"".join(_xor(chiffre[i:i + 16], zaehler(i // 16 + 1)) for i in range(0, len(chiffre), 16))
    flags = (0x40 if aad else 0) | (((m - 2) // 2) << 3) | (lq - 1)
    x = aes(schluessel, bytes([flags]) + bytes(nonce) + len(klar).to_bytes(lq, "big"))
    bloecke = b""
    if aad:
        a = len(aad).to_bytes(2, "big") + bytes(aad)
        bloecke += a + bytes((-len(a)) % 16)
    bloecke += klar + bytes((-len(klar)) % 16)
    for i in range(0, len(bloecke), 16):
        x = aes(schluessel, _xor(x, bloecke[i:i + 16]))
    soll = _xor(x[:m], zaehler(0)[:m])
    return klar if hmac.compare_digest(soll, bytes(mic)) else None


# ---------------------------------------------------------------------------
# V6/V7/V8/V12 (Gruppe 13, 1.3.28): Haus-Themen nach Regeln/07 Nr. 15
# ---------------------------------------------------------------------------
#
# Anbieterseite: haus/anwesenheit/<person>, haus/anwesenheit/jemand (retained,
# 1/0, ohne Aussage "-"), haus/anwesenheit/zaehler (0-999 alle 30 s, NIE
# retained - das Lebenszeichen des Anbieters; ein retained "1" ueberlebte einen
# Absturz, der Letzte Wille sitzt auf <praefix>/server/online), haus/tag/<name>/da
# (retained, nur Tags mit der Zusatzangabe haus=1). Ab Werk aus. Ohne Praefix.
# Die eigenen Themen merkt sich der Dienst in HAUS_MERKER (neben dem
# Datenordner, uebersteht ein Update); fremde haus/... fasst er nie an.

HAUS_MERKER = DATA_DIR.rstrip("/\\") + ".haus_themen"


def haus_name(text):
    """<name> fuer haus/anwesenheit und haus/tag nach der gemeinsamen Namensregel (Regeln/07 Nr. 15, Entscheidung des Hausherrn 22.11.2026), wie
    ew_haus_name() (Ecowitt-Weiche), hausName() (Zigbee2MqttNG) und klima_name() (BLE-Scanner NG): klein, ae/oe/ue/ss,
    jede Folge anderer Zeichen ausser a-z, 0-9, _ und - wird ein _, _ am Rand faellt weg, hoechstens 40 Zeichen
    (danach rechts kein _).
    Dieselbe Funktion wie klima_name() unten. "Gäste-Zimmer Süd" -> gaeste-zimmer_sued. Bis 1.3.45 blieb "-" nicht
    stehen und jedes Zeichen wurde einzeln ersetzt; die Themen unter dem alten Namen raeumt der Dienst ueber die
    Merkliste HAUS_MERKER ab (sie liegt neben dem Datenordner und uebersteht ein Update)."""
    return klima_name(text)


# 1.3.48: nie ein <name> unter haus/anwesenheit bzw. haus/tag (Regeln/07 Nr. 15: zaehler, anbieter; unter
# haus/anwesenheit belegt der Anbieter selbst jemand fuer die Sammelaussage und zaehler fuer das Lebenszeichen). Bis
# 1.3.47 landete eine Person "Jemand" oder "Zaehler" (auch aus der WLAN-Zuordnung) genau dort und ueberschrieb
# Sammelaussage bzw. Lebenszeichen. Ein solcher Name wird abgewiesen und gemeldet, nie umbenannt (Regeln/05).
# Dieselben Listen in bl_lib.php (bl_haus_reserviert_anwesenheit(), bl_haus_reserviert_tag()); der Reiter Test
# vergleicht beide Seiten ueber bl_lesen.py --vorgaben.
HAUS_RESERVIERT_ANWESENHEIT = ("zaehler", "anbieter", "jemand")
HAUS_RESERVIERT_TAG = ("zaehler", "anbieter")


def haus_namen(liste, reserviert):
    """Je Eintrag den Haus-Namen; gleiche Namen bekommen _2, _3 ... in der Reihenfolge
    der Liste (Nr. 15: "gleiche Namen bekommen _<nummer>"). Leer bleibt leer.
    1.3.48: ein Name aus `reserviert` wird "" - nicht gesendet, nicht mitgezaehlt, auch kein _2 davon. Pflichtangabe,
    damit kein Aufrufer den Schutz durch Weglassen verliert."""
    aus = []
    gesehen = {}
    for x in liste:
        n = haus_name(x)
        if n == "" or n in reserviert:
            aus.append("")
            continue
        if n in gesehen:
            gesehen[n] += 1
            n2 = (n[:40 - len(str(gesehen[n])) - 1].rstrip("_") + "_" + str(gesehen[n]))
            aus.append(n2)
        else:
            gesehen[n] = 1
            aus.append(n)
    return aus


def haus_jemand(werte):
    """1, sobald eine Person 1 ist; 0, wenn alle mit Aussage 0 sind; sonst "-"."""
    w = list(werte)
    if any(x == 1 for x in w):
        return 1
    if w and all(x == 0 for x in w):
        return 0
    return "-"


# ---------------------------------------------------------------------------
# 1.3.45: haus/klima/<name>/... fuer erkannte Thermometer (Regeln/07 Nr. 15)
# ---------------------------------------------------------------------------
#
# Anbieter von haus/klima/<name>/temperatur (GradC, eine Nachkommastelle, ohne Aussage -999), .../feuchte (% ganz,
# -1), .../druck (hPa, eine Nachkommastelle, -1; nur Formate mit Luftdruck, RuuviTag), .../zeit (Unix-Zeit der
# letzten brauchbaren Messung, -1) und .../anbieter (= KLIMA_ANBIETER) - alles retained; das Lebenszeichen
# haus/klima/zaehler/<anbieter> 0-999 je Minute, nie retained. Ab Werk aus (haus_klima=0); je Tag die Zusatzangabe
# klima=<name>. Felder, Grenzen, Rundung und Namensregel wie die Ecowitt-Weiche 0.9.38 (ew_haus_fuehler(),
# ew_haus_zahl(), ew_haus_name()); gesendet wird ueber die Dauerverbindung des Dienstes wie haus/anwesenheit.
# batterie (%) ist in Regeln/07 kein Feld von haus/klima und geht deshalb nicht hinaus.

KLIMA_STAMM = "haus/klima"
KLIMA_ANBIETER = "ble_scanner_ng"       # Ordnername der Linie (plugin.cfg FOLDER), wie ecowittweiche
KLIMA_STUMM = 3600                       # letzte brauchbare Messung aelter: ohne Aussage (Regeln/07 Nr. 15)
KLIMA_VOLL = 1800                        # der volle Satz alle 30 min (zeit hoechstens so alt)
KLIMA_ZAEHLER_ABSTAND = 60               # Lebenszeichen je Minute
KLIMA_LESEN_GILT = 3600                  # so lange gilt ein Ruecklesen am Broker (Konfliktpruefung)
KLIMA_LESEN_ABSTAND = 60                 # ein Ruecklesen hoechstens so oft (ausser fuer einen neuen Namen)
# Nie ein <name> (Regeln/07 Nr. 15, die Vereinigung wie ew_haus_reserviert()).
KLIMA_RESERVIERT = ("zaehler", "anbieter", "jetzt", "heute", "morgen", "warnung", "pollen", "ok", "datum",
                    "datum_text", "zeit", "sprache")
# (Feld, Nachkommastellen, ohne Aussage, kleinster, groesster plausibler Wert) - wie ew_haus_fuehler()
KLIMA_FELDER = (("temperatur", 1, "-999", -60.0, 100.0),
                ("feuchte", 0, "-1", 0.0, 100.0),
                ("druck", 1, "-1", 300.0, 1200.0))


def klima_name(text):
    """Namensregel Nr. 15 wie ew_haus_name() (Ecowitt-Weiche) und hausName() (Zigbee2MqttNG): klein, ae/oe/ue/ss,
    jede Folge anderer Zeichen ausser a-z, 0-9, _ und - wird ein _, _ am Rand faellt weg, hoechstens 40 Zeichen.
    Fuer haus/klima nur Vorbelegung im Formular und Pruefung; seit 1.3.46 (Entscheidung des Hausherrn 22.11.2026)
    bildet auch haus_name() oben die Namen unter haus/anwesenheit und haus/tag mit dieser Funktion."""
    t = str(text or "")
    for alt, neu in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("Ä", "ae"), ("Ö", "oe"), ("Ü", "ue")):
        t = t.replace(alt, neu)
    t = re.sub(r"[^a-z0-9_-]+", "_", t.lower()).strip("_")
    return t[:40].rstrip("_")


def klima_name_taugt(n):
    """Taugt eine Eingabe als <name>? Nur, wenn die Namensregel sie unveraendert laesst und sie nicht reserviert ist -
    abgewiesen wird, nicht zurechtgebogen (Regeln/05)."""
    return isinstance(n, str) and n != "" and klima_name(n) == n and n not in KLIMA_RESERVIERT


def klima_plausibel(wert, unten, oben):
    """Ein Messwert als Zahl innerhalb der Grenzen, sonst None (dann gilt "ohne Aussage")."""
    try:
        x = float(wert)
    except (TypeError, ValueError):
        return None
    if x != x or not unten <= x <= oben:
        return None
    return x


def klima_zahl(x, stellen):
    """Wie ew_haus_zahl() der Ecowitt-Weiche: halbe Stelle vom Nullpunkt weg (PHP round()), ".0" faellt weg, "-0" wird
    "0". Python round() rundet zur geraden Ziffer (-3.25 -> -3.2, 54.5 -> 54) und wiche ab."""
    from decimal import Decimal, ROUND_HALF_UP
    d = Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-stellen), rounding=ROUND_HALF_UP)
    s = "{0:f}".format(d)
    if s.endswith(".0"):
        s = s[:-2]
    return "0" if s in ("-0", "-0.0") else s


def mac_normieren(wert):
    """MAC in die Form AA:BB:CC:DD:EE:FF bringen.

    Die alte Fassung speicherte sie als BLE_AA_BB_CC_DD_EE_FF, weil daraus
    direkt der Name des virtuellen Eingangs in Loxone wurde. Hier wird
    intern immer die echte MAC gehalten und der Loxone-Name erst beim
    Senden gebildet.
    """
    wert = (wert or "").strip().upper()
    wert = re.sub(r"^BLE[_:-]", "", wert)
    hexziffern = re.sub(r"[^0-9A-F]", "", wert)
    if len(hexziffern) != 12:
        return ""
    return ":".join(hexziffern[i:i + 2] for i in range(0, 12, 2))


def ibeacon_normieren(wert):
    """iBeacon-Kennung in die Form IB:<32 Hex>:<major>:<minor> bringen.

    Ein Geraet mit wechselnder Adresse ist ueber die MAC nicht zu fassen;
    ein iBeacon-Tripel dagegen ist stabil. Erkannt wird alles, was mit
    "ib:" beginnt.
    """
    wert = (wert or "").strip()
    if not re.match(r"(?i)^ib[:_-]", wert):
        return ""
    rest = re.sub(r"(?i)^ib[:_-]", "", wert)
    teile = re.split(r"[:_\-\s]+", rest.strip())
    uuid = re.sub(r"[^0-9A-Fa-f]", "", teile[0] if teile else "")
    if len(uuid) != 32:
        return ""
    try:
        major = int(teile[1]) if len(teile) > 1 and teile[1] != "" else 0
        minor = int(teile[2]) if len(teile) > 2 and teile[2] != "" else 0
    except (TypeError, ValueError):
        return ""
    if not (0 <= major <= 65535 and 0 <= minor <= 65535):
        return ""
    return "IB:{0}:{1}:{2}".format(uuid.upper(), major, minor)


def kennung_lesen(wert):
    """Erstes Feld einer Tag-Zeile deuten.

    Rueckgabe: (art, kennung) mit art in ("mac", "ibeacon", "irk") - oder ("", "").

    "irk" (Gruppe 13, V1): IRK:<name> - ein Geraet mit wechselnder Adresse, dessen
    Identitaetsschluessel unter <name> in irk.json (0600) steht.
    """
    m = re.match(r"(?i)^irk:([A-Za-z0-9_-]{1,40})$", (wert or "").strip())
    if m:
        return "irk", "IRK:" + m.group(1)
    ib = ibeacon_normieren(wert)
    if ib:
        return "ibeacon", ib
    mac = mac_normieren(wert)
    if mac:
        return "mac", mac
    return "", ""


def thema_saeubern(name):
    """Namen in ein MQTT-taugliches Thema umformen."""
    ersetzungen = {"ä": "ae", "ö": "oe", "ü": "ue",
                   "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}
    for alt, neu in ersetzungen.items():
        name = name.replace(alt, neu)
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", name)
    return name.strip("_")


def alias_zulaessig(alias):
    """Taugt dieser Alias als Themenzweig?

    Nein, wenn er einen der Namen traegt, die der Themenbaum selbst belegt -
    ein Tag mit dem Alias "summary" erzeugte "summary/present" und stritte
    mit der Zusammenfassung um dasselbe Thema.
    """
    return thema_saeubern((alias or "").strip()).lower() not in RESERVIERTE_ZWEIGE


def thema_der_kennung(art, kennung, alias=""):
    """Themenzweig eines Tags.

    Ein gesetzter Alias gewinnt - er entkoppelt die Loxone-Konfiguration von
    der Hardware: wird ein defekter Anhaenger getauscht, aendert sich die MAC,
    nicht aber der Name des virtuellen Eingangs.
    """
    alias = thema_saeubern((alias or "").strip())
    if alias:
        return alias
    if art == "ibeacon":
        # IB:<uuid>:<major>:<minor> -> ib_<letzte 8 Hex>_<major>_<minor>
        teile = kennung.split(":")
        if len(teile) == 4:
            return "ib_{0}_{1}_{2}".format(teile[1][-8:].lower(), teile[2], teile[3])
        return thema_saeubern(kennung)
    return thema_saeubern((kennung or "").replace(":", "")) or "unbekannt"


# Ein viertes Feld ist nur dann eine Zusatzangabe, wenn es auch so
# AUSSIEHT. Sonst gehoert es zum Kommentar.
#
# Der Grund ist derselbe wie bei der Formaterkennung weiter unten: die
# Entscheidung faellt an der FORM des Wertes. Eine von Hand geschriebene
# Zeile
#
#     tag1=AA:BB:CC:DD:EE:FF|1|Schluessel | Justin
#
# hat vier Felder, und das vierte ist " Justin" - keine Zusatzangabe. Ohne
# diese Pruefung waere der Kommentar auf "Schluessel" gekuerzt, also genau
# der Fehler, den 1.2.0 fuer den dritten Strich behoben hat, nur eine
# Stelle weiter rechts. Gemessen in bl_selbsttest.py, Fall 2.
OPTIONSFORM = re.compile(r"(?i)^\s*(" + "|".join(TAG_OPTIONEN + ALTOPTIONEN) + r")\s*=")


def sind_optionen(text):
    """Sieht dieses Feld nach Zusatzangaben aus?"""
    return OPTIONSFORM.match(text or "") is not None


def tag_optionen_lesen(text):
    """Viertes Feld einer Tag-Zeile zerlegen: "abw=90,alias=anna".

    Unbekannte Schluessel werden verworfen, nicht durchgereicht - sonst
    wandern sie beim naechsten Speichern in eine Datei, die sie niemand mehr
    zuordnen kann.
    """
    out = {}
    for stueck in (text or "").split(","):
        stueck = stueck.strip()
        if not stueck or "=" not in stueck:
            continue
        k, v = stueck.split("=", 1)
        k = k.strip().lower()
        if k in TAG_OPTIONEN:
            out[k] = v.strip()
    return out


def tag_optionen_schreiben(opt):
    """Umkehrung von tag_optionen_lesen(). Komma und Gleichheitszeichen sind
    Trennzeichen und werden aus den Werten entfernt - genauso wie der
    senkrechte Strich aus den drei vorderen Feldern."""
    teile = []
    for k in TAG_OPTIONEN:
        v = (opt or {}).get(k, "")
        v = re.sub(r"[,=|\r\n]", "", str(v)).strip()
        if v != "":
            teile.append(k + "=" + v)
    return ",".join(teile)


def konfiguration_lesen(pfad=None):
    """Konfiguration lesen. Erkennt und wandelt das alte Format mit.

    Alt (Config::Simple, ohne Abschnitt):
        LOXBERRY_ID=haus
        TAG1="BLE_AA_BB_CC_DD_EE_FF:on:1^on~2^off:Kommentar"

    Neu:
        [CONFIG]
        loxberry_id=haus
        tag1=AA:BB:CC:DD:EE:FF|1|Kommentar|abw=90,alias=anna

    Rueckgabe: (werte, tags, altes_format). Ein Tag ist
        {"art", "kennung", "mac", "aktiv", "name", "opt"}
    """
    pfad = pfad or CONFIG_FILE
    werte = dict(VORGABEN)
    tags = []
    alt_gefunden = False

    try:
        with open(pfad, "r", encoding="utf-8", errors="replace") as fh:
            zeilen = fh.read().splitlines()
    except OSError:
        return werte, tags, False

    for zeile in zeilen:
        t = zeile.strip()
        if not t or t[0] in ";#[":
            continue
        if "=" not in t:
            continue
        schluessel, wert = t.split("=", 1)
        schluessel = schluessel.strip()
        wert = wert.strip().strip('"').strip("'")

        # Welches Format ist das? Die Entscheidung faellt an der FORM des
        # Wertes, nicht am Vorhandensein eines senkrechten Strichs.
        #
        # Bis 1.1.0 lautete die Bedingung '":" in wert and "|" not in wert'.
        # Eine Zeile im neuen Format, die nur die MAC enthaelt, also
        #
        #     tag1=AA:BB:CC:DD:EE:FF
        #
        # hat Doppelpunkte und keinen Strich - sie landete deshalb im Zweig
        # fuer das alte Format. Dort ist teile[0] das erste Feld bis zum
        # ersten Doppelpunkt, also "AA", und mac_normieren("AA") ergibt
        # Leerstring. Der Tag verschwand lautlos.
        #
        # Neue Regel: ein Strich heisst neues Format. Ohne Strich wird
        # versucht, den ganzen Wert als Kennung zu lesen; klappt das, ist es
        # ebenfalls das neue Format. Erst wenn beides nicht zutrifft, ist es
        # die alte Schreibweise mit ihren Doppelpunkt-Feldern.
        ist_tag = re.fullmatch(r"(?i)(default\.)?TAG\d+", schluessel) is not None
        neues_format = ist_tag and ("|" in wert or kennung_lesen(wert)[0] != "")

        # --- altes Format: TAG1=BLE_..:on:1^on~2^off:Kommentar
        if ist_tag and not neues_format and ":" in wert:
            alt_gefunden = True
            teile = wert.split(":")
            # Die MAC steht mit Unterstrichen am Anfang und enthaelt selbst
            # keine Doppelpunkte, deshalb ist teile[0] die MAC.
            mac = mac_normieren(teile[0])
            aktiv = "1" if len(teile) > 1 and teile[1].strip().lower() in ("on", "1", "true") else "0"
            kommentar = ":".join(teile[3:]).strip() if len(teile) > 3 else ""
            if mac:
                tags.append({"art": "mac", "kennung": mac, "mac": mac,
                             "aktiv": aktiv, "name": kommentar, "opt": {}})
            continue

        # --- neues Format: tag1=AA:BB:..|1|Kommentar|abw=90
        if neues_format:
            # split mit Obergrenze 3: alles hinter dem dritten Strich gehoert
            # zu den Zusatzangaben. Der Kommentar (Feld 3) darf selbst keine
            # Striche enthalten - die Oberflaeche ersetzt sie beim Schreiben.
            teile = wert.split("|", 3)
            art, kennung = kennung_lesen(teile[0] if teile else "")
            aktiv = teile[1].strip() if len(teile) > 1 else "1"
            name = teile[2] if len(teile) > 2 else ""
            viertes = teile[3] if len(teile) > 3 else ""
            if viertes and sind_optionen(viertes):
                opt = tag_optionen_lesen(viertes)
            else:
                # Kein Zusatzfeld: der Strich gehoerte zum Kommentar.
                opt = {}
                if viertes:
                    name = name + "|" + viertes
            name = name.strip()
            if art:
                tags.append({"art": art,
                             "kennung": kennung,
                             "mac": kennung if art == "mac" else "",
                             "aktiv": "1" if aktiv in ("1", "on", "true") else "0",
                             "name": name,
                             "opt": opt})
            continue

        schluessel = re.sub(r"^default\.", "", schluessel, flags=re.I).lower()
        if schluessel in VORGABEN:
            werte[schluessel] = wert

    return werte, tags, alt_gefunden


# Es gibt bewusst KEIN konfiguration_schreiben() hier.
#
# Geschrieben wird die Datei ausschliesslich von der Oberflaeche
# (bl_config_write in bl_lib.php), und dabei bleibt es: zwei Schreiber fuer
# ein Format laufen zwangslaeufig auseinander.
#
# Genau das ist mit den beiden LESERN passiert: bis 1.2.10 trug bl_lib.php
# noch die Formaterkennung und das Zerlegen des Kommentars in der Fassung,
# die hier oben als falsch beschrieben und behoben ist. Gemessen an
# "tag1=AA:BB:CC:DD:EE:FF" sah Python einen Tag und PHP keinen - und beim
# naechsten Speichern war er weg. Seit 1.3.0 misst der Reiter Test die
# Uebereinstimmung der beiden Leser an einer Reihe von Prueffaellen nach
# (Pruefzeile "Beide Konfigurationsleser").


def signalstufe(rssi, nah, mittel, bisher=None, hysterese=0):
    """RSSI in eine grobe Stufe uebersetzen: 3 nah, 2 mittel, 1 schwach, 0 weg.

    Mit Hysterese: liegt der Wert nahe an einer Schwelle, bleibt die bisherige
    Stufe stehen, bis er sie um `hysterese` dB ueberschreitet. Ohne das
    wechselt die Stufe bei einem Anhaenger, der genau auf der Schwelle liegt,
    in jeder Runde - und jeder Wechsel ist eine MQTT-Nachricht und eine
    Flanke am Miniserver.
    """
    if rssi is None:
        return 0
    try:
        rssi = int(rssi)
        nah = int(nah)
        mittel = int(mittel)
        hysterese = max(0, int(hysterese))
    except (TypeError, ValueError):
        return 0

    def roh(x):
        if x >= nah:
            return 3
        if x >= mittel:
            return 2
        return 1

    neu = roh(rssi)
    if bisher is None or hysterese == 0 or bisher == 0 or neu == bisher:
        return neu
    # Aufwaerts nur, wenn die Schwelle um die Hysterese ueberschritten ist;
    # abwaerts nur, wenn sie um die Hysterese unterschritten ist.
    if neu > bisher:
        schwelle = nah if bisher == 2 else mittel
        return neu if rssi >= schwelle + hysterese else bisher
    schwelle = nah if neu == 2 else mittel
    return neu if rssi < schwelle - hysterese else bisher


def median(werte):
    """Median einer kleinen Liste. Ohne numpy, ohne statistics-Import."""
    w = sorted(x for x in werte if x is not None)
    if not w:
        return None
    n = len(w)
    if n % 2:
        return w[n // 2]
    return (w[n // 2 - 1] + w[n // 2]) / 2.0


def geglaettet(messungen, fenster=5):
    """Median ueber die letzten `fenster` Messungen, danach leicht gemittelt.

    Warum Median plus exponentiell gleitendes Mittel und nicht Kalman: der
    Median entfernt Ausreisser robust, das EMA glaettet den Rest, und beides
    steht in zehn Zeilen ohne Bibliothek da. Ein Kalman-Filter braucht
    Prozess- und Messrauschen als Parameter, die man ohne eine Messreihe am
    Ort nicht sinnvoll setzen kann.

    `messungen` ist eine Liste (zeit, rssi), aelteste zuerst.
    """
    try:
        fenster = max(1, int(fenster))
    except (TypeError, ValueError):
        fenster = 5
    letzte = [r for _z, r in messungen[-fenster:] if r is not None]
    if not letzte:
        return None
    m = median(letzte)
    if m is None:
        return None
    # EMA ueber den Median hinweg, damit ein Sprung nicht sofort durchschlaegt.
    wert = float(letzte[0])
    for r in letzte:
        wert = 0.6 * wert + 0.4 * float(r)
    return int(round(0.5 * m + 0.5 * wert))


def entfernung_schaetzen(rssi, ref_1m, daempfung):
    """Entfernung in Metern aus dem Pfadverlustmodell.

        d = 10 ^ ((P1m - RSSI) / (10 * n))

    P1m ist der RSSI in einem Meter Abstand (kalibriert oder aus dem
    iBeacon-Feld "measured power"), n der Daempfungsexponent: 2,0 bei freier
    Sicht, 2,5 bis 3,5 in einer Wohnung.

    Das ist eine SCHAETZUNG. In Innenraeumen liegt sie leicht um den Faktor
    zwei daneben; die Oberflaeche sagt das auch so.
    """
    try:
        rssi = float(rssi)
        ref_1m = float(ref_1m)
        daempfung = float(daempfung)
    except (TypeError, ValueError):
        return None
    if daempfung <= 0:
        return None
    try:
        d = 10.0 ** ((ref_1m - rssi) / (10.0 * daempfung))
    except (OverflowError, ValueError):
        return None
    if d != d or d < 0 or d > 1000:      # NaN oder unsinnig
        return None
    return round(d, 1)


def rechnername():
    try:
        return thema_saeubern(socket.gethostname().split(".")[0]) or "loxberry"
    except Exception:      # noqa: BLE001
        return "loxberry"


def log_kappen(pfad, grenze_kb=500, behalten=200):
    """Protokolldatei kuerzen. Hausmuster: ab 500 kB bleiben 200 Zeilen.

    log/plugins liegt auf einer Ramdisk; eine unbegrenzt wachsende Datei ist
    dort kein Schoenheitsfehler, sondern trifft irgendwann ALLE Plugins.
    Rueckgabe: True, wenn gekuerzt wurde.

    Getauscht wird per os.replace - das ist nur deshalb unschaedlich, weil der
    Dienst seit 1.3.20 seine Datei selbst ueber einen WatchedFileHandler
    schreibt, der vor jeder Zeile den Inode prueft und die neue Datei oeffnet.
    Bis 1.3.19 schrieb er ueber die Umleitung der Startwege weiter in den
    alten, geloeschten Inode (Pruefung 29.09.2026, C5).
    """
    try:
        grenze = max(16, int(grenze_kb)) * 1024
    except (TypeError, ValueError):
        grenze = 512000
    try:
        if not os.path.isfile(pfad) or os.path.getsize(pfad) <= grenze:
            return False
        with open(pfad, "r", encoding="utf-8", errors="replace") as fh:
            zeilen = fh.read().splitlines()
        rest = zeilen[-max(20, int(behalten)):]
        temp = pfad + ".tmp"
        with open(temp, "w", encoding="utf-8") as fh:
            fh.write("\n".join(rest) + "\n")
        os.replace(temp, pfad)
        try:
            os.chmod(pfad, 0o644)
        except OSError:
            pass
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# BlueZ ueber D-Bus
# ---------------------------------------------------------------------------

BLUEZ = "org.bluez"
ADAPTER_IF = "org.bluez.Adapter1"
DEVICE_IF = "org.bluez.Device1"
BATTERY_IF = "org.bluez.Battery1"
PROPS_IF = "org.freedesktop.DBus.Properties"
OBJMGR_IF = "org.freedesktop.DBus.ObjectManager"


def bluez_richtlinie():
    """Wie erlaubt die mitgelieferte D-Bus-Richtlinie den Zugriff auf org.bluez?

    Rueckgabe: (art, datei) mit art in
        "alle"      eine Regel fuer <policy context="default"> - JEDER Benutzer
                    darf senden, eine Gruppenmitgliedschaft ist unnoetig
        "gruppe"    eine Regel fuer <policy group="..."> - die Gruppe wird
                    gebraucht
        "keine"     weder das eine noch das andere
        "unbekannt" keine Richtliniendatei gefunden

    WARUM DAS HIER STEHT: bis 1.3.11 behauptete dieses Plugin an vier Stellen,
    BlueZ bringe eine Regel fuer die Gruppe bluetooth mit - gemessen an
    bluez 5.64. Am 13.09.2026 an bluez 5.82-1.1+rpt2 nachgemessen: die Datei
    /usr/share/dbus-1/system.d/bluetooth.conf enthaelt KEINE Gruppenregel
    mehr, sondern

        <policy context="default">
          <allow send_destination="org.bluez"/>
        </policy>

    also eine Erlaubnis fuer alle. Die Gruppe bluetooth existiert dort (gid
    116) und ist LEER - sie wird nicht mehr gebraucht. Die Installation hat
    trotzdem zweimal gewarnt, die Gruppenzuordnung genuege nicht. Das war eine
    Falschaussage, und sie schickte den Anwender auf die Suche nach einem
    Rechteproblem, das es nicht gab.
    """
    for k in ("/etc/dbus-1/system.d/bluetooth.conf",
              "/usr/share/dbus-1/system.d/bluetooth.conf"):
        try:
            with open(k, "r", encoding="utf-8", errors="replace") as fh:
                inhalt = fh.read()
        except OSError:
            continue
        # Die Erlaubnis muss im Abschnitt stehen, nicht irgendwo in der Datei:
        # je <policy>-Block einzeln ansehen.
        for block in re.findall(r"<policy\b[^>]*>.*?</policy>", inhalt, re.S):
            if "send_destination=\"org.bluez\"" not in block:
                continue
            if re.match(r"<policy\s+context=\"default\"", block):
                return "alle", k
        for block in re.findall(r"<policy\b[^>]*>.*?</policy>", inhalt, re.S):
            if "send_destination=\"org.bluez\"" in block \
                    and "group=" in block.split(">", 1)[0]:
                return "gruppe", k
        return "keine", k
    return "unbekannt", ""


def bluez_zugriff_hinweis():
    """Ein Satz, der zur gemessenen Richtlinie passt - nicht zu einer erinnerten."""
    art, datei = bluez_richtlinie()
    if art == "alle":
        return ("Der D-Bus weist den Zugriff auf org.bluez ab, obwohl die "
                "Richtlinie in " + datei + " ihn jedem Benutzer erlaubt "
                "(<policy context=\"default\">). Dann liegt es nicht an einer "
                "Gruppe. Pruefen, ob eine zweite Richtliniendatei unter "
                "/etc/dbus-1/system.d/ dagegensteht, und ob der D-Bus nach einer "
                "Aenderung neu eingelesen wurde.")
    if art == "gruppe":
        return ("Der D-Bus weist den Zugriff auf org.bluez ab. Die Richtlinie in "
                + datei + " erlaubt ihn der Gruppe bluetooth - pruefen mit: "
                "id loxberry. Fehlt sie: sudo usermod -a -G bluetooth loxberry. "
                "ACHTUNG: eine neue Gruppe wirkt erst in einer neuen Sitzung; "
                "nach einem Neustart des LoxBerry ist das erledigt.")
    if art == "keine":
        return ("Der D-Bus weist den Zugriff auf org.bluez ab, und in " + datei
                + " steht weder eine Regel fuer alle Benutzer noch fuer eine "
                "Gruppe. Ist bluez vollstaendig installiert?")
    return ("Der D-Bus weist den Zugriff auf org.bluez ab, und es wurde keine "
            "D-Bus-Richtlinie fuer BlueZ gefunden. Ist bluez installiert?")


# Der Helfer, der das eingebaute Bluetooth einschaltet - EINE Quelle.
#
# Er liegt AUSSERHALB des Plugin-Ordners: postroot.sh schreibt ihn dorthin
# (root, 0755), und /etc/sudoers.d/ble_scanner_ng nennt genau diesen Pfad mit
# dem leeren Argument "" (seit 1.3.20: ohne Argumente). Das schuetzt vor
# Versehen, nicht vor Missbrauch - BERICHTIGT IN 1.3.20 (Entscheidung 2 vom
# 29.09.2026): loxberry ist ueber /etc/sudoers.d/lbdefaults ohnehin faktisch
# root (systemctl, apt-get, dpkg ohne Kennwort); diese Regel begrenzt nichts.
# Bis 1.3.19 stand hier, eine Regel auf bin/ waere "ein Weg nach Root" - als
# gaebe es ohne sie keinen.
#
# Derselbe Pfad steht in drei weiteren Dateien - postroot.sh, sudoers/sudoers
# und bl_test.php (bl_bt_helfer()). Die Selbstpruefung haelt sie gegeneinander;
# ohne das driftet einer davon beim naechsten Umbau weg.
BT_HELFER = "/usr/local/sbin/ble_scanner_ng_bluetooth"
# Gruppe 13 (E1): Kennung der Meldung "kein Battery Service" (batterie_lesen()).
KEIN_BATTERY_SERVICE = "[kein Battery Service] "


def bt_schalter_lage():
    """Ist der Schalter "Bluetooth einschalten" benutzbar?

    Rueckgabe: (helfer_da, regel_da). Beides wird gebraucht: ohne den Helfer
    gibt es nichts zu rufen, ohne die sudo-Regel scheitert der Ruf an den
    Rechten. Die Regel legt LoxBerry aus sudoers/sudoers ab und entfernt sie
    beim Deinstallieren selbst.
    """
    helfer_da = os.path.isfile(BT_HELFER) and os.access(BT_HELFER, os.X_OK)
    regel_da = False
    # Bis 1.3.18 stand hier ein fester Rueckfall auf das uebliche
    # Heimverzeichnis. Ohne Wurzel gibt es den zweiten Ort schlicht nicht.
    kandidaten = ["/etc/sudoers.d/ble_scanner_ng"]
    if HOME_DIR:
        kandidaten.append(os.path.join(HOME_DIR, "system", "sudoers", "ble_scanner_ng"))
    for kandidat in kandidaten:
        if os.path.isfile(kandidat):
            regel_da = True
            break
    return helfer_da, regel_da


def bt_hardware_vorhanden():
    """Kennt der Geraetebaum ueberhaupt ein Bluetooth-Geraet?

    Das ist die Frage NACH "/sys/class/bluetooth fehlt" und vor jeder
    Empfehlung: fehlt der Adapter, weil keine Hardware da ist - oder weil der
    Treiber nicht geladen wurde?

    Zwei unabhaengige Belege, beide ohne Rechte lesbar:
      * der Geraetebaum fuehrt unter serial@*/ einen Kindknoten "bluetooth"
        (auf einem Raspberry Pi 4 der CYW43455 am PL011-UART),
      * oder der serdev-Bus fuehrt ein Geraet, dessen modalias auf ein
        Bluetooth-Modul zeigt (z. B. "Cbrcm,bcm43438-bt").

    Am 13.09.2026 an dieser Anlage gemessen: beides trifft zu, und trotzdem
    gab es kein hci0 - siehe bt_treiber_gesperrt().
    """
    import glob
    for muster in ("/proc/device-tree/soc/serial@*/bluetooth",
                   "/proc/device-tree/soc/*/bluetooth"):
        if glob.glob(muster):
            return True
    for pfad in glob.glob("/sys/bus/serial/devices/*/modalias"):
        try:
            with open(pfad, "r", encoding="utf-8", errors="replace") as fh:
                if "-bt" in fh.read().lower():
                    return True
        except OSError:
            continue
    return False


def bt_treiber_gesperrt():
    """Sperrt eine modprobe-Blacklist die Bluetooth-Treiber?

    Rueckgabe: (datei, [gesperrte Module]) oder (None, []).

    DER ANLASS, gemessen am 13.09.2026: auf diesem LoxBerry fehlte hci0, und
    es sah nach fehlender Hardware aus. Tatsaechlich war alles da - Geraetebaum
    in Ordnung, das BT-Kind am serdev-Bus angemeldet, Firmware
    (BCM4345C0.hcd) vorhanden, bluetooth.service und hciuart enabled. Gehalten
    hat es eine einzige Datei:

        /etc/modprobe.d/dietpi-disable_bluetooth.conf  (13.04.2023)
            blacklist hci_uart
            blacklist hidp
            blacklist rfcomm
            blacklist btbcm
            blacklist bnep
            blacklist bluetooth

    Das ist eine ABSICHT des Systembesitzers (DietPi schaltet Bluetooth bei der
    Einrichtung ab), keine Stoerung. Das Plugin nimmt sie nicht zurueck - es
    sagt, wo sie steht und wie man sie aufhebt.
    """
    import glob
    interessant = ("bluetooth", "hci_uart", "btbcm", "btusb", "bnep")
    for datei in sorted(glob.glob("/etc/modprobe.d/*.conf")):
        gefunden = []
        try:
            with open(datei, "r", encoding="utf-8", errors="replace") as fh:
                for zeile in fh:
                    teile = zeile.strip().split()
                    if len(teile) >= 2 and teile[0] == "blacklist" \
                            and teile[1] in interessant:
                        gefunden.append(teile[1])
        except OSError:
            continue
        if gefunden:
            return datei, gefunden
    return None, []


def bt_abhilfe(datei, module):
    """Ein Satz, der sagt, was zu tun ist - ohne es selbst zu tun."""
    if datei:
        return ("Die Hardware ist vorhanden, aber die Treiber sind gesperrt: "
                + datei + " fuehrt 'blacklist " + ", ".join(module) + "'. "
                "Einmalig einschalten, ohne Neustart: "
                "sudo modprobe btbcm hci_uart && sudo systemctl start bluetooth. "
                "Dauerhaft auf einem DietPi: dietpi-config, Advanced Options, "
                "Bluetooth - oder die Zeilen in der genannten Datei entfernen. "
                "Das Plugin aendert diese Datei nicht: sie ist eine Einstellung "
                "des Systems, nicht des Plugins.")
    return ("Die Hardware ist vorhanden, aber es ist kein Treiber geladen. "
            "Pruefen mit: systemctl status bluetooth und journalctl -k | grep -i blue.")


def adapterlage(adapter="hci0"):
    """Gibt es ueberhaupt Bluetooth? Rueckgabe: (zustand, text).

    zustand: True  ein Adapter ist da und bluetoothd laeuft
             False es fehlt etwas, und der Text sagt was
             None  nicht feststellbar

    Diese Frage beantwortet KEIN Abbild des Dienstes - der entsteht ja erst,
    wenn der Dienst laufen kann. Bis 1.3.11 fehlte sie in der Selbstpruefung;
    am 13.09.2026 stand dort bei einem LoxBerry ohne Bluetooth ein Strich
    ("noch keine Sichtung seit dem Start"), wo ein Kreuz mit Grund hingehoert.
    """
    if not os.path.isdir("/sys/class/bluetooth"):
        # "Kein Adapter" ist erst die halbe Antwort. Die ganze unterscheidet,
        # ob Hardware fehlt oder nur der Treiber nicht geladen wurde - das
        # eine braucht einen USB-Stecker, das andere zwei Befehle.
        if bt_hardware_vorhanden():
            datei, module = bt_treiber_gesperrt()
            return False, ("Der Kernel hat kein Bluetooth-Geraet angemeldet "
                           "(/sys/class/bluetooth fehlt), obwohl der "
                           "Geraetebaum eines fuehrt. " + bt_abhilfe(datei, module))
        return False, ("Der Kernel kennt kein Bluetooth-Geraet: "
                       "/sys/class/bluetooth fehlt, und auch der Geraetebaum "
                       "fuehrt keines. Damit startet auch bluetooth.service "
                       "nicht (ConditionPathIsDirectory). Hier hilft nur ein "
                       "USB-Bluetooth-Adapter.")
    try:
        eintraege = sorted(os.listdir("/sys/class/bluetooth"))
    except OSError:
        return None, "/sys/class/bluetooth ist nicht lesbar."
    if not eintraege:
        return False, ("/sys/class/bluetooth ist leer - es ist kein Adapter "
                       "angemeldet.")
    if adapter not in eintraege:
        return False, ("Vorhanden ist " + ", ".join(eintraege)
                       + " - eingestellt ist aber " + str(adapter) + ".")
    return True, ", ".join(eintraege)


def bluez_ueber_dbus(adapter="hci0"):
    """Antwortet org.bluez wirklich? Rueckgabe: (zustand, text).

    zustand: True  der ObjectManager antwortet und fuehrt den Adapter
             False er antwortet, fuehrt den Adapter aber nicht
             None  nicht messbar (kein python3-dbus, kein Bus, keine Antwort)

    NEU IN 1.3.14, und zwar als Ersatz fuer eine Behauptung. Die
    Selbstpruefung fuehrte die Zeile "BlueZ ueber D-Bus (Suche, RSSI,
    RemoveDevice)" als nicht pruefbar und gab als Grund an, es sei "kein
    Bluetooth-Adapter und kein laufendes bluetoothd erreichbar" - ohne das je
    zu messen. Am 13.09.2026 am Geraet nachgemessen war es falsch:
    /org/bluez/hci0 antwortete, fuenf Geraete waren sichtbar.

    Der Unterschied zu adapterlage(): die misst den Kernel
    (/sys/class/bluetooth), diese hier den Dienst. Beides kann auseinander
    liegen - ein angemeldeter Adapter ohne laufendes bluetoothd ist genau der
    Fall, den die alte Zeile behauptete.
    """
    try:
        import dbus
    except Exception as f:                                  # pragma: no cover
        return None, "python3-dbus ist nicht verfuegbar (%s)." % f
    try:
        bus = dbus.SystemBus()
        om = dbus.Interface(bus.get_object("org.bluez", "/"),
                            "org.freedesktop.DBus.ObjectManager")
        objekte = om.GetManagedObjects()
    except Exception as f:
        return None, dbus_fehler_deuten(f, adapter)
    adapter_pfade = [str(p) for p, s in objekte.items() if ADAPTER_IF in s]
    geraete = sum(1 for s in objekte.values() if "org.bluez.Device1" in s)
    if not adapter_pfade:
        return False, ("org.bluez antwortet, fuehrt aber keinen Adapter - "
                       "bluetoothd laeuft ohne angemeldete Hardware.")
    kurz = [p.rsplit("/", 1)[-1] for p in adapter_pfade]
    if adapter not in kurz:
        return False, ("org.bluez fuehrt " + ", ".join(kurz)
                       + " - eingestellt ist aber " + str(adapter) + ".")
    return True, ("org.bluez fuehrt " + ", ".join(kurz) + ", %d Geraet(e) "
                  "sichtbar." % geraete)


class BlueZFehlt(Exception):
    """python3-dbus fehlt oder BlueZ antwortet nicht."""


def dbus_fehler_deuten(fehler, adapter="hci0"):
    """Aus einem D-Bus-Fehler eine Anweisung machen.

    Die drei Faelle brauchen voellig verschiedene Abhilfen, sehen aber im
    Protokoll gleich aus, wenn man nur str(fehler) hinschreibt.

    Zur oft gehoerten Behauptung, seit Bookworm reiche die Gruppe bluetooth
    nicht mehr und man muesse eine eigene Richtliniendatei unter
    /etc/dbus-1/system.d/ ablegen: das ist nicht so. BlueZ bringt seine
    Richtlinie selbst mit, und darin steht wortwoertlich

        <!-- allow users of bluetooth group to communicate -->
        <policy group="bluetooth">
          <allow send_destination="org.bluez"/>
        </policy>

    (geprueft an bluez 5.64, /etc/dbus-1/system.d/bluetooth.conf). Die
    Gruppe IST der vorgesehene Weg.

    Was tatsaechlich schiefgehen kann: eine neue Gruppe wirkt erst in einer
    NEUEN Sitzung. Wird der Dienst aus der Oberflaeche gestartet, erbt er die
    Gruppen des Webservers.
    """
    text = str(fehler)
    # Erst die Frage, die alles andere erledigt: gibt es ueberhaupt einen
    # Bluetooth-Adapter? Ohne den startet systemd bluetooth.service gar nicht
    # (ConditionPathIsDirectory=/sys/class/bluetooth), und jede Anfrage an
    # org.bluez laeuft in die Aktivierungs-Zeitgrenze.
    ohne_geraet = not os.path.isdir("/sys/class/bluetooth")
    if "TimedOut" in text or "NoReply" in text \
            or "Failed to activate service" in text:
        if ohne_geraet:
            _zustand, _grund = adapterlage(adapter)
            return ("Der Dienst org.bluez liess sich nicht aktivieren, weil kein "
                    "Bluetooth-Geraet angemeldet ist. " + _grund
                    + " Urspruenglicher Fehler: " + text)
        return ("Der Dienst org.bluez liess sich nicht ansprechen und die "
                "Wartezeit ist abgelaufen - bluetoothd laeuft nicht oder "
                "antwortet nicht. Pruefen mit: systemctl status bluetooth. "
                "Starten mit: sudo systemctl enable --now bluetooth. "
                "Urspruenglicher Fehler: " + text)
    if ohne_geraet:
        _zustand, _grund = adapterlage(adapter)
        return (_grund + " Urspruenglicher Fehler: " + text)
    if "AccessDenied" in text or "Rejected send message" in text:
        return (bluez_zugriff_hinweis() + " Urspruenglicher Fehler: " + text)
    if "ServiceUnknown" in text or "was not provided by any .service" in text:
        return ("Der Dienst org.bluez antwortet nicht - bluetoothd laeuft nicht. "
                "Pruefen mit: systemctl status bluetooth. Starten mit: "
                "sudo systemctl enable --now bluetooth. Urspruenglicher Fehler: " + text)
    if "UnknownObject" in text or "No such object" in text or "DoesNotExist" in text:
        return ("BlueZ laeuft, kennt aber keinen Adapter {0}. Steckt ein "
                "Bluetooth-Adapter, und heisst er wirklich so? Liste mit: "
                "bluetoothctl list. Urspruenglicher Fehler: {1}".format(adapter, text))
    return text


def adresstyp_deuten(mac, adresstyp):
    """Taugt diese Adresse als dauerhafte Kennung?

    Rueckgabe: "fest" | "statisch" | "wechselnd" | "unbekannt"

    BlueZ liefert in Device1.AddressType nur "public" oder "random". Das
    genuegt nicht: sehr viele fest adressierte Beacons benutzen eine
    STATISCHE Zufallsadresse und sind trotzdem dauerhaft brauchbar. Die
    Unterscheidung steckt in den obersten zwei Bit des hoechstwertigen
    Adressbytes (Bluetooth-Kernspezifikation, "Device Address"):

        11  statisch zufaellig  - fest bis zum Neustart des Geraetes,
                                  in der Praxis dauerhaft
        01  aufloesbar privat   - wechselt typisch alle 15 Minuten
                                  (Telefone, Uhren, AirTags)
        00  nicht aufloesbar    - wechselt ebenfalls

    Fehlt AddressType, wird "unbekannt" zurueckgegeben - nicht geraten.
    """
    typ = (adresstyp or "").strip().lower()
    if typ == "public":
        return "fest"
    if typ != "random":
        return "unbekannt"
    hexz = re.sub(r"[^0-9A-Fa-f]", "", mac or "")
    if len(hexz) != 12:
        return "unbekannt"
    try:
        oben = int(hexz[0:2], 16) >> 6
    except ValueError:
        return "unbekannt"
    if oben == 0b11:
        return "statisch"
    return "wechselnd"


def _bytes_aus_dbus(wert):
    """dbus.Array von dbus.Byte in echte bytes wandeln.

    Ohne das scheitert spaeter json.dump() an der Zustandsdatei - dbus.Byte
    ist kein int, das json kennt.
    """
    try:
        return bytes(bytearray(int(b) & 0xFF for b in wert))
    except (TypeError, ValueError):
        return b""


class BlueZ:
    """Duenne Huelle um die BlueZ-D-Bus-Schnittstelle."""

    def __init__(self, adapter="hci0"):
        self.adaptername = adapter
        self.bus = None
        self.props = None
        self.adapter = None
        self.adapterpfad = "/org/bluez/" + adapter

    def verbinden(self):
        try:
            import dbus
        except ImportError as fehler:
            raise BlueZFehlt(
                "python3-dbus fehlt. Nachinstallieren mit: "
                "sudo apt-get install -y python3-dbus") from fehler
        try:
            self.bus = dbus.SystemBus()
            obj = self.bus.get_object(BLUEZ, self.adapterpfad)
            self.props = dbus.Interface(obj, PROPS_IF)
            self.adapter = dbus.Interface(obj, ADAPTER_IF)
        except Exception as fehler:  # noqa: BLE001
            raise BlueZFehlt(dbus_fehler_deuten(fehler, self.adaptername)) from fehler
        return True

    def einschalten(self):
        """Adapter einschalten. Ersetzt das frueher aufgerufene
        'hciconfig hci0 up' und den ganzen hciuart-Block im Startskript."""
        import dbus
        try:
            if not bool(self.props.Get(ADAPTER_IF, "Powered")):
                self.props.Set(ADAPTER_IF, "Powered", dbus.Boolean(True))
                time.sleep(1.0)
            return True
        except Exception as fehler:  # noqa: BLE001
            raise BlueZFehlt("Adapter lässt sich nicht einschalten. "
                             + dbus_fehler_deuten(fehler, self.adaptername))

    def aus_und_an(self):
        """Adapter aus- und wieder einschalten (Wachhund, Stufe 3).

        Das darf der Dienst ueber die D-Bus-Richtlinie von BlueZ; es ist
        dieselbe Eigenschaft, die einschalten() ohnehin setzt. Ein
        'systemctl restart bluetooth' waere die naechste Stufe. Der Dienst
        ruft ihn nicht selbst auf - er startet bluetoothd fuer alle Programme
        neu, und das entscheidet der Anwender. Das Protokoll nennt den Befehl.
        (Berichtigt in 1.3.20: bis dahin hiess es, er braeuchte "eine
        sudo-Regel, also eine systemweite Rechteaenderung" - loxberry darf
        systemctl ueber lbdefaults ohnehin, Entscheidung 2 vom 29.09.2026.)
        """
        import dbus
        try:
            self.props.Set(ADAPTER_IF, "Powered", dbus.Boolean(False))
            time.sleep(2.0)
            self.props.Set(ADAPTER_IF, "Powered", dbus.Boolean(True))
            time.sleep(2.0)
            return True
        except Exception as fehler:  # noqa: BLE001
            raise BlueZFehlt("Adapter lässt sich nicht neu aufsetzen. "
                             + dbus_fehler_deuten(fehler, self.adaptername))

    def sucht(self):
        """Laeuft die Suche gerade? None, wenn die Frage nicht zu klaeren ist.

        Ein sauberes True/False/None ist wichtig: der Wachhund darf im
        Zweifel NICHT zuschlagen (fail safe).
        """
        try:
            return bool(self.props.Get(ADAPTER_IF, "Discovering"))
        except Exception:  # noqa: BLE001
            return None

    def suche_starten(self, rssi_grenze=0):
        """Suche starten. Der Filter wird GESTUFT aufgebaut.

        Bis 1.2.10 stand hier EIN Aufruf mit try/except Exception: pass.
        Kannte eine aeltere BlueZ-Fassung einen der Schluessel nicht, fiel
        der GANZE Filter weg - einschliesslich Transport="le". Dann scannt
        der Adapter wieder klassisches Bluetooth mit, und niemand erfaehrt
        es. Jetzt wird der reichste Filter zuerst versucht und bei einem
        Fehlschlag Schluessel fuer Schluessel abgespeckt.

        Rueckgabe: die gesetzte Stufe (0 = gar kein Filter).
        """
        import dbus
        stufen = []
        try:
            grenze = int(rssi_grenze)
        except (TypeError, ValueError):
            grenze = 0
        if grenze < 0:
            # RSSI und Pathloss schliessen einander aus - nur einer von beiden.
            stufen.append({
                "Transport": dbus.String("le"),
                "DuplicateData": dbus.Boolean(True),
                "RSSI": dbus.Int16(grenze),
            })
        stufen.append({
            "Transport": dbus.String("le"),
            "DuplicateData": dbus.Boolean(True),
        })
        stufen.append({"Transport": dbus.String("le")})

        gesetzt = 0
        for nr, f in enumerate(stufen, 1):
            try:
                self.adapter.SetDiscoveryFilter(f)
                gesetzt = len(stufen) - nr + 1
                break
            except Exception:  # noqa: BLE001
                continue

        try:
            if not bool(self.props.Get(ADAPTER_IF, "Discovering")):
                self.adapter.StartDiscovery()
        except Exception as fehler:  # noqa: BLE001
            text = str(fehler)
            if "InProgress" not in text:
                raise BlueZFehlt("Suche lässt sich nicht starten. "
                                 + dbus_fehler_deuten(fehler, self.adaptername))
        return gesetzt

    def suche_beenden(self):
        try:
            self.adapter.StopDiscovery()
        except Exception:  # noqa: BLE001
            pass

    def geraet_lesen(self, pfad, geraet):
        """Ein Device1-Abbild in unsere Form bringen."""
        mac = mac_normieren(str(geraet.get("Address", "")))
        if not mac:
            return None, None
        rssi = geraet.get("RSSI")
        name = geraet.get("Alias") or geraet.get("Name") or ""
        txp = geraet.get("TxPower")
        mdata = {}
        for k, v in (geraet.get("ManufacturerData") or {}).items():
            try:
                mdata[int(k)] = _bytes_aus_dbus(v)
            except (TypeError, ValueError):
                continue
        sdata = {}
        for k, v in (geraet.get("ServiceData") or {}).items():
            sdata[str(k).lower()] = _bytes_aus_dbus(v)
        return mac, {
            "rssi": int(rssi) if rssi is not None else None,
            "name": str(name),
            "pfad": str(pfad),
            "adresstyp": str(geraet.get("AddressType", "") or ""),
            "txpower": int(txp) if txp is not None else None,
            # Gekoppelte, vertraute und verbundene Geraete werden beim
            # Aufraeumen VERSCHONT - RemoveDevice loescht sonst die Kopplung
            # einer fremden Tastatur oder eines Lautsprechers, lautlos und
            # dauerhaft.
            "paired": bool(geraet.get("Paired", False)),
            "trusted": bool(geraet.get("Trusted", False)),
            "connected": bool(geraet.get("Connected", False)),
            "mdata": mdata,
            "sdata": sdata,
        }

    def geraete(self):
        """Alle bekannten Geraete des Adapters.

        BlueZ liefert RSSI nur, solange das Geraet in Reichweite ist -
        genau das brauchen wir als Anwesenheitszeichen.
        """
        try:
            obj = self.bus.get_object(BLUEZ, "/")
            import dbus
            objmgr = dbus.Interface(obj, OBJMGR_IF)
            verwaltet = objmgr.GetManagedObjects()
        except Exception as fehler:  # noqa: BLE001
            raise BlueZFehlt("Geräteliste nicht lesbar. "
                             + dbus_fehler_deuten(fehler, self.adaptername))

        out = {}
        for pfad, schnittstellen in verwaltet.items():
            geraet = schnittstellen.get(DEVICE_IF)
            if not geraet:
                continue
            if not str(pfad).startswith(self.adapterpfad + "/"):
                continue
            mac, werte = self.geraet_lesen(pfad, geraet)
            if mac:
                out[mac] = werte
        return out

    def eigenschaften(self, pfad):
        """Alle Device1-Eigenschaften eines Pfades einzeln nachlesen.

        Wird von der Signalbetriebsart gebraucht: PropertiesChanged liefert
        nur die GEAENDERTEN Werte, meist also nur RSSI. Adresse und
        Werbedaten muessen dann einmal nachgeholt werden.
        """
        roh = self.roh_eigenschaften(pfad)
        if not roh:
            return None, None
        return self.geraet_lesen(pfad, roh)

    def roh_eigenschaften(self, pfad):
        """Nur das GetAll (Gruppe 13, B9): das Roh-Abbild (dict) eines Pfades oder None.

        Der Signalbetrieb haelt es je Pfad vor und mischt die Werte aus
        PropertiesChanged hinein; ausgelesen wird beides mit geraet_lesen().
        """
        try:
            import dbus
            obj = self.bus.get_object(BLUEZ, pfad)
            props = dbus.Interface(obj, PROPS_IF)
            return dict(props.GetAll(DEVICE_IF))
        except Exception:  # noqa: BLE001
            return None

    def batterie_lesen(self, pfad, zeitgrenze=12):
        """Batteriestand ueber GATT lesen. Rueckgabe: (prozent, meldung).

        Gruppe 13 (E1): die Meldung "kein Battery Service" beginnt mit KEIN_BATTERY_SERVICE -
        nur sie macht einen Tag "unmoeglich"; Zeitgrenze und "nicht erreichbar" nicht.

        BlueZ bildet nach einer Verbindung org.bluez.Battery1 mit der
        Eigenschaft Percentage auf das Geraeteobjekt ab, WENN das Geraet den
        Battery Service (0x180F) anbietet. Das erspart den Umgang mit
        GattService1/GattCharacteristic1 von Hand.

        Der Aufrufer muss die Suche vorher anhalten und danach wieder
        starten - waehrend einer Verbindung sieht der Adapter nichts.
        """
        import dbus     # noqa: F401  (nur damit ein fehlendes dbus hier auffaellt)
        geraet = None
        verbunden_von_uns = False
        try:
            obj = self.bus.get_object(BLUEZ, pfad)
            geraet = dbus.Interface(obj, DEVICE_IF)
            props = dbus.Interface(obj, PROPS_IF)
        except Exception as fehler:  # noqa: BLE001
            return None, "Geräteobjekt nicht erreichbar: " + str(fehler)

        try:
            if not bool(props.Get(DEVICE_IF, "Connected")):
                # Mit Zeitgrenze (seit 1.3.20, Pruefung 29.09.2026, C14): ohne
                # sie wartet dbus-python die Vorgabe von 25 s, und so lange
                # steht die Auswertung. Der Wert gilt auch fuer das Warten auf
                # ServicesResolved unten.
                geraet.Connect(timeout=zeitgrenze)
                verbunden_von_uns = True
            ende = time.time() + zeitgrenze
            while time.time() < ende:
                try:
                    if bool(props.Get(DEVICE_IF, "ServicesResolved")):
                        break
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.5)
            wert = props.Get(BATTERY_IF, "Percentage")
            return int(wert), ""
        except Exception as fehler:  # noqa: BLE001
            text = str(fehler)
            if "Battery1" in text or "UnknownInterface" in text or "InvalidArgs" in text:
                return None, (KEIN_BATTERY_SERVICE + "Das Gerät bietet keinen Battery Service (0x180F) an. "
                              "Die meisten Beacons sind nicht verbindungsfähig.")
            return None, text
        finally:
            if verbunden_von_uns and geraet is not None:
                try:
                    geraet.Disconnect()
                except Exception:  # noqa: BLE001
                    pass

    def vergessen(self, pfad):
        """Geraet aus dem BlueZ-Zwischenspeicher entfernen.

        Ohne das sammelt BlueZ mit der Zeit hunderte Eintraege an, und alte
        Geraete tauchen ohne RSSI immer wieder in der Liste auf.

        ACHTUNG: bei einem GEKOPPELTEN Geraet loescht RemoveDevice die
        Kopplung. Der Aufrufer prueft das vorher (siehe aufraeumen()).
        """
        try:
            self.adapter.RemoveDevice(pfad)
            return True
        except Exception:  # noqa: BLE001
            return False
