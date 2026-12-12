"""Artprice Visual Search cards contain their own sales, outside dbEntities."""

import json
from unittest import TestCase

from .artprice_max_bid import ArtpriceAnalysisError, artprice_html_comparables
from .tests_artprice_react_store import react_store_html


def visual_page(*cards, currency="USD"):
    state = {"preferences": {"currency": currency}, "visualSearch": {}}
    return (
        '<script data-js-react-on-rails-store="artpriceStore" type="application/json">'
        f'{json.dumps(state)}</script><div class="ai-result-grid">{"".join(cards)}</div>'
    )


def visual_card(identifier, hammer="$ 100", artist="Hiroaki TAKAHASHI", image="./fuji_files/xl"):
    return f"""
      <div class="ai-result-card">
        <span class="ai-result-card__badge ai-result-card__badge--adjudication">Sale result</span>
        <a class="ai-result-card__main" href="https://www.artprice.com/visual-search/lot/{identifier}?idaisurvey=1">
          <div class="ai-result-card__image"><img src="{image}" alt="Mt..."></div>
          <div class="ai-result-card__work">Mt. Fuji &amp; village</div>
          <div class="ai-result-card__artist">{artist}</div>
        </a>
        <div class="ai-result-card__field"><span class="ai-result-card__field-label">Medium</span>
          <span class="ai-result-card__field-value">Woodcut</span></div>
        <div class="ai-result-card__field"><span class="ai-result-card__field-label">Dimensions</span>
          <span class="ai-result-card__field-value"><span>10 3/8 x 15 5/8 in</span></span></div>
        <div class="ai-result-card__field"><span class="ai-result-card__field-label">Date of sale</span>
          <span class="ai-result-card__field-value">11 Sep 2024 - 24 Sep 2024</span></div>
        <div class="ai-result-card__field"><span class="ai-result-card__field-label">Auction House</span>
          <span class="ai-result-card__field-value">Example Auctions </span></div>
        <div class="ai-result-card__price"><span class="ai-result-card__price-label">Estimate</span>
          <span class="ai-result-card__price-value"><span>$ 1,000</span> - <span>$ 1,500</span></span></div>
        <div class="ai-result-card__price"><span class="ai-result-card__price-label">Hammer price</span>
          <span class="ai-result-card__price-value bold"><span>{hammer}</span></span></div>
      </div>"""


class VisualSearchTests(TestCase):
    def test_sale_card_fields_come_from_one_lot_with_a_validated_link(self):
        image = "https://imgprivate2.artprice.com/lots/example/xl"
        card = visual_card(101, "$ 1,234.50", "First  Artist &amp; Second  Artist", image)
        currency, results = artprice_html_comparables(visual_page(card, card))
        self.assertEqual(currency, "USD")
        self.assertEqual(results, [{
            "provider_id": "101", "provider_url": "https://www.artprice.com/visual-search/lot/101",
            "artist": "First Artist & Second Artist", "title": "Mt. Fuji & village",
            "medium": "Woodcut", "size": "10 3/8 x 15 5/8 in",
            "sale_date": "24 Sep 2024", "auction_house": "Example Auctions", "lot_number": "",
            "estimate_low": "1000.00", "estimate_high": "1500.00",
            "hammer_price": "1234.50", "currency": "USD", "image_url": image,
        }])

    def test_only_positive_sold_dollar_hammers_with_real_sale_links(self):
        html = visual_page(
            visual_card(1, "Not sold"), visual_card(2, "Not listed"), visual_card(3, "€ 800"),
            visual_card(4, "$ 0"), visual_card(5, "$ 100 - $ 200"), visual_card(6, "USD 25,50"),
            visual_card(7).replace("adjudication", "marketplace"),
            visual_card(8).replace("www.artprice.com", "www.artprice.com.example.com"),
            visual_card("9/other"), visual_card(10).replace("Hammer price", "Asking price"),
            visual_card(11).replace("https://www.artprice.com", "").replace(" - <span>$ 1,500</span>", ""),
        )
        _, results = artprice_html_comparables(html)
        self.assertEqual([row["provider_id"] for row in results], ["11"])
        self.assertIsNone(results[0]["estimate_high"])
        self.assertNotIn("image_url", results[0])
        for currency in ("CAD", "EUR", None):
            with self.subTest(currency=currency), self.assertRaisesRegex(ArtpriceAnalysisError, "USD"):
                artprice_html_comparables(visual_page(visual_card(1), currency=currency))
        with self.assertRaisesRegex(ArtpriceAnalysisError, "no sold lots"):
            artprice_html_comparables(visual_page(visual_card(1, "Not listed")))
        with self.assertRaisesRegex(ArtpriceAnalysisError, "results grid"):
            artprice_html_comparables(visual_page())

    def test_regular_search_with_active_ids_does_not_import_unrelated_cards(self):
        html = react_store_html({
            "1": {"id": 1, "title": "Artist search", "price": "$ 900",
                  "saleDtStart": "14 Mar 2025", "auctioneerName": "House", "lotstatus": 1},
        }, active_lot_ids=[1]).replace('"dbEntities":', '"visualSearch": {}, "dbEntities":')
        _, results = artprice_html_comparables(html + visual_card(2))
        self.assertEqual([row["provider_id"] for row in results], ["1"])
