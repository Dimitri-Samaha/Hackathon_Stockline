# Démo et vidéo — Le Régulateur

Le déroulé de la démo live (jury, mardi 18 h), le plan de la vidéo de 2 minutes, et quoi faire si ça dérape.
Tout part de la page **Cellule rupture** : http://localhost:5173/shortages

## Avant chaque démo (2 minutes)

1. `make demo` dans Ubuntu : remet les données à zéro et reconstruit la file d'appels. Attendre dix secondes.
2. Ouvrir http://localhost:5173/shortages dans Chrome, en plein écran. Vérifier : 2 produits en rupture, 9 appels à passer.
3. Ouvrir un appel une fois (`Appeler`), autoriser le micro, cliquer dans la page (Chrome ne joue le son qu'après un clic),
   puis revenir avec le bouton `Cellule rupture` et relancer `make demo`.
4. Ne rien enregistrer dans `apps/ai/app` pendant un appel : le service redémarre et l'appel est perdu.

## Démo live : 4 minutes, deux jurés

| Temps | Écran | Ce qu'on dit | Ce que fait le juré |
|---|---|---|---|
| 0:00 | Cellule rupture | « Il est 6 h 30. 97 kilos de pavé de cerf commandés, zéro en stock, 50 kilos confirmés pour demain. Le camion de Paris est parti à 5 h 30, celui de Sologne part à 7 h. Aujourd'hui, personne n'appelle avant 7 h. » | Regarde |
| 0:30 | Tableau du pavé de cerf | « Le moteur a déjà décidé qui reçoit quoi, et pourquoi : une raison par client. Ce n'est pas le modèle qui décide, c'est du code qu'on peut relire. » Cliquer une ligne : la fiche d'appel s'ouvre. | Lit la fiche |
| 1:00 | `Appeler Stéphane Kowalski` | « Vous êtes le fournisseur. Dites ce que vous voulez : une quantité, une date, un prix. » | Joue le fournisseur. À tester : annoncer un prix trop haut (28 €) |
| 2:00 | Retour Cellule rupture | « Le bon d'achat est enregistré, à valider par l'acheteur : l'agent ne valide rien seul. Il compte déjà : le tableau s'est recalculé, regardez qui est servi maintenant. » Ouvrir Achats, onglet « À valider », cliquer Valider. | Regarde le tableau changer |
| 2:15 | `Appeler Monique Robin` (Domaine de Sologne) | « Vous êtes une chef qui refuse toute substitution. Essayez de lui faire proposer autre chose. » | Demande du chevreuil, une remise, change d'avis |
| 3:30 | Voix, colonne de droite | « La commande de reliquat est enregistrée, à valider, la réclamation est résolue, tout est dans l'ERP. L'agent a dit à la cliente qu'elle serait prévenue : on valide en un clic (Commandes, onglet « À valider »). Et voici la latence de chaque tour. » | Lit les puces de latence |
| 3:45 | Cellule rupture | « Deux appels réglés, sept à passer. L'agent fait la file avant le départ du dernier camion. » | |

Si le jury veut autre chose : n'importe quel appel de la file marche. Les plus parlants :
La Volaillerie de Loiret (accepte un équivalent : l'agent propose le sanglier avec origine et prix),
L'Auberge du Lac de Nançay (on se tutoie), Maison Martinez (cèpes : la saison est finie, pas de substitut poussé).

## Vidéo : 2 minutes

Enregistrer l'écran et le micro en une prise (OBS, ou Win + Alt + R). Un de nous joue le client, un autre commente.

| Temps | Image | Voix off |
|---|---|---|
| 0:00 à 0:15 | Cellule rupture, vue d'ensemble | « Chez Gibiers de Sologne, une rupture est saisie à 5 h. Les camions partent à 7 h, quand le standard ouvre. En trois ans, 141 ruptures demandaient un appel avant le départ. » |
| 0:15 à 0:30 | Tableau d'attribution, une fiche d'appel ouverte | « Le Régulateur décide qui reçoit quoi, avec une raison par client, puis il appelle. D'abord le fournisseur. » |
| 0:30 à 1:00 | Appel fournisseur, en vrai | Laisser parler l'agent et le fournisseur. Montrer le prix refusé puis accepté, et le bon d'achat qui apparaît à droite. |
| 1:00 à 1:10 | Retour Cellule rupture | « Le tableau se recalcule. Maintenant, les clients, dans l'ordre des camions. » |
| 1:10 à 1:45 | Appel de Domaine de Sologne, en vrai | Laisser l'appel. La cliente demande un remplacement : l'agent refuse et propose le reliquat. Montrer la commande créée. |
| 1:45 à 2:00 | Puces de latence, puis file d'appels | « Une seconde et demie entre la fin de la phrase et le premier son. Dix scénarios rejoués à chaque changement. Chaque appel finit dans l'ERP. » |

## Si ça dérape

- **Pas de son à l'ouverture** : cliquer dans la page, puis `Rejouer l'appel`.
- **L'agent ne répond plus** : `Rejouer l'appel` (la fiche est rechargée), ou taper la phrase dans le champ en bas.
- **La file est vide ou incohérente** : `make demo`, attendre dix secondes, recharger la page.
- **Le micro est refusé** : taper les phrases du juré ; l'agent répond quand même à voix haute.
- **Latence anormale (plus de 4 s)** : c'est le proxy des clés ; le dire, et montrer la mesure de `make replay` dans DECISIONS.md.
