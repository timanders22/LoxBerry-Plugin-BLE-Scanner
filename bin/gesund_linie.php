<?php
/* Angaben fuer den Healthcheck (bin/healthcheck, gesund.php). */
return array(
    'name' => 'BLE-Scanner NG',
    'bibliothek' => 'htmlauth/bl_lib.php',
    'lage' => 'bl_gesund_lage',
    'takt' => array('cron.01min', 'cron.05min'),
    'konfig' => array('ble_scanner_ng.cfg' => '.backup.ble_scanner_ng.cfg'),
);
