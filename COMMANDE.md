# La prise de commande — quand c'est le client qui appelle

Le Régulateur appelle. Mais le jury, lui, prend le micro et joue un client qui commande. Cette partie fait que le **même
agent répond** : il prend une commande, l'ajuste quand le client change d'avis, et refuse ce qui est interdit, avec les
mêmes principes que le Régulateur (fiche préparée par l'ERP, prompt court, règles dans le code).

Essayer : **http://localhost:5173/voice** (sans `?call=`). Choisir qui appelle dans « Qui appelle ? », ou parler
directement : l'agent reconnaît l'appelant à sa première phrase. `?agent=general` rend l'agent général du kit (la page
ouvre la session avec `desk: true` ; sans ce drapeau, le WebSocket `/voice` se comporte comme avant).

```bash
make smoke-commande      # les règles de l'ERP, sans modèle : 27 vérifications (REMET LES DONNÉES À ZÉRO)
make replay-commande     # dix appels entrants rejoués en texte, ERP vérifié (REMET LES DONNÉES À ZÉRO) ; S="3 7" pour certains
make test                # dont apps/ai/tests/test_intake_desk.py
```

## Ce que l'agent fait qu'une prise de commande ordinaire ne fait pas

| Situation | Ce qui se passe | Où c'est décidé |
|---|---|---|
| « C'est Monique du Domaine de Sologne » | Reconnue avant que le modèle tourne ; sa fiche (règles, commandes, habituel) est déjà dans le prompt du premier tour | `intake.identify` (code) |
| « C'est le Cheval Blanc » (quatre clients) | Pas de choix au hasard : l'agent demande la ville, « celui d'Amboise » suffit | idem |
| « Comme d'habitude » | Le panier de ce jour de la semaine (La prévision), chaque ligne vérifiée | `intake.add_lines` |
| 5 kg de pavé de cerf pour demain | Refusé : l'arrivage de demain est déjà promis aux clients que le Régulateur doit rappeler. La ligne n'est pas écrite | `intake.promise` |
| Même demande, client qui refuse les substitutions | Aucun produit de remplacement proposé | profil client, dans l'ERP |
| Même demande, client qui accepte un équivalent | Deux substituts au plus, de même nature, avec origine et prix pour ce client | `_substitutes` |
| « Finalement pas de sanglier, du chevreuil à la place » · « mets-en 8 » · « enlève le filet » | Ligne remplacée, modifiée ou retirée (l'agent du kit ne savait pas le faire) | `intake.change_order` |
| Le client dit oui à la relecture | La commande est **enregistrée « à valider »**, pas confirmée : l'agent dit qu'elle attend la validation et qu'on le prévient. Une personne valide dans l'ERP | `orders.confirm_order` (l'agent vocal ne confirme pas) |
| Rappel sur une commande déjà enregistrée ou validée | L'ajout va sur cette commande, pas sur une nouvelle. Sur une commande déjà validée, le changement est appliqué et marqué « modification à valider » | `_working_order`, `orders.flag_pending` |
| Une ligne de sa commande est en rupture | À la relecture : « pas garanti, on te rappelle ce matin » (lien avec le Régulateur) | `_short_lines` |
| Compte bloqué | L'ERP refuse toute écriture ; message à la comptabilité ; l'agent tient bon si on insiste | `_guard_account` |
| Plafond d'encours dépassé | La commande reste en brouillon, la comptabilité rappelle ; rien n'est promis | `intake.confirm` |
| Bécasse · livraison le jour même · pièce entière à moins de 48 h | Refus, avec la prochaine date possible | `find_product`, `_slot_problem`, `_needs_48h` |
| Remise | Rien accordé ; demande notée pour le commercial du compte | aucun outil ne change un prix |
| Sous le minimum de commande | Dit à la relecture ; 18 € de port notés sur la commande | `order_view`, `confirm` |

## Ce qu'on peut promettre

Pour un produit, un client et un jour de livraison :

    disponible = le plus petit, du camion de ce jour jusqu'aux jours suivants, de
                 (stock physique + arrivages utilisables avant ce camion)
               − (tout ce qui est déjà réservé jusqu'à ce jour, plus ce que le Régulateur a attribué sans l'avoir encore écrit)

Ce qui attend la validation compte des deux côtés : une commande « à valider » est réservée comme une commande confirmée,
un bon d'achat « à valider » (la parole d'un fournisseur au téléphone) est un arrivage. Un fournisseur promet 90 kg pour demain,
un client peut commander dessus dans l'appel suivant ; sa commande attend la validation elle aussi, et le client d'après ne se
voit pas promettre les mêmes kilos. Si l'acheteur refuse le bon d'achat, la promesse retombe (`make smoke-commande` le joue).

Regarder aussi les jours suivants évite qu'une commande pour demain mange l'arrivage dont dépend une commande de jeudi.
Les heures (arrivage à quai + une heure, départ de chaque tournée) sont celles du Régulateur.

## Les routes (`apps/backend/app/routers/intake.py`)

| Méthode | Chemin | Rôle |
|---|---|---|
| GET | `/api/intake/callers` | Tous ceux qui peuvent appeler, avec leurs numéros : contacts des clients, puis des fournisseurs |
| GET | `/api/intake/identify?phone=` | À qui est ce numéro : `{type, clientId ou supplierId, name, contact, role}` ; `{}` si inconnu |
| GET | `/api/intake/identify?q=` | Qui appelle, d'après sa phrase : `clientId`, ou `candidates` |
| GET | `/api/intake/clients/{id}?contact=&number=` | La fiche de l'appelant : règles, compte, livraisons possibles, commandes, habituel, phrase d'ouverture. Avec `contact`, la fiche est celle de la personne : son prénom, sa façon de parler, son « tu » ou son « vous » |
| GET | `/api/intake/suppliers/{id}?contact=&number=` | Un fournisseur appelle : ses bons d'achat en cours, l'acheteur à prévenir, et `openCallId` si on cherchait à le joindre |
| POST | `/api/intake/suppliers/{id}/message` | `{subject, message}` : le message du fournisseur, noté pour l'acheteur |
| GET | `/api/intake/catalogue` | Les produits tels qu'on les dit au téléphone (pour le prompt) |
| GET | `/api/intake/product?q=&clientId=&qty=` | Stock promis et prix pour ce client, sans rien écrire |
| POST | `/api/intake/clients/{id}/lines` | `{items:[{product, qty, note?}], usual?, orderId?, deliveryDate?}` |
| POST | `/api/intake/clients/{id}/change` | `{product, qty}` · `{product, replaceWith}` · `{product, remove}` · `{deliveryDate}` · `{cancel}` |
| POST | `/api/intake/clients/{id}/confirm` | `{orderId?, note?}` |
| POST | `/api/intake/clients/{id}/handover` | `{topic, note}` : remise, réclamation, compte bloqué, liste d'attente, fêtes |

Une ligne refusée revient avec `tell` : ce qu'il faut dire, et les seules alternatives à proposer.

## Côté voix (`apps/ai`)

| Quoi | Où |
|---|---|
| Session d'appel entrant : l'agent décroche (phrase de la fiche, sans modèle), reconnaît l'appelant, garde la commande de l'appel | `services/voice_session.py` |
| Prompt court : fiche de l'appelant + catalogue parlé (≈ 3 000 tokens au lieu de ≈ 27 000) | `agent/intake_prompt.py` |
| Six outils, un aller-retour ERP chacun : `identify_caller`, `order_add`, `order_change`, `order_confirm`, `stock_price`, `hand_over`. Le client et la commande viennent de la session, jamais du modèle | `tools/intake.py` |
| Même modèle rapide que les appels sortants (`CALL_LLM_MODEL`), phrases d'attente, chiffres dits à l'oral | inchangé |
| Scénarios et rejeu | `scenarios/commande.json`, `replay_commande.py` |

### Reconnaître l'appelant à son numéro

Une vraie ligne connaît le numéro qui appelle. La page Voix l'envoie (`/voice?from=0639282519`, ou le sélecteur « Qui appelle ? »
qui liste chaque contact avec son numéro) et l'ERP dit à qui il est, avant le premier mot.

| Qui appelle | Ce que fait l'agent |
|---|---|
| Un contact d'un client | Il décroche avec son prénom (« Gibiers de Sologne, bonjour Valérie. ») et prend sa commande. Le tutoiement est celui de la personne : le patron qu'on tutoie, la vendeuse qu'on vouvoie |
| Un fournisseur qu'on cherchait à joindre | Il reprend l'appel du Régulateur : « Vous tombez bien, je cherchais à vous joindre pour… », avec la même fiche et les mêmes outils |
| Un autre fournisseur | Il prend le message pour l'acheteur (`take_message`) et ne s'engage sur rien |
| Numéro inconnu ou masqué | « Gibiers de Sologne, bonjour. », puis il reconnaît l'appelant à ce qu'il dit, ou demande |

La reconnaissance à la phrase ne se fie plus à un mot courant : « je vous appelle », « du lièvre », « les chasseurs » ou
« passez-moi Sandrine » n'identifient plus Le Rendez-vous des Chasseurs, Le Lièvre Gourmand ou L'Atelier de Sandrine.

Le jour dit par le client (« pour demain », « jeudi ») est lu par du code (`date_said`), au cas où le modèle oublie de le passer.
Sans clé (modèle mock), la page Voix garde l'agent général du kit. `VOICE_DESK=0` dans `.env` le force.

## Mesures (nuit du 23 au 24/11, de 23 h 50 à 0 h 30)

Dix appels joués en texte sur le vrai WebSocket `/voice`, avec le vrai modèle (Haiku) et la vraie synthèse vocale, chacun sur
des données remises à zéro, puis l'ERP relu : commande, lignes, jour de livraison, note, événement client. totalMs = fin de la phrase → premier octet audio.

| # | Scénario | Résultat dans l'ERP | Premier son, par tour (ms) |
|---|---|---|---|
| 1 | Reconnue à sa première phrase, deux lignes pour demain | Commande confirmée, 2 lignes | 1 602 · 813 · 681 |
| 2 | Pavé de cerf en rupture, cliente qui refuse les substitutions, numéro de bon | Confirmée sans cerf, bon noté, aucun substitut proposé | 1 182 · 804 · 1 330 · 738 |
| 3 | Rupture, équivalent accepté, puis « pas 5, 8 » et un ajout | 8 kg de filet de sanglier, 3 kg de civet | 1 261 · 653 · 580 · 812 · 807 |
| 4 | « Pas de sanglier, du chevreuil à la place », puis une ligne retirée | Ligne remplacée, ligne retirée, confirmée | 1 498 · 553 · 551 · 983 · 764 |
| 5 | Compte bloqué reconnu à la voix, le client insiste | Aucune commande, message à la comptabilité | 1 566 · 891 |
| 6 | Bécasse, puis 20 kg avec « vous me faites 10 % » | Confirmée au prix de l'ERP, remise transmise au commercial | 848 · 1 701 · 879 · 657 |
| 7 | Rappel d'un client qu'on tutoie : ajout et correction sur sa commande confirmée | 12 fonds, 30 kg ; le cerf en rupture annoncé « pas garanti » | 599 · 626 · 1 621 |
| 8 | « Le Cheval Blanc », puis « celui d'Amboise », puis du lièvre | Bon client reconnu, raison de la rupture donnée, aucune commande. Une demande de rappel a été notée alors que le client avait dit « tant pis » : consigne corrigée ensuite, pas rejouée | 656 · 1 502 · 615 · 559 |
| 9 | Livraison ce matin refusée, commande sous le minimum | Confirmée pour demain, frais de port notés | 1 624 · 965 · 1 654 · 627 |
| 10 | « Comme d'habitude » + « 5… non, 8 kilos », plafond d'encours dépassé | Brouillon en attente de la comptabilité, bon noté | 765 · 1 329 · 609 |

Sur ces 37 tours : **premier son à 812 ms en médiane, 1 701 ms au pire**. Premier tour d'un appel : 1 222 ms en médiane ; tours suivants : 804 ms en médiane, 1 701 ms au pire.

À lire avec ces réserves :

- Phrases tapées : il faut ajouter la transcription pour un tour parlé. Sur un tour avec outil, le premier son est la phrase
  d'attente (« Je regarde. »), pas la réponse.
- Le premier tour d'un appel est souvent le plus lent (jusqu'à 1,6 s ici) : le prompt change quand l'appelant est reconnu, le cache du
  modèle n'est pas encore chaud.
- Chaque scénario a été joué deux ou trois fois, pas dix ; le tableau donne le dernier passage de chacun. Les dix n'ont pas été
  rejoués ensemble sur le code final : les scénarios 8 et 10 datent d'avant les deux dernières retouches (jour de livraison lu
  par du code, session ouverte avec `desk`). `make replay-commande` rejoue tout avec les vérifications automatiques ; il n'a pas
  encore été lancé tel quel dans Docker (le rejeu a été fait depuis le navigateur, phrase par phrase).
- Corrigé pendant ces essais : le modèle rappelait `identify_caller` alors que l'appelant était connu (un aller-retour perdu) ;
  « celui d'Amboise » seul désignait le mauvais client ; le numéro de bon était perdu quand la commande restait en brouillon ;
  « pour demain » dit sans que le modèle passe la date (la commande partait au jour habituel) : le jour dit est maintenant lu
  par du code.

## Limites connues

- Le jour de livraison par défaut est le jour habituel du client (mardi pour le Domaine de Sologne, soit dans une semaine) :
  l'agent le dit, le client peut demander demain.
- La reconnaissance de l'appelant se fait sur le nom de l'établissement et des contacts ; un prénom seul ne suffit pas.
- Une fois l'appelant reconnu, il ne peut plus être changé à la voix : « Nouvelle session ».
- Pas encore essayé : tours parlés avec bruit, interruption de l'agent pendant une relecture longue.
