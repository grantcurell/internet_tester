**WELCOME TO GRANT'S SUPER AWESOME INTERNET MONITOR. IT IS AWESOME**

# Internet Outage Monitor — Easy Guide

**Does your internet keep cutting out?** This little app watches your internet 24/7, makes a **loud noise** when it drops, and saves **proof with exact dates and times** — so you can show Spectrum (or any ISP) that the problem is real.

No coding. No Terminal commands required. Just double-click and press **Start**.

---

## What you need

- A **Mac** (macOS 11 or newer)
- Your **internet** (to download this folder — after that, the app catches when it goes away)
- About **2 minutes** to set up

---

## Where is the app?

The app is **`Internet Monitor.app`** — it lives in the **same folder as this README**, at the top level of the project.

**If you're browsing on GitHub:** you'll see a folder named `Internet Monitor.app` (GitHub shows it as a folder, not a Mac app icon). That's normal. You need to **download the whole project to your Mac first**:

1. On [github.com/grantcurell/internet_tester](https://github.com/grantcurell/internet_tester), click the green **Code** button
2. Click **Download ZIP**
3. Unzip the file (double-click it)
4. Open the unzipped folder in **Finder**
5. You should see **`Internet Monitor.app`** with a normal Mac application icon — double-click that

**If you already have the folder on your Mac:** open it in Finder. `Internet Monitor.app` sits right next to `README.md`, `internet_monitor.py`, and the other files.

---

## Step 1: Open the app

**First time only:** The app sets itself up automatically (finds Python, installs anything missing). This takes a few seconds.

1. **Double-click** **`Internet Monitor.app`** (see [Where is the app?](#where-is-the-app) above if you can't find it).

   **Nothing happens when you double-click?** Try these in order:
   - **Right-click** `Internet Monitor.app` → **Open** → click **Open** (required the first time after downloading from the internet)
   - Or double-click **`Open Internet Monitor.command`** instead (same folder — Terminal will flash briefly, then the app window opens)

2. If macOS says *"Internet Monitor can't be opened because it is from an unidentified developer"*:
   - Open **System Settings** (or System Preferences)
   - Go to **Privacy & Security**
   - Scroll down — you should see a message about **Internet Monitor** being blocked
   - Click **Open Anyway**
   - Try double-clicking the app again

3. A window should open that says **"Internet Outage Monitor"** at the top.

**That's it — you're in the app.**

---

## Step 2: Start monitoring

1. Click the big green button: **▶ START MONITORING**
2. Click **OK** on the popup that says *"You're all set!"*
3. The top of the window should turn green and say **"Monitoring — Internet OK"**

You can **minimize** the window or leave it open — monitoring keeps running either way.

---

## Step 3 (recommended): Start automatically when you turn on your Mac

So you don't have to remember to open the app every day:

1. In the same window, find the checkbox:  
   **☑ Start automatically when I log in to my Mac**
2. **Check the box**
3. Click **OK** on the popup

From now on, monitoring starts when you log in. You only need to set this once.

---

## What happens when the internet drops?

You'll know immediately:

- 🔊 **A loud sound** plays (three beeps)
- 🔔 A **notification** pops up on your Mac
- 🚨 The app window turns **red** and says **"INTERNET IS OUT"**
- 📝 **Proof is saved automatically** with the exact date and time

When the internet comes back, the app logs that too (and plays one beep).

---

## Where is the proof saved?

Click the button **📁 Open Proof Logs** in the app.

A Finder window opens to:

```
Your Home Folder → InternetTester → logs
```

Important files:

| File | What it is |
|------|------------|
| `internet_monitor.log` | Master record of everything (send this to Spectrum if they ask for raw data) |
| `internet_monitor_YYYY-MM-DD.log` | Same info, one file per day |

**Do not delete these files** while you're still having internet problems — they're your evidence.

---

## How to send a report to Spectrum

1. Open **Internet Monitor.app**
2. Click **📋 View Outage Report**
3. Click **Copy to Clipboard**
4. Open your email to Spectrum support
5. **Paste** (Command + V) into the email

The report lists each outage in plain English:

- When it went out  
- When it came back  
- How long it lasted  

---

## Tips so nothing gets missed

| Do this | Why |
|---------|-----|
| **Keep your Mac plugged in** | So the battery doesn't die overnight |
| **Don't let the Mac sleep for days** | In **System Settings → Battery** (or Energy Saver), turn off aggressive sleep while you're collecting proof — or leave the lid open / screen on |
| **Leave the app running** | Or turn on auto-start (Step 3) |
| **Allow notifications** | When macOS asks, click **Allow** — so you see alerts |

---

## How to stop monitoring

1. Open **Internet Monitor.app**
2. Click **⏹ STOP MONITORING**
3. Click **Yes** to confirm

---

## Troubleshooting (simple fixes)

### "Setup needed" alert when opening the app

- The app couldn't find a working Python. Open **Terminal**, type `xcode-select --install`, press Enter, and follow the prompts.
- Then double-click **Internet Monitor.app** again.
- Details are in **~/InternetTester/logs/setup.log** if someone technical is helping you.

### "Nothing happens" when I double-click

- **Right-click** `Internet Monitor.app` → **Open** → **Open** (most common fix after downloading from GitHub)
- Or use **`Open Internet Monitor.command`** in the same folder instead
- Make sure you downloaded the **whole folder**, not just individual files
- Check **~/InternetTester/logs/gui_launch.log** if someone technical is helping

### "The app won't open" or opens then closes immediately

- Right-click **Internet Monitor.app** → **Open** → **Open** again (this bypasses the security warning once).
- Or use **System Settings → Privacy & Security → Open Anyway**.
- Leave the **Internet Tester** folder in one place — don't move only the `.app` without the rest of the files.

### "I don't hear a sound"

- Turn up your **Mac's volume**
- Check **System Settings → Notifications** — make sure notifications are allowed for your Mac in general

### "It says Not monitoring yet" but I thought I started it

- Click **▶ START MONITORING** again
- If it still fails, restart your Mac and try once more

### "No outages in the report but my internet definitely dropped"

- Monitoring might not have been running at that moment — check that the green **Monitoring** status was on
- The Mac might have been **asleep** — keep it awake (see Tips above)

### "I want to uninstall / turn off auto-start"

1. Open the app  
2. **Uncheck** "Start automatically when I log in to my Mac"  
3. Click **⏹ STOP MONITORING**

---

## What's in this folder? (you can ignore most of it)

| Name | You need to touch it? |
|------|------------------------|
| **Internet Monitor.app** | ✅ **Yes — double-click this to open the app** |
| **Open Internet Monitor.command** | ✅ **Use this if the .app does nothing** |
| README.md | Optional — this guide |
| Everything else | ❌ No — the app uses these automatically |

---

## Quick recap (cheat sheet)

1. **Double-click** `Internet Monitor.app`
2. Click **START MONITORING**
3. Check **Start automatically when I log in** (recommended)
4. When internet drops → **sound + logs**
5. Click **View Outage Report** → **Copy to Clipboard** → email Spectrum

---

## Questions?

If something in this guide doesn't match what you see on screen, note exactly what the window says and ask the person who set this up for you — the app window is designed to be self-explanatory: green = good, red = outage, big buttons = start and stop.

**Good luck getting your internet fixed.**
