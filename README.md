# Synchroniser deux dossiers cloud sur macOS

CloudFolderSync relie un dossier local d’iCloud Drive à un dossier de Google Drive pour ordinateur. Les clients Apple et Google assurent le transfert vers leurs serveurs. La synchronisation fonctionne dans la session utilisateur du Mac, à l’ouverture puis toutes les cinq minutes environ lorsque le Mac est éveillé.

## Pourquoi une application macOS ?

Dans notre essai, le même script voyait ses fichiers dans le Terminal et recevait « Operation not permitted » sous launchd. Le premier inventaire ignorait les erreurs de parcours et renvoyait zéro fichier. Un code de sortie nul ne prouvait donc rien.

L’agent ouvre désormais une application locale via Launch Services. Celle-ci déclare [la raison de l’accès aux fichiers cloud](https://developer.apple.com/documentation/bundleresources/information-property-list/nsfileproviderdomainusagedescription) et lance uniquement le script embarqué via Python en mode isolé. macOS peut demander une autorisation par fournisseur à l’application. La portée du consentement système peut dépasser les deux dossiers que le script traite. Aucun accès complet au disque n’est demandé. La signature locale sert à cette installation sur ce Mac.

## Avant de commencer

- Disposer d’iCloud Drive et de Google Drive pour ordinateur, avec les fichiers disponibles localement. Vérifier les comptes et les partages.
- Vérifier les outils avec `/usr/bin/python3 --version` et `xcrun --find clang`. Le projet utilise Python 3.9 ou ultérieur et les outils de développement Apple.
- Prévoir une sauvegarde indépendante. Le programme répercute les suppressions. Commencer par deux dossiers d’essai, distincts et non imbriqués. Le dossier d’état doit être séparé des deux.
- Lancer les commandes depuis la racine du projet. Les exemples supposent une nouvelle installation avec une seule paire de dossiers.

## Installer et contrôler

```sh
/usr/bin/python3 test_sync.py -v
/usr/bin/python3 build.py
base="$HOME/Library/Application Support/CloudFolderSync"
mkdir -p "$base"
chmod 700 "$base"
cp -n config.example.json "$base/config.json"
open -e "$base/config.json"
```

Remplacer les trois chemins de l’exemple par des chemins absolus. Dans le Finder, sélectionner le dossier puis utiliser ⌥⌘C pour copier son chemin. Conserver les éventuels espaces finaux. Enregistrer le JSON. Les deux dossiers doivent déjà exister. Créer leurs repères uniquement lors de l’installation initiale, après vérification des chemins.

```sh
/usr/bin/python3 - <<'PY'
from pathlib import Path
import json
base = Path.home() / "Library/Application Support/CloudFolderSync"
config = json.loads((base / "config.json").read_text())
folders = [Path(config[k]).expanduser() for k in ("source", "destination")]
assert all(p.is_dir() for p in folders)
for p in folders:
    (p / ".cloud-sync-root").touch(exist_ok=False)
PY
open -W "$HOME/Applications/CloudFolderSync.app" --args --check
cat "$base/result.txt"
tail -n 3 "$base/execution.log"
```

Autoriser CloudFolderSync à accéder aux fournisseurs demandés. Le mode `--check` lit les inventaires et écrit ses journaux sans copier ni supprimer de documents. Vérifier la date, le code et les deux compteurs. Si le sélecteur système grise les dossiers pour Python, quitter ce sélecteur et utiliser la demande de l’application.

Quand les inventaires attendus sont visibles, lancer une première fusion, puis installer l’agent. Le premier passage copie les fichiers présents d’un seul côté. Un même chemin avec deux contenus différents déclenche un conflit.

```sh
open -W "$HOME/Applications/CloudFolderSync.app"
cat "$base/result.txt"
tail -n 3 "$base/execution.log"
```

Si le résultat est correct, activer la planification avec les commandes suivantes.

```sh
mkdir -p "$HOME/Library/LaunchAgents"
agent="$HOME/Library/LaunchAgents/local.cloudfoldersync.plist"
/usr/bin/python3 - <<'PY'
from pathlib import Path
import plistlib
agent = plistlib.loads(Path("launch-agent.example.plist").read_bytes())
agent["ProgramArguments"][-1] = str(Path.home() / "Applications/CloudFolderSync.app")
path = Path.home() / "Library/LaunchAgents/local.cloudfoldersync.plist"
with path.open("xb") as stream:
    plistlib.dump(agent, stream)
PY
plutil -lint "$agent"
launchctl bootstrap "gui/$(id -u)" "$agent"
launchctl print "gui/$(id -u)/local.cloudfoldersync"
```

## Fonctionnement et restauration

Le programme parcourt les sous-dossiers. Il compare le contenu de chaque fichier ordinaire au dernier état commun de son chemin relatif. Les tailles, dates de modification et dates de changement des métadonnées permettent de réutiliser les empreintes SHA-256. Un verrou exclut les passages simultanés.

| Situation depuis le dernier état commun | Décision |
| --- | --- |
| Ajout ou modification d’un côté | Copie temporaire, contrôle SHA-256 puis renommage. Sauvegarde préalable en cas de remplacement. |
| Suppression d’un côté, autre version inchangée | Sauvegarde vérifiée puis retrait de la copie restante. |
| Modifications divergentes, ou suppression face à une modification | Conflit dans le journal. Chaque version encore présente reste à sa place. |
| Erreur de parcours, repère absent, lien symbolique ou inventaire vide après au moins deux fichiers suivis | Arrêt du passage. Vérifier les deux dossiers avant toute reprise. |

Les dossiers vides ne sont pas reproduits. Les fichiers techniques du Finder, les repères et certains fichiers temporaires sont exclus. Un renommage est traité comme un ajout et une suppression. Le programme ne gère pas les documents Google natifs comme des exports Office. Les opérations portent sur des fichiers individuels. Une erreur tardive peut laisser des copies déjà effectuées.

Pour suspendre les prochains passages, exécuter `launchctl bootout "gui/$(id -u)/local.cloudfoldersync"`. Attendre la fin de toute copie en cours. Pour un arrêt durable, déplacer aussi le plist hors de LaunchAgents.

En cas de conflit, mettre à l’abri les versions disponibles hors des dossiers synchronisés. Placer le contenu retenu au même chemin de part et d’autre. Pour restaurer un fichier supprimé, copier sa sauvegarde depuis `data_directory/backups/<horodatage>/<côté>/` sous un nouveau nom dans l’un des dossiers. Relancer avec `launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.cloudfoldersync.plist"`. Les sauvegardes sont locales, sans purge automatique.

## Vérification après installation

Créer un fichier témoin distinct dans chaque dossier après le premier passage. Attendre le prochain déclenchement. Contrôler leur contenu des deux côtés et leur présence dans Drive sur le Web. Supprimer ensuite un témoin de chaque côté, vérifier la propagation puis le contenu des sauvegardes. Les transferts cloud peuvent prendre plus de temps que le cycle local.

Le code de sortie de l’agent concerne la commande `open`. Vérifier aussi l’horodatage de `result.txt` et le détail dans `execution.log`. Le moteur indique 0 pour un passage réussi, 1 pour un conflit et 2 pour une erreur de synchronisation gérée. Le fichier `sync.log` et les sauvegardes se trouvent dans `data_directory`. Garder privés la configuration réelle, les journaux, les sauvegardes et `state.json`, qui contiennent des informations sur les fichiers.

## Validation sur Mac

Deux passages déclenchés par le minuteur à 45 secondes d’intervalle ont copié les témoins dans les deux sens puis propagé leur suppression. Les deux sauvegardes correspondaient aux contenus de départ. Le contrôle en ligne a confirmé l’apparition puis le retrait des témoins dans Google Drive. Après retour à 300 secondes, le passage au chargement de l’agent s’est terminé sans conflit. Les empreintes des fichiers locaux concordaient. La comparaison avec Google Drive en ligne portait sur les chemins et les tailles. Le service iCloud distant n’a pas été vérifié séparément.

## Licence

Ce projet est distribué sous [licence MIT](LICENSE). Conservez la mention de copyright et le texte de la licence dans toute copie ou partie substantielle du logiciel.

## Contrôle automatisé

Depuis la racine du dépôt, lancer `python3 -m unittest discover`. Les tests utilisent des données fictives.

## Assistance par IA

OpenAI Codex a contribué à la rédaction ou à la revue de ce projet. L’auteur reste responsable des choix techniques et de la publication.
