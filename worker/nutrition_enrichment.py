"""Deterministic nutritional enrichment, LEGO culinary taxonomy, clinical flags, and health score."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from worker.protein_quality import split_ingredients


def _norm(text: str | None) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(text))
    ascii_str = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_str).strip().lower()


# ---------------------------------------------------------------------------
# 1. Extra micronutrients extraction from nutrition_facts.raw_table
# ---------------------------------------------------------------------------

_NUM_OCR_RE = re.compile(r"\d+(?:\s*[.,]\s*\d+)?")


def _parse_ocr_number(token: str) -> float | None:
    cleaned = re.sub(r"\s*([.,])\s*", ".", token.strip())
    # Handle OCR noise like "0., 1" -> "0.1"
    cleaned = re.sub(r"\.+", ".", cleaned)
    try:
        return float(cleaned)
    except ValueError:
        return None


@dataclass(frozen=True)
class ExtraNutrients:
    fiber_g_per_100: float | None = None
    trans_fat_g_per_100: float | None = None
    cholesterol_mg_per_100: float | None = None


def _extract_first_row_value(row_text: str) -> float | None:
    """Extract the first numeric value after the nutrient label (the per-100 column)."""
    parts = [p.strip() for p in row_text.split("|")]
    if len(parts) >= 2:
        for cell in parts[1:]:
            m = _NUM_OCR_RE.search(cell)
            if m:
                return _parse_ocr_number(m.group(0))
        return None
    # Fallback without pipe separator (colon or whitespace after label)
    m = _NUM_OCR_RE.search(row_text)
    if m:
        return _parse_ocr_number(m.group(0))
    return None


def extract_extra_nutrients_from_raw_table(
    raw_table: dict[str, Any] | None,
) -> ExtraNutrients:
    """Extract fiber_g_per_100, trans_fat_g_per_100, and cholesterol_mg_per_100 from raw_table."""
    if not isinstance(raw_table, dict):
        return ExtraNutrients()

    fiber: float | None = None
    trans_fat: float | None = None
    cholesterol: float | None = None

    # Direct keys if already structured
    for k in ("fiber_g_per_100", "fibra_g_per_100"):
        if raw_table.get(k) is not None:
            try:
                fiber = float(raw_table[k])
            except (TypeError, ValueError):
                pass
    for k in ("trans_fat_g_per_100", "grasas_trans_g_per_100"):
        if raw_table.get(k) is not None:
            try:
                trans_fat = float(raw_table[k])
            except (TypeError, ValueError):
                pass
    for k in ("cholesterol_mg_per_100", "colesterol_mg_per_100"):
        if raw_table.get(k) is not None:
            try:
                cholesterol = float(raw_table[k])
            except (TypeError, ValueError):
                pass

    raw_rows = raw_table.get("raw_rows")
    if isinstance(raw_rows, list):
        for raw_row in raw_rows:
            if not isinstance(raw_row, str):
                continue
            row_norm = _norm(raw_row)
            label_part = row_norm.split("|", 1)[0]

            if fiber is None and "fibra" in label_part:
                if "soluble" not in label_part and "insoluble" not in label_part:
                    val = _extract_first_row_value(raw_row)
                    if val is not None and 0.0 <= val <= 100.0:
                        fiber = round(val, 2)

            if trans_fat is None and "trans" in label_part and ("grasa" in label_part or "acido" in label_part or label_part.strip().startswith("trans")):
                val = _extract_first_row_value(raw_row)
                if val is not None and 0.0 <= val <= 100.0:
                    trans_fat = round(val, 2)

            if cholesterol is None and "colesterol" in label_part:
                val = _extract_first_row_value(raw_row)
                if val is not None and 0.0 <= val <= 3000.0:
                    cholesterol = round(val, 2)

    return ExtraNutrients(
        fiber_g_per_100=fiber,
        trans_fat_g_per_100=trans_fat,
        cholesterol_mg_per_100=cholesterol,
    )


# ---------------------------------------------------------------------------
# 2. Canonical LEGO vocabulary (~40 connectors)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LegoSpec:
    flavor_profile: str  # 'salado' | 'dulce' | 'neutro'
    meal_occasions: tuple[str, ...]
    culinary_roles: tuple[str, ...]


LEGO_VOCABULARY: dict[str, LegoSpec] = {
    # Proteínas animales
    "pechuga_pollo": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "pollo_otro": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "pavo_magro": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "vacuno_magro": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "cerdo_magro": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "pescado_blanco": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "salmon": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina", "grasa_saludable")),
    "atun_agua": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "atun_aceite": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "jurel": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina", "grasa_saludable")),
    "mariscos": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "huevo": LegoSpec("neutro", ("desayuno", "almuerzo", "once_cena"), ("proteina",)),
    # Proteínas vegetales y legumbres
    "lentejas": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina", "carbohidrato")),
    "garbanzos": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina", "carbohidrato")),
    "porotos": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina", "carbohidrato")),
    "arvejas_secas": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina", "carbohidrato")),
    "tofu": LegoSpec("neutro", ("almuerzo", "once_cena"), ("proteina",)),
    "soya_texturizada": LegoSpec("salado", ("almuerzo", "once_cena"), ("proteina",)),
    "edamame": LegoSpec("salado", ("almuerzo", "colacion", "once_cena"), ("proteina", "fibra_vegetal")),
    # Lácteos y quesos
    "leche_descremada": LegoSpec("neutro", ("desayuno", "colacion", "once_cena"), ("lacteo", "proteina")),
    "leche_semidescremada": LegoSpec("neutro", ("desayuno", "colacion", "once_cena"), ("lacteo", "proteina")),
    "leche_entera": LegoSpec("neutro", ("desayuno", "once_cena"), ("lacteo", "proteina")),
    "bebida_vegetal_sin_azucar": LegoSpec("neutro", ("desayuno", "colacion", "once_cena"), ("lacteo",)),
    "yogur_griego_natural": LegoSpec("neutro", ("desayuno", "colacion", "once_cena"), ("lacteo", "proteina")),
    "yogur_proteico_natural": LegoSpec("neutro", ("desayuno", "colacion", "once_cena"), ("lacteo", "proteina")),
    "yogur_natural": LegoSpec("neutro", ("desayuno", "colacion", "once_cena"), ("lacteo",)),
    "ricotta": LegoSpec("neutro", ("desayuno", "colacion", "once_cena"), ("lacteo", "proteina")),
    "quesillo": LegoSpec("neutro", ("desayuno", "once_cena"), ("lacteo", "proteina")),
    "queso_fresco": LegoSpec("salado", ("desayuno", "once_cena"), ("lacteo", "proteina")),
    "queso_maduro": LegoSpec("salado", ("desayuno", "once_cena"), ("lacteo",)),
    "fiambre_embutido": LegoSpec("salado", ("desayuno", "once_cena"), ("proteina",)),
    # Panes, cereales y carbohidratos base
    "avena": LegoSpec("neutro", ("desayuno", "colacion", "once_cena"), ("carbohidrato",)),
    "pan_integral": LegoSpec("neutro", ("desayuno", "once_cena"), ("carbohidrato",)),
    "pan_pita": LegoSpec("neutro", ("desayuno", "once_cena"), ("carbohidrato",)),
    "pan_molde": LegoSpec("neutro", ("desayuno", "once_cena"), ("carbohidrato",)),
    "tortilla_wrap": LegoSpec("neutro", ("almuerzo", "once_cena"), ("carbohidrato",)),
    "arroz_integral": LegoSpec("neutro", ("almuerzo", "once_cena"), ("carbohidrato",)),
    "arroz": LegoSpec("neutro", ("almuerzo", "once_cena"), ("carbohidrato",)),
    "fideos": LegoSpec("neutro", ("almuerzo", "once_cena"), ("carbohidrato",)),
    "quinoa": LegoSpec("neutro", ("almuerzo", "once_cena"), ("carbohidrato", "proteina")),
    "papa": LegoSpec("neutro", ("almuerzo", "once_cena"), ("carbohidrato",)),
    # Verduras, frutas y grasas saludables
    "brocoli": LegoSpec("salado", ("almuerzo", "once_cena"), ("fibra_vegetal",)),
    "espinaca": LegoSpec("salado", ("desayuno", "almuerzo", "once_cena"), ("fibra_vegetal",)),
    "porotos_verdes": LegoSpec("salado", ("almuerzo", "once_cena"), ("fibra_vegetal",)),
    "ensalada_mixta": LegoSpec("salado", ("almuerzo", "once_cena"), ("fibra_vegetal",)),
    "verdura_congelada": LegoSpec("salado", ("almuerzo", "once_cena"), ("fibra_vegetal",)),
    "tomate": LegoSpec("salado", ("desayuno", "almuerzo", "once_cena"), ("fibra_vegetal",)),
    "palta": LegoSpec("neutro", ("desayuno", "almuerzo", "once_cena"), ("grasa_saludable",)),
    "fruta_fresca": LegoSpec("dulce", ("desayuno", "colacion", "once_cena"), ("fibra_vegetal", "carbohidrato")),
    "frutos_rojos": LegoSpec("dulce", ("desayuno", "colacion"), ("fibra_vegetal",)),
    "semillas": LegoSpec("neutro", ("desayuno", "colacion", "almuerzo"), ("grasa_saludable",)),
    "frutos_secos_naturales": LegoSpec("neutro", ("desayuno", "colacion"), ("grasa_saludable",)),
    "mantequilla_mani": LegoSpec("neutro", ("desayuno", "colacion"), ("grasa_saludable", "proteina")),
    "aceite_oliva": LegoSpec("salado", ("almuerzo", "once_cena"), ("grasa_saludable",)),
    "proteina_polvo": LegoSpec("dulce", ("desayuno", "colacion"), ("proteina",)),
}


# ---------------------------------------------------------------------------
# 3. Allergen & Diet Flag Helpers
# ---------------------------------------------------------------------------

_GLUTEN_FREE_RE = re.compile(r"\b(?:sin\s+gluten|libre\s+de\s+gluten|gluten\s*free)\b")
_LACTOSE_FREE_RE = re.compile(r"\b(?:sin\s+lactosa|libre\s+de\s+lactosa|deslactosad\w*|lactose\s*free)\b")

_ADDED_SUGAR_ING_PATTERNS = (
    "azucar",
    "sacarosa",
    "jarabe de maiz",
    "jarabe de glucosa",
    "jarabe de fructosa",
    "jarabe de azucar",
    "maltodextrina",
    "dextrosa",
    "azucar invertido",
    "miel de cana",
    "fructosa",
)

_ULTRA_PROCESSED_MARKERS = (
    "jarabe de maiz",
    "glutamato monosodico",
    "nitrito de sodio",
    "nitrato de sodio",
    "benzoato de sodio",
    "sorbato de potasio",
    "colorante",
    "tartrazina",
    "amarillo crepusculo",
    "rojo allura",
    "carragenina",
    "goma xantan",
    "polifosfato",
    "tripolifosfato",
    "acesulfamo",
    "aspartamo",
    "sucralosa",
    "saborizante artificial",
    "aromatizante artificial",
    "grasa vegetal hidrogenada",
    "aceite de palma",
)

_AGED_CHEESE_OR_DELI_RE = re.compile(
    r"\b("
    r"parmesano|edam|gauda|gouda|mantecoso|chanco|cheddar|roquefort|azul|brie|"
    r"camembert|provolone|emmental|gruyere|regianito|reggianito|pecorino|"
    r"rallado|laminado|fundido|untable|cabra|"
    r"jamon|salame|salami|pepperoni|mortadela|tocino|pate|vienesa|salchicha|"
    r"longaniza|chorizo|prieta|cecina|lomo\s+kassler|pastrami|prosciutto|serrano"
    r")\b"
)

_NO_SALT_ADDED_RE = re.compile(r"\b(?:sin\s+sal|0%?\s*sal|bajo\s+en\s+sodio|libre\s+de\s+sodio)\b")


def detect_allergens(
    name: str | None,
    ingredients: str | None,
    category_slug: str | None = None,
) -> list[str]:
    """Deterministically detect major allergens while respecting explicit free-from claims."""
    name_n = _norm(name)
    ing_n = _norm(ingredients)
    combined = f"{name_n} {ing_n}".strip()
    found: set[str] = set()

    # Gluten
    if not _GLUTEN_FREE_RE.search(name_n):
        if re.search(r"\b(trigo|gluten|cebada|centeno|semola|harina\s+de\s+trigo|malta\s+de\s+cebada)\b", combined):
            found.add("gluten")

    # Lactosa / Lácteos
    is_lactose_free = bool(_LACTOSE_FREE_RE.search(name_n) or _LACTOSE_FREE_RE.search(ing_n))
    if not is_lactose_free:
        if re.search(r"\b(leche|lactosa|suero\s+de\s+leche|queso|quesillo|ricotta|yogur|yogurt|crema\s+de\s+leche|mantequilla|caseina|caseinato)\b", combined):
            if "bebida vegetal" not in name_n and "leche de almendra" not in name_n and "leche de soya" not in name_n and "leche de coco" not in name_n and "leche de avena" not in name_n:
                found.add("lactosa")

    # Huevo
    if re.search(r"\b(huevo|huevos|clara\s+de\s+huevo|yema\s+de\s+huevo|albumina\s+de\s+huevo|ovoalbumina)\b", combined):
        found.add("huevo")

    # Pescado
    if re.search(r"\b(pescado|atun|salmon|jurel|merluza|reineta|congrio|sardina|anchoveta|trucha|bacalao|tilapia)\b", combined):
        found.add("pescado")

    # Mariscos
    if re.search(r"\b(marisco|camaron|langostino|langosta|jaiba|centolla|chorito|mejillon|almeja|ostion|pulpo|calamar|loco)\b", combined):
        found.add("mariscos")

    # Soya
    if re.search(r"\b(soya|soja|lecitina\s+de\s+soya|tofu|edamame)\b", combined):
        found.add("soya")

    # Maní
    if re.search(r"\b(mani|cacahuate|cacahuete)\b", combined):
        found.add("mani")

    # Frutos secos
    if re.search(r"\b(almendra|nuez|nueces|avellana|pistacho|castana|anacardo|caju|pecana|macadamia|frutos\s+secos)\b", combined):
        found.add("frutos_secos")

    return sorted(found)


# ---------------------------------------------------------------------------
# 4. LEGO Ingredient Classification (Safe-by-Default)
# ---------------------------------------------------------------------------

_GLOBAL_EXCLUDES_RE = re.compile(
    r"\b("
    r"levadura|gato|gatito|perro|cachorro|mascota|churu|alimento\s+para\s+perro|"
    r"galleta|alfajor|chocolate|bombon|caramelo|gomita|chicle|helado|paleta|"
    r"torta|queque|kuchen|brownie|muffin|donut|dona|berlines|churro|postre|flan|"
    r"budin|mousse|gelatina|manjar|mermelada|dulce\s+de\s+leche|nutella|mantecol|compota|"
    r"barra\s+de|barrita|barra\b|cereal\s+bar|granola\s+bar|"
    r"papas\s+fritas|ramitas|suflito|doritos|cheetos|nachos|popcorn|cabritas|"
    r"salsa\s+de|ketchup|mostaza|mayonesa|aderezo|vinagreta|caldo\s+de|caluga|"
    r"sazonador|condimento|ali[nñ]o|sopa\s+instantanea|crema\s+instantanea|ramen|"
    r"pizza|empanada|lasagna|lasana|canelones|ravioles|sorrentinos|noquis|"
    r"nugget|hamburguesa|croqueta|milanesa|apanado|rebozado|langosta|caviar|"
    r"bebida\s+gaseosa|energetica|cerveza|vino|pisco|ron|whisky|vodka|licor|"
    r"jugo\s+en\s+polvo|nectar|refresco|te\s+helado|cafe\s+instantaneo"
    r")\b"
)


def classify_ingredient_lego(
    name: str | None,
    category_slug: str | None = None,
    *,
    protein_g_per_100: float | None = None,
    sugars_g_per_100: float | None = None,
    sodium_mg_per_100: float | None = None,
) -> str | None:
    """Map a real supermarket product to a canonical LEGO ingredient_key, or None if non-staple."""
    n = _norm(name)
    cat = _norm(category_slug)
    if not n:
        return None

    # Allow explicit deli / cured cheese classification even if some terms overlap
    if re.search(r"\b(jamon|salame|salami|pepperoni|mortadela|tocino|pate|vienesa|salchicha|longaniza|chorizo|cecina|pastrami|prosciutto)\b", n):
        if cat in ("quesos-y-fiambres", "carnes-y-aves", "congelados", ""):
            return "fiambre_embutido"

    if _GLOBAL_EXCLUDES_RE.search(n):
        return None

    # --- Huevos (strict to avoid pasta al huevo, queso, chocolate) ---
    if re.search(r"\bhuevos?\b", n) and not re.search(r"\b(espiral|rigati|fideo|tallarin|pasta|spaghetti|macarron|corbata|canuto|pan|masa|queso)\b", n):
        if cat in ("huevos", "") or re.search(r"\b(blanco|color|gallina|feliz|libre|extra|primera|bandeja|\d+\s*un)\b", n):
            return "huevo"

    # --- Proteína de soya texturizada (check before proteina_polvo) ---
    if re.search(r"\b(proteina\s+de\s+soya|carne\s+de\s+soya|soya\s+texturizada)\b", n):
        return "soya_texturizada"

    # --- Proteína en polvo ---
    if cat == "proteinas-y-suplementos" or re.search(r"\b(whey|proteina\s+en\s+polvo|iso\s*100|protein\s+powder)\b", n):
        if re.search(r"\b(whey|proteina|protein|caseina)\b", n) and not re.search(r"\b(barra|cookie|galleta|brownie|shaker|botella|creatina)\b", n):
            if protein_g_per_100 is None or protein_g_per_100 >= 45.0:
                return "proteina_polvo"
        return None

    # --- Carnes y Aves ---
    if re.search(r"\b(pechuga|filetillo|suprema)\b", n) and re.search(r"\bpollo\b", n):
        return "pechuga_pollo"
    if re.search(r"\b(pechuga|filetillo|escalopa|molida)\b", n) and re.search(r"\bpavo\b", n):
        return "pavo_magro"
    if re.search(r"\b(trutro|pollo\s+entero|pollo\s+trozado|pollo\s+deshuesado)\b", n) and cat in ("carnes-y-aves", "congelados", ""):
        return "pollo_otro"
    if re.search(r"\b(posta\s+rosada|posta\s+negra|lomo\s+liso|filete\s+de\s+vacuno|asiento|pollo\s+ganso|tarta\w*|vacuno\s+molida|carne\s+molida\s+.*(4%|5%|7%|10%|magra))\b", n):
        return "vacuno_magro"
    if re.search(r"\b(lomo\s+centro|filete\s+de\s+cerdo|pulpa\s+de\s+cerdo)\b", n):
        return "cerdo_magro"

    # --- Pescados y Mariscos ---
    if re.search(r"\batun\b", n):
        if re.search(r"\b(aceite|oliva)\b", n):
            return "atun_aceite"
        if re.search(r"\b(agua|natural|light|congelado|filete|lomo)\b", n):
            return "atun_agua"
        return "atun_agua"
    if re.search(r"\bjurel\b", n):
        return "jurel"
    if re.search(r"\bsalmon\b", n):
        return "salmon"
    if re.search(r"\b(merluza|reineta|congrio|tilapia|blanquillo|pescada|corvina|bacalao|albacora|trucha)\b", n):
        return "pescado_blanco"
    if re.search(r"\b(camaron|chorito|mejillon|almeja|ostion|pulpo|calamar|jaiba|surtido\s+de\s+mariscos)\b", n):
        return "mariscos"

    # --- Proteínas vegetales y Legumbres ---
    if re.search(r"\blentejas?\b", n):
        return "lentejas"
    if re.search(r"\bgarbanzos?\b", n):
        return "garbanzos"
    if re.search(r"\bporotos?\s+verdes?\b", n):
        return "porotos_verdes"
    if re.search(r"\bporotos?\b", n) and not re.search(r"\bverdes?\b", n):
        return "porotos"
    if re.search(r"\barvejas?\s+partidas?\b|\barvejas?\s+secas?\b", n):
        return "arvejas_secas"
    if re.search(r"\btofu\b", n):
        return "tofu"
    if re.search(r"\b(proteina\s+de\s+soya|carne\s+de\s+soya|soya\s+texturizada)\b", n):
        return "soya_texturizada"
    if re.search(r"\bedamame\b", n):
        return "edamame"

    # --- Lácteos y Quesos ---
    if re.search(r"\bricotta\b", n):
        return "ricotta"
    if re.search(r"\bquesillo\b", n):
        return "quesillo"
    if re.search(r"\bqueso\s+fresco\b|\bqueso\s+cottage\b", n):
        return "queso_fresco"
    if re.search(r"\bqueso\b", n) and (cat == "quesos-y-fiambres" or _AGED_CHEESE_OR_DELI_RE.search(n)):
        return "queso_maduro"

    if re.search(r"\b(yogur|yogurt|yoghurt)\b", n):
        is_low_sugar = sugars_g_per_100 is None or sugars_g_per_100 <= 7.5
        is_natural = bool(re.search(r"\b(natural|sin\s+azucar|sin\s+endulzar|0%?\s*azucar)\b", n))
        if re.search(r"\bgriego\b", n) and (is_natural or is_low_sugar):
            return "yogur_griego_natural"
        if re.search(r"\b(protein|proteina|pro\+|skyr)\b", n) and (is_natural or is_low_sugar):
            return "yogur_proteico_natural"
        if is_natural and is_low_sugar:
            return "yogur_natural"
        return None

    if re.search(r"\bbebida\s+vegetal\b|\bleche\s+de\s+(almendra|soya|avena|coco)\b", n):
        if re.search(r"\b(sin\s+azucar|original|natural|unsweetened)\b", n) or (sugars_g_per_100 is not None and sugars_g_per_100 <= 3.0):
            return "bebida_vegetal_sin_azucar"
        return None

    if re.search(r"\bleche\b", n) and not re.search(r"\b(condensada|evaporada|chocolat\w*|frutilla|vainilla|platano|manjar|sabor)\b", n):
        if re.search(r"\bdescremad[ao]\b", n):
            return "leche_descremada"
        if re.search(r"\bsemidescremad[ao]\b", n):
            return "leche_semidescremada"
        if re.search(r"\benter[ao]\b", n):
            return "leche_entera"
        if cat == "lacteos":
            return "leche_semidescremada"

    # --- Avena, Panes y Carbohidratos ---
    if re.search(r"\bavena\b", n) and cat in ("cereales-y-avena", "despensa", "lacteos", ""):
        if not re.search(r"\b(bebida|leche|yogur|pan|harina)\b", n):
            return "avena"

    if re.search(r"\bpan\s+pita\b", n):
        return "pan_pita"
    if re.search(r"\btortillas?\b|\brapiditas\b|\bwraps?\b", n) and cat in ("panaderia-y-pasteleria", "despensa", ""):
        return "tortilla_wrap"
    if re.search(r"\bpan\b", n) and cat in ("panaderia-y-pasteleria", "despensa", ""):
        if re.search(r"\b(integral|multigrano|multisemilla|centeno|avena|linaza|salvado|protein)\b", n):
            return "pan_integral"
        if re.search(r"\b(molde|marraqueta|hallulla|frances|ciabatta|baguette)\b", n):
            return "pan_molde"

    if re.search(r"\barroz\b", n) and not re.search(r"\b(bebida|leche|harina|galleta|tostada|snack|vinagre)\b", n):
        if re.search(r"\bintegral\b", n):
            return "arroz_integral"
        return "arroz"

    if re.search(r"\b(quinoa|quinua)\b", n) and not re.search(r"\b(barra|galleta|pan|snack)\b", n):
        return "quinoa"

    if re.search(r"\b(fideos|tallarines|spaghetti|espirales|rigati|corbatas|corbatitas|penne|fusilli|macarrones|canutos|cabello\s+de\s+angel|pasta\s+integral)\b", n):
        return "fideos"

    if re.search(r"\bpapas?\b", n) and cat in ("frutas-y-verduras", "") and not re.search(r"\b(prefrita|duquesa|chips|pure)\b", n):
        return "papa"

    # --- Verduras, Frutas y Grasas Saludables ---
    if re.search(r"\b(brocoli|brocolis)\b", n):
        return "brocoli"
    if re.search(r"\bespinacas?\b", n):
        return "espinaca"
    if re.search(r"\bensalada\b|\blechuga\b|\brucula\b|\brepollo\b", n):
        return "ensalada_mixta"
    if re.search(r"\b(primavera|jardinera|choclo|arvejas|coliflor|acelga|zapallo\s+italiano|zanahoria|mix\s+de\s+verduras|salteado\s+de\s+verduras|sofrito)\b", n) and cat in ("congelados", "frutas-y-verduras", ""):
        return "verdura_congelada"
    if re.search(r"\btomates?\b", n) and cat in ("frutas-y-verduras", "") and not re.search(r"\b(salsa|concentrado|extracto|deshidratado)\b", n):
        return "tomate"
    if re.search(r"\bpalta\b", n) and cat in ("frutas-y-verduras", "congelados", ""):
        return "palta"

    if re.search(r"\b(arandano|frambuesa|mora|frutilla|berries|berrie|frutos\s+rojos)\b", n) and cat in ("frutas-y-verduras", "congelados", ""):
        return "frutos_rojos"
    if re.search(r"\b(manzana|platano|pera|naranja|mandarina|kiwi|durazno|ciruela|uva|sandia|melon|pina|mango)\b", n) and cat in ("frutas-y-verduras", ""):
        if not re.search(r"\b(deshidratad\w*|seco|seca|confitad\w*|conserva|almibar|jugo|pulpa)\b", n):
            return "fruta_fresca"

    if re.search(r"\b(semillas?\s+de|chia|linaza|sesamo|maravilla|girasol|zapallo)\b", n) and cat in ("frutas-y-verduras", "despensa", "cereales-y-avena", "snacks-y-dulces", ""):
        if re.search(r"\b(semilla|chia|linaza|sesamo)\b", n):
            return "semillas"

    if re.search(r"\b(almendras?|nueces|avellanas?|pistachos?|castanas?\s+de\s+caju|mani\s+sin\s+sal|mix\s+de\s+frutos\s+secos)\b", n):
        if not re.search(r"\b(salado|con\s+sal|confitado|chocolate|miel|bebida|leche|harina)\b", n):
            return "frutos_secos_naturales"

    if re.search(r"\b(mantequilla\s+de\s+mani|crema\s+de\s+mani|pasta\s+de\s+mani)\b", n):
        return "mantequilla_mani"

    if re.search(r"\baceite\s+de\s+oliva\b", n) and not re.search(r"\ben\s+aceite\s+de\s+oliva\b|\bajo\s+picado\b", n):
        return "aceite_oliva"

    return None


# ---------------------------------------------------------------------------
# 5. Clinical Flags (Hypertension MVP + OCR Sanity) & Health Score (0..100)
# ---------------------------------------------------------------------------

def is_sodium_unit_suspect(
    name: str | None,
    ingredient_key: str | None,
    sodium_mg_per_100: float | None,
) -> bool:
    """Detect aged cheeses / deli meats whose OCR sodium looks like grams parsed as mg (< 30 mg)."""
    if sodium_mg_per_100 is None:
        return False
    n = _norm(name)
    if _NO_SALT_ADDED_RE.search(n):
        return False
    if ingredient_key in ("queso_maduro", "fiambre_embutido") or _AGED_CHEESE_OR_DELI_RE.search(n):
        # Aged cheeses and cured/deli meats physiologically contain > 250-1500 mg/100g.
        # Values like 0.90, 1.11, 1.25 are almost certainly g/100g misread as mg/100g.
        if 0.0 < sodium_mg_per_100 < 30.0:
            return True
    return False


def compute_diet_flags_and_health_score(
    *,
    name: str | None,
    ingredients: str | None,
    ingredient_key: str | None,
    energy_kcal_per_100: float | None,
    protein_g_per_100: float | None,
    saturated_fat_g_per_100: float | None,
    sugars_g_per_100: float | None,
    sodium_mg_per_100: float | None,
    fiber_g_per_100: float | None,
    trans_fat_g_per_100: float | None,
    protein_per_100_kcal: float | None,
    protein_quality_tier: str | None,
    is_fake_fit: bool,
) -> tuple[dict[str, Any], float | None]:
    """Compute deterministic clinical/diet flags (Hypertension MVP) and nutrient-density health_score."""
    tokens = split_ingredients(ingredients)
    ing_norm = _norm(ingredients)

    sodium_suspect = is_sodium_unit_suspect(name, ingredient_key, sodium_mg_per_100)

    # Sodium tier (Chilean Law of Labeling: >= 400 mg/100g is "Alto en Sodio")
    sodium_tier = "unknown"
    if sodium_suspect:
        sodium_tier = "suspect"
    elif sodium_mg_per_100 is not None:
        if sodium_mg_per_100 <= 140.0:
            sodium_tier = "low"
        elif sodium_mg_per_100 <= 350.0:
            sodium_tier = "moderate"
        else:
            sodium_tier = "high"

    # Added sugar detection
    has_added_sugar = False
    if ing_norm and not re.search(r"\bsin\s+azucar\s+anadid", _norm(name)):
        for pat in _ADDED_SUGAR_ING_PATTERNS:
            if re.search(rf"\b{re.escape(pat)}\b", ing_norm):
                has_added_sugar = True
                break

    # Ultra-processed heuristic (NOVA-4 proxy)
    up_marker_hits = sum(1 for m in _ULTRA_PROCESSED_MARKERS if m in ing_norm) if ing_norm else 0
    ultra_processed_suspect = (len(tokens) >= 12 and up_marker_hits >= 1) or up_marker_hits >= 3

    # Hypertension safe (strict MVP rules)
    is_banned_deli_or_aged = ingredient_key in ("fiambre_embutido", "queso_maduro")
    hypertension_safe = (
        sodium_mg_per_100 is not None
        and not sodium_suspect
        and not is_banned_deli_or_aged
        and not is_fake_fit
        and sodium_mg_per_100 <= 350.0
        and (trans_fat_g_per_100 is None or trans_fat_g_per_100 <= 0.5)
    )

    diet_flags: dict[str, Any] = {
        "hypertension_safe": hypertension_safe,
        "sodium_tier": sodium_tier,
        "sodium_unit_suspect": sodium_suspect,
        "low_sodium": sodium_tier == "low",
        "low_sugar": sugars_g_per_100 is not None and sugars_g_per_100 <= 5.0,
        "no_added_sugar": bool(ingredients) and not has_added_sugar,
        "high_fiber": fiber_g_per_100 is not None and fiber_g_per_100 >= 3.0,
        "low_sat_fat": saturated_fat_g_per_100 is not None and saturated_fat_g_per_100 <= 3.0,
        "zero_trans_fat": trans_fat_g_per_100 is not None and trans_fat_g_per_100 <= 0.1,
        "ultra_processed_suspect": ultra_processed_suspect,
    }

    # Cannot score meaningfully without nutrition facts
    if energy_kcal_per_100 is None and protein_g_per_100 is None and sodium_mg_per_100 is None:
        return diet_flags, None

    score = 50.0

    # --- Positive nutrient density signals ---
    eff_prot_per_100_kcal = protein_per_100_kcal
    if eff_prot_per_100_kcal is None and protein_g_per_100 is not None and energy_kcal_per_100 and energy_kcal_per_100 > 0:
        eff_prot_per_100_kcal = (protein_g_per_100 / energy_kcal_per_100) * 100.0
    if eff_prot_per_100_kcal is not None and eff_prot_per_100_kcal > 0:
        score += min(25.0, (eff_prot_per_100_kcal / 12.0) * 25.0)

    if fiber_g_per_100 is not None and fiber_g_per_100 > 0:
        score += min(12.0, (fiber_g_per_100 / 8.0) * 12.0)

    if protein_quality_tier == "high":
        score += 6.0
    elif protein_quality_tier == "medium":
        score += 2.0

    # Clean / whole food bonus (short ingredient list or whole staple)
    if (0 < len(tokens) <= 4 and up_marker_hits == 0) or (
        ingredient_key in ("pechuga_pollo", "huevo", "avena", "lentejas", "garbanzos", "porotos", "brocoli", "espinaca", "fruta_fresca", "frutos_rojos", "pescado_blanco", "salmon", "palta", "tomate")
        and up_marker_hits == 0
    ):
        score += 7.0

    # --- Negative clinical / processing penalties ---
    if sodium_suspect:
        score -= 30.0
    elif sodium_mg_per_100 is not None:
        if sodium_mg_per_100 > 140.0:
            # Smoothly penalize from 140 mg to 900+ mg (up to -30 pts)
            score -= min(30.0, ((sodium_mg_per_100 - 140.0) / 760.0) * 30.0)
        if energy_kcal_per_100 and energy_kcal_per_100 > 0:
            sodium_per_100_kcal = (sodium_mg_per_100 / energy_kcal_per_100) * 100.0
            if sodium_per_100_kcal > 250.0:
                score -= min(8.0, ((sodium_per_100_kcal - 250.0) / 500.0) * 8.0)

    if saturated_fat_g_per_100 is not None and saturated_fat_g_per_100 > 3.0:
        score -= min(15.0, ((saturated_fat_g_per_100 - 3.0) / 12.0) * 15.0)

    if trans_fat_g_per_100 is not None and trans_fat_g_per_100 > 0.5:
        score -= 15.0

    if sugars_g_per_100 is not None and sugars_g_per_100 > 5.0:
        sugar_pen = min(14.0, ((sugars_g_per_100 - 5.0) / 25.0) * 14.0)
        score -= sugar_pen
    if has_added_sugar:
        score -= 4.0

    if is_fake_fit:
        score -= 20.0
    if is_banned_deli_or_aged:
        score -= 12.0
    if ultra_processed_suspect:
        score -= 10.0

    final_score = round(max(0.0, min(100.0, score)), 2)
    return diet_flags, final_score


# ---------------------------------------------------------------------------
# 6. Top-level orchestrator
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CulinaryProfileResult:
    ingredient_key: str | None
    flavor_profile: str | None
    meal_occasions: list[str]
    culinary_roles: list[str]
    allergens: list[str]
    diet_flags: dict[str, Any]
    health_score: float | None
    classification_source: str = "rules_v1"


def evaluate_product_culinary_profile(
    *,
    name: str | None,
    category_slug: str | None = None,
    ingredients: str | None = None,
    energy_kcal_per_100: float | None = None,
    protein_g_per_100: float | None = None,
    saturated_fat_g_per_100: float | None = None,
    sugars_g_per_100: float | None = None,
    sodium_mg_per_100: float | None = None,
    fiber_g_per_100: float | None = None,
    trans_fat_g_per_100: float | None = None,
    protein_per_100_kcal: float | None = None,
    protein_quality_tier: str | None = None,
    is_fake_fit: bool = False,
) -> CulinaryProfileResult:
    """Compute the full Step 1 LEGO profile, allergens, clinical flags, and health score."""
    ing_key = classify_ingredient_lego(
        name,
        category_slug,
        protein_g_per_100=protein_g_per_100,
        sugars_g_per_100=sugars_g_per_100,
        sodium_mg_per_100=sodium_mg_per_100,
    )
    spec = LEGO_VOCABULARY.get(ing_key) if ing_key else None
    allergens = detect_allergens(name, ingredients, category_slug)
    diet_flags, health_score = compute_diet_flags_and_health_score(
        name=name,
        ingredients=ingredients,
        ingredient_key=ing_key,
        energy_kcal_per_100=energy_kcal_per_100,
        protein_g_per_100=protein_g_per_100,
        saturated_fat_g_per_100=saturated_fat_g_per_100,
        sugars_g_per_100=sugars_g_per_100,
        sodium_mg_per_100=sodium_mg_per_100,
        fiber_g_per_100=fiber_g_per_100,
        trans_fat_g_per_100=trans_fat_g_per_100,
        protein_per_100_kcal=protein_per_100_kcal,
        protein_quality_tier=protein_quality_tier,
        is_fake_fit=is_fake_fit,
    )
    return CulinaryProfileResult(
        ingredient_key=ing_key,
        flavor_profile=spec.flavor_profile if spec else None,
        meal_occasions=list(spec.meal_occasions) if spec else [],
        culinary_roles=list(spec.culinary_roles) if spec else [],
        allergens=allergens,
        diet_flags=diet_flags,
        health_score=health_score,
    )
