# Installation

TEscope is distributed in two forms. Pick one:

| you want | use | needs |
|---|---|---|
| the desktop application (GUI) | a **packaged build** from the [Releases page](https://github.com/rna-current/tescope-public/releases) | nothing else — no Python, conda, samtools or bedtools |
| the command line, scripting, HPC, or BAM input on Linux/macOS | the **Python wheel** from the same release | Python 3.10–3.13 ([why](#python-version)) |

All packaged builds are **unsigned** (see the security prompts below).
Each release lists what was validated and how; read its notes before
relying on a platform.

## 1. Download and verify

On the release page, download the file for your system **and** its
`.sha256` companion (or the single `SHA256SUMS` file):

| system | file |
|---|---|
| Windows 10/11, x86-64 — installer | `TEscope-<version>-setup.exe` |
| Windows 10/11, x86-64 — no installation | `TEscope-<version>-windows-x86_64-portable.zip` |
| macOS, Apple silicon (arm64) | `TEscope-<version>-macos-arm64.zip` |
| Linux x86-64, glibc ≥ 2.39 (Ubuntu 24.04+, RHEL/Rocky 10+, Fedora 40+) | `TEscope-<version>-linux-x86_64.tar.gz` |
| any system with Python 3.10–3.13 | `tescope-<version>-py3-none-any.whl` |
| offline test data + expected results | `tescope-acceptance-pack-<version>.tar.gz` |

Check the download before running it. The printed value must equal the
one in the `.sha256` file (or the matching line of `SHA256SUMS`).

**Windows (PowerShell):**

```powershell
Get-FileHash .\TEscope-<version>-windows-x86_64-portable.zip -Algorithm SHA256
Get-Content  .\TEscope-<version>-windows-x86_64-portable.zip.sha256
```

**macOS:**

```bash
shasum -a 256 -c TEscope-<version>-macos-arm64.zip.sha256
```

**Linux:**

```bash
sha256sum -c TEscope-<version>-linux-x86_64.tar.gz.sha256
```

## 2. Install and start

### Windows

*Portable zip* — right-click the zip ▸ **Extract All…**, open the
extracted `TEscope` folder and double-click **TEscope.exe**. Keep the
folder together (the `.exe` needs the `_internal` folder next to it).

*Installer* — run `TEscope-<version>-setup.exe`. It installs for the
current user only (no administrator rights) and adds a Start-menu entry;
uninstall from *Settings ▸ Apps*.

**Security prompt.** Because the build is unsigned, Microsoft Defender
SmartScreen shows "Windows protected your PC". After you have verified
the checksum, choose **More info ▸ Run anyway**. Whether to do so is
your (or your IT department's) decision; TEscope does not ask for and
does not need administrator rights.

### macOS (Apple silicon)

Unzip and move **TEscope.app** to *Applications*. The app is ad-hoc
signed and **not notarized**: the first time, right-click (or
Control-click) the app ▸ **Open** ▸ **Open**. Intel Macs are not
supported by the packaged build — use the wheel.

### Linux

```bash
tar xzf TEscope-<version>-linux-x86_64.tar.gz
./TEscope/TEscope
```

The bundle needs glibc ≥ 2.39 (`ldd --version`). On older systems
(Ubuntu 22.04, RHEL/Rocky 9, …) use the wheel instead. Minimal servers
may lack the Qt X11 libraries; see *Platform notes*.

### Python wheel (any system; required for the command line)

TEscope is **not on PyPI**; install the wheel file from the release:

```bash
pip install "tescope-<version>-py3-none-any.whl"          # core + CLI
pip install "tescope-<version>-py3-none-any.whl[gui]"     # + desktop GUI (PySide6)
pip install "tescope-<version>-py3-none-any.whl[bam]"     # + BAM/CRAM coverage (Linux/macOS)
tescope --version
tescope gui            # starts the same application as the packaged build
```

`pipx install <wheel>` or `uv tool install <wheel>` give an isolated
installation (recommended on shared machines / HPC).

## 3. Check the installation (optional, offline)

*Packaged app:* **Help ▸ About** shows the version.

*Self-test* (writes a PNG, SVG and PDF and checks the certificate
sources; add `--network` to also contact the reference server):

```bash
tescope self-test selftest-out            # wheel
./TEscope/TEscope --self-test selftest-out   # packaged app (Linux; TEscope.exe on Windows)
```

*Acceptance pack* (synthetic data, needs the wheel): unpack
`tescope-acceptance-pack-<version>.tar.gz` and run `python verify.py`
inside it — every result table must match its recorded checksum. The
pack's `QUICKSTART.md` shows the same example in the GUI.

## 4. Get a reference annotation (once per assembly)

TEscope needs the RepeatMasker annotation of your assembly. It is
downloaded from UCSC and cached; nothing else is ever downloaded, and
your own data never leave the machine.

- **GUI:** choose the assembly under *Reference genome* and press
  **Download annotation** (hg38: about 180 MB, a few minutes, then
  several minutes of indexing).
- **CLI:** `tescope reference fetch hg38`

**If the download fails** (offline machine, proxy, certificate error),
install the same file by hand — this is fully supported and recorded in
the provenance with the file's MD5:

1. Download `https://hgdownload.soe.ucsc.edu/goldenPath/<assembly>/bigZips/<assembly>.fa.out.gz`
   with a web browser (for example `…/hg38/bigZips/hg38.fa.out.gz`).
2. GUI: **Import custom…** ▸ select the file ▸ enter the assembly name
   (for example `hg38`).
   CLI: `tescope reference add --assembly hg38 --repeatmasker hg38.fa.out.gz`

Any other assembly works the same way with its own RepeatMasker `.out`
file. See [reference data](reference-data.md) for details, and
[troubleshooting](troubleshooting.md) for certificate errors.

Next: the [quick start](quickstart.md).

## Platform notes

| | bigWig | bedGraph/BED/peaks | BAM/CRAM | GUI |
|---|---|---|---|---|
| Linux | yes | yes | yes (wheel with `[bam]`) | packaged build or wheel `[gui]` |
| macOS | yes | yes | yes (wheel with `[bam]`) | packaged build (arm64) or wheel `[gui]` |
| Windows | yes | yes | **no** (pysam has no Windows wheels) | packaged build or wheel `[gui]` |

- The command line needs no display server: `tescope run` works on
  headless HPC nodes.
- Linux GUI on minimal servers: if Qt reports "Could not load the Qt
  platform plugin xcb" with the *wheel* installation, install
  (Debian/Ubuntu) `libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4
  libxcb-keysyms1 libxcb-image0 libxcb-render-util0 libegl1` (RPM:
  `xcb-util-cursor xcb-util-wm xcb-util-keysyms xcb-util-image
  xcb-util-renderutil libxkbcommon-x11`). The packaged bundle carries
  these libraries.
- Set `TESCOPE_CACHE_DIR` to a shared/scratch location if your home
  quota is small; annotation caches are ~100–800 MB per assembly.

## Python version

The wheel and the source checkout support **CPython 3.10, 3.11, 3.12 and
3.13**, for both the command line and the GUI. The limit comes from a core
dependency, not the GUI: `pybigtools` (bigWig reading) publishes wheels only
up to Python 3.13, and on newer interpreters its source build fails. An
installer on Python 3.14 or later therefore stops with a message such as
`requires a different Python: 3.14.5 not in '<3.14,>=3.10'` (pip) or
`incompatible with the project's Python requirement: >=3.10, <3.14` (uv),
instead of attempting that build.

The source checkout pins **Python 3.12** in `.python-version`; this is the
version validated on Linux, Windows and macOS. `uv sync` uses it
automatically (and downloads it if needed), whatever newer Python is
installed system-wide. To use another supported version, pass it
explicitly, for example `uv sync --python 3.11 …` or `UV_PYTHON=3.13`.
With pip, create the virtual environment from a supported interpreter,
for example `python3.12 -m venv .venv`.

The `bam` extra (pysam) is for Linux and macOS only; Windows has no pysam
wheels, and the extra installs nothing there.

## For developers (source checkout)

```bash
git clone https://github.com/rna-current/tescope-public
cd tescope-public
# Linux / macOS (GUI + BAM support); uses Python 3.12 from .python-version
uv sync --frozen --extra gui --extra bam
# Windows (no BAM support on Windows)
uv sync --frozen --extra gui
# command line only, any OS
uv sync --frozen

uv run pytest                      # run the test suite
uv run tescope --help
uv run python -m tescope.gui.app   # start the GUI from the checkout
```
