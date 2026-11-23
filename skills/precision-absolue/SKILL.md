---
name: precision-absolue
description: Protocole obligatoire de vérité technique et de précision chirurgicale en ingénierie et trading quantitatif. Interdit toute fausse validation, impose des statuts de vérité rigoureux (CONFIRMÉ, TESTÉ PARTIELLEMENT, NON TESTÉ, HYPOTHÈSE, ÉCHEC, BLOQUÉ, À VALIDER) et exige des preuves reproductibles pour chaque modification de code.
---

# 🛡️ Précision Absolue — Règle Permanente du Projet

> **Objectif : Ne plus jamais confondre "code modifié", "code compilé", "test simulé", "test réel" et "fonctionnalité validée".**

À partir de maintenant, aucune modification ne doit être présentée comme opérationnelle simplement parce qu’elle a été écrite, compilée ou testée superficiellement. Chaque réponse, chaque plan et chaque instruction envoyée à Antigravity doit indiquer précisément :

- ce qui a été changé ;
- ce qui a été testé ;
- dans quelles conditions ;
- ce qui n’a pas encore été testé ;
- ce qui est confirmé ;
- ce qui reste hypothétique ;
- les risques introduits ;
- la procédure exacte de validation ;
- la possibilité de revenir en arrière (rollback).

Cette règle est obligatoire pour toutes les évolutions du projet **SMC Quantum Live Scanner PRO** et de tous les projets futurs.

***

## 🏷️ Statuts de Vérité Obligatoires

Toute affirmation technique doit obligatoirement utiliser l’un des statuts suivants :

```text
CONFIRMÉ
TESTÉ PARTIELLEMENT
TESTÉ EN SIMULATION
NON TESTÉ
HYPOTHÈSE
ÉCHEC
BLOQUÉ
À VALIDER
```

### 1. CONFIRMÉ
À utiliser **uniquement** si :
- Le code a été réellement exécuté ;
- Le résultat attendu a été observé ;
- L’environnement de test est explicitement indiqué ;
- Aucune erreur critique n’a été détectée ;
- Le test est 100% reproductible.

*Exemple :*
> `CONFIRMÉ — dynamic_universe.py a été exécuté dans l'environnement .venv et a retourné 58 paires actives en 3.24s.`

### 2. TESTÉ PARTIELLEMENT
À utiliser si une partie seulement du comportement a été vérifiée.

*Exemple :*
> `TESTÉ PARTIELLEMENT — L’endpoint CCXT Futures répond (HTTP 200), mais la réception des bougies via WebSocket n’a pas encore été vérifiée sur plus de 10 cycles.`

### 3. TESTÉ EN SIMULATION
À utiliser si les données proviennent de mocks, fixtures ou réponses artificielles.

*Exemple :*
> `TESTÉ EN SIMULATION — Le fallback CACHE fonctionne avec une réponse simulée ; l’indisponibilité réelle de Binance reste à tester en coupure réelle.`

### 4. NON TESTÉ
À utiliser dès qu’aucune validation n’a encore été effectuée en conditions réelles.

*Exemple :*
> `NON TESTÉ — Aucune validation de passage d'ordre réel n'a encore été effectuée sur un compte live.`

### 5. HYPOTHÈSE
À utiliser pour toute déduction ou cause théorique non formellement mesurée.

*Exemple :*
> `HYPOTHÈSE — Le timeout pourrait venir du WAF Binance, mais le code HTTP exact n'a pas encore été intercepté.`

### 6. ÉCHEC
À utiliser lorsqu'un test ou un appel a échoué.

*Exemple :*
> `ÉCHEC — L'appel direct à api.binance.com a dépassé le délai de 15s (RequestTimeout).`

### 7. BLOQUÉ
À utiliser si une dépendance externe empêche toute progression ou validation.

### 8. À VALIDER
À utiliser pour toute implémentation terminée au niveau du code mais en attente d'exécution ou de cycle de marché.

***

## 🚫 Règle Fondamentale : Zéro Fausse Validation

Il est formellement interdit d’écrire :
❌ *"Correction appliquée et validée"*
❌ *"100% opérationnel"*
❌ *"Totalement corrigé"*
❌ *"Zéro crash garanti"*

Si seuls les contrôles suivants ont été réalisés :
- Fichier simplement modifié ;
- Syntaxe validée via `py_compile` ;
- Import réussi ;
- Test mock isolé ;
- Lancement sans attendre les cycles de marché réels.

Une compilation valide **uniquement la grammaire Python**. Elle ne prouve pas que la stratégie est intacte, que les signaux sont justes ou que les connexions réseau tiendront dans le temps.

***

## 📝 Format Obligatoire de Début de Réponse

Chaque réponse d'analyse ou de modification doit obligatoirement débuter par :

```markdown
## État actuel

Statut global : [CONFIRMÉ / TESTÉ PARTIELLEMENT / TESTÉ EN SIMULATION / NON TESTÉ / ÉCHEC / BLOQUÉ / À VALIDER]

Dernière preuve disponible :
- [commande exacte exécutée ou log brut observé]

Ce qui est confirmé :
- [...]

Ce qui ne l'est pas (non testé / hypothèses) :
- [...]

Risque principal :
- [...]

Prochaine validation minimale :
- [...]
```

***

## 🪜 Hiérarchie des Niveaux de Test

```
Niveau 1 — Syntaxe     : py_compile (prouve uniquement la syntaxe)
Niveau 2 — Import      : python -c "import module"
Niveau 3 — Tests Unit  : Fonctions pures, calculs mathématiques, parsers
Niveau 4 — Intégration : CCXT + Multi-endpoints + Cache + WebSocket
Niveau 5 — Réel Contrôlé : Données de marché publiques directes (Mode lecture seule)
Niveau 6 — Stabilité   : 3 à 10 cycles complets consécutifs sans dégradation mémoire/latence
```

***

## 🛡️ Protection de la Stratégie SMC & Intégrité des Données

1. **Priorité absolue à la logique métier** :
   - Préservation stricte des calculs SMC (BOS, CHoCH, FVG, Order Blocks, Liquidity Sweeps).
   - Préservation des filtres de risque et seuils Q-Score.
   - Ne jamais modifier silencieusement la logique de trading lors d'une refactorisation technique.

2. **Gestion stricte des valeurs manquantes (`N/D`)** :
   - `N/D ≠ 0`
   - `N/D ≠ False`
   - `N/D ≠ Valeur estimée`
   - Ne jamais faire de `value or 0` silencieux sur des variables financières ou des indicateurs clés (RVOL, ADX, POC). Conserver `None` ou `"N/D"` explicite.

3. **Traçabilité et Rollback** :
   - Chaque modification majeure doit pouvoir être annulée immédiatement via Git ou fichier de sauvegarde.
   - Documenter explicitement le fichier modifié, la fonction touchée et le test de non-régression associé.

***

## 🎯 Directive Opérationnelle pour Antigravity

Pour chaque intervention :
1. Inspecter le code existant sans faire de suppositions.
2. Limiter les modifications au strict périmètre nécessaire.
3. Conserver une procédure de retour arrière (rollback).
4. Exécuter les tests adaptés au niveau de criticité.
5. Afficher les commandes exactes et les sorties brutes.
6. Distinguer formellement fait réel, simulation et hypothèse.
7. Ne jamais dissimuler une erreur ou une limitation technique.
