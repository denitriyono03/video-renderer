# Arsitektur story-video-render v0.10

Struktur folder mirip framework MVC (Arthur, 2027-01-01): code
produksi di package `app/`, unit test terpisah di `tests/`, entry
pemakai tetap `./render.sh`, `./check.sh`, `./test.sh` di root.
Perilaku dan output render persis v0.09 (termasuk perbaikan
decorator `@staticmethod`/`@classmethod` yang hilang di v0.08,
mis. `langit_layers`); yang berubah hanya lokasi modul dan jalur
impor. Folder `scripts/` lama sudah tidak ada.

Riwayat singkat: monolit `render_v5.py` 8.000 baris dipecah
berlapis (v0.07), asset mapping JSON ditambah (v0.08), decorator
mixin diperbaiki + audit signature (v0.09), folder dirapikan
mirip MVC (v0.10).

## Peta folder

```
story-video-render/
  render.sh  check.sh  test.sh     entry pemakai (root)
  config.json  assets.example.json  VERSION  README.md
  app/
    __init__.py        API publik package (re-export nama lama)
    controller/        antarmuka command-line saja
      cli.py             argumen + mode render (main)
      check_project.py   check dinamis satu folder project
      qc.py              QC schema/manifest/lint/contact sheet
      migrate_project_layout.py  migrasi layout bahasa group
      package_release.py         paket zip versi baru
    service/           logika render
      facade.py          Renderer = gabungan semua mixin
      core.py            CoreMixin: inisialisasi, muat scene, validasi
      video.py           VideoMixin: filtergraph, terrain, segmen
      audio.py           AudioMixin: mix narasi + BGM + SFX
      subtitle.py        SubtitleMixin: subtitle ASS/SRT terpisah
      pipeline.py        PipelineMixin: assembly, encode, mode all
      layout.py          layout sprite landscape/portrait, slide
      bgm.py             rencana BGM dynamic/flat Rites, alias mood
      donation.py        potongan thanks donasi terpisah
      validate_assets.py validator standar aset PNG
    repository/        baca/validasi data project
      timeline.py        bahasa dinamis, manifest, konteks, SFX cue
      timeline_schema.py skema + validasi timeline.json, asset_refs
      config.py          baca + validasi config.json, label pembicara
      asset_map.py       mapping kunci pendek -> file lengkap
                         (assets.json/config/inline), ekspansi
      sfx_config.py      tingkat suara SFX dari config project
    model/             data + konstanta bersama
      state.py           root code/project, transisi, animasi sprite
    util/              helper tanpa logika cerita
      util.py            file/gambar atomik, probe opsi ffmpeg
      process.py         probe media, checkpoint, jalankan ffmpeg
  tests/               unit test (terpisah dari code produksi)
    test_*.py            jalankan semua lewat ./test.sh
```

Data cerita sendiri bukan class: `timeline.json` dibaca sebagai
dict, bentuknya dijaga `repository/timeline_schema.py`. Itu sebabnya
`model/` kecil — hanya state dan konstanta yang dipakai bersama.

## Alur baca untuk programmer baru

1. `render.sh` / `check.sh` / `test.sh` — entry pemakai.
2. `app/controller/cli.py` — argumen dan mode render.
3. `app/service/facade.py` — komposisi `Renderer` dari mixin.
4. Turun ke service yang relevan: core/video/audio/subtitle/pipeline.
5. Data masuk lewat repository: timeline/config/asset_map.
6. `app/__init__.py` — nama publik package (`import app as rv`
   setara import `render_v5` lama).

## Aturan dependensi

Arah impor satu arah, lapisan atas boleh memakai lapisan bawah:

```
controller -> service -> repository -> model
                    \-> util -------> model
tests      -> app (semua lapisan)
```

- `model/` tidak mengimpor lapisan lain.
- `repository/` hanya memakai `model/` (dan sesama repository).
- `service/` memakai repository/model/util; mixin Renderer tidak
  saling mengimpor, komunikasi antar-mixin lewat `self`.
- `controller/` satu-satunya yang membaca argumen terminal dan
  yang mengimpor facade `Renderer`.
- `app/__init__.py` me-re-export nama publik; controller diimpor
  lazy di sana agar `python3 -m app.controller.cli` bersih.

State mutable (`ROOT`, `PROJECT_ROOT`) hidup di
`app.model.state`; akses lewat `state.ROOT` agar perubahan
`set_project_root()` terlihat semua lapisan. `app.ROOT`
diteruskan ke sana untuk kompatibilitas.

## Menjalankan tool tanpa shell wrapper

```sh
python3 -m app.controller.cli production part1 --project ../group-02
python3 -m app.controller.check_project --project ../group-02
python3 -m app.controller.qc check --project ../group-02
python3 -m app.controller.migrate_project_layout --project ../group-02
python3 -m app.controller.package_release --bump
python3 -m unittest tests.test_regression -v
```
