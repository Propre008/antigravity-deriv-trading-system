# TradingView Daily Indicator Preset (`vaneduracell15`)

> Respects TradingView Basic's 2-indicator chart limit. Remove default `Vol` / `Vol · Ticks` before applying.

## 1. Ichimoku Cloud (Built-in Technicals)
- **Inputs:** `9, 26, 52, 26` (standard)
- **Style:**
  - `Conversion Line` (Tenkan): **ON**
  - `Base Line` (Kijun): **ON**
  - `Lagging Span` (Chikou): **OFF (unchecked)**
  - `Lead 1` (Senkou Span A): **ON**
  - `Lead 2` (Senkou Span B): **ON**
  - `Plots Background` (Kumo Cloud): **ON**

## 2. Antigravity SMC - Universal Pro V2.1 (Personal Script — `vaneduracell15`)
- **Verified Legend Signature:**
  `Antigravity SMC - Universal Pro V2.1 20 3 5 2 23 0.5 15 1.2 2 High/Low + Marge ATR 0.5 1 60 9 25 68`

| # | Input Label | Default | Target Value |
|---:|---|---|---|
| 1 | Sensibilité Structure Majeure | `20` | `20` |
| 2 | Sensibilité Micro-Structure (CHoCH) | `3` | `3` |
| 3 | Ratio Risk/Reward Total (TP2) | `5` | `5` |
| 4 | Ratio TP Partiel (TP1 & Break-Even) | `2` | `2` |
| 5 | Seuil ADX Minimum | `25` | **`23`** |
| 6 | Taille min FVG (ATR) | `0.5` | `0.5` |
| 7 | Délai de chauffe anti-faux départ (Minutes) | `15` | `15` |
| 8 | Multiplicateur Volume Confirmation | `1.2` | `1.2` |
| 9 | Multiplicateur Volume Institutionnel | `2` | `2` |
| 10 | Définition de la Zone OB | `Wicks (High / Low)` | **`High/Low + Marge ATR`** |
| 11 | Marge additionnelle OB (x ATR) | `0.2` | **`0.5`** |
| 12 | Buffer SL au-dessus OB (ATR) | `1.5` | **`1`** |
| 13 | Unité de Temps RSI HTF | `15 minutes` | **`1 hour` (`60`)** |
| 14 | Période RSI HTF | `14` | **`9`** |
| 15 | Résolution Niveaux (Bins) | `25` | `25` |
| 16 | Value Area (%) | `68` | `68` |

### Key Toggle Flags (Keep Default)
- `Exiger Confirmation CHoCH`: `true`
- `Activer Filtre ADX (Force de Tendance)`: `true`
- `Activer Expansion ATR (Volatilité)`: `true`
- `Exiger Divergence RSI (Anti-Fakeout)`: `true`
- `Afficher Prises de Liquidité (X)`: `true`
- `Afficher les Fair Value Gaps (FVG)`: `true`
- `Activer Filtre Horaire sur Entrées (24h/24 si désactivé)`: `false` (24/7 enabled for Deriv Synthetics / Crypto)
- `Activer Filtre RSI MTF`: `true`
- `Afficher Niveaux POC / VA`: `true`
- `Exiger Confluence VP pour Entrée`: `false`
