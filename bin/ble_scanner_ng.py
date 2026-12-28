#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BLE-Scanner NG - Dienst

Sucht dauerhaft nach Bluetooth-Low-Energy-Geraeten und meldet je
konfiguriertem Tag, ob es in Reichweite ist. Zustaende gehen per MQTT
retained an den Broker; auf Wunsch zusaetzlich als virtueller Eingang
per HTTP an den Miniserver, wie es die Originalfassung getan hat.

Grundlage ist das Plugin von Christian Woerstenfeld. Der Dienst wurde fuer
LoxBerry 4 neu geschrieben; die Aenderungen stehen in NOTICE.

Zwei Betriebsarten (Einstellung "betriebsart"):

  signal   BlueZ meldet jede Aenderung ueber PropertiesChanged; der Dienst
           bekommt damit JEDES Werbepaket statt einer Stichprobe je Runde.
           Braucht python3-gi - das steht seit jeher in dpkg/apt und wurde
           bis 1.2.10 nie benutzt. Eine Sicherungsabfrage laeuft trotzdem
           alle 30 Sekunden mit, damit ein verpasstes Signal nichts kostet.

  abfrage  der Weg bis 1.2.10: alle `intervall` Sekunden einmal
           GetManagedObjects(). Bleibt als Rueckfallebene bestehen.
"""

import errno
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bl_common as gem      # noqa: E402


# Grund einer abgewiesenen MQTT-Anmeldung in Worten. paho 1.x liefert die
# CONNACK-Codes aus MQTT 3.1.1 (1-5), paho 2.x fuer dieselben Faelle die
# Ursachencodes aus MQTT 5 (132-136) - je nach installierter Fassung kommt
# also die eine ODER die andere Zahl an (Regeln/07). Nachgetragen 17.09.2026.
MQTT_ANMELDUNG_TEXT = {
    1: "der Broker lehnt die Protokollfassung ab",
    2: "der Broker lehnt die Kennung des Clients ab",
    3: "der Broker ist nicht verfuegbar",
    4: "Benutzer oder Kennwort des Brokers sind falsch (System -> MQTT Gateway)",
    5: "nicht berechtigt - Benutzer und Kennwort des Brokers pruefen (System -> MQTT Gateway)",
}
for _alt, _neu in ((1, 132), (2, 133), (3, 136), (4, 134), (5, 135)):
    MQTT_ANMELDUNG_TEXT[_neu] = MQTT_ANMELDUNG_TEXT[_alt]


def mqtt_anmeldegrund(rc):
    """'Code 135: nicht berechtigt - ...' aus einer Zahl oder einem ReasonCode."""
    try:
        code = int(getattr(rc, "value", rc))
    except (TypeError, ValueError):
        return "Code %s" % rc
    return "Code %d: %s" % (code, MQTT_ANMELDUNG_TEXT.get(code, "unbekannter Grund"))
import bl_beacon             # noqa: E402
import ms_tls                # noqa: E402

import logging               # noqa: E402
import logging.handlers  # noqa: E402


# ---------------------------------------------------------------------------
# Protokoll
# ---------------------------------------------------------------------------
#
# Nur EIN Schreiber auf die Datei. Bis 1.2.10 leitete daemon/daemon stdout
# nach derselben Datei um, in die Python zusaetzlich einen FileHandler
# schrieb - jede Zeile stand doppelt drin, aus zwei Puffern verschraenkt.
# Seit 1.3.20 ist der eine Schreiber der Dienst selbst (log_datei_einrichten()
# unten); die Startwege leiten nur noch in ble_scanner_ng_start.log um.

LOG_DATEI = os.path.join(gem.LOG_DIR, "ble_scanner_ng.log")


def _log_einrichten():
    # Beim EINBINDEN nach STDERR, nicht nach stdout. Im Dienstbetrieb stellt
    # main() auf die eigene Datei um (log_datei_einrichten(), seit 1.3.20).
    #
    # daemon/daemon und bl_dienst() starten mit ">> $log 2>&1" - im Protokoll
    # landet also beides. Aber stdout ist die Leitung, auf der Werkzeuge ihre
    # Antwort ausgeben: bl_selbsttest.py --json und bl_lesen.py binden dieses
    # Modul ein, und sein Protokoll schob sich dann VOR das JSON. Gemessen am
    # 13.09.2026 am Gerät: die Pruefzeile "Besteht die Python-Seite ihre
    # eigene Pruefung?" stand auf "nicht pruefbar", weil json_decode an zwei
    # vorangestellten INFO-Zeilen scheiterte. Eine Zeile behebt die ganze
    # Klasse.
    handlers = [logging.StreamHandler(sys.stderr)]
    if os.environ.get("BLE_LOGDATEI") == "1":
        try:
            os.makedirs(gem.LOG_DIR, exist_ok=True)
            # WatchedFileHandler, NICHT FileHandler.
            # Am Geraet gemessen (06.09.2026, LoxBerry 4.0.0.15): log/plugins liegt auf
            # einer Ramdisk (/dev/zram0). Wird sie geleert, ist die Protokolldatei fort -
            # und ein FileHandler, der sie beim Start EINMAL geoeffnet hat, schreibt bis
            # zum naechsten Neustart in einen geloeschten Inode. Sichtbar wird davon
            # nichts. Der WatchedFileHandler prueft bei jeder Zeile Geraetenummer und
            # Inode und oeffnet noetigenfalls neu; er steht in der Standardbibliothek.
            # Aufgefallen am Heimkino-Dienst, der sieben Stunden ohne Protokoll lief.
            handlers.append(logging.handlers.WatchedFileHandler(LOG_DATEI))
        except OSError:
            pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )


_log_einrichten()
log = logging.getLogger("ble_scanner_ng")


_ANSAGE_STAND = {}     # Anlass|Name -> [gestoert, letzter Ruf, Abstand zum naechsten (None: keiner mehr noetig)]


def ansage_lage(anlass, gestoert, name="", frist=0):
    """Seit 1.3.31: den Zustand eines Anlasses an bl_ansage.php geben. Ausgabeart, Nachtruhe, Sperre und Schalter prueft die gemeinsame Sprachausgabe.
    Die Flanke und den ersten Lauf merkt die Bruecke. name: nur fuer die Unterscheidung, nie eine Geraetekennung im Satz. Ein Fehler stoert den Dienst nicht.
    In jedem Takt rufen: Gestoert geht jede Minute hinaus, in Ordnung beim Wechsel und danach, bis die Bruecke geantwortet hat und nichts mehr wartet."""
    schluessel = anlass + "|" + name
    alt = _ANSAGE_STAND.get(schluessel)
    jetzt = time.monotonic()
    neu = alt is None or alt[0] != bool(gestoert)
    if not neu and (alt[2] is None or jetzt - alt[1] < alt[2]):
        return
    stand = _ANSAGE_STAND[schluessel] = [bool(gestoert), jetzt, 60 if neu or gestoert else min(900, 2 * alt[2])]
    pfad = os.path.dirname(os.path.abspath(__file__))
    aufruf = ["php", os.path.join(pfad, "bl_ansage.php"), anlass, "1" if gestoert else "0", os.path.basename(pfad), name, str(int(frist))]

    def laufen():
        try:
            antwort = subprocess.run(aufruf, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=False).stdout
        except (OSError, subprocess.SubprocessError):
            return
        if b"ANSAGE;STAND=1" in antwort and not neu and not gestoert:
            stand[2] = 60 if b";WARTET=1" in antwort else None

    threading.Thread(target=laufen, name="ansage", daemon=True).start()


def konfiguration_vervollstaendigen():
    """Seit 1.3.40 (Regeln/05): fehlende Vorgaben einmal in die Datei schreiben - beim Dienststart.

    Geschrieben wird ueber bin/bl_vervollstaendigen.php und damit ueber bl_lib.php, nicht von hier:
    ein Schreiber fuer ein Format (siehe bl_common.py nach konfiguration_lesen()). Gemessen am Geraet
    11.11.2026 nach dem Update auf 1.3.38: fuenf Vorgaben fehlten in der Datei. Eine Zeile ins
    Protokoll nur, wenn etwas ergaenzt wurde oder der Aufruf scheiterte; nie ein Wert.
    Rueckgabe: die Ausgabezeile des Skripts oder "" (fuer die Pruefung)."""
    pfad = os.path.dirname(os.path.abspath(__file__))
    aufruf = ["php", os.path.join(pfad, "bl_vervollstaendigen.php"), os.path.basename(pfad)]
    try:
        r = subprocess.run(aufruf, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=False)
    except (OSError, subprocess.SubprocessError) as fehler:
        log.warning("Konfiguration nicht vervollstaendigt: Aufruf von bl_vervollstaendigen.php scheiterte (%s)", fehler)
        return ""
    zeile = r.stdout.decode("utf-8", "replace").strip().splitlines()
    zeile = zeile[-1] if zeile else ""
    if r.returncode != 0 or not zeile.startswith("VERVOLLSTAENDIGEN;"):
        log.warning("Konfiguration nicht vervollstaendigt: Rueckgabe %s, Ausgabe %r", r.returncode, zeile[:200])
    elif ";STAND=ergaenzt;" in zeile:
        log.info("Konfiguration vervollstaendigt - fehlende Vorgaben in die Datei geschrieben: %s",
                 zeile.split("SCHLUESSEL=", 1)[-1])
    return zeile


class GleicheMeldungBremse(logging.Filter):
    """Gleiche Meldung ab WARNING hoechstens einmal je Stunde (seit 1.3.20).

    Regeln/03 ("Wer ein Protokoll anzeigt, muss es auch schreiben - gebremst"):
    bei einem BlueZ-Ausfall schrieben Sicherungsabfrage, Wiederverbindung und
    verbinden_mit_geduld() ungebremst je 30 s zwei ERROR-Zeilen, rund 5 700 am
    Tag auf der Ramdisk (Pruefung 29.09.2026, C13). Jetzt steht die erste
    Zeile da; Wiederholungen derselben Meldung werden gezaehlt und beim
    naechsten Durchlassen als Zusatz genannt. Fehlt die Protokolldatei
    (Ramdisk geleert, Logwartung), setzt sich die Bremse zurueck - sonst
    unterdrueckte sie die erste Zeile der neuen Datei.
    """

    SPERRE = 3600

    def __init__(self, datei):
        super().__init__()
        self.datei = datei
        self.zuletzt = {}      # Meldung -> (Zeitpunkt, unterdrueckt)

    def filter(self, satz):
        if satz.levelno < logging.WARNING:
            return True
        if self.datei and not os.path.exists(self.datei):
            self.zuletzt.clear()
        try:
            text = satz.getMessage()
        except Exception:  # noqa: BLE001
            return True
        jetzt = time.monotonic()
        vorher = self.zuletzt.get(text)
        if vorher is not None and jetzt - vorher[0] < self.SPERRE:
            self.zuletzt[text] = (vorher[0], vorher[1] + 1)
            return False
        if vorher is not None and vorher[1]:
            satz.msg = "%s (in der Stunde davor %d-mal wiederholt, nicht geschrieben)" % (
                text, vorher[1])
            satz.args = None
        self.zuletzt[text] = (jetzt, 0)
        return True


def log_datei_einrichten():
    """Im Dienstbetrieb schreibt der Dienst sein Protokoll SELBST (seit 1.3.20).

    Bis 1.3.19 schrieb er nur nach stderr, und die vier Startwege leiteten mit
    ">> ble_scanner_ng.log" in die Datei um. Die Kappung tauscht die Datei per
    os.replace aus - danach schrieb der Dienst in einen geloeschten Inode, und
    jede Zeile ging verloren (in WSL gemessen, Pruefung 29.09.2026, C5: fd 1
    und 2 auf "(deleted)"). Das ist die dritte Protokollart aus Regeln/03, bei
    der ein WatchedFileHandler NICHT hilft, solange ihn nur eine
    Umgebungsvariable einschaltet, die kein Startweg setzt.

    Jetzt, im installierten Zustand: nur der WatchedFileHandler auf die eigene
    Datei, kein zweiter Kanal (Regeln/03, "Genau ein Prozess schreibt in die
    Logdatei"). Die Startwege leiten nur noch in ble_scanner_ng_start.log um;
    dort steht, was vor diesem Aufruf scheitert. Nicht installiert (Pruefstand,
    ausgepacktes Archiv) bleibt es bei stderr, ausser BLE_LOGDATEI=1.
    Gerufen wird das nur in main() - bl_selbsttest.py und bl_lesen.py binden
    dieses Modul ein und duerfen nicht in das Dienstprotokoll schreiben.
    """
    wurzel = logging.getLogger()
    if gem.INSTALLIERT or os.environ.get("BLE_LOGDATEI") == "1":
        try:
            os.makedirs(gem.LOG_DIR, exist_ok=True)
            datei = logging.handlers.WatchedFileHandler(LOG_DATEI)
            datei.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S"))
            for h in list(wurzel.handlers):
                wurzel.removeHandler(h)
            wurzel.addHandler(datei)
        except OSError as fehler:
            log.warning("Protokolldatei %s nicht zu oeffnen (%s) - es bleibt bei stderr.",
                        LOG_DATEI, fehler)
    log.addFilter(GleicheMeldungBremse(LOG_DATEI))


# ---------------------------------------------------------------------------
# MQTT
# ---------------------------------------------------------------------------

def mqtt_zugangsdaten():
    """Zugangsdaten des MQTT-Gateways aus general.json lesen.
    Gross- und Kleinschreibung ist dort uneinheitlich - beide Varianten."""
    # Ohne Wurzel (ausgepacktes Archiv) gibt es keinen Broker der Anlage. Bis
    # 1.3.18 wurde der Pfad dann relativ zum Arbeitsverzeichnis gebildet.
    if not gem.HOME_DIR:
        log.warning("Keine LoxBerry-Wurzel - MQTT nicht möglich")
        return None
    pfad = os.path.join(gem.HOME_DIR, "config", "system", "general.json")
    try:
        with open(pfad, "r", encoding="utf-8") as fh:
            daten = json.load(fh)
    except (OSError, ValueError) as fehler:
        log.warning("general.json nicht lesbar (%s) - MQTT nicht möglich", fehler)
        return None
    for abschnitt in ("Mqtt", "mqtt"):
        block = daten.get(abschnitt)
        if not isinstance(block, dict):
            continue

        def hole(*namen):
            for n in namen:
                if block.get(n):
                    return block[n]
            return None

        host = hole("Brokerhost", "brokerhost")
        if not host:
            continue
        # Ein unsinniger Port darf den ganzen Dienst nicht beenden - bis
        # 1.2.10 warf int() hier ein ValueError, und die Hauptschleife hatte
        # kein try darum.
        try:
            port = int(hole("Brokerport", "brokerport") or 1883)
        except (TypeError, ValueError):
            log.warning("Brokerport in general.json ist keine Zahl - es gilt 1883")
            port = 1883
        return {"host": str(host), "port": port,
                "user": hole("Brokeruser", "brokeruser"),
                "pass": hole("Brokerpass", "brokerpass")}
    log.warning("Kein MQTT-Broker in general.json gefunden")
    return None


# ---------------------------------------------------------------------------
# Zurueckbehaltene Themen am Broker loeschen - UND NACHLESEN (seit 1.3.19)
# ---------------------------------------------------------------------------
#
# Drei Aufrufer: der Dienst raeumt einmal die Altwerte aus Vorfassungen ab
# (server/ok und server/adapter_ok gingen bis 1.3.18 retained, bis 1.3.11
# sogar jedes Thema), er raeumt nach einem Praefixwechsel das alte Praefix
# ab, und uninstall/uninstall ruft "ble_scanner_ng.py --mqtt-leeren".
#
# Geloescht wird mit leerer Nutzlast und Retain (QoS 1), und hinterher wird
# NACHGELESEN: ein neues Abonnement bekommt alles, was noch behalten ist. Erst
# dann gilt die Sache als erledigt - der Rueckgabewert von publish() sagt nur,
# dass etwas abging (Regeln/07, Beschattungswaechter 0.9.19 und BatterieBMS
# 0.9.22: Merker nach dem Senden, Altwert stand weiter im Broker).
#
# Beide Abonnements gelten erst mit ihrem SUBACK. Ein Broker, dessen ACL das
# Lesen verweigert, antwortet mit 0x80 und schickt danach nichts; ungeprueft
# hiesse das "nichts behalten" (Muster 11 der Nachlese). CONNACK ungleich 0
# heisst ebenso "nicht zu fragen", nie "nichts belegt". Bauart:
# broker_leeren() in APC-UPS 1.2.13 (apc_common.py).
#
# auswahl(rest) entscheidet je Thema (rest = Thema ohne "<praefix>/").
# nach_loeschen(themen) laeuft unmittelbar nach den Loeschungen, vor dem
# Nachlesen - dort geht der gueltige Wert hinterher.
#
# Rueckgabe {"rc", "geleert", "rest", "grund", "werte"}: rc 0 = nichts (mehr)
# behalten, 1 = nach dem Loeschen stand noch etwas, 2 = nicht zu fragen.
#
# 1.3.38 (K11): nur_lesen=True loescht nichts - es liest nur das, was der
# Broker beim ersten Abonnement behalten zurueckgibt, nach "werte" (Thema ->
# Nutzlast als Text) und endet mit rc 0. Derselbe Weg mit denselben Wachen
# (CONNACK, SUBACK); der Dienst liest so beim Start seine eigenen
# zurueckbehaltenen Zeitpunkte (Dienst.zeiten_nachlesen()).
#
# Den Grund einer abgewiesenen Anmeldung nennt seit 1.3.20 mqtt_anmeldegrund()
# oben - EINE Tabelle fuer 1-5 (paho 1.x) und 132-136 (paho 2.x). Bis 1.3.19
# stand hier eine zweite, die 134 und 135 nicht kannte: unter paho 2.x meldete
# die Deinstallation bei falschen Zugangsdaten "unbekannter Grund" (Pruefung
# 29.09.2026, MQTT 7).

def broker_leeren(praefix, auswahl, warten=1.5, nach_loeschen=None, nur_lesen=False):
    erg = {"rc": 2, "geleert": [], "rest": [], "grund": "", "werte": {}}
    praefix = str(praefix or "").strip("/")
    if not praefix or "#" in praefix or "+" in praefix:
        erg["grund"] = "das Themenpraefix '{0}' taugt nicht fuer ein Abonnement".format(praefix)
        return erg
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        erg["grund"] = "das Paket paho-mqtt fehlt"
        return erg
    z = mqtt_zugangsdaten()
    if not z:
        erg["grund"] = "kein MQTT-Broker in general.json"
        return erg
    wo = "{0}:{1}".format(z["host"], z["port"])
    gesehen = set()
    angemeldet = threading.Event()
    code = {"wert": None}
    subacks = {}

    def bei_verbindung(_k, _d, _f, *rest):
        # paho 1.x und VERSION1: rc als Zahl; VERSION2: ReasonCode mit .value
        try:
            code["wert"] = int(getattr(rest[0], "value", rest[0]) or 0) if rest else 0
        except (TypeError, ValueError):
            code["wert"] = 0
        angemeldet.set()

    def bei_nachricht(_k, _d, n):
        # Nur BEHALTENES mit Inhalt: ein live gesendeter Wert ist keine
        # Altlast, und ein leeres Thema ist schon geloescht.
        if not (n.retain and n.payload):
            return
        thema = str(n.topic)
        if thema.startswith(praefix + "/") and auswahl(thema[len(praefix) + 1:]):
            gesehen.add(thema)
            if nur_lesen:
                try:
                    erg["werte"][thema] = bytes(n.payload).decode("utf-8", "replace")[:64]
                except (TypeError, ValueError):
                    pass

    def bei_abo(_k, _d, mid, codes, *_rest):
        werte = []
        try:
            for c in (codes or ()):
                werte.append(int(getattr(c, "value", c)))
        except (TypeError, ValueError):
            werte = [0x80]
        subacks[mid] = werte or [0x80]

    def abonnieren():
        """praefix/# abonnieren und den SUBACK abwarten. "" = bestaetigt."""
        erg_sub = k.subscribe(praefix + "/#")
        try:
            rc_sub, mid = int(erg_sub[0]), erg_sub[1]
        except (TypeError, ValueError, IndexError):
            return "das Abonnement liess sich nicht absenden ({0!r})".format(erg_sub)
        if rc_sub != 0:
            return "das Abonnement liess sich nicht absenden (rc {0})".format(rc_sub)
        ende = time.time() + 10
        while mid not in subacks and time.time() < ende:
            time.sleep(0.05)
        if mid not in subacks:
            return "der Broker {0} hat das Abonnement nicht bestaetigt (kein SUBACK)".format(wo)
        schlecht = [w for w in subacks[mid] if w >= 0x80]
        if schlecht:
            return ("der Broker {0} verweigert das Lesen von '{1}/#' (SUBACK 0x{2:02X})"
                    .format(wo, praefix, schlecht[0]))
        return ""

    name = "ble-scanner-ng-leeren-{0}".format(os.getpid())
    k = None
    for art in ("VERSION2", "VERSION1"):
        api = getattr(getattr(mqtt, "CallbackAPIVersion", None), art, None)
        if api is None:
            continue
        try:
            k = mqtt.Client(api, client_id=name)
            break
        except (AttributeError, TypeError, ValueError):
            k = None
    if k is None:
        k = mqtt.Client(client_id=name)          # paho-mqtt 1.x
    k.on_connect = bei_verbindung
    k.on_message = bei_nachricht
    k.on_subscribe = bei_abo
    if z.get("user"):
        k.username_pw_set(str(z["user"]), str(z.get("pass") or "") or None)
    try:
        k.connect(z["host"], z["port"], 30)
    except Exception as fehler:  # noqa: BLE001
        erg["grund"] = "der Broker {0} ist nicht erreichbar ({1}: {2})".format(
            wo, type(fehler).__name__, fehler)
        return erg
    k.loop_start()
    try:
        if not angemeldet.wait(10):
            erg["grund"] = "der Broker {0} hat auf die Verbindung nicht geantwortet".format(wo)
            return erg
        if code["wert"]:
            erg["grund"] = "der Broker {0} hat die Anmeldung abgewiesen (CONNACK {1})".format(
                wo, mqtt_anmeldegrund(code["wert"]))
            return erg
        grund = abonnieren()
        if grund:
            erg["grund"] = grund
            return erg
        time.sleep(warten)
        k.unsubscribe(praefix + "/#")
        if nur_lesen:
            erg["rc"] = 0
            return erg
        zu_leeren = sorted(gesehen)
        for thema in zu_leeren:
            info = k.publish(thema, b"", qos=1, retain=True)
            try:
                info.wait_for_publish(5)
            except TypeError:                    # paho 1.x vor 1.6 kennt kein timeout
                info.wait_for_publish()
        erg["geleert"] = zu_leeren
        if nach_loeschen is not None and zu_leeren:
            try:
                nach_loeschen(zu_leeren)
            except Exception:  # noqa: BLE001
                pass
        gesehen.clear()
        grund = abonnieren()
        if grund:
            erg["grund"] = "Nachlesen nicht moeglich - " + grund
            return erg
        time.sleep(warten)
        erg["rest"] = sorted(gesehen)
        erg["rc"] = 1 if erg["rest"] else 0
    except Exception as fehler:  # noqa: BLE001
        erg["rc"] = 2
        erg["grund"] = "das Loeschen am Broker {0} scheiterte ({1}: {2})".format(
            wo, type(fehler).__name__, fehler)
    finally:
        try:
            k.disconnect()
        except Exception:  # noqa: BLE001
            pass
        k.loop_stop()
    return erg


def mqtt_leeren():
    """Fuer uninstall/uninstall: die zurueckbehaltenen Themen dieser Linie am
    Broker abraeumen und nachlesen (seit 1.3.19).

    Entschieden am 18.09.2026 (Regeln/07): ein retained Letzter Wille ist nur
    erlaubt, wenn die Deinstallation das Thema abraeumt - sonst bliebe die 0
    eines entfernten Plugins fuer immer stehen. Bis 1.3.18 gab uninstall nur
    einen Hinweis aus. Geraeumt wird jedes Thema unter dem Praefix aus der
    Konfiguration, dessen Stamm diese Linie fuehrt (gem.stamm_der_linie),
    samt Altlasten aus Vorfassungen; ein fremdes Thema und die Themen eines
    anderen Scanners bleiben stehen.

    Ausgabe in der Form der Installationsmeldungen; Rueckgabe 0 erledigt,
    1 Reste, 2 nicht moeglich.
    """
    cfg, _tags, _alt = gem.konfiguration_lesen()
    praefix = (cfg.get("themenpraefix") or "blescanner").strip("/") or "blescanner"
    scanner = (cfg.get("scanner_name") or "").strip() or gem.rechnername()
    # SEIT 1.3.20 auch das zuletzt benutzte Praefix aus gem.PRAEFIX_DATEI,
    # wenn es abweicht (Pruefung 29.09.2026, MQTT 8). Das alte Praefix raeumte
    # bis dahin nur der LAUFENDE Dienst ab; wurde es bei angehaltenem Dienst
    # geaendert und das Plugin danach deinstalliert, blieben dessen retained
    # Themen - samt server/online=0 - fuer immer stehen.
    praefixe = [praefix]
    try:
        with open(gem.PRAEFIX_DATEI, "r", encoding="utf-8") as fh:
            alt = fh.read().strip().strip("/")
    except OSError:
        alt = ""
    if alt and alt != praefix:
        praefixe.append(alt)
    rc_gesamt = haus_leeren()
    for p in praefixe:
        erg = broker_leeren(p, lambda rest: gem.stamm_der_linie(rest, scanner) != "")
        if erg["rc"] == 2:
            print("<INFO> MQTT: zurueckbehaltene Themen unter {0}/ nicht geleert - {1}. "
                  "Von Hand: mosquitto_pub -r -n -t <thema>".format(p, erg["grund"]))
            rc_gesamt = max(rc_gesamt, 2)
            continue
        if erg["rest"]:
            print("<WARNING> MQTT: {0} zurueckbehaltene Themen stehen nach dem Loeschen "
                  "noch im Broker: {1}".format(len(erg["rest"]), ", ".join(erg["rest"])))
            rc_gesamt = max(rc_gesamt, 1)
            continue
        if erg["geleert"]:
            print("<OK> MQTT: {0} zurueckbehaltene Themen unter {1}/ geloescht und "
                  "nachgelesen.".format(len(erg["geleert"]), p))
        else:
            print("<OK> MQTT: unter {0}/ stand nichts zurueckbehalten (nachgelesen).".format(p))
    return rc_gesamt


def haus_leeren():
    """Fuer --mqtt-leeren (Deinstallation, Gruppe 13): die EIGENEN Haus-Themen (Merkliste
    gem.HAUS_MERKER) am Broker loeschen und nachlesen - Regeln/07 Nr. 15. Fremde haus/...
    bleiben stehen. Rueckgabe 0 erledigt/nichts zu tun, 1 Reste, 2 nicht moeglich."""
    try:
        with open(gem.HAUS_MERKER, "r", encoding="utf-8") as fh:
            eigen = {z.strip() for z in fh if z.strip().startswith("haus/")}
    except OSError:
        eigen = set()
    if not eigen:
        print("<OK> MQTT: keine eigenen Haus-Themen gemerkt.")
        return 0
    erg = broker_leeren("haus", lambda rest: ("haus/" + rest) in eigen)
    if erg["rc"] == 2:
        print("<INFO> MQTT: eigene Haus-Themen nicht geleert - {0}. Von Hand: "
              "mosquitto_pub -r -n -t <thema> fuer {1}".format(erg["grund"], ", ".join(sorted(eigen))))
        return 2
    if erg["rest"]:
        print("<WARNING> MQTT: {0} eigene Haus-Themen stehen nach dem Loeschen noch im Broker: {1}"
              .format(len(erg["rest"]), ", ".join(erg["rest"])))
        return 1
    print("<OK> MQTT: {0} eigene Haus-Themen geloescht und nachgelesen (fremde haus/... "
          "unberuehrt).".format(len(erg["geleert"])))
    try:
        os.unlink(gem.HAUS_MERKER)
    except OSError:
        pass
    return 0


def klima_lesen_cli():
    """Fuer den Reiter Test (1.3.45, --klima-lesen): die zurueckbehaltenen haus/klima/... am Broker lesen, nichts
    loeschen. Eine Zeile JSON {rc, grund, werte}; rc 0 gelesen, 2 nicht zu fragen. Rueckgabe 0 - die Aussage steht
    im JSON."""
    erg = broker_leeren(gem.KLIMA_STAMM, lambda _rest: True, warten=1.0, nur_lesen=True)
    print(json.dumps({"rc": erg["rc"], "grund": erg["grund"], "werte": erg["werte"]}, ensure_ascii=False,
                     sort_keys=True))
    return 0


def _haus_bereiche():
    """1.3.50 (Entscheidung des Hausherrn 23.11.2026 "Nur gemeinsame Bereiche", Regeln/07): das gemeinsame
    Modul haus_bereiche.py neben dem Dienst, beim ersten Aufruf geladen."""
    hier = os.path.dirname(os.path.abspath(__file__))
    if hier not in sys.path:
        sys.path.insert(0, hier)
    import haus_bereiche  # noqa: E402
    return haus_bereiche


def praefix_haus_melden(praefix):
    """1.3.50: einmal je Aenderung eine Protokollzeile, solange das Praefix auf einen gemeinsamen Bereich unter
    haus/ faellt; der Versand bleibt, wie er ist. Rueckgabe der gemeldete Bereich oder ""."""
    hb = _haus_bereiche()
    bereich = hb.hb_melden_faellig(praefix)
    if bereich:
        log.warning("%s", hb.hb_logtext(praefix, bereich))
    return bereich


class Mqtt:
    """Duenne Huelle um paho-mqtt. Faellt still aus, wenn Bibliothek oder
    Gateway fehlen - der HTTP-Weg funktioniert dann weiter.

    paho verbindet nach einem Abbruch von SELBST wieder; loop_start() laesst
    loop_forever() in einem Thread laufen, und der hat seine eigene
    Wiederverbindungsschleife.

    Zwei Dinge, die bis 1.1.0 falsch waren und behoben bleiben:

    1. Der ERSTE Verbindungsversuch. connect_async() plus loop_start() in
       JEDEM Fall - sonst verschwindet jede spaetere Nachricht spurlos.
    2. Nach einem Neustart des Brokers sind die retained-Werte weg. Der
       on_connect-Behandler verlangt deshalb eine vollstaendige Neumeldung.

    Neu in 1.3.0: die Neumeldungsmarke ist ein threading.Event. Bis 1.2.10
    war es ein bool, das der paho-Netzfaden setzte und der Hauptfaden las
    und danach auf False setzte - faellt eine Neuverbindung genau
    dazwischen, ging sie verloren, und die vollstaendige Neumeldung
    unterblieb.
    """

    def __init__(self, praefix):
        self.praefix = praefix
        self.client = None
        self.verbunden = False
        self.neumeldung = threading.Event()
        self.verluste = 0
        self.gesendet = 0
        self.letzter_erfolg = 0
        self.abo_rueckruf = None
        # Seit 1.3.19: nach JEDER gelungenen Anmeldung (auch nach einer
        # Neuverbindung durch paho) - der Dienst stoesst dort das Abraeumen
        # von Altwerten und altem Praefix an. Laeuft in einem eigenen Faden.
        self.nach_verbindung = None

    def start(self):
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            log.error("paho-mqtt fehlt - MQTT bleibt aus. "
                      "Paket python3-paho-mqtt nachinstallieren.")
            return False
        zugang = mqtt_zugangsdaten()
        if not zugang:
            return False
        # Die Fassung wird abgetastet, nicht angenommen: paho-mqtt 2.x schreibt
        # bei VERSION1 eine DeprecationWarning in JEDES Protokoll (am Geraet an
        # 2.1.0 gemessen, 06.09.2026), paho 1.x kennt die Aufzaehlung gar nicht.
        try:
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        except (AttributeError, TypeError):
            try:
                self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION1)
            except (AttributeError, TypeError):
                self.client = mqtt.Client()      # paho-mqtt 1.x
        if zugang["user"]:
            self.client.username_pw_set(zugang["user"], zugang["pass"] or "")
        # Das Testament traegt denselben Retain-Stand wie das Thema selbst -
        # server/online ist der Letzte Wille (Tabelle: retained). Genau deshalb
        # ist es NICHT das Lebenszeichen: stirbt der Prozess hart, setzt der
        # Broker die 0 von selbst. Das Lebenszeichen ist server/ts und geht
        # fluechtig. Die drei Bedingungen aus Regeln/07 (18.09.2026): (a)
        # online=1 in bei_verbindung() - bei JEDER Anmeldung, auch nach einer
        # Neuverbindung durch paho; und ein Praefixwechsel baut seit 1.3.19
        # eine neue Verbindung mit neuem Willen auf. (b) beide retained. (c)
        # uninstall/uninstall ruft "ble_scanner_ng.py --mqtt-leeren".
        self.client.will_set(self.praefix + "/server/online", "0",
                             retain=gem.retain_fuer("server/online", "0"))

        def bei_verbindung(_c, _u, _f, rc, *_a):
            if rc == 0:
                self.verbunden = True
                self.neumeldung.set()
                log.info("MQTT verbunden mit %s:%s, Themenpräfix %s",
                         zugang["host"], zugang["port"], self.praefix)
                self.senden("server/online", "1")
                if self.abo_rueckruf:
                    try:
                        self.abo_rueckruf(self.client)
                    except Exception as fehler:       # noqa: BLE001
                        log.warning("MQTT-Abo fehlgeschlagen: %s", fehler)
                if self.nach_verbindung:
                    try:
                        self.nach_verbindung()
                    except Exception as fehler:       # noqa: BLE001
                        log.warning("MQTT-Aufraeumen nicht angestossen: %s", fehler)
            else:
                # Falsche Zugangsdaten behebt kein Warten, deshalb wird der
                # Grund benannt - fuer paho 1.x (4, 5) wie 2.x (134, 135).
                self.verbunden = False
                log.error("MQTT-Anmeldung abgelehnt (%s).", mqtt_anmeldegrund(rc))

        def bei_trennung(_c, _u, *rest):
            # paho ruft hier VERSCHIEDEN, am Geraet an 2.1.0 gemessen:
            # VERSION1 mit (rc), VERSION2 mit (flags, rc, properties). Wer
            # blind das dritte Argument als Code liest, bekommt unter
            # VERSION2 die DisconnectFlags - und meldete jeden sauberen
            # Abschied als Abriss.
            rc = rest[1] if len(rest) >= 3 else (rest[0] if rest else 0)
            self.verbunden = False
            if rc != 0:
                log.warning("MQTT-Verbindung abgerissen (Code %s) - paho verbindet "
                            "selbst wieder.", rc)

        self.client.on_connect = bei_verbindung
        self.client.on_disconnect = bei_trennung
        try:
            self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        except Exception:  # noqa: BLE001
            pass
        try:
            self.client.connect_async(zugang["host"], zugang["port"], keepalive=60)
        except AttributeError:
            try:
                self.client.connect(zugang["host"], zugang["port"], keepalive=60)
            except OSError as fehler:
                log.warning("MQTT-Broker %s:%s noch nicht erreichbar (%s) - "
                            "es wird weiter versucht.",
                            zugang["host"], zugang["port"], fehler)
        self.client.loop_start()
        log.info("MQTT-Schleife gestartet, Ziel %s:%s", zugang["host"], zugang["port"])
        return True

    def senden(self, unterthema, wert, retain=None):
        """Ein Thema veroeffentlichen.

        retain=None heisst: die Tabelle in bl_common entscheidet (Hausstandard
        vom 03.09.2026). Bis 1.3.11 stand hier retain=True als Vorgabe, und
        _senden() hat nie etwas anderes mitgegeben - damit ging ALLES
        zurueckbehalten hinaus, auch das Lebenszeichen server/ts.
        """
        if not self.client:
            return False
        if retain is None:
            retain = gem.retain_fuer(unterthema, wert)
        try:
            erg = self.client.publish(self.praefix + "/" + unterthema,
                                      str(wert), qos=0, retain=retain)
        except Exception as fehler:  # noqa: BLE001
            log.error("MQTT-Veröffentlichung fehlgeschlagen: %s", fehler)
            return False
        rc = getattr(erg, "rc", 0)
        if rc != 0:
            self.verluste += 1
            if self.verluste in (1, 10, 100) or self.verluste % 1000 == 0:
                log.warning("MQTT: %d Nachricht(en) nicht abgesetzt (letzter Code %s). "
                            "Laeuft das MQTT-Gateway?", self.verluste, rc)
            return False
        self.gesendet += 1
        self.letzter_erfolg = int(time.time())
        return True

    def senden_haus(self, thema, wert, retain):
        """Ein Haus-Thema OHNE Praefix senden (Gruppe 13, V6-V8/V12, Regeln/07 Nr. 15).
        Retain entscheidet der Aufrufer nach Nr. 15, nicht die Praefix-Tabelle."""
        if not self.client:
            return False
        try:
            erg = self.client.publish(thema, str(wert), qos=0, retain=bool(retain))
        except Exception as fehler:  # noqa: BLE001
            log.error("MQTT-Veröffentlichung fehlgeschlagen: %s", fehler)
            return False
        return getattr(erg, "rc", 0) == 0

    def loeschen(self, unterthema):
        """Ein retained Thema aus dem Broker entfernen.

        MQTT loescht ein zurueckbehaltenes Thema durch eine Nachricht mit
        LEERER Nutzlast und retain=True. Ohne das bleibt der letzte Wert
        eines entfernten Tags fuer immer stehen - und in Loxone ist
        "present=1" von einer echten Anwesenheit nicht zu unterscheiden.

        Seit 1.3.20 wird der Rueckgabewert von publish() ausgewertet (Pruefung
        29.09.2026, MQTT 1): ohne Verbindung liefert paho einen Code ungleich
        0, und die Loeschung ist verloren. Bis 1.3.19 hiess das trotzdem
        True, und das Thema fiel aus der Liste der zu loeschenden.
        """
        if not self.client:
            return False
        try:
            erg = self.client.publish(self.praefix + "/" + unterthema, "", qos=0, retain=True)
        except Exception:  # noqa: BLE001
            return False
        return getattr(erg, "rc", 0) == 0

    def stop(self):
        if not self.client:
            return
        try:
            self.senden("server/online", "0")
            self.senden("server/ok", "0")
            # Kurz warten, damit die letzte Nachricht das Haus verlaesst -
            # ohne das steht im Broker retained weiter '1'.
            time.sleep(0.3)
            self.client.loop_stop()
            self.client.disconnect()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------------------
# HTTP-Weg an den Miniserver
# ---------------------------------------------------------------------------
#
# Seit 1.3.41 (Punkt G, Entscheidung des Hausherrn 11.11.2026, Bauart Dashboard
# 0.9.44): die Verbindungsart kommt aus der Einstellung tls ("auto" = wie
# LoxBerry, "0" = unverschluesselt, "1" = verschluesselt, "2" = nur mit
# geprueftem Zertifikat) und dem Eintrag des
# Miniservers in general.json. Anlass, gemessen am 11.11.2026: die
# Miniserver-Firmware 17.3 leitet http://<IP>:80 mit 308 auf eine https-Adresse
# unter dyndns.loxonecloud.com um; der LoxBerry fuehrt den Miniserver dort mit
# Transport "https", Preferhttps "1", Porthttps "443", Port "80". Bis 1.3.40
# baute der Dienst immer http://<Ipaddress>:<Port> und las Porthttps und
# Preferhttps nirgends. Dieselbe Regel steht in bl_ms_verbindung()
# (webfrontend/htmlauth/bl_lib.php). Jeder Miniserver-Zugriff des Dienstes geht
# ueber miniserver_liste() und ms_url(), der Oberflaeche ueber bl_miniserver()
# und bl_ms_url().

TLS_ERLAUBT = ("auto", "0", "1", "2")

TLS_UNGUELTIG = ("Die Einstellung 'Verbindung zum Miniserver' (tls) hat den ungueltigen Wert %r; erlaubt sind "
                 "auto, 0, 1 und 2. An den Miniserver wird nichts gesendet.")

UMLEITUNG_TEXT = ("Der Miniserver verlangt eine verschluesselte Verbindung (Umleitung auf https). Im Reiter "
                  "Einstellungen 'Verbindung zum Miniserver' auf 'wie LoxBerry' oder 'verschluesselt (TLS)' "
                  "stellen.")


def lb_sagt_https(ms):
    """Fuehrt der LoxBerry diesen Miniserver verschluesselt? Wahr bei Preferhttps 1
    oder Transport https (gemessen am Geraet 11.11.2026: Transport "https",
    Preferhttps "1"). Der Rumpf ist wortgleich mit lb_sagt_https() im Dashboard 0.9.44."""
    pref = ms.get("Preferhttps")
    if pref is True or (not isinstance(pref, bool) and str(pref).strip() == "1"):
        return True
    return str(ms.get("Transport") or "").strip().lower() == "https"


def _port_aus(roh, ersatz):
    """Ein Port aus general.json: 1 bis 65535 in Ziffern, sonst der Ersatz."""
    t = str(roh if roh is not None else "").strip()
    if re.match(r"^\d{1,5}$", t) and 1 <= int(t) <= 65535:
        return int(t)
    return ersatz


def verbindungsart(wahl, ms):
    """(TLS ja/nein, Port) aus der Einstellung tls und dem Miniserver-Eintrag.

    "auto": TLS genau dann, wenn der LoxBerry https sagt (lb_sagt_https);
    "1" und "2" immer, "0" nie. Jeder andere Wert wird nicht gedeutet: ValueError.
    Port bei TLS Porthttps (fehlt oder ungueltig: 443), sonst Port (fehlt oder
    ungueltig: 80). Ein bestehendes "0" bleibt unverschluesselt - den
    Widerspruch melden widerspruch_tls(), der Reiter Test und das Protokoll.
    """
    # Nur genau "auto", "0", "1" und "2" - die Konfiguration ist eine INI-Datei, ihre
    # Werte sind Zeichenketten (dieselbe Regel wie bl_wert_tls() in bl_lib.php).
    if not isinstance(wahl, str) or wahl not in TLS_ERLAUBT:
        raise ValueError(TLS_UNGUELTIG % (wahl,))
    tls = lb_sagt_https(ms) if wahl == "auto" else wahl in ("1", "2")
    if tls:
        return True, _port_aus(ms.get("Porthttps"), 443)
    return False, _port_aus(ms.get("Port"), 80)


def miniserver_liste(wahl):
    """Miniserver aus general.json, je Eintrag mit der Verbindungsart.

    wahl ist der Wert der Einstellung tls, wie er in der Konfiguration steht
    (seit 1.3.41). Ist er ungueltig, steht "tls" auf None und "grund" traegt
    den Satz; http_push() sendet dann nichts.
    """
    # Ohne Wurzel keine general.json - bis 1.3.18 wurde der Pfad dann
    # relativ zum Arbeitsverzeichnis gebildet (Fall W7).
    if not gem.HOME_DIR:
        return []
    pfad = os.path.join(gem.HOME_DIR, "config", "system", "general.json")
    try:
        with open(pfad, "r", encoding="utf-8") as fh:
            daten = json.load(fh)
    except (OSError, ValueError):
        return []
    out = []
    for nr, ms in (daten.get("Miniserver") or {}).items():
        if not isinstance(ms, dict):
            continue
        adresse = ms.get("Ipaddress") or ms.get("IPAddress") or ""
        if not adresse:
            continue
        try:
            tls, port = verbindungsart(wahl, ms)
            grund = ""
        except ValueError as fehler:
            tls, port, grund = None, _port_aus(ms.get("Port"), 80), str(fehler)
        out.append({
            "nr": str(nr),
            "name": ms.get("Name") or ("Miniserver " + str(nr)),
            "adresse": adresse,
            "port": port,
            "tls": tls,
            "lb_https": lb_sagt_https(ms),
            "wahl": wahl,
            "grund": grund,
            "user": ms_zugang(ms, "Admin_raw", "Admin", "Username"),
            "pass": ms_zugang(ms, "Pass_raw", "Pass", "Password"),
        })
    return out


def ms_zugang(ms, roh, kodiert, alt):
    """Ein Zugangsfeld des Miniservers im Klartext.

    LoxBerry fuehrt Benutzer und Passwort zweimal: Admin/Pass fuer die
    Adresse kodiert (aus '!' wird '%21'), Admin_raw/Pass_raw im Klartext
    (LoxBerry::System, read_generaljson). Bis 1.3.36 nahm der Dienst das
    kodierte Feld fuer die Basic-Anmeldung - ein Passwort mit Sonderzeichen
    ergab HTTP 401. Gefunden als Bauart von Beschattungswaechter Issue #2
    (09.11.2026). Vorrang hat das Klartextfeld; fehlt es, wird das kodierte
    Feld zurueckgewandelt (unquote, nicht unquote_plus: ein '+' bleibt ein
    '+'). Der dritte Name ist die alte Schreibweise und war nie kodiert.
    """
    for name, wandeln in ((roh, False), (kodiert, True), (alt, False)):
        wert = ms.get(name)
        if isinstance(wert, (str, int, float)) and not isinstance(wert, bool) and str(wert) != "":
            return urllib.parse.unquote(str(wert)) if wandeln else str(wert)
    return ""


def ms_url(ms, pfad):
    """Die Adresse eines Miniserver-Aufrufs - an EINER Stelle (seit 1.3.41).

    Das Schema kommt aus "tls" des Eintrags von miniserver_liste(), nie aus
    einer Annahme; der Port ist schon der zur Verbindungsart passende.
    """
    return "{0}://{1}:{2}/{3}".format("https" if ms.get("tls") is True else "http",
                                      ms["adresse"], int(ms["port"]), str(pfad).lstrip("/"))


def widerspruch_tls(wahl, liste):
    """'' oder ein Satz, wenn tls "0" steht, der LoxBerry einen Miniserver aber
    mit https fuehrt (seit 1.3.41, Punkt G3: nicht umgedeutet, nur gemeldet)."""
    if wahl != "0":
        return ""
    namen = [str(m.get("name")) for m in liste if m.get("lb_https")]
    if not namen:
        return ""
    return ("Verbindungsart: eingestellt ist 'unverschluesselt' (tls=0), der LoxBerry fuehrt den Miniserver "
            "(%s) aber mit https. Ein Miniserver, der https verlangt, leitet http um, und dort kommt nichts an. "
            "Rat: im Reiter Einstellungen 'Verbindung zum Miniserver' auf 'wie LoxBerry' stellen."
            % ", ".join(namen))


def umleitung_erkannt(f):
    """Ist das die Umleitung von http:// auf https (seit 1.3.41, Punkt G4)?

    Der Rumpf ist wortgleich mit umleitung_erkannt() im Dashboard 0.9.44. Gemessen am Geraet
    11.11.2026: der Miniserver antwortet auf http://<IP>/... mit 308 und einer
    Location auf https://... (vom PC wie vom LoxBerry); websockets wirft
    danach "isn't a valid URI: scheme isn't ws or wss" (InvalidURI). Dieser
    Dienst spricht nur HTTP: urllib.error.HTTPError mit 301/302/307/308 und
    einer Location auf https.
    """
    text = str(f)
    if type(f).__name__ == "InvalidURI" or ("isn't a valid URI" in text and "https://" in text):
        return True
    antwort = getattr(f, "response", None)
    code = getattr(antwort, "status_code", None) or getattr(f, "status_code", None) or getattr(f, "code", None)
    if code in (301, 302, 307, 308):
        kopf = getattr(antwort, "headers", None) or getattr(f, "headers", None) or {}
        try:
            ort = str(kopf.get("Location") or kopf.get("location") or "")
        except AttributeError:
            ort = ""
        return ort.lower().startswith("https://")
    return False


class KeineUmleitung(urllib.request.HTTPRedirectHandler):
    """Einer Umleitung wird nicht gefolgt (seit 1.3.41).

    Bis 1.3.40 folgte urlopen() jeder Umleitung - und trug dabei den
    Authorization-Kopf mit Benutzer und Kennwort an die Adresse aus der
    Location mit. Jetzt endet die Anfrage mit HTTPError (Code und Location
    bleiben lesbar), umleitung_erkannt() sagt, was es war. Dieselbe Regel wie
    follow_location 0 in bl_ms_kontext() (bl_lib.php) und in Raumklima.
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002
        return None


def http_push(ms, name, wert, zeitgrenze=4):
    """Virtuellen Eingang am Miniserver setzen.

    Die Zugangsdaten stehen nicht in der URL, sondern im
    Authorization-Kopf - in der URL landen sie sonst in jedem Proxy- und
    Serverprotokoll.

    Die Meldung sagt, WER geantwortet hat: eine abgewiesene Verbindung
    (Dienst laeuft nicht) bedeutet etwas anderes als eine Zeitgrenze
    (nichts antwortet) oder "kein Weg dorthin".

    Seit 1.3.41: Schema und Port aus ms_url() (Einstellung tls), keiner
    Umleitung wird gefolgt. Rueckgabe (ok, fehler, umleitung) - umleitung ist
    wahr, wenn der Miniserver auf https umgeleitet hat (G4). Ein Eintrag ohne
    gueltige Verbindungsart sendet nichts (G1: abgewiesen, nicht gedeutet).
    """
    if not isinstance(ms.get("tls"), bool):
        return False, (ms.get("grund") or TLS_UNGUELTIG % (ms.get("wahl"),)), False
    url = ms_url(ms, "dev/sps/io/{0}/{1}".format(urllib.parse.quote(str(name)),
                                                 urllib.parse.quote(str(wert))))
    anfrage = urllib.request.Request(url)
    anfrage.add_header("User-Agent", "LoxBerry-BLE-Scanner-NG/" + gem.VERSION)
    anfrage.add_header("Accept", "*/*")
    if ms["user"]:
        import base64
        roh = "{0}:{1}".format(ms["user"], ms["pass"]).encode("utf-8")
        anfrage.add_header("Authorization",
                           "Basic " + base64.b64encode(roh).decode("ascii"))
    # build_opener ersetzt nur die beiden genannten Handler; die Proxy-Regel aus
    # der Umgebung bleibt wie bei urlopen() bis 1.3.40.
    handler = [KeineUmleitung()]
    try:
        if ms["tls"]:
            handler.append(urllib.request.HTTPSHandler(
                context=ms_tls.kontext(ms["adresse"], ms["port"], ms.get("wahl") == "2", log, zeitgrenze)))
        with urllib.request.build_opener(*handler).open(anfrage, timeout=zeitgrenze):
            return True, "", False
    except urllib.error.HTTPError as fehler:
        if umleitung_erkannt(fehler):
            return False, ("HTTP {0} - Weiterleitung auf eine https-Adresse; ihr wird nicht "
                           "gefolgt.".format(fehler.code)), True
        if fehler.code in (401, 403):
            return False, ("HTTP {0} - der Miniserver hat geantwortet und die "
                           "Anmeldung abgelehnt. Benutzer und Kennwort stehen in "
                           "den LoxBerry-Systemeinstellungen.".format(fehler.code)), False
        if fehler.code == 404:
            return False, ("HTTP 404 - der Miniserver kennt den virtuellen Eingang "
                           "nicht. Ist die Vorlage eingelesen?"), False
        return False, "HTTP {0}".format(fehler.code), False
    except (urllib.error.URLError, OSError) as fehler:
        grund = fehler.reason if isinstance(fehler, urllib.error.URLError) else fehler
        nr = getattr(grund, "errno", None)
        if nr == errno.ECONNREFUSED:
            return False, ("Verbindung abgewiesen - der Miniserver ist erreichbar, "
                           "nimmt auf diesem Port aber nichts an."), False
        if nr == errno.EHOSTUNREACH or nr == errno.ENETUNREACH:
            return False, "Kein Weg zum Miniserver (Netz oder Route fehlt).", False
        if isinstance(grund, OSError) and "timed out" in str(grund).lower():
            return False, "Zeitgrenze - es hat niemand geantwortet.", False
        return False, str(grund), False
    except Exception as fehler:  # noqa: BLE001
        return False, str(fehler), False


# ---------------------------------------------------------------------------
# Dienst
# ---------------------------------------------------------------------------

class Dienst:

    def __init__(self):
        self.cfg, self.tags, alt = gem.konfiguration_lesen()
        if alt:
            log.info("Konfiguration im alten Format erkannt - wird übernommen "
                     "und beim nächsten Speichern neu geschrieben")
        self.praefix = self.cfg.get("themenpraefix") or "blescanner"
        self.scanner = (self.cfg.get("scanner_name") or "").strip() or gem.rechnername()
        self.mqtt = Mqtt(self.praefix)
        self.mqtt.nach_verbindung = self.mqtt_aufraeumen_anstossen
        # Stand des Abraeumens am Broker (seit 1.3.19): altlast_erledigt wird
        # erst nach dem Nachlesen wahr; aufraeumen_offen heisst "stuendlich
        # erneut versuchen" (runde()).
        self.aufraeumen_faden = None
        self.aufraeumen_zeit = 0.0
        self.aufraeumen_offen = False
        self.aufraeumen_nochmal = False
        self.altlast_erledigt = False
        # Themen entfernter/abgehakter Tags beim Start abraeumen (seit 1.3.20).
        self.entfallen_erledigt = False
        # Sendetakt der Zeitstempel (seit 1.3.20): Thema -> monotone Zeit der
        # letzten Sendung, und ob der laufende Durchlauf eine Neumeldung nach
        # einer Neuverbindung ist.
        self.gesendet_um = {}
        self.neumeldung_laeuft = False
        # BlueZ wurde neu gestartet (NameOwnerChanged, seit 1.3.20) - die
        # Stellvertreter zeigen auf den alten Besitzer und muessen neu her.
        self.bluez_neu = threading.Event()
        self.letzte_neuverbindung = 0.0
        self.bluez = None
        self.laeuft = True
        self.startzeit = time.time()
        self.startzeit_mono = time.monotonic()

        # MAC -> Sichtung. "mono" ist die monotone Uhr (fuer Altersrechnung),
        # "zeit" die Wanduhr (fuer den veroeffentlichten Zeitstempel).
        self.gesehen = {}
        self.sperre = threading.RLock()   # gesehen wird auch aus dem D-Bus-Faden gefuellt
        self.tagzustand = {}              # Kennung -> {anwesend, stufe, seit_mono, ...}
        self.letzter_stand = {}           # Thema -> Wert
        self.veroeffentlicht = set()      # alle je gesendeten Themen (zum Loeschen)
        self.config_mtime = self._mtime()
        self.ms = miniserver_liste(self.cfg.get("tls", "auto"))

        # HTTP: Sollwert je (Miniserver, Eingangsname). Es gibt keine
        # Warteschlange mehr - ein Auftrag kann deshalb nicht mehr verloren
        # gehen. Bis 1.2.10 wurde er waehrend der 60-Sekunden-Sperre mit
        # "continue" aus der Schlange geworfen und NIE wiederholt.
        self.push_soll = {}
        self.push_ist = {}
        self.push_sperre = {}
        self.push_fehler = 0
        self.push_faden = None
        # Seit 1.3.41 (Punkt G): je einmal je Lauf ins Protokoll - die Umleitung auf https (G4), der
        # Widerspruch tls=0 gegen einen LoxBerry mit https (G3) und ein ungueltiger Wert von tls (G1).
        # umleitung_zuletzt sagt dem Reiter Test, ob der letzte Versuch umgeleitet wurde.
        self.umleitung_gemeldet = False
        self.umleitung_zuletzt = False
        self.widerspruch_gemeldet = False
        self.tls_ungueltig_gemeldet = False

        self.letzte_sichtung_mono = None
        self.letzte_sichtung_zeit = 0
        self.adapter_ok = True
        # 1.3.33 (BL-1, BL-2): seit wann der Dienst zuhoert (Start, Rueckkehr des Adapters). Vor Ablauf der Tag-Frist
        # ab diesem Zeitpunkt sagt "nicht gehoert" nichts ueber den Tag. stille: (Ende, Dauer) der laengsten juengsten
        # Luecke, in der nichts zu hoeren war - sie gilt fuer Tags, deren Frist kuerzer ist als die Luecke.
        self.hoeren_seit_mono = time.monotonic()
        self.stille = (0.0, 0.0)
        self.haus_karenz = False
        self.wachhund_stufe = 0
        self.bluez_fehler = ""            # Grund der letzten gescheiterten Neuverbindung
        self.letzte_wiederbelebung = 0.0
        self.suchfilter = 0
        self.batterie_zuletzt = ""        # Datum des letzten Batterielaufs
        self.batterie_unmoeglich = set()  # Kennungen, die keine Verbindung annehmen
        self.batterie_erledigt = set()    # Kennungen, die HEUTE schon dran waren (1.3.20)
        self.batterie_erledigt_am = ""
        self.raumdaten = {}               # Kennung -> {Scanner -> (zeit, rssi)}
        self.testmodus = {}               # Kennung -> Ablaufzeitpunkt
        self.testwerte = []
        self.kalibrierung = None          # {"kennung":..., "bis":..., "werte":[]}
        self.ereignisse_gesamt = 0
        # Die zuletzt geschriebene Uebersicht. Sie wird bei einer Stoerung
        # WIEDERVERWENDET statt neu gebildet: eine Stoerung darf die zuletzt
        # gemessenen Werte nicht ueberschreiben - sonst meldete ein
        # unerreichbares BlueZ "alle abwesend", und das ist eine Aussage, die
        # niemand gemessen hat.
        self.letzte_uebersicht = []
        self.letzte_personen = {}
        self.stoerung = ""
        # Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026,
        # ab Werk aus): was der WiFi-Scanner zuletzt sagte. ts_empfang ist die
        # monotone Zeit, zu der ein NICHT zurueckbehaltenes status/ts ankam.
        self.wlan_sperre = threading.Lock()
        self.wlan = {"ts_empfang": 0.0, "ts": 0, "ok": "", "intervall": 0, "personen": {}}
        self.wlan_lage = {"an": 0}
        # ESPresense-Empfaenger (1.3.36, ab Werk aus): Zaehler fuer den Reiter Test. empfaenger: Raum ->
        # Zeitpunkt der letzten Meldung; unbekannt: gehoerte Kennung ohne Zuordnung -> Zeitpunkt (hoechstens 20).
        self.es = {"meldungen": 0, "verworfen": 0, "letzte": 0.0, "empfaenger": {}, "unbekannt": {}}
        # Personen und Raeume (1.3.36, ab Werk aus): Raum je Person mit dem Zeitpunkt des Wechsels, und die
        # Raeume, fuer die summary/raum/<R>/... schon hinausging (hoechstens 40; ein leerer Raum meldet 0).
        self.person_raum = {}
        self.raeume_bekannt = set()
        # 1.3.38 (K11): die eigenen zurueckbehaltenen Zeitpunkte (present_since, raum_seit) und die Zustaende dazu,
        # beim Start einmal vom Broker gelesen (zeiten_nachlesen). broker_seit: Zeitthema -> Zeitpunkt (nur
        # plausible), broker_zustand: Zustandsthema -> Wert; beide gelten bis broker_seit_bis (monotone Uhr).
        self.broker_seit = {}
        self.broker_zustand = {}
        self.broker_seit_bis = 0.0
        # -- Gruppe 13 (1.3.28)
        # Lebenszeichen status/zaehler (0-999, hoechstens alle 30 s, E8)
        self.zaehler = 0
        self.zaehler_scanner = 0
        # B9: Roh-Abbild je D-Bus-Pfad, GetAll nur beim ersten Signal eines Pfades
        self.roh_abbild = {}
        self.getall_zaehler = 0
        # F4: "Batterie sofort" ueberspringt die Sollzeit EINMAL
        self.batterie_sofort = False
        # V1: IRK je Name (nur mit irk_aufloesen=1 und nur fuer konfigurierte irk-Tags)
        self.irk = {}
        self.irk_fehlt_gemeldet = set()
        self.irk_laden()
        # Gruppe 33 (1.3.29): Bind-Keys je MAC (bindkey.json), Wiederholmerker je MAC, erkannte Messformate je Tag,
        # Bezugszeit der Frist (Dienststart)
        self.bindkeys = {}
        self.mibeacon_merker = {}
        self.bindkey_laden()
        self.formate = self._formate_lesen()
        self.messwert_start = time.monotonic()
        # V2: Taster-Ereignisse je Tag, entprellt ueber die Paket-Id
        # V6-V8/V12: Haus-Themen - zuletzt gesendet, Sollstand, eigene (Merkliste)
        self.haus_stand = {}
        self.haus_soll = {}
        self.haus_eigen = self._haus_merker_lesen()
        self.haus_zaehler = 0
        self.haus_anstoss = 0.0
        self.haus_abgewiesen = []     # 1.3.48: zuletzt gemeldete reservierte Namen (Protokoll einmal je Aenderung)
        # 1.3.45: haus/klima - Ruecklesen am Broker (Konfliktpruefung), Faden, voller Satz, Lebenszeichen, Lage
        self.klima_lesen = {"um": None, "versuch": None, "rc": None, "grund": "", "werte": {}, "basen": set()}
        self.klima_faden = None
        self.klima_voll_um = None
        self.klima_zaehler = 0
        self.klima_zaehler_um = None
        self.klima_raeumen_um = None
        self.klima_halten = set()
        self.klima_pruefe = []
        self.klima_konflikte = []
        self.klima_lage_zuordnung = ([], [], [])
        # V11: Kalibrierungsergebnis einmal senden (E5)
        self.kalibrierung_gesendet = None

    # -- Aufraeumen am Broker (seit 1.3.19) ---------------------------------

    def _mqtt_neu(self):
        """Eine neue MQTT-Huelle fuer das aktuelle Praefix - samt Letztem
        Willen auf dessen server/online (Mqtt.start)."""
        m = Mqtt(self.praefix)
        m.nach_verbindung = self.mqtt_aufraeumen_anstossen
        if self._zahl("raum", 0) == 1 or self.cfg.get("wlan_kopplung", "0") == "1":
            m.abo_rueckruf = self.abonnieren
        return m

    def mqtt_aufraeumen_anstossen(self):
        """Aus bei_verbindung() im paho-Netzfaden: das Abraeumen laeuft in
        einem eigenen Faden, damit die Anmeldung nicht auf zwei Rueckfragen
        beim Broker wartet."""
        with self.sperre:
            if self.aufraeumen_faden is not None and self.aufraeumen_faden.is_alive():
                # Seit 1.3.20 geht ein Anstoss waehrend eines laufenden
                # Abraeumens nicht verloren: der Faden laeuft danach noch
                # einmal. Das Abraeumen der entfernten Tags (MQTT 1) macht den
                # ersten Lauf laenger, und ein Praefixwechsel kurz nach dem
                # Start blieb sonst liegen (Pruefstand 1.3.19, Fall X2b).
                self.aufraeumen_nochmal = True
                return
            self.aufraeumen_zeit = time.time()
            self.aufraeumen_faden = threading.Thread(
                target=self._aufraeumen_schleife, name="mqtt-aufraeumen", daemon=True)
            self.aufraeumen_faden.start()

    def _aufraeumen_schleife(self):
        while True:
            self.mqtt_aufraeumen()
            with self.sperre:
                if not self.aufraeumen_nochmal:
                    return
                self.aufraeumen_nochmal = False
                self.aufraeumen_zeit = time.time()

    def _altlast_kennung(self, praefix, scanner):
        """Inhalt des Merkers. Traegt Kennung, Praefix, Scanner und die
        Stammliste - ein Merker einer anderen Fassung, eines anderen Praefixes
        oder mit anderer Liste zaehlt nicht, dann wird neu nachgesehen."""
        staemme = sorted(s for s, r in gem.RETAIN.items() if not r)
        return "ble-scanner-ng-altlast-1|{0}|{1}|{2}".format(
            praefix, scanner, ",".join(staemme))

    @staticmethod
    def _merker_schreiben(pfad, inhalt):
        try:
            os.makedirs(os.path.dirname(pfad), exist_ok=True)
            temp = pfad + ".neu"
            with open(temp, "w", encoding="utf-8") as fh:
                fh.write(inhalt + "\n")
            os.replace(temp, pfad)
            return True
        except OSError as fehler:
            log.warning("Merker %s nicht schreibbar: %s", pfad, fehler)
            return False

    @staticmethod
    def _merker_lesen(pfad):
        try:
            with open(pfad, "r", encoding="utf-8") as fh:
                return fh.read().strip()
        except OSError:
            return ""

    def mqtt_aufraeumen(self):
        """Zurueckbehaltenes, das nicht (mehr) stehen darf, einmal abraeumen -
        mit Nachlesen beim Broker, Merker erst danach.

        1. Altes Praefix. Bis 1.3.18 blieben nach einem Praefixwechsel alle
           retained Themen des alten Praefixes fuer immer stehen, samt
           server/online=0 aus dem Letzten Willen (Pruefung-BLE-Scanner-1.3.19,
           Faelle X1 und X2). Das zuletzt benutzte Praefix steht in
           gem.PRAEFIX_DATEI; es wird erst nach bestaetigtem Abraeumen
           ueberschrieben.
        2. Altwerte unter dem aktuellen Praefix: alles, was nach RETAIN
           fluechtig ist, aber aus einer Vorfassung noch behalten im Broker
           steht - server/ok und server/adapter_ok bis 1.3.18, jedes Thema
           bis 1.3.11 (Faelle R5 bis R10). Unmittelbar nach der Loeschung
           geht der gueltige Wert fluechtig hinterher.
        Scheitert eine Rueckfrage (kein Broker, CONNACK != 0, SUBACK 0x80),
        bleibt der Merker aus, und runde() versucht es stuendlich erneut.
        """
        praefix = self.praefix
        scanner = self.scanner
        offen = False

        alt = self._merker_lesen(gem.PRAEFIX_DATEI)
        if alt and alt != praefix:
            erg = broker_leeren(alt, lambda rest: gem.stamm_der_linie(rest, scanner) != "")
            if erg["rc"] == 0:
                log.info("MQTT: altes Themenpraefix %s abgeraeumt (%d Thema/Themen, "
                         "nachgelesen).", alt, len(erg["geleert"]))
                self._merker_schreiben(gem.PRAEFIX_DATEI, praefix)
            else:
                offen = True
                log.warning("MQTT: altes Themenpraefix %s nicht abgeraeumt (%s) - "
                            "neuer Versuch in einer Stunde.", alt,
                            erg["grund"] or "%d stehen noch im Broker" % len(erg["rest"]))
        elif alt != praefix:
            self._merker_schreiben(gem.PRAEFIX_DATEI, praefix)

        kennung = self._altlast_kennung(praefix, scanner)
        if self._merker_lesen(gem.ALTLAST_MERKER) == kennung:
            self.altlast_erledigt = True

        # 3. Zweige, die nicht (mehr) gesendet werden - NEU IN 1.3.20.
        #    Bis 1.3.19 raeumte nur konfiguration_neu_einlesen() die Themen
        #    entfernter oder abgehakter Tags ab, also nur bei einer Aenderung
        #    der Datei zur Laufzeit. Die Oberflaeche startet den Dienst beim
        #    Speichern aber neu - der neue Prozess kannte die alten Zweige nicht,
        #    und ein entfernter Tag stand fuer immer mit present=1 im Broker
        #    (Pruefung 29.09.2026, MQTT 1, Fall E: 5 Themen). Jetzt wird beim
        #    Start jedes Thema unter <praefix>/ abgeraeumt, das zu dieser Linie
        #    gehoert (gem.stamm_der_linie), dessen Zweig aber weder ein aktiver
        #    Tag noch server, summary, person/<aktive Person> oder
        #    scanner/<dieser Scanner>/<aktiver Tag> ist. Die Themen eines
        #    anderen Scanners und fremde Themen bleiben stehen.
        #    Beides - Altwerte (2.) und entfallene Zweige (3.) - geht in EINEN
        #    Durchgang mit Nachlesen (Bauart broker_leeren()); die
        #    Wiederholung nach der Loeschung betrifft nur Themen mit
        #    gueltigem Wert, und entfallene Zweige haben keinen.
        with self.sperre:
            zweige = {self._zweig(t) for t in self.tags if t.get("aktiv") == "1"}
            personen = set()
            for t in self.tags:
                pn = (t.get("opt") or {}).get("person", "").strip()
                if t.get("aktiv") == "1" and pn:
                    personen.add(gem.thema_saeubern(pn))
            # Personen der WLAN-Kopplung (Verbesserungsbau 30.09.2026): ihre
            # Themen anwesend_gesamt/quelle bleiben nur, solange die Kopplung
            # an ist und die Zuordnung sie fuehrt. Seit Gruppe 13 (V10) kommen
            # beide fuer JEDE Person - die Personen der aktiven Tags zaehlen mit.
            gekoppelt = set(personen)
            if self.cfg.get("wlan_kopplung", "0") == "1":
                gekoppelt |= {pn for _wn, pn in
                              gem.wlan_zuordnung_lesen(self.cfg.get("wlan_zuordnung", ""))}
            # 1.3.36: Personen- und Raumthemen nur, solange raum_personen und die Raumzuordnung an sind.
            raum_personen = self._zahl("raum", 0) == 1 and self.cfg.get("raum_personen", "0") == "1"
        altlast = not self.altlast_erledigt
        entfall = not self.entfallen_erledigt

        def fluechtig(rest):
            stamm = gem.stamm_der_linie(rest, scanner)
            return stamm != "" and not gem.RETAIN.get(stamm, False)

        def entfallen(rest):
            if gem.stamm_der_linie(rest, scanner) == "":
                return False
            teile = rest.split("/")
            if teile[0] == "summary" and len(teile) > 1 and teile[1] == "raum":
                return not raum_personen
            if teile[0] in ("server", "summary"):
                return False
            if teile[0] == "person":
                if teile[-1] in ("raum", "raum_seit") and not raum_personen:
                    return True
                if teile[-1] in ("anwesend_gesamt", "quelle"):
                    return not (len(teile) == 3 and teile[1] in gekoppelt)
                return not (len(teile) > 1 and teile[1] in personen)
            if teile[0] == "scanner":
                return not (len(teile) > 2 and teile[2] in zweige)
            return teile[0] not in zweige

        def auswahl(rest):
            return (altlast and fluechtig(rest)) or (entfall and entfallen(rest))

        def nachsenden(themen):
            for thema in themen:
                rest = thema[len(praefix) + 1:]
                wert = self.letzter_stand.get(rest)
                if wert not in (None, ""):
                    self.mqtt.senden(rest, wert)

        if altlast or entfall:
            erg = broker_leeren(praefix, auswahl, nach_loeschen=nachsenden)
            if erg["rc"] == 2:
                offen = True
                log.warning("MQTT: Altwerte und Themen entfernter Tags im Broker nicht "
                            "geprueft (%s) - neuer Versuch in einer Stunde.", erg["grund"])
            elif erg["rest"]:
                offen = True
                log.warning("MQTT: %d Thema/Themen stehen nach dem Loeschen noch im "
                            "Broker (%s) - neuer Versuch in einer Stunde.",
                            len(erg["rest"]), ", ".join(erg["rest"]))
            else:
                if altlast and self._merker_schreiben(gem.ALTLAST_MERKER, kennung):
                    self.altlast_erledigt = True
                if entfall:
                    self.entfallen_erledigt = True
                if erg["geleert"]:
                    log.info("MQTT: %d zurueckbehaltene Altwert(e) bzw. Thema/Themen "
                             "entfernter oder abgehakter Tags geloescht und nachgelesen: %s",
                             len(erg["geleert"]), ", ".join(erg["geleert"]))
        # 4. Eigene Haus-Themen (Gruppe 13, Nr. 15), die nicht mehr gesollt sind: Einstellung aus, Person
        #    oder haus=1 entfernt. Nur aus der Merkliste - fremde haus/... bleiben unberuehrt.
        if not self._haus_abraeumen():
            offen = True
        self.aufraeumen_offen = offen

    # -- Haus-Themen nach Regeln/07 Nr. 15 (Gruppe 13, V6-V8/V12) ----------
    #
    # Anbieterseite fuer Abnehmer, die NUR haus/... lesen duerfen (Abfahrts-Assistent,
    # Chromecast4lox, Midea2Lox, WOLF ISM NG, MGiSmart - deren Seite folgt in einer
    # eigenen Gruppe). Retained nach Nr. 15, ohne Aussage "-"; das Lebenszeichen
    # haus/anwesenheit/zaehler nie retained (ein retained "1" ueberlebte einen Absturz).

    def _haus_merker_lesen(self):
        return {z for z in self._merker_lesen(gem.HAUS_MERKER).splitlines()
                if z.startswith("haus/")}

    def _haus_merker_schreiben(self):
        self._merker_schreiben(gem.HAUS_MERKER, "\n".join(sorted(self.haus_eigen)))

    def haus_sollstand(self, personen):
        """Die retained Haus-Themen, die JETZT gelten sollen: {thema: wert}."""
        soll = {}
        namen = set(personen)
        if self.cfg.get("wlan_kopplung", "0") == "1":
            # Personen nur aus der WLAN-Zuordnung haben ebenfalls anwesend_gesamt (wlan_zusammenfuehren).
            namen |= {pn for _wn, pn in gem.wlan_zuordnung_lesen(self.cfg.get("wlan_zuordnung", ""))}
        abgewiesen = []
        if self.cfg.get("haus_anwesenheit", "0") == "1" and namen:
            namen = sorted(namen)
            werte = []
            for name, hname in zip(namen, gem.haus_namen(namen, gem.HAUS_RESERVIERT_ANWESENHEIT)):
                if not hname:
                    # 1.3.48: ein brauchbarer, aber reservierter Name - abgewiesen, gemeldet, nicht gesendet
                    if gem.haus_name(name):
                        abgewiesen.append("Person '%s' -> haus/anwesenheit/%s" % (name, gem.haus_name(name)))
                    continue
                gesamt = self.letzter_stand.get("person/{0}/anwesend_gesamt".format(name))
                try:
                    w = int(gesamt)
                except (TypeError, ValueError):
                    w = -1
                werte.append(w)
                soll["haus/anwesenheit/" + hname] = w if w in (0, 1) else "-"
            soll["haus/anwesenheit/jemand"] = gem.haus_jemand(werte)
        haus_tags = [t for t in self.tags
                     if t.get("aktiv") == "1" and str((t.get("opt") or {}).get("haus", "")) == "1"]
        for tag, hname in zip(haus_tags, gem.haus_namen([self._zweig(t) for t in haus_tags], gem.HAUS_RESERVIERT_TAG)):
            if not hname:
                if gem.haus_name(self._zweig(tag)):
                    abgewiesen.append("Tag '%s' -> haus/tag/%s/da" % (self._zweig(tag), gem.haus_name(self._zweig(tag))))
                continue
            w = self.letzter_stand.get("{0}/present".format(self._zweig(tag)))
            soll["haus/tag/" + hname + "/da"] = int(w) if w in ("0", "1") else "-"
        # Einmal je geaenderter Menge ins Protokoll, nicht in jedem Lauf (der Reiter Test zeigt es dauerhaft).
        if abgewiesen != self.haus_abgewiesen:
            self.haus_abgewiesen = abgewiesen
            if abgewiesen:
                log.warning("Haus-Themen: reservierter Name abgewiesen, wird nicht gesendet (Regeln/07 Nr. 15; "
                            "reserviert unter haus/anwesenheit %s, unter haus/tag %s): %s - Person bzw. Alias "
                            "umbenennen.", ", ".join(gem.HAUS_RESERVIERT_ANWESENHEIT),
                            ", ".join(gem.HAUS_RESERVIERT_TAG), "; ".join(abgewiesen))
        return soll

    def haus_senden(self, personen, erzwingen=False):
        """Am Ende von auswerten(): retained Haus-Themen bei Aenderung, Lebenszeichen alle 30 s."""
        soll = self.haus_sollstand(personen)
        # 1.3.45: die Klima-Themen gehoeren zum Sollstand (sonst raeumte _haus_abraeumen() sie gleich wieder ab),
        # gehen aber nach eigener Regel hinaus (klima_senden).
        klima = self.klima_sollstand()
        self.haus_soll = dict(soll)
        self.haus_soll.update(klima)
        # Erst nach dem ersten Sollstand darf mqtt_aufraeumen() abraeumen - sonst loeschte der
        # Aufraeumfaden nach der Anmeldung alle eigenen Themen, bevor auswerten() lief.
        self.haus_bereit = True
        if self.cfg.get("mqtt", "1") != "1":
            self.klima_nachraeumen()
        if self.cfg.get("mqtt", "1") != "1" or not self.mqtt.client:
            return
        neu_eigen = False
        for thema, wert in sorted(soll.items()):
            w = str(wert)
            if not erzwingen and self.haus_stand.get(thema) == w:
                continue
            # 1.3.33 (BL-2): "-" nur, weil die Karenz noch laeuft, ist keine Aussage ueber das Haus.
            if self.haus_karenz and w == "-" and thema not in self.haus_stand:
                continue
            if self.mqtt.senden_haus(thema, w, retain=True):
                self.haus_stand[thema] = w
                if thema not in self.haus_eigen:
                    self.haus_eigen.add(thema)
                    neu_eigen = True
        if neu_eigen:
            self._haus_merker_schreiben()
        if soll:
            zuletzt = self.gesendet_um.get("\0haus/zaehler")
            if zuletzt is None or time.monotonic() - zuletzt >= 30 or self.neumeldung_laeuft:
                if self.mqtt.senden_haus("haus/anwesenheit/zaehler",
                                         (self.haus_zaehler + 1) % 1000, retain=False):
                    self.haus_zaehler = (self.haus_zaehler + 1) % 1000
                    self.gesendet_um["\0haus/zaehler"] = time.monotonic()
        self.klima_senden(klima)
        # Eigene Themen, die nicht mehr gelten: mit Nachlesen abraeumen (mqtt_aufraeumen, Schritt 4),
        # hoechstens einmal je Minute anstossen.
        if self.haus_eigen - set(soll) and self.mqtt.verbunden \
                and time.time() - self.haus_anstoss >= 60:
            self.haus_anstoss = time.time()
            self.mqtt_aufraeumen_anstossen()

    # -- 1.3.45: haus/klima/<name>/... fuer erkannte Thermometer (Regeln/07 Nr. 15) --------------------------
    #
    # Ab Werk aus (haus_klima=0). Je Tag waehlt der Anwender mit der Zusatzangabe klima=<name>; gemeldet wird nur ein
    # aktiver Tag, dessen erkanntes Format Temperatur oder Feuchte kennt (dieselbe Regel wie _messwerte()). Die Werte
    # kommen aus den gueltigen Messungen (zustand["mess"]), nicht aus dem letzten Paket. Bauart der Ecowitt-Weiche
    # 0.9.38 (ew_haus_werte/_auswahl/_fremd): Felder bei Aenderung und alle 30 min voll, zeit nur zusammen mit einem
    # Feld desselben Namens, anbieter bei Aenderung und mit dem vollen Satz. Einen Namen, den diese Installation noch
    # nie gesendet hat, sendet sie erst, wenn ein Ruecklesen am Broker (broker_leeren(..., nur_lesen=True), eigener
    # Faden) zeigt, dass kein anderer Anbieter ihn haelt. Abgeraeumt wird ueber die Merkliste wie haus/anwesenheit
    # (_haus_abraeumen, mit Nachlesen); bei MQTT aus in klima_nachraeumen().

    def klima_zuordnung(self):
        """Rueckgabe (liste, beanstandet, wartend): liste = [(tag, name, groessen)] in der Reihenfolge der
        Konfiguration; beanstandet = [{tag, name, grund}] mit grund name (taugt nicht), doppelt (schon vergeben),
        format (kein Thermometer) - geschlossen: dieser Tag sendet nicht; wartend = [{tag, name}] ohne erkanntes
        Format (noch kein Paket seit dem Einrichten)."""
        liste, schlecht, wartend, belegt = [], [], [], set()
        if self.cfg.get("haus_klima", "0") != "1":
            return liste, schlecht, wartend
        for tag in self.tags:
            name = str((tag.get("opt") or {}).get("klima", "") or "")
            if tag.get("aktiv") != "1" or name == "":
                continue
            wer = tag.get("name") or tag.get("kennung", "")
            if not gem.klima_name_taugt(name):
                schlecht.append({"tag": wer, "name": name, "grund": "name"})
                continue
            if name in belegt:
                schlecht.append({"tag": wer, "name": name, "grund": "doppelt"})
                continue
            art = self.formate.get(tag["kennung"], "")
            groessen = bl_beacon.FORMAT_GROESSEN.get(art, ())
            if art == "":
                wartend.append({"tag": wer, "name": name})
                continue
            if "temperatur" not in groessen and "feuchte" not in groessen:
                schlecht.append({"tag": wer, "name": name, "grund": "format"})
                continue
            belegt.add(name)
            liste.append((tag, name, groessen))
        return liste, schlecht, wartend

    def klima_sollstand(self):
        """{thema: wert} der Klima-Themen, die JETZT gelten (Text, gerundet). Ein Feld, dessen letzte brauchbare
        Messung aelter als eine Stunde ist, geht ohne Aussage hinaus (-999 bzw. -1); zeit bleibt der echte Zeitpunkt.
        self.klima_halten: Namen ohne jede Messung seit dem Dienststart, solange die Stunde danach laeuft - sie gehen
        noch nicht hinaus (ein zurueckbehaltener Wert traegt seine eigene zeit, ein Abnehmer verwirft ihn nach einer
        Stunde selbst), bleiben aber im Sollstand, damit _haus_abraeumen() sie nicht loescht."""
        liste, schlecht, wartend = self.klima_zuordnung()
        jetzt_m, jetzt_w = time.monotonic(), time.time()
        soll, halten, namen = {}, set(), []
        for tag, name, groessen in liste:
            basis = gem.KLIMA_STAMM + "/" + name + "/"
            mess = (self.tagzustand.get(tag["kennung"]) or {}).get("mess") or {}
            letzte, felder = None, []
            for feld, stellen, ohne, unten, oben in gem.KLIMA_FELDER:
                if feld not in groessen:
                    continue
                wert = ohne
                w = mess.get(feld)
                x = gem.klima_plausibel(w[0] if w else None, unten, oben)
                if x is not None:
                    letzte = w[1] if letzte is None else max(letzte, w[1])
                    if jetzt_m - w[1] <= gem.KLIMA_STUMM:
                        wert = gem.klima_zahl(x, stellen)
                        felder.append(feld)
                soll[basis + feld] = wert
            if letzte is None and jetzt_m - self.messwert_start < gem.KLIMA_STUMM:
                halten.add(basis)
            zeit = int(round(jetzt_w - (jetzt_m - letzte))) if letzte is not None else -1
            soll[basis + "zeit"] = str(zeit)
            soll[basis + "anbieter"] = gem.KLIMA_ANBIETER
            namen.append({"name": name, "tag": tag.get("name") or tag.get("kennung", ""), "felder": felder,
                          "zeit": zeit})
        self.klima_halten = halten
        self.klima_lage_zuordnung = (schlecht, wartend, namen)
        return soll

    def klima_senden(self, soll):
        """Aus haus_senden(): Klima-Themen bei Aenderung und alle 30 min voll, das Lebenszeichen je Minute."""
        jetzt = time.monotonic()
        if not soll or not self.mqtt.verbunden:
            self.klima_pruefe = []
            return
        basen = sorted({t[:t.rindex("/") + 1] for t in soll})
        with self.sperre:
            les = dict(self.klima_lesen)
        gueltig = les["rc"] == 0 and les["um"] is not None and jetzt - les["um"] <= gem.KLIMA_LESEN_GILT
        neu = {b for b in basen if b not in self.klima_halten
               and not any(t.startswith(b) for t in self.haus_eigen)}
        fehlt = {b for b in neu if not (gueltig and b in les["basen"])}
        if (fehlt or not gueltig) and (les["versuch"] is None or jetzt - les["versuch"] >= gem.KLIMA_LESEN_ABSTAND
                                       or (fehlt and les["rc"] == 0)):
            self._klima_lesen_anstossen(basen)
        voll = self.neumeldung_laeuft or self.klima_voll_um is None or jetzt - self.klima_voll_um >= gem.KLIMA_VOLL
        sel, mit = {}, set()
        for t, w in soll.items():
            b, feld = t[:t.rindex("/") + 1], t[t.rindex("/") + 1:]
            if b in self.klima_halten or feld in ("zeit", "anbieter"):
                continue
            if voll or self.haus_stand.get(t) != w:
                sel[t] = w
                mit.add(b)
        for t, w in soll.items():
            b, feld = t[:t.rindex("/") + 1], t[t.rindex("/") + 1:]
            if b in self.klima_halten:
                continue
            if feld == "zeit" and b in mit:
                sel[t] = w
            elif feld == "anbieter" and (voll or self.haus_stand.get(t) != w):
                sel[t] = w
        if fehlt:
            sel = {t: w for t, w in sel.items() if t[:t.rindex("/") + 1] not in fehlt}
        sel, konflikte = self._klima_fremd(sel, les["werte"] if gueltig else {})
        felder_da = {t[:t.rindex("/") + 1] for t in sel if t[t.rindex("/") + 1:] not in ("zeit", "anbieter")}
        sel = {t: w for t, w in sel.items() if not (t.endswith("/zeit") and t[:t.rindex("/") + 1] not in felder_da)}
        if gueltig:
            # Zur Anzeige: ein fremder Name unter einem eigenen Thema (ein anderes Plugin schreibt dazwischen).
            for b in basen:
                anb = les["werte"].get(b + "anbieter", "")
                if anb not in ("", gem.KLIMA_ANBIETER) and (b + "anbieter") in self.haus_eigen:
                    konflikte.append({"thema": b + "anbieter", "wert": anb[:40]})
        neu_eigen, alle = False, True
        for t, w in sorted(sel.items()):
            if self.mqtt.senden_haus(t, w, retain=True):
                self.haus_stand[t] = w
                if t not in self.haus_eigen:
                    self.haus_eigen.add(t)
                    neu_eigen = True
            else:
                alle = False
        if neu_eigen:
            self._haus_merker_schreiben()
        if voll and alle:
            self.klima_voll_um = jetzt
        if self.klima_zaehler_um is None or jetzt - self.klima_zaehler_um >= gem.KLIMA_ZAEHLER_ABSTAND \
                or self.neumeldung_laeuft:
            n = (self.klima_zaehler + 1) % 1000
            if self.mqtt.senden_haus(gem.KLIMA_STAMM + "/zaehler/" + gem.KLIMA_ANBIETER, n, retain=False):
                self.klima_zaehler = n
                self.klima_zaehler_um = jetzt
        if konflikte != self.klima_konflikte and konflikte:
            log.warning("haus/klima: nicht gesendet, ein anderer Anbieter haelt den Wert: %s",
                        ", ".join("%s = %s" % (z["thema"], z["wert"] or "-") for z in konflikte))
        self.klima_konflikte = konflikte
        self.klima_pruefe = sorted(fehlt)

    def _klima_fremd(self, sel, gelesen):
        """Wie ew_haus_fremd() der Ecowitt-Weiche: traegt <name>/anbieter einen fremden Namen und ist das Thema nicht
        gemerkt, geht von diesem Namen nichts hinaus; traegt es den eigenen, gelten seine Themen als eigene; sonst
        bleibt jedes nicht gemerkte Thema mit einem zurueckbehaltenen Wert stehen. Rueckgabe (sel, konflikte)."""
        konflikte = []
        basen = sorted({t[:t.rindex("/") + 1] for t in sel if t not in self.haus_eigen})
        for b in basen:
            anb = b + "anbieter"
            fremd = gelesen.get(anb, "") if anb not in self.haus_eigen else ""
            if fremd and fremd != gem.KLIMA_ANBIETER:
                sel = {t: w for t, w in sel.items() if not t.startswith(b)}
                konflikte.append({"thema": anb, "wert": fremd[:40]})
                continue
            if fremd == gem.KLIMA_ANBIETER:
                continue
            for t in sorted(t for t in sel if t.startswith(b) and t not in self.haus_eigen and gelesen.get(t, "")):
                del sel[t]
                konflikte.append({"thema": t, "wert": ""})
        return sel, konflikte

    def _klima_lesen_anstossen(self, basen):
        with self.sperre:
            if self.klima_faden is not None and self.klima_faden.is_alive():
                return
            self.klima_lesen["versuch"] = time.monotonic()
            self.klima_faden = threading.Thread(target=self._klima_lesen_lauf, args=(list(basen),),
                                                name="haus-klima-lesen", daemon=True)
            self.klima_faden.start()

    def _klima_lesen_lauf(self, basen):
        erg = broker_leeren(gem.KLIMA_STAMM, lambda _rest: True, warten=1.0, nur_lesen=True)
        with self.sperre:
            self.klima_lesen.update({"um": time.monotonic(), "rc": erg["rc"], "grund": erg["grund"],
                                     "werte": dict(erg["werte"]) if erg["rc"] == 0 else {},
                                     "basen": set(basen) if erg["rc"] == 0 else set()})
        if erg["rc"] != 0:
            log.warning("haus/klima: Ruecklesen am Broker nicht moeglich (%s) - neue Namen warten, neuer Versuch "
                        "in einer Minute.", erg["grund"])

    def klima_nachraeumen(self):
        """MQTT aus (haus_senden endet frueh): die eigenen haus/klima/... trotzdem abraeumen, mit Nachlesen, in einem
        eigenen Faden, hoechstens alle 10 Minuten (Bauart ew_haus_nachraeumen() der Ecowitt-Weiche)."""
        eigen = {t for t in self.haus_eigen if t.startswith(gem.KLIMA_STAMM + "/")}
        jetzt = time.monotonic()
        if not eigen or (self.klima_raeumen_um is not None and jetzt - self.klima_raeumen_um < 600):
            return
        with self.sperre:
            if self.klima_faden is not None and self.klima_faden.is_alive():
                return
            self.klima_raeumen_um = jetzt
            self.klima_faden = threading.Thread(target=self._klima_raeumen_lauf, args=(eigen,),
                                                name="haus-klima-raeumen", daemon=True)
            self.klima_faden.start()

    def _klima_raeumen_lauf(self, eigen):
        erg = broker_leeren("haus", lambda rest: ("haus/" + rest) in eigen)
        if erg["rc"] == 2 or erg["rest"]:
            log.warning("haus/klima: MQTT ist aus, eigene Themen nicht abgeraeumt (%s) - neuer Versuch in "
                        "10 Minuten.", erg["grund"] or ", ".join(erg["rest"]))
            return
        with self.sperre:
            self.haus_eigen -= eigen
            for thema in eigen:
                self.haus_stand.pop(thema, None)
        self._haus_merker_schreiben()
        log.info("haus/klima: MQTT ist aus - %d eigene Thema/Themen abgeraeumt und nachgelesen.", len(eigen))

    def klima_abbild(self):
        """Lage fuer den Reiter Test (Statusdatei): keine MAC, keine Zugangsdaten."""
        schlecht, wartend, namen = self.klima_lage_zuordnung
        with self.sperre:
            les = dict(self.klima_lesen)
        return {"an": 1 if self.cfg.get("haus_klima", "0") == "1" else 0,
                "mqtt": 1 if self.cfg.get("mqtt", "1") == "1" else 0,
                "anbieter": gem.KLIMA_ANBIETER, "namen": namen, "beanstandet": schlecht, "wartend": wartend,
                "halten": sorted(self.klima_halten), "pruefe": list(self.klima_pruefe),
                "konflikte": list(self.klima_konflikte),
                "lesen": {"alter": int(time.monotonic() - les["um"]) if les["um"] is not None else -1,
                          "rc": les["rc"], "grund": les["grund"]},
                "gesendet": {t: w for t, w in sorted(self.haus_stand.items())
                             if t.startswith(gem.KLIMA_STAMM + "/")},
                "zaehler": self.klima_zaehler}

    def _haus_abraeumen(self):
        """Eigene, nicht mehr gesollte Haus-Themen am Broker loeschen und nachlesen.
        Rueckgabe False, wenn es offen bleibt (neuer Versuch stuendlich)."""
        if not getattr(self, "haus_bereit", False):
            return True
        with self.sperre:
            weg = set(self.haus_eigen) - set(self.haus_soll)
        if not weg:
            return True
        erg = broker_leeren("haus", lambda rest: ("haus/" + rest) in weg)
        if erg["rc"] == 2 or erg["rest"]:
            log.warning("MQTT: eigene Haus-Themen nicht abgeraeumt (%s) - neuer Versuch in einer Stunde.",
                        erg["grund"] or ", ".join(erg["rest"]))
            return False
        with self.sperre:
            self.haus_eigen -= weg
            for thema in weg:
                self.haus_stand.pop(thema, None)
        self._haus_merker_schreiben()
        log.info("MQTT: %d eigene Haus-Thema/Themen abgeraeumt und nachgelesen: %s",
                 len(weg), ", ".join(sorted(weg)))
        return True

    # -- Hilfen -------------------------------------------------------------

    def _mtime(self):
        try:
            return os.path.getmtime(gem.CONFIG_FILE)
        except OSError:
            return 0

    def _zahl(self, schluessel, vorgabe):
        try:
            return int(float(self.cfg.get(schluessel, vorgabe)))
        except (TypeError, ValueError):
            return int(vorgabe)

    def _komma(self, schluessel, vorgabe):
        try:
            return float(str(self.cfg.get(schluessel, vorgabe)).replace(",", "."))
        except (TypeError, ValueError):
            return float(vorgabe)

    def _tagzahl(self, tag, optname, cfgname, vorgabe):
        """Wert je Tag, sonst der globale. Leer heisst: globaler gilt."""
        roh = (tag.get("opt") or {}).get(optname, "")
        if str(roh).strip() != "":
            try:
                return int(float(roh))
            except (TypeError, ValueError):
                pass
        return self._zahl(cfgname, vorgabe)

    def _zustand(self, kennung):
        """Zustand eines Tags - immer mit allen Schluesseln.

        Ein setdefault(kennung, {}) an einer zweiten Stelle wuerde einen
        unvollstaendigen Eintrag anlegen, und der erste Zugriff auf einen
        fehlenden Schluessel waere ein KeyError mitten im Dienst.
        """
        return self.tagzustand.setdefault(
            kennung, {"anwesend": 0, "stufe": 0, "seit_mono": None,
                      "seit_zeit": 0, "ankunft": 0, "ankunft_mono": None, "batterie": None,
                      "batterie_zeit": 0, "raum": "", "raum_seit": 0,
                      # Gruppe 33: gueltige Messwerte {name: (wert, mono)}, Lage aus dem letzten Paket, Lage/Alter
                      "mess": {}, "lage_roh": None, "lage": None, "alter": -1})

    def _zweig(self, tag):
        return gem.thema_der_kennung(tag["art"], tag["kennung"],
                                     (tag.get("opt") or {}).get("alias", ""))

    # -- Zeitpunkte nach einem Neustart (1.3.38, K11) -----------------------
    #
    # Bis 1.3.37 begann jeder Dienststart mit leeren Zustaenden: <T>/present_since, <T>/raum_seit und
    # person/<P>/raum_seit sprangen auf die Startzeit, obwohl sich nichts geaendert hatte (person_raum = {} im
    # Konstruktor). Entscheidung des Hausherrn (11.11.2026): beim Start den eigenen zurueckbehaltenen Wert vom Broker
    # nachlesen und uebernehmen, wenn der zugehoerige Zustand unveraendert ist; ein unplausibler Wert zaehlt nicht.

    SEIT_AB = 1577836800        # 2020-01-01 00:00:00 UTC - ein frueherer Zeitpunkt stammt nicht von diesem Plugin

    def _seit_themen(self):
        """Die eigenen Zeitthemen dieser Bauart mit ihrem Zustandsthema {zeitthema: zustandsthema}, ohne Praefix:
        <T>/present_since (present) und <T>/raum_seit (raum) je aktivem Tag, person/<P>/raum_seit (raum) je Person
        eines aktiven Tags. Andere *_since/*_seit-Themen fuehrt der Dienst nicht."""
        aus = {}
        for t in self.tags:
            if t.get("aktiv") != "1":
                continue
            z = self._zweig(t)
            aus[z + "/present_since"] = z + "/present"
            aus[z + "/raum_seit"] = z + "/raum"
            pn = (t.get("opt") or {}).get("person", "").strip()
            if pn:
                p = "person/" + gem.thema_saeubern(pn)
                aus[p + "/raum_seit"] = p + "/raum"
        return aus

    def zeiten_nachlesen(self):
        """Beim Start: die eigenen zurueckbehaltenen Zeitpunkte und ihre Zustaende vom Broker lesen - mit
        broker_leeren(nur_lesen=True), demselben Weg wie das Aufraeumen (CONNACK, SUBACK, eigene kurze Verbindung).
        Scheitert das, gilt wie bis 1.3.37 die Startzeit. Rueckgabe: Zahl der vorgemerkten Zeitpunkte."""
        themen = self._seit_themen()
        gesucht = set(themen) | set(themen.values())
        erg = broker_leeren(self.praefix, lambda rest: rest in gesucht, nur_lesen=True)
        if erg["rc"] != 0:
            log.info("Zeitpunkte vom Broker nicht gelesen (%s) - es gilt die Startzeit.", erg["grund"])
            return 0
        vor = self.praefix + "/"
        return self.zeiten_uebernehmen({t[len(vor):]: w for t, w in erg["werte"].items() if t.startswith(vor)})

    def zeiten_uebernehmen(self, werte, jetzt_w=None):
        """werte: {Thema ohne Praefix: Nutzlast}, wie sie zurueckbehalten im Broker standen. Ein Zeitpunkt zaehlt nur,
        wenn er eine ganze Zahl ist, nicht in der Zukunft liegt und nicht vor 2020, und wenn sein Zustandsthema
        mitkam; sonst gilt die Startzeit. Vorgemerkt bis zum Ende der laengsten Tag-Frist (mindestens 30 s) und
        weiteren 30 s - bis dahin hat jeder Tag einmal mit Aussage gesendet. Rueckgabe: Zahl der vorgemerkten."""
        jetzt_w = time.time() if jetzt_w is None else jetzt_w
        themen = self._seit_themen()
        seit = {}
        verworfen = []
        for zt, st in sorted(themen.items()):
            if zt not in werte or st not in werte:
                continue
            roh = str(werte[zt]).strip()
            if re.fullmatch(r"[0-9]{1,12}", roh) and self.SEIT_AB <= int(roh) <= jetzt_w:
                seit[zt] = int(roh)
            else:
                verworfen.append(zt)
        fristen = [self._tagzahl(t, "abw", "abwesenheit_nach", 30) for t in self.tags]
        self.broker_seit = seit
        self.broker_zustand = {themen[zt]: str(werte[themen[zt]]).strip() for zt in seit}
        self.broker_seit_bis = time.monotonic() + max([30, self._zahl("abwesenheit_nach", 30)] + fristen) + 30
        if seit or verworfen:
            log.info("Zeitpunkte vom Broker: %d vorgemerkt (gelten, wenn der Zustand gleich bleibt), %d unplausibel "
                     "verworfen%s", len(seit), len(verworfen),
                     (" (" + ", ".join(verworfen) + ")") if verworfen else "")
        return len(seit)

    def _seit_vom_broker(self, zustandsthema, zustandswert, zeitthema, seit):
        """Den Zeitpunkt vom Broker nehmen, wenn er fuer zeitthema noch vorgemerkt ist, die Frist laeuft und der
        Zustand so hinausgeht, wie er im Broker stand (dieselbe Form wie _senden: leer heisst "-"). Einmal genommen,
        gilt er; nach der Frist verfallen alle offenen, und es bleibt bei seit."""
        if zeitthema not in self.broker_seit:
            return seit
        if time.monotonic() > self.broker_seit_bis:
            self.broker_seit.clear()
            self.broker_zustand.clear()
            return seit
        wert = "" if zustandswert is None else str(zustandswert)
        if wert == "" and gem.retain_fuer(zustandsthema, "-"):
            wert = "-"
        if self.broker_zustand.get(zustandsthema) != wert:
            return seit
        self.broker_zustand.pop(zustandsthema, None)
        return self.broker_seit.pop(zeitthema)

    # -- Sichtungen ---------------------------------------------------------

    def sichtung(self, mac, werte):
        """Eine Messung eintragen. Laeuft in beiden Betriebsarten durch hier.

        Rueckgabe: True, wenn die Messung angenommen wurde.
        """
        rssi = werte.get("rssi")
        if rssi is None:
            return False
        mindest = self._zahl("rssi_minimum", -100)
        if rssi < mindest:
            # Zu schwach, um als Sichtung zu zaehlen. Das ist die Gegenwehr
            # gegen einen Anhaenger, der auf der Strasse vorbeigetragen wird.
            return False

        jetzt_m = time.monotonic()
        jetzt_w = time.time()
        fenster = max(1, self._zahl("glaettung_fenster", 5))
        with self.sperre:
            eintrag = self.gesehen.get(mac)
            if eintrag is None:
                eintrag = {"messungen": [], "beacon": None, "kennung_ib": "",
                           "mac": mac}
                self.gesehen[mac] = eintrag
            eintrag["mono"] = jetzt_m
            eintrag["zeit"] = jetzt_w
            eintrag["rssi"] = rssi
            eintrag["pfad"] = werte.get("pfad", eintrag.get("pfad", ""))
            eintrag["adresstyp"] = werte.get("adresstyp", eintrag.get("adresstyp", ""))
            eintrag["txpower"] = werte.get("txpower", eintrag.get("txpower"))
            for merker in ("paired", "trusted", "connected"):
                if merker in werte:
                    eintrag[merker] = werte[merker]
            # Der Name wird nur ERGAENZT, nie geleert: BlueZ meldet oft zuerst
            # nur die Adresse und den Namen erst mit dem naechsten Paket.
            if werte.get("name"):
                eintrag["name"] = werte["name"]
            eintrag.setdefault("name", "")
            eintrag["messungen"].append((jetzt_m, rssi))
            # Alte Messungen verfallen - ein Puffer, der eine Minute alte
            # Werte mittelt, haengt der Wirklichkeit hinterher.
            grenze = jetzt_m - max(10, self._zahl("abwesenheit_nach", 30))
            eintrag["messungen"] = [(z, r) for z, r in eintrag["messungen"]
                                    if z >= grenze][-4 * fenster:]
            if self._zahl("glaettung", 1) == 1:
                eintrag["rssi_avg"] = gem.geglaettet(eintrag["messungen"], fenster)
            else:
                eintrag["rssi_avg"] = rssi

            if self._zahl("beacon", 1) == 1 and (werte.get("mdata") or werte.get("sdata")):
                # Der Absender wird MITGEGEBEN: MiBeacon traegt die MAC des
                # messenden Geraets im Paket, und nur wenn beide gleich sind,
                # gehoert der Wert diesem Tag.
                # V2 (Gruppe 13): BTHome nur mit der Einstellung "bthome".
                # Gruppe 33: Bind-Key je MAC und der Wiederholmerker fuer MiBeacon v4/v5.
                gedeutet = bl_beacon.deuten(werte.get("mdata"),
                                            werte.get("sdata"), mac,
                                            self._zahl("bthome", 0) == 1,
                                            self.bindkeys, self.mibeacon_merker)
                if gedeutet:
                    eintrag["beacon"] = gedeutet
                    # Gruppe 33: Lage des Pakets und die GUELTIGEN Messwerte mit ihrem Zeitpunkt - eine
                    # Wiederholung derselben Werbung ist kein neuer Messwert (sie frischt die Frist nicht auf).
                    eintrag["lage_roh"] = self.LAGE_ROH.get(gedeutet.get("lage", ""), 0)
                    if gedeutet.get("lage") != "wiederholung":
                        for name_w, wert_w in (gedeutet.get("werte") or {}).items():
                            eintrag.setdefault("mess", {})[name_w] = (wert_w, jetzt_m)
                    if gedeutet.get("kennung", "").startswith("IB:"):
                        eintrag["kennung_ib"] = gedeutet["kennung"]
                    # V2 (Gruppe 13): ein Taster-Ereignis zaehlt nur mit NEUER Paket-Id - Shelly BLU
                    # wiederholt dasselbe Paket mehrfach; ohne Paket-Id entscheiden die Rohdaten.
                    if gedeutet.get("ereignis"):
                        merk = gedeutet.get("paket_id")
                        if merk is None:
                            merk = bytes((werte.get("sdata") or {}).get(bl_beacon.BTHOME_UUID) or b"").hex()
                        if merk != eintrag.get("taster_merk"):
                            eintrag["taster_merk"] = merk
                            eintrag.setdefault("taster", []).append(gedeutet["ereignis"])
                            eintrag["taster"] = eintrag["taster"][-10:]
            # V1 (Gruppe 13): eine aufloesbare Zufallsadresse EINMAL gegen alle IRK pruefen; der
            # Eintrag merkt sich das Ergebnis bis zum naechsten Adresswechsel (neuer Eintrag).
            if self.irk and eintrag.get("kennung_irk") is None:
                eintrag["kennung_irk"] = self.irk_zuordnen(mac, eintrag.get("adresstyp", ""))

        # 1.3.33 (BL-1): nach einer Stille zaehlt die Frist der Tags neu, die kuerzer war als die Stille - die Sichtung
        # eines anderen Geraets beweist nicht, dass der Tag in der tauben Zeit gegangen ist.
        bezug = self.letzte_sichtung_mono if self.letzte_sichtung_mono is not None else self.hoeren_seit_mono
        luecke = jetzt_m - bezug
        if luecke >= self.stille[1] or jetzt_m - self.stille[0] >= self.stille[1]:
            self.stille = (jetzt_m, luecke)
        self.letzte_sichtung_mono = jetzt_m
        self.letzte_sichtung_zeit = jetzt_w
        if not self.adapter_ok:
            log.info("Es kommen wieder Advertisements an - Adapter in Ordnung.")
            self.adapter_ok = True
            self.hoeren_seit_mono = jetzt_m
            ansage_lage("ausfall", False)
            self.wachhund_stufe = 0

        # Testmodus: jede Einzelmessung mitschreiben, damit sich die
        # Schwellen kalibrieren lassen, ohne dass man raten muss.
        if self.testmodus or self.kalibrierung:
            self._testmessung(mac, rssi, jetzt_w)
        return True

    def _testmessung(self, mac, rssi, jetzt_w):
        with self.sperre:
            if self.kalibrierung and time.time() < self.kalibrierung["bis"]:
                if self.kalibrierung.get("mac") == mac:
                    self.kalibrierung["werte"].append(rssi)
            for kennung, bis in list(self.testmodus.items()):
                if time.time() > bis:
                    del self.testmodus[kennung]
                    continue
                if self._mac_der_kennung(kennung) == mac:
                    self.testwerte.append({"zeit": int(jetzt_w), "rssi": rssi})
                    self.testwerte = self.testwerte[-400:]

    def _mac_der_kennung(self, kennung):
        if not (kennung.startswith("IB:") or kennung.startswith("IRK:")):
            return kennung
        feld = "kennung_irk" if kennung.startswith("IRK:") else "kennung_ib"
        with self.sperre:
            for mac, e in sorted(self.gesehen.items(), key=lambda p: -p[1].get("mono", 0)):
                if e.get(feld) == kennung:
                    return mac
        return ""

    def eintrag_zum_tag(self, tag):
        """Die Sichtung, die zu diesem Tag gehoert.

        Bei einem MAC-Tag ist das die Sichtung unter dieser MAC. Bei einem
        iBeacon-Tag wird ueber den Inhalt des Advertisements gesucht - genau
        das ist der Ausweg aus der wechselnden Adresse: die MAC darf sich
        aendern, das Tripel nicht.
        """
        with self.sperre:
            if tag["art"] == "mac":
                return self.gesehen.get(tag["kennung"])
            neuester = None
            feld = "kennung_irk" if tag["art"] == "irk" else "kennung_ib"
            for e in self.gesehen.values():
                if e.get(feld) != tag["kennung"]:
                    continue
                if neuester is None or e.get("mono", 0) > neuester.get("mono", 0):
                    neuester = e
            return neuester

    # -- Melden -------------------------------------------------------------

    def _senden(self, thema, wert, erzwingen=False, abstand=0, wechsel=False):
        """Ein Thema senden, wenn es sich geaendert hat oder erzwungen ist.

        Zwei Zusaetze seit 1.3.20:

        * Entscheidung 5 des Hausherrn (29.09.2026): ein retained Zustand ohne
          Aussage geht als "-" hinaus - nie als leere Nutzlast (die loeschte
          das Thema im Broker, und das Gateway reichte einen leeren Wert
          weiter) und nie als stehenbleibender Altwert. Bis 1.3.19 ging
          <T>/raum nach dem Verstummen eines Tags leer und fluechtig hinaus,
          und der alte Raumname blieb retained stehen (Pruefung 29.09.2026,
          MQTT 2). Das gilt fuer jeden retained Stamm, nicht nur raum und
          name - server/version kann seit C12 ebenfalls leer sein.
        * Sendetakt: mit abstand > 0 geht das Thema hoechstens alle abstand
          Sekunden hinaus - ausser bei einem Zustandswechsel (wechsel) und bei
          der Neumeldung nach einer Neuverbindung. Bis 1.3.19 gingen
          server/ts, server/letzte_sichtung und <T>/last_seen_ts in JEDEM
          Durchlauf hinaus: 39 von 57 Nachrichten in 60 s bei einem Tag
          (Pruefung 29.09.2026, MQTT 4, Fall L).
        """
        wert = "" if wert is None else str(wert)
        if wert == "" and gem.retain_fuer(thema, "-"):
            wert = "-"
        geaendert = self.letzter_stand.get(thema) != wert
        if abstand > 0 and not self.neumeldung_laeuft and not wechsel:
            zuletzt = self.gesendet_um.get(thema)
            if zuletzt is not None and time.monotonic() - zuletzt < abstand:
                return False
        if not erzwingen and not geaendert and not wechsel:
            return False
        self.letzter_stand[thema] = wert
        self.veroeffentlicht.add(thema)
        self.gesendet_um[thema] = time.monotonic()
        self.mqtt.senden(thema, wert)
        return geaendert

    def themen_loeschen(self, zweige):
        """Alle Themen unter diesen Zweigen aus dem Broker entfernen."""
        def trifft(thema):
            # Genau auf Zweiggrenzen vergleichen. Ein blosses "in" wuerde bei
            # einem Alias namens "present" auch summary/present treffen.
            # 1.3.38 (K4): ein ganzes Thema (person/<P>/present) trifft genau sich selbst.
            for z in zweige:
                if thema == z or thema.startswith(z + "/") or ("/" + z + "/") in thema:
                    return True
            return False

        # Seit 1.3.20 bleibt ein Thema, dessen Loeschung nicht abging, in der
        # Liste (Mqtt.loeschen() wertet publish() aus) - bis 1.3.19 fiel es
        # auch dann heraus, und niemand versuchte es erneut.
        entfernt = 0
        gescheitert = set()
        for thema in sorted(self.veroeffentlicht):
            if trifft(thema):
                if self.mqtt.loeschen(thema):
                    entfernt += 1
                else:
                    gescheitert.add(thema)
                self.letzter_stand.pop(thema, None)
        self.veroeffentlicht = {t for t in self.veroeffentlicht
                                if not trifft(t) or t in gescheitert}
        if entfernt:
            log.info("%d zurückbehaltene Themen entfernter Tags gelöscht (%s)",
                     entfernt, ", ".join(sorted(zweige)))
        if gescheitert:
            # mqtt_aufraeumen() raeumt sie mit Nachlesen ab - nach der naechsten
            # Anmeldung oder beim stuendlichen Nachversuch (runde()).
            self.entfallen_erledigt = False
            self.aufraeumen_offen = True
            log.warning("%d Thema/Themen entfernter Tags liessen sich nicht loeschen "
                        "(keine MQTT-Verbindung?): %s", len(gescheitert),
                        ", ".join(sorted(gescheitert)))
        return entfernt

    def auswerten(self, erzwingen=False):
        """Aus den zuletzt gesehenen Geraeten den Zustand je Tag bilden."""
        jetzt_m = time.monotonic()
        jetzt_w = time.time()
        nah = self._zahl("rssi_nah", -65)
        mittel = self._zahl("rssi_mittel", -85)
        hyst = self._zahl("hysterese_db", 3)
        entfernung_an = self._zahl("entfernung", 0) == 1
        daempfung = self._komma("daempfung", 2.5)
        scannerthemen = self._zahl("scanner_themen", 0) == 1
        raum_an = self._zahl("raum", 0) == 1
        ausgleich = self._zahl("raum_ausgleich_db", 0)
        raum_anw = raum_an and self.cfg.get("raum_anwesenheit", "0") == "1"     # 1.3.38 (K13), ab Werk aus

        anwesend_gesamt = 0
        namen_da = []
        uebersicht = []
        personen = {}
        wechsel_runde = False     # hat in diesem Durchlauf ein Tag gewechselt?
        schweigen_runde = False   # 1.3.33: mindestens ein Tag noch in der Karenz
        ohne_aussage_runde = False   # 1.3.33: mindestens ein Tag ohne Aussage

        for tag in self.tags:
            kennung = tag["kennung"]
            zweig = self._zweig(tag)
            eintrag = self.eintrag_zum_tag(tag)
            zustand = self._zustand(kennung)

            grenze = self._tagzahl(tag, "abw", "abwesenheit_nach", 30)
            noetig = max(1, self._zahl("ankunft_sichtungen", 1))

            alter = None
            if eintrag and eintrag.get("mono") is not None:
                alter = jetzt_m - eintrag["mono"]

            frisch = alter is not None and alter <= grenze
            # 1.3.38 (K13, Schalter raum_anwesenheit, ab Werk aus): hoert dieser LoxBerry den Tag nicht frisch, zaehlt
            # eine frische Meldung eines Raum-Empfaengers (ESPresense oder weiterer LoxBerry) als Sichtung - nur aus
            # raumdaten (dort steht ein Tag nur ueber ein Paar aus espresense_zuordnung, eine Kennung gleich dem Zweig
            # oder den Zweig im Thema eines weiteren LoxBerry), juenger als die Frist des Tags, rssi >= rssi_minimum.
            empf = None
            if raum_anw and not frisch:
                empf = self._empfaenger_sichtung(kennung, grenze, jetzt_w)
                frisch = empf is not None
            # B11 (Gruppe 13): hochgezaehlt wird nur, wenn seit der letzten Runde ein NEUES Paket kam
            # (anderer Zeitpunkt der Sichtung). Bis 1.3.27 zaehlte jede Runde mit frischer Sichtung - ein
            # einziges Paket schaltete bei ankunft_sichtungen 3 nach 10 s fuer 20 s auf anwesend (Probe b11).
            neu = eintrag is not None and eintrag.get("mono") != zustand.get("ankunft_mono")
            if empf is not None:      # K13: neu ist eine neue Meldung des Empfaengers
                neu = ("empfaenger", empf[0]) != zustand.get("ankunft_mono")
            if frisch and neu:
                zustand["ankunft_mono"] = eintrag["mono"] if empf is None else ("empfaenger", empf[0])
                zustand["ankunft"] = min(zustand["ankunft"] + 1, noetig)
            elif not frisch:
                zustand["ankunft"] = 0

            # Eine Ankunft muss sich bestaetigen, ein Weggang nicht: beim
            # Gehen gibt es ohnehin schon die Wartezeit `abwesenheit_nach`.
            # Ohne diese Bedingung genuegte EIN Paket beliebiger Staerke, um
            # die Anwesenheit einzuschalten.
            if zustand["anwesend"]:
                anwesend = 1 if frisch else 0
            else:
                anwesend = 1 if (frisch and zustand["ankunft"] >= noetig) else 0

            # 1.3.33 (BL-1, BL-2): "nicht gehoert" heisst nur dann "weg", wenn der Dienst in der ganzen Frist des Tags
            # zugehoert hat und dabei etwas zu hoeren war. Bis 1.3.32 ging bei blindem Adapter nach 30 s und nach jedem
            # Dienststart present=0 retained hinaus: "alle abwesend", das niemand gemessen hat (Loxone schaltet darauf).
            # Karenz: die Frist laeuft seit dem Beginn des Zuhoerens noch, der Tag schweigt, der Broker behaelt seinen
            # Stand (kein Flackern, wie die Messwerte in _messwerte). Taub: Adapter blind oder in der Frist gar nichts
            # gehoert - present -1, "keine Aussage" (Zahlenthema, Entscheidung 5 und E6 Gruppe 13: "-" laese ein
            # analoger Eingang als 0). Der Zustand bleibt, ein "geht" im Verlauf entsteht erst nach gemessener Frist.
            karenz = jetzt_m - self.hoeren_seit_mono < grenze \
                or (self.stille[1] > grenze and jetzt_m - self.stille[0] < grenze)
            taub = (not self.adapter_ok or self.letzte_sichtung_mono is None
                    or jetzt_m - self.letzte_sichtung_mono > grenze)
            ohne_aussage = not frisch and (karenz or taub)
            if ohne_aussage:
                anwesend = zustand["anwesend"]
            schweigen = karenz and (ohne_aussage or not anwesend)

            if anwesend != zustand["anwesend"]:
                zustand["anwesend"] = anwesend
                zustand["seit_mono"] = jetzt_m
                zustand["seit_zeit"] = jetzt_w
                self.verlauf_schreiben(jetzt_w, tag, zweig,
                                       "kommt" if anwesend else "geht",
                                       eintrag.get("rssi") if eintrag else None)
            if zustand["seit_mono"] is None:
                zustand["seit_mono"] = jetzt_m
                zustand["seit_zeit"] = jetzt_w

            roh = eintrag.get("rssi") if (eintrag and anwesend and not ohne_aussage) else None
            avg = eintrag.get("rssi_avg") if (eintrag and anwesend and not ohne_aussage) else None
            if empf is not None:      # K13: der eigene Pegel ist alt - er gilt nicht, der Raum kommt vom Empfaenger
                roh = avg = None
            if avg is None:
                avg = roh
            stufe = gem.signalstufe(avg, nah, mittel,
                                    zustand["stufe"] or None, hyst) if (anwesend and not ohne_aussage) else 0
            zustand["stufe"] = stufe

            if tag.get("aktiv", "1") != "1":
                uebersicht.append(self._uebersicht_zeile(
                    tag, zweig, eintrag, anwesend, roh, avg, stufe, alter, zustand))
                continue

            person = (tag.get("opt") or {}).get("person", "").strip()
            # 1.3.33 (BL-2): in der Karenz gehen vom Tag nur die Messwerte hinaus (die schuetzen sich selbst)
            if schweigen:
                schweigen_runde = True
                if person:
                    personen.setdefault(gem.thema_saeubern(person),
                                        {"present": 0, "ts": 0, "namen": []})["offen"] = True
                if eintrag and eintrag.get("beacon") or self.formate.get(kennung):
                    self._messwerte(tag, zweig, eintrag, zustand, erzwingen)
                uebersicht.append(self._uebersicht_zeile(
                    tag, zweig, eintrag, anwesend, roh, avg, stufe, alter, zustand))
                continue

            if ohne_aussage:
                ohne_aussage_runde = True
            elif anwesend:
                anwesend_gesamt += 1
                namen_da.append(tag.get("name") or kennung)

            geaendert = self._senden("{0}/present".format(zweig), -1 if ohne_aussage else anwesend, erzwingen)
            if geaendert:
                wechsel_runde = True
            self._senden("{0}/rssi".format(zweig),
                         roh if roh is not None else -255, erzwingen)
            self._senden("{0}/rssi_avg".format(zweig),
                         avg if avg is not None else -255, erzwingen)
            self._senden("{0}/level".format(zweig), -1 if ohne_aussage else stufe, erzwingen)
            self._senden("{0}/last_seen".format(zweig),
                         int(alter) if alter is not None else -1, erzwingen)
            # Der Zeitstempel ist der massgebliche Wert: MQTT ist ein
            # Push-Weg, das Alter ist beim Senden immer null. Und er springt
            # nicht nach zehn Minuten auf -1, wie es last_seen bis 1.2.10 tat,
            # weil die Sichtung dann aus dem Zwischenspeicher fiel.
            # Seit 1.3.20 beim Wechsel der Anwesenheit sofort, sonst hoechstens
            # alle 60 s (Pruefung 29.09.2026, MQTT 4).
            self._senden("{0}/last_seen_ts".format(zweig),
                         int(eintrag["zeit"]) if (eintrag and eintrag.get("zeit")) else 0,
                         erzwingen, abstand=60, wechsel=geaendert)
            if self.broker_seit:      # 1.3.38 (K11): Zeitpunkt aus der Zeit vor dem Neustart
                zustand["seit_zeit"] = self._seit_vom_broker("{0}/present".format(zweig), -1 if ohne_aussage else anwesend,
                                                             "{0}/present_since".format(zweig), zustand["seit_zeit"])
            self._senden("{0}/present_since".format(zweig),
                         int(zustand["seit_zeit"]), erzwingen)
            self._senden("{0}/name".format(zweig),
                         tag.get("name") or (eintrag or {}).get("name", ""), erzwingen)

            if entfernung_an:
                ref = self._referenz(tag, eintrag)
                d = gem.entfernung_schaetzen(avg, ref, daempfung) if (anwesend and ref is not None) else None
                self._senden("{0}/distance".format(zweig),
                             d if d is not None else -1, erzwingen)

            if zustand["batterie"] is None and str((tag.get("opt") or {}).get("batt", "")) == "1":
                # E6 (Gruppe 13): -1 = noch nie gelesen oder nicht lesbar (bisher: nichts, der
                # Eingang stand stumm auf 0).
                self._senden("{0}/battery".format(zweig), -1, erzwingen)
            if zustand["batterie"] is not None:
                self._senden("{0}/battery".format(zweig), zustand["batterie"], erzwingen)
                self._senden("{0}/battery_ts".format(zweig),
                             int(zustand["batterie_zeit"]), erzwingen)

            # Gruppe 33: Messwerte mit Frist, -999/-1, sensor/lage und sensor/alter (vorher: nur solange der
            # Eintrag lebte - ein verstummter Fuehler liess seinen letzten Wert in Loxone stehen, N11).
            if eintrag and eintrag.get("beacon") or self.formate.get(kennung):
                self._messwerte(tag, zweig, eintrag, zustand, erzwingen)

            if eintrag and eintrag.get("taster"):
                with self.sperre:
                    ereignisse, eintrag["taster"] = eintrag["taster"], []
                for ereignis in ereignisse:
                    self._senden("{0}/button".format(zweig), ereignis, erzwingen=True)
            if scannerthemen:
                self._senden("scanner/{0}/{1}/rssi".format(self.scanner, zweig),
                             (avg + ausgleich) if avg is not None else -255, erzwingen)
                # 1.3.38 (K13): scanner/<dieser>/<T>/... zeigt nur das EIGENE Hoeren. Kommt die Anwesenheit allein vom
                # Empfaenger, hat dieser LoxBerry den Tag nicht gehoert: 0, ohne Aussage (Karenz, taub) -1. rssi ist
                # dann ohnehin -255 (avg None).
                eigen_present = -1 if ohne_aussage else anwesend
                if empf is not None:
                    eigen_present = -1 if (karenz or taub) else 0
                self._senden("scanner/{0}/{1}/present".format(self.scanner, zweig), eigen_present, erzwingen)

            if raum_an:
                raum = self.raum_bestimmen(kennung, avg, ausgleich, jetzt_w, zustand)
                if self.broker_seit:      # 1.3.38 (K11)
                    zustand["raum_seit"] = self._seit_vom_broker("{0}/raum".format(zweig), raum,
                                                                 "{0}/raum_seit".format(zweig), zustand["raum_seit"])
                self._senden("{0}/raum".format(zweig), raum, erzwingen)
                self._senden("{0}/raum_seit".format(zweig),
                             int(zustand["raum_seit"]), erzwingen)

            if person:
                p = gem.thema_saeubern(person)
                eintragp = personen.setdefault(p, {"present": 0, "ts": 0, "namen": []})
                if ohne_aussage:
                    eintragp["ohne"] = True     # 1.3.33: ein Tag ohne Aussage macht "weg" unbelegt, "da" bleibt da
                else:
                    eintragp["present"] = max(eintragp["present"], anwesend)
                    if anwesend and raum_anw:      # 1.3.38 (K13): woher die Anwesenheit kommt - eigener Scanner/Empfaenger
                        eintragp["empfaenger" if empf is not None else "eigen"] = True
                if eintrag and eintrag.get("zeit"):
                    eintragp["ts"] = max(eintragp["ts"], int(eintrag["zeit"]))
                eintragp["namen"].append(tag.get("name") or kennung)
                # 1.3.36 (raum_personen): der Raum der Person aus ihren anwesenden Tags mit Raum.
                # 1.3.38 (K3): Rang (raum_seit des Tags, 1 wenn sein Raum der bisherige der Person ist, letzte
                # Sichtung) statt nur der letzten Sichtung. Es gewinnt der Tag, der zuletzt den Raum gewechselt hat;
                # bei gleichem Wechselzeitpunkt bleibt der bisherige Raum. Bis 1.3.37 sprang der Raum bei zwei ruhenden
                # Tags in zwei Raeumen mit jedem Paket (gemessen: 15 bis 17 Wechsel in 40 Durchlaeufen, jetzt 0).
                if raum_an and anwesend and not ohne_aussage and zustand.get("raum"):
                    z_raum = int(eintrag["zeit"]) if (eintrag and eintrag.get("zeit")) else 0
                    bisher = 1 if gem.thema_saeubern(zustand["raum"]) == (self.person_raum.get(p) or ("",))[0] else 0
                    rang = (int(zustand.get("raum_seit") or 0), bisher, z_raum)
                    if rang >= eintragp.get("raum_rang", (-1, -1, -1)):
                        eintragp["raum_rang"] = rang
                        eintragp["raum"] = zustand["raum"]

            # 1.3.33: ohne Aussage kein Push - der Eingang behaelt seinen Wert (wie WiFi-Scanner ueber UDP); ein
            # alter Digitaleingang der Originalfassung laese -1 als "ein".
            if geaendert and not ohne_aussage and self.cfg.get("http_push", "0") == "1":
                self.an_miniserver(tag, zweig, anwesend, roh, stufe, alter, eintrag)

            uebersicht.append(self._uebersicht_zeile(
                tag, zweig, eintrag, anwesend, roh, avg, stufe, alter, zustand))

        # -- Personen
        # person/<P>/last_seen_ts seit dem Verbesserungsbau vom 30.09.2026 (a1)
        # wie <T>/last_seen_ts: beim Wechsel der Anwesenheit der Person sofort,
        # sonst hoechstens alle 60 s. Bis dahin ging es mit jeder neuen
        # Sichtung hinaus - in jedem Durchlauf, solange jemand da war.
        for name, p in personen.items():
            ble_wert = self._person_ble(p)
            if ble_wert is None and p.get("offen"):
                continue     # 1.3.33: noch in der Karenz
            p_wechsel = self._senden("person/{0}/present".format(name), -1 if ble_wert is None else ble_wert, erzwingen)
            self._senden("person/{0}/last_seen_ts".format(name), p["ts"], erzwingen,
                         abstand=60, wechsel=p_wechsel)

        # -- Personen und Raeume (1.3.36, ab Werk aus, nur mit Raumzuordnung)
        if raum_an and self.cfg.get("raum_personen", "0") == "1":
            self.raum_personen_senden(personen, jetzt_w, schweigen_runde, erzwingen)

        # -- Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026,
        #    ab Werk aus)
        self.wlan_zusammenfuehren(personen, erzwingen)

        # -- Zusammenfassung
        aktive = sum(1 for t in self.tags if t.get("aktiv") == "1")
        # 1.3.33 (BL-2): eine Zahl, in der Tags der Karenz fehlen, waere zu klein - sie geht erst danach hinaus.
        if not schweigen_runde:
            self._senden("summary/present", -1 if ohne_aussage_runde else anwesend_gesamt, erzwingen)
        # Bis 1.2.10 zaehlte "tags" ALLE konfigurierten, "present" aber nur
        # die aktiven - "2 von 7" war damit falsch, sobald ein Tag abgehakt
        # war. Jetzt zaehlen beide dieselbe Menge; die Gesamtzahl steht
        # zusaetzlich unter summary/tags_gesamt.
        self._senden("summary/tags", aktive, erzwingen)
        self._senden("summary/tags_gesamt", len(self.tags), erzwingen)
        if not schweigen_runde:
            self._senden("summary/names", ", ".join(namen_da), erzwingen)

        # -- Herzschlag. Ohne ihn ist ein toter Dienst nicht von einem ruhigen
        #    Haus zu unterscheiden: es kommt schlicht nichts mehr, und die
        #    letzten Werte stehen retained weiter im Broker.
        #    Seit 1.3.20 hoechstens alle 30 s (Regeln/07, Einspeisebremse
        #    0.9.20; Pruefung 29.09.2026, MQTT 4), die letzte Sichtung beim
        #    Wechsel eines Tags sofort, sonst hoechstens alle 60 s.
        self._senden("server/ts", int(jetzt_w), erzwingen=True, abstand=30)
        self.lebenszeichen()
        self._senden("server/ok", 1 if self.adapter_ok else 0, erzwingen)
        self._senden("server/adapter_ok", 1 if self.adapter_ok else 0, erzwingen)
        self._senden("server/letzte_sichtung", int(self.letzte_sichtung_zeit), erzwingen,
                     abstand=60, wechsel=wechsel_runde)
        self._senden("server/version", gem.VERSION, erzwingen)
        self._senden("server/scanner", self.scanner, erzwingen)

        self.haus_karenz = schweigen_runde
        self.haus_senden(personen, erzwingen)
        self.letzte_uebersicht = uebersicht
        self.letzte_personen = personen
        self.stoerung = ""
        self.zustand_schreiben(uebersicht, anwesend_gesamt, aktive, personen)

    def _uebersicht_zeile(self, tag, zweig, eintrag, anwesend, roh, avg, stufe, alter, zustand):
        typ = gem.adresstyp_deuten(eintrag.get("mac", ""),
                                   eintrag.get("adresstyp", "")) if eintrag else "unbekannt"
        return {
            "art": tag["art"],
            "kennung": tag["kennung"],
            "mac": tag.get("mac", ""),
            "zweig": zweig,
            "name": tag.get("name", ""),
            "aktiv": tag.get("aktiv", "1"),
            "anwesend": anwesend,
            "rssi": roh,
            "rssi_avg": avg,
            "stufe": stufe,
            "seit": int(alter) if alter is not None else None,
            "zuletzt": int(eintrag["zeit"]) if (eintrag and eintrag.get("zeit")) else 0,
            "seit_zeit": int(zustand["seit_zeit"]),
            "adresstyp": typ,
            "batterie": zustand["batterie"],
            "raum": zustand["raum"],
            "opt": tag.get("opt", {}),
            # "beacon" ist vorhanden, aber None, solange nichts dekodiert
            # wurde - .get("beacon", {}) liefert dann None, nicht {}.
            "sensor": ((eintrag or {}).get("beacon") or {}).get("werte", {}),
            "beaconart": bl_beacon.beschriftung((eintrag or {}).get("beacon")),
            # Gruppe 33: Lage/Alter der Messwerte und die MiBeacon-Fassung - nie ein Schluessel.
            "sensor_lage": zustand.get("lage"),
            "sensor_alter": zustand.get("alter", -1),
            "beacon_version": ((eintrag or {}).get("beacon") or {}).get("version"),
        }

    def _referenz(self, tag, eintrag):
        """Bezugspegel auf einem Meter fuer die Entfernungsschaetzung.

        Reihenfolge: kalibrierter Wert je Tag, dann "measured power" aus
        einem iBeacon (das IST der Pegel auf einem Meter), dann eine
        Faustformel aus Device1.TxPower.
        """
        roh = (tag.get("opt") or {}).get("ref", "")
        if str(roh).strip() != "":
            try:
                return int(float(roh))
            except (TypeError, ValueError):
                pass
        if eintrag and eintrag.get("beacon") and eintrag["beacon"].get("ref_1m") is not None:
            return eintrag["beacon"]["ref_1m"]
        if eintrag and eintrag.get("txpower") is not None:
            # TxPower ist die abgestrahlte Leistung (Pegel auf 0 m), NICHT
            # der Pegel auf einem Meter. Der Unterschied betraegt bei
            # 2,4 GHz rund 41 dB. Faustformel, keine Kalibrierung.
            return int(eintrag["txpower"]) - 41
        return None

    # -- Raumzuordnung ------------------------------------------------------

    def _empfaenger_sichtung(self, kennung, grenze, jetzt_w):
        """1.3.38 (K13): die juengste Meldung eines Raum-Empfaengers zu diesem Tag, die als Sichtung zaehlt:
        (zeit, rssi, empfaenger) oder None. Zaehlt nur, was in raumdaten steht und nicht von diesem Scanner kommt,
        nicht aelter ist als grenze (Frist des Tags) und rssi >= rssi_minimum hat. In raumdaten kommt ein Tag nur
        ueber eine ausdrueckliche Zuordnung: es_nachricht() ueber ein Paar aus espresense_zuordnung oder eine
        Kennung, die genau dem Zweig des Tags gleicht, raum_nachricht() ueber den Zweig im Thema - eine
        Modellkennung wie apple:... ohne Paar trifft keinen Zweig (er enthaelt nie einen Doppelpunkt)."""
        mindest = self._zahl("rssi_minimum", -100)
        with self.sperre:
            daten = dict(self.raumdaten.get(kennung) or {})
        bester = None
        for name, (zeit, rssi) in daten.items():
            if name == self.scanner or jetzt_w - zeit > grenze or rssi < mindest:
                continue
            if bester is None or zeit > bester[0]:
                bester = (zeit, rssi, name)
        return bester

    def raum_bestimmen(self, kennung, eigener_rssi, ausgleich, jetzt_w, zustand):
        """Aus den Meldungen aller Scanner den staerksten waehlen.

        Zwei Dinge, an denen solche Aufbauten in der Praxis scheitern, und
        die deshalb beide hier stehen:

        * Eine HYSTERESE auf der Zuordnung. Ohne sie springt der Raum
          zwischen zwei fast gleich starken Scannern hin und her.
        * Ein AUSGLEICH je Scanner. Ein USB-Adapter mit externer Antenne
          hoert systematisch staerker als ein Pi Zero; ohne Ausgleich
          gewinnt immer derselbe.
        """
        # B12 (Gruppe 13): unter self.sperre - raum_nachricht() schreibt aus dem paho-Faden, und
        # das Durchlaufen mit Loeschen warf sonst "dictionary changed size during iteration".
        with self.sperre:
            return self._raum_bestimmen(kennung, eigener_rssi, ausgleich, jetzt_w, zustand)

    def _raum_bestimmen(self, kennung, eigener_rssi, ausgleich, jetzt_w, zustand):
        eigene = self.raumdaten.setdefault(kennung, {})
        if eigener_rssi is not None:
            eigene[self.scanner] = (jetzt_w, eigener_rssi + ausgleich)
        hoechstalter = max(30, self._zahl("abwesenheit_nach", 30))
        for name in [n for n, (z, _r) in eigene.items() if jetzt_w - z > hoechstalter]:
            del eigene[name]
        if not eigene:
            if zustand["raum"] != "":
                zustand["raum"] = ""
                zustand["raum_seit"] = jetzt_w
            return ""
        bester, (_z, bester_wert) = max(eigene.items(), key=lambda p: p[1][1])
        jetziger = zustand.get("raum", "")
        if jetziger and jetziger in eigene:
            hyst = self._zahl("raum_hysterese_db", 5)
            if bester != jetziger and bester_wert < eigene[jetziger][1] + hyst:
                return jetziger
        if bester != jetziger:
            zustand["raum"] = bester
            zustand["raum_seit"] = jetzt_w
        return bester

    def raum_abonnieren(self, client):
        client.subscribe(self.praefix + "/scanner/+/+/rssi", qos=0)
        client.on_message = self.raum_nachricht
        log.info("Raumzuordnung: abonniert %s/scanner/+/+/rssi", self.praefix)

    def raum_nachricht(self, _c, _u, nachricht):
        try:
            teile = nachricht.topic.split("/")
            # <praefix>/scanner/<name>/<zweig>/rssi
            if len(teile) < 5 or teile[-1] != "rssi":
                return
            scanner = teile[-3]
            zweig = teile[-2]
            if scanner == self.scanner:
                return
            wert = int(float(nachricht.payload.decode("utf-8", "replace")))
        except (ValueError, UnicodeDecodeError, IndexError):
            return
        if wert <= -255:
            return
        kennung = self._kennung_zum_zweig(zweig)
        if not kennung:
            return
        with self.sperre:      # B12 (Gruppe 13)
            self.raumdaten.setdefault(kennung, {})[scanner] = (time.time(), wert)

    # -- Personen und Raeume (1.3.36, ab Werk aus) ----------------------------

    RAEUME_HOECHSTENS = 40

    def raum_personen_senden(self, personen, jetzt_w, schweigen_runde, erzwingen):
        """person/<P>/raum und person/<P>/raum_seit je Person, summary/raum/<R>/anzahl und /namen je Raum.

        Der Raum einer Person ist der Raum des anwesenden Tags, der zuletzt den Raum gewechselt hat; bei gleichem
        Wechselzeitpunkt bleibt der bisherige Raum, sonst gilt der zuletzt gesehene Tag (auswerten(), 1.3.38). Ist sie
        nicht da oder hat keiner ihrer Tags einen Raum, geht "-" hinaus (retained Zustand ohne Aussage,
        Entscheidung 5). raum_seit ist der Zeitpunkt des letzten Wechsels der Person, nicht des Tags - wechselt
        sie den Schluessel, bleibt die Angabe richtig. Eine Person in der Karenz sendet nichts, und die Zahlen je
        Raum gehen in einer solchen Runde nicht hinaus (sie waeren zu klein, wie summary/present). Ein Raum, in
        dem einmal jemand war, meldet danach 0 und eine leere Namensliste - bis zum Neustart des Dienstes.
        """
        in_raum = {}
        for name in sorted(personen):
            p = personen[name]
            ble_wert = self._person_ble(p)
            if ble_wert is None and p.get("offen"):
                continue
            raum = gem.thema_saeubern(p.get("raum", "")) if ble_wert == 1 else ""
            alt = self.person_raum.get(name)
            if alt is None or alt[0] != raum:
                self.person_raum[name] = (raum, int(jetzt_w))
            if self.broker_seit:      # 1.3.38 (K11): bis 1.3.37 stand hier nach jedem Neustart die Startzeit
                self.person_raum[name] = (raum, self._seit_vom_broker(
                    "person/{0}/raum".format(name), raum, "person/{0}/raum_seit".format(name), self.person_raum[name][1]))
            self._senden("person/{0}/raum".format(name), raum, erzwingen)
            self._senden("person/{0}/raum_seit".format(name), self.person_raum[name][1], erzwingen)
            if raum:
                in_raum.setdefault(raum, []).append(name)
        for name in [n for n in self.person_raum if n not in personen]:
            del self.person_raum[name]
        for raum in sorted(in_raum):
            if raum not in self.raeume_bekannt and len(self.raeume_bekannt) < self.RAEUME_HOECHSTENS:
                self.raeume_bekannt.add(raum)
        if schweigen_runde:
            return
        for raum in sorted(self.raeume_bekannt):
            namen = sorted(in_raum.get(raum, []))
            self._senden("summary/raum/{0}/anzahl".format(raum), len(namen), erzwingen)
            self._senden("summary/raum/{0}/namen".format(raum), ", ".join(namen), erzwingen)

    # -- ESPresense-Empfaenger in der Raumzuordnung (1.3.36, ab Werk aus) ----

    def _es_praefix(self):
        p = str(self.cfg.get("espresense_praefix", "espresense") or "").strip()
        return p if re.fullmatch(r"[A-Za-z0-9_-]{1,32}", p) else "espresense"

    def es_nachricht(self, nachricht):
        """Eine Meldung <praefix>/devices/<Kennung>/<Raum> eines ESPresense-Knotens. Rueckgabe: war es eine?

        ESPresense sendet je Geraet und Raum ein JSON mit id, rssi, distance, ... - nicht
        zurueckbehalten. Ein zurueckbehaltener Wert waere eine alte Messung und zaehlt nicht. Die
        Kennung wird ueber espresense_zuordnung (oder unmittelbar als Alias) einem Tag zugeordnet;
        der Raum des Knotens tritt in der Raumzuordnung an die Stelle eines Scannernamens. Die
        Anwesenheit (present) bleibt die Aussage dieses LoxBerry - der Empfaenger nennt nur den Raum.
        """
        if self.cfg.get("espresense", "0") != "1":
            return False
        vor = self._es_praefix() + "/devices/"
        thema = str(getattr(nachricht, "topic", ""))
        if not thema.startswith(vor):
            return False
        teile = thema[len(vor):].split("/")
        jetzt = time.time()
        if len(teile) != 2 or not gem.ES_KENNUNG.match(teile[0]) or not gem.ES_RAUM.match(teile[1]) \
                or bool(getattr(nachricht, "retain", False)):
            with self.sperre:
                self.es["verworfen"] += 1
            return True
        kennung_es, raum = teile
        try:
            daten = json.loads(bytes(nachricht.payload or b"").decode("utf-8", "replace"))
            rssi = int(round(float(daten.get("rssi"))))
        except (ValueError, TypeError, AttributeError):
            with self.sperre:
                self.es["verworfen"] += 1
            return True
        if rssi < -120 or rssi > 0:
            with self.sperre:
                self.es["verworfen"] += 1
            return True
        zweig = dict(gem.es_zuordnung_lesen(self.cfg.get("espresense_zuordnung", ""))).get(kennung_es, kennung_es)
        kennung = self._kennung_zum_zweig(zweig)
        with self.sperre:
            self.es["meldungen"] += 1
            self.es["letzte"] = jetzt
            if raum in self.es["empfaenger"] or len(self.es["empfaenger"]) < 40:
                self.es["empfaenger"][raum] = jetzt
            if not kennung:
                if kennung_es in self.es["unbekannt"] or len(self.es["unbekannt"]) < 20:
                    self.es["unbekannt"][kennung_es] = jetzt
                return True
            self.raumdaten.setdefault(kennung, {})[raum] = (jetzt, rssi)
        return True

    def _es_abbild(self):
        """Die Lage fuer die Pruefzeile im Reiter Test - Zahlen und Namen, nie eine MAC."""
        if self.cfg.get("espresense", "0") != "1":
            return {"an": 0}
        jetzt = time.time()
        with self.sperre:
            return {
                "an": 1,
                "praefix": self._es_praefix(),
                "meldungen": self.es["meldungen"],
                "verworfen": self.es["verworfen"],
                "alter": int(jetzt - self.es["letzte"]) if self.es["letzte"] else -1,
                "empfaenger": {r: int(jetzt - z) for r, z in sorted(self.es["empfaenger"].items())},
                "unbekannt": sorted(self.es["unbekannt"])[:20],
            }

    # -- Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026) ------

    def abonnieren(self, client):
        """Die Abos nach jeder Anmeldung: Raumzuordnung und/oder WiFi-Scanner.
        Ein gemeinsamer Empfaenger verteilt die Nachrichten."""
        if self._zahl("raum", 0) == 1:
            self.raum_abonnieren(client)
            if self.cfg.get("espresense", "0") == "1":
                client.subscribe(self._es_praefix() + "/devices/+/+", qos=0)
                log.info("ESPresense-Empfaenger: abonniert %s/devices/+/+", self._es_praefix())
        if self.cfg.get("wlan_kopplung", "0") == "1":
            client.subscribe(gem.WLAN_PRAEFIX + "/#", qos=0)
            log.info("Anwesenheit mit dem WLAN-Scanner: abonniert %s/#", gem.WLAN_PRAEFIX)
        client.on_message = self.nachricht

    def nachricht(self, c, u, nachricht):
        try:
            if self.wlan_nachricht(nachricht):
                return
        except Exception as fehler:      # noqa: BLE001
            log.warning("Nachricht des WLAN-Scanners nicht auswertbar: %s", fehler)
            return
        try:
            if self.es_nachricht(nachricht):
                return
        except Exception as fehler:      # noqa: BLE001
            log.warning("Nachricht eines ESPresense-Empfaengers nicht auswertbar: %s", fehler)
            return
        self.raum_nachricht(c, u, nachricht)

    def wlan_nachricht(self, nachricht):
        """Eine Nachricht unter wifi_ng/ merken. Rueckgabe: war es eine?

        Das Lebenszeichen status/ts und status/ok zaehlen nur, wenn sie NICHT
        zurueckbehalten ankamen: ein Abo bekommt beim Anmelden jeden
        behaltenen Wert und haelt ihn sonst fuer laufenden Verkehr (Regeln/07;
        der WiFi-Scanner sandte status/* bis 3.2.3 retained - ein Altwert im
        Broker saehe sonst wie ein lebender Scanner aus).
        """
        praefix = gem.WLAN_PRAEFIX + "/"
        thema = str(getattr(nachricht, "topic", ""))
        if not thema.startswith(praefix):
            return False
        rest = thema[len(praefix):]
        try:
            wert = bytes(nachricht.payload or b"").decode("utf-8", "replace").strip()
        except (TypeError, ValueError):
            wert = ""
        behalten = bool(getattr(nachricht, "retain", False))
        with self.wlan_sperre:
            if rest == "status/ts":
                if not behalten:
                    self.wlan["ts_empfang"] = time.monotonic()
                    try:
                        self.wlan["ts"] = int(float(wert))
                    except ValueError:
                        self.wlan["ts"] = 0
            elif rest == "status/ok":
                if not behalten:
                    self.wlan["ok"] = wert[:8]
            elif rest == "status/interval":
                try:
                    self.wlan["intervall"] = int(float(wert))
                except ValueError:
                    pass
            elif re.fullmatch(r"[A-Za-z0-9_-]{1,40}", rest):
                if wert == "":
                    self.wlan["personen"].pop(rest, None)
                elif rest in self.wlan["personen"] or len(self.wlan["personen"]) < 200:
                    self.wlan["personen"][rest] = wert[:8]
        return True

    @staticmethod
    def _person_ble(p):
        """1.3.33: die BLE-Aussage einer Person: 1 da, 0 weg, None ohne Aussage (ein Tag in Karenz oder taub)."""
        if p["present"]:
            return 1
        return None if (p.get("offen") or p.get("ohne")) else 0

    @staticmethod
    def _ble_name(p):
        """1.3.38 (K13): wie die BLE-Quelle in person/<P>/quelle heisst - "empfaenger", wenn die Person nur ueber
        Raum-Empfaenger anwesend ist (Schalter raum_anwesenheit), sonst "ble" wie bisher."""
        return "empfaenger" if (p and p.get("empfaenger") and not p.get("eigen")) else "ble"

    def wlan_zusammenfuehren(self, personen, erzwingen):
        """person/<P>/anwesend_gesamt und person/<P>/quelle je Zuordnung.

        Nur bei eingeschalteter Kopplung (ab Werk aus). Schweigt der
        WiFi-Scanner (kein frisches Lebenszeichen, status/ok nicht 1, MQTT
        aus), hat er keine Aussage - dann zaehlt nur BLE, und die Lage steht im
        Abbild fuer den Reiter Test.
        """
        if self.cfg.get("wlan_kopplung", "0") != "1":
            # V10 (Gruppe 13): anwesend_gesamt und quelle kommen IMMER - ohne Kopplung ist es die
            # BLE-Anwesenheit (quelle "ble"). Wer die Kopplung spaeter einschaltet, verdrahtet nichts um.
            self.wlan_lage = {"an": 0}
            for person in sorted(personen):
                ble_wert = self._person_ble(personen[person])
                if ble_wert is None and personen[person].get("offen"):
                    continue     # 1.3.33: noch in der Karenz
                gesamt, quelle = gem.anwesenheit_gesamt(ble_wert, None, self._ble_name(personen[person]))
                self._senden("person/{0}/anwesend_gesamt".format(person), gesamt, erzwingen)
                self._senden("person/{0}/quelle".format(person), quelle, erzwingen)
            return
        zuordnung = gem.wlan_zuordnung_lesen(self.cfg.get("wlan_zuordnung", ""))
        # V10: Personen ohne Paar in der Zuordnung zaehlen mit, nur ueber BLE.
        mit_paar = {pn for _wn, pn in zuordnung}
        zuordnung = list(zuordnung) + [(None, pn) for pn in sorted(personen) if pn not in mit_paar]
        with self.wlan_sperre:
            empfang = self.wlan["ts_empfang"]
            ok = self.wlan["ok"]
            takt = self.wlan["intervall"]
            werte = dict(self.wlan["personen"])
        frist = gem.wlan_frist(takt)
        alter = int(time.monotonic() - empfang) if empfang else -1
        if self.cfg.get("mqtt", "1") != "1":
            grund = "mqtt"
        elif not empfang:
            grund = "nie"
        elif alter > frist:
            grund = "alt"
        elif ok != "1":
            grund = "ok"
        else:
            grund = ""
        frisch = grund == ""
        if frisch != bool(self.wlan_lage.get("frisch")) or self.wlan_lage.get("an") != 1:
            if frisch:
                log.info("Anwesenheit mit dem WLAN-Scanner: er meldet sich - beide Quellen zaehlen.")
            else:
                log.warning("Anwesenheit mit dem WLAN-Scanner: er schweigt (%s) - es zaehlt "
                            "nur BLE.", {"mqtt": "MQTT ist aus",
                                         "nie": "noch kein Lebenszeichen wifi_ng/status/ts",
                                         "alt": "Lebenszeichen aelter als %d s" % frist,
                                         "ok": "wifi_ng/status/ok ist nicht 1"}.get(grund, grund))
        lage = {}
        for wlan_name, person in zuordnung:
            ble = personen.get(person)
            ble_wert = self._person_ble(ble) if ble is not None else None
            if ble_wert is None and ble is not None and ble.get("offen"):
                continue     # 1.3.33: noch in der Karenz
            roh = werte.get(wlan_name) if (frisch and wlan_name is not None) else None
            wlan_wert = 1 if roh == "1" else (0 if roh == "0" else None)
            gesamt, quelle = gem.anwesenheit_gesamt(ble_wert, wlan_wert, self._ble_name(ble))
            self._senden("person/{0}/anwesend_gesamt".format(person), gesamt, erzwingen)
            self._senden("person/{0}/quelle".format(person), quelle, erzwingen)
            lage[person] = {"wlan_name": wlan_name, "ble": ble_wert, "wlan": wlan_wert,
                            "gesamt": gesamt, "quelle": quelle}
        self.wlan_lage = {"an": 1, "frisch": 1 if frisch else 0, "grund": grund,
                          "alter": alter, "frist": frist, "ok": ok, "intervall": takt,
                          "personen": lage}

    def _kennung_zum_zweig(self, zweig):
        for tag in self.tags:
            if self._zweig(tag) == zweig:
                return tag["kennung"]
        return ""

    # -- HTTP ---------------------------------------------------------------

    def _eingangsname(self, tag, zweig):
        """Name des virtuellen Eingangs am Miniserver.

        Ohne Alias bleibt es bei der Schreibweise der Originalfassung
        (<Kennung>BLE_AA_BB_CC_DD_EE_FF) - bestehende Loxone-Konfigurationen
        laufen damit weiter. Mit Alias tritt der Alias an die Stelle der MAC.
        """
        kennung = (self.cfg.get("loxberry_id") or "").strip()
        alias = (tag.get("opt") or {}).get("alias", "").strip()
        if alias or tag["art"] != "mac":
            return "{0}BLE_{1}".format(kennung, gem.thema_saeubern(alias) or zweig)
        return "{0}BLE_{1}".format(kennung, tag["kennung"].replace(":", "_"))

    def an_miniserver(self, tag, zweig, anwesend, rssi, stufe, alter, eintrag):
        """Virtuelle Eingaenge setzen - der Weg der Originalfassung.

        Der MQTT-Weg traegt dieselben Werte wie dieser: bis 1.2.10 kam ueber
        HTTP nur `present` an, ueber MQTT fuenf Werte. Ein Plugin, dessen
        einer Weg weniger enthaelt als der andere, macht die Umstellung
        unmoeglich - und zwar unauffaellig, denn es kommen ja Werte an.
        """
        basis = self._eingangsname(tag, zweig)
        zeitstempel = int(eintrag["zeit"]) if (eintrag and eintrag.get("zeit")) else 0
        werte = {
            basis: anwesend,
            basis + "_RSSI": rssi if rssi is not None else -255,
            basis + "_LEVEL": stufe,
            basis + "_LASTSEEN": int(alter) if alter is not None else -1,
            basis + "_TS": zeitstempel,
        }
        for ms in self.ms:
            for name, wert in werte.items():
                self.push_soll[(ms["nr"], name)] = wert

    def push_arbeiter(self):
        """Hintergrundfaden: gleicht Soll und Ist am Miniserver ab.

        Es gibt keine Warteschlange mehr. Der Faden vergleicht Soll und Ist;
        ein Wert, der waehrend einer Sperre anfaellt, bleibt im Soll stehen
        und wird gesendet, sobald die Sperre ablaeuft. Bis 1.2.10 wurde er
        mit "continue" aus der Schlange geworfen und nie wiederholt: kam
        jemand in diesen 60 Sekunden nach Hause, erfuhr der Miniserver es
        NIE - erst der uebernaechste Wechsel kam wieder an.
        """
        while self.laeuft:
            time.sleep(1.0)
            if self.cfg.get("http_push", "0") != "1" or not self.ms:
                continue
            for ms in list(self.ms):
                # Seit 1.3.41 (G1): ohne gueltige Verbindungsart wird nichts gesendet; die Werte bleiben
                # im Soll (push_offen im Reiter Test), der Grund steht einmal je Lauf im Protokoll
                # (verbindung_melden()).
                if not isinstance(ms.get("tls"), bool):
                    continue
                if time.time() < self.push_sperre.get(ms["nr"], 0):
                    continue
                offen = [(k, v) for k, v in list(self.push_soll.items())
                         if k[0] == ms["nr"] and self.push_ist.get(k) != v]
                for schluessel, wert in offen[:20]:
                    if not self.laeuft:
                        return
                    ok, fehler, umgeleitet = http_push(ms, schluessel[1], wert)
                    if ok:
                        self.push_ist[schluessel] = wert
                        self.push_sperre.pop(ms["nr"], None)
                        self.umleitung_zuletzt = False
                        log.info("An %s gesendet: %s = %s",
                                 ms["name"], schluessel[1], wert)
                    else:
                        if umgeleitet:
                            # G4 (seit 1.3.41): die Umleitung auf https sagt, was zu tun ist - einmal je
                            # Lauf als eigene Zeile; die Zeile je Versuch darunter nennt nur den Code.
                            self.umleitung_zuletzt = True
                            if not self.umleitung_gemeldet:
                                log.error("%s", UMLEITUNG_TEXT)
                                self.umleitung_gemeldet = True
                        self.push_fehler += 1
                        self.push_sperre[ms["nr"]] = time.time() + 60
                        log.warning("An %s fehlgeschlagen: %s = %s (%s). Der Wert "
                                    "bleibt gemerkt und wird in 60 s erneut "
                                    "versucht.", ms["name"], schluessel[1], wert, fehler)
                        break

    # -- Verlauf ------------------------------------------------------------

    def verlauf_schreiben(self, jetzt_w, tag, zweig, ereignis, rssi):
        """Kommen und Gehen mitschreiben.

        Die Datei liegt unter <datadir>, NICHT auf der Ramdisk: sie soll
        einen Neustart ueberdauern. Ohne sie kann niemand beantworten, ob
        die eingestellte Zeit "Abwesend nach" richtig ist - und genau das
        ist die Frage, die jeder nach einer Woche hat.
        """
        if self._zahl("ereignisse", 1) != 1:
            return
        zeile = "{0};{1};{2};{3};{4}\n".format(
            int(jetzt_w), zweig,
            re.sub(r"[;\r\n]", " ", tag.get("name", "")),
            ereignis, rssi if rssi is not None else "")
        try:
            os.makedirs(os.path.dirname(gem.VERLAUF_FILE), exist_ok=True)
            neu = not os.path.exists(gem.VERLAUF_FILE)
            with open(gem.VERLAUF_FILE, "a", encoding="utf-8") as fh:
                if neu:
                    fh.write("zeit;zweig;name;ereignis;rssi\n")
                fh.write(zeile)
            # 0640 bei JEDEM Schreiben, nicht nur beim Anlegen (seit 1.3.20,
            # Pruefung 29.09.2026, B10): am Geraet stand verlauf.csv auf 0664,
            # und jedes Update trug den Modus weiter - Namen und
            # Ankunftszeiten der Hausbewohner fuer jeden lokalen Benutzer.
            try:
                if (os.stat(gem.VERLAUF_FILE).st_mode & 0o777) != 0o640:
                    os.chmod(gem.VERLAUF_FILE, 0o640)
            except OSError:
                pass
            self.ereignisse_gesamt += 1
        except OSError as fehler:
            log.warning("Verlauf nicht schreibbar: %s", fehler)
        log.info("%s: %s (%s dBm)", tag.get("name") or tag["kennung"], ereignis,
                 rssi if rssi is not None else "-")

    def verlauf_kappen(self):
        """Den Verlauf auf die eingestellte Zahl Tage kuerzen."""
        tage = max(1, self._zahl("ereignisse_tage", 7))
        grenze = time.time() - tage * 86400
        try:
            if not os.path.isfile(gem.VERLAUF_FILE):
                return
            with open(gem.VERLAUF_FILE, "r", encoding="utf-8", errors="replace") as fh:
                zeilen = fh.read().splitlines()
        except OSError:
            return
        kopf = zeilen[0] if zeilen and zeilen[0].startswith("zeit;") else "zeit;zweig;name;ereignis;rssi"
        rest = []
        for z in zeilen:
            if z.startswith("zeit;") or not z.strip():
                continue
            try:
                if int(z.split(";", 1)[0]) >= grenze:
                    rest.append(z)
            except (ValueError, IndexError):
                continue
        rest = rest[-20000:]
        if len(rest) == max(0, len(zeilen) - 1):
            return
        try:
            temp = gem.VERLAUF_FILE + ".tmp"
            # Rechte vor dem Inhalt, 0640 (seit 1.3.20, B10).
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
            os.chmod(temp, 0o640)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(kopf + "\n")
                fh.write("\n".join(rest) + ("\n" if rest else ""))
            os.replace(temp, gem.VERLAUF_FILE)
        except OSError:
            pass

    # -- Zustandsdatei ------------------------------------------------------

    def zustand_schreiben(self, uebersicht, anwesend_gesamt, aktive, personen):
        # Der Stoerungstext steht im Abbild, damit die Oberflaeche ihn zeigen
        # kann. Ueber MQTT genuegen server/ok und server/adapter_ok.
        """Zustandsdatei fuer die Oberflaeche.

        Rechte 0640: darin stehen die Namen der ueberwachten Personen und
        ihre Sichtbarkeit. Bis 1.2.10 stand hier 0644, waehrend
        preupgrade.sh dieselben Daten ausdruecklich mit 0600 sicherte -
        entweder ist die Begruendung dort falsch oder waren diese Rechte es.
        """
        with self.sperre:
            sichtbar = []
            for mac, w in sorted(self.gesehen.items(),
                                 key=lambda p: -((p[1].get("rssi_avg") if p[1].get("rssi_avg") is not None
                                                  else p[1].get("rssi")) or -255)):
                sichtbar.append({
                    "mac": mac,
                    "rssi": w.get("rssi"),
                    "rssi_avg": w.get("rssi_avg"),
                    "name": w.get("name", ""),
                    "seit": int(time.monotonic() - w.get("mono", time.monotonic())),
                    "zuletzt": int(w.get("zeit", 0)),
                    "adresstyp": gem.adresstyp_deuten(mac, w.get("adresstyp", "")),
                    "messungen": len(w.get("messungen", [])),
                    "beaconart": bl_beacon.beschriftung(w.get("beacon")),
                    "beaconkennung": (w.get("beacon") or {}).get("kennung", ""),
                    "sensor": (w.get("beacon") or {}).get("werte", {}),
                    "gekoppelt": bool(w.get("paired") or w.get("trusted")),
                })
            sichtbar = sichtbar[:120]
            testwerte = list(self.testwerte)
            testmodus = [{"kennung": k, "bis": int(b)} for k, b in sorted(self.testmodus.items())
                         if b > time.time()]
            kal = None
            if self.kalibrierung:
                kal = {"kennung": self.kalibrierung["kennung"],
                       "bis": int(self.kalibrierung["bis"]),
                       "anzahl": len(self.kalibrierung["werte"]),
                       "ergebnis": self.kalibrierung.get("ergebnis")}

        daten = {
            "zeit": int(time.time()),
            "gestartet": int(self.startzeit),
            "version": gem.VERSION,
            "scanner": self.scanner,
            "adapter": self.cfg.get("adapter", "hci0"),
            "betriebsart": self.betriebsart(),
            "adapter_ok": 1 if self.adapter_ok else 0,
            "stoerung": self.stoerung,
            "letzte_sichtung": int(self.letzte_sichtung_zeit),
            "suchfilter": self.suchfilter,
            "anwesend": anwesend_gesamt,
            "aktiv": aktive,
            "tags_gesamt": len(self.tags),
            "mqtt_verbunden": 1 if self.mqtt.verbunden else 0,
            "mqtt_gesendet": self.mqtt.gesendet,
            "mqtt_verluste": self.mqtt.verluste,
            "mqtt_letzter_erfolg": self.mqtt.letzter_erfolg,
            "push_offen": sum(1 for k, v in self.push_soll.items()
                              if self.push_ist.get(k) != v),
            "push_fehler": self.push_fehler,
            # Seit 1.3.41 (Punkt G): womit der HTTP-Weg wirklich sendet - der Reiter Test haelt das gegen die
            # Einstellung (Wirkung, nicht Rueckgabewert); umleitung: der letzte Versuch wurde auf https
            # umgeleitet. Keine Zugangsdaten.
            "tls_wahl": self.cfg.get("tls", "auto"),
            "ms_verbindung": [{"nr": m["nr"], "tls": m.get("tls"), "port": m["port"]} for m in self.ms],
            "umleitung": 1 if self.umleitung_zuletzt else 0,
            "ereignisse": self.ereignisse_gesamt,
            "themen": sorted(self.veroeffentlicht),
            "tags": uebersicht,
            "personen": {k: {"present": v["present"], "ts": v["ts"],
                             "namen": v["namen"]} for k, v in personen.items()},
            "sichtbar": sichtbar,
            "testwerte": testwerte,
            # V11 (Gruppe 13): welcher Tag laeuft im Testmodus und bis wann (Restzeit im Reiter Test).
            "testmodus": testmodus,
            # V1/V6 (Gruppe 13): Lage fuer den Reiter Test - IRK-Weg und Haus-Themen
            "irk": {"an": 1 if self._zahl("irk_aufloesen", 0) == 1 else 0, "weg": gem.aes_weg(),
                    "namen": sorted(self.irk)},
            # Gruppe 33: wie viele Bind-Keys der Dienst geladen hat (Zahl, nie MAC oder Schluessel) und die Frist
            "bindkeys": {"anzahl": len(self.bindkeys), "weg": gem.aes_weg(),
                         "frist": min(21600, max(300, self._zahl("messwert_frist", 1800)))},
            "haus": {"themen": sorted(self.haus_soll), "eigen": sorted(self.haus_eigen),
                     "zaehler": self.haus_zaehler},
            # 1.3.45: haus/klima je Thermometer - Lage fuer die Pruefzeile im Reiter Test
            "klima": self.klima_abbild(),
            "zaehler": self.zaehler,
            "kalibrierung": kal,
            # Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026):
            # die Lage fuer die Pruefzeile im Reiter Test.
            "wlan": self.wlan_lage,
            # ESPresense-Empfaenger (1.3.36): Lage fuer die Pruefzeile im Reiter Test.
            "espresense": self._es_abbild(),
            # Personen und Raeume (1.3.36): die Raeume mit eigenen summary/raum/<R>/... (Reiter Einbindung) und der
            # Raum je Person - leer, solange die Einstellung aus ist. Raumnamen sind Themennamen, nie eine MAC.
            "haus_bereiche": list(_haus_bereiche().HB_BEREICHE),   # 1.3.50
            "raeume": sorted(self.raeume_bekannt),
            "person_raum": {n: r for n, (r, _s) in sorted(self.person_raum.items())},
        }
        praefix_haus_melden(self.praefix)   # 1.3.50: im gemeinsamen Bereich? melden, nicht anhalten
        try:
            temp = gem.STATUS_FILE + ".tmp"
            # Rechte VOR dem Inhalt: sonst steht die Datei fuer die Dauer des
            # Schreibens mit den Vorgaben der umask da.
            merker = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
            with os.fdopen(merker, "w", encoding="utf-8") as fh:
                json.dump(daten, fh, ensure_ascii=False)
            os.replace(temp, gem.STATUS_FILE)
        except (OSError, TypeError, ValueError) as fehler:
            log.warning("Zustandsdatei nicht schreibbar: %s", fehler)

    def stoerung_melden(self, grund):
        """Eine Stoerung sichtbar machen, ohne Werte zu erfinden.

        WARUM ES DAS BRAUCHT: bis 1.3.11 schwieg der Dienst vollstaendig,
        solange er BlueZ nicht erreichte. verbinden_mit_geduld() versuchte es
        alle 30 Sekunden, und die Hauptschleife - und damit auswerten() und
        zustand_schreiben() - wurde nie erreicht. Am 13.09.2026 am Geraet
        gemessen: nach 34 Sekunden Laufzeit gab es KEIN Abbild, und damit
        stand in der Selbstpruefung bei jeder Zeile, die das Abbild braucht,
        ein Strich. Die Oberflaeche konnte "laeuft, ist aber blind" nicht von
        "laeuft nicht" unterscheiden, und am Miniserver kam gar nichts an.

        Gemeldet wird NUR das Kennzeichen, nicht der Wert: eine Stoerung darf
        die zuletzt gemessenen Werte nicht ueberschreiben, sonst hiesse ein
        unerreichbares BlueZ "alle abwesend".
        """
        neu = self.adapter_ok
        self.adapter_ok = False
        self.stoerung = str(grund)
        ansage_lage("ausfall", True, "", 300)     # nur der Ausfall des Scanners, nie Ankunft oder Anwesenheit
        self._senden("server/ok", 0, erzwingen=True, abstand=30, wechsel=neu)
        self._senden("server/adapter_ok", 0, erzwingen=True, abstand=30, wechsel=neu)
        self._senden("server/ts", int(time.time()), erzwingen=True, abstand=30)
        # Gruppe 13: das Lebenszeichen laeuft weiter - "Adapter blind" meldet server/ok, nicht
        # das Ausbleiben von status/zaehler.
        self.lebenszeichen()
        aktive = sum(1 for t in self.tags if t.get("aktiv") == "1")
        anwesend = sum(1 for z in self.letzte_uebersicht if z.get("anwesend"))
        self.zustand_schreiben(self.letzte_uebersicht, anwesend, aktive,
                               self.letzte_personen)

    # -- Steuerdatei --------------------------------------------------------

    def steuerdatei_lesen(self):
        """Auftraege der Oberflaeche entgegennehmen, ohne Neustart.

        Die Oberflaeche kann den Dienst nur ueber die Konfigurationsdatei
        erreichen - und deren Aenderung loest einen Neustart aus. Fuer
        Testmodus und Kalibrierung ist das gerade nicht erwuenscht. Deshalb
        eine kurzlebige Steuerdatei auf der Ramdisk.
        """
        try:
            if not os.path.isfile(gem.STEUER_FILE):
                return
            with open(gem.STEUER_FILE, "r", encoding="utf-8") as fh:
                auftrag = json.load(fh)
            os.unlink(gem.STEUER_FILE)
        except (OSError, ValueError):
            return
        if not isinstance(auftrag, dict):
            return
        art = str(auftrag.get("art", ""))
        kennung = str(auftrag.get("kennung", ""))
        # NEU IN 1.3.19 (Muster 5 der Nachlese): ein Auftrag gilt 60 Sekunden.
        # Bis 1.3.18 nahm der Dienst auch einen Stunden alten an - die
        # Oberflaeche reihte ihn ohne laufenden Dienst ein, und der naechste
        # Start fuhr den Testmodus ungefragt hoch (in WSL gemessen,
        # Pruefung-BLE-Scanner-1.3.19, Fall S1). bl_steuern() schreibt den
        # Zeitpunkt seit jeher mit. Aus der Zukunft gelten 300 s Vorlauf.
        try:
            zeit = int(auftrag.get("zeit"))
        except (TypeError, ValueError):
            zeit = None
        jetzt = time.time()
        if zeit is None or jetzt - zeit > 60 or zeit - jetzt > 300:
            log.warning("Auftrag der Oberfläche verworfen (%s, %s) - er ist zu alt "
                        "oder ohne Zeitpunkt.", art or "?",
                        "ohne Zeitpunkt" if zeit is None else "%d s" % int(jetzt - zeit))
            return
        if art == "testmodus" and kennung:
            dauer = min(300, max(10, int(auftrag.get("dauer", 60) or 60)))
            with self.sperre:
                self.testmodus[kennung] = time.time() + dauer
                self.testwerte = []
            log.info("Testmodus für %s, %d Sekunden", kennung, dauer)
        elif art == "kalibrierung" and kennung:
            dauer = min(60, max(5, int(auftrag.get("dauer", 10) or 10)))
            with self.sperre:
                self.kalibrierung = {"kennung": kennung,
                                     "mac": self._mac_der_kennung(kennung),
                                     "bis": time.time() + dauer,
                                     "werte": [], "ergebnis": None}
            log.info("Kalibrierung für %s, %d Sekunden", kennung, dauer)
        elif art == "batterie":
            self.batterie_zuletzt = ""
            self.batterie_erledigt = set()
            # F4 (Gruppe 13): bis 1.3.27 pruefte batterie_runde() danach weiter die Sollzeit - zwischen
            # 00:00 und batterie_uhrzeit tat "Batterie sofort" nichts, die Oberflaeche meldete trotzdem
            # "angefordert". Jetzt ueberspringt der Lauf die Sollzeit einmal.
            self.batterie_sofort = True
            log.info("Batterielauf von Hand angefordert")

    def kalibrierung_pruefen(self):
        with self.sperre:
            if not self.kalibrierung or self.kalibrierung.get("ergebnis") is not None:
                return
            if time.time() < self.kalibrierung["bis"]:
                return
            werte = self.kalibrierung["werte"]
            self.kalibrierung["ergebnis"] = int(gem.median(werte)) if werte else None
        log.info("Kalibrierung beendet: %d Messungen, Median %s",
                 len(werte), self.kalibrierung["ergebnis"])
        # E5 (Gruppe 13): das Ergebnis einmal als <Tag>/kalibrierung (dBm, -255 ohne Messung), nie
        # retained - sonst bliebe das Ergebnis eines Loxone-Befehls unsichtbar.
        kennung = self.kalibrierung["kennung"]
        for tag in self.tags:
            if tag["kennung"] == kennung and tag.get("aktiv") == "1":
                erg = self.kalibrierung["ergebnis"]
                self._senden("{0}/kalibrierung".format(self._zweig(tag)),
                             erg if erg is not None else -255, erzwingen=True)
                break

    # -- Neu verbinden (seit 1.3.20) ----------------------------------------
    #
    # BlueZ.verbinden() legt die Stellvertreter fuer Adapter und Eigenschaften
    # einmal an, und dbus-python bindet sie an den EINDEUTIGEN Namen des
    # damaligen Besitzers von org.bluez. Startet bluetoothd neu (systemctl
    # restart bluetooth, bluez-Update, Absturz), bekommt org.bluez einen neuen
    # Besitzer, und dieselben Stellvertreter laufen ins Leere: sucht() lieferte
    # None, suche_starten() und aus_und_an() scheiterten - dauerhaft, bis der
    # Prozess neu startete. Der Wachhund schaltete alle 300 s ohne Wirkung den
    # Adapter aus und an (an einer bluez-Attrappe auf eigenem D-Bus gemessen,
    # Pruefung 29.09.2026, C6). Jetzt: bei jedem BlueZFehlt aus Wachhund und
    # Suchstart zuerst neu verbinden, und im Signalbetrieb auf NameOwnerChanged
    # fuer org.bluez hoeren.

    def bluez_neu_verbinden(self, anlass):
        """Stellvertreter neu anlegen, Adapter einschalten, Suche starten.

        Hoechstens alle 10 s - ein bluetoothd, der gerade erst hochkommt,
        fuehrt den Adapter noch nicht; dann versucht es der naechste
        Durchlauf. Rueckgabe: True, wenn die Suche danach laeuft.
        """
        if self.bluez is None:
            return False
        jetzt = time.monotonic()
        if jetzt - self.letzte_neuverbindung < 10:
            return False
        self.letzte_neuverbindung = jetzt
        try:
            self.bluez.verbinden()
            self.bluez.einschalten()
            self.suchfilter = self.bluez.suche_starten(self._zahl("discovery_rssi", 0))
        except gem.BlueZFehlt as fehler:
            log.error("BlueZ ist nach %s nicht wieder zu erreichen: %s", anlass, fehler)
            self.bluez_fehler = str(fehler)
            return False
        self.bluez_fehler = ""
        log.info("Verbindung zu BlueZ neu aufgebaut (%s) - die Suche laeuft wieder.", anlass)
        self.wachhund_stufe = 0
        return True

    def _suche_starten(self, anlass):
        """suche_starten() - scheitert es, einmal neu verbinden und erneut."""
        try:
            self.suchfilter = self.bluez.suche_starten(self._zahl("discovery_rssi", 0))
            return True
        except gem.BlueZFehlt as fehler:
            log.error("%s", fehler)
        self.letzte_neuverbindung = 0.0
        return self.bluez_neu_verbinden(anlass)

    # -- Wachhund -----------------------------------------------------------

    def wachhund(self):
        """Merkt, wenn gar nichts mehr ankommt, und belebt den Adapter.

        Lebenszeichen ist die Sichtung IRGENDEINES Geraetes, nicht die eines
        Tags: ein Tag darf legitim eine Woche weg sein. In einer Wohngegend
        ist irgendetwas im Sekundentakt zu hoeren.

        Fail safe: solange nichts Belastbares vorliegt (keine Antwort von
        BlueZ, noch keine einzige Sichtung seit dem Start), wird NICHT
        eingegriffen. Ein Waechter, der im Zweifel zuschlaegt, ist schlimmer
        als keiner.
        """
        if self._zahl("wachhund", 1) != 1 or self.bluez is None:
            return
        stille = max(60, self._zahl("wachhund_stille", 300))

        # Stufe 0 (seit 1.3.20): laesst sich die Frage gar nicht stellen, zeigen
        # die Stellvertreter meist auf einen alten Besitzer von org.bluez. Neu
        # verbinden greift nicht in den Adapter ein - es schaltet ihn nur ein,
        # falls er aus ist, und startet die Suche, falls sie steht.
        sucht = self.bluez.sucht()
        if sucht is None:
            if not self.bluez_neu_verbinden("die Suche liess sich nicht abfragen"):
                self.stoerung_melden(self.bluez_fehler or "BlueZ antwortet nicht")
            return

        # Stufe 1: hat ein anderes Programm die Suche beendet?
        if sucht is False:
            log.warning("Die Suche steht - sie wird neu gestartet. (Ein anderes "
                        "Programm kann sie beendet haben; BlueZ laesst nur eine "
                        "Suche gleichzeitig zu.)")
            if not self._suche_starten("die Suche stand"):
                self.stoerung_melden(self.bluez_fehler or "BlueZ antwortet nicht")
            return

        if self.letzte_sichtung_mono is None:
            # Noch nie etwas gehoert. Erst nach der doppelten Stille-Zeit ab
            # dem Start ist das ein Befund - vorher ist es ein leerer Anfang.
            if time.monotonic() - (self.startzeit_mono) < 2 * stille:
                return
            leer = 2 * stille
        else:
            leer = time.monotonic() - self.letzte_sichtung_mono
        if leer < stille:
            return

        # Bremse: nicht im Minutentakt nachsetzen und das Protokoll fluten.
        if time.time() - self.letzte_wiederbelebung < max(300, stille):
            return
        self.letzte_wiederbelebung = time.time()
        self.adapter_ok = False
        self.wachhund_stufe += 1

        if self.wachhund_stufe == 1:
            log.warning("Seit %d Sekunden kein einziges Advertisement. Die Suche "
                        "wird angehalten und neu gestartet.", int(leer))
            self.bluez.suche_beenden()
            time.sleep(1.0)
            self._suche_starten("die Suche liess sich nicht neu starten")
            return

        log.warning("Seit %d Sekunden kein einziges Advertisement, und der Neustart "
                    "der Suche hat nicht geholfen. Der Adapter wird aus- und wieder "
                    "eingeschaltet.", int(leer))
        try:
            self.bluez.aus_und_an()
            self.bluez.einschalten()
            self.suchfilter = self.bluez.suche_starten(self._zahl("discovery_rssi", 0))
        except gem.BlueZFehlt as fehler:
            log.error("%s", fehler)
            self.letzte_neuverbindung = 0.0
            if self.bluez_neu_verbinden("der Adapter liess sich nicht neu aufsetzen"):
                return
            # BERICHTIGT IN 1.3.20 (Entscheidung 2 vom 29.09.2026, Pruefung C11):
            # bis 1.3.19 stand hier, der Befehl braeuchte "eine sudo-Regel, also
            # eine systemweite Rechteaenderung". Das Plugin HAT eine eigene
            # sudo-Regel (fuer den Helfer "Bluetooth einschalten"), und
            # loxberry darf systemctl ueber lbdefaults ohnehin. Der Dienst ruft
            # den Befehl trotzdem nicht selbst: er startet einen Systemdienst,
            # den auch andere Programme benutzen - das entscheidet der Mensch.
            log.error("Hilft auch das nicht, hilft am Gerät: "
                      "sudo systemctl restart bluetooth. Der Dienst ruft diesen "
                      "Befehl nicht selbst auf: er startet bluetoothd für alle "
                      "Programme neu, und das entscheidet der Anwender.")

    # -- Batterie -----------------------------------------------------------

    def batterie_runde(self):
        """Einmal taeglich den Batteriestand verbindungsfaehiger Tags lesen.

        Ab Werk AUS, und je Tag einzeln einzuschalten (Zusatzangabe batt=1).
        Gruende, die in der Oberflaeche auch so stehen:

          * Der Scan steht still, solange verbunden wird.
          * Die meisten Beacons sind gar nicht verbindungsfaehig; ein
            Versuch laeuft dann in die Zeitgrenze. Das wird je Tag gemerkt
            und nicht taeglich wiederholt.
          * Manche Schluesselfinder PIEPEN beim Verbinden. Nachts.
        """
        if self._zahl("batterie", 0) != 1 or self.bluez is None:
            self.batterie_sofort = False
            return
        soll = str(self.cfg.get("batterie_uhrzeit", "04:00"))
        if not re.fullmatch(r"\d{1,2}:\d{2}", soll):
            soll = "04:00"
        jetzt = time.localtime()
        heute = time.strftime("%Y-%m-%d", jetzt)
        if self.batterie_zuletzt == heute:
            return
        stunde, minute = (int(x) for x in soll.split(":"))
        if (jetzt.tm_hour, jetzt.tm_min) < (stunde, minute) and not self.batterie_sofort:
            return

        # SEIT 1.3.20 JE DURCHLAUF NUR EIN TAG (Pruefung 29.09.2026, C14). Bis
        # 1.3.19 wurden bis zu zehn Tags in einem Zug verbunden, je Tag bis zu
        # 25 s Connect() (D-Bus-Vorgabe) und 12 s Warten - so lange standen
        # Auswertung, Herzschlag und Anwesenheit still. Jetzt kommt je
        # Durchlauf ein Tag dran, mit Zeitgrenze fuer Connect(); die uebrigen
        # folgen in den naechsten Durchlaeufen desselben Tages.
        if self.batterie_erledigt and self.batterie_erledigt_am != heute:
            self.batterie_erledigt = set()
        self.batterie_erledigt_am = heute
        kandidaten = []
        offen_heute = False
        for tag in self.tags:
            if tag.get("aktiv") != "1":
                continue
            if str((tag.get("opt") or {}).get("batt", "")) != "1":
                continue
            if tag["kennung"] in self.batterie_unmoeglich \
                    or tag["kennung"] in self.batterie_erledigt:
                continue
            offen_heute = True
            eintrag = self.eintrag_zum_tag(tag)
            # E1/B13 (Gruppe 13): Kandidat nur, wenn der Tag JETZT anwesend ist. Bis 1.3.27 genuegte ein
            # irgendwann gesehener Pfad - ein abwesender Tag lief in die Zeitgrenze und galt bis zum
            # naechsten Dienststart als "unmoeglich".
            if eintrag and eintrag.get("pfad") and self._zustand(tag["kennung"])["anwesend"] == 1:
                kandidaten.append((tag, eintrag["pfad"]))
        # B13 (Gruppe 13): der Tag gilt erst als erledigt, wenn jeder batt-Tag erledigt oder unmoeglich
        # ist (oder zehn dran waren) - bis Mitternacht wird je Durchlauf weiter geprueft. Bis 1.3.27
        # setzte schon EIN Durchlauf ohne Kandidaten den Tag fuer alle auf erledigt.
        if not kandidaten or len(self.batterie_erledigt) >= 10:
            if not offen_heute or len(self.batterie_erledigt) >= 10:
                self.batterie_zuletzt = heute
                self.batterie_erledigt = set()
                self.batterie_sofort = False
            return
        self.batterie_sofort = False

        tag, pfad = kandidaten[0]
        self.batterie_erledigt.add(tag["kennung"])
        log.info("Batterielauf: %s (noch %d Tag(s) heute). Der Scan steht dabei kurz "
                 "still.", tag.get("name") or tag["kennung"], len(kandidaten) - 1)
        try:
            self.bluez.suche_beenden()
            time.sleep(0.5)
            prozent, meldung = self.bluez.batterie_lesen(pfad, zeitgrenze=10)
            zustand = self._zustand(tag["kennung"])
            if prozent is not None:
                zustand["batterie"] = int(prozent)
                zustand["batterie_zeit"] = time.time()
                log.info("%s: Batterie %d %%", tag.get("name") or tag["kennung"],
                         prozent)
            elif str(meldung).startswith(gem.KEIN_BATTERY_SERVICE):
                self.batterie_unmoeglich.add(tag["kennung"])
                log.info("%s: kein Batteriestand lesbar - wird nicht erneut "
                         "versucht. %s", tag.get("name") or tag["kennung"],
                         str(meldung)[len(gem.KEIN_BATTERY_SERVICE):])
            else:
                # E1 (Gruppe 13): Zeitgrenze/nicht erreichbar - nur fuer heute erledigt, morgen erneut.
                log.info("%s: Batteriestand heute nicht lesbar (%s) - morgen erneut.",
                         tag.get("name") or tag["kennung"], meldung)
        finally:
            if not self._suche_starten("dem Batterielauf"):
                log.error("Suche nach dem Batterielauf nicht wieder gestartet.")

    # -- Aufraeumen ---------------------------------------------------------

    def aufraeumen(self, geraete):
        """Fremde Geraete aus dem BlueZ-Zwischenspeicher werfen.

        BlueZ merkt sich jedes je gesehene Geraet; in einer Wohngegend sind
        das schnell hunderte, und GetManagedObjects wird entsprechend traege.

        VERSCHONT werden: konfigurierte Tags, alles, was in den letzten fuenf
        Minuten zu hoeren war - und seit 1.3.0 auch GEKOPPELTE, vertraute und
        verbundene Geraete. RemoveDevice loescht bei einem gekoppelten Geraet
        die Kopplung; bis 1.2.10 verlor eine fremde Bluetooth-Tastatur oder
        ein Lautsprecher sie dadurch dauerhaft und lautlos.
        """
        bekannt = {t["kennung"] for t in self.tags if t["art"] == "mac"}
        jetzt_m = time.monotonic()
        entfernt = 0
        geschont = 0
        for mac, werte in geraete.items():
            if mac in bekannt:
                continue
            if werte.get("paired") or werte.get("trusted") or werte.get("connected"):
                geschont += 1
                continue
            with self.sperre:
                eintrag = self.gesehen.get(mac)
                jung = eintrag and (jetzt_m - eintrag.get("mono", 0)) < 300
            if jung:
                continue
            if self.bluez.vergessen(werte["pfad"]):
                entfernt += 1
                with self.sperre:
                    self.gesehen.pop(mac, None)
        if entfernt or geschont:
            log.info("%d fremde Geräte aus dem BlueZ-Zwischenspeicher entfernt, "
                     "%d gekoppelte verschont", entfernt, geschont)

    def sichtungen_verfallen(self):
        """Alte Sichtungen vergessen, damit die Liste nicht unbegrenzt waechst.

        Konfigurierte Tags werden dabei NICHT vergessen. Bis 1.2.10 fielen
        auch sie nach zehn Minuten heraus, und last_seen sprang dann von 599
        auf -1 ("nie gesehen") - eine stille Falschaussage genau dort, wo der
        Wert erst interessant wird.

        1.3.33 (BL-3): auch iBeacon- und IRK-Tags. Bis 1.3.32 fiel ihre Sichtung nach zehn Minuten heraus: present=0 bei
        einer Tag-Frist bis 3600 s und last_seen=-1, last_seen_ts=0. Sie haben viele Eintraege (die Adresse wechselt);
        geschuetzt ist der neueste je Tag.
        """
        jetzt_m = time.monotonic()
        grenze = max(600, self._zahl("abwesenheit_nach", 30) * 10)
        geschuetzt = {t["kennung"] for t in self.tags if t["art"] == "mac"}
        geschuetzt |= {self._mac_der_kennung(t["kennung"]) for t in self.tags if t["art"] != "mac"}
        with self.sperre:
            for mac in [m for m, w in self.gesehen.items()
                        if m not in geschuetzt and jetzt_m - w.get("mono", 0) > grenze]:
                del self.gesehen[mac]

    # -- Betriebsart --------------------------------------------------------

    def betriebsart(self):
        art = str(self.cfg.get("betriebsart", "signal")).strip().lower()
        return art if art in ("signal", "abfrage") else "signal"

    def einlesen(self):
        """Geraete von BlueZ holen (Abfragebetrieb und Sicherungsabfrage)."""
        try:
            geraete = self.bluez.geraete()
        except gem.BlueZFehlt as fehler:
            log.error("%s", fehler)
            return None
        for mac, werte in geraete.items():
            # Kein RSSI heisst: BlueZ kennt das Geraet noch aus dem
            # Zwischenspeicher, empfaengt es aber gerade nicht.
            if werte.get("rssi") is not None:
                self.sichtung(mac, werte)
            else:
                with self.sperre:
                    e = self.gesehen.get(mac)
                    if e is not None:
                        e["pfad"] = werte.get("pfad", e.get("pfad", ""))
                        for merker in ("paired", "trusted", "connected"):
                            e[merker] = werte.get(merker, e.get(merker, False))
        self.sichtungen_verfallen()
        return geraete

    # -- Ablauf -------------------------------------------------------------

    def verbinden_mit_geduld(self):
        while self.laeuft:
            try:
                self.bluez.verbinden()
                self.bluez.einschalten()
                self.suchfilter = self.bluez.suche_starten(self._zahl("discovery_rssi", 0))
                log.info("Suche läuft auf %s (Filterstufe %d)",
                         self.cfg.get("adapter", "hci0"), self.suchfilter)
                if self.adapter_ok:     # ein Ausfall aus dem vorigen Dienstlauf ist vorbei; einen aus diesem meldet sichtung() zurueck
                    ansage_lage("ausfall", False)
                return True
            except gem.BlueZFehlt as fehler:
                log.error("%s", fehler)
                log.error("Neuer Versuch in 30 Sekunden.")
                # Die Stoerung wird gemeldet, BEVOR gewartet wird - sonst
                # erfaehrt niemand, dass der Dienst laeuft und nichts sieht.
                try:
                    self.stoerung_melden(str(fehler))
                except Exception as f2:      # noqa: BLE001
                    log.warning("Störung ließ sich nicht melden: %s", f2)
                for _ in range(30):
                    if not self.laeuft:
                        return False
                    time.sleep(1)
        return False

    def runde(self):
        """Ein Durchlauf: auswerten, melden, aufraeumen. Beide Betriebsarten."""
        self.steuerdatei_lesen()
        self.kalibrierung_pruefen()
        if self.adapter_ok:
            ansage_lage("ausfall", False)

        # bluetoothd wurde neu gestartet (NameOwnerChanged, seit 1.3.20).
        # Gelingt die Neuverbindung noch nicht, bleibt die Marke stehen, und
        # der naechste Durchlauf versucht es erneut.
        if self.bluez_neu.is_set():
            if self.bluez_neu_verbinden("einem Neustart von bluetoothd"):
                self.bluez_neu.clear()

        # Nach einer Neuverbindung zum Broker sind dessen retained-Werte
        # womoeglich weg. Dann muss ALLES neu gesendet werden.
        neu_verbunden = self.mqtt.neumeldung.is_set()
        if neu_verbunden:
            self.mqtt.neumeldung.clear()
            self.letzter_stand.clear()
            self.haus_stand.clear()
            log.info("MQTT neu verbunden - alle Zustände werden erneut gemeldet")

        vollmeldung = max(self.intervall, self._zahl("aktualisierung", 60))
        erzwingen = neu_verbunden or (time.time() - self.letzte_vollmeldung) >= vollmeldung
        # Nach einer Neuverbindung geht ALLES sofort hinaus, auch was sonst
        # nur im groben Takt gesendet wird (_senden, abstand).
        self.neumeldung_laeuft = neu_verbunden
        try:
            self.auswerten(erzwingen=erzwingen)
        finally:
            self.neumeldung_laeuft = False
        if erzwingen:
            self.letzte_vollmeldung = time.time()
            # Der HTTP-Weg bekommt die Vollmeldung ebenfalls: bis 1.2.10 lief
            # sie an ihm vorbei, weil _senden() dann "nicht geaendert" meldete.
            if self.cfg.get("http_push", "0") == "1":
                self.push_ist.clear()

        self.wachhund()
        self.batterie_runde()

        # Gescheitertes Abraeumen am Broker stuendlich erneut (seit 1.3.19).
        if self.aufraeumen_offen and self.mqtt.verbunden \
                and time.time() - self.aufraeumen_zeit >= 3600:
            self.mqtt_aufraeumen_anstossen()

        if time.time() - self.letztes_aufraeumen > 900:
            self.letztes_aufraeumen = time.time()
            try:
                self.aufraeumen(self.bluez.geraete())
            except gem.BlueZFehlt:
                pass
            self.verlauf_kappen()
            gem.log_kappen(LOG_DATEI, self._zahl("log_kappung_kb", 500))

        if self._mtime() != self.config_mtime:
            self.konfiguration_neu_einlesen()

    def konfiguration_neu_einlesen(self):
        """Konfiguration uebernehmen, ohne den Dienst neu zu starten.

        Bis 1.2.10 wurden `themenpraefix`, `adapter` und der MQTT-Schalter
        NICHT uebernommen - sie steckten in Objekten, die nur der
        Konstruktor setzte -, waehrend das Protokoll "wird neu eingelesen"
        schrieb. Jetzt wird jede Aenderung entweder uebernommen oder
        ausdruecklich als Neustart gemeldet.
        """
        self.config_mtime = self._mtime()
        alte_zweige = {self._zweig(t) for t in self.tags}
        alte_personen = self._personen_der_tags()
        alter_praefix = self.praefix
        alter_adapter = self.cfg.get("adapter", "hci0")
        altes_mqtt = self.cfg.get("mqtt", "1")
        alte_wlan = (self.cfg.get("wlan_kopplung", "0"), self.cfg.get("wlan_zuordnung", ""))
        alte_es = (self._zahl("raum", 0) == 1 and self.cfg.get("espresense", "0") == "1", self._es_praefix())
        alte_rp = self._zahl("raum", 0) == 1 and self.cfg.get("raum_personen", "0") == "1"
        alte_tls = self.cfg.get("tls", "auto")

        self.cfg, self.tags, _ = gem.konfiguration_lesen()
        self.ms = miniserver_liste(self.cfg.get("tls", "auto"))
        # Seit 1.3.41 (G2): eine geaenderte Verbindungsart wirkt sofort und steht im Protokoll.
        if self.cfg.get("tls", "auto") != alte_tls:
            log.info("Verbindung zum Miniserver geaendert: tls %s -> %s", alte_tls, self.cfg.get("tls", "auto"))
            self.verbindung_melden()
        self.letzter_stand.clear()
        self.push_ist.clear()
        self.intervall = max(2, self._zahl("intervall", 5))
        self.scanner = (self.cfg.get("scanner_name") or "").strip() or gem.rechnername()

        neue_zweige = {self._zweig(t) for t in self.tags}
        entfallen = alte_zweige - neue_zweige
        # F3 (Gruppe 13): auch der Zweig person/<P> einer entfallenen Person - sonst bliebe
        # anwesend_gesamt (V10) bzw. present retained auf dem letzten Wert stehen.
        # 1.3.38 (K4): steht die Person bei wlan_kopplung=1 noch in der wlan_zuordnung, sendet
        # wlan_zusammenfuehren() ihre anwesend_gesamt/quelle weiter - dann fallen nur die Themen aus BLE
        # (present, last_seen_ts, raum, raum_seit, ...), dieselbe Regel wie entfallen() in mqtt_aufraeumen().
        # Bis 1.3.37 ging der ganze Zweig, und anwesend_gesamt/quelle fehlten bis zur naechsten Aenderung.
        gekoppelt_wlan = set()
        if self.cfg.get("wlan_kopplung", "0") == "1":
            gekoppelt_wlan = {pn for _wn, pn in gem.wlan_zuordnung_lesen(self.cfg.get("wlan_zuordnung", ""))}
        for p in alte_personen - self._personen_der_tags():
            if p in gekoppelt_wlan:
                entfallen |= {t for t in self.veroeffentlicht if t.startswith("person/" + p + "/")
                              and t.split("/")[-1] not in ("anwesend_gesamt", "quelle")}
            else:
                entfallen.add("person/" + p)
        self.irk_laden()
        self.bindkey_laden()       # Gruppe 33: neuer Schluessel ohne Neustart
        # Auch abgehakte Tags: fuer sie wird nichts mehr gesendet, ihr
        # letzter Wert stuende sonst fuer immer retained im Broker.
        for t in self.tags:
            if t.get("aktiv") != "1":
                entfallen.add(self._zweig(t))
        if entfallen:
            self.themen_loeschen(entfallen)
        for kennung in [k for k in self.tagzustand
                        if k not in {t["kennung"] for t in self.tags}]:
            del self.tagzustand[kennung]

        neuer_praefix = self.cfg.get("themenpraefix") or "blescanner"
        if neuer_praefix != alter_praefix:
            # BERICHTIGT IN 1.3.19. Bis 1.3.18 wurde hier nur das Praefix der
            # MQTT-Huelle umgesetzt: der Letzte Wille blieb auf dem ALTEN
            # server/online, und online=1 ging auf dem neuen nie hinaus
            # (Regeln/07, Bedingung a; Fall X2). Jetzt wird die Verbindung mit
            # dem neuen Willen neu aufgebaut; die retained Themen des alten
            # Praefixes raeumt mqtt_aufraeumen() nach der Anmeldung ab.
            log.info("Themenpräfix geändert: %s -> %s. Die MQTT-Verbindung wird "
                     "neu aufgebaut; die Themen des alten Präfixes werden abgeräumt.",
                     alter_praefix, neuer_praefix)
            self.praefix = neuer_praefix
            self.veroeffentlicht.clear()
            self.altlast_erledigt = False
            self.entfallen_erledigt = False
            self.gesendet_um.clear()
            lief = self.mqtt.client is not None
            if lief:
                self.mqtt.stop()
                self.mqtt.client = None
            self.mqtt = self._mqtt_neu()
            if self.cfg.get("mqtt", "1") == "1":
                self.abo_datei_nachziehen()
            if lief and altes_mqtt == "1" and self.cfg.get("mqtt", "1") == "1":
                self.mqtt.start()
        if self.cfg.get("adapter", "hci0") != alter_adapter:
            log.info("Bluetooth-Adapter geändert: %s -> %s. Die Suche wird "
                     "umgehängt.", alter_adapter, self.cfg.get("adapter", "hci0"))
            try:
                self.bluez.suche_beenden()
            except Exception:      # noqa: BLE001
                pass
            self.bluez = gem.BlueZ(self.cfg.get("adapter", "hci0"))
            self.verbinden_mit_geduld()
        if self.cfg.get("mqtt", "1") != altes_mqtt:
            if self.cfg.get("mqtt", "1") == "1":
                log.info("MQTT wurde eingeschaltet - die Verbindung wird aufgebaut.")
                self.mqtt.start()
            else:
                log.info("MQTT wurde ausgeschaltet.")
                self.mqtt.stop()
                self.mqtt.client = None
        # Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026): Kopplung
        # oder Zuordnung geaendert - Abo nachziehen und entfallene Themen mit
        # Nachlesen abraeumen (mqtt_aufraeumen, "entfallen").
        neue_wlan = (self.cfg.get("wlan_kopplung", "0"), self.cfg.get("wlan_zuordnung", ""))
        if neue_wlan != alte_wlan:
            log.info("Anwesenheit mit dem WLAN-Scanner: Einstellung geaendert (%s).",
                     "an" if neue_wlan[0] == "1" else "aus")
            if neue_wlan[0] != "1":
                with self.wlan_sperre:
                    self.wlan = {"ts_empfang": 0.0, "ts": 0, "ok": "", "intervall": 0,
                                 "personen": {}}
                self.wlan_lage = {"an": 0}
            if neue_wlan[0] == "1" or self._zahl("raum", 0) == 1:
                self.mqtt.abo_rueckruf = self.abonnieren
            self.entfallen_erledigt = False
            if self.mqtt.client is not None and self.mqtt.verbunden:
                try:
                    if neue_wlan[0] == "1" and alte_wlan[0] != "1":
                        self.abonnieren(self.mqtt.client)
                    elif neue_wlan[0] != "1" and alte_wlan[0] == "1":
                        self.mqtt.client.unsubscribe(gem.WLAN_PRAEFIX + "/#")
                except Exception as fehler:      # noqa: BLE001
                    log.warning("MQTT-Abo des WLAN-Scanners nicht umgestellt: %s", fehler)
                self.mqtt_aufraeumen_anstossen()
        # Personen und Raeume (1.3.36): ausgeschaltet - die Themen mit Nachlesen abraeumen (mqtt_aufraeumen,
        # "entfallen"); eingeschaltet - frisch beginnen.
        neue_rp = self._zahl("raum", 0) == 1 and self.cfg.get("raum_personen", "0") == "1"
        if neue_rp != alte_rp:
            log.info("Personen und Raeume: Einstellung geaendert (%s).", "an" if neue_rp else "aus")
            self.person_raum = {}
            self.raeume_bekannt = set()
            if not neue_rp:
                self.entfallen_erledigt = False
                if self.mqtt.client is not None and self.mqtt.verbunden:
                    self.mqtt_aufraeumen_anstossen()
        # ESPresense (1.3.36): Schalter, Raumzuordnung oder Praefix geaendert - Abo nachziehen, Zaehler neu.
        neue_es = (self._zahl("raum", 0) == 1 and self.cfg.get("espresense", "0") == "1", self._es_praefix())
        if neue_es != alte_es:
            log.info("ESPresense-Empfaenger: Einstellung geaendert (%s, %s).",
                     "an" if neue_es[0] else "aus", neue_es[1])
            with self.sperre:
                self.es = {"meldungen": 0, "verworfen": 0, "letzte": 0.0, "empfaenger": {}, "unbekannt": {}}
            if neue_es[0]:
                self.mqtt.abo_rueckruf = self.abonnieren
            if self.mqtt.client is not None and self.mqtt.verbunden:
                try:
                    if alte_es[0]:
                        self.mqtt.client.unsubscribe(alte_es[1] + "/devices/+/+")
                    if neue_es[0]:
                        self.mqtt.client.subscribe(neue_es[1] + "/devices/+/+", qos=0)
                        self.mqtt.client.on_message = self.nachricht
                except Exception as fehler:      # noqa: BLE001
                    log.warning("MQTT-Abo der ESPresense-Empfaenger nicht umgestellt: %s", fehler)
        log.info("Konfiguration neu eingelesen: %d Tag(s), davon %d aktiv",
                 len(self.tags), sum(1 for t in self.tags if t.get("aktiv") == "1"))

    # -- Gruppe 13 (1.3.28): Signal, Lebenszeichen, IRK, Personen ----------

    def signal_verarbeiten(self, pfad, geaendert, entfernt=()):
        """B9: ein PropertiesChanged mit RSSI verarbeiten.

        Bis 1.3.27 stand hier "einmal nachgeholt und danach aus dem eigenen
        Bestand fortgeschrieben" - einen Bestand gab es nicht: JEDES Signal
        rief ein synchrones GetAll (Probe b9: 150 GetAll fuer 150 Signale,
        DuplicateData=True laesst BlueZ jedes Werbepaket melden). Jetzt haelt
        der Dienst je Pfad das Roh-Abbild, mischt die geaenderten Werte hinein
        (ServiceData/ManufacturerData kommen bei einer Aenderung im selben
        Signal mit) und liest es mit derselben geraet_lesen() aus. GetAll nur
        beim ersten Signal eines Pfades; erneuert bei InterfacesRemoved und
        alle 30 s in der Sicherungsabfrage.
        """
        roh = self.roh_abbild.get(pfad)
        if roh is None:
            roh = self.bluez.roh_eigenschaften(pfad)
            self.getall_zaehler += 1
            if not roh:
                return False
            if len(self.roh_abbild) >= 2000:
                self.roh_abbild.clear()
            self.roh_abbild[pfad] = roh
        else:
            roh.update(geaendert)
            for k in entfernt or ():
                roh.pop(k, None)
        mac, werte = self.bluez.geraet_lesen(pfad, roh)
        if mac and werte:
            return self.sichtung(mac, werte)
        return False

    def lebenszeichen(self):
        """status/zaehler (E8): 0-999, laeuft um, hoechstens alle 30 s (auch in der Neumeldung),
        nie retained. Gezaehlt wird nur, was wirklich hinausging. Bei scanner_themen=1 zusaetzlich
        scanner/<name>/status/zaehler (E9) - mehrere Scanner auf einem Praefix teilen sonst EIN
        Lebenszeichen, und ein toter Zweitscanner fiele nicht auf."""
        naechster = (self.zaehler + 1) % 1000
        self._senden("status/zaehler", naechster, erzwingen=True, abstand=30)
        if self.letzter_stand.get("status/zaehler") == str(naechster):
            self.zaehler = naechster
        if self._zahl("scanner_themen", 0) == 1:
            naechster = (self.zaehler_scanner + 1) % 1000
            # Thema als Literal im Aufruf: bl_gesendete_themen() (Reiter Test) liest es dort.
            self._senden("scanner/{0}/status/zaehler".format(self.scanner), naechster,
                         erzwingen=True, abstand=30)
            if self.letzter_stand.get("scanner/{0}/status/zaehler".format(self.scanner)) == str(naechster):
                self.zaehler_scanner = naechster

    # -- Gruppe 33 (1.3.29): Messwerte je Thermometer --------------------------

    # Lage aus dem letzten Paket (bl_beacon.mibeacon "lage"): 2 verschluesselt ohne Schluessel, 3 Schluessel passt
    # nicht (MIC), 5 alte Form; alles andere (offen, entschluesselt, Wiederholung, andere Formate) ist lesbar = 0.
    LAGE_ROH = {"kein_schluessel": 2, "schluessel_falsch": 3, "alte_form": 5}

    def bindkey_laden(self):
        """Bind-Keys aus bindkey.json (0600) - beim Start und bei jedem Neueinlesen. Der Wiederholmerker wird bei
        einer Aenderung geleert (ein neuer Schluessel rechnet das naechste Paket neu). Nie der Schluessel im Protokoll."""
        neu = gem.bindkey_lesen()
        if neu != self.bindkeys:
            with self.sperre:
                self.mibeacon_merker = {}
            log.info("Bind-Keys: %d hinterlegt (AES ueber %s).", len(neu), gem.aes_weg())
        self.bindkeys = neu

    def _formate_lesen(self):
        aus = {}
        for z in self._merker_lesen(gem.FORMATE_MERKER).splitlines():
            k, _s, art = z.partition("=")
            if k and art in bl_beacon.FORMAT_GROESSEN:
                aus[k] = art
        return aus

    def _formate_schreiben(self):
        self._merker_schreiben(gem.FORMATE_MERKER, "\n".join("%s=%s" % p for p in sorted(self.formate.items())))

    def _messwerte(self, tag, zweig, eintrag, zustand, erzwingen):
        """Messwerte eines aktiven Tags senden (E-E9/E-E10).

        Thermometer (das erkannte Format kennt Temperatur oder Feuchte): Werte aus den GUELTIGEN Messungen mit ihrem
        Zeitpunkt; nach der Frist messwert_frist temperatur -999 (-1 GradC ist ein echter Wert), feuchte -1; batterie
        -1 nach 24 h ohne Batteriesatz (sparsame Fuehler melden sie stuendlich). Nach dem Dienststart gehen die
        Fehlwerte erst nach der Frist hinaus - kein Flackern nach jedem Neustart. Dazu sensor/lage (retained) und
        sensor/alter (s seit dem letzten Messwert, -1 nie; hoechstens alle 60 s, beim Lagewechsel sofort).
        Andere Formate (iBeacon ...): wie bis 1.3.28 die Werte des letzten Pakets."""
        jetzt = time.monotonic()
        b = (eintrag or {}).get("beacon") or {}
        art = str(b.get("art", "") or "")
        if bl_beacon.FORMAT_GROESSEN.get(art) and self.formate.get(tag["kennung"]) != art:
            self.formate[tag["kennung"]] = art
            self._formate_schreiben()
        for name, (wert, mono) in list(((eintrag or {}).get("mess") or {}).items()):
            alt = zustand["mess"].get(name)
            if alt is None or mono > alt[1]:
                zustand["mess"][name] = (wert, mono)
        if eintrag is not None and eintrag.get("lage_roh") is not None:
            zustand["lage_roh"] = eintrag["lage_roh"]
        groessen = bl_beacon.FORMAT_GROESSEN.get(self.formate.get(tag["kennung"], ""), ())
        if "temperatur" not in groessen and "feuchte" not in groessen:
            for name, wert in (b.get("werte") or {}).items():
                if name in bl_beacon.SENSORTHEMEN:
                    self._senden("{0}/sensor/{1}".format(zweig, name), wert, erzwingen)
            return
        frist = min(21600, max(300, self._zahl("messwert_frist", 1800)))
        start = self.messwert_start
        zeiten = [zustand["mess"][n][1] for n in ("temperatur", "feuchte") if n in zustand["mess"]]
        letzte = max(zeiten) if zeiten else None
        if zustand.get("lage_roh") in (2, 3, 5):
            lage = zustand["lage_roh"]
        elif letzte is None:
            lage = 1 if jetzt - start <= frist else 4
        else:
            lage = 0 if jetzt - letzte <= frist else 4
        for name in groessen:
            w = zustand["mess"].get(name)
            thema = "{0}/sensor/{1}".format(zweig, name)
            if name in ("temperatur", "feuchte", "batterie"):
                grenze = 86400 if name == "batterie" else frist
                if w is not None and jetzt - w[1] <= grenze:
                    self._senden(thema, w[0], erzwingen)
                elif jetzt - (w[1] if w is not None else start) > grenze:
                    self._senden(thema, -999 if name == "temperatur" else -1, erzwingen)
            elif w is not None:
                self._senden(thema, w[0], erzwingen)
        alter = int(jetzt - letzte) if letzte is not None else -1
        vorher = zustand.get("lage")
        wechsel = vorher != lage
        if wechsel and lage == 3:
            # Einmal je Lagewechsel, mit der Bezeichnung - nie der Schluessel, nie die Nutzlast.
            log.warning("Thermometer %s: der Bind-Key passt nicht (MIC) - er aendert sich bei jedem neuen Koppeln "
                        "in Mi Home; im Reiter Einstellungen neu holen.", tag.get("name") or zweig)
        zustand["lage"] = lage
        zustand["alter"] = alter
        self._senden("{0}/sensor/lage".format(zweig), lage, erzwingen, wechsel=wechsel)
        self._senden("{0}/sensor/alter".format(zweig), alter, erzwingen, abstand=60, wechsel=wechsel)

    def irk_laden(self):
        """V1: die IRK der konfigurierten irk-Tags aus irk.json - nur mit irk_aufloesen=1.
        Ein Tag ohne Schluessel wird einmal gemeldet (Name, nie der Schluessel)."""
        irk = {}
        if self._zahl("irk_aufloesen", 0) == 1:
            alle = gem.irk_lesen()
            for t in self.tags:
                if t.get("art") != "irk":
                    continue
                name = t["kennung"][4:]
                if name in alle:
                    irk[name] = alle[name]
                elif name not in self.irk_fehlt_gemeldet:
                    self.irk_fehlt_gemeldet.add(name)
                    log.warning("IRK-Tag %s: kein Schluessel in %s hinterlegt - der Tag bleibt "
                                "unsichtbar.", name, gem.IRK_DATEI)
        if irk != self.irk:
            with self.sperre:
                for e in self.gesehen.values():
                    e["kennung_irk"] = None       # neu zuordnen
            if irk:
                log.info("IRK-Aufloesung: %d Schluessel geladen (AES ueber %s).", len(irk), gem.aes_weg())
        self.irk = irk

    def irk_zuordnen(self, mac, adresstyp):
        """V1: "IRK:<name>" fuer eine aufloesbare Zufallsadresse dieses IRK, sonst ""."""
        if str(adresstyp).lower() == "public" or not gem.rpa_aufloesbar(mac):
            return ""
        for name, schluessel in sorted(self.irk.items()):
            if gem.rpa_passt(mac, schluessel):
                return "IRK:" + name
        return ""

    def _personen_der_tags(self):
        """Personen (Themenzweig) der aktiven Tags - wie in auswerten()."""
        aus = set()
        for t in self.tags:
            pn = (t.get("opt") or {}).get("person", "").strip()
            if t.get("aktiv") == "1" and pn:
                aus.add(gem.thema_saeubern(pn))
        return aus

    # -- Signalbetrieb ------------------------------------------------------

    def signalbetrieb(self):
        """Ereignisgesteuert ueber PropertiesChanged.

        Gewinn gegenueber der Abfrage: der Dienst sieht JEDES Werbepaket
        statt einer Stichprobe je Runde. Ein Beacon, das alle 100 ms wirbt,
        liefert in fuenf Sekunden fuenfzig Pakete - bis 1.2.10 wurden
        neunundvierzig davon weggeworfen, und fuer eine Mittelung ist das
        der Unterschied zwischen brauchbar und nicht.

        Die Auswertung bleibt getaktet: sie laeuft als GLib-Zeitgeber und
        ruft dieselbe runde() wie der Abfragebetrieb.

        Rueckgabe: False, wenn python3-gi fehlt - dann faellt der Aufrufer
        auf den Abfragebetrieb zurueck und SAGT das auch.
        """
        try:
            from dbus.mainloop.glib import DBusGMainLoop
            from gi.repository import GLib
        except ImportError as fehler:
            log.warning("python3-gi ist nicht verfügbar (%s) - es wird im "
                        "Abfragebetrieb gearbeitet.", fehler)
            return False

        # MUSS vor der ersten SystemBus()-Erzeugung stehen.
        DBusGMainLoop(set_as_default=True)

        self.bluez = gem.BlueZ(self.cfg.get("adapter", "hci0"))
        if not self.verbinden_mit_geduld():
            return True

        def bei_aenderung(schnittstelle, geaendert, _entfernt, pfad=None):
            if str(schnittstelle) != gem.DEVICE_IF or not pfad:
                return
            if not str(pfad).startswith(self.bluez.adapterpfad + "/"):
                return
            if "RSSI" not in geaendert:
                return
            self.signal_verarbeiten(str(pfad), geaendert, _entfernt)

        def bei_neuem_geraet(pfad, schnittstellen):
            geraet = schnittstellen.get(gem.DEVICE_IF)
            if not geraet or not str(pfad).startswith(self.bluez.adapterpfad + "/"):
                return
            mac, werte = self.bluez.geraet_lesen(pfad, geraet)
            if mac and werte and werte.get("rssi") is not None:
                self.sichtung(mac, werte)

        self.bluez.bus.add_signal_receiver(
            bei_aenderung, dbus_interface="org.freedesktop.DBus.Properties",
            signal_name="PropertiesChanged", arg0=gem.DEVICE_IF,
            path_keyword="pfad")
        self.bluez.bus.add_signal_receiver(
            bei_neuem_geraet, dbus_interface=gem.OBJMGR_IF,
            signal_name="InterfacesAdded")

        def bei_entferntem_geraet(pfad, schnittstellen):
            # B9 (Gruppe 13): Geraet weg - sein Roh-Abbild auch.
            if gem.DEVICE_IF in [str(s) for s in (schnittstellen or [])]:
                self.roh_abbild.pop(str(pfad), None)

        self.bluez.bus.add_signal_receiver(
            bei_entferntem_geraet, dbus_interface=gem.OBJMGR_IF,
            signal_name="InterfacesRemoved")

        def bei_besitzerwechsel(name, alt, neu):
            # Neu seit 1.3.20: bluetoothd wurde neu gestartet. Das Signal kommt
            # im D-Bus-Faden; neu verbunden wird im naechsten Durchlauf.
            if str(name) == gem.BLUEZ and str(neu or ""):
                log.info("org.bluez hat einen neuen Besitzer (%s -> %s) - bluetoothd "
                         "wurde neu gestartet; es wird neu verbunden.",
                         str(alt or "-"), str(neu))
                self.bluez_neu.set()

        self.bluez.bus.add_signal_receiver(
            bei_besitzerwechsel, signal_name="NameOwnerChanged",
            dbus_interface="org.freedesktop.DBus", bus_name="org.freedesktop.DBus",
            arg0=gem.BLUEZ)

        schleife = GLib.MainLoop()
        takt_s = [self.intervall]

        def takt():
            if not self.laeuft:
                schleife.quit()
                return False
            try:
                self.runde()
            except Exception as fehler:      # noqa: BLE001
                log.exception("Fehler im Durchlauf: %s", fehler)
            # B10 (Gruppe 13): ein neues Intervall (konfiguration_neu_einlesen) haengt den Zeitgeber um -
            # der neue laeuft im neuen Takt, der alte endet mit False.
            if self.intervall != takt_s[0]:
                takt_s[0] = self.intervall
                GLib.timeout_add_seconds(self.intervall, takt)
                log.info("Auswertung jetzt alle %d s", self.intervall)
                return False
            return True

        def sicherungsabfrage():
            """Alle 30 Sekunden einmal vollstaendig nachsehen.

            Faengt verpasste Signale auf und haelt die Pfade der Geraete
            frisch, die der Aufraeumer und der Batterielauf brauchen.
            """
            if not self.laeuft:
                return False
            # B9 (Gruppe 13): alle 30 s den ganzen Bestand neu - das naechste Signal je Pfad holt
            # sein Abbild frisch (Fang fuer verpasste Aenderungen ausserhalb von PropertiesChanged).
            self.roh_abbild.clear()
            try:
                self.einlesen()
            except Exception as fehler:      # noqa: BLE001
                log.warning("Sicherungsabfrage fehlgeschlagen: %s", fehler)
            return True

        def abbruch():
            if not self.laeuft:
                schleife.quit()
                return False
            return True

        GLib.timeout_add_seconds(self.intervall, takt)
        GLib.timeout_add_seconds(30, sicherungsabfrage)
        GLib.timeout_add_seconds(1, abbruch)
        log.info("Signalbetrieb: BlueZ meldet jede Änderung, Auswertung alle %d s",
                 self.intervall)
        schleife.run()
        return True

    def abfragebetrieb(self):
        self.bluez = gem.BlueZ(self.cfg.get("adapter", "hci0"))
        if not self.verbinden_mit_geduld():
            return
        log.info("Abfragebetrieb: alle %d s einmal GetManagedObjects()", self.intervall)
        while self.laeuft:
            if self.einlesen() is None:
                try:
                    self.bluez.verbinden()
                    self.bluez.einschalten()
                    self.suchfilter = self.bluez.suche_starten(
                        self._zahl("discovery_rssi", 0))
                    log.info("Verbindung zu BlueZ wiederhergestellt")
                except gem.BlueZFehlt as fehler:
                    log.error("%s", fehler)
                    self.stoerung_melden(str(fehler))
                    for _ in range(15):
                        if not self.laeuft:
                            return
                        time.sleep(1)
                    continue
            try:
                self.runde()
            except Exception as fehler:      # noqa: BLE001
                log.exception("Fehler im Durchlauf: %s", fehler)
            for _ in range(self.intervall):
                if not self.laeuft:
                    return
                time.sleep(1)

    def verbindung_melden(self):
        """Seit 1.3.41 (Punkt G): wohin der HTTP-Weg sendet - beim Start und nach einer Aenderung der
        Einstellung. Ein ungueltiger Wert von tls (G1) und der Widerspruch tls=0 gegen einen LoxBerry mit
        https (G3) stehen je einmal je Lauf im Protokoll; umgedeutet wird nichts."""
        wahl = self.cfg.get("tls", "auto")
        for ms in self.ms:
            if not isinstance(ms.get("tls"), bool):
                if not self.tls_ungueltig_gemeldet:
                    log.error("%s", ms.get("grund") or TLS_UNGUELTIG % (wahl,))
                    self.tls_ungueltig_gemeldet = True
                continue
            log.info("Verbindung zum Miniserver %s: Einstellung tls=%s, der LoxBerry sagt %s; der HTTP-Weg "
                     "(http_push=%s) sendet an %s", ms["name"], wahl, "https" if ms.get("lb_https") else "http",
                     self.cfg.get("http_push", "0"), ms_url(ms, "dev/sps/io/"))
        widerspruch = widerspruch_tls(wahl, self.ms)
        if widerspruch and not self.widerspruch_gemeldet:
            log.warning("%s", widerspruch)
            self.widerspruch_gemeldet = True

    def _tls_des_vorigen_laufs(self):
        """Die Einstellung tls, mit der der vorige Lauf gesendet hat (Zustandsdatei), sonst None."""
        try:
            with open(gem.STATUS_FILE, "r", encoding="utf-8") as fh:
                wert = json.load(fh).get("tls_wahl")
        except (OSError, ValueError, AttributeError):
            return None
        return wert if isinstance(wert, str) else None

    def start(self):
        self.startzeit_mono = time.monotonic()
        self.hoeren_seit_mono = self.startzeit_mono
        log.info("BLE-Scanner NG %s startet (Scanner %s)", gem.VERSION, self.scanner)
        log.info("Konfiguration: %s", gem.CONFIG_FILE)
        log.info("%d Tag(s) konfiguriert, davon %d aktiv",
                 len(self.tags), sum(1 for t in self.tags if t.get("aktiv") == "1"))
        # Seit 1.3.41 (G2): das Formular startet den Dienst nach dem Speichern neu - die Aenderung der
        # Verbindungsart steht deshalb hier, gemessen am Stand des vorigen Laufs.
        vorher = self._tls_des_vorigen_laufs()
        if vorher is not None and vorher != self.cfg.get("tls", "auto"):
            log.info("Verbindung zum Miniserver geaendert: tls %s -> %s", vorher, self.cfg.get("tls", "auto"))
        self.verbindung_melden()
        gem.log_kappen(LOG_DATEI, self._zahl("log_kappung_kb", 500))

        self.intervall = max(2, self._zahl("intervall", 5))
        self.letzte_vollmeldung = 0.0
        self.letztes_aufraeumen = time.time()

        if self.cfg.get("mqtt", "1") == "1":
            if self._zahl("raum", 0) == 1 or self.cfg.get("wlan_kopplung", "0") == "1":
                self.mqtt.abo_rueckruf = self.abonnieren
            self.abo_datei_nachziehen()
            # 1.3.38 (K11): vor der ersten Runde die eigenen Zeitpunkte vom Broker (present_since, raum_seit).
            try:
                self.zeiten_nachlesen()
            except Exception as fehler:  # noqa: BLE001
                log.warning("Zeitpunkte vom Broker nicht gelesen (%s) - es gilt die Startzeit.", fehler)
            self.mqtt.start()
        else:
            log.info("MQTT ist ausgeschaltet")

        # Der Push-Faden laeuft immer mit, auch wenn http_push gerade aus ist:
        # der Schalter kann zur Laufzeit umgestellt werden.
        self.push_faden = threading.Thread(target=self.push_arbeiter,
                                           name="http-push", daemon=True)
        self.push_faden.start()

        if self.betriebsart() == "signal":
            if self.signalbetrieb():
                return
            log.warning("Es wird auf den Abfragebetrieb zurückgefallen. Damit sieht "
                        "der Dienst je Runde nur EINEN Wert je Gerät statt jedes "
                        "Werbepakets - die Glättung wird dadurch gröber.")
        self.abfragebetrieb()

    def abo_datei_nachziehen(self):
        """mqtt_subscriptions.cfg auf "<praefix>/#" (seit 1.3.20, MQTT 6)."""
        geschrieben, fehler = gem.abo_datei_nachziehen(self.praefix)
        if geschrieben:
            log.info("Gateway-Abo gesetzt: %s/# (%s)", self.praefix, gem.ABO_DATEI)
        elif fehler:
            log.warning("Gateway-Abo %s nicht geschrieben: %s", gem.ABO_DATEI, fehler)

    def stop(self):
        self.laeuft = False
        if self.bluez:
            self.bluez.suche_beenden()
        self.mqtt.stop()


_SPERRE = None


def main():
    # GENAU EIN SCHALTER (seit 1.3.19): "--mqtt-leeren" fuer die
    # Deinstallation. Er startet keinen Dienst. Mit drei Argumenten gilt der
    # Aufruf fuer jede Diensterkennung dieses Plugins als Einmallauf (argv[1]
    # ist das Skript, argv[2] der Schalter). Bis 1.3.18 wurde JEDES Argument
    # uebergangen, und ein Aufruf mit Tippfehler startete einen zweiten Dienst.
    if sys.argv[1:] == ["--mqtt-leeren"]:
        sys.exit(mqtt_leeren())
    # 1.3.45: --klima-lesen fuer die Pruefzeile haus/klima im Reiter Test (liest nur).
    if sys.argv[1:] == ["--klima-lesen"]:
        sys.exit(klima_lesen_cli())
    if sys.argv[1:]:
        for a in sys.argv[1:]:
            sys.stderr.write("Unbekannter Schalter: {0}\n".format(a))
        sys.stderr.write("Dieses Skript ist der Dauerdienst; es kennt nur --mqtt-leeren "
                         "(fuer die Deinstallation) und --klima-lesen (Reiter Test).\n")
        sys.exit(2)
    # Aus einem ausgepackten Archiv startet kein Dienst (Muster 3, Fall W4):
    # er nahm bis 1.3.18 Konfiguration, Daten und Broker der Anlage.
    if not gem.INSTALLIERT:
        sys.stderr.write(
            "ble_scanner_ng.py: Diese Datei liegt nicht in einer LoxBerry-Installation "
            "(ausgepacktes Archiv oder Pruefordner"
            + (" unter " + gem.ARCHIV_WURZEL if gem.ARCHIV_WURZEL else "") + ").\n"
            "Damit nichts in die Anlage kommt, startet hier kein Dienst. Abhilfe: den "
            "Dienst der Installation starten oder LBHOMEDIR und LBPPLUGINDIR "
            "ausdruecklich setzen.\n")
        sys.exit(1)
    # Das eigene Protokoll oeffnen (seit 1.3.20, C5) - erst hier, damit die
    # einbindenden Werkzeuge nicht in das Dienstprotokoll schreiben.
    log_datei_einrichten()
    # EIN Dienst (seit 1.3.20, Regeln/03 "Ein Dauerlaeufer nimmt eine
    # Sperrdatei"; Pruefung 29.09.2026, C4): zweimal "Dienst starten" oder F5
    # nach dem Absenden legte bis 1.3.19 einen zweiten Scanner daneben - beide
    # sendeten dieselben Themen, und der Letzte Wille des einen setzte
    # server/online=0, waehrend der andere lief. Das Handle bleibt bis zum
    # Prozessende offen (global); faellt es, faellt die Sperre. Python-Dateien
    # werden seit 3.4 nicht an Kindprozesse vererbt (PEP 446) - der Dienst
    # startet ohnehin keine.
    global _SPERRE
    try:
        import fcntl
        os.makedirs(gem.DATA_DIR, exist_ok=True)
        _SPERRE = open(gem.SPERR_DATEI, "a")
        fcntl.flock(_SPERRE.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ImportError:
        _SPERRE = None          # kein fcntl (nicht Linux): ohne Sperre weiter
    except OSError as fehler:
        if fehler.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
            msg = ("BLE-Scanner NG laeuft bereits (Sperre %s belegt) - dieser "
                   "zweite Start endet.") % gem.SPERR_DATEI
            log.warning("%s", msg)
            sys.stderr.write(msg + "\n")
            sys.exit(3)
        log.warning("Sperrdatei %s nicht zu nehmen (%s) - weiter ohne Sperre.",
                    gem.SPERR_DATEI, fehler)
    for zeile in gem.alte_ramdisk_namen_uebernehmen():
        log.info("Ramdisk-Datei unter dem alten Namen: %s", zeile)
    # 1.3.40: vor dem ersten Lesen der Konfiguration (Regeln/05, Bauform Docker NG 1.3.7)
    konfiguration_vervollstaendigen()
    dienst = Dienst()

    def beenden(signum, rahmen):   # noqa: ARG001
        log.info("Signal %s empfangen - beende", signum)
        dienst.laeuft = False

    signal.signal(signal.SIGTERM, beenden)
    signal.signal(signal.SIGINT, beenden)

    try:
        dienst.start()
    except KeyboardInterrupt:
        pass
    except Exception as fehler:      # noqa: BLE001
        # Eine einzige unerwartete Ausnahme beendete den Dienst bis 1.2.10
        # endgueltig, und im Broker standen die letzten Werte retained
        # weiter. Jetzt wird sie protokolliert und server/ok auf 0 gesetzt,
        # damit Loxone den Ausfall sieht.
        log.exception("Unerwarteter Fehler - der Dienst endet: %s", fehler)
        try:
            dienst.mqtt.senden("server/ok", "0")
        except Exception:            # noqa: BLE001
            pass
        raise
    finally:
        dienst.stop()
        log.info("Beendet")


if __name__ == "__main__":
    main()
