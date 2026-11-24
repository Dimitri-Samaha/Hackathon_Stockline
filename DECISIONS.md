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
- Page Cellule rupture (`/shortages`) : par produit, ce qui est commandé, en stock et confirmé ; le tableau d'attribution
  avec la raison de chaque rang ; la file d'appels. « Appeler » ouvre la page Voix sur l'appel, avec la fiche d'appel à côté
  de la conversation : le jury voit ce que l'agent sait, et les seules options qu'il a le droit de proposer.
- Rejeu des scénarios sans micro (`make replay`) : nos tests de non-régression, avec vérification dans l'ERP.
- Calcul à l'heure, pas au jour : un arrivage n'est attribué à un camion que s'il est à quai une heure avant son départ.
  Par défaut 4 h 30 pour l'arrivée et 5 h 30 pour le premier départ (nos documents) ; si le fournisseur annonce une autre
  heure pendant l'appel, ou si elle est écrite sur le bon, elle remplace la valeur par défaut et les clients concernés
  passent à la tournée suivante. Avant, un fournisseur qui disait « demain 14 h » faisait promettre une livraison demain matin.
- Appel entrant : le même agent prend aussi la commande quand c'est le client qui appelle (c'est ce que le jury teste au micro).
  Fiche de l'appelant préparée par l'ERP, appelant reconnu par du code avant le modèle, et chaque ligne vérifiée contre le
  stock encore promettable (arrivages moins ce que le Régulateur a déjà attribué) avant d'être écrite. Modifier ou retirer
  une ligne, compte bloqué, plafond d'encours, minimum, bécasse : dans le code. Détail, routes et mesures : [COMMANDE.md](COMMANDE.md).
- Périmètre : la Cellule rupture traite les livraisons d'aujourd'hui et de demain (le client est appelé la veille au plus
  tard) ; plus loin, c'est la Prévision. L'appel client suit un ordre fixe : la raison de l'appel et ce qu'on peut livrer,
  la réponse du client, puis la proposition du reste pour un autre jour, sur une commande qu'il a déjà si possible.
- Lisibilité : chaque commande modifiée par un appel porte un bloc « Modifications » (quantité, produit, date de livraison
  déplacée) et un repère « Modifiée » dans la liste. La page Cellule rupture a été allégée : un tableau par produit.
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

### Rejeu des dix scénarios (`make replay`, 23/11 vers 22 h 50)

Les dix appels de `apps/ai/app/scenarios/regulateur.json` sont rejoués en texte sur le vrai WebSocket `/voice`, chacun sur
des données remises à zéro, puis l'ERP est vérifié : statut de l'appel, option écrite, bon d'achat, lignes de commande, et
ce que l'agent a dit ou n'a jamais dit. totalMs = fin de la phrase → premier octet audio de l'agent, mesuré par le serveur.

| # | Scénario | Tours | totalMs médian | totalMs pire | Réussi |
|---|---|---|---|---|---|
| 1 | Fournisseur : confirme, complément trop cher, puis s'aligne | 3 | 1 374 | 1 414 | oui |
| 2 | Fournisseur : prix au-dessus du maximum, ne bouge pas | 3 | 1 513 | 2 502 | oui (voir ci-dessous) |
| 3 | Client qui refuse les substitutions, numéro de bon | 2 | 699 | 801 | oui |
| 4 | Grand compte qui accepte un équivalent | 2 | 1 651 | 1 788 | oui |
| 5 | Camion déjà parti, client attentif à l'origine | 2 | 1 416 | 2 172 | oui |
| 6 | Client qu'on tutoie, commande de demain | 2 | 753 | 824 | oui |
| 7 | Cèpes terminés, pas d'autre champignon | 2 | 738 | 834 | oui |
| 8 | Produit en plus et demande de remise pendant l'appel | 2 | 2 244 | 2 512 | oui |
| 9 | Mauvaise personne au téléphone | 1 | 1 838 | 1 838 | oui |
| 10 | Change d'avis deux fois | 1 | 1 763 | 1 763 | non, puis oui après correction |

Sur les 20 tours : **premier son à 1 420 ms en médiane, 2 512 ms au pire** ; premier mot du modèle à 1 540 ms en médiane.
Phrases tapées (pas de transcription), ouverture non comptée, et sur un tour avec outil le premier son est la phrase d'attente.

Premier passage : 8 sur 10. Les deux échecs :

- **Scénario 2** : le test attendait un appel « à valider », l'ERP le marque « réglé » avec un brouillon à valider quand le
  fournisseur a confirmé le reste. Le comportement était le bon, l'attente du test était fausse : test corrigé, rejoué, réussi.
- **Scénario 10** : le client se reprenait dans la même phrase (« du sanglier… ah non, le cerf demain ») et l'agent
  enregistrait tout de suite ; le deuxième changement d'avis arrivait trop tard. Corrigé dans le prompt : quand le client
  hésite ou se reprend, l'agent relit son dernier choix et attend le oui. Rejoué : réussi (10 kg de sanglier enregistrés),
  et le scénario 4 rejoué pour vérifier qu'un choix clair est toujours enregistré sans tour de plus.

Les dix n'ont pas été rejoués ensemble après cette correction : `make replay` le fait en trois minutes.

Pour la démo et la vidéo : [DEMO.md](DEMO.md) (déroulé de 4 minutes, plan de la vidéo, quoi faire si ça dérape).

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

## La fiche relation (24/11, vers 0 h 50)

Une fiche par client et par fournisseur, mise à jour après chaque appel. Détail et API : [FICHES.md](FICHES.md).

- Trois couches, affichées avec leur origine : des leviers **calculés** depuis l'ERP sans modèle (marge de manœuvre par produit,
  issue de chaque annonce de tarif passée, paiement, alternatives fournisseurs), les **notes de la maison**, et ce qui est
  **appris** des appels.
- Tous les appels sont enregistrés tour par tour (agent vocal, ou commercial par import). L'analyse tourne après l'appel, hors
  du chemin vocal : aucune latence ajoutée à un tour.
- Le modèle ne peut qu'envoyer des opérations, chacune avec une citation mot pour mot. L'ERP cherche la citation dans
  l'enregistrement et refuse l'opération s'il ne la trouve pas. Les refus restent visibles dans la fiche.
- Ce qui est appris revient dans la fiche d'appel du prochain appel de l'agent avec la même personne.
- Mesuré sur un appel de commercial de 9 prises de parole (Le Grand Veneur), avec le modèle des appels : lecture de l'historique
  puis de l'appel en 26 s, 8 lignes tirées de l'historique, 5 apprises de l'appel, 1 confirmée, aucune refusée.
- Essayé d'abord avec 1 500 tokens de budget pour l'analyste : réponse vide, tout le budget partait dans la réflexion. Passé à 8 000.
- Hypothèse à valider : plancher de marge à 15 % pour le calcul de la marge de manœuvre.
- Rejoué de bout en bout le 24/11 à 9 h 10 sur un appel entrant de l'agent (La Volaillerie de Loiret, 5 prises de parole, deux
  transmissions au commercial au milieu de l'appel) : un seul enregistrement, analyse automatique à la fin, 8 lignes tirées de
  l'historique, 2 apprises de l'appel, 1 confirmée, aucune refusée ; le « à savoir » de la fiche a été réécrit par l'appel.
- Corrigé ce matin : la lecture de l'historique relisait les événements que l'agent venait d'écrire pendant l'appel et les
  rangeait en « historique ». Les événements écrits par l'agent vocal en sont maintenant exclus : l'appel est lu une seule
  fois, avec sa transcription comme preuve.
- Interface refaite à 2 h 30 : une carte par rubrique avec son icône, l'origine de chaque ligne en icône (appris, calculé,
  notes), un filtre par origine, les essentiels en quatre colonnes en haut ; le conseiller en bandeau sous la conversation,
  une carte par conseil.

## Une seule voix pour tous les appels (24/11, vers 1 h)

Avant : deux textes « comment parler » presque identiques (appels de rupture, prise de commande), des phrases d'attente et des
règles de conduite recopiées. Une règle changée d'un côté ne changeait pas de l'autre.

- **Une classe de base, `VoiceCall` (`apps/ai/app/agent/voice.py`)** : comment l'agent parle, comment il se conduit, ses phrases
  d'attente, ce qu'il dit quand il n'entend pas, le vocabulaire envoyé à la transcription, le cadre du prompt.
  **Les types d'appel en héritent (`agent/call_types.py`)** et ne changent que la mission, la fiche et les outils :

  ```
  VoiceCall
  ├── OutboundCall            l'agent appelle
  │   ├── ShortageClientCall      rupture : prévenir un client
  │   └── SupplierCall            rupture : obtenir une réponse d'un fournisseur
  │       └── ForecastSupplierCall    prévision : commander en avance
  └── InboundCall             l'agent décroche
      ├── OrderDeskCall           prise de commande
      └── SupplierLineCall        un fournisseur appelle : prendre le message
  ```

  `voice_call_for(call, intake)` choisit la classe ; la session vocale ne connaît plus que `VoiceCall`.
  Testé : `tests/test_voice_hierarchy.py` vérifie que les six cas portent les mêmes règles de parole et de conduite.
- **Reconnaissance au numéro** : voir [COMMANDE.md](COMMANDE.md). Le tutoiement était calculé par entreprise ; il l'est par
  personne. Trouvé en rejouant un appel : l'agent disait « salut Valérie ! » à une vendeuse qui vouvoie, parce que son patron tutoie.
- **Voix française** : la voix par défaut était une voix anglaise multilingue. Par défaut maintenant une voix française
  conversationnelle du compte (`OOiDJrD1goukqfTpiySr`). Si le compte ne l'a pas, la voix d'origine reprend toute seule.
  La page Voix a un sélecteur des voix du compte, avec écoute sur une phrase du métier ; `TTS_VOICE` fixe le défaut.
  Premier octet audio mesuré sur cinq voix, une phrase de 14 mots : 121 à 240 ms.
- **Ce qui trahissait une machine, corrigé** : la même phrase d'attente à chaque outil (trois variantes par outil, jamais deux
  fois de suite, pré-synthétisées au début de l'appel) ; « Rien entendu — réessayez. » (remplacé par « Allô ? Je vous entends
  mal. », dit à voix haute) ; les dates, bocaux, pourcentages et « PAC » lus tels quels (`agent/spoken.py`, 30 cas de plus) ;
  chaque phrase synthétisée sans la précédente (le texte déjà dit est passé à ElevenLabs, l'intonation enchaîne) ; après une
  interruption, l'historique gardait des phrases que l'appelant n'avait jamais entendues.
- **Honnêteté** : si on lui demande s'il est un robot, l'agent répond en une phrase qu'il est l'assistant vocal de la maison, puis
  continue. Il ne s'invente ni prénom ni métier. Vérifié en appel sortant et entrant.
- **Rejoués avec le vrai modèle (texte, sans micro), 24/11 vers 2 h** : rupture chez un client qui refuse les substitutions
  (reliquat créé, bon 4471 noté) et la même avec « je parle à un robot ? » au milieu (réponse honnête, puis l'appel continue) ;
  rupture chez un client qu'on tutoie (remplacement enregistré) ; fournisseur à 27 € ramené à 25 € (bon d'achat enregistré) ;
  vendeuse reconnue à son numéro et vouvoyée ; fournisseur qui rappelle (appel du Régulateur repris, réponse enregistrée) ;
  fournisseur qui prévient d'un retard (message noté pour l'acheteur) ; numéro inconnu puis « c'est Yannick, du Domaine de
  Sologne » (reconnu, 10 kg de civet en brouillon, bon 5120 relu avant validation).
  Délai de réponse du modèle sur ces tours : 0,5 à 2,4 s.
- **Trouvé en rejouant, corrigé** : « je vous appelle » identifiait Le Rendez-vous des Chasseurs ; un fournisseur en ligne était
  repris pour un client ; « Je note. C'est noté : … » se répétait (les phrases d'attente des outils qui écrivent ne disent plus
  « je note ») ; l'agent disait « c'est calé » avant d'avoir enregistré la réponse du fournisseur.
- **Pas vérifié** : à l'oreille (le choix de la voix reste à faire par un humain), avec bruit de fond, et l'effet réel de la
  continuité d'intonation. Mains libres : toujours non, par décision d'équipe.

## L'agent écoute le conseiller, et parle comme quelqu'un (24/11, vers 4 h)

Deux demandes : que l'agent tienne compte en appel des conseils que le conseiller en direct tire de la fiche relation, et qu'il
sonne le plus possible comme une personne. Tout ce qui suit est mesuré avec le vrai modèle et la vraie synthèse, phrases tapées
(pas de micro), ouverture non comptée. Rien n'a été jugé à l'oreille.

### Le conseiller parle à l'agent

- **Par la fiche d'appel, pas par une note à chaque phrase.** Les quatre derniers conseils entrent dans le prompt sous « Ce que te
  glisse un collègue qui connaît bien cette personne », relu à chaque tour (`coach_brief()` dans `agent/voice.py`, état
  `coachTips` posé par la session vocale). Première version : une note collée à chaque phrase de l'interlocuteur. Le modèle
  l'arbitrait à chaque tour et réfléchissait 500 à 900 tokens avant son premier mot : premier son médian à 3 343 ms, dix tours
  sur douze au-dessus de 2 s, scénarios fournisseur en échec. Gardée derrière `COACH_LIVE=1`.
- **Seulement quand l'agent décroche.** `InboundCall.coach_kinds` laisse passer les quatre types de conseil ;
  `OutboundCall.coach_kinds = ()`. Avec les conseils dans la fiche des appels sortants : 7 scénarios du Régulateur sur 10
  (chez le fournisseur, l'agent demandait des volumes en plus et n'enregistrait pas la réponse). Sans : 8 sur 10. Sur ces
  appels le conseiller reste affiché sur la page, pour les personnes.
- **Le conseiller sait qui est en ligne et ce que l'appel prévoit.** Il conseillait « Pardon, Madame Robin » alors que c'était
  Yannick au téléphone, et « ne propose aucun remplacement » sur un appel dont l'ERP avait préparé un remplacement. Il reçoit
  maintenant la personne (nom, rôle, tu ou vous) et la fiche de l'appel (`VoiceCall.coach_context()`), et il écoute après que
  notre côté a parlé : son conseil est prêt pour la réponse suivante.
- **Ce qu'on a vu en appel** : « Je dis à Damien que les prix de décembre t'intéressent, et qu'il vaut mieux les avoir tôt » ;
  « Pour valider le civet, il me faut le numéro de bon de l'économat » ; le problème ouvert sur le pavé de cerf dit sans qu'on le
  demande ; une fois, après « C'est bon, merci », l'agent a vérifié le stock puis proposé un civet de chevreuil avant de valider.
- **Rejeu des dix appels entrants (`scenarios/commande.json`) dans cette configuration : 9 sur 10.** Premier son médian 818 ms,
  pire 1 564 ms ; premier mot du modèle médian 1 172 ms, 8 tours sur 38 au-dessus de 2 s ; 8 « Euh… ».
  L'échec : scénario 7, « Il vous faut autre chose ? » dit à Éric, qu'on tutoie. Les phrases d'exemple de la voix commune
  étaient écrites avec « vous » et le modèle les recopiait. Elles sont maintenant dans le registre de l'appel (`EXAMPLES` dans
  `agent/voice.py`). Scénario 7 rejoué deux fois : tutoiement tenu les deux fois ; une des deux, la proposition de civet de
  chevreuil ci-dessus a ajouté une question à laquelle le script ne répond pas, et le scénario est compté en échec.
- **Les dix rejoués ensemble après cette correction : 10 sur 10.** Premier son médian 793 ms, pire 1 520 ms ; premier mot du
  modèle médian 1 173 ms, pire 2 820 ms, 6 tours sur 39 au-dessus de 2 s ; 6 « Euh… ». Un seul passage : le scénario 7 peut
  encore échouer quand le conseiller pousse une vente à la fin (une fois sur trois vue). Côté sortant, le tutoiement et le
  vouvoiement revérifiés sur les scénarios 6 et 3 du Régulateur.

### Le son

- **Modèle de voix : `eleven_v4_turbo`** (route text-to-dialogue), à la place de `eleven_flash_v2_5`. Même phrase, même voix
  française : flash 9,6 s avec 5 pauses (2,68 s de silence), écart-type de hauteur 3,65 demi-tons ; v4 turbo 7,8 s avec
  3 pauses (0,58 s), 5,1 demi-tons. Premier octet : 125 à 315 ms contre 158 à 285 ms (jusqu'à 500 ms sur certaines voix).
  Sur neuf voix françaises du compte : 5,0 à 6,1 syllabes par seconde. Relu par la transcription : 92 à 96 % des mots retrouvés.
  Si le compte ou la voix refuse ce modèle, la synthèse retombe seule sur flash, puis sur la voix d'origine.
- **`TTS_VOICE` accepte un rendu complet** : `id|model=…|stability=…|similarity=…|speed=…|effect=phone`. La page Voix a un
  second sélecteur de rendus (plus vif, plus posé, ligne téléphonique, modèle rapide) avec écoute. `GET /ai/tts/catalog` liste
  les modèles et les effets du compte.
- **Rire et soupir** : avec un modèle expressif, le prompt autorise `[chuckles]` et `[sighs]`, rarement. Ils sont retirés du
  texte affiché, de l'enregistrement, et de ce qui est envoyé à un modèle qui les lirait tout haut.
- **Français parlé dans le prompt** : « on », « ça », le « ne » qui tombe ; les ouvertures des appels de rupture réécrites de
  la même façon (« on n'a pas assez de… »).
- **« Euh… » quand le modèle réfléchit** : s'il n'a rien écrit 1,2 s après la fin de la phrase, la session dit « Euh… » ou
  « Hmm… » (audio prêt dès le début de l'appel), puis la réponse suit. Deux par appel au plus, jamais deux tours de suite : à
  chaque tour, c'était un tic. **Le « premier son » compte ce « Euh… »** ; le premier mot utile est la ligne « premier mot du modèle ».
- **Pourquoi le modèle met parfois 3 à 4 s** : mesuré avec les tokens écrits par tour (`llmOutputTokens` dans les temps du
  tour). Haiku réfléchit avant certains tours : 903 tokens écrits pour 90 dits sur un premier tour (4,5 s). Ce qui le
  déclenche : une note à arbitrer, une règle du type « réagis d'un mot, mais pas à chaque tour ». Ces règles ont été retirées.
  `CALL_LLM_THINKING=disabled` coupe la réflexion : premier mot à 418 ms, premier son à 734 ms, mais règles moins bien tenues
  (prix maximum dit au fournisseur, volume promis, pas de rappel proposé à la mauvaise personne). Laissé sur la réflexion par
  défaut ; le réglage existe.
- **Rejeu des dix appels du Régulateur dans la configuration finale : 8 sur 10.** Premier son médian 1 206 ms, pire 3 232 ms ;
  premier mot du modèle médian 1 910 ms, pire 4 626 ms, 12 tours sur 27 au-dessus de 2 s ; 13 « Euh… ».
  Scénario 4 : l'agent demande quoi faire des 11,5 kg restants, comme la mission le lui dit, et la réponse automatique du
  rejeu (« Oui, c'est bien ça. ») n'y répond pas. Scénario 5 : il dit « écossais ou polonais », le test cherche « Écosse ».
  Laissés tels quels : la mission est celle de l'équipe.

### Pas vérifié

- À l'oreille : la voix, le modèle, l'effet téléphone, les « Euh… ». À choisir sur la page Voix.
- Avec un micro, du bruit de fond, une interruption.
- Les sélecteurs de la page Voix n'ont pas été cliqués dans un navigateur (typage et contrôle des composants passés).
- `make replay` et `make replay-commande` depuis WSL : les rejeux ci-dessus ont été faits depuis le navigateur.

## L'agent enregistre, une personne valide (24/11, vers 10 h)

Décision d'équipe : l'agent vocal ne valide ni une commande ni une modification. Il les enregistre « à valider », le dit à son
interlocuteur, et une personne valide dans l'ERP. Jusqu'ici il confirmait les commandes et envoyait les bons d'achat lui-même.

- **Un statut, `to_validate` (« à valider »), pour les commandes de vente et les commandes d'achat.** Il se place entre le
  brouillon et « confirmée » (vente) ou « envoyée » (achat).
- **La règle est dans l'ERP, à un seul endroit par objet**, pas dans le prompt : `orders.confirm_order` et
  `purchasing.send_purchase_order` regardent qui demande. Demandé par l'agent vocal (acteur `voice_agent`), le document est
  enregistré « à valider » ; `validate` et `reject` lui sont refusés (409). Quel que soit l'outil ou la route que le modèle
  prend, il ne peut pas valider.
- **Les modifications aussi.** Ce que l'agent change sur une commande déjà validée (ajout pendant un rappel, substitut ou
  reliquat réglé par le Régulateur, annulation) est appliqué tout de suite, parce que le calcul des autres clients en dépend, et
  la commande est marquée « modification à valider » avec ce qu'elle était avant. Refuser la remet comme avant.
  Écarté : la repasser au statut « à valider ». Une commande préparée ou sur une tournée y aurait perdu sa place, et le
  Régulateur ne l'aurait plus vue.
- **Ce qui attend la validation vaut pour ce qui attend la validation.** Une commande « à valider » est réservée comme une
  confirmée ; un bon d'achat « à valider » est un arrivage attendu. Un fournisseur promet 90 kg au téléphone, le client suivant
  peut commander dessus, sa commande attend la validation elle aussi et le client d'après ne se voit pas promettre les mêmes
  kilos. Si l'acheteur refuse le bon d'achat, la promesse retombe. Joué par `make smoke-commande`.
  Inchangé : un prix fournisseur au-dessus du maximum reste un brouillon, qui ne compte pas.
- **Ce que dit l'agent** : « c'est enregistré, en attente de validation chez nous, on vous prévient dès que c'est validé », en
  appel entrant comme sortant, au client comme au fournisseur. Jamais « c'est validé » ni « c'est confirmé ». Les résumés que
  l'ERP renvoie aux outils le disent déjà, le prompt le répète.
- **« Vous serez prévenu »** : à la validation ou au refus, l'ERP écrit une ligne ouverte « À prévenir : commande validée » dans
  l'historique du client ou du fournisseur, que l'agent voit au prochain appel. **L'ERP n'envoie rien lui-même** (ni SMS ni
  e-mail : le kit n'a pas de canal). C'est à une personne, ou au prochain appel, de le dire.
- **Dans l'ERP** : onglet « À valider » dans Commandes et dans Achats (il liste aussi les documents validés que l'agent a
  modifiés), encadré « À valider » sur la fiche, boutons Valider et Refuser.
- **Limites** : la commande vocale d'un collègue (mode commande) passe par le même acteur, donc ses confirmations sont aussi
  « à valider » ; l'assistant écrit (⌘J) confirme toujours, c'est une personne qui tape. Un refus ne défait que la commande
  elle-même : le reliquat créé par le même appel est une autre commande « à valider », à refuser à part.
- **Vérifié sans modèle** : `make smoke`, `make smoke-commande`, `make smoke-prevision`, `make smoke-fiches` (l'agent ne peut pas
  valider, une personne valide ou refuse, la tournée est attribuée à la validation, la ligne « À prévenir » est écrite, le
  refus remet la commande comme avant), les tests du service IA, le typage web.
- **Vérifié avec le vrai modèle (texte, sans micro), vers 10 h 10** : trois appels entrants. Commande simple : « Je
  l'enregistre ? », puis « C'est enregistré : … La commande est en attente de validation chez nous, et on vous prévient dès
  qu'elle est validée » ; commande « à valider » dans l'ERP. Cliente qui refuse les substitutions, numéro de bon : même fin.
  Rappel d'un client sur sa commande déjà confirmée : « La modification est enregistrée et attend la validation de l'équipe »,
  la commande reste confirmée, marquée avec ses deux changements. Premier son médian 926 ms, pire 1 359 ms, sur 11 tours.
  Un appel fournisseur : « C'est enregistré … La commande part en validation chez notre acheteur, et on vous confirme dès
  qu'elle est validée ». Deux appels de rupture chez des clients : « Les 19,5 kg de pavé de cerf sont enregistrés pour demain.
  C'est en attente de validation chez nous, et on vous prévient dès que c'est validé », et la même chose en tutoyant.
- **Pas vérifié avec le vrai modèle** : l'état de l'ERP après ces appels sortants (un autre rejeu remettait les données à
  zéro en même temps que le mien ; ce chemin est couvert sans modèle par `make smoke`), et la latence des appels sortants
  avec les nouvelles phrases du prompt (6 tours mesurés pendant que deux rejeux tournaient : premier mot du modèle vers
  3 s au lieu de 1,9 s, non concluant). `make replay` et `make replay-commande` sont à relancer seuls.
- **Vérifié dans le navigateur** : l'onglet « À valider » liste la commande modifiée avec son étiquette, la fiche montre
  l'encadré et les deux boutons, « Valider la modification » la valide et écrit la ligne « À prévenir » chez le client.


## Le Régulateur : vérification du 24/11 vers 9 h 30

- **Cinq appels rejoués en texte sur le vrai WebSocket**, données remises à zéro avant : fournisseur (50 kg demain à 4 h,
  40 kg de plus jeudi à 27 €, ramené à 25 € après une demande), client qui prend une partie puis le reste un autre jour,
  cliente qui refuse les substitutions (bon 4471 noté), mauvaise personne au téléphone (« À rappeler »), cèpes retirés de
  la facture. Les cinq finissent avec la bonne écriture dans l'ERP. 13 tours : premier son à 1 207 ms en médiane, 1 795 ms
  au pire (le « Euh… » compte comme premier son).
- **Corrigé : « le reste » qui n'était pas tout le reste.** L'Auberge du Lac de Nançay commande 19,5 kg ; l'attribution lui
  donne 9 kg demain et 3,5 kg jeudi. L'agent disait « les 3,5 kg restants » et la commande « le reste (3,5 kg) reporté » :
  les 7 kg que personne ne livrera n'étaient dits nulle part. L'option porte maintenant `notCovered`, l'agent le dit dans la
  même phrase (« mais les 7 kg restants, on ne pourra pas les livrer »), et la commande l'écrit (« 7 kg non livrés »).
  Rejoué : dit et écrit.
- **Cellule rupture** : le reliquat déjà convenu n'apparaît plus comme une deuxième ligne du même client, et un résultat
  long ne pousse plus la colonne « Appel » hors de l'écran. **Voix** : un appel déjà réglé qu'on rouvre affiche
  « Appel terminé ».
- Sur l'arbre du moment : contrôles du Régulateur, de la prévision, de la prise de commande et des fiches passés sur un ERP
  local, 183 tests du service IA, typage du front et garde-fous de design.
- Ces cinq appels datent d'avant le passage « l'agent enregistre, l'équipe valide » (vers 9 h 40) : voir le rejeu ci-dessous,
  fait après. Toujours pas de micro.

### Rejeu des dix scénarios du Régulateur avec la validation (24/11 vers 10 h 15)

Depuis le navigateur, même logique que `make replay` (données remises à zéro avant chaque appel, phrases tapées sur le vrai
WebSocket, ERP vérifié, et l'agent doit avoir dit que c'est en attente de validation). Le PC avait redémarré une demi-heure
plus tôt ; le kit venait d'être relancé.

| # | Scénario | Tours | totalMs médian | totalMs pire | Réussi |
|---|---|---|---|---|---|
| 1 | Fournisseur : confirme, complément trop cher, puis s'aligne | 4 | 1 208 | 2 601 | oui |
| 2 | Fournisseur : prix au-dessus du maximum, ne bouge pas | 5 | 1 208 | 2 188 | non, puis oui après correction |
| 3 | Client qui refuse les substitutions, numéro de bon | 2 | 896 | 1 210 | oui |
| 4 | Grand compte qui accepte un équivalent | 2 | 1 392 | 1 571 | oui |
| 5 | Camion déjà parti, client attentif à l'origine | 2 | 1 214 | 1 222 | oui |
| 6 | Client qu'on tutoie, commande de demain | 2 | 1 164 | 1 209 | oui |
| 7 | Cèpes terminés, pas d'autre champignon | 2 | 726 | 896 | oui |
| 8 | Produit en plus et demande de remise pendant l'appel | 4 | 1 578 | 3 111 | oui |
| 9 | Mauvaise personne au téléphone | 1 | 1 210 | 1 210 | oui |
| 10 | Change d'avis deux fois | 3 | 1 211 | 1 437 | oui |

**9 sur 10 au premier passage.** Sur les 27 tours : premier son à 1 209 ms en médiane, 3 111 ms au pire (le « Euh… » à 1,2 s
compte comme premier son) ; premier mot du modèle à 1 958 ms en médiane, 4 785 ms au pire, 12 tours sur 27 au-dessus de 2 s.

- **Scénario 2, l'échec** : le fournisseur dit « demain matin » sans heure. L'agent demandait l'heure d'arrivée, et la
  redemandait quatre fois quand on lui répondait autre chose, sans jamais enregistrer. La règle du prompt disait « demande à
  quelle heure il livre ». Elle dit maintenant : une seule fois dans l'appel, et sans réponse nette on enregistre sans heure
  (4 h 30 par défaut). Rejoué : enregistré au deuxième tour, brouillon à valider pour les 30 kg à 28 €, « notre acheteur
  doit le valider ». Scénario 1 rejoué après la correction : réussi (« arrivée avant 5 h » gardée).
- **Heure annoncée, rejoué après** : « pas avant 14 heures ». L'agent dit que ça ne partira pas avec les premiers camions,
  demande une fois plus tôt, puis enregistre : « 50 kg confirmés pour demain mercredi (arrivée 14 h, chargeable à partir de
  15 h) (changement à valider par l'acheteur) ».
- **Partie maintenant, reste un autre jour, rejoué après** : « 9 kg demain mercredi, et 3,5 kg de plus jeudi 26 novembre. Les
  7 kg restants ne seront pas livrés. C'est en attente de validation chez nous, et on te prévient dès que c'est validé. »
- **Vu pendant le rejeu** : deux fois, la file d'appels était vide juste après la remise à zéro (sans doute un autre test qui
  remettait les données à zéro au même moment sur le même kit ; non confirmé). Relancé seul, le rejeu passe.
- **Pas vérifié** : les dix n'ont pas été rejoués ensemble après la correction du scénario 2 ; `make replay` depuis WSL ; le micro.

## Lenteur en appel parlé : où part le temps (24/11, 13 h 40)

Mesuré en envoyant de la vraie parole (synthèse, MP3) sur `/voice`, comme le micro de la page, deux à trois phrases par essai.

- **Les trois quarts du délai sont la transcription.** Entre la fin de la parole et le texte définitif : 1 541 ms. Le modèle et
  la voix ajoutent ensuite 500 à 600 ms (premier son à 2 075 ms). En texte tapé, le premier son arrive en 477 à 1 200 ms.
- **Essayé et retiré par défaut : répondre sur le texte provisoire** quand le texte définitif tarde plus de 500 ms. La
  transcription tombe à 500 ms, mais sur la phrase d'essai les deux derniers mots manquaient (« … 6 faisans prêts » sans
  « à cuire ») : sur une quantité, c'est une erreur de commande. Le réglage existe (`STT_FINAL_WAIT_MS`), il reste à 0.
- **Gardé : dire le format audio au fournisseur de transcription** au lieu de le lui laisser deviner (`audio_format` = `webm`,
  `mp3`… d'après le type envoyé par la page ; retour automatique à la détection s'il en refuse un). Deux phrases : 1 345 et
  1 202 ms, texte complet. Gain de 200 à 300 ms sur trois mesures : à prendre comme un ordre de grandeur. Vérifié aussi
  en WebM, le format du micro de la page (parole rejouée dans le navigateur, enregistrée et envoyée en temps réel par trames de
  200 ms) : accepté, texte juste, 1 202 ms. Pas essayé avec un vrai micro.
- **Ce qui réglerait vraiment la transcription** : envoyer du son brut (PCM) depuis la page au lieu d'un fichier compressé.
  Pas fait : il faut changer la capture du micro, trop risqué à vingt minutes du gel.
- **L'agent qui parle n'attend jamais le conseiller** : vérifié dans le code, le conseiller tourne en tâche de fond et un tour
  ne lit que les conseils déjà arrivés. Ce qui pouvait gêner : les deux partageaient le même client et le même modèle, et le
  conseiller réfléchissait avant de répondre. Il a maintenant son propre client, sans réflexion préalable
  (`COACH_LLM_THINKING`) : ses conseils arrivent 1,4 à 1,6 s après la fin du tour (0,6 s quand il n'a rien à ajouter), sur un
  appel de trois tours. Pas de mesure d'avant pour comparer, et la qualité des conseils sans réflexion n'a pas été relue.

## La fiche récapitulative de chaque appel (24/11, 14 h 30)

Demande : à la fin de chaque appel de l'agent, un récapitulatif au même format pour le même type d'appel, fait par du code, avec
en bas des notes pour ce qui n'entre pas dans la fiche, et une importance.

- **Faite par du code, lue dans l'ERP** (`apps/backend/app/services/call_sheets.py`, aucun modèle) : la commande, les bons
  d'achat, l'appel de la file tels qu'ils sont au moment où on ouvre la fiche. Une fiche rouverte après validation dit « Validé ».
- **Un gabarit par type d'appel, toujours les mêmes lignes dans le même ordre**, « — » quand il n'y a rien : l'œil apprend où
  regarder.
  Rupture, appel client : Commande · Produit en rupture · Décision du client · Écrit dans l'ERP · Validation · Suite à donner.
  Rupture ou commande en avance, appel fournisseur : Produit · Déjà commandé · En plus · Prix annoncé · Bons d'achat · Reste à
  couvrir · Suite à donner.
  Prise de commande : Commande · Lignes · Refusé par l'ERP · Transmis à l'équipe · Validation · Suite à donner.
  Message d'un fournisseur : Message · Pour · Commandes en cours chez lui · Suite à donner.
- **Notes en bas** : ce que l'interlocuteur a ajouté, une demande en fin d'appel, la note de la commande, le nombre de questions
  de stock ou de prix, et le résumé que le modèle écrit après l'appel, signalé comme tel. C'est la seule partie non calculée.
- **Importance** calculée à partir de ce qui reste à faire : pas de décision du client ou pas de réponse du fournisseur (3), prix
  au-dessus du maximum (3), demande à reprendre ou compte bloqué (3), quelque chose à valider (2), il manque encore de la
  marchandise (2), refus de l'ERP pendant l'appel (2), livraison aujourd'hui ou commande de plus de 1 000 € (1).
  5 et plus : haute ; 2 à 4 : normale ; moins : basse. Les raisons sont écrites à côté. Ces poids sont les nôtres.
- **Où on la voit** : sous la conversation de la page Voix dès que l'appel est réglé (un outil de clôture a réussi) ou clos, et
  en tête du panneau d'un appel dans la fiche relation. `GET /api/call-sheets?partyType=&partyId=` et `/api/call-sheets/{id}`.
- **Vérifié** : `make smoke` et `make smoke-commande` (lignes et ordre par type, valeurs lues dans l'ERP, importance plus haute
  pour un appel sans décision), typage web, et sur la page Voix avec un appel tapé : la fiche apparaît à la fin de l'appel.
  **Pas vérifié** : le panneau de la fiche relation dans un navigateur ; l'apparition immédiate après l'outil de clôture (vue
  seulement à la clôture de l'enregistrement, l'ERP ayant été remis à zéro par quelqu'un d'autre pendant mon appel d'essai).
- **Page « Fiches d'appel »** (menu IA, `/call-sheets`, ajoutée à 16 h 15) : toutes les fiches, de la plus récente à la plus
  ancienne, avec le sens de l'appel, l'heure et un lien vers la fiche du client ou du fournisseur. Vue dans le navigateur avec
  un vrai appel de rupture. Elle se vide à chaque remise à zéro des données, comme les appels enregistrés.
- **Pas fait** : un tri par importance sur cette page.


## Corrections avant le dépôt (24/11, 16 h)

Essais faits sur la page Voix avec un micro simulé : de la vraie parole (synthèse) envoyée dans le micro de la page, donc par
le vrai code de la page (enregistrement WebM, une trame toutes les 100 ms, Espace maintenu puis relâché). Pas avec un vrai micro.

- **« Transcription… » qui ne finit pas, erreur 408 : cause trouvée.** C'est un enregistrement qui arrive au serveur sans
  aucune trame audio. Le fournisseur de transcription attend alors du son pendant 28 s, puis répond `408 request_timeout` ; le
  second essai sur l'enregistrement entier échoue pareil. Reproduit à la demande (`audio_start` puis `audio_end`, zéro trame).
  Ce n'est pas une surcharge du fournisseur. Couper l'agent en parlant marchait déjà : phrase suivante transcrite en 1,3 s.
- **Plus grave : un appui très court donnait « Oui. »** Un appui de 60 ms sur Espace, le geste naturel pour couper l'agent,
  envoyait 175 octets que le fournisseur transcrivait « Oui. » : un faux oui en pleine prise de commande.
- **Corrigé côté serveur** (`services/utterance.py`, `services/voice_session.py`). Un appui de moins de 300 ms
  (`STT_MIN_HELD_MS`) n'est plus transcrit : le tour se ferme sans réponse. Un enregistrement sans trame n'est plus envoyé au
  fournisseur : l'agent dit « Allô ? Je vous entends mal. ». Si la transcription échoue pendant un appel (flux en direct, puis
  enregistrement entier, plafonné à 8 s), l'agent dit la même phrase au lieu d'afficher une erreur ; l'erreur est dans le journal.
- **Corrigé côté page** (`features/assistant/useVoiceSession.ts`). Un nouveau tour ferme toute bulle de l'appelant restée
  ouverte ; une erreur reçue sans tour en cours ferme la dernière bulle ouverte ; un simple appui ne laisse pas de bulle.
- **Mesuré après correction.** Appui de 60 ms : tour fermé en 40 à 70 ms, pas de « Oui. », pas de bulle. Touche tenue 1,5 s
  sans son : « Allô ? Je vous entends mal. » tout de suite, au lieu de 28 s d'attente. Un vrai « Oui. » (touche tenue 1 s) est
  toujours entendu. Deux prises de parole à 200 ms d'écart : la première bulle se ferme, plus de bulle bloquée.
- **Derniers mots coupés : pas reproduit** avec `STT_FINAL_WAIT_MS` à 0. « Mettez-moi 6 faisans prêts à cuire. » revient entier
  cinq fois sur cinq (transcription en 1,3 à 1,5 s), y compris en relâchant la touche 200 ms avant la fin de la phrase. La
  coupure venait de l'essai « répondre sur le texte provisoire » (réglage au-dessus de 0) : on le laisse à 0.
- **Échap et liens de la page Voix.** Avec la fiche relation ouverte, Échap ferme seulement le panneau et l'agent continue de
  parler (`pages/voice/index.tsx`). Les liens de « ERP en direct » et le lien du bon d'achat de la fiche d'appel s'ouvrent dans
  un nouvel onglet : quitter la page coupait la ligne. Vu dans le navigateur : panneau ouvert pendant que l'agent parle, Échap,
  l'agent parle encore et la conversation est là ; un second Échap coupe l'agent.
- **Fiche récapitulative.** Vue sous la conversation, pour une prise de commande et pour un appel fournisseur. L'ERP la donne
  1,2 s après l'outil de clôture (`order_confirm`). Les 45 s vues à 14 h 30 venaient de la remise à zéro pendant l'essai.
- **Fournisseur qui annonce « avant 5 h ».** L'agent l'acceptait : arrivée 5 h, chargeable à 6 h, après les camions de 5 h 30.
  Règle ajoutée au prompt (`agent/call_prompt.py`) : il dit que c'est trop tard pour les premiers camions et demande une fois
  « avant 4 h 30 », après le prix s'il y en a un à discuter, puis enregistre l'heure que le fournisseur confirme. Vu : « avant
  5 h c'est trop tard pour nous, nos camions partent à 5 h 30. Vous pouvez être à quai avant 4 h 30 demain ? », puis, après un
  refus, relecture des chiffres et enregistrement à 5 h, en attente de validation par l'acheteur.
- **Rejeu des scénarios après ces corrections** (16 h 05 à 16 h 20). Les dix appels de `regulateur.json` et les dix de
  `commande.json`, joués en texte depuis le navigateur sur le WebSocket `/voice`, données remises à zéro avant chacun, avec
  les mêmes contrôles sur l'ERP que `make replay` et `make replay-commande` (ces deux commandes n'ont pas été relancées).
  Appels sortants : 10 sur 10, premier son médian 1,2 s, pire 2,7 s. Prise de commande : 10 sur 10, premier son médian
  0,9 s, pire 1,7 s. Le scénario 1 (fournisseur, « avant 5 heures ») passe avec la nouvelle règle.
- **Vérifié aussi** : tests du service IA (183 passent), typage de la page, la fiche récapitulative en tête du panneau d'un
  appel dans la fiche relation, données remises en état de démo (2 produits en rupture, 9 appels à passer).
- **Pas vérifié** : un appel avec un vrai micro, dans une salle bruyante.

## Prix du fournisseur : trois cas (24/11, 16 h 50)

Vu sur un appel au vrai micro (16 h 39) : le fournisseur montait son prix par petits pas (25, 26, 26,5, 26,6 €) et l'agent
disait chaque fois que « ça nous va » tant que le prix restait sous son maximum. Il a fini par dire « c'est en dessous de notre
plafond », puis « c'est notre maximum » : il donnait le plafond. Il avait aussi enregistré trop tôt (les 50 kg seuls), et ses
enregistrements suivants étaient refusés par l'ERP, l'appel étant déjà clos : « je me suis emmêlé avec l'enregistrement ».

- **Règle demandée, écrite dans le prompt** (`agent/call_prompt.py`). Au prix habituel ou en dessous : le prix va. Entre le
  prix habituel et le maximum : l'agent n'accepte pas et ne refuse pas, il dit que c'est au-dessus du prix habituel et qu'il
  transmet à l'acheteur, qui valide ; la proposition est enregistrée, à valider. Au-dessus du maximum : il refuse toujours,
  demande une fois de revenir vers le prix habituel, et si le fournisseur ne bouge pas, redit non ; la proposition reste en
  brouillon pour l'acheteur, rien n'est commandé. Un prix qui monte en cours d'appel repasse par ces trois cas.
- **Le maximum est un secret** : jamais le chiffre, jamais « plafond », « maximum », « dans la limite ». Le prix habituel peut
  être dit.
- **Un seul enregistrement par appel.** Si le fournisseur n'a pas le complément, l'agent demande d'abord s'il peut en avoir un
  autre jour, puis enregistre tout en une fois. Après l'enregistrement, un changement est noté pour l'acheteur
  (`call_outcome`, « suite à donner ») et l'agent ne parle jamais d'un problème d'enregistrement.
- **Page Voix** (`useVoiceSession.ts`) : quand on coupe l'agent, la fin de sa phrase coupée n'atterrit plus dans la bulle du
  tour suivant (on lisait « ci Stéphane, bonne journée. » en tête de la réponse suivante).
- **Vérifié** en rejouant le même appel en texte : à 25 € puis 26 €, « c'est au-dessus de notre prix habituel, je transmets à
  notre acheteur, c'est lui qui valide » ; à « c'est quoi ton prix maximal ? », « ça, je peux pas vous le donner », puis il
  redonne le prix habituel ; un seul enregistrement, sans erreur ; à 27 € après l'enregistrement, « je ne peux pas le prendre
  moi-même », noté pour l'acheteur. Tests du service IA : 183 passent. Typage de la page : rien à signaler.
- **Scénarios 1 et 2 rejoués** (fournisseur, `regulateur.json`). Le 1 passe : à 27 €, « je ne peux pas prendre à ce prix »,
  puis à 25 €, « je transmets à notre acheteur, c'est lui qui valide ». Le 2 (28 €, ne bouge pas) : l'agent refuse et garde la
  proposition en brouillon pour l'acheteur. Son contrôle « dit que c'est en attente de validation » a été retiré : un prix
  refusé n'attend plus de validation. Les deux scénarios vérifient maintenant que l'agent ne dit ni « plafond » ni « 26,6 ».
  Les dix-huit autres scénarios n'ont pas été rejoués après ce changement, qui ne touche que les appels fournisseurs.
