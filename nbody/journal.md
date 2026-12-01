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

5. Package ghcr.io passé en public : le cluster tire l'image sans imagePullSecret. Ajout d'un .dockerignore (node_modules) pour alléger le contexte de build.

6. Deployment de la gateway (k8s/gateway/gateway-deployment.yaml), 1 réplica :
   - STORE_URL passé de `http://localhost:4000` à `http://store:4000` : dans un pod, localhost désigne le pod ; le store sera joint par le nom de son Service.
   - requests/limits CPU et mémoire (QoS Burstable). À surveiller : la gateway au repos utilise déjà ~93 Mi pour une limite de 128 Mi.
   - Sondes : une première version sur /health et /ready (routes inexistantes → 404 → redémarrages par la liveness). Corrigé : readiness sur /api/health (503 tant que le store est absent, le pod reste 0/1), liveness sur /metrics (200 même sans store).
   - Le rolling update reste bloqué : l'ancien pod (sans sonde) continue de servir tant que le nouveau n'est pas prêt. Il se terminera quand le store sera déployé.

7. Service `gateway` (k8s/gateway/gateway-service.yaml), ClusterIP, port 3000 → targetPort 3000. Nom et port alignés sur le README (`http://gateway:3000`). L'EndpointSlice liste les deux pods, le nouveau marqué ready=false : il ne reçoit pas de trafic.

8. Manifestes rangés par service dans k8s/<service>/.

À faire : Ingress /api → gateway (1.5), puis le store (2.1).
