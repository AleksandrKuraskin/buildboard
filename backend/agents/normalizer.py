"""Normalization and database ingestion pipeline for scraped PC part listings."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from parts.models import Part, PartOffer, PriceHistory, Retailer

from .retailers import (
    RETAILER_FETCHERS,
    ProductDetails,
    RawPartListing,
    is_low_res_image_url,
    is_valid_product_title,
)

logger = logging.getLogger(__name__)

# Retailer priority for selecting the best Part presentation image (x-kom is preferred first)
RETAILER_IMAGE_PRIORITY: dict[str, int] = {
    "x-kom": 100,
    "morele": 60,
    "mediaexpert": 50,
    "rtv-euro-agd": 40,
    "mediamarkt": 30,
}

# Canonical brand names mapped from lowercase aliases
KNOWN_MANUFACTURERS: list[tuple[str, tuple[str, ...]]] = [
    ("AMD", ("amd", "ryzen", "radeon")),
    ("Intel", ("intel", "core i3", "core i5", "core i7", "core i9", "core ultra")),
    ("NVIDIA", ("nvidia", "geforce")),
    ("ASUS", ("asus", "rog ", "tuf gaming")),
    ("MSI", ("msi",)),
    ("Gigabyte", ("gigabyte", "aorus")),
    ("ASRock", ("asrock",)),
    ("Sapphire", ("sapphire",)),
    ("PowerColor", ("powercolor",)),
    ("XFX", ("xfx",)),
    ("Palit", ("palit",)),
    ("Gainward", ("gainward",)),
    ("Zotac", ("zotac",)),
    ("PNY", ("pny",)),
    ("Inno3D", ("inno3d",)),
    ("Corsair", ("corsair",)),
    ("Kingston", ("kingston", "fury")),
    ("G.Skill", ("g.skill", "gskill")),
    ("Goodram", ("goodram", "irdm")),
    ("Patriot", ("patriot", "viper")),
    ("Crucial", ("crucial",)),
    ("Samsung", ("samsung",)),
    ("WD", ("western digital", "wd ", "wd_black", "wd black", "wd blue")),
    ("Lexar", ("lexar",)),
    ("ADATA", ("adata", "xpg")),
    ("Kioxia", ("kioxia",)),
    ("Seagate", ("seagate",)),
    ("TeamGroup", ("teamgroup", "team group", "t-force")),
    ("be quiet!", ("be quiet!", "be quiet", "bequiet")),
    ("Seasonic", ("seasonic",)),
    ("Endorfy", ("endorfy", "silentiumpc")),
    ("Fractal Design", ("fractal design", "fractal")),
    ("Lian Li", ("lian li",)),
    ("NZXT", ("nzxt",)),
    ("Noctua", ("noctua",)),
    ("Arctic", ("arctic",)),
    ("DeepCool", ("deepcool",)),
    ("Thermaltake", ("thermaltake",)),
    ("Cooler Master", ("cooler master",)),
    ("SilverStone", ("silverstone",)),
    ("Phanteks", ("phanteks",)),
    ("Montech", ("montech",)),
    ("Genesis", ("genesis",)),
    ("Zalman", ("zalman",)),
    ("Thermalright", ("thermalright",)),
    ("EVGA", ("evga",)),
    ("Super Flower", ("super flower",)),
    ("Chieftec", ("chieftec",)),
    ("Biostar", ("biostar",)),
    ("KFA2", ("kfa2",)),
    ("Sparkle", ("sparkle",)),
    ("Acer", ("acer",)),
]

# Polish category prefixes commonly prepended to product titles by retailers
POLISH_PREFIX_RE = re.compile(
    r"^(?:"
    r"procesor|"
    r"karta\s+graficzna|"
    r"płyta\s+główna|plyta\s+glowna|"
    r"pamięć\s+ram|pamiec\s+ram|pamięć\s+do\s+pc|pamięć|pamiec|"
    r"dysk\s+ssd|dysk\s+hdd|dysk\s+wewnętrzny|dysk|"
    r"zasilacz\s+komputerowy|zasilacz\s+pc|zasilacz|"
    r"obudowa\s+komputerowa|obudowa\s+pc|obudowa|"
    r"chłodzenie\s+procesora|chłodzenie\s+wodne|chłodzenie\s+komputerowe|chłodzenie|chlodzenie"
    r")\s+",
    re.IGNORECASE,
)

# Retailer noise suffixes that differ between stores for the exact same physical part
NOISE_SUFFIX_RE = re.compile(
    r"(?:\s*[-–|,]\s*(?:box|oem|tray|bulk|promocja|wyprzedaż|nowość|bestseller|"
    r"gwarancja.*|dostawa.*))+$",
    re.IGNORECASE,
)
PARENTHETICAL_CODE_RE = re.compile(r"\(([A-Z0-9][A-Z0-9\-/_]{4,30})\)\s*$")
BRACKET_PROMO_RE = re.compile(r"\[[^\]]*(?:promo|hit|nowo|gratis)[^\]]*\]", re.IGNORECASE)

VALID_CATEGORIES = {choice[0] for choice in Part.Category.choices}


@dataclass
class NormalizedPartData:
    """Normalized representation of a PC hardware part ready for DB upsert."""

    name: str
    slug: str
    category: str
    manufacturer: str
    model_number: str = ""
    ean: str = ""
    specs: dict[str, Any] = field(default_factory=dict)
    tdp_watts: int | None = None
    image_url: str = ""
    image_source: str = ""
    description: str = ""
    release_year: int | None = None


@dataclass
class IngestionStats:
    """Counters summarizing a single batch ingestion run."""

    retailers_ensured: int = 0
    listings_received: int = 0
    parts_created: int = 0
    parts_updated: int = 0
    offers_created: int = 0
    offers_updated: int = 0
    price_snapshots_created: int = 0
    skipped: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "retailers_ensured": self.retailers_ensured,
            "listings_received": self.listings_received,
            "parts_created": self.parts_created,
            "parts_updated": self.parts_updated,
            "offers_created": self.offers_created,
            "offers_updated": self.offers_updated,
            "price_snapshots_created": self.price_snapshots_created,
            "skipped": self.skipped,
        }


def detect_manufacturer(raw_manufacturer: str, raw_name: str) -> str:
    """Detect and canonicalize the hardware manufacturer name."""
    candidates = [raw_manufacturer.strip(), raw_name.strip()]
    for text in candidates:
        if not text:
            continue
        lower = text.lower()
        for canonical, aliases in KNOWN_MANUFACTURERS:
            for alias in aliases:
                if alias.endswith(" "):
                    if lower.startswith(alias) or f" {alias}" in lower:
                        return canonical
                elif re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", lower):
                    return canonical

    if raw_manufacturer.strip() and re.search(r"[A-Za-zÀ-ž]{2,}", raw_manufacturer):
        return raw_manufacturer.strip()[:100]

    # Fallback: first alphabetic token of cleaned name
    cleaned = POLISH_PREFIX_RE.sub("", raw_name).strip()
    first_token = cleaned.split(" ", 1)[0] if cleaned else ""
    if first_token and re.search(r"[A-Za-zÀ-ž]{2,}", first_token):
        return first_token[:100]
    return "Unknown"


def infer_category(category_hint: str, raw_name: str) -> str:
    """Resolve Part.Category from the fetcher hint with keyword fallback."""
    hint = (category_hint or "").strip().lower()
    if hint in VALID_CATEGORIES and hint != Part.Category.OTHER:
        return hint

    lower = raw_name.lower()
    keyword_rules = [
        (Part.Category.CPU, ("procesor", "ryzen", "core i3", "core i5", "core i7", "core i9", "core ultra", "xeon")),
        (Part.Category.GPU, ("karta graficzna", "geforce", "rtx ", "gtx ", "radeon", "rx ", "intel arc")),
        (Part.Category.MOTHERBOARD, ("płyta główna", "plyta glowna", "b650", "x670", "x870", "b550", "z790", "z890", "b760", "h610")),
        (Part.Category.RAM, ("pamięć ram", "pamiec ram", "ddr4", "ddr5", "so-dimm", "udimm")),
        (Part.Category.STORAGE, ("dysk ssd", "nvme", "m.2", "ssd", "hdd")),
        (Part.Category.PSU, ("zasilacz", "80 plus", "80+", "atx 3.0", "atx 3.1")),
        (Part.Category.CASE, ("obudowa", "midi tower", "mid tower", "mini tower", "full tower")),
        (Part.Category.COOLING, ("chłodzenie", "chlodzenie", "aio", "wentylator", "cooler", "radiator")),
    ]
    for category, keywords in keyword_rules:
        if any(kw in lower for kw in keywords):
            return category
    return Part.Category.OTHER


def clean_part_name(raw_name: str, manufacturer: str) -> tuple[str, str]:
    """Strip retailer-specific prefixes/suffixes and extract trailing model code if present."""
    name = re.sub(r"\s+", " ", raw_name).strip()
    name = BRACKET_PROMO_RE.sub("", name).strip()
    name = POLISH_PREFIX_RE.sub("", name).strip()

    extracted_model = ""
    code_match = PARENTHETICAL_CODE_RE.search(name)
    if code_match:
        extracted_model = code_match.group(1).strip()
        name = name[: code_match.start()].strip()

    name = NOISE_SUFFIX_RE.sub("", name).strip()

    # Avoid duplicated manufacturer prefix like "AMD AMD Ryzen 7 7800X3D"
    if manufacturer and manufacturer != "Unknown":
        dup_pattern = re.compile(
            rf"^(?:{re.escape(manufacturer)}\s+){{2,}}",
            re.IGNORECASE,
        )
        name = dup_pattern.sub(f"{manufacturer} ", name)
        # Strip leading manufacturer from `name` since Part.__str__ formats "{manufacturer} {name}"
        lead_pattern = re.compile(rf"^{re.escape(manufacturer)}\s+", re.IGNORECASE)
        stripped = lead_pattern.sub("", name).strip()
        if len(stripped) >= 3:
            name = stripped

    name = re.sub(r"\s+", " ", name).strip(" -–|,")
    return name[:200], extracted_model[:100]


def should_replace_part_image(
    current_url: str,
    current_source: str,
    new_url: str,
    new_source: str,
) -> bool:
    """Decide whether to replace a Part's presentation image.

    Prefers high-resolution presentation images over thumbnails/placeholders,
    and prioritizes x-kom (RETAILER_IMAGE_PRIORITY) over other retailers.
    """
    if not new_url:
        return False
    if not current_url:
        return True

    cur_low = is_low_res_image_url(current_url)
    new_low = is_low_res_image_url(new_url)
    if cur_low and not new_low:
        return True
    if not cur_low and new_low:
        return False

    cur_prio = RETAILER_IMAGE_PRIORITY.get(current_source, 0)
    new_prio = RETAILER_IMAGE_PRIORITY.get(new_source, 0)
    if new_prio > cur_prio:
        return True
    if new_prio == cur_prio and cur_low and new_url != current_url:
        return True
    return False


def _parse_int_from_spec(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    m = re.search(r"(\d+)", str(val).replace(" ", "").replace("\u00a0", ""))
    return int(m.group(1)) if m else None


def _parse_float_from_spec(val: Any) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    m = re.search(r"(\d+(?:[.,]\d+)?)", str(val))
    return float(m.group(1).replace(",", ".")) if m else None


def _parse_speed_mb_s(val: Any) -> int | None:
    text = str(val).replace(" ", "").replace("\u00a0", "")
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(MB/s|GB/s)?", text, re.IGNORECASE)
    if not m:
        return None
    num = float(m.group(1).replace(",", "."))
    unit = (m.group(2) or "MB/s").lower()
    if unit == "gb/s":
        num *= 1000.0
    return int(round(num))


def normalize_raw_specs(
    category: str,
    raw_specs: dict[str, Any],
) -> tuple[dict[str, Any], int | None]:
    """Map Polish & English retailer spec keys to canonical keys while preserving extra raw attributes."""
    specs: dict[str, Any] = {}
    tdp_watts: int | None = None
    if not raw_specs:
        return specs, tdp_watts

    for raw_k, raw_v in raw_specs.items():
        if raw_v is None or str(raw_v).strip() == "":
            continue
        k = str(raw_k).strip()
        kl = k.lower()
        v_str = str(raw_v).strip()

        # TDP (CPU / GPU / Cooling)
        if any(m in kl for m in ("tdp", "pobór mocy", "pobor mocy", "moc cieplna")):
            w = _parse_int_from_spec(v_str)
            if w and 5 <= w <= 1000:
                tdp_watts = w
                specs["tdp_watts"] = w
                continue

        # Socket
        if any(m in kl for m in ("gniazdo procesora", "socket", "typ gniazda")):
            m = re.search(r"(AM5|AM4|LGA\s?1851|LGA\s?1700|LGA\s?1200|sTR5|TR4)", v_str, re.IGNORECASE)
            specs["socket"] = m.group(1).upper().replace(" ", "") if m else v_str
            continue

        # CPU cores & threads
        if any(m in kl for m in ("liczba rdzeni", "rdzenie", "cores")):
            c = _parse_int_from_spec(v_str)
            if c:
                specs["cores"] = c
                continue
        if any(m in kl for m in ("liczba wątków", "liczba watkow", "wątki", "threads")):
            t = _parse_int_from_spec(v_str)
            if t:
                specs["threads"] = t
                continue

        # Clocks
        if any(m in kl for m in ("taktowanie boost", "trybie boost", "taktowanie maksymalne", "taktowanie turbo", "boost clock")) or (
            "boost" in kl and any(m in kl for m in ("taktowanie", "częstotliwość", "czestotliwosc", "clock"))
        ):
            f = _parse_float_from_spec(v_str)
            if f:
                if "mhz" in v_str.lower() or f > 50:
                    specs["boost_clock_mhz"] = int(round(f))
                else:
                    specs["boost_clock_ghz"] = f
                continue
        if any(m in kl for m in ("taktowanie rdzenia", "częstotliwość taktowania", "czestotliwosc taktowania", "base clock")):
            f = _parse_float_from_spec(v_str)
            if f:
                if "mhz" in v_str.lower() or f > 50:
                    if category == Part.Category.RAM:
                        specs["speed_mhz"] = int(round(f))
                    else:
                        specs["base_clock_mhz"] = int(round(f))
                else:
                    specs["clock_ghz"] = f
                continue

        # Cache (CPU)
        if any(m in kl for m in ("pamięć podręczna", "pamiec podreczna", "cache")):
            c = _parse_int_from_spec(v_str)
            if c:
                specs["cache_mb"] = c
                continue

        # GPU VRAM & bus
        if category == Part.Category.GPU and any(m in kl for m in ("pamięć", "pamiec", "vram")) and "rodzaj" not in kl and "typ" not in kl and "szyna" not in kl:
            gb = _parse_int_from_spec(v_str)
            if gb and 1 <= gb <= 128:
                specs["vram_gb"] = gb
                continue
        if any(m in kl for m in ("szyna pamięci", "szyna pamieci", "memory bus")):
            bits = _parse_int_from_spec(v_str)
            if bits:
                specs["memory_bus_bit"] = bits
                continue

        # Memory type
        if any(m in kl for m in ("rodzaj pamięci", "rodzaj pamieci", "typ pamięci", "typ pamieci", "memory type")):
            m = re.search(r"(GDDR7|GDDR6X|GDDR6|GDDR5|DDR5|DDR4|DDR3)", v_str, re.IGNORECASE)
            specs["memory_type"] = m.group(1).upper() if m else v_str
            continue

        # RAM latency & capacity
        if any(m in kl for m in ("opóźnienie", "opoznienie", "cas latency", "cycle latency")):
            m = re.search(r"CL\s*(\d+)", v_str, re.IGNORECASE)
            if m:
                specs["cas_latency"] = f"CL{m.group(1)}"
            else:
                num = _parse_int_from_spec(v_str)
                if num:
                    specs["cas_latency"] = f"CL{num}"
            continue

        # Storage speeds & capacity
        if any(m in kl for m in ("prędkość odczytu", "predkosc odczytu", "szybkość odczytu", "read speed")):
            spd = _parse_speed_mb_s(v_str)
            if spd:
                specs["read_speed_mb_s"] = spd
                continue
        if any(m in kl for m in ("prędkość zapisu", "predkosc zapisu", "szybkość zapisu", "write speed")):
            spd = _parse_speed_mb_s(v_str)
            if spd:
                specs["write_speed_mb_s"] = spd
                continue
        if any(m in kl for m in ("pojemność", "pojemnosc", "capacity")):
            tb = re.search(r"(\d+(?:[.,]\d+)?)\s*TB", v_str, re.IGNORECASE)
            gb = re.search(r"(\d+)\s*GB", v_str, re.IGNORECASE)
            if tb:
                specs["capacity_gb"] = int(float(tb.group(1).replace(",", ".")) * 1000)
                continue
            if gb:
                specs["capacity_gb"] = int(gb.group(1))
                continue

        # Interface
        if any(m in kl for m in ("interfejs", "interface", "typ złącza", "złącze")):
            specs["interface"] = v_str
            continue

        # Motherboard chipset & form factor
        if "chipset" in kl:
            specs["chipset"] = v_str
            continue
        if any(m in kl for m in ("format", "standard płyty", "standard plyty", "typ obudowy", "form factor")):
            m = re.search(r"(E-ATX|Micro-ATX|mATX|Mini-ITX|ATX|SFX-L|SFX)", v_str, re.IGNORECASE)
            specs["form_factor"] = (
                "mATX" if m and m.group(1).lower() in ("micro-atx", "matx") else (m.group(1).upper() if m else v_str)
            )
            continue

        # PSU wattage, efficiency, modular
        if category == Part.Category.PSU and any(m in kl for m in ("moc maksymalna", "moc zasilacza", "moc", "wattage")):
            w = _parse_int_from_spec(v_str)
            if w and 200 <= w <= 2500:
                specs["wattage"] = w
                continue
        if any(m in kl for m in ("certyfikat", "sprawność", "sprawnosc", "efficiency")):
            specs["efficiency"] = v_str
            continue
        if any(m in kl for m in ("modularne", "okablowanie", "modular")):
            specs["modular"] = v_str
            continue

        # Cooling radiator / type
        if any(m in kl for m in ("rozmiar chłodnicy", "rozmiar chlodnicy", "radiator")):
            mm = _parse_int_from_spec(v_str)
            if mm:
                specs["radiator_mm"] = mm
                specs["cooling_type"] = "aio"
                continue
        if any(m in kl for m in ("rodzaj chłodzenia", "rodzaj chlodzenia", "typ chłodzenia", "cooling type")):
            specs["cooling_type"] = "aio" if any(w in v_str.lower() for w in ("wodne", "ciecz", "aio", "liquid")) else "air"
            continue

        # GPU length / Case max GPU length / Warranty
        if any(m in kl for m in ("długość karty", "maksymalna długość karty", "max gpu")):
            mm = _parse_int_from_spec(v_str)
            if mm:
                specs["max_gpu_length_mm" if category == Part.Category.CASE else "length_mm"] = mm
                continue
        if any(m in kl for m in ("gwarancja", "warranty")):
            specs["warranty"] = v_str
            continue

        # Preserve any additional attributes under their original key so nothing is lost
        specs.setdefault(k, raw_v)

    return specs, tdp_watts


def extract_specs(category: str, raw_name: str, raw_specs: dict[str, Any]) -> tuple[dict[str, Any], int | None]:
    """Extract normalized technical specifications and optional TDP in watts."""
    specs, tdp_watts = normalize_raw_specs(category, raw_specs)
    text = raw_name

    # Socket detection (CPU / Motherboard)
    socket_match = re.search(r"\b(AM5|AM4|LGA\s?1851|LGA\s?1700|LGA\s?1200|sTR5|TR4)\b", text, re.IGNORECASE)
    if socket_match:
        specs.setdefault("socket", socket_match.group(1).upper().replace(" ", ""))

    # Memory type (RAM / Motherboard)
    ddr_match = re.search(r"\b(DDR5|DDR4|DDR3)\b", text, re.IGNORECASE)
    if ddr_match:
        specs.setdefault("memory_type", ddr_match.group(1).upper())

    # Form factor (Motherboard / Case / PSU)
    ff_match = re.search(r"\b(E-ATX|Micro-ATX|mATX|Mini-ITX|ATX|SFX-L|SFX)\b", text, re.IGNORECASE)
    if ff_match:
        ff = ff_match.group(1)
        specs.setdefault("form_factor", "mATX" if ff.lower() in ("micro-atx", "matx") else ff.upper())

    if category == Part.Category.RAM:
        cap_match = re.search(r"\b(\d{1,3})\s?GB\b", text, re.IGNORECASE)
        if cap_match:
            specs.setdefault("capacity_gb", int(cap_match.group(1)))
        kit_match = re.search(r"\b(\d)\s?[x×]\s?(\d{1,3})\s?GB\b", text, re.IGNORECASE)
        if kit_match:
            specs.setdefault("modules", int(kit_match.group(1)))
            specs.setdefault("capacity_gb", int(kit_match.group(1)) * int(kit_match.group(2)))
        speed_match = re.search(r"\b(\d{4})\s?(?:MHz|MT/s)\b", text, re.IGNORECASE)
        if speed_match:
            specs.setdefault("speed_mhz", int(speed_match.group(1)))
        cl_match = re.search(r"\bCL\s?(\d{2})\b", text, re.IGNORECASE)
        if cl_match:
            specs.setdefault("cas_latency", f"CL{cl_match.group(1)}")

    elif category == Part.Category.GPU:
        vram_match = re.search(r"\b(\d{1,2})\s?GB\b", text, re.IGNORECASE)
        if vram_match:
            specs.setdefault("vram_gb", int(vram_match.group(1)))
        gddr_match = re.search(r"\b(GDDR7|GDDR6X|GDDR6)\b", text, re.IGNORECASE)
        if gddr_match:
            specs.setdefault("memory_type", gddr_match.group(1).upper())

    elif category == Part.Category.STORAGE:
        tb_match = re.search(r"\b(\d+(?:[.,]\d+)?)\s?TB\b", text, re.IGNORECASE)
        gb_match = re.search(r"\b(\d{3,4})\s?GB\b", text, re.IGNORECASE)
        if tb_match:
            tb_val = float(tb_match.group(1).replace(",", "."))
            specs.setdefault("capacity_gb", int(tb_val * 1000))
        elif gb_match:
            specs.setdefault("capacity_gb", int(gb_match.group(1)))
        if re.search(r"\bNVMe\b|\bM\.2\b", text, re.IGNORECASE):
            specs.setdefault("interface", "M.2 NVMe")
        elif re.search(r"\bSATA\b", text, re.IGNORECASE):
            specs.setdefault("interface", "SATA")

    elif category == Part.Category.PSU:
        watt_match = re.search(r"\b(\d{3,4})\s?W\b", text, re.IGNORECASE)
        if watt_match:
            specs.setdefault("wattage", int(watt_match.group(1)))
        eff_match = re.search(r"80\s*(?:Plus|\+)\s*(Titanium|Platinum|Gold|Silver|Bronze)", text, re.IGNORECASE)
        if eff_match:
            specs.setdefault("efficiency", f"80 Plus {eff_match.group(1).capitalize()}")

    elif category == Part.Category.CPU:
        freq_match = re.search(r"\b(\d(?:[.,]\d{1,2})?)\s?GHz\b", text, re.IGNORECASE)
        if freq_match:
            specs.setdefault("clock_ghz", float(freq_match.group(1).replace(",", ".")))
        tdp_match = re.search(r"\b(\d{2,3})\s?W\b", text, re.IGNORECASE)
        if tdp_match:
            tdp_watts = int(tdp_match.group(1))

    elif category == Part.Category.COOLING:
        rad_match = re.search(r"\b(120|240|280|360|420)\s?mm\b", text, re.IGNORECASE)
        if rad_match:
            specs.setdefault("radiator_mm", int(rad_match.group(1)))
            specs.setdefault("cooling_type", "aio")
        elif re.search(r"\bAIO\b|\bwodne\b|\bliquid\b", text, re.IGNORECASE):
            specs.setdefault("cooling_type", "aio")
        else:
            specs.setdefault("cooling_type", "air")

    return specs, tdp_watts


def build_canonical_slug(category: str, manufacturer: str, clean_name: str) -> str:
    """Create a deterministic cross-retailer canonical slug for deduplication.

    Drops trailing verbose spec clauses after commas (e.g. Morele's ', 4.2 GHz, 96 MB, BOX')
    so the same physical SKU from x-kom and Morele resolves to the same Part row.
    """
    primary_segment = clean_name.split(",", 1)[0].strip()
    # Remove trailing generic retail tokens like BOX/OEM/TRAY/BULK
    primary_segment = re.sub(r"\b(?:box|oem|tray|bulk)\b", "", primary_segment, flags=re.IGNORECASE)
    primary_segment = re.sub(r"\s+", " ", primary_segment).strip()
    base = f"{category}-{manufacturer}-{primary_segment}" if manufacturer != "Unknown" else f"{category}-{primary_segment}"
    slug = slugify(base)[:220]
    return slug or slugify(f"{category}-{clean_name}")[:220]


class PartNormalizer:
    """Normalizes raw Polish retailer listings into canonical Part records."""

    def normalize(self, raw: RawPartListing) -> NormalizedPartData | None:
        raw_name = (raw.raw_name or "").strip()
        if not raw_name or raw.price_pln is None or raw.price_pln <= 0:
            return None
        if not is_valid_product_title(raw_name):
            return None

        category = infer_category(raw.category_hint, raw_name)
        manufacturer = detect_manufacturer(raw.manufacturer, raw_name)
        clean_name, extracted_model = clean_part_name(raw_name, manufacturer)
        if not clean_name or not is_valid_product_title(clean_name):
            return None

        model_number = (raw.model_number or extracted_model).strip()[:100]
        specs, tdp_watts = extract_specs(category, raw_name, raw.raw_specs)
        if raw.gallery_images and len(raw.gallery_images) > 1:
            specs.setdefault("gallery_images", raw.gallery_images[:8])
        slug = build_canonical_slug(category, manufacturer, clean_name)
        if not slug:
            return None

        return NormalizedPartData(
            name=clean_name,
            slug=slug,
            category=category,
            manufacturer=manufacturer,
            model_number=model_number,
            ean=(raw.ean or "").strip()[:32],
            specs=specs,
            tdp_watts=tdp_watts,
            image_url=(raw.image_url or "").strip()[:500],
            image_source=(raw.retailer_slug or "").strip()[:64] if raw.image_url else "",
            description=(raw.description or "").strip()[:2000],
            release_year=raw.release_year,
        )


def ensure_polish_retailers() -> dict[str, Retailer]:
    """Ensure all 5 supported Polish retailers exist in the database."""
    retailers: dict[str, Retailer] = {}
    for slug, fetcher_cls in RETAILER_FETCHERS.items():
        retailer, _ = Retailer.objects.get_or_create(
            slug=slug,
            defaults={
                "name": fetcher_cls.name,
                "base_url": fetcher_cls.base_url,
                "is_active": True,
            },
        )
        retailers[slug] = retailer
    return retailers


def recompute_part_retailer_rating(part: Part) -> bool:
    """Recompute weighted-average retailer_rating and total retailer_rating_count from PartOffers."""
    rated_offers = list(
        PartOffer.objects.filter(part=part, rating__isnull=False).values_list("rating", "rating_count")
    )
    if not rated_offers:
        return False

    total_count = sum(cnt for _, cnt in rated_offers)
    if total_count > 0:
        weighted_sum = sum(r * (cnt if cnt > 0 else 1) for r, cnt in rated_offers)
        weight_total = sum((cnt if cnt > 0 else 1) for _, cnt in rated_offers)
        avg = round(weighted_sum / weight_total, 2)
    else:
        avg = round(sum(r for r, _ in rated_offers) / len(rated_offers), 2)

    if part.retailer_rating != avg or part.retailer_rating_count != total_count:
        part.retailer_rating = avg
        part.retailer_rating_count = total_count
        part.save(update_fields=["retailer_rating", "retailer_rating_count", "updated_at"])
        return True
    return False


def _find_or_upsert_part(normalized: NormalizedPartData) -> tuple[Part, bool, bool]:
    """Find an existing canonical Part (by EAN, model_number, or slug) or create one.

    Returns (part, created, updated).
    """
    part: Part | None = None
    if normalized.ean:
        part = Part.objects.filter(
            category=normalized.category,
            ean=normalized.ean,
        ).first()

    if part is None and normalized.model_number:
        part = Part.objects.filter(
            category=normalized.category,
            model_number__iexact=normalized.model_number,
        ).first()

    if part is None:
        part = Part.objects.filter(slug=normalized.slug).first()

    if part is None:
        part = Part.objects.create(
            name=normalized.name,
            slug=normalized.slug,
            category=normalized.category,
            manufacturer=normalized.manufacturer,
            model_number=normalized.model_number,
            ean=normalized.ean,
            specs=normalized.specs,
            tdp_watts=normalized.tdp_watts,
            image_url=normalized.image_url,
            image_source=normalized.image_source,
            description=normalized.description,
            release_year=normalized.release_year,
        )
        return part, True, False

    # Merge newly discovered metadata and upgrade presentation image (preferring x-kom)
    updated_fields: list[str] = []
    if not part.model_number and normalized.model_number:
        part.model_number = normalized.model_number
        updated_fields.append("model_number")
    if not part.ean and normalized.ean:
        part.ean = normalized.ean
        updated_fields.append("ean")
    if should_replace_part_image(
        part.image_url,
        part.image_source,
        normalized.image_url,
        normalized.image_source,
    ):
        part.image_url = normalized.image_url
        part.image_source = normalized.image_source
        updated_fields.extend(["image_url", "image_source"])
    if part.tdp_watts is None and normalized.tdp_watts is not None:
        part.tdp_watts = normalized.tdp_watts
        updated_fields.append("tdp_watts")
    if not part.description and normalized.description:
        part.description = normalized.description
        updated_fields.append("description")
    if part.release_year is None and normalized.release_year is not None:
        part.release_year = normalized.release_year
        updated_fields.append("release_year")
    if normalized.specs:
        merged_specs = {**(part.specs or {}), **normalized.specs}
        if merged_specs != (part.specs or {}):
            part.specs = merged_specs
            updated_fields.append("specs")

    if updated_fields:
        part.save(update_fields=[*dict.fromkeys(updated_fields), "updated_at"])
        return part, False, True

    return part, False, False


def apply_product_details(part: Part, offer: PartOffer, details: ProductDetails) -> bool:
    """Persist rich ProductDetails scraped from a retailer's product page onto Part and PartOffer."""
    offer_fields: list[str] = []
    if details.image_url and (not offer.image_url or is_low_res_image_url(offer.image_url)):
        offer.image_url = details.image_url[:500]
        offer_fields.append("image_url")
    if details.rating is not None and (
        offer.rating != details.rating or details.rating_count > offer.rating_count
    ):
        offer.rating = details.rating
        offer.rating_count = max(offer.rating_count, details.rating_count)
        offer_fields.extend(["rating", "rating_count"])
    if details.in_stock is not None and offer.in_stock != details.in_stock:
        offer.in_stock = details.in_stock
        offer_fields.append("in_stock")
    if details.price_pln is not None and details.price_pln != offer.price_pln:
        offer.price_pln = details.price_pln
        offer_fields.append("price_pln")
    if offer_fields:
        offer.last_fetched_at = timezone.now()
        offer.save(update_fields=[*dict.fromkeys(offer_fields), "last_fetched_at", "updated_at"])

    part_fields: list[str] = []
    if should_replace_part_image(
        part.image_url,
        part.image_source,
        details.image_url[:500],
        details.retailer_slug,
    ):
        part.image_url = details.image_url[:500]
        part.image_source = details.retailer_slug[:64]
        part_fields.extend(["image_url", "image_source"])

    if not part.model_number and details.model_number:
        part.model_number = details.model_number[:100]
        part_fields.append("model_number")
    if not part.ean and details.ean:
        part.ean = details.ean[:32]
        part_fields.append("ean")
    if not part.description and details.description:
        part.description = details.description[:2000]
        part_fields.append("description")
    if part.release_year is None and details.release_year is not None:
        part.release_year = details.release_year
        part_fields.append("release_year")

    if details.raw_specs or details.gallery_images:
        norm_specs, tdp = normalize_raw_specs(part.category, details.raw_specs)
        if details.gallery_images:
            norm_specs.setdefault("gallery_images", details.gallery_images[:8])
        if part.tdp_watts is None and tdp is not None:
            part.tdp_watts = tdp
            part_fields.append("tdp_watts")
        if norm_specs:
            merged_specs = {**(part.specs or {}), **norm_specs}
            if merged_specs != (part.specs or {}):
                part.specs = merged_specs
                part_fields.append("specs")

    changed = False
    if part_fields:
        part.save(update_fields=[*dict.fromkeys(part_fields), "updated_at"])
        changed = True
    if recompute_part_retailer_rating(part):
        changed = True
    return changed or bool(offer_fields)


def ingest_listings(
    listings: list[RawPartListing],
    *,
    normalizer: PartNormalizer | None = None,
) -> IngestionStats:
    """Normalize raw retailer listings and upsert Part, PartOffer, and PriceHistory rows."""
    norm = normalizer or PartNormalizer()
    retailers_by_slug = ensure_polish_retailers()
    stats = IngestionStats(
        retailers_ensured=len(retailers_by_slug),
        listings_received=len(listings),
    )
    now = timezone.now()

    for raw in listings:
        retailer = retailers_by_slug.get(raw.retailer_slug)
        if retailer is None:
            stats.skipped += 1
            continue

        normalized = norm.normalize(raw)
        if normalized is None:
            stats.skipped += 1
            continue

        try:
            with transaction.atomic():
                part, part_created, part_updated = _find_or_upsert_part(normalized)
                if part_created:
                    stats.parts_created += 1
                elif part_updated:
                    stats.parts_updated += 1

                existing_offer = PartOffer.objects.filter(part=part, retailer=retailer).first()
                offer_image_url = (raw.image_url or "").strip()[:500]
                if existing_offer is None:
                    offer = PartOffer.objects.create(
                        part=part,
                        retailer=retailer,
                        price_pln=raw.price_pln,
                        currency=raw.currency or "PLN",
                        in_stock=raw.in_stock,
                        product_url=raw.product_url[:500],
                        image_url=offer_image_url,
                        rating=raw.rating,
                        rating_count=raw.rating_count,
                        last_fetched_at=now,
                    )
                    PriceHistory.objects.create(offer=offer, price_pln=offer.price_pln)
                    stats.offers_created += 1
                    stats.price_snapshots_created += 1
                else:
                    price_changed = existing_offer.price_pln != raw.price_pln
                    existing_offer.price_pln = raw.price_pln
                    existing_offer.in_stock = raw.in_stock
                    existing_offer.product_url = raw.product_url[:500]
                    offer_update_fields = [
                        "price_pln",
                        "in_stock",
                        "product_url",
                        "last_fetched_at",
                        "updated_at",
                    ]
                    if offer_image_url and (
                        not existing_offer.image_url or is_low_res_image_url(existing_offer.image_url)
                    ):
                        existing_offer.image_url = offer_image_url
                        offer_update_fields.append("image_url")
                    if raw.rating is not None:
                        existing_offer.rating = raw.rating
                        existing_offer.rating_count = max(existing_offer.rating_count, raw.rating_count)
                        offer_update_fields.extend(["rating", "rating_count"])
                    existing_offer.last_fetched_at = now
                    existing_offer.save(update_fields=list(dict.fromkeys(offer_update_fields)))
                    stats.offers_updated += 1
                    if price_changed or not existing_offer.price_history.exists():
                        PriceHistory.objects.create(offer=existing_offer, price_pln=existing_offer.price_pln)
                        stats.price_snapshots_created += 1

                if raw.rating is not None:
                    recompute_part_retailer_rating(part)
        except Exception as exc:
            logger.warning("Failed to ingest listing %r from %s: %s", raw.raw_name, raw.retailer_slug, exc)
            stats.skipped += 1

    return stats
