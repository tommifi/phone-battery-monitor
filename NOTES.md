# NOTES.md - phone-battery-monitor (handoff, aggiornato 2026-11-05)

## Contesto
- Repo: ~/repos/phone-battery-monitor (GitHub tommifi/phone-battery-monitor), Raspberry Pi 5 (Debian, Pi raggiungibile via Tailscale).
- Telefono: ZUK Z2 (ShenQi Z2-PLUS) attaccato alla porta USB del Pi: uhubctl -l 1 -p 1. Seriale USB 4a64b8f0, ADB Wi-Fi 192.168.100.115:5555.
- Il monitor (servizio utente battery-monitor.service) tiene la batteria tra 40 e 80%: spegne la porta all'80%, la riaccende al 40%.
- Il bot GramAddict e la sua sentinella (gramaddict-sentinel) girano sullo stesso telefono e si gestiscono in un'ALTRA chat.
- Il bot sta sempre in funzione: consumo 50-330 mA nelle giornate leggere, 400-700 mA in quelle pesanti.
- Batteria vecchia gonfia, sostituita il 18/10/2026 (capacita misurata circa 3,5 Ah).

## Scadenza
- Verso il 22/11/2026 (da confermare) Tommaso resta 45 giorni senza accesso diretto a PC e cellulare.
- Il Pi resta raggiungibile via Tailscale, ma serve un dispositivo da cui collegarsi: il recupero deve essere AUTOMATICO.
- Obiettivo: robustezza, non diagnosi. Ultimi 2 giorni prima della partenza: nessuna modifica.

## Stato del codice (ultimo commit 2567d2b su origin/main, 79 test pytest verdi, ruff e mypy puliti)
File: battery_monitor.py, test_battery_monitor.py, anomaly_snapshot.py, zuk_current_log.py, test_zuk_current_log.py.
Funzioni aggiunte nella sessione 26/10-05/11:
- _apply_initial_port_state: all'avvio legge il livello (4 tentativi, pausa 10 s) e accende la porta solo se sotto stop_level. Prima accendeva alla cieca.
- _verify_port_off: non riapplica lo spegnimento se il livello sta calando rispetto al riferimento (off_reference_level).
- last_level_log inizializzato a -LEVEL_LOG_INTERVAL_SECONDS, cosi la prima riga Level: esce subito dopo un boot.
- _ensure_usb_adb_only: legge sys.usb.state e, se non e "adb", esegue svc usb setFunction adb false e attende USB_SETTLE_SECONDS (8). Chiamata prima di ogni spegnimento.
- _maintain_usb_adb_only: stesso controllo ogni 600 s nel ciclo principale, rinuncia dopo 3 fallimenti consecutivi. Nota: il testo del WARNING dice "before port off" anche quando scatta dal controllo periodico (solo cosmetico).
- _check_not_charging: allarme Telegram (uno per episodio) se porta accesa, livello sotto stop_level, USB/AC powered true e status 3 o 4 per 80 cicli (circa 24 min). Non fa nessun recupero.
- zuk_current_log.py + timer utente zuk-current-log.timer (ogni 10 min): scrive ~/zuk_current_log.csv con Charge counter, livello, status, tempo CPU di healthd, uptime telefono, corrente media in mA (positivo = scarica). Unit systemd in ~/.config/systemd/user (fuori dal repo).
- Nei test: fixture autouse che disattivano _ensure_usb_adb_only e _check_not_charging. In coda a test_battery_monitor.py ci sono import con alias (_BM, _patch, _pytest) a meta file: da riordinare in testa al file.

Costanti principali: CHARGE_STOP_LEVEL 80, CHARGE_RESUME_LEVEL 40, CRITICAL_LEVEL 15, MAX_READ_FAILURES 3, GRACE_CYCLES 2, REAPPLY_MARGIN 2, REAPPLY_COOLDOWN_SECONDS 600, REAPPLY_MAX_ATTEMPTS 2, check_interval 15 s (cicli reali circa 18 s).

## Log e file utili
- ~/zuk_current_log.csv (orari locali, UTC-5, campo avg_ma con fine riga CRLF: usare gsub per togliere \r).
- ~/zuk_health_log.csv: una riga ogni 30 min dal 2/9 (orari in UTC).
- ~/zuk_anomaly_snapshots.log: blocchi con dumpsys battery, processi, CPU.
- Journal: journalctl --user -u battery-monitor ; eventi USB: journalctl _TRANSPORT=kernel | grep "usb 1-1".

## Fatti accertati
1. Con identita USB 2b4c:101b (funzione mtp,adb) uhubctl -a off NON tiene: il telefono si ri-enumera entro 1 s e riprende corrente. Provato a mano il 2/11.
2. Con 18d1:4ee7 (funzione solo adb) lo spegnimento tiene: il telefono resta enumerato senza corrente. Provato il 28/10 e il 2/11.
3. svc usb setFunction adb false (sintassi singolare, secondo argomento false) porta da 101b a 4ee7 senza riavvio.
4. Dopo ogni reboot del telefono la funzione torna mtp,adb (identita 101b). Ora il monitor la corregge entro 10 minuti (provato una volta, 2/11).
5. Dal 3 al 5/11: 5 cicli completi 80%/40%, nessun re-applying, nessun allarme not-charging. Lo stop a 80% ha tenuto ogni volta.
6. Il recupero automatico di ADB Wi-Fi dopo un reboot (_restore_wifi_adb via USB + adb tcpip) funziona end to end: dopo reboot normale circa 7 minuti con monitor cieco. atx-agent e uiautomator sono ripartiti da soli (verificato una volta).
7. Cavi: i due cavi con dati danno circa 0,45-0,47 A a 4,92-4,97 V (porta dati standard, Max charging current 500000, USB powered true). Il cavo spesso senza dati da 1,64 A a 4,51 V (AC powered true, 1500000), ma il Pi non vede il telefono: niente ADB via USB, niente recupero con tcpip. Ora e collegato un cavo CON dati.
8. Il Charge counter (microAh) dumpsys battery e una misura diretta affidabile della corrente.
9. Il Pi ha rtc0 ma a Pi spento NON tiene l'ora (8/11: dopo ~80 min di spegnimento il boot parte con orologio indietro, timesyncd sincronizza dopo la rete, log e CSV con orari sbagliati fino ad allora). Il monitor usa time.monotonic, non e toccato. I riavvii del 28/10 mattina li aveva ordinati Tommaso.
10. healthd (processo di sistema del telefono) consuma CPU in modo crescente con l'uptime del telefono (0,1% dopo reboot, 18% a 42 h, 69% a 91 h) ma era gia costante prima del guasto del 1/11: non dimostrato come causa.

## Problemi aperti
A. Guasto del 1/11 NON spiegato: con porta accesa e cavo connesso, USB powered true ma status 3 (non carica) da circa 12:00 locali a 70% fino a 0% (il telefono e arrivato a 0 e si e spento). Nessun evento USB, nessun uhubctl, nessun Fail-safe. Non riprodotto dopo il cambio cavo. Bilancio energetico gia al limite quella mattina (-60/-70 mA con 0,45 A in ingresso). Nessun recupero automatico ancora implementato, solo l'allarme Telegram.
B. Evento del 5/11 ore 09:53 (locale): "Power loss detected! Battery level: 40%" con porta accesa da 21 minuti (resume alle 09:32), poi 09:55 allarme sentinella "atx-agent not responding (phone unreachable via adb), manual intervention required (automatic reboot disabled)" e 09:56 "USB state is ''". Telefono poi risultato connesso e funzionante. IPOTESI NON VERIFICATA: is_ac_or_usb_powered restituisce False anche quando dumpsys battery fallisce (ADB momentaneamente irraggiungibile), quindi _check_power_loss scambia un guasto ADB per perdita di alimentazione ed esegue stop_heavy_services (force-stop di atx-agent e uiautomator e schermo spento), che puo aver causato o aggravato l'allarme della sentinella. Stesso effetto visto il 2/11 durante lo scambio cavo. Da verificare nel journal (righe "Unable to fetch battery status", "unreadable", Re-enabling ADB) tra 09:45 e 10:05 del 5/11.
C. Bilancio energetico: con circa 0,45 A e giornate pesanti (500-700 mA) il livello puo scendere anche a porta accesa. Opzioni: alzare la finestra (es. 60-90 di giorno e 40-80 di notte), ridurre il carico del bot, oppure cavo solo alimentazione (perde il recupero ADB via USB).
D. restart_heavy_services si limita a loggare: i servizi li rialza la sentinella (altra chat).

## Decisioni prese
- Una variabile alla volta; annotare date dei cambi hardware (cavo cambiato il 2/11 ore 18:53; terzo cavo con dati attualmente in uso).
- Niente reboot periodico a calendario per ora. Idea preferita: reboot del telefono A CONDIZIONE (status 3 persistente con porta alimentata, o healthd alto), tetto di uno ogni 24 h, allarme Telegram.
- Non cambiare le soglie 40/80 prima di aver visto alcuni giorni di dati.
- Se compaiono popup mtp-probe/sr0 sul desktop del Pi: kill -9 di pcmanfm --desktop e rilancio con setsid nohup pcmanfm --desktop.

## Prossimi passi (in ordine)
1. Verificare l'ipotesi B nel journal del 5/11 (09:45-10:05). Se confermata: correggere _check_power_loss/is_ac_or_usb_powered in modo che una lettura ADB fallita NON conti come perdita di alimentazione (distinguere "false" da "unknown"), con test, commit e push. Se non confermata: cercare la vera causa.
2. Recupero automatico del guasto A: ciclo di porta (uhubctl -a cycle -d 5, provato meccanicamente il 2/11, telefono rientrato a 18d1:4ee7 status 2) e poi, se non basta, reboot del telefono, con tetti e pause, allarme Telegram e test.
3. Decidere il bilancio energetico (punto C) guardando alcuni giorni di zuk_current_log.csv.
4. Prova generale prima della partenza: reboot del telefono, reboot del Pi, stop del servizio, perdita momentanea di ADB; controllare che tutto torni da solo (monitor, ADB Wi-Fi, USB adb-only, bot).
5. Riordinare gli import in test_battery_monitor.py (togliere gli alias a meta file).
6. Rivedere gli allarmi Telegram: verificare che TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID siano nell'ambiente del servizio.

## Comando di riepilogo periodico
    journalctl --user -u battery-monitor -S "3 days ago" --no-pager | grep -E "not charging|USB powered but|forcing adb|not applied|re-applying|stopping charge|resuming charge|Fail-safe|Power loss" | cut -c1-130 | tail -25

## Preferenze di lavoro di Tommaso
- Rispondere in italiano; codice, log e docstring in inglese, con logger e docstring per ogni funzione e classe.
- Un comando o gruppo di comandi alla volta, NUMERATO (ripartire da 1 nella nuova chat), mirato a consumare pochi token.
- File Python scritti con heredoc quotato (<< 'PYEOF') e Path.write_text; per modifiche piccole patch mirate con assert text.count(old) == 1. Attenzione: dentro l'heredoc usare "\n" singoli, mai "\\n".
- Controlli prima di ogni commit: uv run ruff format . && uv run ruff check . && uv run mypy battery_monitor.py test_battery_monitor.py && uv run pytest -q. Si usa uv.
- Includere sempre i comandi git (add, commit, push, git log --oneline -1) e, se serve, il riavvio: systemctl --user restart battery-monitor.
- Se una domanda o un'idea e tecnicamente sbagliata, contraddire e argomentare; distinguere sempre fatti da ipotesi.
- Niente domande a scelta multipla o quiz. Preparare un NOTES.md quando la chat e satura.

## Aggiornamento sessione 05/11 sera
- Chiusi: ipotesi B (falso Power loss da lettura ADB fallita: confermata, fix in 5a13cc4, stato None), recupero not-charging (5564c30: ciclo porta con set_charging dopo 80 cicli, adb reboot dopo 120, tetto 24 h in memoria), import test riordinati (c97970d), Telegram verificato (infra.env, sent: True).
- Punto C chiuso: soglie 40/80 invariate. Solo il 31/10 ha avuto bilancio a zero per ~15 h; dal 2/11 margine 150-300 mA.
- Prova 1 (ADB Wi-Fi staccato 60 s) superata dal vivo. Restano: reboot telefono (livello >55%), reboot Pi, simulazione not-charging.
- La sentinella NON si chiama gramaddict-sentinel: e gramaddict_test.py, lanciato ogni 5 min da gramaddict-service-test.timer.
- Sudoers: la regola e in /etc/sudoers riga 60, solo uhubctl on/off (non cycle).
- RISCHIO CHIUSO (si gestisce qui: la sopravvivenza del bot e di questa chat): gramaddict.service ha ExecStartPre=check_phone_clock.py che esce 1 se ADB non risponde per 45 s, Restart=on-failure, RestartSec=10, StartLimitBurst=3/5min. Con ADB giu per >3-4 min durante un riavvio del bot l'unit finisce in failed e non si rialza. Proposte: StartLimitIntervalSec=0 o RestartSec lungo.
- Fix applicato il 05/11: drop-in ~/.config/systemd/user/gramaddict.service.d/survival.conf (StartLimitIntervalSec=0, RestartSec=60), fuori dal repo. Verificato: enabled, Linger=yes, sentinella e bot in *.wants.

## Aggiornamento sessione 07/11 (prove generali)
Prove superate dal vivo:
- Reboot del Pi (15:10): servizi attivi dopo 2 minuti, ADB USB e Wi-Fi subito disponibili, il monitor ha rilevato il livello con 4 tentativi e acceso la porta alle 15:11:03. Il bot e ripartito da solo, atx-agent e uiautomator vivi.
- Reboot del telefono (15:15:02): ADB Wi-Fi tornato alle 15:16:02 (circa 60 s, non 7 minuti), 3 letture "unreadable" senza falso Power loss (fix 5a13cc4 confermato). sys.usb.state corretto da mtp,adb a adb alle 15:21:05 (circa 6 min). Bot rialzato da solo entro le 15:25.
- Spegnimento del Pi di 15 minuti (non pianificato, circa 15:40-15:53): al ritorno ADB e porta ripristinati da soli, livello 52%.
- Simulazione not-charging (dumpsys battery set status 3 alle 15:57:06): alle 16:17:11 log "USB powered but status 3 for 80 cycles", alle 16:17:12 ciclo porta (off 6 s, poi on), messaggio Telegram RICEVUTO. Con 80 cicli sono passati circa 20 min, quindi i cicli reali durano circa 15 s. Stato falso tolto a mano con dumpsys battery reset (status 2, livello 54%).
Note:
- send_telegram_message logga solo gli errori, il successo non viene loggato: l'unica prova di invio e il messaggio ricevuto.
- Non provata dal vivo: seconda fase (adb reboot a 120 cicli), coperta solo dai test pytest.
- Non provato se il ciclo porta basterebbe in un guasto reale come quello del 1/11 (causa ancora ignota).
- Bilancio energetico: livello 52% sia alle 15:56 sia alle 16:23, giornata con bot attivo a margine quasi zero con circa 450 mA in ingresso. Soglie 40/80 invariate.

## Prossimi passi aggiornati
1. Fix _ensure_usb_adb_only (riga 302 circa) e _maintain_usb_adb_only (riga 589 circa): se getprop sys.usb.state e vuoto (lettura fallita) NON lanciare svc usb setFunction, trattarlo come sconosciuto. Con test, commit, push.
2. Messaggio WARNING cosmetico: "before port off" anche dal controllo periodico.
3. Riassunto di 2-3 giorni di zuk_current_log.csv per giudicare il margine energetico, senza cambiare le soglie.
4. Ultima verifica a freddo (stop servizio e riavvio) solo se si cambia codice. Ultimi 2 giorni prima del 22/11: nessuna modifica.

## Aggiornamento sessione 07/11 sera
- Chiusi: fix sys.usb.state vuoto o lettura ADB fallita (328b237): _ensure_usb_adb_only ora restituisce None (sconosciuto), non lancia svc usb setFunction e _maintain_usb_adb_only non lo conta come fallimento. WARNING reso neutro. 88 test pytest verdi, ruff e mypy puliti. Servizio riavviato col codice nuovo alle 16:38, ADB rientrato in circa 16 s da solo.
- Non provato dal vivo: il ramo "USB state unreadable; adb-only check skipped" (coperto solo dai test).
- Aperto: punto C, margine energetico. Guardare zuk_current_log.csv dopo 2-3 giorni (9-10/11) senza cambiare le soglie.
- Calendario: ultimi 2 giorni prima del 22/11 nessuna modifica. Se non emergono altri problemi, dopo il riepilogo energetico si congela il codice.
- 07/11 sera: scrcpy dava "Multiple (2) ADB devices" per il doppio device (USB + Wi-Fi) dopo il cavo con dati. Fix fuori dal repo: /usr/local/share/applications/scrcpy.desktop ora usa scrcpy -s 192.168.100.115:5555 (backup .bak nella stessa cartella; Pi-Apps puo riscriverlo). Da terminale: scrcpy -e. Il messaggio "adb reverse failed" e innocuo (fallback su adb forward). Il device USB non va rimosso: serve al recupero ADB Wi-Fi.

## Aggiornamento sessione 20/11 (ultima prima della partenza)
Fatti:
- Reboot telefono di prova 20/11 10:52:40 (porta spenta, livello 78->53%): ADB Wi-Fi e USB rientrati, sys.usb.state corretto a adb alle 10:56:52 (circa 4 min). Fail-safe alle 10:53:31 ("level unknown, switching port on") ha riacceso la porta spenta dallo stop a 80%: previsto, nessun Power loss. Caso "porta spenta con mtp,adb" NON esercitato.
- Dal 17/11 pacchetti Android disattivati (com.zui.homesettings, com.zui.safecenter, com.google.android.gsf, sina.mobile.tianqitong): il reboot di prova non ha mostrato problemi.
- Il 16-17/11 il telefono e sceso a 0% (3159 mV) con schermo acceso, stay_on_while_plugged_in=7 e Instagram 431: ingresso del cavo circa 500 mA, consumo 600-700 mA. Dopo il lavoro su Android il bilancio e tornato positivo (39% -> 80% in circa 5,5 h il 17/11). Ricarica d'emergenza con caricatore da muro il 17/11.
- Due boot del Pi il 19/11 (14:17 e 19:56): spegnimenti ordinati (systemd-shutdown nel journal).
- vcgencmd get_throttled = 0x50000 (sticky): due "Undervoltage detected" del kernel il 20/11 alle 06:28:48 e 06:29:09, poi nessuno. A quell'ora girava MarketScraper; causa non verificata.
- UPS del Pi (log nel journal, PID 2288): batteria ferma a 0,1% con tensione in calo lento (3,394 -> 3,379 V tra 06:27 e 11:37) nonostante charging=enabled e ac=ok: NON si ricarica, nessuna protezione da blackout. Ingresso 5,0 V a 3 W; a 6,4 W scende a 4,84 V. Cause ipotizzate (batteria UPS morta o bloccata, alimentatore/cavo al limite), non verificate.
- adb devices a volte elenca solo il Wi-Fi e non il device USB 4a64b8f0, anche se kernel e uhubctl lo vedono; rientrato da solo, causa ignota.
Non decisi (da affrontare al ritorno o in un'altra sessione):
- stay_on_while_plugged_in=7 (tocca il bot, altra chat).
- Allarme Telegram per livello basso con porta accesa (non esiste).
- UPS del Pi da controllare o sostituire; alimentatore e cavo del Pi da verificare.
Calendario: da oggi nessuna modifica. Sera del 21/11: comando di riepilogo (n. 39) e controllo di servizi e livello.

## Patch UPS del Pi (20/11 ore 11:59, fuori dal repo)
- Script: ~/.local/bin/x1205-ups.py (servizio di sistema x1205-ups.service, scheda ipotizzata Suptronics X120X). Copia di riferimento in ups/x1205-ups.py. Backup originale: ~/.local/bin/x1205-ups.py.bak-20261120.
- Problema: riga 381, tensione cella < 3,2 V era condizione critica anche con rete presente. Dopo 3 cicli critici il ramo finale loggava "Initiating shutdown" (la chiamata di spegnimento non l'ho vista nel codice incollato).
- Patch: riga 381 ora richiede ac_power_state == 0. Con rete presente e cella morta il Pi resta acceso. Servizio riavviato alle 11:59:16, ripartito senza errori.
- Cella UPS: ferma a 0,1%, tensione in calo 3,544 V (18/11) -> 3,377 V (20/11 11:59), nonostante charging=enabled e ac=ok. Causa non verificata (cella morta, contatto, ricarica non effettiva). LED di carica non ancora controllato.
- Non noto: cosa fa la scheda se la cella scende molto sotto 3,2 V con rete presente (potrebbe tagliare i 5 V). Con blackout il Pi cade comunque.
- Da rivedere al ritorno: cella UPS, alimentatore e cavo del Pi (sottotensioni 06:28 del 20/11).

## Aggiornamento 27/11
- 27/11 04:14:53 allarme Telegram not charging (livello 74%, status 3 per 20 min con avg_ma +74): il ciclo porta delle 04:14:55-04:15:01 ha ripristinato status 2 entro le 04:24, senza reboot del telefono. Prima prova dal vivo del recupero su uno status 3 reale. Causa ignota (guasto A del 1/11 non spiegato).
- Cicli 40/80 regolari fino al 26/11 (fase 40->80 del 25/11 lunga 10,7 h).
- UPS del Pi: il 27/11 16:13 la cella risulta a 4,199 V, charging=disabled, ac=ok (ricaricata; il 20/11 era a 3,377 V). Come sia successo non e noto. Supera la nota UPS del 20/11 sulla cella morta; la patch x1205-ups.py resta attiva.

## Aggiornamento 27/11 (da remoto, partito il 20/11)
- Regola: da remoto solo sola lettura, con timeout. Mai toccare reboot/shutdown del Pi, tailscale, rete/ufw, sshd, fstab, boot, UPS/GPIO/bootloader.
- UPS X1205: dal 24/11 03:37 (3,201 V) al 27/11 08:12 (3,101 V) la cella e scesa con charging=enabled e ac=ok, senza ricarica. Il 27/11 tra 08:12 e 08:16 la tensione e saltata da 3,101 a 3,375 V e poi e salita con regolarita a 4,10 V (09:57). Nessuna variazione di temperatura (56 C) o ingresso (5,0 V) nel minuto del salto. Nessuno ha toccato il Pi dal 20/11. Causa non nota.
- Il journal dello script UPS parte dal 24/11: i mesi precedenti non sono ricostruibili da qui. Lo script non scrive file propri.
- Differenza codice 6/10 -> 20/11 (visibile): solo la riga di riepilogo UPS nel log.
- Senza la patch del 20/11 il Pi si sarebbe spento da solo dal 24/11 (cella sotto 3,2 V con rete presente).

## Sottotensioni Pi e funzioni vitali (27/11, da remoto)
- Kernel "Undervoltage detected": 241 il 24/11, 4 il 26/11, 441 il 27/11 (conteggio parziale, journal kernel incompleto prima del 24/11; il 20/11 ne erano state viste 2). Raffiche: 03-05 e 09-11 locali del 27/11; 04:00-04:20 circa 1/min, 09:50-10:10 circa 2-3/min. Ingresso in= scende a 4,85-4,95 V nei minuti interessati, poi torna a 5,0 V. Carico normale (3 W). Pi stabile, nessun riavvio dal 19/11 19:56, UPS carica (4,17-4,24 V).
- Nessun legame dimostrato con lo status 3 del telefono del 27/11 04:04 (guasto A resta senza causa). Causa delle sottotensioni non nota (ipotesi: alimentatore o cavo, da verificare al ritorno).
- Da progettare al ritorno: controllo unico delle funzioni vitali con heartbeat Telegram giornaliero (il silenzio e il segnale di Pi spento), CSV permanente, allarmi per episodio: uptime/riavvii, get_throttled, temperatura, disco, UPS (stallo di ricarica), Tailscale/rete, servizi, telefono (livello, status, ADB, sys.usb.state).
- Comando di controllo remoto manuale: n. 90 (sola lettura, timeout). Non aggiungere unit o script da remoto (deciso il 27/11).

## HANDOFF 29/11/2026 (nuova chat: ripartire i comandi da 1)
Situazione: Tommaso e partito il 20/11, accesso solo remoto (SSH/Tailscale). REGOLA: solo sola lettura con timeout. Mai toccare reboot/shutdown del Pi, tailscale, rete/ufw, sshd, fstab, boot, UPS/GPIO/bootloader. Nessuna unit o script nuovo da remoto (deciso 27/11). Codice monitor fermo a 328b237. Reboot del telefono (adb reboot) ammesso, provato il 7/11, 20/11 e 29/11.
Bot gramaddict: SPENTO da Tommaso il 29/11 (gram-off, gramaddict e timer inactive), si gestisce in un'altra chat. Instagram 431 viene riaperto dalla sentinella dopo i reboot.

Fatti 27-29/11:
- 27/11 04:14 e 28/11 04:21: allarme Telegram not charging (74% e 47%), ciclo porta eseguito; il 27/11 ha ripristinato status 2 entro 10 min, reboot a 120 cicli mai scattato.
- 28/11: livello sceso a 15-17%. Schermo sempre acceso (screen_off_timeout 2147483647, stay_on_while_plugged_in=7, luminosita 0), bot in pausa ma riparte ogni ora. healthd al 97% CPU a 9 giorni di uptime del telefono (nota 10).
- 29/11 02:4x: adb reboot del telefono. Rientro ADB USB+Wi-Fi in pochi minuti, sys.usb.state corretto a adb dal monitor. Poi schermo in sleep: Charge counter 633006 -> 798924 uAh in 22 min, livello 16 -> 22%, healthd non piu in testa. Causa healthd NON dimostrata. Il Charge counter si azzera col reboot: confrontare solo letture successive.
- UPS X1205: cella ferma a ~3,1 V con charging=enabled dal 24/11 al 27/11 08:12, poi risalita da sola a 4,10 V; ora 4,17-4,24 V. Patch x1205-ups.py (shutdown solo con rete assente) attiva dal 20/11. Causa dello stallo ignota.
- Sottotensioni Pi: raffiche 24/11 (241), 27/11 (441), ingresso 4,85-4,95 V. Pi stabile, nessun riavvio dal 19/11 19:56. Alimentatore/cavo da verificare al ritorno.

Non deciso: stay_on_while_plugged_in=7 (altra chat), allarme Telegram per livello basso con porta accesa (non esiste), controllo unico con heartbeat giornaliero (da progettare al ritorno).
Prossimi controlli: comando 90 ogni 2-3 giorni; comando 84 (cella UPS); comando 92 (sottotensioni per giorno). Segnalare subito: riavvio del Pi, tailscaled non active, net-DOWN, UPS sotto 3,8 V, ZUK sotto 30%, allarmi Telegram.
Comando di controllo ZUK: dumpsys battery + wakefulness + tail ~/zuk_current_log.csv + journalctl --user -u battery-monitor.

## Verifica reboot ZUK (29/11, comando 105-106)
- Nessun timer, cron, unit utente o repo riavvia lo ZUK periodicamente. Il "48 ore" in gramaddict/sentinel/block_guard.py e la pausa del BOT dopo "Action blocked" (block_lock.json), non un reboot. Il README della sentinella dice che non riavvia il telefono. grampilot.service cita reboot solo in un commento sul linger.
- Unici adb reboot: recupero not-charging del monitor (dopo 120 cicli, tetto 24 h in memoria) e quelli manuali. Senza reboot periodico healthd cresce con l'uptime (97% a 9 giorni).
- IN SOSPESO, serve il si di Tommaso: reboot condizionale notturno. Script separato in sola lettura + timer utente, dry-run 3-4 notti, poi attivo. Condizioni: ora 03:00-05:00, healthd >40% in 2 letture, uptime telefono >=24 h, livello >30%, ADB Wi-Fi ok, tetto 1 reboot/24 h su FILE, Telegram a ogni reboot. Prima eccezione alla regola "niente script nuovi da remoto".

## Storico reboot ZUK da zuk_health_log.csv (29/11, colonna 2 = uptime in secondi)
- 15 reboot dal 2/9 (UTC): 2/9, 10/9 (172 h), 19/9 (231 h), 28/9 (202 h), 6/10 (186 h), 12-13/10 (152 h), 18/10 (131 h), 22-23/10 (101 h), 27/10 (114 h), 2/11 (142 h e poi 5 h), 7/11 (102 h), 17-18/11 (232 h), 20/11 (65 h), 29/11 (207 h). Intervallo tipico 4-10 giorni.
- 7/11, 20/11 e 29/11 sono reboot manuali di prova. Per gli altri non e noto se spontanei.
- healthd al 97% visto a 207 h di uptime. Reboot condizionale (healthd >40%) scatterebbe di fatto ogni 6-8 giorni.
- zuk_health_log.csv ha gia l'uptime; mancano healthd e wakefulness (da registrare nel CSV dello script del reboot condizionale, se approvato).
- Comando affidabile per i reboot: awk su colonna 2 solo se numerica, calo > 10000 s.
