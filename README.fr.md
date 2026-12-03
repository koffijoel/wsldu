<div align="center">

# wsldu

**Trouve ce qui remplit ton disque WSL, fais le ménage, et rends vraiment l'espace à Windows.**

Interface terminal · interface web locale · Docker · compactage du VHDX en un clic · compatible agents IA · zéro dépendance

[![PyPI](https://img.shields.io/pypi/v/wsldu?color=0f7b6c)](https://pypi.org/project/wsldu/)
[![PyPI downloads](https://img.shields.io/pypi/dm/wsldu?label=t%C3%A9l%C3%A9chargements%20pypi)](https://pypistats.org/packages/wsldu)
[![Total PyPI downloads](https://img.shields.io/pepy/dt/wsldu?label=total%20pypi)](https://pepy.tech/projects/wsldu)
[![Release downloads](https://img.shields.io/github/downloads/koffijoel/wsldu/total?label=t%C3%A9l%C3%A9chargements%20releases)](https://github.com/koffijoel/wsldu/releases)
[![Python](https://img.shields.io/pypi/pyversions/wsldu)](https://pypi.org/project/wsldu/)
[![Tests](https://github.com/koffijoel/wsldu/actions/workflows/release.yml/badge.svg)](https://github.com/koffijoel/wsldu/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/github/license/koffijoel/wsldu)](LICENSE)

[Site](https://koffijoel.github.io/wsldu/fr/) · [Installation](#installation) · [Utilisation](#utilisation) · [Compactage](#rendre-lespace-à-windows) · [Mode IA](#mode-ia--lagent-propose-tu-décides) · [Soutenir](https://www.patreon.com/koffijoel) · [English](README.md)

<img src="docs/img/fr-home.png" alt="Interface web de wsldu : vue d'ensemble" width="860">

</div>

---

## L'histoire

Mon disque `C:` n'avait plus que quelques gigaoctets de libre. J'ouvre WSL, je trouve une pile de
vieux `node_modules`, d'images Docker et de caches, j'en supprime **des dizaines de gigaoctets**,
et je retourne sous Windows, soulagé.

**L'espace libre sur C: n'avait pas bougé. Pas d'un octet.**

C'est le fonctionnement de WSL 2 : chaque distribution vit dans un disque virtuel, `ext4.vhdx`, qui
**grossit tout seul mais ne rétrécit jamais**. Supprimer des fichiers libère de la place *dans*
Linux ; le fichier côté Windows garde pour toujours sa taille maximale.

Pour récupérer l'espace, il faut :
1. trouver où se trouve vraiment le `.vhdx`, y compris celui de Docker Desktop ;
2. lancer `fstrim` ;
3. arrêter WSL ;
4. compacter le fichier depuis un PowerShell **administrateur**, avec `Optimize-VHD` (Windows Pro)
   ou `diskpart` (Windows Famille).

Je l'ai fait à la main plusieurs fois, puis j'ai écrit **wsldu** pour que plus personne n'ait à le
faire.

## Ce que fait wsldu

| | |
|---|---|
| **Explorateur** | Arborescence des tailles façon WinDirStat. Ne déborde pas sur `/mnt/c`, gère les liens physiques et les montages liés. |
| **Gros fichiers** | Les 300 plus gros fichiers, à ouvrir ou supprimer en une touche ou un clic. |
| **Sélection multiple** | Coche (ou Maj+clic) autant de fichiers, dossiers ou objets Docker que tu veux, même dans des dossiers différents, et supprime-les en une fois. Dans le terminal : `espace` pour marquer, `d` pour supprimer. |
| **Régénérables** | `node_modules`, `.venv`, `target`, `__pycache__`, `.next`, `.gradle`… avec leur âge. Les noms ambigus sont vérifiés : `target` exige un `Cargo.toml` ou un `pom.xml`, `.venv` un `pyvenv.cfg`. |
| **Docker** | Images, conteneurs, volumes et cache de build, **rattachés au dossier du projet** concerné (labels compose, montages, nom). |
| **Nettoyage** | Environ 30 nettoyages en un clic, avec leur taille : apt, journald, pip, npm, yarn, pnpm, uv, cargo, go, maven, gradle, Playwright, HuggingFace, PyTorch, Keras, VS Code Server, prune Docker et Podman… Chacun affiche la commande exacte, et un avertissement quand c'est utile. |
| **Disques virtuels** | Chaque `.vhdx` WSL et Docker Desktop, avec sa taille sous Windows, l'espace utilisé dans Linux, et **ce que le compactage va rendre**. Compactage en un clic, interactif ou silencieux. |
| **Plan IA** | Un agent IA propose quoi supprimer, et **tu valides élément par élément**. |

Tout tourne en local. Français et anglais inclus, détectés automatiquement (y compris depuis la
langue de Windows). Douze langues sont fournies ; dix, ajoutées après l'anglais et le français, sont des traductions automatiques pas encore
relues par des locuteurs natifs : les corrections sont les bienvenues, et [n'importe quelle langue peut s'ajouter](#traductions) avec un simple
fichier JSON.

<table><tr>
<td><img src="docs/img/fr-explorer.png" alt="Explorateur"></td>
<td><img src="docs/img/fr-clean.png" alt="Nettoyages"></td>
</tr></table>

## Installation

wsldu tient dans un seul fichier d'environ 340 Ko. Il n'a besoin que de `python3`, déjà présent sur Ubuntu
et Debian dans WSL.

```sh
curl -fsSL https://raw.githubusercontent.com/koffijoel/wsldu/main/install.sh | sh
```

Le script télécharge la dernière release (`wsldu.pyz`, somme sha256 vérifiée) dans
`~/.local/bin/wsldu`.

<details><summary>Autres méthodes</summary>

```sh
# depuis Windows, avec Scoop : tourne dans ta distribution WSL par défaut
scoop bucket add wsldu https://github.com/koffijoel/wsldu
scoop install wsldu

# PyPI (pipx recommandé)
pipx install wsldu

# depuis un clone (mise à jour par git pull)
git clone https://github.com/koffijoel/wsldu && ln -s "$PWD/wsldu/bin/wsldu" ~/.local/bin/wsldu

# à la main
curl -fLo ~/.local/bin/wsldu https://github.com/koffijoel/wsldu/releases/latest/download/wsldu.pyz
chmod +x ~/.local/bin/wsldu
```
</details>

### Mises à jour

```sh
wsldu --update          # télécharge et installe la dernière release (sha256 vérifié)
wsldu --check-update    # dis-moi juste s'il y en a une
```

Au démarrage de l'interface terminal ou web, wsldu demande d'abord à GitHub si une nouvelle version existe (3 secondes au plus) et
propose de l'installer : une question dans le terminal, une boîte de dialogue dans le navigateur. Si tu acceptes, wsldu se met à jour et
redémarre. Cela marche pour l'installation en un seul fichier, et pour un dépôt git dans le terminal ; sinon, il affiche la commande. `WSLDU_NO_UPDATE_CHECK=1` désactive
la vérification. La CI publie
automatiquement une release pour chaque nouvelle version fusionnée dans `main`.

## Utilisation

```sh
wsldu                 # interface terminal sur /
sudo wsldu            # recommandé : voit aussi /var/lib/docker, /root, etc.
wsldu ~/projets       # n'importe quel dossier
wsldu --web           # le même outil dans ton navigateur
wsldu --report        # rapport texte ; --json pour les scripts ; --scan ~ pour inclure les dossiers
wsldu --diff ~        # ce qui a grossi depuis la dernière analyse ; --since 7d ou --since 2026-12-01
wsldu --compact       # rendre l'espace à Windows (voir plus bas)
wsldu --doctor        # vérifier l'installation (--json pour les scripts) ; noms d'utilisateur masqués, à coller dans une issue
```

### Interface terminal

| Touche | Action |
|---|---|
| `1` à `8` ou `Tab` | changer d'onglet |
| flèches, `j` / `k` | se déplacer |
| `Entrée` | ouvrir |
| `espace` | marquer (sélection multiple) |
| `d` | supprimer l'élément courant ou les éléments marqués (toujours avec confirmation) |
| `w` | ouvrir l'interface web |
| `r` | rescanner |
| `?` | aide |
| `q` | quitter |

### Qu'est-ce qui a grossi ?

Chaque analyse des interfaces terminal et web, et chaque `wsldu --diff`, laisse un petit relevé de la taille des
dossiers (10 Mo et plus) dans `~/.local/state/wsldu/history`. L'onglet « Évolution » compare l'analyse en cours avec
l'un d'eux. Les relevés ne quittent jamais ta machine, toi seul peux les lire, et l'historique est limité à 20 Mo.
`wsldu --clear-history` le supprime. Les analyses faites avec et sans `sudo` sont séparées, car elles ne voient pas
les mêmes fichiers.

### Interface web

`wsldu --web` démarre un petit serveur local et ouvre ton navigateur Windows dessus.

- Il écoute uniquement sur `127.0.0.1` ; WSL le transmet à Windows.
- Chaque lancement crée un jeton d'accès aléatoire, inclus dans l'URL.
- L'en-tête `Host` est vérifié, ce qui bloque les attaques par DNS rebinding.
- Il n'utilise que la bibliothèque standard Python : pas de framework, pas de CDN.

La vue d'ensemble montre ce qui peut être rendu à Windows, 30 jours d'historique et ce qui a grossi. L'explorateur propose
une carte, une liste et les plus gros fichiers. `Ctrl+K` cherche une page ou un dossier, `Ctrl+B` replie le menu. L'interface
s'adapte aussi aux petites fenêtres.

Options : `--port`, `--no-browser`, `--lang CODE`. Pour l'arrêter : bouton **Quitter** ou
`Ctrl+C`.

## Rendre l'espace à Windows

```sh
wsldu --compact                 # demande confirmation dans une fenêtre PowerShell admin
wsldu --compact --yes           # silencieux : aucune question, fenêtre cachée, notification Windows à la fin
wsldu --compact --disk Ubuntu   # seulement certains disques (nom ou chemin .vhdx, répétable)
wsldu --compact --dry-run       # montrer les disques, le gain estimé et ce qui sera arrêté ; ne rien changer
wsldu --estimate Debian         # gain pour une autre distro ; la démarre si elle est arrêtée
wsldu --alert 20                # notification Windows sous 20 Go libres ; --alert off la retire
```

Le gain est estimé pour les distros en marche. Une distro arrêtée n'est démarrée que si tu le demandes. Le gain du disque de Docker
Desktop est inconnu.

Ce qui se passe :

1. `fstrim` marque les blocs libérés. wsldu le lance en root via `wsl.exe -u root`, sans mot de
   passe sudo.
2. Windows affiche une **invite UAC** : le compactage demande les droits administrateur.
3. Un script PowerShell arrête WSL (`wsl --shutdown`) et attend que les disques soient libérés.
4. Si Docker Desktop tourne, le script le ferme et le relance à la fin.
5. Chaque disque est compacté avec `Optimize-VHD`, ou avec `diskpart` sans les outils Hyper-V.
6. Le résultat est écrit dans `%LOCALAPPDATA%\wsldu\last-compact.json`, et wsldu l'affiche au
   lancement suivant.

> **WSL est arrêté pendant le compactage**, avec tous les terminaux, éditeurs et conteneurs.
> Enregistre ton travail avant, et sauvegarde tes données importantes : les fichiers des disques
> virtuels sont modifiés.

### Alerte de disque presque plein

Désactivée par défaut. `wsldu --alert 20`, ou la page « Réglages », installe une tâche planifiée Windows (`wsldu-alert`, sans droits
administrateur) qui vérifie toutes les 2 heures les lecteurs de tes disques virtuels. Sous le seuil, elle affiche une notification avec le
gain estimé, une fois par jour au plus, même quand WSL est arrêté. Elle lit seulement des tailles et ne compacte jamais rien.
`wsldu --alert off` retire la tâche et ses fichiers.

### Mode totalement silencieux (aucune invite)

L'invite UAC est une barrière de sécurité de Windows : un script ne peut pas la contourner. La
méthode standard et explicite consiste à créer une tâche planifiée que tu approuves **une seule
fois** :

```sh
wsldu --install-task     # une invite UAC maintenant
wsldu --compact --yes    # désormais : aucune invite, aucune fenêtre, juste une notification
wsldu --uninstall-task   # la retirer
```

La tâche `wsldu-compact` lance `C:\ProgramData\wsldu\compact.ps1` avec les privilèges les plus
élevés.

- **Script réservé aux administrateurs.** Seuls les administrateurs peuvent modifier ce dossier, donc
  un processus utilisateur ne peut pas remplacer le script par autre chose.
- **Version contrôlée.** Le script porte sa version, et wsldu te prévient quand la tâche installée
  est obsolète.
- **Aucun code Linux en mode élevé.** Le script élevé n'exécute jamais de code venant de tes
  distros : il se contente de `wsl --shutdown`.

Tu peux aussi la lancer depuis Windows : `schtasks /run /tn wsldu-compact`.

## Mode IA : l'agent propose, tu décides

N'importe quel agent IA installé sur ta machine (Claude Code, Codex, Gemini CLI, Cursor…) peut
analyser ton disque et **proposer** quoi supprimer. L'agent ne supprime jamais rien lui-même :

1. il lit `wsldu --report --json --scan ~` : dossiers, gros fichiers, régénérables avec leur âge,
   caches, objets Docker, disques virtuels ;
2. il écrit un plan, `~/wsldu-plan.json`, avec une raison pour chaque élément ;
3. **tu** le valides élément par élément, dans le terminal ou dans le navigateur avec des cases à
   cocher :

```sh
wsldu --apply ~/wsldu-plan.json        # o / n / tout / quitter pour chaque élément
wsldu --web --plan ~/wsldu-plan.json   # cases à cocher, « Appliquer la sélection »
```

Chaque élément est revérifié sur la machine avant d'être affiché. wsldu refuse les chemins système
protégés, les fichiers disparus, les nettoyages inconnus et les identifiants Docker invalides.
**Il n'existe volontairement aucun moyen d'appliquer un plan sans validation humaine.**

<img src="docs/img/fr-plan.png" alt="Validation d'un plan IA dans l'interface web" width="860">

Installer le skill pour Claude Code :

```sh
wsldu --install-skill        # -> ~/.claude/skills/wsldu/SKILL.md
```

Puis demande à l'agent : *« mon disque WSL est plein, qu'est-ce que je peux supprimer ? »*. Pour
les autres agents, indique-leur [`wsldu/skill/SKILL.md`](wsldu/skill/SKILL.md) ou
[`AGENTS.md`](AGENTS.md).

### Assistant dans l'interface web

Réglages > Assistant IA connecte Claude ou OpenAI avec ta propre clé API (l'usage t'est facturé par le fournisseur), un serveur compatible avec
OpenAI (LM Studio, vLLM, Mistral, OpenRouter...), ou un modèle qui tourne sur ce PC avec Ollama. Il est désactivé par défaut. Sauf avec Ollama, tes messages et les noms et tailles des dossiers, des disques et des objets Docker sont envoyés au
fournisseur, jamais le contenu des fichiers. La clé est gardée dans `~/.config/wsldu/ai-key`, lisible par toi seul. **Le modèle n'a aucun outil
pour supprimer** : il affiche des cartes, wsldu vérifie chaque élément et c'est toi qui cliques. Les réponses peuvent être fausses, surtout avec
les petits modèles locaux.

### Serveur MCP

Les agents qui parlent le [Model Context Protocol](https://modelcontextprotocol.io) peuvent utiliser wsldu directement. Pour Claude Code :

```sh
claude mcp add wsldu -- wsldu --mcp
```

Autres clients : commande `wsldu`, argument `--mcp`, transport stdio. Les outils sont `disk_overview`, `scan_folder`, `what_grew` et
`propose_plan`. Ils lisent, et écrivent un seul fichier de plan (`~/wsldu-mcp-plan.json`). **Aucun outil ne peut supprimer, appliquer un
plan ou compacter** : tu relis le plan comme ci-dessus. L'agent voit les noms des dossiers et fichiers qu'il analyse, et les envoie à son modèle.

<details><summary>Format du plan</summary>

```json
{
  "wsldu_plan": 1,
  "author": "Claude Code",
  "summary": "Libérer ~12 Go : vieux node_modules, caches pip/npm, images Docker pendantes",
  "items": [
    {"type": "path", "path": "/home/moi/vieille-app/node_modules", "reason": "pas modifié depuis 412 jours"},
    {"type": "cleanup", "id": "pip-cache", "reason": "cache pip, re-téléchargé à la demande"},
    {"type": "docker", "kind": "image", "id": "4f2a9c1e7b3d", "reason": "image pendante"}
  ]
}
```
</details>

## Règles de nettoyage et exclusions

La page « Règles » de l'interface web, ou `~/.config/wsldu/config.json`, contient tes règles et les dossiers à ne jamais proposer :

```json
{
  "rules": [
    {"name": "node_modules oubliés", "match": "node_modules", "days": 60, "min_mb": 0, "on": true},
    {"name": "Vieux téléchargements", "match": "~/Downloads/*", "days": 90, "min_mb": 100, "on": true}
  ],
  "never": ["~/projects/shop"]
}
```

- `match` est un nom (`node_modules`, `*.iso`) ou un chemin complet avec un `/`. Les fichiers de moins de 1 Mo ne sont pas examinés un par un.
- `days` : rien à l'intérieur n'a été modifié depuis ce nombre de jours, vérifié sur le disque réel. `min_mb` : la taille minimale.
- **Une règle ne supprime jamais rien.** Elle écrit un plan, à relire dans l'interface web ou avec `wsldu --apply`. Depuis un
  terminal : `wsldu --rules ~`.
- `never` cache un dossier, son contenu et les dossiers qui le contiennent de toutes les propositions, et les refuse dans tous les
  plans, y compris ceux des agents IA. La liste couvre les fichiers et dossiers, pas les objets Docker. Tu peux toujours supprimer à la
  main dans l'explorateur.
- Si ce fichier est abîmé, rien n'est proposé tant qu'il n'est pas réparé.

## Sécurité

- **Toujours une confirmation.** Chaque suppression la demande, en affichant le chemin ou la
  commande exacte.
- **Corbeille avec annulation.** Les fichiers et dossiers peuvent aller dans une corbeille (`~/.local/share/wsldu/trash`) et être
  restaurés à leur emplacement d'origine. Elle fonctionne sur le système de fichiers de ton dossier personnel. L'espace n'est
  libéré qu'à la purge : à la main, ou après 7 jours quand wsldu tourne. `wsldu --trash` la liste, `--restore ID` remet un élément,
  `--empty-trash` la vide. Les objets Docker et les nettoyages n'y passent jamais : ils sont définitifs.
- **Chemins protégés, toujours refusés :**
  - les dossiers système (`/`, `/usr`, `/etc`, `/var/lib/docker`…) ;
  - ton dossier home lui-même, ainsi que `~/.ssh`, `~/.gnupg` et `~/.config` ;
  - les lecteurs Windows.
- **Identifiants Docker validés.** Ils sont contrôlés avant usage, et les commandes sont construites
  sans risque d'injection.
- **Interface web locale.** Elle écoute uniquement en local, exige un jeton aléatoire différent à
  chaque lancement, et vérifie l'en-tête `Host`.
- **Root uniquement si nécessaire.** Les commandes qui en ont besoin passent par `sudo`. Sans
  terminal (interface web), elles passent par `wsl.exe -u root` : la distro t'appartient, donc
  aucun mot de passe n'est demandé.

## Performances

wsldu parcourt le disque avec `os.scandir`. Il démarre sur un seul thread et n'en ajoute (jusqu'à
8) que tant que le disque est le goulot d'étranglement. Quand le cache est chaud, les threads Python
ne font qu'ajouter de la contention.

| 1,53 M fichiers, 280 k dossiers | cache chaud | cache froid |
|---|---|---|
| un seul thread | 12,3 s | 262 s |
| **wsldu (adaptatif)** | **10,8 à 16,6 s** | **116 s (×2,25)** |
| `du -sx` (C, référence) | 3,9 s | n/a |

Le dernier résultat est gardé (`~/.cache/wsldu/scan`, privé, 30 jours au plus) et affiché tout de suite au démarrage suivant, avec
son âge, jusqu'à ce que la nouvelle analyse le remplace. Avant une suppression, la taille réelle est remesurée ; un dossier qui a
beaucoup grossi depuis est refusé jusqu'à la fin de l'analyse. La toute première analyse n'a rien à montrer : les autres onglets
restent utilisables pendant ce temps.

## FAQ

**Pourquoi pas `wsl --manage <distro> --set-sparse true` ?** Les VHD « sparse » rétrécissent tout
seuls, mais Microsoft documente des risques de corruption et ce réglage n'est pas activé par défaut.
Le compactage manuel utilise les outils de Microsoft (`Optimize-VHD` ou `diskpart`), et c'est toi qui
choisis quand le lancer. Sauvegarde d'abord tes données importantes.

**Windows Famille ?** C'est supporté : wsldu utilise `diskpart` quand `Optimize-VHD` (Hyper-V) n'est
pas disponible.

**Docker Desktop ?** Ses disques (`docker_data.vhdx` ou l'ancien `ext4.vhdx`) sont détectés et
compactés eux aussi. Ses images apparaissent dans l'onglet Docker quand l'intégration WSL est
activée pour ta distro.

**WSL 1 ?** Les distros WSL 1 n'ont pas de disque virtuel : l'analyse et le nettoyage fonctionnent,
le compactage est inutile.

**Configuration ?**

| Variable | Effet |
|---|---|
| `WSLDU_LANG` | Forcer la langue (`en`, `fr`, `es`, `zh`... ; `wsldu --list-langs` les liste). |
| `WSLDU_PROJECTS` | Dossiers racines des projets, séparés par `:`. Ils servent à rattacher les objets Docker à leur projet. |
| `WSLDU_THREADS` | Nombre maximal de threads pour l'analyse. |
| `WSLDU_NO_UPDATE_CHECK=1` | Ne pas chercher de mise à jour. |
| `WSLDU_TRASH_DAYS=30` | Durée de conservation dans la corbeille (7 par défaut ; `0` la désactive). |
| `WSLDU_NO_HISTORY=1` | Ne pas enregistrer ni lire l'historique et les analyses en cache (comme `--no-history`). |

## Guides

Pas à pas, avec ou sans wsldu :

- [Réduire ext4.vhdx et récupérer l'espace disque de WSL 2 sous Windows](https://koffijoel.github.io/wsldu/fr/guides/reduire-ext4-vhdx-wsl/)
- [docker_data.vhdx énorme : libérer l'espace disque de Docker sous Windows](https://koffijoel.github.io/wsldu/fr/guides/docker-desktop-vhdx-trop-gros/)
- [Disque WSL plein ? Trouver ce qui prend la place dans Ubuntu sous Windows](https://koffijoel.github.io/wsldu/fr/guides/disque-wsl-plein/)

## Contribuer

Les issues et pull requests sont bienvenues : voir la [roadmap](ROADMAP.md) (en anglais) et les
[good first issues](https://github.com/koffijoel/wsldu/issues?q=is%3Aopen+label%3A%22good+first+issue%22). wsldu n'a aucune dépendance et doit le rester.

```sh
python3 -m unittest discover -s tests   # tests
python3 tools/i18n_check.py             # état de chaque langue de wsldu/locales/
python3 tools/build_pyz.py              # construit dist/wsldu.pyz
```

## Traductions

Tous les textes de wsldu viennent de `wsldu/locales/<code>.json` : l'interface terminal, l'interface
web, la CLI et le script PowerShell de compactage. Les clés sont les textes anglais, les valeurs leur
traduction :

```json
{
  "_meta": { "name": "Deutsch", "english_name": "German", "authors": ["Ton nom"] },
  "Delete": "Löschen",
  "{n} biggest files": "Die {n} größten Dateien"
}
```

- **Utiliser ta langue tout de suite**, sans attendre une version : place le fichier dans
  `~/.config/wsldu/locales/<code>.json`. Il permet aussi de corriger quelques entrées d'une langue
  existante.
- **La partager avec tout le monde** : génère un modèle, traduis-le, puis ouvre une pull request.

  ```sh
  python3 tools/i18n_check.py --new de Deutsch German   # wsldu/locales/de.json, tous les textes à traduire
  python3 tools/i18n_check.py de                         # ce qui manque ou est cassé
  ```

- **Règles** :
  - garde les `{placeholders}` exactement comme dans la clé ;
  - une valeur vide signifie « pas encore traduit » : le texte anglais s'affiche à la place ;
  - `"B KB MB GB TB"` contient les unités de taille (en français : `o Ko Mo Go To`).
- **Codes de langue** : `de`, `pt-BR`, `zh-Hans`… wsldu associe `pt_BR.UTF-8` à `pt-BR`, puis à
  `pt`. Pour choisir une langue : `--lang` ; pour les lister : `--list-langs`. L'interface web a
  aussi un sélecteur de langue.

Pour publier une version : incrémente `__version__` dans `wsldu/__init__.py` et ajoute une section
au `CHANGELOG.md`. Une fois la modification arrivée sur `main`, la CI crée le tag et publie la
release.

## Soutenir

wsldu est gratuit et le restera. S'il a sauvé ton disque (ou ton après-midi), tu peux soutenir mon travail sur
**[Patreon](https://www.patreon.com/koffijoel)**. Les étoiles, issues et pull requests aident beaucoup aussi.

## Licence

[MIT](LICENSE)
