# Installing Velora on a server: a guided course

This chapter teaches you to install, upgrade and repair Velora on a server you control. It does not only list commands. Each step says **what it does**, **why it is done**, and **how you can see that it worked**. Read Part 1 once. Part 17 is the current, complete existing-VPS runbook; earlier helper-based examples are background and must be read with the updated safety and release requirements.

**What you will be able to do after this chapter**

* Explain what the framework, an app and a company database are, and why they are installed in different ways.
* Install Velora and its apps on a new server, with or without a GitHub token.
* Upgrade a running server safely, and know how to go back if it goes wrong.
* Force a clean reinstall when the server is still running old code.
* Read the common error messages and fix them.
* Install and uninstall an app for **one company or for all companies** (Part 11).
* Follow every procedure with **complete, copy-and-paste commands** that need no setup first (Part 17).
* Tell **fresh, update, upgrade and force** apart, and know why `migrate` is not used on a server (Part 12).
* Download a **migration package** to set up a new company (Part 13), suggest its **web address** (Part 14), and give every company **working email with no SMTP setup** (Part 15).

The examples use the address `github.com/YOUR-USER/velora`. Replace `YOUR-USER` with your own GitHub name. Companies are written `COMP-001` and `COMP-002`.

---

## Part 1. How Velora is put together

### 1.1 Three layers

Think of a Velora server as three layers, from the bottom up.

```
  +------------------------------------------------------+
  |  3. DATA        one database per company              |  <- your invoices, patients, staff ...
  +------------------------------------------------------+
  |  2. APPS        velora_erp, velora_projectone,        |  <- the business features
  |                 velora_admin, velora_governance,      |
  |                 energyone, carematrix, pmsone         |
  +------------------------------------------------------+
  |  1. FRAMEWORK   velora (the engine and the Desk)      |  <- the web interface and the rules
  +------------------------------------------------------+
```

* The **framework** is the engine. It also contains the **Desk**, the web interface you sign in to.
* An **app** is a set of business features that runs on the framework. `velora_erp` is the accounting and finance app. `carematrix` is the hospital app.
* **Data** is kept apart from the code. Each company has its own database. This is why you can replace the code without losing your data.

> **Why this matters:** Installing code and changing data are two different jobs, done by two different commands. Almost every installation problem comes from forgetting that. The next section shows the two jobs.

### 1.2 The three jobs of an installation

| Job | Command | What changes | Touches data? |
|---|---|---|---|
| 1. **Put the code on the server** | `pip install ...` | Python files in the virtual environment | No |
| 2. **Bring each company database up to that code** | `sudo velora upgrade` | tables and columns in every company database | Yes (a backup is taken first) |
| 3. **Switch an app on for the companies** | `sudo velora install-app <app>` | records that the company uses the app, and creates its tables | Yes |

You always do them in this order: **code, upgrade, switch on.** If you install new code and skip job 2, Velora refuses to run the old database with the new code and shows "upgrade pending". That is protection, not a fault.

### 1.3 Words you will meet

| Word | Meaning |
|---|---|
| **Virtual environment (venv)** | A private folder of Python packages used only by Velora. On your server it is `/srv/velora/venv`. |
| **pip** | The tool that installs Python packages. The one that belongs to Velora is `/srv/velora/venv/bin/pip`. |
| **Workspace** | The folder with your settings, uploads, backups and logs: `/srv/velora/workspace`. |
| **Company** | One business inside Velora, with its own database and users, for example `COMP-001`. |
| **Desk** | The web interface. It is a built folder (`velora/desk`) shipped inside the framework. |
| **Source** | Where pip fetches the code from: GitHub, a folder on the server, or a wheel file. |
| **Ref** | Which version of the code in GitHub: a branch such as `main`, a tag such as `v1.20.0`, or a commit. |
| **Token** | A password-like string that lets the server read a private GitHub repository. |
| **Wheel** | A single file (`.whl`) that holds a built package. |

### 1.4 The `velora` command on a server

`install.sh` creates a `velora` command that works from any folder. It runs as the right user, inside the right workspace.

```bash
sudo velora list-apps          # not: sudo -u velora VELORA_WORKSPACE=... /srv/velora/venv/bin/velora list-apps
```

Use this short form. The long form in older notes does the same thing, but it is easy to mistype.

---

## Part 2. Before you start

### 2.1 Your checklist

* [ ] You can log in to the server with SSH and use `sudo`.
* [ ] `git` is installed: `git --version`. If not: `sudo apt install -y git`.
* [ ] You know whether the GitHub repository is **public** or **private** (Part 3).
* [ ] The repository holds the whole project, including `apps/<app>/pyproject.toml` for every app and the built Desk `velora/desk/`.
* [ ] You have chosen the version to install (the **ref**). For production use a tag or a commit, not `main`.
* [ ] For an upgrade: you know where backups go and you have enough disk space (`df -h /srv`).

> **Check yourself:** Open the repository on GitHub at the ref you chose. Is `velora/desk/index.html` there? If not, a server installed from this repository has no usable web interface. See `install-from-github.md`, section 1.

### 2.2 Connecting to the server

```bash
ssh -p 10011 -L 8000:127.0.0.1:8000 administrator@SERVER-IP
```

* `-p 10011` is the SSH port. Many servers do not use the default 22.
* `-L 8000:127.0.0.1:8000` is an **SSH tunnel**. It makes the server's private port 8000 appear on **your own computer** at `http://127.0.0.1:8000`. You can then open Velora in your browser before any domain or HTTPS is set up, and nobody else can reach it.

To confirm that you may use `sudo`, run `sudo -v`. It asks for your own password once. It does not show it.

---

## Part 3. With a token or without

The installer has to download the code. The question is whether GitHub lets the server read your repository without proof of identity.

| Your repository | Use | What you do |
|---|---|---|
| **Public** | **Without a token** | nothing extra |
| **Private** | **With a token** (or a deploy key) | give git a token for the length of the command |

### 3.1 How the token is used safely

A token is a password. Anyone who has it can read your code. Treat it like one:

1. **Never type it into the address** (`git+https://TOKEN@github.com/...`). The address is copied into logs, shell history and, for `velora update`, into `config/common.json` in plain text.
2. **Type it hidden**, so it does not appear on the screen or in your history.
3. **Prefer a read-only deploy key or interactive private clone.** Never interpolate a secret into a URL, process argument or Git configuration. Use Part 17.3 for the current procedure.
4. **Limit the token.** Create a *fine-grained* token for this repository only, with *Contents: Read-only*, and an expiry date.
5. **Never save it in a notes file.** If a token has ever been pasted into a note, a chat or an email, treat it as leaked: revoke it on GitHub (Settings, Developer settings, Personal access tokens) and create a new one.

> **Warning:** Do not write `TOKEN= ghp_...` with a space after the equals sign. In the shell that sets `TOKEN` to nothing and then tries to run the token as a program. The command that follows then runs **without** authentication, and you get "repository not found".

### 3.2 Two safer alternatives

* **Deploy key.** A key pair made for one repository, read-only. The private half stays on the server. Use `git+ssh://git@github.com/YOUR-USER/velora.git@main`. Best for servers that update themselves, because `velora update` can then fetch new code with no token.
* **Wheel files.** Build the packages on your own computer (`uv build --wheel`), copy the `.whl` files to the server and install them. The server never contacts GitHub. See `install-from-github.md`, section 3.

### 3.3 The setup block (do this once per SSH session)

This block sets a few names so that every later command is short, and it chooses token or no token. After it, **the commands are identical in both modes.**

```bash
ROOT=/srv/velora
PIP=$ROOT/venv/bin/pip
REPO=github.com/YOUR-USER/velora.git
REF=main            # a branch, a tag (v1.20.0) or a full commit. For production prefer a tag or commit.

# Choose ONE of the two lines below.

# A) WITHOUT a token (public repository)
GITENV=(env)

# B) Private repository: use the interactive local clone in Part 17.3 instead.
# Do not put a token into GITENV or a URL.

# Helpers
spec() { echo "git+https://${REPO}@${REF}${1:+#subdirectory=apps/$1}"; }
SP=$(sudo $ROOT/venv/bin/python -c 'import sysconfig;print(sysconfig.get_paths()["purelib"])' 2>/dev/null)
pipi() { sudo -u velora "${GITENV[@]}" "$PIP" install --no-cache-dir "$@"; }
```

What each helper does:

* `spec` writes the address pip needs. `spec` alone is the framework. `spec velora_erp` is the app inside the same repository (`#subdirectory=apps/velora_erp`).
* `pipi` is "pip install, with the chosen mode, and never from the pip cache". The cache is switched off so you can never receive an old copy. It runs pip **as the `velora` user** (`sudo -u velora`), the same user that owns the virtual environment and runs the service. If you installed as root, the new files would belong to root, and a later `sudo velora update` could not replace them.
* `SP` is the *site-packages* folder, where installed packages live. You need it for checks and for the forced reinstall.

> **Warning:** `spec` and `pipi` are not programs. They are shell *functions* that only exist in the terminal where you pasted the setup block. If you close the terminal, reconnect over SSH, or open a second window, they are gone, and you will see `Command 'spec' not found` and `Command 'pipi' not found`. The fix is to paste the setup block again. To avoid this, save the block once in a file and load it at the start of every session:
>
> `nano ~/velora-env.sh` (paste the public-repository helper block, then save), and then in every new terminal run `source ~/velora-env.sh`.
>
> Never put credentials in this helper file. For private repositories use the interactive clone in Part 17.3.

Test the helpers before you rely on them:

```bash
spec                    # git+https://github.com/YOUR-USER/velora.git@main
spec velora_erp         # ...@main#subdirectory=apps/velora_erp
```

If you see a space anywhere in this output, stop and look at what you typed in `REPO` or `REF`.

---

## Part 4. Which path do I need?

| Situation | Path | Part |
|---|---|---|
| A new server with nothing on it | **Fresh installation** | 5 |
| Velora runs, you want the newest code | **Upgrade in place** | 6 |
| Pip says "already satisfied" but the old code still runs, a package is half installed, or the sidebar misses new entries | **Forced reinstall** | 7 |
| An upgrade went wrong | **Rollback** | 9 |
| Switch an app on or off for one company, or all | **Install / uninstall** | 11 |
| Not sure whether to use update, upgrade or force | **The vocabulary** | 12 |
| Setting up a new company's data | **Migration Package Centre** | 13 |

### The install order (all paths)

```
1. framework  ->  2. velora_erp + velora_projectone  ->  3. velora_admin  ->  4. velora_governance  ->  5. energyone, carematrix
```

* The framework is first because every app is built on it.
* `velora_erp` and `velora_projectone` depend on each other **on purpose**. Install both before you switch either on.
* `velora_admin` and `velora_governance` come next. Governance also needs the PDF and Word libraries (Part 8).
* Industry apps (`energyone`, `carematrix`) come last, and only for the companies that need them.

---

## Part 5. Fresh installation (new server)

### What it does

`install.sh` is a one-command installer. It installs system packages, a private Python if the system one is too old, PostgreSQL, a `velora` service user, the virtual environment, the framework, your first company, the background service and, if you give a domain, HTTPS. It is safe to run again.

### Step 5.1. Get the source onto the server

```bash
sudo apt update && sudo apt install -y git
sudo "${GITENV[@]}" git clone --depth 1 --branch "$REF" "https://${REPO}" /opt/velora-src
```

*Why a local copy?* When the installer is given a folder, it **builds the Desk itself** and checks it. This is the most dependable route, and it works the same with or without a token because only this one `git clone` needs it.

*If `REF` is a commit rather than a branch or tag:*

```bash
sudo "${GITENV[@]}" git clone "https://${REPO}" /opt/velora-src
sudo git -C /opt/velora-src checkout "$REF"
```

*Check:* `ls /opt/velora-src/apps` lists your apps.

### Step 5.2. Run the installer

```bash
sudo bash /opt/velora-src/deploy/install.sh \
  --email you@company.com --company "Your Company Name" \
  --domain erp.example.com --source /opt/velora-src
```

| Option | Meaning |
|---|---|
| `--email` | the administrator's email address |
| `--company` | the name of the first company |
| `--domain` | optional. Adds nginx and a free HTTPS certificate. Leave it out to use only the SSH tunnel. |
| `--source` | where the framework comes from. A folder means "build the Desk and install it". |
| `--dry-run` | prints every command without running anything. Use it first if you are unsure. |

The installer prints a **one-time administrator password** and saves a copy in `/srv/velora/first-run.txt`. Read it, store it in your password manager, then delete the file.

### Step 5.3. Install the apps

The installer installs the framework only. Apps are separate packages. From the same local copy:

```bash
sudo bash /opt/velora-src/deploy/install-apps.sh --source /opt/velora-src \
  velora_erp velora_projectone velora_admin velora_governance energyone carematrix pmsone
```

*What this script does for you:* it builds each package path, refuses spaces and invalid names, and uses the server's own pip. It prevents the typing errors described in Part 10.

Install only the apps you need. You can add the others later.

### Step 5.4. Install the optional libraries

```bash
sudo velora deps install pdf docx
```

`pdf` lets Velora create PDF files. `docx` lets Governance write Word versions of board reports. Without them, those buttons answer with "install the optional PDF dependencies".

### Step 5.5. Switch the apps on for the companies

```bash
sudo velora upgrade
sudo velora install-app velora_erp
sudo velora install-app velora_projectone
sudo velora install-app velora_admin
sudo velora install-app velora_governance
sudo velora --company COMP-002 install-app carematrix      # only the company that needs it
sudo velora list-apps
```

* Without `--company`, the app is switched on for **every** company.
* With `--company COMP-002`, only that company gets it.
* `install-app` installs the app's required Python packages first, and then the apps it needs. If one company fails, that company is rolled back and the command tells you which one.

### Step 5.6. Open it

If you gave `--domain`, open `https://erp.example.com`. Otherwise keep the SSH tunnel from Part 2.2 open and visit `http://127.0.0.1:8000`. Then do the checks in Part 8.

---

## Part 6. Upgrade in place

### What it does

**Before you start:** the commands below use `$ROOT`, `$PIP`, `spec` and `pipi` from the setup block in section 3.3. Run that block in this terminal first (or `source ~/velora-env.sh`), or skip the helpers and use the complete commands in **Part 17**. If you see `Command 'spec' not found`, that is the reason.

You replace the code, then bring the data up to date. The server is stopped for a short time. Velora takes backups, and if the data upgrade fails it puts everything back.

### Step 6.1. Take a safety net

```bash
sudo mkdir -p $ROOT/rollback
$PIP freeze | grep -i -E 'velora|energyone|carematrix' | sudo tee $ROOT/rollback/pip-before-$(date +%F-%H%M).txt
sudo velora backup --all
```

*Why:* the `freeze` file records exactly which versions you had. It is your map back. The backup copies every company database.

### Step 6.2. Stop the service

```bash
sudo systemctl stop velora
```

*Why:* you do not want people saving documents while the code under them is being replaced.

### Step 6.3. Install the new code

```bash
pipi --upgrade --force-reinstall --no-deps "$(spec)"
for a in velora_erp velora_projectone velora_admin velora_governance energyone carematrix pmsone; do
  pipi --upgrade --force-reinstall --no-deps "$(spec $a)"
done
```

* `--upgrade` replaces the old version with the new one, **but only when the version number is different**. If the repository holds new code under the same version number (for example the framework stays `1.20.0rc6` while its files change), pip says "Requirement already satisfied" and installs nothing. This is the usual reason the framework "does not update" while the apps do.
* `--force-reinstall` makes pip replace the package even when the version number is the same. Together with `--no-deps` it replaces only the Velora package you named and leaves every library (SQLAlchemy, FastAPI and so on) as it is, so it is safe to use every time.
* `--no-deps` means "install only this package and do not go looking for its libraries". The framework and the apps are separate packages in the same repository, and we install each ourselves. Missing libraries are added in Part 8.
* `"$(spec $a)"` keeps the quotation marks. They stop the shell from splitting the address, which would cause the errors shown in Part 10.

*Check:*

```bash
$PIP list | grep -i -E 'velora|energyone|carematrix'
sudo -u velora $ROOT/venv/bin/python -c "import velora,sys;print('framework', velora.__version__, velora.__file__)"
```

You should see each package exactly once, with the version you expect. The second command shows the framework that Python really loads: its version and the folder it comes from, which must be inside `$SP`. Because the framework version number does not always change, also compare a file you know changed in the release. For example, `ls -l --time-style=long-iso "$SP"/velora/desk/index.html` should show the time of this install, not an older one.

### Step 6.4. Upgrade the data, then start

```bash
sudo velora upgrade
sudo velora list-apps
sudo systemctl start velora
sudo systemctl status velora --no-pager | head -5
```

`velora upgrade` runs in this order: lock, plan, maintenance on, backup, control plane, then each company (patches, schema, patches), health check, maintenance off. If any database fails, every database already changed is restored.

*Tip:* use `sudo velora upgrade --dry-run` first to see the plan without changing anything.

### Step 6.5. Add a new app (only if needed)

```bash
sudo velora install-app velora_governance                     # every company
sudo velora --company COMP-002 install-app carematrix         # one company
```

---

## Part 7. Forced reinstall

### When to use it

**Before you start:** the complete, helper-free commands for this are in **Part 17**. If you use the helpers here, run the setup block from section 3.3 in this terminal first, because this part uses `$ROOT`, `$PIP`, `$SP`, `spec` and `pipi`.

Use this when a normal upgrade did not change what runs:

* `pip` printed "Requirement already satisfied" but the old behaviour remains.
* An earlier install stopped half way and left two copies of a package.
* A feature or sidebar entry that should be there is missing, because the Desk on the server is an old build.

> **Why force is safe:** Your data is **not** in the virtual environment. Companies' databases, `/srv/velora/workspace` and backups are untouched by a reinstall. Only the programs are replaced.

### Step 7.1. Safety net and stop

```bash
$PIP freeze | grep -i -E 'velora|energyone|carematrix' | sudo tee $ROOT/rollback/pip-before-force-$(date +%F-%H%M).txt
sudo velora backup --all
sudo systemctl stop velora
```

### Step 7.2. Remove everything Velora from the environment

```bash
sudo -u velora $PIP uninstall -y velora velora_erp velora_projectone velora_admin velora_governance energyone carematrix pmsone

# Inspect residual folders first; quarantine confirmed orphaned directories only.
printf '%s\n' "$SP"

sudo find "$SP" -maxdepth 1 \( -iname 'velora*' -o -iname 'energyone*' -o -iname 'carematrix*' \)
```

* The first command removes the packages the clean way.
* The second prints the package directory for inspection. **Do not delete folders automatically.** Check the path and package inventory and use Part 17.6 to quarantine verified leftovers.
* The third command lists residual matching names; inspect them before any repair.

### Step 7.3. Install clean

```bash
pipi --force-reinstall --no-deps "$(spec)"
for a in velora_erp velora_projectone velora_admin velora_governance energyone carematrix pmsone; do
  pipi --force-reinstall --no-deps "$(spec $a)"
done
sudo -u velora $PIP install --upgrade "psycopg[binary]"
sudo velora deps install pdf docx
```

`--force-reinstall` writes the package again even if pip thinks it is current. `--no-cache-dir` (inside `pipi`) makes sure pip downloads a fresh copy. The `psycopg` line restores the PostgreSQL driver that the framework needs.

> **If the service fails to start with an ImportError:** a library the framework needs is missing. Run `pipi --force-reinstall "$(spec)"` once **without** `--no-deps`, and then continue.

### Step 7.4. Upgrade, switch on, start

```bash
sudo velora upgrade
sudo velora list-apps
sudo systemctl start velora
```

Apps that were switched on stay switched on, because that record is kept in the databases and the workspace, not in the virtual environment.

---

## Part 8. Checking that it worked

Do these checks after **every** path. Each one answers a question.

| Question | Command | You should see |
|---|---|---|
| Is each package installed once, at the right version? | `$PIP list \| grep -i -E 'velora\|energyone\|carematrix'` | six lines or fewer, no duplicates |
| Are all package requirements satisfied? | `$PIP check` | `No broken requirements found.` |
| Is the web interface present? | `sudo ls "$SP/velora/desk"` | `index.html`, `manifest.json`, `assets` |
| Does it contain Visualisation? | `sudo grep -rl "Visualisation" "$SP/velora/desk/assets" \| head -3` | at least one file name |
| Is an app's file there? | `sudo ls "$SP/velora_erp/hr/doctype/employee/employee.json"` | the path is printed |
| Does Velora think it is healthy? | `sudo velora doctor` | no red failures |
| Which apps are on? | `sudo velora list-apps` | your apps |
| Is the service running? | `systemctl status velora --no-pager \| head -5` | `active (running)` |
| Does the web server answer? | `curl -sI http://127.0.0.1:8000/ \| head -1` | `HTTP/1.1 200 OK` |

Then open the browser and press **Ctrl+Shift+R** (a hard refresh) once, so the browser throws away any old copy of the Desk.

> **If Visualisation is missing from the sidebar:** the Desk inside the package is old. This happens when the built folder `velora/desk` in GitHub is old, because pip installs exactly what is committed. Push the new `velora/desk`, then follow Part 7.

Optional libraries: `sudo velora deps list` shows which are installed.

---

## Part 9. Going back (rollback)

Use this if the new version misbehaves and you need the old one.

```bash
sudo systemctl stop velora

# 1. Remove the new packages
sudo -u velora $PIP uninstall -y velora velora_erp velora_projectone velora_admin velora_governance energyone carematrix pmsone

# 2. Install the previous version: use the ref (tag or commit) you used before
REF=<previous-tag-or-commit>
pipi --no-deps "$(spec)"
for a in velora_erp velora_projectone velora_admin velora_governance; do pipi --no-deps "$(spec $a)"; done

# 3. Restore each company database from the backup made before the upgrade
sudo velora restore --company COMP-001 /srv/velora/workspace/backups/<file>
sudo velora restore --company COMP-002 /srv/velora/workspace/backups/<file>

sudo systemctl start velora
```

Notes:

* The file `$ROOT/rollback/pip-before-...txt` shows which versions were installed before. Use it to choose the previous ref.
* If `velora upgrade` itself failed, you usually do **not** need step 3. It has already restored the databases, as described in `upgrading.md`.
* Maintenance mode left on after a failure: `sudo velora maintenance off`.

**Removing an app, not the whole system:**

```bash
sudo velora uninstall-app velora_governance             # data is kept, a backup is taken first
sudo velora uninstall-app velora_governance --purge --yes   # also deletes its data
sudo -u velora $PIP uninstall -y velora_governance                # last: remove the program itself
```

---

## Part 10. When something goes wrong

Read the message, find it in the table, then use the fix. Each row also says **why** it happens, because understanding the cause is what makes you quick next time.

| Message | Why it happens | Fix |
|---|---|---|
| `does not appear to be a Python project: neither 'setup.py' nor 'pyproject.toml' found` | A space was typed inside the address, as in `apps/ velora_governance`. Pip then looked for a folder that does not exist. It also appears if that app is not in the branch you chose. | Use `spec <app>`, which cannot contain a space. On GitHub check that `apps/<app>/pyproject.toml` exists at your ref. |
| `Invalid requirement: '/srv/velora/venv/bin/pip'` | The pip path was given to pip as a package name as well as being the command. | Give pip the command once: `pipi ...`. Nothing but options and the address follows `install`. |
| The Desk stays on **Restoring session…** or **Unable to verify your session** when you open a new tab | Every open tab used to hold one live connection to the server. A browser allows only about six connections per address over plain HTTP, shared by all tabs, so after a few tabs the next one waited in the queue. | Close some tabs and reload. From this release only one tab per browser holds the live connection and the others share it, so this should no longer happen. A slow server makes it worse: see Part 8. |
| `Authentication failed`, `repository not found`, `could not read Username for 'https://github.com'` | The repository is private and git had no token, or the token is wrong, expired or has no access to this repository. | Redo the setup block in mode B with a new token. Check the token's repository access. |
| `Requirement already satisfied`, but the old code still runs | Pip saw the same version number and did nothing. | Forced reinstall (Part 7). |
| `ERROR: velora_x requires velora>=a,<=b` | Each app lists the range of framework versions it accepts. The framework you installed is outside it. | Change the range in the app's `pyproject.toml` and push, or install a matching framework version. |
| `ImportError: reportlab`, "install the optional PDF dependencies" | The optional libraries are not in the server's environment. | `sudo velora deps install pdf docx` |
| `503 UpgradePending` in the browser | The code is newer than the database. | `sudo velora upgrade` |
| The Desk shows "Upgrading" and does not go away | Maintenance mode is still on after a failure. | `sudo velora maintenance off` |
| The sidebar misses an entry that exists in the code | The browser or the server still has an old Desk. | Hard refresh. If it persists, push the built `velora/desk` and run Part 7. |
| `Permission denied` on `/srv/velora/...` | You ran the command without `sudo`. | Add `sudo`. |
| `Unable to locate package` during `install.sh` | The server's package list is old. | `sudo apt update`, then run the installer again. |

---

## Part 11. One company or many companies

Velora keeps every company in its own database. That is why one server can run a single business or fifty, and why you decide, for each app, **which companies get it**.

| | Single-company server | Multi-company server |
|---|---|---|
| Typical use | One business, one team | A group of subsidiaries, or an accounting firm hosting clients |
| Companies | `COMP-001` only | `COMP-001`, `COMP-002`, `COMP-003` ... |
| Web address | One address | One address each (Part 14), or one shared address |
| Apps | Switched on once | Switched on for all, or only for chosen companies |
| Backups | `velora backup --all` covers the one database | The same command covers every database |

The code is installed **once per server** in both cases (Parts 5 to 7). The only thing that differs is the *switch-on* step. You never install the code twice.

### 11.1 Install an app

**Single company, or every company the same way** (no `--company`):

```bash
sudo velora install-app velora_erp
```

This switches the app on for **every** company that exists now. A company created later does not get it automatically; run the command again, or use the one-company form below.

**One company only** (`--company` goes *before* the command name):

```bash
sudo velora --company COMP-002 install-app carematrix
```

Use this when only one client needs an industry app, for example the hospital app for the hospital and not for the trading company next to it.

**See what is installed where:**

```bash
sudo velora list-apps                          # every app on the server
sudo velora --company COMP-002 list-apps       # the same list, marked "installed" for that company
```

*What `install-app` does, in order:* it checks that the app's own requirements are already switched on, installs the app's Python packages, creates the app's tables in each chosen company database, and restarts the service. If one company fails, that company is rolled back and the command names it. The other companies are not affected.

### 11.2 Uninstall an app

Uninstalling is always **a backup first, then a switch-off**. Your data is kept unless you say otherwise.

| You want | Command | What happens to the data |
|---|---|---|
| Hide the app from every company, keep the data | `sudo velora uninstall-app carematrix --yes` | Kept. Installing again brings it back. |
| Hide it from one company only | `sudo velora --company COMP-002 uninstall-app carematrix --yes` | Kept. |
| Remove it and **delete its records** | `sudo velora --company COMP-002 uninstall-app carematrix --purge --yes` | **Deleted** (a backup is still taken first). |
| Also remove the code from the server | add `--remove-code` | Only allowed when no company still has the app. |

Things worth knowing:

* If another installed app needs this one, Velora refuses and changes nothing. Uninstall the dependent app first (for example `velora_projectone` before `velora_erp`).
* `--purge` and `--no-backup` cannot be combined. Velora will not delete data without a backup.
* Without `--yes`, Velora asks you to confirm. In a script, `--yes` is required.
* The backup of each company is saved in the workspace `backups` folder with the name `pre-uninstall`.

### 11.3 Add a new company to a running server

```bash
sudo velora company create "Acme Foods Ltd" --tenant TEN-001     # the tenant is the owner account; see: velora tenant list
sudo velora domain suggest "Acme Foods Ltd"       # offers erp.acme.com, acme.<your-domain> ... (Part 14)
sudo velora --company COMP-003 install-app velora_erp
sudo velora --company COMP-003 install-app velora_projectone
```

Then load its chart of accounts and masters with the Migration Package Centre (Part 13).

### 11.4 Remove a company

Take a backup (`sudo velora backup --all`), then follow `lifecycle.md`. Do not delete a company database by hand: the control plane keeps a record of it, and a half-deleted company shows up as "upgrade pending" in `velora doctor`.

---

## Part 12. Upgrade, update, fresh and force: what each word means

Administrators often use these words as if they were the same. In Velora each one has one meaning.

| Word | Question it answers | What it changes | Command |
|---|---|---|---|
| **Fresh installation** | "There is nothing on this server yet." | Everything: creates the virtual environment, service, database and the first company. | `install.sh` (Part 5) |
| **Update** | "Fetch the newest code **and** upgrade the data in one step." | Code (from git or pip) **then** databases. Rolls back if it fails. | `sudo velora update` |
| **Upgrade** | "The code is already new. Bring the databases up to match." | Databases only. | `sudo velora upgrade` |
| **Force** | "Do it again even though it looks done." | Re-runs the step on everything. | `velora upgrade --force`, or the forced reinstall (Part 7) |
| **Migrate** | A developer word: sync one site's tables. | One development site. | **Not used on a company server.** |

### 12.1 Why we do not use `migrate` on a server

`velora migrate` syncs the tables of **one** database with the installed apps. A production server has many company databases plus a control plane, and each needs its upgrade patches run in a safe order with a backup. `velora upgrade` does all of that for every database, so use it. Use `migrate` only on a developer's own laptop.

### 12.2 Update, the one-command route

```bash
sudo velora update --check          # only list what is available
sudo velora update --dry-run        # show the plan, change nothing
sudo velora update --yes            # do it; roll back everything if any step fails
```

Use it when the server can reach your code source on its own, for example through a deploy key (Part 3.2). With a private repository and a token, the safer route is the manual one in Part 6, because `update` would have to keep the address.

### 12.3 Upgrade, forced and unforced

**Unforced (normal).** Velora looks at each database, finds the ones whose version is behind the code, backs each up, runs the patches, and skips the databases that are already current.

```bash
sudo velora upgrade --dry-run       # what would change
sudo velora upgrade                 # do it, with automatic backups
sudo velora upgrade --partial       # keep going if one company fails; it stays 'upgrade pending'
sudo velora upgrade --only COMP-002 # just one company
```

**Forced.** There are two kinds, and they are not the same thing.

1. **Forced data upgrade**: `sudo velora upgrade --force`. It re-runs the upgrade on every database even if it already says it is current. Use it after you restored a database from an older backup, or when `velora doctor` shows a company that looks current but is missing tables.
2. **Forced reinstall of the code**: Part 7. It removes the installed Python packages and puts them back. Use it when pip says "already satisfied" but the old code is still running.

If you are not sure, start unforced. A forced run does the same work and then more, so it is slower and rarely needed.

### 12.4 With a token and without a token, for each action

| Action | Public repository (no token) | Private repository (token) |
|---|---|---|
| Fresh | `git clone` with the plain address | Private interactive clone or deploy key, Part 17.3 |
| Upgrade (Part 6) | `pipi --upgrade --force-reinstall --no-deps "$(spec)"` | Same: `pipi` and `spec` already carry the token for that one command |
| Update | `sudo velora update` | Use a deploy key instead of a token (Part 3.2) |
| Force | Same as above, plus `--force-reinstall` | Same, with the token for that one command |
| Install an app | `install-apps.sh --source ...` | Use a verified local clone or qualified wheel |
| Uninstall, backup, `upgrade` (data), `install-app` (switch on) | **No token ever**: they work on the server's own files | **No token ever** |

The token is only needed for the moments the server **downloads code**. Nothing that works on the data needs it. Never put the token in the address and never save it in a file.

---

## Part 13. The Migration Package Centre: set up a company from a download

Setting up a new company used to mean opening each form and typing. The Migration Package Centre makes this one download.

**Where:** in the Desk, open **Migration Package Centre** in the left menu. Or from the server:

```bash
sudo velora migration-package --app velora_erp --samples 5 --out erp-starter.zip
```

### 13.1 What you get

One ZIP containing:

* **One import file for each master DocType** (Chart of Accounts, Account Group, Customer, Supplier, Item, Warehouse, Cost Centre, Tax, and so on), with the column headings, an **Instructions** sheet that says what each column means, and up to **5 sample lines** (you choose 0 to 20).
* `LOAD-ORDER.csv`: the order to load them in. A Customer refers to a Customer Group, so the Customer Group file must be loaded first. The order is worked out from the links between DocTypes.
* `START-HERE`: a one-page guide for the person who will fill in the files.
* A manifest listing everything included and anything skipped, with the reason.

### 13.2 How to use it (administrator's steps)

1. Open the Centre. Tick the apps (for example `velora_erp`). Leave **Setup data only** ticked.
2. Choose 5 samples and the format (`xlsx` is easiest to edit).
3. Click **Download package**. Give the ZIP to the person who knows the client's data.
4. They replace the sample lines with real ones, **keeping the headings as they are**.
5. Load the files in the order of `LOAD-ORDER.csv`. For each file, run a dry run first:

```bash
sudo velora --company COMP-003 import-data "Account" accounts.xlsx --dry-run
sudo velora --company COMP-003 import-data "Account" accounts.xlsx
```

The Desk's Data Import page does the same without the command line.

### 13.3 Curated samples and generic samples: be clear about the difference

* **Curated** samples are written by hand for the main ERP masters. They are realistic and load cleanly when the files before them have been loaded.
* **Generic** samples are built from the DocType's definition. They show the *format* (dates, numbers, which column links to which master) but are not real business data. Treat them as examples to overwrite.

The Centre labels each file so you can see which kind it is. Always do a dry run before the real load.

### 13.4 The standard Chart of Accounts (IFRS)

The ERP package carries a complete standard chart as its starting point. By default the Centre includes it **whole**, not cut to five lines (untick *Include the complete standard chart of accounts and statement mapping*, or use `--no-standard-sets`, to get five samples instead). It is built from the chart you supplied: every account code is kept, and the arrangement is kept too: 1xxx non-current assets, 2xxx current assets, 3xxx equity, 4xxx current liabilities, 5xxx non-current liabilities, 7xxx income and cost of sales, 8xxx expenses.

Four files make up the set. Load them in this order:

1. **Account Group** (68 groups: your 53 plus 15 structural or added ones). The codes are your own group names in capitals. These are the IFRS lines: Property, plant and equipment, Trade receivables, Contract liabilities and so on. A group says which line of the financial statements an account belongs to.
2. **Account** (378 accounts). The code decides where the account sits in the tree. The group decides which statement line it prints on. So a deferred tax liability keeps its code in 4xxx but prints under non-current liabilities, and assets held for sale keep their 1xxx codes but print in current assets, as IFRS 5 requires.
3. **Financial Statement Row** (88 rows): the layout of the Statement of Financial Position, the Statement of Profit or Loss, the Statement of Comprehensive Income and the equity components.
4. **Account Statement Mapping** (64 lines): each account group is mapped to one statement row. A new account only has to be put in the right group; it then appears on the right line with no further setup.

Liability, equity and income rows carry a sign of -1 so that every line prints as a positive number. Current-year profit has its own row in equity until the year is closed to retained earnings, so the balance sheet balances before year end.

Rename, remove or add accounts to suit each client, but **keep the group structure**. Add an account by choosing the right group and a parent header; do not renumber the existing codes.

> **Note:** The mapping and layout are stored as master data and checked when loaded. The Cash Flow Statement is not part of this set.

---

### 13.5 Loading, checking, realigning and resetting the standard chart

**On installation.** Every company is its own database. When VeloraERP is installed into a company, the standard chart (groups, accounts, statement rows and mappings) is loaded **only if the company has no accounts yet**. To install a company without it, set `VELORA_CHART=blank` before the install. The Ghana tax accounts are an optional pack: they are loaded only when `VELORA_COUNTRY=GH`.

**Reinstalling.** A reinstall or upgrade that keeps the data never loads the chart again, because the company already has accounts. Nothing is overwritten and nothing is duplicated. If the data was dropped, the fresh company is seeded again.

**When a chart was badly entered.** Open **Migration Package Centre**. The *Standard chart of accounts* panel at the bottom is shown to the **administrator only** (System Manager). The server checks the role on every call, so hiding the panel is not the only protection. It offers three actions:

| Action | What it does | When it is allowed |
|---|---|---|
| **Compare with standard** | Lists what is missing, what differs, and what the standard does not know. Changes nothing. | Always. |
| **Realign** | Matches accounts by **account code**, corrects name, group, type and parent, adds what is missing, and **never deletes or re-codes**. Preview first, then apply. | Always. An account that has postings is never moved to a different financial class; it is listed for you to fix by hand. |
| **Reset** | Deletes the chart and loads the standard one. You must type the company name. | Only when **nothing has been posted**. |

Before Realign or Reset changes anything, the current chart is saved as a zip file attached to **Finance Settings**, and the action is written to the activity log. To go back, re-import the files from that zip with the Data Import tool.

Two limits to know: a code that was entered wrongly appears as "not in the standard" (it is kept, not fixed), and a newer Velora version never changes the charts of companies that already exist; run Compare to see the difference and Realign to adopt it.

## Part 14. A web address for each company

When a company is created, Velora can suggest an address from its name, so nobody has to invent one.

```bash
sudo velora domain suggest "Velora Business Solution"
# erp.velora.com
# app.velora.com
# velora.com

sudo velora domain suggest "Acme Foods Nigeria Ltd" --base-domain velora.app
# acme.velora.app        <- needs no DNS work from the customer
# acmefoods.velora.app
# erp.acme.com
# ...
```

Words such as *business, solution(s), ltd, limited, plc, group, company* and *Nigeria* are dropped, because they make long and ugly addresses. If nothing is left, the full name is used.

To use a suggestion:

```bash
sudo velora domain check erp.acme.com           # is DNS pointing at this server yet?
sudo velora domain add erp.acme.com COMP-003    # register, web server, HTTPS
```

Set your platform's own domain once and the suggestions use it every time: add `"base_domain": "velora.app"` to the workspace `config/common.json`. The setup wizard reads the same suggestions from `GET /api/platform/domain-suggestions?name=...`.

If the customer's DNS is not ready, `domain add` stops before changing anything and tells you the A record to create.

---

## Part 15. Email that works without any SMTP setup

Many systems make every customer enter an SMTP host, port and password before an invoice can be emailed. Velora lets **you, the platform operator, set up mail once**, and every company can send immediately.

```bash
export VELORA_SMTP_PASSWORD='the-provider-password'     # set in the service's environment file, not typed in history
sudo velora mail relay-set --host smtp.example.com --from-addr no-reply@velora.com --user apikey
sudo velora mail relay-test --to you@yourcompany.com
sudo velora mail relay-show
```

How a message is sent:

1. If the company has its **own** SMTP in its notification settings, that is used. Nothing changes for a company that already has one.
2. If it has none, the **shared relay** is used.
3. The *From* name is the company's name, for example `Acme Foods <no-reply@velora.com>`, and the sender address is yours. If the company has a reply-to address, replies go to the company and not to the shared box.
4. If neither exists, the person sees a message that says whom to ask. Nothing is lost.

The password is **never stored** in Velora. `--password-env` is the *name* of the environment variable (default `VELORA_SMTP_PASSWORD`) that the Velora service reads. Put it in the service's environment file and restart the service.

Good practice: use a mail provider that gives you a domain verification (SPF and DKIM) for `velora.com`. Without it, receiving servers may treat the mail as spam. Remove the relay with `sudo velora mail relay-clear`.

---

## Part 16. Where administrators get stuck (new)

| Symptom | Likely cause | What to do |
|---|---|---|
| `install-app` ran, but a company is missing the app | The company was created after the command, or the command failed for it | `sudo velora list-apps`, then `sudo velora --company COMP-00X install-app ...` |
| `uninstall-app` says "Cannot uninstall ... which needs it" | Another app depends on this one | Uninstall the dependent app first |
| `upgrade` skips a company | It is already current | If you believe it is not, `velora upgrade --force --only COMP-00X` |
| Email says "not set up" | No company SMTP and no shared relay | `velora mail relay-set ...` (Part 15) |
| `domain add` stops at DNS | The A record is not created yet | Create it, wait, `velora domain check ...`, repeat |
| A Migration file fails on a link | The master it points to has not been loaded yet | Load in the order of `LOAD-ORDER.csv` |
| Any step needs the token, then fails | The token was not given to git for that one command | Part 3.3 |

---

## Part 17. Existing VPS: copy-and-paste installation runbook (current release)

This is the administrator's established `/srv/velora` layout, with all seven packages and the safety checks for rc7. Use this procedure to update an existing server, not to create a fresh workspace. For new servers use the documented installer. The public in-product guide deliberately excludes private hostnames, IPs, credentials and customer data.

### 17.1 Preflight and backup

Connect using your known SSH address; the tunnel maps your local port 8000 to the server's private service port. Substitute the actual host, and verify its SSH host key before connecting.

```bash
ssh -p 10011 -L 8000:127.0.0.1:8000 administrator@SERVER-HOST
```

Check the current environment, application versions, permissions, disk space and rollback source. Verify a recent backup by restoring to an isolated QA environment. Have the prior source/wheels and matching database/files/configuration backup ready; never roll back only Python code after a database upgrade.

```bash
sudo /srv/velora/venv/bin/pip list | grep -Ei 'velora|energyone|carematrix|pmsone'
sudo /srv/velora/venv/bin/pip check
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora list-apps
sudo systemctl status velora --no-pager
df -h /srv
```

Use a maintenance window. Stop the service and confirm a complete database backup, including the control plane and all companies; also back up workspace files/configuration with the documented recovery procedure. Stop on any failure; do not continue a partially successful install.

```bash
sudo systemctl stop velora
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora backup --all
```

### 17.2 Public GitHub repository — force reinstall packages

Use an approved immutable commit or tag in place of `APPROVED_REF`. All packages must come from the same qualified release, including the committed and freshly built Desk. The commands below preserve the administrator's working pip procedure. If the repository is private use 17.3 instead; never place a token in a URL. `--no-deps` is for an existing compatible virtual environment only, not a fresh installation. Install ERP and ProjectOne together before database upgrade. Leave out optional packages only if no company needs them and no required app depends on them.

```bash
REF=APPROVED_REF
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "git+https://github.com/kunleoduntan/velora.git@${REF}"
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "git+https://github.com/kunleoduntan/velora.git@${REF}#subdirectory=apps/velora_erp"
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "git+https://github.com/kunleoduntan/velora.git@${REF}#subdirectory=apps/velora_projectone"
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "git+https://github.com/kunleoduntan/velora.git@${REF}#subdirectory=apps/velora_admin"
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "git+https://github.com/kunleoduntan/velora.git@${REF}#subdirectory=apps/velora_governance"
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "git+https://github.com/kunleoduntan/velora.git@${REF}#subdirectory=apps/energyone"
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "git+https://github.com/kunleoduntan/velora.git@${REF}#subdirectory=apps/carematrix"
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "git+https://github.com/kunleoduntan/velora.git@${REF}#subdirectory=apps/pmsone"
```

For ordinary package installation, omit `--force-reinstall` only when you are deliberately installing a new version and have verified pip will replace the existing package. For a repeated version or a suspected stale installation retain it. Root-run pip may affect ownership; keep the established service account's access and do not loosen permissions indiscriminately.

### 17.3 Private repository — authenticate without exposing the token

Revoke any token previously pasted into a chat, note or command. Prefer a read-only GitHub deploy key or a fine-grained repository Contents: Read-only token with expiry. Run Git as your own administrator user, not as root. A password prompt for GitHub HTTPS accepts the token; Git does not echo the password. Disable persistent credential helpers for this clone. Do not enter tokens in shell variables, URLs, command arguments, logs or files. Never use `TOKEN= <value>`: the space after `=` is invalid shell assignment syntax.

```bash
git -c credential.helper= clone https://github.com/kunleoduntan/velora.git "$HOME/velora-release"
cd "$HOME/velora-release"
git checkout --detach APPROVED_REF
git rev-parse HEAD
```

Verify the commit against the approved release. If using a read-only deploy key, clone with the configured `git@github.com:kunleoduntan/velora.git` remote instead. Use a new checkout directory rather than overwrite a previous one. On the verified extracted source or checkout, require a successfully compiled Desk with a matching manifest before installing; otherwise build on a connected QA host as described in 17.7.

```bash
python3 scripts/desk_build_manifest.py verify
sudo /srv/velora/venv/bin/pip install --force-reinstall --no-deps "$PWD" "$PWD/apps/velora_erp" "$PWD/apps/velora_projectone" "$PWD/apps/velora_admin" "$PWD/apps/velora_governance" "$PWD/apps/energyone" "$PWD/apps/carematrix" "$PWD/apps/pmsone"
```

The same local installation command applies to the qualified prebuilt ZIP after extraction and integrity verification. For a private clone, this avoids passing any credential to pip or sudo. The build manifest confirms source/asset consistency, not production QA or publisher identity; also verify release checksums and the trusted commit.

### 17.4 Upgrade databases and activate applications

```bash
sudo /srv/velora/venv/bin/pip list | grep -Ei 'velora|energyone|carematrix|pmsone'
sudo /srv/velora/venv/bin/pip check
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora upgrade --dry-run
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora upgrade
sudo cat /srv/velora/workspace/config/apps.txt
```

Review the upgrade output and do not start the service if an upgrade failed or remains pending. `apps.txt` is workspace-level information, not proof of every company's activation. Package installation and company activation are separate. Choose ONE scope for each application. `--no-restart` prevents the app activation command starting the service in the middle of a maintenance window.

```bash
# Example: Governance for COMP-002 only
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora --company COMP-002 install-app velora_governance --no-restart
# Alternative: Governance for every company (only when approved)
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora install-app velora_governance --no-restart
# Admin and PMSOne examples for one company
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora --company COMP-002 install-app velora_admin --no-restart
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora --company COMP-002 install-app pmsone --no-restart
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora --company COMP-002 list-apps
```

Use `velora_erp`, `velora_projectone`, `energyone` or `carematrix` as appropriate; respect dependency and standalone/integrated mode requirements. Do not activate unrelated apps for every company. If a command fails, inspect the error before retrying.

### 17.5 Verification and service restart

```bash
sudo /srv/velora/venv/bin/pip list | grep -Ei 'velora|energyone|carematrix|pmsone'
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora doctor
# Determine the actual Python site-packages directory (do not assume 3.14).
SP=$(sudo /srv/velora/venv/bin/python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')
printf '%s
' "$SP"
sudo ls "$SP/velora/desk"
sudo ls "$SP/velora_erp/hr/doctype/employee/employee.json"
sudo systemctl start velora
sudo systemctl status velora --no-pager
sudo journalctl -u velora -n 100 --no-pager
```

Employee now lives in `velora_erp/hr/doctype/employee/employee.json`, not `finance/doctype/employee/employee.json`. Open your configured HTTPS domain or the SSH tunnel. Verify company access, role restrictions, active Desk, Link fields, navigation, app guides and visualisation. Hard-refresh after the successful restart. A file listing or running service is not proof the latest Desk is actually served. For a normal source installation use the documented installer and active Desk verification; the direct pip method requires the same checks. See the build/QA section below.

### 17.6 Uninstall and repair

Back up first. Disable the app in the intended company using the native lifecycle, without `--purge`; that option deletes data. Remove Python code only when no company or other app depends on it. For a one-company removal, the installed package may still be needed elsewhere.

```bash
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora --company COMP-002 uninstall-app velora_governance --no-restart
# Only after confirming no remaining company uses or depends on it:
sudo /srv/velora/venv/bin/pip uninstall -y velora_governance
```

For a clean framework/ERP reinstall, prefer `pip --force-reinstall` or recreate a verified virtual environment from matching packages. If uninstall leaves residual directories, **do not run broad rm -rf**; inspect the actual path printed by sysconfig and the package inventory, and quarantine only confirmed orphaned package directories after backup and stop. Never remove workspace or database paths. If code, migration or restart fails, retain logs and restore the matched package and data backup following Part 9. Do not remove maintenance mode merely to bypass a failed migration.

### 17.7 Reproducible Desk build and prebuilt deployment

React, TypeScript and Vite remain the frontend. A network failure downloading npm dependencies is not a React defect. On a dedicated, connected QA/build host with compatible Node.js (22 LTS recommended), required Python test dependencies, Chromium and a **disposable** PostgreSQL QA database, run:

```bash
bash scripts/build-desk.sh
python3 scripts/desk_build_manifest.py verify
bash scripts/release_gate.sh
python3 scripts/package_prebuilt_release.py --output ../Velora-rc7-Prebuilt-Desk.zip
```

The full gate is mandatory before declaring production readiness. Its PostgreSQL safety checks require an empty `velora_qa_*` database with a restricted owner; configure `VELORA_ERP_TEST_PG_URL` and `VELORA_ALLOW_DISPOSABLE_DB_TESTS=YES` only in a dedicated QA environment, not against customer data. Run `python scripts/qualification_prerequisites.py` first. Do not use live databases for the regression suite. Offline compilation is possible only with a complete compatible npm cache (`VELORA_NPM_OFFLINE=1 bash scripts/build-desk.sh`). Do not certify or package a stale Desk.

For a new server installation from the qualified prebuilt ZIP, extract and verify it, then use:

```bash
sudo bash deploy/install.sh --email YOUR_ADMIN_EMAIL --source "$PWD" --bundled-apps --prebuilt-desk --dry-run
```

Review the plan; remove `--dry-run` only after approval and required backups. Prebuilt mode skips npm/Node compilation, not other operating-system or Python dependencies. For existing installations preserve the deployment configuration, inspect the upgrade plan, and use the established update procedure. The current source distribution includes the build tools but is not a freshly compiled or production-certified ZIP.

### 17.8 Timeout, permissions and cancelled records

If a Link search or visualisation stalls, record the company, DocType, operation and approximate time. Check logs and PostgreSQL utilisation, without increasing permissions or killing connections indiscriminately:

```bash
sudo journalctl -u velora -n 150 --no-pager
sudo -u velora VELORA_WORKSPACE=/srv/velora/workspace /srv/velora/venv/bin/velora --company COMP-002 pg status
sudo -u postgres psql -X -c "SELECT application_name, state, count(*) AS connections FROM pg_stat_activity WHERE backend_type='client backend' GROUP BY application_name,state ORDER BY connections DESC;"
```

Only authorised companies may appear. Normal lists and active dashboard counts exclude cancelled submittable documents. Financial metrics require submitted transactions when appropriate; preserve the existing ERP cancellation contract and protected audit log. Verify actual source-document reconciliation; do not invent entries or bypass native validation. All shortcuts open a separate tab; list New remains in the current tab; form Link + creates a separate record and returns it to the initiating field. These interface changes require a fresh Desk build and browser acceptance.

## Part 18. Test yourself

Answer first, then read the answers below.

1. In which order do you run: `velora upgrade`, `pip install`, `velora install-app`?
2. A colleague says "I reinstalled, so my invoices are gone". Is that true? Why?
3. What does `--no-deps` do, and why is it used for the apps here?
4. Why does the setup block give the token to git instead of putting it in the address?
5. `pip` says "Requirement already satisfied" but the new feature is missing. Which path do you take?
6. You want CareMatrix for COMP-002 only. Which command?
7. What is the first thing you check if the Visualisation entry is missing from the sidebar?

**Answers**

1. `pip install` (code), then `velora upgrade` (data), then `velora install-app` (switch on). Code, upgrade, switch on.
2. No. Invoices are in the company database, outside the virtual environment. A reinstall replaces programs only.
3. It stops pip from installing the package's own dependencies. Here the framework and apps come from the same repository and are installed one by one. Libraries such as the PDF tools are added by `velora deps install`.
4. An address with a token is copied into logs, history and, for updates, into `config/common.json` in plain text. Giving the token to git for one command leaves no trace.
5. The forced reinstall (Part 7).
6. `sudo velora --company COMP-002 install-app carematrix`
7. Whether `velora/desk` in the installed package contains it (`grep -rl "Visualisation" "$SP/velora/desk/assets"`). If not, the Desk committed in GitHub is old.

---

## Part 19. One-page cheat sheet

```bash
# once per SSH session: set ROOT, PIP, REPO, REF, GITENV (public), spec, SP, pipi   (Part 3.3)

# FRESH
sudo "${GITENV[@]}" git clone --depth 1 --branch "$REF" "https://${REPO}" /opt/velora-src
sudo bash /opt/velora-src/deploy/install.sh --email you@co.com --company "Name" --domain erp.example.com --source /opt/velora-src
sudo bash /opt/velora-src/deploy/install-apps.sh --source /opt/velora-src velora_erp velora_projectone velora_admin velora_governance
sudo velora deps install pdf docx
sudo velora upgrade && sudo velora install-app velora_erp   # repeat install-app for each app

# UPGRADE
$PIP freeze | grep -i velora | sudo tee $ROOT/rollback/pip-before-$(date +%F-%H%M).txt
sudo velora backup --all && sudo systemctl stop velora
pipi --upgrade --force-reinstall --no-deps "$(spec)"   # then each app: pipi --upgrade --force-reinstall --no-deps "$(spec velora_erp)"
sudo velora upgrade && sudo systemctl start velora

# FORCE: same as upgrade, but first uninstall + remove folders in $SP, then use --force-reinstall

# ONE COMPANY OR ALL
sudo velora install-app velora_erp                           # every company
sudo velora --company COMP-002 install-app carematrix        # one company
sudo velora --company COMP-002 uninstall-app carematrix --yes            # data kept
sudo velora --company COMP-002 uninstall-app carematrix --purge --yes    # data deleted (backup first)

# UPGRADE vs UPDATE vs FORCE (never `migrate` on a server)
sudo velora update --check ; sudo velora update --yes        # new code + data, rolls back on failure
sudo velora upgrade --dry-run ; sudo velora upgrade          # data only
sudo velora upgrade --force --only COMP-002                  # redo even if it looks current

# NEW COMPANY KIT
sudo velora migration-package --app velora_erp --samples 5 --out erp-starter.zip
sudo velora domain suggest "Company Name" ; sudo velora domain add erp.name.com COMP-003
sudo velora mail relay-set --host HOST --from-addr no-reply@velora.com --user USER ; sudo velora mail relay-test --to me@x.com

# CHECK
$PIP list | grep -i velora ; $PIP check ; sudo velora doctor ; sudo velora list-apps ; systemctl status velora --no-pager | head -5
```

See also: `install-from-github.md` (putting the code on GitHub, deploy keys, wheels), `upgrading.md` (what an upgrade does internally), `lifecycle.md` (one command each), `disaster-recovery.md` (backups and restores), `extras.md` (optional packages), `commands.md` (every command and option).
