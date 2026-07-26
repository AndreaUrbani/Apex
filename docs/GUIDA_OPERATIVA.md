# Apex Live — guida operativa

Questa è la guida da usare per avviare, verificare, fermare e ripristinare la
dashboard. Il progetto ha due modalità completamente separate:

- **LIVE**: usa il live timing pubblico Formula 1 e registra i pacchetti reali;
- **DEMO**: riproduce una gara sintetica di 10 giri e non usa dati live.

La demo non può attivarsi da sola e non viene mai usata come fallback della
modalità live.

## Cosa appare tra due Gran Premi

Quando la Race termina, Apex Live salva localmente l'ultima situazione completa
e la mostra con l'etichetta `LAST GP FINAL`, anche dopo aver chiuso e riaperto
il progetto.

Il risultato resta fermo fino all'inizio effettivo delle Prove Libere 1 del
Gran Premio successivo. Se Apex Live viene aperto soltanto durante una sessione
successiva dello stesso weekend, per esempio qualifiche o sprint, riconosce che
il nuovo weekend è già iniziato e passa direttamente alla schermata
`RACE MODE ONLY`.

Lo snapshot si trova in:

```text
.cache/last-completed-race.json
```

È un file locale, escluso da Git. Una nuova installazione non contiene risultati
Formula 1: al primo collegamento ricava e salva il finale se il feed pubblico
sta ancora esponendo l'ultima Race completata.

## Comandi rapidi

Aprire Terminale ed entrare nella cartella in cui è stata clonata la repository:

```bash
cd "<CARTELLA-DELLA-REPOSITORY>"
```

Solo al primo avvio, preparare automaticamente l'ambiente:

```bash
./scripts/setup.sh
```

Avviare la demo:

```bash
./scripts/start-demo.sh
```

Controllare la sorgente reale senza avviare la dashboard:

```bash
./scripts/check-live-source.py
```

Avviare la gara reale:

```bash
./scripts/start-local.sh
```

Aprire la dashboard:

```text
http://localhost:3000
```

Controllare lo stato tecnico del backend:

```text
http://127.0.0.1:8000/health
```

Controllare copertura e aggiornamento del database storico:

```text
http://127.0.0.1:8000/statistics/database
```

Fermare qualunque modalità:

```text
Ctrl+C nel Terminale che sta eseguendo la dashboard
```

## La regola più importante

Non eseguire contemporaneamente demo e live.

Entrambe usano:

- porta `3000` per la dashboard;
- porta `8000` per il collector;
- lo stesso browser locale.

Prima di cambiare modalità:

1. premere `Ctrl+C`;
2. attendere che il Terminale torni al prompt;
3. avviare il nuovo comando.

Non serve cancellare file o reinstallare nulla.

## Database storico locale

Al primo avvio il backend scarica in background il dump CSV pubblicato dal
progetto Jolpica e crea `data/f1-history.sqlite`. Il file non viene incluso nella
repository: chi clona il progetto genera automaticamente la propria copia
locale usando soltanto Python e SQLite, senza chiavi API o scraper.

Il database conserva tutti i dati disponibili della Formula 1; le API
statistiche partono per default dal 2000. Il dump pubblico gratuito ha 14 giorni
di ritardo, quindi la gara corrente continua a essere letta dal feed live.

Per anticipare il download o forzare una ricostruzione:

```bash
./scripts/sync-f1-database.py
./scripts/sync-f1-database.py --force
```

## Come funziona la modalità live

`start-local.sh` avvia due processi:

1. il collector Python su `127.0.0.1:8000`;
2. l’interfaccia web su `localhost:3000`.

Il collector:

1. negozia una connessione con il servizio pubblico Formula 1;
2. apre un WebSocket SignalR Core;
3. si iscrive a sessione, piloti, timing, gomme, meteo, Race Control e Team
   Radio;
4. normalizza i pacchetti;
5. invia lo stato alla dashboard locale;
6. registra una copia compressa dei pacchetti in `recordings/`;
7. mantiene un log diagnostico in `diagnostics/`.

Se la connessione cade, il collector prova automaticamente a riconnettersi. Il
tempo tra i tentativi cresce da circa 1 fino a un massimo di 30 secondi.

La dashboard accetta esclusivamente una sessione con:

```text
Type = Race
Name = Race
```

Qualifiche, prove libere e Sprint vengono volutamente bloccate. Per questo prima
dell’attivazione della Race è normale vedere `RACE MODE ONLY`.

## Quando si attiva la connessione

Ci sono tre momenti diversi da non confondere.

### 1. Connessione tecnica

Può essere aperta prima della gara. Il collector può già negoziare il WebSocket
e ricevere lo snapshot della sessione che Formula 1 sta pubblicando in quel
momento.

Formula 1 conferma ufficialmente che il Live Timing può essere aperto prima
dell’inizio della sessione. Non pubblica però un minuto garantito nel quale il
feed cambia dalla sessione precedente alla Race.

### 2. Attivazione della sessione Race

Dipende dal servizio Formula 1, non dal nostro codice.

Prima dello switch il collegamento può essere perfettamente funzionante ma
contenere ancora:

```text
session_type: Qualifying
display_policy: LOCKED_UNTIL_RACE
race_topics_ready: false
race_topics_pending: ["LapCount"]
```

Quando Formula 1 pubblica la Race, ci aspettiamo:

```text
session_type: Race
race_session: true
display_policy: RACE_ENABLED
race_topics_ready: true
```

Non è necessario riavviare la dashboard per questo passaggio: la connessione
rimane aperta e il normalizzatore si sblocca quando riceve `SessionInfo` della
Race. Se Formula 1 chiude il socket durante il cambio sessione, il collector si
ricollega automaticamente.

### 3. Comparsa della griglia

I piloti compaiono quando la sessione Race fornisce `DriverList` e
`TimingData.Lines`.

La dashboard non ricostruisce la griglia dalle qualifiche e non inventa un
ordine. Usa solo la posizione pubblicata nel feed Race. Questo evita di mostrare
una griglia sbagliata dopo penalità, partenze dalla pit lane o cambi dell’ultima
ora.

Una registrazione ufficiale della Race 2025 analizzata nel progetto contiene,
nel primo snapshot delle 15:00, tutti i 20 piloti già ordinati e `LapCount`
impostato su `1/70`. Questo dimostra che la classifica è disponibile al momento
dell’avvio della sessione, ma non garantisce che venga pubblicata precisamente
alle 14:50.

## Risposta pratica alla domanda “alle 14:30 vedrò la griglia?”

**La connessione può e dovrebbe essere già attiva alle 14:30. La griglia alle
14:30 o alle 14:50 è possibile, ma non garantita.**

Alle 14:30 possiamo verificare con certezza:

- che il server Formula 1 risponde;
- che il WebSocket si apre;
- che meeting e circuito sono quelli giusti;
- che arrivano i topic obbligatori;
- che la dashboard e il recorder funzionano.

Possiamo vedere la griglia soltanto dopo che Formula 1 ha attivato la Race e
pubblicato le relative linee di timing.

Se alle 14:50 appare ancora `RACE MODE ONLY`, ma:

- il preflight dice `"ok": true`;
- il meeting è `Hungarian Grand Prix`;
- il badge non dice `SOURCE OFFLINE`;
- il contatore messaggi o `LAST UPDATE` continua a cambiare;

la connessione è funzionante. Il feed sta semplicemente pubblicando ancora la
sessione precedente.

Se alle 15:00–15:01 la Race non si attiva, quello diventa invece un problema da
controllare con `SYSTEM LOG` e con un nuovo preflight.

## Piano preciso per domenica 26 luglio 2026

L’orario ufficiale del Gran Premio d’Ungheria è:

```text
15:00 ora italiana
15:00 ora di Budapest
13:00 UTC
```

Roma e Budapest sono entrambe in UTC+2 in questa data.

Programma consigliato:

### 14:20 — preparazione

1. collegare il Mac alla corrente;
2. usare una rete stabile;
3. chiudere la demo con `Ctrl+C`, se è aperta;
4. aprire Terminale nella cartella del progetto.

### 14:25 — preflight

Eseguire:

```bash
./scripts/check-live-source.py
```

Esito minimo accettabile:

```json
{
  "ok": true,
  "transport": "signalrcore",
  "meeting": "Hungarian Grand Prix",
  "circuit_name": "Hungaroring"
}
```

Alle 14:25 è ancora accettabile leggere:

```json
{
  "session_type": "Qualifying",
  "display_policy": "LOCKED_UNTIL_RACE",
  "race_topics_ready": false
}
```

Questo significa: trasporto funzionante, Race non ancora pubblicata.

### 14:30 — avvio definitivo

Avviare:

```bash
./scripts/start-local.sh
```

Lasciare aperto questo Terminale per tutta la gara.

Aprire:

```text
http://localhost:3000
```

### 14:31 — controllo tecnico

Aprire:

```text
http://127.0.0.1:8000/health
```

Il risultato deve avere:

```json
{
  "ok": true
}
```

Nella dashboard controllare:

- badge `F1 API LIVE`;
- `RECORDER ACTIVE`;
- `SYSTEM LOG` non in stato `CRITICAL`;
- `MESSAGES` maggiore di zero;
- `LAST UPDATE` valorizzato;
- circuito `Hungaroring`.

### 14:40–14:50 — attesa dello switch

Non riavviare se la dashboard dice `RACE MODE ONLY` ma la sorgente è sana.

Quando Formula 1 attiva la Race dovrebbero apparire automaticamente:

- `RACE_ENABLED`;
- `LapCount`;
- tutti i piloti;
- ordine di partenza;
- gomme e informazioni disponibili pre-start;
- meteo e Race Control.

Formula 1 indica l’inno nazionale alle 14:44 e il flyover alle 14:48. Questi
orari sono utili come riferimento operativo, non come garanzia tecnica per
l’attivazione del feed.

### 14:55 — ultimo controllo

Controllare:

- che il contatore `MESSAGES` continui a salire;
- che `LAST UPDATE` non sia fermo;
- che `FEED HEALTH` sia `HEALTHY`;
- che non compaia `SOURCE OFFLINE`;
- se la Race è già attiva, che numero e ordine piloti siano plausibili.

### 15:00 — partenza

Al primo pacchetto Race completo ci aspettiamo:

- giro `1/70`;
- stato gara attivo;
- leaderboard ordinata;
- aggiornamento gap/intervalli;
- settori e microsettori che iniziano a colorarsi.

Non fare refresh ripetuti: il browser riceve gli aggiornamenti via WebSocket.

## Come capire se “è tutto messo bene”

Usare questa scala di controllo.

### Livello 1 — sorgente raggiungibile

Il preflight restituisce:

```text
ok = true
transport = signalrcore
meeting e circuit corretti
```

Questo verifica la connessione esterna, ma non prova ancora che la Race sia
attiva.

### Livello 2 — collector sano

`/health` restituisce:

```text
ok = true
feed_health = healthy
```

La dashboard mostra:

```text
F1 API LIVE
RECORDER ACTIVE
MESSAGES > 0
```

### Livello 3 — Race pronta

Il preflight o lo stato della dashboard indicano:

```text
session = Race
RACE_ENABLED
race_topics_ready = true
```

### Livello 4 — timing operativo

La leaderboard contiene piloti reali e:

- gap e intervalli si aggiornano;
- giri completati avanzano;
- settori e microsettori cambiano;
- meteo e Race Control ricevono eventi.

## Come eseguire la demo

Prima fermare la live, se è attiva:

```text
Ctrl+C
```

Poi:

```bash
./scripts/start-demo.sh
```

Aprire:

```text
http://localhost:3000
```

La demo dura circa 45 secondi e deve mostrare chiaramente:

```text
DEMO SIMULATION
SYNTHETIC REPLAY
```

Contiene 10 giri con gialle, Safety Car, VSC, pioggia, rossa, ripartenza,
penalità, pit-stop, ritiro, settori, microsettori e vittoria di Charles
Leclerc.

Per eseguirla più velocemente:

```bash
APEX_DEMO_SPEED=3 ./scripts/start-demo.sh
```

Ogni avvio rigenera la demo. Su un clone nuovo usa il roster sintetico incluso
nel codice, quindi non richiede registrazioni private né accesso al feed live.
Se è disponibile una registrazione completa locale, può usarne roster e
circuito senza includere quella registrazione nella repository.

Per scegliere esplicitamente una registrazione privata:

```bash
APEX_DEMO_SOURCE_RECORDING=/percorso/assoluto/gara.ndjson.gz \
  ./scripts/start-demo.sh
```

## Fermare e resettare

### Refresh della pagina

Ricaricare `localhost:3000`:

- non ferma il collector;
- non perde la registrazione;
- non azzera lo stato della gara;
- riapre il WebSocket e riceve lo snapshot corrente.

Usarlo se l’interfaccia sembra bloccata ma il Terminale continua a ricevere
messaggi.

### Reset normale

È il reset consigliato:

1. premere `Ctrl+C`;
2. attendere il ritorno del prompt;
3. eseguire di nuovo `./scripts/start-local.sh` oppure
   `./scripts/start-demo.sh`.

Il riavvio:

- crea un normalizzatore vuoto;
- apre una nuova connessione;
- crea una nuova registrazione;
- crea un nuovo log diagnostico;
- non cancella le prove del run precedente.

### Se una porta è ancora occupata

Controllare:

```bash
lsof -nP -iTCP:3000 -sTCP:LISTEN
lsof -nP -iTCP:8000 -sTCP:LISTEN
```

Se appare un processo rimasto aperto, usare prima il suo Terminale e
`Ctrl+C`. Se quel Terminale non esiste più:

```bash
kill <PID>
```

Sostituire `<PID>` con il numero mostrato da `lsof`, attendere qualche secondo
e riprovare.

Non cancellare `recordings/` o `diagnostics/` per risolvere una porta occupata:
non servirebbe e rimuoverebbe informazioni utili.

### Reset completo dell’ambiente

Non è previsto come operazione di gara. Va fatto solo se `.venv` è mancante o
corrotto:

```bash
./scripts/setup.sh --runtime-only
```

Non eseguire questa procedura nei minuti precedenti alla gara se il progetto si
avvia normalmente.

## Problemi comuni

| Sintomo | Significato probabile | Azione |
|---|---|---|
| `localhost refused to connect` | Dashboard non avviata | Eseguire `./scripts/start-local.sh` |
| `RACE MODE ONLY` prima delle 15:00 | Feed ancora su Qualifying | Attendere, senza riavviare |
| `SOURCE OFFLINE` | WebSocket esterno non collegato | Aprire `SYSTEM LOG`, eseguire il preflight |
| `FEED STALE` | Nessun pacchetto recente | Attendere la riconnessione automatica e controllare la rete |
| `RECORDER OFF` | Backend non attivo correttamente | Controllare il Terminale e `/health` |
| Porta `3000` o `8000` occupata | Vecchia demo/live ancora aperta | Fermarla con `Ctrl+C` |
| Piloti presenti nel preflight ma non nella UI | Sessione non Race | Verificare `session_type` |
| Team Radio a zero | Nessuna clip Race ancora pubblicata | Non blocca il timing principale |

Il watchdog segnala:

- `WARNING` dopo circa 25 secondi senza nuovi pacchetti;
- `CRITICAL` dopo circa 60 secondi;
- durante una gara attiva, `CRITICAL` richiede automaticamente una nuova
  connessione al feed;
- dopo la bandiera a scacchi il controllo viene sospeso, perché il silenzio
  della sessione finalizzata è normale.
- `FEED_RECOVERED` quando il flusso riprende.

## Se qualcosa non funziona durante la gara

Non fermare subito il backend: il recorder potrebbe continuare a raccogliere i
pacchetti necessari per capire il problema.

1. aprire `SYSTEM LOG`;
2. annotare l’ora del problema;
3. premere `DOWNLOAD REPORT`;
4. conservare l’ultima registrazione in `recordings/`;
5. conservare `diagnostics/latest-report.json`;
6. allegare il report alla segnalazione del problema.

Link diretti:

```text
http://127.0.0.1:8000/diagnostics/report
http://127.0.0.1:8000/diagnostics/download
```

## Dopo la gara

1. attendere circa due minuti dopo la bandiera a scacchi;
2. verificare che la classifica sia arrivata allo stato `RACE FINISHED`;
3. premere `Ctrl+C`;
4. conservare il file più recente in `recordings/`;
5. non cancellare i diagnostici fino a quando il test non è stato valutato.

## Verifica eseguita sabato 25 luglio 2026

Il preflight reale eseguito durante la preparazione ha restituito:

```text
ok: true
transport: signalrcore
session_type: Qualifying
meeting: Hungarian Grand Prix
circuit_name: Hungaroring
drivers: 22
driver_directory: 23
race_topics_ready: false
race_topics_pending: LapCount
```

Questo è il comportamento corretto il sabato: la connessione funziona, ma la
Race non è ancora la sessione pubblicata.

## Fonti ufficiali

- [Formula 1 — timetable completo del Gran Premio d’Ungheria
  2026](https://www.formula1.com/en/latest/article/formula-1-aws-hungarian-grand-prix-2026.6rqroq0TO24FJxxSOxwXVq)
- [Formula 1 — orari ufficiali di partenza della stagione
  2026](https://www.formula1.com/en/latest/article/official-grand-prix-start-times-for-2026-f1-season-confirmed.2UgPfArqH76tzlOYh21jSG.2UgPfArqH76tzlOYh21jSG)
- [Formula 1 — Live Timing accessibile prima dell’inizio della
  sessione](https://www.formula1.com/en/latest/article/you-speak-we-listen-the-latest-f1-live-timing-improvements.G9HzG04abEZ7wSosVjUfg)

Nota: Formula 1 documenta il prodotto Live Timing, ma non pubblica un contratto
ufficiale per l’endpoint SignalR Core anonimo usato da questo progetto. Per
questo il preflight del giorno gara rimane obbligatorio.
