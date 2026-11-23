---
name: trading-sniper-v8
description: Analyzes financial markets (Crypto, Synthetic Indices, Forex/Gold) using the Decision Engine V8 & Sniper MTF system. Combines SMC (FVG, Order Blocks, Liquidity Sweeps), Ichimoku Kinko Hyo, Awesome Oscillator divergences, ADX momentum, RVOL and Squeeze filters. Runs scans, vector backtests, and Deriv/Binance analysis via CLI.
---

# 🎯 Trading Sniper V8 & Multi-Asset Confluence Skill

## Overview
Cette compétence permet à l'agent IA d'analyser les flux de prix sur les **Cryptos (Binance)**, les **Indices Synthétiques (Deriv : V75, Step Index)** et le **Forex / Or (XAU/USD)**.
Elle combine la théorie institutionnelle **Smart Money Concepts (SMC)** et la précision algorithmique du **Decision Engine V8 (Ichimoku + Divergences AO + ADX + RVOL + Squeeze)**.

---

## When to Trigger this Skill
Activez cette compétence lorsque l'utilisateur :
- Demande d'analyser un actif, un graphique ou un fichier de données avec la stratégie V8 ou Sniper MTF.
- Souhaite scanner plusieurs symboles pour trouver les meilleures opportunités du moment.
- Veut lancer un backtest barre par barre sur un historique de prix avec Stop-Loss / Take-Profit structurels et Break-Even.
- Interroge les flux de cotation d'indices synthétiques Deriv ou de cryptos.

---

## 🛠️ CLI Script Tools (`scripts/v8_cli.py`)

Tous les calculs doivent être effectués via le script CLI dédié. Les résultats sont exportés en JSON vers `--output`.

### 1. Analyser un actif unique
```bash
python scripts/v8_cli.py analyze --symbol BTCUSDT --data path/to/BTCUSDT_1m_history.csv --output result_btc.json
```

### 2. Scanner un panier d'actifs
```bash
python scripts/v8_cli.py scan --files "data/BTC.csv,data/ETH.csv,data/SOL.csv" --threshold 60 --output scan_results.json
```

### 3. Exécuter un Backtest barre par barre
```bash
python scripts/v8_cli.py backtest --data path/to/history.csv --sl-mult 1.5 --tp-mult 3.0 --threshold 65 --output backtest_report.json
```

### 4. Interroger le flux Deriv (Synthétiques & Forex)
```bash
python scripts/v8_cli.py deriv --symbol R_75 --count 100 --output deriv_r75.json
```

---

## 📐 Protocole d'Analyse Confluence

1. **Vérification du Nuage Ichimoku & Tendance** :
   - *BUY* : Prix > Kumo (Span A & B) ET Tenkan $\ge$ Kijun.
   - *SELL* : Prix < Kumo (Span A & B) ET Tenkan $\le$ Kijun.
2. **Détection d'Essoufflement (Awesome Oscillator)** :
   - Identifier les divergences haussières (Lower Low sur le prix / Higher Low sur l'AO sous zéro) ou baissières.
3. **Validation de l'Impulsion (ADX & RVOL)** :
   - Exiger $ADX \ge 25$ pour confirmer la force du mouvement.
   - Exiger $RVOL \ge 1.0$ (volume supérieur à la moyenne glissante).
4. **Zone Institutionnelle SMC** :
   - Valider la présence d'un Fair Value Gap (FVG), d'un Order Block (OB) ou d'un Point de Contrôle (POC).
5. **Gestion du Risque & Sécurisation** :
   - Stop-Loss positionné à $1.2 \times ATR$ à $1.5 \times ATR$.
   - Déplacement automatique du Stop à Break-Even dès $+1.5R$.

---

## ⚠️ Common Pitfalls & Rules
- **Ne jamais trader à contre-tendance violente** : Si le Nuage Ichimoku et l'ADX indiquent une forte tendance baissière ($ADX > 30$), tout signal d'achat SMC isolé est soumis à un veto strict.
- **Toujours spécifier `--output`** : Les réponses volumineuses doivent impérativement être écrites dans un fichier JSON pour préserver la fenêtre de contexte de l'agent.
