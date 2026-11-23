# La Volaillerie de La Ferté (C0030, `cli_0030`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0030"`).

| | |
|---|---|
| Type | Commerce de détail (Boucheries-volailleries et charcutiers) — 109 avenue Montaigne, 75006 Paris 6e |
| Zone | Paris & Hauts-de-Seine — livré tue |
| Statut | **active** — client régulier |
| Commercial | Claire Brossier |
| Client depuis | 05/10/2007 (19 ans) |
| Paiement | 30 jours — paie en retard (3 à 6 semaines), mais finit par payer |
| Encours | 21 923,07 € TTC (plafond 35 000 €) — **2 facture échues : 6 826,46 €** |
| Tempérament | économe, négociateur, fidèle — qualité ★☆☆, prix ★★★, risque de départ faible |

## Qui ils sont

Volailler-boucher de Paris 6e, vitrine de gibier en plumes d'octobre à janvier ; prend les commandes de Noël de ses clients dès la Toussaint.

## Les personnes

- **Robert Picard** — Boucher-volailler · 06 53 25 31 01 · robert@volaillerieferte.fr
  - Comment il/elle parle : Calme, habitué, appelle à heure fixe.
  - Tics : « Tu me mets la même chose que mardi. » · « On travaille ensemble depuis le temps… »
- **Sarah Brun** — Vendeuse · 06 98 19 69 10
  - Comment il/elle parle : Commence toujours par le prix, compare avec la concurrence.
  - Tics : « Vous êtes plus cher que votre voisin, là. » · « Et si j'en prends le double ? »

## Ce qu'ils achètent et comment

Commande une fois par semaine, en général la veille entre 8h et 15h, surtout par téléphone et WhatsApp. Produits habituels : faisan coq de Sologne en plumes, faisane (poule faisane) en plumes, cuissot de chevreuil avec os, poulet de Bresse AOP effilé, pigeonneau du Val de Loire effilé, filet de chevreuil paré (noisettes), airelles au naturel (bocal 1 kg), perdreau rouge prêt à cuire.

Sur les 90 derniers jours (11 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Faisan coq de Sologne en plumes (`prd_0001`) | 326,00 pièce | 6 | 13,71 € |
| Civet de sanglier (épaule en cubes) (`prd_0015`) | 339,68 kg | 7 | 11,81 € |
| Pigeonneau du Val de Loire effilé (`prd_0024`) | 254,00 pièce | 8 | 14,76 € |
| Civet de chevreuil (épaule désossée en cubes) (`prd_0012`) | 152,53 kg | 6 | 17,36 € |
| Filet de chevreuil paré (noisettes) (`prd_0010`) | 42,58 kg | 6 | 59,99 € |
| Perdreau rouge prêt à cuire (`prd_0005`) | 190,00 pièce | 9 | 11,96 € |
| Caille fermière PAC (`prd_0025`) | 536,00 pièce | 7 | 3,90 € |
| Poulet de Bresse AOP effilé (`prd_0027`) | 100,22 kg | 6 | 19,57 € |

Fiche CRM : _Faisans en plumes pour la vitrine. Cuissots et selles entiers à découper lui-même. Livré mar. Accepte les substitutions équivalentes si on prévient._

## Ce qui les agace

- Un certificat de traçabilité manquant
- Une pièce abîmée par le tir

## Historique marquant

- **13/03/2025** · paiement · Relance : FAC-2025-000237 échue
- **08/06/2025** · paiement · Relance : FAC-2025-001121 échue
- **17/09/2025** · paiement · Relance : FAC-2025-002039 échue
- **04/12/2025** · paiement · Relance : FAC-2025-002670 échue
- **15/01/2026** · prix · Tarifs 2026
- **21/01/2026** · paiement · Relance : FAC-2025-003135 échue
- **08/03/2026** · paiement · Relance : FAC-2026-000226 échue
- **26/04/2026** · paiement · Relance : FAC-2026-000696 échue
- **09/07/2026** · paiement · Relance : FAC-2026-001326 échue
- **29/07/2026** · note · Fermeture d'été 2026
- **25/08/2026** · qualité · Qualité : airelles au naturel (bocal 1 kg)
- **24/11/2026** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré

Historique complet : 69 événements (15 paiement, 14 visite, 11 compliment, 10 appel, 7 qualité, 4 demande spéciale, 2 prix, 2 note, 1 ouverture, 1 contact, 1 avoir, 1 réclamation).

## Dossiers ouverts aujourd'hui

- **24/11/2026 — Rupture : pavé de cerf (noix) sous vide non livré** (`ord_015010`)
  Pavé de cerf (noix) sous vide manquant sur la commande CMD-2026-004545. Sarah : « Vous êtes plus cher que votre voisin, là. »

## Comment leur parler

- Parler découpe et rendement.
- Prendre les réservations de fêtes ligne par ligne.

## Prix & groupe

Groupes : **Bouchers-volaillers** (`bouchers`), **À surveiller** (`a-surveiller`).
Pas de prix négocié.

Règles de prix qui peuvent s'appliquer :
- `prl_0003` Bouchers : −4 % sur le gibier à plumes
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 23/05/2025, Claire (commerciale) : Robert réserve ses chapons de Bresse et ses foies gras dès novembre.
- 12/03/2026, Claire (commerciale) : Vitrine de gibier en plumes chaque samedi en saison.
