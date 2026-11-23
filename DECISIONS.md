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

## 3. Mesures

t0 = relâchement de la touche (ou envoi du texte). « Perçu » = l'audio joue dans le navigateur.

| Étape | Scénario | sttMs | llmFirstTokenMs | llmTotalMs | ttsFirstByteMs | totalMs | perceivedMs | Réussi |
|---|---|---|---|---|---|---|---|---|
| Kit d'origine (23/11, 21 h 18) | Domaine de Sologne demande du pavé de cerf, phrase tapée, 3 outils | — | 6 300 | 6 300 | 300 | 6 600 | 6 700 | oui |

## 4. Ce qui a marché, ce qui n'a pas marché

_À compléter._
