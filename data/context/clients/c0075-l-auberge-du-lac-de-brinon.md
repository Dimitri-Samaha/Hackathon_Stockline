# L'Auberge du Lac de Brinon (C0075, `cli_0075`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0075"`).

| | |
|---|---|
| Type | Restaurant (Restaurants traditionnels, auberges et brasseries) — 34 rue du Commerce, 37000 Tours |
| Zone | Tours & Touraine — livré mon |
| Statut | **active** — client régulier |
| Commercial | Damien Leroux |
| Client depuis | 02/01/2023 (3 ans) |
| Paiement | 30 jours — paie à l'heure mais déduit ce qu'il conteste |
| Encours | 11 853,63 € TTC (plafond 18 000 €) — **1 facture échue : 138,56 €** |
| Tempérament | râleur, économe — qualité ★☆☆, prix ★★★, risque de départ moyen |

## Qui ils sont

Auberge solognote de Tours, 80 couverts, civet de sanglier et faisan aux choux en saison, coq au vin le reste de l'année.

## Les personnes

- **Yannick Lacroix** — Chef-patron · 06 56 92 23 25
  - Comment il/elle parle : Commande au plus juste, petites quantités.
  - Tics : « Il y a une promo cette semaine ? » · « C'est combien au kilo, ramené ? »
- **Samira Deschamps** — Gérante · 07 93 12 36 34
  - Comment il/elle parle : Calcule tout, demande les promos et les fins de lot.
  - Tics : « Il y a une promo cette semaine ? » · « Vous avez des fins de lot ? »
- **Josiane Rey** — Second de cuisine · 06 83 60 97 82
  - Comment il/elle parle : Ronchonne à chaque appel, mais reste client.
  - Tics : « Encore une hausse ? » · « La dernière livraison, n'en parlons pas. »

## Ce qu'ils achètent et comment

Commande une fois par semaine, en général la veille entre 9h et 15h, surtout par téléphone et WhatsApp. Produits habituels : civet de sanglier (épaule en cubes), civet de chevreuil (épaule désossée en cubes), faisan prêt à cuire (sous vide), fond de gibier lié (seau 1 kg), cuissot de sanglier avec os, canard colvert sauvage en plumes, canette de Challans effilée, poulet de Bresse AOP effilé.

Sur les 90 derniers jours (12 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Selle de chevreuil avec os (`prd_0009`) | 104,48 kg | 9 | 42,00 € |
| Faisan prêt à cuire (sous vide) (`prd_0003`) | 191,00 pièce | 6 | 17,75 € |
| Civet de sanglier (épaule en cubes) (`prd_0015`) | 263,02 kg | 8 | 12,10 € |
| Cuissot de sanglier avec os (`prd_0013`) | 176,62 kg | 7 | 14,24 € |
| Civet de chevreuil (épaule désossée en cubes) (`prd_0012`) | 119,81 kg | 6 | 17,36 € |
| Poulet de Bresse AOP effilé (`prd_0027`) | 102,22 kg | 6 | 19,57 € |
| Fond de gibier lié (seau 1 kg) (`prd_0046`) | 100,00 pièce | 8 | 16,50 € |
| Canette de Challans effilée (`prd_0026`) | 68,04 kg | 5 | 14,50 € |

Fiche CRM : _Surgelé hors saison, pour garder le civet à la carte. Prix fixes sur la saison. Livré lun. Refuse les substitutions : appeler avant toute modification._

## Ce qui les agace

- Une hausse de prix en pleine saison
- Une livraison le samedi oubliée

## Historique marquant

- **13/08/2025** · litige · Règlement partiel : FAC-2025-001854
- **28/09/2025** · litige · Règlement partiel : FAC-2025-002169
- **02/10/2025** · litige · Règlement partiel : FAC-2025-002233
- **20/01/2026** · prix · Tarifs 2026
- **28/02/2026** · litige · Règlement partiel : FAC-2026-000240
- **02/03/2026** · livraison · Livraison laissée devant la porte
- **17/05/2026** · litige · Règlement partiel : FAC-2026-000972
- **15/06/2026** · livraison · Erreur de livraison
- **04/07/2026** · litige · Règlement partiel : FAC-2026-001422
- **18/09/2026** · litige · Règlement partiel : FAC-2026-002115
- **25/09/2026** · carte · Carte d'automne
- **04/11/2026** · litige · Règlement partiel : FAC-2026-002561

Historique complet : 42 événements (18 litige, 8 appel, 5 visite, 3 prix, 2 carte, 2 livraison, 1 ouverture, 1 qualité, 1 compliment, 1 demande spéciale).

## Dossiers ouverts aujourd'hui

- **04/11/2026 — Règlement partiel : FAC-2026-002561** (`inv_009714`)
  Règlement inférieur de 138,56 € TTC au montant de FAC-2026-002561. Yannick conteste la qualité de civet de chevreuil (épaule désossée en cubes).

## Comment leur parler

- Proposer le surgelé quand le frais manque.
- Tutoyer s'il tutoie, parler chasse.

## Prix & groupe

Groupes : **Bistrots et auberges** (`bistrots`), **À surveiller** (`a-surveiller`).
Pas de prix négocié.

Règles de prix qui peuvent s'appliquer :
- `prl_0002` Bistrots : −5 % sur les civets surgelés
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 08/05/2025, Damien (commercial) : Les chasseurs du coin déjeunent chez lui le samedi.
- 21/07/2025, Damien (commercial) : Yannick met le civet de sanglier à la carte d'octobre à mars.
- 17/06/2026, Sandrine (comptabilité) : Conteste régulièrement des écarts (poids, qualité) et déduit lui-même de ses règlements. Demander au chauffeur de faire signer le BL avec les poids.
- 15/10/2026, Damien (commercial) : Ne veut aucune substitution sans être prévenu : si un produit manque, appeler Yannick avant le départ du camion.
