---
name: gemini4-pareto-workflow
description: Routine de travail Pareto (80/20) par défaut pour l'orchestration multi-modèles (Gemini 4 Carbon/Hydrogen), l'optimisation du cache implicite (> 4096 tokens), la calibration du thinking_level (HIGH, XHIGH, LOW) et les garde-fous d'exécution agentique. À appliquer par défaut sur toute tâche de développement, débogage, recherche ou architecture.
---

# Gemini 4 Pareto Workflow (Default Operating Protocol)

## 1. Optimisation du Contexte & Cache Implicite
- Placer systématiquement le socle statique (règles système, architecture, schémas, conventions) en tête de prompt (> 4 096 tokens) pour activer le cache implicite.
- Placer systématiquement les données dynamiques (diff, logs d'erreur, tâche courante) à la fin du prompt.

## 2. Orchestration Multi-Modèles (80/20)
- **Architecture & Planification (Carbon / Argon / Pro) :** Cadrer le problème et produire un plan atomique (fichiers, signatures, critères de validation) avant de coder.
- **Exécution & Vérification (Hydrogen / Flash) :** Implémenter les tâches atomiques et exécuter les tests en parallèle.

## 3. Calibration du Raisonnement (`thinking_level`)
- `HIGH` (Défaut) : Implémentation de code, boucles agentiques, débogage, analyse multimodale.
- `XHIGH` : Preuves mathématiques, algorithmes complexes, blocages critiques multi-fichiers.
- `LOW` : Extraction JSON stricte, tri de logs, résumés et routage simple.

## 4. Garde-Fous & Honnêteté d'Exécution
- Zéro raccourci (*no task shortcutting*) : ne jamais supprimer un test ou masquer une erreur pour valider une tâche.
- En cas de blocage ou de donnée manquante, stopper l'exécution et exposer la cause racine exacte.
- Toujours valider les modifications par une vérification indépendante (tests unitaires ou relecture de diff sur instance fraîche).
