import tkinter as tk
from tkinter import ttk, filedialog
from tkinter import scrolledtext
from PIL import Image
import math
import os
from collections import defaultdict

# -------------------------
# Helpers (equation building)
# -------------------------
def clamp_expr(x, lo, hi):
    return f"max(min({x},{hi}),{lo})"

def ramp_expr(u, a, b):
    # R(u;a,b) = clamp(u,a,b) - a
    return f"({clamp_expr(u, a, b)}-{a})"

def compress_deltas(coords):
    """
    coords: [(x,z), ...]  (float, float) in block units
    Return: x0,z0, segments[(a,b,dx,dz)], L
    segment (a,b) covers step indices [a..b) (b>a)
    """
    L = len(coords)
    if L == 0:
        return 0.0, 0.0, [], 0
    if L == 1:
        return coords[0][0], coords[0][1], [], 1

    deltas = []
    for i in range(1, L):
        deltas.append((coords[i][0] - coords[i-1][0], coords[i][1] - coords[i-1][1]))

    segs = []
    a = 0
    cur = deltas[0]
    for i in range(1, len(deltas)):
        if deltas[i] != cur:
            segs.append((a, i, cur[0], cur[1]))
            a = i
            cur = deltas[i]
    segs.append((a, len(deltas), cur[0], cur[1]))
    return coords[0][0], coords[0][1], segs, L

def build_equations(coords, hold_t=1):
    """
    t is EffectLib's time variable; user explained "particles controls how many t steps per tick".
    We keep equation in terms of t only, using:
      u = floor((t % (L*hold_t))/hold_t)
    """
    hold = max(1, int(hold_t))
    x0, z0, segs, L = compress_deltas(coords)
    if L <= 0:
        return "0", "0", 0, 0

    if hold == 1:
        u = f"(t % {L})"
    else:
        u = f"floor((t % {L*hold}) / {hold})"

    x_terms = [f"{x0:.6f}"]
    z_terms = [f"{z0:.6f}"]

    for (a, b, dx, dz) in segs:
        if b == a:
            continue
        R = ramp_expr(u, a, b)
        if abs(dx) > 1e-12:
            x_terms.append(f"({R})*{dx:.6f}")
        if abs(dz) > 1e-12:
            z_terms.append(f"({R})*{dz:.6f}")

    return " + ".join(x_terms), " + ".join(z_terms), L, len(segs)

# -------------------------
# Image clustering (threshold)
# -------------------------
def rgb_dist(a, b):
    return math.sqrt((a[0]-b[0])**2 + (a[1]-b[1])**2 + (a[2]-b[2])**2)

def cluster_pixels_threshold(pixels, color_threshold, max_clusters, ignore_alpha0=True):
    """
    pixels: [(x,y,(r,g,b,a)), ...] deterministic order
    threshold-based clustering with running centroid
    """
    thr = float(color_threshold)
    maxN = int(max_clusters)
    clusters = []

    for (x, y, rgba) in pixels:
        r, g, b, a = rgba
        if ignore_alpha0 and a == 0:
            continue

        assigned = None
        for cl in clusters:
            if rgb_dist((r, g, b), cl["centroid"]) <= thr:
                assigned = cl
                break

        if assigned is None:
            if len(clusters) < maxN:
                clusters.append({
                    "centroid": (float(r), float(g), float(b)),
                    "sum": [float(r), float(g), float(b)],
                    "count": 1,
                    "pts": [(x, y)]
                })
                continue

            # Cluster limit reached: ignore threshold and assign to nearest centroid.
            assigned = min(clusters, key=lambda c: rgb_dist((r, g, b), c["centroid"]))

        assigned["pts"].append((x, y))
        assigned["sum"][0] += r
        assigned["sum"][1] += g
        assigned["sum"][2] += b
        assigned["count"] += 1
        assigned["centroid"] = (
            assigned["sum"][0] / assigned["count"],
            assigned["sum"][1] / assigned["count"],
            assigned["sum"][2] / assigned["count"],
        )

    for cl in clusters:
        rr = int(round(cl["centroid"][0]))
        gg = int(round(cl["centroid"][1]))
        bb = int(round(cl["centroid"][2]))
        cl["color"] = (max(0, min(255, rr)), max(0, min(255, gg)), max(0, min(255, bb)))

    clusters.sort(key=lambda c: len(c["pts"]), reverse=True)
    return clusters

def build_row_runs_path(pts):
    """
    Make a path that increases constant deltas: group by row and expand contiguous x runs.
    """
    by_row = defaultdict(list)
    for x, y in pts:
        by_row[y].append(x)

    path = []
    for y in sorted(by_row.keys()):
        xs = sorted(by_row[y])
        run_start = xs[0]
        prev = xs[0]
        for x in xs[1:]:
            if x == prev + 1:
                prev = x
                continue
            for xx in range(run_start, prev + 1):
                path.append((xx, y))
            run_start = x
            prev = x
        for xx in range(run_start, prev + 1):
            path.append((xx, y))

    seen = set()
    uniq = []
    for p in path:
        if p in seen:
            continue
        seen.add(p)
        uniq.append(p)
    return uniq

# -------------------------
# YAML rendering (your fixed "base effect")
# -------------------------
def render_effect_yaml_block(
    location, source_location,
    update_directions, update_locations,
    particle, particle_size, priod, particle_count_value, particles, color,
    offx, offy, offz,
    pitch_offset, pitch,
    yaw_offset, yaw,
    include_pitch, include_yaw,
    x_eq, y_eq, z_eq,
    duration
):
    # Match the indentation and structure you provided.
    # x_equation/z_equation are emitted with folded style (>) so long expressions remain valid.
    ud = "true" if update_directions else "false"
    ul = "true" if update_locations else "false"

    # y_equation: allow numeric or expression string
    y_line = str(y_eq).strip()
    if y_line == "":
        y_line = "0"

    lines = [
        f"    - location: {location}",
        f"      source_location: {source_location}",
        "      effectlib:",
        f"        update_directions: {ud}",
        f"        update_locations: {ul}",
        "        class: Equation",
        f"        particle: {particle}",
        f"        particle_size: {particle_size}",
        f"        priod: {priod}",
        f"        particle_count: {particle_count_value}",
        f"        particles: {particles}",
        f"        color: \"{color}\"",
        f"        particle_offset_x: {offx}",
        f"        particle_offset_y: {offy}",
        f"        particle_offset_z: {offz}",
    ]
    if include_pitch:
        lines.append(f"        pitch_offset: {pitch_offset}")
        lines.append(f"        pitch: {pitch}")
    if include_yaw:
        lines.append(f"        yaw_offset: {yaw_offset}")
        lines.append(f"        yaw: {yaw}")
    lines.extend([
        "        x_equation: >",
        f"          {x_eq}",
        f"        y_equation: {y_line}",
        "        z_equation: >",
        f"          {z_eq}",
        f"        duration: {duration}",
    ])
    return "\n".join(lines) + "\n"

# -------------------------
# GUI
# -------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Magic Equation Effect Generator")
        self.geometry("1100x820")
        self.minsize(960, 700)

        self.img = None
        self.img_path = None

        self._build_ui()

    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.option_add("*Font", "{Segoe UI} 9")
        style.configure("TLabelframe", padding=8)
        style.configure("TLabelframe.Label", font=("Segoe UI Semibold", 9))

        root = ttk.Frame(self, padding=10)
        root.pack(fill="both", expand=True)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(3, weight=1)

        # --- Template vars (your base effect) ---
        self.location_var = tk.StringVar(value="origin")
        self.source_location_var = tk.StringVar(value="feet")
        self.update_directions_var = tk.BooleanVar(value=False)
        self.update_locations_var = tk.BooleanVar(value=False)

        self.particle_var = tk.StringVar(value="redstone")
        self.particle_size_var = tk.StringVar(value="0.7")
        self.priod_var = tk.StringVar(value="1")
        self.template_particle_count_var = tk.StringVar(value="1")
        self.particles_var = tk.IntVar(value=100)  # t steps per tick (per your explanation)
        self.auto_particles_var = tk.BooleanVar(value=True)
        self.color_var = tk.StringVar(value="#000000")
        self.use_cluster_color_var = tk.BooleanVar(value=True)

        self.offx_var = tk.StringVar(value="0")
        self.offy_var = tk.StringVar(value="0")
        self.offz_var = tk.StringVar(value="0")

        self.y_equation_var = tk.StringVar(value="0")
        self.duration_var = tk.StringVar(value="50")  # You treat 50ms = 1tick; keep as editable string.

        # --- Generator vars ---
        self.scale_var = tk.DoubleVar(value=0.20)
        self.spatial_step_var = tk.IntVar(value=1)
        self.hold_t_var = tk.IntVar(value=1)  # same point repeated this many t steps
        self.color_threshold_var = tk.DoubleVar(value=40.0)
        self.max_clusters_var = tk.IntVar(value=6)
        self.ignore_alpha0_var = tk.BooleanVar(value=True)
        self.max_points_per_effect_var = tk.IntVar(value=300)
        self.plane_var = tk.StringVar(value="XZ")
        self.eq_offset_x_var = tk.StringVar(value="0")
        self.eq_offset_y_var = tk.StringVar(value="0")
        self.eq_offset_z_var = tk.StringVar(value="0")
        self.pitch_offset_var = tk.StringVar(value="0")
        self.pitch_var = tk.StringVar(value="0")
        self.yaw_offset_var = tk.StringVar(value="0")
        self.yaw_var = tk.StringVar(value="0")
        self.include_pitch_var = tk.BooleanVar(value=False)
        self.include_yaw_var = tk.BooleanVar(value=False)

        # --- Top: file ---
        top = ttk.Frame(root)
        top.grid(row=0, column=0, sticky="ew")
        top.columnconfigure(1, weight=1)
        ttk.Button(top, text="Select Image", command=self.select_image).grid(row=0, column=0, sticky="w")
        self.file_label = ttk.Label(top, text="No image selected")
        self.file_label.grid(row=0, column=1, sticky="ew", padx=(8, 0))

        content = ttk.Frame(root)
        content.grid(row=1, column=0, sticky="ew", pady=(8, 6))
        content.columnconfigure(0, weight=1)
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)

        # --- Template section ---
        tmpl = ttk.LabelFrame(content, text="Template (Base Effect Shape)")
        tmpl.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        tmpl.columnconfigure(1, weight=1)
        tmpl.columnconfigure(3, weight=1)

        # --- Generator section ---
        gen = ttk.LabelFrame(content, text="Generator (Image -> 2D equations)")
        gen.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        gen.columnconfigure(1, weight=1)
        gen.columnconfigure(3, weight=1)

        def grid_field(parent, row, col, label, widget):
            ttk.Label(parent, text=label).grid(row=row, column=col, sticky="w", padx=(0, 6), pady=2)
            widget.grid(row=row, column=col + 1, sticky="ew", padx=(0, 10), pady=2)

        grid_field(tmpl, 0, 0, "location", ttk.Entry(tmpl, textvariable=self.location_var))
        grid_field(tmpl, 0, 2, "source_location", ttk.Entry(tmpl, textvariable=self.source_location_var))

        ttk.Label(tmpl, text="update flags").grid(row=1, column=0, sticky="w", padx=(0, 6), pady=2)
        flags = ttk.Frame(tmpl)
        flags.grid(row=1, column=1, columnspan=3, sticky="w", pady=2)
        ttk.Checkbutton(flags, text="update_directions", variable=self.update_directions_var).pack(side="left")
        ttk.Checkbutton(flags, text="update_locations", variable=self.update_locations_var).pack(side="left", padx=(10, 0))

        grid_field(tmpl, 2, 0, "particle", ttk.Entry(tmpl, textvariable=self.particle_var))
        grid_field(tmpl, 2, 2, "particle_size", ttk.Entry(tmpl, textvariable=self.particle_size_var))
        grid_field(tmpl, 3, 0, "priod (ticks per 1 tick)", ttk.Entry(tmpl, textvariable=self.priod_var))
        grid_field(tmpl, 3, 2, "particle_count", ttk.Entry(tmpl, textvariable=self.template_particle_count_var))
        ttk.Label(tmpl, text="particles (t steps per tick)").grid(row=4, column=0, sticky="w", padx=(0, 6), pady=2)
        particles_row = ttk.Frame(tmpl)
        particles_row.grid(row=4, column=1, columnspan=3, sticky="ew", pady=2)
        particles_row.columnconfigure(0, weight=1)
        self.particles_entry = ttk.Entry(particles_row, textvariable=self.particles_var)
        self.particles_entry.grid(row=0, column=0, sticky="ew")
        ttk.Checkbutton(
            particles_row,
            text="auto (1 tick)",
            variable=self.auto_particles_var,
            command=self._toggle_particles_entry,
        ).grid(row=0, column=1, padx=(8, 0))
        self._toggle_particles_entry()

        ttk.Label(tmpl, text="color").grid(row=5, column=0, sticky="w", padx=(0, 6), pady=2)
        color_row = ttk.Frame(tmpl)
        color_row.grid(row=5, column=1, columnspan=3, sticky="ew", pady=2)
        color_row.columnconfigure(0, weight=1)
        self.color_entry = ttk.Entry(color_row, textvariable=self.color_var)
        self.color_entry.grid(row=0, column=0, sticky="ew")
        ttk.Checkbutton(
            color_row,
            text="use cluster color",
            variable=self.use_cluster_color_var,
            command=self._toggle_color_entry,
        ).grid(row=0, column=1, padx=(8, 0))
        self._toggle_color_entry()

        grid_field(tmpl, 6, 0, "particle_offset_x", ttk.Entry(tmpl, textvariable=self.offx_var))
        grid_field(tmpl, 6, 2, "particle_offset_y", ttk.Entry(tmpl, textvariable=self.offy_var))
        grid_field(tmpl, 7, 0, "particle_offset_z", ttk.Entry(tmpl, textvariable=self.offz_var))
        self.fixed_axis_label = ttk.Label(tmpl, text="fixed axis expression (Y)")
        self.fixed_axis_label.grid(row=7, column=2, sticky="w", padx=(0, 6), pady=2)
        self.fixed_axis_entry = ttk.Entry(tmpl, textvariable=self.y_equation_var)
        self.fixed_axis_entry.grid(row=7, column=3, sticky="ew", padx=(0, 10), pady=2)

        grid_field(tmpl, 8, 0, "x_eq_offset", ttk.Entry(tmpl, textvariable=self.eq_offset_x_var))
        grid_field(tmpl, 8, 2, "y_eq_offset", ttk.Entry(tmpl, textvariable=self.eq_offset_y_var))
        grid_field(tmpl, 9, 0, "z_eq_offset", ttk.Entry(tmpl, textvariable=self.eq_offset_z_var))

        ttk.Label(tmpl, text="pitch_offset").grid(row=10, column=0, sticky="w", padx=(0, 6), pady=2)
        ttk.Entry(tmpl, textvariable=self.pitch_offset_var).grid(row=10, column=1, sticky="ew", padx=(0, 10), pady=2)
        ttk.Label(tmpl, text="pitch").grid(row=10, column=2, sticky="w", padx=(0, 6), pady=2)
        pitch_frame = ttk.Frame(tmpl)
        pitch_frame.grid(row=10, column=3, sticky="ew", pady=2)
        pitch_frame.columnconfigure(0, weight=1)
        ttk.Entry(pitch_frame, textvariable=self.pitch_var).grid(row=0, column=0, sticky="ew")
        ttk.Checkbutton(pitch_frame, text="use", variable=self.include_pitch_var).grid(row=0, column=1, padx=(8, 0))

        ttk.Label(tmpl, text="yaw_offset").grid(row=11, column=0, sticky="w", padx=(0, 6), pady=2)
        ttk.Entry(tmpl, textvariable=self.yaw_offset_var).grid(row=11, column=1, sticky="ew", padx=(0, 10), pady=2)
        ttk.Label(tmpl, text="yaw").grid(row=11, column=2, sticky="w", padx=(0, 6), pady=2)
        yaw_frame = ttk.Frame(tmpl)
        yaw_frame.grid(row=11, column=3, sticky="ew", pady=2)
        yaw_frame.columnconfigure(0, weight=1)
        ttk.Entry(yaw_frame, textvariable=self.yaw_var).grid(row=0, column=0, sticky="ew")
        ttk.Checkbutton(yaw_frame, text="use", variable=self.include_yaw_var).grid(row=0, column=1, padx=(8, 0))

        grid_field(tmpl, 12, 0, "duration (ms)", ttk.Entry(tmpl, textvariable=self.duration_var))

        grid_field(gen, 0, 0, "scale (block/px)", ttk.Entry(gen, textvariable=self.scale_var))
        grid_field(gen, 0, 2, "spatial_step (every N px)", ttk.Entry(gen, textvariable=self.spatial_step_var))
        grid_field(gen, 1, 0, "hold_t", ttk.Entry(gen, textvariable=self.hold_t_var))
        grid_field(gen, 1, 2, "color_distance_threshold", ttk.Entry(gen, textvariable=self.color_threshold_var))
        grid_field(gen, 2, 0, "max_clusters (N)", ttk.Entry(gen, textvariable=self.max_clusters_var))
        grid_field(gen, 2, 2, "max_points_per_effect", ttk.Entry(gen, textvariable=self.max_points_per_effect_var))

        plane_row = ttk.Frame(gen)
        plane_row.grid(row=3, column=0, columnspan=4, sticky="w", pady=(4, 0))
        ttk.Label(plane_row, text="plane (2 axes)").pack(side="left")
        plane_combo = ttk.Combobox(
            plane_row,
            textvariable=self.plane_var,
            values=("XZ", "XY", "YZ"),
            state="readonly",
            width=6,
        )
        plane_combo.pack(side="left", padx=(6, 0))

        ttk.Checkbutton(gen, text="ignore alpha=0", variable=self.ignore_alpha0_var).grid(
            row=4, column=0, columnspan=4, sticky="w", pady=(4, 0)
        )

        self.plane_var.trace_add("write", lambda *_: self._update_plane_label())
        self._update_plane_label()

        btns = ttk.Frame(root)
        btns.grid(row=2, column=0, sticky="ew", pady=(2, 6))
        ttk.Button(btns, text="Output Template Only (blank x/z)", command=self.output_template_only).pack(side="left")
        ttk.Button(btns, text="Generate from Image (x/z inserted)", command=self.generate_from_image).pack(side="left", padx=8)
        ttk.Button(btns, text="Copy Output", command=self.copy_output).pack(side="left", padx=8)

        # --- Output ---
        out_frame = ttk.LabelFrame(root, text="Output")
        out_frame.grid(row=3, column=0, sticky="nsew")
        out_frame.rowconfigure(0, weight=1)
        out_frame.columnconfigure(0, weight=1)
        self.out = scrolledtext.ScrolledText(out_frame, height=24)
        self.out.grid(row=0, column=0, sticky="nsew")

    def select_image(self):
        path = filedialog.askopenfilename(filetypes=[("Images", "*.png *.jpg *.jpeg")])
        if not path:
            return
        self.img_path = path
        self.img = Image.open(path).convert("RGBA")
        self.file_label.config(text=f"{path} ({self.img.width}x{self.img.height})")

    def _toggle_particles_entry(self):
        state = "disabled" if self.auto_particles_var.get() else "normal"
        self.particles_entry.config(state=state)

    def _toggle_color_entry(self):
        state = "disabled" if self.use_cluster_color_var.get() else "normal"
        self.color_entry.config(state=state)

    def _axis_plane(self):
        plane = self.plane_var.get().strip().upper()
        if plane not in ("XZ", "XY", "YZ"):
            plane = "XZ"
        return plane

    def _update_plane_label(self):
        axis = {"XZ": "Y", "XY": "Z", "YZ": "X"}[self._axis_plane()]
        self.fixed_axis_label.config(text=f"fixed axis expression ({axis})")

    def _apply_eq_offset(self, eq, offset):
        eq_str = str(eq).strip()
        off_str = str(offset).strip()
        if eq_str == "" and off_str == "":
            return ""
        if eq_str == "":
            eq_str = "0"
        if off_str == "" or off_str == "0":
            return eq_str
        return f"({eq_str}) + ({off_str})"

    def output_template_only(self):
        particles = "AUTO" if self.auto_particles_var.get() else int(self.particles_var.get())
        plane = self._axis_plane()
        fixed_eq = self.y_equation_var.get()
        if plane == "XZ":
            x_eq, y_eq, z_eq = "", fixed_eq, ""
        elif plane == "XY":
            x_eq, y_eq, z_eq = "", "", fixed_eq
        else:
            x_eq, y_eq, z_eq = fixed_eq, "", ""
        x_eq = self._apply_eq_offset(x_eq, self.eq_offset_x_var.get())
        y_eq = self._apply_eq_offset(y_eq, self.eq_offset_y_var.get())
        z_eq = self._apply_eq_offset(z_eq, self.eq_offset_z_var.get())
        block = render_effect_yaml_block(
            location=self.location_var.get().strip() or "origin",
            source_location=self.source_location_var.get().strip() or "feet",
            update_directions=bool(self.update_directions_var.get()),
            update_locations=bool(self.update_locations_var.get()),
            particle=self.particle_var.get().strip() or "redstone",
            particle_size=self.particle_size_var.get().strip() or "0.7",
            priod=self.priod_var.get().strip() or "1",
            particle_count_value=self.template_particle_count_var.get().strip() or "1",
            particles=particles,
            color=self.color_var.get().strip() or "#ffffff",
            offx=self.offx_var.get().strip() or "0",
            offy=self.offy_var.get().strip() or "0",
            offz=self.offz_var.get().strip() or "0",
            pitch_offset=self.pitch_offset_var.get().strip() or "0",
            pitch=self.pitch_var.get().strip() or "0",
            yaw_offset=self.yaw_offset_var.get().strip() or "0",
            yaw=self.yaw_var.get().strip() or "0",
            include_pitch=bool(self.include_pitch_var.get()),
            include_yaw=bool(self.include_yaw_var.get()),
            x_eq=x_eq,
            y_eq=y_eq,
            z_eq=z_eq,
            duration=self.duration_var.get().strip() or "50",
        )
        self.out.delete("1.0", tk.END)
        self.out.insert(tk.END, "# Template only (x/z are blank placeholders)\n")
        self.out.insert(tk.END, block)

    def copy_output(self):
        text = self.out.get("1.0", tk.END).rstrip("\n")
        if text == "":
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()

    def generate_from_image(self):
        if self.img is None:
            self.out.delete("1.0", tk.END)
            self.out.insert(tk.END, "ERROR: No image selected.\n")
            return

        w, h = self.img.width, self.img.height
        scale = float(self.scale_var.get())
        sstep = max(1, int(self.spatial_step_var.get()))
        hold_t = max(1, int(self.hold_t_var.get()))
        split_cap = max(50, int(self.max_points_per_effect_var.get()))

        # gather pixels in deterministic grid order
        xs = list(range(0, w, sstep))
        ys = list(range(0, h, sstep))
        if xs and xs[-1] != w - 1:
            xs.append(w - 1)
        if ys and ys[-1] != h - 1:
            ys.append(h - 1)

        x_index = {x: i for i, x in enumerate(xs)}
        y_index = {y: i for i, y in enumerate(ys)}

        # center (compressed grid so spatial_step doesn't create gaps)
        w_s = len(xs)
        h_s = len(ys)
        ox = (w_s - 1) / 2.0
        oz = (h_s - 1) / 2.0

        pixels = []
        for y in ys:
            for x in xs:
                pixels.append((x, y, self.img.getpixel((x, y))))

        max_clusters = max(1, int(self.max_clusters_var.get()))
        clusters = cluster_pixels_threshold(
            pixels=pixels,
            color_threshold=float(self.color_threshold_var.get()),
            max_clusters=max_clusters,
            ignore_alpha0=bool(self.ignore_alpha0_var.get()),
        )

        self.out.delete("1.0", tk.END)
        self.out.insert(tk.END, "# Generated by Magic Equation Effect Generator\n")
        image_name = os.path.basename(self.img_path)
        self.out.insert(tk.END, f"# image: {image_name}\n")
        self.out.insert(
            tk.END,
            f"# size: {w}x{h}, sampled: {w_s}x{h_s}, scale={scale}, spatial_step={sstep}, hold_t={hold_t}\n\n",
        )

        plane = self._axis_plane()
        fixed_eq = self.y_equation_var.get().strip() or "0"

        if not clusters:
            self.out.insert(
                tk.END,
                "# ERROR: No pixels after filtering. Check ignore alpha=0, max_clusters, or image content.\n",
            )
            return

        for ci, cl in enumerate(clusters):
            pts_comp = [(x_index[x], y_index[y]) for (x, y) in cl["pts"]]
            pts = build_row_runs_path(pts_comp)
            cluster_color = f"#{cl['color'][0]:02x}{cl['color'][1]:02x}{cl['color'][2]:02x}"
            use_color = cluster_color if self.use_cluster_color_var.get() else (self.color_var.get().strip() or "#ffffff")

            part = 0
            for i in range(0, len(pts), split_cap):
                chunk = pts[i:i+split_cap]
                coords = [((x - ox) * scale, (y - oz) * scale) for (x, y) in chunk]
                eq_a, eq_b, L, segs = build_equations(coords, hold_t=hold_t)
                if plane == "XZ":
                    x_eq, y_eq, z_eq = eq_a, fixed_eq, eq_b
                elif plane == "XY":
                    x_eq, y_eq, z_eq = eq_a, eq_b, fixed_eq
                else:
                    x_eq, y_eq, z_eq = fixed_eq, eq_a, eq_b
                x_eq = self._apply_eq_offset(x_eq, self.eq_offset_x_var.get())
                y_eq = self._apply_eq_offset(y_eq, self.eq_offset_y_var.get())
                z_eq = self._apply_eq_offset(z_eq, self.eq_offset_z_var.get())

                name = f"color_{ci}" + (f"_part_{part}" if part > 0 else "")
                self.out.insert(tk.END, f"# --- {name} (points={L}, segments={segs}, color={use_color}) ---\n")

                if self.auto_particles_var.get():
                    particles = L * hold_t
                else:
                    particles = int(self.particles_var.get())

                block = render_effect_yaml_block(
                    location=self.location_var.get().strip() or "origin",
                    source_location=self.source_location_var.get().strip() or "feet",
                    update_directions=bool(self.update_directions_var.get()),
                    update_locations=bool(self.update_locations_var.get()),
                    particle=self.particle_var.get().strip() or "redstone",
                    particle_size=self.particle_size_var.get().strip() or "0.7",
                    priod=self.priod_var.get().strip() or "1",
                    particle_count_value=self.template_particle_count_var.get().strip() or "1",
                    particles=particles,
                    color=use_color,
                    offx=self.offx_var.get().strip() or "0",
                    offy=self.offy_var.get().strip() or "0",
                    offz=self.offz_var.get().strip() or "0",
                    pitch_offset=self.pitch_offset_var.get().strip() or "0",
                    pitch=self.pitch_var.get().strip() or "0",
                    yaw_offset=self.yaw_offset_var.get().strip() or "0",
                    yaw=self.yaw_var.get().strip() or "0",
                    include_pitch=bool(self.include_pitch_var.get()),
                    include_yaw=bool(self.include_yaw_var.get()),
                    x_eq=x_eq,
                    y_eq=self.y_equation_var.get(),
                    z_eq=z_eq,
                    duration=self.duration_var.get().strip() or "50",
                )
                self.out.insert(tk.END, block + "\n")
                part += 1

        self.out.insert(tk.END, "# --- end ---\n")

if __name__ == "__main__":
    App().mainloop()
