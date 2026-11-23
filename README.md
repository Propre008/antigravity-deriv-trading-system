# Système Multi-Agents Deriv 14 Indices & Prop-Firm Journal Pro

Système complet de détection multi-indices sur **TradingView (`Antigravity SMC - Universal Pro V2.1` + `Ichimoku 9,26,52,26`)**, avec Sentinelle WebSocket basse-RAM (`0 %` quota IA/navigateur) et journal de risque micro-compte **`$10.00 / $2.00 = 1R`**.

---

## 🧠 Compatibilité Multi-IA (Redémarrer avec n'importe quelle IA)
Ce dossier contient tout le cerveau opérationnel prêt à être lu dès l'ouverture :
- **`AGENTS.md`** — lu automatiquement par Antigravity, Codex, Windsurf
- **`CLAUDE.md`** — lu automatiquement par Claude Code
- **`.cursorrules`** — lu automatiquement par Cursor
- **`SYSTEM_PROMPT_UNIVERSEL.md`** — à copier-coller directement dans ChatGPT, Claude ou Gemini Web
- **`agents/`** — les 4 fiches de rôle détaillées (`01` Sentinelle WebSocket, `02` Ticket Prix Instantané `<15s`, `03` Vérificateur Visuel TradingView `<30s`, `04` Risk Manager `$10 / $2 = 1R`)
- **`skills/`** — sauvegarde intégrale des 6 skills (`tradingview-multi-scanner`, `trading-journal-pro`, `trading-sniper-v8`, `precision-absolue`, `quota-optimizer`, `gemini4-pareto-workflow`)

---

## 💻 Mode Basse-RAM (Quand le PC chauffe — `~18 Mo` de RAM)
Double-clique simplement sur **`start_sentinel_low_ram.bat`** (ou lance dans un terminal léger sans ouvrir Chrome/TradingView) :
```powershell
python -u scripts/scan_14_deriv.py --watch --max-cycles 24
```
- Consomme **~18 Mo de RAM** et **0 % de quota IA**.
- Analyse les **14 indices Deriv (< 1 $ marge min-lot estimée)** à chaque clôture `5m` (`600` bougies `5m` = `50h` de mémoire FVG/OB + `60` bougies `1h`).
- Filtre automatiquement les setups déjà étirés (`> 0.40 ATR`) et sonne dès qu'un setup **`A+`** ou **`B+`** frais apparaît. N'ouvre TradingView que 30 secondes pour vérifier le graphique du gagnant !

---

## 🔄 Redémarrer sur un Nouveau PC en 2 Minutes
1. Cloner ton dépôt privé GitHub :
   ```powershell
   git clone https://github.com/Propre008/antigravity-deriv-trading-system.git
   cd antigravity-deriv-trading-system
   ```
2. Lancer le script de restauration automatique (installe `websockets`, restaure les 6 skills dans `~/.gemini/config/skills/`, lance les tests et vérifie le radar en direct) :
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\restore_system.ps1
   ```
3. Ouvrir le dossier avec ton assistant IA préféré (il chargera automatiquement `AGENTS.md` / `CLAUDE.md` / `.cursorrules`).

---

## 📊 Commandes du Journal Prop-Firm (`$10.00` | `$2.00 = 1R` | `R:R >= 2.0`)
```powershell
# Vérifier le capital et les 5 cartouches de $2
python scripts/journal.py stats

# Enregistrer un trade réellement ouvert sur MT5
python scripts/journal.py open --symbol DERIV:VOLATILITY_50_INDEX --direction LONG --entry 79.0696 --sl 78.2968 --tp1 80.6151 --tp2 81.0015 --lot 0.01 --timeframe 5m --session TOKYO --mode INDICATEURS_PA --quantum-score 75 --adx 32.8 --mtf BULLISH --notes "A+ BOS_20"

# Clôturer le trade et mettre à jour dashboard.html
python scripts/journal.py close --id TRD-YYYYMMDD-001 --exit 80.6151 --grade A+ --rule-followed YES --notes "TP1 atteint"

# Regénérer dashboard.html
python scripts/journal.py build-dashboard
```
