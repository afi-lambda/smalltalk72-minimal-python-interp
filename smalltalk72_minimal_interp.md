# Smalltalk-72 Minimal Python Interpreter

**Session** : "Minimal Smalltalk interpreter in Python" — Claude.ai, 16–19 mars 2026, 27 messages  
**Fichiers** : `st72.py` (1094 lignes), `test_st72.py` (452 tests), `ALLDEFS.ASCII.txt` (référence)

---

## Origine

Point de départ : "Write a Smalltalk interpreter in Python that can load a subset of ALLDEFS.ASCII.
I want only a minimal kernel library that is self sufficient and able to run REPL.
Do the simplest thing that could possibly work."

La session a construit l'interpréteur en continu depuis zéro jusqu'à un état fonctionnel complet avec activation records, kernel intégré, et REPL.

## Architecture

### Évaluation

Chaîne de précédence : `eval_primary` → `eval_mul` → `eval_add` → `eval_expr` → `eval_messages` → `eval_stmt` → `eval_arec`

### Activation records (arecs)

Chaque appel de méthode crée un arec :

| Champ | Rôle |
|---|---|
| `mess` | flux de tokens (code vector) |
| `pc` | index courant dans `mess` |
| `self_obj` | receveur du message |
| `retn` | arec du caller (lien de retour) |

Le champ `retn` est la clé : les opérateurs `:` et `?` remontent à `retn` pour consommer les tokens du *caller*, pas du corps de la méthode courante.

### Opérateurs arec

| Opérateur | Sémantique |
|---|---|
| `:name` | evalfetch — évalue l'expression suivante dans le flux caller, lie au nom |
| `?tok` | keyword match — avance si le token suivant correspond, retourne bool |
| `^expr` | return — lève `ReturnSignal`, attrapé par `_call_method` |
| `@name` | quotefetch — prend le token suivant sans évaluation |

### Kernel intégré

Défini directement dans `_install_primitives` (pas besoin de charger ALLDEFS) :
`if`/`then`/`else`, `for`/`to`/`by`/`do`, `repeat`/`done`, `-`, `abs`, `min`, `max`,
`between`, `null`, `not`, `nprint`, `disp`.

### Chargement ALLDEFS

`load_kernel()` parse `ALLDEFS.ASCII.txt` via regex et installe les définitions `to` pures (sans CODE primitif) comme code vectors natifs.

## État des fichiers copiés

| Fichier | Contenu |
|---|---|
| `st72.py` | Interpréteur — 1094 lignes, zéro dépendances |
| `test_st72.py` | Suite de tests — 452 tests |
| `ALLDEFS.ASCII.txt` | Source complète Smalltalk-72 ALLDEFS (1962 lignes) |

**Note** : ces fichiers sont un snapshot intermédiaire postérieur à la session fondatrice.  
État session (fin mars 2026) : 176 tests, 81% couverture de lignes.  
Continuation dans `~/smalltalk72-python-arec-interpreter/` (1751 lignes, 395 tests, display layer).

## Bugs résolus en session (les plus significatifs)

1. **`?` dispatch incorrect** — `greet formal` retournait toujours la branche par défaut. Fix : `arec.fetch()` avançait le PC avant le test.
2. **`false` return** — `=>` false branch passait par `nil_obj` au lieu de `false_obj`.
3. **`SELF` incorrect pour fonctions globales** — `_call_method` utilisait `nil_obj` comme receveur. Fix : passe l'atome de la fonction comme `self_obj`.
4. **`_is_fn` tagging** — `lookup_atom` appelait tous les vecteurs globaux, y compris les vecteurs de données.
5. **Précédence opérateurs** — `*`/`/`/`mod` avant `+`/`-` avant comparaisons.

## Non couvert (19% restant à fin de session)

- `repl()` et `load_kernel()` — chemins interactifs / fichier
- `:# reffetch` et préfixe `#`
- `again` dans `for`
