#!/bin/bash
# SPDX-License-Identifier: MIT
# steamvr.service が active で、プロセス名が vrwebhelper になるまで待つ(最大 60 秒)。
# 待ちは sleep の回数ではなく、開始からの期限で打ち切る。確認に時間がかかっても、期限を超えては寝ない。
#
# frame-steamvr-remote-overlay.service は Requisite=steamvr.service なので、
# SteamVR が落ちているときは起動しない。Requisite で拒否された起動は Restart=always が
# やり直さない。起動を許されたあとに、ここで vrwebhelper が揃うまで待つ。
# この待ちはパネル自身の起動だけを遅らせる。steamvr.service や gamescope、OS の起動は待たない。
# パネルが先に VR_Init(Overlay) すると、いない vrserver を自分で起動してしまい、
# 失敗した Xwayland に結びついた vrserver が残って画面が紺のままになる。
# テストでは FSR_STEAMVR_WAIT_SEC で待ち秒数を変えられる。
set -u

limit="${FSR_STEAMVR_WAIT_SEC:-60}"

# GNU date のミリ秒。期限を過ぎたら、何回目かに関係なく終わる。
now_ms() { date +%s%3N; }
deadline_ms=$(( $(now_ms) + limit * 1000 ))

vrwebhelper_up() {
    # プロセス名がちょうど vrwebhelper のときだけ。コマンド行の部分一致は使わない。
    pgrep -x vrwebhelper >/dev/null 2>&1
}

while [ "$(now_ms)" -lt "$deadline_ms" ]; do
    if systemctl --user is-active --quiet steamvr.service && vrwebhelper_up; then
        exit 0
    fi
    remain_ms=$((deadline_ms - $(now_ms)))
    [ "$remain_ms" -gt 0 ] || break
    if [ "$remain_ms" -ge 1000 ]; then
        sleep 1
    else
        printf -v nap '0.%03d' "$remain_ms"
        sleep "$nap"
    fi
done

echo "wait-for-steamvr: ${limit} 秒待ちましたが、steamvr.service が active で vrwebhelper がいる状態になりませんでした" >&2
exit 1
