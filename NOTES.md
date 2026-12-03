# NOTES.md - phone-battery-monitor (consolidato 29/11/2026)

## Contesto
- Repo: ~/repos/phone-battery-monitor (GitHub tommifi/phone-battery-monitor), Raspberry Pi 5 (Debian, Pi raggiungibile via Tailscale).
- Telefono: ZUK Z2 (ShenQi Z2-PLUS) attaccato alla porta USB del Pi: uhubctl -l 1 -p 1. Seriale USB 4a64b8f0, ADB Wi-Fi 192.168.100.115:5555.
- Il monitor (servizio utente battery-monitor.service) tiene la batteria tra 40 e 80%: spegne la porta all'80%, la riaccende al 40%.
- Il bot GramAddict e la sua sentinella (gramaddict-sentinel) girano sullo stesso telefono e si gestiscono in un'ALTRA chat.
- Il bot sta sempre in funzione: consumo 50-330 mA nelle giornate leggere, 400-700 mA in quelle pesanti.
- Batteria vecchia gonfia, sostituita il 18/10/2026 (capacita misurata circa 3,5 Ah).

## Scadenza
- il 22/11/2026  Tommaso resta 45 giorni senza accesso diretto a PC e cellulare.
- Il Pi resta raggiungibile via Tailscale, ma serve un dispositivo da cui collegarsi: il recupero deve essere AUTOMATICO.
- Obiettivo: robustezza, non diagnosi. Ultimi 2 giorni prima della partenza: nessuna modifica.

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
- Script ~/.local/bin/x1205-ups.py (servizio di sistema x1205-ups.service), ora gestito nel repo pi-ups (~/repos/pi-ups, github tommifi/pi-ups), backup .bak-20261120. Patch 20/11: shutdown a cella < 3,2 V solo con rete assente.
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
## Aggiornamento 29/11 sera (leggere dopo le regole di lavoro)
- Nuova chat: ripartire la numerazione dei comandi da 1.
- Tommaso ha autorizzato (eccezione alla regola "niente script nuovi") tre script di sola lettura o dry-run, fuori dal monitor (fermo a 328b237). Commit: 88dc924 (zuk_vitals), f52cc6d (zuk_heartbeat), 467adf6 (zuk_reboot_guard). Test: 126 passati.
- zuk_vitals.py: timer zuk-vitals.timer a :10 e :40, ADB Wi-Fi solo, scrive ~/zuk_vitals.csv (UTC): adb_ok, uptime, load, livello, status, usb_powered, Charge counter, temperatura, wakefulness, healthd_pct, top1-3 processi, uptime e temperatura Pi. healthd vuoto = sotto la soglia di dumpsys cpuinfo (sano). Manca la tensione UPS nel CSV.
- zuk_heartbeat.py: zuk-heartbeat.timer ogni giorno 09:00 Lima, Telegram via ~/.config/telegram/infra.env. Prima riga [OK]/[ALERT], avvisi con "!". Avvisi: servizio non active, ZUK sotto 30%, healthd sopra 40%, ADB giu, logger fermo da piu di 1 h, disco sopra 90%, CPU Pi sopra 80 C, UPS sotto 3,8 V o senza ac=ok, porta spenta sotto 35%, porta accesa sopra 85%. throttled=0x50000 mostrato ma senza avviso. Prova reale del 29/11 13:24: journal "heartbeat sent" (non confermata la ricezione sul Telegram).
- zuk_reboot_guard.py: zuk-reboot-guard.timer a :20 e :50, SOLO DRY-RUN (nel service manca --execute), scrive decisioni in ~/zuk_reboot_guard.csv. Condizioni tutte insieme: ora 03-05 Lima, healthd sopra 40% nelle ultime 2 righe, ADB ok, righe fresche (meno di 45 min), uptime telefono almeno 24 h, livello sopra 10%, usb_powered=true, almeno 24 h dall'ultimo reboot (stato in ~/.local/state/zuk-reboot-guard.json, scritto PRIMA del reboot). Soglia 10% e scelta mia, non misurata.
- Fusi: Pi in ora Lima (-05); zuk_health_log.csv e zuk_vitals.csv in UTC; zuk_current_log.csv in ora Lima.
- Rimozione: systemctl --user disable --now zuk-vitals.timer zuk-heartbeat.timer zuk-reboot-guard.timer.

## Fatti nuovi 29/11
- zuk_health_logger (repo gramaddict, altra chat) legge via seriale USB 4a64b8f0: con la porta spenta il telefono non e sul bus, quindi nel suo CSV mancano i livelli nelle scariche (righe vuote dopo le 13:00 UTC). Non modificarlo.
- Notte 28-29/11: livello fermo a 13-15% per circa 12 h con porta accesa (drenaggio healthd compensava la carica); reboot del telefono alle 02:39 Lima ha risolto (healthd 0,3%).
- Ciclo 80->40 verificato oggi: porta spenta e tenuta a 80%, scarica con bot attivo circa 5% ogni 38 min. La parte 40% (riaccensione) NON ancora verificata.
- Il Charge counter non e proporzionale al livello (983 mAh a 29%, 1901 mAh a 48%): usare solo differenze tra letture successive. La stima "capacita 3,5 Ah" non e confermata.
- uhubctl senza sudo non legge la porta (regola sudoers solo per on/off): per lo stato usare telefono (USB powered) e CSV.
- Riga UPS nel journal: "4.188V 101.9% charging=disabled ac=ok in=5.00V 6.5W 63.1C fan=4285 RPM".

## In sospeso (aggiornato)
1. Verifica riaccensione a 40%: journal "resuming charge", USB powered true, status 2 (comando 6 del vecchio chat).
2. Aggiungere al heartbeat una riga con l'ultima decisione del guard.
3. Chiedere all'altra chat: dopo un reboot del telefono, bot e sentinella ripartono da soli? Se no, il reboot notturno lascia il bot spento.
4. Dopo 3-4 notti di dry-run: guardare ~/zuk_reboot_guard.csv (righe tra 03:00 e 05:00 Lima) e decidere --execute.
5. Aggiungere la tensione UPS al CSV; allarme livello basso gia coperto dal heartbeat.
6. Al ritorno: alimentatore/cavo del Pi (sottotensioni), cella UPS, blackout non verificato.
## Aggiornamento 30/11 (ha la precedenza sui sospesi di 29/11 sera)
- Ciclo 80->40->80 VERIFICATO senza interventi: "stopping charge" 02:55 Lima, "resuming charge" 08:41 Lima del 30/11, carica a circa 5% ogni 30 min. Il comando 6 non serve piu.
- La notifica Telegram delle 09:00 Lima era il heartbeat [OK] (non un allarme). Il suo orario in testa e UTC (14:00).
- Heartbeat: aggiunta riga "Guard: last <decisione>/<motivo>, N trigger(s) in 24h" e avviso se il guard non scrive da piu di 1 h (commit caf5bb4).
- Prima notte di dry-run del guard (03:20-04:50 Lima): 4 decisioni, tutte skip/healthd_not_high.
- healthd nel CSV: 12% a 07:40 UTC (telefono su da circa 24 h), 4,5% a 09:40 UTC, 0,5% a 14:00 UTC. Letture isolate, nessuna tendenza ancora. Da seguire: il fatto 7 dice che cresce con l'uptime.
- Un messaggio incollato da un'altra chat sosteneva che il telefono fosse scollegato e da fermare sotto il 40%: smentito dai dati (journal e CSV), nessuna azione.

## In sospeso (30/11)
1. Chiedere all'altra chat: dopo un reboot del telefono, bot e sentinella ripartono da soli? Senza risposta non attivare --execute.
2. Dopo 3-4 notti di dry-run (notte 1 fatta il 30/11): guardare ~/zuk_reboot_guard.csv tra 03:00 e 05:00 Lima e ~/zuk_vitals.csv (healthd), poi decidere --execute (aggiungere --execute alla riga ExecStart di zuk-reboot-guard.service).
3. Tensione UPS nel CSV di vitals (formato riga UPS noto).
4. Al ritorno: alimentatore/cavo del Pi (sottotensioni), cella UPS, blackout non verificato.

## Aggiornamento 02/12 (precede 30/11 sui sospesi)
- Il heartbeat invia SOLO se comincia con [ALERT] (commit 3a88f54): richiesta di Tommaso del 02/12, niente messaggio quotidiano. Il controllo gira comunque ogni giorno alle 09:00 Lima. --always forza l'invio. ALIVE_WEEKDAY = None (0 = ping settimanale il lunedi, da decidere): senza ping, il silenzio vale sia "tutto ok" sia "Pi o rete morti". Gli allarmi immediati del monitor restano attivi.
- Orologio del Pi corretto (date 02/12 08:41 -05, timedatectl synchronized yes, fuso America/Lima). Il timestamp nel prompt della shell e fermo, ma non viene dalle righe PS1 di ~/.bashrc: origine non trovata, solo estetica.
- healthd (zuk_vitals.csv, solo letture visibili) per giorno: 29/11 max 10 (uptime 16 h), 30/11 max 13 (40 h), 1/12 max 27 e media 9,5 (64 h), 2/12 max 25 e media 9,8 (78 h). Frequenza di comparsa stabile al 30-45%. Coerente con il fatto 7, non dimostrato (4 giorni, medie solo sulle letture visibili).
- Guard: regola INVARIATA (due letture consecutive sopra il 40%, uptime telefono almeno 24 h). Notti 1-3 di dry-run: sempre skip/healthd_not_high. La proposta "sopra il 10% in 3 letture su 4" e RITIRATA: scatterebbe a vuoto con i valori attuali. Alternativa da valutare solo con piu dati: trigger sul sintomo (porta accesa e Charge counter fermo per 1 h).
- Test: 130 passati.

## In sospeso (02/12)
1. Chiedere all'altra chat: dopo un reboot del telefono, bot e sentinella ripartono da soli? Senza risposta non attivare --execute.
2. Decidere ALIVE_WEEKDAY (ping settimanale) per i 45 giorni.
3. Seguire il massimo giornaliero di healthd; se si avvicina al 40% rivedere guard e --execute.
4. Tensione UPS nel CSV di vitals (formato riga UPS noto).
5. Al ritorno: alimentatore/cavo del Pi (sottotensioni), cella UPS, blackout non verificato.
