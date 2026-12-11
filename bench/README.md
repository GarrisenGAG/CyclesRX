# Probes

Minimal scenes used to isolate rendering defects on gfx803. They render the same
scene on the GPU and on the CPU and compare the buffers pixel by pixel.

| Script | What it isolates |
|---|---|
| `probe2.py <plane\|sphere\|cube> <GPU\|CPU> <out.png> <POINT\|AREA\|SUN>` | one object, one light — the base case |
| `probe3.py <GPU\|CPU> <out.png> [blocker\|noblocker]` | a real cast shadow: plane, sphere, point light |
| `probe4.py <GPU\|CPU> <out.png> <light_z>` | shadow behaviour against the light distance |
| `imdiff.py <a.png> <b.png> <out.png>` | max/mean difference and the pixels over threshold |
| `imstats_bpy.py <img.png>` | row profile, black/white fraction, corners |
| `imascii.py <a.png> <b.png>` | coarse ASCII map of the difference |
| `imbbox.py <a.png> <b.png>` | bounding box of the difference |

They run inside Blender (`blender -b --factory-startup --python ...`).

**Trap:** a probe that only sets `scene.cycles.device = 'GPU'` still renders on
the CPU unless `prefs.compute_device_type = 'HIP'` is set and the device is
enabled. Then GPU and CPU "agree" trivially. `probe2.py`–`probe4.py` do it
properly; copy that part if you write a new one.
