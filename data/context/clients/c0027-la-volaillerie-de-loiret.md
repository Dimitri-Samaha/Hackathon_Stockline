# La Volaillerie de Loiret (C0027, `cli_0027`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0027"`).

| | |
|---|---|
| Type | Commerce de détail (Boucheries-volailleries et charcutiers) — 51 rue du Port, 41200 Romorantin-Lanthenay |
| Zone | Sologne & Romorantin — livré tue, fri |
| Statut | **active** — client régulier |
| Commercial | Damien Leroux |
| Client depuis | 12/10/2022 (4 ans) |
| Paiement | 30 jours — paie en retard (3 à 6 semaines), mais finit par payer |
| Encours | 29 827,86 € TTC (plafond 40 000 €) — **6 facture échues : 17 598,33 €** |
| Tempérament | fidèle, exigeant, négociateur — qualité ★★★, prix ★★★, risque de départ faible |

## Qui ils sont

Boucherie-charcuterie de Romorantin-Lanthenay : gibier découpé, terrines maison, volailles de Bresse pour les fêtes.

## Les personnes

- **Brigitte Gérard** — Boucher-volailler · 06 23 97 90 93
  - Comment il/elle parle : Calme, habitué, appelle à heure fixe.
  - Tics : « Je te fais confiance. » · « Comme d'habitude. »

## Ce qu'ils achètent et comment

Commande deux fois par semaine, en général la veille entre 8h et 15h, surtout par téléphone et WhatsApp. Produits habituels : faisan coq de Sologne en plumes, faisane (poule faisane) en plumes, cuissot de sanglier avec os, cuissot de chevreuil avec os, poulet de Bresse AOP effilé, pigeonneau du Val de Loire effilé, pavé de cerf (noix) sous vide, faisan prêt à cuire (sous vide).

Sur les 90 derniers jours (22 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Pigeonneau du Val de Loire effilé (`prd_0024`) | 476,00 pièce | 16 | 14,76 € |
| Pavé de cerf (noix) sous vide (`prd_0018`) | 208,88 kg | 18 | 30,63 € |
| Marcassin entier dépouillé (pièce 15-20 kg) (`prd_0016`) | 464,23 kg | 6 | 11,05 € |
| Faisan coq de Sologne en plumes (`prd_0001`) | 317,00 pièce | 11 | 13,71 € |
| Cuissot de chevreuil avec os (`prd_0011`) | 163,73 kg | 8 | 23,83 € |
| Faisan prêt à cuire (sous vide) (`prd_0003`) | 221,00 pièce | 8 | 17,04 € |
| Civet de chevreuil (épaule désossée en cubes) (`prd_0012`) | 200,37 kg | 13 | 18,03 € |
| Filet de cerf d'élevage de Nouvelle-Zélande (frais) (`prd_0020`) | 85,01 kg | 8 | 41,31 € |

Fiche CRM : _Faisans en plumes pour la vitrine. Cuissots et selles entiers à découper lui-même. Livré mar. ven. Accepte les substitutions équivalentes si on prévient._

## Ce qui les agace

- Une pièce abîmée par le tir
- Un certificat de traçabilité manquant

## Historique marquant

- **19/05/2026** · qualité · Qualité : pigeonneau du Val de Loire effilé
- **28/05/2026** · paiement · Relance : FAC-2026-001002 échue
- **30/06/2026** · qualité · Qualité : poulet de Bresse AOP effilé
- **01/07/2026** · avoir · Avoir qualité : poulet de Bresse AOP effilé
- **14/07/2026** · paiement · Relance : FAC-2026-001432 échue
- **31/07/2026** · note · Fermeture d'été 2026
- **07/09/2026** · paiement · Relance : FAC-2026-001918 échue
- **09/10/2026** · qualité · Qualité : faisane (poule faisane) en plumes
- **10/10/2026** · avoir · Avoir qualité : faisane (poule faisane) en plumes
- **03/11/2026** · paiement · Relance : FAC-2026-002424 échue
- **07/11/2026** · demande spéciale · Fêtes 2026 : réservation de volumes
- **24/11/2026** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré

Historique complet : 63 événements (20 paiement, 10 qualité, 8 appel, 7 demande spéciale, 4 avoir, 3 compliment, 3 visite, 3 prix, 3 note, 1 ouverture, 1 réclamation).

## Dossiers ouverts aujourd'hui

- **07/11/2026 — Fêtes 2026 : réservation de volumes**
  Brigitte veut réserver pour les fêtes : cuissot de chevreuil avec os et civet de chevreuil (épaule désossée en cubes) en volume pour les 23-24 et 30-31/12. Brigitte : « Je te fais confiance. »
- **24/11/2026 — Rupture : pavé de cerf (noix) sous vide non livré** (`ord_015023`)
  Pavé de cerf (noix) sous vide manquant sur la commande CMD-2026-004558. Brigitte : « Comme d'habitude. »

## Comment leur parler

- Prendre les réservations de fêtes ligne par ligne.
- Parler découpe et rendement.

## Prix & groupe

Groupes : **Bouchers-volaillers** (`bouchers`), **Grands comptes** (`grands-comptes`), **À surveiller** (`a-surveiller`).
Pas de prix négocié.

Règles de prix qui peuvent s'appliquer :
- `prl_0003` Bouchers : −4 % sur le gibier à plumes
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 14/05/2026, Sandrine (comptabilité) : Paie systématiquement en retard (3 à 5 semaines). Relancer par téléphone, Brigitte ne lit pas les mails de relance.
- 26/08/2026, Damien (commercial) : Brigitte réserve ses chapons de Bresse et ses foies gras dès novembre.
