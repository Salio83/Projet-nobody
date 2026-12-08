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

9. Ingress (k8s/ingress.yaml), classe traefik : /api (Prefix) → Service gateway:3000. Un seul Ingress pour l'application, à la racine de k8s/ ; la règle / vers le front sera ajoutée à l'étape 2.1. Pas de fichier namespace.yaml : le namespace vient du contexte kubectl.

10. Débogage de l'Ingress :
   - `curl localhost/api/health` renvoyait un 404 Express venant de l'Ingress d'un ancien TP (tpk3s, `/` → service-a), qui partage le même Traefik.
   - Traefik ne voyait pas le nouvel Ingress : il ne joignait plus l'API (`10.43.0.1:443 network is unreachable`), car le nœud avait gardé l'IP de l'ancien réseau Wi-Fi (162.38.34.31 au lieu de 172.24.107.32). Corrigé par `systemctl restart k3s`.
   - Ensuite 502 de Traefik : le trafic pod → pod était rejeté par firewalld (`No route to host`). Ajout des réseaux des pods (10.42.0.0/16) et des Services (10.43.0.0/16) dans la zone trusted.
   - Résultat : `curl localhost/api/health` → 503 `{"status":"degraded","store":false,...}`, réponse de la gateway via Ingress → Service → pod. Étape 1 terminée.

À faire : le store (2.1) : Dockerfile, image, Deployment à 1 réplica, PVC sur /data, Service `store`. Prévoir le conflit sur / avec l'Ingress tpk3s avant d'ajouter le front.


strategy: Recreate sur le store : c'est cohérent avec un PVC ReadWriteOnce sur local-path. Avec RollingUpdate, le nouveau pod pourrait attendre un volume encore tenu par l'ancien.
- La sonde de vie de la gateway sur /metrics : bon choix, parce que /metrics ne dépend pas du store. Si tu l'avais mise sur /api/health, une panne du store ferait redémarrer la gateway en boucle. La sonde de disponibilité sur /api/health retire simplement la gateway du trafic tant que le store est injoignable.
- Le PVC db-data est en Pending : c'est normal. La StorageClass local-path est en WaitForFirstConsumer, donc le volume ne sera créé que quand le pod store qui le monte sera appliqué. Ta nouvelle version du store n'est pas encore déployée (le dry-run indique « configured »).