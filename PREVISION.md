# La prévision — agir deux jours avant la rupture

Complément du Régulateur. Le Régulateur règle la rupture de 5 h ; la prévision la voit venir à 6 h, deux ou trois
jours plus tôt, au moment où l'acheteur passe ses commandes fournisseurs. Code : `apps/backend/app/services/forecast.py`
(logique), `apps/backend/app/routers/forecast.py` (routes), `apps/web/src/pages/forecast/` (page **Prévision**).

## 1. Pourquoi (à reprendre dans DECISIONS.md et dans les slides)

**Le constat, sur trois ans de données.** Une ligne est « livrée courte » quand la quantité préparée est sous 90 % de
la quantité commandée.

| Délai du fournisseur | Lignes de commande | Lignes livrées courtes | Valeur non livrée (3 ans) |
|---|---|---|---|
| J+1 | 16 140 | 0,12 % | 6 000 € |
| J+2 | 27 313 | 1,53 % | 158 000 € |
| J+3 | 1 776 | 19,1 % | 204 000 € |

- **L'acheteur commande à l'aveugle.** Les clients commandent entre 8 h et 16 h, la veille de la livraison (78 % des
  commandes) ou l'avant-veille (22 %). Les commandes fournisseurs partent à 6 h, deux ou trois jours avant pour les
  fournisseurs à J+2 et J+3 : à ce moment-là, aucune commande client du jour d'arrivée n'est encore dans l'ERP.
- **Ce n'est pas la faute des fournisseurs.** Moins de 1 % de leurs lignes arrivent incomplètes. Le stock tombe à zéro
  entre deux livraisons : le pavé de cerf arrive le mercredi et il est à zéro chacun des quatre derniers mardis.
- **L'enjeu.** Environ 120 000 € de marchandise commandée et non livrée sur les 12 derniers mois (257 lignes,
  31 clients). La moitié du total des trois ans tombe en décembre.

**La méthode, sans modèle.** Quantité attendue d'un client pour un produit et un jour = moyenne des 6 derniers mêmes
jours de semaine, zéros compris. Si le client a déjà une commande pour ce jour, sa commande remplace sa prévision.
On projette ensuite le stock jour par jour : lots en FEFO avec leur date limite, arrivages confirmés, demande connue et
prévue.

**Le test rétrospectif** (`scripts/prevision_backtest.py`, 3 ans, produits de plus de 200 lignes) : au moment de la
commande fournisseur, l'alerte annonçait-elle la rupture du jour J ?

| Périmètre | Jours de rupture | Annoncés par la prévision | Annoncés par les seules commandes déjà saisies | Alertes suivies d'une rupture |
|---|---|---|---|---|
| Tous produits | 357 | 74 % | 1 % | 23 % |
| Fournisseurs J+2 et J+3 | 345 | 76 % | 1 % | 29 % |
| Pavé de cerf | 127 | 94 % | 2 % | 46 % |
| Poulet de Bresse | 129 | 78 % | 0 % | 36 % |

**Limites, à dire au jury.**

- Une alerte sur quatre est suivie d'une vraie rupture. Une fausse alerte coûte un appel au fournisseur ; une rupture
  manquée coûte un camion incomplet.
- En décembre, la moyenne sur 6 semaines sous-estime la demande de moitié : il faut ajouter le coefficient de l'an
  dernier. Chapon et poularde de Bresse ne sont pas dans le test (trop peu de lignes).
- Les données sont générées : on présente la méthode et le tableau des délais, pas le 74 % comme une promesse.
- Un appel par produit : deux produits du même fournisseur donnent deux appels.

## 2. Ce que ça fait

1. **Feuille « Achats de 6 h »** (page Prévision) : par fournisseur, chaque produit à commander sous 2 jours, avec le
   stock, les 7 prochains jours, la première rupture prévue, la date limite de commande, la quantité proposée
   (besoin de la période couverte + 10 %) et une phrase qui explique le calcul. Export Excel. Bouton « Créer le
   brouillon » : une commande fournisseur en brouillon, rien n'est envoyé.
2. **Appels fournisseurs anticipés** (bouton « Préparer les appels » ou `make prevision`) : un appel est ajouté à la
   file du Régulateur quand la commande normale arriverait trop tard, quand la date limite est aujourd'hui, ou quand
   un brouillon attend une confirmation et que la date limite est demain. Seuil : 100 € de ventes exposées. Les
   produits déjà en rupture restent à la cellule rupture.
3. **Clients attendus** (onglet) : les habitués du lendemain (au moins 5 des 6 derniers mêmes jours) et ceux qui n'ont
   pas encore commandé.
4. **Panier habituel d'un client** pour un jour donné, pour répondre à « comme d'habitude ».

**Les heures.** Même règle et mêmes fonctions que le Régulateur (`services/shortages.py`). Par défaut le fournisseur
livre à 4 h 30 au plus tard et le premier camion part à 5 h 30 ; un arrivage reste une heure à quai avant de pouvoir
repartir. Si le fournisseur annonce une autre heure pendant l'appel (`time` de `supplier-answer`, enregistrée dans
`expectedTime`) ou si une heure est écrite sur la commande (« Livraison à 14 h »), c'est elle qui compte. La projection
suit l'horloge : chaque camion (heure de sa tournée dans l'ERP, 5 h 30 sinon) est servi par ce qui est chargeable à son
départ ; le reste attend le lendemain. Exemples vérifiés par `make smoke-prevision` : annoncé à 14 h, l'arrivage ne
sert aucun camion du jour ; à 5 h 15 (chargeable à 6 h 15), il manque le camion de Paris de 5 h 30 mais sert ceux de
6 h 45 et 7 h ; à 3 h, rien ne change.

Statuts d'une ligne : `appeler` (la commande normale arrive trop tard), `commander` (date limite aujourd'hui),
`a_prevoir` (date limite sous 2 jours), `en_rupture` (géré par la cellule rupture), `ok`.

## 3. Les routes

| Méthode | Chemin | Rôle |
|---|---|---|
| GET | `/api/forecast?days=7&alerts=1` | Tous les produits actifs : projection par jour, première rupture, quoi commander et quand |
| GET | `/api/forecast/products/{productId}` | Un produit sur 14 jours, avec les clients attendus |
| GET | `/api/forecast/purchase-sheet` | La feuille d'achats, par fournisseur |
| GET | `/api/forecast/purchase-sheet.csv` | La même feuille pour Excel |
| POST | `/api/forecast/purchase-sheet/{supplierId}/draft` | Une commande fournisseur en brouillon avec les lignes proposées |
| POST | `/api/forecast/plan` | Ajoute ou rafraîchit les appels anticipés dans la file (`GET /api/calls`) |
| GET | `/api/forecast/clients/{clientId}?date=` | Le panier habituel du client pour ce jour de semaine |
| GET | `/api/forecast/expected-orders?date=` | Les habitués d'un jour de livraison, et qui n'a pas encore commandé |

```bash
make prevision         # ajoute les appels anticipés à la file (après make demo)
make smoke-prevision   # test de bout en bout, 28 vérifications (REMET LES DONNÉES À ZÉRO avant et après)
```

## 4. Pour l'agent vocal (B) et l'interface (C)

- Un appel anticipé est un appel `kind: "supplier"` avec `trigger: "forecast"` et un bloc `forecast`
  (`firstShortDate`, `shortQty`, `orderBy`, `expectedClients`…). Même enveloppe que les appels fournisseurs du
  Régulateur : `opening`, `supplier`, `purchaseOrder` / `draftPurchaseOrder`, `shortage`, `asks` (+ `neededBy`).
  `POST /api/calls/{id}/supplier-answer` l'enregistre sans changement.
- Dans la file, ils passent après tous les appels de rupture. `POST /api/shortages/plan` ne les touche pas.
- Page Voix : `/voice?call=<id>`, comme pour les autres appels.
- Le prompt d'appel actuel (`apps/ai/app/agent/call_prompt.py`) dit « pour régler une rupture de stock » et
  « Raison connue de la rupture ». Pour un appel anticipé, `shortage.reason` commence par « Appel anticipé : il n'y a
  pas encore de rupture », ce qui suffit au modèle. Amélioration possible, non faite pour ne pas toucher au service
  IA pendant qu'il est en cours de modification : si `call.get("trigger") == "forecast"`, écrire « pour éviter une
  rupture annoncée par la prévision » dans l'en-tête.
- `GET /api/forecast/clients/{id}` n'est pas encore branché comme outil de l'agent pour les appels entrants.

## 5. Ce qui a changé dans le code existant

- `apps/backend/app/services/shortages.py` : 4 lignes. `_plan` ignore les appels `trigger: "forecast"` ; `_call_order`
  les place en fin de file ; le titre de l'événement fournisseur et la note de la commande d'achat disent « anticipé »
  pour ces appels. `make smoke` passe toujours (19 vérifications).
- `apps/backend/app/main.py` : le routeur `forecast`. `Makefile` : `prevision`, `smoke-prevision`.
- `apps/web/src/app/routes.tsx` et `nav.ts` : la page Prévision. `packages/shared/src/regulateur.ts` : champs
  optionnels `trigger`, `forecast`, `asks.neededBy`.
