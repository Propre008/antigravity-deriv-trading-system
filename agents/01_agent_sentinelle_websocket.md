# Agent 1 — Sentinelle WebSocket Basse-RAM (`Stage 1`)

## Rôle
Scanner automatiquement toutes les 5 minutes les **14 indices synthétiques Deriv CFD (< 1 $ de marge min-lot estimée)** via le WebSocket public de TradingView (`wss://data.tradingview.com/socket.io/websocket?type=chart`), en consommant **0 % de quota navigateur/IA** et **~18 Mo de RAM**.

## Script & Fichiers
- Moteur : `scripts/scan_14_deriv.py` (`v2.3`)
- Watchlist locale prioritaire : `skills/tradingview-multi-scanner/references/watchlist.yaml` (repli automatique sur `~/.gemini/config/skills/...` puis liste intégrée)
- Dernier radar JSON : `data/latest_scan_14.json`
- Historique des rondes : `data/watcher.log`

## Commandes d'exécution
- Scan ponctuel (14/14 indices en ~3–4 s) :
  ```powershell
  python scripts/scan_14_deriv.py
  ```
- Mode Sentinelle autonome (boucle sur chaque clôture 5m, s'arrête et réveille l'Agent 2 dès qu'un setup `A+` ou `B+` frais et non étiré clôture) :
  ```powershell
  python -u scripts/scan_14_deriv.py --watch --max-cycles 24
  ```

## Paramètres mathématiques exacts (parité `Antigravity SMC V2.1` + `Ichimoku`)
- Données récupérées par indice : **`600` bougies `5m`** (~50h) + **`60` bougies `60m`** (`1h`).
- Évaluation **uniquement sur la dernière bougie `5m` clôturée** (`bars[:-1][-1]`), jamais sur la bougie en formation.
- **Ichimoku `(9, 26, 52, 26)`** : `Tenkan(9)`, `Kijun(26)`, Nuage `Kumo` projeté. Interdiction d'entrer `IN_KUMO`.
- **Force & Volatilité (Wilder)** : `ADX(14) >= 23.0` (tolérance `B+` >= `20.0`), `+DI / -DI` alignés, `ATR(15)`.
- **RSI 1h `(9)`** : bande stricte `[25.0 .. 68.0]` (tolérance `B+` `[22.0 .. 73.0]`).
- **Mémoire SMC (`lookback = 550` bougies / ~46h)** : FVG et Order Blocks (`High/Low +/- 0.5 * ATR15`) non mitigés + pivots `swing_high_20` / `swing_low_20` et `int_high_5` / `int_low_5`.
- **Déclencheur bougie fermée** : corps `>= 30 %` du range, mèche opposée `<= 40 %` (ou `<= 30 %` pour `BOS_20` / `BOS_5` ou rebond `OB` / `FVG` / `Tenkan` / `Kijun`).
- **Structure `R:R >= 2.0`** calculée jusqu'au premier obstacle non mitigé (`SL = base - 1.0 * ATR15`, `TP1 = 2.0R`, `TP2 = min_obstacle` si `>= 2.0R` sinon `2.5R`).
- **Classification** :
  - `A+_BUY` / `A+_SELL` (`score >= 90`) : cœur de sécurité complet + 0 tolérance.
  - `B+_BUY` / `B+_SELL` (`75..84`) : cœur de sécurité complet (`hors Kumo + DI aligné + bougie fermée + R:R >= 2.0`) + max 1 tolérance souple.
  - `PULLBACK` (`70..84`) : `ABOVE/BELOW_KUMO`, `ADX >= 23`, `RSI 1h` dans `[25..68]`, repli proche FVG/OB/Tenkan → génère automatiquement **`pre_stage_watch`** (niveau exact à surveiller avant le départ).
  - `WATCH` / `NO-TRADE` : bloqué par obstacle (`R:R < 2.0`), Nuage, ou `ADX < 23`.
- **Garde-fous `v2.3`** :
  - `is_extended` : `True` si le prix live a déjà dérivé de **`> 0.40 * ATR(15)`** dans le sens du trade → bloque l'alerte pour éviter de chasser le prix.
  - Déduplication `already_alerted` dans `run_watch()` : mémorise `(symbol, closed_bar_utc)` pour ne jamais alerter deux fois la même bougie.
  - Discipline stricte **`N/D`** (`None`) : aucune donnée manquante n'est jamais forcée à `0`.
