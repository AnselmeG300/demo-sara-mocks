# Guide pas à pas : démo SARA avec WireMock (CBS/Amplitude, GIMAC, Maviance)

Ce guide installe et fait tourner la démo sur un serveur Linux. Comptez 20 minutes la première fois.
Toutes les données sont fictives. Les chemins d'API de GIMAC (`/stdendpointfacade/v1/external/...`) et de Maviance
(`/s3p/v2/...`) reprennent ceux des API réelles ; les réponses sont inventées et simplifiées.

## Ce que fait la démo

```
Navigateur ──> front SARA (port 8080)
                  ├──> WireMock CBS      (port 8081) ──> faux CBS / Amplitude
                  ├──> WireMock GIMAC    (port 8082) ──> faux GIMAC
                  └──> WireMock Maviance (port 8083) ──> faux Maviance
```

Chaque appel du front passe par le WireMock du partenaire. Le service `autocapture` vérifie toutes les 10 secondes :
1. **Relayer** : si le partenaire répond, WireMock lui transmet toujours l'appel, même si une réponse est déjà
   enregistrée. On obtient donc toujours la réponse actuelle (statut « Réel » à l'écran).
2. **Enregistrer** : chaque réponse relayée devient automatiquement un fichier, sauf les erreurs 5xx et les échecs
   réseau (signes d'indisponibilité). Les 4xx (client inconnu, montant invalide) sont gardés : ce sont des réponses métier.
   Si une réponse existe déjà pour la même requête (même méthode, URL et contenu), elle est **remplacée** :
   il n'y a jamais qu'une version, la dernière réponse réelle.
3. **Rejouer** : si le partenaire ne répond plus, WireMock répond tout seul avec les fichiers enregistrés
   (statut « Simulé par WireMock »). Au retour du partenaire, le relais repasse devant.

La page **« Sur quoi joue-t-on ? »** (http://IP_DU_SERVEUR:8090) affiche en direct, pour chaque partenaire :
« On joue sur le partenaire réel » (vert), « On joue sur WireMock (rejeu) » ou « Scénario actif » (violet),
« WireMock arrêté » (rouge), avec la disponibilité du partenaire, le nombre de réponses enregistrées et l'heure
de la dernière capture.

**Tokens (access et refresh).** WireMock ne vérifie jamais un token. En mode réel, il transmet l'en-tête
`Authorization` et c'est le partenaire qui vérifie. En mode simulé :
- les demandes de token (`/oauth/token`) ne sont jamais enregistrées (elles contiendraient de vrais secrets) ;
  le fichier `01-token-fictif.json` (CBS et GIMAC) répond à toute demande, refresh compris, avec un token
  fictif valable un an ;
- `02-sans-token-401.json` renvoie 401 quand l'en-tête `Authorization` est absent, pour tester ce cas ;
- un token présent, même faux ou expiré, est accepté : les réponses enregistrées ne regardent pas les en-têtes.
- Maviance (S3P) signe ses appels par HMAC : cette signature n'est pas simulée.
Ces fichiers 01- et 02- ne sont ni remplacés par la capture ni effacés par `reinitialiser`.

Ordre de priorité dans WireMock : scénarios (1), relais si le partenaire répond (2), 401 sans token (4), réponses enregistrées (5), token fictif (6),
relais si le partenaire est indisponible (10).

## Étape 0 : prérequis

- Un serveur Linux (Ubuntu 22.04 ou 24.04 dans ce guide), avec un compte qui peut utiliser `sudo`.
- Accès Internet depuis le serveur vers Docker Hub (images `python:3.12-slim` et `wiremock/wiremock:3.9.1`).
- Ports libres : 8080 (front), 8090 (page « Sur quoi joue-t-on ? »), 8081, 8082 et 8083 (administration des trois WireMock).
- `curl` installé : `sudo apt install -y curl unzip`.

## Étape 1 : installer Docker

Vérifiez d'abord s'il est déjà installé :

```bash
docker --version && docker compose version
```

Si les deux commandes répondent, passez à l'étape 2. Sinon, sur Ubuntu :

```bash
sudo apt update
sudo apt install -y docker.io docker-compose-v2
sudo systemctl enable --now docker
sudo usermod -aG docker $USER      # pour lancer docker sans sudo
```

Déconnectez-vous puis reconnectez-vous (pour que le groupe `docker` soit pris en compte), puis vérifiez :

```bash
docker run --rm hello-world
```

Le message « Hello from Docker! » doit s'afficher.

Si `docker-compose-v2` est introuvable (anciennes versions d'Ubuntu), suivez la procédure officielle
« Install Docker Engine on Ubuntu » sur docs.docker.com, qui installe aussi le plugin Compose.

## Étape 2 : copier l'archive sur le serveur

Depuis votre poste (Windows : PowerShell, ou WinSCP) :

```bash
scp demo-sara-mocks.zip utilisateur@IP_DU_SERVEUR:~
```

Puis sur le serveur :

```bash
cd ~
unzip demo-sara-mocks.zip
cd demo-sara-mocks
chmod +x sara-demo.sh
ls
```

Vous devez voir : `docker-compose.yml`, `sara-demo.sh`, `GUIDE.md`, et les dossiers `partners`, `front`, `wiremock`, `exemples`.

## Étape 3 : démarrer la démo

```bash
./sara-demo.sh demarrer
```

Le premier démarrage télécharge les images : 1 à 3 minutes. À la fin, le script affiche :

```
OK  Démo prête. Ouvrez http://IP_DU_SERVEUR:8080 (ou http://localhost:8080)
```

Ouvrez l'application (port 8080) : les trois tuiles du haut doivent être vertes, avec le statut **Réel**.
Ouvrez aussi, dans un autre onglet, la page « Sur quoi joue-t-on ? » (port 8090) : les trois cartes doivent
afficher « On joue sur le partenaire réel ».

Si la page ne s'ouvre pas depuis votre poste, le pare-feu bloque peut-être le port 8080 :

```bash
sudo ufw allow 8080/tcp        # seulement si ufw est actif (sudo ufw status)
sudo ufw allow 8090/tcp
```

## Étape 4 : utiliser SARA normalement (mode Réel)

Dans la page, cliquez successivement sur :
1. **Consulter** (client 193) : la fiche du client s'affiche (CBS / Amplitude).
2. **Envoyer** (virement de 25 000 XAF) : la référence GIMAC et le statut SUCCESS s'affichent.
3. **Payer** (facture ENEO de 18 500 XAF) : le numéro de transaction Maviance s'affiche.

Le **Journal des appels** en bas montre chaque appel, avec « Servi par : Réel ».
Vous pouvez aussi consulter le client 204.

## Étape 5 : vérifier l'enregistrement automatique

Il n'y a rien à lancer : 10 secondes après vos actions, les réponses sont enregistrées. Pour le suivre :

```bash
./sara-demo.sh auto            # derniers messages, ex. « gimac: 3 réponse(s) enregistrée(s) ou mise(s) à jour »
```

Pour voir les fichiers :

```bash
ls wiremock/cbs/mappings wiremock/gimac/mappings wiremock/maviance/mappings
```

Le fichier `00-relais-vers-le-vrai-service.json` est le relais permanent : ne le supprimez pas.
Les autres fichiers sont les réponses enregistrées.

Pour mettre la capture en pause (par exemple pour figer un jeu de réponses) : `./sara-demo.sh auto off`,
puis `./sara-demo.sh auto on` pour reprendre. En pause, la bascule automatique est aussi suspendue.
La commande `./sara-demo.sh capturer` reste disponible pour une capture manuelle.

## Étape 6 : couper les partenaires

```bash
./sara-demo.sh couper           # ou : ./sara-demo.sh couper gimac
```

En moins de 10 secondes, la capture automatique bascule WireMock en rejeu. Dans la page (rechargez-la si besoin),
les tuiles passent en violet : **Simulé par WireMock**. Une vraie panne du partenaire produit le même effet, sans commande.

## Étape 7 : rejouer

Refaites exactement les mêmes actions qu'à l'étape 4 : les résultats sont identiques, et le journal indique
« Servi par : Simulé par WireMock ».

Limite à montrer : consultez le client **311**, jamais consulté avant l'enregistrement. La page affiche
« aucune réponse enregistrée pour cet appel ». WireMock ne rejoue que ce qu'il a vu, à l'identique :
un autre montant, un autre contrat ou un autre client donne la même erreur.

## Étape 8 : simuler une panne ou une lenteur

Trois scénarios sont fournis dans `exemples/` :

| Commande | Effet |
|----------|-------|
| `./sara-demo.sh scenario gimac-indisponible` | Le virement GIMAC répond 503 « temporairement indisponible » |
| `./sara-demo.sh scenario maviance-lent` | Maviance met 4 secondes à répondre |
| `./sara-demo.sh scenario cbs-solde-modifie` | Le client 311 apparaît avec un solde de 5 000 000 XAF |

Le scénario s'applique tout de suite, sans redémarrage. Pour les retirer :

```bash
./sara-demo.sh annuler-scenarios
```

Ces scénarios fonctionnent que le partenaire soit coupé ou non : ils sont prioritaires sur le relais.

## Étape 9 : modifier une réponse à la main

Chaque fichier de `wiremock/<partenaire>/mappings` décrit une requête attendue et la réponse renvoyée.
Exemple : changer le statut d'un virement.

```bash
nano wiremock/gimac/mappings/stdendpointfacade-v1-external-transfers-gim*.json
```

Mettez d'abord la capture en pause (`./sara-demo.sh auto off`), sinon votre modification sera remplacée
au prochain appel réel. Modifiez la valeur voulue dans `"body"` (par exemple `SUCCESS` en `FAILED`), enregistrez, puis rechargez :

```bash
curl -X POST http://localhost:8082/__admin/mappings/reset
```

Ports : 8081 pour le CBS, 8082 pour GIMAC, 8083 pour Maviance.

Pour qu'une réponse enregistrée accepte n'importe quel montant, supprimez le bloc `"bodyPatterns"` de son fichier,
puis rechargez de la même façon.

## Étape 10 : rétablir, recommencer, arrêter

```bash
./sara-demo.sh retablir          # redémarre les vrais partenaires (statut Réel)
./sara-demo.sh reinitialiser     # efface les réponses enregistrées, les scénarios et le journal
./sara-demo.sh etat              # état des conteneurs et nombre de réponses chargées
./sara-demo.sh arreter           # arrête tout
```

## Dépannage

| Symptôme | Cause probable | Que faire |
|----------|----------------|-----------|
| `permission denied ... docker.sock` | Votre compte n'est pas dans le groupe docker | Étape 1 : `usermod`, puis se reconnecter |
| `demarrer` échoue sur « les services ne répondent pas » | Images non téléchargées (pas d'accès à Docker Hub) ou port occupé | `docker compose logs`, `sudo ss -ltnp \| grep 808` |
| Tuile rouge « WireMock arrêté » | Le conteneur WireMock de ce partenaire est arrêté | `docker compose up -d wm-gimac` (ou wm-cbs, wm-maviance) |
| En mode simulé, « aucune réponse enregistrée » | Requête jamais vue quand le partenaire répondait | Rétablir, refaire l'action, attendre 10 s |
| Les tuiles ne passent pas en violet | Capture automatique en pause ou arrêtée | `./sara-demo.sh auto on`, `docker compose up -d autocapture` |
| `rm: Permission denied` dans `wiremock/` | Fichiers créés par le conteneur avec l'utilisateur root | `sudo ./sara-demo.sh reinitialiser` |

## Ce qui est simplifié

- GIMAC : seul le jeton (`/oauth/token`) correspond à une route réelle connue. Les routes `/transfers` sont fictives.
- Maviance : la signature HMAC des en-têtes de l'API S3P n'est pas simulée ; les réponses sont réduites aux champs utiles.
- Pour brancher un vrai service SARA sur WireMock, il suffit de faire pointer son URL de partenaire
  (par exemple `GIMAC_API_URL_BASE`) vers le WireMock, et le relais vers l'URL réelle du partenaire.
