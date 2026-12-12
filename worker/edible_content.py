"""Resolve canonical edible net content strictly from declared label/package data.

Design principles:
1. Never invent or estimate yield multipliers.
2. Prefer declared edible content:
   - Explicit drained weight declared on the package ("104 g drenado").
   - Declared nutrition table total ("serving_size_value * servings_per_container"),
     protected by empirical guardrails against single-unit multipack tables,
     100 g bulk deli templates, Jumbo 500 g boneless vacuum templates, corrupt
     <18% ratios, and milk-reconstituted powders.
3. When edible content cannot be determined reliably (e.g., shell-on shellfish,
   bone-in cuts, or whole fish with servings_per_container = 0/NULL, or corrupt
   nutrition templates), mark status='doubtful' so the product is surfaced in
   /auditoria instead of polluting rankings with inflated or invented numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


def _norm(text: str | None) -> str:
    if not text:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(text))
    ascii_str = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_str).strip().lower()


def _fmt_num(value: float | None) -> str:
    if value is None:
        return "—"
    if abs(value - round(value)) < 1e-6:
        return f"{int(round(value)):,}".replace(",", ".")
    return f"{value:,.1f}".replace(",", "_").replace(".", ",").replace("_", ".")


@dataclass(frozen=True)
class EdibleContentResolution:
    value: float | None
    unit: str | None
    source: str | None  # 'nutrition_table' | 'drained_weight' | 'net_content' | 'doubtful' | None
    status: str  # 'verified' | 'adjusted' | 'doubtful'
    yield_ratio: float | None = None
    reason: str | None = None
    guardrail: str | None = None


_DRAINED_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(kg|g|gr)\s*(?:peso\s+)?(?:drenad[oa]|escurrid[oa])\b",
    re.IGNORECASE,
)

_PACK_HINT_RE = re.compile(
    r"(?:\b(?:multi|tri|bi|four)?pack\b|\b\d+\s*[x×]\s*\d+\b|\b\d+\s*un(?:id(?:ades)?)?\.?\b|\bc/u\b|\b\d+\s*(?:sobres?|botellas?|cajas?|potes?|latas?)\b)",
    re.IGNORECASE,
)

_UNIT_COUNT_RE = re.compile(
    r"\b(\d+)\s*(?:un(?:id(?:ades)?)?\.?|sobres?|botellas?|cajas?|potes?|latas?)\b",
    re.IGNORECASE,
)

_PACK_PREFIX_COUNT_RE = re.compile(
    r"\b(?:multi)?pack\s*(?:de\s*)?(?:[x×]\s*)?(\d+)\b",
    re.IGNORECASE,
)

_BONELESS_CUT_RE = re.compile(
    r"\b("
    r"deshuesad[oa]|sin\s+hueso|al\s+vacio|"
    r"lomo\s+vetado|lomo\s+liso|filete|"
    r"posta\s+(?:negra|rosada|paleta)|pollo\s+ganso|abastero|huachalomo|"
    r"punta\s+picana|punta\s+de\s+ganso|asado\s+del\s+carnicero|sobrecostilla|"
    r"tapapecho|tapabarriga|palanca|ganso|plateada"
    r")\b",
    re.IGNORECASE,
)

_CANNED_OR_BRINED_RE = re.compile(
    r"\b(conserva|lata|drenad[oa]|escurrid[oa]|salmuera|en\s+agua|en\s+aceite|al\s+natural|boccatini|polpeta)\b",
    re.IGNORECASE,
)

_POWDER_OR_CONCENTRATE_RE = re.compile(
    r"\b(polvo|saborizante|concentrado|caldo|jalea|flan|instantane[oa]|milo|nesquik|colacao)\b",
    re.IGNORECASE,
)

_CLEAN_PRESENTATION_RE = re.compile(
    r"\b("
    r"deshuesad[oa]|sin\s+hueso|filete|filetes|pulpa|sin\s+cascara|pelad[oa]|"
    r"molida|conserva|lata|juliana|caldo|hamburguesa|nugget|salchicha|jamon|"
    r"pate|croqueta|empanad[oa]|apanad[oa]|chupe|tartaro|ceviche|sopa|crema\s+de|"
    r"salsa|adobo|chimichurri|stick|fuet|chorizo|longaniza|salame|mortadela|"
    r"lomo\s+vetado|lomo\s+liso|posta\s+(?:negra|rosada|paleta)|pollo\s+ganso|"
    r"abastero|huachalomo|punta\s+picana|punta\s+de\s+ganso|sobrecostilla|"
    r"tapapecho|tapabarriga|palanca|asado\s+del\s+carnicero|entrana|arrachera"
    r")\b",
    re.IGNORECASE,
)

_REFUSE_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\b(choros?|choritos?|almejas?|cholgas?|machas?|ostras?|ostion(?:es)?)\b", re.IGNORECASE),
        "mariscos con concha",
    ),
    (
        re.compile(
            r"(?:\b(?:camaron(?:es)?|langostinos?)\b.*\b(?:con\s+cascara|enter[oa]|con\s+cola)\b|\bjaiba\s+entera\b|\bcentolla\s+entera\b)",
            re.IGNORECASE,
        ),
        "mariscos con cáscara",
    ),
    (
        re.compile(
            r"(?:\b(?:salmon|congrio|reineta|merluza|trucha|corvina|jurel|albacora|blanquillo|pescado|robalo|pejerrey)\b.*\benter[oa]\b|\benter[oa]\b.*\b(?:salmon|congrio|reineta|merluza|trucha|corvina|jurel|pescado)\b)",
            re.IGNORECASE,
        ),
        "pescado entero (cabeza y espinas)",
    ),
    (
        re.compile(r"\b(pulpo|calamar)\b.*\benter[oa]\b", re.IGNORECASE),
        "marisco entero",
    ),
    (
        re.compile(
            r"\b(trutros?|alas?|alitas?|pollo\s+entero|pavo\s+entero|pechuga\s+(?:de\s+pollo\s+)?entera|cuarto\s+trasero|tutros?|tuto)\b",
            re.IGNORECASE,
        ),
        "ave con hueso",
    ),
    (
        re.compile(
            r"\b(costillar|ribs|asado\s+de\s+tira|osobuco|chuleta|pierna\s+entera|pernil|con\s+hueso|tomahawk|t-bone|porterhouse)\b",
            re.IGNORECASE,
        ),
        "carne con hueso",
    ),
)

_REFUSE_CATEGORIES = frozenset({"carnes-y-aves", "pescados-y-mariscos"})


def extract_drained_weight(name: str | None) -> tuple[float, str] | None:
    """Extract explicitly declared drained weight (e.g. '104 g drenado, 160 g neto')."""
    norm = _norm(name)
    if not norm:
        return None
    m = _DRAINED_RE.search(norm)
    if not m:
        return None
    qty = float(m.group(1).replace(",", "."))
    unit_raw = m.group(2).lower()
    if unit_raw == "kg":
        val = round(qty * 1000.0, 2)
    else:
        val = round(qty, 2)
    if val <= 0:
        return None

    # Handle drained multipacks like "Tripack Salmón en Agua 50 g drenado 3 un."
    if val <= 250.0:
        pack_mult: int | None = None
        if re.search(r"\btripack\b", norm):
            pack_mult = 3
        elif re.search(r"\bbipack\b", norm):
            pack_mult = 2
        elif re.search(r"\bfourpack\b", norm):
            pack_mult = 4
        else:
            m_un = _UNIT_COUNT_RE.search(norm)
            if m_un and _PACK_HINT_RE.search(norm):
                cnt = int(m_un.group(1))
                if 2 <= cnt <= 24:
                    pack_mult = cnt
        if pack_mult and pack_mult >= 2:
            val = round(val * pack_mult, 2)

    return val, "g"


def has_inedible_refuse_risk(name: str | None, category_slug: str | None = None) -> str | None:
    """Return a descriptive refuse label if the product likely has inedible shell/bone/viscera."""
    norm = _norm(name)
    if not norm:
        return None
    if category_slug and category_slug not in _REFUSE_CATEGORIES:
        return None
    if _CLEAN_PRESENTATION_RE.search(norm):
        return None
    for pattern, label in _REFUSE_RULES:
        if pattern.search(norm):
            return label
    return None


def _extract_declared_unit_counts(norm_name: str) -> list[int]:
    counts: list[int] = []
    for m in _UNIT_COUNT_RE.finditer(norm_name):
        cnt = int(m.group(1))
        if 2 <= cnt <= 36:
            counts.append(cnt)
    for m in _PACK_PREFIX_COUNT_RE.finditer(norm_name):
        cnt = int(m.group(1))
        if 2 <= cnt <= 36:
            counts.append(cnt)
    if re.search(r"\btripack\b", norm_name):
        counts.append(3)
    elif re.search(r"\bbipack\b", norm_name):
        counts.append(2)
    elif re.search(r"\bfourpack\b", norm_name):
        counts.append(4)
    return counts


def resolve_edible_net_content(
    *,
    name: str | None = None,
    category_slug: str | None = None,
    net_content_value: float | None = None,
    net_content_unit: str | None = None,
    serving_size_value: float | None = None,
    serving_size_unit: str | None = None,
    servings_per_container: float | None = None,
    base_unit: str | None = None,
) -> EdibleContentResolution:
    """Resolve canonical edible content prioritizing declared nutrition table / drained weight.

    Never invents yield factors; ambiguous or contradictory cases return status='doubtful'.
    """
    norm_name = _norm(name)
    net_val = float(net_content_value) if net_content_value is not None and float(net_content_value) > 0 else None
    srv_val = float(serving_size_value) if serving_size_value is not None and float(serving_size_value) > 0 else None
    srv_cnt = float(servings_per_container) if servings_per_container is not None and float(servings_per_container) > 0 else None

    net_u = net_content_unit if net_content_unit in ("g", "ml") else None
    srv_u = serving_size_unit if serving_size_unit in ("g", "ml") else None
    units_enforced = any(u is not None for u in (base_unit, net_content_unit, serving_size_unit))

    # 1. Explicit drained weight declared in the product title ("104 g drenado, 160 g neto")
    drained = extract_drained_weight(name)
    if drained is not None:
        drained_val, drained_u = drained
        if net_val and net_u == drained_u:
            ratio = round(drained_val / net_val, 3)
            is_adjusted = abs(drained_val - net_val) / net_val > 0.05
            reason = (
                f"Peso drenado declarado en envase ({_fmt_num(drained_val)} {drained_u} de {_fmt_num(net_val)} {net_u} neto)"
                if is_adjusted
                else f"Peso drenado declarado ({_fmt_num(drained_val)} {drained_u})"
            )
            return EdibleContentResolution(
                value=drained_val,
                unit=drained_u,
                source="drained_weight",
                status="adjusted" if is_adjusted else "verified",
                yield_ratio=ratio if is_adjusted and ratio <= 1.0 else None,
                reason=reason,
            )
        return EdibleContentResolution(
            value=drained_val,
            unit=drained_u,
            source="drained_weight",
            status="adjusted",
            yield_ratio=None,
            reason=f"Peso drenado declarado ({_fmt_num(drained_val)} {drained_u})",
        )

    # 2. Priority #1: Nutrition table declared total (serving_size_value * servings_per_container)
    has_table_total = srv_val is not None and srv_cnt is not None and (not units_enforced or srv_u in ("g", "ml"))
    if has_table_total:
        assert srv_val is not None and srv_cnt is not None
        table_net = round(srv_val * srv_cnt, 2)
        table_u = srv_u or net_u or (base_unit if base_unit in ("g", "ml") else None)

        if net_val is not None and (not units_enforced or net_u in ("g", "ml")):
            same_unit = (not units_enforced) or (net_u == srv_u)
            is_pack_name = bool(_PACK_HINT_RE.search(norm_name))

            if same_unit:
                ratio = table_net / net_val

                # Guardrail A: Multipack with single-unit nutrition table (e.g. Pack 12 un. Leche 1 L -> 1000 ml vs 12000 ml)
                # or single-serving boilerplate on multi-serving non-refuse package (e.g. Hamburguesa 900g with 90g x 1).
                if ratio < 0.85:
                    inv_ratio = net_val / table_net
                    near_int_mult = abs(inv_ratio - round(inv_ratio)) <= 0.15 and round(inv_ratio) >= 2
                    refuse_risk = has_inedible_refuse_risk(name, category_slug)
                    is_single_srv_multi = abs(srv_cnt - 1.0) < 1e-6 and (net_val / srv_val) >= 2.5 and refuse_risk is None
                    if (is_pack_name and near_int_mult) or is_single_srv_multi:
                        return EdibleContentResolution(
                            value=round(net_val, 2),
                            unit=net_u,
                            source="net_content",
                            status="verified",
                            yield_ratio=None,
                            reason=None,
                            guardrail="multipack_single_unit",
                        )

                # Guardrail B: Table total exceeds purchased weight by >15%
                # (protects 100g bulk deli/cheese with 300g template, reconstituted dry broths, OCR noise).
                # Exception: unmultiplied multipack where title has N units and table_net == net_val * N.
                if ratio > 1.15:
                    declared_counts = _extract_declared_unit_counts(norm_name)
                    rounded_ratio = int(round(ratio))
                    matches_pack_mult = (
                        is_pack_name
                        and 2 <= rounded_ratio <= 36
                        and abs(ratio - rounded_ratio) <= 0.15
                        and (not declared_counts or rounded_ratio in declared_counts)
                    )
                    if matches_pack_mult:
                        return EdibleContentResolution(
                            value=table_net,
                            unit=table_u,
                            source="nutrition_table",
                            status="adjusted",
                            yield_ratio=None,
                            reason=(
                                f"Tabla nutricional corrige contenido del pack "
                                f"({_fmt_num(srv_cnt)} porc. × {_fmt_num(srv_val)} {table_u or 'g'} = {_fmt_num(table_net)} {table_u or 'g'})"
                            ),
                        )
                    return EdibleContentResolution(
                        value=round(net_val, 2),
                        unit=net_u,
                        source="net_content",
                        status="verified",
                        yield_ratio=None,
                        reason=None,
                        guardrail="table_gt_purchased",
                    )

                # Guardrail C: Boneless vacuum beef / deshuesada cuts with Jumbo's generic 500 g (5 x 100 g) template
                if (
                    ratio < 0.75
                    and _BONELESS_CUT_RE.search(norm_name)
                    and not _CANNED_OR_BRINED_RE.search(norm_name)
                    and has_inedible_refuse_risk(name, category_slug) is None
                ):
                    return EdibleContentResolution(
                        value=round(net_val, 2),
                        unit=net_u,
                        source="net_content",
                        status="verified",
                        yield_ratio=None,
                        reason=None,
                        guardrail="boneless_vacuum_template",
                    )

                # Guardrail D: Physically implausible low ratio (< 18%) — corrupt or boilerplate table
                if ratio < 0.18:
                    return EdibleContentResolution(
                        value=None,
                        unit=None,
                        source="doubtful",
                        status="doubtful",
                        yield_ratio=round(ratio, 3),
                        reason=(
                            f"Tabla nutricional incoherente con el envase "
                            f"({_fmt_num(srv_cnt)} porc. × {_fmt_num(srv_val)} {table_u or 'g'} = {_fmt_num(table_net)} {table_u or 'g'} "
                            f"vs {_fmt_num(net_val)} {net_u or 'g'} bruto)"
                        ),
                        guardrail="corrupt_table_ratio",
                    )

                # Valid nutrition table total (Priority #1!)
                is_adjusted = abs(ratio - 1.0) > 0.10
                return EdibleContentResolution(
                    value=table_net,
                    unit=table_u,
                    source="nutrition_table",
                    status="adjusted" if is_adjusted else "verified",
                    yield_ratio=round(ratio, 3) if is_adjusted and ratio <= 1.0 else None,
                    reason=(
                        f"Tabla nutricional ({_fmt_num(srv_cnt)} porc. × {_fmt_num(srv_val)} {table_u or 'g'} = "
                        f"{_fmt_num(table_net)} {table_u or 'g'} comestibles de {_fmt_num(net_val)} {net_u or 'g'} bruto)"
                        if is_adjusted
                        else None
                    ),
                )

            # Different units between net_content_unit and serving_size_unit (e.g. 1 L ice cream -> 680 g, or 300 g powder -> 4410 ml)
            # Guardrail E: Powder/concentrate in grams with milk/water-reconstituted serving in ml
            if (
                net_u == "g"
                and srv_u == "ml"
                and _POWDER_OR_CONCENTRATE_RE.search(norm_name)
                and table_net > net_val * 2.0
            ):
                return EdibleContentResolution(
                    value=None,
                    unit=None,
                    source="doubtful",
                    status="doubtful",
                    yield_ratio=None,
                    reason=(
                        f"Producto en polvo ({_fmt_num(net_val)} g) con tabla reconstituida "
                        f"({_fmt_num(table_net)} ml); puede incluir proteína de líquido agregado"
                    ),
                    guardrail="reconstituted_powder",
                )

            # Multipack with 1-unit table in a different unit (e.g. Pack 6 un. Yogurt 115 ml -> 690 ml vs 115 g x 1)
            if is_pack_name and table_net < net_val * 0.50:
                inv_ratio = net_val / table_net
                if abs(inv_ratio - round(inv_ratio)) <= 0.15 and round(inv_ratio) >= 2:
                    return EdibleContentResolution(
                        value=round(net_val, 2),
                        unit=net_u,
                        source="net_content",
                        status="verified",
                        yield_ratio=None,
                        reason=None,
                        guardrail="multipack_single_unit",
                    )

            # Otherwise trust table_net (e.g. Helado 1 L = 680 g, Yogurt Botella 1 L = 960 g)
            diff_pct = abs(table_net - net_val) / net_val
            is_adjusted = diff_pct > 0.10
            return EdibleContentResolution(
                value=table_net,
                unit=table_u,
                source="nutrition_table",
                status="adjusted" if is_adjusted else "verified",
                yield_ratio=None,
                reason=(
                    f"Tabla nutricional ({_fmt_num(srv_cnt)} porc. × {_fmt_num(srv_val)} {table_u} = "
                    f"{_fmt_num(table_net)} {table_u} vs envase {_fmt_num(net_val)} {net_u})"
                    if is_adjusted
                    else None
                ),
            )

        # No net_content_value available -> nutrition table is our only declared total
        return EdibleContentResolution(
            value=table_net,
            unit=table_u,
            source="nutrition_table",
            status="verified",
            yield_ratio=None,
            reason=None,
        )

    # 3. Nutrition table lacks valid serving_size_value * servings_per_container (0 or NULL)
    refuse_label = has_inedible_refuse_risk(name, category_slug)
    if refuse_label is not None:
        return EdibleContentResolution(
            value=None,
            unit=None,
            source="doubtful",
            status="doubtful",
            yield_ratio=None,
            reason=(
                f"Contenido comestible dudoso ({refuse_label}): la tabla nutricional no declara "
                f"porciones por envase para descontar merma no comestible"
            ),
            guardrail="refuse_missing_servings",
        )

    if net_val is not None and (not units_enforced or net_u in ("g", "ml")):
        return EdibleContentResolution(
            value=round(net_val, 2),
            unit=net_u,
            source="net_content",
            status="verified",
            yield_ratio=None,
            reason=None,
        )

    return EdibleContentResolution(
        value=None,
        unit=None,
        source=None,
        status="verified",
        yield_ratio=None,
        reason=None,
    )
