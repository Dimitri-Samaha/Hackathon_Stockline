# Domaine de Sologne (C0013, `cli_0013`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0013"`).

| | |
|---|---|
| Type | Hôtel (Hôtels de château et relais de chasse) — 53 place du Marché, 41300 Salbris |
| Zone | Sologne & Romorantin — livré tue |
| Statut | **active** — client régulier |
| Commercial | Claire Brossier |
| Client depuis | 13/08/2018 (8 ans) |
| Paiement | 45 jours — paie à l'échéance, sans histoire |
| Encours | 11 115,66 € TTC (plafond 14 000 €) |
| Tempérament | procédurier — qualité ★★★, prix ★★★, risque de départ moyen |

## Qui ils sont

Hôtel de château près de Salbris, restaurant gastronomique et banquets ; dîners de chasse pour les clients étrangers de novembre à janvier.

## Les personnes

- **Monique Robin** — Chef exécutif · 06 13 65 58 06
  - Comment il/elle parle : Tout passe par bon de commande et numéro de marché, très formel.
  - Tics : « Conformément au contrat… » · « Il me faut ça par écrit. »
- **Yannick Hervé** — Responsable des achats · 06 17 40 87 59 · compta@domainesologne.fr
  - Comment il/elle parle : Cite les règles, les clauses, les bons de livraison.
  - Tics : « Merci de mentionner le numéro de bon. » · « Conformément au contrat… »
- **Maxime Lévy** — Économat · 06 41 30 88 89 · compta@domainesologne.fr
  - Comment il/elle parle : Cite les règles, les clauses, les bons de livraison.
  - Tics : « Je vous renvoie au bordereau de prix. » · « Conformément au contrat… »
- **Service comptabilité** — Factures · factures@domainesologne.fr

## Ce qu'ils achètent et comment

Commande une fois par semaine, en général 2 jours avant entre 9h et 16h, surtout par e-mail et téléphone. Produits habituels : pigeonneau du Val de Loire effilé, selle de chevreuil avec os, foie gras de canard mi-cuit (lobe 500 g), filet de chevreuil paré (noisettes), cuissot de chevreuil avec os, pavé de cerf (noix) sous vide, poulet de Bresse AOP effilé, magret de canard gras du Sud-Ouest.

Sur les 90 derniers jours (10 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Selle de chevreuil avec os (`prd_0009`) | 141,22 kg | 7 | 39,96 € |
| Foie gras de canard mi-cuit (lobe 500 g) (`prd_0035`) | 119,00 pièce | 6 | 38,33 € |
| Filet de chevreuil paré (noisettes) (`prd_0010`) | 62,26 kg | 6 | 59,18 € |
| Pigeonneau du Val de Loire effilé (`prd_0024`) | 204,00 pièce | 8 | 14,76 € |
| Magret de canard gras du Sud-Ouest (`prd_0036`) | 120,15 kg | 4 | 21,73 € |
| Pintade fermière effilée (`prd_0030`) | 185,28 kg | 6 | 12,44 € |
| Civet de chevreuil (épaule désossée en cubes) (`prd_0012`) | 125,30 kg | 6 | 16,82 € |
| Cuissot de chevreuil avec os (`prd_0011`) | 57,33 kg | 3 | 23,12 € |

Fiche CRM : _Commandes par l'économat avec numéro de bon. Factures au mois. Livré mar. Refuse les substitutions : appeler avant toute modification._

## Ce qui les agace

- Une rupture un soir de banquet
- Une facture sans numéro de bon

## Historique marquant

- **16/09/2025** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré
- **28/10/2025** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré
- **11/11/2025** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré
- **15/11/2025** · demande spéciale · Fêtes 2025 : réservation de volumes
- **30/12/2025** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré
- **13/01/2026** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré
- **14/01/2026** · prix · Tarifs 2026
- **12/05/2026** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré
- **14/07/2026** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré
- **12/09/2026** · carte · Carte d'automne
- **20/10/2026** · retour · Retour à la livraison : pigeonneau du Val de Loire effilé
- **24/11/2026** · réclamation · Rupture : pavé de cerf (noix) sous vide non livré

Historique complet : 55 événements (15 réclamation, 8 qualité, 8 visite, 5 appel, 4 compliment, 3 demande spéciale, 3 prix, 2 note, 2 retour, 2 carte, 2 avoir, 1 ouverture).

## Dossiers ouverts aujourd'hui

- **24/11/2026 — Rupture : pavé de cerf (noix) sous vide non livré** (`ord_014999`)
  Pavé de cerf (noix) sous vide manquant sur la commande CMD-2026-004534. Monique refuse les substitutions : il faut le prévenir avant le départ du camion. Yannick : « Merci de mentionner le numéro de bon. »

## Comment leur parler

- Faire préciser la date et le nombre de couverts.
- Passer par l'économat.

## Prix & groupe

Groupes : **Hôtels de château** (`hotellerie`).
Prix négociés (`clientPrices`, toujours prioritaires) : poulet de Bresse AOP effilé 18,20 € (liste 19,50) ; pintade fermière effilée 12,32 € (liste 13,20) ; civet de chevreuil (épaule désossée en cubes) 16,33 € (liste 17,50) ; pavé de cerf (noix) sous vide 29,86 € (liste 32,00).

Règles de prix qui peuvent s'appliquer :
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg
- `prl_0008` Hôtellerie : −3 % sur la venaison

Dernières notes CRM :

- 02/05/2026, Claire (commerciale) : Ne veut aucune substitution sans être prévenu : si un produit manque, appeler Monique avant le départ du camion.
