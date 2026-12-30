# Setting up the GPU computer for DILAS

This guide turns a PC with an NVIDIA graphics card into the machine that runs every
DILAS analysis. It installs the CUDA toolkit, the BEAGLE library built for CUDA, and
MrBayes 3.2.10 built with BEAGLE. Then it checks that MrBayes can see the GPU and measures
the speed-up.

**The easy way is the installer** (see [installing.md](installing.md)): it does steps 0–8
by itself. This page is the manual way, for reference and for fixing problems.
The speed test (step 6) is still done by hand.

## Versions used

| Part | Version | Why |
| --- | --- | --- |
| MrBayes | 3.2.10 (tag `v3.2.10`, 23 Nov 2026) | Latest release. Fixes BEAGLE bugs that 3.2.7 still has (see `third_party/mrbayes/NEWS`) |
| BEAGLE | 4.0.1 (tag `v4.0.1`) | The release MrBayes 3.2.10's `INSTALL` says it is built against. Newer 4.x tags exist; try one only after 4.0.1 works |
| CUDA toolkit | Current release from NVIDIA | Any recent toolkit supports current NVIDIA cards |
| OS | Ubuntu 24.04, either installed directly or inside WSL2 on Windows | MrBayes and BEAGLE build most easily on Linux |

## Step 0. Pick Linux or WSL2

- **The PC runs Windows (most likely).** Use WSL2. In PowerShell as administrator, run
  `wsl --install -d Ubuntu-24.04`, restart, and open "Ubuntu" from the Start menu.
  Install the normal NVIDIA Windows driver (GeForce driver) on Windows. **Do not install
  an NVIDIA Linux driver inside WSL.** The Windows driver passes the GPU through.
- **The PC runs Linux directly.** Install the NVIDIA driver from Ubuntu's
  "Additional Drivers" tool and restart.

Check the GPU is visible from Ubuntu:

```bash
nvidia-smi
```

It should list your NVIDIA card. If it doesn't, stop here and fix the driver.

## Step 1. Build tools

```bash
sudo apt-get update
sudo apt-get install -y build-essential cmake git pkg-config autoconf automake libtool libreadline-dev
```

## Step 2. CUDA toolkit

Follow NVIDIA's instructions for your setup and install the **toolkit only**:

- WSL2: https://docs.nvidia.com/cuda/wsl-user-guide/ (choose the "WSL-Ubuntu" package)
- Native Ubuntu: https://developer.nvidia.com/cuda-downloads (Linux, x86_64, Ubuntu, 24.04, deb network)

Then make the CUDA compiler findable and check it:

```bash
echo 'export PATH=/usr/local/cuda/bin:$PATH' >> ~/.bashrc
echo 'export LD_LIBRARY_PATH=/usr/local/cuda/lib64:$LD_LIBRARY_PATH' >> ~/.bashrc
source ~/.bashrc
nvcc --version
```

## Step 3. BEAGLE with CUDA

OpenCL and Java are switched off. MrBayes doesn't need them, and BEAGLE's own instructions
recommend turning OpenCL off on NVIDIA cards.

```bash
cd ~
git clone --branch=v4.0.1 --depth=1 https://github.com/beagle-dev/beagle-lib.git
cd beagle-lib
mkdir build && cd build
cmake -DCMAKE_INSTALL_PREFIX:PATH=/usr/local -DBUILD_CUDA=ON -DBUILD_OPENCL=OFF -DBUILD_JNI=OFF ..
make -j"$(nproc)"
sudo make install
sudo ldconfig
ls -l /usr/local/lib/*beagle*
```

The listing should include a CUDA plugin, a file with `cuda` in its name. If it's missing,
`cmake` didn't find CUDA: check `nvcc --version` again, then rerun the `cmake` line.

## Step 4. MrBayes 3.2.10 with BEAGLE

Use the copy of the MrBayes source in this repository, `third_party/mrbayes`, so that the
version is fixed.

```bash
cd ~
git clone https://github.com/28thanujaya-hash/dr-dila.git
cd dr-dila/third_party/mrbayes
./configure --with-beagle=/usr/local --without-mpi
make -j"$(nproc)"
sudo make install
```

MPI is left out, because DILAS runs all chains in one process on the GPU.

## Step 5. Check that MrBayes sees the GPU

```bash
mb
```

At the `MrBayes >` prompt, type:

```
showbeagle
quit
```

`showbeagle` should list a resource whose name mentions your NVIDIA card and CUDA.

## Step 6. Speed test, CPU vs GPU

This step measures what the GPU actually gains on your data. Put a copy of one of your
alignments, as NEXUS, in the home folder as `test.nex`, and run the same analysis twice.

Make `cpu.txt`:

```
set usebeagle=no;
execute test.nex;
lset nst=6 rates=invgamma;
mcmc ngen=20000 nruns=2 nchains=4 samplefreq=500 printfreq=1000;
quit;
```

Make `gpu.txt`, which is the same apart from the first line:

```
set usebeagle=yes beagledevice=gpu beagleprecision=single beaglescaling=dynamic;
execute test.nex;
lset nst=6 rates=invgamma;
mcmc ngen=20000 nruns=2 nchains=4 samplefreq=500 printfreq=1000;
quit;
```

Run both and time them:

```bash
time mb cpu.txt > cpu.log
time mb gpu.txt > gpu.log
grep -i "beagle\|resource" gpu.log | head
```

Send back the two `real` times and the `grep` lines. That tells us how big the speed-up is
before we build the app around it.

## Step 7. Install the DILAS run service

The run service waits for jobs from the laptop, runs them on the GPU, and continues an
interrupted run from its checkpoint after a power cut.

Install IQ-TREE, which runs ModelFinder when "Choose the best model for me" is picked:

```bash
sudo apt-get install -y iqtree
iqtree2 --version
```

If `iqtree2` isn't found after that, download IQ-TREE 2 for Linux from
https://github.com/iqtree/iqtree2/releases and put `iqtree2` in `/usr/local/bin`.

Install DILAS's Python code and try the service once:

```bash
cd ~/dr-dila
git pull
sudo apt-get install -y python3-pip
pip install --user --break-system-packages -e .
mkdir -p ~/drdila-jobs
python3 -m drdila.server --once
```

It should exit straight away, because there are no jobs yet.

### Start it automatically

**On Linux, or WSL2 with systemd turned on:** in WSL, first add these lines to
`/etc/wsl.conf` and restart WSL with `wsl --shutdown` in PowerShell:

```
[boot]
systemd=true
```

Then, replacing `YOURNAME` with the Ubuntu user name:

```bash
sudo cp ~/dr-dila/deploy/drdila-server@.service /etc/systemd/system/
sudo systemctl enable --now drdila-server@YOURNAME
systemctl status drdila-server@YOURNAME
```

**On Windows with WSL2, also start WSL when the PC starts.** Otherwise the service only
runs once someone opens Ubuntu. In Windows Task Scheduler, choose Create Task:

- General: "Run whether user is logged on or not".
- Triggers: "At startup".
- Actions: Program `C:\Windows\System32\wsl.exe`, arguments `-d Ubuntu-24.04 --exec sleep infinity`.
- Settings: untick "Stop the task if it runs longer than".

After a restart, `systemctl status drdila-server@YOURNAME` inside Ubuntu should show
"active (running)", without anyone logging in.

## Step 8. Connect the laptop with Tailscale

Tailscale gives the GPU computer a private address that the laptop can reach from
anywhere. With Tailscale SSH there are no passwords or keys to manage.

**On the GPU computer, inside Ubuntu:**

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --ssh --hostname=gpu-pc
```

Open the link it prints and sign in. Use the same Tailscale account you'll use on the
laptop. Tailscale starts at boot on its own once systemd is on (step 7).

**On the laptop:**

1. Install Tailscale from https://tailscale.com/download and sign in with the same account.
2. Open a terminal (PowerShell on Windows) and check the connection, replacing `YOURNAME`
   with the Ubuntu user name on the GPU computer:

   ```
   ssh YOURNAME@gpu-pc true
   ```

   The first time, accept the host key. It should finish with no error.
3. DILAS keeps the address in `~/.drdila/config.json`:

   ```json
   {"host": "gpu-pc", "user": "YOURNAME", "jobs_dir": "drdila-jobs"}
   ```

In DILAS, turn on **Connect GPU** on the Home screen. If the GPU computer is off, DILAS
says "The GPU computer can't be reached. Check that it is switched on, or turn off Connect GPU
to run on this computer."

### Tailscale SSH: allow the laptop without a browser check

In the Tailscale admin console (https://login.tailscale.com/admin/acls), the default
policy's `ssh` rule uses `"action": "check"`, which asks for a browser sign-in every few
hours. DILAS connects in the background, so change it to `"accept"` and include the
`drdila` user:

```json
"ssh": [
  {"action": "accept", "src": ["autogroup:member"], "dst": ["autogroup:self"],
   "users": ["autogroup:nonroot", "root"]}
]
```

## Updates

Setup installs an updater, `/opt/drdila/update.sh`, which fetches the newest DILAS, reinstalls
it and restarts the service. When DILAS on the laptop finds a newer version at start and you agree, it runs this too
(with Connect GPU on); the service user may run that one script with `sudo` and nothing else. It refuses while a run
is going. To run it by hand inside Ubuntu: `sudo /opt/drdila/update.sh`.

## If something fails

Copy the last 30 lines of the terminal and send them into the Pylogen project.
