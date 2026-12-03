"""Texts of the website that answer what people search for: three guides and the FAQ, in English and French.

Each guide explains the manual way first, with Microsoft's own tools, and wsldu second. Bodies are trusted HTML.
"""
REPO = "https://github.com/koffijoel/wsldu"
MS_SIZE = "https://learn.microsoft.com/windows/wsl/disk-space"

FIND = ("Get-ChildItem HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Lxss |\n  ForEach-Object { Get-ItemProperty $_.PSPath } |\n"
        "  Select-Object DistributionName, BasePath")
DISKPART = ('diskpart\nselect vdisk file="C:\\path\\to\\ext4.vhdx"\nattach vdisk readonly\ncompact vdisk\ndetach vdisk\nexit')
OPTIMIZE = 'Optimize-VHD -Path "C:\\path\\to\\ext4.vhdx" -Mode Full'
INSTALL = "curl -fsSL https://raw.githubusercontent.com/koffijoel/wsldu/main/install.sh | sh"


def pre(s):
    return "<pre><code>" + s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;") + "</code></pre>"


# Code blocks, outside the f-strings: before Python 3.12 those cannot hold a "#" or a backslash.
C1 = pre(FIND)
C2 = pre("sudo fstrim -av")
C3 = pre("wsl --shutdown")
C4 = pre(DISKPART)
C5 = pre(OPTIMIZE)
C6 = pre(INSTALL + "\n" + "wsldu --compact --dry-run   # what would happen, nothing is changed" + "\n" + "wsldu --compact")
C7 = pre(FIND)
C8 = pre("sudo fstrim -av")
C9 = pre("wsl --shutdown")
C10 = pre(DISKPART)
C11 = pre(OPTIMIZE)
C12 = pre(INSTALL + "\n" + "wsldu --compact --dry-run   # ce qui se passerait, rien n'est modifié" + "\n" + "wsldu --compact")
C13 = pre("docker system df        # summary" + "\n" + "docker system df -v     # every image, container and volume")
C14 = pre("docker builder prune       # build cache: next builds are slower" + "\n" + "docker container prune     # every stopped container" + "\n" + "docker image prune         # images without a tag" + "\n" + "docker image prune -a      # every unused image: pulled or rebuilt later" + "\n" + "docker volume prune        # unused volumes: possible data loss")
C15 = pre(DISKPART.replace("C:" + "\\" + "path" + "\\" + "to" + "\\" + "ext4.vhdx", "C:" + "\\" + "Users" + "\\" + "you" + "\\" + "AppData" + "\\" + "Local" + "\\" + "Docker" + "\\" + "wsl" + "\\" + "disk" + "\\" + "docker_data.vhdx"))
C16 = pre(INSTALL + "\n" + "wsldu --web")
C17 = pre("docker system df        # résumé" + "\n" + "docker system df -v     # chaque image, conteneur et volume")
C18 = pre("docker builder prune       # cache de build : les prochains builds sont plus lents" + "\n" + "docker container prune     # tous les conteneurs arrêtés" + "\n" + "docker image prune         # images sans étiquette" + "\n" + "docker image prune -a      # toutes les images inutilisées : à retélécharger ou reconstruire" + "\n" + "docker volume prune        # volumes inutilisés : perte de données possible")
C19 = pre(DISKPART.replace("C:" + "\\" + "path" + "\\" + "to" + "\\" + "ext4.vhdx", "C:" + "\\" + "Users" + "\\" + "toi" + "\\" + "AppData" + "\\" + "Local" + "\\" + "Docker" + "\\" + "wsl" + "\\" + "disk" + "\\" + "docker_data.vhdx"))
C20 = pre(INSTALL + "\n" + "wsldu --web")
C21 = pre("df -h /                                                  # how full the Linux side is" + "\n" + "sudo du -xh / --max-depth=2 2>/dev/null | sort -h | tail -30   # biggest folders")
C22 = pre(INSTALL + "\n" + "wsldu --web          # in the browser" + "\n" + "wsldu --diff ~       # what grew since the last scan")
C23 = pre("df -h /                                                  # remplissage côté Linux" + "\n" + "sudo du -xh / --max-depth=2 2>/dev/null | sort -h | tail -30   # plus gros dossiers")
C24 = pre(INSTALL + "\n" + "wsldu --web          # dans le navigateur" + "\n" + "wsldu --diff ~       # ce qui a grossi depuis la dernière analyse")

GUIDES = [
    dict(
        en=dict(slug="shrink-wsl-ext4-vhdx", title="How to shrink ext4.vhdx and get WSL 2 disk space back on Windows",
                desc="ext4.vhdx does not shrink when you delete files in WSL 2. How to find it and compact it with fstrim, diskpart or Optimize-VHD on "
                     "Windows 10 and 11, Home or Pro.",
                short="Shrink ext4.vhdx",
                body=f"""
<p class="lead2">You deleted gigabytes inside WSL, but the free space on C: did not move. Here is why, and how to get it back on Windows 10 and 11.</p>
<h2>Why ext4.vhdx does not shrink</h2>
<p>WSL 2 stores each distribution in a virtual disk file, <code>ext4.vhdx</code>. By default the file grows when Linux writes data, and keeps its size
when you delete it. Deleting frees space inside Linux, not on Windows. The file has to be compacted. Microsoft documents how the disk works in
<a href="{MS_SIZE}">How to manage WSL disk space</a>.</p>
<p><strong>Before you start:</strong> compacting stops every distribution and container, and modifies the virtual disk file. Save your work and back
up what matters, for example with <code>wsl --export</code>.</p>
<h2>1. Find the file</h2>
<p>In PowerShell, list the folder of each distribution. The file is <code>ext4.vhdx</code> in that folder:</p>
{C1}
<h2>2. Mark the freed blocks</h2>
<p>Inside the distribution:</p>
{C2}
<h2>3. Stop WSL</h2>
<p>In PowerShell. Close Docker Desktop first if you use it, because it starts WSL again:</p>
{C3}
<h2>4. Compact the disk</h2>
<p><strong>Windows Home, or any edition:</strong> open a terminal as administrator and use diskpart, with the path found in step 1:</p>
{C4}
<p><strong>Windows Pro with the Hyper-V tools:</strong> one PowerShell command, as administrator:</p>
{C5}
<h2>If it does not work</h2>
<ul><li><strong>Nothing is reclaimed:</strong> there may be little empty space. Compare <code>df -h /</code> in Linux with the size of the file on Windows.</li>
<li><strong>The file is in use:</strong> something restarted WSL. Check <code>wsl -l --running</code>, editors and Docker Desktop.</li>
<li><strong>The disk is sparse:</strong> a sparse disk cannot be compacted this way.</li></ul>
<h2>The same thing in one command</h2>
<p><a href="{REPO}">wsldu</a> is a free, open source tool that finds the disks, estimates the gain, runs fstrim, stops WSL and compacts with diskpart or
Optimize-VHD:</p>
{C6}
<p>On a test distribution on Windows Home, a 12.4 GB file holding about 1.5 GB of data went down to 1.7 GB in about half a minute. Your gain depends on
how much empty space your file holds.</p>"""),
        fr=dict(slug="reduire-ext4-vhdx-wsl", title="Réduire ext4.vhdx et récupérer l'espace disque de WSL 2 sous Windows",
                desc="ext4.vhdx ne rétrécit pas quand tu supprimes des fichiers dans WSL 2. Comment le trouver et le compacter avec fstrim, diskpart ou "
                     "Optimize-VHD sous Windows 10 et 11.",
                short="Réduire ext4.vhdx",
                body=f"""
<p class="lead2">Tu as supprimé des gigaoctets dans WSL, mais l'espace libre sur C: n'a pas bougé. Voici pourquoi, et comment le récupérer sous Windows 10 et 11.</p>
<h2>Pourquoi ext4.vhdx ne rétrécit pas</h2>
<p>WSL 2 range chaque distribution dans un fichier de disque virtuel, <code>ext4.vhdx</code>. Par défaut, il grossit quand Linux écrit des données et garde
sa taille quand tu les supprimes. Supprimer libère de l'espace dans Linux, pas dans Windows. Il faut compacter le fichier. Microsoft décrit ce disque dans
<a href="{MS_SIZE}">Gérer l'espace disque WSL</a>.</p>
<p><strong>Avant de commencer :</strong> le compactage arrête toutes les distributions et tous les conteneurs, et modifie le fichier du disque virtuel.
Enregistre ton travail et sauvegarde ce qui compte, par exemple avec <code>wsl --export</code>.</p>
<h2>1. Trouver le fichier</h2>
<p>Dans PowerShell, liste le dossier de chaque distribution. Le fichier s'appelle <code>ext4.vhdx</code> dans ce dossier :</p>
{C7}
<h2>2. Marquer les blocs libérés</h2>
<p>Dans la distribution :</p>
{C8}
<h2>3. Arrêter WSL</h2>
<p>Dans PowerShell. Ferme d'abord Docker Desktop si tu l'utilises, car il relance WSL :</p>
{C9}
<h2>4. Compacter le disque</h2>
<p><strong>Windows Famille, ou n'importe quelle édition :</strong> ouvre un terminal en administrateur et utilise diskpart, avec le chemin trouvé à l'étape 1 :</p>
{C10}
<p><strong>Windows Pro avec les outils Hyper-V :</strong> une seule commande PowerShell, en administrateur :</p>
{C11}
<h2>Si ça ne marche pas</h2>
<ul><li><strong>Rien n'est récupéré :</strong> il y a peut-être peu d'espace vide. Compare <code>df -h /</code> dans Linux avec la taille du fichier sous Windows.</li>
<li><strong>Le fichier est utilisé :</strong> quelque chose a relancé WSL. Regarde <code>wsl -l --running</code>, tes éditeurs et Docker Desktop.</li>
<li><strong>Le disque est « sparse » :</strong> un disque creux ne se compacte pas de cette façon.</li></ul>
<h2>La même chose en une commande</h2>
<p><a href="{REPO}">wsldu</a> est un outil libre et gratuit qui trouve les disques, estime le gain, lance fstrim, arrête WSL et compacte avec diskpart ou
Optimize-VHD :</p>
{C12}
<p>Sur une distribution de test sous Windows Famille, un fichier de 12,4 Go contenant environ 1,5 Go de données est descendu à 1,7 Go en une demi-minute
environ. Ton gain dépend de l'espace vide que contient ton fichier.</p>"""),
    ),
    dict(
        en=dict(slug="docker-desktop-vhdx-too-big", title="docker_data.vhdx is huge: free Docker disk space on Windows with WSL 2",
                desc="Docker Desktop's docker_data.vhdx keeps its size after docker system prune. How to see what Docker uses, clean it safely and compact the "
                     "virtual disk on Windows.",
                short="Docker disk too big",
                body=f"""
<p class="lead2">You ran <code>docker system prune</code>, Docker reports gigabytes reclaimed, and Windows shows the same free space. Two different steps are needed.</p>
<h2>1. See what Docker uses</h2>
{C13}
<h2>2. Clean up, from the safest to the riskiest</h2>
{C14}
<p><strong>Be careful with volumes:</strong> a volume can hold a database. Check what is inside before removing it.</p>
<h2>3. Compact the virtual disk</h2>
<p>With Docker Desktop, the data usually lives in <code>%LOCALAPPDATA%\\Docker\\wsl\\disk\\docker_data.vhdx</code>. Older versions use an <code>ext4.vhdx</code>
in the same <code>wsl</code> folder. Quit Docker Desktop, run <code>wsl --shutdown</code>, back up what matters, then in a terminal as administrator:</p>
{C15}
<p>If Docker Engine runs directly inside your distribution, without Docker Desktop, its data is in the <code>ext4.vhdx</code> of that distribution:
see <a href="../shrink-wsl-ext4-vhdx/">how to shrink ext4.vhdx</a>.</p>
<h2>With wsldu</h2>
<p><a href="{REPO}">wsldu</a> lists images, containers, volumes and build cache with their size, matches them to the project folder they seem to belong to, and
detects the disks of Docker Desktop for the compaction. It shows the exact command and asks before removing anything.</p>
{C16}
<p>Compaction with Docker Desktop has not been confirmed on enough machines yet: if you try it, please
<a href="{REPO}/issues/1">share the result</a>.</p>"""),
        fr=dict(slug="docker-desktop-vhdx-trop-gros", title="docker_data.vhdx énorme : libérer l'espace disque de Docker sous Windows",
                desc="Le fichier docker_data.vhdx de Docker Desktop garde sa taille après docker system prune. Comment voir ce que Docker occupe, nettoyer sans "
                     "risque et compacter le disque virtuel.",
                short="Disque Docker trop gros",
                body=f"""
<p class="lead2">Tu as lancé <code>docker system prune</code>, Docker annonce des gigaoctets récupérés, et Windows affiche le même espace libre. Il faut deux étapes différentes.</p>
<h2>1. Voir ce que Docker occupe</h2>
{C17}
<h2>2. Nettoyer, du plus sûr au plus risqué</h2>
{C18}
<p><strong>Attention aux volumes :</strong> un volume peut contenir une base de données. Vérifie son contenu avant de le supprimer.</p>
<h2>3. Compacter le disque virtuel</h2>
<p>Avec Docker Desktop, les données sont en général dans <code>%LOCALAPPDATA%\\Docker\\wsl\\disk\\docker_data.vhdx</code>. Les anciennes versions utilisent un
<code>ext4.vhdx</code> dans le même dossier <code>wsl</code>. Quitte Docker Desktop, lance <code>wsl --shutdown</code>, sauvegarde ce qui compte, puis dans un
terminal en administrateur :</p>
{C19}
<p>Si Docker Engine tourne directement dans ta distribution, sans Docker Desktop, ses données sont dans l'<code>ext4.vhdx</code> de cette distribution :
voir <a href="../reduire-ext4-vhdx-wsl/">comment réduire ext4.vhdx</a>.</p>
<h2>Avec wsldu</h2>
<p><a href="{REPO}">wsldu</a> liste les images, conteneurs, volumes et caches de build avec leur taille, les rattache au dossier du projet auquel ils semblent
appartenir, et détecte les disques de Docker Desktop pour le compactage. Il montre la commande exacte et demande avant de supprimer.</p>
{C20}
<p>Le compactage avec Docker Desktop n'a pas encore été confirmé sur assez de machines : si tu l'essaies,
<a href="{REPO}/issues/1">partage le résultat</a>.</p>"""),
    ),
    dict(
        en=dict(slug="find-what-fills-wsl-disk", title="WSL disk full? Find what takes the space in Ubuntu on Windows",
                desc="Find the biggest folders and files in WSL 2 with du, ncdu or wsldu, and what is safe to delete: node_modules, pip, npm and apt caches, "
                     "logs, Docker, AI models.",
                short="Find what fills WSL",
                body=f"""
<p class="lead2">Before compacting anything, remove what you do not need. Here is how to find it in a WSL 2 distribution.</p>
<h2>With the standard tools</h2>
{C21}
<p>The <code>-x</code> option matters: without it, <code>du</code> also walks your Windows drives in <code>/mnt/c</code>. <code>ncdu -x /</code> does the same with an
interactive list.</p>
<h2>The usual suspects</h2>
<ul><li><strong>Rebuildable project folders:</strong> <code>node_modules</code>, <code>.venv</code>, <code>target</code>, in projects you no longer work on.</li>
<li><strong>Package caches:</strong> <code>~/.cache/pip</code>, <code>~/.npm/_cacache</code>, <code>~/.cargo/registry</code>, <code>~/.gradle/caches</code>,
<code>/var/cache/apt/archives</code>.</li>
<li><strong>AI models:</strong> <code>~/.cache/huggingface</code>, <code>~/.ollama/models</code>.</li>
<li><strong>Logs:</strong> <code>journalctl --disk-usage</code>, then <code>sudo journalctl --vacuum-size=100M</code>.</li>
<li><strong>Docker:</strong> see <a href="../docker-desktop-vhdx-too-big/">the Docker guide</a>.</li></ul>
<p>Never delete what you do not recognise in <code>/var/lib</code>, <code>/usr</code> or <code>/etc</code>: use the package manager.</p>
<h2>With wsldu</h2>
<p><a href="{REPO}">wsldu</a> shows all of this in one place: a map of the folders, the biggest files, the rebuildable folders with their age, about 30 cleanups with
their size and exact command, and what grew since the last scan. Files and folders can go to a trash first.</p>
{C22}
<h2>Then give the space back to Windows</h2>
<p>Deleting frees Linux only. The last step is <a href="../shrink-wsl-ext4-vhdx/">compacting ext4.vhdx</a>.</p>"""),
        fr=dict(slug="disque-wsl-plein", title="Disque WSL plein ? Trouver ce qui prend la place dans Ubuntu sous Windows",
                desc="Trouver les plus gros dossiers et fichiers de WSL 2 avec du, ncdu ou wsldu, et ce qui se supprime sans risque : node_modules, caches pip, "
                     "npm et apt, journaux, Docker, modèles IA.",
                short="Disque WSL plein",
                body=f"""
<p class="lead2">Avant de compacter, supprime ce qui ne sert plus. Voici comment le trouver dans une distribution WSL 2.</p>
<h2>Avec les outils standard</h2>
{C23}
<p>L'option <code>-x</code> compte : sans elle, <code>du</code> parcourt aussi tes lecteurs Windows dans <code>/mnt/c</code>. <code>ncdu -x /</code> fait la même chose avec
une liste interactive.</p>
<h2>Les suspects habituels</h2>
<ul><li><strong>Dossiers de projet à reconstruire :</strong> <code>node_modules</code>, <code>.venv</code>, <code>target</code>, dans les projets abandonnés.</li>
<li><strong>Caches de paquets :</strong> <code>~/.cache/pip</code>, <code>~/.npm/_cacache</code>, <code>~/.cargo/registry</code>, <code>~/.gradle/caches</code>,
<code>/var/cache/apt/archives</code>.</li>
<li><strong>Modèles IA :</strong> <code>~/.cache/huggingface</code>, <code>~/.ollama/models</code>.</li>
<li><strong>Journaux :</strong> <code>journalctl --disk-usage</code>, puis <code>sudo journalctl --vacuum-size=100M</code>.</li>
<li><strong>Docker :</strong> voir <a href="../docker-desktop-vhdx-trop-gros/">le guide Docker</a>.</li></ul>
<p>Ne supprime jamais ce que tu ne reconnais pas dans <code>/var/lib</code>, <code>/usr</code> ou <code>/etc</code> : passe par le gestionnaire de paquets.</p>
<h2>Avec wsldu</h2>
<p><a href="{REPO}">wsldu</a> montre tout cela au même endroit : une carte des dossiers, les plus gros fichiers, les dossiers à reconstruire avec leur âge, une trentaine de
nettoyages avec leur taille et la commande exacte, et ce qui a grossi depuis la dernière analyse. Fichiers et dossiers peuvent d'abord aller à la corbeille.</p>
{C24}
<h2>Puis rendre l'espace à Windows</h2>
<p>Supprimer ne libère que Linux. La dernière étape est de <a href="../reduire-ext4-vhdx-wsl/">compacter ext4.vhdx</a>.</p>"""),
    ),
]

FAQ = dict(
    en=[("Why does Windows not get the space back when I delete files in WSL?",
         "WSL 2 stores Linux in a virtual disk file, ext4.vhdx. By default it grows with your data and keeps its size when you delete files. It has to be compacted "
         "while WSL is stopped."),
        ("Does it work on Windows Home?", "Yes. wsldu uses diskpart when Optimize-VHD, which comes with the Hyper-V tools, is not available."),
        ("Can I lose data?", "wsldu asks before every deletion, and files and folders can go to a trash. Compaction uses Microsoft's own tools, but it modifies the "
         "virtual disk file: back up important data first."),
        ("How much space will I get back?", "About the difference between the size of ext4.vhdx and what Linux really uses. wsldu shows this estimate, and wsldu --compact "
         "--dry-run changes nothing."),
        ("Is wsldu free?", "Yes. It is open source under the MIT license, without telemetry. It asks GitHub for its latest version when it starts, and you can turn that off. The AI assistant of the web UI is off by default; your messages and the names and sizes it reads are sent to the AI provider you connect, except with Ollama, and never the content of files.")],
    fr=[("Pourquoi Windows ne récupère pas l'espace quand je supprime des fichiers dans WSL ?",
         "WSL 2 range Linux dans un fichier de disque virtuel, ext4.vhdx. Par défaut, il grossit avec tes données et garde sa taille quand tu supprimes. Il faut le "
         "compacter pendant que WSL est arrêté."),
        ("Est-ce que ça marche sous Windows Famille ?", "Oui. wsldu utilise diskpart quand Optimize-VHD, fourni avec les outils Hyper-V, n'est pas disponible."),
        ("Est-ce que je peux perdre des données ?", "wsldu demande avant chaque suppression, et les fichiers et dossiers peuvent aller à la corbeille. Le compactage utilise les "
         "outils de Microsoft, mais il modifie le fichier du disque virtuel : sauvegarde d'abord tes données importantes."),
        ("Combien d'espace vais-je récupérer ?", "Environ la différence entre la taille d'ext4.vhdx et ce que Linux utilise vraiment. wsldu affiche cette estimation, et "
         "wsldu --compact --dry-run ne modifie rien."),
        ("wsldu est-il gratuit ?", "Oui. Il est libre, sous licence MIT, sans télémétrie. Il demande à GitHub sa dernière version au démarrage, et tu peux le désactiver. L'assistant IA de l'interface web est désactivé par défaut ; tes messages et les noms et tailles qu'il lit sont envoyés au fournisseur d'IA que tu connectes, sauf avec Ollama, et jamais le contenu des fichiers.")],
)
