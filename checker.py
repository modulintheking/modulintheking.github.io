#!/usr/bin/env python3
"""Volleyball kit price finder. Run: python checker.py [--demo | --test URL]"""
import html, itertools, json, os, re, sqlite3, sys, time
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit
from urllib.robotparser import RobotFileParser
import requests

UA = "VolleyKitChecker/1.0 (personal price check, once a day)"

def allowed(url):
    p = urlsplit(url)
    r = requests.get(f"{p.scheme}://{p.netloc}/robots.txt", headers={"User-Agent": UA}, timeout=20)
    if r.status_code in (404, 410): return True
    r.raise_for_status()
    rp = RobotFileParser(); rp.parse(r.text.splitlines())
    return rp.can_fetch(UA, url)

def fetch(url):
    if not allowed(url): raise RuntimeError("blocked by the shop's robots.txt")
    r = requests.get(url, headers={"User-Agent": UA}, timeout=30)
    r.raise_for_status()
    time.sleep(3)
    return r.text

def walk(x):
    if isinstance(x, dict):
        yield x
        for v in x.values(): yield from walk(v)
    elif isinstance(x, list):
        for v in x: yield from walk(v)

def types(d):
    t = d.get("@type", [])
    return t if isinstance(t, list) else [t]

def norm(s): return str(s).strip().lower().replace(",", ".").removeprefix("eu").strip()

def read_offers(page):
    """All offers in the page's schema.org Product data."""
    out = []
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I):
        try: data = json.loads(block.strip(), strict=False)
        except ValueError: continue
        for prod in walk(data):
            if "Product" not in types(prod): continue
            for o in walk(prod.get("offers", [])):
                if "Offer" not in types(o) and "price" not in o: continue
                spec = o.get("priceSpecification")
                price = o.get("price", spec.get("price") if isinstance(spec, dict) else None)
                if price is None: continue
                item = o.get("itemOffered") if isinstance(o.get("itemOffered"), dict) else {}
                out.append({
                    "name": o.get("name") or prod.get("name", "?"),
                    "price": float(str(price).replace(",", ".")),
                    "currency": o.get("priceCurrency", "EUR"),
                    "size": o.get("size") or item.get("size") or prod.get("size"),
                    "stock": str(o.get("availability", "")).split("/")[-1]})
    return out

def read_tags(page):
    """Second way: price in <meta>/itemprop tags. Takes the first price on the page."""
    def first(*keys):
        for tag in re.findall(r"<[a-zA-Z][^>]*>", page):
            a = {k.lower(): v for k, _, v in re.findall(r"""([\w:-]+)\s*=\s*(["'])(.*?)\2""", tag, re.S)}
            if (a.get("itemprop") or a.get("property")) in keys and a.get("content"):
                return html.unescape(a["content"]).strip()
    price = first("price", "product:price:amount", "og:price:amount")
    if not price or not re.fullmatch(r"\d+([.,]\d{1,2})?", price): return []
    return [{"name": first("og:title", "name") or "?", "price": float(price.replace(",", ".")),
             "currency": first("priceCurrency", "product:price:currency", "og:price:currency") or "?",
             "size": None, "stock": str(first("availability") or "").split("/")[-1], "tags": True}]

def pick(page, size, code):
    offers = read_offers(page) or read_tags(page)
    if not offers: raise RuntimeError("no readable product data on this page")
    notes = ["read the second way, compare with the shop page"] if offers[0].get("tags") else []
    if code and code.lower() not in page.lower(): notes.append("code not found, check it is the right item")
    if size:
        sized = [o for o in offers if o["size"]]
        if sized:
            offers = [o for o in sized if norm(o["size"]) == norm(size)]
            if not offers: raise RuntimeError(f"size {size} not listed")
        else: notes.append(f"check size {size} on the shop page")
    offers = [o for o in offers if o["currency"] == "EUR"]
    if not offers: raise RuntimeError("no price in EUR")
    live = [o for o in offers if o["stock"] not in ("OutOfStock", "SoldOut", "Discontinued")]
    if not live: raise RuntimeError("out of stock")
    best = min(live, key=lambda o: o["price"])
    if best["stock"] != "InStock": notes.append("stock not confirmed")
    return {**best, "notes": notes}

def basket_cost(rows):
    """Total for one choice of offers, charging shipping once per shop."""
    shops = {}
    for r in rows: shops.setdefault(r["shop"], []).append(r)
    total = 0
    for items in shops.values():
        goods = sum(r["price"] * r["qty"] for r in items)
        free = items[0].get("free_over")
        total += goods + (0 if free is not None and goods >= free else max(r["shipping"] for r in items))
    return round(total, 2)

def cheapest_kit(groups):
    combos = 1
    for g in groups: combos *= len(g)
    if not groups or combos > 500_000: return None
    return min(itertools.product(*groups), key=basket_cost)

def alert(text):
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not (token and chat): return print("ALERT:", text)
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": text}, timeout=20).raise_for_status()
    except requests.RequestException as e:
        print("Telegram failed:", type(e).__name__)  # never print the URL: it holds the token

def photos(name):
    """Up to 4 pictures from docs/photos/<item name>/. Makes the folder if missing."""
    safe = re.sub(r'[<>:"/\\|?*]', "-", name).strip(" .")
    folder = os.path.join("docs", "photos", safe)
    os.makedirs(folder, exist_ok=True)
    files = sorted(f for f in os.listdir(folder) if f.lower().endswith((".jpg", ".jpeg", ".png", ".webp")))[:4]
    return "".join(f"<a href='photos/{quote(safe)}/{quote(f)}'><img src='photos/{quote(safe)}/{quote(f)}' alt='{html.escape(name)}'></a>"
                   for f in files)

GALLERY = """<style>dialog{border:0;padding:0;background:#000;width:100vw;height:100dvh;max-width:100vw;max-height:100dvh}
dialog img{width:100%;height:100%;object-fit:contain}dialog button{position:fixed;background:#0009;color:#fff;border:0;font-size:2rem;width:3rem;height:3rem;border-radius:50%;cursor:pointer}
#prev{left:.5rem;top:45%}#next{right:.5rem;top:45%}#close{right:.5rem;top:.5rem}</style>
<dialog id=box><img id=big alt=""><button id=prev aria-label=Previous>‹</button><button id=next aria-label=Next>›</button><button id=close aria-label=Close>×</button></dialog>
<script>
let set = [], i = 0, x = 0;
const show = n => { i = (n + set.length) % set.length; big.src = set[i].href; };
document.querySelectorAll('.ph a').forEach(a => a.onclick = e => {
  e.preventDefault(); set = [...a.parentNode.children];
  prev.hidden = next.hidden = set.length < 2;
  show(set.indexOf(a)); box.showModal();
});
prev.onclick = () => show(i - 1);
next.onclick = big.onclick = () => show(i + 1);
document.getElementById('close').onclick = () => box.close();
box.onkeydown = e => { if (e.key === 'ArrowLeft') show(i - 1); if (e.key === 'ArrowRight') show(i + 1); };
box.ontouchstart = e => x = e.touches[0].clientX;
box.ontouchend = e => { const d = e.changedTouches[0].clientX - x; if (Math.abs(d) > 50) show(d < 0 ? i + 1 : i - 1); };
</script>"""

STYLE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Kit prices</title>
<link href="https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600&family=Barlow+Condensed:ital,wght@0,700;1,800&display=swap" rel=stylesheet>
<style>
:root{color-scheme:dark;--bg:#070d1c;--card:#101a31;--line:#ffffff17;--mute:#9aa8c7;--gold:#ffd23f;--blue:#2f6bff;--head:'Barlow Condensed','Arial Narrow',sans-serif}
*{box-sizing:border-box}
body{margin:0;background:radial-gradient(900px 500px at 85% -5%,#2f6bff40,transparent),radial-gradient(700px 500px at -10% 30%,#ffd23f14,transparent),var(--bg);color:#f4f7ff;font:16px/1.5 Barlow,system-ui,sans-serif;min-height:100vh}
main{max-width:56rem;margin:auto;padding:1.5rem 1rem 4rem}a{color:inherit}
header{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:.5rem;color:var(--mute);font-size:.9rem}
.logo{font:italic 800 1.7rem var(--head);color:#fff;text-transform:uppercase}.logo b{color:var(--gold)}
.hero{position:relative;overflow:hidden;margin:1.5rem 0 3rem;padding:2rem;border-radius:28px;background:linear-gradient(125deg,#1745c9,#2f6bff 55%,#0d2a80);box-shadow:0 30px 60px -20px #2f6bff80;animation:up .7s both}
.hero:after{content:"";position:absolute;right:-90px;top:-90px;width:300px;height:300px;border-radius:50%;border:46px solid #ffd23f;opacity:.9}
.hero>*{position:relative;z-index:1}.hero p{margin:0;text-transform:uppercase;letter-spacing:.15em;font-size:.8rem;font-weight:600}
.total{font:italic 800 clamp(4rem,15vw,7.5rem)/1 var(--head);margin:.3rem 0 1rem;text-shadow:0 8px 30px #0006}
.hero .row{display:flex;justify-content:space-between;gap:1rem;padding:.7rem 1rem;margin-top:.5rem;background:#06102bb3;border:1px solid var(--line);border-radius:14px;text-decoration:none;backdrop-filter:blur(8px)}
.row b{color:var(--gold);white-space:nowrap}.warn{display:inline-block;margin:.3rem .3rem 0 0;padding:.15rem .7rem;border-radius:99px;background:#ffd23f1c;color:var(--gold);font-size:.8rem;text-transform:none;letter-spacing:0}
h2{font:italic 800 2.3rem/1.05 var(--head);text-transform:uppercase;margin:2.5rem 0 .3rem}.meta{color:var(--mute);margin:0 0 1rem}
.ph{display:grid;grid-template-columns:repeat(4,1fr);gap:.7rem;margin-bottom:1rem}.ph a{overflow:hidden;border-radius:16px;background:#fff}
.ph img{display:block;width:100%;aspect-ratio:1;object-fit:cover;transition:transform .35s}.ph a:hover img{transform:scale(1.08)}
.card{display:grid;grid-template-columns:9rem 1fr auto;gap:1rem;align-items:center;padding:1.2rem 1.4rem;margin-bottom:.8rem;background:var(--card);border:1px solid var(--line);border-radius:20px;transition:transform .2s,border-color .2s}
.card:hover{transform:translateY(-3px);border-color:var(--blue)}.card.best{border-color:var(--gold);box-shadow:0 0 35px -10px #ffd23f66}
.price{font:700 2.3rem/1 var(--head)}.tag{display:block;margin-bottom:.4rem;color:var(--gold);font:700 .8rem Barlow,sans-serif;text-transform:uppercase;letter-spacing:.12em}
.card small{color:var(--mute);display:block}.btn{padding:.7rem 1.3rem;border-radius:99px;background:#fff;color:#070d1c;font-weight:600;text-decoration:none;white-space:nowrap}
.best .btn{background:var(--gold)}.err{color:var(--mute);padding:.7rem 1.4rem;border:1px dashed var(--line);border-radius:14px;margin-bottom:.8rem}
@keyframes up{from{opacity:0;transform:translateY(20px)}}
@media(max-width:600px){.card{grid-template-columns:1fr}.ph{grid-template-columns:repeat(2,1fr)}.hero{padding:1.4rem}.hero:after{opacity:.35}}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style><main>"""

BALL3D = """<style>body:after{display:none}
#ball{position:fixed;right:3vw;bottom:4vh;width:clamp(60px,7vw,100px);aspect-ratio:1;z-index:-1;filter:drop-shadow(0 18px 14px #000a)}</style>
<canvas id=ball width=200 height=200 aria-hidden=true></canvas>
<script>
(() => {
  const c = document.getElementById('ball'), g = c.getContext('2d'), N = 200, img = g.createImageData(N, N), d = img.data;
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  function draw(t) {
    const a = still ? .6 : t / 1400, ca = Math.cos(a), sa = Math.sin(a);
    for (let j = 0; j < N; j++) for (let i = 0; i < N; i++) {
      const x = (i + .5) / N * 2 - 1, y = (j + .5) / N * 2 - 1, r = x * x + y * y, k = (j * N + i) * 4;
      if (r > 1) { d[k + 3] = 0; continue; }
      const z = Math.sqrt(1 - r);
      // turn the ball: spin around an upright axis, then tilt it
      const X = x * ca + z * sa, Z = z * ca - x * sa;
      const p = [X * .9 - y * .436, X * .436 + y * .9, Z], m = p.map(Math.abs);
      const f = m.indexOf(Math.max(...m)), u = p[(f + 1) % 3] / m[f];
      const s = [...m].sort((q, w) => w - q);
      const seam = s[0] - s[1] < .018 || Math.abs(Math.abs(u) - .333) < .025;
      const col = seam ? [20, 35, 60] : Math.abs(u) < .333 ? [35, 62, 170] : [255, 199, 31];
      const light = .35 + .65 * Math.max(0, -.45 * x - .55 * y + .7 * z);
      const shine = 90 * Math.pow(Math.max(0, -.3 * x - .4 * y + .866 * z), 30);
      for (let n = 0; n < 3; n++) d[k + n] = col[n] * light + shine;
      d[k + 3] = Math.min(1, (1 - r) * 60) * 255;
    }
    g.putImageData(img, 0, 0);
    if (!still) requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
})();
</script>"""

def arena():
    """Volleyball arena background, drawn with code (no image files)."""
    def uri(s): return "data:image/svg+xml," + quote(s)
    court = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1600 900' preserveAspectRatio='xMidYMax slice'>"
             "<defs><pattern id='n' width='34' height='34' patternUnits='userSpaceOnUse'><path d='M34 0H0V34' fill='none' stroke='#fff' stroke-opacity='.16' stroke-width='2'/></pattern>"
             "<radialGradient id='l'><stop offset='0' stop-color='#bcd4ff' stop-opacity='.55'/><stop offset='1' stop-color='#bcd4ff' stop-opacity='0'/></radialGradient></defs>"
             "<rect width='1600' height='900' fill='#081028'/><ellipse cx='180' cy='0' rx='520' ry='420' fill='url(#l)'/><ellipse cx='1420' cy='0' rx='520' ry='420' fill='url(#l)'/>"
             "<rect y='250' width='1600' height='170' fill='url(#n)'/><path d='M0 250H1600' stroke='#fff' stroke-width='12' stroke-opacity='.75'/><path d='M0 420H1600' stroke='#fff' stroke-width='4' stroke-opacity='.4'/>"
             "<path d='M0 540H1600V900H0Z' fill='#12696e'/><path d='M330 560H1270L1560 900H40Z' fill='#d9772b'/>"
             "<g fill='none' stroke='#fff' stroke-width='6' stroke-opacity='.85'><path d='M330 560H1270L1560 900M40 900L330 560M235 672H1365M140 783H1460'/></g>"
             "<g stroke='#e8342f' stroke-width='10'><path d='M250 190V330M1350 190V330'/></g></svg>")
    ball = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='-50 -50 100 100'><defs><clipPath id='c'><circle r='47'/></clipPath></defs>"
            "<circle r='47' fill='#f7f7f2'/><g clip-path='url(#c)' fill='none' stroke='#14233c' stroke-width='1.8'>"
            + "".join(f"<g transform='rotate({a})'><path d='M0 0Q20 -8 46 -14L49 8Q24 4 0 0Z' fill='#f28c28'/>"
                      "<path d='M0 0C10 -24 25 -34 36 -36M0 0C22 14 30 28 30 42'/></g>" for a in (0, 120, 240))
            + "</g><circle r='47' fill='none' stroke='#14233c' stroke-width='3'/></svg>")
    spinner = "ball.jpg" if os.path.exists(os.path.join("docs", "ball.jpg")) else uri(ball)  # your own picture, if present
    return f"""<style>
body{{background:#081028}}
body:before{{content:"";position:fixed;inset:0;z-index:-2;background:linear-gradient(#050a1a66,#050a1a99),url("{uri(court)}") center bottom/cover}}
body:after{{content:"";position:fixed;z-index:-1;width:clamp(60px,7vw,100px);aspect-ratio:1;right:3vw;bottom:4vh;border-radius:50%;background:url("{spinner}") center/cover no-repeat;filter:drop-shadow(0 30px 25px #000a);animation:spin 18s linear infinite}}
@keyframes spin{{to{{rotate:360deg}}}}
.card{{background:#0c1530e8}}h2,.meta{{text-shadow:0 2px 10px #000}}
@media(max-width:600px){{body:after{{opacity:.35}}}}
@media(prefers-reduced-motion:reduce){{body:after{{animation:none}}}}
</style>"""

CATS = {"Shoes": ("👟", "shoes.html"), "Arm Sleeves": ("💪", "arm-sleeves.html"),
        "Volleyballs": ("🏐", "volleyballs.html"), "Knee Pads": ("🦵", "knee-pads.html")}

def category(item):
    """Uses "category" from the list if given, otherwise guesses from the name."""
    for c in CATS:
        if str(item.get("category", "")).strip().lower() == c.lower(): return c
    name = item["name"].lower()
    for c, words in (("Arm Sleeves", r"sleeve|armling|unterarm"), ("Knee Pads", r"knee|knie"),
                     ("Shoes", r"shoe|schuh|beyond|speedcourt|sky elite"), ("Volleyballs", r"\bball\b|mikasa|molten|volleyball")):
        if re.search(words, name): return c

KIT = """<style>.tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:.8rem}.tile{background:#0c1530f0;border:1px solid var(--line);border-radius:20px;padding:1.2rem .5rem;text-align:center;text-decoration:none}
.tile i{font-style:normal;font-size:2.4rem;display:block}.tile b{display:block;font:italic 800 1.5rem var(--head);text-transform:uppercase}.tile small{color:var(--gold)}
nav a,.pick{display:inline-block;margin:.5rem .4rem 0 0;padding:.5rem 1.1rem;border-radius:99px;border:1px solid var(--line);background:#0c1530;color:#fff;font:600 1rem Barlow,sans-serif;text-decoration:none;cursor:pointer}
nav a.on,.pick.on{background:var(--gold);color:#000}.pick{margin-bottom:1rem}
@media(max-width:600px){.tiles{grid-template-columns:repeat(2,1fr)}}</style>
<script>
(() => {
let saved = {};
try { saved = JSON.parse(localStorage.getItem('kit-choices')) || {}; } catch (e) {}
const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const cost = rows => {
  const shops = {};
  rows.forEach(r => (shops[r.shop] ||= []).push(r));
  return Object.values(shops).reduce((total, list) => {
    const goods = list.reduce((s, r) => s + r.price * r.qty, 0), free = list[0].free_over;
    return total + goods + (free != null && goods >= free ? 0 : Math.max(...list.map(r => r.shipping)));
  }, 0);
};
const low = item => Math.min(...item.offers.map(o => cost([o])));
const chosen = cat => {
  const list = DATA.filter(i => i.cat === cat && i.offers.length).sort((a, b) => low(a) - low(b));
  return saved[cat] === '' ? null : list.find(i => i.name === saved[cat]) || list[0];
};
function draw() {
  document.querySelectorAll('[data-pick]').forEach(b => {
    const c = chosen(b.dataset.cat), on = b.dataset.pick === (c ? c.name : '');
    b.classList.toggle('on', on);
    b.textContent = b.dataset.pick ? (on ? '● In my kit' : '○ Choose this one') : (on ? '● Category skipped' : '○ Skip this category');
  });
  const box = document.getElementById('kit');
  if (!box) return;
  const items = CATS.map(chosen).filter(Boolean);
  const size = items.reduce((n, i) => n * i.offers.length, 1);
  let best = [];
  if (size <= 100000) {
    let all = [[]];
    items.forEach(i => all = all.flatMap(k => i.offers.map(o => [...k, o])));
    best = all.reduce((a, b) => cost(b) < cost(a) ? b : a);
  } else best = items.map(i => i.offers.reduce((a, b) => cost([b]) < cost([a]) ? b : a));
  const unknown = best.some(r => r.notes.includes('delivery cost not included'));
  box.innerHTML = '<p>Your best kit today</p><div class=total>€' + cost(best).toFixed(2) + '</div>' +
    (unknown ? '<span class=warn>⚠ some delivery costs are not included</span>' : '') +
    CATS.map(cat => {
      const r = best.find(x => x.cat === cat);
      const none = saved[cat] === '' ? 'skipped' : 'nothing available';
      return r ? `<a class=row href="${esc(r.url)}" target=_blank rel=noopener><span><strong>${cat}</strong> · ${esc(r.item)} · ${esc(r.shop)}</span><b>€${(r.price * r.qty).toFixed(2)}</b></a>`
               : `<div class=row><span><strong>${cat}</strong> · ${none}</span><b>—</b></div>`;
    }).join('');
}
document.querySelectorAll('[data-pick]').forEach(b => b.onclick = () => {
  saved[b.dataset.cat] = b.dataset.pick;
  try { localStorage.setItem('kit-choices', JSON.stringify(saved)); } catch (e) {}
  draw();
});
draw();
})();
</script>"""

def report(results, kit, now, demo):
    e = html.escape
    chips = lambda notes: "".join(f"<span class=warn>⚠ {e(n)}</span>" for n in notes)
    data, sections = [], {c: "" for c in CATS}
    for item, rows, errors in results:
        cat, name = category(item), item["name"]
        if not cat:
            print(f'"{name}" has no category. Add "category": "Shoes" (or another one) to it.')
            continue
        data.append({"name": name, "cat": cat, "offers": [{**{k: r[k] for k in ("shop", "url", "price", "qty", "shipping", "free_over", "notes", "item")}, "cat": cat} for r in rows]})
        size = f"Size {e(str(item['size']))} · " if item.get("size") not in (None, "") else ""
        target = f"target €{item['target']:.2f}" if item["target"] else "no target yet"
        pick = f"<button class=pick data-cat='{cat}' data-pick=\"{e(name)}\"></button>" if rows else ""
        part = f"<h2>{e(name)}</h2><p class=meta>{size}{target}</p><div class=ph>{photos(name)}</div>{pick}"
        for n, r in enumerate(sorted(rows, key=lambda r: basket_cost([r]))):
            cost = basket_cost([r])
            tag = "<span class=tag>★ Lowest found</span>" if n == 0 else ""
            hit = "<span class=tag>Target reached</span>" if cost <= item["target"] else ""
            part += (f"<article class='card{' best' if n == 0 else ''}'><div>{tag}<div class=price>€{cost:.2f}</div>{hit}</div>"
                     f"<div><strong>{e(r['shop'])} · {e(r['country'])}</strong><small>{e(r['name'])}</small>"
                     f"<small>{r['qty']} × €{r['price']:.2f} · lowest item price seen €{r['low']:.2f}</small>{chips(r['notes'])}</div>"
                     f"<a class=btn href='{e(r['url'])}' target=_blank rel=noopener>View deal →</a></article>")
        sections[cat] += part + "".join(f"<div class=err>{e(s)}: {e(m)}</div>" for s, m in errors)

    header = ("<header><a class=logo href=index.html style='text-decoration:none'>Kit<b>Prices</b></a>"
              f"<span>{'DEMO with made-up prices · ' if demo else ''}Checked {now} UTC · Austria</span></header>")
    script = (f"<script>const CATS={json.dumps(list(CATS))}, DATA=" + json.dumps(data).replace("</", "<\\/") + ";</script>" + KIT)
    tiles = ""
    for cat, (icon, _) in CATS.items():
        prices = [basket_cost([o]) for d in data if d["cat"] == cat for o in d["offers"]]
        note = f"from €{min(prices):.2f}" if prices else "nothing available"
        tiles += f"<a class=tile href={CATS[cat][1]}><i>{icon}</i><b>{cat}</b><small>{note}</small></a>"
    pages = {"index.html": f"<section class=hero id=kit></section><div class=tiles>{tiles}</div>"}
    for cat, (icon, filename) in CATS.items():
        nav = "<nav><a href=index.html>← Home</a>" + "".join(
            f"<a href={f}{' class=on' if c == cat else ''}>{c}</a>" for c, (_, f) in CATS.items()) + "</nav>"
        skip = f"<button class=pick data-cat='{cat}' data-pick=''></button>" if sections[cat] else "<div class=err>Nothing added yet.</div>"
        pages[filename] = nav + skip + sections[cat]
    os.makedirs("docs", exist_ok=True)
    for filename, body in pages.items():
        with open(os.path.join("docs", filename), "w", encoding="utf-8") as f:
            f.write(STYLE + arena() + ("" if os.path.exists(os.path.join("docs", "ball.jpg")) else BALL3D) + header + body + "</main>" + GALLERY + script)

def num(value, default=None):
    """Accepts 5, "5", "5,99" or "€5.99". Other words give the default."""
    try: return float(str(value).replace("€", "").replace(",", ".").strip())
    except ValueError: return default

def run(config, get, dbfile, demo=False):
    db = sqlite3.connect(dbfile)
    db.execute("CREATE TABLE IF NOT EXISTS prices(time, item, size, url, price, delivered)")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    results, groups = [], []
    for item in config["items"]:
        rows, errors = [], []
        size = str(item.get("size") or "").strip()
        item["target"] = num(item.get("target"), 0.0)
        for offer in item["offers"]:
            url = offer["url"]
            try: found = pick(get(url), size, item.get("code"))
            except Exception as ex:
                errors.append((offer["shop"], str(ex))); continue
            shipping = num(offer.get("shipping"))
            if shipping is None: found["notes"].append("delivery cost not included")
            row = {**offer, **found, "item": item["name"], "qty": int(num(item.get("qty"), 1)),
                   "shipping": shipping or 0.0, "free_over": num(offer.get("free_over"))}
            key = (item["name"], size, url)
            where = "FROM prices WHERE item=? AND size=? AND url=?"
            last = db.execute(f"SELECT delivered {where} ORDER BY rowid DESC LIMIT 1", key).fetchone()
            cost = basket_cost([row])
            db.execute("INSERT INTO prices VALUES(?,?,?,?,?,?)", (now, *key, row["price"], cost))
            row["low"] = db.execute(f"SELECT MIN(price) {where}", key).fetchone()[0]
            if cost <= item["target"] and (not last or last[0] > item["target"] or cost < last[0]):
                warn = "".join(f"\nCheck: {n}" for n in row["notes"])
                alert(f"{item['name']}: €{cost:.2f} delivered at {row['shop']}\n{url}{warn}")
            rows.append(row)
        results.append((item, rows, errors))
        groups.append(rows)
        for s, m in errors: print(f"{item['name']} / {s}: {m}")
    db.commit()
    report(results, cheapest_kit(groups) if all(groups) else None, now, demo)
    print("Report written to docs/index.html")

def demo():
    def page(name, price, size=None):
        o = {"@type": "Offer", "price": price, "priceCurrency": "EUR", "availability": "https://schema.org/InStock"}
        if size: o["size"] = size
        return f'<script type="application/ld+json">{json.dumps({"@type": "Product", "name": name, "offers": o})}</script>'
    pages = {"#a-shoe": page("Demo shoe", 95, "44"), "#b-shoe": page("Demo shoe", 99, "44"),
             "#a-pad": page("Demo knee pads", 25, "M"), "#b-pad": page("Demo knee pads", 22, "M")}
    a = {"shop": "Demo shop A", "country": "DE", "shipping": 7, "free_over": 100}
    b = {"shop": "Demo shop B", "country": "IT", "shipping": 9, "free_over": None}
    items = [{"name": n, "size": s, "target": t, "offers": [{**a, "url": f"#a-{k}"}, {**b, "url": f"#b-{k}"}]}
             for n, s, t, k in (("Demo shoe", "44", 105, "shoe"), ("Demo knee pads", "M", 25, "pad"))]
    run({"items": items}, pages.__getitem__, ":memory:", demo=True)

if __name__ == "__main__":
    if "--demo" in sys.argv: demo()
    elif "--test" in sys.argv:
        url = sys.argv[sys.argv.index("--test") + 1]
        page = fetch(url)
        print(json.dumps(read_offers(page) or read_tags(page), indent=2, ensure_ascii=False))
    else:
        with open("watchlist.json", encoding="utf-8") as f:
            text = f.read()
        try: config = json.loads(text)
        except json.JSONDecodeError as ex:
            lines = text.splitlines()
            print(f"Mistake in watchlist.json near line {ex.lineno}. Check these lines:")
            for n in range(max(ex.lineno - 1, 1), ex.lineno + 1):
                print(f"{n}: {lines[n - 1].strip()[:150]}")
            print('Look for a missing or extra comma, or a word without "quotes".')
            sys.exit(1)
        run(config, fetch, "prices.db")
