"""A short vertical clip of the day's closest call. Pillow draws every frame, ffmpeg encodes them. No music, no audio track.

The picture is a radar centred on the Starlink satellite with log-scale rings from 1 m to
1,000 km. The other object closes in along a fixed bearing. Its distance follows the
straight-line approach DODGE's screen itself uses near closest approach:

    separation(t) = sqrt(miss^2 + (closing speed * t)^2),  t = time before closest approach

so the readout and the blip are the numbers the screen predicted, replayed on a
logarithmic time lapse that ends exactly at the predicted miss distance. The bearing
is cosmetic. The clip says so on screen. Nothing here is a trajectory.
"""
import math
import os
import shutil
import subprocess

import sharecard as sc
import sharedata as sd

W, H, FPS, SECONDS = 1080, 1920, 30, 8.0
FRAMES = int(FPS * SECONDS)
T_FADE = 0.7          # fade in
T_DESCENT = (0.7, 5.6)  # the approach
T_LOCK = 5.6          # blip stops at the predicted miss
T_LABEL = 6.3         # callout appears
CX, CY, R = 540, 1150, 285
DECADES = (-3.0, 3.0)   # log10 km: 1 m to 1,000 km
M = 72
TAU_MAX = 90.0           # seconds before closest approach where the clip starts


def have_ffmpeg():
    return shutil.which("ffmpeg") is not None


def radius_for(d_km):
    x = (math.log10(max(d_km, 10 ** DECADES[0])) - DECADES[0]) / (DECADES[1] - DECADES[0])
    return R * min(1.0, max(0.0, x))


def separation(miss, vrel, tau):
    return math.sqrt(miss * miss + (vrel * tau) ** 2)


def tau_end(miss, vrel):
    """Where the approach stops being visibly different from the miss distance, in seconds."""
    if vrel <= 0:
        return 1.0
    return max(1e-6, miss / vrel / 30.0)


def tau_at(t, miss, vrel):
    """Time before closest approach, in seconds, at clip time t: constant decades per second (log time lapse)."""
    a, b = T_DESCENT
    if t <= a:
        return TAU_MAX
    if t >= b:
        return 0.0
    p = (t - a) / (b - a)
    lo = tau_end(miss, vrel)
    return TAU_MAX * (lo / TAU_MAX) ** p


def sep_text(km):
    """(figure, unit) for the big readout."""
    if km >= 100:
        return f"{km:,.0f}", "km"
    if km >= 10:
        return f"{km:.1f}", "km"
    if km >= 1 or math.floor(km * 1000 + 0.5) >= 1000:
        return f"{km:.2f}", "km"
    m = math.floor(km * 1000 + 0.5)
    return ("<1", "m") if m < 1 else (f"{m}", "m")


def tau_text(tau):
    if tau >= 10:
        return f"T-{tau:.0f} s"
    if tau >= 1:
        return f"T-{tau:.1f} s"
    if tau >= 0.01:
        return f"T-{tau * 1000:.0f} ms"
    return f"T-{tau * 1000:.1f} ms"


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def bearing_for(p):
    return math.radians(112 + (p.starlink_id * 3 + p.other_id * 5) % 52)


def static_layer(d, p):
    """Everything that does not move. Returns the Canvas (kept so tests can read .texts)."""
    c = sc.Canvas(W, H)
    sc.brand_bar(c, 262, f"Screen of {sd.fmt_date(d.day)}", M, size=26)
    sc.eyebrow(c, M, 372, "Closest predicted pass of the day", 22)
    sc.names_block(c, M, 770, p, W - 2 * M, 46, 20)
    # distance rings, log scale
    for k in range(-3, 4):
        r = radius_for(10.0 ** k)
        if r <= 1:
            continue
        c.circle(CX, CY, r, outline=(170, 185, 210), width=1.6, alpha=54 if k < 3 else 96)
    spoke = math.radians(-34)
    for k, lab in ((-2, "10 m"), (-1, "100 m"), (0, "1 km"), (1, "10 km"), (2, "100 km"), (3, "1,000 km")):
        r = radius_for(10.0 ** k)
        x, y = CX + r * math.cos(spoke), CY - r * math.sin(spoke)
        c.text(x + 8, y + 20, lab, sc.font("mono", 17, 500), sc.T3, upper=True, track=1.0)
    c.text(CX, CY + R + 34, "Relative to the Starlink satellite. Log scale. Schematic: the bearing is not real.",
           sc.font("mono", 15, 500), sc.T4, anchor="m", track=0.6, upper=True)
    # the Starlink satellite sits at the centre
    c.circle(CX, CY, 24, fill=sc.STAR, alpha=34)
    c.circle(CX, CY, 9, fill=sc.STAR)
    sc.honesty(c, M, 1522, W - 2 * M, 20, sc.T3)
    sc.footer(c, 1588, M, 19)
    return c


def frame_at(base, d, p, t, trail_pts):
    """One frame as a PIL image. base is the static Canvas; it is not modified."""
    c = sc.Canvas(W, H)
    c.img = base.img.copy()
    c.draw = sc.ImageDraw.Draw(c.img)
    c.texts = []
    miss, vrel = p.miss_km, p.vrel_kms
    phi = bearing_for(p)
    tau = tau_at(t, miss, vrel)
    locked = t >= T_LOCK
    sep = miss if locked else separation(miss, vrel, tau)
    r = radius_for(sep)
    bx, by = CX + r * math.cos(phi), CY - r * math.sin(phi)
    started = t >= 0.5
    # readout
    fig, unit = sep_text(sep)
    col = sc.mix(sc.T1, sc.SIGNAL, ease((t - T_LOCK) / 0.4)) if locked else sc.T1
    sc.bignum(c, M, 650, fig, "km apart" if unit == "km" else ("metre apart" if fig in ("<1", "1") else "metres apart"), 270 if len(fig) <= 5 else 230, 30, color=col)
    c.text(W - M, 440, "Time before closest approach" if not locked else "Predicted closest approach",
           sc.font("mono", 17, 500), sc.T4, anchor="r", track=1.6, upper=True)
    c.text(W - M, 492, tau_text(tau) if not locked else f"{sd.fmt_hhmm(p.tca)} UTC", sc.font("mono", 40, 500), sc.T1, anchor="r")
    # trail and blip
    if started:
        pts = [q for q in trail_pts if q[0] <= t][-14:]
        for i in range(1, len(pts)):
            a = int(255 * 0.55 * i / len(pts))
            c.line(pts[i - 1][1], pts[i][1], sc.SIGNAL, 3, a, cap=False)
        c.circle(bx, by, 22, fill=sc.SIGNAL, alpha=40)
        c.circle(bx, by, 9, fill=sc.SIGNAL)
    if locked:
        k = (t - T_LOCK) / 0.9
        if k < 1:
            c.circle(bx, by, 14 + 56 * ease(k), outline=sc.SIGNAL, width=2.4, alpha=int(255 * (1 - k)))
        c.circle(bx, by, 17, outline=sc.SIGNAL, width=2.6)
    if t >= T_LABEL:
        a = ease((t - T_LABEL) / 0.35)
        f = sc.font("mono", 22, 500)
        label = sc.label_for(p)
        wtxt = sum(c.measure(s, f) for s, _ in label) + 32
        bx0 = min(max(bx - wtxt / 2, M), W - M - wtxt)
        by0 = by - 92
        if a > 0.02:
            layer = sc.Canvas(W, H)
            layer.img = c.img.copy()
            layer.draw = sc.ImageDraw.Draw(layer.img)
            layer.texts = []
            layer.line((bx, by - 20), (bx, by0 + 40), (70, 74, 82), 1.6)
            layer.box(bx0, by0, bx0 + wtxt, by0 + 42, sc.RAISED, sc.BOX_LINE, radius=8, width=1.5)
            x = bx0 + 16
            for s, colr in label:
                x += layer.text(x, by0 + 29, s, f, colr)
            c.img = sc.Image.blend(c.img, layer.img, a)
            c.draw = sc.ImageDraw.Draw(c.img)
            c.texts += layer.texts
    if t >= T_LABEL and d.scope == "under-5km":
        c.text(M, 1448, "No predicted pass under 1 km in this screen", sc.font("mono", 18, 500), sc.SIGNAL, track=1.2, upper=True)
    if t < T_FADE:
        c.img = sc.Image.blend(sc.Image.new("RGB", (W, H), sc.BG), c.img, ease(t / T_FADE))
    return c.img


def trail_points(p):
    """Blip positions over the whole clip, sampled every frame, so the trail can be drawn from the past."""
    phi = bearing_for(p)
    pts = []
    for i in range(FRAMES):
        t = i / FPS
        sep = p.miss_km if t >= T_LOCK else separation(p.miss_km, p.vrel_kms, tau_at(t, p.miss_km, p.vrel_kms))
        r = radius_for(sep)
        pts.append((t, (CX + r * math.cos(phi), CY - r * math.sin(phi))))
    return pts


def render_frames(d, p):
    """Yield FRAMES PIL images. Pure drawing, no ffmpeg."""
    base = static_layer(d, p)
    pts = trail_points(p)
    for i in range(FRAMES):
        yield frame_at(base, d, p, i / FPS, pts)


def ffmpeg_cmd(out_path):
    return ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
            "-r", str(FPS), "-i", "pipe:0", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "24",
            "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-movflags", "+faststart", "-r", str(FPS), out_path]


def render(d, out_path, timeout=300):
    """Render the clip to out_path (an .mp4). Returns {"width","height","duration_s","fps"}. Raises sd.ShareError."""
    p = d.top
    if p is None:
        raise sd.ShareError("no pass to animate")
    if not have_ffmpeg():
        raise sd.ShareError("ffmpeg not found")
    # A list of arguments, never a shell: nothing from the data can reach a command line. Frames go in on a pipe.
    with subprocess.Popen(ffmpeg_cmd(out_path), stdin=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            for img in render_frames(d, p):
                proc.stdin.write(img.tobytes())
            proc.stdin.close()
            err = proc.stderr.read().decode("utf-8", "replace")
            code = proc.wait(timeout=timeout)
        except (BrokenPipeError, subprocess.TimeoutExpired, OSError) as e:
            proc.kill()
            raise sd.ShareError(f"ffmpeg failed: {e!r}") from e
    if code != 0 or not os.path.exists(out_path) or os.path.getsize(out_path) == 0:
        raise sd.ShareError(f"ffmpeg exited {code}: {err[-300:]}")
    return {"width": W, "height": H, "duration_s": SECONDS, "fps": FPS}
