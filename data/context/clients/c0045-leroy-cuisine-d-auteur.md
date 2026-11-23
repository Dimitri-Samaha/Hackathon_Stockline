# Leroy, cuisine d'auteur (C0045, `cli_0045`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0045"`).

| | |
|---|---|
| Type | Restaurant (Restaurants gastronomiques et tables étoilées) — 128 rue de Rennes, 75006 Paris 6e |
| Zone | Paris & Hauts-de-Seine — livré tue, thu |
| Statut | **active** — revenu après un départ à la concurrence |
| Commercial | Claire Brossier |
| Client depuis | 06/06/2022 (4 ans) |
| Paiement | 30 jours — en retard sur les factures d'été, régularise à l'automne |
| Encours | 6 470,75 € TTC (plafond 9 500 €) — **2 facture échues : 1 562,35 €** |
| Tempérament | méfiant, impulsif — qualité ★★☆, prix ★★★, risque de départ moyen |

## Qui ils sont

Table étoilée de Paris 6e, 45 couverts ; menu « chasse » d'octobre à février autour du lièvre à la royale, du perdreau et du chevreuil. Marcel Vidal veut l'origine de chaque pièce.

## Les personnes

- **Marcel Vidal** — Chef-propriétaire · 06 55 65 78 58 · marcel@leroycuisineauteur.fr
  - Comment il/elle parle : Prudent, redemande les prix deux fois, veut tout par écrit.
  - Tics : « C'est quelle date, la DLC ? » · « La dernière fois, c'était pas ce qui était prévu. »
- **Marcel Amrani** — Sous-chef · 06 24 75 41 50
  - Comment il/elle parle : Pose beaucoup de questions sur l'origine et les dates.
  - Tics : « Vous me confirmez par mail ? » · « La dernière fois, c'était pas ce qui était prévu. »
- **Julie Laurent** — Chef de partie viandes · 06 63 75 74 76
  - Comment il/elle parle : Pose beaucoup de questions sur l'origine et les dates.
  - Tics : « La dernière fois, c'était pas ce qui était prévu. » · « C'est quelle date, la DLC ? »

## Ce qu'ils achètent et comment

Commande deux fois par semaine, en général la veille entre 10h et 15h, surtout par téléphone et WhatsApp. Produits habituels : pigeonneau du Val de Loire effilé, filet de chevreuil paré (noisettes), faisane (poule faisane) en plumes, foie gras de canard cru extra déveiné, canette de Challans effilée, magret de canard gras du Sud-Ouest, faisan coq de Sologne en plumes.

Sur les 90 derniers jours (24 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Filet de chevreuil paré (noisettes) (`prd_0010`) | 50,70 kg | 10 | 59,99 € |
| Pigeonneau du Val de Loire effilé (`prd_0024`) | 192,00 pièce | 15 | 14,27 € |
| Faisan coq de Sologne en plumes (`prd_0001`) | 190,00 pièce | 7 | 14,28 € |
| Magret de canard gras du Sud-Ouest (`prd_0036`) | 96,14 kg | 13 | 21,84 € |
| Foie gras de canard cru extra déveiné (`prd_0033`) | 35,16 kg | 11 | 54,82 € |
| Canette de Challans effilée (`prd_0026`) | 133,11 kg | 9 | 14,35 € |
| Faisane (poule faisane) en plumes (`prd_0002`) | 64,00 pièce | 5 | 11,53 € |
| Faisan prêt à cuire (sous vide) (`prd_0003`) | 5,00 pièce | 1 | 16,74 € |

Fiche CRM : _Aucune substitution sans appel. Lièvre avec le sang pour la royale. Livré mar. jeu. Refuse les substitutions : appeler avant toute modification._

## Ce qui les agace

- Une livraison après 10 h
- Une biche d'import présentée comme solognote
- Une substitution sans appel

## Historique marquant

- **15/10/2025** · paiement · Relance : FAC-2025-002244 échue
- **30/12/2025** · qualité · Qualité : pigeonneau du Val de Loire effilé
- **14/03/2026** · carte · Nouvelle carte de printemps
- **26/03/2026** · risque de départ · Part chez Sologne Gibier Distribution
- **28/06/2026** · regagné · Retour du client
- **16/08/2026** · contact · Nouveau contact : Marcel Amrani
- **19/08/2026** · paiement · Relance : FAC-2026-001786 échue
- **22/09/2026** · carte · Carte d'automne
- **08/10/2026** · paiement · Relance : FAC-2026-002155 échue
- **27/10/2026** · qualité · Qualité : foie gras de canard cru extra déveiné
- **28/10/2026** · avoir · Avoir qualité : foie gras de canard cru extra déveiné
- **05/11/2026** · demande spéciale · Fêtes 2026 : réservation de volumes

Historique complet : 43 événements (7 paiement, 6 carte, 6 appel, 5 qualité, 5 visite, 3 compliment, 2 demande spéciale, 2 note, 2 avoir, 1 ouverture, 1 prix, 1 risque de départ, 1 regagné, 1 contact).

## Dossiers ouverts aujourd'hui

- **05/11/2026 — Fêtes 2026 : réservation de volumes**
  Marcel veut réserver pour les fêtes : pigeonneau du Val de Loire effilé et magret de canard gras du Sud-Ouest en volume pour les 23-24 et 30-31/12. Julie : « La dernière fois, c'était pas ce qui était prévu. »

## Comment leur parler

- Annoncer les arrivages du lundi avant tout le monde.
- Donner l'origine, la chasse, le jour de tir.

## Prix & groupe

Groupes : **Gastronomie** (`gastro`).
Prix négociés (`clientPrices`, toujours prioritaires) : pigeonneau du Val de Loire effilé 14,31 € (liste 14,80) ; faisane (poule faisane) en plumes 11,60 € (liste 12,00).

Règles de prix qui peuvent s'appliquer :
- `prl_0001` Gastronomie : −3 % sur la volaille fine
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 24/05/2025, Claire (commerciale) : Le chef veut être appelé dès que les premiers lièvres arrivent.
- 17/06/2025, Claire (commerciale) : Claire lui réserve magret de canard gras du sud-ouest chaque semaine en saison.
