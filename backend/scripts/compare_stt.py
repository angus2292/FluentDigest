"""Compare speech-to-text services on your own recordings.

Put recordings in one folder, each next to a .txt file of exactly what was said, fillers
and repeats included (summary.webm + summary.txt). Mark each word the speaker got wrong
with asterisks, as in "the article *talk* about", and a repeated word the same way
("the *the* researchers"). Then, from backend/:

    uv run python -m scripts.compare_stt ../stt/samples

Each service is run with the prompt the app sends and with none; --prompt-variant adds
others to try. The deletion rate is the share of spoken words missing from the
transcript: the "summarising" problem. "Slips kept" counts marked mistakes that came
through unchanged: a service that tidies grammar keeps fewer, and grammar advice can
only correct what is in the transcript. Transcripts are saved under <folder>/results/.

Services are NAME=BASE_URL,MODEL,KEY_VARIABLE; the key is read from the environment or
the repository's .env. The defaults are OpenAI's two models and the local Qwen3-ASR server.
"""

import argparse
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.config import BACKEND_DIR
from app.providers.base import ProviderError
from app.providers.stt import VERBATIM_PROMPT, OpenAICompatibleSTT

DEFAULT_SERVICES = [
    "whisper-1=https://api.openai.com/v1,whisper-1,OPENAI_API_KEY",
    "4o-mini=https://api.openai.com/v1,gpt-4o-mini-transcribe,OPENAI_API_KEY",
    "qwen3-local=http://127.0.0.1:8790/v1,Qwen/Qwen3-ASR-1.7B,STT_API_KEY",
]
CONTENT_TYPES = {
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".mp4": "audio/mp4",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
}
FILLERS = {"um", "umm", "uh", "uhm", "er", "erm", "ah", "hmm", "mm"}


def read_env() -> dict[str, str]:
    """Variables from the repository's .env, overridden by the real environment."""
    import os

    values = {}
    env_file = BACKEND_DIR.parent / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values | dict(os.environ)


def words(text: str) -> list[str]:
    return re.sub(r"[^\w\s']", " ", text.lower()).split()


def reference_words(text: str) -> tuple[list[str], set[int]]:
    """The reference's words, and the positions of those marked *wrong* by the speaker."""
    tokens = re.sub(r"[^\w\s'*]", " ", text.lower()).split()
    marked = {i for i, token in enumerate(tokens) if token.startswith("*") and token.endswith("*")}
    return [token.strip("*") for token in tokens], marked


@dataclass
class Counts:
    reference: int = 0
    substitutions: int = 0
    deletions: int = 0
    insertions: int = 0
    fillers_said: int = 0
    fillers_kept: int = 0
    slips_said: int = 0
    slips_kept: int = 0
    seconds: float = 0
    files: int = 0
    failures: list[str] = field(default_factory=list)

    def add(self, other: "Counts") -> None:
        for name in ("reference", "substitutions", "deletions", "insertions"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        for name in ("fillers_said", "fillers_kept", "slips_said", "slips_kept"):
            setattr(self, name, getattr(self, name) + getattr(other, name))


def align(
    reference: list[str], hypothesis: list[str], slips: set[int] = frozenset()
) -> tuple[Counts, list[str]]:
    """Word-level edit distance, with the reference words the transcript left out.

    slips are positions in the reference of the speaker's mistakes; one is kept when the
    transcript has that exact word in that place.
    """
    rows, cols = len(reference) + 1, len(hypothesis) + 1
    cost = [[0] * cols for _ in range(rows)]
    for i in range(rows):
        cost[i][0] = i
    for j in range(cols):
        cost[0][j] = j
    for i in range(1, rows):
        for j in range(1, cols):
            same = reference[i - 1] == hypothesis[j - 1]
            cost[i][j] = min(
                cost[i - 1][j - 1] + (0 if same else 1),
                cost[i - 1][j] + 1,  # deletion
                cost[i][j - 1] + 1,  # insertion
            )

    counts, missing = Counts(reference=len(reference), slips_said=len(slips)), []
    i, j = len(reference), len(hypothesis)
    while i or j:
        if i and j and cost[i][j] == cost[i - 1][j - 1] + (reference[i - 1] != hypothesis[j - 1]):
            same = reference[i - 1] == hypothesis[j - 1]
            counts.substitutions += not same
            counts.slips_kept += same and (i - 1) in slips
            i, j = i - 1, j - 1
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            counts.deletions += 1
            missing.append(reference[i - 1])
            i -= 1
        else:
            counts.insertions += 1
            j -= 1

    said = [w for w in reference if w in FILLERS]
    heard = [w for w in hypothesis if w in FILLERS]
    counts.fillers_said = len(said)
    counts.fillers_kept = min(len(said), len(heard))
    return counts, missing[::-1]


def parse_service(spec: str) -> tuple[str, str, str, str]:
    name, _, rest = spec.partition("=")
    parts = rest.split(",")
    if not name or len(parts) != 3:
        raise SystemExit(f"Bad --service {spec!r}; expected NAME=BASE_URL,MODEL,KEY_VARIABLE")
    return name, *parts


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:5.1f}%" if whole else "    -"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("folder", type=Path, help="recordings, each with a .txt of what was said")
    parser.add_argument("--service", action="append", help="NAME=BASE_URL,MODEL,KEY_VARIABLE (repeatable)")
    parser.add_argument(
        "--prompt-variant",
        action="append",
        default=[],
        metavar="NAME=TEXT",
        help="another prompt to compare with the app's prompt and none (repeatable)",
    )
    parser.add_argument("--details", action="store_true", help="list the words each transcript dropped")
    args = parser.parse_args()

    samples = sorted(
        (audio, audio.with_suffix(".txt"))
        for audio in args.folder.iterdir()
        if audio.suffix.lower() in CONTENT_TYPES and audio.with_suffix(".txt").exists()
    )
    if not samples:
        raise SystemExit(f"No recordings with a matching .txt in {args.folder}")
    print(f"{len(samples)} recordings in {args.folder}\n")

    env = read_env()
    prompts = {"app prompt": VERBATIM_PROMPT, "no prompt": ""}
    for variant in args.prompt_variant:
        name, _, text = variant.partition("=")
        prompts[name] = text
    results: list[tuple[str, Counts]] = []
    for name, base_url, model, key_variable in map(parse_service, args.service or DEFAULT_SERVICES):
        if not env.get(key_variable):
            print(f"Skipping {name}: {key_variable} is not set.")
            continue
        stt = OpenAICompatibleSTT(env[key_variable], base_url, model)
        for prompt_name, prompt in prompts.items():
            label = f"{name} · {prompt_name}"
            out_dir = args.folder / "results" / re.sub(r"[^\w-]+", "_", label)
            out_dir.mkdir(parents=True, exist_ok=True)
            total = Counts()
            for audio, reference_file in samples:
                started = time.monotonic()
                try:
                    transcript = stt.transcribe(
                        audio.read_bytes(),
                        audio.name,
                        CONTENT_TYPES[audio.suffix.lower()],
                        prompt=prompt,
                    )
                except ProviderError as e:
                    total.failures.append(f"{audio.name}: {e}")
                    if "key is invalid" in str(e):
                        break  # every other file would fail the same way
                    continue
                total.seconds += time.monotonic() - started
                total.files += 1
                (out_dir / f"{audio.stem}.txt").write_text(transcript + "\n")
                reference, slips = reference_words(reference_file.read_text())
                counts, missing = align(reference, words(transcript), slips)
                total.add(counts)
                if args.details and missing:
                    print(f"  {label} · {audio.name} dropped: {' '.join(missing)}")
            results.append((label, total))
            # One bad key fails every file the same way; say it once.
            for reason in dict.fromkeys(f.split(": ", 1)[1] for f in total.failures):
                failed = sum(f.endswith(reason) for f in total.failures)
                print(f"  {label}: {failed} of {len(samples)} files failed: {reason}")

    if not results:
        sys.exit("No service could be run.")
    width = max(len(label) for label, _ in results) + 2
    print(
        f"\n{'service':<{width}} {'WER':>6} {'deleted':>8} {'inserted':>9} {'wrong':>6} "
        f"{'fillers kept':>13} {'slips kept':>11} {'s/file':>7}"
    )
    # A service that transcribed nothing has no rates, so it goes last.
    for label, c in sorted(results, key=lambda r: (r[1].files == 0, r[1].deletions / max(r[1].reference, 1))):
        errors = c.substitutions + c.deletions + c.insertions
        fillers = f"{c.fillers_kept}/{c.fillers_said}" if c.fillers_said else "-"
        slips_kept = f"{c.slips_kept}/{c.slips_said}" if c.slips_said else "-"
        speed = f"{c.seconds / c.files:6.1f}" if c.files else "     -"
        print(
            f"{label:<{width}} {percent(errors, c.reference)} {percent(c.deletions, c.reference):>8} "
            f"{percent(c.insertions, c.reference):>9} {percent(c.substitutions, c.reference):>6} "
            f"{fillers:>13} {slips_kept:>11} {speed:>7}"
        )
    print("\nSorted by deletion rate, lowest first. Transcripts are in", args.folder / "results")


if __name__ == "__main__":
    main()
