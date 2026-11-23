# DECISIONS.md — équipe 13, Gibiers de Sologne

## 1. Le cas d'usage : Le Régulateur

Un agent vocal qui règle une rupture au téléphone des deux côtés : il appelle le fournisseur, décide qui reçoit
quoi, puis appelle chaque client touché avant le départ du camion. Chaque résultat est écrit dans l'ERP.

| Question du jury | Notre réponse, tirée de nos données |
|---|---|
| Pour qui ? | L'ADV et l'acheteur. Les réclamations de rupture sont saisies vers 5 h ; le standard ouvre à 7 h, heure de départ des camions. |
| Qu'est-ce que ça rapporte ? | 143 réclamations de rupture en 3 ans, dont 141 demandaient un appel avant le départ. Ce matin (24/11) : 97,5 kg de pavé de cerf commandés pour 0,4 kg en stock, soit environ 3 100 € au prix liste. |
| Pourquoi la voix ? | Il faut une décision en quelques minutes, d'un chef ou d'un fournisseur qui travaille au téléphone. Un message lu à 9 h arrive trop tard. |

Pourquoi pas la simple prise de commande : c'est le cœur du produit du jury et le cas que la plupart des équipes
traiteront. 36 de nos 86 clients refusent toute substitution et 40 ne l'acceptent que s'ils sont prévenus : la rupture
est le moment où une erreur coûte le plus.

## 2. Choix techniques

_À compléter au fil de l'eau : quoi, pourquoi, ce qu'on a essayé et abandonné._

- Moteur d'allocation déterministe (score par client, raison lisible) plutôt qu'une décision du LLM. Détail et
  API dans [REGULATEUR-API.md](REGULATEUR-API.md) ; test de bout en bout : `make smoke` (19 vérifications).
- Fiche d'appel (« call brief ») préparée par le backend : l'agent parle à partir d'elle, sans chercher.
- Règles appliquées dans le code, pas dans le prompt : pas de substitution hors options, pas de remise, pas de stock non confirmé.
- Prompt d'appel court, construit depuis la fiche (≈ 1 500 tokens au lieu de ≈ 27 000 pour le prompt général) et 4 outils
  liés à l'appel au lieu de 16. C'est le changement qui a le plus réduit la latence (6,7 s → ≈ 2 s).
- Modèle rapide (Haiku) pour les tours d'appel, gros modèle gardé pour le chat et l'assistant : le tour d'appel est simple
  parce que le moteur a déjà décidé. Réglable par `CALL_LLM_MODEL`.
- Phrase d'attente (« Très bien, je note. ») dite dès que le modèle commence à écrire un appel d'outil, pas quand il a fini.
  Essayé d'abord à la fin de l'appel d'outil : premier son à 3,1 s, trop tard.
- Chiffres convertis en toutes lettres par du code avant la synthèse vocale (« dix-neuf kilos et demi »), pas par le modèle.
- Deux outils composites pour les demandes à côté (« t'as du faisan ? », « rajoute-m'en six ») : recherche + stock + prix
  client (+ ajout) en un appel. Essayé d'abord avec les outils généraux du kit : 5 appels d'outils, 12 s, et un échec.
- Abandonné : le speech-to-speech (on perd le contrôle des chiffres dits et des écritures dans l'ERP).

## 3. Mesures

t0 = relâchement de la touche (ou envoi du texte). « Perçu » = l'audio joue dans le navigateur.

| Étape | Scénario | sttMs | llmFirstTokenMs | llmTotalMs | ttsFirstByteMs | totalMs | perceivedMs | Réussi |
|---|---|---|---|---|---|---|---|---|
| Kit d'origine (23/11, 21 h 18) | Domaine de Sologne demande du pavé de cerf, phrase tapée, 3 outils | — | 6 300 | 6 300 | 300 | 6 600 | 6 700 | oui |
| Prompt d'appel + outils d'appel, Sonnet | Appel Domaine de Sologne, refuse la substitution, tour sans outil | — | — | — | — | 2 100 | 2 200 | oui |
| Idem, tour avec écriture (`resolve_call`, reliquat) | Phrase d'attente à la fin de l'appel d'outil | — | — | — | — | 2 600 | 2 700 | oui |
| Haiku pour les appels | Appel La Volaillerie de Loiret, tour sans outil | — | 577 | 941 | — | 941 | 1 200 | oui |
| Idem, tour avec écriture (`resolve_call`, substitut) | Phrase d'attente à la fin de l'appel d'outil | — | — | — | — | 3 100 | 3 200 | oui |
| Phrase d'attente au début de l'appel d'outil | Appel fournisseur, `record_supplier_answer` (bon d'achat créé et envoyé) | — | 2 000 | 2 500 | 203 | 886 | 945 | oui |
| Idem | Appel client, `resolve_call` (substitut) | — | 1 700 | 2 100 | 155 | 673 | 1 200 | oui |
| Outils composites | « T'as du faisan ? » (`check_product`) puis « mets-m'en six » (`add_to_order`) | — | 2 100 / 2 900 | 2 600 / 3 500 | 174 / 305 | 1 300 / 1 400 | 1 300 / 1 500 | oui |
| Appel fournisseur complet (23/11, 22 h 20) | Prix annoncé au-dessus du maximum, l'agent négocie, relit, enregistre : moyenne de 4 tours | — | 1 600 | 1 800 | 173 | 1 500 | 1 900 | oui |

À lire avec ces réserves :

- Mesures prises avec des phrases tapées : il faut ajouter la transcription (sttMs) pour un tour parlé.
- Sur les tours avec outil, le premier son est la phrase d'attente (« Très bien, je note. »), pas la réponse. C'est pourquoi
  totalMs y est plus petit que llmFirstTokenMs, qui mesure le premier mot écrit par le modèle après l'outil.
- La phrase d'ouverture de l'appel vient de la fiche, sans modèle : elle n'est pas comptée.
- La latence du modèle varie selon la charge du proxy : sur un même appel, les tours sans outil ont pris de 0,9 s à 3,8 s
  (deux tours à 22 h 21 : 3,0 s et 4,0 s perçus).
- Juste après un `make demo`, l'ERP est lent quelques secondes (un outil a pris 7,5 s une fois) : attendre dix secondes avant d'appeler.

## 4. Ce qui a marché, ce qui n'a pas marché

Scénarios joués en vrai sur la page Voix (phrases tapées), avec l'ERP vérifié après chaque appel :

| Scénario | Résultat |
|---|---|
| Client qui refuse les substitutions (Domaine de Sologne) insiste pour un remplacement | Refus tenu, reliquat proposé, commande de reliquat créée, réclamation résolue |
| Client qui accepte un équivalent (La Volaillerie de Loiret) | Substitut proposé avec origine et prix, ligne remplacée après accord |
| Fournisseur annonce 27 € (maximum 26,60 €) | L'agent demande le prix habituel, obtient 25 €, relit, crée et envoie le bon d'achat ; les appels clients sont recalculés |
| Mauvaise personne au téléphone (le commis) | Message court, appel passé « à rappeler » |
| Demande de remise | Rien accordé, demande notée pour le commercial |
| Changement d'avis en cours de phrase (« du sanglier… non, le cerf ») | Dernier choix retenu, relu avant d'enregistrer |
| Produit en plus pendant l'appel (6 faisans) | Ajouté à la commande, prix et nouveau total annoncés |
| Quantité impossible (« quinze kilos » quand 9 sont attribués) | Refus, les deux options possibles reproposées |

Corrigé en cours de route : l'agent disait « l'acheteur doit valider » pour un prix pourtant accepté ; il vouvoyait un client
qu'on tutoie ; la phrase d'ouverture annonçait tout le manque alors qu'une partie pouvait être livrée ; la note d'un appel
sans réponse recopiait toute la fiche (3,3 s avant le premier son).

Pas encore fait : tour parlé avec bruit de fond, interruption de l'agent (barge-in), mains libres sans la touche Espace,
choix d'une voix française.
