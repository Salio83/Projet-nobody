# Publier les images sur GHCR

Aide-mémoire pour reconstruire, tagger et pousser les images du projet sur le registre GitHub
(`ghcr.io`) après une modification.

## Nommage

```
ghcr.io/salio83/nbody-<service>:<version>
```

- tout en **minuscules** (exigé par GHCR) ;
- `<service>` : `gateway`, `store`, `front`, `worker-node`, `worker-python` ;
- `<version>` : `v1`, `v2`, `v3`… — on **incrémente à chaque changement**, on ne réutilise jamais
  un tag déjà poussé.

| Service         | Dossier (contexte de build) | Image                                   |
|-----------------|-----------------------------|-----------------------------------------|
| gateway         | `nbody/gateway`             | `ghcr.io/salio83/nbody-gateway`         |
| store           | `nbody/store`               | `ghcr.io/salio83/nbody-store`           |
| front           | `nbody/front`               | `ghcr.io/salio83/nbody-front`           |
| worker-node     | `nbody/worker-node`         | `ghcr.io/salio83/nbody-worker-node`     |
| worker-python   | `nbody/worker-python`       | `ghcr.io/salio83/nbody-worker-python`   |

### Pourquoi pas `latest` ?

- on ne sait pas quelle version tourne réellement dans le cluster ;
- si le manifeste ne change pas (`:latest` → `:latest`), Kubernetes ne voit aucun changement et ne
  redéploie rien ;
- revenir en arrière est impossible : l'ancienne version a été écrasée.

Avec un tag versionné, changer le tag dans le Deployment **déclenche** un nouveau déploiement, et
l'ancien tag reste disponible pour un retour arrière.

## Connexion (une fois, ou quand le token expire)

Token GitHub *classic* avec la permission `write:packages` :

```bash
echo <TOKEN> | docker login ghcr.io -u Salio83 --password-stdin
```

## Publier une nouvelle version

Exemple : la gateway passe de `v1` à `v2`. Depuis `nbody/` :

```bash
# 1. regarder quelle est la dernière version poussée
#    (onglet Packages du profil GitHub, ou :)
docker images ghcr.io/salio83/nbody-gateway

# 2. construire avec le nouveau tag (le dernier argument = le contexte = le dossier du service)
docker build -t ghcr.io/salio83/nbody-gateway:v2 gateway

# 3. tester en local avant de pousser
docker run --rm -p 3000:3000 ghcr.io/salio83/nbody-gateway:v2
curl localhost:3000/metrics

# 4. pousser
docker push ghcr.io/salio83/nbody-gateway:v2
```

Une image déjà construite peut recevoir un autre nom sans être reconstruite (même image, deux tags) :

```bash
docker tag ghcr.io/salio83/nbody-gateway:v2 ghcr.io/salio83/nbody-gateway:<autre-tag>
```

## Déployer la nouvelle version

1. Dans le manifeste du Deployment, remplacer le tag de l'image (`:v1` → `:v2`).
2. Appliquer le manifeste, puis suivre le déploiement :

```bash
kubectl rollout status deployment/<nom-du-deployment>
kubectl get pods
```

3. En cas de problème, revenir à la version précédente :

```bash
kubectl rollout undo deployment/<nom-du-deployment>
```

(puis remettre l'ancien tag dans le manifeste, pour que le fichier corresponde à ce qui tourne).

## Vérifications

- Le package est **public** (Package settings → Change visibility), sinon le cluster ne peut pas
  télécharger l'image → `ImagePullBackOff`.
- Le package est **lié au dépôt** (bouton « Connect Repository », ou label
  `org.opencontainers.image.source` dans le Dockerfile).
- L'image est bien téléchargeable depuis l'extérieur :

```bash
docker logout ghcr.io
docker pull ghcr.io/salio83/nbody-gateway:v2
```

## Erreurs fréquentes

| Message                                   | Cause                                        |
|-------------------------------------------|----------------------------------------------|
| `lstat …/Dockerfile: no such file`        | mauvais contexte : donner le dossier du service |
| `denied` / `permission_denied` au push    | token sans `write:packages`                  |
| `unauthorized`                            | pas connecté ou token expiré : `docker login` |
| `repository name must be lowercase`       | majuscule dans le nom de l'image             |
| pod en `ImagePullBackOff`                 | package privé, ou tag qui n'existe pas       |


lancer les conteneurs : 
docker run -d --name store   --network nbody -v nbody-data:/data ghcr.io/salio83/nbody-store:v1

docker run -d --name gateway --network nbody -p 3000:3000 -e STORE_URL=http://store:4000 ghcr.io/salio83/nbody-gateway:v2

docker run -d --name front   --network nbody -p 8080:80 -e GATEWAY_URL=http://gateway:3000 ghcr.io/salio83/nbody-front:v2

docker run -d --name worker-node --network nbody -p 9100:9100 -e GATEWAY_URL=http://gateway:3000 ghcr.io/salio83/nbody-worker-node:v1 

docker run -d --name worker-python --network nbody -p 9101:9100 \
  -e GATEWAY_URL=http://gateway:3000 ghcr.io/salio83/nbody-worker-python:v1

lancer les pods : 
kubectl apply -f k8s/front -f k8s/gateway -f k8s/store -f k8s/worker-python

changer le scale :
kubectl scale deploy nbody-worker-node --replicas=
 kubectl scale deploy nbody-worker-python --replicas=

stats : 
curl -s http://localhost/api/stats 