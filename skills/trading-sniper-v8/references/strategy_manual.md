# 📘 MANUEL DE TRADING STRATÉGIQUE : SNIPER MTF & DECISION ENGINE V8

## 1. Philosophie Institutionnelle
Le système **Sniper MTF & Decision Engine V8** est conçu pour filtrer 95% du bruit des marchés en exigeant la confluence stricte de 4 dimensions indépendantes :
1. **Direction & Tendance HTF** : Alignement de la structure de marché et du nuage Ichimoku Kinko Hyo.
2. **Zone de Réaction Institutionnelle (SMC)** : Order Block (OB), Fair Value Gap (FVG), ou Point de Contrôle du Volume Profile (POC).
3. **Essoufflement du Contre-Mouvement** : Divergence haussière/baissière sur l'Awesome Oscillator (AO).
4. **Impulsion & Volatilité** : Force directionnelle validée par l'ADX ($ADX \ge 25$) et explosion de volume ($RVOL \ge 1.0$) à la sortie d'un Squeeze Momentum.

---

## 2. Le Système Ichimoku Kinko Hyo
- **Tenkan-sen (9 périodes)** : Moyenne des plus hauts / plus bas sur 9 barres (Dynamique rapide).
- **Kijun-sen (26 périodes)** : Niveau d'équilibre moyen terme et support/résistance dynamique.
- **Senkou Span A & B (Nuage Kumo)** : Projection de la tendance future (52 périodes pour Span B).
  - *Règle d'Achat* : Prix > Kumo Top + Tenkan $\ge$ Kijun.
  - *Règle de Vente* : Prix < Kumo Bottom + Tenkan $\le$ Kijun.

---

## 3. Détection des Divergences Awesome Oscillator (AO)
L'Awesome Oscillator mesure le momentum immédiat par la différence : $AO = SMA(Prix\_Médian, 5) - SMA(Prix\_Médian, 34)$.

- **Divergence Haussière Classique** :
  - Le prix forme un creux plus bas ($Low_2 < Low_1$).
  - L'AO forme un creux plus haut dans le territoire négatif ($AO_2 > AO_1$).
  - 👉 Indique l'épuisement des vendeurs et un retournement imminent.
- **Divergence Baissière Classique** :
  - Le prix forme un sommet plus haut ($High_2 > High_1$).
  - L'AO forme un sommet plus bas dans le territoire positif ($AO_2 < AO_1$).
  - 👉 Indique l'épuisement des acheteurs et un retournement imminent.

---

## 4. Smart Money Concepts (SMC) & Pattern Quasimodo (QM)
- **Fair Value Gap (FVG)** : Déséquilibre de liquidité entre 3 bougies consécutives ($High_{bougie 1} < Low_{bougie 3}$ pour un FVG haussier).
- **Order Block (OB)** : Dernière bougie baissière avant une impulsion haussière majeure ayant cassé la structure (MSS/BOS).
- **Pattern Quasimodo (QM)** :
  - Séquence haussière $\rightarrow$ nouveau plus haut (HH) $\rightarrow$ cassure violente sous le creux précédent (LL) créant le QM Level à l'ancien sommet gauche (LH) pour une entrée short parfaite.

---

## 5. Gestion du Risque & Money Management
- **Ratio Risque / Rendement minimal** : $1:2$ à $1:3$.
- **Stop-Loss** : Positionné au-delà de la zone technique avec marge ATR ($1.2 \times ATR$ à $1.5 \times ATR$).
- **Sécurisation (Break-Even)** : Dès que le prix atteint $+1.0R$ ou $+1.5R$ (Take-Profit 1), le Stop-Loss est instantanément déplacé au prix d'entrée pour annuler tout risque.
- **Fractional Kelly (Half-Kelly)** : $f^* = 0.5 \times \frac{p \cdot b - q}{b}$ pour calibrer la taille de position sans jamais risquer la ruine.
