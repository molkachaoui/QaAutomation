## Authentification
L'utilisateur se connecte à l'application avec son email et son mot de passe depuis la page /login.

Critères d'acceptation :
- avec des identifiants valides, l'utilisateur est redirigé vers le tableau de bord qui affiche « Bienvenue, <nom> » ;
- avec un mot de passe incorrect ou un email inconnu, le message « Email ou mot de passe incorrect. » s'affiche et l'utilisateur reste sur /login ;
- l'email et le mot de passe sont obligatoires ; un email mal formé est refusé (« Le format de l'email est invalide. »).

## Inscription
Un visiteur crée un compte depuis la page /register en saisissant son nom, son email et un mot de passe.

Critères d'acceptation :
- une inscription valide affiche « Compte créé avec succès. Vous pouvez vous connecter. » et le nouveau compte permet de se connecter ;
- un email déjà utilisé est refusé (« Cet email est déjà utilisé. »), sans tenir compte de la casse ;
- le mot de passe doit contenir au moins 8 caractères (7 caractères refusé) ;
- le nom, l'email et le mot de passe sont obligatoires.

## Profil utilisateur
L'utilisateur connecté consulte et modifie son profil depuis la page /profile.

Critères d'acceptation :
- la page affiche le nom et l'email de l'utilisateur connecté ;
- la modification du nom affiche « Profil mis à jour. » et le nouveau nom apparaît sur le tableau de bord ;
- un visiteur non connecté qui ouvre /profile est redirigé vers /login.
