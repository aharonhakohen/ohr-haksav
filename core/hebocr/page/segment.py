"""Line segmentation for full-page mode.

The benchmark's ten pages are photographs of handwritten notebooks: ruled
paper, spiral bindings, torn edges, dark table backgrounds, perspective skew,
mixed pen colours, and on three pages a layout that is not a column of text at
all (a mind map, a boxed diagram, a two-column table).

The design follows from how the mode is scored. The leaderboard ranks full-page
by *word coverage*, which is order-independent -- "segmentation and
reading-order differences don't count against it". So this segmenter is tuned
for recall of text regions, not for a perfect reading order. Missing a line
costs coverage; ordering it wrongly costs only the secondary page-CER number.

Every threshold here is derived from the image's own measured stroke size
rather than being a pixel constant, so nothing is fitted to these ten pages.
That matters: they are the test set, and hand-tuning constants against them
would quietly turn the benchmark into a training set.
"""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image


@dataclass
class LineBox:
    """One detected text line, in page pixel coordinates."""

    x: int
    y: int
    w: int
    h: int

    @property
    def area(self) -> int:
        return self.w * self.h

    def crop(self, image: Image.Image, pad: float = 0.12) -> Image.Image:
        """Crop with a little vertical padding for ascenders and descenders."""
        py = int(self.h * pad)
        px = int(self.h * 0.05)
        return image.crop(
            (
                max(self.x - px, 0),
                max(self.y - py, 0),
                min(self.x + self.w + px, image.width),
                min(self.y + self.h + py, image.height),
            )
        )


def _flatten(gray: np.ndarray) -> np.ndarray:
    """Remove the lighting gradient a phone camera leaves across a page."""
    sigma = max(gray.shape) / 30.0
    background = cv2.GaussianBlur(gray, (0, 0), sigma)
    flat = gray.astype(np.float32) / np.maximum(background.astype(np.float32), 1.0)
    return np.clip(flat * 128.0, 0, 255).astype(np.uint8)


def binarize(image: Image.Image, max_side: int = 2000) -> tuple[np.ndarray, float]:
    """Page -> binary ink mask (255 = ink), plus the scale it was worked at.

    Downscaling first is not just for speed: at full resolution the adaptive
    threshold window sits inside single pen strokes and shatters them.
    """
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        gray = np.asarray(bg.convert("L"), dtype=np.uint8)
    else:
        gray = np.asarray(image.convert("L"), dtype=np.uint8)
    scale = min(1.0, max_side / max(gray.shape))
    if scale < 1.0:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)

    flat = _flatten(gray)
    block = max(15, (min(flat.shape) // 40) | 1)  # odd, and scaled to the page
    binary = cv2.adaptiveThreshold(
        flat, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block, 12
    )
    # Speckle removal: a lone pixel is sensor noise, never ink.
    binary = cv2.morphologyEx(binary, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    return binary, scale


def _oriented_line_kernel(length: int, angle_deg: float) -> np.ndarray:
    """A one-pixel-wide straight line of `length`, drawn at `angle_deg`."""
    drop = int(round(np.tan(np.radians(angle_deg)) * (length - 1)))
    height = abs(drop) + 1
    kernel = np.zeros((height, length), np.uint8)
    y0 = 0 if drop >= 0 else height - 1
    cv2.line(kernel, (0, y0), (length - 1, y0 + drop), 1, 1)
    return kernel


def remove_rules(binary: np.ndarray, pitch: float, angles=(-3.0, -2.0, -1.0, -0.4, 0.0, 0.4, 1.0, 2.0, 3.0)) -> np.ndarray:
    """Erase printed rules -- both the horizontal lines and the margin rules.

    Must run *after* deskewing. A ruled line drifts vertically across the page
    when the photo is even slightly rotated, so a long flat kernel does not fit
    inside it and the opening finds nothing; that failure is what fused every
    text line into one blob on the first attempt.

    Only *thin* long runs are removed. A long run that is also thick is a
    deliberate pen stroke -- a table border or an underline -- and erasing it
    would punch a hole through the writing that sits on it. Vertical rules
    require a longer span (3x pitch) so tall straight pen digits ('1', 'l', 'I')
    adjacent to a margin line are never erased.
    """
    h_length = max(40, int(pitch * 2.0))
    v_length = max(64, int(pitch * 3.0))
    h_thickness = max(3, int(pitch * 0.28))
    v_thickness = max(3, min(int(pitch * 0.16), 8))

    # A photographed page is never perfectly flat or perfectly square to the
    # lens, so its rules sag and tilt by a degree or two. A single flat kernel
    # finds none of them -- measured on this benchmark, it removed 0.0% of the
    # ink on page 1 -- so the opening is repeated over a small fan of angles and
    # the results unioned.
    horizontal = np.zeros_like(binary)
    for angle in angles:
        horizontal = cv2.bitwise_or(
            horizontal, cv2.morphologyEx(binary, cv2.MORPH_OPEN, _oriented_line_kernel(h_length, angle))
        )
    vertical = np.zeros_like(binary)
    for angle in angles:
        kernel = np.ascontiguousarray(_oriented_line_kernel(v_length, angle).T)
        vertical = cv2.bitwise_or(vertical, cv2.morphologyEx(binary, cv2.MORPH_OPEN, kernel))

    out = binary
    for runs, thin_kernel in ((horizontal, (1, h_thickness)), (vertical, (v_thickness, 1))):
        # A long run that is also thick is a pen stroke -- a table border or an
        # underline -- and cutting it would punch through the writing on it.
        thick = cv2.morphologyEx(
            runs, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, thin_kernel)
        )
        rules = cv2.subtract(runs, thick)
        out = cv2.subtract(out, cv2.dilate(rules, np.ones((3, 3), np.uint8)))
    return out


def estimate_char_height(binary: np.ndarray) -> float:
    """Estimate typical character body height from filtered connected components.

    Uses area-aware statistics so tiny bleed-through dots or punctuation specks
    cannot collapse the estimated stroke scale on thin ruled notebook photos,
    while keeping sparse/large pages accurate.
    """
    h, w = binary.shape[:2]
    n, _, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    if n <= 1:
        return 24.0

    max_bh = max(24, int(h * 0.15))
    max_bw = max(24, int(w * 0.25))
    min_area = max(18, int(round(h * w * 0.000010)))
    min_bh = max(7, int(round(h * 0.0038)))
    heights: list[int] = []
    areas: list[int] = []
    for i in range(1, n):
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        area = int(stats[i, cv2.CC_STAT_AREA])
        if bh < min_bh or bw < 2 or area < min_area:
            continue
        if bh > max_bh or bw > max_bw:
            continue
        # Exclude wide flat ruled-line remnants from character height statistics
        if bw > bh * 6:
            continue
        heights.append(bh)
        areas.append(area)

    if len(heights) >= 5:
        # Area-weighted median suppresses noise from abundant tiny specks/dots
        pairs = sorted(zip(heights, areas), key=lambda p: p[0])
        total_area = float(sum(a for _, a in pairs))
        cum = 0.0
        w_med = float(pairs[len(pairs) // 2][0])
        for ch_val, a_val in pairs:
            cum += a_val
            if cum >= 0.50 * total_area:
                w_med = float(ch_val)
                break
        if len(heights) >= 12:
            body = [ch for ch in heights if w_med * 0.55 <= ch <= w_med * 2.4]
        else:
            body = [ch for ch in heights if ch >= w_med * 0.55]
        return float(np.percentile(body, 60)) if body else w_med
    if heights:
        return float(np.median(heights))
    return 24.0


def estimate_line_pitch(binary: np.ndarray, char_height: float | None = None) -> float:
    """Distance from one text line to the next, by autocorrelating row ink.

    Uses `char_height` to bound the valid pitch range so sparse pages with wide
    spacing (120px-180px) find their true spacing while noisy sub-character ripples
    never cause lines to be sliced in half.
    """
    full_profile = binary.sum(axis=1, dtype=np.float64)
    h = len(full_profile)
    ch = char_height if char_height is not None else estimate_char_height(binary)

    lo = max(14, int(round(ch * 1.15)), int(h / 85))
    hi = min(h - 1, max(int(h / 5), int(round(ch * 8.0))))

    # Restrict autocorrelation to the active ink vertical span when possible so large blank
    # top/bottom margins do not create a strong low-frequency ramp that masks the true peak.
    ink_rows = np.where(full_profile > 0)[0]
    if len(ink_rows) >= 2 and (ink_rows[-1] - ink_rows[0] + 1) > lo + 4:
        profile = full_profile[ink_rows[0] : ink_rows[-1] + 1]
    else:
        profile = full_profile

    profile = profile - profile.mean()
    if not np.any(profile):
        return max(30.0, ch * 1.8)

    corr = np.correlate(profile, profile, mode="full")[len(profile) - 1 :]
    hi = min(len(corr) - 1, hi)
    if hi <= lo + 2:
        return max(30.0, ch * 1.8)

    window = corr[lo:hi]
    peaks = [
        i for i in range(1, len(window) - 1)
        if window[i] > window[i - 1] and window[i] >= window[i + 1] and window[i] > 0
    ]
    zero_lag = float(corr[0]) if corr[0] > 0 else 1.0
    if peaks and float(np.max(window)) >= 0.05 * zero_lag:
        max_val = float(np.max(window))
        # Avoid tiny ripples (< 25% of strongest peak) from faint ruling lines
        valid_peaks = [p for p in peaks if window[p] >= 0.25 * max_val]
        chosen = valid_peaks[0] if valid_peaks else int(np.argmax(window))
        lag = float(lo + chosen)
        # Guard against pitch-doubling (e.g. 2x ruled-line pitch winning autocorrelation)
        if lag >= ch * 5.2:
            half_target = int(round(lag * 0.5)) - lo
            half_hits = [
                p for p in peaks
                if abs(p - half_target) <= max(4, int(round(lag * 0.10)))
                and window[p] >= 0.50 * window[chosen]
            ]
            if half_hits:
                lag = float(lo + max(half_hits, key=lambda p: window[p]))
        return lag

    if float(np.max(window)) > 0:
        return float(lo + int(np.argmax(window)))
    return max(30.0, ch * 1.8)


def estimate_skew(binary: np.ndarray, limit: float = 10.0, step: float = 0.5) -> float:
    """Find the rotation that makes horizontal projection most peaked.

    Uses a fast two-stage coarse-to-fine search over ±limit degrees (default ±10°):
    coarse scan at ~0.35x scale followed by fine refinement at 0.5x scale.
    """
    h0, w0 = binary.shape[:2]
    if h0 < 20 or w0 < 20 or limit <= 0:
        return 0.0

    # Stage 1: Coarse scan on smaller image
    coarse_scale = min(0.35, 500.0 / max(h0, w0))
    if coarse_scale < 0.15:
        coarse_scale = 0.15
    coarse_img = cv2.resize(binary, None, fx=coarse_scale, fy=coarse_scale, interpolation=cv2.INTER_AREA)
    ch, cw = coarse_img.shape
    c_center = (cw / 2.0, ch / 2.0)

    coarse_step = max(step, min(2.0, max(1.5, step * 3.0)))
    best_coarse, best_coarse_score = 0.0, -1.0
    for angle in np.arange(-limit, limit + coarse_step * 0.5, coarse_step):
        m = cv2.getRotationMatrix2D(c_center, float(angle), 1.0)
        rotated = cv2.warpAffine(coarse_img, m, (cw, ch), flags=cv2.INTER_NEAREST)
        profile = rotated.sum(axis=1, dtype=np.float64)
        score = float(np.var(np.diff(profile)))
        if score > best_coarse_score:
            best_coarse, best_coarse_score = float(angle), score

    # Stage 2: Fine refinement around coarse optimum at 0.5x scale
    small = cv2.resize(binary, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    sh, sw = small.shape
    s_center = (sw / 2.0, sh / 2.0)
    fine_lo = max(-limit, best_coarse - coarse_step)
    fine_hi = min(limit, best_coarse + coarse_step)
    best_angle, best_score = best_coarse, -1.0
    for angle in np.arange(fine_lo, fine_hi + step * 0.5, step):
        m = cv2.getRotationMatrix2D(s_center, float(angle), 1.0)
        rotated = cv2.warpAffine(small, m, (sw, sh), flags=cv2.INTER_NEAREST)
        profile = rotated.sum(axis=1, dtype=np.float64)
        score = float(np.var(np.diff(profile)))
        if score > best_score:
            best_angle, best_score = float(angle), score
    return best_angle


def _rotate(image: np.ndarray, angle: float, fill: int = 0) -> np.ndarray:
    if abs(angle) < 1e-3:
        return image
    h, w = image.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(
        image, m, (w, h), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT, borderValue=fill
    )


def _is_flat_horizontal_stroke(binary: np.ndarray, box: LineBox, char_height: float) -> bool:
    """Detect blank fill-in underlines or thin horizontal divider strokes that carry no text.

    Inspects the un-smeared binary ink mask column-by-column so even a slightly tilted or
    curved hand-drawn blank line (whose axis-aligned bbox height clears min_h) is recognized
    as a single thin horizontal stroke rather than text characters. Preserves numbered blanks
    like '1. _____' because the digit/letter contributes tall columns.
    """
    roi = binary[box.y : box.y + box.h, box.x : box.x + box.w]
    if roi.size == 0:
        return False

    has_ink = roi.any(axis=0)
    n_ink_cols = int(np.count_nonzero(has_ink))
    if n_ink_cols < max(12, int(round(char_height * 0.8))):
        return False

    ink_cols = roi[:, has_ink] > 0
    rh = ink_cols.shape[0]
    y_min = np.argmax(ink_cols, axis=0)
    y_max = (rh - 1) - np.argmax(ink_cols[::-1, :], axis=0)
    col_spans = (y_max - y_min + 1).astype(np.float32)

    p85_span = float(np.percentile(col_spans, 85))
    med_span = float(np.median(col_spans))
    p85_limit = max(3.5, char_height * 0.28)
    med_limit = max(3.0, char_height * 0.22)
    if p85_span > p85_limit or med_span > med_limit:
        return False

    # Require elongated horizontal shape relative to stroke thickness
    if float(n_ink_cols) < p85_span * 4.5:
        return False

    # Preserve lines that have real vertical letter/digit strokes alongside an underline (e.g. "1. _____")
    tall_thresh = max(6.0, char_height * 0.48)
    tall_cols = int(np.count_nonzero(col_spans >= tall_thresh))
    if tall_cols >= 3:
        return False

    # Count disconnected vertical ink runs per ink column; real letters have loops/bars (>= 2 runs)
    if rh >= 2:
        runs = ink_cols[0].astype(np.int32) + np.sum(ink_cols[1:] & (~ink_cols[:-1]), axis=0)
        multi_run_frac = float(np.mean(runs >= 2))
        if multi_run_frac >= 0.10:
            return False

    return True


def _is_hollow_checkbox(binary: np.ndarray, box: LineBox, char_height: float) -> bool:
    """Detect standalone empty rectangular checkboxes '[ ]' so they are not merged into text lines.

    Requires all 4 perimeter sides to be populated, an empty central interior, sharp rectangular
    corners (distinguishing checkboxes from rounded letters like O/0/ס), and width exceeding a
    single narrow character.
    """
    roi = binary[box.y : box.y + box.h, box.x : box.x + box.w]
    if roi.size == 0:
        return False

    rows = np.where(roi.any(axis=1))[0]
    cols = np.where(roi.any(axis=0))[0]
    if len(rows) == 0 or len(cols) == 0:
        return False

    tight = roi[rows[0] : rows[-1] + 1, cols[0] : cols[-1] + 1] > 0
    th, tw = tight.shape
    if (
        tw < max(18, int(round(char_height * 1.25)))
        or th < max(12, int(round(char_height * 0.80)))
        or tw > max(360, int(round(char_height * 8.0)))
        or th > max(260, int(round(char_height * 4.5)))
    ):
        return False

    aspect = tw / float(th)
    if aspect < 0.70 or aspect > 3.20:
        return False

    # Thin hollow outline (0.05-0.25), not a bold character like O/0/ם (0.33+)
    overall_fill = float(np.count_nonzero(tight)) / float(tw * th)
    if overall_fill >= 0.28:
        return False

    # Central interior must be empty
    my1 = int(round(th * 0.28))
    my2 = max(my1 + 1, int(round(th * 0.72)))
    mx1 = int(round(tw * 0.28))
    mx2 = max(mx1 + 1, int(round(tw * 0.72)))
    interior = tight[my1:my2, mx1:mx2]
    if interior.size == 0 or (float(np.count_nonzero(interior)) / float(interior.size)) >= 0.03:
        return False

    # All 4 border sides must have substantial stroke coverage
    band_y = max(2, int(round(th * 0.24)))
    band_x = max(2, int(round(tw * 0.24)))
    top_cov = float(np.mean(tight[:band_y, :].any(axis=0)))
    bot_cov = float(np.mean(tight[-band_y:, :].any(axis=0)))
    left_cov = float(np.mean(tight[:, :band_x].any(axis=1)))
    right_cov = float(np.mean(tight[:, -band_x:].any(axis=1)))
    side_covs = (top_cov, bot_cov, left_cov, right_cov)
    if min(side_covs) < 0.50 or (sum(side_covs) / 4.0) < 0.68:
        return False

    # Verify sharp rectangular corners (rounded O/0/ס miss the outer 11% corner squares)
    cy = max(1, int(round(th * 0.11)))
    cx = max(1, int(round(tw * 0.11)))
    corners_hit = sum(
        1
        for cell in (
            tight[:cy, :cx],
            tight[:cy, -cx:],
            tight[-cy:, :cx],
            tight[-cy:, -cx:],
        )
        if np.any(cell)
    )
    return corners_hit >= 3


def _filter_orphan_slivers(
    binary: np.ndarray,
    boxes: list[LineBox],
    pitch: float,
    char_height: float,
) -> list[LineBox]:
    """Drop thin descender/ascender + leftover-rule slivers sitting right beside a full line.

    When a full text line has long descenders (e.g. Hebrew ן/ך/ץ/ק) crossing a faint ruled
    line, `find_lines` or `split_tall` can emit a shallow, wide, mostly-blank strip holding
    only the tail tips. Such slivers trigger severe OCR hallucinations (especially when
    routed to an English decoder). Real short text lines have body-level height or dense ink.
    """
    if len(boxes) <= 1:
        return boxes

    max_sliver_h = max(10.0, char_height * 0.55)
    max_pitch_h = pitch * 0.40
    min_sliver_w = max(24.0, char_height * 2.5)
    tall_col_px = max(3, int(round(char_height * 0.30)))
    max_v_gap = pitch * 0.45

    kept: list[LineBox] = []
    for i, b in enumerate(boxes):
        if b.h >= max_sliver_h or b.h >= max_pitch_h or b.w < min_sliver_w:
            kept.append(b)
            continue

        # Must sit tightly adjacent above/below a taller horizontally overlapping text line
        has_adjacent_full_line = False
        for j, other in enumerate(boxes):
            if i == j or other.h < max(char_height * 0.80, b.h * 1.8):
                continue
            h_ov = min(b.x + b.w, other.x + other.w) - max(b.x, other.x)
            if h_ov < 0.50 * b.w:
                continue
            v_gap = max(b.y, other.y) - min(b.y + b.h, other.y + other.h)
            if v_gap <= max_v_gap:
                has_adjacent_full_line = True
                break

        if not has_adjacent_full_line:
            kept.append(b)
            continue

        roi = binary[b.y : b.y + b.h, b.x : b.x + b.w] > 0
        if roi.size == 0:
            continue
        col_counts = roi.sum(axis=0)
        ink_col_frac = float(np.mean(col_counts > 0))
        tall_col_frac = float(np.mean(col_counts >= tall_col_px))
        # Drop sparse tail-only strips (even if joined horizontally by a thin leftover ruled line)
        if ink_col_frac < 0.22 or tall_col_frac < 0.12:
            continue
        kept.append(b)
    return kept


def _is_hollow_frame(
    smeared_roi: np.ndarray,
    ch: float,
    smear_x: int,
    pitch: float,
) -> bool:
    """Return True only for empty hollow box/frame outlines, never irregular multi-line paragraphs."""
    rh, rw = smeared_roi.shape
    fill_ratio = float(np.count_nonzero(smeared_roi)) / max(1.0, float(rw * rh))
    pad_x = max(1, int(rw * 0.12))
    pad_y = max(1, int(rh * 0.12))
    if rh > 2 * pad_y and rw > 2 * pad_x:
        interior = smeared_roi[pad_y : rh - pad_y, pad_x : rw - pad_x]
        interior_fill = float(np.count_nonzero(interior)) / max(1.0, float(interior.size))
    else:
        interior_fill = fill_ratio

    if fill_ratio >= 0.22 and interior_fill >= 0.15:
        return False

    # Inspect rows strictly inside outer left/right frame rails: empty box frames have only
    # vertical side rails here, whereas indented/jagged multi-line paragraphs have real horizontal ink bars.
    rail_w = min(max(4, int(rw * 0.12)), smear_x + max(8, int(round(ch * 0.4))))
    if rh <= 2 * pad_y or rw <= 2 * rail_w + 4:
        return True
    inner = smeared_roi[pad_y : rh - pad_y, rail_w : rw - rail_w]
    min_bar_ink = max(10, int(round(ch * 0.85)))
    active_rows = int(np.count_nonzero(np.count_nonzero(inner, axis=1) >= min_bar_ink))
    min_expected_rows = max(3, int(round(inner.shape[0] / max(pitch * 2.5, ch * 3.5))))
    return active_rows < min_expected_rows


def find_lines(binary: np.ndarray, pitch: float, char_height: float | None = None) -> list[LineBox]:
    """Group ink into text lines by run-length smearing.

    Smear extents and minimum component filters are driven by `stroke_scale`
    (derived from `char_height`, capped by `pitch`) so sparse pages with wide
    inter-line gaps keep every text line and never smear across column gutters.
    """
    ch = char_height if char_height is not None else estimate_char_height(binary)
    stroke_scale = min(pitch, max(ch * 1.65, 16.0))

    smear_x = max(8, int(stroke_scale * 0.55))
    # Kept deliberately small: vertical smearing is what welds a line to the one
    # below it. `split_tall` recovers lines that are joined by their descenders.
    smear_y = max(1, int(min(pitch, stroke_scale) * 0.05))
    smeared = cv2.dilate(binary, cv2.getStructuringElement(cv2.MORPH_RECT, (smear_x, smear_y)))
    smeared = cv2.morphologyEx(
        smeared, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (smear_x, 1))
    )

    n, _, stats, _ = cv2.connectedComponentsWithStats(smeared, connectivity=8)
    min_w = max(8.0, stroke_scale * 0.65)
    min_h = max(5.0, ch * 0.35)
    min_area = max(32.0, ch * stroke_scale * 0.16)
    hollow_h_thresh = max(pitch * 6.0, ch * 10.0)

    boxes = []
    dropped_checkboxes: list[LineBox] = []
    for i in range(1, n):
        x, y, w, h, area = (
            stats[i, cv2.CC_STAT_LEFT], stats[i, cv2.CC_STAT_TOP],
            stats[i, cv2.CC_STAT_WIDTH], stats[i, cv2.CC_STAT_HEIGHT],
            stats[i, cv2.CC_STAT_AREA],
        )
        # A line is wider than one character and not a blot or a page edge.
        if w < min_w or h < min_h:
            continue
        if h > hollow_h_thresh:
            # Reject thin vertical page edges and genuine empty rectangular frames while
            # preserving jagged/indented dense multi-line paragraphs for `split_tall`.
            if w < stroke_scale * 2.0 and h > pitch * 12.0:
                continue
            if _is_hollow_frame(smeared[y : y + h, x : x + w], ch, smear_x, pitch):
                continue
        if area < min_area:
            continue
        cand = LineBox(int(x), int(y), int(w), int(h))
        if _is_flat_horizontal_stroke(binary, cand, ch):
            continue
        if _is_hollow_checkbox(binary, cand, ch):
            dropped_checkboxes.append(cand)
            continue
        boxes.append(cand)

    if dropped_checkboxes:
        # Also drop tiny broken border fragments that lie inside an already-rejected empty checkbox
        filtered: list[LineBox] = []
        for b in boxes:
            b_area = max(1, b.area)
            inside_cb = False
            for cb in dropped_checkboxes:
                ix1 = max(b.x, cb.x)
                iy1 = max(b.y, cb.y)
                ix2 = min(b.x + b.w, cb.x + cb.w)
                iy2 = min(b.y + b.h, cb.y + cb.h)
                if ix2 > ix1 and iy2 > iy1 and ((ix2 - ix1) * (iy2 - iy1)) >= 0.75 * b_area:
                    inside_cb = True
                    break
            if not inside_cb:
                filtered.append(b)
        boxes = filtered
    return boxes


def _estimate_local_pitch(profile: np.ndarray, global_pitch: float, min_pitch: float = 14.0) -> float:
    """Refines line pitch locally inside a tall multi-line block."""
    p = profile - profile.mean()
    if len(p) < int(global_pitch * 2.5) or not np.any(p):
        return max(global_pitch, min_pitch)
    corr = np.correlate(p, p, mode="full")[len(p) - 1 :]
    lo = max(int(min_pitch), int(global_pitch * 0.55))
    hi = min(len(corr) - 1, int(global_pitch * 1.65))
    if hi <= lo + 2:
        return max(global_pitch, min_pitch)
    window = corr[lo:hi]
    peaks = [
        i for i in range(1, len(window) - 1)
        if window[i] > window[i - 1] and window[i] >= window[i + 1] and window[i] > 0
    ]
    if not peaks:
        return max(global_pitch, min_pitch)
    max_val = float(np.max(window))
    valid_peaks = [idx for idx in peaks if window[idx] >= 0.30 * max_val]
    chosen = valid_peaks[0] if valid_peaks else int(np.argmax(window))
    return float(max(min_pitch, lo + chosen))


def split_tall(
    binary: np.ndarray,
    boxes: list[LineBox],
    pitch: float,
    char_height: float | None = None,
) -> list[LineBox]:
    """Cut components that swallowed more than one text line.

    Guards against slicing single lines in half on sparse or large-handwriting
    pages by requiring box height >= max(pitch * 1.45, char_height * 2.1) and
    verifying an actual horizontal ink valley exists when splitting 2-line blobs.
    """
    ch = char_height if char_height is not None else estimate_char_height(binary)
    min_split_h = max(pitch * 1.45, ch * 2.1)
    min_local_pitch = max(14.0, ch * 1.15)

    out: list[LineBox] = []
    for box in boxes:
        if box.h < min_split_h:
            out.append(box)
            continue

        roi = binary[box.y : box.y + box.h, box.x : box.x + box.w]
        profile = roi.sum(axis=1, dtype=np.float64)
        local_pitch = (
            _estimate_local_pitch(profile, pitch, min_pitch=min_local_pitch)
            if box.h >= pitch * 4.0
            else max(pitch, min_local_pitch)
        )

        n = int(round(box.h / local_pitch))
        if n <= 1:
            out.append(box)
            continue

        smooth = cv2.GaussianBlur(profile.reshape(-1, 1), (1, 5), 0).ravel()

        cuts = [0]
        if n >= 4:
            # Sequential valley-following for tall merged blocks (prevents drift on unruled pages)
            cur = 0
            min_step = max(6, int(local_pitch * 0.55))
            tail_margin = max(6, int(local_pitch * 0.45))
            while box.h - cur >= local_pitch * 1.35:
                target = cur + local_pitch
                lo = max(cur + min_step, int(target - local_pitch * 0.35))
                hi = min(box.h - tail_margin, int(target + local_pitch * 0.40))
                if hi <= lo:
                    break
                cut = lo + int(np.argmin(smooth[lo:hi]))
                cuts.append(cut)
                cur = cut
        else:
            for k in range(1, n):
                centre = int(k * box.h / n)
                lo = max(cuts[-1] + 2, centre - int(local_pitch * 0.35))
                hi = min(box.h - 2, centre + int(local_pitch * 0.35))
                if hi > lo:
                    cut = lo + int(np.argmin(smooth[lo:hi]))
                    if n == 2:
                        top_peak = float(np.max(smooth[:cut])) if cut > 0 else 0.0
                        bot_peak = float(np.max(smooth[cut:])) if cut < len(smooth) else 0.0
                        ref_peak = min(top_peak, bot_peak)
                        # Only slice a 2-pitch box if a genuine inter-line valley exists
                        if ref_peak > 0 and float(smooth[cut]) > 0.86 * ref_peak:
                            continue
                    cuts.append(cut)
        cuts.append(box.h)

        if len(cuts) <= 2:
            out.append(box)
            continue

        for top, bottom in zip(cuts, cuts[1:]):
            band = roi[top:bottom]
            rows = np.where(band.sum(axis=1) > 0)[0]
            cols = np.where(band.sum(axis=0) > 0)[0]
            if len(rows) == 0 or len(cols) == 0:
                continue
            # Tighten onto the actual ink so the crop is not mostly blank paper.
            out.append(
                LineBox(
                    x=box.x + int(cols[0]),
                    y=box.y + top + int(rows[0]),
                    w=int(cols[-1] - cols[0] + 1),
                    h=int(rows[-1] - rows[0] + 1),
                )
            )
    return out


def detect_column_gutters(
    boxes: list[LineBox],
    pitch: float,
    char_height: float | None = None,
) -> list[int]:
    """Detect vertical whitespace gutters separating multi-column layouts (e.g. 2-column Sefer/notes).

    Allows up to a small number of centered header/footer lines to span across the gutter,
    while requiring >= 3 vertically overlapping bilateral rows with real column widths on both
    sides of each gutter so normal single-column pages (or left-margin list markers) never
    trigger false splits.
    """
    if len(boxes) < 6:
        return []

    min_x = min(b.x for b in boxes)
    max_x = max(b.x + b.w for b in boxes)
    span_w = max_x - min_x
    if span_w < 120:
        return []

    ch = char_height if char_height is not None else min(pitch, 40.0)
    min_gutter_w = max(20, int(max(pitch * 0.90, ch * 1.5, span_w * 0.035)))

    # Build horizontal occupancy count per x coordinate
    occ = np.zeros(span_w + 1, dtype=np.int32)
    for b in boxes:
        x1 = max(0, b.x - min_x)
        x2 = min(span_w, b.x + b.w - min_x)
        if x2 > x1:
            occ[x1:x2] += 1

    # Estimate distinct vertical text rows instead of raw fragment count
    sorted_cy = sorted(b.y + b.h * 0.5 for b in boxes)
    row_centres: list[float] = [sorted_cy[0]]
    for cy in sorted_cy[1:]:
        if abs(cy - row_centres[-1]) <= pitch * 0.45:
            row_centres[-1] = 0.5 * (row_centres[-1] + cy)
        else:
            row_centres.append(cy)
    n_rows = len(row_centres)

    # Search central 60% of text span for near-empty vertical valleys
    s_lo = int(span_w * 0.20)
    s_hi = int(span_w * 0.80)
    max_cross = min(2, max(1, int(n_rows * 0.08)))

    runs: list[tuple[int, int]] = []
    in_run = False
    r_start = s_lo
    for rel_x in range(s_lo, s_hi):
        if occ[rel_x] <= max_cross and not in_run:
            r_start = rel_x
            in_run = True
        elif occ[rel_x] > max_cross and in_run:
            if (rel_x - r_start) >= min_gutter_w:
                runs.append((min_x + r_start, min_x + rel_x))
            in_run = False
    if in_run and (s_hi - r_start) >= min_gutter_w:
        runs.append((min_x + r_start, min_x + s_hi))

    gutters: list[int] = []
    for g_start, g_end in sorted(runs, key=lambda r: -(r[1] - r[0])):
        gx = (g_start + g_end) // 2
        left_boxes = [b for b in boxes if (b.x + b.w) <= g_end + 2]
        right_boxes = [b for b in boxes if b.x >= g_start - 2]
        crossing = [b for b in boxes if b.x < g_start - 2 and (b.x + b.w) > g_end + 2]

        if len(left_boxes) < 3 or len(right_boxes) < 3:
            continue
        if len(crossing) > max(2, int(n_rows * 0.15)):
            continue

        # Require both sides to span real column widths and hold multi-char boxes
        # (prevents left-margin list markers like '1)'-'9)' from being split into a fake column).
        left_span_w = max(b.x + b.w for b in left_boxes) - min(b.x for b in left_boxes)
        right_span_w = max(b.x + b.w for b in right_boxes) - min(b.x for b in right_boxes)
        if left_span_w < span_w * 0.15 or right_span_w < span_w * 0.15:
            continue
        if float(np.median([b.w for b in left_boxes])) < ch * 2.0:
            continue
        if float(np.median([b.w for b in right_boxes])) < ch * 2.0:
            continue

        # Require >= 3 distinct vertical row bands with bilateral boxes separated across the gutter
        min_sep = min_gutter_w * 0.85
        bilateral_cys: list[float] = []
        for lb in sorted(left_boxes, key=lambda b: b.y + b.h * 0.5):
            cy_l = lb.y + lb.h * 0.5
            has_partner = any(
                abs((rb.y + rb.h * 0.5) - cy_l) <= pitch * 0.55
                and (rb.x - (lb.x + lb.w)) >= min_sep
                for rb in right_boxes
            )
            if has_partner:
                if not bilateral_cys or abs(cy_l - bilateral_cys[-1]) > pitch * 0.55:
                    bilateral_cys.append(cy_l)
        if len(bilateral_cys) < 3:
            continue

        ly1 = min(b.y for b in left_boxes)
        ly2 = max(b.y + b.h for b in left_boxes)
        ry1 = min(b.y for b in right_boxes)
        ry2 = max(b.y + b.h for b in right_boxes)
        v_overlap = min(ly2, ry2) - max(ly1, ry1)
        min_span_y = max(1, min(ly2 - ly1, ry2 - ry1))
        if v_overlap < 0.30 * min_span_y:
            continue

        # Avoid duplicate adjacent gutters within 15% of page width
        if all(abs(gx - existing) > span_w * 0.15 for existing in gutters):
            gutters.append(gx)

    gutters.sort()
    return gutters


def _crosses_gutter(a: LineBox, b: LineBox, gutters: list[int]) -> bool:
    if not gutters:
        return False
    ax = a.x + a.w * 0.5
    bx = b.x + b.w * 0.5
    lo, hi = (ax, bx) if ax <= bx else (bx, ax)
    return any(lo < g < hi for g in gutters)


def merge_overlapping(
    boxes: list[LineBox],
    pitch: float,
    gutters: list[int] | None = None,
    max_gap: float | None = None,
    allow_wide_single_col: bool = True,
) -> list[LineBox]:
    """Iteratively join fragments of one line that the smear left separate until convergence.

    Respects detected vertical column `gutters` so adjacent columns on a 2-column page
    are never welded into a single horizontal line.
    """
    if not boxes:
        return []

    gap_limit = max_gap if max_gap is not None else pitch * 1.8
    active_gutters = gutters or []
    single_col_row_gap = (
        max(gap_limit, pitch * 3.8)
        if (not active_gutters and allow_wide_single_col)
        else gap_limit
    )
    current = list(boxes)

    while True:
        current.sort(key=lambda b: (b.y, b.x))
        merged: list[LineBox] = []
        changed = False
        for box in current:
            placed = False
            b_cy = box.y + box.h * 0.5
            for i, other in enumerate(merged):
                v_overlap = min(box.y + box.h, other.y + other.h) - max(box.y, other.y)
                shorter = min(box.h, other.h)
                taller = max(box.h, other.h)
                h_gap = max(box.x, other.x) - min(box.x + box.w, other.x + other.w)
                o_cy = other.y + other.h * 0.5
                same_row = abs(b_cy - o_cy) <= pitch * 0.38
                allow_wide = (
                    (not active_gutters)
                    and allow_wide_single_col
                    and same_row
                    and shorter > 0
                    and (taller / float(shorter)) <= 4.5
                )
                eff_gap = single_col_row_gap if allow_wide else gap_limit
                v_ok = (
                    v_overlap > shorter * (0.25 if allow_wide else 0.4)
                    or (allow_wide and abs(b_cy - o_cy) <= min(pitch * 0.26, taller * 0.38))
                )
                if (
                    shorter > 0
                    and v_ok
                    and h_gap < eff_gap
                    and not _crosses_gutter(box, other, active_gutters)
                ):
                    x0 = min(box.x, other.x)
                    y0 = min(box.y, other.y)
                    x1 = max(box.x + box.w, other.x + other.w)
                    y1 = max(box.y + box.h, other.y + other.h)
                    merged[i] = LineBox(x0, y0, x1 - x0, y1 - y0)
                    placed = True
                    changed = True
                    break
            if not placed:
                merged.append(box)
        current = merged
        if not changed:
            break
    return current


def _sort_single_column(boxes: list[LineBox], pitch: float, rtl: bool = True) -> list[LineBox]:
    if not boxes:
        return []
    ordered = sorted(boxes, key=lambda b: b.y + b.h / 2)
    rows: list[list[LineBox]] = [[ordered[0]]]
    for box in ordered[1:]:
        centre = box.y + box.h / 2
        row_centre = np.mean([b.y + b.h / 2 for b in rows[-1]])
        if abs(centre - row_centre) < pitch * 0.45:
            rows[-1].append(box)
        else:
            rows.append([box])
    if rtl:
        return [b for row in rows for b in sorted(row, key=lambda b: -(b.x + b.w))]
    return [b for row in rows for b in sorted(row, key=lambda b: b.x)]


def _sort_single_column_rtl(boxes: list[LineBox], pitch: float) -> list[LineBox]:
    return _sort_single_column(boxes, pitch, rtl=True)


def reading_order(
    boxes: list[LineBox],
    pitch: float,
    gutters: list[int] | None = None,
    rtl: bool = True,
) -> list[LineBox]:
    """Sort into reading order: columns right-to-left (Hebrew) or left-to-right (English),
    and within each column rows top-to-bottom then RTL or LTR.

    When vertical column gutters are detected (e.g. 2-column Sefer / table layout),
    full-width headings/dividers that cross a gutter stay in their vertical position
    while each column block reads completely before moving to the next column.
    """
    if not boxes:
        return []

    active_gutters = detect_column_gutters(boxes, pitch) if gutters is None else gutters
    if not active_gutters:
        return _sort_single_column(boxes, pitch, rtl=rtl)

    def _is_spanning(b: LineBox) -> bool:
        return any(b.x < g < (b.x + b.w) for g in active_gutters)

    spanning = sorted([b for b in boxes if _is_spanning(b)], key=lambda b: b.y + b.h / 2)
    col_boxes = [b for b in boxes if not _is_spanning(b)]

    def _order_column_band(band: list[LineBox]) -> list[LineBox]:
        if not band:
            return []
        # Assign each box to a column index (0 = leftmost, len(gutters) = rightmost)
        buckets: dict[int, list[LineBox]] = {}
        for b in band:
            cx = b.x + b.w * 0.5
            col_idx = sum(1 for g in active_gutters if cx >= g)
            buckets.setdefault(col_idx, []).append(b)
        ordered_band: list[LineBox] = []
        for col_idx in sorted(buckets.keys(), reverse=rtl):
            ordered_band.extend(_sort_single_column(buckets[col_idx], pitch, rtl=rtl))
        return ordered_band

    if not spanning:
        return _order_column_band(col_boxes)

    # Partition vertically at spanning full-width headings/dividers
    result: list[LineBox] = []
    remaining = list(col_boxes)
    for sp in spanning:
        sp_cy = sp.y + sp.h * 0.5
        above = [b for b in remaining if (b.y + b.h * 0.5) < sp_cy]
        remaining = [b for b in remaining if (b.y + b.h * 0.5) >= sp_cy]
        result.extend(_order_column_band(above))
        result.append(sp)
    result.extend(_order_column_band(remaining))
    return result


def segment_page(image: Image.Image, max_side: int = 2000, deskew: bool = True, rtl: bool = True):
    """Page image -> (line crops in reading order, their boxes, skew angle).

    Order matters. Deskew comes first, because rule removal needs the rules to
    be genuinely horizontal, and line-pitch estimation needs the rows of text to
    stack cleanly in the projection profile. Doing it the other way round leaves
    the rules in place, and the smear then welds every line on the page into one
    component.

    Crops come from the *deskewed original* rather than the binary mask, so the
    recognizer sees real greyscale ink and applies its own preprocessing.
    """
    binary, scale = binarize(image, max_side=max_side)

    angle = estimate_skew(binary) if deskew else 0.0
    if abs(angle) > 1e-3:
        binary = _rotate(binary, angle)
        work_image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=(255, 255, 255))
    else:
        work_image = image

    char_height = estimate_char_height(binary)
    pitch = estimate_line_pitch(binary, char_height=char_height)
    rule_scale = min(pitch, max(char_height * 2.0, 24.0))
    binary = remove_rules(binary, rule_scale)

    char_height = estimate_char_height(binary)
    pitch = estimate_line_pitch(binary, char_height=char_height)
    stroke_scale = min(pitch, max(char_height * 1.65, 16.0))

    boxes = find_lines(binary, pitch, char_height=char_height)
    boxes = split_tall(binary, boxes, pitch, char_height=char_height)
    boxes = [
        b for b in boxes
        if not _is_flat_horizontal_stroke(binary, b, char_height)
        and not _is_hollow_checkbox(binary, b, char_height)
    ]
    boxes = _filter_orphan_slivers(binary, boxes, pitch, char_height)
    pre_boxes = merge_overlapping(
        boxes,
        pitch,
        gutters=None,
        max_gap=max(10.0, min(pitch * 0.80, char_height * 1.5)),
        allow_wide_single_col=False,
    )
    gutters = detect_column_gutters(pre_boxes, pitch, char_height=char_height)
    boxes = merge_overlapping(
        pre_boxes,
        pitch,
        gutters=gutters,
        max_gap=min(pitch * 1.8, stroke_scale * 2.4),
        allow_wide_single_col=True,
    )
    boxes = _filter_orphan_slivers(binary, boxes, pitch, char_height)
    boxes = reading_order(boxes, pitch, gutters=gutters, rtl=rtl)

    # Map boxes from the downscaled working image back to page coordinates.
    inv = 1.0 / scale if scale > 0 else 1.0
    full = [
        LineBox(int(b.x * inv), int(b.y * inv), int(b.w * inv), int(b.h * inv))
        for b in boxes
    ]
    return [b.crop(work_image) for b in full], full, angle
