# Guida alla pubblicazione di Apex Live

Questa guida contiene la procedura e i testi pronti per pubblicare Apex Live
come repository GitHub pubblica e presentarlo su LinkedIn.

## Identità consigliata

**Nome repository**

```text
apex-live
```

Se il nome non fosse disponibile:

```text
apex-live-f1
```

**Descrizione GitHub**

```text
Local-first Formula 1 race timing wall with live, replay and demo modes, built with Python, FastAPI, React and WebSockets.
```

**Topics**

```text
formula-1
f1
live-timing
motorsport
race-timing
fastapi
python
react
typescript
websocket
sqlite
dashboard
data-visualization
open-source
```

**Homepage**

Lasciare inizialmente il campo vuoto. Aggiungere un URL solo quando esisterà
una demo pubblica stabile. `localhost:3000` non è un indirizzo pubblico.

## Che cos'è Apex Live

### Presentazione breve in italiano

Apex Live è una timing wall Formula 1 open source, focalizzata esclusivamente
sulla gara. Raccoglie il timing pubblico in un backend Python/FastAPI e lo
trasforma in una dashboard React con classifica, gap, settori, gomme, meteo,
Race Control, Team Radio, ritardo personalizzabile e proiezioni del campionato.
Può funzionare in modalità live, replay o demo sintetica completamente locale.

### Short pitch in English

Apex Live is an open-source, race-only Formula 1 timing wall. A Python/FastAPI
collector turns the public timing stream into a React dashboard with
leaderboard, gaps, sectors, tyres, weather, Race Control, Team Radio, custom
delay and provisional championship projections. It supports live, recorded
replay and a fully self-contained demo.

### Il problema che prova a risolvere

Durante una gara, i dati utili sono spesso distribuiti tra timing,
telecronaca, messaggi di direzione gara e classifiche. Apex Live prova a
riunirli in una sola interfaccia leggibile, mantenendo sempre evidente se il
dato è live, ritardato, registrato, sintetico, obsoleto o non disponibile.

### Perché è tecnicamente interessante

- live, replay e demo attraversano lo stesso normalizzatore e la stessa UI;
- il parser accetta soltanto sessioni Grand Prix Race;
- i pacchetti possono essere registrati localmente per debugging riproducibile;
- un buffer coerente applica un ritardo personalizzato a tutta la dashboard;
- il watchdog distingue silenzio della sorgente e problemi del codice locale;
- le statistiche storiche usano Python e SQLite, senza LLM, scraper o API key;
- la demo sintetica permette di valutare il progetto anche senza una gara
  attiva.

## Pubblicazione con GitHub CLI

La cartella è già una repository Git e contiene già README, `.gitignore` e
licenza. Non inizializzare una seconda repository dentro questa cartella.

Prima del push:

```bash
make release-check
git status
git add .
git commit -m "Prepare Apex Live for public release"
git branch -M main
```

Autenticarsi e creare la repository pubblica:

```bash
gh auth login
gh repo create apex-live \
  --public \
  --source=. \
  --remote=origin \
  --description "Local-first Formula 1 race timing wall with live, replay and demo modes, built with Python, FastAPI, React and WebSockets." \
  --push
```

Il remote `origin` sarà GitHub. L'eventuale remote `sites` già configurato può
rimanere separato.

## Pubblicazione dal sito GitHub

1. Aprire `https://github.com/new`.
2. Selezionare il proprio profilo come owner.
3. Inserire `apex-live` come nome.
4. Incollare la descrizione proposta sopra.
5. Selezionare **Public**.
6. Non aggiungere README, `.gitignore` o licenza: esistono già localmente.
7. Creare la repository.
8. Copiare l'URL HTTPS mostrato da GitHub.
9. Nel terminale del progetto eseguire:

```bash
git branch -M main
git remote add origin https://github.com/USERNAME/apex-live.git
git push -u origin main
```

Sostituire `USERNAME` con il proprio username GitHub.

## Configurazione subito dopo il primo push

### About e Topics

Nella pagina principale della repository, usare l'icona a forma di ingranaggio
accanto ad **About**:

- incollare la descrizione;
- aggiungere i topic proposti;
- attivare **Releases**;
- lasciare vuota la homepage finché non esiste una demo pubblica.

### Social preview

In **Settings → General → Social preview**, caricare:

```text
public/og-timing-wall.png
```

L'immagine inclusa nella repository è PNG, ha sfondo pieno, risoluzione
1280×720 ed è inferiore a 1 MB.

### Sicurezza

In **Settings → Advanced Security**:

- verificare Secret scanning;
- abilitare Push protection, quando disponibile;
- verificare Dependabot alerts e security updates;
- abilitare Private vulnerability reporting.

Il file `SECURITY.md`, la configurazione Dependabot e il controllo locale
anti-segreti sono già inclusi.

### Qualità del branch

In **Settings → Branches** o **Rules → Rulesets**, proteggere `main` e
richiedere che passino:

- `Python 3.12`;
- `Node.js 22`.

Per un progetto personale si può iniziare senza obbligare una seconda
approvazione, mantenendo però obbligatori i controlli CI.

### Community

Aprire **Insights → Community Standards** e verificare che GitHub riconosca:

- README;
- LICENSE;
- CONTRIBUTING;
- CODE_OF_CONDUCT;
- SECURITY;
- issue e pull request template.

Questi file sono già presenti nella repository.

## Prima release

Dopo il primo push e dopo il passaggio della CI, creare una release:

```bash
gh release create v0.1.0 \
  --title "Apex Live v0.1.0 — Public Preview" \
  --notes "First public preview of the local-first Formula 1 race timing wall."
```

Usare **Public Preview** comunica correttamente che il progetto è funzionante
ma dipende ancora da una sorgente live pubblica e non documentata.

## Testo LinkedIn pronto

### Versione consigliata

```text
Ho pubblicato Apex Live, un progetto open source nato per rendere più leggibile ciò che succede durante una gara di Formula 1.

È una timing wall race-only che raccoglie il timing pubblico e lo trasforma in una dashboard locale con:

• classifica, gap, intervalli, best lap e last lap
• settori, mini-settori, gomme e pit stop
• meteo, Race Control e Team Radio
• ritardo personalizzabile dell'intera dashboard
• proiezione live dei campionati piloti e costruttori
• statistiche storiche Formula 1 tramite un database SQLite locale

Il backend è scritto in Python e FastAPI; il frontend usa React e TypeScript. Live, replay e demo attraversano lo stesso flusso dati, e ogni stato viene indicato chiaramente: nessun dato sintetico viene presentato come live.

Non utilizza LLM, scraper web, account Formula 1 o API a pagamento. La demo inclusa permette di provarlo anche quando non c'è una gara.

È una public preview: il feed live è pubblico ma non documentato, quindi il progetto è sperimentale e non sostituisce i dati ufficiali FIA.

Il codice originale è distribuito con licenza MIT. I dati live e storici restano soggetti ai termini dei rispettivi fornitori; il progetto è pensato per uso personale e non commerciale.

Repository: [INSERIRE URL GITHUB]

Mi farebbe piacere ricevere feedback soprattutto su leggibilità durante la gara, affidabilità del collector e statistiche che avrebbe senso aggiungere.

#Formula1 #OpenSource #Python #React #FastAPI #DataVisualization
```

### Versione breve

```text
Ho appena pubblicato Apex Live: una timing wall Formula 1 open source e local-first, costruita con Python/FastAPI, React, TypeScript e WebSockets.

Mostra timing, settori, gomme, meteo, Race Control, Team Radio, delay personalizzato e proiezioni del campionato. Include anche replay e una demo sintetica che funziona senza una gara attiva.

Il progetto non usa LLM, scraper o API a pagamento ed è trasparente su ogni stato del dato.

Repo: [INSERIRE URL GITHUB]

Feedback e contributi sono benvenuti.

#Formula1 #OpenSource #Python #React
```

## Cosa aggiungere personalmente

Prima di pubblicare il post, completare questi elementi:

- l'URL reale della repository;
- una frase personale sul motivo per cui hai iniziato il progetto;
- uno screenshot reale o un breve video della demo in esecuzione;
- il tipo di feedback che vuoi ricevere;
- il tuo nome o username nel copyright, se preferisci sostituire la dicitura
  generica `Apex Live contributors`;
- la conferma che accetti il riutilizzo anche commerciale del tuo codice
  originale, previsto dalla licenza MIT.

Una frase personale efficace può seguire questo modello:

```text
Ho iniziato a costruirlo perché durante le gare mi mancava [PROBLEMA CONCRETO], e volevo capire se fosse possibile [OBIETTIVO PERSONALE].
```

Evitare di presentare il feed come API ufficiale o il progetto come prodotto
affiliato a Formula 1. Il valore del lancio è nel problema risolto, nelle scelte
tecniche e nella trasparenza sui limiti.

La licenza MIT riguarda il codice originale, non assegna una licenza sui dati
Formula 1 o Jolpica e non autorizza la redistribuzione di registrazioni o Team
Radio. Consultare `THIRD_PARTY_NOTICES.md` prima del lancio.
