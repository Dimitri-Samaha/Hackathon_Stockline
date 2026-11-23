# Les Halles d'Olivet — Volailler (C0038, `cli_0038`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0038"`).

| | |
|---|---|
| Type | Commerce de détail (Boucheries-volailleries et charcutiers) — 4 rue Voltaire, 45160 Olivet |
| Zone | Orléans & Val d'Orléans — livré thu |
| Statut | **active** — en croissance |
| Commercial | Damien Leroux |
| Client depuis | 17/06/2023 (3 ans) |
| Paiement | 30 jours — paie à l'échéance, sans histoire |
| Encours | 32 717,36 € TTC (plafond 45 000 €) |
| Tempérament | fidèle — qualité ★★★, prix ★☆☆, risque de départ faible |

## Qui ils sont

Boucherie-charcuterie d'Olivet : gibier découpé, terrines maison, volailles de Bresse pour les fêtes.

## Les personnes

- **Frédéric Huet** — Boucher-volailler · 07 40 94 93 84
  - Comment il/elle parle : Voix posée, tutoie le commercial depuis des années, commande toujours la même chose.
  - Tics : « Je te fais confiance. » · « On travaille ensemble depuis le temps… »
- **Delphine Richard** — Vendeuse · 06 60 65 59 31
  - Comment il/elle parle : Voix posée, tutoie le commercial depuis des années, commande toujours la même chose.
  - Tics : « Comme d'habitude. » · « Je te fais confiance. »

## Ce qu'ils achètent et comment

Commande une fois par semaine, en général la veille entre 9h et 15h, surtout par téléphone et WhatsApp. Produits habituels : faisan coq de Sologne en plumes, cuissot de sanglier avec os, cuissot de chevreuil avec os, poulet de Bresse AOP effilé, pigeonneau du Val de Loire effilé, canard colvert sauvage en plumes, canette de Challans effilée, filet de sanglier paré.

Sur les 90 derniers jours (12 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Civet de sanglier (épaule en cubes) (`prd_0015`) | 595,98 kg | 10 | 12,10 € |
| Pigeonneau du Val de Loire effilé (`prd_0024`) | 443,00 pièce | 11 | 14,76 € |
| Cuissot de chevreuil avec os (`prd_0011`) | 250,13 kg | 10 | 24,84 € |
| Civet de chevreuil (épaule désossée en cubes) (`prd_0012`) | 339,00 kg | 7 | 18,03 € |
| Poulet de Bresse AOP effilé (`prd_0027`) | 304,90 kg | 8 | 19,57 € |
| Civet de cerf (épaule en cubes) (`prd_0019`) | 412,42 kg | 6 | 14,17 € |
| Caille fermière PAC (`prd_0025`) | 1 367,00 pièce | 9 | 3,88 € |
| Faisan coq de Sologne en plumes (`prd_0001`) | 325,00 pièce | 6 | 13,71 € |

Fiche CRM : _Volailles de fêtes réservées avant le 10 décembre. Cuissots et selles entiers à découper lui-même. Livré jeu. Refuse les substitutions : appeler avant toute modification._

## Ce qui les agace

- Un certificat de traçabilité manquant
- Les prix de décembre annoncés trop tard

## Historique marquant

- **12/12/2024** · qualité · Qualité : cuissot de sanglier avec os
- **10/02/2025** · note · Agrandissement : plus de couverts
- **20/03/2025** · livraison · Bon de livraison erroné
- **22/05/2025** · livraison · Chaîne du froid
- **31/07/2025** · note · Fermeture d'été 2025
- **31/12/2025** · demande spéciale · Fêtes 2025 : réservation de volumes
- **10/01/2026** · prix · Tarifs 2026
- **06/08/2026** · qualité · Qualité : pigeonneau du Val de Loire effilé
- **15/10/2026** · qualité · Qualité : caille fermière PAC
- **20/10/2026** · avoir · Avoir qualité : caille fermière PAC
- **05/11/2026** · livraison · Livraison laissée devant la porte
- **12/11/2026** · demande spéciale · Fêtes 2026 : réservation de volumes

Historique complet : 38 événements (10 appel, 7 qualité, 4 visite, 3 compliment, 3 avoir, 3 livraison, 2 prix, 2 note, 2 demande spéciale, 1 ouverture, 1 réclamation).

## Dossiers ouverts aujourd'hui

- **05/11/2026 — Livraison laissée devant la porte** (`ord_014749`)
  Porte de service fermée, marchandise déposée devant l'entrée. Frédéric pas content.
- **12/11/2026 — Fêtes 2026 : réservation de volumes**
  Frédéric veut réserver pour les fêtes : poulet de Bresse AOP effilé et canette de Challans effilée en volume pour les 23-24 et 30-31/12. Frédéric : « Je te fais confiance. »

## Comment leur parler

- Prendre les réservations de fêtes ligne par ligne.
- Parler découpe et rendement.

## Prix & groupe

Groupes : **Bouchers-volaillers** (`bouchers`), **Grands comptes** (`grands-comptes`).
Pas de prix négocié.

Règles de prix qui peuvent s'appliquer :
- `prl_0003` Bouchers : −4 % sur le gibier à plumes
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 31/07/2025, Damien (commercial) : Vitrine de gibier en plumes chaque samedi en saison.
- 27/12/2025, Damien (commercial) : Frédéric réserve ses chapons de Bresse et ses foies gras dès novembre.
- 30/05/2026, Damien (commercial) : Ne veut aucune substitution sans être prévenu : si un produit manque, appeler Frédéric avant le départ du camion.
