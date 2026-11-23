# Maison Clément, épicerie fine (C0021, `cli_0021`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0021"`).

| | |
|---|---|
| Type | Grande surface (Épiceries fines et boutiques de terroir) — 26 rue Guisarde, 75008 Paris 8e |
| Zone | Paris & Hauts-de-Seine — livré tue |
| Statut | **active** — en croissance |
| Commercial | Claire Brossier |
| Client depuis | 09/09/2014 (12 ans) |
| Paiement | 30 jours — paie à l'échéance, sans histoire |
| Encours | 1 208,47 € TTC (plafond 3 000 €) |
| Tempérament | économe, bavard — qualité ★☆☆, prix ★★★, risque de départ moyen |

## Qui ils sont

Épicerie fine de Paris 8e : produits de Sologne pour les touristes de Chambord et les cadeaux de fin d'année.

## Les personnes

- **Florian Bonnet** — Gérant · 06 77 52 03 75 · florian@maisonclementepiceriefin.fr
  - Comment il/elle parle : Raconte sa vie, parle des clients, du temps, du foot.
  - Tics : « Tu sais pas ce qui m'est arrivé… » · « Et ta famille, ça va ? »

## Ce qu'ils achètent et comment

Commande tous les quinze jours, en général 2 jours avant entre 10h et 16h, surtout par téléphone et e-mail. Produits habituels : terrine de chevreuil aux airelles (bocal 350 g), terrine de sanglier au poivre vert (bocal 350 g), terrine de faisan au cognac (bocal 350 g), foie gras de canard mi-cuit (lobe 500 g), foie gras de canard cru extra déveiné, magret de canard gras du Sud-Ouest, airelles au naturel (bocal 1 kg).

Sur les 90 derniers jours (5 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Foie gras de canard cru extra déveiné (`prd_0033`) | 47,16 kg | 3 | 54,82 € |
| Magret de canard gras du Sud-Ouest (`prd_0036`) | 86,99 kg | 3 | 20,81 € |
| Airelles au naturel (bocal 1 kg) (`prd_0047`) | 125,00 pièce | 4 | 9,37 € |
| Terrine de chevreuil aux airelles (bocal 350 g) (`prd_0043`) | 122,00 pièce | 3 | 7,88 € |
| Foie gras de canard mi-cuit (lobe 500 g) (`prd_0035`) | 25,00 pièce | 1 | 37,50 € |
| Terrine de sanglier au poivre vert (bocal 350 g) (`prd_0044`) | 79,00 pièce | 2 | 7,13 € |
| Terrine de faisan au cognac (bocal 350 g) (`prd_0045`) | 33,00 pièce | 1 | 7,69 € |

Fiche CRM : _Coffrets de fêtes réservés en octobre. Terrines en bocal, DLUO longue. Livré mar. Accepte les substitutions équivalentes si on prévient._

## Ce qui les agace

- Un bocal fêlé
- Une étiquette abîmée (invendable)

## Historique marquant

- **21/01/2015** · qualité · Qualité : foie gras de canard cru extra déveiné
- **02/12/2016** · demande spéciale · Fêtes 2016 : réservation
- **10/12/2017** · demande spéciale · Fêtes 2017 : réservation
- **08/12/2020** · demande spéciale · Fêtes 2020 : réservation
- **11/04/2022** · prix · Hausse tarifaire (gazole, énergie)
- **03/06/2023** · qualité · Qualité : magret de canard gras du Sud-Ouest
- **19/11/2024** · demande spéciale · Fêtes 2024 : réservation de volumes
- **17/01/2025** · prix · Tarifs 2025
- **06/05/2025** · note · Agrandissement : plus de couverts
- **17/06/2025** · qualité · Qualité : airelles au naturel (bocal 1 kg)
- **21/01/2026** · prix · Tarifs 2026
- **17/11/2026** · livraison · Chaîne du froid

Historique complet : 29 événements (10 visite, 4 qualité, 4 demande spéciale, 4 appel, 3 prix, 1 ouverture, 1 compliment, 1 note, 1 livraison).

## Dossiers ouverts aujourd'hui

- **17/11/2026 — Chaîne du froid** (`ord_014901`)
  Marchandise tiède à réception selon Florian : groupe froid du camion en panne sur la tournée.

## Comment leur parler

- Rappeler les nouveautés de saison.
- Parler prix de vente conseillé.

## Prix & groupe

Groupes : **Épiceries fines** (`epiceries`).
Prix négociés (`clientPrices`, toujours prioritaires) : airelles au naturel (bocal 1 kg) 9,37 € (liste 9,80) ; magret de canard gras du Sud-Ouest 20,08 € (liste 21,00).

Règles de prix qui peuvent s'appliquer :
- `prl_0004` Épiceries : coût + 25 % sur les terrines
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

Aucune.
