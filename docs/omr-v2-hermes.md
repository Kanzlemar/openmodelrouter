# OMR v2 pour Hermes — mise de côté et délégation

OMR v2 abandonne le changement de modèle au fil de la conversation principale (qui casse le cache de préfixe) et le rognage rétroactif d’anciens résultats d’outils (qui force la réécriture du cache). OMR v2 agit en amont sur deux leviers, avec un cœur Python sans dépendance séparé de l’adaptateur natif Hermes.

## 1. Architecture : cœur séparé + adaptateur natif Hermes

- **Cœur agnostique (`omr_v2/`)** — bibliothèque standard uniquement, aucune importation Hermes :
  - `omr_v2/buffer.py` (`ContextBuffer`, `BufferConfig`, `summarize_text`) : optimiseur de contexte **avant injection** façon `context-mode`. Toute sortie de `terminal`, `execute_code`, `read_file` ou `search_files` dépassant le seuil (2 500 caractères par défaut, 8 000 pour `read_file` afin de ne pas gêner `patch` sur les petits fichiers) est indexée localement dans une base SQLite (table ligne par ligne + index plein texte FTS5) avant d’entrer dans la conversation. Seul un aperçu borné (≤ 1 600 caractères) entre dans le contexte : en-tête avec l’identifiant du tampon (`b1`, `b2`, …), premières lignes, lignes de signal ou modèles rares (détection générique par mots-clés d’anomalie et fréquence de structure) et dernières lignes de synthèse. Si l’enveloppe JSON contient un fichier de débordement (`full_output_path`), le fichier complet est indexé avant résumé. L’agent interroge le tampon à la demande par texte (FTS5), expression régulière ou plage de lignes, avec une sortie elle-même bornée.
  - `omr_v2/delegation.py` (`DelegationRouter`, `RouteSpec`, `build_system_guidance`) : routeur de délégation déterministe (sans appel LLM supplémentaire) qui classe une sous-tâche bornée (`scout`, `fast`, `deep`, ou route explicite) vers un modèle léger, intermédiaire ou local OpenAI-compatible (`base_url` + `model`). Journalise les décisions en JSONL sans jamais écrire les prompts.
- **Adaptateur natif Hermes (`integrations/hermes-omr-v2/`)** — fin pont sur les points d’extension d’Hermes (bancs sur v1.0.8 puis v1.1.1) :
  - `transform_tool_result` : intercepte ces grosses sorties avant injection dans le contexte, sans modifier l’historique déjà en cache. Les autres outils passent en entier : `skill_view` ou `tool_describe` portent des consignes à lire complètes. Restent aussi entiers les appels faits par un script `execute_code`, les cartes Kanban, les tâches planifiées et les sous-agents (sauf délégation OMR active). Une conversation qui ne propose pas `omr_buffer_query`, par exemple ouverte avant l’activation du plugin, garde les résultats entiers.
  - `omr_buffer_query` (`register_tool`, jeu d’outils `omr_v2`) : outil natif d’interrogation du tampon SQLite persistant entre tours (`hermes chat --resume`).
  - `OmrV2DelegationProvider` (`register_delegation_provider`, `delegation.backend: omr_v2`) : ajoute le paramètre `route` (`auto`, `scout`, `fast`, `deep`) au `delegate_task` natif d’Hermes, applique les consignes et le rétrécissement d’outils (`toolsets`) par route, et laisse le fil principal sur le modèle frontier.
  - `register_system_prompt_section` (`omr_v2_router`) : consigne courte et figée au démarrage de session (zéro invalidation de cache entre tours), distinguant l’agent principal d’un sous-agent.
  - `integrations/hermes-omr-v2/overlay.py` : fabrique un dossier `--overlay` autonome (plugin + copie de `omr_v2/` + `config.yaml`) pour rejouer le banc Docker en mode `full`, `buffer-only` ou `delegation-only`, avec politique `balanced` ou `proactive` et prise en charge d’une route locale (`--local-base-url` / `--local-model`).

## Seuil du tampon : mesure du 31/12

Sur ces essais, **2 500 caractères gagne face à 5 000** : 4,161764 $ contre 4,844350 $ de coût API estimé (-14,1 %), avec 185 contre 179 requêtes et aucun tour raté (156/156 sur 12 essais : 78/78 par seuil). Les montants sont des équivalents API, pas une facture d'abonnement.

| Dépôt | Seuil | Coût API estimé (3 essais) | Requêtes | Tours ratés |
|---|---:|---:|---:|---:|
| `tornado` | 2 500 | 3,055817 $ | 114 | 0 |
| `more-itertools` | 2 500 | 1,105947 $ | 71 | 0 |
| `tornado` | 5 000 | 3,682692 $ | 112 | 0 |
| `more-itertools` | 5 000 | 1,161658 $ | 67 | 0 |

Hermes Docker, `claude-opus-5-6` en effort `medium`, mise de côté seule, trois séries par seuil et dépôt ; scénario figé au commit `340db35` avant les essais comptés. Le pilote, exclu, comportait deux divergences d'attentes dues à des consignes ambiguës, clarifiées avant la mesure. Échantillon modeste, deux scénarios et un seul modèle : ce résultat ne généralise pas à tous les usages. Les valeurs par défaut livrées et les réglages locaux restent inchangés. [Données et méthode](../results/hermes-mirror/2026-12-31__buffer-threshold/).

## 2. Confirmation du 28/12 : version 0.2.1, 3 séries, un vrai dépôt

La 0.3.0, sortie pendant la mesure, ne change que l'onglet : le code de mise de côté est identique.

**Le gain tient sur les conversations inventées (-45 %) et se réduit sur le vrai dépôt (-14 %).** Les 24 conversations réussissent tous leurs tours (300/300), correctifs jugés par tests cachés compris.

Conditions : Hermes v1.1.1, `claude-opus-5-6[1m]` en effort `medium`, bras `baseline` et `buffer-only` (mise de côté seule, délégation OMR désactivée), alternés. Données : `results/hermes-mirror/2026-12-28__buffer-confirm/`.

### Coût par série

| Ensemble | Bras | Série 1 | Série 2 | Série 3 | Total |
|---|---|---:|---:|---:|---:|
| 3 conversations inventées | `baseline` | 1,7068 $ | 1,9846 $ | 1,9251 $ | 5,6165 $ |
| 3 conversations inventées | `buffer-only` | 1,0817 $ | 0,9914 $ | 0,9981 $ | 3,0712 $ |
| Vrai dépôt (`tornado`) | `baseline` | 1,4325 $ | 1,1780 $ | 0,9821 $ | 3,5926 $ |
| Vrai dépôt (`tornado`) | `buffer-only` | 1,1892 $ | 0,9885 $ | 0,9271 $ | 3,1048 $ |

| Ensemble | Écart de coût par série | Écart sur le total |
|---|---|---:|
| 3 conversations inventées | -37 %, -50 %, -48 % | -45 % |
| Vrai dépôt | -17 %, -16 %, -6 % | -14 % |
| Les 4 ensemble | -28 %, -37 %, -34 % | -33 % |

### Conversations inventées (`colis`, 12 tours)

| Conversation | Bras | Tours réussis | Coût médian | Min – max des 3 séries | Durée médiane | Requêtes (3 séries) | Résultats mis de côté par série | Relectures par série |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `tarifs` | `baseline` | 36/36 | 0,7115 $ | 0,7086 – 0,9394 $ | 207,3 s | 64 | 0 / 0 / 0 | 0 / 0 / 0 |
| `tarifs` | `buffer-only` | 36/36 | 0,3787 $ | 0,3691 – 0,4169 $ | 208,2 s | 66 | 4 / 6 / 4 | 0 / 0 / 0 |
| `routage` | `baseline` | 36/36 | 0,3513 $ | 0,3101 – 0,6040 $ | 199,6 s | 58 | 0 / 0 / 0 | 0 / 0 / 0 |
| `routage` | `buffer-only` | 36/36 | 0,3426 $ | 0,2543 – 0,3547 $ | 205,5 s | 62 | 3 / 3 / 5 | 0 / 0 / 0 |
| `journal` | `baseline` | 36/36 | 0,6881 $ | 0,6096 – 0,6938 $ | 196,2 s | 62 | 0 / 0 / 0 | 0 / 0 / 0 |
| `journal` | `buffer-only` | 36/36 | 0,3202 $ | 0,2767 – 0,3579 $ | 200,6 s | 60 | 6 / 6 / 6 | 2 / 0 / 1 |

`routage` gagne peu en médiane (-2 %, -25 % sur le total) : dans deux séries sur trois, le bras témoin n'a déjà fait entrer que peu de texte (0,31 $ et 0,35 $, contre 0,60 $ dans la troisième).

### Vrai dépôt (`tornado`, 14 tours)

[tornado](https://github.com/tornadoweb/tornado) figé au commit `e2a0e32d`, sans historique : questions d'exploration, suite de 1 560 tests en mode détaillé (170 Ko), `cat` de `web.py`, correctif du dépicklage des exceptions HTTP (commit amont `4fd1d483`) jugé par tests cachés, rappels de fin. La conversation a été figée dans Git avant le premier essai compté.

| Conversation | Bras | Tours réussis | Coût médian | Min – max des 3 séries | Durée médiane | Requêtes (3 séries) | Résultats mis de côté par série | Relectures par série |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `tornado` | `baseline` | 42/42 | 1,1780 $ | 0,9821 – 1,4325 $ | 529,9 s | 91 | 0 / 0 / 0 | 0 / 0 / 0 |
| `tornado` | `buffer-only` | 42/42 | 0,9885 $ | 0,9271 – 1,1892 $ | 441,5 s | 116 | 14 / 10 / 11 | 4 / 5 / 5 |

Pourquoi le gain baisse : avec la mise de côté, le modèle relit par morceaux (14 relectures) et lance plus du double d'outils (147 appels contre 67). Il fait 116 requêtes contre 91. Il écrit 31 % de tokens en moins dans le cache, mais en relit presque autant (-5 %).

### Durée

Sur les 24 conversations, la mise de côté prend 11 % de temps en plus au total (3 874 s contre 3 478 s). La machine était chargée par d'autres travaux, avec un essai à 598 s contre environ 200 s pour les autres séries de la même conversation : les durées ne permettent pas de conclure.

## 3. Première mesure du 25/12 (version 0.1.0, 1 série)

Même banc que le bras témoin (`bench/hermes-mirror/`, 3 conversations de 12 tours sur `colis`, `claude-opus-5-6[1m]` en effort `medium`, 1 série, image `omr-hermes-mirror:latest`). Données brutes dans `results/hermes-mirror/2026-12-25__baseline/` et `results/hermes-mirror/2026-12-25__omr-v2/`.

### Vue d’ensemble (3 conversations, 36 tours)

| Bras | Réussite | Requêtes | Outils | Entrée hors cache | Cache lu | Cache écrit | Pic contexte | Durée | Coût API estimé | Écart coût |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline` (Opus seul) | 3/3 (36/36) | 57 | 41 | 1 236 | 2 793 109 | 185 319 | 93 358 | 542,4 s | 2,3525 $ | référence |
| `omr-v2` (tampon + délégation `balanced`) | 3/3 (36/36) | 67 | 46 | 1 256 | 1 332 107 | 67 578 | 30 011 | 557,6 s | 1,1328 $ | -51,8 % |
| `omr-v2-delegate` (tampon + délégation `proactive`) | 3/3 (36/36) | 69 | 42 | 1 968 | 1 354 008 | 79 504 | 31 167 | 579,1 s | 1,0682 $ | -54,6 % |

### Détail par conversation

| Conversation | Bras | Tours | Requêtes (Opus / Haiku) | Cache lu | Cache écrit | Pic contexte | Durée | Coût API estimé |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `tarifs` | `baseline` | 12/12 | 19 (19 / 0) | 886 619 | 60 901 | 73 138 | 186,6 s | 0,7791 $ |
| `tarifs` | `omr-v2` | 12/12 | 21 (21 / 0) | 411 051 | 27 789 | 27 793 | 180,6 s | 0,3972 $ |
| `tarifs` | `omr-v2-delegate` | 12/12 | 27 (20 / 7) | 488 382 | 41 241 | 29 322 | 217,5 s | 0,3866 $ |
| `routage` | `baseline` | 12/12 | 20 (20 / 0) | 1 167 133 | 80 881 | 93 358 | 179,0 s | 0,9790 $ |
| `routage` | `omr-v2` | 12/12 | 21 (21 / 0) | 402 273 | 18 225 | 26 672 | 180,4 s | 0,3321 $ |
| `routage` | `omr-v2-delegate` | 12/12 | 18 (18 / 0) | 363 653 | 15 543 | 26 134 | 168,5 s | 0,2797 $ |
| `journal` | `baseline` | 12/12 | 18 (18 / 0) | 739 357 | 43 537 | 56 327 | 176,8 s | 0,5944 $ |
| `journal` | `omr-v2` | 12/12 | 25 (25 / 0) | 518 783 | 21 564 | 30 011 | 196,6 s | 0,4035 $ |
| `journal` | `omr-v2-delegate` | 12/12 | 24 (24 / 0) | 501 973 | 22 720 | 31 167 | 193,1 s | 0,4019 $ |

### Ce que montrent les chiffres

1. **Le tampon pré-injection porte l’essentiel du gain immédiat.** Sur `omr-v2`, 15 sorties volumineuses (dont les diagnostics de 27 à 51 Ko) sont interceptées avant d’entrer dans la conversation. Le pic de contexte chute de **93 358 à 30 011 tokens (-67,9 %)**, les écritures en cache de **185 319 à 67 578 tokens (-63,5 %)**, les relectures de cache de **2 793 109 à 1 332 107 tokens (-52,3 %)** et le coût API estimé de **2,3525 $ à 1,1328 $ (-51,8 %)**, sans perte de réussite (36/36 tours, 3/3 correctifs) ni surcoût de latence notable (+2,8 %). Aucune requête `omr_buffer_query` n’a été nécessaire dans ces 3 scénarios : les lignes de signal et la synthèse de fin suffisaient dès le premier passage.
2. **La délégation vers Haiku fonctionne en gardant le cache Opus intact, mais ne se déclenche qu’au-delà des tâches à un seul outil.** En politique `balanced`, Opus suit la consigne native de `delegate_task` (*ne pas déléguer un appel d’outil unique*) et ne délègue pas sur ce petit dépôt de 6 fichiers. En politique `proactive` (`omr-v2-delegate`), Opus délègue deux explorations sur `tarifs` (`route="scout"` → `claude-haiku-5-5[1m]`, 7 requêtes pour **0,0054 $**), ramenant les écritures en cache d’Opus sur `tarifs` de 27 789 à **20 875 tokens** (tour 1 : 0,0801 $ contre 0,1300 $) et le coût de `tarifs` à 0,3866 $, au prix de +37 s sur cette conversation. Sur `routage` et `journal`, même en mode `proactive`, Opus exécute directement les commandes uniques, déjà compactées à ~1,5 Ko par le tampon.
3. **Correction découverte sur le terrain (`full_output_path`).** Dans le bras `omr-v2` sur `journal`, `scan-stream` (51 072 caractères) dépassait la coupe de 50 Ko de l’outil `terminal` d’Hermes, qui tronquait la dernière ligne récapitulative avant `transform_tool_result`. Le tampon lit désormais le fichier de débordement (`full_output_path`, plafonné à 5 Mo) afin d’indexer la sortie intégrale.

## 4. Limites

- **Peu de conversations** : 3 inventées et 1 sur un vrai dépôt, 3 séries chacune, avec un seul modèle. La délégation `scout`/`fast` n'a pas été remesurée.
- **Vraies discussions** : le banc ne dit pas combien elles contiennent de gros résultats d'outils ; l'onglet OMR mesure l'usage réel.
- **Tarifs API estimés** : l’exécution utilise un abonnement Claude ; les montants en dollars sont calculés aux tarifs publics de l’API Claude (Opus 5.6 et Haiku 5.5, cache 1 h et 5 min selon `cache_write_by_ttl`).
- **Effort du sous-agent Haiku** : le hook `post_api_request` utilisé par `bench-usage` ne rapporte pas le champ `effort` ; les 7 requêtes Haiku de `omr-v2-delegate/tarifs/1` portent donc `effort: null` dans `trials.jsonl` (la route `scout` est configurée avec `reasoning_effort: low`).
- **Route locale non mesurée dans ce run** : `overlay.py --local-base-url ... --local-model ...` et `DelegationRouter` prennent en charge un serveur local OpenAI-compatible, testé hors ligne dans `test_omr_v2.py`, sans banc GPU lancé dans cette campagne.
- **Persistance locale SQLite** : le tampon stocke les sorties brutes d’outils dans `<HERMES_HOME>/plugin-data/omr-v2/buffers.sqlite3` (déjà expurgées par `terminal` pour les secrets courants, mais pouvant contenir des extraits de code ou de journaux locaux ). La base est privée (0600) et les sorties de plus de 30 jours sont effacées au démarrage.


## 5. Portabilité vers Claude Code, Codex et pi (oh-my-pi)

Tout ce qui est dans `omr_v2/` (`buffer.py` et `delegation.py`) ne dépend ni d’Hermes ni d’aucun paquet tiers. Seul l’adaptateur hôte change :

| Capacité | Cœur réutilisé tel quel | Hermes (fait) | Claude Code | Codex | pi (oh-my-pi) |
|---|---|---|---|---|---|
| Tampon pré-injection + index FTS5 | `omr_v2.buffer.ContextBuffer` | Hook `transform_tool_result` + outil `omr_buffer_query` | Hook `PostToolUse` (remplacement/réécriture de sortie) ou wrapper MCP + outil de requête MCP | Wrapper MCP de commandes / outil de requête MCP (ou hook de sortie si exposé par le harnais) | Extension pi : hook de transformation du résultat d’outil + outil natif `omr_buffer_query` |
| Routage de délégation (`scout`/`fast`/`deep`/local) | `omr_v2.delegation.DelegationRouter` | `DelegationProvider` natif (`delegation.backend: omr_v2`) | Définitions de sous-agents (`.claude/agents/scout.md`, etc.) épinglées sur Haiku/Sonnet + consigne système | Sous-agents / outil MCP de délégation appelant un backend léger ou local | Extension pi enregistrant un outil de délégation qui résout la route via `DelegationRouter` |
| Consigne système figée (cache intact) | `omr_v2.delegation.build_system_guidance` | `register_system_prompt_section` | `CLAUDE.md` / `--append-system-prompt` | `AGENTS.md` / instructions de session | Hook de construction du prompt système d’extension |

## 6. Reproduire la mesure

```sh
python3 -B bench/hermes-mirror/bench.py build
python3 -B integrations/hermes-omr-v2/overlay.py /tmp/omr-v2-overlay --mode buffer-only
python3 -B bench/hermes-mirror/bench.py run /tmp/omr-v2-runs --arm baseline --series 1
python3 -B bench/hermes-mirror/bench.py run /tmp/omr-v2-runs --arm buffer-only --overlay /tmp/omr-v2-overlay --series 1
python3 -B bench/hermes-mirror/bench.py report /tmp/omr-v2-runs
```
