"""Download the Proto-Elamite corpus into data/raw/ (never committed)."""
import pathlib
import subprocess

REPO = "https://github.com/sfu-natlang/pe-sign-value-data"
COMMIT = "538949cca949a176400b144ef49c2036e9dc82a6"  # pinned so reruns see the same tablets
DEST = pathlib.Path(__file__).parent / "data" / "raw"


def main():
    if not (DEST / "corpus").is_dir():
        DEST.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", REPO, str(DEST)], check=True)
    subprocess.run(["git", "-C", str(DEST), "checkout", "--quiet", COMMIT], check=True)
    count = len(list((DEST / "corpus").glob("*.atf")))
    print(f"{count} tablets in {DEST / 'corpus'} (commit {COMMIT[:8]})")


if __name__ == "__main__":
    main()
