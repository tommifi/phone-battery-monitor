# NOTES.md - phone-battery-monitor (consolidato 29/11/2026)

## Regole di lavoro (leggere per prime)
- Rispondere in italiano; codice, log e docstring in inglese, con logger e docstring per ogni funzione e classe.
- Un comando o gruppo di comandi alla volta, NUMERATO (ripartire da 1 nella nuova chat), mirato a consumare pochi token.
- DA REMOTO (Tommaso partito il 20/11): solo sola lettura, sempre con timeout. Mai toccare reboot/shutdown del Pi, tailscale, rete/ufw, sshd, fstab, boot, UPS/GPIO/bootloader. Nessuna unit o script nuovo senza un si esplicito di Tommaso. Codice del monitor fermo a 328b237.
- Ammesso: adb reboot del telefono (provato il 7/11, 20/11, 29/11), sleep schermo (input keyevent 223).
- File Python: heredoc quotato (<< 'PYEOF') con Path.write_text; patch piccole con assert text.count(old) == 1. Controlli prima di ogni commit: uv run ruff format . && uv run ruff check . && uv run mypy battery_monitor.py test_battery_monitor.py && uv run pytest -q.
- Includere sempre i comandi git (add, commit, push, git log --oneline -1).
- Se un'idea e tecnicamente sbagliata, contraddire e argomentare; distinguere fatti da ipotesi. Niente domande a scelta multipla.
- Bot gramaddict e sentinella: si gestiscono in un'ALTRA chat. Qui solo batteria. Il bot e SPENTO dal 29/11 (gram-off).

## Sistema
- Repo ~/repos/phone-battery-monitor (GitHub tommifi). Pi 5, raggiungibile via Tailscale. Telefono ZUK Z2 sulla porta USB del Pi (uhubctl -l 1 -p 1), seriale USB 4a64b8f0, ADB Wi-Fi 192.168.100.115:5555.
- battery-monitor.service (utente) tiene la batteria tra 40 e 80%: spegne la porta a 80, riaccende a 40. Fail-safe a livello illeggibile: porta accesa. Costanti: STOP 80, RESUME 40, CRITICAL 15, check 15 s (cicli reali ~15 s).
- Funzioni: _apply_initial_port_state, _verify_port_off, _ensure_usb_adb_only (stato sconosciuto = None, nessun setFunction), _maintain_usb_adb_only (ogni 600 s), _check_not_charging (allarme Telegram dopo 80 cicli; ciclo porta; adb reboot dopo 120 cicli; tetto 24 h in memoria), _check_power_loss (lettura ADB fallita = sconosciuto).
- Telegram: credenziali in infra.env, verificato. Il successo dell'invio non viene loggato.
- File utili: ~/zuk_current_log.csv (ogni 10 min, avg_ma positivo = scarica, CRLF), ~/zuk_health_log.csv (ogni 30 min, UTC, colonna 2 = uptime in secondi), ~/zuk_anomaly_snapshots.log. Journal: journalctl --user -u battery-monitor.

## Fatti accertati
1. Con USB 2b4c:101b (mtp,adb) uhubctl off NON tiene; con 18d1:4ee7 (solo adb) tiene.
2. svc usb setFunction adb false porta da 101b a 4ee7. Dopo ogni reboot il telefono torna a mtp,adb e il monitor lo corregge entro ~10 min.
3. Recupero ADB Wi-Fi dopo reboot telefono: da 1 a 4 minuti (via USB + adb tcpip). Fail-safe al boot puo riaccendere la porta spenta: previsto.
4. Il cavo con dati da ~0,45-0,50 A (Max charging current 500000). Il cavo senza dati da 1,5 A ma ADB via USB non funziona.
5. Il Charge counter e una misura affidabile della corrente, ma si azzera col reboot: confrontare solo letture successive.
6. Il consumo con schermo acceso supera i 500 mA in ingresso: il livello cala. Lo schermo e sempre acceso (screen_off_timeout 2147483647, stay_on_while_plugged_in=7), decisione sull'altra chat.
7. healthd consuma CPU in modo crescente con l'uptime del telefono (0,5% dopo reboot, 97% a 207 h). Dopo il reboot del 29/11 il drenaggio e sparito (Charge counter +166 mAh in 22 min, livello 16->22%). Causa NON dimostrata.
8. Storico reboot ZUK (zuk_health_log.csv): 15 dal 2/9, intervallo 4-10 giorni, nessun reboot periodico automatico esiste (il "48 h" in block_guard.py e la pausa del bot dopo Action blocked).
9. Guasto A (status 3 con porta accesa, 1/11, 27/11 04:14, 28/11 04:21): ciclo porta ha risolto il 27/11 senza reboot. Causa ignota.
10. adb devices a volte elenca solo il Wi-Fi e non il device USB: rientra da solo, causa ignota.

## UPS X1205 del Pi e alimentazione
- Script ~/.local/bin/x1205-ups.py (servizio di sistema x1205-ups.service), copia in ups/x1205-ups.py, backup .bak-20261120. Patch 20/11: shutdown a cella < 3,2 V solo con rete assente.
- Cella ferma a ~3,1 V con charging=enabled dal 24/11 al 27/11 08:12, poi risalita da sola a 4,10 V; ora 4,17-4,24 V. Causa ignota. Il journal dell'UPS parte dal 24/11.
- Sottotensioni kernel: 241 il 24/11, 441 il 27/11 (conteggio parziale), ingresso 4,85-4,95 V. Pi stabile, nessun riavvio dal 19/11 19:56. throttled=0x50000. Alimentatore/cavo da verificare al ritorno.
- Il Pi non si riavvia da solo dopo un blackout: non verificato.

## In sospeso (serve decisione di Tommaso)
- Reboot condizionale notturno del ZUK: script separato in sola lettura + timer utente, dry-run 3-4 notti, poi attivo. Condizioni: ora 03:00-05:00, healthd >40% in 2 letture, uptime >=24 h, livello >30%, ADB Wi-Fi ok, tetto 1 reboot/24 h su FILE, Telegram a ogni reboot, CSV con healthd, uptime, livello, wakefulness. Prima eccezione alla regola "niente script nuovi".
- Allarme Telegram per livello basso con porta accesa (non esiste).
- Controllo unico delle funzioni vitali con heartbeat giornaliero (da progettare al ritorno).
- stay_on_while_plugged_in=7 (altra chat).

## Controlli periodici (ogni 2-3 giorni, sola lettura)
Controllo generale Pi:
timeout 60 bash -c 'date +%F\ %T; uptime -p; vcgencmd get_throttled; vcgencmd measure_temp; df -h / | tail -1; free -m | sed -n 2p; systemctl is-active tailscaled x1205-ups; systemctl --user is-active battery-monitor; tailscale status 2>&1 | head -3 | cut -c1-80; ping -c1 -W3 1.1.1.1 >/dev/null && echo net-ok || echo net-DOWN; journalctl -p err -S "-24 hours" --no-pager | tail -5 | cut -c1-120; journalctl -u x1205-ups -S "-1 hour" --no-pager | grep -a " UPS " | tail -1 | cut -c1-120'
Controllo ZUK:
timeout 60 bash -c 'adb -s 192.168.100.115:5555 shell "uptime; dumpsys cpuinfo | grep -a healthd | head -1 | cut -c1-80; dumpsys battery | grep -aE \"USB powered|status|level|Charge counter\"; dumpsys power | grep -aE mWakefulness="; tail -4 ~/zuk_current_log.csv | tr -d "\r" | cut -d, -f2,4,5,8; journalctl --user -u battery-monitor -S "-24 hours" --no-pager | grep -E "stopping charge|resuming charge|not charging|Fail-safe|Power loss|cycling|reboot" | cut -c1-110 | tail -6'
Cella UPS (andamento): journalctl -u x1205-ups --since "-2 days" -o short-iso --no-pager | grep -a " UPS " | awk "NR%720==1" | cut -c1-80
Segnalare subito: riavvio del Pi, tailscaled non active, net-DOWN, UPS sotto 3,8 V, ZUK sotto 30%, allarmi Telegram.
