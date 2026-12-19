"""Unit and integration tests for BuildBoard AI agents, retailer fetchers, normalizer, and scheduler."""

import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from google.genai import types

from parts.models import Part, PartOffer, PriceHistory, Retailer

from .benchmarks import (
    BenchmarkEnricher,
    compute_spec_index_benchmark,
    normalize_hardware_key,
    parse_blender_open_data,
    parse_geekbench_payload,
)
from .deduplicator import PartDeduplicator, find_candidate_clusters, merge_parts
from .llm import (
    AIConfigurationError,
    LLMClient,
    LLMRequestError,
    build_tool_declaration,
    get_model_for_agent,
    get_timeout_for_agent,
)
from .models import AgentRun
from .normalizer import LLMPartNormalizer, PartNormalizer, apply_product_details, ingest_listings
from .retailers import (
    RETAILER_FETCHERS,
    MediaMarktFetcher,
    MoreleFetcher,
    ProductDetails,
    RawPartListing,
    XKomFetcher,
    is_valid_product_title,
    normalize_rating,
    parse_polish_price,
    resolve_retailer_slugs,
    upgrade_presentation_image_url,
)
from .scheduler import PartsFetchScheduler, should_autostart_scheduler
from .services import PartsFetchAgent


class GeminiLLMClientTests(TestCase):
    def test_raises_configuration_error_without_api_key(self):
        client = LLMClient(api_key="", model="gemini-3.8-flash")
        with self.assertRaises(AIConfigurationError):
            client.generate(
                contents=[types.Content(role="user", parts=[types.Part.from_text(text="hi")])]
            )

    @patch("agents.llm.genai.Client")
    def test_generate_with_tools_builds_native_gemini_config(self, mock_genai_cls):
        mock_sdk = MagicMock()
        mock_genai_cls.return_value = mock_sdk

        raw_content = types.Content(
            role="model",
            parts=[types.Part.from_function_call(name="ping", args={"value": 42})],
        )
        mock_sdk.models.generate_content.return_value = SimpleNamespace(
            candidates=[SimpleNamespace(content=raw_content)],
            function_calls=[SimpleNamespace(id="call-1", name="ping", args={"value": 42})],
            text=None,
        )

        decl = build_tool_declaration(
            name="ping",
            description="Ping a value.",
            properties={"value": {"type": "integer"}},
            required=["value"],
        )
        client = LLMClient(api_key="test-key", model="gemini-3.8-flash", timeout=15)
        resp = client.generate(
            contents=[types.Content(role="user", parts=[types.Part.from_text(text="ping 42")])],
            system_instruction="Be helpful.",
            tools=[decl],
            temperature=0.1,
        )

        self.assertEqual(len(resp.tool_calls), 1)
        self.assertEqual(resp.tool_calls[0].name, "ping")
        self.assertEqual(resp.tool_calls[0].args, {"value": 42})
        self.assertEqual(resp.text, "")
        self.assertIs(resp.raw_content, raw_content)

        call_kwargs = mock_sdk.models.generate_content.call_args.kwargs
        self.assertEqual(call_kwargs["model"], "gemini-3.8-flash")
        cfg = call_kwargs["config"]
        self.assertEqual(cfg.system_instruction, "Be helpful.")
        self.assertEqual(cfg.temperature, 0.1)
        self.assertTrue(cfg.automatic_function_calling.disable)
        self.assertEqual(len(cfg.tools), 1)

    @patch("agents.llm.genai.Client")
    def test_generate_with_json_mode_sets_response_mime_type(self, mock_genai_cls):
        mock_sdk = MagicMock()
        mock_genai_cls.return_value = mock_sdk
        mock_sdk.models.generate_content.return_value = SimpleNamespace(
            candidates=[],
            function_calls=None,
            text='{"ok": true}',
        )

        client = LLMClient(api_key="test-key", model="gemini-3.5-flash-lite")
        resp = client.generate(
            contents=[types.Content(role="user", parts=[types.Part.from_text(text="return json")])],
            json_mode=True,
        )
        self.assertEqual(resp.text, '{"ok": true}')
        cfg = mock_sdk.models.generate_content.call_args.kwargs["config"]
        self.assertEqual(cfg.response_mime_type, "application/json")

    @patch("agents.llm.genai.Client")
    def test_wraps_sdk_exception_in_llm_request_error(self, mock_genai_cls):
        mock_sdk = MagicMock()
        mock_genai_cls.return_value = mock_sdk
        mock_sdk.models.generate_content.side_effect = RuntimeError("network timeout")

        client = LLMClient(api_key="test-key", model="gemini-4-carbon")
        with self.assertRaises(LLMRequestError):
            client.generate(
                contents=[types.Content(role="user", parts=[types.Part.from_text(text="hi")])]
            )

    @override_settings(
        GEMINI_DEFAULT_MODEL="gemini-3.8-flash",
        GEMINI_MODELS={"calculator": "gemini-4-carbon", "filtration": "gemini-3.5-flash-lite"},
        GEMINI_TIMEOUT_SECONDS=90,
        GEMINI_TIMEOUTS={"calculator": 180},
    )
    def test_get_model_and_timeout_for_agent_falls_back_to_default(self):
        self.assertEqual(get_model_for_agent("calculator"), "gemini-4-carbon")
        self.assertEqual(get_model_for_agent("filtration"), "gemini-3.5-flash-lite")
        self.assertEqual(get_model_for_agent("unknown_agent"), "gemini-3.8-flash")
        self.assertEqual(get_timeout_for_agent("calculator"), 180)
        self.assertEqual(get_timeout_for_agent("unknown_agent"), 90)

    @patch("agents.llm.genai.Client")
    def test_generate_with_include_thoughts_separates_thought_parts_from_answer(self, mock_genai_cls):
        mock_sdk = MagicMock()
        mock_genai_cls.return_value = mock_sdk

        raw_content = types.Content(
            role="model",
            parts=[
                types.Part(text="Step 1: compare AM5 CPUs.", thought=True),
                types.Part(text='{"selected_offer_ids": [1], "rationale": "Great value"}', thought=False),
            ],
        )
        mock_sdk.models.generate_content.return_value = SimpleNamespace(
            candidates=[SimpleNamespace(content=raw_content)],
            function_calls=None,
            text='{"selected_offer_ids": [1], "rationale": "Great value"}',
        )

        client = LLMClient(api_key="test-key", model="gemini-4-carbon", timeout=180)
        resp = client.generate(
            contents=[types.Content(role="user", parts=[types.Part.from_text(text="build")])],
            include_thoughts=True,
        )
        self.assertEqual(resp.thoughts, "Step 1: compare AM5 CPUs.")
        self.assertEqual(resp.text, '{"selected_offer_ids": [1], "rationale": "Great value"}')
        cfg = mock_sdk.models.generate_content.call_args.kwargs["config"]
        self.assertTrue(cfg.thinking_config.include_thoughts)


class RetailerFetcherTests(TestCase):
    def test_all_three_public_polish_retailers_are_registered(self):
        self.assertEqual(
            set(RETAILER_FETCHERS.keys()),
            {"x-kom", "morele", "mediamarkt"},
        )
        self.assertEqual(
            resolve_retailer_slugs(["xkom", "morele", "mediamarkt"]),
            ["x-kom", "morele", "mediamarkt"],
        )

    def test_parse_polish_price_handles_common_formats(self):
        self.assertEqual(parse_polish_price("1 299,00 zł"), Decimal("1299.00"))
        self.assertEqual(parse_polish_price("2\u00a0499,99 PLN"), Decimal("2499.99"))
        self.assertEqual(parse_polish_price("1.799,50 zł"), Decimal("1799.50"))
        self.assertEqual(parse_polish_price(899.9), Decimal("899.90"))
        self.assertIsNone(parse_polish_price("brak ceny"))
        self.assertIsNone(parse_polish_price(0))

    def test_parse_page_extracts_json_ld_item_list(self):
        sample_html = """
        <html><head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "ItemList",
          "itemListElement": [
            {
              "@type": "ListItem",
              "position": 1,
              "item": {
                "@type": "Product",
                "name": "Procesor AMD Ryzen 7 7800X3D AM5",
                "brand": {"@type": "Brand", "name": "AMD"},
                "mpn": "100-100000910WOF",
                "image": "https://cdn.x-kom.pl/7800x3d.jpg",
                "url": "/p/1117004-procesor-amd-ryzen-7-7800x3d.html",
                "offers": {
                  "@type": "Offer",
                  "price": "1699.00",
                  "priceCurrency": "PLN",
                  "availability": "https://schema.org/InStock"
                }
              }
            }
          ]
        }
        </script>
        </head><body></body></html>
        """
        fetcher = XKomFetcher(request_delay=0)
        items = fetcher.parse_page(sample_html, Part.Category.CPU)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].retailer_slug, "x-kom")
        self.assertEqual(items[0].price_pln, Decimal("1699.00"))
        self.assertEqual(items[0].model_number, "100-100000910WOF")
        self.assertTrue(items[0].in_stock)
        self.assertEqual(
            items[0].product_url,
            "https://www.x-kom.pl/p/1117004-procesor-amd-ryzen-7-7800x3d.html",
        )

    def test_parse_page_extracts_next_data_payload(self):
        sample_html = """
        <html><body>
        <script id="__NEXT_DATA__" type="application/json">
        {
          "props": {
            "pageProps": {
              "products": [
                {
                  "name": "Karta graficzna MSI GeForce RTX 4070 SUPER 12GB GDDR6X",
                  "price": {"amount": 2899.0},
                  "url": "/pl/product/msi-rtx-4070-super.html",
                  "brand": "MSI",
                  "inStock": true
                }
              ]
            }
          }
        }
        </script>
        </body></html>
        """
        fetcher = MediaMarktFetcher(request_delay=0)
        items = fetcher.parse_page(sample_html, Part.Category.GPU)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].retailer_slug, "mediamarkt")
        self.assertEqual(items[0].price_pln, Decimal("2899.00"))
        self.assertEqual(items[0].product_url, "https://mediamarkt.pl/pl/product/msi-rtx-4070-super.html")

    def test_dom_crawler_extracts_xkom_product_card_and_ignores_opinie_and_omnibus(self):
        sample_html = """
        <div data-name="productCard">
          <a href="/p/1117011-procesor-amd-ryzen-7-7800x3d.html#Opinie">5,0 (1888)</a>
          <a href="/p/1117011-procesor-amd-ryzen-7-7800x3d.html" title="AMD Ryzen 7 7800X3D">
            <h3>AMD Ryzen 7 7800X3D</h3>
          </a>
          <span class="omnibus">Najniższa cena z 30 dni: 30,00 zł</span>
          <span data-name="productPrice">1 699,00 zł</span>
          <img src="https://cdn.x-kom.pl/7800x3d.jpg" />
        </div>
        """
        fetcher = XKomFetcher(request_delay=0)
        items = fetcher.parse_page(sample_html, Part.Category.CPU)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].raw_name, "AMD Ryzen 7 7800X3D")
        self.assertEqual(items[0].price_pln, Decimal("1699.00"))
        self.assertEqual(
            items[0].product_url,
            "https://www.x-kom.pl/p/1117011-procesor-amd-ryzen-7-7800x3d.html",
        )
        self.assertNotIn("#Opinie", items[0].product_url)

    def test_dom_crawler_extracts_morele_cat_product_card(self):
        sample_html = """
        <div class="cat-product card"
             data-product-name="Zasilacz Corsair RM850e 850W 80 Plus Gold"
             data-product-price="549.00"
             data-product-brand="Corsair">
          <a href="/zasilacz-corsair-rm850e-850w-12789001/">Corsair RM850e</a>
        </div>
        """
        fetcher = MoreleFetcher(request_delay=0)
        items = fetcher.parse_page(sample_html, Part.Category.PSU)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].raw_name, "Zasilacz Corsair RM850e 850W 80 Plus Gold")
        self.assertEqual(items[0].price_pln, Decimal("549.00"))
        self.assertEqual(items[0].manufacturer, "Corsair")

    def test_is_valid_product_title_rejects_ratings_and_review_counts(self):
        self.assertFalse(is_valid_product_title("5,0 (899)"))
        self.assertFalse(is_valid_product_title("(34)"))
        self.assertFalse(is_valid_product_title("4,9"))
        self.assertTrue(is_valid_product_title("AMD Ryzen 7 7800X3D"))
        self.assertTrue(is_valid_product_title("Corsair RM850e 850W"))

    def test_fetch_category_handles_http_block_gracefully(self):
        class _FakeResp:
            status = 403

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def text(self):
                return "Forbidden"

        class _FakeSession:
            def get(self, url):
                return _FakeResp()

        fetcher = MediaMarktFetcher(session=_FakeSession(), request_delay=0, max_pages=1)
        items, errors = fetcher.fetch_category(Part.Category.CPU)
        self.assertEqual(items, [])
        self.assertEqual(len(errors), 1)
        self.assertIn("HTTP 403", errors[0])

    def test_xkom_dom_extracts_listing_container_cards_and_detail_spec_rows(self):
        cat_html = """
        <html><body>
          <div class="slider">
            <div data-name="productCard">
              <a href="/p/999-slider-item.html"><h3>Slider Recommendation CPU</h3></a>
              <div data-name="productPrice">999,00 zł</div>
            </div>
          </div>
          <div id="listing-container">
            <div data-name="productCard">
              <img src="https://cdn.x-kom.pl/i/produkt/product-small,{SEO},2025/10/pr_00.jpg"
                   srcset="https://cdn.x-kom.pl/i/produkt/product-large,,2025/10/pr_00.jpg 2x" />
              <a href="/p/1349071-procesor-amd-ryzen-7-7800x3d-tray.html"><h3>AMD Ryzen 7 7800X3D Tray</h3></a>
              <a href="/p/1349071-procesor-amd-ryzen-7-7800x3d-tray.html#Opinie">5,0 (1890)</a>
              <ul>
                <li>Gniazdo procesora: Socket AM5</li>
                <li>Liczba rdzeni: 8 rdzeni</li>
              </ul>
              <div data-name="productPrice">1 319,00 zł</div>
            </div>
          </div>
        </body></html>
        """
        fetcher = XKomFetcher(request_delay=0)
        items = fetcher.parse_page(cat_html, Part.Category.CPU)
        # Only the card inside #listing-container is selected (slider ignored)
        self.assertEqual(len(items), 1)
        self.assertEqual(
            items[0].product_url,
            "https://www.x-kom.pl/p/1349071-procesor-amd-ryzen-7-7800x3d-tray.html",
        )
        self.assertEqual(items[0].price_pln, Decimal("1319.00"))
        self.assertEqual(items[0].rating, 5.0)
        self.assertEqual(items[0].rating_count, 1890)
        self.assertIn("cdn.x-kom.pl", items[0].image_url)
        self.assertIn("product-new-big", items[0].image_url)
        self.assertEqual(items[0].raw_specs["Gniazdo procesora"], "Socket AM5")

        detail_html = """
        <html><head>
        <script type="application/ld+json">
        {
          "@type": "Product",
          "brand": {"name": "AMD"},
          "mpn": "100-000000910",
          "aggregateRating": {"ratingValue": "4.96", "bestRating": "5", "reviewCount": 1890},
          "offers": {"price": "1319.00", "availability": "https://schema.org/InStock"}
        }
        </script>
        </head><body>
          <div id="new_content_desc"><h2>Ryzen 7 7800X3D</h2><p>Gaming CPU with 3D V-Cache technology.</p></div>
          <div class="parts__RowFeaturesTable-sc-123">
            <div>Pobór mocy (TDP)</div><div>120 W</div>
          </div>
          <div class="parts__RowFeaturesTable-sc-123">
            <div>Architektura</div><div>Zen 4</div>
          </div>
        </body></html>
        """
        details = fetcher.parse_product_page(
            detail_html, "https://www.x-kom.pl/p/1349071-procesor-amd-ryzen-7-7800x3d-tray.html"
        )
        self.assertEqual(details.manufacturer, "AMD")
        self.assertEqual(details.model_number, "100-000000910")
        self.assertEqual(details.raw_specs["Pobór mocy (TDP)"], "120 W")
        self.assertEqual(details.raw_specs["Architektura"], "Zen 4")
        self.assertIn("3D V-Cache", details.description)

    def test_morele_dom_cards_extract_brand_specs_and_enrich_gallery_from_json_ld(self):
        sample_html = """
        <html><head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@type": "ItemList",
          "itemListElement": [{
            "@type": "ListItem",
            "item": {
              "@type": "Product",
              "name": "Procesor AMD Ryzen 7 9700X, 3.8 GHz, 32 MB, BOX",
              "url": "https://www.morele.net/procesor-amd-ryzen-7-9700x-13331758/",
              "offers": {"@type": "Offer", "price": "1252.85", "priceCurrency": "PLN"},
              "image": [
                "https://images.morele.net/i500/13331758_0_i500.jpg",
                "https://images.morele.net/i500/13331758_1_i500.jpg"
              ]
            }
          }]
        }
        </script>
        </head><body>
        <div class="product-card" data-testid="product-card">
          <div class="product-card__name-brand">AMD</div>
          <a class="product-card__name-link" data-testid="product-link"
             href="https://www.morele.net/procesor-amd-ryzen-7-9700x-13331758/">
            Procesor AMD Ryzen 7 9700X, 3.8 GHz, 32 MB, BOX
          </a>
          <div class="product-card__price-current" data-testid="product-price-new">1 252,85 zł</div>
          <ul>
            <li class="product-card__feature">Typ gniazda: Socket AM5</li>
            <li class="product-card__feature">Wynik Benchmark: 37399</li>
          </ul>
        </div>
        </body></html>
        """
        fetcher = MoreleFetcher(request_delay=0)
        items = fetcher.parse_page(sample_html, Part.Category.CPU)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].manufacturer, "AMD")
        self.assertEqual(items[0].price_pln, Decimal("1252.85"))
        self.assertEqual(items[0].raw_specs["Typ gniazda"], "Socket AM5")
        self.assertEqual(items[0].raw_specs["Wynik Benchmark"], "37399")
        self.assertEqual(len(items[0].gallery_images), 2)

    def test_mediamarkt_dom_cards_and_detail_buy_action_parsing(self):
        cat_html = """
        <html><body>
          <article data-test="mms-cofr-product-card">
            <a data-test="mms-router-link" href="/pl/product/_procesor-amd-ryzen-7-9800x3d-190100257.html">
              <h3>Procesor AMD Ryzen 7 9800X3D 8 Core 5.2GHz Socket AM5</h3>
            </a>
            <img src="https://assets.mmsrg.com/isr/166325/c1/-/ASSET_MP_191257880" />
            <div data-test="cofr-price mms-price">
              <div data-test="mms-strike-price-type-lop">Najniższa cena: 2347,97 zł</div>
              <span>2113,17 zł</span>
            </div>
          </article>
        </body></html>
        """
        fetcher = MediaMarktFetcher(request_delay=0)
        items = fetcher.parse_page(cat_html, Part.Category.CPU)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].price_pln, Decimal("2113.17"))
        self.assertEqual(
            items[0].product_url,
            "https://mediamarkt.pl/pl/product/_procesor-amd-ryzen-7-9800x3d-190100257.html",
        )

        detail_html = """
        <html><head>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org/",
          "@type": "BuyAction",
          "object": {
            "@type": "Product",
            "name": "Procesor AMD Ryzen 7 9800X3D",
            "brand": {"@type": "Brand", "name": "AMD"},
            "sku": "190100257",
            "gtin13": "7301433152896",
            "image": ["https://assets.mmsrg.com/isr/166325/c1/-/ASSET_MP_191257880/fee_786_587_png"],
            "offers": [{"@type": "Offer", "price": 2113.17, "availability": "https://schema.org/InStock"}]
          }
        }
        </script>
        </head><body>
          <table>
            <tr><td><span>Gniazdo procesora</span><span>Gniazdo procesora</span></td><td>Socket AM5</td></tr>
            <tr><td><span>Prędkość procesora</span><span>Prędkość procesora</span></td><td>4.7 GHz</td></tr>
          </table>
        </body></html>
        """
        details = fetcher.parse_product_page(
            detail_html,
            "https://mediamarkt.pl/pl/product/_procesor-amd-ryzen-7-9800x3d-190100257.html",
        )
        self.assertEqual(details.manufacturer, "AMD")
        self.assertEqual(details.ean, "7301433152896")
        self.assertEqual(details.model_number, "190100257")
        self.assertEqual(details.price_pln, Decimal("2113.17"))
        self.assertTrue(details.in_stock)
        self.assertEqual(details.raw_specs["Gniazdo procesora"], "Socket AM5")
        self.assertEqual(details.raw_specs["Prędkość procesora"], "4.7 GHz")
        self.assertEqual(len(details.gallery_images), 1)

    def test_async_fetch_many_product_details_runs_concurrently_with_aiohttp(self):
        import asyncio

        pages = {
            "https://www.x-kom.pl/p/1-cpu-a.html": (
                '<html><body><div class="RowFeaturesTable"><div>TDP</div><div>65 W</div></div></body></html>'
            ),
            "https://www.x-kom.pl/p/2-cpu-b.html": (
                '<html><body><div class="RowFeaturesTable"><div>TDP</div><div>120 W</div></div></body></html>'
            ),
        }

        class _FakeResp:
            def __init__(self, body: str):
                self.status = 200
                self._body = body

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def text(self):
                return self._body

        class _FakeSession:
            def get(self, url: str):
                return _FakeResp(pages[url])

        fetcher = XKomFetcher(session=_FakeSession(), request_delay=0, max_concurrency=2)
        results = asyncio.run(fetcher.fetch_many_product_details_async(list(pages.keys())))
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0][1].raw_specs["TDP"], "65 W")
        self.assertEqual(results[1][1].raw_specs["TDP"], "120 W")


class NormalizerAndIngestionTests(TestCase):
    def test_normalizer_deduplicates_same_part_across_xkom_and_morele(self):
        normalizer = PartNormalizer()
        xkom_raw = RawPartListing(
            retailer_slug="x-kom",
            raw_name="Procesor AMD Ryzen 7 7800X3D",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("1699.00"),
            product_url="https://www.x-kom.pl/p/1117004-amd-ryzen-7-7800x3d.html",
            manufacturer="AMD",
        )
        morele_raw = RawPartListing(
            retailer_slug="morele",
            raw_name="Procesor AMD Ryzen 7 7800X3D, 4.2 GHz, 96 MB, BOX",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("1649.00"),
            product_url="https://www.morele.net/procesor-amd-ryzen-7-7800x3d-12668825/",
        )

        n1 = normalizer.normalize(xkom_raw)
        n2 = normalizer.normalize(morele_raw)
        self.assertIsNotNone(n1)
        self.assertIsNotNone(n2)
        self.assertEqual(n1.slug, n2.slug)
        self.assertEqual(n1.manufacturer, "AMD")
        self.assertEqual(n2.specs.get("clock_ghz"), 4.2)

        stats = ingest_listings([xkom_raw, morele_raw], use_llm=False)
        self.assertEqual(stats.parts_created, 1)
        self.assertEqual(stats.offers_created, 2)
        self.assertEqual(stats.price_snapshots_created, 2)
        self.assertEqual(Part.objects.count(), 1)
        self.assertEqual(PartOffer.objects.count(), 2)
        self.assertEqual(Retailer.objects.count(), 3)

        # Re-ingesting with unchanged price does not duplicate PriceHistory
        stats_same = ingest_listings([xkom_raw], use_llm=False)
        self.assertEqual(stats_same.offers_updated, 1)
        self.assertEqual(stats_same.price_snapshots_created, 0)
        self.assertEqual(PriceHistory.objects.count(), 2)

        # Re-ingesting with a new price creates a new PriceHistory snapshot
        xkom_cheaper = RawPartListing(
            retailer_slug="x-kom",
            raw_name="Procesor AMD Ryzen 7 7800X3D",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("1599.00"),
            product_url="https://www.x-kom.pl/p/1117004-amd-ryzen-7-7800x3d.html",
        )
        stats_drop = ingest_listings([xkom_cheaper], use_llm=False)
        self.assertEqual(stats_drop.offers_updated, 1)
        self.assertEqual(stats_drop.price_snapshots_created, 1)
        self.assertEqual(PriceHistory.objects.count(), 3)

    def test_normalizer_extracts_category_specs(self):
        normalizer = PartNormalizer()
        ram = normalizer.normalize(
            RawPartListing(
                retailer_slug="mediamarkt",
                raw_name="Pamięć RAM Kingston Fury Beast 32GB (2x16GB) DDR5 6000MHz CL30",
                category_hint=Part.Category.RAM,
                price_pln=Decimal("479.00"),
                product_url="https://mediamarkt.pl/pl/product/kingston-fury.html",
            )
        )
        self.assertEqual(ram.manufacturer, "Kingston")
        self.assertEqual(ram.specs["memory_type"], "DDR5")
        self.assertEqual(ram.specs["capacity_gb"], 32)
        self.assertEqual(ram.specs["modules"], 2)
        self.assertEqual(ram.specs["speed_mhz"], 6000)
        self.assertEqual(ram.specs["cas_latency"], "CL30")

    @patch.object(LLMClient, "generate")
    def test_llm_normalizer_batches_cross_retailer_listings_and_skips_known_offers(self, mock_generate):
        mock_generate.return_value = SimpleNamespace(
            text=(
                '{"items": ['
                '{"index": 0, "valid": true, "name": "Ryzen 7 9800X3D", "manufacturer": "AMD", '
                '"category": "cpu", "model_number": "100-100001084WOF", "tdp_watts": 120, '
                '"specs": {"socket": "AM5", "cores": 8, "threads": 16, "clock_ghz": 4.7, "boost_clock_ghz": 5.2, "cache_mb": 104}},'
                '{"index": 1, "valid": true, "name": "Ryzen 7 9800X3D", "manufacturer": "AMD", '
                '"category": "cpu", "model_number": "100-100001084WOF", "tdp_watts": 120, '
                '"specs": {"socket": "AM5", "cores": 8, "threads": 16, "clock_ghz": 4.7, "boost_clock_ghz": 5.2, "cache_mb": 104}}'
                ']}'
            ),
            thoughts="",
            tool_calls=[],
            raw_content=None,
        )
        xkom_item = RawPartListing(
            retailer_slug="x-kom",
            raw_name="AMD Ryzen 7 9800X3D Tray",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("2099.00"),
            product_url="https://www.x-kom.pl/p/9800x3d.html",
        )
        mm_item = RawPartListing(
            retailer_slug="mediamarkt",
            raw_name="Procesor AMD Ryzen 7 9800X3D 8 Core 5.2GHz Socket AM5 Srebrny",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("2113.17"),
            product_url="https://mediamarkt.pl/pl/product/ryzen-7-9800x3d-190100257.html",
        )

        llm_norm = LLMPartNormalizer(llm_client=LLMClient(api_key="test-key", model="gemini-3.5-flash-lite"))
        stats = ingest_listings([xkom_item, mm_item], llm_normalizer=llm_norm, use_llm=True)

        self.assertEqual(stats.llm_batches, 1)
        self.assertEqual(stats.llm_normalized, 2)
        self.assertEqual(stats.fallback_normalized, 0)
        # Both noisy titles merged into a single clean canonical Part with 2 offers!
        self.assertEqual(Part.objects.count(), 1)
        self.assertEqual(PartOffer.objects.count(), 2)
        part = Part.objects.first()
        self.assertEqual(part.name, "Ryzen 7 9800X3D")
        self.assertEqual(part.tdp_watts, 120)
        self.assertEqual(part.specs["boost_clock_ghz"], 5.2)

        # Re-ingesting the same URL with a price drop skips calling the LLM completely!
        mock_generate.reset_mock()
        xkom_drop = RawPartListing(
            retailer_slug="x-kom",
            raw_name="AMD Ryzen 7 9800X3D Tray",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("1999.00"),
            product_url="https://www.x-kom.pl/p/9800x3d.html",
        )
        stats_re = ingest_listings([xkom_drop], llm_normalizer=llm_norm, use_llm=True)
        self.assertEqual(stats_re.llm_batches, 0)
        self.assertEqual(stats_re.offers_updated, 1)
        self.assertEqual(stats_re.price_snapshots_created, 1)
        mock_generate.assert_not_called()

    @patch.object(LLMClient, "generate", side_effect=LLMRequestError("timeout", status_code=504))
    def test_llm_normalizer_falls_back_gracefully_on_api_error(self, _mock_generate):
        listing = RawPartListing(
            retailer_slug="morele",
            raw_name="Procesor AMD Ryzen 5 7600, 3.8 GHz, 32 MB, BOX",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("849.00"),
            product_url="https://www.morele.net/ryzen-5-7600-12345/",
        )
        llm_norm = LLMPartNormalizer(llm_client=LLMClient(api_key="test-key", model="gemini-3.5-flash-lite"))
        stats = ingest_listings([listing], llm_normalizer=llm_norm, use_llm=True)
        self.assertEqual(stats.llm_batches, 1)
        self.assertEqual(stats.llm_normalized, 0)
        self.assertEqual(stats.fallback_normalized, 1)
        self.assertEqual(Part.objects.count(), 1)

    def test_calculator_resolve_proposal_validates_schema_and_deduplicates_ids(self):
        from .services import CalculatorAgent

        retailer = Retailer.objects.create(name="x-kom", slug="x-kom", base_url="https://www.x-kom.pl")
        cpu = Part.objects.create(
            name="Ryzen 5 7600",
            slug="cpu-amd-7600-schema",
            category=Part.Category.CPU,
            manufacturer="AMD",
        )
        offer = PartOffer.objects.create(
            part=cpu, retailer=retailer, price_pln=Decimal("849.00"), product_url="https://www.x-kom.pl/p/1.html"
        )
        agent = CalculatorAgent(llm_client=LLMClient(api_key="test-key"))
        proposal = agent._resolve_proposal(
            f'{{"selected_offer_ids": [{offer.id}, {offer.id}], "rationale": "Balanced AM5 gaming CPU."}}',
            trace=[],
            thinking_process="",
            thinking_steps=[],
        )
        self.assertEqual(len(proposal["proposed_parts"]), 1)
        self.assertEqual(proposal["total_price_pln"], Decimal("849.00"))
        with self.assertRaises(LLMRequestError):
            agent._resolve_proposal("not-json", trace=[], thinking_process="", thinking_steps=[])


class PartsFetchAgentIntegrationTests(TestCase):
    @override_settings(
        GEMINI_API_KEY="",
        PARTS_FETCH_GENERATE_SUMMARIES=True,
        PARTS_FETCH_DETAILS=False,
        PARTS_FETCH_BENCHMARKS=False,
    )
    @patch.object(PartsFetchAgent, "fetch_from_retailers")
    def test_parts_fetch_agent_ingests_from_all_three_retailers_without_api_key(self, mock_fetch):
        mock_fetch.return_value = (
            [
                RawPartListing(
                    retailer_slug="x-kom",
                    raw_name="Procesor AMD Ryzen 5 7600 AM5",
                    category_hint=Part.Category.CPU,
                    price_pln=Decimal("849.00"),
                    product_url="https://www.x-kom.pl/p/1105320-amd-ryzen-5-7600.html",
                ),
                RawPartListing(
                    retailer_slug="morele",
                    raw_name="Karta graficzna Gigabyte GeForce RTX 4070 Windforce OC 12GB GDDR6X",
                    category_hint=Part.Category.GPU,
                    price_pln=Decimal("2599.00"),
                    product_url="https://www.morele.net/karta-gigabyte-rtx-4070-127890/",
                ),
                RawPartListing(
                    retailer_slug="mediamarkt",
                    raw_name="Zasilacz Corsair RM750e 750W 80 Plus Gold ATX 3.0",
                    category_hint=Part.Category.PSU,
                    price_pln=Decimal("449.00"),
                    product_url="https://mediamarkt.pl/pl/product/corsair-rm750e.html",
                ),
            ],
            {"x-kom": 1, "morele": 1, "mediamarkt": 1},
            [],
        )

        run_log = PartsFetchAgent().run()
        self.assertEqual(run_log.status, AgentRun.Status.SUCCEEDED)
        self.assertEqual(run_log.items_processed, 3)
        self.assertEqual(Part.objects.count(), 3)
        self.assertEqual(PartOffer.objects.count(), 3)
        self.assertEqual(Retailer.objects.count(), 3)
        self.assertEqual(PriceHistory.objects.count(), 3)

    @override_settings(
        GEMINI_API_KEY="",
        PARTS_FETCH_DETAILS=False,
        PARTS_FETCH_BENCHMARKS=False,
    )
    @patch.object(PartsFetchAgent, "fetch_from_retailers")
    def test_run_agent_management_command_supports_parts_fetch_flags(self, mock_fetch):
        mock_fetch.return_value = ([], {"x-kom": 0}, [])
        out = StringIO()
        call_command(
            "run_agent",
            "parts_fetch",
            "--retailers",
            "xkom",
            "--categories",
            "cpu",
            "--max-pages",
            "1",
            "--no-summaries",
            stdout=out,
        )
        self.assertIn("[parts_fetch] succeeded:", out.getvalue())
        mock_fetch.assert_called_once_with(
            retailers=["xkom"],
            categories=["cpu"],
            max_pages=1,
        )


class PartsFetchSchedulerTests(TestCase):
    @override_settings(PARTS_FETCH_AUTO_START=True)
    def test_should_autostart_on_runserver_child_and_gunicorn_only(self):
        # Parent reloader process of `manage.py runserver` should NOT start
        self.assertFalse(should_autostart_scheduler(["manage.py", "runserver"], {}))
        # Child serving process of `manage.py runserver` SHOULD start
        self.assertTrue(should_autostart_scheduler(["manage.py", "runserver"], {"RUN_MAIN": "true"}))
        # `manage.py runserver --noreload` SHOULD start
        self.assertTrue(should_autostart_scheduler(["manage.py", "runserver", "--noreload"], {}))
        # Production WSGI/ASGI servers SHOULD start
        self.assertTrue(should_autostart_scheduler(["/venv/bin/gunicorn", "config.wsgi:application"], {}))
        self.assertTrue(should_autostart_scheduler(["uvicorn", "config.asgi:application"], {}))
        # Management commands & tests should NOT start
        self.assertFalse(should_autostart_scheduler(["manage.py", "test"], {}))
        self.assertFalse(should_autostart_scheduler(["manage.py", "migrate"], {}))
        self.assertFalse(should_autostart_scheduler(["manage.py", "run_agent", "parts_fetch"], {}))

    @override_settings(PARTS_FETCH_AUTO_START=False)
    def test_should_not_autostart_when_disabled_in_settings(self):
        self.assertFalse(should_autostart_scheduler(["gunicorn", "config.wsgi:application"], {}))
        self.assertFalse(should_autostart_scheduler(["manage.py", "runserver"], {"RUN_MAIN": "true"}))

    def test_scheduler_process_lock_prevents_duplicate_instances(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            lock_path = str(Path(tmpdir) / "parts_fetch.lock")
            s1 = PartsFetchScheduler(interval_seconds=3600, startup_delay_seconds=60, lock_file=lock_path)
            s2 = PartsFetchScheduler(interval_seconds=3600, startup_delay_seconds=60, lock_file=lock_path)
            try:
                self.assertTrue(s1.start())
                self.assertFalse(s2.start())
            finally:
                s1.stop()
                s2.stop()


class PartDeduplicatorTests(TestCase):
    def setUp(self):
        self.xkom = Retailer.objects.create(name="x-kom", slug="x-kom", base_url="https://www.x-kom.pl")
        self.morele = Retailer.objects.create(name="Morele", slug="morele", base_url="https://www.morele.net")

        self.cpu_xkom = Part.objects.create(
            name="Ryzen 7 7800X3D",
            slug="cpu-amd-ryzen-7-7800x3d",
            category=Part.Category.CPU,
            manufacturer="AMD",
            specs={"socket": "AM5"},
        )
        self.cpu_morele = Part.objects.create(
            name="Ryzen 7 7800X3D 8-Core AM5 Tray",
            slug="cpu-amd-ryzen-7-7800x3d-8-core-am5-tray",
            category=Part.Category.CPU,
            manufacturer="AMD",
            model_number="100-000000910",
            specs={"clock_ghz": 4.2},
        )
        self.unrelated_cpu = Part.objects.create(
            name="Core i5-14600KF",
            slug="cpu-intel-core-i5-14600kf",
            category=Part.Category.CPU,
            manufacturer="Intel",
        )
        PartOffer.objects.create(
            part=self.cpu_xkom,
            retailer=self.xkom,
            price_pln=Decimal("1699.00"),
            product_url="https://www.x-kom.pl/p/1117011-amd-ryzen-7-7800x3d.html",
        )
        PartOffer.objects.create(
            part=self.cpu_morele,
            retailer=self.morele,
            price_pln=Decimal("1649.00"),
            product_url="https://www.morele.net/procesor-amd-ryzen-7-7800x3d-12668825/",
        )

    def test_find_candidate_clusters_only_groups_matching_model_tokens(self):
        clusters = find_candidate_clusters(category=Part.Category.CPU)
        self.assertEqual(len(clusters), 1)
        cluster_ids = {p.id for p in clusters[0]}
        self.assertEqual(cluster_ids, {self.cpu_xkom.id, self.cpu_morele.id})
        self.assertNotIn(self.unrelated_cpu.id, cluster_ids)

    @patch.object(LLMClient, "generate")
    def test_llm_deduplicator_merges_confirmed_duplicates_and_migrates_offers(self, mock_generate):
        mock_generate.return_value = SimpleNamespace(
            text=f'{{"merges": [{{"canonical_id": {self.cpu_xkom.id}, "duplicate_ids": [{self.cpu_morele.id}]}}]}}',
            tool_calls=[],
            raw_content=None,
        )
        client = LLMClient(api_key="test-key", model="gemini-3.5-flash-lite")
        stats = PartDeduplicator(llm_client=client).deduplicate()

        self.assertEqual(stats.clusters_evaluated, 1)
        self.assertEqual(stats.llm_batches, 1)
        self.assertEqual(stats.groups_merged, 1)
        self.assertEqual(stats.parts_deleted, 1)
        self.assertEqual(stats.offers_migrated, 1)

        # Canonical part now has both x-kom and Morele offers + merged metadata
        self.cpu_xkom.refresh_from_db()
        self.assertEqual(self.cpu_xkom.offers.count(), 2)
        self.assertEqual(self.cpu_xkom.model_number, "100-000000910")
        self.assertEqual(self.cpu_xkom.specs.get("clock_ghz"), 4.2)
        self.assertFalse(Part.objects.filter(pk=self.cpu_morele.id).exists())
        self.assertTrue(Part.objects.filter(pk=self.unrelated_cpu.id).exists())


class PresentationImageAndRatingsTests(TestCase):
    def test_upgrade_xkom_and_morele_thumbnail_urls_to_presentation_images(self):
        xkom_thumb = "https://cdn.x-kom.pl/i/produkt/product-mini,{SEO},2023/12/pr_2023_12_4_16_12_6_681_00.jpg"
        upgraded = upgrade_presentation_image_url(xkom_thumb, retailer_slug="x-kom")
        self.assertIn("product-new-big", upgraded)
        self.assertNotIn("{SEO}", upgraded)
        self.assertNotIn("product-mini", upgraded)

        morele_thumb = "https://images.morele.net/i500/13166628_3_i500.jpg"
        upgraded_morele = upgrade_presentation_image_url(morele_thumb, retailer_slug="morele")
        self.assertEqual(upgraded_morele, "https://images.morele.net/i1067/13166628_3_i1067.jpg")

    def test_normalize_rating_handles_5_and_6_star_scales(self):
        self.assertEqual(normalize_rating("4,9", max_scale=5), 4.9)
        self.assertEqual(normalize_rating("6,0", max_scale=6), 5.0)
        self.assertEqual(normalize_rating("5.4", max_scale=6), 4.5)
        self.assertEqual(normalize_rating("5.7", max_scale=5), 4.75)  # auto-detected 6-star scale
        self.assertIsNone(normalize_rating("0"))

    def test_xkom_presentation_image_takes_priority_over_morele_and_ratings_aggregate(self):
        morele_listing = RawPartListing(
            retailer_slug="morele",
            raw_name="Procesor AMD Ryzen 7 7800X3D, 4.2 GHz, 96 MB, BOX",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("1649.00"),
            product_url="https://www.morele.net/procesor-amd-ryzen-7-7800x3d-12668825/",
            image_url="https://images.morele.net/i1067/12668825_0_i1067.jpg",
            rating=4.8,
            rating_count=100,
        )
        xkom_listing = RawPartListing(
            retailer_slug="x-kom",
            raw_name="AMD Ryzen 7 7800X3D",
            category_hint=Part.Category.CPU,
            price_pln=Decimal("1699.00"),
            product_url="https://www.x-kom.pl/p/1117011-amd-ryzen-7-7800x3d.html",
            image_url="https://cdn.x-kom.pl/i/setup/images/prod/big/product-new-big,,2023/4/pr_2023_4_5.jpg",
            rating=5.0,
            rating_count=300,
        )

        # Ingest Morele first, then x-kom -> x-kom presentation image must override Morele's!
        ingest_listings([morele_listing, xkom_listing], use_llm=False)
        part = Part.objects.get(slug="cpu-amd-ryzen-7-7800x3d")
        self.assertEqual(part.image_source, "x-kom")
        self.assertIn("cdn.x-kom.pl", part.image_url)
        # Weighted average: (4.8 * 100 + 5.0 * 300) / 400 = 4.95
        self.assertEqual(part.retailer_rating, 4.95)
        self.assertEqual(part.retailer_rating_count, 400)

        # Re-ingesting Morele must NOT overwrite x-kom's presentation image
        ingest_listings([morele_listing], use_llm=False)
        part.refresh_from_db()
        self.assertEqual(part.image_source, "x-kom")
        self.assertIn("cdn.x-kom.pl", part.image_url)

    def test_xkom_product_detail_page_extracts_presentation_image_rating_ean_and_full_specs(self):
        html_doc = """
        <html>
          <head>
            <meta property="og:image" content="https://cdn.x-kom.pl/i/setup/images/prod/big/product-new-big,,2023/4/ryzen7800x3d.jpg" />
            <script type="application/ld+json">
            {
              "@context": "https://schema.org",
              "@type": "Product",
              "name": "AMD Ryzen 7 7800X3D",
              "mpn": "100-100000910WOF",
              "gtin13": "0730143314930",
              "brand": {"@type": "Brand", "name": "AMD"},
              "description": "8-rdzeniowy procesor gamingowy z pamięcią 3D V-Cache.",
              "image": [
                "https://cdn.x-kom.pl/i/setup/images/prod/big/product-new-big,,2023/4/ryzen7800x3d.jpg",
                "https://cdn.x-kom.pl/i/setup/images/prod/big/product-new-big,,2023/4/ryzen7800x3d_2.jpg"
              ],
              "aggregateRating": {
                "@type": "AggregateRating",
                "ratingValue": "5.9",
                "bestRating": "6",
                "ratingCount": "412"
              },
              "offers": {
                "@type": "Offer",
                "price": "1699.00",
                "priceCurrency": "PLN",
                "availability": "https://schema.org/InStock"
              }
            }
            </script>
          </head>
          <body>
            <div data-name="specification">
              <div data-name="specificationRow"><div>Gniazdo procesora</div><div>Socket AM5</div></div>
              <div data-name="specificationRow"><div>Liczba rdzeni</div><div>8 rdzeni</div></div>
              <div data-name="specificationRow"><div>Liczba wątków</div><div>16 wątków</div></div>
              <div data-name="specificationRow"><div>Taktowanie rdzenia</div><div>4.2 GHz</div></div>
              <div data-name="specificationRow"><div>Taktowanie w trybie boost</div><div>5.0 GHz</div></div>
              <div data-name="specificationRow"><div>Pamięć podręczna</div><div>104 MB</div></div>
              <div data-name="specificationRow"><div>Pobór mocy (TDP)</div><div>120 W</div></div>
              <div data-name="specificationRow"><div>Gwarancja</div><div>36 miesięcy</div></div>
            </div>
          </body>
        </html>
        """
        fetcher = XKomFetcher()
        details = fetcher.parse_product_page(
            html_doc, "https://www.x-kom.pl/p/1117011-amd-ryzen-7-7800x3d.html"
        )
        self.assertEqual(
            details.image_url,
            "https://cdn.x-kom.pl/i/setup/images/prod/big/product-new-big,,2023/4/ryzen7800x3d.jpg",
        )
        self.assertEqual(len(details.gallery_images), 2)
        self.assertEqual(details.ean, "0730143314930")
        self.assertEqual(details.model_number, "100-100000910WOF")
        # 5.9 / 6 * 5 = 4.92
        self.assertEqual(details.rating, 4.92)
        self.assertEqual(details.rating_count, 412)

        xkom = Retailer.objects.create(name="x-kom", slug="x-kom", base_url="https://www.x-kom.pl")
        part = Part.objects.create(
            name="Ryzen 7 7800X3D",
            slug="cpu-amd-ryzen-7-7800x3d-detail",
            category=Part.Category.CPU,
            manufacturer="AMD",
        )
        offer = PartOffer.objects.create(
            part=part,
            retailer=xkom,
            price_pln=Decimal("1699.00"),
            product_url="https://www.x-kom.pl/p/1117011-amd-ryzen-7-7800x3d.html",
        )
        changed = apply_product_details(part, offer, details)
        self.assertTrue(changed)
        part.refresh_from_db()
        offer.refresh_from_db()

        self.assertEqual(part.image_source, "x-kom")
        self.assertEqual(part.ean, "0730143314930")
        self.assertEqual(part.tdp_watts, 120)
        self.assertEqual(part.specs["socket"], "AM5")
        self.assertEqual(part.specs["cores"], 8)
        self.assertEqual(part.specs["threads"], 16)
        self.assertEqual(part.specs["clock_ghz"], 4.2)
        self.assertEqual(part.specs["boost_clock_ghz"], 5.0)
        self.assertEqual(part.specs["cache_mb"], 104)
        self.assertEqual(part.specs["warranty"], "36 miesięcy")
        self.assertEqual(part.retailer_rating, 4.92)
        self.assertEqual(part.retailer_rating_count, 412)
        self.assertEqual(offer.rating, 4.92)
        self.assertEqual(offer.rating_count, 412)


class OpenSourceBenchmarksTests(TestCase):
    def test_hardware_key_normalization_and_strict_variant_separation(self):
        self.assertEqual(
            normalize_hardware_key("MSI GeForce RTX 4070 SUPER Gaming X Slim 12GB GDDR6X", Part.Category.GPU),
            "rtx 4070 super",
        )
        self.assertEqual(
            normalize_hardware_key("Gigabyte GeForce RTX 4070 Windforce OC 12GB", Part.Category.GPU),
            "rtx 4070",
        )
        self.assertEqual(
            normalize_hardware_key("AMD Ryzen 7 7800X3D, 4.2 GHz, 96 MB, BOX", Part.Category.CPU),
            "7800x3d",
        )
        self.assertEqual(
            normalize_hardware_key("Intel Core i5-14600KF", Part.Category.CPU),
            "i5-14600kf",
        )

    def test_benchmark_enricher_matches_geekbench_blender_and_spec_index(self):
        cpu = Part.objects.create(
            name="Ryzen 7 7800X3D",
            slug="cpu-amd-ryzen-7-7800x3d-bench",
            category=Part.Category.CPU,
            manufacturer="AMD",
        )
        gpu_base = Part.objects.create(
            name="GeForce RTX 4070 Windforce OC 12GB",
            slug="gpu-gigabyte-rtx-4070-bench",
            category=Part.Category.GPU,
            manufacturer="Gigabyte",
        )
        gpu_super = Part.objects.create(
            name="GeForce RTX 4070 SUPER Gaming X Slim 12GB",
            slug="gpu-msi-rtx-4070-super-bench",
            category=Part.Category.GPU,
            manufacturer="MSI",
        )
        ssd = Part.objects.create(
            name="NM790 2TB M.2 NVMe",
            slug="storage-lexar-nm790-2tb-bench",
            category=Part.Category.STORAGE,
            manufacturer="Lexar",
            specs={"read_speed_mb_s": 7400, "write_speed_mb_s": 6500, "capacity_gb": 2000, "interface": "M.2 NVMe PCIe 4.0"},
        )
        ram = Part.objects.create(
            name="Vengeance 32GB (2x16GB) 6000MHz CL30",
            slug="ram-corsair-vengeance-32gb-bench",
            category=Part.Category.RAM,
            manufacturer="Corsair",
            specs={"memory_type": "DDR5", "speed_mhz": 6000, "cas_latency": "CL30", "capacity_gb": 32},
        )

        mock_feeds = {
            "geekbench_cpu": parse_geekbench_payload(
                {
                    "devices": [
                        {"name": "AMD Ryzen 7 7800X3D", "score": 2678, "multicore_score": 15241, "samples": 1200},
                        {"name": "AMD Ryzen 7 7800X3D Laptop", "score": 1900, "multicore_score": 9000, "samples": 50},
                    ]
                },
                category=Part.Category.CPU,
            ),
            "geekbench_opencl": parse_geekbench_payload(
                {
                    "devices": [
                        {"name": "NVIDIA GeForce RTX 4070", "score": 168500, "samples": 800},
                        {"name": "NVIDIA GeForce RTX 4070 SUPER", "score": 198200, "samples": 650},
                    ]
                },
                category=Part.Category.GPU,
            ),
            "geekbench_vulkan": parse_geekbench_payload(
                {
                    "devices": [
                        {"name": "NVIDIA GeForce RTX 4070 SUPER", "score": 204500, "samples": 500},
                    ]
                },
                category=Part.Category.GPU,
            ),
            "geekbench_cuda": {},
            "blender_cpu": parse_blender_open_data(
                '[{"device_name": "AMD Ryzen 7 7800X3D", "median_score": 258.4, "samples": 320, "device_type": "CPU"}]'
            )[0],
            "blender_gpu": parse_blender_open_data(
                "<table><tr><td>NVIDIA GeForce RTX 4070 SUPER</td><td>6742.5</td><td>410</td></tr></table>"
            )[1],
        }

        enricher = BenchmarkEnricher(cache_path="")
        with patch.object(
            enricher,
            "fetch_feeds",
            return_value=(mock_feeds, ["geekbench_cpu", "geekbench_opencl", "geekbench_vulkan", "blender_cpu", "blender_gpu"], []),
        ):
            stats = enricher.enrich_parts(use_cache=False)

        self.assertEqual(stats.parts_enriched, 5)
        self.assertEqual(stats.geekbench_matches, 3)
        self.assertEqual(stats.blender_matches, 2)
        self.assertEqual(stats.spec_index_scored, 2)

        cpu.refresh_from_db()
        self.assertEqual(cpu.benchmark_score, 15241.0)
        self.assertEqual(cpu.benchmarks["geekbench6"]["single_core"], 2678.0)
        self.assertEqual(cpu.benchmarks["blender_open_data"]["median_score"], 258.4)

        gpu_base.refresh_from_db()
        gpu_super.refresh_from_db()
        # Strict variant separation: RTX 4070 != RTX 4070 SUPER
        self.assertEqual(gpu_base.benchmark_score, 16850.0)
        self.assertEqual(gpu_super.benchmark_score, 20450.0)
        self.assertGreater(gpu_super.benchmark_score, gpu_base.benchmark_score)
        self.assertEqual(gpu_super.benchmarks["blender_open_data"]["median_score"], 6742.5)
        self.assertNotIn("blender_open_data", gpu_base.benchmarks)

        ssd.refresh_from_db()
        ram.refresh_from_db()
        self.assertGreater(ssd.benchmark_score, 6000.0)
        self.assertEqual(ssd.benchmarks["sources"], ["spec_index"])
        self.assertGreater(ram.benchmark_score, 3000.0)
        self.assertEqual(ram.benchmarks["sources"], ["spec_index"])
