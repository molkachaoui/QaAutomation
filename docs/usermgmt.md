# Application web User Management — description pour les agents

Application web (Flask, SQLite) lancée avec `python -m usermgmt` sur http://127.0.0.1:5001.
Les tests automatisés (Playwright) la démarrent eux-mêmes, en mode test, avec une base temporaire
réinitialisée avant chaque test.

## Données de test

- Utilisateur de référence, présent après chaque réinitialisation :
  nom `Utilisateur Test`, email `user@test.com`, mot de passe `Test123!`.
- Les emails sont comparés sans tenir compte de la casse (`USER@TEST.COM` = `user@test.com`).

## Pages

| URL | Accès | Rôle |
|---|---|---|
| `/login` | public | connexion (champs email, mot de passe ; bouton « Se connecter ») |
| `/register` | public | inscription (champs nom, email, mot de passe ; bouton « Créer mon compte ») |
| `/dashboard` | connecté | tableau de bord : « Bienvenue, <nom> », liens Profil et Déconnexion |
| `/profile` | connecté | profil : nom et email affichés, formulaire de modification du nom |
| `/` | public | redirige vers `/dashboard` si connecté, sinon vers `/login` |

Une page réservée ouverte sans être connecté redirige vers `/login` avec le message
« Veuillez vous connecter pour accéder à cette page. ».

## Règles et messages (textes exacts affichés)

Connexion :
- succès : redirection vers `/dashboard` qui affiche « Bienvenue, <nom> » ;
- email vide : « L'email est obligatoire. » ; mot de passe vide : « Le mot de passe est obligatoire. » ;
- email mal formé : « Le format de l'email est invalide. » ;
- email inconnu OU mot de passe faux : « Email ou mot de passe incorrect. » (message identique,
  pour ne pas révéler si le compte existe).

Inscription :
- nom obligatoire (« Le nom est obligatoire. »), 80 caractères au plus ;
- email obligatoire, format valide, unique : « Cet email est déjà utilisé. » ;
- mot de passe obligatoire, 8 caractères au moins :
  « Le mot de passe doit contenir au moins 8 caractères. » (7 caractères refusé, 8 accepté) ;
- succès : redirection vers `/login` avec « Compte créé avec succès. Vous pouvez vous connecter. ».

Profil :
- affiche le nom et l'email de l'utilisateur connecté ; l'email n'est pas modifiable ;
- nom vide : « Le nom est obligatoire. » ;
- succès : « Profil mis à jour. » et le nouveau nom apparaît aussi sur le tableau de bord.

Déconnexion : bouton « Déconnexion » (POST `/logout`), retour à `/login` avec « Vous êtes déconnecté. ».

## Sélecteurs stables (attribut data-testid)

login-email, login-password, login-submit, login-error, error-email, error-password, error-name,
register-name, register-email, register-password, register-submit, welcome, nav-profile,
nav-dashboard, profile-name, profile-email, profile-name-input, profile-submit,
flash-success, flash-error.
