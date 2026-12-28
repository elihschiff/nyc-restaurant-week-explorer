"""Menu extraction rules, tested on small synthetic pages (no PDFs needed)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from menus import checks, layout, parse  # noqa: E402

NAME, DETAIL, HEAD = 0, 1, 2


class Page:
    """Builds the glyph records that fetch.py stores for a PDF page."""

    def __init__(self):
        self.y, self.chars = 40, []

    def put(self, text, x=60, y=None, font=DETAIL, size=10, spacing=0.0, centre=None):
        if y is None:
            self.y += size * 1.3
            y = self.y
        width = 0.5 * size
        if centre is not None:
            x = centre - len(text) * (width + spacing) / 2
        for letter in text:
            if letter != " ":
                self.chars.append([letter, x, y - 0.8 * size, x + 0.94 * width, y + 0.2 * size, y - 0.8 * size,
                                   y + 0.2 * size, font, 0, 255, 0, 0.0, x, x + 0.94 * width, y, 255, size])
            x += width + spacing
        return self

    def gap(self, points):
        self.y += points
        return self

    def heading(self, text):
        return self.gap(16).put(text, font=HEAD, size=15)

    def dish(self, name, detail=None):
        self.gap(9).put(name, font=NAME, size=11)
        return self.put(detail) if detail else self

    def read(self):
        page = {"width": 612, "height": 792, "chars": self.chars,
                "fonts": [["Sans-Bold", 700, 0], ["Sans-Light", 300, 0], ["Serif-Bold", 700, 0]]}
        return layout.read_page(page, None, 0)[0]


def parsed(*pages, listed=None):
    lines = [page.read() for page in pages]
    menus, problems = parse.parse_pages(lines, listed or {"dinner": [60]})
    problems += checks.review(menus, lines, [None] * len(pages), [False] * len(pages), listed or {"dinner": [60]}, len(pages))
    return menus, problems


def basic(meal="DINNER", price=60, extra=""):
    page = Page().put(f"RESTAURANT WEEK {meal} ${price}", font=HEAD, size=18)
    page.heading("APPETIZERS")
    page.dish("BEET SALAD (V)", "goat cheese, walnuts").dish("CRAB CAKE", "remoulade, lemon")
    page.heading("ENTREES")
    page.dish("STEAK FRITES" + extra, "bearnaise, watercress").dish("ROAST CHICKEN", "potato puree, jus")
    page.heading("DESSERTS")
    page.dish("TIRAMISU", "mascarpone, espresso").dish("LEMON TART", "whipped cream, berries")
    return page


def dishes(menu):
    return {item["name"]: item for section in menu["sections"] for item in section["items"]}


class LetterSpacing(unittest.TestCase):
    def test_spaced_letters_become_words(self):
        tokens, x = [], 0
        for word in ("RESTAURANT", "WEEK"):
            for letter in word:
                tokens.append((letter, x, x + 5))
                x += 9
            x += 12
        groups = layout.respace(tokens)
        self.assertEqual(["".join(tokens[i][0] for i in g) for g in groups], ["RESTAURANT", "WEEK"])

    def test_spaced_heading_on_a_page(self):
        page = Page().put("FIRST COURSE", x=60, y=60, size=12, spacing=4)
        self.assertEqual([s.text for s in page.read() if isinstance(s, layout.Segment)], ["FIRST COURSE"])

    def test_capitals_are_softened_but_not_reworded(self):
        self.assertEqual(parse.soften_caps("STEAK FRITES"), "Steak Frites")
        self.assertEqual(parse.soften_caps("SALMON AU POIVRE"), "Salmon au Poivre")
        self.assertEqual(parse.soften_caps("Mango Sorbet"), "Mango Sorbet")


class Duplicates(unittest.TestCase):
    def test_text_drawn_twice_is_read_once(self):
        page = Page().put("Grilled Salmon", x=60, y=60)
        page.put("Grilled Salmon", x=60.4, y=60.3)
        self.assertEqual([s.text for s in page.read()], ["Grilled Salmon"])

    def test_double_letters_survive(self):
        page = Page().put("Coffee Toffee Pudding", x=60, y=60)
        self.assertEqual([s.text for s in page.read()], ["Coffee Toffee Pudding"])


class Columns(unittest.TestCase):
    def side_by_side(self):
        page = Page()
        left = [("LUNCH $30", HEAD, 15), ("APPETIZERS", HEAD, 13), ("LENTIL SOUP", NAME, 11), ("cumin, lemon", DETAIL, 10), ("KALE SALAD", NAME, 11), ("apple, pecorino", DETAIL, 10),
                ("ENTREES", HEAD, 13), ("FISH TACOS", NAME, 11), ("cabbage, lime", DETAIL, 10), ("CHEESEBURGER", NAME, 11), ("fries, pickles", DETAIL, 10)]
        right = [("DINNER $60", HEAD, 15), ("APPETIZERS", HEAD, 13), ("CRAB CAKE", NAME, 11), ("remoulade, dill", DETAIL, 10), ("BEET SALAD", NAME, 11), ("walnuts, chevre", DETAIL, 10),
                 ("ENTREES", HEAD, 13), ("SHORT RIB", NAME, 11), ("polenta, jus", DETAIL, 10), ("SEA BASS", NAME, 11), ("fennel, orange", DETAIL, 10)]
        y = 60
        for (a, font, size), (b, _, _) in zip(left, right):
            y += 14 if font == DETAIL else 34 if font == HEAD else 22
            page.put(a, x=50, y=y, font=font, size=size).put(b, x=340, y=y, font=font, size=size)
        return page

    def test_lunch_and_dinner_columns_stay_apart(self):
        menus, problems = parsed(self.side_by_side(), listed={"lunch": [30], "dinner": [60]})
        self.assertEqual([(m["meal"], m["price"]) for m in menus], [("lunch", 30), ("dinner", 60)])
        self.assertEqual(list(dishes(menus[0])), ["Lentil Soup", "Kale Salad", "Fish Tacos", "Cheeseburger"])
        self.assertEqual(dishes(menus[1])["Short Rib"]["description"], "polenta, jus")
        self.assertEqual(problems, [])

    def line(self, text, x, y, font=DETAIL, flow=None):
        words = layout.Word(text, x, x + 5 * len(text), y, 10, (font, 10, 0, False))
        segment = layout.Segment([words])
        segment.flow = flow
        return parse.Line(segment, lambda word: word.style[0])

    def test_description_goes_to_the_dish_above_it(self):
        salmon, chicken = self.line("FAROE SALMON", 50, 100, NAME, 1), self.line("CHICKEN PARM", 250, 100, NAME, 2)
        risotto, sauce = self.line("mushroom risotto", 45, 113, flow=3), self.line("vodka sauce", 255, 113, flow=4)
        items = [{"name": "FAROE SALMON", "description": [], "lines": [salmon], "last": salmon},
                 {"name": "CHICKEN PARM", "description": [risotto.text, sauce.text], "lines": [chicken, risotto, sauce], "last": sauce}]
        self.assertEqual(parse.follow_columns(items), [])
        self.assertEqual([i["description"] for i in items], [["mushroom risotto"], ["vodka sauce"]])

    def test_line_under_two_dishes_is_reported(self):
        a, b = self.line("SALMON", 50, 100, NAME, 1), self.line("CHICKEN", 150, 100, NAME, 2)
        wide = self.line("mushroom risotto and vodka", 50, 113, flow=3)
        items = [{"name": "SALMON", "description": [], "lines": [a], "last": a},
                 {"name": "CHICKEN", "description": [wide.text], "lines": [b, wide], "last": wide}]
        self.assertTrue(parse.follow_columns(items))


class Supplements(unittest.TestCase):
    def test_printed_forms(self):
        for text, amount in (("Steak Frites +10", 10), ("Steak Frites (+$10)", 10), ("Steak Frites ($10 supplement)", 10),
                             ("Steak Frites $10 up charge", 10), ("Steak Frites (additional $14)", 14), ("Steak Frites supp. $7.50", 7.5)):
            with self.subTest(text):
                self.assertEqual(parse.take_supplement(text), ("Steak Frites", amount, False))

    def test_things_that_are_not_supplements(self):
        for text in ("Oysters (4)", "8 oz Filet Mignon", "Pasta, add shrimp +$8", "Salad (chicken +$6)"):
            with self.subTest(text):
                self.assertEqual(parse.take_supplement(text)[:2], (text, None))

    def test_supplement_lands_on_its_dish(self):
        menus, problems = parsed(basic(extra=" +12"))
        self.assertEqual(problems, [])
        self.assertEqual({n: i["supplement"] for n, i in dishes(menus[0]).items() if i["supplement"]}, {"Steak Frites": 12})

    def test_optional_extra_is_not_the_dish_price(self):
        for extra in ("+4 white meat", "Smoked Bacon +$2"):
            with self.subTest(extra):
                item = {"name": "Yardbird", "description": ["garlic mash, collards", extra]}
                clean = parse.finish_item(item, parse.codes_for([]), [], "Mains")
                self.assertIsNone(clean["supplement"])
                self.assertIn(extra, clean["description"])

    def test_lost_supplement_is_reported(self):
        page = basic(extra=" +12")
        lines = [page.read()]
        menus, _ = parse.parse_pages(lines, {"dinner": [60]})
        dishes(menus[0])["Steak Frites"]["supplement"] = None
        self.assertTrue(any("supplement not kept" in p for p in checks.review(menus, lines, [None], [False], {"dinner": [60]}, 1)))


class Sections(unittest.TestCase):
    def test_menu_structure(self):
        menus, problems = parsed(basic())
        self.assertEqual(problems, [])
        self.assertEqual([(m["title"], m["meal"], m["price"]) for m in menus], [("Dinner", "dinner", 60)])
        self.assertEqual([s["title"] for s in menus[0]["sections"]], ["Appetizers", "Entrees", "Desserts"])
        salad = dishes(menus[0])["Beet Salad"]
        self.assertEqual((salad["description"], salad["tags"]), ("goat cheese, walnuts", ["V"]))

    def test_two_pages_two_menus(self):
        menus, problems = parsed(basic("LUNCH", 30), basic("DINNER", 60), listed={"lunch": [30], "dinner": [60]})
        self.assertEqual(problems, [])
        self.assertEqual([(m["meal"], m["price"]) for m in menus], [("lunch", 30), ("dinner", 60)])

    def test_heading_words(self):
        heading = parse.vocab.heading
        for text in ("APPETIZERS", "First Course (choice of one)", "Plats Principaux", "Especialidades", "Appetizers a choice of:"):
            self.assertEqual(heading(text), "strong", text)
        for text in ("Chocolate Mousse", "Beet Salad", "choice of appetizer, main and dessert"):
            self.assertNotEqual(heading(text), "strong", text)

    def test_fine_print_is_not_a_dish_but_nut_warnings_stay(self):
        self.assertTrue(parse.vocab.legal("Consuming raw or undercooked meats may increase your risk"))
        self.assertFalse(parse.vocab.legal("chicken biryani, cashew korma (gf, contains nuts)"))

    def test_left_out_dish_is_reported(self):
        lines = [basic().read()]
        menus, _ = parse.parse_pages(lines, {"dinner": [60]})
        menus[0]["sections"][1]["items"].pop()
        self.assertTrue(any("text left out" in p for p in checks.review(menus, lines, [None], [False], {"dinner": [60]}, 1)))

    def test_meal_word_in_a_dish_does_not_start_a_menu(self):
        page = Page().put("RESTAURANT WEEK LUNCH $30", font=HEAD, size=18)
        page.heading("APPETIZERS").dish("LOBSTER SOUP", "cream, chives").dish("KALE SALAD", "apple, pecorino")
        page.heading("ENTREES").dish("SUSHI PLATTER", "tuna, salmon").dish("TERIYAKI LUNCH SPECIAL", "chicken, salmon, shrimp")
        menus, _ = parsed(page, listed={"lunch": [30]})
        self.assertEqual(len(menus), 1)
        self.assertEqual(dishes(menus[0])["Teriyaki Lunch Special"]["description"], "chicken, salmon, shrimp")

    def test_words_run_together_are_reported(self):
        lines = [basic().read()]
        menus, _ = parse.parse_pages(lines, {"dinner": [60]})
        dishes(menus[0])["Crab Cake"]["description"] = "softshellcrabwithavocadomayo"
        self.assertTrue(any("run together" in p for p in checks.review(menus, lines, [None], [False], {"dinner": [60]}, 1)))

    def test_not_a_menu(self):
        self.assertTrue(checks.not_a_menu("Google Maps\nDrive 12 miles\nMerge onto the highway"))
        self.assertFalse(checks.not_a_menu("the entire table is required to do the same"))


if __name__ == "__main__":
    unittest.main()
