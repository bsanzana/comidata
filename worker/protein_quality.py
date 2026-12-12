"""Deterministic, explainable protein quality and 'Falso Fit' detector for Chilean supermarkets."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any


def _norm(text: str | None) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(text))
    ascii_str = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_str).strip().lower()


_FIT_CLAIM_RE = re.compile(
    r"\b("
    r"high\s*protein|alto\s*en\s*prote\w*|mas\s*prote\w*|\+\s*prote\w*|"
    r"proteic[ao]s?|protein\b|pro\s*\+|fit\b|fitness|sport\b|keto\b|"
    r"barra\s*de\s*prote\w*|batido\s*prote\w*|0%\s*azucar|sin\s*azucar\s*anadid\w*"
    r")\b",
    re.IGNORECASE,
)

_COLLAGEN_PATTERNS = (
    "colageno hidrolizado",
    "peptidos de colageno",
    "colageno bovino",
    "colageno marino",
    "colageno",
    "gelatina",
)

_WHEAT_GLUTEN_PATTERNS = (
    "gluten de trigo",
    "proteina de trigo",
    "proteina hidrolizada de trigo",
    "proteina vegetal hidrolizada",
)

_COMPLETE_PROTEIN_PATTERNS = (
    "proteina de suero",
    "suero de leche",
    "aislado de suero",
    "concentrado de suero",
    "whey",
    "caseinato",
    "caseina",
    "proteina de leche",
    "leche descremada",
    "leche semidescremada",
    "leche entera",
    "leche fluida",
    "leche fresca",
    "leche reconstituida",
    "clara de huevo",
    "albumina de huevo",
    "huevo",
    "aislado de soya",
    "proteina aislada de soya",
    "proteina de soya",
    "pechuga de pollo",
    "carne de pollo",
    "pechuga de pavo",
    "carne de vacuno",
    "atun",
    "salmon",
    "jurel",
    "merluza",
    "quesillo",
    "ricotta",
)

_ADDED_SUGAR_PATTERNS = (
    "maltodextrina",
    "jarabe de glucosa",
    "jarabe de maiz",
    "jarabe de fructosa",
    "jarabe de azucar",
    "dextrosa",
    "azucar invertido",
    "azucar",
    "sacarosa",
)

_NO_SUGAR_NEGATION_RE = re.compile(r"\bsin\s+azucar\b|\b0%?\s*azucar\b|\blibre\s+de\s+azucar\b")


def split_ingredients(ingredients_text: str | None) -> list[str]:
    """Split an ingredients list by commas/semicolons while preserving parenthesized sub-lists."""
    if not ingredients_text:
        return []
    cleaned = re.sub(r"^\s*ingredientes\s*[:\-]\s*", "", str(ingredients_text), flags=re.IGNORECASE)
    cleaned = re.split(r"\b(?:contiene|puede\s+contener|alergenos)\s*[:\-]", cleaned, maxsplit=1, flags=re.IGNORECASE)[0]

    tokens: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in cleaned:
        if ch in "([":
            depth += 1
            buf.append(ch)
        elif ch in ")]":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch in ",;" and depth == 0:
            part = _norm("".join(buf))
            if part:
                tokens.append(part)
            buf = []
        else:
            buf.append(ch)
    tail = _norm("".join(buf))
    if tail:
        tokens.append(tail)

    # Also expand top-level protein blend parentheses (e.g. "mezcla proteica (colageno, suero)")
    # in order so positional precedence inside blends is respected.
    expanded: list[str] = []
    for tok in tokens:
        m = re.match(r"^([^(]+)\(([^)]+)\)(.*)$", tok)
        if m and any(k in m.group(1) for k in ("mezcla", "blend", "proteina", "cobertura", "relleno")):
            prefix = m.group(1).strip()
            inner_parts = [p.strip() for p in re.split(r"[,;]", m.group(2)) if p.strip()]
            if prefix:
                expanded.append(prefix)
            expanded.extend(inner_parts)
        else:
            expanded.append(tok)
    return expanded


def has_fit_or_protein_claim(
    name: str | None,
    description: str | None = None,
    specifications: dict[str, Any] | None = None,
) -> bool:
    """Return True if product marketing claims high protein / fit / keto / sport."""
    haystack_parts = [_norm(name), _norm(description)]
    if isinstance(specifications, dict):
        for k, v in specifications.items():
            haystack_parts.append(_norm(str(k)))
            if isinstance(v, list):
                haystack_parts.extend(_norm(str(x)) for x in v)
            elif v is not None:
                haystack_parts.append(_norm(str(v)))
    haystack = " ".join(p for p in haystack_parts if p)
    return bool(_FIT_CLAIM_RE.search(haystack))


def _first_match_index(tokens: list[str], patterns: tuple[str, ...]) -> tuple[int | None, str | None]:
    for idx, tok in enumerate(tokens):
        if _NO_SUGAR_NEGATION_RE.search(tok):
            continue
        for pat in patterns:
            if pat in tok:
                return idx, pat
    return None, None


@dataclass(slots=True)
class ProteinQualityResult:
    tier: str  # 'high' | 'medium' | 'low' | 'unknown'
    is_fake_fit: bool
    flags: list[dict[str, Any]]


def evaluate_protein_quality(
    *,
    name: str | None,
    ingredients: str | None = None,
    description: str | None = None,
    specifications: dict[str, Any] | None = None,
    protein_g_per_100: float | None = None,
    sugars_g_per_100: float | None = None,
    protein_per_100_kcal: float | None = None,
    base_unit: str | None = None,
) -> ProteinQualityResult:
    """Evaluate protein source quality and flag 'Falso Fit' products with clear reasons."""
    tokens = split_ingredients(ingredients)
    has_claim = has_fit_or_protein_claim(name, description, specifications)
    flags: list[dict[str, Any]] = []

    collagen_idx, collagen_term = _first_match_index(tokens, _COLLAGEN_PATTERNS)
    gluten_idx, gluten_term = _first_match_index(tokens, _WHEAT_GLUTEN_PATTERNS)
    complete_idx, _ = _first_match_index(tokens, _COMPLETE_PROTEIN_PATTERNS)
    sugar_idx, sugar_term = _first_match_index(tokens, _ADDED_SUGAR_PATTERNS)

    is_fake_fit = False

    # Rule 1: Collagen / gelatin as primary or prominent protein source
    if collagen_idx is not None:
        is_primary = complete_idx is None or collagen_idx < complete_idx
        if is_primary or (has_claim and collagen_idx <= 4):
            flags.append(
                {
                    "code": "collagen_primary",
                    "severity": "high",
                    "label": "proteína principal es colágeno hidrolizado"
                    if "colageno" in (collagen_term or "")
                    else "usa gelatina como fuente proteica principal",
                    "detail": f"Detectado '{collagen_term}' en posición #{collagen_idx + 1} de ingredientes (proteína incompleta).",
                }
            )
            is_fake_fit = True
        elif has_claim:
            flags.append(
                {
                    "code": "collagen_secondary",
                    "severity": "medium",
                    "label": "contiene colágeno añadido",
                    "detail": f"Detectado '{collagen_term}' en posición #{collagen_idx + 1}.",
                }
            )

    # Rule 2: Wheat gluten as primary protein source
    if gluten_idx is not None:
        is_primary_gluten = complete_idx is None or gluten_idx < complete_idx
        if has_claim and is_primary_gluten:
            flags.append(
                {
                    "code": "wheat_gluten_primary",
                    "severity": "high",
                    "label": "proteína principal es gluten de trigo",
                    "detail": f"Detectado '{gluten_term}' en posición #{gluten_idx + 1} en producto con claim proteico/fit.",
                }
            )
            is_fake_fit = True
        elif is_primary_gluten and protein_g_per_100 is not None and protein_g_per_100 >= 12:
            flags.append(
                {
                    "code": "wheat_gluten_source",
                    "severity": "medium",
                    "label": "fuente proteica basada en gluten de trigo",
                    "detail": f"Detectado '{gluten_term}' en posición #{gluten_idx + 1}.",
                }
            )

    # Rule 3: Excess added sugars / maltodextrin on Fit/Protein products
    sugar_threshold = 5.0 if base_unit == "ml" else 10.0
    high_sugar_numeric = sugars_g_per_100 is not None and float(sugars_g_per_100) >= sugar_threshold
    early_sugar_ing = sugar_idx is not None and sugar_idx <= 3
    if has_claim and (high_sugar_numeric or (early_sugar_ing and sugar_term in ("maltodextrina", "jarabe de glucosa", "jarabe de maiz", "jarabe de fructosa", "dextrosa"))):
        if high_sugar_numeric:
            lbl = f"{float(sugars_g_per_100):.0f} g de azúcar por 100 {base_unit or 'g'}"
            det = f"Azúcares altos ({float(sugars_g_per_100):.1f} g/100) en producto promocionado como proteico/fit."
        else:
            lbl = f"contiene {sugar_term} entre primeros ingredientes"
            det = f"Detectado '{sugar_term}' en posición #{(sugar_idx or 0) + 1} en producto con claim fit/proteico."
        flags.append(
            {
                "code": "added_sugar_maltodextrin",
                "severity": "high",
                "label": lbl,
                "detail": det,
            }
        )
        is_fake_fit = True

    # Rule 4: Marketing Fit/Protein claim but very poor caloric efficiency or more sugar than protein
    if has_claim and protein_per_100_kcal is not None and float(protein_per_100_kcal) < 5.0:
        flags.append(
            {
                "code": "low_protein_efficiency_claim",
                "severity": "medium",
                "label": f"baja eficiencia ({float(protein_per_100_kcal):.1f} g prot / 100 kcal)",
                "detail": "Producto con claim proteico/fit pero menos de 5 g de proteína por cada 100 kcal.",
            }
        )
        if sugars_g_per_100 is not None and protein_g_per_100 is not None and float(sugars_g_per_100) > float(protein_g_per_100):
            is_fake_fit = True

    # Determine tier
    if is_fake_fit:
        tier = "low"
    elif any(f["severity"] == "medium" for f in flags):
        tier = "medium"
    elif complete_idx is not None:
        tier = "high"
    elif not tokens:
        tier = "unknown"
    else:
        tier = "medium"

    return ProteinQualityResult(tier=tier, is_fake_fit=is_fake_fit, flags=flags)
