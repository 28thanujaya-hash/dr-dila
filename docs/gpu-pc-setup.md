# Setting up the home GPU computer for Dr. Dila

This guide turns the home PC (NVIDIA RTX 3060, 12 GB) into the machine that runs every
Dr. Dila analysis. It installs the CUDA toolkit, the BEAGLE library built for CUDA, and
MrBayes 3.2.10 built with BEAGLE. Then it checks that MrBayes can see the GPU and measures
the speed-up.

Someone at the PC has to run these steps, because the PC isn't connected to Claude.
Set aside about an hour. Copy each block into a terminal one at a time.

## Versions used

| Part | Version | Why |
| --- | --- | --- |
| MrBayes | 3.2.10 (tag `v3.2.10`, 23 Nov 2026) | Latest release. Fixes BEAGLE bugs that 3.2.7 still has (see `third_party/mrbayes/NEWS`) |
| BEAGLE | 4.0.1 (tag `v4.0.1`) | The release MrBayes 3.2.10's `INSTALL` says it is built against. Newer 4.x tags exist; try one only after 4.0.1 works |
| CUDA toolkit | Current release from NVIDIA | Any recent toolkit supports the RTX 3060 (Ampere) |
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

It should list "NVIDIA GeForce RTX 3060". If it doesn't, stop here and fix the driver.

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

MPI is left out, because Dr. Dila runs all chains in one process on the GPU.

## Step 5. Check that MrBayes sees the GPU

```bash
mb
```

At the `MrBayes >` prompt, type:

```
showbeagle
quit
```

`showbeagle` should list a resource whose name mentions the RTX 3060 and CUDA.

## Step 6. Speed test, CPU vs GPU

This step measures what the GPU actually gains on her data. Put a copy of one of her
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

## Step 7. Later: start the run service at boot

Dr. Dila's background service (not written yet) will be installed so that it starts when the
PC is switched on. That way, switching the PC on is all anyone at home has to do. The steps
will be added here when the service exists.

## If something fails

Copy the last 30 lines of the terminal and send them into the Pylogen project.
