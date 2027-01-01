<p align="center">
  <img src="icon.svg" width="76" alt="">
</p>

<h1 align="center">GlassTodo for Linux</h1>

<p align="center">
  <strong>Offline Markdown todo list for the Linux desktop</strong><br>
  Pin today’s tasks to your GNOME desktop, plan the week on a calendar and get reminders on the hour.
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong> · <a href="#quick-start">Quick start</a> · <a href="#using-glasstodo">Controls</a> · <a href="#desktop-reminders">Reminders</a> · <a href="#your-data">Markdown files</a>
</p>

<p align="center">
  <img src="docs/daily-en.png" width="31%" align="top" alt="Daily list with a pinned task, priority dots and a completed task">
  <img src="docs/weekly-en.png" width="31%" align="top" alt="Week view with Wednesday selected">
  <img src="docs/monthly-en.png" width="31%" align="top" alt="Month view with dots under dates that have tasks">
</p>

**Schedule a task in Month, review it in Week and check it off in Today.** GlassTodo keeps one checklist per date. Edit a task in any view and the other two reflect the change.

- **Keep tasks in sight.** Drag the transparent desktop widget where you’d put a sticky note. Lock its size and position with the title-bar pin, then press `Ctrl + Alt + G` to hide or show it.
- **Decide what comes first.** Red, yellow and green mark high, medium and low priorities. Pin an individual task to the top. Completed items move to the bottom.
- **Get desktop reminders.** Enable notifications for tasks scheduled on the hour. A second reminder arrives ten minutes later if the task is still open.
- **Work offline.** Each day’s tasks live in a [local Markdown file](#your-data) you can open in a text editor. No account is required.

**Switch languages** in **··· → Language / 语言**, or right-click the title bar. Choose **System default**, **简体中文** or **English**. GlassTodo follows your system language preferences by default and falls back to English. Your choice applies immediately, persists across restarts and also controls desktop reminders. Task text and Markdown files stay unchanged.

## Quick start

Tested on **Ubuntu 24.04 with GNOME on X11**. GlassTodo uses PyQt5 and the system Python 3.10 or later. Run `echo "$XDG_SESSION_TYPE"` to check your session. Desktop placement and global shortcuts are unverified on Wayland.

### 1. Install dependencies on Ubuntu

```bash
sudo apt update
sudo apt install git python3 python3-pyqt5 python3-pyqt5.qtsvg python3-pil \
  python3-gi gir1.2-gtk-3.0 gir1.2-wnck-3.0 libkeybinder-3.0-0 \
  gsettings-desktop-schemas fonts-noto-cjk
```

### 2. Run the app

```bash
git clone https://github.com/qyhq666/GlassTodo-Linux.git
cd GlassTodo-Linux
./run.sh
```

If you downloaded a ZIP, extract it and run `chmod +x run.sh install.py` in the project directory before starting the app.

**Try all three views.** In **Today**, type “Water the plants” in the bottom field and press **Enter**. Switch to **Week** and check it off. Open **Month** on the same date and you’ll see the completed task at the bottom. Running `./run.sh` again brings the existing window back.

### 3. Add a launcher and reminders (optional)

Open another terminal in the project directory and run the following as your desktop user **without sudo**.

```bash
./install.py --reminders
```

For the application menu entry alone, run `./install.py`. Run it again after upgrading to refresh an older launcher. The GNOME app menu uses your desktop language, so look for **GlassTodo** or **玻璃代办**, or search for `todo`. Keep the checkout in place because the launcher and user-level systemd service refer to it.

## Using GlassTodo

| What you want to do | How to do it |
| --- | --- |
| Pick a day | Choose **Today**, **Week** or **Month**. Switching views keeps the selected date. A dot marks a day with tasks. Click **Today** next to the date to return to the current day. |
| Schedule a task | Click **Time** and pick a whole hour, or choose **No time** for no reminder. Press Enter or click **+** to save. |
| Prioritize | Red means high, yellow is the default and green means low. Pin a task to move it above other unfinished tasks. Within a priority, scheduled tasks appear first in time order. |
| Finish or edit | Click a circle to move a completed task to the bottom. Click the text to edit, then press Enter to save or Esc to cancel. |
| Undo a deletion | Click **Undo** within five seconds of deleting a task. |
| Show or hide | Press **Ctrl + Alt + G**. If it is taken, the app tries **Ctrl + Alt + Y**. Right-click the title bar to check the active shortcut. |
| Position the widget | Drag the title bar to move the note or drag the top and bottom edges to resize it. The title-bar pin locks the position and size across views. Scroll to see more. |
| Keep it above windows | Right-click the title bar and choose **Always on top**. Adjust **Background transparency** in the same menu. |

Drafts stay in memory by date while the app is running. Save them before quitting. If another program changes a task you are editing, reload when prompted. You can save a conflicting edit as a new task or press Esc to discard it.

## Desktop reminders

A task set for 14:00 triggers a desktop notification at 14:00 and one more at 14:10 if it is still unfinished. The second check also runs if you missed the first. Completed, deleted and unscheduled tasks are skipped.

Once enabled, the timer runs even when you close the widget. You must be logged in and the computer must be awake. If notifications are missing, try **··· → Preview desktop reminder**, check Do Not Disturb and inspect the timer.

```bash
# Check the next run
systemctl --user list-timers glasstodo-reminder.timer

# Disable reminders
systemctl --user disable --now glasstodo-reminder.timer

# Enable them again
systemctl --user enable --now glasstodo-reminder.timer
```

## Your data

GlassTodo stores each day’s Markdown checklist in `data/daily/YYYY-MM-DD.md` inside the checkout. Unfinished tasks stay on their original date. You can read and edit the files offline with any text editor.

```markdown
- [ ] Water the plants
- [ ] Review the design <!-- 玻璃代办 10:00 红 置顶 -->
- [x] Morning walk <!-- 玻璃代办 08:00 绿 -->
```

The first line is an unscheduled task with the default priority. The second is pinned (`置顶`) and marked high priority (`红`) for 10:00. The last is a completed low-priority task (`绿`). Keep the Chinese text inside the comments intact so GlassTodo can read the metadata.

- Back up the entire `data/` directory outside the checkout before updating or removing it. Git ignores this directory, including settings and local backups.
- After editing a file manually, choose **··· → Reload tasks**. Use UTF-8 with one Markdown checkbox per line.
- The widget reads the GNOME wallpaper locally to render its glass effect. If it cannot read the image, it uses a translucent background.

## Updating and testing

For a Git checkout, save drafts, close the app and back up `data/` before updating.

```bash
git pull --ff-only
./run.sh
```

Run the test suite with temporary data and Qt’s offscreen platform.

```bash
/usr/bin/python3 -B -m unittest discover -s tests -v
```
