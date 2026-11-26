# Coach PDF importer

Turns the three-day THRV coach PDF into three openGym routines, with the PDF's YouTube demo links
on the exercises. It writes through a scoped API token (docs/API_TOKENS.md) and never replaces
routines it did not make.

## Set up

```bash
python3 -m venv ~/.local/share/opengym-plan-venv
~/.local/share/opengym-plan-venv/bin/pip install pymupdf==1.26.5

mkdir -p -m 700 ~/.config/opengym-plan
echo 'https://gym.example.com' > ~/.config/opengym-plan/url      # or set OPENGYM_URL
```

The address must be `https://` (plain `http://` is accepted for `localhost` only), and the
importer does not follow redirects, so the token only ever goes to that address.

Then, in openGym: open the profile once so it has synced, make a token under
**Settings → API tokens** with **Plans & routines → Change directly**, and store it:

```bash
~/.local/share/opengym-plan-venv/bin/python scripts/coach-plan/import.py login   # asks for the token
```

It is saved in `~/.config/opengym-plan/token`, readable by you only.

## Use

```bash
import.py preview plan.pdf --counts                 # totals only
import.py preview plan.pdf                          # everything it read
import.py push plan.pdf --label 'Block 1 Week 1'
```

The label identifies the routines. Importing the same block and week again, under the same label,
adds nothing twice; it only adds demo links that are missing. A different label makes three new
routines. A file named like `... week 1 block 1 ....pdf` supplies the label itself; a renamed
attachment needs `--label`.

Exit with an error and no write: an unknown page layout, a profile that never synced, or a token
without the right scope.

## Check

```bash
~/.local/share/opengym-plan-venv/bin/python scripts/coach-plan/test_import.py
```

Made-up data only. Never commit a coach PDF or a token.
