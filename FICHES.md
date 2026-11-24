# La fiche relation

Une fiche vivante par client et par fournisseur, pour deux choses : que l'autre soit content de nous, et négocier au mieux
avec lui. Elle se lit dans l'onglet **Fiche relation** d'une page client ou fournisseur, et elle se met à jour toute seule
après chaque appel le concernant, qu'il soit passé par l'agent vocal ou par un commercial.

## Ce qu'elle contient

En haut, « à savoir avant de décrocher » en deux phrases, puis six chiffres, puis sept rubriques : comment lui parler, ce qui
compte pour lui, ce qui l'agace, négocier, engagements en cours, opportunités, vigilance. Chaque ligne porte son origine :

| Origine | D'où ça vient | Modèle ? |
|---|---|---|
| **Calculé** | Recalculé depuis l'ERP à chaque ouverture : marge de manœuvre par produit avant le plancher de marge, issue de chaque annonce de tarif passée (accepte, râle, conteste, négocie dur en citant tel concurrent), comportement de paiement, poids dans notre CA, produits abandonnés depuis l'an dernier ; côté fournisseur : alternatives moins chères, produits en source unique, dérive des prix d'achat, taux de service, avoirs obtenus. Les chiffres qui justifient la ligne sont affichés dessous. | non |
| **Maison** | Ce que l'entreprise a déjà écrit : table de contexte, notes CRM, dossiers ouverts. | non |
| **Appel** | Appris pendant un appel, avec la phrase qui a été dite. | oui |
| **Historique** | Lu dans les événements passés de la relation (appels, réclamations, négociations), avec la phrase citée. | oui |
| **Équipe** | Ajouté à la main dans la fiche. | non |

## Comment elle se met à jour

1. **Tout appel est enregistré.** La session vocale écrit l'appel dans l'ERP après chaque tour (`POST /api/call-records`,
   même `key` = même appel) : qui parle, ce qui est dit, ce que l'agent a écrit dans l'ERP. Un appel passé par un commercial
   s'ajoute depuis la fiche (« Ajouter un appel » : transcription `Nous : … / Lui : …`, ou notes libres).
2. **L'appel est clos** quand la ligne est coupée, quand on démarre un autre appel, ou après 45 secondes sans nouveau tour
   (20 secondes si l'agent vient de valider une commande ou de régler une rupture).
3. **L'analyste lit l'appel** en tâche de fond, hors du chemin vocal : il reçoit la fiche actuelle, les chiffres et la
   transcription, et renvoie quelques opérations : ajouter, confirmer, revoir, retirer. Au premier appel analysé d'une fiche,
   il lit d'abord l'historique de la relation.
4. **L'ERP vérifie avant d'écrire.** Chaque opération doit citer mot pour mot une phrase de l'appel. La citation est
   recherchée dans l'enregistrement ; introuvable, l'opération est refusée et reste visible dans « Ce qui a changé ».
   Les lignes calculées ne sont pas modifiables par le modèle. Un appel n'est appliqué qu'une fois.
5. **La fiche change de version**, l'appel apparaît dans l'historique du client, et les lignes apprises sont ajoutées à la
   fiche d'appel du prochain appel de l'agent avec cette personne (« Appris lors de ses appels précédents »).

Le modèle n'écrit donc jamais directement dans la fiche, et rien de ce qu'il propose n'entre sans une phrase réellement dite.
Sans clé de modèle (`LLM_PROVIDER=mock`), l'appel est enregistré et rattaché à la fiche, mais rien n'est appris.

## Le conseiller en direct

Pendant l'appel, un second agent écoute sans jamais parler sur la ligne. Chaque fois que l'interlocuteur finit une phrase, il
reçoit sa fiche relation complète (notes de la maison, lignes apprises, leviers calculés avec leurs chiffres) et la
conversation, et répond par deux conseils au plus pour le tour suivant, ou par rien quand l'appel se passe bien. Chaque conseil
a un type (relation, vente, négociation, attention) et sa raison : une ligne de la fiche ou la phrase qui vient d'être dite.

- **Sur la page Voix**, un bandeau « Conseiller » sous la conversation affiche les deux derniers conseils. Avant la première
  phrase, il affiche « à savoir avant de décrocher ».
- **À l'agent vocal**, le conseil est glissé en note avec la phrase suivante de l'interlocuteur. L'agent ne le suit que s'il
  est compatible avec ses règles. `COACH_TO_AGENT=0` le coupe : le conseil reste affiché, l'agent ne le reçoit plus.
- **Aucune latence ajoutée** : le conseiller réfléchit en parallèle de la réponse de l'agent et n'est jamais attendu par un
  tour. Son conseil arrive donc pour le tour d'après, comme celui d'un vrai coach à l'oreillette.
- **Deux publics** : conseiller de l'agent (il ne peut rien accorder : les conseils de négociation disent quoi tenir, quoi
  faire préciser et quoi transmettre au commercial) ou conseiller d'un commercial (`audience: "sales"` : il peut négocier,
  les conseils donnent jusqu'où aller avec les chiffres de marge). Le second sert par `POST /ai/coach/advise`.

À la fin de l'appel, c'est l'analyste qui met la fiche à jour ; le conseiller ne fait que la lire.

## API

| Route | Rôle |
|---|---|
| `GET /api/fiches/{client\|supplier}/{id}` | la fiche complète : chiffres, rubriques, derniers appels, journal des changements |
| `GET /api/fiches/{type}/{id}/brief` | quelques lignes à savoir avant de décrocher, au format d'un prompt (pour le futur conseiller en direct) |
| `GET /api/fiches/{type}/{id}/analysis-input?recordId=` | ce que lit l'analyste (sans `recordId` : l'historique) |
| `POST /api/fiches/{type}/{id}/apply` | les opérations de l'analyste, vérifiées puis appliquées |
| `POST /api/fiches/{type}/{id}/insights` · `DELETE …/insights/{id}` | une personne ajoute ou retire une ligne |
| `GET /api/call-records?partyType=&partyId=&status=` · `GET /api/call-records/{id}` | les appels enregistrés, un appel tour par tour |
| `POST /api/call-records` · `POST /api/call-records/{id}/finish` | la session vocale enregistre, puis clôt |
| `POST /api/call-records/import` | un appel passé par un commercial |
| `GET /api/fiches/{type}/{id}/coach-input` | la fiche complète en texte, pour le conseiller |
| `GET /ai/coach/stream?partyType=&partyId=` | les conseils de l'appel en cours avec cette personne (Server-Sent Events) |
| `POST /ai/coach/advise` | un conseil pour une conversation envoyée dans la requête (appel d'un commercial) |
| `POST /ai/fiches/{type}/{id}/history` | lire l'historique maintenant |
| `POST /ai/call-records/{id}/analyse` | analyser un appel (relance manuelle) |

## Où est le code

| Fichier | Contenu |
|---|---|
| `apps/backend/app/services/fiche_signals.py` | les chiffres et les leviers calculés (aucun modèle) |
| `apps/backend/app/services/fiches.py` | la fiche, la vérification des citations, l'application des opérations |
| `apps/backend/app/services/call_records.py` | l'enregistrement des appels, l'import d'un appel de commercial |
| `apps/backend/app/services/fiche_store.py` | les lignes apprises, lues par les fiches d'appel |
| `apps/ai/app/services/call_recorder.py` | l'enregistreur branché sur la session vocale |
| `apps/ai/app/services/fiche_analyst.py` | le prompt de l'analyste, la lecture de l'historique, le rattrapage au démarrage |
| `apps/ai/app/services/coach.py` | le conseiller en direct : son prompt, le flux vers la page, la note à l'agent |
| `apps/web/src/features/fiche/fiche.tsx` | l'onglet |
| `apps/web/src/features/fiche/coach.tsx` | le bandeau « Conseiller » de la page Voix |

Tests : `make smoke-fiches` (36 vérifications sur l'ERP, sans modèle, remet les données à zéro avant et après) et
`apps/ai/tests/test_fiches.py`, `apps/ai/tests/test_coach.py`.

## Réglages (`.env`)

| Variable | Défaut | Rôle |
|---|---|---|
| `FICHE_AUTO` | `1` | `0` : aucun appel n'est enregistré ni analysé |
| `FICHE_LLM_MODEL` | le modèle des appels | modèle de l'analyste |
| `FICHE_IDLE_SECONDS` | `45` | silence après lequel un appel est considéré comme terminé |
| `COACH` | `1` | `0` : pas de conseiller pendant les appels |
| `COACH_TO_AGENT` | `1` | `0` : les conseils sont affichés mais pas glissés à l'agent vocal |
| `COACH_LLM_MODEL` | le modèle des appels | modèle du conseiller |

## Limites connues

- Le plancher de marge (15 %) est une hypothèse à nous, dans `fiche_signals.py` : les documents de l'entreprise disent qui
  peut accorder une remise, pas jusqu'où.
- Un `make reset` vide les appels enregistrés et tout ce qui a été appris.
- Le budget de réponse de l'analyste est de 8 000 tokens : avec 1 500, un modèle qui réfléchit avant de répondre rendait
  une réponse vide.
- Un appel entrant dont l'appelant n'a pas été reconnu est enregistré mais n'est rattaché à aucune fiche.
