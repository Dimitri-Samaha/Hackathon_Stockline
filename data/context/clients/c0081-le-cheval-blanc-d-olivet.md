# Le Cheval Blanc d'Olivet (C0081, `cli_0081`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0081"`).

| | |
|---|---|
| Type | Restaurant (Restaurants traditionnels, auberges et brasseries) — 74 rue de Bourgogne, 45160 Olivet |
| Zone | Orléans & Val d'Orléans — livré tue, wed, thu |
| Statut | **active** — client régulier |
| Commercial | Damien Leroux |
| Client depuis | 10/09/2013 (13 ans) |
| Paiement | 30 jours — paie à l'échéance, sans histoire |
| Encours | 7 508,94 € TTC (plafond 11 000 €) |
| Tempérament | économe, chaleureux — qualité ★☆☆, prix ★★★, risque de départ moyen |

## Qui ils sont

Restaurant traditionnel d'Olivet : menu « chasse » le week-end d'octobre à février, clientèle de chasseurs et de touristes.

## Les personnes

- **Wei Joly** — Chef-patron · 06 28 17 79 14 · wei@chevalblancolivet.fr
  - Comment il/elle parle : Très sympathique, prend des nouvelles, tutoie vite.
  - Tics : « Vous êtes des amours. » · « Alors, ça va chez vous ? »
- **Céline Fleury** — Gérante · 06 77 55 07 82
  - Comment il/elle parle : Commande au plus juste, petites quantités.
  - Tics : « Juste ce qu'il faut, pas plus. » · « Il y a une promo cette semaine ? »
- **Rachel Michel** — Second de cuisine · 06 59 49 76 73
  - Comment il/elle parle : Commande au plus juste, petites quantités.
  - Tics : « Juste ce qu'il faut, pas plus. » · « Vous avez des fins de lot ? »

## Ce qu'ils achètent et comment

Commande trois fois par semaine, en général la veille entre 10h et 16h, surtout par téléphone et WhatsApp. Produits habituels : civet de sanglier (épaule en cubes), civet de chevreuil (épaule désossée en cubes), coq fermier à vin (pour coq au vin), fond de gibier lié (seau 1 kg), pintade fermière effilée, poulet de Bresse AOP effilé.

Sur les 90 derniers jours (35 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Civet de sanglier (épaule en cubes) (`prd_0015`) | 293,75 kg | 20 | 12,87 € |
| Civet de chevreuil (épaule désossée en cubes) (`prd_0012`) | 173,88 kg | 11 | 18,02 € |
| Pintade fermière effilée (`prd_0030`) | 179,65 kg | 12 | 13,33 € |
| Poulet de Bresse AOP effilé (`prd_0027`) | 89,54 kg | 10 | 19,57 € |
| Fond de gibier lié (seau 1 kg) (`prd_0046`) | 100,00 pièce | 18 | 16,50 € |
| Coq fermier à vin (pour coq au vin) (`prd_0032`) | 150,02 kg | 13 | 9,73 € |
| Terrine de chevreuil aux airelles (bocal 350 g) (`prd_0043`) | 6,00 pièce | 1 | 8,40 € |

Fiche CRM : _Surgelé hors saison, pour garder le civet à la carte. Civets de sanglier et de chevreuil en cubes prêts à cuire. Livré mar. mer. jeu. Accepte les substitutions équivalentes si on prévient._

## Ce qui les agace

- Une hausse de prix en pleine saison
- Une livraison le samedi oubliée
- Des morceaux trop nerveux dans le civet

## Historique marquant

- **20/12/2023** · livraison · Livraison laissée devant la porte
- **17/01/2024** · qualité · Qualité : civet de sanglier (épaule en cubes)
- **08/03/2024** · carte · Nouvelle carte de printemps
- **29/03/2025** · carte · Nouvelle carte de printemps
- **08/07/2025** · livraison · Livraison en retard
- **20/11/2025** · qualité · Qualité : fond de gibier lié (seau 1 kg)
- **25/11/2025** · avoir · Avoir qualité : fond de gibier lié (seau 1 kg)
- **18/12/2025** · qualité · Qualité : civet de sanglier (épaule en cubes)
- **19/12/2025** · avoir · Avoir qualité : civet de sanglier (épaule en cubes)
- **09/01/2026** · prix · Tarifs 2026
- **05/11/2026** · qualité · Qualité : poulet de Bresse AOP effilé
- **13/11/2026** · demande spéciale · Fêtes 2026 : réservation de volumes

Historique complet : 46 événements (14 visite, 7 qualité, 7 appel, 4 demande spéciale, 3 compliment, 2 note, 2 prix, 2 livraison, 2 carte, 2 avoir, 1 ouverture).

## Dossiers ouverts aujourd'hui

- **05/11/2026 — Qualité : poulet de Bresse AOP effilé** (`ord_014768`, `inv_010064`)
  Céline appelle à réception : bague AOP manquante (commande CMD-2026-004303, 9,89 kg). Rachel : « Juste ce qu'il faut, pas plus. »
- **13/11/2026 — Fêtes 2026 : réservation de volumes**
  Rachel veut réserver pour les fêtes : civet de chevreuil (épaule désossée en cubes) et fond de gibier lié (seau 1 kg) en volume pour les 23-24 et 30-31/12. Rachel : « Juste ce qu'il faut, pas plus. »

## Comment leur parler

- Proposer le surgelé quand le frais manque.
- Tutoyer s'il tutoie, parler chasse.

## Prix & groupe

Groupes : **Bistrots et auberges** (`bistrots`).
Pas de prix négocié.

Règles de prix qui peuvent s'appliquer :
- `prl_0002` Bistrots : −5 % sur les civets surgelés
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 02/07/2026, Damien (commercial) : Wei met le civet de sanglier à la carte d'octobre à mars.
