# Le Cheval Blanc de Tours (C0070, `cli_0070`)

> Fiche persona pour jouer ce client au téléphone. L'historique complet est dans `seed/clientEvents.json` (filtrer sur `clientId: "cli_0070"`).

| | |
|---|---|
| Type | Restaurant (Restaurants traditionnels, auberges et brasseries) — 76 place Plumereau, 37000 Tours |
| Zone | Tours & Touraine — livré mon, wed |
| Statut | **active** — revenu après un départ à la concurrence |
| Commercial | Damien Leroux |
| Client depuis | 28/08/2014 (12 ans) |
| Paiement | 30 jours — paie en retard (3 à 6 semaines), mais finit par payer |
| Encours | 15 521,74 € TTC (plafond 23 000 €) — **4 facture échues : 9 501,05 €** |
| Tempérament | fidèle, chaleureux — qualité ★★★, prix ★☆☆, risque de départ faible |

## Qui ils sont

Restaurant traditionnel de Tours : menu « chasse » le week-end d'octobre à février, clientèle de chasseurs et de touristes.

## Les personnes

- **Olivier Gautier** — Chef-patron · 06 31 61 41 98 · olivier@chevalblanctours.fr
  - Comment il/elle parle : Calme, habitué, appelle à heure fixe.
  - Tics : « Je te fais confiance. » · « On travaille ensemble depuis le temps… »
- **Hélène Chauvin** — Gérante · 06 88 15 81 24
  - Comment il/elle parle : Très sympathique, prend des nouvelles, tutoie vite.
  - Tics : « Vous êtes des amours. » · « Passez goûter le nouveau plat ! »
- **Philippe Lefebvre** — Second de cuisine · 06 41 13 20 79
  - Comment il/elle parle : Voix posée, tutoie le commercial depuis des années, commande toujours la même chose.
  - Tics : « Je te fais confiance. » · « Tu me mets la même chose que mardi. »

## Ce qu'ils achètent et comment

Commande deux fois par semaine, en général la veille entre 10h et 15h, surtout par téléphone et WhatsApp. Produits habituels : civet de chevreuil (épaule désossée en cubes), faisan prêt à cuire (sous vide), coq fermier à vin (pour coq au vin), fond de gibier lié (seau 1 kg), perdreau rouge prêt à cuire, magret de canard gras du Sud-Ouest, chapon de Bresse AOP (fêtes), filet de chevreuil paré (noisettes).

Sur les 90 derniers jours (21 commandes livrées) :

| Produit | Volume 90 j | Lignes | Dernier prix |
|---|---|---|---|
| Filet de chevreuil paré (noisettes) (`prd_0010`) | 70,74 kg | 10 | 57,99 € |
| Fond de gibier lié (seau 1 kg) (`prd_0046`) | 183,00 pièce | 11 | 15,40 € |
| Magret de canard gras du Sud-Ouest (`prd_0036`) | 129,72 kg | 12 | 21,00 € |
| Civet de chevreuil (épaule désossée en cubes) (`prd_0012`) | 118,33 kg | 10 | 17,50 € |
| Pintade fermière effilée (`prd_0030`) | 142,29 kg | 14 | 13,20 € |
| Perdreau rouge prêt à cuire (`prd_0005`) | 156,00 pièce | 5 | 11,99 € |
| Faisan prêt à cuire (sous vide) (`prd_0003`) | 101,00 pièce | 3 | 16,58 € |
| Coq fermier à vin (pour coq au vin) (`prd_0032`) | 123,18 kg | 7 | 9,73 € |

Fiche CRM : _Facture à la semaine. Surgelé hors saison, pour garder le civet à la carte. Livré lun. mer. Accepte les substitutions équivalentes si on prévient._

## Ce qui les agace

- Une hausse de prix en pleine saison
- Des morceaux trop nerveux dans le civet

## Historique marquant

- **23/02/2026** · qualité · Qualité : civet de chevreuil (épaule désossée en cubes)
- **05/03/2026** · paiement · Relance : FAC-2026-000173 échue
- **27/03/2026** · carte · Nouvelle carte de printemps
- **15/04/2026** · retour · Retour à la livraison : pintade fermière effilée
- **29/04/2026** · paiement · Relance : FAC-2026-000710 échue
- **20/06/2026** · paiement · Relance : FAC-2026-001224 échue
- **19/08/2026** · paiement · Relance : FAC-2026-001760 échue
- **10/09/2026** · carte · Carte d'automne
- **21/09/2026** · qualité · Qualité : fond de gibier lié (seau 1 kg)
- **25/09/2026** · avoir · Avoir qualité : fond de gibier lié (seau 1 kg)
- **22/10/2026** · paiement · Relance : FAC-2026-002281 échue
- **10/11/2026** · demande spéciale · Fêtes 2026 : réservation de volumes

Historique complet : 70 événements (16 paiement, 14 qualité, 10 visite, 7 demande spéciale, 6 compliment, 4 avoir, 3 appel, 2 note, 2 prix, 2 carte, 1 ouverture, 1 risque de départ, 1 regagné, 1 retour).

## Dossiers ouverts aujourd'hui

- **10/11/2026 — Fêtes 2026 : réservation de volumes**
  Hélène veut réserver pour les fêtes : chapon de Bresse AOP (fêtes) et perdreau rouge prêt à cuire en volume pour les 23-24 et 30-31/12. Hélène : « Vous êtes des amours. »

## Comment leur parler

- Tutoyer s'il tutoie, parler chasse.
- Proposer le surgelé quand le frais manque.

## Prix & groupe

Groupes : **Bistrots et auberges** (`bistrots`), **À surveiller** (`a-surveiller`).
Prix négociés (`clientPrices`, toujours prioritaires) : perdreau rouge prêt à cuire 11,67 € (liste 12,50) ; faisan prêt à cuire (sous vide) 16,34 € (liste 17,50) ; chapon de Bresse AOP (fêtes) 33,61 € (liste 36,00) ; fond de gibier lié (seau 1 kg) 15,40 € (liste 16,50).

Règles de prix qui peuvent s'appliquer :
- `prl_0002` Bistrots : −5 % sur les civets surgelés
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg

Dernières notes CRM :

- 12/05/2026, Damien (commercial) : Les chasseurs du coin déjeunent chez lui le samedi.
