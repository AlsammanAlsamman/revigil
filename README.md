<p align="center"><img src="src/revigil/assets/icon-256.png" width="128" alt="Revigil"></p>

<h1 align="center">Revigil</h1>
<p align="center"><b>Keep watch over your peer reviews.</b><br>
Review mail and deadlines, Web of Science credit, data-integrity and reference checks,<br>
and AI that runs on your own computer, so no manuscript is ever sent to a cloud service.</p>

---

## Why Revigil exists

Peer review is going through its hardest years. Generative AI has made it cheap to write a manuscript, so journals receive more submissions than ever. Some of them are careless, some are padded, and some contain data that were never measured. The same reviewers who used to receive a few invitations a month now receive a steady stream, with shorter deadlines and more reminders.

It is tempting to answer this wave with more AI: upload the manuscript to a chatbot and let it write the report. That is the wrong answer. It breaks the confidentiality the authors trusted us with, and most journals forbid it. It also hands over the one thing that makes review worth anything: a person who understands the work and is accountable for the judgement. **If we turn our backs on review and leave it to AI, we will no longer be able to tell good science from bad, and nobody will be there to fix it.**

I learned reviewing from people who did it with a pen. They read every table, recomputed what looked odd, looked up the references they did not know, and wrote their comments in the margin. That habit, checking everything yourself, is still the core of good review. What has changed is the volume and the tricks. Reviewers now need to be organised, and they need tools that help them see more without thinking less.

Revigil is built for that:

- **Organised.** Every invitation, reminder, receipt and decision from your mailboxes is gathered into one row per manuscript, with deadlines, rounds and what you still owe. Finished reviews are credited to your Web of Science profile.
- **In control.** Mechanical checks a careful reviewer would do by hand are run in seconds: P values recomputed from test statistics, confidence intervals and percentages checked, GRIM and digit tests, duplicated and cloned images, every reference looked up for existence and retraction. Each one points you at a place to look. None of them gives a verdict.
- **Confidential.** The AI in Revigil is a local, openly published model running on your computer. It reads the manuscript, points out where the abstract and the results disagree, where a claim has no data behind it, and where a citation does not fit. The text never leaves your machine. You still read the paper and write the review.

The aim is a reviewer community that is better prepared, not one that has been replaced.

## The reviewer agreement

On first start, Revigil shows an [agreement](src/revigil/data/AGREEMENT.md) that must be accepted before it does anything. In short:

1. A manuscript under review is confidential.
2. **Most journals and funders forbid uploading a manuscript, or any part of it, to closed cloud AI services** such as ChatGPT, Claude, Gemini or Copilot. This includes Elsevier, the ICMJE recommendations, the US NIH (NOT-OD-23-149) and the *Science* journals. Some forbid any AI assistance at all.
3. **The reviewer is responsible** for following each journal's policy. Revigil cannot know it.
4. Revigil's AI is **local by default**. Cloud AI is off. It can be switched on only with a separate confirmation, and Revigil then asks again for every article.
5. All checks are signals, not verdicts. The review is yours.

## Local AI: open models, chosen by benchmark

Revigil uses [Ollama](https://ollama.com) to run open-weight models on your computer. After you accept the agreement, it offers to install Ollama (if needed) and download the recommended model. You can switch to any other model in **Settings → Local AI**.

We tested light models (downloads under 8 GB) on Revigil's own tasks, not on generic leaderboards. Two invented manuscripts were used. One has planted problems: P values, follow-up times and subgroup results that differ between abstract and results, an overclaimed dose-response, and a causal claim from observational data. The other is clean, to catch models that flag everything. There are also 8 sentence/reference pairs with known answers. Ties within 3 points go to the smaller download, because it runs on more reviewers' computers.

| Model | Download | Score | Overview | Consistency (planted found / false alarms on clean) | Claims | Citations | Valid JSON | Speed |
|---|---|---|---|---|---|---|---|---|
| qwen3.5:4b | 3.3 GB | **100.0** | 1.00 | 4/4 / 0 | 1.00 | 1.00 | 100% | 86.5 tok/s |
| qwen3.5:9b | 6.6 GB | **91.2** | 1.00 | 4/4 / 2 | 1.00 | 1.00 | 100% | 53.2 tok/s |
| gemma4:e4b | 6.6 GB | **91.2** | 1.00 | 4/4 / 3 | 1.00 | 1.00 | 100% | 170.7 tok/s |
| gemma3:4b | 3.4 GB | **66.7** | 1.00 | 3/4 / 3 | 0.40 | 1.00 | 100% | 97.3 tok/s |
| granite4:3b | 2.1 GB | **62.7** | 1.00 | 3/4 / 2 | 0.60 | 0.50 | 100% | 117.6 tok/s |
| llama3.2:3b | 2.0 GB | **59.2** | 1.00 | 4/4 / 7 | 0.60 | 0.00 | 100% | 129.5 tok/s |
| phi4-mini | 2.5 GB | **45.5** | 1.00 | 0/4 / 4 | 0.60 | 0.62 | 100% | 105.1 tok/s |

Run on 2 December 2026 on one NVIDIA RTX 4000 Ada (20 GB); speeds on a laptop CPU are several times lower. **Qwen 3.5 4B is the default**: it found all four planted mismatches, raised no false alarms on the clean manuscript, and is a 3.3 GB download that fits in 8 GB of memory. Gemma 4 E4B and Qwen 3.5 9B are good alternatives if you have more memory. A perfect score means this small benchmark can no longer tell the best models apart. It shows a model can do Revigil's tasks; it does not prove it will catch everything in a real manuscript.


Re-run it on your own machine with `python benchmarks/run.py`; details are in [benchmarks/](benchmarks/).

## What Revigil does

| | |
|---|---|
| **Dashboard** | Articles reviewed, rounds, points raised, recommendations, deadlines, how many of your earlier comments the authors followed, and how your reviewing improved over time. |
| **Mail watcher** | Reads one or more mailboxes over IMAP, read only, every 10 minutes. Recognises invitations, reminders, receipts, decisions and cancellations, groups them by manuscript, and notifies you. |
| **Web of Science** | When the editor's final decision arrives, forwards the journal's "thank you for your review" e-mail to `reviews@webofscience.com` (after a click, or automatically) so the review is credited to your profile. |
| **Intake** | From an invitation to a review folder in three clicks: open the e-mail, create the folder, drop the files in, and Revigil extracts text, tables and figures and checks figure resolution. |
| **Data-integrity screen** | Recomputes P from t/F/χ²/r/z (statcheck-style), P from OR/HR with 95% CI, CI symmetry on the log scale, `a/b (c%)`, GRIM, last-digit uniformity, repeated values, duplicated rows in supplementary tables, and duplicated, rotated, cropped or cloned images. |
| **Reference check** | Every reference is looked up in Crossref: does it exist, do year, first author and DOI agree, is it retracted or under an expression of concern, and where in the text is it cited. |
| **Author background** | OpenAlex profiles of the authors: works, citations, h-index, retractions, self-citation share, and papers co-authored with you (conflict of interest). |
| **Local AI reading** | Abstract against results, support for each main claim, and citations that do not fit the sentence. All on your computer. |

## Install

### Windows program

Download `Revigil-<version>-windows.zip` from [Releases](https://github.com/AlsammanAlsamman/revigil/releases), unzip it anywhere, and run `Revigil.exe`. A green **R** appears in the notification area and the dashboard opens. To get Start menu, Desktop and sign-in shortcuts, run once in that folder:

```
revigil-cli install-shortcuts
```

`revigil-cli.exe` is the same program with a console, for the [command line](#command-line).

### With pip (Windows, macOS, Linux)

```
pip install "revigil[all]"
revigil
```

`[all]` adds the tray icon (`pystray`) and the crop/clone image checks (`opencv-python-headless`). A plain `pip install revigil` runs the dashboard in your browser instead of the tray. On Windows, `revigil install-shortcuts` adds the shortcuts.

The local AI needs [Ollama](https://ollama.com/download). Revigil installs it for you on Windows (through `winget`) when you agree. On macOS and Linux, install it from the website first.

## Where things are kept

| What | Where |
|---|---|
| Your **workspace**: `articles/<id>/round-N/` with manuscripts, prepared text, checks and your review | `Documents/Revigil` by default. Change it in Settings, with `--workspace`, or with `REVIGIL_WORKSPACE`. **Keep it out of any public repository.** |
| Settings, mail log, lookup cache, `revigil.log` | `%LOCALAPPDATA%\Revigil` (Windows), `~/Library/Application Support/Revigil` (macOS), `~/.local/share/Revigil` (Linux) |
| Mailbox passwords | The operating system's credential store (Windows Credential Manager, macOS Keychain, Secret Service), never a file |
| Local models | Ollama's own model folder |

### What leaves your computer

- **Nothing from a manuscript, ever**, unless you switch on cloud AI and confirm it for a specific article.
- **Reference text and author names** go to Crossref and OpenAlex (public bibliographic databases), only when you run those checks.
- **E-mail:** Revigil reads your mailboxes, and it sends mail only to forward a receipt to Web of Science or to alert addresses you added.

## Command line

```
revigil                          tray icon + dashboard (http://127.0.0.1:4310)
revigil serve [--port N]         dashboard server and mail watcher, no tray
revigil prepare <id> [--round N] move downloaded files into the round folder and extract them
revigil check <id> [integrity|references|authors|ai|all]
revigil ai status | models | pull [MODEL] | install
revigil demo <folder>            invented data to try Revigil:  revigil --workspace <folder> serve --no-watch
revigil install-shortcuts        Windows Start menu, Desktop and sign-in shortcuts
```

## Works with ReviewerManager

Revigil started as the dashboard of ReviewerManager, a folder layout and a set of reviewing skills that improve after every article. Point Revigil's workspace at a ReviewerManager folder and the **Skill growth** tab shows how its reviewer checklist (`.claude/skills/peer-review/lessons.md`) improved after each article.

## Development

```
git clone https://github.com/AlsammanAlsamman/revigil
cd revigil
pip install -e ".[all,dev]"
pytest
python benchmarks/run.py           # local model benchmark (needs Ollama and the models)
python packaging/make_icons.py     # rebuild the icons from packaging/icon-source.jpg
pyinstaller packaging/revigil.spec # build dist/Revigil/Revigil.exe
```

A release is a tag `v<version>`: GitHub Actions builds the wheel, publishes it to PyPI (trusted publishing) and attaches the Windows program to the release.

## License

MIT. See [LICENSE](LICENSE). Model licences are their makers' (Apache-2.0, MIT, Gemma terms, Llama community license). Revigil only downloads a model when you choose it.
