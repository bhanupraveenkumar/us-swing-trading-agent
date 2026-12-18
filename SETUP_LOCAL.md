# Run the agent on your own computer

Paper trading only. Your Alpaca paper keys stay on your machine, in
environment variables. **Never paste your keys into chat, email, or any
file in this folder.**

## Easiest path on Windows

1. Install Python 3.10+ from python.org if needed (tick
   "Add python.exe to PATH" during install).
2. Unzip the package.
3. Double-click **`START_HERE_WINDOWS.bat`**.
4. Paste your paper Key ID, then your paper Secret Key (hidden as
   you type/paste). The script runs the connection check and a dry
   run — no orders — then clears the keys from the session.
5. When you're ready for paper orders, open PowerShell in the folder
   and run `.\START_HERE_WINDOWS.ps1 -ExecutePaper`. It asks you to
   type `PAPER` before placing anything.

The manual steps below do the same thing by hand on any system.

## 1. What you need

- Python 3.10 or newer. Check with `python3 --version`
  (on Windows, `py --version`). If missing, install from python.org.
- Your Alpaca **paper** account (already created).
- No extra packages: the agent uses only the Python standard library.

## 2. Get your paper API keys

1. Log in at Alpaca and switch to your **Paper Trading** account
   (top-left account selector — make sure it says Paper, not Live).
2. Open the **API Keys** panel and generate a new key pair.
3. Copy the Key ID and Secret Key somewhere private. The secret is
   shown only once. If you lose it, generate a new pair.

## 3. Unzip and open a terminal in the folder

Unzip `us-swing-trading-agent.zip`, then open a terminal inside the
unzipped folder (the one containing `runner.py`).

## 4. Set your keys for this terminal session

**Windows (PowerShell):**

```powershell
$env:ALPACA_API_KEY = "paste-your-paper-key-id"
$env:ALPACA_SECRET_KEY = "paste-your-paper-secret-key"
```

**macOS / Linux:**

```bash
export ALPACA_API_KEY="paste-your-paper-key-id"
export ALPACA_SECRET_KEY="paste-your-paper-secret-key"
```

These last only for that terminal window. That is deliberate: closing
the terminal forgets them.

## 5. Verify the connection (no orders)

```bash
python3 runner.py --check
```

Windows: use `py runner.py --check` if `python3` is not recognised.

You should see your paper equity (around $100,000 simulated) and
whether the US market is open. If you get a 401 error, the keys are
probably live keys, copied incompletely, or from the wrong account.

## 6. Dry run (still no orders)

```bash
python3 runner.py
```

This fetches daily bars for SPY, QQQ, DIA, IWM, evaluates the
strategy, and prints what it *would* do. Send Muse this output if
you want a second pair of eyes — it contains no keys.

## 7. Paper execution (only when you're ready)

Two switches are required, on purpose:

```bash
# macOS / Linux
export ALLOW_PAPER_ORDERS=true
python3 runner.py --execute-paper
```

```powershell
# Windows PowerShell
$env:ALLOW_PAPER_ORDERS = "true"
py runner.py --execute-paper
```

Entries are placed as bracket orders: a market buy with a stop-loss
and take-profit attached, good-till-cancelled, so the position stays
protected even if your computer is off afterwards.

## 8. When to run it

Once per US trading day (Mon–Fri), ideally ~30 minutes before the US
open so orders queue for the opening price:

- **India winter (US standard time):** about 7:30 PM IST
- **India summer (US daylight time):** about 6:30 PM IST

Running during US market hours also works; the agent ignores today's
half-formed daily bar. If you miss a day, nothing breaks — bracket
exits already placed keep working. Just run it the next day.

Later, you can automate the daily run with Windows Task Scheduler,
macOS launchd, or cron — ask Muse and it will write the exact setup
for your system. Note: scheduled runs need the keys available to the
scheduler, so only do that once you're comfortable with the manual flow.

## 9. Files the agent creates

- `journal.jsonl` — every signal, order, exit, and risk halt. This is
  the file to share with Muse for weekly reviews.
- `state.json` — peak equity, day-start equity, and open entries the
  agent placed. Don't edit by hand unless Muse tells you to.

## Safety recap

- The code can only talk to Alpaca's paper endpoint for trading.
- Long only, no leverage/shorting/options, max 0.5% risk per trade,
  daily loss halt at 1%, full kill switch at 5% drawdown.
- Backtest verdict (see BACKTEST.md): positive but weak — this is a
  learning test for 4–8 weeks, not an income system yet. No live
  money decisions until paper results and a fresh review say otherwise.
