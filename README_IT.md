# klipper-eddy-tap-tools

Due moduli Klipper per le **sonde a correnti parassite** (BTT Eddy e altre che usano `probe_eddy_current` di Klipper):

| Modulo | Comandi | Cosa fa |
|---|---|---|
| `tap_mesh_fix` | `TAP_Z_REF`, `TAP_MESH_FIX` | Usa i **tap** dell'ugello per fissare lo zero Z vero e correggere inclinazione/offset della mesh `rapid_scan` |
| `plate_profiles` | `PLATE`, `PLATE_SAVE` | Tiene **una calibrazione Eddy per ogni piatto** (PEI liscio, testurizzato, ...) e passa dall'uno all'altro |

🇬🇧 [English version](README.md) (più completa: esempi di output e dettagli)

> ⚠️ Sono moduli di terze parti, non fanno parte di Klipper. Usano parti interne di Klipper (`bed_mesh`, tap dell'Eddy), quindi un aggiornamento di Klipper può romperli. Prova con calma e guarda i primi tap con la mano sull'emergenza.

Provato su: Klipper v0.13.0-642, BTT Eddy USB, CoreXY, PLA/PETG/ASA/TPU.

---

## Perché

### tap_mesh_fix
La sonda Eddy misura il piatto **senza contatto**: la mesh riproduce benissimo la *forma* del piatto, ma a caldo l'altezza assoluta e l'inclinazione possono sbagliare di qualche centesimo (deriva termica, dilatazione del piatto, spessore del foglio).

Klipper sa già fare il **tap** con l'Eddy (`PROBE METHOD=tap`): l'ugello tocca il piatto e la sonda sente il contatto. È la misura *vera*, ma fare tutta la mesh a tap sarebbe lentissimo.

Il modulo mette insieme le due cose:

1. **`TAP_Z_REF`**: tocca il piatto più volte nello stesso punto e mette Z=0 sulla mediana (l'idea della documentazione Klipper, *Eddy_Probe.md → Homing correction macros*, con nuovi tentativi e controllo dei tap anomali).
2. **`TAP_MESH_FIX`**: dopo una mesh veloce `rapid_scan` fa **5 tap** (centro + 4 angoli dell'area della mesh), calcola l'errore mesh-tap in ogni punto e somma a tutta la mesh una superficie di correzione:
   - **bilineare** sui 4 angoli → corregge inclinazione e svergolamento
   - una **conca/cupola** (zero sui bordi) → fa passare la superficie esattamente per il tap centrale
   - fuori dal rettangolo dei tap continua solo la parte bilineare (limitata)

   Risultato: forma dalla scansione Eddy, altezza dal contatto vero dell'ugello. Se un errore supera `max_error` la mesh non viene toccata.

Sicurezze:
- **Area consentita per i tap** (`x_min`/`x_max`/`y_min`/`y_max`): se la bobina è spostata rispetto all'ugello, durante il tap deve stare sopra il piatto, altrimenti non sente il contatto e l'ugello continua a spingere. I tap fuori area vengono rifiutati e i 5 punti spostati dentro.
- **Tap a vuoto**: un tap "riuscito" lontano da dove la mesh vede il piatto (`max_tap_dev`) viene scartato e ripetuto.
- **Nuovi tentativi** se un tap viene rifiutato; dopo due di fila può lanciare una macro di pulizia ugello (`clean_gcode`), di solito la colpa è plastica sulla punta.
- `DRY=1` per vedere la correzione senza applicarla.

### plate_profiles
Piatti diversi l'Eddy li legge diversamente: sulla mia stampante un PEI liscio e uno testurizzato differivano di ~2200 Hz, circa **0,3 mm** alla stessa altezza. Una calibrazione sola non va bene per tutti.

`plate_profiles` salva i valori del piatto (`reg_drive_current`, `calibrate`, `tap_threshold`, `calibration_temp`) in un piccolo file per piatto e carica quello giusto con un comando. `drift_calibration` resta globale.

Per quelle opzioni non si può più usare `SAVE_CONFIG` (Klipper rifiuta di sovrascrivere valori che vengono da un file incluso): al suo posto si usa `PLATE_SAVE`, che le toglie anche dalle modifiche in sospeso di `SAVE_CONFIG`.

---

## Installazione

Sul Raspberry (o l'host di Klipper):

```bash
cd ~
git clone https://github.com/Alex89749/klipper-eddy-tap-tools.git
cd klipper-eddy-tap-tools
./install.sh            # oppure: ./install.sh /percorso/di/klipper
```

Lo script **collega** i moduli in `~/klipper/klippy/extras/` e li aggiunge a `.git/info/exclude` di Klipper, così l'update manager non vede il repo di Klipper "sporco". Disinstallazione: `./install.sh -u`.

Aggiornamenti da Mainsail/Fluidd (facoltativo), in `moonraker.conf`:

```ini
[update_manager klipper-eddy-tap-tools]
type: git_repo
path: ~/klipper-eddy-tap-tools
origin: https://github.com/Alex89749/klipper-eddy-tap-tools.git
primary_branch: main
managed_services: klipper
install_script: install.sh
```

Poi aggiungi le sezioni qui sotto e riavvia Klipper (`sudo systemctl restart klipper`).

---

## tap_mesh_fix

Serve: Klipper con il tap dell'Eddy (`PROBE METHOD=tap` funziona), `tap_threshold` calibrato, homing fatto, mesh attiva.

```ini
[tap_mesh_fix]
y_max: 155          # vedi sotto: la bobina deve restare sopra il piatto!
#x_min:
#x_max:
#y_min:
#margin: 8          # mm di rientro dai bordi della mesh per i tap agli angoli
#z_clear: 5         # quota per gli spostamenti tra un tap e l'altro
#speed: 150         # mm/s spostamenti XY
#max_error: 1.0     # mm, oltre non tocca la mesh
#settle: 0.6        # s di pausa dopo lo spostamento, prima del tap
#retries: 4         # tentativi se un tap viene rifiutato
#min_span: 40       # mm, mesh più piccole: corregge solo l'offset
#max_tap_dev: 0.5   # mm, più lontano dalla mesh = tap a vuoto
#clean_gcode:       # es. CLEAN_NOZZLE, dopo due tap rifiutati
#ref_x:             # punto di TAP_Z_REF (default: centro piatto)
#ref_y:
```

**Area dei tap:** il tap lo fa l'ugello, ma lo sente la *sonda*. Calcola fin dove può andare l'ugello con la bobina ancora sopra il piatto. Esempio: sonda 41,7 mm dietro l'ugello (`y_offset: 41.7`), piatto che finisce a Y 235 → la bobina esce quando l'ugello supera Y ≈ 193; con margine `y_max: 155`.

| Comando | Descrizione |
|---|---|
| `TAP_Z_REF [X=] [Y=] [SAMPLES=3] [MAX_RANGE=0.12]` | `SAMPLES` tap, controlla che siano entro `MAX_RANGE`, Z=0 sulla mediana |
| `TAP_MESH_FIX [DRY=1]` | 5 tap e correzione della mesh attiva (`DRY=1`: solo resoconto) |

Esempio di inizio stampa:

```gcode
G28
; piatto in temperatura, ugello pulito (fondamentale per tap affidabili)
TAP_Z                                             ; macro attorno a TAP_Z_REF
BED_MESH_CALIBRATE METHOD=rapid_scan ADAPTIVE=1
TAP_MESH_FIX
SET_GCODE_OFFSET Z=0.05                           ; ritocco del primo layer
```

Metti `[bed_mesh] zero_reference_position` nello stesso punto di `TAP_Z`. Esempio completo: [`examples/tap_mesh_fix.cfg`](examples/tap_mesh_fix.cfg).

Consigli: tap con l'ugello **pulito e a ~150 °C** (scioglie i residui ma non cola). Se il primo tap dopo uno spostamento scatta troppo presto, alza `settle` (2 s va bene).

---

## plate_profiles

```ini
# printer.cfg, PRIMA di [probe_eddy_current btt_eddy]
[include plate_active.cfg]

[plate_profiles]
eddy: btt_eddy                 # nome della tua [probe_eddy_current]
#folder: plates                # profili: <cartella config>/plates/<nome>.cfg
#active_file: plate_active.cfg
```

Poi **togli** `reg_drive_current`, `calibrate` e `tap_threshold` da `[probe_eddy_current btt_eddy]` (anche dal blocco `SAVE_CONFIG` in fondo a `printer.cfg`) e `calibration_temp` da `[temperature_probe btt_eddy]`. Fai prima un backup di `printer.cfg`.

Per ogni piatto:

```gcode
; monta il piatto
PROBE_EDDY_CURRENT_CALIBRATE CHIP=btt_eddy   ; prova carta, ACCEPT
PLATE_SAVE NAME=pei_liscio                   ; al posto di SAVE_CONFIG
```

Consiglio: fai l'homing sul piatto già calibrato, vai al centro, *poi* cambia piatto e calibra. Alza il timeout (`SET_IDLE_TIMEOUT TIMEOUT=3600`) così i motori restano accesi.

| Comando | Descrizione |
|---|---|
| `PLATE` | Mostra il piatto attivo e i profili |
| `PLATE NAME=x [FORCE=1]` | Carica il profilo `x` e riavvia Klipper. Rifiutato in stampa/pausa o con una calibrazione non salvata (salvo `FORCE=1`) |
| `PLATE_SAVE [NAME=x]` | Salva i valori Eddy in sospeso nel profilo `x` (default: attivo), lo attiva e riavvia. Un profilo esistente viene salvato come `x.cfg.bak-<data>` |

Nelle macro: `printer["plate_profiles"].active` e `.profiles`. Offset Z per piatto:

```jinja
{% set ZOFF_PLATE = {"pei_testurizzato": 0.06} %}
{% set ZOFF = ZOFF_PLATE.get(printer["plate_profiles"].active, 0.05) %}
SET_GCODE_OFFSET Z={ZOFF}
```

---

## Licenza

GPLv3, come Klipper. Vedi [LICENSE](LICENSE).
