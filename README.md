# story-video-render — renderer video cerita dinamis

Code renderer terpisah dari project group (Arthur, 2026-12-31).
Download zip terbaru dari folder distribusi `story-video-render/`
(`story_video_render_v0_01.zip`, update berikutnya v0_02, v0_03,
dst; setiap update code naik minor version 1, zip lama tidak
ditimpa), ekstrak, lalu render folder group mana pun:

```sh
unzip story_video_render_v0_01.zip
cd story-video-render
./check.sh --project ../group-02
./render.sh --project ../group-02 scene part1 1 --language id --render-mode all --width 854 --ss 1.0 --jobs 1
./render.sh --project ../group-02 part1 --language id --render-mode all   # FHD
./render.sh --project ../group-02 part2 --language id --render-mode all   # sesudah part1
```

Folder group hanya berisi asset group itu + `timeline.json`
(+ `config.json` hanya bila mau override rendering khusus group;
tanpa itu config generik folder code yang dipakai). Tidak ada copy
code per group: perubahan code cukup download zip terbaru.

Struktur code di dalam zip:

```
story-video-render/
  render.sh  check.sh  test.sh   entry pemakai
  app/controller/   CLI render/check/QC + tools
  app/service/      logika render video/audio/subtitle/bgm/donation
  app/repository/   baca timeline/config/asset mapping/manifest
  app/model/        state + konstanta bersama
  app/util/         helper file/gambar, ffmpeg, checkpoint
  tests/            unit test, terpisah dari code produksi
```

## Bahasa dinamis

Daftar bahasa datang dari `timeline.json` `audio.languages`:
minimal 1 bahasa, boleh 1 saja, boleh lebih dari 2, kode BCP-47
apa pun (`id`, `en`, `en-gb`, `fr`, `ja`, ...). Semua file bahasa
digroup per folder:

```
assets/languages/id/manifest.json   + audio narator + subtitle sumber
assets/languages/en/manifest.json   + ...
assets/languages/en-gb/manifest.json + ...
```

`narration_manifest` per bahasa boleh dikosongkan, defaultnya
`assets/languages/<kode>/manifest.json`. Layout lama
`assets/narration-id`, `assets/narration`, `assets/narration-<kode>`
tetap dibaca. Migrasi layout lama (dry-run dulu, selalu):

```sh
python3 -m app.controller.migrate_project_layout --project ../group-02
python3 -m app.controller.migrate_project_layout --project ../group-02 --apply --remove-code
```

## Mode render

Mode: narrator | subtitle | video | merge | all | merge-all.
`--language <kode>` memilih bahasa gabungan; bahasa yang tersedia
persis daftar timeline. Mode `all` (YouTube multi-track)
menghasilkan untuk tiap bahasa timeline: satu video tanpa suara
sama sekali, full mix narator+BGM+SFX terpisah per bahasa,
subtitle ASS+SRT terpisah per bahasa, plus satu video gabungan
dengan full mix bahasa terpilih. Semua durasi wajib match;
manifest beda durasi menghentikan render dengan laporan mismatch.

## Sisip donasi Saweria (thanks sesudah closing)

Taruh screenshot donasi di folder project `assets/donation/`
(png/jpg/webp, boleh lebih dari satu, maks 6 tampil grid).
Tanpa gambar di folder itu render berjalan normal apa adanya,
tidak ada potongan thanks dibuat.

Ada gambar: sesudah render part penuh (production) renderer
membuat potongan thanks TERPISAH di `output/thanks-donation-*.mp4`
— kartu "Thanks for supporting us" + screenshot + musik timeline
lanjut (Rites) — dengan parameter encode persis video utama final
(1920x1080, 30fps, H.264 CRF final config, yuv420p, GOP 250,
keyframe frame 0, timescale 30000, AAC bitrate config 48kHz
stereo). Gabung sendiri tanpa render ulang:

```sh
printf "file 'video-utama.mp4'\nfile 'thanks-donation-part1-id-1920x1080.mp4'\n" > gabung.txt
ffmpeg -f concat -safe 0 -i gabung.txt -c copy -movflags +faststart hasil.mp4
```

Render potongan thanks saja (video utama sudah jadi, donasi baru
masuk belakangan):

```sh
./render.sh donation --project ../group-02
./render.sh donation --project ../group-02 --donation-image assets/donation/saweria-1.png
```

Pengaturan di `config.json` section `donation`: `enabled`
(true/false), `append` (true = gabung otomatis stream-copy jadi
file baru `*-with-donation.mp4`, video utama tidak disentuh;
default false), `dir`, `image` (path eksplisit, menang atas
folder), `duration_seconds` (default 8), `title`, `subtitle`,
`music_file`/`music_volume` (default musik+gain timeline),
`fade_seconds`. Mode `all`/`video` hanya membuat potongan
terpisah (durasi track YouTube tidak berubah); gabung manual
dengan perintah di atas. `--no-donation` mematikan walau
screenshot ada; `--donation-append` memaksa append per render.

Narasi terima kasih opsional: isi `donation.narration_file`
(file audio TTS di project) + `donation.narration_text`;
durasi potongan memanjang mengikuti narasi dan subtitle
SRT+ASS terpisah potongan thanks ditulis sejajar file mp4-nya.
Tanpa narasi: kartu + musik saja.

## Asset mapping `assets.json` (v0.08)

Timeline cukup menyebut kunci pendek/umum; nama file lengkapnya
hidup di satu file `assets.json` di root folder project group
(sejajar `timeline.json`). Ganti file cukup ubah mapping, timeline
tidak disentuh banyak. Contoh lengkap siap salin:
`assets.example.json` -> salin jadi `assets.json` di project.

```json
{
  "bgm": {
    "horror": {"file": "assets/bgm/unseen-horrors_kevin-macleod.mp3",
               "volume": 0.4, "credit": "Kevin MacLeod CC BY 4.0"},
    "funny": "assets/bgm/sneaky-snitch_kevin-macleod.mp3",
    "war": "assets/bgm/five-armies_kevin-macleod.mp3",
    "sad": "assets/bgm/anguish_kevin-macleod.mp3",
    "tense": "assets/bgm/volatile-reaction_kevin-macleod.mp3",
    "calm": "assets/bgm/echoes-of-time_kevin-macleod.mp3",
    "mystery": "assets/bgm/investigations_kevin-macleod.mp3",
    "epic": "assets/bgm/heroic-age_kevin-macleod.mp3"
  },
  "background": {"hotel": "assets/backgrounds/hotel_malam_hujan.png"},
  "terrain": {"hotel": "assets/terrain/hotel_depan_malam.png"},
  "sprite": {"klein": "assets/characters/klein/klein_biasa.png"},
  "overlay": {"hujan": "assets/overlays/rain_window.webm"},
  "sky": {"malam": "assets/sky/langit_malam_biru.png"},
  "celestial": {"bulan": "assets/sky/bulan_crimson.png"},
  "sfx": {"pintu": "assets/sfx/oneshot/door_wood_creak.wav"},
  "music": {"rites": "assets/music/rites_kevin-macleod.mp3"},
  "donation": {"saweria": "assets/donation/saweria.png"}
}
```

Timeline lalu cukup `"mood": "horror"`, `"background": "hotel"`,
`"terrain": "hotel"`, `"sprites": [{"file": "klein"}]`,
`"overlays": [{"file": "hujan"}]`, `"sfx": [{"file": "pintu"}]`,
`audio.music_file: "rites"`, config `donation.image: "saweria"`.

- Kategori sah: `bgm`, `background`, `illustration`, `terrain`,
  `sprite`, `overlay`, `sky`, `celestial`, `sfx`, `music`,
  `donation` (alias `mood`/`latar`/`karakter`/`musik`/`donasi`
  diterima). Entry teks path, atau object `{file, volume, credit}`.
- Mood Inggris umum alias ke mood lama bila kunci Inggrisnya
  tidak didefinisikan (`horror`->`horor`, `funny`->`lucu`,
  `war`->`perang`, `sad`->`sedih`, `tense`->`tegang`,
  `calm`->`tenang`, `mystery`->`misteri`, `epic`->`epik`), dan
  sebaliknya; config `bgm.tracks` lama tetap jalan.
- Sumber mapping urutan menang: `asset_map` inline timeline <
  `asset_map`/`assets` di `config.json` < file `assets.json`
  project (atau file ditunjuk `timeline.assets.mapping_file` /
  `config.asset_map_file`).
- Backward compatible: nama file lengkap lama di timeline tetap
  jalan apa adanya; tanpa `assets.json` perilaku persis v0.07.
  Mapping SFX hanya mengganti nama file cue, timing/volume/pan/
  pause SFX tidak diubah.
- `./check.sh --project <folder>` melaporkan kunci pendek yang
  tidak ada di mapping, file hasil mapping yang hilang, dan mood
  tanpa track (bila BGM dinamis enabled), sebelum render panjang.

## BGM dinamis per mood scene

Musik mengikuti mood adegan (horror/funny/war/sad/tense/calm/
mystery/epic, alias lama perang/horor/lucu/sedih/tegang/tenang/
misteri/epik), tidak satu track sepanjang video.
Mood ditulis di timeline per Scene, atau Context/Part sebagai
warisan (Scene menang):

```json
{"label": "Perang di pelabuhan", "mood": "perang"}
{"label": "Kamar gelap", "bgm": {"mood": "horor", "volume": 0.3}}
{"label": "Hening", "bgm": "off"}
{"label": "Khusus", "bgm": {"file": "assets/bgm/khusus.flac"}}
```

Mapping mood -> track utama di `assets.json` section `bgm`
(lihat Asset mapping di atas); volume/crossfade/on/off dan
fallback track lama di `config.json` section `bgm`:

```json
"bgm": {
  "enabled": false,
  "crossfade_seconds": 2.5,
  "volume": null,
  "default_mood": null,
  "default_track": null,
  "tracks": {
    "perang": {"file": "assets/bgm/perang.flac", "volume": 0.4,
               "credit": "komposisi orisinal, bebas komersial"},
    "horor": "assets/bgm/horor.flac"
  }
}
```

- `enabled=false` (default) = musik tunggal timeline (Rites)
  persis seperti lama. Nyalakan (`true` atau `--bgm-dynamic`)
  hanya sesudah asset BGM direview dan disalin ke
  `assets/bgm/` project; `--no-bgm-dynamic` memaksa mati.
- Scene tanpa mood: `default_mood` bila diisi, selain itu
  `default_track`, selain itu musik timeline (Rites).
- Volume menang berurutan: scene `bgm.volume` > track `volume`
  > `bgm.volume` config > gain musik timeline/config SFX.
- Pergantian mood crossfade terpusat di batas scene
  (`crossfade_seconds`); scene berurutan mood sama digabung
  kontinu tanpa restart; track di-loop seamless bila scene
  lebih panjang. `bgm: "off"` = celah tanpa musik.
- Mood yang tidak ada di `assets.json` bgm / `bgm.tracks` menghentikan render
  dengan laporan (salah ketik ketahuan sebelum render panjang).
  `check.sh` memeriksa file track ada bila BGM dinyalakan.
- `music_cues` timeline tetap berbunyi di atas BGM dinamis.

## Paket versi baru

```sh
python3 -m app.controller.package_release          # paket versi VERSION
python3 -m app.controller.package_release --bump   # minor +1, paket baru
```

Zip berisi code saja, tanpa asset/timeline group.

---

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
Bahasa: `--language id|en|en-gb` (EN Amerika `en` tetap, British
`en-gb` bahasa ketiga terpisah dengan manifest sendiri di
`timeline.json` `audio.languages.en-gb.narration_manifest`, mis.
`assets/narration-en-gb/manifest.json`; project lama id+en tetap
jalan tanpa perubahan timeline).

### Mode `all` (YouTube multi-track, Arthur 2026-12-31)

`--render-mode all` menghasilkan, untuk tiap bahasa yang
dideklarasikan timeline (lama: id+en; baru: id+en+en-gb):

- satu video **tanpa suara sama sekali** (`*-video-silent-*.mp4`)
- full mix **narator+BGM+SFX terpisah per bahasa**
  (`*-audio-full-id.m4a`, `*-audio-full-en.m4a`,
  `*-audio-full-en-gb.m4a`) AAC 192 kbps stereo
- subtitle ASS+SRT terpisah per bahasa (`*-subtitle-<bahasa>.*`)
- satu video gabungan dengan full mix bahasa terpilih
  (`--language id|en|en-gb` -> `*-merged-<bahasa>-*.mp4`)

Semua durasi wajib match timeline/video: slot turn
(`duration+pause_after`) tiap manifest dicek terhadap bahasa
terpilih sebelum render segmen (per turn toleransi 0,20 dtk, drift
kumulatif 0,35 dtk) dan durasi output diverifikasi sesudah render.
Manifest yang beda durasi menghentikan render dengan laporan
mismatch, bukan drift diam-diam. Mode `merge` lama tidak berubah:
satu bahasa terpilih, video+audio full mix bahasa itu.

Audio saja (video sudah ada, tanpa render segment video sama sekali):

```sh
./render.sh --project ../group-02 part1 --language en-gb --render-mode audio --jobs 1
```

Menghasilkan full mix `*-audio-full-en-gb.<format>`, stem narator
`*-narrator-en-gb.<format>`, dan subtitle ASS/SRT bahasa terpilih.
Mode `narrator` dan full mix mode `all` memakai format yang sama.

Format output audio final diatur di `config.json` folder code:

```json
"audio": { "output_format": "m4a" }
```

Pilihan `m4a` (AAC 192 kbps stereo, default, untuk YouTube) atau
`wav` (PCM 16-bit stereo). Override per render dengan
`--audio-format wav` / `--audio-format m4a`; CLI menang atas config.
WAV intermediate internal tetap dipakai selama mixing.
Default config: bahasa `id`, mode `merge`, 1920x1080. Resolusi rendah
dulu: tambah `--width 854 --ss 1.0 --jobs 1`. Subtitle ASS/SRT file
terpisah, tidak dibakar (merge-all memux track pilihan + file terpisah).
Label pembicara hanya di subtitle, berwarna konsisten per tokoh,
batin miring + `(batin)` / `(inner thought)`, `(gumam)` tidak miring;
label tidak dibacakan TTS (teks TTS tanpa label).

## Narasi bilingual

- ID: `assets/narration-id/manifest.json` (1283 turn, voice avocado_v2:vg_id_m31, speed 90, audio 6563.3 dtk) dari `narration/group14`
- EN: `assets/narration/manifest.json` (1283 turn, voice avocado_v2:crypt_keeper, speed 95, audio 6619.9 dtk) dari `narration/group14` (status provided)
- `timeline.json` audio.languages id/en (+ en-gb bila manifest British sudah ada), default id.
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
(`tests/test_enhance.py`, sekarang ikut `./test.sh`) + test story2 /
context / speaker subtitle. Semua harus lolos sebelum render.

## Blocker exact

- (tidak ada)

## Warning

- **EN_ID_TIMING_CLAMPED**: durasi turn EN vs ID beda >0,03 dtk di 249/1283 turn (median 0.014 dtk, maks 0.903 dtk) karena atempo EN di-clamp 0,80-1,25; render merge --language id/en sinkron per bahasa, mode all (satu timing video untuk dua stem) tidak dijamin sinkron
## Arsitektur code (v0.10)

Struktur folder mirip framework MVC: code produksi di package
`app/` (`controller/` CLI, `service/` logika render,
`repository/` baca timeline/config/asset mapping, `model/` state,
`util/` helper ffmpeg/file), unit test terpisah di `tests/`.
Entry pemakai tetap `./render.sh`, `./check.sh`, `./test.sh`.
Peta lengkap: [ARCHITECTURE.md](ARCHITECTURE.md).
