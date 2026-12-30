# Installing DILAS

**Most people need only one file:** download `Dilas-Setup.exe`, double-click it, and DILAS runs on your
own computer. See the [user manual](manual/README.md#2-installing). The rest of this page is for using a
second computer with an NVIDIA graphics card:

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
3. **Optional: a private GitHub repository for error reports** (make one yourself, for example `yourname/dilas-reports`, and keep it private), and a reports key for it. This is a GitHub
   fine-grained token with access to **only** your private reports repository, and only the
   **Issues: read and write** permission. Without it, DILAS keeps reports on the GPU
   computer until a key is added.

## 1. The GPU computer (about 30–60 minutes, mostly waiting)

1. Update the NVIDIA driver (GeForce or Studio driver) and restart.
2. Download `Dilas-GPU-Computer-Setup.zip`, unzip it, and double-click
   **`Install-GPU-Computer.cmd`**. Say **Yes** to the administrator prompt.
   Use the Windows account that will own DILAS, and make sure it is an administrator.
3. If Windows needs to restart to turn on WSL, it says so. Setup continues by itself after
   you log in again.
4. Choose the drive for DILAS. It shows a numbered list of your drives with their free
   space and suggests the drive other than C: with the most space. Type the number or the
   letter, or press Enter for the suggestion. A drive that doesn't exist, isn't NTFS or has
   too little room is refused and it asks again, and it checks with you before going on. Ubuntu, the programs (about 8 GB) and the run
   folders go there, in `X:\Dilas\WSL`. It needs at least 15 GB free; 30 GB or more is
   better. Only WSL itself and its Linux kernel (about 1–2 GB) and the small
   `C:\ProgramData\Dilas` folder stay on C:. If Ubuntu is already on another drive from an
   earlier attempt, setup moves it.
5. Answer the questions: your private reports repository and its key (or press Enter to skip both), the Tailscale key (or press Enter
   and sign in with your Tailscale account in the browser), and whether to keep the PC awake
   when plugged in (**yes** is recommended, because runs take days).
6. When it says **Done**, nothing else is needed. From then on, DILAS starts by itself
   whenever the PC is switched on, even before anyone logs in, with no windows.

What it changes: it turns on WSL2 and installs Ubuntu 24.04, CUDA, BEAGLE, MrBayes 3.2.10,
IQ-TREE, the DILAS service and Tailscale (all inside Ubuntu). It adds two hidden scheduled
tasks, *DILAS GPU service* and *DILAS idle helper*, and turns off sleep if you chose that.
The setup log is in `C:\ProgramData\Dilas\install.log`.

**Sharing the GPU:** when nobody has used the keyboard or mouse for 5 minutes, DILAS uses
the GPU fully. While someone is using the PC, it uses about half. Games and other programs
always come first.

## 2. The laptop (5 minutes)

1. Download **`Dilas-Setup.exe`** and double-click it. It includes MrBayes 3.2.10 and
   IQ-TREE 2, so DILAS can run on the laptop straight away, with no other setup.
2. **To use the GPU computer** (optional): install Tailscale from https://tailscale.com/download
   and sign in with the **same** Tailscale account as the GPU computer. Then turn on
   **Connect GPU** on the Home screen. If Tailscale isn't installed or signed in yet,
   DILAS opens its download page or its sign-in for you. After that it finds the GPU
   computer by itself, and the switch is all anyone touches. The reports key is copied from
   the GPU computer at the same time, so the laptop can send bug reports too, if its user agrees.

Tailscale is a separate service with its own terms. Each person or organisation using
Connect GPU uses their own Tailscale account; check its terms for your use.

## What stays on your computers

Nothing about your computers is in this public repository. The GPU computer's Tailscale
address, the reports repository's name and the reports key are typed in during setup and
saved only on the two computers (`~/.drdila/` on each). The laptop finds the GPU computer
through your own Tailscale account.
