#!/usr/bin/env bash
# DILAS: set up the GPU computer's Linux side (WSL2 Ubuntu 24.04, or native Ubuntu 24.04).
# Run as root. The Windows installer (Install-GPU-Computer.cmd) runs this for you.
#
# Optional environment variables:
#   TS_AUTHKEY      Tailscale auth key, to join without a browser sign-in
#   REPORTS_REPO    private GitHub repo for error reports, e.g. owner/dr-dila-reports
#   REPORTS_TOKEN   fine-grained token that can only write issues in REPORTS_REPO
#   DRDILA_BRANCH   code branch to install (default main)
# Safe to run again: finished steps are skipped or refreshed.
set -euo pipefail

USER_NAME=drdila
PREFIX=/opt/drdila
REPO=https://github.com/28thanujaya-hash/dr-dila.git
BRANCH=${DRDILA_BRANCH:-main}
BEAGLE_TAG=v4.0.1
CUDA_PKG=cuda-toolkit-12-8
LOG=/var/log/drdila-setup.log
exec > >(tee -a "$LOG") 2>&1

step() { echo; echo "==== $* ===="; }
fail() { echo "SETUP FAILED: $*"; echo "The full log is in $LOG (inside Ubuntu)."; exit 1; }
[ "$(id -u)" = 0 ] || fail "run this as root"
IS_WSL=0; grep -qi microsoft /proc/version && IS_WSL=1

step "1/9 Tools"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q build-essential cmake git pkg-config autoconf automake libtool libreadline-dev \
    python3-venv python3-pip curl ca-certificates iqtree
command -v iqtree2 >/dev/null || fail "iqtree2 was not installed"

step "2/9 GPU toolkit (the driver itself comes from NVIDIA on Windows)"
if ! [ -x /usr/local/cuda/bin/nvcc ]; then
  if [ "$IS_WSL" = 1 ]; then CUDA_REPO=wsl-ubuntu; else CUDA_REPO=ubuntu2404; fi
  curl -fsSLo /tmp/cuda-keyring.deb "https://developer.download.nvidia.com/compute/cuda/repos/$CUDA_REPO/x86_64/cuda-keyring_1.1-1_all.deb"
  dpkg -i /tmp/cuda-keyring.deb
  apt-get update -q
  apt-get install -y -q "$CUDA_PKG"
fi
export PATH=/usr/local/cuda/bin:$PATH
# BEAGLE links against libcuda. In WSL the real one is in /usr/lib/wsl/lib (from the Windows
# driver), which the linker doesn't search; the toolkit's stub is enough to link, and the real
# libcuda.so.1 is loaded when MrBayes runs.
export LIBRARY_PATH=/usr/local/cuda/lib64/stubs:/usr/lib/wsl/lib${LIBRARY_PATH:+:$LIBRARY_PATH}
nvcc --version | tail -1

step "3/9 Check the GPU is visible"
SMI=$(command -v nvidia-smi || echo /usr/lib/wsl/lib/nvidia-smi)
"$SMI" --query-gpu=name,memory.total --format=csv,noheader || fail "no NVIDIA GPU visible. Install or update the NVIDIA driver on Windows, then run this again."

step "4/9 GPU library"
mkdir -p $PREFIX/build
if ! [ -e /usr/local/lib/libhmsbeagle.so ]; then
  rm -rf $PREFIX/build/beagle-lib
  git clone --branch=$BEAGLE_TAG --depth=1 https://github.com/beagle-dev/beagle-lib.git $PREFIX/build/beagle-lib
  cmake -S $PREFIX/build/beagle-lib -B $PREFIX/build/beagle-lib/build -DCMAKE_INSTALL_PREFIX:PATH=/usr/local \
        -DBUILD_CUDA=ON -DBUILD_OPENCL=OFF -DBUILD_JNI=OFF \
        -DCMAKE_SHARED_LINKER_FLAGS="-L/usr/local/cuda/lib64/stubs -L/usr/lib/wsl/lib" \
        -DCMAKE_EXE_LINKER_FLAGS="-L/usr/local/cuda/lib64/stubs -L/usr/lib/wsl/lib"
  make -C $PREFIX/build/beagle-lib/build -j"$(nproc)"
  make -C $PREFIX/build/beagle-lib/build install
  ldconfig
fi

step "5/9 DILAS code ($BRANCH)"
if [ -d $PREFIX/src/.git ]; then
  git -C $PREFIX/src fetch -q origin "$BRANCH" && git -C $PREFIX/src checkout -q -B "$BRANCH" "origin/$BRANCH"
else
  git clone -q --branch "$BRANCH" $REPO $PREFIX/src
fi

step "6/9 Analysis engine, with GPU support"
MB_SRC=$PREFIX/src/third_party/mrbayes
if ! /usr/local/bin/mb -v 2>/dev/null | grep -q "3.2.10"; then
  (cd $MB_SRC && ./configure --with-beagle=/usr/local --without-mpi && make -j"$(nproc)" && make install)
fi
[ -x /usr/local/bin/mb ] || fail "MrBayes did not build"
/usr/local/bin/mb -v 2>&1 | head -3 || true  # head closing the pipe early must not stop setup (pipefail)

step "7/9 The DILAS service (user '$USER_NAME', starts at boot, lowest priority)"
id $USER_NAME >/dev/null 2>&1 || useradd -m -s /bin/bash $USER_NAME
python3 -m venv $PREFIX/venv
$PREFIX/venv/bin/pip install -q --upgrade pip
$PREFIX/venv/bin/pip install -q "$PREFIX/src"
install -d -o $USER_NAME -g $USER_NAME /home/$USER_NAME/drdila-jobs /home/$USER_NAME/.drdila
if [ -n "${REPORTS_REPO:-}" ] && [ -n "${REPORTS_TOKEN:-}" ]; then
  printf '{"repo": "%s", "token": "%s"}' "$REPORTS_REPO" "$REPORTS_TOKEN" > /home/$USER_NAME/.drdila/reports.json
  chown $USER_NAME:$USER_NAME /home/$USER_NAME/.drdila/reports.json
  chmod 600 /home/$USER_NAME/.drdila/reports.json
  echo "Error reports go to $REPORTS_REPO (private)."
else
  echo "No reports key given: error reports wait on this computer until one is added."
fi
install -m 644 $PREFIX/src/deploy/drdila-server.service /etc/systemd/system/drdila-server.service
# Updates: the laptop's Update button runs this (and only this) as root, through sudo.
git -C $PREFIX/src rev-parse HEAD > $PREFIX/VERSION
echo "$BRANCH" > $PREFIX/BRANCH
install -m 755 $PREFIX/src/installer/gpu-pc/update-gpu-pc.sh $PREFIX/update.sh
echo "$USER_NAME ALL=(root) NOPASSWD: $PREFIX/update.sh" > /etc/sudoers.d/drdila-update
chmod 440 /etc/sudoers.d/drdila-update
visudo -cf /etc/sudoers.d/drdila-update >/dev/null || { rm -f /etc/sudoers.d/drdila-update; fail "sudoers rule for updates is invalid"; }
if [ "$IS_WSL" = 1 ]; then
  # systemd on, and the service user as the default user.
  cat > /etc/wsl.conf <<CONF
[boot]
systemd=true

[user]
default=$USER_NAME
CONF
fi
if [ -d /run/systemd/system ]; then
  systemctl daemon-reload
  systemctl enable --now drdila-server.service
else
  systemctl enable drdila-server.service 2>/dev/null || ln -sf /etc/systemd/system/drdila-server.service /etc/systemd/system/multi-user.target.wants/
  echo "The service starts after WSL restarts with systemd (the Windows installer does this)."
fi

step "8/9 Private link (Tailscale)"
command -v tailscale >/dev/null || curl -fsSL https://tailscale.com/install.sh | sh
if [ -d /run/systemd/system ]; then
  systemctl enable --now tailscaled
  if [ -n "${TS_AUTHKEY:-}" ]; then
    tailscale up --ssh --hostname=gpu-pc --authkey="$TS_AUTHKEY"
  elif ! tailscale status >/dev/null 2>&1; then
    echo ">>> Open the link below and sign in with your Tailscale account (the laptop uses the same one)."
    tailscale up --ssh --hostname=gpu-pc
  fi
  tailscale status | head -3 || true  # head closing the pipe early must not stop setup (pipefail)
else
  echo "Tailscale is installed; it is signed in after WSL restarts with systemd (the Windows installer does this)."
fi

step "9/9 Check"
echo -e "showbeagle\nquit" | sudo -u $USER_NAME /usr/local/bin/mb 2>&1 | grep -iE "resource|CUDA|GeForce|RTX" | head -10 || true
echo
echo "DILAS GPU computer setup finished."
