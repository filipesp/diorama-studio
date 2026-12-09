# Diorama Studio

**A Blender add-on that generates an animated isometric diorama in one click: the terrain scrolls in a seamless loop through four biomes while fighter jets dogfight overhead, the weather shifts, day turns into night, and the soundtrack is synthesized on the fly.**

![Diorama Studio in 3 styles: Low poly, Pixel art and Neon](media/diorama_3_estilos.gif)

<p align="center"><i>The same scene in all 3 visual styles: Low poly · Pixel art · Neon</i></p>

🎬 [High-quality video (1920×720, with sound)](media/diorama_3_estilos.mp4)

---

## ✨ Features

- **Procedural looping terrain:** the world scrolls seamlessly through **desert, forest, snow and volcano**. The video ends exactly where it began, so it loops forever.
- **Aerial combat:** fighter jets with missiles, tracers, trails and explosions, flying through the scene without clipping into the terrain.
- **Dynamic weather:** clouds, rain, an animated waterfall, lava and avalanches.
- **Day and night cycle** that recolors the entire scene.
- **Procedural audio:** music and sound effects synthesized with numpy, with no external sound files.
- **Cinematic direction:** glow and image finishing in the compositor.
- **A new world every click:** each generation creates an independent scene without deleting the previous one. Change the **seed** for a different world.

## 🎨 Visual styles

| Low poly | Pixel art | Neon |
|:---:|:---:|:---:|
| ![Low poly](media/quadro_lowpoly.png) | ![Pixel art](media/quadro_pixel.png) | ![Neon](media/quadro_neon.png) |
| Hand-drawn 3D look with stepped shading and outlines | Chunky arcade pixels: rendered at a true 270×270 and upscaled with no blur | Dark scene with every edge lit up in pink and cyan neon, with glow |

Pixel art and Neon are built in the compositor and render fast, about 3 seconds per frame at 1080p.

## 📦 Installation

1. Download `diorama_studio_v8_2.zip` from **[Releases](../../releases)** (or the [`release/`](release/) folder).
2. In Blender: **Edit > Preferences > Add-ons > Install from Disk** and pick the zip. **Do not unzip it.**
3. Enable **Diorama Studio**.
4. If you are upgrading: disable the previous version and restart Blender before installing.

**Requirements:** Blender **5.x** (tested on 5.3), with the EEVEE engine.

## 🚀 Usage

In the 3D viewport, open the sidebar (**N**) and go to the **Diorama** tab.

1. Pick **Duration**, **Speed**, **Mountain height**, **Seed**, **Quality** and **Style**.
2. Tick the **biomes** and **effects** you want: combat, weather, day/night, audio and cinematic direction.
3. Click **Generate new scene**.
4. Press **Play** to watch it, **F12** for a still image, or use one of the video buttons.

> Pixel art and Neon only show up in the **render** (F12 or video), not in the 3D viewport.

### Quality presets

| Quality | Resolution | Outlines | Approx. time (16 s video) |
|---|---|---|---|
| Preview | 540 px | none | a few minutes |
| **Fast high** | 1080 px | fast, compositor-based | ~17 min |
| High | 1080 px | Freestyle | ~2 h |
| Ultra | 1080 px, denser mesh | Freestyle | slowest |

With **Pixel art** or **Neon**, every quality except Preview renders at Fast high speed.

### Rendering the video

- **Render video (direct):** renders inside the open Blender, the same as Ctrl+F12.
- **Render video (safe):** renders in a separate Blender process, in the background and at low priority, so your computer stays usable. It also:
  - saves every frame as a PNG and, if you cancel, **resumes where it stopped**;
  - re-renders **black** frames and frames **corrupted by the GPU**, by comparing each frame with its neighbors;
  - never mixes in frames from a different scene: old frames are moved to an `antigos_<date>` subfolder;
  - assembles the final MP4 with sound.

The video is named after the **project file and the style**, so one render never overwrites another project's video:
`neon.blend` in Neon → `neon_0001-0480.mp4` · `ultima.blend` in Pixel art → `ultima_pixel_0001-0480.mp4`.

### Collision check

The **Check collision** button checks every frame for a jet touching the terrain and reports the smallest clearance found.

## 🛠️ Fine-tuning

In `engine.py`, a few constants at the top of each block control the look:

| Style | Constants |
|---|---|
| Pixel art | `PIXEL_TAM` (pixel size), `PIXEL_CORES` (color levels), `PIXEL_SATURACAO` (saturation), `PIXEL_CONTORNO` (1-pixel outline) |
| Neon | `NEON_ROSA` (pink), `NEON_CIANO` (cyan), `NEON_FUNDO` (darkening), `NEON_LIMIAR` (edge threshold), `NEON_INTENSIDADE` (glow strength) |
| Low poly (Fast high) | `CONTORNO_LIMIAR` (outline threshold) |

## 📁 Project structure

```
diorama_studio/
├── __init__.py        # panel, options and buttons (direct/safe render, collision check)
├── engine.py          # builds the scene: terrain, biomes, jets, weather, lighting, sound and styles
├── cinematic.py       # glow and image finishing in the compositor
├── render_worker.py   # background safe render
├── README.txt         # quick guide
└── LEIA-ME.txt        # version notes (Portuguese)
```

## 📝 Changelog

See [CHANGELOG.md](CHANGELOG.md).

## 👤 Author

**Filipe Carvalho**
