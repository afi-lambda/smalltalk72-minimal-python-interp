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

`load_kernel()` tente de parser `ALLDEFS.ASCII.txt` via regex. En pratique, **rien d'utile ne se charge** — voir section dédiée ci-dessous.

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

## Couverture ALLDEFS — ce qui peut et ne peut pas être chargé

`load_kernel()` applique deux filtres stricts :

1. **Saute toute définition dont le corps contient `CODE`** — élimine toutes les primitives.
2. **Regex `(\([^)]*\))`** — ne capture qu'un corps entre parenthèses sans parens imbriquées. Or presque toutes les définitions ALLDEFS significatives contiennent des sous-expressions parenthésées.

### Ce qui se charge techniquement (mais reste inutile)

| Définition | Charge ? | Raison de l'inutilité |
|---|---|---|
| `to - x (:x*~~1)` | peut-être | déjà écrasé par KERNEL_DEFS |
| `to mx (^mouse 8)` | oui | `mouse` non implémenté |
| `to my (^mouse 9)` | oui | `mouse` non implémenté |
| `to dsoff (mem 272<-0)` | oui | `mem` non implémenté |
| `to dson (mem 0420 <- 072)` | oui | `mem` non implémenté |
| `to cr (disp<-13)` | oui | déjà dans le kernel |

### Ce qui ne peut pas être chargé — par catégorie

**Parens imbriquées (regex échoue) :** `base8`, `if`, `for`, `do`, `null`, `vecmod`, `addto`, `obset`, `show`, `pshow`, `tabin`, `fprint`, `error`, `ncheck`, `classprint`, et tout ce qui est complexe.

**`CODE` dans le corps (filtre explicite) :**
`read` (2), `repeat` (1), `done` (25), `again` (6), `PUT` (12), `GET` (28), `leech` (27),
`apply`/`evapply` (10), `stream` (22), `substr`/`index` (40), `tablscan` (14), `junta` (31),
`expand` (38), `null` (37), `eq` (15), float (42), display (51–55), `turtle` (21),
`file` (50), `kbd`/`kbck`/`TTY` (20), `mem` (26), `mouse` (35).

**Blocs `PUT ... @DO @(...)` (invisibles au regex) :** tout le système de redéfinition de comportement des classes — `PUT number @DO`, `PUT vector @DO`, `PUT string @DO`, `PUT falseclass @DO`, `PUT atom @DO`. Les méthodes Python codées en dur les remplacent.

**Dans la liste d'exclusion explicite :** `ev`, `disp`, `stream`, `read`, `substr`, `vecmod`, `fill`, `dispframe`, les noms de classes.

### Conclusion

ALLDEFS.ASCII.txt est un **document de référence** pour cette version, pas une bibliothèque chargeable. Tout ce qui fonctionne vient de KERNEL_DEFS (chaîne Python) ou des primitives Python :

- Arithmétique/comparaisons sur nombres et flottants
- `if/then/else`, `for`, `repeat/done/again`
- `abs`, `-`, `min`, `max`, `between`, `null`, `not`, `and`, `or`, `nprint`
- `disp<-` (sortie caractère), `cr`, `sp`
- Méthodes string/vector : `print`, `length`, `+`, `=`, `at`, `eval`
- Fonctions utilisateur construites à partir des éléments ci-dessus

Le dépôt de continuation (`~/smalltalk72-python-arec-interpreter/`) corrige le regex (gère les parens imbriquées), implémente les CODEs manquants, et charge effectivement ~44 définitions ALLDEFS.

## Non couvert (19% restant à fin de session)

- `repl()` et `load_kernel()` — chemins interactifs / fichier
- `:# reffetch` et préfixe `#`
- `again` dans `for`
