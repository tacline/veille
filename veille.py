"""Agrégateur RSS perso : lit feeds.json, récupère les flux, génère veille.html (+ feeds.opml).
Aucune dépendance : Python 3 standard uniquement.  Usage :  py veille.py  [--open]
"""
import html, json, random, re, sys, time, webbrowser, urllib.error, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "feeds.json"
OUT_HTML = HERE / "veille.html"
OUT_OPML = HERE / "feeds.opml"
ATOM = "{http://www.w3.org/2005/Atom}"
MEDIA = "{http://search.yahoo.com/mrss/}"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) VeillePerso/1.0"


def parse_date(s):
    if not s:
        return None
    s = s.strip()
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def clean(text, limit=260):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    return text[:limit].rsplit(" ", 1)[0] + "…" if len(text) > limit else text


def find_image(el, raw_desc):
    for tag in (MEDIA + "thumbnail", MEDIA + "content", "enclosure"):
        for m in el.iter(tag):
            url = m.get("url")
            if url and (tag != "enclosure" or "image" in (m.get("type") or "image")):
                return url
    m = re.search(r'<img[^>]+src="([^"]+)"', raw_desc or "")
    return m.group(1) if m else None


def download(url, tries=3):
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            return urllib.request.urlopen(req, timeout=20).read()
        except urllib.error.HTTPError as e:  # 429 / 5xx : on réessaie un peu plus tard
            if attempt == tries - 1 or (e.code != 429 and e.code < 500):
                raise
            time.sleep(4 * (attempt + 1) + random.random() * 3)


def fetch(feed):
    try:
        root = ET.fromstring(download(feed["url"]))
    except Exception as e:  # flux en panne : on continue sans lui
        return feed, [], f"{type(e).__name__}: {e}"
    items = []
    for it in root.iter("item"):
        desc = it.findtext("description") or ""
        items.append({
            "title": it.findtext("title"), "link": it.findtext("link"),
            "date": parse_date(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")),
            "summary": clean(desc), "image": find_image(it, desc),
        })
    for it in root.iter(ATOM + "entry"):
        link = it.find(ATOM + "link[@rel='alternate']")
        if link is None:
            link = it.find(ATOM + "link")
        desc = it.findtext(ATOM + "summary") or it.findtext(ATOM + "content") or ""
        items.append({
            "title": it.findtext(ATOM + "title"), "link": link.get("href") if link is not None else None,
            "date": parse_date(it.findtext(ATOM + "published") or it.findtext(ATOM + "updated")),
            "summary": clean(desc), "image": find_image(it, desc),
        })
    return feed, items, None


def main():
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    cutoff = datetime.now(timezone.utc) - timedelta(days=cfg.get("max_age_days", 7))
    per_feed = cfg.get("max_items_per_feed", 25)
    jobs = [(cat, f) for cat in cfg["categories"] for f in cat["feeds"]]

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(lambda j: (j[0], *fetch(j[1])), jobs))

    out, errors = {c["id"]: [] for c in cfg["categories"]}, []
    seen = set()
    for cat, feed, items, err in results:
        cat_cutoff = datetime.now(timezone.utc) - timedelta(days=cat.get("max_age_days", cfg.get("max_age_days", 7)))
        if err:
            errors.append(f'{feed["name"]} — {err}')
            print(f'  ✗ {feed["name"]}: {err}')
            continue
        kept = 0
        for it in sorted(items, key=lambda i: i["date"] or cat_cutoff, reverse=True):
            if not it["title"] or not it["link"] or (it["date"] and it["date"] < cat_cutoff):
                continue
            key = re.sub(r"\W+", "", it["title"].lower())[:80]
            if key in seen or kept >= per_feed:
                continue
            seen.add(key)
            kept += 1
            title = clean(it["title"], 300)
            norm = lambda s: re.sub(r"\W+", "", s.lower())[:40]
            summary = "" if norm(it["summary"]) == norm(title) else it["summary"]
            out[cat["id"]].append({
                "t": title, "l": it["link"].strip(), "s": summary, "img": it["image"],
                "d": it["date"].isoformat() if it["date"] else None, "src": feed["name"],
            })
        print(f'  ✓ {feed["name"]}: {kept} articles')
    for lst in out.values():
        lst.sort(key=lambda a: a["d"] or "", reverse=True)

    data = {"generated": datetime.now(timezone.utc).isoformat(), "errors": errors,
            "categories": [{"id": c["id"], "name": c["name"], "icon": c.get("icon", ""), "items": out[c["id"]]}
                           for c in cfg["categories"]]}
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    OUT_HTML.write_text(TEMPLATE.replace("/*DATA*/null", payload), encoding="utf-8")
    write_opml(cfg)
    total = sum(len(v) for v in out.values())
    print(f"\n{total} articles → {OUT_HTML.name}  ({len(errors)} flux en erreur)")
    if "--open" in sys.argv:
        webbrowser.open(OUT_HTML.as_uri())


def write_opml(cfg):
    e = lambda s: html.escape(s, quote=True)
    body = "".join(
        f'  <outline text="{e(c["name"])}">\n' + "".join(
            f'    <outline type="rss" text="{e(f["name"])}" xmlUrl="{e(f["url"])}"/>\n' for f in c["feeds"])
        + "  </outline>\n" for c in cfg["categories"])
    OUT_OPML.write_text('<?xml version="1.0" encoding="UTF-8"?>\n<opml version="2.0">\n<head><title>Ma veille</title></head>\n'
                        f"<body>\n{body}</body>\n</opml>\n", encoding="utf-8")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ma veille</title>
<link rel="manifest" href="manifest.webmanifest"><link rel="icon" href="icon.svg"><link rel="apple-touch-icon" href="icon.svg">
<meta name="theme-color" content="#b4441c"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">
<style>
:root{--bg:#f6f5f2;--card:#fff;--ink:#1d1d1f;--mute:#6b6b70;--line:#e4e2dc;--acc:#b4441c;--new:#2f7d4f}
@media(prefers-color-scheme:dark){:root{--bg:#141416;--card:#1e1e21;--ink:#ececee;--mute:#9a9aa1;--line:#2d2d31;--acc:#f08a5d;--new:#5cc98a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:14px 20px 0}
.top{display:flex;gap:12px;align-items:center;flex-wrap:wrap;max-width:1100px;margin:auto}
h1{font-size:20px;margin:0 auto 0 0}h1 small{font-weight:400;color:var(--mute);font-size:13px;margin-left:8px}
input,select{font:inherit;padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--ink)}
input{width:220px}label{color:var(--mute);font-size:13px;display:flex;gap:5px;align-items:center}
nav{display:flex;gap:4px;max-width:1100px;margin:12px auto 0;overflow-x:auto}
nav button{font:inherit;border:0;background:none;color:var(--mute);padding:8px 12px;border-bottom:2px solid transparent;cursor:pointer;white-space:nowrap}
nav button.on{color:var(--ink);border-color:var(--acc);font-weight:600}nav .n{font-size:12px;color:var(--mute);margin-left:4px}
main{max-width:1100px;margin:auto;padding:16px 20px 60px}
.day{font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--mute);margin:22px 0 8px}
a.it{display:flex;gap:14px;text-decoration:none;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin-bottom:8px}
a.it:hover{border-color:var(--acc)}a.it.read{opacity:.55}
.it img{width:120px;height:72px;object-fit:cover;border-radius:6px;flex:none;background:var(--line)}
.it h3{margin:0 0 3px;font-size:15.5px;line-height:1.3}.it p{margin:0;color:var(--mute);font-size:13.5px}
.meta{font-size:12px;color:var(--mute);margin-bottom:4px}.meta b{color:var(--acc);font-weight:600}
.new{color:var(--new);font-weight:700;margin-left:6px}.empty{color:var(--mute);padding:40px 0;text-align:center}
.err{font-size:12px;color:var(--mute);margin-top:30px}
@media(max-width:600px){.it img{display:none}input{width:100%}}
</style></head><body>
<header><div class="top"><h1>Ma veille<small id="gen"></small></h1>
<input id="q" type="search" placeholder="Rechercher…"><select id="src"><option value="">Toutes les sources</option></select>
<label><input type="checkbox" id="unread" style="width:auto"> Non lus</label></div><nav id="tabs"></nav></header>
<main id="list"></main>
<script>
const DATA=/*DATA*/null;
const LS=k=>{try{return JSON.parse(localStorage.getItem("veille_"+k)||"null")}catch(e){return null}},SS=(k,v)=>{try{localStorage.setItem("veille_"+k,JSON.stringify(v))}catch(e){}};
const lastVisit=LS("lastVisit")||0;SS("lastVisit",Date.now());
let readSet=new Set(LS("read")||[]),cur=LS("tab")||"all";
const all=DATA.categories.flatMap(c=>c.items.map(i=>({...i,cat:c})));
const esc=s=>(s||"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmtDay=d=>{if(!d)return"Sans date";const x=new Date(d),t=new Date();const diff=Math.floor((new Date(t.toDateString())-new Date(x.toDateString()))/864e5);
 return diff===0?"Aujourd'hui":diff===1?"Hier":x.toLocaleDateString("fr-FR",{weekday:"long",day:"numeric",month:"long"})};
document.getElementById("gen").textContent="mis à jour "+new Date(DATA.generated).toLocaleString("fr-FR",{dateStyle:"short",timeStyle:"short"});
function tabs(){const t=document.getElementById("tabs");const mk=(id,label,n)=>`<button data-id="${id}" class="${cur===id?"on":""}">${label}<span class="n">${n}</span></button>`;
 t.innerHTML=mk("all","Tout",all.length)+DATA.categories.map(c=>mk(c.id,c.icon+" "+esc(c.name),c.items.length)).join("");
 t.querySelectorAll("button").forEach(b=>b.onclick=()=>{cur=b.dataset.id;SS("tab",cur);document.getElementById("src").value="";sources();tabs();render()})}
function sources(){const s=document.getElementById("src");const names=[...new Set(pool().map(i=>i.src))].sort();
 s.innerHTML='<option value="">Toutes les sources</option>'+names.map(n=>`<option>${esc(n)}</option>`).join("")}
const pool=()=>cur==="all"?all.slice().sort((a,b)=>(b.d||"").localeCompare(a.d||"")):all.filter(i=>i.cat.id===cur);
function render(){const q=document.getElementById("q").value.toLowerCase().trim(),src=document.getElementById("src").value,ur=document.getElementById("unread").checked;
 const items=pool().filter(i=>(!src||i.src===src)&&(!ur||!readSet.has(i.l))&&(!q||(i.t+" "+i.s+" "+i.src).toLowerCase().includes(q)));
 let h="",day=null;for(const i of items){const d=fmtDay(i.d);if(d!==day){h+=`<div class="day">${d}</div>`;day=d}
  const isNew=i.d&&new Date(i.d).getTime()>lastVisit&&lastVisit,time=i.d?new Date(i.d).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"}):"";
  h+=`<a class="it ${readSet.has(i.l)?"read":""}" href="${esc(i.l)}" target="_blank" rel="noopener" data-l="${esc(i.l)}">${i.img?`<img loading="lazy" src="${esc(i.img)}" onerror="this.remove()">`:""}
  <div><div class="meta">${cur==="all"?i.cat.icon+" ":""}<b>${esc(i.src)}</b> · ${time}${isNew?'<span class="new">● nouveau</span>':""}</div><h3>${esc(i.t)}</h3>${i.s?`<p>${esc(i.s)}</p>`:""}</div></a>`}
 if(!items.length)h='<div class="empty">Rien à afficher.</div>';
 if(DATA.errors.length)h+=`<div class="err">Flux injoignables lors de la dernière mise à jour : ${DATA.errors.map(esc).join(" · ")}</div>`;
 const L=document.getElementById("list");L.innerHTML=h;
 L.querySelectorAll("a.it").forEach(a=>a.addEventListener("click",()=>{readSet.add(a.dataset.l);SS("read",[...readSet].slice(-3000));a.classList.add("read")}))}
["q","src","unread"].forEach(id=>document.getElementById(id).addEventListener("input",render));
tabs();sources();render();
let hiddenAt=0;document.addEventListener("visibilitychange",()=>{if(document.hidden)hiddenAt=Date.now();
 else if(location.protocol.startsWith("http")&&hiddenAt&&Date.now()-hiddenAt>20*60e3)location.reload()});
</script></body></html>"""

if __name__ == "__main__":
    main()
