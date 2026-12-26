#!/usr/bin/env bash
# GitHub-hosted Ubuntu 24.04 x64. Every tool written by this script is job-local.
# Usage: ci-tools.sh host [android-sdk] [rust] [ndk]
set -euo pipefail
: "${GITHUB_ENV:?GitHub Actions only}" "${GITHUB_PATH:?GitHub Actions only}" "${RUNNER_TEMP:?}"
base="$RUNNER_TEMP/loom-tools"
mkdir -p "$base"
swiftver=6.4.4
swiftfolder=swift-$swiftver-RELEASE
swifturl=https://download.swift.org/swift-$swiftver-release
archive() {
    local url=$1 sum=$2 dest=$3
    curl --proto '=https' -fsSL --retry 4 --retry-all-errors "$url" -o "$dest"
    printf '%s  %s\n' "$sum" "$dest" | sha256sum -c -
}
for part in "$@"; do
  case "$part" in
    host)
      # macOS host paths and Xcode's Swift cannot be used on this runner.
      archive "$swifturl/ubuntu2404/$swiftfolder/$swiftfolder-ubuntu24.04.tar.gz" d43c5cd756284117b617ffc7a2bfa262073c2777eb13c26ef5f2fc68b6e28ef6 "$base/host.tar.gz"
      mkdir -p "$base/swift"; tar xzf "$base/host.tar.gz" -C "$base/swift" --strip-components=1
      rm "$base/host.tar.gz"; export PATH="$base/swift/usr/bin:$PATH"; echo "$base/swift/usr/bin" >> "$GITHUB_PATH"; swift --version ;;
    android-sdk)
      archive "$swifturl/android-sdk/$swiftfolder/${swiftfolder}_android.artifactbundle.tar.gz" 02cbb6152920de71709c135d21e4b6797ee136825f834ed68396246f4a20f770 "$base/android-swift.tar.gz"
      mkdir -p "$base/android"; tar xzf "$base/android-swift.tar.gz" -C "$base/android"; rm "$base/android-swift.tar.gz"
      echo "LOCAL_SWIFT_SDKS=$base/android" >> "$GITHUB_ENV"
      echo "SWIFT_RUNTIME=$base/android/${swiftfolder}_android.artifactbundle/swift-android/swift-resources/usr/lib/swift-aarch64/android" >> "$GITHUB_ENV" ;;
    rust)
      rustup toolchain install 1.100.0 --profile minimal --target aarch64-linux-android --no-self-update
      export RUSTUP_TOOLCHAIN=1.100.0; echo 'RUSTUP_TOOLCHAIN=1.100.0' >> "$GITHUB_ENV"
      if ! cargo ndk --version | grep -q '4.1.2'; then cargo install --locked cargo-ndk --version 4.1.2; fi ;;
    ndk)
      : "${ANDROID_HOME:?Android SDK is expected on the GitHub hosted image}"
      sdkmanager --install 'ndk;28.2.13676358' 'platforms;android-36' 'build-tools;36.0.0'
      echo "ANDROID_NDK_HOME=$ANDROID_HOME/ndk/28.2.13676358" >> "$GITHUB_ENV" ;;
    *) echo "unknown tool group: $part" >&2; exit 2 ;;
  esac
done
