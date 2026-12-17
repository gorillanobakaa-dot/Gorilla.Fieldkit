<!-- lang: fr, translated from GLOSSARY-PLAIN.md -->

# Glossaire en mots simples : termes de terrain, explications et termes informatiques

Beaucoup de mots utilisés dans Fieldkit viennent des opérations sur le terrain. Par exemple, qui prend les décisions, ce qui se passe quand un poste ne répond plus ou quand un ordinateur est considéré comme « grillé ». Ces mots sont familiers à la personne qui a créé Fieldkit. Ici, tu trouveras une explication simple pour chacun et le terme informatique que chercherait une personne qui écrit du code.

Pour comprendre un outil, utilise `fieldkit explain TOOL`, par exemple `fieldkit explain ship`.
L'explication se trouve dans le fichier `fieldkit/desk/rationale/<tool>.yaml`.

| Terme de terrain | Mots simples | IT term |
|---|---|---|
| Chaîne de commandement | Qui décide de quoi et qui prend le relais si quelqu'un manque | Leader election, role hierarchy |
| Zero (qui coordonne) | La session qui suit toutes les tâches et répartit le travail | Coordinator, control plane |
| Un poste qui ne répond plus | Un ordinateur ou une session ne répond plus. Il est possible qu'il ne fonctionne plus | Failed node, missed heartbeat |
| Appel et essai radio | Demander à chaque poste de répondre pour savoir lesquels fonctionnent encore | Health check, liveness probe |
| Prise de commandement | Un autre poste coordonne le travail si celui qui le faisait est absent | Failover |
| Tenir le poste pendant une durée fixée | Tu gardes la tâche tant que tu continues à dire que tu es disponible | Lease |
| Remplacer un chef qui ne répond plus | Dès que quelqu'un d'autre prend la suite, la personne qui coordonnait ne peut plus donner d'ordres | Fencing (fencing token, epoch) |
| Assez de postes sont d'accord | Une décision compte seulement si plus de la moitié des postes la confirme | Quorum |
| Un ordinateur grillé | Quelqu'un a peut-être pris le contrôle de l'ordinateur. On ne peut donc plus lui faire confiance | Compromised host, revoked trust |
| Annuler un laissez-passer | Faire en sorte qu'une clé volée ou divulguée ne puisse plus servir | Key revocation, credential rotation |
| Ordres sous scellés | Les consignes sont écrites à l'avance. On les ouvre seulement quand un événement précis se produit | Pre-signed runbook, break-glass procedure |
| Un pays tombé | On perd d'un coup l'accès à tout un fournisseur ou à toute une région | Regional outage, provider loss |
| Plan PACE | Il y a quatre façons de se parler : la voie habituelle, une de secours, une autre si les deux premières ne marchent plus et une pour les urgences | Redundant channels, fallback paths |
| Ce qu'on peut perdre | La quantité de travail récent qu'on peut se permettre de perdre si quelque chose tombe en panne | RPO (recovery point objective) |
| Le temps avant la reprise | Le temps qu'on peut se permettre de passer sans le service après une panne | RTO (recovery time objective) |
| La personne qui contrôle les envois | Vérifier ce qu'on va envoyer pour éviter de révéler des informations privées | Data loss prevention, secret scanning |
| Un seul point de contrôle pour tous les convois | Tous les changements passent au même endroit et sont vérifiés de la même façon à chaque fois | Gated CI pipeline, protected branch |
| Le dépôt provisoire | Ce qu'on efface est gardé quelque temps et peut être récupéré | Soft delete, recycle bin |
| Le bac du chef | Les décisions que seul le propriétaire peut prendre attendent au même endroit. Le reste du travail continue | Approval queue, human in the loop |
| Une personne qui passe inaperçue | Ne laisser aucune information qui permet de savoir qui a fait le travail | Anonymization, PII minimization |
| Chaque moyen de communication est une porte | Toute voie pour envoyer ou recevoir des données peut servir à une attaque. Si une vérification échoue, la voie reste fermée | Attack surface, fail-closed design |
| Téléphone de campagne entre deux postes | Une liaison privée entre deux ordinateurs. Chaque message est signé pour qu'on puisse vérifier d'où il vient | Authenticated point-to-point link (HMAC) |
| Point de situation | Un court résumé : d'où on est partis, ce qu'on a fait, ce qui se passe et ce qu'il reste à faire | Status report |
| Deux essais ratés | Si le deuxième essai échoue aussi, arrête-toi et laisse la tâche pour plus tard | Retry limit, circuit breaker |

## Comment ajouter un terme

Ajoute une ligne si l'explication d'un outil ou un autre document utilise un terme de terrain qui manque ici. Explique-le avec des mots simples. Dans la dernière colonne, écris le terme exact que chercherait une personne qui écrit du code.
