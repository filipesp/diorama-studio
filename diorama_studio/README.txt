Diorama Studio 8.2
Procedural animated diorama generator for Blender 5.x (tested on 5.3).

Install: Edit > Preferences > Add-ons > Install from Disk, pick the ZIP (do not unzip). If upgrading, disable the previous version and restart Blender first.

Use: 3D viewport > sidebar (N) > Diorama tab. Pick duration, speed, mountain height, seed, quality and style (Low poly, Pixel art or Neon), tick biomes and effects, then click Generate new scene.
Pixel art and Neon only show up in the render (F12 or video), not in the viewport.

Render video (direct): renders in the open Blender (same as Ctrl+F12).
Render video (safe): renders in a separate Blender in the background at low priority; resumes after cancelling, re-renders black or GPU-corrupted frames, and assembles the MP4 with sound.
Videos are named after the project file and the style (e.g. neon.blend in Neon -> neon_0001-0480.mp4).

Fine-tuning (engine.py): PIXEL_TAM, PIXEL_CORES, PIXEL_SATURACAO, PIXEL_CONTORNO; NEON_ROSA, NEON_CIANO, NEON_FUNDO, NEON_LIMIAR, NEON_INTENSIDADE; CONTORNO_LIMIAR.
Version history in Portuguese: LEIA-ME.txt.
