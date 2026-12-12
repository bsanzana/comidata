"""Parallel local OCR lane using RapidOCR + selective 2nd-pass (2x/rotation + Tesseract spa)."""

from __future__ import annotations

import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from rapidocr_onnxruntime import RapidOCR

try:
    import pytesseract
except ImportError:  # pragma: no cover - optional outside worker container
    pytesseract = None  # type: ignore[assignment]

from worker.config import WorkerConfig
from worker.db_repo import WorkerRepository
from worker.nutrition_parser import (
    compute_protein_economics,
    parse_nutrition_from_ocr,
    score_nutrition_candidate,
    validate_nutrition_physics,
)

logger = logging.getLogger("worker.ocr")
_thread_local = threading.local()

_NUTRITION_HINT_RE = re.compile(
    r"(nutrici|porci|energ|kcal|prote[ií]n|grasa|sodio|carbohidr|az[uú]car|100\s*(?:g|ml)|valores?\s+diarios?|informaci[oó]n)",
    re.IGNORECASE,
)


def _get_ocr_engine() -> RapidOCR:
    engine = getattr(_thread_local, "ocr", None)
    if engine is None:
        intra = max(1, int(os.getenv("ORT_INTRA_OP_NUM_THREADS", "2")))
        inter = max(1, int(os.getenv("ORT_INTER_OP_NUM_THREADS", "1")))
        engine = RapidOCR(
            intra_op_num_threads=intra,
            inter_op_num_threads=inter,
        )
        _thread_local.ocr = engine
    return engine


def _should_run_second_pass(raw_result: Any, parsed: dict[str, Any] | None) -> bool:
    """Only spend CPU on 2x/Tesseract/rotation passes when Pass 1 saw nutrition clues or dense text."""
    if parsed is not None:
        return True
    if not raw_result:
        return False
    if len(raw_result) >= 8:
        return True
    combined = " ".join(str(item[1]) for item in raw_result if len(item) >= 2 and item[1])
    return bool(_NUTRITION_HINT_RE.search(combined))


def _tesseract_to_ocr_boxes(img: Image.Image) -> list[Any]:
    """Run Tesseract (spa) and convert word boxes into RapidOCR-compatible tuples."""
    if pytesseract is None:
        return []
    try:
        data = pytesseract.image_to_data(img, lang="spa", config="--psm 6", output_type=pytesseract.Output.DICT)
    except Exception:
        return []

    boxes: list[Any] = []
    n = len(data.get("text", []))
    for i in range(n):
        txt = (data["text"][i] or "").strip()
        if not txt:
            continue
        try:
            conf_raw = float(data["conf"][i])
        except (TypeError, ValueError):
            conf_raw = -1.0
        if conf_raw < 0:
            continue
        x = int(data["left"][i])
        y = int(data["top"][i])
        w = int(data["width"][i])
        h = int(data["height"][i])
        poly = [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
        boxes.append((poly, txt, min(1.0, max(0.0, conf_raw / 100.0))))
    return boxes


def _crop_white_nutrition_region(rgb: Image.Image) -> Image.Image:
    """Crop the bright white/gray neutral nutrition table box when surrounded by colored packaging."""
    arr = np.asarray(rgb)
    if arr.ndim != 3 or arr.shape[2] < 3:
        return rgb
    max_c = arr.max(axis=2).astype(np.int16)
    min_c = arr.min(axis=2).astype(np.int16)
    bright = (arr[:, :, 0] > 165) & (arr[:, :, 1] > 165) & (arr[:, :, 2] > 165) & ((max_c - min_c) < 45)
    frac = float(bright.mean())
    # Only crop if a distinct white table box occupies between 3% and 78% of the image
    if frac < 0.03 or frac > 0.78:
        return rgb
    ys, xs = np.where(bright)
    if len(ys) < 100:
        return rgb
    y0 = max(0, int(np.percentile(ys, 1)) - 20)
    y1 = min(arr.shape[0], int(np.percentile(ys, 99)) + 20)
    x0 = max(0, int(np.percentile(xs, 1)) - 20)
    x1 = min(arr.shape[1], int(np.percentile(xs, 99)) + 20)
    if (x1 - x0) < 80 or (y1 - y0) < 80:
        return rgb
    return rgb.crop((x0, y0, x1, y1))


def _enhance_image_2x(img_path: Path, crop_white_box: bool = True) -> Image.Image:
    with Image.open(img_path) as im:
        rgb = ImageOps.exif_transpose(im).convert("RGB")
        if crop_white_box:
            rgb = _crop_white_nutrition_region(rgb)
        w, h = rgb.size
        upscaled = rgb.resize((max(1, w * 2), max(1, h * 2)), Image.Resampling.LANCZOS)
        gray = upscaled.convert("L")
        contrasted = ImageOps.autocontrast(gray, cutoff=2)
        return ImageEnhance.Sharpness(contrasted).enhance(1.5).convert("RGB")


def _run_selective_second_pass(
    engine: RapidOCR,
    img_path: Path,
    pass1_parsed: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Try 2x enhanced RapidOCR, Tesseract (spa), and 90/270 rotations when Pass 1 fails physics."""
    candidates: list[dict[str, Any]] = [pass1_parsed] if pass1_parsed else []

    try:
        enhanced = _enhance_image_2x(img_path)
    except Exception as exc:
        logger.debug("Image enhancement failed for %s: %s", img_path, exc)
        return pass1_parsed

    # 2A: RapidOCR on 2x enhanced image
    try:
        raw_2x, _ = engine(np.asarray(enhanced))
        p_2x = parse_nutrition_from_ocr(raw_2x)
        if p_2x:
            candidates.append(p_2x)
    except Exception as exc:
        logger.debug("RapidOCR 2x failed for %s: %s", img_path, exc)

    # 2B: Tesseract (spa) on 2x grayscale image
    gray_2x = enhanced.convert("L")
    tess_boxes = _tesseract_to_ocr_boxes(gray_2x)
    if tess_boxes:
        p_tess = parse_nutrition_from_ocr(tess_boxes)
        if p_tess:
            candidates.append(p_tess)

    best_so_far = max(candidates, key=score_nutrition_candidate) if candidates else None
    best_ok, _ = validate_nutrition_physics(best_so_far)

    # 2C: Try 90/270 rotations if still invalid or missing table
    if not best_ok:
        for angle in (90, 270):
            try:
                rot = enhanced.rotate(angle, expand=True)
                raw_rot, _ = engine(np.asarray(rot))
                p_rot = parse_nutrition_from_ocr(raw_rot)
                if p_rot:
                    candidates.append(p_rot)
                    ok_rot, _ = validate_nutrition_physics(p_rot)
                    if ok_rot:
                        break
            except Exception:
                continue

    return max(candidates, key=score_nutrition_candidate) if candidates else None


def _process_product_ocr(repo: WorkerRepository, cfg: WorkerConfig, prod: dict) -> None:
    product_id = int(prod["id"])
    sku = prod["sku"]
    prod_name = prod.get("name")
    repo.update_worker_status(
        "ocr_lane",
        "running",
        f"Running OCR on {sku}",
        current_product_id=product_id,
    )
    engine = _get_ocr_engine()

    best_match = None
    best_score = (0, 0, 0, 0, -999.0, 0)
    best_image_id = None
    best_raw_text = ""

    for img in prod["downloaded_images"]:
        img_path = cfg.image_dir / img["local_path"]
        if not img_path.exists():
            continue
        try:
            raw_result, _ = engine(str(img_path))
        except Exception as exc:
            logger.warning("OCR error on %s: %s", img_path, exc)
            continue

        parsed = parse_nutrition_from_ocr(raw_result)
        is_valid, _ = validate_nutrition_physics(parsed)
        has_complete_pass1 = (
            is_valid
            and parsed is not None
            and parsed.get("energy_kcal_per_100") is not None
            and parsed.get("serving_size_value") is not None
            and parsed.get("protein_g_per_serving") is not None
            and int(parsed.get("keyword_hits") or 0) >= 6
            and not (
                prod.get("net_content_unit") == "g"
                and parsed.get("serving_size_unit") == "ml"
            )
        )

        if not has_complete_pass1 and _should_run_second_pass(raw_result, parsed):
            parsed = _run_selective_second_pass(engine, img_path, parsed)
            is_valid, _ = validate_nutrition_physics(parsed)

        if not parsed or not is_valid:
            continue

        score = score_nutrition_candidate(parsed)
        if best_match is None or score > best_score:
            best_match = parsed
            best_score = score
            best_image_id = int(img["id"])
            best_raw_text = "\n".join(parsed.get("raw_rows") or [])
            if int(parsed.get("keyword_hits") or 0) >= 6 and parsed.get("energy_kcal_per_100") is not None:
                break

    if best_match is None or best_image_id is None:
        repo.mark_ocr_status(product_id, "no_table_found")
        repo.update_worker_status("ocr_lane", "running", f"No table found for {sku}", items_delta=1)
        repo.record_pipeline_event(
            "ocr_lane",
            "ocr_no_table",
            f"Sin tabla nutricional en imágenes ({sku})",
            product_id=product_id,
            sku=sku,
            product_name=prod_name,
        )
        return

    if not best_match.get("base_unit") and prod.get("net_content_unit") in ("g", "ml"):
        best_match["base_unit"] = prod["net_content_unit"]

    total_prot, clp_per_g = compute_protein_economics(
        best_match.get("protein_g_per_100"),
        float(prod["net_content_value"]) if prod.get("net_content_value") is not None else None,
        prod.get("price_current"),
        protein_g_per_serving=best_match.get("protein_g_per_serving"),
        serving_size_value=best_match.get("serving_size_value"),
        servings_per_container=best_match.get("servings_per_container"),
        base_unit=best_match.get("base_unit"),
        net_content_unit=prod.get("net_content_unit"),
        serving_size_unit=best_match.get("serving_size_unit"),
        name=prod.get("name"),
        category_slug=prod.get("category_slug"),
    )
    new_status = repo.save_ocr_result(
        product_id=product_id,
        image_id=best_image_id,
        parsed=best_match,
        total_protein=total_prot,
        clp_per_g=clp_per_g,
        raw_text=best_raw_text,
    )
    repo.update_worker_status("ocr_lane", "running", f"Extracted nutrition for {sku}", items_delta=1)
    prot_100 = best_match.get("protein_g_per_100")
    clp_msg = f" · ${clp_per_g}/g" if clp_per_g is not None else ""
    prot_msg = f" ({prot_100}g/100)" if prot_100 is not None else ""
    repo.record_pipeline_event(
        "ocr_lane",
        "ocr_done",
        f"Tabla extraída{prot_msg}{clp_msg}",
        product_id=product_id,
        sku=sku,
        product_name=prod_name,
    )


def run_ocr_lane(repo: WorkerRepository, cfg: WorkerConfig, stop_event: threading.Event) -> None:
    """Continuously run RapidOCR on products whose gallery images are downloaded."""
    repo.update_worker_status("ocr_lane", "running", "Idle")

    with ThreadPoolExecutor(max_workers=cfg.ocr_workers) as pool:
        while not stop_event.is_set():
            claimed = []
            for _ in range(cfg.ocr_workers):
                prod = repo.claim_pending_ocr_product()
                if not prod:
                    break
                claimed.append(prod)

            if not claimed:
                repo.update_worker_status("ocr_lane", "idle", "Waiting for downloaded galleries")
                stop_event.wait(cfg.idle_poll_s)
                continue

            futures = [pool.submit(_process_product_ocr, repo, cfg, p) for p in claimed]
            for fut in futures:
                fut.result()
