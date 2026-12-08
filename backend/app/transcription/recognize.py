"""Stream offline English transcription as JSON lines. Run with --wav FILE to test."""

import argparse
import ctypes as ct
import json
import os
from pathlib import Path
import re
import sys
import threading
import wave
from contextlib import contextmanager, ExitStack


RUNTIME = Path(__file__).resolve().parent / "runtime"
NATIVE = RUNTIME / "native"
MODEL = RUNTIME / "vosk-model-small-en-us-0.15"
SAMPLE_RATE = 16000
FRAMES = 1600
WIFI_AFTER_NETWORK_CONTEXT = re.compile(
    r"\b(connected to|on the same|on our|on the) (?:why fight|wife i|why fi)\b"
    r"(?=$|[,.;!?]|\s+(?:but|and|network|connection|signal)\b)", re.I
)


def emit(kind, text=""):
    if kind in ("partial", "final"):
        text = WIFI_AFTER_NETWORK_CONTEXT.sub(r"\1 Wi-Fi", text)
        text = re.sub(r"\bwi[- ]?fi\b", "Wi-Fi", text, flags=re.I)
        text = re.sub(r"\bweb sites\b", "websites", text, flags=re.I)
    print(json.dumps({"kind": kind, "text": text}), flush=True)


def function(library, name, result, *arguments):
    method = getattr(library, name)
    method.argtypes = arguments
    method.restype = result
    return method


@contextmanager
def open_recognizer(rate):
    """Use Vosk's public C API from the official Windows distribution."""
    lib = ct.CDLL(str(NATIVE / "libvosk.dll"))
    pointer, string = ct.c_void_p, ct.c_char_p
    function(lib, "vosk_set_log_level", None, ct.c_int)(-1)
    model_new = function(lib, "vosk_model_new", pointer, string)
    model_free = function(lib, "vosk_model_free", None, pointer)
    rec_new = function(lib, "vosk_recognizer_new", pointer, pointer, ct.c_float)
    rec_free = function(lib, "vosk_recognizer_free", None, pointer)
    function(lib, "vosk_recognizer_accept_waveform", ct.c_int, pointer, string, ct.c_int)
    for suffix in ("result", "partial_result", "final_result"):
        function(lib, "vosk_recognizer_" + suffix, string, pointer)
    model = model_new(str(MODEL).encode("utf-8"))
    if not model:
        raise RuntimeError("Could not load the English model in the runtime folder.")
    try:
        recognizer = rec_new(model, rate)
        if not recognizer:
            raise RuntimeError("Could not start the English recognizer.")
        try:
            yield lib, recognizer
        finally:
            rec_free(recognizer)
    finally:
        model_free(model)


class DeviceInfo(ct.Structure):
    _fields_ = [
        ("struct_version", ct.c_int), ("name", ct.c_char_p), ("host_api", ct.c_int),
        ("max_inputs", ct.c_int), ("max_outputs", ct.c_int),
        ("low_input_latency", ct.c_double), ("low_output_latency", ct.c_double),
        ("high_input_latency", ct.c_double), ("high_output_latency", ct.c_double),
        ("default_sample_rate", ct.c_double),
    ]


@contextmanager
def open_microphone(stop):
    """Read signed 16-bit mono PCM from the Windows default input via PortAudio."""
    lib = ct.CDLL(str(NATIVE / "libportaudio64bit.dll"))
    handle = ct.c_void_p()
    init = function(lib, "Pa_Initialize", ct.c_int)
    close_api = function(lib, "Pa_Terminate", ct.c_int)
    error_text = function(lib, "Pa_GetErrorText", ct.c_char_p, ct.c_int)
    default_input = function(lib, "Pa_GetDefaultInputDevice", ct.c_int)
    info = function(lib, "Pa_GetDeviceInfo", ct.POINTER(DeviceInfo), ct.c_int)
    open_stream = function(lib, "Pa_OpenDefaultStream", ct.c_int, ct.POINTER(ct.c_void_p),
                           ct.c_int, ct.c_int, ct.c_ulong, ct.c_double, ct.c_ulong,
                           ct.c_void_p, ct.c_void_p)
    start = function(lib, "Pa_StartStream", ct.c_int, ct.c_void_p)
    read = function(lib, "Pa_ReadStream", ct.c_int, ct.c_void_p, ct.c_void_p, ct.c_ulong)
    abort = function(lib, "Pa_AbortStream", ct.c_int, ct.c_void_p)
    close = function(lib, "Pa_CloseStream", ct.c_int, ct.c_void_p)

    def check(code):
        if code < 0:
            detail = error_text(code).decode("utf-8", errors="replace")
            raise RuntimeError("Microphone: " + detail + ". Check Windows Sound input and microphone permissions.")

    def chunks():
        data = ct.create_string_buffer(FRAMES * 2)
        while not stop.is_set():
            result = read(handle, data, FRAMES)
            # PortAudio still returns a full input buffer after an overflow.
            if result != -9981:  # paInputOverflowed
                check(result)
            yield data.raw

    check(init())
    try:
        device = default_input()
        if device < 0:
            raise RuntimeError("No default microphone. Choose one under Windows Settings > System > Sound.")
        details = info(device)
        rates = [SAMPLE_RATE]
        if details and details.contents.default_sample_rate != SAMPLE_RATE:
            rates.append(int(details.contents.default_sample_rate))
        for rate in rates:
            result = open_stream(ct.byref(handle), 1, 0, 8, rate, FRAMES, None, None)
            if result == 0:
                break
        check(result)
        try:
            # Leave capture stopped until the speech model has loaded.
            yield rate, lambda: check(start(handle)), chunks
        finally:
            abort(handle)
            close(handle)
    finally:
        close_api()


def listen_for_stop(stop):
    # The parent keeps this pipe open throughout its session. Closing it also stops capture.
    try:
        while data := os.read(0, 512):
            if b"stop" in data.lower():
                break
    except OSError:
        pass
    finally:
        stop.set()


def transcribe(rate, start, chunks, stop, record_to=None):
    with ExitStack() as stack:
        lib, rec = stack.enter_context(open_recognizer(rate))
        if stop.is_set():
            return
        output = None
        if record_to is not None:
            output = stack.enter_context(wave.open(str(record_to), "wb"))
            output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        start()
        emit("ready")
        last_partial = ""
        for pcm in chunks():
            if output is not None:
                output.writeframesraw(pcm)
            complete = lib.vosk_recognizer_accept_waveform(rec, pcm, len(pcm))
            if complete < 0:
                raise RuntimeError("Could not process the recorded speech.")
            if complete:
                text = json.loads(lib.vosk_recognizer_result(rec))["text"]
                if text:
                    emit("final", text)
                last_partial = ""
            else:
                text = json.loads(lib.vosk_recognizer_partial_result(rec))["partial"]
                if text != last_partial:
                    emit("partial", text)
                    last_partial = text
            if stop.is_set():
                break
        text = json.loads(lib.vosk_recognizer_final_result(rec))["text"]
        if text:
            emit("final", text)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wav", type=Path, help="read a mono, 16-bit PCM WAV instead of the microphone")
    parser.add_argument("--control-stdin", action="store_true", help="allow the parent app to stop WAV transcription")
    parser.add_argument("--record-to", type=Path, help="save the same captured PCM in a WAV file")
    args = parser.parse_args()
    if args.wav and args.record_to and args.wav.resolve() == args.record_to.resolve():
        raise ValueError("Choose a different file for the saved recording.")
    stop = threading.Event()
    if args.wav is None or args.control_stdin:
        threading.Thread(target=listen_for_stop, args=(stop,), daemon=True).start()
    with os.add_dll_directory(str(NATIVE)):
        if args.wav:
            with wave.open(str(args.wav), "rb") as audio:
                if audio.getnchannels() != 1 or audio.getsampwidth() != 2:
                    raise ValueError("Use a mono, 16-bit PCM WAV file.")
                transcribe(audio.getframerate(), lambda: None,
                           lambda: iter(lambda: audio.readframes(FRAMES), b""), stop, args.record_to)
        else:
            with open_microphone(stop) as (rate, start, chunks):
                transcribe(rate, start, chunks, stop, args.record_to)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as error:
        emit("error", str(error))
        sys.exit(1)
    emit("stopped")
