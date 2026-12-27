<?php
/**
 * BLE-Scanner NG - Reiter Test: Selbstpruefung und Aktionen
 *
 * Zwei Teile:
 *   bl_pruefzeilen()    die Selbstpruefung - je Zeile eine Frage mit Haken,
 *                       Kreuz oder Strich. Ein Strich ist KEIN Haken: was
 *                       nicht gemessen werden konnte, sagt das auch.
 *   bl_test_ausfuehren()  die Knoepfe.
 *
 * Bis 1.2.10 war diese Datei durchgehend deutsch - null Aufrufe von bl_t().
 * In einer englischen Oberflaeche stand hier woertlich "Dienst: laeuft
 * nicht". Jeder sichtbare Text laeuft jetzt ueber die Sprachdateien.
 */

require_once __DIR__ . '/bl_lib.php';

/**
 * Einen Systembefehl ausfuehren und die Ausgabe zurueckgeben.
 *
 * Der Rueckgabewert wird ausgewertet: laeuft bluetoothctl in die Zeitgrenze,
 * bricht timeout ab und liefert 124 - die Ausgabe ist dann leer oder halb.
 * Eine leere Zeile haelt man fuer "kein Adapter vorhanden"; das ist etwas
 * voellig anderes als "BlueZ antwortet nicht mehr".
 */
function bl_sh($cmd)
{
    $out = array();
    $code = 0;
    @exec($cmd . ' 2>&1', $out, $code);
    $text = implode("\n", $out);
    if ($code === 124) {
        return trim($text) === ''
            ? bl_t('TEST.ZEITGRENZE_LEER')
            : $text . "\n" . bl_t('TEST.ZEITGRENZE_HALB');
    }
    // 137: nach der Frist nicht auf SIGTERM reagiert und hart beendet
    // (timeout -k, seit 1.3.19 - bl_frist()).
    if ($code === 137) {
        return (trim($text) === '' ? '' : $text . "\n") . bl_t('TEST.ZEITGRENZE_HART');
    }
    if ($code === 127) {
        return bl_t('TEST.BEFEHL_FEHLT');
    }
    if ($code !== 0 && trim($text) === '') {
        return sprintf(bl_t('TEST.RUECKGABEWERT'), (int) $code);
    }
    return $text;
}

/**
 * Das JSON aus der Ausgabe eines Python-Werkzeugs holen.
 *
 * Ein eingebundenes Modul kann Zeilen VOR die Antwort schreiben. Genau das
 * ist am 13.09.2026 am Geraet passiert: bl_selbsttest.py bindet den Dienst
 * ein, dessen Protokoll ging nach stdout, und json_decode scheiterte an zwei
 * vorangestellten INFO-Zeilen - die Pruefzeile stand auf "nicht pruefbar"
 * und zeigte Protokolltext als Anmerkung. Das Protokoll geht seit 1.3.12
 * nach stderr; diese Funktion ist die zweite Sicherung, damit dieselbe
 * Klasse nicht beim naechsten Werkzeug wiederkommt.
 *
 * Gesucht wird zeilenweise von hinten - die Werkzeuge geben ihr JSON in
 * einer Zeile aus.
 */
function bl_json_aus($text)
{
    $zeilen = preg_split('/\R/', trim((string) $text));
    foreach (array_reverse($zeilen) as $zeile) {
        $zeile = trim($zeile);
        if ($zeile === '' || $zeile[0] !== '{') {
            continue;
        }
        $j = json_decode($zeile, true);
        if (is_array($j)) {
            return $j;
        }
    }
    return null;
}

/**
 * Python-Aufruf zusammenbauen.
 *
 * Frist seit 1.3.20: 3 s statt 60 s (Pruefung 29.09.2026, O8; Regeln/04
 * "Zeitueberschreitung drei Sekunden"). Ein haengender D-Bus-Aufruf im
 * eingebundenen Dienstmodul hielt vorher jede Seite 60 s fest. Die
 * Python-Selbstpruefung bekommt eine eigene, gemessene Frist (siehe
 * bl_pruefzeilen()).
 */
function bl_python($skript, $argumente = '', $frist = 3)
{
    $p = bl_paths();
    $datei = $p['bindir'] . '/' . $skript;
    if (!is_file($datei)) {
        return array(false, sprintf(bl_t('TEST.SKRIPT_FEHLT'), $datei));
    }
    $out = array();
    $code = 0;
    @exec(bl_frist($frist, 'python3 ' . escapeshellarg($datei) . ' ' . $argumente)
          . ' 2>&1', $out, $code);
    $text = implode("\n", $out);
    if ($code === 124 || $code === 137) {
        $text .= "\n" . bl_t($code === 124 ? 'TEST.ZEITGRENZE_HALB' : 'TEST.ZEITGRENZE_HART');
    }
    return array($code === 0 || $code === 1, $text);
}

/* ==================================================================
 * Selbstpruefung
 * ================================================================== */

function bl_zeile($text, $zustand, $anmerkung = '')
{
    return array('text' => $text, 'zustand' => $zustand, 'anmerkung' => $anmerkung);
}

/* Zwischenstand der Selbstpruefung (seit 1.3.20, O8): data/<ordner>/pruefzeilen.json,
 * 0600 - die Anmerkungen nennen Pfade und die Namen von Tags. */
function bl_pruefzeilen_datei()
{
    return bl_paths()['datadir'] . '/pruefzeilen.json';
}

function bl_pruefzeilen_merken($zeilen)
{
    if (bl_paths()['home'] === '' || !is_dir(bl_paths()['datadir'])) {
        return false;
    }
    $js = json_encode(array('zeit' => time(), 'zeilen' => $zeilen),
                      JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    return $js !== false && bl_datei_schreiben(bl_pruefzeilen_datei(), $js, 0600);
}

/** Rueckgabe: array(Zeilen|null, Alter in s). */
function bl_pruefzeilen_gemerkt($hoechstens)
{
    $f = bl_pruefzeilen_datei();
    if (!is_file($f)) {
        return array(null, -1);
    }
    $d = json_decode((string) @file_get_contents($f), true);
    if (!is_array($d) || !isset($d['zeit'], $d['zeilen']) || !is_array($d['zeilen'])) {
        return array(null, -1);
    }
    $alter = time() - (int) $d['zeit'];
    if ($alter < 0 || $alter > $hoechstens) {
        return array(null, -1);
    }
    $aus = array();
    foreach ($d['zeilen'] as $z) {
        if (is_array($z) && isset($z['text']) && array_key_exists('zustand', $z)) {
            $aus[] = bl_zeile((string) $z['text'], $z['zustand'],
                              isset($z['anmerkung']) ? (string) $z['anmerkung'] : '');
        }
    }
    return array($aus, $alter);
}

function bl_pruefzeilen_vergessen()
{
    $f = bl_pruefzeilen_datei();
    if (is_file($f)) {
        @unlink($f);
    }
}

/**
 * Passen Reiterleiste, Bereiche und Positivliste zusammen? (seit 1.3.20,
 * Pflichtzeile nach Regeln/04; Pruefung 29.09.2026, O7)
 *
 * Gezaehlt in der eigenen Datei: die ausgeschriebene Liste $bl_reiter, die
 * Ziele der Reiterleiste (data-ziel) und die ids der Bereiche (sm-seite). Bis
 * 1.3.19 sicherte ein Kommentar in index.php diese Pruefzeile zu - es gab sie
 * nicht (Eichung des Pruefers: tab-log aus der Liste genommen, die Zahl der
 * roten Zeilen blieb gleich).
 * Rueckgabe: array(zustand, anmerkung).
 */
function bl_reiter_lage()
{
    $quelle = (string) @file_get_contents(__DIR__ . '/index.php');
    if ($quelle === '') {
        return array(null, bl_t('PRUEF.REITER_UNLESBAR'));
    }
    $liste = array();
    if (preg_match('/\$bl_reiter\s*=\s*array\(([^)]*)\)/', $quelle, $m)) {
        preg_match_all("/'(tab-[a-z]+)'/", $m[1], $t);
        $liste = $t[1];
    }
    preg_match_all('/data-ziel="(tab-[a-z]+)"/', $quelle, $t);
    $leiste = $t[1];
    preg_match_all('/class="sm-seite[^"]*"\s+id="(tab-[a-z]+)"/', $quelle, $t);
    $bereiche = $t[1];
    if (!$liste || !$leiste || !$bereiche) {
        return array(false, sprintf(bl_t('PRUEF.REITER_ZAHLEN'), count($liste),
                                    count($leiste), count($bereiche)));
    }
    $a = $liste; sort($a);
    $b = $leiste; sort($b);
    $c = $bereiche; sort($c);
    $gleich = ($a === $b && $b === $c);
    $anm = sprintf(bl_t('PRUEF.REITER_ZAHLEN'), count($liste), count($leiste), count($bereiche));
    if (!$gleich) {
        $alle = array_unique(array_merge($liste, $leiste, $bereiche));
        $fehlt = array();
        foreach ($alle as $r) {
            if (!in_array($r, $liste, true) || !in_array($r, $leiste, true)
                || !in_array($r, $bereiche, true)) {
                $fehlt[] = $r;
            }
        }
        $anm .= "\n" . sprintf(bl_t('PRUEF.REITER_ABWEICHUNG'), implode(', ', $fehlt));
    }
    return array($gleich, $anm);
}

/**
 * Setzt der Server sm-active? (seit 1.3.20, Pflichtzeile nach Regeln/04, O7)
 * Gezaehlt je Reiter in der eigenen Datei: der Verweis der Leiste UND der
 * Bereich tragen die serverseitige Bedingung auf $bl_tab mit ihrem eigenen
 * Namen. Fehlt sie, ist die Seite ohne JavaScript leer oder springt zurueck.
 */
function bl_aktiv_lage()
{
    $quelle = (string) @file_get_contents(__DIR__ . '/index.php');
    if ($quelle === '') {
        return array(null, bl_t('PRUEF.REITER_UNLESBAR'));
    }
    preg_match_all('/class="sm-seite<\?= \$bl_tab === \'(tab-[a-z]+)\' \? \' sm-active\' : \'\' \?>" id="(tab-[a-z]+)"/',
                   $quelle, $s, PREG_SET_ORDER);
    preg_match_all('/class="sm-tab<\?= \$bl_tab === \'(tab-[a-z]+)\' \? \' sm-active\' : \'\' \?>" data-ziel="(tab-[a-z]+)"/',
                   $quelle, $l, PREG_SET_ORDER);
    preg_match_all('/class="sm-seite\b/', $quelle, $alle_s);
    preg_match_all('/class="sm-tab\b/', $quelle, $alle_l);
    $gut = 0;
    $schlecht = array();
    foreach (array_merge($s, $l) as $e) {
        if ($e[1] === $e[2]) {
            $gut++;
        } else {
            $schlecht[] = $e[2];
        }
    }
    $soll = count($alle_s[0]) + count($alle_l[0]);
    if ($soll === 0) {
        return array(false, sprintf(bl_t('PRUEF.AKTIV_ZAHLEN'), 0, 0));
    }
    $anm = sprintf(bl_t('PRUEF.AKTIV_ZAHLEN'), $gut, $soll);
    if ($schlecht) {
        $anm .= ' ' . implode(', ', $schlecht);
    }
    return array($gut === $soll && !$schlecht, $anm);
}

/**
 * Ist die Konfiguration heil? (seit 1.3.20, Pflichtzeile nach Regeln/04, O7)
 *
 * Dieselben Fragen wie bl_cfg_traegt_inhalt() in preupgrade.sh/postinstall.sh
 * - Abschnittskopf [CONFIG], mindestens eine Zeile schluessel=wert, ein
 * Zeilenumbruch als letztes Byte - und dazu die Zahl der Schluessel aus den
 * Vorgaben. Bis 1.3.19 nannte bei fehlender oder auf 60 Byte abgeschnittener
 * Datei keine Zeile die Konfiguration (Eichung des Pruefers, konfig_lage.txt).
 * Rueckgabe: array(zustand, anmerkung).
 */
function bl_konfig_lage()
{
    $f = bl_paths()['config'];
    clearstatcache(true, $f);
    if (bl_geheilt()['geheilt']) {
        return array(false, sprintf(bl_t('TEXT.ZWEIT_GEHEILT'), implode(', ', bl_geheilt()['geheilt'])));
    }
    if (!is_file($f)) {
        return array(false, sprintf(bl_t('PRUEF.KONFIG_FEHLT'), $f));
    }
    $roh = (string) @file_get_contents($f);
    if ($roh === '') {
        return array(false, sprintf(bl_t('PRUEF.KONFIG_LEER'), $f));
    }
    $kopf = (bool) preg_match('/^\s*\[CONFIG\]\s*$/m', $roh);
    $zeile = (bool) preg_match('/^\s*[A-Za-z_][A-Za-z0-9_.]*\s*=/m', $roh);
    $ende = substr($roh, -1) === "\n";
    if (!$kopf || !$zeile || !$ende) {
        return array(false, sprintf(bl_t('PRUEF.KONFIG_KAPUTT'), strlen($roh)));
    }
    $da = 0;
    $fehlt = array();
    $spaeter = array();
    foreach (array_keys(bl_defaults()) as $k) {
        if (preg_match('/^\s*' . preg_quote($k, '/') . '\s*=/m', $roh)) {
            $da++;
        } elseif (in_array($k, bl_schluessel_spaeter(), true)) {
            // Seit dem Verbesserungsbau 30.09.2026: ein spaeter dazugekommener
            // Schluessel steht bis zum naechsten Speichern nicht in der Datei;
            // es gilt die Werkseinstellung (beide Leser beginnen mit ihr).
            $spaeter[] = $k;
        } else {
            $fehlt[] = $k;
        }
    }
    $gesamt = count(bl_defaults()) - count($spaeter);
    if ($fehlt) {
        return array(false, sprintf(bl_t('PRUEF.KONFIG_UNVOLLSTAENDIG'), $da, $gesamt,
                                    implode(', ', $fehlt)));
    }
    return array(true, sprintf(bl_t('PRUEF.KONFIG_HEIL'), $da, $gesamt)
                 . ($spaeter ? "\n" . sprintf(bl_t('PRUEF.KONFIG_SPAETER'), implode(', ', $spaeter)) : ''));
}

/**
 * Misst, ob PHP und Python dieselbe Konfiguration lesen.
 *
 * Das ist die Pruefung zu dem Befund, an dem 1.2.10 Tags verloren hat: die
 * beiden Leser waren sich an zwei Faellen uneinig, und beim naechsten
 * Speichern gewann der PHP-Leser. Geprueft wird an EINER Datei, mit beiden
 * Lesern, ohne die Konfiguration des Anwenders anzufassen.
 */
function bl_leser_vergleich()
{
    $faelle = array(
        'tag1=AA:BB:CC:DD:EE:FF',
        'tag1=AA:BB:CC:DD:EE:FF|1|Schluessel | Justin',
        'tag1=AA:BB:CC:DD:EE:FF|1|Name|abw=90,alias=anna',
        'TAG1="BLE_AA_BB_CC_DD_EE_FF:on:1^on~2^off:Anna"',
        'tag1=IB:FDA50693A4E24FB1AFCFC6EB07647825:1:2|1|Beacon',
        // Gruppe 13: Tag-Art IRK (V1), haus=1 (V12), Altoptionen min/raum (B19)
        'tag1=IRK:telefon_anna|1|Telefon|alias=telefon_anna,haus=1',
        'tag1=AA:BB:CC:DD:EE:FF|1|Alt|abw=60,min=-80,raum=Kueche',
        'tag1=UNSINN',
    );
    $tmp = tempnam(sys_get_temp_dir(), 'blecmp');
    if ($tmp === false) {
        return array(null, bl_t('TEST.KEINE_TEMPDATEI'));
    }
    $abweichungen = array();
    $nicht_pruefbar = '';
    foreach ($faelle as $nr => $zeile) {
        @file_put_contents($tmp, "[CONFIG]\n" . $zeile . "\n");
        list($_w, $tags, $alt) = bl_config_read($tmp);
        $php = array();
        foreach ($tags as $t) {
            $php[] = $t['kennung'] . '|' . $t['aktiv'] . '|' . $t['name']
                   . '|' . bl_optionen_schreiben($t['opt']);
        }
        $php[] = 'ALT=' . ($alt ? '1' : '0');

        list($ok, $ausgabe) = bl_python('bl_lesen.py', escapeshellarg($tmp));
        if (!$ok) {
            $nicht_pruefbar = $ausgabe;
            break;
        }
        $py = bl_json_aus($ausgabe);
        if (!is_array($py) || !isset($py['zeilen'])) {
            $nicht_pruefbar = $ausgabe;
            break;
        }
        if ($php !== $py['zeilen']) {
            $abweichungen[] = sprintf(bl_t('TEST.LESER_ABWEICHUNG'),
                                      ($nr + 1), $zeile,
                                      implode(' / ', $php),
                                      implode(' / ', $py['zeilen']));
        }
    }
    @unlink($tmp);
    if ($nicht_pruefbar !== '') {
        return array(null, $nicht_pruefbar);
    }
    return array(count($abweichungen) === 0,
                 implode("\n", $abweichungen));
}

/** Vorgabewerte beider Seiten vergleichen. */
function bl_vorgaben_vergleich()
{
    list($ok, $ausgabe) = bl_python('bl_lesen.py', '--vorgaben');
    if (!$ok) {
        return array(null, $ausgabe);
    }
    $py = bl_json_aus($ausgabe);
    if (!is_array($py) || !isset($py['vorgaben'])) {
        return array(null, $ausgabe);
    }
    $php = bl_defaults();
    // 1.3.33 (K12): ansage_block fuehrt nur die Oberflaeche (Sprachansagen, base64), der Dienst liest das Feld nie. Bis
    // 1.3.32 stand diese Zeile deshalb auf jedem Geraet im Normalzustand rot ("nur PHP: ansage_block").
    unset($php['ansage_block']);
    $nur_php = array_diff(array_keys($php), array_keys($py['vorgaben']));
    $nur_py = array_diff(array_keys($py['vorgaben']), array_keys($php));
    $andere = array();
    foreach ($php as $k => $v) {
        if (isset($py['vorgaben'][$k]) && (string) $py['vorgaben'][$k] !== (string) $v) {
            $andere[] = $k . ' (PHP ' . $v . ' / Python ' . $py['vorgaben'][$k] . ')';
        }
    }
    $meldung = array();
    if ($nur_php) { $meldung[] = sprintf(bl_t('TEST.NUR_PHP'), implode(', ', $nur_php)); }
    if ($nur_py)  { $meldung[] = sprintf(bl_t('TEST.NUR_PYTHON'), implode(', ', $nur_py)); }
    if ($andere)  { $meldung[] = sprintf(bl_t('TEST.ANDERER_WERT'), implode(', ', $andere)); }
    return array(count($meldung) === 0, implode("\n", $meldung));
}

/**
 * Retain je Thema: stimmen beide Tabellen, und ist jedes gesendete Thema
 * eingeordnet?
 *
 * Drei Fragen in einer Zeile, weil sie zusammengehoeren:
 *   1. Ist die PHP-Tabelle Eintrag fuer Eintrag die der Python-Seite?
 *   2. Hat jeder Themenstamm, den der Sendecode wirklich benutzt, einen
 *      Eintrag? Ein Thema ohne Eintrag geht fluechtig hinaus - das ist die
 *      sichere Seite, aber es war dann niemandes Entscheidung.
 *   3. Sind die reservierten Zweignamen auf beiden Seiten dieselben?
 *
 * Geeicht, indem ein Eintrag aus einer der Tabellen genommen wird: die Zeile
 * muss rot werden und den Namen nennen.
 */
function bl_retain_vergleich()
{
    list($ok, $ausgabe) = bl_python('bl_lesen.py', '--vorgaben');
    if (!$ok) {
        return array(null, $ausgabe);
    }
    $py = bl_json_aus($ausgabe);
    if (!is_array($py) || !isset($py['retain'])) {
        return array(null, bl_kuerzen(trim($ausgabe), 200));
    }
    $php = bl_retain();
    $meldung = array();

    $nur_php = array_diff(array_keys($php), array_keys($py['retain']));
    $nur_py  = array_diff(array_keys($py['retain']), array_keys($php));
    if ($nur_php) { $meldung[] = sprintf(bl_t('TEST.NUR_PHP'), implode(', ', $nur_php)); }
    if ($nur_py)  { $meldung[] = sprintf(bl_t('TEST.NUR_PYTHON'), implode(', ', $nur_py)); }
    $andere = array();
    foreach ($php as $k => $v) {
        if (isset($py['retain'][$k]) && ((bool) $py['retain'][$k]) !== ((bool) $v)) {
            $andere[] = $k;
        }
    }
    if ($andere) {
        $meldung[] = sprintf(bl_t('TEST.RETAIN_ANDERS'), implode(', ', $andere));
    }

    // Jeder gesendete Stamm braucht einen Eintrag.
    $gesendet = bl_gesendete_themen();
    if ($gesendet === null) {
        $meldung[] = bl_t('TEST.SENDECODE_FEHLT');
    } else {
        $ohne = array();
        foreach ($gesendet as $thema) {
            $stamm = bl_thema_stamm($thema);
            if ($stamm !== '' && !array_key_exists($stamm, $php)) {
                $ohne[$stamm] = true;
            }
        }
        if ($ohne) {
            $meldung[] = sprintf(bl_t('TEST.RETAIN_OHNE_EINTRAG'),
                                 implode(', ', array_keys($ohne)));
        }
    }

    if (isset($py['reserviert'])
        && array_values($py['reserviert']) !== array_values(bl_reservierte_zweige())) {
        $meldung[] = bl_t('TEST.RESERVIERT_ANDERS');
    }
    // 1.3.48: dazu die reservierten <name> der Haus-Themen (haus/anwesenheit, haus/tag, haus/klima).
    $bl_hr = bl_haus_reserviert_vergleich($py);
    if ($bl_hr) {
        $meldung[] = sprintf(bl_t('TEST.HAUS_RESERVIERT_ANDERS'), implode(', ', $bl_hr));
    }

    $anzahl_r = count(array_filter($php));
    return array(count($meldung) === 0,
                 implode("\n", $meldung) . ($meldung ? "\n" : '')
                 . sprintf(bl_t('TEST.RETAIN_BILANZ'), $anzahl_r,
                           count($php) - $anzahl_r));
}

/**
 * Passt die Themenliste zu dem, was der Sendecode wirklich veroeffentlicht?
 *
 * Eine Liste, die niemand nachmisst, laeuft auseinander - und dann legt die
 * Loxone-Vorlage virtuelle Eingaenge an, die dauerhaft auf 0 stehen, ohne
 * jede Fehlermeldung.
 */
function bl_themen_vergleich($cfg)
{
    $gesendet = bl_gesendete_themen();
    if ($gesendet === null) {
        return array(null, bl_t('TEST.SENDECODE_FEHLT'));
    }
    $erwartet = array();
    foreach (array_merge(bl_status_themen(), bl_zusatzthemen($cfg)) as $k => $_i) {
        $erwartet[] = $k;
    }
    foreach (bl_allgemeine_themen() as $k => $_i) {
        $erwartet[] = $k;
    }
    // Die Zweige je Person und je Scanner haben seit 1.3.20 eigene Zeilen in
    // der Thementabelle (bl_zweig_themen()) und werden wie jede andere Zeile
    // gegen den Sendecode gehalten - in der Form, die bl_gesendete_themen()
    // liefert ("person//present"). Bis 1.3.19 nahm diese Pruefung beide
    // Zweige ausdruecklich aus (Pruefung 29.09.2026, MQTT 5).
    foreach (bl_zweig_themen() as $k => $_i) {
        $erwartet[] = bl_zweig_normal($k);
    }
    // Themen, die der Sendecode nur unter Bedingungen kennt: bei
    // eingeschalteter Einstellung oder - bei den Messwerten - erst, wenn ein
    // Tag sie einmal gesendet hat. Sie duerfen deshalb HEUTE in der Vorlage
    // fehlen.
    //
    // BERICHTIGT IN 1.3.14. Bis 1.3.13 hiess "bedingt" schlicht
    // "ignorieren" - und genau das hat den groessten Mangel dieser Linie
    // verdeckt: 'sensor/' stand auf dieser Liste, hatte aber NIRGENDS einen
    // Eintrag. bl_zusatzthemen() kannte keinen einzigen Messwert, die
    // Loxone-Vorlage fuehrte also weder Temperatur noch Luftfeuchte, und
    // diese Pruefung schwieg dazu - obwohl ihr eigener Kommentar oben genau
    // diesen Fall beschreibt. Eine Ausnahme, die einen echten Fehler stumm
    // schaltet, ist schlimmer als keine Pruefung: sie erzeugt Vertrauen.
    //
    // Jetzt wird zweierlei gefragt. Erstens weiterhin: darf es heute
    // fehlen? Zweitens neu: gibt es ueberhaupt einen Eintrag dafuer - in
    // bl_zusatzthemen_alle(), also unabhaengig von jeder Einstellung? Wenn
    // nicht, ist es kein bedingtes Thema, sondern ein vergessenes.
    $bedingt = array('distance', 'battery', 'battery_ts', 'raum', 'raum_seit',
                     'sensor/', 'button', 'kalibrierung');
    $ueberhaupt = array_keys(bl_zusatzthemen_alle());
    $fehlt = array();
    foreach ($erwartet as $k) {
        if (!in_array($k, $gesendet, true)) {
            $fehlt[] = $k;
        }
    }
    $unbekannt = array();
    $ohne_eintrag = array();
    foreach ($gesendet as $k) {
        if (in_array($k, $erwartet, true)) {
            continue;
        }
        $treffer = false;
        foreach ($bedingt as $b) {
            if (strpos($k, $b) === 0 || strpos($k, rtrim($b, '/')) === 0) {
                $treffer = true;
                break;
            }
        }
        if (!$treffer) {
            $unbekannt[] = $k;
            continue;
        }
        // Es ist bedingt - aber steht es irgendwo?
        $gedeckt = false;
        foreach ($ueberhaupt as $e) {
            if ($e === $k || strpos($e, rtrim($k, '/') . '/') === 0
                || strpos(rtrim($k, '/'), rtrim($e, '/')) === 0) {
                $gedeckt = true;
                break;
            }
        }
        if (!$gedeckt) {
            $ohne_eintrag[] = $k;
        }
    }
    $meldung = array();
    if ($fehlt) {
        $meldung[] = sprintf(bl_t('TEST.THEMA_FEHLT'), implode(', ', $fehlt));
    }
    if ($unbekannt) {
        $meldung[] = sprintf(bl_t('TEST.THEMA_UNDOKUMENTIERT'), implode(', ', $unbekannt));
    }
    if ($ohne_eintrag) {
        $meldung[] = sprintf(bl_t('TEST.THEMA_OHNE_EINTRAG'),
                             implode(', ', $ohne_eintrag));
    }
    return array(count($meldung) === 0, implode("\n", $meldung));
}

/**
 * Wird SENSORTHEMEN aus bin/bl_beacon.py wirklich gelesen - und deckt sich
 * der eingebaute Rueckfall damit?
 *
 * Zwei Fragen in einer Zeile, weil sie zusammengehoeren:
 *
 *  1. Kommt die Liste ueberhaupt an? Ueber SENSORTHEMEN steht in
 *     bl_beacon.py der Satz "Die Oberflaeche und die Loxone-Vorlage lesen
 *     diese Liste". Bis 1.3.13 war das schlicht falsch - null PHP-Treffer.
 *     Seit 1.3.14 liest bl_sensorthemen_lesen() sie; wenn das je wieder
 *     aufhoert (umbenannt, anders geschrieben, Datei weg), wird diese Zeile
 *     rot statt still auf den Rueckfall zu wechseln.
 *  2. Stimmt der Rueckfall? Er greift nur, wenn die Datei fehlt - also
 *     genau dann, wenn ihn niemand pruefen kann. Deshalb wird er hier
 *     gegen die Quelle gehalten, solange beide da sind.
 *
 * Neu in 1.3.14.
 */
function bl_grenzen_vergleich()
{
    $datei = bl_paths()['bindir'] . '/bl_beacon.py';
    if (!is_file($datei)) {
        return array(null, bl_t('TEST.SENDECODE_FEHLT'));
    }
    $quelle = bl_sensorthemen_lesen();
    if (!$quelle) {
        return array(false, bl_t('TEST.GRENZEN_UNLESBAR'));
    }
    // Verglichen wird der EINGEBAUTE RUECKFALL gegen die Quelle - nicht der
    // Katalog: der liest die Quelle ja und waere mit ihr immer einig. Genau
    // so stand es hier im ersten Versuch, und die Zeile konnte nicht
    // ansprechen; beim Eichen fiel es auf (Grenze in der Quelle verstellt,
    // Zeile blieb gruen).
    $rueckfall = bl_sensor_rueckfall();
    $abweichung = array();
    foreach ($quelle as $name => $info) {
        if (!isset($rueckfall[$name])) {
            $abweichung[] = $name . ' (fehlt im Rückfall)';
            continue;
        }
        $r = $rueckfall[$name];
        if ((int) $r['min'] !== (int) $info['min']
            || (int) $r['max'] !== (int) $info['max']
            || (string) $r['einheit'] !== (string) $info['einheit']) {
            $abweichung[] = sprintf('%s (Rückfall %s..%s %s, bl_beacon.py %s..%s %s)',
                                    $name, $r['min'], $r['max'], $r['einheit'],
                                    $info['min'], $info['max'], $info['einheit']);
        }
    }
    foreach (array_keys($rueckfall) as $name) {
        if (!isset($quelle[$name])) {
            $abweichung[] = $name . ' (nur im Rückfall)';
        }
    }
    if ($abweichung) {
        return array(false, sprintf(bl_t('TEST.GRENZEN_ANDERS'),
                                    implode(', ', $abweichung)));
    }
    return array(true, sprintf(bl_t('TEST.GRENZEN_OK'), count($quelle)));
}

/**
 * Deckt sich FORMAT_GROESSEN mit dem, was die Dekoder wirklich sammeln?
 *
 * FORMAT_GROESSEN sagt der Loxone-Vorlage, welche Messwerte ein Tag mit
 * diesem Beaconformat liefern KANN - und ist damit eine von Hand gepflegte
 * Zusammenfassung dessen, was in den fuenf Dekodern steht. Genau so eine
 * Liste laeuft weg: jemand ergaenzt einen _sammle()-Aufruf und denkt nicht
 * an die Tabelle, und die Vorlage laesst einen Eingang aus.
 *
 * Gelesen werden hier die _sammle(out["werte"], "NAME", ...)-Aufrufe je
 * Dekoderfunktion aus bin/bl_beacon.py und gegen die Tabelle gehalten.
 * Neu in 1.3.14.
 */
function bl_formate_vergleich()
{
    $datei = bl_paths()['bindir'] . '/bl_beacon.py';
    if (!is_file($datei)) {
        return array(null, bl_t('TEST.SENDECODE_FEHLT'));
    }
    $quelle = (string) @file_get_contents($datei);
    $tabelle = bl_format_groessen();
    if (!$tabelle) {
        return array(false, bl_t('TEST.FORMATE_UNLESBAR'));
    }
    // Funktionsgrenzen bestimmen, damit ein _sammle() der richtigen
    // Dekoderfunktion zugeordnet wird.
    if (!preg_match_all('/^def (\w+)\(/m', $quelle, $m, PREG_OFFSET_CAPTURE)) {
        return array(false, bl_t('TEST.FORMATE_UNLESBAR'));
    }
    $grenzen = array();
    foreach ($m[1] as $i => $treffer) {
        $start = $treffer[1];
        $ende = isset($m[1][$i + 1]) ? $m[1][$i + 1][1] : strlen($quelle);
        $grenzen[$treffer[0]] = array($start, $ende);
    }
    $abweichung = array();
    foreach ($tabelle as $format => $soll) {
        if (!isset($grenzen[$format])) {
            $abweichung[] = $format . ' (keine Dekoderfunktion)';
            continue;
        }
        list($a, $e) = $grenzen[$format];
        $block = substr($quelle, $a, $e - $a);
        $ist = array();
        // B15 (Gruppe 13): auch direkte Zuweisungen out["werte"]["NAME"] = ... (eddystone, ruuvi) - bis 1.3.27
        // war die Zeile fuer sie blind und blieb gruen, obwohl vier Groessen in der Tabelle fehlten.
        if (preg_match_all('/_sammle\(out\["werte"\],\s*"(\w+)"|_sammle\(w,\s*"(\w+)"|out\["werte"\]\["(\w+)"\]\s*=/',
                           $block, $t)) {
            $ist = array_values(array_unique(array_filter(array_merge($t[1], $t[2], $t[3]), 'strlen')));
            // Nur Groessen mit Thema (SENSORTHEMEN): eddystone legt auch "url" unter werte ab - eine Anzeige im
            // Reiter Einstellungen, kein Messwert, der hinausgeht (ble_scanner_ng.py sendet nur SENSORTHEMEN).
            $bl_kat = bl_sensor_katalog();
            $ist = array_values(array_filter($ist, function ($n) use ($bl_kat) { return isset($bl_kat[$n]); }));
        }
        sort($ist);
        $soll = array_values($soll);
        sort($soll);
        if ($ist !== $soll) {
            $abweichung[] = sprintf('%s (Tabelle: %s / Dekoder: %s)', $format,
                                    implode('+', $soll) ?: '-',
                                    implode('+', $ist) ?: '-');
        }
    }
    if ($abweichung) {
        return array(false, sprintf(bl_t('TEST.FORMATE_ANDERS'),
                                    implode('; ', $abweichung)));
    }
    return array(true, sprintf(bl_t('TEST.FORMATE_OK'), count($tabelle)));
}

/* Gruppe 13 (E12): bl_vorlage_pruefen() ist mit der HTTP-Vorlage entfallen; die Vorlage MQTT-Befehle
 * prueft bl_pruef_vorlage_mqtt(), die Namenstabelle bl_pruef_namen() (bl_lib.php). */

/** Sprachdateien: deckungsgleich? */
function bl_sprachen_vergleich()
{
    // B22 (Gruppe 13): alle Abschnitte aus beiden Dateien (de und en vereinigt) statt einer festen Liste von acht -
    // bis 1.3.27 blieben ADRESSTYP, ART, FELD, KNOPF, LOX, MANGEL, PRUEF, WACHE ungeprueft -, dazu help_de/help_en.
    $pp = bl_paths();
    $pfad = $pp['home'] !== '' ? $pp['home'] . '/templates/plugins/' . $pp['plugin'] . '/lang' : '';
    if ($pfad === '' || !is_dir($pfad)) {
        $pfad = dirname(dirname(dirname(__FILE__))) . '/templates/lang';
    }
    $fehlend = array();
    $abschnitte = 0;
    foreach (array('language', 'help') as $art) {
        $de = @parse_ini_file($pfad . '/' . $art . '_de.ini', true, INI_SCANNER_RAW);
        $en = @parse_ini_file($pfad . '/' . $art . '_en.ini', true, INI_SCANNER_RAW);
        if (!is_array($de) || !is_array($en)) {
            $fehlend[] = $art . '_de/_en.ini unlesbar';
            continue;
        }
        foreach (array_unique(array_merge(array_keys($de), array_keys($en))) as $a) {
            $abschnitte++;
            $kd = isset($de[$a]) && is_array($de[$a]) ? array_keys($de[$a]) : array();
            $ke = isset($en[$a]) && is_array($en[$a]) ? array_keys($en[$a]) : array();
            foreach (array_diff($kd, $ke) as $k) { $fehlend[] = 'en: ' . $art . ' ' . $a . '.' . $k; }
            foreach (array_diff($ke, $kd) as $k) { $fehlend[] = 'de: ' . $art . ' ' . $a . '.' . $k; }
        }
    }
    return array(count($fehlend) === 0, $fehlend ? implode(', ', array_slice($fehlend, 0, 12))
                                                 : sprintf(bl_t('TEST.SPRACHEN_OK'), $abschnitte));
}

/**
 * Traegt jedes Formular sein Token, und zwar INNERHALB von <form>?
 *
 * DER ANLASS, am gerenderten HTML gemessen (13.09.2026): von 24 Formularen
 * trugen 18 kein Token. Der Aufruf "<?php echo bl_fmt(); ?>" stand jeweils auf
 * der Zeile NACH "</form>" - gueltiges HTML, sichtbar im Quelltext, und
 * vollkommen wirkungslos: ein verstecktes Feld ausserhalb eines Formulars wird
 * nicht mitgesendet. Der Wachposten in index.php leert dann $_POST und meldet
 * WACHE.FEHLT. In 1.3.11 stand es genauso, also hat dort KEIN einziger dieser
 * Knoepfe gearbeitet - und man sah es nicht, weil die Oberflaeche danach
 * aussieht wie vorher.
 *
 * Gemessen wird am QUELLTEXT von index.php, nicht an der eigenen Anzeige: die
 * Pruefzeile laeuft innerhalb derselben Seite und koennte ihr eigenes HTML
 * nicht vollstaendig sehen.
 *
 * Rueckgabe: array(anzahl_formulare, anzahl_ohne_token).
 */
function bl_token_lage()
{
    $datei = __DIR__ . '/index.php';
    $quelle = (string) @file_get_contents($datei);
    if ($quelle === '') {
        return array(-1, -1);
    }
    // Jedes <form> bis zu seinem </form>. Der Quelltext traegt PHP-Schnipsel
    // dazwischen - genau deshalb wird nach dem AUFRUF bl_fmt() gesucht und
    // nicht nach dem fertigen Feld.
    $formen = array();
    preg_match_all('/<form\b.*?<\/form>/s', $quelle, $formen);
    $ohne = 0;
    foreach ($formen[0] as $f) {
        if (strpos($f, 'bl_fmt()') === false && strpos($f, 'name="fmt"') === false) {
            $ohne++;
        }
    }
    return array(count($formen[0]), $ohne);
}

/**
 * Der Helfer, der Bluetooth einschaltet - EIN Pfad, an einer Stelle.
 *
 * Er liegt NICHT im Plugin-Ordner: postroot.sh schreibt ihn nach
 * /usr/local/sbin (root, 0755), und /etc/sudoers.d/ble_scanner_ng nennt genau
 * diesen Pfad mit dem leeren Argument "". Das schuetzt vor Versehen, nicht vor
 * Missbrauch: loxberry ist ueber lbdefaults ohnehin faktisch root, diese Regel
 * begrenzt nichts (berichtigt in 1.3.20, Entscheidung 2 vom 29.09.2026).
 */
function bl_bt_helfer()
{
    return '/usr/local/sbin/ble_scanner_ng_bluetooth';
}

/**
 * Kennt der Geraetebaum ein Bluetooth-Geraet? (gleiche Regel wie in Python)
 */
function bl_bt_hardware()
{
    foreach (array('/proc/device-tree/soc/serial@*/bluetooth',
                   '/proc/device-tree/soc/*/bluetooth') as $muster) {
        $treffer = glob($muster, GLOB_ONLYDIR);
        if ($treffer) {
            return true;
        }
    }
    foreach ((array) glob('/sys/bus/serial/devices/*/modalias') as $pfad) {
        $inhalt = strtolower((string) @file_get_contents($pfad));
        if (strpos($inhalt, '-bt') !== false) {
            return true;
        }
    }
    return false;
}

/**
 * Sperrt eine modprobe-Blacklist die Bluetooth-Treiber?
 * Rueckgabe: array(datei, module) - datei ist '' wenn nichts gesperrt ist.
 */
function bl_bt_gesperrt()
{
    $interessant = array('bluetooth', 'hci_uart', 'btbcm', 'btusb', 'bnep');
    foreach ((array) glob('/etc/modprobe.d/*.conf') as $datei) {
        $gefunden = array();
        foreach (preg_split('/\R/', (string) @file_get_contents($datei)) as $zeile) {
            $teile = preg_split('/\s+/', trim($zeile));
            if (count($teile) >= 2 && $teile[0] === 'blacklist'
                && in_array($teile[1], $interessant, true)) {
                $gefunden[] = $teile[1];
            }
        }
        if ($gefunden) {
            return array($datei, $gefunden);
        }
    }
    return array('', array());
}

/**
 * Ist ueberhaupt ein Bluetooth-Adapter da, und laeuft bluetoothd?
 *
 * Diese Frage beantwortet KEIN Abbild des Dienstes - das entsteht ja erst,
 * wenn der Dienst laufen kann. Bis 1.3.11 fehlte die Zeile, und am
 * 13.09.2026 stand auf einem LoxBerry ohne Bluetooth in der Selbstpruefung
 * ein Strich ("noch keine Sichtung seit dem Start"), wo ein Kreuz mit Grund
 * hingehoert: systemd startet bluetooth.service bei fehlendem
 * /sys/class/bluetooth gar nicht (ConditionPathIsDirectory), und jede
 * Anfrage an org.bluez laeuft in die Aktivierungs-Zeitgrenze.
 *
 * Rueckgabe: array(zustand, anmerkung)
 */
function bl_adapterlage($cfg)
{
    $soll = bl_cfg($cfg, 'adapter', 'hci0');
    if (!is_dir('/sys/class/bluetooth')) {
        // "Kein Adapter" ist erst die halbe Antwort: fehlt die Hardware, oder
        // ist nur der Treiber gesperrt? Das eine braucht einen USB-Stecker,
        // das andere zwei Befehle. Am 13.09.2026 an dieser Anlage gemessen -
        // die Hardware war da, sechs blacklist-Zeilen hielten sie zurueck.
        if (bl_bt_hardware()) {
            list($datei, $module) = bl_bt_gesperrt();
            if ($datei !== '') {
                return array(false, sprintf(bl_t('PRUEF.ADAPTER_GESPERRT'),
                                            $datei, implode(', ', $module)));
            }
            return array(false, bl_t('PRUEF.ADAPTER_KEIN_TREIBER'));
        }
        return array(false, bl_t('PRUEF.ADAPTER_KEIN_GERAET'));
    }
    $vorhanden = array();
    foreach ((array) @scandir('/sys/class/bluetooth') as $e) {
        if ($e !== '.' && $e !== '..') { $vorhanden[] = $e; }
    }
    if (!$vorhanden) {
        return array(false, bl_t('PRUEF.ADAPTER_LEER'));
    }
    // systemctl is-active braucht kein sudo - am Geraet gemessen 13.09.2026:
    // das Wort "inactive" und Rueckgabewert 3 ohne erhoehte Rechte.
    $aktiv = trim(bl_sh(bl_frist(3, 'systemctl is-active bluetooth') . ' 2>/dev/null'));
    if (!in_array($soll, $vorhanden, true)) {
        return array(false, sprintf(bl_t('PRUEF.ADAPTER_ANDERER'),
                                    implode(', ', $vorhanden), $soll));
    }
    if ($aktiv !== '' && strpos($aktiv, 'active') !== 0) {
        return array(false, sprintf(bl_t('PRUEF.ADAPTER_DIENST_AUS'), $aktiv));
    }
    return array(true, implode(', ', $vorhanden)
                 . ($aktiv !== '' ? ' / bluetooth.service ' . $aktiv : ''));
}

/**
 * Die Lage von Adapter und bluez fuer den Kasten oben (Verbesserungsbau
 * 30.09.2026, b1). Dieselben Quellen wie bl_adapterlage(); dazu die
 * Programmdatei bluetoothd (Paket bluez) und der Zustand von
 * bluetooth.service - Letzterer nur, wenn Adapter und bluetoothd da sind
 * (ohne Adapter startet systemd den Dienst ohnehin nicht, und so kostet ein
 * Seitenaufruf ohne Bluetooth keinen Prozessstart).
 */
function bl_bt_fakten($cfg)
{
    $f = array('soll' => (string) bl_cfg($cfg, 'adapter', 'hci0'),
               'sys' => is_dir('/sys/class/bluetooth'), 'adapter' => array(),
               'hardware' => false, 'sperre' => '', 'module' => array(),
               'bluetoothd' => '', 'dienst' => '');
    if ($f['sys']) {
        foreach ((array) @scandir('/sys/class/bluetooth') as $e) {
            if (is_string($e) && $e !== '.' && $e !== '..') { $f['adapter'][] = $e; }
        }
    } else {
        $f['hardware'] = bl_bt_hardware();
        if ($f['hardware']) {
            list($f['sperre'], $f['module']) = bl_bt_gesperrt();
        }
    }
    // Debian legt bluetoothd je nach Fassung an einen dieser Orte.
    foreach (array('/usr/libexec/bluetooth/bluetoothd', '/usr/lib/bluetooth/bluetoothd',
                   '/usr/sbin/bluetoothd') as $d) {
        if (is_file($d)) {
            $f['bluetoothd'] = $d;
            break;
        }
    }
    if ($f['adapter'] && $f['bluetoothd'] !== '') {
        $f['dienst'] = trim(bl_sh(bl_frist(3, 'systemctl is-active bluetooth') . ' 2>/dev/null'));
    }
    return $f;
}

/**
 * Was ist zu tun? Rueckgabe: Liste von array('grund' => Satz, 'befehl' => Befehl),
 * leer, wenn Adapter und bluez in Ordnung sind. Nur aus den Fakten - kein
 * Zugriff aufs System, damit jeder Zweig ohne Geraet pruefbar ist.
 * Der Befehl ist genau einer je Grund, zum Abtippen.
 */
function bl_bt_abhilfe($f)
{
    $aus = array();
    if (empty($f['sys']) || empty($f['adapter'])) {
        if (!empty($f['hardware']) && (string) $f['sperre'] !== '') {
            $aus[] = array('grund' => sprintf(bl_t('TEXT.BT_KASTEN_GESPERRT'), $f['sperre'],
                                              implode(', ', (array) $f['module'])),
                           'befehl' => 'sudo modprobe btbcm hci_uart && sudo systemctl start bluetooth');
        } elseif (!empty($f['hardware'])) {
            $aus[] = array('grund' => bl_t('TEXT.BT_KASTEN_KEIN_TREIBER'),
                           'befehl' => 'journalctl -k | grep -i blue');
        } elseif (!empty($f['sys'])) {
            $aus[] = array('grund' => bl_t('TEXT.BT_KASTEN_LEER'),
                           'befehl' => 'sudo systemctl restart bluetooth');
        } else {
            $aus[] = array('grund' => bl_t('TEXT.BT_KASTEN_KEIN_GERAET'),
                           'befehl' => 'ls /sys/class/bluetooth');
        }
    }
    if ((string) $f['bluetoothd'] === '') {
        $aus[] = array('grund' => bl_t('TEXT.BT_KASTEN_BLUEZ_FEHLT'),
                       'befehl' => 'sudo apt-get install bluez');
    } elseif (!empty($f['adapter'])
              && in_array((string) $f['dienst'], array('inactive', 'failed', 'deactivating'), true)) {
        $aus[] = array('grund' => sprintf(bl_t('TEXT.BT_KASTEN_DIENST_AUS'), $f['dienst']),
                       'befehl' => 'sudo systemctl enable --now bluetooth');
    }
    return $aus;
}

/**
 * Lage der ESPresense-Empfaenger (1.3.36). Gelesen aus dem Abbild des Dienstes (Schluessel
 * "espresense"). Haken: in der Frist "Abwesend nach" kam eine Meldung; Kreuz: Raumzuordnung oder MQTT
 * aus, oder seit dem Start keine bzw. keine frische Meldung; Strich: der Dienst hat keine Aussage.
 * Die Anmerkung nennt die Raeume mit dem Alter ihrer letzten Meldung und die gehoerten Kennungen
 * ohne Zuordnung - aus ihnen fuellt man die Zuordnung. Rueckgabe: array(zustand, anmerkung).
 */
function bl_es_lage($cfg, $status, $gilt, $grund)
{
    if (bl_cfg($cfg, 'raum', '0') !== '1') {
        return array(false, bl_t('PRUEF.ES_OHNE_RAUM'));
    }
    if (bl_cfg($cfg, 'mqtt', '1') !== '1') {
        return array(false, bl_t('PRUEF.ES_OHNE_MQTT'));
    }
    if (!$gilt) {
        return array(null, $grund);
    }
    $es = ($status && isset($status['espresense']) && is_array($status['espresense'])) ? $status['espresense'] : null;
    if ($es === null || empty($es['an'])) {
        return array(null, bl_t('PRUEF.ES_NOCH_NICHT'));
    }
    $praefix = isset($es['praefix']) ? (string) $es['praefix'] : 'espresense';
    $meldungen = isset($es['meldungen']) ? (int) $es['meldungen'] : 0;
    if ($meldungen === 0) {
        return array(false, sprintf(bl_t('PRUEF.ES_KEINE'), $praefix,
                                    isset($es['verworfen']) ? (int) $es['verworfen'] : 0));
    }
    $raeume = array();
    foreach ((isset($es['empfaenger']) && is_array($es['empfaenger']) ? $es['empfaenger'] : array()) as $r => $a) {
        $raeume[] = sprintf(bl_t('PRUEF.ES_RAUM'), (string) $r, (int) $a);
    }
    $alter = isset($es['alter']) ? (int) $es['alter'] : -1;
    $frist = max(30, (int) bl_cfg($cfg, 'abwesenheit_nach', '30'));
    $text = sprintf(bl_t('PRUEF.ES_LAGE'), $meldungen, count($raeume), implode(', ', $raeume), $alter, $frist);
    $unbekannt = (isset($es['unbekannt']) && is_array($es['unbekannt'])) ? $es['unbekannt'] : array();
    if ($unbekannt) {
        $text .= "\n" . sprintf(bl_t('PRUEF.ES_UNBEKANNT'), implode(', ', array_map('strval', $unbekannt)));
    }
    return array($alter >= 0 && $alter <= $frist, $text);
}

/**
 * Lage der Kopplung mit dem WiFi-Scanner (Verbesserungsbau 30.09.2026,
 * Anwesenheit-1). Gelesen aus dem Abbild des Dienstes (Schluessel "wlan").
 * Haken: der WiFi-Scanner meldet sich; Kreuz: er schweigt (es zaehlt nur BLE),
 * oder Zuordnung bzw. MQTT fehlen; Strich: der Dienst hat keine Aussage.
 * Rueckgabe: array(zustand, anmerkung).
 */
function bl_wlan_lage($cfg, $status, $gilt, $grund)
{
    if (bl_cfg($cfg, 'wlan_zuordnung', '') === '') {
        return array(false, bl_t('PRUEF.WLAN_OHNE_ZUORDNUNG'));
    }
    if (bl_cfg($cfg, 'mqtt', '1') !== '1') {
        return array(false, bl_t('PRUEF.WLAN_OHNE_MQTT'));
    }
    if (!$gilt) {
        return array(null, $grund);
    }
    $wl = ($status && isset($status['wlan']) && is_array($status['wlan'])) ? $status['wlan'] : null;
    if ($wl === null || empty($wl['an'])) {
        return array(null, bl_t('PRUEF.WLAN_NOCH_NICHT'));
    }
    $zeig = function ($w) {
        return $w === null ? '-' : (string) $w;
    };
    $pers = array();
    foreach ((isset($wl['personen']) && is_array($wl['personen']) ? $wl['personen'] : array()) as $pn => $pw) {
        if (!is_array($pw)) {
            continue;
        }
        $pers[] = sprintf(bl_t('PRUEF.WLAN_PERSON'), (string) $pn,
                          isset($pw['wlan_name']) ? (string) $pw['wlan_name'] : '?',
                          $zeig(isset($pw['ble']) ? $pw['ble'] : null),
                          $zeig(isset($pw['wlan']) ? $pw['wlan'] : null),
                          $zeig(isset($pw['gesamt']) ? $pw['gesamt'] : null),
                          $zeig(isset($pw['quelle']) ? $pw['quelle'] : null));
    }
    $liste = $pers ? "\n" . implode("\n", $pers) : '';
    $alter = isset($wl['alter']) ? (int) $wl['alter'] : -1;
    $frist = isset($wl['frist']) ? (int) $wl['frist'] : 0;
    if (!empty($wl['frisch'])) {
        return array(true, sprintf(bl_t('PRUEF.WLAN_FRISCH'), $alter, $frist) . $liste);
    }
    $g = isset($wl['grund']) ? (string) $wl['grund'] : '';
    if ($g === 'alt') {
        $warum = sprintf(bl_t('PRUEF.WLAN_GRUND_ALT'), $alter, $frist);
    } elseif ($g === 'ok') {
        $warum = sprintf(bl_t('PRUEF.WLAN_GRUND_OK'), isset($wl['ok']) && $wl['ok'] !== '' ? (string) $wl['ok'] : '?');
    } elseif ($g === 'mqtt') {
        $warum = bl_t('PRUEF.WLAN_OHNE_MQTT');
    } else {
        $warum = bl_t('PRUEF.WLAN_GRUND_NIE');
    }
    return array(false, sprintf(bl_t('PRUEF.WLAN_SCHWEIGT'), $warum) . $liste);
}

/**
 * Die Selbstpruefung.
 *
 * Zustand: true = Haken, false = Kreuz, null = nicht pruefbar (Strich).
 */
function bl_pruefzeilen($cfg, $tags)
{
    $p = bl_paths();
    $zeilen = array();
    $status = bl_status();
    $pid = bl_dienst_pid();
    $aktiv = 0;
    foreach ($tags as $t) { if ($t['aktiv'] === '1') { $aktiv++; } }

    // --- Dienst
    $zeilen[] = bl_zeile(bl_t('PRUEF.DIENST'), $pid > 0,
                         $pid > 0 ? 'PID ' . $pid : bl_t('PRUEF.DIENST_NEIN')
                         . (bl_soll_laufen() ? '' : ' ' . bl_t('PRUEF.DIENST_ANGEHALTEN')));

    // SEIT 1.3.20 (Pruefung 29.09.2026, O5): ohne laufenden Dienst oder mit
    // einem Abbild, das aelter ist als dreimal der Takt, ist jede Zeile, die
    // aus dem Abbild liest, "keine Aussage" - ein Strich mit Grund, nie ein
    // Haken. Bis 1.3.19 standen hier bei totem Dienst drei gruene Haken.
    list($gilt, $grund) = bl_abbild_lage($cfg, $pid);

    $alter = bl_status_alter();
    $zeilen[] = bl_zeile(bl_t('PRUEF.ABBILD'),
                         $alter < 0 ? null : ($gilt ? true : ($pid > 0 ? false : null)),
                         $alter < 0 ? bl_t('PRUEF.ABBILD_KEINS')
                                    : sprintf(bl_t('PRUEF.ABBILD_ALTER'), $alter)
                                      . ($gilt ? '' : ' - ' . $grund));

    // Die Frage, die bis 1.2.10 nicht beantwortet werden konnte: hoert der
    // Adapter ueberhaupt noch etwas? Die Zustandsdatei allein taugt dafuer
    // nicht - sie wird in jedem Durchlauf geschrieben.
    $stille = bl_stille();
    $grenze = max(60, (int) bl_cfg($cfg, 'wachhund_stille', '300'));
    $zeilen[] = bl_zeile(bl_t('PRUEF.EMPFANG'),
                         (!$gilt || $stille < 0) ? null : ($stille <= $grenze),
                         !$gilt ? $grund
                                : ($stille < 0 ? bl_t('PRUEF.EMPFANG_UNBEKANNT')
                                               : sprintf(bl_t('PRUEF.EMPFANG_VOR'), $stille)));

    if (!$gilt) {
        $zeilen[] = bl_zeile(bl_t('PRUEF.ADAPTER_OK'), null, $grund);
    } elseif ($status && isset($status['adapter_ok'])) {
        // Der Grund steht im Abbild (seit 1.3.12), damit hier nicht nur ein
        // Kreuz ohne Erklaerung stehen muss.
        $grund = isset($status['stoerung']) ? (string) $status['stoerung'] : '';
        $zeilen[] = bl_zeile(bl_t('PRUEF.ADAPTER_OK'), ((int) $status['adapter_ok']) === 1,
                             $grund !== '' ? bl_kuerzen($grund, 300)
                                           : (string) bl_cfg($cfg, 'adapter', 'hci0'));
    } else {
        $zeilen[] = bl_zeile(bl_t('PRUEF.ADAPTER_OK'), null, bl_t('PRUEF.ABBILD_KEINS'));
    }

    // --- Betriebsart
    if ($status && !empty($status['betriebsart'])) {
        $zeilen[] = bl_zeile(bl_t('PRUEF.BETRIEBSART'),
                             $gilt ? ($status['betriebsart'] === bl_cfg($cfg, 'betriebsart', 'signal')) : null,
                             $gilt ? sprintf(bl_t('PRUEF.BETRIEBSART_IST'),
                                             $status['betriebsart'],
                                             bl_cfg($cfg, 'betriebsart', 'signal'))
                                   : $grund);
    }

    // --- Die Frage, die alles andere erledigt, steht VOR den Modulen.
    list($ok, $meldung) = bl_adapterlage($cfg);
    $zeilen[] = bl_zeile(bl_t('PRUEF.ADAPTER_DA'), $ok, $meldung);

    // --- Pflichtzeilen der eigenen Oberflaeche (seit 1.3.20, Regeln/04; O7)
    list($ok, $meldung) = bl_reiter_lage();
    $zeilen[] = bl_zeile(bl_t('PRUEF.REITER'), $ok, $meldung);
    list($ok, $meldung) = schaubild_pruefzeile(require __DIR__ . '/schaubild_linie.php');
    $zeilen[] = bl_zeile(bl_t('SCHAUBILD.PRUEFUNG'), $ok, $meldung);
    list($ok, $meldung) = bl_aktiv_lage();
    $zeilen[] = bl_zeile(bl_t('PRUEF.AKTIV'), $ok, $meldung);
    list($ok, $meldung) = bl_konfig_lage();
    $zeilen[] = bl_zeile(bl_t('PRUEF.KONFIG_HEIL_FRAGE'), $ok, $meldung);

    // Ein Formular ohne Token ist ein Knopf ohne Wirkung - und zwar still.
    list($bl_tf_zahl, $bl_tf_ohne) = bl_token_lage();
    $zeilen[] = bl_zeile(bl_t('PRUEF.TOKEN'),
        $bl_tf_zahl > 0 && $bl_tf_ohne === 0,
        $bl_tf_zahl < 0
            ? bl_t('PRUEF.TOKEN_UNLESBAR')
            : sprintf(bl_t('PRUEF.TOKEN_BILANZ'), $bl_tf_zahl,
                      $bl_tf_zahl - $bl_tf_ohne, $bl_tf_ohne));

    // --- Werkzeuge und Module (je Aufruf 3 s Frist, seit 1.3.20 - O8)
    foreach (array('dbus', 'gi', 'paho.mqtt.client') as $m) {
        $r = bl_sh(bl_frist(3, 'python3 -c ' . escapeshellarg('import ' . $m)));
        $zeilen[] = bl_zeile(sprintf(bl_t('PRUEF.MODUL'), $m), trim($r) === '',
                             trim($r) === '' ? '' : bl_t('PRUEF.MODUL_FEHLT') . ' ' . bl_kuerzen(trim($r), 120));
    }
    $bt = trim(bl_sh('command -v bluetoothctl'));
    $zeilen[] = bl_zeile(bl_t('PRUEF.BLUETOOTHCTL'), $bt !== '', $bt);

    // --- Tags
    $zeilen[] = bl_zeile(bl_t('PRUEF.TAGS'), $aktiv > 0,
                         sprintf(bl_t('PRUEF.TAGS_ANZAHL'), count($tags), $aktiv));

    // Wechselnde Adressen: der haeufigste Anwenderfehler dieser Plugin-Art.
    $wechselnd = array();
    if ($status && !$gilt) {
        $zeilen[] = bl_zeile(bl_t('PRUEF.ADRESSTYP'), null, $grund);
    } elseif ($status) {
        foreach (bl_zustaende() as $k => $z) {
            if ($z['adresstyp'] === 'wechselnd') {
                $wechselnd[] = $z['name'] !== '' ? $z['name'] : $k;
            }
        }
        $zeilen[] = bl_zeile(bl_t('PRUEF.ADRESSTYP'), count($wechselnd) === 0,
                             $wechselnd ? implode(', ', $wechselnd) : '');
    } else {
        $zeilen[] = bl_zeile(bl_t('PRUEF.ADRESSTYP'), null, bl_t('PRUEF.ABBILD_KEINS'));
    }

    // --- MQTT
    $broker = bl_mqtt_broker();
    if (bl_cfg($cfg, 'mqtt', '1') === '1') {
        $zeilen[] = bl_zeile(bl_t('PRUEF.BROKER'), $broker !== '', $broker);
        $auto = bl_mqtt_autostart();
        $zeilen[] = bl_zeile(bl_t('PRUEF.AUTOSTART'), $auto,
                             $auto === null ? bl_t('PRUEF.AUTOSTART_UNBEKANNT') : '');
        if ($status) {
            $zeilen[] = bl_zeile(bl_t('PRUEF.MQTT_VERBUNDEN'),
                                 $gilt ? (((int) ($status['mqtt_verbunden'] ?? 0)) === 1) : null,
                                 $gilt ? sprintf(bl_t('PRUEF.MQTT_ZAHLEN'),
                                                 (int) ($status['mqtt_gesendet'] ?? 0),
                                                 (int) ($status['mqtt_verluste'] ?? 0))
                                       : $grund);
        }
        // Die Abo-Datei des Gateways (seit 1.3.20, MQTT 6).
        list($abo_pfad, $abo_da) = bl_abo_datei(bl_cfg($cfg, 'themenpraefix', 'blescanner'));
        $zeilen[] = bl_zeile(bl_t('PRUEF.ABO_DATEI'), $p['home'] === '' ? null : $abo_da,
                             $abo_pfad . ($abo_da ? '' : ' - ' . bl_t('PRUEF.ABO_DATEI_NEIN')));
    }

    // --- Anwesenheit mit dem WLAN-Scanner (Verbesserungsbau 30.09.2026, ab
    //     Werk aus): schweigt der WiFi-Scanner, zaehlt nur BLE - und diese
    //     Zeile sagt es. Ohne Kopplung gibt es die Zeile nicht.
    if (bl_cfg($cfg, 'wlan_kopplung', '0') === '1') {
        list($ok, $meldung) = bl_wlan_lage($cfg, $status, $gilt, $grund);
        $zeilen[] = bl_zeile(bl_t('PRUEF.WLAN'), $ok, $meldung);
    }

    // --- ESPresense-Empfaenger (1.3.36, ab Werk aus): ohne den Schalter gibt es die Zeile nicht.
    if (bl_cfg($cfg, 'espresense', '0') === '1') {
        list($ok, $meldung) = bl_es_lage($cfg, $status, $gilt, $grund);
        $zeilen[] = bl_zeile(bl_t('PRUEF.ES'), $ok, $meldung);
    }

    // --- Verbindungsart (seit 1.3.41, Punkt G2/G3): die Einstellung tls gegen den LoxBerry, und - laeuft der
    // Dienst - gegen das, womit er wirklich sendet (ms_verbindung im Abbild). tls '0' gegen einen LoxBerry mit
    // https ist rot mit Rat; umgedeutet wird nichts. Ein ungueltiger Wert ist rot. Ohne Miniserver ein Strich.
    $bl_vms = bl_miniserver($cfg);
    if (!$bl_vms) {
        $zeilen[] = bl_zeile(bl_t('PRUEF.VERBINDUNG'), null, bl_t('PRUEF.VB_KEIN_MS'));
    } else {
        $bl_vz = array();
        $bl_vok = true;
        $bl_dienst_vb = array();
        if ($gilt && $status && isset($status['ms_verbindung']) && is_array($status['ms_verbindung'])) {
            foreach ($status['ms_verbindung'] as $bl_d) {
                if (is_array($bl_d) && isset($bl_d['nr'])) { $bl_dienst_vb[(string) $bl_d['nr']] = $bl_d; }
            }
        }
        foreach ($bl_vms as $m) {
            $vb = $m['verbindung'];
            if ($vb['tls'] === null) {
                $bl_vok = false;
                $bl_vz[] = $m['name'] . ': ' . sprintf(bl_t('MANGEL.TLS'), bl_kuerzen((string) $vb['wahl'], 40));
                continue;
            }
            if ($vb['widerspruch']) {
                $bl_vok = false;
                $bl_vz[] = $m['name'] . ': ' . bl_t('TEXT.TLS_WIDERSPRUCH');
                continue;
            }
            $bl_soll = bl_ms_url($m, '');
            $bl_satz = sprintf(bl_t('PRUEF.VB_OK'), (string) $vb['wahl'], $vb['lb_https'] ? 'https' : 'http', $bl_soll);
            if (isset($bl_dienst_vb[$m['nr']])) {
                $bl_d = $bl_dienst_vb[$m['nr']];
                if (!array_key_exists('tls', $bl_d) || $bl_d['tls'] !== $vb['tls']
                    || (int) (isset($bl_d['port']) ? $bl_d['port'] : 0) !== (int) $vb['port']) {
                    $bl_vok = false;
                    $bl_satz .= ' ' . sprintf(bl_t('PRUEF.VB_DIENST_ANDERS'),
                        (isset($bl_d['tls']) && $bl_d['tls'] === true ? 'https' : 'http') . ':' . (int) (isset($bl_d['port']) ? $bl_d['port'] : 0));
                } else {
                    $bl_satz .= ' ' . bl_t('PRUEF.VB_DIENST_GLEICH');
                }
            } else {
                $bl_satz .= ' ' . bl_t('PRUEF.VB_OHNE_DIENST');
            }
            $bl_vz[] = $m['name'] . ': ' . $bl_satz;
        }
        $zeilen[] = bl_zeile(bl_t('PRUEF.VERBINDUNG'), $bl_vok, implode("\n", $bl_vz));
        foreach ($bl_vms as $m) {
            if ($m['tls'] === null) { continue; }
            list($bl_zs, $bl_zt) = mstls_pruefzeile($m['adresse'], $m['port'], $m['tls'], $m['verbindung']['wahl'] === '2', 'bl_t');
            $zeilen[] = bl_zeile(bl_t('MSTLS.PRUEF'), $bl_zs < 0 ? null : $bl_zs === 1, $m['name'] . ': ' . $bl_zt);
        }
    }
    // G4 (seit 1.3.41): hat der letzte Versuch des HTTP-Wegs eine Umleitung auf https getroffen? Die Zeile steht
    // nur in diesem Fall; der Dienst schreibt dann umleitung=1 ins Abbild.
    if ($gilt && $status && !empty($status['umleitung'])) {
        $zeilen[] = bl_zeile(bl_t('PRUEF.UMLEITUNG'), false, bl_t('PRUEF.UMLEITUNG_JA'));
    }

    // --- HTTP
    if (bl_cfg($cfg, 'http_push', '0') === '1') {
        $ms = $bl_vms;
        $zeilen[] = bl_zeile(bl_t('PRUEF.MINISERVER'), count($ms) > 0,
                             $ms ? $ms[0]['name'] . ' (' . $ms[0]['adresse'] . ')' : '');
        if ($status) {
            $offen = (int) ($status['push_offen'] ?? 0);
            $zeilen[] = bl_zeile(bl_t('PRUEF.PUSH_OFFEN'), $gilt ? ($offen === 0) : null,
                                 $gilt ? sprintf(bl_t('PRUEF.PUSH_ZAHLEN'), $offen,
                                                 (int) ($status['push_fehler'] ?? 0))
                                       : $grund);
        }
    }

    // --- Die Pruefungen, die die Prüfkette selbst nicht sieht
    list($ok, $meldung) = bl_leser_vergleich();
    $zeilen[] = bl_zeile(bl_t('PRUEF.LESER'), $ok, $meldung);

    list($ok, $meldung) = bl_vorgaben_vergleich();
    $zeilen[] = bl_zeile(bl_t('PRUEF.VORGABEN'), $ok, $meldung);

    list($ok, $meldung) = bl_themen_vergleich($cfg);
    $zeilen[] = bl_zeile(bl_t('PRUEF.THEMENLISTE'), $ok, $meldung);

    list($ok, $meldung) = bl_grenzen_vergleich();
    $zeilen[] = bl_zeile(bl_t('PRUEF.GRENZEN'), $ok, $meldung);

    list($ok, $meldung) = bl_formate_vergleich();
    $zeilen[] = bl_zeile(bl_t('PRUEF.FORMATE'), $ok, $meldung);

    list($ok, $meldung) = bl_retain_vergleich();
    $zeilen[] = bl_zeile(bl_t('PRUEF.RETAIN'), $ok, $meldung);

    // --- Gruppe 13 (1.3.28): Gateway-Namen, Befehlsbruecke, Lebenszeichen, IRK, Haus-Themen
    list($ok, $meldung) = bl_pruef_vorlage_mqtt($cfg, $tags);
    $zeilen[] = bl_zeile(bl_t('PRUEF.VORLAGE'), $ok, $meldung);
    list($ok, $meldung) = bl_pruef_namen($cfg, $tags);
    $zeilen[] = bl_zeile(bl_t('PRUEF.NAMEN'), $ok, $meldung);
    // Nachtwelle N4 (1.3.30): Haken unter MQTT-Gateway V2 (Musterprojekt-Zeilen der Namenstabelle, ohne Textthemen)
    list($ok, $meldung) = bl_v2_haken_lage($cfg, $tags);
    $zeilen[] = bl_zeile(bl_t('PRUEF.V2_HAKEN'), $ok === 2 ? null : ($ok === 1), $meldung);
    list($ok, $meldung) = bl_pruef_lebenszeichen($status, $gilt, $grund);
    $zeilen[] = bl_zeile(bl_t('PRUEF.LEBENSZEICHEN'), $ok, $meldung);
    list($ok, $meldung) = bl_pruef_reserviert($tags);
    $zeilen[] = bl_zeile(bl_t('PRUEF.RESERVIERT'), $ok, $meldung);
    list($ok, $meldung) = bl_pruef_bruecke($cfg);
    $zeilen[] = bl_zeile(bl_t('PRUEF.BRUECKE'), $ok, $meldung);
    list($ok, $meldung) = bl_pruef_bruecke_einrichtung($cfg);
    $zeilen[] = bl_zeile(bl_t('PRUEF.BRUECKE_EINRICHTUNG'), $ok, $meldung);
    list($ok, $meldung) = bl_pruef_praefix_bruecke($cfg);
    $zeilen[] = bl_zeile(bl_t('PRUEF.PRAEFIX_BRUECKE'), $ok, $meldung);
    // 1.3.50: faellt das Themen-Praefix auf einen gemeinsamen Bereich unter haus/ (Regeln/07)?
    $bl_hb = bl_pruef_praefix_haus($cfg);
    $zeilen[] = bl_zeile(bl_t('HAUSBEREICH.F_TEST'), $bl_hb[0] === 1 ? true : ($bl_hb[0] === 0 ? false : null), $bl_hb[1]);
    list($ok, $meldung) = bl_pruef_auftrag($cfg);
    $zeilen[] = bl_zeile(bl_t('PRUEF.AUFTRAG'), $ok, $meldung);
    list($ok, $meldung) = bl_pruef_irk($cfg, $tags, $status);
    $zeilen[] = bl_zeile(bl_t('PRUEF.IRK'), $ok, $meldung);
    // --- Gruppe 33 (1.3.29, E-E11): AES-CCM ueber den Weg des Dienstes, Bind-Keys, Lage je Thermometer
    list($ok, $ausgabe) = bl_python('bl_beacon.py', '--ccm', 10);
    $j = bl_json_aus($ausgabe);
    if (is_array($j) && isset($j['ok'])) {
        $zeilen[] = bl_zeile(bl_t('PRUEF.CCM'), (bool) $j['ok'],
                             sprintf(bl_t($j['ok'] ? 'TEST.CCM_OK' : 'TEST.CCM_FEHL'), (int) $j['faelle'],
                                     (string) $j['weg'], implode('; ', (array) $j['fehler'])));
    } else {
        $zeilen[] = bl_zeile(bl_t('PRUEF.CCM'), null, bl_kuerzen(trim($ausgabe), 200));
    }
    list($ok, $meldung) = bl_pruef_bindkey($tags, $status, $gilt);
    $zeilen[] = bl_zeile(bl_t('PRUEF.BINDKEY'), $ok, $meldung);
    foreach (bl_pruef_thermometer($tags, $gilt) as $bl_tz) {
        $zeilen[] = $bl_tz;
    }
    list($ok, $meldung) = bl_pruef_haus($cfg, $tags, $status, $gilt);
    $zeilen[] = bl_zeile(bl_t('PRUEF.HAUS'), $ok, $meldung);
    // 1.3.45: haus/klima je Thermometer - Wirkung am Broker zurueckgelesen
    list($ok, $meldung) = bl_pruef_haus_klima($cfg, $tags, $status, $gilt);
    $zeilen[] = bl_zeile(bl_t('PRUEF.HAUS_KLIMA'), $ok, $meldung);

    list($ok, $meldung) = bl_sprachen_vergleich();
    $zeilen[] = bl_zeile(bl_t('PRUEF.SPRACHEN'), $ok, $meldung);

    // --- Fassungsnummer
    $fassung = bl_fassung();
    $ausdatei = is_file($p['fassung'])
        ? trim((string) @file_get_contents($p['fassung'])) : '';
    if ($ausdatei === '') {
        $zeilen[] = bl_zeile(bl_t('PRUEF.FASSUNG'), null,
                             sprintf(bl_t('PRUEF.FASSUNG_KEINE'), $fassung !== '' ? $fassung : '–'));
    } else {
        $status_f = ($status && $gilt) ? (string) ($status['version'] ?? '') : '';
        $zeilen[] = bl_zeile(bl_t('PRUEF.FASSUNG'),
                             $status_f === '' ? null : ($status_f === $ausdatei),
                             sprintf(bl_t('PRUEF.FASSUNG_IST'), $ausdatei,
                                     $status_f !== '' ? $status_f : '?'));
    }

    // --- Python-Selbstpruefung
    // Eigene Frist: sie laedt das Dienstmodul und laeuft ihre Faelle durch;
    // in WSL gemessen (siehe Baubericht 1.3.20) unter 3 s. Haengt sie, weil
    // ein D-Bus-Aufruf nicht zurueckkommt, endet sie nach 10 s statt 60 s.
    list($ok, $ausgabe) = bl_python('bl_selbsttest.py', '--json', 10);
    $j = bl_json_aus($ausgabe);
    if (is_array($j) && isset($j['ok'])) {
        $zeilen[] = bl_zeile(bl_t('PRUEF.PYTHON_SELBSTTEST'),
                             ((int) $j['fehler']) === 0,
                             sprintf(bl_t('PRUEF.PYTHON_ZAHLEN'),
                                     (int) $j['ok'], (int) $j['fehler'],
                                     (int) $j['offen']));
    } else {
        $zeilen[] = bl_zeile(bl_t('PRUEF.PYTHON_SELBSTTEST'), null,
                             bl_kuerzen(trim($ausgabe), 200));
    }

    // --- Protokoll
    $logdatei = bl_log_file();
    if ($logdatei !== '') {
        $gr = (int) @filesize($logdatei);
        $kappung = max(16, (int) bl_cfg($cfg, 'log_kappung_kb', '500')) * 1024;
        $zeilen[] = bl_zeile(bl_t('PRUEF.PROTOKOLL'), $gr <= $kappung * 1.5,
                             sprintf(bl_t('PRUEF.PROTOKOLL_GROESSE'),
                                     round($gr / 1024), round($kappung / 1024)));
    }

    /* Gemeinsames Uhrmodul (Frage 95): Systemuhr gegen die Xiaomi-Cloud (nur beim Holen der Schluessel gefragt,
     * deshalb Hoechstalter 30 Tage, Entscheidung 106) - nur melden (null = offen). */
    list($uhr_s, $uhr_t) = uhr_pruefzeile(array('ordner' => $p['datadir'], 'dienst' => 'Xiaomi', 't' => 'bl_t',
        'hoechstalter_s' => 2592000));
    $uhr_z = bl_zeile(uhr_frage(array('t' => 'bl_t')), $uhr_s === 1 ? true : null, $uhr_t);
    $uhr_z['uhr'] = $uhr_s;
    $zeilen[] = $uhr_z;

    return $zeilen;
}

/* ==================================================================
 * Aktionen
 * ================================================================== */

function bl_test_ausfuehren($was, $zusatz = '')
{
    $p = bl_paths();
    list($cfg, $tags, $alt) = bl_config_read();

    switch ($was) {

        case 'selbsttest':
            $zeilen = bl_pruefzeilen($cfg, $tags);
            // Der Reiter zeigt nach der Umleitung diesen Stand, statt ihn
            // gleich noch einmal zu rechnen (seit 1.3.20, O8).
            bl_pruefzeilen_merken($zeilen);
            $t = '';
            $ok = $rot = $offen = 0;
            foreach ($zeilen as $z) {
                if ($z['zustand'] === true) { $zeichen = '[ok]'; $ok++; }
                elseif ($z['zustand'] === false) { $zeichen = '[XX]'; $rot++; }
                else { $zeichen = '[--]'; $offen++; }
                $t .= sprintf("%-4s %s%s\n", $zeichen, $z['text'],
                              $z['anmerkung'] !== '' ? "\n       " . str_replace("\n", "\n       ", $z['anmerkung']) : '');
            }
            $t .= "\n" . sprintf(bl_t('TEST.BILANZ'), $ok, $rot, $offen);
            return array(bl_t('TEST.T_SELBSTTEST'), $t);

        case 'status':
            $pid = bl_dienst_pid();
            $alter = bl_status_alter();
            $stille = bl_stille();
            $s = bl_status();
            $aktiv = 0;
            foreach ($tags as $t2) { if ($t2['aktiv'] === '1') { $aktiv++; } }
            $t  = sprintf("%-22s %s\n", bl_t('TEST.F_DIENST'),
                          $pid ? sprintf(bl_t('TEST.LAEUFT_PID'), $pid) : bl_t('TEST.LAEUFT_NICHT'));
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_FASSUNG'), bl_fassung());
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_SCANNER'),
                          $s ? (string) ($s['scanner'] ?? '?') : '?');
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_BETRIEBSART'),
                          $s ? (string) ($s['betriebsart'] ?? '?') : '?');
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_ABBILD'),
                          $alter < 0 ? bl_t('TEST.NICHT_VORHANDEN')
                                     : sprintf(bl_t('TEST.SEKUNDEN_ALT'), $alter));
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_EMPFANG'),
                          $stille < 0 ? bl_t('TEST.NICHT_VORHANDEN')
                                      : sprintf(bl_t('TEST.VOR_SEKUNDEN'), $stille));
            $t .= sprintf("%-22s %d / %d\n", bl_t('TEST.F_TAGS'), $aktiv, count($tags));
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_ADAPTER'), bl_cfg($cfg, 'adapter', 'hci0'));
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_MQTT'),
                          bl_cfg($cfg, 'mqtt', '1') === '1' ? bl_t('TEXT.EIN') : bl_t('TEXT.AUS'));
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_HTTP'),
                          bl_cfg($cfg, 'http_push', '0') === '1' ? bl_t('TEXT.EIN') : bl_t('TEXT.AUS'));
            $t .= "\n";
            if ($alt) {
                $t .= bl_t('TEST.ALTES_FORMAT') . "\n\n";
            }
            if (!$pid) {
                $t .= bl_t('TEST.DIENST_TOT') . "\n\n";
            } elseif ($stille >= 0 && $stille > max(60, (int) bl_cfg($cfg, 'wachhund_stille', '300'))) {
                $t .= sprintf(bl_t('TEST.KEIN_EMPFANG'), $stille) . "\n\n";
            }
            $t .= bl_sh('ps -o pid,etime,rss,args -C python3 2>/dev/null | grep -iE "ble_scanner_ng|PID"');
            return array(bl_t('TEST.T_STATUS'), trim($t) !== '' ? $t : bl_t('TEST.KEINE_ANGABEN'));

        case 'sichtbar':
            $s = bl_status();
            if (!$s) {
                return array(bl_t('TEST.T_SICHTBAR'), bl_t('TEST.KEIN_ABBILD'));
            }
            $t = sprintf(bl_t('TEST.STAND_VOR'), bl_status_alter()) . "\n\n";
            list($gilt, $grund) = bl_abbild_lage($cfg, bl_dienst_pid());
            if (!$gilt) {
                $t .= $grund . "\n\n";   // seit 1.3.20 (O5): keine Aussage ueber jetzt
            }
            $t .= sprintf("%-19s %6s %6s  %-11s %-22s %s\n", 'MAC', 'RSSI', 'Ø',
                          bl_t('TEST.SP_ADRESSE'), bl_t('TEST.SP_NAME'), bl_t('TEST.SP_ZULETZT'));
            $t .= str_repeat('-', 84) . "\n";
            foreach (($s['sichtbar'] ?? array()) as $g) {
                $t .= sprintf("%-19s %6s %6s  %-11s %-22s %s\n",
                    $g['mac'],
                    $g['rssi'] === null ? '-' : $g['rssi'],
                    isset($g['rssi_avg']) && $g['rssi_avg'] !== null ? $g['rssi_avg'] : '-',
                    bl_t('ADRESSTYP.' . strtoupper($g['adresstyp'] ?? 'unbekannt')),
                    bl_kuerzen((string) ($g['name'] ?? ''), 22),
                    sprintf(bl_t('TEST.VOR_SEKUNDEN'), (int) $g['seit']));
            }
            if (!($s['sichtbar'] ?? array())) {
                $t .= bl_t('TEST.NICHTS_GESEHEN');
            }
            return array(bl_t('TEST.T_SICHTBAR'), $t);

        case 'tags':
            $s = bl_status();
            if (!$tags) {
                return array(bl_t('TEST.T_TAGS'), bl_t('TEST.KEIN_TAG'));
            }
            // Ohne laufenden Dienst oder mit altem Abbild: keine Aussage (O5).
            list($gilt, $grund) = bl_abbild_lage($cfg, bl_dienst_pid());
            $t = $gilt ? '' : $grund . "\n\n";
            $t .= sprintf("%-24s %-20s %-6s %5s %6s %5s %s\n",
                bl_t('TEST.SP_KENNUNG'), bl_t('TEST.SP_NAME'), bl_t('TEST.SP_AKTIV'),
                bl_t('TEST.SP_DA'), 'RSSI', bl_t('TEST.SP_STUFE'), bl_t('TEST.SP_ZULETZT'));
            $t .= str_repeat('-', 92) . "\n";
            $zustand = bl_zustaende();
            foreach ($tags as $tag) {
                $z = $zustand[$tag['kennung']] ?? null;
                $t .= sprintf("%-24s %-20s %-6s %5s %6s %5s %s\n",
                    bl_kuerzen($tag['kennung'], 24),
                    bl_kuerzen($tag['name'], 20),
                    $tag['aktiv'] === '1' ? bl_t('TEXT.JA') : bl_t('TEXT.NEIN'),
                    ($z && $gilt) ? ($z['anwesend'] ? bl_t('TEXT.JA') : bl_t('TEXT.NEIN')) : '?',
                    ($z && $gilt && $z['rssi'] !== null) ? $z['rssi'] : '-',
                    ($z && $gilt) ? $z['stufe'] : '-',
                    $z && !empty($z['zuletzt']) ? date('d.m. H:i:s', (int) $z['zuletzt']) : '-');
            }
            if (!$s) {
                $t .= "\n" . bl_t('TEST.KEIN_ABBILD_KURZ');
            }
            return array(bl_t('TEST.T_TAGS'), $t);

        case 'themen':
            // B25 (Gruppe 13): aus bl_mqtt_namen() - derselben Quelle wie die Namenstabelle im Reiter Einbindung.
            // Bis 1.3.27 fehlten hier last_seen_ts, anwesend_gesamt, quelle, sensor/* und scanner/...
            $praefix = bl_cfg($cfg, 'themenpraefix', 'blescanner');
            $t = bl_t('TEST.THEMEN_KOPF') . "\n\n";
            $wer = null;
            $aktive = 0;
            foreach ($tags as $tag) { if ($tag['aktiv'] === '1') { $aktive++; } }
            foreach (bl_mqtt_namen($cfg, $tags) as $z) {
                if ($z['wer'] !== $wer) {
                    $wer = $z['wer'];
                    $t .= "\n" . ($wer !== '' ? '  ' . $wer : '  ' . bl_t('TEST.THEMEN_ALLGEMEIN')) . "\n";
                }
                $t .= sprintf("    %-48s %-4s %-2s %s\n", $praefix . '/' . $z['thema'],
                              $z['text'] ? 'Text' : 'Zahl', $z['v2'], bl_t($z['s']));
            }
            $t .= "\n    " . $praefix . "/befehl/<Name>/quittung, " . $praefix . "/status/befehle - " . bl_t('TEST.THEMEN_BRUECKE') . "\n";
            if (!$aktive) {
                $t .= "\n" . bl_t('TEST.KEIN_AKTIVER_TAG');
            }
            return array(bl_t('TEST.T_THEMEN'), $t);

        case 'verlauf':
            $v = bl_verlauf_lesen(24);
            if (!$v['vorhanden']) {
                return array(bl_t('TEST.T_VERLAUF'), bl_t('TEST.KEIN_VERLAUF'));
            }
            $t = bl_t('TEST.VERLAUF_KOPF') . "\n\n";
            $t .= sprintf("%-20s %6s %6s %10s %s\n", bl_t('TEST.SP_NAME'),
                          bl_t('TEST.SP_KOMMT'), bl_t('TEST.SP_GEHT'),
                          bl_t('TEST.SP_LUECKE'), bl_t('TEST.SP_EMPFEHLUNG'));
            $t .= str_repeat('-', 78) . "\n";
            foreach ($v['je_zweig'] as $zweig => $s) {
                $empf = $s['luecke_max'] > 0
                    ? sprintf(bl_t('TEST.EMPFEHLUNG'), max(30, (int) ceil($s['luecke_max'] * 2 / 10) * 10))
                    : bl_t('TEST.ZU_WENIG_DATEN');
                $t .= sprintf("%-20s %6d %6d %8d s %s\n",
                              bl_kuerzen($s['name'] !== '' ? $s['name'] : $zweig, 20),
                              $s['kommt'], $s['geht'], $s['luecke_max'], $empf);
            }
            $t .= "\n" . sprintf(bl_t('TEST.VERLAUF_ZEILEN'), count($v['zeilen'])) . "\n\n";
            foreach (array_slice(array_reverse($v['zeilen']), 0, 40) as $z) {
                $t .= sprintf("  %s  %-20s %-6s %s\n", date('d.m. H:i:s', $z['zeit']),
                              bl_kuerzen($z['name'], 20), $z['ereignis'],
                              $z['rssi'] === null ? '' : $z['rssi'] . ' dBm');
            }
            return array(bl_t('TEST.T_VERLAUF'), $t);

        case 'bluetooth':
            $adapter = bl_cfg($cfg, 'adapter', 'hci0');
            $t = sprintf(bl_t('TEST.BT_GESUCHT'), $adapter) . "\n\n";
            $t .= "--- bluetoothctl list ---\n" . bl_sh(bl_frist(8, 'bluetoothctl list')) . "\n\n";
            $t .= "--- bluetoothctl show ---\n" . bl_sh(bl_frist(8, 'bluetoothctl show')) . "\n\n";
            $t .= "--- bluetooth.service ---\n"
                . bl_sh('systemctl is-active bluetooth 2>/dev/null; systemctl is-enabled bluetooth 2>/dev/null') . "\n\n";
            $t .= "--- dmesg | grep -i blue ---\n"
                . bl_sh('dmesg 2>/dev/null | grep -i blue | tail -8') . "\n\n";
            $t .= "--- id loxberry ---\n" . bl_sh('id loxberry') . "\n";
            $t .= "\n" . bl_t('TEST.BT_HINWEIS');
            return array(bl_t('TEST.T_BLUETOOTH'), $t);

        case 'btein':
            // Eingebautes Bluetooth einschalten. Drei Dinge muessen stimmen,
            // und jedes wird EINZELN gesagt - "hat nicht geklappt" schickt
            // sonst auf die Suche an der falschen Stelle.
            $helfer = bl_bt_helfer();
            if (!is_file($helfer)) {
                // Ohne postroot.sh gibt es den Helfer nicht. Das passiert bei
                // einer Installation, die vor 1.3.12 gemacht wurde: die
                // sudo-Regel und der Helfer kommen erst beim naechsten
                // Einspielen dazu. Dann bleiben die Befehle als Text.
                return array(bl_t('TEST.T_BTEIN'),
                             sprintf(bl_t('TEST.BTEIN_OHNE_HELFER'), $helfer)
                             . "\n\n" . bl_t('TEST.BTEIN_VON_HAND'));
            }
            $t = sprintf(bl_t('TEST.BTEIN_RUFE'), $helfer) . "\n\n";
            $t .= bl_sh('sudo -n ' . escapeshellarg($helfer)) . "\n";
            // WIRKUNGSPRUEFUNG, nicht Zuversicht: nach dem Aufruf wird die
            // Lage neu gemessen. Der Helfer kann "geladen" melden und hci0
            // trotzdem ausbleiben - etwa wenn die Firmware fehlt.
            clearstatcache();
            list($da, $grund) = bl_adapterlage($cfg);
            $t .= "\n" . ($da ? bl_t('TEST.BTEIN_OK') : bl_t('TEST.BTEIN_NICHTS'))
                . "\n" . $grund . "\n";
            if ($da) {
                // Der Dienst hat beim Start vermutlich noch keinen Adapter
                // gesehen. Ohne diesen Hinweis wartet der Anwender auf Werte,
                // die erst nach einem Neustart des Dienstes kommen.
                $t .= "\n" . bl_t('TEST.BTEIN_DIENST') . "\n";
            }
            $t .= "\n" . bl_t('TEST.BTEIN_NUR_BIS_NEUSTART');
            return array(bl_t('TEST.T_BTEIN'), $t);

        case 'konfig':
            $t = bl_t('TEST.F_DATEI') . ': ' . $p['config'] . "\n\n";
            if (is_file($p['config'])) {
                $t .= (string) @file_get_contents($p['config']);
                $t .= "\n" . sprintf(bl_t('TEST.RECHTE'),
                                     substr(sprintf('%o', @fileperms($p['config'])), -4));
            } else {
                $t .= bl_t('TEST.KEINE_DATEI') . "\n\n";
                foreach (bl_defaults() as $k => $v) {
                    $t .= $k . '=' . $v . "\n";
                }
            }
            return array(bl_t('TEST.T_KONFIG'), $t);

        case 'umgebung':
            $t  = sprintf("%-14s %s\n", 'PHP', PHP_VERSION);
            $t .= sprintf("%-14s %s\n", 'LBHOMEDIR', $p['home'] !== '' ? $p['home'] : '-');
            $t .= sprintf("%-14s %s\n", 'Plugin', $p['plugin']);
            $t .= sprintf("%-14s %s\n", 'bin', $p['bindir']);
            $t .= sprintf("%-14s %s\n", 'log', $p['logdir']);
            $t .= sprintf("%-14s %s\n", 'data', $p['datadir']);
            $t .= sprintf("%-14s %s\n", 'config', $p['config']);
            $t .= sprintf("%-14s %s\n", 'status', $p['status']);
            $t .= "\n" . bl_sh('python3 --version') . "\n\n";
            $t .= bl_t('TEST.MODULE') . "\n";
            foreach (array('dbus', 'gi', 'paho.mqtt.client') as $m) {
                $r = bl_sh('python3 -c ' . escapeshellarg('import ' . $m));
                $t .= sprintf("  %-20s %s\n", $m,
                              $r === '' ? bl_t('TEST.VORHANDEN') : bl_t('TEST.FEHLT'));
            }
            $t .= "\n" . bl_t('TEST.WERKZEUGE') . "\n";
            foreach (array('bluetoothctl', 'python3', 'timeout') as $w) {
                $t .= sprintf("  %-20s %s\n", $w,
                              trim(bl_sh('command -v ' . escapeshellarg($w))) ?: bl_t('TEST.FEHLT'));
            }
            $t .= "\n" . bl_t('TEST.NACHINSTALLIEREN');
            return array(bl_t('TEST.T_UMGEBUNG'), $t);

        case 'mqttinfo':
            $broker = bl_mqtt_broker();
            $auto = bl_mqtt_autostart();
            $s = bl_status();
            $t  = sprintf("%-22s %s\n", bl_t('TEST.F_BROKER'),
                          $broker !== '' ? $broker : bl_t('TEST.NICHT_GEFUNDEN'));
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_AUTOSTART'),
                          $auto === null ? '?' : ($auto ? bl_t('TEXT.EIN') : bl_t('TEXT.AUS')));
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_MQTT'),
                          bl_cfg($cfg, 'mqtt', '1') === '1' ? bl_t('TEXT.EIN') : bl_t('TEXT.AUS'));
            $t .= sprintf("%-22s %s\n", bl_t('TEST.F_PRAEFIX'),
                          bl_cfg($cfg, 'themenpraefix', 'blescanner'));
            if ($s) {
                $t .= sprintf("%-22s %s\n", bl_t('TEST.F_VERBUNDEN'),
                              ((int) ($s['mqtt_verbunden'] ?? 0)) === 1 ? bl_t('TEXT.JA') : bl_t('TEXT.NEIN'));
                $t .= sprintf("%-22s %d\n", bl_t('TEST.F_GESENDET'), (int) ($s['mqtt_gesendet'] ?? 0));
                $t .= sprintf("%-22s %d\n", bl_t('TEST.F_VERLUSTE'), (int) ($s['mqtt_verluste'] ?? 0));
                if (!empty($s['themen'])) {
                    $t .= "\n" . bl_t('TEST.THEMEN_LIVE') . "\n";
                    foreach ($s['themen'] as $th) {
                        $t .= '  ' . bl_cfg($cfg, 'themenpraefix', 'blescanner') . '/' . $th . "\n";
                    }
                }
            }
            if ($broker === '') {
                $t .= "\n" . bl_t('TEST.KEIN_GATEWAY');
            }
            $t .= "\n" . sprintf(bl_t('TEST.MITLESEN'), bl_cfg($cfg, 'themenpraefix', 'blescanner'));
            return array(bl_t('TEST.T_MQTT'), $t);

        case 'probewert':
            $ms = bl_miniserver($cfg);
            if (!$ms) {
                return array(bl_t('TEST.T_PROBEWERT'), bl_t('TEST.KEIN_MINISERVER'));
            }
            $kennung = trim((string) bl_cfg($cfg, 'loxberry_id', ''));
            $name = $kennung . 'BLE_SELBSTTEST';
            $t = '';
            foreach ($ms as $m) {
                // Seit 1.3.41 (Punkt G): Schema und Port aus der Einstellung tls (bl_ms_url()), keiner Umleitung
                // wird gefolgt (bl_ms_kontext()). Ein ungueltiger Wert sendet nichts.
                if ($m['tls'] === null) {
                    $t .= $m['name'] . ' (' . $m['adresse'] . ")\n  "
                        . sprintf(bl_t('MANGEL.TLS'), bl_kuerzen((string) $m['verbindung']['wahl'], 40)) . "\n\n";
                    continue;
                }
                $url = bl_ms_url($m, 'dev/sps/io/' . rawurlencode($name) . '/1');
                $t .= $m['name'] . ' (' . $m['adresse'] . ':' . $m['port'] . ")\n";
                $t .= '  ' . $url . "\n";
                $kopf = "User-Agent: LoxBerry-BLE-Scanner-NG/" . bl_fassung() . "\r\nAccept: */*\r\n";
                if ($m['user'] !== '') {
                    $kopf .= 'Authorization: Basic '
                           . base64_encode($m['user'] . ':' . $m['pass']) . "\r\n";
                }
                $bl_ko = bl_ms_kontext($m, $kopf, 5);
                if ($bl_ko === null) {
                    $t .= '  ' . bl_t('MSTLS.E_STRENG') . "\n\n";
                    continue;
                }
                $ctx = stream_context_create($bl_ko);
                // Seit 1.3.19 ueber fopen und stream_get_meta_data (Muster 14 der
                // Nachlese): die magische Kopfzeilenvariable, die file_get_contents
                // hinterlaesst, meldet PHP 8.5 schon beim Uebersetzen als
                // "Deprecated". wrapper_data traegt dieselben Zeilen - bei einer
                // Weiterleitung alle Antworten, die erste Zeile zuerst -, in
                // PHP 7.4 bis 8.5 gleich; mit ignore_errors oeffnet fopen auch
                // 4xx und 5xx. Vorher/nachher gleich gemessen
                // (Pruefung-BLE-Scanner-1.3.19, messe_http.sh).
                $antwort = false;
                $kopfzeile = '';
                $bl_ort = '';
                $fh = @fopen($url, 'rb', false, $ctx);
                if ($fh !== false) {
                    $antwort = stream_get_contents($fh);
                    $meta = stream_get_meta_data($fh);
                    fclose($fh);
                    if (isset($meta['wrapper_data'][0]) && is_string($meta['wrapper_data'][0])) {
                        $kopfzeile = $meta['wrapper_data'][0];
                    }
                    // 1.3.41 (G4): die Location einer Umleitung (follow_location 0 - es ist die erste Antwort).
                    foreach ((isset($meta['wrapper_data']) && is_array($meta['wrapper_data'])) ? $meta['wrapper_data'] : array() as $bl_z) {
                        if (is_string($bl_z) && stripos($bl_z, 'Location:') === 0) {
                            $bl_ort = trim(substr($bl_z, 9));
                        }
                    }
                }
                if ($antwort === false && $kopfzeile === '') {
                    $t .= '  ' . bl_t('TEST.PROBE_KEINE_ANTWORT') . "\n\n";
                } else {
                    $t .= '  ' . $kopfzeile . "\n";
                    if (preg_match('#^HTTP/\S+\s+(301|302|307|308)\b#', $kopfzeile) && stripos($bl_ort, 'https://') === 0) {
                        $t .= '  ' . bl_t('TEST.PROBE_UMLEITUNG') . "\n";
                    }
                    $t .= '  ' . bl_kuerzen(trim((string) $antwort), 200) . "\n\n";
                }
            }
            $t .= sprintf(bl_t('TEST.PROBE_HINWEIS'), $name);
            return array(bl_t('TEST.T_PROBEWERT'), $t);

        case 'testmodus':
            $kennung = trim((string) $zusatz);
            if ($kennung === '') {
                return array(bl_t('TEST.T_TESTMODUS'), bl_t('TEST.TESTMODUS_OHNE_TAG'));
            }
            $grund = bl_steuern('testmodus', $kennung, 60);
            return array(bl_t('TEST.T_TESTMODUS'),
                         $grund === '' ? sprintf(bl_t('TEST.TESTMODUS_LAEUFT'), $kennung)
                                       : $grund);

        case 'kalibrieren':
            $kennung = trim((string) $zusatz);
            if ($kennung === '') {
                return array(bl_t('TEST.T_KALIBRIEREN'), bl_t('TEST.TESTMODUS_OHNE_TAG'));
            }
            $grund = bl_steuern('kalibrierung', $kennung, 10);
            return array(bl_t('TEST.T_KALIBRIEREN'),
                         $grund === '' ? bl_t('TEST.KALIBRIERUNG_LAEUFT') : $grund);

        case 'batterie':
            // F4 (Gruppe 13): ohne "Batteriestand ueber eine Verbindung lesen" oder ohne Tag mit "Batterie lesen"
            // tat der Auftrag nichts und meldete trotzdem "angefordert".
            $bl_mit = false;
            foreach ($tags as $bl_tb) {
                if ($bl_tb['aktiv'] === '1' && isset($bl_tb['opt']['batt']) && $bl_tb['opt']['batt'] === '1') { $bl_mit = true; }
            }
            if (bl_cfg($cfg, 'batterie', '0') !== '1' || !$bl_mit) {
                return array(bl_t('TEST.T_BATTERIE'), bl_t('TEST.BATTERIE_AUS'));
            }
            $grund = bl_steuern('batterie');
            return array(bl_t('TEST.T_BATTERIE'),
                         $grund === '' ? bl_t('TEST.BATTERIE_ANGEFORDERT') : $grund);

        case 'start':
            $a = bl_dienst('start');
            $pid = bl_dienst_pid();
            return array(bl_t('TEST.T_START'),
                         ($a !== '' ? $a . "\n\n" : '')
                         . ($pid ? sprintf(bl_t('TEST.JETZT_PID'), $pid)
                                 : bl_t('TEST.START_FEHLGESCHLAGEN')));

        case 'restart':
            $a = bl_dienst('restart');
            $pid = bl_dienst_pid();
            return array(bl_t('TEST.T_RESTART'),
                         ($a !== '' ? $a . "\n\n" : '')
                         . ($pid ? sprintf(bl_t('TEST.JETZT_PID'), $pid)
                                 : bl_t('TEST.START_FEHLGESCHLAGEN')));

        case 'stop':
            $a = bl_dienst('stop');
            return array(bl_t('TEST.T_STOP'),
                         ($a !== '' ? $a . "\n\n" : '')
                         . (bl_dienst_pid() ? bl_t('TEST.STOP_LAEUFT_NOCH')
                                            : bl_t('TEST.STOP_OK')));
    }

    return array(bl_t('TEST.T_UNBEKANNT'), bl_t('TEST.UNBEKANNTE_AKTION'));
}
