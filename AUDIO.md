# Local audio review

Use the normal SatyaKhoj setup first. For Windows x64 Python 3.13, run these once from the project with internet access and about 2 GB free for model files plus space for Python packages.

    .\.venv\Scripts\python.exe -m pip install -r requirements-audio.txt
    .\.venv\Scripts\python.exe prepare_audio.py

Start with Start-SatyaKhoj.cmd. The CPU worker uses local files. No audio API key is needed. Keep models out of Git. The standard Render install excludes this pack. Do not enable it on a 512 MB instance. Longer recordings and concurrent jobs would require a queue and a worker with adequate memory.

## Workflow

1. Add evidence, select one authorised MP3, PCM WAV or AAC M4A (mono or stereo, 8–96 kHz, 12 MB and five minutes maximum). Select Hindi or English if automatic detection struggles. Keep the original master separately if processing a shorter copy. Only the uploaded bytes are stored and hashed.
2. In Evidence vault select Listen, then a timestamp. Search matches within individual segments and notes. Bookmark or save a note on that segment. Times are playback offsets, never incident times.
3. Link sources only after verifying their attribution. The first six eligible first-person segments are screened for location or outgoing call claims. Qwen and the statement parser must agree on the type, time window and applicable place for a draft. Check dates carefully, as a missing date may default to the case date. Compare linked records, listen again, correct any mistakes and confirm a statement before relying on it in Contradictions.

## Limits and attribution

Whisper small via faster-whisper transcribes speech. CAM++ from 3D-Speaker via sherpa-onnx and Kaldi features groups similar voices by segment within one file. Short turns may be unlabelled. Overlap, code switching, noise, names and spoken numbers can lead to mistakes. The groups do not identify people. Qwen2.5-1.5B-Instruct Q4_K_M runs via llama.cpp. Model sources and checksums are in prepare_audio.py. Parser rules perform the actual evidence comparison. A tower record is approximate and relates to a device. A matching SHA-256 checks stored bytes, not authorship or truth.

The synchronous worker allows one recording per process at a time, 250 segments and 300 seconds processing time. Use shorter copies if it times out. The normal test suite includes decoder tests. Set SK_AUDIO_FIXTURES to the directory containing the synthetic two-voice Delhi interview as interview.wav, interview.mp3 and interview.m4a for the optional integration test.
