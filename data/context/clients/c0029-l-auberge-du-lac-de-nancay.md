# L'Auberge du Lac de Nançay (C0029, `cli_0029`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0029"`).

| | |
|---|---|
| Type | Restaurant (Restaurants traditionnels, auberges et brasseries) — 116 place du Martroi, 45000 Orléans |
| Zone | Orléans & Val d'Orléans — livré wed, fri |
| Statut | **active** — client régulier |
| Commercial | Damien Leroux |
| Client depuis | 08/12/2022 (3 ans) |
| Paiement | 30 jours — paie en retard (3 à 6 semaines), mais finit par payer |
| Encours | 29 030,82 € TTC (plafond 45 000 €) — **3 facture échues : 8 694,94 €** |
| Tempérament | fidèle, râleur — qualité ★★☆, prix ★☆☆, risque de départ faible |

## Qui ils sont

Restaurant traditionnel d'Orléans : menu « chasse » le week-end d'octobre à février, clientèle de chasseurs et de touristes.

## Les personnes

- **Éric Rossi** — Chef-patron · 07 96 12 38 21
  - Comment il/elle parle : Calme, habitué, appelle à heure fixe.
  - Tics : « Comme d'habitude. » · « Je te fais confiance. »

## Ce qu'ils achètent et comment

Commande deux fois par semaine, en général la veille entre 10h et 16h, surtout par téléphone et WhatsApp. Produits habituels : civet de sanglier (épaule en cubes), coq fermier à vin (pour coq au vin), fond de gibier lié (seau 1 kg), civet de sanglier surgelé (sac 2,5 kg), filet de biche paré, selle de chevreuil avec os, faisan prêt à cuire (sous vide), pintade fermière effilée.

Sur les 90 derniers jours (25 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Selle de chevreuil avec os (`prd_0009`) | 208,35 kg | 13 | 41,10 € |
| Pavé de cerf (noix) sous vide (`prd_0018`) | 197,65 kg | 14 | 30,63 € |
| Pigeonneau du Val de Loire effilé (`prd_0024`) | 286,00 pièce | 12 | 14,76 € |
| Civet de sanglier (épaule en cubes) (`prd_0015`) | 292,27 kg | 11 | 12,10 € |
| Fond de gibier lié (seau 1 kg) (`prd_0046`) | 168,00 pièce | 18 | 16,50 € |
| Coq fermier à vin (pour coq au vin) (`prd_0032`) | 191,54 kg | 10 | 9,79 € |
| Civet de sanglier surgelé (sac 2,5 kg) (`prd_0049`) | 175,18 kg | 9 | 10,07 € |
| Caille fermière PAC (`prd_0025`) | 440,00 pièce | 10 | 3,90 € |

Fiche CRM : _Civets de sanglier et de chevreuil en cubes prêts à cuire. Prix fixes sur la saison. Livré mer. ven. Accepte les substitutions équivalentes si on prévient._

## Ce qui les agace

- Une hausse de prix en pleine saison
- Des morceaux trop nerveux dans le civet
- Une livraison le samedi oubliée

## Historique marquant

- **30/01/2026** · qualité · Qualité : pintade fermière effilée
- **01/02/2026** · avoir · Avoir qualité : pintade fermière effilée
- **04/03/2026** · paiement · Relance : FAC-2026-000159 échue
- **26/03/2026** · carte · Nouvelle carte de printemps
- **22/04/2026** · paiement · Relance : FAC-2026-000630 échue
- **08/06/2026** · paiement · Relance : FAC-2026-001078 échue
- **03/08/2026** · paiement · Relance : FAC-2026-001598 échue
- **19/08/2026** · qualité · Qualité : pintade fermière effilée
- **18/09/2026** · livraison · Livraison laissée devant la porte
- **28/09/2026** · paiement · Relance : FAC-2026-002104 échue
- **13/11/2026** · demande spéciale · Fêtes 2026 : réservation de volumes
- **17/11/2026** · paiement · Relance : FAC-2026-002542 échue

Historique complet : 51 événements (21 paiement, 7 visite, 6 appel, 5 qualité, 4 carte, 3 prix, 1 ouverture, 1 retour, 1 avoir, 1 livraison, 1 demande spéciale).

## Dossiers ouverts aujourd'hui

- **13/11/2026 — Fêtes 2026 : réservation de volumes**
  Éric veut réserver pour les fêtes : coq fermier à vin (pour coq au vin) et pavé de cerf (noix) sous vide en volume pour les 23-24 et 30-31/12. Éric : « Je te fais confiance. »
- **17/11/2026 — Relance : FAC-2026-002542 échue** (`inv_009695`)
  Facture FAC-2026-002542 (2 389,40 € TTC) échue le 04/11/2026. Relance par mail puis téléphone. Éric : « C'est parti cette semaine. »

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

- 15/01/2026, Damien (commercial) : Les chasseurs du coin déjeunent chez lui le samedi.
