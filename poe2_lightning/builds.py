"""Build import: Path of Building (PoE2) codes pasted directly or as pobb.in / pastebin links.

Format (PathOfBuilding-PoE2 src/Classes/ImportTab.lua): base64 with -_ for +/ (URL-safe) of zlib-deflated XML
whose root is <PathOfBuilding2>. Raw-code URLs come from PoB's own src/Modules/BuildSiteTools.lua.
Read-only: nothing here logs in, posts, or touches the game (D-001).
"""

import base64
import hashlib
import html
import binascii
import re
import xml.etree.ElementTree as ET
import zlib
from urllib.parse import quote, urlencode

# PoB BuildSiteTools.lua websiteList. pobb.in verified with a real fetch (tests/fixtures/pob_pobbin_*.txt);
# pastebin taken from PoB's source only.
SITES = [
    (re.compile(r"^(?:https?://)?(?:www\.)?pobb\.in/([\w-]+)/?\s*$"), "https://pobb.in/pob/{}"),
    (re.compile(r"^(?:https?://)?(?:www\.)?pastebin\.com/(?:raw/)?(\w+)/?\s*$"), "https://pastebin.com/raw/{}"),
]
MAX_CODE = 1_000_000  # characters of base64
MAX_XML = 5_000_000   # bytes after inflate: blocks zip bombs
ROOT = "PathOfBuilding2"


def raw_url(link: str) -> str | None:
    """Raw-code URL for a supported build-site link, else None."""
    for pattern, raw in SITES:
        if m := pattern.match(link.strip()):
            return raw.format(m.group(1))
    return None


def decode(code: str) -> ET.Element:
    """PoB code -> XML root. ValueError on anything that is not a PoE2 PoB build."""
    code = "".join(code.split())
    if not code or len(code) > MAX_CODE:
        raise ValueError("empty or oversized build code")
    try:
        raw = base64.urlsafe_b64decode(code + "=" * (-len(code) % 4))
        inflater = zlib.decompressobj()
        xml = inflater.decompress(raw, MAX_XML)
    except (binascii.Error, zlib.error) as e:
        raise ValueError(f"not a PoB build code: {e}") from None
    if inflater.unconsumed_tail:
        raise ValueError("build XML too large")
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise ValueError("build XML with DOCTYPE/ENTITY rejected")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError(f"build XML does not parse: {e}") from None
    if root.tag != ROOT:
        raise ValueError(f"root is <{root.tag}>, expected <{ROOT}> (PoE1 builds are not supported)")
    return root


def _item(text: str) -> dict | None:
    lines = [ln.strip() for ln in (text or "").strip().splitlines()]
    if not lines or not lines[0].startswith("Rarity: "):
        return None
    rarity = lines[0].removeprefix("Rarity: ").upper()
    two_line = rarity in ("RARE", "UNIQUE") and len(lines) > 2
    return dict(rarity=rarity, name=lines[1] if len(lines) > 1 else None, base=lines[2] if two_line else None,
                mods=_mods(lines))


def _mods(lines: list[str]) -> tuple:
    """Mod lines after PoB's 'Implicits: N' -> ((kind, text), ...); kind is implicit/explicit or a {tag} like desecrated."""
    start = next((i for i, ln in enumerate(lines) if ln.startswith("Implicits: ")), None)
    if start is None:
        return ()
    n, out = int(lines[start].split(": ")[1]), []
    for i, ln in enumerate(lines[start + 1:]):
        tags = re.findall(r"\{(\w+)[^}]*\}", ln)
        text = re.sub(r"\{[^}]*\}", "", ln).strip()
        kind = next((k for k in tags if k in ("desecrated", "crafted", "rune", "enchant", "fractured")),
                    "implicit" if i < n else "explicit")
        if text and text != "Corrupted":
            out.append((kind, text))
    return tuple(out)


def parse(root: ET.Element) -> dict:
    """Class, ascendancy, level, enabled skill groups (names; name/level/quality), PoB stats, main group, items (rarity/name/base/slot), unique names."""
    b = root.find("Build")
    b = b.attrib if b is not None else {}
    slot = {}
    for x in root.iter("Slot"):  # equipped slot per item id; tree-socketed jewels have none
        if x.get("itemId", "0") != "0":
            slot.setdefault(x.get("itemId"), x.get("name"))
    items = [i | {"slot": slot.get(e.get("id"))} for e in root.iter("Item") if (i := _item(e.text))]
    groups = [[(g.get("nameSpec"), g.get("level"), g.get("quality")) for g in s.findall("Gem") if g.get("nameSpec")]
              for s in root.iter("Skill") if s.get("enabled", "true") == "true"]
    stats = {x.get("stat"): float(x.get("value")) for x in root.iter("PlayerStat")
             if re.fullmatch(r"-?[\d.]+", x.get("value", ""))}  # PoB's own calcs, saved with the code
    k, every = b.get("mainSocketGroup", ""), list(root.iter("Skill"))  # 1-based, counts disabled groups too
    main = every[int(k) - 1].find("Gem") if k.isdigit() and 0 < int(k) <= len(every) else None
    main = main.get("nameSpec") if main is not None else None
    return dict(class_name=b.get("className"), ascendancy=b.get("ascendClassName"),
                level=int(b["level"]) if b.get("level", "").isdigit() else None,
                skills=[[n for n, *_ in g] for g in groups if g], groups=[g for g in groups if g], stats=stats,
                main=main, items=items,
                uniques=sorted({i["name"] for i in items if i["rarity"] == "UNIQUE" and i["name"]}))


def import_build(text: str, client) -> dict:
    """Pasted PoB code or pobb.in/pastebin link -> parsed build. Links are fetched read-only via `client`."""
    text = text.strip()
    url = raw_url(text)
    if re.match(r"^(?:https?://)?(?:www\.)?poe\.ninja/", text):  # Cloudflare blocks non-browser fetches
        raise ValueError("poe.ninja links can't be fetched by apps. On the build page copy the "
                         "'Import code for Path of Building' box and paste that code here")
    if url is None and re.match(r"^(?:https?://|www\.)", text):
        raise ValueError("unsupported build link; supported: pobb.in, pastebin.com, or paste the PoB code")
    code = client.get_bytes(url).decode("utf-8", "replace") if url else text
    return dict(source=url or "pasted", **parse(decode(code)))


WIKI_API = "https://www.poe2wiki.net/api.php"
WIKI_FILE = "https://www.poe2wiki.net/images/"


def icon_query(names) -> str:
    """poe2wiki Cargo query for the inventory icon of each item/base name (one read-only GET).
    Verified live: Twin Bow -> 'File:Dualstring Bow inventory icon.png' (tests/fixtures/wiki_icons.json)."""
    names = sorted({n.replace('"', "").replace("\\", "") for n in names if n})
    return WIKI_API + "?" + urlencode(dict(
        action="cargoquery", format="json", tables="items", fields="items.name,items.inventory_icon",
        where="items.name IN (%s)" % ",".join(f'"{n}"' for n in names), limit=500))


def _spans(name: str) -> set:
    w = name.split()
    return {" ".join(w[i:j]) for i in range(len(w)) for j in range(i + 1, len(w) + 1)}


def icon_names(items) -> set:
    """Names to look up: item names, bases, and every word run of a magic name (PoB gives magic items no base)."""
    return {x for i in items for x in ((i["name"], i["base"]) if i["base"] or i["rarity"] != "MAGIC"
                                       else _spans(i["name"] or ""))}


def fill_bases(items, known) -> None:
    """Magic items: the longest word run of the name that is a known item ('Compact Transcendent Life Flask of the
    Sylvan' -> 'Transcendent Life Flask') becomes the base, so it gets an icon and a trade search by type."""
    for i in items:
        if not i["base"] and i["rarity"] == "MAGIC" and i["name"]:
            i["base"] = max((x for x in _spans(i["name"]) if x in known), key=len, default=None)


def icons(payload: dict) -> dict:
    """Cargo answer -> {name: image URL}. MediaWiki hashed upload path (md5 of the file name): the wiki's
    bot shield blocks browsers on the Special:FilePath redirect, the direct /images/ path loads."""
    out = {}
    for r in payload.get("cargoquery", []):
        t = {k: html.unescape(v or "") for k, v in r.get("title", {}).items()}  # Cargo HTML-escapes ' as &#039;
        if (f := t.get("inventory icon")) and t.get("name"):
            f = f.removeprefix("File:").replace(" ", "_")
            h = hashlib.md5(f.encode()).hexdigest()
            out.setdefault(t["name"], f"{WIKI_FILE}{h[0]}/{h[:2]}/{quote(f)}")
    return out
