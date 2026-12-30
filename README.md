# LOTM Volume 5 Group 14 — Jawaban Groselle & Serangan Feysac

Chapter 1074-1082. Project hasil pipeline migrasi
rebuild-final 2026-12-27 (`tools/migrate_group.py 14`),
renderer 28.5.0-story2 basis asset-preview
project-asset-test-19 + speaker subtitle berwarna. Sumber lama tidak
diubah; folder work/output/cache sumber tidak disalin.

## Cara render (Mac)

```sh
cd project-v5g14
./check.sh
./test.sh
./render.sh scene part1 1 --language id --render-mode merge --width 854 --ss 1.0 --jobs 1
./render.sh part1 --language id --render-mode merge   # FHD, part terpisah
./render.sh part2 --language id --render-mode merge   # sesudah part1 selesai
./render.sh part1 --language en --render-mode merge   # hanya bila narasi EN sudah ada
```

Mode: narrator | subtitle | video | merge | all | merge-all.
Default config: bahasa `id`, mode `merge`, 1920x1080. Resolusi rendah
dulu: tambah `--width 854 --ss 1.0 --jobs 1`. Subtitle ASS/SRT file
terpisah, tidak dibakar (merge-all memux track pilihan + file terpisah).
Label pembicara hanya di subtitle, berwarna konsisten per tokoh,
batin miring + `(batin)` / `(inner thought)`, `(gumam)` tidak miring;
label tidak dibacakan TTS (teks TTS tanpa label).

## Narasi bilingual

- ID: `assets/narration-id/manifest.json` (1283 turn, voice avocado_v2:vg_id_m31, speed 90, audio 6563.3 dtk) dari `narration/group14`
- EN: `assets/narration/manifest.json` (1283 turn, voice avocado_v2:crypt_keeper, speed 95, audio 6619.9 dtk) dari `narration/group14` (status provided)
- `timeline.json` audio.languages id/en, default id.
- Timing EN vs ID: median beda 0.014 dtk/turn, maks 0.903 dtk, 249 turn beda >0,03 dtk (atempo EN di-clamp 0,80-1,25 demi prosody). Render `merge` per bahasa sinkron karena timing diambil dari manifest bahasa itu; durasi part ID/EN beda tipis. Mode `all` (satu timing video untuk dua stem) tidak dijamin sinkron — pakai merge ID dan merge EN terpisah.

## Asset baru / berubah

- Keputusan final `reports/asset-decisions.json` diterapkan di group
  ini; aset baru wajib: tidak ada
  (Semua blocker group ini tertutup remap/hapus/keep existing di dokumen ini.)
- Latar direname `code_room_seq` (interior/exterior) mengikuti
  keputusan final latar mixed-use/ambigu/tabrak: fixed = satu room
  semua scene, split = copy file existing jadi varian
  interior+exterior per environment.indoor, tabrakan
  condition/orientation dibedakan seq (default 01, varian 02) dan
  condition/orientation disimpan di note/time_of_day scene. Latar
  ambigu lain di luar keputusan dipilih per environment.indoor.
  Detail per file di report migrasi
  `reports/group14.json` (latar_rename/latar_variants).
- Terrain nama lama `code_horizontal|vertical_seq`, code sama dengan
  latarnya, selalu lapis belakang: latar -> terrain -> sprite -> overlay.
- Overlay general `name_room_seq` (interior/exterior/mix) dari
  overlay-general-20261227, hanya yang dirujuk timeline disalin
  (alternatif pipeline `--overlay-full-set` menyalin 15 file, ±158MB).
  22 ref mismatch group
  ini diterapkan per keputusan final (swap overlay mirip / koreksi
  room latar / split latar mixed-use); mismatch sisa di luar 145 ref
  keputusan dicatat sebagai alternatif, tidak di-swap diam-diam.
  Catatan: asap dinamai `smoke_mix_01` mengikuti mapping room audit;
  preview 28.5 menamai file yang sama `smoke_exterior_01`.
- SFX general: 38 oneshot (35 remake + keep door/thunder/scream) +
  13 loop normalized -20 LUFS disalin penuh, loop_volume 0.10,
  singleshot 1.0, musik Rites 0.4; 6 SFX
  unmapped mengikuti remap final keputusan. Alternatif
  `--sfx-referenced-only` hanya menyalin yang dirujuk.
- Sprite effect confirmed/family/clear dihapus
  (25 ref group ini termasuk
  ambiguous delete 0
  ref); effect ambiguous keep per identitas dipertahankan sebagai
  monster/character form (0
  ref), bukan effect. Scene kosong sesudah hapus diisi sprite
  existing per keputusan (1 scene
  group ini), tidak digabung. Derrick _02 diremap ke _01 dengan
  fallback default existing, tanpa restore.
- scripts/config/check/render/test diganti basis 28.5; test preview
  19-scene diadaptasi generik, ditambah test_speaker_subtitle.
- asset-manifest.json diregenerasi dari timeline hasil migrasi.

## Catatan alternatif (keputusan yang bisa diganti)

- [sfx-final-decision] oneshot/airship-hum.wav -> oneshot/carriage-pass.wav. Alternatif: pertahankan SFX unik lama sebagai keep khusus (ditolak keputusan final: general existing cukup, 0 aset baru). Alasan: Kendaraan lewat satu kali; preseden ship-horn/underground-train/bicycle-ride/public-carriage→carriage-pass. spirit-hum adalah looping (kind beda) dan bernuansa mistis, jadi tidak dipakai. (confidence sedang-tinggi)
- [overlay-mismatch-final] cityofsilverritual140_default_horizontal.png -> swap_overlay_similar: latar cityofsilverritual140_interior_01.png, overlay flicker_interior_01.webm (22 ref). Alternatif: koreksi/split room latar dan pertahankan overlay lama. Alasan: Env indoor 22/22 di ruang ritual/jalan rahasia; kilat lightning diganti flicker interior = cahaya berkelip mirip kilatan, sesuai room. Nuansa petir City of Silver tetap dari SFX/narasi.
- [latar-final] boklundgarden141_default_horizontal.png -> fixed: boklundgarden141_exterior_01.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: Default seq01, varian condition seq02; condition hilang dari nama file disimpan di metadata timeline (time_of_day), bukan aset baru.
- [latar-final] boklundgarden141_morning_horizontal.png -> fixed: boklundgarden141_exterior_02.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: Default seq01, varian condition seq02; condition hilang dari nama file disimpan di metadata timeline (time_of_day), bukan aset baru.
- [latar-final] cityofsilverritual140_default_horizontal.png -> fixed: cityofsilverritual140_interior_01.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: Env indoor 22/22 di ruang ritual/jalan rahasia; kilat lightning diganti flicker interior = cahaya berkelip mirip kilatan, sesuai room. Nuansa petir City of Silver tetap dari SFX/narasi.
- [latar-final] clothingfactory142_default_horizontal.png -> fixed: clothingfactory142_interior_01.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: Upper = lantai atas pabrik yang sama, seq02 interior.
- [latar-final] clothingfactory142_upper_horizontal.png -> fixed: clothingfactory142_interior_02.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: Upper = lantai atas pabrik yang sama, seq02 interior.
- [latar-final] earlhall11_default_horizontal.png -> fixed: earlhall11_interior_01.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: kediaman Hall; env indoor 20/20 terisi
- [latar-final] forsxioroom13_default_horizontal.png -> fixed: forsxioroom13_interior_01.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: Tabrakan laten default vs afternoon di mapping; afternoon seq02 walau 0 ref timeline saat ini.
- [latar-final] leonardroom27_default_horizontal.png -> fixed: leonardroom27_interior_01.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: Sama seperti forsxioroom13.
- [latar-final] saintsamuel15_default_horizontal.png -> fixed: saintsamuel15_interior_01.png. Alternatif: split mixed-use interior/exterior per environment.indoor (copy file existing). Alasan: katedral; env indoor 31 vs outdoor 3
- [empty-scene-fill] part2 scene 71 (Closing Part 2 (1/1)) -> isi sprite existing dwayne-dantes_backlund_medium_02.png; scene dipertahankan, tidak digabung. Alternatif: gabung scene ke scene sebelumnya (ditolak keputusan final) atau pertahankan effect airship/flag. Alasan: Dwayne adalah saksi airship Feysac di scene 68-70 latar sama backlundsky144; alter _02 existing (scene70 pakai _01, scene69 _05) menjaga beat closing tanpa menggabung/menghapus scene dan tanpa aset baru. Alternatif gabung ke scene70 tidak dipakai agar closing tetap scene tersendiri.
- [narration-timing] timing EN vs ID per turn -> atempo clamp 0,80-1,25 + render merge per bahasa (durasi part ID/EN beda tipis). Alternatif: atempo tanpa clamp sampai durasi identik per turn (prosody rusak di turn ekstrem) atau re-TTS EN; baru mode all sinkron persis. Alasan: keputusan produksi narasi bilingual: prosody dijaga, bukan atempo ekstrem
- [overlay-set] set overlay general -> referenced-only. Alternatif: --overlay-full-set (15 file, ±158MB/group). Alasan: hanya overlay yang dirujuk timeline disalin
- [sfx-set] set SFX general -> full-38-oneshot+13-loop. Alternatif: --sfx-referenced-only. Alasan: set general penuh siap pakai ulang antar-part
- [smoke-overlay-name] smoke_01.webm -> smoke_mix_01. Alternatif: smoke_exterior_01 (nama preview 28.5, file identik). Alasan: mapping room audit: asap mix interior/exterior
- [music-volume] Rites music_volume -> 0.4. Alternatif: 0.85 (preview asset-test) / 0.4 (standar lama). Alasan: standar lama 40%; 0.85 khusus test preview
- [effect-ambiguous] effect ambiguous -> keputusan final per identitas: keep 21 ref sebagai monster/character, hapus 27 ref. Alternatif: balik ke keputusan final per identitas (default pipeline). Alasan: asset-decisions.json effect_ambiguous_decisions
- [latar-ambigu-non-keputusan] latar ambigu di luar keputusan final -> varian interior/exterior per environment.indoor. Alternatif: satu nama ikut mapping room untuk semua scene. Alasan: belum ada keputusan final untuk latar ini; per-env menjaga overlay room sah per scene
- [sprite-identity-validation] validasi duplikasi sprite dari nama file saja -> sprite_identity(entry): field identity timeline menang atas token nama file. Alternatif: allow_duplicate_sprites per scene (mis. G3 part1 scene20 captain+reader) tanpa memperbaiki renderer. Alasan: captain/reader dua orang beda dengan identity eksplisit; staging sudah memakai entry, validasi/_sprite_close disamakan (fix QC G3 2026-12-28)

## Enhance renderer (Group 14, 2026-12-28)

Peningkatan non-visual: kecepatan, stabilitas audio, checkpoint/resume,
validasi cepat. Hasil visual/audio tidak berubah (test byte-identik
membuktikan jalur staging narasi inline == jalur WAV lama).

### Validasi & pre-flight (gagal cepat, sebelum render panjang)

- `validate_render_config` + `validate_render_values`: nilai config di
  luar rentang ditolak SEBELUM render, pesan menyebut `config.json` +
  jalur key + nilai yang salah (mis. `config.json (config.json):
  encode.segment_crf harus 0..51, dapat 99`).
- Pre-flight tool: `ffmpeg`/`ffprobe`/`libvpx-vp9` harus ada; pre-flight
  manifest narasi per bahasa dicek (file hilang / rusak / kosong ->
  gagal di awal, bukan setelah 2 jam).
- Timeline/aset: semua masalah dikumpulkan lalu DITOLAK satu kali.

Rentang longgar (config lama Group 1-21 tetap jalan): supersample
0,5-4,0, jobs 0-64 (0 = 1 worker), reuse_speed_factor 0,01-4,0.

### Checkpoint & resume (invalidasi tepat)

- Sidik jari aset = size + mtime (detik) + **isi 8KB awal/akhir**.
  Aset yang diekspor ulang dengan ukuran sama dalam detik yang sama
  sekarang membatalkan checkpoint (dulu dianggap masih valid).
- Berlaku untuk: aset video (segmen), aset turunan (sprite/terrain/
  cache), narasi/SFX/musik (checkpoint audio + cache FLAC uniform),
  dan output final (`.final.json` — encode final CRF33 tidak diulang
  kalau segmen+audio+subtitle+parameter encode sama).
- Checkpoint lama (tanpa sidik jari isi) tetap dipakai -> resume tidak
  render ulang yang valid.

### Kecepatan

- Normalisasi FLAC narasi batch: satu proses ffmpeg untuk banyak turn
  (opsi encoder ditulis PER-OUTPUT, wajib: opsi global hanya berlaku
  ke output pertama -> blocksize bocor -> concat demuxer buang frame).
- Staging narasi inline (trim/pad di graph mix) — hemat satu pass WAV
  penuh; dibuktikan byte-identik dengan jalur WAV lama.
- Cache `probe_dur` per (path, size, mtime) — aset statis tidak di-probe
  ulang; cache validasi aset per (path, size, mtime).
- Jumlah thread filter graph tidak lagi di-hardcode 4 (default: pilihan
  ffmpeg = jumlah core). Override: `LOTM_FILTER_THREADS=N`. Jumlah thread
  tidak mengubah hasil render (pembagian kerja per frame, bukan per
  filter).

### Env (opsional, semua default mempertahankan hasil)

| Env | Arti |
| --- | --- |
| `LOTM_PROFILE=1` | cetak ringkasan durasi per fase di akhir render |
| `LOTM_FILTER_THREADS=N` | jumlah thread filter graph (default: ffmpeg) |
| `LOTM_NARR_STAGING=inline\|wav` | jalur staging narasi (`wav` = referensi lama) |
| `LOTM_FC_OPT=...` | override `-filter_complex` vs `-filter_complex_script` |

### Test

`./test.sh` = 38 test regresi existing + 43 test enhance
(`scripts/test_enhance.py`, sekarang ikut `./test.sh`) + test story2 /
context / speaker subtitle. Semua harus lolos sebelum render.

## Blocker exact

- (tidak ada)

## Warning

- **EN_ID_TIMING_CLAMPED**: durasi turn EN vs ID beda >0,03 dtk di 249/1283 turn (median 0.014 dtk, maks 0.903 dtk) karena atempo EN di-clamp 0,80-1,25; render merge --language id/en sinkron per bahasa, mode all (satu timing video untuk dua stem) tidak dijamin sinkron
