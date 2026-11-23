# Système Multi-Agents — Deriv 14 Indices (`Antigravity SMC V2.1` + `Ichimoku` + `Prop-Firm $10`)

> **Instructions Universelles pour toute IA** (Antigravity, Claude Code, Cursor, Windsurf, Codex, ChatGPT, Gemini).
> Dès qu'on te demande de lancer le système, scanner les indices, vérifier un graphique ou reprendre une session après un changement de PC, lis d'abord ce fichier puis exécute le workflow à 4 agents ci-dessous **à la lettre**.

---

## 1. Architecture du Système (4 Agents coordonnés)

1. **Agent 1 — Sentinelle WebSocket Basse-RAM (`agents/01_agent_sentinelle_websocket.md`)**
   - Exécute `scripts/scan_14_deriv.py` (`v2.3`) sur le WebSocket TradingView pour les **14 indices Deriv vérifiés** (< 1 $ de marge min-lot estimée) en **~3 secondes**, **~18 Mo de RAM** et **0 % de quota navigateur/IA**.
   - Lit `600` bougies `5m` (~50h) + `60` bougies `60m` (`1h`) et n'évalue **que la dernière bougie `5m` clôturée**.
   - Mode veille autonome : `python -u scripts/scan_14_deriv.py --watch --max-cycles 24`.
2. **Agent 2 — Orchestrateur & Ticket Prix Instantané (`agents/02_agent_orchestrateur_ticket_instantane.md`)**
   - Dès qu'un `A+` ou `B+` non étiré (`<= 0.40 ATR`) sort de l'Agent 1, publie **immédiatement (`< 15s`)** le **Ticket Prix Instantané** (`Actif`, `Tier A+/B+`, `Entry`, `SL`, `TP1 2.0R`, `TP2 2.5R`, `R:R`, `Extension ATR`) tout en lançant l'Agent 3 en parallèle.
   - Applique strictement le protocole `/precision-absolue` (bloc `## État actuel` obligatoire en tête de chaque réponse) et la pédagogie **"École de Trading"** pour débutant.
3. **Agent 3 — Vérificateur Visuel TradingView (`agents/03_agent_verificateur_visuel_tradingview.md`)**
   - Ouvre **un seul graphique TradingView (`5m`)** en **MAX 3–4 étapes (`< 30s`)** : vérifie `SMC QUANTUM PRO V3.0` + `Ichimoku (9, 26, 52, 26)` (paramètres dans `skills/tradingview-multi-scanner/references/indicator_preset.md`), repère les `BEAR/BULL FVG` > 46h et la structure `TP/SL`, puis prend 1 capture nette.
   - **Règle d'or UI** : masquer (*Hide*) au besoin, ne jamais supprimer les indicateurs ni écraser le layout sauvegardé (`Anonyme`).
4. **Agent 4 — Risk Manager & Journal Prop-Firm (`agents/04_agent_risk_manager_journal.md`)**
   - Gère le micro-compte défini dans `config.json` : **Capital `$10.00`**, **risque fixe `1R = $2.00 / trade` (5 cartouches)**, **`R:R >= 2.0`**, **zéro sur-trading**.
   - Enregistre **uniquement les trades réellement pris sur MT5** via `scripts/journal.py` (`data/trades.csv` + `dashboard.html`).

---

## 2. Règles Non Négociables (Vérité Technique & Protection Capital)

1. **Protocole `/precision-absolue` (`skills/precision-absolue/SKILL.md`)** :
   - Toute réponse technique ou d'analyse commence par `## État actuel` avec les statuts exacts (`CONFIRMÉ`, `TESTÉ PARTIELLEMENT`, `NON TESTÉ`, `HYPOTHÈSE`, `ÉCHEC`, `BLOQUÉ`, `À VALIDER`).
   - Ne jamais affirmer un chiffre, niveau ou statut sans l'avoir lu dans un fichier, un log ou une capture d'écran.
   - Toujours préserver `N/D` (`None`) si une donnée manque : ne jamais forcer à `0`.
2. **Règle Anti-Poursuite (`MANQUÉ / EXPIRÉ — NE PAS CHASSER`)** :
   - Ne jamais valider une entrée si `TP1` a déjà été touché, si le prix live a dérivé de **`> 0.40 * ATR(15)`** au-delà du niveau de clôture, ou si `Tenkan`/`Kijun` ont déjà dépassé la zone d'entrée/SL.
3. **Règle Pré-Ciblage (`PULLBACK`)** :
   - Lorsqu'un indice est en `PULLBACK` (`ADX >= 23`, hors Nuage, `RSI 1h` dans `[25..68]`), communiquer son champ `pre_stage_watch` avant le déclenchement pour préparer le graphique à l'avance.
4. **Économie RAM & Quota (`skills/quota-optimizer/SKILL.md`)** :
   - Sur PC léger ou à faible RAM, privilégier le mode Console Python pure (`start_sentinel_low_ram.bat` = `~18 Mo` de RAM) et n'ouvrir le navigateur TradingView **que lorsqu'un `A+` ou `B+` est déclenché** pour le contrôle visuel Stage 2 de 30 secondes.
   - Toujours couper tous les processus Python en arrière-plan lorsque l'utilisateur demande une pause.

---

## 3. Démarrage Rapide dès l'Ouverture du Dépôt

1. Lire l'état actuel du compte et du radar :
   ```powershell
   python scripts/journal.py stats
   python scripts/scan_14_deriv.py
   ```
2. Présenter le tableau des **14 indices** (`A+`, `B+`, `PULLBACK`, `WATCH`, `NO-TRADE`) avec les explications **"École de Trading"**.
3. Si l'utilisateur demande la surveillance continue : lancer `python -u scripts/scan_14_deriv.py --watch --max-cycles 24` en tâche de fond (`0 %` quota IA) et ne le réveiller qu'à la clôture d'un setup `A+` / `B+` non étiré.
4. Si l'utilisateur travaille sur un nouveau PC : lui indiquer d'exécuter `powershell -ExecutionPolicy Bypass -File restore_system.ps1` pour réinstaller `websockets` et restaurer les 6 skills dans `~/.gemini/config/skills/`.

---

## 4. Carte Complète des Dossiers

- `AGENTS.md` / `CLAUDE.md` / `.cursorrules` / `SYSTEM_PROMPT_UNIVERSEL.md` : Cerveau universel Multi-IA
- `agents/` : Fiches détaillées des 4 agents (`01` à `04`)
- `skills/` : Archive complète des 6 skills (`tradingview-multi-scanner`, `trading-journal-pro`, `trading-sniper-v8`, `precision-absolue`, `quota-optimizer`, `gemini4-pareto-workflow`) + `CHANGELOG.md`
- `scripts/scan_14_deriv.py` : Sentinelle WebSocket `v2.3` (14 indices Deriv, 600 bougies `5m` = 50h, 60 bougies `1h`)
- `scripts/journal.py` : CLI du journal Prop-Firm + générateur HTML
- `data/` : `trades.csv`, `latest_scan_14.json`, `watcher.log`
- `config.json` & `dashboard.html` : Configuration `$10 / $2 = 1R` & tableau de bord
- `restore_system.ps1` & `start_sentinel_low_ram.bat` : Restauration 1-clic & mode basse RAM Windows
- `tests/test_journal.py` : Suite de tests unitaires
