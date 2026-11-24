# Le Régulateur — API du backend (workstream A)

Tout ce dont B (agent vocal) et C (interface) ont besoin. Le code : `apps/backend/app/services/shortages.py`
(logique) et `apps/backend/app/routers/shortages.py` (routes). Essai en direct : http://localhost:4000/docs,
section **regulateur**.

## En une minute

```bash
make demo      # remet les données à zéro puis construit la file d'appels (à lancer avant chaque démo)
make plan      # reconstruit seulement la file d'appels
make smoke     # test de bout en bout (REMET LES DONNÉES À ZÉRO avant et après) : 19 vérifications
curl -s 'localhost:4000/api/calls?status=open' | python3 -m json.tool | head -80
```

## Les routes

| Méthode | Chemin | Rôle |
|---|---|---|
| GET | `/api/shortages` | Produits en rupture : stock, arrivages, lignes touchées, allocation, appels |
| GET | `/api/shortages/{productId}` | Un produit en rupture |
| POST | `/api/shortages/plan` | (Re)construit les appels de tous les produits en rupture |
| POST | `/api/shortages/{productId}/plan` | (Re)construit les appels d'un produit |
| GET | `/api/calls?status=open&kind=&productId=` | Les fiches d'appel, dans l'ordre où les passer (`priority`) |
| GET | `/api/calls/{id}` | Une fiche d'appel : tout ce que l'agent doit savoir |
| POST | `/api/calls/{id}/supplier-answer` | Ce qu'a dit le fournisseur → commandes d'achat, puis re-planification |
| POST | `/api/calls/{id}/resolve` | Ce qu'a choisi le client → commande, reliquat, réclamation résolue |
| POST | `/api/calls/{id}/outcome` | `in_progress`, `no_answer`, `callback`, `escalated`, `todo` (rien n'est écrit dans les commandes). Sur un appel déjà `done`, `callback` ou `escalated` avec une `note` n'ouvre pas l'appel : la note est gardée dans `followUp` (ex. « demande un geste commercial ») |

Statuts d'un appel : `todo` → `in_progress` → `done` ; ou `no_answer`, `callback`, `escalated` ; `cancelled` quand
la re-planification montre que l'appel n'est plus nécessaire (le client est finalement servi).

## Corps des écritures

```jsonc
// POST /api/calls/{id}/supplier-answer   (tous les champs sont optionnels)
{ "confirmedQty": 50,          // ce qui reste à recevoir sur la commande déjà passée (ou le brouillon)
  "date": "2026-11-25",        // date de livraison confirmée
  "time": "avant 5 h",         // texte libre, noté sur la commande d'achat
  "extraQty": 30,              // quantité en plus que le fournisseur peut livrer
  "extraDate": "2026-11-26",   // date de ce complément (défaut : date, sinon aujourd'hui + délai fournisseur)
  "price": 25.5,               // prix annoncé ; au-dessus de asks.maxPrice → brouillon à valider, appel "escalated"
  "note": "…" }

// Appelé par l'agent vocal (x-actor: voice_agent), rien n'est final : le bon d'achat est enregistré « à valider »
// (status to_validate, outcome.toValidate) et compte déjà comme arrivage ; l'acheteur le valide dans l'ERP.
// Un prix au-dessus du maximum reste un brouillon (outcome.needsValidation), comme avant.

// POST /api/calls/{id}/resolve   — par l'agent vocal : le reliquat est une commande « à valider », le changement sur la
// commande d'origine est appliqué et marqué pendingValidation ; outcome.summary dit « en attente de validation ».
{ "optionCode": "backorder",   // backorder | partial | substitute | remove — doit figurer dans options[] de la fiche
  "qty": 19.5,                 // optionnel, jamais au-dessus de la quantité de l'option
  "productId": "prd_0014",     // optionnel : quel substitut, s'il y en a plusieurs
  "note": "…" }

// POST /api/calls/{id}/outcome
{ "status": "no_answer", "note": "messagerie" }
```

Erreurs utiles : `400 option_not_offered` (l'agent a proposé autre chose que la fiche), `400 invalid_qty`,
`409 call_closed` (appel déjà terminé), `400 not_short`.

## Ce que chaque option écrit dans l'ERP

| Option | Commande préparée (camion du jour) | Commande confirmée (jours suivants) |
|---|---|---|
| `backorder` | Nouvelle commande confirmée à la date de l'option, au prix de la ligne d'origine ; note sur la ligne | — |
| `partial` | `preparedQty` = quantité acceptée | Quantité de la ligne réduite |
| `substitute` | Ligne ajoutée avec `substituteFor` et `preparedQty` ; note sur la ligne d'origine | Ligne d'origine remplacée par la ligne de substitution |
| `remove` | Note « non livré, déduit de la facture » | Ligne retirée (ou commande annulée si c'était la seule ligne) |

Dans tous les cas : la réclamation « Rupture » ouverte est résolue (ou un événement « appel » est créé), l'appel
passe à `done`, et le plan est recalculé pour les autres clients.

## La règle d'allocation

1. Offre par date = stock non encore préparé + commandes d'achat envoyées ou « à valider », à leur date d'arrivée.
2. Score par client : +3 refuse les substitutions, +2 grand compte, +1 table gastronomique, −1 compte à surveiller.
   À score égal, la livraison la plus proche passe d'abord. Un reliquat déjà promis passe avant tout le monde.
3. On sert dans l'ordre tant qu'il reste de l'offre à la date voulue.
4. Options proposées : reliquat, quantité partielle, substitut (seulement si le client les accepte, si le camion
   n'est pas parti, et seulement une coupe de même nature : jamais un civet à la place d'un pavé), retrait.
5. Chaque décision porte une phrase d'explication (`allocationReason`).

## Périmètre et déroulé d'un appel client

- La Cellule rupture couvre les livraisons **d'aujourd'hui et de demain** : on appelle le client la veille au plus tard.
  Une rupture attendue plus loin est le travail de la Prévision.
- `opening` dit pourquoi on appelle, ce qu'on ne pourra pas livrer et ce qu'on peut livrer. L'agent attend la réponse, puis
  propose le reste pour un autre jour : option `backorder` (`withPartial` quand elle complète une livraison partielle,
  `joinsOrder` quand le client a déjà une commande ce jour-là ; `upcomingOrders` liste ses prochaines commandes).
- `POST /api/calls/{id}/resolve` accepte `restLater: true` avec `optionCode: "partial"` : la ligne est réduite et le reste
  part sur la livraison suivante, dans la commande que le client a déjà ce jour-là s'il en a une.
- Chaque commande touchée garde la trace de ce que l'appel a changé dans `changes` (`[{at, text}]`), affichée sur la
  page de la commande (bloc « Modifications ») et signalée par « Modifiée » dans la liste des commandes.

## Les horaires : quand un arrivage peut repartir

Par défaut (documents de l'entreprise) : un fournisseur livre à **4 h 30** au plus tard, les premiers camions partent à
**5 h 30**, et il faut **une heure** entre l'arrivée d'une marchandise et son départ dans un camion.

- Chaque arrivage a une heure d'arrivée `expectedTime` : celle annoncée par le fournisseur pendant l'appel (champ `time` de
  `supplier-answer`, texte libre : « avant 5 h », « 14 h », « dans l'après-midi »), sinon une heure écrite clairement sur le
  bon (« livraison 14 h »), sinon 4 h 30 (`timeIsDefault`).
- `usableFrom` = arrivée + 1 h. Un camion n'est servi que par ce qui est chargeable à son heure de départ : celle de sa
  tournée (`truckLeaves`), sinon 5 h 30.
- Un arrivage qui manque le camion du jour sert la tournée suivante du client. Pour une commande pas encore préparée,
  la ligne reçoit `later` (date et quantité) et la fiche d'appel propose une option `backorder` à cette date ; si le client
  l'accepte, la ligne est déplacée sur la nouvelle commande.
- Sans heure annoncée, rien ne change : 4 h 30 + 1 h = 5 h 30, l'arrivage du jour part dans les camions du jour.

## Exemple : fiche d'appel client

```json
{
  "id": "call_0005",
  "status": "todo",
  "kind": "client",
  "productId": "prd_0018",
  "client": {
    "id": "cli_0027",
    "name": "La Volaillerie de Loiret",
    "contact": "Brigitte Gérard",
    "role": "Boucher-volailler",
    "phone": "06 23 97 90 93",
    "contacts": [
      {
        "name": "Brigitte Gérard",
        "role": "Boucher-volailler",
        "phone": "06 23 97 90 93"
      }
    ],
    "register": "vous",
    "rules": [
      "accepts_equivalent"
    ],
    "tags": [
      "bouchers",
      "grands-comptes",
      "a-surveiller"
    ],
    "avoid": [
      "Une pièce abîmée par le tir",
      "Un certificat de traçabilité manquant"
    ],
    "howToTalk": [
      "Prendre les réservations de fêtes ligne par ligne.",
      "Parler découpe et rendement."
    ],
    "salesRep": "Damien Leroux"
  },
  "order": {
    "id": "ord_015023",
    "number": "CMD-2026-004558",
    "lineId": "lin_0045811",
    "status": "prepared",
    "deliveryDate": "2026-11-24",
    "totalHt": 3120.07,
    "unitPrice": 32,
    "routeName": "Tournée Sologne",
    "driver": "Pascal Chevallier",
    "truckLeaves": "07:00",
    "eta": "07:58",
    "truckLeft": false,
    "otherLines": [
      "Faisan coq de Sologne en plumes",
      "Cuissot de chevreuil avec os",
      "Poulet de Bresse AOP effilé",
      "Pigeonneau du Val de Loire effilé",
      "Faisan prêt à cuire (sous vide)",
      "Poularde de Bresse AOP (fêtes)",
      "Filet de cerf d'élevage de Nouvelle-Zélande (frais)"
    ]
  },
  "shortage": {
    "productId": "prd_0018",
    "name": "Pavé de cerf (noix) sous vide",
    "shortName": "pavé de cerf sous vide",
    "unit": "kg",
    "origin": "Écosse / Pologne",
    "ordered": 21.5,
    "prepared": 0,
    "missing": 21.5,
    "allocated": 21.5,
    "allocatedDate": "2026-11-25",
    "nextArrival": {
      "qty": 50.0,
      "date": "2026-11-25",
      "supplierName": "Venaisons d'Europe Import"
    }
  },
  "options": [
    {
      "code": "backorder",
      "qty": 21.5,
      "date": "2026-11-25",
      "unitPrice": 32,
      "label": "21,5 kg de pavé de cerf sous vide livrés demain mercredi"
    },
    {
      "code": "substitute",
      "productId": "prd_0014",
      "productName": "Filet de sanglier paré",
      "qty": 21.5,
      "unitPrice": 34.0,
      "date": "2026-11-24",
      "origin": "Sologne / Cher (chasse)",
      "label": "21,5 kg de filet de sanglier paré à la place (Sologne / Cher (chasse), 34 € le kg)"
    },
    {
      "code": "substitute",
      "productId": "prd_0009",
      "productName": "Selle de chevreuil avec os",
      "qty": 21.5,
      "unitPrice": 42.0,
      "date": "2026-11-24",
      "origin": "Sologne (chasse)",
      "label": "21,5 kg de selle de chevreuil avec os à la place (Sologne (chasse), 42 € le kg)"
    },
    {
      "code": "remove",
      "label": "on ne livre pas le pavé de cerf sous vide cette fois, la ligne est déduite de la facture"
    }
  ],
  "score": 1,
  "allocationReason": "Priorité 3 sur 5 (grand compte (+2), compte à surveiller (−1)) — reçoit ses 21,5 kg demain mercredi.",
  "opening": "Bonjour, c'est Gibiers de Sologne. Je vous appelle pour votre livraison de ce matin : il nous manque 21,5 kg de pavé de cerf sous vide.",
  "createdAt": "2026-11-24T20:49:12.358Z",
  "updatedAt": "2026-11-24T20:49:12.358Z",
  "priority": 4
}
```

`client.rules` : `no_substitution`, `accepts_equivalent`, `substitution_unknown`, `quote_bon_number`, `no_frozen`,
`origin_matters`. `client.register` : `tu` ou `vous`. `order.truckLeft` compare l'heure de départ de la tournée
à l'heure du pack de données (06:30).

## Exemple : fiche d'appel fournisseur

```json
{
  "id": "call_0001",
  "status": "todo",
  "kind": "supplier",
  "productId": "prd_0018",
  "supplier": {
    "id": "sup_0004",
    "name": "Venaisons d'Europe Import",
    "city": "Rungis",
    "contact": "Stéphane Kowalski",
    "role": "Commercial",
    "phone": "01 46 87 22 18",
    "leadTimeDays": 2,
    "minOrderAmount": 500,
    "notes": "Importateur de venaison : cerf d'Écosse et de Pologne, cerf d'élevage de Nouvelle-Zélande, civets et filets surgelés. Indispensable hors saison et quand la chasse locale ne suffit pas."
  },
  "purchaseOrder": {
    "purchaseOrderId": "po_003529",
    "number": "ACH-2026-000996",
    "lineId": "pol_011592",
    "supplierId": "sup_0004",
    "supplierName": "Venaisons d'Europe Import",
    "status": "sent",
    "qty": 50.0,
    "unitPrice": 24.18,
    "expectedDate": "2026-11-25"
  },
  "draftPurchaseOrder": null,
  "shortage": {
    "productId": "prd_0018",
    "name": "Pavé de cerf (noix) sous vide",
    "shortName": "pavé de cerf sous vide",
    "unit": "kg",
    "demand": 97.0,
    "freeNow": 0.0,
    "confirmedIncoming": 50.0,
    "gap": 47.0,
    "clientsWaiting": 5
  },
  "asks": {
    "confirmQty": 50.0,
    "confirmDate": "2026-11-25",
    "extraQty": 47.0,
    "usualPrice": 24.18,
    "maxPrice": 26.6
  },
  "score": 99,
  "opening": "Bonjour Stéphane, c'est Gibiers de Sologne. Je vous appelle pour notre commande 996 : vous nous confirmez les 50 kg de pavé de cerf sous vide pour demain mercredi ? Et il nous en faudrait 47 kg de plus.",
  "createdAt": "2026-11-24T20:49:12.352Z",
  "updatedAt": "2026-11-24T20:49:12.352Z",
  "priority": 1
}
```

`asks.maxPrice` = 110 % du prix habituel. Au-delà, l'agent ne doit pas accepter : il envoie quand même
`supplier-answer` avec le prix annoncé et le backend crée un brouillon à valider (`outcome.needsValidation` = l'identifiant du
brouillon). L'appel passe à `escalated` si rien d'autre n'a été confirmé, à `done` si le fournisseur a confirmé le reste.

## Pour B : le déroulé d'un appel

1. `GET /api/calls/{id}` puis `POST …/outcome {"status":"in_progress"}`.
2. Dire `opening`. Donner `shortage.reason` s'il existe, sinon `shortage.nextArrival`. Ne jamais inventer de raison.
3. Proposer les `options` dans l'ordre, deux au plus à la fois, avec leur `label`.
4. Client : `POST …/resolve`. Fournisseur : `POST …/supplier-answer`. Pas de réponse : `POST …/outcome`.
5. Relire `outcome.summary` de la réponse pour le récapitulatif oral.

`shortage.shortOnDelivery` = ce qui manquera vraiment le jour de la livraison (`missing` moins ce qu'on peut encore
mettre dans ce camion). C'est le chiffre de `opening`. `opening` tutoie quand `client.register` vaut `tu`.

## Côté voix (workstream B) : ce qui est branché

Lancer un appel : page Voix avec l'identifiant de l'appel, **http://localhost:5173/voice?call=call_0002**.
L'agent « décroche », dit `opening`, puis on joue le client ou le fournisseur (Espace, ou phrase tapée).
Pour C : le bouton « Appeler » de la Cellule rupture est un simple lien vers cette adresse.

| Quoi | Où | Pourquoi |
|---|---|---|
| Prompt d'appel court (≈ 1 500 tokens au lieu de ≈ 27 000) construit depuis la fiche | `apps/ai/app/agent/call_prompt.py` | Réponse plus rapide, rien à inventer : tout ce que l'agent peut dire est dans la fiche |
| Outils liés à l'appel : `resolve_call`, `record_supplier_answer`, `call_outcome`, `check_product`, `add_to_order` | `apps/ai/app/tools/calls.py` | L'identifiant de l'appel vient de la session, jamais du modèle. 4 outils au lieu de 16. `check_product` et `add_to_order` font recherche + stock + prix client (+ ajout) en un seul appel |
| Modèle rapide pour les appels (`CALL_LLM_MODEL`, par défaut `claude-haiku-5-5` avec Anthropic) | `apps/ai/app/config.py`, `clients/factory.py` | Le tour d'appel est simple : la décision est déjà prise par le moteur. Mettre `CALL_LLM_MODEL=claude-sonnet-5-5` dans `.env` pour revenir au gros modèle |
| Phrase d'attente dite dès que le modèle COMMENCE un appel d'outil (`LLMToolStart`) | `clients/anthropic.py`, `agent/loop.py`, `services/voice_session.py` | Premier son sans attendre la fin de l'écriture des arguments |
| Chiffres dits à l'oral (« 19,5 kg » → « dix-neuf kilos et demi », « 996 » pour un numéro de commande) | `apps/ai/app/agent/spoken.py` | Code déterministe juste avant la synthèse vocale, le texte affiché garde les chiffres |
| Ouverture sans modèle | `services/voice_session.py` (`run_opening`) | La première phrase vient de la fiche : instantanée, et non comptée dans nos mesures de latence |

Tests : `apps/ai/tests/test_regulateur_calls.py` (dans `make test`).
