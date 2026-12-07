#!/bin/bash
# SPDX-License-Identifier: MIT
# steamvr.service が active で、ダッシュボードの vrwebhelper がいるまで待つ(最大 90 秒)。
#
# frame-steamvr-remote-overlay.service は Requisite=steamvr.service なので、
# SteamVR が落ちているときは起動しない。Requisite で拒否された起動は Restart=always が
# やり直さない。起動を許されたあとに、ここで vrwebhelper が揃うまで待つ。
# パネルが先に VR_Init(Overlay) すると、いない vrserver を自分で起動してしまい、
# 失敗した Xwayland に結びついた vrserver が残って画面が紺のままになる。
# テストでは FSR_STEAMVR_WAIT_SEC で待ち秒数を変えられる。
set -u

limit="${FSR_STEAMVR_WAIT_SEC:-90}"
elapsed=0

vrwebhelper_up() {
    # プロセス名、またはコマンド行。pgrep 自身のコマンド行にはパターン文字列を残さない。
    pgrep -x vrwebhelper >/dev/null 2>&1 && return 0
    pgrep -x vrwebhelper.sh >/dev/null 2>&1 && return 0
    pgrep -f '[v]rwebhelper' >/dev/null 2>&1
}

while [ "$elapsed" -lt "$limit" ]; do
    if systemctl --user is-active --quiet steamvr.service && vrwebhelper_up; then
        exit 0
    fi
    sleep 1
    elapsed=$((elapsed + 1))
done

echo "wait-for-steamvr: ${limit} 秒待ちましたが、steamvr.service が active で vrwebhelper がいる状態になりませんでした" >&2
exit 1
