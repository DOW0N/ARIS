"""음성 TC: 문장 → 합성 음성(wav) → 음성 인식(Whisper) → 판정.

절차:      말하기 | 문장        음성파일 | 경로      소음 | 백색·분홍·파일경로 | 10dB (선택)   반복 | 10 (선택)   화자 | 유진, 진우, Windows (선택)   호출어 | 붙임 (선택)
기대 결과: 인식 | 문장 (오류율 기준)   인식정확 | 문장   포함 | 단어   없음 | 단어
           응답시간 | n초 이하   오류율 | n% 이하   통과율 | 80% 이상 (반복할 때)   호출 | 감지·무시
"""
import re
import time
from pathlib import Path

PROC = {"말하기", "음성파일"}
NOISES = {"백색": "white", "분홍": "pink"}
CHECKS = {"인식", "인식정확", "포함", "없음", "응답시간", "오류율", "통과율", "호출"}
SPEEDS = [1, 0.95, 1.05, 0.9, 1.1]  # 소음 없이 반복할 때 말 빠르기를 조금씩 바꿔 자연스러운 차이를 만든다


def parse(proc, expect):
    """엑셀 한 줄씩 [키워드, 값] 목록을 음성 케이스로. 형식이 틀리면 ValueError."""
    src = [p for p in proc if p[0] in PROC]
    if len(src) != 1 or len(src[0]) < 2:
        raise ValueError("음성 TC 절차는 '말하기 | 문장' 또는 '음성파일 | 경로' 한 줄이어야 함")
    noise = [p for p in proc if p[0] == "소음"]
    rep = [p for p in proc if p[0] == "반복"]
    who = [p for p in proc if p[0] == "화자"]
    wake = [p for p in proc if p[0] == "호출어"]
    extra = [p for p in proc if p[0] not in PROC and p[0] not in ("소음", "반복", "화자", "호출어")]
    speakers = [x.strip() for x in who[0][1].split(",") if x.strip()] if who and len(who[0]) > 1 else []
    if len(who) > 1 or (who and not speakers):
        raise ValueError("화자는 한 줄에 쉼표로 적어 주세요 (예: 화자 | 유진, 진우, Windows)")
    if len(rep) > 1 or (rep and not re.fullmatch(r"\s*([2-9]|[1-4]\d|50)\s*(회|번)?\s*", rep[0][1] if len(rep[0]) > 1 else "")):
        raise ValueError("반복 횟수는 2~50 사이 숫자로 적어 주세요 (예: 반복 | 10)")
    if extra or len(noise) > 1 or (noise and len(noise[0]) < 2):
        raise ValueError("음성 TC 절차에 쓸 수 있는 것: 말하기 | 문장, 음성파일 | 경로, 소음 | 백색(또는 분홍·소음 파일) | 10dB")
    if noise:
        m = re.search(r"-?\d+(\.\d+)?", noise[0][2] if len(noise[0]) > 2 else "10")
        if not m:
            raise ValueError(f"소음 세기는 dB 숫자로 적어 주세요 (예: 소음 | 백색 | 10dB): {' | '.join(noise[0])}")
        noise = (noise[0][1], float(m[0]))
    checks = []
    for p in expect:
        if p[0] not in CHECKS or (len(p) < 2 and p[0] != "응답시간"):
            raise ValueError(f"음성에서 쓸 수 없는 기대 결과: {' | '.join(p)} (쓸 수 있는 것: {', '.join(sorted(CHECKS))})")
        arg = p[1] if len(p) > 1 else ""
        if p[0] == "호출" and arg not in ("감지", "무시"):
            raise ValueError(f"'호출'은 감지 또는 무시로 적어 주세요 (예: 호출 | 감지): {arg}")
        if p[0] in ("응답시간", "오류율", "통과율"):
            m = re.search(r"\d+(\.\d+)?", arg)
            if not m and p[0] in ("오류율", "통과율"):
                raise ValueError(f"'{p[0]}'에는 숫자가 필요함: {arg}")
            arg = float(m[0]) if m else None  # 응답시간에 숫자가 없으면 설정의 '응답 시간 기준'을 쓴다
        checks.append((p[0], arg))
    if not [k for k, _ in checks if k != "통과율"]:
        raise ValueError("음성 TC는 기대 결과가 한 줄 이상 필요함 (예: 인식 | 문장)")
    if any(k == "통과율" for k, _ in checks) and not rep:
        raise ValueError("'통과율'은 '반복 | 횟수'와 함께 써야 해요")
    v = {"say": src[0][1]} if src[0][0] == "말하기" else {"file": src[0][1]}
    if noise:
        v["noise"] = noise
    if rep:
        v["repeat"] = int(re.search(r"\d+", rep[0][1])[0])
    if wake:
        if "file" in v:
            raise ValueError("'호출어 | 붙임'은 '말하기'(합성 음성)와 함께만 쓸 수 있어요")
        v["wake"] = True
    if speakers:
        if "file" in v:
            raise ValueError("'화자'는 '말하기'(합성 음성)와 함께만 쓸 수 있어요")
        v["speakers"] = speakers
    return v, checks


def _name(voice):
    """설정의 화자 값(선희·ko-KR-SunHiNeural 등)을 표에 쓰는 이름(유진·진우)으로."""
    v = EDGE_VOICES.get((voice or "").lower(), voice or "")
    return "진우" if "InJoon" in v else "유진" if not v or "SunHi" in v else voice


def speaker_cfg(cfg, who):
    """'유진'(여성)·'진우'(남성)·ko-KR-… → Edge 음성, 'Windows' → Windows 기본 음성."""
    if not who:
        return cfg
    if who.lower() in ("windows", "윈도우", "기본"):
        return dict(cfg, tts="Windows 기본", voice="기본")
    return dict(cfg, tts="Edge", voice=who)


SINO = dict(zip("영공일이삼사오육칠팔구", [0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9]))
UNITS = {"십": 10, "백": 100, "천": 1000}
NATIVE = {"하나": 1, "한": 1, "둘": 2, "두": 2, "셋": 3, "세": 3, "넷": 4, "네": 4, "다섯": 5, "여섯": 6,
          "일곱": 7, "여덟": 8, "아홉": 9, "열한": 11, "열두": 12, "열": 10}
COUNTERS = "시|분|초|도|번지|번|층|원|개|명|살|곳|퍼센트|%"


def _sino(word):
    """'이십삼' → '23', '백십' → '110', '공일공' → '010'(자릿수 단위 없이 읽으면 숫자를 이어 붙임)."""
    if not any(c in UNITS or c == "만" for c in word):
        return "".join(str(SINO[c]) for c in word)
    total = section = num = 0
    for c in word:
        if c in SINO:
            num = SINO[c]
        elif c in UNITS:
            section += (num or 1) * UNITS[c]
            num = 0
        else:  # 만
            total += (section + num or 1) * 10000
            section = num = 0
    return str(total + section + num)


def digits(text):
    """한글로 읽은 숫자를 아라비아 숫자로 ('일곱 시' → '7 시', '이십삼 도' → '23 도').
    기대 문장과 인식 결과에 똑같이 적용하므로, 숫자가 아닌 말이 바뀌어도 비교에는 영향이 없다."""
    native = "|".join(sorted(NATIVE, key=len, reverse=True))
    text = re.sub(rf"(?<![가-힣])({native})(?=\s?(?:{COUNTERS}))", lambda m: str(NATIVE[m[1]]), text)
    sino = r"[영공일이삼사오육칠팔구십백천만]+"
    def conv(m):
        word = re.sub(r"\s", "", m[1])
        end_ok = re.match(rf"\s?(?:{COUNTERS})", m[2]) or (len(word) >= 2 and not re.match(r"[가-힣]", m[2]))
        phone = len(word) >= 3 and not any(c in UNITS or c == "만" for c in word)  # 공일공 일이삼사 + 조사
        return (_sino(word) if end_ok or phone else m[1]) + m[2]
    return re.sub(rf"(?<![가-힣])({sino}(?:\s{sino})*)(\s?(?:{COUNTERS})|[^영공일이삼사오육칠팔구십백천만]|$)", conv, text)


def plain(text):
    """띄어쓰기·문장부호를 빼고, 한글 숫자는 숫자로 바꿔 비교한다."""
    return re.sub(r"[\s.,!?~'\"·…\-]", "", digits(text or ""))  # '010-1234' 같은 붙임표도 무시


def cer(expected, actual):
    """글자 오류율(%) = 고쳐야 하는 글자 수 / 기대 문장 글자 수."""
    a, b = plain(expected), plain(actual)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return round(prev[-1] / max(len(a), 1) * 100, 1)


def wake_words(cfg):
    """설정 '호출어' (쉼표로 여러 표기: 하이 아리스, Hi 아리스). 첫 번째가 실제로 말하는 표기."""
    return [w.strip() for w in (cfg.get("wake") or "하이 아리스").split(",") if w.strip()]


def strip_wake(heard, cfg):
    """인식 문장이 호출어로 시작하면 (True, 호출어를 뗀 나머지), 아니면 (False, 그대로).
    띄어쓰기·문장부호·대소문자는 무시한다 ('하이아리스,' 'Hi 아리스!' 모두 호출)."""
    for w in wake_words(cfg):
        chars = [re.escape(c) for c in re.sub(r"\s", "", w)]
        m = re.match(r"\s*" + r"[\s,.!?~]*".join(chars) + r"[\s,.!?~]*", heard or "", re.I)
        if m:
            return True, heard[m.end():]
    return False, heard


def judge(checks, said, heard, secs, cfg):
    """판정 실패 사유 목록 (비어 있으면 통과). 오류율만 쓰면 말한 문장 전체를 기준으로 본다.
    '호출' 판정이 있으면 호출어를 떼고 나머지(명령)로 다른 항목을 본다."""
    errs, limit = [], float(cfg.get("max_cer", 10))
    if any(k == "호출" for k, _ in checks):
        woke, heard = strip_wake(heard, cfg)
        for k, arg in checks:
            if k == "호출" and arg == "감지" and not woke:
                errs.append(f"호출어 '{wake_words(cfg)[0]}'를 알아듣지 못함 · 인식: {heard}")
            elif k == "호출" and arg == "무시" and woke:
                errs.append(f"호출어가 아닌데 호출로 알아들음 · 인식: {wake_words(cfg)[0]} {heard}")
    limit = next((a for k, a in checks if k == "오류율"), limit)
    if said and any(k == "오류율" for k, _ in checks) and not any(k in ("인식", "인식정확") for k, _ in checks):
        checks = checks + [("인식", said)]
    for k, arg in checks:
        if k == "인식" and (r := cer(arg, heard)) > limit:
            errs.append(f"인식 오류율 {r}% (기준 {limit:g}% 이하) · 기대: {arg} · 인식: {heard}")
        elif k == "인식정확" and plain(arg) != plain(heard):
            errs.append(f"인식 결과가 다름 · 기대: {arg} · 인식: {heard}")
        elif k == "포함" and plain(arg) not in plain(heard):
            errs.append(f"'{arg}'가 인식 결과에 없음 · 인식: {heard}")
        elif k == "없음" and plain(arg) in plain(heard):
            errs.append(f"'{arg}'가 인식 결과에 있으면 안 됨 · 인식: {heard}")
        elif k == "응답시간" and secs > (lim := arg if arg is not None else float(cfg.get("max_secs", 3))):
            errs.append(f"응답 시간 {secs:.1f}초 (기준 {lim:g}초 이하)")
    return errs


# ---------------- 합성(TTS) · 인식(STT) ----------------
EDGE_VOICES = {"유진": "ko-KR-SunHiNeural", "진우": "ko-KR-InJoonNeural",  # ARIS에서 부르는 이름: 유진(여성)·진우(남성)
               "선희": "ko-KR-SunHiNeural", "sunhi": "ko-KR-SunHiNeural", "인준": "ko-KR-InJoonNeural", "injoon": "ko-KR-InJoonNeural"}


def is_edge(cfg):
    return "edge" in (cfg.get("tts") or "").lower()


def tts_edge(text, out, cfg):
    """Microsoft Edge 신경망 음성(인터넷 필요)으로 mp3를 만든다."""
    import edge_tts
    want = (cfg.get("voice") or "").strip()
    voice = EDGE_VOICES.get(want.lower(), want if want.startswith("ko-KR") else "ko-KR-SunHiNeural")
    rate = f"{round((float(cfg.get('speed') or 1) - 1) * 100):+d}%"
    edge_tts.Communicate(text, voice, rate=rate).save_sync(str(out))
    if not Path(out).exists() or Path(out).stat().st_size < 1000:
        raise RuntimeError("Edge 음성 파일이 만들어지지 않음 (인터넷 연결을 확인하세요)")


def cached(text, out, cfg, cache_dir):
    """같은 문장·음성·화자·속도면 한 번 만든 음성을 다시 쓴다.
    소음 단계만 바꾼 TC들이 똑같은 말소리로 비교되고, Edge처럼 인터넷이 필요한 음성도 두 번째부터는 끊겨도 된다."""
    import hashlib
    import shutil
    key = "|".join(str(x) for x in (text, cfg.get("tts"), cfg.get("voice"), cfg.get("speed") or 1))
    hit = Path(cache_dir) / f"{hashlib.sha1(key.encode()).hexdigest()[:16]}{Path(out).suffix}"
    if not hit.is_file():
        tts(text, out, cfg)
        hit.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out, hit)
    elif Path(out) != hit:
        shutil.copyfile(hit, out)


def tts(text, out, cfg):
    """Windows 기본 음성(SAPI)으로 wav를 만든다. 한국어 화자가 없으면 RuntimeError."""
    if is_edge(cfg):
        return tts_edge(text, out, cfg)
    import pyttsx3
    eng = pyttsx3.init()
    want = (cfg.get("voice") or "").strip()
    voices = eng.getProperty("voices")
    pick = [v for v in voices if want and want.lower() in (v.name or "").lower()] if want and want != "기본" else \
        [v for v in voices if any(h in f"{v.id} {v.name} {v.languages}".lower() for h in ("ko", "korean", "heami"))]
    if not pick:
        raise RuntimeError("한국어 음성을 찾지 못함 → Windows 설정 > 시간 및 언어 > 음성에서 한국어 음성을 설치하세요")
    eng.setProperty("voice", pick[0].id)
    speed = float(cfg.get("speed") or 1)  # 1 = 기본, 0.8 = 20% 느리게 (합성 발음이 뭉개질 때)
    eng.setProperty("rate", int(eng.getProperty("rate") * speed))
    eng.save_to_file(text, str(out))
    eng.runAndWait()
    if not Path(out).exists() or Path(out).stat().st_size < 1000:
        raise RuntimeError("음성 파일이 만들어지지 않음")


_models = {}


def mix(audio, kind, snr, noise_file=None, seed=0):
    """말소리에 소음을 SNR(dB)만큼 섞는다. 값이 작을수록 시끄럽다 (0dB = 말소리와 소음 크기가 같음).
    같은 TC는 항상 같은 소음이 나오게 seed를 고정한다."""
    import numpy as np
    rng = np.random.default_rng(seed)
    n = len(audio)
    if noise_file is not None:
        src = load_audio(noise_file)
        if not len(src):
            raise RuntimeError("소음 파일이 비어 있음")
        z = np.resize(src, n)  # 짧으면 반복, 길면 자름
    else:
        z = rng.standard_normal(n)
        if kind == "pink":  # 1/f 소음: 낮은 소리가 더 큰, 차 실내·웅성거림에 가까운 소음
            f = np.fft.rfft(z)
            f /= np.sqrt(np.maximum(np.arange(len(f)), 1))
            z = np.fft.irfft(f, n)
    ps, pz = float(np.mean(audio ** 2)), float(np.mean(z ** 2))
    if ps == 0 or pz == 0:
        return audio.astype(np.float32)
    out = audio + z * np.sqrt(ps / (pz * 10 ** (snr / 10)))
    peak = float(np.max(np.abs(out)))
    return (out / peak * 0.99 if peak > 1 else out).astype(np.float32)


def save_wav(path, audio):
    """16kHz 모노 float32 → 16bit wav (소음 섞은 음성을 들어보고 Jira에 첨부하려고)."""
    import wave
    import numpy as np
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def load_audio(path):
    """wav는 직접, 그 밖(mp3 등)은 PyAV로 16kHz 모노 float32로 읽는다.
    faster-whisper 내장 읽기는 PyAV 14+에서 metadata_errors 오류가 나서 쓰지 않는다."""
    a = load_wav(path)
    if a is not None:
        return a
    import av
    import numpy as np
    rs = av.AudioResampler(format="s16", layout="mono", rate=16000)
    parts = []
    with av.open(str(path)) as f:
        for frame in f.decode(audio=0):
            parts += [r.to_ndarray().reshape(-1) for r in rs.resample(frame)]
        parts += [r.to_ndarray().reshape(-1) for r in rs.resample(None)]
    return (np.concatenate(parts).astype(np.float32) / 32768) if parts else np.zeros(0, np.float32)


def load_wav(path):
    """16bit PCM wav → 16kHz mono float32. 다른 형식이면 None(Whisper가 직접 읽음).
    PyAV 버전에 따라 wav 읽기가 깨지는 문제를 피하려고 합성 음성은 직접 읽는다."""
    import wave
    import numpy as np
    try:
        with wave.open(str(path)) as w:
            if w.getsampwidth() != 2:
                return None
            ch, rate, raw = w.getnchannels(), w.getframerate(), w.readframes(w.getnframes())
    except wave.Error:
        return None
    a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if rate != 16000:  # shortcut: 선형 보간 리샘플, 음성 인식 정확도에 문제가 보이면 전용 리샘플러로
        n = int(len(a) * 16000 / rate)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)
    return a


def stt(path, cfg):
    """(인식 문장, 걸린 초). 파일 경로를 받는다. 모델은 처음 한 번만 불러온다."""
    import os
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # Windows 캐시 경고 숨김(동작엔 영향 없음)
    from faster_whisper import WhisperModel
    name = cfg.get("model", "small")
    if name not in _models:
        _models[name] = WhisperModel(name, device="cpu", compute_type="int8")
    audio = load_audio(path)
    t = time.perf_counter()
    segs, _ = _models[name].transcribe(audio, language=cfg.get("lang", "ko"), beam_size=5)
    text = "".join(s.text for s in segs).strip()
    return text, time.perf_counter() - t


def _once(case, cfg, base, out_dir, n, who=None):
    """한 번 말하고 인식한다. n = 반복 회차(0부터). (실패 사유, 인식 문장, 걸린 초, 음성 파일)"""
    v = case["voice"]
    if v.get("wake"):  # 호출어를 문장 앞에 붙여 말한다: '하이 아리스, 거실 불 켜 줘'
        v = dict(v, say=f"{wake_words(cfg)[0]}, {v['say']}")
    tag = case["id"] + (f"_{who}" if who else "") + (f"_{n + 1}회" if "repeat" in v else "")
    if "file" in v:
        wav = (base / v["file"]).resolve()
        if base.resolve() not in wav.parents or not wav.is_file():
            return [f"음성 파일이 없음(TC 폴더 안의 파일만 가능): {v['file']}"], "", 0, None
    else:
        c = cfg if "noise" in v or n == 0 else dict(cfg, speed=float(cfg.get("speed") or 1) * SPEEDS[n % len(SPEEDS)])
        wav = out_dir / f"{tag}.{'mp3' if is_edge(c) else 'wav'}"
        cached(v["say"], wav, c, base / ".voice_cache")
    if "noise" in v:
        kind, snr = v["noise"]
        nf = None
        if kind not in NOISES:  # 소음 이름이 아니면 TC 폴더 안의 소음 파일 (예: noise/car.wav)
            nf = (base / kind).resolve()
            if base.resolve() not in nf.parents or not nf.is_file():
                return [f"소음 파일이 없음(TC 폴더 안의 파일만 가능, 또는 백색·분홍): {kind}"], "", 0, None
        noisy = out_dir / f"{tag}_소음{snr:g}dB.wav"
        seed = sum(case["id"].encode()) + n  # 반복할 때마다 소음 모양이 바뀐다
        save_wav(noisy, mix(load_audio(wav), NOISES.get(kind), snr, nf, seed))
        wav = noisy
    heard, secs = stt(wav, cfg)
    checks = [(k, a) for k, a in case["checks"] if k != "통과율"]
    return judge(checks, case["voice"].get("say"), heard, secs, cfg), heard, secs, str(wav)


def run_voice(case, cfg, ctx):
    """aris.RUNNERS 형식: (실패 사유 목록, 증거 문자열, 첨부 파일). 화자 × 반복 회차만큼 돌린다."""
    base = Path(ctx["suite_dir"])
    out_dir = Path(ctx.get("artifacts") or base / "voice_out")  # 웹 실행이면 실행 기록 폴더, 아니면 voice_out
    out_dir.mkdir(parents=True, exist_ok=True)
    v = case["voice"]
    said = (f"{wake_words(cfg)[0]}, " if v.get("wake") else "") + (v.get("say") or v.get("file"))
    noise = f"\n소음: {v['noise'][0]} {v['noise'][1]:g}dB" if "noise" in v else ""
    groups = {}
    setup = (f"음성 합성: {cfg.get('tts', 'windows')} · 화자: {cfg.get('voice') or '기본'} · 인식: Whisper {cfg.get('model', 'small')}"
             f" · 언어: {cfg.get('lang', 'ko')} · 속도: {cfg.get('speed', 1)}" + noise.replace("\n", " · "))
    try:
        for who in v.get("speakers") or [None]:
            for n in range(v.get("repeat", 1)):
                errs, heard, secs, wav = _once(case, speaker_cfg(cfg, who), base, out_dir, n, who)
                if wav is None:
                    return errs, "", None
                groups.setdefault(who, []).append((errs, heard, secs, wav))
                label = " ".join(x for x in (who, f"{n + 1}회" if "repeat" in v else "") if x)
                print(f"    인식{f' {label}' if label else ''}: {heard}  ({secs:.1f}초)")
    except Exception as e:  # 설치·화자·인터넷 문제는 결함이 아니라 환경 문제로 보이게 사유에 그대로 남긴다
        import traceback
        case["_log"] = f"{setup}\n말한 문장: {said}\n\n{traceback.format_exc()}"
        return [f"음성 처리 실패 ({type(e).__name__}): {e}"], "", None
    case["_log"] = "\n".join([setup, f"말한 문장: {said}", ""] + [  # 실패했을 때만 파일로 저장된다
        f"{who or '기본'} {i + 1}회: {'OK' if not errs else 'NG'} · 인식 '{heard}' · {secs:.1f}초 · {Path(wav).name}"
        + "".join(f"\n    - {x}" for x in errs) for who, runs in groups.items() for i, (errs, heard, secs, wav) in enumerate(runs)])
    nl = f"{v['noise'][0]} {v['noise'][1]:g}dB" if "noise" in v else "깨끗"
    case["_stats"] = [{"speaker": who or (_name(cfg.get("voice")) if is_edge(cfg) else "Windows"), "noise": nl,
                       "ok": sum(not r[0] for r in runs), "total": len(runs),
                       "model": cfg.get("model", "small")} for who, runs in groups.items()]  # 리포트 인식률 표용
    if "repeat" not in v and "speakers" not in v:
        errs, heard, secs, wav = groups[None][0]
        return errs, f"말한 문장: {said}\n인식 결과: {heard}\n응답 시간: {secs:.1f}초{noise}", wav
    need = next((a for k, a in case["checks"] if k == "통과율"),
                float(cfg.get("pass_rate", 80)) if "repeat" in v else 100.0)
    errs, lines, bad_wav = [], [f"말한 문장: {said}"], None
    for who, runs in groups.items():
        ok = sum(not r[0] for r in runs)
        rate = round(ok / len(runs) * 100)
        name = f"[{who}] " if who else ""
        lines.append(f"{name}통과율: {rate}% ({ok}/{len(runs)}, 기준 {need:g}% 이상) · 평균 응답 {sum(r[2] for r in runs) / len(runs):.1f}초")
        lines += [f"  {i + 1}회 {'OK' if not r[0] else 'NG'} {r[1]} ({r[2]:.1f}초)" if "repeat" in v
                  else f"  {'OK' if not r[0] else 'NG'} {r[1]} ({r[2]:.1f}초)" for i, r in enumerate(runs)]
        first_bad = next((r for r in runs if r[0]), None)
        if rate < need:
            errs.append(f"{name}통과율 {rate}% ({ok}/{len(runs)}, 기준 {need:g}% 이상) · 첫 실패: {first_bad[0][0]}")
            bad_wav = bad_wav or first_bad[3]
    first = next(iter(groups.values()))[0][3]
    return errs, "\n".join(lines) + noise, bad_wav or first  # 실패하면 처음 틀린 화자·회차의 음성을 Jira에 첨부
