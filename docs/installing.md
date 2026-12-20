# Installing Dr. Dila

There are two computers:

- the **GPU computer**: a Windows PC with an NVIDIA graphics card, which does the runs, and
- the **laptop**, where the researcher sets up runs and reads the results.

Both installers are on the [Releases page](../../../releases/tag/laptop-latest).

## Before you start (once)

1. **A Tailscale account** used on both computers. Tailscale is the private link between the two computers,
   and it works from home, the office or a phone hotspot. Make a free account at
   https://login.tailscale.com. Both computers sign in to the same account.
2. **In that account's admin console,** allow background connections. See
   [gpu-pc-setup.md](gpu-pc-setup.md#tailscale-ssh-allow-the-laptop-without-a-browser-check).
   This takes one minute.
3. **Optional: a private GitHub repository for error reports** (make one yourself, for example `yourname/dr-dila-reports`, and keep it private), and a reports key for it. This is a GitHub
   fine-grained token with access to **only** your private reports repository, and only the
   **Issues: read and write** permission. Without it, Dr. Dila keeps reports on the GPU
   computer until a key is added.

## 1. The GPU computer (about 30–60 minutes, mostly waiting)

1. Update the NVIDIA driver (GeForce or Studio driver) and restart.
2. Download `Dr-Dila-GPU-Computer-Setup.zip`, unzip it, and double-click
   **`Install-GPU-Computer.cmd`**. Say **Yes** to the administrator prompt.
   Use the Windows account that will own Dr. Dila, and make sure it is an administrator.
3. If Windows needs to restart to turn on WSL, it says so. Setup continues by itself after
   you log in again.
4. Answer the questions: your private reports repository and its key (or press Enter to skip both), the Tailscale key (or press Enter
   and sign in with your Tailscale account in the browser), and whether to keep the PC awake
   when plugged in (**yes** is recommended, because runs take days).
5. When it says **Done**, nothing else is needed. From then on, Dr. Dila starts by itself
   whenever the PC is switched on, even before anyone logs in, with no windows.

What it changes: it turns on WSL2 and installs Ubuntu 24.04, CUDA, BEAGLE, MrBayes 3.2.10,
IQ-TREE, the Dr. Dila service and Tailscale (all inside Ubuntu). It adds two hidden scheduled
tasks, *Dr Dila GPU service* and *Dr Dila idle helper*, and turns off sleep if you chose that.
The setup log is in `C:\ProgramData\DrDila\install.log`.

**Sharing the GPU:** when nobody has used the keyboard or mouse for 5 minutes, Dr. Dila uses
the GPU fully. While someone is using the PC, it uses about half. Games and other programs
always come first.

## 2. The laptop (5 minutes)

1. Install Tailscale from https://tailscale.com/download and sign in with the **same** Tailscale account as the GPU computer.
2. Download **`Dr-Dila-Setup.exe`** and double-click it.
3. Open Dr. Dila. The first time, the **Connect to the GPU computer** screen opens by itself.
   You can also open it any time with **Connect…** at the top right. It checks four things
   and shows a tick or what to do for each:
   - Tailscale is installed on this laptop
   - this laptop is signed in to Tailscale
   - the GPU computer is found and switched on
   - Dr. Dila is running on the GPU computer
4. When all four are ticked, it says **Connected**, and that's it. The reports key is copied
   from the GPU computer, so the laptop's **Send error report** button works too.

## What stays on your computers

Nothing about your computers is in this public repository. The GPU computer's Tailscale
address, the reports repository's name and the reports key are typed in during setup and
saved only on the two computers (`~/.drdila/` on each). The laptop finds the GPU computer
through your own Tailscale account.
