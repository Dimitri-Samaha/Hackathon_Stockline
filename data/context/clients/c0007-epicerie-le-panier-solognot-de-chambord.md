# Épicerie Le Panier Solognot de Chambord (C0007, `cli_0007`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0007"`).

| | |
|---|---|
| Type | Grande surface (Épiceries fines et boutiques de terroir) — Place Saint-Louis, 41250 Chambord |
| Zone | Sologne & Romorantin — livré fri |
| Statut | **blocked** — client régulier |
| Commercial | Damien Leroux |
| Client depuis | 06/05/2013 (13 ans) |
| Paiement | 30 jours — mauvais payeur, compte à risque |
| Encours | 5 890,55 € TTC (plafond 3 500 €) — **2 facture échues : 3 297,59 €** |
| Tempérament | fidèle, râleur — qualité ★★★, prix ★☆☆, risque de départ faible |

## Qui ils sont

Boutique de produits de Sologne au pied du château de Chambord, vit des touristes d'avril à octobre et des cadeaux de Noël. Paie toujours tard après la saison.

## Les personnes

- **Nathalie Vasseur** — Gérante · 06 21 58 74 30
  - Comment il/elle parle : Franche, débordée, reconnaît ses retards.
  - Tics : « La saison a été moyenne, je paie tout en décembre. » · « Il me faut mes terrines pour Noël, sinon je ne vends rien. »

## Ce qu'ils achètent et comment

Commande tous les quinze jours, en général 2 jours avant entre 10h et 17h, surtout par téléphone et e-mail. Produits habituels : terrine de sanglier au poivre vert (bocal 350 g), terrine de faisan au cognac (bocal 350 g), foie gras de canard mi-cuit (lobe 500 g), magret de canard gras du Sud-Ouest, cèpe de Sologne frais, fond de gibier lié (seau 1 kg), terrine de chevreuil aux airelles (bocal 350 g), foie gras de canard cru extra déveiné.

Sur les 90 derniers jours (6 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Foie gras de canard mi-cuit (lobe 500 g) (`prd_0035`) | 66,00 pièce | 3 | 36,26 € |
| Foie gras de canard cru extra déveiné (`prd_0033`) | 21,45 kg | 2 | 51,01 € |
| Cèpe de Sologne frais (`prd_0038`) | 32,93 kg | 3 | 32,39 € |
| Fond de gibier lié (seau 1 kg) (`prd_0046`) | 46,00 pièce | 2 | 15,53 € |
| Magret de canard gras du Sud-Ouest (`prd_0036`) | 28,49 kg | 3 | 21,84 € |
| Terrine de chevreuil aux airelles (bocal 350 g) (`prd_0043`) | 49,00 pièce | 2 | 7,88 € |
| Terrine de sanglier au poivre vert (bocal 350 g) (`prd_0044`) | 41,00 pièce | 1 | 7,13 € |
| Terrine de faisan au cognac (bocal 350 g) (`prd_0045`) | 35,00 pièce | 1 | 7,72 € |

Fiche CRM : _Terrines de gibier, foie gras mi-cuit, crème de cassis._

## Ce qui les agace

- Être bloquée juste avant Noël

## Historique marquant

- **29/12/2025** · demande spéciale · Fêtes 2025 : réservation de volumes
- **24/01/2026** · prix · Tarifs 2026
- **12/02/2026** · paiement · Relance : FAC-2026-000002 échue
- **11/04/2026** · paiement · Relance : FAC-2026-000540 échue
- **11/07/2026** · paiement · Relance : FAC-2026-001384 échue
- **07/08/2026** · qualité · Qualité : foie gras de canard cru extra déveiné
- **09/08/2026** · avoir · Avoir qualité : foie gras de canard cru extra déveiné
- **14/09/2026** · paiement · Relance : FAC-2026-001988 échue
- **30/10/2026** · qualité · Qualité : terrine de chevreuil aux airelles (bocal 350 g)
- **06/11/2026** · demande spéciale · Fêtes 2026 : réservation de volumes
- **18/11/2026** · paiement · Compte bloqué pour impayés
- **23/11/2026** · échéancier · Proposition d'échéancier

Historique complet : 55 événements (12 qualité, 12 visite, 10 paiement, 8 demande spéciale, 3 compliment, 3 prix, 3 avoir, 2 appel, 1 ouverture, 1 échéancier).

## Dossiers ouverts aujourd'hui

- **06/11/2026 — Fêtes 2026 : réservation de volumes**
  Nathalie veut réserver pour les fêtes : magret de canard gras du Sud-Ouest et terrine de chevreuil aux airelles (bocal 350 g) en volume pour les 23-24 et 30-31/12. Nathalie : « La saison a été moyenne, je paie tout en décembre. »
- **18/11/2026 — Compte bloqué pour impayés** (`inv_009360`)
  2 factures échues non réglées pour 3 297,59 € TTC. Livraisons suspendues jusqu'à règlement d'au moins 50 % de l'échu et un échéancier validé.
- **23/11/2026 — Proposition d'échéancier**
  Nathalie propose de payer en 6 fois et demande la reprise des livraisons. En attente de validation par la direction.

## Comment leur parler

- Rester humain : proposer un échéancier, voir avec Sandrine.

## Prix & groupe

Groupes : **Épiceries fines** (`epiceries`), **À surveiller** (`a-surveiller`).
Prix négociés (`clientPrices`, toujours prioritaires) : terrine de faisan au cognac (bocal 350 g) 7,72 € (liste 8,20) ; foie gras de canard cru extra déveiné 50,81 € (liste 54,00) ; fond de gibier lié (seau 1 kg) 15,53 € (liste 16,50) ; foie gras de canard mi-cuit (lobe 500 g) 36,70 € (liste 39,00).

Règles de prix qui peuvent s'appliquer :
- `prl_0004` Épiceries : coût + 25 % sur les terrines
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 12/02/2026, Damien (commercial) : Demande une livraison de Noël contre un premier versement : décision de Philippe attendue.
- 05/03/2026, Damien (commercial) : Encours au-dessus du plafond, blocage le 18/11.
- 18/11/2026, Sandrine (comptabilité) : Compte BLOQUÉ pour impayés. 2 factures échues non réglées, la plus ancienne FAC-2026-002207 du 01/09/2026. Encours 5 890,55 € TTC pour un plafond de 3 500,00 €. Reprise des livraisons seulement après un règlement d'au moins 50 % de l'échu et un échéancier validé par la direction.
- 20/11/2026, Damien (commercial) : Nathalie a rappelé pour reprendre les livraisons et promet un virement. Ne rien livrer sans l'accord de la comptabilité.
