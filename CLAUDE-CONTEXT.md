# LOTM renderer — konteks enhance (2026-12-28, code terbaru Group 14)

Code-only package: scripts/ + config.json + timeline.json contoh nyata (Group 14) + README + shell wrappers. Aset/narasi tidak disertakan.

## Aturan yang tidak boleh berubah hasil visual/audio-nya
- timeline.json sumber kebenaran cerita; config.json hanya variabel generik rendering. Code harus tetap dinamis dari timeline/config, tidak hardcode scene/aset.
- Bahasa --language id|en; mode --render-mode narrator|subtitle|video|merge|all|merge-all. Subtitle file terpisah, tidak dibakar; merge-all subtitle mov_text selectable.
- Terrain: terrain_animation reference anti-mirror. Cluster terrain hanya di tepi frame, tengah bersih; mode lama follow-background wajib dinormalisasi ke reference, jangan pernah mirror terrain melintasi tengah.
- Z-order latar -> terrain -> sprite -> overlay. Slide latar 64px/dtk, terrain 32px/dtk @1080p, fase diteruskan antar-scene, gerak smooth supersample 2x langkah 1px.
- Narasi dominan; musik Rites loop seamless sepanjang video (crossfade copy, fade-in hanya copy pertama — bug lama fade sesudah amix membunuh loop). Loop SFX tidak pause; hanya narasi pause sesudah cue oneshot selama durasi SFX + ekor 0,35 dtk. Tanpa sidechain ducking.
- Speaker label hanya di subtitle berwarna per tokoh, tidak dibacakan TTS. Batin italic + (batin).
- Grade time_of_day eksplisit dengan ceiling brightness 0,08/gamma 1,10 (siang tidak silau).
- Overlay WebM alpha dibaca libvpx-vp9 resolusi penuh (cache setengah resolusi CRF30 pernah menghilangkan hujan).
- Encode segmen CRF18, final satu encode CRF33, tanpa master intermediate/re-encode, split stream-copy.
- fc_opt() capability probe: ffmpeg baru pakai -/filter_complex, ffmpeg lama -filter_complex_script. Jangan regresi ke parse versi saja. Override LOTM_FC_OPT.
- Narasi FLAC uniform mono 48kHz frame_size 4096 sebelum concat (bug max_blocksize membuang frame -> narator hilang scene akhir). Guard durasi raw concat sebelum atrim/apad; stderr decode_frame/blocksize = hard fail.
- run() drain stderr thread terpisah errors=replace (bug deadlock pipe 81%).
- Checkpoint/resume aman; cache aset atomic rename + lock (worker paralel --jobs).
- Dependensi Python minimal: Pillow, NumPy, SciPy + ffmpeg/ffprobe eksternal. Render di Mac dan device lain, ffmpeg lama dan 9.1.
- Progress granular satu desimal + ETA.

## Yang diminta di-enhance
1. Kecepatan render (profiling dulu, cache, paralel aman).
2. Stabilitas audio full render + scene-jump (subtitle sinkron di scene mana pun).
3. Checkpoint/resume: invalidasi tepat, tidak pakai checkpoint basi, tidak render ulang yang valid.
4. Validasi aset/config/timeline sebelum render: error cepat, jelas, menyebut file/scene.
5. Test: pertahankan 38 test existing, tambah regresi untuk bug di atas. ./test.sh harus lolos.
6. Backward compatible timeline.json/config.json existing Group 1-21.

Jangan ubah hasil visual/audio yang sudah disetujui. Setiap perubahan perilaku harus disertai test dan penjelasan trade-off.
