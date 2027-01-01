"""Inisialisasi Renderer dan pemuatan scene.

Bagian restruktur v0.07: kode dipindah apa adanya dari render_v5.py
agar tiap lapisan mudah dibaca; perilaku dan output tidak diubah.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .state import CODE_ROOT, SPRITE_ANIM_DUR, TRANSITION_DURATION, TRANSITION_TYPE, _resolve_ref, load_sfx_config, set_project_root, validate_timeline
from .util import FPS
from .config import RENDER_MODES, _cfg_get, load_render_config
from .timeline import SLIDE_MODES, SPRITE_MAX_H, TERRAIN_ANIMATIONS, TERRAIN_H_PARALLAX, _sprite_file_key, _sync_sprite_entry, is_valid_language, manifest_duration_mismatches, manifest_rel_for, normalize_contexts, normalize_language, parse_scene_selection, resolve_sfx_cues, sprite_entry, sprite_exit_vfx, sprite_identity, sprite_vfx_default, terrain_name_parts, timeline_languages, validate_sfx_cues
from .layout import PORTRAIT_FMT_H, PORTRAIT_FMT_W, PORTRAIT_MARGIN, SPRITE_LAYOUT_MARGIN, clamp_sprite_cx, even, layout_sprites, layout_sprites_portrait, sprite_capacity_error
from .process import lotm_env, probe_dur


class CoreMixin:
    """Lapisan core Renderer (method dipindah apa adanya dari render_v5)."""

    def __init__(self, mode, part="part1", timeline="timeline.json", seconds=0.0,
                 start=0.0, width=0, ss=0.0, jobs=None, out="",
                 dummy_manifest=False, dummy_turn_seconds=1.2,
                 seg_preset="", final_preset="", height=0,
                 seg_crf="", final_crf="", config=None,
                 scene_sel=None, context_name="", exact_slice=False,
                 language=None, render_mode=None, project=None,
                 audio_format=None, aspect=None, donation=None,
                 donation_image=None, donation_narration=None,
                 donation_append=None, bgm_opt=None):
        self.mode = mode          # production | draft | preview | proof
        self.part = part
        # Code terpisah dari project group (Arthur 2026-12-31):
        # --project menunjuk folder asset+timeline; tanpa itu root
        # project = folder code (project lama menyatu tetap jalan).
        self.project_root = set_project_root(project)
        self.code_root = CODE_ROOT
        # Portrait Shorts 9:16 (Arthur, 2026-12-31): --aspect
        # portrait memakai timeline-portrait.json bila ada (timeline
        # landscape existing tidak diganggu), sprite diagonal,
        # latar utuh crop portrait slide kanan-kiri, terrain satu lapis.
        self.aspect = str(aspect or "landscape").strip().lower()
        if self.aspect not in ("landscape", "portrait"):
            raise SystemExit(
                f"aspect harus landscape/portrait, dapat {aspect!r}")
        self.portrait = self.aspect == "portrait"
        # config.json (Arthur 2026-12-24); argumen eksplisit menang.
        self.cfg = config if isinstance(config, dict) else load_render_config(
            config, self.project_root)
        cfg = self.cfg
        self.render_mode = str(
            render_mode or cfg.get("render_mode") or "merge").lower()
        if self.render_mode not in RENDER_MODES:
            raise SystemExit(
                "render_mode harus narrator/subtitle/audio/video/merge/all/"
                f"merge-all, dapat {self.render_mode!r}")
        self.language = normalize_language(
            language or cfg.get("language") or "") or None
        if self.language is not None and not is_valid_language(self.language):
            raise SystemExit(
                "language harus kode bahasa valid (mis. id, en, "
                f"en-gb, fr), dapat {self.language!r}")
        global FPS
        FPS = int(_cfg_get(cfg, "fps", default=FPS))
        if not 1 <= FPS <= 60:
            raise SystemExit(f"config fps tidak masuk akal: {FPS}")
        self.fps = FPS
        self.jobs = max(1, int(jobs if jobs is not None
                               else _cfg_get(cfg, "jobs", default=2)))
        self.audio_bitrate = str(_cfg_get(cfg, "audio", "bitrate", default="192k"))
        # Format output audio final (Arthur 2026-12-31): config
        # audio.output_format wav|m4a, default m4a, CLI menang.
        self.audio_format = str(
            audio_format or _cfg_get(cfg, "audio", "output_format",
                                     default="m4a")).lower()
        if self.audio_format not in ("wav", "m4a"):
            raise SystemExit(
                "audio output_format harus wav atau m4a, dapat "
                f"{self.audio_format!r}")
        self.sample_rate = int(_cfg_get(cfg, "audio", "sample_rate", default=48000))
        self.loudness_lufs = float(_cfg_get(cfg, "audio", "loudness_lufs", default=-16))
        self.true_peak_db = float(_cfg_get(cfg, "audio", "true_peak_db", default=-1))
        self.oneshot_pause_mode = str(_cfg_get(
            cfg, "audio", "oneshot_pause_mode",
            default="pause-narration")).lower()
        self.oneshot_pause_tail = float(_cfg_get(
            cfg, "audio", "oneshot_pause_tail_seconds", default=0.35))
        self.subtitle_pt = int(_cfg_get(cfg, "subtitle", "font_size_pt", default=46))
        self.transition_type = str(_cfg_get(
            cfg, "transition", "type", default=TRANSITION_TYPE)).lower()
        if self.transition_type != "crossfade":
            raise SystemExit(
                "config transition.type harus 'crossfade' "
                "(efek asap/fog-wipe transisi scene dihapus Arthur "
                "2026-12-25)")
        self.transition_duration = float(_cfg_get(
            cfg, "transition", "duration_seconds",
            default=TRANSITION_DURATION))
        if not 0.1 <= self.transition_duration <= 4.0:
            raise SystemExit(
                "config transition.duration_seconds harus 0,1-4,0 detik: "
                f"{self.transition_duration}")
        # Kecepatan slide STABIL (Arthur, 2026-12-25): konstan
        # config slide.speed_px_s px/dtk @1080p latar (terrain
        # setengahnya lewat parallax 0,5), terlepas durasi scene.
        # Nama lama slide.max_speed_px_s tetap dibaca sebagai alias.
        # Slide habis sebelum narasi selesai -> mode kelanjutan
        # config slide.continuation (pingpong/reuse/alter/
        # illustration/legacy), override per scene "slide_mode".
        self.slide_speed = float(
            _cfg_get(cfg, "slide", "speed_px_s", default=None)
            or _cfg_get(cfg, "slide", "max_speed_px_s", default=64))
        self.slide_max_speed = self.slide_speed   # alias lama
        self.slide_continuation = str(_cfg_get(
            cfg, "slide", "continuation", default="pingpong")).lower()
        if self.slide_continuation not in SLIDE_MODES:
            raise SystemExit(
                f"config slide.continuation tidak dikenal: "
                f"{self.slide_continuation} (pilih {SLIDE_MODES})")
        self.terrain_animation = str(_cfg_get(
            cfg, "slide", "terrain_animation",
            default="reference")).strip().lower()
        if self.terrain_animation not in TERRAIN_ANIMATIONS:
            raise SystemExit(
                f"config slide.terrain_animation tidak dikenal: "
                f"{self.terrain_animation} (pilih {TERRAIN_ANIMATIONS})")
        self._terrain_follow_cache = {}
        self.slide_ease = float(_cfg_get(
            cfg, "slide", "ease_seconds", default=1.2))
        self.slide_reuse_factor = float(_cfg_get(
            cfg, "slide", "reuse_speed_factor", default=0.75))
        # Sprite muncul bertahap: jeda antar sprite baru berurutan
        # (urutan array / field "order"), jadwal eksplisit per entri
        # enter_turn/enter_at menang atas stagger ini.
        self.sprite_stagger = float(
            _cfg_get(cfg, "sprite_stagger_seconds", default=None)
            or _cfg_get(cfg, "sprite_animation_seconds",
                        "stagger_seconds", default=1.6))
        # Lighting floor (Arthur, 2026-12-25: tidak terlalu gelap):
        # grade weather di-clamp — brightness latar/terrain tidak
        # boleh di bawah min_brightness, sprite tidak di bawah
        # sprite_min_brightness, gamma scene gelap minimal
        # gamma_floor, saturasi minimal saturation_floor.
        _light = _cfg_get(cfg, "lighting", default={}) or {}
        self.lighting = {
            "min_brightness": float(_light.get("min_brightness", -0.06)),
            "sprite_min_brightness": float(
                _light.get("sprite_min_brightness", -0.03)),
            "gamma_floor": float(_light.get("gamma_floor", 1.08)),
            "saturation_floor": float(_light.get("saturation_floor", 0.72)),
            "vignette": str(_light.get("vignette", "PI/5.5")),
            "indoor_brightness": float(_light.get("indoor_brightness", 0.03)),
            "indoor_gamma": float(_light.get("indoor_gamma", 1.06)),
        }
        # Hierarki Part > Context > Scene: grouping Context data
        # cerita di timeline.json parts.<part>.contexts.
        self.scene_sel = parse_scene_selection(scene_sel)
        self.context_name = context_name or ""
        self.exact_slice = bool(exact_slice)
        self.sprite_anim_dur = dict(SPRITE_ANIM_DUR)
        for _k, _v in (_cfg_get(cfg, "sprite_animation_seconds", default={}) or {}).items():
            if _k in self.sprite_anim_dur and _v is not None:
                self.sprite_anim_dur[_k] = float(_v)
        self.output_dir = self._project_path(
            _cfg_get(cfg, "output_dir", default="output"))
        self.work_root = self._project_path(
            _cfg_get(cfg, "work_dir", default="work"))
        # Uji scene pendek tanpa manifest narasi (child narasi belum
        # selesai): timing dummy + narasi silence, HANYA bila eksplisit
        # --dummy-manifest; production normal tetap wajib manifest asli.
        self.dummy_manifest = dummy_manifest
        self.dummy_turn_seconds = float(dummy_turn_seconds)
        self.sfx_cfg = None  # diisi sesudah timeline dibaca (path dari timeline)
        if self.portrait and timeline == "timeline.json" and (
                self.project_root / "timeline-portrait.json").exists():
            timeline = "timeline-portrait.json"
        self.tl_path = self._project_path(timeline)
        if not self.tl_path.exists() and timeline == "timeline.json":
            alt = self.project_root / f"timeline-{part}.json"
            if alt.exists():
                self.tl_path = alt
        if not self.tl_path.exists():
            raise SystemExit(f"timeline tidak ada: {self.tl_path} "
                             f"(skema: scripts/RENDERER.md; contoh: timeline.example.json)")
        self.tl = json.loads(self.tl_path.read_text())
        # Asset mapping (v0.08): kunci pendek timeline (mood
        # horror/funny, background hotel, sprite klein, sfx pintu)
        # diekspansi ke nama file lengkap dari assets.json project
        # / config.asset_map / timeline.asset_map. Tanpa mapping
        # timeline persis seperti v0.07. SFX hanya nama file cue
        # yang diganti, perilaku/timing/volume tidak diubah.
        self.asset_map = {}
        try:
            _scripts = str(Path(__file__).resolve().parent.parent)
            if _scripts not in sys.path:
                sys.path.insert(0, _scripts)
            from asset_map import (apply_mapping_to_config,
                                   expand_timeline, load_asset_map)
            self.asset_map = load_asset_map(
                self.project_root, cfg=self.cfg, timeline=self.tl)
            if self.asset_map:
                self.tl, _map_errors = expand_timeline(
                    self.tl, self.asset_map)
                if _map_errors:
                    raise SystemExit(
                        "asset mapping hilang:\n  "
                        + "\n  ".join(_map_errors)
                        + "\nJalankan ./check.sh --project <folder> "
                        "untuk daftar lengkap.")
                self.cfg = apply_mapping_to_config(
                    self.cfg, self.asset_map)
                cfg = self.cfg
        except SystemExit:
            raise
        except Exception:
            self.asset_map = {}
        if self.tl.get("schema") == "story-2":
            if validate_timeline is None:
                raise SystemExit("scripts/timeline_schema.py tidak ada; "
                                 "pasang patch renderer lengkap")
            validate_timeline(self.tl)
        _audio_cfg = self.tl.get("audio") or {}
        # Bahasa dinamis dari timeline, minimal 1 (error jelas bila 0).
        _declared = timeline_languages(self.tl)
        self.declared_languages = [c for c, _ in _declared]
        self.language_specs = dict(_declared)
        if self.language is None:
            _default = normalize_language(
                _audio_cfg.get("default_language") or "")
            self.language = (_default if _default in self.declared_languages
                             else self.declared_languages[0])
        if self.language not in self.declared_languages:
            raise SystemExit(
                f"bahasa {self.language} tidak ada di timeline "
                f"audio.languages; tersedia {self.declared_languages}")
        self.context_list = normalize_contexts(self.tl)
        self.subtitle_key_terms = (
            (self.tl.get("subtitle") or {}).get("key_terms")
            or self.tl.get("subtitle.key_terms") or [])
        self.sprite_close_pairs = self.tl.get("sprite_close_pairs") or []
        self.asset_dirs = self.tl.get("assets") or {}
        _sfx_rel = (self.tl.get("audio") or {}).get(
            "sfx_config", "assets/sfx/sfx_config.json")
        self.sfx_cfg_path = _sfx_rel
        self.sfx_cfg = load_sfx_config(_sfx_rel, self.project_root)
        fmt = self.tl.get("format", {})
        if self.portrait:
            self.fmt_w, self.fmt_h = PORTRAIT_FMT_W, PORTRAIT_FMT_H
        else:
            self.fmt_w = fmt.get("width", 1920)
            self.fmt_h = fmt.get("height", 1080)
        cfg_w = cfg_h = 0
        if mode == "production":
            # FHD ringan untuk MacBook Air Arthur render sendiri
            # (2026-12-24): 1920x1080, supersample 1,25 (gerak subpixel
            # tetap halus, canvas 2400x1350 bukan 2880x1620), segmen
            # checkpoint CRF18 preset veryfast -> final SATU encode
            # CRF33 preset fast, jobs default 2, part terpisah.
            # Resolusi rendah dulu baru FHD: ubah "resolution" di
            # config.json (854x480 -> 1920x1080), code tidak disentuh.
            cfg_w = int(_cfg_get(cfg, "resolution", "width", default=0) or 0)
            cfg_h = int(_cfg_get(cfg, "resolution", "height", default=0) or 0)
            if self.portrait:
                # config resolution landscape diabaikan di portrait;
                # produksi 1080x1920, preview --width 540.
                cfg_w = cfg_h = 0
                self.W = width or 1080
            else:
                self.W = width or cfg_w or 1920
            self.ss = ss or float(_cfg_get(cfg, "supersample", default=1.25))
            self.seg_crf = str(_cfg_get(cfg, "encode", "segment_crf", default=18))
            self.seg_preset = str(_cfg_get(cfg, "encode", "segment_preset",
                                           default="veryfast"))
            self.fin_crf = str(_cfg_get(cfg, "encode", "final_crf", default=33))
            self.fin_preset = str(_cfg_get(cfg, "encode", "final_preset",
                                           default="fast"))
        elif mode == "draft":
            self.W = width or (540 if self.portrait else 960)
            self.ss = ss or 1.25
            self.seg_crf, self.seg_preset = "22", "ultrafast"
            self.fin_crf, self.fin_preset = "30", "ultrafast"
        elif mode == "preview":              # preview low-res 320p (Arthur 2026-12-21)
            self.W = width or (540 if self.portrait else 568)
            self.ss = ss or 1.5
            self.seg_crf, self.seg_preset = "18", "superfast"
            self.fin_crf, self.fin_preset = "20", "superfast"
        else:                                # proof: 1920x1080
            self.W = width or 1920
            self.ss = ss or 1.5
            self.seg_crf, self.seg_preset = "18", "superfast"
            self.fin_crf, self.fin_preset = "20", "superfast"
        if seg_preset:
            self.seg_preset = seg_preset
        if final_preset:
            self.fin_preset = final_preset
        if seg_crf:
            self.seg_crf = str(seg_crf)
        if final_crf:
            self.fin_crf = str(final_crf)
        # Tinggi: --height > config height (skala ikut bila --width
        # mengubah lebar) > rasio timeline dari lebar.
        if height:
            self.H = even(height)
        elif cfg_h and cfg_w:
            self.H = even(cfg_h * self.W / cfg_w)
        else:
            self.H = even(self.W * self.fmt_h / self.fmt_w)
        self.CW, self.CH = even(self.W * self.ss), even(self.H * self.ss)
        self.scale = self.H / float(self.fmt_h)  # skala output thd frame referensi
        tag = (f"{mode}-{part}" if mode in ("draft", "production")
               else mode) + f"-{self.language}" + (
                   "-portrait" if self.portrait else "")
        if self.scene_sel:
            # Render per konteks/scene: work dir TERPISAH supaya
            # checkpoint segmen konteks tidak menimpa checkpoint
            # render part penuh (dan sebaliknya).
            _sel = "-".join(f"s{n:03d}" for n in self.scene_sel)
            _ctx = re.sub(r"[^a-z0-9-]+", "-",
                          self.context_name.lower()).strip("-")
            tag = (f"context-{part}-{self.language}-"
                   f"{_ctx + '-' if _ctx else ''}{_sel}")
        self.work = self.work_root / tag
        (self.work / "segments").mkdir(parents=True, exist_ok=True)
        (self.work / "cache").mkdir(parents=True, exist_ok=True)
        self.out_override = out
        # Donasi Saweria (Arthur 2026-12-31): None = ikut config
        # donation.enabled; tanpa screenshot di assets/donation
        # render normal apa adanya.
        self.donation_opt = donation
        self.donation_image = donation_image
        self.donation_narration = donation_narration
        self.donation_append_opt = donation_append
        # BGM dinamis: None = ikut config bgm.enabled.
        self.bgm_opt = bgm_opt
        self._normalize_story_format()
        self._load_scenes(seconds, start)
        if self.render_mode == "all" and not self.dummy_manifest:
            self._validate_all_language_durations()
        self.seg_groups = self._group_scenes()
        self._validate()
        self._prepare_slide_phases()

    def _project_path(self, value):
        q = Path(os.path.expanduser(str(value)))
        return q if q.is_absolute() else self.project_root / q

    def _asset_dir(self, key, default):
        return str((getattr(self, "asset_dirs", {}) or {}).get(key, default))

    def _terrain_default(self, filename):
        """Terrain satu lapis depan utuh dari timeline.assets.terrain_dir.
        Tone/shadow generik berdasarkan format nama standar saja,
        bukan nama lokasi/cerita."""
        standard_terrain = bool(terrain_name_parts(filename))
        if standard_terrain:
            darken = 0.92
            shadow = {"opacity": 0.65, "blur": 20, "offset": [0, 0],
                      "spread": 16}
        else:
            darken = 0.68
            shadow = {"opacity": 0.55, "blur": 22, "offset": [36, 40]}
        folder = self._asset_dir("terrain_dir", "assets/terrain")
        path = filename if filename.startswith("assets/") else \
            f"{folder.rstrip('/')}/{filename}"
        return {"belakang": {"file": path,
                          "parallax": TERRAIN_H_PARALLAX,
                          "standard_horizontal": standard_terrain,
                          "standard_terrain": standard_terrain,
                          "offset_y_px": 0, "darken": darken,
                          "blur_image": 0.7, "shadow": shadow}}

    def _manifest_rel(self, language=None):
        lang = normalize_language(language or self.language)
        return manifest_rel_for(self.tl, lang, self.project_root)

    def _language_rows(self, language):
        rel = self._manifest_rel(language)
        path = self.tl_path.parent / rel
        if not path.exists():
            raise SystemExit(
                f"manifest narasi bahasa {language} belum ada: {path}")
        rows = json.loads(path.read_text())
        part_no = int(self.part.replace("part", ""))
        return {int(r["n"]): r for r in rows
                if int(r.get("part") or 0) == part_no}

    def all_languages(self):
        """Bahasa output: persis daftar timeline, urutan timeline.

        1 bahasa -> 1 output per jenis; 3 bahasa -> 3; bahasa apa
        pun yang dideklarasikan ikut. Minimal 1 ditegakkan
        timeline_languages()."""
        declared = getattr(self, "declared_languages", None)
        if declared:
            return list(declared)
        return [c for c, _ in timeline_languages(self.tl)]

    def _validate_all_language_durations(self):
        """Guard durasi mode all sebelum render segmen mahal.

        Satu video bisu dipakai semua track YouTube, jadi slot turn
        tiap manifest wajib match bahasa terpilih. Mismatch =
        berhenti dengan laporan, bukan drift diam-diam."""
        base = self._language_rows(self.language)
        turn_numbers = [int(t["n"]) for t in self.turns]
        problems = []
        for lang in self.all_languages():
            if lang == self.language:
                continue
            rows = self._language_rows(lang)
            for msg in manifest_duration_mismatches(
                    base, rows, turn_numbers):
                problems.append(f"{lang} vs {self.language}: {msg}")
        if problems:
            raise SystemExit(
                "render-mode all: durasi manifest bahasa tidak match "
                "timing video; adaptasi/rekam ulang bahasa itu sampai "
                "slot turn-nya sama, jangan render drift:\n  "
                + "\n  ".join(problems[:20])
                + (f"\n  ... dan {len(problems) - 20} mismatch lain"
                   if len(problems) > 20 else ""))
        print("durasi manifest mode all match: "
              + ", ".join(self.all_languages()), flush=True)
        return True

    def _normalize_story_format(self):
        tl = self.tl
        if tl.get("schema") != "story-2":
            return
        manifest_rel = self._manifest_rel()
        manifest = self.tl_path.parent / manifest_rel
        if self.dummy_manifest:
            rows_all = None  # diisi dummy di bawah, manifest asli diabaikan
        elif manifest.exists():
            rows_all = json.loads(manifest.read_text())
        else:
            rows_all = "missing"
        if rows_all is None:
            # Uji scene pendek saja: timing dummy per turn, narasi
            # silence. Bukan untuk production final.
            rows_all = []
            for part_key, part in tl["parts"].items():
                part_no = int(part_key.replace("part", ""))
                max_n = max(sc["turns"][1] for sc in part["scenes"])
                rows_all += [{"part": part_no, "n": n,
                              "duration": self.dummy_turn_seconds,
                              "pause_after": 0.3, "text": f"Turn {n} (dummy)",
                              "file": None}
                             for n in range(1, max_n + 1)]
            print("PERINGATAN: manifest narasi belum ada, pakai timing "
                  "DUMMY + narasi silence (--dummy-manifest, uji saja)",
                  flush=True)
        elif rows_all == "missing":
            raise SystemExit(
                f"manifest narasi belum ada: {manifest} — render "
                "production menunggu narasi; untuk uji scene pendek "
                "tambah --dummy-manifest")
        parts = {}
        for part_key, part in tl["parts"].items():
            part_no = int(part_key.replace("part", ""))
            rows = sorted((r for r in rows_all if r["part"] == part_no),
                          key=lambda r: r["n"])
            # Warisan mood/BGM: Part -> Context -> Scene (Scene menang)
            _bgm_by_scene = {}
            for _ctx in part.get("contexts") or []:
                _a, _b = _ctx["scenes"]
                for _n in range(_a, _b + 1):
                    _bgm_by_scene[_n] = _ctx
            # One-shot SFX: narasi DI-PAUSE, bukan ditimpa/ducking
            # saja. Cue after_turn menyisipkan jeda sesudah aba-aba.
            # Cue sync_with_sprite menyisipkan jeda tepat sebelum
            # turn terkait: sprite target mulai muncul dan SFX bunyi
            # pada detik yang sama, turn berikutnya baru mulai
            # sesudah SFX + ekor aman selesai. Timing Scene/audio/
            # subtitle/sprite/slide sesudahnya bergeser konsisten.
            # Config hanya parameter teknis generik
            # audio.oneshot_pause_mode/tail; cue cerita di timeline.
            _raw_turns, _cursor = {}, 1.0       # lead-in 1,0 dtk
            for r in rows:
                _d = float(r["duration"])
                _raw_turns[int(r["n"])] = {
                    "row": r, "start": _cursor, "end": _cursor + _d,
                    "pause_after": float(r.get("pause_after", 0.3))}
                _cursor += _d + float(r.get("pause_after", 0.3))
            _scene_raw_starts = [
                0.0 if _i == 0 else _raw_turns[int(_sc["turns"][0])]["start"]
                for _i, _sc in enumerate(part["scenes"])]
            _scene_raw_ends = [
                (_scene_raw_starts[_i + 1]
                 if _i + 1 < len(part["scenes"]) else _cursor)
                for _i in range(len(part["scenes"]))]
            _pause_events = []

            def _cue_pause(_cue):
                _dur = probe_dur(
                    self.tl_path.parent / self._asset_dir("sfx_dir", "assets/sfx") / str(_cue["file"]))
                _cue["_sfx_duration"] = round(_dur, 3)
                _cue["_pause_seconds"] = round(float(
                    _cue.get("pause_seconds")
                    or (_dur + self.oneshot_pause_tail)), 3)
                return _cue["_pause_seconds"]

            for _si, _sc in enumerate(part["scenes"]):
                validate_sfx_cues(
                    _sc, f"{part_key} scene {_si + 1}")
                for _cue in _sc.get("sfx") or []:
                    if not isinstance(_cue, dict):
                        continue
                    _fn = str(_cue.get("file", ""))
                    if not _fn or _fn.startswith("looping/"):
                        continue
                    if _cue.get("sync_with_sprite"):
                        _entry = _sync_sprite_entry(
                            _sc, _cue, f"{part_key} scene {_si + 1}")
                        if _entry.get("enter_turn") is not None:
                            _boundary = int(_entry["enter_turn"])
                            if _boundary not in _raw_turns:
                                raise SystemExit(
                                    f"{part_key} scene {_si + 1}: sprite "
                                    f"sync enter_turn {_boundary} tidak "
                                    f"ada di manifest narasi")
                            _raw_pos = _raw_turns[_boundary]["start"]
                        else:
                            _raw_pos = (_scene_raw_starts[_si]
                                        + float(_entry["enter_at"]))
                            if _raw_pos > _scene_raw_ends[_si] + 0.01:
                                raise SystemExit(
                                    f"{part_key} scene {_si + 1}: sprite "
                                    f"sync enter_at di luar Scene")
                            _boundary = next(
                                (_n for _n in sorted(_raw_turns)
                                 if _raw_turns[_n]["start"]
                                 >= _raw_pos - 0.01), None)
                            if _boundary is None:
                                raise SystemExit(
                                    f"{part_key} scene {_si + 1}: sprite "
                                    f"sync enter_at tidak punya turn "
                                    f"berikutnya untuk di-pause")
                            _inside = [
                                _n for _n, _t in _raw_turns.items()
                                if _t["start"] + 0.01 < _raw_pos
                                < _t["end"] - 0.01]
                            if (_inside and _cue.get(
                                    "pause_narration", True)):
                                raise SystemExit(
                                    f"{part_key} scene {_si + 1}: sprite "
                                    f"sync enter_at jatuh di tengah turn "
                                    f"{_inside[0]}; pause_narration tidak "
                                    f"bisa memotong turn, pakai "
                                    f"enter_turn atau geser enter_at ke "
                                    f"batas turn")
                        _cue["_sync_scene_index"] = _si
                        _cue["_sync_boundary_turn"] = _boundary
                        _cue["_sync_raw_pos"] = round(_raw_pos, 3)
                        if (_cue.get("pause_narration", True)
                                and self.oneshot_pause_mode
                                == "pause-narration"):
                            _pause_events.append({
                                "kind": "sync", "raw_pos": _raw_pos,
                                "pause": _cue_pause(_cue),
                                "cues": [_cue], "scene_index": _si,
                                "boundary_turn": _boundary})
                        else:
                            _cue["_sfx_duration"] = round(probe_dur(
                                self.tl_path.parent / self._asset_dir("sfx_dir", "assets/sfx") / _fn), 3)
                            _cue["_pause_seconds"] = 0.0
                        continue
                    _tn = _cue.get("after_turn", _cue.get("cue_turn"))
                    if (_tn is None or _cue.get("pause") is False
                            or self.oneshot_pause_mode
                            != "pause-narration"):
                        continue
                    if int(_tn) not in _raw_turns:
                        raise SystemExit(
                            f"{part_key} scene {_si + 1}: sfx {_fn} "
                            f"after_turn {_tn} tidak ada di manifest")
                    _t = _raw_turns[int(_tn)]
                    _pause_events.append({
                        "kind": "after_turn",
                        "raw_pos": _t["end"] + _t["pause_after"],
                        "pause": _cue_pause(_cue), "cues": [_cue],
                        "scene_index": _si,
                        "boundary_turn": int(_tn) + 1,
                        "after_turn": int(_tn)})
            # Gabung cue sync yang titiknya sama: bunyi bersamaan,
            # pause memakai yang terpanjang, bukan dijumlah. Cue
            # after_turn di titik yang sama dengan sync ditolak
            # karena urutan bunyinya ambigu.
            _events_by_pos = {}
            for _ev in _pause_events:
                _key = round(_ev["raw_pos"], 3)
                _old = _events_by_pos.get(_key)
                if _old is None:
                    _events_by_pos[_key] = _ev
                elif _old["kind"] == _ev["kind"] == "sync":
                    _old["cues"] += _ev["cues"]
                    _old["pause"] = max(_old["pause"], _ev["pause"])
                    for _cue in _old["cues"]:
                        _cue["_pause_seconds"] = round(_old["pause"], 3)
                else:
                    raise SystemExit(
                        f"{part_key}: cue SFX pause ambigu di titik "
                        f"yang sama ({_old['kind']} dan {_ev['kind']}); "
                        f"pisahkan titik cue di timeline")
            _pause_events = sorted(_events_by_pos.values(),
                                   key=lambda _e: _e["raw_pos"])
            _delay_before = 0.0
            for _ev in _pause_events:
                _ev["actual_start"] = round(
                    _ev["raw_pos"] + _delay_before, 3)
                _next_start = next(
                    (_raw_turns[_n]["start"] for _n in sorted(_raw_turns)
                     if _raw_turns[_n]["start"]
                     >= _ev["raw_pos"] - 0.01), None)
                _ev["effective_delay"] = (
                    max(0.0, _ev["raw_pos"] + _ev["pause"] - _next_start)
                    if _next_start is not None else 0.0)
                for _cue in _ev["cues"]:
                    _cue["_resolved_start"] = _ev["actual_start"]
                    _cue["_pause_seconds"] = round(_ev["pause"], 3)
                _delay_before += _ev["effective_delay"]
                if _ev["kind"] == "sync":
                    for _cue in _ev["cues"]:
                        print(
                            f"sfx sync sprite: {_cue['file']} + "
                            f"{_cue['sync_with_sprite']} mulai "
                            f"t={_ev['actual_start']:.2f}dtk, narasi "
                            f"pause {_ev['pause']:.2f}dtk sebelum turn "
                            f"{_ev['boundary_turn']} "
                            f"(sfx {_cue['_sfx_duration']:.2f}dtk + ekor)",
                            flush=True)
                else:
                    _cue = _ev["cues"][0]
                    print(f"sfx pause narasi: {_cue['file']} bunyi "
                          f"t={_ev['actual_start']:.2f}dtk sesudah turn "
                          f"{_ev['after_turn']}, narasi jeda "
                          f"{_ev['pause']:.2f}dtk "
                          f"(sfx {_cue['_sfx_duration']:.2f}dtk + ekor)",
                          flush=True)

            def _turn_delay(_raw_start):
                return sum(_ev["effective_delay"]
                           for _ev in _pause_events
                           if _ev["raw_pos"] <= _raw_start + 0.01)

            turns = []
            for r in rows:
                _raw = _raw_turns[int(r["n"])]
                _delay = _turn_delay(_raw["start"])
                turns.append({"n": r["n"], "seg": r.get("seg"),
                              "speaker": r.get("speaker"),
                              "start": round(_raw["start"] + _delay, 3),
                              "end": round(_raw["end"] + _delay, 3),
                              "subtitle": r.get("text", ""), "gold": [],
                              "file": r.get("file")})
            duration = turns[-1]["end"] + 1.0
            by_n = {t["n"]: t for t in turns}
            # Scene yang dibuka cue sync mulai tepat di titik
            # sprite muncul + SFX bunyi, sebelum turn pertamanya
            # lanjut sesudah pause. Scene sebelumnya berakhir di
            # titik yang sama, jadi tidak ada jeda visual kosong.
            _scene_starts = []
            for _i, _sc in enumerate(part["scenes"]):
                _start = (0.0 if _i == 0
                          else by_n[_sc["turns"][0]]["start"])
                _first_raw = _raw_turns[int(_sc["turns"][0])]["start"]
                for _ev in _pause_events:
                    if (_ev["kind"] == "sync"
                            and _ev["scene_index"] == _i
                            and _ev["raw_pos"] <= _first_raw + 0.01):
                        _start = min(_start, _ev["actual_start"])
                _scene_starts.append(round(_start, 3))
            scenes, prev_cx, prev_cy, prev_ids = [], {}, {}, set()
            for i, sc in enumerate(part["scenes"]):
                ill = bool(sc.get("illustration"))
                env = sc.get("environment") or {}
                if isinstance(env, str):
                    env = {"name": env, "sky_preset": env}
                preset_name = env.get("sky_preset") or env.get("name")
                preset = (tl.get("sky_presets") or {}).get(
                    preset_name, {}) if preset_name else {}
                # time_of_day/grade_preset eksplisit (Arthur,
                # 2026-12-25): pagi/siang/sore/malam dipilih di
                # timeline; grade preset itu yang dipakai untuk
                # latar/terrain/awan/benda langit/sprite.
                grade_preset = (tl.get("sky_presets") or {}).get(
                    env.get("grade_preset"), {}) \
                    if env.get("grade_preset") else {}
                if grade_preset:
                    preset = {**preset, **{
                        k: grade_preset[k] for k in (
                            "grade", "sprite_grade", "sky_grade",
                            "celestial_grade", "time_of_day")
                        if k in grade_preset}}
                indoor = env.get("indoor", preset.get("indoor", True))
                weather = preset_name
                start = _scene_starts[i]
                nxt = part["scenes"][i + 1] if i + 1 < len(part["scenes"]) else None
                end = _scene_starts[i + 1] if nxt else duration
                sprites = [] if ill else (sc.get("sprites") or [])
                n = len(sprites)
                height = {1: 740, 2: 700, 3: 680, 4: 640}.get(n, 640)
                nxt_sprites = ([] if not nxt or nxt.get("illustration")
                               else (nxt.get("sprites") or []))
                nxt_ids = {sprite_identity(fn) for fn in nxt_sprites}
                chars = [sprite_entry(
                    fn, height,
                    character_dir=self._asset_dir(
                        "character_dir", "assets/characters"))
                    for fn in sprites]
                if getattr(self, "portrait", False):
                    layout_sprites_portrait(chars, self.fmt_w, self.fmt_h,
                                            portrait_layout=sc.get("portrait_layout"))
                else:
                    layout_sprites(chars, self.fmt_w, close_pairs=getattr(self, 'sprite_close_pairs', []),
                                   scene_close=bool(sc.get("sprite_close")))
                # Offset kemunculan sprite target sync dan sprite
                # lain yang enter_turn-nya sama dengan turn batas
                # sync: semuanya tampil di titik SFX bunyi, sebelum
                # narasi turn itu lanjut sesudah pause.
                _sync_offsets, _sync_turn_offsets = {}, {}
                for _cue in sc.get("sfx") or []:
                    if not (isinstance(_cue, dict)
                            and _cue.get("sync_with_sprite")):
                        continue
                    _entry = _sync_sprite_entry(
                        sc, _cue, f"{part_key} scene {i + 1}")
                    if _cue.get("_resolved_start") is not None:
                        _offset = max(
                            0.0, float(_cue["_resolved_start"]) - start)
                    elif _entry.get("enter_at") is not None:
                        _offset = float(_entry["enter_at"])
                        _cue["_resolved_start"] = round(start + _offset, 3)
                    else:
                        _offset = max(
                            0.0,
                            by_n[int(_entry["enter_turn"])]["start"]
                            - start)
                        _cue["_resolved_start"] = round(start + _offset, 3)
                    _sync_offsets[
                        _sprite_file_key(_cue["sync_with_sprite"])] = _offset
                    if _cue.get("_sync_boundary_turn") is not None:
                        _sync_turn_offsets[
                            int(_cue["_sync_boundary_turn"])] = _offset
                for entry in chars:
                    ident = sprite_identity(entry)
                    cx = entry["cx"]
                    # jadwal sprite bertahap -> offset detik dari awal
                    # scene (enter_turn: awal turn; exit_turn: sesudah
                    # turn selesai). Tanpa jadwal: None = stagger
                    # otomatis berurutan di scene_filter.
                    entry["enter_offset"] = (
                        _sync_offsets[_sprite_file_key(entry["file"])]
                        if _sprite_file_key(entry["file"]) in _sync_offsets
                        else _sync_turn_offsets[int(entry["enter_turn"])]
                        if entry.get("enter_turn") is not None
                        and int(entry["enter_turn"]) in _sync_turn_offsets
                        else float(entry["enter_at"])
                        if entry.get("enter_at") is not None else
                        max(0.0, by_n[int(entry["enter_turn"])]["start"]
                            - start)
                        if entry.get("enter_turn") is not None
                        and int(entry["enter_turn"]) in by_n else None)
                    entry["exit_offset"] = (
                        float(entry["exit_at"])
                        if entry.get("exit_at") is not None else
                        max(0.0, by_n[int(entry["exit_turn"])]["end"]
                            - start)
                        if entry.get("exit_turn") is not None
                        and int(entry["exit_turn"]) in by_n else None)
                    entry.update({
                        "cx_prev": clamp_sprite_cx(
                            prev_cx.get(ident, cx), entry["width"],
                            self.fmt_w),
                        "cy_prev": prev_cy.get(ident, entry.get("cy")),
                        # baru masuk scene (identitas belum ada di scene
                        # sebelumnya) -> animasi muncul slow; alter ganti
                        # dari karakter sama = berlanjut, tanpa animasi.
                        "is_new": ident not in prev_ids,
                        "continues_next": ident in nxt_ids,
                    })
                    entry["vfx"] = sprite_vfx_default(entry)
                    entry["exit_vfx"] = sprite_exit_vfx(entry)
                # Ganti wujud identitas sama dalam satu Scene (mis.
                # asli -> halusinasi): posisi sama, tidak meninggalkan
                # slot kosong / dua tokoh sama berdampingan.
                _first_cx = {}
                for _c in chars:
                    _idn = sprite_identity(_c)
                    if _idn in _first_cx:
                        _c["cx"] = _first_cx[_idn]
                    else:
                        _first_cx[_idn] = _c["cx"]
                prev_cx = {sprite_identity(c): c["cx"] for c in chars}
                prev_cy = {sprite_identity(c): c.get("cy") for c in chars}
                prev_ids = {sprite_identity(c) for c in chars}
                bg = sc["background"]
                sky_cfg = dict(preset.get("sky") or {})
                sky_cfg.update(sc.get("sky") or {})
                langit = None
                if sky_cfg.get("layers") and not ill:
                    layers = {}
                    for layer in sky_cfg["layers"]:
                        if isinstance(layer, str):
                            layer = {"file": layer}
                        role = layer.get("role", "back")
                        key = "belakang" if role == "back" else "depan"
                        layers[key] = {
                            "file": _resolve_ref(tl, "sky", layer["file"]),
                            "parallax": layer.get("parallax", 0.35),
                            "opacity": layer.get("opacity", 1.0)}
                    langit = {**layers,
                              "force": bool(sky_cfg.get("force")),
                              "sky_fade_px": sky_cfg.get("sky_fade_px")}
                    if langit["sky_fade_px"] is None:
                        del langit["sky_fade_px"]
                    if sky_cfg.get("base_top") and sky_cfg.get("base_bottom"):
                        langit["base_top"] = sky_cfg["base_top"]
                        langit["base_bottom"] = sky_cfg["base_bottom"]
                    else:
                        # base color dari warna latar sendiri
                        langit.update(self._bg_base_colors(
                            self.tl_path.parent / self._asset_dir(
                                "background_dir", "assets/backgrounds") / bg))
                overlays = []
                for ov in sc.get("overlays") or []:
                    if isinstance(ov, str):
                        ov = {"file": ov}
                    item = {"file": _resolve_ref(tl, "overlay", ov["file"]),
                            "opacity": float(ov.get("opacity", 0.5)),
                            "alpha_gain": float(ov.get("alpha_gain", 1.0)),
                            "blend": ov.get("blend", "normal")}
                    # start/end turn -> detik lokal Scene
                    for src_key, dst_key in (("start_turn", "start_at"),
                                             ("end_turn", "end_at")):
                        if ov.get(src_key) is not None:
                            turn = by_n[int(ov[src_key])]
                            item[dst_key] = max(
                                0.0, (turn["start"] if src_key == "start_turn"
                                      else turn["end"]) - start)
                    for key in ("start_at", "end_at", "offset"):
                        if ov.get(key) is not None:
                            item[key] = float(ov[key])
                    overlays.append(item)
                celestial = sc.get("celestial_bodies")
                if celestial is None:
                    celestial = preset.get("celestial_bodies") or []
                lights = sc.get("light_effects")
                if lights is None:
                    lights = preset.get("light_effects") or []
                grade = env.get("grade") or sky_cfg.get("grade") \
                    or preset.get("grade")
                sprite_grade = env.get("sprite_grade") \
                    or sky_cfg.get("sprite_grade") \
                    or preset.get("sprite_grade")
                sky_grade = sky_cfg.get("sky_grade") \
                    or preset.get("sky_grade")
                celestial_grade = sky_cfg.get("celestial_grade") \
                    or preset.get("celestial_grade")
                camera = sc.get("camera") or {}
                zoom_from = camera.get("zoom_from")
                zoom_to = camera.get("zoom_to")
                keyframes = camera.get("keyframes") or []
                if keyframes:
                    zooms = [k["zoom"] for k in keyframes
                             if k.get("zoom") is not None]
                    if zooms:
                        zoom_from = zooms[0] if zoom_from is None else zoom_from
                        zoom_to = zooms[-1] if zoom_to is None else zoom_to
                pan = {"direction": sc.get("direction", "right")}
                if ill:
                    pan.update({"travel": 0.34, "zoom": [1.0, 1.03]})
                if zoom_from is not None or zoom_to is not None:
                    pan["zoom"] = [float(zoom_from or 1.0),
                                   float(zoom_to or zoom_from or 1.0)]
                if camera.get("focus_x") is not None:
                    pan["focus_x"] = float(camera["focus_x"])
                if camera.get("focus_y") is not None:
                    pan["focus_y"] = float(camera["focus_y"])
                music_cues = []
                for cue in (sc.get("music_cues") or []):
                    item = dict(cue)
                    item["file"] = cue["file"] if cue["file"].startswith(
                        "assets/") else cue["file"]
                    for src_key, dst_key in (("start_turn", "start_at"),
                                             ("end_turn", "end_at")):
                        if cue.get(src_key) is not None:
                            turn = by_n[int(cue[src_key])]
                            item[dst_key] = (
                                turn["start"] if src_key == "start_turn"
                                else turn["end"])
                    if cue.get("start_at") is not None:
                        item["start_at"] = start + float(cue["start_at"])
                    else:
                        item.setdefault("start_at", start)
                    if cue.get("end_at") is not None:
                        item["end_at"] = start + float(cue["end_at"])
                    else:
                        item.setdefault("end_at", end)
                    music_cues.append(item)
                scenes.append({
                    "id": f"P{part_no}-S{i + 1:03d}",
                    "label": sc["label"],
                    "title": f"Scene {i + 1} — {sc['label']}",
                    "type": "illustration_full" if ill else "scene",
                    "start": round(start, 3), "end": round(end, 3),
                    "transition": {
                        "type": ("cut" if sc.get("transition") == "cut"
                                 else "crossfade"),
                        "seconds_per_side": self.transition_duration / 2},
                    "background": _resolve_ref(
                        tl, "illustration" if ill else "background", bg),
                    "pan": pan,
                    "indoor": indoor, "environment": env,
                    "celestial_bodies": celestial,
                    "light_effects": lights,
                    "grade": grade, "sprite_grade": sprite_grade,
                    "sky_grade": sky_grade,
                    "celestial_grade": celestial_grade,
                    "time_of_day": env.get("time_of_day")
                    or preset.get("time_of_day"),
                    "langit": langit,
                    "terrain": (self._terrain_default(sc["terrain"])
                                if sc.get("terrain") and not ill else None),
                    "overlays": overlays, "characters": chars,
                    "global_index": i,
                    "music_cues": music_cues,
                    # Mood/BGM dinamis efektif (scene > context > part)
                    "mood": (sc.get("mood")
                             or (_bgm_by_scene.get(i + 1) or {}).get("mood")
                             or part.get("mood")),
                    "bgm": (sc.get("bgm")
                            if sc.get("bgm") is not None else
                            (_bgm_by_scene.get(i + 1) or {}).get("bgm")
                            if (_bgm_by_scene.get(i + 1) or {}).get(
                                "bgm") is not None else part.get("bgm")),
                    "vfx_cues": sc.get("vfx_cues") or [],
                    # slide stabil + kelanjutan per scene (opsional):
                    # "slide_mode": pingpong|reuse|alter|illustration,
                    # atau "slide": {"mode":..., "speed_px_s":...};
                    # "background_alt" file assets/backgrounds/,
                    # "illustration_alt" file assets/illustrations/.
                    # "context": nama konteks scene ini (render per
                    # konteks via --context <nama>).
                    "slide_mode": (sc.get("slide_mode")
                                   or (sc.get("slide") or {}).get("mode")),
                    "slide_speed_px_s": (sc.get("slide_speed_px_s")
                                         or (sc.get("slide") or {}).get(
                                             "speed_px_s")),
                    "terrain_animation": (
                        sc.get("terrain_animation")
                        or (sc.get("slide") or {}).get(
                            "terrain_animation")),
                    "background_alt": (
                        _resolve_ref(tl, "background", sc["background_alt"])
                        if sc.get("background_alt") else None),
                    "illustration_alt": (
                        _resolve_ref(tl, "illustration",
                                     sc["illustration_alt"])
                        if sc.get("illustration_alt") else None),
                    # cue SFX timeline -> detik absolut part (mix di
                    # build_audio dari sfx_config.json)
                    "sfx_cues": resolve_sfx_cues(
                        sc.get("sfx"), start, end, by_n,
                        tuple(sc["turns"])),
                })
            part_music = []
            for cue in ((tl.get("audio") or {}).get("music_cues") or []) \
                    + (part.get("music_cues") or []):
                item = dict(cue)
                for src_key, dst_key in (("start_turn", "start_at"),
                                         ("end_turn", "end_at")):
                    if cue.get(src_key) is not None:
                        turn = by_n[int(cue[src_key])]
                        item[dst_key] = (turn["start"]
                                         if src_key == "start_turn"
                                         else turn["end"])
                item.setdefault("start_at", 0.0)
                item.setdefault("end_at", duration)
                part_music.append(item)
            for ctx in part.get("contexts") or []:
                a, b = ctx["scenes"]
                for cue in ctx.get("music_cues") or []:
                    item = dict(cue)
                    item.setdefault("start_at", scenes[a - 1]["start"])
                    item.setdefault("end_at", scenes[b - 1]["end"])
                    part_music.append(item)
            parts[part_key] = {"part": part_no,
                               "chapters": part.get("chapters"),
                               "duration": round(duration, 3),
                               "turns": turns, "scenes": scenes,
                               "music_cues": part_music}
        # audio WAJIB dipertahankan: _language_rows/build_audio/
        # build_subtitles membaca audio.languages dari self.tl
        # sesudah normalisasi. Tanpa ini bahasa lain jatuh ke
        # fallback audio.narration_manifest dan stem/subtitle
        # bahasa lain jadi duplikat bahasa fallback.
        self.tl = {"project": tl.get("project"),
                   "audio": tl.get("audio") or {},
                   "format": {"width": 1920, "height": 1080, "fps": 30,
                              "sprite_max_height_px": 756,
                              "subtitle_pt": 46},
                   "music": {"file": (tl.get("audio") or {}).get(
                                 "music_file"),
                             "gain": float((tl.get("audio") or {}).get(
                                 "music_gain",
                                 self.sfx_cfg["music_volume"]))},
                   "preview": {"label": (tl.get("preview") or {}).get(
                       "label", "PREVIEW")},
                   "parts": parts}
        print(f"timeline story-2: {sum(len(p['scenes']) for p in parts.values())} "
              f"scene, preset/staging eksplisit dari timeline", flush=True)

    def _load_scenes(self, seconds, start):
        tl = self.tl
        if self.mode in ("preview", "proof") and tl.get("preview", {}).get("scenes"):
            pv = tl["preview"]
            self.label = pv.get("label", "PREVIEW")
            scenes = [dict(s) for s in pv["scenes"]]
            turns = [dict(t) for t in pv.get("turns", pv.get("narration", []))]
            dur = pv.get("duration") or max(s["end"] for s in scenes)
        else:
            data = tl["parts"][self.part]
            self.label = tl.get("preview", {}).get("label", "PREVIEW")
            scenes = [dict(s) for s in data["scenes"]]
            turns = [dict(t) for t in data.get("turns", [])]
            dur = data["duration"]
            if self.mode in ("preview", "proof"):
                seconds = seconds or 50.0
        if self.scene_sel:
            # Render per konteks/scene (Arthur, 2026-12-25): hanya
            # scene terpilih (1-based di part ini), di-rebase berurutan
            # mulai 0 — turn narasi + cue SFX ikut digeser per scene
            # supaya audio/subtitle konteks tetap sinkron. Scene tidak
            # harus berurutan (mis. konteks [3, 7]). Output terpisah,
            # part penuh tetap bisa dirender seperti biasa.
            total = len(scenes)
            bad = [n for n in self.scene_sel if not 1 <= n <= total]
            if bad:
                raise SystemExit(
                    f"scene {bad} di luar {self.part} (ada {total} scene; "
                    f"daftar: --list-scenes {self.part})")
            sel_scenes, sel_turns, cursor = [], [], 0.0
            _abs_windows = []
            for pos, n in enumerate(self.scene_sel):
                sc = dict(scenes[n - 1])
                shift = cursor - sc["start"]
                _abs_windows.append((sc["start"], sc["end"], shift))
                sc["start"] += shift; sc["end"] += shift
                sc["characters"] = [dict(c) for c in sc.get("characters", [])]
                if pos == 0 and not self.exact_slice:
                    # Konteks berdiri sendiri: sprite scene pertama
                    # muncul bertahap (tidak tiba-tiba semua sudah ada).
                    # --exact-slice = potongan persis video final.
                    for c in sc["characters"]:
                        c["is_new"] = True
                sc["sfx_cues"] = [
                    {**cue, "start": cue["start"] + shift,
                     "end": cue["end"] + shift}
                    for cue in sc.get("sfx_cues", [])]
                # Music cue scene ikut digeser: kalau tidak, musik
                # bunyi di detik lama (waktu part) padahal video sudah
                # di-rebase ke 0 -> audio meleset di scene-jump.
                sc["music_cues"] = [
                    {**cue,
                     **({"start_at": float(cue["start_at"]) + shift}
                        if cue.get("start_at") is not None else {}),
                     **({"end_at": float(cue["end_at"]) + shift}
                        if cue.get("end_at") is not None else {})}
                    for cue in sc.get("music_cues", [])]
                for t in turns:
                    if scenes[n - 1]["start"] <= t["start"] < scenes[n - 1]["end"]:
                        sel_turns.append({**t, "start": t["start"] + shift,
                                          "end": t["end"] + shift})
                cursor = sc["end"]
                sel_scenes.append(sc)
            scenes, turns, dur = sel_scenes, sel_turns, cursor
            # Music cue level part (span seluruh part) -> rebase ke
            # window scene yang dirender; cue yang jatuh di luar
            # window dibuang (tidak ada gunanya, dan tidak boleh
            # berbunyi di detik part lama).
            _part_block = ((self.tl.get("parts") or {}).get(self.part) or {})
            _part_cues = _part_block.get("music_cues") or []
            if _part_cues:
                _rebased = []
                for cue in _part_cues:
                    _a = float(cue.get("start_at") or 0.0)
                    _b = cue.get("end_at")
                    _b = float(_b) if _b is not None else dur
                    for _abs_s, _abs_e, _sh in _abs_windows:
                        if _abs_s - 0.01 <= _a < _abs_e:
                            _rebased.append({**cue, "start_at": _a + _sh,
                                             "end_at": _b + _sh})
                            break
                _part_block["music_cues"] = _rebased
            print(f"render per konteks: {self.part} scene "
                  f"{self.scene_sel}"
                  f"{' (' + self.context_name + ')' if self.context_name else ''} "
                  f"durasi {dur:.1f}dtk, {len(turns)} turn", flush=True)
        if start:
            scenes = [s for s in scenes if s["end"] > start]
            turns = [t for t in turns if t["end"] > start]
            for s in scenes:
                s["start"] -= start; s["end"] -= start
                for c in s.get("characters", []):
                    if "enter" in c: c["enter"] -= start
                    if "exit" in c: c["exit"] -= start
                for cue in s.get("sfx_cues", []):
                    cue["start"] -= start; cue["end"] -= start
                for cue in s.get("music_cues", []):
                    # Potongan --start: musik ikut geser, tidak bunyi
                    # di detik lama.
                    if cue.get("start_at") is not None:
                        cue["start_at"] -= start
                    if cue.get("end_at") is not None:
                        cue["end_at"] -= start
            for cue in (((self.tl.get("parts") or {}).get(self.part) or {})
                        .get("music_cues") or []):
                if cue.get("start_at") is not None:
                    cue["start_at"] -= start
                if cue.get("end_at") is not None:
                    cue["end_at"] -= start
            for t in turns:
                t["start"] -= start; t["end"] -= start
            dur -= start
        if seconds:
            dur = min(dur, seconds)
        self.duration = dur
        self.scenes = []
        for s in scenes:
            if s["start"] >= dur:
                break
            s = dict(s)
            s["start"] = max(0.0, s["start"])
            s["end"] = min(s["end"], dur)
            if s["end"] > s["start"]:
                # cue di luar jendela render dibuang; loop yang mulai
                # sebelum jendela di-clamp (entry fade mulai ulang di
                # potongan uji, di render penuh tidak terjadi)
                s["sfx_cues"] = [
                    {**cue, "start": max(0.0, cue["start"]),
                     "end": min(dur, cue["end"])}
                    for cue in s.get("sfx_cues", [])
                    if cue["end"] > 0 and cue["start"] < dur]
                self.scenes.append(s)
        self.turns = [t for t in turns if t["start"] < dur and t["end"] > 0]
        for t in self.turns:
            t["start"] = max(0.0, t["start"]); t["end"] = min(t["end"], dur)

    def _group_scenes(self):
        # production: segmen ~60 dtk (checkpoint resume granular di
        # spek rendah, overhead crossfade per batas tetap kecil)
        target = {"production": 60.0, "draft": 75.0}.get(self.mode, 26.0)
        _env_target = lotm_env()["seg_target"]
        if _env_target:
            target = _env_target
        groups, cur, dur = [], [], 0.0
        for sc in self.scenes:
            cur.append(sc); dur += sc["end"] - sc["start"]
            if dur >= target:
                groups.append(cur); cur, dur = [], 0.0
        if cur:
            _tail = min(25.0, target * 0.5) if _env_target else 25.0
            if groups and dur < _tail:
                groups[-1].extend(cur)
            else:
                groups.append(cur)
        return groups

    def trans_side(self, scene):
        """Handle crossfade per sisi untuk transisi MASUK ke scene ini.

        Default animasi biasa crossfade dari config, tanpa asap.
        Nilai lama fog/smoke di timeline dinormalisasi menjadi
        crossfade; hanya "cut" yang menjadi hard-cut hampir seketika.
        """
        tr = scene.get("transition", {})
        if tr == "cut" or (isinstance(tr, dict) and tr.get("type") == "cut"):
            return 0.05
        return self.transition_duration / 2

    def _validate(self):
        missing, warns = [], []
        def need(p, what):
            if p and not self.resolve(p).exists():
                missing.append(f"{what}: {p}")
        for i, sc in enumerate(self.scenes):
            need(sc.get("background"), f"scene {sc.get('id', i)} background")
            need(sc.get("background_alt"),
                 f"scene {sc.get('id', i)} background_alt")
            need(sc.get("illustration_alt"),
                 f"scene {sc.get('id', i)} illustration_alt")
            _sm = sc.get("slide_mode")
            if _sm and str(_sm).lower() not in SLIDE_MODES:
                missing.append(f"scene {sc.get('id', i)} slide_mode={_sm} "
                               f"tidak dikenal (pilih {SLIDE_MODES})")
            _ta = sc.get("terrain_animation")
            if _ta and str(_ta).strip().lower() not in TERRAIN_ANIMATIONS:
                missing.append(
                    f"scene {sc.get('id', i)} terrain_animation={_ta} "
                    f"tidak dikenal (pilih {TERRAIN_ANIMATIONS})")
            for c in sc.get("characters", []):
                for _k in ("enter_offset", "exit_offset"):
                    _v = c.get(_k)
                    if _v is not None and not (
                            -0.01 <= _v <= sc["end"] - sc["start"] + 0.01):
                        warns.append(
                            f"scene {sc.get('id', i)} sprite "
                            f"{Path(c['file']).name} {_k}={_v:.1f}dtk di luar "
                            f"scene {sc['end'] - sc['start']:.1f}dtk")
            for _lname, _lay in self.langit_layers(sc):
                need(_lay.get("file"),
                     f"scene {sc.get('id', i)} langit {_lname}")
                if _lay.get("gerak") not in (None, "slide"):
                    missing.append(f"scene {sc.get('id', i)} langit {_lname} "
                                   f"gerak={_lay.get('gerak')} (awan hanya slide, "
                                   f"tanpa morph; asap/kabut via overlay animasi)")
            for _b in self.benda_langit_list(sc):
                need(_b.get("file"), f"scene {sc.get('id', i)} benda_langit")
            for ov in sc.get("overlays", []):
                if isinstance(ov, dict) and ov.get("gerak") not in (
                        None, "overlay_animasi", "animasi"):
                    missing.append(f"scene {sc.get('id', i)} overlay "
                                   f"gerak={ov.get('gerak')} (asap/kabut harus "
                                   f"overlay animasi berubah bentuk)")
            ter = sc.get("terrain")
            for _lname, _lay in self.terrain_layers(sc):
                need(_lay.get("file"),
                     f"scene {sc.get('id', i)} terrain {_lname}")
            for ov in sc.get("overlays", []):
                need(ov.get("file") if isinstance(ov, dict) else ov,
                     f"scene {sc.get('id', i)} overlay")
            for cue in sc.get("sfx_cues", []):
                need(f"assets/sfx/{cue['file']}",
                     f"scene {sc.get('id', i)} sfx")
            chars = sc.get("characters", [])
            # Duplikasi tokoh sama: dua sprite identitas sama hanya
            # boleh bila rentang tampilnya tidak tumpang tindih
            # (mis. wujud asli keluar sebelum wujud halusinasi masuk)
            # atau scene menandai allow_duplicate_sprites (canon dua
            # wujud). Tumpang tindih = ditolak.
            if not sc.get("allow_duplicate_sprites"):
                _dur_sc = sc["end"] - sc["start"]
                for _a in range(len(chars)):
                    for _b in range(_a + 1, len(chars)):
                        _ca, _cb = chars[_a], chars[_b]
                        if (sprite_identity(_ca)
                                != sprite_identity(_cb)):
                            continue
                        _sa = _ca.get("enter_offset") or 0.0
                        _ea = (_ca.get("exit_offset")
                               if _ca.get("exit_offset") is not None
                               else _dur_sc)
                        _sb = _cb.get("enter_offset") or 0.0
                        _eb = (_cb.get("exit_offset")
                               if _cb.get("exit_offset") is not None
                               else _dur_sc)
                        if _sa < _eb - 0.01 and _sb < _ea - 0.01:
                            missing.append(
                                f"scene {sc.get('id', i)}: sprite "
                                f"identitas sama tumpang tindih "
                                f"{Path(_ca['file']).name} + "
                                f"{Path(_cb['file']).name} (satu tokoh "
                                f"hanya satu sprite visible; atur "
                                f"enter_turn/exit_turn bergantian)")
            _cap_err = sprite_capacity_error(chars)
            if _cap_err:
                missing.append(f"scene {sc.get('id', i)}: {_cap_err} (DITOLAK)")
            for c in chars:
                if c.get("cx") is not None and c.get("width"):
                    # ON-FRAME wajib termasuk margin aman, drift
                    # (maks 96px/2), glide masuk (117px ke tengah,
                    # skala 0,88), dan atas/bawah (Arthur, 2026-12-25)
                    _m = (PORTRAIT_MARGIN if getattr(self, "portrait", False)
                          else SPRITE_LAYOUT_MARGIN) * self.fmt_w / (
                              PORTRAIT_FMT_W if getattr(
                                  self, "portrait", False) else 1920.0)
                    _lo = c["cx"] - c["width"] / 2.0
                    _hi = c["cx"] + c["width"] / 2.0
                    if _lo < _m - 1 or _hi > self.fmt_w - _m + 1:
                        missing.append(
                            f"scene {sc.get('id', i)} sprite {c.get('file')} "
                            f"keluar area aman frame x {_lo:.0f}..{_hi:.0f} "
                            f"(margin {_m:.0f}px, DITOLAK)")
                    _drift_half = (0.0 if getattr(self, "portrait", False)
                                   else 48.0 * self.fmt_w / 1920.0)
                    if (_lo - _drift_half < -1
                            or _hi + _drift_half > self.fmt_w + 1):
                        missing.append(
                            f"scene {sc.get('id', i)} sprite {c.get('file')} "
                            f"drift slide keluar frame (DITOLAK)")
                    _h = float(c.get("height") or 0)
                    if _h > self.fmt_h - 32:
                        missing.append(
                            f"scene {sc.get('id', i)} sprite {c.get('file')} "
                            f"tinggi {_h:.0f}px keluar frame vertikal "
                            f"(DITOLAK)")
            if sc.get("type") == "illustration_full" and chars:
                missing.append(f"scene {sc.get('id', i)}: ilustrasi full ber-sprite (DITOLAK)")
            if not chars and not ter and sc.get("type") != "illustration_full":
                warns.append(f"scene {sc.get('id', i)}: latar tanpa sprite/terrain/ilustrasi "
                             f"(aturan latar tidak kosong)")
            for c in chars:
                need(c.get("file"), f"scene {sc.get('id', i)} sprite")
                _cap = c.get("max_height", SPRITE_MAX_H)
                if c.get("height", 0) > _cap:
                    warns.append(f"scene {sc.get('id', i)} sprite {c.get('file')} height "
                                 f"{c['height']} > {_cap}, di-clamp")
        # ilustrasi maks 1x dalam timeline yang dimuat
        from collections import Counter
        ills = Counter(sc["background"] for sc in self.scenes
                       if sc.get("type") == "illustration_full")
        for name, n in ills.items():
            if n > 1:
                missing.append(f"ilustrasi {name} tampil {n}x > maks 1x (DITOLAK)")
        for w in warns:
            print(f"PERINGATAN: {w}", flush=True)
        # Standar aset sprite+terrain (STANDAR-ASET.md). Semua
        # masalah dikumpulkan, THENAK satu kali supaya user tahu
        # seluruh yang harus diperbaiki dalam satu kali jalan.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from validate_assets import validate_paths
        asset_paths = []
        for sc in self.scenes:
            for _lname, _lay in self.langit_layers(sc):
                asset_paths.append(self.resolve(_lay["file"]))
            asset_paths += [self.resolve(_b["file"])
                            for _b in self.benda_langit_list(sc)]
            for _lname, _lay in self.terrain_layers(sc):
                asset_paths.append(self.resolve(_lay["file"]))
            asset_paths += [self.resolve(c["file"])
                            for c in sc.get("characters", [])]
        _existing = [p for p in sorted(set(asset_paths))
                     if p is not None and Path(p).is_file()]
        bad = validate_paths(_existing)
        missing += [f"aset {p.name}: {'; '.join(f)}" for p, f in bad]
        if missing:
            raise SystemExit("Timeline/aset DITOLAK:\n  " + "\n  ".join(missing))
