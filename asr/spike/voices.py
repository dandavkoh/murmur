"""asr01 spike: pick mutually distinct Piper voices per language (speaker-embedding distance).

    python spike/voices.py de en fr

Prints the farthest-point selection of 8 voices and their max pairwise cosine similarity; the
result is hard-coded in testdata/make_meeting.py VOICES.
"""

import os
import sys
from pathlib import Path

import numpy as np
import torch
import torchaudio.functional as F
from pyannote.audio import Inference, Model

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "testdata"))
from make_meeting import RATE, Tts, load_pool  # noqa: E402

CANDIDATES = {
    "de": [("de_DE-thorsten-medium", None)] + [("de_DE-mls-medium", s) for s in range(0, 236, 6)],
    "en": [("en_US-libritts_r-medium", s) for s in range(0, 904, 20)],
    "fr": [(v, None) for v in ("fr_FR-siwis-medium",)]
    + [("fr_FR-upmc-medium", s) for s in (0, 1)]
    + [("fr_FR-mls-medium", s) for s in range(0, 125, 3)],
}
PICK = 8


def main() -> None:
    model = Model.from_pretrained(
        "pyannote/wespeaker-voxceleb-resnet34-LM", token=os.environ["HF_TOKEN"]
    )
    embed = Inference(model, window="whole", device=torch.device("cuda"))
    tts = Tts(Path("/models/piper"))
    for lang in sys.argv[1:]:
        text = " ".join(load_pool(lang)[0][:3])
        cands = CANDIDATES[lang]
        embs = []
        for voice, sid in cands:
            wav = F.resample(torch.from_numpy(tts(voice, sid, 1.0, text)), RATE, 16000)
            e = embed({"waveform": wav.unsqueeze(0), "sample_rate": 16000})
            embs.append(e / np.linalg.norm(e))
        sim = np.stack(embs) @ np.stack(embs).T
        chosen = [0]  # farthest-point: next = lowest max similarity to the chosen ones
        while len(chosen) < PICK:
            rest = [i for i in range(len(cands)) if i not in chosen]
            chosen.append(min(rest, key=lambda i: sim[i, chosen].max()))
        sub = sim[np.ix_(chosen, chosen)]
        print(
            lang,
            [cands[i] for i in chosen],
            "max_sim",
            round(float((sub - np.eye(PICK) * 2).max()), 3),
            flush=True,
        )


if __name__ == "__main__":
    main()
