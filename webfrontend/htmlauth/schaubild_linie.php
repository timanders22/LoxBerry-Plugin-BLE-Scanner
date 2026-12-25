<?php
/** Schaubild der Linie: was gezeigt und bedient wird. Zeichnen, Pruefen und Senden macht schaubild.php. */
if (!function_exists('bl_config_read')) { require_once __DIR__ . '/bl_lib.php'; }
if (PHP_SAPI !== 'cli' && realpath((string) $_SERVER['SCRIPT_FILENAME']) === realpath(__FILE__)) { http_response_code(403); exit; }

if (!function_exists('bl_schaubild')) {

function bl_schaubild()
{
    $L = bl_schaubild_linie();
    list($c, $tags) = bl_config_read();
    $st = bl_status();
    $zu = bl_zustaende();
    $jetzt = time();
    $stand = $st && isset($st['zeit']) ? (int) $st['zeit'] : null;
    $alt = 3 * max(30, (int) bl_cfg($c, 'intervall', '5'));
    $frisch = $stand !== null && $jetzt - $stand <= $alt;
    $frist = (int) bl_cfg($c, 'abwesenheit_nach', '30');
    $je = array();
    foreach (bl_verlauf_lesen(168, 200000)['zeilen'] as $e) { $je[$e['zweig']][] = $e; }
    $spuren = array();
    $reihen = array();
    $pausen = array();
    foreach (bl_schaubild_tags($tags) as $zweig => $t) {
        $name = $t['name'] !== '' ? $t['name'] : $zweig;
        $z = isset($zu[$t['kennung']]) ? $zu[$t['kennung']] : null;
        $da = $z !== null ? (int) $z['anwesend'] : -1;
        $dbm = $da === 1 ? ($z['rssi_avg'] !== null ? $z['rssi_avg'] : $z['rssi']) : null;
        $ev = isset($je[$zweig]) ? $je[$zweig] : array();
        $unter = !$frisch || $da < 0 ? bl_t('BILD.OHNE') : ($da === 0 ? bl_t('BILD.WEG') : ($dbm !== null ? str_replace(' ', "\xC2\xA0", schaubild_mit((float) $dbm, array('einheit' => 'dBm', 'stellen' => 0), $L)) : bl_t('BILD.DA')));
        $spuren[] = array('name' => $name, 'unter' => $unter, 'strecken' => bl_schaubild_strecken($ev, $z, $jetzt - 86400, $jetzt, $stand, $frisch));
        $p = array();
        $ging = null;
        $eigen = isset($t['opt']['abw']) && $t['opt']['abw'] !== '';
        foreach ($ev as $e) {
            if ($e['rssi'] !== null) { $p[] = array($e['zeit'], (float) $e['rssi']); }
            if ($e['ereignis'] === 'geht') { $ging = $e['zeit']; continue; }
            $weg = $ging !== null ? $e['zeit'] - $ging : 0;
            if ($weg > 0 && $weg <= 600 && !$eigen) {
                $pausen[] = array($ging, array('name' => schaubild_wochentag($ging, $L), 'text' => schaubild_wochentag($ging, $L) . ' ' . date('H:i', $ging) . ' ' . $name, 'wert' => $weg + $frist));
            }
            $ging = null;
        }
        if ($frisch && $dbm !== null) { $p[] = array($stand, (float) $dbm); }
        if ($p && count($reihen) < 8) { $reihen[] = array('name' => $name, 'punkte' => $p); }
    }
    usort($pausen, function ($a, $b) { return $a[0] - $b[0]; });
    $mit = bl_cfg($c, 'ereignisse', '1') === '1';
    $teile = array(
        array('art' => 'zeitleiste', 'id' => 'anwesend', 'titel' => bl_t('BILD.T_ANWESEND'), 'text' => bl_t($mit ? 'BILD.X_ANWESEND' : 'BILD.X_OHNE_EREIGNISSE'), 'von' => $jetzt - 86400, 'bis' => $jetzt,
            'spuren' => $spuren, 'legende' => array('gut' => bl_t('BILD.DA'), 'grau' => bl_t('BILD.OHNE')), 'leer' => bl_t('BILD.LEER_TAGS')),
        array('art' => 'verlauf', 'id' => 'empfang', 'titel' => bl_t('BILD.T_EMPFANG'), 'text' => bl_t('BILD.X_EMPFANG'), 'einheit' => 'dBm', 'von' => $jetzt - 7 * 86400, 'bis' => $jetzt, 'luecke' => 1,
            'reihen' => $reihen, 'leer' => bl_t($mit ? 'BILD.LEER_EMPFANG' : 'BILD.X_OHNE_EREIGNISSE'),
            'linien' => array(array('name' => bl_t('BILD.R_NAH'), 'wert' => (float) bl_cfg($c, 'rssi_nah', '-65'), 'art' => 'gut', 'regler' => 'rssi_nah'),
                              array('name' => bl_t('BILD.R_MITTEL'), 'wert' => (float) bl_cfg($c, 'rssi_mittel', '-85'), 'art' => 'warn', 'regler' => 'rssi_mittel'))),
        array('art' => 'balken', 'id' => 'pausen', 'titel' => bl_t('BILD.T_PAUSEN'), 'text' => bl_t('BILD.X_PAUSEN'), 'einheit' => 's', 'balken' => array_slice(array_column($pausen, 1), -40),
            'leer' => bl_t($mit ? 'BILD.LEER_PAUSEN' : 'BILD.X_OHNE_EREIGNISSE'),
            'linien' => array(array('name' => bl_t('BILD.R_ABWESEND'), 'wert' => $frist, 'regler' => 'abwesenheit_nach', 'zaehlen' => 'unter'))));
    $regler = array(
        array('id' => 'rssi_nah', 'name' => bl_t('BILD.R_NAH'), 'einstellung' => true, 'art' => 'ganz', 'min' => -120, 'max' => 0, 'einheit' => 'dBm', 'wert' => (int) bl_cfg($c, 'rssi_nah', '-65'), 'hilfe' => bl_t('BILD.H_NAH')),
        array('id' => 'rssi_mittel', 'name' => bl_t('BILD.R_MITTEL'), 'einstellung' => true, 'art' => 'ganz', 'min' => -120, 'max' => 0, 'einheit' => 'dBm', 'wert' => (int) bl_cfg($c, 'rssi_mittel', '-85'), 'hilfe' => bl_t('BILD.H_MITTEL')),
        array('id' => 'abwesenheit_nach', 'name' => bl_t('BILD.R_ABWESEND'), 'einstellung' => true, 'art' => 'ganz', 'min' => 5, 'max' => max(600, $frist), 'einheit' => 's', 'wert' => $frist, 'hilfe' => bl_t('BILD.H_ABWESEND')));
    $wahl = bl_schaubild_wahl($tags);
    if ($wahl) {
        $regler[] = array('id' => 'testmodus', 'name' => bl_t('BILD.B_TESTMODUS'), 'befehl' => 'testmodus', 'werte' => $wahl, 'wert' => key($wahl), 'rueckmeldung' => false, 'hilfe' => bl_t('BILD.H_TESTMODUS'));
        $regler[] = array('id' => 'kalibrierung', 'name' => bl_t('BILD.B_KALIBRIERUNG'), 'befehl' => 'kalibrierung', 'werte' => $wahl, 'wert' => key($wahl), 'rueckmeldung' => false, 'hilfe' => bl_t('BILD.H_KALIBRIERUNG'));
    }
    $regler[] = array('id' => 'batterie', 'name' => bl_t('BILD.B_BATTERIE'), 'befehl' => 'batterie', 'rueckmeldung' => false, 'gefahr' => true, 'frage' => bl_t('BILD.F_BATTERIE'));
    return array('stand' => $stand, 'alt_ab' => $alt, 'hinweis' => $stand === null ? bl_t('BILD.KEIN_STAND') : '', 'teile' => $teile, 'regler' => $regler);
}

/** Die aktiven Tags nach Themenzweig. */
function bl_schaubild_tags(array $tags)
{
    $aus = array();
    foreach ($tags as $t) {
        $zweig = (string) bl_thema($t);
        if ($t['aktiv'] === '1' && $zweig !== '' && !isset($aus[$zweig])) { $aus[$zweig] = $t; }
    }
    return $aus;
}

function bl_schaubild_wahl(array $tags)
{
    $aus = array();
    foreach (bl_schaubild_tags($tags) as $zweig => $t) { $aus[$zweig] = $t['name'] !== '' ? $t['name'] : $zweig; }
    return $aus;
}

/** Strecken eines Tags aus Kommen und Gehen; ein offenes Ende gilt nur so weit, wie der Dienst es gemeldet hat. */
function bl_schaubild_strecken(array $ev, $z, $von, $bis, $stand, $frisch)
{
    $s = array();
    $auf = null;
    $erst = true;
    foreach ($ev as $e) {
        if ($e['ereignis'] === 'kommt') {
            if ($auf !== null) { $s[] = array('von' => $auf, 'bis' => $e['zeit'], 'art' => 'grau', 'text' => bl_t('BILD.OHNE_ENDE')); }
            $auf = $e['zeit'];
        } elseif ($e['ereignis'] === 'geht') {
            if ($auf !== null || $erst) { $s[] = array('von' => $auf !== null ? $auf : $von, 'bis' => $e['zeit'], 'art' => 'gut'); }
            $auf = null;
        }
        $erst = false;
    }
    $da = $z !== null && (int) $z['anwesend'] === 1;
    if ($auf === null && $da && (int) $z['seit_zeit'] > 0) { $auf = (int) $z['seit_zeit']; }
    if ($auf !== null) {
        $ende = !$da ? $auf : ($frisch ? $bis : max($auf, min($bis, (int) $stand)));
        if ($ende > $auf) { $s[] = array('von' => $auf, 'bis' => $ende, 'art' => 'gut'); }
        if ($ende < $bis) { $s[] = array('von' => $ende, 'bis' => $bis, 'art' => 'grau', 'text' => bl_t('BILD.OHNE')); }
    }
    return array_values(array_filter($s, function ($x) use ($von) { return $x['bis'] > $von; }));
}

function bl_schaubild_grund($g)
{
    $t = array('AKTUALISIERUNG' => 'BILD.G_UPDATE', 'DIENST_AUS' => 'BILD.G_DIENST', 'TAG_UNBEKANNT' => 'BILD.G_TAG', 'TAG_INAKTIV' => 'BILD.G_TAG',
               'BATTERIE_AUS' => 'TEST.BATTERIE_AUS', 'BELEGT' => 'TEST.STEUER_BELEGT', 'STEUER_FEHLER' => 'TEST.STEUER_FEHLER');
    return isset($t[$g]) ? bl_t($t[$g]) : $g;
}

function bl_schaubild_sperre($befehl, $wert)
{
    if (bl_upgrade_laeuft()) { return bl_schaubild_grund('AKTUALISIERUNG'); }
    if (!bl_dienst_pids()) { return bl_schaubild_grund('DIENST_AUS'); }
    list($c, $tags) = bl_config_read();
    if ($befehl !== 'batterie') { return array_key_exists((string) $wert, bl_schaubild_tags($tags)) ? '' : bl_schaubild_grund('TAG_UNBEKANNT'); }
    foreach ($tags as $t) { if ($t['aktiv'] === '1' && isset($t['opt']['batt']) && $t['opt']['batt'] === '1' && bl_cfg($c, 'batterie', '0') === '1') { return ''; } }
    return bl_schaubild_grund('BATTERIE_AUS');
}

function bl_schaubild_speichern($block)
{
    if (bl_upgrade_laeuft()) { return bl_t('BILD.G_UPDATE'); }
    list($c, $tags) = bl_config_read();
    $c['schaubild_takt'] = (string) $block['takt'];
    $c['schaubild_steuern'] = (string) $block['steuern'];
    return bl_config_write($c, $tags) ? true : bl_t('BILD.F_SPEICHERN');
}

function bl_schaubild_einstellen($id, $wert)
{
    if (!in_array($id, array('rssi_nah', 'rssi_mittel', 'abwesenheit_nach'), true)) { return bl_t('BILD.F_SPEICHERN'); }
    if (bl_upgrade_laeuft()) { return bl_t('BILD.G_UPDATE'); }
    list($c, $tags) = bl_config_read();
    list($ok, $w) = bl_wert_pruefen($id, (string) $wert);
    if (!$ok) { return bl_t('BILD.F_WERT'); }
    $vor = $c;
    $c[$id] = $w;
    if ((int) $c['rssi_mittel'] > (int) $c['rssi_nah']) { return sprintf(bl_t('MANGEL.SCHWELLEN_VERTAUSCHT'), $c['rssi_mittel'], $c['rssi_nah'], $vor['rssi_nah'], $vor['rssi_mittel']); }
    return bl_config_write($c, $tags) ? true : bl_t('BILD.F_SPEICHERN');
}

function bl_schaubild_linie()
{
    static $L = null;
    if ($L !== null) { return $L; }
    $L = array(
        't' => 'bl_t',
        'titel' => 'BLE-Scanner NG',
        'bild' => 'bl_schaubild',
        'cfg' => function () {
            list($c) = bl_config_read();
            return array('schaubild' => array('takt' => (int) bl_cfg($c, 'schaubild_takt', '10'), 'steuern' => (int) bl_cfg($c, 'schaubild_steuern', '0'))) + $c;
        },
        'speichern' => 'bl_schaubild_speichern',
        'einstellen' => 'bl_schaubild_einstellen',
        'befehle' => function () {
            $f = bl_bin_datei('befehle_zuordnung.php');
            if ($f === '') { return array(); }
            $z = require $f;
            list(, $tags) = bl_config_read();
            foreach ($z['befehle'] as $b => $e) {
                $tun = $e['tun'];
                $z['befehle'][$b]['tun'] = function ($w, $t) use ($tun) {
                    $r = call_user_func($tun, $w, $t);
                    return !empty($r[0]) ? $r : array(false, bl_schaubild_grund((string) $r[1]));
                };
                if ($b !== 'batterie') { $z['befehle'][$b]['art'] = 'auswahl'; $z['befehle'][$b]['werte'] = array_map('strval', array_keys(bl_schaubild_tags($tags))); }
            }
            return $z;
        },
        'sperre' => 'bl_schaubild_sperre',
    );
    return $L;
}

}
return bl_schaubild_linie();
