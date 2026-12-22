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



1. Préparer

NS=projet-nbody
API=http://localhost

# Vider l'univers (supprime les galaxies en cours)
curl -X DELETE $API/api/galaxies

# Créer 6 galaxies identiques : 1000 corps, même graine
for i in 1 2 3 4 5 6; do
  curl -s -X POST $API/api/galaxies -H 'content-type: application/json' \
       -d '{"model":"disque","n":1000,"steps":100000,"seed":42}'; echo
done

Je mets steps très grand pour qu'aucune galaxie ne se termine pendant les mesures. Avec la valeur par défaut, une galaxie finie ne serait plus calculée et fausserait les chiffres.

2. Pour chaque ligne du tableau

Les 6 configurations (node / python) sont : 1/0, 0/1, 1/1, 3/0, 0/3, 3/3.

kubectl -n $NS scale deploy nbody-worker-node   --replicas=0
kubectl -n $NS scale deploy nbody-worker-python --replicas=0

1. Attends environ 30 s. Les pods doivent être Running, et les galaxies rendues par les pods arrêtés doivent avoir été reprises.
2. Relève les valeurs :
   - en cours / en attente / ms/pas : avec curl -s $API/api/stats, ce sont running, waiting et langs.<lang>.msPerStep ;
   - pas/s : sur le front, ou en comptant les pas sur 10 s comme je l'ai fait tout à l'heure.
3. Note les valeurs dans la ligne correspondante, puis passe à la configuration suivante.

Ce que tu devrais observer

- en attente = 6 − nombre total de workers, puisqu'un worker ne calcule qu'une galaxie à la fois. Par exemple, 1/0 donne 1 en cours et 5 en attente, et 3/3 donne 6 en cours et 0 en attente.
- ms/pas dépend surtout du langage et presque pas du nombre de réplicas : environ 10 ms pour Node et environ 550 ms pour Python.
- pas/s augmente avec le nombre de workers, mais un worker Python apporte beaucoup moins qu'un worker Node.

Tu peux aussi ajouter une colonne « ms/pas avec STEP_DELAY_MS=0 ». Le délai de 40 ms par pas plafonne le débit de Node, mais pas vraiment celui de Python, qui est limité par son temps de calcul.

Si tu veux, je peux lancer toute la série et remplir le tableau du README automatiquement.


curl -s $API/api/stats
{"galaxies":6,"running":1,"waiting":5,"finished":0,"error":0,"paused":0,"workers":1,"langs":{"node":{"running":1,"workers":1,"msPerStep":6.6}},"pod":"nbody-gateway-7774b46c49-rbngb"}% 
15/12, branche feat/worker_python

1. Worker Python : le pod plantait avec `Cannot find module '/app/python'`. Le Dockerfile partait de `node:22-alpine`, qui ne contient pas Python. L'entrypoint de l'image Node ne trouvait pas la commande `python`, ajoutait `node` devant et lançait donc `node python worker.py`. Passage à `python:3.13-alpine`, avec un utilisateur non-root `worker` (l'utilisateur `node` n'existe pas dans cette image) et `PYTHONUNBUFFERED=1` pour voir les logs tout de suite. worker.py n'utilise que la bibliothèque standard : pas de requirements.txt.

2. Test en local avec `docker run` : `Bind for 0.0.0.0:9100 failed: port is already allocated`. Le conteneur worker-node publiait déjà le port 9100 sur l'hôte. Le worker Python est publié sur un autre port de l'hôte (`-p 9101:9100`).

3. Mesures de comparaison Node / Python (tableau du README, section « Comparer les langages ») : 6 galaxies `disque` de 1000 corps (graine 42), les 6 configurations de réplicas passées avec `kubectl scale`, 30 s de stabilisation puis 30 s de mesure. Script : compter les `step` de `/api/galaxies` à 30 s d'écart, lire les ms/pas dans `/api/stats`.
   - ms/pas : environ 7 à 14 ms pour Node, 530 à 720 ms pour Python (Python pur interprété contre le JIT de V8, et un seul cœur à cause du GIL).
   - Le débit Python monte avec les réplicas (1,5 → 4,3 pas/s). Le débit Node non (9,4 → 14,0, puis 6,9 en 3/3).
   - Goulot d'étranglement trouvé : la gateway. `kubectl top` : 242m pour une limite de 250m pendant la mesure 3/3 (store à 201m pour 250m). Chaque pas fait un `PUT` de l'état complet de la galaxie.
   - Après les mesures, réplicas remis comme avant : worker-node 0, worker-python 1.

À faire : augmenter la limite CPU de la gateway (et du store), ou passer la gateway à plusieurs réplicas, puis refaire les mesures Node pour vérifier que le débit suit le nombre de workers.

17/12, branche feat/worker_python : fin de l'étape 2.4

1. Lignes à 2 réplicas ajoutées au tableau du README (même protocole : 6 galaxies `disque` de 1000 corps, graine 42, 30 s de stabilisation, 30 s de mesure). L'univers a été vidé avant.
   - 2/0 : 2 en cours, 4 en attente, Node 14,0 pas/s, 6,7 ms/pas. Gateway à 231m (limite 250m), store à 203m.
   - 0/2 : 2 en cours, 4 en attente, Python 3,0 pas/s, 547,4 ms/pas. Gateway à 85m, store à 73m.
   - 2/2 : 4 en cours, 2 en attente, Node 11,2 pas/s (7,1 ms/pas), Python 2,5 pas/s (535,2 ms/pas). Gateway à 238m, store à 210m.
   - Python : 1,5 → 3,0 → 4,3 pas/s pour 1 → 2 → 3 réplicas, le débit suit les réplicas. Node : 9,4 → 14,0 → 14,0, il plafonne dès 2 réplicas (gateway saturée).

2. Suppression d'un pod worker (script : suivre une galaxie toutes les 0,5 s via /api/galaxies, pendant `kubectl delete pod`) :
   - 1 Node + 1 Python, 6 galaxies : la galaxie du pod Node supprimé passe `waiting` en 0,8 s, au pas 694. Le nouveau pod créé par le Deployment prend une autre galaxie en attente (la première de la file) ; celle-ci garde son pas 694 dans le store et attend son tour.
   - 3 Node + 3 Python, 6 galaxies (aucune en attente) : suppression normale d'un pod Node → `waiting` à 0,8 s, reprise à 1,4 s par un autre pod Node, au même pas (1226). Aucun pas perdu.
   - Même test avec `--grace-period=0 --force` sur un pod Python : même résultat (`waiting` à 1,4 s, reprise à 2,1 s au pas 834). Le kubelet envoie quand même SIGTERM avec un court délai de grâce, donc le worker rend sa galaxie.
   - Pas testé : un vrai crash (SIGKILL sans rendre la galaxie). Le worker est le PID 1 du conteneur et `kill -9 1` lancé depuis le conteneur est ignoré par le noyau ; il faudrait `sudo k3s crictl stop -t 0 <conteneur>`. Attendu : la galaxie reste `running` jusqu'à l'expiration du bail (LEASE_MS = 15000 sur la gateway), puis est reprise.

3. Problème vu pendant les tests : les Deployments nbody-worker-node et nbody-worker-python ont le même sélecteur `app: worker`. `kubectl exec deploy/nbody-worker-python` est tombé sur un pod Node. Les ReplicaSets se distinguent par pod-template-hash donc les réplicas restent justes, mais des sélecteurs qui se chevauchent sont déconseillés. À corriger : `app: worker-node` / `app: worker-python` (le sélecteur est immuable : supprimer puis recréer les Deployments).

4. Réplicas remis comme avant les tests : worker-node 3, worker-python 2.
