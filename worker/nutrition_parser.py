"""Pure-Python parser for Chilean nutritional tables from RapidOCR detections."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class OcrBox:
    x_min: float
    y_min: float
    x_max: float
    y_max: float
    text: str
    confidence: float

    @property
    def x_center(self) -> float:
        return (self.x_min + self.x_max) / 2.0

    @property
    def y_center(self) -> float:
        return (self.y_min + self.y_max) / 2.0

    @property
    def height(self) -> float:
        return max(1.0, self.y_max - self.y_min)


NUTRITION_KEYWORDS = (
    "informacion nutricional",
    "porcion",
    "porciones por envase",
    "energia",
    "proteina",
    "grasas totales",
    "grasas saturadas",
    "colesterol",
    "hidratos de carbono",
    "h. de c.",
    "azucares",
    "sodio",
    "100 ml",
    "100ml",
    "100 g",
    "100g",
)

_NUMBER_RE = re.compile(r"(\d+(?:[.,']\s*\d+)?)")
_SERVING_MEASURE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(ml|g|gr|cc)\b", re.IGNORECASE)
_PORCION_LABEL_RE = re.compile(r"p[o0]rc(?:[i1l6]+[oó0]n|[oó0]n|[i1l6]n)", re.IGNORECASE)
_PORCIONES_ENVASE_RE = re.compile(r"p[o0]rc(?:[i1l6]+[oó0]n|[oó0]n|[i1l6]n)(?:es)?\s*p[o0]r\s*envase", re.IGNORECASE)
_COLON_RE = re.compile(r"[:：]")
_PAREN_MEASURE_RE = re.compile(r"[\(（]\s*(\d+(?:[.,]\d+)?)\s*(ml|g|gr|cc)\b", re.IGNORECASE)
_OCR_UNIT_STRIP_RE = re.compile(r"\b(?:kcal|kj|mcg|mg|ug|gr|ml|cc|g)\b", re.IGNORECASE)
_OCR_ALLOWED_CHARS_RE = re.compile(r"^[\d\s.,'<>~()\[\]:/%\-]+$")
_UNIT_ONLY_RE = re.compile(r"^[\(\[]?(?:kcal|kj|mcg|mg|ug|gr|ml|cc|g)[\)\]]?$", re.IGNORECASE)

_NUTRIENT_PER_100_MAX: dict[str, float] = {
    "energy_kcal": 950.0,
    "protein_g": 100.0,
    "total_fat_g": 100.0,
    "saturated_fat_g": 100.0,
    "carbs_g": 100.0,
    "sugars_g": 100.0,
    "sodium_mg": 45000.0,
}


_PREPARED_COL_RE = re.compile(
    r"(?:\+\s*\d+|\bcon\s+leche\b|\bde\s+leche\b|\bleche\s+descremada\b|\bpreparad[oa]\b|\breconstituid[oa]\b|\bcon\s+agua\b)",
    re.IGNORECASE,
)


def _extract_serving_measure(text: str) -> tuple[float, str] | None:
    """Extract (serving_size_value, 'g'|'ml') from text, preferring parenthesized gram weight or last measure."""
    paren_matches = list(_PAREN_MEASURE_RE.finditer(text))
    if paren_matches:
        # If multiple parenthesized measures exist (e.g. 'Porción: 1 vaso (210 ml) (14g) en 200ml de leche'),
        # prefer a gram measure if present, otherwise the last parenthesized measure.
        gram_matches = [m for m in paren_matches if m.group(2).lower() in ("g", "gr")]
        chosen = gram_matches[-1] if gram_matches else paren_matches[-1]
        val = float(chosen.group(1).replace(",", "."))
        unit = "g" if chosen.group(2).lower() in ("g", "gr") else "ml"
        return val, unit

    matches = list(_SERVING_MEASURE_RE.finditer(text))
    if not matches:
        return None
    # Ignore "100g" / "100 ml" column header tokens and dilution liquid ("en 200ml de leche") if other measures exist
    non_100 = [
        m for m in matches
        if not (abs(float(m.group(1).replace(",", ".")) - 100.0) < 1e-6 and "porcion" in text[m.end():].lower())
        and not re.match(r"^\s*(?:de\s+)?(?:leche|agua)\b", text[m.end():], re.IGNORECASE)
    ]
    gram_non_100 = [m for m in non_100 if m.group(2).lower() in ("g", "gr")]
    chosen = gram_non_100[-1] if gram_non_100 else (non_100[-1] if non_100 else matches[-1])
    val = float(chosen.group(1).replace(",", "."))
    unit = "g" if chosen.group(2).lower() in ("g", "gr") else "ml"
    return val, unit


def normalize_text(text: str) -> str:
    """Lowercase and strip accents for resilient keyword matching."""
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_str = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_str).strip().lower()


def to_ocr_boxes(raw_result: Sequence[Any] | None) -> list[OcrBox]:
    """Convert RapidOCR output [(bbox, text, conf), ...] into OcrBox objects."""
    if not raw_result:
        return []
    boxes: list[OcrBox] = []
    for item in raw_result:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        bbox, text = item[0], str(item[1] or "").strip()
        conf = float(item[2]) if len(item) > 2 and item[2] is not None else 1.0
        if not text or not bbox or len(bbox) < 4:
            continue
        xs = [float(pt[0]) for pt in bbox]
        ys = [float(pt[1]) for pt in bbox]
        boxes.append(
            OcrBox(
                x_min=min(xs),
                y_min=min(ys),
                x_max=max(xs),
                y_max=max(ys),
                text=text,
                confidence=conf,
            )
        )
    return boxes


def score_nutrition_image(boxes: Sequence[OcrBox]) -> tuple[int, float]:
    """Return (keyword_hits, mean_confidence) indicating likelihood of a nutrition table."""
    if not boxes:
        return 0, 0.0
    joined = normalize_text(" ".join(b.text for b in boxes))
    hits = sum(1 for kw in NUTRITION_KEYWORDS if kw in joined)
    mean_conf = sum(b.confidence for b in boxes) / len(boxes)
    return hits, round(mean_conf, 3)


def cluster_rows(boxes: Sequence[OcrBox]) -> list[list[OcrBox]]:
    """Group OCR boxes into horizontal rows sorted top-to-bottom, left-to-right."""
    if not boxes:
        return []
    sorted_boxes = sorted(boxes, key=lambda b: b.y_center)
    heights = sorted(b.height for b in sorted_boxes)
    median_h = heights[len(heights) // 2]
    y_threshold = max(8.0, median_h * 0.65)

    rows: list[list[OcrBox]] = []
    current_row: list[OcrBox] = [sorted_boxes[0]]
    current_y = sorted_boxes[0].y_center

    for box in sorted_boxes[1:]:
        if abs(box.y_center - current_y) <= y_threshold:
            current_row.append(box)
            current_y = sum(b.y_center for b in current_row) / len(current_row)
        else:
            rows.append(sorted(current_row, key=lambda b: b.x_min))
            current_row = [box]
            current_y = box.y_center
    if current_row:
        rows.append(sorted(current_row, key=lambda b: b.x_min))
    return rows


def _normalize_numeric_str(raw: str) -> str:
    return re.sub(r"\s*([.,'])\s*", ".", raw.strip())


def _is_plausible_ocr_number_token(token: str) -> bool:
    """Reject OCR garbage tokens like '即792' or '4m77' while keeping '3. 1', '6\\'6', '<0,5 g'."""
    stripped = token.strip()
    if not stripped:
        return False
    cleaned = _OCR_UNIT_STRIP_RE.sub("", stripped)
    return bool(_OCR_ALLOWED_CHARS_RE.match(cleaned))


def _parse_float(token: str, strict_ocr: bool = False) -> float | None:
    if strict_ocr and not _is_plausible_ocr_number_token(token):
        return None
    match = _NUMBER_RE.search(token)
    if not match:
        return None
    try:
        return float(_normalize_numeric_str(match.group(1)))
    except ValueError:
        return None


_NUTRIENT_STEMS = (
    "energy_kcal",
    "protein_g",
    "total_fat_g",
    "saturated_fat_g",
    "carbs_g",
    "sugars_g",
    "sodium_mg",
)


def _digit_69_variants(val: float) -> list[float]:
    """Generate candidate values by swapping single '6' <-> '9' digits (common OCR confusion)."""
    s = f"{val:g}"
    variants: list[float] = []
    for idx, ch in enumerate(s):
        if ch in ("6", "9"):
            swapped = s[:idx] + ("6" if ch == "9" else "9") + s[idx + 1 :]
            try:
                variants.append(float(swapped))
            except ValueError:
                pass
    return variants


def _reconcile_nutrient_pair(
    stem: str,
    v_100: float | None,
    v_srv: float | None,
    serving_val: float | None,
) -> tuple[float | None, float | None]:
    """Enforce physical upper bounds and cross-check per-100 vs per-serving OCR values."""
    max_100 = _NUTRIENT_PER_100_MAX.get(stem, 100.0)
    if v_100 is not None and (v_100 < 0 or v_100 > max_100):
        v_100 = None

    if v_srv is not None:
        if v_srv < 0:
            v_srv = None
        elif serving_val is not None and serving_val > 0:
            max_srv = max(1.0, (max_100 * serving_val / 100.0) * 1.05)
            if v_srv > max_srv:
                v_srv = None

    if v_100 is not None and v_srv is not None and serving_val is not None and serving_val > 0:
        expected_srv = (v_100 * serving_val) / 100.0
        tol = max(0.6, expected_srv * 0.20)
        if abs(expected_srv - v_srv) > tol:
            # 1. Dropped decimal in per-100 (e.g. 32 instead of 3.2 when per_serving is 4.3 for 140g)
            if v_100 >= 10.0 and abs(((v_100 / 10.0) * serving_val) / 100.0 - v_srv) <= max(0.5, v_srv * 0.15):
                v_100 = round(v_100 / 10.0, 2)
            # 2. Dropped decimal in per-serving
            elif v_srv >= 10.0 and abs(expected_srv - (v_srv / 10.0)) <= max(0.5, expected_srv * 0.15):
                v_srv = round(v_srv / 10.0, 2)
            else:
                # 3. 6 <-> 9 OCR digit confusion (e.g. '9 | 12' for 200ml -> '6 | 12', or '25 | 9' for 24g -> '25 | 6')
                fixed = False
                for cand_100 in _digit_69_variants(v_100):
                    if 0 <= cand_100 <= max_100:
                        cand_exp = (cand_100 * serving_val) / 100.0
                        if abs(cand_exp - v_srv) <= max(0.4, v_srv * 0.12):
                            v_100 = cand_100
                            fixed = True
                            break
                if not fixed:
                    for cand_srv in _digit_69_variants(v_srv):
                        if abs(expected_srv - cand_srv) <= max(0.4, expected_srv * 0.12):
                            v_srv = cand_srv
                            fixed = True
                            break
                # 4. Zero misread in per-serving when per-100 implies meaningful amount
                if not fixed and v_100 > 0 and v_srv == 0 and expected_srv >= 0.5:
                    v_srv = round(expected_srv, 2)
                # 5. Wildly inconsistent per-serving (e.g. 80.0 vs expected 17.22, or 45.0 vs 1.20)
                elif not fixed and expected_srv > 0 and abs(expected_srv - v_srv) > max(2.0, expected_srv * 0.5):
                    v_srv = round(expected_srv, 2)

    return v_100, v_srv


def _extract_single_100_base_unit(header: str | None) -> str | None:
    """Extract 'g' or 'ml' from a 100-unit header only when unambiguous (not dual '100g/ml')."""
    if not header:
        return None
    norm = normalize_text(header)
    has_g = bool(re.search(r"(?:100\s*g\b|100\s*gr\b|\bg\b|\bgr\b)", norm))
    has_ml = bool(re.search(r"(?:100\s*ml\b|100\s*cc\b|\bml\b|\bcc\b)", norm))
    if has_g and not has_ml:
        return "g"
    if has_ml and not has_g:
        return "ml"
    return None


def _standardize_nutrition_columns(result: dict[str, Any], *, require_explicit_units: bool = True) -> None:
    """Validate physical bounds, reconcile discrepancies, and fill missing *_per_100/*_per_serving."""
    serving_val = result.get("serving_size_value")
    eff_srv = float(serving_val) if serving_val is not None and serving_val > 0 else None
    srv_unit = result.get("serving_size_unit")
    base_unit = result.get("base_unit")

    # Resolve dual/missing base_unit from serving_size_unit only if serving_size_value is valid
    if base_unit is None and eff_srv is not None and srv_unit in ("g", "ml"):
        base_unit = srv_unit
        result["base_unit"] = base_unit

    if require_explicit_units:
        units_compatible = (
            eff_srv is not None
            and base_unit in ("g", "ml")
            and srv_unit in ("g", "ml")
            and base_unit == srv_unit
        )
    else:
        units_compatible = eff_srv is not None and (
            base_unit is None or srv_unit is None or base_unit == srv_unit
        )

    p100_raw = result.get("protein_g_per_100")
    c100_raw = result.get("carbs_g_per_100")
    f100_raw = result.get("total_fat_g_per_100")
    if p100_raw is not None and 10.0 <= float(p100_raw) <= 100.0:
        p_val = float(p100_raw)
        c_val = float(c100_raw or 0.0)
        f_val = float(f100_raw or 0.0)
        macro_sum = p_val + c_val + f_val
        k100_check = result.get("energy_kcal_per_100")
        atw_cur = 4.0 * p_val + 4.0 * c_val + 9.0 * f_val
        atw_div10 = 4.0 * (p_val / 10.0) + 4.0 * c_val + 9.0 * f_val
        atwater_matches_div10 = (
            k100_check is not None
            and float(k100_check) >= 20.0
            and abs(atw_div10 - float(k100_check)) / float(k100_check) <= 0.15
            and abs(atw_cur - float(k100_check)) / float(k100_check) > 0.35
        )
        if macro_sum > 105.0 or atwater_matches_div10:
            result["protein_g_per_100"] = round(p_val / 10.0, 2)
            if units_compatible and result.get("protein_g_per_serving") is not None:
                # Clear per_serving if it was derived from the 10x value so it gets recomputed cleanly
                if abs(float(result["protein_g_per_serving"]) - (p_val * eff_srv / 100.0)) <= 0.5:
                    result["protein_g_per_serving"] = None

    if units_compatible and result.get("energy_kcal_per_100") is not None and result.get("energy_kcal_per_serving") is not None:
        p100 = result.get("protein_g_per_100")
        c100 = result.get("carbs_g_per_100")
        f100 = result.get("total_fat_g_per_100")
        present_macros = sum(1 for m in (p100, c100, f100) if m is not None)
        if present_macros >= 2:
            atwater_100 = 4.0 * float(p100 or 0.0) + 4.0 * float(c100 or 0.0) + 9.0 * float(f100 or 0.0)
            if atwater_100 >= 15.0:
                k100_raw = float(result["energy_kcal_per_100"])
                ksrv_raw = float(result["energy_kcal_per_serving"])
                k100_from_srv = (ksrv_raw * 100.0) / eff_srv
                err_100 = abs(k100_raw - atwater_100) / atwater_100
                err_srv = abs(k100_from_srv - atwater_100) / atwater_100
                if err_srv <= 0.25 and err_100 > 0.35:
                    result["energy_kcal_per_100"] = round(k100_from_srv, 2)

    for stem in _NUTRIENT_STEMS:
        k_100 = f"{stem}_per_100"
        k_srv = f"{stem}_per_serving"
        v_100 = float(result[k_100]) if result.get(k_100) is not None else None
        v_srv = float(result[k_srv]) if result.get(k_srv) is not None else None

        v_100, v_srv = _reconcile_nutrient_pair(stem, v_100, v_srv, eff_srv if units_compatible else None)

        if units_compatible:
            if v_100 is not None and v_srv is None:
                v_srv = round((v_100 * eff_srv) / 100.0, 2)
            elif v_srv is not None and v_100 is None:
                v_100 = round((v_srv * 100.0) / eff_srv, 2)
                max_100 = _NUTRIENT_PER_100_MAX.get(stem, 100.0)
                if v_100 > max_100:
                    v_100 = None
                    v_srv = None

        result[k_100] = v_100
        result[k_srv] = v_srv


def _extract_row_numeric_candidates(row: list[OcrBox]) -> list[tuple[float, float]]:
    """Extract (x_center, numeric_value) candidates from an OCR row."""
    numeric_candidates: list[tuple[float, float]] = []
    for box in row[1:] if len(row) > 1 else row:
        val = _parse_float(box.text, strict_ocr=True)
        if val is not None:
            numeric_candidates.append((box.x_center, val))

    if not numeric_candidates and row:
        # Sometimes label + number are merged in a single OCR box
        nums = _NUMBER_RE.findall(row[0].text)
        for idx, n in enumerate(nums):
            try:
                numeric_candidates.append((row[0].x_center + idx * 10.0, float(_normalize_numeric_str(n))))
            except ValueError:
                pass
    return numeric_candidates


def reparse_nutrients_from_raw_rows(
    raw_rows: Sequence[str],
    serving_size_value: float | None = None,
) -> dict[str, float | None]:
    """Re-extract and reconcile nutrient per-100 / per-serving values from stored OCR raw_rows."""
    out: dict[str, Any] = {"serving_size_value": serving_size_value}
    for stem in _NUTRIENT_STEMS:
        out[f"{stem}_per_100"] = None
        out[f"{stem}_per_serving"] = None

    has_two_col_header = False
    for line in raw_rows:
        norm = normalize_text(str(line))
        if re.search(r"\b100\s*(?:ml|g|gr|cc)\b", norm) and re.search(
            r"(?:\b1\s*p[o0]rc|\bp[o0]r\s*p[o0]rc|\bp[o0]rc\.|\bp[o0]rc[i1l6oó0]n\b)", norm
        ):
            has_two_col_header = True
            break

    for line in raw_rows:
        cells = [c.strip() for c in str(line).split(" | ") if c.strip()]
        if not cells:
            continue
        norm = normalize_text(" ".join(cells))
        stem = _match_nutrient_stem(norm)
        if stem is None:
            continue
        if out[f"{stem}_per_100"] is not None or out[f"{stem}_per_serving"] is not None:
            continue

        # Skip label cell and any standalone unit cell immediately after it (e.g. 'Proteinas | (g | 32 | 4,3')
        data_cells = cells[1:]
        while data_cells and _UNIT_ONLY_RE.match(data_cells[0]):
            data_cells = data_cells[1:]

        parsed_cells: list[tuple[int, float]] = []
        for idx, cell in enumerate(data_cells):
            val = _parse_float(cell, strict_ocr=True)
            if val is not None:
                parsed_cells.append((idx, val))

        if not parsed_cells:
            # Fallback if label + numbers were merged in cells[0]
            nums = _NUMBER_RE.findall(cells[0])
            for idx, n in enumerate(nums):
                try:
                    parsed_cells.append((idx, float(_normalize_numeric_str(n))))
                except ValueError:
                    pass

        if len(parsed_cells) >= 2:
            out[f"{stem}_per_100"] = parsed_cells[0][1]
            out[f"{stem}_per_serving"] = parsed_cells[1][1]
        elif len(parsed_cells) == 1:
            only_idx, only_val = parsed_cells[0]
            # If the first data cell was unreadable OCR noise (e.g. 'Proteinas (g) | E | 9')
            # and the table has 2 columns, the number belongs to the 2nd column (per_serving).
            if has_two_col_header and only_idx == 1 and len(data_cells) >= 2:
                out[f"{stem}_per_serving"] = only_val
            else:
                out[f"{stem}_per_100"] = only_val

    _standardize_nutrition_columns(out, require_explicit_units=False)
    out.pop("serving_size_value", None)
    return out


def _pick_per_100_and_serving_values(
    row: list[OcrBox],
    col_100_x: float | None,
    col_serving_x: float | None,
    col_prepared_x: float | None = None,
) -> tuple[float | None, float | None]:
    """Pick (per_100_value, per_serving_value) from a row based on detected column positions."""
    numeric_candidates = _extract_row_numeric_candidates(row)
    if not numeric_candidates:
        return None, None

    if col_prepared_x is not None and col_serving_x is not None:
        filtered = [
            (x, val)
            for x, val in numeric_candidates
            if abs(x - col_prepared_x) >= abs(x - col_serving_x)
        ]
        if filtered:
            numeric_candidates = filtered

    if len(numeric_candidates) == 1:
        only_x, only_val = numeric_candidates[0]
        if col_100_x is not None and col_serving_x is not None:
            if abs(only_x - col_serving_x) < abs(only_x - col_100_x):
                return None, only_val
            return only_val, None
        if col_serving_x is not None and col_100_x is None:
            return None, only_val
        return only_val, None

    # 2 or more numeric candidates in the row
    if col_100_x is not None and col_serving_x is not None:
        idx_100 = min(range(len(numeric_candidates)), key=lambda i: abs(numeric_candidates[i][0] - col_100_x))
        remaining = [i for i in range(len(numeric_candidates)) if i != idx_100]
        idx_srv = min(remaining, key=lambda i: abs(numeric_candidates[i][0] - col_serving_x))
        return numeric_candidates[idx_100][1], numeric_candidates[idx_srv][1]

    if col_100_x is not None:
        idx_100 = min(range(len(numeric_candidates)), key=lambda i: abs(numeric_candidates[i][0] - col_100_x))
        remaining = [i for i in range(len(numeric_candidates)) if i != idx_100]
        val_srv = numeric_candidates[remaining[0]][1] if remaining else None
        return numeric_candidates[idx_100][1], val_srv

    if col_serving_x is not None:
        idx_srv = min(range(len(numeric_candidates)), key=lambda i: abs(numeric_candidates[i][0] - col_serving_x))
        remaining = [i for i in range(len(numeric_candidates)) if i != idx_srv]
        val_100 = numeric_candidates[remaining[0]][1] if remaining else None
        return val_100, numeric_candidates[idx_srv][1]

    return numeric_candidates[0][1], numeric_candidates[1][1]


def _pick_per_100_value(row: list[OcrBox], col_100_x: float | None) -> float | None:
    """Pick the numeric value closest to the 100g/100ml column, or the first numeric value."""
    val_100, _ = _pick_per_100_and_serving_values(row, col_100_x, None)
    return val_100


def parse_nutrition_from_ocr(raw_result: Sequence[Any] | None) -> dict[str, Any] | None:
    """Parse structured Chilean nutrition facts from RapidOCR output, or return None."""
    boxes = to_ocr_boxes(raw_result)
    hits, mean_conf = score_nutrition_image(boxes)
    if hits < 3:
        return None

    rows = cluster_rows(boxes)
    col_100_x: float | None = None
    col_serving_x: float | None = None
    col_prepared_x: float | None = None
    for row in rows:
        row_norm = normalize_text(" ".join(b.text for b in row))
        if _match_nutrient_stem(row_norm) is not None:
            break
        row_raw = " ".join(b.text for b in row)
        if _COLON_RE.search(row_raw) or _PORCIONES_ENVASE_RE.search(row_norm):
            continue
        for box in row:
            norm = normalize_text(box.text)
            if col_100_x is None and (
                "100 ml" in norm
                or "100ml" in norm
                or "100 g" in norm
                or "100g" in norm
                or "100cc" in norm
                or "100 cc" in norm
            ):
                col_100_x = box.x_center
            elif (
                (col_100_x is not None or col_serving_x is not None)
                and _PREPARED_COL_RE.search(norm)
                and not _PORCION_LABEL_RE.search(norm)
            ):
                if col_prepared_x is None:
                    col_prepared_x = box.x_center
            elif (
                col_serving_x is None
                and (_PORCION_LABEL_RE.search(norm) or "porc." in norm)
                and not _PORCIONES_ENVASE_RE.search(norm)
                and not _COLON_RE.search(box.text)
                and not _SERVING_MEASURE_RE.search(box.text)
                and not _PREPARED_COL_RE.search(norm)
            ):
                col_serving_x = box.x_center

    result: dict[str, Any] = {
        "confidence": mean_conf,
        "keyword_hits": hits,
        "serving_size_text": None,
        "serving_size_value": None,
        "serving_size_unit": None,
        "base_unit": None,
        "servings_per_container": None,
        "energy_kcal_per_100": None,
        "protein_g_per_100": None,
        "total_fat_g_per_100": None,
        "saturated_fat_g_per_100": None,
        "carbs_g_per_100": None,
        "sugars_g_per_100": None,
        "sodium_mg_per_100": None,
        "energy_kcal_per_serving": None,
        "protein_g_per_serving": None,
        "total_fat_g_per_serving": None,
        "saturated_fat_g_per_serving": None,
        "carbs_g_per_serving": None,
        "sugars_g_per_serving": None,
        "sodium_mg_per_serving": None,
        "raw_rows": [" | ".join(b.text for b in r) for r in rows],
    }

    for idx_row, row in enumerate(rows):
        row_text = " ".join(b.text for b in row)
        norm = normalize_text(row_text)

        envase_match = _PORCIONES_ENVASE_RE.search(norm)
        if envase_match:
            # Handle combined lines like "Porción: 1 unidad (140g) / Porciones por envase: 1"
            before_envase = row_text[: envase_match.start()]
            if result["serving_size_value"] is None and _PORCION_LABEL_RE.search(normalize_text(before_envase)):
                meas = _extract_serving_measure(before_envase)
                if meas:
                    parts = _COLON_RE.split(before_envase, maxsplit=1)
                    result["serving_size_text"] = parts[-1].strip(" /|")
                    result["serving_size_value"], result["serving_size_unit"] = meas

            after_envase = row_text[envase_match.end() :]
            after_colon = _COLON_RE.split(after_envase, maxsplit=1)[-1]
            # Strip trailing column header text if merged on the same line (e.g. "5 | 100ml 1porcion")
            after_colon_clean = re.split(r"\b100\s*(?:ml|g|gr|cc)\b", after_colon, flags=re.IGNORECASE)[0]
            val = _parse_float(after_colon_clean)
            if val is not None:
                result["servings_per_container"] = val
            continue

        is_col_header_row = bool(
            re.search(r"\b100\s*(?:ml|g|gr|cc)\b", norm)
            and re.search(r"(?:\b1\s*p[o0]rc|\bp[o0]r\s*p[o0]rc|\bp[o0]rc\.|\bp[o0]rc[i1l6oó0]n\b)", norm)
            and not _COLON_RE.search(row_text)
        )
        if not is_col_header_row and result["serving_size_value"] is None:
            has_porcion_lbl = bool(_PORCION_LABEL_RE.search(norm) or "pordion" in norm)
            combined_serving_text = row_text
            if has_porcion_lbl and idx_row + 1 < len(rows):
                next_text = " ".join(b.text for b in rows[idx_row + 1])
                next_norm = normalize_text(next_text)
                if (
                    not _PORCIONES_ENVASE_RE.search(next_norm)
                    and not _PORCION_LABEL_RE.search(next_norm)
                    and _match_nutrient_stem(next_norm) is None
                    and not re.search(r"\b100\s*(?:ml|g|gr|cc)\b", next_norm)
                    and (_PAREN_MEASURE_RE.search(next_text) or _PREPARED_COL_RE.search(next_norm))
                ):
                    combined_serving_text = f"{row_text} {next_text}"
            meas = _extract_serving_measure(combined_serving_text)
            if (has_porcion_lbl and (_COLON_RE.search(row_text) or meas)) or (
                result["serving_size_text"] is None
                and meas
                and _PAREN_MEASURE_RE.search(row_text)
                and _match_nutrient_stem(norm) is None
            ):
                parts = _COLON_RE.split(combined_serving_text, maxsplit=1)
                text_candidate = parts[-1].strip() if len(parts) > 1 else combined_serving_text.strip()
                if text_candidate:
                    result["serving_size_text"] = text_candidate
                if meas:
                    result["serving_size_value"], result["serving_size_unit"] = meas
                continue

        stem: str | None = None
        if "energia" in norm:
            stem = "energy_kcal"
        elif "proteina" in norm:
            stem = "protein_g"
        elif "grasas totales" in norm:
            stem = "total_fat_g"
        elif "grasas saturadas" in norm:
            stem = "saturated_fat_g"
        elif "hidratos de carbono" in norm or "h. de c." in norm:
            stem = "carbs_g"
        elif "azucares" in norm:
            stem = "sugars_g"
        elif "sodio" in norm:
            stem = "sodium_mg"

        if stem is not None and result[f"{stem}_per_100"] is None and result[f"{stem}_per_serving"] is None:
            v_100, v_srv = _pick_per_100_and_serving_values(
                row, col_100_x, col_serving_x, col_prepared_x
            )
            result[f"{stem}_per_100"] = v_100
            result[f"{stem}_per_serving"] = v_srv

    _standardize_nutrition_columns(result)
    return result


def _is_serving_size_label(norm: str) -> bool:
    """Return True if normalized label refers to serving size (and not a 'por porción' header/value)."""
    if any(tok in norm for tok in ("por porcion", "per serving", "perserving", "por_porcion", "per_serving", "porciones por envase")):
        return False
    return (
        norm in ("porcion", "tamano de porcion", "tamano porcion", "serving size", "servingsize", "serving")
        or norm.startswith("porcion:")
        or norm.startswith("tamano de porcion")
        or norm.startswith("serving size")
    )


def _is_daily_value_key(norm: str) -> bool:
    """Return True if a key/header denotes %DV rather than an absolute amount."""
    return any(tok in norm for tok in ("dailyvalue", "daily_value", "percentdaily", "dvp", "vd%", "%vd", "%dv"))


def _is_per_serving_key(norm: str) -> bool:
    """Return True if a key/header explicitly denotes a per-serving field rather than per-100."""
    if "100" in norm or _is_daily_value_key(norm):
        return False
    return any(
        tok in norm
        for tok in (
            "perserving",
            "per_serving",
            "per serving",
            "porporcion",
            "por_porcion",
            "por porcion",
            "1 porcion",
            "porcion",
        )
    )


def _match_nutrient_stem(norm: str) -> str | None:
    if "energia" in norm or "caloria" in norm or "calories" in norm or "energy" in norm:
        return "energy_kcal"
    if "proteina" in norm or "protein" in norm:
        return "protein_g"
    if "grasas totales" in norm or "grasa total" in norm or "total fat" in norm:
        return "total_fat_g"
    if "grasas saturadas" in norm or "grasa saturada" in norm or "saturated fat" in norm:
        return "saturated_fat_g"
    if (
        "hidratos de carbono" in norm
        or "h. de c." in norm
        or "carbohidrato" in norm
        or "carbohydrate" in norm
        or "carbs" in norm
    ):
        return "carbs_g"
    if "azucares" in norm or "azucar" in norm or "sugar" in norm:
        return "sugars_g"
    if "sodio" in norm or "sodium" in norm:
        return "sodium_mg"
    return None


def _assign_nutrient_field(
    result: dict[str, Any],
    label: str,
    value: Any,
    basis: str = "per_100",
    overwrite: bool = False,
) -> None:
    """Assign a single parsed nutrient value or serving attribute into result dict."""
    norm = normalize_text(label)
    if not norm:
        return

    raw_str = str(value).strip() if value is not None else ""
    if not raw_str:
        return

    if "porciones por envase" in norm or "servings per container" in norm or norm == "servingspercontainer":
        if re.search(r"(?:100\s*(?:g|gr|ml|cc)\b|\bkcal\b|porci[oó]n)", raw_str, re.IGNORECASE):
            return
        val = _parse_float(raw_str)
        if val is not None and 0 < val <= 200 and result["servings_per_container"] is None:
            result["servings_per_container"] = val
        return

    if _is_serving_size_label(norm):
        meas = _extract_serving_measure(raw_str)
        if result["serving_size_text"] is None or (result["serving_size_value"] is None and meas):
            if raw_str not in ("-", "--", "N/A", "n/a"):
                result["serving_size_text"] = raw_str
            if meas:
                result["serving_size_value"], result["serving_size_unit"] = meas
        return

    if _is_daily_value_key(norm):
        return

    effective_basis = "per_serving" if (basis == "per_serving" or _is_per_serving_key(norm)) else "per_100"

    if not isinstance(value, (int, float)) and re.match(
        r"^\s*(?:por(?:\s+cada)?|per)\s+(?:100(?![0-9.,])|porci[oó]n\b|serving\b)",
        raw_str,
        re.IGNORECASE,
    ):
        return

    num = float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else _parse_float(raw_str)
    if num is None:
        return

    stem = _match_nutrient_stem(norm)
    if stem is not None:
        target_key = f"{stem}_{effective_basis}"
        if overwrite or result.get(target_key) is None:
            result[target_key] = num


def _is_100_header(header: str) -> bool:
    norm = normalize_text(header)
    return "100" in norm


def _is_serving_header(header: str) -> bool:
    norm = normalize_text(header)
    if "100" in norm or "envase" in norm or "container" in norm or _is_daily_value_key(norm):
        return False
    return "porcion" in norm or "serving" in norm or _extract_serving_measure(header) is not None


_PER_100_KEYS = (
    "per100",
    "per100g",
    "per100ml",
    "per_100",
    "per_100g",
    "per_100ml",
    "valuePer100",
    "amountPer100",
    "per100Value",
)

_PER_SERVING_KEYS = (
    "perServing",
    "per_serving",
    "porPorcion",
    "por_porcion",
    "valuePerServing",
    "amountPerServing",
    "perServingValue",
)

_GENERIC_VALUE_KEYS = ("amount", "value", "displayValue", "val")

_NUTRIENT_LEAF_SKIP_KEYS = frozenset(
    {
        "name",
        "nutrient",
        "nutrientName",
        "displayName",
        "label",
        "title",
        "header",
        "column",
        "unit",
        "dvp",
        "dailyValue",
        "percentDailyValue",
        *_PER_SERVING_KEYS,
        *_PER_100_KEYS,
        *_GENERIC_VALUE_KEYS,
    }
)


def _unwrap_scalar(val: Any) -> Any:
    """Extract scalar nutrient amount from a value or nested {'amount': ...} dict."""
    if val is None:
        return None
    if not isinstance(val, (dict, list)):
        return val
    if isinstance(val, dict):
        for k in (*_PER_100_KEYS, *_PER_SERVING_KEYS, *_GENERIC_VALUE_KEYS):
            if k in val and val[k] is not None and not isinstance(val[k], (dict, list)):
                return val[k]
    return None


def _extract_values_from_node(node: dict[str, Any]) -> tuple[Any, Any, bool]:
    """Return (per_100_value, per_serving_value, matched_structured_field) from a nutrient dict."""
    per_100_val: Any = None
    per_serving_val: Any = None
    matched = False

    for key in _PER_100_KEYS:
        if key in node and node[key] is not None:
            scalar = _unwrap_scalar(node[key])
            if scalar is not None:
                per_100_val = scalar
                matched = True
                break

    for key in _PER_SERVING_KEYS:
        if key in node and node[key] is not None:
            scalar = _unwrap_scalar(node[key])
            if scalar is not None:
                per_serving_val = scalar
                matched = True
                break

    for list_key in ("values", "columns", "amounts"):
        items = node.get(list_key)
        if isinstance(items, list) and items:
            dict_items = [it for it in items if isinstance(it, dict)]
            if dict_items:
                has_headers = False
                for it in dict_items:
                    hdr = (
                        it.get("header")
                        or it.get("label")
                        or it.get("name")
                        or it.get("column")
                        or it.get("unit")
                        or ""
                    )
                    if isinstance(hdr, str) and hdr:
                        has_headers = True
                        if per_100_val is None and _is_100_header(hdr):
                            scalar = _unwrap_scalar(it)
                            if scalar is not None:
                                per_100_val = scalar
                                matched = True
                        elif per_serving_val is None and _is_serving_header(hdr):
                            scalar = _unwrap_scalar(it)
                            if scalar is not None:
                                per_serving_val = scalar
                                matched = True
                if has_headers:
                    matched = True

    if not matched:
        for key in _GENERIC_VALUE_KEYS:
            if key in node and node[key] is not None:
                scalar = _unwrap_scalar(node[key])
                if scalar is not None:
                    per_100_val = scalar
                    matched = True
                    break

    return per_100_val, per_serving_val, matched


def parse_nutrition_from_structured(nutrition_facts: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize structured nutrition facts from __NEXT_DATA__ or HTML <table> to the DB schema."""
    if not nutrition_facts or not isinstance(nutrition_facts, dict):
        return None

    result: dict[str, Any] = {
        "confidence": 1.0,
        "keyword_hits": 0,
        "serving_size_text": None,
        "serving_size_value": None,
        "serving_size_unit": None,
        "base_unit": None,
        "servings_per_container": None,
        "energy_kcal_per_100": None,
        "protein_g_per_100": None,
        "total_fat_g_per_100": None,
        "saturated_fat_g_per_100": None,
        "carbs_g_per_100": None,
        "sugars_g_per_100": None,
        "sodium_mg_per_100": None,
        "energy_kcal_per_serving": None,
        "protein_g_per_serving": None,
        "total_fat_g_per_serving": None,
        "saturated_fat_g_per_serving": None,
        "carbs_g_per_serving": None,
        "sugars_g_per_serving": None,
        "sodium_mg_per_serving": None,
        "raw_rows": [],
    }

    direct_keys = (
        "serving_size_text",
        "serving_size_value",
        "serving_size_unit",
        "base_unit",
        "servings_per_container",
        "energy_kcal_per_100",
        "protein_g_per_100",
        "total_fat_g_per_100",
        "saturated_fat_g_per_100",
        "carbs_g_per_100",
        "sugars_g_per_100",
        "sodium_mg_per_100",
        "energy_kcal_per_serving",
        "protein_g_per_serving",
        "total_fat_g_per_serving",
        "saturated_fat_g_per_serving",
        "carbs_g_per_serving",
        "sugars_g_per_serving",
        "sodium_mg_per_serving",
    )
    for k in direct_keys:
        if k in nutrition_facts and nutrition_facts[k] is not None:
            if k in ("serving_size_text", "serving_size_unit", "base_unit"):
                result[k] = str(nutrition_facts[k])
            else:
                result[k] = _parse_float(str(nutrition_facts[k]))

    if result["serving_size_text"] and (result["serving_size_value"] is None or result["serving_size_unit"] is None):
        meas = _extract_serving_measure(result["serving_size_text"])
        if meas:
            if result["serving_size_value"] is None:
                result["serving_size_value"] = meas[0]
            if result["serving_size_unit"] is None:
                result["serving_size_unit"] = meas[1]

    # 1. Handle HTML DOM table structure: {"headers": [...], "rows": [...]}
    headers = list(nutrition_facts.get("headers")) if isinstance(nutrition_facts.get("headers"), list) else []
    rows = list(nutrition_facts.get("rows")) if isinstance(nutrition_facts.get("rows"), list) else []
    if rows:
        # If headers was empty, check if rows[0] is actually a header row
        if not headers and isinstance(rows[0], dict) and "nutrient" in rows[0] and "values" in rows[0]:
            first_vals = rows[0]["values"] if isinstance(rows[0]["values"], list) else [rows[0]["values"]]
            if any(isinstance(v, str) and (_is_100_header(v) or _is_serving_header(v)) for v in first_vals):
                headers = [str(rows[0]["nutrient"]), *[str(v) for v in first_vals]]
                rows = rows[1:]

        col_100_key: str | None = None
        header_100_pos: int | None = None
        col_serving_key: str | None = None
        header_serving_pos: int | None = None
        for idx, h in enumerate(headers):
            if isinstance(h, str):
                if col_100_key is None and _is_100_header(h):
                    col_100_key = h
                    header_100_pos = idx
                    if result.get("base_unit") is None:
                        inferred_base = _extract_single_100_base_unit(h)
                        if inferred_base is not None:
                            result["base_unit"] = inferred_base
                elif col_serving_key is None and _is_serving_header(h):
                    col_serving_key = h
                    header_serving_pos = idx
                    if result.get("serving_size_value") is None or result.get("serving_size_unit") is None:
                        meas = _extract_serving_measure(h)
                        if meas:
                            if result.get("serving_size_value") is None:
                                result["serving_size_value"] = meas[0]
                            if result.get("serving_size_unit") is None:
                                result["serving_size_unit"] = meas[1]

        for row in rows:
            if not isinstance(row, dict):
                continue
            if "nutrient" in row and "values" in row:
                label = str(row["nutrient"])
                norm_label = normalize_text(label)
                vals = row["values"]
                val_list = vals if isinstance(vals, list) else [vals]

                if _is_serving_size_label(norm_label) or "porciones por envase" in norm_label or "servings per container" in norm_label:
                    for candidate in val_list:
                        _assign_nutrient_field(result, label, candidate)
                    chosen = val_list[0] if val_list else ""
                    result["raw_rows"].append(f"{label} | {chosen}")
                    continue

                chosen_100: Any = None
                chosen_srv: Any = None
                if val_list:
                    has_label_col = (
                        len(headers) > len(val_list)
                        and not _is_100_header(headers[0])
                        and not _is_serving_header(headers[0])
                    )
                    offset = 1 if has_label_col else 0

                    if header_100_pos is not None:
                        val_idx = min(max(0, header_100_pos - offset), len(val_list) - 1)
                        chosen_100 = val_list[val_idx] if val_idx < len(val_list) else None
                    elif header_serving_pos is None:
                        chosen_100 = val_list[0]

                    if header_serving_pos is not None:
                        srv_idx = min(max(0, header_serving_pos - offset), len(val_list) - 1)
                        chosen_srv = val_list[srv_idx] if srv_idx < len(val_list) else None
                    elif header_100_pos is not None and len(val_list) >= 2:
                        val_100_idx = min(max(0, header_100_pos - offset), len(val_list) - 1)
                        other_indices = [i for i in range(len(val_list)) if i != val_100_idx]
                        if other_indices:
                            chosen_srv = val_list[other_indices[0]]

                display_val = chosen_100 if chosen_100 is not None else (chosen_srv if chosen_srv is not None else "")
                result["raw_rows"].append(f"{label} | {display_val}")
                if chosen_100 is not None:
                    _assign_nutrient_field(result, label, chosen_100, basis="per_100")
                if chosen_srv is not None:
                    _assign_nutrient_field(result, label, chosen_srv, basis="per_serving")
            else:
                keys = list(row.keys())
                if len(keys) >= 2:
                    label_val = str(row[keys[0]])
                    norm_label = normalize_text(label_val)

                    if _is_serving_size_label(norm_label) or "porciones por envase" in norm_label or "servings per container" in norm_label:
                        for k in keys[1:]:
                            _assign_nutrient_field(result, label_val, row[k])
                        result["raw_rows"].append(f"{label_val} | {row[keys[1]]}")
                        continue

                    target_100: Any = None
                    target_srv: Any = None
                    if col_100_key and col_100_key in row:
                        target_100 = row[col_100_key]
                    else:
                        per_100_candidates = [row[k] for k in keys[1:] if _is_100_header(k)]
                        if per_100_candidates:
                            target_100 = per_100_candidates[0]

                    if col_serving_key and col_serving_key in row:
                        target_srv = row[col_serving_key]
                    else:
                        per_srv_candidates = [row[k] for k in keys[1:] if _is_serving_header(k)]
                        if per_srv_candidates:
                            target_srv = per_srv_candidates[0]

                    if target_100 is None and target_srv is None:
                        target_100 = row[keys[1]]

                    display_val = target_100 if target_100 is not None else target_srv
                    result["raw_rows"].append(f"{label_val} | {display_val}")
                    if target_100 is not None:
                        _assign_nutrient_field(result, label_val, target_100, basis="per_100")
                    if target_srv is not None:
                        _assign_nutrient_field(result, label_val, target_srv, basis="per_serving")

    # 2. Recursively walk nested __NEXT_DATA__ / IDML dicts and lists
    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            name_val = (
                node.get("name")
                or node.get("nutrient")
                or node.get("nutrientName")
                or node.get("displayName")
                or node.get("label")
                or node.get("title")
            )
            matched_leaf = False
            if isinstance(name_val, str) and not _is_daily_value_key(normalize_text(name_val)):
                per_100_val, per_srv_val, matched_leaf = _extract_values_from_node(node)
                if per_100_val is not None:
                    result["raw_rows"].append(f"{name_val} | {per_100_val}")
                    _assign_nutrient_field(result, name_val, per_100_val, basis="per_100", overwrite=True)
                if per_srv_val is not None:
                    if per_100_val is None:
                        result["raw_rows"].append(f"{name_val} | {per_srv_val}")
                    _assign_nutrient_field(result, name_val, per_srv_val, basis="per_serving", overwrite=True)

            for k, v in node.items():
                if k in ("headers", "rows") or k in direct_keys:
                    continue
                if matched_leaf and k in (*_NUTRIENT_LEAF_SKIP_KEYS, "values", "columns", "amounts"):
                    continue
                norm_k = normalize_text(str(k))
                if isinstance(v, (dict, list)):
                    if not _is_daily_value_key(norm_k):
                        _walk(v)
                elif v is not None and k not in _NUTRIENT_LEAF_SKIP_KEYS:
                    basis = "per_serving" if _is_per_serving_key(norm_k) else "per_100"
                    _assign_nutrient_field(result, str(k), v, basis=basis)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(nutrition_facts)
    _standardize_nutrition_columns(result)

    populated = sum(
        1
        for stem in _NUTRIENT_STEMS
        if result[f"{stem}_per_100"] is not None or result[f"{stem}_per_serving"] is not None
    )
    if populated == 0:
        return None

    result["keyword_hits"] = populated
    return result


def compute_protein_economics_detailed(
    protein_g_per_100: float | None,
    net_content_value: float | None,
    price_current: int | float | None,
    protein_g_per_serving: float | None = None,
    serving_size_value: float | None = None,
    servings_per_container: float | None = None,
    *,
    base_unit: str | None = None,
    net_content_unit: str | None = None,
    serving_size_unit: str | None = None,
    name: str | None = None,
    category_slug: str | None = None,
) -> tuple[float | None, float | None, Any]:
    """Return (total_protein_g_package, clp_per_gram_protein, EdibleContentResolution).

    Prioritizes declared edible content (drained weight / nutrition table serving_size *
    servings_per_container) with empirical guardrails, and returns (None, None, resolution)
    when the product's edible content is marked 'doubtful'.
    """
    from worker.edible_content import resolve_edible_net_content

    eff_prot_100 = float(protein_g_per_100) if protein_g_per_100 is not None else None
    eff_prot_srv = float(protein_g_per_serving) if protein_g_per_serving is not None else None
    eff_srv_size = float(serving_size_value) if serving_size_value is not None else None
    eff_srv_count = float(servings_per_container) if servings_per_container is not None else None
    raw_net = float(net_content_value) if net_content_value is not None else None

    units_enforced = any(u is not None for u in (base_unit, net_content_unit, serving_size_unit))

    if (eff_prot_100 is None or eff_prot_100 <= 0) and eff_prot_srv and eff_prot_srv > 0 and eff_srv_size and eff_srv_size > 0:
        if not units_enforced or (serving_size_unit in ("g", "ml") and (base_unit is None or base_unit == serving_size_unit)):
            eff_prot_100 = (eff_prot_srv * 100.0) / eff_srv_size
            if base_unit is None and serving_size_unit in ("g", "ml"):
                base_unit = serving_size_unit

    resolution = resolve_edible_net_content(
        name=name,
        category_slug=category_slug,
        net_content_value=raw_net,
        net_content_unit=net_content_unit,
        serving_size_value=eff_srv_size,
        serving_size_unit=serving_size_unit,
        servings_per_container=eff_srv_count,
        base_unit=base_unit,
    )

    if resolution.status == "doubtful":
        return None, None, resolution

    eff_net = resolution.value
    eff_net_unit = resolution.unit

    total_protein: float | None = None
    can_use_per_100 = (
        eff_prot_100 is not None
        and eff_prot_100 > 0
        and eff_net is not None
        and eff_net > 0
        and (
            not units_enforced
            or (eff_net_unit in ("g", "ml") and (base_unit == eff_net_unit or (base_unit is None and eff_prot_100 <= 100.0)))
        )
    )
    if can_use_per_100:
        total_protein = round((eff_prot_100 * eff_net) / 100.0, 2)
    elif eff_prot_srv and eff_prot_srv > 0 and eff_srv_count and eff_srv_count > 0:
        cand_total = round(eff_prot_srv * eff_srv_count, 2)
        if eff_net is not None and eff_net > 0 and eff_net_unit == "g" and cand_total > eff_net * 1.05:
            cand_total = None
        total_protein = cand_total

    if total_protein is not None and eff_net is not None and eff_net > 0 and eff_net_unit == "g":
        if total_protein > eff_net * 1.05:
            return None, None, resolution

    if total_protein is None or total_protein <= 0:
        return None, None, resolution

    if not price_current or price_current <= 0:
        return total_protein, None, resolution

    clp_per_g = round(float(price_current) / total_protein, 2)
    return total_protein, clp_per_g, resolution


def compute_protein_economics(
    protein_g_per_100: float | None,
    net_content_value: float | None,
    price_current: int | float | None,
    protein_g_per_serving: float | None = None,
    serving_size_value: float | None = None,
    servings_per_container: float | None = None,
    *,
    base_unit: str | None = None,
    net_content_unit: str | None = None,
    serving_size_unit: str | None = None,
    name: str | None = None,
    category_slug: str | None = None,
) -> tuple[float | None, float | None]:
    """Return (total_protein_g_package, clp_per_gram_protein).

    Validates unit compatibility when unit parameters are provided; returns (None, None)
    if units required for the calculation route are missing/incompatible or if edible
    content is marked 'doubtful'.
    """
    total_protein, clp_per_g, _ = compute_protein_economics_detailed(
        protein_g_per_100,
        net_content_value,
        price_current,
        protein_g_per_serving=protein_g_per_serving,
        serving_size_value=serving_size_value,
        servings_per_container=servings_per_container,
        base_unit=base_unit,
        net_content_unit=net_content_unit,
        serving_size_unit=serving_size_unit,
        name=name,
        category_slug=category_slug,
    )
    return total_protein, clp_per_g


def compute_caloric_efficiency(
    protein_g_per_100: float | None,
    energy_kcal_per_100: float | None,
    *,
    protein_g_per_serving: float | None = None,
    energy_kcal_per_serving: float | None = None,
) -> tuple[float | None, float | None, float | None]:
    """Return (protein_kcal_pct, protein_per_100_kcal, kcal_for_20g_protein).

    Uses per-100g/ml values when both are available, falling back to per-serving values.
    """
    prot: float | None = None
    kcal: float | None = None

    if protein_g_per_100 is not None and energy_kcal_per_100 is not None and float(energy_kcal_per_100) > 0:
        prot = float(protein_g_per_100)
        kcal = float(energy_kcal_per_100)
    elif protein_g_per_serving is not None and energy_kcal_per_serving is not None and float(energy_kcal_per_serving) > 0:
        prot = float(protein_g_per_serving)
        kcal = float(energy_kcal_per_serving)

    if prot is None or kcal is None or kcal <= 0 or prot < 0:
        return None, None, None

    raw_pct = (prot * 4.0 / kcal) * 100.0
    protein_kcal_pct = round(min(100.0, max(0.0, raw_pct)), 1)
    protein_per_100_kcal = round(min(25.0, (prot / kcal) * 100.0), 2)
    kcal_for_20g = round((20.0 / prot) * kcal, 1) if prot > 0 else None
    return protein_kcal_pct, protein_per_100_kcal, kcal_for_20g


def validate_nutrition_physics(
    parsed: dict[str, Any] | None,
    *,
    min_confidence: float = 0.85,
    require_energy_or_serving: bool = True,
) -> tuple[bool, list[str]]:
    """Validate physical/caloric coherence of a parsed nutrition dict."""
    if not parsed:
        return False, ["empty_parsed"]

    reasons: list[str] = []
    conf = parsed.get("confidence")
    if conf is not None and float(conf) < min_confidence:
        reasons.append(f"low_confidence:{float(conf):.3f}")

    p100 = parsed.get("protein_g_per_100")
    psrv = parsed.get("protein_g_per_serving")
    if p100 is None and psrv is None:
        reasons.append("missing_protein")

    k100 = parsed.get("energy_kcal_per_100")
    srv = parsed.get("serving_size_value")
    if require_energy_or_serving and k100 is None and srv is None:
        reasons.append("missing_energy_and_serving")

    c100 = parsed.get("carbs_g_per_100")
    f100 = parsed.get("total_fat_g_per_100")
    if p100 is not None:
        if float(p100) >= 98.0:
            reasons.append(f"implausible_protein_100g:{float(p100):.1f}")
        macro_sum = float(p100) + float(c100 or 0.0) + float(f100 or 0.0)
        if macro_sum > 105.0:
            reasons.append(f"macro_sum_exceeds_100g:{macro_sum:.1f}")
        if k100 is not None and float(k100) >= 20.0 and float(p100) > 0:
            min_prot_kcal = 4.0 * float(p100)
            if min_prot_kcal > float(k100) * 1.35 + 15.0:
                reasons.append(f"protein_kcal_exceeds_energy:{min_prot_kcal:.1f}_vs_{float(k100):.1f}")

    present_macros = sum(1 for m in (p100, c100, f100) if m is not None)
    if k100 is not None and float(k100) >= 20.0 and present_macros >= 2:
        atwater = 4.0 * float(p100 or 0.0) + 4.0 * float(c100 or 0.0) + 9.0 * float(f100 or 0.0)
        rel_err = abs(atwater - float(k100)) / max(float(k100), 20.0)
        if rel_err > 0.35:
            reasons.append(f"atwater_mismatch:{atwater:.1f}_vs_{float(k100):.1f}")

    if p100 is not None and psrv is not None and srv is not None and float(srv) > 0:
        exp_psrv = (float(p100) * float(srv)) / 100.0
        if abs(exp_psrv - float(psrv)) > max(1.5, exp_psrv * 0.25):
            reasons.append(f"protein_serving_mismatch:{float(psrv):.1f}_vs_{exp_psrv:.1f}")

    return len(reasons) == 0, reasons


def score_nutrition_candidate(parsed: dict[str, Any] | None) -> tuple[int, int, int, int, float, int]:
    """Return comparable quality tuple (higher is better) for OCR pass selection."""
    if not parsed:
        return (0, 0, 0, 0, -999.0, 0)
    is_valid, _ = validate_nutrition_physics(parsed)
    has_prot = 1 if (parsed.get("protein_g_per_100") is not None or parsed.get("protein_g_per_serving") is not None) else 0
    has_kcal = 1 if parsed.get("energy_kcal_per_100") is not None else 0
    has_srv = 1 if parsed.get("serving_size_value") is not None else 0
    hits = int(parsed.get("keyword_hits") or 0)

    neg_err = -1.0
    p100 = parsed.get("protein_g_per_100")
    c100 = parsed.get("carbs_g_per_100")
    f100 = parsed.get("total_fat_g_per_100")
    k100 = parsed.get("energy_kcal_per_100")
    if k100 is not None and float(k100) >= 20.0 and sum(1 for m in (p100, c100, f100) if m is not None) >= 2:
        atwater = 4.0 * float(p100 or 0.0) + 4.0 * float(c100 or 0.0) + 9.0 * float(f100 or 0.0)
        neg_err = -abs(atwater - float(k100)) / max(float(k100), 20.0)

    return (1 if is_valid else 0, has_prot, has_kcal, has_srv, neg_err, hits)
