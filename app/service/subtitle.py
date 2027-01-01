"""Subtitle ASS/SRT terpisah per bahasa.

Lapisan v0.10 (mirip MVC): kode dipindah apa adanya,
perilaku dan output tidak diubah. Peta folder: ARCHITECTURE.md.
"""
import argparse, hashlib, json, math, os, re, shutil, subprocess, sys, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ..repository.config import speaker_label
from ..repository.timeline import gold_for, normalize_language
from .layout import PORTRAIT_FMT_H, PORTRAIT_FMT_W


class SubtitleMixin:
    """Lapisan subtitle Renderer (method dipindah apa adanya dari render_v5)."""

    def build_subtitles(self, language=None):
        """Subtitle FILE TERPISAH (aturan Arthur 2026-12-21): video bersih
        tanpa subtitle burned. Menghasilkan ASS (PlayRes 1920x1080, 46pt,
        bawah maks 2 baris, istilah kunci emas) + SRT timing sama persis.
        Return (ass_path, srt_path) di work/; assemble() menyalinnya ke
        output/ sejajar nama video."""
        def ts_ass(s):
            return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"
        def ts_srt(s):
            ms = int(round(s * 1000))
            return (f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:"
                    f"{ms // 1000 % 60:02d},{ms % 1000:03d}")
        _wrap_chars = 34 if getattr(self, "portrait", False) else 54
        _chunk_chars = 68 if getattr(self, "portrait", False) else 104

        def wrap(text):
            # maks 2 baris: landscape wrap 54 char/baris, portrait
            # 34 char/baris supaya terbaca di HP tanpa menutup sprite
            words, lines, cur = text.split(), [], ""
            for w in words:
                if len(cur) + len(w) + 1 > _wrap_chars and cur:
                    lines.append(cur); cur = w
                else:
                    cur = (cur + " " + w).strip()
            if cur:
                lines.append(cur)
            return lines[:2] if len(lines) <= 2 else [lines[0], " ".join(lines[1:])]
        def chunks(text):
            if len(text) <= _chunk_chars:
                return [text]
            words, out, cur = text.split(), [], ""
            for w in words:
                if len(cur) + len(w) + 1 > _chunk_chars - 4 and cur:
                    out.append(cur); cur = w
                else:
                    cur = (cur + " " + w).strip()
            if cur:
                out.append(cur)
            return out
        _portrait = getattr(self, "portrait", False)
        _play_x, _play_y = ((PORTRAIT_FMT_W, PORTRAIT_FMT_H)
                            if _portrait else (1920, 1080))
        _font_pt = max(self.subtitle_pt, 54) if _portrait else self.subtitle_pt
        _margin_lr, _margin_v = (64, 140) if _portrait else (120, 48)
        ass = ["[Script Info]", "ScriptType: v4.00+",
               f"PlayResX: {_play_x}", f"PlayResY: {_play_y}",
               "", "[V4+ Styles]",
               "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
               "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, "
               "ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
               "MarginL, MarginR, MarginV, Encoding",
               f"Style: Default,Arial,{_font_pt},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
               f"-1,0,0,0,100,100,0,0,1,3,1,2,{_margin_lr},{_margin_lr},{_margin_v},1", "",
               "[Events]",
               "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
        lang = normalize_language(language or self.language)
        turns = self.turns
        if lang != self.language:
            rows = self._language_rows(lang)
            turns = []
            for t in self.turns:
                row = rows.get(int(t["n"]))
                if row is None:
                    raise SystemExit(
                        f"manifest bahasa {lang} tidak punya turn {t['n']}")
                turns.append({**t, "subtitle": row.get("text", ""),
                              "speaker": row.get("speaker", t.get("speaker"))})
        srt, cue = [], 0
        for t in turns:
            text = (t.get("subtitle") or "").strip()
            if not any(c.isalnum() for c in text):
                continue
            label, color, inner = speaker_label(t.get("speaker"))
            prefix = f"{label}: " if label else ""
            cs = chunks(prefix + text)
            total = sum(len(c) for c in cs) or 1
            cur = t["start"]
            for ci, c in enumerate(cs):
                end = min(t["end"], cur + (t["end"] - t["start"]) * len(c) / total)
                lines = wrap(c)
                gold = ([] if label else
                        t.get("gold") or gold_for(
                            c, getattr(self, "subtitle_key_terms", [])))
                glines = list(lines)  # SRT tetap polos tanpa tag ASS
                for g in gold:
                    glines = [re.sub(re.escape(g),
                                     r"{\\c&H004DD7FF&}" + g + r"{\\c&H00FFFFFF&}",
                                     ln, flags=re.I) for ln in glines]
                if label and ci == 0 and glines:
                    glines[0] = re.sub(
                        "^" + re.escape(prefix),
                        r"{\\b1\\c&H00" + color + r"&}" + prefix +
                        r"{\\b0\\c&H00FFFFFF&}",
                        glines[0], count=1)
                if inner:
                    glines = [r"{\i1}" + ln + r"{\i0}" for ln in glines]
                ass.append(f"Dialogue: 0,{ts_ass(cur)},{ts_ass(end)},Default,,0,0,0,,"
                           + "\\N".join(glines))
                cue += 1
                srt += [str(cue), f"{ts_srt(cur)} --> {ts_srt(end)}",
                        *lines, ""]
                cur = end
        ass_path = self.work / f"subtitle-{lang}.ass"
        srt_path = self.work / f"subtitle-{lang}.srt"
        ass_path.write_text("\n".join(ass) + "\n", encoding="utf-8")
        srt_path.write_text("\n".join(srt), encoding="utf-8")
        print(f"subtitle terpisah: {cue} cue ASS {_font_pt}pt + SRT "
              f"(video bersih tanpa subtitle burned)", flush=True)
        return ass_path, srt_path
