"""Kannada voiceover, one sentence at a time, so caption timing is exact.

Backends:
  indicf5  - AI4Bharat IndicF5, cloned from voice/ref.wav + voice/ref.txt (the real voice)
  espeak   - espeak-ng robot voice, only for testing the pipeline without the model
"""
import time
import re
import subprocess
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 24000
_model = None


def split_sentences(text: str):
    parts = re.split(r"(?<=[.?!।])\s+", text.strip())
    out = []
    for p in parts:
        p = p.strip()
        if not p:
            continue
        # IndicF5 (like F5-TTS) handles about 20 s per call well; split long sentences at commas
        if len(p) > 160 and "," in p:
            bits = [b.strip() for b in p.split(",") if b.strip()]
            out.extend(b + ("," if i < len(bits) - 1 else "") for i, b in enumerate(bits))
        else:
            out.append(p)
    return out


NFE_STEPS = int(__import__("os").environ.get("TTS_STEPS", "16"))  # 32 = model default; 16 is ~2x faster on CPU


def _load_indicf5():
    """Load IndicF5 without the Hub wrapper, which torch.compile()s the models (very slow on CPU)
    and fixes the number of diffusion steps at 32."""
    import os
    import torch
    from huggingface_hub import hf_hub_download
    from safetensors.torch import load_file
    from f5_tts.infer.utils_infer import load_model, load_vocoder
    from f5_tts.model import DiT

    torch.set_num_threads(os.cpu_count() or 2)
    ckpt = hf_hub_download("ai4bharat/IndicF5", "model.safetensors")
    vocab = hf_hub_download("ai4bharat/IndicF5", "checkpoints/vocab.txt")
    vocoder = load_vocoder(vocoder_name="vocos", is_local=False, device="cpu")
    cfg = dict(dim=1024, depth=22, heads=16, ff_mult=2, text_dim=512, conv_layers=4)
    model = load_model(DiT, cfg, mel_spec_type="vocos", vocab_file=vocab, device="cpu")
    state = load_file(ckpt, device="cpu")
    # the Hub checkpoint was saved from torch.compile()d modules, so keys look like ema_model._orig_mod.transformer...
    ema = {k[len("ema_model."):].replace("_orig_mod.", ""): v for k, v in state.items() if k.startswith("ema_model.")}
    if not ema:  # plain F5 checkpoint layout
        ema = {k.replace("_orig_mod.", ""): v for k, v in state.items() if not k.startswith("vocoder.")}
    missing, unexpected = model.load_state_dict(ema, strict=False)
    missing = [k for k in missing if not k.startswith("mel_spec.")]
    print(f"  IndicF5 loaded: {len(ema)} tensors, missing={missing[:5]}, unexpected={unexpected[:5]}", flush=True)
    if missing:
        raise RuntimeError(f"IndicF5 weights did not match the model: {missing[:10]}")
    model.eval()
    return model, vocoder


def _indicf5(text: str, ref_wav: str, ref_txt: str) -> np.ndarray:
    global _model
    import torch
    from f5_tts.infer.utils_infer import infer_process, preprocess_ref_audio_text
    if _model is None:
        model, vocoder = _load_indicf5()
        ref_file, ref_text = preprocess_ref_audio_text(ref_wav, ref_txt)
        _model = (model, vocoder, ref_file, ref_text)
    model, vocoder, ref_file, ref_text = _model
    t0 = __import__("time").time()
    with torch.inference_mode():
        wave, sr, _ = infer_process(ref_file, ref_text, text, model, vocoder, mel_spec_type="vocos",
                                    nfe_step=NFE_STEPS, speed=1.0, device="cpu", show_info=lambda *a: None)
    audio = np.asarray(wave, dtype=np.float32)
    if sr != SR:
        raise RuntimeError(f"unexpected sample rate {sr}")
    print(f"    {len(audio) / SR:.1f}s of speech in {__import__('time').time() - t0:.0f}s", flush=True)
    return audio


def _espeak(text: str, tmp: Path) -> np.ndarray:
    wav = tmp / "_espeak.wav"
    subprocess.run(["espeak-ng", "-v", "kn", "-s", "150", "-w", str(wav), text], check=True,
                   capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ar", str(SR), "-ac", "1",
                    str(tmp / "_espeak24.wav")], check=True)
    audio, _ = sf.read(tmp / "_espeak24.wav", dtype="float32")
    return audio


def trim_silence(audio: np.ndarray, thresh=0.01, pad=0.05) -> np.ndarray:
    idx = np.where(np.abs(audio) > thresh)[0]
    if len(idx) == 0:
        return audio
    p = int(pad * SR)
    return audio[max(0, idx[0] - p): idx[-1] + p]


def make_parts(segments, indices, outdir: Path, voice_dir: Path):
    """Voice only the given paragraphs (one model call each) into outdir/para-NNN.wav. Used by parallel jobs."""
    outdir.mkdir(parents=True, exist_ok=True)
    ref_wav = str(voice_dir / "ref.wav")
    ref_txt = (voice_dir / "ref.txt").read_text(encoding="utf-8").strip()
    for si in indices:
        t0 = time.time()
        a = trim_silence(_indicf5(segments[si]["text"], ref_wav, ref_txt))
        sf.write(outdir / f"para-{si:03d}.wav", a, SR)
        print(f"  voice part {si}: {len(a) / SR:.1f}s in {time.time() - t0:.0f}s", flush=True)


def synthesize(segments, workdir: Path, backend: str, voice_dir: Path, parts_dir: Path = None):
    """Returns (path to full wav, list of caption cues [(start, end, text)], list of segment spans).
    With parts_dir, paragraphs already voiced by the parallel jobs (para-NNN.wav) are read instead of made."""
    workdir.mkdir(parents=True, exist_ok=True)
    ref_wav = str(voice_dir / "ref.wav")
    ref_txt = (voice_dir / "ref.txt").read_text(encoding="utf-8").strip() if backend == "indicf5" else ""
    gap = np.zeros(int(0.22 * SR), dtype=np.float32)
    para_gap = np.zeros(int(0.45 * SR), dtype=np.float32)
    pieces, cues, spans = [], [], []
    t = 0.3
    pieces.append(np.zeros(int(0.3 * SR), dtype=np.float32))
    for si, seg in enumerate(segments):
        seg_start = t
        sents = split_sentences(seg["text"])
        if backend == "indicf5":
            # One model call per paragraph: on CPU every call also re-processes the ~11 s voice reference,
            # so per-sentence calls cost far more. Caption timing is spread by sentence length.
            part = parts_dir / f"para-{si:03d}.wav" if parts_dir else None
            if part and part.exists():
                a, _ = sf.read(part, dtype="float32")
            else:
                a = trim_silence(_indicf5(seg["text"], ref_wav, ref_txt))
            dur = len(a) / SR
            total_chars = sum(len(x) for x in sents) or 1
            ct = t
            for sent in sents:
                d = dur * len(sent) / total_chars
                cues.append((ct, ct + d, sent))
                ct += d
            pieces += [a, gap]
            t += dur + len(gap) / SR
        else:
            for sent in sents:
                a = trim_silence(_espeak(sent, workdir))
                dur = len(a) / SR
                cues.append((t, t + dur, sent))
                pieces += [a, gap]
                t += dur + len(gap) / SR
        pieces.append(para_gap)
        t += len(para_gap) / SR
        spans.append((seg_start, t))
        print(f"  voice: paragraph {si + 1}/{len(segments)} done ({t:.1f}s)", flush=True)
    audio = np.concatenate(pieces)
    peak = np.max(np.abs(audio)) or 1.0
    audio = audio / peak * 0.89
    out = workdir / "voice.wav"
    sf.write(out, audio, SR)
    return out, cues, spans
