# Arsitektur story-video-render v0.07

Restruktur berlapis dari monolit `scripts/render_v5.py` (8.000 baris)
menjadi package `scripts/renderer/`. Perilaku, output, aturan SFX,
dan aturan render persis sama dengan v0.06; kode dipindah apa adanya,
hanya dipecah per tanggung jawab.

## Peta lapisan

| Modul | Tanggung jawab |
|---|---|
| `renderer/state.py` | State global: root code/project, versi, config SFX bersama |
| `renderer/util.py` | Utilitas file/gambar atomik, probe opsi ffmpeg |
| `renderer/config.py` | Baca + validasi `config.json`, label pembicara subtitle |
| `renderer/timeline.py` | Bahasa dinamis, manifest, validasi timeline/SFX, konteks |
| `renderer/layout.py` | Layout sprite landscape/portrait, matematika slide |
| `renderer/process.py` | Probe media, checkpoint, profiling, menjalankan ffmpeg |
| `renderer/core.py` | `CoreMixin`: inisialisasi Renderer, muat scene |
| `renderer/video.py` | `VideoMixin`: filtergraph, terrain, render segmen |
| `renderer/audio.py` | `AudioMixin`: mix narasi + BGM + SFX |
| `renderer/subtitle.py` | `SubtitleMixin`: subtitle ASS/SRT terpisah |
| `renderer/pipeline.py` | `PipelineMixin`: assembly, encode final, mode all, donasi |
| `renderer/cli.py` | Antarmuka command-line (`main`) |
| `renderer/facade.py` | `Renderer` = gabungan semua mixin |
| `scripts/render_v5.py` | Pintu masuk kompatibel: re-export nama lama + CLI |
| `scripts/bgm.py` | Rencana BGM dynamic/flat Rites |
| `scripts/donation.py` | Potongan thanks donasi terpisah |
| `scripts/timeline_schema.py` | Skema + validasi `timeline.json` |
| `scripts/sfx_config.py` | Tingkat suara SFX dari config project |

## Alur baca untuk programmer baru

1. `scripts/render_v5.py` — pintu masuk, lihat nama publiknya.
2. `renderer/cli.py` — argumen dan mode render.
3. `renderer/facade.py` — komposisi Renderer.
4. Turun ke lapisan yang relevan: video/audio/subtitle/pipeline.
5. Helper bersama ada di state/util/config/timeline/layout/process.

## Aturan dependensi

Lapisan bawah (state, util) tidak mengimpor lapisan atas.
Config/timeline/layout/process hanya memakai lapisan bawah.
Mixin Renderer memakai helper lapisan bawah, tidak saling
mengimpor; komunikasi antar-mixin lewat `self`.
CLI adalah satu-satunya yang mengimpor facade `Renderer`.

State mutable (`ROOT`, `PROJECT_ROOT`) hidup di `renderer.state`;
akses lewat `state.ROOT` agar perubahan `set_project_root()`
terlihat semua lapisan. `render_v5.ROOT` diteruskan ke sana
untuk kompatibilitas import lama.
