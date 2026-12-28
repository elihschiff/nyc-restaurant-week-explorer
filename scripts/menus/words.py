"""Vocabulary and small text rules shared by the layout and menu steps."""
import re
import unicodedata

STRONG = set("""appetizer appetizers appetiser appetisers apps app starter starters entree entrees entres main mains dessert
desserts desert deserts antipasti antipasto antipasta primi primo secondi secondo dolci dolce contorni contorno piatti piatto hors
doeuvres doeuvre oeuvres principaux principal principales fuertes postre postres entradas entrada mezze meze mezedes orektika tapas
starting appetizing sweets afters insalate zuppe amuse digestif orekti kyrios epidorpio glyka segundos primeros aperitivos
especialidades acompanamientos accompaniments accompaniment accompanied sides toppings enhancements starts platos principali welcome""".split())
# Section names that are also ordinary dish words: need matching style to count.
WEAK = set("""salad salads soup soups insalata zuppa pasta pastas seafood sweet sweets cheese side sushi sashimi maki rolls roll nigiri raw
bar small plates plate bun buns pastry large big hot cold vegetables vegetable meat meats fish noodles noodle rice sandwiches sandwich burgers eggs
pizza pizze pizzas tacos dumplings bread dinner lunch brunch entrees dip dips land sea garden grill skewers handhelds drinks drink
beverage beverages wine wines cocktail cocktails sake beer coffee tea pairing pairings choice share snacks bites premium optional
add ons on addons mimosa mimosas bellini mocktail mocktails additions special specials signature chef chefs protein proteins plat plats platters bowls soupe salades salade
poisson viandes carne pesce from red white pudding puddings finish middle begin""".split())
FILLER = set("""course courses of your the to for our a an and or e y et de di da du la le les los las al with by choose choice select
pick one two three four any 1 2 3 4 please i ii iii iv no prix fixe house each per person table selection selections menu""".split())
ORDINAL = r"(?:first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th|sweet|final|main|dessert|appetizer|starter|savory)"
DRINK = re.compile(r"\b(wines?|cocktails?|sake|beers?|beverages?|drinks?|pairings?|sangria|martinis?|spritz(?:es)?|mocktails?|mimosas?|bellinis?|by the (?:glass|bottle)|bottles?|champagne|happy hour)\b", re.I)

PRICE = r"\$?\s?\d{1,3}(?:\.\d{1,2})?"
CHOICE = re.compile(
    r"^\W*(?:(?:please|kindly)\s+)*(?:(?:choose|select|pick|choice|choices|selection|your choice|guest'?s?'? choice|includes)\b\W*(?:of\b\W*)?(?:any\b\W*|your\b\W*)?"
    r"(?:(?:one|two|three|1|2|3|a|an|each|item|items|per person|per guest|of the following|from (?:each|the following)|(?:one|1) \(1\)|\(?1\)?|\(one\)|\(two\)|dish|option|options|course|section|below|or|and|of|the|for the table|following|appetizers?|starters?|entr[ée]es?|mains?|desserts?|sides?)\b\W*)*"
    r"|(?:one|two|1|2)\W+(?:choice|selection|per person|of the following|of each)\b.{0,20})$", re.I)


def fold(text):
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower().replace("’", "'").replace("œ", "oe").replace("ı", "i")


def squash(text):
    return re.sub(r"[\W_]", "", fold(text))


def latin_only(text):
    """Drop CJK so a bilingual heading can be matched on its English half."""
    return re.sub(r"[\u1100-\u11ff\u2e80-\u9fff\uac00-\ud7af\uff00-\uffef]+", " ", text)


SUPPLEMENT_PIECE = re.compile(r"[\[(]?\s*(?:\+\s?\$?\s?\d{1,3}(?:\.\d\d)?|\$\d{1,3}(?:\.\d\d)?(?:\s*(?:supp?\w*\.?|per person|pp|additional|extra))?)\s*(?:supp?\w*\.?|per person|pp|additional|extra)?\s*[\])]?", re.I)


def heading_core(text):
    """The heading words of a line with choices, prices and ornament removed."""
    body = latin_only(text)
    body = re.sub(r"\((?:[^)]*)\)", " ", body)
    body = re.sub(r"[\[|{/~—–•·*:]+|-{1,}(?=\s|$)|(?<=\s)-+|[\]}|]", " ", body)
    body = SUPPLEMENT_PIECE.sub(" ", body)
    body = re.sub(r"^\W*(?:(?:please|kindly)\s+)?(?:choice|choose|select|pick) (?:of |your |an? |one )+(?=\w)", " ", body, flags=re.I)
    body = re.sub(r"\b(?:please\s+)?(?:choose|select|pick|choice of|choice)\s+(?:of\s+)?(?:any\s+)?(?:one|two|three|1|2|3)\b(?:\s+(?:each|per person|of the following|item|dish|option))?", " ", body, flags=re.I)
    return re.sub(r"\s+", " ", body).strip(" .,'\"_=")


def heading(text, styled=False):
    """'strong', 'weak' or None. Weak names need the heading style to count."""
    if len(text) > 90:
        return None
    if len(text) < 60 and re.search(r"\b(?:choice|choose|select|pick)\b.{0,12}\b(?:appetizer|starter|entr[ée]e|main|dessert|side)s?(?: course)?\W*$", text, re.I) and not re.search(r"\bper\b|,|\band\b", text):
        return "strong"
    if len({rank(part) for part in re.split(r",|&|\band\b", text) if rank(part)}) >= 2 and re.search(r",|choice|choose|select", text, re.I):
        return None  # "choice of app, main, dessert"
    core = heading_core(text)
    plain = re.sub(r"['’]", "", fold(core))
    plain = re.sub(r"^([1-4]) (st|nd|rd|th)\b", r"\1\2", plain)
    plain = re.sub(r"^(?:[il1]st|1[°o])(?= )", "1st", plain).replace("2°", "2nd").replace("3°", "3rd")
    tokens = re.findall(r"[a-z0-9]+", plain)
    if len(tokens) > 1 and tokens[-1] == "a":
        tokens.pop()  # "Appetizers a choice of"
        plain = " ".join(tokens)
    if not tokens or len(tokens) > 7:
        return None
    if text.rstrip().endswith(",") or len(re.findall(r"\b(?:one|1|two|2)\b", fold(text))) >= 2 and len({rank(t) for t in tokens if rank(t)}) >= 2:
        return None
    if re.fullmatch(rf"(?:the |your )?{ORDINAL}(?: course)?s?|course (?:one|two|three|four|1|2|3|4|i{{1,3}}|iv)|(?:one|two|three) course", plain) and ("course" in plain or plain.strip() not in ("sweet", "final", "savory")):
        if re.fullmatch(r"(?:first|second|third|fourth|1st|2nd|3rd|4th)", plain) and len(text) > 14:
            return None
        return "strong"
    if re.fullmatch(r"to (?:start|begin|finish|share|follow)|for the table|small plates|large plates|raw bar|le menu|dim sum|something sweet|pour commencer|pour finir|(?:para|por) empezar|platos? fuertes?|per iniziare|para compartir|on the side|(?:restaurant week )?add[- ]?ons?|(?:add|elevate|enhance|complete) (?:a|an|your|the) \w+(?: \w+)?", plain):
        return "strong"
    strong = [t for t in tokens if t in STRONG]
    rest = [t for t in tokens if t not in STRONG and t not in FILLER and not re.fullmatch(ORDINAL, t)]
    if strong and not rest:
        if tokens == ["dolce"] or tokens == ["app"] or not any(t in STRONG for t in tokens):
            return "weak"
        return "strong"
    if strong and all(t in WEAK for t in rest):
        return "strong"
    if all(t in WEAK or t in FILLER for t in tokens) and any(t in WEAK for t in tokens):
        return "weak"
    return None


RANKS = (
    (1, r"appeti[zs]|starter|antipast|first|1st|primer|entrada|mez[ze]|orekti|hors|soup|salad|to start|to begin|course (one|1|i)\b|small|insalat|zupp|raw|tapas|\bapps?\b|aperitiv"),
    (4, r"dessert|desert|dolc|postre|sweet|third|3rd|to finish|course (three|3|iii)|pudding|glyka|epidorp"),
    (3, r"side|contorn|accompan|topping|enhance|add"),
    (2, r"entr[e]e|main|second|2nd|secondi|piatti|principa|fuerte|course (two|2|ii)|segundo|plats?\b|primi|large|pasta"),
)


def rank(title):
    plain = fold(title)
    for value, pattern in RANKS:
        if re.search(pattern, plain):
            return value
    return 0


def instruction(text):
    return len(text) < 110 and bool(CHOICE.match(latin_only(text).strip(" -–—|~*:·•/.")))


def separator(text):
    plain = fold(latin_only(text)).strip(" .-–—~*_/|()•·=:+")
    return not re.search(r"[a-z0-9]", plain) and not re.search(r"\w", text) or plain in ("or", "o", "ou") and len(text) < 12


def is_marker(text):
    return bool(re.fullmatch(r"[-–—•·*▪◦●○■□►]+|\(?[0-9A-H][.)]", text.strip()))


def is_price_only(text):
    return bool(re.fullmatch(rf"[\[(]?\s*\+?\s*{PRICE}\s*[.)\]]?(?:\s*/\s*{PRICE})?(?:\s*(?:supp?\w*\.?|pp|extra)\)?)?", text.strip(), re.I))


MEAL = re.compile(r"\b(lunch|dinner|brunch|breakfast|almuerzo|cena|pranzo|d[ée]jeuner|d[îi]ner)\b", re.I)


def meals(text):
    found = []
    for word in MEAL.findall(text):
        name = {"almuerzo": "lunch", "pranzo": "lunch", "dejeuner": "lunch", "cena": "dinner", "diner": "dinner"}.get(fold(word), fold(word))
        if name not in found:
            found.append(name)
    return found


LEGAL = re.compile(
    r"consum(?:ing|ption)|under\s?cooked|food\s?borne|illness|allerg|gratuit|\btax(?:es)?\b|not included|service (?:charge|fee)|health department|"
    r"dietary (?:restriction|need|requirement)|please (?:inform|alert|notify|note|let|ask|advise)|inform your|substitution|modification|credit card|cash (?:only|discount)|"
    r"cannot be combined|not (?:be )?valid|no sharing|cannot be shared|must be ordered|entire table|whole table|whole party|parties of|party of|surcharge|"
    r"subject to change|while supplies|no split|not? take ?out|dine[- ]in only|processing fee|gluten free certified|certified kitchen|we offer gluten|not intended for|convenience fee|per table|raw or|cooked to order|may contain|before placing|"
    r"available (?:upon|only|from|mon|sun|for|during|daily|every|all|at)|(?:lunch|dinner|brunch|kitchen|opening) hours?\b|\bhours\s*:|time limit|seating limit|reservation|restaurant week (?:is|runs|menu is|prix)|sponsor|"
    r"contains? (?:raw|nuts|alcohol)|prices? (?:do|does|exclude)|scan (?:to|for|the)\b|any other offer|happy hour special|may change|visit our|bon app[ée]tit|thank you for|cuisine by|you['’]re in the hands|excluding|excludes|does not include|served raw|increase your risk|\bwi-?fi\b|follow us|hosted by|for reservations|to reserve", re.I)


def legal(text):
    """Fine print, but not a dish line that ends in "(gf, contains nuts)"."""
    return LEGAL.search(re.sub(r"\([^()]*\bcontains?\b[^()]*\)?\W*$", " ", text))


CONTACT = re.compile(
    r"(?:\b(?:executive|head|pastry|corporate) chef\b(?!['’]s)|\bchef de cuisine\b|general manager\b|\bchef\s*[:|]|^\W*chef\s+(?!(?:.*\s)?(?:special|dessert|salad|soup|selection|choice|cut|sampler|roll|platter|tasting)s?\b)(?-i:[A-Z][\w.'’-]+(?:\s+[A-Z][\w.'’-]+){1,3})\W*$|https?:|www\.|\.com\b|\.nyc\b|@\w|#\w{4,}|\(?\b\d{3}\)?[-. ]\s?\d{3}[-. ]\d{4}\b|\bN\.?Y\.?C?\.?,? (?:NY )?1\d{4}\b|new york,? (?:ny|n\.y\.)|\bny,? 1\d{4}|"
    r"\b\d{1,4} (?:east|west|e\.?|w\.?|n\.?|s\.?)? ?\d{1,3}(?:st|nd|rd|th) (?:st|street|ave)|\b\d{1,4} [\w.' ]{2,24}(?:street|avenue|broadway|blvd|boulevard|\bave\b|\bst\b)\.?(?:,|$| ))", re.I)
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|jul(?:y)?|aug(?:ust)?|sept?(?:ember)?)"
DATES = re.compile(rf"\b{MONTH}\.?\s?\d{{1,2}}|\b\d{{1,2}}(?:st|nd|rd|th)?\s?{MONTH}\b|\b(?:mon|tues?|wed(?:nes)?|thurs?|fri|satur|sun)(?:day)?s?\b\s*(?:[-–—&,]|to|through|thru|only|$)|\d{{1,2}}(?::\d\d)?\s?(?:am|pm)\b|\b(?:winter|summer|fall|spring)\s+(?:20)?2\d\b|\b202\d\b|\bweek\s?\d", re.I)
WEEK = re.compile(r"restaurant\s*week|\bprix[- ]?fixe?\b|\bpre[- ]?fix(?:e)?\b|\b(?:two|three|four|2|3|4)[- ]?courses?\b|\bper (?:person|guest)\b|^\W*nycrw\b|\btasting menu\b|\bset menu\b", re.I)
CERTAIN = re.compile(r"cost of processing|credit card payments|\btax(?:es)?\b|gratuit|consuming|allerg|under\s?cooked|food\s?borne", re.I)
OFFER = re.compile(r"^\W*(?:(?:optional |add )?(?:non[- ]?alcoh?\w*|wine|beverage|sake|cocktail|drink|beer|tea) pairings?\b|pair (?:with|w\.?/?|it)\b|would you like|(?:all|any) .{3,40}\b(?:can|may) be\b|add (?:a |your )?(?:wine|glass|bottle|sake|side)|complete your|enhance your|elevate your)", re.I)
LEGEND = re.compile(r"^\W*spice (?:level|key)s?\b|\((?:v|vg|ve|pb|gf|df|n|nf)\)\s*(?:plant|vegetarian|vegan|gluten|dairy|contains?|nut)|(?:^|[\s(|•*,/])(?:v|vg|vgn|vv|ve|gf|g|df|n|d|p|sf|nf|agf|k|s|vo|gfo|\*|\+|◊|¤|✿)\)?\s*[=:–—-]\s*(?:vegetarian|vegan|gluten|dairy|contains?|nuts?|pescatarian|available|shellfish|kosher|spicy|can be)|^\W*(?:gluten[- ]free|vegetarian|vegan|spicy)(?:\W+(?:gluten[- ]free|vegetarian|vegan|spicy|dairy[- ]free|contains nuts|option))*\W*$", re.I)
