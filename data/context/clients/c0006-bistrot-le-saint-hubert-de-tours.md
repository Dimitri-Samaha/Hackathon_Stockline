# Bistrot Le Saint-Hubert de Tours (C0006, `cli_0006`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0006"`).

| | |
|---|---|
| Type | Restaurant (Restaurants traditionnels, auberges et brasseries) — 18 place Plumereau, 37000 Tours |
| Zone | Tours & Touraine — livré mon, wed |
| Statut | **blocked** — client régulier |
| Commercial | Damien Leroux |
| Client depuis | 03/10/2016 (10 ans) |
| Paiement | 30 jours — mauvais payeur, compte à risque |
| Encours | 23 787,63 € TTC (plafond 15 000 €) — **13 facture échues : 16 844,73 €** |
| Tempérament | désorganisé, bavard — qualité ★★★, prix ★★☆, risque de départ faible |

## Qui ils sont

Bistrot de la place Plumereau, menu chasse en saison. A changé de gérant en 2025 ; impayés depuis l'été, deux prélèvements rejetés en octobre.

## Les personnes

- **Sébastien Grandin** — Gérant · 06 72 40 18 93
  - Comment il/elle parle : Charmeur, évasif sur l'argent, promet des virements.
  - Tics : « Le virement part ce soir, c'est sûr. » · « Livre-moi juste le civet pour le week-end. »

## Ce qu'ils achètent et comment

Commande deux fois par semaine, en général la veille entre 9h et 16h, surtout par téléphone et WhatsApp. Produits habituels : civet de sanglier (épaule en cubes), civet de chevreuil (épaule désossée en cubes), faisan prêt à cuire (sous vide), fond de gibier lié (seau 1 kg), filet de biche paré, civet de cerf (épaule en cubes), pigeonneau du Val de Loire effilé, marcassin entier dépouillé (pièce 15-20 kg).

Sur les 90 derniers jours (18 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Civet de sanglier (épaule en cubes) (`prd_0015`) | 384,24 kg | 15 | 11,88 € |
| Pavé de cerf (noix) sous vide (`prd_0018`) | 130,87 kg | 10 | 30,06 € |
| Pigeonneau du Val de Loire effilé (`prd_0024`) | 230,00 pièce | 12 | 14,52 € |
| Perdreau rouge prêt à cuire (`prd_0005`) | 224,00 pièce | 9 | 12,44 € |
| Civet de cerf (épaule en cubes) (`prd_0019`) | 196,33 kg | 8 | 13,67 € |
| Fond de gibier lié (seau 1 kg) (`prd_0046`) | 79,00 pièce | 10 | 16,50 € |
| Civet de chevreuil (épaule désossée en cubes) (`prd_0012`) | 75,25 kg | 7 | 16,87 € |
| Faisan prêt à cuire (sous vide) (`prd_0003`) | 26,00 pièce | 1 | 16,04 € |

Fiche CRM : _Commandait le lundi et le vendredi : civets, faisans, terrines._

## Ce qui les agace

- Qu'on lui parle de ses impayés

## Historique marquant

- **15/01/2026** · avoir · Avoir qualité : pigeonneau du Val de Loire effilé
- **19/01/2026** · paiement · Relance : FAC-2025-003129 échue
- **11/04/2026** · paiement · Relance : FAC-2026-000560 échue
- **04/05/2026** · qualité · Qualité : pavé de cerf (noix) sous vide
- **09/05/2026** · avoir · Avoir qualité : pavé de cerf (noix) sous vide
- **04/06/2026** · paiement · Relance : FAC-2026-001011 échue
- **20/08/2026** · paiement · Relance : FAC-2026-001740 échue
- **14/10/2026** · paiement · Relance : FAC-2026-002179 échue
- **22/10/2026** · paiement · Deuxième prélèvement rejeté
- **09/11/2026** · note · Compte bloqué
- **09/11/2026** · paiement · Compte bloqué pour impayés
- **14/11/2026** · échéancier · Proposition d'échéancier

Historique complet : 68 événements (20 paiement, 14 visite, 10 qualité, 10 appel, 3 note, 3 prix, 3 avoir, 2 demande spéciale, 1 ouverture, 1 compliment, 1 échéancier).

## Dossiers ouverts aujourd'hui

- **14/10/2026 — Relance : FAC-2026-002179 échue** (`inv_009332`)
  Facture FAC-2026-002179 (517,31 € TTC) échue le 30/09/2026. Relance par téléphone. Sébastien : « C'est parti cette semaine. »
- **22/10/2026 — Deuxième prélèvement rejeté**
  Prélèvement de 1 280 € rejeté. Sébastien promet un virement « ce soir ».
- **09/11/2026 — Compte bloqué pour impayés** (`inv_009079`)
  13 factures échues non réglées pour 16 844,73 € TTC. Livraisons suspendues jusqu'à règlement d'au moins 50 % de l'échu et un échéancier validé.
- **14/11/2026 — Proposition d'échéancier**
  Sébastien propose de payer en 4 fois et demande la reprise des livraisons. En attente de validation par la direction.

## Comment leur parler

- Aucune livraison sans accord de Sandrine ou de Philippe.
- Rester courtois, ne rien promettre.

## Prix & groupe

Groupes : **Bistrots et auberges** (`bistrots`), **À surveiller** (`a-surveiller`).
Prix négociés (`clientPrices`, toujours prioritaires) : faisan prêt à cuire (sous vide) 16,88 € (liste 17,50) ; civet de cerf (épaule en cubes) 13,50 € (liste 14,00) ; filet de biche paré 44,36 € (liste 46,00).

Règles de prix qui peuvent s'appliquer :
- `prl_0002` Bistrots : −5 % sur les civets surgelés
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 26/08/2025, Damien (commercial) : Sébastien met le civet de sanglier à la carte d'octobre à mars.
- 01/02/2026, Damien (commercial) : Les chasseurs du coin déjeunent chez lui le samedi.
- 09/11/2026, Sandrine (comptabilité) : Compte BLOQUÉ pour impayés. 13 factures échues non réglées, la plus ancienne FAC-2026-001926 du 27/07/2026. Encours 23 787,63 € TTC pour un plafond de 15 000,00 €. Reprise des livraisons seulement après un règlement d'au moins 50 % de l'échu et un échéancier validé par la direction.
- 23/11/2026, Damien (commercial) : Sébastien a rappelé pour reprendre les livraisons et promet un virement. Ne rien livrer sans l'accord de la comptabilité.
