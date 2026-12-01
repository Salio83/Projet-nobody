17/11, branche feat/premiere_seance)

1. Récupération du code : importation du dépôt GitLab dans nbody/ avec son historique (subtree « Squashed… » puis « Merge… »), dépo pousser pour initialiser 

2. Gateway conteneurisée :
   - gateway/Dockerfile (base node:22-alpine).
   - ajout des variables d'environnment du gateway dans le dockerfile

3. Image construite : gateway:latest, aussi taguée ghcr.io/salio83/nbody-gateway:v1

5. Cluster : rien n'est encore déployé dans projet-nbody.

01/12, branche deuxieme_seance

1. Correction du Dockerfile de la gateway : les variables étaient écrites `ENV PORT: 3000` ; Docker créait donc des variables nommées `PORT:`, `STORE_URL:`, `LEASE_MS:`. server.js lisait `PORT` → `undefined` → `NaN` → crash au démarrage (ERR_SOCKET_BAD_PORT). Passage à la forme `ENV CLE=valeur`, vérifié avec `docker run --rm gateway env`.

2. Reconstruction de l'image : un `docker build` sans `-t` ne met pas à jour le tag `gateway`, qui pointait encore sur l'ancienne image. Rebuild avec le tag.

3. Test en local (`-p 3000:3000`) : la gateway démarre et répond sur /metrics. Les erreurs « fetch failed » viennent des appels au store, absent pour l'instant (dans le conteneur, `localhost:4000` désigne le conteneur lui-même). Les requêtes venaient de deux workers Node lancés en local et du front ouvert dans le navigateur.

4. Publication : image taguée et poussée sur ghcr.io/salio83/nbody-gateway:v2.

À faire : vérifier que le package ghcr.io est public (sinon ImagePullBackOff), puis Deployment, Service et Ingress de la gateway (1.3 à 1.5).
