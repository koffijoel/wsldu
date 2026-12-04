"""Build the project website (GitHub Pages) into site/: site/index.html (en) and site/fr/index.html.

    python3 tools/build_site.py

Design: ink on white, hairlines instead of cards, the product shown big, real numbers only.
One accent, used rarely: the hatched "air" block (space Windows still pays for although Linux
no longer uses it). It ends the headline like a full stop and draws the empty blocks of the vhdx.
"""
import datetime
import html
import json
import os
import re
import shutil

from site_guides import FAQ, GUIDES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
REPO = "https://github.com/koffijoel/wsldu"
BASE = "https://koffijoel.github.io/wsldu/"
PATREON = "https://www.patreon.com/koffijoel"
PYPI = "https://pypi.org/project/wsldu/"
INSTALL = "curl -fsSL https://raw.githubusercontent.com/koffijoel/wsldu/main/install.sh | sh"

BLOCKS, USED, AFTER = 128, 49, 51          # 1 block = 1 GB: a 128 GB ext4.vhdx holding 49 GB of data


def version():
    with open(os.path.join(ROOT, "wsldu", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'__version__ = "(.+?)"', f.read()).group(1)


T = {
    "en": dict(
        title="wsldu: shrink ext4.vhdx and give WSL disk space back to Windows",
        faq_k="Questions", faq_h="Before you try it", guides_k="Guides", guides_h="Step by step, with or without wsldu",
        desc="Find what fills your WSL disk, clean it up, and compact ext4.vhdx so Windows gets the space back. "
             "Terminal UI, web UI, Docker aware, AI-agent ready. Free and open source.",
        nav=[("why", "Why"), ("features", "Features"), ("compaction", "Compaction"), ("ai", "AI mode"), ("install", "Install")],
        menu="Menu", skip="Skip to content",
        kicker="v{v} · free and open source · for WSL 2",
        h1a="You deleted 40 GB in WSL", h1b="Windows got 0 back",
        lead="WSL keeps Linux in a virtual disk that grows but never shrinks. wsldu finds what fills it, "
             "cleans it safely, and compacts the disk so the space really returns to Windows.",
        cta="Install", cta2="View on GitHub", copy="Copy", copied="Copied", gb="GB",
        why_k="The problem", why_h="Deleting files frees Linux, not Windows",
        why_p="Every WSL distribution lives in an ext4.vhdx file on C:. It grows when Linux needs room and never gives "
              "it back. Freed blocks stay inside the file as air, and Windows keeps paying for them.",
        why_l=["fstrim marks the freed blocks", "WSL is stopped, the disk is released",
               "Optimize-VHD or diskpart rewrites the file without the air"],
        why_more="wsldu does all three in one command, with Docker Desktop's disks too.",
        map_title="ext4.vhdx on C:", map_before="Today", map_after="After wsldu --compact",
        map_used="Data", map_air="Air, still on C:", map_back="Back on C:",
        feat_k="What it does", feat_h="Find it, clean it, give it back",
        feats=[("Explorer", "Size tree of any folder. Stays on the Linux disk, counts hard links once."),
               ("Regenerable folders", "node_modules, .venv, target, __pycache__, with their age, verified before being flagged."),
               ("Docker by project", "Images, containers and volumes mapped to the project folder they belong to."),
               ("About 30 cleanups", "apt, journald, pip, npm, pnpm, uv, cargo, go, gradle, Playwright, VS Code Server."),
               ("Multi-select", "Tick files, folders and Docker objects across folders, delete them in one batch."),
               ("Two interfaces", "A fast terminal UI, or the same tool in your browser with wsldu --web.")],
        ai_k="AI mode", ai_h="The agent proposes, you decide",
        ai_p="Let Claude Code, Codex or any agent look at your disk. It reads wsldu --report --json, writes a plan "
             "with a reason for every item, and you approve each one in the terminal or in the browser. "
             "A plan cannot be applied without a human.",
        ai_link="How AI mode works",
        comp_k="Compaction", comp_h="As quiet as you want",
        comps=[("Interactive", "wsldu --compact", "UAC, then a PowerShell window lists the disks and asks before acting."),
               ("Silent", "wsldu --compact --yes", "UAC only. Hidden window, a Windows notification with the result."),
               ("No prompt", "wsldu --install-task", "Approve once. Afterwards --compact --yes runs through a locked-down task.")],
        stats=[("330 KB", "a single file, python3 only"), ("0", "dependencies, no telemetry"),
               ("×2.25", "faster scan on a cold disk"), ("12", "languages, add yours in JSON")],
        safe_k="Safety", safe_h="Nothing is deleted behind your back",
        safe=["Every deletion asks first and shows the exact command",
              "System paths, your home, ~/.ssh and Windows drives are always refused",
              "The web UI listens on localhost only, with a random token per run",
              "Compaction runs no Linux code with administrator rights"],
        band_h="One line to install", band_p="Then run wsldu, or wsldu --web for the browser.",
        band_b="Read the docs",
        cols=[("Product", [("#features", "Features"), ("#compaction", "Compaction"), ("#ai", "AI mode"), ("#guides", "Guides"), ("#faq", "FAQ")]),
              ("Docs", [(REPO + "#readme", "README"), (REPO + "/blob/main/CHANGELOG.md", "Changelog"),
                        (REPO + "#translations", "Translations")]),
              ("Project", [(REPO, "GitHub"), (PYPI, "PyPI"), (PATREON, "Patreon"), (REPO + "/blob/main/LICENSE", "License")])],
        foot="Give your WSL disk space back to Windows. MIT licensed. Not affiliated with Microsoft.",
        theme="Theme", themes=dict(light="Light", dark="Dark", system="Same as the system"),
        alt_home="wsldu web interface: space used inside WSL and empty space still taken from Windows in ext4.vhdx",
        alt_plan="Reviewing a WSL cleanup plan proposed by an AI agent", other="Français", other_href="fr/",
    ),
    "fr": dict(
        title="wsldu : réduis ext4.vhdx et rends l'espace de WSL à Windows",
        faq_k="Questions", faq_h="Avant de l'essayer", guides_k="Guides", guides_h="Pas à pas, avec ou sans wsldu",
        desc="Trouve ce qui remplit ton disque WSL, fais le ménage et compacte ext4.vhdx pour que Windows récupère "
             "l'espace. Interface terminal et web, Docker, compatible agents IA. Libre et gratuit.",
        nav=[("why", "Pourquoi"), ("features", "Fonctions"), ("compaction", "Compactage"), ("ai", "Mode IA"), ("install", "Installer")],
        menu="Menu", skip="Aller au contenu",
        kicker="v{v} · libre et gratuit · pour WSL 2",
        h1a="Tu as supprimé 40 Go dans WSL", h1b="Windows n'en a récupéré aucun",
        lead="WSL garde Linux dans un disque virtuel qui grossit mais ne rétrécit jamais. wsldu trouve ce qui le "
             "remplit, fait le ménage sans risque, et compacte le disque pour que l'espace revienne vraiment à Windows.",
        cta="Installer", cta2="Voir sur GitHub", copy="Copier", copied="Copié", gb="Go",
        why_k="Le problème", why_h="Supprimer libère Linux, pas Windows",
        why_p="Chaque distribution WSL vit dans un fichier ext4.vhdx sur C:. Il grossit quand Linux a besoin de place et "
              "ne la rend jamais. Les blocs libérés restent dans le fichier, comme de l'air, et Windows continue de les payer.",
        why_l=["fstrim marque les blocs libérés", "WSL est arrêté, le disque est relâché",
               "Optimize-VHD ou diskpart réécrit le fichier sans l'air"],
        why_more="wsldu fait les trois en une commande, disques de Docker Desktop compris.",
        map_title="ext4.vhdx sur C:", map_before="Aujourd'hui", map_after="Après wsldu --compact",
        map_used="Données", map_air="Air, toujours sur C:", map_back="Rendu à C:",
        feat_k="Ce qu'il fait", feat_h="Trouver, nettoyer, rendre",
        feats=[("Explorateur", "Arborescence des tailles de n'importe quel dossier. Reste sur le disque Linux, compte les liens physiques une fois."),
               ("Dossiers régénérables", "node_modules, .venv, target, __pycache__, avec leur âge, vérifiés avant d'être signalés."),
               ("Docker par projet", "Images, conteneurs et volumes rattachés au dossier du projet concerné."),
               ("Une trentaine de nettoyages", "apt, journald, pip, npm, pnpm, uv, cargo, go, gradle, Playwright, VS Code Server."),
               ("Sélection multiple", "Coche fichiers, dossiers et objets Docker dans plusieurs dossiers, supprime-les en un lot."),
               ("Deux interfaces", "Une interface terminal rapide, ou le même outil dans ton navigateur avec wsldu --web.")],
        ai_k="Mode IA", ai_h="L'agent propose, tu décides",
        ai_p="Laisse Claude Code, Codex ou n'importe quel agent analyser ton disque. Il lit wsldu --report --json, écrit "
             "un plan avec une raison par élément, et tu valides chacun dans le terminal ou le navigateur. "
             "Impossible d'appliquer un plan sans humain.",
        ai_link="Comment marche le mode IA",
        comp_k="Compactage", comp_h="Aussi discret que tu veux",
        comps=[("Interactif", "wsldu --compact", "UAC, puis une fenêtre PowerShell liste les disques et demande avant d'agir."),
               ("Silencieux", "wsldu --compact --yes", "UAC seulement. Fenêtre cachée, notification Windows avec le résultat."),
               ("Aucune invite", "wsldu --install-task", "Une validation, une seule fois. Ensuite --compact --yes passe par une tâche verrouillée.")],
        stats=[("330 Ko", "un seul fichier, python3 suffit"), ("0", "dépendance, aucune télémétrie"),
               ("×2,25", "plus rapide sur un disque froid"), ("12", "langues, ajoute la tienne en JSON")],
        safe_k="Sécurité", safe_h="Rien n'est supprimé dans ton dos",
        safe=["Chaque suppression demande confirmation et affiche la commande exacte",
              "Les chemins système, ton home, ~/.ssh et les lecteurs Windows sont toujours refusés",
              "L'interface web n'écoute qu'en local, avec un jeton aléatoire à chaque lancement",
              "Le compactage n'exécute aucun code Linux avec les droits administrateur"],
        band_h="Une ligne pour installer", band_p="Puis lance wsldu, ou wsldu --web pour le navigateur.",
        band_b="Lire la documentation",
        cols=[("Produit", [("#features", "Fonctions"), ("#compaction", "Compactage"), ("#ai", "Mode IA"), ("#guides", "Guides"), ("#faq", "FAQ")]),
              ("Docs", [(REPO + "/blob/main/README.fr.md", "README"), (REPO + "/blob/main/CHANGELOG.md", "Changelog"),
                        (REPO + "/blob/main/README.fr.md#traductions", "Traductions")]),
              ("Projet", [(REPO, "GitHub"), (PYPI, "PyPI"), (PATREON, "Patreon"), (REPO + "/blob/main/LICENSE", "Licence")])],
        foot="Rends à Windows l'espace de ton disque WSL. Licence MIT. Non affilié à Microsoft.",
        theme="Thème", themes=dict(light="Clair", dark="Sombre", system="Comme le système"),
        alt_home="Interface web de wsldu : espace utilisé dans WSL et espace vide toujours pris à Windows dans ext4.vhdx",
        alt_plan="Relecture d'un plan de nettoyage WSL proposé par un agent IA", other="English", other_href="../",
    ),
}

ICONS = [
    '<path d="M4 6h16M4 12h11M4 18h6"/>',
    '<path d="M4 12a8 8 0 0 1 13.7-5.6L20 8.5M20 4v4.5h-4.5M20 12a8 8 0 0 1-13.7 5.6L4 15.5M4 20v-4.5h4.5"/>',
    '<path d="M3 14h4v-4H3zM8 14h4v-4H8zM13 14h4v-4h-4zM8 9h4V5H8z"/><path d="M2 16c2.5 4.5 15 5 20-1"/>',
    '<path d="M4 7h16M10 7V4h4v3M6 7l1 13h10l1-13"/>',
    '<rect x="4" y="4" width="7" height="7" rx="1.5"/><path d="m6 7.5 1.3 1.3L9.5 6.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><path d="M4 16h7M13 16h7"/>',
    '<rect x="3" y="4" width="18" height="14" rx="2"/><path d="M7 9l3 2-3 2M12 13h4M9 21h6"/>',
]

MARK = ('<svg class="mark" viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="2" width="20" height="20" rx="5" fill="currentColor"/>'
        '<path d="M7 16V9M10.5 16v-4M14 16v-2" stroke="var(--bg)" stroke-width="2" stroke-linecap="round"/>'
        '<rect x="16.25" y="7.5" width="2.5" height="8.5" rx="1" fill="var(--air)"/></svg>')


# Before the first paint: the chosen theme, or the system's. Nothing is stored until someone chooses.
THEME_HEAD = """(function () {
  var r = document.documentElement, q = matchMedia("(prefers-color-scheme: dark)"), k = "wsldu-theme", c = "system";
  try { c = localStorage.getItem(k) || c; } catch (e) {}
  function show() {
    if (c === "system") r.removeAttribute("data-theme"); else r.setAttribute("data-theme", c);
    document.querySelector("meta[name=theme-color]").content = c === "dark" || (c === "system" && q.matches) ? "#0b0b0d" : "#ffffff";
    document.querySelectorAll(".theme button").forEach(function (b) { b.setAttribute("aria-pressed", String(b.dataset.theme === c)); });
  }
  show(); q.addEventListener("change", show); document.addEventListener("DOMContentLoaded", show);
  document.addEventListener("click", function (ev) {
    var b = ev.target.closest(".theme button"); if (!b) return;
    c = b.dataset.theme; try { if (c === "system") localStorage.removeItem(k); else localStorage.setItem(k, c); } catch (e) {} show();
  });
})();"""
THEMES = {
    "light": "<circle cx=\"12\" cy=\"12\" r=\"4\"/><path d=\"M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4\"/>",
    "dark": "<path d=\"M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z\"/>",
    "system": "<path d=\"M3 5h18v11H3zM9 20h6M12 16v4\"/>"
}


def theme_switch(t):
    return f'<div class="theme" role="group" aria-label="{e(t["theme"])}">' + "".join(
        f'<button type="button" data-theme="{k}" aria-pressed="false" aria-label="{e(t["themes"][k])}" title="{e(t["themes"][k])}">'
        f'<svg viewBox="0 0 24 24" aria-hidden="true">{d}</svg></button>' for k, d in THEMES.items()) + "</div>"


def e(s):
    return html.escape(s, quote=True)


def typo(lang, text):
    """French: a no-break space before : ; ? ! so that they never start a line. Code blocks are left alone."""
    if lang != "fr":
        return text
    return "".join(p if p.startswith("<pre>") else re.sub(r" ([:;?!])(?=\s|<|$)", "\u00a0\\1", p)
                   for p in re.split(r"(<pre>.*?</pre>)", text, flags=re.S))


def block_map():
    """128 slots. Before: data scattered with holes (air). After: data packed, the rest given back."""
    used = {(i * 53 + 7) % BLOCKS for i in range(USED)}
    return "".join(f'<i class="b {"u" if i in used else "a"}0 {"u" if i < AFTER else "g"}1" style="--i:{i}"></i>'
                   for i in range(BLOCKS))


def url(lang, guide=None):
    """Public address of the home page, or of a guide."""
    return BASE + ("fr/" if lang == "fr" else "") + (f"guides/{guide[lang]['slug']}/" if guide else "")


def ld(data):
    """JSON-LD for search engines. "<" is escaped so that nothing can close the script element."""
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + "</script>"


def head(lang, title, desc, guide, img, css, data):
    """Everything in <head>: one canonical address per page, its translation, the preview of shared links, structured data."""
    return f"""<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{url(lang, guide)}">
<link rel="alternate" hreflang="en" href="{url("en", guide)}">
<link rel="alternate" hreflang="fr" href="{url("fr", guide)}">
<link rel="alternate" hreflang="x-default" href="{url("en", guide)}">
<meta property="og:type" content="{"article" if guide else "website"}">
<meta property="og:site_name" content="wsldu">
<meta property="og:locale" content="{"fr_FR" if lang == "fr" else "en_US"}">
<meta property="og:url" content="{url(lang, guide)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:image" content="{BASE}img/{lang}-home.png">
<meta property="og:image:width" content="1280">
<meta property="og:image:height" content="860">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{img}favicon.svg" type="image/svg+xml">
<meta name="theme-color" content="#ffffff">
<meta name="msvalidate.01" content="B7584DC8108349B107C0CB02C7D16AAB">
<script>{THEME_HEAD}</script>
<link rel="stylesheet" href="{css}">
{"".join(ld(d) for d in data)}"""


def guide_page(lang, guide):
    """One guide. Its folder is two levels under the home page of its language."""
    t, g = T[lang], guide[lang]
    home, root = "../../", "../../" if lang == "en" else "../../../"
    other = "fr" if lang == "en" else "en"
    flip = root + ("fr/" if other == "fr" else "") + f"guides/{guide[other]['slug']}/"
    crumbs = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "wsldu", "item": url(lang)},
        {"@type": "ListItem", "position": 2, "name": g["short"], "item": url(lang, guide)}]}
    article = {"@context": "https://schema.org", "@type": "TechArticle", "headline": g["title"], "description": g["desc"], "inLanguage": lang,
               "mainEntityOfPage": url(lang, guide), "image": f"{BASE}img/{lang}-home.png", "author": {"@type": "Person", "name": "Koffi Joel",
                                                                                                      "url": "https://github.com/koffijoel"}}
    more = "".join(f'<li><a href="../{x[lang]["slug"]}/">{typo(lang, e(x[lang]["title"]))}</a></li>' for x in GUIDES if x is not guide)
    return f"""<!doctype html>
<html lang="{lang}">
<head>
{head(lang, g["title"], g["desc"], guide, root + "img/", root + "style.css", [article, crumbs])}
</head>
<body>
<a class="skip" href="#main">{e(t["skip"])}</a>
<header class="top"><div class="wrap top-in"><a class="brand" href="{home}">{MARK}<span>wsldu</span></a><div class="nav"></div>
  <div class="top-act"><a class="lang show" href="{flip}" hreflang="{other}">{e(t["other"])}</a>{theme_switch(t)}<a class="btn ghost small" href="{REPO}">GitHub</a></div></div></header>
<main id="main"><article class="wrap guide">
  <p class="k"><a href="{home}">wsldu</a> / {e(t["guides_k"])}</p>
  <h1>{typo(lang, e(g["title"]))}</h1>
{typo(lang, g["body"])}
  <h2>{e(t["guides_k"])}</h2>
  <ul>{more}</ul>
</article></main>
<footer><div class="wrap foot"><div class="foot-brand"><a class="brand" href="{home}">{MARK}<span>wsldu</span></a><p>{e(t["foot"])}</p></div></div></footer>
</body>
</html>
"""


def page(lang):
    t = T[lang]
    v = version()
    img = "img/" if lang == "en" else "../img/"
    css = "style.css" if lang == "en" else "../style.css"
    gb = t["gb"]
    nav = "".join(f'<a href="#{i}">{e(n)}</a>' for i, n in t["nav"])
    why_l = "".join(f"<li>{e(x)}</li>" for x in t["why_l"])
    feats = "".join(f'<div class="cell"><svg class="ic" viewBox="0 0 24 24" aria-hidden="true">{ICONS[i]}</svg>'
                    f'<h3>{e(h)}</h3><p>{e(p)}</p></div>' for i, (h, p) in enumerate(t["feats"]))
    comps = "".join(f'<div class="cell"><h3>{e(h)}</h3><code>{e(c)}</code><p>{e(p)}</p></div>' for h, c, p in t["comps"])
    stats = "".join(f'<div class="stat"><b>{e(n)}</b><span>{e(label)}</span></div>' for n, label in t["stats"])
    safe = "".join(f"<li>{e(x)}</li>" for x in t["safe"])
    cols = "".join(f'<div><p class="col-h">{e(h)}</p>' + "".join(f'<a href="{e(u)}">{e(n)}</a>' for u, n in links) + "</div>"
                   for h, links in t["cols"])
    faq = "".join(f"<div><dt>{typo(lang, e(q))}</dt><dd>{typo(lang, e(a))}</dd></div>" for q, a in FAQ[lang])
    guides = "".join(f'<a class="cell" href="guides/{g[lang]["slug"]}/"><h3>{typo(lang, e(g[lang]["title"]))}</h3><p>{typo(lang, e(g[lang]["desc"]))}</p></a>' for g in GUIDES)
    data = [{"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "wsldu", "description": t["desc"], "url": url(lang),
             "applicationCategory": "UtilitiesApplication", "operatingSystem": "Windows 10, Windows 11 (WSL 2)", "softwareVersion": v,
             "downloadUrl": REPO + "/releases/latest", "license": REPO + "/blob/main/LICENSE", "isAccessibleForFree": True, "inLanguage": lang,
             "screenshot": f"{BASE}img/{lang}-home.png", "sameAs": [REPO, PYPI], "author": {"@type": "Person", "name": "Koffi Joel"},
             "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}},
            {"@context": "https://schema.org", "@type": "FAQPage", "inLanguage": lang, "mainEntity": [
                {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in FAQ[lang]]}]
    copy_btn = f'<button class="copy" type="button" data-copy="{e(INSTALL)}">{e(t["copy"])}</button>'
    return f"""<!doctype html>
<html lang="{lang}">
<head>
{head(lang, t["title"], t["desc"], None, img, css, data)}
</head>
<body>
<a class="skip" href="#main">{e(t["skip"])}</a>
<header class="top"><div class="wrap top-in">
  <a class="brand" href="#">{MARK}<span>wsldu</span></a>
  <nav class="nav" id="nav" aria-label="Main">{nav}<a class="nav-lang" href="{t["other_href"]}">{e(t["other"])}</a></nav>
  <div class="top-act"><a class="lang" href="{t["other_href"]}">{e(t["other"])}</a>{theme_switch(t)}
    <a class="btn ghost small" href="{REPO}">GitHub</a>
    <button class="menu-btn" type="button" aria-expanded="false" aria-controls="nav" aria-label="{e(t["menu"])}">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg></button></div>
</div></header>
<main id="main">

<section class="hero"><div class="wrap">
  <p class="kicker">{MARK}{e(t["kicker"].format(v=v))}</p>
  <h1>{e(t["h1a"])}<br>{e(t["h1b"])}<span class="stop" aria-hidden="true"></span></h1>
  <p class="lead">{e(t["lead"])}</p>
  <div class="cta"><a class="btn" href="#install">{e(t["cta"])} <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg></a>
    <a class="btn ghost" href="{REPO}">{e(t["cta2"])}</a></div>
  <div class="oneliner"><code>{e(INSTALL)}</code>{copy_btn}</div>
  <div class="window">
    <div class="win-bar"><i></i><i></i><i></i><span>localhost:8765 · wsldu --web</span></div>
    <img src="{img}{lang}-home.png" alt="{e(t["alt_home"])}" width="1280" height="860">
  </div>
</div></section>

<section id="why" class="sec"><div class="wrap split">
  <div>
    <p class="k">{e(t["why_k"])}</p>
    <h2>{e(t["why_h"])}</h2>
    <p class="p">{e(t["why_p"])}</p>
    <ol class="dots">{why_l}</ol>
    <p class="p small">{e(t["why_more"])}</p>
  </div>
  <figure class="vhdx" data-state="before">
    <div class="vhdx-head">
      <span>{e(t["map_title"])}</span>
      <div class="seg" role="group" aria-label="{e(t["map_title"])}">
        <button type="button" aria-pressed="true" data-state="before">{e(t["map_before"])}</button>
        <button type="button" aria-pressed="false" data-state="after">{e(t["map_after"])}</button>
      </div>
    </div>
    <p class="vhdx-size"><span class="s0">128 {gb}</span><span class="s1">51 {gb}</span></p>
    <div class="blocks" aria-hidden="true">{block_map()}</div>
    <ul class="legend">
      <li><i class="b u0"></i>{e(t["map_used"])}<b>49 {gb}</b></li>
      <li class="l0"><i class="b a0"></i>{e(t["map_air"])}<b>79 {gb}</b></li>
      <li class="l1"><i class="b g1"></i>{e(t["map_back"])}<b>77 {gb}</b></li>
    </ul>
  </figure>
</div></section>

<section id="features" class="sec"><div class="wrap">
  <div class="head"><p class="k">{e(t["feat_k"])}</p><h2>{e(t["feat_h"])}</h2></div>
  <div class="cells three">{feats}</div>
</div></section>

<section id="ai" class="sec"><div class="wrap split rev">
  <img class="shot" src="{img}{lang}-plan.png" alt="{e(t["alt_plan"])}" loading="lazy" width="1280" height="860">
  <div>
    <p class="k">{e(t["ai_k"])}</p>
    <h2>{e(t["ai_h"])}</h2>
    <p class="p">{e(t["ai_p"])}</p>
    <p class="p"><a class="more" href="{REPO}#ai-mode-the-agent-proposes-you-decide">{e(t["ai_link"])} →</a></p>
  </div>
</div></section>

<section id="compaction" class="sec"><div class="wrap">
  <div class="head"><p class="k">{e(t["comp_k"])}</p><h2>{e(t["comp_h"])}</h2></div>
  <div class="cells three">{comps}</div>
</div></section>

<section class="sec tight"><div class="wrap">
  <div class="stats">{stats}</div>
</div></section>

<section class="sec"><div class="wrap split">
  <div><p class="k">{e(t["safe_k"])}</p><h2>{e(t["safe_h"])}</h2></div>
  <ul class="lines">{safe}</ul>
</div></section>

<section id="guides" class="sec"><div class="wrap">
  <div class="head"><p class="k">{e(t["guides_k"])}</p><h2>{e(t["guides_h"])}</h2></div>
  <div class="cells three">{guides}</div>
</div></section>

<section id="faq" class="sec"><div class="wrap split">
  <div><p class="k">{e(t["faq_k"])}</p><h2>{e(t["faq_h"])}</h2></div>
  <dl class="faq">{faq}</dl>
</div></section>

<section id="install" class="sec"><div class="wrap">
  <div class="band">
    <h2>{e(t["band_h"])}<span class="stop" aria-hidden="true"></span></h2>
    <p>{e(t["band_p"])}</p>
    <div class="oneliner dark"><code>{e(INSTALL)}</code>{copy_btn}</div>
    <div class="cta"><a class="btn light" href="{REPO}#install">{e(t["band_b"])}</a>
      <a class="btn ghost-dark" href="{PATREON}">Patreon</a></div>
  </div>
</div></section>
</main>

<footer><div class="wrap foot">
  <div class="foot-brand"><a class="brand" href="#">{MARK}<span>wsldu</span></a><p>{e(t["foot"])}</p>
    <a class="lang" href="{t["other_href"]}">{e(t["other"])}</a></div>
  {cols}
</div></footer>
<script>
document.querySelectorAll(".copy").forEach(function (b) {{
  b.addEventListener("click", function () {{
    navigator.clipboard.writeText(b.dataset.copy).then(function () {{
      var old = b.textContent; b.textContent = "{e(t["copied"])}"; setTimeout(function () {{ b.textContent = old; }}, 1500);
    }});
  }});
}});
var map = document.querySelector(".vhdx");
map.querySelectorAll(".seg button").forEach(function (b) {{
  b.addEventListener("click", function () {{
    map.dataset.state = b.dataset.state;
    map.querySelectorAll(".seg button").forEach(function (o) {{ o.setAttribute("aria-pressed", String(o === b)); }});
  }});
}});
var menu = document.querySelector(".menu-btn"), nav = document.getElementById("nav");
menu.addEventListener("click", function () {{
  var open = menu.getAttribute("aria-expanded") !== "true";
  menu.setAttribute("aria-expanded", String(open)); nav.classList.toggle("open", open);
}});
nav.addEventListener("click", function (ev) {{
  if (ev.target.closest("a")) {{ menu.setAttribute("aria-expanded", "false"); nav.classList.remove("open"); }}
}});
</script>
</body>
</html>
"""


FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="2" y="2" width="20" height="20" rx="5" fill="#0b0b0d"/>'
           '<path d="M7 16V9M10.5 16v-4M14 16v-2" stroke="#fff" stroke-width="2" stroke-linecap="round"/>'
           '<rect x="16.25" y="7.5" width="2.5" height="8.5" rx="1" fill="#2bb39b"/></svg>')


def sitemap():
    """Every page with its translation. To submit once in Google Search Console and Bing Webmaster Tools."""
    today = datetime.date.today().isoformat()
    urls = []
    for g in [None, *GUIDES]:
        alt = "".join(f'<xhtml:link rel="alternate" hreflang="{x}" href="{url(x, g)}"/>' for x in ("en", "fr"))
        urls += [f"<url><loc>{url(lang, g)}</loc><lastmod>{today}</lastmod>{alt}</url>" for lang in ("en", "fr")]
    with open(os.path.join(SITE, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                'xmlns:xhtml="http://www.w3.org/1999/xhtml">\n' + "\n".join(urls) + "\n</urlset>\n")


def main():
    os.makedirs(os.path.join(SITE, "fr"), exist_ok=True)
    os.makedirs(os.path.join(SITE, "img"), exist_ok=True)
    for name in os.listdir(os.path.join(ROOT, "docs", "img")):
        shutil.copy(os.path.join(ROOT, "docs", "img", name), os.path.join(SITE, "img", name))
    with open(os.path.join(SITE, "img", "favicon.svg"), "w", encoding="utf-8") as f:
        f.write(FAVICON)
    for lang, path in (("en", "index.html"), ("fr", "fr/index.html")):
        with open(os.path.join(SITE, path), "w", encoding="utf-8") as f:
            f.write(page(lang))
    shutil.rmtree(os.path.join(SITE, "guides"), ignore_errors=True)
    shutil.rmtree(os.path.join(SITE, "fr", "guides"), ignore_errors=True)
    for g in GUIDES:
        for lang in ("en", "fr"):
            d = os.path.join(SITE, *(["fr"] if lang == "fr" else []), "guides", g[lang]["slug"])
            os.makedirs(d)
            with open(os.path.join(d, "index.html"), "w", encoding="utf-8") as f:
                f.write(guide_page(lang, g))
    sitemap()
    open(os.path.join(SITE, ".nojekyll"), "w").close()
    print("site/ built")


if __name__ == "__main__":
    main()
