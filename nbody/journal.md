17/11, branche feat/premiere_seance)

1. Récupération du code : importation du dépôt GitLab dans nbody/ avec son historique (subtree « Squashed… » puis « Merge… »), dépo pousser pour initialiser 

2. Gateway conteneurisée :
   - gateway/Dockerfile (base node:22-alpine).
   - ajout des variables d'environnment du gateway dans le dockerfile

3. Image construite : gateway:latest, aussi taguée ghcr.io/salio83/nbody-gateway:v1

5. Cluster : rien n'est encore déployé dans projet-nbody.