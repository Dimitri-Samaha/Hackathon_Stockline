# Prix et crédit

## Prix de vente

- Gibier sauvage : prix revus chaque lundi selon les tableaux de chasse du week-end ; perdreaux, lièvres et champignons au cours.
- Volaille fine et foie gras : tarif trimestriel ; Bresse au tarif annuel.
- Venaison d'import et surgelés : tarif mensuel.
- Minimum de commande 120 € HT (250 € HT pour Paris), sinon 18 € de frais de livraison.
- Remises : Claire, Damien et Philippe uniquement ; l'ADV ne peut rien accorder.

Ordre de résolution : prix négocié client > règle de prix (client, puis groupe) > prix liste.

## Groupes de clients

- **Gastronomie** (`gastro`) : Tables étoilées et gastronomiques : origine, zéro substitution.
- **Bistrots et auberges** (`bistrots`) : Restaurants traditionnels : civets, faisans, surgelé hors saison.
- **Hôtels de château** (`hotellerie`) : Hôtels et relais de chasse : économat, banquets.
- **Bouchers-volaillers** (`bouchers`) : Revendeurs : vitrine de gibier, fêtes.
- **Traiteurs** (`traiteurs`) : Réceptions, foie gras, fêtes.
- **Épiceries fines** (`epiceries`) : Terrines et foie gras, tourisme et fêtes.
- **Grands comptes** (`grands-comptes`) : Les plus gros chiffres d'affaires des 12 derniers mois, suivis par la direction.
- **À surveiller** (`a-surveiller`) : Retards de paiement, litiges ou compte bloqué : vérifier l'encours avant toute commande.
- **Clients perdus** (`perdus`) : Plus de commande depuis plusieurs mois (partis à la concurrence ou fermés) : à reconquérir.

## Règles de prix

- `prl_0001` Gastronomie : −3 % sur la volaille fine, du 01/01/2025
- `prl_0002` Bistrots : −5 % sur les civets surgelés, du 01/03/2025 — Pour garder le civet à la carte hors saison.
- `prl_0003` Bouchers : −4 % sur le gibier à plumes, du 01/10/2025
- `prl_0004` Épiceries : coût + 25 % sur les terrines, du 01/06/2024 — Pour tenir le prix de vente conseillé en boutique.
- `prl_0005` Volume : civet de sanglier −6 % dès 20 kg, du 01/10/2024
- `prl_0006` Fêtes 2026 : foie gras cru −5 % dès 5 kg, du 01/12/2026 au 31/12/2026 — Réservations avant le 10 décembre.
- `prl_0007` Traiteurs : −4 % sur le foie gras, du 01/01/2025
- `prl_0008` Hôtellerie : −3 % sur la venaison, du 01/10/2025

## Crédit et relances

- Plafond d'encours par client (TTC) ; au-delà, la commande passe en validation chez Sandrine.
- Relance à J+5 par mail, J+15 par téléphone, J+30 courrier ; blocage à J+45 ou au deuxième prélèvement rejeté.
- Déblocage : règlement d'au moins 50 % de l'échu et échéancier validé par Philippe.
- Épiceries saisonnières : tolérance jusqu'à fin novembre sur les factures de l'été.

## Clients à surveiller (au 24/11)

- Bistrot Le Saint-Hubert de Tours (cli_0006) : mauvais payeur, compte à risque, 13 facture échues pour 16 844,73 € TTC — **bloqué**.
- Épicerie Le Panier Solognot de Chambord (cli_0007) : mauvais payeur, compte à risque, 2 facture échues pour 3 297,59 € TTC — **bloqué**.
- La Grenouillère (cli_0024) : paie en retard (3 à 6 semaines), mais finit par payer, 2 facture échues pour 2 446,71 € TTC.
- La Volaillerie de Loiret (cli_0027) : paie en retard (3 à 6 semaines), mais finit par payer, 6 facture échues pour 17 598,33 € TTC.
- Boucherie du Marché d'Olivet (cli_0028) : paie en retard (3 à 6 semaines), mais finit par payer.
- L'Auberge du Lac de Nançay (cli_0029) : paie en retard (3 à 6 semaines), mais finit par payer, 3 facture échues pour 8 694,94 € TTC.
- La Volaillerie de La Ferté (cli_0030) : paie en retard (3 à 6 semaines), mais finit par payer, 2 facture échues pour 6 826,46 € TTC.
- Le Cheval Blanc de Paris 7e (cli_0036) : paie en retard (3 à 6 semaines), mais finit par payer.
- Maison Benoît Événements (cli_0039) : paie en retard (3 à 6 semaines), mais finit par payer.
- Les Réceptions de Mélanie (cli_0047) : mauvais payeur, compte à risque, 20 facture échues pour 21 004,13 € TTC — **bloqué**.
- Traiteur de Paris 8e (cli_0048) : paie en retard (3 à 6 semaines), mais finit par payer, 1 facture échue pour 2 032,46 € TTC.
- L'Atelier de Gwenaëlle (cli_0055) : paie en retard (3 à 6 semaines), mais finit par payer.
- Le Relais de Chasse de Vierzon (cli_0056) : paie en retard (3 à 6 semaines), mais finit par payer, 1 facture échue pour 10 335,24 € TTC.
- Restaurant Philippe Rey (cli_0061) : paie en retard (3 à 6 semaines), mais finit par payer, 4 facture échues pour 1 691,93 € TTC.
- Restaurant Dumas (cli_0065) : paie en retard (3 à 6 semaines), mais finit par payer, 1 facture échue pour 2 499,50 € TTC.
