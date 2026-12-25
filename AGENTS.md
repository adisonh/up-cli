This is a Blood package (`package.blood` + `.blood` files).
Run `blood guide` for syntax/laws, `blood guide std` for typed stdlib signatures, and `blood guide list` for all topics.
Run `blood check` and `blood test` after edits (both auto-sync disk).

Source is in `src`, grouped into `detect`, `setup` and `run`; every file shares the namespace `up`. Tests are in `tests`.
After changing behavior, also build `./up` and run `tests/e2e.sh`, `python3 tests/terminal.py` and `tests/install.sh` (see README).
