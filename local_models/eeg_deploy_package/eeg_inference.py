"""
eeg_inference.py - EEG waveform-image similarity classifier (academic research prototype).

    from eeg_inference import load, predict_eeg
    load()
    result = predict_eeg([("page1.png", image_bytes)], sensitivity_uv_per_mm=7,
                         paper_speed_mm_per_s=30, page_seconds=10, montage="bipolar")

NOT a diagnostic tool. Output = similarity to one small research dataset.
"""
import base64
import json
import os

import cv2
import joblib
import numpy as np
import pandas as pd
from scipy.signal import find_peaks, welch

_HERE = os.path.dirname(os.path.abspath(__file__))
MODEL_FILE = "eeg_image_model_v2.joblib"
CONFIG_FILE = "eeg_image_model_v2_config.json"
_MODEL, _CFG, PREP, FEAT = None, None, None, None

RESULT_TEXT = {
    "schizophrenia": "EEG pattern resembles the schizophrenia research group.",
    "healthy": "EEG pattern resembles the healthy control research group.",
    "unable": "Unable to reliably classify the uploaded EEG image.",
}


def load(model_dir=None):
    """Load model + config once (e.g. at server start)."""
    global _MODEL, _CFG, PREP, FEAT
    d = model_dir or _HERE
    _MODEL = joblib.load(os.path.join(d, MODEL_FILE))
    with open(os.path.join(d, CONFIG_FILE), encoding="utf-8") as f:
        _CFG = json.load(f)
    PREP = _CFG["image_preprocessing"]
    FEAT = _CFG["feature_settings"]
    return _MODEL, _CFG


def _ensure_loaded():
    if _MODEL is None:
        load()


# ----------------------------- image cleaning -----------------------------
def to_gray(img):
    if img.ndim == 3:
        code = cv2.COLOR_BGRA2GRAY if img.shape[2] == 4 else cv2.COLOR_BGR2GRAY
        img = cv2.cvtColor(img, code)
    return img


def normalize_background(gray):
    bg = cv2.medianBlur(gray, PREP["bg_kernel"])
    norm = cv2.divide(gray, bg, scale=255)
    lo = np.percentile(norm, 0.5)
    if lo < 200:
        norm = np.clip((norm.astype(np.float32) - lo) * 255.0 / (255.0 - lo), 0, 255).astype(np.uint8)
    return norm


def estimate_skew(ink):
    small = cv2.resize(ink, None, fx=0.33, fy=0.33, interpolation=cv2.INTER_AREA)
    h, w = small.shape
    best_score, best_angle = -1.0, 0.0
    for a in np.arange(-PREP["deskew_max_deg"], PREP["deskew_max_deg"] + 1e-9, PREP["deskew_step_deg"]):
        M = cv2.getRotationMatrix2D((w / 2, h / 2), a, 1.0)
        r = cv2.warpAffine(small, M, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        score = float(np.var(r.sum(axis=1, dtype=np.float64)))
        if score > best_score:
            best_score, best_angle = score, float(a)
    return best_angle


def remove_grid(ink):
    H, W = ink.shape
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(3, int(H * PREP["grid_line_frac"]))))
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(W * PREP["grid_line_frac"])), 1))
    grid = cv2.bitwise_or(cv2.morphologyEx(ink, cv2.MORPH_OPEN, vk),
                          cv2.morphologyEx(ink, cv2.MORPH_OPEN, hk))
    out = cv2.subtract(ink, grid)
    return cv2.morphologyEx(out, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))


def keep_trace_components(ink):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    min_w = PREP["min_trace_width_frac"] * ink.shape[1]
    keep = [i for i in range(1, n) if stats[i, cv2.CC_STAT_WIDTH] >= min_w]
    mask = np.isin(lab, keep).astype(np.uint8) * 255 if keep else np.zeros_like(ink)
    return mask, len(keep)


def waveform_bbox(mask):
    on = mask > 0
    cols, rows = on.sum(0).astype(float), on.sum(1)
    ys = np.nonzero(rows)[0]
    thr = PREP["crop_col_frac"] * np.median(cols[cols > 0])
    xs = np.nonzero(cols >= thr)[0]
    return ys.min(), ys.max(), xs.min(), xs.max()


def estimate_trace_count(mask_crop):
    prof = (mask_crop > 0).sum(1).astype(float)
    h = mask_crop.shape[0]
    win = max(3, h // 30)
    prof = np.convolve(prof, np.ones(win) / win, mode="same")
    if prof.max() <= 0:
        return 0
    peaks, _ = find_peaks(prof, distance=max(3, h // 28), prominence=0.05 * prof.max())
    return int(len(peaks))


def _binarize_and_clean(img):
    """Shared steps: resize, normalize, binarize, deskew, remove grid/text. Returns (mask, info)."""
    info = {"ok": False, "reason": ""}
    gray = to_gray(img)
    h0, w0 = gray.shape
    if min(h0, w0) < 200:
        info["reason"] = "image too small"
        return None, info
    s = PREP["work_width"] / w0
    gray = cv2.resize(gray, (PREP["work_width"], int(round(h0 * s))),
                      interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
    info["blur_score"] = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    norm = normalize_background(gray)
    den = cv2.GaussianBlur(norm, (3, 3), 0)
    otsu_t, _ = cv2.threshold(den, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    t = float(np.clip(otsu_t, PREP["thresh_min"], PREP["thresh_max"]))
    ink = np.where(den < t, 255, 0).astype(np.uint8)
    angle = estimate_skew(ink)
    if abs(angle) > 1e-6:
        H, W = ink.shape
        M = cv2.getRotationMatrix2D((W / 2, H / 2), angle, 1.0)
        ink = cv2.warpAffine(ink, M, (W, H), flags=cv2.INTER_NEAREST, borderValue=0)
    info["skew_deg"] = angle
    mask, n_comp = keep_trace_components(remove_grid(ink))
    info["trace_components"] = n_comp
    if n_comp == 0:
        info["reason"] = "no waveform traces found"
        return None, info
    return mask, info


def preprocess_eeg_image(img):
    """Cleaned 384x640 image (white background, black traces) - for display only."""
    mask, info = _binarize_and_clean(img)
    if mask is None:
        return None, info
    by0, by1, bx0, bx1 = waveform_bbox(mask)
    m = PREP["crop_margin_px"]
    y0, y1 = max(by0 - m, 0), min(by1 + m + 1, mask.shape[0])
    x0, x1 = max(bx0 - m, 0), min(bx1 + m + 1, mask.shape[1])
    crop = mask[y0:y1, x0:x1]
    ch, cw = crop.shape
    H_in, W_in = PREP["input_h"], PREP["input_w"]
    f = min(W_in / cw, H_in / ch)
    k = max(1, int(round(PREP["target_line_px"] / f)))
    if k > 1:
        crop = cv2.dilate(crop, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    small = cv2.resize(255 - crop, (max(1, int(round(cw * f))), max(1, int(round(ch * f)))),
                       interpolation=cv2.INTER_AREA)
    canvas = np.full((H_in, W_in), 255, np.uint8)
    oy, ox = (H_in - small.shape[0]) // 2, (W_in - small.shape[1]) // 2
    canvas[oy:oy + small.shape[0], ox:ox + small.shape[1]] = small
    info["ok"] = True
    return canvas, info


def extract_waveform_mask(img):
    mask, info = _binarize_and_clean(img)
    if mask is None:
        return None, info
    y0, y1, x0, x1 = waveform_bbox(mask)
    crop = mask[y0:y1 + 1, x0:x1 + 1]
    info.update({"ok": True, "crop_frac_w": crop.shape[1] / mask.shape[1],
                 "crop_frac_h": crop.shape[0] / mask.shape[0]})
    return crop, info


# ----------------------------- trace digitization -----------------------------
def trace_baselines(crop):
    prof = (crop > 0).sum(1).astype(float)
    h = crop.shape[0]
    win = max(3, h // 30)
    prof = np.convolve(prof, np.ones(win) / win, mode="same")
    if prof.max() <= 0:
        return np.array([], dtype=int)
    peaks, _ = find_peaks(prof, distance=max(3, h // 28), prominence=0.05 * prof.max())
    return peaks


def digitize_traces(crop):
    base = trace_baselines(crop)
    if len(base) < 2:
        return [], base
    g = float(np.median(np.diff(base)))
    on = crop > 0
    H, W = on.shape
    max_jump, max_dev = 0.5 * g, 0.8 * g
    thick = max(3.0, 0.2 * g)
    w_base = 0.5
    sigs = []
    for b0 in base:
        t, b = int(max(0, b0 - 0.9 * g)), int(min(H, b0 + 0.9 * g))
        band = on[t:b]
        home = float(b0 - t)
        prev = home
        out = np.full(W, np.nan)
        for x in range(W):
            idx = np.flatnonzero(band[:, x])
            if idx.size == 0:
                continue
            runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
            cands = np.array([r.mean() if (r[-1] - r[0] + 1) <= thick else float(np.clip(prev, r[0], r[-1]))
                              for r in runs])
            score = np.abs(cands - prev) + w_base * np.abs(cands - home)
            c = cands[int(np.argmin(score))]
            if abs(c - prev) <= max_jump and abs(c - home) <= max_dev:
                out[x] = c
                prev = c
            else:
                prev = 0.9 * prev + 0.1 * home
        nan = np.isnan(out)
        if nan.mean() > FEAT["max_nan_frac"]:
            sigs.append(None)
            continue
        xs = np.arange(W)
        out[nan] = np.interp(xs[nan], xs[~nan], out[~nan])
        sigs.append(-(out - out.mean()))
    return sigs, base


def trace_features(sig, fs):
    sig = sig - sig.mean()
    sd = sig.std()
    if sd < 1e-6:
        return None
    f, p = welch(sig, fs=fs, nperseg=int(min(len(sig), 2 * fs)))
    lo, hi = FEAT["total_band"]
    tot = p[(f >= lo) & (f < hi)].sum()
    if tot <= 0:
        return None
    out = {f"rel_{n}": float(np.log(p[(f >= a) & (f < b)].sum() / tot + 1e-8))
           for n, (a, b) in FEAT["bands"].items()}
    m = (f >= 2) & (f <= 15)
    out["peak_freq"] = float(f[m][np.argmax(p[m])])
    d1, d2 = np.diff(sig), np.diff(np.diff(sig))
    if d1.var() <= 0:
        return None
    mob = np.sqrt(d1.var() / sig.var())
    out["mobility_hz"] = float(mob * fs / (2 * np.pi))
    out["complexity"] = float(np.sqrt(d2.var() / d1.var()) / mob)
    out["zcr_per_s"] = float(((sig[:-1] * sig[1:]) < 0).sum() / (len(sig) / fs))
    out["log_sd"] = float(np.log(sd))
    return out


def page_features(img, page_sec=10.0):
    crop, info = extract_waveform_mask(img)
    dbg = {"crop": crop, "sigs": [], "base": np.array([])}
    if crop is None:
        return None, info, dbg
    fs = crop.shape[1] / page_sec
    sigs, base = digitize_traces(crop)
    dbg.update({"sigs": sigs, "base": base})
    tf = [t for t in (trace_features(s, fs) for s in sigs if s is not None) if t is not None]
    info.update({"est_traces": int(len(base)), "valid_traces": len(tf), "px_per_sec": fs})
    if len(tf) < FEAT["min_valid_traces"]:
        info.update({"ok": False, "reason": f"only {len(tf)} usable traces (need {FEAT['min_valid_traces']})"})
        return None, info, dbg
    df = pd.DataFrame(tf)
    out = {}
    for c in df.columns:
        if c == "log_sd":
            continue
        q1, q2, q3 = df[c].quantile([0.25, 0.5, 0.75])
        out[f"{c}_med"], out[f"{c}_iqr"] = float(q2), float(q3 - q1)
    out["amp_dispersion"] = float(df["log_sd"].std())
    out["logamp_px_median"] = float(df["log_sd"].median())
    out["logamp_px_p90"] = float(df["log_sd"].quantile(0.9))
    out["crop_w_px"] = float(crop.shape[1])
    return out, info, dbg


def add_calibrated(df, sens_uv_per_mm, speed_mm_s, page_sec, is_bipolar):
    px_per_mm = df["crop_w_px"] / (page_sec * speed_mm_s)
    log_uv_per_px = np.log(np.asarray(sens_uv_per_mm, float) / px_per_mm)
    df["logamp_uv_median"] = df["logamp_px_median"] + log_uv_per_px
    df["logamp_uv_p90"] = df["logamp_px_p90"] + log_uv_per_px
    df["is_bipolar"] = np.asarray(is_bipolar, float)
    return df


# ----------------------------- checks + prediction -----------------------------
def read_image_bytes(data):
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    if img is not None and img.ndim == 3 and img.shape[2] == 4:
        a = img[:, :, 3:4].astype(np.float32) / 255.0
        img = (img[:, :, :3] * a + 255 * (1 - a)).astype(np.uint8)
    return img


def check_and_measure(img, sens, speed, page_sec, montage):
    ck, reasons = _CFG["checks"], []
    if img.shape[1] < ck["min_width_px"]:
        reasons.append(f"image too small ({img.shape[1]} px wide; need >= {ck['min_width_px']})")
    fts, info, _ = page_features(img, page_sec)
    if fts is None:
        reasons.append(info.get("reason") or "could not read waveforms")
        return None, info, reasons
    if info["blur_score"] < ck["min_blur_score"]:
        reasons.append("image too blurry")
    lo, hi = ck["trace_rows_range"]
    if not (lo <= info["est_traces"] <= hi):
        reasons.append(f"found {info['est_traces']} waveform rows; expected {lo}-{hi}")
    if info["crop_frac_w"] < ck["min_crop_frac_w"]:
        reasons.append("waveforms do not span the page (cropped/incomplete image?)")
    row = add_calibrated(pd.DataFrame([fts]), sens, speed, page_sec, float(montage == "bipolar"))
    x = row[_CFG["feature_cols"]].iloc[0]
    low, high = pd.Series(_CFG["ood_low"]), pd.Series(_CFG["ood_high"])
    out_cols = x.index[(x < low[x.index]) | (x > high[x.index])].tolist()
    if any(c.startswith("logamp_uv") for c in out_cols):
        reasons.append("signal size is outside the training range - check the sensitivity / paper speed values")
    if len(out_cols) > ck["max_features_out_of_range"]:
        reasons.append(f"waveform measurements unlike the training data ({len(out_cols)} out of range)")
    return x, info, reasons


def predict_eeg(images, sensitivity_uv_per_mm, paper_speed_mm_per_s=30.0, page_seconds=10.0,
                montage="bipolar", include_processed_images=False):
    """images: list of (filename, bytes) from ONE person (or a single bytes object).
    Returns a JSON-serialisable dict."""
    _ensure_loaded()
    if montage not in ("bipolar", "referential"):
        raise ValueError("montage must be 'bipolar' or 'referential'")
    for nm, v in [("sensitivity_uv_per_mm", sensitivity_uv_per_mm),
                  ("paper_speed_mm_per_s", paper_speed_mm_per_s), ("page_seconds", page_seconds)]:
        if v is None or float(v) <= 0:
            raise ValueError(f"{nm} must be a positive number")
    sens, speed, psec = float(sensitivity_uv_per_mm), float(paper_speed_mm_per_s), float(page_seconds)
    if isinstance(images, (bytes, bytearray)):
        images = [("image", images)]

    pages, accepted = [], []
    for i, item in enumerate(images):
        name, data = item if isinstance(item, (tuple, list)) else (f"image_{i + 1}", item)
        page = {"name": name, "accepted": False, "reasons": [], "score": None, "rows": None}
        if "." in name and not name.lower().endswith((".jpg", ".jpeg", ".png")):
            page["reasons"].append("not a JPG/JPEG/PNG file"); pages.append(page); continue
        img = read_image_bytes(data)
        if img is None:
            page["reasons"].append("file could not be opened as an image"); pages.append(page); continue
        x, info, reasons = check_and_measure(img, sens, speed, psec, montage)
        page["rows"] = info.get("est_traces")
        if include_processed_images:
            proc, _ = preprocess_eeg_image(img)
            if proc is not None:
                ok, buf = cv2.imencode(".png", proc)
                if ok:
                    page["processed_png_base64"] = base64.b64encode(buf.tobytes()).decode("ascii")
        if reasons:
            page["reasons"] = reasons; pages.append(page); continue
        p = float(_MODEL.predict_proba(pd.DataFrame([x]))[:, 1][0])
        page.update({"accepted": True, "score": round(p, 4)})
        pages.append(page)
        accepted.append((x, p))

    v = _CFG["validation"]
    out = {"result": "unable", "message": RESULT_TEXT["unable"], "similarity_score": None,
           "pages_accepted": len(accepted), "pages_rejected": len(pages) - len(accepted),
           "pages": pages, "top_factors": [],
           "validated_better_than_chance": bool(v.get("better_than_chance", False)),
           "validation": v,
           "settings_used": {"sensitivity_uv_per_mm": sens, "paper_speed_mm_per_s": speed,
                             "page_seconds": psec, "montage": montage},
           "real_hospital_reports_validated": False,
           "disclaimer": _CFG["disclaimer"]}
    if not accepted:
        out["message"] += " No page passed the compatibility checks."
        return out

    score = float(np.mean([p for _, p in accepted]))
    out["similarity_score"] = round(score, 4)
    dec = _CFG["decision"]
    if abs(score - dec["threshold"]) < dec["abstain_margin"]:
        out["message"] += " The score is too close to the decision boundary."
    elif score >= dec["threshold"]:
        out.update(result="schizophrenia", message=RESULT_TEXT["schizophrenia"])
    else:
        out.update(result="healthy", message=RESULT_TEXT["healthy"])

    X_mean = pd.DataFrame([pd.concat([x for x, _ in accepted], axis=1).mean(axis=1)])[_CFG["feature_cols"]]
    z = _MODEL.named_steps["standardscaler"].transform(X_mean)[0]
    coef = _MODEL.named_steps["logisticregression"].coef_[0]
    contrib = pd.Series(z * coef, index=_CFG["feature_cols"])
    top = contrib.reindex(contrib.abs().sort_values(ascending=False).index[:8])
    out["top_factors"] = [{"feature": k, "contribution": round(float(c), 4),
                           "direction": "schizophrenia-group-like" if c > 0 else "healthy-group-like"}
                          for k, c in top.items()]
    return out
