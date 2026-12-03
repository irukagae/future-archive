# Future Archive

Future Archive turns app switches, typing activity, and idle time into transmissions from 21 years in the future. A burst of corrections in a coding app can trigger a forecast that you will open a browser. The archive verifies the forecast or records a timeline deviation. It counts keystrokes and their timing without storing typed characters.

## Run the forecast replay

From the repository root in PowerShell, use the project environment to run all five scenarios. For a fresh checkout, create the environment as described below. The replay feeds synthetic foreground samples to the same Observer used by the overlay. It needs only Python and runs without opening the overlay or starting desktop monitors.

```powershell
.\.venv\Scripts\python.exe -m src.replay
```

| Scenario | Browser switch after the correction burst | Expected verdict |
| --- | --- | --- |
| `on-time` | Switch at 30 seconds, return to the editor at 35 | Verified at 31 seconds. The return is recorded at 36 seconds. |
| `stay` | Stay in the editor | Timeline deviation on the first poll after 90 seconds |
| `late` | 90.5 seconds, before the next poll handles expiry | Timeline deviation exactly once |
| `quick-return` | Switch at 30 seconds, return half a second later | The brief visit produces no card. The forecast expires. |
| `verdict-priority` | A routine correction at 29 seconds, then a sustained switch at 30 | The verified forecast takes precedence over the routine card. |

Append a scenario name to replay it alone, for example `.\.venv\Scripts\python.exe -m src.replay quick-return`. Each line shows the simulated time, card heading, and observed behaviour. The console lists generated transmissions. The desktop manager uses the Observer’s priority and duration to decide which card occupies the screen.

The Observer accepts a foreground app once repeated readings span at least 600 ms. With the half-second polling interval, this usually means one second from the first reading. A return to the previous app or an unavailable reading cancels the candidate. Only accepted changes update visits and stability or resolve a forecast. The acceptance time counts toward the inclusive 90-second deadline.

## Run the Windows desktop overlay

Use 64-bit CPython 3.14 on Windows. For a new checkout, prepare the environment from the repository root. If the Python launcher cannot find 3.14, substitute the path to your installed Python 3.14 executable for `py -3.14` in the first command.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Start the app from PowerShell.

```powershell
.\.venv\Scripts\python.exe -m src.main
```

To try the live forecast, focus a scratch file in VS Code or PyCharm. After the app recognizes the editor, press Backspace six times within five seconds. When the forecast appears, briefly Alt-Tab to a browser and back. Then switch to Firefox, Chrome, or Edge again and leave it focused for two seconds, within the 90-second forecast window. The sustained visit earns the verdict. A fresh launch starts a new session and clears the 60-second forecast cooldown.

Daily mode detects idle after 60 seconds. Add `--demo` to use five seconds for idle demonstrations. Both modes use the same 90-second browser forecast. Press Ctrl+C in the launch terminal to quit.

## Desktop controls

Right-click **Future Archive** in the Windows notification area. Windows may place the icon under the hidden-icons arrow. If the notification area is unavailable, open the **Future Archive controls** button instead.

| Control | What it does |
| --- | --- |
| Preview transmission | Shows a sample forecast in the actual overlay, including while observation is paused. An important live transmission gets to finish first. |
| Corner and Display | Moves the current card and future cards. Choose a named display or follow the primary display. If the preferred display disconnects, cards use the primary until the preferred display returns. |
| Reading time | Sets the hold time to 75%, 100%, or 150% of the Observer’s duration. |
| Reduce motion | Shows the whole card immediately and skips the slide, fade, and forecast headline reveal. Verdict headlines always appear in full. |
| Pause or Resume observation | Stops the keyboard listener and polling, clears visible and queued cards, and freezes the forecast clock. Resume continues the same session with fresh sensor samples. |
| Quit Future Archive | Stops the monitor worker and keyboard listener and closes the application. |

Corner, display, reading time, and motion preferences are saved for your Windows account. The default is the top-right corner of the primary display. Cards stay click-through and leave keyboard focus in the underlying app.

## Run the checks

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
