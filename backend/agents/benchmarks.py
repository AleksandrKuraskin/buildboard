"""Open-source & public PC hardware benchmark fetcher and matcher.

Integrates publicly accessible, open benchmark datasets with zero LLM cost:
  1. Geekbench 6 Public Benchmark Feeds (browser.geekbench.com):
     - processor-benchmarks.json (CPU single-core & multi-core)
     - opencl-benchmarks.json (GPU OpenCL compute)
     - vulkan-benchmarks.json (GPU Vulkan compute)
     - cuda-benchmarks.json (NVIDIA GPU CUDA compute)
  2. Blender Open Data (CC0 Open Source, opendata.blender.org):
     - CPU & GPU Cycles rendering median scores (samples/min)
  3. Transparent Spec-Derived Index (fallback for non-compute components:
     Storage/SSD, RAM, PSU, Cooling) using extracted technical specifications.

Matched results populate both `Part.benchmark_score` (numeric comparable score)
and `Part.benchmarks` (structured JSON with per-source metrics and citations).
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests
from django.conf import settings
from django.utils import timezone

from parts.models import Part

from .retailers import DEFAULT_USER_AGENT, parse_dom

logger = logging.getLogger(__name__)

GEEKBENCH_CPU_URL = "https://browser.geekbench.com/processor-benchmarks.json"
GEEKBENCH_OPENCL_URL = "https://browser.geekbench.com/opencl-benchmarks.json"
GEEKBENCH_VULKAN_URL = "https://browser.geekbench.com/vulkan-benchmarks.json"
GEEKBENCH_CUDA_URL = "https://browser.geekbench.com/cuda-benchmarks.json"
BLENDER_OPEN_DATA_URL = (
    "https://opendata.blender.org/benchmarks/query/?group_by=device_name&blender_version=4.3.0"
)

# Variant tokens that MUST match strictly between a part and a benchmark device name
STRICT_VARIANT_TOKENS = {
    "ti", "super", "xt", "xtx", "gre", "x3d", "laptop", "mobile", "max-q",
    "pro", "ultra", "plus", "fe", "se", "le", "xt", "xl",
}

# Board partners & retail marketing words stripped when matching GPU/CPU names
NOISE_WORDS_RE = re.compile(
    r"\b(?:"
    r"asus|msi|gigabyte|asrock|sapphire|powercolor|xfx|palit|gainward|zotac|pny|inno3d|"
    r"kfa2|sparkle|acer|biostar|evga|colorful|galax|manli|"
    r"rog|strix|tuf|dual|proart|prime|ventus|gaming|suprim|aero|eagle|windforce|aorus|"
    r"phantom|challenger|steel|legend|taichi|pulse|nitro|pure|hellhound|red|devil|fighter|"
    r"merc|qick|swft|jetstream|gamerock|infinity|phoenix|panther|ghost|trinity|twin|edge|"
    r"amp|verto|xlr8|ichill|ex|oc|white|black|slim|mini|lp|low|profile|v2|v3|rev|"
    r"box|oem|tray|bulk|processor|procesor|cpu|gpu|graphics|card|karta|graficzna|"
    r"nvidia|amd|intel|geforce|radeon|core|ryzen|threadripper|athlon|pentium|celeron|"
    r"gddr7|gddr6x|gddr6|gddr5|pcie|pci-e|hdmi|dp|rgb|argb|dlss|fsr|lhr|edition|founders"
    r")\b",
    re.IGNORECASE,
)

# Explicit canonical SKU extractors for exact high-precision matching
GPU_SKU_RE = re.compile(
    r"\b("
    r"(?:rtx|gtx)\s*\d{4}(?:\s*ti)?(?:\s*super)?|"
    r"rx\s*\d{4}(?:\s*(?:xtx|xt|gre))?|"
    r"arc\s*[ab]\d{3}"
    r")\b",
    re.IGNORECASE,
)

CPU_SKU_RE = re.compile(
    r"\b("
    r"(?:ryzen\s*(?:3|5|7|9)\s*)?\d{4}x?3d|"
    r"(?:ryzen\s*(?:3|5|7|9)\s*)\d{4}[a-z]{0,3}|"
    r"i[3579][-\s]?\d{4,5}[a-z]{0,3}|"
    r"ultra\s*[579]\s*\d{3}[a-z]{0,3}|"
    r"threadripper\s*(?:pro\s*)?\d{4}[a-z]{0,3}"
    r")\b",
    re.IGNORECASE,
)

VRAM_OR_CLOCK_RE = re.compile(
    r"\b(?:\d{1,3}\s*gb|\d+(?:[.,]\d+)?\s*(?:ghz|mhz)|\d+\s*mb|\d+\s*bit|\d+x)\b",
    re.IGNORECASE,
)


@dataclass
class BenchmarkStats:
    """Counters summarizing an open-source benchmark enrichment pass."""

    parts_evaluated: int = 0
    parts_enriched: int = 0
    geekbench_matches: int = 0
    blender_matches: int = 0
    spec_index_scored: int = 0
    feeds_loaded: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "parts_evaluated": self.parts_evaluated,
            "parts_enriched": self.parts_enriched,
            "geekbench_matches": self.geekbench_matches,
            "blender_matches": self.blender_matches,
            "spec_index_scored": self.spec_index_scored,
            "feeds_loaded": self.feeds_loaded,
            "errors": self.errors[:20],
        }


def normalize_hardware_key(name: str, category: str) -> str:
    """Extract a strict canonical hardware matching key for CPU or GPU benchmark lookup."""
    text = (name or "").lower()
    # Reject mobile/laptop variants unless explicitly present
    is_mobile = bool(re.search(r"\b(?:laptop|mobile|max-q)\b", text))

    if category == Part.Category.GPU:
        m = GPU_SKU_RE.search(text)
        if m:
            sku = re.sub(r"\s+", " ", m.group(1)).strip()
            # Normalize e.g. "rtx4070" -> "rtx 4070"
            sku = re.sub(r"^(rtx|gtx|rx|arc)\s*", r"\1 ", sku)
            sku = re.sub(r"\s+", " ", sku).strip()
            return f"{sku} laptop" if is_mobile else sku

    if category == Part.Category.CPU:
        # Handle "Intel Core i5-14600KF" or "Core i5 14600KF"
        m = CPU_SKU_RE.search(text)
        if m:
            sku = re.sub(r"[-\s]+", " ", m.group(1)).strip()
            # Drop leading "ryzen 7 " so "ryzen 7 7800x3d" == "7800x3d"
            sku = re.sub(r"^ryzen\s*[3579]\s*", "", sku)
            # Normalize "i5 14600kf" -> "i5-14600kf"
            sku = re.sub(r"^(i[3579])\s+(\d)", r"\1-\2", sku)
            sku = re.sub(r"\s+", " ", sku).strip()
            return f"{sku} laptop" if is_mobile else sku

    # Generic fallback normalization
    cleaned = VRAM_OR_CLOCK_RE.sub(" ", text)
    cleaned = NOISE_WORDS_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _extract_variant_tokens(name: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9-]+", (name or "").lower()))
    return tokens & STRICT_VARIANT_TOKENS


def parse_geekbench_payload(payload: dict[str, Any], *, category: str) -> dict[str, dict[str, Any]]:
    """Parse Geekbench Browser JSON feed into a dict keyed by canonical hardware key."""
    devices = payload.get("devices") if isinstance(payload, dict) else None
    if not isinstance(devices, list):
        return {}

    index: dict[str, dict[str, Any]] = {}
    for entry in devices:
        if not isinstance(entry, dict):
            continue
        raw_name = str(entry.get("name") or "").strip()
        if not raw_name:
            continue
        # Skip mobile/laptop GPU/CPU entries when matching desktop parts
        if re.search(r"\b(?:laptop|mobile|max-q)\b", raw_name, re.IGNORECASE):
            continue

        key = normalize_hardware_key(raw_name, category)
        if not key:
            continue

        score = entry.get("score")
        multicore = entry.get("multicore_score")
        samples = entry.get("samples", 0)
        try:
            score_f = float(score) if score is not None else 0.0
        except (TypeError, ValueError):
            score_f = 0.0
        try:
            multi_f = float(multicore) if multicore is not None else 0.0
        except (TypeError, ValueError):
            multi_f = 0.0
        try:
            samples_i = int(samples) if samples is not None else 0
        except (TypeError, ValueError):
            samples_i = 0

        if score_f <= 0 and multi_f <= 0:
            continue

        # Keep the entry with the highest sample count (or highest score if tied)
        existing = index.get(key)
        if existing is None or (samples_i, multi_f or score_f) > (
            existing.get("samples", 0),
            existing.get("multicore_score", 0.0) or existing.get("score", 0.0),
        ):
            index[key] = {
                "device_name": raw_name,
                "score": round(score_f, 1),
                "multicore_score": round(multi_f, 1) if multi_f > 0 else None,
                "samples": samples_i,
            }
    return index


def parse_blender_open_data(text: str) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Parse Blender Open Data (JSON or HTML table) into (cpu_index, gpu_index)."""
    cpu_index: dict[str, dict[str, Any]] = {}
    gpu_index: dict[str, dict[str, Any]] = {}

    def _record(device_name: str, median_score: float, samples: int, device_type: str = "") -> None:
        if not device_name or median_score <= 0:
            return
        if re.search(r"\b(?:laptop|mobile|max-q)\b", device_name, re.IGNORECASE):
            return
        dt_lower = device_type.lower()
        if dt_lower == "cpu" or (not dt_lower and CPU_SKU_RE.search(device_name)):
            key = normalize_hardware_key(device_name, Part.Category.CPU)
            target = cpu_index
        else:
            key = normalize_hardware_key(device_name, Part.Category.GPU)
            target = gpu_index
        if not key:
            return
        existing = target.get(key)
        if existing is None or median_score > existing["median_score"]:
            target[key] = {
                "device_name": device_name.strip(),
                "median_score": round(median_score, 2),
                "samples": samples,
            }

    stripped = (text or "").strip()
    if stripped.startswith(("{", "[")):
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict):
            rows = payload.get("data") or payload.get("results") or payload.get("devices") or []
        elif isinstance(payload, list):
            rows = payload
        else:
            rows = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            dev = str(row.get("device_name") or row.get("name") or "").strip()
            raw_score = row.get("median_score") or row.get("score") or row.get("median")
            try:
                score_f = float(raw_score)
            except (TypeError, ValueError):
                continue
            try:
                samples_i = int(row.get("number_of_benchmarks") or row.get("samples") or 0)
            except (TypeError, ValueError):
                samples_i = 0
            _record(dev, score_f, samples_i, str(row.get("device_type") or ""))
        return cpu_index, gpu_index

    # HTML table fallback from opendata.blender.org/benchmarks/query/
    dom = parse_dom(stripped)
    for tr in dom.find_all("tr"):
        cells = [c.get_text() for c in tr.children if c.tag == "td"]
        if len(cells) < 2:
            continue
        device_name = cells[0].strip()
        # Look for numeric score in subsequent columns
        score_val: float | None = None
        samples_val = 0
        for cell in cells[1:]:
            cleaned = re.sub(r"[\s,]", "", cell)
            if re.match(r"^\d+(?:\.\d+)?$", cleaned):
                num = float(cleaned)
                if score_val is None:
                    score_val = num
                else:
                    samples_val = int(num)
                    break
        if device_name and score_val is not None and score_val > 0:
            _record(device_name, score_val, samples_val)

    return cpu_index, gpu_index


def compute_spec_index_benchmark(part: Part) -> tuple[float, dict[str, Any]] | None:
    """Compute a transparent spec-derived performance index for non-CPU/GPU parts."""
    specs = part.specs or {}
    cat = part.category

    if cat == Part.Category.STORAGE:
        read_mb = float(specs.get("read_speed_mb_s") or 0)
        write_mb = float(specs.get("write_speed_mb_s") or 0)
        interface = str(specs.get("interface") or "").lower()
        cap_gb = float(specs.get("capacity_gb") or 0)
        if read_mb <= 0 and write_mb <= 0 and not interface:
            return None
        if read_mb <= 0:
            if "pcie 5" in interface or "gen5" in interface or "gen 5" in interface:
                read_mb, write_mb = 10000.0, 9000.0
            elif "pcie 4" in interface or "gen4" in interface or "gen 4" in interface:
                read_mb, write_mb = 5000.0, 4200.0
            elif "nvme" in interface or "m.2" in interface:
                read_mb, write_mb = 3200.0, 2500.0
            elif "sata" in interface:
                read_mb, write_mb = 550.0, 500.0
            else:
                return None
        effective_write = write_mb if write_mb > 0 else read_mb * 0.8
        # Weighted throughput score (comparable across drives, ~500 for SATA, ~3000-7000 for Gen4, ~12000 for Gen5)
        score = round(read_mb * 0.6 + effective_write * 0.4 + min(cap_gb, 4000) * 0.05, 1)
        return score, {
            "method": "storage_throughput_index",
            "read_speed_mb_s": read_mb,
            "write_speed_mb_s": effective_write,
            "interface": specs.get("interface") or "",
            "capacity_gb": int(cap_gb) if cap_gb else None,
        }

    if cat == Part.Category.RAM:
        speed = float(specs.get("speed_mhz") or 0)
        mem_type = str(specs.get("memory_type") or "").upper()
        cap_gb = float(specs.get("capacity_gb") or 0)
        cl_str = str(specs.get("cas_latency") or "")
        cl_match = re.search(r"(\d+)", cl_str)
        cl = float(cl_match.group(1)) if cl_match else 0.0
        if speed <= 0 and not mem_type:
            return None
        if speed <= 0:
            speed = 5600.0 if mem_type == "DDR5" else 3200.0
        # Latency factor: lower CL at a given MHz yields higher effective performance
        first_word_ns = (cl * 2000.0 / speed) if (cl > 0 and speed > 0) else 11.0
        latency_bonus = max(0.7, min(1.3, 11.0 / max(first_word_ns, 6.0)))
        ddr_mult = 1.15 if mem_type == "DDR5" else 1.0
        score = round(speed * ddr_mult * latency_bonus * 0.5 + min(cap_gb, 128) * 10.0, 1)
        return score, {
            "method": "ram_bandwidth_latency_index",
            "memory_type": mem_type,
            "speed_mhz": int(speed),
            "cas_latency": cl_str or None,
            "first_word_latency_ns": round(first_word_ns, 2),
            "capacity_gb": int(cap_gb) if cap_gb else None,
        }

    if cat == Part.Category.PSU:
        wattage = float(specs.get("wattage") or 0)
        eff = str(specs.get("efficiency") or "").lower()
        if wattage <= 0:
            return None
        eff_mult = 1.0
        if "titanium" in eff:
            eff_mult = 1.25
        elif "platinum" in eff:
            eff_mult = 1.18
        elif "gold" in eff:
            eff_mult = 1.10
        elif "silver" in eff:
            eff_mult = 1.04
        elif "bronze" in eff:
            eff_mult = 1.00
        score = round(wattage * eff_mult, 1)
        return score, {
            "method": "psu_capacity_efficiency_index",
            "wattage": int(wattage),
            "efficiency": specs.get("efficiency") or "",
        }

    if cat == Part.Category.COOLING:
        cooling_type = str(specs.get("cooling_type") or "").lower()
        rad_mm = int(specs.get("radiator_mm") or 0)
        if not cooling_type and not rad_mm:
            return None
        if rad_mm >= 420:
            score = 320.0
        elif rad_mm >= 360:
            score = 290.0
        elif rad_mm >= 280:
            score = 260.0
        elif rad_mm >= 240:
            score = 230.0
        elif rad_mm >= 120:
            score = 160.0
        elif cooling_type == "aio":
            score = 240.0
        else:
            score = 180.0
        return score, {
            "method": "cooling_thermal_capacity_index",
            "cooling_type": cooling_type or "air",
            "radiator_mm": rad_mm or None,
        }

    return None


class BenchmarkEnricher:
    """Fetches open-source benchmark datasets and enriches Part records in the DB."""

    def __init__(
        self,
        *,
        session: requests.Session | None = None,
        timeout: int | None = None,
        cache_path: str | Path | None = None,
        cache_ttl_seconds: int = 86400,
    ):
        self.session = session or self._build_session()
        self.timeout = (
            timeout
            if timeout is not None
            else int(getattr(settings, "PARTS_FETCH_REQUEST_TIMEOUT", 20))
        )
        default_cache = getattr(
            settings,
            "PARTS_BENCHMARK_CACHE_FILE",
            "/tmp/buildboard_benchmarks_cache.json",
        )
        self.cache_path = Path(cache_path) if cache_path is not None else (Path(default_cache) if default_cache else None)
        self.cache_ttl_seconds = cache_ttl_seconds

    @staticmethod
    def _build_session() -> requests.Session:
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept": "application/json,text/html,*/*;q=0.8",
            }
        )
        return session

    def _load_cache(self) -> dict[str, Any] | None:
        if not self.cache_path or not self.cache_path.exists():
            return None
        try:
            age = time.time() - self.cache_path.stat().st_mtime
            if age > self.cache_ttl_seconds:
                return None
            return json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    def _save_cache(self, data: dict[str, Any]) -> None:
        if not self.cache_path:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.cache_path.with_suffix(".tmp")
            tmp_path.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp_path, self.cache_path)
        except OSError as exc:
            logger.debug("Could not write benchmark cache: %s", exc)

    def fetch_feeds(self, *, use_cache: bool = True) -> tuple[dict[str, dict[str, dict[str, Any]]], list[str], list[str]]:
        """Download (or load cached) open-source benchmark feeds.

        Returns (feeds_dict, feeds_loaded_names, errors).
        """
        if use_cache:
            cached = self._load_cache()
            if isinstance(cached, dict) and cached.get("feeds"):
                return cached["feeds"], cached.get("feeds_loaded", []), []

        feeds: dict[str, dict[str, dict[str, Any]]] = {
            "geekbench_cpu": {},
            "geekbench_opencl": {},
            "geekbench_vulkan": {},
            "geekbench_cuda": {},
            "blender_cpu": {},
            "blender_gpu": {},
        }
        loaded: list[str] = []
        errors: list[str] = []

        geekbench_sources = [
            ("geekbench_cpu", GEEKBENCH_CPU_URL, Part.Category.CPU),
            ("geekbench_opencl", GEEKBENCH_OPENCL_URL, Part.Category.GPU),
            ("geekbench_vulkan", GEEKBENCH_VULKAN_URL, Part.Category.GPU),
            ("geekbench_cuda", GEEKBENCH_CUDA_URL, Part.Category.GPU),
        ]
        for key, url, category in geekbench_sources:
            try:
                resp = self.session.get(url, timeout=self.timeout)
                resp.raise_for_status()
                parsed = parse_geekbench_payload(resp.json(), category=category)
                if parsed:
                    feeds[key] = parsed
                    loaded.append(key)
            except requests.HTTPError as exc:
                msg = f"Benchmark feed {key} failed: {exc}"
                logger.warning(msg)
                errors.append(msg)
                if exc.response is not None and exc.response.status_code == 403:
                    break
            except (requests.RequestException, ValueError) as exc:
                msg = f"Benchmark feed {key} failed: {exc}"
                logger.warning(msg)
                errors.append(msg)

        # Blender Open Data (CC0)
        try:
            resp = self.session.get(BLENDER_OPEN_DATA_URL, timeout=self.timeout)
            resp.raise_for_status()
            b_cpu, b_gpu = parse_blender_open_data(resp.text)
            if b_cpu:
                feeds["blender_cpu"] = b_cpu
                loaded.append("blender_cpu")
            if b_gpu:
                feeds["blender_gpu"] = b_gpu
                loaded.append("blender_gpu")
        except requests.RequestException as exc:
            msg = f"Benchmark feed blender_open_data failed: {exc}"
            logger.warning(msg)
            errors.append(msg)

        if loaded and use_cache:
            self._save_cache({"feeds": feeds, "feeds_loaded": loaded})

        return feeds, loaded, errors

    def match_part(
        self,
        part: Part,
        feeds: dict[str, dict[str, dict[str, Any]]],
    ) -> tuple[float, dict[str, Any]] | None:
        """Match a single Part against loaded open-source benchmark feeds."""
        full_name = f"{part.manufacturer} {part.name}".strip()
        hw_key = normalize_hardware_key(full_name, part.category)
        part_variants = _extract_variant_tokens(full_name)
        now_iso = timezone.now().isoformat()

        def _lookup(feed_map: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
            if not feed_map or not hw_key:
                return None
            entry = feed_map.get(hw_key)
            if entry is None:
                return None
            # Verify strict variant tokens match so e.g. RTX 4070 != RTX 4070 SUPER
            entry_variants = _extract_variant_tokens(entry.get("device_name", ""))
            if part_variants != entry_variants:
                return None
            return entry

        if part.category == Part.Category.CPU:
            gb = _lookup(feeds.get("geekbench_cpu", {}))
            bl = _lookup(feeds.get("blender_cpu", {}))
            if not gb and not bl:
                return None

            sources: list[str] = []
            details: dict[str, Any] = {"updated_at": now_iso}
            score = 0.0

            if gb:
                sources.append("geekbench6")
                details["geekbench6"] = {
                    "single_core": gb["score"],
                    "multi_core": gb.get("multicore_score"),
                    "samples": gb.get("samples", 0),
                    "device_name": gb["device_name"],
                    "source_url": GEEKBENCH_CPU_URL,
                }
                # Primary CPU score: Geekbench 6 multi-core (or single-core * 4 fallback)
                score = float(gb.get("multicore_score") or (gb["score"] * 4.0))

            if bl:
                sources.append("blender_open_data")
                details["blender_open_data"] = {
                    "median_score": bl["median_score"],
                    "samples": bl.get("samples", 0),
                    "device_name": bl["device_name"],
                    "license": "CC0",
                    "source_url": "https://opendata.blender.org/",
                }
                if score <= 0:
                    # Scale Blender CPU score into a comparable numeric range if Geekbench wasn't matched
                    score = round(bl["median_score"] * 40.0, 1)

            details["sources"] = sources
            return round(score, 1), details

        if part.category == Part.Category.GPU:
            gb_opencl = _lookup(feeds.get("geekbench_opencl", {}))
            gb_vulkan = _lookup(feeds.get("geekbench_vulkan", {}))
            gb_cuda = _lookup(feeds.get("geekbench_cuda", {}))
            bl = _lookup(feeds.get("blender_gpu", {}))
            if not any((gb_opencl, gb_vulkan, gb_cuda, bl)):
                return None

            sources = []
            details = {"updated_at": now_iso}
            gb_section: dict[str, Any] = {}
            if gb_opencl:
                gb_section["opencl"] = gb_opencl["score"]
                gb_section.setdefault("device_name", gb_opencl["device_name"])
            if gb_vulkan:
                gb_section["vulkan"] = gb_vulkan["score"]
                gb_section.setdefault("device_name", gb_vulkan["device_name"])
            if gb_cuda:
                gb_section["cuda"] = gb_cuda["score"]
                gb_section.setdefault("device_name", gb_cuda["device_name"])

            score = 0.0
            if gb_section:
                sources.append("geekbench6")
                gb_section["source_url"] = "https://browser.geekbench.com/opencl-benchmarks"
                details["geekbench6"] = gb_section
                # Prefer Vulkan/OpenCL (cross-vendor fair comparison across AMD & NVIDIA), fallback CUDA
                primary_gb = (
                    gb_section.get("vulkan")
                    or gb_section.get("opencl")
                    or gb_section.get("cuda")
                    or 0.0
                )
                # Scale down by /10 so GPU scores sit in a clean ~2,000–35,000 range comparable to CPU multi-core
                score = round(float(primary_gb) / 10.0, 1)

            if bl:
                sources.append("blender_open_data")
                details["blender_open_data"] = {
                    "median_score": bl["median_score"],
                    "samples": bl.get("samples", 0),
                    "device_name": bl["device_name"],
                    "license": "CC0",
                    "source_url": "https://opendata.blender.org/",
                }
                if score <= 0:
                    score = round(bl["median_score"] * 3.0, 1)

            details["sources"] = sources
            return round(score, 1), details

        # Non-compute categories (Storage, RAM, PSU, Cooling): transparent spec-derived index
        spec_result = compute_spec_index_benchmark(part)
        if spec_result is not None:
            score, spec_meta = spec_result
            return score, {
                "sources": ["spec_index"],
                "spec_index": spec_meta,
                "updated_at": now_iso,
            }

        return None

    def enrich_parts(
        self,
        *,
        categories: list[str] | None = None,
        only_missing: bool = False,
        use_cache: bool = True,
    ) -> BenchmarkStats:
        """Enrich Part rows with open-source benchmark scores and detailed metrics."""
        stats = BenchmarkStats()
        feeds, loaded, errors = self.fetch_feeds(use_cache=use_cache)
        stats.feeds_loaded = loaded
        stats.errors = errors

        qs = Part.objects.all()
        if categories:
            qs = qs.filter(category__in=categories)
        if only_missing:
            qs = qs.filter(benchmark_score=0.0)

        for part in qs:
            stats.parts_evaluated += 1
            matched = self.match_part(part, feeds)
            if matched is None:
                continue
            new_score, new_details = matched
            sources = new_details.get("sources", [])

            merged_benchmarks = {**(part.benchmarks or {}), **new_details}
            changed = (
                part.benchmark_score != new_score
                or merged_benchmarks != (part.benchmarks or {})
            )
            if changed:
                part.benchmark_score = new_score
                part.benchmarks = merged_benchmarks
                part.save(update_fields=["benchmark_score", "benchmarks", "updated_at"])
                stats.parts_enriched += 1

            if "geekbench6" in sources:
                stats.geekbench_matches += 1
            if "blender_open_data" in sources:
                stats.blender_matches += 1
            if "spec_index" in sources:
                stats.spec_index_scored += 1

        return stats
