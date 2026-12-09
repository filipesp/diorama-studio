# Changelog

## 8.2
- The add-on interface is now in English: panel, buttons, messages and warnings.

## 8.1
- Videos are named after the project file and the style (e.g. `neon.blend` in Neon → `neon_0001-0480.mp4`), so one render never overwrites another project's video. Applies to both direct and safe render. A custom path set in Output Properties is kept.
- The panel shows the output video name.

## 8.0
- New **Style** dropdown: Low poly, Pixel art and **Neon**.
- Neon: dark scene with every edge lit up in pink and cyan, with glow (~3 s per frame at 1080p).

## 7.9
- Arcade-style Pixel art: rendered at a true 270×270 and upscaled with no blur, more vivid colors, purple shadows instead of pure black, no hatching.
- Safe render: frames from a different scene are moved to `antigos_<date>` instead of ending up in the new video; wrong-size frames are re-rendered; the frame check can no longer crash the render.

## 7.8
- First version of Pixel art.

## 7.7
- **Fast high** quality: 1080 px with compositor-based outlines (16 s video in ~17 min, versus ~2 h on High).

## 7.6
- Safe render detects and re-renders frames corrupted by the GPU by comparing each frame with its neighbors.

## 7.5
- Safe render runs in a separate Blender process, in the background and at low priority. If cancelled, it resumes where it stopped.

## 7.4
- **Render video (safe)** button: renders frame by frame, re-renders black frames and assembles the MP4 with sound.

## 7.3
- Rebuilt waterfall: smaller, narrower rocky peak, arched fall with animated streaks and foam in the pool.

## 7.2
- No more waterfalls leaking down the block's sides; a dirt rim closes off the block.

## 7.1
- The waterfall mountain scrolls along with the terrain; glow works in Blender 5.x; **Check collision** button; old WAV files are cleaned up.
